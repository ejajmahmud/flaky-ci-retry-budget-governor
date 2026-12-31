"""Core test pass/fail streak tracker, oscillation detector, and retry budget governor."""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


class RetryGovernorError(ValueError):
    """Raised when iteration history or budget parameters are invalid."""


@dataclass(frozen=True)
class TestStreakMetrics:
    """Aggregated history for a single test across self-healing iterations."""

    test_id: str
    statuses: Tuple[str, ...]
    fail_count: int
    flip_count: int
    classification: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "test_id": self.test_id,
            "statuses": list(self.statuses),
            "fail_count": self.fail_count,
            "flip_count": self.flip_count,
            "classification": self.classification,
        }


@dataclass(frozen=True)
class GovernorDecision:
    """Deterministic retry governance action for the self-healing loop."""

    action: str
    should_halt: bool
    iterations_used: int
    remaining_budget: int
    reason: str
    oscillating_tests: Tuple[str, ...]
    regressed_tests: Tuple[str, ...]
    duplicate_patch_detected: bool
    test_metrics: Tuple[TestStreakMetrics, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action": self.action,
            "should_halt": self.should_halt,
            "iterations_used": self.iterations_used,
            "remaining_budget": self.remaining_budget,
            "reason": self.reason,
            "oscillating_tests": list(self.oscillating_tests),
            "regressed_tests": list(self.regressed_tests),
            "duplicate_patch_detected": self.duplicate_patch_detected,
            "test_metrics": [m.to_dict() for m in self.test_metrics],
        }


def _count_flips(statuses: List[str]) -> int:
    filtered = [s for s in statuses if s in ("pass", "fail")]
    if len(filtered) < 2:
        return 0
    return sum(1 for i in range(1, len(filtered)) if filtered[i] != filtered[i - 1])


def _classify_test(statuses: List[str], flips: int, flip_threshold: int) -> str:
    if not statuses:
        return "unknown"
    latest = statuses[-1]
    if flips >= flip_threshold:
        return "flaky_oscillating"
    if latest == "pass":
        return "resolved" if "fail" in statuses[:-1] else "stable_pass"
    if "pass" in statuses[:-1]:
        return "regressed"
    return "persistent_failure"


def evaluate_retry_budget(
    iterations: List[Dict[str, Any]],
    max_iterations: int = 5,
    max_test_failures: int = 3,
    oscillation_flip_threshold: int = 2,
) -> GovernorDecision:
    """Evaluate self-healing iteration history and issue continue/quarantine/halt decision."""
    if not isinstance(iterations, list) or not iterations:
        raise RetryGovernorError("iterations must be a non-empty list")
    if max_iterations < 1 or max_test_failures < 1 or oscillation_flip_threshold < 1:
        raise RetryGovernorError("budget thresholds must be >= 1")

    ordered = sorted(iterations, key=lambda item: int(item.get("iteration", 0)))
    seen_hashes: Dict[str, int] = {}
    duplicate_patch = False
    test_history: Dict[str, List[str]] = {}
    fail_counts_per_iter: List[int] = []

    for idx, entry in enumerate(ordered):
        if not isinstance(entry, dict):
            raise RetryGovernorError(f"iteration[{idx}] must be an object")
        patch_hash = entry.get("patch_hash")
        if patch_hash is not None:
            ph = str(patch_hash).strip()
            if ph:
                if ph in seen_hashes:
                    duplicate_patch = True
                seen_hashes[ph] = seen_hashes.get(ph, 0) + 1

        results = entry.get("test_results", {})
        if not isinstance(results, dict):
            raise RetryGovernorError(f"iteration[{idx}].test_results must be a dict")

        iter_fails = 0
        for test_id, raw_status in results.items():
            norm = str(raw_status).strip().lower()
            if norm in ("passed", "ok", "pass"):
                status = "pass"
            elif norm in ("failed", "error", "fail"):
                status = "fail"
                iter_fails += 1
            else:
                status = "skip"
            test_history.setdefault(str(test_id), []).append(status)
        fail_counts_per_iter.append(iter_fails)

    metrics: List[TestStreakMetrics] = []
    oscillating: List[str] = []
    regressed: List[str] = []
    persistent_exhausted: List[str] = []

    for test_id in sorted(test_history):
        statuses = test_history[test_id]
        flips = _count_flips(statuses)
        fails = sum(1 for s in statuses if s == "fail")
        cls = _classify_test(statuses, flips, oscillation_flip_threshold)
        if cls == "flaky_oscillating":
            oscillating.append(test_id)
        if cls == "regressed":
            regressed.append(test_id)
        if statuses[-1] == "fail" and fails >= max_test_failures:
            persistent_exhausted.append(test_id)
        metrics.append(
            TestStreakMetrics(
                test_id=test_id,
                statuses=tuple(statuses),
                fail_count=fails,
                flip_count=flips,
                classification=cls,
            )
        )

    used = len(ordered)
    remaining = max(0, max_iterations - used)
    latest = ordered[-1]
    latest_compile_ok = bool(latest.get("compile_ok", True))
    latest_fails = fail_counts_per_iter[-1]

    if latest_compile_ok and latest_fails == 0:
        return GovernorDecision(
            action="resolved",
            should_halt=True,
            iterations_used=used,
            remaining_budget=remaining,
            reason="All tracked tests pass and build compiled cleanly",
            oscillating_tests=tuple(oscillating),
            regressed_tests=tuple(regressed),
            duplicate_patch_detected=duplicate_patch,
            test_metrics=tuple(metrics),
        )

    if duplicate_patch:
        return GovernorDecision(
            action="halt_duplicate_patch_loop",
            should_halt=True,
            iterations_used=used,
            remaining_budget=remaining,
            reason="Identical patch_hash re-submitted; halting infinite self-healing loop",
            oscillating_tests=tuple(oscillating),
            regressed_tests=tuple(regressed),
            duplicate_patch_detected=True,
            test_metrics=tuple(metrics),
        )

    if remaining == 0:
        return GovernorDecision(
            action="halt_budget_exhausted",
            should_halt=True,
            iterations_used=used,
            remaining_budget=0,
            reason=f"Retry budget exhausted ({used}/{max_iterations} iterations used)",
            oscillating_tests=tuple(oscillating),
            regressed_tests=tuple(regressed),
            duplicate_patch_detected=False,
            test_metrics=tuple(metrics),
        )

    if oscillating and len(oscillating) >= latest_fails:
        return GovernorDecision(
            action="quarantine_flaky",
            should_halt=True,
            iterations_used=used,
            remaining_budget=remaining,
            reason=f"Remaining failures are oscillating/flaky tests {oscillating}; quarantine instead of patching",
            oscillating_tests=tuple(oscillating),
            regressed_tests=tuple(regressed),
            duplicate_patch_detected=False,
            test_metrics=tuple(metrics),
        )

    if len(fail_counts_per_iter) >= 3 and fail_counts_per_iter[-1] > fail_counts_per_iter[0] and regressed:
        return GovernorDecision(
            action="escalate_human",
            should_halt=True,
            iterations_used=used,
            remaining_budget=remaining,
            reason=f"Failing test count expanded with regressions {regressed}; escalate to human",
            oscillating_tests=tuple(oscillating),
            regressed_tests=tuple(regressed),
            duplicate_patch_detected=False,
            test_metrics=tuple(metrics),
        )

    if persistent_exhausted and not oscillating:
        return GovernorDecision(
            action="escalate_human",
            should_halt=True,
            iterations_used=used,
            remaining_budget=remaining,
            reason=f"Test(s) {persistent_exhausted} exceeded per-test failure cap ({max_test_failures})",
            oscillating_tests=tuple(oscillating),
            regressed_tests=tuple(regressed),
            duplicate_patch_detected=False,
            test_metrics=tuple(metrics),
        )

    return GovernorDecision(
        action="continue",
        should_halt=False,
        iterations_used=used,
        remaining_budget=remaining,
        reason=f"Budget remaining ({remaining}); continue self-healing iteration",
        oscillating_tests=tuple(oscillating),
        regressed_tests=tuple(regressed),
        duplicate_patch_detected=False,
        test_metrics=tuple(metrics),
    )

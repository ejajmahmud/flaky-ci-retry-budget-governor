"""CLI entrypoint for flaky-ci-retry-budget-governor."""
import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import RetryGovernorError, evaluate_retry_budget


def _demo_runs() -> List[Dict[str, Any]]:
    return [
        {
            "max_iterations": 5,
            "iterations": [
                {"iteration": 1, "compile_ok": True, "patch_hash": "a1", "test_results": {"test_a": "fail", "test_b": "pass"}},
                {"iteration": 2, "compile_ok": True, "patch_hash": "a2", "test_results": {"test_a": "pass", "test_b": "pass"}},
            ],
        },
        {
            "max_iterations": 5,
            "iterations": [
                {"iteration": 1, "compile_ok": True, "patch_hash": "b1", "test_results": {"test_flaky": "fail"}},
                {"iteration": 2, "compile_ok": True, "patch_hash": "b2", "test_results": {"test_flaky": "pass"}},
                {"iteration": 3, "compile_ok": True, "patch_hash": "b3", "test_results": {"test_flaky": "fail"}},
            ],
        },
    ]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="flaky-ci-retry-budget-governor",
        description="Govern self-healing CI retry budgets and halt oscillating or duplicate patch loops.",
    )
    parser.add_argument("--demo", action="store_true", help="Run resolved and oscillating-flaky demos")
    parser.add_argument("--input", type=str, help="Path to JSON payload with iterations list")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    if args.demo:
        decisions = [
            evaluate_retry_budget(
                run["iterations"],
                max_iterations=int(run.get("max_iterations", 5)),
            ).to_dict()
            for run in _demo_runs()
        ]
        if args.json:
            print(json.dumps({"demo": True, "decisions": decisions}, indent=2))
        else:
            for idx, dec in enumerate(decisions, start=1):
                print(
                    f"demo[{idx}] action={dec['action']} halt={dec['should_halt']} "
                    f"oscillating={dec['oscillating_tests']}"
                )
        return 0

    if not args.input:
        parser.error("Provide --input <path> or --demo")

    try:
        payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or "iterations" not in payload:
            raise RetryGovernorError("JSON input must be an object with 'iterations'")
        decision = evaluate_retry_budget(
            payload["iterations"],
            max_iterations=int(payload.get("max_iterations", 5)),
            max_test_failures=int(payload.get("max_test_failures", 3)),
            oscillation_flip_threshold=int(payload.get("oscillation_flip_threshold", 2)),
        )
    except (OSError, json.JSONDecodeError, TypeError, ValueError, RetryGovernorError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(decision.to_dict(), indent=2))
    else:
        print(f"action={decision.action} should_halt={decision.should_halt} remaining={decision.remaining_budget}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

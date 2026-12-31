import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from flaky_ci_retry_budget_governor import RetryGovernorError, evaluate_retry_budget
from flaky_ci_retry_budget_governor.cli import main


class TestFlakyCiRetryBudgetGovernor(unittest.TestCase):
    def test_resolved_when_all_tests_pass(self):
        dec = evaluate_retry_budget([
            {"iteration": 1, "compile_ok": True, "patch_hash": "p1", "test_results": {"t1": "fail"}},
            {"iteration": 2, "compile_ok": True, "patch_hash": "p2", "test_results": {"t1": "pass"}},
        ])
        self.assertEqual(dec.action, "resolved")
        self.assertTrue(dec.should_halt)
        self.assertEqual(dec.remaining_budget, 3)

    def test_duplicate_patch_hash_halts_infinite_loop(self):
        dec = evaluate_retry_budget([
            {"iteration": 1, "compile_ok": True, "patch_hash": "same", "test_results": {"t1": "fail"}},
            {"iteration": 2, "compile_ok": True, "patch_hash": "same", "test_results": {"t1": "fail"}},
        ])
        self.assertEqual(dec.action, "halt_duplicate_patch_loop")
        self.assertTrue(dec.duplicate_patch_detected)
        self.assertTrue(dec.should_halt)

    def test_oscillating_flaky_test_triggers_quarantine(self):
        dec = evaluate_retry_budget([
            {"iteration": 1, "patch_hash": "h1", "test_results": {"t_net": "fail"}},
            {"iteration": 2, "patch_hash": "h2", "test_results": {"t_net": "pass"}},
            {"iteration": 3, "patch_hash": "h3", "test_results": {"t_net": "fail"}},
        ], max_iterations=6)
        self.assertEqual(dec.action, "quarantine_flaky")
        self.assertEqual(dec.oscillating_tests, ("t_net",))
        self.assertTrue(dec.should_halt)

    def test_regression_expansion_and_budget_exhaustion(self):
        reg = evaluate_retry_budget([
            {"iteration": 1, "patch_hash": "h1", "test_results": {"t1": "fail", "t2": "pass", "t3": "pass"}},
            {"iteration": 2, "patch_hash": "h2", "test_results": {"t1": "pass", "t2": "fail", "t3": "pass"}},
            {"iteration": 3, "patch_hash": "h3", "test_results": {"t1": "fail", "t2": "fail", "t3": "fail"}},
        ], max_iterations=6)
        self.assertEqual(reg.action, "escalate_human")
        self.assertIn("t2", reg.regressed_tests)

        exhausted = evaluate_retry_budget([
            {"iteration": 1, "patch_hash": "h1", "test_results": {"t1": "fail"}},
            {"iteration": 2, "patch_hash": "h2", "test_results": {"t1": "fail"}},
        ], max_iterations=2)
        self.assertEqual(exhausted.action, "halt_budget_exhausted")

    def test_continue_and_invalid_inputs(self):
        cont = evaluate_retry_budget([
            {"iteration": 1, "patch_hash": "h1", "test_results": {"t1": "fail", "t2": "fail"}},
            {"iteration": 2, "patch_hash": "h2", "test_results": {"t1": "pass", "t2": "fail"}},
        ], max_iterations=5)
        self.assertEqual(cont.action, "continue")
        self.assertFalse(cont.should_halt)

        with self.assertRaises(RetryGovernorError):
            evaluate_retry_budget([])
        with self.assertRaises(RetryGovernorError):
            evaluate_retry_budget([{"iteration": 1}], max_iterations=0)

    def test_cli_demo_and_input_file(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["--demo", "--json"])
        self.assertEqual(rc, 0)
        demo = json.loads(buf.getvalue())
        self.assertEqual(demo["decisions"][0]["action"], "resolved")
        self.assertEqual(demo["decisions"][1]["action"], "quarantine_flaky")

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "runs.json"
            p.write_text(
                json.dumps({
                    "max_iterations": 4,
                    "iterations": [{"iteration": 1, "patch_hash": "x", "test_results": {"t": "pass"}}],
                }),
                encoding="utf-8",
            )
            out = io.StringIO()
            with redirect_stdout(out):
                rc2 = main(["--input", str(p), "--json"])
            self.assertEqual(rc2, 0)
            self.assertEqual(json.loads(out.getvalue())["action"], "resolved")


if __name__ == "__main__":
    unittest.main()

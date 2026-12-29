"""The graph harness uses the backend interpreter, never the optional judge."""
from importlib.util import find_spec
import unittest

from evals.graph_quality import CASES, compare, run_pack


class QualityTests(unittest.TestCase):
    def test_labelled_pack(self) -> None:
        self.assertEqual(len({case.name for case in CASES}), 15)
        self.assertEqual(sum(case.answerable for case in CASES), 10)

    def test_regression_detected_even_when_another_case_improves(self) -> None:
        before = [{"name": "a", "false_supported": 1}, {"name": "b", "false_supported": 0}]
        after = [{"name": "a", "false_supported": 0}, {"name": "b", "false_supported": 1}]
        self.assertEqual(compare(before, after), ["b"])
        with self.assertRaises(ValueError):
            compare(before, after[:1])

    @unittest.skipUnless(find_spec("langgraph"), "graph checks require backend dependencies")
    def test_pack_runs_offline(self) -> None:
        rows = run_pack()["runs"]
        self.assertEqual(len(rows), 15)
        by_name = {row["name"]: row for row in rows}
        self.assertEqual(by_name["latency"]["correct_supported"], 1)
        self.assertEqual(by_name["wrong_quantity"]["false_supported"], 0)
        self.assertEqual(by_name["negation"]["false_supported"], 0)
        self.assertTrue(by_name["extraction_failure"]["extraction_failure"])
        self.assertTrue(by_name["verifier_failure"]["verifier_failure"])
        self.assertEqual(sum(row["correct_supported"] for row in rows), 8)
        self.assertEqual(sum(row["false_supported"] for row in rows), 0)
        self.assertEqual(by_name["extraction_failure"]["claims"], 0)
        for name in ("extraction_failure", "verifier_failure"):
            self.assertEqual(by_name[name]["searches"], 1)
        for row in rows:
            self.assertLessEqual(row["model_attempts"], 12)
            self.assertLessEqual(row["searches"], 4)
            self.assertEqual(row["estimated_basic_credits"], row["searches"])

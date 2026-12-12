import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from transcript_fixtures import SCRIPTS, load_script

bench = load_script("harness-eval.py")
CASES = SCRIPTS / "tests" / "review-cases.json"


class HarnessEval(unittest.TestCase):
    def test_paired_replay(self):
        output = subprocess.check_output([
            sys.executable, SCRIPTS / "harness-eval.py", CASES, "retain-uncertain",
            "--", sys.executable, SCRIPTS / "tests" / "review-fixture.py",
        ])
        result = json.loads(output)
        self.assertEqual(result["delta"]["missed_bugs"], -1)
        self.assertEqual(result["delta"]["completed"], 1)
        self.assertEqual(result["delta"]["regressions"], 0)
        self.assertIsNone(result["delta"]["cost_usd"])
        self.assertGreater(result["on"]["duration_s"], 0)
        self.assertEqual(len(result["pairs"]), 2)

    def test_regression_is_a_lost_passing_check(self):
        before = dict(passed=["a", "b"], found=["bug"], cost_usd=1, duration_s=3)
        after = dict(passed=["b"], found=[], cost_usd=1.5, duration_s=4)
        pair = bench.score(dict(id="case", checks=["a", "b"], bugs=["bug"]), before, after)
        self.assertEqual(pair["lost_checks"], ["a"])
        self.assertEqual(pair["on"]["missed_bugs"], 1)
        self.assertEqual(pair["on"]["completed"], 0)
        self.assertEqual(pair["on"]["cost_usd"], 1.5)

    def test_cost_and_regressions_do_not_cancel_out(self):
        cases = json.loads(CASES.read_text())
        good = dict(passed=cases[0]["checks"], found=cases[0]["bugs"], cost_usd=1, duration_s=2)
        bad = dict(passed=[], found=[], cost_usd=2, duration_s=5)
        with patch.object(bench, "run", side_effect=[good, bad]):
            result = bench.compare(cases[:1], "example", ["runner"])
        self.assertEqual(result["delta"]["cost_usd"], 1)
        self.assertEqual(result["delta"]["duration_s"], 3)
        self.assertEqual(result["delta"]["regressions"], 2)
        self.assertEqual(result["pairs"][0]["new_misses"], ["stale-cache"])

    def test_upgrade_telemetry_preserves_unknowns_and_peak(self):
        cases = json.loads(CASES.read_text())
        old = dict(passed=[], found=[], cost_usd=None, duration_s=1, peak_ctx=120, cache_read=10)
        new = dict(old, peak_ctx=150, cache_read=20, cache_write=4)
        with patch.object(bench, "run", side_effect=[old, new, new, old]):
            result = bench.compare(cases, "upgrade", ["runner"])
        self.assertEqual(result["delta"]["peak_ctx"], 30)
        self.assertEqual(result["delta"]["cache_read"], 20)
        self.assertIsNone(result["delta"]["cache_write"])
        with self.assertRaises(ValueError):
            bench.metrics(cases[0], dict(old, peak_ctx=-1))

    def test_runner_error_aborts_pair(self):
        cases = json.loads(CASES.read_text())
        with self.assertRaises(subprocess.CalledProcessError):
            bench.compare(cases, "example", [sys.executable, "-c", "raise SystemExit(1)"])

    def test_invalid_results_are_not_scored(self):
        for bad in (dict(cost_usd=-1), dict(cost_usd=True), dict(cost_usd=float("nan")),
                    dict(passed="a"), dict(passed=["unknown"]), dict(found=None)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                row = dict(passed=["a"], found=[], cost_usd=None, duration_s=1)
                bench.score(dict(id="x", checks=["a"], bugs=[]), row, {**row, **bad})

    def test_reject_empty_and_duplicate_cases(self):
        case = dict(id="x", checks=["a"], bugs=[], task="test")
        for cases in ([], [case, case], [{**case, "checks": []}]):
            with self.assertRaises(ValueError):
                bench.validate(cases)

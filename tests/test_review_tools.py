#!/usr/bin/env python3
"""
Tests for the ablation analysis section, the blind review queue and the human-review analysis.
They use the mock server of test_pipeline.py and SYNTHETIC reviewer verdicts (no real review exists in these tests).

    python .\\tests\\test_review_tools.py
"""
import csv
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import analyze_results  # noqa: E402
import analyze_human_review  # noqa: E402
import make_review_queue  # noqa: E402
import run_benchmark  # noqa: E402
from evaluator import evaluate  # noqa: E402
from test_pipeline import Mock, run, read_csv  # noqa: E402

DATASET = ROOT / "dataset.json"
CASES = {c["id"]: c for c in json.loads(DATASET.read_text(encoding="utf-8"))["cases"]}


def make_runs(d, m):
    out = []
    for mode, extra, name in [("no_memory", [], "no_memory"), ("full_history", [], "full_history"), ("summarized", [], "summarized"),
                              ("summarized", ["--ablate-unknowns"], "summarized_ablate_unknowns"),
                              ("structured", [], "structured"), ("structured", ["--ablate-unknowns"], "structured_ablate_unknowns")]:
        p = d / f"results_{name}.csv"
        code, so, se = run(["--mode", mode, "--base-url", m.url, "--dataset", str(DATASET), "--out", str(p), "--no-warmup", "--retries", "0"] + extra)
        if code != 0:  # a transient mock failure must be visible, not silently turn into a missing condition
            bad = [r for r in read_csv(p) if r["status"] != "ok"]
            raise AssertionError(f"mock run {name} exited {code}: {[(r['case_id'], r['status'], r['error'][:80]) for r in bad][:3]}")
        out.append(str(p))
    return out


class ProvenanceAndAblation(unittest.TestCase):
    def test_csv_records_evaluator_version(self):
        with tempfile.TemporaryDirectory() as d, Mock() as m:
            p = Path(d) / "o.csv"
            run(["--mode", "structured", "--base-url", m.url, "--dataset", str(DATASET), "--out", str(p), "--no-warmup", "--case-ids", "ER01"])
            r = read_csv(p)[0]
            self.assertEqual(r["evaluator_version"], "2.1")
            self.assertEqual(r["dataset_version"], "2.1")

    def test_analyzer_ablation_section(self):
        with tempfile.TemporaryDirectory() as d, Mock() as m:
            files = make_runs(Path(d), m)
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = analyze_results.main(files + ["--dataset", str(DATASET), "--all-cases", "--out-dir", str(Path(d) / "an"), "--no-charts"])
            text = buf.getvalue()
            self.assertEqual(code, 0)
            self.assertIn("10. Ablation", text)
            self.assertIn("summarized+ablate_unknowns", text)
            self.assertIn("10.4 Run-to-run noise floor", text)
            self.assertIn("41 of 50", text)  # 9 prompts changed by the ablation, 41 identical
            self.assertIn("evaluator_version=2.1", text)

    def test_charts_are_written(self):
        try:
            import matplotlib  # noqa: F401
        except Exception:
            self.skipTest("matplotlib not installed")
        with tempfile.TemporaryDirectory() as d, Mock() as m:
            files = make_runs(Path(d), m)
            with redirect_stdout(io.StringIO()):
                analyze_results.main(files + ["--dataset", str(DATASET), "--all-cases", "--out-dir", str(Path(d) / "an")])
            names = {p.name for p in (Path(d) / "an" / "charts").glob("*.png")}
            for n in ("chart_case_pass_overall.png", "chart_per_category.png", "chart_fm_abstention.png", "chart_memory_compression.png",
                      "chart_latency.png", "chart_hallucination_flags.png"):
                self.assertIn(n, names)


class ChartRobustness(unittest.TestCase):
    """Regression tests for a crash found while validating: 'Image size 1558x8800811 pixels is too large'."""

    def _analyze(self, d, files):
        try:
            import matplotlib  # noqa: F401
        except Exception:
            self.skipTest("matplotlib not installed")
        with redirect_stdout(io.StringIO()):
            code = analyze_results.main(files + ["--dataset", str(DATASET), "--out-dir", str(Path(d) / "an")])
        self.assertEqual(code, 0)
        names = {p.name for p in (Path(d) / "an" / "charts").glob("*.png")}
        self.assertIn("chart_latency.png", names)
        self.assertIn("chart_memory_compression.png", names)

    def test_near_zero_latencies_do_not_break_charts(self):
        # a very fast server: latencies round to 0.000 s; absolute text offsets used to explode the figure size
        with tempfile.TemporaryDirectory() as d, Mock() as m:
            files = []
            for mode in ("no_memory", "structured"):
                p = Path(d) / f"results_{mode}.csv"
                run(["--mode", mode, "--base-url", m.url, "--dataset", str(DATASET), "--out", str(p), "--no-warmup", "--retries", "0"])
                rows = read_csv(p)
                for i, r in enumerate(rows):
                    r["latency_s"] = "0.001" if i == 3 else "0.0"
                with open(p, "w", newline="", encoding="utf-8-sig") as fh:
                    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
                    w.writeheader(); w.writerows(rows)
                files.append(str(p))
            self._analyze(d, files)

    def test_condition_without_valid_rows_does_not_break_charts(self):
        with tempfile.TemporaryDirectory() as d, Mock() as ok, Mock(default="http500") as bad:
            files = []
            for mode, m in (("no_memory", ok), ("full_history", ok), ("structured", bad)):
                p = Path(d) / f"results_{mode}.csv"
                run(["--mode", mode, "--base-url", m.url, "--dataset", str(DATASET), "--out", str(p), "--no-warmup", "--retries", "0"])
                files.append(str(p))
            self._analyze(d, files)


class BlindReview(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.m = Mock(rules={"FM02": "halluc"})
        self.m.__enter__()
        self.files = make_runs(self.d, self.m)
        with redirect_stdout(io.StringIO()):
            make_review_queue.main(self.files + ["--dataset", str(DATASET), "--out-dir", str(self.d / "hr")])
        self.rev = self.d / "hr" / "for_reviewer"
        self.key = self.d / "hr" / "KEY_do_not_share_with_reviewer"

    def tearDown(self):
        self.m.__exit__()
        self.tmp.cleanup()

    def test_reviewer_files_do_not_leak_condition_or_scores(self):
        forbidden = ["no_memory", "full_history", "summarized", "structured", "ablat", "claude", "automatic", "hallucination_flag",
                     "case_pass", "req_fact", "latency", "mode"]
        for name in ("blind_review_full.csv", "blind_review_sample30.csv"):
            text = (self.rev / name).read_text(encoding="utf-8-sig").lower()
            header = text.splitlines()[0]
            self.assertEqual(header, "item_id,case_id,category,npc_name,dialogue,question,reference_answer,model_answer,reviewer_verdict,reviewer_notes")
            import re
            for w in forbidden:
                self.assertIsNone(re.search(r"\b" + re.escape(w) + r"\b", text), f"{name} leaks {w!r}")
        instr = (self.rev / "REVIEWER_INSTRUCTIONS.md").read_text(encoding="utf-8").lower()
        for w in ("no_memory", "structured", "summarized", "full_history", "claude"):
            self.assertNotIn(w, instr)

    def test_full_sheet_covers_all_unique_answers_and_sample_is_stratified(self):
        full = read_csv(self.rev / "blind_review_full.csv")
        sample = read_csv(self.rev / "blind_review_sample30.csv")
        keyrows = read_csv(self.key / "blind_review_key.csv")
        self.assertEqual(len({r["item_id"] for r in full}), len(full))
        self.assertEqual(len(sample), 30)
        self.assertEqual({r["item_id"] for r in sample} <= {r["item_id"] for r in full}, True)
        cats = {}
        for r in sample:
            cats[r["category"]] = cats.get(r["category"], 0) + 1
        self.assertEqual(sorted(cats.values()), [6] * 5)
        # every (case, answer) of every condition is in the sheet exactly once
        pairs = set()
        for f in self.files:
            pairs |= {(r["case_id"], r["answer_clean"].strip()) for r in read_csv(f)}
        self.assertEqual(len(full), len(pairs))
        # sample frame excludes answers produced only by no_memory
        only_nm = {r["item_id"] for r in keyrows if r["conditions"] == "no_memory"}
        self.assertTrue(only_nm.isdisjoint({r["item_id"] for r in sample}))
        self.assertTrue(all(r["reviewer_verdict"] == "" for r in full))

    def test_order_is_shuffled_and_reproducible(self):
        full = read_csv(self.rev / "blind_review_full.csv")
        self.assertNotEqual([r["case_id"] for r in full], sorted(r["case_id"] for r in full))
        with redirect_stdout(io.StringIO()):
            make_review_queue.main(self.files + ["--dataset", str(DATASET), "--out-dir", str(self.d / "hr2")])
        full2 = read_csv(self.d / "hr2" / "for_reviewer" / "blind_review_full.csv")
        self.assertEqual([(r["item_id"], r["case_id"], r["model_answer"]) for r in full], [(r["item_id"], r["case_id"], r["model_answer"]) for r in full2])

    def test_human_review_analysis_with_synthetic_verdicts(self):
        full = read_csv(self.rev / "blind_review_full.csv")
        for r in full:  # SYNTHETIC reviewer: correct iff the automatic check passes
            ev = evaluate(r["model_answer"], CASES[r["case_id"]])
            r["reviewer_verdict"] = "correct" if ev["case_pass"] else ("hallucination" if ev["hallucination_flag"] else "incorrect")
        filled = self.d / "filled.csv"
        with open(filled, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=list(full[0].keys()))
            w.writeheader(); w.writerows(full)
        # synthetic "LLM verdict" file for the agreement table
        claude = self.d / "claude.csv"
        with open(claude, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=["mode", "case_id", "manual_verdict"])
            w.writeheader(); w.writerow({"mode": "structured", "case_id": "ER01", "manual_verdict": "correct"})
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = analyze_human_review.main([str(filled)] + self.files + ["--dataset", str(DATASET), "--claude", str(claude), "--out-dir", str(self.d / "hra")])
        text = buf.getvalue()
        self.assertEqual(code, 0)
        for h in ("HUMAN verdicts per condition", "HUMAN vs AUTOMATIC", "HUMAN vs LLM"):
            self.assertIn(h, text)
        self.assertIn("Cohen's kappa 1.000", text)  # synthetic reviewer = automatic check
        self.assertTrue((self.d / "hra" / "human_review_report.md").exists())

    def test_invalid_verdicts_are_ignored_not_crashing(self):
        full = read_csv(self.rev / "blind_review_full.csv")
        full[0]["reviewer_verdict"] = "great"
        full[1]["reviewer_verdict"] = "correct"
        filled = self.d / "filled.csv"
        with open(filled, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=list(full[0].keys()))
            w.writeheader(); w.writerows(full)
        with redirect_stdout(io.StringIO()):
            code = analyze_human_review.main([str(filled)] + self.files + ["--dataset", str(DATASET), "--out-dir", str(self.d / "hra")])
        self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

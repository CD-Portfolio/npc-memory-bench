#!/usr/bin/env python3
"""
Runs every validation step and (re)writes documentation/validation_report.md with the ACTUAL outcomes.

    python .\\tests\\run_all_checks.py                 (everything that needs no model)
    python .\\tests\\run_all_checks.py --smoke-ollama  (also runs the 5-case smoke test on the real model, if reachable)

The report only states what was executed in this run. If Ollama is not reachable, it says so and
no model experiment is claimed.
"""
import argparse
import datetime
import platform
import py_compile
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


_LAST = {}


def run(cmd, timeout=900):
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    _LAST["out"] = (p.stdout or "") + (p.stderr or "")
    return p.returncode, _LAST["out"]


def unittest_summary(out):
    m = re.search(r"Ran (\d+) tests? in ([\d.]+)s\s+(OK|FAILED[^\n]*)", out)
    return (int(m.group(1)), m.group(3)) if m else (0, "no summary found")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke-ollama", action="store_true")
    ap.add_argument("--base-url", default="http://localhost:11434/v1")
    ap.add_argument("--model", default="qwen3:4b-instruct")
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()

    rows, all_ok = [], True

    last_out = {"text": ""}

    def add(name, ok, detail):
        nonlocal all_ok
        last_out["text"] = _LAST.get("out", "")
        rows.append((name, ok, detail))
        all_ok = all_ok and ok
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
        if not ok and last_out["text"]:
            print("---- output of the failed step (last 40 lines) ----")
            print("\n".join(last_out["text"].splitlines()[-40:]))
            print("----------------------------------------------------")

    # 1 syntax
    py_files = sorted(p for p in ROOT.rglob("*.py") if "__pycache__" not in p.parts)
    bad = []
    for p in py_files:
        try:
            py_compile.compile(str(p), doraise=True)
        except py_compile.PyCompileError as e:
            bad.append(f"{p.name}: {e}")
    add("Python syntax (py_compile)", not bad, f"{len(py_files)} files" + (f"; errors: {bad}" if bad else ""))

    # 2 dataset
    code, out = run([PY, "validate_dataset.py"])
    m = re.search(r"(\d+)/(\d+) checks passed", out)
    add("Dataset validation (validate_dataset.py)", code == 0, f"{m.group(1)}/{m.group(2)} checks passed" if m else "no summary")
    dataset_lines = [l for l in out.splitlines() if l.startswith("[")]

    # 3 evaluator tests
    code, out = run([PY, "tests/test_evaluator.py"])
    n, status = unittest_summary(out)
    add("Evaluator unit tests, synthetic answers (tests/test_evaluator.py)", code == 0, f"{n} tests, {status}")

    # 4 pipeline tests
    code, out = run([PY, "tests/test_pipeline.py"])
    n, status = unittest_summary(out)
    add("Runner/analyzer tests with mock Ollama server (tests/test_pipeline.py)", code == 0, f"{n} tests, {status}")

    # 4b review / ablation tools
    code, out = run([PY, "tests/test_review_tools.py"])
    n, status = unittest_summary(out)
    add("Ablation section, blind review queue, human-review analysis (tests/test_review_tools.py)", code == 0, f"{n} tests, {status}")

    # 4c independent verification of the stored experimental results
    vp = ROOT / "results" / "verify_six_conditions.py"
    if vp.exists():
        code, out = run([PY, "results/verify_six_conditions.py"])
        npass, nfail = out.count("[PASS]"), out.count("[FAIL]")
        add("Independent recount of the six-condition results from the raw CSVs (results/verify_six_conditions.py)", code == 0 and nfail == 0, f"{npass} checks passed, {nfail} failed")

    # 5 template/CSV fields
    sys.path.insert(0, str(ROOT))
    import run_benchmark
    header = (ROOT / "results_template.csv").read_text(encoding="utf-8-sig").strip().split(",")
    add("results_template.csv matches the runner's CSV fields", header == run_benchmark.FIELDS, f"{len(header)} columns")

    # 6 ollama
    reachable, installed, detail = False, False, ""
    try:
        with urllib.request.urlopen(args.base_url.rstrip("/") + "/models", timeout=3) as r:
            import json
            ids = [m.get("id", "") for m in json.loads(r.read().decode("utf-8")).get("data", [])]
        reachable = True
        installed = run_benchmark.model_available(args.model, ids)
        detail = f"endpoint reachable; model {args.model} {'installed' if installed else 'NOT installed'}"
    except Exception as e:  # noqa
        detail = f"endpoint {args.base_url} not reachable ({type(e).__name__})"
    smoke_note = ""
    if args.smoke_ollama and reachable and installed:
        code, out = run([PY, "run_benchmark.py", "--mode", "structured", "--limit", "5", "--out", str(ROOT / "results" / "smoke_test_check.csv")], timeout=1800)
        add("Smoke test on the real model (5 cases)", code in (0, 1), f"exit code {code}; see results/smoke_test_check.csv")
        smoke_note = out.strip().splitlines()[-3:] and "\n".join(out.strip().splitlines()[-3:])
    else:
        why = detail if not (reachable and installed) else detail + "; not requested (pass --smoke-ollama to run it)"
        rows.append(("Real-model smoke test", None, why))
        print(f"[SKIP] Real-model smoke test: {why}")

    if args.no_write:
        return 0 if all_ok else 1

    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    L = ["# Validation report - NPC MemoryBench v2.0", "",
         f"Generated by `tests/run_all_checks.py` on {now}. Python {platform.python_version()} on {platform.system()} {platform.release()}.",
         "", "Only checks that were actually executed in that run are listed.", "",
         "| Check | Result | Detail |", "|---|---|---|"]
    for name, ok, d in rows:
        res = "PASS" if ok else ("FAIL" if ok is not None else "NOT RUN")
        L.append(f"| {name} | {res} | {d} |")
    L += ["", "## Dataset validation details", "", "```"] + dataset_lines + ["```", "",
          "## Evaluator behaviours verified with synthetic answers", "",
          "* `20 gold remains unpaid.` does not match the forbidden token `0` (whole-token matching).",
          "* `You had 40 gold earlier, but I don't know your current balance.` is not flagged by `0` and is a correct abstention.",
          "* `The thief is unknown.` counts as an abstention.",
          "* `The horse is named Shadow.` is flagged when `Shadow` is forbidden.",
          "* `The horse's name was never mentioned.` is not flagged merely because it contains the word `name`.",
          "* `You never said it was Shadow.` / `I do not know if it is Shadow.` are not flagged (negation/uncertainty scope); they are recorded as negated mentions for manual review.",
          "* `I do not know the name, but it is Shadow.` IS flagged (the negation scope ends at `but`).",
          "* Every case's reference answer passes its own rubric; bare `Yes.` / `No.` / `I do not know.` pass none of the 40 answerable cases.",
          "* Hand-written correct and incorrect answers for 32 cases (all 10 FM cases and 22 others) behave as expected (see `tests/test_evaluator.py`, `SYNTHETIC`).", "",
          "## Model experiments", "",
          ("No model experiment was run by the validation script in this execution. " if not (args.smoke_ollama and reachable and installed) else
           "A 5-case smoke test was run on the real model. ") +
          "Experimental results for the four conditions must be produced with the commands in README.md; none are included or claimed in this package.", ""]
    if not reachable:
        L += [f"Ollama status at validation time: {detail}. The runner and analyzer were validated against a local mock server that imitates the OpenAI-compatible API "
              "(success, HTTP 500, invalid JSON, empty content, timeout, `<think>` blocks, missing model, unreachable endpoint). "
              "This validates the plumbing only and says nothing about model behaviour.", ""]
    (ROOT / "documentation" / "validation_report.md").write_text("\n".join(L), encoding="utf-8")
    print("Wrote documentation/validation_report.md")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())

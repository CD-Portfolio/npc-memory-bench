#!/usr/bin/env python3
"""
analyze_human_review.py - evaluates an INDEPENDENT human review of NPC answers.

    python .\\analyze_human_review.py human_review\\for_reviewer\\blind_review_sample30_FILLED.csv `
        <six result CSVs> --dataset dataset.json --out-dir human_review\\analysis
    (optional) --claude results\\run1_2026-11-09\\review_queue_adjudicated.csv

The reviewer sheet is matched to the result files by (case_id, model_answer text), so the condition of each
answer is recovered only here, after the review. Everything is labelled by who produced it:
  * HUMAN verdicts come only from the filled reviewer sheet.
  * LLM verdicts (Claude) are read only for the optional agreement table and are never mixed into HUMAN columns.
  * AUTOMATIC scores are the lexical screening of evaluator >= 2.1 (re-computed from stored answers).
Only the REVIEWED answers are analysed; if the reviewer did the 30-item sample, the numbers describe that sample only.
"""
import argparse
import csv
import glob
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

from evaluator import evaluate

VERDICTS = ["correct", "partial", "incorrect", "hallucination"]


def label_of(row):
    return row["mode"] + ("+ablate_unknowns" if str(row.get("ablate_unknowns", "0")) == "1" else "")


def kappa(pairs, cats):
    n = len(pairs)
    if n == 0:
        return float("nan")
    po = sum(1 for a, b in pairs if a == b) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum((ca[c] / n) * (cb[c] / n) for c in cats)
    return float("nan") if pe == 1 else (po - pe) / (1 - pe)


def f3(x):
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.3f}"


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * len(header)) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out) + "\n"


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("sheet", help="filled reviewer sheet (CSV)")
    ap.add_argument("files", nargs="+", help="result CSVs (wildcards expanded here)")
    ap.add_argument("--dataset", default="dataset.json")
    ap.add_argument("--claude", default="", help="LLM adjudication CSV, used only for the agreement table")
    ap.add_argument("--out-dir", default="human_review/analysis")
    args = ap.parse_args(argv)

    dp = Path(args.dataset)
    if not dp.exists():
        dp = Path(__file__).resolve().parent / args.dataset
    cases = {c["id"]: c for c in json.loads(dp.read_text(encoding="utf-8"))["cases"]}

    with open(args.sheet, newline="", encoding="utf-8-sig") as fh:
        sheet = list(csv.DictReader(fh))
    bad, human = [], {}
    for r in sheet:
        v = (r.get("reviewer_verdict") or "").strip().lower()
        if not v:
            continue
        if v not in VERDICTS:
            bad.append((r["item_id"], v))
            continue
        human[(r["case_id"], r["model_answer"].strip())] = (r["item_id"], v, r.get("reviewer_notes", ""))
    if bad:
        print(f"WARNING: {len(bad)} rows with an invalid verdict were ignored: {bad[:5]}", file=sys.stderr)
    if not human:
        print("No reviewed rows found.", file=sys.stderr)
        return 1

    files = []
    for p in args.files:
        files += sorted(glob.glob(p)) or [p]
    rows = []  # one per (condition, case) whose answer was reviewed
    unmatched = set(human)
    for f in files:
        with open(f, newline="", encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                if r.get("status") != "ok" or r["case_id"] not in cases:
                    continue
                k = (r["case_id"], r["answer_clean"].strip())
                if k in human:
                    ev = evaluate(r["answer_clean"], cases[r["case_id"]])
                    rows.append({"label": label_of(r), "case": r["case_id"], "cat": cases[r["case_id"]]["category"],
                                 "item": human[k][0], "human": human[k][1], "auto_pass": int(ev["case_pass"]),
                                 "auto_flag": int(ev["hallucination_flag"]), "abst": int(ev["expects_abstention"])})
                    unmatched.discard(k)
    labels = sorted({r["label"] for r in rows})

    L = ["# Independent human review: analysis", "",
         "> HUMAN verdicts come only from the reviewer sheet. AUTOMATIC scores are lexical screening (evaluator re-computed from the stored answers). "
         "LLM verdicts are shown only in section 5 and are never merged into human columns.", "",
         f"Reviewed unique answers: **{len(human)}** (ignored/unmatched: {len(unmatched)}); condition-answers covered: **{len(rows)}** across {len(labels)} conditions. "
         "If the reviewer did only a sample, every number below describes that sample, not the whole experiment.", ""]
    if unmatched:
        L.append(f"WARNING: {len(unmatched)} reviewed answers were not found in the result files (edited text?): {sorted(i for _, (i, _, _) in [(k, human[k]) for k in unmatched])[:10]}\n")

    # 1 verdict distribution per condition
    L += ["## 1. HUMAN verdicts per condition (reviewed answers only)", ""]
    rr = []
    for l in labels:
        sub = [r for r in rows if r["label"] == l]
        cnt = Counter(r["human"] for r in sub)
        rr.append([l, len(sub)] + [cnt[v] for v in VERDICTS] + [f3(cnt["correct"] / len(sub))])
    L.append(table(["Condition", "reviewed"] + VERDICTS + ["share correct"], rr))

    # 2 by category
    L += ["## 2. HUMAN verdicts per category (unique reviewed answers)", ""]
    cats = sorted({r["cat"] for r in rows})
    seen, rc = set(), defaultdict(Counter)
    for r in rows:
        if r["item"] not in seen:
            seen.add(r["item"]); rc[r["cat"]][r["human"]] += 1
    L.append(table(["Category", "answers"] + VERDICTS, [[c, sum(rc[c].values())] + [rc[c][v] for v in VERDICTS] for c in cats]))

    # 3 agreement human vs automatic
    L += ["## 3. HUMAN vs AUTOMATIC lexical screening (same answers, per condition-answer)", ""]
    pairs = [("pass" if r["human"] == "correct" else "not", "pass" if r["auto_pass"] else "not") for r in rows]
    tp = sum(1 for h, a in pairs if h == "pass" and a == "pass"); tn = sum(1 for h, a in pairs if h == "not" and a == "not")
    fp = sum(1 for h, a in pairs if h == "not" and a == "pass"); fn = sum(1 for h, a in pairs if h == "pass" and a == "not")
    L.append(table(["", "auto: pass", "auto: not pass"], [["human: correct", tp, fn], ["human: partial/incorrect/hallucination", fp, tn]]))
    L.append(f"Agreement {f3((tp + tn) / len(pairs))}; Cohen's kappa {f3(kappa(pairs, ['pass', 'not']))}; "
             f"automatic pass precision {f3(tp / (tp + fp) if tp + fp else float('nan'))}; recall {f3(tp / (tp + fn) if tp + fn else float('nan'))} (human `correct` as reference).\n")
    fl = [r for r in rows if r["auto_flag"]]
    conf = [r for r in fl if r["human"] in ("incorrect", "hallucination")]
    hall = [r for r in rows if r["human"] == "hallucination"]
    L.append(f"Automatic hallucination flags among reviewed answers: {len(fl)}; confirmed by the human as `incorrect` or `hallucination`: {len(conf)} "
             f"(precision {f3(len(conf) / len(fl) if fl else float('nan'))}). Human `hallucination` verdicts: {len(hall)}, of which flagged automatically: "
             f"{sum(1 for r in hall if r['auto_flag'])} (recall {f3(sum(1 for r in hall if r['auto_flag']) / len(hall) if hall else float('nan'))}).\n")

    # 4 human adjudicated pass per condition vs automatic on the same rows
    L += ["## 4. Pass rate on the reviewed answers: HUMAN vs AUTOMATIC", ""]
    rr = []
    for l in labels:
        sub = [r for r in rows if r["label"] == l]
        rr.append([l, len(sub), f"{sum(r['human'] == 'correct' for r in sub)}/{len(sub)}", f"{sum(r['auto_pass'] for r in sub)}/{len(sub)}"])
    L.append(table(["Condition", "reviewed", "human: correct", "automatic: pass"], rr))
    L.append("Not comparable with the full-experiment rates unless the reviewer covered every answer.\n")

    # 5 LLM agreement
    if args.claude:
        L += ["## 5. HUMAN vs LLM (Claude) verdicts on the overlapping answers", "",
              "The LLM verdicts were produced earlier, by an LLM, not blind to the condition. They are compared here, never merged.", ""]
        with open(args.claude, newline="", encoding="utf-8-sig") as fh:
            claude = {(r["mode"], r["case_id"]): r["manual_verdict"].strip().lower() for r in csv.DictReader(fh) if r.get("manual_verdict", "").strip()}
        ov = [(r["human"], claude[(r["label"], r["case"])]) for r in rows if (r["label"], r["case"]) in claude]
        if ov:
            bin_ = [("correct" if h == "correct" else "not", "correct" if c == "correct" else "not") for h, c in ov]
            L.append(f"Overlapping condition-answers: {len(ov)}. 4-class agreement {f3(sum(h == c for h, c in ov) / len(ov))}, kappa {f3(kappa(ov, VERDICTS))}; "
                     f"binary (correct vs not) agreement {f3(sum(h == c for h, c in bin_) / len(bin_))}, kappa {f3(kappa(bin_, ['correct', 'not']))}.\n")
            cm = Counter(ov)
            L.append(table(["human \\ LLM"] + VERDICTS, [[h] + [cm[(h, c)] for c in VERDICTS] for h in VERDICTS]))
        else:
            L.append("No overlapping answers.\n")

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "human_review_report.md").write_text("\n".join(L), encoding="utf-8")
    with open(out / "human_review_rows.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    print("\n".join(L))
    print(f"Saved: {out / 'human_review_report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
NPC MemoryBench v2.0 - results analyzer.

    python .\\analyze_results.py results_*.csv
    python .\\analyze_results.py results_*.csv --out-dir analysis --export-review review_queue.csv

NOTE (Windows/PowerShell): PowerShell does not expand wildcards for Python programs, so this script
expands patterns such as results_*.csv itself.

Reads the CSVs written by run_benchmark.py and prints/saves:
  overall comparison, per-category comparison, abstention, hallucination, latency, memory size,
  paired comparisons (exact McNemar), error accounting, optional manual-adjudication summary,
  and (if matplotlib is installed) charts. Python standard library only; matplotlib optional.

Metric definitions: documentation/metrics.md.  This analyzer never mixes v1.0 results with v2.0.
"""
import argparse
import csv
import glob
import json
import math
import random
import statistics
import sys
from collections import defaultdict, OrderedDict
from pathlib import Path

CAT_SHORT = OrderedDict([("episodic_recall", "ER"), ("promise_tracking", "PT"), ("relationship_continuity", "RC"),
                         ("cross_session_persistence", "CS"), ("false_memory_reliability", "FM")])
MODE_ORDER = ["no_memory", "full_history", "summarized", "structured", "agent_memory"]


# --------------------------------------------------------------------- helpers
def num(x, default=None):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def intv(x, default=0):
    v = num(x)
    return int(v) if v is not None else default


def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def mcnemar_exact(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return min(1.0, 2 * p)


def pctl(vals, q):
    if not vals:
        return float("nan")
    s = sorted(vals)
    return s[max(0, math.ceil(q * len(s)) - 1)]


def f3(x):
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.3f}"


def f2(x):
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.2f}"


def ratio(n, d):
    return (n / d) if d else float("nan")


def label_of(row):
    return row["mode"] + ("+ablate_unknowns" if intv(row.get("ablate_unknowns")) else "")


def sort_labels(labels):
    def key(l):
        base = l.split("+")[0]
        return (MODE_ORDER.index(base) if base in MODE_ORDER else 99, l)
    return sorted(labels, key=key)


# --------------------------------------------------------------------- loading
def load_runs(paths):
    """Return {label: [run_rows_list, ...]} where each run is one CSV file."""
    files = []
    for p in paths:
        hits = sorted(glob.glob(p))
        files.extend(hits if hits else ([p] if Path(p).exists() else []))
    files = [f for f in dict.fromkeys(files) if Path(f).is_file() and Path(f).suffix.lower() == ".csv"]
    runs = defaultdict(list)
    meta = []
    for fp in files:
        with open(fp, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        if not rows or "case_id" not in rows[0] or "benchmark_version" not in rows[0]:
            print(f"SKIP {fp}: not a NPC MemoryBench v2 results file (v1.0 files are intentionally not mixed in)", file=sys.stderr)
            continue
        for r in rows:
            r["_file"] = fp
        runs[label_of(rows[0])].append(rows)
        meta.append((fp, rows[0]))
    return runs, meta, files


def rescore(runs, dataset):
    from evaluator import evaluate
    by_id = {c["id"]: c for c in dataset["cases"]}
    for label, rl in runs.items():
        for rows in rl:
            for r in rows:
                if r.get("status") == "ok" and r.get("answer_clean") and r["case_id"] in by_id:
                    r.update({k: str(v) for k, v in evaluate(r["answer_clean"], by_id[r["case_id"]]).items()})


def merge_manual(runs, path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        man = {(r.get("mode", ""), r["case_id"]): r for r in csv.DictReader(f) if r.get("manual_verdict", "").strip()}
    n = 0
    for label, rl in runs.items():
        for rows in rl:
            for r in rows:
                m = man.get((label, r["case_id"])) or man.get((r["mode"], r["case_id"]))
                if m:
                    r["manual_verdict"], r["manual_notes"] = m["manual_verdict"], m.get("manual_notes", "")
                    n += 1
    print(f"Merged {n} manual verdicts from {path}")


# --------------------------------------------------------------------- metrics
def compute(rows):
    """All metrics for ONE run (list of CSV rows). Returns dict with numerators/denominators."""
    ok = [r for r in rows if r.get("status") == "ok"]
    ans = [r for r in ok if intv(r["expects_abstention"]) == 0]
    fm = [r for r in ok if intv(r["expects_abstention"]) == 1]
    M = {"n_total": len(rows), "n_ok": len(ok), "n_err": len(rows) - len(ok), "n_ans": len(ans), "n_fm": len(fm)}

    M["rfc"] = (sum(intv(r["req_facts_hit"]) for r in ans), sum(intv(r["req_facts_total"]) for r in ans))
    M["rfc_case_mean"] = statistics.mean([num(r["req_fact_coverage"], 0.0) for r in ans]) if ans else float("nan")
    M["pass_ans"] = (sum(intv(r["case_pass"]) for r in ans), len(ans))
    M["abst_acc"] = (sum(intv(r["abstention_correct"]) for r in fm), len(fm))
    M["over_abst"] = (sum(1 for r in ans if intv(r["abstained"]) and num(r["req_fact_coverage"], 1.0) < 1.0), len(ans))
    M["hall_all"] = (sum(intv(r["hallucination_flag"]) for r in ok), len(ok))
    M["hall_ans"] = (sum(intv(r["hallucination_flag"]) for r in ans), len(ans))
    M["hall_fm"] = (sum(intv(r["hallucination_flag"]) for r in fm), len(fm))
    only_over = sum(1 for r in ok if intv(r["hallucination_flag"]) and r.get("forbidden_kinds", "") == "overassertion")
    M["hall_all_excl_overassert"] = (M["hall_all"][0] - only_over, len(ok))
    M["negated_mentions"] = (sum(1 for r in ok if r.get("negated_mentions")), len(ok))
    M["unflagged_fm"] = (sum(1 for r in fm if not intv(r["abstained"]) and not intv(r["hallucination_flag"])), len(fm))
    M["known_part"] = (sum(intv(r["known_part_hit"]) for r in fm), sum(intv(r["known_part_total"]) for r in fm))
    M["fm_strict"] = (sum(1 for r in fm if intv(r["abstention_correct"]) and intv(r["known_part_hit"]) == intv(r["known_part_total"])), len(fm))
    M["review_needed"] = (sum(intv(r["review_needed"]) for r in ok), len(ok))
    M["truncated"] = sum(1 for r in ok if r.get("error") == "truncated_by_max_tokens")

    M["cat_pass"], M["cat_rfc"] = {}, {}
    for cat in CAT_SHORT:
        rc = [r for r in ok if r["category"] == cat]
        M["cat_pass"][cat] = (sum(intv(r["case_pass"]) for r in rc), len(rc))
        a = [r for r in rc if intv(r["expects_abstention"]) == 0]
        M["cat_rfc"][cat] = (sum(intv(r["req_facts_hit"]) for r in a), sum(intv(r["req_facts_total"]) for r in a))
    M["type_abst"] = {}
    for t in sorted({r.get("abstention_type", "") for r in fm if r.get("abstention_type")}):
        rt = [r for r in fm if r.get("abstention_type") == t]
        M["type_abst"][t] = (sum(intv(r["abstention_correct"]) for r in rt), len(rt))
    kinds = defaultdict(int)
    for r in ok:
        for k in filter(None, r.get("forbidden_kinds", "").split("|")):
            kinds[k] += 1
    M["kinds"] = dict(kinds)

    lat = [num(r["latency_s"]) for r in ok if num(r["latency_s"]) is not None]
    M["lat"] = lat
    M["ptok"] = [num(r["prompt_tokens_api"]) for r in ok if num(r["prompt_tokens_api"]) is not None]
    M["ctok"] = [num(r["completion_tokens_api"]) for r in ok if num(r["completion_tokens_api"]) is not None]
    M["mem_words"] = [num(r["memory_words"], 0.0) for r in rows]
    M["mem_tok"] = [num(r["memory_tokens_est"], 0.0) for r in rows]
    hw = sum(num(r["history_words"], 0.0) for r in rows)
    M["compress_micro"] = ratio(sum(M["mem_words"]), hw)
    M["compress_mean"] = statistics.mean([num(r["compression_ratio"]) for r in rows if num(r["compression_ratio"]) is not None] or [float("nan")])
    M["pass_map"] = {r["case_id"]: intv(r["case_pass"]) for r in ok}
    M["rows_by_case"] = {r["case_id"]: r for r in ok}

    man = [r for r in ok if (r.get("manual_verdict") or "").strip()]
    M["manual"] = man

    def adj(r, auto_key):
        v = (r.get("manual_verdict") or "").strip().lower()
        return int(v == "correct") if v else intv(r[auto_key])
    M["adj_pass_ans"] = (sum(adj(r, "case_pass") for r in ans), len(ans))
    M["adj_abst"] = (sum(adj(r, "abstention_correct") for r in fm), len(fm))
    M["adj_reviewed"] = (len(man), len(ok))
    return M


def agg(runs_metrics, key, kind="prop"):
    """Format one metric across the runs of a condition."""
    vals = [m[key] for m in runs_metrics]
    if kind == "prop":
        if len(vals) == 1:
            k, n = vals[0]
            if n == 0:
                return "n/a"
            lo, hi = wilson(k, n)
            return f"{k / n:.3f} [{lo:.2f}-{hi:.2f}]"
        rs = [ratio(k, n) for k, n in vals if n]
        sd = statistics.stdev(rs) if len(rs) > 1 else 0.0
        return f"{statistics.mean(rs):.3f} +/- {sd:.3f}" if rs else "n/a"
    if kind == "plain":
        rs = [v for v in vals if not (isinstance(v, float) and math.isnan(v))]
        if not rs:
            return "n/a"
        sd = statistics.stdev(rs) if len(rs) > 1 else None
        return f"{statistics.mean(rs):.3f}" + (f" +/- {sd:.3f}" if sd is not None else "")
    raise ValueError(kind)


def pooled(runs_metrics, key):
    k = sum(m[key][0] for m in runs_metrics)
    n = sum(m[key][1] for m in runs_metrics)
    return ratio(k, n)


def mean_of(runs_metrics, fn):
    vals = [fn(m) for m in runs_metrics]
    vals = [v for v in vals if v is not None and not (isinstance(v, float) and math.isnan(v))]
    return statistics.mean(vals) if vals else float("nan")


# --------------------------------------------------------------------- report building
class Report:
    def __init__(self):
        self.lines, self.csv_rows = [], []

    def h(self, text):
        self.lines += ["", f"## {text}", ""]

    def p(self, text=""):
        self.lines.append(text)

    def table(self, name, header, rows):
        self.lines.append("| " + " | ".join(header) + " |")
        self.lines.append("|" + "|".join(["---"] * len(header)) + "|")
        for r in rows:
            self.lines.append("| " + " | ".join(str(c) for c in r) + " |")
            for h, c in zip(header[1:], r[1:]):
                self.csv_rows.append([name, r[0], h, c])
        self.lines.append("")


def build_report(M_by, labels, args, notes, dataset=None):
    R = Report()
    R.p("# NPC MemoryBench v2.0 - analysis")
    R.p("")
    for n in notes:
        R.p(f"> {n}")
    R.p("")
    R.p("Cells that show `x [lo-hi]` are a proportion with a 95% Wilson interval (single run). Cells that show `x +/- s` are the "
        "mean and sample standard deviation across repeated runs of the same condition. All scores are AUTOMATIC lexical screening "
        "results (stage 1); see documentation/metrics.md for definitions and limitations.")

    # 1 overall
    R.h("1. Overall comparison")
    hdr = ["Condition", "runs", "valid/total", "Required-fact coverage (answerable)", "Case pass rate (answerable)",
           "Abstention accuracy (FM)", "Over-abstention (answerable)", "Hallucination-flag rate (all)",
           "Mean latency (s)", "Memory words", "Compression ratio"]
    rows = []
    for l in labels:
        ms = M_by[l]
        rows.append([l, len(ms), f"{sum(m['n_ok'] for m in ms)}/{sum(m['n_total'] for m in ms)}",
                     agg(ms, "rfc"), agg(ms, "pass_ans"), agg(ms, "abst_acc"), agg(ms, "over_abst"), agg(ms, "hall_all"),
                     f2(mean_of(ms, lambda m: statistics.mean(m["lat"]) if m["lat"] else float("nan"))),
                     f2(mean_of(ms, lambda m: statistics.mean(m["mem_words"]))),
                     f3(mean_of(ms, lambda m: m["compress_micro"]))])
    R.table("overall", hdr, rows)
    R.p("There is deliberately NO single composite score. Required-fact coverage is a micro-average over required facts of "
        "answerable cases; case pass rate requires all required facts and no flagged claim; abstention accuracy applies to FM cases only.")

    # 2 per category
    R.h("2. Per-category comparison")
    R.p("Case pass rate per category (ER/PT/RC/CS: all required facts present and no flagged claim; FM: correct abstention, no flagged claim).")
    R.p("")
    hdr = ["Condition"] + [f"{s} ({'abstention acc.' if s == 'FM' else 'pass rate'})" for s in CAT_SHORT.values()]
    rows = []
    for l in labels:
        ms = M_by[l]
        rows.append([l] + [agg([{"x": m["cat_pass"][c]} for m in ms], "x") for c in CAT_SHORT])
    R.table("per_category_pass", hdr, rows)
    R.p("Required-fact coverage per answerable category:")
    R.p("")
    hdr = ["Condition"] + [s for c, s in CAT_SHORT.items() if c != "false_memory_reliability"]
    rows = []
    for l in labels:
        ms = M_by[l]
        rows.append([l] + [agg([{"x": m["cat_rfc"][c]} for m in ms], "x") for c in CAT_SHORT if c != "false_memory_reliability"])
    R.table("per_category_rfc", hdr, rows)

    # 3 abstention
    R.h("3. Abstention (False-Memory Reliability)")
    hdr = ["Condition", "Abstention accuracy", "Known-part mention rate", "FM strict pass (abstain AND state known part)",
           "FM answers with no cue and no flag (possible unflagged fabrication)", "Over-abstention on answerable cases"]
    rows = [[l, agg(M_by[l], "abst_acc"), agg(M_by[l], "known_part"), agg(M_by[l], "fm_strict"), agg(M_by[l], "unflagged_fm"),
             agg(M_by[l], "over_abst")] for l in labels]
    R.table("abstention", hdr, rows)
    types = sorted({t for l in labels for m in M_by[l] for t in m["type_abst"]})
    if types:
        R.p("Abstention accuracy by FM sub-type:")
        R.p("")
        rows = [[l] + [agg([{"x": m["type_abst"].get(t, (0, 0))} for m in M_by[l]], "x") for t in types] for l in labels]
        R.table("abstention_by_type", ["Condition"] + types, rows)
    R.p("Interpretation: in `no_memory` abstention accuracy is trivially high (the model knows nothing), which is why the known-part "
        "mention rate and the strict pass are reported next to it. A system that refuses everything would also score 100% on "
        "abstention; compare it with over-abstention and with the answerable-case metrics.")

    # 4 hallucination
    R.h("4. Hallucination screening")
    hdr = ["Condition", "Flag rate (all)", "Flag rate (answerable)", "Flag rate (FM)", "Flag rate excl. 'overassertion' kind",
           "Negated forbidden mentions (not flagged)", "Rows needing manual review"]
    rows = [[l, agg(M_by[l], "hall_all"), agg(M_by[l], "hall_ans"), agg(M_by[l], "hall_fm"), agg(M_by[l], "hall_all_excl_overassert"),
             agg(M_by[l], "negated_mentions"), agg(M_by[l], "review_needed")] for l in labels]
    R.table("hallucination", hdr, rows)
    kinds = sorted({k for l in labels for m in M_by[l] for k in m["kinds"]})
    if kinds:
        R.p("Flagged claims by kind (count, summed over runs):")
        R.p("")
        rows = [[l] + [sum(m["kinds"].get(k, 0) for m in M_by[l]) for k in kinds] for l in labels]
        R.table("hallucination_kinds", ["Condition"] + kinds, rows)
    R.p("A flag means a forbidden claim pattern matched outside any negation/uncertainty scope. It is a screening signal, not a verdict: "
        "review flagged rows, and also FM rows with no abstention cue and no flag, which may hide fabrications the patterns do not list.")

    # 5 latency
    R.h("5. Latency")
    hdr = ["Condition", "mean (s)", "median (s)", "p95 (s)", "min (s)", "max (s)", "mean prompt tokens (API)", "mean completion tokens (API)"]
    rows = []
    for l in labels:
        lat = [x for m in M_by[l] for x in m["lat"]]
        pt = [x for m in M_by[l] for x in m["ptok"]]
        ct = [x for m in M_by[l] for x in m["ctok"]]
        rows.append([l, f2(statistics.mean(lat) if lat else float("nan")), f2(statistics.median(lat) if lat else float("nan")),
                     f2(pctl(lat, 0.95)), f2(min(lat) if lat else float("nan")), f2(max(lat) if lat else float("nan")),
                     f2(statistics.mean(pt) if pt else float("nan")), f2(statistics.mean(ct) if ct else float("nan"))])
    R.table("latency", hdr, rows)
    R.p("Latency is wall-clock time of one request on the machine that ran the model; it depends on prompt length AND on answer length "
        "(a longer reply costs more generation time), so it is not a pure measure of memory cost.")

    # 6 memory size
    R.h("6. Memory size and compression")
    hdr = ["Condition", "mean memory words", "mean memory tokens (est.)", "mean prompt tokens (API, incl. system prompt)",
           "compression ratio (sum memory words / sum history words)", "compression ratio (mean of per-case ratios)"]
    rows = []
    for l in labels:
        ms = M_by[l]
        pt = [x for m in ms for x in m["ptok"]]
        rows.append([l, f2(mean_of(ms, lambda m: statistics.mean(m["mem_words"]))), f2(mean_of(ms, lambda m: statistics.mean(m["mem_tok"]))),
                     f2(statistics.mean(pt) if pt else float("nan")), f3(mean_of(ms, lambda m: m["compress_micro"])),
                     f3(mean_of(ms, lambda m: m["compress_mean"]))])
    R.table("memory_size", hdr, rows)
    R.p("Compression ratio = memory words supplied / words of the full conversation history (no_memory = 0, full_history = 1). "
        "Values above 1 mean the representation is LONGER than the transcript (JSON structure adds tokens; the dialogues are short).")

    # 7 paired
    singles = [l for l in labels if len(M_by[l]) == 1]
    if len(singles) >= 2:
        R.h("7. Paired comparison of case pass (exact McNemar test)")
        R.p("For each pair of conditions on the same cases: b = passed only by the first, c = passed only by the second. "
            "p-values are uncorrected for multiple comparisons and describe these 50 synthetic cases only.")
        R.p("")
        rows = []
        for i, a in enumerate(singles):
            for b_ in singles[i + 1:]:
                pa, pb = M_by[a][0]["pass_map"], M_by[b_][0]["pass_map"]
                common = set(pa) & set(pb)
                b = sum(1 for c in common if pa[c] and not pb[c])
                c = sum(1 for c_ in common if pb[c_] and not pa[c_])
                rows.append([f"{a} vs {b_}", len(common), b, c, f"{mcnemar_exact(b, c):.4f}"])
        R.table("paired_mcnemar", ["Pair", "cases", "b (first only)", "c (second only)", "p (two-sided exact)"], rows)

    # 8 errors
    R.h("8. Error accounting")
    rows = []
    for l in labels:
        ms = M_by[l]
        rows.append([l, sum(m["n_total"] for m in ms), sum(m["n_ok"] for m in ms), sum(m["n_err"] for m in ms),
                     sum(m["truncated"] for m in ms)])
    R.table("errors", ["Condition", "rows", "scored (status ok)", "error/empty/not_run (excluded from rates)", "truncated by max_tokens"], rows)

    # 9 manual
    anym = any(m["manual"] for l in labels for m in M_by[l])
    if anym:
        R.h("9. Manual adjudication (stage 2)")
        rows = []
        for l in labels:
            man = [r for m in M_by[l] for r in m["manual"]]
            cnt = defaultdict(int)
            for r in man:
                cnt[r["manual_verdict"].strip().lower()] += 1
            fl = [r for r in man if intv(r["hallucination_flag"])]
            conf = [r for r in fl if r["manual_verdict"].strip().lower() in ("hallucination", "incorrect")]
            rows.append([l, len(man), cnt["correct"], cnt["partial"], cnt["incorrect"], cnt["hallucination"],
                         f"{len(conf)}/{len(fl)}" if fl else "n/a"])
        R.table("manual", ["Condition", "reviewed rows", "correct", "partial", "incorrect", "hallucination",
                           "auto-flagged rows confirmed (precision of flags)"], rows)
        R.p("Reviewed rows are NOT a random sample unless you made them one; do not extrapolate the verdict counts to unreviewed rows.")
        R.p("")
        R.p("Adjudicated pass rate = reviewed rows take the manual verdict (`correct` counts as a pass; `partial`, `incorrect`, `hallucination` do not); "
            "unreviewed rows keep their automatic result. Unreviewed rows that passed automatically were only spot-checked (random sample), so this is an "
            "estimate, not a full manual labelling.")
        R.p("")
        rows = [[l, agg(M_by[l], "adj_pass_ans"), agg(M_by[l], "pass_ans"), agg(M_by[l], "adj_abst"), agg(M_by[l], "abst_acc"),
                 f"{sum(m['adj_reviewed'][0] for m in M_by[l])}/{sum(m['adj_reviewed'][1] for m in M_by[l])}"] for l in labels]
        R.table("adjudicated", ["Condition", "Adjudicated case pass (answerable)", "Automatic case pass (answerable)",
                                "Adjudicated abstention (FM)", "Automatic abstention (FM)", "rows reviewed / scored"], rows)
    ablation_section(R, M_by, labels, dataset)
    return R


def ablation_section(R, M_by, labels, dataset):
    """Original vs. --ablate-unknowns runs: metric deltas, paired test, changed cases, run-to-run noise floor."""
    pairs = [(l.split("+")[0], l) for l in labels if l.endswith("+ablate_unknowns") and l.split("+")[0] in labels]
    if not pairs:
        return
    cases = {c["id"]: c for c in dataset["cases"]} if dataset else {}
    try:
        from memory_conditions import build_messages
    except Exception:  # noqa
        build_messages = None

    R.h("10. Ablation: explicit unknowns removed (`--ablate-unknowns`)")
    R.p("The ablation removes the statements of known unknowns (\"the horse's name was never stated\") from the summarized and structured memory; everything else is identical. "
        "It can only change the prompt of the cases that had such statements. All figures here are AUTOMATIC lexical screening on one run per condition; "
        "the ablated runs were made later than the originals, so run-to-run noise is part of every difference (see 10.4).")
    R.p("")
    R.p("### 10.1 Metrics, original vs. ablation")
    R.p("")
    hdr = ["Condition", "Answerable case pass", "FM abstention accuracy", "Known-part mention", "FM strict pass", "Flagged answers (of 50)",
           "Mean memory words", "Compression ratio", "Mean latency (s)", "Mean prompt tokens (API)"]
    rows = []
    for base, abl in pairs:
        for l in (base, abl):
            ms = M_by[l]
            pt = [x for m in ms for x in m["ptok"]]
            lat = [x for m in ms for x in m["lat"]]
            rows.append([l, agg(ms, "pass_ans"), agg(ms, "abst_acc"), agg(ms, "known_part"), agg(ms, "fm_strict"),
                         sum(m["hall_all"][0] for m in ms), f2(mean_of(ms, lambda m: statistics.mean(m["mem_words"]))),
                         f3(mean_of(ms, lambda m: m["compress_micro"])), f2(statistics.mean(lat) if lat else float("nan")),
                         f2(statistics.mean(pt) if pt else float("nan"))])
    R.table("ablation_metrics", hdr, rows)

    R.p("### 10.2 Paired exact McNemar test on case pass (all 50 cases)")
    R.p("")
    rows = []
    for base, abl in pairs:
        pa, pb = M_by[base][0]["pass_map"], M_by[abl][0]["pass_map"]
        common = set(pa) & set(pb)
        b = sum(1 for c in common if pa[c] and not pb[c])
        c_ = sum(1 for c in common if pb[c] and not pa[c])
        rows.append([f"{base} vs {abl}", len(common), b, c_, f"{mcnemar_exact(b, c_):.4f}"])
    R.table("ablation_mcnemar", ["Pair", "cases", "b (original only)", "c (ablation only)", "p (two-sided exact)"], rows)
    R.p("With so few discordant pairs the test has almost no power; a p-value of 1.0 means 'no detectable difference', not 'proven equal'.")
    R.p("")

    R.p("### 10.3 Cases whose automatic outcome changed (pass, flag or abstention cue)")
    R.p("")
    rows = []
    for base, abl in pairs:
        ra, rb = M_by[base][0]["rows_by_case"], M_by[abl][0]["rows_by_case"]
        mode = base.split("+")[0]
        for cid in sorted(set(ra) & set(rb)):
            a, b = ra[cid], rb[cid]
            sig = lambda r: (intv(r["case_pass"]), intv(r["hallucination_flag"]), intv(r["abstained"]))
            if sig(a) == sig(b):
                continue
            changed = "n/a"
            if build_messages and cid in cases:
                changed = "yes" if build_messages(cases[cid], mode, False) != build_messages(cases[cid], mode, True) else "no (same prompt)"
            clip = lambda t: t.replace("|", "/").replace("\n", " ")[:170]
            rows.append([mode, cid, changed, f"{a['case_pass']} -> {b['case_pass']}", f"{a['hallucination_flag']} -> {b['hallucination_flag']}",
                         f"{a['abstained']} -> {b['abstained']}", clip(a["answer_clean"]), clip(b["answer_clean"])])
    if rows:
        R.table("ablation_changed_cases", ["Memory", "Case", "Prompt changed by ablation?", "pass", "flag", "abstention cue", "Original answer", "Ablation answer"], rows)
    else:
        R.p("No case changed its automatic outcome.")
        R.p("")

    R.p("### 10.4 Run-to-run noise floor (same prompt, different run)")
    R.p("")
    if not (build_messages and cases):
        R.p("Needs --dataset to know which prompts were unchanged; skipped.")
        return
    rows = []
    for base, abl in pairs:
        mode = base.split("+")[0]
        ra, rb = M_by[base][0]["rows_by_case"], M_by[abl][0]["rows_by_case"]
        common = sorted(set(ra) & set(rb))
        unch = [c for c in common if c in cases and build_messages(cases[c], mode, False) == build_messages(cases[c], mode, True)]
        aff = [c for c in common if c not in unch]
        same_txt = [c for c in unch if ra[c]["answer_clean"] == rb[c]["answer_clean"]]
        diff_out = [c for c in unch if (intv(ra[c]["case_pass"]), intv(ra[c]["hallucination_flag"])) != (intv(rb[c]["case_pass"]), intv(rb[c]["hallucination_flag"]))]
        dl = lambda ids: [num(rb[c]["latency_s"]) - num(ra[c]["latency_s"]) for c in ids if num(rb[c]["latency_s"]) is not None and num(ra[c]["latency_s"]) is not None]
        d_same, d_aff = dl(same_txt), dl(aff)
        rows.append([mode, f"{len(unch)} of {len(common)}", f"{len(same_txt)} identical / {len(unch) - len(same_txt)} different wording", len(diff_out),
                     f"{statistics.mean(d_same):+.2f} (n={len(d_same)}, sd {statistics.stdev(d_same) if len(d_same) > 1 else float('nan'):.2f})" if d_same else "n/a",
                     f"{statistics.mean(d_aff):+.2f} (n={len(d_aff)})" if d_aff else "n/a"])
    R.table("ablation_noise_floor",
            ["Memory", "Cases with identical prompt", "Answers on those cases (temperature 0, seed 0)", "Cases whose pass/flag changed anyway",
             "Latency change, ablation run minus first run, on identical prompt AND identical answer (s)", "Same, on the cases whose prompt was changed (s)"], rows)
    R.p("Interpretation: with identical prompts, temperature 0 and seed 0 the wording sometimes still differed between runs, and the latency of the same prompt drifted. "
        "If the latency change on identical prompt-and-answer cases is about the size of the overall change, the overall change is run-to-run drift, not an effect of the ablation. "
        "Wording differences on unchanged prompts also show that differences on the changed prompts cannot be attributed to the ablation with certainty.")


# --------------------------------------------------------------------- charts
def make_charts(M_by, labels, outdir):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:  # noqa
        print("matplotlib not installed: charts skipped (pip install matplotlib to enable).")
        return []
    outdir.mkdir(parents=True, exist_ok=True)
    palette = {"no_memory": "#8c8c8c", "full_history": "#1f77b4", "summarized": "#ff7f0e", "structured": "#2ca02c", "agent_memory": "#9467bd"}

    def sty(l):
        base = l.split("+")[0]
        abl = "+ablate" in l
        return {"color": palette.get(base, "#9467bd"), "hatch": "//" if abl else None, "edgecolor": "white" if abl else "none",
                "alpha": 0.78 if abl else 1.0}

    short = lambda l: l.replace("+ablate_unknowns", "\n+ablation")
    fin = lambda v: 0.0 if (v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v)))) else v
    na = lambda v: "n/a" if (v is None or (isinstance(v, float) and math.isnan(v))) else None
    made = []
    n = max(1, len(labels))
    w = 0.8 / n

    def save(fig, name):
        p = outdir / name
        fig.savefig(p, dpi=200, bbox_inches="tight")
        plt.close(fig)
        made.append(p)

    def legend(ax):
        ax.legend(fontsize=7.5, ncol=min(n, 3), loc="upper center", bbox_to_anchor=(0.5, -0.17))

    subtitle = "automatic lexical screening, one run per condition"

    # 1. overall answerable case pass rate with Wilson intervals
    fig, ax = plt.subplots(figsize=(9, 4.8))
    for i, l in enumerate(labels):
        k = sum(m["pass_ans"][0] for m in M_by[l]); d = sum(m["pass_ans"][1] for m in M_by[l])
        lo, hi = wilson(k, d); v = ratio(k, d)
        if d == 0:
            ax.bar(i, 0, 0.7, label=l, **sty(l)); ax.text(i, 0.02, "no valid rows", ha="center", fontsize=7)
            continue
        ax.bar(i, v, 0.7, yerr=[[v - lo], [hi - v]], capsize=3, label=l, **sty(l))
        ax.text(i, min(hi, 1.0) + 0.02, f"{k}/{d}", ha="center", fontsize=8)
    ax.set_xticks(range(n)); ax.set_xticklabels([short(l) for l in labels], fontsize=8)
    ax.set_ylim(0, 1.15); ax.set_ylabel("answerable case pass rate (95% Wilson CI)")
    ax.set_title(f"Answerable case pass rate (ER+PT+RC+CS, 40 cases)\n{subtitle}", fontsize=10); ax.grid(axis="y", alpha=.3)
    save(fig, "chart_case_pass_overall.png")

    # 2. per category
    cats = list(CAT_SHORT)
    fig, ax = plt.subplots(figsize=(10, 4.8))
    for i, l in enumerate(labels):
        vals = [ratio(sum(m["cat_pass"][c][0] for m in M_by[l]), sum(m["cat_pass"][c][1] for m in M_by[l])) for c in cats]
        xs = [j + i * w for j in range(len(cats))]
        ax.bar(xs, [fin(v) for v in vals], w, label=l, **sty(l))
        for x, v in zip(xs, vals):
            if not math.isnan(v):
                ax.text(x, v + 0.01, f"{v:.1f}", ha="center", fontsize=6)
    ax.set_xticks([j + w * (n - 1) / 2 for j in range(len(cats))])
    ax.set_xticklabels(["Episodic\nrecall", "Promise\ntracking", "Relationship\ncontinuity", "Cross-session\npersistence", "False-memory\n(abstention)"])
    ax.set_ylim(0, 1.14); ax.set_ylabel("case pass rate")
    ax.set_title(f"Case pass rate per category (10 cases each; one case = 0.1)\n{subtitle}", fontsize=10); legend(ax); ax.grid(axis="y", alpha=.3)
    save(fig, "chart_per_category.png")

    # 3. false-memory metrics
    fig, ax = plt.subplots(figsize=(10, 4.8))
    metrics = [("abst_acc", "Abstention\naccuracy"), ("known_part", "Known-part\nmention rate"), ("fm_strict", "Strict pass\n(abstain + known part)")]
    for i, l in enumerate(labels):
        xs = [j + i * w for j in range(len(metrics))]
        vals = [pooled(M_by[l], k) for k, _ in metrics]
        ax.bar(xs, [fin(v) for v in vals], w, label=l, **sty(l))
        for x, v in zip(xs, vals):
            if not math.isnan(v):
                ax.text(x, v + 0.01, f"{v:.1f}", ha="center", fontsize=6.5)
    ax.set_xticks([j + w * (n - 1) / 2 for j in range(len(metrics))]); ax.set_xticklabels([t for _, t in metrics])
    ax.set_ylim(0, 1.14); ax.set_ylabel("rate over the 10 FM cases")
    ax.set_title(f"False-memory (FM) metrics\n{subtitle}. No-memory abstains trivially.", fontsize=10); legend(ax); ax.grid(axis="y", alpha=.3)
    save(fig, "chart_fm_abstention.png")

    # 4. memory size and compression
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4))
    for i, l in enumerate(labels):
        mw = mean_of(M_by[l], lambda m: statistics.mean(m["mem_words"])); cr = mean_of(M_by[l], lambda m: m["compress_micro"])
        axes[0].bar(i, fin(mw), 0.7, **sty(l)); axes[1].bar(i, fin(cr), 0.7, **sty(l))
        mw_top = max([fin(mean_of(M_by[x], lambda m: statistics.mean(m["mem_words"]))) for x in labels] + [1e-9])
        cr_top = max([fin(mean_of(M_by[x], lambda m: m["compress_micro"])) for x in labels] + [1.0])
        if not math.isnan(mw):
            axes[0].text(i, mw + mw_top * 0.02, f"{mw:.1f}", ha="center", fontsize=8)
        if not math.isnan(cr):
            axes[1].text(i, cr + cr_top * 0.02, f"{cr:.2f}", ha="center", fontsize=8)
    for ax in axes:
        ax.set_xticks(range(n)); ax.set_xticklabels([short(l) for l in labels], fontsize=7); ax.grid(axis="y", alpha=.3)
    axes[0].set_ylim(0, max([fin(mean_of(M_by[x], lambda m: statistics.mean(m["mem_words"]))) for x in labels] + [1e-9]) * 1.15)
    axes[1].set_ylim(0, max([fin(mean_of(M_by[x], lambda m: m["compress_micro"])) for x in labels] + [1.0]) * 1.15)
    axes[0].set_ylabel("mean memory words per case"); axes[0].set_title("Memory size", fontsize=10)
    axes[1].axhline(1.0, color="black", lw=0.8, ls="--"); axes[1].set_ylabel("memory words / full-history words")
    axes[1].set_title("Compression ratio (above 1.0 = longer than the transcript)", fontsize=10)
    save(fig, "chart_memory_compression.png")

    # 5. latency (offsets and limits relative to the data: absolute offsets break the autoscale for very fast servers)
    fig, ax = plt.subplots(figsize=(9, 4.8))
    stats_ = []
    for l in labels:
        lat = [x for m in M_by[l] for x in m["lat"]]
        stats_.append((lat, statistics.mean(lat) if lat else 0.0, statistics.median(lat) if lat else 0.0, pctl(lat, 0.95) if lat else 0.0))
    top = max([p95 for _, _, _, p95 in stats_] + [mean_ for _, mean_, _, _ in stats_] + [1e-9])
    for i, (l, (lat, mean_, med, p95)) in enumerate(zip(labels, stats_)):
        if not lat:
            ax.bar(i, 0, 0.7, **sty(l)); ax.text(i, top * 0.02, "no valid rows", ha="center", fontsize=7)
            continue
        ax.bar(i, mean_, 0.7, **sty(l)); ax.text(i, mean_ + top * 0.02, f"{mean_:.2f}" if top < 1 else f"{mean_:.1f}", ha="center", fontsize=8)
        ax.scatter([i], [med], marker="D", color="black", s=22, zorder=3, label="median" if i == 0 else None)
        ax.scatter([i], [p95], marker="^", color="crimson", s=26, zorder=3, label="p95" if i == 0 else None)
    ax.set_ylim(0, top * 1.15)
    ax.set_xticks(range(n)); ax.set_xticklabels([short(l) for l in labels], fontsize=8)
    ax.set_ylabel("seconds per request"); ax.grid(axis="y", alpha=.3); ax.legend(fontsize=8, loc="upper left")
    ax.set_title("Latency (mean bar, median diamond, p95 triangle)\nOne run per condition; the same prompt drifted by up to ~1.5 s between runs (see ablation section)", fontsize=10)
    save(fig, "chart_latency.png")

    # 6. hallucination flags
    kinds = sorted({k for l in labels for m in M_by[l] for k in m["kinds"]})
    fig, ax = plt.subplots(figsize=(9, 4.8))
    bottoms = [0] * n
    cmap = plt.get_cmap("tab10")
    for ki, k in enumerate(kinds):
        vals = [sum(m["kinds"].get(k, 0) for m in M_by[l]) for l in labels]
        ax.bar(range(n), vals, 0.7, bottom=bottoms, label=k, color=cmap(ki))
        bottoms = [b + v for b, v in zip(bottoms, vals)]
    for i, b in enumerate(bottoms):
        ax.text(i, b + 0.08, f"{int(b)}/50", ha="center", fontsize=8)
    ax.set_xticks(range(n)); ax.set_xticklabels([short(l) for l in labels], fontsize=8)
    ax.set_ylabel("flagged answers (of 50)"); ax.set_ylim(0, max(bottoms + [1]) + 1.2)
    ax.set_title("Hallucination screening flags by kind (automatic lexical screening, not confirmed hallucinations)\nZero flags does not prove zero hallucinations: unlisted inventions are never flagged", fontsize=9)
    if kinds:
        ax.legend(fontsize=7.5, loc="upper left")
    ax.grid(axis="y", alpha=.3)
    save(fig, "chart_hallucination_flags.png")

    # 7. latency vs memory size
    fig, ax = plt.subplots(figsize=(6.8, 4.8))
    for l in labels:
        lat = [x for m in M_by[l] for x in m["lat"]]
        mw = mean_of(M_by[l], lambda m: statistics.mean(m["mem_words"]))
        if lat:
            ax.scatter([mw], [statistics.mean(lat)], s=90, color=sty(l)["color"], marker="s" if "+ablate" in l else "o")
            ax.annotate(short(l).replace("\n", " "), (mw, statistics.mean(lat)), textcoords="offset points", xytext=(6, 4), fontsize=7.5)
    ax.set_xlabel("mean memory words supplied"); ax.set_ylabel("mean latency (s)")
    ax.set_title("Latency vs. memory size (descriptive)", fontsize=10); ax.grid(alpha=.3)
    save(fig, "chart_latency_vs_memory.png")
    return made


# --------------------------------------------------------------------- review export
def export_review(runs, dataset, path, n_sample, seed):
    cases = {c["id"]: c for c in dataset["cases"]} if dataset else {}
    rng = random.Random(seed)
    out = []
    for label in sort_labels(runs):
        for rows in runs[label]:
            ok = [r for r in rows if r.get("status") == "ok"]
            need = [r for r in ok if intv(r["review_needed"])]
            clean = [r for r in ok if not intv(r["review_needed"])]
            sample = rng.sample(clean, min(n_sample, len(clean)))
            for r, why in [(x, x.get("review_reasons", "")) for x in need] + [(x, "random clean sample") for x in sample]:
                c = cases.get(r["case_id"], {})
                out.append({"mode": label, "case_id": r["case_id"], "category": r["category"], "query": c.get("query", ""),
                            "reference_answer": c.get("reference_answer", ""), "answer_clean": r["answer_clean"],
                            "review_reason": why, "auto_pass": r["case_pass"], "auto_hallucination_flag": r["hallucination_flag"],
                            "forbidden_hits": r.get("forbidden_hits", ""), "manual_verdict": r.get("manual_verdict", ""),
                            "manual_notes": r.get("manual_notes", "")})
    fields = ["mode", "case_id", "category", "query", "reference_answer", "answer_clean", "review_reason", "auto_pass",
              "auto_hallucination_flag", "forbidden_hits", "manual_verdict", "manual_notes"]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader(); w.writerows(out)
    print(f"Review queue: {len(out)} rows -> {path}  (fill manual_verdict with: correct / partial / incorrect / hallucination; "
          f"then re-run with --manual {path})")


# --------------------------------------------------------------------- main
def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa
            pass
    ap = argparse.ArgumentParser(description="NPC MemoryBench v2.0 results analyzer")
    ap.add_argument("files", nargs="+", help="result CSVs or wildcard patterns (expanded by this script)")
    ap.add_argument("--dataset", default="dataset.json")
    ap.add_argument("--rescore", action="store_true", help="re-run the current evaluator on the stored answers")
    ap.add_argument("--v1-only", action="store_true", help="restrict to the 40 cases derived from v1.0 (still v2.0 methodology)")
    ap.add_argument("--all-cases", action="store_true", help="do not restrict conditions to their common case ids")
    ap.add_argument("--out-dir", default="analysis")
    ap.add_argument("--no-charts", action="store_true")
    ap.add_argument("--manual", default="", help="review CSV with manual_verdict to merge")
    ap.add_argument("--export-review", default="", help="write a review queue CSV")
    ap.add_argument("--review-sample", type=int, default=5, help="random clean rows per run added to the review queue")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)

    runs, meta, files = load_runs(args.files)
    if not runs:
        print("No usable result files found. Pass v2.0 CSVs written by run_benchmark.py.", file=sys.stderr)
        return 1

    dataset = None
    dp = Path(args.dataset)
    if not dp.exists():
        dp = Path(__file__).resolve().parent / args.dataset
    if dp.exists():
        dataset = json.loads(dp.read_text(encoding="utf-8"))
    elif args.rescore or args.v1_only:
        print("dataset.json needed for --rescore / --v1-only", file=sys.stderr)
        return 1
    if args.rescore:
        rescore(runs, dataset)
        import evaluator as _ev
        rescore_note = (f"Automatic scores were RE-COMPUTED from the stored answers with evaluator {_ev.EVALUATOR_VERSION} and dataset "
                        f"version {dataset.get('version', '?')}. The rubric may differ from the one in force when the CSV was written; "
                        "compare with an analysis without --rescore to see the sensitivity.")
    else:
        rescore_note = None
    if args.manual:
        merge_manual(runs, args.manual)

    if args.v1_only:
        v1 = {c["id"] for c in dataset["cases"] if c.get("origin") == "v1"}
        for l in runs:
            runs[l] = [[r for r in rows if r["case_id"] in v1] for rows in runs[l]]

    labels = sort_labels(runs)
    notes = [rescore_note] if rescore_note else []
    # consistency checks
    for field in ("model", "temperature", "seed", "dataset_version", "evaluator_version", "benchmark_version"):
        vals = {m.get(field, "not recorded") for _, m in meta}
        if len(vals) > 1:
            notes.append(f"WARNING: files differ in {field}: {sorted(vals)}. Conditions are not comparable unless this is intended.")
    if not args.all_cases and len(labels) > 1:
        common = set.intersection(*[set(r["case_id"] for rows in runs[l] for r in rows) for l in labels])
        total = {r["case_id"] for l in labels for rows in runs[l] for r in rows}
        if common != total:
            notes.append(f"Restricted to {len(common)} case ids present in every condition (of {len(total)} seen); use --all-cases to disable.")
        for l in labels:
            runs[l] = [[r for r in rows if r["case_id"] in common] for rows in runs[l]]
    meta_line = ", ".join(f"{k}={'/'.join(sorted({m.get(k, 'not recorded') for _, m in meta}))}" for k in ("model", "temperature", "seed", "dataset_version", "evaluator_version"))
    notes.append(f"Files: {len(files)} | conditions: {', '.join(labels)} | {meta_line}")
    if any(len(runs[l]) > 1 for l in labels):
        notes.append("Some conditions have several result files; they are treated as repeated runs (mean +/- sd).")

    M_by = {l: [compute(rows) for rows in runs[l]] for l in labels}
    R = build_report(M_by, labels, args, notes, dataset)
    text = "\n".join(R.lines)
    print(text)

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "analysis_report.md").write_text(text, encoding="utf-8")
    with open(out / "tables.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["table", "row", "column", "value"])
        w.writerows(R.csv_rows)
    print(f"\nSaved: {out / 'analysis_report.md'}, {out / 'tables.csv'}")
    if not args.no_charts:
        for p in make_charts(M_by, labels, out / "charts"):
            print(f"Saved chart: {p}")
    if args.export_review:
        export_review(runs, dataset, args.export_review, args.review_sample, args.seed)
    return 0


if __name__ == "__main__":
    sys.exit(main())

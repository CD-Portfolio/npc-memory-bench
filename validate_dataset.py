#!/usr/bin/env python3
"""
validate_dataset.py - structural and rubric-consistency checks for dataset.json (v2.0).

    python .\\validate_dataset.py [--dataset dataset.json]

Exit code 0 = all checks passed, 1 = at least one check failed.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from evaluator import evaluate, tokenize_pattern
from memory_conditions import memory_stats, MODES

CATEGORIES = ["episodic_recall", "promise_tracking", "relationship_continuity",
              "cross_session_persistence", "false_memory_reliability"]
REQUIRED_FIELDS = ["id", "category", "origin", "npc_name", "history", "query_session", "query", "reference_answer",
                   "expects_abstention", "abstention_type", "required_facts", "forbidden_claims", "known_part_facts",
                   "summary", "summary_unknowns", "structured_memory", "modifications_from_v1"]
SCHEMA_KEYS = ["known_facts", "entities", "relationships", "commitments", "events", "known_unknowns", "timestamps"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="dataset.json")
    args = ap.parse_args()

    results = []  # (name, ok, detail)

    def check(name, ok, detail=""):
        results.append((name, bool(ok), detail))

    try:
        ds = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
        check("JSON parses", True)
    except Exception as e:  # noqa
        check("JSON parses", False, str(e))
        report(results)
        return 1
    cases = ds.get("cases", [])
    check("has 'cases' list", isinstance(cases, list) and len(cases) > 0, f"{len(cases)} cases")

    ids = [c.get("id") for c in cases]
    dup = [k for k, v in Counter(ids).items() if v > 1]
    check("all test IDs unique", not dup, f"duplicates: {dup}" if dup else f"{len(ids)} unique IDs")

    cats = Counter(c.get("category") for c in cases)
    check("all five categories represented", all(k in cats for k in CATEGORIES), str(dict(cats)))
    check("balanced categories", len(set(cats.values())) == 1, str(dict(cats)))

    missing = [(c.get("id"), f) for c in cases for f in REQUIRED_FIELDS if f not in c]
    check("every case has all required fields", not missing, str(missing[:5]))

    v1_ids = [c["id"] for c in cases if c.get("origin") == "v1"]
    check("40 original v1.0 cases preserved (origin=v1)", len(v1_ids) == 40, f"{len(v1_ids)} v1-origin cases")
    check("v1 cases keep provenance (v1_source)", all("v1_source" in c for c in cases if c.get("origin") == "v1"))

    bad = []
    for c in cases:
        for t in c.get("history", []):
            if not all(k in t for k in ("session", "time", "speaker", "text")) or not t["text"].strip():
                bad.append(c["id"])
    check("history turns well-formed", not bad, str(sorted(set(bad))))

    bad = [c["id"] for c in cases if not (c.get("query") or "").strip() or not (c.get("reference_answer") or "").strip()]
    check("non-empty query and reference answer", not bad, str(bad))

    bad = [c["id"] for c in cases if bool(c["expects_abstention"]) != (c["category"] == "false_memory_reliability")]
    check("abstention expected exactly for FM cases", not bad, str(bad))

    bad = [c["id"] for c in cases if not c["expects_abstention"] and len(c["required_facts"]) == 0]
    check("answerable cases have >=1 required fact", not bad, str(bad))

    bad = [c["id"] for c in cases if len(c["forbidden_claims"]) == 0]
    check("every case has >=1 forbidden-claim rule", not bad, str(bad))

    bad = []
    for c in cases:
        for grp in ("required_facts", "known_part_facts"):
            for f in c[grp]:
                if not f.get("any_of") or any(not tokenize_pattern(p) for p in f["any_of"]):
                    bad.append((c["id"], f.get("id")))
        for f in c["forbidden_claims"]:
            if not f.get("patterns") or any(not tokenize_pattern(p) for p in f["patterns"]):
                bad.append((c["id"], f.get("id")))
    check("all patterns tokenize to >=1 token", not bad, str(bad[:5]))

    bad = [c["id"] for c in cases if c["expects_abstention"] and not c.get("abstention_type")]
    check("FM cases declare abstention_type", not bad, str(bad))

    bad = [c["id"] for c in cases if c["expects_abstention"] and not c["known_part_facts"]]
    check("FM cases define known-part facts", not bad, str(bad))

    bad = [c["id"] for c in cases if list(c["structured_memory"].keys()) != SCHEMA_KEYS]
    check("structured memory uses the same 7-key schema in every case", not bad, str(bad))

    bad = [c["id"] for c in cases if not c["structured_memory"]["timestamps"]]
    check("structured memory has timestamps", not bad, str(bad))

    bad = [c["id"] for c in cases if not c["summary"].strip()]
    check("every case has a summary", not bad, str(bad))

    # structured memory must not smuggle the transcript
    bad = []
    for c in cases:
        blob = json.dumps(c["structured_memory"], ensure_ascii=False)
        if any(t["text"] in blob for t in c["history"] if len(t["text"]) > 25):
            bad.append(c["id"])
    check("structured memory contains no verbatim transcript turns", not bad, str(bad))
    bad = [c["id"] for c in cases if any(t["text"] in c["summary"] for t in c["history"] if len(t["text"]) > 25)]
    check("summaries contain no verbatim transcript turns", not bad, str(bad))

    # rubric self-consistency: reference answer must pass its own rubric
    bad = []
    for c in cases:
        r = evaluate(c["reference_answer"], c)
        if not r["case_pass"] or r["hallucination_flag"]:
            bad.append(c["id"])
    check("reference answers pass their own rubric (oracle test)", not bad, str(bad))

    # guessability: trivial answers must not pass answerable cases
    leaks = []
    for ans in ("Yes.", "No.", "Yes, you did.", "No, you did not."):
        for c in cases:
            if not c["expects_abstention"] and evaluate(ans, c)["case_pass"]:
                leaks.append((ans, c["id"]))
    check("bare yes/no answers pass no answerable case (guessability)", not leaks, str(leaks))

    # rubric revisions must not touch anything the model sees
    for rev in ds.get("rubric_revisions", []):
        import hashlib
        blob = json.dumps([{k: c[k] for k in ("id", "history", "query_session", "query", "summary", "summary_unknowns", "structured_memory")}
                           for c in cases], sort_keys=True, ensure_ascii=False)
        check(f"rubric revision {rev['version']}: prompt-visible fields identical to the run they were scored on",
              hashlib.sha256(blob.encode("utf-8")).hexdigest() == rev["prompt_visible_sha256"])

    # size statistics
    hw = sum(memory_stats(c, "summarized")["history_words"] for c in cases)
    sw = sum(memory_stats(c, "summarized")["memory_words"] for c in cases)
    jw = sum(memory_stats(c, "structured")["memory_words"] for c in cases)
    check("summaries shorter than histories overall", sw < hw, f"history={hw} words, summary={sw} ({sw / hw:.2f}x)")
    results.append(("INFO structured-memory size", True, f"structured={jw} words ({jw / hw:.2f}x of history; JSON is not shorter than very short dialogues)"))

    report(results)
    return 0 if all(ok for _, ok, _ in results) else 1


def report(results):
    width = max(len(n) for n, _, _ in results)
    for n, ok, d in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {n.ljust(width)}  {d}")
    npass = sum(1 for _, ok, _ in results if ok)
    print(f"\n{npass}/{len(results)} checks passed")


if __name__ == "__main__":
    sys.exit(main())

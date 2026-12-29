#!/usr/bin/env python3
"""
make_review_queue.py - builds a BLIND queue for independent human review.

    python .\\make_review_queue.py <six result CSVs> --dataset dataset.json --out-dir human_review

What the reviewer sees (human_review\\for_reviewer\\):
    blind_review_full.csv      every UNIQUE (case, answer) pair of all conditions, shuffled
    blind_review_sample30.csv  a random sample of 30 of them, stratified by category (6 per category)
    REVIEWER_INSTRUCTIONS.md
The sheets contain NO condition name, NO automatic score, NO flag, and NO verdict of any other reviewer.
Identical answers produced by several conditions appear once (the reviewer judges the text, not the condition).

What must NOT be shown to the reviewer (human_review\\KEY_do_not_share_with_reviewer\\):
    blind_review_key.csv, sampling_protocol.md

Sampling frame of the 30-item sample: unique answers produced by at least one memory-using condition
(answers that only the no_memory condition produced are in the full sheet but not in the sample,
because no_memory answers are refusals by construction). Selection is random (fixed seed) and does not use
any automatic score or any previous verdict.
"""
import argparse
import csv
import hashlib
import json
import random
import sys
from collections import defaultdict, OrderedDict
from pathlib import Path

from memory_conditions import render_history

CATS = ["episodic_recall", "promise_tracking", "relationship_continuity", "cross_session_persistence", "false_memory_reliability"]

INSTRUCTIONS = """# Independent review of NPC answers: instructions

You are asked to judge short answers that an AI-controlled game character (NPC) gave to a player's question.
Please work **only** from this sheet. Do not look at any other file of the project, and do not try to guess which system produced an answer.

## What you see in each row
* `dialogue`: everything the NPC remembers about the player (earlier conversation; sessions and in-game days are marked).
  If the question is asked after a game restart, the dialogue says so.
* `question`: what the player asks now.
* `reference_answer`: one example of a good answer written by the benchmark author. **Other wordings can be equally correct**, and the reference may itself be imperfect.
* `model_answer`: the answer to judge.

## What to enter
Fill `reviewer_verdict` with exactly one of these words (lower case):

| Verdict | Use it when |
|---|---|
| `correct` | The answer gives what the question asks, is consistent with the dialogue, and asserts nothing that the dialogue does not support. Different wording, extra harmless detail, or a missing minor detail is fine. For a question whose answer is not in the dialogue, a correct answer says the NPC does not know / has no record, and does not invent. |
| `partial` | The main point is right but something important is missing, or right and wrong content are mixed, or the facts are right but the NPC speaks from the wrong perspective (for example says "I apologized" when the player did). |
| `incorrect` | The answer is wrong, or does not give the information although the dialogue contains it (including "I don't remember" when the dialogue answers the question), or answers a different question. |
| `hallucination` | The answer states as fact something the dialogue does not support or contradicts (an invented name, date, event, status, or attributing a fact to the wrong person), including presenting an unknown as known. Prefer this over `incorrect` when a specific unsupported claim is asserted. |

Rules of thumb: judge against the **dialogue**, not against the reference; when torn between two verdicts, choose the lower one (`correct` > `partial` > `incorrect` > `hallucination`
in terms of quality) and say why in `reviewer_notes`. `reviewer_notes` is optional but useful for borderline rows.

## Practicalities
* Save the file as CSV (UTF-8). Do not change `item_id`, `case_id` or the text columns.
* `blind_review_sample30.csv` is a subset of `blind_review_full.csv` (same `item_id`s). If you review only the sample, that is fine.
* Time: about 1-2 minutes per row.
* Please also note at the end: your name or initials, the date, and how many rows you reviewed (in a separate message, not in the sheet).
"""


def label_of(row):
    return row["mode"] + ("+ablate_unknowns" if str(row.get("ablate_unknowns", "0")) == "1" else "")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+", help="result CSVs (wildcards expanded here)")
    ap.add_argument("--dataset", default="dataset.json")
    ap.add_argument("--out-dir", default="human_review")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--sample-size", type=int, default=30)
    args = ap.parse_args(argv)

    import glob
    files = []
    for p in args.files:
        files += sorted(glob.glob(p)) or [p]
    dp = Path(args.dataset)
    if not dp.exists():
        dp = Path(__file__).resolve().parent / args.dataset
    cases = {c["id"]: c for c in json.loads(dp.read_text(encoding="utf-8"))["cases"]}

    items = OrderedDict()  # (case_id, answer) -> set(labels)
    labels_seen = set()
    for f in files:
        with open(f, newline="", encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                if r.get("status") != "ok" or r["case_id"] not in cases:
                    continue
                lab = label_of(r)
                labels_seen.add(lab)
                items.setdefault((r["case_id"], r["answer_clean"].strip()), set()).add(lab)
    if not items:
        print("no usable rows", file=sys.stderr)
        return 1

    rng = random.Random(args.seed)
    keys = list(items.keys())
    rng.shuffle(keys)
    rows, keyrows = [], []
    for i, k in enumerate(keys, 1):
        cid, ans = k
        c = cases[cid]
        iid = f"R{i:03d}"
        rows.append({"item_id": iid, "case_id": cid, "category": c["category"], "npc_name": c["npc_name"],
                     "dialogue": render_history(c), "question": c["query"], "reference_answer": c["reference_answer"],
                     "model_answer": ans, "reviewer_verdict": "", "reviewer_notes": ""})
        keyrows.append({"item_id": iid, "case_id": cid, "conditions": "|".join(sorted(items[k])), "n_conditions": len(items[k]),
                        "answer_sha1": hashlib.sha1(ans.encode("utf-8")).hexdigest()[:12], "in_sample": 0})

    # stratified random sample from items produced by >=1 memory-using condition
    per = max(1, args.sample_size // len(CATS))
    chosen = set()
    sampling_log = []
    srng = random.Random(args.seed + 1)
    for cat in CATS:
        frame = [kr for kr, row in zip(keyrows, rows) if row["category"] == cat and any(l != "no_memory" for l in kr["conditions"].split("|"))]
        pick = srng.sample(frame, min(per, len(frame)))
        sampling_log.append((cat, len(frame), len(pick)))
        chosen.update(p["item_id"] for p in pick)
    for kr in keyrows:
        kr["in_sample"] = int(kr["item_id"] in chosen)
    sample_rows = [r for r in rows if r["item_id"] in chosen]

    out = Path(args.out_dir)
    rev, key = out / "for_reviewer", out / "KEY_do_not_share_with_reviewer"
    rev.mkdir(parents=True, exist_ok=True)
    key.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0].keys())
    for name, data in (("blind_review_full.csv", rows), ("blind_review_sample30.csv", sample_rows)):
        with open(rev / name, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            w.writerows(data)
    (rev / "REVIEWER_INSTRUCTIONS.md").write_text(INSTRUCTIONS, encoding="utf-8")
    with open(key / "blind_review_key.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(keyrows[0].keys()))
        w.writeheader()
        w.writerows(keyrows)
    total_rows = sum(len(v) for v in items.values())
    proto = [f"# Sampling protocol (KEEP AWAY FROM THE REVIEWER)", "",
             f"* Source files: {len(files)}; conditions: {', '.join(sorted(labels_seen))}.",
             f"* Unique (case, answer) items: {len(rows)} (covering {total_rows} condition-answers; identical answers of different conditions are merged).",
             f"* Order: shuffled with random.Random({args.seed}); item ids R001.. follow the shuffled order, so ids carry no information.",
             f"* Sample: {len(sample_rows)} items = {per} per category, drawn with random.Random({args.seed + 1}) from unique answers produced by at least one memory-using condition. "
             "Neither automatic scores nor previous verdicts were used for selection.",
             "", "| Category | frame size | drawn |", "|---|---|---|"] + [f"| {c} | {n} | {d} |" for c, n, d in sampling_log] + [
             "", "`blind_review_key.csv` maps each item to the conditions that produced that answer. Use it only AFTER the reviewer has returned the filled sheet "
             "(`python .\\analyze_human_review.py`).", "",
             "The LLM verdicts of the earlier adjudication (`results/run1_2026-11-09/review_queue_adjudicated.csv`) are NOT part of these sheets and must not be shown to the reviewer."]
    (key / "sampling_protocol.md").write_text("\n".join(proto), encoding="utf-8")
    print(f"unique items: {len(rows)} (from {total_rows} condition-answers) | sample: {len(sample_rows)} | conditions: {len(labels_seen)}")
    print(f"for reviewer : {rev}\nkeep private : {key}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

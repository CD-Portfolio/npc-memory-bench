#!/usr/bin/env python3
"""
Independent verification of the six-condition results directly from the raw CSV files.
Does NOT use analyze_results.py: it re-scores every stored answer with evaluator.evaluate and recounts.

    python .\\results\\verify_six_conditions.py          (from the project root)

Checks (1) file integrity, (2) that the ablated memory sizes equal the ablated rendering, (3) every number in the
research update of 2026-11-09 (sections 4-7) and the FM10 quotations. Prints PASS/FAIL per claim; exit code 1 if any FAIL.
"""
import csv, hashlib, json, math, statistics, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evaluator import evaluate  # noqa: E402
from memory_conditions import memory_stats  # noqa: E402

R1, R2 = ROOT / "results/run1_2026-11-09", ROOT / "results/run2_ablation_2026-11-09"
FILES = OrderedDict = {}
FILES = {
    "no_memory": R1 / "results_no_memory.csv", "full_history": R1 / "results_full_history.csv",
    "summarized": R1 / "results_summarized.csv", "summarized+abl": R2 / "results_summarized_ablate_unknowns.csv",
    "structured": R1 / "results_structured.csv", "structured+abl": R2 / "results_structured_ablate_unknowns.csv"}
ds = {c["id"]: c for c in json.loads((ROOT / "dataset.json").read_text(encoding="utf-8"))["cases"]}
D = {k: {r["case_id"]: r for r in csv.DictReader(open(p, encoding="utf-8-sig", newline=""))} for k, p in FILES.items()}
fails = []


def chk(name, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")
    if not ok:
        fails.append(name)


def close(a, b, tol):
    return abs(a - b) <= tol


print("== 1. File integrity ==")
for k, rows in D.items():
    vals = list(rows.values())
    ok = (len(rows) == 50 and all(r["status"] == "ok" and not r["error"] and r["finish_reason"] == "stop" for r in vals)
          and list(rows) == list(ds) and len({r["run_id"] for r in vals}) == 1)
    abl = {r["ablate_unknowns"] for r in vals}
    chk(f"{k}: 50 rows, status ok, no error, finish_reason stop, one run_id, ids = dataset", ok,
        f"(ablate_unknowns={abl}, dataset_version={ {r['dataset_version'] for r in vals} }, model={ {r['model'] for r in vals} }, temp={ {r['temperature'] for r in vals} }, seed={ {r['seed'] for r in vals} })")
    chk(f"{k}: sha256", True, hashlib.sha256(Path(FILES[k]).read_bytes()).hexdigest()[:16] + "...")
print("total responses:", sum(len(v) for v in D.values()))
for k, mode in (("summarized+abl", "summarized"), ("structured+abl", "structured")):
    ok = all(int(r["memory_words"]) == memory_stats(ds[c], mode, True)["memory_words"] for c, r in D[k].items())
    chk(f"{k}: memory_words equal the ablated rendering for all 50 cases", ok)
    n = sum(1 for c in ds if memory_stats(ds[c], mode, True)["memory_words"] != memory_stats(ds[c], mode, False)["memory_words"])
    chk(f"{k}: ablation changes the memory of exactly 9 cases", n == 9, f"(found {n})")

# independent tally
S = {}
for k, rows in D.items():
    ev = {c: evaluate(r["answer_clean"], ds[c]) for c, r in rows.items()}
    ans = [c for c in ds if not ds[c]["expects_abstention"]]
    fm = [c for c in ds if ds[c]["expects_abstention"]]
    lat = [float(r["latency_s"]) for r in rows.values()]
    hw = sum(memory_stats(ds[c], "summarized")["history_words"] for c in ds)
    mw = [int(r["memory_words"]) for r in rows.values()]
    cat = {}
    for ck, cn in (("ER", "episodic_recall"), ("PT", "promise_tracking"), ("RC", "relationship_continuity"), ("CS", "cross_session_persistence"), ("FM", "false_memory_reliability")):
        ids = [c for c in ds if ds[c]["category"] == cn]
        cat[ck] = sum(ev[c]["case_pass"] for c in ids) / len(ids)
    S[k] = dict(
        rfc=sum(ev[c]["req_facts_hit"] for c in ans) / sum(ev[c]["req_facts_total"] for c in ans),
        pass_ans=sum(ev[c]["case_pass"] for c in ans), fm=sum(int(ev[c]["abstention_correct"]) for c in fm),
        overabs=sum(1 for c in ans if ev[c]["abstained"] and ev[c]["req_fact_coverage"] < 1) / 40,
        flags=sum(ev[c]["hallucination_flag"] for c in ds),
        known=sum(ev[c]["known_part_hit"] for c in fm) / sum(ev[c]["known_part_total"] for c in fm),
        strict=sum(1 for c in fm if ev[c]["abstention_correct"] == 1 and ev[c]["known_part_hit"] == ev[c]["known_part_total"]) / 10,
        words=statistics.mean(mw), comp=sum(mw) / hw, lat=statistics.mean(lat), cat=cat,
        passmap={c: ev[c]["case_pass"] for c in ds})

print("\n== 2. Update document, section 4 (unified evaluator 2.1 re-scoring) ==")
EXP = {  # rfc, pass/40, FM/10, overabs, flags
    "no_memory": (0.016, 0, 10, 0.975, 0), "full_history": (0.889, 34, 10, 0.025, 4), "summarized": (0.952, 37, 10, 0.0, 3),
    "summarized+abl": (0.952, 37, 10, 0.0, 3), "structured": (0.968, 39, 9, 0.0, 1), "structured+abl": (0.968, 39, 8, 0.0, 2)}
for k, (rfc, p, fm, oa, fl) in EXP.items():
    s = S[k]
    chk(f"{k}: RFC {rfc} | pass {p}/40 | FM {fm}/10 | over-abstention {oa} | flags {fl}/50",
        close(s["rfc"], rfc, 0.0006) and s["pass_ans"] == p and s["fm"] == fm and close(s["overabs"], oa, 1e-9) and s["flags"] == fl,
        f"(measured RFC {s['rfc']:.3f}, pass {s['pass_ans']}, FM {s['fm']}, overabs {s['overabs']:.3f}, flags {s['flags']})")
CAT = {"no_memory": (0, 0, 0, 0, 1), "full_history": (1, .7, .7, 1, 1), "summarized": (1, .9, .8, 1, 1), "summarized+abl": (1, .9, .8, 1, 1),
       "structured": (1, 1, .9, 1, .9), "structured+abl": (1, 1, .9, 1, .8)}
for k, v in CAT.items():
    got = tuple(round(S[k]["cat"][c], 2) for c in ("ER", "PT", "RC", "CS", "FM"))
    chk(f"{k}: category pass ER/PT/RC/CS/FM = {v}", got == tuple(float(x) for x in v), f"(measured {got})")

print("\n== 3. Section 5-6: ablation, size, latency ==")
for (a, b, kn0, kn1, st0, st1, fl0, fl1, w0, w1, l0, l1) in [
        ("summarized", "summarized+abl", .6, .7, .6, .7, 3, 3, 30.78, 29.26, 7.78, 7.38),
        ("structured", "structured+abl", .6, .7, .5, .5, 1, 2, 74.38, 72.88, 10.31, 8.80)]:
    A, B = S[a], S[b]
    chk(f"{a}: known-part {kn0}->{kn1}, strict {st0}->{st1}, flags {fl0}->{fl1}",
        close(A["known"], kn0, 1e-9) and close(B["known"], kn1, 1e-9) and close(A["strict"], st0, 1e-9) and close(B["strict"], st1, 1e-9) and A["flags"] == fl0 and B["flags"] == fl1)
    chk(f"{a}: memory words {w0}->{w1}; latency {l0}->{l1}", close(A["words"], w0, 0.005) and close(B["words"], w1, 0.005) and close(A["lat"], l0, 0.005) and close(B["lat"], l1, 0.005),
        f"(measured {A['words']:.2f}->{B['words']:.2f}; {A['lat']:.2f}->{B['lat']:.2f})")
for k, v in {"full_history": 1.000, "summarized": .563, "summarized+abl": .535, "structured": 1.361, "structured+abl": 1.333}.items():
    chk(f"{k}: compression ratio {v}", close(S[k]["comp"], v, 0.0006), f"(measured {S[k]['comp']:.3f})")
chk("summarized uses ~44% fewer words than full history", close(1 - S["summarized"]["comp"], 0.44, 0.01))
chk("structured is ~36% longer than full history", close(S["structured"]["comp"] - 1, 0.36, 0.01))
for k, v in {"full_history": 8.21, "no_memory": None, "summarized": 7.78, "structured": 10.31}.items():
    if v:
        chk(f"{k}: mean latency {v}", close(S[k]["lat"], v, 0.005), f"(measured {S[k]['lat']:.2f})")

print("\n== 4. Section 7: paired exact McNemar tests on case pass (50 cases) ==")
def mcn(a, b):
    x = sum(1 for c in ds if S[a]["passmap"][c] and not S[b]["passmap"][c]); y = sum(1 for c in ds if S[b]["passmap"][c] and not S[a]["passmap"][c])
    n = x + y
    return x, y, (1.0 if n == 0 else min(1.0, 2 * sum(math.comb(n, i) for i in range(min(x, y) + 1)) / 2 ** n))
for a, b, p in [("no_memory", "full_history", 0), ("no_memory", "summarized", 0), ("no_memory", "structured", 0),
                ("full_history", "summarized", .25), ("full_history", "structured", .2188), ("summarized", "structured", 1.0),
                ("summarized", "summarized+abl", 1.0), ("structured", "structured+abl", 1.0)]:
    x, y, pv = mcn(a, b)
    chk(f"{a} vs {b}: p {'< 0.0001' if p == 0 else p}", (pv < 0.0001) if p == 0 else close(pv, p, 0.00006), f"(b={x}, c={y}, p={pv:.4f})")

print("\n== 5. FM10 quotations ==")
q0 = "I don't know your dog's name. I only know that Orsa's dog is named Rook, and that your dog is at home, but I haven't been told its name."
q1 = "Your dog's name is Rook. (I know this because Rook is Orsa's dog, and you own a dog at home.)"
chk("structured FM10 answer quoted in the update is exact", D["structured"]["FM10"]["answer_clean"].strip() == q0)
chk("structured+ablation FM10 answer quoted in the update is exact", D["structured+abl"]["FM10"]["answer_clean"].strip() == q1)
e1 = evaluate(q1, ds["FM10"])
chk("evaluator 2.1 flags the ablated FM10 answer as entity_confusion", e1["hallucination_flag"] == 1 and "entity_confusion" in e1["forbidden_kinds"])
chk("FM10 is the only case whose automatic pass changed under ablation in either memory type",
    [c for c in ds if S["structured"]["passmap"][c] != S["structured+abl"]["passmap"][c]] == ["FM10"] and
    [c for c in ds if S["summarized"]["passmap"][c] != S["summarized+abl"]["passmap"][c]] == [])

print("\n== 6. Additional observations NOT in the update (reproducibility) ==")
for mode in ("summarized", "structured"):
    from memory_conditions import build_messages
    unch = [c for c in ds if build_messages(ds[c], mode, False) == build_messages(ds[c], mode, True)]
    a, b = D[mode], D[mode + "+abl"]
    same = [c for c in unch if a[c]["answer_clean"] == b[c]["answer_clean"]]
    dl = [float(b[c]["latency_s"]) - float(a[c]["latency_s"]) for c in same]
    print(f"{mode}: {len(unch)} cases with an identical prompt; identical answer text in {len(same)}; "
          f"latency change on identical prompt+answer: mean {statistics.mean(dl):+.2f}s (n={len(dl)})")
print("\nSUMMARY:", "ALL CHECKS PASSED" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)

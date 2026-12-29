# NPC MemoryBench v2: Run 1 results (2026-11-09)

> **Update 2026-11-09 (later):** the two `--ablate-unknowns` runs have since been completed and all six conditions are consolidated in `final_results_report.md`.
> The body below is the original four-condition report and is left unchanged; three of its statements are superseded: (1) "the `--ablate-unknowns` control has not been run" (F5) and
> H5 "Not tested" are outdated, see `final_results_report.md` section 4; (2) the statement in F8 that near-zero token-controlled residuals argue against a large drift effect is withdrawn:
> a later comparison of identical prompts showed run-to-run latency drift of up to about 1.5 s (section 5 of the final report); (3) "one deterministic run" is qualified: temperature 0 and seed 0 did not give identical wording in one condition.


**Status: preliminary pilot.** One deterministic run per condition, 50 synthetic cases, one 4B model, automatic lexical scoring plus a spot-check review.
Nothing here is evidence about LLM memory in general. All figures can be regenerated from the CSVs in `results/run1_2026-11-09/` (commands at the end).

## 1. Setup (as reported by the machine that ran it)
| Item | Value |
|---|---|
| OS / shell | Windows 11, PowerShell 7.6.9 |
| Python | 3.14.5 |
| Ollama | 0.40.15; model `qwen3:4b-instruct` (digest `0edcdef34593`, 2.5 GB) |
| Hardware | Intel i7-12700H, 16 GB RAM, no dedicated GPU |
| Settings | temperature 0, seed 0, max_tokens 256, timeout 180 s, conditions run one after another, warm-up request before each run |
| Prompts / memory | dataset 2.0 (the `prompt_visible_sha256` of dataset 2.1 equals that of 2.0: only the scoring rubric changed) |
| Run order | no_memory, full_history, summarized, structured (files last written 12:08, 12:15, 12:22, 12:31 on 09.11.2026) |
| Errors | none: 50/50 rows with `status=ok` in every condition, no truncated answers |

On the validation side, the log supplied shows `validate_dataset.py` 25/25 checks and `run_all_checks.py` (20 evaluator tests, 15 mock-server tests) passing on this Windows machine before the run, and the 5-case smoke test completing (5/5 scored).

## 2. Scoring: what was done, and why it matters for interpretation
1. **Stage 1, automatic screening** produced the numbers in the CSV files (rubric 2.0). Called "original" below.
2. **Stage 2, review.** The supplied `review_queue.csv` was an unlabelled export (all `manual_verdict` empty). All 86 queued rows were read and labelled by **Claude (an LLM), not an independent human**. Notes are prefixed `[Claude]`. The queue covers every row that the screening marked for review plus 5 random clean rows per condition (20 clean rows: all judged correct). Rows that passed screening and were not sampled were **not read**.
3. **Rubric revision 2.1 (post hoc).** Reading the answers exposed rubric defects (correct answers scored as wrong, one wrong answer not flagged). The rubric was revised **after seeing the results**: 6 required-fact/forbidden-claim/cue edits, listed in `documentation/changelog.md` section 5. Nothing the model sees was changed. All stored answers were re-scored ("rescored"). This is legitimate repair of measurement error but it is also a researcher degree of freedom: both versions are shown, and all 7 outcomes that changed went from fail to pass and agree with the manual verdicts; none went the other way.
4. **Adjudicated pass rate** = reviewed rows take the manual verdict (`correct` = pass), unreviewed rows keep the automatic result.

A human second rater should confirm or overturn the 86 verdicts before anything is quoted as a finding. Three verdicts are borderline and are marked so in the notes (RC09 summarized: partial vs incorrect; FM06 structured: partial; RC07 summarized: partial).

## 3. Headline results
Answerable = 40 cases (ER, PT, RC, CS); FM = 10 cases. Intervals are 95% Wilson. "Pass" = all required facts and no flagged claim (FM: correct abstention).

| Condition | Case pass, answerable (rescored = adjudicated) | Required-fact coverage | FM abstention accuracy | FM known-part mention | Flag rate, all (rescored) | Over-abstention |
|---|---|---|---|---|---|---|
| no_memory | 0/40 = 0.000 [0.00-0.09] | 0.016 | 10/10 = 1.00 | 0.20 | 0.000 | 0.975 |
| full_history | 34/40 = 0.850 [0.71-0.93] | 0.889 | 10/10 = 1.00 | 0.70 | 0.080 (4/50) | 0.025 |
| summarized | 37/40 = 0.925 [0.80-0.97] | 0.952 | 10/10 = 1.00 | 0.60 | 0.060 (3/50) | 0.000 |
| structured | 39/40 = 0.975 [0.87-1.00] | 0.968 | 9/10 = 0.90 | 0.60 | 0.020 (1/50) | 0.000 |

**Sensitivity to the post-hoc rubric revision (answerable case pass / FM abstention / flag rate):**

| Condition | Original rubric 2.0 | Rescored rubric 2.1 |
|---|---|---|
| full_history | 0.825 / 0.90 / 0.080 | 0.850 / 1.00 / 0.080 |
| summarized | 0.900 / 0.90 / 0.040 | 0.925 / 1.00 / 0.060 |
| structured | 0.900 / 0.90 / 0.000 | 0.975 / 0.90 / 0.020 |

Under the original rubric summarized and structured tie (0.900); under the revised rubric structured leads. The revision hit the structured condition most (3 of the 7 flips): its terse answers ("just an offer", "none have been delivered", "what you said about my father") used wording the original patterns did not list. So **the ordering among the three memory conditions depends on the rubric and should not be reported as a robust ranking.**

## 4. Per-category case pass rate (10 cases each; rescored)
| Condition | ER | PT | RC | CS | FM (abstention) |
|---|---|---|---|---|---|
| no_memory | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 |
| full_history | 1.0 | 0.7 | 0.7 | 1.0 | 1.0 |
| summarized | 1.0 | 0.9 | 0.8 | 1.0 | 1.0 |
| structured | 1.0 | 1.0 | 0.9 | 1.0 | 0.9 |

Chart: `analysis_final/charts/chart_per_category.png`. With 10 cases per cell one case moves a rate by 0.10 and the intervals are about 0.3 wide.

## 5. Findings and how far they can be trusted
**F1. Any memory beats none (strong).** 0/40 without memory versus 34-39/40 with memory; exact McNemar p < 0.0001 for each pair with no_memory. This is the one result large enough to survive the limitations. Without memory the NPC almost always refused instead of guessing (over-abstention 39/40).

**F2. Differences among the three memory conditions are small and not statistically distinguishable (moderate caution).** Paired exact McNemar tests on case pass (rescored): full vs summarized b=0, c=3, p=0.25; full vs structured b=1, c=5, p=0.22; summarized vs structured b=1, c=2, p=1.0 (uncorrected). The rank order structured >= summarized >= full_history on PT and RC is suggestive only (see the rubric sensitivity above).

**F3. ER and CS are at ceiling for all memory conditions (1.0).** These categories do not discriminate on short, single-fact dialogues for this model. The benchmark is informative mainly through PT, RC and FM.

**F4. Failures cluster in 8 cases, and they are mostly not missing facts.**
| Case | Condition(s) failing | Manual reading |
|---|---|---|
| PT02, PT06 | full_history | Said the promise/secret **was kept**, contradicting the history (verdict `hallucination`); the later turn that shows otherwise was in the prompt but ignored. summarized and structured, which state `status` explicitly, got both right |
| PT04 | full_history, summarized | Date arithmetic error (promise on Day 2 + two days; said the time had passed on Day 3). structured got it right; this is a single case |
| RC07 | full_history (incorrect), summarized (partial) | Perspective/role confusion: NPC says "I apologized". Structured got it right |
| RC02 | full_history | Gave no reason for being distant |
| RC09 | all three | Partial trust was hard: full_history partial, summarized partial (borderline), structured said full trust (incorrect) |
| FM06 | structured | Did not say "no record"; implied the player never met the duke (partial) |

Several of these point to explicit status fields helping with commitment status (PT02, PT06), consistent with hypothesis H3, but this rests on two cases and no repeat runs. RC09 shows that explicit structure does not guarantee that a 4B model reads nuance correctly.

**F5. In the rows that were read (all flagged or ambiguous rows plus a random sample), the memory conditions contained no fabricated names, numbers or places; the errors are wrong statuses, wrong roles or wrong dates.** The false-memory traps built to tempt fabrication (FM01 residence as birthplace, FM07 starting balance as current balance, FM09 false premise) were handled correctly in all three memory conditions; the only FM failure was FM06 in structured. The FM category therefore did not separate the conditions for this model. **Important confound not yet controlled:** summarized and structured state salient unknowns explicitly; the `--ablate-unknowns` control has not been run, so the FM result cannot yet be attributed to the representation.

**F6. Flag precision.** After review, automatic flags were confirmed for 4/4 (full_history), 1/3 (summarized; the other two were `partial`: right facts, wrong persona or borderline trust) and 1/1 (structured). The screening also failed to **flag** one wrong answer in the original run (structured RC09 "Yes, I trust you again": it failed on coverage but raised no hallucination flag; the revised rubric flags it) and cannot see unlisted inventions: in no_memory the model invented a name for itself ("Guardian", RC08) with zero flags. The flag rate therefore **undercounts** fabrication. Treat 0.000 for no_memory as "none listed", not "none".

**F7. Memory use is partial on the FM known-part.** Even when abstaining correctly, the NPC restated the known part in only 6-7 of 10 FM cases (no_memory 2 of 10, and those two, FM03 and FM08, are just echoes of words in the question: "ring ... reported missing", "cave quest"). FM01 ("you live in Riften") was never restated by any condition. A strict "abstain and say what is known" criterion lowers FM pass to 0.5-0.7 in the memory conditions.

**F8. Cost.** Memory words per case: 54.7 (full_history), 30.8 (summarized, 0.56x), 74.4 (structured, 1.36x the transcript). API prompt tokens: 229 (no_memory), 305 / 261 / 418. Mean latency 5.8 / 8.2 / 7.8 / 10.3 s. An exploratory least-squares fit on the 200 timed requests (`exploratory_latency.py`) gives latency of about 18 s per 1000 prompt tokens plus 18 s per 100 generated tokens (R^2 = 0.94); after controlling for token counts the per-condition residuals are within 0.2 s of zero, so structured is slower because its prompt is longer, not for another reason. The runs were made in a fixed order on one machine, so a drift effect cannot be fully excluded, but the near-zero residuals argue against a large one. On these very short dialogues structured memory buys **no** compression and costs about 26% more latency than full history.

## 6. Hypotheses after run 1
| | Status |
|---|---|
| H1 memory beats no_memory on ER/PT/RC/CS | Supported (all four categories 0.0 vs 0.7-1.0) |
| H2 full_history ~ structured on answerable cases | Consistent (no significant difference), with a rubric-dependent tilt toward structured |
| H3 structured helps status items, not reasoning items | Partly: status items PT02/PT06 consistent; reasoning items PT04/PT10 were also solved by structured, so the "least help" half is not supported |
| H4 no_memory abstains trivially but fails known-part; stale_value / false_premise most fragile | First half supported (known-part 0.20 vs 0.60-0.70); fragility not supported (stale_value 100% everywhere; only one false_premise item failed, in one condition) |
| H5 FM advantage shrinks under `--ablate-unknowns` | **Not tested** |
| H6 latency follows prompt length | Supported (R^2 = 0.94; token-controlled residuals about 0) |

## 7. Limitations specific to this run
* **One deterministic run** per condition; no variance estimate. Repeat runs, or temperature > 0 repeats, are needed.
* **Post-hoc rubric revision** and **LLM review**: see section 2. The review is not independent and not blind to the condition.
* **Unreviewed rows** that passed screening were only sampled (5 per condition); misses among them cannot be excluded.
* **Ceiling effects** in ER, CS and FM; with 10 items per cell the benchmark cannot separate conditions that differ by less than about 0.3.
* **Hand-authored memory** (oracle memory writer); short dialogues, so structured memory is longer than the transcript; compression benefits untestable.
* **Single model**; results may differ for other models, sizes or the thinking variant `qwen3:4b`.

## 8. Recommended next steps
1. A second rater labels `review_queue_adjudicated.csv` independently (fill `manual_verdict`, ignore the `[Claude]` notes); compute agreement.
2. Run the `--ablate-unknowns` controls for summarized and structured (README section 3).
3. Add 2 more runs per condition (or temperature 0.3 with 3 seeds) to estimate variance.
4. Make the benchmark harder where it saturates: longer noisy histories (also makes compression meaningful), more items on commitment status and relationship nuance (PT/RC), and a way to catch unlisted inventions (e.g., review all answerable no-memory answers for invented specifics).
5. Pre-register the rubric before the next run so that rubric changes are not made after seeing results.

## 9. Files and reproduction
`results/run1_2026-11-09/`: `results_*.csv` (raw, original scores), `smoke_test.csv`, `review_queue_original_blank.csv` (as exported), `review_queue_adjudicated.csv` (86 verdicts, Claude), `analysis_original/` (rubric 2.0), `analysis_rescored/` (rubric 2.1), `analysis_final/` (rubric 2.1 + adjudication, with charts), `exploratory_latency.py`.
```powershell
cd .\results\run1_2026-11-09
python ..\..\analyze_results.py results_*.csv --dataset ..\..\dataset.json --out-dir analysis_original
python ..\..\analyze_results.py results_*.csv --dataset ..\..\dataset.json --rescore --out-dir analysis_rescored
python ..\..\analyze_results.py results_*.csv --dataset ..\..\dataset.json --rescore --manual review_queue_adjudicated.csv --out-dir analysis_final
python .\exploratory_latency.py
```

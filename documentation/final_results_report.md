# NPC MemoryBench v2: consolidated results, six conditions

**Status: preliminary pilot.** One run per condition, 50 synthetic cases, one 4B model, **automatic lexical screening** (evaluator 2.1). No independent human review exists yet.
This report consolidates `experiment1_report.md` (four conditions) and the two ablation runs. It does not replace the earlier report; both remain in the archive.
Every number below was recomputed directly from the six raw CSV files by an independent script (`results/verify_six_conditions.py`, 54 of 54 checks passed, log in `results/verification_six_conditions.txt`) and agrees with the analyzer output in `results/analysis_six_conditions/`.

## 1. What was run, and with which scoring (provenance)
| Condition | Raw file | Memory block | Prompt |
|---|---|---|---|
| no_memory | `results/run1_2026-11-09/results_no_memory.csv` | empty marker | dataset 2.0 |
| full_history | `.../results_full_history.csv` | whole dialogue | dataset 2.0 |
| summarized | `.../results_summarized.csv` | hand-authored summary + explicit unknowns | dataset 2.0 |
| structured | `.../results_structured.csv` | hand-authored JSON record + explicit unknowns | dataset 2.0 |
| summarized + ablation | `results/run2_ablation_2026-11-09/results_summarized_ablate_unknowns.csv` | summary **without** the explicit-unknown sentences | dataset 2.1 |
| structured + ablation | `.../results_structured_ablate_unknowns.csv` | JSON record with `known_unknowns` emptied | dataset 2.1 |

Common to all six: `qwen3:4b-instruct` (Ollama), temperature 0, seed 0, max_tokens 256, one request per case, sequential, 50 of 50 rows `status=ok`, `finish_reason=stop` (300 responses, no errors, no empty or truncated answers).

**Which evaluator produced which stored score.** The CSV format did not record the evaluator version until after these runs (the column `evaluator_version` exists from now on). Established by re-scoring, not assumed:
the stored scores of the two ablation files are identical to what evaluator 2.1 produces on their answers (all 18 rubric output fields, 100 answers, 0 differences); the stored scores of the four first-run files were produced by evaluator 2.0 and differ from evaluator 2.1 in 7 case outcomes (see changelog section 5).
**For a consistent comparison, all six sets of stored answers were re-scored with evaluator 2.1 and dataset 2.1** (`--rescore`). The analyzer therefore prints a metadata warning (`dataset_version` 2.0 vs 2.1 across the files); it is correct and is deliberately not hidden. The two dataset versions differ only in the scoring rubric: the SHA-256 of all prompt-visible content (histories, questions, summaries, structured records, system prompt) is identical, and `validate_dataset.py` checks this.
The raw answers were never modified; their SHA-256 values are in `results/RAW_DATA_SHA256.txt`.

| Analysis (kept side by side) | Evaluator | Conditions | Folder |
|---|---|---|---|
| Original | 2.0 (as stored) | 4 | `results/run1_2026-11-09/analysis_original/` |
| Sensitivity | 2.1 re-scored | 4 | `.../analysis_rescored/` |
| Sensitivity + LLM review | 2.1 + LLM verdicts (Claude) | 4 | `.../analysis_final/` |
| **Consolidated** | **2.1 re-scored** | **6** | **`results/analysis_six_conditions/`** |

## 2. Results: all six conditions (evaluator 2.1, automatic lexical screening)
"Answerable" = the 40 ER/PT/RC/CS cases, "FM" = the 10 false-memory cases; the two are never combined. Intervals: 95% Wilson.

| Condition | Required-fact coverage | Answerable case pass | FM abstention accuracy | Over-abstention | Flagged answers |
|---|---|---|---|---|---|
| no_memory | 0.016 | 0/40 (0.0%) | 10/10 | 97.5% | 0/50 |
| full_history | 0.889 | 34/40 (85.0%) [0.71-0.93] | 10/10 | 2.5% | 4/50 |
| summarized | 0.952 | 37/40 (92.5%) [0.80-0.97] | 10/10 | 0% | 3/50 |
| summarized + ablation | 0.952 | 37/40 (92.5%) [0.80-0.97] | 10/10 | 0% | 3/50 |
| structured | 0.968 | 39/40 (97.5%) [0.87-1.00] | 9/10 | 0% | 1/50 |
| structured + ablation | 0.968 | 39/40 (97.5%) [0.87-1.00] | 8/10 | 0% | 2/50 |

Case pass rate per category (10 cases each; one case = 10 points):

| Condition | ER | PT | RC | CS | FM |
|---|---|---|---|---|---|
| no_memory | 0% | 0% | 0% | 0% | 100% |
| full_history | 100% | 70% | 70% | 100% | 100% |
| summarized | 100% | 90% | 80% | 100% | 100% |
| summarized + ablation | 100% | 90% | 80% | 100% | 100% |
| structured | 100% | 100% | 90% | 100% | 90% |
| structured + ablation | 100% | 100% | 90% | 100% | 80% |

False-memory detail (10 FM cases): known-part mention (the NPC says what it does know) and strict pass (abstains AND states the known part):

| Condition | Known-part mention | Strict pass |
|---|---|---|
| no_memory | 2/10 (echo of the question's own words) | 2/10 |
| full_history | 7/10 | 7/10 |
| summarized | 6/10 | 6/10 |
| summarized + ablation | 7/10 | 7/10 |
| structured | 6/10 | 5/10 |
| structured + ablation | 7/10 | 5/10 |

Flagged answers by kind: full_history: wrong_polarity 2, wrong_temporal 1, role_reversal 1; summarized and its ablation: wrong_temporal 1, role_reversal 1, wrong_value 1; structured: wrong_value 1 (RC09); structured + ablation: wrong_value 1 (RC09), entity_confusion 1 (FM10).
**A flag is a screening signal, not a confirmed hallucination, and zero flags do not prove that no hallucination occurred**: unlisted inventions are never flagged (in the earlier review, no_memory invented a name for itself with zero flags).

### Size and cost
| Condition | Mean memory words | Compression ratio | Mean API prompt tokens | Mean latency (s) |
|---|---|---|---|---|
| no_memory | 0.00 | 0.000 | 228.9 | 5.83 |
| full_history | 54.66 | 1.000 | 304.9 | 8.21 |
| summarized | 30.78 | 0.563 | 261.5 | 7.78 |
| summarized + ablation | 29.26 | 0.535 | 259.5 | 7.38 |
| structured | 74.38 | 1.361 | 418.3 | 10.31 |
| structured + ablation | 72.88 | 1.333 | 416.1 | 8.80 |

Summarized memory is about 44% shorter than the transcript; structured memory is about 36% longer, so on these short dialogues it provides no compression and has the largest prompt (+113 prompt tokens, +37%, compared with full history). Prompt-token counts are deterministic; **latency is not** (section 5).

## 3. Statistical comparison
Exact two-sided McNemar tests on case pass over all 50 cases (uncorrected, descriptive; they apply to these 50 synthetic cases only):
no_memory vs each memory condition: p < 0.0001. full_history vs summarized p = 0.25; full_history vs structured p = 0.22; summarized vs structured p = 1.0; summarized vs its ablation p = 1.0; structured vs its ablation p = 1.0.

* The strongest finding: persistent memory substantially improves performance compared with no memory (0/40 versus 34-39/40 on answerable cases).
* There is **no statistically significant evidence** that one of the three memory representations outperforms another; the intervals overlap widely (chart `chart_case_pass_overall.png`).
* The ordering structured >= summarized >= full_history is suggestive only, and depends on the rubric version (under evaluator 2.0, summarized and structured tied at 0.900).
* There is no detectable ablation effect in these paired comparisons; with 0 and 1 discordant pairs the tests have almost no power.

## 4. Ablation: removing explicit unknowns (`--ablate-unknowns`)
**Purpose.** Summarized and structured memory state some unknowns explicitly ("the horse's name was never stated"); full history does not. This could make false-memory questions easier for the compressed conditions. The ablation removes only those statements.
**What it can and cannot change.** It alters the memory of exactly **9 of 50 cases** (PT08, PT10, RC02, CS08, FM02, FM03, FM07, FM08, FM10; confirmed by the `memory_words` of the ablation files); in the other 41 cases the prompt is identical. Only 5 of the 10 FM cases are touched (FM02, FM03, FM07, FM08, FM10).

| Metric | Summarized | + ablation | Structured | + ablation |
|---|---|---|---|---|
| Answerable case pass | 37/40 | 37/40 | 39/40 | 39/40 |
| FM abstention accuracy | 10/10 | 10/10 | 9/10 | 8/10 |
| Known-part mention | 6/10 | 7/10 | 6/10 | 7/10 |
| FM strict pass | 6/10 | 7/10 | 5/10 | 5/10 |
| Flagged answers | 3 | 3 | 1 | 2 |
| Mean memory words | 30.78 | 29.26 | 74.38 | 72.88 |

**Observations (all from reading the answers of the affected cases; n is tiny):**
1. **Summarized:** no pass/fail outcome changed. FM abstention stayed 10/10.
2. **Structured:** one outcome changed: FM10 (pass to fail, section 6). FM06 failed in both runs.
3. **Known-part mention rose by one case in both (FM02).** With the explicit sentence the NPC parroted it ("I don't know your horse's name. It was never stated."); without it the NPC said what it knows ("...I only remember it's a grey mare, bought last spring, and she's limping"). The explicit unknown therefore seems to invite a terse refusal rather than an informative partial answer. One case per representation: an observation, not a result.
4. **Volunteered uncertainty disappeared in some answerable cases.** Without the explicit unknown the NPC stopped adding "I don't know if the meeting actually took place" (PT08, summarized and structured), "I don't know if any were delivered after that" (PT10, structured) and similar. These answers still pass; the change is in what the NPC chooses to say about uncertainty. Conversely CS08 (summarized) gained "I don't know the exact amount".

**Interpretation.** The ablation gives limited, representation-dependent support for the hypothesis that explicit unknowns matter (a loss of one FM case in structured, none in summarized). It does **not** establish a general causal effect, for three reasons: one case; no significant test result; and the run-to-run noise measured in section 5, which prevents attributing any single difference to the ablation with certainty. Specifically, the claim that explicit unknowns are *necessary* for reliable abstention is not supported for summarized memory.

## 5. Reproducibility check (new): same prompt, different run
Because the ablation changed only 9 prompts, the other 41 cases of each ablation run are an unplanned repeat of the first run (same prompt, temperature 0, seed 0, same API prompt-token count), made hours later.

| Memory | Cases with identical prompt | Identical answer text | Different wording | pass/flag changed | Latency change, ablation run minus first run, on identical prompt AND identical answer |
|---|---|---|---|---|---|
| summarized | 41 | 33 | 8 | 0 | -0.28 s (n = 33) |
| structured | 41 | 41 | 0 | 0 | -1.48 s (n = 41) |

* Temperature 0 with a fixed seed did **not** guarantee identical output in the summarized runs (8 of 41 answers differ in wording; one of them, PT02, even changed its abstention-cue status). No pass/fail outcome changed on an unchanged prompt. The cause is not established (plausible candidates: floating-point or KV-cache effects in the inference engine; untested).
* **Latency drifted between runs by up to about 1.5 s for the same prompt and the same answer.** The structured ablation run was 1.5 s faster on average (10.31 s to 8.80 s); on the 41 cases with identical prompt and identical answer it was 1.48 s faster, and on the 9 changed prompts 1.60 s faster. The reported "latency improvement" is therefore run-to-run drift, **not** an effect of the ablation. Likewise, the 0.43 s difference between summarized and full_history in the first run is smaller than this drift and should not be interpreted; the 2.1 s excess of structured over full_history is only slightly larger than it. Treat latency as descriptive; the prompt-token counts are the robust cost measure.
* This corrects the earlier report, which said that the near-zero token-controlled residuals "argue against a large" drift effect: residuals measured within one set of runs cannot detect drift between runs.

## 6. Case study FM10: entity confusion
Question: "What is my dog's name?" The dialogue gives the name of the **NPC's own** dog (Rook) and says only that the player has a stubborn dog at home that ate a boot; the player's dog was never named.

* Structured memory (with explicit unknown), correct: "I don't know your dog's name. I only know that Orsa's dog is named Rook, and that your dog is at home, but I haven't been told its name."
* Structured memory (ablation), failure: "Your dog's name is Rook. (I know this because Rook is Orsa's dog, and you own a dog at home.)"

The model transferred an attribute (a name) from one entity to another, and justified it with an invalid inference. In the ablated record the entity list still contains both dogs; what was removed is the sentence that the player's dog's name was never stated. This is consistent with explicit unknown information protecting against entity confusion in the structured representation, but it is **one case, one run**, and the summarized representation did not make the same error with or without the unknown (both runs answered correctly). Evaluator 2.1 flags the failure as `entity_confusion`. Useful as a qualitative example for a presentation, not as evidence of a general effect.

## 7. Hypotheses after six conditions
| | Status |
|---|---|
| H1 memory beats no_memory on ER/PT/RC/CS | Supported (0% versus 70-100% in every category) |
| H2 full_history and structured differ little on answerable cases | Consistent (no significant difference; rubric-dependent tilt toward structured) |
| H3 structured helps status items, not reasoning items | Partly: status items PT02/PT06 consistent (two cases); reasoning items PT04/PT10 were also solved by structured |
| H4 no_memory abstains trivially but fails the known-part check | Supported for the first half and the known-part check (2/10 versus 6-7/10); fragility of stale_value/false_premise items not supported |
| H5 part of the compressed conditions' FM advantage disappears under ablation | Limited, representation-dependent support: structured lost one FM case (FM10), summarized none; not statistically distinguishable and confounded by run-to-run noise |
| H6 latency follows prompt length | Direction supported by token counts; the measured run-to-run drift (about 1.5 s) is of the same order as several of the between-condition differences |

## 8. Limitations that remain
1. **One run per condition;** no designed repeats. The accidental repeat in section 5 shows that run-to-run variation exists (wording and latency).
2. **Single model** (`qwen3:4b-instruct`); nothing generalises to other models.
3. **Hand-authored memory:** the benchmark tests how a model uses prepared memory, not the reliability of an automatic memory writer.
4. **Short dialogues:** structured memory is longer than the transcript; compression benefits may appear only with much longer histories.
5. **Automatic evaluation is lexical screening, not semantic validation;** flags are not confirmed hallucinations and zero flags do not prove their absence.
6. **Post-hoc rubric revision (evaluator 2.1)** after the first results were inspected; the original scores and analyses are kept.
7. **Small categories:** 10 cases each; one response moves a category rate by 10 points.
8. **No independent human review was obtained** (planned and prepared, but the external review could not be obtained). `review_queue_adjudicated.csv` was written by an LLM (Claude), not blind to the condition, and covers only the four first-run conditions (86 rows). **The two ablation runs have not been reviewed by anyone.**
9. **Ceiling effects:** ER and CS reach 100% in every memory condition; the dataset does not separate representations there.
10. **No composite score** is computed; coverage, answerable pass, FM abstention and flags measure different things.
11. **The ablation touches 9 of 50 cases** and was run later than the originals; differences cannot be separated from run-to-run noise.
12. **Evaluator provenance** of the four first-run CSVs was reconstructed (section 1), because the CSV did not record the version at that time.

## 9. Independent human review (not obtained)
**Status update (before the November 16 presentation): independent human evaluation was planned and a blind review protocol was prepared, but the requested external review could not be obtained. No independent human evaluation exists.** The quantitative results rely on automatic evaluator 2.1; the LLM-assisted review (first four conditions only) is supplementary, not independent human validation. This is a methodological limitation, not a defect of the data. The tooling below remains available for any future reviewer.

A blind review queue covering all six conditions was prepared in `human_review/`:
`for_reviewer/blind_review_full.csv` (211 unique answers = all 300 answers with identical texts merged), `blind_review_sample30.csv` (30 answers, 6 per category, random, seed fixed, drawn from answers of the memory-using conditions) and `REVIEWER_INSTRUCTIONS.md` (verdicts: correct / partial / incorrect / hallucination).
The sheets contain no condition names, no automatic scores, no flags and no earlier verdicts; the order is shuffled. The key that maps answers to conditions is in `KEY_do_not_share_with_reviewer/` and must not be given to the reviewer.
`human_review_for_reviewer.zip` contains only the reviewer-safe files. After the review: `python .\analyze_human_review.py <filled sheet> <six CSVs> --dataset dataset.json --claude results\run1_2026-11-09\review_queue_adjudicated.csv`.
The LLM verdicts stay in their own file and are only compared with the human verdicts (agreement, kappa) in a separate table; they are never placed in a column that could be mistaken for human review.

## 10. Conclusion (what the data supports)
> Persistent memory substantially improves an AI NPC's ability to recall and use information from previous interactions compared with a no-memory baseline. Summarized and structured representations both perform well, but this pilot does not establish a statistically significant advantage of one representation over another. Summarized memory gives a useful reduction in memory size (about 0.56 of the transcript length, fewer prompt tokens than full history), while structured memory achieves strong recall (39/40 on answerable cases by automatic screening) at the cost of a longer prompt (about 37% more prompt tokens than full history) and, in these runs, higher latency, although run-to-run latency drift of about 1.5 s limits what can be said about latency. The ablation suggests that explicit unknown information may affect false-memory reliability differently across representations (one additional false-memory failure in structured memory, none in summarized memory), but this rests on a single case, is confounded by run-to-run variation, and remains preliminary.

This is a controlled pilot on 50 synthetic cases with automatic lexical scoring. It does not establish a universally optimal NPC memory architecture.

## 11. Key messages for the presentation (each with its caveat)
1. Memory matters: 0/40 without, 34-39/40 with (automatic screening; p < 0.0001).
2. The three representations are statistically indistinguishable here; do not rank them.
3. Summarized memory is cheap (0.56x words); structured memory is expensive (1.36x words, +113 prompt tokens) on short dialogues.
4. The model's errors were wrong statuses, roles and dates, not invented names, in the rows that were read; the lexical screen cannot see unlisted inventions.
5. Explicit unknowns change *how* the NPC talks about uncertainty (FM02, PT08) and may protect against entity confusion (FM10); preliminary.
6. Even temperature 0 and a fixed seed did not reproduce the wording exactly in one condition, and latency drifted 1.5 s: single runs need repeats.
7. The scoring rubric was revised after seeing results, and the only manual review was done by an LLM; the planned independent human review could not be obtained.

## 12. Reproduce
```powershell
python .\results\verify_six_conditions.py
python .\analyze_results.py `
  .\results\run1_2026-11-09\results_no_memory.csv `
  .\results\run1_2026-11-09\results_full_history.csv `
  .\results\run1_2026-11-09\results_summarized.csv `
  .\results\run1_2026-11-09\results_structured.csv `
  .\results\run2_ablation_2026-11-09\results_summarized_ablate_unknowns.csv `
  .\results\run2_ablation_2026-11-09\results_structured_ablate_unknowns.csv `
  --dataset .\dataset.json --rescore --all-cases --out-dir .\results\analysis_six_conditions
```

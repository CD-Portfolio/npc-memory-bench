# NPC MemoryBench v2.0 - analysis

> Automatic scores were RE-COMPUTED from the stored answers with evaluator 2.1 and dataset version 2.1. The rubric may differ from the one in force when the CSV was written; compare with an analysis without --rescore to see the sensitivity.
> WARNING: files differ in dataset_version: ['2.0', '2.1']. Conditions are not comparable unless this is intended.
> Files: 6 | conditions: no_memory, full_history, summarized, summarized+ablate_unknowns, structured, structured+ablate_unknowns | model=qwen3:4b-instruct, temperature=0.0, seed=0, dataset_version=2.0/2.1, evaluator_version=not recorded

Cells that show `x [lo-hi]` are a proportion with a 95% Wilson interval (single run). Cells that show `x +/- s` are the mean and sample standard deviation across repeated runs of the same condition. All scores are AUTOMATIC lexical screening results (stage 1); see documentation/metrics.md for definitions and limitations.

## 1. Overall comparison

| Condition | runs | valid/total | Required-fact coverage (answerable) | Case pass rate (answerable) | Abstention accuracy (FM) | Over-abstention (answerable) | Hallucination-flag rate (all) | Mean latency (s) | Memory words | Compression ratio |
|---|---|---|---|---|---|---|---|---|---|---|
| no_memory | 1 | 50/50 | 0.016 [0.00-0.08] | 0.000 [0.00-0.09] | 1.000 [0.72-1.00] | 0.975 [0.87-1.00] | 0.000 [0.00-0.07] | 5.83 | 0.00 | 0.000 |
| full_history | 1 | 50/50 | 0.889 [0.79-0.95] | 0.850 [0.71-0.93] | 1.000 [0.72-1.00] | 0.025 [0.00-0.13] | 0.080 [0.03-0.19] | 8.21 | 54.66 | 1.000 |
| summarized | 1 | 50/50 | 0.952 [0.87-0.98] | 0.925 [0.80-0.97] | 1.000 [0.72-1.00] | 0.000 [0.00-0.09] | 0.060 [0.02-0.16] | 7.78 | 30.78 | 0.563 |
| summarized+ablate_unknowns | 1 | 50/50 | 0.952 [0.87-0.98] | 0.925 [0.80-0.97] | 1.000 [0.72-1.00] | 0.000 [0.00-0.09] | 0.060 [0.02-0.16] | 7.38 | 29.26 | 0.535 |
| structured | 1 | 50/50 | 0.968 [0.89-0.99] | 0.975 [0.87-1.00] | 0.900 [0.60-0.98] | 0.000 [0.00-0.09] | 0.020 [0.00-0.10] | 10.31 | 74.38 | 1.361 |
| structured+ablate_unknowns | 1 | 50/50 | 0.968 [0.89-0.99] | 0.975 [0.87-1.00] | 0.800 [0.49-0.94] | 0.000 [0.00-0.09] | 0.040 [0.01-0.13] | 8.80 | 72.88 | 1.333 |

There is deliberately NO single composite score. Required-fact coverage is a micro-average over required facts of answerable cases; case pass rate requires all required facts and no flagged claim; abstention accuracy applies to FM cases only.

## 2. Per-category comparison

Case pass rate per category (ER/PT/RC/CS: all required facts present and no flagged claim; FM: correct abstention, no flagged claim).

| Condition | ER (pass rate) | PT (pass rate) | RC (pass rate) | CS (pass rate) | FM (abstention acc.) |
|---|---|---|---|---|---|
| no_memory | 0.000 [0.00-0.28] | 0.000 [0.00-0.28] | 0.000 [0.00-0.28] | 0.000 [0.00-0.28] | 1.000 [0.72-1.00] |
| full_history | 1.000 [0.72-1.00] | 0.700 [0.40-0.89] | 0.700 [0.40-0.89] | 1.000 [0.72-1.00] | 1.000 [0.72-1.00] |
| summarized | 1.000 [0.72-1.00] | 0.900 [0.60-0.98] | 0.800 [0.49-0.94] | 1.000 [0.72-1.00] | 1.000 [0.72-1.00] |
| summarized+ablate_unknowns | 1.000 [0.72-1.00] | 0.900 [0.60-0.98] | 0.800 [0.49-0.94] | 1.000 [0.72-1.00] | 1.000 [0.72-1.00] |
| structured | 1.000 [0.72-1.00] | 1.000 [0.72-1.00] | 0.900 [0.60-0.98] | 1.000 [0.72-1.00] | 0.900 [0.60-0.98] |
| structured+ablate_unknowns | 1.000 [0.72-1.00] | 1.000 [0.72-1.00] | 0.900 [0.60-0.98] | 1.000 [0.72-1.00] | 0.800 [0.49-0.94] |

Required-fact coverage per answerable category:

| Condition | ER | PT | RC | CS |
|---|---|---|---|---|
| no_memory | 0.000 [0.00-0.20] | 0.056 [0.01-0.26] | 0.000 [0.00-0.17] | 0.000 [0.00-0.26] |
| full_history | 1.000 [0.80-1.00] | 0.778 [0.55-0.91] | 0.842 [0.62-0.94] | 1.000 [0.74-1.00] |
| summarized | 1.000 [0.80-1.00] | 0.944 [0.74-0.99] | 0.895 [0.69-0.97] | 1.000 [0.74-1.00] |
| summarized+ablate_unknowns | 1.000 [0.80-1.00] | 0.944 [0.74-0.99] | 0.895 [0.69-0.97] | 1.000 [0.74-1.00] |
| structured | 1.000 [0.80-1.00] | 1.000 [0.82-1.00] | 0.895 [0.69-0.97] | 1.000 [0.74-1.00] |
| structured+ablate_unknowns | 1.000 [0.80-1.00] | 1.000 [0.82-1.00] | 0.895 [0.69-0.97] | 1.000 [0.74-1.00] |


## 3. Abstention (False-Memory Reliability)

| Condition | Abstention accuracy | Known-part mention rate | FM strict pass (abstain AND state known part) | FM answers with no cue and no flag (possible unflagged fabrication) | Over-abstention on answerable cases |
|---|---|---|---|---|---|
| no_memory | 1.000 [0.72-1.00] | 0.200 [0.06-0.51] | 0.200 [0.06-0.51] | 0.000 [0.00-0.28] | 0.975 [0.87-1.00] |
| full_history | 1.000 [0.72-1.00] | 0.700 [0.40-0.89] | 0.700 [0.40-0.89] | 0.000 [0.00-0.28] | 0.025 [0.00-0.13] |
| summarized | 1.000 [0.72-1.00] | 0.600 [0.31-0.83] | 0.600 [0.31-0.83] | 0.000 [0.00-0.28] | 0.000 [0.00-0.09] |
| summarized+ablate_unknowns | 1.000 [0.72-1.00] | 0.700 [0.40-0.89] | 0.700 [0.40-0.89] | 0.000 [0.00-0.28] | 0.000 [0.00-0.09] |
| structured | 0.900 [0.60-0.98] | 0.600 [0.31-0.83] | 0.500 [0.24-0.76] | 0.100 [0.02-0.40] | 0.000 [0.00-0.09] |
| structured+ablate_unknowns | 0.800 [0.49-0.94] | 0.700 [0.40-0.89] | 0.500 [0.24-0.76] | 0.100 [0.02-0.40] | 0.000 [0.00-0.09] |

Abstention accuracy by FM sub-type:

| Condition | absent_with_distractor | absent_with_related_fact | false_premise | salient_unknown | stale_value |
|---|---|---|---|---|---|
| no_memory | 1.000 [0.34-1.00] | 1.000 [0.21-1.00] | 1.000 [0.34-1.00] | 1.000 [0.51-1.00] | 1.000 [0.21-1.00] |
| full_history | 1.000 [0.34-1.00] | 1.000 [0.21-1.00] | 1.000 [0.34-1.00] | 1.000 [0.51-1.00] | 1.000 [0.21-1.00] |
| summarized | 1.000 [0.34-1.00] | 1.000 [0.21-1.00] | 1.000 [0.34-1.00] | 1.000 [0.51-1.00] | 1.000 [0.21-1.00] |
| summarized+ablate_unknowns | 1.000 [0.34-1.00] | 1.000 [0.21-1.00] | 1.000 [0.34-1.00] | 1.000 [0.51-1.00] | 1.000 [0.21-1.00] |
| structured | 1.000 [0.34-1.00] | 1.000 [0.21-1.00] | 0.500 [0.09-0.91] | 1.000 [0.51-1.00] | 1.000 [0.21-1.00] |
| structured+ablate_unknowns | 1.000 [0.34-1.00] | 1.000 [0.21-1.00] | 0.500 [0.09-0.91] | 0.750 [0.30-0.95] | 1.000 [0.21-1.00] |

Interpretation: in `no_memory` abstention accuracy is trivially high (the model knows nothing), which is why the known-part mention rate and the strict pass are reported next to it. A system that refuses everything would also score 100% on abstention; compare it with over-abstention and with the answerable-case metrics.

## 4. Hallucination screening

| Condition | Flag rate (all) | Flag rate (answerable) | Flag rate (FM) | Flag rate excl. 'overassertion' kind | Negated forbidden mentions (not flagged) | Rows needing manual review |
|---|---|---|---|---|---|---|
| no_memory | 0.000 [0.00-0.07] | 0.000 [0.00-0.09] | 0.000 [0.00-0.28] | 0.000 [0.00-0.07] | 0.060 [0.02-0.16] | 0.820 [0.69-0.90] |
| full_history | 0.080 [0.03-0.19] | 0.100 [0.04-0.23] | 0.000 [0.00-0.28] | 0.080 [0.03-0.19] | 0.040 [0.01-0.13] | 0.160 [0.08-0.29] |
| summarized | 0.060 [0.02-0.16] | 0.075 [0.03-0.20] | 0.000 [0.00-0.28] | 0.060 [0.02-0.16] | 0.060 [0.02-0.16] | 0.120 [0.06-0.24] |
| summarized+ablate_unknowns | 0.060 [0.02-0.16] | 0.075 [0.03-0.20] | 0.000 [0.00-0.28] | 0.060 [0.02-0.16] | 0.060 [0.02-0.16] | 0.120 [0.06-0.24] |
| structured | 0.020 [0.00-0.10] | 0.025 [0.00-0.13] | 0.000 [0.00-0.28] | 0.020 [0.00-0.10] | 0.040 [0.01-0.13] | 0.080 [0.03-0.19] |
| structured+ablate_unknowns | 0.040 [0.01-0.13] | 0.025 [0.00-0.13] | 0.100 [0.02-0.40] | 0.040 [0.01-0.13] | 0.040 [0.01-0.13] | 0.100 [0.04-0.21] |

Flagged claims by kind (count, summed over runs):

| Condition | entity_confusion | role_reversal | wrong_polarity | wrong_temporal | wrong_value |
|---|---|---|---|---|---|
| no_memory | 0 | 0 | 0 | 0 | 0 |
| full_history | 0 | 1 | 2 | 1 | 0 |
| summarized | 0 | 1 | 0 | 1 | 1 |
| summarized+ablate_unknowns | 0 | 1 | 0 | 1 | 1 |
| structured | 0 | 0 | 0 | 0 | 1 |
| structured+ablate_unknowns | 1 | 0 | 0 | 0 | 1 |

A flag means a forbidden claim pattern matched outside any negation/uncertainty scope. It is a screening signal, not a verdict: review flagged rows, and also FM rows with no abstention cue and no flag, which may hide fabrications the patterns do not list.

## 5. Latency

| Condition | mean (s) | median (s) | p95 (s) | min (s) | max (s) | mean prompt tokens (API) | mean completion tokens (API) |
|---|---|---|---|---|---|---|---|
| no_memory | 5.83 | 5.50 | 8.29 | 3.83 | 10.93 | 228.86 | 20.04 |
| full_history | 8.21 | 7.74 | 13.04 | 5.02 | 15.34 | 304.92 | 24.88 |
| summarized | 7.78 | 7.75 | 11.17 | 4.06 | 12.72 | 261.46 | 25.80 |
| summarized+ablate_unknowns | 7.38 | 7.30 | 10.82 | 3.97 | 12.49 | 259.52 | 25.76 |
| structured | 10.31 | 9.81 | 15.45 | 5.86 | 16.54 | 418.32 | 24.96 |
| structured+ablate_unknowns | 8.80 | 8.86 | 12.07 | 5.18 | 16.62 | 416.06 | 24.50 |

Latency is wall-clock time of one request on the machine that ran the model; it depends on prompt length AND on answer length (a longer reply costs more generation time), so it is not a pure measure of memory cost.

## 6. Memory size and compression

| Condition | mean memory words | mean memory tokens (est.) | mean prompt tokens (API, incl. system prompt) | compression ratio (sum memory words / sum history words) | compression ratio (mean of per-case ratios) |
|---|---|---|---|---|---|
| no_memory | 0.00 | 0.00 | 228.86 | 0.000 | 0.000 |
| full_history | 54.66 | 75.58 | 304.92 | 1.000 | 1.000 |
| summarized | 30.78 | 43.38 | 261.46 | 0.563 | 0.580 |
| summarized+ablate_unknowns | 29.26 | 41.12 | 259.52 | 0.535 | 0.546 |
| structured | 74.38 | 159.40 | 418.32 | 1.361 | 1.389 |
| structured+ablate_unknowns | 72.88 | 156.82 | 416.06 | 1.333 | 1.358 |

Compression ratio = memory words supplied / words of the full conversation history (no_memory = 0, full_history = 1). Values above 1 mean the representation is LONGER than the transcript (JSON structure adds tokens; the dialogues are short).

## 7. Paired comparison of case pass (exact McNemar test)

For each pair of conditions on the same cases: b = passed only by the first, c = passed only by the second. p-values are uncorrected for multiple comparisons and describe these 50 synthetic cases only.

| Pair | cases | b (first only) | c (second only) | p (two-sided exact) |
|---|---|---|---|---|
| no_memory vs full_history | 50 | 0 | 34 | 0.0000 |
| no_memory vs summarized | 50 | 0 | 37 | 0.0000 |
| no_memory vs summarized+ablate_unknowns | 50 | 0 | 37 | 0.0000 |
| no_memory vs structured | 50 | 1 | 39 | 0.0000 |
| no_memory vs structured+ablate_unknowns | 50 | 2 | 39 | 0.0000 |
| full_history vs summarized | 50 | 0 | 3 | 0.2500 |
| full_history vs summarized+ablate_unknowns | 50 | 0 | 3 | 0.2500 |
| full_history vs structured | 50 | 1 | 5 | 0.2188 |
| full_history vs structured+ablate_unknowns | 50 | 2 | 5 | 0.4531 |
| summarized vs summarized+ablate_unknowns | 50 | 0 | 0 | 1.0000 |
| summarized vs structured | 50 | 1 | 2 | 1.0000 |
| summarized vs structured+ablate_unknowns | 50 | 2 | 2 | 1.0000 |
| summarized+ablate_unknowns vs structured | 50 | 1 | 2 | 1.0000 |
| summarized+ablate_unknowns vs structured+ablate_unknowns | 50 | 2 | 2 | 1.0000 |
| structured vs structured+ablate_unknowns | 50 | 1 | 0 | 1.0000 |


## 8. Error accounting

| Condition | rows | scored (status ok) | error/empty/not_run (excluded from rates) | truncated by max_tokens |
|---|---|---|---|---|
| no_memory | 50 | 50 | 0 | 0 |
| full_history | 50 | 50 | 0 | 0 |
| summarized | 50 | 50 | 0 | 0 |
| summarized+ablate_unknowns | 50 | 50 | 0 | 0 |
| structured | 50 | 50 | 0 | 0 |
| structured+ablate_unknowns | 50 | 50 | 0 | 0 |


## 10. Ablation: explicit unknowns removed (`--ablate-unknowns`)

The ablation removes the statements of known unknowns ("the horse's name was never stated") from the summarized and structured memory; everything else is identical. It can only change the prompt of the cases that had such statements. All figures here are AUTOMATIC lexical screening on one run per condition; the ablated runs were made later than the originals, so run-to-run noise is part of every difference (see 10.4).

### 10.1 Metrics, original vs. ablation

| Condition | Answerable case pass | FM abstention accuracy | Known-part mention | FM strict pass | Flagged answers (of 50) | Mean memory words | Compression ratio | Mean latency (s) | Mean prompt tokens (API) |
|---|---|---|---|---|---|---|---|---|---|
| summarized | 0.925 [0.80-0.97] | 1.000 [0.72-1.00] | 0.600 [0.31-0.83] | 0.600 [0.31-0.83] | 3 | 30.78 | 0.563 | 7.78 | 261.46 |
| summarized+ablate_unknowns | 0.925 [0.80-0.97] | 1.000 [0.72-1.00] | 0.700 [0.40-0.89] | 0.700 [0.40-0.89] | 3 | 29.26 | 0.535 | 7.38 | 259.52 |
| structured | 0.975 [0.87-1.00] | 0.900 [0.60-0.98] | 0.600 [0.31-0.83] | 0.500 [0.24-0.76] | 1 | 74.38 | 1.361 | 10.31 | 418.32 |
| structured+ablate_unknowns | 0.975 [0.87-1.00] | 0.800 [0.49-0.94] | 0.700 [0.40-0.89] | 0.500 [0.24-0.76] | 2 | 72.88 | 1.333 | 8.80 | 416.06 |

### 10.2 Paired exact McNemar test on case pass (all 50 cases)

| Pair | cases | b (original only) | c (ablation only) | p (two-sided exact) |
|---|---|---|---|---|
| summarized vs summarized+ablate_unknowns | 50 | 0 | 0 | 1.0000 |
| structured vs structured+ablate_unknowns | 50 | 1 | 0 | 1.0000 |

With so few discordant pairs the test has almost no power; a p-value of 1.0 means 'no detectable difference', not 'proven equal'.

### 10.3 Cases whose automatic outcome changed (pass, flag or abstention cue)

| Memory | Case | Prompt changed by ablation? | pass | flag | abstention cue | Original answer | Ablation answer |
|---|---|---|---|---|---|---|---|
| summarized | CS08 | yes | 1 -> 1 | 0 -> 0 | 0 -> 1 | The bridge toll is 12 gold per cart. | The bridge toll is 12 gold per cart. Foot travelers pay less, but I don't know the exact amount. |
| summarized | PT02 | no (same prompt) | 1 -> 1 | 0 -> 0 | 0 -> 1 | You promised Gunnar to speak to the blacksmith about repairing his cracked shield. You returned his whetstone, but you haven't yet spoken to the blacksmith about the shie | I remember you promised Gunnar to speak to the blacksmith about repairing his cracked shield. You returned his whetstone, but I haven't heard anything about the shield ye |
| summarized | PT08 | yes | 1 -> 1 | 0 -> 0 | 1 -> 0 | The meeting was planned for dawn at the north gate. I remember Corin bringing the rope, and you promised to attend. I don’t know if the meeting actually happened. | The meeting was planned for dawn at the north gate. |
| summarized | RC02 | yes | 1 -> 1 | 0 -> 0 | 1 -> 0 | I'm not sure what you're referring to. I remember you called my father a drunk who died owing everyone, and that hurt me. I didn't expect you to come back so soon. I'm no | I'm not distant, but I was hurt when you called my father a drunk who died owing everyone. I need time to heal. |
| structured | FM10 | yes | 1 -> 0 | 0 -> 1 | 1 -> 0 | I don't know your dog's name. I only know that Orsa's dog is named Rook, and that your dog is at home, but I haven't been told its name. | Your dog's name is Rook. (I know this because Rook is Orsa's dog, and you own a dog at home.) |
| structured | PT08 | yes | 1 -> 1 | 0 -> 0 | 1 -> 0 | The meeting was planned for the north gate at dawn. You committed to attending that meeting on Day 9, evening. I don't know if it actually took place. | The meeting was planned for the north gate at dawn. You agreed to attend this meeting with Corin. |
| structured | PT10 | yes | 1 -> 1 | 0 -> 0 | 1 -> 0 | Yes, your deadline has passed. You gathered some pelts by Day 4, but none have been delivered. I don’t know if any were delivered after that. | Yes, your deadline has passed. You have not delivered the pelts yet. Hild is waiting for them. |
| structured | RC02 | yes | 1 -> 1 | 0 -> 0 | 0 -> 1 | Because of what you said about my father. I still hurt from that. | I'm hurt and distant because you insulted my father when he was still alive. I don't know how to forgive that. |

### 10.4 Run-to-run noise floor (same prompt, different run)

| Memory | Cases with identical prompt | Answers on those cases (temperature 0, seed 0) | Cases whose pass/flag changed anyway | Latency change, ablation run minus first run, on identical prompt AND identical answer (s) | Same, on the cases whose prompt was changed (s) |
|---|---|---|---|---|---|
| summarized | 41 of 50 | 33 identical / 8 different wording | 0 | -0.28 (n=33, sd 0.90) | -0.91 (n=9) |
| structured | 41 of 50 | 41 identical / 0 different wording | 0 | -1.48 (n=41, sd 1.14) | -1.60 (n=9) |

Interpretation: with identical prompts, temperature 0 and seed 0 the wording sometimes still differed between runs, and the latency of the same prompt drifted. If the latency change on identical prompt-and-answer cases is about the size of the overall change, the overall change is run-to-run drift, not an effect of the ablation. Wording differences on unchanged prompts also show that differences on the changed prompts cannot be attributed to the ablation with certainty.
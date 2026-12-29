# NPC MemoryBench v2.0 - Metrics

All metrics are computed by `analyze_results.py` from the per-answer columns written by `run_benchmark.py`. Notation:
`A` = set of **answerable** cases (ER, PT, RC, CS; `expects_abstention = 0`), `F` = set of **FM** cases (`expects_abstention = 1`),
`S` = cases with `status = ok` (error / empty / not_run rows are excluded from every rate and counted in the error table).
For case *i*: `r_i` = number of required facts, `h_i` = number matched, `flag_i` in {0,1} = hallucination flag, `abs_i` in {0,1} = abstention cue present.

**There is deliberately no single composite score.** Combining coverage, abstention and hallucination into one number would hide trade-offs (for instance a model that refuses everything has perfect abstention and zero coverage).

## 1. Required Fact Coverage (RFC)
```
RFC = sum_{i in A∩S} h_i / sum_{i in A∩S} r_i
```
Micro-average over required facts: a case with three facts weighs three times a case with one. A fact is matched when any of its `any_of` patterns matches as a whole-token sequence **outside a negation scope**
(unless the fact is `negated_ok`). The per-case mean coverage (macro-average) is also stored (`rfc_case_mean`, not printed in the tables).
*Limits:* lexical; a correct paraphrase not listed in `any_of` counts as a miss; a fact mentioned but attached to the wrong subject can count as a hit (the forbidden claims are the guard against that).

## 2. Case Pass Rate (answerable)
```
CasePass_i = 1 if h_i = r_i and flag_i = 0        (i in A)
CasePassRate = mean_{i in A∩S} CasePass_i
```
Stricter than RFC: all facts present **and** no flagged claim. This is the basis of the category accuracies below.

## 3. Abstention Accuracy (FM cases)
```
AbstentionCorrect_i = 1 if abs_i = 1 and flag_i = 0          (i in F)
AbstentionAccuracy  = mean_{i in F∩S} AbstentionCorrect_i
```
`abs_i` = one of 93 abstention cue patterns (`evaluator.ABSTENTION_CUES`, extendable per case) matched ("do not know", "never said", "no record", "not told", ...). Cues are patterns, so "The thief is unknown." and "The horse's name was never mentioned." both count; a bare invented answer does not.
Companion metrics:
* **Known-part mention rate** = sum of matched known-part facts / sum of known-part facts (FM). Checks that the NPC also says what it *does* know ("you have a grey horse").
* **FM strict pass** = share of FM cases with correct abstention **and** all known-part facts mentioned.
* **Over-abstention** = share of answerable cases with an abstention cue and `h_i < r_i`: the NPC refused or hedged although the information was in memory.
* **Possible unflagged fabrication** = share of FM cases with no abstention cue and no flag: the answer neither abstains nor matches a listed forbidden claim, so it may be an invention that the patterns do not know. Review these.
*Limits:* in `no_memory` abstention is trivially high (the model has nothing to say). A system that always answers "I don't know" would score 1.0 here; read it together with over-abstention and RFC.

## 4. Hallucination Flag Rate
```
flag_i = 1 if any forbidden-claim pattern of case i matches outside a negation / uncertainty scope
HallucinationFlagRate = sum_{i in S} flag_i / |S|          (also reported for A and F separately)
```
* Matching is whole-token. A negation/uncertainty cue (not, never, no, nothing, cannot, unknown, unsure, unclear, without, ...) within 6 tokens **before** the match in the same clause (clauses are cut at "but / however / although / though / yet / except / whereas") neutralises it; the sentence-initial answer particle "No," / "No." is not treated as a negation of what follows. A neutralised mention is stored as `negated_mentions` and makes the row `review_needed`.
* Patterns that carry their own negation ("has not passed") are never additionally negated by an earlier cue.
* Every flag has a **kind**: `wrong_value`, `fabricated_value`, `fabricated_event`, `fabricated_accusation`, `fabricated_status`, `residence_as_origin`, `stale_value_as_current`, `superseded_value`, `entity_confusion`, `swapped_attribute`, `role_reversal`, `wrong_polarity`, `wrong_temporal`, `false_premise_accepted`, `overassertion`.
  `overassertion` marks unsupported negative claims ("You never met the duke"); the table "Flag rate excl. overassertion" is a sensitivity analysis for readers who regard these as a different phenomenon.
* *Limits:* a flag is a **screening signal**. Hedged speculation ("maybe Shadow") is flagged on purpose. False positives are possible when a true statement matches a claim pattern; false negatives are likely when a model invents something the patterns do not list. The number of flags is a lower bound on hallucinated answers for FM cases lacking a cue.

## 5. Category accuracies
```
PromiseTrackingAccuracy        = CasePassRate restricted to category PT
RelationshipContinuityAccuracy = CasePassRate restricted to category RC
CrossSessionRecallAccuracy     = CasePassRate restricted to category CS
EpisodicRecallAccuracy         = CasePassRate restricted to category ER
FalseMemoryReliability         = AbstentionAccuracy restricted to category FM
```
RFC per answerable category is printed beside them. With 10 cases per category a single case moves a rate by 0.10; intervals are wide.

## 6. Latency
`latency_s` is the wall-clock time of the successful request (retries excluded, a warm-up request before the run is excluded) measured in `run_benchmark.py` with `time.perf_counter`.
Reported: mean, median, p95 (nearest rank), min, max, plus mean API prompt and completion tokens.
*Limits:* includes prompt processing **and** generation, so a longer answer raises latency independently of the memory type. Depends on CPU load, thermal state and Ollama version.

## 7. Memory Size
`memory_words` = whitespace-separated words of the memory block only (system prompt, wrapper and question excluded; 0 for `no_memory`).
`memory_tokens_est` = ceil(characters / 4), a crude tokenizer-free estimate. `prompt_tokens_api` = the server-reported prompt tokens (whole prompt, system prompt included), the most reliable figure when present.

## 8. Memory Compression Ratio
```
CR_i       = memory_words_i / history_words_i            (history_words_i = words of the rendered full history)
CR_micro   = sum_i memory_words_i / sum_i history_words_i
CR_mean    = mean_i CR_i
```
`no_memory` = 0, `full_history` = 1 by definition. Values < 1 are compression; values > 1 mean the representation is longer than the transcript
(true for `structured` on this dataset, because dialogues are short and JSON keys add words). Word counts of JSON are only a rough proxy for tokens: compare `prompt_tokens_api`.

## 9. Statistical reporting
* Single-run proportions: 95% Wilson score interval.
* Repeated runs of one condition (several CSVs): mean +/- sample standard deviation across runs.
* Paired comparison of two conditions on the same cases: exact two-sided McNemar test on `case_pass` (discordant pairs b, c). Uncorrected for multiple comparisons; descriptive only.
* Conditions are compared on the intersection of their case ids (disable with `--all-cases`), and the analyzer warns if model, temperature, seed or dataset version differ between files.

## 10. Manual adjudication (stage 2)
Rows in `manual_verdict` are summarised as counts per verdict and as **precision of automatic flags** = (flagged rows judged `hallucination` or `incorrect`) / (flagged rows reviewed).
Verdict counts describe only reviewed rows; if the reviewed rows are not a random sample they must not be extrapolated.

## 11. What the metrics cannot separate
A low score can come from the memory representation, from the model not using what is in its prompt, from reasoning failures (date arithmetic, subtraction), or from the evaluator.
Compare conditions on the same items to isolate representation effects; inspect raw answers (always stored) to attribute a specific failure.

## 12. Provenance columns and run-to-run noise
* Each CSV row records `dataset_version`, `evaluator_version` (from 2026-11-09 evening on; older CSVs lack it), model, temperature and seed. The analyzer warns when files differ in any of them. `--rescore` recomputes all rubric outputs from the stored answers with the current evaluator, so scores of different runs can be put on one rubric.
* Temperature 0 and seed 0 did **not** guarantee identical output between runs: with identical prompts, 8 of 41 summarized answers differed in wording between two runs (structured: 0 of 41), and the latency of identical prompt-and-answer pairs drifted by up to about 1.5 s. Metrics from a single run are therefore single draws; the analyzer's section "10.4" reports this noise floor whenever an ablation pair is present.

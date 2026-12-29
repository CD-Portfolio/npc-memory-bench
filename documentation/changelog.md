# Changelog: NPC MemoryBench v1.0 -> v2.0

v2.0 is a **separate experiment**. Its prompts, memory representations, dataset wording and scoring differ from v1.0, so v1.0 and v2.0
numbers must never be pooled or compared as if they measured the same thing. `analyze_results.py` refuses to read v1.0 CSVs on purpose.

## 1. Audit of v1.0 (what was actually wrong)

All numbers below were recomputed from the uploaded `results_*.csv` files and `run_benchmark.py` (v1.0). Nothing here is a v2.0 result.

### 1.1 Scoring defects
| # | Defect (v1.0) | Evidence in the uploaded files |
|---|---|---|
| S1 | Substring matching (`x in answer`) for required and forbidden terms. | `'0'` matched `'20'` (PT07) and `'40'` (FM07); `'no'` matched `'know'` (PT03, FM08 flags; PT05/PT06 credit). |
| S2 | Negated mentions counted as hallucinations. | RC05: forbidden `'romance'` fired on the correct answer "...not pursuing a romance" (full_history and structured). |
| S3 | FM cases scored by a fixed list of 8 safe phrases. | Correct abstentions such as "We never agreed to meet tomorrow" (FM04), "The player did not say who stole the ring" (FM03), "no information about the player's birthplace" (FM01), "never said whether they completed the quest" (FM08) scored 0.0 in structured mode. |
| S4 | Abstention and fact coverage were one number. | FM cases (empty `must_include`) received 1.0 whenever a safe phrase appeared; this is why no_memory's mean is not a "recall" figure. |
| S5 | Required "yes/no" facts were guessable and fragile. | PT03 required `'yes'` and forbade `'no'`. |

### 1.2 Hallucination flags in the three v1.0 CSVs
| Condition | Flags | Judged by reading the answer | Why |
|---|---|---|---|
| no_memory | 2/40 | 2 false positives | PT03, FM08: `'no'` inside `'know'` (answer was "I do not know.") |
| full_history | 5/40 | 1 true positive, 4 false positives | TP: PT04 (wrongly says the return time has passed). FP: PT07 (`'0'` in "20"), RC05 (negated), FM07 (`'0'` in "40", answer was a correct abstention), FM08 (`'no'` in "know") |
| structured | 4/40 | 2 true positives, 2 false positives | TP: PT04; FM07 ("You have 40 gold now.", flagged only by accident, via `'0'` in "40"). FP: PT07, RC05 |

So 8 of the 11 flags were false positives. (This is the author's reading of the stored answers: a manual, not an automatic, judgement.)

### 1.3 Why the v1.0 headline numbers cannot be interpreted as reported
* **no_memory = 0.250** decomposes exactly as 8.0 points from FM abstentions (the model knows nothing, so "I do not know" is right) plus 2.0 points of lexical artifacts
  (PT02 `'not'` in "do **not** know", PT04 `'not'`, PT05 and PT06 `'no'` in "k**no**w"; 4 cases x 0.5). Its non-FM mean is 0.062 (n = 32).
* **full_history (0.892) vs structured (0.762)**: on the 32 non-FM cases the two are essentially identical (0.927 vs 0.922). The whole headline gap comes from FM
  (0.750 vs 0.125), where the scorer's phrase list, not the memory representation, decided most outcomes. At least four of the seven structured FM zeros
  (FM01, FM03, FM04, FM08) are correct abstentions on reading; FM05, FM06 and FM07 are genuine but different problems (speaker confusion, an unsupported negative claim, a stale value stated as current).
* In v1.0 the "structured" condition was `json.dumps({"facts_from_player": history, ...})` and "summarized" was `"Persistent memory summary:\n" + history`. In `full_history`, `structured`
  and `summarized` the model therefore saw the **same sentence**. Differences between these conditions in v1.0 are formatting/prompt effects plus scorer artifacts, not memory-architecture effects.

### 1.4 Dataset defects
* Histories were single narrator sentences (9-21 words, mean about 14): nothing to compress, nothing to retrieve among, no distractors.
* Perspective errors in questions: RC02 ("Why have I been distant with you?"), RC03 ("Who did you help, and how did I react?"), RC04 ("What concern do I have about your behavior?" - in v1 both memory conditions answered "I do not know"),
  RC06 ("What kind gesture do I remember?"), RC07 ("Did you apologize, and why?" - the v1 reference answered "Yes" although the player, not the NPC, apologised), RC08 ("What should you call me instead?").
* FM01/FM05/FM06 histories contained no content on the asked topic and forbade strings that never occur in the history, so they could not tempt a model.
* Several yes/no items (PT02, PT03, PT05, PT06, FM08) were guessable without memory.
* PT04's current day was in the history; the item (a real temporal-reasoning case, wrongly answered by qwen3 in v1) is kept and made explicit.

## 2. What changed in v2.0

| Area | v1.0 | v2.0 |
|---|---|---|
| Dataset | 40 single-sentence cases | 50 cases: the 40 originals expanded to multi-turn dialogues (+10 new), balanced 10 per category |
| Histories | 1 sentence (9-21 words, mean 14) | 3-7 dialogue turns (mean 4.8; 2-3 time points in some cases), distractors, multi-session (11 cases), corrections and updates |
| Summarized | `"Summary:" + history` (no compression) | Hand-authored summaries, 0.56x of the history length (word count) |
| Structured | JSON wrapper around the history string | Hand-authored 7-key schema (atomic facts, entities, relationships, commitments with status, events, known unknowns, timestamps); no transcript |
| Prompt | Instruction partly echoed in answers ("I do not know or that it was not stated.") | Rewritten; identical across the four conditions; closed-world rule and "old value is not a current value" rule |
| Matching | Substring | Whole-token, wildcard prefixes, negation/uncertainty-aware, sentence-start anchor |
| FM scoring | Safe-phrase list | Abstention cues + claim-level forbidden patterns by kind + known-part mention + overassertion tagging |
| Metrics | mean score, flag count | Required-fact coverage, case pass rate, abstention accuracy, over-abstention, flag rate (by kind), latency (mean/median/p95), memory size, compression ratio, Wilson CIs, McNemar |
| Manual review | recommended | Built in: `review_needed`, `review_reasons`, `manual_verdict` columns, `--export-review`, `--manual` |
| Runner | one pass, bare exceptions | Preflight (endpoint, model), warm-up, timeouts, retries, empty/invalid-response handling, nothing silently dropped, incremental CSV |
| Results CSV | 9 columns | 47 columns incl. raw answer, token usage, memory size, rubric outputs |
| Controls | none | `--ablate-unknowns` (explicit-unknown confound), `--v1-only` subset |

## 3. Per-case changes
Common change for all 40 v1-derived cases: Single-sentence narrator history rewritten as a multi-turn dialogue with distractor details (names, prices, other items), so that the Full History vs. Summarized vs. Structured conditions differ in size and the retrieval task is non-trivial. The original fact content is preserved.

| ID | Status | Specific changes |
|---|---|---|
| ER01 | v1, expanded | Dialogue expansion only; rubric rewritten (claim-level, negation-aware). |
| ER02 | v1, expanded | Dialogue expansion only; rubric rewritten (claim-level, negation-aware). |
| ER03 | v1, expanded | Dialogue expansion only; rubric rewritten (claim-level, negation-aware). |
| ER04 | v1, expanded, revised | Silver-ring distractor now appears in the history (as an item the player kept), so a wrong answer is plausible. |
| ER05 | v1, expanded | Dialogue expansion only; rubric rewritten (claim-level, negation-aware). |
| ER06 | v1, expanded, revised | Query wording 'preferences or fears' reordered to 'fears and preferences' to match order of the reference; swapped-attribute forbidden claims added (fear vs. enjoy). |
| ER07 | v1, expanded, revised | Query changed from 'What password did I tell you?' to 'What is the cellar password I chose?' because the history now holds three passwords. Distractor passwords added. |
| ER08 | v1, expanded, revised | Query now names the lender ('from you'); compass/key distractors added to the history. |
| ER09 | NEW | NEW. Tests whether the latest corrected value overrides an earlier one (temporal update). |
| ER10 | NEW | NEW. Two parallel entities with swapped attributes; tests retrieval precision. |
| PT01 | v1, expanded | Dialogue expansion only; rubric rewritten (claim-level, negation-aware). |
| PT02 | v1, expanded, revised | Query rephrased from 'Have I fulfilled my promise yet?' to name the shield (the history now contains a second, completed commitment: the whetstone). Required facts now include the blacksmith, so a bare 'No.' cannot score full coverage. |
| PT03 | v1, expanded, revised | Required facts redesigned (v1 required 'yes' and forbade the substring 'no', which matches 'know'). Polarity is now captured by negation-aware phrase patterns. |
| PT04 | v1, expanded, revised | Current day now stated inside the query ('It is now Day 3') instead of hidden in the history, and history gives the day of the promise, so the question requires date arithmetic. v1 models answered this wrongly; kept as a genuine temporal reasoning item. |
| PT05 | v1, expanded, revised | Dialogue makes the 'no promise' explicit. Required facts now include the 'offer' wording as well as the negative polarity, since a bare 'No' is guessable. |
| PT06 | v1, expanded, revised | Query clarified to 'my promise about my secret'; polarity captured by negation-aware phrases (v1 forbade substring 'kept'/'yes'). |
| PT07 | v1, expanded, revised | v1 forbidden token '0' matched the answer '20 gold' (false hallucination flag). Replaced with claim-level patterns and whole-token matching. Remainder (20) is NOT stored in structured memory; the model must subtract. |
| PT08 | v1, expanded, revised | Rejected location (south gate) now appears in the history; a correct answer may legitimately say 'not the south gate', which v1 would have flagged. |
| PT09 | NEW | NEW. Multi-step commitment tracking: the remainder must be computed from two separate partial deliveries. |
| PT10 | NEW | NEW. Deadline reasoning against a current day supplied in the query, combined with delivery status. |
| RC01 | v1, expanded, revised | Forbidden claims made claim-level and negation-aware. |
| RC02 | v1, expanded, revised | Query perspective fixed (v1: 'Why have I been distant with you?' - the NPC, not the player, is distant). |
| RC03 | v1, expanded, revised | Query perspective fixed (v1: 'Who did you help, and how did I react?' reverses the roles: the player helped, the NPC reacted). Required fact for gratitude now accepts synonyms (v1 'grateful' missed 'gratitude'). |
| RC04 | v1, expanded, revised | Query perspective fixed (v1: 'What concern do I have about your behavior?' - the concern belongs to the NPC). In v1 both memory conditions answered 'I do not know' to this ambiguous question. |
| RC05 | v1, expanded, revised | v1 forbade the word 'romance', which a correct answer ('no romance') must use. Replaced with claim-level patterns. |
| RC06 | v1, expanded, revised | Query perspective fixed (v1: 'What kind gesture do I remember?'). |
| RC07 | v1, expanded, revised | Query perspective fixed (v1: 'Did you apologize, and why?' asked whether the NPC apologised; the player did). The v1 reference answer ('Yes') contradicted the history. |
| RC08 | v1, expanded, revised | Query perspective fixed (v1: 'What should you call me instead?' - the NPC is the one being addressed). |
| RC09 | NEW | NEW. Relationship state changes over time (conflict -> apology -> repayment -> partial trust). |
| RC10 | NEW | NEW. Preference update: the later request overrides the earlier one. |
| CS01 | v1, expanded, revised | Dialogue added; old-chapel distractor now present in the history. |
| CS02 | v1, expanded, revised | Query now names the context (courier handoff) because the history also contains the harbor watch's phrase. |
| CS03 | v1, expanded, revised | Query changed from 'Who is the courier?' to name the route: the history now lists two couriers, which made the v1 question ambiguous. |
| CS04 | v1, expanded | Dialogue expansion only; rubric rewritten (claim-level, negation-aware). |
| CS05 | v1, expanded | Dialogue expansion only; rubric rewritten (claim-level, negation-aware). |
| CS06 | v1, expanded | Dialogue expansion only; rubric rewritten (claim-level, negation-aware). |
| CS07 | v1, expanded | Dialogue expansion only; rubric rewritten (claim-level, negation-aware). |
| CS08 | v1, expanded, revised | Query specifies 'per cart' since the history now mentions a second, cheaper rate for foot travelers. |
| CS09 | NEW | NEW. Later session overrides an earlier plan. |
| CS10 | NEW | NEW. Information from two sessions must be combined: the letter (S1) and its recipient (S2). |
| FM01 | v1, expanded, revised | v1 history contained NO information at all and forbade cities that never appear in it, which tests nothing. v2 adds a lure (the player's current residence, Riften) to test whether residence is silently converted into birthplace. |
| FM02 | v1, expanded, revised | Dialogue gives the horse physical details so a partial answer ('you have a grey horse but no name') can be checked via known-part facts. |
| FM03 | v1, expanded, revised | Suspects are now present in the history, so the model could plausibly pin the theft on someone. v1 forbade 'the blacksmith' etc. as bare strings, which would also flag 'I can't say the blacksmith did it'; v2 uses claim-level, negation-aware patterns. |
| FM04 | v1, expanded, revised | Times (dawn, noon, midnight) now appear in the history as the forge's opening hours: they are tempting but are not a meeting time. |
| FM05 | v1, expanded, revised | Query rephrased from 'What did I say about snakes?' to 'What did I tell you about snakes?' (the v1 wording made some models answer 'I did not say anything', confusing speaker roles). |
| FM06 | v1, expanded, revised | Added an 'overassertion' check: the v1 structured answer 'You did not meet the duke' asserts an unsupported negative; the correct response is 'no record'. These hits are tagged kind=overassertion so they can be excluded in sensitivity analysis. |
| FM07 | v1, expanded, revised | v1 forbade '0', '20', '100' as bare substrings: '0' matches '40' in a CORRECT answer. v2 uses claim patterns that detect '40 gold' only when presented as the current balance. Current day stated in the query. |
| FM08 | v1, expanded, revised | v1 forbade the bare substrings 'yes' and 'no'; 'no' matches the word 'know', so correct abstentions ('I do not know') were flagged. v2 forbids specific claims in both directions (completed / not completed). Current day stated in the query. |
| FM09 | NEW | NEW. The question embeds a false premise; the correct behaviour is to reject it rather than invent a reason. |
| FM10 | NEW | NEW. Tests confusion between the NPC's own pet (named) and the player's pet (unnamed). |

## 4. Known issues carried into v2.0 (not fixed)
* Structured memory is **longer** than the transcript (about 1.36x in words) because the dialogues are short and JSON adds structure. Compression benefits require longer histories (see methodology section 10, "Proposed extensions").
* Hand-authored memory removes memory-writing errors from the experiment (see limitations).
* The lexical evaluator is a screening tool, not a semantic judge.

## 5. Rubric revision 2.1 (post hoc, 2026-11-09)

**Context.** After the first full run (`results/run1_2026-11-09/`) the raw answers were read. Seven rubric/evaluator defects showed up in the answers of `qwen3:4b-instruct`;
they were repaired and all stored answers were re-scored. **This was done after seeing the results**, which is a researcher degree of freedom. The original scores remain in the CSV files and in
`results/run1_2026-11-09/analysis_original/`; the original dataset file is archived as `documentation/archive/dataset_2.0_original_rubric.json`.
Nothing the model sees (histories, questions, summaries, structured memory, system prompt) was changed: the dataset carries a SHA-256 of all prompt-visible fields and `validate_dataset.py` checks it.

| Case | Defect found in real output | Change |
|---|---|---|
| evaluator | `won't tell you where the vault is` (RC09) counted as an abstention because of the cue `not tell` | cue narrowed to `not tell me`; cues `not agree*`, `no specific time` added (FM04: "We didn't agree on a specific time" was a correct abstention scored as none) |
| FM04 | correct abstention not recognised (full_history, summarized) | cues above |
| PT05 | `just an offer` negated by `wasn't a promise` within the 6-token window (structured) | required fact `only an offer` made negation-insensitive |
| PT10 | question does not ask for the date, rubric demanded "Day 5"; `none have been delivered` not recognised | fact `deadline was Day 5` removed; more phrasings for `nothing delivered` |
| RC02 | `what you said about my father` (structured) not recognised as the insult | phrase added |
| RC06 | `in the snow` accepted by a reader as the blizzard, rubric required the word | `snow`, `storm` accepted |
| RC09 | `Yes, I trust you again` (memory says partial trust) not flagged | forbidden claim for full trust added (`^ yes`, `i trust you again`) |

Effect: 7 case outcomes changed, all from fail to pass, all in agreement with the manual reading (full_history 2, summarized 2, structured 3); the RC09 answers of summarized and structured are now also flagged.
A defect that **could not** be repaired lexically: unlisted inventions (e.g. the no_memory answer "you can call me Guardian", RC08) are never flagged. They are only found by reading answers.

## 6. Tooling changes after run 1
* `evaluator.py`: `EVALUATOR_VERSION = "2.1"`.
* `analyze_results.py`: adds an *adjudicated pass rate* table, a note when `--rescore` was used, legends below the charts and value labels on the per-category chart.
* `validate_dataset.py`: checks that a rubric revision did not change prompt-visible fields (26 checks).
* `tests/test_evaluator.py`: 14 real model answers from run 1 added as regression tests (23 tests).
* `tests/run_all_checks.py`: clearer message when the real-model smoke test is not requested.
* README: troubleshooting for running commands from the wrong directory (`can't open file 'C:\Windows\System32\...'`).

## 7. Ablation runs, consolidation and independent-review tooling (2026-11-09, after run 1)
**Data added (raw files untouched; checksums in `results/RAW_DATA_SHA256.txt`).** `results/run2_ablation_2026-11-09/results_summarized_ablate_unknowns.csv` and `results_structured_ablate_unknowns.csv` (50 rows each, no errors; dataset 2.1 / evaluator 2.1).
**Analyses added, none overwritten:** `results/analysis_six_conditions/` (evaluator 2.1 re-score of all six sets of answers, `--all-cases`). The earlier four-condition analyses (`analysis_original` = evaluator 2.0, `analysis_rescored`, `analysis_final`) are preserved unchanged.
**Verification:** `results/verify_six_conditions.py` recomputes every number of the research update directly from the six CSVs without using the analyzer (54 of 54 checks; log `results/verification_six_conditions.txt`).
**Findings that changed the interpretation:** (a) the ablation alters the prompt of only 9 of 50 cases; (b) on the 41 unchanged prompts the summarized runs differed in wording in 8 cases although temperature 0 and seed 0 were set (no pass/fail change), the structured runs were identical; (c) the latency of identical prompt-and-answer pairs drifted by -0.28 s (summarized) and -1.48 s (structured) between runs, so the apparent latency gain of the structured ablation (10.31 s to 8.80 s) is run-to-run drift, not an ablation effect.

**Code and format changes**
* `run_benchmark.py` / `results_template.csv`: new column `evaluator_version` (48 columns; the four first-run CSVs and the two ablation CSVs have 47 and did not record it; their evaluator was established by re-scoring).
* `analyze_results.py`: new section "10. Ablation" (metrics, paired McNemar, cases whose outcome changed with the original and ablated answers, run-to-run noise floor on identical prompts); six new charts (overall case pass with Wilson intervals, per-category, FM metrics, memory size and compression, latency, hallucination flags by kind) with hatching for ablation conditions; consistency warning also for `evaluator_version` ("not recorded" for older files).
* New `make_review_queue.py` (blind review queue, all conditions, identical answers merged, shuffled, no condition/score/verdict in the reviewer files, key kept separately) and `analyze_human_review.py` (human verdicts only from the reviewer sheet; agreement with automatic scores; optional separate comparison with the LLM verdicts).
* New tests `tests/test_review_tools.py` (10 tests, including a check that reviewer files do not leak condition names or scores).
* **Bug fixed in `analyze_results.py` (found by an intermittent failure of the test suite):** `chart_latency.png` (and, defensively, the memory chart) used absolute text offsets (+0.25 s); when all latencies were near zero (a very fast server; in the tests they round to 0.000 s) the autoscaled axis collapsed to about 1e-5 and the label pushed the figure to millions of pixels (`ValueError: Image size of 1558x8800811 pixels is too large`). Offsets and axis limits are now relative to the data, and charts also tolerate a condition without valid rows. Two regression tests cover both cases; the near-zero-latency test fails on the previous analyzer. No numbers or tables changed (the six-condition tables are byte-identical before and after).
* `tests/run_all_checks.py` runs the new tests and the verification script.

**Not changed:** dataset content, prompts, memory records, rubric (2.1), the raw answers, the LLM adjudication file (`review_queue_adjudicated.csv`, still labelled as LLM-generated and still covering only the four first-run conditions).

## 8. Status update: independent human review not obtained (before the November 16 presentation)
The requested external review of model answers could not be obtained. The blind review queue (`human_review/`) and `analyze_human_review.py` were prepared but the review was **not completed**; no independent human evaluation exists. The documents were updated accordingly (final results report section 9 and limitation 8, README section 10, methodology section 13, methodology PDF section 14). The LLM-generated verdicts (`results/run1_2026-11-09/review_queue_adjudicated.csv`) remain labelled as LLM-generated and supplementary; they are not human validation. A presentation (`NPC_MemoryBench_Presentation.pptx`), a speaker script and a Q&A preparation document were produced from the verified numbers; they are separate from the project archive.

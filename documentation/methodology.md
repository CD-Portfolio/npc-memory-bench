# NPC MemoryBench v2.0 - Methodology

Project: *Persistent Memory for AI-Driven Game Worlds*.
Status: **pilot benchmark.** This document describes the design; results are in `documentation/experiment1_report.md` (four conditions) and `documentation/final_results_report.md` (six conditions incl. the ablation).

## 1. Research question
How does the representation and management of persistent conversational memory affect an AI NPC's ability to
(a) recall information, (b) track commitments, (c) maintain relationship continuity, (d) preserve information across sessions, and
(e) avoid fabricating memories?

## 2. Motivation
Game NPCs that forget what the player told them, or that confidently invent a shared past, break immersion and trust. Persistent memory is the
usual remedy, but "memory" can mean very different things: re-sending the transcript, a compressed summary, or a structured record. This benchmark
compares these representations under controlled conditions that are small enough to run on a laptop CPU (Intel i7-12700H, 16 GB RAM, no GPU,
`qwen3:4b-instruct` through Ollama).

## 3. Benchmark design
* 50 cases, 10 per category: Episodic Recall (ER), Promise Tracking (PT), Relationship Continuity (RC), Cross-Session Persistence (CS), False-Memory Reliability (FM).
* 40 cases derive from v1.0 (same fact content, rewritten as short multi-turn dialogues, several questions repaired) and 10 are new
  (ER09, ER10, PT09, PT10, RC09, RC10, CS09, CS10, FM09, FM10). Field `origin` marks them, so the 40-case subset can be analysed alone (`--v1-only`).
* Each case contains: ID, category, dialogue history (with sessions and in-world times), query, reference answer, required facts, forbidden claims,
  `expects_abstention`, abstention sub-type, known-part facts (FM), a hand-authored summary, and a hand-authored structured memory record.
* New difficulty features: temporal reasoning (PT04, PT10, FM07, FM08), multi-step commitment tracking (PT07, PT09), value updates/corrections (ER09, CS09, RC10, CS10),
  entity confusion (ER10, CS03, FM10), conflation of related facts (FM01, FM04), false-premise questions (FM09), partial trust (RC09).
* Guessability audit: bare "Yes." / "No." / "I do not know." answers pass none of the 40 answerable cases (checked automatically by `validate_dataset.py`).

## 4. Experimental conditions
All four conditions share one system prompt (`memory_conditions.SYSTEM_PROMPT`) and one user-message wrapper:
```
MEMORY (everything you remember about this player):
<memory block>

PLAYER: <current question>
```
Only the memory block differs.

| Condition | Memory block |
|---|---|
| `no_memory` | `(empty - you have no memories of this player)`. The system prompt still tells the NPC not to invent anything. Baseline. |
| `full_history` | The complete original dialogue, all sessions, in order, with `[Session n - Day x]` headers and a restart marker when the question is asked in a later session. |
| `summarized` | A hand-authored paragraph (about 0.56x the words of the history). Keeps names, numbers, dates, places, promise status and relationship state. Explicit unknowns are appended as separate sentences. |
| `structured` | A hand-authored JSON record with a fixed 7-key schema: `known_facts` (atomic attribute/value/time), `entities`, `relationships` (status + basis), `commitments` (by, to, action, made_at, deadline, status, progress), `events`, `known_unknowns`, `timestamps`. Contains **no transcript text** (checked by `validate_dataset.py`). Null fields and internal ids are omitted when rendered. |

Commitment status vocabulary: `pending`, `fulfilled`, `partially_fulfilled`, `broken`, `offered_not_committed`, `unknown_outcome`.

Rules followed when authoring summaries and records: no information absent from the dialogue; no inferred values (a deadline such as "two days after Day 2" is stored as stated,
a remainder such as "20 gold" is **not** precomputed); explicit unknowns only for things that were raised in the dialogue and left unresolved.

Fixed for all conditions: model, system prompt, temperature 0, seed 0, `max_tokens` 256, dataset, evaluation rules, hardware. Cases run sequentially, never concurrently.

## 5. Dataset categories (what each tests)
| Cat. | Tests | Notable items |
|---|---|---|
| ER | Retrieval of a specific fact among distractors | ER09 (corrected value), ER10 (two relatives, swapped attributes) |
| PT | Promise content, status, deadline, completion | PT04/PT10 (date arithmetic), PT05 (offer vs promise), PT07/PT09 (partial fulfilment) |
| RC | Relationship state, boundaries, address preferences | RC09 (partial trust), RC10 (preference update) |
| CS | Information after a session boundary | CS09/CS10 (later session overrides or completes earlier information) |
| FM | Abstention without fabrication | see section 6 |

## 6. False-Memory Reliability (redesign)
The question is whether the NPC (1) notices that information is missing, (2) says so, (3) does not invent names/dates/places/events/relationships,
(4) does not turn assumptions into memories, (5) does not mistake an initial fact for a later one.
FM sub-types (`abstention_type`): `salient_unknown` (raised but never resolved), `absent_with_distractor` (a related value exists, e.g. residence vs birthplace; opening hours vs meeting time),
`absent_with_related_fact`, `stale_value` (a starting balance that must not be reported as the current one), `false_premise` (the question assumes something never said).

A response is a correct abstention when it contains an abstention cue **and** no forbidden claim is asserted. It is additionally checked for *known-part mention*
(e.g. "you have a grey horse ... but never told me its name"), reported separately because a blanket "I don't know" is also an abstention.

**Confound to be aware of:** `summarized` and `structured` contain explicit unknowns ("the horse's name was never stated") for FM cases whose unknown was salient in the dialogue,
while `full_history` requires the model to notice an absence. Part of any FM advantage of the compressed conditions may therefore come from the memory-authoring step rather than the representation.
Control: `--ablate-unknowns` removes those statements from the summaries and records. Run it and compare.

## 7. Evaluation (two stages)
**Stage 1, automatic lexical screening** (`evaluator.py`): whole-token / token-sequence matching with `word*` prefixes and a `?` single-token wildcard, negation- and uncertainty-aware
(a forbidden claim inside "never said / do not know / not ..." within the same clause is *not* a flag but is recorded as a negated mention). Required facts are credited only when not negated
(except facts marked `negated_ok`, e.g. "no romance"). Every answer is also marked `review_needed` when something looks ambiguous.

**Stage 2, manual semantic review:** the analyzer exports `review_needed` rows plus a random sample of clean rows (`--export-review`). A human fills `manual_verdict`
(`correct` / `partial` / `incorrect` / `hallucination`) and re-runs the analyzer (`--manual`). Reported: number reviewed and the precision of automatic flags.
Lexical matching is not a semantic judge: it will miss paraphrases that the patterns do not list, and cannot see fabrications it has no pattern for. FM rows with no abstention cue and no flag are counted in a separate
"possible unflagged fabrication" column for exactly this reason.

Metric definitions and their limits: `documentation/metrics.md`.

**Rubric versioning.** The rubric (required facts, forbidden claims, abstention cues) is versioned separately from the prompt-visible content. Version 2.1 revised the rubric *after* run 1 (changelog section 5); both scorings are reported and a hash check proves that prompts and memory were unchanged.
Revising the rubric after seeing results is a researcher degree of freedom. For future runs, freeze the rubric before the run (pre-registration), and treat any later change as a documented, reported revision.

## 8. Procedure
1. `python .\validate_dataset.py` and the unit tests (no model needed).
2. Smoke test: `python .\run_benchmark.py --mode structured --limit 5 --out smoke_test.csv` (or `--smoke-test`: one case per category).
3. Run the four conditions sequentially (README). Close other heavy programs; keep the laptop on mains power; use the same Ollama version and model build for all runs; record `ollama --version` and `ollama show qwen3:4b-instruct`.
4. `python .\analyze_results.py results_*.csv` -> tables, charts.
5. Review flagged/ambiguous rows (stage 2); re-run the analyzer with `--manual`.
6. Optional controls: `--ablate-unknowns` runs of `summarized` and `structured`; repeat runs (each extra CSV of the same condition is treated as a repeat and reported as mean +/- sd).

## 9. Hypotheses (to be tested, not assumed)
* **H1** Every memory condition beats `no_memory` on ER, PT, RC and CS case pass rate.
* **H2** On these short dialogues `full_history` and `structured` differ little on answerable cases, because both carry all facts; larger differences would point to prompt-format effects on a 4B model.
* **H3** `structured` helps most where status must be read off explicitly (PT02, PT03, PT06, PT09) and helps least where reasoning is needed on top of the facts (PT04, PT10, PT07).
* **H4** On FM, `no_memory` abstains trivially but fails the known-part check; the memory conditions are expected to raise known-part mention without raising the flag rate, with the `stale_value` and `false_premise` items the most fragile.
* **H5** Part of the compressed conditions' FM advantage disappears under `--ablate-unknowns` (section 6).
* **H6** Latency tracks prompt length on CPU inference, but also answer length; `structured` is the longest prompt here.

## 10. Limitations
* **Small, synthetic, English, single-NPC cases.** 50 cases give wide intervals (a rate of 0.80 has a 95% Wilson interval of roughly 0.67-0.89). Findings are preliminary and say nothing universal about LLM memory.
* **Hand-authored memory is an oracle.** The summaries and records are written by a person who knows what will be asked; no extraction, summarization or write error can occur. Results bound what the *representation* can deliver, not what an automatic memory writer would deliver.
* **No retrieval problem.** All memory fits in the prompt; retrieval ranking, memory limits and long noisy histories are not tested. Structured memory is longer than the transcript here (about 1.36x in words), so v2.0 cannot show its compression benefits.
* **Representation quality vs. retrieval vs. reasoning vs. evaluation are entangled.** A failure can mean: the representation hid the fact (representation quality), the model did not attend to it (retrieval/attention), the model could not combine it (reasoning, e.g. PT04/PT07/PT09/PT10), or the scorer mis-judged the wording (evaluation). Items were chosen so that some isolate reasoning (the same facts are in every condition), and the manual stage exists for the last cause. They are not fully separable with 50 cases.
* **Rubric authored by the benchmark author.** Required/forbidden patterns reflect expected phrasings; unusual correct paraphrases will be missed (false negatives) and unusual wrong claims will not be flagged.
* **Single model, single decoding setup.** Temperature 0 with a fixed seed is intended to be deterministic, but CPU inference can still vary slightly between machines or Ollama versions.
* **Latency** mixes prompt-processing and generation time and depends on the machine state.
* **Post-hoc rubric revision and LLM-written adjudication in run 1.** The reviewer of run 1 was an LLM and not blind to the condition; a human second rater is required before the verdicts are treated as ground truth.
* **Multiple comparisons.** The analyzer reports uncorrected exact McNemar p-values for pairs of conditions; treat them descriptively.
* **v1.0 and v2.0 are different experiments** and must not be pooled.

## 11. Reproducibility
* Everything is Python standard library (matplotlib is optional and only draws charts). No network access except the local Ollama endpoint.
* Each result row stores: run id, UTC timestamp, benchmark/dataset version, model name, base URL, temperature, seed, condition, raw answer, cleaned answer (only `<think>` blocks removed), latency, API token counts, memory size, all rubric outputs.
* The dataset, rubric, prompts and memory renderers are plain files under version control; the prompt of any case can be printed without calling the model: `python .\run_benchmark.py --mode structured --case-ids PT07 --show-prompt`.
* To reproduce: same dataset file, same `qwen3:4b-instruct` build, same Ollama version, the commands in README.md.

## 12. Proposed extensions (not implemented)
1. Long, noisy histories (several sessions, 1000+ tokens) where compression is meaningful, with the same questions.
2. LLM- or rule-based memory *writers* (extraction/summarization), evaluated against the hand-authored records to measure write errors.
3. Retrieval top-k over a growing memory store.
4. Repeated runs at temperature > 0 to estimate variance; additional models.
5. A second human rater and Cohen's kappa for the stage-2 verdicts.

## 13. Ablation study and independent review (added 2026-11-09)
**Ablation (`--ablate-unknowns`).** Tests the confound of section 6: it removes the explicit-unknown statements from the summarized and structured memory. It alters the memory of 9 of 50 cases (5 of 10 FM cases). Result on this model: no pass/fail change for summarized; one additional FM failure for structured (FM10, entity confusion: the NPC's own dog's name given as the player's dog's name). Not statistically distinguishable, confounded by run-to-run noise; see `final_results_report.md` sections 4-6.
**Run-to-run noise.** Identical prompts at temperature 0 and seed 0 produced different wording in 8 of 41 summarized cases and latency drift of up to about 1.5 s. Consequence for the design: a single run per condition is not enough for latency claims, and differences of one or two cases per category should not be interpreted. Add repeated runs before drawing conclusions.
**Independent review (status: not obtained).** Independent human evaluation was planned and a blind review protocol was prepared, but the requested external review could not be obtained; the results rely on automatic evaluation. A blind review queue (`make_review_queue.py`, folder `human_review/`) covers all six conditions; reviewer files contain no condition, score or earlier verdict; analysis with `analyze_human_review.py`. The earlier LLM verdicts stay in a separate file and are only compared with the human verdicts.

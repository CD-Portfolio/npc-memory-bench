# NPC MemoryBench v2.1 (prompts and memory = v2.0; scoring rubric revised, see changelog section 5)

A small, reproducible benchmark that compares **memory representations** for AI-driven game NPCs
(no memory, full conversation history, summarized memory, structured memory) on a local model.
Version 2.0 is a **separate experiment** from v1.0: new prompts, new memory representations, repaired dataset, new scorer. Do not mix v1.0 and v2.0 results.

> Status: pilot. 50 synthetic cases. No model results are included in this package; you generate them by running the commands below.

## Contents
| File | Purpose |
|---|---|
| `dataset.json` | 50 cases (40 from v1.0, revised + 10 new): dialogue, query, reference, rubric, summary, structured memory |
| `run_benchmark.py` | Runner (stdlib only): one memory condition per run, one CSV row per case |
| `analyze_results.py` | Tables, statistics, charts, review-queue export |
| `evaluator.py` | Stage-1 lexical screening evaluator (whole-token, negation-aware) |
| `memory_conditions.py` | System prompt and the four memory renderers |
| `agent_memory.py` | The `agent_memory` condition: model-written structured memory, code-verified (section 11) |
| `validate_dataset.py` | Dataset checks (schema, unique IDs, oracle test, guessability) |
| `tests/` | Unit tests for the evaluator, mock-server integration tests, `run_all_checks.py` |
| `results_template.csv` | Empty results schema (48 columns; CSVs written before 2026-11-09 evening have 47: no `evaluator_version`) |
| `methodology_report.pdf` | Report for the research presentation |
| `results/run1_2026-11-09/` | Raw results of the first full run (4 conditions), review queue (LLM verdicts), analyses, charts |
| `results/run2_ablation_2026-11-09/` | Raw results of the two `--ablate-unknowns` runs |
| `results/analysis_six_conditions/` | Consolidated analysis of all six conditions (evaluator 2.1) with charts |
| `results/verify_six_conditions.py`, `verification_six_conditions.txt`, `RAW_DATA_SHA256.txt` | Independent recount of every reported number from the raw CSVs, and checksums of the raw files |
| `human_review/` | Blind review queue for an independent human reviewer (`for_reviewer/`) and its private key |
| `make_review_queue.py`, `analyze_human_review.py` | Build the blind queue / analyse the filled reviewer sheet |
| `documentation/` | `methodology.md`, `metrics.md`, `changelog.md` (v1.0 audit + all changes), `experiment1_report.md` (run 1, four conditions), `final_results_report.md` (all six conditions, ablation, reproducibility, conclusion), `validation_report.md` |

## Requirements
* Windows 11, PowerShell, Python 3.9+ (developed and tested with 3.12).
* [Ollama](https://ollama.com) running locally with the model pulled. No cloud, no GPU, no paid service.
* No third-party packages are required. **Optional:** `matplotlib` (only for charts): `pip install matplotlib`. Without it the analyzer still prints and saves all tables.

## 0. One-time setup
Open PowerShell **in the folder where you extracted the ZIP** (every `.\script.py` below is relative to it; running from `C:\Windows\System32` gives `can't open file`).
```powershell
cd "$HOME\Downloads\NPC_MemoryBench_v2"      # adjust to where you extracted it
ollama pull qwen3:4b-instruct
ollama list                      # the model must be listed
python --version
```
Ollama normally starts automatically on Windows. If the runner says it cannot reach the endpoint, start it with `ollama serve`.
Record your versions for the report: `ollama --version` and `ollama show qwen3:4b-instruct`.

## 1. Check the package (no model needed)
```powershell
python .\validate_dataset.py
python .\tests\test_evaluator.py
python .\tests\test_pipeline.py
python .\tests\test_agent_memory.py
```
(`python .\tests\run_all_checks.py` runs everything and rewrites `documentation\validation_report.md`.)

Look at the exact prompt of any case without calling the model:
```powershell
python .\run_benchmark.py --mode structured --case-ids PT07 --show-prompt
```

## 2. Smoke test
```powershell
python .\run_benchmark.py --mode structured --limit 5 --out smoke_test.csv
```
(`--limit 5` takes the first five cases, all ER. `python .\run_benchmark.py --smoke-test --mode structured --out smoke_test.csv` runs one case per category.)

## 3. Full experiment: four conditions, run one after another
```powershell
python .\run_benchmark.py --mode no_memory    --out results_no_memory.csv
python .\run_benchmark.py --mode full_history --out results_full_history.csv
python .\run_benchmark.py --mode summarized   --out results_summarized.csv
python .\run_benchmark.py --mode structured   --out results_structured.csv
```
Defaults: model `qwen3:4b-instruct`, API `http://localhost:11434/v1`, temperature 0, seed 0, `max_tokens` 256, timeout 180 s, 2 retries on timeouts/5xx/connection errors.
Do not run the conditions concurrently, and keep the machine otherwise idle (on mains power) so latencies are comparable.

Useful options:
| Option | Meaning |
|---|---|
| `--model NAME`, `--base-url URL` | another model / endpoint (same OpenAI-compatible API) |
| `--dataset PATH`, `--out PATH` | dataset file, output CSV (default `results\results_<mode>.csv`) |
| `--limit N`, `--smoke-test` | first N cases / one case per category |
| `--categories ER,PT`, `--case-ids PT04,FM07`, `--v1-only` | subsets |
| `--ablate-unknowns` | control run: hides the explicit "known unknowns" from summarized/structured memory |
| `--timeout S`, `--retries N`, `--max-tokens N`, `--seed N`, `--temperature T` | request settings |
| `--no-warmup`, `--skip-preflight` | skip the untimed warm-up request / the endpoint+model check |

Exit codes: `0` finished, `1` finished but some cases errored (they are recorded in the CSV, never dropped), `2` endpoint unreachable, `3` model not installed, `4` bad dataset/arguments.

Optional control experiment for the explicit-unknowns confound (methodology section 6):
```powershell
python .\run_benchmark.py --mode summarized --ablate-unknowns --out results_summarized_ablate.csv
python .\run_benchmark.py --mode structured --ablate-unknowns --out results_structured_ablate.csv
```

## 4. Analysis
```powershell
python .\analyze_results.py results_*.csv
```
PowerShell does not expand wildcards for Python, so the analyzer expands `results_*.csv` itself. It writes `analysis\analysis_report.md`, `analysis\tables.csv` and (with matplotlib) `analysis\charts\*.png`
and prints: overall comparison, per-category comparison, abstention, hallucination screening, latency, memory size/compression, paired McNemar tests and error accounting.

Several CSVs of the same condition are treated as repeated runs (mean +/- sd). Other flags: `--v1-only` (the 40 v1-derived cases, still v2 methodology), `--rescore` (re-run the current evaluator on stored answers), `--out-dir DIR`, `--no-charts`.

## 5. Manual review (stage 2 of the evaluation)
Automatic scores are a screening step. Before drawing conclusions:
```powershell
python .\analyze_results.py results_*.csv --export-review review_queue.csv --review-sample 5
```
Open `review_queue.csv` in Excel, fill `manual_verdict` (`correct`, `partial`, `incorrect`, `hallucination`) and optional `manual_notes`, save, then:
```powershell
python .\analyze_results.py results_*.csv --manual review_queue.csv
```
The report then adds a manual-adjudication table including the precision of the automatic hallucination flags.

## 6. Reading the results correctly
* Every raw model answer is in `raw_answer` (and `answer_clean`, which only removes `<think>` blocks). Always read some.
* Required-fact coverage, case pass rate, abstention accuracy and hallucination-flag rate are separate numbers on purpose; there is no composite score. Definitions: `documentation\metrics.md`.
* In `no_memory` abstention accuracy is trivially high. Read it with the known-part mention rate and over-abstention.
* `structured` memory is **longer** than the transcript on this dataset (about 1.36x words): the dialogues are short. Compression claims need longer histories (methodology section 12).
* `summarized` and `structured` are hand-authored (an oracle memory writer), so results bound the representation, not an automatic memory writer.
* 50 cases give wide confidence intervals. Treat findings as preliminary.

## 7. Troubleshooting
| Message | Fix |
|---|---|
| `cannot reach http://localhost:11434/v1` | start Ollama (`ollama serve`), check the URL |
| `model 'qwen3:4b-instruct' is not available` | `ollama pull qwen3:4b-instruct` or pass `--model` with a name from `ollama list` |
| `timeout` rows | raise `--timeout 300`; close other programs; first request after a long idle can be slow |
| `EMPTY RESPONSE` | the model returned only reasoning or nothing; the row is kept with `status=empty` |
| Console shows `?` for special characters | harmless; the CSV is UTF-8 with BOM and opens correctly in Excel |
| Garbled characters in PowerShell | `chcp 65001` (the scripts already force UTF-8 output) |
| `can't open file 'C:\Windows\System32\...py'` | you are in the wrong directory: `cd` into the extracted project folder first |

## 8. Run 1 results and re-scoring
The first full run is in `results\run1_2026-11-09\`; the write-up with all caveats is `documentation\experiment1_report.md`. Re-score stored answers with the current rubric instead of re-running the model:
```powershell
python .\analyze_results.py results\run1_2026-11-09\results_*.csv --rescore --manual results\run1_2026-11-09\review_queue_adjudicated.csv --out-dir results\run1_2026-11-09\analysis_final
```
New runs made with this version write `dataset_version=2.1` into the CSV; the analyzer warns if you mix files from different dataset versions. The manual verdicts in `review_queue_adjudicated.csv` were written by an LLM (prefix `[Claude]`), not by an independent human: have a second rater check them.

## 9. Six-condition analysis (all runs so far)
```powershell
python .\results\verify_six_conditions.py        # independent recount of every number from the raw CSVs
python .\analyze_results.py `
  .\results\run1_2026-11-09\results_no_memory.csv `
  .\results\run1_2026-11-09\results_full_history.csv `
  .\results\run1_2026-11-09\results_summarized.csv `
  .\results\run1_2026-11-09\results_structured.csv `
  .\results\run2_ablation_2026-11-09\results_summarized_ablate_unknowns.csv `
  .\results\run2_ablation_2026-11-09\results_structured_ablate_unknowns.csv `
  --dataset .\dataset.json --rescore --all-cases --out-dir .\results\analysis_six_conditions
```
The analyzer prints a metadata warning because the four first-run CSVs were written with `dataset_version` 2.0 and the two ablation CSVs with 2.1. This is expected: `--rescore` re-computes every score with the current evaluator (2.1) and dataset; prompt-visible content is identical in both versions (SHA-256 check in `validate_dataset.py`). Do not claim that all stored scores came from evaluator 2.1: only the two ablation files did.

## 10. Independent human review (status: not obtained)
Independent human evaluation was planned and the blind review protocol below was prepared, but the requested external review could not be obtained, so **no independent human evaluation exists** and the quantitative results rely on automatic evaluator 2.1 (LLM-assisted review is supplementary only). The procedure is kept for any future reviewer.

Give the reviewer **only** the folder `human_review\for_reviewer\` (or `human_review_for_reviewer.zip`): `blind_review_sample30.csv` (30 answers, 6 per category) or `blind_review_full.csv` (211 unique answers) and `REVIEWER_INSTRUCTIONS.md`.
Keep `human_review\KEY_do_not_share_with_reviewer\` and every other results file away from the reviewer until the filled sheet is back. Then:
```powershell
python .\analyze_human_review.py .\human_review\for_reviewer\blind_review_sample30_FILLED.csv `
  .\results\run1_2026-11-09\results_*.csv .\results\run2_ablation_2026-11-09\results_*.csv `
  --dataset .\dataset.json --claude .\results\run1_2026-11-09\review_queue_adjudicated.csv --out-dir .\human_review\analysis
```
(PowerShell does not expand wildcards for Python; the script expands them itself.) The LLM verdicts (`review_queue_adjudicated.csv`) are compared with the human ones in a separate table and never merged into a column that could be mistaken for human review. They cover only the four first-run conditions; the two ablation conditions have no review by anyone yet.

## 11. Agent memory condition (new, no results yet)

`--mode agent_memory` removes the oracle memory writer. The model sees the
dialogue **one turn at a time, in order** (never the query, the rubric, or
future turns) and after each turn proposes structured-memory updates as JSON.
Code verifies every proposed item before it may enter memory:

* schema: known section, required fields, no unknown fields, length caps;
* verbatim evidence: every item must quote the current turn (at least two
  words, normalised substring match);
* no invented names/numbers (basic): every number and capitalised proper
  name in an item's content fields must already occur in the dialogue so
  far, the speaker/session metadata, or the accepted memory.

Rejected items go back to the model **once** for repair, with the rejection
reasons; items still invalid are dropped and recorded. Commitment status
changes update the stored commitment in place; changed fact values are kept
alongside the old value with their time. The final answer then uses the
**same** system prompt and MEMORY wrapper as every other condition, with the
model-written memory in place of the hand-authored one.

```powershell
python .\run_benchmark.py --mode agent_memory --out results_agent_memory.csv
```

Honest caveats, before anyone runs it:

* **No agent_memory results exist yet.** This condition was added after the
  six-condition runs above and has only been tested against a mock server
  (`tests/test_agent_memory.py`). Any comparison with the hand-authored
  `structured` condition (39/40 answerable case pass) is still to be measured.
* Verification is screening, not proof: it cannot catch a wrong relation
  between words that all occur in the turn (e.g. swapping who promised what),
  and it rejects some true derived values (e.g. a debt of "0" after payment)
  because the number never occurs in the dialogue.
* Cost accounting differs: `latency_s` and the API token columns cover **all**
  model calls of a case (one writer call per turn, plus repairs, plus the
  final answer), so they are not comparable to the single-request latency of
  the other conditions. Writer/repair calls use `--agent-max-tokens`
  (default 1024); the final answer uses `--max-tokens`.
* `known_unknowns` can only be recorded when a turn itself raises an
  unanswered question; unlike the hand-authored memory, the writer does not
  know what will be asked later. `--ablate-unknowns` removes whatever
  unknowns were recorded before the final answer.
* Each run also writes `<out>.agent_trace.jsonl` next to the CSV: the
  model-written memory per case and every accepted/rejected/repaired item,
  so the memory can be audited without re-running the model. The CSV schema
  itself is unchanged (48 columns).

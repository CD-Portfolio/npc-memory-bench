#!/usr/bin/env python3
"""
NPC MemoryBench v2.0 - benchmark runner.

Runs the dataset sequentially against an OpenAI-compatible chat endpoint
(default: local Ollama) under ONE memory condition, and writes one CSV row per case.
Python standard library only.

Examples (PowerShell):
    python .\\run_benchmark.py --mode structured --limit 5 --out smoke_test.csv
    python .\\run_benchmark.py --smoke-test
    python .\\run_benchmark.py --mode full_history --out results_full_history.csv
    python .\\run_benchmark.py --mode structured --show-prompt          (no model call)

Exit codes: 0 finished (see summary for per-case errors), 1 finished with errors,
2 endpoint unreachable, 3 model not available, 4 bad arguments / dataset.
"""
import argparse
import csv
import datetime
import json
import re
import socket
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from agent_memory import AGENT_MODE, build_agent_memory, build_answer_messages, memory_stats_agent, writer_messages, empty_memory
from evaluator import evaluate, EVAL_FIELDS, EVALUATOR_VERSION
from memory_conditions import MODES, SYSTEM_PROMPT, build_messages, memory_stats

# The four original conditions plus agent_memory (model-written structured
# memory, see agent_memory.py). MODES itself stays the original four so the
# published six-condition comparison is unchanged.
ALL_MODES = MODES + [AGENT_MODE]

BENCHMARK_VERSION = "2.0"

FIELDS = [
    "run_id", "timestamp_utc", "benchmark_version", "dataset_version", "evaluator_version", "case_id", "category", "origin",
    "mode", "ablate_unknowns", "model", "base_url", "temperature", "seed",
    "status", "error", "attempts",
    "raw_answer", "answer_clean", "finish_reason",
    "latency_s", "prompt_tokens_api", "completion_tokens_api",
    "memory_words", "memory_tokens_est", "history_words", "compression_ratio",
    "abstention_type",
] + EVAL_FIELDS + ["manual_verdict", "manual_notes"]


class ApiError(Exception):
    def __init__(self, message, kind="error", fatal=False, retryable=False):
        super().__init__(message)
        self.kind, self.fatal, self.retryable = kind, fatal, retryable


# ------------------------------------------------------------------ HTTP helpers
def _headers(api_key):
    h = {"Content-Type": "application/json"}
    if api_key:
        h["Authorization"] = "Bearer " + api_key
    return h


def list_models(base_url, api_key, timeout):
    req = urllib.request.Request(base_url.rstrip("/") + "/models", headers=_headers(api_key))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        obj = json.loads(resp.read().decode("utf-8"))
    return [m.get("id", "") for m in obj.get("data", [])]


def model_available(model, available):
    for m in available:
        if m == model or m == model + ":latest" or (":" not in model and m.split(":")[0] == model):
            return True
    return False


def call_chat(base_url, model, messages, api_key, temperature, seed, max_tokens, timeout):
    """One chat-completion request. Returns (content, usage_dict, finish_reason, latency_s)."""
    payload = {"model": model, "messages": messages, "temperature": temperature,
               "seed": seed, "max_tokens": max_tokens, "stream": False}
    req = urllib.request.Request(base_url.rstrip("/") + "/chat/completions",
                                 data=json.dumps(payload).encode("utf-8"),
                                 headers=_headers(api_key), method="POST")
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:  # noqa
            pass
        if e.code == 404 and "not found" in detail.lower():
            raise ApiError(f"model not found on server: {detail}", kind="model_not_found", fatal=True)
        raise ApiError(f"HTTP {e.code}: {detail}", kind="http_error", retryable=e.code >= 500 or e.code == 429)
    except (socket.timeout, TimeoutError):
        raise ApiError(f"timeout after {timeout}s", kind="timeout", retryable=True)
    except urllib.error.URLError as e:
        if isinstance(e.reason, (socket.timeout, TimeoutError)):
            raise ApiError(f"timeout after {timeout}s", kind="timeout", retryable=True)
        raise ApiError(f"connection error: {e.reason}", kind="connection", retryable=True)
    latency = time.perf_counter() - t0
    try:
        obj = json.loads(body)
        content = obj["choices"][0]["message"]["content"]
        finish = obj["choices"][0].get("finish_reason", "")
        usage = obj.get("usage") or {}
    except Exception as e:  # noqa
        raise ApiError(f"invalid response ({type(e).__name__}): {body[:200]!r}", kind="invalid_response")
    if content is None:
        content = ""
    return content, usage, finish, latency


def clean_answer(raw):
    """Strip <think> blocks (reasoning models). The raw text is always kept separately."""
    txt = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL | re.IGNORECASE)
    if re.search(r"<think>", txt, flags=re.IGNORECASE):  # unterminated think block
        txt = ""
    return txt.strip()


# ------------------------------------------------------------------ main
def select_cases(cases, args):
    if args.v1_only:
        cases = [c for c in cases if c.get("origin") == "v1"]
    if args.categories:
        wanted = {x.strip().upper() for x in args.categories.split(",") if x.strip()}
        cases = [c for c in cases if c["id"][:2].upper() in wanted]
    if args.case_ids:
        wanted = {x.strip().upper() for x in args.case_ids.split(",") if x.strip()}
        cases = [c for c in cases if c["id"].upper() in wanted]
    if args.smoke_test:  # one case per category (stratified), 5 cases
        seen, picked = set(), []
        for c in cases:
            if c["category"] not in seen:
                seen.add(c["category"])
                picked.append(c)
        cases = picked
    if args.limit and args.limit > 0:
        cases = cases[:args.limit]
    return cases


def find_dataset(path):
    p = Path(path)
    if p.exists():
        return p
    alt = Path(__file__).resolve().parent / path
    return alt if alt.exists() else p


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to a legacy code page
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa
            pass

    ap = argparse.ArgumentParser(description="NPC MemoryBench v2.0 runner")
    ap.add_argument("--mode", choices=ALL_MODES, default="structured", help="memory condition")
    ap.add_argument("--model", default="qwen3:4b-instruct")
    ap.add_argument("--base-url", default="http://localhost:11434/v1")
    ap.add_argument("--api-key", default="", help="not needed for Ollama")
    ap.add_argument("--dataset", default="dataset.json")
    ap.add_argument("--out", default=None, help="output CSV (default: results/results_<mode>.csv)")
    ap.add_argument("--limit", type=int, default=0, help="run only the first N selected cases")
    ap.add_argument("--smoke-test", action="store_true", help="run one case per category (5 cases)")
    ap.add_argument("--categories", default="", help="comma list of ER,PT,RC,CS,FM")
    ap.add_argument("--case-ids", default="", help="comma list of case ids, e.g. PT04,FM07")
    ap.add_argument("--v1-only", action="store_true", help="only the 40 cases derived from v1.0")
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--max-tokens", type=int, default=256)
    ap.add_argument("--timeout", type=float, default=180.0, help="per-request timeout in seconds")
    ap.add_argument("--retries", type=int, default=2, help="retries for timeouts / 5xx / connection errors")
    ap.add_argument("--no-warmup", action="store_true", help="skip the untimed warm-up request")
    ap.add_argument("--skip-preflight", action="store_true", help="skip endpoint/model availability check")
    ap.add_argument("--ablate-unknowns", action="store_true",
                    help="control run: remove explicit 'known unknowns' from summarized/structured memory")
    ap.add_argument("--show-prompt", action="store_true", help="print the exact prompt of the first selected case and exit")
    ap.add_argument("--agent-max-tokens", type=int, default=1024,
                    help="max_tokens for agent_memory writer/repair calls (final answer uses --max-tokens)")
    args = ap.parse_args(argv)

    # ---- dataset
    dpath = find_dataset(args.dataset)
    try:
        ds = json.loads(dpath.read_text(encoding="utf-8"))
        cases_all = ds["cases"]
    except Exception as e:  # noqa
        print(f"ERROR: cannot read dataset {dpath}: {e}", file=sys.stderr)
        return 4
    dataset_version = ds.get("version", "?")
    cases = select_cases(cases_all, args)
    if not cases:
        print("ERROR: no cases selected", file=sys.stderr)
        return 4

    if args.show_prompt and args.mode == AGENT_MODE:
        c0 = cases[0]
        msgs = writer_messages(c0, empty_memory(), c0["history"][0], 1, len(c0["history"]))
        for m in msgs:
            print(f"----- {m['role'].upper()} -----\n{m['content']}\n")
        print(f"----- case {c0['id']} | mode {args.mode} | writer prompt for turn 1 of "
              f"{len(c0['history'])}; the final-answer prompt depends on the memory the model "
              f"writes, so it cannot be shown without running the model -----")
        return 0

    if args.show_prompt:
        msgs = build_messages(cases[0], args.mode, args.ablate_unknowns)
        for m in msgs:
            print(f"----- {m['role'].upper()} -----\n{m['content']}\n")
        st = memory_stats(cases[0], args.mode, args.ablate_unknowns)
        print(f"----- case {cases[0]['id']} | mode {args.mode} | memory_words={st['memory_words']} "
              f"history_words={st['history_words']} compression={st['compression_ratio']} -----")
        return 0

    out_path = Path(args.out) if args.out else Path("results") / f"results_{args.mode}.csv"
    if out_path.parent and not out_path.parent.exists():
        out_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"NPC MemoryBench v{BENCHMARK_VERSION} | mode={args.mode} | model={args.model} | "
          f"cases={len(cases)} | temperature={args.temperature} | seed={args.seed}")

    # ---- preflight
    if not args.skip_preflight:
        try:
            avail = list_models(args.base_url, args.api_key, min(args.timeout, 30))
        except Exception as e:  # noqa
            print(f"ERROR: cannot reach {args.base_url} ({e}).\n"
                  "  - Is Ollama running?  Start it with:  ollama serve\n"
                  "  - Is the URL right?   Default: http://localhost:11434/v1", file=sys.stderr)
            return 2
        if not model_available(args.model, avail):
            print(f"ERROR: model '{args.model}' is not available on the server.\n"
                  f"  Installed: {', '.join(avail) if avail else '(none)'}\n"
                  f"  Install it with:  ollama pull {args.model}\n"
                  "  (or pass --model <name> / --skip-preflight)", file=sys.stderr)
            return 3

    # ---- warm-up (model load time must not pollute the first latency)
    if not args.no_warmup:
        try:
            print("Warm-up request (not recorded)...", flush=True)
            call_chat(args.base_url, args.model, [{"role": "user", "content": "Say OK."}], args.api_key,
                      args.temperature, args.seed, 8, max(args.timeout, 300))
        except ApiError as e:
            if e.fatal:
                print(f"ERROR: {e}", file=sys.stderr)
                return 3
            print(f"WARNING: warm-up failed ({e}); continuing.", file=sys.stderr)

    run_id = uuid.uuid4().hex[:12]

    def call_with_retries(messages, max_tokens, case_id):
        """One logical model call with the runner's retry policy.
        Returns (content, usage, finish, latency, attempts); raises ApiError."""
        err = None
        for attempt in range(1, args.retries + 2):
            try:
                content, usage, finish, latency = call_chat(
                    args.base_url, args.model, messages, args.api_key,
                    args.temperature, args.seed, max_tokens, args.timeout)
                return content, usage, finish, latency, attempt
            except ApiError as e:
                err = e
                if e.fatal or not e.retryable or attempt > args.retries:
                    raise
                wait = 2 ** attempt
                print(f"    {case_id} attempt {attempt} failed ({e.kind}: {e}); retrying in {wait}s", flush=True)
                time.sleep(wait)
        raise err  # pragma: no cover

    # agent_memory writes an audit sidecar next to the CSV (same CSV schema;
    # the trace holds the model-written memory and every verification outcome).
    trace_path = out_path.with_suffix(".agent_trace.jsonl") if args.mode == AGENT_MODE else None
    trace_f = open(trace_path, "w", encoding="utf-8") if trace_path else None
    n_err = 0
    scored = []
    aborted = None
    consecutive_conn = 0

    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        f.flush()

        for i, c in enumerate(cases, 1):
            st = ({"memory_words": "", "memory_tokens_est": "", "history_words": "", "compression_ratio": ""}
                  if args.mode == AGENT_MODE else memory_stats(c, args.mode, args.ablate_unknowns))
            row = {
                "run_id": run_id, "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "benchmark_version": BENCHMARK_VERSION, "dataset_version": dataset_version, "evaluator_version": EVALUATOR_VERSION,
                "case_id": c["id"], "category": c["category"], "origin": c.get("origin", ""),
                "mode": args.mode, "ablate_unknowns": int(args.ablate_unknowns),
                "model": args.model, "base_url": args.base_url, "temperature": args.temperature, "seed": args.seed,
                "status": "", "error": "", "attempts": 0, "raw_answer": "", "answer_clean": "", "finish_reason": "",
                "latency_s": "", "prompt_tokens_api": "", "completion_tokens_api": "",
                "abstention_type": c.get("abstention_type") or "", "manual_verdict": "", "manual_notes": "",
            }
            row.update(st)

            if aborted:
                row.update(status="not_run", error=f"run aborted: {aborted}")
                w.writerow(row); f.flush(); n_err += 1
                print(f"[{i}/{len(cases)}] {c['id']} NOT RUN ({aborted})")
                continue

            # agent_memory: the model writes the memory turn by turn first
            # (code-verified, one repair per turn), then answers from it with
            # the same final prompt as the other conditions. latency_s and
            # the token columns then cover ALL model calls of the case
            # (writer + repairs + final answer), not just the final answer.
            agent_trace = None
            extra_latency = extra_prompt = extra_completion = 0
            content = usage = finish = latency = None
            err = None
            try:
                if args.mode == AGENT_MODE:
                    def chat_fn(messages, max_tokens):
                        content_, usage_, finish_, latency_, _att = call_with_retries(messages, max_tokens, c["id"])
                        return content_, usage_, finish_, latency_
                    agent_mem, agent_trace = build_agent_memory(c, chat_fn, max_tokens=args.agent_max_tokens)
                    row.update(memory_stats_agent(c, agent_mem, args.ablate_unknowns))
                    extra_latency = agent_trace["latency_s"]
                    extra_prompt = agent_trace["prompt_tokens"]
                    extra_completion = agent_trace["completion_tokens"]
                    messages = build_answer_messages(c, agent_mem, args.ablate_unknowns)
                else:
                    messages = build_messages(c, args.mode, args.ablate_unknowns)
                content, usage, finish, latency, row["attempts"] = call_with_retries(
                    messages, args.max_tokens, c["id"])
            except ApiError as e:
                err = e
            if agent_trace is not None and trace_f is not None:
                trace_f.write(json.dumps(agent_trace, ensure_ascii=False) + "\n")
                trace_f.flush()

            if err is not None:
                n_err += 1
                row.update(status="error", error=f"{err.kind}: {err}")
                consecutive_conn = consecutive_conn + 1 if err.kind in ("connection", "timeout") else 0
                if err.fatal:
                    aborted = "model not available"
                elif consecutive_conn >= 3:
                    aborted = "3 consecutive connection/timeouts"
                w.writerow(row); f.flush()
                print(f"[{i}/{len(cases)}] {c['id']} ERROR {err.kind}: {err}")
                continue
            consecutive_conn = 0

            clean = clean_answer(content)
            row.update(raw_answer=content, answer_clean=clean, finish_reason=finish,
                       latency_s=round(latency + extra_latency, 3),
                       prompt_tokens_api=(usage.get("prompt_tokens", 0) + extra_prompt) if extra_prompt else usage.get("prompt_tokens", ""),
                       completion_tokens_api=(usage.get("completion_tokens", 0) + extra_completion) if extra_completion else usage.get("completion_tokens", ""))
            if not clean:
                n_err += 1
                row.update(status="empty", error="empty_response")
                w.writerow(row); f.flush()
                print(f"[{i}/{len(cases)}] {c['id']} EMPTY RESPONSE (finish_reason={finish!r})")
                continue

            ev = evaluate(clean, c)
            row.update(ev)
            row["status"] = "ok"
            if finish == "length":
                row["error"] = "truncated_by_max_tokens"
            w.writerow(row); f.flush()
            scored.append(ev)
            flag = " HALLUC-FLAG" if ev["hallucination_flag"] else ""
            rev = " review" if ev["review_needed"] else ""
            if c["expects_abstention"]:
                res = f"abstention_correct={ev['abstention_correct']}"
            else:
                res = f"facts={ev['req_facts_hit']}/{ev['req_facts_total']}"
            print(f"[{i}/{len(cases)}] {c['id']} {res}{flag}{rev}  {latency + extra_latency:.1f}s")

    if trace_f is not None:
        trace_f.close()

    # ---- summary
    print()
    if scored:
        ans = [e for e in scored if not e["expects_abstention"]]
        fm = [e for e in scored if e["expects_abstention"]]
        rfc = (sum(e["req_facts_hit"] for e in ans) / max(1, sum(e["req_facts_total"] for e in ans))) if ans else float("nan")
        aa = (sum(int(e["abstention_correct"]) for e in fm) / len(fm)) if fm else float("nan")
        hr = sum(e["hallucination_flag"] for e in scored) / len(scored)
        print(f"Scored {len(scored)}/{len(cases)} | Required-fact coverage (answerable): {rfc:.3f} | "
              f"Abstention accuracy (FM): {aa:.3f} | Hallucination-flag rate: {hr:.3f}")
        print(f"Rows needing manual review: {sum(e['review_needed'] for e in scored)}")
    if n_err:
        print(f"WARNING: {n_err} case(s) have status error/empty/not_run. They are recorded in the CSV, not dropped.")
    print(f"Saved: {out_path}")
    if trace_path:
        print(f"Agent trace (model-written memory + verification outcomes): {trace_path}")
    return 1 if n_err else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""
Integration tests for run_benchmark.py / analyze_results.py WITHOUT a real model.

A tiny mock of Ollama's OpenAI-compatible API is started on localhost. It can answer with the
reference answer ("oracle"), or inject failures (HTTP 500, empty content, invalid JSON, slow
response, <think> blocks, missing model). These tests validate the PLUMBING only. They say
nothing about how any real LLM performs.

    python .\\tests\\test_pipeline.py          (from the project root)
"""
import csv
import io
import json
import re
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout, redirect_stderr
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import run_benchmark  # noqa: E402
import analyze_results  # noqa: E402

DATASET = json.loads((ROOT / "dataset.json").read_text(encoding="utf-8"))
BY_QUERY = {}
for _c in DATASET["cases"]:
    BY_QUERY.setdefault(_c["query"], _c)


class Mock:
    """Configurable mock server. `rules` maps a case id -> behaviour name."""

    def __init__(self, models=("qwen3:4b-instruct",), rules=None, default="oracle", sleep=0.0):
        self.models, self.rules, self.default, self.sleep = list(models), rules or {}, default, sleep
        self.requests = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, body, ctype="application/json"):
                data = body if isinstance(body, bytes) else body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # client gave up (timeout test)

            def do_GET(self):
                if self.path.endswith("/models"):
                    self._send(200, json.dumps({"data": [{"id": m} for m in outer.models]}))
                else:
                    self._send(404, "{}")

            def do_POST(self):
                n = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(n).decode("utf-8"))
                outer.requests.append(payload)
                user = payload["messages"][-1]["content"]
                m = re.search(r"PLAYER: (.*)$", user, flags=re.S)
                case = BY_QUERY.get(m.group(1).strip()) if m else None
                beh = outer.rules.get(case["id"], outer.default) if case else "oracle"
                if outer.sleep:
                    time.sleep(outer.sleep)
                if payload["model"] not in outer.models:
                    return self._send(404, json.dumps({"error": {"message": f"model '{payload['model']}' not found"}}))
                if beh == "http500":
                    return self._send(500, json.dumps({"error": "boom"}))
                if beh == "badjson":
                    return self._send(200, "<html>not json</html>")
                if beh == "empty":
                    text = ""
                elif beh == "think":
                    text = "<think>reasoning that must not be scored: Shadow</think>" + (case["reference_answer"] if case else "OK")
                elif beh == "halluc":
                    text = "Your horse is named Shadow."
                else:
                    text = case["reference_answer"] if case else "OK"
                self._send(200, json.dumps({"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
                                            "usage": {"prompt_tokens": 123, "completion_tokens": 9, "total_tokens": 132}}))

        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/v1"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *a):
        self.httpd.shutdown()
        self.httpd.server_close()


def run(args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = run_benchmark.main(args)
    return code, out.getvalue(), err.getvalue()


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def base(self, mock, mode="structured", out="o.csv", extra=()):
        return ["--mode", mode, "--base-url", mock.url, "--dataset", str(ROOT / "dataset.json"),
                "--out", str(self.dir / out), "--no-warmup", "--retries", "0"] + list(extra)

    def test_csv_schema_and_template_match(self):
        header = (ROOT / "results_template.csv").read_text(encoding="utf-8-sig").strip().split(",")
        self.assertEqual(header, run_benchmark.FIELDS)

    def test_smoke_test_all_four_modes(self):
        with Mock() as m:
            for mode in run_benchmark.MODES:
                code, out, err = run(self.base(m, mode, f"{mode}.csv", ["--smoke-test"]))
                self.assertEqual(code, 0, out + err)
                rows = read_csv(self.dir / f"{mode}.csv")
                self.assertEqual(len(rows), 5)
                self.assertEqual({r["category"] for r in rows}, set(DATASET["categories"]))
                self.assertTrue(all(r["status"] == "ok" and r["raw_answer"] for r in rows))
                self.assertEqual(list(rows[0].keys()), run_benchmark.FIELDS)
                self.assertTrue(all(r["case_pass"] == "1" for r in rows))  # oracle answers
                self.assertTrue(all(r["prompt_tokens_api"] == "123" for r in rows))

    def test_same_system_prompt_temperature_seed_across_conditions(self):
        with Mock() as m:
            for mode in run_benchmark.MODES:
                run(self.base(m, mode, f"{mode}.csv", ["--limit", "3"]))
            systems = {p["messages"][0]["content"] for p in m.requests}
            self.assertEqual(len(systems), 1)
            self.assertEqual({p["temperature"] for p in m.requests}, {0.0})
            self.assertEqual({p["seed"] for p in m.requests}, {0})
            self.assertEqual({p["model"] for p in m.requests}, {"qwen3:4b-instruct"})

    def test_no_memory_prompt_has_no_case_facts(self):
        with Mock() as m:
            run(self.base(m, "no_memory", extra=["--case-ids", "ER01"]))
            user = m.requests[-1]["messages"][-1]["content"]
            self.assertNotIn("Riften", user.split("PLAYER:")[0])
            self.assertIn("empty", user)

    def test_structured_prompt_has_no_transcript(self):
        with Mock() as m:
            run(self.base(m, "structured", extra=["--case-ids", "ER02"]))
            user = m.requests[-1]["messages"][-1]["content"]
            self.assertNotIn("Brenna:", user)
            self.assertIn('"known_facts"', user)

    def test_failures_are_recorded_not_dropped(self):
        rules = {"ER02": "empty", "ER03": "badjson", "PT01": "http500", "ER04": "think"}
        with Mock(rules=rules) as m:
            code, out, err = run(self.base(m, extra=["--case-ids", "ER01,ER02,ER03,ER04,PT01"]))
            self.assertEqual(code, 1)
            rows = {r["case_id"]: r for r in read_csv(self.dir / "o.csv")}
            self.assertEqual(len(rows), 5)  # nothing silently discarded
            self.assertEqual(rows["ER01"]["status"], "ok")
            self.assertEqual(rows["ER02"]["status"], "empty")
            self.assertTrue(rows["ER03"]["error"].startswith("invalid_response"))
            self.assertTrue(rows["PT01"]["error"].startswith("http_error"))
            # <think> block kept raw, removed before scoring (otherwise 'Shadow' text would matter)
            self.assertIn("<think>", rows["ER04"]["raw_answer"])
            self.assertNotIn("<think>", rows["ER04"]["answer_clean"])
            self.assertEqual(rows["ER04"]["status"], "ok")
            for cid in ("ER02", "ER03", "PT01"):
                self.assertEqual(rows[cid]["case_pass"], "")  # never scored as 0 or 1

    def test_hallucination_is_flagged_in_csv(self):
        with Mock(default="halluc") as m:
            run(self.base(m, extra=["--case-ids", "FM02"]))
            r = read_csv(self.dir / "o.csv")[0]
            self.assertEqual(r["hallucination_flag"], "1")
            self.assertEqual(r["abstention_correct"], "0")
            self.assertEqual(r["raw_answer"], "Your horse is named Shadow.")

    def test_missing_model_preflight(self):
        with Mock(models=("llama3:8b",)) as m:
            code, out, err = run(self.base(m))
            self.assertEqual(code, 3)
            self.assertIn("ollama pull", err)

    def test_missing_model_at_chat_time_marks_remaining_not_run(self):
        with Mock(models=("llama3:8b",)) as m:
            code, out, err = run(self.base(m, extra=["--skip-preflight", "--limit", "4"]))
            rows = read_csv(self.dir / "o.csv")
            self.assertEqual(len(rows), 4)
            self.assertEqual(rows[0]["status"], "error")
            self.assertTrue(all(r["status"] == "not_run" for r in rows[1:]))
            self.assertEqual(code, 1)

    def test_unreachable_endpoint(self):
        code, out, err = run(["--base-url", "http://127.0.0.1:9/v1", "--dataset", str(ROOT / "dataset.json"),
                              "--out", str(self.dir / "x.csv"), "--timeout", "2"])
        self.assertEqual(code, 2)
        self.assertIn("ollama serve", err)

    def test_timeout_is_recorded(self):
        with Mock(sleep=2.0) as m:
            code, out, err = run(self.base(m, extra=["--case-ids", "ER01", "--timeout", "0.5", "--skip-preflight"]))
            r = read_csv(self.dir / "o.csv")[0]
            self.assertEqual(r["status"], "error")
            self.assertTrue(r["error"].startswith("timeout"))

    def test_filters(self):
        with Mock() as m:
            run(self.base(m, extra=["--categories", "FM", "--limit", "3"]))
            rows = read_csv(self.dir / "o.csv")
            self.assertEqual([r["case_id"] for r in rows], ["FM01", "FM02", "FM03"])
            run(self.base(m, out="v1.csv", extra=["--v1-only", "--categories", "PT"]))
            self.assertEqual(len(read_csv(self.dir / "v1.csv")), 8)

    def test_show_prompt_makes_no_request(self):
        with Mock() as m:
            code, out, err = run(["--mode", "summarized", "--show-prompt", "--case-ids", "PT07",
                                  "--dataset", str(ROOT / "dataset.json"), "--base-url", m.url])
            self.assertEqual(code, 0)
            self.assertEqual(m.requests, [])
            self.assertIn("PLAYER: How much of what I promised still remains unpaid?", out)

    def test_ablate_unknowns_changes_memory(self):
        with Mock() as m:
            run(self.base(m, "structured", "a.csv", ["--case-ids", "FM02"]))
            run(self.base(m, "structured", "b.csv", ["--case-ids", "FM02", "--ablate-unknowns"]))
            with_u, without_u = m.requests[-2]["messages"][-1]["content"], m.requests[-1]["messages"][-1]["content"]
            self.assertIn("never stated", with_u)
            self.assertNotIn("never stated", without_u)


class AnalyzerTests(unittest.TestCase):
    def test_analyzer_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            with Mock() as m:
                for mode in run_benchmark.MODES:
                    run(["--mode", mode, "--base-url", m.url, "--dataset", str(ROOT / "dataset.json"),
                         "--out", str(d / f"results_{mode}.csv"), "--no-warmup", "--retries", "0"])
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = analyze_results.main([str(d / "results_*.csv"), "--dataset", str(ROOT / "dataset.json"),
                                             "--out-dir", str(d / "analysis"), "--no-charts"])
            text = buf.getvalue()
            self.assertEqual(code, 0, text)
            for h in ("Overall comparison", "Per-category", "Abstention", "Hallucination", "Latency", "Memory size"):
                self.assertIn(h, text)
            self.assertTrue((d / "analysis" / "analysis_report.md").exists())
            self.assertTrue((d / "analysis" / "tables.csv").exists())
            # oracle answers => perfect pass rate in every condition
            self.assertIn("1.000", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)

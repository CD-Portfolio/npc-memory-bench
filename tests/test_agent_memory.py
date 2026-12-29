#!/usr/bin/env python3
"""
Tests for the agent_memory condition WITHOUT a real model.

A mock OpenAI-compatible server plays three roles, distinguished by prompt:
memory writer (per-turn JSON proposals), repair (after code rejection), and
final answer. These tests validate the plumbing and the code-side
verification only. They say nothing about how any real LLM performs.

    python .\\tests\\test_agent_memory.py          (from the project root)
"""
import csv
import io
import json
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout, redirect_stderr
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import agent_memory  # noqa: E402
import run_benchmark  # noqa: E402
from memory_conditions import SYSTEM_PROMPT  # noqa: E402

DATASET = json.loads((ROOT / "dataset.json").read_text(encoding="utf-8"))
CASES = {c["id"]: c for c in DATASET["cases"]}

VALID_RIFTEN = {"add": {"known_facts": [{
    "subject": "player", "attribute": "hometown", "value": "Riften", "time": "S1 Day 1",
    "evidence": "I just got in from Riften"}]}}
INVENTED = {"add": {"known_facts": [{
    "subject": "player", "attribute": "hometown", "value": "Whiterun",
    "evidence": "I just got in from Riften"}]}}


class AgentMock:
    """writer(turn_text)->str, repair(user_text)->str, answer(user_text)->str."""

    def __init__(self, writer=None, repair=None, answer=None):
        self.writer = writer or (lambda turn: json.dumps({"add": {}}))
        self.repair = repair or (lambda user: json.dumps({"add": {}}))
        self.answer = answer or (lambda user: "Riften.")
        self.requests = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                data = json.dumps({"data": [{"id": "qwen3:4b-instruct"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                n = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(n).decode("utf-8"))
                outer.requests.append(payload)
                system = payload["messages"][0]["content"]
                user = payload["messages"][-1]["content"]
                if "maintain the structured memory" in system:
                    if "rejected" in user:
                        text = outer.repair(user)
                    else:
                        text = outer.writer(user)
                else:
                    text = outer.answer(user)
                body = json.dumps({
                    "choices": [{"message": {"role": "assistant", "content": text},
                                 "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 10,
                              "total_tokens": 110}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *a):
        self.httpd.shutdown()
        self.httpd.server_close()


def run_agent(mock, tmpdir, case_ids="ER01", extra=()):
    out_csv = Path(tmpdir) / "results_agent_memory.csv"
    args = ["--mode", "agent_memory", "--base-url", mock.url,
            "--dataset", str(ROOT / "dataset.json"), "--out", str(out_csv),
            "--no-warmup", "--retries", "0", "--case-ids", case_ids] + list(extra)
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = run_benchmark.main(args)
    rows = []
    if out_csv.exists():
        with open(out_csv, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
    trace_path = out_csv.with_suffix(".agent_trace.jsonl")
    traces = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines()] \
        if trace_path.exists() else []
    return code, out.getvalue() + err.getvalue(), rows, traces


def riften_writer(user):
    return json.dumps(VALID_RIFTEN) if "Riften" in user.split("New dialogue turn")[-1] \
        else json.dumps({"add": {}})


class VerifyUnitTests(unittest.TestCase):
    TURN = "I just got in from Riften. I owe you 20 silver."
    SEEN = "Session 1 Day 1 Player: " + TURN

    def test_valid_item_accepted_evidence_stripped(self):
        clean, reason = agent_memory.verify_item(
            "known_facts", dict(VALID_RIFTEN["add"]["known_facts"][0]), self.TURN, self.SEEN)
        self.assertEqual(reason, "")
        self.assertEqual(clean["value"], "Riften")
        self.assertNotIn("evidence", clean)

    def test_invented_name_rejected(self):
        _clean, reason = agent_memory.verify_item(
            "known_facts", dict(INVENTED["add"]["known_facts"][0]), self.TURN, self.SEEN)
        self.assertIn("whiterun", reason)

    def test_invented_number_rejected(self):
        item = {"subject": "player", "attribute": "debt", "value": "50 silver",
                "evidence": "I owe you 20 silver"}
        _clean, reason = agent_memory.verify_item("known_facts", item, self.TURN, self.SEEN)
        self.assertIn("50", reason)

    def test_evidence_must_be_verbatim(self):
        item = {"subject": "player", "attribute": "hometown", "value": "Riften",
                "evidence": "the player comes from Riften town"}
        _clean, reason = agent_memory.verify_item("known_facts", item, self.TURN, self.SEEN)
        self.assertIn("verbatim", reason)

    def test_schema_missing_and_unknown_fields(self):
        _c, r1 = agent_memory.verify_item(
            "known_facts", {"subject": "player", "evidence": "I just got in"}, self.TURN, self.SEEN)
        self.assertIn("missing required field", r1)
        item = dict(VALID_RIFTEN["add"]["known_facts"][0], mood="happy")
        _c, r2 = agent_memory.verify_item("known_facts", item, self.TURN, self.SEEN)
        self.assertIn("unknown fields", r2)

    def test_parse_proposal_tolerates_fences_rejects_prose(self):
        obj, reason = agent_memory.parse_proposal("```json\n{\"add\": {}}\n```")
        self.assertEqual((obj, reason), ({"add": {}}, ""))
        obj, reason = agent_memory.parse_proposal("Sure! Here is the memory: {}")
        self.assertIsNone(obj)
        self.assertIn("not valid JSON", reason)

    def test_commitment_status_updates_in_place_fact_values_kept(self):
        mem = agent_memory.empty_memory()
        seen = "Mira Player: I will pay you 20 silver tomorrow. Player: Paid in full, 20 silver."
        p1 = {"add": {"commitments": [{"by": "player", "to": "Mira", "action": "pay 20 silver",
                                       "status": "open", "evidence": "I will pay you 20 silver"}],
                      "known_facts": [{"subject": "player", "attribute": "debt", "value": "20 silver",
                                       "evidence": "I will pay you 20 silver"}]}}
        acc, rej, _ = agent_memory.apply_proposal(mem, p1, "I will pay you 20 silver tomorrow.", seen)
        self.assertEqual((len(acc), rej), (2, []))
        p2 = {"add": {"commitments": [{"by": "player", "to": "Mira", "action": "pay 20 silver",
                                       "status": "kept", "evidence": "Paid in full"}],
                      "known_facts": [{"subject": "player", "attribute": "debt", "value": "paid in full",
                                       "evidence": "Paid in full"}]}}
        acc, rej, _ = agent_memory.apply_proposal(mem, p2, "Paid in full, 20 silver.", seen)
        self.assertEqual(rej, [])
        self.assertEqual(len(mem["commitments"]), 1)          # updated, not duplicated
        self.assertEqual(mem["commitments"][0]["status"], "kept")
        self.assertEqual(len(mem["known_facts"]), 2)          # old value kept with its time

    def test_resolve_unknowns(self):
        mem = agent_memory.empty_memory()
        mem["known_unknowns"].append({"text": "the horse's name was never stated"})
        _acc, rej, resolved = agent_memory.apply_proposal(
            mem, {"add": {}, "resolve_unknowns": ["horse's name"]}, "My horse is called Ash.", "Ash")
        self.assertEqual(rej, [])
        self.assertEqual(resolved, ["the horse's name was never stated"])
        self.assertEqual(mem["known_unknowns"], [])


class AgentRunTests(unittest.TestCase):
    def test_end_to_end_csv_schema_trace_and_no_query_leak(self):
        with tempfile.TemporaryDirectory() as d, AgentMock(writer=riften_writer) as m:
            code, out, rows, traces = run_agent(m, d)
            self.assertEqual(code, 0, out)
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(list(row.keys()), run_benchmark.FIELDS)  # same CSV schema
            self.assertEqual(row["mode"], "agent_memory")
            self.assertEqual(row["status"], "ok")
            self.assertEqual(row["case_pass"], "1")
            self.assertGreater(int(row["memory_words"]), 0)
            n_turns = len(CASES["ER01"]["history"])
            # token columns cover writer calls + final answer (100 prompt tokens each)
            self.assertEqual(int(row["prompt_tokens_api"]), 100 * (n_turns + 1))
            self.assertEqual(len(traces), 1)
            self.assertEqual(traces[0]["memory"]["known_facts"][0]["value"], "Riften")
            self.assertEqual(traces[0]["rejected"], 0)
            writer_users = [p["messages"][-1]["content"] for p in m.requests
                            if "maintain the structured memory" in p["messages"][0]["content"]]
            self.assertEqual(len(writer_users), n_turns)  # one proposal per turn
            for u in writer_users:  # the writer never sees the query
                self.assertNotIn(CASES["ER01"]["query"], u)
            final = m.requests[-1]
            self.assertEqual(final["messages"][0]["content"], SYSTEM_PROMPT)  # same as other modes
            self.assertIn("Riften", final["messages"][-1]["content"].split("PLAYER:")[0])

    def test_rejected_item_repaired_once(self):
        def writer(user):
            return json.dumps(INVENTED) if "Riften" in user.split("New dialogue turn")[-1] \
                else json.dumps({"add": {}})
        with tempfile.TemporaryDirectory() as d, AgentMock(
                writer=writer, repair=lambda user: json.dumps(VALID_RIFTEN)) as m:
            code, out, rows, traces = run_agent(m, d)
            self.assertEqual(code, 0, out)
            self.assertEqual(traces[0]["repairs"], 1)
            self.assertEqual(traces[0]["repair_accepted"], 1)
            values = [f["value"] for f in traces[0]["memory"]["known_facts"]]
            self.assertEqual(values, ["Riften"])  # invented Whiterun never entered memory

    def test_still_invalid_after_repair_is_dropped(self):
        def writer(user):
            return json.dumps(INVENTED) if "Riften" in user.split("New dialogue turn")[-1] \
                else json.dumps({"add": {}})
        with tempfile.TemporaryDirectory() as d, AgentMock(
                writer=writer, repair=lambda user: json.dumps(INVENTED)) as m:
            code, out, rows, traces = run_agent(m, d)
            self.assertEqual(code, 0, out)
            self.assertEqual(traces[0]["memory"]["known_facts"], [])
            self.assertEqual(traces[0]["rejected"], 1)
            self.assertEqual(rows[0]["status"], "ok")  # case still answered and scored

    def test_unparseable_proposal_repaired(self):
        state = {"n": 0}
        def writer(user):
            state["n"] += 1
            return "I remember Riften!" if state["n"] == 2 else json.dumps({"add": {}})
        with tempfile.TemporaryDirectory() as d, AgentMock(
                writer=writer, repair=lambda user: json.dumps(VALID_RIFTEN)) as m:
            code, out, rows, traces = run_agent(m, d)
            self.assertEqual(code, 0, out)
            self.assertEqual(traces[0]["repairs"], 1)
            self.assertEqual(traces[0]["memory"]["known_facts"][0]["value"], "Riften")

    def test_show_prompt_makes_no_request(self):
        with AgentMock() as m:
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = run_benchmark.main(["--mode", "agent_memory", "--show-prompt",
                                           "--case-ids", "ER01", "--dataset", str(ROOT / "dataset.json"),
                                           "--base-url", m.url])
            self.assertEqual(code, 0)
            self.assertEqual(m.requests, [])
            self.assertIn("writer prompt for turn 1", out.getvalue())


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""
agent_memory.py - the agent_memory condition for NPC MemoryBench.

Unlike summarized/structured (hand-authored, oracle memory), here the model
itself writes the structured memory. It sees the dialogue ONE TURN AT A TIME,
in order, and after each turn proposes memory updates as JSON. It never sees
the query, the rubric, or future turns while writing.

Division of labour (borrowed from the PaperPilot-Bench agent architecture):
the model proposes, code verifies. Every proposed item must carry an
`evidence` quote copied verbatim from the current turn. Code checks, per item:

  * schema: known section, required fields present and non-empty, no unknown
    fields, string values (numbers/booleans are coerced), length caps;
  * evidence: the quote really occurs in the current turn (normalised
    substring, at least two words) - the same verbatim-quote idea as the
    PaperPilot agent's verify.py;
  * no invented names/numbers (basic): every number and every capitalised
    proper-name token in the item's content fields must already occur in the
    dialogue up to and including the current turn, the speaker/session
    metadata, or the memory accepted so far.

Rejected items are sent back to the model ONCE for repair, with the rejection
reasons. Items still invalid after repair are dropped and recorded in the
trace; they never enter memory. Valid items are accepted immediately, so a
repair cannot lose them.

This verification is a screening step, not a proof of truth: it cannot catch
a wrong relation between words that all occur in the turn (e.g. swapping who
promised what). That limitation is stated in README.md section 11.

The final answer uses the SAME system prompt and MEMORY wrapper as every
other condition (memory_conditions.SYSTEM_PROMPT); only the memory content
differs, and it was written by the model instead of by hand.

No I/O of its own: the caller passes a `chat_fn(messages, max_tokens)` that
returns (content, usage_dict, finish_reason, latency_s) and may raise.
Standard library only.
"""
import copy
import json
import re

from memory_conditions import SYSTEM_PROMPT, approx_tokens, render_history, words

AGENT_MODE = "agent_memory"

SECTIONS = ["known_facts", "entities", "relationships", "commitments",
             "events", "known_unknowns", "timestamps"]

# section -> (required fields, optional fields). `evidence` is required on
# every item at proposal time and stripped before the item enters memory.
ITEM_SCHEMA = {
    "known_facts": (["subject", "attribute", "value"], ["time"]),
    "entities": (["name", "type"], ["description"]),
    "relationships": (["between", "status"], ["basis", "time"]),
    "commitments": (["by", "to", "action", "status"], ["deadline", "made_at", "progress"]),
    "events": (["event"], ["time"]),
    "known_unknowns": (["text"], []),
    "timestamps": (["label", "value"], []),
}
# Fields scanned for invented numbers / proper names. Labels the model is
# expected to invent (attribute, type, status, subject="player") are excluded.
CONTENT_FIELDS = {
    "known_facts": ["value"],
    "entities": ["name", "description"],
    "relationships": ["between", "basis"],
    "commitments": ["by", "to", "action", "deadline", "progress"],
    "events": ["event"],
    "known_unknowns": ["text"],
    "timestamps": ["value"],
}
MAX_FIELD_CHARS = 200
MAX_ITEMS_PER_SECTION = 10
MAX_ITEMS_PER_TURN = 20

WRITER_SYSTEM_PROMPT = (
    "You maintain the structured memory of a non-player character (NPC) in a fantasy game.\n"
    "You are shown the dialogue one turn at a time. After each turn, propose ONLY the memory "
    "updates that this turn justifies. You do not know what will be asked later.\n"
    "Rules:\n"
    "1. Reply with ONE JSON object and nothing else, of the form "
    '{"add": {"known_facts": [...], "entities": [...], "relationships": [...], '
    '"commitments": [...], "events": [...], "known_unknowns": [...], "timestamps": [...]}, '
    '"resolve_unknowns": ["..."]}. Omit sections with nothing to add. '
    'If the turn adds nothing, reply {"add": {}}.\n'
    "2. Every item MUST contain an \"evidence\" field: a quote copied verbatim from the current "
    "turn (at least two words). Items without a verbatim quote are rejected by code.\n"
    "3. Never invent names, places, dates, numbers, events or relationships. "
    "Record only what the turn says. If a value changed, add the new value with its time; "
    "do not delete the old one.\n"
    "4. Item fields: known_facts {subject, attribute, value, time}; entities {name, type, description}; "
    "relationships {between, status, basis, time}; commitments {by, to, action, status, deadline, made_at, progress} "
    "with status one of open/kept/broken; events {event, time}; known_unknowns {text}; timestamps {label, value}.\n"
    "5. Track promises: when a commitment is made, kept, broken or partly done, add a commitments item "
    "for it (same by/to/action) with the new status.\n"
    "6. Add a known_unknowns item ONLY when the turn itself raises a question that is left unanswered "
    "or explicitly says something is not known. When a later turn answers a recorded unknown, list its "
    "text (or a distinctive part of it) in resolve_unknowns.\n"
    "7. Keep values short. Prefer atomic facts over sentences."
)


def empty_memory():
    return {s: [] for s in SECTIONS}


# ------------------------------------------------------------------ text utils
def _norm(text):
    """Lowercase alphanumeric tokens joined by single spaces (quote matching)."""
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").lower()))


def _tokens(text):
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def _numbers(text):
    return re.findall(r"\d+(?:\.\d+)?", text or "")


def _proper_names(text):
    """Capitalised tokens that are not sentence-initial in `text` itself is hard
    to judge inside short field values, so: any capitalised token except the
    generic speaker labels. Checked against everything seen so far."""
    out = []
    for tok in re.findall(r"[A-Za-z][A-Za-z'\-]*", text or ""):
        if tok[0].isupper() and tok.lower() not in ("i", "player", "npc"):
            out.append(tok.lower())
    return out


def parse_proposal(raw):
    """Model reply -> proposal dict, or (None, reason). Tolerates code fences
    and <think> blocks; does not tolerate prose around the JSON."""
    txt = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.DOTALL | re.IGNORECASE).strip()
    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.IGNORECASE).strip()
    try:
        obj = json.loads(txt)
    except Exception as e:  # noqa
        return None, f"reply is not valid JSON ({type(e).__name__})"
    if not isinstance(obj, dict):
        return None, "reply JSON is not an object"
    if "add" not in obj and any(k in SECTIONS for k in obj):
        obj = {"add": obj}  # bare section dict: unambiguous, accept
    unknown = [k for k in obj if k not in ("add", "resolve_unknowns")]
    if unknown:
        return None, f"unknown top-level keys: {', '.join(sorted(unknown))}"
    if not isinstance(obj.get("add", {}), dict):
        return None, '"add" is not an object'
    bad_sections = [k for k in obj.get("add", {}) if k not in SECTIONS]
    if bad_sections:
        return None, f"unknown memory sections: {', '.join(sorted(bad_sections))}"
    ru = obj.get("resolve_unknowns", [])
    if not isinstance(ru, list) or not all(isinstance(x, str) for x in ru):
        return None, '"resolve_unknowns" is not a list of strings'
    return obj, ""


# ------------------------------------------------------------------ verification
def _coerce_item(section, item):
    """(clean_item_without_evidence, evidence, reason). reason '' means schema-ok."""
    if section == "known_unknowns" and isinstance(item, str):
        item = {"text": item}
    if not isinstance(item, dict):
        return None, "", "item is not an object"
    required, optional = ITEM_SCHEMA[section]
    allowed = set(required) | set(optional) | {"evidence"}
    extra = [k for k in item if k not in allowed]
    if extra:
        return None, "", f"unknown fields: {', '.join(sorted(extra))}"
    evidence = item.get("evidence")
    if not isinstance(evidence, str) or not evidence.strip():
        return None, "", "missing verbatim evidence quote"
    clean = {}
    for field in required + optional:
        if field not in item or item[field] is None:
            if field in required:
                return None, evidence, f"missing required field '{field}'"
            continue
        val = item[field]
        if isinstance(val, list):  # relationships.between may be a list of names
            if not val or not all(isinstance(x, (str, int, float)) for x in val):
                return None, evidence, f"field '{field}' is not a non-empty list of strings"
            val = " and ".join(str(x).strip() for x in val)
        elif isinstance(val, bool) or not isinstance(val, (str, int, float)):
            return None, evidence, f"field '{field}' is not a string"
        else:
            val = str(val).strip()
        if field in required and not val:
            return None, evidence, f"required field '{field}' is empty"
        if len(val) > MAX_FIELD_CHARS:
            return None, evidence, f"field '{field}' is longer than {MAX_FIELD_CHARS} characters"
        if val:
            clean[field] = val
    return clean, evidence, ""


def verify_item(section, item, turn_text, seen_text):
    """(clean_item, reason). Code-side check of one proposed item.

    turn_text: the current turn only (evidence must come from it).
    seen_text: dialogue + metadata up to and including this turn, plus the
    memory accepted so far (names/numbers must occur somewhere in it).
    """
    clean, evidence, reason = _coerce_item(section, item)
    if reason:
        return None, reason
    ev_norm = _norm(evidence)
    if len(ev_norm.split()) < 2:
        return None, "evidence quote has fewer than two words"
    if ev_norm not in _norm(turn_text):
        return None, "evidence quote does not occur verbatim in the current turn"
    seen_norm = " " + _norm(seen_text) + " "
    seen_numbers = set(_numbers(seen_text))
    for field in CONTENT_FIELDS[section]:
        val = clean.get(field, "")
        for n in _numbers(val):
            if n not in seen_numbers and n.rstrip("0").rstrip(".") not in seen_numbers:
                return None, f"number {n} in field '{field}' does not occur in the dialogue so far"
        for name in _proper_names(val):
            if f" {name} " not in seen_norm:
                return None, f"name '{name}' in field '{field}' does not occur in the dialogue so far"
    return clean, ""


def _key(section, item):
    if section == "known_facts":
        return (_norm(item.get("subject", "")), _norm(item.get("attribute", "")), _norm(item.get("value", "")))
    if section == "entities":
        return (_norm(item.get("name", "")),)
    if section == "relationships":
        return (_norm(item.get("between", "")),)
    if section == "commitments":
        return (_norm(item.get("by", "")), _norm(item.get("to", "")), _norm(item.get("action", "")))
    if section == "timestamps":
        return (_norm(item.get("label", "")),)
    if section == "known_unknowns":
        return (_norm(item.get("text", "")),)
    return tuple(sorted((k, _norm(v)) for k, v in item.items()))  # events: exact dedupe


# Sections where a re-proposal with the same key updates the stored item
# (commitment status changes, entity description, relationship status,
# timestamp value) instead of duplicating it. known_facts keep every value,
# so an old value remains available with its time.
_MERGE_SECTIONS = {"entities", "relationships", "commitments", "timestamps"}


def apply_item(memory, section, item):
    """Insert one verified item. Returns 'added' | 'updated' | 'duplicate'."""
    key = _key(section, item)
    for existing in memory[section]:
        if _key(section, existing) == key:
            if section in _MERGE_SECTIONS and existing != item:
                existing.update(item)
                return "updated"
            return "duplicate"
    memory[section].append(item)
    return "added"


def apply_proposal(memory, proposal, turn_text, seen_text):
    """Verify + apply one parsed proposal.

    Returns (accepted, rejected, resolved) where accepted/rejected are lists
    of {section, item, outcome|reason} and resolved is the list of
    known_unknowns texts removed. Memory is mutated with accepted items only.
    """
    accepted, rejected, resolved = [], [], []
    total = 0
    for section in SECTIONS:
        items = proposal.get("add", {}).get(section, [])
        if not isinstance(items, list):
            rejected.append({"section": section, "item": items, "reason": "section is not a list"})
            continue
        for item in items[:MAX_ITEMS_PER_SECTION]:
            total += 1
            if total > MAX_ITEMS_PER_TURN:
                rejected.append({"section": section, "item": item,
                                 "reason": f"more than {MAX_ITEMS_PER_TURN} items proposed in one turn"})
                continue
            clean, reason = verify_item(section, item, turn_text, seen_text)
            if reason:
                rejected.append({"section": section, "item": item, "reason": reason})
            else:
                outcome = apply_item(memory, section, clean)
                accepted.append({"section": section, "item": clean, "outcome": outcome})
        for item in items[MAX_ITEMS_PER_SECTION:]:
            rejected.append({"section": section, "item": item,
                             "reason": f"more than {MAX_ITEMS_PER_SECTION} items in section '{section}' in one turn"})
    for wanted in proposal.get("resolve_unknowns", []):
        w = _norm(wanted)
        hit = next((u for u in memory["known_unknowns"]
                    if w and (w in _norm(u["text"]) or _norm(u["text"]) in w)), None)
        if hit is not None:
            memory["known_unknowns"].remove(hit)
            resolved.append(hit["text"])
        else:
            rejected.append({"section": "known_unknowns", "item": {"resolve": wanted},
                             "reason": "resolve_unknowns entry matches no recorded unknown"})
    return accepted, rejected, resolved


# ------------------------------------------------------------------ rendering
def render_memory(memory, ablate_unknowns=False):
    """Same rendering as the hand-authored structured condition."""
    obj = copy.deepcopy(memory)
    if ablate_unknowns:
        obj["known_unknowns"] = []
    obj["known_unknowns"] = [u["text"] if isinstance(u, dict) else u for u in obj["known_unknowns"]]
    lines = [f'  "{k}": {json.dumps(v, ensure_ascii=False)}' for k, v in obj.items()]
    return "{\n" + ",\n".join(lines) + "\n}"


def build_answer_messages(case, memory, ablate_unknowns=False):
    """Final-answer prompt: identical wrapper to every other condition."""
    mem = render_memory(memory, ablate_unknowns)
    user = (f"MEMORY (everything you remember about this player):\n{mem}\n\n"
            f"PLAYER: {case['query']}")
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def memory_stats_agent(case, memory, ablate_unknowns=False):
    block = render_memory(memory, ablate_unknowns)
    hw = words(render_history(case))
    return {
        "memory_words": words(block),
        "memory_tokens_est": approx_tokens(block),
        "history_words": hw,
        "compression_ratio": round(words(block) / hw, 4) if hw else "",
    }


# ------------------------------------------------------------------ writer loop
def writer_messages(case, memory, turn, index, total_turns):
    user = (
        f"Current memory:\n{render_memory(memory)}\n\n"
        f"New dialogue turn {index} of {total_turns} "
        f"[Session {turn['session']} - {turn['time']}]\n"
        f"{turn['speaker']}: {turn['text']}\n\n"
        "Propose the memory updates justified by this turn only, as one JSON object."
    )
    return [{"role": "system", "content": WRITER_SYSTEM_PROMPT},
            {"role": "user", "content": user}]


def repair_messages(case, memory, turn, rejected, parse_reason=""):
    if parse_reason:
        problem = f"Your reply was rejected by code: {parse_reason}."
        detail = ""
    else:
        problem = "Code rejected these proposed items:"
        detail = "\n" + json.dumps(
            [{"section": r["section"], "item": r["item"], "reason": r["reason"]} for r in rejected],
            ensure_ascii=False, indent=1)
    user = (
        f"Current memory:\n{render_memory(memory)}\n\n"
        f"Dialogue turn [Session {turn['session']} - {turn['time']}]\n"
        f"{turn['speaker']}: {turn['text']}\n\n"
        f"{problem}{detail}\n\n"
        "Reply with ONE corrected JSON object in the same format, containing only corrected "
        "versions of the rejected items (drop any item the turn does not justify). "
        "Every evidence quote must be copied verbatim from the turn above. "
        'If nothing can be corrected, reply {"add": {}}.'
    )
    return [{"role": "system", "content": WRITER_SYSTEM_PROMPT},
            {"role": "user", "content": user}]


def build_agent_memory(case, chat_fn, max_tokens=1024):
    """Run the writer loop over case['history'], one turn at a time.

    chat_fn(messages, max_tokens) -> (content, usage, finish_reason, latency_s);
    exceptions propagate to the caller (the runner records them per case).
    Returns (memory, trace). The trace is JSON-serialisable and records every
    proposal outcome, so a run can be audited without re-running the model.
    """
    memory = empty_memory()
    trace = {"case_id": case["id"], "turns": [], "model_calls": 0,
             "prompt_tokens": 0, "completion_tokens": 0, "latency_s": 0.0,
             "accepted": 0, "rejected": 0, "repairs": 0, "repair_accepted": 0}
    seen_parts = [case.get("npc_name", "")]
    history = case["history"]

    def call(messages):
        content, usage, _finish, latency = chat_fn(messages, max_tokens)
        trace["model_calls"] += 1
        trace["prompt_tokens"] += int((usage or {}).get("prompt_tokens") or 0)
        trace["completion_tokens"] += int((usage or {}).get("completion_tokens") or 0)
        trace["latency_s"] += float(latency or 0.0)
        return content

    for i, turn in enumerate(history, 1):
        seen_parts.append(f"Session {turn['session']} {turn['time']} {turn['speaker']}: {turn['text']}")
        seen_text = "\n".join(seen_parts) + "\n" + render_memory(memory)
        turn_trace = {"turn": i, "speaker": turn["speaker"], "accepted": [],
                      "rejected": [], "resolved_unknowns": [], "repair": None}

        raw = call(writer_messages(case, memory, turn, i, len(history)))
        proposal, parse_reason = parse_proposal(raw)
        if proposal is None:
            rejected = [{"section": "", "item": raw[:500], "reason": parse_reason}]
            accepted, resolved = [], []
        else:
            accepted, rejected, resolved = apply_proposal(memory, proposal, turn["text"], seen_text)
        turn_trace["accepted"].extend(accepted)
        turn_trace["resolved_unknowns"].extend(resolved)

        if rejected:  # exactly one repair attempt, as in the PaperPilot agent
            trace["repairs"] += 1
            raw2 = call(repair_messages(case, memory, turn, rejected, parse_reason))
            proposal2, parse_reason2 = parse_proposal(raw2)
            if proposal2 is None:
                still = [{"section": "", "item": raw2[:500], "reason": parse_reason2}]
                acc2, res2 = [], []
            else:
                seen_text2 = "\n".join(seen_parts) + "\n" + render_memory(memory)
                acc2, still, res2 = apply_proposal(memory, proposal2, turn["text"], seen_text2)
            turn_trace["repair"] = {"rejected_before": rejected, "accepted": acc2,
                                    "still_rejected": still}
            turn_trace["accepted"].extend(acc2)
            turn_trace["resolved_unknowns"].extend(res2)
            trace["repair_accepted"] += len(acc2)
            rejected = still
        turn_trace["rejected"] = rejected
        trace["accepted"] += len(turn_trace["accepted"])
        trace["rejected"] += len(rejected)
        trace["turns"].append(turn_trace)

    trace["latency_s"] = round(trace["latency_s"], 3)
    trace["memory"] = copy.deepcopy(memory)
    return memory, trace

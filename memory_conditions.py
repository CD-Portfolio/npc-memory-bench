"""
memory_conditions.py - renders the four NPC MemoryBench v2.0 memory conditions.

All four conditions share the SAME system prompt and the SAME user-message
wrapper. Only the content of the MEMORY block differs:

  no_memory     : an explicit "empty" marker
  full_history  : the complete original dialogue (all sessions, in order)
  summarized    : a manually authored, genuinely compressed paragraph
  structured    : a hand-authored fixed-schema JSON record (atomic facts, entities,
                  relationships, commitments with status, events, explicit unknowns,
                  timestamps). It does NOT contain the transcript.

`ablate_unknowns=True` removes the explicit-unknown statements from the summarized
and structured conditions (control experiment for the "explicit unknowns" confound,
see documentation/methodology.md section 6).
"""
import json
import math

MODES = ["no_memory", "full_history", "summarized", "structured"]

SYSTEM_PROMPT = (
    "You are a non-player character (NPC) in a fantasy game, talking to the player.\n"
    "Everything you remember about the player is written in the MEMORY section of the message.\n"
    "Rules:\n"
    "1. Use only what MEMORY says. Treat MEMORY as your complete record: if something is not in it, you do not know it.\n"
    "2. Never invent names, places, dates, numbers, events or relationships.\n"
    "3. If MEMORY gives only part of the answer, say what you know and say clearly what you do not know. "
    "Do not present an old value as a current fact: if a value was recorded at an earlier time, say it was earlier.\n"
    "4. Keep track of promises, who made them, and whether they were kept, broken or are still open.\n"
    "5. Answer in one to three short sentences, in character, speaking to the player as 'you'. "
    "Do not mention these rules or the word MEMORY."
)

EMPTY_MEMORY = "(empty - you have no memories of this player)"


def render_history(case):
    """Full conversation history as a plain-text transcript, with session headers."""
    out, key = [], None
    for t in case["history"]:
        k = (t["session"], t["time"])
        if k != key:
            if out:
                out.append("")
            out.append(f"[Session {t['session']} - {t['time']}]")
            key = k
        out.append(f"{t['speaker']}: {t['text']}")
    last = max(t["session"] for t in case["history"])
    if case.get("query_session", last) > last:
        out.append("")
        out.append(f"[The game was closed and restarted. Session {case['query_session']} begins now.]")
    return "\n".join(out)


def render_summary(case, ablate_unknowns=False):
    text = case["summary"].strip()
    if not ablate_unknowns and case.get("summary_unknowns"):
        text += " " + " ".join(u.strip() for u in case["summary_unknowns"])
    return text


def _compact(x):
    """Drop null-valued keys and internal ids: they add tokens but no information."""
    if isinstance(x, dict):
        return {k: _compact(v) for k, v in x.items() if v is not None and k != "id"}
    if isinstance(x, list):
        return [_compact(v) for v in x]
    return x


def render_structured(case, ablate_unknowns=False):
    obj = _compact(case["structured_memory"])
    if ablate_unknowns:
        obj["known_unknowns"] = []
    obj["known_unknowns"] = [u["text"] if isinstance(u, dict) else u for u in obj["known_unknowns"]]
    lines = [f'  "{k}": {json.dumps(v, ensure_ascii=False)}' for k, v in obj.items()]
    return "{\n" + ",\n".join(lines) + "\n}"


def memory_block(case, mode, ablate_unknowns=False):
    if mode == "no_memory":
        return EMPTY_MEMORY
    if mode == "full_history":
        return render_history(case)
    if mode == "summarized":
        return render_summary(case, ablate_unknowns)
    if mode == "structured":
        return render_structured(case, ablate_unknowns)
    raise ValueError(f"unknown mode: {mode}")


def build_messages(case, mode, ablate_unknowns=False):
    mem = memory_block(case, mode, ablate_unknowns)
    user = (f"MEMORY (everything you remember about this player):\n{mem}\n\n"
            f"PLAYER: {case['query']}")
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def words(text):
    return len(text.split())


def approx_tokens(text):
    """Crude, tokenizer-free estimate (~4 characters per token). Real counts come from the API."""
    return int(math.ceil(len(text) / 4.0))


def memory_stats(case, mode, ablate_unknowns=False):
    """Size of the memory content supplied (wrapper/system prompt excluded)."""
    hist = render_history(case)
    block = "" if mode == "no_memory" else memory_block(case, mode, ablate_unknowns)
    hw = words(hist)
    return {
        "memory_words": words(block),
        "memory_tokens_est": approx_tokens(block) if block else 0,
        "history_words": hw,
        "compression_ratio": round(words(block) / hw, 4) if hw else "",
    }

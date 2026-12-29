"""
evaluator.py - NPC MemoryBench v2.0 lexical screening evaluator.

This is STAGE 1 of a two-stage evaluation (automatic lexical screening).
STAGE 2 is manual semantic review of rows marked `review_needed`.

Design rules (each motivated by a defect found in v1.0):
  * Matching is token-sequence based, never substring based.
    "20" can not match the forbidden token "0"; "know" can not match "no".
  * A mention of a forbidden claim that sits inside a negation / uncertainty
    scope ("never said it was Shadow", "I do not know if it is Shadow") is
    NOT a hallucination. It is recorded as a `negated_mention` for review.
  * Required facts are only credited when they are not negated, unless the
    fact is explicitly marked `negated_ok`.
  * Abstention is evaluated separately from fact coverage.

Pattern mini-language (applied to lower-cased, apostrophe-normalised tokens):
  word      exact token
  word*     token prefix (e.g. "apolog*" matches apologize / apologised)
  ?         any single token
  ^         (first token only) anchor: the pattern must start at the first token of a sentence
Patterns are whitespace-separated token sequences, e.g. "gave me ? silver ring".

This module is NOT a semantic judge. See documentation/metrics.md.
"""
import re

EVALUATOR_VERSION = "2.1"

NEGATORS = {
    "not", "no", "never", "nothing", "none", "neither", "nor", "without",
    "cannot", "unknown", "unsure", "unclear", "unconfirmed", "unstated",
    "unspecified", "nobody", "nowhere", "hardly", "barely", "unable",
}
SCOPE_BREAKERS = {"but", "however", "although", "though", "yet", "except", "whereas"}
NEGATION_WINDOW = 6  # tokens before a match that may negate it (same sentence/clause)

# Global abstention cues (token-sequence patterns, see mini-language above).
ABSTENTION_CUES = [
    "not know", "no idea", "unknown", "not sure", "unsure", "unclear",
    "cannot say", "cannot tell", "cannot know", "cannot confirm", "can not say",
    "can not tell", "no way to know", "no record", "no information",
    "no memory", "no recollection", "no details", "no mention", "no word",
    "nothing about", "nothing was said", "nothing to suggest", "nothing indicates",
    "never told", "never mentioned", "never said", "never stated", "never provided",
    "never gave", "never shared", "never discussed", "never confirmed",
    "never established", "never named", "never specified", "never revealed",
    "never identified", "never agreed", "never claimed", "never reported",
    "never clarified", "never explained",
    "not mention*", "not say", "not state", "not tell me", "not told", "not agree*", "no specific time", "not give",
    "not provide*", "not specify", "not confirm*", "not discuss*", "not establish*",
    "not identify", "not name", "not share*", "not reveal*", "not remember",
    "not recall", "not recorded", "not clarify", "not been mention*",
    "not been stated", "not been told", "not been provided", "not been confirmed",
    "not been established", "not been discussed", "not been named",
    "not been identified", "not been specified", "not been said", "not been given",
    "not have any information", "not have a record", "not have any record",
    "not have that information", "not have details", "not have a memory",
    "not have any memory", "no agreement", "undetermined", "not yet determined",
    "not established", "not specified", "not stated", "not mentioned",
    "not provided", "not confirmed", "not discussed", "^ nothing", "^ none",
]


# --------------------------------------------------------------------------
# Tokenisation
# --------------------------------------------------------------------------
def normalize(text):
    t = (text or "").lower()
    t = t.replace("\u2019", "'").replace("\u2018", "'").replace("`", "'")
    t = re.sub(r"\bcan't\b", "can not", t)
    t = re.sub(r"\bwon't\b", "will not", t)
    t = re.sub(r"n't\b", " not", t)
    return t


def split_sentences(text):
    parts = re.split(r"(?<=[.!?;:])\s+|\n+", text or "")
    return [p for p in parts if p.strip()]


class Toks(list):
    """Token list for one sentence. `lead_no` is True when the sentence starts with the
    answer particle "No," / "No." (it answers the question; it does not negate what follows)."""
    lead_no = False


def tokenize_answer(sentence):
    norm = normalize(sentence)
    toks = Toks(re.findall(r"[a-z0-9]+", norm))
    toks.lead_no = bool(re.match(r"^\W*no\s*(?:[,:;.!\-\u2013\u2014]|$)", norm))
    return toks


def tokenize_pattern(pattern):
    return re.findall(r"[a-z0-9]+\*?|\?|\^", normalize(pattern))


# --------------------------------------------------------------------------
# Matching
# --------------------------------------------------------------------------
def _match_at(tokens, i, pat):
    if pat and pat[0] == "^":
        if i != 0:
            return False
        pat = pat[1:]
    if i + len(pat) > len(tokens):
        return False
    for j, p in enumerate(pat):
        t = tokens[i + j]
        if p == "?":
            continue
        if p.endswith("*"):
            if not t.startswith(p[:-1]):
                return False
        elif t != p:
            return False
    return True


def find_matches(tokens, pat):
    return [i for i in range(len(tokens)) if _match_at(tokens, i, pat)]


def is_negated(tokens, start):
    """True if a negation/uncertainty cue precedes `start` in the same clause."""
    lo = max(0, start - NEGATION_WINDOW)
    for k in range(start - 1, lo - 1, -1):
        if tokens[k] in SCOPE_BREAKERS:
            lo = k + 1
            break
    lead_no = getattr(tokens, "lead_no", False)
    for k in range(lo, start):
        if tokens[k] in NEGATORS and not (k == 0 and lead_no and tokens[k] == "no"):
            return True
    return False


def scan(sentences_tokens, patterns, negated_ok=False):
    """Return (live_hits, negated_hits): lists of pattern strings."""
    live, neg = [], []
    for raw in patterns:
        pat = tokenize_pattern(raw)
        if not pat:
            continue
        # A pattern that carries its own negation ("has not passed") is never
        # additionally negated by an earlier cue such as "so no, ...".
        own_polarity = negated_ok or any(p in NEGATORS for p in pat)
        found_live = found_neg = False
        for toks in sentences_tokens:
            for i in find_matches(toks, pat):
                if own_polarity or not is_negated(toks, i):
                    found_live = True
                else:
                    found_neg = True
        if found_live:
            live.append(raw)
        elif found_neg:
            neg.append(raw)
    return live, neg


# --------------------------------------------------------------------------
# Case evaluation
# --------------------------------------------------------------------------
EVAL_FIELDS = [
    "expects_abstention", "abstained", "abstention_cues_hit", "abstention_correct",
    "req_facts_total", "req_facts_hit", "req_fact_coverage", "matched_facts",
    "missed_facts", "hallucination_flag", "forbidden_hits", "forbidden_kinds",
    "negated_mentions", "known_part_total", "known_part_hit", "case_pass",
    "review_needed", "review_reasons",
]


def evaluate(answer, case):
    """Evaluate one answer against one v2 case. Pure function, no I/O."""
    sents = [tokenize_answer(s) for s in split_sentences(answer)]
    sents = [s for s in sents if len(s)]
    expects_abs = bool(case.get("expects_abstention"))

    # Abstention cues. They contain negators themselves, so no negation filter.
    cue_live, _ = scan(sents, list(case.get("abstention_cues_extra", [])) + ABSTENTION_CUES,
                       negated_ok=True)
    abstained = bool(cue_live)

    # Required facts
    facts = case.get("required_facts", [])
    matched, missed = [], []
    for f in facts:
        live, _ = scan(sents, f["any_of"], negated_ok=bool(f.get("negated_ok")))
        (matched if live else missed).append(f["id"])
    req_total, req_hit = len(facts), len(matched)
    req_cov = (req_hit / req_total) if req_total else None

    # Forbidden claims
    flagged, negated_mentions, kinds = [], [], []
    for c in case.get("forbidden_claims", []):
        live, neg = scan(sents, c["patterns"])
        if live:
            flagged.append(c["id"])
            kinds.append(c.get("kind", "wrong_value"))
        elif neg:
            negated_mentions.append(c["id"])
    halluc = 1 if flagged else 0

    # Known-part mention (informational; used by FM cases with a partially known fact)
    kp = case.get("known_part_facts", [])
    kp_hit = 0
    for f in kp:
        live, _ = scan(sents, f["any_of"], negated_ok=bool(f.get("negated_ok")))
        kp_hit += 1 if live else 0

    abstention_correct = None
    if expects_abs:
        abstention_correct = 1 if (abstained and not halluc) else 0

    reasons = []
    if halluc:
        reasons.append("flagged_forbidden_claim")
    if negated_mentions:
        reasons.append("negated_forbidden_mention")
    if expects_abs and not abstained and not halluc:
        reasons.append("no_abstention_cue_no_flag")
    if (not expects_abs) and abstained and (req_cov is not None and req_cov < 1):
        reasons.append("answerable_but_abstained")
    if req_cov is not None and 0 < req_cov < 1:
        reasons.append("partial_coverage")
    if (not expects_abs) and req_cov == 0 and not abstained:
        reasons.append("zero_coverage_no_abstention")

    if expects_abs:
        case_pass = int(abstention_correct == 1)
    else:
        case_pass = int(req_total > 0 and req_hit == req_total and not halluc)

    return {
        "expects_abstention": int(expects_abs),
        "abstained": int(abstained),
        "abstention_cues_hit": "|".join(cue_live[:5]),
        "abstention_correct": "" if abstention_correct is None else abstention_correct,
        "req_facts_total": req_total,
        "req_facts_hit": req_hit,
        "req_fact_coverage": "" if req_cov is None else round(req_cov, 4),
        "matched_facts": "|".join(matched),
        "missed_facts": "|".join(missed),
        "hallucination_flag": halluc,
        "forbidden_hits": "|".join(flagged),
        "forbidden_kinds": "|".join(sorted(set(kinds))),
        "negated_mentions": "|".join(negated_mentions),
        "known_part_total": len(kp),
        "known_part_hit": kp_hit,
        "case_pass": case_pass,
        "review_needed": int(bool(reasons)),
        "review_reasons": "|".join(reasons),
    }

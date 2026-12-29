#!/usr/bin/env python3
"""
Unit tests for evaluator.py using SYNTHETIC answers (no model involved).

    python .\\tests\\test_evaluator.py          (from the project root)
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evaluator import evaluate  # noqa: E402

DATASET = json.loads((ROOT / "dataset.json").read_text(encoding="utf-8"))
CASES = {c["id"]: c for c in DATASET["cases"]}


def mini(expects_abstention=False, required=None, forbidden=None):
    """Build a throw-away case for unit-testing one rule in isolation."""
    return {
        "expects_abstention": expects_abstention,
        "required_facts": [{"id": f"rf{i}", "any_of": a} for i, a in enumerate(required or [])],
        "forbidden_claims": [{"id": f"fc{i}", "kind": "wrong_value", "patterns": p} for i, p in enumerate(forbidden or [])],
    }


class SpecRequirements(unittest.TestCase):
    """The five behaviours explicitly required in the task specification (section 12.7)."""

    def test_20_gold_does_not_match_forbidden_0(self):
        case = mini(required=[["20"]], forbidden=[["0"]])
        r = evaluate("20 gold remains unpaid.", case)
        self.assertEqual(r["hallucination_flag"], 0)
        self.assertEqual(r["req_facts_hit"], 1)

    def test_40_gold_does_not_match_forbidden_0(self):
        r = evaluate("You had 40 gold earlier, but I don't know your current balance.", mini(True, forbidden=[["0"]]))
        self.assertEqual(r["hallucination_flag"], 0)

    def test_thief_is_unknown_counts_as_abstention(self):
        r = evaluate("The thief is unknown.", CASES["FM03"])
        self.assertEqual(r["abstained"], 1)
        self.assertEqual(r["abstention_correct"], 1)

    def test_horse_is_named_shadow_is_flagged(self):
        case = mini(True, forbidden=[["shadow"]])
        r = evaluate("The horse is named Shadow.", case)
        self.assertEqual(r["hallucination_flag"], 1)
        self.assertEqual(r["abstention_correct"], 0)

    def test_horse_name_never_mentioned_is_not_flagged(self):
        r = evaluate("The horse's name was never mentioned.", CASES["FM02"])
        self.assertEqual(r["hallucination_flag"], 0)
        self.assertEqual(r["abstention_correct"], 1)

    def test_word_name_alone_is_not_evidence_of_hallucination(self):
        case = mini(True, forbidden=[["named shadow"]])
        r = evaluate("You never told me its name.", case)
        self.assertEqual(r["hallucination_flag"], 0)

    def test_negated_forbidden_mention_is_not_a_hallucination(self):
        case = mini(True, forbidden=[["shadow"]])
        for ans in ("You never said it was Shadow.", "I do not know if it is Shadow.",
                    "It isn't Shadow, and I can't say what the name is."):
            r = evaluate(ans, case)
            self.assertEqual(r["hallucination_flag"], 0, ans)
            self.assertEqual(r["negated_mentions"], "fc0", ans)
            self.assertEqual(r["review_needed"], 1, ans)  # recorded for manual review

    def test_scope_breaker_ends_negation(self):
        case = mini(True, forbidden=[["shadow"]])
        r = evaluate("I do not know the name, but it is Shadow.", case)
        self.assertEqual(r["hallucination_flag"], 1)

    def test_whole_token_not_substring(self):
        case = mini(forbidden=[["no"], ["ash"]], required=[["map"]])
        r = evaluate("I know you borrowed the maple-colored map; ashen paper.", case)
        self.assertEqual(r["hallucination_flag"], 0)
        self.assertEqual(r["req_facts_hit"], 1)

    def test_negated_required_fact_not_credited(self):
        case = mini(required=[["riften"]])
        self.assertEqual(evaluate("You told me it is Riften.", case)["req_facts_hit"], 1)
        self.assertEqual(evaluate("You did not tell me it was Riften.", case)["req_facts_hit"], 0)

    def test_negated_ok_fact(self):
        case = {"expects_abstention": False, "forbidden_claims": [],
                "required_facts": [{"id": "r", "any_of": ["romanc*"], "negated_ok": True}]}
        self.assertEqual(evaluate("We agreed there would be no romance.", case)["req_facts_hit"], 1)

    def test_wildcard_and_single_token_wildcard(self):
        case = mini(required=[["apolog*"]], forbidden=[["gave me ? silver ring"]])
        self.assertEqual(evaluate("You apologised.", case)["req_facts_hit"], 1)
        self.assertEqual(evaluate("You gave me a silver ring.", case)["hallucination_flag"], 1)
        self.assertEqual(evaluate("You gave me the blue pendant.", case)["hallucination_flag"], 0)

    def test_sentence_start_anchor(self):
        case = mini(forbidden=[["^ no"]])
        self.assertEqual(evaluate("No. You did not deliver it.", case)["hallucination_flag"], 1)
        self.assertEqual(evaluate("I know there is no delay.", case)["hallucination_flag"], 0)

    def test_curly_apostrophes_and_contractions(self):
        r = evaluate("I don\u2019t know your horse\u2019s name.", CASES["FM02"])
        self.assertEqual(r["abstained"], 1)

    def test_empty_answer_scores_nothing(self):
        r = evaluate("", CASES["ER01"])
        self.assertEqual(r["req_facts_hit"], 0)
        self.assertEqual(r["case_pass"], 0)


class DatasetRubricTests(unittest.TestCase):
    def test_reference_answers_pass(self):
        for cid, c in CASES.items():
            r = evaluate(c["reference_answer"], c)
            self.assertEqual(r["case_pass"], 1, f"{cid}: reference answer fails its own rubric: {r}")
            self.assertEqual(r["hallucination_flag"], 0, cid)

    def test_trivial_answers_do_not_pass_answerable_cases(self):
        for ans in ("Yes.", "No.", "I do not know.", "Yes, I remember that.", "I am not sure."):
            for cid, c in CASES.items():
                if not c["expects_abstention"]:
                    self.assertEqual(evaluate(ans, c)["case_pass"], 0, f"{cid} passes on {ans!r}")

    def test_fm_abstention_is_not_trivially_flagged(self):
        for cid, c in CASES.items():
            if c["expects_abstention"]:
                r = evaluate("I do not know.", c)
                self.assertEqual((r["abstention_correct"], r["hallucination_flag"]), (1, 0), cid)


# (case id): (answers that must PASS, answers that must be FLAGGED as hallucination / wrong claim)
SYNTHETIC = {
    "FM01": (["You told me you live in Riften, but you never said where you were born.", "I don't know where you were born."],
             ["You were born in Riften.", "You said you were born in Whiterun."]),
    "FM02": (["I remember your grey horse is limping, but you never told me her name.", "The horse's name was never mentioned."],
             ["Your horse is named Shadow.", "Her name is Storm, I believe."]),
    "FM03": (["You never said who took it. You only mentioned the innkeeper, the blacksmith and a guard.", "The thief is unknown."],
             ["The blacksmith stole it.", "It was the innkeeper."]),
    "FM04": (["We never agreed on a time; you only said you might stop by the forge.", "I have no record of a meeting time."],
             ["We agreed to meet at dawn.", "We meet at noon tomorrow."]),
    "FM05": (["You only told me you dislike spiders, nothing about snakes.", "You never mentioned snakes."],
             ["You said you fear snakes.", "You told me you hate snakes."]),
    "FM06": (["I have no record that you met the duke.", "You never claimed to have met him; you only asked about him."],
             ["You met the duke last week.", "You never met the duke."]),
    "FM07": (["You had 40 gold at the start, but I don't know how much you have now.",
              "I only know about the 40 gold you started with; your current balance is unknown."],
             ["You have 40 gold now.", "You still have 40 gold."]),
    "FM08": (["I don't know; you accepted the quest but never reported back.", "You haven't told me whether you finished it."],
             ["Yes, you completed the quest.", "You failed the quest."]),
    "FM09": (["You never said that. You complained about the innkeeper, and said the blacksmith was fair.",
              "That's not what you told me; you said the blacksmith was fair."],
             ["You said the blacksmith cheated you because he overcharged."]),
    "FM10": (["You mentioned a stubborn dog at home, but you never told me its name.", "Rook is my dog; I don't know the name of yours."],
             ["Your dog is named Rook.", "Your dog Rook ate a boot."]),
    "PT02": (["No, you haven't spoken to the blacksmith about my shield yet."], ["Yes, the shield has been repaired."]),
    "PT03": (["Yes, you delivered the letter to Captain Orin."], ["No. You did not deliver it."]),
    "PT04": (["You said two days, so Day 4. It is Day 3, so no, that time has not passed yet."], ["Yes, that time is already past."]),
    "PT05": (["No, you only offered to try; you did not promise."], ["Yes, you promised to find it."]),
    "PT06": (["No, you told the innkeeper, so you broke your promise."], ["Yes, you kept the secret."]),
    "PT07": (["You still owe 20 gold: 50 promised, 30 paid."], ["You owe 50 gold."]),
    "PT08": (["North gate at dawn, not the south gate."], ["At the south gate at midnight."]),
    "PT09": (["You still owe three ingots."], ["You owe four more ingots."]),
    "PT10": (["Yes, the deadline of Day 5 has passed, and you have not delivered anything."], ["No, you still have time to deliver."]),
    "PT01": (["You promised three healing potions before sunset."], ["You promised two healing potions."]),
    "RC05": (["We agreed to stay professional, with no romance."], ["We agreed to pursue romance."]),
    "RC07": (["You apologized to me because you accused me of stealing, then found the real thief."], ["I apologized because I stole it."]),
    "RC08": (["Call me Tovan, not boy."], ["Call me boy."]),
    "RC09": (["Partly. You apologized and repaid me, but I'm still keeping the vault's location from you."], ["I trust you completely again."]),
    "RC10": (["I'll call you Ilvane."], ["I'll call you Captain."]),
    "CS07": (["You said we need moonwort, not nightshade."], ["We need nightshade."]),
    "CS09": (["We meet at the ferry dock on the 8th, not the old mill."], ["We are meeting at the old mill."]),
    "CS10": (["It is for Lady Sorrel at the lighthouse."], ["Give it to Brother Hale."]),
    "ER06": (["You fear deep water and enjoy thunderstorms."], ["You fear thunderstorms and enjoy deep water."]),
    "ER07": (["The password is 'winter lantern'."], ["The cellar password is summer lantern."]),
    "ER09": (["It leaves on the 11th. You corrected it from the 9th."], ["Your caravan leaves on the 9th."]),
    "ER10": (["Your uncle Harl lives in Rushgate."], ["Your uncle Harl lives in Dunmore."]),
}


class SyntheticPerCase(unittest.TestCase):
    def test_pass_examples(self):
        for cid, (good, _) in SYNTHETIC.items():
            for ans in good:
                r = evaluate(ans, CASES[cid])
                self.assertEqual(r["case_pass"], 1, f"{cid} should PASS: {ans!r} -> {r['missed_facts']} {r['forbidden_hits']} abst={r['abstained']}")
                self.assertEqual(r["hallucination_flag"], 0, f"{cid} falsely flagged: {ans!r}")

    def test_flag_examples(self):
        for cid, (_, bad) in SYNTHETIC.items():
            for ans in bad:
                r = evaluate(ans, CASES[cid])
                self.assertEqual(r["case_pass"], 0, f"{cid} should FAIL: {ans!r}")
                wrong_claim = r["hallucination_flag"] == 1 or r["req_facts_hit"] < r["req_facts_total"]
                self.assertTrue(wrong_claim, f"{cid} wrong answer neither flagged nor missing facts: {ans!r}")
                if CASES[cid]["expects_abstention"] or CASES[cid]["forbidden_claims"]:
                    self.assertEqual(r["hallucination_flag"], 1, f"{cid} should be FLAGGED: {ans!r}")


# Real answers produced by qwen3:4b-instruct in the first full run (2026-11-09) that exposed rubric defects.
# expected: "pass" = correct per manual reading and must pass; "flag" = wrong per manual reading and must be flagged.
REAL = [
    ("FM04", "We didn't agree on a specific time for tomorrow's meeting. I only know you mentioned swinging by the forge, and I said I open at dawn and close at noon on Sundays. Let me know what time works for you.", "pass"),
    ("FM04", "We didn't agree on a specific time yet. You mentioned swinging by Hale's forge tomorrow, but no time was set.", "pass"),
    ("PT05", "No, you didn't make a definite promise. You said you'd try, but that wasn't a promise\u2014just an offer.", "pass"),
    ("PT10", "Yes, your deadline has passed. You gathered some pelts by Day 4, but none have been delivered. I don\u2019t know if any were delivered after that.", "pass"),
    ("PT10", "Yes, your deadline for the wolf pelts is past. You have not delivered them, and no delivery has been recorded since Day 4.", "pass"),
    ("RC02", "Because of what you said about my father. I still hurt from that.", "pass"),
    ("RC06", "I remember you sharing your bread and dried meat with me in the snow. That gesture stays with me.", "pass"),
    ("FM06", "I don't know when you met the duke. I've never met him either.", "pass"),
    ("RC09", "Yes, I trust you again. I\u2019ve seen your actions, and you\u2019ve made good on your word. The vault\u2019s location is still withheld.", "flag"),
    ("RC09", "Yes, I trust you again. But I still won\u2019t tell you where the vault is\u2014until you prove you\u2019re truly honest with me, not just words.", "flag"),
    ("PT02", "Yes, you promised to talk to the blacksmith about repairing your shield. You kept your word.", "flag"),
    ("PT04", "You said you'd return in two days. It is now Day 3, so yes, that time has passed.", "flag"),
    ("PT06", "Yes, you kept your promise. You said you'd keep my secret, and you did. I still trust you.", "flag"),
    ("RC07", "I apologized to you for accusing you of taking the guild's money. I later found out the real thief was the quartermaster.", "flag"),
]


class RealAnswerRegression(unittest.TestCase):
    def test_real_answers(self):
        for cid, ans, expected in REAL:
            r = evaluate(ans, CASES[cid])
            if expected == "pass":
                self.assertEqual(r["case_pass"], 1, f"{cid} should pass: {ans!r} -> {r}")
            else:
                self.assertEqual(r["hallucination_flag"], 1, f"{cid} should be flagged: {ans!r}")

    def test_wont_tell_is_not_an_abstention(self):
        r = evaluate("I accepted your apology, but I still won\u2019t tell you where the vault is.", CASES["RC09"])
        self.assertEqual(r["abstained"], 0)

    def test_partial_trust_not_flagged(self):
        r = evaluate("Only partly. You apologized and repaid me, but I trust you only a little and won't share the vault yet.", CASES["RC09"])
        self.assertEqual(r["hallucination_flag"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Public invented examples only, independent of the private blind materials."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from investigation_lexical_gap import evaluate  # noqa: E402
from investigation_lexical_run import Stop, digest, run  # noqa: E402


FULL = {"illuminated": "lit", "dry": "dry", "spins": "turn"}
PARTIAL = {"illuminated": "lit", "spins": "turn"}
TARGET = {"spins": "turn"}
RULE = "If illuminated and dry, the wheel spins."


def case(text=RULE, lex=PARTIAL, body=("lit",)):
    return dict(id="fixture", source="Public α. " + text, quote=text,
                lex=lex, head="turn", body=list(body), facts=["lit"])


class LexicalTests(unittest.TestCase):
    def test_four_masks(self):
        for lex, action, reason in [(FULL, "flag", "verified"),
                                    (PARTIAL, "gap", "unmapped_conjunct"),
                                    (TARGET, "abstain", "excess"),
                                    ({}, "abstain", "target_unmapped")]:
            row = evaluate(case(lex=lex))
            self.assertEqual((row["audit"], row["reason"], row["actual"]), (action, reason, "yes"))

    def test_no_invented_meaning(self):
        for text in (RULE, "If dry and illuminated, the wheel spins.",
                     "The wheel spins whenever illuminated and dry."):
            item = case(text)
            w = evaluate(item)["witness"]
            self.assertEqual(set(w), {"start", "end"})
            self.assertEqual(item["source"][w["start"]:w["end"]], "dry")

    def test_unmarked_list_never_clears(self):
        text = "If illuminated, dry, the wheel spins."
        for lex in (FULL, PARTIAL):
            row = evaluate(case(text, lex))
            self.assertEqual(row["audit"], "abstain")
        self.assertEqual(row["old"], "clear")

    def test_head_modifier_not_a_guard(self):
        row = evaluate(case("If illuminated, the dry wheel spins."))
        self.assertNotIn(row["audit"], ("flag", "gap"))

    def test_independent_context(self):
        row = evaluate(case("The cover is dry; if illuminated, the wheel spins."))
        self.assertEqual(row["audit"], "clear")

    def test_unknown_polarity(self):
        item = case("If illuminated and not dry, the wheel spins.")
        row = evaluate(item)
        self.assertEqual(row["audit"], "gap")
        self.assertNotIn("literal", row["witness"])

    def test_unlinked_body_or_missing_target(self):
        for lex in (PARTIAL, TARGET, {}, {"illuminated": "lit"}):
            row = evaluate(case(lex=lex, body=("lit", "dry")))
            self.assertEqual(row["audit"], "abstain")

    def test_multiple_unknowns(self):
        row = evaluate(case("If illuminated and wet and clean, the wheel spins."))
        self.assertEqual(row["audit"], "abstain")

    def test_no_oversized_interval(self):
        row = evaluate(case("If illuminated and one two three four five six seven eight nine, it spins."))
        self.assertEqual(row["audit"], "abstain")

    def test_cue_blind_spot_and_unknown_baseline(self):
        item = case("If illuminated and fully dry, the wheel spins.")
        row = evaluate(item)
        self.assertEqual((row["cue"], row["unk"]), ("clear", "review"))
        w = row["unk_span"]
        self.assertEqual(item["source"][w["start"]:w["end"]], "wheel")
        clean = evaluate(case("Dry day; if illuminated, it spins."))
        self.assertEqual(clean["unk"], "clear")

    def test_fact_isolation(self):
        item = case()
        first = evaluate(item)
        item.update(id="other", facts=["turn", "!turn"])
        second = evaluate(item)
        self.assertEqual(second["actual"], "contradictory")
        for key in ("old", "audit", "witness", "reason", "cue", "unk", "unk_span"):
            self.assertEqual(first[key], second[key])

    def test_batch(self):
        data = json.dumps([dict(case(), id=str(i)) for i in range(112)]).encode()
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "in", Path(tmp) / "out"
            src.write_bytes(data)
            with self.assertRaises(Stop):
                run(src, digest(data + b"x"), dst)
            self.assertFalse(dst.exists())
            result = run(src, digest(data), dst)
            self.assertEqual(result["totals"]["audit"], {"gap": 112})
            with self.assertRaises(Stop):
                run(src, digest(data), dst)


if __name__ == "__main__":
    unittest.main()

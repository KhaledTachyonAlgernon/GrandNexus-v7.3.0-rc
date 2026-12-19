"""Public, invented development controls. Never reads the held-out bundle."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from investigation_guard_run import digest, run  # noqa: E402
from investigation_guard import Reading, Stop, evaluate, program, rejected  # noqa: E402


class GuardControls(unittest.TestCase):
    def reading(self, clause, body=("lit",)):
        return Reading("Dossier α 🔔. " + clause + " End.", clause,
                       {"illuminated": "lit", "dry": "dry", "empty": "!full",
                        "spins": "turn", "rings": "ring"}, body, "turn")

    def test_batch_and_seal(self):
        r = self.reading("If illuminated and dry, the wheel spins.")
        data = json.dumps([dict(vars(r), id=str(i), facts=[]) for i in range(28)]).encode()
        with tempfile.TemporaryDirectory() as folder:
            src, dst = Path(folder) / "in.json", Path(folder) / "out.json"
            src.write_bytes(data)
            with self.assertRaises(Stop):
                run(src, digest(data + b" "), dst)
            self.assertFalse(dst.exists())
            with contextlib.redirect_stdout(io.StringIO()):
                run(src, digest(data), dst)
            result = json.loads(dst.read_bytes())
            self.assertEqual(len(result["rows"]), 28)
            self.assertTrue(all(x["audit"] == "flag" for x in result["rows"]))
            with self.assertRaises(Stop):
                run(src, digest(data), dst)

    def test_exact_quote_is_not_enough(self):
        r = self.reading("If illuminated and dry, the wheel spins.")
        result = evaluate(r, ["lit", "!dry"])
        self.assertEqual((result["parse"], result["cue"], result["audit"], result["actual"]),
                         ("clear", "flag", "flag", "yes"))
        w = result["witness"]
        self.assertEqual(r.source[w["start"]:w["end"]], "dry")
        self.assertEqual((w["literal"], w["candidate"], w["guarded"]), ("dry", "yes", "unknown"))
        self.assertIn("!dry", w["assignment"])

    def test_signed_postposed(self):
        r = self.reading("The wheel spins whenever illuminated and empty.")
        row = evaluate(r, ["!lit"])
        self.assertEqual(row["actual"], "unknown")
        self.assertEqual(row["witness"]["literal"], "!full")
        self.assertIn("full", row["witness"]["assignment"])

    def test_omitted_first_conjunct(self):
        r = self.reading("When dry and illuminated then the wheel spins.")
        self.assertEqual(evaluate(r, [])["witness"]["start"], r.source.index("dry"))

    def test_repeat_in_context_locates_the_guard(self):
        r = self.reading("Dry air. If illuminated and dry, the wheel spins.")
        self.assertEqual(evaluate(r, [])["witness"]["start"], r.source.rindex("dry"))

    def test_control_context_and_other_rule(self):
        for clause in ("The cover is dry. If illuminated, the wheel spins.",
                       "The wheel spins if illuminated; if dry, the bell rings.",
                       "On dry days in the log, the wheel spins if illuminated."):
            with self.subTest(clause=clause):
                row = evaluate(self.reading(clause), [])
                self.assertEqual((row["cue"], row["audit"]), ("flag", "clear"))
                self.assertIsNone(row["witness"])

    def test_no_leakage_from_actual_verdict(self):
        r = self.reading("If illuminated and dry, the wheel spins.", ("dry", "lit"))
        for facts, expected in (([], "unknown"), (["lit", "dry"], "yes"),
                                (["turn", "!turn"], "contradictory"), (["!turn"], "no")):
            row = evaluate(r, facts)
            self.assertEqual((row["actual"], row["audit"]), (expected, "clear"))

    def test_unsupported_abstains(self):
        for text in ("If illuminated or dry, the wheel spins.",
                     "Unless illuminated, the wheel spins.",
                     "The wheel spins only if illuminated and dry.",
                     "If illuminated and not dry, the wheel spins.",
                     "If illuminated and warm, the wheel spins.",
                     "If illuminated, the wheel spins when dry.",
                     "When illuminated, the wheel spins and spins.",
                     "If illuminated and dry and empty, the wheel spins.",
                     "The wheel spins."):
            with self.subTest(text=text):
                self.assertEqual(evaluate(self.reading(text), [])["audit"], "abstain")

    def test_different_sign_is_not_one_deletion(self):
        r = self.reading("If illuminated and empty, the wheel spins.", ("lit", "full"))
        self.assertEqual(evaluate(r, [])["audit"], "abstain")

    def test_damaged_anchor_and_duplicate_span(self):
        r = self.reading("If illuminated, the wheel spins.")
        invalid = Reading("Unrelated.", r.quote, r.lex, r.body, r.head)
        self.assertTrue(rejected(program(invalid, r.body)))
        for source in ("Unrelated.", r.source + r.source):
            with self.assertRaises(Stop):
                evaluate(Reading(source, r.quote, r.lex, r.body, r.head), [])


if __name__ == "__main__":
    unittest.main()

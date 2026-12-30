"""Offline checks of tools/rule_retained.py with a scripted model (no call)."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "tools"), str(HERE)]
import rule_retained as rt  # noqa: E402
from test_rule_bridge import A, B, C, ITEM  # noqa: E402


class Fake:
    log = []

    def __call__(self, stage, header, entries, size):
        out = {}
        for key, p in entries:
            if stage[0] in "ft":
                ids = {q: f for f, q in p["facts"].items()}
                yes = f"{ids[A]} & {ids[B]} & {ids[C]}"
                no = f"!{ids[A]}" if stage != "t1" else None
                out[key] = dict(yes_if=yes, no_if=no)
            else:
                assert ("not_answered" in p) == (stage[0] == "p")
                if stage[0] == "p":
                    assert len(p["not_answered"]) + len(p["facts"]) == 3
                out[key] = "yes" if stage[1] == "1" else "unknown"
        return out


class Retained(unittest.TestCase):
    def test_arms(self):
        result = rt.run([ITEM], Fake())
        rows = rt.answers([ITEM], result)
        s = rt.score(rows)
        self.assertEqual((s["arms"]["F1"]["right"], s["arms"]["F1"]["wrong"]), (6, 0))
        self.assertEqual(s["arms"]["D1"]["wrong"], 5)
        self.assertEqual(s["arms"]["Dmaj"]["wrong"], 0)
        self.assertEqual(s["states_that_moved"], dict(D=6, P=6, F=0, T=1))
        # The two-sided reading does not deduce a no it was not given.
        self.assertEqual(s["arms"]["T1"]["decided_right"], 1)
        self.assertEqual(s["arms"]["T2"]["decided_right"], 2)
        self.assertEqual(s["arms"]["T2"]["wrong"], 0)

    def test_retained_formula_never_withdraws(self):
        rows = rt.answers([ITEM], rt.run([ITEM], Fake()))
        self.assertEqual(rt.withdrawn(rows, "F1")[0], 0)
        for r in rows:
            r["X"] = "yes" if len(r["known"]) == 1 else "unknown"
        self.assertEqual(rt.withdrawn(rows, "X")[0], 0)   # nothing extends that state by one fact

    def test_confirmation_arms_and_criteria(self):
        items = [dict(ITEM, id=f"T{i}") for i in range(12)]
        result = rt.run(items, Fake(), "DPF", Fake())
        result["calls"] = [dict(stage=s, tokens_out=n) for s, n in (("d1_8", 100), ("p1_8", 100), ("f1", 40))]
        rows = rt.answers(items, result)
        self.assertNotIn("T1", rows[0])
        self.assertIn("L1", rt.score(rows)["arms"])
        v = rt.verdict(items, result)
        self.assertEqual((v["naive"], v["formulas"]), ("AND", [36, 36]))
        # Here the rule is a plain conjunction: a reading cannot beat the blind one, so the verdict fails.
        self.assertFalse(v["PASS"])
        self.assertEqual([k for k, ok in v["checks"].items() if not ok], ["D_more_right_than_no_reading"])

    def test_invalid_replies_stay_open(self):
        for raw in (None, {}, dict(yes_if="f9", no_if="f1 &"), dict(yes_if=None, no_if=None)):
            self.assertEqual(rt.one_formula(raw, {"f1": A})(dict(f1=True)), "unknown")
            self.assertEqual(rt.two_formulas(raw, {"f1": A})(dict(f1=True)), "unknown")

    def test_conflict_is_not_an_answer(self):
        self.assertEqual(rt.two_formulas(dict(yes_if="f1", no_if="f1"), {"f1": A})(dict(f1=True)), "unknown")


if __name__ == "__main__":
    unittest.main()

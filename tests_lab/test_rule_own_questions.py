"""Offline checks of tools/rule_own_questions.py with a scripted model (no call)."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "tools"), str(HERE)]
import rule_own_questions as ro  # noqa: E402
import rule_reader as rr  # noqa: E402
from test_rule_reader import ASK, RECORDS, TRUE, reading  # noqa: E402


class Fake:
    """The person answers from the leaf. The lone model asks c1 only, then says yes."""
    log = []

    def __call__(self, stage, header, entries, size):
        out = {}
        for key, p in entries:
            if stage.startswith("read"):
                out[key] = reading(TRUE) if stage != "readN2" else reading("c1 &")
            elif "person" in stage:
                assert set(p) == {"facts", "asked"}      # neither the rule nor the gold
                known = {f.rsplit(" ", 1)[0]: f.rsplit(" ", 1)[1][:-1].lower() for f in p["facts"]}
                out[key] = known.get(p["asked"], "unknown")
            else:
                out[key] = dict(answer="yes") if p["dialogue"] else dict(ask=ASK["c1"])
        return out


class OwnQuestions(unittest.TestCase):
    def setUp(self):
        self.items = [dict(rr.trees(RECORDS)[0], id=f"T{i}") for i in range(12)]
        self.result = ro.run(self.items, Fake())
        self.score = ro.score(ro.table(self.items, self.result))

    def test_counts(self):
        s = self.score
        self.assertEqual(s["people"], 48)
        self.assertEqual((s["arms"]["A"]["right"], s["arms"]["A"]["wrong"]), ([48, 48], [0, 0]))
        self.assertEqual((s["arms"]["M"]["right"], s["arms"]["M"]["wrong"]), ([24, 24], [24, 24]))
        self.assertEqual(s["arms"]["N"]["unread"], [0, 48])
        self.assertEqual(s["arms"]["M"]["questions"], [48, 48])
        self.assertEqual(s["decision"]["A"], "ready for a fresh set")

    def test_formula_stops_asking_when_settled(self):
        for i, n, arm, said, answer in self.result["talks"]:
            if arm == "A1" and dict(self.items[0]["states"][n]["facts"]).get(ASK["c1"]) == "no":
                self.assertEqual((len(said), answer), (1, "no"))

    def test_question_limit(self):
        class Endless(Fake):
            def __call__(self, stage, header, entries, size):
                if stage[0] == "t" and "person" not in stage:
                    return {k: dict(ask="Again?") for k, _ in entries}
                return super().__call__(stage, header, entries, size)
        talks = ro.run(self.items[:1], Endless())["talks"]
        for i, n, arm, said, answer in talks:
            if arm[0] == "M":
                self.assertEqual((len(said), answer), (ro.LIMIT, "unknown"))


if __name__ == "__main__":
    unittest.main()

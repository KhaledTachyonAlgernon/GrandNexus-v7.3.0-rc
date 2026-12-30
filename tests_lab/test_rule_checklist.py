"""Offline checks of tools/rule_checklist.py with a scripted model (no call)."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "tools"), str(HERE)]
import rule_checklist as rc  # noqa: E402
import rule_reader as rr  # noqa: E402
from test_rule_bridge import ITEM, READING  # noqa: E402


class Fake:
    log = []

    def __call__(self, stage, header, entries, size):
        for _, p in entries:
            assert ("checklist" in p) == (stage[0] in "qx")
        if stage[0] == "r":
            return {k: READING for k, _ in entries}
        if stage[0] == "c":
            return {k: dict(checklist=[], answer="unknown") for k, _ in entries}
        return {k: "unknown" if stage[0] == "q" else "yes" for k, _ in entries}


class Checklist(unittest.TestCase):
    def test_prompts_differ_only_by_the_tested_part(self):
        self.assertEqual(rc.LISTED.replace(rc.LIST, ""), rc.WARNED)
        self.assertEqual(rc.WARNED.replace(rc.SENTENCE, ""), rr.DIRECT)
        self.assertIn(rc.SENTENCE, rc.SAME_CALL)
        self.assertIn('"answer"', rc.SAME_CALL)

    def test_gate(self):
        many = [dict(ITEM, id=f"T{i}") for i in range(8)]
        draws = rc.run(many, rc.read(many, Fake()), Fake(), Fake(), "DWQXCL")
        arms = {a: [a + str(n) for n in (1, 2, 3)] for a in "DWQXC"} | {"L": ["L1"]}
        s = rc.score(rc.table(many, draws), arms)
        self.assertEqual(s["arms"]["Q"]["wrong"], [0, 0, 0])
        self.assertEqual(s["arms"]["W"]["wrong"], [40, 40, 40])
        self.assertEqual(s["arms"]["C"]["wrong"], [0, 0, 0])
        self.assertEqual(s["arms"]["X"]["wrong"], [40, 40, 40])
        self.assertTrue(s["go_to_held_out"])
        s = rc.score(rc.table(many, dict(draws, Q1=draws["W1"], Q2=draws["W1"], Q3=draws["W1"])), arms)
        self.assertFalse(s["go_to_held_out"])


if __name__ == "__main__":
    unittest.main()

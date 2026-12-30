"""Offline checks of tools/rule_bridge.py with a scripted model (no call)."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import rule_bridge as rb  # noqa: E402
import rule_reader as rr  # noqa: E402

RULE = "You may inherit if you were married and your partner died before 2016 and was under pension age."
A, B, C = "Were you married?", "Did they die before 2016?", "Were they under pension age?"
READING = dict(conditions=[dict(id="c1", quote="you were married", ask=A),
                           dict(id="c2", quote="died before 2016 and was under pension age", ask="Did they die early?")],
               yes_if="c1 & c2")


def tree(*states):
    return dict(id="T1", rule=RULE, question="May I inherit?", states=[
        dict(facts=[list(f) for f in facts], gold=gold) for facts, gold in states])


ITEM = tree((((A, "yes"), (B, "yes")), "unknown"), (((A, "yes"), (B, "no")), "no"),
            (((A, "yes"), (B, "yes"), (C, "yes")), "yes"), (((A, "yes"), (B, "yes"), (C, "no")), "no"),
            (((A, "no"),), "no"), ((), "unknown"))


class Fake:
    log = []

    def __call__(self, stage, header, entries, size):
        out = {}
        for key, p in entries:
            if stage.startswith("read"):
                v = READING
            elif stage.startswith("equal"):
                back = {A: "c1", B: "c2", C: "c2"}
                v = {f: dict(id=back[q], same=True) for f, q in p["facts"].items()}
            elif stage.startswith("bridge"):
                ids = {q: f for f, q in p["facts"].items()}
                v = dict(c1=ids[A], c2=f"{ids[B]} & {ids[C]}")
            elif stage == "formula":
                ids = {q: f for f, q in p["facts"].items()}
                v = dict(yes_if=f"{ids[A]} & {ids[B]} & {ids[C]}")
            else:
                v = "unknown"
            out[key] = json.loads(json.dumps(v))
        return out


class RuleBridge(unittest.TestCase):
    def test_partial_fact(self):
        rows, gaps = rb.answers([ITEM], rb.run([ITEM], Fake()))
        arms = rb.score(rows)["arms"]
        self.assertEqual((arms["B"]["right"], arms["B"]["wrong"], gaps), (6, 0, 0))
        self.assertEqual((arms["F"]["right"], arms["F"]["wrong"]), (6, 0))
        self.assertGreater(arms["E"]["wrong"], 0)

    def test_other_stays_open(self):
        facts = {"f1": A, "f2": B}
        for link, yes, no in (("f2 & other", "unknown", "no"), ("f2 | other", "yes", "unknown"),
                              ("!f2", "no", "yes"), ("other", "unknown", "unknown"), ("f9", "unknown", "unknown"),
                              (None, "unknown", "unknown"), ("f2 | !f2", "yes", "yes")):
            ready = rb.prepare(READING, dict(c1="f1", c2=link), facts)
            got = [rb.by_definition(ready, dict(f1=True, f2=v))[0] for v in (True, False)]
            self.assertEqual(got, [yes, no], link)

    def test_nx_never_asserts_more_than_the_table(self):
        facts = {"f1": A, "f2": B}
        r = dict(READING, yes_if="c1 | c2")
        ready = rb.prepare(r, dict(c1="f1", c2="!f1"), facts)
        self.assertIn(rb.by_definition(ready, {}), (("yes", "yes"), ("unknown", "yes")))

    def test_degenerate_gold(self):
        useless = tree((((A, "no"), (B, "yes")), "yes"), (((A, "no"), (B, "no")), "no"),
                       (((A, "yes"), (B, "yes")), "yes"), (((A, "yes"), (B, "no")), "no"),
                       (((A, "no"),), "unknown"), (((A, "yes"),), "unknown"), ((), "unknown"))
        self.assertTrue(rb.degenerate(useless))
        self.assertFalse(rb.degenerate(ITEM))


if __name__ == "__main__":
    unittest.main()

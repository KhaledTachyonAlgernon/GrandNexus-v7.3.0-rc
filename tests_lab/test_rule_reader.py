"""Offline checks of tools/rule_reader.py with a scripted model (no call)."""
import itertools
import json
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import rule_reader as rr  # noqa: E402

RULE = "You can apply if you are over 18 and either live here or work here."
ASK = {"c1": "Are you over 18?", "c2": "Do you live here?", "c3": "Do you work here?"}
QUOTE = {"c1": "over 18", "c2": "live here", "c3": "work here"}
TRUE, WRONG = "c1 & (c2 | c3)", "c1 & c2 & c3"


def record(history, answer, scenario=""):
    return dict(tree_id="t", snippet=RULE, question="Can I apply?", scenario=scenario, evidence=[],
                history=[dict(follow_up_question=ASK[c], follow_up_answer=a) for c, a in history],
                answer=answer)


RECORDS = [record([], ASK["c1"]), record([("c1", "No")], "No"), record([("c1", "Yes")], ASK["c2"]),
           record([("c1", "Yes"), ("c2", "Yes")], "Yes"),
           record([("c1", "Yes"), ("c2", "No")], ASK["c3"]),
           record([("c1", "Yes"), ("c2", "No"), ("c3", "Yes")], "Yes"),
           record([("c1", "Yes"), ("c2", "No"), ("c3", "No")], "No"),
           record([], "Yes", "I am 40."), record([], "Irrelevant")]


def reading(formula):
    return dict(conditions=[dict(id=c, quote=QUOTE[c], ask=ASK[c]) for c in ASK], yes_if=formula)


class Fake:
    """Answers questions from the true formula; formal readings are the scripted ones."""

    def __init__(self, first, repaired):
        self.first, self.repaired, self.log, self.seen = first, repaired, [], []

    def reply(self, stage, p):
        if stage.startswith("read"):
            return self.first
        if stage == "repair":
            self.seen.append(p["disagreements"])
            return self.repaired
        if stage.startswith("align"):
            back = {v: k for k, v in ASK.items()}
            return {f: dict(id=back[q], same=True) for f, q in p["facts"].items()}
        back = {v: k for k, v in ASK.items()}
        known = {back[t.rsplit(" ", 1)[0]]: t.endswith("Yes.") for t in p["facts"]}
        return rr.table(rr.parse_formula(TRUE, list(ASK)), known)

    def __call__(self, stage, header, entries, size):
        return {k: json.loads(json.dumps(self.reply(stage, p))) for k, p in entries}


class RuleReader(unittest.TestCase):
    def setUp(self):
        self.items = rr.trees(RECORDS)

    def scored(self, first, repaired=None):
        fake = Fake(first, repaired)
        rows = rr.answers(self.items, rr.run(self.items, fake))
        return fake, rr.score(rows)["arms"]

    def test_tree(self):
        self.assertEqual(len(self.items), 1)
        self.assertEqual(sorted(s["gold"] for s in self.items[0]["states"]),
                         ["no", "no", "unknown", "unknown", "unknown", "yes", "yes"])

    def test_right_reading_is_left_alone(self):
        fake, arms = self.scored(reading(TRUE))
        self.assertEqual(fake.seen, [])
        self.assertTrue(all(arms[a]["right"] == 7 and arms[a]["wrong"] == 0 for a in rr.ARMS))

    def test_probe_repairs_a_wrong_connective(self):
        fake, arms = self.scored(reading(WRONG), reading(TRUE))
        self.assertEqual(len(fake.seen), 1)
        self.assertGreater(arms["S"]["wrong"], 0)
        self.assertEqual((arms["G"]["right"], arms["G"]["wrong"]), (7, 0))

    def test_failed_repair_is_withheld(self):
        _, arms = self.scored(reading(WRONG), reading(WRONG))
        self.assertEqual((arms["G"]["asserted"], arms["G"]["wrong"]), (0, 0))
        self.assertGreater(arms["R"]["wrong"], 0)

    def test_invalid_readings_are_refused(self):
        bad = reading(TRUE)
        bad["conditions"][0]["quote"] = "over 21"
        for raw in (None, {}, bad, reading("c1 & c9"), reading("c1 | !c1"), reading("c1 &"), reading("c1 c2")):
            self.assertTrue(rr.check_reading(raw, RULE)["error"])

    def test_contrary_facts_stay_open(self):
        links = {"p": ["c1", True], "q": ["c1", False]}
        self.assertEqual(rr.known_facts([("p", "yes"), ("q", "yes")], links), {})
        self.assertEqual(rr.known_facts([("p", "yes"), ("q", "no")], links), {"c1": True})

    def test_states_of_one_tree_never_share_a_call(self):
        entries = [((t, n), {}) for t in "abcde" for n in range(9)]
        chunks = rr.spread(entries, 8)
        self.assertEqual(sum(map(len, chunks)), 45)
        for c in chunks:
            self.assertEqual(len({k[0] for k, _ in c}), len(c))

    def test_nx_equals_truth_table(self):
        rng, checked = random.Random(0), 0

        def draw(depth=3):
            if not depth or rng.random() < .35:
                a = ("atom", rng.choice(["c1", "c2", "c3", "c4"]))
                return ("not", a) if rng.random() < .3 else a
            return (rng.choice(["and", "or"]), *[draw(depth - 1) for _ in range(rng.choice([2, 3]))])
        for _ in range(60):
            f = draw()
            try:
                rr.probes(f)
            except ValueError:
                continue
            names, rules = sorted(rr.atoms(f)), rr.nx_rules(f)
            for v in itertools.product((True, False, None), repeat=len(names)):
                known = {a: b for a, b in zip(names, v) if b is not None}
                self.assertEqual(rr.nx_decide(rules, known)[0], rr.table(f, known))
                checked += 1
        self.assertGreater(checked, 500)


if __name__ == "__main__":
    unittest.main()

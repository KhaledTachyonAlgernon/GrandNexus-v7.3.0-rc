"""Seen development controls for the offline Investigation 01 prototype (#94)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from investigation_01 import Observable, assess, conditional, select  # noqa: E402


class InvestigationControls(unittest.TestCase):
    # Atlas, issue #94: seal, urgent, review, pilot.
    atoms = (1, 2, 3, 4)
    seal = Observable(1, "seal", 1)
    urgent = Observable(2, "urgent", 0)

    def setUp(self):
        self.base = dict(F1=(4,), R1=(-4, -1, 3), R2=(-4, 1, -3), R3=(-2, 3))

    def test_two_signs_and_refusal(self):
        before = self.base.copy()
        result = select(self.base, (self.urgent, self.seal), atoms=self.atoms)
        self.assertEqual(result["choice"], "seal")
        for bit, state, rule in (("1", "yes", "R1"), ("0", "no", "R2")):
            branch = result["branches"][bit]
            self.assertEqual(branch["state"], state)
            self.assertEqual(set(branch["sources"]), {"F1", rule})
        refusal = conditional(self.base, 3, self.seal, None, self.atoms)
        self.assertEqual(refusal, assess(before, 3, atoms=self.atoms))
        self.assertEqual(refusal["state"], "unknown")
        self.assertEqual(self.base, before)

    def test_withdrawal_and_cycle_without_seed(self):
        del self.base["R1"]
        self.base.update(loop1=(-3, 5), loop2=(-5, 3))
        state = assess(self.base, 3, 1, self.atoms + (5,))
        self.assertEqual(state["state"], "unknown")
        self.assertEqual(len(state["models"]), 2)
        self.assertEqual(state["sources"], [])

    def test_conflict_after_second_observation(self):
        self.base["urgent"] = (2,)
        self.assertEqual(assess(self.base, 3, -1, self.atoms)["state"], "conflict")

    def test_unrelated_conflict_prevents_choice(self):
        self.base.update(u=(5,), v=(-5,))
        result = select(self.base, (self.seal,), atoms=self.atoms + (5,))
        self.assertEqual(result, dict(state="conflict", choice=None, branches={}))

    def test_no_decision_copy_budget_or_postdecision_sensor(self):
        for sensor in (Observable(3, "target", 0), Observable(1, "late", 0, upstream=False),
                       Observable(1, "over_budget", 0, cost=2)):
            result = select(self.base, (sensor,), atoms=self.atoms)
            self.assertIsNone(result["choice"])

    def test_cost_then_external_rank(self):
        both = {0: (-1, 3), 1: (1, -3), 2: (-2, 3), 3: (2, -3)}
        x = Observable(1, "last", 0, cost=2)
        y = Observable(2, "first", 1)
        self.assertEqual(select(both, (x, y), budget=2)["choice"], "first")
        x = Observable(1, "last", 0)
        self.assertEqual(select(both, (y, x))["choice"], "last")
        self.assertIsNone(select(both, (y, x), budget=0)["choice"])


if __name__ == "__main__":
    unittest.main()

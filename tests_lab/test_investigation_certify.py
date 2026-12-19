"""Seen controls for #94. These do not load or inspect archived rows."""
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from investigation_certify import Uncertified, certify, select, split_cases  # noqa: E402


class CaseCertificateControls(unittest.TestCase):
    def setUp(self):
        # A => T, not A => T and not A => not T. Only A is viable.
        self.theory = {128: (-1, 3), 57: (1, 3), 9: (1, -3)}
        self.cases = split_cases(self.theory, 2)

    def test_inconsistent_alternative_matters(self):
        result = certify(self.theory, self.cases, 2)
        self.assertEqual(result, dict(state="yes", sources=[57, 128], models=[]))
        negative = certify(self.theory, self.cases, 2, -1)
        self.assertEqual(negative, dict(state="conflict", sources=[9, 57], models=[]))

    def test_survivors_alone_are_insufficient(self):
        incomplete = [replace(c, used=frozenset()) if c.state == "conflict" else c
                      for c in self.cases]
        with self.assertRaises(Uncertified):
            certify(self.theory, incomplete, 2)

    def test_dropped_case_duplicate_or_bad_id(self):
        for altered in (self.cases[:-1], self.cases + self.cases[:1],
                        [replace(self.cases[0], used=frozenset([800]))] + self.cases[1:]):
            with self.assertRaises(Uncertified):
                certify(self.theory, altered, 2)

    def test_incomplete_execution_stops(self):
        for cap in (dict(max_cases=3), dict(max_facts=1)):
            with self.assertRaises(Uncertified):
                select(self.theory, **cap)

    def test_refusal_cannot_be_a_negative_fact(self):
        theory = {97: (-1, 3), 2: (1, -3)}
        before = theory.copy()
        cases = split_cases(theory, 2)
        self.assertEqual(certify(theory, cases, 2, None)["state"], "unknown")
        self.assertEqual(certify(theory, cases, 2, -1)["state"], "no")
        self.assertEqual(select(theory)["choice"], "X")
        self.assertEqual(theory, before)

    def test_unsupported_syntax_and_circularity(self):
        for clause in ((-3, 3), (-1, 1, 3), (2, 1), (0, 3), (-4, 3)):
            with self.assertRaises(Uncertified):
                select({42: clause})
        with self.assertRaises(Uncertified):
            certify(self.theory, self.cases, 2, 3)

    def test_fixed_observation_and_irrelevant_property(self):
        theory = {97: (-1, 3), 2: (-1, -3)}
        self.assertIsNone(select(theory)["choice"])

    def test_no_question_when_already_resolved(self):
        for theory in ({7: (3,)}, {7: (3,), 9: (-3,)}, self.theory):
            self.assertIsNone(select(theory)["choice"])

    def test_one_sign_only_and_rank(self):
        self.assertEqual(select({5: (-2, 3)})["choice"], "Y")
        self.assertEqual(select({5: (-2, 3), 6: (-1, 3)})["choice"], "X")

    def test_opaque_ids_and_order(self):
        rev = dict(reversed(list(self.theory.items())))
        self.assertEqual(select(rev), select(self.theory))


if __name__ == "__main__":
    unittest.main()

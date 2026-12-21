"""Public development checks for LOGBOOK 333. No blind inputs or key."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import reformulate as m  # noqa: E402


class ReformulationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = m.load_a()
        cls.banks = m.memories(cls.a)

    def test_capacity_and_origin(self):
        raw, validated = self.banks["raw"], self.banks["validated"]
        self.assertEqual(raw.keys(), validated.keys())
        self.assertEqual(len(raw), 29)
        self.assertFalse(self.banks["none"])
        for k in raw:
            self.assertEqual(raw[k].origins, validated[k].origins)
            self.assertIsNotNone(validated[k].op)
        for label in ("mira", "leo", "pilot", "alert", "eligible"):
            self.assertNotIn(label, repr(validated))

    def test_raw_no_confirmation_access(self):
        without = [{k: row[k] for k in ("id", "source")} for row in self.a]
        self.assertEqual(m.learn(without, False), self.banks["raw"])

    def test_only_transfers_and_reverses(self):
        source = "Only careful drivers are approved."
        r = m.predict(source, self.banks)
        self.assertIsNone(r["none"])
        self.assertEqual(r["raw"], m.rule("*", ["careful", "driver"], ["approved"]))
        self.assertEqual(r["validated"], m.rule("*", ["approved"], ["careful", "driver"]))
        self.assertFalse(m.equivalent(r["raw"], r["validated"]))
        self.assertIsNone(m.read(source, m.learn(self.a[2:], True))[0])

    def test_no_equivalence_from_one_verdict(self):
        a = m.rule("*", ["ready"], ["safe"])
        b = m.rule("*", ["safe"], ["ready"])
        self.assertEqual(m.truth(a, dict(ready=True, safe=True)), m.truth(b, dict(ready=True, safe=True)))
        self.assertFalse(m.equivalent(a, b))
        self.assertFalse(m.entails(a, b))
        self.assertFalse(m.equivalent(a, dict(a, subject="ada")))

    def test_ordinary_grammar_shared(self):
        for phrase in ("Every licensed driver is approved.", "If Ada is calm, then Ada is ready."):
            readings = m.predict(phrase, self.banks)
            self.assertTrue(readings["none"])
            self.assertTrue(all(x == readings["none"] for x in readings.values()))

    def test_local_scope_and_polarity(self):
        bank = self.banks["validated"]
        for text, expected in (
            ("Only nurses who are alert are cleared.", m.rule("*", ["cleared"], ["nurse", "alert"])),
            ("Ada is active only if she is not quiet.", m.rule("ada", ["active"], ["not quiet"])),
            ("Only if Ada is not quiet, is Ada active.", m.rule("ada", ["active"], ["not quiet"])),
            ("Leo is safe unless he is not awake.", m.rule("leo", ["awake"], ["safe"])),
            ("Being calm is necessary for being active.", m.rule("*", ["active"], ["calm"])),
            ("Being calm is sufficient for being active.", m.rule("*", ["calm"], ["active"])),
            ("To be ready, one must be awake.", m.rule("*", ["ready"], ["awake"])),
        ):
            with self.subTest(text=text):
                self.assertEqual(m.read(text, bank)[0], expected)

    def test_unseen_marker_can_be_taught_both_ways(self):
        text = "Being active is mandatory for being eligible."
        sample = dict(id="dev1", source="Being ready is mandatory for being safe.",
                      confirmed="If someone is safe, then they are ready.")
        self.assertIsNone(m.read(text, self.banks["validated"])[0])
        one = m.learn([sample], True)
        self.assertEqual(m.read(text, one)[0], m.rule("*", ["eligible"], ["active"]))
        # A controlled intervention, not an endorsement of this false teacher.
        reverse = dict(sample, id="dev2", confirmed="If someone is ready, then they are safe.")
        self.assertEqual(m.read(text, m.learn([reverse], True))[0],
                         m.rule("*", ["active"], ["eligible"]))
        conflict = m.learn([sample, reverse, dict(sample, id="dev3")], True)
        self.assertIsNone(m.read(text, conflict)[0])
        self.assertIsNone(m.read(text.replace("mandatory", "sufficient"), one)[0])

    def test_invalid_confirmation_and_auditor_veto(self):
        for changed in ("If Mira is eligible, then Mira is calm and a pilot.",
                        "If someone is eligible, then they are calm."):
            with self.assertRaises(ValueError):
                m.learn([dict(self.a[0], confirmed=changed)], True)
        with patch.object(m, "audit", return_value={"status": "unsupported"}):
            with self.assertRaisesRegex(ValueError, "audit_failed"):
                m.learn(self.a[:1], True)

    def test_abstain_on_unsafe_cases(self):
        for s in ("Only Mira is ready.", "Only if Ada is safe.",
                  "Only calm or trained pilots are eligible.", "Mira is calm only if Ada is ready.",
                  "Mira is safe unless she is ready and calm.",
                  "Mira is ready only if she is not a calm pilot.",
                  "Not every calm pilot is eligible.", "Ada is eligible. Ada is a pilot.",
                  "Mira is ready only if she is calm or active."):
            with self.subTest(text=s):
                self.assertIsNone(m.read(s, self.banks["validated"])[0])

    def test_unmarked_subject_or_negative_prefix(self):
        for phrase in ("Nurses are ready provided that they are calm.",
                       "Drivers are alert whenever they are awake.",
                       "Pilots are eligible only if they are calm.",
                       "People are approved only if they are trained.",
                       "To be eligible, pilots must be trained.",
                       "To be ready, Leo must be awake.",
                       "Only non pilots are eligible.",
                       "Only no pilots are eligible."):
            with self.subTest(phrase=phrase):
                self.assertEqual(m.predict(phrase, self.banks), dict.fromkeys(m.MODES))

    def test_no_online_learning(self):
        before = copy.deepcopy(self.banks)
        examples = ["Only calm nurses are ready.", "Ada is trained only if she is active."]
        outputs = [m.predict(x, self.banks) for x in examples]
        self.assertEqual(outputs[::-1], [m.predict(x, self.banks) for x in reversed(examples)])
        self.assertEqual(self.banks, before)

    def test_jsonl_source_only(self):
        source = "Only calm nurses are ready."
        batch = [json.dumps({"source": source}), "bad", json.dumps({"source": source, "label": 0})]
        p = subprocess.run([sys.executable, "-B", m.__file__, "--jsonl"],
                           input="\n".join(batch), capture_output=True, check=True, text=True)
        rows = list(map(json.loads, p.stdout.splitlines()))
        self.assertEqual(rows, [m.predict(source, self.banks), dict.fromkeys(m.MODES),
                                dict.fromkeys(m.MODES)])


if __name__ == "__main__":
    unittest.main()

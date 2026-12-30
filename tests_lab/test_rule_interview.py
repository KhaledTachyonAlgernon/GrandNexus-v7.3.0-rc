"""Offline checks of tools/rule_interview.py (no call)."""
import contextlib
import io
import itertools
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import rule_interview as ri  # noqa: E402
import rule_reader as rr  # noqa: E402


def book(**answers):
    return ri.Book(**ri.DEMO, answers=answers)


class Interview(unittest.TestCase):
    def test_every_state(self):
        """Answer, minimal reasons and open questions agree with the formula on all 81 partial states."""
        for v in itertools.product((True, False, None), repeat=4):
            b = book(**dict(zip(("c1", "c2", "c3", "c4"), v)))
            answer = b.conclude()
            self.assertEqual(answer, rr.table(b.formula, b.known))
            self.assertEqual(answer == "unknown", bool(b.open_questions()))
            why = dict(b.because())
            if answer != "unknown":
                self.assertEqual(rr.table(b.formula, why), answer)
                for k in why:
                    self.assertEqual(rr.table(b.formula, {a: x for a, x in why.items() if a != k}), "unknown")

    def test_only_useful_questions(self):
        b = book(c1=True, c2=True)
        self.assertEqual(b.open_questions(), ["c4"])
        self.assertIsNone(book(c1=False).next_question())
        self.assertIsNone(book(c1=True, c2=True, c4=None).next_question())

    def test_revision_and_restart(self):
        b = book(c1=True, c2=True, c4=False)
        self.assertEqual(b.conclude(), "yes")
        b = ri.Book.loads(b.dumps())
        b.tell("c2", False)
        self.assertEqual((b.conclude(), b.next_question()), ("unknown", "c3"))
        with self.assertRaises(ValueError):
            ri.Book.loads(b.dumps().replace("over 16", "over 18"))

    def test_unquoted_reading_is_refused(self):
        bad = dict(ri.DEMO, rule="You can use the pool if you are over 18.")
        with self.assertRaises(ValueError):
            ri.Book(**bad)

    def test_dialogue(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ri.talk(book(), iter(["yes", "no", "yes", "change c1 no", "maybe", "why", "show", "quit"]))
        text = out.getvalue()
        for part in ("Answer: YES", "Answer: NO", "Nothing changed", "=> granted."):
            self.assertIn(part, text)


if __name__ == "__main__":
    unittest.main()

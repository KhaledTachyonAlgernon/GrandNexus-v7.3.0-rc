"""Public controls using invented vocabulary. No private material or network."""
import hashlib
from itertools import permutations
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import induce as gn  # noqa: E402


def row(s, a="red", b="blue"):
    return {"source": s, "confirmed": f"If someone is {a} then they are {b}."}


A = [row("ven red mo blue"), row("tu red mo blue"), row("ven red pa blue")]
Q = "Tu new pa fresh."
EXPECTED = {"subject": "*", "if": ["new"], "then": ["fresh"]}


def run(rows, source=Q):
    return gn.predict(tuple(map(gn.align, rows)), source, True)


class TestInduction(unittest.TestCase):
    def test_induce_and_explain(self):
        out = run(A)
        self.assertIsNone(out["T"])
        self.assertIsNone(out["Z"])
        self.assertEqual(out["F"], EXPECTED)
        self.assertEqual(out["L"], EXPECTED)
        self.assertEqual(out["candidates"][0]["positions"], [1, 3])
        self.assertEqual(out["candidates"][0]["lessons"], (1, 2, 3))

    def test_lexical_replacement(self):
        out = run(A, "Tu new mo fresh.")
        self.assertTrue(all(out[k] == EXPECTED for k in ("T", "F", "L")))

    def test_compensating_swaps_need_witness(self):
        out = run(A[1:])
        self.assertEqual(out["F"], EXPECTED)
        self.assertIsNone(out["L"])
        self.assertIsNone(run([A[1], A[2], A[1]])["L"])

    def test_both_changes_within_one_segment(self):
        rows = [row(f"red {v} blue") for v in ("fa lo su", "be lo su", "fa lo ta")]
        out = run(rows, "new be lo ta fresh")
        self.assertEqual(out["L"], EXPECTED)
        self.assertIsNone(out["F"])

    def test_dont_switch_when_context_changes_meaning(self):
        rows = A + [row("ven red ho blue"), row("tu red ho blue", "blue", "red")]
        self.assertIsNone(run(rows)["L"])

    def test_three_distinct_sources_and_role_reversal(self):
        rows = [row("ven red mo blue", "blue", "not red"),
                row("tu ash mo big", "big", "not ash"),
                row("ven sky pa sea", "sea", "not sky")]
        for perm in permutations(rows):
            out = run(perm)
            self.assertEqual(out["L"], {"subject": "*", "if": ["fresh"], "then": ["not new"]})

    def test_conflicting_confirmation_has_no_winner(self):
        out = run([A[0], row("ven red mo blue", "not red", "blue")], "Ven dry mo cold.")
        self.assertEqual(len(out["candidates"]), 2)
        self.assertTrue(all(out[k] is None for k in "ZTFL"))

    def test_ambiguous_spans_abstain(self):
        out = run([row("red ki blue age"), row("era red ko blue")], "era ki ko age")
        self.assertEqual(len(out["candidates"]), 2)
        self.assertIsNone(out["L"])

    def test_unknown_marker(self):
        self.assertIsNone(run(A, "tu new pop pa fresh")["L"])
        self.assertIsNone(run(A, "tu new pa fresh not")["L"])

    def test_invalid_teaching(self):
        for lesson in [row("red mo green"), row("red mo blue red"), row("red blue"),
                       dict(A[0], group=1), row("red mo red", "red", "red")]:
            with self.assertRaises(ValueError):
                gn.align(lesson)

    def test_queries_cannot_teach(self):
        before = run(A[1:])
        run(A[1:], "Ven red mo blue.")
        self.assertEqual(run(A[1:]), before)
        self.assertIsNone(run([])["L"])

    def test_public_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "lessons.jsonl"
            path.write_bytes(b"".join(json.dumps(r).encode() + b"\n" for r in A))
            cmd = [sys.executable, "-B", str(TOOLS / "induce.py"), "--lessons", str(path)]
            dry = json.loads(subprocess.check_output([*cmd, "--dry-run"]))
            self.assertEqual(dry["lessons_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual(dry["count"], 3)
            stream = b'\xef\xbb\xbf{"source":"Tu new pa fresh."}\n{"source":"mo aa bb pa."}\n'
            lines = subprocess.check_output([*cmd, "--jsonl"], input=stream).splitlines()
            self.assertEqual(len(lines), 2)
            result = json.loads(lines[0])
            self.assertEqual(set(result), set("ZTFL"))
            self.assertEqual(result["L"], EXPECTED)
            self.assertIsNone(json.loads(lines[1])["L"])
            bad = subprocess.run([*cmd, "--jsonl"], input=b'{"source":"a b c","gold":1}\n',
                                 capture_output=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertFalse(bad.stdout)


if __name__ == "__main__":
    unittest.main()

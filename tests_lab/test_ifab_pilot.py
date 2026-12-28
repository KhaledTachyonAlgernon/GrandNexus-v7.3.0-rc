"""Public IFAB development cases. Set GN_IFAB_PDF_DIR to run the full suite."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import ifab_pilot as ip  # noqa: E402
from ifab_sources import load_sources, read_clause, supplied_clause  # noqa: E402

FOLDER = os.environ.get("GN_IFAB_PDF_DIR")


class InputTests(unittest.TestCase):
    def test_strict_contract(self):
        case = ip.demo()
        docs = {"2024/25", "2025/26"}
        for changes in (dict(ms=-1), dict(ms=True), dict(ms=8.5), dict(control=1),
                        dict(edition="current"), dict(id="old"), dict(unknown=True)):
            bad = deepcopy(case)
            bad["events"][1].update(changes)
            with self.assertRaises(ValueError):
                ip.validate(bad, docs)
        for event in (dict(op="withdraw", id="new"), case["events"][0],
                      dict(op="ask", id="next", inside=True, control=True, ms=0)):
            with self.assertRaises(ValueError):
                ip.validate(dict(events=case["events"] + [event]), docs)

    def test_damaged_source(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "24.pdf").write_bytes(b"wrong edition")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                load_sources(folder)

    def test_damaged_restore(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "log")
            edits = ip.demo()["events"][:1]
            ip.checkpoint(path, edits)
            state = json.loads(path.read_bytes())
            state["journal"][0]["id"] = "replaced"
            path.write_text(json.dumps(state), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "snapshot"):
                ip.restore(path, {"2024/25"}, ip.digest(edits))


@unittest.skipUnless(FOLDER, "requires GN_IFAB_PDF_DIR")
class PublicPDFTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = load_sources(FOLDER)
        cls.case = ip.demo()
        cls.output = ip.run(cls.case, cls.docs, FOLDER)

    def test_reading_is_text_dependent(self):
        for edition, (_, text) in self.docs.items():
            self.assertEqual(read_clause(text), supplied_clause(edition))
            self.assertIsNone(ip.gn.read(text, "keeper").nx)
            for changed in (text.replace("more than", "at least"), text + " unless obstructed",
                            text.replace("inside", "outside"), text.replace("controls", "never controls")):
                self.assertIsNone(read_clause(changed))
        text = self.docs["2024/25"][1]
        self.assertIsNone(read_clause(text.split("\u2022")[1].strip()))
        changed = text.replace("six", "nine").replace("An indirect free kick", "A corner kick")
        rule = read_clause(changed)
        self.assertEqual((rule["restart"], rule["limit_ms"]), ("corner_kick", 9000))

    def test_decisions_and_cache_parity(self):
        self.assertEqual(ip.verify(self.case, self.output, self.docs), 17)
        mapping = dict(i="indirect_free_kick", n="none", c="corner_kick", a="abstain")
        for arm in ip.ARMS:
            rows = self.output[arm]["rows"]
            self.assertEqual([r["answer"] for r in rows], [mapping[k] for k in "niinnciaccciaaaai"])
            self.assertEqual([rows[i]["source"] for i in [8, 9, 10, 12]], ["copy", "new", "new", None])
            cost = self.output[arm]["cost"]
            self.assertEqual(cost["reads"], 0 if arm == "formal" else 4)
            self.assertEqual(cost["hits"], 8)
            self.assertEqual(cost["nx_calls"], 0 if arm == "structured" else 12)
        shared = self.output["shared"]
        self.assertNotEqual(shared["pid"], shared["reloads"][0]["pid"])

    def test_equal_answers_do_not_license_stale_proof(self):
        for arm in ip.ARMS:
            bad = deepcopy(self.output)
            rows = bad[arm]["rows"]
            old = rows[8]["proof"]
            # Keep the new question, current owner and same answer but the old revision.
            rows[9]["proof"]["journal_sha256"] = old["journal_sha256"]
            with self.assertRaises(ValueError):
                ip.verify(self.case, bad, self.docs)

    def test_forged_evidence(self):
        for arm in ip.ARMS:
            for field, key, value in (("guard", "ms", 6001), ("guard", "exceeded", 0),
                                      ("rule", "restart", "corner_kick"), ("rule", "limit_ms", 0),
                                      ("locator", "edition", "2025/26"), ("question", "control", False),
                                      ("locator", "excerpt_sha256", "no")):
                bad = deepcopy(self.output)
                bad[arm]["rows"][0]["proof"][field][key] = value
                with self.assertRaises(ValueError):
                    ip.verify(self.case, bad, self.docs)
        bad = deepcopy(self.output)
        bad["memory"]["rows"][0]["proof"]["packet"]["used"] = []
        with self.assertRaises(ValueError):
            ip.verify(self.case, bad, self.docs)

    def test_false_lexicon_can_pass_nx_but_not_source_check(self):
        case = dict(events=self.case["events"][:2])
        with patch("ifab_sources.NUMBERS", "zero one two three four six five".split()):
            bad = ip.run(case, self.docs, FOLDER)
        row = bad["memory"]["rows"][0]
        self.assertEqual(row["answer"], "indirect_free_kick")
        self.assertEqual(ip.audit(row["proof"]["packet"])["status"], "verified")
        self.assertEqual(bad["formal"]["rows"][0]["answer"], "none")
        with self.assertRaises(ValueError):
            ip.verify(case, bad, self.docs)

    def test_cli_fresh_history_and_replay(self):
        def invoke(mode, lines):
            proc = subprocess.run([sys.executable, "-B", str(TOOLS / "ifab_pilot.py"),
                                   "--pdf-dir", FOLDER, mode], check=True, stdout=subprocess.PIPE,
                                  input=("\n".join(map(json.dumps, lines)) + "\n").encode())
            return list(map(json.loads, proc.stdout.splitlines()))

        events = self.case["events"]
        case = dict(events=[events[0], events[1], dict(op="reload"), dict(op="reload"),
                            dict(op="withdraw", id="old"), events[2]])
        fresh = dict(events=[events[2]])
        first, second = invoke("--jsonl", [case, fresh])
        self.assertEqual(len(first["shared"]["reloads"]), 2)
        self.assertEqual(first["memory"]["rows"][1]["reason"], "missing_source")
        self.assertEqual(second["memory"]["rows"][0]["reason"], "missing_source")
        bad = deepcopy(second)
        bad["structured"]["rows"][0]["answer"] = "none"
        checks = invoke("--verify", [dict(case=case, result=first), dict(case=fresh, result=bad)])
        self.assertEqual([c["verified"] for c in checks], [True, False])


if __name__ == "__main__":
    unittest.main()

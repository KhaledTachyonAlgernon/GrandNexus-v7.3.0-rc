"""Logbook 281: program classification for the LLM reference on H4, and the offline plumbing (0 API call)."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import llm_h4_eval as L  # noqa: E402

fails = 0


def check(name, ok):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name)


check("lives_in -> CURRENT", L.classify_program('lives_in(elena, rome). @ "x"', "Elena", "Rome") == "CURRENT")
check("lived_in -> PAST", L.classify_program('lived_in(elena, rome). @ "x"', "Elena", "Rome") == "PAST")
check("not lives_in -> PAST", L.classify_program('not lives_in(elena, rome). @ "x"', "Elena", "Rome") == "PAST")
check("both -> ABSTAIN", L.classify_program('lives_in(elena, rome).\nlived_in(elena, rome).', "Elena", "Rome") == "ABSTAIN")
check("other pair -> NONE", L.classify_program('lives_in(elena, milan).', "Elena", "Rome") == "NONE")
check("works_in -> NONE", L.classify_program('works_in(elena, rome).', "Elena", "Rome") == "NONE")
check("in_ prefix value", L.classify_program('lives_in(elena, in_rome).', "Elena", "Rome") == "CURRENT")
r = L.main(["--fake"])
check("fake run: 48 calls, R1 24/24, R2 24/24", r["calls"] == 48 and r["R1_class"]["right"] == 24 and r["R2_ops"]["right"] == 24)
print("FAIL" if fails else "PASS: all LLM H4 reference checks")
sys.exit(1 if fails else 0)

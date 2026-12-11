"""Offline check of tools/reading_quiz.py (logbook 169): form checks, sha stability, the canned reading of the dev quiz
answers as its key, the --run guard against a second run of the same sha. 0 API call."""
import json
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import reading_quiz as RQ  # noqa: E402
from grandnexus.llm_interface.translator_v5 import FakeClient  # noqa: E402

DEV = ROOT / "docs" / "sandbox" / "reading_quiz_dev.json"
CANNED = ROOT / "docs" / "sandbox" / "reading_quiz_dev_canned.nx"
fails = []
quiz = RQ.load_quiz(DEV)
if RQ.check_quiz(quiz):
    fails.append(f"dev quiz form: {RQ.check_quiz(quiz)}")
shuffled = json.loads(json.dumps(quiz, sort_keys=True))
if RQ.quiz_sha(shuffled) != RQ.quiz_sha(quiz):
    fails.append("sha depends on key order")
bad = json.loads(json.dumps(quiz))
bad["questions"][0]["justification"] = ["Hugo flies planes."]
if not RQ.check_quiz(bad):
    fails.append("a justification absent from the story was accepted")
bad = json.loads(json.dumps(quiz))
bad["questions"][-1].pop("missing")
if not RQ.check_quiz(bad):
    fails.append("an unknown answer without its missing information was accepted")
res = RQ.run(quiz, "translator", FakeClient([CANNED.read_text(encoding="utf-8")]))
if res["right"] != len(quiz["questions"]):
    fails.append(f"canned reading {res['right']}/{len(quiz['questions'])}")
if res["calls"] != 1:
    fails.append(f"calls {res['calls']} (expected 1: every question on the template or open routes)")
au = RQ.run(quiz, "always_unknown")
if au["right"] != 1:
    fails.append(f"always_unknown {au['right']}")
with tempfile.TemporaryDirectory() as d:
    (pathlib.Path(d) / "reading_quiz_run_x.json").write_text(json.dumps({"sha": RQ.quiz_sha(quiz)}), encoding="utf-8")
    try:
        RQ.main(["--quiz", str(DEV), "--expect-sha", RQ.quiz_sha(quiz), "--run", "--out", d],
                client=FakeClient([CANNED.read_text(encoding="utf-8")]))
        fails.append("a second --run of the same sha was not refused")
    except SystemExit as e:
        if "already ran" not in str(e):
            fails.append(f"unexpected stop: {e}")
print("FAIL: " + "; ".join(fails) if fails else "PASS reading quiz tool (form, sha, canned reading 5/5, run guard)")
sys.exit(1 if fails else 0)

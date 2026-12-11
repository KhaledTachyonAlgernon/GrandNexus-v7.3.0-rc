"""Offline check of tools/preview_eval.py (logbook 174), 0 API call: the frozen file's form, the dev file (archived real
readings of quizzes v1 and v2, canned evaluator and judge): judgments frozen before the answers, a preview item that
cites and describes the lost former residence counts for the preview, an item on a correctly read sentence counts as a
false flag on a correctly read passage, the blind judge prompt names no presentation."""
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import preview_eval as PE  # noqa: E402

fails = []
v1 = PE.load(ROOT / "docs" / "sandbox" / "preview_eval_v1.json")
if PE.check(v1):
    fails.append(f"v1 form: {PE.check(v1)}")
if len(v1["stories"]) != 10:
    fails.append("v1 must hold 10 stories")
d = PE.load(ROOT / "docs" / "sandbox" / "preview_eval_dev.json")
with tempfile.TemporaryDirectory() as tmp:
    res = PE.main(["--stories", str(ROOT / "docs" / "sandbox" / "preview_eval_dev.json"), "--dev", "--out", tmp])
s = res["summary"]
if s["omissions"] != 2 or s["totals"]["preview"]["described"] != 2 or s["totals"]["paraphrase"]["described"] != 0:
    fails.append(f"summary {s}")
if s["totals"]["preview"]["false_on_correct"] != 1 or s["totals"]["paraphrase"]["false_on_correct"] != 1:
    fails.append(f"false flags {s['totals']}")
for st in res["stories"]:
    p = (st.get("judge") or {}).get("prompt", "")
    if "preview" in p.lower() or "paraphrase" in p.lower():
        fails.append("the judge prompt names a presentation")
if PE.sign_test(5, 0) > 0.07 or PE.sign_test(0, 0) != 1.0:
    fails.append("sign test")
print("FAIL: " + "; ".join(fails) if fails else "PASS preview eval (v1 form, dev 2 omissions described by the preview only, blind judge, false flags)")
sys.exit(1 if fails else 0)

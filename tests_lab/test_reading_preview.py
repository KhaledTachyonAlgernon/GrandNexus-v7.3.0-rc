"""Offline check of tools/reading_preview.py (logbook 172), 0 API call, on the archived real reading of quiz v1
(logbook 171): the preview is computed before the store and does not change it (same answers as gn.tell), the
lost former residence is flagged, the paraphrase shows it as an ordinary sentence."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import reading_preview as RP  # noqa: E402
import reading_quiz as RQ  # noqa: E402
from grandnexus.llm_interface.translator_v5 import FakeClient  # noqa: E402

quiz = RQ.load_quiz(ROOT / "docs" / "sandbox" / "reading_quiz_v1.json")
prog = json.loads((ROOT / "tests_lab" / "resultats" / "living" / "reading_quiz_run_2026-12-11_121156.json")
                  .read_text(encoding="utf-8"))["results"]["translator"]["reading"]["program"]
fails = []
res = RP.run(quiz, program=prog, reader_label="archived n171 reading")
base = RQ.run(quiz, "translator", FakeClient([prog]))
if [r["answer"] for r in res["rows"]] != [r["answer"] for r in base["rows"]]:
    fails.append("the preview path does not store as gn.tell does")
if res["right"] != 8 or res["detection"]["missed"] != ["T1"] or res["detection"]["detected"] != ["T1"]:
    fails.append(f"detection {res['detection']}")
kinds = sorted(a["kind"] for a in res["preview"]["alerts"])
if kinds != ["place", "place", "time", "time"]:
    fails.append(f"alerts {kinds}")
if res["preview"]["residences"]["nadia"] != {"now": ["bergen"], "before": []}:
    fails.append(f"residences {res['preview']['residences']}")
if "Nadia lived in before Porto." not in [p["text"] for p in res["paraphrase"]]:
    fails.append("paraphrase")
print("FAIL: " + "; ".join(fails) if fails else "PASS reading preview (store unchanged, T1 loss flagged, 4 alerts, paraphrase)")
sys.exit(1 if fails else 0)

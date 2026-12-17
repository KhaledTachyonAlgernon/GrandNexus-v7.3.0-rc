"""Logbook 270: the blind H3 evaluator writes aggregates only and refuses a file inside the repository."""
import json
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import construction_h3_eval as E  # noqa: E402

ok = True
with tempfile.TemporaryDirectory() as d:
    p = pathlib.Path(d) / "h3.jsonl"
    rows = [{"id": "q1", "origin": "dot", "sentence": "Zorblat lives in Qwertown.", "person": "Zorblat", "city": "Qwertown", "op": "SET"},
            {"id": "q2", "origin": "dot", "sentence": "Zorblat works in Asdfville.", "person": "Zorblat", "city": "Asdfville", "op": "NONE"},
            {"id": "q3", "origin": "khaled", "sentence": "Zorblat moved to Asdfville.", "person": "Zorblat", "city": "Asdfville", "op": "MOVE"}]
    p.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    sha = E.main(["--file", str(p), "--check"])["sha"]
    res = E.main(["--file", str(p), "--run", "--expect-sha", sha])
    out = ROOT / "tests_lab" / "resultats" / "living" / f"construction_h3_{sha}.json"
    text = out.read_text(encoding="utf-8")
    out.unlink()
    for word in ("Zorblat", "Qwertown", "Asdfville", "q1", "q2", "q3"):
        if word in text:
            print(f"FAIL: '{word}' leaked into the result")
            ok = False
    ok &= res["C1_blocking"]["pass"] and set(res["readers"]["L"]) == {"dot", "khaled"}
try:
    E.main(["--file", str(ROOT / "docs" / "h3_conventions.md"), "--check"])
    print("FAIL: a file inside the repository was accepted")
    ok = False
except SystemExit:
    pass
print("ALL OK" if ok else "FAIL")

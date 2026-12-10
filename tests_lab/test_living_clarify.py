"""Logbook 165 (sandbox): the blind dialogue trial asks only when the readings of a message change an answer, keeps both
readings on "pass", answers directly when a word fixes the reading, and asks for the opinion before explaining."""
import contextlib
import io
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import living_clarify as lc  # noqa: E402

ok = True


def check(name, cond):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name)


known = {"Dan": "Lyon"}
check("plain residence over a known one: two readings", lc.parse("Dan lives in Paris.", known)[2] == {"move", "mistake"})
check("'moved to': a move only", lc.parse("Dan moved to Paris.", known)[2] == {"move"})
check("'now lives in': a move only", lc.parse("Dan now lives in Paris.", known)[2] == {"move"})
check("'Actually': a correction only", lc.parse("Actually, Dan lives in Paris.", known)[2] == {"mistake"})
check("nothing known: one reading", lc.parse("Eve lives in Nice.", known)[2] == {"move"})
check("not a residence: None", lc.parse("Dan is calm.", known) is None)


def run(script: str, order: int) -> dict:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(script)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        log = lc.main(["--script", f.name, "--order", str(order), "--no-save"])
    return log, buf.getvalue()


import random  # noqa: E402

AMB = "\nmoved\nend\n1\n\n"          # message as proposed, reply, end of questions, opinion, no comment
CLR = "\nend\n2\n\n"


def script_for(order: int) -> str:
    rng = random.Random(order)
    sits = lc.situations(rng)
    rng.shuffle(sits)
    return "".join(AMB if s["id"] == "two_readings" else CLR for s in sits)


for order in (0, 1, 2, 3):
    log, text = run(script_for(order), order)
    by = {r["id"]: r for r in log["situations"]}
    amb, clr = by["two_readings"], by["enough_information"]
    check(f"order {order}: both situations, in some order", set(log["order"]) == {"two_readings", "enough_information"})
    # the first situation gets "moved" when it asks; when it does not ask, "moved" is read as a free input and ignored
    check(f"order {order}: asks in the two-readings situation", amb["asked"] and amb["questions_that_differ"] == [
        f"Where did {amb['context'][0].split()[0]} live before?"])
    check(f"order {order}: does not ask in the enough-information situation", clr["asked"] is False)
    i_rate = text.index("Your opinion, BEFORE")
    check(f"order {order}: opinion asked before the explanation", i_rate < text.index("--- What GrandNexus did and why"))
orders = {tuple(run(script_for(o), o)[0]["order"]) for o in range(8)}
check("the order varies with the draw", len(orders) == 2)
log, _ = run(script_for(0), 0)
first = log["order"][0]
amb = {r["id"]: r for r in log["situations"]}["two_readings"]
p = amb["context"][0].split()[0]
a2 = f"\npass\nWhere did {p} live before?\nend\n4\n\n"
log, text = run(a2 + CLR if first == "two_readings" else CLR + a2, 0)
amb = {r["id"]: r for r in log["situations"]}["two_readings"]
check("pass keeps both readings", amb["reply"] == "pass" and amb["kept_readings"] == ["mistake", "move"])
check("pass: a question the readings disagree on is answered 'it depends'", "depends on the reading" in amb["free_questions"][0][1])
print("ALL OK" if ok else "FAIL")
sys.exit(0 if ok else 1)

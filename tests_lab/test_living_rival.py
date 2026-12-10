"""Logbook 160 (sandbox): the rival-explanations demonstration chooses the question where the two hypotheses diverge,
sets the others aside, and never lets a hypothesis decide a strict answer."""
import contextlib
import io
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import living_rival as lr  # noqa: E402

ok = True


def check(name, cond):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name)


for ans in ("yes", "no"):
    with contextlib.redirect_stdout(io.StringIO()):
        out = lr.main(["--answer", ans])
    check(f"{ans}: two hypotheses, the diverging question chosen", len(out["hypotheses"]) == 2 and out["question"] == "Is Gus calm?")
    check(f"{ans}: Hal and Kim set aside", out["set_aside"] == ["Hal", "Kim"])
    check(f"{ans}: strict answer on the held-out person unknown", out["strict_held_out"] == "unknown")
print("ALL OK" if ok else "FAIL: see above")
sys.exit(0 if ok else 1)

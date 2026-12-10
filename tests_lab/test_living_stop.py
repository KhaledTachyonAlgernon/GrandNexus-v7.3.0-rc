"""Logbook 164 (sandbox): the stop rule by expected value runs offline, refuses any seed but the debug seeds, never
touches a strict verdict, gives 0 expected gain to an answer that changes no hypothesis, and stops with a reason."""
import contextlib
import io
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import living_stop as ls  # noqa: E402

ok = True


def check(name, cond):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name)


for seed in ("59", "61"):
    try:
        ls.main(["--seed", seed, "--worlds", "1"])
        check(f"seed {seed} refused", False)
    except SystemExit as e:
        check(f"seed {seed} refused", "STOP" in str(e))
check("cost fixed at 1.0 (logbook 164)", ls.COST == 1.0)
# hand-made cases: 3 bakers calm, one newcomer baker -> "Every baker is calm" already holds; a 4th calm baker changes no
# hypothesis polarity, so its expected gain is small and positive (p rises), and a question on an unrelated quality is 0
cases = {"ann": ({"baker"}, {"calm": True}), "bob": ({"baker"}, {"calm": True}), "cid": ({"baker"}, {"calm": True}),
         "dan": ({"baker"}, {"shy": True}), "zoe": ({"baker"}, {})}
check("no hypothesis on 'shy' reachable by one answer: EV 0", abs(ls.ev(cases, 0.3, "dan", "tall")) < 1e-9)
check("laplace", ls.laplace(3, 0) == 0.8)
with contextlib.redirect_stdout(io.StringIO()):
    out = ls.main(["--seed", "5", "--worlds", "3", "--example"])
check("strict answers of held-out people stay unknown", out["guard_S_strict_unknown"]["valid"])
check("adaptive5 asks 5 per world", out["adaptive5"]["questions"] == 15)
check("stop never asks more than the cap", out["stop"]["questions"] <= 15)
check("a stop carries its reason", "nothing useful" in out["example"]["stop"]["reason"])
with contextlib.redirect_stdout(io.StringIO()):
    ls.main(["--seed", "5", "--worlds", "1", "--cost", "0.25"])
check("post-hoc cost does not leak into the module default", ls.COST == 1.0)
print("ALL OK" if ok else "FAIL")
sys.exit(0 if ok else 1)

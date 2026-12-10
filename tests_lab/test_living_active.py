"""Logbook 159 (sandbox): the active-question trial runs offline, never touches a strict verdict, refuses any seed but
the debug seeds, and its static control takes the active ranking without the answers."""
import contextlib
import io
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import living_active as la  # noqa: E402

ok = True


def check(name, cond):
    global ok
    ok &= bool(cond)
    print(("PASS " if cond else "FAIL ") + name)


try:
    la.main(["--seed", "53", "--worlds", "1"])
    check("seed 53 refused", False)
except SystemExit as e:
    check("seed 53 refused", "STOP" in str(e))
with contextlib.redirect_stdout(io.StringIO()):
    out = la.main(["--seed", "5", "--worlds", "2", "--random-draws", "1"])
check("strict answers of held-out people stay unknown", out["strict_unknown"][0] == out["strict_unknown"][1] > 0)
check("same predictions before the questions", out["ruled"]["before"]["n"] == 16)
check("active right at least random right", out["ruled"]["active_after"]["right"] >= out["ruled"]["random_after"]["right"])
_w, initial, pool, heldout = la.split_world(5, 0)
check("32 possible questions, none on a newcomer", len(pool) == 32 and not {z for _k, z, *_ in heldout} & {p for p, *_ in pool})
print("ALL OK" if ok else "FAIL: see above")
sys.exit(0 if ok else 1)

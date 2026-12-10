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
# logbook 161-162: measurement mode
for argv, name in ((["--measure", "--seed", "53", "--worlds", "1"], "measure: seed 53 refused"),
                   (["--measure", "--seed", "59", "--worlds", "1"], "measure: seed 59 without --expect-sha refused"),
                   (["--measure", "--seed", "59", "--worlds", "1", "--example", "--expect-sha", "x"], "measure: --example refused on seed 59")):
    try:
        la.main(argv)
        check(name, False)
    except SystemExit as e:
        check(name, "STOP" in str(e))
with contextlib.redirect_stdout(io.StringIO()):
    d1 = la.main(["--measure", "--seed", "5", "--worlds", "2", "--dry-run"])
    d2 = la.main(["--measure", "--seed", "5", "--worlds", "2", "--dry-run"])
    m = la.main(["--measure", "--seed", "5", "--worlds", "2", "--expect-sha", d1["sha"]])
check("measure: content sha stable, 16 ruled + 16 coin questions", d1["sha"] == d2["sha"] and d1["kinds"]["ruled"] == 16 == d1["kinds"]["coin"])
check("measure: net = right - wrong per world", all(r["net"][k] == r[k]["ruled"]["right"] - r[k]["ruled"]["wrong"] for r in m["per_world"] for k in ("active", "static", "random")))
check("measure: A1 reading and guard S present", "reading" in m["A1"] and m["guard_S_strict_unknown"]["valid"])
check("measure: minimum gain fixed at 0.20", la.MIN_GAIN == 0.20 and m["min_gain"] == 0.20)
try:
    with contextlib.redirect_stdout(io.StringIO()):
        la.main(["--measure", "--seed", "5", "--worlds", "2", "--expect-sha", "0000000000000000"])
    check("measure: wrong sha stops", False)
except SystemExit as e:
    check("measure: wrong sha stops", "STOP" in str(e))
print("ALL OK" if ok else "FAIL: see above")
sys.exit(0 if ok else 1)

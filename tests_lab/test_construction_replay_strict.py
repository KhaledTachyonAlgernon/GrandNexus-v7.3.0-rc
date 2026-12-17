"""Logbook 276: in strict mode, an abstention of the learned pre-reader never falls back to a grammar residence write."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import construction_replay as R  # noqa: E402

fails = 0


def check(name, ok):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name)


R.STRICT = False
check("non-strict: residence sentence falls back as written", R.fallback("Ann lives in Lyon.") == "Ann lives in Lyon.")
R.STRICT = True
check("strict: residence sentence is held", R.fallback("Ann lives in Lyon.") is None)
check("strict: negated residence is held", R.fallback("Ann does not live in Lyon.") is None)
check("strict: non-residence sentence still reaches the grammar", R.fallback("Bob is a baker.") == "Bob is a baker.")
print("FAIL" if fails else "PASS: all strict-fallback checks")
sys.exit(1 if fails else 0)

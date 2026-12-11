"""Logbook 187-188 (sandbox): the revising prototype on hand-made sequences, 0 API call."""
import logging
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
logging.disable(logging.INFO)

import hypothesis_revision as HR                                  # noqa: E402

FAIL = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAIL.append(name)


def feed(vals):
    p = HR.Prototype()
    preds = []
    for i, v in enumerate(vals):
        preds.append(p.predict())
        p.observe(f"p{i}", v)
    return p, preds


p, preds = feed([True] * 3)
check("abstains before 3 cases, then adopts", preds == [None] * 3 and p.predict() == "yes")
p, _ = feed([True] * 6 + [False, False] + [True] * 4)
check("two exceptions in a row: no revision", p.history == [] and p.predict() == "yes")
p, _ = feed([True] * 6 + [False] * 3)
check("three contradictions in a row: revised", len(p.history) == 1 and p.predict() == "no"
      and p.held["support"] == 3 and p.held["counter"] == 0)
w = HR.Window()
for v in [True, False, False]:
    w.observe(v)
check("window3 majority", w.predict() == "no")
wd = HR.world_of(5, "change", 0)
s = HR.score(wd, [None] * wd["change_at"] + ["yes" if not wd["polarity"] else "no"] * (HR.N_STEPS - wd["change_at"]))
check("delay 0 when the new polarity is predicted from the change", s["delay"] == 0 and not s["censored"])
r = HR.run_world(HR.world_of(5, "trap", 1))
check("strict answers unknown and memory cases = facts", r["strict_unknown"] == HR.N_STEPS and r["cases_match"] == HR.N_STEPS)
check("seed 67 refused", 67 in HR.RESERVED)
print("ALL OK" if not FAIL else f"FAIL {len(FAIL)}: {FAIL}")
sys.exit(1 if FAIL else 0)

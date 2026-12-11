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

# logbook 189: the opt-in revision in the living memory (off by default) = the prototype
from living_open import boot_grammar                              # noqa: E402
from grandnexus.memory.induction import induce_revising          # noqa: E402
gn = boot_grammar()
lm = gn.core_modules["living_memory"]
check("revision off by default", lm.revision is False)
lm.revision = True
gn.new_session()
proto, same = HR.Prototype(), 0
wd = HR.world_of(11, "change", 3)
for i, (p_, _r, _q, v) in enumerate(wd["obs"]):
    n = wd["names"][i]
    gn.tell(HR.sentence_role(n))
    c = gn.ask(f"Is {n} calm?", detail=True)
    same += (c["conjecture"]["answer"] if c.get("conjecture") else None) == proto.predict() and c["answer"] == "unknown"
    gn.tell(HR.sentence_fact(n, v))
    proto.observe(p_, v)
check("integrated revision = prototype, strict unknown", same == HR.N_STEPS)
h = lm.hypotheses()
check("revised history kept", len(h) == 1 and len(h[0]["revised"]) == 1 and len(h[0]["revised"][0]["because_of"]) == 3)
gn.shutdown()
k = {"a": {"r"}, "b": {"r"}, "c": {"r"}, "d": {"r"}, "e": {"r"}}
hs = induce_revising(k, [("a", "q", True), ("b", "q", True), ("c", "q", True), ("d", "q", False), ("e", "q", False)], 0.3)
check("two contradictions: hesitating, not revised", hs[0]["polarity"] and hs[0]["hesitating"] == ["d", "e"] and hs[0]["revised"] == [])
print("ALL OK" if not FAIL else f"FAIL {len(FAIL)}: {FAIL}")
sys.exit(1 if FAIL else 0)

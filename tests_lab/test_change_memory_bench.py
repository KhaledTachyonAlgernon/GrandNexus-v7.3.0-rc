"""Offline checks of tools/change_memory_bench.py (logbook 286) on Claude's development example only.
The example is written by the author of T1 (circular by construction): it checks the code, not the semantics."""
import copy
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import change_memory_bench as cm  # noqa: E402

ok = True


def check(name, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + name)
    ok = ok and cond


with open(os.path.join(ROOT, "docs", "change_memory", "example_dev_set.json"), encoding="utf-8") as fh:
    data = json.load(fh)

check("dev example valid under dev rules", cm.validate(data, dev=True) == [])
check("dev example refused under the frozen-set rules (story ids, counts)", cm.validate(data, dev=False) != [])
w = cm.witnesses(data)
t1c = w["criteria"]["T1"]
check("T1 meets C1-C5 on the dev example", all(t1c[c] for c in ("C1", "C2", "C3", "C4", "C5")))
check("always-abstain stays low (V1)", w["V1"])
check("every faulty control F1-F6 is caught (V2)", w["V2"] and all(v > 0 for v in w["V2_faults_caught"].values()))
check("T0 is not perfect", w["criteria"]["T0"]["C1_exact"] != "24/24")
check("no answer text in the per-question output",
      all(set(r) == {"id", "story", "tags", "history", "verdict"} for rows in w["per_question"].values() for r in rows))
bad = copy.deepcopy(data)
bad["stories"][0]["events"][1]["target"] = "nope"
check("a dangling target is refused", any("target" in p for p in cm.validate(bad, dev=True)))
bad = copy.deepcopy(data)
bad["stories"][0]["events"].reverse()
check("a journal out of recorded order is refused", cm.validate(bad, dev=True) != [])
check("sha is stable under key order", cm.canonical_sha(json.loads(json.dumps(data, sort_keys=True))) == cm.canonical_sha(data))
print("ALL OK" if ok else "FAIL some check")
sys.exit(0 if ok else 1)

"""Offline checks of tools/chain_bench.py (logbook 289) on Claude's development stories only (seen, circular by
construction: the author of the adapter wrote them). Checks the plumbing, the adapter table and the guard, 0 API call."""
import copy
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import chain_bench as cb  # noqa: E402

ok = True


def check(name, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + name)
    ok = ok and cond


with open(os.path.join(ROOT, "docs", "chain", "dev_stories.json"), encoding="utf-8") as fh:
    data = {"stories": json.load(fh)["stories"]}
gold = {x["id"]: x["op"] for s in data["stories"] for x in s["sentences"]}
S = {s["id"]: s for s in data["stories"]}
Q = {q["id"]: (s, q) for s in data["stories"] for q in s["questions"]}


def ans(qid, readings=None, guard=True):
    s, q = Q[qid]
    a, c = cb.chain_answer(s, readings or gold, q, guard=guard)
    return cb.verdict(q, a, c), a


check("dev stories valid under dev rules", cb.validate(data, dev=True) == [])
check("dev stories refused under the test-set rules (counts)", cb.validate(data, dev=False) != [])
check("ORA (gold ops) answers every dev question right", all(ans(k)[0] == "right" for k in Q))
# adapter table (docs/h3_conventions.md)
ev, marks = cb.adapt(S["D1"], gold)
check("NONE writes nothing", all(e["id"] not in ("d1s2", "d1s5") for e in ev))
check("KEEP on S1 is a CONFIRM of the current claim", any(e["id"] == "d1s6" and e["op"] == "CONFIRM" for e in ev))
check("FORMER on S1 ends the residence with no new one", any(e["id"] == "d1s7" and e["value"] == cb.GONE for e in ev))
ev, _ = cb.adapt(S["D2"], gold)
check("CORRECT on S2 is a CORRECT (earlier value retracted, not former)",
      any(e["id"] == "d2s3" and e["op"] == "CORRECT" for e in ev))
ev, _ = cb.adapt(S["D3"], gold)
check("FORMER on S0 writes nothing", all(e["id"] != "d3s1" for e in ev))
# unread reading: nothing written; the guard turns later questions on the person into unknown
r = dict(gold, d1s4="ABSTAIN")
check("unread MOVE: no event written", all(e["id"] != "d1s4" for e in cb.adapt(S["D1"], r)[0]))
check("unread MOVE: with the guard the question is abstained, not asserted", ans("d1q3", r)[0] == "abstained_wrong")
check("unread MOVE: without the guard the old city is asserted (CH0)", ans("d1q3", r, guard=False)[0] == "asserted_wrong")
check("unread MOVE: the guard also covers earlier days (an unread sentence may be a correction)",
      ans("d1q2", r)[0] == "abstained_wrong")
check("unread MOVE: another person is untouched", ans("d1q4", r)[0] == "right")
# incompatible reading: KEEP of another city is not written and marks the person
r = dict(gold, d1s6="KEEP")
s2 = copy.deepcopy(S["D1"])
s2["sentences"][5]["city"] = "Faro"
ev, marks = cb.adapt(s2, r)
check("KEEP of another city: nothing written, person marked", all(e["id"] != "d1s6" for e in ev) and marks.get("tomas"))
# known limit: a NONE misread as SET is written (the guard cannot see it)
r = dict(gold, d2s4="SET")
check("known limit: 'has a flat' misread as SET gives a false residence", ans("d2q3", r)[0] == "asserted_wrong")
# witness parsing
check("W reply parsed (city + cites in the story)", cb.parse_w("CITY: Porto | CITES: d1s1, zz", S["D1"]) == ("porto", ["d1s1"]))
check("W unparsable reply = unknown", cb.parse_w("I think Porto", S["D1"]) == (cb.UNKNOWN, []))
check("W prompt holds only sentences up to known_at",
      "d1s7" not in cb.w_prompt(S["D1"], Q["d1q3"][1]) and "d1s4" in cb.w_prompt(S["D1"], Q["d1q3"][1]))
# fake end to end (stub replies, 0 call)
res = cb.main(["--dev", "--fake"])
check("fake run: CH = ORA = W = 12/12, T0 and ABST below", res["systems"]["CH"]["right"] == 12 and
      res["systems"]["W"]["right"] == 12 and res["systems"]["T0"]["right"] < 12 and res["systems"]["ABST"]["right"] < 12)
check("fake run: no advantage claimed on a tie", res["criteria"]["Q2_GN_brings_something_over_W"] is False)
check("sign test: 6-0 is one-sided significant", cb.sign(6, 0)["p_one_sided_first_better"] <= 0.05)
check("sign test: 4-0 is not", cb.sign(4, 0)["p_one_sided_first_better"] > 0.05)
bad = copy.deepcopy(data)
bad["stories"][0]["sentences"][0]["person"] = "Nobody"
check("a person not written in the sentence is refused", any("person" in p for p in cb.validate(bad, dev=True)))
import chain_w2 as w2  # noqa: E402
check("W' parser: markdown stars and a reasoning line before UNKNOWN",
      w2.classify("**CITY:** Porto | **CITES:** d1s1", S["D1"]) == ("city", "porto", ["d1s1"])
      and w2.classify("thinking\nUNKNOWN", S["D1"])[0] == "unknown" and w2.classify("Porto", S["D1"])[0] == "unparsable")
check("W' bounds: n°292's W counts do not establish Q2 (CH asserted 1 > 0)",
      w2.bound_tests({"n": 40, "right": 23, "asserted_wrong": 0, "abstained_wrong": 17, "right_bad_support": 0})
      ["Q2_established_worst_case"] is False)
print("ALL OK" if ok else "FAIL some check")
sys.exit(0 if ok else 1)

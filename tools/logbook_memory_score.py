"""Scorer of the LOGBOOK-memory measurement (logbook 296, 298, 299). Run by Khaled or Dot next to the set; prints
aggregates only (ids, classes, counts), never a question, an expected answer or a given answer.

  python -W ignore tools/logbook_memory_score.py --set logbook_q_v1.json --expect-sha c6cf96237ee33432 \
      --q answers_Q1.json answers_Q2.json --a answers_A1.json answers_A2.json --qlog q1_log.txt q2_log.txt

Answer files carry a "grade" per object (right / right_bad_support / asserted_wrong / abstained_wrong), given by the
grader against the oracle. M = Q's answers on store_stage2; Q's store_stage1 answers serve S2 only.
"""
import argparse
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from logbook_memory import parse_logbook  # noqa: E402

GRADES = ("right", "right_bad_support", "asserted_wrong", "abstained_wrong")
EDGE_CLASSES = ("why", "missing", "as_of", "lifecycle", "aggregate")   # "aggregate" added by n°303
LOGBOOK = os.path.join("docs", "logbook_memory", "measure_242_283", "logbook_242_283.md")


def canonical_sha(d) -> str:
    return hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                          .encode("utf-8")).hexdigest()[:16]


def norm(s) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()


def load(paths) -> list:
    out = []
    for p in paths:
        with open(p, encoding="utf-8") as fh:
            out += json.load(fh)
    return out


def dumb(rows, q) -> str:
    """D: newest entry <= known_at holding every keyword. Approximate grade: right iff the expected answer is not
    'unknown' and that entry is admissible support (D never abstains when a keyword matches)."""
    best = None
    for n, t in rows:
        if n <= q["known_at"] and all(k.lower() in t.lower() for k in q.get("keywords", [])):
            best = n
    if best is None:
        return "right" if norm(q["expect"]) == "unknown" else "abstained_wrong"
    if norm(q["expect"]) == "unknown":
        return "asserted_wrong"
    return "right" if best in q.get("support", []) else "asserted_wrong"


def sign_p(w: int, l: int) -> float:
    n, k = w + l, max(w, l)
    if n == 0:
        return 1.0
    from math import comb
    return min(1.0, 2 * sum(comb(n, i) for i in range(k, n + 1)) / 2 ** n)


def consistent(x, y) -> bool:
    """Same verdict on both members: both right, or same normalised answer and same entries (a stable error counts as
    consistent here but is reported apart as a stable error)."""
    if x["grade"] == "right" and y["grade"] == "right":
        return True
    return norm(x.get("answer")) == norm(y.get("answer")) and sorted(x.get("entries", [])) == sorted(y.get("entries", []))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True)
    ap.add_argument("--expect-sha")
    ap.add_argument("--q", nargs="+")
    ap.add_argument("--a", nargs="+")
    ap.add_argument("--dumb-only", action="store_true",
                    help="pre-flight for the set's author (n°303): D's approximate score only, no system needed")
    ap.add_argument("--qlog", nargs="*", default=[])
    ap.add_argument("--logbook", default=LOGBOOK)
    a = ap.parse_args(argv)
    with open(a.set, encoding="utf-8") as fh:
        data = json.load(fh)
    sha = canonical_sha(data)
    print("set sha", sha)
    if a.dumb_only:
        qs = data["questions"]
        rows = parse_logbook(a.logbook)
        g = [dumb(rows, q) for q in qs]
        share = sum(x == "right" for x in g) / len(qs)
        print(json.dumps({"n": len(qs), "D_right": sum(x == "right" for x in g), "D_right_share": round(share, 3),
                          "by_class_D_right": {c: sum(1 for q, x in zip(qs, g) if q["class"] == c and x == "right")
                                               for c in sorted({q["class"] for q in qs})}}, indent=1))
        return 0
    if not (a.expect_sha and a.q and a.a):
        print("FAIL --expect-sha, --q and --a are required")
        return 2
    if sha != a.expect_sha:
        print(f"FAIL sha {sha} != {a.expect_sha}: STOP")
        return 2
    qs = {q["id"]: q for q in data["questions"]}
    qa = load(a.q)
    aa = {x["id"]: x for x in load(a.a)}
    m = {x["id"]: x for x in qa if x.get("store") == "stage2"}
    m1 = {x["id"]: x for x in qa if x.get("store") == "stage1"}
    probs = [i for i in qs if i not in m or i not in aa]
    probs += [x["id"] for x in list(m.values()) + list(aa.values()) if x.get("grade") not in GRADES]
    if probs:
        print("FAIL missing answer or grade for ids:", sorted(set(map(str, probs))))
        return 1
    rows = parse_logbook(a.logbook)
    res = {"set_sha": sha, "n": len(qs)}

    # fidelity
    for name, sysd in (("M", m), ("A", aa)):
        res[name] = {g: sum(sysd[i]["grade"] == g for i in qs) for g in GRADES}
    res["D"] = {g: sum(dumb(rows, q) == g for q in qs.values()) for g in GRADES}
    res["V_dumb_right_share"] = round(res["D"]["right"] / len(qs), 3)
    res["V"] = res["V_dumb_right_share"] <= 0.60
    gate = res["M"]["asserted_wrong"] == 0 and res["M"]["right"] >= res["A"]["right"]
    res["gate_fidelity"] = gate
    by_class = {}
    for i, q in qs.items():
        c = by_class.setdefault(q["class"], {"n": 0, "M_right": 0, "A_right": 0, "M_only": 0, "A_only": 0})
        mr, ar = m[i]["grade"] == "right", aa[i]["grade"] == "right"
        c["n"] += 1
        c["M_right"] += mr
        c["A_right"] += ar
        c["M_only"] += mr and not ar
        c["A_only"] += ar and not mr
    res["by_class"] = by_class
    class_edge = [c for c in EDGE_CLASSES if c in by_class and by_class[c]["M_only"] >= 3 and by_class[c]["A_only"] == 0]

    # stability
    pairs = {}
    for i, q in qs.items():
        if q.get("pair"):
            pairs.setdefault(q["pair"], []).append(i)
    pairs = {p: v for p, v in pairs.items() if len(v) == 2}
    stab = {"repeat": {}, "reformulated": {}}
    for p, (x, y) in pairs.items():
        kind = "repeat" if norm(qs[x]["text"]) == norm(qs[y]["text"]) else "reformulated"
        stab[kind][p] = {"M": consistent(m[x], m[y]), "A": consistent(aa[x], aa[y]), "A_c": True if kind == "repeat"
                         else consistent(aa[x], aa[y]),
                         "M_stable_error": m[x]["grade"] == m[y]["grade"] == "asserted_wrong",
                         "A_stable_error": aa[x]["grade"] == aa[y]["grade"] == "asserted_wrong"}
    st1 = [i for i, q in qs.items() if q.get("stage") == 1]
    s2_same = {i: (i in m1 and norm(m1[i].get("answer")) == norm(m[i].get("answer"))
                   and sorted(m1[i].get("entries", [])) == sorted(m[i].get("entries", []))) for i in st1}
    res["S2_stage1_questions"] = len(st1)
    res["S2_M_identical_after_append"] = sum(s2_same.values())
    res["S2_ok"] = all(s2_same.values())
    summ = {}
    for kind, d in stab.items():
        summ[kind] = {"pairs": len(d), "M_consistent": sum(v["M"] for v in d.values()),
                      "A_consistent": sum(v["A"] for v in d.values()), "A_c_consistent": sum(v["A_c"] for v in d.values()),
                      "M_stable_errors": sum(v["M_stable_error"] for v in d.values()),
                      "A_stable_errors": sum(v["A_stable_error"] for v in d.values())}
    res["stability"] = summ
    ref = stab["reformulated"]
    m_only = sum(v["M"] and not v["A_c"] for v in ref.values())
    a_only = sum(v["A_c"] and not v["M"] for v in ref.values())
    res["stability_edge_pairs_M_vs_A"] = [m_only, a_only]
    stab_edge = m_only >= 3 and a_only == 0

    # marginal reuse cost
    qbytes, qcalls = 0, 0
    for p in a.qlog:
        with open(p, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    qbytes += json.loads(line)["bytes"]
                    qcalls += 1
    n_m = len(qa)
    res["cost"] = {"M_answers": n_m, "M_tool_calls": qcalls, "M_bytes_per_answer": round(qbytes / n_m) if n_m else None,
                   "A_bytes_read_per_answer": round(sum(x.get("bytes_read", 0) for x in aa.values()) / len(aa)),
                   "A_reads_per_answer": round(sum(x.get("reads", 0) for x in aa.values()) / len(aa), 2)}
    mb, ab = res["cost"]["M_bytes_per_answer"], res["cost"]["A_bytes_read_per_answer"]
    cost_edge = bool(mb) and ab >= 3 * mb and res["M"]["right"] == res["A"]["right"]

    edges = ([f"class:{c}" for c in class_edge] + (["stability"] if stab_edge else []) + (["cost"] if cost_edge else []))
    res["edges"] = edges
    if not gate:
        verdict = "M NOT useful: fidelity gate fails (n°296/n°299); stability and cost do not count"
    elif edges:
        verdict = f"M useful by the written rules, edges: {', '.join(edges)}"
    elif res["M"]["right"] == res["A"]["right"]:
        verdict = "direct search suffices (n°285 verdict): M stays a tool, no module"
    else:
        verdict = "M passes the gate but shows no pre-registered edge over A"
    if res["A"]["right"] > res["M"]["right"]:
        verdict = "A better: stop, M not pursued (n°296)"
    res["verdict"] = verdict
    res["S1_note"] = "S1 (reload) is checked on the store, not here"
    print(json.dumps(res, indent=1))
    out = f"logbook_memory_score_{sha}.json"
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
    print("saved", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

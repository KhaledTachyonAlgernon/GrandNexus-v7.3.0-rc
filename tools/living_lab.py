#!/usr/bin/env python
"""
Living bench, lab version (logbook 79), offline, 0 API call. Pre-registered criteria C0-C2 are printed at the end.

The bench gives no structure: each fact sentence of a world v2 (tools/living_bench.py) is read by GrandNexus's own
premise extractor, and the memories are fed with what it extracts (atoms such as is(bob,chess_player),
live(alice,in_lyon), universal rules). Only knowledge given: "live" is single-valued. Every pipeline ends in the same
reference engine (strict).
  concat            every sentence so far + the question, read by the grammar pathway
  overlap           the 6 sentences sharing most words with the question (recency on ties), same pathway
  bfs+script        trivial structured control: breadth-first search over the extracted triples ("is" questions),
                    a ten-line succession script ("live" questions: latest value, negation of the older ones)
  graph+episodic    2025 InMemoryGraphEngine (find_paths) for "is" questions, repaired EpisodicMemory for "live" ones
  semantic+episodic 2025 SemanticMemory (relations walked from the person), same split

  python tools/living_lab.py --seed 7 --worlds 40 --sessions 12
"""
from __future__ import annotations

import argparse
import json
import logging
import pathlib
import sys
import time
from math import comb

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from living_bench import KINDS_V2, WorldV2, words                                         # noqa: E402

PIPELINES = ("concat", "overlap", "bfs+script", "graph+episodic", "semantic+episodic")
from grandnexus.memory.living import ATOM, Structured, verdict                         # noqa: E402,F401
# (moved to grandnexus/memory/living.py in logbook 102, unchanged; re-exported here for the tools and tests)


def node(x: str) -> str:
    return x.lower().replace(" ", "_")


def sign_test(w: int, l: int) -> float:
    n = w + l
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(0, min(w, l) + 1)) / 2 ** n)


def expected_structure(meta) -> tuple:
    """The generator's structure of a fact, its names written as the extractor writes constants (lower case, articles
    dropped, words lemmatised the same way in statements and questions: "Tours" -> tour). Found on the debug seed 5,
    before the measurement of logbook 79: comparing with the raw names flagged 8/160 facts that only differ by this
    normalisation, which questions share (logbook 80)."""
    from grandnexus.cognition.perception.premise_extractor import term
    t = lambda x: term(x.lower().split())
    a, rel, b, pol = meta
    if rel == "instance_of":
        return ("fact", f"is({t(a)},{t(b)})")
    if rel == "lives in":
        return ("fact", f"live({t(a)},in_{t(b)})")
    return ("univ", t(a), t(b), not pol)                 # is_a / has_property: category, object, negated



def run_world(world: WorldV2, extractor, reasoner, surface=None) -> tuple:
    """surface: optional function (canonical fact, its structure, session) -> the text actually given to GrandNexus
    (phase A, logbook 81: paraphrases); None = the canonical sentence, as measured in logbook 80."""
    st = Structured()
    history: list = []
    rows, fidelity = [], [0, 0]
    for s, (facts, questions) in enumerate(world.sessions):
        st.new_session()
        for f in facts:
            text = surface(f, world.meta[f], s) if surface else f
            history.append((s, text))
            ex = extractor.extract(text)
            items = [("fact", a) for a in ex.facts] + [("univ", u["category"], u["clause"].obj, u["clause"]) for u in ex.universals]
            exp = expected_structure(world.meta[f])
            got = [("fact", it[1]) if it[0] == "fact" else ("univ", it[1], it[2], it[3].negated) for it in items]
            fidelity[0] += got == [exp]
            fidelity[1] += 1
            for it in items:
                st.add(it)
        for kind, q, gold in questions:
            goals = extractor.extract(q).goals
            goal = goals[0] if goals else ""
            m = ATOM.match(goal)
            ctx_text = {"concat": [f for _, f in history],
                        "overlap": [f for _, _, f in sorted((-len(words(f) & words(q)), -t, f) for t, f in history)[:6]]}
            for name, c in ctx_text.items():
                r = reasoner.answer(" ".join(c + [q]), mode="grammar")
                rows.append({"kind": kind, "gold": gold, "pipeline": name, "answer": r.get("answer"), "facts": len(c)})
            for name in ("bfs+script", "graph+episodic", "semantic+episodic"):
                if not m:
                    items, ans = [], "unknown"
                else:
                    _neg, rel, a, b = m.groups()
                    if rel == "live":
                        items = st.live_trivial(a) if name == "bfs+script" else st.live_episodic(goal)
                    else:
                        items = {"bfs+script": st.path_trivial, "graph+episodic": st.path_graph,
                                 "semantic+episodic": st.path_semantic}[name](a, b)
                    ans = verdict(items, goal)
                rows.append({"kind": kind, "gold": gold, "pipeline": name, "answer": ans, "facts": len(items)})
    return rows, fidelity


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--worlds", type=int, default=40)
    ap.add_argument("--sessions", type=int, default=12)
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args(argv)
    logging.disable(logging.CRITICAL)
    from grandnexus.cognition.perception.premise_extractor import PremiseExtractor
    from grandnexus.cognition.reasoning.text_reasoner import TextReasoner
    extractor, reasoner = PremiseExtractor(), TextReasoner()
    rows, fid = [], [0, 0]
    for w in range(a.worlds):
        r, f = run_world(WorldV2(a.seed * 1000 + w, a.sessions, 5, 3), extractor, reasoner)
        rows += r
        fid[0] += f[0]
        fid[1] += f[1]
    n = len(rows) // len(PIPELINES)
    print(f"world v2, seed {a.seed}: {a.worlds} worlds x {a.sessions} sessions, {n} questions")
    c0 = fid[0] / max(1, fid[1])
    print(f"C0 extraction: {fid[0]}/{fid[1]} facts extracted with the generator's structure ({100 * c0:.2f}%) -> {'PASS' if c0 >= 0.99 else 'FAIL'}")
    summ = {}
    print(f"\n{'pipeline':18} {'right':>7} " + " ".join(f"{k:>10}" for k in KINDS_V2) + f" {'asserted err':>13} {'facts/q':>8}")
    for p in PIPELINES:
        rs = [r for r in rows if r["pipeline"] == p]
        right = sum(r["answer"] == r["gold"] for r in rs)
        per = {k: (sum(r["answer"] == r["gold"] for r in rs if r["kind"] == k), sum(r["kind"] == k for r in rs)) for k in KINDS_V2}
        asserted = sum(r["answer"] in ("yes", "no", "contradictory") and r["answer"] != r["gold"] for r in rs)
        facts = sum(r["facts"] for r in rs) / max(1, len(rs))
        summ[p] = {"right": right, "n": len(rs), "pct": round(100 * right / max(1, len(rs)), 2), "asserted_errors": asserted,
                   "facts_per_question": round(facts, 2), "per_kind": per}
        print(f"{p:18} {summ[p]['pct']:6.1f}% " + " ".join(f"{c:>4}/{k:<5}" for c, k in per.values()) + f" {asserted:>13} {facts:>8.2f}")
    by = {p: [r for r in rows if r["pipeline"] == p] for p in PIPELINES}
    ok = lambda r: r["answer"] == r["gold"]
    print()
    crit = {"C0": c0 >= 0.99}
    for p in ("graph+episodic", "semantic+episodic"):
        tests = {}
        for c in ("concat", "overlap"):
            w = sum(ok(x) and not ok(y) for x, y in zip(by[p], by[c]))
            l = sum(ok(y) and not ok(x) for x, y in zip(by[p], by[c]))
            tests[c] = (w, l, sign_test(w, l))
            print(f"paired {p:18} vs {c:8}: only {p} right {w:>3} | only {c} right {l:>3} | sign test p = {sign_test(w, l):.2g}")
        c1 = (summ[p]["pct"] >= 95 and summ[p]["asserted_errors"] == 0 and summ[p]["facts_per_question"] <= 0.2 * summ["concat"]["facts_per_question"]
              and all(t[0] > t[1] and t[2] < 0.05 for t in tests.values()))
        c2 = summ[p]["pct"] >= summ["bfs+script"]["pct"] - 1 and summ[p]["asserted_errors"] <= summ["bfs+script"]["asserted_errors"]
        crit[f"C1 {p}"], crit[f"C2 {p}"] = c1, c2
        summ[p]["paired"] = {c: {"only_this_right": t[0], "only_control_right": t[1], "p": t[2]} for c, t in tests.items()}
    print()
    for k, v in crit.items():
        print(f"{k:24} {'PASS' if v else 'FAIL'}")
    out = {"args": vars(a), "fidelity": {"exact": fid[0], "facts": fid[1]}, "summary": summ, "criteria": crit}
    if not a.no_write:
        d = ROOT / "tests_lab" / "resultats" / "living"
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"living_lab_{time.strftime('%Y-%m-%d_%H%M%S')}.json"
        path.write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
        print(f"\nwritten: {path.relative_to(ROOT)}")
    return out


if __name__ == "__main__":
    main()

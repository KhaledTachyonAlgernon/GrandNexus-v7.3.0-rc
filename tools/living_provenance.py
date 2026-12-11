#!/usr/bin/env python
"""
Track M-P (logbook 130, pre-registered): provenance after reload. Offline, 0 API call, $0.
Nothing of the worlds is printed or written for a measured seed (only counts and the content sha); --debug prints the
failures, and is refused outside the debug seeds 5 and 11.

Data: world v2 (tools/living_bench.py), 5 facts and 3 questions per session, worlds seed*1000+w.
  (a) main       grammar reader, canonical sentences, one tell per sentence
  (b) secondary  translator reader with the scripted translator (tests_lab/scripted_translator.py), level 2 surfaces,
                 paraphraser 2, ontology 2, one tell per session (as check_b of tools/living_profile.py)
Per session: tell its facts, save, load into a NEW boot(profile="living"), ask the session's questions of the reloaded
instance with detail=True (the system's support) and of the never-reloaded instance (P1 identity).
Criteria (logbook 130), on D = questions with gold yes/no, after reload; a wrong verdict fails every criterion:
  P1  every cited source is a told sentence (b: a quote found in its session's text) of that session, and the support
      after reload = the support of the never-reloaded instance                                    100%
  P2  the cited sentences alone, in their original order and sessions, in an empty memory: same verdict   >= 98%
  P3  the support contains a valid proof path (one of several suffices)        >= 95% on D_chain and on D_res
  P4  |support| <= |smallest valid path in it| + 1                                                  >= 95% of D
  P5  D_move (update_old): cited old and new residences replayed alone: old? no, new? yes; swapped: yes, no  >= 95%
Controls scored by P2-P4: C_all (every told sentence), C_words (k most word-sharing, k = system support size, ties to
the latest), C_latest (D_res: the latest residence sentence). Sign test system vs C_words on P2&P3&P4, p < 0.01.

  python -W ignore tools/living_provenance.py --seed 5 --worlds 5 --debug        # development (debug seeds only)
  python -W ignore tools/living_provenance.py --seed 41 --worlds 20 --dry-run    # content sha and counts
  python -W ignore tools/living_provenance.py --seed 41 --worlds 20 --expect-sha <sha>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import pathlib
import re
import shutil
import sys
import tempfile
import time
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests_lab"))

from living_bench import CLASSES, DEBUG_SEEDS, ROLES, WorldV2                                  # noqa: E402

RESULTS_DIR = ROOT / "tests_lab" / "resultats" / "living"
CHAIN_KINDS, RES_KINDS = ("recall", "chain", "chain2"), ("update_new", "update_old")
LEVEL, PARA_VERSION, ONTOLOGY = 2, 2, 2


def norm(s: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", s.lower()).split())


def words(s: str) -> set:
    return set(norm(s).split())


# ---------------------------------------------------------------------------------------------------------- data
def world_data(seed: int, w: int, sessions: int) -> tuple:
    """(world, surfaces): surfaces[s] = (texts of the facts of session s at level 2, questions)."""
    from living_lab_language import surfaces
    world = WorldV2(seed * 1000 + w, sessions, 5, 3)
    return world, surfaces(world, LEVEL, seed * 1000 + w, PARA_VERSION)


def content_sha(seed: int, n_worlds: int, sessions: int) -> tuple:
    """Content sha of (a) and (b): every fact, its level-2 surface, every (kind, question, gold), in order."""
    rows, nf, kinds = [], 0, Counter()
    for w in range(n_worlds):
        world, sur = world_data(seed, w, sessions)
        for s, (facts, qs) in enumerate(world.sessions):
            rows.append([w, s, facts, sur[s][0], qs])
            nf += len(facts)
            kinds.update(f"{k}:{g}" for k, _q, g in qs)
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()[:16], nf, kinds


# ---------------------------------------------------------------------------------------------------------- boot
def boot_reader(reader: str):
    from grandnexus.boot import boot
    if reader == "grammar":
        return boot(log_level=logging.CRITICAL, llm="off", profile="living")
    import grandnexus.llm_interface.translator_v5 as T
    from scripted_translator import Scripted
    T.SLEEP = lambda s: None
    gn = boot(log_level=logging.CRITICAL, llm="off", profile="living", living_reader="translator",
              nx_translator=T.Translator(client=Scripted()), living_config="legacy")   # logbook 186: as measured
    gn.core_modules["living_memory"].ontology = ONTOLOGY
    return gn


def lm_of(gn):
    return gn.core_modules["living_memory"]


# ---------------------------------------------------------------------------------------------------------- gold
class Told:
    """The told sentences of one world up to now, each with its session, its order, its canonical fact and meta."""

    def __init__(self) -> None:
        self.rows: list = []                      # (order, session, unit text, canonical fact)

    def add(self, session: int, unit: str, fact: str) -> None:
        self.rows.append((len(self.rows), session, unit, fact))

    def facts_of(self, units: list) -> list:
        """Support units (dicts with session and sentence) -> told rows; a unit no told row matches gives None."""
        out = []
        for u in units:
            hit = [r for r in self.rows if r[1] == u["session"] and norm(u["sentence"]) and norm(u["sentence"]) in norm(r[2])]
            out.append(hit[0] if hit else None)
        return out


def parse_question(q: str):
    m = re.match(r"Does (\w+) live in (\w+)\?$", q)
    if m:
        return "res", m.group(1), m.group(2)
    m = re.match(r"Is (\w+) (?:an? )?(.+)\?$", q)
    return ("is", m.group(1), m.group(2)) if m else (None, None, None)


def smallest_valid_path(question: str, rows: list, told: Told, meta: dict):
    """Size of the smallest valid proof path contained in the cited rows (logbook 130), or None."""
    kind, p, x = parse_question(question)
    cited = [r for r in rows if r is not None]
    facts = {r[3] for r in cited}
    m = {f: meta[f] for f in facts}
    if kind == "is":
        if x in ROLES or x in CLASSES:
            if (p, "instance_of", x) in {(a, b, c) for a, b, c, _ in m.values()}:
                return 1
            return None
        best = None
        roles = [c for a, b, c, _ in m.values() if a == p and b == "instance_of"]
        for r in roles:
            if any(a == r and b == "has_property" and c == x for a, b, c, _ in m.values()):
                best = 2 if best is None else min(best, 2)
            for cl in [c for a, b, c, _ in m.values() if a == r and b == "is_a"]:
                if any(a == cl and b == "has_property" and c == x for a, b, c, _ in m.values()):
                    best = 3 if best is None else min(best, 3)
        return best
    if kind == "res":
        res = [r for r in told.rows if meta[r[3]][0] == p and meta[r[3]][1] == "lives in"]
        if not res:
            return None
        cur = meta[res[-1][3]][2]
        city = lambda r: meta[r[3]][2]                                            # noqa: E731
        cited_res = [r for r in cited if meta[r[3]][0] == p and meta[r[3]][1] == "lives in"]
        if x == cur:
            last_other = max([r[0] for r in res if city(r) != cur], default=-1)
            return 1 if any(city(r) == cur and r[0] > last_other for r in cited_res) else None
        last_x = max([r[0] for r in res if city(r) == x], default=None)
        if last_x is None:
            return None
        ok_old = any(city(r) == x for r in cited_res)
        ok_new = any(city(r) == cur and r[0] > last_x for r in cited_res)
        return 2 if ok_old and ok_new else None
    return None


# ---------------------------------------------------------------------------------------------------------- replay
def replay(reader: str, units: list, questions: list) -> list:
    """Tell only these units (session, sentence), in this order, to an empty memory; the verdicts of the questions."""
    gn = boot_reader(reader)
    try:
        if reader == "grammar":
            for u in units:
                gn.tell(u["sentence"], session=u["session"])
        else:
            by = []
            for u in units:
                if by and by[-1][0] == u["session"]:
                    by[-1][1].append(u["sentence"])
                else:
                    by.append((u["session"], [u["sentence"]]))
            for s, sents in by:
                gn.tell(" ".join(x.rstrip(".") + "." for x in sents), session=s)
        if lm_of(gn).session < 0:
            gn.new_session()
        return [gn.ask(q) for q in questions]
    finally:
        gn.shutdown()


def p5_check(reader: str, question: str, rows: list, told: Told, meta: dict) -> bool:
    """D_move: the cited old and new residences, replayed alone in both orders, give the fixed verdicts."""
    _k, p, old = parse_question(question)
    res = [r for r in told.rows if meta[r[3]][0] == p and meta[r[3]][1] == "lives in"]
    cur = meta[res[-1][3]][2]
    cited = [r for r in rows if r is not None and meta[r[3]][0] == p and meta[r[3]][1] == "lives in"]
    o = [r for r in cited if meta[r[3]][2] == old]
    n = [r for r in cited if meta[r[3]][2] == cur]
    if not o or not n:
        return False
    o, n = o[-1], n[-1]
    qs = [f"Does {p} live in {old}?", f"Does {p} live in {cur}?"]
    unit = lambda r, s: {"session": s, "sentence": r[2]}                          # noqa: E731
    straight = replay(reader, [unit(o, o[1]), unit(n, n[1])], qs)
    swapped = replay(reader, [unit(n, o[1]), unit(o, n[1])], qs)
    return straight == ["no", "yes"] and swapped == ["yes", "no"]


# ---------------------------------------------------------------------------------------------------------- run
def run_world(reader: str, world, sur, debug: bool = False) -> list:
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="prov_"))
    gn, told, out = boot_reader(reader), Told(), []
    meta = world.meta
    try:
        for s, (facts, qs) in enumerate(world.sessions):
            gn.new_session()
            if reader == "grammar":
                for f in facts:
                    gn.tell(f)
                    told.add(s, f, f)
            else:
                texts = sur[s][0]
                if texts:
                    gn.tell(" ".join(texts))
                for f, t in zip(facts, texts):
                    told.add(s, t, f)
            if not qs:
                continue
            gn.save(tmp / "memory.json")
            gn2 = boot_reader(reader)
            gn2.load(tmp / "memory.json")
            sources = lm_of(gn2).sources
            for kind, q, gold in qs:
                d2 = gn2.ask(q, detail=True)
                d1 = gn.ask(q, detail=True)
                out.append(score(reader, kind, q, gold, d1, d2, sources, told, meta, debug))
            gn2.shutdown()
    finally:
        gn.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def score_support(reader: str, kind: str, q: str, gold: str, support: list, told: Told, meta: dict) -> dict:
    rows = told.facts_of(support)
    path = smallest_valid_path(q, rows, told, meta) if None not in rows else None
    p2 = bool(support) and replay(reader, support, [q]) == [gold]
    return {"p2": p2, "p3": path is not None, "p4": path is not None and len(support) <= path + 1, "n": len(support)}


def controls(reader: str, kind: str, q: str, gold: str, k: int, told: Told, meta: dict) -> dict:
    units = [{"session": r[1], "sentence": r[2]} for r in told.rows]
    out = {"C_all": score_support(reader, kind, q, gold, units, told, meta)}
    qw = words(q)
    ranked = sorted(told.rows, key=lambda r: (len(qw & words(r[2])), r[0]), reverse=True)[:max(1, k)]
    ranked.sort(key=lambda r: r[0])
    out["C_words"] = score_support(reader, kind, q, gold, [{"session": r[1], "sentence": r[2]} for r in ranked], told, meta)
    if kind in RES_KINDS:
        _k, p, _x = parse_question(q)
        res = [r for r in told.rows if meta[r[3]][0] == p and meta[r[3]][1] == "lives in"]
        out["C_latest"] = score_support(reader, kind, q, gold, [{"session": r[1], "sentence": r[2]} for r in res[-1:]],
                                        told, meta)
    return out


def score(reader, kind, q, gold, d1, d2, sources, told, meta, debug) -> dict:
    row = {"kind": kind, "gold": gold, "answer": d2["answer"], "answer_never_reloaded": d1["answer"],
           "n_support": len(d2.get("support", [])), "support_complete": d2.get("support_complete")}
    if gold not in ("yes", "no"):
        return row
    sup = d2.get("support", [])
    right = d2["answer"] == gold
    srcs = {(x["journal"], x["session"]) : x["text"] for x in sources}
    exists = all((u["journal"], u["session"]) in srcs and norm(u["sentence"]) in norm(srcs[(u["journal"], u["session"])])
                 for u in sup)
    row["p1"] = right and bool(sup) and exists and sup == d1.get("support")
    s = score_support(reader, kind, q, gold, sup, told, meta) if right and sup else {"p2": False, "p3": False, "p4": False}
    row.update({k: right and s[k] for k in ("p2", "p3", "p4")})
    if kind == "update_old":
        rows = told.facts_of(sup)
        row["p5"] = right and None not in rows and p5_check(reader, q, rows, told, meta)
    row["controls"] = controls(reader, kind, q, gold, len(sup), told, meta)
    if debug and not all(row.get(k, True) for k in ("p1", "p2", "p3", "p4", "p5")):
        print(f"    FAIL {kind} {q} gold={gold} got={d2['answer']} support={sup} "
              f"{ {k: row.get(k) for k in ('p1', 'p2', 'p3', 'p4', 'p5')} }")
    return row


def sign_test(w: int, l: int) -> float:
    from math import comb
    n = w + l
    if n == 0:
        return 1.0
    k = min(w, l)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def summarise(rows: list) -> dict:
    D = [r for r in rows if r["gold"] in ("yes", "no")]
    Dc = [r for r in D if r["kind"] in CHAIN_KINDS]
    Dr = [r for r in D if r["kind"] in RES_KINDS]
    Dm = [r for r in D if r["kind"] == "update_old"]
    rate = lambda xs, k: (sum(bool(x.get(k)) for x in xs), len(xs))               # noqa: E731
    pct = lambda a: round(100 * a[0] / a[1], 2) if a[1] else None                   # noqa: E731
    out = {"D": len(D), "D_chain": len(Dc), "D_res": len(Dr), "D_move": len(Dm),
           "right_after_reload": rate([dict(x, ok=x["answer"] == x["gold"]) for x in D], "ok"),
           "same_verdict_never_reloaded": sum(r["answer"] == r["answer_never_reloaded"] for r in rows), "questions": len(rows),
           "P1": rate(D, "p1"), "P2": rate(D, "p2"), "P3_chain": rate(Dc, "p3"), "P3_res": rate(Dr, "p3"),
           "P4": rate(D, "p4"), "P5": rate(Dm, "p5")}
    out["pass"] = {"P1": out["P1"][0] == out["P1"][1] and out["P1"][1] > 0,
                   "P2": (pct(out["P2"]) or 0) >= 98, "P3": (pct(out["P3_chain"]) or 0) >= 95 and (pct(out["P3_res"]) or 0) >= 95,
                   "P4": (pct(out["P4"]) or 0) >= 95, "P5": (pct(out["P5"]) or 0) >= 95}
    ctl = {}
    for c in ("C_all", "C_words", "C_latest"):
        xs = [r["controls"][c] for r in D if c in r.get("controls", {})]
        ctl[c] = {"n": len(xs), "P2": sum(x["p2"] for x in xs), "P3": sum(x["p3"] for x in xs), "P4": sum(x["p4"] for x in xs),
                  "all3": sum(x["p2"] and x["p3"] and x["p4"] for x in xs)}
    out["controls"] = ctl
    sys_ok = [bool(r.get("p2") and r.get("p3") and r.get("p4")) for r in D]
    cw_ok = [bool(r["controls"]["C_words"]["p2"] and r["controls"]["C_words"]["p3"] and r["controls"]["C_words"]["p4"]) for r in D]
    w = sum(a and not b for a, b in zip(sys_ok, cw_ok))
    l = sum(b and not a for a, b in zip(sys_ok, cw_ok))
    out["sign_test_vs_C_words"] = {"system_only": w, "C_words_only": l, "p": sign_test(w, l)}
    out["pass"]["sign_test"] = w > l and out["sign_test_vs_C_words"]["p"] < 0.01
    unk = [r for r in rows if r["gold"] == "unknown"]
    out["gold_unknown"] = {"n": len(unk), "answered_unknown": sum(r["answer"] == "unknown" for r in unk),
                           "with_support": sum(r["n_support"] > 0 for r in unk)}
    out["support_incomplete"] = sum(r["support_complete"] is False for r in D)
    return out


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--worlds", type=int, default=20)
    ap.add_argument("--sessions", type=int, default=12)
    ap.add_argument("--readers", default="grammar,translator", help="(a) grammar, (b) translator (scripted)")
    ap.add_argument("--expect-sha", help="refuse to run if the content sha differs")
    ap.add_argument("--dry-run", action="store_true", help="print the content sha and the counts, run nothing")
    ap.add_argument("--debug", action="store_true", help="print the failures (debug seeds only)")
    a = ap.parse_args(argv)
    if a.debug and a.seed not in DEBUG_SEEDS:
        raise SystemExit(f"STOP: --debug prints items; only on the debug seeds {DEBUG_SEEDS}")
    sha, nf, kinds = content_sha(a.seed, a.worlds, a.sessions)
    print(f"track M-P (logbook 130): seed {a.seed}, {a.worlds} worlds x {a.sessions} sessions, {nf} facts, "
          f"{sum(kinds.values())} questions {dict(sorted(kinds.items()))}, content sha {sha}; 0 API call")
    if a.dry_run:
        return {"sha": sha, "facts": nf, "kinds": dict(kinds)}
    if a.expect_sha and a.expect_sha != sha:
        raise SystemExit(f"STOP: content sha {sha} is not the expected {a.expect_sha}")
    t0, result = time.time(), {}
    for reader in a.readers.split(","):
        rows = []
        for w in range(a.worlds):
            world, sur = world_data(a.seed, w, a.sessions)
            rows += run_world(reader, world, sur, a.debug)
        summ = summarise(rows)
        result[reader] = summ
        print(f"  ({'a' if reader == 'grammar' else 'b'}) {reader}: D {summ['D']} (chain {summ['D_chain']}, res {summ['D_res']}, "
              f"move {summ['D_move']}); right {summ['right_after_reload'][0]}/{summ['right_after_reload'][1]}; "
              f"P1 {summ['P1']} P2 {summ['P2']} P3 chain {summ['P3_chain']} res {summ['P3_res']} P4 {summ['P4']} P5 {summ['P5']}")
        print(f"      controls {json.dumps(summ['controls'])}")
        print(f"      sign test vs C_words {summ['sign_test_vs_C_words']}; gold unknown {summ['gold_unknown']}; "
              f"support incomplete {summ['support_incomplete']}")
        print(f"      PASS {summ['pass']}")
    out = {"track": "M-P", "logbook": 130, "args": vars(a), "content_sha": sha, "facts": nf, "kinds": dict(kinds),
           "result": result, "seconds": round(time.time() - t0, 1)}
    if not a.debug:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        path = RESULTS_DIR / f"living_provenance_seed{a.seed}_{time.strftime('%Y-%m-%d_%H%M%S')}.json"
        path.write_text(json.dumps(out, indent=1), encoding="utf-8")
        print(f"  result: {path.relative_to(ROOT)}")
    return out


if __name__ == "__main__":
    main()

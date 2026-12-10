#!/usr/bin/env python
"""
Track Q (logbook 135, pre-registered): open questions on the living profile. Offline, 0 API call, $0.
Nothing of the worlds is printed or written for a measured seed (only counts and the content sha); --debug prints the
failures, and is refused outside the debug seeds 5 and 11.

Data: world v2 (tools/living_bench.py), 12 sessions, 5 facts and 3 yes/no questions per session, worlds seed*1000+w,
unchanged. The open questions are drawn by a separate generator seeded seed*1000+w+500000: 2 per session from session 2,
kind uniform over the 5 kinds, the person / city / quality drawn among those named in a sentence told so far (at most
20 draws, else no question). Gold: computed from the world's own records (world.meta of the sentences told up to the
question's session), by code that uses neither the memory nor the engine.
Per session (grammar reader, one tell per sentence): tell the facts, ask the yes/no questions, then the open questions.
Criteria (logbook 135), every open question counted:
  O1  exact set (values and polarities) >= 95%
  O2  0 asserted error (an element outside the gold set; a completeness claim cannot be made by the interface)
  O3  every element: non-empty support, and its sentences alone, in their sessions, in an empty memory, give the
      element's polarity to the ground yes/no question                                                   100%
  O3p (added by logbook 153, reported, no criterion; O3 above stays the criterion as measured in n°137): every
      element: its cited sentences alone, in their sessions, in an empty memory, give back that element (value and
      polarity) to the open question itself (for "where before": a proof that the person no longer lives there is
      not enough; the replay must rebuild the former residence)
  O4  the yes/no verdicts equal those of the code of logbook 133 (main c46c702), run without open questions  100%
  O5  system beats C_words on exact set, two-sided exact sign test on the discordant questions, p < 0.05
Controls: C_words (word co-occurrence over the told sentences), C_empty (always "I don't know").

  python -W ignore tools/living_open.py --seed 5 --worlds 5 --debug          # development (debug seeds only)
  python -W ignore tools/living_open.py --seed 43 --worlds 20 --dry-run      # content sha and counts
  python -W ignore tools/living_open.py --seed 43 --worlds 20 --expect-sha <sha>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import pathlib
import random
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from living_bench import ADJS, CITIES, CLASSES, DEBUG_SEEDS, ROLES, WorldV2, article                # noqa: E402

RESULTS_DIR = ROOT / "tests_lab" / "resultats" / "living"
OPEN_KINDS = ("where_now", "where_before", "who_lives", "what_is", "who_is")
BASELINE = "c46c702"                    # main after logbook 133: the yes/no verdicts O4 compares with


def node(x: str) -> str:
    return x.lower().replace(" ", "_")


# ---------------------------------------------------------------------------------------------------------- data
def told_upto(world, s: int) -> list:
    """The canonical sentences told in sessions 0..s, in order, as (session, sentence)."""
    return [(t, f) for t in range(s + 1) for f in world.sessions[t][0]]


def named(world, told: list) -> tuple:
    people = list(dict.fromkeys(world.meta[f][0] for _t, f in told if world.meta[f][1] in ("instance_of", "lives in")))
    cities = list(dict.fromkeys(world.meta[f][2] for _t, f in told if world.meta[f][1] == "lives in"))
    adjs = list(dict.fromkeys(world.meta[f][2] for _t, f in told if world.meta[f][1] == "has_property"))
    return people, cities, adjs


def gold_unary(world, told: list, person: str) -> set:
    """{(name, polarity)} of every role, class or quality that follows for person from the told sentences."""
    roles = {r for _t, f in told for (p, rel, r, _pol) in [world.meta[f]] if rel == "instance_of" and p == person}
    cls = {c for _t, f in told for (r, rel, c, _pol) in [world.meta[f]] if rel == "is_a" and r in roles}
    subj = roles | cls
    props = {(a, "yes" if pol else "no") for _t, f in told for (x, rel, a, pol) in [world.meta[f]]
             if rel == "has_property" and x in subj}
    return {(node(x), "yes") for x in subj} | {(node(a), p) for a, p in props}


def residences(world, told: list, person: str) -> list:
    return [world.meta[f][2] for _t, f in told if world.meta[f][1] == "lives in" and world.meta[f][0] == person]


def gold_of(world, told: list, kind: str, arg: str) -> list:
    if kind in ("where_now", "where_before"):
        res = residences(world, told, arg)
        if kind == "where_now":
            return [(node(res[-1]), "yes")] if res else []
        return sorted({(node(c), "no") for c in res[:-1] if c != res[-1]}) if res else []
    people = named(world, told)[0]
    if kind == "who_lives":
        return sorted((node(p), "yes") for p in people if residences(world, told, p)[-1:] == [arg])
    if kind == "what_is":
        return sorted(gold_unary(world, told, arg))
    return sorted((node(p), pol) for p in people for (a, pol) in gold_unary(world, told, p) if a == node(arg))


def question_text(kind: str, arg: str) -> str:
    return {"where_now": f"Where does {arg} live?", "where_before": f"Where did {arg} live before?",
            "who_lives": f"Who lives in {arg}?", "what_is": f"What is {arg}?", "who_is": f"Who is {arg}?"}[kind]


def open_questions(world, seed: int, w: int, sessions: int) -> list:
    """[(session, kind, question, gold)] drawn by the separate generator (logbook 135)."""
    rng = random.Random(seed * 1000 + w + 500000)
    out = []
    for s in range(2, sessions):
        told = told_upto(world, s)
        people, cities, adjs = named(world, told)
        for _ in range(2):
            kind = rng.choice(OPEN_KINDS)
            pool = cities if kind == "who_lives" else adjs if kind == "who_is" else people
            arg = None
            for _try in range(20):
                cand = rng.choice(CITIES if kind == "who_lives" else ADJS if kind == "who_is" else world.people)
                if cand in pool:
                    arg = cand
                    break
            if arg is not None:
                out.append((s, kind, question_text(kind, arg), gold_of(world, told, kind, arg)))
    return out


def world_data(seed: int, w: int, sessions: int) -> tuple:
    world = WorldV2(seed * 1000 + w, sessions, 5, 3)
    return world, open_questions(world, seed, w, sessions)


def content_sha(seed: int, n_worlds: int, sessions: int) -> tuple:
    rows, nf, kinds, nyn, empty = [], 0, Counter(), 0, 0
    for w in range(n_worlds):
        world, oq = world_data(seed, w, sessions)
        for s, (facts, qs) in enumerate(world.sessions):
            rows.append([w, s, facts, qs, [list(map(list, (k, q))) + [g] for (t, k, q, g) in oq if t == s]])
            nf += len(facts)
            nyn += len(qs)
        kinds.update(k for _s, k, _q, _g in oq)
        empty += sum(not g for *_x, g in oq)
    sha = hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()[:16]
    return sha, nf, nyn, kinds, empty


# ---------------------------------------------------------------------------------------------------------- system
def boot_grammar():
    from grandnexus.boot import boot
    logging.disable(logging.INFO)
    return boot(log_level=logging.CRITICAL, llm="off", profile="living")


def ground_question(kind: str, person_or_value: str, value: str) -> str:
    if kind in ("where_now", "where_before", "who_lives"):
        return f"Does {person_or_value.capitalize()} live in {value.capitalize()}?"
    words = value.replace("_", " ")
    art = article(words) + " " if words in ROLES or words in CLASSES else ""
    return f"Is {person_or_value.capitalize()} {art}{words}?"


def replay(units: list, question: str) -> str:
    gn = boot_grammar()
    try:
        for u in units:
            gn.tell(u["sentence"], session=u["session"])
        if gn.core_modules["living_memory"].session < 0:
            gn.new_session()
        return gn.ask(question)
    finally:
        gn.shutdown()


def replay_open(units: list, question: str) -> list:
    """Logbook 153: the cited sentences alone, in their sessions, in an empty memory -> the (value, polarity) elements
    of the open question itself."""
    gn = boot_grammar()
    try:
        for u in units:
            gn.tell(u["sentence"], session=u["session"])
        if gn.core_modules["living_memory"].session < 0:
            gn.new_session()
        return [(e["value"], e["polarity"]) for e in gn.ask(question, detail=True)["answers"]]
    finally:
        gn.shutdown()


def element_pairs(kind: str, arg: str, elems: list) -> list:
    """System elements -> (subject, value, polarity) for the ground question."""
    out = []
    for e in elems:
        if kind == "who_lives":
            out.append((e["value"], node(arg), e["polarity"]))
        elif kind == "who_is":
            out.append((e["value"], node(arg), e["polarity"]))
        else:
            out.append((node(arg), e["value"], e["polarity"]))
    return out


# ---------------------------------------------------------------------------------------------------------- controls
CITY_W = {c.lower() for c in CITIES}


def c_words(kind: str, arg: str, told: list, people: list) -> list:
    sents = [f for _t, f in told]
    toks = lambda f: re.findall(r"\w+", f.lower())                                     # noqa: E731
    if kind in ("where_now", "where_before"):
        cities = [c for f in sents if arg.lower() in toks(f) for c in toks(f) if c in CITY_W]
        if not cities:
            return []
        if kind == "where_now":
            return [(cities[-1], "yes")]
        return sorted({(c, "no") for c in cities[:-1] if c != cities[-1]})
    if kind == "who_lives":
        last = {}
        for f in sents:
            t = toks(f)
            cs = [c for c in t if c in CITY_W]
            if cs and t:
                last[t[0]] = cs[-1]
        return sorted((p, "yes") for p, c in last.items() if c == arg.lower())
    if kind == "what_is":
        out = set()
        for f in sents:
            t = toks(f)
            if arg.lower() in t:
                for r in ROLES + CLASSES + ADJS:
                    if r in f.lower():
                        out.add((node(r), "yes"))
        return sorted(out)
    names = {p.lower() for p in people}
    return sorted({(t, "yes") for f in sents if arg.lower() in toks(f) for t in toks(f) if t in names})


# ---------------------------------------------------------------------------------------------------------- run
def run_world(world, oq: list, debug: bool = False) -> tuple:
    gn, rows, yn = boot_grammar(), [], []
    try:
        for s, (facts, qs) in enumerate(world.sessions):
            gn.new_session()
            for f in facts:
                gn.tell(f)
            for _k, q, _g in qs:
                yn.append(gn.ask(q))
            told = told_upto(world, s)
            for t, kind, q, gold in oq:
                if t != s:
                    continue
                d = gn.ask(q, detail=True)
                arg = re.sub(r"^(Where does|Where did|Who lives in|What is|Who is) ", "", q).split(" live")[0].rstrip("?")
                got = sorted((e["value"], e["polarity"]) for e in d["answers"])
                gset = sorted(tuple(x) for x in gold)
                wrong = [x for x in got if x not in gset]
                o3 = []
                for (subj, val, pol), e in zip(element_pairs(kind, arg, d["answers"]), d["answers"]):
                    ok = bool(e["support"]) and replay(e["support"], ground_question(kind, subj, val)) == pol
                    o3.append(ok)
                o3p = [bool(e["support"]) and (e["value"], e["polarity"]) in replay_open(e["support"], q) for e in d["answers"]]
                cw = c_words(kind, arg, told, world.people)
                row = {"kind": kind, "gold_n": len(gset), "n": len(got), "exact": got == gset, "wrong": len(wrong),
                       "missing": len([x for x in gset if x not in got]), "o3": all(o3), "o3_n": len(o3),
                       "o3_ok": sum(o3), "o3p_ok": sum(o3p), "support_incomplete": sum(not e["support_complete"] for e in d["answers"]),
                       "facts": d["facts"], "c_words": cw == gset, "c_words_wrong": len([x for x in cw if x not in gset]),
                       "c_empty": not gset}
                rows.append(row)
                if debug and not (row["exact"] and row["o3"] and all(o3p)):
                    print(f"    DEBUG s{s} {q} gold {gset} got {got} o3 {o3} o3p {o3p}")
    finally:
        gn.shutdown()
    return rows, yn


BASE_SCRIPT = r"""
import json, logging, sys
sys.path.insert(0, "."); sys.path.insert(0, "tools")
logging.disable(logging.INFO)
from living_bench import WorldV2
from grandnexus.boot import boot
seed, n, sessions = map(int, sys.argv[1:4])
out = []
for w in range(n):
    world = WorldV2(seed * 1000 + w, sessions, 5, 3)
    gn = boot(log_level=logging.CRITICAL, llm="off", profile="living")
    for s, (facts, qs) in enumerate(world.sessions):
        gn.new_session()
        for f in facts:
            gn.tell(f)
        for _k, q, _g in qs:
            out.append(gn.ask(q))
    gn.shutdown()
print("VERDICTS " + json.dumps(out))
"""


def baseline_verdicts(seed: int, n: int, sessions: int, base: str = BASELINE) -> list:
    """The yes/no verdicts of the code of logbook 133 (git worktree at BASELINE), without open questions."""
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="base135_"))
    wt = tmp / "base"
    subprocess.run(["git", "-C", str(ROOT), "worktree", "add", "--detach", str(wt), base], check=True,
                   capture_output=True)
    try:
        env = dict(os.environ, PYTHONWARNINGS="ignore")
        r = subprocess.run([sys.executable, "-W", "ignore", "-c", BASE_SCRIPT, str(seed), str(n), str(sessions)],
                           cwd=wt, capture_output=True, text=True, env=env, check=True)
        line = [x for x in r.stdout.splitlines() if x.startswith("VERDICTS ")][-1]
        return json.loads(line[len("VERDICTS "):])
    finally:
        subprocess.run(["git", "-C", str(ROOT), "worktree", "remove", "--force", str(wt)], capture_output=True)


def sign_test(w: int, l: int) -> float:
    from math import comb
    n = w + l
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(w, l) + 1)) / 2 ** n)


def summarise(rows: list, yn_new: list, yn_base: list | None) -> dict:
    n = len(rows)
    pct = lambda a, b: round(100 * a / b, 2) if b else None                               # noqa: E731
    exact = sum(r["exact"] for r in rows)
    wrong = sum(r["wrong"] for r in rows)
    o3_el = sum(r["o3_n"] for r in rows)
    o3_ok = sum(r["o3_ok"] for r in rows)
    w = sum(r["exact"] and not r["c_words"] for r in rows)
    l = sum(r["c_words"] and not r["exact"] for r in rows)
    per = {}
    for k in OPEN_KINDS:
        xs = [r for r in rows if r["kind"] == k]
        per[k] = {"n": len(xs), "exact": sum(r["exact"] for r in xs), "wrong": sum(r["wrong"] for r in xs),
                  "missing": sum(r["missing"] for r in xs), "empty_gold": sum(r["gold_n"] == 0 for r in xs),
                  "C_words": sum(r["c_words"] for r in xs), "C_words_wrong": sum(r["c_words_wrong"] for r in xs),
                  "C_empty": sum(r["c_empty"] for r in xs)}
    same = None if yn_base is None else sum(a == b for a, b in zip(yn_new, yn_base))
    out = {"open_questions": n, "O1_exact": [exact, n, pct(exact, n)], "O2_asserted_errors": wrong,
           "O3_elements": [o3_ok, o3_el], "O3p_elements_reported": [sum(r.get("o3p_ok", 0) for r in rows), o3_el],
           "support_incomplete": sum(r["support_incomplete"] for r in rows),
           "O4_yes_no_same": [same, len(yn_new)] if yn_base is not None else None,
           "O5_sign_test_vs_C_words": {"system_only": w, "C_words_only": l, "p": sign_test(w, l)},
           "C_words_exact": sum(r["c_words"] for r in rows), "C_words_asserted": sum(r["c_words_wrong"] for r in rows),
           "C_empty_exact": sum(r["c_empty"] for r in rows), "empty_gold": sum(r["gold_n"] == 0 for r in rows),
           "elements_returned": sum(r["n"] for r in rows), "facts_per_question": round(sum(r["facts"] for r in rows) / n, 2) if n else None,
           "per_kind": per}
    out["pass"] = {"O1": (pct(exact, n) or 0) >= 95, "O2": wrong == 0, "O3": o3_ok == o3_el,
                   "O4": yn_base is not None and same == len(yn_new) == len(yn_base),
                   "O5": w > l and out["O5_sign_test_vs_C_words"]["p"] < 0.05}
    return out


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--worlds", type=int, default=20)
    ap.add_argument("--sessions", type=int, default=12)
    ap.add_argument("--expect-sha", help="refuse to run if the content sha differs")
    ap.add_argument("--dry-run", action="store_true", help="print the content sha and the counts, run nothing")
    ap.add_argument("--debug", action="store_true", help="print the failures (debug seeds only)")
    ap.add_argument("--no-baseline", action="store_true", help="skip O4 (development only)")
    a = ap.parse_args(argv)
    if a.debug and a.seed not in DEBUG_SEEDS:
        raise SystemExit(f"STOP: --debug prints items; only on the debug seeds {DEBUG_SEEDS}")
    sha, nf, nyn, kinds, empty = content_sha(a.seed, a.worlds, a.sessions)
    print(f"track Q (logbook 135): seed {a.seed}, {a.worlds} worlds x {a.sessions} sessions, {nf} facts, {nyn} yes/no "
          f"questions, {sum(kinds.values())} open questions {dict(sorted(kinds.items()))} (empty gold {empty}), "
          f"content sha {sha}; 0 API call")
    if a.dry_run:
        return {"sha": sha, "facts": nf, "yes_no": nyn, "kinds": dict(kinds), "empty_gold": empty}
    if a.expect_sha and a.expect_sha != sha:
        raise SystemExit(f"STOP: content sha {sha} is not the expected {a.expect_sha}")
    t0, rows, yn = time.time(), [], []
    for w in range(a.worlds):
        world, oq = world_data(a.seed, w, a.sessions)
        r, y = run_world(world, oq, a.debug)
        rows += r
        yn += y
    base = None if a.no_baseline else baseline_verdicts(a.seed, a.worlds, a.sessions)
    summ = summarise(rows, yn, base)
    for k, v in summ.items():
        if k not in ("per_kind", "pass"):
            print(f"  {k}: {v}")
    for k, v in summ["per_kind"].items():
        print(f"  {k}: {v}")
    print(f"  PASS {summ['pass']}")
    out = {"track": "Q", "logbook": 135, "args": vars(a), "content_sha": sha, "facts": nf, "kinds": dict(kinds),
           "result": summ, "seconds": round(time.time() - t0, 1)}
    if not a.debug:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        path = RESULTS_DIR / f"living_open_seed{a.seed}_{time.strftime('%Y-%m-%d_%H%M%S')}.json"
        path.write_text(json.dumps(out, indent=1), encoding="utf-8")
        print(f"  result: {path.relative_to(ROOT)}")
    return out


if __name__ == "__main__":
    main()

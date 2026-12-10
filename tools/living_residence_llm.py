#!/usr/bin/env python
"""
Track RL (logbook 156): current and former residences after moves, facts read by the LLM reader, canonical questions.

World v2 (tools/living_bench.py, worlds seed*1000+w), N sessions, 5 templated facts per session told as ONE text per
session to boot(profile="living", living_reader="translator") in the F' configuration (ontology 3, question note 2,
repair 1; corrections off). Questions: "Where does X live?" / "Where did X live before?", 2 per session from session 2,
drawn by a separate generator seeded seed*1000+w+800000, asked at the end of their session; answered from the memory's
residence events (logbook 151, 0 call). Gold from the generator's own records.
Criteria (logbook 156, every question counted):
  R1  exact set (cities, current / former) >= 95%
  R2  0 asserted error (a city outside the gold; current given as former or the reverse)
  R3  every element: non-empty support, and ONLY the statements whose anchor is a cited sentence (from the recorded
      readings, no call), replayed in their sessions into an empty LLM-reader memory, give the element back to the
      same open question                                                                                    100%
  R4  failed readings <= 5%
Counter-proof (amendment b, reported): the same replay without the cited statement that names the element's city
(the decisive sentence stays in its session but is not cited): the element must NOT come back.
Controls (0 call): C_words (logbook 135) and the grammar reader (track Q path), same worlds and questions.

  python -W ignore tools/living_residence_llm.py --seed 5 --worlds 20 --scripted --debug   # development, 0 call
  python -W ignore tools/living_residence_llm.py --seed 53 --worlds 20 --dry-run            # sha, counts, budget
  PowerShell: $env:ANTHROPIC_API_KEY = $env:GRANDNEXUS_API_KEY; python -W ignore tools/living_residence_llm.py --seed 53 --worlds 20 --expect-sha <sha>; Remove-Item Env:ANTHROPIC_API_KEY
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import pathlib
import random
import re
import sys
import time
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from living_bench import DEBUG_SEEDS, USED_SEEDS, WorldV2                                     # noqa: E402
import living_open as LO                                                                       # noqa: E402

KINDS = ("where_now", "where_before")
USD_READ = 0.0076                       # a session reading, standard rate, claude-sonnet-5-5 (logbook 101, 113)
RESULTS_DIR = ROOT / "tests_lab" / "resultats" / "living"
ANCHOR = re.compile(r'@\s*"(.*)"\s*$')


# ---------------------------------------------------------------------------------------------------------- data
def residence_questions(world, seed: int, w: int, sessions: int) -> list:
    """[(session, kind, question, gold)]: 2 per session from session 2 (logbook 156)."""
    rng = random.Random(seed * 1000 + w + 800000)
    out = []
    for s in range(2, sessions):
        told = LO.told_upto(world, s)
        people = LO.named(world, told)[0]
        for _ in range(2):
            kind = rng.choice(KINDS)
            arg = None
            for _try in range(20):
                cand = rng.choice(world.people)
                if cand in people:
                    arg = cand
                    break
            if arg is not None:
                out.append((s, kind, LO.question_text(kind, arg), LO.gold_of(world, told, kind, arg)))
    return out


def world_data(seed: int, w: int, sessions: int) -> tuple:
    world = WorldV2(seed * 1000 + w, sessions, 5, 3)
    return world, residence_questions(world, seed, w, sessions)


def content_sha(seed: int, n_worlds: int, sessions: int) -> dict:
    rows, kinds, empty, before_city, readings = [], Counter(), 0, 0, 0
    for w in range(n_worlds):
        world, oq = world_data(seed, w, sessions)
        for s, (facts, _qs) in enumerate(world.sessions):
            rows.append([w, s, facts, [[k, q, g] for (t, k, q, g) in oq if t == s]])
            readings += bool(facts)
        kinds.update(k for _s, k, _q, _g in oq)
        empty += sum(not g for *_x, g in oq)
        before_city += sum(bool(g) for _s, k, _q, g in oq if k == "where_before")
    sha = hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()[:16]
    return {"sha": sha, "questions": sum(kinds.values()), "kinds": dict(sorted(kinds.items())), "empty_gold": empty,
            "where_before_with_a_city": before_city, "readings": readings}


def budget(readings: int) -> dict:
    est = 1.15 * readings * USD_READ
    return {"calls_max": readings, "calls_worst": 2 * readings, "usd": round(est, 2), "usd_worst": round(2 * est, 2)}


class CanonicalScripted:
    """Offline stand-in for the LLM reader on world v2's templated sentences (development only, 0 call): "X lives in
    C." -> lives_in(x, c), "X is a r." -> r(x), each anchored to its sentence; other sentences give no statement."""
    def __init__(self):
        self.messages, self.calls = self, 0

    def create(self, model, max_tokens, system, messages, **kw):
        from types import SimpleNamespace
        self.calls += 1
        text = messages[0]["content"].split("TEXT:\n")[-1].split("\n\nQUESTION")[0]
        lines = []
        for sent in re.split(r"(?<=\.)\s+", text.strip()):
            s = sent.rstrip(".")
            m = re.fullmatch(r"(\w+) lives in (\w+)", s)
            if m:
                lines.append(f'lives_in({m.group(1).lower()}, {m.group(2).lower()}). @ "{s}"')
                continue
            m = re.fullmatch(r"(\w+) is an? ([a-z ]+)", s)
            if m:
                lines.append(f'{m.group(2).replace(" ", "_")}({m.group(1).lower()}). @ "{s}"')
        return SimpleNamespace(id="s", model=model, content=[SimpleNamespace(type="text", text="```nx\n" + "\n".join(lines) + "\n```")],
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1))


# ---------------------------------------------------------------------------------------------------------- replay
def _lines_for(lm, unit: dict, drop: set) -> list:
    """The program lines of a cited unit whose anchor is the cited sentence (amendment a), minus the dropped statements."""
    from grandnexus.cognition.living import _stmt
    e = lm.journal[unit["journal"]]
    if e[0] != "program":
        return []
    out = []
    for line in e[2].splitlines():
        m = ANCHOR.search(line)
        if m and m.group(1).strip() == unit["sentence"].strip() and _stmt(line) and _stmt(line) not in drop:
            out.append(line)
    return out


def counter_units(lm, units: list, decisive: str) -> list:
    """Amendment b: the citations with the decisive sentence taken out but its session still present: each cited unit
    whose sentence carries the decisive statement is replaced by the OTHER sentences of the same session reading."""
    from grandnexus.cognition.living import _stmt
    out = []
    for u in units:
        e = lm.journal[u["journal"]]
        lines = e[2].splitlines() if e[0] == "program" else []
        mine = [l for l in lines if ANCHOR.search(l) and ANCHOR.search(l).group(1).strip() == u["sentence"].strip()]
        if not any(_stmt(l) == decisive for l in mine):
            out.append(u)
            continue
        others = dict.fromkeys(ANCHOR.search(l).group(1).strip() for l in lines
                               if ANCHOR.search(l) and ANCHOR.search(l).group(1).strip() != u["sentence"].strip())
        out += [{**u, "sentence": o} for o in others]
    return out


def replay(lm, units: list, question: str, drop: set = frozenset()) -> list:
    """Only the statements anchored to the cited sentences, in their sessions, in an empty LLM-reader memory (no call)
    -> the (value, polarity) elements of the open question."""
    import reader_compare as RC
    from grandnexus.llm_interface.translator_v5 import FakeClient
    from grandnexus.nexus_logic import parse
    gn, _tr = RC.boot_reader("translator", FakeClient([]))
    try:
        m = gn.core_modules["living_memory"]
        for u in sorted(units, key=lambda u: u["journal"]):
            while m.session < u["session"]:
                gn.new_session()
            lines = _lines_for(lm, u, drop)
            if lines:                             # the told text as source: the selection is _lines_for's alone
                prog, text = "\n".join(lines), lm.journal[u["journal"]][1]
                m._store_program(text, prog, parse(prog, source_text=text, require_anchor=False))
        if m.session < 0:
            gn.new_session()
        return [(LO.node(e["value"]), e["polarity"]) for e in gn.ask(question, detail=True)["answers"]]
    finally:
        gn.shutdown()


# ---------------------------------------------------------------------------------------------------------- system
def run_world(world, oq: list, client, debug: bool = False) -> tuple:
    import reader_compare as RC
    gn, tr = RC.boot_reader("translator", client)
    lm = gn.core_modules["living_memory"]
    rows, readings = [], 0
    try:
        for s, (facts, _qs) in enumerate(world.sessions):
            gn.new_session()
            if facts:
                gn.tell(" ".join(facts))
                readings += 1
            told = LO.told_upto(world, s)
            for t, kind, q, gold in oq:
                if t != s:
                    continue
                d = gn.ask(q, detail=True)
                arg = q.split(" ")[2]
                got = sorted((LO.node(e["value"]), e["polarity"]) for e in d.get("answers", []))
                gset = sorted(tuple(x) for x in gold)
                wrong = [x for x in got if x not in gset]
                r3, counter = [], []
                for e in d.get("answers", []):
                    el = (LO.node(e["value"]), e["polarity"])
                    r3.append(bool(e["support"]) and el in replay(lm, e["support"], q))
                    decisive = f"lives_in({arg.lower()},{LO.node(e['value'])})"
                    counter.append(el not in replay(lm, counter_units(lm, e["support"], decisive), q))
                cw = LO.c_words(kind, arg, told, world.people)
                row = {"kind": kind, "gold_n": len(gset), "n": len(got), "exact": got == gset, "wrong": len(wrong),
                       "missing": len([x for x in gset if x not in got]), "r3_n": len(r3), "r3_ok": sum(r3),
                       "counter_ok": sum(counter), "c_words": cw == gset, "c_words_wrong": len([x for x in cw if x not in gset])}
                rows.append(row)
                if debug and not (row["exact"] and all(r3) and all(counter)):
                    print(f"    DEBUG s{s} {q} gold {gset} got {got} r3 {r3} counter {counter}")
        return rows, readings, lm.failed_readings, tr
    finally:
        gn.shutdown()


def grammar_exact(world, oq: list) -> list:
    """The grammar reader on the same worlds and questions (track Q path, 0 call): exact per question."""
    rows, _yn = LO.run_world(world, [(t, k, q, g) for t, k, q, g in oq], False)
    return [r["exact"] for r in rows]


def summarise(rows: list, readings: int, failed: int, grammar: list) -> dict:
    n = len(rows)
    pct = lambda a, b: round(100 * a / b, 2) if b else None                                     # noqa: E731
    exact, wrong = sum(r["exact"] for r in rows), sum(r["wrong"] for r in rows)
    el, r3 = sum(r["r3_n"] for r in rows), sum(r["r3_ok"] for r in rows)
    per = {k: {"n": sum(r["kind"] == k for r in rows), "exact": sum(r["exact"] for r in rows if r["kind"] == k),
               "wrong": sum(r["wrong"] for r in rows if r["kind"] == k),
               "missing": sum(r["missing"] for r in rows if r["kind"] == k),
               "C_words": sum(r["c_words"] for r in rows if r["kind"] == k)} for k in KINDS}
    out = {"questions": n, "R1_exact": [exact, n, pct(exact, n)], "R2_asserted_errors": wrong,
           "R3_elements": [r3, el], "counter_proof_elements": [sum(r["counter_ok"] for r in rows), el],
           "R4_failed_readings": [failed, readings, pct(failed, readings)],
           "where_before_with_a_city": sum(r["kind"] == "where_before" and r["gold_n"] > 0 for r in rows),
           "where_before_with_a_city_exact": sum(r["kind"] == "where_before" and r["gold_n"] > 0 and r["exact"] for r in rows),
           "empty_gold": sum(r["gold_n"] == 0 for r in rows),
           "C_words_exact": sum(r["c_words"] for r in rows), "C_words_asserted": sum(r["c_words_wrong"] for r in rows),
           "grammar_reader_exact": sum(grammar),
           "discordant_with_grammar": {"llm_only": sum(r["exact"] and not g for r, g in zip(rows, grammar)),
                                       "grammar_only": sum(g and not r["exact"] for r, g in zip(rows, grammar))},
           "per_kind": per}
    out["pass"] = {"R1": (pct(exact, n) or 0) >= 95, "R2": wrong == 0, "R3": r3 == el,
                   "R4": failed <= 0.05 * readings}
    return out


def main(argv=None, client=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--worlds", type=int, default=20)
    ap.add_argument("--sessions", type=int, default=12)
    ap.add_argument("--expect-sha")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--scripted", action="store_true", help="scripted translator, 0 call (debug seeds only)")
    ap.add_argument("--debug", action="store_true", help="print the failures (debug seeds only)")
    a = ap.parse_args(argv)
    if (a.debug or a.scripted) and a.seed not in DEBUG_SEEDS:
        raise SystemExit(f"STOP: --debug / --scripted only on the debug seeds {DEBUG_SEEDS}")
    c = content_sha(a.seed, a.worlds, a.sessions)
    b = budget(c["readings"])
    print(f"track RL (logbook 156): seed {a.seed}, {a.worlds} worlds x {a.sessions} sessions, {c['readings']} session "
          f"readings, {c['questions']} questions {c['kinds']} (empty gold {c['empty_gold']}, former-residence questions "
          f"with a city {c['where_before_with_a_city']}), content sha {c['sha']}")
    print(f"LLM reader: at most {b['calls_max']} calls ({b['calls_worst']} if every reading needs its corrective round), "
          f"0 for the questions; estimated ${b['usd']} (worst ${b['usd_worst']}) at the standard rate")
    if a.dry_run:
        return {**c, **b}
    if a.seed in USED_SEEDS and a.seed not in DEBUG_SEEDS:
        raise SystemExit(f"STOP: seed {a.seed} is already used")
    if a.expect_sha and a.expect_sha != c["sha"]:
        raise SystemExit(f"STOP: content sha {c['sha']} is not the expected {a.expect_sha}")
    if not a.scripted and not a.expect_sha:
        raise SystemExit("STOP: a real run needs --expect-sha (the sha written in the logbook)")
    logging.disable(logging.CRITICAL)
    if a.scripted:
        pass
    elif client is None:
        from grandnexus.llm_interface.translator_v5 import _default_client
        client = _default_client()
    t0, rows, readings, failed, grammar, usd, calls = time.time(), [], 0, 0, [], 0.0, 0
    for w in range(a.worlds):
        world, oq = world_data(a.seed, w, a.sessions)
        r, n_read, n_fail, tr = run_world(world, oq, CanonicalScripted() if a.scripted else client, a.debug)
        rows += r
        readings += n_read
        failed += n_fail
        grammar += grammar_exact(world, oq)
        calls += len(tr.receipts)
        if not a.scripted:
            import living_world as LW
            usd += (LW.cost_of(tr, tr.model) or {}).get("usd", 0.0)
    summ = summarise(rows, readings, failed, grammar)
    for k, v in summ.items():
        if k not in ("per_kind", "pass"):
            print(f"  {k}: {v}")
    for k, v in summ["per_kind"].items():
        print(f"  {k}: {v}")
    print(f"  PASS {summ['pass']}")
    print(f"  calls: {calls}" + ("" if a.scripted else f", cost ${round(usd, 4)}"))
    out = {"track": "RL", "logbook": 156, "args": vars(a), "content_sha": c["sha"], "result": summ, "calls": calls,
           "usd": round(usd, 4), "seconds": round(time.time() - t0, 1)}
    if not (a.debug or a.scripted):
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        path = RESULTS_DIR / f"living_residence_llm_seed{a.seed}_{time.strftime('%Y-%m-%d_%H%M%S')}.json"
        path.write_text(json.dumps(out, indent=1), encoding="utf-8")
        print(f"  result: {path.relative_to(ROOT)}")
    return out


if __name__ == "__main__":
    main()

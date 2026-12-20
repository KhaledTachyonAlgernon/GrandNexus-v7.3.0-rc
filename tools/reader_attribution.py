"""
Step 0 of logbook 263, as amended by logbook 264: attribute the grammar reader's misses on the SEEN debug files to
fact reading, question reading, retrieval, memory update or reasoning. Offline, 0 API call, reference engine unchanged.

    python -W ignore tools/reader_attribution.py --check     # the expected readings: extractor(canonical) = hand-written
    python -W ignore tools/reader_attribution.py --run       # the replay, once; writes the result JSON

Cells (same frozen inputs, one dedicated memory per cell so that retrieval activations never leak between cells):
  facts     own (the reader's extraction of the told text) | EXPECTED (canonical sentences, tests_lab/worlds/step0_expected.json)
  question  own (the reader's goal for the question text)  | EXPECTED (a canonical template form, same gold)
  retrieval OFF (the default path of LivingMemory._decide_grammar) | FULL (logbook 264: every temporally active residence
            item of every person, i.e. current told residence not superseded + derived negations not superseded, and for a
            non-residence goal every non-residence item stored as well; a superseded residence is never put back)
ON (premise selection) applies to 'is' goals only (living.py _decide_grammar) and is reported, never attributed.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import logging
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from living_world import parse_world_file                                     # noqa: E402

WORLDS = ROOT / "tests_lab" / "worlds"
EXPECTED = WORLDS / "step0_expected.json"
FILES = ("debug_world_F_deb507d3.txt", "debug_world_address_control.txt", "debug_world_F2_diagnosis.txt")
OUT = ROOT / "tests_lab" / "resultats" / "living"
CAUSES = ("F", "Q", "R")                     # fact reading, question reading, retrieval
NAMES = {"F": "fact_reading", "Q": "question_reading", "R": "retrieval"}


def sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def load():
    exp = json.loads(EXPECTED.read_text(encoding="utf-8"))
    worlds = {f: parse_world_file((WORLDS / f).read_text(encoding="utf-8")) for f in FILES}
    return exp, worlds


def extraction(extractor, text: str) -> tuple:
    e = extractor.extract(text)
    return (sorted(e.facts), sorted([u["category"], u["clause"].obj, bool(getattr(u["clause"], "negated", False))] for u in e.universals))


def check(exp, worlds) -> list:
    """Every problem found (empty = the expected readings are aligned with the files and read as written by hand)."""
    from grandnexus.cognition.perception.premise_extractor import PremiseExtractor
    x = PremiseExtractor()
    bad = []
    for f in FILES:
        ew, ww = exp["files"][f], worlds[f]
        if len(ew) != len(ww):
            bad.append(f"{f}: {len(ew)} expected worlds vs {len(ww)}")
            continue
        for w, (e, real) in enumerate(zip(ew, ww)):
            if len(e["sessions"]) != len(real["sessions"]):
                bad.append(f"{f} w{w}: session count")
                continue
            for s, (es, rs) in enumerate(zip(e["sessions"], real["sessions"])):
                if [d["text"] for d in es["facts"]] != rs["facts"] or [d["text"] for d in es["asks"]] != [q["text"] for q in rs["asks"]]:
                    bad.append(f"{f} w{w} s{s}: texts differ from the file")
                for d in es["facts"]:
                    want = (sorted(d["facts"]), sorted([list(u) for u in d["universals"]]))
                    got = extraction(x, d["canonical"]) if d["canonical"] else ([], [])
                    if (want[0], [list(u) for u in want[1]]) != (got[0], [list(u) for u in got[1]]):
                        bad.append(f"{f} w{w} s{s}: '{d['canonical']}' reads {got}, expected {want}")
                canon = " ".join(d["canonical"] for d in es["facts"] if d["canonical"])
                if canon:
                    joined = extraction(x, canon)
                    want = (sorted(a for d in es["facts"] for a in d["facts"]),
                            sorted([list(u) for d in es["facts"] for u in d["universals"]]))
                    if (joined[0], [list(u) for u in joined[1]]) != want:
                        bad.append(f"{f} w{w} s{s}: the joined canonical session reads {joined}, expected {want}")
                for d in es["asks"]:
                    g = x.extract(d["canonical"]).goals
                    if not g or (d["family"] == "residence") != g[0].startswith("live("):
                        bad.append(f"{f} w{w} s{s}: canonical question '{d['canonical']}' -> {g} (family {d['family']})")
    return bad


# ----------------------------------------------------------------------------- the replay
def _boot():
    from grandnexus.boot import boot
    return boot(log_level=logging.CRITICAL, llm="off", profile="living", living_config="legacy", living_reader="grammar")


def full_items(lm, goal: str) -> list:
    """Logbook 264's FULL: temporally active residence items of every person (+ every non-residence item for a
    non-residence goal). Never a superseded residence among current ones."""
    from grandnexus.memory.living import ATOM
    people = list(dict.fromkeys((e.metadata or {}).get("subject") for e in lm.lab.epi.events.values()
                                if (e.metadata or {}).get("relation") == "live"))
    items = []
    for p in people:
        items += lm._residence(p)[2]
    m = ATOM.match(goal)
    if m and m.group(2) != "live":
        for it in lm.lab.items:
            if it[0] != "fact":
                items.append(it)
                continue
            a = ATOM.match(it[1])
            if not a or a.group(2) != "live" or a.group(1):
                items.append(it)
    return items


def answer(lm, goal: str, retrieval: str) -> str:
    from grandnexus.memory.living import verdict
    if not goal:
        return "unknown"
    if retrieval == "FULL":
        return verdict(full_items(lm, goal), goal)
    return lm._decide_grammar(goal, selection=(retrieval == "ON"))["answer"]


def residence_state(lm, person: str) -> tuple:
    cur, former, _i, _e = lm._residence(person)
    return cur, sorted(former)


def oracle_state(told: list, person: str) -> tuple:
    """Oracle succession (logbook 264): last told residence = current, every earlier one = former."""
    vals = [v for p, v in told if p == person]
    if not vals:
        return None, []
    return vals[-1], sorted(set(v for v in vals[:-1] if v != vals[-1]))


def attribute(cells: dict, gold: str, rel: str, update_ok: bool) -> tuple:
    """cells[(F, Q, R)] = answer with F/Q/R in {0, 1} (1 = fixed). -> (cause, detail)."""
    ok = {k: v == gold for k, v in cells.items()}
    singles = [c for i, c in enumerate(CAUSES) if ok[tuple(int(j == i) for j in range(3))]]
    if len(singles) == 1:
        return NAMES[singles[0]], None
    if len(singles) > 1:
        return "mixed", "+".join(NAMES[c] for c in singles) + " (each suffices)"
    combos = [k for k in sorted(cells, key=sum) if sum(k) >= 2 and ok[k]]
    if combos:
        k = combos[0]
        return "mixed", "+".join(NAMES[c] for c, b in zip(CAUSES, k) if b) + " (needed together)"
    if rel == "live":
        return ("memory_update", None) if not update_ok else ("reasoning", None)
    return "reasoning", None


def run_file(f: str, ew: list, ww: list, corrections: dict) -> list:
    from grandnexus.cognition.perception.premise_extractor import PremiseExtractor
    from grandnexus.memory.living import ATOM
    x = PremiseExtractor()
    rows = []
    for w, (e, real) in enumerate(zip(ew, ww)):
        boots = {}
        try:
            for k in list(itertools.product((0, 1), (0, 1), ("OFF", "FULL"))) + [(0, 0, "ON")]:
                boots[k] = _boot()
            mems = {k: g.core_modules["living_memory"] for k, g in boots.items()}
            told_exp = []
            for s, (es, rs) in enumerate(zip(e["sessions"], real["sessions"])):
                own_text = " ".join(rs["facts"])
                exp_text = " ".join(d["canonical"] for d in es["facts"] if d["canonical"])
                frozen = None
                for k, lm in mems.items():
                    lm.new_session()
                    text = exp_text if k[0] == 1 else own_text
                    if text:
                        n0 = len(lm.lab.items)
                        lm.tell(text)
                        if k == (0, 0, "OFF"):
                            frozen = [list(it[:3]) if it[0] != "fact" else list(it) for it in lm.lab.items[n0:]]
                for d in es["facts"]:
                    told_exp += [(m.group(3), m.group(4)) for m in (ATOM.match(a) for a in d["facts"]) if m and m.group(2) == "live"]
                for i, (eq, rq) in enumerate(zip(es["asks"], rs["asks"])):
                    gold = corrections.get((w, s, i), rq["gold"])
                    g_own = (x.extract(rq["text"]).goals or [""])[0]
                    g_exp = (x.extract(eq["canonical"]).goals or [""])[0]
                    cells = {}
                    for (fq, qq, r), lm in mems.items():
                        if r == "ON":
                            continue
                        cells[(fq, qq, int(r == "FULL"))] = answer(lm, g_exp if qq else g_own, r)
                    on = answer(mems[(0, 0, "ON")], g_own, "ON")
                    m = ATOM.match(g_exp)
                    rel, person = (m.group(2), m.group(3)) if m else (None, None)
                    update_ok = None
                    if rel == "live":
                        update_ok = residence_state(mems[(1, 1, "FULL")], person) == oracle_state(told_exp, person)
                    base = cells[(0, 0, 0)]
                    row = {"file": f, "world": w, "session": s, "index": i, "family": eq["family"], "gold": gold,
                           "gold_as_written": rq["gold"], "former": rq["former"], "goal_own": g_own, "goal_expected": g_exp,
                           "base": base, "on": on if rel == "is" else None,
                           "cells": {f"{'E' if a else 'o'}{'E' if b else 'o'}{'F' if c else 'O'}": v for (a, b, c), v in sorted(cells.items())},
                           "right": base == gold, "asserted": base != gold and base != "unknown",
                           "right_as_written": base == rq["gold"], "update_ok": update_ok}
                    if i == 0:
                        row["own_extraction_session"] = frozen       # the reader's own extraction, frozen per session
                    if base != gold:
                        row["cause"], row["cause_detail"] = attribute(cells, gold, rel, bool(update_ok))
                    rows.append(row)
        finally:
            for g in boots.values():
                g.shutdown()
    return rows


def summarise(rows: list) -> dict:
    def block(rs):
        miss = [r for r in rs if not r["right"]]
        by = {}
        for r in miss:
            by[r["cause"]] = by.get(r["cause"], 0) + 1
        return {"questions": len(rs), "right": sum(r["right"] for r in rs), "misses": len(miss),
                "asserted": sum(r["asserted"] for r in rs), "causes": dict(sorted(by.items())),
                "asserted_causes": dict(sorted({c: sum(1 for r in miss if r["asserted"] and r["cause"] == c)
                                                for c in by}.items()))}
    out = {"all": block(rows), "right_as_written_all": sum(r["right_as_written"] for r in rows)}
    for fam in ("residence", "role_class", "property"):
        out[fam] = block([r for r in rows if r["family"] == fam])
    out["by_world"] = {f"{r['file']}#{r['world']}": None for r in rows}
    for k in out["by_world"]:
        f, w = k.split("#")
        out["by_world"][k] = block([r for r in rows if r["file"] == f and r["world"] == int(w)])
    res = out["residence"]
    den = res["misses"]
    num = res["causes"].get("fact_reading", 0)
    unclear = res["causes"].get("mixed", 0)
    inconclusive = den < 8 or unclear > den / 4
    out["rule50"] = {"denominator_residence_misses": den, "fact_reading_alone": num,
                     "share": round(num / den, 4) if den else None, "mixed_or_undetermined": unclear,
                     "inconclusive": inconclusive,
                     "step1_recommended": (not inconclusive) and den > 0 and num >= 0.5 * den,
                     "global_share": round(out["all"]["causes"].get("fact_reading", 0) / out["all"]["misses"], 4)
                     if out["all"]["misses"] else None}
    out["on_changed_base"] = sum(1 for r in rows if r["on"] is not None and r["on"] != r["base"])
    return out


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args(argv)
    exp, worlds = load()
    bad = check(exp, worlds)
    inputs = {"expected_sha": sha(exp), "files_sha": {f: hashlib.sha256((WORLDS / f).read_bytes()).hexdigest()[:16] for f in FILES}}
    print(f"expected readings sha {inputs['expected_sha']}; files {inputs['files_sha']}")
    if bad:
        print("FAIL: the expected readings do not match:")
        for b in bad:
            print("  " + b)
        raise SystemExit(1)
    print("check OK: every canonical sentence and question reads as written by hand")
    if not a.run:
        return {}
    import subprocess
    commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "grandnexus", "tools/reader_attribution.py", str(EXPECTED)],
                           cwd=ROOT, capture_output=True, text=True).stdout.strip()
    print(f"commit {commit}; uncommitted in grandnexus/, the tool or the expected file: {dirty or 'none'}")
    t0 = time.time()
    corr = {f: {(w, s, i): g for w, s, i, g in exp["gold_corrections"].get(f, [])} for f in FILES}
    rows = []
    for f in FILES:
        rows += run_file(f, exp["files"][f], worlds[f], corr[f])
    summ = summarise(rows)
    res = {"logbook": 264, "step": 0, "commit": commit, "uncommitted": dirty or None, **inputs,
           "seconds": round(time.time() - t0, 1), "summary": summ, "rows": rows}
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"reader_attribution_step0_{time.strftime('%Y-%m-%d_%H%M%S')}.json"
    path.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summ, indent=1))
    print(f"written {path.relative_to(ROOT)}")
    return res


if __name__ == "__main__":
    main()

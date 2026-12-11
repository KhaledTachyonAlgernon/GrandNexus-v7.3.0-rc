#!/usr/bin/env python
"""
Track F, Khaled's own small world (logbook 114, pre-registered): facts and questions written by a person, told to
boot(profile="living", living_reader="translator") session by session and asked there. Writing guide:
docs/track_F_writing_guide.md.

The file (plain text, UTF-8, written by Khaled; format in the guide)
    world <name>
    session
    fact: <one or more sentences>
    ask: <a yes/no question> -> yes | no | unknown
    ask[former]: <a question about a former residence> -> yes | no | unknown
Lines starting with # and blank lines are ignored. In a session the facts come first, then the questions. The tag and
the expected answer stay on the evaluation side: only the text of a question is given to the systems.

Pipelines (logbook 114)
    living          boot(profile="living", living_reader="translator"): each session's facts are told at once (one
                    reading), then each question is asked (claude-sonnet-5-5, prompt v5.4, ontology 3, question note 2, logbook 120 repairs,
                    no substitution check)
    concat          the same reader and the same ontology receive the facts available at the time of the question and
                    the question, read at once (one call per question)
    grammar         boot(profile="living") with the grammar reader (0 call): a dumb control
    always_unknown  the floor
Reading failures: a fact reading that fails is an empty reading; a question whose reading fails is INCORRECT, even when
its expected answer is unknown (same rule for concat).
Criteria, concluded separately
    F1  >= 90% right AND 0 asserted error (yes / no / contradictory where the expected answer differs), every question
    F2  advantage over concat established if living makes fewer asserted errors than concat AND the two-sided exact sign
        test on the discordant questions (exactly one of the two makes an asserted error) gives p < 0.05; otherwise
        "advantage over concat not established"
Measurement file: >= 100 questions, >= 25% expected unknown, >= 15% tagged former; never printed (only counts and sha).

  python tools/living_world.py --file my_debug_world.txt --debug                 (API; the debug world, printed in full)
  python tools/living_world.py --file my_debug_world.txt --debug --trace         (+ where each answer comes from, n°119)
  python tools/living_world.py --file my_world.txt --check                       (0 call: counts, shares, sha)
  python tools/living_world.py --file my_world.txt --expect-sha <16 hex> --dry-run
  python tools/living_world.py --file my_world.txt --expect-sha <16 hex>         (the measurement, once)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import pathlib
import re
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from living_lab_language import sign_test                                                   # noqa: E402

READER_MODEL = "claude-sonnet-5-5"
ONTOLOGY, QUESTION_NOTE, REPAIR = 3, 2, 1        # logbook 120; --as-118: ontology 2, repair 0 (the n°118 system)
MIN_QUESTIONS, MIN_UNKNOWN, MIN_FORMER = 100, 0.25, 0.15
F1_PCT = 90.0
GOLDS = ("yes", "no", "unknown")
ASSERTED = ("yes", "no", "contradictory")
PIPELINES = ("living", "concat", "grammar", "always_unknown")
RESULTS_DIR = ROOT / "tests_lab" / "resultats" / "living"
ASK = re.compile(r"^ask(\[former\])?\s*:\s*(.+?)\s*->\s*(\w+)\s*$", re.IGNORECASE)


# ----------------------------------------------------------------------------- the file
class FormatError(SystemExit):
    pass


def parse_world_file(text: str) -> list:
    """[{"name", "sessions": [{"facts": [str], "asks": [{"text", "gold", "former"}]}]}]; FormatError with the line number."""
    worlds: list = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip().lstrip("﻿")
        if not line or line.startswith("#"):
            continue
        low = line.lower()
        if low.startswith("world"):
            worlds.append({"name": line[5:].strip() or str(len(worlds) + 1), "sessions": []})
        elif low == "session":
            if not worlds:
                raise FormatError(f"line {n}: 'session' before any 'world' line")
            worlds[-1]["sessions"].append({"facts": [], "asks": []})
        elif low.startswith("fact"):
            if not worlds or not worlds[-1]["sessions"]:
                raise FormatError(f"line {n}: a fact before any 'session' line")
            m = re.match(r"^fact\s*:\s*(.+)$", line, re.IGNORECASE)
            if not m:
                raise FormatError(f"line {n}: a fact line is 'fact: <text>'")
            s = worlds[-1]["sessions"][-1]
            if s["asks"]:
                raise FormatError(f"line {n}: a fact after a question in the same session (facts first, then questions)")
            s["facts"].append(m.group(1).strip())
        elif low.startswith("ask"):
            if not worlds or not worlds[-1]["sessions"]:
                raise FormatError(f"line {n}: a question before any 'session' line")
            m = ASK.match(line)
            if not m:
                raise FormatError(f"line {n}: a question line is 'ask: <question> -> yes|no|unknown' (or ask[former]:)")
            gold = m.group(3).lower()
            if gold not in GOLDS:
                raise FormatError(f"line {n}: the expected answer must be yes, no or unknown")
            worlds[-1]["sessions"][-1]["asks"].append({"text": m.group(2).strip(), "gold": gold, "former": bool(m.group(1))})
        else:
            raise FormatError(f"line {n}: unknown line (world, session, fact:, ask:, ask[former]:, or # comment)")
    if not worlds:
        raise FormatError("no 'world' line")
    return worlds


def content_sha(worlds: list) -> str:
    return hashlib.sha256(json.dumps(worlds, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def counts(worlds: list) -> dict:
    asks = [q for w in worlds for s in w["sessions"] for q in s["asks"]]
    n = len(asks)
    return {"worlds": len(worlds), "sessions": sum(len(w["sessions"]) for w in worlds),
            "facts": sum(len(s["facts"]) for w in worlds for s in w["sessions"]),
            "fact_readings": sum(1 for w in worlds for s in w["sessions"] if s["facts"]),
            "questions": n, "gold": {g: sum(q["gold"] == g for q in asks) for g in GOLDS},
            "former": sum(q["former"] for q in asks),
            "unknown_share": round(sum(q["gold"] == "unknown" for q in asks) / max(1, n), 4),
            "former_share": round(sum(q["former"] for q in asks) / max(1, n), 4)}


def minima(c: dict) -> list:
    """What a measurement file lacks (logbook 114); [] when it is fit."""
    out = []
    if c["questions"] < MIN_QUESTIONS:
        out.append(f"{c['questions']} questions < {MIN_QUESTIONS}")
    n = max(1, c["questions"])                       # exact counts, not the rounded shares (review of PR 12)
    if c["gold"]["unknown"] < MIN_UNKNOWN * n:
        out.append(f"expected unknown {100 * c['gold']['unknown'] / n:.2f}% < {100 * MIN_UNKNOWN:.0f}%")
    if c["former"] < MIN_FORMER * n:
        out.append(f"ask[former] {100 * c['former'] / n:.2f}% < {100 * MIN_FORMER:.0f}%")
    if any(not s["facts"] and not s["asks"] for w in worlds_of(c) for s in w["sessions"]):
        out.append("an empty session")
    return out


def worlds_of(c: dict) -> list:
    return c.get("_worlds", [])


# ----------------------------------------------------------------------------- the run
def _boot(**kw):
    from grandnexus.boot import boot
    return boot(log_level=logging.CRITICAL, llm="off", profile="living", living_config="legacy", **kw)  # logbook 186


def run_world(world: dict, tr_living, tr_concat, log=None, trace=False, ontology=ONTOLOGY, repair=REPAIR) -> list:
    """One world through the four pipelines; one row per question (no text: the indices, the tag, the gold, the answers)."""
    from grandnexus.memory.living import Memory, lexicon_block
    gl = _boot(living_reader="translator", nx_translator=tr_living)
    gg = _boot(living_reader="grammar")
    lm = gl.core_modules["living_memory"]
    lm.ontology, lm.repair = ontology, repair                    # before the memory is built (first session)
    concat_block = lexicon_block(Memory(), True, ontology)       # the same ontology, nothing in memory: all is in the text
    told, rows = [], []
    try:
        for s, sess in enumerate(world["sessions"]):
            gl.new_session()
            gg.new_session()
            empty = False
            if sess["facts"]:
                text = " ".join(sess["facts"])
                before = lm.failed_readings
                n_stored = gl.tell(text)
                gg.tell(text)
                if trace:
                    last = lm.journal[-1]
                    print(f"  s{s + 1} fact reading ({n_stored} statements):")
                    for line in (last[2].strip().splitlines() if last[0] == "program" else ["(failed reading)"]):
                        print(f"      {line}")
                told += sess["facts"]
                empty = lm.failed_readings > before or n_stored == 0
            for i, q in enumerate(sess["asks"]):
                ans, failed = {}, {}
                d = gl.ask(q["text"], detail=True)
                ans["living"], failed["living"] = d["answer"], bool(d.get("failed"))
                where = stage(lm.mem, d, q["gold"]) if trace else None
                try:
                    r = tr_concat.answer(" ".join(told), q["text"], concat_block)
                    ans["concat"], failed["concat"] = r["verdict_strict"], False
                except Exception:  # noqa: BLE001  (an API error that outlived the retries): incorrect (logbook 114)
                    ans["concat"], failed["concat"] = "unknown", True
                ans["grammar"], failed["grammar"] = gg.ask(q["text"]), False
                ans["always_unknown"], failed["always_unknown"] = "unknown", False
                rows.append({"session": s, "index": i, "former": q["former"], "gold": q["gold"], "answers": ans,
                             "failed": failed, "session_reading_empty": empty})
                if log:
                    log(s, i, q, ans, failed)
                if trace:
                    prog = " ".join(l.strip() for l in (d.get("program") or "").splitlines() if l.strip().startswith("?"))
                    print(f"      route {d.get('route')}, question line {prog or '(template)'}, goal {d.get('goal')}")
                    print(f"      statements used: {'; '.join(x.rstrip('.') for x in d.get('lines', [])) or '(none)'}")
                    print(f"      -> {where}")
                    rows[-1]["trace"] = {"route": d.get("route"), "goal": d.get("goal"), "stage": where,
                                         "lines": d.get("lines", [])}
        return rows, {"failed_fact_readings": lm.failed_readings}
    finally:
        gl.shutdown()
        gg.shutdown()


# ----------------------------------------------------------------------------- tracing (debug worlds only, logbook 119)
LIT = re.compile(r"(not\s+)?(\w+)\(([^()]*)\)")


def stage(mem, d: dict, gold: str) -> str:
    """Where a living answer comes from, or where the expected answer is lost: fact reading, memory (update or
    retrieval), question reading, or deduction. A heuristic read off the memory's own structures, never a criterion."""
    if d.get("failed"):
        return "question reading: the call failed"
    goal = d.get("goal")
    if not goal:
        return "question reading: no question line"
    lits = LIT.findall(goal)
    if not lits:
        return f"question reading: a question line the memory cannot use ({goal})"
    preds = {p for p, _n in mem.preds}
    notes = []
    for _neg, pred, args in lits:
        consts = [a.strip() for a in args.split(",") if a.strip()]
        if pred not in preds:
            notes.append(f"the predicate {pred} was never written by a fact reading")
        for c in consts:
            if c[:1].islower() and c not in mem.consts:
                notes.append(f"the constant {c} was never written by a fact reading")
    if d["answer"] == gold:
        return "ok" + (f" ({'; '.join(notes)})" if notes else "")
    if notes:
        return "naming (fact reading or question reading): " + "; ".join(notes)
    if d["answer"] != "unknown":
        return "deduction or memory: an asserted answer from the statements retrieved"
    if d.get("facts", 0) == 0:
        _neg, pred, args = lits[0]
        consts = [a.strip() for a in args.split(",")]
        if pred == "lives_in":
            told = [v for s_, v in mem.live_log if s_ == consts[0]]
            return ("memory (update or retrieval): residences of " + consts[0] + " stored in order " + " -> ".join(told)
                    + ", none retrieved for the question") if told else f"fact reading: no residence of {consts[0]} stored"
        return f"memory: no path in the graph from {consts[0]} to {pred} (a missing fact or rule reading, or a link not stored)"
    return "deduction: statements retrieved but they do not settle the question"


def right(r: dict, p: str) -> bool:
    return not r["failed"][p] and r["answers"][p] == r["gold"]


def asserted(r: dict, p: str) -> bool:
    return not r["failed"][p] and r["answers"][p] in ASSERTED and r["answers"][p] != r["gold"]


def score(rows: list) -> dict:
    out = {}
    for p in PIPELINES:
        n = len(rows)
        ok = sum(right(r, p) for r in rows)
        sub = lambda pred: [sum(right(r, p) for r in rows if pred(r)), sum(1 for r in rows if pred(r))]
        out[p] = {"right": ok, "n": n, "pct": round(100 * ok / max(1, n), 2), "asserted_errors": sum(asserted(r, p) for r in rows),
                  "failed_question_readings": sum(r["failed"][p] for r in rows),
                  "former": sub(lambda r: r["former"]), "not_former": sub(lambda r: not r["former"]),
                  "per_gold": {g: sub(lambda r, g=g: r["gold"] == g) for g in GOLDS}}
    return out


def criteria(rows: list, sc: dict) -> dict:
    L = sc["living"]
    f1 = 100 * L["right"] >= F1_PCT * L["n"] and L["asserted_errors"] == 0      # exact, not the rounded pct
    only_concat = sum(asserted(r, "concat") and not asserted(r, "living") for r in rows)
    only_living = sum(asserted(r, "living") and not asserted(r, "concat") for r in rows)
    p = sign_test(only_concat, only_living)
    f2 = L["asserted_errors"] < sc["concat"]["asserted_errors"] and p < 0.05
    return {"F1": f1, "F2": f2,
            "F2_text": "advantage over concat established" if f2 else "advantage over concat not established",
            "F2_discordant": {"only_concat_asserted": only_concat, "only_living_asserted": only_living, "p": p}}


# ----------------------------------------------------------------------------- modes
def make_translator(client, model):
    import grandnexus.llm_interface.translator_v5 as T
    return T.Translator(client=client, model=model)


def cost_of(tr, model):
    try:
        import cost
        return cost.from_receipts(tr.receipts, model)
    except Exception:  # noqa: BLE001
        return None


def dry_run(c: dict) -> dict:
    # per call, at the standard rate (claude-sonnet-5-5, logbook 101 and 113): a session reading about $0.0076, a free
    # question reading about $0.0035, a concat reading about $0.006 + $0.0002 per fact in its text
    told = 0
    concat = 0.0
    for w in c["_worlds"]:
        told = 0
        for s in w["sessions"]:
            told += len(s["facts"])
            concat += len(s["asks"]) * (0.006 + 0.0002 * told)
    usd = 1.15 * (c["fact_readings"] * 0.0076 + c["questions"] * 0.0035 + concat)
    print(f"track F: {c['worlds']} worlds, {c['sessions']} sessions, {c['fact_readings']} session readings, "
          f"{c['questions']} question readings + {c['questions']} concat readings (+ corrective rounds about 15%); "
          f"grammar and always_unknown 0 call; estimated ${usd:.2f} at the standard rate")
    return {"calls": c["fact_readings"] + 2 * c["questions"], "estimated_usd": round(usd, 2)}


def main(argv=None, client=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", required=True)
    ap.add_argument("--check", action="store_true", help="0 call: counts, shares and sha of a measurement file")
    ap.add_argument("--debug", action="store_true", help="the debug world (logbook 114): run and print everything")
    ap.add_argument("--trace", action="store_true", help="with --debug: each fact reading, question line, statements "
                    "used and where the expected answer is lost (logbook 119)")
    ap.add_argument("--expect-sha", help="the 16 first hex of the sha written in the LOGBOOK (measurement)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--model", default=READER_MODEL)
    ap.add_argument("--results-dir")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--as-118", action="store_true", help="the living memory as measured in logbook 118 (ontology 2, "
                    "repair 0), for a before / after on a debug world")
    a = ap.parse_args(argv)
    path = pathlib.Path(a.file)
    worlds = parse_world_file(path.read_text(encoding="utf-8"))
    sha = content_sha(worlds)
    c = counts(worlds)
    c["_worlds"] = worlds
    lacks = [] if a.debug else minima(c)
    public = {k: v for k, v in c.items() if k != "_worlds"}
    print(f"{path.name}: {c['worlds']} worlds, {c['sessions']} sessions, {c['facts']} facts, {c['questions']} questions "
          f"(expected yes {c['gold']['yes']}, no {c['gold']['no']}, unknown {c['gold']['unknown']} = "
          f"{100 * c['unknown_share']:.1f}%; ask[former] {c['former']} = {100 * c['former_share']:.1f}%); sha {sha[:16]}"
          + ("" if a.debug else ("; minima ok" if not lacks else "; NOT FIT: " + "; ".join(lacks))))
    if a.check:
        return {"counts": public, "sha": sha, "fit": not lacks}
    if a.trace and not a.debug:
        raise SystemExit("STOP: --trace prints the items: debug worlds only (--debug)")
    if a.debug and a.expect_sha:
        raise SystemExit("STOP: --debug and --expect-sha together: the debug world is never the measured file")
    if not a.debug:
        if lacks:
            raise SystemExit("STOP: the file does not meet the minima of logbook 114")
        if not a.expect_sha:
            raise SystemExit("STOP: a measurement needs --expect-sha (the sha written in the LOGBOOK before the run)")
        if not sha.startswith(a.expect_sha.lower()) or len(a.expect_sha) < 16:
            raise SystemExit(f"STOP: the file's sha {sha[:16]} is not the expected {a.expect_sha} (16 hex at least)")
        rdir = pathlib.Path(a.results_dir or RESULTS_DIR)
        for f in rdir.glob("living_world_F_measurement_*.json"):
            if json.loads(f.read_text(encoding="utf-8")).get("sha") == sha:
                raise SystemExit(f"STOP: this file was already measured ({f.name}); a file is measured once")
    if a.dry_run:
        return dry_run(c)
    logging.disable(logging.CRITICAL)
    if client is None:
        from grandnexus.llm_interface.translator_v5 import _default_client
        client = _default_client()
    tr_living, tr_concat = make_translator(client, a.model), make_translator(client, a.model)

    def show(s, i, q, ans, failed):
        print(f"  s{s + 1} q{i + 1}{' [former]' if q['former'] else ''}: {q['text']}  expected {q['gold']} | "
              + " | ".join(f"{p} {ans[p]}{' (FAILED)' if failed[p] else ''}" for p in PIPELINES))

    rows, failed_facts = [], 0
    for k, w in enumerate(worlds):
        if a.debug:
            print(f"world {w['name']}")
        r, info = run_world(w, tr_living, tr_concat, show if a.debug else None, trace=a.trace,
                            **({"ontology": 2, "repair": 0} if a.as_118 else {}))
        for x in r:
            x["world"] = k
        rows += r
        failed_facts += info["failed_fact_readings"]
        if not a.debug:
            print(f"  world {k + 1}/{len(worlds)}: {len(r)} questions")
    sc = score(rows)
    crit = criteria(rows, sc)
    empty = sum(1 for x in {(r["world"], r["session"]): r["session_reading_empty"] for r in rows}.values() if x)
    for p in PIPELINES:
        v = sc[p]
        print(f"{p:15s} {v['right']}/{v['n']} = {v['pct']:.2f}%  asserted errors {v['asserted_errors']}  "
              f"failed question readings {v['failed_question_readings']}  former {v['former'][0]}/{v['former'][1]}")
    out = {"args": {k: v for k, v in vars(a).items() if k != "file"}, "file": path.name, "sha": sha,
           "mode": "debug" if a.debug else "measurement", "counts": public, "failed_fact_readings": failed_facts,
           "empty_session_readings": empty, "pipelines": sc, "criteria": crit,
           "cost": {"living": cost_of(tr_living, a.model), "concat": cost_of(tr_concat, a.model)}, "rows": rows}
    if a.debug:
        ok = failed_facts == 0 and all(not r["failed"]["living"] for r in rows) and len(rows) == c["questions"]
        out["debug_ok"] = ok
        print("DEBUG WORLD: " + ("ok (0 failed reading, every question answered)" if ok else
                                 "NOT OK (a failed reading or a question without answer): no measurement before it is ok"))
        print("(the debug world's score is never part of F)")
    else:
        print(f"F1 {'PASS' if crit['F1'] else 'FAIL'} (>= {F1_PCT:.0f}% right and 0 asserted error): "
              f"{sc['living']['pct']:.2f}%, {sc['living']['asserted_errors']} asserted")
        d = crit["F2_discordant"]
        print(f"F2 {crit['F2_text']}: asserted errors living {sc['living']['asserted_errors']} vs concat "
              f"{sc['concat']['asserted_errors']}; discordant only concat {d['only_concat_asserted']} | only living "
              f"{d['only_living_asserted']}, two-sided exact sign test p = {d['p']:.3g}")
    print(f"failed fact readings {failed_facts}, empty session readings {empty}")
    if not a.no_write:
        rdir = pathlib.Path(a.results_dir or RESULTS_DIR)
        rdir.mkdir(parents=True, exist_ok=True)
        f = rdir / f"living_world_F_{out['mode']}_{time.strftime('%Y-%m-%d_%H%M%S')}.json"
        f.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"report: {f.relative_to(ROOT) if f.is_relative_to(ROOT) else f}")
    return out


if __name__ == "__main__":
    try:
        main()
    except FormatError as e:
        print(f"FORMAT: {e}")
        sys.exit(2)

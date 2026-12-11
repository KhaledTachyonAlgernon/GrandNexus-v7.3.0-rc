#!/usr/bin/env python
"""
Preview before writing (track 2, sandbox, logbook 172): before a reading is stored in the living memory, show what the
memory is about to record, in the memory's own categories, next to a plain paraphrase of the reading's statements.

  preview     the reading's program is stored in a SHADOW copy of the memory (same Memory class, same add_program,
              the earlier told programs replayed first), and the result is described in the memory's categories:
              residences per person (now / before, as the succession of lives_in events gives them), properties per
              person, rules (with all their conditions), and the relations the memory keeps as plain links (no
              residence, no time). Alerts point at a statement or a sentence:
                place  a two-place relation about a place or a home that is not lives_in (the memory will not treat it
                       as residence)
                time   a time word inside a predicate name (the memory has no tense: it keeps it as a present property
                       or a plain link)
                unread a sentence of the text that no statement is anchored to
  paraphrase  each statement of the program rendered as an English sentence from its names (the dumb control: what a
              rephrasing of the logical translation would show)

The real memory is written afterwards exactly as gn.tell does (corrections off): nothing in the preview changes it.
Sandbox only.

  python -W ignore tools/reading_preview.py --quiz Q.json --program READING.nx     # an archived or scripted reading, 0 call
  python -W ignore tools/reading_preview.py --quiz Q.json --dry-run
  bash: ANTHROPIC_API_KEY="$GRANDNEXUS_API_KEY" python -W ignore tools/reading_preview.py --quiz Q.json --expect-sha SHA --preflight --run
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import logging
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
OUT_DIR = ROOT / "tests_lab" / "resultats" / "living"

PLACE_WORDS = {"live", "lives", "lived", "living", "reside", "resides", "resided", "resident", "residence", "moved", "move",
               "moves", "home", "house", "flat", "apartment", "settled", "settle", "dwell", "stays", "stayed"}
TIME_WORDS = {"former", "formerly", "before", "previous", "previously", "past", "ex", "used", "earlier", "once", "old",
              "ago", "longer", "until", "since", "still", "then", "later", "now", "anymore", "originally"}
NOT_PLACE = {"has_address_in", "works_in", "office_in"}      # ontology v3: an address is not a residence (no alert)


def words(name: str) -> list:
    return [w for w in re.split(r"[_\W]+", name.lower()) if w]


def sentences(text: str) -> list:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def covers(anchor: str, sentence: str) -> bool:
    a, s = (anchor or "").strip().rstrip("."), sentence.strip().rstrip(".")
    return bool(a) and (a in s or s in a)


def nice(x: str) -> str:
    return x.replace("_", " ")


def person(x: str) -> str:
    return x[:1].upper() + x[1:]


# ---------------------------------------------------------------------------------------------- paraphrase (control)
def paraphrase(prog) -> list:
    """Each statement of the program as an English sentence built from its names, in program order."""
    out = []
    for lit, sid, knowledge in prog.facts:
        if knowledge:
            continue
        a = lit.atom
        neg = " not" if lit.neg else ""
        if len(a.args) == 1:
            txt = f"{person(a.args[0])} is{neg} {nice(a.pred)}."
        elif a.pred == "lives_in" and len(a.args) == 2:
            txt = f"{person(a.args[0])} does{neg} live in {person(a.args[1])}." if lit.neg else \
                  f"{person(a.args[0])} lives in {person(a.args[1])}."
        else:
            txt = f"{person(a.args[0])}{neg} {nice(a.pred)} {', '.join(person(x) for x in a.args[1:])}."
        out.append({"sid": sid, "statement": str(lit), "text": txt, "anchor": prog.anchors.get(sid)})
    for r in prog.rules:
        if r.knowledge:
            continue
        conds = " and ".join(("not " if b.neg else "") + nice(b.atom.pred) for b in r.body)
        head = ("not " if r.head.neg else "") + nice(r.head.atom.pred)
        out.append({"sid": r.sid, "statement": str(r), "text": f"Anyone who is {conds} is {head}.",
                    "anchor": prog.anchors.get(r.sid)})
    return out


# ---------------------------------------------------------------------------------------------- preview
def shadow_memory(lm):
    """A copy of the living memory built the same way (Memory class, replay of the told programs, sessions kept)."""
    from grandnexus.memory.living import Memory
    from grandnexus.nexus_logic import parse
    m = Memory(reach=lm.repair >= 1, former=lm.repair >= 2, names=lm.repair >= 2)   # logbook 176: same flags
    started = False
    for e in lm.journal:
        if e[0] == "session":
            m.new_session()
            started = True
        elif e[0] == "program":
            m.add_program(parse(e[2], require_anchor=False))
    if not started:
        m.new_session()
    return m


def residences(m) -> dict:
    """person -> {"now": [city], "before": [cities]} from the memory's residence events (as the open questions read them)."""
    out = {}
    for e in m.epi.events.values():
        md = e.metadata or {}
        if md.get("relation") != "lives_in":
            continue
        r = out.setdefault(md["subject"], {"now": [], "before": []})
        if md.get("superseded_by"):
            continue
        if md.get("derived"):
            r["before"].append(md["value"])
        else:
            r["now"] = [md["value"]]
    for r in out.values():
        r["before"] = [c for c in dict.fromkeys(r["before"]) if c not in r["now"]]
    return out


def preview(lm, text: str, prog) -> dict:
    """What the memory is about to record from this reading, in its categories, and the alerts."""
    m = shadow_memory(lm)
    m.add_program(prog)
    props, links, rules, alerts = {}, [], [], []
    for lit, sid, knowledge in prog.facts:
        if knowledge:
            continue
        a, anchor = lit.atom, prog.anchors.get(sid)
        if len(a.args) == 1:
            props.setdefault(a.args[0], []).append(("not " if lit.neg else "") + nice(a.pred))
        elif a.pred == "lived_in" and len(a.args) == 2 and lm.repair >= 2 and not lit.neg:
            pass                                       # logbook 176: a told former residence, shown under "before"
        elif a.pred == "lives_in" and len(a.args) == 2:
            if lit.neg:
                links.append({"statement": str(lit), "anchor": anchor, "note": "told negation of a residence"})
        else:
            links.append({"statement": str(lit), "anchor": anchor})
            if a.pred not in NOT_PLACE and set(words(a.pred)) & PLACE_WORDS:
                alerts.append({"kind": "place", "statement": str(lit), "anchor": anchor,
                               "why": f"a place or home linked to {person(a.args[0])} that will NOT be recorded as residence"})
        tw = set(words(a.pred)) & TIME_WORDS
        if tw:
            alerts.append({"kind": "time", "statement": str(lit), "anchor": anchor,
                           "why": f"time word '{sorted(tw)[0]}' in a name: the memory has no tense and keeps it as "
                                  + ("a present property" if len(a.args) == 1 else "a plain link")})
    for r in prog.rules:
        if r.knowledge:
            continue
        conds = " and ".join(("not " if b.neg else "") + nice(b.atom.pred) for b in r.body)
        rules.append({"statement": str(r), "anchor": prog.anchors.get(r.sid),
                      "text": f"every {conds} is {('not ' if r.head.neg else '') + nice(r.head.atom.pred)}"})
    anchors = [prog.anchors.get(sid) for _l, sid, k in prog.facts if not k] + [prog.anchors.get(r.sid) for r in prog.rules]
    for s in sentences(text):
        if not any(covers(x, s) for x in anchors if x):
            alerts.append({"kind": "unread", "statement": None, "anchor": s, "why": "no statement is anchored to this sentence"})
    res = residences(m)
    people = sorted(set(res) | set(props))
    lines = ["WHAT I WILL RECORD"]
    for p in people:
        r = res.get(p, {"now": [], "before": []})
        lines.append(f"  {person(p)}: lives now in {', '.join(map(person, r['now'])) or 'NOT RECORDED'}; "
                     f"before: {', '.join(map(person, r['before'])) or 'none'}; "
                     f"is: {', '.join(props.get(p, [])) or 'nothing'}")
    for r in rules:
        lines.append(f"  rule: {r['text']}")
    for k in links:
        lines.append(f"  kept as a plain link (no residence, no time): {k['statement']}")
    for al in alerts:
        lines.append(f"  ALERT {al['kind']}: {al['statement'] or repr(al['anchor'])}: {al['why']}")
    return {"residences": res, "properties": props, "rules": rules, "links": links, "alerts": alerts, "text": lines}


# ---------------------------------------------------------------------------------------------- scoring (n°172)
def detection(quiz: dict, rows: list, alerts: list, n_statements: int) -> dict:
    """Mechanical scoring written in logbook 172. A question is 'missed' when GrandNexus's answer differs from the key.
    A missed question is detected when an alert's statement anchor or sentence overlaps one of its justifying
    sentences. An alert is unnecessary when it overlaps only sentences of questions answered as the key, or none."""
    def touches(al, q):
        return any(covers(al["anchor"], j) or covers(j, al["anchor"] or "") for j in q.get("justification", []) + q.get("trap", []))
    by_id = {q["id"]: q for q in quiz["questions"]}
    missed = [r["id"] for r in rows if not r["right"]]
    det = {i: [k for k, al in enumerate(alerts) if touches(al, by_id[i])] for i in missed}
    unnecessary = [k for k, al in enumerate(alerts) if not any(touches(al, by_id[i]) for i in missed)]
    stmt_alerts = sum(al["statement"] is not None for al in alerts)
    control = [k for k, al in enumerate(alerts) if any(touches(al, q) for q in quiz["questions"] if q.get("control"))]
    return {"missed": missed, "detected": [i for i in missed if det[i]], "alerts_per_missed": det,
            "alerts": len(alerts), "unnecessary_alerts": unnecessary, "alerts_on_control_passage": control,
            "random_flag_rate": round(stmt_alerts / n_statements, 3) if n_statements else None}


# ---------------------------------------------------------------------------------------------- run
def run(quiz: dict, client=None, program: str | None = None, reader_label: str = "translator") -> dict:
    """Empty memory; the story read once; preview and paraphrase computed BEFORE the memory is written; then the
    reading stored exactly as gn.tell stores it; then the questions."""
    import reading_quiz as RQ
    from grandnexus.llm_interface.translator_v5 import FakeClient
    from grandnexus.memory.living import READ_QUERY, lexicon_block
    gn, tr = RQ.boot_reader("translator", client if program is None else FakeClient([program]))
    lm = gn.core_modules["living_memory"]
    try:
        assert not lm.journal and not lm.sources, "the memory is not empty"
        story = quiz["story"]
        lm.new_session()                                   # as tell() opens the first session
        out = lm.translator.translate(story, READ_QUERY, lexicon_block(lm.mem, True, lm.ontology))   # tell()'s own call
        prog = out["parsed"]
        pv = preview(lm, story, prog)
        para = paraphrase(prog)
        n = lm._store_program(story, out["program"], prog)  # tell()'s own store (corrections off)
        res = {"reader": reader_label, "program": out["program"], "statements": n, "rejections": [str(r) for r in prog.rejections],
               "preview": pv, "paraphrase": para}
        rows = []
        for q in quiz["questions"]:
            d = gn.ask(q["question"], detail=True)
            row = {"id": q["id"], "question": q["question"], "answer": d.get("answer")}
            if "open" in d:
                row["citations"] = [u["sentence"] for e in d["answers"] for u in e["support"]]
            else:
                row.update(goal=d.get("goal"), route=d.get("route"), citations=[u["sentence"] for u in d.get("support", [])])
            row["right"] = RQ.score(q, row["answer"])
            rows.append(row)
        res["rows"] = rows
        res["right"] = sum(r["right"] for r in rows)
        res["detection"] = detection(quiz, rows, pv["alerts"], len(para))
        if tr is not None and program is None:
            import living_world as LW
            res.update(calls=len(tr.receipts), cost=LW.cost_of(tr, tr.model), model=tr.model, retries=len(tr.retry_log))
        return res
    finally:
        gn.shutdown()


def show(quiz: dict, res: dict) -> None:
    print(f"\nREADER {res['reader']}: {res['statements']} statements")
    print("PARAPHRASE (control)")
    for p in res["paraphrase"]:
        print(f"  {p['text']}")
    print("PREVIEW")
    for line in res["preview"]["text"]:
        print(line)
    print(f"ANSWERS {res['right']}/{len(res['rows'])} as the key")
    for q, r in zip(quiz["questions"], res["rows"]):
        got = r["answer"]
        got = ("I don't know" if got == [] else ", ".join(got)) if isinstance(got, list) else got
        exp = q["expected"]
        exp = ("I don't know" if exp == [] else ", ".join(exp)) if isinstance(exp, list) else exp
        print(f"  {q['id']:4s} {q['question']}  expected {exp}  got {got}  {'OK' if r['right'] else 'DIFF'}")
    d = res["detection"]
    print(f"DETECTION missed {d['missed']} detected {d['detected']}; alerts {d['alerts']}, unnecessary {len(d['unnecessary_alerts'])}, "
          f"on the correctly-read control passage {len(d['alerts_on_control_passage'])}; "
          f"random flagging rate {d['random_flag_rate']}")
    if "calls" in res:
        print(f"calls {res['calls']}, retries {res['retries']}, cost {res['cost']}")


def main(argv=None, client=None) -> dict:
    import reading_quiz as RQ
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quiz", required=True)
    ap.add_argument("--expect-sha")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--program", help="an nx program as the story's reading (archived or scripted), 0 call")
    ap.add_argument("--reader-label", default=None, help="who produced --program (recorded and printed)")
    ap.add_argument("--preflight", action="store_true")
    ap.add_argument("--run", action="store_true", help="the LLM reader, real calls; refused if this sha already ran")
    ap.add_argument("--out", default=str(OUT_DIR))
    a = ap.parse_args(argv)
    quiz = RQ.load_quiz(a.quiz)
    sha = RQ.quiz_sha(quiz)
    c = RQ.counts(quiz)
    print(f"quiz {quiz.get('name', a.quiz)}  sha {sha}  {c['questions']} questions ({c['yes_no']} yes/no, {c['open']} open)")
    print(f"LLM reader: 1 story reading + at most {c['yes_no']} question readings = {c['calls_max']} calls "
          f"({c['calls_worst']} with corrective rounds), + 1 pre-flight; estimated ${c['usd']} (worst ${c['usd_worst']}); "
          "preview and paraphrase: 0 call")
    bad = RQ.check_quiz(quiz) + [f"{q['id']}: trap sentence not verbatim" for q in quiz["questions"]
                                 for x in q.get("trap", []) if x not in quiz["story"]]
    if bad:
        raise SystemExit("STOP: form problems: " + "; ".join(bad))
    if a.dry_run:
        return {"sha": sha, **c}
    if a.expect_sha and a.expect_sha != sha:
        raise SystemExit(f"STOP: sha {sha} != expected {a.expect_sha}")
    logging.disable(logging.CRITICAL)
    results = {}
    if a.program:
        label = a.reader_label or f"program file {a.program}"
        results["program"] = run(quiz, program=pathlib.Path(a.program).read_text(encoding="utf-8"), reader_label=label)
        show(quiz, results["program"])
    if (a.preflight or a.run) and not a.expect_sha:
        raise SystemExit("STOP: --run and --preflight need --expect-sha")
    if a.preflight or a.run:
        if client is None:
            from grandnexus.llm_interface.translator_v5 import _default_client
            client = _default_client()
    if a.preflight:
        import living_world as LW
        from grandnexus.memory.living import READ_QUERY
        tr = LW.make_translator(client, "claude-sonnet-5-5")
        tr.corrective_rounds = 0
        p = tr.translate("Ann lives in Lyon.", READ_QUERY)["program"]
        ok = "lives_in(ann" in p.replace(" ", "")
        print(f"PRE-FLIGHT {'PASS' if ok else 'FAIL'}: 1 call, model {tr.receipts[-1].model}, cost {LW.cost_of(tr, tr.model)}")
        if not ok:
            raise SystemExit("STOP: pre-flight failed")
    if a.run:
        out = pathlib.Path(a.out)
        done = [p for p in out.glob("reading_preview_run_*.json") if json.loads(p.read_text(encoding="utf-8")).get("sha") == sha]
        if done:
            raise SystemExit(f"STOP: this quiz already ran ({done[0].name}): its first answers are the ones that count")
        results["translator"] = run(quiz, client, reader_label="translator (claude-sonnet-5-5, F' configuration)")
        show(quiz, results["translator"])
    if a.run or a.program:
        out = pathlib.Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        name = f"reading_preview_{'run' if a.run else 'program'}_{stamp}.json"
        rec = {"sha": sha if a.run else None, "quiz_sha": sha, "quiz": a.quiz, "command": " ".join(sys.argv), "results": results}
        (out / name).write_text(json.dumps(rec, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
        print(f"\nsaved {out / name}")
    return results


if __name__ == "__main__":
    main()

"""
Logbook 269 (sandbox, 0 API call): the learned residence constructions of step 1 (tools/construction_lab.py, v3) used as
a PRE-READER in front of the grammar reader, replayed on the seen step-0 debug worlds. Each told sentence that L reads
as SET / MOVE / KEEP / CORRECT about (person, city) is told as 'P lives in C.'; NONE is not told; FORMER and
abstentions are told as written (the grammar reader reads them as before). Questions and engine unchanged.

    python -W ignore tools/construction_replay.py
    python -W ignore tools/construction_replay.py --questions L    # logbook 272: + a question pre-reader (L or V)
    python -W ignore tools/construction_replay.py --strict         # logbook 276: abstention blocks every write
    python -W ignore tools/construction_replay.py --one-city       # logbook 275: both memories with grammar_one_city on

Question pre-reader (logbook 272, tools/question_lab.py, trained on every question family, seed 5 names / cities):
CUR -> asked as 'Does P live in C?'; NOT_CUR -> the same, yes / no swapped; FORMER -> yes if C is among the person's
former residences in the memory, otherwise unknown; NONE -> unknown; abstention -> the question as written.
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import construction_lab as CL                                                  # noqa: E402
import reader_attribution as RA                                                # noqa: E402

PREFIX = re.compile(r"^(These days|Actually|In fact|Last year|Years ago),\s*")


def slots(sentence: str):
    """(person, city) by position: the first capitalised word after an optional prefix, the last capitalised word."""
    body = PREFIX.sub("", sentence.strip())
    caps = re.findall(r"\b[A-Z][a-z]+\b", body)
    if len(caps) < 2:
        return None
    return caps[0], caps[-1]


def train_all(seed: int = 5) -> CL.Learned:
    import random
    rng = random.Random(seed)
    return CL.Learned(CL.sentences(CL.families(), rng, CL.NAMES[:18], CL.CITIES[:18]))


STRICT = False   # logbook 276: no fallback write of a residence after an abstention (or FORMER)
_EXTRACTOR = None
RES_FACT = re.compile(r"^(not )?live\(")


def fallback(sentence: str):
    """Strict mode: the grammar may still read an abstained sentence, unless it would write a residence from it."""
    global _EXTRACTOR
    if not STRICT:
        return sentence
    if _EXTRACTOR is None:
        from grandnexus.cognition.living import LivingMemory
        _EXTRACTOR = LivingMemory(reader="grammar").extractor
    facts = _EXTRACTOR.extract(sentence).facts
    return None if any(RES_FACT.match(f) for f in facts) else sentence


def pre_read(L, sentence: str):
    sl = slots(sentence)
    if not sl:
        return fallback(sentence), "ABSTAIN"
    p, c = sl
    op = L.read({"text": sentence, "p": p, "c": c})
    if op in ("SET", "MOVE", "KEEP", "CORRECT"):
        return f"{p} lives in {c}.", op
    if op == "NONE":
        return None, op
    return fallback(sentence), op


def question_reader(kind: str):
    import random
    import question_lab as Q
    Q.use_question_tables()
    train = Q.sentences(Q.families(), random.Random(5), CL.NAMES[:18], CL.CITIES[:18])
    return {"L": CL.Learned, "V": CL.VerbMod}[kind](train)


def ask_pre(QR, lm, q: str, persons: set) -> tuple:
    words = re.findall(r"\b[A-Z][a-z]+\b", q)[1:]
    ps = [w for w in words if w in persons]
    cs = [w for w in words if w not in persons and w not in ("These", "In")]
    if not ps or len(cs) != 1:
        return lm.ask(q), "ABSTAIN"
    p, c = ps[0], cs[0]
    op = QR.read({"text": q, "p": p, "c": c})
    if op in ("CUR", "NOT_CUR"):
        a = lm.ask(f"Does {p} live in {c}?")
        if op == "NOT_CUR":
            a = {"yes": "no", "no": "yes"}.get(a, a)
        return a, op
    if op == "FORMER":
        g = lm.extractor.extract(f"Does {p} live in {c}?").goals
        m = re.match(r"^live\((\w+),(\w+)\)$", g[0]) if g else None
        if m and m.group(2) in lm._residence(m.group(1))[1]:
            return "yes", op
        return "unknown", op
    if op == "NONE":
        return "unknown", op
    return lm.ask(q), op


def main(argv=None) -> dict:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", choices=("L", "V"))
    ap.add_argument("--strict", action="store_true",
                    help="logbook 276: an abstained / FORMER sentence from which the grammar would write a residence is held")
    ap.add_argument("--one-city", action="store_true", help="logbook 273/275: grammar_one_city on in both memories")
    args = ap.parse_args(argv)
    global STRICT
    STRICT = bool(args.strict)
    L = train_all()
    QR = question_reader(args.questions) if args.questions else None
    exp, worlds = RA.load()
    corr = {f: {(w, s, i): g for w, s, i, g in exp["gold_corrections"].get(f, [])} for f in RA.FILES}
    rows, reads = [], []
    for f in RA.FILES:
        for w, world in enumerate(worlds[f]):
            g_base, g_pre = RA._boot(), RA._boot()
            try:
                mb, mp = g_base.core_modules["living_memory"], g_pre.core_modules["living_memory"]
                mb.grammar_one_city = mp.grammar_one_city = bool(args.one_city)
                for s, sess in enumerate(world["sessions"]):
                    mb.new_session()
                    mp.new_session()
                    if sess["facts"]:
                        mb.tell(" ".join(sess["facts"]))
                        told = []
                        persons = getattr(mp, "_persons", set())
                        persons |= {sl[0] for sl in (slots(t) for t in sess["facts"]) if sl}
                        mp._persons = persons
                        for t in sess["facts"]:
                            new, op = pre_read(L, t)
                            reads.append({"file": f, "world": w, "session": s, "sentence": t, "op": op, "told": new})
                            if new:
                                told.append(new)
                        if told:
                            mp.tell(" ".join(told))
                    for i, q in enumerate(sess["asks"]):
                        gold = corr[f].get((w, s, i), q["gold"])
                        a = mb.ask(q["text"])
                        if QR is not None:
                            b, qop = ask_pre(QR, mp, q["text"], getattr(mp, "_persons", set()))
                        else:
                            b, qop = mp.ask(q["text"]), None
                        fam = exp["files"][f][w]["sessions"][s]["asks"][i]["family"]
                        rows.append({"file": f, "world": w, "session": s, "index": i, "family": fam, "gold": gold,
                                     "grammar": a, "pre_read": b, "question_op": qop})
            finally:
                g_base.shutdown()
                g_pre.shutdown()

    def score(key, rs):
        return {"n": len(rs), "right": sum(r[key] == r["gold"] for r in rs),
                "asserted": sum(r[key] not in (r["gold"], "unknown") for r in rs)}
    res = {"reads": reads, "rows": rows,
           "all": {k: score(k, rows) for k in ("grammar", "pre_read")},
           "residence": {k: score(k, [r for r in rows if r["family"] == "residence"]) for k in ("grammar", "pre_read")}}
    w = sum(r["pre_read"] == r["gold"] and r["grammar"] != r["gold"] for r in rows)
    l = sum(r["grammar"] == r["gold"] and r["pre_read"] != r["gold"] for r in rows)
    res["paired"] = {"pre_read_only_right": w, "grammar_only_right": l, "p": CL.sign_test(w, l)}
    if QR is None:
        for r in reads:
            print(f"  {r['op']:8} {r['sentence']!r} -> {r['told']!r}")
    else:
        from collections import Counter
        res["question_ops"] = dict(Counter(r["question_op"] for r in rows))
        print("question pre-reader:", res["question_ops"])
    print(json.dumps({k: res[k] for k in ("all", "residence", "paired")}, indent=1))
    name = "construction_replay_step0_worlds" + (f"_questions_{args.questions}" if args.questions else "") + \
        ("_one_city" if args.one_city else "") + ("_strict" if args.strict else "")
    out = ROOT / "tests_lab" / "resultats" / "living" / f"{name}.json"
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(f"written {out.relative_to(ROOT)}")
    return res


if __name__ == "__main__":
    main()

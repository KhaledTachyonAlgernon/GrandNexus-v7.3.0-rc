"""Exploratory scan: how often is the reference engine's `used` list a sufficient certificate?

Context: LOGBOOK 311-313 (issue #94) showed that after a case split `used` can name one branch only.
This tool measures, on random closed propositional NX programs, every path of `decide()` (single
engine, reductio, case split, formula refutation, inconsistent base) and checks two things against
an independent truth-table oracle that never imports the engine's reasoning:

1. verdict:  is the engine verdict the classical entailment verdict of the whole program?
2. support:  for yes / no / contradictory, do the cited statement IDs alone entail the verdict
             (yes: cited |= q, no: cited |= not q, contradictory: cited is unsatisfiable)?

It is a development aid for an independent proof auditor (codex/investigation-06): it shows which
engine paths produce insufficient or empty citations, with minimal reproducible programs.
Exploratory only: no criterion, no claim, no API call, no protected material. Programs are synthetic
and generated from the seed, so they are not "unseen" for anyone who has run the same seed.

Usage:
  python -W ignore tools/scan_used_certificates.py --n 3000 --seed 20261221
  python -W ignore tools/scan_used_certificates.py --n 3000 --seed 20261221 --examples 2 --jsonl out.jsonl
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import random
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from grandnexus.nexus_logic.core import ENGINE_VERSION, parse, decide  # noqa: E402

# ----------------------------------------------------------------------------- generator (text only)


def _lit(rng, atoms, p_neg=0.35):
    a = rng.choice(atoms)
    return ("not " + a) if rng.random() < p_neg else a


def gen_program(rng, n_atoms):
    atoms = [chr(ord("a") + i) for i in range(n_atoms)]
    lines = []
    for _ in range(rng.randint(0, 3)):
        lines.append(f"{_lit(rng, atoms)}.")
    for _ in range(rng.randint(1, 4)):
        body = [_lit(rng, atoms) for _ in range(rng.randint(1, 2))]
        head = _lit(rng, atoms)
        if head.replace("not ", "") in {b.replace("not ", "") for b in body}:
            continue
        lines.append(f"{' & '.join(dict.fromkeys(body))} => {head}.")
    for _ in range(rng.randint(0, 2)):
        x, y = rng.sample(atoms, 2)
        lits = [("not " + x) if rng.random() < 0.25 else x, ("not " + y) if rng.random() < 0.25 else y]
        if rng.random() < 0.5:
            lines.append(f"{lits[0]} | {lits[1]}.")
        else:
            b = _lit(rng, [a for a in atoms if a not in (x, y)] or atoms)
            lines.append(f"{b} => {lits[0]} | {lits[1]}.")
    r = rng.random()
    if r < 0.7:
        q = _lit(rng, atoms, 0.2)
    elif r < 0.85:
        x, y = rng.sample(atoms, 2)
        q = f"{x} & {y}"
    else:
        x, y = rng.sample(atoms, 2)
        q = f"{x} | {y}"
    rng.shuffle(lines)
    lines.append(f"? {q}.")
    return "\n".join(lines)

# ----------------------------------------------------------------------------- independent oracle
# Clauses are built from the parsed statement objects (text -> structure only); the reasoning is a
# plain enumeration of assignments, sharing nothing with the engine's chase, reductio or case split.


def _l(lit):
    return (str(lit.atom), not lit.neg)          # (atom, polarity)


def clauses_by_sid(prog):
    out = {}
    for lit, sid, _ in prog.facts:
        out[sid] = [[_l(lit)]]
    for r in prog.rules:
        out[r.sid] = [[(a, not p) for a, p in map(_l, r.body)] + [_l(r.head)]]
    for lits, sid, _ in prog.disjunctions:
        out[sid] = [[_l(x) for x in lits]]
    for r in prog.drules:
        out[r.sid] = [[(a, not p) for a, p in map(_l, r.body)] + [_l(h) for h in r.heads]]
    return out


def question_fn(prog):
    q = prog.questions[0]
    if q and q[0] == "formula":
        f = q[1]

        def ev(g, m):
            if not isinstance(g, tuple):
                a, p = _l(g)
                return m[a] == p
            if g[0] == "not":
                return not ev(g[1], m)
            if g[0] == "and":
                return ev(g[1], m) and ev(g[2], m)
            return ev(g[1], m) or ev(g[2], m)
        atoms = set()

        def coll(g):
            if not isinstance(g, tuple):
                atoms.add(_l(g)[0])
            else:
                for x in g[1:]:
                    coll(x)
        coll(f)
        return (lambda m: ev(f, m)), atoms
    lits = [_l(x) for x in q]
    return (lambda m: all(m[a] == p for a, p in lits)), {a for a, _ in lits}


def models(clauses, atoms):
    atoms = sorted(atoms)
    for bits in itertools.product((False, True), repeat=len(atoms)):
        m = dict(zip(atoms, bits))
        if all(any(m[a] == p for a, p in c) for c in clauses):
            yield m


def verdict(clauses, atoms, qf):
    ms = list(models(clauses, atoms))
    if not ms:
        return "contradictory"
    vals = {qf(m) for m in ms}
    if vals == {True}:
        return "yes"
    if vals == {False}:
        return "no"
    return "unknown"


def engine_path(v, prog):
    n = v.note or ""
    q = prog.questions[0]
    if q and q[0] == "formula":
        return "formula-refutation"
    if "holds in all" in n:
        return "case-split-all-leaves"
    if "branches is inconsistent" in n or "premises are inconsistent" in n:
        return "inconsistent-by-split"
    if "refutation" in n and "reductio" not in n:
        return "ref-2.3-formula-fallback"
    if "reductio" in n:
        return "reductio"
    if "branches disagree" in n:
        return "case-split-disagree"
    if v.answer == "contradictory":
        return "contradiction-in-closure"
    return "single-engine" if not (prog.disjunctions or prog.drules) else "case-split-other"

# ----------------------------------------------------------------------------- scan


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=3000)
    ap.add_argument("--seed", type=int, default=20261221)
    ap.add_argument("--atoms", type=int, default=5)
    ap.add_argument("--examples", type=int, default=1, help="shortest examples printed per defect class")
    ap.add_argument("--jsonl", help="write auditor inputs {program, claim, used, expected_full, expected_status}")
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)
    tally, ex, tally_dumb = Counter(), {}, Counter()
    rng_dumb = random.Random(a.seed + 1)
    out = open(a.jsonl, "w", encoding="utf-8") if a.jsonl else None
    for _ in range(a.n):
        text = gen_program(rng, a.atoms)
        prog = parse(text)
        if prog.rejections or not prog.questions:
            tally[("rejected", "-", "-", "-")] += 1
            continue
        v = decide(prog)
        by_sid = clauses_by_sid(prog)
        qf, q_atoms = question_fn(prog)
        atoms = {x for cs in by_sid.values() for c in cs for x, _ in c} | q_atoms
        full = verdict([c for cs in by_sid.values() for c in cs], atoms, qf)
        cited = [s for s in v.used if s != "hypothesis"]
        bad_ids = [s for s in cited if s not in by_sid]
        if v.answer != full:
            status = "wrong"
        elif v.answer == "unknown":
            status = "verified"
        elif bad_ids:
            status = "invalid-id"
        elif not cited:
            status = "insufficient-empty"
        else:
            cl = [c for s in cited for c in by_sid[s]]
            status = "verified" if verdict(cl, atoms, qf) == v.answer else "insufficient"
        path = engine_path(v, prog)
        if v.answer == full and full != "unknown" and cited and not bad_ids:
            # dumb witness: same number of IDs drawn at random from the program's statements
            dumb = rng_dumb.sample(sorted(by_sid), min(len(cited), len(by_sid)))
            dcl = [c for s in dumb for c in by_sid[s]]
            tally_dumb[path, verdict(dcl, atoms, qf) == full] += 1
        tally[(path, v.answer, full, status)] += 1
        key = (path, status)
        if status != "verified" and (key not in ex or len(ex[key][0]) > len(text)):
            ex[key] = (text, v.answer, sorted(cited), full)
        if out:
            out.write(json.dumps({"program": text, "claim": v.answer, "used": cited, "expected_full": full,
                                  "expected_status": status, "engine_path": path}) + "\n")
    if out:
        out.close()
    print(f"engine {ENGINE_VERSION} | seed {a.seed} | n {a.n} | atoms {a.atoms}")
    print(f"{'path':28} {'engine':14} {'full':14} {'status':20} count")
    for k, c in sorted(tally.items(), key=lambda kv: (kv[0][0], -kv[1])):
        print(f"{k[0]:28} {k[1]:14} {k[2]:14} {k[3]:20} {c}")
    decided = sum(c for k, c in tally.items() if k[1] in ("yes", "no", "contradictory") and k[3] != "wrong")
    good = sum(c for k, c in tally.items() if k[1] in ("yes", "no", "contradictory") and k[3] == "verified")
    wrong = sum(c for k, c in tally.items() if k[3] == "wrong")
    print(f"decided and correct: {decided} | sufficient citations: {good} | wrong verdicts: {wrong}")
    for p in sorted({k[0] for k in tally_dumb}):
        print(f"dumb witness (random IDs, same count as non-empty used) on {p}: "
              f"{tally_dumb[p, True]}/{tally_dumb[p, True] + tally_dumb[p, False]} sufficient")
    if a.examples:
        print("\nshortest example per non-verified (path, status):")
        for (path, status), (text, ans, cited, full) in sorted(ex.items()):
            print(f"--- {path} / {status}: engine {ans}, used {cited}, full {full}")
            print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())

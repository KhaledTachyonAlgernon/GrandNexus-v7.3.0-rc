"""Exploratory random differential for a proof auditor (codex/investigation-06 `tools/audit_proof.py`).

Generates random closed propositional NX programs with nested compound questions (not / & / |,
depth <= 3), optional withdrawals ("omit"), explicit citations (engine, random, empty) or automatic
mode, sends them to the auditor executable as JSON lines, and checks every answer with the truth-table
oracle of tools/scan_used_certificates.py (no DPLL, no engine reasoning):

- full verdict of the remaining statements;
- status: wrong if claim != full; else insufficient if a cited ID is unknown/withdrawn or the cited
  statements do not entail a definite claim; else verified;
- support entails full and is minimal by inclusion; countermodel satisfies the cited statements and
  falsifies the claim; the two models of an unknown satisfy everything and split the question.

Exploratory, 0 API, no claim; programs are synthetic and reproducible from the seed.
  python -W ignore tools/diff_audit_proof.py --auditor PATH/tools/audit_proof.py --n 5000 --seed 1
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from grandnexus.nexus_logic.core import decide, parse  # noqa: E402
from tools.scan_used_certificates import clauses_by_sid, gen_program, question_fn, verdict  # noqa: E402


def gen_formula(rng, atoms, depth):
    if depth == 0 or rng.random() < 0.3:
        return ("not " if rng.random() < 0.3 else "") + rng.choice(atoms)
    r = rng.random()
    if r < 0.2:
        return f"not ({gen_formula(rng, atoms, depth - 1)})"
    op = " & " if r < 0.6 else " | "
    return f"({gen_formula(rng, atoms, depth - 1)}{op}{gen_formula(rng, atoms, depth - 1)})"


def make_request(rng, n_atoms):
    atoms = [chr(ord("a") + i) for i in range(n_atoms)]
    text = gen_program(rng, n_atoms).rsplit("\n", 1)[0]
    q = gen_formula(rng, atoms, 3) if rng.random() < 0.7 else rng.choice(atoms)
    text += f"\n? {q}."
    prog = parse(text)
    if prog.rejections or len(prog.questions) != 1:
        return None
    sids = sorted(clauses_by_sid(prog), key=lambda s: int(s[1:]))
    req = {"program": text}
    if sids and rng.random() < 0.4:
        req["omit"] = rng.sample(sids, rng.randint(1, min(2, len(sids))))
    mode = rng.random()
    if mode < 0.25:
        return req                                           # automatic: engine claim and used
    if mode < 0.5:
        v = decide(parse(text))
        req["claim"], req["used"] = v.answer, [s for s in v.used if s != "hypothesis"]
    else:
        req["claim"] = rng.choice(["yes", "no", "unknown", "contradictory"])
        req["used"] = rng.sample(sids, rng.randint(0, len(sids))) if sids else []
    return req


def oracle(req, res):
    prog = parse(req["program"])
    by = {k: v for k, v in clauses_by_sid(prog).items() if k not in req.get("omit", [])}
    qf, qa = question_fn(prog)
    atoms = {x for cs in clauses_by_sid(prog).values() for c in cs for x, _ in c} | qa

    def ent(ids):
        return verdict([c for s in ids for c in by[s]], atoms, qf)

    def mdl(m):
        return {a: bool(m.get(a[5:-1] if a.startswith("prop(") else a, False)) for a in atoms}

    def sat(m, ids):
        return all(any(m[a] == p for a, p in c) for s in ids for c in by[s])

    full = ent(list(by))
    if "claim" in req and "used" in req:
        claim, used = req["claim"], req["used"]
    else:
        omitted = parse(req["program"])
        om = set(req.get("omit", []))
        omitted.facts = [x for x in omitted.facts if x[1] not in om]
        omitted.disjunctions = [x for x in omitted.disjunctions if x[1] not in om]
        omitted.rules = [x for x in omitted.rules if x.sid not in om]
        omitted.drules = [x for x in omitted.drules if x.sid not in om]
        v = decide(omitted, use_knowledge=False)
        claim, used = v.answer, [s for s in v.used if s != "hypothesis"]
    known = [s for s in used if s in by]
    if claim != full:
        status = "wrong"
    elif len(known) < len(set(used)):
        status = "insufficient"
    elif claim != "unknown" and ent(known) != claim:
        status = "insufficient"
    else:
        status = "verified"
    errs = []
    if res.get("full") != full:
        errs.append(f"full {res.get('full')} != {full}")
    if res.get("status") != status:
        errs.append(f"status {res.get('status')} != {status}")
    if res.get("claim") != claim:
        errs.append(f"claim {res.get('claim')} != {claim}")
    if full != "unknown" and not errs:
        s = res.get("support") or []
        if not set(s) <= set(by) or ent(s) != full:
            errs.append("support does not entail full")
        elif any(ent([x for x in s if x != y]) == full for y in s):
            errs.append("support not minimal")
    if full == "unknown" and not errs:
        ms = res.get("models") or []
        if len(ms) != 2 or not all(sat(mdl(m), list(by)) for m in ms) or \
                not (qf(mdl(ms[0])) and not qf(mdl(ms[1]))):
            errs.append("unknown models invalid")
    cm = res.get("countermodel")
    if cm is not None and not errs and claim in ("yes", "no") and claim == full:
        m = mdl(cm)
        if not sat(m, known) or qf(m) != (claim == "no"):
            errs.append("countermodel invalid")
    return status, errs


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--auditor", required=True)
    ap.add_argument("--n", type=int, default=5000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--atoms", type=int, default=5)
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)
    reqs = [r for r in (make_request(rng, a.atoms) for _ in range(a.n)) if r]
    inp = "".join(json.dumps(r) + "\n" for r in reqs)
    out = subprocess.run([sys.executable, "-W", "ignore", "-B", a.auditor], input=inp, capture_output=True,
                         text=True, encoding="utf-8").stdout.splitlines()
    assert len(out) == len(reqs), (len(out), len(reqs))
    tally, shortest = Counter(), {}
    for req, line in zip(reqs, out):
        res = json.loads(line)
        if res.get("status") == "unsupported":
            # every generated request is inside the auditor's fragment: a refusal is a disagreement
            tally["unsupported", res.get("reason"), "DIFF"] += 1
            shortest.setdefault("unsupported " + str(res.get("reason")), (req, res, "unsupported in fragment"))
            continue
        status, errs = oracle(req, res)
        mode = "auto" if "used" not in req else "explicit"
        tally[mode, "omit" if req.get("omit") else "-", status, "OK" if not errs else "DIFF"] += 1
        for e in errs:
            k = e.split(" ")[0] + " " + e.split(" ")[1]
            if k not in shortest or len(shortest[k][0]["program"]) > len(req["program"]):
                shortest[k] = (req, res, e)
    print(f"seed {a.seed} | requests {len(reqs)} | auditor {a.auditor}")
    for k, v in sorted(tally.items(), key=str):
        print(" ".join(map(str, k)), v)
    diffs = sum(v for k, v in tally.items() if k[-1] == "DIFF")
    print(f"disagreements: {diffs}")
    for k, (req, res, e) in shortest.items():
        print("---", e)
        print(json.dumps(req))
        print(json.dumps({x: res.get(x) for x in ("status", "full", "claim", "support", "missing")}))
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main())

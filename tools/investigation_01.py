"""Issue #94, logbook 308. Offline question generation on a tiny ground fragment.

A clause is a tuple of signed integers. A theory maps a source ID to a clause.
The candidate only sees the clauses and the observation schema. It does not get
a truth table. All observations are hypothetical and all inputs stay immutable.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Observable:
    atom: int
    name: str
    rank: int
    cost: int = 1
    upstream: bool = True   # Independent provenance review, never inferred from B.


SCHEMA = (Observable(1, "X", 0), Observable(2, "Y", 1))
TARGET = 3
BUDGET = 1
DECIDED = {"yes", "no"}


def refutation(theory, assumptions=()):
    """Davis-Putnam elimination. Return original IDs for a contradiction, else None."""
    clauses = {frozenset(c): frozenset([sid]) for sid, c in theory.items()}
    for lit in assumptions:
        clauses[frozenset([lit])] = frozenset()
    for atom in sorted({abs(lit) for c in clauses for lit in c}):
        if frozenset() in clauses:
            break
        pos, neg, rest = [], [], {}
        for clause, support in clauses.items():
            if atom in clause:
                pos.append((clause - {atom}, support))
            elif -atom in clause:
                neg.append((clause - {-atom}, support))
            else:
                rest[clause] = support
        for lhs, left in pos:
            for rhs, right in neg:
                resolvent = lhs | rhs
                if any(-lit in resolvent for lit in resolvent):
                    continue
                proof = left | right
                if resolvent not in rest or len(proof) < len(rest[resolvent]):
                    rest[resolvent] = proof
        clauses = rest
    return clauses.get(frozenset())


def model(theory, assumptions, atoms):
    """Recover one satisfying assignment by self-reduction, without enumerating worlds."""
    chosen = list(assumptions)
    for atom in atoms:
        if atom not in chosen and -atom not in chosen:
            chosen.append(-atom if refutation(theory, chosen + [-atom]) is None else atom)
    return sum(int(a in chosen) << i for i, a in enumerate(reversed(atoms)))


def assess(theory, target, observation=None, atoms=(1, 2, 3)):
    given = () if observation is None else (observation,)
    if refutation(theory, given) is not None:
        return dict(state="conflict", sources=[], models=[])
    for sign, verdict in ((target, "yes"), (-target, "no")):
        sources = refutation(theory, given + (-sign,))
        if sources is not None:
            return dict(state=verdict, sources=sorted(sources), models=[])
    worlds = [model(theory, given + (s,), atoms) for s in (-target, target)]
    return dict(state="unknown", sources=[], models=worlds)


def conditional(theory, target, prop, answer, atoms=(1, 2, 3)):
    if answer is None:
        return assess(theory, target, atoms=atoms)
    return assess(theory, target, prop.atom if answer else -prop.atom, atoms)


def options(theory, schema, target, budget, atoms=(1, 2, 3)):
    """Instantiate eligible properties on the single object in this fragment."""
    for prop in schema:
        if not prop.upstream or prop.atom == target or prop.cost > budget:
            continue
        branches = {str(b): conditional(theory, target, prop, b, atoms) for b in (0, 1)}
        if any(c["state"] == "conflict" for c in branches.values()):
            continue  # already fixed by the base
        score = sum(c["state"] in DECIDED for c in branches.values())
        yield prop, score, branches


def select(theory, schema=SCHEMA, target=TARGET, budget=BUDGET, atoms=(1, 2, 3)):
    state = assess(theory, target, atoms=atoms)["state"]
    result = dict(state=state, choice=None, branches={})
    if state == "unknown":
        best = min(options(theory, schema, target, budget, atoms), default=None,
                   key=lambda row: (-row[1], row[0].cost, row[0].rank))
        if best and best[1]:
            result.update(choice=best[0].name, branches=best[2])
    return result


def backward(theory, schema=SCHEMA, target=TARGET, budget=BUDGET):
    """One missing antecedent of a target rule. No combination of rules."""
    candidates = []
    for clause in theory.values():
        if not clause or abs(clause[-1]) != target:
            continue
        needs = [-lit for lit in clause[:-1]]
        missing = [v for v in needs if refutation(theory, (-v,)) is None]
        if len(missing) != 1 or refutation(theory, (missing[0],)) is not None:
            continue
        candidates.extend(p for p in schema if p.upstream and p.atom == abs(missing[0])
                          and p.atom != target and p.cost <= budget)
    return min(candidates, key=lambda p: (p.cost, p.rank), default=None)


def rules(mask):
    """Harness only. For each absent valuation write XY signs => opposite T sign."""
    return {i: (-1 if i & 4 else 1, -2 if i & 2 else 2, -3 if i & 1 else 3)
            for i in range(8) if not mask & (1 << i)}


def digest():
    lot = dict(target=TARGET, schema=[asdict(p) for p in SCHEMA], budget=BUDGET,
               theories=[rules(m) for m in range(256)])
    return hashlib.sha256(json.dumps(lot, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def exact_sign(wins, losses):
    n = wins + losses
    p = sum(math.comb(n, i) for i in range(min(wins, losses) + 1)) / (2 ** n)
    return dict(wins=wins, losses=losses, ties=256 - n, p_two_sided=min(1., 2 * p))


def run():
    runs, states, choices, scores = [], Counter(), Counter(), Counter()
    wins = losses = 0
    simple = Counter()
    for m in range(256):
        theory = rules(m)
        result = select(theory)
        runs.append(dict(mask=m, **result))
        states[result["state"]] += 1
        choices[result["choice"] or "none"] += 1
        score = sum(v["state"] in DECIDED for v in result["branches"].values())
        scores[score] += 1
        prop = backward(theory) if result["state"] == "unknown" else None
        simple[prop.name if prop else "none"] += 1
        obtained = bool(prop and any(conditional(theory, TARGET, prop, b)["state"] in DECIDED
                                     for b in (0, 1)))
        wins += bool(score) and not obtained
        losses += not score and obtained
    summary = dict(n=len(runs), initial=dict(states), choices=dict(choices),
                   decisive_signs=dict(scores), backward=dict(simple),
                   vs_no_query=exact_sign(256 - scores[0], 0), vs_backward=exact_sign(wins, losses))
    return dict(sha256=digest(), summary=summary, runs=runs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--expect-sha")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.dry_run:
        print("256 bases, sha256", digest())
        return
    if args.expect_sha != digest():
        raise SystemExit("STOP: fingerprint mismatch")
    if not args.out or args.out.exists():
        raise SystemExit("STOP: supply a new --out file")
    data = run()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(data, out, sort_keys=True, separators=(",", ":"))
        out.write("\n")
    print(json.dumps(data["summary"], sort_keys=True))


if __name__ == "__main__":
    main()

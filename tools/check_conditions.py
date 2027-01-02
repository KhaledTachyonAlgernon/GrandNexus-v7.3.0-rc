"""Independent check of the conditional answers of logbook 378 ("unknown; yes if ..."). 0 API call.

The truth is computed without the engine's search: every statement is grounded on the constants of the program (plus
fresh ones) and decided by a small DPLL. Only the engine's alias table is shared (canon: same / let / typical_x).
    python -W ignore tools/check_conditions.py --random 5000 --seed 378
"""
from __future__ import annotations

import argparse
import random
import sys
from collections import Counter
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from grandnexus.nexus_logic import Engine, decide, parse                                    # noqa: E402
from grandnexus.nexus_logic.conditions import conditional_answer, restrict                  # noqa: E402
from grandnexus.nexus_logic.core import cnf, subst_lit                                      # noqa: E402


def satisfiable(clauses) -> bool:
    """DPLL on sets of non-zero integers (iterative unit propagation, then a split on the shortest clause)."""
    clauses = [frozenset(c) for c in clauses if not any(-x in c for x in c)]
    while True:
        if any(not c for c in clauses):
            return False
        units = {next(iter(c)) for c in clauses if len(c) == 1}
        if any(-u in units for u in units):
            return False
        if units:
            clauses = [c - {-u for u in units} for c in clauses if not c & units]
            continue
        lits = set().union(*clauses) if clauses else set()
        pure = {x for x in lits if -x not in lits}
        if not pure:
            break
        clauses = [c for c in clauses if not c & pure]
    if not clauses:
        return True
    x = next(iter(min(clauses, key=len)))
    return satisfiable(clauses + [{x}]) or satisfiable(clauses + [{-x}])


class Truth:
    def __init__(self, prog) -> None:
        self.canon = Engine(prog, use_knowledge=True).canon
        self.ids = {}
        self.fresh = ["fresh_0_zz", "fresh_1_zz", "fresh_2_zz", "fresh_3_zz"]
        stated = [f[0] for f in prog.facts] + [l for d in prog.disjunctions for l in d[0]]
        stated += [l for r in prog.rules for l in r.body + (r.head,)] + [l for r in prog.drules for l in r.body + r.heads]
        self.q = q = prog.questions[0]
        if q[0] == "universal":
            u = prog.universal_questions[q[1]]
            self.kind, self.u = "universal", u
            stated += list(u.body) + [u.head]
        elif q[0] == "formula":
            self.kind = "formula"
            stated += [l for c in cnf(q[1]) for l in c]
        else:
            self.kind = "literal"
            stated += list(q)
        self.consts = sorted({a for l in stated for a in self.canon(l).atom.args
                              if not (isinstance(a, str) and a[:1].isupper())}, key=str)
        n = len(self.u.body + (self.u.head,)) and len(set().union(*(b.vars() for b in self.u.body))) if self.kind == "universal" else 0
        self.domain = self.consts + self.fresh[:max(n, 0 if self.consts else 1)]

    def lit(self, l) -> int:
        l = self.canon(l)
        assert not l.vars()
        i = self.ids.setdefault(l.atom, len(self.ids) + 1)
        return -i if l.neg else i

    def ground(self, lits):
        vs = sorted(set().union(set(), *(l.vars() for l in lits)))
        assert len(self.domain) ** len(vs) <= 200_000, "too large"
        for values in product(self.domain, repeat=len(vs)):
            s = dict(zip(vs, values))
            yield s, [self.lit(subst_lit(self.canon(l), s)) for l in lits]

    def theory(self, prog):
        out = [[self.lit(f[0])] for f in prog.facts] + [[self.lit(l) for l in d[0]] for d in prog.disjunctions]
        for r in prog.rules + prog.drules:
            heads = (r.head,) if hasattr(r, "head") else r.heads
            out += [c for _, c in self.ground([b.flip() for b in r.body] + list(heads))]
        return out

    def verdict(self, prog) -> str:
        kb = self.theory(prog)
        if not satisfiable(kb):
            return "contradictory"
        if self.kind == "universal":
            vs = sorted(set().union(*(b.vars() for b in self.u.body)))
            s = dict(zip(vs, self.fresh))
            if not satisfiable(kb + [[self.lit(subst_lit(b, s))] for b in self.u.body] + [[-self.lit(subst_lit(self.u.head, s))]]):
                return "yes"
            clauses = [c for _, c in self.ground([b.flip() for b in self.u.body] + [self.u.head])]
            return "no" if any(not satisfiable(kb + [c]) for c in clauses) else "unknown"
        if self.kind == "formula":
            pos, neg = ([[self.lit(l) for l in c] for c in cnf(self.q[1], negate=n)] for n in (False, True))
        else:
            ls = list(self.q)
            if any(l.vars() for l in ls):                  # "how many": some instance is entailed
                return "yes" if any(not satisfiable(kb + [[-x for x in c]]) for _, c in self.ground(ls)) else "unknown"
            pos, neg = [[self.lit(l)] for l in ls], [[-self.lit(l) for l in ls]]
        return "yes" if not satisfiable(kb + neg) else "no" if not satisfiable(kb + pos) else "unknown"


def violations(prog, result):
    """Problems found in the shown groups: [] when each one is enough, consistent and without a superfluous line."""
    truth, bad = Truth(prog), []
    for s in result["sets"]:
        group = frozenset(s["sids"])
        got = truth.verdict(restrict(prog, group))
        if got != s["answer"]:
            bad.append(f"shown {s['answer']}, truth {got}")
        for sid in group:
            if truth.verdict(restrict(prog, group - {sid})) == got:
                bad.append("superfluous line")
    return bad


def random_program(rng) -> str:
    preds, consts = ["p", "q", "r", "s", "t"], ["a", "b"]
    unary = rng.random() < .6

    def lit(var=None):
        args = f"({var or rng.choice(consts)})" if unary else ""
        return ("not " if rng.random() < .4 else "") + rng.choice(preds) + args

    def statement():
        k = rng.random()
        if k < .35:
            return lit()
        if k < .45:
            return f"{lit()} | {lit()}"
        v = "X" if unary and rng.random() < .8 else None
        body = " & ".join(lit(v) for _ in range(rng.choice((1, 1, 2))))
        return f"{body} => {lit(v)}" + (f" | {lit(v)}" if rng.random() < .2 else "")
    lines = [statement() + "." for _ in range(rng.randint(2, 6))] + ["* " + statement() + "." for _ in range(rng.randint(1, 5))]
    rng.shuffle(lines)
    k = rng.random()
    lines.append("? " + (lit() if k < .6 else f"{lit()} {rng.choice('&|')} {lit()}" if k < .85 or not unary else f"{lit('X')} => {lit('X')}") + ".")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--random", type=int, default=5000)
    ap.add_argument("--seed", type=int, default=378)
    a = ap.parse_args()
    rng, count, kept = random.Random(a.seed), Counter(), []
    for _ in range(a.random):
        text = random_program(rng)
        prog = parse(text)
        if prog.rejections:
            count["rejected by the parser"] += 1
            continue
        strict, full = decide(prog, use_knowledge=False), decide(prog)
        r = conditional_answer(prog, strict, full)
        count["programs"] += 1
        count["firm unknown"] += strict.answer == "unknown"
        if r is None:
            continue
        assert strict.answer == "unknown"
        count["shown"] += 1
        count["several groups"] += len(r["sets"]) > 1
        count["yes and no"] += len({s["answer"] for s in r["sets"]}) > 1
        for b in violations(prog, r):
            count["VIOLATION " + b] += 1
            kept.append((b, text, r["text"]))
    print(dict(count))
    for b, text, shown in sorted(kept, key=lambda k: len(k[1]))[:4]:
        print("---", b, "\n" + text, "\n=>", shown)
    return 1 if kept else 0


if __name__ == "__main__":
    sys.exit(main())

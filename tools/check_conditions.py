"""Independent check of the conditional answers of logbook 378 ("unknown; yes if ..."). 0 API call.

The truth is computed without the engine: names are merged here (same, let, typical_x), every statement is grounded on
the individuals of the whole program (plus fresh ones) and decided by a small DPLL.
Two kinds of random programs: "plain", and "hard" (same, typical_x, let, open questions, two arguments, low fact limits).
A line that logic does not need but the engine does is counted as a note, not as a violation: "needed" is the engine's.
Exit code 1 on a violation only.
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
from grandnexus.nexus_logic import Atom, Lit, decide, parse                                    # noqa: E402
from grandnexus.nexus_logic.conditions import conditional_answer, finished_unknown, keep_names, restrict                  # noqa: E402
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
        self.rep = self.merge(prog, {a for l in stated for a in l.atom.args if isinstance(a, str) and not a[:1].isupper()})
        self.consts = sorted({a for l in stated for a in self.canon(l).atom.args
                              if not (isinstance(a, str) and a[:1].isupper())}, key=str)
        n = len(self.u.body + (self.u.head,)) and len(set().union(*(b.vars() for b in self.u.body))) if self.kind == "universal" else 0
        self.domain = self.consts + self.fresh[:max(n, 0 if self.consts else 1)]

    @staticmethod
    def merge(prog, names):
        """{name: representative or let value}: same(a, b), and typical_x with x as soon as typical_x is named anywhere."""
        names = names | {t for p in prog.sames for t in p} | set(prog.lets)
        pairs = list(prog.sames) + [(t, t[8:]) for t in names if t.startswith("typical_") and len(t) > 8]
        group = {t: {t} for p in pairs for t in p} | {t: {t} for t in names}
        for a, b in pairs:
            whole = group[a] | group[b]
            for t in whole:
                group[t] = whole
        return {t: next((prog.lets[x] for x in sorted(g) if x in prog.lets), min(g)) for t, g in group.items()}

    def canon(self, l):
        return Lit(Atom(l.atom.pred, tuple(self.rep.get(a, a) if isinstance(a, str) else a for a in l.atom.args)), l.neg)

    def entails(self, prog, values) -> bool:
        """Every shown value of an open question holds."""
        kb = self.theory(prog)
        return all(not satisfiable(kb + [[-self.lit(subst_lit(l, b)) for l in self.q]]) for b in values)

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
            return "no" if not satisfiable(kb + clauses) else "unknown"      # the counterexample may differ by case
        if self.kind == "formula":
            pos, neg = ([[self.lit(l) for l in c] for c in cnf(self.q[1], negate=n)] for n in (False, True))
        else:
            ls = list(self.q)
            if any(l.vars() for l in ls):                  # "how many": some instance is entailed
                return "yes" if any(not satisfiable(kb + [[-x for x in c]]) for _, c in self.ground(ls)) else "unknown"
            pos, neg = [[self.lit(l)] for l in ls], [[-self.lit(l) for l in ls]]
        return "yes" if not satisfiable(kb + neg) else "no" if not satisfiable(kb + pos) else "unknown"


def violations(prog, result):
    """[] when every shown group is consistent, enough, needs the text and has no superfluous line. What only logic could
    see (the engine, without any limit, abstains) starts with "note:"."""
    truth, bad = Truth(prog), []
    everything = frozenset() | {sid for _, sid, k in prog.facts + prog.disjunctions if k} | {r.sid for r in prog.rules + prog.drules if r.knowledge}
    if result.get("conflict") and truth.verdict(prog) != "contradictory":
        bad.append("conflict announced, none in truth")
    if not result.get("conflict") and truth.verdict(restrict(prog, everything)) == "contradictory":
        bad.append("note: conflict not announced")

    def settled(p, s):
        values = s["short"].split(", ")
        if truth.kind == "literal" and any(l.vars() for l in truth.q):
            var = {v for l in truth.q for v in l.vars()}
            if len(var) == 1 and s["short"] != "yes":
                v, = var
                number = lambda x: int(x) if x.lstrip("-").isdigit() else x
                return truth.verdict(p) == "yes" and truth.entails(p, [{v: number(x)} for x in values])
        return truth.verdict(p) == s["answer"]

    for s in result["sets"]:
        group = frozenset(s["sids"])
        if not settled(restrict(prog, group), s):
            bad.append(f"shown {s['answer']}, truth {truth.verdict(restrict(prog, group))}")
            continue
        for less, what in [(restrict(prog, group - {sid}), "superfluous line") for sid in group] + [
                (restrict(prog, group, text=False), "settled without the text")]:
            if settled(less, s):
                engine = decide(keep_names(less, prog), use_knowledge=True)
                bad.append(("note: " if finished_unknown(engine) else "") + what)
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


def hard_program(rng) -> str:
    names = ["a", "b", "c", "typical_a", "typical_b"] + (["n", "3"] if rng.random() < .3 else [])
    preds = [("p", 1), ("q", 1), ("r", 1), ("g", 0)] + ([("prop", 2)] if rng.random() < .3 else [("e", 2)] if rng.random() < .3 else [])

    def lit(var=None, neg=.35):
        pred, n = rng.choice(preds)
        args = ", ".join((var if var and rng.random() < .8 else rng.choice(names)) for _ in range(n))
        return ("not " if rng.random() < neg else "") + pred + (f"({args})" if n else "")

    def statement():
        k = rng.random()
        if k < .4:
            return lit()
        if k < .5:
            return f"{lit(neg=.1)} | {lit(neg=.1)}"
        v = "X" if rng.random() < .7 else None
        return " & ".join(lit(v) for _ in range(rng.choice((1, 1, 2)))) + f" => {lit(v)}" + (f" | {lit(v)}" if rng.random() < .15 else "")
    lines = [statement() + "." for _ in range(rng.randint(2, 5))] + ["* " + statement() + "." for _ in range(rng.randint(1, 4))]
    lines += [f"same({rng.choice(names[:5])}, {rng.choice(names[:5])})." for _ in range(rng.choice((0, 0, 1, 1, 2)))]
    rng.shuffle(lines)
    if "n" in names:
        lines.insert(0, "let n = 3.")
    k = rng.random()
    lines.append("? " + (f"{rng.choice('pqr')}(X)" if k < .35 else lit() if k < .85 else f"{lit()} {rng.choice('&|')} {lit()}") + ".")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--random", type=int, default=5000)
    ap.add_argument("--seed", type=int, default=378)
    a = ap.parse_args()
    failed = 0
    for kind, make in (("plain", random_program), ("hard", hard_program)):
        rng, count, kept = random.Random(a.seed), Counter(), []
        for _ in range(a.random):
            text = make(rng)
            prog = parse(text)
            if prog.rejections:
                count["rejected by the parser"] += 1
                continue
            kw = {"max_facts": rng.randint(2, 14)} if kind == "hard" and rng.random() < .4 else {}
            strict, full = decide(prog, use_knowledge=False, **kw), decide(prog, **kw)
            r = conditional_answer(prog, strict, full, **kw)
            count["programs"] += 1
            count["firm unknown"] += strict.answer == "unknown"
            if r is None:
                continue
            assert strict.answer == "unknown"
            count["shown"] += 1
            count["shown under a low limit"] += bool(kw)
            count["shown, open question"] += " if " in r["text"] and not prog.questions[0][0] == "formula" and any(
                l.vars() for l in prog.questions[0] if isinstance(l, Lit))
            for b in violations(prog, r):
                count[b if b.startswith("note") else "VIOLATION " + b] += 1
                if not b.startswith("note"):
                    kept.append((b, text, r["text"], kw))
        print(kind, dict(count))
        seen = set()
        for b, text, shown, kw in sorted(kept, key=lambda k: len(k[1])):
            if b not in seen:                        # the shortest example of each kind
                seen.add(b)
                print("---", b, kw, "\n" + text, "\n=>", shown)
        failed += len(kept)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python
"""
Logbook 352: the premise selection (LivingMemory.premise_selection) must answer exactly as the engine on every active
premise, on small random programs and on linked rules, and retract() must work with the translator reader. Offline,
0 API call, fabricated symbols only.

  python -W ignore tests_lab/test_linked_rules_352.py                         # short regression check
  python -W ignore tests_lab/test_linked_rules_352.py random SEED N [MODE]     # K1: N random programs, 3 questions each
  python -W ignore tests_lab/test_linked_rules_352.py linked SEED              # K2: one dossier, 13 states x 480 questions
  --root PATH : the code to test (default: this checkout), to run the same check on an older version
"""
import json
import pathlib
import random
import sys
import tempfile
import time
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
if "--root" in sys.argv:
    k = sys.argv.index("--root")
    ROOT = pathlib.Path(sys.argv[k + 1])
    del sys.argv[k:k + 2]
sys.path.insert(0, str(ROOT))

from grandnexus.cognition.living import LivingMemory          # noqa: E402
from grandnexus.nexus_logic import decide, parse              # noqa: E402


class NoCall:
    require_anchor = False


def lit(name, neg, term):
    return f"{'not ' if neg else ''}{name}({term})"


def rule(body, head):
    return " & ".join(lit(n, s, "X") for n, s in body) + " => " + lit(*head, "X") + "."


def memory(selection=True, mode="per_write"):
    lm = LivingMemory(translator=NoCall(), reader="translator")
    lm.premise_selection, lm.premise_rebuild = selection, mode
    lm.new_session()
    return lm


def tell(lm, line):
    lm._write(lambda: lm._store_program(line, line, parse(line, require_anchor=False)))


def full(lines, goal):
    return decide(parse("\n".join(lines + [f"? {goal}."]), require_anchor=False), use_knowledge=False).answer


def ask(lm, who, name):
    return lm.mem.decide(f"Is {who} {name}?")[0]


# ---- K1: small random programs (contradictory ones included), index kept while they are told or built afterwards
def random_programs(seed, n, mode="per_write"):
    r, out, names = random.Random(seed), Counter(), "pqstuv"
    for _ in range(n):
        lines = []
        for _ in range(r.randint(3, 7)):
            v = [(x, r.random() < .5) for x in r.sample(names, r.choice((2, 2, 3)))]
            lines.append(rule(v[:-1], v[-1]))
        lines += [lit(r.choice(names), r.random() < .5, "ada") + "." for _ in range(r.randint(0, 2))]
        r.shuffle(lines)
        lm = memory(mode=mode)
        if mode == "per_write":
            lm.mem.premise_index()
        for line in lines:
            tell(lm, line)
        for q in names[:3]:
            f, a = full(lines, f"{q}(ada)"), ask(lm, "ada", q)
            out["questions"] += 1
            out[f"engine_{f}"] += 1
            if a != f:
                out["different"] += 1
                out["masked_contradiction"] += f == "contradictory"
                out["other_assertion"] += a != "unknown" and f != "contradictory"
    return out


# ---- K2: linked rules under revision (generator of the exploratory measurement of 2026-12-30, same seeds and draws)
C = [f"c{i:02d}" for i in range(40)]
P = "ada ben cleo dan eva finn gus hana ivo jude kai lena".split()


def neg(l):
    return l[1:] if l[0] == "-" else "-" + l


def sat(cl):
    cl = [frozenset(c) for c in cl]
    while True:
        if not cl:
            return True
        if frozenset() in cl:
            return False
        u = next((c for c in cl if len(c) == 1), None)
        if u is None:
            break
        l = next(iter(u))
        cl = [c - {neg(l)} for c in cl if l not in c]
    l = sorted(min(cl, key=len))[0]
    return sat(cl + [{l}]) or sat(cl + [{neg(l)}])


def truth(rows, who, c):
    cl = [[neg(x) for x in st["if"]] + [st["then"]] for st in rows.values() if st["who"] in (None, who)]
    if not sat(cl):
        return "contradictory"
    if not sat(cl + [["-" + c]]):
        return "yes"
    return "no" if not sat(cl + [[c]]) else "unknown"


def text(st):
    f = lambda l: (l.lstrip("-"), l[0] == "-")
    return rule([f(x) for x in st["if"]], f(st["then"])) if st["who"] is None else lit(*f(st["then"]), st["who"]) + "."


def draw_rule(r):
    k = r.choice((1, 1, 2))
    a = sorted(r.sample(range(40), k + 1))
    return {"who": None, "if": [("-" if r.random() < .12 else "") + C[x] for x in a[:-1]],
            "then": ("-" if r.random() < .25 else "") + C[a[-1]]}


def draw_fact(r):
    return {"who": r.choice(P), "if": [], "then": ("-" if r.random() < .25 else "") + C[r.randrange(40)]}


def dossier(seed, steps=12):
    """[[("add", id, statement) or ("off", id), ...] per state]; every state is consistent."""
    r, rows, log, n = random.Random(seed), {}, [[]], 0          # rows: id -> [source, statement, active]

    def act():
        return {i: x[1] for i, x in rows.items() if x[2]}

    def add(f):
        nonlocal n
        while True:
            st = f(r)
            rows[n] = [r.randrange(10), st, True]
            if all(truth(act(), p, "zz") != "contradictory" for p in P):
                log[-1].append(("add", n, st))
                n += 1
                return
            del rows[n]
    for f, k in ((draw_rule, 100), (draw_fact, 45)):
        for _ in range(k):
            add(f)
    for step in range(steps):
        op = ("rule", "fact", "correct", "source")[step % 4]
        log.append([])
        if op == "source":
            s = r.choice(sorted({x[0] for x in rows.values() if x[2]}))
            off = [i for i, x in rows.items() if x[2] and x[0] == s]
        elif op == "correct":
            off = [r.choice([i for i, x in rows.items() if x[2] and x[1]["who"] is None])]
        else:
            off = []
        for i in off:
            rows[i][2] = False
            log[-1].append(("off", i))
        if op != "source":
            add(draw_fact if op == "fact" else draw_rule)
    return log


def linked(seed, steps=12, people=P, mode="per_write"):
    out, t = Counter(), Counter()
    lm, rows, pos = memory(mode=mode), {}, {}
    for ops in dossier(seed, steps):
        s = time.perf_counter()
        for op in ops:
            if op[0] == "add":
                rows[op[1]], pos[op[1]] = op[2], len(lm.journal)
                tell(lm, text(op[2]))
            else:                                               # one occurrence: the text may have been told twice
                del rows[op[1]]
                j = pos[op[1]]
                lm._replay(lm.journal + [["retract", lm.journal[j][1], [j]]])
        lm.mem.premise_index()
        t["write"] += time.perf_counter() - s
        for p in people:
            lines = [text(st) for st in rows.values() if st["who"] in (None, p)]
            for c in C:
                g = truth(rows, p, c)
                s = time.perf_counter()
                f = full(lines, f"{c}({p})")
                m = time.perf_counter()
                a = ask(lm, p, c)
                t["engine_ask"] += m - s
                t["selection_ask"] += time.perf_counter() - m
                out["questions"] += 1
                out["decidable"] += g != "unknown"
                out["engine_missed"] += f != g and f == "unknown"
                out["selection_missed"] += a != g and a == "unknown"
                out["wrong_assertion"] += a not in (g, "unknown")
                out["different_from_engine"] += a != f
                out["forwarded"] += lm.mem.last_selection["forwarded"]
    return {**out, "seconds": {k: round(v, 1) for k, v in t.items()}}


# ---- regression check
def main():
    ok = []

    def check(name, good, info=""):
        ok.append(bool(good))
        print(f"{'PASS' if good else 'FAIL'}  {name}  {info}")

    # three rules: "t or not t" both lead to q; q was lost because its rule was reached twice
    lines = ["q(X) => p(X).", "not q(X) => not t(X).", "p(X) => t(X).", "p(ada)."]
    for mode in ("per_write", "grouped"):
        lm = memory(mode=mode)
        for l in lines:
            tell(lm, l)
        check(f"three rules, {mode}", ask(lm, "ada", "q") == full(lines, "q(ada)") == "yes")
    # the write check must see this contradiction whatever the order of telling
    bad = ["u(X) => not p(X).", "u(ada).", "s(X) & v(X) => t(X).", "q(X) => s(X).", "v(X) => p(X).",
           "not t(X) & not u(X) => not q(X).", "not p(X) & t(X) => s(X).", "not p(X) => not s(X).", "q(ada)."]
    lm = memory()
    lm.mem.premise_index()
    for l in bad:
        tell(lm, l)
    check("contradiction seen at write time", ask(lm, "ada", "q") == full(bad, "q(ada)") == "contradictory")
    for mode in ("per_write", "grouped"):
        r = random_programs(7, 1500, mode)
        check(f"random programs, {mode}", r["different"] == 0, dict(r))
    r = linked(3, steps=4, people=P[:3])
    check("linked rules under revision", r["different_from_engine"] == r["wrong_assertion"] == 0, r)

    # retract() with the translator reader
    said = [("Every pilot is calm.", "pilot(X) => calm(X)."), ("Ada is a pilot and a singer.", "pilot(ada).\nsinger(ada)."),
            ("Bob is a pilot.", "pilot(bob).")]
    qs = [(w, c) for w in ("ada", "bob") for c in ("pilot", "singer", "calm")]
    for sel in (False, True):
        lm, ref = memory(sel), memory(sel)
        for t, p in said:
            lm._write(lambda: lm._store_program(t, p, parse(p, require_anchor=False)))
            if not t.startswith("Ada"):
                ref._write(lambda: ref._store_program(t, p, parse(p, require_anchor=False)))
        before = [ask(lm, *q) for q in qs]
        none = lm.retract("Ada is a surgeon.")
        check(f"retract an untold text, selection {sel}", none == 0 and [ask(lm, *q) for q in qs] == before)
        n = lm.retract("ada is a pilot and a singer")
        want = [ask(ref, *q) for q in qs]
        check(f"retract a told text, selection {sel}", n == 1 and want != before and [ask(lm, *q) for q in qs] == want)
        check(f"retract it again, selection {sel}", lm.retract("Ada is a pilot and a singer.") == 0)
        with tempfile.TemporaryDirectory() as d:
            f = lm.save(pathlib.Path(d) / "m.json")
            back = memory(sel)
            back.load(f)
            check(f"after save and load, selection {sel}", [ask(back, *q) for q in qs] == want)
    lm = memory()                                               # corrected in part first (logbook 154), then whole
    t, p = said[1]
    lm._write(lambda: lm._store_program(t, p, parse(p, require_anchor=False)))
    lm._replay(lm.journal + [["retract", "Ada was never a singer.", [1], ["singer(ada)"]]])
    part = (ask(lm, "ada", "pilot"), ask(lm, "ada", "singer"))
    n = lm.retract(t)
    check("retract a text already corrected in part", part == ("yes", "unknown") and n == 1
          and ask(lm, "ada", "pilot") == "unknown" and lm.retract(t) == 0 and lm._told_lines() == [])
    print(f"{'PASS' if all(ok) else 'FAIL'}: {sum(ok)}/{len(ok)}")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "random":
        mode = sys.argv[4] if len(sys.argv) > 4 else "per_write"
        print(json.dumps({"seed": int(sys.argv[2]), "mode": mode, **random_programs(int(sys.argv[2]), int(sys.argv[3]), mode)}))
    elif len(sys.argv) > 1 and sys.argv[1] == "linked":
        print(json.dumps({"seed": int(sys.argv[2]), **linked(int(sys.argv[2]))}))
    else:
        sys.exit(main())

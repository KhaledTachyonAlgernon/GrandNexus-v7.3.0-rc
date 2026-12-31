#!/usr/bin/env python
"""
Logbook 362: every question about where a person lives reads one body of evidence, with no limit on the length of a rule
chain, and "one city at a time" holds for every city established, told or known through a rule. Codex P's second review of
PR 116. Offline, 0 API call, fabricated names.

  python -W ignore tests_lab/test_residence_evidence_362.py                                # named cases, short random check
  python -W ignore tests_lab/test_residence_evidence_362.py random SEED N [--root PATH]    # W2, both readers, off and on

The expected answers are the engine's, twice: on the statements connected to the person's residence (connected here by
predicate names, not by the memory's code), and on every statement when the whole memory is consistent.
"""
import json
import pathlib
import random
import sys
from collections import Counter

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_active_premises_355 as T                          # noqa: E402  (it reads --root)
from test_no_stale_357 import reloaded, told_memory           # noqa: E402
from test_residence_premises_360 import left_cities           # noqa: E402
from grandnexus.memory.living import verdict                  # noqa: E402
from grandnexus.nexus_logic import decide, parse              # noqa: E402
from grandnexus.nexus_logic.core import Engine                # noqa: E402

WHO, CITIES = ("Vera", "Tom", "Ana"), ("Lima", "York", "Oslo")
KINDS = ("singer", "surgeon", "doctor", "medic", "helper", "worker", "adult")     # chains of up to six links


def story(r, reader):
    """[(sentence, {predicates it links}, person or None)]: chains, rules about several cities, denials, moves."""
    out = []

    def fact(who, name, no):
        out.append((f"{who} is {'not ' if no else ''}a {name}." if reader == "grammar"
                    else f"{'not ' if no else ''}{name}({who.lower()}).", {name}, who))

    def rule(a, b, no):
        out.append((f"{'No' if no else 'Every'} {a} is a {b}." if reader == "grammar"
                    else f"{a}(X) => {'not ' if no else ''}{b}(X).", {a, b}, None))

    def home(a, c, no):
        out.append((f"{'No' if no else 'Every'} {a} lives in {c}." if reader == "grammar"
                    else f"{a}(X) => {'not ' if no else ''}lives_in(X, {c.lower()}).", {a, "home"}, None))

    def lives(who, c, no):
        out.append((f"{who} {'does not live' if no else 'lives'} in {c}." if reader == "grammar"
                    else f"{'not ' if no else ''}lives_in({who.lower()}, {c.lower()}).", {"home"}, who))
    names = list(KINDS)
    r.shuffle(names)
    for a, b in zip(names, names[1:r.randint(1, 7)]):
        rule(a, b, r.random() < .08)
    for _ in range(r.randint(1, 3)):
        home(r.choice(names), r.choice(CITIES), r.random() < .4)
    for _ in range(r.randint(1, 4)):
        fact(r.choice(WHO), r.choice(names[:3] if r.random() < .7 else names), r.random() < .2)
    for _ in range(r.randint(0, 4)):
        lives(r.choice(WHO), r.choice(CITIES), r.random() < .35)
    if reader != "grammar" and r.random() < .3:
        c, a = r.choice(CITIES).lower(), r.choice(names)
        out.append((f"lives_in(X, {c}) => {'not ' if r.random() < .5 else ''}{a}(X).", {a, "home"}, None))
    if reader != "grammar" and r.random() < .2:
        out.append(("friend(X, Y) & lives_in(Y, C) => lives_in(X, C).", {"friend", "home"}, "join"))
        a, b = r.sample(WHO, 2)
        out.append((f"friend({a.lower()}, {b.lower()}).", {"friend"}, a))
    r.shuffle(out)
    return out


def connected_to_home(parts, who):
    names, size = {"home"}, 0
    while size != len(names):
        size = len(names)
        for _t, preds, person in parts:
            if person in (None, "join") and preds & names:
                names |= preds
    others = any(p == "join" for _t, _n, p in parts)
    return [t for t, preds, p in parts if preds & names and (others or p in (None, "join", who))]


def expected(lm, texts, who, left):
    """city -> the engine's answer on these texts, the cities the person left and "one city at a time"."""
    no = "{} does not live in {}." if lm.reader == "grammar" else "not lives_in({}, {})."
    case = (lambda x: x.capitalize()) if lm.reader == "grammar" else str.lower
    texts = texts + [no.format(case(who), case(c)) for p, c in sorted(left) if p == who.lower()]

    def ask(city, more=()):
        lines = texts + [no.format(case(who), case(c)) for c in more]
        if lm.reader == "grammar":
            return verdict([it for t in lines for it in lm._items_of(t)], f"live({who.lower()},in_{city.lower()})")
        return decide(parse("\n".join(lines + [f"? lives_in({who.lower()}, {city.lower()})."]), require_anchor=False),
                      use_knowledge=False).answer
    base = {c: ask(c) for c in CITIES}
    homes = [c for c in CITIES if base[c] == "yes"]
    if len(homes) > 1:
        return dict.fromkeys(CITIES, "contradictory")
    if homes and lm.reader != "grammar":                       # logbook 123
        base = {c: "no" if a == "unknown" else a for c, a in base.items()}
    return base


def stories(seed, n):
    total, bad = Counter(), []
    for reader in ("grammar", "nx"):
        r = random.Random(seed)
        for i in range(n):
            parts, on = story(r, reader), i % 2 == 1
            told = [t for t, _n, _p in parts]
            lm = told_memory(reader, told, on)
            if i % 5 == 0:
                lm = reloaded(lm, on)
            now, left = T.holds(told), left_cities(told)
            active, k = [], 0                                  # the parts that still hold, in telling order
            for p in parts:
                if k < len(now) and p[0] == now[k]:
                    active.append(p)
                    k += 1
            assert k == len(now)
            homes = {}
            for who in WHO:
                want, full = expected(lm, connected_to_home(active, who), who, left), expected(lm, now, who, left)
                got = {c: lm.ask(f"Does {who} live in {c}?") for c in CITIES}
                homes[who] = [c.lower() for c in CITIES if got[c] == "yes"]
                for c in CITIES:
                    total[f"{reader} compared"] += 1
                    total[f"{reader} engine {want[c]}"] += 1
                    if got[c] != want[c]:
                        total[f"{reader} different"] += 1
                        total[f"{reader} wrong yes or no"] += got[c] in ("yes", "no")
                        bad.append((told, who, c, got[c], want[c]))
                    if full[c] != "contradictory" and got[c] != full[c]:
                        total[f"{reader} full engine different"] += 1
                        bad.append((told, who, c, got[c], "full " + full[c]))
                    total[f"{reader} conflict elsewhere in the memory"] += full[c] == "contradictory" != got[c]
                where = lm.ask(f"Where does {who} live?")
                total[f"{reader} where compared"] += 1
                if where != homes[who]:
                    total[f"{reader} where different"] += 1
                    bad.append((told, who, "where", where, homes[who]))
            if reader == "grammar":
                for c in CITIES:
                    who_in = sorted(w.lower() for w in WHO if c.lower() in homes[w] and any(p == w for _t, _n, p in active))
                    total["grammar who compared"] += 1
                    if lm.ask(f"Who lives in {c}?") != who_in:
                        total["grammar who different"] += 1
                        bad.append((told, c, "who", lm.ask(f"Who lives in {c}?"), who_in))
    total["different"] = sum(v for k, v in total.items() if k.endswith(" different"))
    return total, sorted(bad, key=lambda b: len(b[0]))[:4]


A = {"Vera is a singer.": "singer(vera).", "Every singer lives in Lima.": "singer(X) => lives_in(X, lima).",
     "Vera is a surgeon.": "surgeon(vera).", "Every surgeon is a doctor.": "surgeon(X) => doctor(X).",
     "Every doctor is a medic.": "doctor(X) => medic(X).", "No medic lives in Lima.": "medic(X) => not lives_in(X, lima).",
     "Vera lives in York.": "lives_in(vera, york).", "Every surgeon lives in York.": "surgeon(X) => lives_in(X, york)."}


def main():
    ok = []

    def check(name, good, info=""):
        ok.append(bool(good))
        print(f"{'PASS' if good else 'FAIL'}  {name}  {info if not good else ''}")

    s = list(A)
    conflict = ["contradictory", "contradictory", []]
    for reader in ("grammar", "nx"):
        other = "unknown" if reader == "grammar" else "no"
        for name, told, want in (("a contradiction four links away", s[:6], conflict),
                                 ("a rule alone", s[:2], ["yes", other, ["lima"]]),
                                 ("York told, Lima by rule", s[:2] + [s[6]], conflict),
                                 ("two rules, two cities", s[:3] + [s[7]], conflict)):
            for on in (False, True):
                for order in (told, told[::-1]):
                    lines = order if reader == "grammar" else [A[t] for t in order]
                    lm = told_memory(reader, lines, on)
                    a = [[m.ask(q) for q in ("Does Vera live in Lima?", "Does Vera live in York?", "Where does Vera live?")]
                         for m in (lm, reloaded(lm, on))]
                    d = lm.ask("Does Vera live in Lima?", detail=True)
                    cited = {u["sentence"] for u in d["support"]}
                    check(f"{name}, {reader}, option {on}, {'reversed' if order != told else 'in order'}",
                          a == [want, want] and cited == set(lines) and d["support_complete"], (a, d))
    lm = told_memory("grammar", s[:2], False)
    check("who lives there, through a rule", lm.ask("Who lives in Lima?") == ["vera"], lm.ask("Who lives in Lima?"))
    lm.retract(s[1])
    check("the rule withdrawn", lm.ask("Does Vera live in Lima?") == "unknown" and lm.ask("Who lives in Lima?") == [])
    for reader in ("grammar", "nx"):                           # a limit reached: "unknown", never yes or no
        lm = told_memory(reader, s[:2] if reader == "grammar" else [A[t] for t in s[:2]], False)
        kept = Engine.__init__.__defaults__
        Engine.__init__.__defaults__ = tuple(1 if d == 50_000 else d for d in kept)
        try:
            a = [lm.ask(q) for q in ("Does Vera live in Lima?", "Does Vera live in York?", "Where does Vera live?")]
        finally:
            Engine.__init__.__defaults__ = kept
        check(f"the engine's fact limit, {reader}", 50_000 in kept and a == ["unknown", "unknown", []], a)
    total, bad = stories(7, 120)
    check("W2, random stories", not total["different"], dict(total))
    for b in bad:
        print("   ", *b, sep="\n      ")
    print(f"{'PASS' if all(ok) else 'FAIL'}: {sum(ok)}/{len(ok)}")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["random"]:
        res, ex = stories(int(sys.argv[2]), int(sys.argv[3]))
        print(json.dumps({"seed": int(sys.argv[2]), **res}))
        for e in ex:
            print(*e, sep="\n   ", file=sys.stderr)
    else:
        sys.exit(main())

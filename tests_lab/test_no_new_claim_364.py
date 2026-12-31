#!/usr/bin/env python
"""
Logbook 364: what PR 116 keeps must assert nothing false that the reference version does not already assert. Offline, 0 API
call, fabricated names.

  python -W ignore tests_lab/test_no_new_claim_364.py                               # Codex P's cases, on this version
  python -W ignore tests_lab/test_no_new_claim_364.py compare REF SEED N            # REF = a checkout of the reference
  python -W ignore tests_lab/test_no_new_claim_364.py dump SEED N [--root PATH]     # the answers of one version

False = "yes" or "no" while the engine, on every statement that still holds, says otherwise (a conflict included), with and
without the negation of the cities left by a move.
"""
import json
import pathlib
import random
import subprocess
import sys
from collections import Counter

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_active_premises_355 as T                          # noqa: E402  (it reads --root)
import test_no_stale_357 as A                                 # noqa: E402
from grandnexus.memory.living import verdict                  # noqa: E402
from grandnexus.nexus_logic import decide, parse              # noqa: E402

WHO, CITIES = ("Vera", "Tom", "Ana"), ("Lima", "York", "Oslo")
KINDS = ("singer", "surgeon", "doctor", "medic", "helper", "worker", "adult")     # chains of up to six links

C = {"Lia is a pilot.": "pilot(lia).", "Every pilot lives in Riga.": "pilot(X) => lives_in(X, riga).",
     "Lia lives in Riga.": "lives_in(lia, riga).", "Lia does not live in Riga.": "not lives_in(lia, riga).",
     "Lia is a singer.": "singer(lia).", "Every singer lives in Riga.": "singer(X) => lives_in(X, riga).",
     "No singer lives in Riga.": "singer(X) => not lives_in(X, riga).", "Lia is a surgeon.": "surgeon(lia).",
     "Every surgeon is a doctor.": "surgeon(X) => doctor(X).", "Every doctor is a medic.": "doctor(X) => medic(X).",
     "No medic lives in Riga.": "medic(X) => not lives_in(X, riga).", "Lia lives in Bern.": "lives_in(lia, bern).",
     "Every surgeon lives in Bern.": "surgeon(X) => lives_in(X, bern).",
     "Lia is a typical dancer.": "typical_dancer(lia).", "No dancer lives in Riga.": "dancer(X) => not lives_in(X, riga).",
     "Every dancer lives in Riga.": "dancer(X) => lives_in(X, riga)."}
(PILOT, PILOTS, RIGA, NOT, SINGER, SINGERS, NO_SINGER, SURGEON, DOCTORS, MEDICS, NO_MEDIC, BERN, SURGEONS, TYPICAL, NO_DANCER,
 DANCERS) = C
CASES = {"Lia, rule and denial": [PILOT, PILOTS, RIGA, NOT], "chain of four": [SINGER, SINGERS, SURGEON, DOCTORS, MEDICS, NO_MEDIC],
         "told city against a rule": [SINGER, SINGERS, BERN], "two rules, two cities": [SINGER, SINGERS, SURGEON, SURGEONS],
         "typical, for": [SINGER, SINGERS, TYPICAL, NO_DANCER], "typical, against": [SINGER, NO_SINGER, TYPICAL, DANCERS]}
HOSTS = {"two hosts": ["hosts(riga, lia).", "hosts(bern, lia).", "hosts(C, P) => lives_in(P, C)."],
         "one host, one told": ["hosts(riga, lia).", "hosts(C, P) => lives_in(P, C).", "lives_in(lia, bern)."]}


def left_cities(told):
    """(person, city) of every city left by a move and not told again since; nothing for a denied city."""
    now, left = {}, set()
    for t in told:
        p = T.place(t)
        if not p:
            continue
        who, city, lives = p[0].lower(), p[1].lower(), p[2]
        if lives:
            if now.get(who) not in (None, city):
                left.add((who, now[who]))
            left.discard((who, city))
            now[who] = city
        elif now.get(who) == city:
            del now[who]
    return left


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


def named():
    for name, told in CASES.items():
        for way, t in (("", told), (" reversed", told[::-1])):
            if not (way and NOT in told):                       # telling order is the meaning of a denial
                yield name + way, "grammar", t
                yield name + way, "nx", [C[x] for x in t]
    for name, told in HOSTS.items():
        yield name, "nx", told
        yield name + " reversed", "nx", told[::-1]


def generated(seed, n):
    for reader, make in (("grammar", A.grammar_sentence), ("nx", A.program_line)):
        r = random.Random(seed)
        for _ in range(n):
            yield "short", reader, [make(r) for _ in range(r.randint(3, 9))]
        for _ in range(n):
            yield "chains", reader, [t for t, _n, _p in story(r, reader)]


def questions(kind):
    who, cities, names = {"short": (A.WHO, A.CITIES, A.KINDS + A.QUALITIES), "chains": (WHO, CITIES, KINDS)}.get(
        kind, (("Lia",), A.CITIES, ("pilot", "singer", "surgeon", "doctor", "medic", "dancer")))
    for w in who:
        for c in cities:
            yield f"Does {w} live in {c}?", (w, "home", c)
        for k in names:
            yield f"Is {w} {'' if k in A.QUALITIES else 'a '}{k}?", (w, "is", k)


def answers(kind, reader, told, on):
    lm = A.told_memory(reader, told, on)
    out = {q: lm.ask(q) for q, _g in questions(kind)}
    for w in sorted({g[0] for _q, g in questions(kind)}):        # an open question asserts each city it lists
        for c in lm.ask(f"Where does {w} live?"):
            out[f"Where does {w} live? {c.capitalize()}"] = "yes"
    return out


def truths(kind, reader, told):
    """question -> the two answers of the engine, on every statement that holds."""
    lm, now, left, out = T.memory(reader, "grouped", build=False), T.holds(told), left_cities(told), {}
    no = "{} does not live in {}." if reader == "grammar" else "not lives_in({}, {})."
    case = str.capitalize if reader == "grammar" else str.lower
    all_left = now + [no.format(case(p), case(c)) for p, c in sorted(left)]
    cities = CITIES if kind == "chains" else A.CITIES

    def ask(texts, goal):
        if reader == "grammar":
            return verdict([it for t in texts for it in lm._items_of(t)], goal)
        return decide(parse("\n".join(texts + [f"? {goal}."]), require_anchor=False), use_knowledge=False).answer
    for q, (w, what, x) in questions(kind):
        w = w.lower()
        if what == "is":
            goal = f"is({w},{x})" if reader == "grammar" else f"{x}({w})"
            out[q] = [ask(now, goal), ask(all_left, goal)]
            continue
        two = []
        for texts in (now, all_left):
            g = "live({},in_{})" if reader == "grammar" else "lives_in({}, {})"
            base = {c: ask(texts, g.format(w, c.lower())) for c in cities}
            homes = [c for c in cities if base[c] == "yes"]
            a = "contradictory" if len(homes) > 1 else base[x]
            two.append("no" if a == "unknown" and homes and reader != "grammar" else a)        # logbook 123
        out[q] = two
        out[f"Where does {w.capitalize()} live? {x}"] = two
    return out


def false(a, two):
    return a in ("yes", "no") and a not in two


def dump(seed, n):
    print(json.dumps([[k, rd, told, on, answers(k, rd, told, on)] for src in (named(), generated(seed, n))
                      for k, rd, told in src for on in (False, True)]))


def compare(ref, seed, n, root=None):
    def run(*more):
        return json.loads(subprocess.run([sys.executable, "-W", "ignore", __file__, "dump", str(seed), str(n), *more],
                                         capture_output=True, text=True, check=True).stdout)
    total, bad, known = Counter(), [], {}
    for (k, rd, told, on, a), (*_x, b) in zip(run("--root", ref), run(*(["--root", root] if root else []))):
        key = json.dumps([k, rd, told])
        truth = known.setdefault(key, truths(k, rd, told))
        tag = f"{'on' if on else 'off'} "
        for q in sorted(set(a) | set(b)):
            x, y = a.get(q, "not listed"), b.get(q, "not listed")
            total[tag + "compared"] += 1
            fx, fy = false(x, truth[q]), false(y, truth[q])
            total[tag + "false in the reference"] += fx
            total[tag + "false here"] += fy
            if x != y:
                total[tag + f"changed: {x} -> {y}{' (false)' if fy else ''}"] += 1
                total["new false"] += fy
                if fy:
                    bad.append((k, rd, on, told, q, x, y, truth[q]))
    return total, sorted(bad, key=lambda e: len(e[3]))


# The false answers of the reference on these cases, older than PR 116 and still open: any other one fails the test.
RIGA_YES, BERN_YES = [{f"Does Lia live in {c}?": "yes", f"Where does Lia live? {c}": "yes"} for c in ("Riga", "Bern")]
AGAINST = {**BERN_YES, "Does Lia live in Riga?": "no"}
KNOWN = {("Lia, rule and denial", "grammar"): (RIGA_YES, {"Is Lia a pilot?": "yes"}),      # (both settings, default only)
         ("Lia, rule and denial", "nx"): ({**RIGA_YES, "Does Lia live in Bern?": "no"}, {}),
         ("chain of four", "grammar"): ({}, {f"Is Lia a {k}?": "yes" for k in ("singer", "surgeon", "doctor", "medic")}),
         ("told city against a rule", "grammar"): (BERN_YES, {}), ("told city against a rule", "nx"): (AGAINST, {}),
         ("typical, for", "grammar"): ({}, {"Is Lia a singer?": "yes"}),
         ("typical, against", "grammar"): ({}, {"Is Lia a singer?": "yes"}), ("one host, one told", "nx"): (AGAINST, {})}


def main():
    ok = []
    for k, rd, told in named():
        truth = truths(k, rd, told)
        always, default = KNOWN.get((k.replace(" reversed", ""), rd), ({}, {}))
        for on in (False, True):
            known = always if on else {**always, **default}
            new = {q: a for q, a in answers(k, rd, told, on).items() if false(a, truth[q]) and known.get(q) != a}
            ok.append(not new)
            print(f"{'PASS' if ok[-1] else 'FAIL'}  {rd}, option {'on' if on else 'off'}: {k}, "
                  f"{len(known)} false answers known  {new or ''}")
    print(f"{'PASS' if all(ok) else 'FAIL'}: {sum(ok)}/{len(ok)}")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["dump"]:
        dump(int(sys.argv[2]), int(sys.argv[3]))
    elif sys.argv[1:2] == ["compare"]:
        res, ex = compare(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), *sys.argv[5:6])
        print(json.dumps({"seed": int(sys.argv[3]), **res}))
        for e in ex[:6]:
            print(*e, sep="\n   ", file=sys.stderr)
        sys.exit(1 if res["new false"] else 0)
    else:
        sys.exit(main())

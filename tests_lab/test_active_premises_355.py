#!/usr/bin/env python
"""
Logbook 355: with the premise selection on, both readers must answer as the engine on what still holds, that is every told
statement but the residences a move or a denial (logbook 357) replaced. Offline, 0 API call, fabricated names.

  python -W ignore tests_lab/test_active_premises_355.py                                # short regression check
  python -W ignore tests_lab/test_active_premises_355.py random READER SEED N [--root PATH]   # N3: READER = grammar or nx
"""
import json
import pathlib
import random
import re
import sys
import tempfile
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
if "--root" in sys.argv:
    k = sys.argv.index("--root")
    ROOT = pathlib.Path(sys.argv[k + 1])
    del sys.argv[k:k + 2]
sys.path.insert(0, str(ROOT))

from grandnexus.cognition.living import LivingMemory          # noqa: E402
from grandnexus.memory.living import verdict                  # noqa: E402
from grandnexus.nexus_logic import decide, parse              # noqa: E402

MODES = ("per_write", "grouped")
WHO, KINDS, CITIES = ("Lia", "Tom"), ("sailor", "pilot", "singer"), ("Riga", "Bern")


class NoCall:
    require_anchor = False


def memory(reader, mode, build=True):
    lm = LivingMemory(reader=reader) if reader == "grammar" else LivingMemory(reader="translator", translator=NoCall())
    lm.premise_selection, lm.premise_rebuild = True, mode
    lm.new_session()
    if build:                                                  # the index follows the writes instead of coming after them
        (lm.lab if reader == "grammar" else lm.mem).premise_index()
    return lm


def tell(lm, line):
    if lm.reader == "grammar":
        lm.tell(line)
    else:
        lm._write(lambda: lm._store_program(line, line, parse(line, require_anchor=False)))


def ask(lm, who, kind):
    return lm.ask(f"Is {who} a {kind}?")


def reload(lm, mode):
    with tempfile.TemporaryDirectory() as d:
        f = lm.save(pathlib.Path(d) / "m.json")
        out = memory(lm.reader, mode, build=False)
        out.load(f)
    return out


def place(t):
    """(person, city, told True / denied False) of a residence sentence, else None."""
    m = re.match(r"^(\w+) (lives|does not live) in (\w+)\.$", t)
    if m:
        return m[1], m[3], m[2] == "lives"
    m = re.match(r"^(not )?lives_in\((\w+), (\w+)\)\.$", t)
    return (m[2], m[3], not m[1]) if m and m[2] != "X" else None


def holds(told):
    """The told sentences minus the residences replaced or denied since, and the denials taken back (logbook 357),
    computed here from the sentences, not by the memory."""
    out = []
    for i, t in enumerate(told):
        p, later = place(t), [q for q in map(place, told[i + 1:]) if q]
        if p and p[2] and any(q[0] == p[0] and (q[2] and q[1] != p[1] or not q[2] and q[1] == p[1]) for q in later):
            continue
        if p and not p[2] and any(q[0] == p[0] and q[2] and q[1] == p[1] for q in later):
            continue
        out.append(t)
    return out


def engine(lm, told, who, kind):
    now = holds(told)
    if lm.reader == "grammar":
        items = [it for t in now for it in lm._items_of(t)]
        return verdict(items, f"is({who.lower()},{kind})")
    return decide(parse("\n".join(now + [f"? {kind}({who.lower()})."]), require_anchor=False), use_knowledge=False).answer


def sentence(r, reader):
    who, a, b, city, no = r.choice(WHO), r.choice(KINDS), r.choice(KINDS), r.choice(CITIES), r.random() < .4
    form = r.randrange(10)
    if reader == "grammar":
        every = "No" if no else "Every"
        if form < 2:
            return f"{who} is {'not ' if no else ''}a {a}."
        if form < 4:
            return f"{who} {'does not live' if no and r.random() < .5 else 'lives'} in {city}."
        if form == 4:
            return f"{who} {'cannot' if no else 'can'} swim."
        if form == 5:
            return f"{who} {'does not like' if no else 'likes'} tea."
        return f"{every} {a} " + (f"is a {b}." if form == 6 and a != b else "can swim." if form == 7 else
                                  f"lives in {city}." if form == 8 else "likes tea.")
    n, p = "not " if no else "", who.lower()
    if form < 3:
        return f"{n}{a}({p})."
    if form < 6:
        return f"{n if r.random() < .5 else ''}lives_in({p}, {city.lower()})."
    if form == 6:
        return f"lives_in(X, {city.lower()}) => {n}{a}(X)."
    if form == 7:
        return f"{a}(X) => {n}lives_in(X, {city.lower()})."
    if form == 8 and a != b:
        return f"{a}(X) => {n}{b}(X)."
    return f"lives_in(X, C) & lives_in(Y, C) & {a}(X) => {n}{a}(Y)."


def stories(reader, seed, n):
    r, out, bad = random.Random(seed), Counter(), []
    for k in range(n):
        told = [sentence(r, reader) for _ in range(r.randint(3, 9))]
        mode = MODES[k % 2]
        lm = memory(reader, mode, build=k % 4 < 2)
        for t in told:
            tell(lm, t)
        back = reload(lm, mode) if k % 10 == 0 else None
        out["moves"] += len(holds(told)) < len(told)
        for who in WHO:
            for kind in KINDS:
                e, a = engine(lm, told, who, kind), ask(lm, who, kind)
                out["questions"] += 1
                out[f"engine_{e}"] += 1
                if back is not None and ask(back, who, kind) != a:
                    out["reload_different"] += 1
                if a != e:
                    out["different"] += 1
                    out["asserted"] += a in ("yes", "no")
                    bad.append((told, who, kind, a, e))
    return out, sorted(bad, key=lambda b: len(b[0]))[:2]


def main():
    ok = []

    def check(name, good, info=""):
        ok.append(bool(good))
        print(f"{'PASS' if good else 'FAIL'}  {name}  {info}")

    for mode in MODES:
        for build in (True, False):
            lm = memory("grammar", mode, build)
            tell(lm, "Every sailor can swim.")
            tell(lm, "Lia cannot swim.")
            a = [ask(lm, "Lia", "sailor"), ask(reload(lm, mode), "Lia", "sailor")]
            tell(lm, "Lia is a sailor.")
            a += [ask(lm, "Lia", "sailor"), ask(reload(lm, mode), "Lia", "sailor")]
            check(f"N1 Lia, {mode}, index first {build}", a == ["no", "no", "contradictory", "contradictory"], a)
            lm = memory("translator", mode, build)
            tell(lm, "lives_in(iris, riga).")
            tell(lm, "lives_in(X, riga) => member(X).")
            a = [ask(lm, "Iris", "member")]
            for line in ("lives_in(iris, bern).", "lives_in(iris, riga)."):
                tell(lm, line)
                a += [ask(lm, "Iris", "member"), ask(reload(lm, mode), "Iris", "member")]
            check(f"N2 Iris, {mode}, index first {build}", a == ["yes", "unknown", "unknown", "yes", "yes"], a)
            lm = memory("translator", mode, build)             # the contradiction came from the old city only
            for line in ("lives_in(X, riga) => member(X).", "not member(iris).", "lives_in(iris, riga)."):
                tell(lm, line)
            a = [ask(lm, "Iris", "member")]
            tell(lm, "lives_in(iris, bern).")
            a += [ask(lm, "Iris", "member")]
            check(f"contradiction leaves with the old city, {mode}, index first {build}", a == ["contradictory", "no"], a)
    for reader in ("grammar", "nx"):
        out, bad = stories(reader, 7, 300)
        check(f"N3 random stories, {reader}", not out["different"] and not out["reload_different"], dict(out))
        for b in bad:
            print("   ", b)
    print(f"{'PASS' if all(ok) else 'FAIL'}: {sum(ok)}/{len(ok)}")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["random"]:
        out, _bad = stories(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]))
        print(json.dumps({"reader": sys.argv[2], "seed": int(sys.argv[3]), **out}))
    else:
        sys.exit(main())

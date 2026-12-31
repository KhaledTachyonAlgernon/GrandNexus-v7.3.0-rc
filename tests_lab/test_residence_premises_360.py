#!/usr/bin/env python
"""
Logbook 360: a residence question answers from the active premises, whatever was replaced before: told residences and
denials, and the rules that conclude on a residence. Codex P's counterexample. Offline, 0 API call, fabricated names.

  python -W ignore tests_lab/test_residence_premises_360.py                                # named cases, short random check
  python -W ignore tests_lab/test_residence_premises_360.py random SEED N [--root PATH]    # V2, both readers, off and on
"""
import json
import pathlib
import random
import sys
from collections import Counter

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_active_premises_355 as T                          # noqa: E402  (it reads --root)
from test_no_stale_357 import (CITIES, WHO, grammar_sentence, program_line, reloaded, told_memory, words)   # noqa: E402
from grandnexus.cognition.living import LivingMemory          # noqa: E402
from grandnexus.memory.living import verdict                  # noqa: E402
from grandnexus.nexus_logic import decide, parse              # noqa: E402

LINES = {"Lia is a pilot.": "pilot(lia).", "Every pilot lives in Riga.": "pilot(X) => lives_in(X, riga).",
         "No pilot lives in Riga.": "pilot(X) => not lives_in(X, riga).", "Lia lives in Riga.": "lives_in(lia, riga).",
         "Lia does not live in Riga.": "not lives_in(lia, riga).", "Lia lives in Bern.": "lives_in(lia, bern)."}
PILOT, EVERY, NONE, LIVES, NOT, BERN = LINES


def denial(reader, person, city):
    return f"{person} does not live in {city}." if reader == "grammar" else f"not lives_in({person.lower()}, {city.lower()})."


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


def engine(lm, told, person, city):
    """NX on every statement that still holds and one negation per city left; None if they are not consistent."""
    now = T.holds(told)
    now += [denial(lm.reader, p.capitalize(), c.capitalize()) for p, c in sorted(left_cities(told))]
    if lm.reader == "grammar":
        items = [it for t in now for it in lm._items_of(t)]
        rel, goal = "live({},in_{})", f"live({person.lower()},in_{city.lower()})"
        ask = lambda g, more=(): verdict(items + list(more), g)                                    # noqa: E731
        no = [("fact", "not " + goal)]
    else:
        rel, goal = "lives_in({}, {})", f"lives_in({person.lower()}, {city.lower()})"
        ask = lambda g, more=(): decide(parse("\n".join(now + list(more) + [f"? {g}."]), require_anchor=False),   # noqa: E731
                                        use_knowledge=False).answer
        no = [f"not {goal}."]
    if ask(rel.format("zed", "nowhere")) == "contradictory":
        return None
    out = ask(goal)
    # one city at a time (logbook 362: told or known through a rule): two are a conflict; with one, the translator reader
    # answers "no" for any other city (logbook 123), the grammar reader leaves it unknown
    homes = [c for c in CITIES if ask(rel.format(person.lower(), c.lower())) == "yes"]
    if len(homes) > 1:
        return "contradictory"
    if homes and out == "unknown" and lm.reader != "grammar":
        out = ask(goal, no)
    return out


def answers(lm):
    out = {}
    for w in WHO:
        for c in CITIES:
            d = words(lm.ask(f"Does {w} live in {c}?", detail=True))
            out["lives", w, c], out["support", w, c] = d["answer"], (d["support"], d["support_complete"])
        out["where", w] = words(lm.ask(f"Where does {w} live?", detail=True))
    return out


def stories(seed, n):
    total, bad = Counter(), []
    for reader, make in (("grammar", grammar_sentence), ("nx", program_line)):
        r = random.Random(seed)
        for i in range(n):
            told, on = [make(r) for _ in range(r.randint(3, 9))], i % 2 == 1
            lm = told_memory(reader, told, on)
            if i % 5 == 0:
                lm = reloaded(lm, on)
            got, now = answers(lm), T.holds(told)
            if now != told and not left_cities(told):                          # only denials replaced something
                want = answers(told_memory(reader, now, on))
                total[f"{reader} history compared"] += len(got)
                for k in got:
                    if got[k] != want[k]:
                        total[f"{reader} history different"] += 1
                        bad.append((told, k, got[k], want[k]))
            for w in WHO:
                for c in CITIES:
                    e, a = engine(lm, told, w, c), got["lives", w, c]
                    if e is None:
                        total[f"{reader} inconsistent memory, not compared"] += 1
                        continue
                    total[f"{reader} engine compared"] += 1
                    total[f"{reader} engine {e}"] += 1
                    if a != e:
                        total[f"{reader} engine different"] += 1
                        bad.append((told, (w, c), a, e))
    total["different"] = sum(v for k, v in total.items() if k.endswith(" different"))
    return total, sorted(bad, key=lambda b: len(b[0]))[:4]


def main():
    ok = []

    def check(name, good, info=""):
        ok.append(bool(good))
        print(f"{'PASS' if good else 'FAIL'}  {name}  {info if not good else ''}")

    for reader in ("grammar", "nx"):
        for on in (False, True):
            for told, want in (([LIVES, NOT], "no"), ([PILOT, EVERY, LIVES, NOT], "contradictory"),
                               ([PILOT, EVERY, NOT], "contradictory"), ([NOT], "no"), ([PILOT, EVERY], "yes"),
                               ([PILOT, NONE], "no"), ([PILOT, NONE, LIVES], "contradictory"),
                               ([PILOT, EVERY, BERN], "contradictory"), ([PILOT, EVERY, LIVES, BERN], "contradictory"),
                               ([EVERY, LIVES, NOT], "no")):
                lm = told_memory(reader, told if reader == "grammar" else [LINES[t] for t in told], on)
                a = [m.ask("Does Lia live in Riga?") for m in (lm, reloaded(lm, on))]
                check(f"{reader}, option {on}: {' '.join(told)}", a == [want, want], a)
            told = [PILOT, EVERY, LIVES, NOT] if reader == "grammar" else [LINES[t] for t in (PILOT, EVERY, LIVES, NOT)]
            lm = told_memory(reader, told, on)
            d = lm.ask("Does Lia live in Riga?", detail=True)
            check(f"{reader}, option {on}: the conflict cites the active sentences only",
                  [s["sentence"] for s in d["support"]] == [told[0], told[1], told[3]] and d["support_complete"], d)
            lm.retract(told[1])
            check(f"{reader}, option {on}: the rule withdrawn, no again", lm.ask("Does Lia live in Riga?") == "no")
    for on in (False, True):
        for before in ([], ["lives_in(june, lima)."], ["not lives_in(june, lima)."], ["lives_in(june, york)."]):
            a = []
            for text in ("lives_in(june, lima).\nnot lives_in(june, lima).", "not lives_in(june, lima).\nlives_in(june, lima)."):
                lm = T.memory("nx", "grouped", build=True)
                lm.premise_selection = on
                for line in before:
                    T.tell(lm, line)
                T.tell(lm, text)
                a.append([lm.ask("Does June live in Lima?"), lm.ask("Where does June live?"), lm.ask("Is June a sailor?")])
                T.tell(lm, "not lives_in(june, lima).")
                a[-1].append(lm.ask("Does June live in Lima?"))
            check(f"one text tells and denies, option {on}, after {before}: the order of its lines does not count",
                  a[0] == a[1] and a[0][:2] == ["contradictory", []] and a[0][3] == "no"
                  and a[0][2] == ("contradictory" if on else "unknown"), a)
        a = []
        for told in (["lived_in(june, lima)."], ["lived_in(june, lima).", "lives_in(june, lima)."],
                     ["lived_in(june, lima).\nlives_in(june, lima)."], ["lived_in(june, lima).", "lives_in(june, lima).", "lives_in(june, york)."]):
            lm = LivingMemory(reader="translator", translator=T.NoCall(), repair=2, ontology=4)
            lm.premise_selection = on
            for line in ["lived_in(X, lima) => member(X)."] + told:
                lm.new_session()
                T.tell(lm, line)
            a.append(lm.ask("Is June a member?"))
        check(f"a former resident who comes back, option {on}", a == [("yes" if on else "unknown")] + ["unknown"] * 3, a)
    total, bad = stories(7, 150)
    check("V2, random stories", not total["different"], dict(total))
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

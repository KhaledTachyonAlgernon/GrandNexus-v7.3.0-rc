#!/usr/bin/env python
"""
Logbook 357: knowledge that was withdrawn or replaced never justifies a conclusion about the present. Offline, 0 API call,
fabricated names.

  python -W ignore tests_lab/test_no_stale_357.py                                # the named cases and a short random check
  python -W ignore tests_lab/test_no_stale_357.py random SEED N [--root PATH]    # Q2, both readers, option off and on

Random check: a memory where a text was withdrawn, or where a residence was replaced or denied, must answer every kind of
question about the present as a memory that was never told it. What holds is computed from the sentences
(test_active_premises_355.holds), not by the memory.
"""
import json
import pathlib
import random
import sys
from collections import Counter

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_active_premises_355 as T                          # noqa: E402  (it reads --root)
from grandnexus.cognition.living import LivingMemory          # noqa: E402

WHO, KINDS, QUALITIES, CITIES = ("Lia", "Tom", "Ana"), ("sailor", "pilot"), ("calm", "tall"), ("Riga", "Bern")
POSITIONS = ("journal", "session", "selection", "support_items", "lines", "facts", "support_lines")


def grammar_sentence(r):
    w, k, a, c, no = r.choice(WHO), r.choice(KINDS), r.choice(QUALITIES), r.choice(CITIES), r.random() < .35
    n, every = "not " if no else "", "No" if no else "Every"
    return r.choice([f"{w} is {n}a {k}.", f"{w} is {n}{a}.", f"{w} is {n}{a}.", f"{w} lives in {c}.", f"{w} lives in {c}.",
                     f"{w} {'does not live' if no else 'lives'} in {c}.", f"{every} {k} is {a}.", f"{every} {k} lives in {c}.",
                     f"{w} {'cannot' if no else 'can'} swim."])


def program_line(r):
    w, k, a, c = r.choice(WHO).lower(), r.choice(KINDS), r.choice(QUALITIES), r.choice(CITIES).lower()
    n = "not " if r.random() < .35 else ""
    return r.choice([f"{n}{k}({w}).", f"{n}{a}({w}).", f"lives_in({w}, {c}).", f"lives_in({w}, {c}).", f"{n}lives_in({w}, {c}).",
                     f"{k}(X) => {n}{a}(X).", f"lives_in(X, {c}) => {n}{a}(X).", f"{k}(X) => {n}lives_in(X, {c})."])


def told_memory(reader, told, on, mode="grouped"):
    lm = T.memory(reader, mode, build=False)
    lm.premise_selection = on
    for i, t in enumerate(told):
        if i and i % 3 == 0:
            lm.new_session()
        T.tell(lm, t)
    return lm


def words(x):
    """An answer without its journal positions and session numbers, which must differ; its sentences stay."""
    if isinstance(x, dict):
        return {k: words(v) for k, v in x.items() if k not in POSITIONS}
    return [words(v) for v in x] if isinstance(x, (list, tuple)) else x


def present(lm):
    """Every answer about the present: (kind of question, question) -> answer."""
    def full(q):
        return words(lm.ask(q, detail=True))
    out = {}
    for w in WHO:
        for k in KINDS + QUALITIES:
            q = f"Is {w} {'a ' if k in KINDS else ''}{k}?"
            d = full(q)
            out["category", q], out["support", q] = d["answer"], d.get("support")
            out["missing", q], out["conjecture", q] = d.get("missing"), d.get("conjecture")
        out["where", w], out["what", w] = full(f"Where does {w} live?"), full(f"What is {w}?")
    for c in CITIES:
        out["who lives", c] = full(f"Who lives in {c}?")
    for k in KINDS + QUALITIES:
        out["who is", k] = full(f"Who is {k}?")
    if lm.reader == "grammar":
        out["hypotheses", ""] = words(lm.hypotheses(0.0))
    return out


def past(lm):
    """What a withdrawal must also forget, and a move must keep: the closed residences."""
    out = {("lives", w, c): words(lm.ask(f"Does {w} live in {c}?", detail=True)) for w in WHO for c in CITIES}
    out.update({("before", w): words(lm.ask(f"Where did {w} live before?", detail=True)) for w in WHO})
    return out


def stories(seed, n):
    total, examples = Counter(), []

    def compare(tag, a, b, told, gone):
        for key in a:
            total[f"{tag} compared"] += 1
            if a[key] != b[key]:
                total[f"{tag} different"] += 1
                total["different"] += 1
                examples.append((told, gone, key, a[key], b[key]))

    for reader, make in (("grammar", grammar_sentence), ("nx", program_line)):
        r = random.Random(seed)
        for i in range(n):
            told, on, mode = [make(r) for _ in range(r.randint(3, 9))], i % 2 == 1, T.MODES[i % 4 // 2]
            tag = f"{reader} {'on' if on else 'off'}"
            gone = r.choice(told)
            lm = told_memory(reader, told, on, mode)
            now = T.holds(told)
            if now != told:
                compare(f"{tag} replaced", present(lm), present(told_memory(reader, now, on, mode)), told, None)
            lm.retract(gone)
            never = told_memory(reader, [t for t in told if t != gone], on, mode)
            compare(f"{tag} withdrawn", {**present(lm), **past(lm)}, {**present(never), **past(never)}, told, gone)
    return total, sorted(examples, key=lambda e: len(e[0]))[:3]


def main():
    ok = []

    def check(name, good, info=""):
        ok.append(bool(good))
        print(f"{'PASS' if good else 'FAIL'}  {name}  {info if not good else ''}")

    LINES = {"grammar": ("Lia lives in Riga.", "Lia does not live in Riga.", "Lia lives in Bern."),
             "nx": ("lives_in(lia, riga).", "not lives_in(lia, riga).", "lives_in(lia, bern).")}
    for reader, (lives, no, bern) in LINES.items():
        for on in (False, True):
            tag = f"{reader}, option {'on' if on else 'off'}"

            def answers(told):
                lm = told_memory(reader, told, on)
                a, b = [[m.ask(q) for q in ("Does Lia live in Riga?", "Where does Lia live?", "Where did Lia live before?",
                                            "Is Lia a sailor?")] for m in (lm, reloaded(lm, on))]
                return a if a == b else ("reload differs", a, b)
            for told, want in (([lives, no], ["no", [], ["riga"], "unknown"]),
                               ([no, lives], ["yes", ["riga"], [], "unknown"]),
                               ([lives, no, lives], ["yes", ["riga"], [], "unknown"]),
                               ([lives, no, bern], ["no", ["bern"], ["riga"], "unknown"]),
                               ([lives, bern, no], ["no", ["bern"], ["riga"], "unknown"])):
                got = answers(told)
                check(f"(a) {tag}: {' '.join(told)}", got == want, got)
            cited = [s["sentence"] for s in told_memory(reader, [lives, no], on).ask("Does Lia live in Riga?", detail=True)["support"]]
            check(f"(a) {tag}: the denial alone is cited (logbook 360)", cited == [no], cited)
    for on in (False, True):
        rule = ["lives_in(X, riga) => sailor(X).", "lives_in(lia, riga)."]
        a = [told_memory("nx", rule + more, on).ask("Is Lia a sailor?") for more in ([], ["not lives_in(lia, riga)."])]
        check(f"(a) nx, option {on}: the rule no longer fires", a[1] == "unknown", a)
        back = ["sailor(X) => lives_in(X, riga).", "not lives_in(lia, riga).", "lives_in(lia, riga)."]
        lm = told_memory("nx", back, on)
        check(f"(b) nx, option {on}: a denial taken back is no premise", lm.ask("Is Lia a sailor?") == "unknown", lm.ask("Is Lia a sailor?"))
        lm = LivingMemory(reader="translator", translator=T.NoCall(), repair=2, ontology=6)
        lm.premise_selection = on
        for line in rule + ["lived_in(lia, riga)."]:
            lm.new_session()
            T.tell(lm, line)
        a = [lm.ask(q) for q in ("Does Lia live in Riga?", "Where does Lia live?", "Is Lia a sailor?")]
        check(f"told former residence of the current city, option {on}", a == ["no", [], "unknown"], a)
    crew = [f"{n} is {q}." for n in "Ann Bob Cid Dan Eve".split() for q in ("pilot", "calm")]
    lm = told_memory("grammar", crew + ["Zed is a pilot."], False)
    seen = len(lm.hypotheses(0.0))
    lm.retract("Zed is a pilot.")
    check("(d) a withdrawn kind shapes no hypothesis", seen and not lm.hypotheses(0.0), (seen, lm.hypotheses(0.0)))
    total, examples = stories(7, 60)
    check("(c) and Q2, random stories", not total["different"], dict(total))
    for e in examples:
        print("   ", *e, sep="\n      ")
    print(f"{'PASS' if all(ok) else 'FAIL'}: {sum(ok)}/{len(ok)}")
    return 0 if all(ok) else 1


def reloaded(lm, on):
    out = T.reload(lm, "grouped")
    out.premise_selection = on
    return out


if __name__ == "__main__":
    if sys.argv[1:2] == ["random"]:
        res, ex = stories(int(sys.argv[2]), int(sys.argv[3]))
        print(json.dumps({"seed": int(sys.argv[2]), **res}))
        for e in ex:
            print(*e, sep="\n   ", file=sys.stderr)
    else:
        sys.exit(main())

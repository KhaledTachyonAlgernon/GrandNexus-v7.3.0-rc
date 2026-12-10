#!/usr/bin/env python
"""
Rival explanations, SANDBOX demonstration (logbook 160, Khaled's go 2026-12-10). Offline, 0 API call, one hand-written
debug case (no world of any seed is read; seed 59 untouched).

The living memory (grammar reader) is told a few cases. Its induced hypotheses (track H, grandnexus/memory/induction.py,
T = HYP_T) stay in their own channel. Before asking, the tool shows:
  - the two plausible hypotheses, the told facts behind each and what each predicts;
  - every possible question with the answer each hypothesis predicts; a question is worth asking when two hypotheses
    predict DIFFERENT answers to it (they diverge there); the others are set aside, with the reason;
  - the chosen question.
After the answer (told as a fact), it shows which hypothesis gains or loses support and why (support, counter, Wilson
score against T), whether each still stands, and says plainly when both remain possible. A confirmed regularity stays a
hypothesis; only a rule the user states explicitly ("Every baker is calm.") becomes an engine rule with its source.

  python -W ignore tools/living_rival.py                  # shows the case and the question, asks for the answer
  python -W ignore tools/living_rival.py --answer yes     # non-interactive
"""
from __future__ import annotations

import argparse
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from living_open import boot_grammar                                                            # noqa: E402

CASE = [
    "Ann is a baker.", "Ann is calm.",
    "Bob is a baker.", "Bob is calm.",
    "Carl is a baker.", "Carl is calm.",
    "Dan is a gardener.", "Dan is not calm.",
    "Eve is a gardener.", "Eve is not calm.",
    "Fay is a gardener.", "Fay is not calm.",
    "Gus is a baker.", "Gus is a gardener.",          # both kinds: the hypotheses disagree on him
    "Hal is a baker.",                                 # one kind
    "Kim is a pilot.",                                 # no hypothesis about pilots
    "Lea is a baker.", "Lea is a gardener.",           # held out: never asked, predicted only
]
QUALITY = "calm"
ASKABLE = ["Gus", "Hal", "Kim"]
HELD_OUT = "Lea"


def name(h: dict) -> str:
    return ("Every " if h["polarity"] else "No ") + h["kind"].replace("_", " ") + " is " + h["quality"].replace("_", " ")


def counts(cases: dict, kind: str, q: str, pol: bool) -> tuple:
    yes = sorted(p for p, (k, v) in cases.items() if kind in k and v.get(q) is pol)
    no = sorted(p for p, (k, v) in cases.items() if kind in k and v.get(q) is (not pol))
    return yes, no


def standing(cases: dict, h: dict, T: float) -> dict:
    from grandnexus.memory.induction import MIN_CASES, wilson_lower
    yes, no = counts(cases, h["kind"], h["quality"], h["polarity"])
    score = wilson_lower(len(yes), len(yes) + len(no))
    return {"support": yes, "counter": no, "score": round(score, 3),
            "stands": len(yes) >= MIN_CASES and len(yes) > len(no) and score >= T}


def predict(h: dict, kinds: set):
    return ("yes" if h["polarity"] else "no") if h["kind"] in kinds else None


WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten"}


def cases_kinds(cases: dict, person: str) -> set:
    return cases.get(person.lower(), (set(), {}))[0]


def explain(cases: dict, kinds: set, q: str, person: str) -> list:
    """Logbook 160 (Khaled's wording): per kind of the person, how many told people of that kind are (not) q, with the
    counter-examples; then the observed cases that share all the person's kinds."""
    cap = lambda x: x.capitalize()                                                               # noqa: E731
    lines = []
    for k in sorted(kinds):
        told = {p: v[q] for p, (ks, v) in cases.items() if k in ks and q in v}
        pos = sorted(p for p, v in told.items() if v)
        neg = sorted(p for p, v in told.items() if not v)
        n, plural = len(told), k.replace("_", " ") + "s"
        if not told:
            continue
        if not neg or not pos:
            lines.append(f"The {WORDS.get(n, n)} {plural} told are {'' if pos else 'not '}{q}.")
        elif len(pos) == len(neg):
            lines.append(f"Of the {WORDS.get(n, n)} {plural} told, as many are {q} ({', '.join(map(cap, pos))}) as not "
                         f"({', '.join(map(cap, neg))}): no tendency.")
        else:
            major, minor, pol = (pos, neg, "") if len(pos) > len(neg) else (neg, pos, "not ")
            lines.append(f"Of the {WORDS.get(n, n)} {plural} told, {WORDS.get(len(major), len(major))} {'is' if len(major) == 1 else 'are'} {pol}{q} "
                         f"(counter-example{'s' if len(minor) > 1 else ''}: {', '.join(map(cap, minor))}).")
    both = sorted(p for p, (ks, v) in cases.items() if kinds <= ks and p != person.lower() and q in v)
    if both:
        desc = "; ".join(f"{cap(p)} is {'' if cases[p][1][q] else 'not '}{q}" for p in both)
        lines.append(f"{'The only observed case' if len(both) == 1 else 'The observed cases'} sharing all of {person}'s roles: {desc}.")
    else:
        lines.append(f"No observed case shares all of {person}'s roles.")
    return lines


def show(txt: str = "") -> None:
    print(txt)


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--answer", choices=("yes", "no"))
    a = ap.parse_args(argv)
    gn = boot_grammar()
    lm = gn.core_modules["living_memory"]
    T = lm.HYP_T
    out = {}
    try:
        gn.new_session()
        for s in CASE:
            gn.tell(s)
        cases = lm.cases()
        hyps = [h for h in lm.hypotheses() if h["quality"] == QUALITY]
        show("TOLD (strict channel): " + " ".join(CASE))
        show(f"\nHYPOTHESES (conjecture channel, never used by the strict engine; threshold T = {T}):")
        for i, h in enumerate(hyps, 1):
            st = standing(cases, h, T)
            show(f"  H{i} {name(h)}: support {', '.join(st['support'])} (told), counter {', '.join(st['counter']) or 'none'}, "
                 f"score {st['score']}")
        show("\nPOSSIBLE QUESTIONS, what each hypothesis predicts:")
        rows = []
        for p in ASKABLE:
            kinds = cases[p.lower()][0]
            preds = [predict(h, kinds) for h in hyps]
            given = {x for x in preds if x}
            why = ("they DIVERGE: one predicts yes, the other no" if len(given) == 2 else
                   "only one hypothesis predicts: the answer tests it but cannot separate them" if len(given) == 1 and preds.count(None) else
                   "no hypothesis predicts anything: the answer separates nothing")
            rows.append((len(given) < 2, p, kinds, preds, why))
            show(f"  Is {p} {QUALITY}? ({p}: {', '.join(sorted(kinds))}) " +
                 ", ".join(f"H{i + 1} -> {x or 'no prediction'}" for i, x in enumerate(preds)) + f"  [{why}]")
        rows.sort(key=lambda r: r[0])
        chosen = rows[0]
        z = cases[HELD_OUT.lower()][0]
        show(f"\nWHY ASK: your answer settles {chosen[1]} and may move our conjecture on {HELD_OUT} (Khaled's wording, logbook 160). "
             f"On {chosen[1]} the two hypotheses predict opposite answers, so the strict channel says unknown and "
             f"the conjecture channel abstains (they disagree). The same holds for anyone told both kinds, e.g. {HELD_OUT} "
             f"({', '.join(sorted(z))}), never asked: strict {gn.ask(f'Is {HELD_OUT} {QUALITY}?')}, conjecture "
             f"{(lm.conjecture(f'Is {HELD_OUT} {QUALITY}?') or {}).get('answer', 'none (the hypotheses disagree)')}.")
        for r in rows[1:]:
            show(f"SET ASIDE: Is {r[1]} {QUALITY}? ({r[4]})")
        question = f"Is {chosen[1]} {QUALITY}?"
        show(f"\nQUESTION: {question}")
        ans = a.answer or input("your answer (yes/no): ").strip().lower()
        fact = f"{chosen[1]} is {'' if ans == 'yes' else 'not '}{QUALITY}."
        gn.new_session()
        gn.tell(fact)
        show(f"\nTOLD: {fact}")
        after = lm.cases()
        show("AFTER YOUR ANSWER:")
        states = []
        for i, h in enumerate(hyps, 1):
            b, n = standing(cases, h, T), standing(after, h, T)
            move = "GAINS support" if len(n["support"]) > len(b["support"]) else "LOSES support (a counter-example)" if len(n["counter"]) > len(b["counter"]) else "unchanged"
            states.append(n["stands"])
            show(f"  H{i} {name(h)}: {move}; support {len(b['support'])} -> {len(n['support'])}, counter {len(b['counter'])} -> "
                 f"{len(n['counter'])}, score {b['score']} -> {n['score']}: {'still stands' if n['stands'] else 'FALLS below the threshold'}")
        show(f"  EXPLANATION FOR {HELD_OUT.upper()} (tendencies with their counter-examples, never a verdict):")
        for line in explain(after, cases_kinds(after, HELD_OUT), QUALITY, HELD_OUT):
            show("    " + line)
        if all(states):
            show(f"  BOTH REMAIN POSSIBLE: one counter-example weakens the other but does not bring it below T. On {HELD_OUT} they "
                 f"still disagree, so GrandNexus still does not guess (conjecture: "
                 f"{(lm.conjecture(f'Is {HELD_OUT} {QUALITY}?') or {}).get('answer', 'none')}).")
        else:
            show(f"  One hypothesis is left; conjecture on {HELD_OUT}: "
                 f"{(lm.conjecture(f'Is {HELD_OUT} {QUALITY}?') or {}).get('answer', 'none')}.")
        show(f"  Strict channel: Is {HELD_OUT} {QUALITY}? -> {gn.ask(f'Is {HELD_OUT} {QUALITY}?')} (a hypothesis never decides it; "
             f"a confirmed regularity stays a hypothesis, only a rule you state yourself enters the engine with its source).")
        out = {"hypotheses": [name(h) for h in hyps], "question": question, "set_aside": [r[1] for r in rows[1:]],
               "answer": ans, "stands_after": states, "strict_held_out": gn.ask(f"Is {HELD_OUT} {QUALITY}?")}
    finally:
        gn.shutdown()
    return out


if __name__ == "__main__":
    main()

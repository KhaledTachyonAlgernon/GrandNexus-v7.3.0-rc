"""Paste a real rule, answer GrandNexus's questions, get a justified answer. Sandbox prototype.

    python -B tools/rule_interview.py demo
    python -B tools/rule_interview.py new --rule rule.txt --question "Can I apply?" --book my_rule.json
    python -B tools/rule_interview.py open --book my_rule.json

`demo` makes no call: its reading was written by hand. `new` makes ONE call to Claude Code on the
subscription (no API key) to read the rule; the reading is kept with its text. Every question, answer,
change and justification after that is computed locally by NX. Commands at the prompt:
    yes | no | skip            answer the question shown
    change c2 yes|no|skip      change an earlier answer
    show | why | quit
The formula is a model's reading: `show` prints it beside the quoted text so that you can contest it.
LOGBOOK 347-348 measured the retained formula when the possible facts are supplied. The questions
asked here come from the reading itself, which has NOT been measured as such.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rule_bridge as rb  # noqa: E402
import rule_reader as rr  # noqa: E402

FORMAT = "gn-rule-book-1"
DEMO = dict(
    rule="You can use the pool if you are over 16 and either live in the town or work there. "
         "You cannot use it if you owe the town a fine.",
    question="Can I use the pool?",
    reading=dict(yes_if="c1 & (c2 | c3) & !c4", conditions=[
        dict(id="c1", quote="over 16", ask="Are you over 16?"),
        dict(id="c2", quote="live in the town", ask="Do you live in the town?"),
        dict(id="c3", quote="work there", ask="Do you work in the town?"),
        dict(id="c4", quote="you owe the town a fine", ask="Do you owe the town a fine?")]))


class Book:
    """The rule, its single reading and the current answers. Conclusions are never stored."""

    def __init__(self, rule, question, reading, answers=None):
        checked = rr.check_reading(reading, rule)
        if checked["error"]:
            raise ValueError("this reading cannot be used: " + checked["error"])
        self.rule, self.question = rule, question
        self.conditions = {c["id"]: c for c in checked["conditions"]}
        self.yes_if = checked["yes_if"]
        self.formula = rr.parse_formula(self.yes_if, self.conditions)
        self.rules = rr.nx_rules(self.formula)
        self.answers = {}
        for key, value in (answers or {}).items():
            self.tell(key, value)

    def tell(self, key, value):
        if key not in self.conditions or not (value is None or isinstance(value, bool)):
            raise ValueError("unknown condition or value")
        self.answers[key] = value

    @property
    def known(self):
        return {k: v for k, v in self.answers.items() if v is not None and k in rr.atoms(self.formula)}

    def conclude(self):
        answer, _ = rr.nx_decide(self.rules, self.known)
        if answer != rr.table(self.formula, self.known):
            raise RuntimeError("NX and the truth table disagree")
        return answer

    def because(self):
        """A smallest set of answers that is enough on its own. Removing any one reopens the case."""
        answer = self.conclude()
        if answer == "unknown":
            return []
        known = sorted(self.known.items())
        for size in range(len(known) + 1):
            for some in itertools.combinations(known, size):
                if rr.table(self.formula, dict(some)) == answer:
                    return list(some)

    def open_questions(self):
        """Conditions that can still change the answer, the most decisive first."""
        free = sorted(rr.atoms(self.formula) - set(self.known))
        if self.conclude() != "unknown":
            return []
        states = [{**self.known, **dict(zip(free, v))} for v in itertools.product((True, False), repeat=len(free))]
        value = {tuple(sorted(s.items())): rr.truth(self.formula, s) for s in states}

        def matters(name):
            return sum(value[tuple(sorted(s.items()))] != value[tuple(sorted({**s, name: not s[name]}.items()))]
                       for s in states)
        return sorted((n for n in free if matters(n)), key=lambda n: (-matters(n), n))

    def next_question(self):
        return next((n for n in self.open_questions() if n not in self.answers), None)

    def dumps(self):
        body = dict(format=FORMAT, rule=self.rule, question=self.question, answers=self.answers,
                    reading=dict(yes_if=self.yes_if, conditions=list(self.conditions.values())))
        return json.dumps(dict(book=body, sha256=hashlib.sha256(rr.dump(body).encode("utf-8")).hexdigest()),
                          ensure_ascii=False, indent=1)

    @classmethod
    def loads(cls, text):
        obj = json.loads(text)
        body = obj["book"]
        if body["format"] != FORMAT or obj["sha256"] != hashlib.sha256(rr.dump(body).encode("utf-8")).hexdigest():
            raise ValueError("damaged book")
        return cls(body["rule"], body["question"], body["reading"], body["answers"])


def read_rule(rule, question):
    with tempfile.TemporaryDirectory() as d:
        reply = rr.Cli(d, workers=1)("read", rb.READ, [("rule", dict(rule=rule, question=question))], 1)
    return reply["rule"]


def show(book):
    print("\n" + book.rule + "\n\n" + book.question, " yes if", book.yes_if)
    words = {True: "yes", False: "no", None: "skipped"}
    for key, c in book.conditions.items():
        print(f"  {key}  {c['ask']}  [{words[book.answers[key]] if key in book.answers else 'not asked'}]  \"{c['quote']}\"")


def report(book):
    answer = book.conclude()
    if answer != "unknown":
        print(f"\nAnswer: {answer.upper()}")
        for key, value in book.because():
            c = book.conditions[key]
            print(f"  because you said {'yes' if value else 'no'} to {key}, \"{c['ask']}\"  <- \"{c['quote']}\"")
    elif book.next_question() is None:
        print("\nAnswer: UNKNOWN. Still open:", "; ".join(book.conditions[k]["ask"] for k in book.open_questions()))


def talk(book, lines, save=None):
    values = {"yes": True, "no": False, "skip": None}
    show(book)
    while True:
        report(book)
        key = book.next_question()
        print(f"\n{key}: {book.conditions[key]['ask']} (yes / no / skip)" if key else "\n(change, show, why, quit)", flush=True)
        words = next(lines, "quit").strip().lower().split()
        if words == ["quit"]:
            break
        if words == ["show"]:
            show(book)
        elif words == ["why"]:
            print("Rules given to NX:", *book.rules, sep="\n  ")
        elif len(words) == 1 and words[0] in values and key:
            book.tell(key, values[words[0]])
        elif len(words) == 3 and words[0] == "change" and words[1] in book.conditions and words[2] in values:
            book.tell(words[1], values[words[2]])
        elif words:
            print("Not understood. Nothing changed.")
        if save:
            save.write_text(book.dumps() + "\n", encoding="utf-8", newline="\n")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=("demo", "new", "open"))
    p.add_argument("--rule", type=Path)
    p.add_argument("--question")
    p.add_argument("--book", type=Path)
    args = p.parse_args()
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8")
    try:
        if args.command == "demo":
            book = Book(**DEMO)
        elif args.command == "open":
            if not args.book:
                p.error("open needs --book")
            book = Book.loads(args.book.read_text(encoding="utf-8"))
        else:
            if not (args.rule and args.question and args.book) or args.book.exists():
                p.error("new needs --rule, --question and a --book that does not exist yet")
            rule = args.rule.read_text(encoding="utf-8").strip()
            book = Book(rule, args.question, read_rule(rule, args.question))
            args.book.write_text(book.dumps() + "\n", encoding="utf-8", newline="\n")
    except (ValueError, KeyError, OSError, rr.Stop) as exc:
        sys.exit(f"STOP {exc}")
    talk(book, iter(sys.stdin), args.book)


if __name__ == "__main__":
    main()

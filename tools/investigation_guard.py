"""Investigation 03. A read-only audit for supplied, signed, one-rule readings.

The text contains explicit conditional clauses. The supplied dictionary grounds
surface mentions, not their roles. All spans are Python half-open source offsets.
No candidate correction is ever returned to the translator or stored as a fact.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from grandnexus.nexus_logic import ENGINE_VERSION, Engine, parse, parse_literal  # noqa: E402


class Stop(Exception):
    """Invalid contract or incomplete execution. Do not score the batch."""


@dataclass(frozen=True)
class Mention:
    start: int
    end: int
    literal: str


@dataclass(frozen=True)
class Reading:
    source: str
    quote: str
    lex: dict[str, str]
    body: tuple[str, ...]
    head: str

    def check(self):
        names = [*self.body, self.head, *self.lex.values()]
        if not (self.quote and self.source.count(self.quote) == 1
                and not any(c in self.quote for c in '"\n\r')
                and self.body and not self.head.startswith("!")
                and all(re.fullmatch(r"!?[a-z][a-z0-9_]*", x) for x in names)
                and len({atom(x) for x in (*self.body, self.head)}) == len(self.body) + 1
                and all(self.lex) and len({s.lower() for s in self.lex}) == len(self.lex)):
            raise Stop("invalid reading")


def atom(literal):
    return literal.removeprefix("!")


def mentions(r):
    """Same exact, case-insensitive, token-bounded mentions for both readers."""
    base = r.source.index(r.quote)
    spans = sorted((m.start() + base, m.end() + base, sign)
                   for surface, sign in r.lex.items()
                   for m in re.finditer(r"(?<!\w)" + re.escape(surface) + r"(?!\w)",
                                        r.quote, re.IGNORECASE))
    if any(left[1] > right[0] for left, right in zip(spans, spans[1:])):
        raise Stop("overlapping glossary matches")
    return [Mention(*s) for s in spans]


# Exclude independent statements and contrastive context before finding the
# trigger. Mask terms first: a word inside a gloss cannot also be a connective.
BOUNDARY = re.compile(r"[.;!?\n]|\b(?:whereas|but|however|meanwhile)\b", re.I)
TRIGGER = re.compile(r"\b(?:if|whenever|when|provided(?: that)?|providing that|"
                     r"as long as|on condition that|in case)\b", re.I)
UNSUPPORTED = re.compile(r"\b(?:only if|unless|except|or|either|neither|nor|"
                         r"not|never|without|may|might|possibly|otherwise)\b|n['’]t\b", re.I)
LINK = re.compile(r"\b(?:and|as well as|plus)\b|&", re.I)
# A comma followed by a conjunction can continue a list. A bare comma ends
# the guard. Reject list structures we cannot uniquely read.
END = re.compile(r"\bthen\b|,(?!\s*(?:and|as well as|plus)\b)", re.I)


def antecedent(r, found):
    """Return a scoped guard without consulting the candidate body or facts."""
    heads = [m for m in found if m.literal == r.head]
    if len(heads) != 1:
        return None
    head = heads[0]
    base = r.source.index(r.quote)
    masked = list(" " * base + r.quote)
    for m in found:
        masked[m.start:m.end] = "#" * (m.end - m.start)
    text = "".join(masked)
    lo, hi = base, len(text)
    for sep in BOUNDARY.finditer(text, base):
        if sep.end() <= head.start:
            lo = sep.end()
        elif sep.start() >= head.end:
            hi = sep.start()
            break
    triggers = list(TRIGGER.finditer(text, lo, hi))
    if len(triggers) != 1 or UNSUPPORTED.search(text, lo, hi):
        return None
    cue = triggers[0]
    preposed = cue.end() <= head.start
    start, stop = cue.end(), head.start if preposed else hi
    boundary = END.search(text, start, stop)
    if boundary:
        stop = boundary.start()
        if preposed and "#" in text[boundary.end():head.start]:
            return None
    guard = [m for m in found if start <= m.start and m.end <= stop]
    if not guard or len({atom(m.literal) for m in guard}) != len(guard):
        return None
    if any(atom(m.literal) == r.head for m in guard):
        return None
    if any(not LINK.search(text, a.end, b.start) for a, b in zip(guard, guard[1:])):
        return None
    # A trailing or leading conjunction can hide a non-glossed condition.
    if LINK.search(text, start, guard[0].start) or LINK.search(text, guard[-1].end, stop):
        return None
    return guard


def nx(sign):
    # A fixed namespace prevents collisions with the parser's reserved words.
    if not re.fullmatch(r"!?[a-z][a-z0-9_]*", sign):
        raise Stop("invalid literal")
    return ("not " if sign.startswith("!") else "") + "audit_" + atom(sign)


def program(r, body):
    rule = " & ".join(map(nx, body)) + " => " + nx(r.head)
    return parse(f'{rule}. @ "{r.quote}"\n? {nx(r.head)}.',
                 source_text=r.source, require_anchor=True)


def rejected(prog):
    return bool(prog.rejections or len(prog.rules) != 1 or len(prog.questions) != 1)


def replay(prog, signs):
    if rejected(prog):
        raise Stop("unusable anchored program")
    engine = Engine(prog, use_knowledge=False, extra_facts=[parse_literal(nx(x)) for x in signs])
    verdict = engine.answer().answer
    if engine.overflow or engine.pending or verdict not in {"yes", "no", "unknown", "contradictory"}:
        raise Stop("incomplete replay")
    return verdict


def audit(r, found, candidate):
    guard = antecedent(r, found)
    if guard is None:
        return "abstain", None
    supplied = set(r.body)
    independently_read = {m.literal for m in guard}
    if supplied == independently_read:
        return "clear", None
    if not (supplied < independently_read and len(independently_read - supplied) == 1):
        return "abstain", None
    missing, = (m for m in guard if m.literal not in supplied)
    inputs = {atom(x) for x in r.lex.values()} - {r.head}
    positive = {x for x in supplied if not x.startswith("!")}
    if missing.literal.startswith("!"):
        positive.add(atom(missing.literal))
    assignment = [a if a in positive else "!" + a for a in sorted(inputs)]
    guarded = program(r, [m.literal for m in guard])
    before, after = replay(candidate, assignment), replay(guarded, assignment)
    if (before, after) != ("yes", "unknown"):
        raise Stop("unverified separating witness")
    return "flag", dict(literal=missing.literal, start=missing.start, end=missing.end,
                        assignment=assignment, candidate=before, guarded=after)


def evaluate(r, facts):
    r.check()
    found = mentions(r)
    candidate = program(r, r.body)
    parse_flag = rejected(candidate)
    cue_flag = bool({m.literal for m in found} - set(r.body) - {r.head})
    # Never condition the audit on the verdict of the supplied case.
    decision, witness = audit(r, found, candidate)
    return dict(parse="flag" if parse_flag else "clear", cue="flag" if cue_flag else "clear",
                audit=decision, witness=witness, actual=replay(candidate, facts))

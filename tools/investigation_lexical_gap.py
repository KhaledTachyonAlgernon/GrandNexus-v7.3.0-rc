"""Investigation 04. Stateless, read-only review of one supplied reading.

Only alignments evidenced in this quotation are used. A gap is a question
about a text interval, never a new symbol, a guessed meaning or a repair.
"""
import re

from investigation_guard import (
    BOUNDARY, LINK, TRIGGER, Reading, Stop, audit, mentions, program, replay,
)


FUNCTION_WORDS = frozenset(
    "a an the this that these those it its they their he she his her is are was were "
    "be been being has have had do does did will shall must can should to of by in on "
    "at for from with as and or if when whenever then provided providing both also "
    "which who whose such each any all every only".split()
)
WORD = re.compile(r"[A-Za-z]+")
CUT = re.compile(r"[.?!;:]")
BAD_SCOPE = re.compile(r"\b(?:or|either|nor|unless|except|otherwise|only if|might|maybe)\b", re.I)
NEGATIVE = re.compile(r"\b(?:no|never|not|without|neither)\b|n['’]t\b", re.I)
PIVOT = re.compile(r"\bthen\b|,(?!\s*(?:and|as well as|plus)\b)", re.I)


def limits(text, bounds, head, delimiter):
    lo, hi = bounds
    for sep in delimiter.finditer(text, lo, hi):
        if sep.end() <= head.start:
            lo = sep.end()
        elif sep.start() >= head.end:
            hi = sep.start()
            break
    return lo, hi


def surface(r, found):
    start = r.source.index(r.quote)
    text = list(" " * start + r.quote)
    for m in found:
        text[m.start:m.end] = "#" * (m.end - m.start)
    targets = [m for m in found if m.literal == r.head]
    return "".join(text), (start, len(text)), targets[0] if len(targets) == 1 else None


def content(text, lo, hi):
    return [w for w in WORD.finditer(text, lo, hi)
            if w.group().lower() not in FUNCTION_WORDS]


def unknown_baseline(r, masked, bounds, head):
    if head is None:
        return "review", None
    lo, hi = limits(r.source, bounds, head, CUT)
    runs = []
    for m in content(masked, lo, hi):
        if runs and r.source[runs[-1][-1].end():m.start()].isspace():
            runs[-1].append(m)
        else:
            runs.append([m])
    if not runs:
        return "clear", None
    best = min(runs, key=lambda group: (len(group), group[0].start()))
    return "review", {"start": best[0].start(), "end": best[-1].end()}


def groups(text, bounds, head):
    """Identify explicit conjunction slots. A second bare comma before
    the target could hide an unglossed list item. Do not truncate there.
    """
    lo, hi = limits(text, bounds, head, BOUNDARY)
    triggers = list(TRIGGER.finditer(text, lo, hi))
    if len(triggers) != 1 or BAD_SCOPE.search(text, lo, hi):
        return []
    trigger, = triggers
    front = trigger.end() <= head.start
    start, stop = trigger.end(), head.start if front else hi
    pivot = PIVOT.search(text, start, stop)
    if pivot:
        if front:
            tail = text[pivot.end():head.start]
            if "," in tail or "#" in tail:
                return []
        elif text[pivot.start()] == "," and LINK.search(text, pivot.end(), hi):
            return []
        stop = pivot.start()
    spans = []
    for joint in LINK.finditer(text, start, stop):
        spans.append((start, joint.start()))
        start = joint.end()
    spans.append((start, stop))
    return spans


def review(r, found, masked, bounds, head, old, proof):
    if head is None:
        return "abstain", None, "target_unmapped"
    parts = groups(masked, bounds, head)
    if not parts:
        return "abstain", None, "scope"
    mapped, gaps = [], []
    for lo, hi in parts:
        known = [m.literal for m in found if lo <= m.start and m.end <= hi]
        if len(known) > 1:
            return "abstain", None, "multiple_links"
        if known:
            if NEGATIVE.search(masked, lo, hi):
                return "abstain", None, "unresolved_polarity"
            mapped.append(known[0])
        else:
            if not content(masked, lo, hi):
                return "abstain", None, "empty_group"
            # Retain determiners and auxiliaries, which may be part of a gloss.
            while lo < hi and r.source[lo] in " \t\n\r,:":
                lo += 1
            while hi > lo and r.source[hi-1] in " \t\n\r,:":
                hi -= 1
            gaps.append((lo, hi))
    supplied, linked = set(r.body), set(mapped)
    if len(mapped) != len(linked):
        return "abstain", None, "duplicate"
    if not supplied <= linked:
        reason = "excess" if len(parts) > len(r.body) else "unmapped_body"
        return "abstain", None, reason
    if gaps:
        if len(gaps) == 1 and linked == supplied:
            lo, hi = gaps[0]
            if len(r.source[lo:hi].split()) <= 8:
                return "gap", dict(start=lo, end=hi), "unmapped_conjunct"
        return "abstain", None, "ambiguous_gap"
    if old == "flag" and linked == supplied | {proof["literal"]}:
        return "flag", proof, "verified"
    if linked == supplied and old == "clear":
        return "clear", None, "aligned"
    return "abstain", None, "disagreement"


def inspect_one(source, quote, lex, body, head):
    """Only these five fields reach the reader. No ID, level, facts or state."""
    r = Reading(source, quote, lex, tuple(body), head)
    r.check()
    found = mentions(r)
    view = surface(r, found)
    prog = program(r, r.body)
    old, proof = audit(r, found, prog)
    cue = "clear" if {m.literal for m in found} == {*body, head} else "review"
    unk, loc = unknown_baseline(r, *view)
    action, witness, reason = review(r, found, *view, old, proof)
    return dict(old=old, cue=cue, unk=unk, unk_span=loc, audit=action,
                witness=witness, reason=reason), prog


def evaluate(item):
    if set(item) != {"id", "source", "quote", "lex", "body", "head", "facts"}:
        raise Stop("schema")
    if not (isinstance(item["body"], list) and isinstance(item["facts"], list)
            and isinstance(item["lex"], dict)):
        raise Stop("bad type")
    result, prog = inspect_one(*(item[k] for k in ("source", "quote", "lex", "body", "head")))
    return dict(result, id=item["id"], actual=replay(prog, item["facts"]))

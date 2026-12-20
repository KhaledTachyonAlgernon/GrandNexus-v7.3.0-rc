"""Ask at most one question about a candidate rule, then replay it locally.

Default: stdin/stdout JSON lines. Start with {"item": ..., "policy": "targeted"}.
Only when query is non-null, send {"answer": "dry"}, "!dry", "context" or "?".
Offsets are half-open Unicode source indices. No examples or answers are stored.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from typing import Optional

from investigation_guard import Reading, Stop, atom, mentions, program, replay
from investigation_lexical_gap import content, inspect_one, surface


@dataclass(frozen=True)
class Span:
    start: int
    end: int

    def extract(self, source):
        return source[self.start:self.end]

    def overlaps(self, other):
        return self.start < other.end and other.start < self.end


def first_unmapped(r, gap):
    """First ungrounded content phrase in reading order, same question budget."""
    masked, (lo, hi), _ = surface(r, mentions(r))
    words = content(masked, lo, hi)
    if not words or words[0].start() >= gap.start:
        return gap
    first = words[0]
    end = first.end()
    for word in words[1:8]:
        if word.start() >= gap.start or not r.source[end:word.start()].isspace():
            break
        end = word.end()
    return Span(first.start(), end)


def decision(r, facts, body):
    return replay(program(r, body), facts)


def material(r, facts, initial):
    # A fresh unsupported antecedent disables exactly this one Horn rule.
    # This probe never enters a returned reading or the evidence.
    occupied = {atom(x) for x in (*facts, *r.body, r.head, *r.lex.values())}
    guard = "unobserved_probe"
    while guard in occupied:
        guard += "_"
    return decision(r, facts, (*r.body, guard)) != initial


class Clarification:
    """One dossier, no shared state. Only the rule may gain a condition."""

    def __init__(self, item, policy="targeted"):
        if policy not in ("targeted", "first"):
            raise Stop("unknown policy")
        if not isinstance(item["body"], (tuple, list)) or not isinstance(item["facts"], (tuple, list)):
            raise Stop("body and facts must be lists")
        self.rule = r = Reading(item["source"], item["quote"], dict(item["lex"]),
                                tuple(item["body"]), item["head"])
        self.facts = tuple(item["facts"])
        check, prog = inspect_one(r.source, r.quote, r.lex, r.body, r.head)
        self.before = replay(prog, self.facts)
        self.after: Optional[str] = None
        self.updated_body = r.body
        self.span: Optional[Span] = None
        self.gap: Optional[Span] = None
        self.reason = check["reason"]
        if not material(r, self.facts, self.before):
            self.reason = "independent"
            self.after = self.before
        elif check["audit"] == "clear":
            self.after = self.before
        elif check["audit"] != "gap":
            # A conflicting translation or ambiguous scope isn't resolved by
            # asking the user to confirm an arbitrarily selected word.
            self.after = "review"
        else:
            self.gap = Span(**check["witness"])
            self.span = self.gap if policy == "targeted" else first_unmapped(r, self.gap)

    def start(self):
        query = None
        if self.span and self.after is None:
            query = dict(start=self.span.start, end=self.span.end,
                         text=self.span.extract(self.rule.source))
        return {"before": self.before, "query": query, "after": self.after}

    def answer(self, value):
        if self.span is None or self.after is not None:
            raise Stop("no pending clarification")
        # Even an uncertain or invalid reply consumes the single opportunity.
        self.after, self.reason = "review", "uncertain"
        r = self.rule
        if not isinstance(value, str) or value == "?":
            return self.after
        if not self.span.overlaps(self.gap):
            self.reason = "unresolved"
            return self.after
        if value == "context":
            self.after, self.reason = self.before, "context"
            return self.after
        if (not re.fullmatch(r"!?[a-z][a-z0-9_]*", value) or atom(value) == r.head
                or any(atom(x) == atom(value) for x in r.body)):
            self.reason = "invalid"
            return self.after
        amended = (*r.body, value)
        self.after = decision(r, self.facts, amended)
        self.updated_body = amended
        self.reason = "added"
        return self.after


def converse(messages):
    pending = None
    for line in messages:
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise Stop("bad message")
            if "item" in request and pending is None and "answer" not in request:
                current = Clarification(request["item"], request.get("policy", "targeted"))
                result = current.start()
                if result["query"] is not None:
                    pending = current
            elif pending is not None and set(request) == {"answer"}:
                result = {"after": pending.answer(request["answer"])}
                pending = None
            else:
                raise Stop("unexpected message")
        except (ValueError, KeyError, TypeError, AttributeError, Stop):
            pending = None
            result = {"error": "invalid_input_or_state", "after": "review"}
        yield result


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8-sig")
    sys.stdout.reconfigure(encoding="utf-8")
    for result in converse(sys.stdin):
        print(json.dumps(result, ensure_ascii=False), flush=True)

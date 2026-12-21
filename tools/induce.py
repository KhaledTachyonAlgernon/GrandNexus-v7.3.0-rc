"""Induce two-predicate English constructions from confirmed paraphrases (335).

Run with no arguments for a public demonstration. Training consumes only surface
strings and controlled restatements. Each query is independent. A source must
contain two different predicate words, once each, but their identities, offsets,
direction and signs are hidden at prediction time. No lexicon or target frame.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from difflib import SequenceMatcher
from functools import lru_cache
import hashlib
from itertools import combinations
import json
from pathlib import Path
import re
import sys


def words(text):
    if not isinstance(text, str) or not re.fullmatch(r"[A-Za-z, ]{1,1000}\.?", text.strip()):
        raise ValueError("invalid source")
    tokens = tuple(re.findall("[a-z]+|,", text.lower()))
    if not 3 <= len(tokens) <= 48:
        raise ValueError("invalid token count")
    return tokens


def align(row):
    """Use the restatement only while teaching. Keep the two roles in text order."""
    if not isinstance(row, dict) or set(row) != {"source", "confirmed"}:
        raise ValueError("expected a source and a confirmation")
    tokens = words(row["source"])
    match = re.fullmatch(
        r"if someone is (not )?([a-z]+) then they are (not )?([a-z]+)\.?",
        " ".join(row["confirmed"].lower().split()),
    )
    if not match:
        raise ValueError("bad confirmation")
    neg_a, a, neg_b, b = match.groups()
    if a == b or tokens.count(a) != 1 or tokens.count(b) != 1:
        raise ValueError("no unique alignment")
    ia, ib = tokens.index(a), tokens.index(b)
    if abs(ia - ib) < 2:
        raise ValueError("predicates need a separator")
    op = (ia > ib, bool(neg_a), bool(neg_b))
    return tokens, min(ia, ib), max(ia, ib), op


def segments(tokens, i, j):
    return tokens[:i], tokens[i + 1:j], tokens[j + 1:]


def boundaries(tokens):
    unique = {w for w in set(tokens) if w != "," and tokens.count(w) == 1}
    for i, x in enumerate(tokens):
        if x in unique:
            for j in range(i + 2, len(tokens)):
                if tokens[j] in unique:
                    yield i, j


def controls(lessons, tokens):
    """T memorizes templates. F takes the product of the three inventories per op."""
    exact = defaultdict(set)
    pools = defaultdict(lambda: (set(), set(), set()))
    for train, i, j, op in lessons:
        parts = segments(train, i, j)
        exact[parts].add(op)
        for pool, part in zip(pools[op], parts):
            pool.add(part)
    literal, free = set(), set()
    for i, j in boundaries(tokens):
        parts = segments(tokens, i, j)
        literal.update((i, j, op) for op in exact.get(parts, ()))
        for op, inventory in pools.items():
            if all(part in pool for part, pool in zip(parts, inventory)):
                free.add((i, j, op))
    return literal, free


# Adapted from Claude Code's role-anchored alignment and single-slot swaps.
# We require a witnessed third corner. Shared anchor length alone is unsafe.
# Use token tuples throughout, so matching never has to guess a wildcard split.
@lru_cache(maxsize=1024)
def _changes(a, b):
    """Align in three regions. Each change is an edit in a's coordinates."""
    edits = []
    for region, (x, y) in enumerate(zip(a, b)):
        match = SequenceMatcher(None, x, y, autojunk=False)
        for tag, start, stop, lo, hi in match.get_opcodes():
            if tag != "equal":
                edits.append((region, start, stop, y[lo:hi]))
    return tuple(edits)


def _compatible(u, v):
    """The role boundary or a retained token must separate the changes."""
    return all(r != s or end < left or right < start
               for r, start, end, _ in u for s, left, right, _ in v)


def _realize(base, edits):
    out = [list(part) for part in base]
    for region, start, end, value in sorted(edits, reverse=True):
        out[region][start:end] = value
    return tuple(tuple(part) for part in out)


@lru_cache(maxsize=8)
def _induce(lessons):
    """Preserve all proposed readings, including rival readings and witnesses."""
    observed = defaultdict(lambda: defaultdict(set))
    for n, (train, i, j, op) in enumerate(lessons, start=1):
        observed[segments(train, i, j)][op].add(n)
    learned = defaultdict(lambda: defaultdict(set))
    for frame, readings in observed.items():
        for op, refs in readings.items():
            learned[frame][op].update(refs)

    # Veto a substitution that changes meaning in another observed context.
    unsafe = set()
    for a, b in combinations(observed, 2):
        changed = [r for r in range(3) if a[r] != b[r]]
        if len(changed) == 1 and set(observed[a]) != set(observed[b]):
            r = changed[0]
            unsafe.update(((r, a[r], b[r]), (r, b[r], a[r])))

    # A -> B and A -> C are both neutral under the confirmed interpretation.
    # Combine only local changes, never feed inferred contexts back as lessons.
    for base, readings in observed.items():
        if len(readings) != 1:
            continue
        op = next(iter(readings))
        neighbors = []
        for other, labels in observed.items():
            if other == base or len(labels) != 1 or op not in labels:
                continue
            edits = _changes(base, other)
            if len({e[0] for e in edits}) == 1:
                r = edits[0][0]
                if (r, base[r], other[r]) not in unsafe:
                    neighbors.append((edits, other))
        for (u, a), (v, b) in combinations(neighbors, 2):
            if not _compatible(u, v):
                continue
            new = _realize(base, u + v)
            if new in observed or not new[1]:
                continue
            learned[new][op].update(readings[op] | observed[a][op] | observed[b][op])
    return {f: {op: tuple(sorted(refs)) for op, refs in readings.items()}
            for f, readings in learned.items()}


def propose(lessons, tokens):
    """Neither target roles nor a frame ID are available here."""
    learned = _induce(tuple(lessons))
    return {(i, j, op) for i, j in boundaries(tokens)
            for op in learned.get(segments(tokens, i, j), {})}


def render(tokens, proposal):
    i, j, (reverse, neg_a, neg_b) = proposal
    a, b = (tokens[j], tokens[i]) if reverse else (tokens[i], tokens[j])
    return {"subject": "*", "if": [("not " if neg_a else "") + a],
            "then": [("not " if neg_b else "") + b]}


def consensus(tokens, candidates):
    """Conservative: even two different spans with the same operator veto."""
    return render(tokens, next(iter(candidates))) if len(candidates) == 1 else None


def predict(lessons, source, explain=False):
    tokens = words(source)
    literal, free = controls(lessons, tokens)
    candidates = propose(lessons, tokens)
    arms = {"Z": propose((), tokens), "T": literal, "F": free, "L": candidates}
    result = {k: consensus(tokens, v) for k, v in arms.items()}
    if explain:
        learned = _induce(tuple(lessons))
        result["candidates"] = [
            {"positions": [i, j], "rule": render(tokens, (i, j, op)),
             "lessons": learned[segments(tokens, i, j)][op]}
            for i, j, op in sorted(candidates)
        ]
    return result


def load_lessons(data):
    lines = data.decode("utf-8-sig").splitlines()
    if not 1 <= len(lines) <= 64:
        raise ValueError("use 1 to 64 lessons")
    result = []
    for line_no, line in enumerate(lines, start=1):
        try:
            result.append(align(json.loads(line)))
        except (ValueError, TypeError, RecursionError, AttributeError):
            raise ValueError(f"invalid lesson at line {line_no}") from None
    return tuple(result)


def demo():
    """Public development examples only. No study material is bundled."""
    teaching = [
        {"source": "Everyone who is swift is also quiet.",
         "confirmed": "If someone is swift then they are quiet."},
        {"source": "Anyone who is patient is also kind.",
         "confirmed": "If someone is patient then they are kind."},
        {"source": "Everyone who is calm is invariably careful.",
         "confirmed": "If someone is calm then they are careful."},
    ]
    lessons = tuple(map(align, teaching))
    print(json.dumps({"teaching": teaching}, indent=2))
    for source in ("Anyone who is alert is invariably ready.",
                   "Anyone who is alert is rarely ready."):
        print(json.dumps({"source": source, **predict(lessons, source, True)}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lessons", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--jsonl", action="store_true")
    parser.add_argument("--explain", action="store_true", help="show L candidate positions and teaching rows")
    args = parser.parse_args()
    if not (args.dry_run or args.jsonl or args.lessons or args.explain):
        return demo()
    if not args.lessons or not (args.dry_run or args.jsonl) or (args.explain and not args.jsonl):
        parser.error("use --lessons with --dry-run or --jsonl [--explain]")
    data = args.lessons.read_bytes()
    try:
        lessons = load_lessons(data)
    except ValueError as exc:
        parser.error(str(exc))
    if args.dry_run:
        code = Path(__file__).read_bytes().replace(b"\r\n", b"\n")
        print(json.dumps({"code_sha256_lf": hashlib.sha256(code).hexdigest(),
                          "lessons_sha256": hashlib.sha256(data).hexdigest(),
                          "count": len(lessons)}))
        return
    sys.stdin.reconfigure(encoding="utf-8-sig")
    sys.stdout.reconfigure(encoding="utf-8")
    for n, line in enumerate(sys.stdin, start=1):
        try:
            item = json.loads(line)
            if not isinstance(item, dict) or set(item) != {"source"}:
                raise ValueError("source only")
            output = predict(lessons, item["source"], args.explain)
        except (ValueError, TypeError, RecursionError):
            parser.error(f"invalid input at line {n}")
        print(json.dumps(output), flush=True)


if __name__ == "__main__":
    main()

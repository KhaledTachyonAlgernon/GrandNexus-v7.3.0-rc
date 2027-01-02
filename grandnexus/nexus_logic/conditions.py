"""Conditional answers: "unknown; yes if <background lines>" (logbook 378).

The firm answer uses the text only. When it is a finished "unknown" and the program carries background lines ("*"),
this module names the smallest groups of those lines that settle the question. It only reruns the unchanged engine on
subsets of the lines; it never changes the firm answer and never adds a statement.

Never shown: a group that contradicts the text (or itself), a group resting on a search stopped by a limit, and a group
that settles the question without the text (it would only restate the answer).
"Needed" means needed by the engine: where the engine abstains although the truth is settled, a named line can be more than
logic requires. Without it, GrandNexus itself would answer "unknown".
Known limit: the parser does not mark "* same(a, b)." and "* let ..." as background, so they already count as text.
"""
from __future__ import annotations

import re
from dataclasses import replace
from itertools import combinations
from typing import Any, Dict, FrozenSet, List, Optional

from .core import CONTRADICTORY, NO, UNKNOWN, YES, Atom, Lit, Program, Verdict, cnf, decide, is_var, subst_lit

MAX_RUNS = 64      # engine runs of the search by size; the line-by-line fallback and the final checks add a few per line
MAX_GROUPS = 5000  # groups looked at, skipped ones included (they cost no run but their number doubles with each line)
CONFLICT = " (careful: all the background lines together contradict the text)"
MAX_SHOWN = 2      # groups written in the text for each side; "sets" always holds them all

# Notes of an "unknown" whose search was finished: no note (the engine names a limit whenever it meets one, entry 370), or
# one of these. Any other note is read as a limit: nothing is shown from it.
_FINISHED = re.compile(r"|no instance derivable|universal question: no counterexample, no derivation"
                       r"|disjunction: \d+ branches disagree \([^)]*\)")


def finished_unknown(v: Verdict) -> bool:
    return v.answer == UNKNOWN and _FINISHED.fullmatch(v.note or "") is not None


def background_lines(prog: Program) -> Dict[str, str]:
    """{statement id: statement} for the lines marked "*", in program order."""
    out = {sid: str(lit) for lit, sid, kn in prog.facts if kn}
    out.update({sid: " | ".join(map(str, lits)) for lits, sid, kn in prog.disjunctions if kn})
    for r in prog.rules + prog.drules:
        if r.knowledge:
            heads = [r.head] if hasattr(r, "head") else r.heads
            out[r.sid] = " & ".join(map(str, r.body)) + " => " + " | ".join(map(str, heads))
    return dict(sorted(out.items(), key=lambda kv: int(kv[0][1:])))


def restrict(prog: Program, keep: FrozenSet[str], text: bool = True) -> Program:
    """The program with only the background lines in `keep`; text=False drops the statements of the text as well."""
    def ok(sid: str, kn: bool) -> bool:
        return sid in keep if kn else text
    return replace(prog, facts=[f for f in prog.facts if ok(f[1], f[2])],
                   disjunctions=[d for d in prog.disjunctions if ok(d[1], d[2])],
                   rules=[r for r in prog.rules if ok(r.sid, r.knowledge)],
                   drules=[r for r in prog.drules if ok(r.sid, r.knowledge)])


_NAMES = "names_kept_by_conditions"


def keep_names(prog: Program, names_of: Program) -> Program:
    """The program plus one inert fact per individual named anywhere in `names_of` (same, let and question included).
    The engine merges "typical_x" with x, and looks for models, over the names it meets in the statements: without this,
    dropping a line, or naming someone only in same(), could change who is who and hide a contradiction."""
    lits = [f[0] for f in names_of.facts] + [l for d in names_of.disjunctions for l in d[0]]
    for r in names_of.rules + names_of.drules + names_of.universal_questions:
        lits += r.body + ((r.head,) if hasattr(r, "head") else r.heads)
    for q in names_of.questions:
        if q and q[0] == "formula":
            lits += [l for c in cnf(q[1]) for l in c]
        elif q and isinstance(q[0], Lit):
            lits += q
    names = [t for l in lits if not (l.atom.pred == "prop" and len(l.atom.args) == 1) for t in l.atom.args if not is_var(t)]
    names += [t for pair in names_of.sames for t in pair] + list(names_of.lets)
    return replace(prog, facts=prog.facts + [(Lit(Atom(_NAMES, (t,))), f"name{i}", False)
                                             for i, t in enumerate(dict.fromkeys(names))])


def _settle(prog: Program, **kw) -> Verdict:
    """decide(), but for an open question ("who", "how many") only the values that hold in EVERY branch of a case split:
    the engine returns the values of one branch."""
    v = decide(prog, use_knowledge=True, **kw)
    if v.answer != YES or not v.bindings or not (prog.disjunctions or prog.drules):
        return v
    if len(v.bindings) > MAX_RUNS:
        return Verdict(UNKNOWN, note="too many values to confirm")
    kept = []
    for b in v.bindings:
        w = decide(replace(prog, questions=[tuple(subst_lit(l, b) for l in prog.questions[0])]), use_knowledge=True, **kw)
        if w.answer == YES:
            kept.append(b)
        elif w.answer == UNKNOWN and not finished_unknown(w):
            return w
    return replace(v, bindings=kept) if kept else Verdict(UNKNOWN)


def conditional_answer(prog: Program, strict: Optional[Verdict] = None, full: Optional[Verdict] = None,
                       max_runs: int = MAX_RUNS, **kw) -> Optional[Dict[str, Any]]:
    """None when there is nothing to say, else {"text", "sets", "conflict", "complete", "runs"}.
    sets: [{"answer": "yes"|"no", "short", "lines", "sids"}], each one enough, none of its lines superfluous.
    conflict=True: all the background lines together contradict the text. complete=False: the search was cut, other groups may exist."""
    lines = background_lines(prog)
    if not lines or not prog.questions:
        return None
    strict = strict or decide(prog, use_knowledge=False, **kw)
    if not finished_unknown(strict) or full is not None and finished_unknown(full):
        return None                              # more premises never lose a conclusion: no subset can settle it
    everything = frozenset(lines)
    seen: Dict[FrozenSet[str], Verdict] = {}
    runs = 0

    def ask(group: FrozenSet[str]) -> Verdict:
        nonlocal runs
        if group not in seen:
            runs += 1
            seen[group] = _settle(keep_names(restrict(prog, group), prog), **kw)
        return seen[group]

    if not finished_unknown(ask(frozenset())) or finished_unknown(ask(everything)):
        return None
    settled: List[FrozenSet[str]] = []
    closed: List[FrozenSet[str]] = []            # no larger group is of interest: already enough, or contradictory
    complete = True

    def minimal(group: FrozenSet[str]) -> bool:
        return all(finished_unknown(ask(group - {s})) for s in group)

    def groups():                                # by size; a line already closed alone is not combined again
        for n in range(1, len(lines) + 1):
            yield from map(frozenset, combinations([s for s in lines if frozenset([s]) not in closed], n))

    for i, group in enumerate(groups()):
        skip = any(c <= group for c in closed)
        if skip and i < MAX_GROUPS:
            continue
        if skip or runs >= max_runs:
            complete = False
            break
        v = ask(group)
        if v.answer == UNKNOWN:
            complete = complete and finished_unknown(v)
            continue
        closed.append(group)
        if v.answer in (YES, NO):
            if minimal(group):
                settled.append(group)
            else:                                # a smaller group was stopped by a limit: "none is superfluous" unproved
                complete = False
    if not complete and not settled and ask(everything).answer in (YES, NO):
        group = everything                       # many lines: drop them one by one instead
        for s in lines:
            if ask(group - {s}).answer == ask(everything).answer:
                group -= {s}
        if minimal(group):
            settled.append(group)
    sets = []
    for g in settled:
        alone = _settle(keep_names(restrict(prog, g, text=False), prog), **kw)
        if finished_unknown(alone):
            sets.append({"answer": seen[g].answer, "short": seen[g].short(), "lines": [lines[s] for s in lines if s in g],
                         "sids": [s for s in lines if s in g]})
        elif alone.answer == UNKNOWN:            # stopped by a limit: the lines may settle the question without the text
            complete = False
    if not sets:
        return None
    conflict = any(v.answer == CONTRADICTORY for v in seen.values())     # a part contradicts the text, so the whole does
    return {"text": render(sets) + (CONFLICT if conflict else ""), "sets": sets, "conflict": conflict,
            "complete": complete, "runs": runs}


def render(sets: List[Dict[str, Any]]) -> str:
    parts = []
    for side in (YES, NO):
        mine = [s for s in sets if s["answer"] == side]
        parts += [f"{s['short']} if " + " AND ".join(f"[{l}]" for l in s["lines"]) for s in mine[:MAX_SHOWN]]
        if len(mine) > MAX_SHOWN:
            parts.append(f"{len(mine) - MAX_SHOWN} more way(s) to {side}")
    return "unknown; " + "; ".join(parts)

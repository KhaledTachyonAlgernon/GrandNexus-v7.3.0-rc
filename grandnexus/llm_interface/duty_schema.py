"""
Duty schema for the anchored translator (EXPERIMENTAL, off by default: Translator(duties=True)).
Five fixed predicates for what a text requires, forbids or permits (required, forbidden, allowed, done, breach), and
ten common clauses that let the reference engine conclude a breach. The instruction (SCHEMA) and the clauses are, word
for word, those of the obligation trial of 2027-01-01 (20 sentences, 32 cases, kept outside the repository).

The clauses are added only to a program that already uses the vocabulary: any other program reaches the engine
unchanged. `done` alone does not count: no clause can fire without required, forbidden, allowed or breach.
translate() returns the reading as written; answer() and reflect_correction() add the clauses before they decide. A
caller that decides by itself (living memory, tools/bench_contract.py) gets no clause: there a breach stays "unknown"
and nothing general is stored in memory.
"""
from __future__ import annotations

from grandnexus.nexus_logic import Program, parse

DUTY_VERSION = "duties-1"
VOCABULARY = frozenset({"required", "forbidden", "allowed", "breach"})
SCHEMA = '''11. Duties, prohibitions and permissions. A rule says what should or may happen, never what happened. Use these five
   predicates, with these names and no other, for everything a text requires, forbids or permits:
   required(W, A)   W must do A, or must be in the state A       forbidden(W, A)  W must not do A
   allowed(W, A)    W may do A                                   done(W, A)       W did A, or is in the state A
   breach(W, A)     W breaks the rule about A
   W is the person or thing the rule binds; A is one constant naming the act or state, in positive form. When it matters
   to whom or to what the act is done, add it as a third argument, in all five alike: required(W, A, O), done(W, A, O).
   - Write a rule for its whole category: "Members must sign the register" -> member(V) => required(V, sign_register).
     never member(V) => sign_register(V), nor must_sign_register(V).
   - "Members must not smoke" / "may not smoke" -> member(V) => forbidden(V, smoke).
     "Members may bring a guest" -> member(V) => allowed(V, bring_guest).
   - done(...) comes only from what the text says happened or is the case, never from a rule:
     "Ana signed the register" -> done(ana, sign_register).
     "Ana did not sign the register" -> not done(ana, sign_register).
     If the text does not say whether it happened, write nothing about it.
   - When a name of act is already in use, take exactly that name.
   - Questions: "must Ana sign?" -> ? required(ana, sign_register).   "may she?" -> ? allowed(...).
     "did she?" -> ? done(...).   "has she broken the rule?" -> ? breach(ana, sign_register).
   - Never write rules about breach: the engine already has them.
   Ordinary facts, definitions and conditions keep their own predicates.

'''
CLAUSES = [c.replace("$", o) for o in ("", ", O") for c in (
    "required(W, A$) & not done(W, A$) => breach(W, A$).", "required(W, A$) & done(W, A$) => not breach(W, A$).",
    "forbidden(W, A$) & done(W, A$) => breach(W, A$).", "forbidden(W, A$) & not done(W, A$) => not breach(W, A$).",
    "forbidden(W, A$) => not allowed(W, A$).")]


def with_duties(system: str) -> str:
    """The translator's system prompt with convention 11 placed just before its OUTPUT section."""
    if system.count("\nOUTPUT\n") != 1:
        raise ValueError("the system prompt must have exactly one OUTPUT section")
    return system.replace("\nOUTPUT\n", "\n" + SCHEMA.rstrip() + "\n\nOUTPUT\n")


def _literals(prog: Program):
    """Every literal of a program, question included."""
    def formula(f):
        if isinstance(f, tuple):
            for x in f[1:]:
                yield from formula(x)
        else:
            yield f
    for lit, _, _ in prog.facts:
        yield lit
    for lits, _, _ in prog.disjunctions:
        yield from lits
    for r in list(prog.rules) + list(prog.universal_questions):
        yield from r.body
        yield r.head
    for r in prog.drules:
        yield from r.body
        yield from r.heads
    for q in prog.questions:
        if q and q[0] == "formula":
            yield from formula(q[1])
        elif q:
            yield from (x for x in q if hasattr(x, "atom"))


def uses_vocabulary(prog: Program) -> bool:
    return any(lit.atom.pred in VOCABULARY for lit in _literals(prog))


def add_clauses(prog: Program) -> bool:
    """Adds the common clauses in place when the program uses the vocabulary; returns whether it did. Their ids
    continue the program's own (s<n>); they carry no anchor, since no sentence of the text states them."""
    if not uses_vocabulary(prog):
        return False
    used = [sid for _, sid, _ in prog.facts + prog.disjunctions] + [r.sid for r in prog.rules + prog.drules]
    n = max((int(s[1:]) for s in used), default=0)
    for i, clause in enumerate(CLAUSES, 1):
        rule = parse(clause).rules[0]
        prog.rules.append(type(rule)(rule.body, rule.head, f"s{n + i}", rule.knowledge, rule.derived))
    return True

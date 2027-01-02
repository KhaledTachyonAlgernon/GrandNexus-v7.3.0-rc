"""Premises that are contradictory only through rules with a negated condition (logbook 376). 0 API call.
Each contradiction must also follow from the cited statements alone; the consistent neighbours keep their answer."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from grandnexus.nexus_logic import core  # noqa: E402

R = "r(X) => not r(X).\nnot r(X) => r(X).\n"
H = "flag(k).\nnot p(X) => q(X).\nnot p(X) => not q(X).\np(a) => r(a).\n"
MANY = "\n".join(f"person(n{i})." for i in range(300)) + "\n"
CASES = {                                                       # program: (strict, with knowledge)
    "G, two names in prop()": ("same(a, b).\nprop(a) => not prop(a).\nnot prop(a) => prop(b).\n? prop(a).", "contradictory", "contradictory"),
    "same without the loop": ("same(a, b).\nnot prop(a) => prop(b).\n? prop(a).", "yes", "yes"),
    "two let names, one value": ("let u = 3.\nlet v = 3.\nprop(u) => not prop(u).\nnot prop(u) => prop(v).\nflag(k).\n? flag(k).",
                                 "contradictory", "contradictory"),
    "two let names, two values": ("let u = 3.\nlet v = 4.\nprop(u) => not prop(u).\nnot prop(u) => prop(v).\nflag(k).\n? flag(k).", "yes", "yes"),
    "same with a let name": ("let u = 3.\nsame(a, u).\np(a).\nnot p(u).\nflag(k).\n? flag(k).", "contradictory", "contradictory"),
    "same with a let name, question": ("let u = 3.\nsame(a, u).\np(a).\n? p(u).", "yes", "yes"),
    "typical_ only in a disjunction": ("q(typical_a) | q(typical_a).\nnot q(a).\nflag(k).\n? flag(k).", "contradictory", "contradictory"),
    "typical_ only in a formula": ("q(a).\n? q(typical_a) | q(typical_a).", "yes", "yes"),
    "two opposite rules": ("aa => not aa.\nnot aa => aa.\nfact(k).\n? fact(k).", "contradictory", "contradictory"),
    "one rule only": ("not aa => aa.\nfact(k).\n? fact(k).", "yes", "yes"),
    "G, other predicate": ("p(X) => not p(X).\n" + R + "? p(k).", "contradictory", "contradictory"),
    "G, other predicate, negated": ("p(X) => not p(X).\n" + R + "? not p(k).", "contradictory", "contradictory"),
    "G, universal question": ("p(X) => not p(X).\n" + R + "mark(k).\n? mark(X) => p(X).", "contradictory", "contradictory"),
    "G, constant seen in another rule (H)": (H + "p(a) => not r(a).\n? flag(k).", "contradictory", "contradictory"),
    "G, H without the last rule": (H + "? flag(k).", "yes", "yes"),
    "behind a disjunction": ("aa | bb.\naa => cc.\nbb => cc.\n" + R + "? cc.", "contradictory", "contradictory"),
    "starred statement needed": ("* r(k).\nr(X) & not p(X) => q(X).\np(X) => c(X).\np(X) => not c(X).\nq(X) => c(X).\n"
                                 "q(X) => not c(X).\nfact(k).\n? fact(k).", "yes", "contradictory"),
    "300 people, one choice each": (MANY + "person(X) & not day(X) => night(X).\nday(X) => not night(X).\n"
                                    "night(X) => shift(X).\nperson(X) & not shift(X) => day(X).\nnot shift(X) => not night(X).\n"
                                    "? person(n7).", "yes", "yes"),
    "300 people, one impossible": (MANY + "person(X) & not day(X) => night(X).\nday(n7) => aa.\nday(n7) => not aa.\n"
                                   "night(n7) => bb.\nnight(n7) => not bb.\nnot day(X) => not person(X) | night(X).\n? person(n8).",
                                   "contradictory", "contradictory"),
}
bad = []
for name, (text, *expected) in CASES.items():
    prog = core.parse(text)
    assert not prog.rejections, prog.rejections
    for wide, want in zip((False, True), expected):
        v = core.decide(prog, use_knowledge=wide)
        if v.answer != want:
            bad.append(f"{name}: {v.answer} ({v.note}), expected {want}, knowledge={wide}")
        elif want == "contradictory" and v.used:
            ids = [s for group in (prog.facts, prog.disjunctions) for _, s, _ in group] + [r.sid for r in prog.rules + prog.drules]
            only = core.parse(text)
            only.facts = [f for f in only.facts if f[1] in v.used]
            only.disjunctions = [d for d in only.disjunctions if d[1] in v.used]
            only.rules = [r for r in only.rules if r.sid in v.used]
            only.drules = [r for r in only.drules if r.sid in v.used]
            if not set(v.used) <= set(ids) or core.decide(only, use_knowledge=wide).answer != want:
                bad.append(f"{name}: the cited statements {v.used} do not give the contradiction alone")
            if name.startswith("starred") and not v.depends_on_knowledge:
                bad.append(f"{name}: the dependence on knowledge is not reported")
for b in bad:
    print("  ", b)
print(f"{'FAIL' if bad else 'PASS'} model of the premises: {len(CASES)} programs, {len(bad)} wrong")
sys.exit(bool(bad))

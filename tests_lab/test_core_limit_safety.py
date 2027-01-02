"""Resource limits of the reference engine: an unfinished search never yields yes / no / contradictory. 0 API call.
Each case compares a limited run with the same engine given ample room; the limits are sweeps, so most runs overflow."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from grandnexus.nexus_logic import core  # noqa: E402

CASES = {
    "overflowing branch": ("left | right.\nleft => k1.\nleft => k2.\nright => claim.\n? claim.", "unknown"),
    "overflowing branch, negative": ("left | right.\nleft => k1.\nleft => k2.\nright => not claim.\n? claim.", "unknown"),
    "formula or": ("? aa | bb.", "unknown"),
    "formula and": ("? aa & bb.", "unknown"),
    "conflict hidden behind a split": ("claim.\nleft | right.\nleft => k1.\nk1 => not left.\nright => m1.\nm1 => not right.\n"
                                       "? claim & claim.", "contradictory"),
    "universal with an impossible condition": ("p(X) => q(X).\np(X) => r(X).\nr(X) => s(X).\ns(X) => not p(X).\n"
                                               "? p(X) => q(X).", "unknown"),
    "refuted disjunction, universal question": ("aa | bb.\nnot aa.\nnot bb.\n? p(X) => q(X).", "contradictory"),
    "f and not f both refuted": ("aa => bb.\naa => not bb.\nnot aa => cc.\nnot aa => not cc.\n? aa | aa.", "contradictory"),
    "universal, variables differing by case": ("p(real, other).\nq(real, other) => bad.\nq(real, other) => not bad.\n"
                                               "p(T, T) => q(T, T).\n? p(Id, ID) => q(Id, ID).", "no"),
    "universal, diagonal rule only": ("p(T, T) => q(T, T).\n? p(Id, ID) => q(Id, ID).", "unknown"),
    "universal, constant named fresh_x": ("q(fresh_x).\np(real).\nq(real) => bad.\nq(real) => not bad.\n"
                                          "? p(X) => q(X).", "no"),
    "universal, typical_ alias of the witness": ("mark(fresh_x).\nq(typical_fresh_x_1).\n? p(X) => q(X).", "unknown"),
    "universal, truly general": ("q(fresh_x).\np(X) => q(X).\n? p(X) => q(X).", "yes"),
    "first trial stopped, second finished (Codex G)": ("p(X) => more.\np(X) => a.\np(X) => not a.\nnot p(X) => b.\n"
                                                      "not p(X) => not b.\n? p(k).", "contradictory"),
    "same, consistent premises": ("p(X) => more.\np(X) => a.\np(X) => other.\nnot p(X) => b.\nnot p(X) => not b.\n"
                                  "? p(k).", "yes"),
    "goal-directed step without room": ("likes(X, Y) => happy(X).\nnot happy(john).\n? likes(john, mary).", "no"),
    "limit inside one branch, universal question": ("left | right.\nleft => m1.\nright => m2.\nright => m3.\n"
                                                    "p(X) & right => q(X).\np(X) & left => q(X).\n? p(X) => q(X).", "yes"),
    "valid yes in every branch": ("left | right.\nleft => claim.\nright => claim.\n? claim.", "yes"),
}
bad, limited = [], 0
for name, (text, expected) in CASES.items():
    prog = core.parse(text)
    assert not prog.rejections, prog.rejections
    full = core.decide(prog).answer
    if full != expected:
        bad.append(f"{name}: {full}, expected {expected}")
    for cap in range(0, 12):
        v = core.decide(prog, max_facts=cap)
        limited += "fact limit" in v.note
        if v.answer not in ("unknown", full):
            bad.append(f"{name}: {v.answer} at max_facts={cap}, {full} without the limit")
        if v.answer == "unknown" != full and "fact limit" not in v.note:
            bad.append(f"{name}: unknown at max_facts={cap} does not name the limit ({v.note!r})")
    for branches in (0, 1, 2, 3):
        old, core.MAX_BRANCHES = core.MAX_BRANCHES, branches
        try:
            v = core.decide(prog)
        finally:
            core.MAX_BRANCHES = old
        if v.answer not in ("unknown", full):
            bad.append(f"{name}: {v.answer} at MAX_BRANCHES={branches}, {full} without the limit")
if limited < 30:
    bad.append(f"only {limited} runs reached the fact limit: the sweep proves nothing")
for b in bad:
    print("  ", b)
print(f"{'FAIL' if bad else 'PASS'} resource limits: {len(CASES)} cases, {limited} runs stopped by the fact limit, {len(bad)} wrong")
sys.exit(bool(bad))

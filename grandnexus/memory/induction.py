"""
Induction of untold general statements from told cases (logbook 142, track H). Core module, kept apart from the strict
channel: a hypothesis is never given to the reference engine and never changes a strict verdict.

A case is a person with the kinds it is told ("X is a swimmer.") and the qualities it is told with their polarity
("X is calm." / "X is not calm."). For each (kind r, quality a):
    support  = people told r and told a          counter = people told r and told "not a"
"Every r is a" is a hypothesis when support >= MIN_CASES, support > counter and the Wilson lower bound at 95% of
support / (support + counter) >= T; "No r is a" the same with the roles of support and counter exchanged.
A conjecture on a person Z for quality a: the polarity of the hypotheses on a for the kinds Z is told, when they agree.
"""
from __future__ import annotations

import math
from collections import defaultdict

MIN_CASES = 3
Z95 = 1.959963984540054


def wilson_lower(k: int, n: int, z: float = Z95) -> float:
    if n == 0:
        return 0.0
    p = k / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


def induce(cases: dict, threshold: float, min_cases: int = MIN_CASES) -> list:
    """cases: person -> (set of kinds, {quality: True / False}). Returns hypotheses
    [{"kind", "quality", "polarity" (True: every, False: no), "support", "counter", "people", "score"}], sorted."""
    pos, neg = defaultdict(list), defaultdict(list)
    for person, (kinds, quals) in cases.items():
        for r in kinds:
            for a, v in quals.items():
                if a in kinds:
                    continue
                (pos if v else neg)[(r, a)].append(person)
    out = []
    for key in set(pos) | set(neg):
        for pol, yes, no in ((True, pos[key], neg[key]), (False, neg[key], pos[key])):
            s, c = len(yes), len(no)
            score = wilson_lower(s, s + c)
            if s >= min_cases and s > c and score >= threshold:
                out.append({"kind": key[0], "quality": key[1], "polarity": pol, "support": s, "counter": c,
                            "people": sorted(yes), "counter_people": sorted(no), "score": round(score, 4)})
    out.sort(key=lambda h: (-h["score"], h["kind"], h["quality"]))
    return out


def conjecture(hyps: list, kinds: set, quality: str):
    """(polarity, the hypotheses used) for a person told these kinds, or (None, []) when none applies or they disagree."""
    used = [h for h in hyps if h["kind"] in kinds and h["quality"] == quality]
    pols = {h["polarity"] for h in used}
    return (pols.pop(), used) if len(pols) == 1 else (None, [])

#!/usr/bin/env python
"""
Track H (logbook 142, pre-registered, with Khaled's amendments): hypotheses kept apart from facts. Offline, 0 API call.
Nothing of the worlds is printed or written for a measured seed (only counts and the content sha); --debug prints the
hypotheses and the failures, and is refused outside the debug seeds 5 and 11.

World v3 balanced (logbook 144; seeded seed*1000+w): 24 people, 4 roles, 2 qualities each ruled by two roles with
opposite polarities (4 hidden rules, never told). Sessions 0-5: 16 learners (4 per role), each told its role and 3 qualities (the ruled one with the rule's
polarity with probability 0.9, the others a fair coin). Sessions 6-11: 8 newcomers (2 per role), told their role only;
questions on newcomers only: the ruled quality (gold: the rule's polarity with probability 0.9; 8 per world) and one
quality drawn among the unruled ones (gold: a fair coin; 8 per world).
Criteria (logbook 142):
  H1  hypotheses at the end of session 5: precision >= 80% AND recall >= 50% (>= 40 of 80 rules on 20 worlds, n°144)
  H2  ruled questions, score 1 right / 0 wrong or absent, paired by world against C_majority and C_shuffled: two-sided
      exact sign test over the worlds whose sums differ, p < 0.05 against each
  H3  every newcomer question's strict answer is unknown; world v2 yes/no verdicts equal the code of main c165642

  python -W ignore tools/living_induction.py --seed 5 --worlds 20 --debug --threshold 0.5   # development
  python -W ignore tools/living_induction.py --seed 47 --worlds 20 --dry-run
  python -W ignore tools/living_induction.py --seed 47 --worlds 20 --expect-sha <sha>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import random
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from living_bench import ADJS, DEBUG_SEEDS, NAMES, ROLES, WorldV2, article                    # noqa: E402
from living_open import baseline_verdicts, boot_grammar, sign_test                             # noqa: E402

RESULTS_DIR = ROOT / "tests_lab" / "resultats" / "living"
BASELINE = "c165642"


def node(x: str) -> str:
    return x.lower().replace(" ", "_")


class WorldV3:
    def __init__(self, seed: int, balanced: bool = False) -> None:
        """balanced (sandbox, logbook 143): two qualities, each ruled by two roles with opposite polarities, so that a
        quality's polarity over all people says nothing about a newcomer (n°142's world leaks it to C_majority)."""
        rng = random.Random(seed)
        self.roles = rng.sample(ROLES, 4)
        if balanced:
            quals = rng.sample(ADJS, 2)
            pa, pb = rng.random() < 0.5, rng.random() < 0.5
            self.rules = [(self.roles[0], quals[0], pa), (self.roles[1], quals[0], not pa),
                          (self.roles[2], quals[1], pb), (self.roles[3], quals[1], not pb)]
        else:
            quals = rng.sample(ADJS, 3)
            self.rules = [(self.roles[i], quals[i], rng.random() < 0.5) for i in range(3)]
        rule_of = {r: (a, p) for r, a, p in self.rules}
        people = rng.sample(NAMES, 24)
        learners, newcomers = people[:16], people[16:]
        lrole = [self.roles[i % 4] for i in range(16)]
        rng.shuffle(lrole)
        nrole = [self.roles[i % 4] for i in range(8)]
        rng.shuffle(nrole)
        self.sessions = [([], []) for _ in range(12)]
        for i, (p, r) in enumerate(zip(learners, lrole)):
            facts = [f"{p} is {article(r)} {r}."]
            told = []
            if r in rule_of:
                a, pol = rule_of[r]
                v = pol if rng.random() < 0.9 else not pol
                told.append((a, v))
            ruled_q = {a for _r, a, _p in self.rules}
            others = [x for x in ADJS if x not in {a for a, _v in told} and x not in ruled_q]
            for a in rng.sample(others, 3 - len(told)):
                told.append((a, rng.random() < 0.5))
            rng.shuffle(told)
            facts += [f"{p} is {a}." if v else f"{p} is not {a}." for a, v in told]
            self.sessions[i % 6][0].extend(facts)
        for j, (z, r) in enumerate(zip(newcomers, nrole)):
            s = 6 + j % 6
            self.sessions[s][0].append(f"{z} is {article(r)} {r}.")
            if r in rule_of:
                a, pol = rule_of[r]
                v = pol if rng.random() < 0.9 else not pol
                self.sessions[s][1].append(("ruled", z, r, a, "yes" if v else "no"))
            others = [x for x in ADJS if x not in {a for _r, a, _p in self.rules}]
            a = rng.choice(others)
            self.sessions[s][1].append(("coin", z, r, a, "yes" if rng.random() < 0.5 else "no"))


BALANCED = True                         # logbook 144: the balanced generator is the frozen one


def world_of(seed: int, w: int) -> WorldV3:
    return WorldV3(seed * 1000 + w, BALANCED)


def content_sha(seed: int, n: int) -> tuple:
    rows, kinds = [], {"ruled": 0, "coin": 0}
    for w in range(n):
        wd = world_of(seed, w)
        rows.append([w, wd.rules, wd.sessions])
        for _f, qs in wd.sessions:
            for q in qs:
                kinds[q[0]] += 1
    return hashlib.sha256(json.dumps(["track H", rows], ensure_ascii=False).encode()).hexdigest()[:16], kinds


def learner_cases(world: WorldV3) -> dict:
    """The learners' cases as the bench writes them (for the controls), from the told sentences of sessions 0-5."""
    import re
    cases: dict = {}
    for s in range(6):
        for f in world.sessions[s][0]:
            m = re.match(r"^(\w+) is (not )?(an? )?([a-z ]+)\.$", f)
            p, neg, art, x = m.group(1).lower(), m.group(2), m.group(3), node(m.group(4))
            kinds, quals = cases.setdefault(p, (set(), {}))
            if art:
                kinds.add(x)
            else:
                quals[x] = not neg
    return cases


def run_world(seed: int, w: int, threshold: float, debug: bool) -> dict:
    from grandnexus.memory.induction import conjecture, induce
    world = world_of(seed, w)
    gn = boot_grammar()
    lm = gn.core_modules["living_memory"]
    lm.HYP_T = threshold                          # the conjectures use the same threshold as the hypotheses scored
    rows, strict_unknown, hyp_eval = [], [], None
    rng = random.Random(seed * 1000 + w + 900000)
    try:
        for s, (facts, qs) in enumerate(world.sessions):
            gn.new_session()
            for f in facts:
                gn.tell(f)
            if s == 5:
                hyps = lm.hypotheses(threshold)
                hidden = {(node(r), node(a), p) for r, a, p in world.rules}
                got = {(h["kind"], h["quality"], h["polarity"]) for h in hyps}
                hyp_eval = {"n": len(got), "correct": len(got & hidden), "rules": len(hidden), "found": len(hidden & got)}
                if debug:
                    print(f"    w{w} hidden {sorted(hidden)} hyps {sorted(got)}")
                cases = learner_cases(world)
                maj = {}
                for _p, (_k, quals) in cases.items():
                    for a, v in quals.items():
                        maj.setdefault(a, [0, 0])[0 if v else 1] += 1
                people = list(cases)
                roles = [cases[p][0] for p in people]
                rng.shuffle(roles)
                shuffled = {p: (roles[i], cases[p][1]) for i, p in enumerate(people)}
                hyps_shuf = induce(shuffled, threshold)
            for kind, z, r, a, gold in qs:
                q = f"Is {z} {a}?"
                d = gn.ask(q, detail=True)
                strict_unknown.append(d["answer"] == "unknown")
                c = d.get("conjecture")
                sys_ans = c["answer"] if c else None
                m = maj.get(node(a), [0, 0])
                c_maj = "yes" if m[0] >= m[1] else "no"
                pol, _u = conjecture(hyps_shuf, {node(r)}, node(a))
                c_shuf = None if pol is None else ("yes" if pol else "no")
                rows.append({"kind": kind, "gold": gold, "system": sys_ans, "C_majority": c_maj, "C_shuffled": c_shuf})
                if debug and kind == "ruled" and sys_ans != gold:
                    print(f"    w{w} s{s} {q} gold {gold} system {sys_ans}")
    finally:
        gn.shutdown()
    return {"rows": rows, "hyp": hyp_eval, "strict_unknown": strict_unknown}


V2_SCRIPT_WORLDS = 20


def v2_verdicts(seed: int, n: int) -> list:
    out = []
    for w in range(n):
        world = WorldV2(seed * 1000 + w, 12, 5, 3)
        gn = boot_grammar()
        for s, (facts, qs) in enumerate(world.sessions):
            gn.new_session()
            for f in facts:
                gn.tell(f)
            for _k, q, _g in qs:
                out.append(gn.ask(q, detail=True)["answer"])          # detail: hypotheses and requests computed
        gn.shutdown()
    return out


def summarise(worlds: list, v2_new: list | None, v2_base: list | None) -> dict:
    H = [x["hyp"] for x in worlds]
    n_h, cor, rules, found = (sum(h[k] for h in H) for k in ("n", "correct", "rules", "found"))
    out = {"H1": {"hypotheses": n_h, "correct": cor, "precision": round(100 * cor / n_h, 2) if n_h else None,
                  "hidden_rules": rules, "found": found, "recall": round(100 * found / rules, 2) if rules else None}}
    right = lambda r, k: int(r[k] == r["gold"])                                                    # noqa: E731
    h2 = {}
    for ctl in ("C_majority", "C_shuffled"):
        wins = losses = 0
        for x in worlds:
            R = [r for r in x["rows"] if r["kind"] == "ruled"]
            a, b = sum(right(r, "system") for r in R), sum(right(r, ctl) for r in R)
            wins += a > b
            losses += b > a
        ties = len(worlds) - wins - losses
        qa = [(right(r, "system"), right(r, ctl)) for x in worlds for r in x["rows"] if r["kind"] == "ruled"]
        qw, ql = sum(a > b for a, b in qa), sum(b > a for a, b in qa)
        h2[ctl] = {"worlds_system_more": wins, "worlds_tied": ties, "worlds_control_more": losses, "p_worlds": sign_test(wins, losses),
                   "questions_system_only": qw, "questions_control_only": ql, "p_questions": sign_test(qw, ql)}
    rep = {}
    for kind in ("ruled", "coin"):
        R = [r for x in worlds for r in x["rows"] if r["kind"] == kind]
        given = [r for r in R if r["system"] is not None]
        rep[kind] = {"n": len(R), "system_right": sum(right(r, "system") for r in R), "coverage": len(given),
                     "precision_given": round(100 * sum(right(r, "system") for r in given) / len(given), 2) if given else None,
                     "C_majority_right": sum(right(r, "C_majority") for r in R),
                     "C_shuffled_right": sum(right(r, "C_shuffled") for r in R),
                     "C_shuffled_coverage": sum(r["C_shuffled"] is not None for r in R)}
    su = [u for x in worlds for u in x["strict_unknown"]]
    same = None if v2_base is None else sum(a == b for a, b in zip(v2_new, v2_base))
    out.update({"H2": h2, "by_kind": rep, "H3_strict_unknown": [sum(su), len(su)],
                "H3_v2_same": [same, len(v2_new)] if v2_base is not None else None})
    out["pass"] = {"H1": bool(n_h) and cor / n_h >= 0.8 and found / rules >= 0.5,
                   "H2": all(h2[c]["worlds_system_more"] > h2[c]["worlds_control_more"] and h2[c]["p_worlds"] < 0.05 for c in h2),
                   "H3": sum(su) == len(su) and v2_base is not None and same == len(v2_new) == len(v2_base)}
    return out


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--worlds", type=int, default=20)
    ap.add_argument("--threshold", type=float, default=None, help="development only; the measurement uses HYP_T")
    ap.add_argument("--expect-sha")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--no-baseline", action="store_true", help="skip the world v2 comparison (development only)")
    a = ap.parse_args(argv)
    if a.debug and a.seed not in DEBUG_SEEDS:
        raise SystemExit(f"STOP: --debug prints items; only on the debug seeds {DEBUG_SEEDS}")
    if a.threshold is not None and a.seed not in DEBUG_SEEDS:
        raise SystemExit("STOP: --threshold is for the debug seeds; the measurement uses LivingMemory.HYP_T")
    from grandnexus.cognition.living import LivingMemory
    T = LivingMemory.HYP_T if a.threshold is None else a.threshold
    sha, kinds = content_sha(a.seed, a.worlds)
    print(f"track H (logbook 142, 144): seed {a.seed}, {a.worlds} worlds (world v3 {'balanced' if BALANCED else 'n°142'}), "
          f"H2 questions tied to a rule {kinds['ruled']}, coin questions {kinds['coin']}, threshold T {T}, content sha {sha}; "
          f"0 API call")
    need = next((k for k in range(a.worlds // 2 + 1, a.worlds + 1) if sign_test(k, a.worlds - k) < 0.05), None)
    print(f"  two-sided exact sign test over the worlds: with no tie, at least {need} of {a.worlds} worlds won against "
          f"each control for p < 0.05 (p({need}, {a.worlds - need}) = {sign_test(need, a.worlds - need):.4f})")
    if a.dry_run:
        return {"sha": sha, "worlds": a.worlds, "kinds": kinds, "T": T}
    if a.expect_sha and a.expect_sha != sha:
        raise SystemExit(f"STOP: content sha {sha} is not the expected {a.expect_sha}")
    t0 = time.time()
    worlds = [run_world(a.seed, w, T, a.debug) for w in range(a.worlds)]
    v2_new = v2_base = None
    if not a.no_baseline:
        v2_new = v2_verdicts(a.seed, a.worlds)
        v2_base = baseline_verdicts(a.seed, a.worlds, 12, BASELINE)
    summ = summarise(worlds, v2_new, v2_base)
    for k, v in summ.items():
        print(f"  {k}: {v}")
    out = {"track": "H", "logbook": 142, "args": vars(a), "T": T, "content_sha": sha, "kinds": kinds, "result": summ,
           "seconds": round(time.time() - t0, 1)}
    if not a.debug and a.threshold is None:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        path = RESULTS_DIR / f"living_induction_seed{a.seed}_{time.strftime('%Y-%m-%d_%H%M%S')}.json"
        path.write_text(json.dumps(out, indent=1), encoding="utf-8")
        print(f"  result: {path.relative_to(ROOT)}")
    return out


if __name__ == "__main__":
    main()

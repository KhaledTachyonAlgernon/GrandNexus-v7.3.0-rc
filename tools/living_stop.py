#!/usr/bin/env python
"""
When is a question worth asking? SANDBOX (logbook 164, Khaled's go 2026-12-10 21:00). Offline, 0 API call, debug seeds
5 and 11 ONLY (no claim). Same worlds, possible questions and held-out scoring as tools/living_active.py (n°161-163).

Stop rule by expected value of the answer. Before each question, for every possible question (person p, quality q):
  V(cases)  = sum over the newcomers (people known only by their role) and every quality the memory names, where a
              conjecture is given, of (2 p_right - 1); p_right = Laplace (s + 1) / (s + c + 2) of the hypotheses used
              (their mean when several agree).
  EV(p, q)  = P(yes) V(cases + yes) + P(no) V(cases + no) - V(cases); P(yes) from the hypothesis on p's kinds and q
              when one applies (its p_right on its polarity), else Laplace over p's kinds' told cases on q, 0.5 without any.
GrandNexus asks the question of largest EV if EV >= COST (1.0 net prediction, fixed in logbook 164 before any run),
otherwise it stops and says why.

Draft rules (logbook 167-168, debug seeds only): stop2 (two-step value), rate (gain per question of a two-question plan), look3 (best plan of up to 3 questions).
Arms: adaptive5 (n°163, always 5), stop (cap 5), stop_free (no cap), dumb (adaptive cut after the stop arm's counts
permuted across worlds), adaptive_k (adaptive cut at the stop arm's own count in the same world).
Calibration: EV before each question of adaptive5 and stop vs realised change of the held-out net (ruled + coin) and of
the oracle-expected net on V's grid (ruled pair: +0.8 with the rule's polarity, -0.8 against; unruled pair: 0).

  python -W ignore tools/living_stop.py --seed 5 --worlds 120 --example
"""
from __future__ import annotations

import argparse
import json
import math
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from living_active import BUDGET, choose, predict, score, sentence, split_world, with_answer   # noqa: E402
from living_bench import DEBUG_SEEDS                                                             # noqa: E402
from living_induction import node                                                                # noqa: E402
from living_open import boot_grammar, sign_test                                                  # noqa: E402

COST = 1.0                     # logbook 164: interruption cost in net predictions, fixed before any run
RESULTS_DIR = ROOT / "tests_lab" / "resultats" / "living"


def _hyps(cases: dict, T: float) -> list:
    from grandnexus.memory.induction import induce
    return induce(cases, T)


def laplace(s: int, c: int) -> float:
    return (s + 1) / (s + c + 2)


def grid(cases: dict) -> tuple:
    """(newcomers: person -> kinds, qualities named by the memory)."""
    quals = {q for _k, qs in cases.values() for q in qs}
    newcomers = {p: kinds for p, (kinds, qs) in cases.items() if kinds and not qs}
    return newcomers, quals


def conj(hyps: list, kinds: set, q: str):
    """(polarity, p_right) or (None, None): the conjecture rule of grandnexus/memory/induction.py, with its estimate."""
    used = [h for h in hyps if h["kind"] in kinds and h["quality"] == q]
    pols = {h["polarity"] for h in used}
    if len(pols) != 1:
        return None, None
    return pols.pop(), sum(laplace(h["support"], h["counter"]) for h in used) / len(used)


def value(cases: dict, T: float, newcomers: dict, quals: set) -> float:
    hyps = _hyps(cases, T)
    v = 0.0
    for kinds in newcomers.values():
        for q in quals:
            pol, pr = conj(hyps, kinds, q)
            if pol is not None:
                v += 2 * pr - 1
    return v


def oracle(cases: dict, T: float, newcomers: dict, quals: set, rules: dict) -> float:
    """Expected net of the conjectures on V's grid under the world's generator (rules: (kind, quality) -> polarity)."""
    hyps = _hyps(cases, T)
    v = 0.0
    for kinds in newcomers.values():
        for q in quals:
            pol, _ = conj(hyps, kinds, q)
            if pol is None:
                continue
            for r in kinds:
                if (r, q) in rules:
                    v += 0.8 if rules[(r, q)] == pol else -0.8
    return v


def p_yes(cases: dict, T: float, p: str, q: str) -> float:
    kinds = cases.get(p.lower(), (set(), {}))[0]
    pol, pr = conj(_hyps(cases, T), kinds, q)
    if pol is not None:
        return pr if pol else 1 - pr
    s = sum(1 for k2, qs in cases.values() if k2 & kinds and qs.get(q) is True)
    c = sum(1 for k2, qs in cases.values() if k2 & kinds and qs.get(q) is False)
    return laplace(s, c)


def ev(cases: dict, T: float, p: str, q: str) -> float:
    newcomers, quals = grid(cases)
    v0 = value(cases, T, newcomers, quals)
    py = p_yes(cases, T, p, q)
    vy = value(with_answer(cases, p, q, True), T, newcomers, quals)
    vn = value(with_answer(cases, p, q, False), T, newcomers, quals)
    return py * vy + (1 - py) * vn - v0


def ev2(cases: dict, T: float, p: str, q: str, left: list) -> float:
    """Logbook 167 draft: value of asking (p, q) and then, if worth it, the best one-step follow-up among `left`
    (questions other than (p, q)): sum over the answers of P(answer) [V(after) + max(0, best EV of a follow-up)] - V(now)."""
    newcomers, quals = grid(cases)
    v0 = value(cases, T, newcomers, quals)
    py = p_yes(cases, T, p, q)
    tot = 0.0
    for v, pv in ((True, py), (False, 1 - py)):
        c1 = with_answer(cases, p, q, v)
        v1 = value(c1, T, newcomers, quals)
        best = max([ev(c1, T, p2, q2) for p2, q2, _ in left if (p2, q2) != (p, q)] + [0.0])
        tot += pv * (v1 + best)
    return tot - v0


def rate_plan(cases: dict, T: float, p: str, q: str, left: list, r: float) -> float:
    """Logbook 167 draft, rule 'rate': expected net gain PER QUESTION of the plan 'ask (p, q), then the best follow-up if
    that follow-up alone brings at least r'. Value = sum_a P(a) [V(after a) + follow-up EV if >= r] - V(now);
    questions = 1 + sum_a P(a) [a follow-up is asked]. Returns value / questions."""
    newcomers, quals = grid(cases)
    v0 = value(cases, T, newcomers, quals)
    py = p_yes(cases, T, p, q)
    val, nq = 0.0, 1.0
    for v, pv in ((True, py), (False, 1 - py)):
        c1 = with_answer(cases, p, q, v)
        best = max([ev(c1, T, p2, q2) for p2, q2, _ in left if (p2, q2) != (p, q)] + [0.0])
        val += pv * (value(c1, T, newcomers, quals) + (best if best >= r else 0.0))
        nq += pv * (best >= r)
    return (val - v0) / nq


def plan_value(cases: dict, T: float, left: list, depth: int = 3) -> tuple:
    """Logbook 168: value of the best plan of up to `depth` questions (expectimax over yes / no, stopping allowed at each
    step): W_d(c) = max(0, max_q sum_a P(a) [V(c + a) - V(c) + W_{d-1}(c + a)]). Questions on people with the same kinds
    and the same quality are interchangeable, so one question per class is examined at each level; states are memoised by
    the answers added. Returns (W_depth, index in `left` of the best first question or None)."""
    newcomers, quals = grid(cases)
    vmemo: dict = {}
    wmemo: dict = {}

    def state(added):
        c = cases
        for p, q, v in added:
            c = with_answer(c, p, q, v)
        return c

    def V(added):
        if added not in vmemo:
            vmemo[added] = value(state(added), T, newcomers, quals)
        return vmemo[added]

    def W(added, d):
        if d == 0:
            return 0.0, None
        key = (added, d)
        if key in wmemo:
            return wmemo[key]
        c = state(added)
        asked = {(p, q) for p, q, _ in added}
        seen, best, arg = set(), 0.0, None
        for i, (p, q, _v) in enumerate(left):
            if (p, q) in asked:
                continue
            cls = (frozenset(c.get(p.lower(), (set(), {}))[0]), q)
            if cls in seen:
                continue
            seen.add(cls)
            py = p_yes(c, T, p, q)
            tot = 0.0
            for v, pv in ((True, py), (False, 1 - py)):
                a2 = added | {(p, q, v)}
                tot += pv * (V(a2) - V(added) + W(a2, d - 1)[0])
            if tot > best + 1e-12:
                best, arg = tot, i
        wmemo[key] = (best, arg)
        return best, arg

    return W(frozenset(), depth)


def net_of(preds: list, kinds=("ruled",)) -> int:
    return sum((x["answer"] == x["gold"]) - (x["answer"] not in (None, x["gold"])) for x in preds if x["kind"] in kinds)


def run_arm(initial: list, pool: list, heldout: list, policy: str, seed: int, w: int, T: float, rules: dict) -> dict:
    gn = boot_grammar()
    lm = gn.core_modules["living_memory"]
    lm.HYP_T = T
    cap = BUDGET if policy in ("adaptive", "stop", "stop2", "rate", "look3") else len(pool)
    try:
        gn.new_session()
        for f in initial:
            gn.tell(f)
        newcomers, quals = grid(lm.cases())
        snaps = [predict(lm, heldout)]
        orc = [oracle(lm.cases(), T, newcomers, quals, rules)]
        left, steps, stop = list(pool), [], None
        while len(steps) < cap and left:
            cases = lm.cases()
            if policy == "look3":                     # logbook 168: best plan of up to 3 questions, stop below COST
                e, i = plan_value(cases, T, left, 3)
                if i is None or e < COST:
                    stop = {"after": len(steps), "best_expected_gain": round(e, 3),
                            "reason": f"your answers would change nothing useful: the best plan of up to 3 questions "
                                      f"is expected to bring {e:.2f} < {COST} net prediction"}
                    break
                why = f"best plan of up to 3 questions: {e:.2f} >= {COST}"
            elif policy == "adaptive":
                i, why = choose(cases, left, T, seed * 1000 + w + 970000)
                e = ev(cases, T, left[i][0], left[i][1])
            else:
                f = ((lambda p, q: ev2(cases, T, p, q, left)) if policy == "stop2" else
                     (lambda p, q: rate_plan(cases, T, p, q, left, COST)) if policy == "rate" else (lambda p, q: ev(cases, T, p, q)))
                evs = [(f(p, q), -k, k) for k, (p, q, _v) in enumerate(left)]
                e, _, i = max(evs)
                if e < COST:
                    stop = {"after": len(steps), "best_expected_gain": round(e, 3),
                            "best_question": f"Is {left[i][0]} {left[i][1].replace('_', ' ')}?",
                            "reason": f"your answer would change nothing useful: best expected gain {e:.2f} < {COST} "
                                      f"net prediction"}
                    break
                why = f"expected gain {e:.2f} >= {COST}"
            p, q, v = left.pop(i)
            gn.new_session()
            gn.tell(sentence(p, q, v))
            snaps.append(predict(lm, heldout))
            orc.append(oracle(lm.cases(), T, newcomers, quals, rules))
            steps.append({"question": f"Is {p} {q.replace('_', ' ')}?", "answer": "yes" if v else "no", "why": why,
                          "ev": e, "realised_heldout": net_of(snaps[-1], ("ruled", "coin")) - net_of(snaps[-2], ("ruled", "coin")),
                          "realised_oracle": orc[-1] - orc[-2]})
        strict = [gn.ask(f"Is {z} {a}?") == "unknown" for _k, z, _r, a, _g in heldout]
    finally:
        gn.shutdown()
    return {"snaps": snaps, "steps": steps, "stop": stop, "strict_unknown": strict}


def pearson(x: list, y: list):
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sx = math.sqrt(sum((a - mx) ** 2 for a in x))
    sy = math.sqrt(sum((b - my) ** 2 for b in y))
    return round(sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy), 3) if sx and sy else None


def main(argv=None) -> dict:
    global COST
    saved = COST
    try:
        return _main(argv)
    finally:
        COST = saved                              # a post-hoc --cost never outlives its run


def _main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--worlds", type=int, default=20)
    ap.add_argument("--example", action="store_true", help="print one stop with its reason (debug seeds only)")
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--cost", type=float, default=None,
                    help="POST-HOC exploration only (logbook 164): another interruption cost than COST; marked in the output")
    a = ap.parse_args(argv)
    global COST
    if a.cost is not None:
        COST = a.cost
        print(f"  POST-HOC: cost {COST} instead of the pre-registered 1.0 (exploration, not the n°164 trial)")
    if a.seed not in DEBUG_SEEDS:
        raise SystemExit(f"STOP: sandbox on the debug seeds {DEBUG_SEEDS} only (logbook 164)")
    from grandnexus.cognition.living import LivingMemory
    T = LivingMemory.HYP_T
    rows = []
    for w in range(a.worlds):
        world, initial, pool, heldout = split_world(a.seed, w)
        rules = {(node(r), node(q)): pol for r, q, pol in world.rules}
        arms = {pol: run_arm(initial, pool, heldout, pol, a.seed, w, T, rules) for pol in ("adaptive", "stop", "stop_free")}
        assert arms["adaptive"]["snaps"][0] == arms["stop"]["snaps"][0]
        rows.append({"world": w, **arms})
    ks = [len(r["stop"]["steps"]) for r in rows]
    perm = list(ks)
    random.Random(a.seed * 1000 + 990000).shuffle(perm)
    after = {}
    for r, kp in zip(rows, perm):
        k = len(r["stop"]["steps"])
        after.setdefault("before", []).append((r["adaptive"]["snaps"][0], 0))
        after.setdefault("adaptive5", []).append((r["adaptive"]["snaps"][-1], len(r["adaptive"]["steps"])))
        after.setdefault("stop", []).append((r["stop"]["snaps"][-1], k))
        after.setdefault("stop_free", []).append((r["stop_free"]["snaps"][-1], len(r["stop_free"]["steps"])))
        after.setdefault("dumb", []).append((r["adaptive"]["snaps"][kp], kp))
        after.setdefault("adaptive_k", []).append((r["adaptive"]["snaps"][k], k))
    out = {"seed": a.seed, "worlds": a.worlds, "T": T, "cost": COST, "cap": BUDGET}
    base_net = [net_of(s) for s, _ in after["before"]]
    for arm, lst in after.items():
        q = sum(k for _, k in lst)
        sr = {kk: sum(score(s, "ruled")[kk] for s, _ in lst) for kk in ("right", "wrong", "abstain")}
        nets = [net_of(s) for s, _ in lst]
        gain = sum(nets) - sum(base_net)
        out[arm] = {"questions": q, "per_world": round(q / len(lst), 2), "ruled": sr, "net_ruled": sum(nets),
                    "net_ruled_coin": sum(net_of(s, ("ruled", "coin")) for s, _ in lst), "gain_over_before": gain,
                    "gain_per_question": round(gain / q, 3) if q else None}
    out["stop"]["count_distribution"] = {k: ks.count(k) for k in sorted(set(ks))}
    out["stop_free"]["count_distribution"] = {k: [len(r["stop_free"]["steps"]) for r in rows].count(k)
                                              for k in sorted({len(r["stop_free"]["steps"]) for r in rows})}
    out["paired_net_ruled_by_world"] = {}
    for x, y in (("stop", "dumb"), ("stop", "adaptive_k"), ("stop", "adaptive5"), ("stop_free", "adaptive5")):
        d = [net_of(sx) - net_of(sy) for (sx, _), (sy, _) in zip(after[x], after[y])]
        wa, wb = sum(v > 0 for v in d), sum(v < 0 for v in d)
        out["paired_net_ruled_by_world"][f"{x}_vs_{y}"] = {x: wa, "tied": len(d) - wa - wb, y: wb,
                                                          "p": float(f"{sign_test(wa, wb):.2g}")}
    cal = {}
    for arm in ("adaptive", "stop"):
        st = [s for r in rows for s in r[arm]["steps"]]
        hi, lo = [s for s in st if s["ev"] >= COST], [s for s in st if s["ev"] < COST]
        m = lambda L, k: round(sum(s[k] for s in L) / len(L), 3) if L else None     # noqa: E731
        cal[arm] = {"questions": len(st), "ev_sum": round(sum(s["ev"] for s in st), 1),
                    "realised_oracle_sum": round(sum(s["realised_oracle"] for s in st), 1),
                    "realised_heldout_sum": sum(s["realised_heldout"] for s in st),
                    "ev_ge_cost": {"n": len(hi), "mean_ev": m(hi, "ev"), "mean_oracle": m(hi, "realised_oracle"), "mean_heldout": m(hi, "realised_heldout")},
                    "ev_lt_cost": {"n": len(lo), "mean_ev": m(lo, "ev"), "mean_oracle": m(lo, "realised_oracle"), "mean_heldout": m(lo, "realised_heldout")},
                    "r_ev_oracle": pearson([s["ev"] for s in st], [s["realised_oracle"] for s in st]),
                    "r_ev_heldout": pearson([s["ev"] for s in st], [s["realised_heldout"] for s in st])}
    allst = [s for r in rows for arm in ("adaptive", "stop") for s in r[arm]["steps"]]
    bins = [(-99, 0.25), (0.25, 1.0), (1.0, 2.0), (2.0, 99)]
    cal["bins_both_arms"] = [{"ev": f"[{lo}, {hi})", "n": len(b), "mean_ev": round(sum(s["ev"] for s in b) / len(b), 3) if b else None,
                              "mean_oracle": round(sum(s["realised_oracle"] for s in b) / len(b), 3) if b else None,
                              "mean_heldout": round(sum(s["realised_heldout"] for s in b) / len(b), 3) if b else None}
                             for lo, hi in bins for b in [[s for s in allst if lo <= s["ev"] < hi]]]
    out["calibration"] = cal
    su = [sum(sum(r[k]["strict_unknown"]) for r in rows for k in ("adaptive", "stop", "stop_free")),
          sum(len(r[k]["strict_unknown"]) for r in rows for k in ("adaptive", "stop", "stop_free"))]
    out["guard_S_strict_unknown"] = {"unknown": su[0], "n": su[1], "valid": su[0] == su[1]}
    for k, v in out.items():
        print(f"  {k}: {json.dumps(v)}")
    if not out["guard_S_strict_unknown"]["valid"]:
        print("  WARNING: a strict answer on a held-out person is not unknown (guard S)")
    if a.example:
        ex = next((r for r in rows if r["stop"]["stop"] and r["stop"]["steps"]), None) or next(r for r in rows if r["stop"]["stop"])
        print("  EXAMPLE (debug seed, items readable): world", ex["world"])
        for s in ex["stop"]["steps"]:
            print(f"    asked {s['question']} -> {s['answer']} ({s['why']})")
        print(f"    STOP: {json.dumps(ex['stop']['stop'])}")
        out["example"] = {"world": ex["world"], "steps": ex["stop"]["steps"], "stop": ex["stop"]["stop"]}
    if a.save:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        path = RESULTS_DIR / (f"living_stop_sandbox_seed{a.seed}.json" if a.cost is None
                              else f"living_stop_sandbox_seed{a.seed}_posthoc_cost{COST}.json")
        path.write_text(json.dumps(out, indent=1, default=list), encoding="utf-8")
        print(f"  result: {path.relative_to(ROOT)}")
    return out


if __name__ == "__main__":
    main()

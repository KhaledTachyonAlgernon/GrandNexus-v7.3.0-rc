#!/usr/bin/env python
"""
Active question, SANDBOX (logbook 159, Khaled's go 2026-12-10): at equal budget, does choosing the next question help
GrandNexus predict better on people it never asked about? Offline, 0 API call, debug seeds 5 and 11 ONLY (no claim).

World: the balanced world v3 of track H (tools/living_induction.py, logbook 144), unchanged. Two copies of the living
memory (grammar reader) receive the SAME initial facts: every learner's role and ONE of its three told qualities (drawn
by a generator seeded seed*1000+w+950000), and every newcomer's role. The possible questions are the same for both: the
learners' two other told qualities ("Is X q?", 32 per world); the generator reveals only the fact asked, as the world
tells it ("X is q." / "X is not q."). Newcomers are held out: never asked, only predicted.
  active   picks the question that best separates its current hypotheses (rules "Every r is a" / "No r is a" of
           grandnexus/memory/induction.py at T = HYP_T): first a question whose two possible answers give two different
           hypothesis sets; otherwise the question on the (kind, quality) pair nearest to a decision (fewest further
           agreeing answers needed among the questions left); ties by a fixed seeded key per question. Recomputed after each
           answer, so a received answer can change the next question.
  static   (control added in the sandbox, logbook 159) the same ranking computed once on the initial memory, top 5,
           answers ignored: separates choosing from adapting.
  random   draws its questions among the same possible questions, without repetition (seeded seed*1000+w+960000).
Budget 5 questions each. Scored on the newcomers' questions of track H (ruled: the quality of the newcomer's role's
hidden rule; coin: an unruled quality), before and after the five questions: conjecture right / wrong / abstention.

  python -W ignore tools/living_active.py --seed 5 --worlds 20 --example
"""
from __future__ import annotations

import argparse
import json
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from living_bench import DEBUG_SEEDS, article                                                   # noqa: E402
from living_induction import node, world_of                                                     # noqa: E402
from living_open import boot_grammar, sign_test                                                 # noqa: E402

BUDGET = 5
RESULTS_DIR = ROOT / "tests_lab" / "resultats" / "living"


def split_world(seed: int, w: int):
    """(initial sentences, possible questions [(person, quality, told value)], held-out questions)."""
    import re
    world = world_of(seed, w)
    rng = random.Random(seed * 1000 + w + 950000)
    initial, pool, heldout = [], [], []
    for s in range(6):
        by_person: dict = {}
        for f in world.sessions[s][0]:
            m = re.match(r"^(\w+) is (not )?(an? )?([a-z ]+)\.$", f)
            by_person.setdefault(m.group(1), []).append((f, m))
        for p, items in by_person.items():
            quals = []
            for f, m in items:
                if m.group(3):
                    initial.append(f)
                else:
                    quals.append((f, node(m.group(4)), not m.group(2)))
            keep = rng.randrange(len(quals))
            for i, (f, q, v) in enumerate(quals):
                if i == keep:
                    initial.append(f)
                else:
                    pool.append((p, q, v))
    for s in range(6, 12):
        initial.extend(world.sessions[s][0])
        heldout.extend(world.sessions[s][1])
    return world, initial, pool, heldout


def lm_kinds(initial: list, question: str) -> set:
    p = question.split()[1]
    return {f.split(" a ")[-1].split(" an ")[-1].rstrip(".") for f in initial if f.startswith(p + " is a")}


def sentence(p: str, q: str, v: bool) -> str:
    return f"{p} is {'' if v else 'not '}{q.replace('_', ' ')}."


def hyp_keys(cases: dict, T: float) -> set:
    from grandnexus.memory.induction import induce
    return {(h["kind"], h["quality"], h["polarity"]) for h in induce(cases, T)}


def with_answer(cases: dict, p: str, q: str, v: bool) -> dict:
    out = {k: (set(kinds), dict(quals)) for k, (kinds, quals) in cases.items()}
    out.setdefault(p.lower(), (set(), {}))[1][q] = v
    return out


def steps_to_decide(cases: dict, kind: str, q: str, left: int, T: float) -> int:
    """Fewest further agreeing answers on (kind, q) that make a hypothesis, among `left` possible ones (99: none can)."""
    from grandnexus.memory.induction import MIN_CASES, wilson_lower
    s = sum(1 for kinds, quals in cases.values() if kind in kinds and quals.get(q) is True)
    c = sum(1 for kinds, quals in cases.values() if kind in kinds and quals.get(q) is False)
    best = 99
    for yes, no in ((s, c), (c, s)):
        for j in range(1, left + 1):
            if yes + j >= MIN_CASES and yes + j > no and wilson_lower(yes + j, yes + j + no) >= T:
                best = min(best, j)
                break
    return best


def choose(cases: dict, pool: list, T: float, tie: int) -> tuple:
    """The active choice: (index in pool, why). Ties broken by a fixed seeded key per question (the same whatever the answers)."""
    base = hyp_keys(cases, T)
    scored = []
    for i, (p, q, _v) in enumerate(pool):
        kinds = cases.get(p.lower(), (set(), {}))[0]
        split = hyp_keys(with_answer(cases, p, q, True), T) != hyp_keys(with_answer(cases, p, q, False), T)
        k = 99
        for r in kinds:
            left = sum(1 for p2, q2, _ in pool if q2 == q and r in cases.get(p2.lower(), (set(), {}))[0])
            k = min(k, steps_to_decide(cases, r, q, left, T))
        scored.append((not split, k, random.Random(f"{tie}|{p}|{q}").random(), i))
    scored.sort()
    nsplit, k, _r, i = scored[0]
    return i, ("its two answers give different hypotheses" if not nsplit else f"nearest pair: {k} agreeing answers to decide")


def static_plan(cases: dict, pool: list, T: float, tie: int) -> list:
    """The BUDGET questions ranked first by the active score on the initial memory, without any answer."""
    base = list(pool)
    order = []
    for _ in range(BUDGET):
        i, _w = choose(cases, base, T, tie)
        order.append(base.pop(i))                   # the memory is not updated: no answer is known to the plan
    return order


def predict(lm, heldout: list) -> list:
    out = []
    for kind, z, _r, a, gold in heldout:
        c = lm.conjecture(f"Is {z} {a}?")
        out.append({"kind": kind, "gold": gold, "answer": c["answer"] if c else None})
    return out


def score(preds: list, kind: str) -> dict:
    R = [x for x in preds if x["kind"] == kind]
    return {"right": sum(x["answer"] == x["gold"] for x in R), "wrong": sum(x["answer"] not in (None, x["gold"]) for x in R),
            "abstain": sum(x["answer"] is None for x in R), "n": len(R)}


def run_copy(initial: list, pool: list, heldout: list, policy: str, seed: int, w: int, T: float) -> dict:
    gn = boot_grammar()
    lm = gn.core_modules["living_memory"]
    lm.HYP_T = T
    try:
        gn.new_session()
        for f in initial:
            gn.tell(f)
        before = predict(lm, heldout)
        left = list(pool)
        rng = random.Random(seed * 1000 + w + 960000 + (int(policy[6:]) if policy[6:].isdigit() else 0) * 7919)
        trace = []
        for step in range(BUDGET):
            cases = lm.cases()
            if policy == "active":
                i, why = choose(cases, left, T, seed * 1000 + w + 970000)
            elif policy == "static":                  # control: the active ranking computed once, answers ignored
                if step == 0:
                    plan = static_plan(cases, left, T, seed * 1000 + w + 970000)
                i, why = left.index(plan[step]), "static plan"
            else:
                i, why = rng.randrange(len(left)), "random"
            p, q, v = left.pop(i)
            rec = {"step": step + 1, "question": f"Is {p} {q.replace('_', ' ')}?", "answer": "yes" if v else "no", "why": why,
                   "hypotheses_before": sorted(hyp_keys(cases, T))}
            if policy == "active" and step < BUDGET - 1:      # the next question under each possible answer
                nxt = {}
                for vv in (True, False):
                    c2 = with_answer(cases, p, q, vv)
                    j, _ = choose(c2, left, T, seed * 1000 + w + 970000)
                    nxt["yes" if vv else "no"] = f"Is {left[j][0]} {left[j][1].replace('_', ' ')}?"
                rec["next_if"] = nxt
            gn.new_session()
            gn.tell(sentence(p, q, v))
            rec["hypotheses_changed"] = sorted(hyp_keys(lm.cases(), T)) != rec["hypotheses_before"]
            trace.append(rec)
        after = predict(lm, heldout)
        strict = [gn.ask(f"Is {z} {a}?")  == "unknown" for _k, z, _r, a, _g in heldout]
        hyps = sorted(hyp_keys(lm.cases(), T))
    finally:
        gn.shutdown()
    return {"before": before, "after": after, "trace": trace, "strict_unknown": strict, "hypotheses_after": hyps}


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--worlds", type=int, default=20)
    ap.add_argument("--example", action="store_true", help="print one case where the received answer changed the next question")
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--random-draws", type=int, default=20, help="extra random copies, reported as a mean (secondary)")
    a = ap.parse_args(argv)
    if a.seed not in DEBUG_SEEDS:
        raise SystemExit(f"STOP: sandbox on the debug seeds {DEBUG_SEEDS} only (logbook 159)")
    from grandnexus.cognition.living import LivingMemory
    T = LivingMemory.HYP_T
    rows, example, changed, steps_with_alt = [], None, 0, 0
    for w in range(a.worlds):
        world, initial, pool, heldout = split_world(a.seed, w)
        act = run_copy(initial, pool, heldout, "active", a.seed, w, T)
        ran = run_copy(initial, pool, heldout, "random", a.seed, w, T)
        sta = run_copy(initial, pool, heldout, "static", a.seed, w, T)
        extra = [score(run_copy(initial, pool, heldout, f"random{d}", a.seed, w, T)["after"], "ruled")["right"]
                 for d in range(1, a.random_draws + 1)]
        assert [x["answer"] for x in act["before"]] == [x["answer"] for x in ran["before"]]
        for i, rec in enumerate(act["trace"][:-1]):
            steps_with_alt += 1
            if rec["next_if"]["yes"] != rec["next_if"]["no"]:
                changed += 1
                if example is None:
                    example = {"world": w, "kind_of_person_asked": sorted(lm_kinds(initial, rec["question"])), "hidden_rules": [(node(r), node(q), p) for r, q, p in world.rules], **rec,
                               "next_asked": act["trace"][i + 1]["question"]}
        rows.append({"world": w, "pool": len(pool), "active": act, "random": ran, "static": sta, "random_draws_ruled_right": extra,
                     "hidden": {(node(r), node(q), p) for r, q, p in world.rules}})
    out = {"seed": a.seed, "worlds": a.worlds, "T": T, "budget": BUDGET}
    for kind in ("ruled", "coin"):
        tot = lambda key, when: {k: sum(score(r[key][when], kind)[k] for r in rows) for k in ("right", "wrong", "abstain", "n")}  # noqa: E731
        out[kind] = {"before": tot("active", "before"), "active_after": tot("active", "after"), "random_after": tot("random", "after"),
                     "static_after": tot("static", "after")}
    ra = lambda r, key: score(r[key]["after"], "ruled")["right"]                                    # noqa: E731
    for ctl in ("random", "static"):
        wa, wr = sum(ra(r, "active") > ra(r, ctl) for r in rows), sum(ra(r, ctl) > ra(r, "active") for r in rows)
        qa = [(x["answer"] == x["gold"], y["answer"] == y["gold"]) for r in rows
              for x, y in zip(r["active"]["after"], r[ctl]["after"]) if x["kind"] == "ruled"]
        qw, ql = sum(x and not y for x, y in qa), sum(y and not x for x, y in qa)
        out[f"ruled_vs_{ctl}_by_world"] = {"active_more": wa, "tied": len(rows) - wa - wr, f"{ctl}_more": wr, "p": float(f"{sign_test(wa, wr):.2g}")}
        out[f"ruled_vs_{ctl}_by_question"] = {"active_only": qw, f"{ctl}_only": ql, "p": float(f"{sign_test(qw, ql):.2g}")}
    if a.random_draws:
        m = sum(sum(r["random_draws_ruled_right"]) for r in rows) / a.random_draws
        out["ruled_right_random_mean_of_draws"] = [round(m, 1), a.random_draws]
    tr = [t for r in rows for t in r["active"]["trace"]]
    out["active_answers_that_changed_the_hypotheses"] = [sum(t["hypotheses_changed"] for t in tr), len(tr)]
    for key in ("active", "random", "static"):
        h = [(set(r[key]["hypotheses_after"]), r["hidden"]) for r in rows]
        out[f"hypotheses_{key}"] = {"n": sum(len(x) for x, _ in h), "true_rules": sum(len(x & y) for x, y in h)}
    h0 = 0
    for r in rows:
        h0 += len(r["active"]["trace"][0]["hypotheses_before"])
    out["hypotheses_before"] = h0
    out["strict_unknown"] = [sum(sum(r[k]["strict_unknown"]) for r in rows for k in ("active", "random")),
                             sum(len(r[k]["strict_unknown"]) for r in rows for k in ("active", "random"))]
    out["active_steps_where_the_answer_changed_the_next_question"] = [changed, steps_with_alt]
    for k, v in out.items():
        print(f"  {k}: {v}")
    if a.example and example:
        print("  EXAMPLE (debug seed, items readable):")
        print("   " + json.dumps(example, default=list))
    out["example"] = example
    if a.save:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        path = RESULTS_DIR / f"living_active_sandbox_seed{a.seed}.json"
        path.write_text(json.dumps(out, indent=1, default=list), encoding="utf-8")
        print(f"  result: {path.relative_to(ROOT)}")
    return out


if __name__ == "__main__":
    main()

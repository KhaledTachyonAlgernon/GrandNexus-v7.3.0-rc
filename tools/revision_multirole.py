#!/usr/bin/env python
"""
Hypothesis revision with several roles interleaved (logbook 189, sandbox; criteria for a measurement PROPOSED in 190).
Offline, structured facts, 0 API call. Development seeds 5 and 11; a measurement seed only through --expect-sha after
Khaled's validation (seed 67 is reserved for something else and refused).

World (seeded random.Random(seed*1000+w)): 4 roles, one quality 'calm', polarities balanced (2 'every', 2 'no');
24 observations per role, 96 steps in a shuffled order; one role changes durably from its own observation c in [8, 12];
the 3 stable roles: each observation an exception with probability 0.1, and one forced trap (two exceptions in a row
at e, e+1, e in [8, 16], then e+2 regular) in one of them. One step: a new person told its role only; each method
predicts 'Is Z calm?' before the fact is told.
Methods: current (living memory, revision False), revising (revision True, logbook 189), window3 (majority of the last
3 observations of the same role).

  python -W ignore tools/revision_multirole.py --seeds 5 11 --worlds 20       # development
  python -W ignore tools/revision_multirole.py --consistency                  # integrated revision = n°188 prototype
  python -W ignore tools/revision_multirole.py --trace                        # readable trace, seed 5 world 0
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

from living_bench import DEBUG_SEEDS, MEASURED_SEEDS, ROLES                                   # noqa: E402
from living_open import boot_grammar, sign_test                                              # noqa: E402

RESULTS_DIR = ROOT / "tests_lab" / "resultats" / "living"
RESERVED_OTHER = (67,)
N_ROLES, PER_ROLE, P_EXC = 4, 24, 0.1
QUALITY = "calm"
METHODS = ("current", "revising", "window3")
NAMES = [(c1 + v1 + c2 + v2).capitalize() for c1 in "bdfgklmnprtvz" for v1 in "aeiou" for c2 in "lnrt" for v2 in "aoi"]


def world_of(seed: int, w: int, noisy_change: bool = False) -> dict:
    rng = random.Random(seed * 1000 + w)
    roles = rng.sample(ROLES, N_ROLES)
    pols = [True, True, False, False]
    rng.shuffle(pols)
    changing = rng.randrange(N_ROLES)
    c = rng.randint(8, 12)
    stable = [i for i in range(N_ROLES) if i != changing]
    trap_role = rng.choice(stable)
    e = rng.randint(8, 16)
    vals = {}
    for i in range(N_ROLES):
        if i == changing:
            vals[i] = [pols[i]] * c + [not pols[i]] * (PER_ROLE - c)
            if noisy_change:                      # variant (logbook 190): 10% exceptions on the changing role too
                r2 = random.Random(seed * 1000 + w + 777777)
                vals[i] = [v if r2.random() >= P_EXC else not v for v in vals[i]]
        else:
            v = [pols[i] if rng.random() >= P_EXC else not pols[i] for _ in range(PER_ROLE)]
            if i == trap_role:
                v[e] = v[e + 1] = not pols[i]
                v[e + 2] = pols[i]
            vals[i] = v
    order = [i for i in range(N_ROLES) for _ in range(PER_ROLE)]
    rng.shuffle(order)
    names = rng.sample(NAMES, N_ROLES * PER_ROLE)
    count = [0] * N_ROLES
    steps = []
    for k, i in enumerate(order):
        steps.append({"name": names[k], "role": roles[i], "ri": i, "j": count[i], "value": vals[i][count[i]]})
        count[i] += 1
    return {"w": w, "roles": roles, "pols": pols, "changing": changing, "c": c, "trap_role": trap_role, "e": e,
            "steps": steps}


def content_sha(worlds: list) -> str:
    return hashlib.sha256(json.dumps([[(s["name"], s["role"], s["value"]) for s in x["steps"]] for x in worlds]).encode()).hexdigest()[:16]


def article(role: str) -> str:
    return "an" if role[0] in "aeiou" else "a"


def yn(p):
    return None if p is None else ("yes" if p else "no")


def run_world(wd: dict, trace: list | None = None) -> dict:
    gns = {m: boot_grammar() for m in ("current", "revising")}
    gns["revising"].core_modules["living_memory"].revision = True
    hist = {i: [] for i in range(N_ROLES)}
    preds = []
    strict_unknown = cases_match = 0
    try:
        for gn in gns.values():
            gn.new_session()
        for st in wd["steps"]:
            n, role = st["name"], st["role"]
            p = {}
            for m, gn in gns.items():
                gn.tell(f"{n} is {article(role)} {role}.")
                d = gn.ask(f"Is {n} {QUALITY}?", detail=True)
                strict_unknown += d["answer"] == "unknown"
                c = d.get("conjecture")
                p[m] = c["answer"] if c else None
            h = hist[st["ri"]]
            p["window3"] = yn(sum(h[-3:]) * 2 > 3) if len(h) >= 3 else None
            preds.append(p)
            for gn in gns.values():
                gn.tell(f"{n} is {'' if st['value'] else 'not '}{QUALITY}.")
            h.append(st["value"])
            cs = gns["revising"].core_modules["living_memory"].cases()
            got = cs.get(n.lower(), (set(), {}))
            cases_match += got[1].get(QUALITY) == st["value"] and role.replace(" ", "_") in got[0]
            if trace is not None:
                lm = gns["revising"].core_modules["living_memory"]
                rh = {h_["kind"]: h_ for h_ in lm.hypotheses() if h_["quality"] == QUALITY}
                ch = {h_["kind"]: h_ for h_ in gns["current"].core_modules["living_memory"].hypotheses() if h_["quality"] == QUALITY}
                trace.append({"step": st, "pred": p, "rev": rh.get(role.replace(" ", "_")), "cur": ch.get(role.replace(" ", "_"))})
    finally:
        for gn in gns.values():
            gn.shutdown()
    return {"preds": preds, "strict_unknown": strict_unknown, "strict_questions": 2 * len(wd["steps"]),
            "cases_match": cases_match}


def score(wd: dict, preds: list) -> dict:
    out = {}
    for m in METHODS:
        r = {"right": 0, "wrong": 0, "abstain": 0, "right_chg": 0, "wrong_chg": 0, "abstain_chg": 0, "useless": 0}
        for i in range(N_ROLES):
            idx = [k for k, s in enumerate(wd["steps"]) if s["ri"] == i]
            ps = [preds[k][m] for k in idx]
            gold = [yn(wd["steps"][k]["value"]) for k in idx]
            sfx = "_chg" if i == wd["changing"] else ""
            for a, g in zip(ps, gold):
                key = "abstain" if a is None else ("right" if a == g else "wrong")
                r[key] += 1
                if sfx:
                    r[key + sfx] += 1
            given = [a for a in ps if a is not None]
            sw = sum(a != b for a, b in zip(given, given[1:]))
            if i == wd["changing"]:
                r["useless_chg"] = max(0, sw - 1)
                r["useless"] += max(0, sw - 1)
                new = yn(not wd["pols"][i])
                c = wd["c"]
                d = PER_ROLE - c
                for k in range(PER_ROLE - c - 1, -1, -1):
                    if ps[c + k] != new:
                        break
                    d = k
                r["delay"], r["censored"] = d, ps[-1] != new
            else:
                r["useless"] += sw
                r["useless_stable"] = r.get("useless_stable", 0) + sw
        out[m] = r
    return out


def summarise(rows: list) -> dict:
    out = {}
    for m in METHODS:
        sc = [x["score"][m] for x in rows]
        keys = ("right", "wrong", "abstain", "right_chg", "wrong_chg", "abstain_chg", "useless", "useless_stable", "useless_chg")
        o = {k: sum(s[k] for s in sc) for k in keys}
        ds = sorted(s["delay"] for s in sc)
        o["delay_median"] = ds[len(ds) // 2] if len(ds) % 2 else (ds[len(ds) // 2 - 1] + ds[len(ds) // 2]) / 2
        o["delay_mean"] = round(sum(ds) / len(ds), 2)
        o["delay_max"] = max(ds)
        o["censored"] = sum(s["censored"] for s in sc)
        o["worlds_with_useless_stable"] = sum(s["useless_stable"] > 0 for s in sc)
        o["right_stable"], o["wrong_stable"] = o["right"] - o["right_chg"], o["wrong"] - o["wrong_chg"]
        o["abstain_stable"] = o["abstain"] - o["abstain_chg"]
        out[m] = o
    out["strict_unknown"] = sum(x["strict_unknown"] for x in rows)
    out["strict_questions"] = sum(x["strict_questions"] for x in rows)
    out["cases_match"] = sum(x["cases_match"] for x in rows)
    out["steps"] = sum(len(x["score"]) and N_ROLES * PER_ROLE for x in rows)

    def paired(a, b, key, less=True):
        w = sum((x["score"][a][key] < x["score"][b][key]) if less else (x["score"][a][key] > x["score"][b][key]) for x in rows)
        l_ = sum((x["score"][a][key] > x["score"][b][key]) if less else (x["score"][a][key] < x["score"][b][key]) for x in rows)
        return {"better": w, "tied": len(rows) - w - l_, "worse": l_, "p": sign_test(w, l_)}
    out["delay_rev_vs_current"] = paired("revising", "current", "delay")
    out["useless_stable_rev_vs_window3"] = paired("revising", "window3", "useless_stable")
    out["useless_stable_rev_vs_current"] = paired("revising", "current", "useless_stable")
    out["wrong_rev_vs_current"] = paired("revising", "current", "wrong")
    out["wrong_rev_vs_window3"] = paired("revising", "window3", "wrong")
    n = len(rows)
    R, C = out["revising"], out["current"]
    out["criteria_proposed_190"] = {
        "M1": out["delay_rev_vs_current"]["better"] > out["delay_rev_vs_current"]["worse"]
              and out["delay_rev_vs_current"]["p"] < 0.05 and R["delay_median"] <= 3,
        "M2": out["useless_stable_rev_vs_window3"]["better"] > out["useless_stable_rev_vs_window3"]["worse"]
              and out["useless_stable_rev_vs_window3"]["p"] < 0.05 and R["useless_stable"] <= 0.5 * n,
        "M3": R["wrong_stable"] - C["wrong_stable"] <= 1.0 * n,
        "M4": out["strict_unknown"] == out["strict_questions"] and out["cases_match"] == out["steps"]}
    return out


def print_summary(seed, sha, n, S):
    print(f"\n### seed {seed}  content sha {sha}  ({n} worlds x {N_ROLES * PER_ROLE} steps; changing role {PER_ROLE} obs/world)")
    print(f"{'method':9s} right wrong abst | changing role: right wrong abst  delay med/mean/max cens | useless: stable (worlds) changing")
    for m in METHODS:
        x = S[m]
        print(f"{m:9s} {x['right']:5d} {x['wrong']:5d} {x['abstain']:4d} |               {x['right_chg']:5d} {x['wrong_chg']:5d} {x['abstain_chg']:4d}"
              f"   {x['delay_median']}/{x['delay_mean']}/{x['delay_max']} {x['censored']:2d}   |   {x['useless_stable']:4d} ({x['worlds_with_useless_stable']:2d})   {x['useless_chg']:3d}")
    print(f"strict answers unknown {S['strict_unknown']}/{S['strict_questions']}; memory cases = structured facts {S['cases_match']}/{S['steps']}")
    print("stable roles, right / wrong / abstentions: " + ", ".join(
        f"{m} {S[m]['right_stable']} / {S[m]['wrong_stable']} / {S[m]['abstain_stable']}" for m in METHODS))
    print("criteria PROPOSED in logbook 190 (not yet validated): " + ", ".join(
        f"{k} {'PASS' if v else 'FAIL'}" for k, v in S["criteria_proposed_190"].items()))
    for k in ("delay_rev_vs_current", "useless_stable_rev_vs_window3", "useless_stable_rev_vs_current", "wrong_rev_vs_current", "wrong_rev_vs_window3"):
        v = S[k]
        print(f"  {k:32s} revising lower in {v['better']:2d}, tied {v['tied']:2d}, higher in {v['worse']:2d}, p = {v['p']:.3g}")


def consistency(seeds) -> bool:
    import hypothesis_revision as HR
    ok = True
    for seed in seeds:
        same = total = 0
        for sit in HR.SITUATIONS:
            for w in range(20):
                wd = HR.world_of(seed, sit, w)
                proto = HR.Prototype()
                gn = boot_grammar()
                gn.core_modules["living_memory"].revision = True
                gn.new_session()
                for i, (p, _r, _q, v) in enumerate(wd["obs"]):
                    name = wd["names"][i]
                    gn.tell(HR.sentence_role(name))
                    c = gn.ask(f"Is {name} calm?", detail=True).get("conjecture")
                    same += (c["answer"] if c else None) == proto.predict()
                    total += 1
                    gn.tell(HR.sentence_fact(name, v))
                    proto.observe(p, v)
                gn.shutdown()
        print(f"consistency seed {seed}: integrated revision = n°188 prototype on {same}/{total} predictions")
        ok &= same == total
    return ok


def render_trace(wd: dict, tr: list) -> str:
    ch = wd["roles"][wd["changing"]]
    tp = wd["roles"][wd["trap_role"]]
    L = [f"=== seed 5, world {wd['w']}: roles {', '.join(wd['roles'])}; '{ch}' changes durably at its observation {wd['c']}; "
         f"two exceptions in a row on '{tp}' at its observations {wd['e']}-{wd['e'] + 1}; other exceptions at 10% ===",
         "(predictions are made before the fact is told; [..] = the current version's hypothesis on that role once the fact is told; "
         "steps where all three agree and are right are skipped)"]

    def ht(h):
        if not h:
            return "none"
        return f"{'Every' if h['polarity'] else 'No'} {h['kind'].replace('_', ' ')} is calm ({h['support']}/{h['counter']})"
    prev = {}
    for t in tr:
        st, P = t["step"], t["pred"]
        k = st["role"]
        rev, cur = t["rev"], t["cur"]
        told = "calm" if st["value"] else "not calm"
        notes = []
        before = prev.get(k)
        if rev and rev.get("hesitating"):
            notes.append(f"revising HESITATES on {k}: {len(rev['hesitating'])} contradiction(s) in a row")
        if before and before.get("hesitating") and rev and not rev.get("hesitating") and len(rev.get("revised", [])) == len(before.get("revised", [])):
            notes.append(f"revising: doubt cleared on {k} after {len(before['hesitating'])} exception(s)")
        if rev and len(rev.get("revised", [])) > len((before or {}).get("revised", [])):
            old = rev["revised"][-1]
            notes.append(f"revising REVISES {k}: retires '{'Every' if old['polarity'] else 'No'} {k} is calm ({old['support']}/{old['counter']})' "
                         f"-> '{ht(rev)}'")
        if rev and not before:
            notes.append(f"revising adopts: {ht(rev)}")
        prev[k] = rev
        wrong_any = any(P[m] is not None and (P[m] == "yes") != st["value"] for m in METHODS)
        if not notes and not wrong_any and len({P[m] for m in METHODS}) == 1:
            continue
        mark = lambda m: ("-" if P[m] is None else P[m]) + ("" if P[m] is None else (" ok" if (P[m] == "yes") == st["value"] else " WRONG"))  # noqa: E731
        L.append(f"step {tr.index(t):2d}  {st['name']} is {article(k)} {k} (its obs {st['j']:2d}). Calm?  revising {mark('revising')} | "
                 f"current {mark('current')} [{ht(cur)}] | window3 {mark('window3')}  -> told: {told}")
        for n in notes:
            L.append("          " + n)
    L.append("Every line above is a conjecture: the strict answer to every 'Is Z calm?' stayed unknown.")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=list(DEBUG_SEEDS))
    ap.add_argument("--worlds", type=int, default=20)
    ap.add_argument("--consistency", action="store_true")
    ap.add_argument("--trace", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--expect-sha", default=None)
    ap.add_argument("--no-save", action="store_true")
    ap.add_argument("--noisy-change", action="store_true", help="10%% exceptions on the changing role too (logbook 190)")
    a = ap.parse_args()
    if a.consistency:
        ok = consistency(DEBUG_SEEDS)
        print("ALL SAME" if ok else "FAIL: predictions differ")
        return 0 if ok else 1
    if a.trace:
        wd = world_of(5, 0)
        tr: list = []
        run_world(wd, tr)
        text = render_trace(wd, tr)
        print(text)
        if not a.no_save:
            (ROOT / "docs" / "sandbox" / "revision_multirole_trace.txt").write_text(text + "\n", encoding="utf-8")
        return 0
    for s in a.seeds:
        if s in RESERVED_OTHER or (s in MEASURED_SEEDS and s not in DEBUG_SEEDS):
            print(f"FAIL: seed {s} refused (67 reserved for another use; measured seeds are never reused)")
            return 1
        if s not in DEBUG_SEEDS and not (a.dry_run or a.expect_sha):
            print(f"FAIL: seed {s} is not a development seed: --dry-run, then --expect-sha after Khaled's go")
            return 1
    report = {"logbook": 189, "noisy_change": a.noisy_change, "per_role": PER_ROLE, "roles": N_ROLES, "p_exc": P_EXC, "seeds": {}}
    t0 = time.time()
    for seed in a.seeds:
        worlds = [world_of(seed, w, a.noisy_change) for w in range(a.worlds)]
        sha = content_sha(worlds)
        if a.dry_run:
            print(f"seed {seed}: {len(worlds)} worlds, {len(worlds) * N_ROLES * PER_ROLE} steps, {len(worlds) * PER_ROLE} "
                  f"observations of a changing role, content sha {sha}, 0 API call")
            continue
        if a.expect_sha and sha != a.expect_sha:
            print(f"FAIL: content sha {sha} != expected {a.expect_sha}: STOP")
            return 1
        rows = []
        for wd in worlds:
            r = run_world(wd)
            rows.append({"w": wd["w"], "strict_unknown": r["strict_unknown"], "strict_questions": r["strict_questions"],
                         "cases_match": r["cases_match"], "score": score(wd, r["preds"])})
        S = summarise(rows)
        print_summary(seed, sha, len(worlds), S)
        report["seeds"][seed] = {"content_sha": sha, "worlds": len(worlds), "summary": S, "per_world": rows}
    if a.dry_run:
        return 0
    report["seconds"] = round(time.time() - t0, 1)
    print(f"\n{report['seconds']} s, 0 API call")
    if not a.no_save:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        out = RESULTS_DIR / f"revision_multirole{'_noisychange' if a.noisy_change else ''}_{'_'.join(map(str, a.seeds))}_{time.strftime('%Y-%m-%d_%H%M%S')}.json"
        out.write_text(json.dumps(report, indent=1), encoding="utf-8")
        print(f"saved {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

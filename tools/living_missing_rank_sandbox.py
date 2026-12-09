#!/usr/bin/env python
"""Logbook 140 sandbox (debug seeds 5 and 11 only): rank of the removed statement among ALL verified requests, under the
current order ("chain"), the regularity order ("regular") and chance (exact expectation). 0 API call."""
import sys, random, statistics, logging
sys.path.insert(0, '.'); sys.path.insert(0, 'tools')
logging.disable(logging.INFO)
import living_missing as M
from living_open import boot_grammar

def run(seed, n=20, sessions=12):
    res = []
    for w in range(n):
        world = M.world_of(seed, w, sessions)
        rng = random.Random(seed * 1000 + w + 700000)
        gn, told = boot_grammar(), []
        for s, (facts, qs) in enumerate(world.sessions):
            gn.new_session()
            for f in facts:
                gn.tell(f); told.append((s, f))
            for kind, q, gold in qs:
                d = gn.ask(q, detail=True)
                if kind not in M.KINDS or gold not in ("yes", "no") or not d.get("support"):
                    continue
                removed = rng.choice(d["support"]); rem = (removed["session"], removed["sentence"])
                kept = list(told); kept.remove(rem)
                ga = M.tell_all(kept)
                if ga.ask(q) != "unknown":
                    ga.shutdown(); continue
                key = M.item_key(ga, rem[1]); goal = M.lm(ga).extractor.extract(q).goals[0]
                if key and key[0] == "fact" and f"is({key[1][0]},{key[1][1]})" == goal:
                    ga.shutdown(); continue
                row = {}
                for order in ("chain", "regular"):
                    L = [(r["kind"], tuple(r["names"])) for r in M.lm(ga).missing(q, cap=1000, order=order)]
                    row[order] = L.index(key) + 1 if key in L else None
                row["n"] = len(L)
                res.append(row)
                ga.shutdown()
        gn.shutdown()
    return res

for seed in (5, 11):
    r = run(seed)
    N = len(r)
    print(f"seed {seed}: ablated {N}, cases with >5 verified candidates {sum(x['n'] > 5 for x in r)}, removed found in full list {sum(x['chain'] is not None for x in r)}")
    for order in ("chain", "regular"):
        ranks = [x[order] for x in r]
        print(f"  {order:8s} recall@5 {sum(1 for k in ranks if k and k <= 5)}/{N}  top1 {sum(1 for k in ranks if k == 1)}  top3 {sum(1 for k in ranks if k and k <= 3)}  mean rank {statistics.mean(k for k in ranks if k):.2f}")
    exp5 = sum(min(5, x['n']) / x['n'] for x in r if x['chain']); exp1 = sum(1 / x['n'] for x in r if x['chain']); exp3 = sum(min(3, x['n']) / x['n'] for x in r if x['chain'])
    print(f"  random   recall@5 {exp5:.1f}/{N} (expected)  top1 {exp1:.1f}  top3 {exp3:.1f}  mean rank {statistics.mean((x['n'] + 1) / 2 for x in r if x['chain']):.2f}")

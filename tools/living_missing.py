#!/usr/bin/env python
"""
Track B (logbook 139, pre-registered, with Khaled's amendments): ask for the missing statement. Offline, 0 API call.
Nothing of the worlds is printed or written for a measured seed (only counts and the content sha); --debug prints the
failures, and is refused outside the debug seeds 5 and 11.

Data: world v2, 12 sessions, 5 facts and 3 yes/no questions per session, worlds seed*1000+w (unchanged).
Ablation set: every recall / chain / chain2 question with gold yes or no; its support on the full memory (logbook 132)
gives the told sentences the engine used; one is drawn by a generator seeded seed*1000+w+700000; the world is told again
(sessions 0..s) without that sentence into a fresh memory and the question asked. A question not "unknown" there leaves
the set ("not ablatable").
Criteria (logbook 139), on the ablated questions:
  B1  the removed statement is among the requests (cap K)                                      >= 95%
  B2  every request, told with the kept sentences to a fresh memory, decides the question       100% of requests
  B3  0 asserted error: the ablated question stays unknown; a fact request told negated gives unknown; every yes/no
      question of the seed has the same verdict as the code of logbook 138 (main c165642)        100%
  B4  system beats C_random (same candidate pool, same cap) on recall, two-sided sign test   p < 0.05

  python -W ignore tools/living_missing.py --seed 5 --worlds 5 --debug          # development (debug seeds only)
  python -W ignore tools/living_missing.py --seed 47 --worlds 20 --dry-run      # content sha and counts
  python -W ignore tools/living_missing.py --seed 47 --worlds 20 --expect-sha <sha>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import random
import statistics
import sys
import time
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from living_bench import DEBUG_SEEDS, WorldV2                                                        # noqa: E402
from living_open import baseline_verdicts, boot_grammar, sign_test                                 # noqa: E402

RESULTS_DIR = ROOT / "tests_lab" / "resultats" / "living"
KINDS = ("recall", "chain", "chain2")
BASELINE = "c165642"                     # main after logbook 138


def lm(gn):
    return gn.core_modules["living_memory"]


def world_of(seed: int, w: int, sessions: int):
    return WorldV2(seed * 1000 + w, sessions, 5, 3)


def content_sha(seed: int, n: int, sessions: int) -> tuple:
    rows, nf, kinds = [], 0, Counter()
    for w in range(n):
        world = world_of(seed, w, sessions)
        for s, (facts, qs) in enumerate(world.sessions):
            rows.append([w, s, facts, qs])
            nf += len(facts)
            kinds.update(f"{k}:{g}" for k, _q, g in qs)
    sha = hashlib.sha256(json.dumps(["track B", rows], ensure_ascii=False).encode()).hexdigest()[:16]
    return sha, nf, kinds


def item_key(gn, sentence: str):
    """A told sentence -> ("fact", (p, u)) or ("link", (a, b)) as the reader stores it, or None."""
    items = lm(gn)._items_of(sentence)
    if not items:
        return None
    it = items[0]
    if it[0] == "fact":
        import re
        m = re.match(r"^(?:not )?is\((\w+),(\w+)\)$", it[1])
        return ("fact", (m.group(1), m.group(2))) if m else None
    return ("link", (it[1], it[2]))


def tell_all(units: list):
    gn = boot_grammar()
    for s, f in units:
        gn.tell(f, session=s)
    if lm(gn).session < 0:
        gn.new_session()
    return gn


def decides(units: list, extra: tuple, question: str) -> str:
    gn = tell_all(units + [extra])
    try:
        return gn.ask(question)
    finally:
        gn.shutdown()


def run_world(seed: int, w: int, world, debug: bool) -> tuple:
    rng = random.Random(seed * 1000 + w + 700000)
    crng = random.Random(seed * 1000 + w + 800000)
    gn, rows, yn, unk_sizes, told = boot_grammar(), [], [], [], []
    try:
        for s, (facts, qs) in enumerate(world.sessions):
            gn.new_session()
            for f in facts:
                gn.tell(f)
                told.append((s, f))
            for kind, q, gold in qs:
                d = gn.ask(q, detail=True)
                yn.append(d["answer"])
                if gold == "unknown":
                    unk_sizes.append(len(d.get("missing", [])))
                if kind not in KINDS or gold not in ("yes", "no") or not d.get("support"):
                    continue
                removed = rng.choice(d["support"])
                rem = (removed["session"], removed["sentence"])
                kept = list(told)
                kept.remove(next(u for u in kept if u == rem))
                ga = tell_all(kept)
                try:
                    da = ga.ask(q, detail=True)
                    if da["answer"] != "unknown":
                        rows.append({"kind": kind, "ablatable": False, "answer_ablated": da["answer"]})
                        continue
                    key = item_key(ga, rem[1])
                    goal = lm(ga).extractor.extract(q).goals[0]
                    if key and key[0] == "fact" and f"is({key[1][0]},{key[1][1]})" == goal.replace("not ", ""):
                        # the removed sentence is the question itself: it can never be asked (amendment b)
                        rows.append({"kind": kind, "ablatable": False, "answer_ablated": "itself"})
                        continue
                    reqs = da.get("missing", [])
                    keys = [(r["kind"], tuple(r["names"])) for r in reqs]
                    hit = key in keys
                    rank = keys.index(key) + 1 if hit else None
                    # B2: each request, told with the kept sentences, decides (the removed polarity for a 2-polarity link)
                    b2 = []
                    rem_neg = rem[1].startswith("No ")
                    for r in reqs:
                        sent = r["statements"][1] if len(r["statements"]) == 2 and rem_neg else r["statements"][0]
                        b2.append(decides(kept, (s, sent), q) in ("yes", "no"))
                    # amendment (c): a fact request told negated leaves the question unknown
                    neg = []
                    for r in reqs:
                        if r["kind"] == "fact":
                            sent = r["statements"][0].replace(" is a", " is not a").replace(" is an", " is not an")
                            neg.append(decides(kept, (s, sent), q) == "unknown")
                    # controls: C_random from the same candidate pool, same cap; C_shuffle = system order shuffled
                    pool = [(c[0], tuple(c[1])) for c in lm(ga)._missing_candidates(goal)]
                    # logbook 140 (Khaled): C_random draws among the same VERIFIED requests (uncapped), same cap
                    full = [(r["kind"], tuple(r["names"])) for r in lm(ga).missing(q, cap=10 ** 6)]
                    k = len(reqs)
                    cr = crng.sample(full, min(k, len(full)))
                    sh = list(keys)
                    crng.shuffle(sh)
                    row = {"kind": kind, "ablatable": True, "n_req": k, "pool": len(pool), "hit": hit, "rank": rank,
                           "b2_ok": sum(b2), "b2_n": len(b2), "neg_ok": sum(neg), "neg_n": len(neg),
                           "stays_unknown": da["answer"] == "unknown", "c_random_hit": key in cr,
                           "c_shuffle_rank": sh.index(key) + 1 if key in sh else None}
                    rows.append(row)
                    if debug and not (hit and all(b2) and all(neg)):
                        print(f"    DEBUG w{w} s{s} {q} removed {rem} key {key} reqs {keys} b2 {b2} neg {neg}")
                finally:
                    ga.shutdown()
    finally:
        gn.shutdown()
    return rows, yn, unk_sizes


def summarise(rows: list, yn: list, base: list | None, unk_sizes: list) -> dict:
    A = [r for r in rows if r["ablatable"]]
    n = len(A)
    hit = sum(r["hit"] for r in A)
    b2n, b2 = sum(r["b2_n"] for r in A), sum(r["b2_ok"] for r in A)
    negn, neg = sum(r["neg_n"] for r in A), sum(r["neg_ok"] for r in A)
    unk = sum(r["stays_unknown"] for r in A)
    w = sum(r["hit"] and not r["c_random_hit"] for r in A)
    l = sum(r["c_random_hit"] and not r["hit"] for r in A)
    same = None if base is None else sum(a == b for a, b in zip(yn, base))
    sizes = [r["n_req"] for r in A]
    ranks = [r["rank"] for r in A if r["rank"]]
    sranks = [r["c_shuffle_rank"] for r in A if r["c_shuffle_rank"]]
    out = {"ablated": n, "not_ablatable": len(rows) - n,
           "by_kind": {k: {"ablated": sum(r["kind"] == k for r in A), "not_ablatable": sum(r["kind"] == k and not r["ablatable"] for r in rows)} for k in KINDS},
           "B1_recall": [hit, n, round(100 * hit / n, 2) if n else None], "B2_requests_decide": [b2, b2n],
           "B3_stays_unknown": [unk, n], "B3_negated_fact_unknown": [neg, negn],
           "B3_yes_no_same": [same, len(yn)] if base is not None else None,
           "B4_sign_test_vs_C_random": {"system_only": w, "C_random_only": l, "p": sign_test(w, l)},
           "C_random_recall": sum(r["c_random_hit"] for r in A),
           "requests": {"median": statistics.median(sizes) if sizes else None, "mean": round(statistics.mean(sizes), 2) if sizes else None,
                        "max": max(sizes) if sizes else None, "pool_mean": round(statistics.mean(r["pool"] for r in A), 2) if A else None},
           "rank": {"top1": sum(r == 1 for r in ranks), "top3": sum(r <= 3 for r in ranks), "mean": round(statistics.mean(ranks), 2) if ranks else None},
           "rank_C_shuffle": {"top1": sum(r == 1 for r in sranks), "top3": sum(r <= 3 for r in sranks), "mean": round(statistics.mean(sranks), 2) if sranks else None},
           "gold_unknown_missing_sizes": {"n": len(unk_sizes), "mean": round(statistics.mean(unk_sizes), 2) if unk_sizes else None,
                                          "zero": sum(x == 0 for x in unk_sizes)}}
    out["pass"] = {"B1": n > 0 and hit / n >= 0.95, "B2": b2 == b2n, "B3": unk == n and neg == negn and base is not None
                   and same == len(yn) == len(base), "B4": w > l and out["B4_sign_test_vs_C_random"]["p"] < 0.05}
    return out


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--worlds", type=int, default=20)
    ap.add_argument("--sessions", type=int, default=12)
    ap.add_argument("--expect-sha")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--debug", action="store_true")
    ap.add_argument("--no-baseline", action="store_true", help="skip the yes/no comparison (development only)")
    a = ap.parse_args(argv)
    if a.debug and a.seed not in DEBUG_SEEDS:
        raise SystemExit(f"STOP: --debug prints items; only on the debug seeds {DEBUG_SEEDS}")
    sha, nf, kinds = content_sha(a.seed, a.worlds, a.sessions)
    print(f"track B (logbook 139): seed {a.seed}, {a.worlds} worlds x {a.sessions} sessions, {nf} facts, "
          f"{sum(kinds.values())} yes/no questions {dict(sorted(kinds.items()))}, content sha {sha}; 0 API call")
    if a.dry_run:
        return {"sha": sha, "facts": nf, "kinds": dict(kinds)}
    if a.expect_sha and a.expect_sha != sha:
        raise SystemExit(f"STOP: content sha {sha} is not the expected {a.expect_sha}")
    t0, rows, yn, unk = time.time(), [], [], []
    for w in range(a.worlds):
        r, y, u = run_world(a.seed, w, world_of(a.seed, w, a.sessions), a.debug)
        rows += r
        yn += y
        unk += u
    base = None if a.no_baseline else baseline_verdicts(a.seed, a.worlds, a.sessions, BASELINE)
    summ = summarise(rows, yn, base, unk)
    for k, v in summ.items():
        print(f"  {k}: {v}")
    out = {"track": "B", "logbook": 139, "args": vars(a), "content_sha": sha, "facts": nf, "kinds": dict(kinds),
           "result": summ, "seconds": round(time.time() - t0, 1)}
    if not a.debug:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        path = RESULTS_DIR / f"living_missing_seed{a.seed}_{time.strftime('%Y-%m-%d_%H%M%S')}.json"
        path.write_text(json.dumps(out, indent=1), encoding="utf-8")
        print(f"  result: {path.relative_to(ROOT)}")
    return out


if __name__ == "__main__":
    main()

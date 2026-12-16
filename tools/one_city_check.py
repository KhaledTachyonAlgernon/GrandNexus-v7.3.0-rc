"""
Logbook 273: the 'one city at a time' rule on the grammar path (LivingMemory.grammar_one_city, opt-in), measured on
seeded worlds told in the grammar reader's own forms. Offline, 0 API call.

    python -W ignore tools/one_city_check.py --seed 5               # development (5, 11)
    python -W ignore tools/one_city_check.py --seed 103 --measure   # the measurement, once
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import random
import re
import subprocess
import sys
import time
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "tests_lab" / "resultats" / "living"

NAMES = ["Maya", "Nora", "Omar", "Ines", "Hugo", "Sami", "Clara", "Theo", "Yara", "Malik", "Zoe", "Adam", "Rosa", "Ilan",
         "Karim", "Lina", "Paul", "Sara", "Nils", "Jade", "Mila", "Victor", "Alba", "Rayan"]
CITIES = ["Lyon", "Nice", "Lille", "Paris", "Nantes", "Brest", "Metz", "Dijon", "Rennes", "Caen", "Tours", "Pau", "Reims",
          "Vannes", "Arles", "Nancy", "Rouen", "Angers", "Lorient", "Amiens", "Limoges", "Annecy", "Toulon", "Albi"]
KINDS = ("current", "former", "work_with_current", "untold_with_current", "work_no_current", "untold_no_current")


def world(rng: random.Random, sessions: int = 6) -> list:
    people = rng.sample(NAMES, 6)
    housed = people[:4]
    hist = {p: [] for p in people}
    work = {p: None for p in people}
    out = []
    for s in range(sessions):
        facts = []
        if s == 0:
            for p in housed:
                c = rng.choice(CITIES)
                hist[p].append(c)
                facts.append(f"{p} lives in {c}.")
        else:
            for p in rng.sample(housed, rng.choice((1, 2))):
                c = rng.choice([x for x in CITIES if x not in hist[p] and x != work[p]])
                hist[p].append(c)
                facts.append(f"{p} lives in {c}.")
            for p in rng.sample(people, 2):
                if work[p] is None:
                    work[p] = rng.choice([x for x in CITIES if x not in hist[p]])
                    facts.append(f"{p} works in {work[p]}.")
        asks = []
        for p in people:
            cur = hist[p][-1] if hist[p] else None
            if cur:
                asks.append((p, cur, "current", "yes"))
                for c in dict.fromkeys(hist[p][:-1]):
                    if c != cur:
                        asks.append((p, c, "former", "no"))
            if work[p] and work[p] not in hist[p]:
                asks.append((p, work[p], "work_with_current" if cur else "work_no_current", "no" if cur else "unknown"))
            told = set(hist[p]) | {work[p]}
            u = rng.choice([x for x in CITIES if x not in told])
            asks.append((p, u, "untold_with_current" if cur else "untold_no_current", "no" if cur else "unknown"))
        out.append({"facts": facts, "asks": asks})
    return out


def witness(told: list, p: str, c: str) -> str:
    vals = [m.group(1) for t in told for m in [re.fullmatch(rf"{p} lives in (\w+)\.", t)] if m]
    if not vals:
        return "unknown"
    return "yes" if vals[-1] == c else "no"


def run(seed: int, worlds: int = 40) -> dict:
    from grandnexus.cognition.living import LivingMemory
    rng = random.Random(seed)
    ws = [world(rng) for _ in range(worlds)]
    sha = hashlib.sha256(json.dumps(ws, sort_keys=True).encode()).hexdigest()[:16]
    rows = []
    for w, sess in enumerate(ws):
        off, on = LivingMemory(), LivingMemory()
        on.grammar_one_city = True
        told, texts = [], []
        for s, ss in enumerate(sess):
            for lm in (off, on):
                lm.new_session()
                if ss["facts"]:
                    lm.tell(" ".join(ss["facts"]))
            told += ss["facts"]
            if ss["facts"]:
                texts.append(" ".join(ss["facts"]))   # one tell per session: a source is the session's whole text
            for p, c, kind, gold in ss["asks"]:
                q = f"Does {p} live in {c}?"
                d_on = on.ask(q, detail=True)
                a_off = off.ask(q)
                cur_sentence = next((t for t in reversed(texts) if re.search(rf"(^|\. ){p} lives in ", t)), None)
                rows.append({"world": w, "session": s, "kind": kind, "gold": gold, "off": a_off, "on": d_on["answer"],
                             "w": witness(told, p, c), "support_on": [u["sentence"] for u in d_on.get("support", [])],
                             "current_sentence": cur_sentence})
    res = {"seed": seed, "worlds": worlds, "sha": sha, "questions": len(rows)}
    for k in ("off", "on", "w"):
        res[k] = {"right": sum(r[k] == r["gold"] for r in rows),
                  "asserted": sum(r[k] not in (r["gold"], "unknown") for r in rows),
                  "per_kind": {kind: [sum(r[k] == r["gold"] for r in rows if r["kind"] == kind),
                                      sum(r["kind"] == kind for r in rows)] for kind in KINDS}}
    res["always_unknown"] = sum(r["gold"] == "unknown" for r in rows)
    rule = [r for r in rows if r["kind"] in ("work_with_current", "untold_with_current")]
    other = [r for r in rows if r["kind"] not in ("work_with_current", "untold_with_current")]
    k4_bad = [r for r in rows if r["on"] == "no" and r["off"] == "unknown"
              and r["support_on"] != [r["current_sentence"]]]
    res["criteria"] = {"K1": res["on"]["asserted"] == 0,
                       "K2": all(r["on"] == r["gold"] for r in rule), "K2_counts": [sum(r["on"] == r["gold"] for r in rule), len(rule)],
                       "K3": all(r["on"] == r["off"] for r in other), "K3_diff": sum(r["on"] != r["off"] for r in other),
                       "K4": not k4_bad, "K4_rule_answers": sum(r["on"] == "no" and r["off"] == "unknown" for r in rows),
                       "K4_bad": len(k4_bad), "W_equals_ON": sum(r["w"] == r["on"] for r in rows)}
    return res


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--measure", action="store_true")
    a = ap.parse_args(argv)
    if a.seed == 103 and not a.measure:
        raise SystemExit("seed 103 is the measurement (logbook 273): use --measure")
    if a.measure and list(OUT.glob(f"one_city_measure_{a.seed}_*.json")):
        raise SystemExit("already measured")
    t0 = time.time()
    res = run(a.seed)
    res["seconds"] = round(time.time() - t0, 1)
    res["commit"] = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    print(json.dumps({k: res[k] for k in ("seed", "sha", "questions", "off", "on", "w", "always_unknown", "criteria")}, indent=1))
    path = OUT / f"one_city_{'measure' if a.measure else 'dev'}_{a.seed}_{time.strftime('%Y-%m-%d_%H%M%S')}.json"
    path.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(f"written {path.relative_to(ROOT)}")
    return res


if __name__ == "__main__":
    main()

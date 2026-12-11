#!/usr/bin/env python
"""
Hypothesis revision, SANDBOX (logbook 187, pre-registered before this code). Offline, structured facts, 0 API call.
Development seeds 5 and 11 only (seed 67 is in reserve and refused here, like every measured or reserved seed).

One role ("baker"), one quality ("calm"), N = 32 steps per world. At each step a new person is told its role only; each
method records its prediction for "Is Z calm?" BEFORE the fact is revealed; then the fact is told.
Situations (20 worlds each per seed): stable, exception (one), change (durable, other world), trap (two exceptions in a
row, then the regularity returns), noisy (each step an exception with probability 0.2, never durable).
Methods, thresholds fixed in logbook 187:
  current    the living profile unchanged (grammar reader, induction.py over ALL told cases, MIN_CASES 3, T 0.3)
  prototype  the same induction on the current epoch; 3 contradictions in a row (MIN_CASES, inherited) revise the
             hypothesis: it is retired into the history, a new epoch starts at the first case of the run
  window3    majority of the last 3 observations (abstains while fewer than 3)
Criteria (logbook 187): K1 prototype delay < current delay after a change, paired by world, sign test p < 0.05, each
seed; K2 prototype useless revisions <= window3's, summed per situation, in stable, exception, trap and noisy, each seed.

  python -W ignore tools/hypothesis_revision.py --seeds 5 11 --worlds 20
  python -W ignore tools/hypothesis_revision.py --trace-only          # the readable trace (seed 5, world 0 of each situation)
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

from living_bench import DEBUG_SEEDS                                                         # noqa: E402
from living_open import boot_grammar, sign_test                                              # noqa: E402

RESULTS_DIR = ROOT / "tests_lab" / "resultats" / "living"
RESERVED = (67,)
N_STEPS = 32
P_NOISE = 0.2
WINDOW = 3
ROLE, QUALITY = "baker", "calm"
SITUATIONS = ("stable", "exception", "change", "trap", "noisy")
PEOPLE = ("Alice Bob Carol Dave Erin Frank Grace Heidi Ivan Judy Karl Laura Mike Nina Oscar Paula Quinn Rita Sam Tina "
          "Uma Victor Wendy Xavier Yara Zack Abel Bruno Celia Dina Elio Fanny Gael Hugo Ines Jonas Kira Leon Mila Noah "
          "Olga Pablo").split()
METHODS = ("current", "prototype", "window3")


# ---------------------------------------------------------------- worlds (structured facts)
def world_of(seed: int, situation: str, w: int) -> dict:
    rng = random.Random(seed * 1000 + w + 1000 * 1000 * (1 + SITUATIONS.index(situation)))
    pol = rng.random() < 0.5                         # True: "every baker is calm", False: "no baker is calm"
    names = rng.sample(PEOPLE, N_STEPS)
    vals, change_at = [pol] * N_STEPS, None
    if situation == "exception":
        e = rng.randint(8, 20)
        vals[e] = not pol
    elif situation == "trap":
        e = rng.randint(8, 20)
        vals[e] = vals[e + 1] = not pol
    elif situation == "change":
        change_at = rng.randint(10, 14)
        vals = [pol] * change_at + [not pol] * (N_STEPS - change_at)
    elif situation == "noisy":
        vals = [pol if rng.random() >= P_NOISE else not pol for _ in range(N_STEPS)]
    return {"situation": situation, "w": w, "polarity": pol, "change_at": change_at,
            "obs": [(names[i].lower(), ROLE, QUALITY, vals[i]) for i in range(N_STEPS)], "names": names}


def content_sha(worlds: list) -> str:
    h = hashlib.sha256(json.dumps([(x["situation"], x["w"], x["obs"]) for x in worlds]).encode())
    return h.hexdigest()[:16]


# ---------------------------------------------------------------- methods
def yn(pol):
    return None if pol is None else ("yes" if pol else "no")


class Prototype:
    """Revising hypotheses for one (kind, quality): the induction of induction.py on the current epoch; MIN_CASES
    contradictions in a row retire the held hypothesis and open a new epoch at the first case of the run."""

    def __init__(self) -> None:
        from grandnexus.memory.induction import MIN_CASES
        self.k = MIN_CASES
        self.cases: list = []                         # (person, polarity) in the order told
        self.epoch = 0                                # index of the first case of the current epoch
        self.held = None                              # dict from induce, or None
        self.run: list = []                           # people contradicting the held hypothesis, in a row
        self.history: list = []                       # retired hypotheses

    def _induce(self):
        from grandnexus.memory.induction import induce
        from grandnexus.cognition.living import LivingMemory
        cases = {p: ({ROLE}, {QUALITY: v}) for p, v in self.cases[self.epoch:]}
        hs = [h for h in induce(cases, LivingMemory.HYP_T) if h["kind"] == ROLE and h["quality"] == QUALITY]
        return hs[0] if hs else None

    def predict(self):
        return yn(self.held["polarity"]) if self.held else None

    def observe(self, person: str, value: bool) -> list:
        """Adds a case; returns the events ("adopt", "confirm", "doubt cleared", "hesitate", "revise")."""
        ev = []
        self.cases.append((person, value))
        if self.held is None:
            self.held = self._induce()
            if self.held:
                ev.append(("adopt", dict(self.held)))
            return ev
        if value == self.held["polarity"]:
            if self.run:
                ev.append(("doubt cleared", list(self.run)))
            self.run = []
            self.held = self._induce() or self.held      # refresh its counts on the epoch
            ev.append(("confirm", None))
            return ev
        self.run.append(person)
        if len(self.run) < self.k:
            self.held = self._induce() or self.held
            ev.append(("hesitate", list(self.run)))
            return ev
        old = dict(self.held)
        first = len(self.cases) - len(self.run)
        self.history.append({"hypothesis": old, "retired_at_case": len(self.cases) - 1, "because_of": list(self.run)})
        self.epoch, self.run = first, []
        self.held = self._induce()
        ev.append(("revise", {"old": old, "new": dict(self.held) if self.held else None}))
        return ev


class Window:
    def __init__(self, k: int = WINDOW) -> None:
        self.k, self.vals = k, []

    def predict(self):
        if len(self.vals) < self.k:
            return None
        last = self.vals[-self.k:]
        return yn(sum(last) * 2 > self.k)

    def observe(self, value: bool) -> None:
        self.vals.append(value)


def sentence_role(name: str) -> str:
    return f"{name} is a {ROLE}."


def sentence_fact(name: str, value: bool) -> str:
    return f"{name} is {'' if value else 'not '}{QUALITY}."


def hyp_text(h) -> str:
    if not h:
        return "none"
    return f"{'Every' if h['polarity'] else 'No'} {ROLE} is {QUALITY} (support {h['support']}, counter {h['counter']})"


_NAMES: dict = {}


def reader_name(gn, name: str) -> str:
    if name not in _NAMES:
        import re
        g = (gn.core_modules["living_memory"].extractor.extract(f"Is {name} {QUALITY}?").goals or [""])[0]
        m = re.match(r"is\((\w+),", g)
        _NAMES[name] = m.group(1) if m else name.lower()
    return _NAMES[name]


def run_world(world: dict, trace: list | None = None) -> dict:
    gn = boot_grammar()
    lm = gn.core_modules["living_memory"]
    proto, win = Prototype(), Window()
    preds = {m: [] for m in METHODS}
    strict_unknown, cases_match = 0, 0
    try:
        gn.new_session()
        for i, (p, _r, _q, v) in enumerate(world["obs"]):
            name = world["names"][i]
            gn.tell(sentence_role(name))
            d = gn.ask(f"Is {name} {QUALITY}?", detail=True)
            strict_unknown += d["answer"] == "unknown"
            c = d.get("conjecture")
            pc, pp, pw = (c["answer"] if c else None), proto.predict(), win.predict()
            preds["current"].append(pc)
            preds["prototype"].append(pp)
            preds["window3"].append(pw)
            gn.tell(sentence_fact(name, v))
            told = lm.cases()                             # names as the reader writes them (Ines -> ine, logbook 138)
            cases_match += all(told.get(reader_name(gn, world["names"][j]), (set(), {}))[1].get(QUALITY) == o[3]
                               and ROLE in told.get(reader_name(gn, world["names"][j]), (set(), {}))[0]
                               for j, o in enumerate(world["obs"][: i + 1]))
            ev = proto.observe(p, v)
            win.observe(v)
            if trace is not None:
                cur_h = [h for h in lm.hypotheses() if h["kind"] == ROLE and h["quality"] == QUALITY]
                trace.append({"step": i, "name": name, "value": v, "pred": {"current": pc, "prototype": pp, "window3": pw},
                              "current_hyps": [hyp_text(h) for h in cur_h], "proto_events": ev,
                              "proto_held": hyp_text(proto.held), "proto_run": len(proto.run)})
    finally:
        gn.shutdown()
    return {"preds": preds, "strict_unknown": strict_unknown, "cases_match": cases_match,
            "proto_history": [{"old": hyp_text(h["hypothesis"]), "at_step": h["retired_at_case"],
                               "because_of": h["because_of"]} for h in proto.history]}


# ---------------------------------------------------------------- scoring
def score(world: dict, preds: list) -> dict:
    gold = [yn(o[3]) for o in world["obs"]]
    right = sum(p == g for p, g in zip(preds, gold))
    abst = sum(p is None for p in preds)
    given = [p for p in preds if p is not None]
    revisions = sum(a != b for a, b in zip(given, given[1:]))
    useless = revisions if world["change_at"] is None else max(0, revisions - 1)
    out = {"right": right, "wrong": len(preds) - right - abst, "abstain": abst, "revisions": revisions, "useless": useless}
    c = world["change_at"]
    if c is not None:
        new = yn(not world["polarity"])
        d = N_STEPS - c
        for k in range(N_STEPS - c - 1, -1, -1):
            if preds[c + k] != new:
                break
            d = k
        out["delay"] = d
        out["censored"] = preds[-1] != new
    return out


def summarise(results: list) -> dict:
    out = {}
    for sit in SITUATIONS:
        rs = [r for r in results if r["situation"] == sit]
        out[sit] = {}
        for m in METHODS:
            sc = [r["score"][m] for r in rs]
            row = {k: sum(s[k] for s in sc) for k in ("right", "wrong", "abstain", "revisions", "useless")}
            row["predictions"] = N_STEPS * len(rs)
            if sit == "change":
                ds = sorted(s["delay"] for s in sc)
                row["delay_median"] = ds[len(ds) // 2] if len(ds) % 2 else (ds[len(ds) // 2 - 1] + ds[len(ds) // 2]) / 2
                row["delay_mean"] = round(sum(ds) / len(ds), 2)
                row["delay_max"] = max(ds)
                row["censored"] = sum(s["censored"] for s in sc)
            out[sit][m] = row
        out[sit]["strict_unknown"] = sum(r["strict_unknown"] for r in rs)
        out[sit]["strict_questions"] = N_STEPS * len(rs)
        out[sit]["cases_match"] = sum(r["cases_match"] for r in rs)
    ch = [r for r in results if r["situation"] == "change"]
    w = sum(r["score"]["prototype"]["delay"] < r["score"]["current"]["delay"] for r in ch)
    l_ = sum(r["score"]["prototype"]["delay"] > r["score"]["current"]["delay"] for r in ch)
    p = sign_test(w, l_)
    out["K1"] = {"prototype_faster": w, "tied": len(ch) - w - l_, "slower": l_, "p": p, "pass": w > l_ and p < 0.05}
    k2 = {sit: {"prototype": out[sit]["prototype"]["useless"], "window3": out[sit]["window3"]["useless"],
                "pass": out[sit]["prototype"]["useless"] <= out[sit]["window3"]["useless"]}
          for sit in ("stable", "exception", "trap", "noisy")}
    k2["pass"] = all(v["pass"] for v in k2.values())
    out["K2"] = k2
    return out


# ---------------------------------------------------------------- trace
def render_trace(world: dict, tr: list, hist: list) -> str:
    sit = world["situation"]
    head = {"stable": "a stable regularity", "exception": "one isolated exception",
            "change": f"a durable change from step {world['change_at']}", "trap": "two exceptions in a row, then the regularity returns",
            "noisy": "a regularity with about 20% exceptions"}[sit]
    L = [f"=== {sit}: {head} (seed 5, world {world['w']}; one baker per step) ==="]
    prev_cur = None
    for t in tr:
        P = t["pred"]
        told = "calm" if t["value"] else "not calm"
        evs = [e for e in t["proto_events"] if e[0] != "confirm"]
        cur = t["current_hyps"][0] if t["current_hyps"] else "none"
        interesting = evs or P["prototype"] != P["current"] or P["window3"] != P["prototype"] or cur.split(" (")[0] != (prev_cur or "").split(" (")[0]
        if not interesting and t["step"] not in (0, N_STEPS - 1):
            prev_cur = cur
            continue
        mark = lambda x: "-" if x is None else x                                              # noqa: E731
        ok = lambda x: "" if x is None else (" ok" if (x == "yes") == t["value"] else " WRONG")  # noqa: E731
        L.append(f"step {t['step']:2d}  {t['name']} is a baker. Is {t['name']} calm?  predicted: prototype {mark(P['prototype'])}{ok(P['prototype'])}"
                 f" | current {mark(P['current'])}{ok(P['current'])} | window3 {mark(P['window3'])}{ok(P['window3'])}"
                 f"  -> told: {told}")
        for kind, data in evs:
            if kind == "adopt":
                L.append(f"          prototype adopts a conjecture: {hyp_text(data)}")
            elif kind == "hesitate":
                L.append(f"          prototype HESITATES: {len(data)} contradiction(s) in a row ({', '.join(x.capitalize() for x in data)}); keeps predicting with its hypothesis")
            elif kind == "doubt cleared":
                L.append(f"          prototype: doubt cleared, the regularity came back after {len(data)} exception(s) (kept as exceptions)")
            elif kind == "revise":
                L.append(f"          prototype REVISES: retires '{hyp_text(data['old'])}' -> new conjecture '{hyp_text(data['new'])}'")
        if cur.split(" (")[0] != (prev_cur or "").split(" (")[0]:
            L.append(f"          current version now holds: {cur}")
        prev_cur = cur
    L.append(f"end: prototype holds {tr[-1]['proto_held']}; retired: "
             + ("; ".join(f"{h['old']} at step {h['at_step']}" for h in hist) if hist else "none")
             + f"; current version holds {tr[-1]['current_hyps'][0] if tr[-1]['current_hyps'] else 'none'}")
    L.append("All of these are conjectures: the strict answer to every 'Is Z calm?' stayed unknown.")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=list(DEBUG_SEEDS))
    ap.add_argument("--worlds", type=int, default=20)
    ap.add_argument("--trace-only", action="store_true")
    ap.add_argument("--no-save", action="store_true")
    a = ap.parse_args()
    for s in a.seeds:
        if s not in DEBUG_SEEDS or s in RESERVED:
            print(f"FAIL: seed {s} refused (sandbox on the development seeds {DEBUG_SEEDS} only; 67 is reserved)")
            return 1
    traces = []
    for sit in SITUATIONS:
        wd = world_of(5, sit, 0)
        tr: list = []
        r = run_world(wd, tr)
        traces.append(render_trace(wd, tr, r["proto_history"]))
    trace_text = "\n\n".join(traces)
    if a.trace_only:
        print(trace_text)
        return 0
    report = {"logbook": 187, "n_steps": N_STEPS, "p_noise": P_NOISE, "window": WINDOW, "seeds": {}}
    t0 = time.time()
    for seed in a.seeds:
        worlds = [world_of(seed, sit, w) for sit in SITUATIONS for w in range(a.worlds)]
        sha = content_sha(worlds)
        results = []
        for wd in worlds:
            r = run_world(wd)
            results.append({"situation": wd["situation"], "w": wd["w"], "change_at": wd["change_at"],
                            "strict_unknown": r["strict_unknown"], "cases_match": r["cases_match"],
                            "score": {m: score(wd, r["preds"][m]) for m in METHODS}, "proto_history": r["proto_history"]})
        summ = summarise(results)
        report["seeds"][seed] = {"content_sha": sha, "worlds": len(worlds), "summary": summ,
                                 "per_world": [{k: v for k, v in x.items() if k != "proto_history"} | {"proto_revisions": len(x["proto_history"])} for x in results]}
        print(f"\n### seed {seed}  content sha {sha}  ({len(worlds)} worlds, {N_STEPS} predictions each)")
        print(f"{'situation':10s} {'method':10s} right wrong abst  revis useless  delay(med/mean/max, censored)")
        for sit in SITUATIONS:
            for m in METHODS:
                x = summ[sit][m]
                dl = f"  {x['delay_median']}/{x['delay_mean']}/{x['delay_max']}, {x['censored']}" if sit == "change" else ""
                print(f"{sit:10s} {m:10s} {x['right']:5d} {x['wrong']:5d} {x['abstain']:4d}  {x['revisions']:5d} {x['useless']:7d}{dl}")
            print(f"{'':10s} strict answers unknown {summ[sit]['strict_unknown']}/{summ[sit]['strict_questions']}, "
                  f"memory cases = structured facts {summ[sit]['cases_match']}/{summ[sit]['strict_questions']}")
        k1, k2 = summ["K1"], summ["K2"]
        print(f"K1 delay prototype < current: faster {k1['prototype_faster']}, tied {k1['tied']}, slower {k1['slower']}, "
              f"p = {k1['p']:.3g}: {'PASS' if k1['pass'] else 'FAIL'}")
        print("K2 useless revisions prototype <= window3: " + ", ".join(
            f"{s} {k2[s]['prototype']} vs {k2[s]['window3']}" for s in ("stable", "exception", "trap", "noisy"))
            + f": {'PASS' if k2['pass'] else 'FAIL'}")
    report["seconds"] = round(time.time() - t0, 1)
    print(f"\n{report['seconds']} s, 0 API call")
    if not a.no_save:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d_%H%M%S")
        out = RESULTS_DIR / f"hypothesis_revision_{stamp}.json"
        out.write_text(json.dumps(report, indent=1), encoding="utf-8")
        tpath = ROOT / "docs" / "sandbox" / "revision_trace.txt"
        tpath.write_text(trace_text + "\n", encoding="utf-8")
        print(f"saved {out.relative_to(ROOT)} and {tpath.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

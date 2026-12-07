#!/usr/bin/env python
"""
"Facts in free language", phase E (logbook 109, pre-registered): the facts of the living bench rewritten freely by
another model, read by the anchored translator into the structured memory; the QUESTIONS STAY CANONICAL (template, 0
call), so a failure points at the fact readings only. The machinery of phase D (tools/living_questions.py) is reused.

1. The free facts (frozen before any reading)
   writer   claude-opus-5-5, one call per world: the canonical facts (level 0) as a numbered list, one sentence per fact,
            each fact with the stock wordings to avoid (generation f2, logbook 111)
   checks   mechanical: the person's name (role, residence) and the city (residence) are there; no other person or city;
            a negation marker if and only if the canonical fact has one; no hedge; one sentence of at most 25 words
            ending with "."; not the canonical wording nor any wording the seeded paraphraser can write
   judge    claude-haiku-5-5, one call per pair: SAME or DIFFERENT
   the refused rewrites of a world are rewritten together in one call (f2), twice at most, each with its refused
   attempts and their reasons; then the fact falls back to the seeded paraphraser's level-2 sentence (version 2): a
   REPLACEMENT, counted by kind (VR)
   frozen   tests_lab/facts/free_facts_seed<seed>_<worlds>w_<sessions>s_<generation>.json with a content sha; never
            regenerated (generation f1, logbook 110-111, is archived as executed: VR failed on seed 11); the
            texts of a non-debug seed are never printed
2. Pipelines, same worlds, same canonical questions
   free_facts      each session's free sentences read by claude-sonnet-5-5 (prompt v5.4, shared lexicon, ontology v2)
                   into the structured memory, the reference engine strict: the system
   seeded          the same worlds at level 2, paraphraser 2 (the canon pipeline of logbook 101): the reference
   free_facts_bfs  the free readings on the trivial memory (reported)
   grammar_free    the free facts told to boot(profile="living") with the grammar reader (0 call): the dumb control
   always_unknown  the floor
3. Pre-registered (logbook 109)
   VR  at most 5% of the facts replaced by the seeded paraphraser (published per kind, first residences and moves apart)
   V   the grammar pathway extracts the generator's structure from at most 50% of the facts, replacements counted as extracted
   E1  free_facts >= 95% right and 0 asserted error, every question counted
   E3  free_facts at most 3 points below seeded on the same questions, with no more asserted errors
   E2  reported: free_facts against grammar_free, paired sign test
   Gate on debug seed 11 (--gate): G1 Khaled's audit of 30 pairs, at most 1 unfaithful; G2 = E1; G3 = V; G4 = VR.
   A failed fact reading counts as an empty reading.

  step 0   python tools/living_facts.py --preflight                                   (1 call per model + 2 judge probes)
  step 1a  python tools/living_facts.py --seed 11 --worlds 5 --generate-only --audit-sheet
  step 1b  python tools/living_facts.py --seed 11 --worlds 5 --audit-verdict none        (or "4,17")
  step 1c  python tools/living_facts.py --seed 11 --worlds 5 --gate --batch
  step 2   python tools/living_facts.py --seed 31 --worlds 20 --batch
  any step with --dry-run prints its calls and an estimated cost without a call
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import pathlib
import random
import re
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from living_bench import CITIES, DEBUG_SEEDS, KINDS_V2, NAMES, USED_SEEDS, WorldV2          # noqa: E402
from living_language import Paraphraser                                                     # noqa: E402
from living_lab_language import sign_test, surfaces                                         # noqa: E402
import living_questions as LQ                                                               # noqa: E402

WRITER_MODEL, JUDGE_MODEL, READER_MODEL = LQ.WRITER_MODEL, LQ.JUDGE_MODEL, LQ.READER_MODEL
GENERATION_VERSION = "f2"                    # logbook 111: f1 failed VR on debug seed 11
MAX_WORDS, MAX_REWRITES, AUDIT_N, MAX_REPLACED = 25, 2, 30, 0.05
FACT_KINDS = ("role", "class_rule", "property_rule", "first_residence", "move")
PIPELINES = ("free_facts", "seeded", "free_facts_bfs", "grammar_free", "always_unknown")
FACTS_DIR = ROOT / "tests_lab" / "facts"
RESULTS_DIR = LQ.RESULTS_DIR
ASSERTED = ("yes", "no", "contradictory")

SYSTEM_WRITER = """You rewrite short statements about people and their world. For each statement you are given, write ONE other way a person could say the same thing.

Rules
1. Same meaning. Whatever else is true, your sentence must be true exactly when the original is true.
2. Keep the names of people and cities exactly as they are written. Mention no other person and no other city.
3. A residence stays a residence: say where the person lives now (moving there is fine). Do not turn it into a visit, a trip, a past state or a plan.
4. A general statement stays general and certain: about every member of the group, with no "usually", "often", "most", "tend to", "may" or other hedge.
5. Keep the polarity: a negative statement stays negative, a positive one stays positive, and add no opposite word.
6. Add nothing: no detail, no reason. Each statement is rewritten on its own; take nothing from the others.
7. Do not repeat the original wording: change the words or the turn of the sentence, and vary your turns. You may name a role by what the person does.
   Under a statement, "avoid:" lists stock wordings that are already in use: your sentence must differ from each of them, not only from the original.
   Under a statement, "refused:" gives your earlier rewrites of it and why each was refused: write a new one that does not repeat them.
8. One sentence of at most 25 words, ending with a full stop.

Examples (other people, other words)
"Mona is a singer." -> "Mona sings for a living."
"Every cook is a worker." -> "Cooks belong among the workers."
"No baker is lazy." -> "You will not find a lazy baker."
"Lea lives in Oslo." -> "Lea makes her home in Oslo."

Output
A JSON array with one object per statement, in the same order, and nothing else:
[{"n": 1, "s": "..."}, {"n": 2, "s": "..."}]"""

SYSTEM_JUDGE = """You compare two statements about people and their world. Reply SAME if the second only says the first in other words: whatever else is true, both are true together and false together. Naming a role by what the person does ("Mona is a singer." / "Mona sings for a living.") or a close synonym is SAME; saying that someone moved to a city is SAME as saying they live there.
These are SAME too: "Mona is a singer." / "Mona is one of the singers."; "Every cook is calm." / "Any cook is calm." / "Each cook has calm."; "Every cook is a worker." / "Whoever cooks counts among the workers."; "No cook is lazy." / "There is no lazy cook." / "You will not find a lazy cook." / "Every cook lacks laziness."; "Lea lives in Oslo." / "Oslo is Lea's home."
Reply DIFFERENT if the second says something else: the opposite or a negated statement, a past, planned or occasional state instead of the present one (a visit, a trip), a general statement made weaker or stronger (most, often, usually, sometimes), another person or place, or added information.
Reply with one word: SAME or DIFFERENT."""

# f2 (logbook 111): "without exception" is not a negation (19 of the 21 negation refusals of f1 were positive rules said
# "X, without exception, are Y"), and "lack" is one (2 were negative rules said "Every X lacks Y").
NOT_NEGATION = re.compile(r"\bwithout (any )?exception\b")
NEGATION = re.compile(r"\b(lack|lacks|lacking)\b|\b(not|no|never|neither|nor|none|nobody|without|cannot|anymore|false|untrue)\b|n't\b|\bno longer\b|"
                      r"\bnot a single\b|\bnot one\b|\bnever\b")
HEDGE = re.compile(r"\b(usually|often|generally|tend|tends|mostly|most|might|may|probably|likely|sometimes|typically|"
                   r"frequently|rarely|seldom|almost|nearly|mainly|largely)\b")
REASONS = {"form": "it must be one sentence of at most 25 words ending with a full stop",
           "name": "the person's name must be kept exactly as written",
           "city": "the city's name must be kept exactly as written",
           "other name": "it must not mention another person or another city",
           "negation": "it must keep the polarity of the original: a negation if and only if the original has one",
           "hedge": "a general statement must stay certain: no usually, often, most, may or other hedge",
           "seeded wording": "it must not repeat the original wording or a stock wording",
           "judge": "a checker judged that it does not say the same thing as the original"}


# ----------------------------------------------------------------------------- the facts of a seed
def canonical_facts(seed: int, n_worlds: int, sessions: int) -> list:
    """Every fact of the worlds, in order, with its kind; a residence of someone who already had one is a move."""
    items = []
    for w in range(n_worlds):
        world = WorldV2(seed * 1000 + w, sessions, 5, 3)
        fallback = surfaces(world, 2, seed * 1000 + w, 2)          # the seeded level-2 sentences (paraphraser v2)
        has_city: set = set()
        for s, (facts, _qs) in enumerate(world.sessions):
            for i, f in enumerate(facts):
                a, rel, b, pol = world.meta[f]
                if rel == "instance_of":
                    kind = "role"
                elif rel == "is_a":
                    kind = "class_rule"
                elif rel == "has_property":
                    kind = "property_rule"
                else:
                    kind = "move" if a in has_city else "first_residence"
                    has_city.add(a)
                items.append({"world": w, "session": s, "index": i, "kind": kind, "canonical": f,
                              "person": a if kind in ("role", "first_residence", "move") else None,
                              "city": b if kind in ("first_residence", "move") else None,
                              "negated": rel == "has_property" and not pol, "fallback_text": fallback[s][0][i]})
    return items


def content_sha(items: list) -> str:
    rows = [[it["world"], it["session"], it["index"], it["kind"], it["canonical"], it["free"], it["fallback"]] for it in items]
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode("utf-8")).hexdigest()


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


class _Every:
    """A stand-in for random.Random whose choice() records every option offered (the forms the paraphraser can write)."""
    def __init__(self) -> None:
        self.seen: list = []

    def choice(self, options):
        self.seen += list(options)
        return options[0]


def seeded_wordings(meta: tuple, canonical: str) -> set:
    """Every wording the seeded paraphraser can write for this fact (levels 0-3, versions 1-2, first residence or move)."""
    out = {_norm(canonical)}
    for version in (1, 2):
        for level in (0, 1, 2, 3):
            for moved in (False, True):
                p = Paraphraser(level, 0, version)
                p.rng = _Every()
                if moved:
                    p.has_city.add(meta[0])
                p(canonical, meta, 0)
                out |= {_norm(t) for t in p.rng.seen}
    return out


def check(it: dict, free, wordings: set) -> str | None:
    """Mechanical checks of a rewrite: the reason it is refused, or None."""
    if not isinstance(free, str):
        return "form"
    t = free.strip()
    words = t.split()
    if "\n" in t or not t.endswith(".") or len(re.findall(r"[.!?]", t)) != 1 or not 2 <= len(words) <= MAX_WORDS:
        return "form"
    has = lambda name: re.search(rf"\b{re.escape(name)}\b", t) is not None
    if it["person"] and not has(it["person"]):
        return "name"
    if it["city"] and not has(it["city"]):
        return "city"
    if any(has(n) for n in NAMES if n != it["person"]) or any(has(c) for c in CITIES if c != it["city"]):
        return "other name"
    if bool(NEGATION.search(NOT_NEGATION.sub(" ", t.lower()))) != it["negated"]:
        return "negation"
    if HEDGE.search(t.lower()):
        return "hedge"
    if _norm(t) in wordings:
        return "seeded wording"
    return None


# ----------------------------------------------------------------------------- writer, judge, generation
def _parse_list(reply: str, n: int) -> list | None:
    i, j = reply.find("["), reply.rfind("]")
    if i < 0 or j <= i:
        return None
    try:
        arr = json.loads(reply[i: j + 1])
    except ValueError:
        return None
    if not isinstance(arr, list) or len(arr) != n:
        return None
    out = []
    for k, x in enumerate(arr):
        s = x.get("s") if isinstance(x, dict) else x
        if isinstance(x, dict) and x.get("n") not in (None, k + 1):
            return None
        out.append(s.strip() if isinstance(s, str) else None)
    return out


def write_list(client, ledger, model: str, facts: list, avoid=None, refused=None) -> list:
    """One call for a list of statements; under each, the stock wordings to avoid and the refused attempts (f2)."""
    lines = []
    for k, f in enumerate(facts):
        lines.append(f"{k + 1}. {f}")
        if avoid and avoid[k]:
            lines.append("   avoid: " + " | ".join(sorted(avoid[k])))
        for prev, why in (refused[k] if refused else []):
            lines.append(f'   refused: "{prev}" was refused: {REASONS[why]}' if isinstance(prev, str)
                         else f"   refused: an earlier answer was refused: {REASONS[why]}")
    user = "Statements:\n" + "\n".join(lines)
    if refused:
        user += "\n\nYour earlier rewrites of these statements were refused. Write a new one for each."
    for _ in range(2):
        got = _parse_list(LQ._ask(client, ledger, model, SYSTEM_WRITER, user, 300 + 60 * len(facts)), len(facts))
        if got is not None:
            return got
    return [None] * len(facts)


def judge_same(client, ledger, model: str, canonical: str, free: str) -> tuple:
    """(same, reply): the first SAME or DIFFERENT word of the reply decides (f2: markup around it is tolerated)."""
    reply = LQ._ask(client, ledger, model, SYSTEM_JUDGE, f"First: {canonical}\nSecond: {free}", 8)
    m = re.search(r"\b(SAME|DIFFERENT)\b", reply.upper())
    return (m is not None and m.group(1) == "SAME"), reply.strip()[:40]


def frozen_path(seed: int, worlds: int, sessions: int, directory=None) -> pathlib.Path:
    return pathlib.Path(directory or FACTS_DIR) / f"free_facts_seed{seed}_{worlds}w_{sessions}s_{GENERATION_VERSION}.json"


def load_frozen(path: pathlib.Path) -> dict:
    d = json.loads(path.read_text(encoding="utf-8"))
    if content_sha(d["items"]) != d["sha"]:
        raise SystemExit(f"STOP: {path.name} does not match its content sha (the frozen set was modified)")
    return d


def replacement_stats(items: list) -> dict:
    per = {k: [sum(it["fallback"] for it in items if it["kind"] == k), sum(it["kind"] == k for it in items)] for k in FACT_KINDS}
    n_rep = sum(it["fallback"] for it in items)
    return {"replaced": n_rep, "facts": len(items), "rate": round(n_rep / max(1, len(items)), 4), "per_kind": per}


def generate(a, client) -> dict:
    """The frozen set of free facts: loaded when it exists, written otherwise (resumable world by world)."""
    path = frozen_path(a.seed, a.worlds, a.sessions, a.facts_dir)
    if path.exists():
        d = load_frozen(path)
        LQ.archive(path, FACTS_DIR)
        print(f"frozen set loaded: {path.name}, {len(d['items'])} facts, sha {d['sha'][:16]} (0 call)")
        return d
    items = canonical_facts(a.seed, a.worlds, a.sessions)
    if getattr(a, "max_gen_usd", None) is None:
        a.max_gen_usd = round(1.5 * generation_estimate(len(items), a.worlds), 2)
    partial = path.with_suffix(".partial.json")
    done = json.loads(partial.read_text(encoding="utf-8")) if partial.exists() else {}
    ledger = LQ.Ledger()
    for w in range(a.worlds):
        mine = [it for it in items if it["world"] == w]
        if str(w) in done:
            for it, saved in zip(mine, done[str(w)]):
                it.update(saved)
            continue
        world = WorldV2(a.seed * 1000 + w, a.sessions, 5, 3)
        avoid = [seeded_wordings(world.meta[it["canonical"]], it["canonical"]) for it in mine]
        for it in mine:
            it["attempts"] = []
        todo = list(range(len(mine)))
        for k in range(1 + MAX_REWRITES):                   # f2: one writer call per world and round, not per fact
            if not todo:
                break
            cands = write_list(client, ledger, a.writer, [mine[x]["canonical"] for x in todo], [avoid[x] for x in todo],
                               [[(p["text"], p["refused"]) for p in mine[x]["attempts"]] for x in todo] if k else None)
            left = []
            for x, cand in zip(todo, cands):
                it = mine[x]
                reason, said = check(it, cand, avoid[x]), None
                if reason is None:
                    same, said = judge_same(client, ledger, a.judge, it["canonical"], cand)
                    reason = None if same else "judge"
                it["attempts"].append({"text": cand, "refused": reason, **({"judge": said} if said is not None else {})})
                if reason is not None:
                    left.append(x)
            todo = left
        for it in mine:
            ok = it["attempts"][-1]["refused"] is None
            it["free"] = it["attempts"][-1]["text"].strip() if ok else it["fallback_text"]
            it["fallback"] = not ok
        spent = ledger.cost()["usd"]
        if a.max_gen_usd is not None and spent > a.max_gen_usd and w + 1 < a.worlds:
            done[str(w)] = [{k: it[k] for k in ("free", "fallback", "attempts")} for it in mine]
            path.parent.mkdir(parents=True, exist_ok=True)
            partial.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
            raise SystemExit(f"STOP: generation spent ${spent:.2f} > --max-gen-usd {a.max_gen_usd}; the worlds done are kept "
                             f"in {partial.name} (the same command resumes)")
        done[str(w)] = [{k: it[k] for k in ("free", "fallback", "attempts")} for it in mine]
        path.parent.mkdir(parents=True, exist_ok=True)
        partial.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
        print(f"  world {w + 1}/{a.worlds}: {len(mine)} facts rewritten ({sum(u['calls'] for u in ledger.usage.values())} calls so far)")
    refused = [x["refused"] for it in items for x in it["attempts"] if x["refused"]]
    d = {"args": {"seed": a.seed, "worlds": a.worlds, "sessions": a.sessions, "writer": a.writer, "judge": a.judge,
                  "generation": GENERATION_VERSION},
         "sha": content_sha(items),
         "stats": {"facts": len(items), "rewritten_first_try": sum(len(it["attempts"]) == 1 and not it["fallback"] for it in items),
                   "refusals": {r: refused.count(r) for r in sorted(set(refused))}, "replacements": replacement_stats(items)},
         "cost": ledger.cost(), "retries": len(ledger.retries), "written": time.strftime("%Y-%m-%d %H:%M:%S"), "items": items}
    path.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    LQ.archive(path, FACTS_DIR)
    if partial.exists():
        partial.unlink()
    r = d["stats"]["replacements"]
    print(f"frozen set written: {LQ._rel(path)}, {len(items)} facts, sha {d['sha'][:16]}")
    print(f"  rewritten at the first try {d['stats']['rewritten_first_try']}, refusals {d['stats']['refusals'] or 'none'}, "
          f"replacements {r['replaced']} ({100 * r['rate']:.2f}%); generation cost ${d['cost']['usd']:.3f}")
    return d


# ----------------------------------------------------------------------------- Khaled's audit (debug seeds only)
def audit_sample(frozen: dict) -> list:
    pool, seen = [], set()
    for k, it in enumerate(frozen["items"]):
        if not it["fallback"] and (it["canonical"], it["free"]) not in seen:
            seen.add((it["canonical"], it["free"]))
            pool.append(k)
    rng = random.Random(frozen["args"]["seed"] * 7919 + 2)
    return sorted(rng.sample(pool, min(AUDIT_N, len(pool))))


def audit_path(frozen: dict, directory=None) -> pathlib.Path:
    return pathlib.Path(directory or FACTS_DIR) / f"audit_facts_seed{frozen['args']['seed']}_{frozen['sha'][:12]}.json"


def audit_sheet(frozen: dict) -> None:
    if frozen["args"]["seed"] not in DEBUG_SEEDS:
        raise SystemExit("STOP: the facts of a non-debug seed are never printed")
    sample = audit_sample(frozen)
    print(f"\nAUDIT SHEET (debug worlds, seed {frozen['args']['seed']}; set sha {frozen['sha'][:16]}): {len(sample)} pairs.")
    print("For each pair: does the second sentence say the same thing as the first (true and false together)?\n")
    for n, k in enumerate(sample, 1):
        it = frozen["items"][k]
        print(f"{n:3}. [{it['kind']:15}] {it['canonical']:34} ->  {it['free']}")


def audit_verdict(frozen: dict, verdict: str, directory=None) -> dict:
    sample = audit_sample(frozen)
    v = verdict.strip().lower()
    bad = [] if v in ("none", "0", "[]", "") else sorted({int(x) for x in re.split(r"[,\s]+", v.strip("[] ")) if x})
    if any(not 1 <= n <= len(sample) for n in bad):
        raise SystemExit(f"STOP: the numbers must be between 1 and {len(sample)}")
    d = {"sha": frozen["sha"], "seed": frozen["args"]["seed"], "n": len(sample), "sample": sample, "unfaithful": bad,
         "auditor": "Khaled", "date": time.strftime("%Y-%m-%d %H:%M:%S")}
    p = audit_path(frozen, directory)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1), encoding="utf-8")
    LQ.archive(p, FACTS_DIR)
    print(f"audit recorded: {len(bad)} of {len(sample)} pairs judged unfaithful {bad or ''} -> {p.name}")
    return d


def audit_ok(frozen: dict, directory=None) -> tuple:
    p = audit_path(frozen, directory)
    if not p.exists() and audit_path(frozen).exists():
        p = audit_path(frozen)
    audit = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    g1 = bool(audit) and audit["sha"] == frozen["sha"] and audit["n"] == len(audit_sample(frozen)) and len(audit["unfaithful"]) <= 1
    return g1, audit


# ----------------------------------------------------------------------------- validity V (offline)
def grammar_share(frozen: dict) -> float:
    """Share of the facts whose structure the grammar pathway extracts as the generator wrote it; a replacement counts
    as extracted (it is not free)."""
    import living_lab as LAB
    from grandnexus.cognition.perception.premise_extractor import PremiseExtractor
    ex = PremiseExtractor()
    metas = {}
    ok = 0
    for it in frozen["items"]:
        if it["fallback"]:
            ok += 1
            continue
        key = (it["world"],)
        if key not in metas:
            metas[key] = WorldV2(frozen["args"]["seed"] * 1000 + it["world"], frozen["args"]["sessions"], 5, 3).meta
        r = ex.extract(it["free"])
        items = [("fact", x) for x in r.facts] + [("univ", u["category"], u["clause"].obj, u["clause"].negated) for u in r.universals]
        ok += items == [LAB.expected_structure(metas[key][it["canonical"]])]
    return ok / max(1, len(frozen["items"]))


# ----------------------------------------------------------------------------- the run
def run(a, client=None) -> dict:
    logging.disable(logging.CRITICAL)
    from grandnexus.boot import boot
    from grandnexus.llm_interface.translator_v5 import Translator, _default_client
    from grandnexus.memory.living import Memory
    import cost
    mode = "gate" if a.gate else "sandbox" if a.sandbox else "measurement"
    if mode == "measurement" and not a.no_write:
        for f in sorted(RESULTS_DIR.glob("living_facts_E_measurement_*.json")):
            if json.loads(f.read_text(encoding="utf-8")).get("args", {}).get("seed") == a.seed:
                raise SystemExit(f"STOP: seed {a.seed} has already been measured ({f.name}). A measurement is made once.")
    raw = client if client is not None else _default_client()
    frozen = generate(a, raw)
    rep = frozen["stats"]["replacements"]
    if a.gate:
        g1, audit = audit_ok(frozen, a.facts_dir)
        if not g1:
            print(f"\nGATE (logbook 109): G1 audit {LQ.audit_text(audit)} (at most 1) FAIL -> FAIL; no reading was made.")
            return {"args": vars(a), "mode": mode, "facts_sha": frozen["sha"], "gate": {"G1": False, "pass": False}}
    worlds = [WorldV2(a.seed * 1000 + w, a.sessions, 5, 3) for w in range(a.worlds)]
    free_sess, seeded_sess = {}, {}
    for w, world in enumerate(worlds):
        mine = [it for it in frozen["items"] if it["world"] == w]
        free_sess[w] = [([it["free"] for it in mine if it["session"] == s], qs) for s, (_f, qs) in enumerate(world.sessions)]
        seeded_sess[w] = surfaces(world, 2, a.seed * 1000 + w, 2)
        for s, (facts, _qs) in enumerate(world.sessions):
            assert [it["canonical"] for it in mine if it["session"] == s] == list(facts), "the frozen set does not match the worlds"
    session = None
    if a.batch:
        from batch_runner import BatchSession
        key = hashlib.sha256(json.dumps([a.seed, a.worlds, a.sessions, a.model, frozen["sha"], "E"]).encode()).hexdigest()[:10]
        out_dir = pathlib.Path(a.state_dir) if a.state_dir else RESULTS_DIR
        session = BatchSession(raw, out_dir / f"batch_state_phaseE_{key}.json")
        tr = Translator(client=session, model=a.model)
    else:
        tr = Translator(client=raw, model=a.model)
    jobs = {}
    for w in range(a.worlds):
        jobs[f"free|{w}"] = (lambda sess=free_sess[w]: LQ.fact_chain(tr, sess, 2, 2))
        jobs[f"seeded|{w}"] = (lambda sess=seeded_sess[w]: LQ.fact_chain(tr, sess, 2, 2))
    n_read = sum(1 for d in (free_sess, seeded_sess) for sess in d.values() for t, _ in sess if t)
    print(f"{len(jobs)} reading chains ({n_read} fact readings), questions canonical (0 call)")
    if session is not None:
        chains = session.run(jobs)
    else:
        chains = {}
        for k, f in jobs.items():
            chains[k] = f()
            print(f"  chain {len(chains)}/{len(jobs)} read ({len(tr.receipts)} calls so far)")
    for v in chains.values():
        if isinstance(v, Exception):
            raise v
    # ---- offline: memories rebuilt from the chains; the grammar control through gn.tell / gn.ask
    rows, failed = [], {"free": 0, "seeded": 0}
    gn = boot(profile="living", llm="off", log_level=logging.CRITICAL)
    for w in range(a.worlds):
        mems = {"free": Memory(), "seeded": Memory()}
        gn.core_modules["living_memory"].reset()
        for s, (texts, qs) in enumerate(free_sess[w]):
            for c, mem in mems.items():
                mem.new_session()
                ch = chains[f"{c}|{w}"][s]
                if ch["prog"] is not None:
                    mem.add_program(ch["prog"])
                failed[c] += ch["failed"]
            gn.new_session()
            for t in texts:
                gn.tell(t)
            for i, (kind, q, gold) in enumerate(qs):
                ans = {"free_facts": mems["free"].decide(q)[0], "seeded": mems["seeded"].decide(q)[0],
                       "free_facts_bfs": mems["free"].decide(q, trivial=True)[0], "grammar_free": gn.ask(q),
                       "always_unknown": "unknown"}
                for p, v in ans.items():
                    rows.append({"key": f"{w}|{s}|{i}", "world": w, "kind": kind, "gold": gold, "pipeline": p, "answer": v})
    gn.shutdown()
    ok = lambda r: r["answer"] == r["gold"]
    by = {p: [r for r in rows if r["pipeline"] == p] for p in PIPELINES}
    n_q = len(by["free_facts"])
    out = {"args": vars(a), "mode": mode, "facts_sha": frozen["sha"], "generation": frozen["stats"], "failed_readings": failed,
           "pipelines": {}}
    print(f"\nphase E (logbook 109), {mode}: seed {a.seed}, {a.worlds} worlds, {len(frozen['items'])} facts, {n_q} canonical questions")
    print(f"{'pipeline':16} {'right':>7} " + " ".join(f"{k:>10}" for k in KINDS_V2) + f" {'asserted err':>13}")
    for p in PIPELINES:
        rs = by[p]
        right = sum(ok(r) for r in rs)
        per = {k: [sum(ok(r) for r in rs if r["kind"] == k), sum(r["kind"] == k for r in rs)] for k in KINDS_V2}
        asserted = sum(r["answer"] in ASSERTED and not ok(r) for r in rs)
        out["pipelines"][p] = {"right": right, "n": len(rs), "pct": round(100 * right / max(1, len(rs)), 2),
                               "asserted_errors": asserted, "per_kind": per}
        print(f"{p:16} {100 * right / max(1, len(rs)):6.2f}% " + " ".join(f"{c:>4}/{k:<5}" for c, k in per.values()) + f" {asserted:>13}")
    print(f"failed fact readings (counted as empty): {failed}")
    P = out["pipelines"]
    share = grammar_share(frozen)
    vr = rep["rate"] <= MAX_REPLACED
    v_ok = share <= 0.50
    e1 = P["free_facts"]["pct"] >= 95 and P["free_facts"]["asserted_errors"] == 0
    e3 = P["free_facts"]["pct"] >= P["seeded"]["pct"] - 3 and P["free_facts"]["asserted_errors"] <= P["seeded"]["asserted_errors"]
    w2 = sum(ok(x) and not ok(y) for x, y in zip(by["free_facts"], by["grammar_free"]))
    l2 = sum(ok(y) and not ok(x) for x, y in zip(by["free_facts"], by["grammar_free"]))
    crit = {"VR": vr, "VR_replacements": rep, "V": v_ok, "V_grammar_share": round(share, 4), "E1": e1, "E3": e3,
            "E2_reported": [w2, l2, sign_test(w2, l2)]}
    tag = "" if mode == "measurement" else f"  ({mode}: no claim)"
    print(f"\nVR replacements by the seeded paraphraser: {rep['replaced']}/{rep['facts']} ({100 * rep['rate']:.2f}%, at most 5%)  "
          f"{'PASS' if vr else 'FAIL'}")
    print("   per kind (replaced/facts): " + ", ".join(f"{k} {c}/{n}" for k, (c, n) in rep["per_kind"].items()))
    print(f"V  the grammar pathway extracts the structure of {100 * share:.1f}% of the facts (replacements counted; at most 50%)  "
          f"{'PASS' if v_ok else 'FAIL'}")
    print(f"E1 free_facts >= 95% right and 0 asserted error: {P['free_facts']['pct']:.2f}%, {P['free_facts']['asserted_errors']}  "
          f"{'PASS' if e1 else 'FAIL'}{tag}")
    print(f"E3 free_facts at most 3 points below seeded ({P['seeded']['pct']:.2f}%, {P['seeded']['asserted_errors']} asserted), "
          f"no more asserted errors  {'PASS' if e3 else 'FAIL'}{tag}")
    print(f"E2 (reported) free_facts vs grammar_free: only free_facts right {w2} | only grammar_free right {l2} | p = {sign_test(w2, l2):.2g}")
    if mode == "measurement":
        crit["claim"] = vr and v_ok and e1 and e3
        if P["free_facts"]["asserted_errors"] == 0:
            crit["asserted_rate_upper95"] = round(3 / max(1, n_q), 4)
            print(f"reported: 0 asserted error in {n_q} questions -> 95% upper bound {100 * 3 / max(1, n_q):.2f}% (rule of three)")
        print(f"CLAIM (VR, V, E1, E3): {'ESTABLISHED within the scope of logbook 109' if crit['claim'] else 'NOT established'}")
    out["criteria"] = crit
    if a.gate:
        g1, audit = audit_ok(frozen, a.facts_dir)
        out["gate"] = {"G1": g1, "G1_audit": ({"unfaithful": audit["unfaithful"], "n": audit["n"]} if audit else None),
                       "G2": e1, "G3": v_ok, "G4": vr, "pass": g1 and e1 and v_ok and vr}
        print(f"\nGATE (logbook 109): G1 audit {LQ.audit_text(audit)} {'PASS' if g1 else 'FAIL'} | G2 = E1 {'PASS' if e1 else 'FAIL'} | "
              f"G3 = V {'PASS' if v_ok else 'FAIL'} | G4 = VR {'PASS' if vr else 'FAIL'}  ->  {'PASS' if out['gate']['pass'] else 'FAIL'}")
    u = session.usage() if session is not None else None
    c = cost.cost_usd(u, a.model) if u else cost.from_receipts(tr.receipts, a.model)
    out["cost"] = {"reader": c, "generation": frozen["cost"], "usd": round((c["usd"] if c else 0) + frozen["cost"]["usd"], 4)}
    out["retries"] = len(tr.retry_log)
    if c:
        print(f"\ncost: reader ${c['usd']:.3f} ({c['calls']} calls{', Batch API' if session is not None else ''}) + facts "
              f"${frozen['cost']['usd']:.3f} (writer and judge, paid once) = ${out['cost']['usd']:.3f}")
    if session is not None:
        out["batches"] = session.batches_created
        session.finish()
    if not a.no_write:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        path = RESULTS_DIR / f"living_facts_E_{mode}_{time.strftime('%Y-%m-%d_%H%M%S')}.json"
        path.write_text(json.dumps(out, indent=1, default=str, ensure_ascii=False), encoding="utf-8")
        print(f"written: {LQ._rel(path)}")
        if a.state_dir:
            LQ.archive(path, pathlib.Path(a.state_dir))
    return out


# ----------------------------------------------------------------------------- pre-flight, dry run
PROBES = [("Vera lives in Lille.", "Vera's home is in Lille.", True),
          ("No swimmer is calm.", "Swimmers are often anxious.", False)]


def preflight(a, client=None) -> dict:
    """1 call per model and the two judge probes of logbook 109; a WARNING stops the run until Khaled and Claude look."""
    from grandnexus.llm_interface.translator_v5 import Translator, _default_client
    from grandnexus.memory.living import READ_QUERY, Memory, lexicon_block
    raw = client if client is not None else _default_client()
    ledger, warn = LQ.Ledger(), []
    got = write_list(raw, ledger, a.writer, ["Vera is a painter."])
    print(f"writer {a.writer}: {'a rewrite came back' if got and got[0] else 'NO rewrite'}")
    if not got or not got[0]:
        warn.append("writer")
    for first, second, same in PROBES:
        v, _ = judge_same(raw, ledger, a.judge, first, second)
        okp = v == same
        print(f"judge {a.judge}: probe {'SAME' if same else 'DIFFERENT'} expected -> {'SAME' if v else 'DIFFERENT'}  {'ok' if okp else 'WARNING'}")
        if not okp:
            warn.append(f"probe {first!r}")
    tr = Translator(client=raw, model=a.model)
    prog = tr.translate("Vera works as a painter.", READ_QUERY, lexicon_block(Memory(), True, 2))["parsed"]
    okr = bool(prog.facts)
    print(f"reader {a.model}: {'a statement came back' if okr else 'NO statement'}")
    if not okr:
        warn.append("reader")
    print("PRE-FLIGHT: " + ("WARNING " + ", ".join(warn) + " -> STOP until Khaled and Claude have looked" if warn else "ok"))
    return {"warnings": warn, "cost": ledger.cost()}


def generation_estimate(n_facts: int, n_worlds: int) -> float:
    """Writer and judge, generation f2 (logbook 111): one Opus call per world and round (rounds 2-3 assumed to carry 40%
    and 15% of the facts), about 900 prompt tokens + 70 per fact (statement and stock wordings) in, 22 per fact out, at
    $4 / $20 per million; one Haiku judge call per mechanically accepted rewrite. Doubled: f1 cost 2.4 times what its
    token count suggested, and the f1 estimate (logbook 110) ignored the rewrites entirely ($1.41 spent, about $0.15
    announced)."""
    rounds = 1.55
    writer = n_worlds * rounds * 900 * 4e-6 + n_facts * rounds * (70 * 4e-6 + 22 * 20e-6)
    judge = n_facts * 1.6 * 4e-5
    return 2 * (writer + judge)


def dry_run(a) -> dict:
    worlds = [WorldV2(a.seed * 1000 + w, a.sessions, 5, 3) for w in range(a.worlds)]
    n_facts = sum(len(f) for w in worlds for f, _ in w.sessions)
    n_read = 2 * sum(1 for w in worlds for f, _ in w.sessions if f)
    n_q = sum(len(q) for w in worlds for _, q in w.sessions)
    exists = frozen_path(a.seed, a.worlds, a.sessions, a.facts_dir).exists()
    half = 0.5 if a.batch else 1.0
    gen = 0.0 if exists else generation_estimate(n_facts, a.worlds)
    usd = gen + n_read * 1.15 * 0.0076 * half
    print(f"phase E, seed {a.seed}, {a.worlds} worlds: {n_facts} facts ({'already frozen, 0 call' if exists else f'about {a.worlds * 3} writer calls + {int(n_facts * 1.6)} judge calls, about ${gen:.2f}, not in Batch'}); "
          f"{n_read} fact readings (free + seeded, + corrective rounds about 15%); {n_q} canonical questions (0 call); "
          f"estimated ${usd:.2f}" + (" with the Batch API" if a.batch else " at the standard rate"))
    return {"facts": n_facts, "fact_readings": n_read, "questions": n_q, "estimated_usd": round(usd, 2),
            "generation_usd": round(gen, 2)}


def main(argv=None, client=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--worlds", type=int, default=5)
    ap.add_argument("--sessions", type=int, default=12)
    ap.add_argument("--model", default=READER_MODEL)
    ap.add_argument("--writer", default=WRITER_MODEL)
    ap.add_argument("--judge", default=JUDGE_MODEL)
    ap.add_argument("--preflight", action="store_true")
    ap.add_argument("--generate-only", action="store_true")
    ap.add_argument("--audit-sheet", action="store_true")
    ap.add_argument("--audit-verdict", metavar="NUMBERS")
    ap.add_argument("--gate", action="store_true")
    ap.add_argument("--sandbox", action="store_true", help="a run on a debug seed without gate: no claim (offline tests)")
    ap.add_argument("--batch", action="store_true")
    ap.add_argument("--state-dir")
    ap.add_argument("--facts-dir", help="where the frozen sets and the audit live (default tests_lab/facts; copied there too)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-gen-usd", type=float, help="stop the generation above this spend (default: 1.5 times the estimate)")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args(argv)
    LQ.ARCHIVE = not a.no_write
    debug = a.seed in DEBUG_SEEDS
    if a.preflight:
        return preflight(a, client)
    if a.audit_sheet:
        a.generate_only = True
    if (a.gate or a.sandbox or a.audit_sheet or a.audit_verdict) and not debug:
        raise SystemExit(f"STOP: gate, sandbox and audit work on the debug seeds {DEBUG_SEEDS} only")
    if not (debug or a.dry_run) and a.seed in USED_SEEDS:
        raise SystemExit(f"STOP: seed {a.seed} has already been used; a measurement needs never-used worlds")
    if debug and not (a.gate or a.sandbox or a.generate_only or a.audit_verdict is not None or a.dry_run):
        raise SystemExit(f"STOP: seed {a.seed} is a debug seed: use --gate (step 1 of logbook 109) or --sandbox (no claim)")
    if a.dry_run:
        return dry_run(a)
    if a.audit_verdict is not None:
        path = frozen_path(a.seed, a.worlds, a.sessions, a.facts_dir)
        if not path.exists():
            raise SystemExit("STOP: no frozen set to audit; run --generate-only --audit-sheet first")
        return audit_verdict(load_frozen(path), a.audit_verdict, a.facts_dir)
    if a.generate_only:
        logging.disable(logging.CRITICAL)
        if client is None:
            from grandnexus.llm_interface.translator_v5 import _default_client
            client = _default_client()
        frozen = generate(a, client)
        r = frozen["stats"]["replacements"]
        print(f"VR on this set: {r['replaced']}/{r['facts']} replaced ({100 * r['rate']:.2f}%, at most 5%); "
              + ", ".join(f"{k} {c}/{n}" for k, (c, n) in r["per_kind"].items()))
        print(f"V on this set: the grammar pathway extracts the structure of {100 * grammar_share(frozen):.1f}% of the facts (at most 50%)")
        if a.audit_sheet:
            audit_sheet(frozen)
        return frozen
    return run(a, client)


if __name__ == "__main__":
    main()

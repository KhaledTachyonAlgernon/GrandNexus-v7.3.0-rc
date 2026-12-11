#!/usr/bin/env python
"""
Track L (logbook 102, pre-registered): the living boot profile, gn.tell / gn.ask, against the bench's own memory.
Offline, 0 API call. Nothing of the worlds is printed (only counts, tallies and the content sha).

Data
  (a) world v2, --seed (37 for the measurement), --worlds x --sessions, 5 facts and 3 questions per session, canonical
      facts (level 0) and canonical questions; frozen by content sha (--dry-run prints it; --expect-sha refuses another)
  (b) the debug seeds 5 and 11 (--translator-worlds worlds each), level 2, paraphraser 2, ontology 2, read by the scripted
      translator of tests_lab/scripted_translator.py
Per world of (a)
  reference   tools/living_lab.py's run_world, graph+episodic, run directly (as in logbook 79-80)
  profile     boot(profile="living"): each session gn.new_session(), each fact gn.tell(sentence), each question
              gn.ask(question, pipeline) for structured (the system), concat, latest, always_unknown (the controls)
  restart     a second boot: sessions 1-6 told and asked, gn.save, gn.shutdown, a new boot, gn.load, sessions 7-12
Per world of (b)
  references  living_lab_language.lexicon_chain (llm_lexicon, logbook 88-89) and living_questions' canon pipeline
              (fact_chain, the memory rebuilt from its programs, Memory.decide), each with its own scripted translator
  profile     boot(profile="living", living_reader="translator") with the scripted translator: gn.tell(session text), gn.ask
Criteria (logbook 102)
  L1  on (a), structured = the reference on 100% of the questions, >= 99% right, 0 asserted error
  L2  on (a), the restart gives the verdicts of the run without restart on 100% of the questions of sessions 7-12
  L3  tools/boot_profiles.py: its four PASS + the living profile's PASS (boot < 0.5 s, no thread left, L1-L2 on 2 debug worlds
      asked of the booted instance itself, in lab and in live mode: logbook 104)
  L4  on (b), the profile = both references on 100% of the questions
  L5  on (a), structured beats concat on asserted errors: paired sign test on the questions where exactly one of them
      asserts an error, p < 0.05

  python tools/living_profile.py --seed 37 --worlds 40 --sessions 12 --dry-run
  python tools/living_profile.py --seed 37 --worlds 40 --sessions 12 --expect-sha <sha of the dry run>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import pathlib
import sys
import shutil
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from living_bench import DEBUG_SEEDS, KINDS_V2, USED_SEEDS, WorldV2                         # noqa: E402

PIPELINES = ("structured", "concat", "latest", "always_unknown")
RESULTS_DIR = ROOT / "tests_lab" / "resultats" / "living"
ASSERTED = ("yes", "no", "contradictory")


def content_sha(seed: int, n_worlds: int, sessions: int) -> tuple:
    """Content sha of the data (a): every fact and every (kind, question, gold), in order. Returns (sha, facts, questions)."""
    rows, nf, nq = [], 0, 0
    for w in range(n_worlds):
        world = WorldV2(seed * 1000 + w, sessions, 5, 3)
        for s, (facts, qs) in enumerate(world.sessions):
            rows.append([w, s, list(facts), [list(q) for q in qs]])
            nf += len(facts)
            nq += len(qs)
    return hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()[:16], nf, nq


def _boot(**kw):
    from grandnexus.boot import boot
    return boot(log_level=logging.CRITICAL, llm="off", profile="living", living_config="legacy", **kw)  # logbook 186


def profile_world(world, pipelines=PIPELINES, restart_after: int | None = None, boot_kw=None, gn=None) -> list:
    """Tell / ask through boot(profile="living") on one world; [(session, kind, question, gold, {pipeline: verdict})].
    restart_after=k: save after session k (1-based), shut down, boot again (same boot_kw), load, go on.
    gn: ask an instance already booted (for instance in live mode, tools/boot_profiles.py): its living memory is reset
    first and the instance is left running (without restart_after) for its owner to shut down (logbook 104)."""
    boot_kw = boot_kw or {}
    own = gn is None
    if own:
        gn = _boot(**boot_kw)
    else:
        gn.core_modules["living_memory"].reset()
    out = []
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="living_"))
    for s, (facts, questions) in enumerate(world.sessions):
        if restart_after is not None and s == restart_after:
            gn.save(tmp / "memory.json")
            gn.shutdown()
            gn, own = _boot(**boot_kw), True
            gn.load(tmp / "memory.json")
        gn.new_session()
        for f in facts:
            gn.tell(f)
        for kind, q, gold in questions:
            out.append((s, kind, q, gold, {p: gn.ask(q, pipeline=p) for p in pipelines}))
    if own:
        gn.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)          # logbook 105: no temporary folder left behind
    return out


def same_questions(a: list, b: list) -> bool:
    """Two runs saw exactly the same questions, in the same order (logbook 104: checked before any pairing)."""
    return len(a) == len(b) and all(x[:4] == y[:4] for x, y in zip(a, b))


def lab_reference(world, extractor, reasoner) -> list:
    """tools/living_lab.py run directly: the graph+episodic verdict of every question, in order."""
    import living_lab as LAB
    rows, _fid = LAB.run_world(world, extractor, reasoner)
    return [(r["kind"], r["gold"], r["answer"]) for r in rows if r["pipeline"] == "graph+episodic"]


def check_a(seed: int, n_worlds: int, sessions: int, restart_after: int = 6, log=print) -> dict:
    """L1, L2, L5 on the data (a); also used on debug worlds by tools/boot_profiles.py."""
    from grandnexus.cognition.perception.premise_extractor import PremiseExtractor
    from grandnexus.cognition.reasoning.text_reasoner import TextReasoner
    extractor, reasoner = PremiseExtractor(), TextReasoner()
    rows, restart = [], {"n": 0, "same": 0, "worlds_not_paired": 0}
    for w in range(n_worlds):
        world = WorldV2(seed * 1000 + w, sessions, 5, 3)
        ref = lab_reference(world, extractor, reasoner)
        run = profile_world(world)
        assert len(ref) == len(run) and [(k, g) for k, g, _a in ref] == [(x[1], x[3]) for x in run], \
            "the reference and the profile did not see the same questions"
        again = profile_world(world, pipelines=PIPELINES, restart_after=restart_after)
        paired = same_questions(run, again)          # logbook 104: never zip runs of different lengths or questions
        if not paired:
            restart["worlds_not_paired"] += 1
        for i, ((s, kind, _q, gold, ans), (_k, _g, r)) in enumerate(zip(run, ref)):
            rows.append({"world": w, "session": s, "kind": kind, "gold": gold, "reference": r, **ans})
            if s >= restart_after:
                restart["n"] += 1
                restart["same"] += paired and again[i][4] == ans
        if log and (w + 1) % 10 == 0:
            log(f"  (a) {w + 1}/{n_worlds} worlds")
    return {"rows": rows, "restart": restart}


def check_instance(gn, seed: int, n_worlds: int, sessions: int, boot_kw: dict, restart_after: int = 6) -> dict:
    """The living check of tools/boot_profiles.py (L3), asked of the booted instance itself (lab or live mode,
    logbook 104): on debug worlds, gn's own tell / ask against tools/living_lab.py's graph+episodic, and a restart
    booted with the same boot_kw (same mode) against gn's answers."""
    from grandnexus.cognition.perception.premise_extractor import PremiseExtractor
    from grandnexus.cognition.reasoning.text_reasoner import TextReasoner
    extractor, reasoner = PremiseExtractor(), TextReasoner()
    out = {"n": 0, "agree": 0, "restart_n": 0, "restart_same": 0, "not_paired": 0}
    for w in range(n_worlds):
        world = WorldV2(seed * 1000 + w, sessions, 5, 3)
        ref = lab_reference(world, extractor, reasoner)
        run = profile_world(world, pipelines=("structured",), gn=gn)
        again = profile_world(world, pipelines=("structured",), restart_after=restart_after, boot_kw=boot_kw)
        ok_ref = len(ref) == len(run) and [(k, g) for k, g, _a in ref] == [(x[1], x[3]) for x in run]
        ok_again = same_questions(run, again)
        out["not_paired"] += (not ok_ref) + (not ok_again)
        for i, x in enumerate(run):
            out["n"] += 1
            out["agree"] += ok_ref and x[4]["structured"] == ref[i][2]
            if x[0] >= restart_after:
                out["restart_n"] += 1
                out["restart_same"] += ok_again and again[i][4] == x[4]
    gn.core_modules["living_memory"].reset()
    return out


def check_b(seeds=DEBUG_SEEDS, n_worlds: int = 5, sessions: int = 12, log=print) -> dict:
    """L4 on the data (b): the translator reader with the scripted translator against the two references."""
    sys.path.insert(0, str(ROOT / "tests_lab"))
    import grandnexus.llm_interface.translator_v5 as T
    import living_llm as B
    from living_lab_language import lexicon_chain, surfaces
    from living_questions import fact_chain
    from scripted_translator import Scripted
    T.SLEEP = lambda s: None
    n, same_llm, same_canon, right, diffs = 0, 0, 0, 0, []
    for seed in seeds:
        for w in range(n_worlds):
            world = WorldV2(seed * 1000 + w, sessions, 5, 3)
            sess = surfaces(world, 2, seed * 1000 + w, 2)
            ref1 = lexicon_chain(T.Translator(client=Scripted()), sess, 2)["answers"]
            chain = fact_chain(T.Translator(client=Scripted()), sess, 2, 2)
            mem, ref2 = B.Memory(), []
            for s, (_texts, qs) in enumerate(sess):
                mem.new_session()
                if chain[s]["prog"] is not None:
                    mem.add_program(chain[s]["prog"])
                ref2 += [mem.decide(q)[0] for _k, q, _g in qs]
            gn = _boot(living_reader="translator", nx_translator=T.Translator(client=Scripted()))
            got, golds = [], [g for _t, qs in sess for _k, _q, g in qs]
            for texts, qs in sess:
                gn.new_session()
                if texts:
                    gn.tell(" ".join(texts))
                got += [gn.ask(q) for _k, q, _g in qs]
            gn.shutdown()
            for i, g in enumerate(got):
                n += 1
                same_llm += g == ref1[i]["llm_lexicon"][0]
                same_canon += g == ref2[i]
                right += g == golds[i]
                if g != ref1[i]["llm_lexicon"][0] or g != ref2[i]:
                    diffs.append(f"{seed}|{w}|{i}")
        if log:
            log(f"  (b) seed {seed}: {n_worlds} worlds read by the scripted translator")
    return {"n": n, "right": right, "same_llm_lexicon": same_llm, "same_canon": same_canon, "differences": diffs[:20]}


def sign_test(w: int, l: int) -> float:
    from math import comb
    k = w + l
    return 1.0 if k == 0 else min(1.0, 2 * sum(comb(k, i) for i in range(0, min(w, l) + 1)) / 2 ** k)


def summarise(rows: list) -> dict:
    out = {}
    for p in ("reference",) + PIPELINES:
        right = sum(r[p] == r["gold"] for r in rows)
        asserted = sum(r[p] in ASSERTED and r[p] != r["gold"] for r in rows)
        per = {k: [sum(r[p] == r["gold"] for r in rows if r["kind"] == k), sum(r["kind"] == k for r in rows)] for k in KINDS_V2}
        out[p] = {"right": right, "n": len(rows), "pct": round(100 * right / max(1, len(rows)), 2),
                  "asserted_errors": asserted, "per_kind": per}
    return out


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=5)
    ap.add_argument("--worlds", type=int, default=40)
    ap.add_argument("--sessions", type=int, default=12)
    ap.add_argument("--translator-worlds", type=int, default=5, help="worlds per debug seed for L4 (data b)")
    ap.add_argument("--expect-sha", help="refuse to run if the content sha of the data (a) differs")
    ap.add_argument("--dry-run", action="store_true", help="print the content sha and the counts, run nothing")
    ap.add_argument("--skip-boot-profiles", action="store_true", help="offline tests only: L3 not run")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args(argv)
    logging.disable(logging.CRITICAL)
    debug = a.seed in DEBUG_SEEDS
    if not debug and a.seed in USED_SEEDS:
        raise SystemExit(f"STOP: seed {a.seed} is already used (tools/living_bench.py USED_SEEDS); never measure on it again")
    sha, nf, nq = content_sha(a.seed, a.worlds, a.sessions)
    print(f"track L (logbook 102): data (a) world v2, seed {a.seed}, {a.worlds} worlds x {a.sessions} sessions: "
          f"{nf} facts, {nq} questions, content sha {sha}; data (b) debug seeds {', '.join(map(str, DEBUG_SEEDS))}, "
          f"{a.translator_worlds} worlds each, scripted translator; 0 API call")
    if a.dry_run:
        return {"sha": sha, "facts": nf, "questions": nq}
    if a.expect_sha and a.expect_sha != sha:
        raise SystemExit(f"STOP: content sha {sha} is not the expected {a.expect_sha}")
    if not debug and not a.no_write:
        for f in sorted(RESULTS_DIR.glob("living_profile_L_*.json")):
            if json.loads(f.read_text(encoding="utf-8")).get("args", {}).get("seed") == a.seed:
                raise SystemExit(f"STOP: seed {a.seed} has already been measured ({f.name}). A measurement is made once.")
    t0 = time.time()
    A = check_a(a.seed, a.worlds, a.sessions)
    rows = A["rows"]
    summ = summarise(rows)
    agree = sum(r["structured"] == r["reference"] for r in rows)
    Bres = check_b(n_worlds=a.translator_worlds, sessions=a.sessions)
    L3 = None
    if not a.skip_boot_profiles:
        import boot_profiles
        print("\nL3: tools/boot_profiles.py (five profile x mode workers)")
        bp = boot_profiles.main(["--no-write"])
        L3 = {k: v["pass"] for k, v in bp["criteria"].items()}
    is_err = lambda r, p: r[p] in ASSERTED and r[p] != r["gold"]
    w5 = sum(is_err(r, "concat") and not is_err(r, "structured") for r in rows)
    l5 = sum(is_err(r, "structured") and not is_err(r, "concat") for r in rows)
    p5 = sign_test(w5, l5)
    st = summ["structured"]
    crit = {
        "L1": agree == len(rows) and st["pct"] >= 99 and st["asserted_errors"] == 0,
        "L2": A["restart"]["same"] == A["restart"]["n"] and A["restart"]["n"] > 0 and A["restart"]["worlds_not_paired"] == 0,
        "L3": None if L3 is None else all(L3.values()) and "living profile" in L3,
        "L4": Bres["same_llm_lexicon"] == Bres["n"] and Bres["same_canon"] == Bres["n"] and Bres["n"] > 0,
        "L5": w5 > l5 and p5 < 0.05,
    }
    print(f"\n{len(rows)} questions, {time.time() - t0:.0f} s")
    print(f"{'pipeline':16} {'right':>7} " + " ".join(f"{k:>10}" for k in KINDS_V2) + f" {'asserted err':>13}")
    for p in ("reference",) + PIPELINES:
        s = summ[p]
        print(f"{p:16} {s['pct']:6.2f}% " + " ".join(f"{c:>4}/{k:<5}" for c, k in s["per_kind"].values()) + f" {s['asserted_errors']:>13}")
    floor = 100 * sum(r["gold"] == "unknown" for r in rows) / max(1, len(rows))
    print(f"\nL1 agreement with the reference: {agree}/{len(rows)}; structured {st['pct']:.2f}% right, {st['asserted_errors']} asserted"
          f" -> {'PASS' if crit['L1'] else 'FAIL'}")
    print(f"L2 restart after session 6: {A['restart']['same']}/{A['restart']['n']} questions of sessions 7-{a.sessions} identical, {A['restart']['worlds_not_paired']} world(s) not paired"
          f" -> {'PASS' if crit['L2'] else 'FAIL'}")
    print(f"L3 boot_profiles: {L3} -> {'not run' if crit['L3'] is None else 'PASS' if crit['L3'] else 'FAIL'}")
    print(f"L4 translator reader (scripted): {Bres['same_llm_lexicon']}/{Bres['n']} = llm_lexicon, {Bres['same_canon']}/{Bres['n']} = canon ({Bres['right']} right)"
          f" -> {'PASS' if crit['L4'] else 'FAIL'}")
    print(f"L5 asserted errors, structured vs concat: only concat {w5} | only structured {l5} | sign test p = {p5:.2g}"
          f" -> {'PASS' if crit['L5'] else 'FAIL'}")
    print(f"(always-unknown floor {floor:.2f}%)")
    out = {"args": vars(a), "content_sha": sha, "facts": nf, "questions": len(rows), "summary": summ,
           "agreement": {"same": agree, "n": len(rows)}, "restart": A["restart"], "translator": Bres, "boot_profiles": L3,
           "L5": {"only_concat_asserted": w5, "only_structured_asserted": l5, "p": p5}, "floor_pct": round(floor, 2),
           "criteria": crit, "claim": all(v is True for v in crit.values())}
    print(f"\nclaim (logbook 102): {'ESTABLISHED' if out['claim'] else 'NOT established'}")
    if not a.no_write:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        path = RESULTS_DIR / f"living_profile_L_{time.strftime('%Y-%m-%d_%H%M%S')}.json"
        path.write_text(json.dumps(out, indent=1), encoding="utf-8")
        print(f"written: {path.relative_to(ROOT)}")
    return out


if __name__ == "__main__":
    main()

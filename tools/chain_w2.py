"""Witness W' (logbook 293): the direct LLM witness of n°289 given the set's own conventions, on the set of n°291.

n°292 left the CH vs W gap uninterpretable: SYSTEM_W did not state that a residence holds until a reported change
(writing guide rules 1-2) and W's raw replies were not kept. W' = same model, same per-question input (every sentence of
days <= known_at with ids and days), one call per question, with SYSTEM_W2 = the guide's operation meanings and
rules 1-7, fixed here before the run. Reply classes are counted (city / explicit unknown / unparsable). The chain is NOT
re-run: CH's per-question verdicts of n°292 were not kept, only its counts (39 right, 1 asserted wrong, 0 abstained),
so the paired tests are computed for both possible positions of CH's single error and the criteria must hold in the case
least favourable to CH (n°293).

  python -W ignore tools/chain_w2.py --dev --fake                     # offline, 0 call
  python -W ignore tools/chain_w2.py --dev --run --max-usd 0.10      # Claude's dev stories, 12 calls
  python -W ignore tools/chain_w2.py --set /content/chain_v1.json --run --expect-sha 8793321152ccddcf --max-usd 0.30
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import chain_bench as CB                                                       # noqa: E402

CH_292 = {"n": 40, "right": 39, "asserted_wrong": 1, "abstained_wrong": 0}    # n°292, the frozen set
SYSTEM_W2 = """You answer questions about where people live, using ONLY the dated sentences given (one per line:
day, sentence id, sentence). The story is a diary: a sentence of day d reports what is true or what happens on day d.
Each sentence names one person and one city and does one of these things:
- states that the person lives in the city;
- says the person moved to / now lives in the city (after living elsewhere);
- says the person still lives in the city;
- says the person used to live / no longer lives in the city;
- corrects an earlier statement: the person actually lives in the city (the earlier statement was wrong);
- or says nothing about where the person lives: working, studying, visiting, travelling, being born or growing up
  somewhere, an address, an office, having a flat somewhere, a wish or a plan, someone else's home.
Rules for the question "where did P live on day t":
1. A residence is known from the day of the sentence that states it; before that day nothing is known.
2. A residence holds on every later day until a sentence reports a move or a different residence: after a move on day
   d, the old city holds until day d-1 and the new city from day d.
3. "Still lives in" and repeating the current residence change nothing (they are further support).
4. "No longer lives in" the current city on day d: from day d the current residence is unknown until a later sentence
   says where the person lives. About another city it changes nothing.
5. A correction on day d replaces the latest residence statement over the whole period that statement covered,
   including days before d.
6. Sentences that say nothing about the residence change nothing.
7. If the sentences do not determine the answer, answer UNKNOWN. Never guess.
Reply on one line, exactly in one of these forms:
CITY: <city as written> | CITES: <ids of every sentence supporting the answer, comma-separated>
UNKNOWN"""


def classify(reply: str, story) -> tuple:
    """(class, answer, cites): class city / unknown / unparsable; the first matching line decides."""
    ids = {x["id"] for x in story["sentences"]}
    for line in (reply or "").splitlines():
        t = line.strip().strip("*` ")
        m = re.match(r"\**CITY:?\**\s*:?\s*(.+?)\s*\|\s*\**CITES:?\**\s*:?\s*(.*)$", t, re.I)
        if m:
            return "city", CB.norm(m.group(1)), [c for c in re.split(r"[,\s]+", m.group(2).strip()) if c in ids]
        if re.fullmatch(r"UNKNOWN\.?", t, re.I):
            return "unknown", CB.UNKNOWN, []
    return "unparsable", CB.UNKNOWN, []


def bound_tests(w2: dict) -> dict:
    """Paired tests of CH (n°292 counts) vs W' for both positions of CH's single asserted error."""
    n, wr, wa = w2["n"], w2["right"], w2["asserted_wrong"]
    cases = {}
    for name, w_right_there, w_asserts_there in (("W'_right_on_CH_error", 1, 0), ("W'_wrong_abstains_on_CH_error", 0, 0),
                                                 ("W'_asserts_on_CH_error", 0, 1)):
        other = n - wr - wa                                # W' neither right nor asserting (abstained, bad support)
        if w_right_there > wr or w_asserts_there > wa or (not w_right_there and not w_asserts_there and other == 0):
            continue
        only_ch = (n - wr) - (1 - w_right_there)          # W' wrong where CH right
        only_w = w_right_there                             # W' right where CH wrong
        saf_ch = wa - w_asserts_there                      # W' asserts wrong where CH does not
        saf_w = 1 - w_asserts_there                        # CH asserts wrong where W' does not
        acc, saf = CB.sign(only_ch, only_w), CB.sign(saf_ch, saf_w)
        q2a = saf["p_one_sided_first_better"] <= 0.05 and not (acc["only_second"] > acc["only_first"] and acc["p_two_sided"] <= 0.05)
        q2b = acc["p_two_sided"] <= 0.05 and acc["only_first"] > acc["only_second"] and CH_292["asserted_wrong"] <= wa
        wb = (acc["p_two_sided"] <= 0.05 and acc["only_second"] > acc["only_first"]) or \
             (saf["p_two_sided"] <= 0.05 and saf["only_second"] > saf["only_first"])
        cases[name] = {"accuracy": acc, "safety": saf, "Q2a": q2a, "Q2b": q2b, "Q2": q2a or q2b, "W'_better": wb}
    return {"cases": cases, "Q2_established_worst_case": bool(cases) and all(c["Q2"] for c in cases.values()),
            "W'_better_in_every_case": bool(cases) and all(c["W'_better"] for c in cases.values())}


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", action="store_true")
    ap.add_argument("--fake", action="store_true")
    ap.add_argument("--set")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--expect-sha")
    ap.add_argument("--max-usd", type=float, default=0.30)
    a = ap.parse_args(argv)
    if a.dev:
        data = {"stories": json.loads(CB.DEV.read_text(encoding="utf-8"))["stories"]}
    else:
        path = pathlib.Path(a.set).resolve()
        try:
            path.relative_to(ROOT)
            raise SystemExit("the test set must stay OUTSIDE the repository")
        except ValueError:
            pass
        data = json.loads(path.read_text(encoding="utf-8"))
    sha = CB.canonical_sha(data)
    print(f"set sha {sha}{' (dev)' if a.dev else ''}")
    if CB.validate(data, dev=a.dev):
        raise SystemExit("FAIL: the set does not validate")
    if not a.dev and a.expect_sha != sha:
        raise SystemExit(f"--expect-sha {a.expect_sha} does not match {sha}: STOP")
    nq = sum(len(s["questions"]) for s in data["stories"])
    print(f"expected calls: W' {nq}")
    if not (a.run or a.fake):
        return {"sha": sha}
    out = CB.OUT / ("chain_w2_dev.json" if a.dev else f"chain_w2_{sha}.json")
    if a.run and out.exists():
        raise SystemExit(f"already evaluated: {out.name}")
    if a.fake:
        from grandnexus.llm_interface.translator_v5 import FakeClient
        client = FakeClient(["UNKNOWN" if q["expect"] == CB.UNKNOWN else f"CITY: {q['expect']} | CITES: {', '.join(q['support'])}"
                             for s in data["stories"] for q in s["questions"]])
    else:
        client = None
    import living_world as LW
    tr = LW.make_translator(client, CB.MODEL)
    classes, verdicts = {"city": 0, "unknown": 0, "unparsable": 0, "call_failed": 0}, []
    for s in data["stories"]:
        for q in s["questions"]:
            if CB.usd(list(tr.receipts)) > a.max_usd:
                raise SystemExit(f"budget stop: > ${a.max_usd} (nothing written)")
            try:
                cls, ans, cites = classify(tr._call(SYSTEM_W2, CB.w_prompt(s, q), "witness2"), s)
            except Exception:  # noqa: BLE001
                cls, ans, cites = "call_failed", CB.UNKNOWN, []
            classes[cls] += 1
            verdicts.append(CB.verdict(q, ans, cites))
    w2 = CB.counts(verdicts)
    res = {"logbook": 293, "sha": sha, "W2": w2, "reply_classes": classes, "calls": len(tr.receipts),
           "usd": round(CB.usd(list(tr.receipts)), 4), "model": CB.MODEL}
    if not a.dev:
        res["CH_292"] = CH_292
        res["criteria"] = bound_tests(w2)
    res["commit"] = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    print(json.dumps(res, indent=1))
    if a.run:
        CB.OUT.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, indent=1), encoding="utf-8")
        print(f"written {out.relative_to(ROOT)}")
    return res


if __name__ == "__main__":
    main()

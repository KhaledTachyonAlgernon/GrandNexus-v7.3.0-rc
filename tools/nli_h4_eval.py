"""
Blind evaluation of H4 (logbook 278): run by Dot (or Khaled), NEVER by Claude. Same file format and conventions as H3
(docs/h3_conventions.md, docs/h4_protocol.md); the file stays outside the repository; the output holds aggregates only.
Needs a local copy of the NLI model (transformers; a Colab GPU takes seconds): the scores stay in memory, nothing
per-item is written.

    python -W ignore tools/nli_h4_eval.py --file <path>/h4.jsonl --check
    python -W ignore tools/nli_h4_eval.py --file <path>/h4.jsonl --run --expect-sha <sha> --expect-params 29efa4e204220409

Readers: NH (candidate, NLI class + discourse markers, n°277), NA (candidate, axes, n°279), N+ (NLI + constraints), N (plain NLI witness), and the
n°268 readers L, D, V, G, A. Two settings: entities given (person and city from the file, as H3) and end-to-end (person
and city found by the position heuristic of tools/construction_replay.py; a wrong pair read as an operation is an
asserted error, an abstention stays an abstention).
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import tempfile
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import construction_h3_eval as H3                                              # noqa: E402
import construction_lab as CL                                                  # noqa: E402
import construction_replay as R                                                # noqa: E402
import nli_axes as NAX                                                         # noqa: E402
import nli_reader as NR                                                        # noqa: E402

RESIDENCE = ("SET", "MOVE", "KEEP", "CORRECT")
PARAMS_SHA = "29efa4e204220409"
NA_PARAMS_SHA = "347df0108f2e6834"          # logbook 279: NA (axes), declared before H4 exists


def score(pairs: list) -> dict:
    """pairs: (gold op, prediction). Aggregates only."""
    n = len(pairs)
    right = sum(p == o for o, p in pairs)
    abst = sum(p == "ABSTAIN" for _o, p in pairs)
    res = [(o, p) for o, p in pairs if o != "NONE"]
    return {"n": n, "right": right, "abstained": abst, "asserted": n - right - abst,
            "false_residence": sum(o in ("NONE", "FORMER") and p in RESIDENCE for o, p in pairs),
            "c1_violations": sum(o == "NONE" and p not in ("NONE", "ABSTAIN") for o, p in pairs),
            "residence_ops": {"n": len(res), "right": sum(p == o for o, p in res)},
            "traps": {"n": n - len(res), "right": sum(p == o == "NONE" for o, p in pairs)},
            "per_op": {op: {"n": sum(o == op for o, _p in pairs), "right": sum(o == op == p for o, p in pairs),
                            "abstained": sum(o == op and p == "ABSTAIN" for o, p in pairs)}
                       for op in CL.OPS if any(o == op for o, _p in pairs)}}


def sign_p(rows: list, a: str, b: str) -> dict:
    w = sum(r[a] and not r[b] for r in rows)
    l_ = sum(r[b] and not r[a] for r in rows)
    return {"only_" + a: w, "only_" + b: l_, "p_two_sided": CL.sign_test(w, l_)}


def evaluate(items: list, readers: dict) -> dict:
    given, e2e, right_rows = {}, {}, []
    preds = {name: [] for name in readers}
    preds_e2e = {name: [] for name in readers}
    for d in items:
        s = {"text": d["sentence"], "p": d["person"], "c": d["city"]}
        sl = R.slots(d["sentence"])
        for name, r in readers.items():
            preds[name].append(r.read(s))
            if sl is None:
                preds_e2e[name].append("ABSTAIN")
            else:
                p = r.read({"text": d["sentence"], "p": sl[0], "c": sl[1]})
                ok_pair = sl == (d["person"], d["city"])
                preds_e2e[name].append(p if (ok_pair or p == "ABSTAIN") else "WRONG_PAIR")
    for name in readers:
        given[name] = score([(d["op"], p) for d, p in zip(items, preds[name])])
        e2e[name] = score([(d["op"], p) for d, p in zip(items, preds_e2e[name])])
    for i, d in enumerate(items):
        right_rows.append({name: preds[name][i] == d["op"] for name in readers})
    return {"entities_given": given, "end_to_end": e2e,
            "paired": {"NH_vs_L": sign_p(right_rows, "NH", "L"), "NH_vs_N": sign_p(right_rows, "NH", "N"),
                       "NH_vs_V": sign_p(right_rows, "NH", "V"), "NA_vs_L": sign_p(right_rows, "NA", "L"),
                       "NA_vs_N": sign_p(right_rows, "NA", "N"), "NA_vs_NH": sign_p(right_rows, "NA", "NH")}}


def criteria_for(res: dict, c: str) -> dict:
    x, l_, n = (res["entities_given"][k] for k in (c, "L", "N"))
    q1 = x["false_residence"] == 0 and x["asserted"] * 10 <= x["n"]
    q2 = x["right"] > l_["right"] and res["paired"][f"{c}_vs_L"]["p_two_sided"] < 0.05
    q3 = x["residence_ops"]["right"] * 2 >= x["residence_ops"]["n"]
    q4 = x["right"] > n["right"] and res["paired"][f"{c}_vs_N"]["p_two_sided"] < 0.05 and x["asserted"] <= n["asserted"]
    return {"Q1_safety": q1, "Q2_beats_constructions": q2, "Q3_residence_coverage": q3, "retained": q1 and q2 and q3,
            "Q4_beyond_plain_NLI (separate claim)": q4}


def criteria(res: dict) -> dict:
    out = {c: criteria_for(res, c) for c in ("NH", "NA")}
    na, nh = res["entities_given"]["NA"], res["entities_given"]["NH"]
    out["Q5_NA_beyond_NH (separate claim)"] = (na["right"] > nh["right"] and na["asserted"] <= nh["asserted"]
                                                and res["paired"]["NA_vs_NH"]["p_two_sided"] < 0.05)
    return out


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--expect-sha")
    ap.add_argument("--expect-params")
    a = ap.parse_args(argv)
    path = pathlib.Path(a.file).resolve()
    try:
        path.relative_to(ROOT)
        raise SystemExit("the H4 file must stay OUTSIDE the repository (docs/h4_protocol.md)")
    except ValueError:
        pass
    items, errors = H3.load(path)
    if errors:
        print("FORMAT ERRORS:\n  " + "\n  ".join(errors))
        raise SystemExit(1)
    sha = H3.content_sha(items)
    counts = dict(Counter(d["op"] for d in items))
    print(f"H4: {len(items)} sentences; per operation {counts}; content sha {sha}")
    if sum(d["op"] == "NONE" for d in items) * 3 < len(items):
        print("WARNING: fewer than one third NONE traps")
    params = NR.load_params()
    print(f"frozen NLI params sha {params['sha']} (expected {PARAMS_SHA})")
    if not a.run:
        return {"sha": sha, "counts": counts}
    if a.expect_sha != sha:
        raise SystemExit(f"--expect-sha {a.expect_sha} does not match the content sha {sha}")
    if not (a.expect_params == params["sha"] == NR.params_sha(params) == PARAMS_SHA):
        raise SystemExit("NLI params do not match the frozen sha: stop")
    nap = NAX.load_params()
    if not (nap["sha"] == NAX.params_sha(nap) == NA_PARAMS_SHA):
        raise SystemExit("NA params, lexicon or spaCy / model versions do not match the frozen sha: stop "
                         "(install the spaCy and en_core_web_sm versions written in docs/h4_protocol.md)")
    out = ROOT / "tests_lab" / "resultats" / "living" / f"nli_h4_{sha}.json"
    if out.exists():
        raise SystemExit(f"already evaluated: {out.name}")
    sc = NR.Scorer(params["model"])
    sc.cache, sc.path = {}, pathlib.Path(tempfile.mkdtemp()) / "scores.json"     # in memory, outside the repository
    readers = NR.readers_from(params, sc)
    readers["NA"] = NAX.NA(sc, nap["hi"], nap["lo"])
    train = CL.build(97)["train"]
    readers.update({k: CL.READERS[k](train) for k in ("L", "D", "V", "G", "A")})
    res = {"logbook": 278, "sha": sha, "params_sha": params["sha"], "na_params_sha": nap["sha"], "counts": counts, **evaluate(items, readers)}
    res["criteria"] = criteria(res)
    import subprocess
    import transformers
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = None
    res["run_env"] = {"commit": commit, "transformers": transformers.__version__}      # logbook 280: was missing
    sc.path.unlink(missing_ok=True)
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    for setting in ("entities_given", "end_to_end"):
        for name, v in res[setting].items():
            print(f"  {setting:15} {name:3} right {v['right']}/{v['n']} (residence {v['residence_ops']['right']}/"
                  f"{v['residence_ops']['n']}, traps {v['traps']['right']}/{v['traps']['n']}), abstained "
                  f"{v['abstained']}, asserted {v['asserted']}, false residences {v['false_residence']}")
    print(json.dumps(res["paired"]), json.dumps(res["criteria"]))
    print(f"written {out.relative_to(ROOT)}")
    return res


if __name__ == "__main__":
    main()

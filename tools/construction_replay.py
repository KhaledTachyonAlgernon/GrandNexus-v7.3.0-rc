"""
Logbook 269 (sandbox, 0 API call): the learned residence constructions of step 1 (tools/construction_lab.py, v3) used as
a PRE-READER in front of the grammar reader, replayed on the seen step-0 debug worlds. Each told sentence that L reads
as SET / MOVE / KEEP / CORRECT about (person, city) is told as 'P lives in C.'; NONE is not told; FORMER and
abstentions are told as written (the grammar reader reads them as before). Questions and engine unchanged.

    python -W ignore tools/construction_replay.py
"""
from __future__ import annotations

import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import construction_lab as CL                                                  # noqa: E402
import reader_attribution as RA                                                # noqa: E402

PREFIX = re.compile(r"^(These days|Actually|In fact|Last year|Years ago),\s*")


def slots(sentence: str):
    """(person, city) by position: the first capitalised word after an optional prefix, the last capitalised word."""
    body = PREFIX.sub("", sentence.strip())
    caps = re.findall(r"\b[A-Z][a-z]+\b", body)
    if len(caps) < 2:
        return None
    return caps[0], caps[-1]


def train_all(seed: int = 5) -> CL.Learned:
    import random
    rng = random.Random(seed)
    return CL.Learned(CL.sentences(CL.families(), rng, CL.NAMES[:18], CL.CITIES[:18]))


def pre_read(L, sentence: str):
    sl = slots(sentence)
    if not sl:
        return sentence, "ABSTAIN"
    p, c = sl
    op = L.read({"text": sentence, "p": p, "c": c})
    if op in ("SET", "MOVE", "KEEP", "CORRECT"):
        return f"{p} lives in {c}.", op
    if op == "NONE":
        return None, op
    return sentence, op


def main() -> dict:
    L = train_all()
    exp, worlds = RA.load()
    corr = {f: {(w, s, i): g for w, s, i, g in exp["gold_corrections"].get(f, [])} for f in RA.FILES}
    rows, reads = [], []
    for f in RA.FILES:
        for w, world in enumerate(worlds[f]):
            g_base, g_pre = RA._boot(), RA._boot()
            try:
                mb, mp = g_base.core_modules["living_memory"], g_pre.core_modules["living_memory"]
                for s, sess in enumerate(world["sessions"]):
                    mb.new_session()
                    mp.new_session()
                    if sess["facts"]:
                        mb.tell(" ".join(sess["facts"]))
                        told = []
                        for t in sess["facts"]:
                            new, op = pre_read(L, t)
                            reads.append({"file": f, "world": w, "session": s, "sentence": t, "op": op, "told": new})
                            if new:
                                told.append(new)
                        if told:
                            mp.tell(" ".join(told))
                    for i, q in enumerate(sess["asks"]):
                        gold = corr[f].get((w, s, i), q["gold"])
                        a, b = mb.ask(q["text"]), mp.ask(q["text"])
                        fam = exp["files"][f][w]["sessions"][s]["asks"][i]["family"]
                        rows.append({"file": f, "world": w, "session": s, "index": i, "family": fam, "gold": gold,
                                     "grammar": a, "pre_read": b})
            finally:
                g_base.shutdown()
                g_pre.shutdown()

    def score(key, rs):
        return {"n": len(rs), "right": sum(r[key] == r["gold"] for r in rs),
                "asserted": sum(r[key] not in (r["gold"], "unknown") for r in rs)}
    res = {"reads": reads, "rows": rows,
           "all": {k: score(k, rows) for k in ("grammar", "pre_read")},
           "residence": {k: score(k, [r for r in rows if r["family"] == "residence"]) for k in ("grammar", "pre_read")}}
    w = sum(r["pre_read"] == r["gold"] and r["grammar"] != r["gold"] for r in rows)
    l = sum(r["grammar"] == r["gold"] and r["pre_read"] != r["gold"] for r in rows)
    res["paired"] = {"pre_read_only_right": w, "grammar_only_right": l, "p": CL.sign_test(w, l)}
    for r in reads:
        print(f"  {r['op']:8} {r['sentence']!r} -> {r['told']!r}")
    print(json.dumps({k: res[k] for k in ("all", "residence", "paired")}, indent=1))
    out = ROOT / "tests_lab" / "resultats" / "living" / "construction_replay_step0_worlds.json"
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(f"written {out.relative_to(ROOT)}")
    return res


if __name__ == "__main__":
    main()

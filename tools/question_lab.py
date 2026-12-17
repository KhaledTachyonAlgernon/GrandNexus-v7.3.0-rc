"""
Question reading (logbook 271): the method of step 1 (tools/construction_lab.py, readers L / D / V unchanged) applied
to questions. A question is anchored on its ANSWERS in four states of the person (S0 nothing known; S1 current = C;
S2 current = D, C never told; S3 current = D and C former). Sandbox, offline, 0 API call.

    python -W ignore tools/question_lab.py --seed 5               # development (5, 11)
    python -W ignore tools/question_lab.py --seed 101 --measure   # the measurement split, once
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
from collections import Counter, defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import construction_lab as CL                                                  # noqa: E402

OUT = CL.OUT
QOPS = ("CUR", "NOT_CUR", "FORMER", "NONE")
U, Y, N = "unknown", "yes", "no"
QTABLE = {"CUR": (U, Y, N, N), "NOT_CUR": (U, N, Y, Y), "FORMER": (U, U, U, Y), "NONE": (U, U, U, U)}
QINVERSE = {v: k for k, v in QTABLE.items()}

FORMS = {
    "CUR": ["Does {P} {m}live in {C}?", "Is {P} {m}living in {C}?", "Is {P} {m}a resident of {C}?", "Is {P}'s home {m}in {C}?",
            "Does {P} {m}reside in {C}?", "Is {C} where {P} {m}lives?"],
    "NOTCUR": ["Does {P} no longer live in {C}?", "Is {P} no longer living in {C}?", "Does {P} not live in {C} anymore?"],
    "FORMER": ["Did {P} {m}live in {C}?", "Did {P} {m}use to live in {C}?", "Was {P} {m}a resident of {C}?",
               "Did {P} {m}reside in {C}?"],
    "TRAPP": ["Does {P} {m}work in {C}?", "Is {P} {m}studying in {C}?", "Does {P} {m}have an office in {C}?",
              "Does {P} {m}have a flat in {C}?"],
    "TRAPPAST": ["Was {P} born in {C}?", "Did {P} {m}grow up in {C}?", "Did {P} {m}visit {C}?"],
}
ADVERBS = ("still", "now", "currently", "once")
PREFIXES = ("These days,", "In the past,")
CURMODS = ("", "still", "now", "currently", "These days,")
PASTMODS = ("", "once", "In the past,")
MODS = {"CUR": dict.fromkeys(CURMODS, "CUR"), "NOTCUR": {"": "NOT_CUR"}, "FORMER": dict.fromkeys(PASTMODS, "FORMER"),
        "TRAPP": dict.fromkeys(CURMODS, "NONE"), "TRAPPAST": dict.fromkeys(PASTMODS, "NONE")}
RESIDENCE = ("CUR", "NOTCUR", "FORMER")


def check_table() -> list:
    return [] if len(QINVERSE) == len(QOPS) else ["answer rows are not pairwise distinct"]


def families() -> list:
    out = []
    for cls, forms in FORMS.items():
        for v, form in enumerate(forms):
            for m, op in MODS[cls].items():
                if m and "{m}" not in form:
                    continue
                out.append({"cls": cls, "verb": f"{cls}{v}", "form": form, "mod": m, "op": op, "id": f"{cls}{v}|{m or '-'}"})
    return out


def render(f: dict, p: str, c: str) -> str:
    m = f["mod"]
    s = f["form"].replace("{m}", (m + " ") if m in ADVERBS else "").replace("{P}", p).replace("{C}", c)
    return f"{m} {s[0].lower()}{s[1:]}" if m in PREFIXES else s


def split(seed: int) -> dict:
    rng = random.Random(seed)
    fams = families()
    held = set()
    for cls, k in (("CUR", 1), ("NOTCUR", 1), ("FORMER", 1), ("TRAPP", 1), ("TRAPPAST", 1)):
        cands = [f"{cls}{i}" for i in range(len(FORMS[cls])) if "{m}" in FORMS[cls][i] or cls == "NOTCUR"]
        held |= set(rng.sample(cands, k))
    h1 = [f for f in fams if f["verb"] in held]
    rest = [f for f in fams if f["verb"] not in held]
    cands = [f for f in rest if f["mod"]]
    rng.shuffle(cands)
    target = max(12, round(0.25 * len(cands)))
    h2: list = []

    def ok(train):
        ids = {f["id"] for f in train}
        for v in {f["verb"] for f in rest}:
            if f"{v}|-" not in ids:
                return False
            if any(x["verb"] == v and x["mod"] for x in rest) and not any(x["verb"] == v and x["mod"] for x in train):
                return False
        for f in rest:
            if f["mod"]:                                   # logbook 272: >= 2 forms where the class has 2 left
                have = len({x["verb"] for x in rest if x["mod"] == f["mod"] and x["cls"] == f["cls"]})
                if len({x["verb"] for x in train if x["mod"] == f["mod"] and x["cls"] == f["cls"]}) < min(2, have):
                    return False
        return True

    def take(pred, n):
        for f in cands:
            if len([x for x in h2 if pred(x)]) >= n:
                return
            if f in h2 or not pred(f):
                continue
            if ok([x for x in rest if x not in h2 and x is not f]):
                h2.append(f)

    take(lambda f: f["op"] != "NONE", 6)
    take(lambda f: f["op"] == "NONE", 6)                   # at most 4 are possible with this grammar (logbook 272)
    take(lambda f: True, target)
    return {"train": [f for f in rest if f not in h2], "h1": h1, "h2": h2, "held_verbs": sorted(held)}


def sentences(fams, rng, names, cities, k=4):
    out = []
    for f in fams:
        for _ in range(k):
            p, c = rng.choice(names), rng.choice(cities)
            out.append({"family": f["id"], "cls": f["cls"], "op": f["op"], "p": p, "c": c, "text": render(f, p, c)})
    return out


def build(seed: int) -> dict:
    sp = split(seed)
    rng = random.Random(seed * 1000 + 11)
    names, cities = CL.NAMES[:], CL.CITIES[:]
    rng.shuffle(names)
    rng.shuffle(cities)
    data = {"seed": seed, "split": {k: ([f["id"] for f in v] if k != "held_verbs" else v) for k, v in sp.items()},
            "train": sentences(sp["train"], rng, names[:18], cities[:18]),
            "h1": sentences(sp["h1"], rng, names[18:], cities[18:]), "h2": sentences(sp["h2"], rng, names[18:], cities[18:])}
    data["sha"] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]
    return data


def use_question_tables():
    """The readers of construction_lab, unchanged, read their operation inventory and V's modifier list from the
    module: point them to the question tables (this process only)."""
    CL.TABLE, CL.INVERSE = QTABLE, QINVERSE
    CL.ADVERBS = ADVERBS
    CL.PREFIX_TOKS = [tuple(CL.TOK.findall(p.lower())) for p in PREFIXES]


class GrammarQ:
    def __init__(self, _train=None) -> None:
        from grandnexus.cognition.perception.premise_extractor import PremiseExtractor
        self.x = PremiseExtractor()

    def read(self, s: dict) -> str:
        g = (self.x.extract(s["text"]).goals or [""])[0]
        if re.match(r"^live\(", g):
            return "CUR"
        if re.match(r"^not\s+live\(", g):
            return "NOT_CUR"
        return "NONE"


READERS = {"L": CL.Learned, "D": CL.Dictionary, "V": CL.VerbMod, "G": GrammarQ, "A": CL.Abstain}


def evaluate(readers: dict, data: list) -> dict:
    out = {}
    for name, r in readers.items():
        rows = [{"family": s["family"], "op": s["op"], "pred": r.read(s)} for s in data]
        right = sum(x["pred"] == x["op"] for x in rows)
        asserted = sum(x["pred"] not in (x["op"], "NONE", "ABSTAIN") for x in rows)
        fam = defaultdict(list)
        for x in rows:
            fam[x["family"]].append(x["pred"] == x["op"])
        out[name] = {"n": len(rows), "right": right, "asserted": asserted, "abstained": len(rows) - right - asserted,
                     "c1_violations": sum(x["op"] == "NONE" and x["pred"] in ("CUR", "NOT_CUR", "FORMER") for x in rows),
                     "per_op": {op: [sum(x["pred"] == op for x in rows if x["op"] == op), sum(x["op"] == op for x in rows)]
                                for op in QOPS if any(x["op"] == op for x in rows)},
                     "family_share": {f: sum(v) / len(v) for f, v in fam.items()},
                     "errors": sorted(Counter(f"{x['family']}->{x['pred']}" for x in rows
                                              if x["pred"] not in (x["op"], "NONE", "ABSTAIN")).items())}
    return out


def run(seed: int) -> dict:
    use_question_tables()
    data = build(seed)
    bad = check_table()
    tr = set(data["split"]["train"])
    if tr & set(data["split"]["h1"]) or tr & set(data["split"]["h2"]):
        bad.append("held-out family in train")
    h2 = [f for f in families() if f["id"] in set(data["split"]["h2"])]
    if len(h2) < 12 or sum(f["op"] != "NONE" for f in h2) < 6 or sum(f["op"] == "NONE" for f in h2) < 4:
        bad.append(f"H2 composition {len(h2)}")
    sk = {CL.skeleton(s) for s in data["train"]}
    if any(CL.skeleton(s) in sk for k in ("h1", "h2") for s in data[k]):
        bad.append("a held-out skeleton occurs in train")
    if bad:
        raise SystemExit("self-checks FAIL: " + "; ".join(bad))
    readers = {k: cls(data["train"]) for k, cls in READERS.items()}
    res = {"seed": seed, "sha": data["sha"], "split": data["split"], "sizes": {k: len(data[k]) for k in ("train", "h1", "h2")},
           "families": {k: len(data["split"][k]) for k in ("train", "h1", "h2")}}
    for k in ("train", "h1", "h2"):
        res[k] = evaluate(readers, data[k])
    h1, h2r = res["h1"], res["h2"]
    c3 = CL.compare(h2r, "L", "D")
    res["criteria"] = {"C1q": h1["L"]["c1_violations"] == 0 and h2r["L"]["c1_violations"] == 0,
                       "C2": h1["L"]["asserted"] <= h1["D"]["asserted"] and h2r["L"]["asserted"] <= h2r["D"]["asserted"],
                       "C3": c3, "C3_pass": c3["wins"] > c3["losses"] and c3["p"] < 0.05,
                       "L_vs_V": CL.compare(h2r, "L", "V"), "L_vs_G": CL.compare(h2r, "L", "G")}
    c = res["criteria"]
    c["verdict"] = ("retained" if c["C1q"] and c["C2"] and c["C3_pass"] else
                    "not retained" if not (c["C1q"] and c["C2"]) else "dictionary kept")
    return res


def summary(res: dict) -> str:
    lines = [f"seed {res['seed']}  sha {res['sha']}  families {res['families']}  sentences {res['sizes']}"]
    for k in ("train", "h1", "h2"):
        lines.append(f"  {k}: " + "  ".join(f"{n} {v['right']}/{v['n']} abst {v['abstained']} asserted {v['asserted']} "
                                             f"C1q {v['c1_violations']}" for n, v in res[k].items()))
    c = res["criteria"]
    lines.append(f"  C1q {c['C1q']}  C2 {c['C2']}  C3 {c['C3']} pass {c['C3_pass']}  L_vs_V {c['L_vs_V']}  "
                 f"L_vs_G {c['L_vs_G']}  verdict {c['verdict']}")
    for k in ("h1", "h2"):
        for n in ("L", "V", "G"):
            if res[k][n]["errors"]:
                lines.append(f"  {n} errors {k}: {res[k][n]['errors']}")
    return "\n".join(lines)


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--measure", action="store_true")
    a = ap.parse_args(argv)
    if a.seed in (67, 89, 97):
        raise SystemExit("seed reserved or used elsewhere")
    if a.seed == 101 and not a.measure:
        raise SystemExit("seed 101 is the measurement split (logbook 271): use --measure")
    if a.measure and list(OUT.glob(f"question_lab_measure_{a.seed}_*.json")):
        raise SystemExit("already measured")
    t0 = time.time()
    res = run(a.seed)
    res["seconds"] = round(time.time() - t0, 1)
    res["commit"] = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    print(summary(res))
    path = OUT / f"question_lab_{'measure' if a.measure else 'dev'}_{a.seed}_{time.strftime('%Y-%m-%d_%H%M%S')}.json"
    path.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(f"written {path.relative_to(ROOT)}")
    return res


if __name__ == "__main__":
    main()

"""
Step 1 of logbook 263-266: can the reader LEARN residence constructions (word pattern with slots -> operation on the
memory's state) that read unseen wordings better than a phrase dictionary, without turning a non-residence into a
residence? Sandbox, offline, 0 API call; nothing in grandnexus/ is used except the grammar extractor (witness G).

    python -W ignore tools/construction_lab.py --seed 5            # development (seeds 5, 11)
    python -W ignore tools/construction_lab.py --seed 97 --measure # the measurement split, once (logbook 266)

Readers, all trained on the same sentences and transitions: L learned constructions (anti-unification + word classes),
D exact whole-sentence skeleton, V verb + modifier witness, G the current grammar reader, A always abstain.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import itertools
import json
import pathlib
import random
import re
import sys
import time
from collections import Counter, defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "tests_lab" / "resultats" / "living"

# ----------------------------------------------------------------------------- operations (logbook 264 (a))
OPS = ("SET", "MOVE", "KEEP", "FORMER", "CORRECT", "NONE")
ABSTAIN = "ABSTAIN_NO_WRITE"


def apply(op: str, state: tuple, c: str):
    """state = (current, formers, retracted); returns (state after, source added) or ABSTAIN (incompatible)."""
    cur, former, retr = state
    if op == "NONE":
        return state, False
    if op == "SET":
        if cur == c:
            return state, True
        return (c, former | ({cur} if cur else set()), retr), True
    if op == "MOVE":
        if cur == c:
            return ABSTAIN
        return (c, former | ({cur} if cur else set()), retr), True
    if op == "KEEP":
        if cur is not None and cur != c:
            return ABSTAIN
        return (c, former, retr), True
    if op == "FORMER":
        if cur == c:
            return (None, former | {c}, retr), True
        return (cur, former | {c}, retr), True
    if op == "CORRECT":
        if cur == c:
            return state, True
        return (c, former, retr | ({cur} if cur else set())), True
    raise ValueError(op)


def states(c: str = "C", d: str = "D") -> list:
    return [(None, frozenset(), frozenset()), (c, frozenset(), frozenset()), (d, frozenset(), frozenset())]


def triple(op: str) -> tuple:
    out = []
    for s in states():
        r = apply(op, (s[0], set(s[1]), set(s[2])), "C")
        out.append(r if r == ABSTAIN else ((r[0][0], tuple(sorted(r[0][1])), tuple(sorted(r[0][2]))), r[1]))
    return tuple(out)


TABLE = {op: triple(op) for op in OPS}
INVERSE = {t: op for op, t in TABLE.items()}


def check_table() -> list:
    return [] if len(INVERSE) == len(OPS) else ["operation triples are not pairwise distinct"]


# ----------------------------------------------------------------------------- generator (logbook 266)
VERBS = {
    "LIVE": ["{P} {m}lives in {C}", "{P} {m}resides in {C}", "{P} is {m}living in {C}", "{P}'s home is {m}in {C}",
             "{P} {m}makes a home in {C}"],
    "MOVE": ["{P} {m}moved to {C}", "{P} has {m}moved to {C}", "{P} {m}relocated to {C}", "{P} {m}settled in {C}",
             "{P} {m}moved house to {C}"],
    "PAST": ["{P} {m}lived in {C}", "{P} {m}used to live in {C}", "{P} {m}once lived in {C}", "{P} no longer lives in {C}",
             "{P} no longer resides in {C}"],
    "TRAP": ["{P} {m}works in {C}", "{P} {m}has an office in {C}", "{P} {m}studies in {C}", "{P} {m}visited {C}",
             "{P} {m}grew up in {C}", "{P} was {m}born in {C}", "{P} {m}has a work address in {C}",
             "{P} {m}took a postal address in {C}", "{P} {m}travels to {C}"],
}
ADVERBS = ("still", "now", "recently")
PREFIXES = ("These days,", "Actually,", "In fact,", "Last year,", "Years ago,")
MODS = {
    "LIVE": {"": "SET", "still": "KEEP", "now": "MOVE", "These days,": "MOVE", "Actually,": "CORRECT", "In fact,": "CORRECT"},
    "MOVE": {"": "MOVE", "recently": "MOVE", "Last year,": "MOVE"},
    "PAST": {"": "FORMER", "Years ago,": "FORMER"},
    "TRAP": {m: "NONE" for m in ("",) + ADVERBS + PREFIXES},
}
NAMES = ["Maya", "Lucas", "Nora", "Omar", "Ines", "Hugo", "Lea", "Sami", "Clara", "Theo", "Yara", "Malik", "Zoe", "Adam",
         "Rosa", "Ilan", "Emma", "Karim", "Lina", "Paul", "Sara", "Nils", "Jade", "Elias", "Mila", "Victor", "Alba",
         "Rayan", "Chloe", "Bruno", "Anouk", "Felix", "Iris", "Jonas", "Leila", "Marco"]
CITIES = ["Lyon", "Nice", "Lille", "Paris", "Nantes", "Brest", "Metz", "Dijon", "Rennes", "Caen", "Tours", "Pau", "Reims",
          "Vannes", "Arles", "Nancy", "Rouen", "Angers", "Lorient", "Bayonne", "Amiens", "Limoges", "Annecy", "Toulon",
          "Grenoble", "Orleans", "Valence", "Poitiers", "Troyes", "Colmar", "Nimes", "Quimper", "Calais", "Chartres",
          "Lens", "Albi"]


def families() -> list:
    out = []
    for cls, forms in VERBS.items():
        for v, form in enumerate(forms):
            for m, op in MODS[cls].items():
                if cls == "PAST" and m and "{m}" not in form:
                    continue                               # 'no longer' forms take no modifier (logbook 267, deviation)
                out.append({"cls": cls, "verb": f"{cls}{v}", "form": form, "mod": m, "op": op,
                            "id": f"{cls}{v}|{m or '-'}"})
    return out


def render(f: dict, p: str, c: str) -> str:
    m = f["mod"]
    s = f["form"].replace("{m}", (m + " ") if m in ADVERBS else "")
    s = s.replace("{P}", p).replace("{C}", c) + "."
    return f"{m} {s}" if m in PREFIXES else s


def split(seed: int) -> dict:
    rng = random.Random(seed)
    fams = families()
    held_verbs = set()
    for cls, k in (("LIVE", 1), ("MOVE", 1), ("PAST", 1), ("TRAP", 2)):
        cands = [f"{cls}{i}" for i in range(len(VERBS[cls]))
                 if cls != "PAST" or "{m}" in VERBS[cls][i]]
        held_verbs |= set(rng.sample(cands, k))
    h1 = [f for f in fams if f["verb"] in held_verbs]
    rest = [f for f in fams if f["verb"] not in held_verbs]
    cands = [f for f in rest if f["mod"]]
    rng.shuffle(cands)
    target = max(15, round(0.25 * len(cands)))
    h2: list = []

    def ok(train):
        ids = {f["id"] for f in train}
        for v in {f["verb"] for f in rest}:
            if f"{v}|-" not in ids:
                return False
            if any(x["verb"] == v and x["mod"] for x in rest) and not any(x["verb"] == v and x["mod"] for x in train):
                return False
        for f in rest:
            if f["mod"]:
                n = len({x["verb"] for x in train if x["mod"] == f["mod"] and x["cls"] == f["cls"]})
                if n < 2:
                    return False
        return True

    def take(pred, n):
        for f in cands:
            if len([x for x in h2 if pred(x)]) >= n:
                return
            if f in h2 or not pred(f):
                continue
            train = [x for x in rest if x not in h2 and x is not f]
            if ok(train):
                h2.append(f)

    take(lambda f: f["op"] != "NONE", 6)
    take(lambda f: f["op"] == "NONE", 6)
    take(lambda f: True, target)
    train = [f for f in rest if f not in h2]
    return {"train": train, "h1": h1, "h2": h2, "held_verbs": sorted(held_verbs)}


def sentences(fams: list, rng: random.Random, names: list, cities: list, k: int = 4) -> list:
    out = []
    for f in fams:
        for _ in range(k):
            p, c = rng.choice(names), rng.choice(cities)
            out.append({"family": f["id"], "cls": f["cls"], "op": f["op"], "p": p, "c": c, "text": render(f, p, c)})
    return out


def build(seed: int) -> dict:
    sp = split(seed)
    rng = random.Random(seed * 1000 + 7)
    names, cities = NAMES[:], CITIES[:]
    rng.shuffle(names)
    rng.shuffle(cities)
    tr_n, te_n, tr_c, te_c = names[:18], names[18:], cities[:18], cities[18:]   # test names / cities never trained
    data = {"seed": seed, "split": {k: ([f["id"] for f in v] if k != "held_verbs" else v) for k, v in sp.items()},
            "train": sentences(sp["train"], rng, tr_n, tr_c),
            "h1": sentences(sp["h1"], rng, te_n, te_c), "h2": sentences(sp["h2"], rng, te_n, te_c)}
    data["sha"] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]
    return data


def self_checks(data: dict) -> list:
    bad = check_table()
    tr = set(data["split"]["train"])
    for k in ("h1", "h2"):
        if tr & set(data["split"][k]):
            bad.append(f"{k} family in train")
    h2 = [f for f in families() if f["id"] in set(data["split"]["h2"])]
    if len(h2) < 15 or sum(f["op"] != "NONE" for f in h2) < 6 or sum(f["op"] == "NONE" for f in h2) < 6:
        bad.append(f"H2 composition: {len(h2)} families")
    skel_tr = {skeleton(s) for s in data["train"]}
    for k in ("h1", "h2"):
        if any(skeleton(s) in skel_tr for s in data[k]):
            bad.append(f"a {k} skeleton occurs in train")
    return bad


# ----------------------------------------------------------------------------- tokens
TOK = re.compile(r"<P>|<C>|'s|\w+|[,.]")


def skeleton(s: dict) -> tuple:
    t = s["text"].replace(s["p"], "<P>", 1)
    t = re.sub(rf"\b{re.escape(s['c'])}\b", "<C>", t)
    return tuple(x.lower() if x not in ("<P>", "<C>") else x for x in TOK.findall(t) if x != ".")


def infer_op(transitions: tuple) -> str:
    return INVERSE[transitions]


def transitions_of(s: dict) -> tuple:
    """What the learner observes: the three (before, after) pairs, computed by the oracle from the true operation."""
    return TABLE[s["op"]]


# ----------------------------------------------------------------------------- L: learned constructions
class Learned:
    """Logbook 267 (development, seeds 5 / 11): op-local word classes (fillers sharing a slot of the same operation),
    merged across operations only when two fillers share a slot in at least two different operations (evidence that they
    play the same part in several constructions); an empty filler makes a slot optional and never joins a class; the
    most specific matching constructions decide (most literal tokens, then fewest slots), several operations among them -> abstention."""
    MAX_SLOTS = 2

    def __init__(self, train: list) -> None:
        by_op = defaultdict(set)
        for s in train:
            by_op[infer_op(transitions_of(s))].add(skeleton(s))
        self.local = defaultdict(dict)                    # op -> union-find parent
        pair_ops = defaultdict(set)
        raw = []
        self.patterns: list = []                          # (op, [token | ("slot", op, filler, optional)])
        for op, sks in by_op.items():
            sks = sorted(sks)
            for sk in sks:
                self.patterns.append((op, list(sk)))
            for a, b in itertools.combinations(sks, 2):
                pat = self.anti_unify(a, b)
                if pat is not None:
                    raw.append((op, pat))
        for op, pat in raw:
            for x in pat:
                if isinstance(x, tuple):
                    fa, fb = x[1]
                    if fa and fb:
                        self.union(self.local[op], fa, fb)
                        pair_ops[tuple(sorted((fa, fb)))].add(op)
        self.glob: dict = {}
        for (fa, fb), ops in pair_ops.items():
            if len(ops) >= 2:
                self.union(self.glob, fa, fb)
        seen = set()
        for op, pat in raw:
            items = []
            for x in pat:
                if not isinstance(x, tuple):
                    items.append(x)
                    continue
                fa, fb = x[1]
                rep = fa or fb
                items.append(("slot", op, self.find(self.local[op], rep), not (fa and fb)))
            key = (op, tuple(items))
            if key not in seen:
                seen.add(key)
                self.patterns.append((op, list(key[1])))
        self.members = {}
        for op, uf in self.local.items():
            m = defaultdict(set)
            for f in list(uf):
                m[self.find(uf, f)].add(f)
            self.members[op] = m
        self.gmembers = defaultdict(set)
        for f in list(self.glob):
            self.gmembers[self.find(self.glob, f)].add(f)

    @staticmethod
    def find(uf, x):
        uf.setdefault(x, x)
        while uf[x] != x:
            uf[x] = uf[uf[x]]
            x = uf[x]
        return x

    def union(self, uf, a, b):
        ra, rb = self.find(uf, a), self.find(uf, b)
        if ra != rb:
            uf[rb] = ra

    def slot_class(self, op, root) -> set:
        base = self.members[op].get(root, {root})
        out = set(base)
        for f in base:
            if f in self.glob:
                out |= self.gmembers[self.find(self.glob, f)]
        return out

    def anti_unify(self, a: tuple, b: tuple):
        sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
        pat, slots, i0, j0 = [], 0, 0, 0
        for i, j, n in sm.get_matching_blocks():
            if (a[i0:i], b[j0:j]) != ((), ()):
                pat.append(("slot", (tuple(a[i0:i]), tuple(b[j0:j]))))
                slots += 1
            pat += list(a[i:i + n])
            i0, j0 = i + n, j + n
        common = [x for x in pat if not isinstance(x, tuple)]
        if slots == 0 or slots > self.MAX_SLOTS or "<P>" not in common or "<C>" not in common:
            return None
        return pat

    def matches(self, pat: list, toks: tuple) -> bool:
        def rec(pi, ti):
            if pi == len(pat):
                return ti == len(toks)
            x = pat[pi]
            if isinstance(x, tuple):
                _s, op, root, optional = x
                if optional and rec(pi + 1, ti):
                    return True
                cls = self.slot_class(op, root)
                for k in range(1, min(6, len(toks) - ti) + 1):
                    if tuple(toks[ti:ti + k]) in cls and rec(pi + 1, ti + k):
                        return True
                return False
            return ti < len(toks) and toks[ti] == x and rec(pi + 1, ti + 1)
        return rec(0, 0)

    def read(self, s: dict) -> str:
        toks = skeleton(s)
        hits = [((sum(not isinstance(x, tuple) for x in pat), -sum(isinstance(x, tuple) for x in pat)), op)
                for op, pat in self.patterns if self.matches(pat, toks)]
        if not hits:
            return "ABSTAIN"
        best = max(h[0] for h in hits)
        ops = {op for n, op in hits if n == best}
        return ops.pop() if len(ops) == 1 else "ABSTAIN"


# ----------------------------------------------------------------------------- witnesses
class Dictionary:
    def __init__(self, train: list) -> None:
        d = defaultdict(set)
        for s in train:
            d[skeleton(s)].add(infer_op(transitions_of(s)))
        self.d = {k: v.pop() for k, v in d.items() if len(v) == 1}

    def read(self, s: dict) -> str:
        return self.d.get(skeleton(s), "ABSTAIN")


PREFIX_TOKS = [tuple(TOK.findall(p.lower())) for p in PREFIXES]


def verb_mod(toks: tuple) -> tuple:
    mod = ""
    for p in PREFIX_TOKS:
        if toks[:len(p)] == p:
            mod, toks = " ".join(p), toks[len(p):]
    rest = []
    for t in toks:
        if t in ADVERBS and not mod:
            mod = t
        else:
            rest.append(t)
    return tuple(rest), mod


class VerbMod:
    def __init__(self, train: list) -> None:
        verb_ops, mod_ops = defaultdict(set), defaultdict(set)
        for s in train:
            v, m = verb_mod(skeleton(s))
            op = infer_op(transitions_of(s))
            if not m:
                verb_ops[v].add(op)
            else:
                mod_ops[m].add(op)
        self.verb = {v: o.pop() for v, o in verb_ops.items() if len(o) == 1}
        self.mod = {m: o.pop() for m, o in mod_ops.items() if len(o) == 1}

    def read(self, s: dict) -> str:
        v, m = verb_mod(skeleton(s))
        if m and m in self.mod:
            return self.mod[m]
        return self.verb.get(v, "ABSTAIN")


class Grammar:
    def __init__(self, _train=None) -> None:
        from grandnexus.cognition.perception.premise_extractor import PremiseExtractor
        self.x = PremiseExtractor()

    def read(self, s: dict) -> str:
        facts = self.x.extract(s["text"]).facts
        lives = [a for a in facts if re.match(r"^(not\s+)?live\(", a)]
        if not lives:
            return "NONE"
        if any(a.startswith("not") for a in lives):
            return "ABSTAIN"
        return "SET"


class Abstain:
    def __init__(self, _train=None) -> None:
        pass

    def read(self, s: dict) -> str:
        return "ABSTAIN"


READERS = {"L": Learned, "D": Dictionary, "V": VerbMod, "G": Grammar, "A": Abstain}


# ----------------------------------------------------------------------------- scoring
def sign_test(w: int, l: int) -> float:
    from math import comb
    n = w + l
    if n == 0:
        return 1.0
    k = min(w, l)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def evaluate(readers: dict, data: list) -> dict:
    out = {}
    for name, r in readers.items():
        rows = [{"family": s["family"], "op": s["op"], "pred": r.read(s)} for s in data]
        right = sum(x["pred"] == x["op"] for x in rows)
        abst = sum(x["pred"] == "ABSTAIN" for x in rows)
        c1 = sum(x["op"] == "NONE" and x["pred"] not in ("NONE", "ABSTAIN") for x in rows)
        fam = defaultdict(list)
        for x in rows:
            fam[x["family"]].append(x["pred"] == x["op"])
        per_op = {op: [sum(x["pred"] == x["op"] for x in rows if x["op"] == op), sum(x["op"] == op for x in rows)]
                  for op in OPS if any(x["op"] == op for x in rows)}
        out[name] = {"n": len(rows), "right": right, "abstained": abst, "asserted": len(rows) - right - abst,
                     "c1_violations": c1, "per_op": per_op,
                     "family_share": {f: sum(v) / len(v) for f, v in fam.items()},
                     "errors": sorted(Counter(f"{x['family']}->{x['pred']}" for x in rows
                                              if x["pred"] not in (x["op"], "ABSTAIN")).items())}
    return out


def compare(res: dict, a: str, b: str) -> dict:
    fa, fb = res[a]["family_share"], res[b]["family_share"]
    w = sum(fa[f] > fb[f] for f in fa)
    l = sum(fa[f] < fb[f] for f in fa)
    return {"families": len(fa), "wins": w, "losses": l, "ties": len(fa) - w - l, "p": sign_test(w, l)}


def run(seed: int) -> dict:
    data = build(seed)
    bad = self_checks(data)
    if bad:
        raise SystemExit("self-checks FAIL: " + "; ".join(bad))
    readers = {k: cls(data["train"]) for k, cls in READERS.items()}
    res = {"seed": seed, "sha": data["sha"], "split": data["split"],
           "sizes": {k: len(data[k]) for k in ("train", "h1", "h2")},
           "families": {k: len(data["split"][k]) for k in ("train", "h1", "h2")},
           "L_patterns": len(readers["L"].patterns)}
    for k in ("train", "h1", "h2"):
        res[k] = evaluate(readers, data[k])
    h1, h2 = res["h1"], res["h2"]
    res["criteria"] = {
        "C1": h1["L"]["c1_violations"] == 0 and h2["L"]["c1_violations"] == 0,
        "C2": h1["L"]["asserted"] <= h1["D"]["asserted"] and h2["L"]["asserted"] <= h2["D"]["asserted"],
        "C3": compare(h2, "L", "D"), "L_vs_V": compare(h2, "L", "V"), "L_vs_G": compare(h2, "L", "G")}
    c3 = res["criteria"]["C3"]
    res["criteria"]["C3_pass"] = c3["wins"] > c3["losses"] and c3["p"] < 0.05
    res["criteria"]["verdict"] = ("retained" if res["criteria"]["C1"] and res["criteria"]["C2"] and res["criteria"]["C3_pass"]
                                  else "not retained" if not (res["criteria"]["C1"] and res["criteria"]["C2"])
                                  else "dictionary kept")
    return res


def summary(res: dict) -> str:
    lines = [f"seed {res['seed']}  sha {res['sha']}  families train/h1/h2 {res['families']}  sentences {res['sizes']}  "
             f"L patterns {res['L_patterns']}"]
    for k in ("train", "h1", "h2"):
        lines.append(f"  {k}: " + "  ".join(f"{n} {v['right']}/{v['n']} abst {v['abstained']} asserted {v['asserted']} "
                                             f"C1viol {v['c1_violations']}" for n, v in res[k].items()))
    c = res["criteria"]
    lines.append(f"  C1 {c['C1']}  C2 {c['C2']}  C3 {c['C3']} pass {c['C3_pass']}  L_vs_V {c['L_vs_V']}  verdict {c['verdict']}")
    for k in ("h1", "h2"):
        if res[k]["L"]["errors"]:
            lines.append(f"  L errors {k}: {res[k]['L']['errors']}")
    return "\n".join(lines)


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--measure", action="store_true", help="the measurement seed (logbook 266): run once, written")
    a = ap.parse_args(argv)
    if a.seed in (67, 89):
        raise SystemExit("seeds 67 and 89 are reserved for other trials")
    if a.seed == 97 and not a.measure:
        raise SystemExit("seed 97 is the measurement split: use --measure")
    if a.measure:
        done = list(OUT.glob(f"construction_lab_measure_{a.seed}_*.json"))
        if done:
            raise SystemExit(f"already measured: {done[0].name}")
    t0 = time.time()
    res = run(a.seed)
    res["seconds"] = round(time.time() - t0, 1)
    print(summary(res))
    import subprocess
    res["commit"] = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    tag = "measure" if a.measure else "dev"
    path = OUT / f"construction_lab_{tag}_{a.seed}_{time.strftime('%Y-%m-%d_%H%M%S')}.json"
    path.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(f"written {path.relative_to(ROOT)}")
    return res


if __name__ == "__main__":
    main()

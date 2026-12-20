"""
Logbook 276 (sandbox, 0 paid API call): a residence-operation reader built on a LOCAL natural-language-inference model
(Codex proposals relayed by Khaled 2026-12-16; Sainz et al. EMNLP 2021: relation extraction as entailment).

For a sentence with its person P and city C (entities given, as in H3), the model scores fixed English hypotheses
(H_CUR 'P lives in C.', H_MOVE 'P moved to C.', ...) as entailment / neutral / contradiction. Two readers decide the
operation of logbook 264 (SET, MOVE, KEEP, FORMER, CORRECT, NONE) or abstain:

- N  (witness, plain NLI): the operation whose hypothesis has the highest entailment; NONE if that is a non-residence
  hypothesis (work, visit, ...); abstain when the top entailment is below one threshold t.
- N+ (NLI + symbolic constraints, no argmax): an operation is chosen only when its defining hypotheses are entailed at
  >= hi AND every incompatible hypothesis stays < lo; NONE needs H_CUR not entailed (< lo) and either a rival relation
  entailed (>= hi) or H_CUR contradicted (>= hi); everything else abstains. Abstention writes nothing.

Thresholds are fitted on DEVELOPMENT data only (the generator's seeds 5 / 11 sentences and Claude's own free-wording
dev file tests_lab/worlds/nli_dev_free.json), then frozen in tests_lab/resultats/living/nli_params.json with their sha.
H3 stays sealed; a fresh H4 written by Dot decides (to pre-register).

    python -W ignore tools/nli_reader.py --score          # scores the dev sentences with the model (cached)
    python -W ignore tools/nli_reader.py --calibrate      # fits t (N) and hi / lo (N+) on dev, writes the params
    python -W ignore tools/nli_reader.py --report         # dev results of N, N+, L, V, G, A with the frozen params

Backend: transformers + a local copy of an NLI cross-encoder (default MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli).
Scores are cached by sha (sentence, hypothesis, model) in tests_lab/resultats/living/nli_cache_<model>.json, so a run on
another machine (Colab) can hand its cache over and the decisions are replayed offline.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import construction_lab as CL                                                  # noqa: E402

OUT = ROOT / "tests_lab" / "resultats" / "living"
DEV_FREE = ROOT / "tests_lab" / "worlds" / "nli_dev_free.json"
MODEL = "MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli"

# ----------------------------------------------------------------------------- hypotheses (fixed before any score)
HYP = {
    "CUR": "{P} lives in {C}.",
    "MOVE": "{P} moved to {C}.",
    "STILL": "{P} still lives in {C}.",
    "FORMER": "{P} used to live in {C}.",
    "NOTNOW": "{P} does not live in {C} anymore.",
    "CORRECT": "Something said earlier about where {P} lives was wrong.",
    "WORK": "{P} works in {C}.",
    "VISIT": "{P} visited {C}.",
    "STUDY": "{P} studies in {C}.",
    "BORN": "{P} was born in {C}.",
}
RIVALS = ("WORK", "VISIT", "STUDY", "BORN")
N_MAP = {"CUR": "SET", "MOVE": "MOVE", "STILL": "KEEP", "FORMER": "FORMER", "NOTNOW": "FORMER", "CORRECT": "CORRECT",
         **{r: "NONE" for r in RIVALS}}


def hypotheses(p: str, c: str) -> dict:
    return {k: h.replace("{P}", p).replace("{C}", c) for k, h in HYP.items()}


# ----------------------------------------------------------------------------- scoring backend + cache
def _key(premise: str, hyp: str, model: str) -> str:
    return hashlib.sha256(f"{model}\n{premise}\n{hyp}".encode()).hexdigest()[:20]


class Scorer:
    """Returns {'e': entailment, 'n': neutral, 'c': contradiction} probabilities; cached on disk."""

    def __init__(self, model: str = MODEL, offline_only: bool = False) -> None:
        self.model_name = model
        self.path = OUT / f"nli_cache_{model.replace('/', '__')}.json"
        self.cache = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        self.offline_only = offline_only
        self._m = None
        self.computed = 0

    def _load(self):
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        self._tok = AutoTokenizer.from_pretrained(self.model_name)
        import torch
        self._dev = "cuda" if torch.cuda.is_available() else "cpu"
        self._m = AutoModelForSequenceClassification.from_pretrained(self.model_name).eval().to(self._dev)
        print(f"NLI model on {self._dev}", flush=True)
        lab = {v.lower(): int(k) for k, v in self._m.config.id2label.items()}
        self._idx = {"e": lab["entailment"], "n": lab["neutral"], "c": lab["contradiction"]}

    def score_many(self, pairs: list) -> list:
        todo = [(p, h) for p, h in pairs if _key(p, h, self.model_name) not in self.cache]
        todo = list(dict.fromkeys(todo))
        if todo:
            if self.offline_only:
                raise SystemExit(f"{len(todo)} pairs not in the cache {self.path.name} (offline_only)")
            import torch
            if self._m is None:
                self._load()
            bs = 128 if self._dev == "cuda" else 32
            try:
                from tqdm.auto import tqdm
            except ImportError:                                     # progress bar optional
                def tqdm(x, **_k):
                    return x
            for i in tqdm(range(0, len(todo), bs), desc="NLI pairs", unit="batch", total=-(-len(todo) // bs)):
                batch = todo[i:i + bs]
                enc = self._tok([p for p, _ in batch], [h for _, h in batch], return_tensors="pt", padding=True,
                                truncation=True).to(self._dev)
                with torch.no_grad():
                    prob = torch.softmax(self._m(**enc).logits.float(), dim=-1).tolist()
                for (p, h), row in zip(batch, prob):
                    self.cache[_key(p, h, self.model_name)] = {k: round(row[j], 5) for k, j in self._idx.items()}
                self.computed += len(batch)
            self.path.write_text(json.dumps(self.cache, sort_keys=True), encoding="utf-8")   # once per call
        return [self.cache[_key(p, h, self.model_name)] for p, h in pairs]

    def profile(self, s: dict) -> dict:
        hy = hypotheses(s["p"], s["c"])
        sc = self.score_many([(s["text"], h) for h in hy.values()])
        return dict(zip(hy, sc))


# ----------------------------------------------------------------------------- readers
class N:
    """Witness: plain NLI, the most entailed hypothesis decides, one abstention threshold."""

    def __init__(self, scorer: Scorer, t: float) -> None:
        self.scorer, self.t = scorer, t

    def decide(self, prof: dict) -> str:
        k = max(prof, key=lambda h: prof[h]["e"])
        return N_MAP[k] if prof[k]["e"] >= self.t else "ABSTAIN"

    def read(self, s: dict) -> str:
        return self.decide(self.scorer.profile(s))


class NPlus:
    """NLI profile + symbolic constraints: defining hypotheses entailed, incompatible ones excluded, else abstain."""

    def __init__(self, scorer: Scorer, hi: float, lo: float) -> None:
        self.scorer, self.hi, self.lo = scorer, hi, lo

    def decide(self, prof: dict) -> str:
        e = {k: v["e"] for k, v in prof.items()}
        c = {k: v["c"] for k, v in prof.items()}
        hi, lo = self.hi, self.lo
        past = max(e["FORMER"], e["NOTNOW"])
        rival = max(e[r] for r in RIVALS)
        if e["CUR"] >= hi:                                          # lives in C now
            if past >= lo:                                          # also read as past: conflict
                return "ABSTAIN"
            strong = [k for k in ("CORRECT", "MOVE", "STILL") if e[k] >= hi]
            unsure = [k for k in ("CORRECT", "MOVE", "STILL") if lo <= e[k] < hi]
            if unsure or len(strong) > 1:
                return "ABSTAIN"
            return {"CORRECT": "CORRECT", "MOVE": "MOVE", "STILL": "KEEP"}[strong[0]] if strong else "SET"
        if e["CUR"] >= lo:
            return "ABSTAIN"
        if past >= hi and e["MOVE"] < lo and e["STILL"] < lo:      # lived there, not now
            return "FORMER"
        if past >= lo:
            return "ABSTAIN"
        if rival >= hi or c["CUR"] >= hi:                           # another relation, or residence denied
            return "NONE"
        return "ABSTAIN"

    def read(self, s: dict) -> str:
        return self.decide(self.scorer.profile(s))


class NHybrid:
    """Logbook 277 (dev iteration after n°276's dev report): NLI decides the CLASS of the sentence (current residence,
    past residence, nothing about residence) with N+'s constraints; the DISCOURSE operation inside 'current'
    (SET / MOVE / KEEP / CORRECT) comes from hand-written markers, which NLI does not separate (n°276: N+ SET 0 / 52,
    CORRECT 0 / 88 on dev). Markers were written after reading Claude's own dev file: H4 decides."""

    CORRECT = ("actually", "in fact", "correction", "i was wrong", "my mistake", "sorry", "to correct", "fix that",
               "got it wrong", "not where i told", "i meant", "rather")
    KEEP = ("still", "continues to", "continue to", "remains", "remain ", "stayed", "has stayed", "never left",
            "keeps living", "keep living", "is staying")
    MOVE = (" now ", "now lives", "moved", "relocated", "settled", "new home", "went to live", "changed cities",
            "these days", "has made", "recently", "just moved", "moving", "has gone to live", "packed")

    def __init__(self, scorer: Scorer, hi: float, lo: float) -> None:
        self.scorer, self.hi, self.lo = scorer, hi, lo

    def klass(self, prof: dict) -> str:
        e = {k: v["e"] for k, v in prof.items()}
        hi, lo = self.hi, self.lo
        past = max(e["FORMER"], e["NOTNOW"])
        rival = max(e[r] for r in RIVALS)
        if e["CUR"] >= hi and past < lo:
            return "CURRENT"
        if past >= hi and e["CUR"] < lo:
            return "PAST"
        if e["CUR"] < lo and past < lo and (rival >= hi or prof["CUR"]["c"] >= hi):
            return "NONE"
        return "ABSTAIN"

    def discourse(self, text: str, prof: dict) -> str:
        t = f" {text.lower()} "
        hits = [op for op, ms in (("CORRECT", self.CORRECT), ("KEEP", self.KEEP), ("MOVE", self.MOVE))
                if any(m in t for m in ms)]
        if len(hits) > 1:
            return "ABSTAIN"
        if hits:
            return hits[0]
        return "MOVE" if prof["MOVE"]["e"] >= self.hi else "SET"

    def decide(self, prof: dict, text: str = "") -> str:
        k = self.klass(prof)
        if k == "CURRENT":
            return self.discourse(text, prof)
        return {"PAST": "FORMER", "NONE": "NONE"}.get(k, "ABSTAIN")

    def read(self, s: dict) -> str:
        return self.decide(self.scorer.profile(s), s["text"])


# ----------------------------------------------------------------------------- development data
def dev_generator(seed: int) -> list:
    """The generator's sentences on a debug seed (5 or 11): every family, 4 sentences each, seed-specific names."""
    rng = random.Random(seed)
    return [dict(s, origin=f"gen{seed}") for s in CL.sentences(CL.families(), rng, CL.NAMES[:18], CL.CITIES[:18])]


def dev_free() -> list:
    out = []
    for d in json.loads(DEV_FREE.read_text(encoding="utf-8")):
        out.append({"text": d["sentence"], "p": d["person"], "c": d["city"], "op": d["op"], "family": d["id"],
                    "origin": "free"})
    return out


def dev_sets() -> dict:
    return {"gen5": dev_generator(5), "gen11": dev_generator(11), "free": dev_free()}


def score(rows: list, pred: list) -> dict:
    right = sum(p == r["op"] for r, p in zip(rows, pred))
    abst = sum(p == "ABSTAIN" for p in pred)
    per_op = {op: [sum(p == r["op"] for r, p in zip(rows, pred) if r["op"] == op), sum(r["op"] == op for r in rows)]
              for op in CL.OPS if any(r["op"] == op for r in rows)}
    return {"n": len(rows), "right": right, "abstained": abst, "asserted": len(rows) - right - abst,
            "c1_violations": sum(r["op"] == "NONE" and p not in ("NONE", "ABSTAIN") for r, p in zip(rows, pred)),
            "false_residence": sum(r["op"] in ("NONE", "FORMER") and p in ("SET", "MOVE", "KEEP", "CORRECT")
                                   for r, p in zip(rows, pred)),
            "per_op": per_op}


# ----------------------------------------------------------------------------- calibration (dev only)
GRID = [round(x / 100, 2) for x in range(30, 100, 5)]


def calibrate(profiles: dict, sets: dict) -> dict:
    """Pick thresholds on the pooled dev sets: fewest asserted errors first, then most right, then most conservative."""
    rows = [r for k in sets for r in sets[k]]
    profs = [profiles[k][i] for k in sets for i in range(len(sets[k]))]
    best_n = None
    for t in GRID:
        pred = [N(None, t).decide(p) for p in profs]
        sc = score(rows, pred)
        key = (sc["asserted"], -sc["right"], -t)
        if best_n is None or key < best_n[0]:
            best_n = (key, t, sc)
    best_p = None
    for hi in GRID:
        for lo in GRID:
            if lo > hi:
                continue
            pred = [NPlus(None, hi, lo).decide(p) for p in profs]
            sc = score(rows, pred)
            key = (sc["asserted"], -sc["right"], -hi, lo)
            if best_p is None or key < best_p[0]:
                best_p = (key, (hi, lo), sc)
    best_h = None
    texts = [r["text"] for r in rows]
    for hi in GRID:
        for lo in GRID:
            if lo > hi:
                continue
            pred = [NHybrid(None, hi, lo).decide(p, t) for p, t in zip(profs, texts)]
            sc = score(rows, pred)
            key = (sc["asserted"], -sc["right"], -hi, lo)
            if best_h is None or key < best_h[0]:
                best_h = (key, (hi, lo), sc)
    return {"NH": {"hi": best_h[1][0], "lo": best_h[1][1], "dev_pooled": best_h[2]},
            "N": {"t": best_n[1], "dev_pooled": best_n[2]},
            "N+": {"hi": best_p[1][0], "lo": best_p[1][1], "dev_pooled": best_p[2]}}


def params_sha(p: dict) -> str:
    core = {"model": p["model"], "hyp": p["hyp"], "N": {"t": p["N"]["t"]}, "N+": {"hi": p["N+"]["hi"], "lo": p["N+"]["lo"]}}
    if "NH" in p:
        core["NH"] = {"hi": p["NH"]["hi"], "lo": p["NH"]["lo"],
                      "markers": [NHybrid.CORRECT, NHybrid.KEEP, NHybrid.MOVE]}
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()[:16]


def load_params() -> dict:
    return json.loads((OUT / "nli_params.json").read_text(encoding="utf-8"))


def readers_from(params: dict, scorer: Scorer) -> dict:
    out = {"N": N(scorer, params["N"]["t"]), "N+": NPlus(scorer, params["N+"]["hi"], params["N+"]["lo"])}
    if "NH" in params:
        out["NH"] = NHybrid(scorer, params["NH"]["hi"], params["NH"]["lo"])
    return out


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--score", action="store_true")
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args(argv)
    sc = Scorer(a.model)
    sets = dev_sets()
    pairs = [(r["text"], h) for v in sets.values() for r in v for h in hypotheses(r["p"], r["c"]).values()]
    sc.score_many(pairs)                                   # one batched pass (logbook 276: was one call per sentence)
    profiles = {k: [sc.profile(r) for r in v] for k, v in sets.items()}
    res = {"model": a.model, "pairs_computed": sc.computed}
    if a.score:
        blob = sc.path.read_bytes() if sc.path.exists() else b""
        print(f"{sum(len(v) for v in sets.values())} dev sentences x {len(HYP)} hypotheses; computed now {sc.computed}; "
              f"cache {sc.path.relative_to(ROOT)} ({len(sc.cache)} pairs, sha {hashlib.sha256(blob).hexdigest()[:16]})")
    if a.calibrate:
        cal = calibrate(profiles, sets)
        params = {"logbook": 276, "model": a.model, "hyp": HYP, **cal}
        params["sha"] = params_sha(params)
        (OUT / "nli_params.json").write_text(json.dumps(params, indent=1), encoding="utf-8")
        res["params"] = params
        params["logbook"] = 277
        print(f"N t={cal['N']['t']}  N+ hi={cal['N+']['hi']} lo={cal['N+']['lo']}  NH hi={cal['NH']['hi']} "
              f"lo={cal['NH']['lo']}  params sha {params['sha']}")
    if a.report:
        params = load_params()
        rs = readers_from(params, sc)
        train = CL.build(97)["train"]                                  # L, V, G, A exactly as measured in n°268
        rs.update({k: CL.READERS[k](train) for k in ("L", "V", "G", "A")})
        rep = {}
        for k, rows in sets.items():
            rep[k] = {name: score(rows, [r.read(x) for x in rows]) for name, r in rs.items()}
            print(k, {name: (v["right"], v["abstained"], v["asserted"], v["false_residence"]) for name, v in rep[k].items()})
        res["report"] = rep
        res["params_sha"] = params["sha"]
        out = OUT / "nli_reader_dev_report.json"
        out.write_text(json.dumps(res, indent=1), encoding="utf-8")
        print(f"written {out.relative_to(ROOT)}")
    return res


if __name__ == "__main__":
    main()

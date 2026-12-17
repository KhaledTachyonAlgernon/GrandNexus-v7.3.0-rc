"""
Logbook 279 (sandbox, 0 API call): NA, an axis-factored residence reader (Khaled 2026-12-16 23:05: language is several
'cursors' of reality, one cursor cannot describe a space). Each axis is read on its own; the operation of logbook 264 is
a fixed, hand-written function of the axes (nothing learned):

- RELATION (local NLI model, tools/nli_reader.py scores): residence / other / unsure, by thresholds hi / lo.
- ORIGIN (spaCy lemma): 'grow up', 'be born', 'be raised' -> childhood or birth, NONE by convention n°266.
- TENSE (spaCy morphology of the root verb): past simple / present (present perfect counts as present) / future-modal.
- ASPECT (spaCy lemmas + adverbs): inception (move, relocate, settle, now, new home...), continuation (still, stay,
  remain, continue, keep, never left), termination (leave, away from, no longer, anymore, until, used to).
- POLARITY (spaCy 'neg' on the root, 'no longer'): negative / positive.
- STATUS (discourse markers): new information / correction.

operation(axes): ORIGIN -> NONE; RELATION other -> NONE; RELATION unsure, future-modal or two aspects -> abstain;
termination, negative, or past simple without aspect -> FORMER; correction -> CORRECT; inception -> MOVE;
continuation -> KEEP; otherwise SET. Consistency with the NLI (the axes must agree with the relation): an operation that
writes a current residence needs e(CUR) >= lo, FORMER needs e(CUR) < hi; otherwise abstain.

    python -W ignore tools/nli_axes.py --calibrate --report     # dev only; needs spaCy en_core_web_sm and the NLI cache
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import construction_lab as CL                                                  # noqa: E402
import nli_reader as NR                                                        # noqa: E402

OUT = NR.OUT
PARAMS = OUT / "nli_na_params.json"

ORIGIN_LEMMAS = {"grow": "up", "bear": None, "raise": None}
INCEPTION_LEMMAS = {"move", "relocate", "settle", "emigrate", "immigrate"}
INCEPTION_CUES = (" now ", "these days", "new home", "went to live", "go to live", "gone to live", "has made",
                  "changed cities", "recently")
CONTINUATION_LEMMAS = {"stay", "remain", "continue", "keep"}
CONTINUATION_CUES = (" still ", "never left", "never moved")
TERMINATION_LEMMAS = {"leave"}
TERMINATION_CUES = ("no longer", "anymore", "any more", " until ", "used to", "away from", "formerly")
CORRECTION_CUES = ("actually", "in fact", "correction", "i was wrong", "my mistake", "sorry", "to correct",
                   "fix that", "got it wrong", "not where i told", "i meant")
MODAL_AUX = {"will", "would", "could", "might", "may", "should", "shall"}

_NLP = None


def nlp():
    global _NLP
    if _NLP is None:
        import spacy
        _NLP = spacy.load("en_core_web_sm")
    return _NLP


def axes(text: str, prof: dict, hi: float, lo: float) -> dict:
    doc = nlp()(text)
    t = f" {text.lower().rstrip('.')} "
    root = next((w for w in doc if w.dep_ == "ROOT"), doc[0])
    verbs = [w for w in doc if w.pos_ in ("VERB", "AUX")]
    lemmas = {w.lemma_.lower() for w in verbs}
    # ORIGIN
    origin = any(w.lemma_ == "grow" and any(c.dep_ == "prt" and c.lower_ == "up" for c in w.children) for w in verbs) \
        or any(w.lemma_ in ("bear", "raise") and any(c.dep_ == "auxpass" for c in w.children) for w in verbs)
    # RELATION (NLI)
    e = {k: v["e"] for k, v in prof.items()}
    past = max(e["FORMER"], e["NOTNOW"])
    rival = max(e[r] for r in NR.RIVALS)
    if e["CUR"] >= hi or past >= hi:
        relation = "residence"
    elif e["CUR"] < lo and past < lo and (rival >= hi or prof["CUR"]["c"] >= hi):
        relation = "other"
    else:
        relation = "unsure"
    # TENSE
    aux = {c.lemma_.lower() for c in root.children if c.dep_ in ("aux", "auxpass")}
    if aux & MODAL_AUX:
        tense = "future_modal"
    elif "Past" in root.morph.get("Tense") and "have" not in aux and root.lemma_ != "use":
        tense = "past"
    elif root.lemma_ == "use" and any(c.dep_ == "xcomp" for c in root.children):
        tense = "past"
    else:
        tense = "present"
    # ASPECT
    asp = set()
    if lemmas & INCEPTION_LEMMAS or any(c in t for c in INCEPTION_CUES):
        asp.add("inception")
    if lemmas & CONTINUATION_LEMMAS or any(c in t for c in CONTINUATION_CUES):
        asp.add("continuation")
    if lemmas & TERMINATION_LEMMAS or any(c in t for c in TERMINATION_CUES):
        asp.add("termination")
    if "never left" in t or "never moved" in t:
        asp.discard("termination"), asp.discard("inception")
    if "away from" in t:
        asp.discard("inception")
    # POLARITY
    neg = any(c.dep_ == "neg" for c in root.children) or "no longer" in t
    if "never left" in t or "never moved" in t:
        neg = False
    # STATUS
    status = "correction" if any(c in t for c in CORRECTION_CUES) else "new"
    return {"relation": relation, "origin": origin, "tense": tense, "aspect": sorted(asp),
            "polarity": "negative" if neg else "positive", "status": status, "e_cur": e["CUR"]}


def operation(ax: dict, hi: float, lo: float) -> str:
    if ax["origin"]:
        return "NONE"
    if ax["relation"] == "other":
        return "NONE"
    if ax["relation"] == "unsure" or ax["tense"] == "future_modal" or len(ax["aspect"]) > 1:
        return "ABSTAIN"
    a = ax["aspect"][0] if ax["aspect"] else None
    if a == "termination" or ax["polarity"] == "negative" or (ax["tense"] == "past" and a is None):
        op = "FORMER"
    elif ax["status"] == "correction":
        op = "CORRECT"
    elif a == "inception":
        op = "MOVE"
    elif a == "continuation":
        op = "KEEP"
    else:
        op = "SET"
    if op == "FORMER" and ax["e_cur"] >= hi:                     # axes and relation disagree
        return "ABSTAIN"
    if op != "FORMER" and ax["e_cur"] < lo:
        return "ABSTAIN"
    return op


class NA:
    def __init__(self, scorer, hi: float, lo: float) -> None:
        self.scorer, self.hi, self.lo = scorer, hi, lo

    def decide(self, prof: dict, text: str) -> str:
        return operation(axes(text, prof, self.hi, self.lo), self.hi, self.lo)

    def read(self, s: dict) -> str:
        return self.decide(self.scorer.profile(s), s["text"])


def lexicon() -> list:
    return [sorted(ORIGIN_LEMMAS), sorted(INCEPTION_LEMMAS), INCEPTION_CUES, sorted(CONTINUATION_LEMMAS),
            CONTINUATION_CUES, sorted(TERMINATION_LEMMAS), TERMINATION_CUES, CORRECTION_CUES, sorted(MODAL_AUX)]


def params_sha(p: dict) -> str:
    core = {"model": p["model"], "hyp": NR.HYP, "hi": p["hi"], "lo": p["lo"], "lexicon": lexicon(),
            "spacy": p["spacy"], "spacy_model": p["spacy_model"]}
    return hashlib.sha256(json.dumps(core, sort_keys=True).encode()).hexdigest()[:16]


def load_params() -> dict:
    return json.loads(PARAMS.read_text(encoding="utf-8"))


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--calibrate", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args(argv)
    sc = NR.Scorer(offline_only=True)
    sets = NR.dev_sets()
    profs = {k: [sc.profile(r) for r in v] for k, v in sets.items()}
    rows = [r for k in sets for r in sets[k]]
    allp = [p for k in sets for p in profs[k]]
    ax_cache = {}
    if a.calibrate:
        best = None
        for hi in NR.GRID:
            for lo in NR.GRID:
                if lo > hi:
                    continue
                pred = []
                for r, p in zip(rows, allp):
                    key = (r["text"], hi, lo)
                    if key not in ax_cache:
                        ax_cache[key] = axes(r["text"], p, hi, lo)
                    pred.append(operation(ax_cache[key], hi, lo))
                s = NR.score(rows, pred)
                k = (s["asserted"], -s["right"], -hi, lo)
                if best is None or k < best[0]:
                    best = (k, hi, lo, s)
        import spacy
        params = {"logbook": 279, "model": NR.MODEL, "hi": best[1], "lo": best[2], "spacy": spacy.__version__,
                  "spacy_model": nlp().meta["version"], "dev_pooled": best[3]}
        params["sha"] = params_sha(params)
        PARAMS.write_text(json.dumps(params, indent=1), encoding="utf-8")
        print(f"NA hi={best[1]} lo={best[2]} params sha {params['sha']}")
    res = {}
    if a.report:
        params = load_params()
        na = NA(sc, params["hi"], params["lo"])
        others = NR.readers_from(NR.load_params(), sc)
        for k, v in sets.items():
            preds = {"NA": [na.read(r) for r in v], **{n: [r_.read(r) for r in v] for n, r_ in others.items()}}
            res[k] = {n: NR.score(v, p) for n, p in preds.items()}
            print(k, {n: (x["right"], x["abstained"], x["asserted"], x["false_residence"]) for n, x in res[k].items()})
        (OUT / "nli_axes_dev_report.json").write_text(json.dumps({"params_sha": params["sha"], "report": res}, indent=1),
                                                      encoding="utf-8")
    return res


if __name__ == "__main__":
    main()

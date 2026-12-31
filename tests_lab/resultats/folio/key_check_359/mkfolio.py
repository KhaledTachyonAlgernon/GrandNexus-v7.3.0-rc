"""Blind FOLIO packet. No model call; prints no item text.
python -W ignore mkfolio.py REPO FOLIO_DIR OUT_DIR KEY_DIR"""
import collections, hashlib, json, os, random, secrets, sys
from pathlib import Path
repo, data, out, keyd = map(Path, sys.argv[1:5]); os.environ["FOLIO_DIR"] = str(data); sys.path[:0] = [str(repo / "tools"), str(repo)]
import bench_folio as B
from grandnexus.nexus_logic import decide, parse
RES = repo / "tests_lab/resultats/folio"; N = {"oui": "yes", "non": "no", "inconnu": "unknown", "contradictoire": "contradictory"}; F = {v: k for k, v in N.items()}
n = lambda x: N.get(x, x)
V = B.load_items("validation", None); T = B.load_items("train", None); random.Random(1).shuffle(T); T = T[:100]
if B.freeze(V) != "ba7e986b949ccb6a" or B.freeze([{**i, "expected": F[i["expected"]]} for i in T]) != "ebe0c1fa3512a0e6": sys.exit("STOP sha")
I = {"v" + i["id"]: i for i in V}; I.update({"t" + i["id"]: i for i in T}); P = {k: {"translator": [], "direct": []} for k in I}
for f, s in [("folio_train_100_ebe0c1fa3512a0e6_2026-11-02_134254", "t")] + [("folio_validation_203_ba7e986b949ccb6a_2026-11-02_" + x, "v") for x in ("161235", "165849", "170904", "175559")]:
    for m, R in json.loads((RES / (f + ".json")).read_text(encoding="utf-8"))["rows"].items():
        if m in ("translator", "direct"):
            for r in sorted(R, key=lambda r: r["run"]): P[s + r["id"]][m].append(n(r["pred"]))
al = lambda k: P[k]["translator"] + P[k]["direct"]
D = [k for k in I if len(set(al(k))) > 1 or al(k)[0] not in ("unknown", I[k]["expected"])]
if len(D) != 76: sys.exit("STOP %d judged" % len(D))
def hard(k):
    if I[k]["expected"] == "unknown": return len(I[k]["text"].splitlines())
    d = RES / ("programs/folio_validation_203_ba7e986b949ccb6a_2026-11-02_161235" if k[0] == "v" else "programmes/folio_train_100_ebe0c1fa3512a0e6_2026-11-02_134254")
    v = decide(parse((d / (k[1:] + "_r0.nx")).read_text(encoding="utf-8")))
    return len(set(v.used))
rng = random.Random(20261231); taken = {I[k]["story"] for k in D}; C = {}
ok = [k for k in I if k not in D and set(al(k)) == {I[k]["expected"]}]
def take(K, m, kind):
    for k in K:
        if m and I[k]["story"] not in taken: taken.add(I[k]["story"]); C[k] = kind; m -= 1
    if m: sys.exit("STOP too few controls")
for lab, h in (("yes", 3), ("no", 3), ("unknown", 2)):
    K = sorted(k for k in ok if I[k]["expected"] == lab); rng.shuffle(K); take(sorted(K, key=hard, reverse=True), h, "hard")
for lab, r in (("yes", 2), ("no", 2), ("unknown", 4)):
    K = sorted(k for k in ok if I[k]["expected"] == lab); rng.shuffle(K); take(K, r, "random")
S = collections.defaultdict(list)
for k in D + list(C): S[I[k]["story"]].append(k)
O = sorted(S); rng.shuffle(O); key = {}; q = 0
T_ = ["""# Blind reading packet

This file does not say where the texts come from, nor what anyone answered.

Each text is a list of numbered sentences, followed by one or more statements. Judge each statement using ONLY what the text says:
- yes: the statement follows from the text
- no: the text implies that the statement is false
- unknown: the text settles neither
- contradictory: the text contradicts itself (its sentences cannot all be true together)

Rules of reading:
- Take the text as true even if it is false in the real world. Do not add outside knowledge.
- The ordinary meaning of words is allowed. Mere plausibility is not "yes", and silence is not "no".
- "If A then B" does not say that B requires A. "Either ... or" may or may not exclude both: if the answer depends on that choice, say so in your reason.
- Work each statement out step by step before answering. Judge each one separately.
"""]
for i, s in enumerate(O, 1):
    K = S[s]; rng.shuffle(K); T_.append("## Text %d\n\n%s\n" % (i, "\n".join("%d. %s" % (j, l.strip()) for j, l in enumerate([l for l in I[K[0]]["text"].splitlines() if l.strip()], 1))))
    for k in K:
        q += 1; key["Q%02d" % q] = dict(item=k, story=s, kind=C.get(k, "judged"), gold=I[k]["expected"], **P[k]); T_.append("- **Q%02d:** %s\n" % (q, I[k]["query"].strip()))
text = "\n".join(T_); p = out / "packet.md"
if p.exists(): sys.exit("STOP packet exists")
p.write_text(text, encoding="utf-8", newline="\n"); kj = json.dumps(dict(salt=secrets.token_hex(16), items=key), sort_keys=True, separators=(",", ":")); (keyd / "key.json").write_text(kj, encoding="utf-8")
print("questions", q, "texts", len(O), "judged", len(D), "controls", collections.Counter(C.values()), "chars", len(text))
print("control difficulty", {x: sorted((I[k]["expected"], hard(k)) for k in C if C[k] == x) for x in ("hard", "random")})
print("PACKET", hashlib.sha256(text.encode()).hexdigest()); print("KEY", hashlib.sha256(kj.encode()).hexdigest())

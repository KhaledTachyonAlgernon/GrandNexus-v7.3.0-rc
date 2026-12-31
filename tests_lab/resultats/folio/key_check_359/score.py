"""Applies rule.md. python -I score.py KEY A.txt B.txt   |   python -I score.py KEY --simulate
Answer lines: Q01 | yes | reason"""
import json, random, re, sys
from math import comb
LAB = ("yes", "no", "unknown", "contradictory"); K = json.load(open(sys.argv[1], encoding="utf-8"))["items"]
def read(p):
    r = {}
    for l in open(p, encoding="utf-8-sig"):
        m = re.match(r"\W*(Q\d\d)\W+(yes|no|unknown|contradictory)\b", l, re.I)
        if m:
            q, a = m[1].upper(), m[2].lower()
            if r.get(q, a) != a: sys.exit("STOP two answers for " + q)
            r[q] = a
    if set(r) != set(K): sys.exit("STOP missing or extra: %s" % sorted(set(K) ^ set(r)))
    return r
bad = lambda P, t: sum(p != "unknown" and p != t for p in P) / len(P)
def reading(cand, side, s):
    J = [q for q in K if K[q]["kind"] == "judged" and K[q]["item"][0] == s]; g = c = 0; st = {}
    for q in J:
        e = [(bad(K[q]["translator"], t), bad(K[q]["direct"], t)) for t in cand[q]]
        x, y = (max if side == "UNFAVOURABLE" else min)(e, key=lambda v: v[0] - v[1]); g += x; c += y; st[K[q]["story"]] = st.get(K[q]["story"], 0) + x - y
    w = sum(v < -1e-9 for v in st.values()); l = sum(v > 1e-9 for v in st.values()); n = w + l
    p = min(1, 2 * sum(comb(n, i) for i in range(min(w, l) + 1)) / 2 ** n) if n else 1
    return dict(gn=round(g, 2), claude=round(c, 2), stories="%d/%d" % (w, l), p=round(p, 5), ahead=w > l and p < .05)
def decide(A, B, show=print):
    fine = True
    for nm, R in (("A", A), ("B", B)):
        h = {k: [R[q] == K[q]["gold"] for q in K if K[q]["kind"] == k] for k in ("hard", "random")}; t = sum(map(sum, h.values())); f = t >= 14 and sum(h["hard"]) >= 6; fine &= f
        show("judge", nm, "controls %d/16, hard %d/8" % (t, sum(h["hard"])), "ok" if f else "FAILED")
    J = [q for q in K if K[q]["kind"] == "judged"]; cand = {q: {A[q], B[q]} for q in J}
    show("judges agree %d/%d; both with the key %d; both against it %d" % (sum(A[q] == B[q] for q in J), len(J), sum(A[q] == B[q] == K[q]["gold"] for q in J), sum(A[q] == B[q] != K[q]["gold"] for q in J)))
    res = {}
    for s, nm in (("v", "S1 validation"), ("t", "S2 train")):
        U, F = reading(cand, "UNFAVOURABLE", s), reading(cand, "FAVOURABLE", s); show(nm, "UNFAVOURABLE", U, "FAVOURABLE", F)
        res[nm] = "NO DECISION" if not fine else "KEEP" if U["ahead"] and U["gn"] <= U["claude"] / 2 else "WITHDRAW" if not F["ahead"] and F["gn"] > F["claude"] / 2 else "CHANGE WORDING"; show(nm, "->", res[nm])
    return res
if sys.argv[2] != "--simulate": decide(read(sys.argv[2]), read(sys.argv[3])); sys.exit()
gold = {q: K[q]["gold"] for q in K}; cl = {q: (K[q]["direct"][0] if K[q]["kind"] == "judged" else gold[q]) for q in K}; gn = {q: (K[q]["translator"][0] if K[q]["kind"] == "judged" else gold[q]) for q in K}
for nm, A, B in (("both judges follow the key", gold, gold), ("both follow Claude alone", cl, cl), ("both follow GrandNexus", gn, gn), ("one follows the key, one Claude alone", gold, cl), ("a judge who always says unknown", {q: "unknown" for q in K}, gold)):
    print("\n==", nm); decide(A, B)
print("\n== each disputed label goes to Claude alone with probability x, 400 draws, both judges alike")
import collections
for x in (.1, .25, .5, .75, .9):
    r = random.Random(1); c = {"S1 validation": collections.Counter(), "S2 train": collections.Counter()}
    for _ in range(400):
        A = {q: cl[q] if r.random() < x else gold[q] for q in K}
        for k, v in decide(A, A, lambda *a: None).items(): c[k][v] += 1
    print(x, {k: dict(v) for k, v in c.items()})

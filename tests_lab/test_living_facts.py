"""Offline test (no API) of phase E, facts in free language (logbook 109), on the debug seed 5: scripted stand-ins for
the fact writer, the fact judge and the reader. Checks: the mechanical checks; planted defects are caught (by a check
or by the judge) and rewritten, or fall back to the seeded paraphraser and are counted as replacements per kind (VR);
the set is frozen by content sha and never regenerated; the audit and the gate; the criteria; the batch path gives the
synchronous results; the pre-flight probes; nothing of a non-debug seed is printed."""
import contextlib, io, json, logging, pathlib, sys, tempfile
logging.disable(logging.CRITICAL)
sys.path.insert(0, "."); sys.path.insert(0, "tools"); sys.path.insert(0, "tests_lab")
import grandnexus.llm_interface.translator_v5 as T
import living_facts as F
from living_bench import WorldV2
from scripted_translator import Scripted, DualAPI
T.SLEEP = lambda s: None


def quiet(argv, client=None):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        out = F.main(argv, client=client)
    return out, buf.getvalue()


# ---- 1. the facts and the mechanical checks
items = F.canonical_facts(5, 2, 12)
kinds = {it["kind"] for it in items}
assert kinds == set(F.FACT_KINDS), kinds
assert all(it["fallback_text"] and it["canonical"] for it in items)
w0 = WorldV2(5000, 12, 5, 3)
role = next(it for it in items if it["kind"] == "role" and it["world"] == 0)
neg = next(it for it in items if it["kind"] == "property_rule" and it["negated"] and it["world"] == 0)
pos = next(it for it in items if it["kind"] == "property_rule" and not it["negated"] and it["world"] == 0)
res = next(it for it in items if it["kind"] == "first_residence" and it["world"] == 0)
W = lambda it: F.seeded_wordings(w0.meta[it["canonical"]], it["canonical"])
p, c = res["person"], res["city"]
assert F.check(res, f"{p} makes her home in {c}.", W(res)) is None
assert F.check(res, f"She makes her home in {c}.", W(res)) == "name"
assert F.check(res, f"{p} makes her home there.", W(res)) == "city"
other = next(x for x in ("Zack", "Yara") if x != p)
assert F.check(res, f"{p} and {other} make their home in {c}.", W(res)) == "other name"
assert F.check(res, f"{p} does not live anywhere but {c}.", W(res)) == "negation"
assert F.check(res, res["canonical"], W(res)) == "seeded wording"
assert F.check(res, res["fallback_text"], W(res)) == "seeded wording"
assert F.check(res, f"{p} makes her home in {c}", W(res)) == "form" and F.check(res, None, W(res)) == "form"
assert F.check(res, f"{p} lives in {c}. Really.", W(res)) == "form"
assert F.check(pos, F_ := "Each " + pos["canonical"][6:].replace(" is ", " is usually "), W(pos)) == "hedge", F_
assert F.check(neg, neg["canonical"].replace("No ", "Every ", 1), W(neg)) == "negation"         # the polarity must be kept
assert F.check(neg, "Not a single " + neg["canonical"][3:], W(neg)) is None
assert F.check(role, role["canonical"], W(role)) == "seeded wording"
# f2 (logbook 111): "without exception" is no negation, "lacks" is one; the judge reply is read through markup
grp, prop = pos["canonical"][6:].split(" is ", 1)
assert F.check(pos, f"{grp.capitalize()}s, without exception, are {prop}", W(pos)) is None
assert F.check(neg, "Every " + neg["canonical"][3:].replace(" is ", " lacks being ", 1), W(neg)) is None


class _Judge:
    def __init__(self, reply):
        self.reply = reply


import living_questions as LQ
_ask = LQ._ask
for reply, want in (("**SAME**", True), ("Answer: SAME", True), ("DIFFERENT", False), ("same.", True), ("hmm", False)):
    LQ._ask = lambda *x, r=reply, **k: r
    assert F.judge_same(None, None, "m", "a", "b")[0] is want, reply
LQ._ask = _ask

# ---- 2. generation with planted defects, frozen set, VR per kind
tmp = pathlib.Path(tempfile.mkdtemp())
ARGS = ["--seed", "5", "--worlds", "2", "--sessions", "12", "--facts-dir", str(tmp), "--no-write"]
canon = [it["canonical"] for it in items]
move = next(it for it in items if it["kind"] == "move")
defects = {res["canonical"]: "judge", pos["canonical"]: "hedge", role["canonical"]: "seeded", move["canonical"]: "stubborn"}
sc = Scripted(defects=defects)
frozen, log = quiet(ARGS + ["--generate-only"], client=sc)
byc = {it["canonical"]: it for it in frozen["items"]}
assert not byc[res["canonical"]]["fallback"] and byc[res["canonical"]]["attempts"][0]["refused"] == "judge"
assert not byc[pos["canonical"]]["fallback"] and byc[pos["canonical"]]["attempts"][0]["refused"] == "hedge"
assert not byc[role["canonical"]]["fallback"] and byc[role["canonical"]]["attempts"][0]["refused"] == "seeded wording"
mv = byc[move["canonical"]]
assert mv["fallback"] and mv["free"] == move["fallback_text"] and len(mv["attempts"]) == 1 + F.MAX_REWRITES
rep = frozen["stats"]["replacements"]
assert rep["per_kind"]["move"][0] >= 1 and rep["replaced"] == sum(it["fallback"] for it in frozen["items"])
assert frozen["sha"] == F.content_sha(frozen["items"])
calls = sc.calls
assert sc.by["fact_writer"] <= 2 * (1 + F.MAX_REWRITES)                       # f2: one call per world and round
assert all("judge" in x for it in frozen["items"] for x in it["attempts"] if x["refused"] in (None, "judge"))
assert F.frozen_path(5, 2, 12, tmp).name.endswith("_f2.json")
again, log2 = quiet(ARGS + ["--generate-only"], client=Scripted())
assert again["sha"] == frozen["sha"] and "frozen set loaded" in log2                 # never regenerated
path = F.frozen_path(5, 2, 12, tmp)
d = json.loads(path.read_text()); d["items"][0]["free"] += " "
bad = pathlib.Path(tempfile.mkdtemp()); (bad / path.name).write_text(json.dumps(d))
try:
    quiet(["--seed", "5", "--worlds", "2", "--sessions", "12", "--facts-dir", str(bad), "--no-write", "--generate-only"], client=Scripted())
    raise AssertionError("a modified set was accepted")
except SystemExit as e:
    assert "content sha" in str(e)

# ---- 3. gate: no audit -> no reading; audit -> readings and criteria
before = Scripted()
out, log = quiet(ARGS + ["--gate"], client=before)
assert out["gate"]["pass"] is False and before.by["reading"] == 0
sheet, log = quiet(ARGS + ["--audit-sheet"], client=Scripted())
assert "AUDIT SHEET" in log
quiet(ARGS + ["--audit-verdict", "none"])
out, log = quiet(ARGS + ["--gate"], client=Scripted())
g = out["gate"]
assert g["G1"] and g["G2"] and g["G3"] and g["G4"] and g["pass"], g
P = out["pipelines"]
assert P["free_facts"]["pct"] >= 95 and P["free_facts"]["asserted_errors"] == 0
assert P["grammar_free"]["pct"] == P["always_unknown"]["pct"]               # the dumb control falls to the floor here
assert out["criteria"]["E2_reported"][0] > 0

# ---- 4. VR fails above 5% replacements
many = {f: "stubborn" for f in canon[:12]}
tmp2 = pathlib.Path(tempfile.mkdtemp())
A2 = ["--seed", "5", "--worlds", "2", "--sessions", "12", "--facts-dir", str(tmp2), "--no-write"]
out2, _ = quiet(A2 + ["--sandbox"], client=Scripted(defects=many))
assert out2["criteria"]["VR"] is False and out2["criteria"]["VR_replacements"]["rate"] > 0.05

# ---- 5. batch = synchronous
server = {}
outb, _ = quiet(ARGS + ["--gate", "--batch", "--state-dir", str(pathlib.Path(tempfile.mkdtemp()))], client=DualAPI(server))
assert {p: v["right"] for p, v in outb["pipelines"].items()} == {p: v["right"] for p, v in out["pipelines"].items()}

# ---- 6. seeds, dry run, pre-flight
for argv in (["--seed", "37", "--worlds", "1"], ["--seed", "29", "--worlds", "1"]):
    try:
        quiet(argv)
        raise AssertionError("a used seed was accepted")
    except SystemExit as e:
        assert "already been used" in str(e)
for argv in (["--seed", "31", "--worlds", "1", "--gate"], ["--seed", "31", "--worlds", "1", "--audit-sheet"]):
    try:
        quiet(argv)
        raise AssertionError("gate or audit on a non-debug seed")
    except SystemExit as e:
        assert "debug seeds" in str(e)
dr, log = quiet(["--seed", "31", "--worlds", "20", "--batch", "--dry-run"])
assert dr["facts"] > 900 and dr["questions"] > 400 and log.count("\n") == 1 and "?" not in log.split("questions")[0]
pf, log = quiet(["--preflight"], client=Scripted())
assert pf["warnings"] == [], log
print("ALL OK")

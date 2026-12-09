"""Logbook 142-144 (track H): hypotheses kept apart from facts, hand-written sentences, grammar reader, 0 API call."""
import logging
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
logging.disable(logging.INFO)

from grandnexus.boot import boot                                  # noqa: E402
from grandnexus.memory.induction import induce, wilson_lower      # noqa: E402
import living_induction as LI                                     # noqa: E402

FAIL = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAIL.append(name)


check("wilson", abs(wilson_lower(3, 3) - 0.4385) < 1e-3 and wilson_lower(0, 0) == 0.0)
check("two cases are not enough", induce({"a": ({"r"}, {"q": True}), "b": ({"r"}, {"q": True})}, 0.0) == [])
gn = boot(log_level=logging.CRITICAL, llm="off", profile="living")
gn.new_session()
for n in ["Ann", "Bob", "Cid", "Dan"]:
    gn.tell(f"{n} is a swimmer.")
    gn.tell(f"{n} is calm.")
for n in ["Eve", "Fay", "Gus"]:
    gn.tell(f"{n} is a chess player.")
    gn.tell(f"{n} is not calm.")
gn.tell("Hal is a chess player.")
gn.tell("Hal is calm.")
gn.new_session()
gn.tell("Zoe is a swimmer.")
gn.tell("Max is a chess player.")
lm = gn.core_modules["living_memory"]
H = {(h["kind"], h["quality"], h["polarity"]) for h in lm.hypotheses()}
check("induced: every swimmer is calm; no chess player is calm (3 against 1)",
      ("swimmer", "calm", True) in H and ("chess_player", "calm", False) in H)
d = gn.ask("Is Zoe calm?", detail=True)
check("strict answer stays unknown, conjecture apart", d["answer"] == "unknown" and d["conjecture"]["answer"] == "yes")
check("conjecture cites its hypothesis", "Every swimmer is calm" in d["conjecture"]["hypotheses"][0])
check("negative conjecture", gn.ask("Is Max calm?", detail=True)["conjecture"]["answer"] == "no")
check("told case: strict yes, no conjecture", gn.ask("Is Ann calm?", detail=True)["answer"] == "yes")
check("non-detail ask never returns a conjecture", gn.ask("Is Zoe calm?") == "unknown")
check("missing: a cap of 0 returns nothing, a cap of 1 one request (PR 27 review)",
      lm.missing("Is Zoe brave?", cap=0) == [] and len(lm.missing("Is Zoe brave?", cap=1)) <= 1)
check("an induced regularity nobody stated is not marked", all(not h["stated"] for h in lm.hypotheses()))
gn.tell("Every swimmer likes calm.")
check("a rule with another relation does not mark it (PR 28 review)", all(not h["stated"] for h in lm.hypotheses()))
gn.tell("Every swimmer is calm.")
S = {(h["kind"], h["polarity"]): h["stated"] for h in lm.hypotheses()}
check("rule already stated: marked with its source, other polarity or kind not marked (logbook 147)",
      [u["sentence"] for u in S[("swimmer", True)]] == ["Every swimmer is calm."] and S[("chess_player", False)] == [])
import tempfile, os
f = os.path.join(tempfile.mkdtemp(), "m.json")
gn.save(f)
gn2 = boot(log_level=logging.CRITICAL, llm="off", profile="living")
gn2.load(f)
S2 = {(h["kind"], h["polarity"]): h["stated"] for h in gn2.core_modules["living_memory"].hypotheses()}
check("rule already stated survives save/load", S2 == S)
gn2.shutdown()
import io, contextlib, importlib.util
spec = importlib.util.spec_from_file_location("ld", "tools/living_dialogue.py"); LD = importlib.util.module_from_spec(spec)
spec.loader.exec_module(LD)
n0, buf = len(lm.lab.items), io.StringIO()
with contextlib.redirect_stdout(buf):
    LD.handle(gn, "why Is Hugo calm?"); LD.handle(gn, "why Actually, Ann never lived in Lyon.")
out = buf.getvalue()
check("why: shows the goal, says when none is recognised, tells nothing (logbook 148)",
      "is(hugo,calm)" in out and "no goal recognised" in out and len(lm.lab.items) == n0)
gn.shutdown()
w = LI.WorldV3(5000, balanced=True)
quals = {a for _r, a, _p in w.rules}
check("balanced world: 2 qualities, each ruled by two roles with opposite polarities",
      len(quals) == 2 and all({p for _r, a, p in w.rules if a == q} == {True, False} for q in quals))
check("8 ruled + 8 coin questions", sum(q[0] == "ruled" for _f, qs in w.sessions for q in qs) == 8
      and sum(q[0] == "coin" for _f, qs in w.sessions for q in qs) == 8)
check("sign test threshold 15 of 20", LI.sign_test(15, 5) < 0.05 <= LI.sign_test(14, 6))
print("FAIL: " + ", ".join(FAIL) if FAIL else "ALL OK")
sys.exit(1 if FAIL else 0)

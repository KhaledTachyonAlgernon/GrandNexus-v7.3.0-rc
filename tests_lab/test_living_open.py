"""Logbook 135 (track Q): open questions on the living profile, hand-written sentences, grammar reader, 0 API call."""
import logging
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests_lab"))
logging.disable(logging.INFO)

from grandnexus.boot import boot                                  # noqa: E402
import living_open as LO                                          # noqa: E402

FAIL = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAIL.append(name)


def fresh():
    return boot(log_level=logging.CRITICAL, llm="off", profile="living")


gn = fresh()
gn.new_session()
for t in ["Bob is a chess player.", "Every chess player is a thinker.", "No thinker is calm.", "Every swimmer is brave.",
          "Bob lives in Lyon.", "Ann lives in Tours.", "Ann is a swimmer."]:
    gn.tell(t)
before = [gn.ask(q) for q in ("Is Bob calm?", "Does Bob live in Lyon?", "Is Ann brave?")]
gn.new_session()
gn.tell("Bob lives in Paris.")
check("where now", gn.ask("Where does Bob live?") == ["paris"])
check("where before, with old and new residence cited in order",
      [u["sentence"] for u in gn.ask("Where did Bob live before?", detail=True)["answers"][0]["support"]]
      == ["Bob lives in Lyon.", "Bob lives in Paris."])
check("no former residence: empty", gn.ask("Where did Ann live before?") == [])
check("unknown person: empty, no invention", gn.ask("Where does Carl live?") == [])
check("who lives in a lemmatised city", gn.ask("Who lives in Tours?") == ["ann"])
check("the city as told", gn.ask("Where does Ann live?") == ["tours"])
check("who lives: the moved person left out", gn.ask("Who lives in Lyon?") == [])
check("what is: roles, classes, qualities with polarity", gn.ask("What is Bob?") == ["chess_player", "thinker", "not calm"])
check("who is: negative reported", gn.ask("Who is calm?") == ["not bob"])
check("who is: nobody known", gn.ask("Who is strong?") == [])
d = gn.ask("What is Bob?", detail=True)
check("every element has a support", all(e["support"] and e["support_complete"] for e in d["answers"]))
check("no completeness field", not any(k in d for k in ("complete", "only")))
check("yes/no unchanged after open questions",
      [gn.ask(q) for q in ("Is Bob calm?", "Does Bob live in Lyon?", "Is Ann brave?")] == ["no", "no", "yes"]
      and before == ["no", "yes", "yes"])
tmp = pathlib.Path(tempfile.mkdtemp()) / "m.json"
gn.save(tmp)
gn2 = fresh()
gn2.load(tmp)
qs = ["Where does Bob live?", "Where did Bob live before?", "Who lives in Tours?", "What is Bob?", "Who is brave?"]
check("same open answers and supports after reload",
      [gn.ask(q, detail=True)["answers"] for q in qs] == [gn2.ask(q, detail=True)["answers"] for q in qs])
gn.shutdown()
gn2.shutdown()

gn = fresh()                                     # PR 25 review: a name the extractor lemmatises (James -> jame)
gn.new_session()
for t in ["James lives in Lyon.", "James is a swimmer.", "Every swimmer is brave."]:
    gn.tell(t)
check("a name ending in s", gn.ask("Where does James live?") == ["lyon"] and gn.ask("What is James?") == ["brave", "swimmer"]
      and gn.ask("Who is brave?") == ["james"] and gn.ask("Who lives in Lyon?") == ["james"])
gn.shutdown()

# the bench's gold and scorer: gold built from the world's records, not from the memory
world, oq = LO.world_data(5, 0, 12)
check("separate generator: the world's yes/no questions are unchanged",
      [qs for _f, qs in world.sessions] == [qs for _f, qs in LO.WorldV2(5000, 12, 5, 3).sessions])
check("open questions from session 2, at most 2 per session", all(s >= 2 for s, *_x in oq)
      and max(sum(1 for s, *_x in oq if s == t) for t in range(12)) <= 2)
told = [(0, "Bob is a chess player."), (0, "Every chess player is a thinker."), (1, "Bob lives in Lyon."), (2, "Bob lives in Nice.")]


class W:
    meta = {"Bob is a chess player.": ("Bob", "instance_of", "chess player", True),
            "Every chess player is a thinker.": ("chess player", "is_a", "thinker", True),
            "Bob lives in Lyon.": ("Bob", "lives in", "Lyon", True), "Bob lives in Nice.": ("Bob", "lives in", "Nice", True)}
    people = ["Bob", "Ann"]


check("gold where_before", LO.gold_of(W, told, "where_before", "Bob") == [("lyon", "no")])
check("gold what_is", LO.gold_of(W, told, "what_is", "Bob") == [("chess_player", "yes"), ("thinker", "yes")])
check("gold who_lives", LO.gold_of(W, told, "who_lives", "Lyon") == [])
check("C_words where_before", LO.c_words("where_before", "Bob", told, W.people) == [("lyon", "no")])
check("C_words what_is misses the class", LO.c_words("what_is", "Bob", told, W.people) == [("chess_player", "yes")])
check("sign test", LO.sign_test(10, 0) < 0.01 and LO.sign_test(3, 3) == 1.0)

# logbook 149 (sandbox): retroactive correction of a told statement
g = fresh()
lmr = g.core_modules["living_memory"]
g.tell("Ann lives in Lyon.")
g.tell("Ann is a swimmer.")
g.new_session()
g.tell("Ann lives in Marseille.")
check("retract: before, Lyon is a former residence", g.ask("Where did Ann live before?") == ["lyon"])
check("retract: an untold sentence retracts nothing", lmr.retract("Ann lives in Nice.") == 0)
check("retract: one telling retracted", lmr.retract("ann lives in lyon") == 1)
check("retract: Marseille stays current, Lyon is no former residence",
      g.ask("Where does Ann live?") == ["marseille"] and g.ask("Where did Ann live before?") == []
      and g.ask("Does Ann live in Marseille?") == "yes" and g.ask("Is Ann a swimmer?") == "yes")
check("retract: the journal keeps the told sentence and its correction",
      ["tell", "Ann lives in Lyon."] in lmr.journal and any(e[0] == "retract" for e in lmr.journal)
      and list(lmr.retracted()) == [lmr.journal.index(["tell", "Ann lives in Lyon."])])
check("retract: a second retraction finds nothing", lmr.retract("Ann lives in Lyon.") == 0)
f = pathlib.Path(tempfile.mkdtemp()) / "r.json"
g.save(f)
g2 = fresh()
g2.load(f)
check("retract: same answers and journal after save/load",
      g2.ask("Where did Ann live before?") == [] and g2.ask("Where does Ann live?") == ["marseille"]
      and g2.core_modules["living_memory"].retracted() == lmr.retracted())
g.tell("Ann lives in Lyon.")
check("retract: told again later, it counts again (a new telling)", g.ask("Where does Ann live?") == ["lyon"]
      and g.ask("Where did Ann live before?") == ["marseille"])

import io, contextlib                                                # noqa: E402
import reader_compare as RC                                          # noqa: E402
from scripted_translator import Scripted                             # noqa: E402
with contextlib.redirect_stdout(io.StringIO()):
    rc = RC.main([], client=Scripted())
check("reader_compare: both readers run offline with a scripted client, counts as announced (logbook 149)",
      rc["readings"] == 5 and rc["questions"] == 9 and 0 < rc["calls"] <= rc["calls_worst"])

# logbook 151: open questions on the LLM reader (canned readings, 0 call)
from grandnexus.llm_interface.translator_v5 import FakeClient       # noqa: E402
canned = ['lives_in(ann, lyon). @ "Ann lives in Lyon"', 'lives_in(ann, marseille). @ "Ann lives in Marseille"',
          '? lives_in(ann, City).', 'lives_in(ann, lyon). @ "Ann lives in Lyon"']
gt, trt = RC.boot_reader("translator", FakeClient(canned))
gt.tell("Ann lives in Lyon.")
gt.new_session()
gt.tell("Ann lives in Marseille.")
now, bef = gt.ask("Where does Ann live?", detail=True), gt.ask("Where did Ann live before?", detail=True)
check("LLM reader: where now = marseille, cited", now["answer"] == ["marseille"]
      and [u["sentence"] for u in now["answers"][0]["support"]] == ["Ann lives in Marseille"])
check("LLM reader: where before = lyon, cited with the move", bef["answer"] == ["lyon"]
      and [(u["session"], u["sentence"]) for u in bef["answers"][0]["support"]] == [(0, "Ann lives in Lyon"), (1, "Ann lives in Marseille")])
check("LLM reader: canonical open questions make no call", len(trt.receipts) == 2)
check("LLM reader: who lives in / what is not handled: I don't know",
      gt.ask("Who lives in Lyon?", detail=True)["unhandled"] and gt.ask("What is Ann?") == [])
fw = gt.ask("Where was Ann living?", detail=True)
check("LLM reader: open question in free wording (variable goal): abstains", fw["answer"] == "unknown" and fw["open_unhandled"])
gt.new_session()
gt.tell("Ann lives in Lyon.")
check("LLM reader: back to Lyon: current lyon, former marseille only (never the current city)",
      gt.ask("Where does Ann live?") == ["lyon"] and gt.ask("Where did Ann live before?") == ["marseille"])

# logbook 153 (Codex review): provenance of "where before" by replaying the citations alone
g = fresh()
g.tell("Ann lives in Lyon.")
g.tell("Bob is a swimmer.")
g.new_session()
g.tell("Ann lives in Marseille.")
el = g.ask("Where did Ann live before?", detail=True)["answers"][0]
check("where before: replaying only the cited sentences gives Lyon back as former residence",
      LO.replay_open(el["support"], "Where did Ann live before?") == [("lyon", "no")])
weak = [{"session": 0, "sentence": "Ann does not live in Lyon."}]
check("where before: a statement that Ann does not live in Lyon is not enough",
      LO.replay_open(weak, "Where did Ann live before?") == [])
check("where before: the new residence alone is not enough",
      LO.replay_open([{"session": 1, "sentence": "Ann lives in Marseille."}], "Where did Ann live before?") == [])
g.shutdown()
gw, _trw = RC.boot_reader("translator", FakeClient(['not lives_in(ann, lyon). @ "Ann does not live in Lyon"']))
gw.tell("Ann does not live in Lyon.")
check("LLM reader: a told negation alone gives no former residence", gw.ask("Where did Ann live before?") == [])

# logbook 154: retroactive correction on the LLM reader (canned readings, 0 call)
import correction_trial as CT                                       # noqa: E402
with contextlib.redirect_stdout(io.StringIO()):
    ct = CT.main(["--fake"])
check("correction A: 'no longer lives' keeps Lyon as former residence", ct["A"]["answers"]["Where did Ann live before?"] == ["lyon"])
check("correction B: 'never lived' retracts it, Marseille still current",
      ct["B"]["answers"] == {"Where does Ann live?": ["marseille"], "Where did Ann live before?": []} and not ct["B"]["pending"])
check("correction C: two told texts hold it: asks, memory unchanged", ct["C"]["pending"]
      and ct["C"]["answers"] == {"Where does Ann live?": ["lyon"], "Where did Ann live before?": ["marseille"]})
L2 = 'swimmer(ann). @ "Ann is a swimmer"\nlives_in(ann, lyon). @ "lives in Lyon"'
gc, _ = RC.boot_reader("translator", FakeClient([L2, CT.CANNED["Ann lives in Marseille."], CT.CANNED["Actually, Ann never lived in Lyon."]]))
lmc = gc.core_modules["living_memory"]
lmc.corrections = True
gc.tell("Ann is a swimmer and lives in Lyon.")
gc.new_session()
gc.tell("Ann lives in Marseille.")
gc.tell("Actually, Ann never lived in Lyon.")
check("correction: only the denied statement of a longer text is retracted",
      gc.ask("Where did Ann live before?") == [] and gc.ask("Is Ann a swimmer?") == "yes"
      and lmc.last_correction["retracted"][0]["statements"] == ["lives_in(ann,lyon)"])
fc = pathlib.Path(tempfile.mkdtemp()) / "c.json"
gc.save(fc)
gc2, _ = RC.boot_reader("translator", FakeClient([]))
gc2.load(fc)
check("correction: same answers after save/load, no call",
      gc2.ask("Where did Ann live before?") == [] and gc2.ask("Where does Ann live?") == ["marseille"] and gc2.ask("Is Ann a swimmer?") == "yes")
gp, _ = RC.boot_reader("translator", FakeClient([CT.CANNED["Ann lives in Lyon."], CT.CANNED["Ann lives in Marseille."],
                                                CT.CANNED["Ann lives in Lyon."], CT.CANNED["Actually, Ann never lived in Lyon."]]))
lmp = gp.core_modules["living_memory"]
lmp.corrections = True
gp.tell("Ann lives in Lyon."); gp.new_session(); gp.tell("Ann lives in Marseille."); gp.new_session(); gp.tell("Ann lives in Lyon.")
n0 = len(lmp.journal)
gp.tell("Actually, Ann never lived in Lyon.")
check("correction: ambiguous: nothing written until the person chooses", len(lmp.journal) == n0 and lmp.pending_correction)
lmp.resolve_correction(1)
check("correction: only the chosen telling (session 2) is retracted (session 0 stays), the correction stored",
      gp.ask("Where does Ann live?") == ["marseille"] and gp.ask("Where did Ann live before?") == ["lyon"]
      and lmp.last_correction["retracted"][0]["session"] == 2)
gn0, _ = RC.boot_reader("translator", FakeClient([CT.CANNED["Ann lives in Lyon."], CT.CANNED["Actually, Ann never lived in Lyon."]]))
gn0.tell("Ann lives in Lyon.")
gn0.tell("Actually, Ann never lived in Lyon.")
check("correction is opt-in: off by default (the measured benches are unchanged)",
      gn0.core_modules["living_memory"].retracted() == {})

print("FAIL: " + ", ".join(FAIL) if FAIL else "ALL OK")
sys.exit(1 if FAIL else 0)

"""Offline checks of logbook 176 (reader repair sandbox): told former residences and person names across variants
(Memory former / names, LivingMemory repair 2, ontology 4). 0 API call: hand-written readings and n°175's archived
readings. Run: python -W ignore tests_lab/test_reader_repair.py"""
import json
import logging
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
logging.disable(logging.CRITICAL)

import reader_repair as RR  # noqa: E402

fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


def story(sid, tellings, units):
    return {"id": sid, "tellings": [{"session": s, "text": t} for s, t in tellings],
            "units": [{"id": chr(97 + k), "family": "t", "question": q, "expected": e} for k, (q, e) in enumerate(units)]}


# 1. the hand-written development readings: every unit right after, nothing lost
canned = json.loads((ROOT / "docs/sandbox/reader_repair_dev_canned.json").read_text(encoding="utf-8"))
stories = json.loads(RR.STORIES.read_text(encoding="utf-8"))["stories"]
res = {s: [RR.run_story(x, s, programs=canned[x["id"]][s]) for x in stories] for s in RR.SYSTEMS}
cmp = RR.compare(res)
check("canned: after 46/46, 0 asserted", cmp["total"]["right_after"] == 46 and cmp["total"]["asserted_after"] == 0)
check("canned: 0 regression", cmp["regressions"] == [])
check("canned: distinct family 11/11 after", cmp["families"]["distinct"]["right_after"] == 11)

# 2. n°175's archived readings: the memory side alone fixes Tariq (S05a-c), nothing else moves
progs, st = RR.n175_programs(), RR.n175_stories()
r175 = {s: [RR.run_story(x, s, programs=[progs[x["id"]]]) for x in st] for s in RR.SYSTEMS}
c175 = RR.compare(r175)
check("n175 replay: fixed S05a S05b S05c", c175["fixed"] == ["S05a", "S05b", "S05c"])
check("n175 replay: 0 regression, 0 asserted", c175["regressions"] == [] and c175["total"]["asserted_after"] == 0)

# 3. a bare name shared by two stored persons is not merged when stored, and a question about it is not decided
s = story("T1", [(0, "Anna Berg is a nurse. Anna Lund is a lawyer."), (1, "Anna is a singer.")],
          [("Is Anna a singer?", "unknown"), ("Where does Anna live?", [])])
r = RR.run_story(s, "after", programs=['nurse(anna_berg). @ "Anna Berg is a nurse"\nlives_in(anna_berg, oslo). @ "Anna Berg is a nurse"\n'
                                       'lawyer(anna_lund). @ "Anna Lund is a lawyer"\nlives_in(anna_lund, bergen). @ "Anna Lund is a lawyer"\n',
                                       'singer(anna). @ "Anna is a singer"\n'])
check("ambiguous bare name stays apart and is not decided", [x["verdict"] for x in r["rows"]] == ["right", "right"]
      and "anna" in r["persons"])

# 4. moved back to a former residence: the told former negation is closed by the later residence
s = story("T2", [(0, "Eva used to live in Lyon. Eva lives in Nice."), (1, "Eva moved back to Lyon.")],
          [("Where does Eva live?", ["lyon"]), ("Where did Eva live before?", ["nice"]), ("Does Eva live in Lyon?", "yes")])
r = RR.run_story(s, "after", programs=['lived_in(eva, lyon). @ "Eva used to live in Lyon"\nlives_in(eva, nice). @ "Eva lives in Nice"\n',
                                       'lives_in(eva, lyon). @ "Eva moved back to Lyon"\n'])
check("moved back: now lyon, before nice, yes", [x["verdict"] for x in r["rows"]] == ["right"] * 3)

# 5. citations and persistence: the former residence cites its own sentence, also after save/load
from grandnexus.llm_interface.translator_v5 import FakeClient  # noqa: E402
gn, _tr = RR.boot_system("after", FakeClient(['lived_in(omar, tunis). @ "Omar grew up in Tunis"\nlives_in(omar, sfax). @ "now lives in Sfax"\n']))
gn.tell("Omar grew up in Tunis and now lives in Sfax.")
d = gn.ask("Where did Omar live before?", detail=True)
cites = [u["sentence"] for e in d["answers"] for u in e["support"]]
check("former residence cites its sentence", d["answer"] == ["tunis"] and cites == ["Omar grew up in Tunis"])
lm = gn.core_modules["living_memory"]
with tempfile.TemporaryDirectory() as tmp:
    gn.save(pathlib.Path(tmp) / "m.json")
    gn2, _ = RR.boot_system("after", FakeClient([]))
    gn2.load(pathlib.Path(tmp) / "m.json")
    d2 = gn2.ask("Where did Omar live before?", detail=True)
    check("after reload: same answer and citation", d2["answer"] == ["tunis"]
          and [u["sentence"] for e in d2["answers"] for u in e["support"]] == cites)
    gn2.shutdown()
gn.shutdown()

# 6. the default system is unchanged: lived_in is a plain link, a full name is not resolved
r = RR.run_story(story("T3", [(0, "x")], [("Where did Omar live before?", []), ("Is Omar a pilot?", "unknown")]), "before",
                 programs=['lived_in(omar, tunis). @ "x"\npilot(omar_aziz). @ "x"\n'])
check("before (repair 1): unchanged", [x["answer"] for x in r["rows"]] == [[], "unknown"])

# 7. logbook 177: the API path end to end with a fake client (the n°176 run crashed summing cost dicts after the
#    development stories); --rerun175-only reads the 10 n°175 stories again and writes its JSON
import grandnexus.llm_interface.translator_v5 as T  # noqa: E402
from grandnexus.llm_interface.translator_v5 import FakeClient as _FC  # noqa: E402
_orig = T._default_client
T._default_client = lambda: _FC(['lives_in(ann, lyon). @ "Ann lives in Lyon"\n'] + [progs[x["id"]] for x in st])
try:
    with tempfile.TemporaryDirectory() as tmp:
        rec = RR.main(["--rerun175-only", "--expect-sha", RR.sha_of(stories), "--out", tmp])
        files = list(pathlib.Path(tmp).glob("reader_repair_rerun175_*.json"))
        check("rerun175-only: JSON written, 11 calls, same answers as the archive",
              len(files) == 1 and rec["calls"] == 11 and rec["rerun175_compare"]["fixed"] == ["S05a", "S05b", "S05c"]
              and isinstance(rec["cost_usd"], float))
finally:
    T._default_client = _orig
check("usd() reads a cost dict", RR.usd({"cost": {"usd": 0.5}}) == 0.5 and RR.usd({}) == 0.0)

# 8. logbook 178: a thing named after a person (no residence) is not a second person (n°178 S03: priya_agency)
s = story("T4", [(0, "Priya Nair lives in Leeds. The design agency she founded is registered in London. Priya is a typographer.")],
          [("Where does Priya live?", ["leeds"]), ("Is Priya a typographer?", "yes")])
r = RR.run_story(s, "after", programs=['lives_in(priya_nair, leeds). @ "Priya Nair lives in Leeds"\n'
                                       'design_agency(priya_agency). @ "The design agency she founded"\n'
                                       'typographer(priya_nair). @ "Priya is a typographer"\n'])
check("a thing named after a person does not make the name ambiguous", [x["verdict"] for x in r["rows"]] == ["right", "right"])

# 8b. logbook 180: two people share a first name and only one has a told residence: the name stays ambiguous
s = story("T5", [(0, "Anna Berg is a nurse and lives in Oslo. Anna Lund is a lawyer.")],
          [("Where does Anna live?", []), ("Is Anna a lawyer?", "unknown"), ("Is Anna a nurse?", "unknown")])
r = RR.run_story(s, "after5", programs=['nurse(anna_berg). @ "Anna Berg is a nurse"\nlives_in(anna_berg, oslo). @ "lives in Oslo"\n'
                                        'lawyer(anna_lund). @ "Anna Lund is a lawyer"\n'])
check("shared first name, one residence only: not merged", [x["verdict"] for x in r["rows"]] == ["right"] * 3)

# 9. logbook 178: ontology 5, the generator's own readings are all right on the repaired memory (dev seed 5)
import reader_holdout as RH  # noqa: E402
hs = RH.generate(5, 12)
bad = [f"{x['id']}{r['id']}" for x in [RR.run_story(h, "after5", programs=h["ideal"]) for h in hs] for r in x["rows"]
       if r["verdict"] != "right"]
check("held-out generator, ideal readings all right (seed 5)", not bad)
check("ontology 5 says childhood is not a residence", "grew_up_in(person, city)" in __import__(
    "grandnexus.memory.living", fromlist=["ONTOLOGIES"]).ONTOLOGIES[5])

# 10. logbook 183: later tellings name their person (n°182 H22); the n°179 generator stays reproducible
import re  # noqa: E402
check("n°179 generator reproduces the measured sha", RH.sha_of(RH.generate(61, 36, named=False)) == "e4333977c8bfbd91")
check("no pronoun-only later telling (seeds 5, 11, 67)", not [s_["id"] for sd, n in ((5, 12), (11, 36), (67, 36))
      for s_ in RH.generate(sd, n) for t in s_["tellings"][1:] if re.search(r"\b(she|he|She|He)\b", t["text"])])
# the n°182 H22 consequence, on a new development example: a later 'she' read as the other woman moves her residence
s = story("T6", [(0, "Rosa Lind grew up in Kiel. Rosa is a cook. Ida lives in Bonn and is a nurse."), (1, "Later she settled in Jena."),
                 (2, "Rosa moved back to Kiel.")], [("Where does Ida live?", ["bonn"])])
t0, t1, t2 = (x["text"] for x in s["tellings"])
r = RR.run_story(s, "after5", programs=[f'grew_up_in(rosa_lind, kiel). @ "{t0}"\ncook(rosa_lind). @ "{t0}"\n'
                                        f'lives_in(ida, bonn). @ "{t0}"\nnurse(ida). @ "{t0}"\n',
                                        f'lives_in(ida, jena). @ "{t1}"\n', f'lives_in(rosa_lind, kiel). @ "{t2}"\n'])
check("a later pronoun read as the other person gives an asserted error (the H22 mechanism)",
      r["rows"][0]["answer"] == ["jena"] and r["rows"][0]["verdict"] == "asserted")

# 11. logbook 184: the pronoun trial's scoring on canned readings (after5 guesses, after6 abstains on two candidates)
import pronoun_trial as PT  # noqa: E402
t = PT.main(["--fake"])["table"]
check("pronoun trial fake: after6 two candidates 3 right, after5 3 asserted",
      t["after6 two"]["right"] == 3 and t["after5 two"]["asserted"] == 3 and t["after6 one"]["right"] == 3)

# 12. logbook 186: boot's living translator reads with ontology 6 / repair 2 by default; legacy and grammar unchanged
from grandnexus.boot import boot as _b  # noqa: E402
from grandnexus.llm_interface.translator_v5 import Translator as _Tr  # noqa: E402
_cfg = {}
for name, kw in (("default", {}), ("legacy", {"living_config": "legacy"})):
    _g = _b(log_level=logging.CRITICAL, llm="off", profile="living", living_reader="translator",
            nx_translator=_Tr(client=_FC([])), **kw)
    _l = _g.core_modules["living_memory"]
    _cfg[name] = (_l.ontology, _l.repair)
_g = _b(log_level=logging.CRITICAL, llm="off", profile="living")
_cfg["grammar"] = (_g.core_modules["living_memory"].ontology, _g.core_modules["living_memory"].repair)
check("boot defaults: translator 6/2, legacy 3/1, grammar 3/1", _cfg == {"default": (6, 2), "legacy": (3, 1), "grammar": (3, 1)})

print("FAIL: " + ", ".join(fails) if fails else "ALL OK")
sys.exit(1 if fails else 0)

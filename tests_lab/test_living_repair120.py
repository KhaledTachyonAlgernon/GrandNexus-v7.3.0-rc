"""Logbook 120 (offline, 0 API call): the repairs drawn from the n°119 diagnosis.
- retrieval by reach: a chain of 4 links and a rule with two conditions now settle "no" (they were unknown);
  reach=False keeps the retrieval of logbook 82-119 (unknown, as traced);
- template_fits: a several-word name the memory cannot know leaves the template (goes to the question line).
The programs are the ones the fact readings wrote in the n°119 trace (debug world, seen)."""
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from grandnexus.nexus_logic import parse                                    # noqa: E402
from grandnexus.memory.living import Memory, template_fits                  # noqa: E402
from grandnexus.cognition.living import LivingMemory                        # noqa: E402

SESSIONS = ["pilot(lucas).\npilot(V) => traveler(V).",
            "traveler(V) => curious(V).\ncurious(V) => not lazy(V).",
            "teacher(emma).\nteacher(V) => patient(V).\nteacher(V) => person(V).\npatient(V) & person(V) => not rude(V)."]
EXPECT = {"Is Lucas a pilot?": "yes", "Is Lucas a traveler?": "yes", "Is Lucas curious?": "yes", "Is Lucas lazy?": "no",
          "Is Emma a teacher?": "yes", "Is Emma patient?": "yes", "Is Emma rude?": "no", "Is Emma curious?": "unknown"}
OLD = dict(EXPECT, **{"Is Lucas lazy?": "unknown", "Is Emma rude?": "unknown"})


def build(reach):
    m = Memory(reach=reach)
    for s in SESSIONS:
        m.new_session()
        m.add_program(parse(s, require_anchor=False))
    return m


bad = []
for reach, want in ((True, EXPECT), (False, OLD)):
    m = build(reach)
    for q, g in want.items():
        got = m.decide(q)[0]
        if got != g:
            bad.append(f"reach={reach} {q} -> {got}, expected {g}")
m = build(True)
for q, fits in (("Is Lucas a pilot?", True), ("Is Lucas a curious person?", False), ("Does Marc live in Lille?", True),
                ("Is Sofia living in Brest?", False), ("Is Nina a resident of Metz?", False)):
    if template_fits(m, q) != fits:
        bad.append(f"template_fits({q}) != {fits}")
lm = LivingMemory()
if (lm.ontology, lm.repair) != (3, 1):
    bad.append(f"LivingMemory defaults {(lm.ontology, lm.repair)} != (3, 1)")
print("\n".join(bad) if bad else "")
print("FAIL" if bad else "ALL OK (logbook 120 repairs: reach, template gate, defaults)")
sys.exit(1 if bad else 0)

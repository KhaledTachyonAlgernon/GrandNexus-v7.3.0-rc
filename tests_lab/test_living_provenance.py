"""Logbook 130 (offline, 0 API call): provenance after reload, on hand-written sentences (no bench item).
- grammar and translator readers: a chain cites the initial fact and the rules with their sessions; a former residence
  cites the old residence and the one that superseded it (not the bare derived negation, logbook 130's probe);
- the support is identical after save/load into a new memory, and the verdicts are unchanged;
- the bench's scorer rejects a support that only "exists": the latest residence alone fails P3 (logbook 130)."""
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tests_lab")]
from grandnexus.cognition.living import LivingMemory                          # noqa: E402
from grandnexus.nexus_logic import parse                                      # noqa: E402

bad = []


def check(name, got, want):
    if got != want:
        bad.append(f"{name}: got {got!r}, want {want!r}")


SENT = [(0, "Bob is a chess player."), (0, "Alice lives in Lyon."), (1, "Every chess player is a thinker."),
        (2, "Every thinker is patient."), (2, "Alice lives in Paris.")]
lm = LivingMemory(reader="grammar")
for s, t in SENT:
    lm.tell(t, session=s)
path = pathlib.Path(tempfile.mkdtemp()) / "m.json"
lm.save(path)
lm2 = LivingMemory(reader="grammar")
lm2.load(path)
for q, ans, cited in [("Is Bob patient?", "yes", [(0, "Bob is a chess player."), (1, "Every chess player is a thinker."),
                                                  (2, "Every thinker is patient.")]),
                      ("Does Alice live in Lyon?", "no", [(0, "Alice lives in Lyon."), (2, "Alice lives in Paris.")]),
                      ("Does Alice live in Paris?", "yes", [(2, "Alice lives in Paris.")]),
                      ("Is Bob brave?", "unknown", [])]:
    d1, d2 = lm.ask(q, detail=True), lm2.ask(q, detail=True)
    check(f"grammar {q} answer", d2["answer"], ans)
    check(f"grammar {q} support", [(u["session"], u["sentence"]) for u in d2["support"]], cited)
    check(f"grammar {q} same after reload", d2["support"], d1["support"])


class _T:
    require_anchor = True


TEXTS = ["Bob plays chess. Alice has her home in Lyon.", "Chess players are thinkers.",
         "Thinkers are patient. Alice moved to Paris."]
PROGS = ['chess_player(bob). @ "Bob plays chess"\nlives_in(alice, lyon). @ "Alice has her home in Lyon"',
         'chess_player(V) => thinker(V). @ "Chess players are thinkers"',
         'thinker(V) => patient(V). @ "Thinkers are patient"\nlives_in(alice, paris). @ "Alice moved to Paris"']
tm = LivingMemory(reader="translator", translator=_T())
for t, p in zip(TEXTS, PROGS):
    tm.new_session()
    tm._store_program(t, p, parse(p, source_text=t, require_anchor=True))
tm.save(path)
tm2 = LivingMemory(reader="translator", translator=_T())
tm2.load(path)
for q, ans, cited in [("Is Bob patient?", "yes", [(0, "Bob plays chess"), (1, "Chess players are thinkers"), (2, "Thinkers are patient")]),
                      ("Does Alice live in Lyon?", "no", [(0, "Alice has her home in Lyon"), (2, "Alice moved to Paris")]),
                      ("Does Alice live in Paris?", "yes", [(2, "Alice moved to Paris")]),
                      ("Does Alice live in Nice?", "no", [(2, "Alice moved to Paris")])]:     # one city at a time (n°123)
    d1, d2 = tm.ask(q, detail=True), tm2.ask(q, detail=True)
    check(f"translator {q} answer", d2["answer"], ans)
    check(f"translator {q} support", [(u["session"], u["sentence"]) for u in d2["support"]], cited)
    check(f"translator {q} same after reload", d2["support"], d1["support"])
    check(f"translator {q} complete", d2["support_complete"], True)

# the scorer: a support that suffices for the verdict but is not a valid path fails P3 (C_latest on a former residence)
import living_provenance as P                                                    # noqa: E402
told, meta = P.Told(), {}
for s, t in SENT:
    told.add(s, t, t)
meta = {"Bob is a chess player.": ("Bob", "instance_of", "chess player", True),
        "Alice lives in Lyon.": ("Alice", "lives in", "Lyon", True),
        "Every chess player is a thinker.": ("chess player", "is_a", "thinker", True),
        "Every thinker is patient.": ("thinker", "has_property", "patient", True),
        "Alice lives in Paris.": ("Alice", "lives in", "Paris", True)}
rows = told.facts_of([{"session": 2, "sentence": "Alice lives in Paris."}])
check("P3 latest alone", P.smallest_valid_path("Does Alice live in Lyon?", rows, told, meta), None)
rows = told.facts_of([{"session": 0, "sentence": "Alice lives in Lyon."}, {"session": 2, "sentence": "Alice lives in Paris."}])
check("P3 old + new", P.smallest_valid_path("Does Alice live in Lyon?", rows, told, meta), 2)
rows = told.facts_of([{"session": 0, "sentence": "Bob is a chess player."}, {"session": 2, "sentence": "Every thinker is patient."}])
check("P3 chain with a missing link", P.smallest_valid_path("Is Bob patient?", rows, told, meta), None)
check("P5 replay both orders", P.p5_check("grammar", "Does Alice live in Lyon?",
                                          told.facts_of([{"session": 0, "sentence": "Alice lives in Lyon."},
                                                         {"session": 2, "sentence": "Alice lives in Paris."}]), told, meta), True)

print("\n".join(bad) if bad else "")
print(f"FAIL {len(bad)}" if bad else "ALL OK (provenance after reload, logbook 130)")
sys.exit(1 if bad else 0)

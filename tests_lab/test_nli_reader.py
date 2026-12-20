"""Logbook 276: decision logic of the NLI readers N and N+ on hand-made score profiles (no model, 0 API call)."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import nli_reader as NR  # noqa: E402

fails = 0


def check(name, ok):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name)


def prof(**e):
    out = {k: {"e": 0.01, "n": 0.98, "c": 0.01} for k in NR.HYP}
    for k, v in e.items():
        if k.startswith("c_"):
            out[k[2:]]["c"] = v
        else:
            out[k]["e"] = v
    return out


P = NR.NPlus(None, hi=0.8, lo=0.3)
check("N+ plain residence -> SET", P.decide(prof(CUR=0.95)) == "SET")
check("N+ move -> MOVE", P.decide(prof(CUR=0.9, MOVE=0.9)) == "MOVE")
check("N+ still -> KEEP", P.decide(prof(CUR=0.9, STILL=0.9)) == "KEEP")
check("N+ correction -> CORRECT", P.decide(prof(CUR=0.9, CORRECT=0.9)) == "CORRECT")
check("N+ move and still both strong -> ABSTAIN", P.decide(prof(CUR=0.9, MOVE=0.9, STILL=0.9)) == "ABSTAIN")
check("N+ unsure move -> ABSTAIN", P.decide(prof(CUR=0.9, MOVE=0.5)) == "ABSTAIN")
check("N+ current and past -> ABSTAIN", P.decide(prof(CUR=0.9, FORMER=0.5)) == "ABSTAIN")
check("N+ past only -> FORMER", P.decide(prof(FORMER=0.9)) == "FORMER")
check("N+ work -> NONE", P.decide(prof(WORK=0.9)) == "NONE")
check("N+ residence contradicted -> NONE", P.decide(prof(c_CUR=0.9)) == "NONE")
check("N+ nothing entailed -> ABSTAIN", P.decide(prof()) == "ABSTAIN")
check("N+ uncertain current -> ABSTAIN", P.decide(prof(CUR=0.5, WORK=0.9)) == "ABSTAIN")
W = NR.N(None, t=0.5)
check("N argmax work -> NONE", W.decide(prof(WORK=0.9, CUR=0.6)) == "NONE")
check("N below threshold -> ABSTAIN", W.decide(prof(CUR=0.4)) == "ABSTAIN")
check("N notnow -> FORMER", W.decide(prof(NOTNOW=0.7)) == "FORMER")
check("dev free set: 72 lines, every op", len(NR.dev_free()) == 72 and {r["op"] for r in NR.dev_free()} == set(NR.CL.OPS))
H = NR.NHybrid(None, hi=0.8, lo=0.3)
check("NH current + no marker -> SET", H.decide(prof(CUR=0.9), "Ann lives in Lyon.") == "SET")
check("NH current + 'still' -> KEEP", H.decide(prof(CUR=0.9), "Ann still lives in Lyon.") == "KEEP")
check("NH current + 'Actually' -> CORRECT", H.decide(prof(CUR=0.9), "Actually, Ann lives in Lyon.") == "CORRECT")
check("NH current + two marker kinds -> ABSTAIN", H.decide(prof(CUR=0.9), "Actually, Ann still lives in Lyon.") == "ABSTAIN")
check("NH past -> FORMER", H.decide(prof(FORMER=0.9), "Ann used to live in Lyon.") == "FORMER")
check("NH rival -> NONE whatever the markers", H.decide(prof(WORK=0.9), "Ann now works in Lyon.") == "NONE")
check("NH frozen params sha matches", NR.params_sha(NR.load_params()) == NR.load_params()["sha"] == "29efa4e204220409")
print("FAIL" if fails else "PASS: all NLI reader logic checks")
sys.exit(1 if fails else 0)

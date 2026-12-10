"""Logbook 156 (track RL): the residence bench on the LLM reader, offline (canonical scripted reader, 0 API call)."""
import contextlib
import io
import logging
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
logging.disable(logging.INFO)

import living_residence_llm as R                                   # noqa: E402

FAIL = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAIL.append(name)


def quiet(argv):
    with contextlib.redirect_stdout(io.StringIO()):
        return R.main(argv)


d = quiet(["--seed", "5", "--worlds", "2", "--dry-run"])
check("dry run: sha, counts, budget, former-residence questions with a city",
      len(d["sha"]) == 16 and d["readings"] == 24 and d["calls_max"] == 24 and d["questions"] > 0
      and 0 <= d["where_before_with_a_city"] <= d["kinds"].get("where_before", 0))
check("same sha twice", quiet(["--seed", "5", "--worlds", "2", "--dry-run"])["sha"] == d["sha"])
out = quiet(["--seed", "5", "--worlds", "2", "--scripted"])["result"]
check("scripted run on a debug seed: R1-R4 pass, every element rebuilt, every counter-proof holds",
      all(out["pass"].values()) and out["R3_elements"][0] == out["R3_elements"][1] > 0
      and out["counter_proof_elements"][0] == out["counter_proof_elements"][1])
# the counter-proof catches a replay that takes the whole session reading instead of the cited sentences
orig = R._lines_for
R._lines_for = lambda lm, u, drop: [l for l in lm.journal[u["journal"]][2].splitlines() if l.strip()] \
    if lm.journal[u["journal"]][0] == "program" else []
naive = quiet(["--seed", "5", "--worlds", "2", "--scripted"])["result"]
R._lines_for = orig
check("a whole-session replay still passes R3 but fails the counter-proof (amendment b has teeth)",
      naive["R3_elements"][0] == naive["R3_elements"][1] and naive["counter_proof_elements"][0] < naive["counter_proof_elements"][1])
for argv, why in ((["--seed", "53", "--worlds", "1", "--scripted"], "scripted on the measurement seed"),
                  (["--seed", "43", "--worlds", "1", "--expect-sha", "x"], "a used seed"),
                  (["--seed", "1009", "--worlds", "1"], "a real run without --expect-sha")):
    try:
        quiet(argv)
        check(f"refused: {why}", False)
    except SystemExit as e:
        check(f"refused: {why}", str(e).startswith("STOP"))

print("FAIL: " + ", ".join(FAIL) if FAIL else "ALL OK")
sys.exit(1 if FAIL else 0)

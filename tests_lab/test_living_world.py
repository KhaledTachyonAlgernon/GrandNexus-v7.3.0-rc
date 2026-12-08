"""Offline test (no API) of track F (logbook 114), tools/living_world.py, on worlds Claude writes itself from the debug
seed 5 (never Khaled's): the file format and its errors; counts, shares and sha; the minima of a measurement file; the
sha guard and "measured once"; the four pipelines with the scripted translator (living agrees with the bench's
reference); a failed question reading counts as incorrect even when the expected answer is unknown; F1 and F2
concluded separately; nothing of a measurement file is printed."""
import contextlib, io, json, pathlib, sys, tempfile, logging
logging.disable(logging.CRITICAL)
sys.path.insert(0, "."); sys.path.insert(0, "tools"); sys.path.insert(0, "tests_lab")
import grandnexus.llm_interface.translator_v5 as T
import living_world as W
from living_bench import WorldV2
from living_lab_language import surfaces
from scripted_translator import Scripted
T.SLEEP = lambda s: None


def quiet(argv, client=None):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        out = W.main(argv, client=client)
    return out, buf.getvalue()


def world_text(seeds_worlds, sessions=12, former_kind="update_old"):
    lines = ["# written by Claude from debug seed 5 (offline test)"]
    for seed, w in seeds_worlds:
        world = WorldV2(seed * 1000 + w, sessions, 5, 3)
        lines.append(f"world {seed}-{w}")
        for facts, qs in surfaces(world, 2, seed * 1000 + w, 2):          # the level-2 wordings the scripted reader knows
            lines.append("session")
            lines += [f"fact: {f}" for f in facts]
            lines += [f"ask{'[former]' if k == former_kind else ''}: {q} -> {g}" for k, q, g in qs]
    return "\n".join(lines) + "\n"


tmp = pathlib.Path(tempfile.mkdtemp())
res = tmp / "res"

# ---- 1. format
ok = W.parse_world_file("world a\nsession\nfact: Bob is a baker.\nask: Is Bob a baker? -> yes\nask[former]: Does Bob live in Oslo? -> unknown\n")
assert ok[0]["sessions"][0]["asks"][1] == {"text": "Does Bob live in Oslo?", "gold": "unknown", "former": True}
for bad, why in (("session\n", "before any 'world'"), ("world a\nfact: x.\n", "before any 'session'"),
                 ("world a\nsession\nask: Is Bob a baker? -> maybe\n", "yes, no or unknown"),
                 ("world a\nsession\nask: Is Bob a baker?\n", "question line"),
                 ("world a\nsession\nask: Is Bob a baker? -> yes\nfact: Bob is a baker.\n", "facts first"),
                 ("world a\nsession\nhello\n", "unknown line"), ("# nothing\n", "no 'world'")):
    try:
        W.parse_world_file(bad)
        raise AssertionError(bad)
    except W.FormatError as e:
        assert why in str(e), (why, str(e))

# ---- 2. a measurement file built from debug seed 5: counts, minima, sha guard, dry run
meas = tmp / "world.txt"
meas.write_text(world_text([(5, 0), (5, 1), (5, 5), (5, 6), (5, 7)]), encoding="utf-8")
chk, log = quiet(["--file", str(meas), "--check"])
c = chk["counts"]
assert c["questions"] >= 100 and chk["fit"], log
assert c["unknown_share"] >= 0.25 and c["former_share"] >= 0.15, c
assert log.count("\n") == 1 and "?" not in log and "sha " + chk["sha"][:16] in log        # counts only, no item text
small = tmp / "small.txt"
small.write_text(world_text([(5, 0)], sessions=4), encoding="utf-8")
chk2, log2 = quiet(["--file", str(small), "--check"])
assert not chk2["fit"] and "NOT FIT" in log2
for argv, why in ((["--file", str(small), "--expect-sha", chk2["sha"][:16]], "minima"),
                  (["--file", str(meas)], "--expect-sha"),
                  (["--file", str(meas), "--expect-sha", "0" * 16], "is not the expected"),
                  (["--file", str(meas), "--expect-sha", chk["sha"][:8]], "is not the expected"),
                  (["--file", str(small), "--debug", "--expect-sha", chk2["sha"][:16]], "never the measured file")):
    try:
        quiet(argv + ["--results-dir", str(res)], client=Scripted())
        raise AssertionError(argv)
    except SystemExit as e:
        assert why in str(e), (why, str(e))
dr, log = quiet(["--file", str(meas), "--expect-sha", chk["sha"][:16], "--dry-run", "--results-dir", str(res)])
assert dr["calls"] == c["fact_readings"] + 2 * c["questions"] and "?" not in log

# ---- 3. the measurement with the scripted translator: living = the bench's reference, F1, F2, no text in the output
sc = Scripted()
out, log = quiet(["--file", str(meas), "--expect-sha", chk["sha"][:16], "--results-dir", str(res)], client=sc)
P = out["pipelines"]
assert P["living"]["pct"] == 100 and P["living"]["asserted_errors"] == 0, P["living"]
assert P["always_unknown"]["pct"] == round(100 * c["unknown_share"], 2)
assert P["grammar"]["asserted_errors"] == 0
assert out["criteria"]["F1"] is True
assert out["criteria"]["F2_text"] in ("advantage over concat established", "advantage over concat not established")
assert "?" not in log and not any("text" in r for r in out["rows"]), "a measurement printed or stored an item"
saved = next(res.glob("living_world_F_measurement_*.json"))
assert "?" not in saved.read_text()
try:
    quiet(["--file", str(meas), "--expect-sha", chk["sha"][:16], "--results-dir", str(res)], client=Scripted())
    raise AssertionError("measured twice")
except SystemExit as e:
    assert "already measured" in str(e)

# ---- 4. scoring rules: a failed question reading is incorrect even for an expected unknown; F2 only on discordants
row = lambda gold, la, lf, ca: {"gold": gold, "former": False, "answers": {"living": la, "concat": ca, "grammar": "unknown",
                                 "always_unknown": "unknown"}, "failed": {"living": lf, "concat": False, "grammar": False,
                                 "always_unknown": False}}
rows = [row("unknown", "unknown", True, "unknown")] + [row("yes", "yes", False, "yes")] * 99
s = W.score(rows)
assert s["living"]["right"] == 99 and s["living"]["failed_question_readings"] == 1 and s["living"]["asserted_errors"] == 0
cr = W.criteria(rows, s)
assert cr["F1"] and not cr["F2"] and cr["F2_text"] == "advantage over concat not established"     # both 0 asserted
rows2 = [row("unknown", "unknown", False, "yes")] * 6 + [row("yes", "yes", False, "yes")] * 94
cr2 = W.criteria(rows2, W.score(rows2))
assert cr2["F2"] and cr2["F2_discordant"]["only_concat_asserted"] == 6 and cr2["F2_discordant"]["p"] < 0.05
rows3 = [row("unknown", "no", False, "unknown")] + [row("yes", "yes", False, "yes")] * 99
cr3 = W.criteria(rows3, W.score(rows3))
assert not cr3["F1"] and not cr3["F2"]                                                  # one asserted error: F1 fails


# ---- 5. a question reading that fails through the real path counts as incorrect (debug mode prints everything)
class Failing(Scripted):
    def create(self, model, max_tokens, system, messages, **kw):
        if "Zed" in messages[0]["content"]:
            raise RuntimeError("simulated API error")
        return super().create(model=model, max_tokens=max_tokens, system=system, messages=messages, **kw)


dbg = tmp / "debug.txt"
dbg.write_text(world_text([(5, 3)], sessions=3) + "ask: Would you call Zed a pilot? -> unknown\n", encoding="utf-8")
first_q = next(l for l in dbg.read_text().splitlines() if l.startswith("ask")).split(":", 1)[1].split("->")[0].strip()
out5, log5 = quiet(["--file", str(dbg), "--debug", "--results-dir", str(res)], client=Failing())
assert first_q in log5 and "DEBUG WORLD: NOT OK" in log5, log5                          # printed; a failure blocks
zed = out5["rows"][-1]
assert zed["failed"]["living"] and zed["gold"] == "unknown" and not W.right(zed, "living")   # incorrect, not abstention
assert out5["pipelines"]["living"]["failed_question_readings"] == 1 and out5["debug_ok"] is False
out6, log6 = quiet(["--file", str(dbg), "--debug", "--results-dir", str(res)], client=Scripted())
assert out6["debug_ok"] and "DEBUG WORLD: ok" in log6, log6
# ---- 5b. --trace (debug only, logbook 119): fact readings, question line, statements used, stage of the loss
out7, log7 = quiet(["--file", str(dbg), "--debug", "--trace", "--results-dir", str(res)], client=Failing())
assert "fact reading (" in log7 and "statements used:" in log7 and "-> ok" in log7, log7
assert out7["rows"][-1]["trace"]["stage"] == "question reading: the call failed"
assert all("stage" in r["trace"] for r in out7["rows"])
try:
    quiet(["--file", str(meas), "--trace", "--expect-sha", chk["sha"][:16], "--results-dir", str(tmp / "r2")], client=Scripted())
    raise AssertionError("trace on a measurement")
except SystemExit as e:
    assert "debug worlds only" in str(e)
mem = type("M", (), {"preds": {("lives_in", 2)}, "consts": {"ann", "lyon", "oslo"}, "live_log": [("ann", "lyon"), ("ann", "oslo")]})()
assert W.stage(mem, {"answer": "unknown", "facts": 0, "goal": "lives_in(ann, lyon)"}, "no").startswith("memory (update or retrieval)")
assert W.stage(mem, {"answer": "unknown", "facts": 0, "goal": "lived_in(ann, lyon)"}, "no").startswith("naming")
assert W.stage(mem, {"answer": "unknown", "facts": 0, "goal": None}, "no") == "question reading: no question line"
assert W.stage(mem, {"answer": "unknown", "facts": 2, "goal": "lives_in(ann, lyon)"}, "no").startswith("deduction")

# ---- 6. exact thresholds, not rounded shares (review of PR 12)
near = {"questions": 40001, "gold": {"yes": 0, "no": 0, "unknown": 10000}, "former": 6001, "_worlds": []}
assert any("unknown" in x for x in W.minima(near))                    # 24.998% rounds to 25.00% but is below
sc4 = {"living": {"right": 224999, "n": 250000, "pct": 90.0, "asserted_errors": 0}, "concat": {"asserted_errors": 0}}
assert not W.criteria([], sc4)["F1"]                                   # 89.9996% shows as 90.00 but is below 90%
print("ALL OK")

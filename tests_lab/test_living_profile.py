"""Offline test (no API) of track L (logbook 102): boot(profile="living") with gn.tell / gn.ask / gn.save / gn.load, and
its bench tools/living_profile.py on the debug seed 5 only. Checks: tell / ask on a small hand-written story (a move, a
chain, an unknown); the controls; save / load; a profile without the living memory refuses tell; the bench's criteria
L1, L2, L4, L5 on debug worlds; the content sha is stable; a used seed is refused; the dry run of a non-debug seed
prints only counts and the sha."""
import contextlib, io, logging, pathlib, sys, tempfile
logging.disable(logging.CRITICAL)
sys.path.insert(0, "."); sys.path.insert(0, "tools")
from grandnexus.boot import boot
import living_profile as LP

# ---- 1. tell / ask on a synthetic story (not a test item)
gn = boot(profile="living", llm="off", log_level=logging.CRITICAL)
assert gn.profile == "living" and gn.ok()
gn.tell("Rex is a chess player.")
gn.tell("Every chess player is patient.")
gn.tell("Mia lives in Lyon.")
gn.new_session()
gn.tell("Mia lives in Paris.")
Q = {"Is Rex patient?": "yes", "Does Mia live in Lyon?": "no", "Does Mia live in Paris?": "yes", "Is Rex brave?": "unknown"}
for q, gold in Q.items():
    assert gn.ask(q) == gold, (q, gn.ask(q))
assert gn.ask("Does Mia live in Lyon?", pipeline="concat") == "yes"        # concat keeps both residences: the control's flaw
assert gn.ask("Does Mia live in Lyon?", pipeline="latest") == "unknown"     # the trivial rule drops the old one
assert all(gn.ask(q, pipeline="always_unknown") == "unknown" for q in Q)
d = gn.ask("Is Rex patient?", detail=True)
assert d["answer"] == "yes" and d["facts"] >= 2 and d["goal"]
path = pathlib.Path(tempfile.mkdtemp()) / "m.json"
gn.save(path)
gn.shutdown()
gn2 = boot(profile="living", llm="off", log_level=logging.CRITICAL)
gn2.load(path)
assert all(gn2.ask(q) == gold for q, gold in Q.items())
gn2.shutdown()
gm = boot(profile="minimal", llm="off", log_level=logging.CRITICAL)
try:
    gm.tell("Rex is a chess player.")
    raise AssertionError("tell without the living profile")
except RuntimeError:
    pass
gt = boot(profile="living", llm="off", log_level=logging.CRITICAL, living_reader="translator")
assert not gt.ok() and "living_memory" not in gt.core_modules        # the translator reader needs a translator

# ---- 2. the bench on debug worlds
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    out = LP.main(["--seed", "5", "--worlds", "3", "--translator-worlds", "2", "--skip-boot-profiles", "--no-write"])
c = out["criteria"]
assert c["L1"] and c["L2"] and c["L4"] and c["L5"] and c["L3"] is None and not out["claim"], c
assert out["summary"]["concat"]["asserted_errors"] > 0 and out["summary"]["latest"]["asserted_errors"] == 0
assert out["restart"]["n"] > 0 and out["translator"]["n"] > 0
assert LP.content_sha(5, 3, 12) == LP.content_sha(5, 3, 12) and LP.content_sha(5, 3, 12)[0] != LP.content_sha(5, 4, 12)[0]
for seed in (29, 23, 37):
    try:
        LP.main(["--seed", str(seed), "--worlds", "1", "--dry-run"])
        raise AssertionError("a used seed was accepted")
    except SystemExit as e:
        assert "already used" in str(e)
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    d = LP.main(["--seed", "1009", "--worlds", "40", "--sessions", "12", "--dry-run"])
assert set(d) == {"sha", "facts", "questions"} and buf.getvalue().count("\n") == 1 and "?" not in buf.getvalue()
try:
    LP.main(["--seed", "5", "--worlds", "1", "--expect-sha", "0000", "--skip-boot-profiles", "--no-write"])
    raise AssertionError("a wrong sha was accepted")
except SystemExit as e:
    assert "not the expected" in str(e)

# ---- 3. logbook 104: a restart run that loses a question is never paired by position
real = LP.profile_world
def short_restart(world, pipelines=LP.PIPELINES, restart_after=None, boot_kw=None, gn=None):
    out = real(world, pipelines, restart_after, boot_kw, gn)
    return out[:-1] if restart_after is not None else out
LP.profile_world = short_restart
A = LP.check_a(5, 1, 12, log=None)
assert A["restart"]["worlds_not_paired"] == 1 and A["restart"]["same"] == 0 and A["restart"]["n"] > 0
gl = boot(profile="living", llm="off", log_level=logging.CRITICAL)
ci = LP.check_instance(gl, 5, 1, 12, boot_kw={})
assert ci["not_paired"] == 1 and ci["restart_same"] == 0 and ci["agree"] == ci["n"] > 0
LP.profile_world = real
ci = LP.check_instance(gl, 5, 1, 12, boot_kw={})
assert ci["not_paired"] == 0 and ci["agree"] == ci["n"] and ci["restart_same"] == ci["restart_n"] > 0
gl.shutdown()
# the instance asked is the booted one, in live mode too
gv = boot(profile="living", llm="off", log_level=logging.CRITICAL, start_core=True)
seen = []
lm = gv.core_modules["living_memory"]
orig_ask = lm.ask
lm.ask = lambda *a, **k: seen.append(1) or orig_ask(*a, **k)
ci = LP.check_instance(gv, 5, 1, 12, boot_kw={"start_core": True})
assert seen and ci["agree"] == ci["n"] and ci["restart_same"] == ci["restart_n"] and not ci["not_paired"]
gv.shutdown()
print("ALL OK")

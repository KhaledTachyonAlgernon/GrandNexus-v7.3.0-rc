# Colab: reader -> memory -> engine chain vs the direct LLM witness (logbook 289)

Paid API calls, only after Khaled's go on the estimate of n°289. The key comes from a Colab secret (left panel, key
icon, "Notebook access" on) named `GRANDNEXUS_API_KEY` or `ANTHROPIC_API_KEY`; it is passed to the bench process only
and never printed. CPU runtime is enough.

## Cell 0: setup (once per Colab session)

```python
%cd /content
!rm -rf gn
!git clone -q -b claude/project-thread-74jlxl https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc.git gn
%cd gn
!pip -q install anthropic clingo sympy networkx psutil
import os, subprocess
from google.colab import userdata
def _key():
    for name in ("GRANDNEXUS_API_KEY", "ANTHROPIC_API_KEY"):
        try:
            return userdata.get(name)
        except userdata.SecretNotFoundError:
            pass
    raise SystemExit("no Colab secret GRANDNEXUS_API_KEY or ANTHROPIC_API_KEY")
env = dict(os.environ, ANTHROPIC_API_KEY=_key(), PYTHONUTF8="1")
r = subprocess.run(["python", "-W", "ignore", "tests_lab/test_chain_bench.py"], env=env, capture_output=True, text=True)
print("key found (not shown); offline checks:", r.stdout.strip().splitlines()[-1])
```

## Cell A: dev check (Khaled; Claude's 3 dev stories, 30 calls, ~$0.04, stop at $0.20)

```python
r = subprocess.run(["python", "-W", "ignore", "tools/chain_bench.py", "--dev", "--run", "--max-usd", "0.20"],
                   env=env, capture_output=True, text=True)
print(r.stdout[-3000:], r.stderr[-1500:])
```

Send the printed output (dev stories only, they are Claude's). Claude checks the plumbing before cell B.

## Cell B: the frozen set (after the sha is in the logbook and Claude's go on cell A)

Upload Dot's file to `/content/chain_v1.json` (outside the repository), then, with the sha of n°291 (do not run this cell before Dot's file is uploaded and its sha is in the logbook):

```python
SHA = "<sha from the logbook>"
r = subprocess.run(["python", "-W", "ignore", "tools/chain_bench.py", "--set", "/content/chain_v1.json", "--run",
                    "--expect-sha", SHA, "--max-usd", "0.60"], env=env, capture_output=True, text=True)
print(r.stdout[-4000:], r.stderr[-1500:])
from google.colab import files
files.download(f"tests_lab/resultats/chain/chain_{SHA}.json")
```

Only the aggregates file comes back (no sentence, no city, no per-item row).

## Cell C: witness W' with the set's conventions (logbook 293; Khaled's go 21:15 UTC; 12 + 40 calls, ~$0.11)

Run cell 0 again (it fetches the branch head), keep `/content/chain_v1.json`, then:

```python
for args in (["--dev", "--run", "--max-usd", "0.10"],
             ["--set", "/content/chain_v1.json", "--run", "--expect-sha", "8793321152ccddcf", "--max-usd", "0.30"]):
    r = subprocess.run(["python", "-W", "ignore", "tools/chain_w2.py", *args], env=env, capture_output=True, text=True)
    print(r.stdout[-4000:], r.stderr[-1500:])
from google.colab import files
files.download("tests_lab/resultats/chain/chain_w2_8793321152ccddcf.json")
```

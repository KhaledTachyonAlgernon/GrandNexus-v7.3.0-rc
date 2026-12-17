# Colab: the anchored LLM reader as a reference on H4 (logbook 281)

Paid API calls (Khaled's OK 2026-12-17 14:46 UTC: ~$0.70, cap $1.50). The key comes from the Colab secret
`GRANDNEXUS_API_KEY` (left panel, key icon, "Notebook access" on) and is passed to the bench process only; never printed.
GPU runtime (the paired comparison with the NLI readers runs the local model).

## Cell A: dev check (Khaled or Dot; 24 of Claude's dev sentences, 48 calls, ~$0.15, stop at $0.40)

```python
%cd /content
!rm -rf gn
!git clone -q -b claude/project-thread-2ayuv9 https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc.git gn
%cd gn
!pip -q install anthropic clingo sympy networkx psutil transformers sentencepiece protobuf spacy==3.8.21
!python -m spacy download en_core_web_sm-3.8.0 --direct
import os, subprocess
from google.colab import userdata
env = dict(os.environ, ANTHROPIC_API_KEY=userdata.get("GRANDNEXUS_API_KEY"), PYTHONUTF8="1")
r = subprocess.run(["python", "-W", "ignore", "tools/llm_h4_eval.py", "--dev", "--max-usd", "0.40"],
                   env=env, capture_output=True, text=True)
print(r.stdout[-3000:], r.stderr[-1500:])
```

Send the printed output (no H4 in it). Claude checks the adapter before cell B.

## Cell B: H4 (Dot only, after Claude's go on cell A; 64 sentences, 128 calls, ~$0.45, stop at $1.10)

Upload `h4.jsonl` to `/content/h4.jsonl` (outside the repository), then:

```python
r = subprocess.run(["python", "-W", "ignore", "tools/llm_h4_eval.py", "--file", "/content/h4.jsonl", "--run",
                    "--expect-sha", "e47f3ba05109f649", "--max-usd", "1.10"], env=env, capture_output=True, text=True)
print(r.stdout[-4000:], r.stderr[-1500:])
from google.colab import files
files.download("tests_lab/resultats/living/llm_h4_e47f3ba05109f649.json")
```

Only the aggregates file comes back (no sentence).

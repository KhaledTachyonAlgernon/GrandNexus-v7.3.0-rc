# Colab: NLI scores for the residence reader (logbook 276)

0 paid API call: a local NLI model scores the development sentences only (no H3, no F / F'). One cell, CPU is enough
(a GPU runtime is faster, about 2-5 min).

```python
!git clone -q -b claude/project-thread-2ayuv9 https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc.git gn
%cd gn
!pip -q install transformers sentencepiece protobuf
!python -W ignore tools/nli_reader.py --score
from google.colab import files
import glob
files.download(glob.glob("tests_lab/resultats/living/nli_cache_*.json")[0])
```

Expected last line before the download: `1144 dev sentences x 10 hypotheses; computed now 11440; cache ... (11440 pairs, sha ...)`.
Send the downloaded `nli_cache_MoritzLaurer__DeBERTa-v3-base-mnli-fever-anli.json` back in the thread; calibration
and the dev report then run offline from the cache.

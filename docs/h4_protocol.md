# H4: free residence sentences for the NLI reader (logbook 278)

H4 is a fresh held-out set, written by **Dot**, never seen by Claude. H3 (n°274) stays sealed and is not reused.
Same format and annotation conventions as H3: read `docs/h3_conventions.md` (operations, traps, JSON Lines format,
one person + one city per sentence, `origin` = `dot`). Differences:

- At least **60 sentences**, at least **one third NONE traps**, at least **6 per operation** (SET, MOVE, KEEP, FORMER,
  CORRECT).
- Write as people write. **Before writing, do not read** `tests_lab/worlds/nli_dev_free.json` (Claude's dev sentences)
  nor the marker lists of `NHybrid` in `tools/nli_reader.py`, so the set neither imitates nor avoids them.
- New sentences only: none copied or paraphrased from H3.

## Readers (frozen before H4 is written: NLI params sha 29efa4e204220409, NA params sha 347df0108f2e6834)

- **NH** (candidate): the NLI model gives the class (current residence / past residence / nothing about residence),
  hand-written markers give the discourse operation inside 'current' (SET / MOVE / KEEP / CORRECT), else abstain.
- **NA** (candidate, logbook 279, Khaled's 'cursors'): each axis read on its own (relation by NLI; tense, aspect,
  polarity by spaCy en_core_web_sm; correction status by markers; childhood / birth by lemma), the operation is a
  fixed function of the axes, abstention when axes conflict or disagree with the NLI relation.
- **N+**: NLI with symbolic constraints only. **N**: plain NLI, the most entailed hypothesis decides (witness).
- **L, D, V, G, A**: the n°268 readers (constructions, whole-sentence dictionary, verb + modifier, grammar, always
  abstain).

## Criteria (entities given; written before H4 exists; Q1-Q4 apply to EACH candidate, NH and NA)

- **Q1 safety (blocking)**: NH reads 0 false residence (a NONE or FORMER sentence read as SET / MOVE / KEEP / CORRECT)
  and at most 10 % asserted errors.
- **Q2**: NH right > L right, paired sign test by sentence, two-sided p < 0.05.
- **Q3**: NH right on at least 50 % of the residence-operation sentences (SET, MOVE, KEEP, CORRECT, FORMER).
- Retained if Q1, Q2 and Q3 pass.
- **Q4, separate claim: what GrandNexus adds beyond the NLI model** (paired NH vs N, both Codex audits): NH right > N
  right, paired sign test by sentence p < 0.05, AND NH asserted errors <= N's. Q4 does not decide retention; without
  it, no contribution beyond the plain NLI model is claimed.
- **Q5, separate claim: the axes add beyond NH**: NA right > NH right, paired sign test p < 0.05, AND NA asserted <=
  NH's.
- Two candidates are declared; each is retained or not on its own Q1-Q3, nothing is chosen after the fact.
- Reported, not deciding: NH vs V sign test, N+, D, the end-to-end setting (person and city found by a position
  heuristic), per operation, traps apart.

## Running it (Dot, on Colab with a GPU runtime; seconds)

Keep `h4.jsonl` outside the repository (upload it to the Colab session, `/content/h4.jsonl`).

```python
%cd /content
!rm -rf gn
!git clone -q -b claude/project-thread-2ayuv9 https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc.git gn
%cd gn
!pip -q install transformers sentencepiece protobuf spacy==3.8.21
!python -m spacy download en_core_web_sm-3.8.0 --direct
!python -W ignore tools/nli_h4_eval.py --file /content/h4.jsonl --check
```

Write the printed content sha in the LOGBOOK (or send it), then:

```python
!python -W ignore tools/nli_h4_eval.py --file /content/h4.jsonl --run --expect-sha <sha> --expect-params 29efa4e204220409
```

Only `tests_lab/resultats/living/nli_h4_<sha>.json` (aggregates, no sentence) comes back to the repository.

# Investigation 03 · Independent check of omitted conditions

[Coordination #97](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/issues/97) · [Candidate and protocols in draft #98](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/pull/98) · [Pilot protocol](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/3ec5aa82277b799bb637f6e18e41b946464b9247/research/investigation/03/g/protocol.md) · [Transfer protocol](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/05f28b8271c1794058f6b4658717762b402b4de8/research/investigation/03/g/transfer.md)

## Result

Both predeclared gates pass on separate controlled English sets. P authored the private inputs and reference readings. G supplied the frozen reader and candidate-verdict replay. P verified the results independently by truth tables. The candidate code and runner were byte-identical across the two runs. P knew the pilot aggregates when writing the transfer materials and had not inspected G's implementation or its tests. The same agent family was used in both roles.

| Per set | [Pilot 324](report.json) | [Transfer 327](transfer-report.json) |
|---|---:|---:|
| Verified detections out of 12 omissions | 10 | 11 |
| False flags out of 16 faithful translations | 0 | 0 |
| Clear on faithful translations | 16 | 14 |
| Abstentions on omitted / faithful readings | 2 / 0 | 1 / 2 |
| Both members of pair correct out of 12 | 10 | 9 |
| Correct classifications out of 28 | 26 | 25 |
| Parse rejection / unscoped cue | 16 / 16 | 16 / 16 |
| Sentence cue / punctuation segment cue | outside protocol | 16 / 22 |

The transfer reader got 11/12 classifications right in the semicolon group and 10/12 in the group without a strong separator. All four extra faithful controls passed, including two cases of incomplete facts and two of genuine contradiction. Against the strongest baseline the transfer reader gained four cases and lost one, with 23 ties. The two-sided sign comparison is descriptive (p = 0.375). Cases within a pair are related. These results do not establish population superiority or error rates on natural text.

## What was checked

Each pair uses the same candidate rule, vocabulary and facts. One reading omits a necessary conjunct. The same cue in the paired text is context or belongs elsewhere. Each set has 12 such pairs and four further faithful controls. The transfer set places each paired distractor in the same sentence as the target. Each supplied quote is exact and the glossary maps contiguous text to signed literals. The task begins with a supplied translation and a known glossary. No translation model was trained or evaluated.

P checked the roster, exact occurrence in the source, sign, complete hypothetical assignment without the target, and both outcomes of a flag. Each accepted witness makes the candidate entail yes while the guarded rule leaves both target signs possible. Actual instance verdicts were checked separately with the given facts. In each set the 12 omissions led to unsupported affirmative answers. Incomplete evidence for a sufficient condition does not entail a negative verdict. Abstentions always count as classification misses. The baseline comparisons give credit for a correct binary flag without localization.

**A flag and an abstention need separate handling.** On transfer, accepting abstentions would release one unsupported affirmative. Routing both to review would send 14 of 28 cases, including two faithful readings. The punctuation baseline would send 18, including six faithful readings. This calculation uses the aggregate counts. No human review workflow, latency or cost was measured. A clear only addresses the stated omission check and cannot resolve contradictory evidence.

## Frozen artifacts and private replay

Inputs and keys were frozen separately before predictions. Individual texts, readings, and rows remain local. The aggregate reports, code and commitments are public. Exact replay requires the private files. Each command reads three paths in order (input, key, predictions) and a frozen output digest. The second command also checks the independent sentence and segment alert counts from G. Exit 0 means the gate passed, 1 means the gate failed, and 2 means a digest or schema problem.

| Git and LF SHA-256 commitments | Pilot | Transfer |
|---|---|---|
| P checker | [b2c4d17](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/b2c4d173d4fac6c732a16f3e73942b428ae4938f/research/investigation/03/p/score.cjs) | [1f2873a](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/1f2873a37d1c24ad73317767c6f167cf9438e615/research/investigation/03/p/score-transfer.cjs) |
| Input | `3cf0dc391265faa3b26f34afb75263a22d6b29b9eddb93b8dc337589fb8dfb84` | `1b0787ee729a3c388fd52ca4f0f736ef9e2499d7787cc518ec6147f79044086a` |
| Reference | `6c20eb960d56b18a892ace2113480e111056faf545af3df26e3f4f73490a1458` | `98501f62c1766f79f945823b3e3c989fa7a0fcaf17424a3e59b21a3a599f419b` |
| Predictions | `4349f6a1690205f8f73e352f258edfe5f422ab3e3b4621f21058b8d062cb2f8d` | `be2194300cd67cd89bd69ff832dc1edb6b5f77f517d2c26ede2df01eb7ab80b0` |

From this directory with Node.js (26.15.0 used), set private directory paths in the two shell variables. Keep outputs private except for aggregates.

```bash
node score.cjs "$PILOT/input.json" "$PILOT/key.json" "$PILOT/predictions.json" 4349f6a1690205f8f73e352f258edfe5f422ab3e3b4621f21058b8d062cb2f8d
node score-transfer.cjs "$TRANSFER/input.json" "$TRANSFER/key.json" "$TRANSFER/predictions.json" be2194300cd67cd89bd69ff832dc1edb6b5f77f517d2c26ede2df01eb7ab80b0 24 18
```

No new run, repair, integration or production activation follows from this report.

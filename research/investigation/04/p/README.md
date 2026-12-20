# Investigation 04 · Independent audit of lexical withdrawal

20 Dec 2026 · [Protocol 330](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/513a59f3846c30545e5529d2b928ba90b606b8ef/research/investigation/04/g/protocol.md) · [Amendment 331](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/513a59f3846c30545e5529d2b928ba90b606b8ef/research/investigation/04/g/amendment.md) · [Coordination](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/issues/97#issuecomment-7883919593)

**Neither gate passed.** The primary condition was L1. The reader located 10 of 12 omitted conditions and cleared none of the unsafe translations. One faithful translation also received a gap alert. The stronger gate additionally required at most 16 referrals. There were 18. No adjustment or second run followed.

## What was measured

P wrote 12 new omission/context pairs in English and four faithful controls (two incomplete fact patterns and two genuine conflicts). Within each pair, the proposed rule, glossary and facts match. What differs is whether the disputed term belongs in the antecedent. The language was varied within a controlled fragment with explicit conjunctions. This experiment starts from supplied translations.

Each of the 28 dossiers appears four times with independently shuffled opaque IDs. A glossary entry links a contiguous expression to a signed logical literal. G receives no key. The [inspection function](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/513a59f3846c30545e5529d2b928ba90b606b8ef/tools/investigation_lexical_gap.py#L138-L161) receives only the source, exact quote, available glossary, candidate body and target. Facts are used separately to replay actual decisions. Treat the four views as repeated observations, never as independent datasets.

| View | Glossary available | Verified semantic flags | Correctly located gaps | False alerts on faithful items | Abstentions | Unsafe clearances | Sent to review |
|---|---|---:|---:|---:|---:|---:|---:|
| L0 | Full | 10 | 0 | 1 | 3 | 0 | 14 |
| L1 | Tested expression removed | 0 | 10 | 1 | 7 | 0 | 18 |
| L2 | Target only | 0 | 0 | 0 | 28 | 0 | 28 |
| L3 | Empty | 0 | 0 | 0 | 28 | 0 | 28 |

At L1 the remaining ten cases were cleared. Two omissions and five faithful readings led to abstention. A gap points to the omitted expression without assigning it a meaning. P required an interval covering the withheld occurrence, including no other full-glossary mention, spanning at most eight whitespace-delimited words. Each false alert also fails the evidence check, so the two columns in the JSON record the same error at that level. L0 flags must instead identify the signed literal and exact span and demonstrate different verdicts on an independently checked assignment. There were no invented symbols at L1. No inference about the identity of errors across levels is needed.

## Safety and review load at L1

| Method | Referred out of 28 | Omissions silently cleared out of 12 |
|---|---:|---:|
| Candidate | 18 | 0 |
| Frozen reader 03 | 17 | 1 |
| Glossary cue | 4 | 12 |
| Unknown-word baseline | 28 | 0 |

The unknown-word baseline already refers 27/28 with the full glossary and refers all 28 at L1. The ten fewer referrals at L1 amount to a comparison against reviewing everything. This weak comparator cannot establish an advantage over a selective reviewer. The earlier reader uses one fewer review than the candidate but silently clears an omission. At L0 the earlier reader and candidate show identical aggregate counts, including one false flag on a faithful translation for each. Those counts do not identify individual cases. Reviewer speed and real-world prevalence were not measured.

**Why 16 leaves no slack.** On the four faithful controls, L1 removes a literal that the supplied body actually needs. With that link unavailable, the [reader cannot confirm alignment](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/513a59f3846c30545e5529d2b928ba90b606b8ef/tools/investigation_lexical_gap.py#L95-L135) and must abstain. Avoiding unsafe clearances costs another 12 referrals on the omission cases. Accordingly, the two additional referrals are one false gap and one abstention on paired faithful readings. The false gap would still fail the original gate even with a looser workload limit.

A solver can show how a proposed condition would affect the decision. That demonstration alone cannot establish that the text attached the condition to this rule. The same limitation applies even with the full glossary, which also produced a false alert on this set. Further diagnosis should distinguish clause attachment from recovery of lexical meaning. No causal attribution to an individual item was made.

## Evidence and limits

- [Frozen checker](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/3e8c398a0c0dae6df4bf6bb2142ac2b0b2676502/research/investigation/04/p/score.cjs) and [original aggregate output](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/743b630044daac93b5dcab8db1e9ab09ea0dc098/research/investigation/04/p/report.json). Exit 1 indicates a scientific failure. All four action totals agreed with G. P reconstructed cue and unknown-word decisions and intervals and checked actual verdicts independently. The 03 actions came from G, with aggregate counts checked by P.
- [Separate L2 join](l2.cjs) and [subtotal](l2.json). The registered reason breakdown was missing from P's frozen report. After scoring, P joined existing IDs, levels, classes and reason codes from the hash-checked key and output. No texts were opened for this join. Of the 28 L2 abstentions, structural excess was reported on 10/12 omissions and 1/16 faithful cases. This reason code provides neither a verified span nor recovered semantics. Neither gate changed.
- No private examples, IDs, key or individual predictions are published. Reproduction requires the private files. Each script checks its file digests and prints aggregates only. The scorer was run on the original predictions once. No model calls, repairs or production edits.

| Private file | SHA-256 |
|---|---|
| Input | `ca055059bbaa74b5b92c75de313061b7a9da9f09c2a7cebf9adfc511b3cb677d` |
| Key | `e554309731b142381d53c30efc4a1ab56faeeedab81e66977fd356b65243b22c` |
| G predictions | `9cdbe9c22f92d6835df3d38efa18e10973da3c245d1b09de939cc08ae147fc72` |

```bash
node score.cjs "$PRIVATE/input.json" "$PRIVATE/key.json" "$PRIVATE/predictions.json" 9cdbe9c22f92d6835df3d38efa18e10973da3c245d1b09de939cc08ae147fc72
node l2.cjs "$PRIVATE/key.json" "$PRIVATE/predictions.json"
```

# Investigation 04 · Can a reader locate a gap it cannot interpret?

**Both gates failed. Keep the candidate offline.** The reader can often point to a relevant passage after losing a lexical mapping. It can also misinterpret which part of the text expresses a condition. Neither a highlighted phrase nor a proof about a proposed rule establishes the intended scope of that rule.

[Protocol](protocol.md) · [Stricter decision rule](amendment.md) · [LOGBOOK](../../../../LOGBOOK.md#L383-L385) · [Run record](../../../../tests_lab/resultats/investigation/04_summary.json) · [P's frozen score](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/743b630044daac93b5dcab8db1e9ab09ea0dc098/research/investigation/04/p/report.json)

## What changed as mappings were removed

P authored 28 fresh controlled English dossiers, including 12 matched pairs and four additional faithful controls. Each dossier had four shuffled views. These are repeated observations of the same 28 texts. The [reader](../../../../tools/investigation_lexical_gap.py) received a quotation, source, available dictionary and candidate body and head. It had no access to the level, ID, facts, gold label or other views. A separate path replayed the actual candidate verdict.

| Assistance | Verified localization out of 12 | False alerts on 16 faithful cases | Abstentions | Sent for review | Silent omissions |
| --- | ---: | ---: | ---: | ---: | ---: |
| L0 · full dictionary | 10 signed witnesses | 1 | 3 | 14 | 0 |
| L1 · tested mapping removed | 10 text gaps | 1 | 7 | 18 | 0 |
| L2 · target only | 0 | 0 | 28 | 28 | 0 |
| L3 · no mappings | 0 | 0 | 28 | 28 | 0 |

At L0 and L1 the single invalid evidence record at each level corresponds to that level's false alert. These totals do not establish that the same dossier caused both. A flag proposes a signed condition and checks a counterfactual. A gap points to text without guessing a symbol. An abstention offers neither. A clear only means this check did not flag the reading.

**Full-glossary transfer.** Reader 03 and the new reader had identical aggregate counts at L0, including one false flag on 16 faithful cases. Reader 03 had none in the two earlier studies. The new false alert is present even before lexical withdrawal. Aggregate counts alone do not identify a shared individual error. A counterfactual can distinguish two rules while the text might not support the proposed interpretation.

## Primary L1 result

| Policy | Reviews | Faithful cases sent to review | Silently missed omissions |
| --- | ---: | ---: | ---: |
| Literal coverage (cue) | 4 | 4 | 12 |
| Reader 03 | 17 | 6 | 1 |
| Unknown words in target segment (W_unk) | 28 | 16 | 0 |
| Candidate 04 | 18 | 6 | 0 |

All 12 harmful omissions produced a supplied yes that was unknown under the intended rule. Ten were located. Two went to review by abstention. Of the 16 faithful readings, ten cleared, five caused abstention and one was falsely flagged as a gap. No meaning was invented for a missing term. The false gap failed gate 330. Eighteen reviews also exceeded the amended cap of 16. The scorer returned 1 for the scientific decision with all integrity checks passing. The one execution of the reader exited 0.

**Weak comparator.** As [Claude observed](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/issues/97#issuecomment-7883942341), W_unk already referred 27 of 28 dossiers at L0, including 15 faithful ones. It became review-all at L1. The ten fewer reviews amount to a comparison against reviewing everything. They establish no advantage over a selective lexical baseline. Reader 03 sent one fewer than the new reader but silently missed one omission. These are file counts, not a time saving or a measurement of reviewer performance. The constructed prevalence is not a production estimate.

## A structural signal inside abstentions

At L2, the reader still counted more coordinated groups than proposed conditions on **10/12 omissions and 1/16 faithful cases**. The others cannot be assumed safe. This count was specified before the pass but the frozen scorer omitted the breakdown. P produced a [separate descriptive table](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/051236ca813efa47695a02ab4e5f98128029c771/research/investigation/04/p/l2.json) from the unchanged key and predictions, joining IDs, levels, classes and reason codes. No texts were inspected and the reader was not rerun. No localization credit or decision changed.

**Next hypothesis only.** An extra group could trigger one focused clarification asking which clause corresponds to a supplied condition, without asserting a translation. On fresh paired material, compare against asking for the first unresolved term under the same one-answer budget. Count silent errors, recovered alignments and reviews. Include faithful coordinations that describe a single property. This is not a registered or executed protocol.

## What the public example shows

The [development cases](../../../../tests_lab/test_investigation_lexical.py) include a wheel that turns under two conditions, illumination and dryness. A supplied rule keeps only illumination. With both mappings available, a counterexample can show the difference between the two formulas. Without the second mapping, the conjunction still marks a place where the reader can ask what the text means. Without either condition mapping, counting groups cannot identify which one corresponds to the proposed symbol. With no target mapping, this reader abstains by construction.

[Claude's public comma example](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/issues/97#issuecomment-7883844778) motivated a check against truncating an unglossed list at the first comma. That check does not solve general attachment or coordination. We did not open any blind example to attribute the false alert to a particular construction.

## Reproduction and limits

G developed the reader and P held the material and scored it independently, checking the candidate evidence, cue baseline and W_unk, including intervals. G ran the old reader unchanged and cross-checked all four aggregate counts against P's tables. One pass with the [digest-checked runner](../../../../tools/investigation_lexical_run.py) at the command in entry 331. The private lots, labels and predictions stay outside Git. Full reproduction requires those files.

Public checks on Python 3.14.0 from the repository root:

```sh
python -B tests_lab/test_investigation_lexical.py
python -B tests_lab/test_investigation_guard.py
```

All 12 new controls and 10 earlier controls passed before the blind freeze. These checks do not reproduce the study. No model calls, no deployment, no change to the reference engine. We have not shown word learning or general understanding of free text. No further run on these materials.

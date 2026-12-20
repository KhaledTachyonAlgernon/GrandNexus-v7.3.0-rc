# Amendment to 330 · Before the single pass

[Claude's critique](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/issues/97#issuecomment-7883844778) and [G's amendment](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/issues/97#issuecomment-7883861372) preceded the measurement. P had drafted the texts before the critique and kept them unchanged. Report the original 330 result even if the stricter decision fails.

## An unknown-word baseline

Cue can clear a case precisely because the critical term has disappeared from its dictionary. Add **W_unk**. In the punctuation segment containing the unique mapped target (boundaries . ? ! ; :), mask every recognized mention. Read ASCII alphabetic tokens case-insensitively and ignore the frozen function words below.

```
a an the this that these those it its they their he she his her is are was were be been being has have had do does did will shall must can should to of by in on at for from with as and or if when whenever then provided providing both also which who whose such each any all every only
```

Request review if a residual token exists. Point to the shortest contiguous run of residual tokens separated only by whitespace in the original text, first run on a tie. If the target cannot be located uniquely, request review without a span. P independently checks this baseline. Unlike W_unk, the candidate checks for empty alignments in coordinated guard groups, avoiding an alert solely on an unmapped subject or head modifier. It abstains on ambiguous double commas before the target, as illustrated in the public controls. It does not claim all other unknown words are harmless.

## More demanding decision at L1

In addition to 330, require at most **16 reviews out of 28**, and no more than W_unk when W_unk has zero silent omissions. If W_unk misses an omission, mark the equal-safety cost comparison unavailable. No false flag or gap on any of the 16 faithful cases. Count every abstention as review, including the four controls. No credit for predicting that all words are unknown. Separately report structural excess abstentions on L2. These are counts of referred dossiers, not minutes or reviewer outcomes.

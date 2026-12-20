# Investigation 04 · Missing lexical knowledge

**Protocol 330 before measurement** · [Discussion](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/issues/97#issuecomment-7883817509) · [Frozen reader 03](https://github.com/KhaledTachyonAlgernon/GrandNexus-v7.3.0-rc/blob/1ebc973f4e4e2ed26c3c068dfc17611340627960/tools/investigation_guard.py).

Can an auditor locate a potentially untranslated condition when its lexical mapping is removed? A review request must be distinguishable from a verified semantic error, a general abstention and an unflagged answer.

## Materials and separation

P prepares 12 new paired English omissions and faithful distractors with the same candidate body, glossary and facts in each pair. A removal of a required conjunct makes a yes unsupported. Four further faithful controls cover two genuine conflicts and two missing-fact cases. P holds the key, level, pairing, missing spans and faithful programs privately and scores independently. G sees no test texts. No prior items, API calls, model changes, seeds, or production writes.

Every source has four views. L0 supplies the full signed glossary. L1 hides the tested expression in both members, and one body condition in the four controls. L2 keeps only the target. L3 supplies no mapping. The quotation, proposed symbolic rule and facts stay fixed. These are repeated views of 28 dossiers, not 112 independent observations. Some views may coincide. No pooled inference. Independent opaque IDs and shuffled order. Stateless reading per view without ID, level, siblings, history or labels. The reader receives only source, quote, lex, body and head. Facts are used separately to replay actual decisions. G never consults the key.

## Comparisons

- **Old** runs the unchanged audit 03 on each available glossary. Missing target leads to abstention. This comparison checks the old reader's ability to alert or abstain, not just syntax.
- **Cue** requests review if any signed head or body literal lacks a mention in the quotation, or a lexical mention is outside the proposed rule. Otherwise it clears. A review-all policy costs 28 dossiers per view.
- **Candidate** checks the target attachment and aligns coordinated condition groups with grounded literals. A known extra guard requires the signed witness and counterfactual of 03. An ungrounded extra group can only request clarification with an interval. Multiple unresolved groups, missing candidate mappings or ambiguous attachment must not grant semantic clearance. A structural excess without alignment can be reported separately as an abstention reason. No inferred meaning, no automatic repair.

## Scores and stopping

For each level report verified flags, localized gaps, false alerts, abstentions, clearances, silently cleared omissions and number sent to review. Every non-clear is reviewed. A gap must cover the gold mention's original half-open Unicode interval, intersect no other full-glossary occurrence, contain at most eight whitespace-delimited words and carry no inferred symbol. A flag requires the actual missing literal, exact span and an independently verified separating assignment. A generic abstention has zero localization credit. Count excess abstentions separately on omissions and faithful cases at L2.

**Primary L1 gate** requires at least 9 of 12 correctly localized gaps, no false flag or gap on 16 faithful cases, no silently cleared omission, fewer than 28 reviews and no invented meaning or invalid witness. Report the two baselines at their observed error levels. A baseline with unsafe clearances does not establish a lower cost at equal coverage. L0, L2, L3 and all role-specific counts are descriptive, not additional chances to pass. No claim about reviewer time, likelihood in unrestricted language or actual accuracy gains. A clear only means no issue detected by this check.

Freeze the exact code, independent checker, private input and key digests and command before a single pass. Stop and record a failed or incomplete result on digest, contract, engine, verification or agreement failure. No retest or tuning. Publish only aggregate results, checksums and public development controls. Preserve branch separation.

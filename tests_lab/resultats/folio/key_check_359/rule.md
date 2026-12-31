# FOLIO: are the errors attributed to Claude alone real errors? Decision rule
Written by Claude Code on 2026-12-31 (Paris) BEFORE the packet was built and before any judge read anything. Not published, not in the LOGBOOK: Khaled decides. No model call.

## Sentences at stake (main@23e1627)
- S1, README.md:10 and STATUS.md:46: FOLIO v2 validation, 203 items: GrandNexus 7 asserted errors per run, Claude alone 22-25.
- S2, README.md:10-11 and STATUS.md:47: 100 train items: 2 asserted errors against 11.
An "asserted error" is an answer yes / no / contradictory that differs from the FOLIO key.

## What is judged
Every item where the archived answers are not all identical, plus every item where all of them assert the same thing against the key: 76 items (56 validation, 20 train), 59 stories.
This includes the items where Claude alone agrees with the key and GrandNexus abstains: a wrong key there would hide errors of Claude alone. Judging only the "errors" could only lower the counts.
On all other items the two arms always give the same answer, so a wrong key moves both counts equally: the DIFFERENCE between the arms is fully covered. Absolute counts are not.
16 controls are added: all archived answers and the key agree, stories not otherwise in the packet, one per story; for each label the hardest ones first (most premises used by the engine's proof; for "unknown", most premises), then random ones. 8 hard, 8 random.

## Judges
Antigravity (Gemini) and Codex P (GPT), fresh conversations, only packet.md. Neither knows the key, the arms, the source, nor which questions are controls.
Four labels, the same as the arms had: yes, no, unknown, contradictory. Standard: only what the text says.

## Corrected label
Both judges agree: their label. They disagree: undecided, kept as two candidate labels; no third model breaks ties.
- UNFAVOURABLE reading: every undecided item takes the candidate label that is worst for GrandNexus relative to Claude alone.
- FAVOURABLE reading: the candidate label that is best for it.

## Decision, in this order, separately for S1 and S2
0. Controls: each judge needs at least 14/16, and at least 6/8 on the hard ones. If a judge fails, no decision is taken from this reading: the sentence stays, marked "key not verified".
1. KEEP the claim: in the UNFAVOURABLE reading, GrandNexus's mean asserted errors per run are at most half of Claude alone's AND the exact two-sided sign test over stories gives p < 0.05 in its favour.
2. WITHDRAW the claim of an advantage: even in the FAVOURABLE reading, that sign test is not significant in GrandNexus's favour AND GrandNexus's mean is more than half of Claude alone's.
3. Otherwise CHANGE THE WORDING: publish both readings' counts, say that they depend on the disputed labels and, where the test is not significant, that the difference is not established.
Unit: the story. A story counts for an arm when that arm's error rate over its runs is lower; ties are dropped.
In all three cases the counts against the published key stay in the LOGBOOK, and the sentence must say that Claude alone answered in ONE WORD, without reasoning (2 runs on validation, 1 on train). Even KEEP does not show an advantage over a Claude that reasons first.

## Known limits
- No human judge; two model families. They may share Claude's reading habits (against GrandNexus), while the strict standard matches GrandNexus's design (for it).
- FOLIO is public: a judge may have memorised labels. The packet does not name the source.
- Controls are supported by the key and all archived answers, not independently proven; even the hard ones are probably easier than the disputes.
- FOLIO's key has no "contradictory" label; if a text contradicts itself, the key is wrong by construction there.
- This rule was written knowing the archived counts, not the judges' answers.

## Amendment, 2026-12-31 00:39 Paris, before any judge read the packet
The first version withdrew a claim as soon as the favourable sign test was not significant. A simulation without judges (score.py --simulate) showed that this punished S2 for its size: with 9 stories, losing 4 of them withdrew the claim even if 5/0 remained. The second condition in point 2 was added. The packet did not change.

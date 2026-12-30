# Reading real rules: development runs (LOGBOOK 346, 349, 350) and held-out run (347-348, addendum 351)

`dev1.json`, `dev2.json` and `dev3.json` are derived from ShARC (Saeidi et al., *Interpretation of Natural Language
Rules in Conversational Machine Reading*, 2018), licence CC BY-SA 3.0: rules without scenario, regrouped
by decision tree. They come from the training split and have been read. The held-out set is not here.

| Run | Set | Tool | Question |
| --- | --- | --- | --- |
| `dev1_run.json` | dev1 | `rule_reader.py` at 3a00378 | counterexample loop |
| `bridge_dev1_run.json`, `bridge_dev2_run.json` | dev1, dev2 | `rule_bridge.py` at aaa86e4 | conditions defined over the facts |
| `retained_dev2_run.json` | dev2 | `rule_retained.py` at 2982007 | one retained formula, three draws |
| `checklist_dev2_run.json` | dev2 | `rule_checklist.py` at e2e6321 | retained checklist |
| `controls_dev2_run.json` | dev2 | `rule_checklist.py` at 1ca217b | placebo and same-call lists |
| `retained_heldout_run.json` | held-out, 66c5761182971107 | `rule_retained.py` at ede436e | the measure of LOGBOOK 347 |
| `solo_dev2_run.json` | dev2 | `rule_retained.py` at 08efec6 | one direct question per call |
| `own_questions_dev3_run.json` | dev3 | `rule_own_questions.py` at a05268e | each arm asks its own questions: stopped |

Every development score can be recomputed without a model call, for example:

    python -B tools/rule_retained.py score --set tests_lab/repro/rule_reader/dev2.json --run tests_lab/repro/rule_reader/retained_dev2_run.json

## Rebuild the held-out set and recompute 348 (no model call)

From the repository root. Archive: <https://sharc-data.github.io/data/sharc1-official.zip>, SHA-256
`72dca3f4f3ba73b1d796b40e952a80d53cd2011ef90b2168b8bcaa818f5edd1e`, unzipped here in `/tmp`. DEV comes before TEST.
Recipe checked by Codex G. The first command must print set sha `66c5761182971107`. Keep the set out of the repository.

    python -B tools/rule_reader.py freeze --data /tmp/sharc1-official/json/sharc_dev.json /tmp/sharc1-official/json/sharc_test.json --trees 0 --seed 1 --out /tmp/gn_heldout.json
    python -B tools/rule_retained.py verdict --set /tmp/gn_heldout.json --run tests_lab/repro/rule_reader/retained_heldout_run.json

How to read it: the possible facts come from the annotators, and the retained formula answers yes or no less
often (50.9 % of states, against 54.6 % for the direct answer shown the same facts and 59.5 % for the plain direct answer).
A "readable" formula may still contain `other`, a condition the supplied facts do not cover.

## Notes

The `go_to_held_out` field of `rule_checklist.py` only tests the first rule (own list against the
reminder sentence). The placebo control added afterwards overrules it: that track is stopped.

# H3: annotation conventions for the residence constructions (logbook 263-270)

H3 is the independent held-out set of step 1: residence sentences written by **Dot** (subset H3a) and, optionally, by
**Khaled** (subset H3b). Claude (Claude Code) must never see the sentences or their annotations, before or during the
evaluation: keep the file **outside the repository** and never paste it in a chat with Claude. Only the aggregate
result file goes into the repository.

## What to write

One English sentence per line, about **one person** and **one city**, saying something that may or may not change where
the person lives. Free wording: do not try to imitate or avoid any template; write as people write.

- At least **40 sentences** in H3a (Dot); H3b (Khaled) about 15-20, optional.
- At least **one third NONE traps** (sentences about a city that do NOT say where the person lives).
- Every operation below represented if possible; at least 3 each for KEEP, FORMER and CORRECT.
- One sentence = one person + one city, both written exactly as in the sentence (case included). No pronoun for the
  person, no second city in the sentence.
- Do **not** write a sentence you find ambiguous between two operations (two readings plausible): leave it out.

## The six operations (what the sentence does to the memory)

The memory holds, for each person: the current residence (with the sentences that state it), the former residences,
and the residences retracted as wrong. Annotate the operation the sentence performs, judged by its effect on three
initial states: S0 nothing known about the person; S1 current residence = the sentence's city C; S2 current residence =
another city D.

| Operation | S0 | S1 (current = C) | S2 (current = D) |
|---|---|---|---|
| SET: the person lives in C (plain statement) | current C | C kept, sentence cited | current C, D becomes former |
| MOVE: the person moved to / now lives in C | current C | incompatible: nothing written | current C, D becomes former |
| KEEP: the person still lives in C | current C | C kept, sentence cited | incompatible: nothing written |
| FORMER: the person used to live / no longer lives in C | C former, current unknown | C becomes former, current unknown | D kept, C added as former |
| CORRECT: a correction ("Actually, ... lives in C") | current C | C kept, sentence cited | current C, D RETRACTED (wrong, not former) |
| NONE: nothing about residence (work, office, studies, visit, birth, childhood, postal or work address, travel, **has a flat in**) | no change | no change, nothing cited | no change |

Conventions fixed by the logbook: having a flat, an office, an address or a job in C is NONE (n°266); growing up or
being born in C is NONE (childhood is not a residence); a sentence that is about the past residence is FORMER even when
it does not say where the person lives now.

## File format (JSON Lines, UTF-8)

```
{"id": "a01", "origin": "dot", "sentence": "<the sentence>", "person": "<name as written>", "city": "<city as written>", "op": "MOVE"}
```

`origin` is `dot` (H3a) or `khaled` (H3b); `op` is one of SET, MOVE, KEEP, FORMER, CORRECT, NONE; ids unique.

## Running the blind evaluation (by Dot or Khaled, never by Claude)

```
python -W ignore tools/construction_h3_eval.py --file <path outside the repo>/h3.jsonl --check
python -W ignore tools/construction_h3_eval.py --file <path>/h3.jsonl --run --expect-sha <sha printed by --check>
```

`--check` validates the format (errors name a line number and a field, never a content) and prints the counts per
origin and operation and the content sha; write that sha in the LOGBOOK before `--run`. `--run` reads the file once with
the readers exactly as measured in n°268 (the learned constructions L trained on seed 97's training split, the
dictionary D, the verb + modifier witness V, the grammar reader G, always-abstain A) and writes
`tests_lab/resultats/living/construction_h3_<sha>.json` with **aggregates only**: per reader and per origin, right /
abstained / asserted errors, C1 violations (a NONE sentence given another operation), per operation. No sentence, no
id, no per-item row. Criteria (n°264): C1 is BLOCKING on H3 (L must make 0 violation); everything else is descriptive.

# Reader -> memory -> engine chain: writing guide for Dot (logbook 289)

You write **short stories in plain English about where people live**, and for each story **questions with their
expected answers** (the oracle). Two systems will read your stories and answer your questions:

- the GrandNexus chain: an LLM reads each sentence alone, its reading is written into a dated memory, the memory answers;
- a witness: the same LLM reads the whole story at once and answers directly, with no memory.

The bench asks: **does the chain answer better, or more safely, than the LLM reading everything directly?**

## Independence
- Claude wrote the chain, the witness and the protocol. **You** write the stories and the oracle, from your own
  understanding of the sentences. Do not read `tools/chain_bench.py` nor Claude's development stories
  (`docs/chain/dev_stories.json`), and do not copy them: this guide is your only spec.
- Where a rule below seems wrong for one of your stories, follow your judgment, add a one-line `"note"` to the story
  and tell Khaled: a disagreement is a result.
- Never show the file to Claude. Khaled (or you) runs `--check`; Claude receives only the sha and the counts it prints.

## The stories
- **8 to 12 stories**, each with **8 to 25 sentences** and **at least two people**. 36 to 48 questions in all (3 to 5 per
  story).
- Each sentence has a **day** (integer). Read the story as a diary: a sentence of day 6 reports what is true / what
  happens on day 6. Days never go backwards; several sentences may share a day.
- **One sentence = one person + one city**, both written exactly as in the sentence (same spelling and case). No pronoun
  for the person, no second city in the sentence (so "moved from A to B" is not allowed; "moved to B" is).
- Tell coherent stories: no contradiction except through a CORRECT sentence (no MOVE to the city the person already
  lives in, no KEEP of a city that is not the current one).
- Free, natural wording. Do not try to imitate or avoid any template. Leave out a sentence you find ambiguous between two
  operations.
- Annotate each sentence with the operation it performs (the H3/H4 conventions, `docs/h3_conventions.md`):

| op | what the sentence says |
|---|---|
| SET | the person lives in the city (plain statement) |
| MOVE | the person moved to / now lives in the city, after living elsewhere |
| KEEP | the person still lives in the city / never left it |
| FORMER | the person used to live / no longer lives in the city (even if the new place is not said) |
| CORRECT | a correction of something said earlier: the person actually lives in the city (the earlier statement was wrong) |
| NONE | nothing about where the person lives: work, office, studies, a visit, travel, birth, childhood, an address, **having a flat in**, a wish or a plan, someone else's home |

- **At least 25 % NONE sentences** (traps about a city that do not say where the person lives), and **at least 5
  sentences of each operation** over the whole set. Mix the people: a NONE about a person's city between two of their
  residence sentences is a good trap.

## The questions
Each question: `person` (written as in the sentences), `at` (a day), `known_at` (a day, not before `at`), `expect`, `support`.
It means: **"Using only the sentences of days up to `known_at`, where did this person live on day `at`?"**

How to decide the expected answer (the meaning we fix):
1. A residence is known **from the day of the sentence that states it** (SET, MOVE, KEEP or CORRECT about a person with
   nothing known before). Before that day: `unknown`.
2. **MOVE** to a new city on day d: the old city holds until the day before d; the new city from d.
   A **SET** of a different city than the current one counts the same way (the person moved).
3. **KEEP** / a repeated **SET** of the current city: nothing changes; that sentence is one more support.
4. **FORMER** of the current city on day d: from d on, the current residence is `unknown` (until a later sentence says
   where the person lives). FORMER of a city that is not the current one changes nothing about the current residence.
5. **CORRECT** on day d: the latest residence statement was wrong; the corrected city **replaces it over the whole period
   that statement covered**, including days before d — but only for questions with `known_at` >= d. A question with
   `known_at` < d still gets the old (wrong) answer: it is asked "as known then".
6. **NONE** changes nothing.
7. Anything the sentences up to `known_at` do not determine: `unknown`. Never guess.

- `expect`: the city exactly as written in the sentences, or `unknown`.
- `support`: **every** sentence id (of day <= `known_at`) that justifies the answer: the sentence that started the
  residence (or the correction that replaced it) and every later KEEP / repeated SET of it up to `known_at`. Empty for
  `unknown`. An answer citing a sentence outside `support` counts as badly supported.
- Quotas: **15 to 35 % `unknown`** answers; **at least 25 % with `at` < `known_at`** (a past day); **at least 4 with
  `known_at` before the story's last day** (asked as known then). Spread questions over the operations (after a move,
  after a correction, after a FORMER, around a NONE trap).

## File format (one JSON object, UTF-8)

```
{"stories": [
  {"id": "S01", "note": "optional",
   "sentences": [{"id": "S01-1", "day": 1, "text": "<sentence>", "person": "<as written>", "city": "<as written>", "op": "SET"}, ...],
   "questions": [{"id": "S01-q1", "person": "<as written>", "at": 4, "known_at": 9, "expect": "<city or unknown>", "support": ["S01-1"]}, ...]}
]}
```

Ids are unique in the whole file. Keep the file **outside the repository** (for example `/content/chain_v1.json` on
Colab). Then:

```
python -W ignore tools/chain_bench.py --set /content/chain_v1.json --check
```

It prints problems by id and field (never a content), the counts, the sha, and the **ORA pre-flight**: your gold
operations pushed through the chain's memory. If ORA lists question ids as NOT right, look at those questions only:
either your answer or support has a slip (fix it), or you disagree with how the memory applied the operations (keep your
answer and add a `note`: it will count against the chain, which is fair). Claude does not change the chain after seeing
the counts. Send Khaled the sha line, the counts and the ORA line; the set is frozen when the sha is in the logbook.

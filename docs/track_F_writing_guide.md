# Track F — writing guide (logbook 114)

You write small worlds in English, in your own words. The system is told the facts session by session and is then
asked your questions. It must answer **yes**, **no** or **unknown** exactly as you expect, and must never assert
something your facts do not support.

## What you can say (in scope)
- **People** by their first name (Anna, Bob). **Cities** by their name (Lyon, Oslo).
- **Roles**: what a person is or does: "Anna is a baker.", "Bob plays chess.", "Carla earns her living as a pilot."
- **General rules about a role or a class**, always about *every* member:
  - class: "Every baker is a worker.", "Pilots all belong among the travellers.";
  - property, positive or negative: "Every baker is careful.", "No pilot is lazy.", "Not a single nurse is impatient."
- **Residences and moves**: "Anna lives in Lyon.", later "Anna has moved to Oslo." A person lives in **one city at a
  time**: a move replaces the former residence. Tell a move in a **later session** than the residence it replaces
  (the facts of one session are read together, as one moment).
- **Chains** are welcome: Anna is a baker, every baker is a worker, every worker is calm -> "Is Anna calm?" (yes).

## What you must not say (out of scope)
- Time, dates, numbers, quantities ("for three years", "twice").
- Soft generalities: most, some, many, usually, often, tend to, may, probably.
- Other relations: friends, family, owning, liking, working *for* someone, being *from* a city, visiting a city.
- Opinions, feelings, hypotheses ("if", "might"), questions inside the facts.
- Pronouns that point to another sentence ("She is a baker."): give the name in each fact line.

## Questions
- Yes/no questions only, about one person: a role ("Is Anna a baker?"), a property ("Would you call Anna calm?"), a
  residence ("Does Anna live in Oslo?"). No "who/where/why", no negated question ("Isn't Anna calm?").
- The expected answer is what the facts **told so far** (this session and the earlier ones) support:
  - **yes** / **no**: the facts entail it (a negative rule gives *no*; after a move, the former city gives *no*);
  - **unknown**: nothing told so far settles it. An *unknown* must be really unsupported: no rule, no chain, no
    residence decides it.
- Tag every question about a **former residence** (a city the person has moved away from) with `ask[former]`.
- In the measurement file: **at least 100 questions** in all, **at least 25% expected unknown**, **at least 15%
  `ask[former]`**. `--check` counts them for you without showing anything.

## File format (plain text, UTF-8)
```
# a line starting with # is a comment
world 1
session
fact: Anna is a baker.
fact: Every baker is careful.
ask: Is Anna careful? -> yes
ask: Does Anna live in Lyon? -> unknown
session
fact: Anna lives in Lyon.
ask: Does Anna live in Lyon? -> yes
session
fact: Anna has moved to Oslo.
ask[former]: Does Anna live in Lyon? -> no
ask: Does Anna live in Oslo? -> yes
world 2
session
...
```
- `world <name>` starts a world (worlds are independent: nothing carries over).
- `session` starts a session; in a session, **the facts first, then the questions**. A session may have only facts or
  only questions.
- One `fact:` line may hold one or several sentences. One `ask:` line holds one question, then `->` and the expected
  answer.
- Only the question's text is given to the systems: the `[former]` tag and the expected answer stay on your side.

## The two files
1. **Debug world** (mandatory, first): about 5 sessions and 15 questions, in a separate file. Claude may read it; it
   checks the format, the session order and the tell/ask path end to end. Its score never counts.
   `python tools/living_world.py --file my_debug_world.txt --debug`
2. **Measurement file**: 3 worlds of about 10 sessions, distinct from the debug world (other names, other facts).
   Claude never reads it. When it is final, freeze it and get its sha (0 call):
   `python tools/living_world.py --file my_world.txt --check`
   The sha goes into the LOGBOOK before the run; after that, the file is not touched. Then the dry run, and the
   measurement after your go:
   `python tools/living_world.py --file my_world.txt --expect-sha <16 hex> --dry-run`
   `python tools/living_world.py --file my_world.txt --expect-sha <16 hex>`

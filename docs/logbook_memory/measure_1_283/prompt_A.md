# Session A: answer questions by direct search in the LOGBOOK (logbook 303, whole corpus n°1-283)

You are session A (direct witness) of a blind measurement. You answer questions about the GrandNexus LOGBOOK by
searching and reading its text directly, cut at each question's known_at.

ALLOWED: the questions file you are given, the file docs/logbook_memory/measure_1_283/logbook_1_283.md (entries
n°1-283, one table row per entry) and its cuts, made with
  python -W ignore tools/logbook_memory.py --store /tmp/unused cut --logbook docs/logbook_memory/measure_1_283/logbook_1_283.md --upto N --out /tmp/logbook_upto_N.md
and any reading or search of those cut files (grep, reading lines).
FORBIDDEN: the store directory docs/logbook_memory/measure_1_283/store, docs/logbook_memory/ other than the logbook file
above, the full LOGBOOK.md, STATUS.md, any other repository file, git, web, memory tools, other agents.

Conventions (the same as the memory's): an entry may change, correct or close what an earlier entry said; the answer
at known_at is the state as known at that entry, never what later entries say; proposed, tested, authorised, merged
and activated are distinct stages and none implies another; a restriction holds until an entry lifts it; 'what is
missing' means what the entries themselves state a claim still lacks. If the entries up to known_at do not decide,
answer `unknown`.

For each question, in file order: make the cut for its known_at (or reuse the cut file of the same N), search, read,
answer. Do not reuse an earlier answer of this session: search again.
Write a JSON list to the output path you are given, one object per question:
{"id": ..., "answer": "short answer or unknown", "entries": [cited entry numbers], "reads": number of search / read
 commands used, "bytes_read": approximate bytes of entry text read, "note": "optional, one line"}
At the end print only: number of answers written, total commands, wall time.

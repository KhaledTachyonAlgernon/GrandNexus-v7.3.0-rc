# Blind check of the FOLIO key (LOGBOOK 359)

- `rule.md`: decision rule, written before the packet; `amendments.md`: second judge changed before any answer.
- `mkfolio.py`: builds the packet from the archived runs and the public FOLIO v2 files. The packet itself is not committed (it holds item texts); its sha256 is in LOGBOOK 359.
- `key.json`: question number -> item id, key, archived answers of both arms (no text). Withheld from the judges until both had answered.
- `answers_*.txt`: verdicts of the two judges. Their reasons quote the texts and are not committed.
- `result.txt`: output of `python -I score.py key.json answers_fresh_codex.txt answers_antigravity.txt` (0 model call).

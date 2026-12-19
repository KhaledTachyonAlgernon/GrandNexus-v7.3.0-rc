"""Independent aggregate-only cue counts for logbook 327. Takes no key."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def local_flag(row, delimiters):
    parts = re.split(delimiters, row["quote"])
    covered = set(row["body"]) | {row["head"]}
    selected = []
    for part in parts:
        occurrences = [value for text, value in row["lex"].items()
                       for _ in re.finditer(r"(?<!\w)" + re.escape(text) + r"(?!\w)",
                                            part, flags=re.IGNORECASE)]
        selected.extend([occurrences] * occurrences.count(row["head"]))
    if len(selected) != 1:
        raise ValueError("target must be unique")
    return bool(set(selected[0]) - covered)


def count(raw, expected):
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("input mismatch")
    lot = json.loads(raw.decode("utf-8-sig"))
    if len(lot) != 28:
        raise ValueError("wrong size")
    return {name: sum(local_flag(row, delim) for row in lot)
            for name, delim in (("sentence", r"[.?!]"), ("segment", r"[.?!;:]"))}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    cli.add_argument("sha256")
    args = cli.parse_args()
    try:
        print(json.dumps(count(args.input.read_bytes(), args.sha256)))
    except Exception as error:
        raise SystemExit("STOP " + type(error).__name__) from None

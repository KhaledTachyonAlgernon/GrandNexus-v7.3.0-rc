"""Run the frozen controlled audit once. No example or row is printed."""
import argparse
import hashlib
import json
from pathlib import Path

from investigation_guard import ENGINE_VERSION, Reading, Stop, evaluate


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique_object(pairs):
    if len(dict(pairs)) != len(pairs):
        raise Stop("duplicate key")
    return dict(pairs)


def predict(data, expected):
    if digest(data) != expected or ENGINE_VERSION != "ref-2.3":
        raise Stop("digest or version mismatch")
    lot = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_object)
    if not isinstance(lot, list) or len(lot) != 28:
        raise Stop("unexpected lot")
    rows, seen = [], set()
    for item in lot:
        if set(item) != {"id", "source", "quote", "lex", "body", "head", "facts"}:
            raise Stop("unexpected fields")
        key = item["id"]
        if not isinstance(key, str) or not key or key in seen:
            raise Stop("invalid opaque ID")
        seen.add(key)
        if not (isinstance(item["body"], list) and isinstance(item["facts"], list)
                and isinstance(item["lex"], dict)):
            raise Stop("unexpected schema")
        reading = Reading(item["source"], item["quote"], item["lex"],
                          tuple(item["body"]), item["head"])
        result = evaluate(reading, item["facts"])
        rows.append(dict(id=key, **result))
    return {"input_sha256": expected, "rows": rows}


def run(src, expected, out):
    if out.exists():
        raise Stop("refuse to overwrite")
    result = predict(src.read_bytes(), expected)
    payload = (json.dumps(result, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":")) + "\n").encode("utf-8")
    with out.open("xb") as file:
        file.write(payload)
    if out.read_bytes() != payload:
        raise Stop("write failed")
    print("COMPLETE rows=28 engine=" + ENGINE_VERSION + " sha256=" + digest(payload))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        run(args.input, args.sha256, args.output)
    except Exception as error:
        # Never put a private input, exception value, or partial row in a log.
        raise SystemExit("STOP " + type(error).__name__) from None

"""One sealed run. No raw cases or individual predictions on stdout."""
import argparse
import json
from collections import Counter
from pathlib import Path

from investigation_guard import ENGINE_VERSION, Stop
from investigation_guard_run import digest, unique_object
from investigation_lexical_gap import evaluate


def run(src, expected, dest):
    if dest.exists():
        raise Stop("existing output")
    raw = src.read_bytes()
    if digest(raw) != expected or ENGINE_VERSION != "ref-2.3":
        raise Stop("digest or engine")
    items = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_object)
    if not isinstance(items, list) or len(items) != 112:
        raise Stop("lot")
    if len({x["id"] for x in items if isinstance(x["id"], str) and x["id"]}) != 112:
        raise Stop("ids")
    rows = [evaluate(item) for item in items]
    data = {"input_sha256": expected, "rows": rows}
    payload = (json.dumps(data, sort_keys=True, ensure_ascii=False,
                          separators=(",", ":")) + "\n").encode()
    with dest.open("xb") as out:
        out.write(payload)
    if dest.read_bytes() != payload:
        raise Stop("write")
    return dict(sha256=digest(payload), n=len(rows),
                totals={key: dict(Counter(x[key] for x in rows))
                        for key in ("old", "cue", "unk", "audit")})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    cli.add_argument("sha256")
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(run(args.input, args.sha256, args.out), sort_keys=True))
    except Exception as error:
        raise SystemExit("STOP " + type(error).__name__) from None

"""Robustness check of LOGBOOK 347-348 on dev2: were the direct arms handicapped by shared calls?

The direct arms answered up to eight questions about eight different rules in one call; the retained
formula read four rules per call. Here D and P are asked again, one question per call.

    python -B tools/rule_solo_check.py --set DEV2 --solo SOLO_RUN --retained RETAINED_RUN
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rule_reader as rr  # noqa: E402
import rule_retained as rt  # noqa: E402


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("--set", "--solo", "--retained"):
        p.add_argument(name, required=True)
    args = p.parse_args()
    items, solo, old = (json.loads(Path(f).read_text(encoding="utf-8")) for f in (args.set, args.solo, args.retained))
    if not rr.digest(items) == solo["set_sha"] == old["set_sha"] or solo.get("size") != 1:
        p.error("runs of the same set are needed, the first with one question per call")
    rows = rt.answers(items, old)
    for row, one in zip(rows, rt.answers(items, solo)):
        row.update({a + "solo": one[a + "1"] for a in "DP"})
    out = dict(arms={}, paired={})
    for a in "DPF":
        for n in ("1", "2", "3", "solo"):
            if a + n in rows[0]:
                out["arms"][a + n] = dict(wrong=sum(rt.is_wrong(r, a + n) for r in rows),
                                          right=sum(r[a + n] == r["gold"] for r in rows))
    for a in "DP":
        # One solo draw against each of three draws: count it three times so totals are comparable.
        out["paired"][f"{a}solo_vs_{a}shared"] = rt.tree_test(rows, [a + "solo"] * 3, [a + n for n in "123"])
        out["paired"][f"F_vs_{a}solo"] = rt.tree_test(rows, ["F1", "F2", "F3"], [a + "solo"] * 3)
    out["tokens_out"] = {a: sum(c["tokens_out"] or 0 for c in solo["calls"] if c["stage"][0] == a.lower()) for a in "DP"}
    print(json.dumps(out))


if __name__ == "__main__":
    main()

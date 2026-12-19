"""Run by Khaled next to the set (logbook 303): writes part1.json / part2.json WITHOUT gold fields (only id, text,
known_at, class, pair, stage), pair members split across the two parts. Prints counts only."""
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
keep = ("id", "text", "known_at", "class", "pair", "stage")
seen, p1, p2 = set(), [], []
for q in d["questions"]:
    s = {k: q.get(k) for k in keep}
    if q.get("pair") and q["pair"] in seen:
        p2.append(s)
    else:
        p1.append(s)
        if q.get("pair"):
            seen.add(q["pair"])
json.dump(p1, open("part1.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(p2, open("part2.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"part1 {len(p1)} questions, part2 {len(p2)} questions (no expect / support / traps / keywords)")

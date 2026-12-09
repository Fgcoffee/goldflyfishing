"""The whole-ability placeholders that still block cards, grouped by their first
three words once numbers, mana and the subject are normalised: the families of
phrases the old parser doesn't read, largest first by cards blocked.

Reads the TSV that ``holes.py`` writes:
    python prototypes/bricks/analysis/holes.py holes.tsv
    python prototypes/bricks/analysis/families.py holes.tsv > reports/families.txt
"""

import re
import sys
from collections import Counter, defaultdict

SUBJECT = re.compile(
    r"^(this|it|target \w+|enchanted \w+|equipped \w+|each \w+|creatures you control|you)\b"
)


def key(text: str) -> str:
    t = text.lower()
    t = re.sub(r"\{[^}]*\}", "{M}", t)
    t = re.sub(r"[+-]?\b(\d+|x)/[+-]?(\d+|x)\b", "N/N", t)
    t = re.sub(r"\b(one|two|three|four|five|six|seven|eight|nine|ten|\d+)\b", "N", t)
    t = SUBJECT.sub("SUBJ", t)
    return " ".join(t.replace(",", " ,").split()[:3])


def main(path: str, top: int = 80) -> None:
    holes, cards, eg = Counter(), defaultdict(set), {}
    blocked = set()
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    for line in lines:
        f = line.split("\t")
        if len(f) < 8 or f[4] != "0":
            continue
        blocked.add(f[0])
        if not f[5].startswith("phrase-effect"):
            continue
        k = key(f[6])
        holes[k] += 1
        cards[k].add(f[0])
        eg.setdefault(k, f"{f[0]}: {f[6][:100]}")
    print(f"# {len(blocked):,} cards not read with named placeholders have a phrase placeholder")
    print(
        "# cards\tholes\tfamily (first three words; SUBJ = this/it/target X/each X/you ...)\texample"
    )
    for k in sorted(holes, key=lambda k: (-len(cards[k]), k))[:top]:
        print(f"{len(cards[k])}\t{holes[k]}\t{k}\t{eg[k]}")


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 80)

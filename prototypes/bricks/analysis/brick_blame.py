#!/usr/bin/env python3
"""Brick blame: for each whole-ability placeholder phrase, the shortest stretch of
words whose removal lets the old parser read the rest - the unknown brick."""
import sys, re, collections
from multiprocessing import Pool
sys.path.insert(0, "prototypes/bricks")

def init():
    global old_read, normalise
    from mesh import old_read as o
    from bricks import normalise as n
    old_read, normalise = o, n

def blame(row):
    n_ab, n_cards, pat, card, words = row
    toks = words.replace(",", " ,").replace(".", " .").split()
    if len(toks) > 30:
        return row, None
    for width in range(1, 5):
        for i in range(0, len(toks) - width + 1):
            cut = toks[:i] + toks[i + width:]
            if not cut or cut[0] in (",", "."):
                continue
            text = " ".join(cut).replace(" ,", ",").replace(" .", ".")
            try:
                if old_read(text):
                    return row, " ".join(toks[i:i + width])
            except Exception:
                pass
    return row, None

if __name__ == "__main__":
    rows = []
    for line in open("prototypes/bricks/reports/whole_body.tsv").read().splitlines()[1:]:
        p = line.split("\t")
        if len(p) >= 5:
            rows.append((int(p[0]), int(p[1]), p[2], p[3], p[4]))
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else len(rows)
    rows = rows[:limit]
    blamed, cards, eg, none = collections.Counter(), collections.Counter(), {}, 0
    with Pool(3, initializer=init) as pool:
        for row, b in pool.imap_unordered(blame, rows, chunksize=8):
            if b is None:
                none += row[0]
                continue
            key = re.sub(r"\b(?:one|two|three|four|five|six|seven|\d+)\b", "N", b.lower())
            blamed[key] += row[0]; cards[key] += row[1]
            eg.setdefault(key, []).append(f"{row[3]}: {row[4][:90]}")
    print(f"patterns {len(rows)}, abilities with no 1-4 word blame: {none}")
    for k, v in blamed.most_common(150):
        print(f"{v}\t{cards[k]}\t{k!r}\t" + " | ".join(eg[k][:2]))

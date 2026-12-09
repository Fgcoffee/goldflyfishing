"""Run the combined-bricks prototype.

    python prototypes/bricks/run.py                    # the sample cards, with the current parser's verdict
    python prototypes/bricks/run.py --census FILE      # also every card in a census (python -m mtgfish.tools.census --out FILE)
"""

from __future__ import annotations

import argparse
import gzip
import json
import random
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from bricks import read_ability, render, status  # noqa: E402

from mtgfish.paths import card_db_path  # noqa: E402

SAMPLE = [
    "Rhystic Study", "Smothering Tithe", "Esper Sentinel", "Mystic Remora", "Kiki-Jiki, Mirror Breaker", "Twinflame",
    "Molten Duplication", "Heat Shimmer", "Muddle, the Ever-Changing", "Swords to Plowshares", "Path to Exile", "Sol Ring",
    "Arcane Signet", "Llanowar Elves", "Lightning Bolt", "Giant Growth", "Wrath of God", "Counterspell", "Doom Blade",
    "Beast Within", "Cultivate", "Soul Warden", "Blood Artist", "Talrand, Sky Summoner", "Phyrexian Arena", "Glorious Anthem",
    "Serra Angel", "Aegis Angel", "Oblivion Ring", "Animate Land", "Abhorrent Overlord", "Amber Prison", "Anointed Procession",
    "Sylvan Library",
]
MARK = {"read": "✓ read", "placeholder": "◐ placeholder", "unread": "✗ unread"}


def card_texts(db, name):
    row = db.execute("select data from cards where name = ?", (name,)).fetchone()
    if row is None:
        return None, None
    d = json.loads(row[0])
    faces = d.get("card_faces", [d])
    text = "\n".join(f.get("oracle_text", "") for f in faces if f.get("oracle_text"))
    type_line = " ".join(f.get("type_line", "") for f in faces) or d.get("type_line", "")
    return text, type_line


def is_permanent(type_line: str) -> bool:
    return not re.search(r"\b(Instant|Sorcery)\b", type_line or "") or "Creature" in (type_line or "")


def current_verdicts(census: str | None) -> dict:
    """card -> [(ability text, read by the current parser)]"""
    out: dict = {}
    if not census:
        return out
    from mtgfish.parser.dummies import is_unread_placeholder

    for line in gzip.open(census, "rt"):
        r = json.loads(line)
        out[r["name"]] = [
            (ab.get("text", ""), ab.get("parsed", ab.get("ok")) and not any(is_unread_placeholder(d) for d, _ in ab.get("dummies", [])))
            for ab in r.get("abilities", [])
        ]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--census", help="a census file: compare with the current parser, and run every card")
    ap.add_argument("--cards", nargs="*", help="cards to show instead of the sample")
    args = ap.parse_args()
    db = sqlite3.connect(card_db_path())
    verdicts = current_verdicts(args.census)

    for name in args.cards or SAMPLE:
        text, type_line = card_texts(db, name)
        if text is None:
            print(f"{name}: not found\n")
            continue
        print(f"== {name}")
        current = verdicts.get(name, [])
        for line in text.split("\n"):
            r = read_ability(line, name, is_permanent(type_line))
            now = next((ok for t, ok in current if t and re.sub(r"\s*\([^)]*\)", "", line).strip()[:40] in t), None)
            cur = "" if now is None else ("   (current parser: read)" if now else "   (current parser: NOT read)")
            print(f"  {line[:150]}")
            print(f"  -> {MARK[status(r)]}{cur}")
            print(render(r, "     "))
        print()

    if args.census:
        types = {}
        for (name, data) in db.execute("select name, data from cards"):
            d = json.loads(data)
            types[name] = " ".join(f.get("type_line", "") for f in d.get("card_faces", [d])) or d.get("type_line", "")
        table = Counter()
        newly, cards_all, cards_proto = [], Counter(), Counter()
        for name, abilities in verdicts.items():
            perm = is_permanent(types.get(name, ""))
            card_now = card_proto = True
            for text, ok in abilities:
                if not text.strip():
                    continue
                st = status(read_ability(text, name, perm))
                table[(bool(ok), st)] += 1
                card_now &= bool(ok)
                card_proto &= (bool(ok) or st != "unread")
                if not ok and st == "read":
                    newly.append((name, text))
            cards_all[card_now] += 1
            cards_proto[card_proto] += 1
        total = sum(table.values())
        print("== every card in the census: abilities, current parser x prototype")
        for now in (True, False):
            row = {st: table[(now, st)] for st in ("read", "placeholder", "unread")}
            print(f"  current parser {'reads' if now else 'does NOT read'}: " + ", ".join(f"prototype {k} {v:,}" for k, v in row.items()))
        print(f"  abilities: {total:,}; the prototype alone reads {sum(table[(n, 'read')] for n in (True, False)):,} "
              f"({sum(table[(n, 'read')] for n in (True, False)) / total:.0%}) and has a placeholder for {sum(table[(n, 'placeholder')] for n in (True, False)):,}")
        print(f"  cards fully read today: {cards_all[True]:,}; with the prototype filling in what the current parser misses: {cards_proto[True]:,}")
        random.seed(1)
        print("\n  a random sample the current parser misses and the prototype reads (to check by eye):")
        for name, text in random.sample(newly, min(15, len(newly))):
            r = read_ability(text, name, is_permanent(types.get(name, "")))
            print(f"  -- {name}: {text[:140]}")
            print(render(r, "     "))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

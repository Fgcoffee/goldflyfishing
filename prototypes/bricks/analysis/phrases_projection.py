"""Generic phrases across all card text (read-only analysis).

A phrase: 2+ consecutive words, after fuzzing (the card's own name and "this
creature" -> SELF, numbers -> N, mana -> MANA, colours -> COLOR, card types ->
TYPE, subtypes -> SUBTYPE, keyword abilities -> KW), found on 5+ different
cards. Sentences (. : ; quotes, dashes) break phrases; commas don't.
"""

import csv
import gzip
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict

from mtgfish.parser.dummies import is_unread_placeholder
from mtgfish.paths import card_db_path
from mtgfish.rules.cr700_additional_rules import cr702_keyword_impl as k

CENSUS, OUT = sys.argv[1], sys.argv[2]
MIN_CARDS = 5

# --- vocabularies ---------------------------------------------------------
db = sqlite3.connect(card_db_path())
subtypes = set()
for (data,) in db.execute("select data from cards"):
    d = json.loads(data)
    for face in d.get("card_faces", [d]):
        tl = face.get("type_line", "")
        if "—" in tl:
            subtypes.update(w.lower() for w in tl.split("—", 1)[1].split())
COMMON = {"will", "time", "power", "mine", "gate", "town", "plan", "case", "class", "room", "lesson", "role",
          "aura", "equipment", "vehicle", "saga", "attraction", "contraption", "adventure", "trap", "arcane", "omen",
          "and", "of", "the", "a", "or", "you", "it", "is", "no", "an"}
subtypes = {s for s in subtypes if s.isalpha() and len(s) > 2 and s not in COMMON}
plural = set()
for s in subtypes:
    plural |= {s + "s", s + "es"}
    if s.endswith("f"):
        plural.add(s[:-1] + "ves")
    if s.endswith("y"):
        plural.add(s[:-1] + "ies")
plural |= {"elves", "dwarves", "wolves", "men", "mice", "octopi", "phoenixes", "sphinxes"}
SUB = subtypes | plural
KEYWORDS = sorted({s.lower() for s in k.BUILDERS} | {s.lower() for s in k.KEYWORD_DUMMIES}, key=len, reverse=True)
KEYWORDS = [w for w in KEYWORDS if w not in {"equip", "transform", "partner"} and len(w) > 2]
KW_RE = re.compile(r"\b(" + "|".join(re.escape(w) for w in KEYWORDS) + r")\b")
TYPES = {"creature", "artifact", "enchantment", "land", "planeswalker", "instant", "sorcery", "battle", "kindred", "tribal"}
TYPES_PL = {"creatures", "artifacts", "enchantments", "lands", "planeswalkers", "instants", "sorceries", "battles"}
SELF_RE = re.compile(r"\bthis (creature|artifact|enchantment|land|planeswalker|spell|card|permanent|token|aura|equipment|vehicle|saga|siege|battle|class|case|room|attraction)\b")
NUM = re.compile(r"^([+-]?\d+|x|one|two|three|four|five|six|seven|eight|nine|ten|twice|thrice)$")


def segments(text: str, name: str) -> list[list[str]]:
    t = re.sub(r"\([^)]*\)", " ", text)
    names = {name, *name.split(" // "), name.split(",")[0], *(n.split(",")[0] for n in name.split(" // "))}
    for n in sorted((n for n in names if len(n) > 2), key=len, reverse=True):
        t = t.replace(n, " SELFNAME ")
    t = re.sub(r"\b[A-Z][a-z'-]+\b", lambda m: " subtypesym " if m.group(0).lower() in SUB else m.group(0), t)
    t = t.lower()
    t = SELF_RE.sub(" selfname ", t)
    t = re.sub(r"\{t\}", " tapsym ", t)
    t = re.sub(r"(\{[^}]+\})+", " manasym ", t)
    t = re.sub(r"[+-]?(\d+|x|\*)/[+-]?(\d+|x|\*)", " ptsym ", t)
    t = KW_RE.sub(" kwsym ", t)
    t = re.sub(r"[.:;\"“”•—–]|\n", " | ", t)
    t = re.sub(r"[^a-z0-9'|+\- ]+", " ", t)
    out, cur = [], []
    for w in t.split():
        if w == "|":
            if cur:
                out.append(cur)
            cur = []
            continue
        w = w.strip("'-")
        if not w:
            continue
        if w == "selfname":
            w = "SELF"
        elif w == "manasym":
            w = "MANA"
        elif w == "tapsym":
            w = "TAP"
        elif w == "ptsym":
            w = "PT"
        elif w == "kwsym":
            w = "KW"
        elif NUM.match(w):
            w = "N"
        elif w in ("white", "blue", "black", "red", "green"):
            w = "COLOR"
        elif w in TYPES:
            w = "TYPE"
        elif w in TYPES_PL:
            w = "TYPEs"
        elif w == "subtypesym":
            w = "SUBTYPE"
        cur.append(w)
    if cur:
        out.append(cur)
    return out


# --- corpus ---------------------------------------------------------------
abilities = []  # (card, unread, segments, raw, working)
for line in gzip.open(CENSUS, "rt"):
    r = json.loads(line)
    for ab in r.get("abilities", []):
        ds = [d for d, _ in ab.get("dummies", [])]
        unread = (not ab.get("parsed", ab.get("ok"))) or any(is_unread_placeholder(d) for d in ds)
        from mtgfish.parser.dummies import is_working
        working = ab.get("parsed", ab.get("ok")) and all(is_working(d, tuple(kw)) for d, kw in ab.get("dummies", []))
        abilities.append((r["name"], unread, segments(ab.get("text", ""), r["name"]), ab.get("text", ""), working))
cards_total = len({a[0] for a in abilities})
words_total = sum(len(s) for a in abilities for s in a[2])

# --- level-wise frequent n-grams (by distinct cards) ----------------------
freq: dict[tuple, int] = {}
level = {}
n = 2
prev = None
while True:
    seen = defaultdict(set)
    for card, _, segs, _, _ in abilities:
        for s in segs:
            for i in range(len(s) - n + 1):
                g = tuple(s[i:i + n])
                if prev is not None and (g[:-1] not in prev or g[1:] not in prev):
                    continue
                seen[g].add(card)
    cur = {g: len(c) for g, c in seen.items() if len(c) >= MIN_CARDS}
    if not cur:
        break
    freq.update(cur)
    level[n] = len(cur)
    prev = cur
    n += 1


# --- which frequent phrases the parser already reads somewhere
maxlen = max(len(g) for g in freq)
known = set()
for card, unread, segs, raw, _ in abilities:
    if unread:
        continue
    for s in segs:
        for i in range(len(s)):
            for L in range(2, min(maxlen, len(s) - i) + 1):
                g = tuple(s[i:i + L])
                if g in freq:
                    known.add(g)
                else:
                    break

def marks(s, minlen, pool):
    m = [False] * len(s)
    for i in range(len(s)):
        for L in range(min(maxlen, len(s) - i), minlen - 1, -1):
            if tuple(s[i:i + L]) in pool:
                for j in range(i, i + L):
                    m[j] = True
                break
    return m

cards = defaultdict(list)
for a in abilities:
    cards[a[0]].append(a)
now_read = sum(1 for abs_ in cards.values() if not any(a[1] for a in abs_))
now_work = sum(1 for abs_ in cards.values() if all(a[4] for a in abs_))
print(f"cards {len(cards)}; fully read now {now_read}; working now {now_work}; fully read but not working now {now_read - now_work}")
for minlen in (2, 3, 4):
    pool = {g for g in freq if len(g) >= minlen}
    kpool = {g for g in pool if g in known}
    for need in (1.0, 0.9):
        read = work = 0
        for abs_ in cards.values():
            ok = True; allknown = True
            for card, unread, segs, raw, working in abs_:
                if not unread:
                    allknown &= bool(working)
                    continue
                words = sum(len(s) for s in segs)
                if words == 0:
                    continue
                c = sum(sum(marks(s, minlen, pool)) for s in segs)
                if c < need * words:
                    ok = False
                    break
                kc = sum(sum(marks(s, minlen, kpool)) for s in segs)
                if kc < need * words:
                    allknown = False
            if ok:
                read += 1
                if allknown:
                    work += 1
        print(f"bricks of {minlen}+ words, an ability counts if {need:.0%}+ of it is bricks: fully read {read:,} ({read / len(cards):.0%}); "
              f"of which all bricks already understood (could work) {work:,}; fully read but waiting on the engine {read - work:,}")

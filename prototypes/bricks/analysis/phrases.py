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
abilities = []  # (card, unread, segments, raw)
for line in gzip.open(CENSUS, "rt"):
    r = json.loads(line)
    for ab in r.get("abilities", []):
        ds = [d for d, _ in ab.get("dummies", [])]
        unread = (not ab.get("parsed", ab.get("ok"))) or any(is_unread_placeholder(d) for d in ds)
        abilities.append((r["name"], unread, segments(ab.get("text", ""), r["name"]), ab.get("text", "")))
cards_total = len({a[0] for a in abilities})
words_total = sum(len(s) for a in abilities for s in a[2])

# --- level-wise frequent n-grams (by distinct cards) ----------------------
freq: dict[tuple, int] = {}
level = {}
n = 2
prev = None
while True:
    seen = defaultdict(set)
    for card, _, segs, _ in abilities:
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

# --- distinct patterns: drop a phrase that almost always sits inside a one-word-longer one
ext = defaultdict(int)
for g, c in freq.items():
    if len(g) > 2:
        ext[g[:-1]] = max(ext[g[:-1]], c)
        ext[g[1:]] = max(ext[g[1:]], c)
closed = {g: c for g, c in freq.items() if ext.get(g, 0) < 0.9 * c}
maximal = {g: c for g, c in freq.items() if g not in ext}

# --- coverage ---------------------------------------------------------------
maxlen = max(len(g) for g in freq)
def covered(segs):
    c = t = 0
    for s in segs:
        mark = [False] * len(s)
        for i in range(len(s)):
            for L in range(min(maxlen, len(s) - i), 1, -1):
                if tuple(s[i:i + L]) in freq:
                    for j in range(i, i + L):
                        mark[j] = True
                    break
        c += sum(mark)
        t += len(s)
    return c, t
def covered_long(segs, minlen=4):
    c = t = 0
    for s in segs:
        mark = [False] * len(s)
        for i in range(len(s)):
            for L in range(min(maxlen, len(s) - i), minlen - 1, -1):
                if tuple(s[i:i + L]) in freq:
                    for j in range(i, i + L):
                        mark[j] = True
                    break
        c += sum(mark)
        t += len(s)
    return c, t
long_cov = {"all": [0, 0, 0, 0], "unread": [0, 0, 0, 0]}
for card, unread, segs, _ in abilities:
    c, t = covered_long(segs)
    for key in ("all",) + (("unread",) if unread else ()):
        long_cov[key][0] += c; long_cov[key][1] += t; long_cov[key][2] += 1
        if t and c / t >= 0.9:
            long_cov[key][3] += 1
templates = defaultdict(lambda: [set(), 0, 0, None])
for card, unread, segs, raw in abilities:
    key = " | ".join(" ".join(s) for s in segs)
    if not key:
        continue
    tpl = templates[key]
    tpl[0].add(card); tpl[1 if not unread else 2] += 1
    if tpl[3] is None:
        tpl[3] = f"{card}: {raw[:100]}"
common_tpl = {k2: v for k2, v in templates.items() if len(v[0]) >= MIN_CARDS}
cov = {"all": [0, 0, 0, 0], "unread": [0, 0, 0, 0]}
for card, unread, segs, _ in abilities:
    c, t = covered(segs)
    for key in ("all",) + (("unread",) if unread else ()):
        cov[key][0] += c
        cov[key][1] += t
        cov[key][2] += 1
        if t and c / t >= 0.9:
            cov[key][3] += 1

# --- per-phrase read/unread ability counts and an example (closed phrases only)
stats = {g: [0, 0, None] for g in closed}
for card, unread, segs, raw in abilities:
    found = set()
    for s in segs:
        for i in range(len(s)):
            for L in range(2, min(maxlen, len(s) - i) + 1):
                g = tuple(s[i:i + L])
                if g in stats:
                    found.add(g)
                elif g not in freq:
                    break
    for g in found:
        stats[g][1 if unread else 0] += 1
        if stats[g][2] is None:
            stats[g][2] = f"{card}: {raw[:120]}"

with open(OUT, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["phrase", "words", "cards", "read_abilities", "unread_abilities", "example"])
    for g, c in sorted(closed.items(), key=lambda x: (-x[1], -len(x[0]))):
        w.writerow([" ".join(g), len(g), c, stats[g][0], stats[g][1], stats[g][2]])

print(f"cards {cards_total}, abilities {len(abilities)}, words {words_total}")
print(f"phrases (2+ words on {MIN_CARDS}+ cards), every length counted: {len(freq):,}")
print("  by length:", ", ".join(f"{L}: {c:,}" for L, c in level.items() if L <= 12), "... longest", maxlen)
print(f"distinct patterns (not just a piece of a longer phrase): {len(closed):,}")
print(f"maximal phrases (no longer phrase contains them): {len(maximal):,}")
for key, (c, t, nab, mostly) in cov.items():
    print(f"{key} text: {c / t:.0%} of words sit inside a phrase; {mostly:,} of {nab:,} abilities ({mostly / nab:.0%}) are 90%+ phrases")
for key, (c, t, nab, mostly) in long_cov.items():
    print(f"{key} text, phrases of 4+ words only: {c / t:.0%} of words; {mostly:,} abilities ({mostly / nab:.0%}) are 90%+ such phrases")
ab_in = sum(v[1] + v[2] for v in common_tpl.values()); un_in = sum(v[2] for v in common_tpl.values())
n_unread = sum(1 for a in abilities if a[1])
print(f"whole abilities identical (after fuzzing) on 5+ cards: {len(common_tpl):,} templates covering {ab_in:,} abilities ({ab_in / len(abilities):.0%}); unread: {un_in:,} of {n_unread:,} ({un_in / n_unread:.0%})")
mixed = sorted(((k2, v) for k2, v in common_tpl.items() if v[1] and v[2]), key=lambda x: -x[1][2])
print(f"templates read on some cards but not on others with the same fuzzed text: {len(mixed)}, holding {sum(v[2] for _, v in mixed)} unread abilities")
print("most common whole-ability templates with unread copies (template: cards, read, unread):")
for k2, v in sorted(common_tpl.items(), key=lambda x: -x[1][2])[:15]:
    print(f"  {k2[:110]}: {len(v[0])}, read {v[1]}, unread {v[2]}  e.g. {v[3][:60]}")
for lo, hi in ((2, 3), (4, 5), (6, 8), (9, 99)):
    band = [(g, c) for g, c in closed.items() if lo <= len(g) <= hi]
    print(f"\npatterns of {lo}-{hi if hi < 99 else '+'} words: {len(band):,}; most common:")
    for g, c in sorted(band, key=lambda x: -x[1])[:12]:
        print(f"  {c:5}  {' '.join(g)}   (read {stats[g][0]}, unread {stats[g][1]})")

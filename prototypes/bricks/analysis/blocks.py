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
    t = t.replace(",", " , ")
    t = re.sub(r"[^a-z0-9'|+\-, ]+", " ", t)
    out, cur = [], []
    for w in t.split():
        if w == "|":
            if cur:
                out.append(cur)
            cur = []
            continue
        w = w.strip("'-") if w != "," else w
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



# ===== bricks by branching entropy, blocks by adjacency, categories by context =====
import math
import numpy as np

# --- corpus: sentences of tokens, "," as a forced boundary
sentences = []  # (card, unread, tokens, forced_boundaries)
for line in gzip.open(CENSUS, "rt"):
    r = json.loads(line)
    for ab in r.get("abilities", []):
        ds = [d for d, _ in ab.get("dummies", [])]
        unread = (not ab.get("parsed", ab.get("ok"))) or any(is_unread_placeholder(d) for d in ds)
        for seg in segments(ab.get("text", ""), r["name"]):
            toks, forced = [], set()
            for w in seg:
                if w == ",":
                    forced.add(len(toks))
                else:
                    toks.append(w)
            if toks:
                sentences.append((r["name"], unread, toks, forced))

# --- branching entropy
K = 3
succ = [defaultdict(Counter) for _ in range(K + 1)]
pred = [defaultdict(Counter) for _ in range(K + 1)]
for _, _, t, _ in sentences:
    s = ["<s>"] + t + ["</s>"]
    for i in range(1, len(s)):
        for k in range(1, K + 1):
            if i - k >= 0:
                succ[k][tuple(s[i - k:i])][s[i]] += 1
    for i in range(len(s) - 1):
        for k in range(1, K + 1):
            if i + 1 + k <= len(s):
                pred[k][tuple(s[i + 1:i + 1 + k])][s[i]] += 1

def H(c: Counter) -> float:
    n = sum(c.values())
    return -sum(v / n * math.log2(v / n) for v in c.values())

Hs = [{ctx: H(c) for ctx, c in succ[k].items() if sum(c.values()) >= 5} for k in range(K + 1)]
Hp = [{ctx: H(c) for ctx, c in pred[k].items() if sum(c.values()) >= 5} for k in range(K + 1)]

def boundary_scores(t):
    s = ["<s>"] + t + ["</s>"]
    out = []
    for i in range(2, len(s) - 1):  # boundary between s[i-1] and s[i]
        right = [Hs[k].get(tuple(s[i - k:i])) for k in range(1, K + 1) if i - k >= 0]
        left = [Hp[k].get(tuple(s[i:i + k])) for k in range(1, K + 1) if i + k <= len(s)]
        right = [x for x in right if x is not None]
        left = [x for x in left if x is not None]
        out.append((sum(right) / len(right) if right else 3.0) + (sum(left) / len(left) if left else 3.0))
    return out  # out[j] is the boundary before token j+1 of t

allscores = [x for _, _, t, _ in sentences for x in boundary_scores(t)]
THRESH = float(np.percentile(allscores, 55))

def bricks_of(t, forced):
    sc = boundary_scores(t)
    cuts = set(forced)
    for j, x in enumerate(sc):
        pos = j + 1
        prev = sc[j - 1] if j > 0 else -1
        nxt = sc[j + 1] if j + 1 < len(sc) else -1
        if x >= THRESH and x >= prev and x >= nxt:
            cuts.add(pos)
    out, start = [], 0
    for pos in sorted(cuts | {len(t)}):
        if pos > start:
            out.append(tuple(t[start:pos]))
            start = pos
    return out

brick_cards = defaultdict(set)
seqs = []
for card, unread, t, forced in sentences:
    b = bricks_of(t, forced)
    seqs.append((card, unread, b))
    for x in b:
        brick_cards[x].add(card)
bricks = {b: len(c) for b, c in brick_cards.items() if len(c) >= MIN_CARDS}
n_tokens = sum(len(x) for _, _, b in seqs for x in b)
in_bricks = sum(len(x) for _, _, b in seqs for x in b if x in bricks)
print(f"sentences {len(sentences):,}; bricks (on {MIN_CARDS}+ cards): {len(bricks):,}; "
      f"mean length {sum(len(b) for b in bricks) / len(bricks):.1f} words; {in_bricks / n_tokens:.0%} of all words sit in one")
unread_tokens = sum(len(x) for _, u, b in seqs if u for x in b)
unread_in = sum(len(x) for _, u, b in seqs if u for x in b if x in bricks)
print(f"unread text: {unread_in / unread_tokens:.0%} of words sit in a brick")

def show(name):
    for card, unread, b in seqs:
        if card == name:
            print("   ", " | ".join(" ".join(x) for x in b))
for nm in ("Rhystic Study", "Smothering Tithe", "Muddle, the Everchanging", "Twinflame", "Kiki-Jiki, Mirror Breaker", "Sol Ring", "Swords to Plowshares"):
    print(nm + ":")
    show(nm)

# --- blocks: adjacent brick pairs, counted by distinct cards
pair_cards = defaultdict(set)
tri_cards = defaultdict(set)
for card, _, b in seqs:
    bb = [x if x in bricks else ("<rare>",) for x in b]
    for i in range(len(bb) - 1):
        pair_cards[(bb[i], bb[i + 1])].add(card)
    for i in range(len(bb) - 2):
        tri_cards[(bb[i], bb[i + 1], bb[i + 2])].add(card)
pairs = {p: len(c) for p, c in pair_cards.items() if len(c) >= MIN_CARDS and ("<rare>",) not in p}
tris = {p: len(c) for p, c in tri_cards.items() if len(c) >= MIN_CARDS and ("<rare>",) not in p}
print(f"\nblocks: {len(pairs):,} brick pairs and {len(tris):,} brick triples on {MIN_CARDS}+ cards")
print("most common blocks of two:")
for p, c in sorted(pairs.items(), key=lambda x: -x[1])[:25]:
    print(f"  {c:5}  [{' '.join(p[0])}] + [{' '.join(p[1])}]")
print("most common blocks of three:")
for p, c in sorted(tris.items(), key=lambda x: -x[1])[:15]:
    print(f"  {c:5}  " + " + ".join(f"[{' '.join(x)}]" for x in p))

# --- categories: cluster bricks by the bricks that sit either side of them
TOP, CTX, KCL = 1500, 400, 36
top = [b for b, _ in sorted(bricks.items(), key=lambda x: -x[1])[:TOP]]
ctx = [b for b, _ in sorted(bricks.items(), key=lambda x: -x[1])[:CTX]]
cidx = {b: i for i, b in enumerate(ctx)}
tidx = {b: i for i, b in enumerate(top)}
D = 2 * (CTX + 2)
X = np.zeros((len(top), D))
for _, _, b in seqs:
    for i, x in enumerate(b):
        if x not in tidx:
            continue
        left = b[i - 1] if i > 0 else "<s>"
        right = b[i + 1] if i + 1 < len(b) else "</s>"
        li = CTX if left == "<s>" else cidx.get(left, CTX + 1)
        ri = CTX if right == "</s>" else cidx.get(right, CTX + 1)
        X[tidx[x], li] += 1
        X[tidx[x], CTX + 2 + ri] += 1
X = np.sqrt(X)
X /= np.linalg.norm(X, axis=1, keepdims=True) + 1e-9
rng = np.random.default_rng(7)
best = None
for _ in range(8):
    C = X[rng.choice(len(X), KCL, replace=False)]
    for _ in range(60):
        lab = np.argmax(X @ C.T, axis=1)
        newC = np.stack([X[lab == k].mean(0) if np.any(lab == k) else C[k] for k in range(KCL)])
        newC /= np.linalg.norm(newC, axis=1, keepdims=True) + 1e-9
        if np.allclose(newC, C):
            break
        C = newC
    score = float(np.sum(np.max(X @ C.T, axis=1)))
    if best is None or score > best[0]:
        best = (score, lab.copy())
lab = best[1]
print(f"\ncategories: the top {TOP} bricks in {KCL} groups by the bricks around them")
groups = defaultdict(list)
for b, k in zip(top, lab):
    groups[k].append(b)
for k, members in sorted(groups.items(), key=lambda x: -sum(bricks[b] for b in x[1])):
    members.sort(key=lambda b: -bricks[b])
    print(f"  [{len(members)} bricks, {sum(bricks[b] for b in members):,} uses] " + " / ".join(" ".join(b) for b in members[:14]))

with open(OUT, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["brick", "words", "cards", "group"])
    gl = {b: int(k) for b, k in zip(top, lab)}
    for b, c in sorted(bricks.items(), key=lambda x: -x[1]):
        w.writerow([" ".join(b), len(b), c, gl.get(b, "")])

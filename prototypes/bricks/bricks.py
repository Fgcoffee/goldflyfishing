"""Combined-bricks prototype: read an ability as bricks with roles, joined by a few attachment rules.

Standalone and not wired into anything; ``prototypes/bricks/run.py`` drives it.

1. Fuzz the text into slots: the card's name and "this creature" -> @self,
   numbers -> @n=3, mana -> @mana={1}, P/T -> @pt=+1/+1, card types ->
   @type=creature, creature types -> @sub=goblin, keywords -> @kw=flying.
2. Pick the ability's frame: keyword line, activated (cost : effect),
   triggered (when/whenever/at + event , effect), replacement, static or spell.
3. Cut each sentence into bricks, longest match first. Every brick has a role:
   who (actor), may (optional, with who chooses), action (verb + its slots,
   "draw" and "draws" are the same brick), object, condition, duration,
   exception, amount, unless, for-each, sequence.
4. Attach the bricks: an actor or "X may" supplies the next action's who; a
   modifier attaches to the action before it (or the next one, if it leads);
   "that player", "they", "it" point back to the trigger's actor or the last
   object; "if they don't" points back to the last "may".

Anything no brick matches is kept, marked unread, so a reading never hides a gap.
"""

from __future__ import annotations

import json
import re
import sqlite3
from functools import lru_cache

NUMWORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
            "eight": "8", "nine": "9", "ten": "10"}
TYPES = "creature|artifact|enchantment|land|planeswalker|instant|sorcery|battle"
PLURALS = {"creatures": "creature", "artifacts": "artifact", "enchantments": "enchantment", "lands": "land",
           "planeswalkers": "planeswalker", "instants": "instant", "sorceries": "sorcery", "battles": "battle"}
COLORS = "white|blue|black|red|green"
NB = r"(?<![=\w])"  # not inside a slot or a word


@lru_cache(maxsize=1)
def _vocab():
    from mtgfish.paths import card_db_path
    from mtgfish.rules.cr700_additional_rules import cr702_keyword_impl as k

    subs = set()
    for (data,) in sqlite3.connect(card_db_path()).execute("select data from cards"):
        d = json.loads(data)
        for face in d.get("card_faces", [d]):
            tl = face.get("type_line", "")
            if "—" in tl:
                subs.update(w.lower() for w in tl.split("—", 1)[1].split())
    common = {"will", "time", "power", "mine", "gate", "town", "plan", "case", "class", "room", "lesson", "role", "aura",
              "equipment", "vehicle", "saga", "attraction", "contraption", "adventure", "trap", "arcane", "omen", "and", "of",
              "you", "your", "they", "them", "the", "this", "that", "each", "all", "any", "target", "from", "with", "when", "whenever"}
    subs = {s for s in subs if s.isalpha() and len(s) > 2 and s not in common}
    subs |= {s + "s" for s in subs} | {"elves", "dwarves", "wolves"}
    kws = sorted({s.lower() for s in k.BUILDERS} | {s.lower() for s in k.KEYWORD_DUMMIES}, key=len, reverse=True)
    kws = [w for w in kws if w not in {"equip", "transform", "partner", "enchant"} and len(w) > 2]
    kw_re = re.compile(NB + r"(" + "|".join(re.escape(w) for w in kws) + r")\b")
    return subs, kw_re


def normalise(text: str, name: str, keep_words: bool = False) -> tuple[str, list[str]]:
    """The ability as space-separated tokens with slots, and its quoted abilities.

    ``keep_words``: "three" stays @n=three rather than @n=3, for handing the words
    back to the old parser ("any one color" is a phrase to it, "any 1 color" isn't)."""
    subs, kw_re = _vocab()
    quotes: list[str] = []

    def quote(m):
        quotes.append(m.group(1))
        return f" @quote={len(quotes) - 1} "

    t = re.sub(r"\([^)]*\)", " ", text)
    t = re.sub(r"[\"“]([^\"”]*)[\"”]", quote, t)
    names = {name, *name.split(" // "), name.split(",")[0], *(n.split(",")[0] for n in name.split(" // "))}
    for n in sorted((n for n in names if len(n) > 2), key=len, reverse=True):
        t = t.replace(n, " @self ")
    t = re.sub(r"\b[Tt]his (creature|artifact|enchantment|land|planeswalker|spell|card|permanent|token|aura|equipment|vehicle|saga)\b", " @self ", t)
    t = re.sub(r"\b[A-Z][a-z'-]+\b", lambda m: f" @sub={m.group(0).lower()} " if m.group(0).lower() in subs else m.group(0), t)
    t = t.lower().replace("{t}", " @tap ").replace("{q}", " @untap ")
    t = re.sub(r"(\{[^}]+\})+", lambda m: f" @mana={m.group(0)} ", t)
    t = re.sub(r"[+-]?(?:\d+|x|\*)/[+-]?(?:\d+|x|\*)", lambda m: f" @pt={m.group(0)} ", t)
    t = kw_re.sub(lambda m: f" @kw={m.group(1).replace(' ', '_')} ", t)
    t = re.sub(NB + rf"non-?({COLORS})\b", r" @noncolor=\1 ", t)
    t = re.sub(NB + rf"non-?({TYPES})\b", r" @nontype=\1 ", t)
    t = re.sub(NB + rf"({COLORS}|colorless)\b", r" @color=\1 ", t)
    t = re.sub(NB + r"(" + "|".join(PLURALS) + r")\b", lambda m: f" @types={PLURALS[m.group(1)]} ", t)
    t = re.sub(NB + rf"({TYPES})\b", r" @type=\1 ", t)
    t = re.sub(r"(?<![={/+\-\w])(\d+|x|one|two|three|four|five|six|seven|eight|nine|ten)\b(?![}/])",
               lambda m: f" @n={m.group(1) if keep_words else NUMWORDS.get(m.group(1), m.group(1))} ", t)
    t = t.replace("'s ", " 's ").replace(",", " , ").replace(":", " : ").replace(".", " . ").replace("—", " — ").replace("•", " • ")
    return " ".join(t.split()), quotes


# --- brick vocabulary ------------------------------------------------------------
DET = r"(?:(?:up to @n=\S+|any number of) )?(?:each other |another target |target |each |all |another |a |an |@n=\S+ |the |that |those |these |its |your |their first |their )?"
ADJ = r"(?:(?:@types=\S+|other|legendary|nonlegendary|token|nontoken|basic|nonbasic|tapped|untapped|attacking|blocking|exiled|@color=\S+|@noncolor=\S+|@nontype=\S+|@type=\S+|@sub=\S+|,|or|and) )"
NOUN = r"(?:@types=\S+|@type=\S+|@sub=\S+|permanents?|spells?|cards?|players?|opponents?|tokens?|any target|@self|it|them|those tokens|those cards)"
FILT = r"(?: (?:you control|an opponent controls|your opponents control|you don't control|you own|in your graveyard|from your graveyard|from your hand|with power @n=\S+ or (?:less|greater)|with mana value @n=\S+ or (?:less|greater)|with @kw=\S+|each turn|of them))"
OBJ = DET + ADJ + "*" + NOUN + FILT + "*"
OBJS = rf"{OBJ}(?:,? and {OBJ})?"  # "each creature with flying and each player"
PLAYER = r"(?:you|they|an opponent|each opponent|each player|target player|target opponent|that player|the player|its controller|its owner|defending player|that permanent|that @type=\S+)"
WHO = rf"(?:{PLAYER}|{OBJ})"
KWLIST = r"@kw=\S+(?: (?:,|and|, and) @kw=\S+)*"
AMOUNT = rf"(?:(?:@self 's|its|that @type=\S+ 's) (?:power|toughness)|your devotion to @color=\S+|the number of {OBJ})"

FRAMES = [("whenever", r"whenever"), ("when", r"when"), ("at", r"at the beginning of")]
PHASES = r"(?P<phase>your upkeep|each upkeep|each player's upkeep|your end step|each end step|the next end step|the end step|your draw step|combat on your turn|your precombat main phase|each combat)"
EVENTS = [
    ("CAST", rf"(?P<actor>{PLAYER}) casts? (?P<obj>{OBJ})"),
    ("ENTERS", rf"(?P<obj>{OBJ}) enters(?: the battlefield)?(?: under your control)?"),
    ("DIES", rf"(?P<obj>{OBJ}(?: or {OBJ})?) dies"),
    ("ATTACKS", rf"(?P<obj>{OBJ}) attacks"),
    ("COMBAT_DAMAGE", rf"(?P<obj>{OBJ}) deals combat damage to (?:a player|an opponent)"),
    ("LEAVES", rf"(?P<obj>{OBJ}) leaves the battlefield"),
    ("DRAWS", rf"(?P<actor>{PLAYER}) draws? a card"),
    ("PHASE", PHASES),
]

# (role, name, pattern). Actions match "draw" and "draws" alike: who does it is a slot.
BRICKS = [
    ("cond", "DID", r"if (?P<who>you|they|that player|the player|it) (?P<neg>do|does|did|don't|doesn't|didn't)"),
    ("cond", "CONTROL", rf"if you control (?P<obj>{OBJ})"),
    ("foreach", "FOR_EACH", rf"for each (?:of (?P<them>them|those cards)|(?P<obj>{OBJ}))"),
    ("unless", "UNLESS_PAY", rf"unless (?P<who>{PLAYER}) pays? (?P<cost>@mana=\S+|@n=\S+ life)"),
    # "unless you discard a card at random", "unless its controller has this deal 2
    # damage to them": a player's choice to do something (CR 118.12), to the end of
    # the sentence
    ("unless", "UNLESS_DO", rf"unless (?P<who>{PLAYER}) (?P<cost>(?:(?:sacrifices?|discards?|taps?|exiles?|returns?|reveals?|puts?|removes?|mills?)\b|ha(?:s|ve) \S+ deal\b).*)"),
    ("duration", "UNTIL_EOT", r"until end of turn|this turn"),
    ("duration", "WHILE", rf"for as long as (?P<cond>you control @self|@self remains tapped|{OBJ} remains tapped)"),
    ("duration", "UNTIL_LEAVES", r"until @self leaves the battlefield"),
    ("delayed", "NEXT_END_STEP", r"at the beginning of (?:the )?next end step"),
    ("exception", "EXCEPT", r"except it has (?P<kw>" + KWLIST + r")(?: and (?P<quote>@quote=\d+))?|except it 's (?:a|an) (?P<type>@type=\S+) in addition to its other types"),
    ("amount", "EQUAL_TO", rf"equal to (?P<what>{AMOUNT})"),
    ("amount", "WHERE_X", rf", where @n=x is (?P<what>{AMOUNT})"),
    ("may", "MAY", rf"(?:(?P<who>{PLAYER}) )?may"),
    ("seq", "THEN", r", then|then|, and|and"),
    # actions
    ("action", "DRAW", r"draws? (?P<n>a|@n=\S+) (?:additional )?cards?"),
    ("action", "DISCARD", r"discards? (?P<n>a|@n=\S+) cards?"),
    ("action", "GAIN_LIFE", r"gains? (?:(?P<n>@n=\S+) )?life"),
    ("action", "LOSE_LIFE", r"loses? (?:(?P<n>@n=\S+) )?life"),
    ("action", "PAY", r"pays? (?P<cost>@mana=\S+|@n=\S+ life)"),
    ("action", "DESTROY", rf"destroy (?P<obj>{OBJS})"),
    ("action", "EXILE", rf"exile (?P<obj>{OBJS})"),
    ("action", "COUNTER", rf"counter (?P<obj>{OBJS})"),
    ("action", "DAMAGE", rf"(?:(?P<src>@self|it) )?deals? (?P<n>@n=\S+) damage to (?P<obj>{OBJS})"),
    ("action", "ADD_MANA", r"add (?P<mana>@mana=\S+(?: or @mana=\S+)*|@n=\S+ mana of any (?:one )?color(?: in your commander 's color identity)?)"),
    ("action", "COPY_TOKEN", rf"create (?P<n>a token|@n=\S+ tokens) that 's a copy of (?P<obj>{OBJ})"),
    ("action", "TOKEN", rf"creates? (?P<n>a|an|@n=\S+|a number of) (?P<desc>(?:@pt=\S+ )?(?:(?:@color=\S+|and) )*(?:@sub=\S+ )*(?:@type=\S+ )*)tokens?(?: with (?P<kw>{KWLIST}))?"),
    ("action", "BECOME_COPY", rf"becomes a copy of (?P<obj>{OBJ})"),
    ("action", "BECOME_CREATURE", rf"becomes? (?:a|an) (?P<pt>@pt=\S+) (?:(?:@color=\S+|@sub=\S+) )*@type=creature(?: that 's still (?:a|an) (?P<still>@type=\S+))?(?: with (?P<kw>{KWLIST}))?"),
    ("action", "COUNTERS", rf"put (?P<n>a|an|@n=\S+) (?P<kind>@pt=\S+|[a-z]+) counters? on (?P<obj>{OBJ})"),
    ("action", "RETURN", rf"return (?P<obj>{OBJ})(?: from your graveyard)? to (?P<to>the battlefield(?: under (?:your|its owner 's) control)?|your hand|its owner 's hand)"),
    ("action", "SACRIFICE", rf"sacrifices? (?P<obj>{OBJ})"),
    ("action", "TAP", rf"(?P<v>tap|untap) (?P<obj>{OBJ})"),
    ("action", "LIBRARY", r"(?P<v>scry|surveil|mills?) (?P<n>@n=\S+)(?: cards)?"),
    ("action", "SEARCH", rf"search (?:your|their) library for (?P<obj>{OBJ})"),
    ("action", "REVEAL", r"reveal (?:those cards|it|them|that card)"),
    ("action", "PUT", r"(?:put )?(?P<obj>@n=1|that card|it|them|the other|those cards) (?P<to>onto the battlefield(?: tapped)?|into (?:your|their) hand)"),
    ("action", "SHUFFLE", r"shuffles?(?: (?:your|their) library)?"),
    ("action", "CHOOSE", rf"choose (?P<obj>{OBJ})"),
    ("action", "GETS", r"gets? (?P<pt>@pt=\S+)"),
    ("action", "GAINS", r"(?:gains?|has|have) (?P<kw>" + KWLIST + r")"),
    ("action", "CANT", rf"(?P<what>can't be regenerated|can't block|can't be blocked|can't attack)(?: (?:by )?(?P<obj>{OBJ}))?"),
    ("action", "NO_UNTAP", r"doesn't untap during (?:its controller 's|your) (?:next )?untap step"),
    ("action", "MAY_NOT_UNTAP", r"you may choose not to untap @self during your untap step"),
    ("action", "COSTS_MORE_PER_TARGET", r"@self costs (?P<cost>@mana=\S+) more to cast for each target beyond the first"),
    # last: a bare who (subject of the next action)
    ("who", "WHO", WHO),
]
COSTS = [("TAP", r"@tap"), ("UNTAP", r"@untap"), ("MANA", r"@mana=\S+"), ("SACRIFICE", rf"sacrifice (?P<obj>{OBJ})"),
         ("PAY_LIFE", r"pay @n=\S+ life"), ("DISCARD", r"discard a card"), ("EXILE", rf"exile (?P<obj>{OBJ}) from your graveyard")]

_END = r"(?= |$)"
BRICK_RX = [(role, name, re.compile("(?:" + p + ")" + _END)) for role, name, p in BRICKS]
EVENT_RX = [(name, re.compile("(?:" + p + ")$")) for name, p in EVENTS]
COST_RX = [(name, re.compile("(?:" + p + ")$")) for name, p in COSTS]
KEYWORD_LINE = re.compile(r"^@kw=\S+(?: (?:@n=\S+|@mana=\S+))?(?: , @kw=\S+(?: (?:@n=\S+|@mana=\S+))?)*$")
REPLACEMENT = re.compile(r"^if (?P<event>.+?) would (?P<would>.+?) , (?P<instead>.+?) instead$")


def pretty(s: str | None) -> str:
    if not s:
        return ""
    s = re.sub(r"@types=(\S+)", lambda m: {"sorcery": "sorceries"}.get(m.group(1), m.group(1) + "s"), s)
    s = re.sub(r"@(?:type|color|kw)=(\S+)", lambda m: m.group(1).replace("_", " "), s)
    s = re.sub(r"@sub=(\S+)", lambda m: m.group(1).capitalize(), s)
    s = re.sub(r"@noncolor=(\S+)|@nontype=(\S+)", lambda m: "non" + (m.group(1) or m.group(2)), s)
    s = re.sub(r"@(?:n|mana|pt)=(\S+)", r"\1", s)
    return s.replace("@self", "SELF").replace("@tap", "{T}").replace(" 's", "'s").replace(" ,", ",")


# --- reading ----------------------------------------------------------------------
def bricks_of(text: str) -> list[tuple[str, str, dict, str]]:
    """Cut a sentence into (role, name, slots, text) bricks, longest first; unknown words kept as 'unread'."""
    toks = text.split()
    out, i, unread = [], 0, []
    while i < len(toks):
        rest = " ".join(toks[i:])
        best = None
        for role, name, rx in BRICK_RX:
            m = rx.match(rest)
            if m and m.end() > 0:
                n = len(rest[: m.end()].split())
                if best is None or n > best[0]:
                    best = (n, role, name, m)
        if best is None:
            if toks[i] != ",":
                unread.append(toks[i])
            i += 1
            continue
        if unread:
            out.append(("unread", "?", {}, " ".join(unread)))
            unread = []
        n, role, name, m = best
        out.append((role, name, {k: v for k, v in m.groupdict().items() if v}, " ".join(toks[i:i + n])))
        i += n
    if unread:
        out.append(("unread", "?", {}, " ".join(unread)))
    return out


class Context:
    def __init__(self, event_actor=None, event_obj=None):
        self.event_actor, self.last_obj, self.last_may = event_actor, event_obj, None

    def resolve(self, who: str | None) -> str | None:
        if who in ("that player", "the player", "they") and self.event_actor:
            return f"{who} = {self.event_actor} from the trigger"
        if who in ("they", "them", "it", "of them", "those tokens") and self.last_obj:
            return f"{who} = {self.last_obj}"
        if who == "its controller" and self.last_obj:
            return f"controller of {self.last_obj}"
        return who


def read_effect(sentences: list[str], ctx: Context) -> tuple[list[dict], list[str]]:
    clauses, unread = [], []
    for sentence in sentences:
        clause = {"steps": []}
        who = may = None
        dangling: str | None = None
        pending: list[str] = []
        last = None
        for role, name, slots, text in bricks_of(sentence):
            if role == "unread":
                unread.append(pretty(text))
                clause.setdefault("unread", []).append(pretty(text))
            elif role == "cond":
                if name == "DID":
                    done = slots["neg"] in ("do", "does", "did")
                    clause["if"] = f"{'done' if done else 'NOT done'}: the 'may' before ({ctx.last_may or '?'})"
                else:
                    clause["if"] = f"you control {pretty(slots.get('obj'))}"
            elif role == "foreach":
                clause["for_each"] = ctx.resolve("of them") if slots.get("them") else pretty(slots.get("obj"))
            elif role == "may":
                may = ctx.resolve(pretty(slots.get("who"))) or who or "you"
                who = may
                dangling = None
            elif role == "who":
                if dangling:
                    unread.append(dangling)
                    clause.setdefault("unread", []).append(dangling)
                dangling = pretty(text)
                who = ctx.resolve(pretty(text))
                if who == pretty(text) and text not in ("you", "they", "it", "that player", "the player", "its controller"):
                    ctx.last_obj = who
            elif role == "seq":
                continue
            elif role == "action":
                dangling = None
                step = {"do": name, "who": who or "you"}
                if may:
                    step["may"] = may
                    ctx.last_may = f"{may} may {name.lower()}"
                    may = None
                for k, v in slots.items():
                    step[k] = {"a": "1", "an": "1", "a token": "1"}.get(v, pretty(v).strip())
                if name in ("TOKEN", "COPY_TOKEN"):
                    ctx.last_obj = "the token(s) just created"
                elif "obj" in slots and slots["obj"] not in ("it", "them", "@n=1", "the other", "those tokens"):
                    ctx.last_obj = pretty(slots["obj"])
                elif slots.get("obj") in ("it", "them", "those tokens"):
                    step["obj"] = ctx.resolve(slots["obj"])
                if pending:
                    step["mods"] = pending
                    pending = []
                clause["steps"].append(step)
                last = step
            else:  # modifiers: duration, delayed, exception, amount, unless
                mod = f"{name}" + (f"({', '.join(pretty(v) if k != 'who' else ctx.resolve(pretty(v)) for k, v in slots.items())})" if slots else "")
                if last is None:
                    pending.append(mod)
                else:
                    last.setdefault("mods", []).append(mod)
        if dangling:
            pending.append(dangling)
        if may:
            pending.append(f"{may} may ...")
        if pending:
            clause.setdefault("unread", []).extend(pending)
            unread.extend(pending)
        clauses.append(clause)
    return clauses, unread


def read_ability(text: str, name: str, permanent: bool = True) -> dict:
    s, quotes = normalise(text, name)
    s = re.sub(r"^[a-z' -]+ — (?!.*@kw)", "", s)  # an ability word ("Strive —") has no rules meaning
    sentences = [x.strip(" ,") for x in s.split(" . ") if x.strip(" .,")]
    sentences = [x.rstrip(" .") for x in sentences]
    reading: dict = {"text": text}
    if not sentences:
        return {**reading, "kind": "EMPTY", "unread": []}
    first = sentences[0]
    if KEYWORD_LINE.match(first) and len(sentences) == 1:
        return {**reading, "kind": "KEYWORDS", "keywords": pretty(first), "unread": []}
    m = REPLACEMENT.match(first)
    if m:
        clauses, unread = read_effect([m.group("instead")] + sentences[1:], Context())
        return {**reading, "kind": "REPLACEMENT", "placeholder": f"would-event: if {pretty(m.group('event'))} would {pretty(m.group('would'))}",
                "effect": clauses, "unread": unread}
    if " : " in first:
        cost, effect = first.split(" : ", 1)
        costs, unread = [], []
        for part in cost.split(" , "):
            for cname, rx in COST_RX:
                cm = rx.match(part)
                if cm:
                    costs.append(cname + (f"({pretty(cm.group(0))})" if cname in ("MANA", "SACRIFICE", "PAY_LIFE", "EXILE") else ""))
                    break
            else:
                unread.append(pretty(part))
        clauses, u2 = read_effect([effect] + sentences[1:], Context())
        return {**reading, "kind": "ACTIVATED", "cost": costs, "effect": clauses, "unread": unread + u2}
    for fname, frx in FRAMES:
        if re.match(frx + r" ", first):
            body = first[len(re.match(frx, first).group(0)):].strip()
            event_text, _, rest = body.partition(" , ")
            event, ctx = None, Context()
            for ename, erx in EVENT_RX:
                em = erx.match(event_text)
                if em:
                    slots = {k: pretty(v) for k, v in em.groupdict().items() if v}
                    event = {"event": ename, **slots}
                    ctx = Context(slots.get("actor"), slots.get("obj"))
                    break
            unread = [] if event else [f"event: {pretty(event_text)}"]
            clauses, u2 = read_effect([rest] + sentences[1:] if rest else sentences[1:], ctx)
            return {**reading, "kind": "TRIGGERED", "frame": fname, "when": event or {"event": "?"}, "effect": clauses,
                    "unread": unread + u2, "quotes": [read_ability(q, name) for q in quotes]}
    clauses, unread = read_effect(sentences, Context())
    return {**reading, "kind": "STATIC" if permanent else "SPELL", "effect": clauses, "unread": unread,
            "quotes": [read_ability(q, name) for q in quotes]}


def status(r: dict) -> str:
    """read: every word in a brick and attached; placeholder: all in bricks but a role has no rule yet; unread: words left over."""
    if r["unread"] or any(not c["steps"] for c in r.get("effect", []) if r["kind"] in ("STATIC", "SPELL", "TRIGGERED", "ACTIVATED")):
        return "unread"
    if r.get("placeholder") or any(status(q) != "read" for q in r.get("quotes", [])):
        return "placeholder"
    return "read"


def render(r: dict, indent: str = "  ") -> str:
    def step(s):
        args = [s["who"]] + [f"{k}={v}" for k, v in s.items() if k not in ("do", "who", "may", "mods")]
        out = f"{s['do']}({', '.join(args)})"
        if "may" in s:
            out = f"MAY[{s['may']} chooses] {out}"
        if s.get("mods"):
            out += " + " + " + ".join(s["mods"])
        return out

    lines = []
    head = r["kind"]
    if r["kind"] == "KEYWORDS":
        return f"{indent}KEYWORDS: {r['keywords']}"
    if r["kind"] == "ACTIVATED":
        head += f"  cost: {', '.join(r['cost']) or '?'}"
    if r["kind"] == "TRIGGERED":
        ev = r["when"]
        head += f"  {r['frame']}: {ev['event']}(" + ", ".join(f"{k}={v}" for k, v in ev.items() if k != "event") + ")"
    if r.get("placeholder"):
        head += f"  [placeholder: {r['placeholder']}]"
    lines.append(indent + head)
    for c in r.get("effect", []):
        pre = ""
        if c.get("if"):
            pre += f"IF {c['if']}: "
        if c.get("for_each"):
            pre += f"FOR EACH {c['for_each']}: "
        body = " ; ".join(step(s) for s in c["steps"])
        lines.append(f"{indent}  {pre}{body}" + (f"   <unread: {' | '.join(c['unread'])}>" if c.get("unread") else ""))
    if r["kind"] in ("ACTIVATED", "TRIGGERED") and r["unread"] and not any(c.get("unread") for c in r.get("effect", [])):
        lines.append(f"{indent}  <unread: {' | '.join(r['unread'])}>")
    for q in r.get("quotes", []):
        lines.append(f"{indent}  quoted ability:")
        lines.append(render(q, indent + "    "))
    return "\n".join(lines)

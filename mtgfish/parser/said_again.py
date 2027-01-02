"""Sentences that say of more what the line has just said: "The same is true
for creature spells you control and creature cards you own that aren't on the
battlefield", "The same is true for flying, deathtouch, double strike, ...",
and "This effect doesn't remove this Aura".

Everything here is handed a reader of whole lines (``read``) and gives back
the abilities, or None, with nothing recorded, when the line isn't one of
these or some part of it doesn't read and work.
"""

from __future__ import annotations

import re
from dataclasses import replace

from ..rules.kernel.enums import Zone
from ..rules.kernel.query import ObjectFilter
from .nouns import parse_object_filter
from .tokens import Stream

_SAME = re.compile(r"(?P<first>.+?\.) The same is true for (?P<rest>[^.\"]+)\.", re.DOTALL)
#: "All cards that aren't on the battlefield, spells, and permanents are ..." (Painter's Servant).
_EVERYWHERE = re.compile(r"All cards that aren't on the battlefield, spells, and permanents (?P<are>are [^.\"]+\.)")
_ELSEWHERE = re.compile(r"(?P<spells>(?:\w+ )?spells(?: you control)?) and (?P<cards>(?:\w+ )*cards(?: you own)?) that aren't on the battlefield")
_AWAY = frozenset({Zone.LIBRARY, Zone.HAND, Zone.GRAVEYARD, Zone.EXILE, Zone.COMMAND})

_LEAVES = re.compile(r"(?P<first>.+) This effect doesn't remove (?P<what>[^.\"]+)\.", re.DOTALL)

#: Keywords a card is asked for, and given, by name alone. Not protection or
#: landwalk, whose quality would have to be the same one.
_KEYWORDS = (
    "deathtouch", "double strike", "fear", "first strike", "flying", "haste", "hexproof", "indestructible",
    "lifelink", "menace", "reach", "shroud", "skulk", "trample", "vigilance",
)


#: "If you have fewer than seven cards in hand, draw cards equal to the
#: difference": the two numbers just compared, the greater less the smaller.
_DIFFERENCES = (
    (
        re.compile(r"(?P<asked>\bif you have fewer than (?P<n>\w+) cards in hand, [^.\"]*\bequal to )the difference\b", re.IGNORECASE),
        r"\g<asked>\g<n> minus the number of cards in your hand",
    ),
    (
        re.compile(r"(?P<asked>\bif (?:that player|target opponent) has more cards in hand than you, [^.\"]*\bequal to )the difference\b", re.IGNORECASE),
        r"\g<asked>the number of cards in that player's hand minus the number of cards in your hand",
    ),
    (
        re.compile(r"(?P<asked>\bif they control fewer (?P<what>\w+) than you, [^.\"]*\bequal to )the difference\b", re.IGNORECASE),
        r"\g<asked>the number of \g<what> you control minus the number of \g<what> they control",
    ),
    # Where the amount is nothing when the question's answer is no, the question is the amount.
    (
        re.compile(r"\bif the (?:discovered|exiled) card's mana value is less than (?P<n>\d+), (?P<do>[^.\"]*\bequal to )the difference\b", re.IGNORECASE),
        r"if that card's mana value is less than \g<n>, \g<do>\g<n> minus that card's mana value",
    ),
    (
        re.compile(r"(?P<asked>\bif target player has fewer than (?P<n>\w+) poison counters, [^.\"]*\bequal to )the difference\b", re.IGNORECASE),
        r"\g<asked>\g<n> minus the number of poison counters that player has",
    ),
    (
        re.compile(r"(?P<asked>\bif the amount of mana spent to cast it was less than its mana value, [^.\"]*\bequal to )the difference\b", re.IGNORECASE),
        r"\g<asked>its mana value minus the amount of mana spent to cast it",
    ),
    (
        re.compile(r"(?P<asked>\bwith power greater than that creature's base power, [^.\"]*\bequal to )the difference\b", re.IGNORECASE),
        r"\g<asked>its power minus its base power",
    ),
    (
        re.compile(r"\bif it had power greater than this creature's power, (?P<do>[^.\"]*\bequal to )the difference\b", re.IGNORECASE),
        r"\g<do>that creature's power minus this creature's power",
    ),
    (
        re.compile(r"\bif that creature has greater power than this creature, (?P<do>[^.\"]*\bequal to )the difference\b", re.IGNORECASE),
        r"\g<do>that creature's power minus this creature's power",
    ),
    (
        re.compile(r"\bif that player lost less than (?P<n>\d+) life this turn, (?P<do>they lose life equal to )the difference\b", re.IGNORECASE),
        r"\g<do>\g<n> minus the life they lost this turn",
    ),
)


def _spelled_out(text: str, read):
    """A line with its "the difference" said as the subtraction it is."""
    for pattern, said in _DIFFERENCES:
        spelled = re.sub(r"(?<=\. )[a-z]", lambda m: m[0].upper(), pattern.sub(said, text))
        if spelled != text and "the difference" not in spelled:
            return read([spelled])
    return None


#: "{T}: Add one mana of any type that a land you control could produce. If this
#: creature has a +1/+1 counter on it, add three mana of that type instead."
_THAT_TYPE = re.compile(r"(?P<cost>[^:\"]+: )(?P<first>Add one mana of any type that [^.\"]+ could produce)\. (?P<if>If [^.\",]+, add )(?P<n>\w+) mana of that type instead\.")
#: "Choose a color of a permanent you control. Add one mana of that color."
_A_COLOUR_OF = re.compile(r"Choose a color of a (?P<what>permanent you control|card in your graveyard)\. Add one mana of that color\.")
_AMONG = {"permanent you control": "permanents you control", "card in your graveyard": "cards in your graveyard"}


def _of_that_type(said: re.Match, read):
    """The one type chosen whichever amount it is: the limit stands outside the question (CR 106.7)."""
    limited = read([f"{said['cost']}{said['first']}."])
    either = read([f"{said['cost']}Add one mana of any one color. {said['if']}{said['n']} mana of any one color instead."])
    if limited is None or either is None or len(limited) != 1 or len(either) != 1:
        return None
    limits = [e for e in limited[0].effects if e.rule == "mana-colour-limit"]
    if len(limits) != 1:
        return None
    return [replace(either[0], effects=(*either[0].effects, *limits))]


def said_again(text: str, read):
    """The abilities of a line that goes on to say the same of more."""
    that_type = _THAT_TYPE.fullmatch(text)
    if that_type is not None:
        return _of_that_type(that_type, read)
    if "Choose a color of a " in text:
        said = _A_COLOUR_OF.sub(lambda m: f"Add one mana of any color among {_AMONG[m['what']]}.", text)
        return None if said == text else read([said])
    if "the difference" in text:
        return _spelled_out(text, read)
    everywhere = _EVERYWHERE.fullmatch(text)
    if everywhere is not None:
        text = f"All permanents {everywhere['are']} The same is true for spells and cards that aren't on the battlefield."
    left = _LEAVES.fullmatch(text)
    if left is not None:
        return _left_attached(left["first"], left["what"], read)
    same = _SAME.fullmatch(text)
    if same is None:
        return None
    elsewhere = _ELSEWHERE.fullmatch(same["rest"])
    if elsewhere is not None:
        return _in_other_zones(same["first"], elsewhere, read)
    return _for_each_keyword(same["first"], same["rest"], read)


def _in_other_zones(first: str, said: re.Match, read):
    """A continuous effect on permanents, and on spells and cards elsewhere
    (CR 611.3a): one more of it for each, in the zones named."""
    abilities = read([first])
    if abilities is None or len(abilities) != 1:
        return None
    spells, cards = _whole_filter(said["spells"]), _whole_filter(said["cards"])
    if spells is None or cards is None or spells.zones != frozenset({Zone.STACK}):
        return None
    ability = abilities[0]
    if any(effect.targets is None or effect.is_targeted or effect.children for effect in ability.effects):
        return None
    more = [
        replace(effect, targets=where)
        for where in (spells, replace(cards, zones=_AWAY))
        for effect in ability.effects
    ]
    return [replace(ability, effects=(*ability.effects, *more))]


def _whole_filter(text: str) -> ObjectFilter | None:
    stream = Stream.of(text)
    spec = parse_object_filter(stream)
    return spec if spec is not None and stream.done else None


def _for_each_keyword(first: str, rest: str, read):
    """The sentence said once for each keyword: none of them looks at what
    another gives, so one after the other is all at the same time."""
    names = [name for name in re.split(r", and |, | and ", rest) if name]
    said = [name for name in _KEYWORDS if re.search(rf"\b{name}\b", first)]
    if len(said) != 1 or not names or any(name not in _KEYWORDS for name in names):
        return None
    head, body = "", first
    trigger = re.match(r"(?:At|When|Whenever) [^,]+, ", first)
    if trigger is not None:
        head, body = trigger.group(0), first[trigger.end():]
    bodies = [body, *(re.sub(rf"\b{said[0]}\b", name, body) for name in names)]
    if trigger is None:
        return read(bodies)
    return read([head + " ".join([bodies[0], *(one[:1].upper() + one[1:] for one in bodies[1:])])])


def _left_attached(first: str, what: str, read):
    """CR 702.16n: the protection just given leaves these attached."""
    what = what.removesuffix(" that are already attached to it")
    stays = ObjectFilter(source_only=True) if what.lower() == "this aura" else _whole_filter(what)
    abilities = read([first])
    if stays is None or abilities is None:
        return None

    def leaving(effect):
        given = tuple(
            replace(one, leaves_attached=stays) if getattr(one, "keyword", "") == "Protection" else one
            for one in effect.granted_abilities
        )
        return replace(effect, granted_abilities=given, children=tuple(leaving(child) for child in effect.children))

    out = [replace(ability, effects=tuple(leaving(effect) for effect in ability.effects)) for ability in abilities]
    return out if out != abilities else None


__all__ = ["said_again"]

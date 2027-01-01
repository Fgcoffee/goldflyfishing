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
)


def _spelled_out(text: str, read):
    """A line with its "the difference" said as the subtraction it is."""
    for pattern, said in _DIFFERENCES:
        spelled = pattern.sub(said, text)
        if spelled != text and "the difference" not in spelled:
            return read([spelled])
    return None


def said_again(text: str, read):
    """The abilities of a line that goes on to say the same of more."""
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

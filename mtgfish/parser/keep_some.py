"""Players choose what they keep and the rest goes: "each player chooses two
creatures they control, then sacrifices the rest", "choose up to one creature.
Destroy the rest", "each opponent chooses an artifact, a creature, and a land
from among the permanents they control, then sacrifices the rest" (CR 608.2c-d,
701.8a, 701.21a).

Read as one instruction: ``targets`` is what "the rest" is the rest of, and
each child names a choice made from it. Everyone chooses first, in turn order,
and then the rest goes all at once (CR 101.4).
"""

from __future__ import annotations

import re
from dataclasses import replace

from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.enums import CardType, Zone
from ..rules.kernel.query import ControllerRelation, ObjectFilter, PlayerFilter, PlayerScope, Value
from .tokens import WORD_NUMBERS, Stream

#: ``Effect.keywords``: what becomes of the rest, and whether each player
#: chooses only from what they control.
SACRIFICED, DESTROYED, THEIR_OWN = "sacrificed", "destroyed", "their own"

_N = r"(?:(?P<upto>up to )?(?P<n>an?|one|two|three|four|five|six|seven|eight|nine|ten)) "
_THEN = r",? (?:then|and) sacrifices? the rest(?=\.)"
_OTHERS = r" they control(?:" + _THEN + r"|(?P<destroyed>\. Destroy (?:the rest|all other (?P<again>[^.,]+?))(?=\.)))"

_PLAYERS = (
    re.compile(r"chooses? a permanent they control of each permanent type" + _THEN),
    re.compile(r"chooses? from among the (?P<pool>[^.,]+?) they control (?P<items>an? [^.]+?)" + _THEN),
    re.compile(r"chooses? (?P<items>an? [^.]+?) from among the (?P<pool>[^.,]+?) they control" + _THEN),
    re.compile(r"chooses? " + _N + r"(?P<pool>[^.,]+?)" + _OTHERS),
    re.compile(r"puts? an? (?P<counter>[a-z]+) counter on (?P<n>an?) (?P<pool>[^.,]+?) they control" + _THEN),
)
_ONE_FOR_ALL = re.compile(
    r"choose " + _N + r"(?P<pool>[^.,]+?)(?P<random> at random)?(?:\. Destroy|, then destroy) the rest(?=\.)", re.IGNORECASE
)
_PERMANENT_TYPES = (
    CardType.ARTIFACT, CardType.BATTLE, CardType.CREATURE, CardType.ENCHANTMENT, CardType.LAND, CardType.PLANESWALKER,
)


def _things(words: str) -> ObjectFilter | None:
    """What is being chosen from: permanents, said without whose."""
    from .bans import _things as whole

    found = whole(words)
    if found is None or found.zones != frozenset({Zone.BATTLEFIELD}) or found.controller is not ControllerRelation.ANY:
        return None
    return None if found.other_than_source or found.total_mana_value is not None or found.source_only else found


def _items(words: str) -> tuple[ObjectFilter, ...] | None:
    """"an artifact, a creature, an enchantment, and a planeswalker": one of each."""
    parts = re.split(r", and |, | and ", words)
    found = [_things(re.sub(r"^an? ", "", part)) if re.match(r"an? ", part) else None for part in parts]
    return None if len(found) < 2 or None in found else tuple(found)


def _choice(said: ObjectFilter, n: int = 1, up_to: bool = False, at_random: bool = False) -> Effect:
    return Effect(
        EffectKind.NOTHING, targets=replace(said, count=Value.of(n), up_to=up_to, at_random=at_random), text="kept",
    )


def _length(text: str) -> int:
    """How many tokens these words are."""
    stream = Stream.of(text)
    n = 0
    while not stream.done:
        stream.next()
        n += 1
    return n


def keep_some(stream: Stream) -> Effect | None:
    from .nouns import parse_player_filter

    mark = stream.mark()
    players, targeted = parse_player_filter(stream)
    rest = " ".join(t.text for t in stream.tokens[stream.mark() :]).strip()
    rest = re.sub(r" ([.,])", r"\1", rest)
    found = None
    if players is not None and players.scope is not PlayerScope.YOU:
        found = next((m for m in (p.match(rest) for p in _PLAYERS) if m is not None and m.group(0)), None)
        made = _theirs(found, players, targeted) if found is not None else None
    else:
        stream.reset(mark)
        found = _ONE_FOR_ALL.match(rest) if players is None else None
        made = _everyones(found) if found is not None else None
    if made is None:
        stream.reset(mark)
        return None
    for _ in range(_length(found.group(0))):
        stream.next()
    return made


def _theirs(said: re.Match, players: PlayerFilter, targeted: bool) -> Effect | None:
    groups = said.groupdict()
    pool = _things(groups["pool"]) if groups.get("pool") else ObjectFilter()
    if pool is None:
        return None
    if groups.get("items"):
        items = _items(groups["items"])
        if items is None:
            return None
        chosen = tuple(_choice(item) for item in items)
    elif groups.get("pool") is None:
        chosen = tuple(_choice(ObjectFilter(types_all=each)) for each in _PERMANENT_TYPES)
    else:
        chosen = (_choice(pool, WORD_NUMBERS[groups["n"]], bool(groups.get("upto"))),)
    if groups.get("again") and _things(groups["again"]) != pool:
        return None
    if not (pool.types_any | pool.types_all | pool.types_none) and groups.get("pool") not in (None, "permanents"):
        return None
    return Effect(
        EffectKind.KEEP_SOME, targets=pool, players=players, is_targeted=targeted, children=chosen,
        counter_type=groups.get("counter") or "",
        keywords=(DESTROYED if groups.get("destroyed") else SACRIFICED, THEIR_OWN),
        text="keep some; the rest goes",
    )


def _everyones(said: re.Match) -> Effect | None:
    pool = _things(said["pool"])
    if pool is None:
        return None
    return Effect(
        EffectKind.KEEP_SOME, targets=pool, players=PlayerFilter(PlayerScope.YOU),
        children=(_choice(pool, WORD_NUMBERS[said["n"].lower()], bool(said["upto"]), bool(said["random"])),),
        keywords=(DESTROYED,), text="keep some; the rest goes",
    )


__all__ = ["DESTROYED", "SACRIFICED", "THEIR_OWN", "keep_some"]

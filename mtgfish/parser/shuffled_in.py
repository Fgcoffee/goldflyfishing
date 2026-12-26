"""Shuffling things into a library (CR 701.24): "shuffle your hand and
graveyard into your library", "each player shuffles the cards from their hand
into their library", "target player shuffles up to three target cards from
their graveyard into their library", "shuffle target permanent into its
owner's library"."""

from __future__ import annotations

from dataclasses import replace

from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.enums import Zone
from ..rules.kernel.query import ControllerRelation, ObjectFilter, PlayerFilter, PlayerScope
from .nouns import parse_object_filter, parse_player_filter, parse_target
from .tokens import Stream

_YOU = PlayerFilter(PlayerScope.YOU)
_THAT_PLAYER = PlayerFilter(PlayerScope.THAT_PLAYER)
_SEVERAL = (PlayerScope.EACH_PLAYER, PlayerScope.EACH_OPPONENT)

_ZONES = {"hand": Zone.HAND, "graveyard": Zone.GRAVEYARD}

_INTO = (
    "into your library",
    "into their library",
    "into their libraries",
    "into its owner's library",
    "into their owner's library",
    "into their owners' libraries",
    "into their owners' library",
)


def shuffled_into_library(stream: Stream) -> Effect | None:
    mark = stream.mark()
    who, targeted = parse_player_filter(stream)
    if stream.accept("shuffle", "shuffles"):
        effect = _shuffled(stream, who or _YOU, targeted)
        if effect is not None:
            return effect
    stream.reset(mark)
    return None


def _shuffled(stream: Stream, who: PlayerFilter, targeted: bool) -> Effect | None:
    you = who.scope is PlayerScope.YOU
    this = _this_and(stream) if you else None
    whole = _whole_zones(stream)
    if whole is not None and this is not None:
        if not any(stream.accept_phrase(words) for words in _INTO):
            return None
        return Effect(EffectKind.SEQUENCE, children=(this, _into_library(whole, who)), text="shuffle this and those in")
    if whole is not None:
        if not any(stream.accept_phrase(words) for words in _INTO):
            return None
        if targeted:
            # The player is the target; their cards are found as it resolves.
            return _into_library(replace(whole, owner=ControllerRelation.ANY), who, is_targeted=True)
        return _into_library(whole, who)

    start = stream.pos
    spec, is_targeted = parse_target(stream)
    if spec is None or spec.includes_players:
        return None
    if this is not None and spec.zones == frozenset() and not is_targeted:
        return None
    said = {token.lower for token in stream.tokens[start : stream.pos]}
    if not any(stream.accept_phrase(words) for words in _INTO):
        return None
    if spec.source_only:
        # "Shuffle this card into your library from your graveyard."
        stream.accept_phrase("from your graveyard")
    theirs = "their" in said or spec.owner is ControllerRelation.SPECIFIC
    if you:
        moved = _into_library(spec, who, is_targeted=is_targeted)
        return moved if this is None else Effect(EffectKind.SEQUENCE, children=(this, moved), text="shuffle this and another in")
    if spec.controller is not ControllerRelation.ANY or spec.remembered or spec.source_only:
        return None
    if is_targeted:
        if not (targeted and theirs and spec.zones == frozenset({Zone.GRAVEYARD})):
            return None
        # CR 701.24d: with no card chosen the player shuffles all the same.
        return Effect(
            EffectKind.SEQUENCE,
            children=(
                Effect(EffectKind.NOTHING, players=who, is_targeted=True, text="choose target"),
                Effect(
                    EffectKind.MOVE_ZONE,
                    targets=replace(spec, owner=ControllerRelation.SPECIFIC),
                    zone=Zone.LIBRARY,
                    is_targeted=True,
                    text="put into their library",
                ),
                Effect(EffectKind.SHUFFLE, players=_THAT_PLAYER, text="shuffle"),
            ),
            text="shuffle target cards into their library",
        )
    if not theirs:
        return None
    own = replace(spec, owner=ControllerRelation.YOU)  # each one's own
    if not targeted:
        return _into_library(own, who)
    return Effect(
        EffectKind.SEQUENCE,
        children=(
            Effect(EffectKind.NOTHING, players=who, is_targeted=True, text="choose target"),
            _into_library(own, _THAT_PLAYER),
        ),
        text="shuffle cards of theirs into their library",
    )


def _into_library(spec: ObjectFilter, who: PlayerFilter, *, is_targeted: bool = False) -> Effect:
    return Effect(
        EffectKind.MOVE_ZONE,
        targets=spec,
        players=None if who.scope is PlayerScope.YOU else who,
        zone=Zone.LIBRARY,
        is_targeted=is_targeted,
        # CR 701.24a: shuffled in, not put on the bottom.
        keywords=("shuffle",),
        text="shuffle into library",
    )


def _this_and(stream: Stream) -> Effect | None:
    """"Shuffle this and ..." - what else is left to read."""
    mark = stream.mark()
    this = parse_object_filter(stream)
    if this is not None and this.source_only and stream.accept("and"):
        return _into_library(this, _YOU)
    stream.reset(mark)
    return None


def _whole_zones(stream: Stream) -> ObjectFilter | None:
    """"Your hand and graveyard", "the cards from their hand", "their hand,
    graveyard, and all permanents they own": everything there, as one set."""
    mark = stream.mark()
    zones: set[Zone] = set()
    while True:
        if stream.accept_phrase("all permanents you own") or stream.accept_phrase("all permanents they own"):
            zones.add(Zone.BATTLEFIELD)
        else:
            stream.accept_phrase("all cards from") or stream.accept_phrase("all the cards from") or stream.accept_phrase("the cards from")
            if not stream.accept("your", "their") and not zones:
                break
            zone = _ZONES.get(stream.peek().lower)
            if zone is None:
                break
            stream.next()
            zones.add(zone)
        if stream.at("into"):
            return ObjectFilter(zones=frozenset(zones), owner=ControllerRelation.YOU)
        comma = stream.accept(",")
        if not stream.accept("and") and not comma:
            break
    stream.reset(mark)
    return None

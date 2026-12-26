"""Exchanges (CR 701.12): control of two objects, life totals, a life total
and a creature's power or toughness, two of a player's zones."""

from __future__ import annotations

from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.enums import Zone
from ..rules.kernel.query import ControllerRelation, ObjectFilter, PlayerFilter, PlayerScope, Value, ValueKind
from .nouns import parse_player_filter, parse_target
from .tokens import Stream

_YOU = PlayerFilter(PlayerScope.YOU)
_ZONES = {"hand": Zone.HAND, "graveyard": Zone.GRAVEYARD, "library": Zone.LIBRARY}


def exchange(stream: Stream) -> Effect | None:
    mark = stream.mark()
    if stream.accept_phrase("two target players exchange life totals"):
        both = PlayerFilter(PlayerScope.TARGET_PLAYER, fewest=2, most=2)
        return Effect(EffectKind.EXCHANGE_LIFE, players=both, is_targeted=True, text="exchange life totals")
    if stream.accept_phrase("this ability still resolves if its target becomes illegal"):
        # Gilded Drake: an exception to CR 608.2b.
        return Effect(EffectKind.NOTHING, keywords=("resolves anyway",), text="still resolves")
    who, _ = parse_player_filter(stream)
    if stream.accept("exchange", "exchanges"):
        effect = (
            _life_totals(stream, who)
            or _control(stream, who)
            or (_life_with_size(stream) or _zones(stream) if who is None or who == _YOU else None)
        )
        if effect is not None:
            return effect
    stream.reset(mark)
    return None


def _life_totals(stream: Stream, who: PlayerFilter | None) -> Effect | None:
    """"Exchange life totals with target opponent" (CR 701.12c)."""
    mark = stream.mark()
    if not stream.accept_phrase("life totals"):
        return None
    if who in (None, _YOU) and stream.accept("with"):
        other, aimed = parse_player_filter(stream)
        if other is not None and other.is_single and other != _YOU:
            return Effect(
                EffectKind.EXCHANGE_LIFE, players=other, is_targeted=aimed, keywords=("with you",), text="exchange life totals"
            )
    stream.reset(mark)
    return None


def _life_with_size(stream: Stream) -> Effect | None:
    """"Exchange target opponent's life total with this creature's toughness"
    (CR 701.12g): the player gains or loses the difference, and what it was
    is the creature's base toughness from then on."""
    mark = stream.mark()
    for words, scope in (
        ("your", PlayerScope.YOU),
        ("target opponent's", PlayerScope.TARGET_OPPONENT),
        ("target player's", PlayerScope.TARGET_PLAYER),
    ):
        if stream.accept_phrase(words):
            break
    else:
        return None
    if stream.accept_phrase("life total with") and (stream.accept("its") or stream.accept_phrase("this creature's")):
        size = "toughness" if stream.accept("toughness") else "power" if stream.accept("power") else None
        if size is not None:
            return Effect(
                EffectKind.EXCHANGE_LIFE,
                players=PlayerFilter(scope),
                is_targeted=scope is not PlayerScope.YOU,
                keywords=(f"with its {size}",),
                text="exchange a life total",
            )
    stream.reset(mark)
    return None


def _zones(stream: Stream) -> Effect | None:
    """"Exchange your hand and graveyard." (CR 701.12f: an empty one too)"""
    mark = stream.mark()
    if stream.accept("your"):
        first = _ZONES.get(stream.next().lower) if not stream.done else None
        if first is not None and stream.accept("and"):
            stream.accept("your")
            second = _ZONES.get(stream.next().lower) if not stream.done else None
            if second is not None and second is not first:
                return Effect(EffectKind.EXCHANGE_ZONES, players=_YOU, from_zone=first, zone=second, text="exchange two zones")
    stream.reset(mark)
    return None


def _control(stream: Stream, who: PlayerFilter | None) -> Effect | None:
    """"Exchange control of two target creatures", "exchange control of this
    creature and target creature an opponent controls" (CR 701.12b)."""
    if who not in (None, _YOU):
        return None
    mark = stream.mark()
    if not stream.accept_phrase("control of"):
        return None
    two = Value.of(2)
    if stream.accept_phrase("those permanents") or stream.accept_phrase("those creatures"):
        return Effect(EffectKind.EXCHANGE_CONTROL, targets=ObjectFilter(remembered=True), text="exchange control")
    first, aimed = parse_target(stream)
    if first is None or first.includes_players:
        stream.reset(mark)
        return None
    if first.count == two and not first.up_to:
        if aimed:
            return Effect(EffectKind.EXCHANGE_CONTROL, targets=first, is_targeted=True, text="exchange control")
        stream.reset(mark)
        return None
    if stream.accept("and"):
        another = stream.at("another")
        second, aimed_too = parse_target(stream)
        if second is not None and not second.includes_players and _one(first) and _one(second) and (aimed or first.source_only or first.remembered):
            return Effect(
                EffectKind.EXCHANGE_CONTROL,
                children=(_named(first, aimed), _named(second, aimed_too, another=another and aimed and aimed_too)),
                text="exchange control",
            )
    stream.reset(mark)
    return None


def _one(spec: ObjectFilter) -> bool:
    return spec.count in (None, Value.of(1)) and not spec.together and spec.controller is not ControllerRelation.SPECIFIC


def _named(spec: ObjectFilter, targeted: bool, *, another: bool = False) -> Effect:
    return Effect(EffectKind.NOTHING, targets=spec, is_targeted=targeted, distinct_from_earlier_targets=another, text="exchange this")


def double_life(stream: Stream) -> Effect | None:
    """"Double target player's life total" (CR 701.10d): they gain that much."""
    mark = stream.mark()
    if stream.accept("double"):
        for words, scope in (
            ("your", PlayerScope.YOU),
            ("target player's", PlayerScope.TARGET_PLAYER),
            ("target opponent's", PlayerScope.TARGET_OPPONENT),
            ("its controller's", PlayerScope.CONTROLLER_OF),
        ):
            if stream.accept_phrase(words) and stream.accept_phrase("life total"):
                whose = PlayerFilter(scope)
                theirs = whose if scope is PlayerScope.YOU else PlayerFilter(PlayerScope.THAT_PLAYER)
                return Effect(
                    EffectKind.GAIN_LIFE,
                    players=whose,
                    is_targeted=scope in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT),
                    amount=Value(kind=ValueKind.LIFE_TOTAL, players=theirs),
                    text="double a life total",
                )
    stream.reset(mark)
    return None

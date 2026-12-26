"""Amounts that are part or a multiple of another: "half their life, rounded
up", "half X cards", "twice the number of nonbasic lands that player
controls", "three times X" (CR 107.1a, 107.3)."""

from __future__ import annotations

from ..rules.kernel.enums import Zone
from ..rules.kernel.query import ControllerRelation, ObjectFilter, PlayerFilter, PlayerScope, Value, ValueKind
from .tokens import Stream

_YOU = PlayerFilter(PlayerScope.YOU)
_THEM = PlayerFilter(PlayerScope.REFERRED_PLAYER)

#: Whose: "your", or "their" - each player told to do it, or the one named before.
_WHOSE = (("your", _YOU, ControllerRelation.YOU), ("their", _THEM, ControllerRelation.SPECIFIC), ("that player's", _THEM, ControllerRelation.SPECIFIC))

HALVES = (ValueKind.HALF_ROUNDED_UP, ValueKind.HALF_ROUNDED_DOWN)


def scaled_amount(stream: Stream) -> Value | None:
    """"Half ...", "twice ...", "three times ..." at the cursor."""
    mark = stream.mark()
    if stream.accept("half"):
        way = _rounding_ahead(stream)
        whole = _whole(stream) if way is not None else None
        if whole is not None:
            accept_rounding(stream)
            return Value(kind=way, operands=(whole,))
    else:
        times = 2 if stream.accept("twice") else 3 if stream.accept_phrase("three times") else 0
        value = _whole(stream) if times else None
        if value is not None:
            return Value(kind=ValueKind.PRODUCT, operands=(Value.of(times), value))
    stream.reset(mark)
    return None


def accept_rounding(stream: Stream) -> bool:
    """", rounded up" - said once the direction has been read."""
    mark = stream.mark()
    stream.skip_punct(",")
    if stream.accept_phrase("rounded up") or stream.accept_phrase("rounded down"):
        return True
    stream.reset(mark)
    return False


def rounding_tail(stream: Stream, effect) -> object | None:
    """What says how a half already read is rounded, after the instruction:
    "draw half X cards, *rounded down*", "... half their life. *Round up each
    time.*" (``scaled_amount`` looked ahead to it)."""
    if not _has_half(effect):
        return None
    mark = stream.mark()
    if accept_rounding(stream):
        return effect
    stream.skip_punct(",", ".")
    if stream.accept_phrase("round up each time") or stream.accept_phrase("round down each time"):
        return effect
    stream.reset(mark)
    return None


def _has_half(node) -> bool:
    from dataclasses import fields, is_dataclass

    if isinstance(node, Value) and node.kind in HALVES:
        return True
    if isinstance(node, tuple):
        return any(map(_has_half, node))
    if not is_dataclass(node) or isinstance(node, type):
        return False
    return any(_has_half(getattr(node, f.name)) for f in fields(node))


def _rounding_ahead(stream: Stream) -> ValueKind | None:
    """How the half at the cursor is rounded: the first "rounded up" of its
    sentence, or the "Round up each time" after it. A half that doesn't say
    isn't read."""
    words = [token.lower for token in stream.tokens[stream.pos :]]
    end = words.index(".") if "." in words else len(words)
    for i, word in enumerate(words[: end - 1]):
        if word == "rounded" and words[i + 1] in ("up", "down"):
            return HALVES[words[i + 1] == "down"]
    for i in range(end, len(words) - 3):
        if words[i] == "round" and words[i + 2 : i + 4] == ["each", "time"] and words[i + 1] in ("up", "down"):
            return HALVES[words[i + 1] == "down"]
    return None


def _whole(stream: Stream) -> Value | None:
    """What there is half or twice of."""
    from .nouns import parse_value

    mark = stream.mark()
    for words, whose, relation in _WHOSE:
        if stream.accept_phrase(words):
            if stream.accept("life"):
                stream.accept("total")
                return Value(kind=ValueKind.LIFE_TOTAL, players=whose)
            if stream.accept("library"):
                return Value(kind=ValueKind.COUNT, filter=ObjectFilter(zones=frozenset({Zone.LIBRARY}), owner=relation))
            stream.reset(mark)
    for words, whose in (("the cards in your hand", _YOU), ("the cards in their hand", _THEM)):
        if stream.accept_phrase(words):
            return Value(kind=ValueKind.CARDS_IN_HAND, players=whose)
    value = parse_value(stream)
    if value is None or value.is_constant:
        stream.reset(mark)
        return None
    return value


def half_of_a_library(stream: Stream) -> Value | None:
    """"(Exiles the top) half of their library, rounded up"."""
    mark = stream.mark()
    if stream.accept_phrase("half of"):
        way = _rounding_ahead(stream)
        for words, _, relation in _WHOSE:
            if way is not None and stream.accept_phrase(words) and stream.accept("library"):
                accept_rounding(stream)
                return Value(kind=way, operands=(Value(kind=ValueKind.COUNT, filter=ObjectFilter(zones=frozenset({Zone.LIBRARY}), owner=relation)),))
    stream.reset(mark)
    return None


def half_of_theirs(stream: Stream):
    """"Half the creatures they control, rounded up" as what is sacrificed or
    returned: the things, as many of them as that is."""
    from dataclasses import replace

    from .nouns import parse_object_filter

    mark = stream.mark()
    if stream.accept("half"):
        way = _rounding_ahead(stream)
        spec = parse_object_filter(stream) if way is not None and stream.accept("the") else None
        if spec is not None and spec.count is None and not spec.includes_players and not spec.remembered:
            choice = stream.mark()
            if not stream.accept_phrase("of their choice"):
                stream.reset(choice)
            accept_rounding(stream)
            return replace(spec, count=Value(kind=way, operands=(Value(kind=ValueKind.COUNT, filter=spec),)))
    stream.reset(mark)
    return None

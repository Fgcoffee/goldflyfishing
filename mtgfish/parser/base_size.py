"""Base power and toughness (CR 208.4b, 613.4b): what has which, and what sets it.

    creatures you control *with base power and toughness 1/1*
    a creature you control *with power greater than its base power*
    Creatures you control *have base power and toughness each equal to* ...
    This creature's *base power becomes equal to* the number of ...
    You may have *the base power and toughness of* target Human *become
    equal to this creature's power and toughness* until end of turn.
"""

from __future__ import annotations

from dataclasses import replace

from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.query import Comparison, NumericConstraint, ObjectFilter, PlayerFilter, Value, ValueKind
from .tokens import Stream, TokenKind

_UNCHANGED = Value(kind=ValueKind.UNCHANGED)
_ITS_BASE_POWER = Value(kind=ValueKind.BASE_POWER, of_affected=True)


# -- of what ---------------------------------------------------------------------------------


def with_base_size(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """"with base power 1", "with base power or toughness 1 or less", "with base
    power and toughness 2/2", "with power greater than its base power"."""
    from .nouns import parse_comparison

    if stream.accept_phrase("with power greater than"):
        for its in ("its base power", "their base power", "that creature's base power"):
            if stream.accept_phrase(its):
                return None if spec.power is not None else replace(spec, power=NumericConstraint(Comparison.GT, _ITS_BASE_POWER))
        return None
    if not stream.accept_phrase("with base"):
        return None
    if spec.base_power is not None or spec.base_toughness is not None:
        return None
    if stream.accept_phrase("power and toughness"):
        size = _written(stream)
        if size is None:
            return None
        return replace(spec, base_power=NumericConstraint(Comparison.EQ, size[0]), base_toughness=NumericConstraint(Comparison.EQ, size[1]))
    either = stream.accept_phrase("power or toughness")
    what = "power" if either or stream.accept("power") else "toughness" if stream.accept("toughness") else None
    bound = None if what is None else parse_comparison(stream)
    if bound is None:
        return None
    if either:
        nowhere: frozenset = frozenset()
        return None if spec.any_of else replace(
            spec, any_of=(ObjectFilter(base_power=bound, zones=nowhere), ObjectFilter(base_toughness=bound, zones=nowhere))
        )
    return replace(spec, base_power=bound) if what == "power" else replace(spec, base_toughness=bound)


def _written(stream: Stream) -> tuple[Value, Value] | None:
    """"4/4", "X/X"."""
    from . import clauses

    token = stream.peek()
    if token.kind is not TokenKind.PT or token.text[:1] in "+-":
        return None
    stream.next()
    left, _, right = token.text.partition("/")
    return clauses._pt_value(left), clauses._pt_value(right)


# -- what sets it ------------------------------------------------------------------------------


def _which(stream: Stream) -> str | None:
    """"base power and [base] toughness", "base power", "base toughness"."""
    for said in ("base power and toughness", "base power and base toughness"):
        if stream.accept_phrase(said):
            return "both"
    return "power" if stream.accept_phrase("base power") else "toughness" if stream.accept_phrase("base toughness") else None


def _of_it(stream: Stream, which: str) -> tuple[Value, Value] | None:
    """What it is set to: ``(power, toughness)``, the one not said unchanged."""
    from .nouns import parse_value

    def only(value: Value) -> tuple[Value, Value]:
        return (value, _UNCHANGED) if which == "power" else (_UNCHANGED, value)

    if which == "both":
        size = _written(stream)
        if size is not None:
            return size
    stream.accept("each")
    if not stream.accept_phrase("equal to"):
        value = None if which == "both" else parse_value(stream)
        return None if value is None or value.kind not in (ValueKind.CONSTANT, ValueKind.X) else only(value)
    value = parse_value(stream)
    if value is None:
        return None
    if which != "both":
        return only(value)
    if value.kind is ValueKind.POWER and stream.accept_phrase("and toughness"):
        return value, replace(value, kind=ValueKind.TOUGHNESS)
    return value, value


def size_after_has(stream: Stream) -> tuple[Value, Value] | None:
    """After "has" or "with": "base power and toughness each equal to ..."."""
    mark = stream.mark()
    which = _which(stream)
    found = None if which is None else _of_it(stream, which)
    return found if found is not None else stream.reset(mark)


def base_size_becomes(stream: Stream) -> Effect | None:
    """"[You may have] this creature's base power and toughness become 4/2
    [until end of turn]", "... the base power and toughness of target Human
    you control become equal to this creature's power and toughness"."""
    from . import clauses

    may = stream.accept_phrase("you may have")
    if stream.accept("the"):
        which = _which(stream)
        if which is None or not stream.accept("of"):
            return None
        found = clauses.parse_target(stream)
    else:
        found = _whose(stream)
        which = None if found is None else _which(stream)
    if which is None or found is None or found[0] is None or not stream.accept("become", "becomes"):
        return None
    targets, targeted = found
    size = _of_it(stream, which)
    if size is None:
        return None
    setting = Effect(
        EffectKind.SET_PT, targets=targets, amount=size[0], amount2=size[1], duration=clauses._duration(stream),
        is_targeted=targeted, text="base power and toughness become",
    )
    if not may:
        return setting
    return Effect(EffectKind.OPTIONAL, players=PlayerFilter(), children=(setting,), text="you may have its base size change")


def _whose(stream: Stream):
    """"this creature's", "its", "that creature's", "target creature's", up to "base"."""
    from . import clauses

    start = stream.mark()
    at = next((i for i in range(start, min(start + 12, len(stream.tokens))) if stream.tokens[i].lower == "base"), None)
    if at is None or at == start:
        return None
    if at == start + 1 and stream.at("its", "their"):
        stream.reset(at)
        return ObjectFilter(remembered=True), False
    last = stream.tokens[at - 1]
    if not last.text.endswith("'s"):
        return None
    sub = Stream([*stream.tokens[start : at - 1], replace(last, text=last.text[:-2])])
    found = clauses.parse_target(sub)
    if found[0] is None or not sub.done:
        return None
    stream.reset(at)
    return found




def difference_between(stream: Stream) -> Value | None:
    """"[the difference between] that creature's power and its toughness", "its
    power and toughness": the greater less the smaller."""
    from .nouns import parse_value

    first = parse_value(stream)
    if first is None or not stream.accept("and"):
        return None
    if first.kind is ValueKind.POWER and stream.at("toughness", "its"):
        stream.accept("its")
        second = replace(first, kind=ValueKind.TOUGHNESS) if stream.accept("toughness") else None
    else:
        second = parse_value(stream)
    if second is None:
        return None
    return Value(
        kind=ValueKind.DIFFERENCE,
        operands=(Value(kind=ValueKind.MAXIMUM, operands=(first, second)), Value(kind=ValueKind.MINIMUM, operands=(first, second))),
    )

"""What was paid for a spell (CR 601.2h, 400.7d): "the amount of mana spent to
cast it", "if at least three red mana was spent to cast this spell", "for each
mana from a Treasure spent to cast it", "the number of colors of mana spent to
cast this spell"."""

from __future__ import annotations

from ..rules.kernel.enums import Color
from ..rules.kernel.query import Comparison, Condition, ConditionKind, NumericConstraint, ObjectFilter, Value, ValueKind
from .tokens import Stream

_COLORS = {"white": Color.WHITE, "blue": Color.BLUE, "black": Color.BLACK, "red": Color.RED, "green": Color.GREEN}
#: What a source of mana is said to be; ``Value.counter_type`` is "from <this>".
_SOURCES = {
    "treasure": "treasure", "treasures": "treasure", "artifact": "artifact", "artifacts": "artifact",
    "creature": "creature", "creatures": "creature", "cave": "cave", "caves": "cave", "desert": "desert", "deserts": "desert",
}
#: Which spell: the source of the ability, the one the pronoun names, or the one spoken of.
_ITSELF, _IT, _THAT = "itself", "it", "that"


def _spell(stream: Stream) -> str | None:
    for words, which in (
        ("this spell", _ITSELF), ("this creature", _ITSELF), ("this", _ITSELF),
        ("it", _IT), ("them", _IT), ("that spell", _THAT), ("that creature", _THAT),
    ):
        if stream.accept_phrase(words):
            return which
    return None


def _from(stream: Stream) -> str | None:
    """"from a Treasure", "from creatures", "from an artifact source"; "" where nothing is said."""
    if not stream.accept("from"):
        return ""
    stream.accept("a", "an")
    source = _SOURCES.get(stream.peek().lower) if not stream.done else None
    if source is None:
        return None
    stream.next()
    stream.accept("source", "sources")
    return f"from {source}"


def _of(which: str, **asked) -> Value:
    kind = asked.pop("kind", ValueKind.MANA_SPENT)
    if which == _THAT:
        # "Creatures you control get +1/+0 for each color of mana spent to
        # cast that spell" (Magmablood Archaic): the spell, not each creature.
        return Value(kind=kind, filter=ObjectFilter(remembered=True), **asked)
    return Value(kind=kind, of_affected=which != _ITSELF, **asked)


def spent_for_each(stream: Stream) -> Value | None:
    """After "for each" or "the number of": "mana from a Treasure spent to
    cast it", "mana spent to cast it", "color of mana spent to cast this spell"."""
    mark = stream.mark()
    if stream.accept("color", "colors") and stream.accept_phrase("of mana spent to cast"):
        which = _spell(stream)
        if which is not None:
            return _of(which, kind=ValueKind.COLORS_OF_MANA_SPENT)
    stream.reset(mark)
    if stream.accept("mana"):
        source = _from(stream)
        if source is not None and (stream.accept_phrase("that was spent to cast") or stream.accept_phrase("spent to cast")):
            which = _spell(stream)
            if which is not None:
                return _of(which, counter_type=source)
    stream.reset(mark)
    return None


def spent_condition(stream: Stream) -> Condition | None:
    """"Mana from a Treasure was spent to cast it", "at least three black mana
    was spent to cast this spell", "five or more mana was spent to cast that
    spell", "no colored mana was spent to cast it", "two or more colors of mana
    were spent to cast it", "the amount of mana spent to cast it was less than
    its mana value"."""
    mark = stream.mark()
    found = _so_much(stream) or _compared(stream)
    if found is None:
        stream.reset(mark)
    return found


def _asked(which: str, value: Value, constraint: NumericConstraint, text: str) -> Condition:
    # "It" is settled like every other question about a cast (``compile._bind_cast``).
    return Condition(
        kind=ConditionKind.MANA_WAS_SPENT,
        value=value,
        constraint=constraint,
        filter=ObjectFilter(remembered=True) if which is _THAT else None,
        text=text,
    )


_SYMBOLS = {"{W}": Color.WHITE, "{U}": Color.BLUE, "{B}": Color.BLACK, "{R}": Color.RED, "{G}": Color.GREEN}


def _so_much(stream: Stream) -> Condition | None:
    comparison, number = Comparison.GE, 1
    quality = {"{C}": "colorless", "{S}": "from snow"}.get(stream.peek().text)  # CR 107.4c, 107.4h
    if quality is not None:
        stream.next()
        negated = stream.accept_phrase("wasn't spent to cast")
        which = _spell(stream) if negated or stream.accept_phrase("was spent to cast") else None
        constraint = NumericConstraint(Comparison.EQ, Value.of(0)) if negated else NumericConstraint(Comparison.GE, Value.of(1))
        return None if which is None else _asked(which, Value(kind=ValueKind.MANA_SPENT, counter_type=quality), constraint, "that mana was spent to cast it")
    symbol = _SYMBOLS.get(stream.peek().text)
    if symbol is not None:
        # "{G} was spent to cast it" (CR 106.6: one mana of that colour)
        mark = stream.mark()
        stream.next()
        which = _spell(stream) if stream.accept_phrase("was spent to cast") else None
        if which is not None:
            value = Value(kind=ValueKind.MANA_SPENT, colors=symbol)
            return _asked(which, value, NumericConstraint(Comparison.GE, Value.of(1)), "that mana was spent to cast it")
        stream.reset(mark)
        return None
    if stream.accept("no"):
        comparison, number = Comparison.EQ, 0
    elif stream.accept_phrase("at least"):
        number = stream.accept_number()
    elif stream.accept("exactly"):
        comparison, number = Comparison.EQ, stream.accept_number()
    elif not stream.at("mana"):
        number = stream.accept_number()
        if not stream.accept_phrase("or more"):
            return None
    if number is None:
        return None
    kind, colors, quality = ValueKind.MANA_SPENT, Color.NONE, ""
    if stream.accept("colors", "color") and stream.accept("of"):
        kind = ValueKind.COLORS_OF_MANA_SPENT
    elif not stream.done and stream.peek().lower in _COLORS:
        colors = _COLORS[stream.next().lower]
    elif stream.accept("colorless"):
        quality = "colorless"
    elif stream.accept("colored"):
        colors = Color.WHITE | Color.BLUE | Color.BLACK | Color.RED | Color.GREEN
    if not stream.accept("mana"):
        return None
    source = _from(stream)
    if source is None or (source and quality):
        return None
    if not ((stream.accept("was", "were")) and stream.accept_phrase("spent to cast")):
        return None
    which = _spell(stream)
    if which is None:
        return None
    if comparison is Comparison.EQ and number == 0 and kind is ValueKind.MANA_SPENT and not (colors or source or quality) and which is not _THAT:
        return Condition(kind=ConditionKind.NO_MANA_SPENT, text="no mana was spent to cast it")
    value = Value(kind=kind, colors=colors, counter_type=quality or source)
    return _asked(which, value, NumericConstraint(comparison, Value.of(number)), "so much mana was spent to cast it")


def _compared(stream: Stream) -> Condition | None:
    stream.accept_phrase("the amount of")
    if not stream.accept_phrase("mana spent to cast"):
        return None
    which = _spell(stream)
    if which is None or not stream.accept("is", "was"):
        return None
    if stream.accept_phrase("less than"):
        comparison = Comparison.LT
    elif stream.accept_phrase("greater than"):
        comparison = Comparison.GT
    else:
        return None
    if stream.accept_phrase("its mana value"):
        bound = Value(kind=ValueKind.MANA_VALUE, of_affected=True)
    elif stream.accept_phrase("this creature's power"):
        bound = Value(kind=ValueKind.POWER)
    else:
        return None
    return _asked(which, Value(kind=ValueKind.MANA_SPENT), NumericConstraint(comparison, bound), "the mana spent, compared")

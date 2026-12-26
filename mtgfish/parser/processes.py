"""Doing it again: "Repeat this process."

"Reveal the top card of your library and put that card into your hand. You
lose life equal to its mana value. You may *repeat this process* any number of
times" (Ad Nauseam). The process is everything the ability has said so far
(CR 608.2c), so it is made the ``children`` of a ``PROCESS`` once the ability
has been read, with the words themselves, ``REPEAT_PROCESS``, last among them:
reached, they send the engine back to the start. "Repeat *the following*
process X times." is everything after it, and an ordinary ``REPEAT``.
"""

from __future__ import annotations

from dataclasses import replace

from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.query import Value, ValueKind
from .tokens import Stream

#: On a ``REPEAT_PROCESS`` that may be done as often as it is reached.
AS_OFTEN = "any number of times"
_FOLLOWING = "repeat the following process"


def repeat_process(stream: Stream) -> Effect | None:
    mark = stream.mark()
    if stream.accept_phrase("repeat the following process"):
        times = _number(stream)
        if times is not None and stream.accept("times") and stream.at("."):
            return Effect(EffectKind.REPEAT, amount=times, text=_FOLLOWING)
    elif stream.at_phrase("repeat this process") and "unless" in _this_sentence(stream):
        pass  # "... unless you pay {3} and repeat this process": only if you do (Crooked Scales)
    elif stream.accept_phrase("repeat this process"):
        if stream.accept("once"):
            return Effect(EffectKind.REPEAT_PROCESS, amount=Value.of(1), text="repeat this process once")
        here = stream.mark()
        times = _number(stream)
        if times is not None and stream.accept_phrase("more times"):
            return Effect(EffectKind.REPEAT_PROCESS, amount=times, text="repeat this process")
        stream.reset(here)
        stream.accept_phrase("any number of times")
        if stream.done or stream.at("."):
            return Effect(EffectKind.REPEAT_PROCESS, keywords=(AS_OFTEN,), text="repeat this process")
    stream.reset(mark)
    return None


def _this_sentence(stream: Stream) -> list[str]:
    words: list[str] = []
    for token in stream.tokens[: stream.pos]:
        words = [] if token.text == "." else [*words, token.lower]
    return words


def _number(stream: Stream) -> Value | None:
    if stream.accept("X"):
        return Value(kind=ValueKind.X)
    number = stream.accept_number()
    return None if number is None else Value.of(number)


def _repeats(effect: Effect) -> bool:
    return any(node.kind is EffectKind.REPEAT_PROCESS for node in effect.walk())


def as_processes(effects: list[Effect]) -> list[Effect] | None:
    """The whole of an ability's instructions, each process made one of them;
    ``None`` when there is nothing to repeat, or no telling what."""
    for i, effect in enumerate(effects):
        if effect.kind is EffectKind.REPEAT and effect.text == _FOLLOWING and not effect.children:
            after = effects[i + 1 :]
            if not after or any(_repeats(each) for each in after):
                return None
            return [*effects[:i], replace(effect, children=tuple(after), text="repeat that many times")]
    at = [i for i, effect in enumerate(effects) if _repeats(effect)]
    if not at:
        return effects
    if len(at) > 1 or (at[0] == 0 and effects[0].kind is EffectKind.REPEAT_PROCESS):
        return None
    last = at[0]
    if effects[last].kind is EffectKind.REPEAT_PROCESS and AS_OFTEN in effects[last].keywords:
        return None  # nothing would ever stop it
    process = Effect(EffectKind.PROCESS, children=tuple(effects[: last + 1]), text="a process that may be repeated")
    return [process, *effects[last + 1 :]]


__all__ = ["AS_OFTEN", "as_processes", "repeat_process"]

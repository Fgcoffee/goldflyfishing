"""What a permanent just put onto the battlefield enters with.

"Return target creature card from your graveyard to the battlefield. If {G}
was spent to cast this spell, *that creature enters with an additional +1/+1
counter on it*" (Vigor Mortis): said after the instruction that puts it there,
but it changes how the creature enters (CR 614.1c, 614.12), so the counters are
there from the start. Folded into the instruction as its children, which the
engine applies to each permanent as it enters.
"""

from __future__ import annotations

from dataclasses import replace

from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.query import Condition, ConditionKind, ObjectFilter
from .nouns import parse_object_filter
from .tokens import Stream

AS_IT_ENTERS = "as it enters"

_IT = ObjectFilter(remembered=True)


def _is_said_of_it(effect: Effect) -> bool:
    """Only "it enters with ...", under whatever condition."""
    if effect.kind is EffectKind.ADD_COUNTERS:
        return AS_IT_ENTERS in effect.keywords and effect.targets == _IT
    return effect.kind in (EffectKind.CONDITIONAL, EffectKind.SEQUENCE) and bool(effect.children) and not effect.otherwise and all(map(_is_said_of_it, effect.children))


def _put_there(effect: Effect, more: tuple[Effect, ...]) -> Effect | None:
    """The instruction with what enters entering with these, or None where nothing enters."""
    if effect.kind is EffectKind.PUT_ONTO_BATTLEFIELD:
        return replace(effect, children=(*effect.children, *more))
    if effect.kind in (EffectKind.OPTIONAL, EffectKind.SEQUENCE, EffectKind.DELAYED_TRIGGER, EffectKind.IF_YOU_DO) and effect.children and not effect.otherwise:
        last = _put_there(effect.children[-1], more)
        return None if last is None else replace(effect, children=(*effect.children[:-1], last))
    return None


def as_they_enter(effects: list[Effect]) -> list[Effect]:
    """Each "it enters with ..." put with the instruction right before it."""
    out: list[Effect] = []
    for effect in effects:
        if out and _is_said_of_it(effect):
            put = _put_there(out[-1], (effect,))
            if put is not None:
                out[-1] = put
                continue
        out.append(effect)
    return out


def not_folded(effect: Effect):
    """Every node but what was put with the instruction that puts it there."""
    yield effect
    if effect.kind is not EffectKind.PUT_ONTO_BATTLEFIELD:
        for child in (*effect.children, *effect.otherwise):
            yield from not_folded(child)


def whether_it_is(stream: Stream) -> Condition | None:
    """"... if it's a creature": said of what is entering."""
    mark = stream.mark()
    if stream.accept_phrase("if it's"):
        what = parse_object_filter(stream)
        if what is not None and what == replace(ObjectFilter(), types_all=what.types_all, types_any=what.types_any, subtypes_all=what.subtypes_all, count=what.count):
            return _it_is(what)
    stream.reset(mark)
    return None


def entering_as(stream: Stream) -> Condition | None:
    """"If it enters as a creature," or "if a Hero enters this way,"."""
    mark = stream.mark()
    if stream.accept_phrase("if it enters as"):
        what = parse_object_filter(stream)
        if what is not None and stream.accept(","):
            return _it_is(what)
    elif stream.accept("if"):
        what = parse_object_filter(stream)
        if what is not None and stream.accept_phrase("enters this way") and stream.accept(","):
            return _it_is(what)
    stream.reset(mark)
    return None


def _it_is(what: ObjectFilter) -> Condition:
    return Condition(ConditionKind.REMEMBERED_MATCHES, filter=replace(what, remembered=True, zones=frozenset(), count=None))

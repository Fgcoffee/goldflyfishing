"""What a creature may do as though it were otherwise, and which number it
uses for what: "can attack as though it didn't have defender" (CR 609.4,
702.3b), "assigns combat damage equal to its toughness rather than its power"
(CR 510.1a), "crews Vehicles as though its power were 2 greater", "stations
permanents using its toughness rather than its power" (CR 702.184c).

None of these changes the creature, so each is a ``PERMISSION`` the engine
asks about at the one place it matters, for as long as its source or its
duration lasts.
"""

from __future__ import annotations

from dataclasses import replace

from ..rules.cr500_turn_structure.restrictions import Act, Restriction
from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.enums import Duration
from ..rules.kernel.query import Comparison, NumericConstraint, ObjectFilter, Value, ValueKind
from .tokens import Stream, TokenKind

_DESPITE_DEFENDER = ("as though it didn't have defender", "as though they didn't have defender")
_BY_TOUGHNESS = ("its toughness rather than its power", "their toughness rather than their power")
#: Each thing a creature is tapped for its power for, as it is said of one and of several.
_USES = (
    (("saddles Mounts", "saddle Mounts"), Act.SADDLE),
    (("crews Vehicles", "crew Vehicles"), Act.CREW),
    (("stations permanents", "station permanents"), Act.STATION),
)


def as_though(stream: Stream) -> Effect | None:
    from .clauses import _duration, parse_target

    unblocked = _as_though_unblocked(stream)
    if unblocked is not None:
        return unblocked
    subject, targeted = parse_target(stream)
    if subject is None:
        return None
    if subject.has_attached is not None and stream.accept_phrase("with toughness greater than its power"):
        sturdy = NumericConstraint(Comparison.GT, Value(kind=ValueKind.POWER, of_affected=True))
        subject = replace(subject, toughness=sturdy)  # Bark of Doran
    said = stream.mark()
    this_turn = False
    if stream.accept_phrase("can attack"):
        this_turn = stream.accept_phrase("this turn")
        if not _one_of(stream, _DESPITE_DEFENDER):
            return None
        allowed = [Restriction(Act.ATTACK_DESPITE_DEFENDER, text="attack as though it didn't have defender")]
    elif stream.accept_phrase("assigns combat damage equal to") or stream.accept_phrase("assign combat damage equal to"):
        if not _one_of(stream, _BY_TOUGHNESS):
            return None
        allowed = [Restriction(Act.ASSIGN_COMBAT_DAMAGE, by_toughness=True, text="assign combat damage equal to its toughness")]
    else:
        allowed = _tapped_for_power(stream)
    if not allowed:
        return None
    duration = Duration.END_OF_TURN if this_turn else _duration(stream)
    return Effect(
        EffectKind.PERMISSION,
        targets=subject,
        is_targeted=targeted,
        restrictions=tuple(allowed),
        duration=duration,
        text=" ".join(t.text for t in stream.tokens[said : stream.mark()]),
    )


def _as_though_unblocked(stream: Stream) -> Effect | None:
    """"You may have this creature assign its combat damage as though it weren't
    blocked", "for each creature you control, you may have that creature ...",
    "enchanted creature's controller may have it ..." (CR 510.1b-c). Whoever
    controls the creature decides, as its damage is assigned."""
    from .clauses import SELF, parse_target
    from .nouns import parse_object_filter

    said = stream.mark()
    who = None
    if stream.accept_phrase("enchanted creature's controller may have it"):
        who = ObjectFilter(has_attached=ObjectFilter(source_only=True))
    elif stream.accept_phrase("for each"):
        who = parse_object_filter(stream)
        stream.skip_punct(",")
        if who is None or not stream.accept_phrase("you may have that creature"):
            who = None
    elif stream.accept_phrase("you may have"):
        if stream.accept_phrase("this creature") or stream.accept("this", "it"):
            who = SELF
        else:
            who, targeted = parse_target(stream)
            if targeted:
                who = None
    if who is None or not (stream.accept_phrase("assign its combat damage") or stream.accept_phrase("assign their combat damage")):
        stream.reset(said)
        return None
    this_turn = stream.accept_phrase("this turn")
    if not _one_of(stream, ("as though it weren't blocked", "as though they weren't blocked")):
        stream.reset(said)
        return None
    return Effect(
        EffectKind.PERMISSION,
        targets=replace(who, count=ObjectFilter().count),
        restrictions=(Restriction(Act.ASSIGN_AS_THOUGH_UNBLOCKED, text="assign combat damage as though it weren't blocked"),),
        duration=Duration.END_OF_TURN if this_turn else Duration.PERMANENT,
        text=" ".join(t.text for t in stream.tokens[said : stream.mark()]),
    )


def _one_of(stream: Stream, phrases: tuple[str, ...]) -> bool:
    return any(stream.accept_phrase(phrase) for phrase in phrases)


def _tapped_for_power(stream: Stream) -> list[Restriction] | None:
    """"saddles Mounts and crews Vehicles as though its power were 2 greater"."""
    acts = []
    while True:
        act = next((act for phrases, act in _USES if _one_of(stream, phrases)), None)
        if act is None:
            return None
        acts.append(act)
        if not stream.accept("and"):
            break
    if stream.accept("using"):
        if not _one_of(stream, _BY_TOUGHNESS):
            return None
        return [Restriction(act, by_toughness=True, text=f"{act.name.lower()} using its toughness") for act in acts]
    if not _one_of(stream, ("as though its power were", "as though their power were")):
        return None
    number = stream.peek()
    if number.kind is not TokenKind.NUMBER or not number.text.isdigit():
        return None
    stream.next()
    if not stream.accept("greater"):
        return None
    more = int(number.text)
    return [Restriction(act, power_change=more, text=f"{act.name.lower()} as though its power were {more} greater") for act in acts]

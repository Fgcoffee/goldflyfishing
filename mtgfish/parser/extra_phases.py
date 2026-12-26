"""What is said about an additional combat phase just added (CR 500.8).

"After this phase, there is an additional combat phase. *At the beginning of
that combat*, untap all creatures you control" (Moraug, Fury of Akoum): a
delayed triggered ability waiting for that phase's beginning and no other
(CR 603.7). "*Only* land creatures *can attack during that combat phase*"
(Bumi, Unleashed): a restriction for that phase alone.

Both are carried in ``IN_EXTRA_PHASE``, which the engine keeps with the phase.
"""

from __future__ import annotations

from dataclasses import replace

from ..rules.cr500_turn_structure.restrictions import Act, Restriction
from ..rules.cr600_spells_and_abilities.abilities import TriggerCondition
from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.enums import CardType, Duration, Phase
from ..rules.kernel.events import EventKind
from ..rules.kernel.query import ObjectFilter
from .tokens import Stream


def in_that_combat(stream: Stream) -> Effect | None:
    before = " ".join(token.lower for token in stream.tokens[: stream.pos])
    if "additional combat phase" not in before:
        return None
    mark = stream.mark()
    inside = _as_it_begins(stream) if stream.at("at") else _only_those_attack(stream)
    if inside is None:
        stream.reset(mark)
        return None
    return Effect(EffectKind.IN_EXTRA_PHASE, children=(inside,), text="in that combat phase")


def _as_it_begins(stream: Stream) -> Effect | None:
    from .clauses import parse_effects

    if not stream.accept_phrase("at the beginning of that combat"):
        return None
    stream.skip_punct(",")
    body = parse_effects(stream)
    if not body or any(node.is_targeted for effect in body for node in effect.walk()):
        return None  # its targets are chosen as it triggers (CR 603.3d)
    begins = TriggerCondition(
        event_kinds=frozenset({EventKind.PHASE_BEGAN}),
        phases=frozenset({Phase.COMBAT}),
        text="at the beginning of that combat",
    )
    return Effect(EffectKind.DELAYED_TRIGGER, trigger=begins, children=tuple(body), text="later")


def _only_those_attack(stream: Stream) -> Effect | None:
    from .nouns import parse_object_filter

    if not stream.accept("only"):
        return None
    if stream.accept_phrase("the chosen creatures"):
        those = ObjectFilter(remembered=True, zones=frozenset())
    else:
        said = parse_object_filter(stream)
        if said is None or said.count is not None:
            return None
        those = said
    if not stream.accept_phrase("can attack during that combat phase"):
        return None
    others = ObjectFilter(types_all=CardType.CREATURE, not_matching=(replace(those, up_to=False),))
    return Effect(
        EffectKind.RESTRICTION,
        targets=others,
        restrictions=(Restriction(act=Act.ATTACK, subject=others, text="only those can attack"),),
        duration=Duration.END_OF_COMBAT,
        text="only those can attack during that combat phase",
    )

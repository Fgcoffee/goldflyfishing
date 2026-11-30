"""parser-2 batch 4: activation restrictions on timing (CR 602.5b)."""

from __future__ import annotations

from mtgfish.parser.compile import _activation_condition
from mtgfish.rules.kernel.enums import Step
from mtgfish.rules.kernel.events import EventKind
from mtgfish.rules.kernel.query import Comparison, ConditionKind, PlayerScope


def test_before_attackers_on_your_turn():
    a = _activation_condition("Target creature gets +2/+2. Activate only during your turn, before attackers are declared.")
    assert a.understood
    turn, before = a.condition.operands
    assert turn.kind is ConditionKind.IS_YOUR_TURN
    assert before.kind is ConditionKind.NOT
    (declared,) = before.operands
    assert declared.kind is ConditionKind.EVENT_THIS_TURN
    assert tuple(declared.event_kinds) == (EventKind.ATTACKERS_DECLARED,)
    assert declared.players.scope is PlayerScope.YOU


def test_before_attackers_on_any_turn_asks_about_the_active_player():
    a = _activation_condition("Draw a card. Activate only before attackers are declared.")
    (declared,) = a.condition.operands
    assert declared.players.scope is PlayerScope.ACTIVE_PLAYER


def test_during_combat_is_a_range_of_steps():
    a = _activation_condition("Untap it. Activate only during combat.")
    low, high = a.condition.operands
    assert (low.constraint.comparison, low.constraint.value.constant) == (Comparison.GE, int(Step.BEGINNING_OF_COMBAT))
    assert (high.constraint.comparison, high.constraint.value.constant) == (Comparison.LE, int(Step.END_OF_COMBAT))


def test_a_named_step():
    a = _activation_condition("Deal 1 damage. Activate only during the declare blockers step.")
    assert a.condition.kind is ConditionKind.IS_STEP
    assert a.condition.constraint.value.constant == int(Step.DECLARE_BLOCKERS)
    assert a.condition.players is None


def test_only_once_and_as_an_instant():
    once = _activation_condition("Draw a card. Activate only as a sorcery and only once.")
    assert once.understood and once.only_once and not once.once_each_turn
    instant = _activation_condition("Draw a card. Activate only as an instant.")
    assert instant.understood and instant.condition.is_always


def test_only_once_reaches_the_ability(card_db):
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Dedicated Dollmaker")).faces[0]
    ability = next(a for a in face.abilities if "only once" in a.text.lower())
    assert ability.only_once


def test_an_unknown_timing_still_fails():
    assert not _activation_condition("Draw. Activate only during the second main phase of a full moon.").understood

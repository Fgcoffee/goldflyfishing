"""parser-2 batch 2: energy, mill, put-counter and listed-sacrifice costs,
waterbend, "Descend N -", and station thresholds (CR 721.2a)."""

from __future__ import annotations

import pytest

from mtgfish.parser.costs import parse_cost
from mtgfish.rules.cr100_game_concepts.cr118_costs import CostKind
from mtgfish.rules.cr600_spells_and_abilities.abilities import AbilityKind
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.query import ConditionKind, Value, ValueKind


def _kinds(text):
    cost, reason = parse_cost(text)
    assert cost is not None, reason
    return cost.components


@pytest.mark.parametrize("text, amount", [
    ("{T}, Pay {E}", 1),
    ("Pay {E}{E}{E}", 3),
    ("Pay eight {E}", 8),
])
def test_energy_costs(text, amount):
    (energy,) = [c for c in _kinds(text) if c.kind is CostKind.PAY_ENERGY]
    assert energy.amount == Value.of(amount)


def test_pay_x_energy():
    (energy,) = [c for c in _kinds("{W}{U}{U}, {T}, Pay X {E}") if c.kind is CostKind.PAY_ENERGY]
    assert energy.amount.kind is ValueKind.X


def test_mill_and_put_counter_on_this():
    (mill,) = [c for c in _kinds("{T}, Mill a card") if c.kind is CostKind.MILL]
    assert mill.amount == Value.of(1)
    (put,) = _kinds("Put a -1/-1 counter on this creature")
    assert put.kind is CostKind.PUT_COUNTERS and put.counter_type == "-1/-1" and put.filter.source_only


def test_put_counter_on_a_creature_you_control_says_which():
    """Not on the source: the payer chooses a creature (Wandering Mage), and
    the cost carries what it may be."""
    counters = next(c for c in _kinds("{B}, Put a -1/-1 counter on a creature you control") if c.kind is CostKind.PUT_COUNTERS)
    assert counters.counter_type == "-1/-1"
    assert counters.filter is not None and not counters.filter.source_only
    assert parse_cost("{B}, Put a -1/-1 counter on target creature")[0] is None


def test_a_sacrifice_list_is_one_sacrifice_per_object():
    parts = _kinds("{2}{W}, {T}, Sacrifice a green creature, a white creature, and a blue creature")
    assert [c.kind for c in parts].count(CostKind.SACRIFICE) == 3
    this_and = _kinds("{5}{B}{R}, {T}, Sacrifice this and a legendary artifact")
    sacs = [c for c in this_and if c.kind is CostKind.SACRIFICE]
    assert len(sacs) == 2 and sacs[0].filter.source_only and not sacs[1].filter.source_only


def test_a_list_after_another_verb_is_not_a_sacrifice():
    assert parse_cost("Discard a card, a creature card")[0] is None


def test_waterbend_is_charged_as_its_mana():
    (mana,) = _kinds("Waterbend {4}")
    assert mana.kind is CostKind.MANA and str(mana.mana) == "{4}"


def test_descend_is_an_ability_word_before_the_cost():
    kinds = [c.kind for c in _kinds("Descend 8 - {T}, Exile this artifact")]
    assert kinds == [CostKind.TAP_SELF, CostKind.EXILE_FROM_BATTLEFIELD]


def _abilities(card_db, name):
    from mtgfish.parser.compile import parse_card

    return [a for f in parse_card(card_db.lookup(name)).faces for a in f.abilities]


def _gate(condition):
    if condition.kind is ConditionKind.AND:
        condition = condition.operands[0]
    assert condition.kind is ConditionKind.COUNTER_COUNT and condition.counter_type == "charge"
    return condition.constraint.value.constant


def test_station_gates_every_kind_of_ability(card_db):
    abilities = _abilities(card_db, "Uthros Research Craft")
    trigger = next(a for a in abilities if a.kind is AbilityKind.TRIGGERED)
    assert _gate(trigger.trigger.intervening_if) == 3
    flying = next(a for a in abilities if a.text == "Flying")
    # A keyword becomes a grant to this permanent while the gate holds.
    assert flying.effects[0].kind is EffectKind.GRANT_ABILITY
    assert _gate(flying.static_condition) == 12
    # The line after the threshold is the rest of the 12+ box.
    pump = next(a for a in abilities if a.text.startswith("This Spacecraft gets"))
    assert _gate(pump.static_condition) == 12


def test_station_gates_an_activated_ability_as_an_activation_condition(card_db):
    abilities = _abilities(card_db, "Evendo, Waking Haven")
    gated = next(a for a in abilities if a.text.startswith("{G}, {T}"))
    assert _gate(gated.activation_condition) == 12
    plain = next(a for a in abilities if a.text == "{T}: Add {G}.")
    assert plain.activation_condition.is_always


def test_a_die_roll_row_is_not_a_station_threshold():
    from mtgfish.parser.split import split_abilities

    lines = split_abilities("Roll a d20.\n1-14 | Draw a card.\n15+ | Draw two cards.", is_permanent=False)
    assert all(line.station == 0 for line in lines)

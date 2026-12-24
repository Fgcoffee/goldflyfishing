"""Cost changes a spell makes to itself, and coloured mana in them (F145, F146)."""

from __future__ import annotations

import pytest

from mtgfish.parser.clauses import COLORED_MANA_ONLY
from mtgfish.parser.compile import parse_card, working
from mtgfish.rules.cr600_spells_and_abilities.abilities import AbilityKind
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.enums import Zone


def ability(card_db, name, starts):
    read = [a for face in parse_card(card_db.lookup(name)).faces for a in face.abilities if a.text.startswith(starts)]
    assert len(read) == 1
    return read[0]


@pytest.mark.parametrize(
    "name, text, times, mana, keywords",
    [
        ("Winged Words", "This spell costs {1} less", -1, (), ()),
        ("Even the Score", "This spell costs", -1, ("{U}", "{U}", "{U}"), ()),
        ("Discontinuity", "During your turn, this spell costs", -1, ("{2}", "{U}", "{U}"), ()),
        ("Ruby Leech", "Red spells you cast cost", 1, ("{R}",), ()),
        ("Edgewalker", "Cleric spells you cast cost", -1, ("{W}", "{B}"), (COLORED_MANA_ONLY,)),
    ],
)
def test_a_cost_change(card_db, name, text, times, mana, keywords):
    """CR 113.6d: a static ability, also of an instant or sorcery; CR 118.7:
    coloured mana is that mana, not so much generic mana."""
    read = ability(card_db, name, text)
    assert working(read) and read.kind is AbilityKind.STATIC
    (change,) = read.effects
    assert change.kind is EffectKind.MODIFY_COST
    assert (change.amount.constant, change.mana_produced, change.keywords) == (times, mana, keywords)


@pytest.mark.parametrize(
    "name, starts, amount, up_to, counter",
    [
        ("Simic Fluxmage", "{1}{U}, {T}: Move", 1, False, "+1/+1"),
        ("Forgotten Ancient", "At the beginning of your upkeep", None, True, "+1/+1"),
        ("Nesting Grounds", "{1}, {T}: Move", 1, False, ""),
    ],
)
def test_moving_counters_is_one_instruction(card_db, name, starts, amount, up_to, counter):
    """CR 122.5: a counter is removed from one and put on the other, or neither."""
    read = ability(card_db, name, starts)
    assert working(read)
    (move,) = [e for effect in read.effects for e in effect.walk() if e.kind is EffectKind.MOVE_COUNTERS]
    assert [child.kind for child in move.children] == [EffectKind.REMOVE_COUNTERS, EffectKind.ADD_COUNTERS]
    assert move.up_to is up_to and move.counter_type == counter
    if amount is not None:
        assert move.amount.constant == amount


@pytest.mark.parametrize("name", ["Reality Smasher", "Frost Titan", "Glyph Keeper"])
def test_that_spell_is_what_did_the_targeting(card_db, name):
    """"Becomes the target of a spell or ability ... counter that spell or
    ability": the event's source, not the creature it is about."""
    read = ability(card_db, name, "Whenever this creature becomes the target")
    assert working(read)
    (counter,) = [e for effect in read.effects for e in effect.walk() if e.kind is EffectKind.COUNTER_SPELL]
    assert counter.targets.trigger_source and not counter.targets.remembered


@pytest.mark.parametrize(
    "name, starts, zones",
    [
        ("Crashing Tide", "This spell has flash", {Zone.HAND, Zone.GRAVEYARD, Zone.EXILE, Zone.COMMAND}),
        ("Swift Reckoning", "If there are two or more", {Zone.HAND, Zone.GRAVEYARD, Zone.EXILE, Zone.COMMAND}),
        ("Bloodbraid Marauder", "This spell has cascade", {Zone.STACK}),
        ("Molten Disaster", "If this spell was kicked", {Zone.STACK}),
        ("Viral Spawning", "As long as an opponent", {Zone.GRAVEYARD}),
    ],
)
def test_where_what_a_spell_has_works(card_db, name, starts, zones):
    """CR 113.6e, 702.8a: flash where the card is cast from; 702.61a, 702.85a:
    split second and cascade on the stack."""
    read = ability(card_db, name, starts)
    assert working(read) and read.kind is AbilityKind.STATIC and not read.static_condition.is_always
    assert zones <= read.functions_in and Zone.BATTLEFIELD not in read.functions_in


def test_flash_that_depends_on_x_stays_unread(card_db):
    assert not working(ability(card_db, "Silver Scrutiny", "You may cast this spell as though"))

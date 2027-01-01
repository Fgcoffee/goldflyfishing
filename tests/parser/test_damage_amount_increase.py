"""damage-amount-increase read by the amount-replacement grammar (CR 614.1a,
701.10g) instead of left as a placeholder: "double all damage X would deal",
"this turn" from a resolving ability (CR 611.2), "plus X" paid for it (CR
107.3), "while" a condition, "enchanted player", "a creature, battle, or
opponent". Real Oracle texts; the near misses stay unread."""

from __future__ import annotations

import pytest

from mtgfish.parser.compile import has_unread_placeholder, parse_card
from mtgfish.rules.cr600_spells_and_abilities.cr614_replacement import ReplacementKind
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.enums import Duration
from mtgfish.rules.kernel.query import ConditionKind, ControllerRelation, PlayerScope, ValueKind


def _replacement(card_db, name, words, face=0):
    abilities = parse_card(card_db.lookup(name)).faces[face].abilities
    ability = next(a for a in abilities if words in a.text)
    nodes = [node for effect in ability.effects for node in effect.walk()]
    assert not ability.unparsed and not has_unread_placeholder(ability)
    assert all(node.kind is not EffectKind.DUMMY for node in nodes), name
    (effect,) = [n for n in nodes if n.kind is EffectKind.REPLACEMENT]
    assert effect.replacement_kind == ReplacementKind.MODIFY_DAMAGE
    return effect


@pytest.mark.parametrize("name", [
    "Wolverine, Best There Is", "Mjölnir, Hammer of Thor", "Raphael, the Muscle",
    "Absorbing Man and Titania", "Collective Inferno",
])
def test_double_all_damage_a_source_would_deal(card_db, name):
    effect = _replacement(card_db, name, "Double all damage")
    assert effect.multiplier == 2 and effect.amount.constant == 0
    assert effect.damage_source is not None and effect.targets is None and effect.players is None


def test_wolverine_is_its_own_damage(card_db):
    assert _replacement(card_db, "Wolverine, Best There Is", "Double all damage").damage_source.source_only


@pytest.mark.parametrize("name, multiplier, extra", [
    ("Goblin Goliath", 2, 0), ("Quest for Pure Flame", 2, 0), ("The Flame of Keld", 1, 2),
])
def test_this_turn_lasts_the_turn(card_db, name, multiplier, extra):
    effect = _replacement(card_db, name, "would deal")
    assert effect.duration is Duration.END_OF_TURN
    assert effect.multiplier == multiplier and effect.amount.constant == extra


def test_taii_wakeen_plus_the_x_paid(card_db):
    effect = _replacement(card_db, "Taii Wakeen, Perfect Shot", "plus X")
    assert effect.amount.kind is ValueKind.X and effect.duration is Duration.END_OF_TURN
    assert "noncombat" in effect.keywords


def test_rollercrusher_ride_only_while_delirium(card_db):
    effect = _replacement(card_db, "The Rollercrusher Ride", "would deal")
    assert effect.multiplier == 2 and "noncombat" in effect.keywords
    assert effect.condition.kind is not ConditionKind.ALWAYS


def test_curse_of_bloodletting_enchanted_player(card_db):
    effect = _replacement(card_db, "Curse of Bloodletting", "would deal")
    assert effect.players.scope is PlayerScope.ENCHANTED_PLAYER and effect.targets is None


def test_disciples_of_the_inferno_creature_battle_or_opponent(card_db):
    effect = _replacement(card_db, "Invasion of Regatha // Disciples of the Inferno", "would deal", face=1)
    assert effect.amount.constant == 2 and effect.players.scope is PlayerScope.OPPONENT
    assert effect.targets is not None


def test_sawhorn_nemesis_doubles_what_the_chosen_player_and_their_permanents_take(card_db):
    effect = _replacement(card_db, "Sawhorn Nemesis", "would deal")
    assert effect.multiplier == 2 and effect.players.scope is PlayerScope.PLAYER_CHOSEN_ON_ENTERING
    assert effect.targets.controller is ControllerRelation.CHOSEN_PLAYER


@pytest.mark.parametrize("name", [
    # "plus an amount of damage equal to the number of fire counters": not a number.
    "Fated Firepower",
    # "plus X, where X is its power": each source's own.
    "Hawkeye, Young Avenger",
    # "target permanent".
    "Overblaze",
    # Two kinds of source; "that player" from the trigger, for a lasting effect.
    "Pyromancer's Gauntlet", "Lightning, Army of One",
])
def test_near_misses_stay_unread(card_db, name):
    abilities = parse_card(card_db.lookup(name)).faces[0].abilities
    ability = next(a for a in abilities if "would deal" in a.text)
    nodes = [node for effect in ability.effects for node in effect.walk()]
    assert ability.unparsed or has_unread_placeholder(ability) or any(n.kind is EffectKind.DUMMY for n in nodes)

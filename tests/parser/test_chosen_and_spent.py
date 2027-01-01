"""Readings of what a card chooses as it enters, what it gives to what enters
after it, and what its mana does when it is spent."""

import pytest

from mtgfish.parser.compile import parse_card, working
from mtgfish.rules.cr600_spells_and_abilities.cr614_replacement import ReplacementKind
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.enums import Zone
from mtgfish.rules.kernel.query import (
    ALWAYS,
    Comparison,
    ConditionKind,
    ControllerRelation,
    PlayerScope,
    ValueKind,
)


def _abilities(card_db, name):
    found = [a for face in parse_card(card_db.lookup(name)).faces for a in face.abilities]
    assert all(working(a) for a in found), name
    return found


def _nodes(card_db, name):
    return [node for a in _abilities(card_db, name) for e in a.effects for node in e.walk()]


def _starting(card_db, name, text):
    return next(a for a in _abilities(card_db, name) if a.text.startswith(text))


@pytest.mark.parametrize(
    ("name", "asked"),
    [
        ("Citadel Siege", ("word", "Khans", "Dragons")),
        ("Talion, the Kindly Lord", ("number", "1", "10")),
        ("Lavabrink Venturer", ("odd or even",)),
        ("Stuffy Doll", ("player",)),
        ("Black Vise", ("opponent",)),
    ],
)
def test_what_is_chosen_as_it_enters(card_db, name, asked):
    assert [n.keywords for n in _nodes(card_db, name) if n.kind is EffectKind.CHOOSE_QUALITY] == [asked]


def test_a_spells_own_choice_of_an_opponent_is_made_as_it_resolves(card_db):
    kinds = [n.kind for n in _nodes(card_db, "Sylvan Offering")]
    assert kinds.count(EffectKind.CHOOSE_PLAYER) == 2
    assert EffectKind.CHOOSE_QUALITY not in kinds


def test_the_chosen_player_is_the_one_targeted(card_db):
    loses = next(n for n in _nodes(card_db, "Haunt the Network") if n.kind is EffectKind.LOSE_LIFE)
    assert loses.players.scope is PlayerScope.CHOSEN_PLAYER


def test_that_player_is_the_one_chosen_as_it_enters(card_db):
    counters = next(n for n in _nodes(card_db, "Canker Abomination") if n.kind is EffectKind.ADD_COUNTERS)
    assert counters.amount.filter.controller is ControllerRelation.CHOSEN_PLAYER
    doubled = next(n for n in _nodes(card_db, "Sawhorn Nemesis") if n.kind is EffectKind.REPLACEMENT)
    assert doubled.targets.controller is ControllerRelation.CHOSEN_PLAYER
    assert doubled.players.scope is PlayerScope.PLAYER_CHOSEN_ON_ENTERING


def test_odd_or_even(card_db):
    exiled = next(n for n in _nodes(card_db, "Extinction Event") if n.kind is EffectKind.EXILE)
    assert exiled.targets.mana_value.comparison is Comparison.CHOSEN_PARITY


def test_every_zone(card_db):
    zones = [n.targets.zones for n in _nodes(card_db, "Maskwood Nexus") if n.kind is EffectKind.ADD_TYPE]
    assert zones == [
        frozenset({Zone.BATTLEFIELD}),
        frozenset({Zone.STACK}),
        frozenset({Zone.COMMAND, Zone.EXILE, Zone.GRAVEYARD, Zone.HAND, Zone.LIBRARY}),
    ]


def test_it_is_the_permanent_the_condition_names(card_db):
    guardian = _starting(card_db, "Guardian of the Ages", "When a creature attacks")
    assert [e.targets.source_only for e in guardian.effects] == [True, True]
    earthbind = _starting(card_db, "Earthbind", "When this Aura enters")
    assert earthbind.effects[0].targets.has_attached is not None


def test_a_keyword_it_has_describes_it(card_db):
    """CR 613.8a: taking defender away has to be applied first."""
    gargoyle = _starting(card_db, "Manor Gargoyle", "This creature has indestructible")
    assert gargoyle.static_condition == ALWAYS
    assert gargoyle.effects[0].targets.source_only
    assert gargoyle.effects[0].targets.has_keyword == ("defender",)


def test_an_ability_of_the_card_in_the_graveyard(card_db):
    assert _starting(card_db, "Glory", "{2}{W}").functions_in == frozenset({Zone.GRAVEYARD})


@pytest.mark.parametrize(
    ("name", "counted"),
    [
        ("Giada, Font of Hope", ValueKind.COUNT),
        ("Kalain, Reclusive Painter", ValueKind.MANA_SPENT),
        ("Gev, Scaled Scorch", ValueKind.PLAYER_COUNT),
        ("Vampire Socialite", ValueKind.CONSTANT),
    ],
)
def test_others_enter_with_additional_counters(card_db, name, counted):
    gives = next(n for n in _nodes(card_db, name) if n.kind is EffectKind.REPLACEMENT)
    assert gives.replacement_kind == ReplacementKind.ENTERS_WITH_COUNTERS
    assert (gives.counter_type, gives.amount.kind) == ("+1/+1", counted)


@pytest.mark.parametrize(
    ("name", "said", "does"),
    [
        ("Arena of Glory", "if", EffectKind.GRANT_ABILITY),
        ("Opal Palace", "if", EffectKind.ADD_COUNTERS),
        ("Scaled Nurturer", "when", EffectKind.GAIN_LIFE),
        ("Study Hall", "when", EffectKind.SCRY),
    ],
)
def test_what_mana_does_when_it_is_spent(card_db, name, said, does):
    rider = next(n for n in _nodes(card_db, name) if n.rule == "mana-spent-rider")
    assert rider.keywords == (said,)
    assert [e.kind for e in rider.granted_abilities[0].effects] == [does]


def test_unprepared(card_db):
    asked = next(a.trigger.intervening_if for a in _abilities(card_db, "Stingerquill Voxmancer // Vicious Verse") if a.trigger)
    assert asked.kind is ConditionKind.NOT
    assert asked.operands[0].kind is ConditionKind.IS_PREPARED

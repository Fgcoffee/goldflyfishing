"""What "it", "that card", "other" and "this way" are said of, and what a
token's description makes it (CR 111.4, 608.2c), on real cards."""

from __future__ import annotations

import pytest

from mtgfish.parser.compile import parse_card, working
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.enums import Supertype
from mtgfish.rules.kernel.query import ConditionKind, PlayerScope


def _ability(card_db, name, start):
    card = parse_card(card_db.lookup(name))
    return next(a for f in card.faces for a in f.abilities if a.text.startswith(start))


def _node(ability, kind):
    (node,) = [n for e in ability.effects for n in e.walk() if n.kind is kind]
    return node


@pytest.mark.parametrize(
    ("name", "start", "kind"),
    [
        ("Dream Trawler", "Discard a card", EffectKind.TAP),
        ("Experiment One", "Remove two", EffectKind.REGENERATE),
        ("Migloz, Maze Crusher", "{2}", EffectKind.MODIFY_PT),
        ("Balduvian Hydra", "Remove a", EffectKind.PREVENT_DAMAGE),
        ("Blistercoil Weird", "Whenever you cast", EffectKind.UNTAP),
    ],
)
def test_it_is_the_permanent_the_sentence_or_cost_was_about(card_db, name, start, kind):
    node = _node(_ability(card_db, name, start), kind)
    assert node.targets.source_only and not node.targets.remembered


def test_it_is_left_alone_where_something_else_is_named(card_db):
    """"... this gets +2/+1 until end of turn. You may play that card": the
    card exiled, not the creature."""
    ability = _ability(card_db, "Daredevil, Man Without Fear", "Whenever you attack")
    assert _node(ability, EffectKind.PERMISSION).targets.remembered


def test_that_card_is_the_one_milled(card_db):
    node = _node(_ability(card_db, "Ark of Hunger", "{T}: Mill"), EffectKind.PERMISSION)
    assert node.targets.this_way == "milled"


def test_cards_milled_this_way_are_picked_from(card_db):
    node = _node(_ability(card_db, "Random Encounter", "Shuffle"), EffectKind.PUT_ONTO_BATTLEFIELD)
    assert node.targets.this_way == "milled"


@pytest.mark.parametrize(
    ("name", "start", "subtypes", "given", "supertypes"),
    [
        ("Assemble the Legion", "At the beginning", ("Soldier",), "", Supertype.NONE),
        ("Command the Stage", "Create", ("Wizard", "Soldier"), "Cadet", Supertype.NONE),
        ("Minsc, Beloved Ranger", "When", ("Hamster",), "Boo", Supertype.LEGENDARY),
        ("Tuktuk the Explorer", "When", ("Goblin", "Golem"), "Tuktuk the Returned", Supertype.LEGENDARY),
        ("Svella, Ice Shaper", "{3}", (), "Icy Manalith", Supertype.SNOW),
    ],
)
def test_a_token_is_what_its_description_says(card_db, name, start, subtypes, given, supertypes):
    ability = _ability(card_db, name, start)
    token = _node(ability, EffectKind.CREATE_TOKEN).token
    assert working(ability)
    assert (token.subtypes, token.name, token.supertypes) == (subtypes, given, supertypes)


def test_a_sentence_after_a_quoted_ability_is_its_own(card_db):
    """White Sun's Twilight: the tokens come whatever X is."""
    ability = _ability(card_db, "White Sun's Twilight", "You gain X life")
    assert [e.kind for e in ability.effects] == [EffectKind.GAIN_LIFE, EffectKind.CREATE_TOKEN, EffectKind.CONDITIONAL]
    assert [c.kind for c in ability.effects[2].children] == [EffectKind.DESTROY]


@pytest.mark.parametrize("name", ["Razorkin Needlehead", "Roiling Vortex", "Vengeful Tracker"])
def test_damage_to_them_is_to_the_player_named(card_db, name):
    (node,) = [
        n
        for f in parse_card(card_db.lookup(name)).faces
        for a in f.abilities
        if a.text.endswith("damage to them.")
        for e in a.effects
        for n in e.walk()
    ]
    assert node.targets is None
    assert node.players.scope is PlayerScope.TRIGGER_PLAYER


@pytest.mark.parametrize(
    ("name", "start", "kind", "scope"),
    [
        ("Lavaborn Muse", "At", ConditionKind.CARDS_IN_HAND, PlayerScope.TRIGGER_PLAYER),
        ("Keeper of the Accord", "At", ConditionKind.COMPARE_COUNTS, PlayerScope.TRIGGER_PLAYER),
        ("Archaeomancer's Map", "Whenever", ConditionKind.COMPARE_COUNTS, PlayerScope.TRIGGER_OBJECT_CONTROLLER),
        ("Aerial Surveyor", "Whenever", ConditionKind.COMPARE_COUNTS, PlayerScope.DEFENDING_PLAYER),
        ("Razor Pendulum", "At", ConditionKind.LIFE, PlayerScope.TRIGGER_PLAYER),
    ],
)
def test_a_condition_about_the_player_the_trigger_names(card_db, name, start, kind, scope):
    condition = _ability(card_db, name, start).trigger.intervening_if
    assert (condition.kind, condition.players.scope) == (kind, scope)


def test_one_players_count_against_everyone_elses_is_not_read(card_db):
    """"That player controls more lands than each other player" (Rivalry),
    "more creatures than that spell's controller" (Unified Will): the other
    count is one player's, and all your opponents' together is another
    number."""
    for name in ("Rivalry", "Unified Will"):
        assert not working(parse_card(card_db.lookup(name)).faces[0].abilities[0])


def test_its_own_power_by_name(card_db):
    ability = _ability(card_db, "Halana and Alena, Partners", "At the beginning")
    amount = _node(ability, EffectKind.ADD_COUNTERS).amount
    assert working(ability) and not amount.of_affected

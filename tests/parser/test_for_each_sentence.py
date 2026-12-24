""""For each opponent, ..." and "for each creature destroyed this way, its
controller ..." take in their own sentence only, and "that player", "it" and
"its controller" inside are the one being dealt with (CR 601.2c, 608.2c); a
described discard names the card, the number and the player (CR 701.9)."""

from __future__ import annotations

import pytest

from mtgfish.parser.compile import parse_card
from mtgfish.parser.explain import explain_ability
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.query import ControllerRelation, PlayerScope


def _spell(card_db, name):
    ability = parse_card(card_db.lookup(name)).faces[0].abilities[-1]
    assert not ability.unparsed
    return ability


def _kinds(effects):
    return [e.kind.name for e in effects]


@pytest.mark.parametrize("name", ["Mass Mutiny", "Blatant Thievery", "Tempted by the Oriq"])
def test_for_each_opponent_has_that_players_own_target(card_db, name):
    loop = _spell(card_db, name).effects[0]
    assert loop.kind is EffectKind.REPEAT
    assert loop.amount.players.scope is PlayerScope.EACH_OPPONENT
    (body,) = loop.children
    assert body.is_targeted and body.targets.controller is ControllerRelation.SPECIFIC


@pytest.mark.parametrize(
    ("name", "kinds"),
    [
        ("Mass Mutiny", ["REPEAT", "UNTAP", "GRANT_ABILITY"]),
        ("Culmination of Studies", ["EXILE", "REPEAT", "REPEAT", "REPEAT"]),
        ("March of Souls", ["DESTROY", "RESTRICTION", "REPEAT"]),
    ],
)
def test_for_each_ends_with_its_sentence(card_db, name, kinds):
    assert _kinds(_spell(card_db, name).effects) == kinds


def test_its_controller_is_the_one_destroyed(card_db):
    loop = _spell(card_db, "March of Souls").effects[-1]
    assert loop.children[0].players.scope is PlayerScope.REMEMBERED_CONTROLLER


@pytest.mark.parametrize(
    ("name", "scope"),
    [("Clone Legion", PlayerScope.TARGET_PLAYER), ("Spoils of Evil", PlayerScope.TARGET_OPPONENT)],
)
def test_the_player_counted_from_is_a_target(card_db, name, scope):
    loop = _spell(card_db, name).effects[0]
    assert loop.is_targeted and loop.players.scope is scope


def test_worded_as_for_each(card_db):
    assert explain_ability(_spell(card_db, "Second Harvest")).startswith("For each object you control token:")
    assert explain_ability(_spell(card_db, "Mass Mutiny")).startswith("For each opponent: gain control")


@pytest.mark.parametrize(
    ("name", "count", "up_to", "scope"),
    [
        ("Amnesia", None, False, PlayerScope.CHOSEN_PLAYER),
        ("Cathartic Pyre", 2, True, PlayerScope.YOU),
        ("Dokuchi Silencer", 1, False, PlayerScope.YOU),
    ],
)
def test_described_discards(card_db, name, count, up_to, scope):
    (discard,) = [
        node
        for ability in parse_card(card_db.lookup(name)).faces[0].abilities
        for effect in ability.effects
        for node in effect.walk()
        if node.kind is EffectKind.DISCARD
    ]
    assert discard.players.scope is scope
    assert discard.targets.up_to is up_to
    assert (discard.targets.count and discard.targets.count.constant) == count

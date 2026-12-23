"""Permission to play cards from elsewhere (CR 305.1, 601.3).

Each was read before as an instruction carried out at once ("play a land from
your graveyard"), as a permission that forgot the zone or the time, or not at
all; and a static ability holding one was counted as working while nothing in
the engine looked at it (F120, F121).
"""

from __future__ import annotations

import pytest

from mtgfish.parser.compile import parse_card, working
from mtgfish.rules.cr500_turn_structure.restrictions import Act
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.enums import CardType, Duration, Zone
from mtgfish.rules.kernel.query import ConditionKind, ControllerRelation


@pytest.fixture
def ability(card_db):
    card_db.registry()

    def find(name, words):
        for face in parse_card(card_db.lookup(name)).faces:
            for one in face.abilities:
                if words.lower() in one.text.lower():
                    assert working(one), one.text
                    return one
        raise AssertionError(f"{name} has no ability saying {words!r}")

    return find


def permission(ability):
    def walk(effects):
        for effect in effects:
            if effect.kind is EffectKind.PERMISSION:
                yield effect
            yield from walk(effect.children)

    (found,) = walk(ability.effects)
    return found


def test_lands_from_the_graveyard(ability):
    (land,) = permission(ability("Crucible of Worlds", "play lands")).restrictions
    assert land.act is Act.PLAY_LAND
    assert land.subject.types_all == CardType.LAND
    assert land.subject.zones == {Zone.GRAVEYARD}
    assert land.subject.owner is ControllerRelation.YOU


def test_lands_and_spells_each_keep_the_zone(ability):
    land, spell = permission(ability("Future Sight", "play lands and cast")).restrictions
    assert (land.act, spell.act) == (Act.PLAY_LAND, Act.CAST_SPELL)
    for one in (land, spell):
        assert one.subject.zones == {Zone.LIBRARY}
        assert one.subject.from_top == 1


def test_a_card_that_says_it_itself_works_from_that_zone(ability):
    crawler = ability("Gravecrawler", "from your graveyard")
    assert crawler.functions_in == {Zone.GRAVEYARD}
    assert not crawler.static_condition.is_always
    squee = ability("Squee, the Immortal", "from exile")
    assert squee.functions_in == {Zone.GRAVEYARD, Zone.EXILE}


def test_once_during_each_of_your_turns(ability):
    karador = ability("Karador, Ghost Chieftain", "once during each of your turns")
    assert karador.static_condition.kind is ConditionKind.IS_YOUR_TURN
    (spell,) = permission(karador).restrictions
    assert spell.per_turn == 1
    assert spell.subject.types_all == CardType.CREATURE


def test_once_each_turn_is_not_only_your_turn(ability):
    johann = ability("Johann, Apprentice Sorcerer", "once each turn")
    assert johann.static_condition.is_always
    assert permission(johann).restrictions[0].per_turn == 1


@pytest.mark.parametrize(
    "name, words, duration",
    [
        ("Act on Impulse", "play those cards", Duration.END_OF_TURN),
        ("Laelia, the Blade Reforged", "play that card this turn", Duration.END_OF_TURN),
        ("Light Up the Stage", "play those cards", Duration.END_OF_YOUR_NEXT_TURN),
        ("Haste Magic", "until your next end step", Duration.YOUR_NEXT_END_STEP),
        ("Hostage Taker", "remains exiled", Duration.WHILE_IN_ZONE),
    ],
)
def test_the_cards_just_exiled_for_a_stated_time(ability, name, words, duration):
    given = permission(ability(name, words))
    assert given.duration is duration
    assert given.targets.remembered


def test_mana_of_any_type(ability):
    assert permission(ability("Hostage Taker", "remains exiled")).restrictions[0].any_mana


def test_exiled_instead_of_going_to_the_graveyard(ability):
    (spell,) = permission(ability("Kess, Dissident Mage", "cast this way")).restrictions
    assert spell.exile_after and spell.per_turn == 1


def test_from_your_hand_without_paying(ability):
    (spell,) = permission(ability("Omniscience", "without paying")).restrictions
    assert spell.without_paying
    assert spell.subject.zones == {Zone.HAND}
    hand, top = permission(ability("One with the Multiverse", "without paying")).restrictions
    assert [one.subject.zones for one in (hand, top)] == [{Zone.HAND}, {Zone.LIBRARY}]
    assert hand.per_turn == top.per_turn == 1


def test_cast_that_card_with_no_time_stated_is_done_then_and_there(card_db):
    """CR 608.2g: "you may cast that card without paying its mana cost" as
    something resolves is an instruction, not a permission."""
    card_db.registry()
    for face in parse_card(card_db.lookup("Dazzling Sphinx")).faces:
        for one in face.abilities:
            assert all(effect.kind is not EffectKind.PERMISSION for effect in one.effects)


@pytest.mark.parametrize(
    "name, kind",
    [
        ("Exploration", EffectKind.EXTRA_LAND_DROP),
        ("Azusa, Lost but Seeking", EffectKind.EXTRA_LAND_DROP),
        ("Crucible of Worlds", EffectKind.PERMISSION),
    ],
)
def test_a_static_ability_holds_the_permission_itself_not_a_choice(ability, name, kind):
    """CR 604.1: a static ability never resolves, so there is nothing to choose."""
    assert [effect.kind for effect in ability(name, "you may play").effects] == [kind]


def test_a_condition_inside_a_condition_is_both(ability):
    cloud = ability("Cloud, Planet's Champion", "during your turn")
    assert cloud.static_condition.kind is ConditionKind.AND
    assert len(cloud.static_condition.operands) == 2

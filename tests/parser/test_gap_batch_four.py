"""The fourth batch of wordings: "named this", "a number of ... equal to ...",
counts of what is no object, dice and their tables, and two sentences whose
"and <player>" isn't another recipient of the damage."""

from __future__ import annotations

import pytest

from mtgfish.parser.compile import parse_card, working
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.query import Comparison, ConditionKind, PlayerScope, ValueKind


def nodes(card_db, name, starts=""):
    """Every effect node of the card's one ability that starts like this; it must work."""
    abilities = [a for a in parse_card(card_db.lookup(name)).faces[0].abilities if a.effects and a.text.startswith(starts)]
    assert abilities and all(working(a) for a in abilities), name
    return [n for e in abilities[0].effects for n in e.walk()]


def only(found, kind):
    (node,) = [n for n in found if n.kind is kind]
    return node


@pytest.mark.parametrize("name", ["Last Kiss", "Douse in Gloom"])
def test_damage_to_a_creature_and_you_gain_life(card_db, name):
    """"Deals 2 damage to target creature and you gain 2 life": you are dealt none."""
    found = nodes(card_db, name)
    damage = only(found, EffectKind.DAMAGE)
    assert damage.is_targeted and damage.players is None
    assert only(found, EffectKind.GAIN_LIFE).players.scope is PlayerScope.YOU


class TestNamedThis:
    def test_a_card_of_that_name(self, card_db):
        found = only(nodes(card_db, "Tempest Hawk", "Whenever"), EffectKind.SEARCH_LIBRARY)
        assert found.targets.named == ("Tempest Hawk",)

    def test_not_named_this(self, card_db):
        assert only(nodes(card_db, "Clever Conjurer"), EffectKind.UNTAP).targets.not_named == ("Clever Conjurer",)

    def test_in_a_count_and_after_a_number(self, card_db):
        amount = only(nodes(card_db, "Ancestral Anger", "Target"), EffectKind.MODIFY_PT).amount
        one, cards = amount.operands
        assert (amount.kind, one.constant, cards.filter.named) == (ValueKind.SUM, 1, ("Ancestral Anger",))


class TestANumberOf:
    def test_tokens_equal_to(self, card_db):
        amount = only(nodes(card_db, "Krenko, Tin Street Kingpin"), EffectKind.CREATE_TOKEN).amount
        assert amount.kind is ValueKind.POWER

    @pytest.mark.parametrize(
        "name, starts, kind",
        [
            ("Chittering Witch", "When", ValueKind.PLAYER_COUNT),
            ("Malakir Blood-Priest", "When", ValueKind.PARTY_SIZE),
            ("Thundering Djinn", "Whenever", ValueKind.EVENT_COUNT_THIS_TURN),
            ("Deluge of Doom", "", ValueKind.CARD_TYPES_AMONG),
        ],
    )
    def test_counts_of_what_is_no_object(self, card_db, name, starts, kind):
        found = [v for n in nodes(card_db, name, starts) for v in (n.amount, *n.amount.operands)]
        assert kind in {v.kind for v in found}

    def test_a_cost_less_for_each_party_member(self, card_db):
        cost = only(nodes(card_db, "Sea Gate Colossus", "This spell"), EffectKind.MODIFY_COST)
        assert cost.amount.operands[1].kind is ValueKind.PARTY_SIZE


class TestDice:
    def test_the_result_is_the_amount(self, card_db):
        found = nodes(card_db, "Ancient Copper Dragon", "Whenever")
        assert only(found, EffectKind.ROLL_DICE).dice_sides == 20
        assert only(found, EffectKind.CREATE_TOKEN).amount.kind is ValueKind.DIE_ROLL_RESULT

    def test_a_table_is_one_condition_a_row(self, card_db):
        """CR 706.3a: "1 - 9", "10 - 19" and "20"."""
        rows = [n for n in nodes(card_db, "Hoarding Ogre", "Whenever") if n.kind is EffectKind.CONDITIONAL]
        assert [r.condition.kind for r in rows] == [ConditionKind.AND, ConditionKind.AND, ConditionKind.VALUE_COMPARE]
        assert (rows[2].condition.constraint.comparison, rows[2].condition.constraint.value.constant) == (Comparison.EQ, 20)

    def test_what_is_added_to_the_roll(self, card_db):
        """CR 706.2: "Roll a d20 and add the number of cards in your hand."."""
        roll = only(nodes(card_db, "Diviner's Portent"), EffectKind.ROLL_DICE)
        assert roll.dice_add.kind is ValueKind.COUNT

    def test_that_much_is_the_result(self, card_db):
        """"If the result is 4 or less, this creature deals that much damage to you.\""""
        assert only(nodes(card_db, "Non-Human Cannonball"), EffectKind.DAMAGE).amount.kind is ValueKind.DIE_ROLL_RESULT


def test_no_maximum_hand_size_for_the_rest_of_the_game(card_db):
    assert only(nodes(card_db, "Ancient Silver Dragon", "Whenever"), EffectKind.PERMISSION).restrictions

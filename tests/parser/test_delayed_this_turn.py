""""Whenever/when ... this turn" (CR 603.7): a delayed trigger that ends with the turn."""

import pytest

from mtgfish.parser.compile import parse_card, working
from mtgfish.rules.cr600_spells_and_abilities.abilities import AbilityKind
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.enums import Duration


def delayed(card):
    abilities = [a for face in parse_card(card).faces for a in face.abilities]
    return [(a, e) for a in abilities for x in a.effects for e in x.walk() if e.kind is EffectKind.DELAYED_TRIGGER]


@pytest.mark.parametrize(
    ("name", "repeats"),
    [("Glimpse of Nature", True), ("Rite of Harmony", True), ("Together Forever", False), ("The Inner Light", True)],
)
def test_lasts_this_turn(card_db, name, repeats):
    [(_, effect)] = delayed(card_db.lookup(name))
    assert effect.duration is Duration.END_OF_TURN
    assert effect.repeats is repeats


def test_a_sorcerys_is_its_spell_ability(card_db):
    # As a triggered ability of the card it could never trigger (CR 113.6).
    [(ability, _)] = delayed(card_db.lookup("Glimpse of Nature"))
    assert ability.kind is AbilityKind.SPELL


def test_a_target_in_the_condition_is_not_read(card_db):
    """A placeholder at most: it never runs."""
    abilities = [a for face in parse_card(card_db.lookup("Graceful Reprieve")).faces for a in face.abilities]
    assert not any(working(a) for a in abilities) and delayed(card_db.lookup("Graceful Reprieve")) == []

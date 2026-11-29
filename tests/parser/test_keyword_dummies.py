"""Keyword dummies (L2): keywords the parser reads whole but the engine can't
carry out yet are built as a named DUMMY with their parameter
(cr702_keyword_impl.KEYWORD_DUMMIES), never a stand-in and never unread."""

from __future__ import annotations

import pytest

from mtgfish.parser import dummies
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.cr700_additional_rules.cr702_keyword_impl import (
    KEYWORD_DUMMIES,
    keyword_dummy_rule,
)
from mtgfish.rules.kernel.query import Value


def _dummy(card_db, name, keyword):
    from mtgfish.parser.compile import parse_card

    parsed = parse_card(card_db.lookup(name))
    (ability,) = [
        a for face in parsed.faces for a in face.abilities
        if a.text.lower().startswith(keyword.lower())
    ]
    (node,) = [n for e in ability.effects for n in e.walk()]
    assert node.kind is EffectKind.DUMMY
    return node


def test_every_keyword_dummy_is_registered():
    names = {d.name for d in dummies.DUMMIES}
    for key in KEYWORD_DUMMIES:
        assert keyword_dummy_rule(key) in names
    assert keyword_dummy_rule("For Mirrodin!") == "keyword-for-mirrodin"
    assert keyword_dummy_rule("Job select") == "keyword-job-select"


@pytest.mark.parametrize("name, keyword, amount", [
    ("Kozilek, Butcher of Truth", "Annihilator", 4),
    ("Mosswort Bridge", "Hideaway", 4),
    ("Marionette Master", "Fabricate", 3),
    ("Grapeshot", "Storm", 0),
    ("Gyre Sage", "Evolve", 0),
])
def test_the_amount_rides_on_the_dummy(card_db, name, keyword, amount):
    node = _dummy(card_db, name, keyword)
    assert node.rule == keyword_dummy_rule(keyword)
    assert node.amount == Value.of(amount)


@pytest.mark.parametrize("name, keyword, mana", [
    ("Aloe Alchemist", "Plot", "{1}{G}"),
    ("Fanatic of Rhonas", "Eternalize", "{2}{G}{G}"),
    ("Impulsive Pilferer", "Encore", "{3}{R}"),
])
def test_the_cost_rides_on_the_dummy(card_db, name, keyword, mana):
    node = _dummy(card_db, name, keyword)
    assert node.rule == keyword_dummy_rule(keyword)
    assert str(node.pay_cost.mana_component) == mana


def test_impending_carries_both_its_counters_and_its_cost(card_db):
    node = _dummy(card_db, "Overlord of the Hauntwoods", "Impending")
    assert node.amount == Value.of(4)
    assert str(node.pay_cost.mana_component) == "{1}{G}{G}"


def test_gift_carries_what_is_given(card_db):
    node = _dummy(card_db, "Dawn's Truce", "Gift")
    assert node.rule == "keyword-gift"
    assert node.keywords == ("a card",)
    assert _dummy(card_db, "Into the Flood Maw", "Gift").keywords == ("a tapped fish",)

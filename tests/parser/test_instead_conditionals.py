""""If X, instead do Y" / "do Y instead if X" read as a CONDITIONAL whose
otherwise branch is the instruction "instead" replaces (CR 608.2c); an
instant's ability-word paragraph is part of its one spell ability (CR
113.3a); "it deals 4 damage instead" is the damage before it with another
amount. Real Oracle texts; the near misses stay unread."""

from __future__ import annotations

import pytest

from mtgfish.parser.compile import has_unread_placeholder, parse_card
from mtgfish.rules.cr600_spells_and_abilities.abilities import AbilityKind
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind


def _abilities(card_db, name):
    return parse_card(card_db.lookup(name)).faces[0].abilities


def _read(ability) -> bool:
    """Read whole, with no placeholder (named or unread) left in it."""
    nodes = [node for effect in ability.effects for node in effect.walk()]
    return not ability.unparsed and not has_unread_placeholder(ability) and all(
        node.kind is not EffectKind.DUMMY for node in nodes
    )


def _amounts(effects):
    return [e.amount.constant for e in effects]


def test_galvanic_blast_metalcraft_paragraph_joins_the_spell(card_db):
    abilities = _abilities(card_db, "Galvanic Blast")
    assert len(abilities) == 1
    (spell,) = abilities
    assert spell.kind is AbilityKind.SPELL and _read(spell)
    (conditional,) = spell.effects
    assert conditional.kind is EffectKind.CONDITIONAL and conditional.is_targeted
    assert _amounts(conditional.children) == [4] and _amounts(conditional.otherwise) == [2]
    assert all(e.same_target for e in conditional.children + conditional.otherwise)


def test_tragic_slip_trailing_condition_on_that_creature(card_db):
    (spell,) = _abilities(card_db, "Tragic Slip")
    assert _read(spell)
    (conditional,) = spell.effects
    assert conditional.is_targeted
    (instead,) = conditional.children
    (otherwise,) = conditional.otherwise
    assert instead.kind is otherwise.kind is EffectKind.MODIFY_PT
    assert instead.duration == otherwise.duration


def test_feed_the_clan_untargeted(card_db):
    (spell,) = _abilities(card_db, "Feed the Clan")
    assert _read(spell)
    (conditional,) = spell.effects
    assert not conditional.is_targeted
    assert _amounts(conditional.children) == [10] and _amounts(conditional.otherwise) == [5]


def test_court_of_ire_triggered_it_deals_more_instead(card_db):
    upkeep = next(a for a in _abilities(card_db, "Court of Ire") if "upkeep" in a.text)
    assert _read(upkeep)
    (conditional,) = upkeep.effects
    assert _amounts(conditional.children) == [7] and _amounts(conditional.otherwise) == [2]


@pytest.mark.parametrize(
    "name",
    [
        # "If that land is a Mountain": the land isn't the damage's target,
        # which the conditional holding the target would make "that".
        "Akoum Hellkite",
        # "gets -4/-4 instead": no duration, so read as written it'd last forever.
        "Festering Newt",
        # "X plus 2 damage": the amount isn't read.
        "Crater's Claws",
    ],
)
def test_near_misses_stay_unread(card_db, name):
    abilities = _abilities(card_db, name)
    assert not all(_read(a) for a in abilities if "instead" in a.text)

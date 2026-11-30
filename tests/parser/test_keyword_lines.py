"""parser-2 batch 5: ability words with a number or a lower-case ability,
Solved / ∞ around whole abilities, "To solve", deck-building keyword
arguments, Partner with, and dummy keywords with a quality."""

from __future__ import annotations

from mtgfish.parser.normalize import _strip_ability_word
from mtgfish.rules.cr600_spells_and_abilities.abilities import AbilityKind
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.query import ConditionKind, PlayerScope


def _abilities(card_db, name):
    from mtgfish.parser.compile import parse_card

    return [a for f in parse_card(card_db.lookup(name)).faces for a in f.abilities]


def test_ability_words_with_a_number_or_a_lower_case_ability():
    assert _strip_ability_word("Descend 4 - This creature gets +3/+0.") == "This creature gets +3/+0."
    assert _strip_ability_word("Domain - its power is equal to X.") == "its power is equal to X."
    # Not an ability word: kept.
    assert _strip_ability_word("Equip - Pay 3 life") == "Equip - Pay 3 life"


def test_solved_wraps_a_triggered_ability(card_db):
    solved = next(a for a in _abilities(card_db, "Case of the Ransacked Lab") if a.text.startswith("Solved"))
    assert solved.static_condition.kind is ConditionKind.IS_SOLVED
    (grant,) = solved.effects
    assert grant.kind is EffectKind.GRANT_ABILITY
    assert grant.granted_abilities[0].kind is AbilityKind.TRIGGERED


def test_to_solve_checks_at_your_end_step(card_db):
    check = next(a for a in _abilities(card_db, "Case of the Locked Hothouse") if a.text.startswith("To solve"))
    assert check.kind is AbilityKind.TRIGGERED
    assert check.trigger.players.scope is PlayerScope.YOU
    assert check.effects[0].kind is EffectKind.BECOME_SOLVED
    assert check.trigger.intervening_if.kind is ConditionKind.AND


def test_infinity_gates_on_harnessed(card_db):
    stone = next(a for a in _abilities(card_db, "The Soul Stone") if a.text.startswith("∞"))
    assert stone.kind is AbilityKind.TRIGGERED
    assert stone.static_condition.kind is ConditionKind.IS_HARNESSED


def test_partner_variants_and_companion_read_bare(card_db):
    partner = next(a for a in _abilities(card_db, "Bjorna, Nightfall Alchemist") if a.text.startswith("Partner"))
    assert partner.keyword == "Partner" and not partner.effects
    companion = next(a for a in _abilities(card_db, "Lurrus of the Dream-Den") if a.text.startswith("Companion"))
    assert companion.keyword == "Companion"


def test_partner_with_is_its_dummy_with_the_name(card_db):
    ability = next(a for a in _abilities(card_db, "Alisaie Leveilleur") if a.text.startswith("Partner"))
    assert ability.keyword == "Partner with"
    (dummy,) = ability.effects
    assert dummy.rule == "keyword-partner-with" and dummy.keywords == ("Alphinaud Leveilleur",)


def test_splice_carries_its_quality_and_cost(card_db):
    (dummy,) = next(a for a in _abilities(card_db, "Desperate Ritual") if a.text.startswith("Splice")).effects
    assert dummy.rule == "keyword-splice" and dummy.keywords == ("onto Arcane",)
    assert str(dummy.pay_cost.mana_component) == "{1}{R}"

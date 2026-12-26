"""ROADMAP "Parsed vs working": outlines kept around an unread body,
placeholder costs, inert nodes as placeholders, flags, and the two numbers."""

from __future__ import annotations

from types import SimpleNamespace

from mtgfish.parser import dummies
from mtgfish.parser.compile import (
    has_unread_placeholder,
    parse_card,
    parse_face,
    parsed,
    understood,
    working,
)
from mtgfish.rules.cr100_game_concepts.cr118_costs import CostKind
from mtgfish.rules.cr600_spells_and_abilities.abilities import AbilityKind
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind


def _ability(card_db, name, start):
    card = parse_card(card_db.lookup(name))
    return card, next(a for f in card.faces for a in f.abilities if a.text.startswith(start))


def test_an_unread_body_keeps_its_outline(card_db):
    card, ability = _ability(card_db, "Twenty-Toed Toad", "Whenever this creature attacks")
    assert ability.kind is AbilityKind.TRIGGERED and ability.trigger is not None
    (dummy,) = ability.effects
    assert dummy.kind is EffectKind.DUMMY and dummy.rule == "unread-triggered-if-there-are"
    # Parsed, but not read and not working; the failure stays recorded.
    assert parsed(ability) and not understood(ability) and not working(ability)
    assert not card.fully_parsed and card.failures


def test_a_static_outline():
    # a made-up sentence: a real card's could be read, or named, one day
    face = SimpleNamespace(
        name="Test Card",
        oracle_text="Your left hand is a sandwich.",
        type_line=None,
        keywords=(),
    )
    (ability,) = parse_face(SimpleNamespace(faces=[face]), 0).abilities
    assert ability.kind is AbilityKind.STATIC and has_unread_placeholder(ability)
    assert ability.effects[0].rule == "unread-plain-your-left-hand"


def test_an_unreadable_cost_is_a_placeholder_that_can_never_be_paid(card_db):
    _, ability = _ability(card_db, "Sunforger", "{R}{W}, Unattach")
    assert ability.kind is AbilityKind.ACTIVATED
    assert CostKind.UNPARSED in {c.kind for c in ability.cost.components}
    assert parsed(ability) and not understood(ability) and not working(ability)


def test_an_inert_node_becomes_a_placeholder(card_db):
    faces = parse_card(card_db.lookup("Walk-In Closet // Forgotten Cellar")).faces
    (ability,) = [a for f in faces for a in f.abilities if a.text.startswith("When you unlock")]
    rules = [n.rule for e in ability.effects for n in e.walk() if n.kind is EffectKind.DUMMY]
    assert any(rule.startswith("unread-inert-") for rule in rules)
    assert not any(n.kind is EffectKind.UNPARSED for e in ability.effects for n in e.walk())


def test_a_read_card_is_untouched(card_db):
    card = parse_card(card_db.lookup("Lightning Bolt"))
    assert card.fully_parsed and all(working(a) for a in card.faces[0].abilities)


def test_flags():
    assert dummies.placeholder_flags("This creature enters tapped.") == ("drawback",)
    assert dummies.placeholder_flags("At the beginning of your upkeep, sacrifice it unless you pay {2}.") == ("drawback",)
    assert "replacement" in dummies.placeholder_flags("If a source would deal damage to you, prevent that damage.")
    assert dummies.placeholder_flags("Draw a card.") == ()
    assert dummies.flags_of("mana-spent-trigger") == {"bonus"}
    assert dummies.flags_of("unread-plain-x", ("drawback",)) == {"drawback"}
    # A bonus placeholder doesn't stop its ability from working; an unbuilt one does.
    assert dummies.is_working("mana-spent-trigger")
    assert not dummies.is_working("unread-plain-x", ("drawback",))


def test_census_reports_parsed_and_working():
    from mtgfish.tools.census import card_parsed, card_working, parsed_working

    read = {"name": "A", "status": "ok", "rank": 1, "abilities": [{"ok": True, "parsed": True, "working": True}]}
    outline = {"name": "B", "status": "failed", "rank": 2, "abilities": [{"ok": False, "parsed": True, "working": False}]}
    unread = {"name": "C", "status": "failed", "rank": 3, "abilities": [{"ok": False, "parsed": False, "working": False}]}
    assert [card_parsed(r) for r in (read, outline, unread)] == [True, True, False]
    assert [card_working(r) for r in (read, outline, unread)] == [True, False, False]
    assert "Parsed:     cards 2 of 3" in parsed_working([read, outline, unread])


def test_unlock_counts_cards_waiting_on_one_kind_only():
    from mtgfish.tools.dummy_report import tally_records

    one = {"name": "A", "rank": 5, "abilities": [{"ok": False, "parsed": True, "dummies": [["unread-plain-x", []]]}]}
    two = {"name": "B", "rank": 6, "abilities": [{"ok": False, "parsed": True, "dummies": [["unread-plain-x", []], ["unread-plain-y", []]]}]}
    counts = tally_records([one, two])
    assert set(counts["unread-plain-x"]["unlock"]) == {"A"}
    assert counts["unread-plain-y"]["unlock"] == {}


def test_a_trigger_read_only_partly_is_approximate(card_db):
    """ROADMAP safeguard 4: Market Gnome's trigger stops at "exiled from the
    battlefield" (its "while you're activating a craft ability" unread), so
    the outline's placeholder is approximate-trigger, never the wider trigger
    with an unread body."""
    _, ability = _ability(card_db, "Market Gnome", "When this creature is exiled")
    (dummy,) = ability.effects
    assert dummy.rule == "approximate-trigger"
    assert has_unread_placeholder(ability) and not understood(ability) and not working(ability)


def test_an_unread_trigger_keeps_an_outline_that_never_fires(card_db):
    """Kutzil: the trigger can't be read, the body can. The outline watches
    no event (never fires) and waits on its unread-trigger-* placeholder."""
    _, ability = _ability(card_db, "Kutzil, Malamet Exemplar", "Whenever one or more")
    assert ability.kind is AbilityKind.TRIGGERED and not ability.trigger.event_kinds
    first, *body = ability.effects
    assert first.kind is EffectKind.DUMMY and first.rule == "unread-trigger-one-or-more"
    assert [e.kind for e in body] == [EffectKind.DRAW]
    assert parsed(ability) and not understood(ability) and not working(ability)


def test_a_delayed_trigger_on_a_spell_is_no_ability_of_the_card(card_db):
    """Pact of Negation's upkeep line is a delayed trigger the spell makes
    (CR 603.7), at *your* next upkeep, not a triggered ability of the card."""
    from mtgfish.rules.kernel.query import YOU

    _, ability = _ability(card_db, "Pact of Negation", "At the beginning")
    assert ability.kind is AbilityKind.SPELL and ability.trigger is None
    (delayed,) = ability.effects
    assert delayed.kind is EffectKind.DELAYED_TRIGGER and delayed.trigger.players == YOU


def test_an_unreadable_mode_is_a_placeholder_mode(card_db):
    """Heliod's Intervention: the header and the readable mode are kept; the
    second is an unread-modal-* placeholder (the spell is inactive until built)."""
    _, ability = _ability(card_db, "Heliod's Intervention", "Choose one")
    (modal,) = ability.effects
    assert modal.kind is EffectKind.CHOOSE_MODE and len(modal.children) == 2
    (dummy,) = modal.children[1].children
    assert dummy.rule == "unread-modal-target-player-gains"
    assert parsed(ability) and not understood(ability)

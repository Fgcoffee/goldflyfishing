"""Replicate on a targeted spell, and where warp may cast from."""

from __future__ import annotations

from mtgfish.parser import parse_card
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.cr700_additional_rules.cr702_keyword_impl import KeywordInstance, build
from mtgfish.rules.kernel.enums import Zone


def test_replicate_on_a_targeted_spell_is_read(card_db):
    """CR 702.56a: each copy may choose new targets, and the engine's
    replicate copies carry that permission (CR 707.10c), so Pyromatics
    ("Replicate {1}{R}", 1 damage to any target) is read.

    Reiterating Bolt too, now that its "Replicate - Pay {E}{E}{E}" cost is
    read as energy (read as a bare "Replicate", it once copied for nothing)."""
    from mtgfish.rules.cr100_game_concepts.cr118_costs import CostKind

    assert parse_card(card_db.lookup("Pyromatics")).fully_parsed
    bolt = parse_card(card_db.lookup("Reiterating Bolt"))
    assert bolt.fully_parsed
    replicate = next(a for a in bolt.faces[0].abilities if a.keyword == "Replicate")
    assert [c.kind for c in replicate.additional_cost.cost.components] == [CostKind.PAY_ENERGY]


def test_warp_casts_from_hand_only():
    """CR 702.185a: "cast this card from your hand" - not the command zone."""
    (ability,) = build(KeywordInstance("Warp"))
    assert ability.alternative_cost.from_zone is Zone.HAND


def _copy_keywords(card_db, name):
    parsed = parse_card(card_db.lookup(name))
    return parsed, [
        n.keywords
        for face in parsed.faces
        for a in face.abilities
        for e in a.effects
        for n in e.walk()
        if n.kind.name == "COPY_SPELL"
    ]


def test_the_copy_rider_is_carried_onto_the_copy(card_db):
    """CR 707.10c: Twincast's "You may choose new targets for the copy" is the
    copy's MAY_CHOOSE_NEW_TARGETS; the engine's copy keeps its targets
    without it."""
    parsed, keywords = _copy_keywords(card_db, "Twincast")
    assert parsed.fully_parsed
    assert keywords == [("may choose new targets",)]


def test_a_rider_after_another_instruction_is_a_named_kind(card_db):
    """Narset's Reversal: "Copy target instant or sorcery spell, then return it
    to its owner's hand. You may choose new targets for the copy." The rider
    is not carried onto the copy there, so the words are never read as a plain
    copy: they are a kind of their own."""
    parsed = parse_card(card_db.lookup("Narset's Reversal"))
    effects = [n for f in parsed.faces for a in f.abilities for e in a.effects for n in e.walk()]
    assert [(e.kind, e.rule) for e in effects] == [(EffectKind.DUMMY, "copy-then-return-spell")]

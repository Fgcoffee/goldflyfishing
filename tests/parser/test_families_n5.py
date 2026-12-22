"""Family N5 placeholder kinds: static abilities at the end of the gap
(mtgfish/parser/families/n5_statics.py), and the family M and N1 kinds widened
for them. Phrases are real cards' lines, the card's name already "this"."""

from __future__ import annotations

import pytest

from mtgfish.parser import dummies
from mtgfish.parser.families import n5_statics

MATCHES = [
    ("is-stated-colour", "All creatures are black."),
    ("is-stated-colour", "All Slivers are colorless."),
    ("is-stated-colour", "All nonland permanents are the chosen color."),
    ("is-stated-type", "All Mountains are Plains."),
    ("is-stated-type", "Lands you control are the chosen type in addition to their other types."),
    ("is-stated-type", "Basic lands of the first chosen type are the second chosen type."),
    ("is-stated-type", "This land is every nonbasic land type."),
    ("is-stated-type", "All nonland permanents are legendary."),
    ("is-stated-type", "this isn't legendary if it's a token."),
    ("is-stated-type", "All lands are no longer snow."),
    ("is-stated-type", "During turns other than yours, this Vehicle is an artifact creature."),
    ("is-stated-type", "Creatures you control are Angels in addition to their other types."),
    ("is-creature-with-stated-pt", "All Swamps are 1/1 black creatures that are still lands."),
    (
        "is-creature-with-stated-pt",
        "Forests you control are 1/1 green Elf creatures that are still lands.",
    ),
    (
        "is-creature-with-stated-pt",
        "During your turn, this creature is a Bear with base power and toughness 4/2.",
    ),
    (
        "sets-base-power-or-toughness-alone",
        "Creatures your opponents control have base toughness 1.",
    ),
    (
        "sets-base-power-or-toughness-alone",
        "Until end of turn, target creature has base power 1 or base toughness 1.",
    ),
    ("sets-base-power-or-toughness-alone", "It has base toughness 1 until end of turn"),
    (
        "sets-base-power-or-toughness-alone",
        "Until end of turn, this creature has base power 4 and gains trample.",
    ),
    (
        "group-has-quoted-ability",
        'Creatures you control have "Whenever one or more counters are put on this creature for the first time each'
        ' turn, draw a card."',
    ),
    (
        "group-has-quoted-ability",
        'This Saga gains "Landfall - Whenever a land you control enters, create a 1/1 token."',
    ),
    ("loses-abilities-described", "All lands lose all abilities except mana abilities."),
    ("controls-enchanted-described", "The monarch controls enchanted creature."),
    ("controls-enchanted-described", "You control enchanted artifact creature."),
    ("your-spells-have-keyword", "The first spell you cast from exile each turn has cascade."),
    ("your-spells-have-keyword", "Enchantment spells you cast have affinity for Auras."),
    ("your-spells-have-keyword", "Creature spells you cast gain offspring {2} as you cast them."),
    (
        "your-spells-have-keyword",
        "The first instant or sorcery spell you cast each turn has casualty 2.",
    ),
    ("keyword-number-counted", "Firebending X, where X is its power."),
    (
        "keyword-number-counted",
        "this has annihilator X, where X is the number of +1/+1 counters on it.",
    ),
    ("keyword-action-as-described", "discover X, where X is the greatest power among them"),
    (
        "casualty-x-starting-loyalty",
        "Casualty X. The copy isn't legendary and has starting loyalty X.",
    ),
    ("x-value-limited", "Kicker {X}. X can't be 0."),
    ("offering", "Fox offering"),
    ("described-landwalk", "Snow swampwalk"),
    ("described-landwalk", "Snow landwalk"),
    (
        "described-landwalk",
        "For each basic land type among lands you control, this creature has landwalk of that type.",
    ),
    ("landcycling-described", "Artifact landcycling {2}"),
    (
        "activated-abilities-cant-be-activated",
        "Activated abilities of artifacts can't be activated.",
    ),
    (
        "activated-abilities-cant-be-activated",
        "Activated abilities of creatures can't be activated unless they're mana abilities.",
    ),
    (
        "activated-abilities-cant-be-activated",
        "Enchanted creature's activated abilities can't be activated.",
    ),
    (
        "activated-abilities-cant-be-activated",
        "Players can't activate planeswalkers' loyalty abilities.",
    ),
    ("player-cant-do-action", "Players can't cycle cards."),
    ("spells-cant-be-cast", "Noncreature spells with mana value 4 or greater can't be cast."),
    ("spells-cant-be-cast", "Noncreature spells with {X} in their mana costs can't be cast."),
    ("spells-cant-be-cast", "Creature spells can't be cast."),
    ("spells-cant-be-cast", "Players can't cast spells with the same name as the exiled card."),
    ("spells-cant-be-cast", "Enchanted player can't cast more than one spell each turn."),
    ("spells-cant-be-cast", "Players can cast spells only during their own turns."),
    ("cast-this-condition", "You can't cast this unless an opponent lost life this turn."),
    ("cast-this-condition", "You can't cast this if you've played a land this turn."),
    (
        "cant-after-doing-this-turn",
        "Each opponent who cast a spell this turn can't attack with creatures.",
    ),
    (
        "cant-after-doing-this-turn",
        "Each opponent who attacked with a creature this turn can't cast spells.",
    ),
    (
        "cant-after-doing-this-turn",
        "Each opponent who controls more lands than you can't play lands.",
    ),
    ("cant-have-done-to-it", "Permanents can't phase in."),
    ("cant-have-done-to-it", "This creature can't be equipped."),
    (
        "cant-have-done-to-it",
        "As long as enchanted creature is face down, it can't be turned face up.",
    ),
    (
        "attach-only-to-described",
        "This Equipment can be attached only to a creature with power 3 or greater.",
    ),
    ("counters-limited", "Creatures your opponents control can't have +1/+1 counters put on them."),
    ("counters-limited", "this can't have more than seven dream counters on it."),
    (
        "cant-have-done-to-it",
        "Stun counters can't be removed from permanents your opponents control.",
    ),
    ("all-able-block-this", "All Walls able to block this creature do so."),
    ("all-able-block-this", "All creatures with flying able to block this creature do so."),
    ("must-be-blocked-described", "This creature must be blocked by exactly one creature if able."),
    ("must-be-blocked-described", "As long as this is equipped, it must be blocked if able."),
    (
        "attack-requirement-described",
        "All creatures attack enchanted creature's controller each combat if able.",
    ),
    (
        "attack-or-block-restriction-described",
        "Your opponents can't block with creatures with even mana values.",
    ),
    (
        "attack-or-block-restriction-described",
        "Boars you control can't be blocked by more than one creature.",
    ),
    (
        "tapped-creatures-can-block",
        "Tapped creatures you control can block as though they were untapped.",
    ),
    (
        "group-is-goaded",
        "Creatures your opponents control with power less than its power are goaded.",
    ),
    ("group-is-goaded", "Enchanted creature is goaded."),
    ("as-enters-do", "As this enchantment enters, note your life total."),
    ("as-enters-do", "As this creature enters, turn all other nontoken creatures face down."),
    ("as-enters-do", "As this creature enters, each player chooses war or peace."),
    ("as-turned-face-up-do", "As this creature is turned face up, put five +1/+1 counters on it."),
    ("as-transforms-do", "As this permanent transforms into this, attach it to a player."),
    (
        "as-becomes-attached-choose",
        "As this Equipment becomes attached to a creature, choose a color.",
    ),
    (
        "others-enter-with-stated-counters",
        "Spacecraft you control enter with two additional charge counters on them.",
    ),
    (
        "others-enter-with-stated-counters",
        "Face-down creatures you control enter with a flying counter on them.",
    ),
    ("spend-only-or-as-described", "Spend only mana produced by basic lands to cast this spell."),
    ("spend-only-or-as-described", "You can't spend mana to cast this spell."),
    ("spend-only-or-as-described", "You may spend white mana as though it were red mana."),
    ("described-cost-changed", "The first card you foretell each turn costs {0} to foretell."),
    ("described-cost-changed", "Spells that target this creature cost {2} less to cast."),
    (
        "described-cost-changed",
        "For each {B} in a cost, you may pay 2 life rather than pay that mana.",
    ),
    (
        "untap-group-during-others-untap-step",
        "Untap all Archers you control during each other player's untap step.",
    ),
    ("player-cant-do-action", "You can't untap more than one land during your untap step."),
    (
        "may-look-at-hidden-cards",
        "You may look at face-down creatures your opponents control any time.",
    ),
    ("may-look-at-hidden-cards", "You may look at cards exiled with this creature."),
    (
        "abilities-trigger-additional-time-described",
        "Room abilities of dungeons you own trigger an additional time.",
    ),
    (
        "ability-limit-raised",
        "Each power-up ability of permanents you control can be activated an additional time.",
    ),
    ("damage-dealt-as-though-wither", "All damage is dealt as though its source had wither."),
    ("marked-damage-stays", "Damage isn't removed from this creature during cleanup steps."),
    ("discard-any-time", "You may discard this card any time you could cast an instant."),
    (
        "attacker-chooses-blocks",
        "The attacking player chooses how each creature blocks each combat.",
    ),
    ("space-sculptor", "Space sculptor"),
    # kinds of families M and N1, widened
    ("skip-step", "Players skip their untap steps."),
    ("others-enter-tapped", "Creatures played by your opponents enter tapped."),
    ("cant-be-targeted-by-quality", "Creatures can't be the targets of spells."),
    (
        "hexproof-from-described",
        "Each other creature you control has hexproof from each of its colors.",
    ),
    ("protection-from-chosen-or-each", "All Slivers have protection from the chosen color."),
    ("protection-from-chosen-or-each", "Each creature has protection from each of its colors."),
    (
        "protection-from-chosen-or-each",
        "Target permanent you control gains protection from each of your opponents until end of turn.",
    ),
    ("protection-from-chosen-or-each", "Wraiths you control have protection from Ring-bearers."),
    (
        "gains-keyword-of-choice",
        "target creature gains your choice of lifelink or indestructible until end of turn",
    ),
    ("pt-swap-choice", "target creature gets +2/-2 or -2/+2 until end of turn"),
    ("sets-own-color", "Target creature you control becomes all colors until end of turn."),
    ("becomes-prepared", "Each creature you control becomes prepared."),
    (
        "saddles-crews-as-though-greater",
        "This creature crews Vehicles as though its power were 2 greater.",
    ),
    (
        "has-abilities-of-others",
        "Each other planeswalker you control has the loyalty abilities of this.",
    ),
    (
        "has-abilities-of-others",
        "Creatures you control with +1/+1 counters on them have all activated abilities of all creature cards"
        " exiled with this.",
    ),
    (
        "grants-keyword-to-cards",
        "Creature cards you own that aren't on the battlefield have flash.",
    ),
    ("equip-described", "Equip Shaman, Warlock, or Wizard {1}"),
    ("equip-described", "Equipment you control have equip Knight {0}."),
]


@pytest.mark.parametrize(("kind", "words"), MATCHES)
def test_names_the_kind(kind, words):
    found = dummies.whole(words)
    assert found is not None and found.name == kind, (words, found and found.name)


NON_MATCHES = [
    "Creatures you control get +1/+1.",
    "Creatures you control have flying.",
    "Target creature gains flying until end of turn.",
    "Spells you cast cost {1} less to cast.",
    "Each opponent can't cast spells this turn. Draw a card.",
    "It's still a land.",
    "If you control an artifact, draw a card.",
    "As this creature enters, choose a color.",
    "This creature enters with two +1/+1 counters on it.",
    "This creature can't be blocked.",
    "Target player draws two cards.",
    "Until end of turn, target creature loses all abilities and has base power and toughness 1/1.",
]


@pytest.mark.parametrize("words", NON_MATCHES)
def test_leaves_alone(words):
    found = dummies.whole(words)
    assert found is None or found.name not in {d.name for d in n5_statics.DUMMIES}, (
        words,
        found and found.name,
    )


def test_each_kind_cites_a_rule():
    for d in n5_statics.DUMMIES:
        assert d.rule and d.needs and (d.whole or d.rider), d.name

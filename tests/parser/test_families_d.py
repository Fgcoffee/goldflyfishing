"""Family D placeholder kinds: combat, attack/block rules, timing limits,
modes and choices (mtgfish/parser/families/d_combat_timing.py). Phrases are
from the unread queue (prototypes/bricks/reports/whole_body.tsv), with the
card's name already "this"."""

from __future__ import annotations

import pytest

from mtgfish.parser import dummies
from mtgfish.parser.families import d_combat_timing

MATCHES = [
    ("block-additional-creatures", "this can block an additional creature each combat"),
    ("block-additional-creatures", "this can block any number of creatures"),
    ("block-additional-creatures", "this can block an additional seven creatures each combat"),
    ("block-additional-creatures", "as long as this is a creature, it can block an additional creature each combat"),
    ("block-additional-creatures", "this can block an additional creature each combat for each equipment attached to this"),
    ("block-as-though-evasion", "this can block creatures with shadow as though it had shadow"),
    ("block-as-though-evasion", "this can block Dragons as though it had reach"),
    ("landwalk-ignored", "creatures with islandwalk can be blocked as though they didn't have islandwalk"),
    ("landwalk-ignored", "creatures with landwalk abilities can be blocked as though they didn't have those abilities"),
    ("blocker-filter-restriction", "creatures with power less than this's power can't block it"),
    ("blocker-filter-restriction", "target creature can't block this this turn"),
    ("blocker-filter-restriction", "this can't be blocked by creatures with greater power"),
    ("blocker-filter-restriction", "equipped creature can't be blocked except by Walls"),
    ("blocker-filter-restriction", "target creature can't be blocked this turn except by artifact creatures and/or red creatures"),
    ("min-blockers", "this can't be blocked except by three or more creatures"),
    ("min-blockers", "each creature you control with menace can't be blocked except by three or more creatures"),
    ("block-requirement", "target creature blocks this turn if able"),
    ("block-requirement", "this blocks each combat if able"),
    ("block-requirement", "have target creature block it this turn if able"),
    ("block-requirement", "target creature blocks target creature this turn if able"),
    ("lure-this-turn", "all creatures able to block target creature this turn do so"),
    ("max-attackers-blockers", "no more than one creature can attack each combat"),
    ("max-attackers-blockers", "no more than two creatures can attack you each combat"),
    ("max-attackers-blockers", "each opponent can't block with more than one creature this combat"),
    ("choose-attackers-blockers", "you choose which creatures block this combat"),
    ("choose-attackers-blockers", "you choose which creatures attack this turn"),
    ("attack-requirement", "target creature attacks this turn if able"),
    ("attack-requirement", "this attacks that player this combat if able"),
    ("attack-requirement", "this attacks or blocks each combat if able"),
    ("attack-requirement", "creatures your opponents control attack this turn if able"),
    ("attack-requirement", "attacks each combat if able"),
    ("attack-requirement", "this attacks each combat if able unless you control a creature named advocate of the Beast"),
    ("attack-as-though-no-defender", "this can attack this turn as though it didn't have defender"),
    ("attack-as-though-no-defender", "creatures you control can attack as though they didn't have defender"),
    ("attack-as-though-no-defender", "as long as this has a +1/+1 counter on it, it can attack as though it didn't have defender"),
    ("attack-as-though-haste", "enchanted creature can attack as though it had haste"),
    ("attack-block-alone-restriction", "this can't attack or block alone"),
    ("attack-block-alone-restriction", "this can't attack alone"),
    ("attack-block-alone-restriction", "this can only attack alone"),
    ("exert-as-attacks", "exert this as it attacks"),
    ("exert-as-attacks", "You may exert this creature as it attacks."),
    ("assign-damage-as-though-unblocked", "have this assign its combat damage as though it weren't blocked"),
    ("assign-damage-as-though-unblocked", "have creatures you control assign their combat damage this turn as though they weren't blocked"),
    ("assign-damage-as-though-unblocked", "for each creature you control with no abilities, you may have that creature assign its combat damage as though it weren't blocked"),
    ("remove-from-combat", "remove target attacking or blocking creature from combat"),
    ("remove-from-combat", "remove target creature defending player controls from combat"),
    ("additional-combat-phase", "after the first combat phase this turn, there's an additional combat phase"),
    ("additional-combat-phase", "there is an additional combat phase after this phase, followed by an additional main phase"),
    ("untap-attackers", "untap all creatures you control that attacked this turn"),
    ("untap-attackers", "at the beginning of that combat, untap all creatures that attacked this turn"),
    ("untap-limit", "players can't untap more than one creature during their untap steps"),
    ("untap-limit", "as long as this is untapped, players can't untap more than two permanents during their untap steps"),
    ("once-per-turn-permission", "once during each of your turns"),
    ("once-per-turn-permission", "once each turn"),
    ("trigger-once-each-turn", "do this only once each turn"),
    ("activation-by-other-players", "may activate this ability"),
    ("activation-by-other-players", "Any player may activate this ability but only during their turn before the end step."),
    ("activation-by-other-players", "Only your opponents may activate this ability and only as a sorcery."),
    ("choose-same-mode-more-than-once", "choose the same mode more than once"),
    ("choose-same-mode-more-than-once", "You may choose the same mode more than once."),
    ("pawprint-modes", "choose up to five {P} worth of modes"),
    ("choose-on-resolution", "choose a creature you control"),
    ("choose-on-resolution", "for each opponent, choose a nonland permanent that player controls"),
    ("choose-on-resolution", "you choose one of them"),
    ("choose-on-resolution", "choose an opponent"),
    ("triggers-additional-time", "that ability triggers an additional time"),
    ("triggers-additional-time", "If a triggered ability of an Ally you control triggers, that ability triggers an additional time."),
    ("piles-choose-attackers", "separate all creatures that player controls into two piles. only creatures in the pile of their choice can attack this turn"),
    ("pay-or-cant-attack-you", "if you're the monarch, that opponent may pay {x}, where x is the number of cards in their hand. if they don't, they can't attack you this combat"),
    ("turn-face-down-or-up", "turn this face down"),
    ("turn-face-down-or-up", "turn it face up"),
    ("turn-face-down-or-up", "turn target creature with a morph ability face down"),
]

NEAR_MISSES = [
    # Existing kinds keep their phrases.
    ("max-one-blocker", "this can't be blocked by more than one creature"),
    ("must-be-blocked-if-able", "this must be blocked if able"),
    ("lure", "all creatures able to block this do so"),
    # A second clause is not a subject.
    (None, "untap it and it can't be blocked by creatures with greater power this combat"),
    (None, "equal to its toughness rather than its power and can attack as though it didn't have defender"),
    # A player's requirement to attack with some creature is a different rule.
    (None, "each opponent must attack you or a planeswalker you control with at least one creature each combat if able"),
    (None, "this can block only creatures with flying"),
    ("assigns-damage-by-toughness", "equal to its toughness rather than its power"),
    (None, "no more than two spells can be cast each turn"),
    (None, "exert target creature"),
    (None, "remove this from combat and it can't block this turn"),
    (None, "activate only once each turn"),
    (None, "choose target opponent"),
    (None, "choose a creature type other than Wall"),
    (None, "choose an opponent at random"),
    (None, "turn any number of target tapped nontoken creatures face down"),
    (None, "each player exiles the top card of their library face down"),
    (None, "creatures don't untap during their controllers' untap steps"),
    (None, "this can attack as though it had haste and it gets +1/+1"),
    (None, "that ability triggers"),
]

FAMILY = {d.name for d in d_combat_timing.DUMMIES}


@pytest.mark.parametrize("kind, text", MATCHES)
def test_phrase_matches_its_kind(kind, text):
    d = dummies.whole(text)
    assert d is not None and d.name == kind, (text, d and d.name)


@pytest.mark.parametrize("kind, text", NEAR_MISSES)
def test_near_miss_is_not_a_family_d_kind(kind, text):
    d = dummies.whole(text)
    name = d.name if d else None
    assert name not in FAMILY, (text, name)
    if kind is not None:
        assert name == kind


def test_every_kind_has_a_test_and_a_rule():
    assert FAMILY == {k for k, _ in MATCHES}
    for d in d_combat_timing.DUMMIES:
        assert d.rule and d.needs and d.whole


def test_names_are_unique_across_the_registry():
    names = [d.name for d in dummies.DUMMIES]
    assert len(names) == len(set(names))


def test_flags_are_registered():
    for name in d_combat_timing.FLAGS:
        assert name in FAMILY
        assert dummies.flags_of(name) == d_combat_timing.FLAGS[name]

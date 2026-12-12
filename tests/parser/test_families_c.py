"""Family C kinds (parser/families/c_replacement_costs.py): replacement and
prevention, costs, control, life, choices of a quality."""

from __future__ import annotations

import pytest

from mtgfish.parser import dummies
from mtgfish.parser.families import c_replacement_costs as fam

# kind -> (phrases from prototypes/bricks/reports/whole_body.tsv that are it,
#          near misses that must not be it)
CASES = {
    "would-die-instead": (
        ["if a creature an opponent controls would die, exile it instead",
         "if this would die, put it on the bottom of its owner's library instead",
         "if a nontoken creature would die, exile that card with a blood counter on it instead"],
        ["if this would die, exile it instead. draw a card",
         "if a creature an opponent controls would die, draw a card"],
    ),
    "graveyard-replacement": (
        ["if a card or token would be put into a graveyard from anywhere, exile it instead",
         "if a card would be put into your graveyard from anywhere this turn, exile that card instead",
         "if that spell would be put into a graveyard, put it on the bottom of its owner's library instead"],
        ["if this would be put into a graveyard from anywhere, exile it instead",  # self kind
         "if a card would be put into a graveyard from anywhere, reveal it"],
    ),
    "damage-redirect": (
        ["the next 1 damage that would be dealt to this this turn is dealt to target creature you control instead",
         "all damage that would be dealt to you is dealt to enchanted creature instead"],
        ["all damage that would be dealt to you is prevented"],
    ),
    "damage-amount-increase": (
        ["if a source you control would deal damage this turn, it deals double that damage instead",
         "double all damage that sources you control of the chosen type would deal"],
        ["if a source you control would deal damage this turn, you gain that much life"],
    ),
    "life-total-floor": (
        ["damage that would reduce your life total to less than 1 reduces it to 1 instead",
         "as long as you have 7 or more life, damage that would reduce your life total to less than 7"
         " reduces it to 7 instead"],
        ["damage that would reduce your life total to less than 7 reduces it to 1 instead"],
    ),
    "draw-more-instead": (
        ["if you would draw a card, draw two cards instead",
         "if you would draw a card while you have no cards in hand, draw two cards instead"],
        ["if you would draw a card while your library has no cards in it, you win the game instead",
         "if you would draw a card"],
    ),
    "extra-tokens-instead": (
        ["if one or more tokens would be created under your control, those tokens plus an additional Food"
         " token are created instead",
         "if you would create one or more Treasure tokens, instead create those tokens plus an additional"
         " Treasure token"],
        ["if you would create one or more tokens"],
    ),
    "replacement-tokens-instead": (
        ["if you would create a Fish token, create a 3/3 blue Shark creature token instead",
         "if one or more tokens would be created under your control, that many 3/3 colorless Illusion"
         " artifact creature tokens are created instead"],
        ["if you would create a Clue, Food, or Treasure token, instead create one of each"],
    ),
    "mill-more-instead": (
        ["if an opponent would mill one or more cards, they mill twice that many cards instead",
         "if an opponent would mill one or more cards, they mill that many cards plus four instead"],
        ["if an opponent would mill one or more cards, exile those cards instead"],
    ),
    "mana-production-multiplied": (
        ["if you tap a permanent for mana, it produces three times as much of that mana instead",
         "if you tap a basic land for mana, it produces three times as much of that mana instead"],
        ["if a land is tapped for mana, it produces {B} instead of any other type"],
    ),
    "unspent-mana-becomes": (
        ["if you would lose unspent mana, that mana becomes colorless instead",
         "if you would lose unspent mana, that mana becomes red instead"],
        ["you don't lose unspent mana as steps and phases end"],
    ),
    "extra-turn-skipped": (
        ["if a player would begin an extra turn, that player skips that turn instead",
         "if an opponent would begin an extra turn, that player skips that turn instead"],
        ["if a player would begin an extra turn, that player draws a card instead"],
    ),
    "prevent-all-damage": (
        ["prevent all combat damage target creature would deal this turn",
         "prevent all noncombat damage that would be dealt to other creatures you control",
         "prevent all damage that would be dealt to you this turn by a source of your choice"],
        ["prevent all combat damage target creature would deal this turn if it shares a color with that permanent",
         "prevent all damage that black sources"],
    ),
    "prevent-damage-if-would-be-dealt": (
        ["if a source an opponent controls would deal damage to you, prevent 1 of that damage",
         "if damage would be dealt to this, prevent that damage",
         "if a source would deal damage to you or a permanent you control, prevent half that damage, rounded up"],
        ["if damage would be dealt to this while it has a +1/+1 counter on it, prevent that damage, remove"
         " that many +1/+1 counters from it"],
    ),
    "damage-cant-be-prevented": (
        ["damage can't be prevented", "the damage can't be prevented",
         "combat damage that would be dealt by creatures you control can't be prevented"],
        ["damage can't be dealt"],
    ),
    "dont-lose-for-zero-life": (
        ["you don't lose the game for having 0 or less life",
         "as long as this equipment is attached to a creature, you don't lose the game for having 0 or less life"],
        ["you don't lose the game"],
    ),
    "damage-doesnt-cause-life-loss": (
        ["as long as you're the monarch, damage doesn't cause you to lose life",
         "damage doesn't cause you to lose life"],
        ["damage doesn't cause you to gain life"],
    ),
    "lose-half-life": (
        ["that player loses half their life, rounded up", "each player loses half their life",
         "defending player loses half their life, rounded up"],
        ["loses half their life", "you lose half your life, rounded up"],
    ),
    "life-total-becomes": (
        ["your life total becomes 10", "target player's life total becomes 1",
         "each player's life total becomes the lowest life total among all players"],
        ["your life total can't change"],
    ),
    "double-life-total": (
        ["double your life total", "double its controller's life total"],
        ["double target creature's power"],
    ),
    "exchange-life-total": (
        ["two target players exchange life totals", "exchange your life total with this's toughness"],
        ["exchange control of two target creatures"],
    ),
    "spell-cost-reduction": (
        ["the first creature spell you cast each turn costs {2} less to cast",
         "spells you cast from anywhere other than your hand cost {2} less to cast",
         "creature spells you cast cost {1} less to cast for each 1 life your opponents have lost this turn"],
        ["spells your opponents cast that target this cost {1} less to cast",
         "spells you cast cost {1} more to cast"],
    ),
    "self-cost-reduction": (
        ["this costs {X} less to cast, where X is the number of differently named lands you control",
         "this costs {1} less to cast for each 1 life you gained this turn"],
        ["this costs {1} more to cast for each target beyond the first"],
    ),
    "self-cost-increase": (
        ["this costs {1} more to cast for each target beyond the first",
         "during turns other than yours, this costs {3} more to cast"],
        ["this costs {2} less to cast during your end step"],
    ),
    "spell-cost-increase": (
        ["spells your opponents cast that target this cost {2} more to cast",
         "each spell a player casts costs {1} more to cast",
         "spells your opponents cast that target this cost an additional 3 life to cast"],
        ["spells you cast cost {1} more to cast", "this costs {3} more to cast"],
    ),
    "ability-cost-reduction": (
        ["activated abilities of creatures you control cost {2} less to activate",
         "equip abilities you activate that target this cost {2} less to activate"],
        ["this ability costs {1} less to activate for each color of the creature it targets"],
    ),
    "ability-cost-increase": (
        ["activated abilities cost {2} more to activate unless they're mana abilities",
         "activated abilities of nontoken Rebels cost an additional \"Sacrifice a land\" to activate"],
        ["activated abilities of creatures you control cost {2} less to activate"],
    ),
    "keyword-cost-change": (
        ["flashback costs you pay cost {2} less", "all morph costs cost {2} more",
         "plotting cards from your hand costs {2} less"],
        ["flashback {2}{u}"],
    ),
    "cost-reduction-minimum-one": (
        ["this effect can't reduce the mana in that cost to less than one mana",
         "this effect can't reduce the mana in that ability's activation cost to less than one mana"],
        ["this effect can't reduce their speed below 1"],
    ),
    "additional-cost-to-cast": (
        ["as an additional cost to cast this, waterbend {X}",
         "as an additional cost to cast this, discard a red or green card"],
        ["as an additional cost to cast this", "as an additional cost to cast this, choose a number between 0"],
    ),
    "cast-from-graveyard-with-additional-cost": (
        ["you may cast this from your graveyard by discarding a card in addition to paying its other costs",
         "you may cast a permanent spell from your graveyard by sacrificing a land in addition to paying its"
         " other costs"],
        ["you may cast this from your graveyard by paying {2}{W} rather than paying its mana cost"],
    ),
    "alternative-cost": (
        ["pay {0} rather than pay this's mana cost",
         "pay {W}{U}{B}{R}{G} rather than pay the mana cost for spells you cast",
         "you may cast this from your graveyard by paying {2}{W} rather than paying its mana cost"],
        ["rather than pay the mana cost for a spell",
         "pay {0} rather than pay the equip cost of the first equip ability you activate each turn"],
    ),
    "alternative-ability-cost": (
        ["pay {0} rather than pay the equip cost of the first equip ability you activate each turn",
         "remove a loyalty counter from a planeswalker you control rather than pay its crew cost"],
        ["pay {0} rather than pay the echo cost for permanents you control"],
    ),
    "cast-without-paying-mana-cost": (
        ["you may cast a spell from your hand or the top of your library without paying its mana cost",
         "the next red or green creature spell you cast this turn can be cast without paying its mana cost"],
        ["you may cast that card without paying its mana cost, or that player exiles the top four cards of"
         " their library"],
    ),
    "gain-control": (
        ["gain control of target creature for as long as this remains on the battlefield",
         "you gain control of all enchantments"],
        ["you gain control of target opponent during that player's next turn"],
    ),
    "give-control": (
        ["target player gains control of target permanent you control",
         "target opponent gains control of all other permanents you control"],
        ["target opponent gains control of this"],
    ),
    "give-control-of-this": (
        ["the player with the most life gains control of this", "an opponent gains control of it",
         "have that opponent gain control of this until end of combat"],
        ["target player gains control of target permanent you control"],
    ),
    "each-player-gains-control-of-owned": (
        ["each player gains control of all creatures they own",
         "each player gains control of all nontoken permanents they own"],
        ["each player gains control of the creature they chose"],
    ),
    "becomes-chosen-colour": (
        ["this becomes the color of your choice", "target creature becomes the color or colors of your choice"],
        ["until end of turn, this becomes the color of your choice and gains hexproof from that color"],
    ),
    "becomes-chosen-creature-type": (
        ["this becomes the creature type of your choice", "enchanted creature becomes the creature type of your choice"],
        ["creatures of the creature type of your choice get +2/+2"],
    ),
    "becomes-chosen-basic-land-type": (
        ["target land becomes the basic land type of your choice",
         "until end of turn, target land you control becomes the basic land type of your choice in addition"
         " to its other types"],
        ["target land becomes a forest"],
    ),
    "protection-from-chosen-quality": (
        ["target creature gains protection from the color of its controller's choice",
         "another target creature you control gains protection from the card type of your choice",
         "you gain protection from the color of your choice"],
        ["target creature gains protection from the color of your choice"],  # the grammar's kind
    ),
}


def test_every_kind_has_cases():
    assert {d.name for d in fam.DUMMIES} == set(CASES)


@pytest.mark.parametrize("kind", sorted(CASES))
def test_kind_matches_its_phrases(kind):
    hits, misses = CASES[kind]
    for text in hits:
        found = dummies.whole(text)
        assert found is not None and found.name == kind, (text, found and found.name)
    for text in misses:
        found = dummies.whole(text)
        assert found is None or found.name != kind, (text, found.name)


def test_kinds_are_registered_with_rules_and_unique_names():
    names = [d.name for d in dummies.DUMMIES]
    assert len(names) == len(set(names))
    for d in fam.DUMMIES:
        assert dummies.by_name(d.name) is d
        assert d.rule and d.needs and d.whole


def test_flags():
    replacements = {
        "would-die-instead", "graveyard-replacement", "damage-redirect", "damage-amount-increase",
        "life-total-floor", "draw-more-instead", "extra-tokens-instead", "replacement-tokens-instead",
        "mill-more-instead", "mana-production-multiplied", "unspent-mana-becomes", "extra-turn-skipped",
        "prevent-all-damage", "prevent-damage-if-would-be-dealt",
    }
    for name in replacements:
        assert dummies.REPLACEMENT in dummies.flags_of(name), name
    assert dummies.DRAWBACK in dummies.flags_of("self-cost-increase")
    assert dummies.DRAWBACK in dummies.flags_of("additional-cost-to-cast")
    assert dummies.BONUS in dummies.flags_of("spell-cost-reduction")
    assert dummies.flags_of("spell-cost-increase") == frozenset()
    assert set(fam.FLAGS) <= set(CASES)

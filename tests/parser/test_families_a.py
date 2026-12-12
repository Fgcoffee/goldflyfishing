"""Family A placeholder kinds: randomness and non-paper mechanics
(mtgfish/parser/families/a_random.py). Phrases are from the unread queue
(prototypes/bricks/reports/whole_body.tsv)."""

from __future__ import annotations

import pytest

from mtgfish.parser import dummies

MATCHES = [
    ("roll-die", "Roll a d20."),
    ("roll-die", "roll a six -sided die"),
    ("roll-die", "Roll X six-sided dice."),
    ("roll-die", "each player rolls a d20"),
    ("roll-die", "as this enters, roll a six -sided die twice"),
    ("die-result-row", "20 | create three Treasure tokens"),
    ("die-result-row", "1 -9 | each player draws a card"),
    ("die-result-row", "15 + | return those cards to your hand"),
    ("die-result-value", "you create a number of Treasure tokens equal to the result"),
    ("die-result-value", "scry X, where X is the result"),
    ("die-result-value", "for each odd result, create a 1/1 white Clown Robot artifact creature token"),
    ("die-result-value", "its base power becomes the first result"),
    ("ignore-die-roll", "ignore the lowest roll"),
    ("ignore-die-roll", "ignore the lower roll"),
    ("choose-die-result", "choose one result"),
    ("die-roll-replacement", "if you would roll one or more dice, instead roll that many dice plus one"),
    ("die-roll-replacement", "if you would roll one or more planar dice, instead roll that many planar dice plus one"),
    ("flip-coin", "Flip a coin."),
    ("flip-coin", "flip five coins"),
    ("flip-coin", "flip a coin until you lose a flip"),
    ("flip-coin", "each player flips a coin"),
    ("coin-flip-result", "for each flip you win, draw a card"),
    ("coin-flip-result", "destroy each creature whose coin comes up tails"),
    ("coin-flip-result", "take an extra turn after this one for each coin that comes up heads"),
    ("coin-flip-replacement", "if you would flip a coin, instead flip two coins"),
    ("level-band", "level 1 -2"),
    ("level-band", "Level 4+"),
    ("divided-damage", "this deals 2 damage divided as you choose among one or two targets"),
    ("divided-damage", "this deals X damage divided as you choose among any number of target creatures,"
                       " where X is the number of age counters on it"),
    ("divided-damage", "he deals damage equal to that equipment's mana value divided as you choose among"
                       " one, two, or three targets"),
    ("divided-prevention", "prevent the next 5 damage that would be dealt this turn to any number of"
                           " targets, divided as you choose"),
    ("secret-vote", "each player secretly votes for another player"),
    ("secret-vote", "those votes are revealed"),
    ("vote-result", "for each vote you received, draw a card"),
    ("vote-result", "you draw cards equal to the number of truth votes"),
    ("vote-result", "each opponent who voted for a choice you didn't vote for loses 2 life"),
    ("extra-vote", "while voting, you get an additional vote"),
    ("extra-vote", "vote an additional time"),
    ("draft-action", "immediately after the draft"),
    ("draft-action", "draft each card in that booster pack, one at a time"),
    ("draft-action", "must draft cards at random"),
    ("drafted-choice", "add one mana of any color chosen as you drafted cards named this"),
    ("drafted-card-outside-deck", "exile a creature card you drafted that isn't in your deck"),
    ("put-sticker", "put a sticker on a nonland permanent you own"),
    ("put-sticker", "put a name sticker on it"),
    ("put-sticker", "distribute up to two art stickers among one or two nonland permanents you own"),
    ("name-sticker-letters", "you gain X life, where X is the number of unique vowels on that sticker"),
    ("name-sticker-letters", "enchanted creature gets +2/+0 for each name sticker on this aura with"
                             " seven or fewer letters"),
    ("sticker-filter", "another target creature with an art sticker on it gets +2/+0"),
    ("get-tickets", "You get {TK}."),
    ("get-tickets", "you get {TK}{TK}{TK}"),
    ("becomes-day-or-night", "it becomes day as this enters"),
    ("becomes-day-or-night", "it becomes night"),
    ("random-choice", "choose an opponent at random"),
    ("random-choice", "return a creature card at random from your graveyard to your hand"),
    ("random-choice", "destroy one of them chosen at random"),
    ("random-choice", "this deals 2 damage to any target chosen at random"),
    ("random-target", "it deals 4 damage to target opponent chosen at random"),
    ("random-discard", "target player discards two cards at random"),
    ("library-bottom-random-order", "put the revealed cards on the bottom of your library in a random order"),
    ("library-bottom-random-order", "they put the rest on the bottom in a random order"),
]

NEAR_MISSES = [
    "roll to visit your attractions",                   # visit, not a plain roll
    "Draw a card. Roll a d20.",                         # more than the roll
    "20 is the number",                                 # no results-table bar
    "if damage dealt to a planeswalker would result in all loyalty counters on it being removed, draw a card",
    "when you do, put X +1/+1 counters on each of up to two target creatures, where X is the result",
    "ignore all but the highest roll and draw a card",
    "flip it",                                          # a flip card (CR 709), not a coin
    "flip this",
    "if you lose the flip, the next time it would deal combat damage this turn, it deals that damage to you instead",
    "level up {2}",
    "this deals X damage divided evenly, rounded down, among any number of targets",  # not 601.2d
    "if X is 6 or more, this deals twice X damage divided as you choose among them instead",
    "each player votes for a card",                     # not secret, not this kind
    "you choose how each player votes this turn",
    "creature spells you cast have sticker kicker {1}",
    "get {TK} or create a Treasure token",
    "it's day",
    "sacrifice it unless you discard a card at random",
    "for each creature exiled this way, its controller reveals cards until they reveal a creature card,"
    " puts that card onto the battlefield, then puts the rest on the bottom of their library in a random order",
    "empower Jace X",                                   # the existing "empower" kind's to widen
]


@pytest.mark.parametrize("kind, text", MATCHES)
def test_queue_phrases_are_their_kind(kind, text):
    found = dummies.whole(text)
    assert found is not None and found.name == kind


@pytest.mark.parametrize("text", NEAR_MISSES)
def test_near_misses_are_not_family_a(text):
    found = dummies.whole(text)
    family = {d.name for d in __import__("mtgfish.parser.families.a_random", fromlist=["DUMMIES"]).DUMMIES}
    assert found is None or found.name not in family


def test_family_a_kinds_are_registered_with_needs_and_rule():
    from mtgfish.parser.families import a_random

    names = {d.name for d in dummies.DUMMIES}
    for d in a_random.DUMMIES:
        assert d.name in names and d.needs and d.whole
        assert d.rule, d.name  # every family A kind has a CR section
    for name, flags in a_random.FLAGS.items():
        assert dummies.FLAGS[name] == flags and flags <= {dummies.DRAWBACK, dummies.BONUS, dummies.REPLACEMENT}
    # Each kind is matched by at least one phrase above.
    assert {k for k, _ in MATCHES} == {d.name for d in a_random.DUMMIES}

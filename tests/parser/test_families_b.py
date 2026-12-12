"""Family B placeholder kinds: counters, tokens, copies, power/toughness
(mtgfish/parser/families/b_counters_tokens.py). Phrases are from the unread
queue (prototypes/bricks/reports/whole_body.tsv)."""

from __future__ import annotations

import pytest

from mtgfish.parser import dummies

MATCHES = [
    ("enters-with-counters", "This enters with a +1/+1 counter on it for each color of mana spent to cast it."),
    ("enters-with-counters", "this enters with a +1/+1 counter on it for each time it was kicked"),
    ("enters-with-counters", "this enters with X +1/+1 counters on it, where X is the total life lost by your"
                             " opponents this turn"),
    ("enters-with-counters", "this enters with a shield counter on him"),
    ("enters-with-counters", "this enters with your choice of a flying counter or a hexproof counter on it"),
    ("enters-with-counters", "this enters with a number of suspect counters on it equal to the greatest number"
                             " of creatures a player controls"),
    ("others-enter-with-additional-counters", "each other creature you control enters with an additional +1/+1"
                                              " counter on it"),
    ("others-enter-with-additional-counters", "other creatures you control enter with an additional +1/+1 counter"
                                              " on them for each mana from a Treasure spent to cast them"),
    ("others-enter-with-additional-counters", "each planeswalker you control enters with an additional loyalty"
                                              " counter on it"),
    ("next-creature-enters-with-additional-counters", "when you next cast a creature spell of that type this turn,"
                                                      " that creature enters with an additional +1/+1 counter on it"),
    ("next-creature-enters-with-additional-counters", "when you next cast a creature spell this turn, that"
                                                      " creature enters with an additional +1/+1 counter on it"),
    ("escapes-with-counters", "This escapes with a +1/+1 counter on it."),
    ("escapes-with-counters", "this escapes with your choice of a +1/+1 counter or a flying counter on it"),
    ("put-onto-battlefield-with-counters", "return target creature card from your graveyard to the battlefield"
                                           " with a finality counter on it"),
    ("put-onto-battlefield-with-counters", "return it to the battlefield tapped under its owner's control with"
                                           " two stun counters on it"),
    ("put-onto-battlefield-with-counters", "put a creature card exiled with this onto the battlefield under your"
                                           " control with a finality counter on it"),
    ("exile-with-counter", "exile it with a hit counter on it"),
    ("exile-with-counter", "exile it from their graveyard with a stash counter on it"),
    ("put-counters-counted", "put a +1/+1 counter on this for each 1 damage dealt to you this turn"),
    ("put-counters-counted", "put X +1/+1 counters on target creature you control, where X is the power of the"
                             " creature that died"),
    ("put-counters-counted", "put a number of +1/+1 counters equal to that spell's mana value on up to one"
                             " target creature"),
    ("keyword-counter", "put a double strike counter on target creature"),
    ("keyword-counter", "put your choice of a +1/+1, first strike, vigilance, or menace counter on this"),
    ("player-gets-counters", "you get an experience counter"),
    ("player-gets-counters", "target player gets two rad counters"),
    ("player-gets-counters", "you get X {E}, where X is that excess damage"),
    ("player-gets-counters", "you get an amount of {E} equal to the greatest power among creatures you control"),
    ("remove-counters", "remove a counter from target permanent"),
    ("remove-counters", "remove all +1/+1 counters from this"),
    ("remove-counters", "{1}, {T}: Remove up to X counters from target permanent."),
    ("for-each-counter-removed", "add {B} for each storage counter removed this way"),
    ("for-each-counter-removed", "add one mana of any color for each charge counter removed this way"),
    ("move-counters", "move a counter from target creature you control onto a second target creature you control"),
    ("move-counters", "move all counters from this onto target creature"),
    ("distribute-counters", "distribute three +1/+1 counters among one, two, or three target creatures you control"),
    ("distribute-counters", "distribute three -1/-1 counters among one, two, or three target creatures"),
    ("double-counters", "double the number of +1/+1 counters on each of them"),
    ("another-counter-of-each-kind", "for each kind of counter on target permanent or player, give that permanent"
                                     " or player another counter of that kind"),
    ("another-counter-of-each-kind", "for each kind of counter on target permanent, put another counter of that"
                                     " kind on it or remove one from it"),
    ("counter-placement-replacement", "if you would put one or more counters on a permanent or player, put twice"
                                      " that many of each of those kinds of counters on that permanent or player"
                                      " instead"),
    ("counter-placement-replacement", "if you would get one or more {E}, you get twice that many {E} instead"),
    ("counter-placement-replacement", "If an opponent would put one or more counters on a permanent or player,"
                                      " they put half that many of each of those kinds of counters on that"
                                      " permanent or player instead, rounded down"),
    ("counters-cant-be-put", "this can't have counters put on it"),
    ("counters-cant-be-put", "creatures you control can't have -1/-1 counters put on them"),
    ("counters-remain-across-zones", "counters remain on this as it moves to any zone other than a player's hand"
                                     " or library"),
    ("create-predefined-token", "create a Lander token"),
    ("create-predefined-token", "create two tapped Vibranium tokens"),
    ("create-predefined-token", "create a Mutagen token for each +1/+1 counter on it"),
    ("create-role-token", "create a wicked role token attached to target creature you control"),
    ("create-role-token", "create a young Hero role token attached to up to one target creature you control"),
    ("create-token-copy", "create a token that's a copy of target creature you control, except it isn't legendary"),
    ("create-token-copy", "create two tapped tokens that are copies of this"),
    ("create-token-copy", "target opponent creates a token that's a copy of it"),
    ("becomes-copy", "this becomes a copy of target land, except it has this ability"),
    ("becomes-copy", "until your next turn, this becomes a copy of up to one target creature on the battlefield or"
                     " creature card in a graveyard, except his name is this"),
    ("becomes-copy", "enchanted creature is a copy of the chosen creature"),
    ("enters-as-copy", "have this enter tapped as a copy of any land on the battlefield"),
    ("enters-as-copy", "have this enter as a copy of a creature you control, except it has \"{2}{U}{U}: Return"
                       " this creature to its owner's hand.\""),
    ("copy-spell", "copy it for each time you've cast your commander from the command zone this game"),
    ("copy-spell", "copy target permanent spell you control three times"),
    ("copy-spell", "copy it, except the copy isn't legendary"),
    ("switch-power-toughness", "switch target creature's power and toughness"),
    ("switch-power-toughness", "{U}: Switch this's power and toughness until end of turn."),
    ("switch-power-toughness", "switch the power and toughness of each of up to two target creatures"),
    ("double-power-toughness", "double its power"),
    ("double-power-toughness", "until end of turn, double target creature's power X times"),
    ("double-power-toughness", "double the toughness of each creature you control"),
    ("assigns-damage-by-toughness", "equal to its toughness rather than its power"),
    ("assigns-damage-by-toughness", "until end of turn, target creature you control assigns combat damage equal to"
                                    " its toughness rather than its power"),
    ("crew-station-using-toughness", "this crews vehicles using its toughness rather than its power"),
    ("pt-defined-by-count", "its power and toughness are each equal to the number of differently named lands"
                            " you control"),
    ("pt-defined-by-count", "its power is equal to the number of colors among permanents you control"),
    ("set-base-power-toughness", "target creature you control has base power 2"),
    ("set-base-power-toughness", "have this's base power and toughness become 4/1 or 1/4"),
    ("becomes-creature-pt-equal-to-mana-value", "target noncreature artifact becomes an artifact creature with"
                                                " power and toughness each equal to its mana value"),
]

NEAR_MISSES = [
    # A condition on entering is not just entering with counters.
    ("enters-with-counters", "it enters with a flying counter on it if a card discarded this way has flying"),
    # A fragment: who "that creature" is lies in the part before.
    ("others-enter-with-additional-counters", "that creature enters with an additional +1/+1 counter on it"),
    ("next-creature-enters-with-additional-counters", "that creature enters with a finality counter on it"),
    ("escapes-with-counters", "this escapes with flying"),
    ("put-onto-battlefield-with-counters", "return target creature card from your graveyard to the battlefield"),
    # A graveyard replacement, not just an exile with a counter.
    ("exile-with-counter", "if this would die, instead exile it with three egg counters on it"),
    ("put-counters-counted", "put a +1/+1 counter on her"),
    ("keyword-counter", "put a +1/+1 counter on target creature"),
    ("player-gets-counters", "where X is the number of experience counters you have"),
    ("remove-counters", "sacrifice this unless you remove a +1/+1 counter from it"),
    ("for-each-counter-removed", "add {B} for each black creature you control"),
    ("move-counters", "move this onto target creature"),
    ("distribute-counters", "this deals 2 damage divided as you choose among one or two targets"),
    ("double-counters", "double its power"),
    ("another-counter-of-each-kind", "put an additional counter of that kind on that permanent"),
    ("counter-placement-replacement", "if you would create one or more tokens"),
    ("counters-cant-be-put", "stun counters can't be removed from permanents your opponents control"),
    ("counters-remain-across-zones", "counters remain on this"),
    ("create-predefined-token", "if you didn't play a card from exile this turn, create a tapped Powerstone token"),
    ("create-predefined-token", "create a Treasure token"),
    ("create-role-token", "create a 1/1 white Soldier creature token"),
    # The sentence after the quoted ability (a drawback) must not be swallowed.
    ("create-token-copy", "create a token that's a copy of it, except it has \"This Equipment's equip abilities"
                          " cost {2} less to activate.\" sacrifice that token at the beginning of the next end step"),
    ("create-token-copy", "whenever you cast a noncreature spell this turn, create a token that's a copy of a"
                          " non-saga token you control"),
    ("becomes-copy", "the copy isn't legendary"),
    ("enters-as-copy", "this enters tapped"),
    ("copy-spell", "copy each card exiled with this"),
    ("switch-power-toughness", "switch target creature's power and toughness and it gains flying"),
    ("double-power-toughness", "draw cards equal to its power"),
    ("assigns-damage-by-toughness", "equal to its power"),
    ("crew-station-using-toughness", "lethal damage dealt to creatures you control is determined by their power"
                                     " rather than their toughness"),
    ("pt-defined-by-count", "its toughness is"),
    # Losing all abilities as well is more than setting base P/T.
    ("set-base-power-toughness", "until end of turn, target creature loses all abilities and has base power and"
                                 " toughness 0/1"),
    ("set-base-power-toughness", "has base power"),
    ("becomes-creature-pt-equal-to-mana-value", "target noncreature artifact becomes an artifact creature"),
]


@pytest.mark.parametrize("kind, text", MATCHES)
def test_phrase_matches_its_kind(kind, text):
    found = dummies.whole(text)
    assert found is not None and found.name == kind, (text, found and found.name)


@pytest.mark.parametrize("kind, text", NEAR_MISSES)
def test_near_miss_does_not_match(kind, text):
    found = dummies.whole(text)
    assert found is None or found.name != kind, (text, found.name)


def test_every_family_b_kind_is_registered_once_with_a_rule():
    from mtgfish.parser.families import b_counters_tokens as fam

    names = [d.name for d in dummies.DUMMIES]
    for d in fam.DUMMIES:
        assert names.count(d.name) == 1, d.name
        assert d.rule and d.needs and d.whole, d.name
    assert {k for k, _ in MATCHES} == {d.name for d in fam.DUMMIES}


def test_replacement_kinds_are_flagged():
    assert dummies.REPLACEMENT in dummies.flags_of("counter-placement-replacement")
    assert dummies.REPLACEMENT in dummies.flags_of("others-enter-with-additional-counters")

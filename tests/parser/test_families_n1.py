"""Family N1 placeholder kinds: zone moves the grammar can't read
(mtgfish/parser/families/n1_zones.py). Phrases are from reading-gap pack 1,
with the card's name already "this"."""

from __future__ import annotations

import pytest

from mtgfish.parser import dummies
from mtgfish.parser.families import n1_zones

MATCHES = [
    (
        "put-into-library-nth-from-top",
        "for each opponent, put up to one target nonland permanent that player controls into its owner's library third from the top",
    ),
    (
        "put-into-library-nth-from-top",
        "put target nonland permanent into its owner's library just beneath the top x cards of that library",
    ),
    (
        "put-into-library-nth-from-top",
        "that player puts that card into their library third from the top",
    ),
    ("put-into-library-nth-from-top", "put that card third from the top"),
    (
        "owner-puts-second-from-top-or-bottom",
        "the owner of target nonland permanent puts it into their library second from the top or on the bottom",
    ),
    (
        "owner-puts-second-from-top-or-bottom",
        "target nonland permanent's owner puts it into their library second from the top or on the bottom",
    ),
    (
        "owner-puts-second-from-top-or-bottom",
        "the owner of target creature an opponent controls puts it into their library second from the top or on the bottom",
    ),
    (
        "put-on-top-or-bottom-by-choice",
        "the owner of up to one other target nonland permanent puts it on their choice of the top or bottom of their library",
    ),
    (
        "put-on-top-or-bottom-by-choice",
        "target artifact or creature's owner puts it on their choice of the top or bottom of their library",
    ),
    (
        "put-on-top-or-bottom-by-choice",
        "put it on your choice of the top or bottom of its owner's library",
    ),
    ("mill-half-library", "target opponent mills half their library, rounded down"),
    ("mill-half-library", "target player mills half their library, rounded down"),
    ("mill-half-library", "defending player mills half their library, rounded up"),
    (
        "move-cards-put-there-this-turn",
        "return to your hand all cards in your graveyard that you cycled or discarded this turn",
    ),
    (
        "move-cards-put-there-this-turn",
        "return to your hand all creature cards that were put into your graveyard from the battlefield this turn",
    ),
    (
        "move-cards-put-there-this-turn",
        "return to the battlefield all permanent cards in your graveyard that were put there from the battlefield this turn",
    ),
    (
        "move-cards-put-there-this-turn",
        "put onto the battlefield under your control all creature cards in all graveyards that were put there from the battlefield this turn",
    ),
    (
        "move-cards-put-there-this-turn",
        "put target land card in a graveyard that was milled this turn onto the battlefield tapped under your control",
    ),
    (
        "return-exiled-with-this-to-battlefield",
        "put a creature card exiled with this vehicle onto the battlefield under your control",
    ),
    (
        "return-exiled-with-this-to-battlefield",
        "return two cards exiled with this saga to the battlefield under their owners' control and put the rest on the bottom of their owners' libraries",
    ),
    (
        "return-exiled-with-this-to-battlefield",
        "return the exiled card to the battlefield under its owner's control",
    ),
    ("return-exiled-with-this-to-hand", "return all cards exiled with this to their owner's hand"),
    (
        "return-exiled-with-this-to-hand",
        "return this saga and the exiled card to their owner's hand",
    ),
    ("return-exiled-with-this-to-hand", "return the exiled cards to their owners' hands"),
    (
        "put-exiled-with-this-into-graveyard",
        "put all cards exiled with this into their owner's graveyard",
    ),
    (
        "put-exiled-with-this-into-graveyard",
        "put all cards exiled with it into their owner's graveyard",
    ),
    (
        "put-exiled-with-this-into-graveyard",
        "put a card exiled with this into its owner's graveyard",
    ),
    (
        "put-graveyard-card-under-your-control",
        "for each opponent, you may put up to one target creature card from that player's graveyard onto the battlefield under your control",
    ),
    (
        "put-graveyard-card-under-your-control",
        "put target artifact or creature card with mana value x from an opponent's graveyard onto the battlefield tapped under your control",
    ),
    (
        "put-graveyard-card-under-your-control",
        "target opponent puts a creature card of their choice from their graveyard onto the battlefield under your control",
    ),
    (
        "put-card-from-hand-or-graveyard-onto-battlefield",
        "put a land card from your hand or graveyard onto the battlefield tapped",
    ),
    (
        "put-card-from-hand-or-graveyard-onto-battlefield",
        "put a creature card from your hand that shares a creature type with each creature tapped this way onto the battlefield",
    ),
    (
        "put-card-from-hand-or-graveyard-onto-battlefield",
        "put a creature card and/or a land card from your hand onto the battlefield",
    ),
    (
        "put-card-from-hand-or-graveyard-onto-battlefield",
        "put up to x land cards from your hand and/or graveyard onto the battlefield tapped",
    ),
    (
        "put-aura-or-equipment-onto-battlefield-attached",
        "put an aura or equipment card from your hand or graveyard onto the battlefield attached to this",
    ),
    (
        "put-aura-or-equipment-onto-battlefield-attached",
        "put target aura card from a graveyard onto the battlefield under your control attached to a creature you control",
    ),
    (
        "put-aura-or-equipment-onto-battlefield-attached",
        "return any number of target aura and/or equipment cards from your graveyard to the battlefield attached to enchanted creature",
    ),
    (
        "put-aura-or-equipment-onto-battlefield-attached",
        "put onto the battlefield attached to it any number of aura cards that could enchant it from your graveyard and/or hand",
    ),
    ("put-aura-or-equipment-onto-battlefield-attached", "only creatures can be enchanted this way"),
    (
        "shuffle-target-graveyard-cards-into-library",
        "target player shuffles up to three target cards from their graveyard into their library",
    ),
    (
        "shuffle-target-graveyard-cards-into-library",
        "shuffle any number of target cards from your graveyard into your library",
    ),
    (
        "shuffle-target-graveyard-cards-into-library",
        "shuffle all creature cards from target player's graveyard into that player's library",
    ),
    (
        "shuffle-target-graveyard-cards-into-library",
        "choose three cards in each graveyard. their owners shuffle those cards into their libraries",
    ),
    (
        "shuffle-permanent-into-owners-library",
        "shuffle enchanted creature into its owner's library",
    ),
    (
        "shuffle-permanent-into-owners-library",
        "its owner shuffles him into their library and draws three cards",
    ),
    (
        "shuffle-permanent-into-owners-library",
        "the owner of up to one target creature draws two cards, then shuffles that creature into their library",
    ),
    (
        "return-permanent-you-control-of-stated-kind",
        "return a green or white creature you control to its owner's hand",
    ),
    (
        "return-permanent-you-control-of-stated-kind",
        "return another permanent you control that shares a permanent type with it to its owner's hand",
    ),
    (
        "return-permanent-you-control-of-stated-kind",
        "they return a land they control to its owner's hand",
    ),
    (
        "return-all-described-to-hands",
        "return all creatures to their owners' hands except for krakens, leviathans, octopuses, and serpents",
    ),
    (
        "return-all-described-to-hands",
        "return each nonland permanent that's not historic to its owner's hand",
    ),
    ("return-all-described-to-hands", "return all artifacts target player owns to their hand"),
]

NON_MATCHES = [
    "put target creature on top of its owner's library",
    "put target creature into its owner's library third from the top, then draw a card",
    "put it into its owner's library third from the top instead",
    "put the rest on the bottom of your library in a random order",
    "target player mills three cards",
    "target player mills half their library, rounded down, and you draw a card",
    "return target creature card from your graveyard to the battlefield",
    "return to your hand all creature cards in your graveyard",
    "return each card exiled with this to the battlefield under its owner's control instead",
    "exile all cards exiled with this",
    "put a +1/+1 counter on target creature",
    "put a land card from your hand onto the battlefield",
    "put target creature card from a graveyard onto the battlefield under your control and it gains haste",
    "put target creature card from a graveyard onto the battlefield under your control if it was a zombie",
    "return this from your graveyard to the battlefield attached to that creature",
    "shuffle your graveyard into your library",
    "shuffle your library",
    "its owner shuffles it into their library, then reveals the top card",
    "return target creature you control to its owner's hand",
    "return a green or white creature you control to its owner's hand unless you pay {2}",
    "return all creatures to their owners' hands, then draw a card",
    "return a creature you control to its owner's hand and draw a card",
    "target player shuffles their graveyard into their library",
    "draw a card",
    "each player draws a card",
]


@pytest.mark.parametrize(("kind", "words"), MATCHES)
def test_named(kind, words):
    found = dummies.whole(words)
    assert found is not None and found.name == kind, (words, found and found.name)


@pytest.mark.parametrize("words", NON_MATCHES)
def test_leaves_alone(words):
    found = dummies.whole(words)
    assert found is None or found.name not in {d.name for d in n1_zones.DUMMIES}, (
        words,
        found and found.name,
    )


def test_each_kind_cites_a_rule():
    for d in n1_zones.DUMMIES:
        assert d.rule and d.needs and d.whole, d.name


def test_each_kind_has_two_phrases():
    counts = {d.name: 0 for d in n1_zones.DUMMIES}
    for kind, _ in MATCHES:
        counts[kind] += 1
    assert min(counts.values()) >= 2, counts

"""Cycling triggers (CR 702.29c-f), read whole or not at all."""

from __future__ import annotations

import pytest

from mtgfish.data.db import CardDatabase
from mtgfish.parser.tokens import Stream
from mtgfish.parser.triggers import parse_trigger
from mtgfish.rules.kernel.enums import Zone
from mtgfish.rules.kernel.events import EventKind
from mtgfish.rules.kernel.query import PlayerScope


@pytest.fixture(scope="module", autouse=True)
def _registry():
    CardDatabase().registry()


def _read(text):
    stream = Stream.of(text)
    condition = parse_trigger(stream)
    if condition is None:
        return None, False
    return condition, stream.tokens[stream.mark() - 1].text == ","


@pytest.mark.parametrize("text", ["When you cycle this card, draw a card.", "When you cycle this, draw a card."])
def test_cycle_this_card(text):
    t, whole = _read(text)
    assert whole
    assert t.event_kinds == frozenset({EventKind.CYCLED})
    assert t.subject.source_only
    assert t.players.scope is PlayerScope.YOU
    # CR 702.29c: from wherever the cycled card went - not the hand it left.
    assert Zone.GRAVEYARD in t.functions_in and Zone.HAND not in t.functions_in
    assert not t.x_of_spell


def test_cycle_this_card_x_of_the_cycling_cost():
    t, whole = _read("When you cycle this card, create an X/X blue Shark creature token with flying.")
    assert whole and t.x_of_spell


def test_cycle_this_card_x_defined_by_the_effect_is_not_the_cost():
    t, whole = _read(
        "When you cycle this card, you may have it deal X damage to target creature, "
        "where X is the number of Goblins on the battlefield."
    )
    assert whole and not t.x_of_spell


def test_you_cycle_a_card():
    t, whole = _read("Whenever you cycle a card, draw a card.")
    assert whole
    assert t.event_kinds == frozenset({EventKind.CYCLED})
    assert t.players.scope is PlayerScope.YOU
    assert not t.subject.other_than_source


def test_you_cycle_another_card():
    t, whole = _read("Whenever you cycle another card, draw a card.")
    assert whole and t.subject.other_than_source
    assert t.event_kinds == frozenset({EventKind.CYCLED})


@pytest.mark.parametrize("text", ["Whenever you cycle or discard a card, draw a card.",
                                  "Whenever you cycle or discard another card, draw a card."])
def test_cycle_or_discard_is_the_discard_alone(text):
    # CR 702.29d: it triggers once for a cycled card - the discard.
    t, whole = _read(text)
    assert whole
    assert t.event_kinds == frozenset({EventKind.DISCARDED})


def test_a_player_cycles_a_card():
    t, whole = _read("Whenever a player cycles a card, draw a card.")
    assert whole and t.event_kinds == frozenset({EventKind.CYCLED})
    assert t.players.scope is not PlayerScope.YOU


def test_cycle_another_card_for_the_first_time_each_turn():
    # Valiant Rescuer: the first card you cycle this turn (CR 603.2).
    t, whole = _read("Whenever you cycle another card for the first time each turn, create a 1/1 white Human Soldier creature token.")
    assert whole and t.ordinal == 1 and t.subject.other_than_source
    assert t.event_kinds == frozenset({EventKind.CYCLED})


def test_cast_or_cycle_this():
    t, whole = _read("When you cast or cycle this, draw a card.")
    assert whole
    assert t.event_kinds == frozenset({EventKind.CAST_SPELL, EventKind.CYCLED})
    assert len(t.alternatives) == 2


@pytest.mark.parametrize(
    "text",
    [
        # Typed: what the card was is not asked (yet).
        "Whenever you cycle a creature card, draw a card.",
        # The second half is a dies trigger from another zone.
        "When you cycle this card and when this creature dies, draw a card.",
    ],
)
def test_refused(text):
    _, whole = _read(text)
    assert not whole

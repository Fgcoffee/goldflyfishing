"""parser-2 batch 6: land plays, crimes, attack thresholds, combat damage to a kind of player."""

from __future__ import annotations

from mtgfish.parser.triggers import parse_trigger
from mtgfish.parser.tokens import Stream
from mtgfish.rules.kernel.events import EventKind
from mtgfish.rules.kernel.query import ConditionKind, PlayerScope


def _trigger(text):
    stream = Stream.of(text)
    condition = parse_trigger(stream)
    assert condition is not None, text
    return condition


def test_plays_a_land():
    t = _trigger("Whenever an opponent plays a land, draw a card.")
    assert t.event_kinds == frozenset({EventKind.LAND_PLAYED})
    assert t.players.scope is PlayerScope.OPPONENT


def test_plays_a_nonland_is_not_a_land_play():
    assert parse_trigger(Stream.of("Whenever you play a card from exile, draw a card.")) is None or \
        EventKind.LAND_PLAYED not in parse_trigger(Stream.of("Whenever you play a card from exile, draw a card.")).event_kinds


def test_commits_a_crime():
    t = _trigger("Whenever you commit a crime, draw a card.")
    assert t.event_kinds == frozenset({EventKind.CRIME_COMMITTED})


def test_attack_with_two_or_more():
    t = _trigger("Whenever you attack with two or more creatures, draw a card.")
    assert t.event_kinds == frozenset({EventKind.ATTACKERS_DECLARED})
    assert t.intervening_if.kind is ConditionKind.OBJECT_COUNT
    assert t.intervening_if.filter.attacking
    assert t.intervening_if.constraint.value.constant == 2


def test_combat_damage_to_an_opponent():
    t = _trigger("Whenever a creature you control deals combat damage to an opponent, draw a card.")
    assert t.event_kinds == frozenset({EventKind.COMBAT_DAMAGE_DEALT})
    assert t.to_player and t.players.scope is PlayerScope.OPPONENT

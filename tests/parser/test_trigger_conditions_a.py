"""Trigger list A: cast and activate triggers, read whole or not at all."""

from __future__ import annotations

import pytest

from mtgfish.data.db import CardDatabase
from mtgfish.parser.tokens import Stream
from mtgfish.parser.triggers import parse_trigger
from mtgfish.rules.kernel.enums import CardType
from mtgfish.rules.kernel.events import EventKind
from mtgfish.rules.kernel.query import ControllerRelation, PlayerScope


@pytest.fixture(scope="module", autouse=True)
def _registry():
    # Subtypes ("Aura", "Vehicle") are read from the card database.
    CardDatabase().registry()


def _read(text):
    """The condition and whether it was read whole (up to its comma)."""
    stream = Stream.of(text)
    condition = parse_trigger(stream)
    assert condition is not None, text
    return condition, stream.tokens[stream.mark() - 1].text == ","


# -- "a spell that targets ..." (heroic, CR 207.2c, 601.2c, 115.1) ----------


def test_spell_that_targets_this_creature():
    t, whole = _read("Whenever you cast a spell that targets this creature, put a +1/+1 counter on this creature.")
    assert whole
    assert t.event_kinds == frozenset({EventKind.CAST_SPELL})
    assert t.players.scope is PlayerScope.YOU
    assert t.subject.targets_matching.source_only


def test_spell_that_targets_this():
    t, whole = _read("Whenever a player casts a spell that targets this, draw a card.")
    assert whole and t.subject.targets_matching.source_only


def test_spell_that_targets_a_creature_you_control():
    t, whole = _read("Whenever you cast a spell that targets a creature you control, draw a card.")
    assert whole
    tm = t.subject.targets_matching
    assert tm.types_all & CardType.CREATURE
    assert tm.controller is ControllerRelation.YOU
    assert tm.count is None and not tm.up_to


def test_instant_or_sorcery_that_targets_a_creature():
    t, whole = _read("Whenever you cast an instant or sorcery spell that targets a creature, draw a card.")
    assert whole
    assert t.subject.types_any & CardType.INSTANT and t.subject.types_any & CardType.SORCERY
    assert t.subject.targets_matching.types_all & CardType.CREATURE


def test_aura_spell_that_targets_an_opponents_creature():
    t, whole = _read("Whenever you cast an Aura spell that targets a creature an opponent controls, draw a card.")
    assert whole
    assert "Aura" in t.subject.subtypes_any + t.subject.subtypes_all
    assert t.subject.targets_matching.controller is ControllerRelation.OPPONENT


def test_one_or_more_permanents_without_those():
    t, whole = _read("Whenever you cast a spell that targets one or more permanents, incubate 2.")
    assert whole and t.subject.targets_matching is not None


@pytest.mark.parametrize(
    "text",
    [
        # "only" (a single target, CR 115.1) isn't the existence check.
        "Whenever you cast an instant or sorcery spell that targets only this creature, copy that spell.",
        "Whenever you cast a spell that targets only a single creature you control, copy that spell.",
        # Players among the targets.
        "Whenever an opponent casts a spell that targets you or a creature you control, you may draw a card.",
        # CR 700.9: modified also means equipped or enchanted by its controller's Aura.
        "Whenever you cast an Aura spell that targets a modified permanent you control, draw a card.",
        # The effect speaks of the targets, not the spell.
        "Whenever you cast a spell that targets one or more creatures, those creatures gain flying until end of turn.",
        "Whenever you cast a spell that targets one or more creatures or Vehicles you control, put that many +1/+1 counters on this.",
    ],
)
def test_refused_wordings_stay_partly_read(text):
    stream = Stream.of(text)
    t = parse_trigger(stream)
    whole = t is not None and stream.tokens[stream.mark() - 1].text == ","
    assert not whole
    assert t is None or t.subject is None or t.subject.targets_matching is None

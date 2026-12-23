"""List B triggers read whole: attack, block, damage and becomes-the-target conditions."""

from __future__ import annotations

from mtgfish.parser.tokens import Stream
from mtgfish.parser.triggers import parse_trigger
from mtgfish.rules.kernel.events import EventKind


def _read(text):
    stream = Stream.of(text)
    condition = parse_trigger(stream)
    assert condition is not None, text
    whole = stream.mark() > 0 and stream.tokens[stream.mark() - 1].text == ","
    return condition, whole


# -- group 1: blocks a creature / blocks or becomes blocked by a creature (CR 509.3b, 509.3d)


def test_blocks_a_creature_is_once_per_attacker_blocked():
    t, whole = _read("Whenever this creature blocks a creature, that creature doesn't untap during its controller's next untap step.")
    assert whole
    assert t.event_kinds == frozenset({EventKind.BLOCKS_CREATURE})
    assert t.subject.source_only
    assert t.source is not None and t.source.count is None


def test_blocks_or_becomes_blocked_by_a_creature_is_either_pair_event():
    t, whole = _read("Whenever this creature blocks or becomes blocked by a creature, this creature deals 1 damage to that creature.")
    assert whole
    assert t.event_kinds == frozenset({EventKind.BLOCKS_CREATURE, EventKind.BECOMES_BLOCKED_BY})
    assert t.subject.source_only


def test_equipped_creature_blocks_or_becomes_blocked_by_a_creature():
    t, whole = _read("Whenever equipped creature blocks or becomes blocked by a creature, destroy both creatures.")
    assert whole
    assert t.event_kinds == frozenset({EventKind.BLOCKS_CREATURE, EventKind.BECOMES_BLOCKED_BY})
    assert not t.subject.source_only


def test_plain_blocks_and_blocks_or_becomes_blocked_are_unchanged():
    t, whole = _read("Whenever this creature blocks, it gets +1/+1 until end of turn.")
    assert whole and t.event_kinds == frozenset({EventKind.BLOCKS})
    t, whole = _read("Whenever this creature blocks or becomes blocked, it gets +1/+1 until end of turn.")
    assert whole and t.event_kinds == frozenset({EventKind.BLOCKS, EventKind.BECOMES_BLOCKED})


def test_near_misses_stay_partly_read():
    # A count of creatures (CR 509.3e), or a controller on the other creature: not this reader.
    for text in (
        "Whenever this creature blocks two or more creatures, draw a card.",
        "Whenever this creature blocks a creature an opponent controls, draw a card.",
    ):
        t, whole = _read(text)
        assert EventKind.BLOCKS_CREATURE not in t.event_kinds or not whole, text


def test_that_creature_is_the_other_creature():
    from mtgfish.parser.compile import parse_effects  # noqa: F401  (the body binds through compile)
    from mtgfish.data.db import CardDatabase
    from mtgfish.parser.compile import parse_card

    db = CardDatabase()
    db.registry()
    ability = next(a for a in parse_card(db.lookup("Ashmouth Hound")).faces[0].abilities if a.trigger is not None)
    damage = ability.effects[0]
    assert damage.targets is not None and damage.targets.trigger_source

"""F132: an ordinal cast trigger that names a kind of spell - "their first
noncreature spell each turn" - is read as that noun plus the ordinal, and the
engines count only such spells (CR 603.2). A noun that couldn't be judged as
each earlier spell was cast stays unread."""

from __future__ import annotations

from mtgfish.parser.tokens import Stream
from mtgfish.parser.triggers import parse_trigger
from mtgfish.rules.kernel.enums import CardType
from mtgfish.rules.kernel.events import EventKind


def _read(text):
    stream = Stream.of(text)
    condition = parse_trigger(stream)
    if condition is None:
        return None, False
    whole = stream.mark() > 0 and stream.tokens[stream.mark() - 1].text == ","
    return condition, whole


def test_esper_sentinel_first_noncreature_spell():
    t, whole = _read(
        "Whenever an opponent casts their first noncreature spell each turn, draw a card unless that player pays {X}, where X is this creature's power."
    )
    assert whole
    assert t.event_kinds == frozenset({EventKind.CAST_SPELL})
    assert t.ordinal == 1
    assert CardType.CREATURE in t.subject.types_none


def test_sapphire_collector_second_noncreature_spell_in_a_turn():
    t, whole = _read("When you cast your second noncreature spell in a turn, conjure a card named Mox Sapphire into your hand.")
    assert whole
    assert t.ordinal == 2
    assert CardType.CREATURE in t.subject.types_none


def test_the_fantasticar_fourth_noncreature_spell():
    t, whole = _read("Whenever you cast your fourth noncreature spell each turn, you may sacrifice this.")
    assert whole
    assert t.ordinal == 4


def test_zenith_chronicler_first_multicolored_spell():
    t, whole = _read("Whenever a player casts their first multicolored spell each turn, each other player draws a card.")
    assert whole
    assert t.ordinal == 1
    assert t.subject.must_be_multicolored


# No printed card has these yet: the guard is for the next one. The spells
# cast earlier would be judged against the chosen type or the creature's
# power as they are *now*, not as each spell was cast.


def test_a_noun_relative_to_the_chosen_type_stays_unread():
    t, _ = _read("Whenever you cast your first spell of the chosen type each turn, draw a card.")
    assert t is None


def test_a_mana_value_compared_with_this_creature_stays_unread():
    t, _ = _read("Whenever you cast your first spell with mana value greater than this creature's power each turn, draw a card.")
    assert t is None

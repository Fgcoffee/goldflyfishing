"""The conditions mtgfish/parser/conditions.py reads, and what "it" is in the
condition of a static ability or of a trigger about another object.

Each group was read wrongly, or not at all, before:

* "This creature has hexproof as long as it's untapped" asked about whatever
  was last acted on, which in a static ability is nothing (F113);
* "Whenever a player casts a spell, if no mana was spent to cast it" asked how
  the permanent with the ability was cast (F118);
* "As long as you have 30 or more life, this creature gets +5/+5 and has
  flying" kept its condition around both bonuses, where the layer system
  doesn't look (F119).
"""

from __future__ import annotations

import pytest

from mtgfish.parser.clauses import parse_condition_text
from mtgfish.parser.compile import parse_card, working
from mtgfish.parser.tokens import Stream
from mtgfish.rules.cr600_spells_and_abilities.abilities import AbilityKind
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.enums import Zone
from mtgfish.rules.kernel.query import Comparison, ConditionKind, ValueKind


@pytest.fixture(autouse=True)
def _registry(card_db):
    card_db.registry()


def read(text):
    stream = Stream.of(text)
    condition = parse_condition_text(stream)
    assert condition is not None and stream.done, f"unread: {text}"
    return condition


KINDS = [
    ("you have the city's blessing", ConditionKind.HAS_CITYS_BLESSING, ""),
    ("you don't have the city's blessing", ConditionKind.NOT, ""),
    ("you're the monarch", ConditionKind.IS_MONARCH, ""),
    ("you aren't the monarch", ConditionKind.NOT, ""),
    ("there is no monarch", ConditionKind.PLAYER_COUNT, ""),
    ("it's day", ConditionKind.DAY_OR_NIGHT, "day"),
    ("it's night", ConditionKind.DAY_OR_NIGHT, "night"),
    ("it's neither day nor night", ConditionKind.DAY_OR_NIGHT, "neither"),
    ("no spells were cast last turn", ConditionKind.EVENT_LAST_TURN, ""),
    ("a player cast two or more spells last turn", ConditionKind.OR, ""),
    ("you cast it from your hand", ConditionKind.CAST_FROM, "hand"),
    ("this spell was cast from a graveyard", ConditionKind.CAST_FROM, "graveyard"),
    ("it was cast from exile", ConditionKind.CAST_FROM, "exile"),
    ("it was cast", ConditionKind.WAS_CAST, ""),
    ("you've committed a crime this turn", ConditionKind.EVENT_THIS_TURN, ""),
]


@pytest.mark.parametrize("text, kind, keyword", KINDS)
def test_what_is_asked(text, kind, keyword):
    condition = read(text)
    assert (condition.kind, condition.keyword) == (kind, keyword)


COUNTS = [
    ("a creature died this turn", ValueKind.OBJECT_EVENTS_THIS_TURN, Comparison.GE, 1),
    ("no creatures died this turn", ValueKind.OBJECT_EVENTS_THIS_TURN, Comparison.EQ, 0),
    (
        "two or more nonland permanents entered the battlefield under your control this turn",
        ValueKind.OBJECT_EVENTS_THIS_TURN,
        Comparison.GE,
        2,
    ),
    (
        "there are four or more card types among cards in your graveyard",
        ValueKind.CARD_TYPES_AMONG,
        Comparison.GE,
        4,
    ),
    (
        "there are five or more mana values among cards in your graveyard",
        ValueKind.MANA_VALUES_AMONG,
        Comparison.GE,
        5,
    ),
    ("an opponent has three or more poison counters", ValueKind.POISON_COUNTERS, Comparison.GE, 3),
]


@pytest.mark.parametrize("text, kind, comparison, number", COUNTS)
def test_what_is_counted(text, kind, comparison, number):
    condition = read(text)
    assert condition.kind is ConditionKind.VALUE_COMPARE
    assert condition.value.kind is kind
    assert condition.constraint.comparison is comparison
    assert condition.constraint.value.constant == number


@pytest.mark.parametrize(
    "text, kind",
    [
        ("an opponent has more life than you", ValueKind.LIFE_TOTAL),
        ("an opponent has more cards in hand than you", ValueKind.CARDS_IN_HAND),
    ],
)
def test_some_one_opponent_has_more(text, kind):
    condition = read(text)
    assert condition.value.kind is kind is condition.constraint.value.kind
    assert condition.constraint.comparison is Comparison.GT


def test_one_of_several_colours():
    for text, colours in (
        ("you control a red or white permanent", 2),
        ("you control a white, blue, or black creature", 3),
    ):
        assert len(read(text).filter.colors_any) == colours, text


def abilities(card_db, name):
    return [a for face in parse_card(card_db.lookup(name)).faces for a in face.abilities]


# -- "it" in a static ability's condition (F113) --------------------------------


def test_it_is_the_source(card_db):
    (static,) = [a for a in abilities(card_db, "Paradise Druid") if a.kind is AbilityKind.STATIC]
    assert working(static)
    assert static.static_condition.filter.source_only
    assert not static.static_condition.filter.remembered


def test_it_is_each_of_the_group(card_db):
    # The condition is one more part of the description, asked of each land.
    (static,) = [
        a for a in abilities(card_db, "Earth Surge") if a.kind is AbilityKind.STATIC and a.effects
    ]
    assert working(static) and static.static_condition.is_always


@pytest.mark.parametrize("name", ["Bonds of Faith", "Kithkin Zealot"])
def test_nothing_remembered_is_left_in_a_static(card_db, name):
    for ability in abilities(card_db, name):
        if ability.kind is AbilityKind.STATIC and working(ability):
            gate = ability.static_condition
            assert gate.filter is None or not gate.filter.remembered


# -- "it" in a question about a cast (F118) --------------------------------------


@pytest.mark.parametrize(
    "name", ["Vexing Bauble", "Lavinia, Azorius Renegade", "Boromir, Warden of the Tower"]
)
def test_no_mana_was_spent_to_cast_that_spell(card_db, name):
    (trigger,) = [a for a in abilities(card_db, name) if a.trigger is not None]
    gate = trigger.trigger.intervening_if
    assert gate.kind is ConditionKind.NO_MANA_SPENT
    assert gate.filter is not None and gate.filter.remembered


def test_this_spell_was_cast_is_the_source(card_db):
    (trigger,) = [
        a for a in abilities(card_db, "Angel of the Dire Hour") if a.trigger is not None
    ]
    gate = trigger.trigger.intervening_if
    assert gate.kind is ConditionKind.CAST_FROM and gate.filter is None


# -- a condition over two bonuses (F119) ------------------------------------------


@pytest.mark.parametrize(
    "name", ["Serra Ascendant", "Woodborn Behemoth", "Street Riot", "Griffin Rider"]
)
def test_the_condition_is_the_ability_s_own(card_db, name):
    gated = [
        a
        for a in abilities(card_db, name)
        if a.kind is AbilityKind.STATIC and not a.static_condition.is_always
    ]
    assert len(gated) == 1
    assert [e.kind for e in gated[0].effects] == [EffectKind.MODIFY_PT, EffectKind.GRANT_ABILITY]


# -- abilities that say where they function (CR 113.6b) ----------------------------


def test_as_long_as_this_card_is_in_your_graveyard(card_db):
    (static,) = [
        a
        for a in abilities(card_db, "Anger")
        if a.kind is AbilityKind.STATIC and a.effects
    ]
    assert working(static) and static.functions_in == frozenset({Zone.GRAVEYARD})

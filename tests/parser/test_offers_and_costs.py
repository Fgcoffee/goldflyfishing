"""How far "you may" and "if you do" reach (F130), what "it" is in a condition
on a spell's own target or on the source (F131), additional costs (F126), and
instructions that aren't static abilities (F133), and the reverse (F134)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from mtgfish.parser.compile import parse_face, working
from mtgfish.rules.cr600_spells_and_abilities.abilities import AbilityKind
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.enums import CardType, Supertype, Zone
from mtgfish.rules.kernel.query import ConditionKind


@pytest.fixture(autouse=True)
def _registry(card_db):
    card_db.registry()


def _abilities(text: str, *, types: str = "Creature"):
    line = SimpleNamespace(types=CardType[types.upper()], supertypes=Supertype(0), subtypes=())
    face = SimpleNamespace(oracle_text=text, name="Test Card", type_line=line)
    return parse_face(SimpleNamespace(faces=(face,))).abilities


def _shape(effects):
    """The tree of kinds: a name for a leaf, (name, [children]) for the rest."""
    return [
        (e.kind.name, _shape(e.children)) if e.children else e.kind.name
        for e in effects
    ]


def _body(text: str, **kwargs):
    abilities = _abilities(text, **kwargs)
    assert all(map(working, abilities)), text
    return abilities[-1].effects


UPKEEP = "At the beginning of your upkeep, "


# -- one offer, or two ---------------------------------------------------------


def test_everything_joined_to_you_may_is_part_of_the_offer():
    effects = _body(UPKEEP + "you may pay {1} and discard a card. If you do, draw a card.")
    assert _shape(effects) == [("OPTIONAL", ["PAY_COST", "DISCARD"]), ("IF_YOU_DO", ["DRAW"])]


def test_the_rest_is_put_away_whatever_was_offered():
    effects = _body(
        "Look at the top five cards of your library. You may reveal a creature card from among them, "
        "then put the rest on the bottom of your library in a random order.",
        types="Sorcery",
    )
    assert _shape(effects)[-1] == "PUT_ON_LIBRARY"


def test_a_second_you_may_is_a_second_offer():
    effects = _body(
        "You may look at the top card of your library any time, and you may play lands from the top of your library."
    )
    assert _shape(effects) == ["PERMISSION", "PERMISSION"]


# -- questions side by side ----------------------------------------------------


def test_if_you_dont_is_not_inside_if_you_do():
    effects = _body(UPKEEP + "you may sacrifice a creature. If you do, draw a card. If you don't, you lose 1 life.")
    assert [e.kind.name for e in effects] == ["OPTIONAL", "IF_YOU_DO", "IF_YOU_DONT"]


def test_two_this_way_questions_stand_side_by_side():
    effects = _body(
        UPKEEP + "mill a card. If a land card is milled this way, you gain 1 life. "
        "If a creature card is milled this way, draw a card."
    )
    assert [e.kind.name for e in effects] == ["MILL", "IF_YOU_DO", "IF_YOU_DO"]


def test_if_you_dont_naming_the_offer_is_asked_when_there_was_none():
    effects = _body(
        "When this creature enters, look at the top card of your library. If it's a land card, you may put it onto "
        "the battlefield tapped. If you don't put the card onto the battlefield, put it into your hand."
    )
    assert [e.kind.name for e in effects] == ["LOOK_AT_TOP", "CONDITIONAL", "IF_YOU_DONT"]
    assert _shape(effects[2].children) == ["MOVE_ZONE"]


@pytest.mark.parametrize("asked", ["control a Ring-bearer", "control a Human"])
def test_if_you_dont_do_something_else_is_no_question_about_the_offer(asked):
    abilities = _abilities(UPKEEP + f"draw a card. If you don't {asked}, you lose 1 life.")
    assert not any(e.kind.name == "IF_YOU_DONT" for a in abilities for top in a.effects for e in top.walk())


def test_if_you_do_or_if_something_holds():
    offer, asked = _body(
        "When this creature enters, you may discard a card. If you do or if you control another Bear, you gain 3 life."
    )
    assert _shape(asked.children) == ["GAIN_LIFE"]
    assert _shape(asked.otherwise) == [("CONDITIONAL", ["GAIN_LIFE"])]


# -- what "it" is in a condition -------------------------------------------------


@pytest.mark.parametrize(
    "text",
    ["Destroy target creature if it's white.", "Exile target creature if its power is less than or equal to 2."],
)
def test_it_is_the_target_the_instruction_is_about(text):
    (effect,) = _body(text, types="Instant")
    assert effect.kind.name == "CONDITIONAL"
    assert effect.condition.kind.name == "AFFECTED_MATCHES"


def test_it_is_the_permanent_the_condition_names():
    effects = _body(
        "{T}, Remove a mining counter from this land: Add one mana of any color. "
        "If there are no mining counters on this land, sacrifice it.",
        types="Land",
    )
    assert effects[1].children[0].targets.source_only


# -- additional costs ------------------------------------------------------------


def _cost(text: str):
    (ability, *_) = _abilities(f"As an additional cost to cast this spell, {text}\nDraw a card.", types="Sorcery")
    assert working(ability), text
    return ability


def _kinds(cost):
    if cost.choices:
        return [_kinds(each) for each in cost.choices]
    return [c.kind.name for c in cost.components]


@pytest.mark.parametrize(
    ("text", "kinds"),
    [
        ("sacrifice a creature or pay {3}.", [["SACRIFICE"], ["MANA"]]),
        ("discard a card or pay 3 life.", [["DISCARD"], ["PAY_LIFE"]]),
        ("behold a Dragon or pay {1}.", [["BEHOLD"], ["MANA"]]),
        ("forage or pay {B}.", [["FORAGE"], ["MANA"]]),
        ("reveal a creature card from your hand.", ["REVEAL"]),
        ("put a -1/-1 counter on a creature you control.", ["PUT_COUNTERS"]),
        ("you may collect evidence 6.", ["COLLECT_EVIDENCE"]),
    ],
)
def test_an_additional_cost_is_a_cost(text, kinds):
    ability = _cost(text)
    additional = ability.additional_cost
    assert _kinds(additional.cost) == kinds
    assert additional.optional is text.startswith("you may")
    assert not ability.effects  # nothing left to happen on resolution


@pytest.mark.parametrize(
    "text",
    ["sacrifice any number of creatures.", "behold an Elf and exile it.", "choose a creature type."],
)
def test_an_additional_cost_nobody_can_charge_is_not_working(text):
    abilities = _abilities(f"As an additional cost to cast this spell, {text}\nDraw a card.", types="Sorcery")
    assert not working(abilities[0])


def test_the_revealed_card_is_the_one_the_cost_showed():
    abilities = _abilities(
        "As an additional cost to cast this spell, reveal a creature card from your hand.\n"
        "You gain life equal to the revealed card's mana value.",
        types="Instant",
    )
    assert abilities[1].effects[0].amount.kind.name == "COST_PAID"


# -- static abilities carry nothing out ------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Destroy target token.",
        "Discard a card, then draw a card.",
        "• Put three +1/+1 counters on this creature.",
        "For every seven Foods you control, Squirrels you control get +3/+3.",
    ],
)
def test_an_instruction_is_not_a_static_ability(text):
    (ability,) = _abilities(text)
    assert not working(ability)
    assert [e.rule for e in ability.effects] == ["unread-static-action"]


@pytest.mark.parametrize(
    "text",
    [
        "This creature enters tapped.",
        "This creature enters with two +1/+1 counters on it.",
        "As this creature enters, sacrifice any number of untapped Forests.",
        "Creatures you control get +1/+1.",
    ],
)
def test_statements_and_entering_are(text):
    (ability,) = _abilities(text)
    assert working(ability)


# -- a condition on the spell's own restriction ------------------------------------


def test_this_spell_cant_be_countered_while_its_condition_holds():
    """Exquisite Firecraft (F134): asked while the spell is on the stack, not
    as it resolves, when it is too late (CR 113.6, 611.3a)."""
    (ability,) = _abilities(
        "If there are two or more instant and/or sorcery cards in your graveyard, this spell can't be countered.",
        types="Sorcery",
    )
    assert ability.kind is AbilityKind.STATIC and ability.functions_in == frozenset({Zone.STACK})
    assert ability.static_condition.kind is ConditionKind.OBJECT_COUNT
    assert [e.kind for e in ability.effects] == [EffectKind.RESTRICTION]

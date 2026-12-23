"""Family N6 placeholder kinds (mtgfish/parser/families/n6_tail.py) and the older
kinds widened with them. Each phrase is a real card's instruction, its trigger or
cost already split off."""

from __future__ import annotations

import pathlib

import pytest

from mtgfish.parser import dummies
from mtgfish.parser.families import n6_tail

LINES = [
    line.split("\t")
    for line in (pathlib.Path(__file__).parent / "data" / "families_n6.tsv")
    .read_text(encoding="utf-8")
    .splitlines()
    if line and not line.startswith("#")
]
OWN = {d.name for d in n6_tail.DUMMIES}


@pytest.mark.parametrize(("kind", "card", "words"), LINES)
def test_names_the_kind(kind, card, words):
    found = dummies.whole(words)
    assert found is not None and found.name == kind, (card, words, found and found.name)


@pytest.mark.parametrize(
    "lead",
    [
        "Whenever this creature deals combat damage to a player, ",
        "When this enters, ",
        "At the beginning of your upkeep, ",
        "{2}, {T}: ",
        "Sacrifice this creature: ",
    ],
)
def test_never_swallows_a_trigger_or_a_cost(lead):
    """A kind that matched the whole ability would lose the trigger or cost the
    parser splits off (CR 602.1a, 603.1)."""
    caught = []
    for _, _, words in LINES:
        if words.startswith("When"):
            continue
        found = dummies.whole(lead + words[0].lower() + words[1:])
        if found is not None and found.name in OWN:
            caught.append((found.name, words))
    assert not caught


NON_MATCHES = [
    "Draw a card.",
    "Target creature gets +1/+1 until end of turn.",
    "You gain 3 life.",
    "Destroy target creature.",
    "Whenever this creature attacks, creatures can't block this turn.",
    "Whenever a creature you control attacks, it phases out at end of combat.",
    "Whenever this deals combat damage to a player, that player skips their next untap step.",
    "Create a 1/1 white Soldier creature token.",
    "Return target creature to its owner's hand.",
    "If that artifact is an Equipment, attach it to this creature.",
]


@pytest.mark.parametrize("words", NON_MATCHES)
def test_leaves_alone(words):
    found = dummies.whole(words)
    assert found is None or found.name not in OWN, (words, found and found.name)


@pytest.mark.parametrize(
    "words",
    [
        "Your left hand is a sandwich.",
        "The moon becomes a cheese.",
        "Players can't sing.",
        "As long as the sun shines, you smile.",
        "For each cat, pet it.",
        "Whenever you sneeze this turn, wave.",
        "That player loses their keys.",
    ],
)
def test_the_shape_alone_is_not_enough(words):
    """A broad kind must speak of the game, not only look like an effect."""
    assert dummies.whole(words) is None


def test_each_kind_cites_a_rule():
    for d in n6_tail.DUMMIES:
        assert d.rule and d.needs and d.whole, d.name
    assert {d.name for d in n6_tail.DUMMIES} >= n6_tail.BROAD

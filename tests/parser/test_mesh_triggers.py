"""The mesh's held triggers: an unreadable trigger condition is the placeholder, and
the body after it is read (prototypes/bricks/mesh.py, _held_triggers)."""

import sys
from pathlib import Path

import pytest

from mtgfish.data.db import CardDatabase
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "prototypes" / "bricks"))
import mesh


@pytest.fixture(scope="module")
def cards():
    db = CardDatabase()
    db.registry()
    names = {
        "Trouble in Pairs",
        "Harsh Mentor",
        "Guerrilla Tactics",
        "Shocker",
        "Laquatus's Champion",
        "Glorious End",
    }
    found = {c.name: c for c in db.iter_by_play_rate() if c.name in names}
    if len(found) < len(names):
        pytest.skip("card data isn't here")
    return found


def held(card):
    _, read, _ = mesh.parse_full(card)
    return [
        a for f in read.faces for a in f.abilities if mesh._unread_trigger(a) and mesh.placeheld(a)
    ]


def test_the_condition_may_hold_a_list(cards):
    (ability,) = held(cards["Trouble in Pairs"])
    assert ability.trigger.text.endswith("or casts their second spell each turn")
    assert [e.kind for e in ability.effects] == [EffectKind.DUMMY, EffectKind.DRAW]
    (ability,) = held(cards["Harsh Mentor"])
    assert ability.trigger.text.endswith("creature, or land on the battlefield")


def test_an_instants_own_trigger_is_kept(cards):
    (ability,) = held(cards["Guerrilla Tactics"])
    assert ability.trigger.text.endswith("causes you to discard this card")


@pytest.mark.parametrize("name", ["Shocker", "Laquatus's Champion", "Glorious End"])
def test_left_alone(cards, name):
    # A trigger the parser reads (what's refused is the body), and a delayed
    # trigger a spell creates (CR 603.7), aren't held.
    assert held(cards[name]) == []

"""The mesh's held parts (prototypes/bricks/mesh.py): an unreadable trigger condition,
player or sentence is the placeholder, and the rest of the ability is read."""

import sys
from pathlib import Path

import pytest

from mtgfish.data.db import CardDatabase
from mtgfish.parser.compile import parse_card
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
        "Sarkhan's Unsealing",
        "Liability",
        "Fallen Shinobi",
        "Demonic Pact",
        "Lose Calm",
        "Chandra, Dressed to Kill",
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


def test_an_instants_own_trigger_is_read(cards):
    # Read now: "it" is the card discarded, not the spell that made you discard it.
    (ability,) = [a for f in parse_card(cards["Guerrilla Tactics"]).faces for a in f.abilities if a.trigger is not None]
    (deals,) = ability.effects
    assert deals.kind is EffectKind.DAMAGE and deals.is_targeted and deals.damage_source is None


@pytest.mark.parametrize("name", ["Shocker", "Laquatus's Champion", "Glorious End"])
def test_left_alone(cards, name):
    # A trigger the parser reads (what's refused is the body), and a delayed
    # trigger a spell creates (CR 603.7), aren't held.
    assert held(cards[name]) == []


def test_a_condition_is_not_cut_inside_its_list(cards):
    """ "with power 4, 5, or 6" was read as "with power 4"."""
    ability = held(cards["Sarkhan's Unsealing"])[0]
    assert ability.trigger.text.endswith("with power 4, 5, or 6")
    assert EffectKind.DAMAGE in kinds(ability)


def kinds(ability):
    return [n.kind for e in ability.effects for n in e.walk()]


def rules(ability):
    return [n.rule for e in ability.effects for n in e.walk() if n.kind is EffectKind.DUMMY]


def test_an_unnamed_player_is_held_and_never_a_target(cards):
    """CR 115.10a: "that player" isn't a target, so the reading made with "target
    player" in its place keeps no target."""
    _, read, _ = mesh.parse_full(cards["Liability"])
    (ability,) = read.faces[0].abilities
    assert rules(ability) == ["phrase-player"]
    lose = next(n for e in ability.effects for n in e.walk() if n.kind is EffectKind.LOSE_LIFE)
    assert not lose.is_targeted


def test_sentences_keep_a_quoted_ability_whole():
    text = 'Create a token with "{T}: Add {G}. You lose 1 life." Then draw a card. You win.'
    assert mesh._sentences(text) == [
        'Create a token with "{T}: Add {G}. You lose 1 life."',
        "Then draw a card.",
        "You win.",
    ]


def test_a_broad_kind_gives_way_to_a_fuller_reading(cards):
    """Kinds that only name a class of effect (Dummy.broad) are the last resort."""
    _, read, _ = mesh.parse_full(cards["Lose Calm"])
    assert not any(mesh._only_broad(a) for f in read.faces for a in f.abilities)
    _, read, _ = mesh.parse_full(cards["Chandra, Dressed to Kill"])
    last = read.faces[0].abilities[-1]
    assert EffectKind.EXILE in kinds(last) and "create-emblem" in rules(last)


def test_a_modal_header_rider_is_held(cards):
    _, read, _ = mesh.parse_full(cards["Demonic Pact"])
    ability = next(a for a in read.faces[0].abilities if a.trigger)
    assert mesh.placeheld(ability) and EffectKind.DRAW in kinds(ability)

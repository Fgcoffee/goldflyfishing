"""stated-restriction wordings read as real restrictions.

- "<creatures> can't block <attackers>": a BLOCK restriction whose counterpart
  is the attacker (CR 509.1b). "... can't block it" stays with the built
  blocker-filter-restriction kind; "... unless you pay {1}" (Hipparion) stays
  unread.
- "This creature can't attack unless/if defending player controls <a
  described permanent>": a restriction asked of each player it could attack
  (CR 508.1c, 802.2a).
"""

from __future__ import annotations

import pytest

from mtgfish.parser.compile import parse_card
from mtgfish.rules.cr500_turn_structure.restrictions import Act
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.enums import CardType
from mtgfish.rules.kernel.query import Comparison, ConditionKind, PlayerScope


def _effects(card_db, name, key):
    card = card_db.lookup(name)
    out = []
    for face in parse_card(card).faces:
        for ability in face.abilities:
            if key in ability.text.lower():
                assert not ability.unparsed, ability.text
                out.extend(ability.effects)
    assert out, name
    return out


def _restriction(card_db, name):
    (effect,) = [e for e in _effects(card_db, name, "can't block") if e.kind is EffectKind.RESTRICTION]
    (r,) = effect.restrictions
    assert r.act is Act.BLOCK
    return r


def test_ironclaw_orcs(card_db):
    r = _restriction(card_db, "Ironclaw Orcs")
    assert r.subject.source_only
    assert r.counterpart.types_all == CardType.CREATURE
    assert r.counterpart.power.comparison is Comparison.GE
    assert r.counterpart.power.value.constant == 2


def test_hunted_ghoul(card_db):
    r = _restriction(card_db, "Hunted Ghoul")
    assert list(r.counterpart.subtypes_all) == ["Human"]


def test_cowards_cant_block_warriors(card_db):
    r = _restriction(card_db, "Kargan Intimidator")
    assert list(r.subject.subtypes_all) == ["Coward"]
    assert list(r.counterpart.subtypes_all) == ["Warrior"]


def test_heat_wave_creatures_you_control(card_db):
    from mtgfish.rules.kernel.query import ControllerRelation

    r = _restriction(card_db, "Heat Wave")
    assert r.counterpart.controller is ControllerRelation.YOU


@pytest.mark.parametrize(
    "name", ["Den Protector", "Feasting Hobbit", "Silumgar Assassin"]
)
def test_cant_block_it_stays_with_its_built_kind(card_db, name):
    (effect,) = _effects(card_db, name, "can't block it")
    assert effect.kind is EffectKind.DUMMY
    assert effect.rule == "blocker-filter-restriction"


def test_hipparion_pays_to_block_and_stays_unread(card_db):
    (effect,) = _effects(card_db, "Hipparion", "can't block")
    assert effect.kind is EffectKind.DUMMY
    assert effect.rule == "stated-restriction"


@pytest.mark.parametrize(
    ("name", "unless"),
    [
        ("Whimwader", True),
        ("Lurking Green Dragon", True),
        ("Ronom Serpent", True),
        ("Dandân", True),
        ("Mogg Jailer", False),
        ("Goblin Mutant", False),
        ("Orgg", False),
        ("Veteran Brawlers", False),
        ("Branded Brawlers", False),
    ],
)
def test_cant_attack_a_player_who_controls_or_doesnt(card_db, name, unless):
    (effect,) = _effects(card_db, name, "can't attack")
    assert effect.kind is EffectKind.RESTRICTION
    (r,) = effect.restrictions
    assert r.act is Act.ATTACK_DEFENDING_PLAYER
    assert r.subject.source_only
    assert (r.condition.kind is ConditionKind.NOT) is unless
    asked = r.condition.operands[0] if unless else r.condition
    assert asked.kind is ConditionKind.COMPARE_COUNTS
    assert asked.players.scope is PlayerScope.THAT_PLAYER


def test_veteran_brawlers_untapped_land(card_db):
    (effect,) = _effects(card_db, "Veteran Brawlers", "can't attack")
    described = effect.restrictions[0].condition.filter
    assert described.types_all == CardType.LAND
    assert described.tapped is False


@pytest.mark.parametrize(
    "name", ["Godhunter Octopus", "Vantress Gargoyle", "Chained Throatseeker", "Crown-Hunter Hireling"]
)
def test_defending_player_wordings_not_read_stay_unread(card_db, name):
    """"an enchantment or an enchanted permanent", "seven or more cards in
    their graveyard", "is poisoned", "is the monarch": not a described
    permanent, so not this kind."""
    effects = _effects(card_db, name, "can't attack")
    assert all(e.rule != "attack-only-if-defender-controls" for e in effects)

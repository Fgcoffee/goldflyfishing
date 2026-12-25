"""player-gets-counters read by the grammar (CR 122.1): experience counters
(ADD_EXPERIENCE), energy by number, "that many" and "an amount of {E} equal
to ..." (CR 107.14, ADD_ENERGY), rad counters (CR 728.1, ADD_PLAYER_COUNTERS
with the kind). Real Oracle texts; the near misses stay unread. The last test
runs the new instruction in the Python engine."""

from __future__ import annotations

import pytest

from mtgfish.parser.compile import has_unread_placeholder, parse_card
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.query import PlayerScope, ValueKind


def _counters(card_db, name, words):
    abilities = parse_card(card_db.lookup(name)).faces[0].abilities
    ability = next(a for a in abilities if words in a.text)
    nodes = [node for effect in ability.effects for node in effect.walk()]
    assert not ability.unparsed and not has_unread_placeholder(ability), name
    assert all(node.kind is not EffectKind.DUMMY for node in nodes), name
    kinds = (EffectKind.ADD_EXPERIENCE, EffectKind.ADD_ENERGY, EffectKind.ADD_PLAYER_COUNTERS)
    (effect,) = [n for n in nodes if n.kind in kinds]
    return effect


@pytest.mark.parametrize("name", [
    "Meren of Clan Nel Toth", "Daxos the Returned", "Mizzix of the Izmagnus", "Ezuri, Claw of Progress",
])
def test_you_get_an_experience_counter(card_db, name):
    effect = _counters(card_db, name, "experience counter")
    assert effect.kind is EffectKind.ADD_EXPERIENCE and effect.amount.constant == 1
    assert effect.players.scope is PlayerScope.YOU


@pytest.mark.parametrize("name, words, kind", [
    ("Aethertide Whale", "six {E}", ValueKind.CONSTANT),
    ("Sphinx of the Revelation", "that many {E}", ValueKind.EVENT_AMOUNT),
    ("Robobrain War Mind", "amount of {E}", ValueKind.COUNT),
    ("Peema Aether-Seer", "amount of {E}", ValueKind.GREATEST_AMONG),
])
def test_energy_amounts(card_db, name, words, kind):
    effect = _counters(card_db, name, words)
    assert effect.kind is EffectKind.ADD_ENERGY and effect.amount.kind is kind


@pytest.mark.parametrize("name, scope, amount", [
    ("Mirelurk Queen", PlayerScope.TARGET_PLAYER, 2),
    ("The Wise Mothman", PlayerScope.EACH_PLAYER, 1),
    ("Screeching Scorchbeast", PlayerScope.EACH_PLAYER, 2),
    ("Acquired Mutation", PlayerScope.DEFENDING_PLAYER, 2),
])
def test_rad_counters(card_db, name, scope, amount):
    effect = _counters(card_db, name, "rad counter")
    assert effect.kind is EffectKind.ADD_PLAYER_COUNTERS and effect.counter_type == "rad"
    assert effect.players.scope is scope and effect.amount.constant == amount
    assert effect.is_targeted is (scope is PlayerScope.TARGET_PLAYER)


@pytest.mark.parametrize("name, words", [
    # "for each player who discarded a card this turn": not read.
    ("Azula, Ruthless Firebender", "experience counter for each"),
    # "a number of rad counters equal to its power": the dying creature's.
    ("Feral Ghoul", "rad counters equal to"),
    # "that opponent", "an additional poison counter".
    ("Norn's Decree", "poison counter"),
    ("Necrogen Rotpriest", "additional poison counter"),
])
def test_near_misses_stay_unread(card_db, name, words):
    abilities = parse_card(card_db.lookup(name)).faces[0].abilities
    ability = next(a for a in abilities if words in a.text)
    nodes = [node for effect in ability.effects for node in effect.walk()]
    assert ability.unparsed or has_unread_placeholder(ability) or any(n.kind is EffectKind.DUMMY for n in nodes)


def test_rad_counters_go_on_the_players_in_the_python_engine(card_db):
    from harness import ScriptedAbilities, make_board

    from mtgfish.parser.clauses import parse_effects
    from mtgfish.parser.tokens import Stream
    from mtgfish.rules.cr600_spells_and_abilities.resolve import Resolution, execute

    board = make_board(card_db, ScriptedAbilities())
    source = board.play("Grizzly Bears", 0)
    effects = parse_effects(Stream.of("Each player gets two rad counters."))
    execute(Resolution(board.game, source.id, source.controller), effects)
    assert [board.game.player(p).rad for p in (0, 1)] == [2, 2]

"""Damage to players is dealt to players: "this creature deals 1 damage to
each opponent" once hurt the creature too, having named no object."""

from __future__ import annotations

import pytest
from harness import ScriptedAbilities, make_board

from mtgfish.parser.compile import parse_card
from mtgfish.rules.cr600_spells_and_abilities.resolve import Resolution, execute
from mtgfish.rules.kernel.ids import PlayerId


@pytest.mark.parametrize(
    ("name", "start", "lost"),
    [("Firedrinker Satyr", "{1}{R}", [1, 0]), ("Kessig Flamebreather", "Whenever", [0, 1])],
)
def test_the_creature_dealing_it_is_unhurt(card_db, name, start, lost):
    card = parse_card(card_db.lookup(name))
    board = make_board(card_db, ScriptedAbilities().add(name, *card.faces[0].abilities))
    creature = board.play(name, 0)
    before = [p.life for p in board.game.players]
    ability = next(a for a in card.faces[0].abilities if a.text.startswith(start))
    execute(Resolution(game=board.game, source=creature.id, controller=PlayerId(0)), ability.effects)
    assert [b - p.life for b, p in zip(before, board.game.players)] == lost
    assert creature.damage == 0

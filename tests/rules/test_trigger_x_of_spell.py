"""A cast trigger whose effect speaks of the X in the spell's mana cost
("Whenever you cast a spell with {X} in its mana cost, ... put X +1/+1
counters on it"): that X is the spell's (CR 107.3e), fixed as the ability
goes on the stack, and read off the source while it resolves (CR 107.3f).
TS: triggers.ts (``x_of_spell``) and stack.ts ``resolveAbility``."""

from __future__ import annotations

from dataclasses import replace

import pytest

from mtgfish.parser.verdicts import VerdictStore
from mtgfish.rules.cr100_game_concepts.cr117_priority import ActionKind, _perform
from mtgfish.rules.kernel.enums import Phase
from mtgfish.rules.kernel.ids import PlayerId, player_target
from mtgfish.rules.kernel.legality import legal_actions
from mtgfish.ui.sandbox import PassiveOpponent, Sandbox

YOU = PlayerId(0)


@pytest.fixture
def box(card_db, tmp_path):
    card_db.registry()
    table = Sandbox(db=card_db, verdicts=VerdictStore(tmp_path / "v.json"))
    table.game.agents[0] = PassiveOpponent()
    table.game.agents[1] = PassiveOpponent()
    table.game.active_player = YOU
    table.game.phase = Phase.PRECOMBAT_MAIN
    return table


def _place(box, name, zone="battlefield", player=0):
    before = set(box.game.objects)
    box.put(name, zone, player)
    return next(o for oid, o in box.game.objects.items() if oid not in before and o.card.name == name)


def _cast_blaze(box, x):
    blaze = _place(box, "Blaze", "hand")
    box.give_mana(1 + x, 0)
    action = next(a for a in legal_actions(box.game, YOU) if a.kind is ActionKind.CAST_SPELL and a.source == blaze.id)
    assert _perform(box.game, YOU, replace(action, x_value=x, targets=((player_target(PlayerId(1)),),)))
    box.settle()


def test_nev_puts_the_spells_x_counters(box):
    for name in ("Nev, the Practical Dean", "Blaze"):
        if box.db.lookup(name) is None:
            pytest.skip(f"{name} is not in this card pool")
    nev = _place(box, "Nev, the Practical Dean")
    _cast_blaze(box, 2)
    assert len(box.game.stack) == 2
    box.resolve_top()
    assert nev.counter_count("+1/+1") == 2
    assert nev.x_value == 0

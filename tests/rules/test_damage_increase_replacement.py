"""damage-amount-increase, read as the amount replacement it is (CR 614.1a,
701.10g), in the Python engine: "Double all damage this would deal"
(Wolverine), "damage to enchanted player" (Curse of Bloodletting, CR 303.4b),
"plus X" for the turn from an activated ability (Taii Wakeen: the X paid,
settled as the ability resolves, CR 107.3, 608.2h; CR 611.2 for the turn)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from mtgfish.parser.verdicts import VerdictStore
from mtgfish.rules.cr100_game_concepts.actions import attach_to_player, deal_damage
from mtgfish.rules.cr100_game_concepts.cr106_mana import ManaKind
from mtgfish.rules.cr100_game_concepts.cr117_priority import Action, ActionKind, _perform
from mtgfish.rules.cr600_spells_and_abilities.cr614_replacement import ReplacementKind
from mtgfish.rules.kernel.enums import Duration, Phase
from mtgfish.rules.kernel.ids import PlayerId
from mtgfish.ui.sandbox import PassiveOpponent, Sandbox

YOU, THEM = PlayerId(0), PlayerId(1)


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
    if box.db.lookup(name) is None:
        pytest.skip(f"{name} is not in this card pool")
    before = set(box.game.objects)
    box.put(name, zone, player)
    obj = next(
        box.game.objects[oid]
        for oid in box.game.objects
        if oid not in before and box.game.objects[oid].card.name == name
    )
    obj.summoning_sick = False
    return obj


def _life(box, player):
    return box.game.player(player).life


def test_wolverine_doubles_its_own_damage_only(box):
    wolverine = _place(box, "Wolverine, Best There Is")
    bears = _place(box, "Grizzly Bears")
    start = _life(box, THEM)
    deal_damage(box.game, THEM, 2, source=wolverine.id, source_controller=YOU, combat=True)
    assert _life(box, THEM) == start - 4
    deal_damage(box.game, THEM, 2, source=bears.id, source_controller=YOU, combat=True)
    assert _life(box, THEM) == start - 6


def test_curse_of_bloodletting_doubles_damage_to_the_enchanted_player_only(box):
    curse = _place(box, "Curse of Bloodletting")
    attach_to_player(box.game, curse, THEM)
    box.game.invalidate_characteristics()
    bears = _place(box, "Grizzly Bears")
    start = (_life(box, YOU), _life(box, THEM))
    deal_damage(box.game, THEM, 2, source=bears.id, source_controller=YOU)
    deal_damage(box.game, YOU, 2, source=bears.id, source_controller=YOU)
    assert (_life(box, YOU), _life(box, THEM)) == (start[0] - 2, start[1] - 4)


def test_taii_wakeen_adds_the_x_paid_to_noncombat_damage_this_turn(box):
    taii = _place(box, "Taii Wakeen, Perfect Shot")
    bears = _place(box, "Grizzly Bears")
    box.game.player(0).mana_pool.add(ManaKind(), 3)
    abilities = box.game.characteristics(taii).abilities
    index = next(i for i, a in enumerate(abilities) if a.text.startswith("{X}, {T}"))
    action = Action(ActionKind.ACTIVATE_ABILITY, source=taii.id, ability_index=index)
    assert _perform(box.game, YOU, replace(action, x_value=3))
    box.resolve_top()
    (made,) = [r for r in box.game.replacement_effects if r.kind is ReplacementKind.MODIFY_DAMAGE]
    assert made.amount == 3 and made.duration == Duration.END_OF_TURN
    start = _life(box, THEM)
    deal_damage(box.game, THEM, 1, source=bears.id, source_controller=YOU)
    assert _life(box, THEM) == start - 4
    deal_damage(box.game, THEM, 1, source=bears.id, source_controller=YOU, combat=True)
    assert _life(box, THEM) == start - 5

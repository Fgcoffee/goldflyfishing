"""Cycling triggers (CR 702.29c-f). Cycling a card is discarding it to pay a
cycling cost; CYCLED is about the card as it is after that discard and names
the player who cycled it. "When you cycle this card" works from wherever the
card went (CR 702.29c); "whenever you cycle or discard a card" triggers once
for a cycled card (CR 702.29d); typecycling is cycling (CR 702.29e-f). TS:
engine/test/rules/cycling_triggers_real.test.ts."""

from __future__ import annotations

from dataclasses import replace

import pytest

from mtgfish.parser.verdicts import VerdictStore
from mtgfish.rules.cr100_game_concepts.cr117_priority import ActionKind, _perform
from mtgfish.rules.kernel.enums import Phase, Zone
from mtgfish.rules.kernel.gameobject import ObjectKind
from mtgfish.rules.kernel.ids import NO_OBJECT, PlayerId
from mtgfish.rules.kernel.legality import legal_actions
from mtgfish.ui.sandbox import PassiveOpponent, Sandbox

YOU = PlayerId(0)
CARDS = ("Decree of Pain", "Archfiend of Ifnir", "Fractured Sanity", "Shark Typhoon", "Drownyard Lurker",
         "Grizzly Bears", "Ash Barrens", "Plains", "Benalish Partisan", "Valiant Rescuer")


@pytest.fixture
def box(card_db, tmp_path):
    for name in CARDS:
        if card_db.lookup(name) is None:
            pytest.skip(f"{name} is not in this card pool")
    card_db.registry()
    table = Sandbox(db=card_db, verdicts=VerdictStore(tmp_path / "v.json"))
    table.game.agents[0] = PassiveOpponent()
    table.game.agents[1] = PassiveOpponent()
    table.game.active_player = YOU
    table.game.phase = Phase.PRECOMBAT_MAIN
    for _ in range(6):
        table.put("Grizzly Bears", "library", 0)
        table.put("Grizzly Bears", "library", 1)
    return table


def _place(box, name, zone="battlefield", player=0):
    before = set(box.game.objects)
    box.put(name, zone, player)
    return next(o for oid, o in box.game.objects.items() if oid not in before and o.card.name == name)


def _triggers(box):
    return sum(
        1 for oid in box.game.stack
        if box.game.objects[oid].kind is ObjectKind.ABILITY and box.game.objects[oid].trigger_event is not None
    )


def _cycle(box, card, x=0, player=YOU):
    box.give_mana(10, int(player))
    box.game.priority_player = player
    action = next(a for a in legal_actions(box.game, player) if a.kind is ActionKind.ACTIVATE_ABILITY and a.source == card.id)
    assert _perform(box.game, player, replace(action, x_value=x))
    box.settle()


def _resolve_all(box):
    box.settle()
    while box.game.stack:
        box.resolve_top()
        box.settle()


def _on_battlefield(box, name, player):
    return [o for o in box.game.objects.values()
            if o.zone is Zone.BATTLEFIELD and o.superseded_by == NO_OBJECT and o.controller == player
            and o.card is not None and o.card.name == name]


def test_decree_of_pain_triggers_from_the_graveyard(box):
    _place(box, "Grizzly Bears", player=1)
    decree = _place(box, "Decree of Pain", "hand")
    _cycle(box, decree)
    assert _triggers(box) == 1
    _resolve_all(box)
    assert not _on_battlefield(box, "Grizzly Bears", PlayerId(1))


def test_decree_of_pain_cast_is_not_cycled(box):
    decree = _place(box, "Decree of Pain", "hand")
    box.give_mana(10, 0)
    action = next(a for a in legal_actions(box.game, YOU) if a.kind is ActionKind.CAST_SPELL and a.source == decree.id)
    assert _perform(box.game, YOU, action)
    box.settle()
    assert _triggers(box) == 0


def test_archfiend_triggers_once_for_a_cycled_card(box):
    _place(box, "Archfiend of Ifnir")
    bears = _place(box, "Grizzly Bears", player=1)
    _cycle(box, _place(box, "Fractured Sanity", "hand"))
    assert _triggers(box) == 2  # Archfiend's and Fractured Sanity's own
    _resolve_all(box)
    assert bears.counter_count("-1/-1") == 1


def test_archfiend_counts_typecycling(box):
    _place(box, "Archfiend of Ifnir")
    bears = _place(box, "Grizzly Bears", player=1)
    box.put("Plains", "library", 0)
    _cycle(box, _place(box, "Ash Barrens", "hand"))
    assert _triggers(box) == 1
    _resolve_all(box)
    assert bears.counter_count("-1/-1") == 1


def test_shark_typhoon_takes_the_cycling_x(box):
    _cycle(box, _place(box, "Shark Typhoon", "hand"), x=3)
    assert _triggers(box) == 1
    _resolve_all(box)
    tokens = [o for o in box.game.objects.values()
              if o.zone is Zone.BATTLEFIELD and o.superseded_by == NO_OBJECT and o.kind is ObjectKind.TOKEN]
    assert len(tokens) == 1
    chars = box.game.characteristics(tokens[0])
    assert (chars.power, chars.toughness) == (3, 3)


def test_drownyard_lurker_cast_or_cycle(box):
    lurker = _place(box, "Drownyard Lurker", "hand")
    box.give_mana(10, 0)
    action = next(a for a in legal_actions(box.game, YOU) if a.kind is ActionKind.CAST_SPELL and a.source == lurker.id)
    assert _perform(box.game, YOU, action)
    box.settle()
    assert _triggers(box) == 1
    _resolve_all(box)
    _cycle(box, _place(box, "Drownyard Lurker", "hand"))
    assert _triggers(box) == 1
    _resolve_all(box)
    tokens = [o for o in box.game.objects.values()
              if o.zone is Zone.BATTLEFIELD and o.superseded_by == NO_OBJECT and o.kind is ObjectKind.TOKEN]
    assert len(tokens) == 2


def test_benalish_partisan_cycling_itself_is_not_another_card(box):
    _cycle(box, _place(box, "Benalish Partisan", "hand"))
    assert _triggers(box) == 0
    _resolve_all(box)
    _cycle(box, _place(box, "Fractured Sanity", "hand"))
    assert _triggers(box) == 2


def test_valiant_rescuer_first_cycle_each_turn(box):
    _place(box, "Valiant Rescuer")
    _cycle(box, _place(box, "Fractured Sanity", "hand"))
    assert _triggers(box) == 2
    _resolve_all(box)
    _cycle(box, _place(box, "Fractured Sanity", "hand"))
    assert _triggers(box) == 1

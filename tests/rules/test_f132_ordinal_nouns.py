"""F132: an ordinal that names what it counts fires on the nth event about
such a thing that player made this turn (CR 603.2), each judged as it was
then. "Their first noncreature spell each turn" ignores the creature spell
cast before it; a spell that has left the stack since still counted; "this
creature attacks for the first time each turn" counts this creature's
attacks, not every attacker's."""

from __future__ import annotations

import pytest
from harness import ScriptedAbilities, make_board

from mtgfish.parser.tokens import Stream
from mtgfish.parser.triggers import parse_trigger
from mtgfish.rules.cr600_spells_and_abilities.abilities import Ability
from mtgfish.rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from mtgfish.rules.kernel.enums import Zone
from mtgfish.rules.kernel.events import Event, EventKind
from mtgfish.rules.kernel.ids import PlayerId

ESPER = "Whenever an opponent casts their first noncreature spell each turn, draw a card."
SAPPHIRE = "When you cast your second noncreature spell in a turn, draw a card."
AURELIA = "Whenever this creature attacks for the first time each turn, draw a card."


@pytest.fixture
def board(card_db):
    return make_board(card_db, ScriptedAbilities())


def watch(board, text: str, holder: str = "Grizzly Bears", controller: int = 0):
    trigger = parse_trigger(Stream.of(text))
    assert trigger is not None and trigger.ordinal, text
    ability = Ability.triggered(trigger, Effect(EffectKind.NOTHING, text=text), text=text)
    board.scripts.add(holder, ability)
    obj = board.play(holder, controller)
    board.game.pending_triggers.clear()
    return obj


def fired(board, text: str) -> int:
    count = sum(1 for p in board.game.pending_triggers if p.ability.text == text)
    board.game.pending_triggers.clear()
    return count


def cast(board, name: str, caster: int):
    """``caster`` casts ``name``: on the stack, then the cast event (CR 601.2i)."""
    spell = board._place(name, caster, Zone.STACK)
    board.game.emit(Event(EventKind.CAST_SPELL, object_id=spell.id, player=PlayerId(caster)))
    return spell


def test_a_creature_spell_first_doesnt_use_up_the_first_noncreature_spell(board):
    watch(board, ESPER, holder="Llanowar Elves", controller=0)
    cast(board, "Grizzly Bears", 1)
    assert fired(board, ESPER) == 0
    cast(board, "Shock", 1)
    assert fired(board, ESPER) == 1
    cast(board, "Divination", 1)
    assert fired(board, ESPER) == 0


def test_a_spell_that_has_left_the_stack_still_counted(board):
    watch(board, ESPER, holder="Llanowar Elves", controller=0)
    first = cast(board, "Shock", 1)
    board.game.pending_triggers.clear()
    board.game.move_object(first, Zone.GRAVEYARD)
    cast(board, "Divination", 1)
    assert fired(board, ESPER) == 0


def test_spells_cast_before_the_permanent_arrived_count(board):
    cast(board, "Shock", 0)
    watch(board, SAPPHIRE, holder="Llanowar Elves", controller=0)
    cast(board, "Grizzly Bears", 0)
    assert fired(board, SAPPHIRE) == 0
    cast(board, "Divination", 0)
    assert fired(board, SAPPHIRE) == 1


def test_the_first_attack_is_this_creatures_own(board):
    bears = board.play("Grizzly Bears", 0)
    aurelia = watch(board, AURELIA, holder="Serra Angel", controller=0)
    for attacker in (bears, aurelia):
        board.game.emit(Event(EventKind.ATTACKS, object_id=attacker.id, player=PlayerId(0), amount=1))
    assert fired(board, AURELIA) == 1
    for attacker in (bears, aurelia):
        board.game.emit(Event(EventKind.ATTACKS, object_id=attacker.id, player=PlayerId(0), amount=1))
    assert fired(board, AURELIA) == 0

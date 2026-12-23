""" "Can't be countered" (CR 101.2, 701.6a; F134) and "that creature can't
block" (F135) on a Python board: the restriction was read and nothing asked
about it, and "that creature" was every creature."""

from __future__ import annotations

from harness import ScriptedAbilities, make_board

from mtgfish.parser.compile import parse_card
from mtgfish.rules.cr500_turn_structure.restrictions import Act, prohibited
from mtgfish.rules.cr600_spells_and_abilities.resolve import Resolution, execute
from mtgfish.rules.kernel.enums import Zone


def _board(card_db, *names):
    scripted = ScriptedAbilities()
    for name in names:
        scripted.add(name, *parse_card(card_db.lookup(name)).faces[0].abilities)
    return make_board(card_db, scripted)


def _counter(card_db, board, spell):
    (effect,) = parse_card(card_db.lookup("Counterspell")).faces[0].abilities[0].effects
    counter = board._place("Counterspell", 1, Zone.STACK)
    execute(Resolution(board.game, counter.id, counter.controller, targets=((spell.id,),)), (effect,))
    return spell.id not in board.game.stack


def test_a_spell_that_cant_be_countered(card_db):
    board = _board(card_db, "Supreme Verdict", "Counterspell", "Divination")
    assert _counter(card_db, board, board._place("Divination", 0, Zone.STACK))
    assert not _counter(card_db, board, board._place("Supreme Verdict", 0, Zone.STACK))


def test_that_creature_alone_cant_block(card_db):
    board = _board(card_db, "Mugging")
    first, second = board.play("Hill Giant", 1), board.play("Hill Giant", 1)
    mugging = board._place("Mugging", 0, Zone.STACK)
    effects = parse_card(card_db.lookup("Mugging")).faces[0].abilities[0].effects
    execute(Resolution(board.game, mugging.id, mugging.controller, targets=((first.id,),)), effects)
    assert prohibited(board.game, Act.BLOCK, obj=first) is not None
    assert prohibited(board.game, Act.BLOCK, obj=second) is None

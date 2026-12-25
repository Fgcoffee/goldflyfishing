"""'Put it into its owner's library third from the top' on a Python board
(put-into-library-nth-from-top, CR 401.7): N - 1 cards above it, or the
bottom of a library with fewer than N cards."""

from __future__ import annotations

from harness import ScriptedAbilities, make_board

from mtgfish.parser.compile import parse_card
from mtgfish.rules.cr100_game_concepts import actions
from mtgfish.rules.cr600_spells_and_abilities.resolve import Resolution, execute
from mtgfish.rules.kernel.enums import Zone
from mtgfish.rules.kernel.ids import PlayerId


def _board(card_db, *names):
    scripted = ScriptedAbilities()
    for name in names:
        scripted.add(name, *parse_card(card_db.lookup(name)).faces[0].abilities)
    board = make_board(card_db, scripted)
    board.game.turn_history.clear()
    return board


def _library_names(board, player: int) -> list[str]:
    return [board.chars(board.game.objects[i]).name for i in board.game.player(PlayerId(player)).library]


def _oust(card_db, board, target):
    effects = parse_card(card_db.lookup("Oust")).faces[0].abilities[0].effects
    oust = board._place("Oust", 0, Zone.STACK)
    execute(Resolution(board.game, oust.id, oust.controller, targets=((target.id,),)), effects)


def test_god_eternal_oketra_dies_and_goes_third_from_the_top(card_db):
    board = _board(card_db, "God-Eternal Oketra")
    oketra = board.play("God-Eternal Oketra", 0)
    before = len(board.game.player(PlayerId(0)).library)
    assert before >= 3
    actions.destroy(board.game, oketra)
    board.settle()
    board.resolve_stack()
    names = _library_names(board, 0)
    assert len(names) == before + 1
    assert names[2] == "God-Eternal Oketra"
    assert "God-Eternal Oketra" not in board.in_graveyard(0)


def test_oust_second_from_the_top_of_its_owners_library_and_its_controller_gains_3(card_db):
    board = _board(card_db, "Oust")
    bears = board.play("Grizzly Bears", 1)
    life = board.game.player(PlayerId(1)).life
    _oust(card_db, board, bears)
    assert _library_names(board, 1)[1] == "Grizzly Bears"
    assert board.game.player(PlayerId(1)).life == life + 3


def test_a_library_with_fewer_cards_gets_it_on_the_bottom(card_db):
    board = _board(card_db, "Oust")
    library = board.game.player(PlayerId(1)).library
    del library[:]
    bears = board.play("Grizzly Bears", 1)
    _oust(card_db, board, bears)
    assert _library_names(board, 1) == ["Grizzly Bears"]

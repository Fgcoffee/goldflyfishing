"""List C trigger conditions on a Python board: "whenever an opponent draws a
card except the first one they draw in each of their draw steps" (CR 504.1,
Xyris, the Writhing Storm). Part of the trigger event (CR 603.2)."""

from __future__ import annotations

from harness import ScriptedAbilities, make_board

from mtgfish.parser.compile import parse_card
from mtgfish.rules.cr100_game_concepts import actions
from mtgfish.rules.cr500_turn_structure.cr500_turn import TurnOptions, _turn_based_actions
from mtgfish.rules.kernel.enums import Phase, Step, Zone
from mtgfish.rules.kernel.ids import PlayerId

XYRIS = "Xyris, the Writhing Storm"


def _board(card_db):
    card = parse_card(card_db.lookup(XYRIS))
    board = make_board(card_db, ScriptedAbilities().add(XYRIS, *card.faces[0].abilities))
    xyris = board.play(XYRIS, 0)
    return board, xyris


def _xyris_triggers(board, xyris) -> int:
    return sum(1 for i in board.game.stack if board.game.objects[i].source == xyris.id)


def _draw_step(board, player: int) -> None:
    game = board.game
    game.active_player = PlayerId(player)
    game.phase, game.step = Phase.BEGINNING, Step.DRAW
    _turn_based_actions(game, Step.DRAW, TurnOptions())
    board.settle()


def test_the_first_card_of_their_draw_step_does_not_trigger_the_second_does(card_db):
    board, xyris = _board(card_db)
    _draw_step(board, 1)
    assert _xyris_triggers(board, xyris) == 0
    board.game.draw(PlayerId(1), 1)
    board.settle()
    assert _xyris_triggers(board, xyris) == 1


def test_a_draw_outside_their_draw_step_triggers(card_db):
    board, xyris = _board(card_db)
    board.game.step = Step.UPKEEP
    board.game.active_player = PlayerId(1)
    board.game.draw(PlayerId(1), 1)
    board.settle()
    assert _xyris_triggers(board, xyris) == 1
    board.resolve_stack()
    _draw_step(board, 1)  # drew earlier this turn: this is still their first in the step
    assert _xyris_triggers(board, xyris) == 0


def test_a_draw_in_someone_elses_draw_step_triggers(card_db):
    board, xyris = _board(card_db)
    _draw_step(board, 0)  # your own draw: not an opponent's
    assert _xyris_triggers(board, xyris) == 0
    board.game.draw(PlayerId(1), 1)
    board.settle()
    assert _xyris_triggers(board, xyris) == 1


def _scripted(card_db, name):
    card = parse_card(card_db.lookup(name))
    board = make_board(card_db, ScriptedAbilities().add(name, *card.faces[0].abilities))
    board.game.turn_history.clear()  # the opening hands were drawn "this turn"
    return board, board.play(name, 0)


def _from(board, source) -> int:
    return sum(1 for i in board.game.stack if board.game.objects[i].source == source.id)


def test_valgavoth_counts_the_first_life_loss_of_their_own_turn(card_db):
    board, valgavoth = _scripted(card_db, "Valgavoth, Harrower of Souls")
    actions.lose_life(board.game, PlayerId(1), 2)  # your turn
    board.settle()
    assert _from(board, valgavoth) == 0
    board.game.turn_history.clear()  # a new turn: theirs
    board.game.active_player = PlayerId(1)
    actions.lose_life(board.game, PlayerId(1), 2)
    board.settle()
    assert _from(board, valgavoth) == 1
    board.resolve_stack()
    actions.lose_life(board.game, PlayerId(1), 2)
    board.settle()
    assert _from(board, valgavoth) == 0


def test_council_of_four_second_card_on_their_own_turn(card_db):
    board, council = _scripted(card_db, "The Council of Four")
    board.game.active_player = PlayerId(1)
    board.game.draw(PlayerId(0), 2)  # player 0's second card, on player 1's turn
    board.settle()
    assert _from(board, council) == 0
    board.game.draw(PlayerId(1), 2)
    board.settle()
    assert _from(board, council) == 1


def test_lady_octopus_first_or_second_card(card_db):
    board, octopus = _scripted(card_db, "Lady Octopus, Inspired Inventor")
    seen = []
    for _ in range(3):
        board.game.draw(PlayerId(0), 1)
        board.settle()
        seen.append(_from(board, octopus))
        board.resolve_stack()
    assert seen == [1, 1, 0]


def _attack_board(card_db, names):
    from harness import FixedAgent

    scripts = ScriptedAbilities()
    for name in names:
        card = parse_card(card_db.lookup(name))
        scripts.add(name, *card.faces[0].abilities)
    board = make_board(card_db, scripts, players=3)
    for p in board.game.players:
        board.game.agents[p.id] = FixedAgent()
    board.game.active_player = PlayerId(0)
    return board


def _attack(board, plan) -> None:
    from harness import FixedAgent

    from mtgfish.rules.cr500_turn_structure.cr506_combat import declare_attackers

    board.game.agents[PlayerId(0)] = FixedAgent(attackers={o.id: d for o, d in plan})
    board.game.phase, board.game.step = Phase.COMBAT, Step.DECLARE_ATTACKERS
    declare_attackers(board.game)
    board.settle()


def test_meriadoc_one_trigger_for_each_player_attacked(card_db):
    board = _attack_board(card_db, ["Meriadoc Brandybuck", "Samwise Gamgee"])
    meriadoc = board.play("Meriadoc Brandybuck", 0)
    samwise = board.play("Samwise Gamgee", 0)
    _attack(board, [(meriadoc, PlayerId(1)), (samwise, PlayerId(2))])
    assert _from(board, meriadoc) == 2

    board = _attack_board(card_db, ["Meriadoc Brandybuck", "Samwise Gamgee"])
    meriadoc = board.play("Meriadoc Brandybuck", 0)
    samwise = board.play("Samwise Gamgee", 0)
    _attack(board, [(meriadoc, PlayerId(1)), (samwise, PlayerId(1))])
    assert _from(board, meriadoc) == 1


def test_meriadoc_a_planeswalker_attacked_is_not_a_player(card_db):
    from mtgfish.rules.cr500_turn_structure.cr506_combat import AttackPermanent

    board = _attack_board(card_db, ["Meriadoc Brandybuck", "Samwise Gamgee", "Jace Beleren"])
    meriadoc = board.play("Meriadoc Brandybuck", 0)
    samwise = board.play("Samwise Gamgee", 0)
    jace = board.play("Jace Beleren", 1)
    _attack(board, [(samwise, AttackPermanent(jace.id))])
    assert _from(board, meriadoc) == 0


def test_curse_of_predation_attacks_enchanted_player_only(card_db):
    for defender, expected in ((1, 1), (2, 0)):
        board = _attack_board(card_db, ["Curse of Predation"])
        curse = board.play("Curse of Predation", 2)
        curse.attached_player = PlayerId(1)
        bears = board.play("Grizzly Bears", 0)
        _attack(board, [(bears, PlayerId(defender))])
        assert _from(board, curse) == expected


def test_bristlebane_battler_while_it_has_a_counter(card_db):
    board, battler = _scripted(card_db, "Bristlebane Battler")
    board.game.move_object(board.hand("Grizzly Bears", 0), Zone.BATTLEFIELD)
    board.settle()
    assert _from(board, battler) == 0
    actions.add_counters(board.game, battler, "-1/-1", 1)
    board.game.move_object(board.hand("Grizzly Bears", 0), Zone.BATTLEFIELD)
    board.settle()
    assert _from(board, battler) == 1


def test_unstable_mutation_on_the_upkeep_of_enchanted_creatures_controller(card_db):
    board, mutation = _scripted(card_db, "Unstable Mutation")
    bears = board.play("Grizzly Bears", 1)
    actions.attach(board.game, mutation, bears)
    for active, expected in ((0, 0), (1, 1)):
        board.game.active_player = PlayerId(active)
        board.game.phase, board.game.step = Phase.BEGINNING, Step.UPKEEP
        _turn_based_actions(board.game, Step.UPKEEP, TurnOptions())
        board.settle()
        assert _from(board, mutation) == expected


def test_zurzoth_counts_an_opponents_first_draw_only_off_their_turn(card_db):
    board, zurzoth = _scripted(card_db, "Zurzoth, Chaos Rider")
    board.game.draw(PlayerId(1), 1)  # your turn
    board.settle()
    assert _from(board, zurzoth) == 1
    board.resolve_stack()
    board.game.draw(PlayerId(1), 1)  # their second card this turn
    board.settle()
    assert _from(board, zurzoth) == 0
    board.game.turn_history.clear()
    board.game.active_player = PlayerId(1)  # their own turn
    board.game.draw(PlayerId(1), 1)
    board.settle()
    assert _from(board, zurzoth) == 0


def test_glademuse_asks_about_the_casters_turn(card_db):
    from mtgfish.rules.cr600_spells_and_abilities.cr603_triggers import check_intervening_if
    from mtgfish.rules.kernel.events import Event, EventKind

    board, muse = _scripted(card_db, "Glademuse")
    trigger = next(a for a in parse_card(card_db.lookup("Glademuse")).faces[0].abilities if a.trigger).trigger
    theirs = Event(EventKind.CAST_SPELL, player=PlayerId(1))
    assert check_intervening_if(board.game, muse, trigger, theirs)
    assert not check_intervening_if(board.game, muse, trigger, Event(EventKind.CAST_SPELL, player=PlayerId(0)))
    board.game.active_player = PlayerId(1)
    assert not check_intervening_if(board.game, muse, trigger, theirs)


def test_regal_behemoth_needs_you_to_be_the_monarch(card_db):
    from mtgfish.rules.cr600_spells_and_abilities.cr603_triggers import condition_met
    from mtgfish.rules.kernel.events import Event, EventKind

    board, behemoth = _scripted(card_db, "Regal Behemoth")
    forest = board.play("Forest", 0)
    trigger = next(
        a for a in parse_card(card_db.lookup("Regal Behemoth")).faces[0].abilities if a.text.startswith("Whenever")
    ).trigger
    tapped = Event(EventKind.TAPPED_FOR_MANA, object_id=forest.id, player=PlayerId(0))
    board.game.player(PlayerId(0)).is_monarch = False
    assert not condition_met(board.game, behemoth, trigger, tapped)
    board.game.player(PlayerId(0)).is_monarch = True
    assert condition_met(board.game, behemoth, trigger, tapped)


def test_kingpin_counts_its_own_sacrifice_and_another_creatures(card_db):
    board, kingpin = _scripted(card_db, "Kingpin, Wilson Fisk")
    actions.sacrifice(board.game, board.play("Grizzly Bears", 1))  # an opponent's
    board.settle()
    assert _from(board, kingpin) == 0
    actions.sacrifice(board.game, kingpin)
    board.settle()
    assert len(board.game.stack) == 1


def _upkeep(board, player: int) -> None:
    game = board.game
    game.active_player = PlayerId(player)
    game.phase, game.step = Phase.BEGINNING, Step.UPKEEP
    _turn_based_actions(game, Step.UPKEEP, TurnOptions())
    board.settle()


def test_mind_whip_that_player_pays_or_takes_two(card_db):
    board, whip = _scripted(card_db, "Mind Whip")
    bears = board.play("Grizzly Bears", 1)
    actions.attach(board.game, whip, bears)
    life = board.game.player(PlayerId(1)).life
    _upkeep(board, 1)  # no lands: can't pay {3}
    board.resolve_stack()
    assert board.game.player(PlayerId(1)).life == life - 2
    assert board.game.objects[bears.id].tapped


def test_mind_whip_paid_from_that_players_lands(card_db):
    board, whip = _scripted(card_db, "Mind Whip")
    bears = board.play("Grizzly Bears", 1)
    lands = [board.play("Forest", 1) for _ in range(3)]
    mine = board.play("Forest", 0)
    actions.attach(board.game, whip, bears)
    life = board.game.player(PlayerId(1)).life
    _upkeep(board, 1)
    board.resolve_stack()
    assert board.game.player(PlayerId(1)).life == life
    assert all(board.game.objects[land.id].tapped for land in lands)
    assert not board.game.objects[mine.id].tapped


def test_akim_counts_the_turns_first_tokens_only(card_db):
    from mtgfish.rules.cr100_game_concepts.cr111_tokens import create_tokens
    from mtgfish.rules.cr600_spells_and_abilities.effects import TokenSpec
    from mtgfish.rules.kernel.enums import CardType

    board, akim = _scripted(card_db, "Akim, the Soaring Wind")
    treasure = TokenSpec(name="Treasure", types=CardType.ARTIFACT, subtypes=("Treasure",))
    create_tokens(board.game, treasure, PlayerId(1), 2)  # an opponent's
    board.settle()
    assert _from(board, akim) == 0
    create_tokens(board.game, treasure, PlayerId(0), 2)
    board.settle()
    assert _from(board, akim) == 1
    board.resolve_stack()  # its Bird is not the first
    assert not board.game.stack
    create_tokens(board.game, treasure, PlayerId(0), 1)
    board.settle()
    assert _from(board, akim) == 0


def test_wiretapping_takes_your_draw_steps_first_card(card_db):
    board, tapping = _scripted(card_db, "Wiretapping")
    _draw_step(board, 1)  # an opponent's
    assert _from(board, tapping) == 0
    board.game.turn_history.clear()
    _draw_step(board, 0)
    assert _from(board, tapping) == 1
    board.resolve_stack()  # the card it draws is the second
    assert not board.game.stack


def _tokens(board):
    return [o for o in board.game.objects.values() if o.zone is Zone.BATTLEFIELD and o.is_token]


def test_seraphic_greatsword_angel_attacking_that_player(card_db):
    board = _attack_board(card_db, ["Seraphic Greatsword"])
    sword = board.play("Seraphic Greatsword", 0)
    bears = board.play("Grizzly Bears", 0)
    actions.attach(board.game, sword, bears)
    board.game.player(PlayerId(2)).life = 50
    _attack(board, [(bears, PlayerId(2))])
    assert _from(board, sword) == 1
    board.resolve_stack()
    (angel,) = _tokens(board)
    assert angel.tapped and board.game.combat.attacking[angel.id] == 2

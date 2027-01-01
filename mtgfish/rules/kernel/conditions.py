"""Evaluating Conditions (the boolean structures from ``query.py``).

Used by intervening-if clauses (CR 603.4), by "if"/"unless" inside effects, and
by "as long as" in static abilities. One evaluator for all three, because they
are the same question asked at different moments.

``UNPARSED`` evaluates to False. An ability guarded by a condition we could not
read must not fire - reading an unknown condition as "true" would let a card do
something it should not, which is exactly the failure mode this project is
built to avoid.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .enums import Phase, Zone
from .ids import NO_OBJECT, NO_PLAYER, ObjectId, PlayerId
from .query import Condition, ConditionKind

if TYPE_CHECKING:
    from .game import Game


def _attacking_the_most_life(game, source) -> bool:
    """CR 702.105a: the creature attacks a player, and no player still in the
    game has more life than that one (a tie for the most counts)."""
    combat = getattr(game, "combat", None)
    if combat is None or source not in combat.attacking:
        return False
    if combat.attacking_permanent.get(source, NO_OBJECT) != NO_OBJECT:
        return False  # attacking a planeswalker or a battle
    defender = combat.attacking[source]
    living = [p.life for p in game.players if not p.has_lost]
    return bool(living) and game.player(defender).life >= max(living)


def _remembered_matches(game, condition, remembered, controller, source=NO_OBJECT) -> bool:
    """Whether the object the resolution last acted on fits the description.

    Uses last-known information deliberately: "when this dies, if it was a
    creature" asks about the object as it was, and by the time the ability
    resolves it is in a graveyard and no longer a creature at all.
    """
    from .matching import matches

    if not remembered or condition.filter is None:
        return False
    for object_id in remembered:
        obj = game.objects.get(object_id)
        if obj is None:
            continue
        if matches(
            game,
            obj,
            condition.filter,
            source=source,
            controller=controller,
            allow_stale=True,
        ):
            return True
    return False


def _players_asked(game, condition, default, controller, source, event):
    """The players a condition is about: by relation to its controller, or
    the one the event names ("if that player ...", CR 603.4)."""
    from .matching import resolve_players
    from .query import PlayerScope

    spec = condition.players or default
    named = _event_player(game, spec.scope, source, event)
    if named is not None:
        return [] if named == NO_PLAYER else [named]
    if spec.scope is PlayerScope.DEFENDING_PLAYER:
        return []
    return resolve_players(game, spec, controller=controller)


def _event_player(game, scope, source, event):
    """The player this event names for a scope; None for any other scope."""
    from .events import EventKind
    from .query import PlayerScope

    if scope is PlayerScope.TRIGGER_PLAYER:
        return event.player if event is not None else NO_PLAYER
    if scope is PlayerScope.TRIGGER_SOURCE_CONTROLLER:
        return getattr(event, "source_controller", NO_PLAYER) if event is not None else NO_PLAYER
    if scope is PlayerScope.TRIGGER_OBJECT_CONTROLLER:
        obj = game.objects.get(event.object_id) if event is not None else None
        return obj.controller if obj is not None else NO_PLAYER
    if scope in (PlayerScope.ATTACKED_PLAYER, PlayerScope.DEFENDING_PLAYER):
        # CR 508.5: the player it attacked, though it may have left combat.
        if event is not None and event.kind is EventKind.ATTACKS:
            return event.amount
        if scope is PlayerScope.DEFENDING_PLAYER and game.combat is not None:
            left = getattr(game.combat, "left_attacking", {})
            return game.combat.attacking.get(source, left.get(source, (NO_PLAYER,))[0])
        return NO_PLAYER
    return None


def _happened_this_turn(game, condition, controller, source=NO_OBJECT, event=None) -> bool:
    """How much of something happened this turn, against a constraint.

    ``counter_type`` selects between "how many times" and "how much" - three
    spells cast is a count, seven damage dealt is an amount, and the same
    event kind can be asked either way.
    """
    from .matching import resolve_players
    from .query import YOU
    from .values import evaluate

    players = _players_asked(game, condition, YOU, controller, source, event)
    if not players:
        return False

    counting = condition.counter_type == "count"
    expected = (
        evaluate(game, condition.constraint.value, controller=controller)
        if condition.constraint is not None
        else 0
    )

    def satisfied(total: int) -> bool:
        if condition.constraint is None:
            return total > 0
        return condition.constraint.comparison.holds(total, expected)

    def tally(player) -> int:
        total = 0
        for event_kind in condition.event_kinds:
            key = (
                (int(event_kind), int(player), "count")
                if counting
                else (int(event_kind), int(player))
            )
            total += game.turn_history.get(key, 0)
        return total

    # "An opponent lost 2 or more life this turn" is about one opponent: two
    # opponents losing one life each is not it. Summing them answered a
    # different question.
    if _existential(condition.players):
        return any(satisfied(tally(p)) for p in players)
    from .query import PlayerScope

    if condition.players is not None and condition.players.scope in (
        PlayerScope.EACH_OPPONENT, PlayerScope.EACH_PLAYER
    ):
        return all(satisfied(tally(p)) for p in players)
    return satisfied(sum(tally(p) for p in players))


def _existential(players) -> bool:
    """Whether a player phrase in a condition means "some one of them".

    CR 102.3: "an opponent" is any one opponent. The EACH_ scopes are "each"
    and every player named must satisfy the condition.
    """
    from .query import PlayerScope

    return players is not None and players.scope is PlayerScope.OPPONENT


def _trigger_object_matches(game, condition, event, source, controller) -> bool:
    """Whether the object a trigger event was about fits the description.

    CR 603.10a / 608.2h: for an event that looks back in time - a creature
    dying, a permanent leaving - the object is asked about as it last existed
    before the event, which the event carries as its first datum. Otherwise
    the object named by the event is asked about as it is now.
    """
    from .matching import matches

    if condition.filter is None:
        return False
    obj = _object_of_event(game, event)
    if obj is None:
        return False
    return matches(
        game, obj, condition.filter, source=source, controller=controller,
        allow_stale=True,
    )


def _object_of_event(game, event):
    """The object an event is about, as it last existed for one that looks
    back in time (CR 603.10a)."""
    if event is None:
        return None
    obj = None
    if event.looks_back_in_time and event.data:
        obj = game.objects.get(event.data[0])
    return obj if obj is not None else game.objects.get(event.object_id)


def _cast_object(game, condition, source, event):
    """Whose casting a condition asks about (CR 400.7d): the ability's source
    ("if this spell was kicked"), or the object the trigger was about when
    the filter says so ("whenever a player casts a spell, if no mana was
    spent to cast it")."""
    if condition.filter is not None and condition.filter.remembered:
        return _object_of_event(game, event)
    return game.objects.get(source)


def _compare_counts(game, condition, controller, source=NO_OBJECT, event=None) -> bool:
    """One player's count of something against a value, player by player.

    ``players`` says whose permanents to count and ``constraint`` what to
    measure them against. Each named player is asked separately and one
    satisfied player is enough, because "an opponent controls more lands than
    you" is about some single opponent - summing them all would make it true
    in almost every four-player game.
    """
    from dataclasses import replace

    from .matching import find, resolve_players
    from .query import ControllerRelation, PlayerFilter, PlayerScope
    from .values import evaluate

    if condition.filter is None or condition.constraint is None:
        return False

    players = _players_asked(
        game, condition, PlayerFilter(PlayerScope.OPPONENT), controller, source, event
    )
    target = evaluate(game, condition.constraint.value, controller=controller)

    results = []
    for player in players:
        if game.player(player).has_lost:
            continue
        spec = replace(
            condition.filter,
            controller=ControllerRelation.SPECIFIC,
            controller_specific=player,
        )
        count = len(find(game, spec, controller=controller))
        results.append(condition.constraint.comparison.holds(count, target))
    if not results:
        return False
    # "Each opponent controls ..." holds only if every one does; any other
    # scope names one player, or means "some one of them".
    if condition.players is not None and condition.players.scope in (
        PlayerScope.EACH_OPPONENT, PlayerScope.EACH_PLAYER
    ):
        return all(results)
    return any(results)


def holds(
    game: Game,
    condition: Condition,
    *,
    source: ObjectId = NO_OBJECT,
    controller: PlayerId = NO_PLAYER,
    remembered: tuple[ObjectId, ...] = (),
    event=None,
) -> bool:
    """Whether a condition is currently true.

    ``remembered`` is what the resolution last acted on, and it is here
    because some conditions are about *that* rather than about the board: "if
    it's blue", "if it was a creature". Nothing in the game state knows what
    "it" refers to, so the caller with a resolution has to say.
    """
    kind = condition.kind

    if kind is ConditionKind.REMEMBERED_MATCHES:
        return _remembered_matches(game, condition, remembered, controller, source)
    if kind is ConditionKind.TRIGGER_OBJECT_MATCHES:
        return _trigger_object_matches(game, condition, event, source, controller)
    if kind is ConditionKind.AFFECTED_MATCHES:
        # The caller passes the guarded effect's objects as ``remembered``;
        # see ``resolve._condition_holds``.
        return _remembered_matches(game, condition, remembered, controller, source)
    if kind is ConditionKind.VALUE_COMPARE:
        if condition.value is None or condition.constraint is None:
            return False
        from .values import evaluate

        actual = evaluate(game, condition.value, source=source, controller=controller)
        expected = evaluate(
            game, condition.constraint.value, source=source, controller=controller
        )
        return condition.constraint.comparison.holds(actual, expected)

    if kind is ConditionKind.ALWAYS:
        return True
    if kind is ConditionKind.WAS_CAST:
        obj = _cast_object(game, condition, source, event)
        return bool(obj is not None and getattr(obj, "was_cast", False))
    if kind is ConditionKind.CAST_FROM:
        obj = _cast_object(game, condition, source, event)
        zone = None if obj is None else obj.cast_from
        return zone is not None and zone.name.lower() == condition.keyword

    if kind is ConditionKind.COMPARE_COUNTS:
        return _compare_counts(game, condition, controller, source, event)

    if kind is ConditionKind.EVENT_THIS_TURN:
        return _happened_this_turn(game, condition, controller, source, event)

    if kind is ConditionKind.PLAYER_COUNT:
        from .matching import resolve_players
        from .query import YOU
        from .values import evaluate

        players = resolve_players(
            game, condition.players or YOU, controller=controller
        )
        # A player who has left the game is not an opponent any more, which
        # matters in exactly the four-player setting this simulates.
        living = [p for p in players if game.player(p).is_active_in_game]
        if condition.constraint is None:
            return bool(living)
        return condition.constraint.comparison.holds(
            len(living),
            evaluate(game, condition.constraint.value, controller=controller),
        )

    if kind is ConditionKind.AT_MAX_SPEED:
        # CR 702.178a. The controller is the player whose speed is asked
        # about - a "Max speed" ability on your permanent reads your speed,
        # not the active player's.
        if controller == NO_PLAYER:
            return False
        return game.player(controller).at_max_speed
    if kind is ConditionKind.NEVER or kind is ConditionKind.UNPARSED:
        return False

    # The context travels into the operands: "if it's a creature and you
    # control a Forest" asks its first half about the same "it". Dropped, an
    # operand about a remembered or triggering object was always false.
    context = dict(
        source=source, controller=controller, remembered=remembered, event=event
    )
    if kind is ConditionKind.AND:
        return all(holds(game, c, **context) for c in condition.operands)
    if kind is ConditionKind.OR:
        return any(holds(game, c, **context) for c in condition.operands)
    if kind is ConditionKind.NOT:
        return not any(holds(game, c, **context) for c in condition.operands)

    if kind in (ConditionKind.OBJECT_COUNT, ConditionKind.CONTROLS_MATCHING):
        if condition.filter is None or condition.constraint is None:
            return False
        from .matching import find
        from .values import evaluate

        count = len(find(game, condition.filter, source=source, controller=controller))
        expected = evaluate(game, condition.constraint.value, source=source, controller=controller)
        return condition.constraint.comparison.holds(count, expected)

    if kind in (ConditionKind.LIFE, ConditionKind.CARDS_IN_HAND):
        if condition.constraint is None:
            return False
        from .matching import resolve_players
        from .query import YOU
        from .values import evaluate

        players = _players_asked(game, condition, YOU, controller, source, event)
        if not players:
            return False
        expected = evaluate(game, condition.constraint.value, source=source, controller=controller)
        results = []
        for player_id in players:
            player = game.player(player_id)
            if player.has_lost:
                continue
            actual = player.life if kind is ConditionKind.LIFE else player.hand_size
            results.append(condition.constraint.comparison.holds(actual, expected))
        if not results:
            return False
        # "An opponent has 10 or less life" is about some one opponent;
        # "each opponent has ..." about all of them. Requiring every opponent
        # made the indefinite form false in any game with two opponents at
        # different life totals - which is most four-player games.
        return any(results) if _existential(condition.players) else all(results)

    if kind is ConditionKind.IS_YOUR_TURN:
        if condition.players is not None:
            return game.active_player in _players_asked(game, condition, None, controller, source, event)
        return game.active_player == controller

    if kind is ConditionKind.COUNTER_COUNT:
        if condition.constraint is None:
            return False
        from .values import evaluate

        subject_id = _subject(game, condition, source)
        subject = game.objects.get(subject_id)
        if subject is None:
            return False
        expected = evaluate(game, condition.constraint.value, source=source, controller=controller)
        actual = subject.counter_count(condition.counter_type)
        return condition.constraint.comparison.holds(actual, expected)

    if kind is ConditionKind.CLASS_LEVEL:
        # CR 716.2d: a permanent with no level is treated as level 1, so this
        # answers for any permanent, Class or not.
        if condition.constraint is None:
            return False
        from ..cr300_card_types.cr300_card_types import class_level
        from .values import evaluate

        subject = _subject(game, condition, source)
        if subject == NO_OBJECT:
            return False
        expected = evaluate(game, condition.constraint.value, source=source, controller=controller)
        return condition.constraint.comparison.holds(class_level(game, subject), expected)

    if kind is ConditionKind.IS_SOLVED:
        from ..cr300_card_types.cr300_card_types import is_solved

        subject = _subject(game, condition, source)
        return subject != NO_OBJECT and is_solved(game, subject)

    if kind is ConditionKind.COST_PAID_MATCHES:
        from .matching import matches
        from .values import _paid_as_it_was

        asking = game.objects.get(source)
        for object_id in getattr(asking, "cost_paid_objects", ()):
            paid, chars = game.objects.get(object_id), _paid_as_it_was(game, object_id)
            if paid is not None and chars is not None and matches(
                game, paid, condition.filter, source=source, controller=controller,
                override=chars, allow_stale=True,
            ):  # fmt: skip
                return True
        return False

    if kind is ConditionKind.IS_PREPARED:
        from ..cr700_additional_rules.cr722_preparation import is_prepared

        subject = _subject(game, condition, source)
        return subject != NO_OBJECT and is_prepared(game, subject)

    if kind is ConditionKind.WORD_WAS_CHOSEN:
        return False  # the TypeScript engine's: this one records no anchor word

    if kind is ConditionKind.MANA_WAS_SPENT:
        return False  # the TypeScript engine's: this one keeps no record of which mana was spent
    if kind is ConditionKind.NO_MANA_SPENT:
        # Asked of the spell that triggered this, which the engine records as
        # it is cast. A spell cast for free spent nothing; so did one whose
        # cost worked out to zero.
        spell = _cast_object(game, condition, source, event)
        if spell is None:
            return False
        return not spell.mana_spent

    if kind is ConditionKind.IS_PAIRED:
        from ..cr700_additional_rules.cr702_soulbond import is_still_paired

        obj = game.objects.get(source)
        return obj is not None and is_still_paired(game, obj)

    if kind is ConditionKind.IS_SADDLED:
        obj = game.objects.get(source)
        return bool(
            obj is not None
            and obj.zone is Zone.BATTLEFIELD
            and obj.saddled_turn == game.turn
            and obj.saddled_turn
        )

    if kind is ConditionKind.ATTACKING_PLAYER_WITH_MOST_LIFE:
        # The attacking creature: the attack event's object ("whenever
        # equipped creature attacks the player with the most life"), else
        # the source (dethrone).
        from .events import EventKind

        attacker = event.object_id if event is not None and event.kind is EventKind.ATTACKS else source
        return _attacking_the_most_life(game, attacker)

    if kind is ConditionKind.EVENT_PLAYERS_TURN:
        return event is not None and int(event.player) >= 0 and int(event.player) == int(game.active_player)

    if kind is ConditionKind.FIRST_DRAW_IN_OWN_DRAW_STEP:
        # CR 504.1: in the drawing player's own draw step, the card that
        # takes their draws this turn one past the count as the step began.
        from .enums import Step
        from .events import EventKind
        from .game import draw_step_start_key

        if event is None or event.kind is not EventKind.DREW_CARD:
            return False
        who = int(event.player)
        if game.step is not Step.DRAW or int(game.active_player) != who:
            return False
        start = game.turn_history.get(draw_step_start_key(who))
        drawn = game.turn_history.get((int(EventKind.DREW_CARD), who, "count"), 0)
        return start is not None and drawn == start + 1

    if kind is ConditionKind.YOU_HAVE_MOST_LIFE:
        # No player still in the game has more life than you (a tie counts).
        living = [p.life for p in game.players if not p.has_lost]
        return bool(living) and game.player(controller).life >= max(living)

    if kind is ConditionKind.IS_HARNESSED:
        obj = game.objects.get(source)
        return bool(obj is not None and obj.harnessed and obj.zone is Zone.BATTLEFIELD)

    if kind is ConditionKind.CAN_BE_DONE:
        return True  # the TypeScript engine asks the instruction (resolve.ts ``couldBeDone``)

    if kind is ConditionKind.SPELL_MANA_EXCEEDS_POWER_OR_TOUGHNESS:
        # CR 702.191a. The spell is the trigger event's object; one that has
        # left the stack since is asked as it last was (CR 608.2h).
        if event is None:
            return False
        obj = game.objects.get(source)
        spell = game.objects.get(event.object_id)
        if obj is None or spell is None or obj.zone is not Zone.BATTLEFIELD:
            return False
        chars = game.characteristics(obj)
        if not chars.is_creature:
            return False
        spent = spell.mana_spent
        return spent > (chars.power or 0) or spent > (chars.toughness or 0)

    if kind is ConditionKind.IS_RENOWNED:
        obj = game.objects.get(source)
        return bool(obj is not None and obj.renowned and obj.zone is Zone.BATTLEFIELD)

    if kind is ConditionKind.WON_THE_CLASH:
        return controller != NO_PLAYER and game.clash_winner == controller

    if kind is ConditionKind.HAS_CITYS_BLESSING:
        return controller != NO_PLAYER and game.player(controller).has_city_blessing
    if kind is ConditionKind.IS_MONARCH:
        return controller != NO_PLAYER and game.player(controller).is_monarch
    if kind is ConditionKind.HAS_ENDURING_STORY:
        return controller != NO_PLAYER and game.player(controller).has_enduring_story

    if kind is ConditionKind.COMPLETED_DUNGEON:
        # CR 309.7: completing is recorded as the dungeon leaves the game, so
        # this reads the record rather than anything still in a zone.
        if controller == NO_PLAYER:
            return False
        completed = game.player(controller).completed_dungeons
        if not condition.keyword:
            return bool(completed)
        wanted = condition.keyword.lower()
        return any(name.lower() == wanted for name in completed)

    if kind is ConditionKind.HAS_INITIATIVE:
        return controller != NO_PLAYER and game.player(controller).has_initiative

    if kind is ConditionKind.RING_TEMPTED_TIMES:
        if condition.constraint is None or controller == NO_PLAYER:
            return False
        from .values import evaluate

        expected = evaluate(game, condition.constraint.value, source=source, controller=controller)
        count = game.player(controller).ring_tempted_count
        return condition.constraint.comparison.holds(count, expected)

    if kind is ConditionKind.FIRST_RESOLUTION_OF_NAME:
        spell = game.objects.get(source)
        if spell is None:
            return False
        name = game.characteristics(spell).name.lower()
        return not game.spell_resolutions.get((int(controller), name), 0)

    if kind is ConditionKind.ALTERNATIVE_COST_PAID:
        # Asked of the spell, or of the permanent it became, which carries the
        # record over (CR 608.3).
        obj = _cast_object(game, condition, source, event)
        if obj is None or not obj.alternative_cost_paid:
            return False
        return not condition.keyword or (
            obj.alternative_cost_paid.lower() == condition.keyword.lower()
        )

    if kind is ConditionKind.WAS_KICKED:
        # CR 702.33b: kicked means the optional additional cost was chosen at
        # announcement (CR 601.2b), which the spell records as it is cast.
        spell = _cast_object(game, condition, source, event)
        if spell is None or not spell.additional_costs_paid:
            return False
        if not condition.keyword:
            return True
        # CR 702.33e, 702.175b: a rider is linked to its own keyword's cost
        # (CR 607), so "if its offspring cost was paid" asks about offspring
        # and a kicker payment does not answer it.
        from ..cr700_additional_rules.cr702_paid_costs import paid_additional_keywords

        return condition.keyword.lower() in paid_additional_keywords(game, spell)

    if kind is ConditionKind.COMBAT_DAMAGE_DEALT_BY:
        # CR 702.173a: what the source was as it dealt the damage.
        from ..cr700_additional_rules.cr702_cost_keyword_rules import combat_damage_dealt_by

        return controller != NO_PLAYER and combat_damage_dealt_by(game, condition, controller)

    if kind is ConditionKind.COMBAT_DAMAGE_BY_SHARED_CREATURE_TYPE:
        # CR 702.76a: a source that had any of this spell's creature types.
        from ..cr700_additional_rules.cr702_cost_keyword_rules import (
            combat_damage_by_shared_type,
        )

        return controller != NO_PLAYER and combat_damage_by_shared_type(
            game, source, controller
        )

    if kind is ConditionKind.IS_STEP:
        # CR 307.5 and friends: "activate only during your upkeep". Both halves
        # matter - the right step, and the right player's turn - because an
        # upkeep-only ability is not activatable during an opponent's upkeep
        # unless the card says so.
        if condition.constraint is None:
            return False
        from .values import evaluate

        expected = evaluate(game, condition.constraint.value, source=source, controller=controller)
        if not condition.constraint.comparison.holds(int(game.step), expected):
            return False
        if condition.players is not None:
            from .matching import resolve_players

            allowed = resolve_players(game, condition.players, controller=controller)
            return game.active_player in allowed
        return True

    if kind is ConditionKind.IS_MAIN_PHASE:
        return game.phase in (Phase.PRECOMBAT_MAIN, Phase.POSTCOMBAT_MAIN)

    return False


def _subject(game: Game, condition: Condition, source: ObjectId) -> ObjectId:
    """Which object a designation condition is asking about.

    Almost always the source itself - "this Class", "this Case" - so a filter
    that is anything other than a specific object resolves to the source rather
    than guessing.
    """
    if condition.filter is not None and condition.filter.specific:
        return condition.filter.specific[0]
    return source

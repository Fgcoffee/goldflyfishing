"""Triggered abilities (CR 603).

A triggered ability does not go on the stack when it triggers. It triggers, is
noted, and then goes on the stack the next time a player would receive priority
(CR 603.3b) - which is why a creature can die, its dies-trigger can be noted,
and the trigger still resolves even though the creature is long gone.

The intervening-if clause (CR 603.4) is the fiddliest part: a condition written
before the effect is checked *twice*, once when the ability would trigger and
again as it resolves. It is not the same as an "if" inside the effect, which is
checked only on resolution.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Iterator, NamedTuple

from ..kernel.enums import Zone
from ..kernel.events import Event, EventKind
from ..kernel.gameobject import GameObject
from ..kernel.ids import NO_OBJECT, NO_PLAYER, ObjectId, PlayerId
from .abilities import Ability, AbilityKind, TriggerCondition

if TYPE_CHECKING:
    from ..kernel.game import Game


class PendingTrigger(NamedTuple):
    """An ability that has triggered and is waiting for the stack (CR 603.3).

    ``controller`` is captured *here*, when the ability triggers, and not read
    off the source when the ability finally goes on the stack. CR 603.3d puts
    the ability under the player who controlled its source at the moment it
    triggered, and by the time it reaches the stack that source may be gone -
    a token that ceased to exist, or a permanent owned by a player who has
    since left the game (CR 800.4a).

    Looking the controller up late gave those abilities no controller at all.
    An ability controlled by nobody then created tokens owned by nobody, and
    the first one of those to leave the battlefield took the whole game down
    with "GRAVEYARD is player-owned; a player is required" - a crash a long
    way from the trigger that caused it.
    """

    source: ObjectId
    ability: Ability
    event: Event
    controller: PlayerId
    #: ``Game.event_batch`` when it triggered - which "one or more" ability
    #: triggers a later event of the same batch folds into (CR 603.2c).
    batch: int = -1


#: Zones scanned for triggered abilities. The library is deliberately excluded:
#: no printed triggered ability functions from a library, and scanning four
#: 99-card libraries on every event would dominate the profile.
_WATCHED_SHARED_ZONES = (Zone.BATTLEFIELD, Zone.COMMAND, Zone.STACK, Zone.EXILE)
_WATCHED_PLAYER_ZONES = (Zone.GRAVEYARD, Zone.HAND)


def collect_triggers(game: Game, event: Event) -> None:
    """Note every ability that triggers on ``event`` (CR 603.2).

    Triggers are appended to ``game.pending_triggers`` in APNAP order
    (CR 101.4, 603.3b), which is the order their controllers put them on the
    stack.
    """
    # A loop shortcut applies many cycles at once. Every trigger that fires
    # once per cycle is already part of that cycle and already in what is
    # being scaled, so letting it see the lump sum would count it again.
    if game.suppress_triggers:
        return

    found: list[tuple[GameObject, Ability]] = []

    _collect_delayed(game, event, found)

    for object_id, ability in _watchers(game).get(event.kind, ()):
        obj = game.objects.get(object_id)
        if obj is None or obj.phased_out:
            continue
        if obj.zone not in ability.trigger.functions_in and not _cast_trigger_on_the_stack(
            obj, ability.trigger
        ):
            continue
        if not _has_the_ability_now(game, obj, ability):
            continue
        if not condition_met(game, obj, ability.trigger, event):
            continue
        found.append((obj, ability))

    if event.looks_back_in_time:
        _collect_departed_token(game, event, found)
        _collect_departed_card(game, event, found)
        _collect_departed_together(game, event, found)

    if not found:
        return

    # APNAP: the active player's triggers go on the stack first, so they
    # resolve last (CR 603.3b).
    order = {player: index for index, player in enumerate(game.apnap_order())}
    found.sort(key=lambda pair: (order.get(pair[0].controller, 99), pair[0].timestamp))

    for obj, ability in found:
        trigger = ability.trigger
        if (
            trigger is not None
            and (trigger.batched or _damaged_at_once(trigger, event))
            and _fold_into_batch(game, obj, ability, event)
        ):
            continue
        if trigger is not None and trigger.once_each_turn:
            # "This ability triggers only once each turn" (CR 603.2): the
            # object's second trigger this turn does not happen.
            key = (obj.id, ability)
            if key in game.triggered_once_this_turn:
                continue
            game.triggered_once_this_turn.add(key)
        source, controller = _source_for(game, obj, ability, event)
        noted = event
        if trigger is not None and trigger.batched:
            # "That many" counts the batch: one object for an object event,
            # the counters of a counter event (CR 603.2c).
            noted = event.with_amount(max(1, event.amount))
        # The controller is read now, while the source is still here to ask.
        pending = PendingTrigger(source, ability, noted, controller, game.event_batch)
        game.pending_triggers.append(pending)
        # CR 603.2c: "whenever a +1/+1 counter is put on" - one placement of
        # three counters holds three occurrences, and each triggers.
        if (
            trigger is not None
            and trigger.each_counter
            and not trigger.once_each_turn
            and event.amount > 1
        ):
            for _ in range(event.amount - 1):
                game.pending_triggers.append(pending)
        # CR 603.2b: something may say this ability triggers an extra time.
        # Both instances are separate triggers - they go on the stack
        # independently and can be responded to between them.
        for _ in range(_extra_triggers(game, obj, event)):
            game.pending_triggers.append(pending)


def _source_for(
    game: Game, obj: GameObject, ability: Ability, event: Event
) -> tuple[ObjectId, PlayerId]:
    """The source and controller a noted trigger goes on the stack with.

    CR 400.7e: an ability that triggered on its source leaving the battlefield
    can find the object the source became in a public zone. A printed one is
    found through that object already; one the permanent was granted is found
    through the permanent as it left, and takes the new object as its source - so "return it" and "if it had no counters on it" mean
    what they mean for a printed one. CR 603.3a: the controller is still the
    one it had as it left.
    """
    if obj.is_live or not event.data or event.data[0] != obj.id:
        return obj.id, obj.controller
    became = game.objects.get(obj.superseded_by)
    if (
        became is None
        or became.id != event.object_id
        or not became.is_live
        or became.zone in (Zone.HAND, Zone.LIBRARY)
        # Only an ability that also works where the card went, as a printed
        # one is then found there. One that works on the battlefield alone
        # (modular's "its counters") reads the permanent as it left.
        or ability.trigger is None
        or became.zone not in ability.trigger.functions_in
    ):
        return obj.id, obj.controller
    return became.id, obj.controller


def _cast_trigger_on_the_stack(obj: GameObject, trigger) -> bool:
    """CR 113.6k: "when you cast this spell" can't trigger from the
    battlefield - the object is a spell when it is cast - so it functions on
    the stack, whatever zones the ability otherwise works in - also as one
    half of "when you cast or cycle this" (TS `castAlternativeOnTheStack`)."""
    if any(_cast_trigger_on_the_stack(obj, alternative) for alternative in trigger.alternatives):
        return True
    return (
        obj.zone is Zone.STACK
        and EventKind.CAST_SPELL in trigger.event_kinds
        and trigger.subject is not None
        and trigger.subject.source_only
    )


_DAMAGE = frozenset({EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT})


def _damaged_at_once(trigger, event: Event) -> bool:
    """"Whenever this creature is dealt damage" (CR 603.2c): damage dealt to
    it at the same time by several sources is one event. One naming who deals
    it triggers for each (CR 120.9)."""
    return event.kind in _DAMAGE and all(part.source is None for part in (trigger, *trigger.alternatives))


def _fold_into_batch(game: Game, obj: GameObject, ability: Ability, event: Event) -> bool:
    """CR 603.2c: "whenever one or more creatures die" triggers once for
    everything that happened at the same time.

    If this ability of this object already triggered on an earlier event of
    the same batch, that one pending trigger stands for both: its event's
    amount grows by this event's share, which is what "that many" reads, and
    no second trigger is made.
    """
    folded = False
    each = not ability.trigger.batched  # one for each thing dealt damage
    # Every copy, so an ability that triggers an additional time (CR 603.2d)
    # sees the same batch in each instance.
    for index, pending in enumerate(game.pending_triggers):
        if each and (
            pending.event.object_id != event.object_id
            or pending.event.player != event.player
            or pending.event.kind not in _DAMAGE
        ):
            continue
        if (
            pending.batch == game.event_batch
            and pending.source == obj.id
            and pending.ability == ability
            # "Deal combat damage to *a player*" is about each player dealt
            # damage, and "an opponent discards one or more cards" about
            # each opponent: two players at once are two occurrences.
            and (
                pending.event.player == event.player
                or not (ability.trigger.to_player or ability.trigger.players)
                # "One or more opponents": all of them together.
                or (ability.trigger.players is not None and ability.trigger.players.most == 0)
            )
        ):
            if event.kind is EventKind.ATTACKS and ability.trigger.attacked in (3, 6):
                # "One or more creatures attack a player": one trigger for
                # each player attacked, its amount that player ("that
                # player", ATTACKED_PLAYER). Another player's attackers are
                # another batch.
                if pending.event.amount == event.amount:
                    folded = True
                continue
            grown = pending.event.with_amount(
                pending.event.amount + max(1, event.amount)
            )
            game.pending_triggers[index] = pending._replace(event=grown)
            folded = True
    return folded


def _collect_departed_token(
    game: Game, event: Event, found: list[tuple[GameObject, Ability]]
) -> None:
    """A token's own "when this dies" (CR 603.10a).

    A card that dies arrives in a graveyard, where the index finds the new
    object and looks back at the old one. A token never arrives anywhere
    (CR 111.7): it is in no zone the index covers, so its own leaves-the-
    battlefield abilities were never looked for - Kiki-Jiki's copies, populated
    tokens and clone tokens of anything with a death trigger all died silently.
    """
    from ..kernel.gameobject import ObjectKind

    token = game.objects.get(event.object_id)
    if token is None or token.kind is not ObjectKind.TOKEN or token.phased_out:
        return
    if any(obj.id == token.id for obj, _ in found):
        return
    for ability in _last_known_abilities(game, token):
        if ability.kind is not AbilityKind.TRIGGERED or ability.unparsed:
            continue
        trigger = ability.trigger
        if trigger is None or event.kind not in _kinds_watched(trigger):
            continue
        if condition_met(game, token, trigger, event):
            found.append((token, ability))


def _collect_departed_card(
    game: Game, event: Event, found: list[tuple[GameObject, Ability]]
) -> None:
    """A card's own leaves-the-battlefield abilities (CR 603.10a, 603.6c).

    CR 603.10a: the game "looks back in time" for these, using the existence
    of the abilities immediately before the event. A card that leaves is a new
    object in its new zone (CR 400.7), and that object's abilities function
    only where they say - a "when this dies" ability works on the battlefield,
    so the graveyard card never answered for it and every such ability in the
    format did nothing. The pre-move object is kept as last-known information
    and still reads the zone it left, so it is asked instead.

    Only the departed object's *own* abilities are looked for here: every
    other permanent is still on the battlefield and the index already has it.
    An ability that also functions where the card went has been found through
    the new object already, and is not counted twice.
    """
    if not event.data:
        return
    departed = game.objects.get(event.data[0])
    if departed is None or departed.id == event.object_id:
        return  # A token is its own record (CR 111.7); see above.
    if departed.zone is not Zone.BATTLEFIELD or departed.phased_out:
        return
    # CR 708.2: a face-down permanent has no abilities of its own to trigger.
    if departed.face_down:
        return
    for ability in _last_known_abilities(game, departed):
        if ability.kind is not AbilityKind.TRIGGERED or ability.unparsed:
            continue
        trigger = ability.trigger
        if trigger is None or event.kind not in _kinds_watched(trigger):
            continue
        if Zone.BATTLEFIELD not in trigger.functions_in:
            continue
        if any(
            obj.id == event.object_id and other == ability for obj, other in found
        ):
            continue
        if condition_met(game, departed, trigger, event):
            found.append((departed, ability))


def _collect_departed_together(
    game: Game, event: Event, found: list[tuple[GameObject, Ability]]
) -> None:
    """Permanents that left at the same time as this one (CR 603.10a).

    A destroy-all or a round of state-based actions moves its permanents one
    after another, though they leave together. Looking back, each of them
    sees the others still on the battlefield - so a Blood Artist destroyed
    with four other creatures triggers for all five. The ones already moved
    are gone from the index, and are asked through their last-known
    abilities instead.
    """
    if game.departed_batch != game.event_batch:
        return
    own = event.data[0] if event.data else event.object_id
    for departed_id in game.departed_in_batch:
        if departed_id == own:
            continue
        departed = game.objects.get(departed_id)
        if departed is None or departed.phased_out or departed.face_down:
            continue
        if any(obj.id == departed_id for obj, _ in found):
            continue
        for ability in _last_known_abilities(game, departed):
            if ability.kind is not AbilityKind.TRIGGERED or ability.unparsed:
                continue
            trigger = ability.trigger
            if trigger is None or event.kind not in _kinds_watched(trigger):
                continue
            if Zone.BATTLEFIELD not in trigger.functions_in:
                continue
            # Already found through the object it became, where the ability
            # also works.
            if any(obj.id == departed.superseded_by and other == ability for obj, other in found):
                continue
            if condition_met(game, departed, trigger, event):
                found.append((departed, ability))


def _extra_triggers(game: Game, obj: GameObject, event: Event) -> int:
    """How many additional times this object's abilities trigger (CR 603.2b).

    Read from static abilities on the battlefield rather than registered,
    because the answer depends on the permanent whose ability triggered and
    on what caused the event - neither of which is known until it happens.
    """
    from ..kernel.matching import matches
    from .abilities import AbilityKind
    from .effects import EffectKind

    extra = 0
    for source_id in game.battlefield:
        source = game.objects.get(source_id)
        if source is None or source.phased_out:
            continue
        for ability in game.characteristics(source).abilities:
            if ability.kind is not AbilityKind.STATIC or ability.unparsed:
                continue
            for effect in ability.effects:
                if effect.kind is not EffectKind.EXTRA_TRIGGER:
                    continue
                # "If a creature *dying* causes ...": the causing event
                # (Teysa doubles dies triggers, not a creature entering).
                when = effect.trigger
                if when is not None and event.kind not in when.event_kinds:
                    continue
                if when is not None and when.to_player and event.object_id != NO_OBJECT:
                    continue
                if effect.targets is not None and not matches(
                    game,
                    obj,
                    effect.targets,
                    source=source.id,
                    controller=source.controller,
                    allow_stale=True,
                ):
                    continue
                cause = _subject_of(game, event)
                if effect.trigger_cause is not None and (
                    cause is None
                    or not matches(
                        game,
                        cause,
                        effect.trigger_cause,
                        source=source.id,
                        controller=source.controller,
                        allow_stale=True,
                    )
                ):
                    continue
                extra += max(1, effect.amount.constant)
    return extra


def _collect_delayed(
    game: Game, event: Event, found: list[tuple[GameObject, Ability]]
) -> None:
    """Fire any delayed triggered abilities waiting on this event (CR 603.7).

    A delayed trigger is not an ability of any object - it was set up by a
    resolving spell ("at the beginning of the next end step, sacrifice it") and
    exists on its own. CR 603.7b: it fires once, the *next* time its event
    happens, unless it was given a stated duration.

    CR 603.7a matters too: it cannot fire for an event that happened before it
    was created, which falls out of only ever checking newly-emitted events.
    """
    if not game.delayed_triggers:
        return

    from ..kernel.gameobject import ObjectKind

    for delayed in list(game.delayed_triggers):
        if delayed.last_turn and game.turn > delayed.last_turn:
            delayed.expired = True
        if delayed.expired:
            continue
        kinds = delayed.trigger.event_kinds if delayed.own is None else _kinds_watched(delayed.trigger)
        if event.kind not in kinds:
            continue
        if not _right_phase(delayed.trigger, event):
            continue

        source = game.objects.get(delayed.source)
        if source is None:
            # The ability exists independently of whatever created it, so a
            # missing source is not a reason to skip. Stand in a bare object so
            # the trigger still has a controller.
            source = GameObject(
                id=game.ids.object_id(),
                kind=ObjectKind.ABILITY,
                owner=delayed.controller,
                controller=delayed.controller,
                zone=Zone.COMMAND,
            )
            game.objects[source.id] = source

        if delayed.own is not None:
            # Its condition is asked as any triggered ability's is.
            if not condition_met(game, source, delayed.trigger, event):
                continue
            found.append((source, delayed.own))
            if not delayed.repeating:
                delayed.expired = True
            continue

        remembered = delayed.remembered
        if delayed.trigger.subject is not None:
            # CR 603.7: a delayed ability can name what the event must be
            # about - "when the permanent that exiled it leaves the
            # battlefield" is about one permanent and no other. Nothing
            # checked it, so such a trigger fired on every event of its kind.
            # Matched against last known information, because the object the
            # event is about has usually just gone (CR 603.6e).
            from ..kernel.matching import matches

            subject = _subject_of(game, event)
            if subject is None or not matches(
                game,
                subject,
                _bind_remembered(delayed.trigger.subject, delayed.remembered),
                controller=delayed.controller,
                allow_stale=True,
            ):
                continue
            if delayed.trigger.subject.remembered:
                # CR 603.7c: "when that land dies, return it" - "it" is the
                # one remembered object the event was about, not all of them.
                remembered = (subject.id,)

        # "Whenever that creature deals combat damage to a player this turn":
        # damage to a player carries no object (CR 120.3).
        if delayed.trigger.to_player and event.object_id != NO_OBJECT:
            continue
        if delayed.trigger.source is not None:
            from ..kernel.matching import matches

            cause = game.objects.get(event.source)
            if cause is None or not matches(
                game,
                cause,
                _bind_remembered(delayed.trigger.source, delayed.remembered),
                controller=delayed.controller,
                allow_stale=True,
            ):
                continue
            if delayed.trigger.source.remembered:
                remembered = (cause.id,)

        if delayed.trigger.players is not None and event.player != NO_PLAYER:
            from ..kernel.matching import resolve_players

            if event.player not in resolve_players(
                game, delayed.trigger.players, controller=delayed.controller
            ):
                continue

        ability = Ability(
            AbilityKind.TRIGGERED,
            effects=delayed.effects,
            trigger=delayed.trigger,
            text=delayed.trigger.text or "delayed trigger",
            remembered=remembered,
        )
        found.append((source, ability))
        if not delayed.repeating:
            delayed.expired = True

    game.delayed_triggers = [d for d in game.delayed_triggers if not d.expired]


def about_these(trigger, remembered: tuple[int, ...]):
    """The condition with "that creature" as these objects (CR 603.7c)."""
    from dataclasses import replace

    return replace(
        trigger,
        subject=trigger.subject and _bind_remembered(trigger.subject, remembered),
        source=trigger.source and _bind_remembered(trigger.source, remembered),
        alternatives=tuple(about_these(part, remembered) for part in trigger.alternatives),
    )


def _bind_remembered(spec, remembered: tuple[int, ...]):
    """A delayed trigger's "that land" as the objects it was created about.

    CR 603.7c: the delayed ability refers to particular objects. A filter that
    says "whatever was remembered" is pinned to those ids; with none of them it
    must match nothing, which an empty ``specific`` would not say.
    """
    if not spec.remembered:
        return spec
    from dataclasses import replace

    from ..kernel.ids import NO_OBJECT

    return replace(spec, remembered=False, specific=tuple(remembered) or (NO_OBJECT,))


def _has_the_ability_now(game: Game, obj: GameObject, ability) -> bool:
    """"As long as [condition], it has [ability]" (CR 702.186b's ∞, for one):
    a triggered ability that exists only under a condition cannot trigger
    while the condition is false. Carried as the ability's static condition,
    which is ALWAYS for every ordinary triggered ability."""
    condition = ability.static_condition
    if condition.is_always:
        return True
    from ..kernel.conditions import holds

    return holds(game, condition, source=obj.id, controller=obj.controller)


def _right_phase(trigger: TriggerCondition, event: Event) -> bool:
    """CR 500.6: a phase or step trigger fires as *its* phase or step begins."""
    if event.kind is EventKind.PHASE_BEGAN and trigger.phases:
        return event.amount in trigger.phases
    if event.kind is EventKind.STEP_BEGAN and trigger.steps:
        return event.amount in trigger.steps
    return True


#: A state no ability changes would trigger for ever: a draw by CR 104.4b,
#: given up on here.
STATE_TRIGGER_LIMIT = 10


def _waiting(game: Game, source: ObjectId, ability: Ability) -> bool:
    """Whether this ability has triggered and not yet left the stack."""
    if any(p.source == source and p.ability == ability for p in game.pending_triggers):
        return True
    on_stack = (game.objects.get(i) for i in game.stack)
    return any(o is not None and o.source == source and o.ability == ability for o in on_stack)


def check_state_triggers(game: Game) -> None:
    """Fire state triggers whose condition is true (CR 603.8).

    A state trigger watches a *condition*, not an event: "when you control no
    creatures". It doesn't trigger again until the ability has resolved, been
    countered, or otherwise left the stack; then, if the state still holds, it
    does.
    """
    from ..kernel.conditions import holds
    from .abilities import AbilityKind

    before = game.armed_state_triggers
    still_true: dict[tuple[int, int], int] = {}

    for obj in _trigger_sources(game):
        for index, ability in enumerate(_trigger_abilities(game, obj)):
            if ability.kind is not AbilityKind.TRIGGERED or ability.unparsed:
                continue
            trigger = ability.trigger
            if trigger is None or not trigger.is_state_trigger:
                continue
            if obj.zone not in trigger.functions_in:
                continue

            key = (obj.id, index)
            if not holds(
                game, trigger.intervening_if, source=obj.id, controller=obj.controller
            ):
                continue

            times = still_true[key] = before.get(key, 0)
            if times >= STATE_TRIGGER_LIMIT or _waiting(game, obj.id, ability):
                continue
            still_true[key] = times + 1
            game.pending_triggers.append(
                PendingTrigger(
                    obj.id,
                    ability,
                    Event(EventKind.ABILITY_TRIGGERED, object_id=obj.id),
                    obj.controller,
                )
            )

    game.armed_state_triggers = still_true


def _watchers(game: Game) -> dict:
    """Which abilities could trigger on which event kind, indexed.

    Rebuilt when the epoch moves, which is the same signal the characteristics
    cache uses; ``_watched_population`` guards against an object arriving in a
    watched zone without one, because a stale index here would stop abilities
    firing silently rather than fail where anyone could see it.
    """
    population = _watched_population(game)
    cached = getattr(game, "_trigger_index", None)
    if cached is not None and game._trigger_index_key == (game.epoch, population):
        return cached

    index: dict = {}
    for obj in _trigger_sources(game):
        for ability in _trigger_abilities(game, obj):
            if ability.kind is not AbilityKind.TRIGGERED or ability.unparsed:
                continue
            trigger = ability.trigger
            if trigger is None:
                continue
            for kind in _kinds_watched(trigger):
                index.setdefault(kind, []).append((obj.id, ability))

    game._trigger_index = index
    game._trigger_index_key = (game.epoch, population)
    return index


def _trigger_abilities(game: Game, obj: GameObject) -> tuple:
    """The abilities that may trigger for this object.

    Printed ones in hidden and resting zones; on the battlefield, on the
    stack and face down, the ones the layers leave it with. CR 708.2: a
    face-down permanent has only what turned it face down lists, so the
    card's own triggered abilities do not exist (and CR 708.3's "enters"
    abilities never see it), while a disguised or cloaked one's ward does.
    CR 406.3a: a card exiled face down has none at all.
    """
    # CR 613.1f: on the battlefield, abilities granted or removed by
    # continuous effects - an Aura's "enchanted creature has 'When this
    # creature dies, ...'" - count like printed ones.
    # CR 601.2a: a spell has what "spells you cast have cascade" gives it
    # while it is on the stack - which is where its cast triggers trigger.
    if obj.face_down or obj.zone is Zone.BATTLEFIELD or obj.zone is Zone.STACK:
        return game.characteristics(obj).abilities
    return game.printed_characteristics(obj).abilities


def _last_known_abilities(game: Game, departed: GameObject) -> tuple:
    """CR 603.10a: the abilities a permanent had immediately before it left."""
    if departed.last_known_characteristics is not None:
        return departed.last_known_characteristics.abilities
    return game.printed_characteristics(departed).abilities


def _kinds_watched(trigger) -> frozenset:
    """Every event kind a trigger could fire on, alternatives included."""
    if not trigger.alternatives:
        return trigger.event_kinds
    kinds: set = set(trigger.event_kinds)
    for alternative in trigger.alternatives:
        kinds |= _kinds_watched(alternative)
    return frozenset(kinds)


def _watched_population(game: Game) -> int:
    """How many objects sit in the zones the index covers."""
    total = 0
    for zone in _WATCHED_SHARED_ZONES:
        total += len(game.zone_list(zone))
    for player in game.players:
        for zone in _WATCHED_PLAYER_ZONES:
            total += len(player.zone(zone))
    return total


def _trigger_sources(game: Game) -> Iterator[GameObject]:
    for zone in _WATCHED_SHARED_ZONES:
        for object_id in list(game.zone_list(zone)):
            obj = game.objects.get(object_id)
            if obj is not None and not obj.phased_out:
                yield obj
    for player in game.players:
        for zone in _WATCHED_PLAYER_ZONES:
            for object_id in list(player.zone(zone)):
                obj = game.objects.get(object_id)
                if obj is not None:
                    yield obj


def _subject_of(game: Game, event: Event) -> GameObject | None:
    """The object an event is about, using last-known information where required.

    CR 603.6e and 608.2g: a leave-the-battlefield trigger looks at the game as
    it was *before* the event. Asking "was it a creature you controlled?" of the
    card now sitting in the graveyard gets the wrong answer - it is no longer a
    creature, and no longer controlled by anyone - so the pre-move object is
    used instead. It is kept alive for exactly this purpose, and carries the
    zone it left from.
    """
    # CR 603.10: not only leaves-the-battlefield. Phasing out, becoming
    # unattached and losing control all look back in time, and each needs the
    # object as it was rather than as it now is.
    if event.looks_back_in_time and event.data:
        previous = game.objects.get(event.data[0])
        if previous is not None:
            return previous
    return game.objects.get(event.object_id)


def _attacks_what_it_names(game: Game, source: GameObject, attacked: int, event: Event) -> bool:
    """CR 508.3a: the attacker is attacking the player or permanent the
    trigger names (``TriggerCondition.attacked``), as it is declared."""
    from ..kernel.enums import CardType

    if event.kind is not EventKind.ATTACKS:
        return False
    permanent_id = event.data[0] if event.data else NO_OBJECT
    permanent = game.objects.get(permanent_id) if permanent_id != NO_OBJECT else None
    if attacked == 5:
        return permanent is not None and game.characteristics(permanent).has_type(CardType.BATTLE)
    defender = event.amount
    if attacked == 6:
        # "attacks a player": a player, not a planeswalker or battle (CR 506.2).
        return permanent_id == NO_OBJECT and int(defender) >= 0
    if attacked == 7:
        # "attacks enchanted player" (CR 303.4b): the player the source Aura
        # is attached to, not a planeswalker they control.
        return permanent_id == NO_OBJECT and source.attached_player != NO_PLAYER and int(defender) == int(source.attached_player)
    if attacked in (1, 2):
        if defender != source.controller:
            return False
    elif attacked in (3, 4, 8):
        if defender not in game.opponents(source.controller):
            return False
    else:
        return False
    if permanent_id == NO_OBJECT:
        return True
    # A planeswalker's defending player is its controller (CR 506.2).
    return (
        attacked in (2, 4)
        and permanent is not None
        and game.characteristics(permanent).has_type(CardType.PLANESWALKER)
    )


def condition_met(
    game: Game, source: GameObject, trigger: TriggerCondition, event: Event
) -> bool:
    """Whether this trigger fires for this event."""
    if trigger.alternatives:
        # A disjunction whose halves are about different subjects. Each half
        # is a complete condition, so this is one recursion rather than a
        # union of constraints that would match combinations of them that no
        # half describes.
        #
        # CR 603.4: an intervening-if written after the disjunction ("whenever
        # a creature dies or a creature card leaves your graveyard, if ...")
        # belongs to the whole trigger, not to either half, so it is asked
        # here as well.
        return any(
            condition_met(game, source, alternative, event)
            for alternative in trigger.alternatives
        ) and check_intervening_if(game, source, trigger, event)

    if event.kind not in trigger.event_kinds:
        return False
    if not _right_phase(trigger, event):
        return False
    if trigger.expend and event.amount != trigger.expend:
        return False
    if trigger.to_player and event.object_id != NO_OBJECT:
        # Damage to a permanent carries the permanent's id; damage to a player
        # carries none (CR 120.3).
        return False

    # CR 508.3d: "whenever [a player] attacks" triggers if one or more
    # creatures that player controls are declared as attackers - not on a
    # declaration of none.
    if event.kind is EventKind.ATTACKERS_DECLARED and event.amount <= 0:
        return False

    if trigger.attacked and not _attacks_what_it_names(game, source, trigger.attacked, event):
        return False

    if trigger.to_zones and event.to_zone not in trigger.to_zones:
        return False
    if trigger.from_zones and event.from_zone not in trigger.from_zones:
        return False

    # A counter trigger that names a kind fires for that kind alone: the
    # event carries it in ``data``.
    if trigger.counter_kind and (
        not event.data or event.data[0] != trigger.counter_kind
    ):
        return False

    from ..kernel.matching import matches, resolve_players

    if trigger.subject is not None:
        subject = _subject_of(game, event)
        if subject is None:
            return False
        if not matches(
            game,
            subject,
            trigger.subject,
            source=source.id,
            controller=source.controller,
            allow_stale=True,
        ):
            return False

    if trigger.source is not None:
        cause = game.objects.get(event.source)
        if cause is None:
            return False
        if not matches(
            game, cause, trigger.source, source=source.id, controller=source.controller
        ):
            return False

    if trigger.players is not None:
        if event.player == NO_PLAYER:
            return False
        allowed = resolve_players(
            game, trigger.players, controller=source.controller, source=source.id
        )
        if event.player not in allowed:
            return False

    # CR 714.2b: a chapter ability triggers when the number of lore counters
    # "was less than N and became at least N". Adding two counters at once
    # therefore fires chapters II and III together, and adding a counter to a
    # Saga already past that chapter fires nothing.
    if trigger.chapter:
        now = source.counter_count("lore")
        before = now - max(1, event.amount)
        if not (before < trigger.chapter <= now):
            return False
        # CR 702.155a: with read ahead, a chapter ability can't trigger the
        # turn the Saga entered unless it has exactly that chapter's number
        # of lore counters - so the chapters skipped by the number chosen as
        # it entered (CR 714.3b) never happen.
        if (
            source.entered_battlefield_turn == game.turn
            and game.characteristics(source).has_keyword("Read Ahead")
            and now != trigger.chapter
        ):
            return False

    # CR 309.4c: a room ability triggers when its owner's venture marker
    # moves into that room of that dungeon - not a room of the same number on
    # some other dungeon card.
    if trigger.room and (
        event.object_id != source.id or event.amount != trigger.room
    ):
        return False

    if trigger.ordinal and not _is_nth_this_turn(game, trigger, event, source):
        return False

    # CR 702.55a
    if trigger.during_own_resolution and (
        not event.data or event.data[0] != game.resolving_spell
    ):
        return False

    # CR 603.2: a state that is part of the trigger event ("attacks while
    # you control ...") is checked now and never again.
    if not trigger.trigger_if.is_always:
        from ..kernel.conditions import holds

        if not holds(game, trigger.trigger_if, source=source.id, controller=source.controller, event=event):
            return False

    # CR 603.4: the intervening-if clause is checked here, and again on
    # resolution. Failing either time means the ability does nothing.
    return check_intervening_if(game, source, trigger, event)


def _is_nth_this_turn(game: Game, trigger: TriggerCondition, event: Event, source: GameObject | None = None) -> bool:
    """Whether this is the nth such event for this player this turn.

    The tally is taken *after* the event is recorded, so the event being
    tested is already counted - the second spell is the one for which the
    running total reads two.

    Becoming a target is counted per object instead: "whenever this creature
    becomes the target of a spell or ability you control for the first time
    each turn" counts the targetings by your spells and abilities alone, and
    without "you control" everyone's (CR 603.2).
    """
    if event.kind is EventKind.TARGETED:
        from ..kernel.game import targeted_count_key

        who = source.controller if source is not None and trigger.source is not None else "any"
        return game.turn_history.get(targeted_count_key(event.object_id, who), 0) == trigger.ordinal
    from ..kernel.game import TURN_OBJECT_EVENTS

    if trigger.subject is not None and event.kind in TURN_OBJECT_EVENTS:
        # F132: an ordinal that names what it counts - "their first
        # noncreature spell", "this creature attacks for the first time" -
        # counts only the events about such a thing, each as it was then
        # (CR 603.2). A copy put on the stack was never cast (CR 707.10).
        from dataclasses import replace

        from ..kernel.matching import matches
        from ..kernel.query import ControllerRelation

        described = replace(trigger.subject, zones=frozenset(), controller=ControllerRelation.ANY)
        seen = 0
        for kind, player, object_id, chars in game.turn_objects:
            if kind != int(event.kind) or player != int(event.player):
                continue
            obj = game.objects.get(object_id)
            if obj is not None and matches(
                game,
                obj,
                described,
                source=source.id if source is not None else NO_OBJECT,
                controller=source.controller if source is not None else NO_PLAYER,
                override=chars,
                allow_stale=True,
            ):
                seen += 1
        return seen == trigger.ordinal
    total = game.turn_history.get(
        (int(event.kind), int(event.player), "count"), 0
    )
    return total == trigger.ordinal


def check_intervening_if(
    game: Game, source: GameObject, trigger: TriggerCondition, event=None
) -> bool:
    """Evaluate an intervening-if clause (CR 603.4).

    ``event`` is the event the ability triggered on, which is what "it" means
    in "whenever a creature dies, if it was a Human" - both when the ability
    triggers and when it resolves.
    """
    if trigger.is_state_trigger:
        return True  # CR 603.8: the state isn't an intervening "if"
    if trigger.intervening_if.is_always:
        return True
    from ..kernel.conditions import holds

    return holds(
        game,
        trigger.intervening_if,
        source=source.id,
        controller=source.controller,
        event=event,
    )


def is_triggered_mana_ability(game: Game, source_id: int, ability: Ability) -> bool:
    """CR 605.1b: a triggered ability is a mana ability if it triggers off
    activating a mana ability, could add mana, and doesn't target.

    It matters because such an ability does *not* use the stack (CR 605.3b) -
    so it resolves inside cost payment, where the stack is not available. An
    engine that put it on the stack would deadlock every card that ramps off
    tapping a land.
    """
    if ability.trigger is None:
        return False
    if not ability.trigger.event_kinds & {
        EventKind.MANA_ADDED,
        EventKind.TAPPED_FOR_MANA,
    }:
        return False
    if ability.is_targeted:
        return False
    from .effects import EffectKind

    return any(
        node.kind is EffectKind.ADD_MANA
        for effect in ability.effects
        for node in effect.walk()
    )


def resolve_mana_triggers(game: Game) -> int:
    """Resolve pending triggered mana abilities immediately (CR 605.3b).

    Called wherever ordinary triggers would go on the stack. These never get
    there: they resolve where they stand, which is what lets them fire during
    the mana-ability window of casting a spell.
    """
    if not game.pending_triggers:
        return 0

    from .resolve import Resolution, execute

    remaining = []
    resolved = 0
    for pending in game.pending_triggers:
        if not is_triggered_mana_ability(game, pending.source, pending.ability):
            remaining.append(pending)
            continue
        controller = _controller_of(game, pending)
        if controller == NO_PLAYER:
            # CR 800.4a again: its controller has left, so it is gone. Dropped
            # rather than resolved, because mana added for nobody goes into a
            # pool that no player owns.
            resolved += 1
            continue
        # CR 603.3c: a modal ability's modes are chosen as it would go on the
        # stack. This one never gets there (CR 605.4), so they are chosen here
        # and carried on the resolution - there is no stack object to hold them.
        from .cr601_casting import choose_modes

        execute(
            Resolution(
                game=game,
                source=pending.source,
                controller=controller,
                # No stack object carries the event here, and "its
                # controller adds an additional {G}" is read off it.
                trigger_event=pending.event,
                chosen_modes=choose_modes(
                    game,
                    game.objects.get(pending.source),
                    pending.ability.effects,
                    controller,
                    source_id=pending.source,
                ),
            ),
            pending.ability.effects,
        )
        resolved += 1

    game.pending_triggers = remaining
    return resolved


def _controller_of(game: Game, pending: PendingTrigger) -> PlayerId:
    """Who controls this waiting ability, now.

    The controller captured when it triggered, unless that player has since
    left the game - in which case nobody does, and CR 800.4a says the ability
    ceases to exist rather than resolving under no one.

    The *source* being gone is not this case and never was: a dies-trigger
    outliving its creature is the ordinary way triggers work (CR 603.3d).
    """
    controller = pending.controller
    if not 0 <= controller < len(game.players):
        return NO_PLAYER
    return NO_PLAYER if game.players[controller].has_lost else controller


def put_triggers_on_stack(game: Game) -> int:
    """Move noted triggers onto the stack (CR 603.3b).

    Called whenever a player would receive priority, before they actually get
    it. Returns how many were put on the stack, because a player only receives
    priority after this settles.
    """
    if not game.pending_triggers:
        return 0

    from ..kernel.gameobject import ObjectKind

    # CR 605.3b: triggered mana abilities never use the stack. They resolve
    # first and are gone before anything else is put on it.
    resolve_mana_triggers(game)

    pending = game.pending_triggers
    game.pending_triggers = []
    count = 0
    # What happens from here on happens after these triggered, never at the
    # same time as what triggered them (CR 603.2c).
    game.event_batch += 1

    for entry in pending:
        ability = entry.ability
        controller = _controller_of(game, entry)
        if controller == NO_PLAYER:
            # CR 800.4a: an ability controlled by a player who has left the
            # game ceases to exist. It is the only case left where nobody
            # controls this, and putting it on the stack anyway is what used
            # to make tokens owned by nobody.
            game.log.record(
                game,
                f"{ability.text or 'A triggered ability'} ceases to exist: "
                "its controller has left the game (CR 800.4a)",
                kind="trigger",
            )
            continue

        stack_object = GameObject(
            id=game.ids.object_id(),
            kind=ObjectKind.ABILITY,
            owner=controller,
            controller=controller,
            zone=Zone.STACK,
            timestamp=game.ids.timestamp(),
            ability=ability,
            source=entry.source,
            trigger_event=entry.event,
        )
        if ability.trigger is not None and ability.trigger.x_of_spell:
            # CR 107.3e: the X of the spell it refers to, as that was cast -
            # or, for "when you cycle this card", the X paid for the cycling
            # cost, which CYCLED carries (CR 702.29c, Shark Typhoon).
            if entry.event.kind is EventKind.CYCLED:
                stack_object.x_value = entry.event.amount
            else:
                spell = game.objects.get(getattr(entry.event, "object_id", NO_OBJECT))
                stack_object.x_value = spell.x_value if spell is not None else 0
        # CR 603.3d: modes and targets are chosen now, as the ability is put
        # on the stack - not when it triggered and not when it resolves. An
        # ability that finds no legal target is still put on the stack; it is
        # countered on resolution by CR 608.2b, and something may yet change
        # in between.
        #
        # CR 603.3c: a mode is different. If the ability is modal and no mode
        # can be chosen, it is removed from the stack - so it never goes on
        # it - and nothing about the game state can change that later.
        stack_object.chosen_modes = _choose_trigger_modes(game, stack_object, controller)
        if not stack_object.chosen_modes and _is_modal(ability):
            game.log.record(
                game,
                f"{ability.text or 'A triggered ability'} is removed from the stack: "
                "no mode can be chosen (CR 603.3c)",
                kind="trigger",
                player=controller,
            )
            continue
        stack_object.targets = _choose_trigger_targets(game, stack_object, controller)

        game.objects[stack_object.id] = stack_object
        game.stack.append(stack_object.id)
        from .cr601_casting import note_chosen_modes

        note_chosen_modes(game, entry.source, ability.effects, stack_object.chosen_modes)
        # Announced as an activated ability's is, so what watches abilities
        # being put on the stack - a crime (CR 700.13) - sees triggers too.
        game.emit(
            Event(
                EventKind.PUT_ON_STACK,
                object_id=stack_object.id,
                player=controller,
                source=entry.source,
            )
        )
        # CR 603.3d: its targets were chosen as it went on the stack, and a
        # permanent that became one of them has become the target of an
        # ability - which ward (CR 702.21a) watches for.
        from .cr601_casting import _announce_targets

        _announce_targets(game, stack_object, controller)
        game.log.record(
            game,
            f"Trigger goes on the stack: {ability}",
            kind="trigger",
            player=controller,
        )
        count += 1

    return count


def _is_modal(ability: Ability) -> bool:
    """Whether this ability has modes to choose at all (CR 700.2)."""
    from .cr601_casting import modal_effect

    return modal_effect(ability.effects) is not None


def _choose_trigger_modes(
    game: Game, stack_object: GameObject, controller: PlayerId
) -> tuple[int, ...]:
    """Ask this ability's controller to choose its mode(s) (CR 603.3c).

    The same choice a spell makes at CR 601.2b, made by the same machinery -
    there is one modal rule, and a triggered ability differs only in when it
    is asked and in what happens when nothing can be chosen.
    """
    from .cr601_casting import choose_modes

    ability = stack_object.ability
    if ability is None or controller == NO_PLAYER:
        return ()
    # The source may be gone - a dies-trigger outlives its creature - and a
    # mode's legality is then judged by its filters alone.
    return choose_modes(
        game,
        game.objects.get(stack_object.source),
        ability.effects,
        controller,
        source_id=stack_object.source,
    )


def _targeted_effects(ability: Ability, chosen_modes: tuple[int, ...] = ()) -> list:
    """The targeted effect nodes of an ability, in announcement order.

    Every targeted node, player-only ones included, because this list is
    lined up slot for slot against the one the resolver and the fizzle check
    walk. Leaving out "target opponent" - which has a player scope and no
    object filter - chose no target for it and shifted every later effect's
    targets onto the wrong effect.
    """
    from .cr601_casting import targeted_nodes

    # CR 700.2c: only a chosen mode's targets are chosen.
    return targeted_nodes(ability.effects, chosen_modes or None)


def _choose_trigger_targets(
    game: Game, stack_object: GameObject, controller: PlayerId
) -> tuple:
    """Ask this ability's controller to pick targets (CR 603.3d).

    Returns one tuple per targeted effect, in the order the effects appear, so
    the resolver can line them up the same way it does for a spell.
    """
    ability = stack_object.ability
    if ability is None or controller == NO_PLAYER:
        return ()
    effects = _targeted_effects(ability, stack_object.chosen_modes)
    if not effects:
        return ()

    from ..kernel.ids import player_target
    from ..kernel.matching import find
    from .cr601_casting import _candidates_for, _targetable_players

    source = game.objects.get(stack_object.source)

    def candidates_for(effect) -> list[int]:
        # The same candidates a spell's targets are chosen from, players
        # included (CR 115.4) - there is one targeting rule, not two.
        if source is not None:
            return _candidates_for(game, source, effect, controller)
        # The source is gone and nothing kept it: no protection to check
        # against it, so the filters alone decide.
        if effect.targets_a_player:
            return [
                player_target(pid)
                for pid in _targetable_players(game, effect.players, controller)
            ]
        found = [
            obj.id
            for obj in find(
                game, effect.targets, source=stack_object.source, controller=controller
            )
        ]
        if effect.targets.includes_players:
            found.extend(player_target(player.id) for player in game.living_players)
        return found

    candidates = [candidates_for(effect) for effect in effects]
    agent = game.agent_for(controller)
    chooser = getattr(agent, "choose_targets", None)
    if chooser is None:
        # No agent, or an agent that predates this hook. CR 601.2c still
        # requires a legal target to be chosen where one exists, so the
        # engine makes the deterministic choice itself rather than letting
        # the ability quietly fizzle.
        chosen = tuple((group[0],) if group else () for group in candidates)
    else:
        chosen = chooser(game, controller, stack_object.source, candidates)

    # The agent is not trusted to return something legal: an illegal choice is
    # dropped rather than allowed through, and the ability fizzles later if
    # nothing is left (CR 608.2b). The same cut spells get: no object twice
    # for one "target", nothing chosen earlier in an "another target" slot
    # (CR 115.3, 601.2c).
    from .cr601_casting import settle_target_choices, target_bounds

    # With no agent the engine chose for it, and a collision of its own
    # making is its own to repair. CR 603.3d with 601.2c: "two target
    # permanents" takes two whoever chooses.
    bounds = [
        target_bounds(game, effect, controller, getattr(stack_object, "x_value", 0))
        for effect in effects
    ]
    return settle_target_choices(
        effects, candidates, chosen, fill_required=chooser is None, bounds=bounds
    )

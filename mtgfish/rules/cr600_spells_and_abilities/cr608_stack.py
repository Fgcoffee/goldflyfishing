"""The stack, and resolving what is on it (CR 405, 608).

The stack is last-in-first-out and holds spells and abilities. Only the top
object ever resolves, and only when every player has passed priority in
succession (CR 117.4).

The rule worth spelling out is CR 608.2b, the fizzle: a spell or ability with
targets is countered on resolution if *all* of its targets have become illegal.
If only some have, it resolves and does as much as it can. Getting this
backwards - fizzling on any illegal target - silently changes how every
removal-heavy game plays out.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import TYPE_CHECKING

from ..kernel.enums import CardType, Zone
from ..kernel.events import Event, EventKind
from ..kernel.gameobject import GameObject, ObjectKind
from .abilities import AbilityKind
from .resolve import Resolution, execute

if TYPE_CHECKING:
    from ..kernel.game import Game
    from ..kernel.ids import ObjectId


def top(game: Game) -> GameObject | None:
    """The object that will resolve next, or None if the stack is empty."""
    if not game.stack:
        return None
    return game.objects.get(game.stack[-1])


def resolve_top(game: Game) -> bool:
    """Resolve the top object of the stack (CR 608).

    Returns whether anything resolved.
    """
    obj = top(game)
    if obj is None:
        return False

    game.stack.pop()
    game.log.record(game, f"Resolving {obj}", kind="resolve", player=obj.controller)
    game.log.push()
    try:
        if obj.is_ability_on_stack:
            _resolve_ability(game, obj)
        else:
            _resolve_spell(game, obj)
    finally:
        game.log.pop()
    game.invalidate_characteristics()
    return True


# ---------------------------------------------------------------------------
# Abilities
# ---------------------------------------------------------------------------


def _resolve_ability(game: Game, obj: GameObject) -> None:
    ability = obj.ability
    if ability is None:
        _cease(game, obj)
        return

    # CR 603.4: an intervening-if clause is checked a second time here, and the
    # ability does nothing if it has become false.
    if ability.kind is AbilityKind.TRIGGERED and ability.trigger is not None:
        from .cr603_triggers import check_intervening_if

        source = game.objects.get(obj.source)
        if source is not None and not check_intervening_if(
            game, source, ability.trigger, obj.trigger_event
        ):
            game.log.record(game, "Intervening 'if' no longer true; ability does nothing")
            _cease(game, obj)
            return

    if _all_targets_illegal(game, obj):
        game.emit(Event(EventKind.FIZZLED, object_id=obj.id, player=obj.controller))
        game.log.record(game, "All targets illegal; ability is countered (CR 608.2b)")
        _cease(game, obj)
        return

    resolution = Resolution(
        game=game,
        source=obj.source or obj.id,
        controller=obj.controller,
        stack_object=obj,
        targets=obj.targets,
        illegal_targets=_illegal_targets(game, obj),
        x_value=obj.x_value,
        event_amount=getattr(obj.trigger_event, "amount", 0) or 0,
        # CR 603.7c: a delayed ability's "it" was fixed when it was created.
        remembered=_still_where_expected(game, ability, obj.trigger_event),
    )
    if not resolution.remembered and not ability.remembered:
        resolution.remembered = _trigger_subject(game, ability, obj.trigger_event, obj.source, obj.controller)
    from .cr601_casting import announced_x

    # CR 107.3a: while an activated ability is on the stack, an X in its
    # activation cost is the value announced for it.
    times = ("times resolved", obj.source)
    game.turn_history[times] = game.turn_history.get(times, 0) + 1
    with announced_x(game, obj.source, ability, obj.x_value), _triggered_x(game, obj, ability):
        execute(resolution, ability.effects)
    game.emit(
        Event(EventKind.ABILITY_RESOLVED, object_id=obj.id, player=obj.controller)
    )
    _cease(game, obj)


@contextmanager
def _triggered_x(game: Game, obj, ability):
    """CR 107.3e, 107.3f: a triggered ability's X, fixed as it went on the
    stack (the cast spell's, for ``x_of_spell``), is the X its effects read
    off the source while it resolves. TS: stack.ts `resolveAbility`."""
    source = game.objects.get(obj.source)
    if source is None or ability.kind is not AbilityKind.TRIGGERED or obj.x_value <= 0:
        yield
        return
    was = source.x_value
    source.x_value = obj.x_value
    try:
        yield
    finally:
        source.x_value = was


def _spell_target(game: Game, trigger, event, source, controller=None) -> list[ObjectId]:
    """"Whenever you cast a spell that targets this creature, put a +1/+1
    counter on it": the one object the spell targets that the trigger asked
    about, as chosen while it was cast (CR 601.2c, 115.1) - this creature,
    the single target of "targets only a single creature", or for "one or
    more creatures, those creatures" each of its targets that is one. One
    that has since changed zones is a new object (CR 400.7), and is not it.
    TS `spellsTarget`."""
    from ..kernel.matching import matches

    spell = game.objects.get(event.object_id)
    named = trigger.subject.targets_matching if trigger.subject is not None else None
    if spell is None or named is None:
        return []
    chosen: list[ObjectId] = []
    for group in spell.targets:
        for target in group if isinstance(group, (list, tuple)) else (group,):
            if isinstance(target, int) and target > 0 and target not in chosen:
                chosen.append(target)
    live = [t for t in chosen if t in game.objects and game.objects[t].is_live]
    if named.source_only:
        return [t for t in live if t == source]
    if trigger.subject.targets_only:
        return live
    return [t for t in live if matches(game, game.objects[t], named, source=source, controller=controller)]


def _trigger_subject(game: Game, ability, event, source=None, controller=None) -> list[ObjectId]:
    """What "it" and "that creature" mean in a triggered ability: the object
    its trigger event was about (CR 603.2, 608.2h).

    "Whenever a creature enters, this deals 2 damage to it"; "whenever
    another creature you control enters, you gain life equal to that
    creature's toughness". Nothing else in the resolution names that object,
    and without it every such pronoun referred to nothing - Aether Flash
    dealt its damage to no one.

    The object is the one the trigger looked at (``_subject_of``), which for
    a leaves-the-battlefield event is the permanent as it last existed, so a
    value asks about it with last-known information (CR 608.2h) while an
    effect that moves "it" follows it to where the event put it.
    """
    if ability.kind is not AbilityKind.TRIGGERED or event is None:
        return []
    from .cr603_triggers import _subject_of

    if event.kind is EventKind.ABILITY_TRIGGERED and event.data:
        # A reflexive ability (CR 603.12) is about what the resolution that
        # created it had just acted on, which its event carries.
        return [object_id for object_id in event.data if isinstance(object_id, int)]
    trigger = ability.trigger
    if trigger is not None and trigger.remembers_target:
        return _spell_target(game, trigger, event, source, controller)
    if trigger is not None and trigger.subject is None and trigger.source is not None:
        # "Whenever a creature you control deals combat damage to a player,
        # ... that creature": the event's cause, not the player it hit.
        cause = game.objects.get(event.source) if event.source else None
        return [cause.id] if cause is not None else []
    subject = _subject_of(game, event)
    return [subject.id] if subject is not None else []


def _still_where_expected(game: Game, ability, event) -> list[ObjectId]:
    """The objects a delayed ability refers to that it may still affect.

    CR 603.7c: an object that has left the zone it was expected in is out of
    reach, and coming back makes it a new object (CR 400.7). The one move the
    ability may follow is the one that triggered it - "when that land dies,
    return it" means the card that event put in the graveyard.
    """
    if not ability.remembered:
        return []
    moved = set()
    if event is not None:
        moved = {event.object_id, *(i for i in event.data if isinstance(i, int))}
    out: list[ObjectId] = []
    for object_id in ability.remembered:
        obj = game.objects.get(object_id)
        if obj is not None and obj.superseded_by and object_id in moved:
            obj = game.objects.get(obj.superseded_by)
        if obj is not None and obj.is_live:
            out.append(obj.id)
    return out


def _cease(game: Game, obj: GameObject) -> None:
    """An ability that has finished resolving simply stops existing (CR 608.2m)."""
    game.objects.pop(obj.id, None)


# ---------------------------------------------------------------------------
# Spells
# ---------------------------------------------------------------------------


def _resolve_spell(game: Game, obj: GameObject) -> None:
    if obj.bestowed and _all_targets_illegal(game, obj):
        # CR 702.103e, 608.3b: a bestowed Aura spell whose target is illegal
        # ceases to be bestowed and resolves as the creature spell it is.
        obj.bestowed = False
        obj.targets = ()
        game.invalidate_characteristics()
    chars = game.characteristics(obj)

    if _all_targets_illegal(game, obj):
        game.emit(Event(EventKind.FIZZLED, object_id=obj.id, player=obj.controller))
        game.log.record(game, "All targets illegal; spell is countered (CR 608.2b)")
        game.move_object(obj, Zone.GRAVEYARD, to_player=obj.owner)
        return

    is_permanent = bool(chars.type_line.is_permanent_type)

    if is_permanent:
        # CR 608.3: a permanent spell resolves by becoming a permanent. Its
        # spell abilities are not executed - they are the permanent's abilities
        # now, and any enters-the-battlefield trigger fires from there.
        permanent = game.move_object(obj, Zone.BATTLEFIELD, to_player=obj.controller)
        permanent.controller = obj.controller
        # CR 110.2b: a stolen permanent spell becomes a permanent the thief
        # controls, but its controller *by default* is still the player who
        # put the spell on the stack. ``move_object`` sets both from the
        # current controller, so the theft became permanent: layer 2 (CR
        # 613.1b) recomputes the controller from the default, and when the
        # control effect ended the permanent went to the thief rather than
        # back to its caster.
        permanent.base_controller = obj.base_controller
        # CR 702.103b: the permanent a bestowed Aura spell becomes is a
        # bestowed Aura.
        if obj.bestowed:
            permanent.bestowed = True
            game.invalidate_characteristics()
        _carry_effects_onto_the_permanent(game, obj, permanent)
        # CR 607.2q: cards exiled to pay for the spell are "exiled with" the
        # permanent it became.
        from ..cr100_game_concepts.actions import carry_links

        carry_links(game, obj.id, permanent.id)
        # CR 702.33e and its kin: "if it was kicked", "if no mana was spent to
        # cast it", "if its surge cost was paid" are asked by the permanent's
        # own abilities about the spell it was. ``move_object`` gave the
        # permanent that record as it entered (``carry_payment_record``),
        # "if you cast it" included. A permanent put onto the battlefield
        # never resolved as a spell and is left with the default.
        _apply_enters_with_counters(game, permanent)
        _attach_aura_on_entry(game, obj, permanent)
        _record_resolution(game, obj, chars)
        if obj.enters_tapped_and_attacking:
            _enter_tapped_and_attacking(game, obj, permanent)
        # CR 702.109a dash, 702.152a blitz, 702.185a warp: what the paid
        # alternative cost does to the permanent the spell became.
        from ..cr700_additional_rules.cr702_paid_costs import on_permanent_spell_resolved

        on_permanent_spell_resolved(game, permanent)
        game.emit(
            Event(EventKind.SPELL_RESOLVED, object_id=permanent.id, player=obj.controller)
        )
        return

    resolution = Resolution(
        game=game,
        source=obj.id,
        controller=obj.controller,
        stack_object=obj,
        targets=obj.targets,
        illegal_targets=_illegal_targets(game, obj),
        x_value=obj.x_value,
    )
    # CR 608.2: from here to the move below is the spell's resolution, which
    # "put into a graveyard during its resolution" asks about (CR 702.55a).
    outer, game.resolving_spell = game.resolving_spell, obj.id
    try:
        _resolve_nonpermanent(game, obj, chars, resolution)
    finally:
        game.resolving_spell = outer


def _resolve_nonpermanent(game: Game, obj: GameObject, chars, resolution: Resolution) -> None:
    """CR 608.2c-m: an instant or sorcery follows its instructions, then
    leaves the stack."""
    for ability in chars.abilities:
        if ability.kind is AbilityKind.SPELL:
            execute(resolution, ability.effects)

    _record_resolution(game, obj, chars)
    game.emit(Event(EventKind.SPELL_RESOLVED, object_id=obj.id, player=obj.controller))
    # CR 608.2m: an instant or sorcery goes to its owner's graveyard as the
    # final part of its resolution - unless it was cast with alternative
    # characteristics that say otherwise. CR 715.3d exiles a resolved
    # Adventure so its controller may cast the creature later, and CR 720.3d
    # shuffles a resolved Omen into its owner's library.
    from ..cr300_card_types.cr300_card_types import CastMode, resolution_zone

    if not obj.is_live:
        # CR 608.2m moves the spell only if it is still there to move. One
        # that has already left the stack - "exile this spell", "shuffle this
        # card into its owner's library" - is a new object elsewhere, and
        # moving the old one again put the card in two zones at once.
        return
    # Compared against None rather than tested for truth: Zone.LIBRARY is 0,
    # so "or Zone.GRAVEYARD" silently sends every Omen to the graveyard.
    destination = resolution_zone(CastMode(obj.cast_mode))
    if destination is None:
        # CR 702.27a: a paid buyback cost puts it into its owner's hand.
        from ..cr700_additional_rules.cr702_paid_costs import resolution_destination

        destination = resolution_destination(game, obj)
    if destination is None:
        destination = Zone.GRAVEYARD
    moved = game.move_object(obj, destination, to_player=obj.owner)
    if CastMode(obj.cast_mode) is CastMode.ADVENTURE:
        # CR 715.3d: for as long as the card remains exiled its controller may
        # play it - the creature half, not the Adventure again. Recorded on
        # the exiled object, so CR 400.7 ends the permission the moment the
        # card moves anywhere else.
        moved.playable_from_here_by = obj.controller
        moved.playable_face = 0


def _record_resolution(game: Game, spell: GameObject, chars) -> None:
    """Count this resolution against its controller and name (CR 702.192a).

    Recorded after the spell's abilities have run, so a paradigm spell asking
    "is this the first time" sees only the resolutions before its own.
    """
    key = (int(spell.controller), chars.name.lower())
    game.spell_resolutions[key] = game.spell_resolutions.get(key, 0) + 1


def _enter_tapped_and_attacking(
    game: Game, spell: GameObject, permanent: GameObject
) -> None:
    """CR 702.190b: the permanent enters tapped and attacking what the creature
    returned to pay its cost was attacking.

    CR 506.3a: it was never declared as an attacker. ``enter_attacking``
    decides whether it can be one at all, and what it attacks.
    """
    from ..cr500_turn_structure.cr506_combat import enter_attacking

    permanent.tapped = True
    enter_attacking(game, permanent, like=spell.enters_attacking_like)


def _attach_aura_on_entry(game: Game, spell: GameObject, permanent: GameObject) -> None:
    """CR 303.4: "An Aura enters the battlefield attached to an object or player."

    The Aura spell targeted its host at announcement (CR 303.4a), so the host
    is the target it was cast with. Without this an Aura resolved attached to
    nothing and CR 704.5m put it straight into the graveyard - every Aura cast
    from hand was a dead card.
    """
    from .cr601_casting import aura_target_effect

    chars = game.characteristics(permanent)
    if aura_target_effect(chars) is None:
        return
    chosen = spell.targets[0] if spell.targets else ()
    host_id = next((t for t in chosen), None)
    if host_id is None:
        return
    from ..kernel.ids import is_player_target, target_player

    if is_player_target(host_id):
        # CR 303.4b: an Aura can enchant a player. One who has left the game
        # is no longer there to attach to (CR 608.2b); the state-based
        # actions handle the Aura.
        player_id = target_player(host_id)
        if not game.player(player_id).has_lost:
            from ..cr100_game_concepts import actions

            actions.attach_to_player(game, permanent, player_id)
        return
    host = game.objects.get(host_id)
    if host is None or host.zone is not Zone.BATTLEFIELD:
        # CR 608.2b: the target is gone, so the Aura has nothing to attach to.
        # It stays on the battlefield for the state-based actions to handle.
        return
    from ..cr100_game_concepts import actions

    actions.attach(game, permanent, host)


def _carry_effects_onto_the_permanent(
    game: Game, spell: GameObject, permanent: GameObject
) -> None:
    """CR 112.4: an effect on a permanent spell follows it onto the battlefield.

    CR 400.7 makes the permanent a new object, and a settled effect (CR 611.2c)
    names the objects it applies to by id - so every effect that named the
    spell stopped applying the moment it resolved. A creature spell made white
    entered the battlefield black again.

    This is the one place CR 400.7's "it remembers nothing" has an exception
    written into the rules, so it is done by naming the new object as well as
    the old rather than by loosening what counts as the same object: ``matches``
    is also the targeting predicate, and making a resolved permanent answer to
    a filter that named the spell would quietly change target legality too.
    """
    from dataclasses import replace

    changed = False
    for continuous in game.continuous_effects:
        spec = continuous.effect.targets
        if spec is None or not spec.specific or spell.id not in spec.specific:
            continue
        continuous.effect = replace(
            continuous.effect,
            targets=replace(
                spec,
                specific=(*spec.specific, permanent.id),
                zones=frozenset(spec.zones) | {Zone.BATTLEFIELD},
            ),
        )
        changed = True
    if changed:
        game.invalidate_characteristics()


def _apply_enters_with_counters(game: Game, permanent: GameObject) -> None:
    """Loyalty and defense arrive as counters, not as a stored number.

    CR 306.5b and 310.4: a planeswalker enters with loyalty counters equal to
    its printed loyalty, and a battle with defense counters. Modelling them as
    counters rather than a field is what makes damage, proliferate, and
    +1/+1-style interactions work without special cases.
    """
    chars = game.characteristics(permanent)
    if chars.has_type(CardType.PLANESWALKER) and chars.loyalty is not None:
        if permanent.counter_count("loyalty") == 0:
            permanent.add_counters("loyalty", chars.loyalty)
    if chars.has_type(CardType.BATTLE) and chars.defense is not None:
        if permanent.counter_count("defense") == 0:
            permanent.add_counters("defense", chars.defense)
    game.invalidate_characteristics()


# ---------------------------------------------------------------------------
# Targeting legality (CR 608.2b)
# ---------------------------------------------------------------------------


def _targeting_nodes(game: Game, obj: GameObject) -> list:
    """The targeting instructions of something on the stack, one per slot of
    its targets. A spell's, with what an Aura enchants (CR 303.4a): an Aura
    whose target is illegal does not enter the battlefield (CR 608.3b)."""
    from .cr601_casting import targeted_nodes, targeting_effects

    if obj.ability is None:
        return targeting_effects(game, obj)
    # CR 700.2c: the targets belong to the modes that were chosen, so the
    # unchosen ones are not walked - their slots do not exist.
    return targeted_nodes(obj.ability.effects, obj.chosen_modes or None)


def _target_still_legal(game: Game, on_stack: GameObject, effect, object_id: int) -> bool:
    """CR 608.2b: whether something chosen as a target for this instruction is
    still a legal one. What it gained since counts: hexproof, shroud and
    protection (F137)."""
    from ..cr100_game_concepts.actions import player_shielded_from
    from ..kernel.ids import target_player
    from ..kernel.matching import matches
    from .cr601_casting import _has_protection_from

    # The source of an ability that left is asked as it last was.
    source = game.objects.get(on_stack.source) if on_stack.ability is not None else None
    if source is None:
        source = on_stack
    if object_id < 0:
        # CR 115.4: a player target, legal while in the game.
        pid = target_player(object_id)
        return not game.player(pid).has_lost and not player_shielded_from(
            game, pid, source, on_stack.controller
        )
    candidate = game.objects.get(object_id)
    if candidate is None:
        return False
    if effect.targets is not None and not matches(
        game,
        candidate,
        effect.targets,
        source=on_stack.source or on_stack.id,
        controller=on_stack.controller,
    ):
        return False
    return not _has_protection_from(game, candidate, source, on_stack.controller)


def _illegal_targets(game: Game, on_stack: GameObject) -> frozenset:
    """The illegal ones among the chosen targets, as (slot, target)."""
    return frozenset(
        (slot, object_id)
        for slot, (effect, chosen) in enumerate(
            zip(_targeting_nodes(game, on_stack), on_stack.targets, strict=False)
        )
        for object_id in chosen
        if not _target_still_legal(game, on_stack, effect, object_id)
    )


def _all_targets_illegal(game: Game, obj: GameObject) -> bool:
    """CR 608.2b: countered only when *every* target is illegal.

    A spell with no targets at all never fizzles, and a spell with two targets
    where one died still resolves and does what it can to the survivor.
    """
    chosen = {
        (slot, object_id)
        for slot, (_, group) in enumerate(
            zip(_targeting_nodes(game, obj), obj.targets, strict=False)
        )
        for object_id in group
    }
    return bool(chosen) and chosen <= _illegal_targets(game, obj)


# ---------------------------------------------------------------------------
# Putting things on the stack
# ---------------------------------------------------------------------------


def push_ability(
    game: Game,
    source: GameObject,
    ability,
    *,
    targets: tuple = (),
    x_value: int = 0,
    chosen_modes: tuple[int, ...] = (),
) -> GameObject:
    """Put an activated or triggered ability on the stack (CR 113.7).

    The ability on the stack is an object in its own right and exists
    independently of its source, so destroying the source in response does not
    remove it.

    The modes travel with it, as its targets do (CR 602.2b, 700.2a): they were
    chosen as it was put here, and the resolver has no way to ask later.
    """
    stack_object = GameObject(
        id=game.ids.object_id(),
        kind=ObjectKind.ABILITY,
        owner=source.controller,
        controller=source.controller,
        zone=Zone.STACK,
        timestamp=game.ids.timestamp(),
        ability=ability,
        source=source.id,
        targets=targets,
        x_value=x_value,
        chosen_modes=chosen_modes,
    )
    game.objects[stack_object.id] = stack_object
    game.stack.append(stack_object.id)
    game.emit(
        Event(
            EventKind.PUT_ON_STACK,
            object_id=stack_object.id,
            player=source.controller,
            source=source.id,
        )
    )
    return stack_object

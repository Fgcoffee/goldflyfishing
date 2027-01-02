"""Evaluating ObjectFilters and PlayerFilters against the game state.

The other half of ``query.py``: that module describes sets of objects, this one
decides membership. Kept separate because the descriptions are pure data that
the parser builds and tests compare, while evaluation needs the whole game.

Every unsupported constraint fails closed. If a filter asks something this
module cannot answer, the object does not match. An over-broad match would let
a spell hit something it should not; a missed match merely does less than it
should, and shows up as a rules test failure rather than an illegal game state.
"""

from __future__ import annotations

from dataclasses import replace

from typing import TYPE_CHECKING, Iterator

from .enums import Color, Zone
from .gameobject import GameObject
from .ids import NO_OBJECT, NO_PLAYER, ObjectId, PlayerId
from .query import (
    ControllerRelation,
    NumericConstraint,
    ObjectFilter,
    PlayerFilter,
    PlayerScope,
    ValueKind,
)

if TYPE_CHECKING:
    from .game import Game


def current_loyalty(obj, chars):
    """A planeswalker's loyalty as the game sees it (CR 306.5c)."""
    from ..cr300_card_types.cr300_characteristics import loyalty

    return loyalty(obj, chars)


def _shares_a_color(game: Game, chars, source: ObjectId) -> bool:
    """CR 702.78a: whether this object has a color the source also has."""
    obj = game.objects.get(source)
    if obj is None:
        return False
    return bool(int(chars.colors) & int(game.characteristics(obj).colors))


def matches(
    game: Game,
    obj: GameObject,
    spec: ObjectFilter,
    *,
    source: ObjectId = NO_OBJECT,
    controller: PlayerId = NO_PLAYER,
    override: object | None = None,
    allow_stale: bool = False,
    remembered: tuple[ObjectId, ...] = (),
) -> bool:
    """Whether ``obj`` satisfies ``spec``.

    ``remembered`` are the objects spoken of so far, for "with the same name
    as that creature" (``spec.shares_with``).

    ``source`` and ``controller`` are the ability's source and its controller,
    needed for "you control", "another", and "this creature".

    ``override`` supplies characteristics to test against instead of the
    object's current ones. The layer system uses this to ask the counterfactual
    question CR 613.8a is built on - "would this effect still apply if that
    other effect had already been applied?" - without which dependency cannot
    be detected at all.

    ``allow_stale`` permits matching a superseded object, which only
    last-known-information lookups should do (CR 603.6e). Everything else must
    refuse: a creature that has since been bounced is not a legal target just
    because the husk still remembers standing on the battlefield.
    """
    if not obj.is_live and not allow_stale:
        return False

    # "This creature with no -1/-1 counters on it" names the source *and*
    # describes it. Answering on identity alone made every other constraint
    # decoration, so persist returned a creature however many counters it had.
    if spec.source_only and not _is_same_object(game, obj.id, source):
        return False
    if (
        spec.other_than_source
        # "Each other creature that shares a color with it" is other than that one.
        and not (spec.shares and any(r.remembered for r in spec.shares_with))
        and _is_same_object(game, obj.id, source)
    ):
        return False
    if spec.specific and obj.id not in spec.specific:
        return False
    if spec.linked_to_source and not _linked(game, obj, spec, source):
        return False
    # A disjunction across fields ("artifact or Goblin spell"): one of the
    # alternatives must match, as well as everything else below. Each is
    # asked without zones, which this filter's own zones already settle.
    if spec.any_of and not any(
        matches(
            game,
            obj,
            replace(alternative, zones=frozenset()),
            source=source,
            controller=controller,
            override=override,
            allow_stale=allow_stale,
        )
        for alternative in spec.any_of
    ):
        return False

    # "This" names one object wherever it is: the zones a source-only filter
    # carries are the parser's default, not a claim about where the object
    # must be. Checked, they stopped every "when you cast this spell" trigger,
    # whose source is on the stack.
    if spec.zones and not spec.source_only and obj.zone not in spec.zones:
        return False

    if spec.from_top and not _near_top_of_library(game, obj, spec.from_top):
        return False

    # Phased-out permanents are treated as not existing (CR 702.26a), so they
    # match nothing unless a filter explicitly asks for them.
    if obj.phased_out and spec.phased_out is not True:
        return False

    if not _controller_matches(game, obj, spec, controller, source):
        return False

    if not _owner_matches(game, obj, spec, controller):
        return False

    chars = override if override is not None else game.characteristics(obj)

    # Compared as plain integers, deliberately. These are IntFlags, and
    # ``IntFlag.__and__`` constructs a new enum member for its result - a
    # dictionary lookup and an object allocation per test. This function runs
    # two million times in a single game, and the flag arithmetic in it was
    # 23% of the whole run's time. ``int()`` on an IntFlag is free; the enum
    # is still what everything stores and passes around.
    types = int(chars.types)
    if spec.types_all:
        wanted = int(spec.types_all)
        if types & wanted != wanted:
            return False
    if spec.types_any and not types & int(spec.types_any):
        return False
    if spec.types_none and types & int(spec.types_none):
        return False

    if spec.supertypes_all or spec.supertypes_none:
        supertypes = int(chars.supertypes)
        if spec.supertypes_all:
            wanted = int(spec.supertypes_all)
            if supertypes & wanted != wanted:
                return False
        if spec.supertypes_none and supertypes & int(spec.supertypes_none):
            return False

    subtypes = chars.subtypes
    if spec.subtypes_all and not all(s in subtypes for s in spec.subtypes_all):
        return False
    if spec.subtypes_any and not any(s in subtypes for s in spec.subtypes_any):
        return False
    if spec.subtypes_none and any(s in subtypes for s in spec.subtypes_none):
        return False

    if not _colors_match(chars.colors, spec):
        return False
    if spec.shares_color_with_source and not _shares_a_color(game, chars, source):
        return False

    if spec.named and chars.name not in spec.named:
        return False
    if spec.not_named and chars.name in spec.not_named:
        return False

    if spec.tapped is not None and obj.tapped != spec.tapped:
        return False
    if spec.face_down is not None and obj.face_down != spec.face_down:
        return False
    if spec.has_inset and not has_inset(game, obj, spec.has_inset):
        return False
    if spec.is_token is not None and obj.is_token != spec.is_token:
        return False
    if spec.is_commander is not None and obj.is_commander != spec.is_commander:
        return False
    if spec.summoning_sick is not None and obj.summoning_sick != spec.summoning_sick:
        return False
    if (
        spec.arrived_since_last_turn is not None
        and obj.arrived_since_last_turn != spec.arrived_since_last_turn
    ):
        return False
    if spec.convoked_source:
        return False  # only the TypeScript engine records who convoked
    if spec.entered_this_turn is not None:
        if obj.entered_this_turn(game.turn) != spec.entered_this_turn:
            return False

    if spec.in_pair_with_source is not None:
        from ..cr700_additional_rules.cr702_soulbond import partner_of

        anchor = game.objects.get(source)
        partner = partner_of(game, anchor) if anchor is not None else None
        in_pair = partner is not None and obj.id in (anchor.id, partner.id)
        if in_pair != spec.in_pair_with_source:
            return False

    if spec.haunted_by_source is not None:
        # CR 702.55b
        anchor = game.objects.get(source)
        haunted = (
            anchor is not None and anchor.haunting != NO_OBJECT and obj.id == anchor.haunting
        )
        if haunted != spec.haunted_by_source:
            return False

    if spec.modified is not None or spec.activated_this_turn is not None:
        from ..cr700_additional_rules.cr700_general import (
            is_modified,
            was_activated_this_turn,
        )

        if spec.modified is not None and is_modified(game, obj) != spec.modified:
            return False
        if (
            spec.activated_this_turn is not None
            and was_activated_this_turn(obj) != spec.activated_this_turn
        ):
            return False

    if spec.designated in ("with no abilities", "with abilities"):
        if bool(chars.abilities) is (spec.designated == "with no abilities"):
            return False
    elif spec.designated:
        # One that left still says what it was (CR 608.2h); the card it
        # became is a new object without it (CR 400.7).
        if not {"suspected": obj.suspected, "goaded": obj.goaded_by, "renowned": obj.renowned}.get(spec.designated, False):
            return False

    if spec.ring_bearer is not None:
        # Read-only: matching runs inside the layer system, where a transient
        # controller must not end the designation.
        player = game.player(controller) if controller != NO_PLAYER else None
        bearing = (
            player is not None
            and player.ring_bearer == obj.id
            and obj.zone is Zone.BATTLEFIELD
            and obj.controller == controller
        )
        if bearing != spec.ring_bearer:
            return False

    if spec.attacking is not None or spec.blocking is not None or spec.blocked is not None:
        combat = getattr(game, "combat", None)
        if combat is None:
            return False
        if spec.attacking is not None and combat.is_attacking(obj.id) != spec.attacking:
            return False
        if spec.blocking is not None and combat.is_blocking(obj.id) != spec.blocking:
            return False
        if spec.blocked is not None:
            # CR 509.1h: an attacker becomes blocked or unblocked only when
            # blockers are declared, and stops being either when it leaves
            # combat. Before that "not in the blocked set" is not "unblocked",
            # and a creature that is not attacking is neither.
            if not combat.blockers_declared or not combat.is_attacking(obj.id):
                return False
            if combat.is_blocked(obj.id) != spec.blocked:
                return False
    if spec.attacks and not _attacks(game, obj, spec.attacks, controller, spec.controller_specific):
        return False
    if spec.blocks and not _blocks(game, obj, spec.blocks, source, remembered):
        return False

    if spec.power is not None and not _numeric(
        game, chars.power, spec.power, obj, source, controller
    ):
        return False
    if spec.toughness is not None and not _numeric(
        game, chars.toughness, spec.toughness, obj, source, controller
    ):
        return False
    if spec.base_power is not None and not _numeric(
        game, chars.base_power, spec.base_power, obj, source, controller
    ):
        return False
    if spec.base_toughness is not None and not _numeric(
        game, chars.base_toughness, spec.base_toughness, obj, source, controller
    ):
        return False
    if spec.mana_value is not None and not _numeric(
        game, chars.mana_value, spec.mana_value, obj, source, controller
    ):
        return False
    # CR 306.5c: on the battlefield a planeswalker's loyalty *is* its loyalty
    # counters, not the number printed on the card. "Target planeswalker with
    # loyalty 3 or less" has to read the board, not the printing.
    if spec.loyalty is not None and not _numeric(
        game, current_loyalty(obj, chars), spec.loyalty, obj, source, controller
    ):
        return False

    if (
        spec.of_chosen_type
        or spec.of_chosen_color
        or spec.not_of_chosen_type
        or spec.of_chosen_name
    ):
        chooser = game.objects.get(source)
        if chooser is None:
            return False
        wanted = chooser.chosen_type
        if spec.of_chosen_type and (
            not wanted or wanted not in chars.type_line.subtypes
        ):
            return False
        if spec.not_of_chosen_type and (
            wanted and wanted in chars.type_line.subtypes
        ):
            return False
        if spec.of_chosen_color and not (int(chars.colors) & chooser.chosen_color):
            return False
        # CR 201.4 with CR 201.2a: names are compared as names. A chosen name
        # that matches nothing in the game is not a failure of the choice -
        # naming a card the opponent has not cast yet is the usual case.
        if spec.of_chosen_name and (
            not chooser.chosen_name or chars.name != chooser.chosen_name
        ):
            return False

    if spec.of_chosen_type or spec.of_chosen_color:
        chooser = game.objects.get(source)
        if chooser is None:
            return False
        if spec.of_chosen_type:
            wanted = chooser.chosen_type
            if not wanted or wanted not in chars.type_line.subtypes:
                return False
        if spec.of_chosen_color and not (int(chars.colors) & chooser.chosen_color):
            return False

    if spec.is_ability is not None:
        from .gameobject import ObjectKind

        if (obj.kind is ObjectKind.ABILITY) is not spec.is_ability:
            return False
    if (
        spec.ability_kind or spec.ability_keyword or spec.mana_ability is not None or spec.from_source is not None
    ) and not _is_that_ability(game, obj, spec, source=source, controller=controller):
        return False

    if spec.has_counter:
        count = obj.counter_count(spec.has_counter)
        if spec.counter_constraint is not None:
            if not _numeric(game, count, spec.counter_constraint, obj, source, controller):
                return False
        elif count <= 0:
            return False

    if spec.has_keyword and not all(chars.has_keyword(k) for k in spec.has_keyword):
        return False
    if spec.lacks_keyword and any(chars.has_keyword(k) for k in spec.lacks_keyword):
        return False

    if spec.attached_to is not None:
        if obj.attached_to == NO_OBJECT:
            return False
        host = game.objects.get(obj.attached_to)
        if host is None or not matches(
            game, host, spec.attached_to, source=source, controller=controller
        ):
            return False

    if spec.has_attached is not None:
        if not any(
            matches(game, game.objects[a], spec.has_attached, source=source, controller=controller)
            for a in obj.attachments
            if a in game.objects
        ):
            return False

    if spec.mana_cost_has_x is not None and _has_x(chars) != spec.mana_cost_has_x:
        # "an ability with {X} in its activation cost" isn't asked of a mana
        # cost: an ability has none (CR 202.1b), so none matches here.
        return False

    if spec.mana_costs and "".join(sym.text for sym in chars.mana_cost.symbols) not in spec.mana_costs:
        return False  # CR 202.1b: no mana cost isn't {0}

    if spec.cast_from and not _cast_from(obj, spec.cast_from):
        return False
    if spec.nth_cast:
        return False  # the TypeScript engine keeps what was cast this turn
    if spec.not_cast_from and (obj.cast_from is None or _cast_from(obj, spec.not_cast_from)):
        return False

    if spec.owned_by_controller is not None and (obj.owner == obj.controller) != spec.owned_by_controller:
        return False

    if spec.same_name_in_graveyard and not _name_in_graveyard(game, obj, chars):
        return False

    if any(
        matches(game, obj, left_out, source=source, controller=controller, override=override, allow_stale=allow_stale)
        for left_out in spec.not_matching
    ):
        return False

    if spec.shares and _in_common(game, obj, chars, spec, source, controller, remembered) == spec.shares_none:
        return False

    if spec.targets_player is not None:
        # CR 115.1: one of its targets is such a player.
        from .ids import is_player_target, target_player

        wanted = set(resolve_players(game, spec.targets_player, controller=controller, source=source))
        if not any(
            isinstance(t, int) and is_player_target(t) and target_player(t) in wanted
            for group in obj.targets
            for t in group
        ):
            return False

    if spec.targets_only and spec.targets_matching is None:
        # CR 115.9a: "with a single target" counts each time something became a target of it.
        if sum(len(group) for group in obj.targets) != 1:
            return False
    elif spec.targets_matching is not None and spec.targets_only:
        # CR 115.9c: one different object or player was chosen; CR 115.9b: an
        # object no longer where it was is ignored.
        chosen = {t for group in obj.targets for t in group}
        if len(chosen) != 1:
            return False
        (only,) = chosen
        if not (isinstance(only, int) and only in game.objects):
            return False
        if not matches(game, game.objects[only], spec.targets_matching, source=source, controller=controller):
            return False
    elif spec.targets_matching is not None:
        # CR 115.1: one of the spell's or ability's object targets is such a thing.
        if not any(
            matches(game, game.objects[t], spec.targets_matching, source=source, controller=controller)
            for group in obj.targets
            for t in group
            if isinstance(t, int) and t in game.objects
        ):
            return False

    return True


def _is_that_ability(game: Game, obj: GameObject, spec: ObjectFilter, *, source: ObjectId, controller: PlayerId) -> bool:
    """What an ability on the stack is (CR 113.3b-c, 605.1, 606.2) and what
    its source is, as it last existed if it has left (CR 113.7a)."""
    from ..cr600_spells_and_abilities.abilities import AbilityKind

    ability = obj.ability
    if ability is None:
        return False
    if spec.ability_kind:
        wanted = AbilityKind.TRIGGERED if spec.ability_kind == "triggered" else AbilityKind.ACTIVATED
        if ability.kind is not wanted or (spec.ability_kind == "loyalty" and not ability.is_loyalty_ability):
            return False
    if spec.mana_ability is not None and bool(ability.is_mana_ability) is not spec.mana_ability:
        return False
    if spec.ability_keyword:
        word = spec.ability_keyword.lower()
        if (ability.keyword or "").lower() != word and not (ability.text or "").lower().startswith(word):
            return False
    if spec.from_source is None:
        return True
    origin = game.objects.get(obj.source)
    return origin is not None and matches(
        game, origin, spec.from_source, source=source, controller=controller, allow_stale=True
    )


def _is_same_object(game: Game, object_id: ObjectId, source: ObjectId) -> bool:
    """Whether two ids refer to the same object across a zone change.

    CR 400.7 makes them formally different objects, and everything else in the
    engine treats them that way. But a self-referential trigger genuinely has
    to span one change: a dies-trigger's source is the card now in the
    graveyard, while the "this creature" it talks about is the permanent that
    left the battlefield. One step of the chain, deliberately - two would start
    conflating things the rules keep apart.
    """
    if object_id == source:
        return True
    source_obj = game.objects.get(source)
    if source_obj is not None and source_obj.previous_id == object_id:
        return True
    other = game.objects.get(object_id)
    return other is not None and other.previous_id == source


def _controller_matches(
    game: Game,
    obj: GameObject,
    spec: ObjectFilter,
    controller: PlayerId,
    source: ObjectId = NO_OBJECT,
) -> bool:
    relation = spec.controller
    if relation is ControllerRelation.ANY:
        return True
    if relation is ControllerRelation.YOU:
        return obj.controller == controller
    if relation is ControllerRelation.OPPONENT:
        return obj.controller != controller and controller != NO_PLAYER
    if relation is ControllerRelation.SPECIFIC:
        return obj.controller == spec.controller_specific
    if relation is ControllerRelation.SAME_AS_SOURCE:
        return obj.controller == controller
    if relation is ControllerRelation.DEFENDING_PLAYER:
        return obj.controller in _defending_players(game, source)
    if relation is ControllerRelation.CHOSEN_PLAYER:
        return False  # the TypeScript engine's: this one records no such choice
    if relation is ControllerRelation.ENCHANTED_PLAYER:
        aura = game.objects.get(source)
        return aura is not None and aura.attached_player != NO_PLAYER and obj.controller == aura.attached_player
    return True


def _defending_players(game: Game, source: ObjectId) -> tuple[PlayerId, ...]:
    """"Defending player controls" (CR 506.2): the player the source is
    attacking, or the controller or protector of what it attacks. A source
    that is not attacking means the defending player only when there is just
    one. With several and nothing to say which - or no combat - nobody:
    matching every player's creatures would be a different card.
    """
    combat = getattr(game, "combat", None)
    attacking = getattr(combat, "attacking", None) or {}
    if source in attacking:
        return (attacking[source],)
    left = getattr(combat, "left_attacking", None) or {}
    if source in left:
        # CR 508.5: the player it was attacking before it left combat.
        return (left[source][0],)
    defenders = tuple(dict.fromkeys(attacking.values()))
    return defenders if len(defenders) == 1 else ()


def _owner_matches(
    game: Game, obj: GameObject, spec: ObjectFilter, controller: PlayerId
) -> bool:
    """CR 108.3: who *owns* the object, which is not who controls it.

    The distinction matters wherever a card names a zone: "exile target card
    from your graveyard" is about the graveyard's owner, and a graveyard has
    no controller at all. It was not checked, so the constraint failed *open*
    - an owner filter matched every object, and "your graveyard" reached
    everyone's. That is the one direction this module promises never to fail
    in, because an over-broad match lets a spell hit something it should not.
    """
    relation = spec.owner
    if relation is ControllerRelation.ANY:
        return True
    if relation is ControllerRelation.YOU:
        return obj.owner == controller
    if relation is ControllerRelation.OPPONENT:
        return obj.owner != controller and controller != NO_PLAYER
    if relation is ControllerRelation.SPECIFIC:
        return obj.owner == spec.controller_specific
    if relation is ControllerRelation.SAME_AS_SOURCE:
        return obj.owner == controller
    return True


def _linked(game: Game, obj: GameObject, spec: ObjectFilter, source: ObjectId) -> bool:
    """CR 607.2a-c: whether the source's linked ability affected ``obj``.

    Keyed on the source as it is now, so a source that changed zones is a new
    object whose abilities are linked to nothing yet (CR 400.7), and on the
    object as it is now, so a card that left exile is no longer "exiled with"
    anything.
    """
    from ..cr100_game_concepts.actions import linked_objects

    sources = [source]
    source_obj = game.objects.get(source)
    if source_obj is not None and source_obj.zone not in (Zone.BATTLEFIELD, Zone.STACK):
        # CR 603.10a: "when this leaves the battlefield, return the exiled
        # card" looks back at the permanent that did the exiling. A trigger's
        # source is the card it became, so the one step back is taken here -
        # the same single step ``_is_same_object`` allows, and only from a
        # permanent that just left, never from one that arrived.
        previous = game.objects.get(source_obj.previous_id)
        if previous is not None and previous.zone is Zone.BATTLEFIELD:
            sources.append(previous.id)
    return any(
        linked.id == obj.id
        for candidate in sources
        for linked in linked_objects(game, candidate, spec.link_id)
    )


def _colors_match(colors: Color, spec: ObjectFilter) -> bool:
    """As integers, for the same reason the type checks are - see ``matches``."""
    if spec.must_be_colorless and colors is not Color.NONE:
        return False
    if spec.must_be_coloured and colors is Color.NONE:
        return False
    if spec.must_be_multicolored and colors.count < 2:
        return False
    if spec.must_be_monocolored and colors.count != 1:
        return False
    if not (spec.colors_all or spec.colors_any or spec.colors_none):
        return True

    value = int(colors)
    if spec.colors_all:
        wanted = int(spec.colors_all)
        if value & wanted != wanted:
            return False
    if spec.colors_any and not value & int(spec.colors_any):
        return False
    if spec.colors_none and value & int(spec.colors_none):
        return False
    return True


#: Value kinds that read a characteristic of one particular object, and so have
#: to say which: the object being tested, or the ability's source.
_CHARACTERISTIC_VALUES = frozenset(
    {ValueKind.POWER, ValueKind.TOUGHNESS, ValueKind.MANA_VALUE, ValueKind.COUNTERS, ValueKind.BASE_POWER}
)
#: Kinds whose operands are evaluated once per object they range over, with
#: that object as the subject, so the operands' flags say nothing about whose
#: characteristic the whole value reads.
_PER_OBJECT_VALUES = frozenset(
    {ValueKind.GREATEST_AMONG, ValueKind.LEAST_AMONG, ValueKind.TOTAL_AMONG, ValueKind.DISTINCT_AMONG}
)
#: Kinds that read something belonging to the ability's source rather than to
#: any object a filter ranges over: the X chosen as the spell was cast, the
#: mana actually spent on it, whatever its cost consumed.
_SOURCE_VALUES = frozenset(
    {ValueKind.X, ValueKind.MANA_SPENT, ValueKind.COST_PAID_POWER, ValueKind.COST_PAID}
)
#: Arithmetic over other values. These ask the game nothing themselves, so
#: they read whatever their operands read and need whatever their operands
#: need.
_ARITHMETIC_VALUES = frozenset(
    {
        ValueKind.SUM,
        ValueKind.PRODUCT,
        ValueKind.DIFFERENCE,
        ValueKind.HALF_ROUNDED_UP,
        ValueKind.HALF_ROUNDED_DOWN,
        ValueKind.MAXIMUM,
        ValueKind.MINIMUM,
    }
)


def _numeric(
    game: Game,
    actual: int | None,
    constraint: NumericConstraint,
    obj: GameObject,
    source: ObjectId = NO_OBJECT,
    controller: PlayerId = NO_PLAYER,
) -> bool:
    """Compare one of ``obj``'s numbers with a bound that may vary.

    Two kinds of bound, read off two different objects. A characteristic
    marked ``of_affected`` is the tested object's own, which is what "its
    power" and Birthing Pod's "1 plus the sacrificed creature's mana value"
    mean. Everything else is a fact about the ability rather than about the
    candidate: the X chosen as the spell was cast, the number of lands *you*
    control, transmute's "the same mana value as the discarded card"
    (CR 702.53a). Read off each candidate instead, those bounds go wrong in
    both directions - transmute would compare every card with itself and match
    them all, while "mana value X or less" would compare every card against
    its own X, which is zero, and match nothing.

    "You" is always the ability's controller (CR 109.5), whichever object the
    bound is read off, so a counted bound uses that player when there is one.

    A bound that needs the ability with none to ask, or that mixes both
    subjects, has no single object to evaluate against and fails closed.
    """
    if actual is None:
        return False
    value = constraint.value
    if value.kind is ValueKind.CONSTANT:
        return constraint.comparison.holds(actual, value.constant)
    from .values import evaluate

    if value.kind in (ValueKind.GREATEST_AMONG, ValueKind.LEAST_AMONG) and value.filter is not None:
        # "The greatest power among creatures *they* control": the same
        # player's as this one. "Each *other* creature's power": than this one.
        among = value.filter
        if among.controller is ControllerRelation.SPECIFIC and among.controller_specific is None:
            among = replace(among, controller_specific=obj.controller)
        asking = obj.id if among.other_than_source else source
        asker = controller if controller != NO_PLAYER else obj.controller
        if among.other_than_source and not find(game, among, source=asking, controller=asker):
            return True  # nothing to fall short of
        expected = evaluate(game, replace(value, filter=among), source=asking, controller=asker)
        return constraint.comparison.holds(actual, expected)

    affected, from_source, contextual = _subjects(value)
    if affected and from_source:
        return False
    if affected:
        subject = obj.id
    elif contextual and source == NO_OBJECT:
        return False
    else:
        subject = source
    asker = controller if controller != NO_PLAYER else obj.controller
    expected = evaluate(game, value, source=subject, controller=asker)
    return constraint.comparison.holds(actual, expected)


def value_subjects(value) -> tuple[bool, bool, bool]:
    """Public entry to ``_subjects``: whether a value reads the tested or
    affected object, the ability's source, or anything at all."""
    return _subjects(value)


def _subjects(value) -> tuple[bool, bool, bool]:
    """What a bound reads: the tested object, the ability's source, anything.

    Three answers, because the caller needs to tell apart "read this off the
    candidate", "read this off the ability" and "this asks the game nothing at
    all". The last one matters because arithmetic over constants is the same
    number with or without an ability to ask, and so must not fail closed for
    want of a source it never wanted.
    """
    affected = from_source = contextual = False
    pending = [value]
    while pending:
        node = pending.pop()
        kind = node.kind
        if kind is ValueKind.CONSTANT:
            continue
        if kind in _ARITHMETIC_VALUES:
            pending.extend(node.operands)
            continue
        contextual = True
        if kind in _CHARACTERISTIC_VALUES:
            if node.of_affected:
                affected = True
            else:
                from_source = True
        elif kind in _SOURCE_VALUES:
            from_source = True
        elif kind not in _PER_OBJECT_VALUES:
            # An unrecognised kind might read anything, so its operands are
            # still walked: a bound this module cannot place must fail closed
            # rather than be answered off the wrong object.
            pending.extend(node.operands)
    return affected, from_source, contextual


# ---------------------------------------------------------------------------
# Finding matching objects
# ---------------------------------------------------------------------------


def find(
    game: Game,
    spec: ObjectFilter,
    *,
    source: ObjectId = NO_OBJECT,
    controller: PlayerId = NO_PLAYER,
    remembered: tuple[ObjectId, ...] = (),
) -> list[GameObject]:
    """Every object matching ``spec``, in a deterministic order.

    Iteration follows zone order, which is stable, rather than the object
    table, which is insertion-ordered but reflects allocation history. Replay
    depends on this being reproducible.
    """
    out: list[GameObject] = []
    for zone in sorted(spec.zones or {Zone.BATTLEFIELD}):
        for obj in _objects_in_zone(game, zone):
            if matches(game, obj, spec, source=source, controller=controller, remembered=remembered):
                out.append(obj)
    if spec.source_only and not out:
        out = _the_source_wherever_it_is(game, spec, source, controller)
    return out


def _the_source_wherever_it_is(
    game: Game, spec: ObjectFilter, source: ObjectId, controller: PlayerId
) -> list[GameObject]:
    """"This spell", "this card", "it" - the source, in whatever zone it is.

    The zones default to the battlefield, so "exile this spell" searched there
    and found nothing: a resolving spell is on the stack (CR 608.2). The live
    source is tried first; failing that, the object it was a moment ago, which
    is what "if it had no -1/-1 counters on it" asks about (CR 603.10a). Only
    a live source counts at all - once it has moved on, CR 400.7 makes it a
    new object the words no longer refer to.
    """
    from dataclasses import replace

    obj = game.objects.get(source)
    if obj is None or not obj.is_live:
        return []
    anywhere = replace(spec, zones=frozenset())
    previous = game.objects.get(obj.previous_id) if obj.previous_id else None
    for candidate in (obj, previous):
        if candidate is not None and matches(
            game, candidate, anywhere, source=source, controller=controller,
            allow_stale=True,
        ):
            return [candidate]
    return []


def _near_top_of_library(game: Game, obj: GameObject, depth: int) -> bool:
    """CR 401.2: a library is ordered, so "the top card" is a real position.

    Checked against the owner's library because that is the only library the
    card is in - "the top card of their library" narrows *which* library via
    the filter's owner constraint, not via this.
    """
    if obj.zone is not Zone.LIBRARY:
        return False
    player = game.player(obj.owner)
    return obj.id in player.library[:depth]


def _objects_in_zone(game: Game, zone: Zone) -> Iterator[GameObject]:
    if zone in (Zone.BATTLEFIELD, Zone.STACK, Zone.EXILE, Zone.COMMAND):
        for object_id in game.zone_list(zone):
            yield game.objects[object_id]
        return
    for player in game.players:
        for object_id in player.zone(zone):
            yield game.objects[object_id]


# ---------------------------------------------------------------------------
# Players
# ---------------------------------------------------------------------------


def resolve_players(
    game: Game,
    spec: PlayerFilter,
    *,
    controller: PlayerId = NO_PLAYER,
    source: ObjectId = NO_OBJECT,
) -> list[PlayerId]:
    """Which players a PlayerFilter refers to, in APNAP order (CR 101.4).

    ``source`` is the object whose ability is asking, for the scopes that
    are read off it ("enchanted player").
    """
    scope = spec.scope

    if scope is PlayerScope.SPECIFIC and spec.specific is not None:
        return [spec.specific]
    if scope is PlayerScope.YOU:
        return [controller] if controller != NO_PLAYER else []
    if scope is PlayerScope.ACTIVE_PLAYER:
        return [game.active_player]
    if scope is PlayerScope.MONARCH:
        return [p.id for p in game.players if p.is_monarch and not p.has_lost]
    if scope is PlayerScope.ENCHANTED_PERMANENT_CONTROLLER:
        # The controller of the permanent the source is attached to.
        attachment = game.objects.get(source)
        host = game.objects.get(attachment.attached_to) if attachment is not None else None
        if host is None or host.zone is not Zone.BATTLEFIELD:
            return []
        return [host.controller]
    if scope is PlayerScope.PLAYER_CHOSEN_ON_ENTERING:
        return []  # the TypeScript engine's: this one records no such choice
    if scope is PlayerScope.ENCHANTED_PLAYER:
        # CR 303.4b: the player the source Aura is attached to.
        aura = game.objects.get(source)
        if aura is None or aura.attached_player == NO_PLAYER:
            return []
        return [] if game.player(aura.attached_player).has_lost else [aura.attached_player]
    if scope in (PlayerScope.EACH_OPPONENT, PlayerScope.OPPONENT, PlayerScope.TARGET_OPPONENT):
        return [p for p in game.apnap_order() if p != controller]
    if scope is PlayerScope.EACH_PLAYER:
        return game.apnap_order()
    if scope in (PlayerScope.CONTROLLER_OF, PlayerScope.OWNER_OF):
        obj = game.objects.get(spec.reference)
        if obj is None:
            return []
        return [obj.controller if scope is PlayerScope.CONTROLLER_OF else obj.owner]
    return []


def has_inset(game, obj, subtype: str) -> bool:
    """CR 715.2a, 720.2a: whether the object "has an Adventure" or "has an
    Omen" - a face of its card, other than the front, with that subtype.

    Asked of the card rather than the current characteristics, because the
    rule says it has one "even if the object currently doesn't use them".
    CR 715.2b, 720.2b: the inset is part of the copiable values, so a
    permanent copying an adventurer card has an Adventure too - the card
    asked is the one the latest copy effect on it copied (CR 613.2, layer
    1a), followed through copies of copies. A face-down permanent's copiable
    values list no such thing (CR 708.2), so it has none.
    """
    from ..cr600_spells_and_abilities.effects import EffectKind

    seen: set = set()
    while obj is not None and obj.id not in seen:
        seen.add(obj.id)
        if obj.face_down:
            return False
        copying = [
            ce
            for ce in game.continuous_effects
            if ce.source == obj.id and ce.effect.kind is EffectKind.COPY_PERMANENT
        ]
        if not copying:
            break
        latest = max(copying, key=lambda ce: ce.timestamp)
        obj = game.objects.get(latest.effect.copy_source)
    if obj is None:
        return False
    faces = getattr(obj.card, "faces", ())
    return any(subtype in face.type_line.subtypes for face in faces[1:])


_OWN_ZONES = frozenset({Zone.HAND, Zone.GRAVEYARD, Zone.LIBRARY})


def _cast_from(obj, zones) -> bool:
    """Whether the spell was cast from one of these zones; a hand, graveyard
    or library its caster's own (CR 400.3: the owner's)."""
    zone = obj.cast_from
    if zone is None or zone not in zones:
        return False
    return zone not in _OWN_ZONES or obj.owner == obj.controller


def _has_x(chars) -> bool:
    """Whether an {X} is among the mana cost's symbols (CR 107.3)."""
    return any(sym.text.upper() == "{X}" for sym in chars.mana_cost.symbols)


def _names(name: str) -> set[str]:
    """CR 201.2a: an object's names; a split card has both halves' (CR 709.4)."""
    return {part.strip() for part in name.split("//") if part.strip()} if name else set()


def _creature_types(chars) -> frozenset[str] | None:
    """An object's creature types (CR 205.3m); None for every one -
    changeling (CR 702.73a). TS `creatureTypesFor`."""
    if chars.has_keyword("Changeling"):
        return None
    return frozenset(chars.type_line.creature_types())


def _attacks(game, obj, whom: str, controller, that_player) -> bool:
    """Whether it attacks this player, or also a planeswalker of theirs
    (CR 508.6): ``ObjectFilter.attacks``."""
    combat = getattr(game, "combat", None)
    if combat is None or obj.id not in combat.attacking:
        return False
    attacked = combat.attacking[obj.id]
    who, _, theirs = whom.partition(" or ")
    if who in ("you", "yours") and attacked != controller:
        return False
    if who == "opponents" and attacked == controller:
        return False
    if who == "that player" and attacked != that_player:
        return False
    if obj.id not in combat.attacking_permanent:
        return who != "yours"
    planeswalker = game.objects.get(combat.attacking_permanent[obj.id])
    return bool(theirs or who == "yours") and planeswalker is not None and characteristics_of(game, planeswalker).is_type(CardType.PLANESWALKER)


def _blocks(game, obj, whom: str, source, remembered) -> bool:
    """Whether it blocks this attacking creature (CR 509.1h): ``ObjectFilter.blocks``."""
    combat = getattr(game, "combat", None)
    if combat is None:
        return False
    if whom == "host":
        attachment = game.objects.get(source)
        attackers = (attachment.attached_to,) if attachment is not None else ()
    else:
        attackers = remembered if whom == "it" and remembered else (source,)
    return any(attacker in combat.blocking.get(obj.id, ()) for attacker in attackers)


def _in_common(game, obj, chars, spec, source, controller, remembered) -> bool:
    """Whether ``obj`` has what ``spec.shares`` names in common with another
    object that is one of ``spec.shares_with``. TS `inCommon`."""
    for reference in spec.shares_with:
        # An object has everything in common with itself, unless told apart:
        # "each *other* creature that shares ... with it", "*another* creature".
        if reference.remembered:
            apart = spec.other_than_source
            others = [game.objects[i] for i in remembered if i in game.objects]
        else:
            apart = reference.other_than_source
            others = find(game, replace(reference, other_than_source=False), source=source, controller=controller)
        for other in others:
            if not (apart and other.id == obj.id) and _shares(spec.shares, chars, game.characteristics(other)):
                return True
    return False


def _shares(quality: str, mine, theirs) -> bool:
    if quality == "name":
        return bool(_names(mine.name) & _names(theirs.name))
    if quality == "color":
        return bool(mine.colors & theirs.colors)
    if quality == "card type":
        return bool(mine.type_line.types & theirs.type_line.types)
    if quality == "creature type":
        a, b = _creature_types(mine), _creature_types(theirs)
        if a is None or b is None:
            return bool(a is None and b is None or (b if a is None else a))
        return bool(a & b)
    if quality == "land type":
        return bool(_land_types(mine) & _land_types(theirs))
    return False


def _land_types(chars) -> frozenset[str]:
    from ..cr200_parts_of_a_card.cr205_typeline import active_registry

    types_for = active_registry().types_for
    return frozenset(s for s in chars.type_line.subtypes if types_for(s) & CardType.LAND)


def _name_in_graveyard(game, obj, chars) -> bool:
    """Whether a card in ``obj``'s controller's graveyard has a name in
    common with it (CR 201.2a); an object with no name has none in common.
    TS `nameInGraveyard`."""
    mine = _names(chars.name)
    if not mine:
        return False
    for card_id in game.player(obj.controller).graveyard:
        card = game.objects.get(card_id)
        if card is not None and card.id != obj.id and mine & _names(game.characteristics(card).name):
            return True
    return False

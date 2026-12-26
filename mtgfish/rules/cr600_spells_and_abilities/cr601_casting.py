"""Casting spells and activating abilities (CR 601, 602, 605).

CR 601.2 lays out casting as a strict sequence, and the order is not
decorative:

  a. move the card to the stack
  b. choose modes, and how to divide or distribute
  c. choose targets
  d. divide any division among targets
  e. (choices that depend on targets)
  f. determine the total cost
  g. activate mana abilities
  h. pay the total cost
  i. the spell has been cast

Targets are chosen *before* the cost is known (c before f), which is why a
spell whose cost depends on its target is possible at all. Mana abilities are
activated only after the cost is known (g after f), which is why you cannot be
forced to float mana you turn out not to need. And if any step cannot be
completed, the whole cast is rewound as though it never happened (CR 601.2h) -
not partially undone.

Mana abilities are the other trap: they do not use the stack, cannot be
responded to, and may be activated during cost payment (CR 605.3).
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..cr100_game_concepts.cr106_mana import ManaCost, find_payment
from ..cr100_game_concepts.cr118_costs import (
    EXILE_ZONES,
    CostComponent,
    CostKind,
    TotalCost,
    required_amount,
)
from ..kernel.enums import Zone
from ..kernel.events import Event, EventKind
from ..kernel.gameobject import GameObject
from ..kernel.ids import NO_OBJECT, NO_PLAYER, ObjectId, PlayerId
from .abilities import Ability, AbilityKind
from .effects import Effect, EffectKind

if TYPE_CHECKING:
    from ..cr100_game_concepts.cr117_priority import Action
    from ..kernel.game import Game


class CastError(RuntimeError):
    """A cast or activation that could not legally be completed.

    Raised rather than returned because CR 601.2h requires the whole attempt to
    be rewound, and an exception is the honest way to say "none of that
    happened".
    """


# ---------------------------------------------------------------------------
# Playing a land (CR 305, 116.2a)
# ---------------------------------------------------------------------------


def play_land(game: Game, player_id: PlayerId, action: Action) -> bool:
    """Play a land (CR 305.1).

    A special action: it uses no stack, cannot be responded to, and happens
    immediately. Legal only when the player has priority during their own main
    phase with an empty stack, and only within their land allowance.
    """
    player = game.player(player_id)
    obj = game.objects.get(action.source)
    if obj is None:
        raise CastError("no such card")
    if player.lands_played >= player.max_lands:
        raise CastError("land drop already used this turn")
    # CR 101.2: "players can't play lands" stops a land played by an effect
    # as well as the land drop offered at priority.
    from ..cr500_turn_structure.restrictions import Act, prohibited

    if prohibited(game, Act.PLAY_LAND, obj=obj, player=player_id) is not None:
        raise CastError("an effect prohibits playing that land")

    played_from = obj.zone  # "play a land from exile" asks where it was played from
    permanent = game.move_object(obj, Zone.BATTLEFIELD, to_player=player_id)
    permanent.controller = player_id
    # CR 712.12: an MDFC played as a land enters with the chosen face up.
    permanent.face_index = action.face_index
    game.invalidate_characteristics()
    player.lands_played += 1
    game.log.record(game, f"{player.name} plays {permanent}", kind="land", player=player_id)
    game.emit(
        Event(EventKind.LAND_PLAYED, object_id=permanent.id, player=player_id, from_zone=played_from)
    )
    return True


# ---------------------------------------------------------------------------
# Casting (CR 601.2)
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class CastAttempt:
    """Bookkeeping for a cast in progress, so it can be rewound cleanly."""

    game: Game
    player: PlayerId
    original_zone: Zone
    original_owner: PlayerId
    stack_object: GameObject | None = None
    paid_mana: bool = False


#: Keywords whose alternative cost casts the card face down (CR 702.36a morph,
#: 702.37a megamorph, 702.168a disguise). Cloak and manifest put cards onto the
#: battlefield face down without casting, so they are not here.
FACE_DOWN_CAST_KEYWORDS = frozenset({"Morph", "Megamorph", "Disguise"})


def _is_face_down_cast(game: Game, spell: GameObject, action: Action) -> bool:
    if action.alternative_cost < 0:
        return False
    alternative = chosen_alternative_cost(game, spell, action)
    return alternative is not None and alternative.keyword in FACE_DOWN_CAST_KEYWORDS


def cast_spell(game: Game, player_id: PlayerId, action: Action) -> GameObject:
    """Cast a spell, following CR 601.2 exactly."""
    card_object = game.objects.get(action.source)
    if card_object is None:
        raise CastError("no such card")

    origin_zone = card_object.zone
    from_command_zone = origin_zone is Zone.COMMAND
    # CR 601.3: a player may begin to cast a spell only if nothing prohibits
    # it. Asked here, and not only of the casts offered at priority, so that
    # Silence or Drannith Magistrate also stops a cascade, a discover, or a
    # card cast by another spell's instruction - the casts those cards are
    # most often printed against.
    from ..cr500_turn_structure.restrictions import Act, prohibited

    if prohibited(game, Act.CAST_SPELL, obj=card_object, player=player_id) is not None:
        raise CastError("an effect prohibits casting that spell")

    # CR 601.2b: an alternative cost offered by a granted ability is read off
    # the card before CR 400.7 separates the spell from the grant.
    offered = chosen_alternative_cost(game, card_object, action)
    # 601.2a: move the card to the stack. It becomes a spell there.
    spell = game.move_object(card_object, Zone.STACK, to_player=player_id)
    spell.controller = player_id
    # CR 112.2, 110.2b: also of the permanent it becomes, whoever owns the card.
    spell.base_controller = player_id
    spell.cast_from = origin_zone
    # CR 601.2: this spell was cast - which a copy put on the stack was not
    # (CR 707.10), and a copy cast as CR 707.12 allows was.
    spell.was_cast = True
    spell.alternative_cost_offered = offered
    # CR 702.103b: as a spell cast bestowed is put onto the stack it becomes
    # an Aura with enchant creature - before its target is chosen.
    chosen_alternative = offered or chosen_alternative_cost(game, card_object, action)
    if chosen_alternative is not None and chosen_alternative.keyword.lower() == "bestow":
        spell.bestowed = True
        game.invalidate_characteristics()
    # CR 118.5: permission to cast "without paying its mana cost" is given to
    # the card before it moves, and CR 400.7 makes the spell a new object. Not
    # carried over, every cascade, suspend and discover cast was charged its
    # full mana cost - and abandoned when the mana was not there.
    spell.cast_without_paying = card_object.cast_without_paying
    # CR 722.3c: casting a prepare copy unprepares its permanent at 601.2i;
    # it is recorded now and rewound with the cast if the cast fails.
    prepared_by = card_object.prepare_copy_of
    # CR 702.162a, 712.8c: a card cast converted is a spell with its back
    # face up.
    from ..cr700_additional_rules.cr702_cost_keyword_rules import cast_face_index

    spell.face_index = cast_face_index(spell, offered, action.face_index)
    # CR 715.3, 718.3, 720.3: the alternative characteristics apply because
    # the player chose them as the card was played, so the choice is recorded
    # now and read later - above all by CR 715.3d and CR 720.3d, which send
    # the spell somewhere other than the graveyard.
    from ..cr300_card_types.cr300_card_types import cast_mode_for_face

    spell.cast_mode = int(cast_mode_for_face(spell, action.face_index))
    # The face was chosen after the move, and anything that looked at the
    # board as the spell arrived saw it as its front face.
    spell.invalidate()
    game.invalidate_characteristics()

    # CR 702.36a: a morph spell is cast *face down*, as a 2/2 with no
    # characteristics of its own. That has to be true from the moment it hits
    # the stack, because CR 708.2 says the face-down spell's characteristics
    # are what everything - cost, targets, "can't be countered" - is judged
    # against.
    if _is_face_down_cast(game, spell, action):
        spell.face_down = True
        # CR 702.168a: which keyword it was decides what the face-down spell
        # is - a disguised one has ward {2}.
        spell.face_down_by = chosen_alternative_cost(game, spell, action).keyword
        spell.invalidate()
        game.invalidate_characteristics()

    # CR 601.2h: a cast that cannot be completed is rewound, mana abilities
    # included. Without this the log said "the game state is unchanged" while
    # the lands tapped along the way stayed tapped and their mana floated.
    checkpoint = _mana_checkpoint(game, player_id)
    try:
        # 601.2b: choose modes and X. The caller may have announced the modes
        # already; when it has not, the controller is asked, because a modal
        # spell whose modes nobody chose does nothing at all (CR 700.2).
        # CR 601.2b: optional additional costs are chosen here, and whether
        # they were is a fact the spell carries for the rest of its life -
        # kicker riders read it on resolution. It is recorded before the
        # modes because "If this spell was kicked, choose any number
        # instead" decides how many modes may be chosen.
        # CR 702.33c, 702.157a: one entry per payment, so a cost paid "any
        # number of times" is recorded as often as it was paid and any other
        # optional cost once, however often it was named.
        spell.additional_costs_paid = recorded_payments(
            game.characteristics(spell), action.additional_costs
        )
        # CR 702.174a: promising a gift chooses the opponent it goes to.
        from ..cr700_additional_rules.cr702_cost_keyword_rules import promise_gift

        promise_gift(game, spell, player_id)
        # CR 702.42a: a paid entwine cost chooses every mode.
        from ..cr700_additional_rules.cr702_paid_costs import entwined_modes

        spell.chosen_modes = entwined_modes(
            game, spell, modal_effect(spell_effects(game, spell))
        ) or choose_modes(
            game, spell, spell_effects(game, spell), player_id,
            announced=action.mode_choices,
        )
        spell.x_value = action.x_value

        # 601.2c-d: choose targets, and divide anything that needs dividing.
        # The caller may have chosen them already - a scripted test does, and
        # so does a bot that has a plan. When it has not, the controller is
        # asked here, because this is the moment the rules say the choice
        # happens and because a spell whose targets nobody chose can never be
        # cast at all.
        chosen = action.targets or _ask_for_targets(game, spell, player_id)
        _validate_targets(game, spell, chosen)
        spell.targets = chosen
        _announce_targets(game, spell, player_id)

        # 601.2f: determine the total cost - only now, after targets are set.
        total = compute_total_cost(game, spell, player_id, action, from_command_zone)

        # CR 118.6: an unpayable cost cannot be paid however it is modified.
        if not total.is_payable:
            raise CastError("this spell has no mana cost, so its cost is unpayable")

        # 601.2g-h: activate mana abilities, then pay. A spell being cast
        # "without paying its mana cost" skips only the *mana*: CR 601.2h
        # still charges every additional cost, which is why a cascaded spell
        # with an additional sacrifice still needs something to sacrifice.
        if spell.cast_without_paying:
            total.base = ManaCost(())
            total.increase = 0
            total.reduction = 0
            total.unpayable = False
        _pay(game, player_id, total, spell)
        # CR 601.2g: what was actually spent. Zero means the spell was free,
        # which several cards key off - and which is not the same as a cost
        # that happened to be reduced to nothing on a card with no mana cost.
        if spell.cast_without_paying:
            spell.mana_spent = 0
        _record_alternative_cost(game, spell, action)

    except CastError:
        # 601.2h: an incomplete cast is rewound entirely.
        _restore_mana_checkpoint(game, player_id, checkpoint)
        game.log.record(game, "Cast rewound; the game state is unchanged", kind="rewind")
        game.move_object(spell, origin_zone, to_player=card_object.owner)
        raise

    if spell.is_commander and from_command_zone:
        # CR 903.8: only casts from the command zone increase the tax.
        game.player(player_id).record_commander_cast(game.commander_identity(spell.id))
        game.emit(
            Event(EventKind.COMMANDER_CAST, object_id=spell.id, player=player_id)
        )

    if prepared_by != NO_OBJECT:
        from ..cr700_additional_rules.cr722_preparation import become_unprepared

        become_unprepared(game, prepared_by)

    game.log.record(game, f"{game.player(player_id).name} casts {spell}", kind="cast",
                    player=player_id)
    # CR 731.2 counts spells cast during a turn to decide the day/night flip.
    game.spells_cast_this_turn += 1
    # 601.2i: the spell has been cast; only now do cast triggers fire.
    game.emit(Event(EventKind.CAST_SPELL, object_id=spell.id, player=player_id))
    # CR 702.56a: replicate's cast trigger, counted from the payments.
    from ..cr700_additional_rules.cr702_paid_costs import put_cast_triggers

    put_cast_triggers(game, spell)
    return spell


def chosen_alternative_cost(game: Game, spell: GameObject, action: Action):
    """CR 601.2b: the alternative cost chosen as the spell was proposed.

    CR 118.9a allows at most one, so this is one or ``None``.
    """
    if spell.alternative_cost_offered is not None:
        return spell.alternative_cost_offered
    # CR 702.37c: a morph spell is face down on the stack before its cost is
    # determined, and the face-down spell has no abilities - the {3} it pays
    # is the card's morph ability, read from the card.
    chars = game.printed_characteristics(spell) if spell.face_down else game.characteristics(spell)
    available = chars.alternative_costs
    if 0 <= action.alternative_cost < len(available):
        return available[action.alternative_cost]
    return None


def _record_alternative_cost(game: Game, spell: GameObject, action: Action) -> None:
    """Remember how the spell was paid for, for the rest of its life.

    "If its sneak cost was paid" (CR 601.2b) and CR 702.190b's arrival both
    ask about the payment after it is over.
    """
    alternative = chosen_alternative_cost(game, spell, action)
    if alternative is None:
        return
    spell.alternative_cost_paid = alternative.keyword
    if alternative.enters_tapped_and_attacking:
        spell.enters_tapped_and_attacking = True
        spell.enters_attacking_like = tuple(spell.cost_paid_objects)


def compute_total_cost(
    game: Game,
    spell: GameObject,
    player_id: PlayerId,
    action: Action,
    from_command_zone: bool = False,
) -> TotalCost:
    """CR 601.2f: mana cost, plus additional costs and increases, then reductions.

    The order matters. Applying reductions before increases would let a
    "spells cost {1} more" tax be dodged by a "costs {1} less" effect that
    should have run out first.
    """
    chars = game.characteristics(spell)

    alternative = chosen_alternative_cost(game, spell, action)

    if alternative is not None and alternative.pays_mana_cost:
        # CR 702.133a: the mana cost is paid as usual and the permission's
        # own cost is added to it.
        total = TotalCost(base=chars.mana_cost, x_value=action.x_value)
        total.unpayable = not chars.has_mana_cost
        total.base = total.base.plus(alternative.cost.mana_component)
        for component in alternative.cost.non_mana_components:
            total.add_additional(component)
    elif alternative is not None:
        # CR 118.9c: this replaces what must be *paid*, not the spell's mana
        # cost. Anything that later asks for the mana cost still sees the
        # printed one.
        total = TotalCost(
            base=alternative.cost.mana_component,
            x_value=action.x_value,
            is_alternative=True,
        )
        for component in alternative.cost.non_mana_components:
            total.add_additional(component)
        if alternative.keyword.lower() == "emerge":
            # CR 702.119a: reduced by the sacrificed creature's mana value.
            from ..cr700_additional_rules.cr702_paid_costs import apply_emerge

            apply_emerge(game, spell, player_id, total)
    else:
        total = TotalCost(base=chars.mana_cost, x_value=action.x_value)
        # CR 118.6: no mana cost at all is an *unpayable* cost, not zero. Only
        # an alternative cost can make such a spell castable (CR 118.6a).
        total.unpayable = not chars.has_mana_cost

    # CR 118.8a: any number of additional costs, mandatory ones always, and
    # optional ones as announced. CR 118.9d applies them to the alternative
    # cost too, so an alternative cost is never a way to dodge a tax.
    payments = recorded_payments(chars, action.additional_costs)
    from ..cr700_additional_rules.cr702_cost_keyword_rules import (
        chosen_cost,
        chosen_mode_costs,
    )

    for index, additional in enumerate(chars.additional_costs):
        for _ in range(_times_charged(spell, additional, index, payments)):
            # CR 601.2f: a cost written as a choice charges the one chosen.
            cost = chosen_cost(game, player_id, additional.cost, spell)
            total.base = total.base.plus(cost.mana_component)
            for component in cost.non_mana_components:
                total.add_additional(component)

    # CR 702.172a: each chosen spree mode adds its cost.
    for cost in chosen_mode_costs(game, spell):
        total.base = total.base.plus(cost.mana_component)
        for component in cost.non_mana_components:
            total.add_additional(component)

    if from_command_zone and spell.is_commander:
        # CR 903.8: {2} for each previous cast of this commander from the
        # command zone.
        total.increase += game.player(player_id).commander_tax(
            game.commander_identity(spell.id)
        )

    for amount in cost_increases(game, spell, player_id):
        total.increase += amount
    for amount in cost_reductions(game, spell, player_id):
        total.reduction += amount

    return total


#: CR 702.56a replicate, 702.33c multikicker, 702.157a squad: optional
#: additional costs that may be paid any number of times, once for each time
#: they are announced.
_PAID_ANY_NUMBER_OF_TIMES = frozenset({"replicate", "multikicker", "squad"})


def recorded_payments(chars, announced) -> tuple[int, ...]:
    """The optional additional costs paid, one index per payment.

    An index announced twice for a cost that may be paid only once is one
    payment, and an index naming no optional cost is none.
    """
    costs = chars.additional_costs
    out: list[int] = []
    for index in announced:
        if not 0 <= index < len(costs) or not costs[index].optional:
            continue
        repeatable = costs[index].keyword.lower() in _PAID_ANY_NUMBER_OF_TIMES
        if index in out and not repeatable:
            continue
        out.append(index)
    return tuple(out)


def _times_charged(
    spell: GameObject, additional, index: int, payments: tuple[int, ...]
) -> int:
    """How many times an additional cost is part of this spell's total cost."""
    keyword = additional.keyword.lower()
    if keyword == "escalate":
        # CR 702.120a: once for each mode beyond the first. Not a choice: it
        # is charged whether or not it was announced.
        return max(0, len(spell.chosen_modes) - 1)
    if not additional.optional:
        return 1
    # CR 601.2f: charged once for each payment, as the spell records them.
    return payments.count(index)


def _matches_being_cast(game, spell, effect, obj) -> bool:
    """Whether a cost modification applies to the spell about to be cast.

    The filter comes from a phrase like "artifact spells you cast", and the
    word "spells" pins it to the stack - but the cost is worked out while the
    card is still in hand, so the zone check rejected everything and every
    cost modifier in the format did nothing. The zone is dropped here: a
    modification is about what is being cast, not about where it is standing
    while the question is asked.
    """
    from dataclasses import replace as _replace

    from ..kernel.matching import matches

    if effect.targets is None:
        return True
    spec = _replace(effect.targets, zones=frozenset())
    return matches(game, spell, spec, source=obj.id, controller=obj.controller)


def as_it_would_be_cast(game: Game, card: GameObject, chars):
    """``chars`` with the abilities the card will have as a spell.

    CR 601.2a-b: the card is on the stack before its costs are announced, so
    "each red or green instant or sorcery spell you cast has conspire" is
    already giving it conspire when the conspire cost is chosen. Asked of a
    card that is still in hand or elsewhere, which a grant aimed at spells on
    the stack does not reach until it moves; read here with the zone dropped,
    as cost modifications are.
    """
    from .abilities import AbilityKind
    from .effects import EffectKind

    if card.zone is Zone.STACK:
        return chars
    granted: list = []
    for obj in game.permanents():
        for ability in game.characteristics(obj).abilities:
            if ability.kind is not AbilityKind.STATIC or ability.unparsed:
                continue
            for effect in ability.effects:
                if (
                    effect.kind is not EffectKind.GRANT_ABILITY
                    or effect.targets is None
                    or Zone.STACK not in effect.targets.zones
                    or not _matches_being_cast(game, card, effect, obj)
                ):
                    continue
                if not ability.static_condition.is_always:
                    from ..kernel.conditions import holds

                    if not holds(
                        game, ability.static_condition, source=obj.id, controller=obj.controller
                    ):
                        continue
                granted.extend(effect.granted_abilities)
                granted.extend(
                    Ability(AbilityKind.STATIC, keyword=word, text=word)
                    for word in effect.keywords
                )
    if not granted:
        return chars
    return chars.with_abilities(chars.abilities + tuple(granted))


def _cost_deltas(game: Game, spell: GameObject, player_id: PlayerId) -> list[int]:
    """Every cost modification that applies to this spell, as signed amounts.

    Evaluated rather than read off ``amount.constant``, because the amount is
    frequently a count of something: "costs {1} less for each artifact you
    control". A COUNT value has a constant of zero, so reading the constant
    dropped every dynamic modifier in the game - Affinity among them - from
    both the reduction path and the increase path at once.

    Negative is cheaper, matching the rest of the engine.
    """
    from ..cr100_game_concepts.cr106_mana import ManaCost
    from ..kernel.conditions import holds
    from ..kernel.values import evaluate
    from .effects import EffectKind

    out: list[int] = []
    # The spell itself is included, not just the battlefield. Affinity,
    # Improvise and every "this spell costs {1} less for each ..." are static
    # abilities *of the card being cast*, which is in hand or on the stack -
    # so a scan of permanents saw none of them and they did nothing at all.
    for obj in [*game.permanents(), spell]:
        for ability in game.characteristics(obj).abilities:
            if ability.kind is not AbilityKind.STATIC or ability.unparsed:
                continue
            for effect in ability.effects:
                if effect.kind is not EffectKind.MODIFY_COST:
                    continue
                if not _matches_being_cast(game, spell, effect, obj):
                    continue
                if not holds(  # CR 611.3a
                    game, ability.static_condition, source=obj.id, controller=obj.controller
                ):
                    continue
                amount = evaluate(
                    game, effect.amount, source=obj.id, controller=obj.controller
                )
                if effect.mana_produced:
                    # "{U}{U} less": counted as that much generic mana here
                    # (CR 118.7a says only the colours); the TypeScript engine
                    # takes the colours themselves.
                    amount *= ManaCost.parse("".join(effect.mana_produced)).mana_value
                if amount:
                    out.append(amount)
    return out


def cost_increases(game: Game, spell: GameObject, player_id: PlayerId) -> list[int]:
    """Generic mana added by "spells cost {N} more" effects."""

    return [amount for amount in _cost_deltas(game, spell, player_id) if amount > 0]


def cost_reductions(game: Game, spell: GameObject, player_id: PlayerId) -> list[int]:
    return [
        -amount for amount in _cost_deltas(game, spell, player_id) if amount < 0
    ]


# ---------------------------------------------------------------------------
# Modes (CR 700.2)
# ---------------------------------------------------------------------------


def modal_effect(effects) -> Effect | None:
    """The modal instruction among these effects, or None if there is none.

    CR 700.2: the modes are the children of that instruction. The first one
    found is the object's mode choice: the resolver runs one list of chosen
    indices, so one list is what is chosen.
    """
    for effect in effects:
        for node in effect.walk():
            if node.kind is EffectKind.CHOOSE_MODE and node.children:
                return node
    return None


def _modes_chosen_already(game: Game, modal: Effect) -> set | None:
    """Where the choices of "choose one that hasn't been chosen [this turn]"
    are remembered; ``None`` for a header without those words."""
    if modal.modes_unchosen == 0:
        return None
    return game.modes_chosen_this_turn if modal.modes_unchosen == 2 else game.modes_chosen


def note_chosen_modes(game: Game, source_id, effects, chosen) -> None:
    """The modes chosen as an ability is put on the stack: chosen from then
    on, whatever becomes of it (Demonic Pact, Monument to Endurance)."""
    modal = modal_effect(effects) if chosen else None
    spent = _modes_chosen_already(game, modal) if modal is not None else None
    if spent is not None:
        spent.update((source_id, index, modal.text) for index in chosen)


def legal_modes(
    game: Game, source: GameObject | None, modal: Effect, player_id: PlayerId, source_id=None
) -> list[int]:
    """Which modes may be chosen (CR 700.2a, 700.2b).

    A mode whose targets cannot all be supplied is off the menu entirely -
    it is not chosen and then fizzled, it cannot be chosen at all.
    """
    chosen: list[int] = []
    spent = _modes_chosen_already(game, modal)
    if source is not None:
        source_id = source.id
    for index, mode in enumerate(modal.children):
        if spent is not None and (source_id, index, modal.text) in spent:
            continue
        if _mode_is_choosable(game, source, mode, player_id):
            chosen.append(index)
    return chosen


def _mode_is_choosable(
    game: Game, source: GameObject | None, mode: Effect, player_id: PlayerId
) -> bool:
    for node in mode.walk():
        if not node.is_targeted:
            continue
        if node.target_optional or (
            node.targets is not None and node.targets.includes_players
        ):
            # "Up to one target" is satisfiable with none, and a player is
            # always there to be targeted (CR 115.4).
            continue
        if source is not None:
            if not _candidates_for(game, source, node, player_id):
                return False
            continue
        # The source is gone and nothing kept it - a dies-trigger outlives its
        # creature - so there is no protection to check against it and the
        # filters alone decide.
        from ..kernel.matching import find

        if node.targets_a_player:
            if not _targetable_players(game, node.players, player_id):
                return False
            continue
        if not find(game, node.targets, controller=player_id):
            return False
    return True


def mode_budget(modal: Effect) -> int:
    """How much this instruction may spend on modes (CR 700.2, 700.2i).

    "Choose one" is the overwhelming majority and the default; an instruction
    that asks for a fixed larger number says so in its amount, and a pawprint
    spell's "up to five {P} worth" says five.
    """
    amount = modal.amount
    if amount.is_constant and amount.constant > 0:
        return amount.constant
    return 1


def mode_floor(modal: Effect) -> int:
    """The fewest modes an up-to choice may take (CR 700.2).

    CR 702.172a: a spree spell is "choose one or more", so a modal effect
    whose modes carry costs takes at least one however its header reads.
    """
    return max(modal.modes_at_least, 1 if modal.mode_costs else 0)


def mode_weight(modal: Effect, index: int) -> int:
    """What choosing this mode costs against the budget (CR 700.2i).

    One, unless the card printed pawprints. An ordinary bulleted mode and a
    single-pawprint mode are the same thing, which is why this is one
    mechanism and not two.
    """
    weights = modal.mode_weights
    if index < len(weights) and weights[index] > 0:
        return weights[index]
    return 1


#: Retained under its old name: "count" was right while every mode cost one.
def mode_count(modal: Effect) -> int:
    return mode_budget(modal)


def choose_modes(
    game: Game,
    source: GameObject | None,
    effects,
    player_id: PlayerId,
    *,
    announced: tuple[int, ...] = (),
    source_id: int = 0,
) -> tuple[int, ...]:
    """Choose the mode(s) of a modal object as it goes on the stack.

    One implementation for all three routes into the stack: a spell announced
    at CR 601.2b, an activated ability at CR 602.2b, and a triggered ability
    at CR 603.3c. They differ only in what the caller does with an empty
    result, which means no mode could legally be chosen (CR 700.2b).

    ``announced`` is a choice the caller already made - a scripted action, or
    a bot with a plan. It is filtered for legality like any other, because
    CR 700.2a forbids an illegal mode however it was arrived at.
    """
    modal = modal_effect(effects)
    if modal is None:
        return ()
    identifier = source.id if source is not None else source_id
    modal = _upgraded_header(game, modal, identifier, player_id)
    available = legal_modes(game, source, modal, player_id, identifier)
    if not available:
        return ()

    budget = mode_budget(modal)
    if announced:
        return _cleaned_modes(announced, available, modal, budget)

    agent = game.agent_for(player_id)
    chooser = getattr(agent, "choose_modes", None)
    if chooser is None:
        # No agent, or one that predates this hook. A mode has to be chosen
        # where a legal one exists, so the engine makes the deterministic
        # choice itself rather than letting the object resolve as a no-op.
        return _cleaned_modes((), available, modal, budget)
    # The agent is handed each choosable mode with its index, its effect and
    # what it costs against the budget (CR 700.2i), so it can weigh both what
    # the mode does and what it is spending; the index is what it returns.
    options = [
        (index, modal.children[index], mode_weight(modal, index))
        for index in available
    ]
    return _cleaned_modes(
        chooser(game, player_id, identifier, options, budget),
        available,
        modal,
        budget,
    )


def _upgraded_header(
    game: Game, modal: Effect, source_id: int, player_id: PlayerId
) -> Effect:
    """The header in force as the modes are chosen (CR 700.2, 601.2b).

    "Choose one. If you control a commander as you cast this spell, you may
    choose both instead" is asked now, while the spell is being cast or the
    ability put on the stack; once chosen, the modes stay chosen whatever
    happens to the condition afterwards (Jeska's Will's rulings).
    """
    if not modal.modes_instead:
        return modal
    from dataclasses import replace

    from ..kernel.conditions import holds
    from ..kernel.query import Value

    condition, budget, up_to, at_least = modal.modes_instead
    if not holds(game, condition, source=source_id, controller=player_id):
        return modal
    return replace(
        modal,
        amount=Value.of(budget),
        modes_up_to=up_to,
        modes_at_least=at_least,
        modes_instead=(),
    )


def _cleaned_modes(
    picked, available: list[int], modal: Effect, budget: int
) -> tuple[int, ...]:
    """Whatever was asked for, reduced to a legal choice.

    CR 700.2i makes this a budget rather than a count: each mode costs its
    pawprint weight, the total may not exceed the budget, and CR 700.2d
    decides whether a mode may be taken twice - normally not, unless the card
    says so in so many words.

    An illegal, repeated or unaffordable choice is dropped rather than obeyed.
    A choice that comes up short is topped up only when the instruction is not
    "up to": CR 700.2 requires a mode to be chosen where a legal one exists,
    while CR 700.2i's ceiling may be left unspent.
    """
    legal = set(available)
    kept: list[int] = []
    spent = 0
    for index in picked or ():
        if index not in legal:
            continue
        if not modal.modes_may_repeat and index in kept:
            continue
        cost = mode_weight(modal, index)
        if spent + cost > budget:
            continue
        kept.append(index)
        spent += cost
    floor = mode_floor(modal)
    if modal.modes_up_to and len(kept) >= floor:
        return tuple(kept)
    for index in available:
        if modal.modes_up_to and len(kept) >= floor:
            # CR 700.2: "choose one or more" is topped up to its floor of
            # one, not to its ceiling - the rest was the player's to decline.
            break
        if not modal.modes_may_repeat and index in kept:
            continue
        cost = mode_weight(modal, index)
        if spent + cost > budget:
            continue
        kept.append(index)
        spent += cost
    return tuple(kept)


def targeted_nodes(effects, chosen_modes: tuple[int, ...] | None = None) -> list:
    """Targeted effect nodes, in the order the resolver will reach them.

    Order is the contract: targets are supplied as one tuple per targeting
    effect and handed out in execution order, so a slot kept for a mode that
    never runs would shift every later effect onto the wrong target.
    CR 700.2c: an unchosen mode's targets are not chosen at all, so its nodes
    are left out.

    ``None`` means no choice has been made yet - which is the question
    legality asks of a card in hand - and then every mode is included.

    An instruction that shares the target of the one before it
    (``Effect.same_target``: one word "target", two verbs) holds no slot of
    its own (CR 115.3): there is one choice, and the resolver hands it to
    both.
    """
    out: list = []

    def visit(node) -> None:
        if node.kind is EffectKind.CHOOSE_MODE and node.children and chosen_modes is not None:
            for index in chosen_modes:
                if 0 <= index < len(node.children):
                    visit(node.children[index])
            return
        if node.is_targeted and not node.same_target:
            out.append(node)
        if node.kind in _TRIGGERS_LATER:
            # CR 603.3d, 603.7: a "when you do" ability or a delayed one has
            # its targets chosen as it goes on the stack, not now.
            return
        for child in node.children + node.otherwise:
            visit(child)

    for effect in effects:
        visit(effect)
    return out


#: Instructions that set up a triggered ability of its own.
_TRIGGERS_LATER = frozenset({EffectKind.REFLEXIVE_TRIGGER, EffectKind.DELAYED_TRIGGER})


def spell_effects(game: Game, spell: GameObject) -> list:
    """The effects of a spell's spell abilities (CR 113.6a)."""
    return [
        effect
        for ability in game.characteristics(spell).abilities
        if ability.kind is AbilityKind.SPELL
        for effect in ability.effects
    ]


# ---------------------------------------------------------------------------
# Targeting (CR 601.2c, 115)
# ---------------------------------------------------------------------------


def targeting_effects(game: Game, spell: GameObject) -> list:
    """The targeted effect nodes of a spell, in announcement order.

    Order is the contract: targets are supplied as one tuple per targeting
    effect, lined up with this list, so anything that builds or reads targets
    has to walk the effects the same way.
    """
    chars = game.characteristics(spell)
    # CR 700.2c: once the modes are chosen, only the chosen ones have targets.
    # Before they are chosen - which is what legality asks of a card in hand -
    # every mode counts.
    nodes = targeted_nodes(spell_effects(game, spell), spell.chosen_modes or None)
    # CR 303.4a: "An Aura spell requires a target, which is defined by its
    # enchant ability." That target is not written as a targeting effect
    # anywhere - it comes from the keyword - so nothing offered it, an Aura
    # was cast with no target at all, and it resolved onto the battlefield
    # attached to nothing for the state-based actions to bin immediately.
    enchant = aura_target_effect(chars)
    if enchant is not None:
        nodes.insert(0, enchant)
    return nodes


def aura_target_effect(chars):
    """The synthetic targeting effect an Aura spell gets from Enchant.

    ``None`` for anything that is not an Aura, or an Aura whose enchant
    ability the parser could not read - those keep the old behaviour rather
    than being made uncastable.

    CR 303.4a, 303.4b: an Aura with "enchant player" or "enchant opponent"
    targets a player; its quality is a player filter rather than an object
    filter.
    """
    from ..kernel.query import PlayerFilter
    from .effects import Effect, EffectKind

    if not chars.has_subtype("Aura"):
        return None
    for ability in chars.abilities:
        if ability.keyword.lower() != "enchant" or ability.quality is None:
            continue
        if isinstance(ability.quality, PlayerFilter):
            return Effect(
                EffectKind.NOTHING,
                players=PlayerFilter(enchantable_scope(ability.quality)),
                is_targeted=True,
                text="enchant",
            )
        return Effect(
            EffectKind.NOTHING,
            targets=ability.quality,
            is_targeted=True,
            text="enchant",
        )
    return None


def enchantable_scope(quality):
    """CR 702.5a: the players an "enchant [player kind]" Aura may enchant, as
    a target scope - opponents of the Aura's controller, or any player."""
    from ..kernel.query import PlayerScope

    opponents = (PlayerScope.OPPONENT, PlayerScope.EACH_OPPONENT, PlayerScope.TARGET_OPPONENT)
    return PlayerScope.TARGET_OPPONENT if quality.scope in opponents else PlayerScope.TARGET_PLAYER


def _candidates_for(
    game: Game, source: GameObject, effect, player_id: PlayerId
) -> list[int]:
    """Everything one targeting effect could legally point at.

    Objects first, then players when the effect allows them (CR 115.4). One
    flat list, because the chooser picks from it and the encoding keeps the
    two apart.
    """
    from ..cr100_game_concepts.actions import player_shielded_from
    from ..kernel.ids import player_target
    from ..kernel.matching import find

    if effect.targets_a_player:
        # "Target player draws two cards": the parser describes a target that
        # can only be a player with ``players`` and no object filter at all.
        # Asking ``find`` about a missing filter crashed the whole run - one
        # Prismari Command in one deck was enough to fail every simulation.
        # "Target player sacrifices a creature" has a filter, but it says what
        # the player will sacrifice, not what is targeted (CR 115.1).
        return [
            player_target(pid)
            for pid in _targetable_players(game, effect.players, player_id)
            if not player_shielded_from(game, pid, source, player_id)
        ]

    out = [
        candidate.id
        for candidate in find(
            game, effect.targets, source=source.id, controller=player_id
        )
        # CR 115.5: a spell on the stack is an illegal target for itself.
        if not (candidate.id == source.id and source.zone is Zone.STACK)
        and not _has_protection_from(game, candidate, source)
    ]
    if effect.targets is not None and effect.targets.includes_players:
        out.extend(
            player_target(player.id)
            for player in game.living_players
            # CR 702.16b, 702.11b, 702.18a: a player can have abilities that
            # stop them being targeted.
            if not player_shielded_from(game, player.id, source, player_id)
        )
    return out


def _targetable_players(game: Game, spec, player_id: PlayerId) -> list[PlayerId]:
    """Players a player-only target may point at (CR 115.4).

    "Target opponent" narrows it to opponents; anything else that reached here
    as a target - "target player", or a filter the parser left bare - is any
    player still in the game.
    """
    from ..kernel.query import PlayerScope

    living = [player.id for player in game.living_players]
    scope = getattr(spec, "scope", None)
    if scope in (PlayerScope.TARGET_OPPONENT, PlayerScope.OPPONENT, PlayerScope.EACH_OPPONENT):
        return [pid for pid in living if pid != player_id]
    return living


def _ask_for_targets(game: Game, spell: GameObject, player_id: PlayerId) -> tuple:
    """Ask the controller to choose targets (CR 601.2c).

    The candidate list is built by the engine from each effect's own filter,
    so an agent cannot choose something illegal even if it tries - what it
    returns is intersected with what was offered.
    """
    return choose_targets(game, spell, targeting_effects(game, spell), player_id)


def ability_targeting_effects(
    ability: Ability, chosen_modes: tuple[int, ...] | None = None
) -> list:
    """The targeted effect nodes of one activated or triggered ability."""
    return targeted_nodes(ability.effects, chosen_modes)


def ability_targets_available(
    game: Game, source: GameObject, ability: Ability, player_id: PlayerId
) -> bool:
    """CR 602.2b / 601.2c: an ability needing a target needs a legal one.

    The activated-ability counterpart of legality's check for spells. Without
    it an ability with nothing to point at was offered, chosen, and refused.
    """
    modal = modal_effect(ability.effects)
    if modal is not None and not legal_modes(game, source, modal, player_id):
        # CR 700.2a: one legal mode is enough, and none at all makes the
        # ability unactivatable. Demanding a legal target for every mode
        # would hide a charm behind whichever of its modes had nothing to
        # point at.
        return False
    nodes = targeted_nodes(ability.effects, ())
    for node in nodes:
        if node.target_optional or (
            node.targets is not None and node.targets.includes_players
        ):
            continue
        if not _candidates_for(game, source, node, player_id):
            return False
    if not any(node.distinct_from_earlier_targets for node in nodes):
        return True
    return distinct_targets_available(
        nodes, [_candidates_for(game, source, node, player_id) for node in nodes]
    )


def choose_targets(game: Game, source: GameObject, effects: list, player_id: PlayerId) -> tuple:
    """Targets for a list of targeting effects, one tuple per effect.

    Shared by spells and activated abilities. Abilities used to have no
    chooser at all: an action arrived with no targets and was refused, so a
    bot could never activate anything that targets.
    """
    if not effects:
        return ()

    candidates = [_candidates_for(game, source, effect, player_id) for effect in effects]

    agent = game.agent_for(player_id)
    chooser = getattr(agent, "choose_targets", None)
    if chooser is None:
        picked = tuple((group[0],) if group else () for group in candidates)
    else:
        picked = chooser(game, player_id, source.id, candidates)

    bounds = [
        target_bounds(game, effect, player_id, getattr(source, "x_value", 0))
        for effect in effects
    ]
    return settle_target_choices(
        effects, candidates, picked, fill_required=True, bounds=bounds
    )


def _required(effect) -> bool:
    """Whether a target slot must be filled when anything can fill it."""
    return not effect.target_optional


def distinct_assignment(effects, candidates) -> list | None:
    """One target for each required slot, obeying "another target", or None.

    CR 601.2c: targets must fit the targeting criteria, and "another target
    creature" after an earlier target is a criterion about the earlier
    choices (``Effect.distinct_from_earlier_targets``). Whether a spell with
    such a target can be cast is a joint question: two slots may each have a
    candidate while the only candidate for both is the same creature. Solved
    by a small search - a spell has a handful of targets.
    """
    slots = [
        (index, effect)
        for index, effect in enumerate(effects)
        if _required(effect) and index < len(candidates) and candidates[index]
    ]
    chosen: dict[int, int] = {}

    def place(position: int) -> bool:
        if position == len(slots):
            return True
        index, effect = slots[position]
        earlier = {chosen[i] for i in chosen if i < index}
        for candidate in candidates[index]:
            if effect.distinct_from_earlier_targets and candidate in earlier:
                continue
            # A later "another" slot must not be one this choice collides with.
            if any(
                effects[j].distinct_from_earlier_targets and chosen[j] == candidate
                for j in chosen
                if j > index
            ):
                continue
            chosen[index] = candidate
            if place(position + 1):
                return True
            del chosen[index]
        return False

    if not place(0):
        return None
    return [chosen.get(index) for index in range(len(effects))]


def distinct_targets_available(effects, candidates) -> bool:
    """Whether every required slot can be filled at once (CR 601.2c).

    Slots with no candidate at all are the caller's to judge (a player
    target, an "any target" with players); this answers only whether the
    "another target" slots can be told apart."""
    if not any(effect.distinct_from_earlier_targets for effect in effects):
        return True
    return distinct_assignment(effects, candidates) is not None


def target_bounds(game: Game, effect, controller=NO_PLAYER, x_value: int = 0) -> tuple:
    """How many targets one targeting instruction takes: (fewest, most).

    CR 601.2c, 115.1d: "two target creatures" is exactly two, "up to two"
    is none to two, "any number of target" is none to all; a plain "target"
    is one. ``None`` for "most" is no limit. A player named as the target is
    one player, however many of their objects the instruction acts on.
    """
    spec = effect.targets
    if spec is None or effect.targets_its_player:
        return 1, 1
    if spec.count is None:
        return (spec.fewest, None) if spec.up_to else (1, 1)
    from ..kernel.values import evaluate

    most = max(0, evaluate(game, spec.count, controller=controller, x_value=x_value))
    return (min(spec.fewest, most) if spec.up_to else most), most


def settle_target_choices(
    effects, candidates, picked, *, fill_required: bool, bounds=None
) -> tuple:
    """What an agent chose, cut down to what the rules allow.

    Anything not offered is dropped. CR 115.3: the same object can't be
    chosen twice for one instance of "target". An "another target" slot
    drops anything chosen for an earlier target. With ``fill_required``, a
    required slot left empty is filled deterministically (CR 601.2c) - from
    a joint assignment when the agent's own choices boxed a slot in.
    """
    cleaned: list[tuple] = []
    earlier: set = set()
    for index, effect in enumerate(effects):
        legal = set(candidates[index]) if index < len(candidates) else set()
        offered = tuple(picked[index]) if index < len(picked) else ()
        kept = tuple(
            dict.fromkeys(
                object_id
                for object_id in offered
                if object_id in legal
                and not (effect.distinct_from_earlier_targets and object_id in earlier)
            )
        )
        fewest, most = bounds[index] if bounds is not None and index < len(bounds) else (
            0, None
        )
        if most is not None:
            kept = kept[:most]
        # CR 601.2c: "two target creatures" takes two whenever two can be
        # chosen - an agent that names one has the rest filled for it.
        wanted = max(fewest, 1 if fill_required and _required(effect) else 0)
        if len(kept) < wanted and legal:
            free = [
                object_id
                for object_id in candidates[index]
                if object_id not in kept
                and not (effect.distinct_from_earlier_targets and object_id in earlier)
            ]
            kept = kept + tuple(free[: wanted - len(kept)])
        cleaned.append(kept)
        earlier.update(kept)
    if fill_required and any(
        not kept and _required(effect) and index < len(candidates) and candidates[index]
        for index, (effect, kept) in enumerate(zip(effects, cleaned))
    ):
        assignment = distinct_assignment(effects, candidates)
        if assignment is not None:
            cleaned = [
                (assignment[index],) if assignment[index] is not None else kept
                for index, kept in enumerate(cleaned)
            ]
    return tuple(cleaned)


def check_distinct_targets(effects, targets) -> None:
    """CR 115.3, 601.2c: no object twice for one "target"; nothing chosen
    for an earlier target in an "another target" slot."""
    earlier: set = set()
    for index, effect in enumerate(effects):
        chosen = tuple(targets[index]) if index < len(targets) else ()
        if len(set(chosen)) != len(chosen):
            raise CastError("the same target was chosen twice for one target")
        if effect.distinct_from_earlier_targets and earlier & set(chosen):
            raise CastError("another target must differ from the earlier targets")
        earlier.update(chosen)


def _validate_targets(game: Game, spell: GameObject, targets: tuple) -> None:
    """CR 601.2c: a spell cannot be cast without legal targets for every target
    it requires.

    This is the rule that stops a Doom Blade being cast into an empty board
    just to trigger something. It has to be enforced at announcement, not at
    resolution - the spell never reaches the stack otherwise.
    """
    from ..kernel.matching import matches

    effects = targeted_nodes(spell_effects(game, spell), spell.chosen_modes or None)

    if len(targets) < len(effects):
        raise CastError("not every required target was chosen")
    check_distinct_targets(effects, targets)

    for index, effect in enumerate(effects):
        chosen = targets[index] if index < len(targets) else ()
        # "up to N targets" is a property of the target specification, not of
        # the effect: it is what may be chosen, not what is done with it.
        optional = effect.target_optional
        if not chosen and not optional:
            raise CastError("a required target was not chosen")
        # CR 601.2c: the stated number of targets, no fewer and no more.
        fewest, most = target_bounds(game, effect, spell.controller, spell.x_value)
        if len(chosen) < fewest:
            raise CastError(f"{fewest} targets are required, {len(chosen)} chosen")
        if most is not None and len(chosen) > most:
            raise CastError(f"at most {most} targets may be chosen")
        for object_id in chosen:
            if object_id < 0:
                # A player target (CR 115.4). Players cannot be destroyed or
                # bounced, so the only legality question is whether they are
                # still in the game.
                from ..kernel.ids import target_player

                if game.player(target_player(object_id)).has_lost:
                    raise CastError("that player has left the game")
                from ..cr100_game_concepts.actions import player_shielded_from

                if player_shielded_from(
                    game, target_player(object_id), spell, spell.controller
                ):
                    raise CastError("that player can't be the target of this")
                _check_player_target(game, effect, object_id, spell.controller)
                continue
            if effect.targets_a_player:
                # "Target player sacrifices a creature": the creature is the
                # player's to choose later, and is not what is targeted.
                raise CastError("only a player can be this target")
            candidate = game.objects.get(object_id)
            if candidate is None:
                raise CastError("target no longer exists")
            if effect.targets is not None and not matches(
                game, candidate, effect.targets, source=spell.id, controller=spell.controller
            ):
                raise CastError(f"{candidate} is not a legal target")
            if _has_protection_from(game, candidate, spell):
                raise CastError(f"{candidate} can't be targeted by this spell")


def _check_player_target(game: Game, effect, target: int, controller: PlayerId) -> None:
    """CR 115.1, 601.2c: a player chosen as the target must be one the
    instruction may target - "target opponent" is not you."""
    from ..kernel.ids import target_player

    if effect.targets_a_player and target_player(target) not in _targetable_players(
        game, effect.players, controller
    ):
        raise CastError("that player is not a legal target")


def _announce_targets(game: Game, spell: GameObject, controller: PlayerId) -> None:
    """Emit a TARGETED event for each chosen target (CR 115.1).

    ``spell`` is whatever is on the stack doing the targeting - a spell, or an
    activated or triggered ability, which ward treats alike.

    Ward is a *triggered* ability (CR 702.21a), not a targeting restriction:
    "whenever this becomes the target of a spell or ability an opponent
    controls, counter it unless that player pays [cost]". So becoming a target
    has to be an event something can watch, rather than a check that silently
    forbids the choice.
    """
    for group in spell.targets:
        for object_id in group:
            target = game.objects.get(object_id)
            # Every target, including one's own: "becomes the target of a
            # spell or ability *you control*" is an event too (CR 115.1).
            # Ward's trigger names an opponent's spell itself.
            if target is None:
                continue
            game.emit(
                Event(
                    EventKind.TARGETED,
                    object_id=object_id,
                    player=target.controller,
                    source=spell.id,
                    source_controller=controller,
                )
            )


def _has_protection_from(
    game: Game, target: GameObject, source: GameObject, controller: PlayerId | None = None
) -> bool:
    """Hexproof, shroud, and protection, as they apply to targeting (CR 702.11,
    702.16, 702.18).

    Ward is not here: ward does not stop the target being chosen, it adds a
    cost that must be paid or the spell is countered (CR 702.21).

    ``controller`` is whose spell or ability it is: an ability on the stack
    may have another controller than its source.
    """
    from ..cr100_game_concepts.actions import protected_from
    from ..kernel.matching import matches

    chars = game.characteristics(target)
    if controller is None:
        controller = source.controller
    if chars.has_keyword("Shroud"):
        return True
    from ..cr500_turn_structure.restrictions import targetable_despite_hexproof

    # CR 702.11e: "as though it didn't have hexproof" covers "hexproof from".
    if chars.has_keyword("Hexproof") and target.controller != controller:
        if not targetable_despite_hexproof(game, target, controller):
            return True

    # CR 702.11d: "hexproof from [quality]" only stops sources with it.
    for ability in chars.keyword_abilities("Hexproof from"):
        if target.controller == controller or targetable_despite_hexproof(game, target, controller):
            continue
        if ability.quality is None or matches(game, source, ability.quality):
            return True

    # CR 702.16b: protection from a quality stops targeting by sources with it.
    return protected_from(game, target, source)


# ---------------------------------------------------------------------------
# Paying (CR 601.2g-h)
# ---------------------------------------------------------------------------


def _pay(game: Game, player_id: PlayerId, total: TotalCost, context: GameObject) -> None:
    """Activate mana abilities as needed, then pay the whole cost.

    CR 601.2h: the cost has to be payable in full. A partial payment is not a
    thing, so nothing is spent until the whole plan is known to work.
    """
    player = game.player(player_id)
    mana_cost = total.final_mana()
    helped_with = 0

    # CR 118.3 / 601.2h: a cost is paid in full or not at all. Every non-mana
    # component is checked *before* any mana leaves the pool, or a spell with an
    # unpayable additional cost would spend the mana and then rewind, quietly
    # emptying the pool for free.
    for component in total.additional:
        _check_payable(game, player_id, component, context)

    if mana_cost:
        payment = find_payment(
            player.mana_pool, mana_cost, life_available=player.life, context=context
        )
        if payment is None:
            _tap_for_mana(game, player_id, mana_cost, context)
            payment = find_payment(
                player.mana_pool, mana_cost, life_available=player.life, context=context
            )
        if payment is None and context is not None:
            # CR 702.51a / 702.126a / 702.66a: convoke, improvise and delve
            # let other permanents and cards stand in for mana. As few as
            # will do, with the lands and other sources paying the rest -
            # the helpers alone rarely cover a coloured cost, and tapping
            # for the whole cost first found nothing to tap.
            from .mana_plan import can_produce

            for helped in range(1, helper_capacity(game, context, player_id) + 1):
                if can_produce(game, player_id, mana_cost.reduced_by(helped), context):
                    helped_with = _pay_with_helpers(
                        game, player_id, mana_cost, context, most=helped
                    )
                    _tap_for_mana(game, player_id, mana_cost, context)
                    break
            else:
                # CR 702.51a: a creature pays for a coloured pip of its own
                # colour too, which a generic reduction cannot say. With no
                # mix of helpers and sources found, the helpers pay all they
                # can - colours included - and the sources the rest.
                helped_with = _pay_with_helpers(game, player_id, mana_cost, context)
                _tap_for_mana(game, player_id, mana_cost, context)
            payment = find_payment(
                player.mana_pool, mana_cost, life_available=player.life, context=context
            )
        if payment is None:
            raise CastError(f"cannot pay {mana_cost}")

        # CR 601.2h, 702.51a, 702.66a: the mana actually spent - not what a
        # creature tapped or a card exiled paid "rather than pay that mana".
        if context is not None and context.zone is Zone.STACK:
            context.mana_spent = max(
                0, sum(amount for _, amount in payment.mana) - helped_with
            )
        for kind, amount in payment.mana:
            player.mana_pool.remove(kind, amount)
            # CR 702.44a and "converge": which colours were spent casting it -
            # a spell only, not a permanent paying to turn face up.
            if amount > 0 and context is not None and context.zone is Zone.STACK:
                context.mana_spent_colors |= int(kind.color)
        if payment.life:
            player.lose_life(payment.life)
            # CR 702.150a: each Phyrexian symbol paid with life costs 2.
            if context is not None and context.zone is Zone.STACK:
                context.phyrexian_paid_with_life += payment.life // 2
        game.emit(Event(EventKind.MANA_SPENT, player=player_id, amount=payment.total_mana))

    for component in total.additional:
        _pay_component(game, player_id, component, context)


#: Which keyword draws on which resource, and what each one pays for.
#: (keyword, what it consumes, whether the mana takes the source's colour)
_COST_HELPERS = (
    ("Convoke", "creature", True),
    ("Improvise", "artifact", False),
    ("Delve", "graveyard", False),
)


def _pay_with_helpers(
    game: Game, player_id: PlayerId, cost, context, most: int | None = None
) -> int:
    """Tap or exile things that may stand in for mana.

    Adds the mana to the pool rather than reducing the cost, because that is
    what these keywords do: the spell still owes its full mana value and
    something else pays part of it. Anything that later asks the spell what it
    cost sees the printed number (CR 702.51b).
    """
    from ..cr100_game_concepts.cr106_mana import ManaKind
    from ..kernel.enums import CardType, Zone

    chars = game.characteristics(context) if context is not None else None
    if chars is None:
        return 0

    player = game.player(player_id)
    shortfall = max(0, cost.mana_value - player.mana_pool.total)
    if most is not None:
        shortfall = min(shortfall, most)
    if shortfall <= 0:
        return 0
    paid = 0

    from ..cr100_game_concepts.cr106_mana import ManaSymbolKind
    from ..kernel.enums import Color

    pip_colours = [
        int(symbol.colors)
        for symbol in cost.symbols
        if symbol.kind is ManaSymbolKind.COLORED
    ]
    for keyword, resource, coloured in _COST_HELPERS:
        if not chars.has_keyword(keyword.lower()):
            continue
        sources = [
            source
            for source in _helper_sources(game, player_id, resource)
            if resource == "graveyard"
            or (
                not source.tapped
                and (
                    resource != "creature"
                    or game.characteristics(source).has_type(CardType.CREATURE)
                )
            )
        ]
        colour_of: dict = {}
        if coloured:
            # CR 702.51a: each creature makes the colour of the pip the
            # matching gives it, and those creatures are tapped first.
            masks = [int(game.characteristics(source).colors) for source in sources]
            assigned = colour_matching(masks, pip_colours)
            for source, mask, pip in zip(sources, masks, assigned):
                if pip >= 0:
                    colour_of[source.id] = Color(pip_colours[pip] & mask & -(pip_colours[pip] & mask))
            sources.sort(key=lambda source: source.id not in colour_of)
        for source in sources:
            if shortfall <= 0:
                return paid
            if resource == "graveyard":
                game.move_object(source, Zone.EXILE)
                player.mana_pool.add(ManaKind(), 1)
            else:
                source.tapped = True
                colour = colour_of.get(source.id)
                if colour is None and coloured:
                    colours = list(game.characteristics(source).colors)
                    colour = colours[0] if colours else None
                player.mana_pool.add(ManaKind(colour) if colour else ManaKind(), 1)
            shortfall -= 1
            paid += 1
    return paid


def helper_capacity(game: Game, spell: GameObject, player_id: PlayerId) -> int:
    """How much of a cost convoke, improvise and delve could cover.

    An upper bound, like every other affordability check: over-reporting costs
    a rewound cast, under-reporting hides a legal play entirely.
    """
    # CR 601.2a-b: a convoke or improvise granted to "spells you cast" is the
    # spell's by the time it is paid for.
    chars = as_it_would_be_cast(game, spell, game.characteristics(spell))
    total = 0
    for keyword, resource, _coloured in _COST_HELPERS:
        if chars.has_keyword(keyword.lower()):
            total += len(_helper_sources(game, player_id, resource))
    return total


def colour_matching(helper_colours: list[int], pip_colours: list[int]) -> list[int]:
    """Which coloured pip each helper pays, as a maximum matching.

    CR 702.51a: a convoke creature pays for one coloured mana of one of its
    colours. Handing pips out in order lets a two-colour creature take the
    pip only it and a one-colour creature could pay, and the one-colour
    creature is left with nothing - so legality hid a cast that could be
    made. Returns, per helper, the index of the pip it pays, or -1.
    A spell has a handful of pips and a board a handful of creatures; the
    augmenting-path search is small.
    """
    owner = [-1] * len(pip_colours)

    def place(helper: int, seen: set) -> bool:
        for pip, colours in enumerate(pip_colours):
            if pip in seen or not colours & helper_colours[helper]:
                continue
            seen.add(pip)
            if owner[pip] < 0 or place(owner[pip], seen):
                owner[pip] = helper
                return True
        return False

    for helper in range(len(helper_colours)):
        if helper_colours[helper]:
            place(helper, set())
    assigned = [-1] * len(helper_colours)
    for pip, helper in enumerate(owner):
        if helper >= 0:
            assigned[helper] = pip
    return assigned


def cost_left_for_sources(game: Game, spell: GameObject, player_id: PlayerId, cost):
    """What lands and other mana sources must still make once convoke,
    improvise and delve have paid all they can.

    CR 702.51a: a creature tapped for convoke pays for one generic mana or
    one coloured mana of its own colour; improvise and delve pay generic
    only (702.126a, 702.66a). Coloured pips go to creatures of that colour
    first, and what helpers remain come off the generic part.
    """
    from ..cr100_game_concepts.cr106_mana import ManaCost, ManaSymbolKind
    from ..kernel.enums import CardType

    chars = as_it_would_be_cast(game, spell, game.characteristics(spell))
    helper_colours: list[int] = []
    for keyword, resource, coloured in _COST_HELPERS:
        if not chars.has_keyword(keyword.lower()):
            continue
        for source in _helper_sources(game, player_id, resource):
            if resource != "graveyard":
                if source.tapped:
                    continue
                if resource == "creature" and not game.characteristics(source).has_type(
                    CardType.CREATURE
                ):
                    continue
            helper_colours.append(
                int(game.characteristics(source).colors) if coloured else 0
            )
    pips = [
        index
        for index, symbol in enumerate(cost.symbols)
        if symbol.kind is ManaSymbolKind.COLORED
    ]
    assigned = colour_matching(helper_colours, [int(cost.symbols[i].colors) for i in pips])
    paid = {pips[pip] for pip in assigned if pip >= 0}
    spare = sum(1 for pip in assigned if pip < 0)
    left = tuple(symbol for index, symbol in enumerate(cost.symbols) if index not in paid)
    return ManaCost(left).reduced_by(spare)


def _helper_sources(game: Game, player_id: PlayerId, resource: str):
    """The permanents or cards a helper keyword may draw on, in a stable order.

    Sorted by id so a replay pays for a spell the same way twice.
    """
    from ..kernel.enums import CardType, Zone

    if resource == "graveyard":
        return [
            game.objects[object_id]
            for object_id in list(game.player(player_id).graveyard)
            if object_id in game.objects
        ]

    wanted = CardType.CREATURE if resource == "creature" else CardType.ARTIFACT
    return sorted(
        (
            obj
            for obj in game.permanents(player_id)
            if not obj.tapped
            and game.characteristics(obj).has_type(wanted)
            and not (
                resource == "creature"
                and obj.summoning_sick
                and game.characteristics(obj).has_type(CardType.CREATURE)
            )
            and obj.zone is Zone.BATTLEFIELD
        ),
        key=lambda o: o.id,
    )


def _tap_for_mana(
    game: Game, player_id: PlayerId, cost, context: GameObject
) -> None:
    """CR 601.2g: activate mana abilities to produce what is still needed.

    Mana abilities do not use the stack and cannot be responded to (CR 605.3b),
    so this happens inline. Which sources to tap, and for what, is solved by
    ``mana_plan``: the first mana ability of each source in id order was the
    wrong one on every pain land and every "any colour" source. When nothing
    pays the cost nothing is tapped, and the caller reports it unpaid.
    """
    from .mana_plan import execute_plan, plan_payment

    plan = plan_payment(game, player_id, cost, context)
    if plan:
        execute_plan(game, player_id, plan)


#: Every non-mana cost ``_pay_component`` knows how to charge. Anything else is
#: refused by it and by the dry run alike: a component with no branch was
#: skipped, which is paying it with nothing (CR 118.3) - and a keyword's cost
#: can carry any component the cost grammar reads.
_PAYABLE_KINDS = frozenset(
    {
        CostKind.PAY_LIFE,
        CostKind.PAY_ENERGY,
        CostKind.TAP_SELF,
        CostKind.UNTAP_SELF,
        CostKind.TAP_OTHER,
        CostKind.UNTAP_OTHER,
        CostKind.SACRIFICE,
        CostKind.RETURN_TO_HAND,
        CostKind.UNATTACH,
        CostKind.DISCARD,
        CostKind.DISCARD_AT_RANDOM,
        *EXILE_ZONES,
        CostKind.EXILE_MATERIALS,
        CostKind.MILL,
        CostKind.REMOVE_COUNTERS,
        CostKind.PUT_COUNTERS,
        CostKind.REVEAL,
        CostKind.CHOOSE,
    }
)


def _record_paid(game: Game, context: GameObject, obj: GameObject) -> None:
    """Note an object a cost is about to consume, and what it was.

    "The sacrificed creature's power" is the power it had on the
    battlefield, counters and pumps included (CR 608.2h). The object kept
    after the move is no longer on the board the layer system computes, so
    it reads as printed; its characteristics are taken now, before it moves.
    """
    context.cost_paid_objects.append(obj.id)
    game.cost_paid_last_known[obj.id] = game.characteristics(obj)


def _pay_component(
    game: Game, player_id: PlayerId, component: CostComponent, context: GameObject
) -> None:
    """Pay one non-mana cost component.

    CR 118.3 governs every branch: a player cannot pay a cost without the
    resources to pay it *fully*. So each one checks first and raises rather
    than paying what it can - a partial payment is not a thing, and the caller
    rewinds the whole attempt (CR 601.2h).
    """
    from ..cr100_game_concepts import actions as game_actions
    from ..kernel.values import evaluate

    player = game.player(player_id)
    # Floored for the costs that consume something: an amount of zero
    # there is a clause that forgot to set one, and paying by consuming
    # nothing makes the ability free and repeatable for ever.
    amount = required_amount(
        component, evaluate(game, component.amount, controller=player_id)
    )
    kind = component.kind

    if kind is CostKind.UNPARSED:
        raise CastError("cost could not be understood")
    if kind not in _PAYABLE_KINDS:
        raise CastError(f"cannot pay a {kind.name.lower()} cost")

    if kind is CostKind.PAY_LIFE:
        # CR 118.3b. Paying down to 0 is legal; the loss happens at the next
        # state-based action check, not during payment.
        if player.life < amount:
            raise CastError("not enough life")
        player.lose_life(amount)

    elif kind is CostKind.PAY_ENERGY:
        if player.energy < amount:
            raise CastError("not enough energy")
        player.energy -= amount

    elif kind is CostKind.TAP_SELF:
        obj = game.objects.get(context.source or context.id)
        if obj is None or obj.tapped:
            raise CastError("cannot tap")
        obj.tapped = True

    elif kind in (CostKind.TAP_OTHER, CostKind.UNTAP_OTHER):
        # CR 118.3: tapping *another* permanent as a cost. Note what is
        # missing here on purpose - the summoning-sickness check. That rule
        # (CR 302.6) applies only to the {T} symbol in a permanent's own cost,
        # so a creature that entered this turn can be tapped to pay someone
        # else's cost, which is exactly what makes Station work the turn a
        # creature lands.
        from ..kernel.matching import find

        tapping = kind is CostKind.TAP_OTHER
        wanted = max(1, amount)
        # ``source`` matters: the filter says "another creature you control",
        # and without the source to compare against, "another" excludes
        # everything rather than just this permanent.
        candidates = [
            obj
            for obj in find(
                game, component.filter, source=context.id, controller=player_id
            )
            if obj.tapped is not tapping
        ]
        if component.total_power and tapping:
            # CR 702.122a, 702.171a: *other* creatures - a crewed Vehicle is a
            # creature, and must not pay for crewing itself again.
            candidates = [obj for obj in candidates if obj.id != context.id]
            chosen = creatures_with_total_power(game, candidates, amount)
            if chosen is None:
                raise CastError(f"not enough total power to tap ({amount})")
        elif len(candidates) < wanted:
            raise CastError("not enough permanents to tap")
        else:
            chosen = candidates[:wanted]
        for obj in chosen:
            obj.tapped = tapping
            _record_paid(game, context, obj)
            game.emit(
                Event(
                    EventKind.TAPPED if tapping else EventKind.UNTAPPED,
                    object_id=obj.id,
                    player=player_id,
                )
            )

    elif kind in (CostKind.SACRIFICE, CostKind.RETURN_TO_HAND, CostKind.UNATTACH):
        for obj in _choose_permanents(game, player_id, component, amount, context):
            if kind is CostKind.SACRIFICE:
                # "The sacrificed creature's power" (Fling, Altar of
                # Dementia): the object as it last existed on the
                # battlefield (CR 608.2h), which only this record can name
                # once it is in the graveyard.
                _record_paid(game, context, obj)
                game_actions.sacrifice(game, obj, source=context.id)
            elif kind is CostKind.RETURN_TO_HAND:
                # Recorded before it goes, as tapping another permanent is:
                # ninjutsu's Ninja attacks whatever *this* creature was
                # attacking (CR 702.49c), and once it is back in hand nothing
                # else in the resolution can name it.
                _record_paid(game, context, obj)
                game_actions.bounce(game, obj, source=context.id)
            else:
                game_actions.detach(game, obj)

    elif kind is CostKind.UNTAP_SELF:
        # CR 107.6: {Q} untaps the source, so it has to be tapped to pay - and
        # CR 302.6 holds a creature to that exactly as it does to {T}.
        obj = game.objects.get(context.source or context.id)
        if (
            obj is None
            or not obj.tapped
            or (obj.summoning_sick and game.characteristics(obj).is_creature)
        ):
            raise CastError("cannot untap")
        obj.tapped = False
        game.emit(Event(EventKind.UNTAPPED, object_id=obj.id, player=player_id))

    elif kind is CostKind.DISCARD and _is_this_card(component):
        # The card pays with itself. Asking the agent which card to discard
        # would keep the card being cycled and throw away another.
        if context.zone is not Zone.HAND:
            raise CastError("this card is not in its owner's hand")
        game_actions.discard(game, context, source=context.id)

    elif kind in (CostKind.DISCARD, CostKind.DISCARD_AT_RANDOM):
        candidates = discard_candidates(game, player_id, component, context)
        if len(candidates) < amount:
            raise CastError("not enough cards in hand to discard")
        for _ in range(amount):
            obj = pick_discard(game, player_id, component, candidates)
            candidates.remove(obj)
            # "The discarded card's mana value" (Mercurial Chemister).
            _record_paid(game, context, obj)
            game_actions.discard(game, obj, source=context.id)

    elif kind in EXILE_ZONES:
        # From the zone the cost names, matching what it names. Only the
        # graveyard was ever charged, and by count alone: Force of Will's blue
        # card cost nothing, and "Exile this artifact" took a graveyard card
        # and kept the artifact. "Exile this card from your graveyard" is the
        # source paying for itself, and only from there.
        for obj in _choose_exiled(game, player_id, component, amount, context):
            # "The exiled card's power" (Dread Defiler, Corpse Explosion).
            _record_paid(game, context, obj)
            game_actions.exile(game, obj, source=context.id)

    elif kind is CostKind.EXILE_MATERIALS:
        candidates = material_candidates(game, player_id, component, context)
        if len(candidates) < amount:
            raise CastError("not enough materials to exile")
        # Graveyard cards before permanents, then the cheapest: the same kind
        # of deterministic default as the other consuming costs.
        ordered = sorted(
            candidates,
            key=lambda o: (o.zone is Zone.BATTLEFIELD, game.characteristics(o).mana_value, o.id),
        )
        for obj in ordered[:amount]:
            _record_paid(game, context, obj)
            game_actions.exile(game, obj, source=context.id)

    elif kind is CostKind.MILL:
        if len(player.library) < amount:
            raise CastError("not enough cards in the library")
        game_actions.mill(game, player_id, amount, source=context.id)

    elif kind is CostKind.REMOVE_COUNTERS:
        _pay_with_counters(game, player_id, component, amount, context)

    elif kind is CostKind.PUT_COUNTERS:
        obj = game.objects.get(context.source or context.id)
        if obj is not None:
            game_actions.add_counters(game, obj, component.counter_type, amount)

    elif kind in (CostKind.REVEAL, CostKind.CHOOSE):
        return  # Nothing is spent; making the choice is the whole cost.


def _counter_bearers(game: Game, player_id: PlayerId, component: CostComponent, context: GameObject):
    """What a "remove N counters from ..." cost may take them from: this
    permanent, or the ones the words describe that have any (CR 118.3)."""
    from ..kernel.matching import find

    if component.filter is None or component.filter.source_only:
        obj = game.objects.get(context.source or context.id)
        return [obj] if obj is not None else []
    found = find(game, component.filter, source=context.id, controller=player_id)
    return sorted(
        (obj for obj in found if obj.counter_count(component.counter_type) > 0),
        key=lambda obj: (game.characteristics(obj).mana_value, obj.id),
    )


def _enough_counters(game: Game, player_id: PlayerId, component: CostComponent, amount: int, context: GameObject) -> bool:
    """CR 118.3: enough on one permanent, or together for "from among"."""
    counts = [
        obj.counter_count(component.counter_type)
        for obj in _counter_bearers(game, player_id, component, context)
    ]
    return (sum(counts) if component.among else max(counts, default=0)) >= amount


def _pay_with_counters(game: Game, player_id: PlayerId, component: CostComponent, amount: int, context: GameObject) -> None:
    if not _enough_counters(game, player_id, component, amount, context):
        raise CastError(f"not enough {component.counter_type} counters")
    left = amount
    for obj in _counter_bearers(game, player_id, component, context):
        have = obj.counter_count(component.counter_type)
        if left <= 0:
            return
        if not component.among and have < amount:
            continue
        take = min(left, have)
        left -= take
        if component.counter_type != obj.ANY_COUNTER:
            game_actions.remove_counters(game, obj, component.counter_type, take)
            continue
        for kind in sorted(obj.counters, key=lambda k: (k != "-1/-1", k in ("+1/+1", "loyalty"), k)):
            some = min(take, obj.counters.get(kind, 0))
            if some > 0:
                game_actions.remove_counters(game, obj, kind, some)
                take -= some


def _check_payable(
    game: Game,
    player_id: PlayerId,
    component: CostComponent,
    context: GameObject,
    *,
    spell: GameObject | None = None,
) -> None:
    """Raise if this component could not be paid, without paying anything.

    The dry run that makes payment atomic. It deliberately mirrors
    ``_pay_component``'s checks rather than sharing them, because the paying
    version has to re-check anyway - an earlier component may have consumed the
    resource this one needs (CR 118.10).

    ``spell`` is a card asked about before it is cast, still in the zone it is
    cast from. It is on the stack by the time the cost is paid, so it cannot
    pay for itself: a Force of Will is not the blue card it exiles.
    """
    from ..kernel.values import evaluate

    player = game.player(player_id)
    # Floored for the costs that consume something: an amount of zero
    # there is a clause that forgot to set one, and paying by consuming
    # nothing makes the ability free and repeatable for ever.
    amount = required_amount(
        component, evaluate(game, component.amount, controller=player_id)
    )
    kind = component.kind

    if kind is CostKind.UNPARSED:
        raise CastError("cost could not be understood")
    if kind not in _PAYABLE_KINDS:
        raise CastError(f"cannot pay a {kind.name.lower()} cost")
    if kind is CostKind.REVEAL and component.filter is not None:
        shown = discard_candidates(game, player_id, component, context, spell)
        if len([card for card in shown if card.id != context.id]) < amount:
            raise CastError("nothing to reveal")
    if kind is CostKind.PUT_COUNTERS and component.filter is not None and not component.filter.source_only:
        # Blight and its kin: only the TypeScript engine lets the payer choose.
        raise CastError("cannot put counters on a chosen permanent as a cost")
    if kind is CostKind.PAY_LIFE and player.life < amount:
        raise CastError("not enough life")
    if kind is CostKind.PAY_LIFE and amount > 0:
        # CR 119.8: a cost that has a player who can't lose life pay life
        # can't be paid (CR 119.4b: paying 0 always can).
        from ..cr100_game_concepts.actions import _life_change_prohibited

        if _life_change_prohibited(game, player_id, gain=False):
            raise CastError("that player's life total can't change")
    if kind is CostKind.PAY_ENERGY and player.energy < amount:
        raise CastError("not enough energy")
    if kind is CostKind.DISCARD and _is_this_card(component):
        # The card itself pays, so some other card in hand will not do.
        if context.zone is not Zone.HAND:
            raise CastError("this card is not in its owner's hand")
        return
    if kind in (CostKind.DISCARD, CostKind.DISCARD_AT_RANDOM):
        if len(discard_candidates(game, player_id, component, context, spell)) < amount:
            raise CastError("not enough cards in hand to discard")
    if kind in EXILE_ZONES:
        if len(_exile_candidates(game, player_id, component, context, spell)) < amount:
            raise CastError(_exile_shortfall(component))
    if kind is CostKind.EXILE_MATERIALS:
        if len(material_candidates(game, player_id, component, context)) < amount:
            raise CastError("not enough materials to exile")
    if kind is CostKind.UNTAP_SELF:
        obj = game.objects.get(context.source or context.id)
        if (
            obj is None
            or not obj.tapped
            or (obj.summoning_sick and game.characteristics(obj).is_creature)
        ):
            raise CastError("cannot untap")
    if kind is CostKind.MILL and len(player.library) < amount:
        raise CastError("not enough cards in the library")
    if kind is CostKind.REMOVE_COUNTERS:
        if not _enough_counters(game, player_id, component, amount, context):
            raise CastError(f"not enough {component.counter_type} counters")
    if kind in (CostKind.SACRIFICE, CostKind.RETURN_TO_HAND) and component.filter is not None:
        if len(cost_permanents(game, player_id, component, context.id)) < amount:
            raise CastError("not enough permanents to pay the cost")
    if kind is CostKind.TAP_SELF:
        obj = game.objects.get(context.source or context.id)
        if obj is None or obj.tapped:
            raise CastError("cannot tap")
    if kind in (CostKind.TAP_OTHER, CostKind.UNTAP_OTHER) and component.filter is not None:
        # CR 702.78a: conspire's two creatures, asked before the cast is
        # offered rather than found missing halfway through paying.
        from ..kernel.matching import find

        tapping = kind is CostKind.TAP_OTHER
        available = [
            obj
            for obj in find(game, component.filter, source=context.id, controller=player_id)
            if obj.tapped is not tapping and obj.id != context.id
        ]
        if component.total_power and tapping:
            if creatures_with_total_power(game, available, amount) is None:
                raise CastError(f"not enough total power to tap ({amount})")
        elif len(available) < max(1, amount):
            raise CastError("not enough permanents to tap")


def _choose_permanents(
    game: Game,
    player_id: PlayerId,
    component: CostComponent,
    amount: int,
    context: GameObject,
) -> list[GameObject]:
    """Pick permanents to pay a sacrifice-style cost.

    CR 118.10: each payment applies to one spell or ability only, so the same
    creature cannot pay two costs. That falls out of actually sacrificing it
    before the next component is paid.
    """
    spec = component.filter
    if spec is None:
        obj = game.objects.get(context.source or context.id)
        return [obj] if obj is not None else []

    candidates = cost_permanents(game, player_id, component, context.id)
    if len(candidates) < amount:
        raise CastError("not enough permanents to pay the cost")

    agent = game.agent_for(player_id)
    if agent is not None and hasattr(agent, "choose_cost_permanents"):
        picked = agent.choose_cost_permanents(game, player_id, candidates, amount)
        if picked and len(picked) == amount:
            return list(picked)
    # Deterministic default: cheapest first, ties broken by id so replays match.
    return sorted(candidates, key=lambda o: (game.characteristics(o).mana_value, o.id))[
        :amount
    ]


def cost_permanents(
    game: Game, player_id: PlayerId, component: CostComponent, source: ObjectId
) -> list[GameObject]:
    """The permanents that could pay a sacrifice or return cost.

    CR 701.21a: a player can sacrifice only a permanent they control. "Sacrifice
    a creature" names no controller, and the filter alone matched every
    creature on the battlefield - so a cost could be paid with an opponent's
    creature, which is both free and removal.
    """
    from ..kernel.matching import find

    found = find(game, component.filter, source=source, controller=player_id)
    if component.kind is CostKind.SACRIFICE:
        found = [obj for obj in found if obj.controller == player_id]
    return found


def discard_candidates(
    game: Game,
    player_id: PlayerId,
    component: CostComponent,
    context: GameObject | None = None,
    spell: GameObject | None = None,
) -> list[GameObject]:
    """The cards in the payer's hand that could pay a discard cost.

    "Discard an artifact card" is paid with an artifact card and nothing
    else. The filter was ignored, so any card paid it - which makes the cost
    payable when it is not and lets the payer keep the card it names. CR
    118.3: a cost is paid with exactly what it asks for. ``spell`` is a card
    asked about before it is cast, which will be on the stack by the time the
    cost is paid and so cannot pay it (see ``_check_payable``).
    """
    from dataclasses import replace

    from ..kernel.matching import matches

    hand = [
        game.objects[i]
        for i in game.player(player_id).hand
        if i in game.objects and (spell is None or i != spell.id)
    ]
    spec = component.filter
    if spec is None:
        return hand
    spec = replace(spec, zones=frozenset({Zone.HAND}), count=None)
    source = context.id if context is not None else NO_OBJECT
    return [
        obj for obj in hand if matches(game, obj, spec, source=source, controller=player_id)
    ]


def pick_discard(
    game: Game, player_id: PlayerId, component: CostComponent, candidates: list[GameObject]
) -> GameObject:
    """One card to discard for a cost, from the cards that may pay it.

    CR 701.9b: a card discarded "at random" is picked by the game, not the
    payer. Otherwise the payer chooses - and a pick the cost does not accept
    (the agent is asked about its whole hand) falls back to the deterministic
    default, the last card, which is what was always taken with no agent.
    """
    if component.kind is CostKind.DISCARD_AT_RANDOM:
        return game.rng.choice(candidates)
    agent = game.agent_for(player_id)
    choice = agent.choose_discard(game, player_id) if agent is not None else None
    return next((c for c in candidates if c.id == choice), candidates[-1])


def _exile_candidates(
    game: Game,
    player_id: PlayerId,
    component: CostComponent,
    context: GameObject,
    spell: GameObject | None = None,
) -> list[GameObject]:
    """Everything that could pay an exile cost, from the zone it names only.

    "Exile this ..." is paid by the source, and only while it is in that zone.
    Anything else is something of the payer's there that matches the cost -
    "a blue card", "five other cards" - less ``spell``, which will be on the
    stack by the time it pays (see ``_check_payable``).
    """
    from dataclasses import replace

    from ..kernel.matching import find, matches

    zone = EXILE_ZONES[component.kind]
    if _is_this_card(component):
        # Live as well as in the zone: a card that has already left keeps its
        # old zone for last-known information, and is not there to exile.
        obj = game.objects.get(context.source or context.id)
        return [obj] if obj is not None and obj.is_live and obj.zone is zone else []

    spec = component.filter
    if spec is None:
        # A bare count: any of the payer's cards there. Never a permanent,
        # which a cost always describes.
        pool = (
            []
            if zone is Zone.BATTLEFIELD
            else [game.objects[i] for i in game.player(player_id).zone(zone)]
        )
    else:
        # The kind names the zone. A filter left at its battlefield default
        # would otherwise match nothing in a hand or a graveyard.
        spec = replace(spec, zones=frozenset({zone}))
        if zone is Zone.BATTLEFIELD:
            pool = find(game, spec, source=context.id, controller=player_id)
        else:
            # The payer's own zone: "from your hand" is never someone else's.
            pool = [
                obj
                for obj in (game.objects[i] for i in game.player(player_id).zone(zone))
                if matches(game, obj, spec, source=context.id, controller=player_id)
            ]
    return [obj for obj in pool if spell is None or obj.id != spell.id]


def material_candidates(
    game: Game, player_id: PlayerId, component: CostComponent, context: GameObject
) -> list[GameObject]:
    """What could pay craft's materials (CR 702.167a, 702.167b): permanents
    the payer controls and cards in their graveyard that match, other than
    the crafting permanent itself, which pays its own part of the cost."""
    from dataclasses import replace

    from ..kernel.matching import find, matches
    from ..kernel.query import ControllerRelation

    spec = component.filter
    on_battlefield = (
        find(
            game,
            replace(spec, zones=frozenset({Zone.BATTLEFIELD}), controller=ControllerRelation.YOU),
            source=context.id,
            controller=player_id,
        )
        if spec is not None
        else []
    )
    in_graveyard = [
        obj
        for obj in (game.objects[i] for i in game.player(player_id).zone(Zone.GRAVEYARD))
        if spec is None
        or matches(
            game, obj, replace(spec, zones=frozenset({Zone.GRAVEYARD})),
            source=context.id, controller=player_id,
        )
    ]
    crafter = context.source or context.id
    return [obj for obj in on_battlefield + in_graveyard if obj.id != crafter]


def _choose_exiled(
    game: Game,
    player_id: PlayerId,
    component: CostComponent,
    amount: int,
    context: GameObject,
) -> list[GameObject]:
    """Pick what pays an exile cost, refusing unless there is enough (CR 118.3)."""
    candidates = _exile_candidates(game, player_id, component, context)
    if len(candidates) < amount:
        raise CastError(_exile_shortfall(component))
    if EXILE_ZONES[component.kind] is Zone.LIBRARY:
        # "The top N cards": a library's order is the choice (CR 401.2).
        return candidates[:amount]
    # The same deterministic default as sacrifices: cheapest first, then id.
    return sorted(candidates, key=lambda o: (game.characteristics(o).mana_value, o.id))[
        :amount
    ]


def _exile_shortfall(component: CostComponent) -> str:
    zone = EXILE_ZONES[component.kind].name.lower()
    if _is_this_card(component):
        return f"this card is not in the {zone}"
    return f"not enough to exile from the {zone}"


# ---------------------------------------------------------------------------
# Activating abilities (CR 602)
# ---------------------------------------------------------------------------


def activate_ability(game: Game, player_id: PlayerId, action: Action) -> GameObject | None:
    """Activate an ability (CR 602.2).

    Follows the same sequence as casting (CR 602.2b applies CR 601.2b-i), with
    one important divergence: a mana ability never goes on the stack and
    resolves immediately (CR 605.3).
    """
    source = game.objects.get(action.source)
    if source is None:
        raise CastError("no such permanent")

    chars = game.characteristics(source)
    try:
        ability = chars.abilities[action.ability_index]
    except IndexError:
        raise CastError("no such ability") from None

    if ability.unparsed:
        raise CastError("ability could not be understood")
    refusal = activation_refusal(game, player_id, source, ability)
    if refusal is not None:
        raise CastError(refusal)
    if activation_limit_reached(source, ability, action.ability_index):
        raise CastError("that ability has already been activated as often as it may be")
    # CR 107.3a, 601.2b: X in an activation cost is announced first, and
    # CR 107.3k makes it this activation's own. With no X to announce there
    # is nothing to choose, so a stray value on the action is ignored.
    x_value = max(0, action.x_value) if ability.cost.asks_for_x else 0
    with announced_x(game, source.id, ability, x_value):
        if not _can_pay_activation(game, source, ability, x_value):
            raise CastError("cannot pay the activation cost")
        return _activate(game, player_id, action, source, ability, x_value)


@contextmanager
def announced_x(game: Game, source_id: ObjectId, ability: Ability, x_value: int):
    """CR 107.3a, 107.3k: while an activated ability whose activation cost
    has an X is being activated and while it resolves, every X in it is the
    value announced for that activation - not the X its source was cast with.

    X in an effect or in a filter bound ("mana value X or less") is read off
    the source object, which for a permanent is the X of the spell it was
    (CR 107.3m). For the length of this activation or resolution that object
    answers with the announced value instead, and is put back afterwards.
    """
    source = game.objects.get(source_id)
    if source is None or ability.kind is not AbilityKind.ACTIVATED or not ability.cost.asks_for_x:
        yield
        return
    was = source.x_value
    source.x_value = x_value
    try:
        yield
    finally:
        source.x_value = was


def _activate(game, player_id, action, source, ability, x_value) -> GameObject | None:
    from .cr608_stack import push_ability
    from .resolve import Resolution, resolve_mana_ability

    # CR 602.2b: activating an ability follows CR 601.2b-i, so the modes are
    # chosen here, before the targets and before anything is paid. A modal
    # ability with no legal mode cannot be activated at all (CR 700.2a).
    chosen_modes = choose_modes(
        game, source, ability.effects, player_id, announced=action.mode_choices
    )
    if not chosen_modes and modal_effect(ability.effects) is not None:
        raise CastError("no legal mode for this ability")

    targets = action.targets
    if ability.is_targeted:
        if not targets:
            effects = targeted_nodes(ability.effects, chosen_modes or None)
            targets = choose_targets(game, source, effects, player_id)
            for node, chosen in zip(effects, targets):
                if not chosen and not node.target_optional:
                    raise CastError("no legal target for this ability")
        _validate_ability_targets(game, source, ability, targets, chosen_modes)

    # A fresh record per activation: what the *last* activation tapped must
    # not leak into this one.
    source.cost_paid_objects = []
    _pay_activation(game, source, ability, x_value)
    record_activation(source, ability, action.ability_index)
    note_chosen_modes(game, source.id, ability.effects, chosen_modes)

    if ability.is_mana_ability:
        # CR 605.3b: resolves immediately, with no chance to respond. There is
        # no stack object, so the modes chosen above travel on the resolution
        # instead - otherwise "Add {R} or {G}" chose a mode and added nothing.
        resolve_mana_ability(
            Resolution(
                game=game,
                source=source.id,
                controller=player_id,
                chosen_modes=chosen_modes,
            ),
            ability.effects,
            tapped=ability.cost.requires_tapping,
        )
        # CR 605.4: anything that triggered off this mana ability and is itself
        # a mana ability resolves right here too. It cannot wait for the stack,
        # because during cost payment there is no window in which the stack is
        # used at all.
        from .cr603_triggers import resolve_mana_triggers

        resolve_mana_triggers(game)
        return None

    stack_object = push_ability(
        game,
        source,
        ability,
        targets=targets,
        x_value=x_value,
        chosen_modes=chosen_modes,
    )
    # CR 602.2b applies CR 601.2c: an ability's targets are chosen as it is
    # activated, and becoming one is an event ward watches (CR 702.21a) -
    # "a spell or ability", not only a spell.
    _announce_targets(game, stack_object, player_id)
    # What the cost consumed travels with the ability, as its targets do. The
    # source's own record belongs to its latest activation, and a Ninja still
    # in hand can activate ninjutsu again while the first is on the stack.
    stack_object.cost_paid_objects = list(source.cost_paid_objects)
    # CR 602.2b, 601.2i: activated once its costs are paid. The event is about
    # the ability; its source is the event's. (A mana ability's activation
    # emits none here; the engine in TypeScript has it.)
    game.emit(
        Event(EventKind.ABILITY_ACTIVATED, object_id=stack_object.id, player=player_id, source=source.id)
    )
    return stack_object


def _validate_ability_targets(
    game: Game,
    source: GameObject,
    ability: Ability,
    targets: tuple,
    chosen_modes: tuple[int, ...] = (),
) -> None:
    from ..kernel.matching import matches

    effects = targeted_nodes(ability.effects, chosen_modes or None)
    if len(targets) < len(effects):
        raise CastError("not every required target was chosen")
    check_distinct_targets(effects, targets)
    for index, effect in enumerate(effects):
        for object_id in targets[index] if index < len(targets) else ():
            if object_id < 0:
                # A player target (CR 115.4), exactly as spells allow. Looked
                # up as an object it "no longer existed", so Walking Ballista
                # aimed at a player was refused 245 times in one game.
                from ..kernel.ids import target_player

                if game.player(target_player(object_id)).has_lost:
                    raise CastError("that player has left the game")
                _check_player_target(game, effect, object_id, source.controller)
                continue
            if effect.targets_a_player:
                # "Target player sacrifices a creature": the creature is the
                # player's to choose later, and is not what is targeted.
                raise CastError("only a player can be this target")
            candidate = game.objects.get(object_id)
            if candidate is None:
                raise CastError("target no longer exists")
            if effect.targets is not None and not matches(
                game,
                candidate,
                effect.targets,
                source=source.id,
                controller=source.controller,
            ):
                raise CastError("illegal target")


def _scaled_mana(game: Game, player_id: PlayerId, cost):
    """A cost's mana component, multiplied by any per-permanent scale."""
    mana = cost.mana_component
    if not mana:
        return mana
    scale = next(
        (c.scale for c in cost.components if c.is_mana and c.scale is not None),
        None,
    )
    if scale is None:
        return mana
    from ..kernel.values import evaluate

    times = evaluate(game, scale, controller=player_id)
    if times <= 1:
        return mana if times == 1 else mana.increased_by(-mana.mana_value)
    return mana.increased_by(mana.mana_value * (times - 1))


#: The non-mana components a player can be charged with no activation behind
#: them - "unless that player pays ...", and ward's cost (CR 702.21a). Anything
#: else is refused by ``can_pay_cost``, so a keyword that builds such a cost
#: asks here first rather than building one nobody can pay.
PLAYER_PAYABLE_KINDS = frozenset(
    {
        CostKind.MANA,
        CostKind.PAY_LIFE,
        CostKind.DISCARD,
        CostKind.DISCARD_AT_RANDOM,
        CostKind.SACRIFICE,
    }
)


def _player_amount(
    game: Game, player_id: PlayerId, component: CostComponent, source: ObjectId
) -> int:
    """What a player-scoped component charges. ``source`` is the object whose
    ability asks - "pay life equal to *this creature's* power"."""
    from ..kernel.values import evaluate

    return required_amount(
        component, evaluate(game, component.amount, source=source, controller=player_id)
    )


def can_pay_cost(
    game: Game, player_id: PlayerId, cost, *, source: ObjectId = NO_OBJECT
) -> bool:
    """Whether a player could pay a cost that has no source permanent.

    "Unless that player pays {1}" is charged to a player, not to a permanent,
    so none of the activation helpers apply: there is nothing to tap and no
    controller to infer. Only the components in ``PLAYER_PAYABLE_KINDS`` are
    supported, and anything else answers no, which lets the effect happen
    rather than silently waiving it.
    """
    if cost.choices:
        # "Discard a card or pay 3 life": payable if either half is.
        return any(
            can_pay_cost(game, player_id, each, source=source) for each in cost.choices
        )

    player = game.player(player_id)
    for component in cost.non_mana_components:
        if component.kind not in PLAYER_PAYABLE_KINDS:
            return False
        try:
            amount = _player_amount(game, player_id, component, source)
        except CastError:
            return False  # CR 903.4f: an amount that cannot be determined.
        if component.kind is CostKind.PAY_LIFE:
            if player.life <= amount:
                return False
        elif component.kind in (CostKind.DISCARD, CostKind.DISCARD_AT_RANDOM):
            # The cards the cost accepts, not merely any card: "discard an
            # enchantment, instant, or sorcery card" cannot be paid with a land.
            if len(discard_candidates(game, player_id, component)) < amount:
                return False
        elif component.kind is CostKind.SACRIFICE:
            if component.filter is None or len(
                cost_permanents(game, player_id, component, source)
            ) < amount:
                return False

    mana_cost = _scaled_mana(game, player_id, cost)
    if not mana_cost:
        return True
    if find_payment(player.mana_pool, mana_cost, life_available=player.life):
        return True
    from .mana_plan import can_produce

    return can_produce(game, player_id, mana_cost)


def pay_cost(
    game: Game, player_id: PlayerId, cost, *, source: ObjectId = NO_OBJECT
) -> bool:
    """Charge a player-scoped cost. False if it could not be paid in full."""
    if cost.choices:
        # The first half that can actually be paid. A player choosing between
        # two costs would weigh them; with nothing to ask, taking the first
        # payable one keeps the run deterministic.
        for each in cost.choices:
            if can_pay_cost(game, player_id, each, source=source):
                return pay_cost(game, player_id, each, source=source)
        return False

    player = game.player(player_id)
    mana_cost = _scaled_mana(game, player_id, cost)
    if mana_cost:
        payment = find_payment(
            player.mana_pool, mana_cost, life_available=player.life
        )
        if payment is None:
            # No source permanent here, so the context is the payer's own
            # board - the same helper the cast path uses, with nothing to
            # anchor cost reductions to.
            #
            # ``can_pay_cost`` is an upper bound: it counts an Azorius Signet's
            # {W}{U} without asking where the Signet's own {1} comes from. So
            # tapping can fail partway, and during a resolution there is no
            # cast to rewind - the CastError went straight up through the
            # stack and ended the whole run (Smothering Tithe asking a player
            # whose only untapped source was a Signet to pay {2}). Rewound
            # here instead: the sources untap, the mana made is gone, and the
            # player simply did not pay.
            checkpoint = _mana_checkpoint(game, player_id)
            try:
                _tap_for_mana(game, player_id, mana_cost, None)
            except CastError:
                _restore_mana_checkpoint(game, player_id, checkpoint)
                return False
            payment = find_payment(
                player.mana_pool, mana_cost, life_available=player.life
            )
            if payment is None:
                _restore_mana_checkpoint(game, player_id, checkpoint)
                return False
        for kind, amount in payment.mana:
            player.mana_pool.remove(kind, amount)
        if payment.life:
            player.lose_life(payment.life)

    from ..cr100_game_concepts import actions as game_actions

    for component in cost.non_mana_components:
        amount = _player_amount(game, player_id, component, source)
        if component.kind is CostKind.PAY_LIFE:
            player.lose_life(amount)
        elif component.kind in (CostKind.DISCARD, CostKind.DISCARD_AT_RANDOM):
            # A real discard (CR 701.8), so madness and "whenever you discard"
            # see it; moving the card to the graveyard was not one.
            candidates = discard_candidates(game, player_id, component)
            for _ in range(min(amount, len(candidates))):
                obj = pick_discard(game, player_id, component, candidates)
                candidates.remove(obj)
                game_actions.discard(game, obj, source=source)
        elif component.kind is CostKind.SACRIFICE and component.filter is not None:
            # As many as the cost names, each a real sacrifice (CR 701.17) of
            # a permanent the payer controls.
            candidates = cost_permanents(game, player_id, component, source)
            agent = game.agent_for(player_id)
            picked = None
            if agent is not None and hasattr(agent, "choose_cost_permanents"):
                picked = agent.choose_cost_permanents(game, player_id, candidates, amount)
            if not picked or len(picked) != amount:
                picked = sorted(
                    candidates, key=lambda o: (game.characteristics(o).mana_value, o.id)
                )[:amount]
            for obj in picked:
                game_actions.sacrifice(game, obj, source=source)
    return True


def _mana_checkpoint(game: Game, player_id: PlayerId) -> tuple:
    """What activating mana abilities for a payment can change, before it does."""
    player = game.player(player_id)
    return (
        {obj.id: obj.tapped for obj in game.permanents(player_id)},
        dict(player.mana_pool.buckets),
        player.life,
        len(game.pending_triggers),
        tuple(player.graveyard),
    )


def _restore_mana_checkpoint(game: Game, player_id: PlayerId, checkpoint: tuple) -> None:
    """Undo the mana abilities activated for a payment that was not made.

    Tapped sources untap, floating mana and life paid are put back, and any
    triggers the tapping set off are dropped. A mana ability that sacrificed
    its own source - a Treasure - cannot be put back, and is left.
    """
    tapped, pool, life, pending, graveyard = checkpoint
    player = game.player(player_id)
    # CR 601.2h: nothing of an unmade payment stands - a card exiled for
    # delve goes back to the graveyard it was exiled from.
    for object_id in graveyard:
        obj = game.objects.get(object_id)
        became = game.objects.get(obj.superseded_by) if obj is not None else None
        if became is not None and became.is_live and became.zone is Zone.EXILE:
            game.move_object(became, Zone.GRAVEYARD)
    for object_id, was_tapped in tapped.items():
        obj = game.objects.get(object_id)
        if obj is not None:
            obj.tapped = was_tapped
    player.mana_pool.buckets.clear()
    player.mana_pool.buckets.update(pool)
    player.life = life
    del game.pending_triggers[pending:]
    game.invalidate_characteristics()


def activation_refusal(
    game: Game, player_id: PlayerId, source: GameObject, ability: Ability
) -> str | None:
    """Why this player may not activate this ability where it is, or None.

    Legality and activation both ask, so the actions offered and the actions
    accepted cannot disagree. Cost, timing and targets are separate questions;
    these come first because none of those matter for an ability that is not
    there to be activated.
    """
    # CR 113.6: an ability works only in the zones it functions in. Cycling is
    # an ability of a card in hand (CR 702.29a); once Irrigated Farmland has
    # been played there is nothing to cycle, and never asking offered its
    # Cycling from the battlefield 605 times in one four-player game.
    if not ability.functions_in_zone(source.zone):
        return "that ability does not function in that zone"
    # CR 602.2 with 108.4a: only an object's controller activates its
    # abilities, and a card in hand has no controller - its owner does.
    activator = (
        source.controller
        if source.zone in (Zone.BATTLEFIELD, Zone.STACK)
        else source.owner
    )
    if activator != player_id:
        return "only its controller may activate that ability"
    # A keyword whose shape is built but whose behaviour is not. Paying for an
    # effect the engine cannot carry out is not playing the card either.
    if any(node.is_unparsed for effect in ability.effects for node in effect.walk()):
        return "ability could not be understood"
    # "Activate only during your upkeep" and its kin (CR 602.5b) are part of
    # the ability, not advice.
    from ..kernel.conditions import holds

    if not holds(
        game, ability.activation_condition, source=source.id, controller=player_id
    ):
        return "that ability's activation restriction is not met"
    return None


#: CR 606.3: the loyalty limit is one per *permanent* each turn, whichever of
#: its loyalty abilities was used, so it is counted under its own key beside
#: the per-ability counts.
LOYALTY_ACTIVATIONS = "loyalty"


def activation_limit_reached(source: GameObject, ability: Ability, index: int) -> bool:
    """Whether a limit on how often this ability is activated has been hit.

    CR 602.5b covers "only once each turn" and "only once"; CR 606.3 makes a
    permanent's loyalty abilities share one activation a turn between them.
    """
    this_turn = source.activations_this_turn
    if ability.is_loyalty_ability and (
        this_turn.get(LOYALTY_ACTIVATIONS, 0) or this_turn.get(index, 0)
    ):
        return True
    if ability.once_each_turn and this_turn.get(index, 0) >= 1:
        return True
    return ability.only_once and source.activations_ever.get(index, 0) >= 1


def record_activation(source: GameObject, ability: Ability, index: int) -> None:
    """Count an activation against every limit that could apply to it."""
    this_turn = source.activations_this_turn
    this_turn[index] = this_turn.get(index, 0) + 1
    source.activations_ever[index] = source.activations_ever.get(index, 0) + 1
    if ability.is_loyalty_ability:
        this_turn[LOYALTY_ACTIVATIONS] = this_turn.get(LOYALTY_ACTIVATIONS, 0) + 1


def activation_mana_cost(game: Game, source: GameObject, ability: Ability) -> ManaCost:
    """The mana an activation actually costs, after its own reductions.

    CR 702.193a/b: power-up subtracts the permanent's mana cost on the turn it
    entered, colored against colored and any excess against generic - the
    CR 118.7 reduction. An {X} in that mana cost is 0 on the battlefield
    (CR 107.3), so it reduces nothing.
    """
    mana = ability.cost.mana_component
    if not (
        mana
        and ability.reduced_by_own_mana_cost_on_entry
        and source.zone is Zone.BATTLEFIELD
        and source.entered_this_turn(game.turn)
    ):
        return mana
    own = game.characteristics(source).mana_cost.substitute_x(0)
    return mana.reduced_by_mana(own) if own else mana


def creatures_with_total_power(game: Game, candidates: list, needed: int) -> list | None:
    """Untapped creatures whose total power is at least ``needed`` (crew, CR
    702.122a; saddle, CR 702.171a), or None if every one together falls short.

    Which ones is the player's choice; without an agent, the fewest and
    weakest that suffice: the smallest single creature that is enough on its
    own, otherwise the strongest first until the total is reached - so a
    3-power cost taps one 3/3 rather than three 1/1s and a 5/5.
    """
    power = {obj.id: max(0, game.characteristics(obj).power or 0) for obj in candidates}
    if needed <= 0:
        return []
    if sum(power.values()) < needed:
        return None
    alone = sorted((o for o in candidates if power[o.id] >= needed), key=lambda o: (power[o.id], o.id))
    if alone:
        return [alone[0]]
    chosen, total = [], 0
    for obj in sorted(candidates, key=lambda o: (-power[o.id], o.id)):
        chosen.append(obj)
        total += power[obj.id]
        if total >= needed:
            return chosen
    return None


def _is_this_card(component: CostComponent) -> bool:
    """"Discard this card", "Exile this card from your hand" - paid by the source."""
    return component.filter is not None and component.filter.source_only


def _can_pay_activation(
    game: Game, source: GameObject, ability: Ability, x_value: int = 0
) -> bool:
    """Whether an ability's cost could be paid right now, for an announced X
    (CR 107.3a; zero when the cost has none)."""
    cost = ability.cost
    if cost.is_unparsed:
        return False

    player = game.player(source.controller)

    if cost.requires_tapping:
        if source.tapped:
            return False
        # CR 302.6: a creature's {T} ability needs it to have been controlled
        # since the turn began. A non-creature permanent has no such
        # restriction, which is why a Signet works the turn it lands.
        if game.characteristics(source).is_creature and source.summoning_sick:
            return False

    for component in cost.non_mana_components:
        if component.kind is CostKind.PAY_LIFE:
            from ..kernel.values import evaluate

            if player.life < evaluate(game, component.amount, controller=player.id):
                return False
        elif component.kind is CostKind.LOYALTY:
            # CR 606.4: the cost is putting on or removing loyalty counters.
            # A minus ability cannot be activated without the counters to pay
            # it - that is the whole shape of planeswalker resource management.
            from ..kernel.values import evaluate

            # CR 606.6: with [-X], X more than the loyalty it has cannot be
            # announced at all.
            change = evaluate(
                game, component.amount, controller=player.id, x_value=x_value
            )
            if change < 0 and source.counter_count("loyalty") < -change:
                return False
        elif component.kind in (CostKind.TAP_OTHER, CostKind.UNTAP_OTHER):
            # Offering an ability whose cost cannot be paid wastes a bot's
            # whole turn on a play it then has to abandon.
            from ..kernel.matching import find
            from ..kernel.values import evaluate

            wanted = max(1, evaluate(game, component.amount, controller=player.id))
            tapping = component.kind is CostKind.TAP_OTHER
            available = [
                obj
                for obj in find(
                    game, component.filter, source=source.id, controller=player.id
                )
                if obj.tapped is not tapping
            ]
            if component.total_power and tapping:
                # CR 702.122a: other creatures, never the source itself.
                available = [obj for obj in available if obj.id != source.id]
                needed = evaluate(game, component.amount, controller=player.id)
                if creatures_with_total_power(game, available, needed) is None:
                    return False
            elif len(available) < wanted:
                return False
        elif component.kind is CostKind.UNPARSED:
            return False
        else:
            # Sacrifice, discard, exile, mill, counters, energy: ask the same
            # dry run payment uses, so legality and payment cannot disagree.
            # Before this, "Sacrifice a Treasure" was offered with no Treasure
            # in play; the bot took it, payment refused, and it took it again
            # at the next priority - 258 times in one game, each a full board
            # recomputation, which is what kept a run at 49 of 50.
            try:
                _check_payable(game, player.id, component, source)
            except CastError:
                return False

    mana_cost = activation_mana_cost(game, source, ability).substitute_x(x_value)
    if mana_cost:
        if find_payment(player.mana_pool, mana_cost, life_available=player.life):
            return True
        if ability.is_mana_ability:
            # The planner asks this very question of every mana ability, so a
            # Signet's own {1} is left to its search rather than recursing.
            return _could_produce(game, source.controller, mana_cost)
        from .mana_plan import can_produce

        return can_produce(game, source.controller, mana_cost, source)
    return True


def _could_produce(game: Game, player_id: PlayerId, cost) -> bool:
    """A cheap upper bound on whether untapped sources could cover a cost.

    Counts available mana sources rather than solving the tap plan exactly. It
    can say yes when the colors do not actually work out, in which case the
    payment attempt fails and the cast is rewound - never the other way round,
    so it can never let an unpayable cost through.
    """
    available = 0
    for obj in game.permanents(player_id):
        if obj.tapped:
            continue
        chars = game.characteristics(obj)
        if chars.is_creature and obj.summoning_sick:
            continue
        if any(a.is_mana_ability for a in chars.abilities):
            available += 1
    return available >= cost.mana_value


def _pay_activation(
    game: Game, source: GameObject, ability: Ability, x_value: int = 0
) -> None:
    """Pay an activation cost, with X as announced (CR 107.3a, 601.2f-h)."""
    cost = ability.cost
    player = game.player(source.controller)

    if cost.requires_tapping:
        source.tapped = True
        game.emit(
            Event(EventKind.TAPPED, object_id=source.id, player=source.controller)
        )

    mana_cost = activation_mana_cost(game, source, ability).substitute_x(x_value)
    if mana_cost:
        payment = find_payment(player.mana_pool, mana_cost, life_available=player.life)
        if payment is None:
            _tap_for_mana(game, source.controller, mana_cost, source)
            payment = find_payment(
                player.mana_pool, mana_cost, life_available=player.life
            )
        if payment is None:
            raise CastError("cannot pay the mana cost")
        for kind, amount in payment.mana:
            player.mana_pool.remove(kind, amount)
        if payment.life:
            player.lose_life(payment.life)

    for component in cost.non_mana_components:
        if component.kind is CostKind.TAP_SELF:
            continue  # Already handled above.
        if component.kind is CostKind.LOYALTY:
            from ..kernel.values import evaluate

            change = evaluate(
                game, component.amount, controller=source.controller, x_value=x_value
            )
            if change >= 0:
                source.add_counters("loyalty", change)
            elif source.remove_counters("loyalty", -change) < -change:
                raise CastError("not enough loyalty counters")
            game.invalidate_characteristics()
            continue
        cycler = source.controller
        _pay_component(game, cycler, component, source)
        if (
            component.kind is CostKind.DISCARD
            and component.filter is not None
            and component.filter.source_only
            and is_cycling_ability(ability)
        ):
            # CR 702.29c-f: cycled - the card as it is now (it triggers from
            # wherever it went). TS: paying.ts `payActivation`.
            now = game.objects.get(source.superseded_by) or source
            game.emit(Event(EventKind.CYCLED, object_id=now.id, player=cycler, amount=x_value))


def is_cycling_ability(ability: Ability) -> bool:
    """CR 702.29a, 702.29e-f: cycling and every typecycling ability
    ("Islandcycling", "Basic landcycling"). TS `isCyclingAbility`."""
    return (ability.keyword or "").lower().endswith("cycling")

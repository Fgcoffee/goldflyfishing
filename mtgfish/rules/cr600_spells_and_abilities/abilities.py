"""Abilities (CR 113) and trigger conditions (CR 603).

Magic has exactly four kinds of ability, and the distinction is mechanical
rather than cosmetic:

* **Spell abilities** (CR 113.3a) are the instructions on an instant or
  sorcery. They function only while the spell is on the stack.
* **Activated abilities** (CR 113.3b) are ``cost: effect``. Anyone with
  priority who meets the timing restriction may activate them.
* **Triggered abilities** (CR 113.3c) start with "when", "whenever", or "at",
  and go on the stack the next time a player would receive priority.
* **Static abilities** (CR 113.3d) simply do something continuously, and never
  use the stack. CR 604.1: they are statements rather than instructions -
  there is nothing to activate and nothing to trigger.

The field that gets forgotten is ``functions_in`` (CR 113.6). An ability works
only on the battlefield unless it says otherwise - which is why Flashback works
from a graveyard and Cycling from hand, while a creature's tap ability does
nothing while the creature is in exile.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum

from ..cr100_game_concepts.cr118_costs import FREE, Cost
from ..kernel.enums import Timing, Zone
from ..kernel.events import EventKind
from ..kernel.query import ALWAYS, Condition, ObjectFilter, PlayerFilter
from .effects import Effect


class AbilityKind(IntEnum):
    SPELL = 0
    ACTIVATED = 1
    TRIGGERED = 2
    STATIC = 3


#: The default: abilities function on the battlefield only (CR 113.6).
BATTLEFIELD_ONLY = frozenset({Zone.BATTLEFIELD})
#: Spell abilities function on the stack (CR 113.6a).
STACK_ONLY = frozenset({Zone.STACK})


@dataclass(frozen=True, slots=True)
class TriggerCondition:
    """When a triggered ability triggers (CR 603.2).

    ``intervening_if`` is the clause that follows "if" *before* the effect, as
    in "At the beginning of your upkeep, if you control three or more Elves,
    draw a card." CR 603.4 makes this uniquely fiddly: the condition is checked
    both when the ability would trigger and again as it resolves, and the
    ability does nothing if it is false either time. Ordinary "if" clauses
    inside the effect are checked only on resolution, and live on the Effect.
    """

    event_kinds: frozenset[EventKind] = frozenset()

    #: Constraint on the object the event is about ("whenever a *creature you
    #: control* dies").
    subject: ObjectFilter | None = None
    #: Constraint on what caused the event ("whenever a creature is dealt
    #: damage *by a source you control*").
    source: ObjectFilter | None = None
    #: Constraint on the player the event is about ("whenever *an opponent*
    #: draws a card").
    players: PlayerFilter | None = None

    intervening_if: Condition = ALWAYS
    #: Part of the trigger event itself, checked only as the event happens
    #: and never again on resolution (CR 603.2): "whenever this creature
    #: attacks *while you control a creature with power 4 or greater*". Only
    #: an "if" right after the trigger condition is an intervening "if"
    #: (CR 603.4); "while" is not. ALWAYS means no constraint.
    trigger_if: Condition = ALWAYS

    #: "Whenever a player casts their *second* spell each turn": the trigger
    #: fires on the nth such event of the turn and on no other. Zero means
    #: every occurrence, which is the ordinary case.
    ordinal: int = 0

    #: Whole alternative conditions, for a disjunction whose halves are about
    #: different subjects. ``event_kinds`` can express "dies or is exiled"
    #: because both are about the same object; it cannot express "a creature
    #: dies or a creature *card* leaves your graveyard", because the two
    #: halves constrain different things.
    alternatives: tuple = ()

    #: Zones the ability's source must be in for the trigger to work. Dies
    #: triggers are the reason this is not simply the battlefield: the object
    #: is already in the graveyard when the ability triggers, and the game looks
    #: back in time (CR 603.10a, 603.6e).
    functions_in: frozenset[Zone] = BATTLEFIELD_ONLY

    #: State triggers (CR 603.8): conditions rather than events, which trigger
    #: again the moment they become true and only once while they stay true.
    #: CR 714.2b: for a Saga chapter ability, the chapter number. A chapter
    #: trigger is not "whenever a lore counter is added" - it fires only when
    #: the count *crosses* this number, so the check needs the value and the
    #: event's amount together. Zero for every non-chapter trigger.
    chapter: int = 0
    is_state_trigger: bool = False

    #: CR 309.4c: for a dungeon's room ability, the room's position on the
    #: dungeon counted from 1 at the topmost room. Every room shares one
    #: trigger condition - the owner's venture marker moving into *this*
    #: room - so the room is the whole of what tells them apart. Zero for
    #: every other trigger.
    room: int = 0

    #: Which counter a COUNTER_ADDED / COUNTER_REMOVED trigger cares about.
    #: Empty means any kind. "When the last defense counter is removed"
    #: (CR 310.12b) is about defense counters and nothing else, and without
    #: this a Siege would fire on every -1/-1 counter too.
    counter_kind: str = ""
    #: CR 603.2c, 122.1: "whenever *a* +1/+1 counter is put on ..." - each
    #: counter is an occurrence of the event, so putting three at once
    #: triggers three times. "One or more counters are put on" leaves this
    #: false and triggers once for the placement.
    each_counter: bool = False
    #: CR 603.2c: "whenever *one or more* creatures die" - everything that
    #: happened at once is one occurrence, however many objects it involved.
    #: The ability triggers once for the batch, and "that many" counts it.
    batched: bool = False

    #: CR 603.2f: some triggers fire at most once in a turn.
    once_each_turn: bool = False

    #: For PHASE_BEGAN: which phases, as ``Phase`` values. "At the beginning
    #: of combat" (CR 507.1) and "at the beginning of your precombat main
    #: phase" (CR 505.1a) share the event and differ only here. Empty means
    #: any phase.
    phases: frozenset[int] = frozenset()
    #: For STEP_BEGAN: which steps, as ``Step`` values - "at end of combat" is
    #: the end of combat step beginning (CR 511.2). Empty means any step.
    steps: frozenset[int] = frozenset()

    #: For damage events: the damage must have been dealt to a player, not to
    #: a permanent. "Deals combat damage to a player" names its recipient, and
    #: combat damage to a blocking creature is combat damage too.
    to_player: bool = False

    #: CR 508.3a: "whenever [a creature] attacks [a player, planeswalker, or
    #: battle]" triggers only if it is declared attacking that player or
    #: permanent. Read off the ATTACKS event (``amount`` the defending player,
    #: ``data[0]`` the planeswalker or battle attacked, no object for a
    #: player). 0: no constraint; 1: you; 2: you or a planeswalker you
    #: control; 3: an opponent; 4: an opponent or a planeswalker an opponent
    #: controls; 5: a battle; 6: a player, any player; 7: enchanted player
    #: (the player the source Aura is attached to, CR 303.4b); 8: one or more
    #: opponents, once for all of them (CR 603.2c). "Attacks you" is
    #: attacking that player, not a planeswalker or battle (CR 506.2,
    #: 508.1b). "One or more creatures attack a player" with 6 triggers once
    #: for each player they attack (one batch per defending player).
    attacked: int = 0

    #: "Is put into your graveyard *from your library*": the zones the object
    #: must have come from, read off the event's ``from_zone``. Empty means
    #: anywhere - "from anywhere" (CR 603.6c) or no origin named.
    from_zones: frozenset[Zone] = frozenset()

    #: "Is put into exile *from the battlefield*", "leaves the battlefield
    #: *without dying*": the zones the object must have gone to, read off
    #: the event's ``to_zone`` (a LEAVES_BATTLEFIELD event carries it).
    #: Empty means anywhere. Left out of ``repr``, so adding it didn't
    #: change the census hash of every trigger.
    to_zones: frozenset[Zone] = field(default=frozenset(), repr=False)

    #: CR 700.14: "whenever you expend N" - the EXPENDED event for total N.
    expend: int = 0

    #: Set for abilities that trigger on the source leaving the battlefield, so
    #: the engine knows to evaluate them against last-known information
    #: (CR 603.6e, 608.2g).
    uses_last_known_information: bool = False
    #: CR 702.55a: the object was put where the event says during its own
    #: resolution - "when this spell is put into a graveyard during its
    #: resolution", which a countered spell is not.
    during_own_resolution: bool = False
    #: "Whenever you cast a spell that targets this creature, put a +1/+1
    #: counter on *it*", "a spell that targets only a single creature, gain
    #: control of *that creature*": the effect's "it" is what the spell
    #: targets (the subject's ``targets_matching``, CR 115.1, 601.2c), not the
    #: spell the event is about. False: the event's object, as for any trigger.
    remembers_target: bool = False
    #: "Whenever you cast a spell with {X} in its mana cost, ... put X +1/+1
    #: counters on it" (Zaxara): the effect's X is the X of the spell the
    #: event is about (CR 107.3e), fixed as the ability goes on the stack.
    #: False: X is the source's own, as for any ability.
    x_of_spell: bool = False

    #: "Is tapped for mana *of the chosen color*" (Gauntlet of Power): the
    #: mana, as the event's data gives its colours, includes that one.
    mana_of_chosen_color: bool = field(default=False, repr=False)
    #: "Whenever you tap a permanent *for {C}*" (CR 106.12a): that some of the
    #: mana produced was colorless.
    colorless_mana: bool = field(default=False, repr=False)

    text: str = ""

    def __str__(self) -> str:
        return self.text or "/".join(sorted(k.name for k in self.event_kinds))


@dataclass(frozen=True, slots=True)
class Ability:
    """One ability of a card, token, or emblem."""

    kind: AbilityKind
    effects: tuple[Effect, ...] = ()
    text: str = ""

    # -- activated ----------------------------------------------------------
    cost: Cost = FREE
    timing: Timing = Timing.INSTANT
    #: CR 605: a mana ability does not use the stack and cannot be responded
    #: to. An activated ability qualifies when it has no target, could add mana,
    #: and is not a loyalty ability (CR 605.1a).
    is_mana_ability: bool = False
    #: CR 606: loyalty abilities are sorcery-speed and once per turn per
    #: permanent, and their cost is a loyalty counter change.
    is_loyalty_ability: bool = False
    #: CR 602.5b and friends: "activate only once each turn".
    once_each_turn: bool = False
    #: CR 602.5b: "activate only once" - once for as long as the object
    #: exists, which CR 400.7 ends at a zone change.
    only_once: bool = False
    #: CR 702.193a/b: power-up's cost is reduced by the permanent's own mana
    #: cost on the turn it entered, symbol by symbol as CR 118.7 reduces.
    reduced_by_own_mana_cost_on_entry: bool = False
    activation_condition: Condition = ALWAYS
    #: CR 602.2: who else may activate it - "any player", or "opponents" for
    #: "only your opponents may activate this ability" (not its controller).
    activators: str = ""

    # -- triggered ----------------------------------------------------------
    trigger: TriggerCondition | None = None

    # -- static -------------------------------------------------------------
    #: For static abilities, the condition under which they apply at all
    #: ("as long as you control a Forest").
    static_condition: Condition = ALWAYS

    # -- shared -------------------------------------------------------------
    #: CR 113.6. Overridden for abilities that work in hand, graveyard, or exile.
    functions_in: frozenset[Zone] = BATTLEFIELD_ONLY
    #: The keyword this ability came from, if any. Lets the engine answer "does
    #: this creature have flying?" without re-reading text.
    keyword: str = ""
    #: CR 607: linked abilities refer to each other ("exile it" / "you may play
    #: that card"). Two abilities on the same object sharing a link id are
    #: linked.
    link_id: int = 0
    #: CR 702.16a: the "from [quality]" of Protection and Hexproof from, as a
    #: filter over the *source*. Without it protection is a blanket ban, which
    #: over-protects: protection from red must not stop a white spell.
    quality: object | None = None
    #: CR 702.16n: "This effect doesn't remove this Aura" - what this
    #: protection leaves attached though it has the stated quality.
    leaves_attached: object | None = None
    #: CR 118.9: an alternative cost this object offers (Flashback, Evoke).
    #: Carried on a static ability because that is what it is - a continuously
    #: applying permission to pay something else.
    alternative_cost: object | None = None
    #: CR 118.8: an additional cost imposed by this object (Kicker, Casualty).
    additional_cost: object | None = None
    #: CR 714: which chapter of a Saga this ability is. Zero for everything
    #: else. Needed by the state-based action that sacrifices a finished Saga.
    chapter: int = 0
    #: CR 604.3: a characteristic-defining ability defines a characteristic
    #: rather than changing one. It functions in every zone, applies in layer
    #: 7a, and CR 613.8a excludes it from depending on ordinary effects.
    is_characteristic_defining: bool = False
    #: CR 305.6: this ability comes from a basic land type rather than the card,
    #: so it must vanish when the type does. Marked rather than inferred because
    #: "Nonbasic lands are Mountains" has to strip exactly these.
    from_land_type: bool = False
    #: True when the parser could not fully read the ability. Such an ability
    #: is registered so it is visible in the coverage report, but never fires.
    unparsed: bool = False
    #: CR 603.7c: a delayed triggered ability made by a resolving effect
    #: refers to the objects that effect acted on, and carries them from the
    #: moment it triggers to its own resolution, where "it" still means them.
    remembered: tuple[int, ...] = ()

    # -- construction helpers ----------------------------------------------

    @classmethod
    def static(cls, *effects: Effect, condition: Condition = ALWAYS, text: str = "") -> Ability:
        return cls(
            AbilityKind.STATIC, effects=effects, static_condition=condition, text=text
        )

    @classmethod
    def activated(
        cls,
        cost: Cost,
        *effects: Effect,
        timing: Timing = Timing.INSTANT,
        text: str = "",
    ) -> Ability:
        return cls(AbilityKind.ACTIVATED, effects=effects, cost=cost, timing=timing, text=text)

    @classmethod
    def triggered(
        cls, trigger: TriggerCondition, *effects: Effect, text: str = ""
    ) -> Ability:
        return cls(
            AbilityKind.TRIGGERED,
            effects=effects,
            trigger=trigger,
            functions_in=trigger.functions_in,
            text=text,
        )

    @classmethod
    def spell(cls, *effects: Effect, text: str = "") -> Ability:
        return cls(AbilityKind.SPELL, effects=effects, functions_in=STACK_ONLY, text=text)

    @classmethod
    def unreadable(cls, text: str) -> Ability:
        """An ability we could not parse.

        It exists as an object so the card reports honestly, and it never does
        anything, because an ability the engine does not understand must not be
        allowed to guess.
        """
        from .effects import unparsed as unparsed_effect

        return cls(AbilityKind.STATIC, effects=(unparsed_effect(text),), text=text, unparsed=True)

    # -- queries ------------------------------------------------------------

    @property
    def uses_stack(self) -> bool:
        """Static abilities and mana abilities never use the stack (CR 605.3b)."""
        if self.kind is AbilityKind.STATIC:
            return False
        return not self.is_mana_ability

    @property
    def is_targeted(self) -> bool:
        return any(node.is_targeted for effect in self.effects for node in effect.walk())

    def functions_in_zone(self, zone: Zone) -> bool:
        return zone in self.functions_in

    def __str__(self) -> str:
        if self.text:
            return self.text
        if self.kind is AbilityKind.ACTIVATED:
            return f"{self.cost}: {'; '.join(str(e) for e in self.effects)}"
        if self.kind is AbilityKind.TRIGGERED:
            return f"{self.trigger}: {'; '.join(str(e) for e in self.effects)}"
        return "; ".join(str(e) for e in self.effects)


@dataclass(slots=True)
class DelayedTrigger:
    """A trigger created by a resolving spell or ability (CR 603.7).

    "At the beginning of the next end step, sacrifice it" is not an ability of
    any object - it is a delayed trigger set up by the effect that created it.
    It fires at most once unless it says otherwise, and it remembers who
    created it because that player controls it.
    """

    trigger: TriggerCondition
    effects: tuple[Effect, ...]
    controller: int
    source: int
    #: Delayed triggers usually fire once and then vanish (CR 603.7b).
    repeating: bool = False
    expired: bool = False
    #: "Whenever you cast a creature spell this turn": the turn it lasts for;
    #: 0 for one that waits until it happens.
    last_turn: int = 0
    #: Objects the effect referred to when it was created, remembered because
    #: the trigger fires later and the references must survive.
    remembered: tuple[int, ...] = field(default_factory=tuple)
    #: A whole ability of its own ("when you next cast a creature spell this
    #: turn, that creature ..."): its condition is asked as any triggered
    #: ability's is, and "it" is what that names.
    own: "Ability | None" = None

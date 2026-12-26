"""The Game: the single owner of all mutable state.

Everything the rules touch lives here or hangs off here. Two design choices
carry most of the weight:

**One object table.** ``Game.objects`` maps every ``ObjectId`` to its
``GameObject``; zones hold ids, not objects. A card therefore cannot end up in
two zones because two lists disagreed, which is a bug class this design simply
does not have.

**Determinism by construction.** Every shuffle and every random choice draws
from ``Game.rng``, seeded per game. Nothing iterates an unordered set, and
nothing depends on string hashing. This is not tidiness - replay reconstructs a
game from its seed alone, so any ambient randomness would make the replay show
a different game from the one the statistics came from.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Iterator, Protocol

from ..cr100_game_concepts.player import Player
from ..cr200_parts_of_a_card.characteristics import Characteristics, from_face
from ..cr600_spells_and_abilities.abilities import Ability
from ..cr600_spells_and_abilities.effects import Effect
from .enums import CardType, Layout, LossReason, Phase, Step, Zone
from .events import Event, EventKind
from .gameobject import GameObject, ObjectKind
from .ids import NO_OBJECT, NO_PLAYER, IdAllocator, ObjectId, PlayerId
from .log import GameLog
from .relaxations import STRICT, Relaxations


class AbilityProvider(Protocol):
    """Supplies the abilities of a card face.

    The seam between the rules engine and the parser. The engine never reads
    oracle text; it asks for abilities. Tests inject hand-written ones, and the
    parser plugs in here once it exists, without the engine changing at all.
    """

    def abilities_for(self, card: object, face_index: int) -> tuple[Ability, ...]: ...


class UnparsedAbilityProvider:
    """The honest default: every face with rules text has one unparsed ability.

    Not an empty tuple. A card whose text we cannot read is a card whose
    behaviour is missing, and the coverage report needs to be able to say so.
    Returning nothing would make a Wrath of God look like a blank piece of
    cardboard that the engine was perfectly happy with.
    """

    def abilities_for(self, card: object, face_index: int) -> tuple[Ability, ...]:
        try:
            face = card.faces[face_index]  # type: ignore[attr-defined]
        except (AttributeError, IndexError):
            return ()
        text = (face.oracle_text or "").strip()
        if not text:
            return ()
        return (Ability.unreadable(text),)




#: Nonmodal double-faced layouts whose back face can be up (CR 712.1, 310.11).
#: A melded permanent's mana value is the sum of its fronts (CR 712.8g) and is
#: not this.
_TRANSFORMING_LAYOUTS = frozenset({Layout.TRANSFORM, Layout.BATTLE})

#: Alternative costs whose payment exiles the spell, instead of letting it go
#: anywhere else, when it leaves the stack - lower-cased keyword names, as
#: ``GameObject.alternative_cost_paid`` records them.
_EXILED_WHEN_IT_LEAVES_THE_STACK = frozenset(
    {"flashback", "jump-start", "harmonize"}
)

#: Events that can amount to a CR 700 happening - descending, a crime,
#: expending - which ``cr700_general`` announces in turn.
_GENERAL_TERM_EVENTS = frozenset(
    {EventKind.ZONE_CHANGE, EventKind.CAST_SPELL, EventKind.PUT_ON_STACK}
)


#: The events ``Game.turn_objects`` keeps (F132): the ones an ordinal
#: trigger can name the object of.
TURN_OBJECT_EVENTS = frozenset({EventKind.CAST_SPELL, EventKind.ATTACKS})


def draw_step_start_key(player_id: int) -> tuple:
    """The turn-history key holding how many cards a player had drawn this
    turn as their draw step began (CR 504.1): "the first one they draw in
    each of their draw steps" is the one that takes them one past it."""
    return ("draw_step", int(player_id), "start")


def targeted_count_key(object_id: int, who) -> tuple:
    """The turn-history key counting how many times this turn an object
    became the target of a spell or ability controlled by ``who`` (a player
    id, or "any" for anyone's)."""
    return (int(EventKind.TARGETED), "object", int(object_id), who)

@dataclass(slots=True)
class ContinuousEffect:
    """One active continuous effect, awaiting application by the layer system.

    Created by a resolved spell (CR 611.2) or generated from a static ability
    (CR 611.3). Ordered by ``timestamp`` within its layer (CR 613.7).
    """

    effect: Effect
    source: ObjectId
    controller: PlayerId
    timestamp: int
    layer: int
    duration: int
    #: The turn this started applying on. "Until your next turn" and "until
    #: the end of your next turn" cannot be resolved into a turn number when
    #: the effect is created - an extra turn taken in between changes which
    #: turn that is - so the turn it began on is recorded and the expiry check
    #: asks whether the controller has since begun a later one.
    created_turn: int = 0
    #: The static ability that generated this, when one did. Kept so the layer
    #: system can ask whether that ability still exists after earlier effects in
    #: the same layer have been applied - which is what lets Blood Moon shut
    #: Urborg off rather than merely reorder it.
    ability: object | None = None
    #: For effects from static abilities: they stop applying the instant the
    #: source stops existing or stops having the ability, so they are
    #: regenerated rather than persisted.
    from_static_ability: bool = False
    #: CR 613.8a's third clause: a characteristic-defining ability and an
    #: ordinary effect never depend on one another.
    is_cda: bool = False
    expired: bool = False


@dataclass(slots=True)
class Game:
    """A game in progress."""

    players: list[Player] = field(default_factory=list)
    objects: dict[ObjectId, GameObject] = field(default_factory=dict)

    # -- shared zones (CR 403, 405, 406, 408) -------------------------------
    battlefield: list[ObjectId] = field(default_factory=list)
    #: Index -1 is the top of the stack: the next thing to resolve.
    stack: list[ObjectId] = field(default_factory=list)
    #: CR 406.1, 406.2: a holding area, and exiling is moving an object into
    #: it from wherever it was. Unordered as far as the rules go, so CR 406.4
    #: and CR 406.5 - which say how to keep the physical piles straight - have
    #: nothing to ask of a simulator, and CR 406.8's older name for the zone
    #: never appears.
    #:
    #: CR 406.3 is only half true here: an exiled card is face up, and
    #: exiling *face down* (CR 406.3a, 406.3b) is not implemented. It is also
    #: unreachable - no effect can say it - so the gap is in the parser's
    #: vocabulary rather than in this zone.
    exile: list[ObjectId] = field(default_factory=list)
    #: CR 408.1: for the objects that sit outside the game and act on it -
    #: which in Commander (CR 408.3) means each player's commander, put here
    #: by CR 903.6, and the emblems CR 408.2 and CR 114.2 create.
    command: list[ObjectId] = field(default_factory=list)

    ids: IdAllocator = field(default_factory=IdAllocator)
    rng: random.Random = field(default_factory=random.Random)
    log: GameLog = field(default_factory=GameLog)
    ability_provider: AbilityProvider = field(default_factory=UnparsedAbilityProvider)
    #: Rules suspended for this game (see ``rules.relaxations``). Only the
    #: sandbox ever sets anything here; a simulated game is always ``STRICT``,
    #: and the default is shared rather than built per game because it is
    #: frozen and every game's copy would be identical.
    relaxations: Relaxations = STRICT

    # -- turn state ---------------------------------------------------------
    turn: int = 0
    #: Turn order, fixed at the start and never reordered. Players who leave
    #: stay in the list so historical references still resolve (CR 800.4).
    turn_order: list[PlayerId] = field(default_factory=list)
    active_player: PlayerId = NO_PLAYER
    priority_player: PlayerId = NO_PLAYER
    phase: Phase = Phase.BEGINNING
    step: Step = Step.UNTAP

    # -- continuous effects and triggers ------------------------------------
    continuous_effects: list[ContinuousEffect] = field(default_factory=list)
    #: Triggered abilities that have triggered but not yet been put on the
    #: stack (CR 603.3): they wait for a player to receive priority. Each is a
    #: ``triggers.PendingTrigger``, which carries the controller read when the
    #: ability triggered - by the time it reaches the stack its source may be
    #: gone, and CR 603.3d still puts it under whoever controlled it then.
    pending_triggers: list = field(default_factory=list)
    delayed_triggers: list = field(default_factory=list)
    #: CR 702.192a: how many times each player's spells of each name have
    #: resolved this game, keyed by (controller, lower-case name). Paradigm's
    #: "the first time a spell you control with this name has resolved".
    spell_resolutions: dict = field(default_factory=dict)
    #: State triggers (CR 603.8) whose condition is currently true and which
    #: have already fired for it. They re-arm only once the condition goes
    #: false, or a permanently-true condition would trigger endlessly.
    armed_state_triggers: dict = field(default_factory=dict)

    #: Bumped whenever anything could change a derived characteristic, which
    #: invalidates every cached ``Characteristics`` at once.
    epoch: int = 0
    #: The whole-board layer computation, cached against ``epoch``. CR 613.6
    #: makes each layer depend on the previous one across every object, so the
    #: board is computed together and memoised together.
    _board: dict | None = None
    _board_epoch: int = -1
    #: Set while the layer system is mid-computation. Filter evaluation reads
    #: partially-applied characteristics from here instead of recursing back
    #: into the computation that is asking the question.
    board_in_progress: dict | None = None

    # -- game outcome -------------------------------------------------------
    game_over: bool = False
    winners: tuple[PlayerId, ...] = ()

    #: Maps every object a commander has ever been to the identity it started
    #: with. A commander changing zones becomes a new object (CR 400.7), but
    #: CR 903.10 tracks damage per commander across all of them, so the chain
    #: has to be followed.
    commander_origin: dict[ObjectId, ObjectId] = field(default_factory=dict)

    #: Active replacement and prevention effects (CR 614, 615).
    replacement_effects: list = field(default_factory=list)
    #: Which abilities watch which event kind, so an event does not have to
    #: walk the board to find out that nothing cares. Keyed by epoch and by
    #: how many objects are in the watched zones - see ``triggers._watchers``.
    _trigger_index: dict | None = None
    _trigger_index_key: tuple = ()
    #: How many actions have been taken this game, and what the last one was.
    #: See ``rules.cr500_turn_structure.cr500_turn.ACTION_BUDGET``: a game that spends its budget is
    #: stopped and reported rather than left to run, because the alternative
    #: is a simulator that hangs.
    actions_taken: int = 0
    runaway: str = ""
    #: The steps and repetition runs of the current priority window, for
    #: noticing a loop. See rules.kernel.loops.
    loop_window: object | None = None
    #: Actions belonging to a loop already shortcut this turn, which the
    #: player does not take again - the result has been applied.
    exhausted_loop_steps: set = field(default_factory=set)
    #: Actions of a loop that killed a player and may carry on against the
    #: next one, which the bot's repetition cap must not cut short.
    continuing_loop_steps: set = field(default_factory=set)
    #: What happened to every loop this game, for the report.
    loops: list = field(default_factory=list)
    #: CR 104.4b: the game ended as a draw on a loop nothing could stop.
    loop_draw: bool = False
    #: Set while a shortcut is applied, so its lump sum does not fire the
    #: cycle's own triggers a second time.
    suppress_triggers: bool = False
    #: The turn a loop shortcut last ran. A game won by a drain loop that
    #: combat damage set off happens on a turn with combat damage in it, and
    #: without this it was reported as won by combat.
    last_loop_turn: int = -1
    #: What happened this turn, as (event kind, player) -> total amount, and
    #: (event kind, player, "count") -> how many times. Cleared at the start
    #: of every turn. A counter rather than a list of events: the cards that
    #: ask about this want "how many" or "did it happen", and a 100-turn
    #: stall-out would otherwise accumulate a lot of nothing.
    turn_history: dict = field(default_factory=dict)
    #: CR 705: the coins the last flip instruction flipped, true for heads.
    coins_flipped: tuple[bool, ...] = ()
    #: CR 701.30d: who won the last clash, or nobody.
    clash_winner: PlayerId = NO_PLAYER
    #: F132: what this turn's spells and attacks were about, as (event kind,
    #: player, object id, characteristics then) - for an ordinal that names
    #: what it counts ("their first noncreature spell each turn", "this
    #: creature attacks for the first time each turn", CR 603.2). Each object
    #: is kept as it was then: the spell has since resolved or been countered,
    #: or the creature changed, and it still counted. Cleared with
    #: ``turn_history``. The engine's ``turnObjects`` keeps more kinds.
    turn_objects: list = field(default_factory=list)
    #: CR 603.2c: which events happened *at the same time*. Bumped wherever
    #: one simultaneous action ends and the next begins - each instruction
    #: of a resolving spell or ability (CR 608.2c), each round of
    #: state-based actions (CR 704.3), each time triggers are put on the
    #: stack. A "whenever one or more ..." ability triggers once per value.
    event_batch: int = 0
    #: CR 603.10a: the permanents that have left the battlefield so far in
    #: ``departed_batch``, as their pre-move objects. Objects leaving at the
    #: same time are moved one after another, so a later one's look-back
    #: triggers must still find the earlier ones as they were.
    departed_in_batch: list = field(default_factory=list)
    #: CR 608.2: the spell resolving right now, if any - which "put into a
    #: graveyard during its resolution" (CR 702.55a) asks about.
    resolving_spell: ObjectId = NO_OBJECT
    departed_batch: int = -1
    #: The triggered abilities that said "this ability triggers only once each
    #: turn" and have triggered this turn, as (object id, ability). Cleared
    #: with ``turn_history``; a new object is a new id (CR 400.7).
    triggered_once_this_turn: set = field(default_factory=set)
    #: Modes chosen by abilities asking for one that "hasn't been chosen",
    #: and "hasn't been chosen this turn" (``cr601_casting.legal_modes``).
    modes_chosen: set = field(default_factory=set)
    modes_chosen_this_turn: set = field(default_factory=set)
    #: Permissions (CR 113.6) - the mirror of restrictions. Cached the same
    #: way and invalidated by the same epoch, because both are derived from
    #: the same static abilities.
    standing_permissions: list = field(default_factory=list)
    permissions_cache: list | None = None
    permissions_epoch: int = -1
    #: Replacement effects derived from permanents' static abilities, cached
    #: the same way and invalidated by the same epoch.
    static_replacements_cache: list | None = None
    static_replacements_epoch: int = -1
    #: Prohibitions from resolved spells, which outlive their source
    #: (CR 611.2b). Those from static abilities are rebuilt each epoch instead.
    standing_restrictions: list = field(default_factory=list)
    #: Blocking requirements from resolved effects ("target creature blocks
    #: this creature this combat if able"), which outlive the resolution and
    #: end with their duration (CR 611.2b). ``restrictions.Requirement``.
    standing_requirements: list = field(default_factory=list)
    #: CR 101.1: rules a card has switched off, and for whom. See
    #: ``cr100_game_concepts/cr101_rule_overrides.py`` - the golden rule's
    #: seam for the rules that are about the game rather than about an object.
    rule_overrides: list = field(default_factory=list)
    restrictions_cache: list | None = None
    restrictions_epoch: int = -1
    #: CR 406.6 with CR 607: one ability exiles cards and another refers to
    #: them, and once a card is in exile nothing about it says how it got
    #: there - so the link is recorded here, keyed by the object that exiled
    #: them.
    exiled_with: dict = field(default_factory=dict)
    #: The current combat, if any (CR 506). Recreated each combat phase.
    combat: object | None = None
    #: Commanders that have arrived in a graveyard or exile since state-based
    #: actions were last checked. CR 903.9a's option applies only to those, and
    #: only until the next check - a commander that has sat in a graveyard
    #: through a check stays there.
    commanders_awaiting_zone_choice: list[ObjectId] = field(default_factory=list)
    #: CR 731.1: True for day, False for night, None for neither. "Neither" is
    #: a real state - the game has no day/night designation until something
    #: creates one - so this is deliberately three-valued.
    day_night: bool | None = None
    #: Spells cast during the current turn and the previous one, which is what
    #: CR 731.2's day/night flip reads.
    spells_cast_this_turn: int = 0
    spells_cast_last_turn: int = 0
    #: CR 724: set when an effect ends the turn. The turn loop skips straight
    #: to cleanup rather than finishing the remaining steps.
    end_turn_requested: bool = False
    #: Steps to skip, by Step value, cleared as each turn ends.
    skipped_steps: set = field(default_factory=set)
    #: Extra turns waiting to be taken (CR 500.7), in the order created.
    extra_turns: list[PlayerId] = field(default_factory=list)
    #: Decision-makers, one per player. Absent means "take the default", which
    #: keeps the rules engine runnable and testable without any AI at all.
    #: CR 716.2b and 719.3b: designations that live beside the object rather
    #: than on it. Both are explicitly non-copiable and both end when the
    #: permanent leaves the battlefield, so they are keyed by object id and
    #: dropped on zone change - a new object has never been solved.
    #: CR 500.8: extra phases and steps, taken after the current one finishes.
    extra_phases: list = field(default_factory=list)
    extra_steps: list = field(default_factory=list)
    #: CR 701.34: the last vote's tally, so a later sentence can ask who won.
    last_vote: dict = field(default_factory=dict)

    #: CR 723.1: who is making a player's decisions, when it is not them.
    #: Keyed by the controlled player; CR 723.1a says the latest such effect
    #: wins, which a dict gives for free.
    controlled_players: dict = field(default_factory=dict)
    #: CR 727.1: set when an effect restarts the game. The turn loop sees it,
    #: ends this game without a winner, and the runner starts a new one.
    restart_requested: bool = False
    #: CR 727.1a: who goes first in the restarted game.
    restart_starting_player: object = None
    #: CR 722.3b: permanents currently carrying the prepared designation.
    prepared_permanents: set = field(default_factory=set)
    #: The decks this game was built from, kept so CR 727 can rebuild it.
    source_decks: list = field(default_factory=list)
    #: Where the simulator watches from. ``None`` in ordinary play and in the
    #: rules tests, so nothing pays for statistics it does not want.
    observer: object = None
    #: How many events have been announced: two readings of it say whether
    #: anything happened in between ("if you do", CR 608.2c).
    events_emitted: int = 0

    class_levels: dict[ObjectId, int] = field(default_factory=dict)
    solved_permanents: set[ObjectId] = field(default_factory=set)

    agents: dict[PlayerId, object] = field(default_factory=dict)
    #: CR 309.2: the dungeon cards players may bring into the game, which
    #: begin outside it. Empty until a player first ventures, when the rules'
    #: own set is loaded (``cr309_dungeons.available_dungeons``); a test may
    #: supply its own.
    dungeons: tuple = ()
    #: Where MTG Arena's conjure finds a card by the name its text prints:
    #: anything with ``lookup(name) -> card or None``, such as
    #: ``data.db.CardDatabase``. ``None`` means this game has no catalogue,
    #: and a conjure logs that it could not happen rather than guessing.
    card_catalog: object = None
    #: MTG Arena's "perpetually": the changes bound to each card for the rest
    #: of the game, keyed by object id (see
    #: ``cr700_additional_rules/digital_mechanics.py``). A zone change carries
    #: them to the new object, which is the whole of what "perpetually" adds.
    perpetual: dict = field(default_factory=dict)
    #: CR 608.2h: what each object a cost consumed was as it was paid,
    #: keyed by the object's id (``cr601_casting._record_paid``). "The
    #: sacrificed creature's power" reads it; the object itself, once moved,
    #: is off the board and reads as printed.
    cost_paid_last_known: dict = field(default_factory=dict)

    def is_controlled(self, player_id: PlayerId) -> bool:
        """CR 723.1: whether someone else is making this player's decisions."""
        controller = self.controlled_players.get(player_id)
        return controller is not None and controller != player_id

    def concede(self, player_id: PlayerId) -> bool:
        """CR 104.3a: a player may concede at any time.

        CR 723.6 is the reason this is a method rather than a loss reason the
        agent can return: a player being controlled may still concede, but the
        player controlling them may *not* concede on their behalf. Conceding is
        the one decision control never transfers, so it is taken by the player
        directly and never routed through ``agent_for``.
        """
        from .enums import LossReason

        self.player_loses(player_id, LossReason.CONCEDE)
        return True

    def agent_for(self, player_id: PlayerId) -> object | None:
        """Whoever is making this player's decisions right now.

        CR 723.5: while a player is controlled, the controlling player makes
        every choice the controlled player would make. CR 723.3 is the part
        that is easy to get wrong - only *control of the player* changes.
        Their permanents are still theirs, they are still the active player on
        their own turn, and CR 723.5a says their resources pay their costs.
        So this redirects the decisions and nothing else.
        """
        controller = self.controlled_players.get(player_id)
        if controller is not None and controller != player_id:
            return self.agents.get(controller)
        return self.agents.get(player_id)

    def control_player(self, controlled: PlayerId, controller: PlayerId) -> None:
        """CR 723.1: take control of another player."""
        self.controlled_players[controlled] = controller
        self.log.record(
            self,
            f"{self.player(controller).name} controls {self.player(controlled).name}",
            kind="control-player",
            player=controller,
        )

    def release_player(self, controlled: PlayerId) -> None:
        """The controlling effect ends (CR 723.1)."""
        if self.controlled_players.pop(controlled, None) is not None:
            self.log.record(
                self,
                f"{self.player(controlled).name} is no longer controlled",
                kind="control-player",
                player=controlled,
            )

    # ---------------------------------------------------------------------
    # Players
    # ---------------------------------------------------------------------

    def player(self, player_id: PlayerId) -> Player:
        return self.players[player_id]

    @property
    def living_players(self) -> list[Player]:
        return [p for p in self.players if not p.has_lost]

    def opponents(self, player_id: PlayerId) -> list[PlayerId]:
        return [p.id for p in self.players if p.id != player_id and not p.has_lost]

    def turn_order_from(self, start: PlayerId) -> list[PlayerId]:
        """Living players in turn order, beginning with ``start``.

        Players who have left the game are skipped but keep their seat, so the
        order of the survivors never changes (CR 800.4).
        """
        if not self.turn_order:
            return []
        try:
            offset = self.turn_order.index(start)
        except ValueError:
            offset = 0
        rotated = self.turn_order[offset:] + self.turn_order[:offset]
        return [p for p in rotated if not self.players[p].has_lost]

    def apnap_order(self) -> list[PlayerId]:
        """Active Player, Non-Active Player order (CR 101.4).

        The order in which simultaneous choices are made and simultaneous
        triggers are put on the stack. Used constantly, and getting it wrong
        changes which trigger resolves first.
        """
        return self.turn_order_from(self.active_player)

    def next_player(self, after: PlayerId) -> PlayerId:
        order = self.turn_order_from(after)
        return order[1] if len(order) > 1 else after

    # ---------------------------------------------------------------------
    # Zones
    # ---------------------------------------------------------------------

    def zone_list(self, zone: Zone, player: PlayerId = NO_PLAYER) -> list[ObjectId]:
        """The list backing a zone. Shared zones ignore ``player``."""
        if zone is Zone.BATTLEFIELD:
            return self.battlefield
        if zone is Zone.STACK:
            return self.stack
        if zone is Zone.EXILE:
            return self.exile
        if zone is Zone.COMMAND:
            return self.command
        if player == NO_PLAYER:
            raise ValueError(f"{zone.name} is player-owned; a player is required")
        return self.players[player].zone(zone)

    def objects_in(self, zone: Zone, player: PlayerId = NO_PLAYER) -> Iterator[GameObject]:
        for object_id in self.zone_list(zone, player):
            yield self.objects[object_id]

    def permanents(self, controller: PlayerId | None = None) -> Iterator[GameObject]:
        """Every permanent, optionally filtered by controller.

        Phased-out permanents are excluded: CR 702.26a says they are treated as
        though they do not exist.
        """
        for object_id in self.battlefield:
            obj = self.objects[object_id]
            if obj.phased_out:
                continue
            if controller is None or obj.controller == controller:
                yield obj

    # ---------------------------------------------------------------------
    # Object lifecycle
    # ---------------------------------------------------------------------

    def create_object(
        self,
        card: object,
        owner: PlayerId,
        zone: Zone,
        *,
        kind: ObjectKind = ObjectKind.CARD,
        face_index: int = 0,
        to_top: bool = False,
    ) -> GameObject:
        """Put a new object into a zone."""
        obj = GameObject(
            id=self.ids.object_id(),
            kind=kind,
            owner=owner,
            controller=owner,
            base_controller=owner,
            zone=zone,
            card=card,
            face_index=face_index,
            timestamp=self.ids.timestamp(),
        )
        self.objects[obj.id] = obj
        target = self.zone_list(zone, owner)
        if to_top:
            target.insert(0, obj.id)
        else:
            target.append(obj.id)
        return obj

    def _exiled_as_it_leaves_the_stack(self, obj: GameObject) -> bool:
        """Whether a spell is exiled rather than going anywhere else."""
        if obj.alternative_cost_paid.lower() in _EXILED_WHEN_IT_LEAVES_THE_STACK:
            return True
        # CR 702.127a: aftermath asks where the spell was cast from, not how
        # it was paid for.
        return obj.cast_from is Zone.GRAVEYARD and self.characteristics(
            obj
        ).has_keyword("Aftermath")

    def move_object(
        self,
        obj: GameObject,
        to_zone: Zone,
        *,
        to_player: PlayerId | None = None,
        to_top: bool = False,
        position: int | None = None,
        face_down: str | None = None,
        transformed: bool = False,
    ) -> GameObject:
        """Move an object to another zone, creating a new object (CR 400.7).

        ``transformed`` puts a double-faced card onto the battlefield with its
        back face up (CR 712.14a).

        ``face_down`` puts it there face down (CR 708.3, 406.3), naming what
        turned it face down - "Manifest", "Cloak", or "" for an effect that
        lists no characteristics.

        The new object remembers nothing: counters, damage, attachments, and
        continuous effects targeting the old object are all gone. This is the
        rule that makes flicker effects work and that stops "destroy target
        creature" from following a card into exile and back.

        Returns the *new* object. Callers must not keep using the old one.
        """
        from_zone = obj.zone
        owner = obj.owner

        # CR 614: replacement effects apply *before* the move, so nothing has
        # to be undone. This is where a commander goes to the command zone
        # instead (CR 903.9), and where "if it would die, exile it instead"
        # takes hold - in both cases the object never reaches the graveyard at
        # all, which is exactly the observable difference from a trigger.
        from ..cr600_spells_and_abilities.cr614_replacement import (
            apply_replacements,
            commander_zone_replacement,
        )

        prospective = Event(
            EventKind.ZONE_CHANGE,
            object_id=obj.id,
            player=owner,
            from_zone=from_zone,
            to_zone=to_zone,
        )
        prospective = commander_zone_replacement(self, prospective)
        if (
            from_zone is Zone.BATTLEFIELD
            and prospective.to_zone is Zone.GRAVEYARD
            and obj.counter_count("finality")
        ):
            # CR 122.1: a permanent with a finality counter that would go to a
            # graveyard from the battlefield is exiled instead. The counter was
            # put on and meant nothing, so "return it with a finality counter"
            # was a plain reanimation that could be repeated.
            prospective = prospective.replaced(to_zone=Zone.EXILE)
        if (
            from_zone is Zone.STACK
            and prospective.to_zone is not Zone.EXILE
            and self._exiled_as_it_leaves_the_stack(obj)
        ):
            # CR 702.34a flashback, 702.133a jump-start, 702.180a harmonize,
            # 702.127a aftermath: a spell cast that way is exiled instead of
            # going anywhere else as it leaves the stack - resolved, countered
            # or bounced alike. Without this a flashed-back card went back to
            # the graveyard and could be flashed back again for ever.
            prospective = prospective.replaced(to_zone=Zone.EXILE)
        if self.has_replacements:
            replaced = apply_replacements(self, prospective)
            if replaced is None:
                return obj  # The move was prevented; nothing happened.
            prospective = replaced
        # CR 717.6: an Attraction card goes to the command zone rather than
        # to a hand, library, graveyard or the stack - after the other
        # replacements, so that wherever they sent it is caught too.
        from ..cr700_additional_rules.cr717_attractions import junkyard_replacement

        prospective = junkyard_replacement(self, obj, prospective)
        # Compared against None: Zone.LIBRARY is 0, and "or" read a
        # replacement sending a card to its library as no replacement at all.
        if prospective.to_zone is not None:
            to_zone = prospective.to_zone
        if to_zone is Zone.COMMAND:
            to_player = owner
        elif to_zone in (Zone.LIBRARY, Zone.GRAVEYARD, Zone.HAND):
            # CR 400.3: a card goes to its owner's library, graveyard or hand,
            # whoever's the instruction named. For a token that is the player
            # who created it (CR 111.2), though it never arrives (CR 111.7).
            to_player = owner

        # CR 708.4: the permanent a face-down spell becomes is face down. CR
        # 708.3 and 406.3: an object put onto the battlefield or exiled face
        # down is turned face down before it arrives. Anywhere else a card is
        # face up.
        if face_down is None and obj.face_down and (from_zone, to_zone) == (
            Zone.STACK,
            Zone.BATTLEFIELD,
        ):
            face_down = obj.face_down_by
        if to_zone not in (Zone.BATTLEFIELD, Zone.EXILE):
            face_down = None
        arrives_face_down = face_down is not None

        # CR 304.4, 307.4: an instant or sorcery that would enter the
        # battlefield stays where it is instead. Nothing stopped one, so
        # "put target card from your graveyard onto the battlefield" left a
        # Lightning Bolt sitting there permanently - the state-based actions
        # have no rule that would remove it, because the rule is that it
        # never arrives.
        # CR 701.40f: what may or may not enter is the face-down 2/2, not the
        # card underneath, so a manifested instant is a creature that enters.
        if (
            to_zone is Zone.BATTLEFIELD
            and not arrives_face_down
            and not self._may_enter_the_battlefield(obj)
        ):
            return obj

        # CR 712.14a: a card that isn't double-faced, told to enter
        # transformed, stays where it is.
        if transformed and to_zone is Zone.BATTLEFIELD:
            from ..cr700_additional_rules.cr707_faces import can_enter_transformed

            if not can_enter_transformed(obj):
                return obj

        # CR 303.4f, 303.4g: an Aura entering other than by resolving as an
        # Aura spell is attached to something its player chooses as it
        # enters; with nothing it could enchant, it stays where it is. A
        # resolving Aura spell attaches to its target instead (CR 303.4a).
        from ..cr300_card_types import cr303_auras

        aura_enters_unattached = (
            to_zone is Zone.BATTLEFIELD
            and from_zone is not Zone.STACK
            and not arrives_face_down
            and cr303_auras.governs_entry(self, obj)
        )
        if aura_enters_unattached and not cr303_auras.legal_hosts(
            self, obj, to_player if to_player is not None else owner
        ):
            return obj

        # CR 306.5b, 310.4b: a planeswalker enters with loyalty counters equal
        # to its printed loyalty, and a battle with defense counters. Read from
        # the object as it is *now*, before the move, because CR 306.5c would
        # otherwise answer with the counters it does not have yet.
        #
        # This is an intrinsic ability, so it applies however the permanent
        # arrives. It was only applied to a resolving permanent spell, so a
        # reanimated planeswalker entered with zero loyalty and the state-based
        # actions put it straight back in the graveyard.
        entering: tuple[tuple[str, int], ...] = ()
        # CR 708.3: a face-down permanent has no loyalty or defense to enter
        # with - the card's printed numbers belong to a face nobody sees.
        if to_zone is Zone.BATTLEFIELD and not arrives_face_down:
            from ..cr300_card_types.cr300_characteristics import entering_counters

            entering = entering_counters(self.characteristics(obj))
            if obj.phyrexian_paid_with_life and self.characteristics(obj).has_keyword(
                "Compleated"
            ):
                # CR 702.150a: two fewer loyalty counters for each Phyrexian
                # symbol its caster paid with life.
                fewer = 2 * obj.phyrexian_paid_with_life
                entering = tuple(
                    (kind, max(0, amount - fewer) if kind == "loyalty" else amount)
                    for kind, amount in entering
                )

        destination_player = to_player if to_player is not None else owner

        # CR 716.2b, 719.3b: level and the solved designation last only while
        # the permanent is on the battlefield. The new object gets neither.
        from ..cr300_card_types.cr300_card_types import forget_designations

        forget_designations(self, obj.id)

        if from_zone is Zone.BATTLEFIELD:
            # CR 603.10a: read before anything attached to it falls off.
            obj.last_known_characteristics = self.characteristics(obj)
            # CR 603.10a: noted for whatever else leaves in this same batch.
            if self.departed_batch != self.event_batch:
                self.departed_batch = self.event_batch
                self.departed_in_batch = []
            self.departed_in_batch.append(obj.id)
        self._detach_all(obj)
        self._remove_from_zone(obj)

        # CR 111.7: a token that leaves the battlefield ceases to exist. It
        # still "leaves", so leave-the-battlefield triggers see it, but it is
        # never actually placed in the destination zone.
        if obj.kind is ObjectKind.TOKEN and to_zone is not Zone.BATTLEFIELD:
            # The events go out while the token still reads as where it was,
            # which is what the card path's pre-move object gives a trigger
            # (CR 603.6e, 603.10a). Moving the zone first made every "whenever
            # a creature you control dies" ask about a token already in the
            # graveyard - not a creature on the battlefield - and answer no, so
            # no aristocrat ever triggered off a token. The zone moves once the
            # events are out, which is what CR 704.5d's check reads.
            self.invalidate_characteristics()
            self.emit(
                Event(
                    EventKind.ZONE_CHANGE,
                    object_id=obj.id,
                    player=owner,
                    from_zone=from_zone,
                    to_zone=to_zone,
                    data=(obj.id,),
                )
            )
            self._emit_zone_specific(obj, from_zone, to_zone, previous=obj)
            obj.zone = to_zone
            self.invalidate_characteristics()
            self.emit(Event(EventKind.CEASED_TO_EXIST, object_id=obj.id, player=owner))
            return obj

        # CR 707.10f / 608.3f: a copy of a permanent spell stops being a copy
        # of a spell as it resolves and becomes a token. Kept as a copy, it
        # was a copy outside the stack, which CR 704.5e removes at once.
        kind = obj.kind
        if kind is ObjectKind.COPY and to_zone is Zone.BATTLEFIELD:
            kind = ObjectKind.TOKEN
        new_obj = GameObject(
            id=self.ids.object_id(),
            kind=kind,
            owner=owner,
            controller=destination_player if to_zone is Zone.BATTLEFIELD else owner,
            base_controller=destination_player if to_zone is Zone.BATTLEFIELD else owner,
            zone=to_zone,
            card=obj.card,
            face_index=(
                0 if to_zone is not Zone.BATTLEFIELD else 1 if transformed else obj.face_index
            ),
            timestamp=self.ids.timestamp(),
            is_commander=obj.is_commander,
        )
        if arrives_face_down:
            new_obj.face_down = True
            new_obj.face_down_by = face_down or ""
        elif obj.face_down and from_zone in (Zone.BATTLEFIELD, Zone.STACK):
            # CR 708.9: a face-down permanent or spell leaving for anywhere
            # but the battlefield is revealed to every player as it moves.
            from ..cr700_additional_rules.cr708_face_down import reveal

            reveal(self, obj, f"it left the {from_zone.name.lower()}")
        if from_zone is Zone.STACK and to_zone is Zone.BATTLEFIELD:
            # CR 718.3b: a prototyped spell becomes a prototyped permanent.
            # (The face it reads is carried with ``face_index``; the mode is
            # carried so "was it prototyped" has an answer.)
            from ..cr300_card_types.cr300_card_types import (
                PERSISTS_ON_BATTLEFIELD,
                CastMode,
            )

            if CastMode(obj.cast_mode) in PERSISTS_ON_BATTLEFIELD:
                new_obj.cast_mode = obj.cast_mode
            # CR 603.4, 614.1c: "when this enters, if it was kicked" and "if
            # its impending cost was paid, it enters with" are asked as it
            # enters, so the permanent has the record before the event.
            from ..cr700_additional_rules.cr702_cost_keyword_rules import carry_payment_record

            carry_payment_record(obj, new_obj)
        if to_zone is Zone.BATTLEFIELD:
            new_obj.entered_battlefield_turn = self.turn
            new_obj.summoning_sick = True
            # CR 310.9a: as a battle enters, its controller chooses its
            # protector. Done here, because it happens *as* it enters rather
            # than after.
            self.choose_protector(new_obj)

        # The old object is kept, and deliberately keeps its old zone: that is
        # last-known information (CR 603.6e, 608.2g), and a dies-trigger asking
        # "was it a creature you controlled?" has to be able to see the answer
        # as it was on the battlefield. ``superseded_by`` is what marks it as no
        # longer the live object - checking the zone would give the wrong answer
        # in one direction or the other.
        obj.superseded_by = new_obj.id
        new_obj.previous_id = obj.id
        # MTG Arena's "perpetually" is exactly the exception to CR 400.7: the
        # change stays with the card as it moves. The old object keeps its
        # copy too, as last-known information.
        if obj.id in self.perpetual:
            self.perpetual[new_obj.id] = self.perpetual[obj.id]

        self.objects[new_obj.id] = new_obj
        if to_zone is Zone.COMMAND:
            # CR 717.6a: and there it joins its owner's junkyard.
            from ..cr700_additional_rules.cr717_attractions import arrived_in_command_zone

            arrived_in_command_zone(new_obj)
        if new_obj.is_commander:
            self.commander_origin[new_obj.id] = self.commander_identity(obj.id)
            # CR 903.9a: note it for the state-based action. It really is in the
            # graveyard right now - it died, and dies-triggers are about to see
            # it - and its owner gets the choice at the next check.
            if to_zone in (Zone.GRAVEYARD, Zone.EXILE):
                self.commanders_awaiting_zone_choice.append(new_obj.id)
        target = self.zone_list(to_zone, destination_player)
        if position is not None:
            target.insert(position, new_obj.id)
        elif to_top:
            target.insert(0, new_obj.id)
        else:
            target.append(new_obj.id)

        self.invalidate_characteristics()
        if aura_enters_unattached:
            cr303_auras.attach_as_it_enters(
                self, new_obj, cr303_auras.legal_hosts(self, new_obj, new_obj.controller)
            )
        if entering:
            # CR 122.6, 614.1c: entering with counters is having them put on
            # it, so the counter replacements (CR 614.1a) apply to them.
            # Placed once the permanent is where they would see it.
            from ..cr100_game_concepts.actions import add_counters

            for kind, amount in entering:
                add_counters(self, new_obj, kind, amount, source=new_obj.id)
        # CR 406.7: an object in exile that becomes exiled does not change
        # zones. It still becomes a new object - which is why the work above
        # is done either way - but nothing watching for a zone change may see
        # one, because none happened.
        if not (from_zone is Zone.EXILE and to_zone is Zone.EXILE):
            self.emit(
                Event(
                    EventKind.ZONE_CHANGE,
                    object_id=new_obj.id,
                    player=owner,
                    from_zone=from_zone,
                    to_zone=to_zone,
                    data=(obj.id,),
                )
            )
        self._emit_zone_specific(new_obj, from_zone, to_zone, previous=obj)
        return new_obj

    def _emit_zone_specific(
        self,
        obj: GameObject,
        from_zone: Zone,
        to_zone: Zone,
        previous: GameObject | None = None,
    ) -> None:
        """Emit the specific events a zone change implies.

        "Dies" is battlefield-to-graveyard specifically (CR 700.4), not any
        trip to the graveyard - a countered spell does not die.
        """
        if to_zone is Zone.BATTLEFIELD:
            # CR 614.1c: before anything observes the permanent, apply its own
            # "as this enters" effects. Doing it after the event would let a
            # "whenever a land enters untapped" trigger see a tapland wrong.
            from ..cr600_spells_and_abilities.cr614_replacement import apply_self_entry_replacements

            apply_self_entry_replacements(self, obj)
            self.emit(
                Event(
                    EventKind.ENTERS_BATTLEFIELD,
                    object_id=obj.id,
                    player=obj.controller,
                    from_zone=from_zone,
                )
            )
            return

        if from_zone is Zone.BATTLEFIELD:
            self.emit(
                Event(
                    EventKind.LEAVES_BATTLEFIELD,
                    object_id=obj.id,
                    player=obj.owner,
                    to_zone=to_zone,
                    data=(previous.id,) if previous else (),
                )
            )
            if to_zone is Zone.GRAVEYARD:
                self.emit(
                    Event(
                        EventKind.DIES,
                        object_id=obj.id,
                        player=obj.owner,
                        data=(previous.id,) if previous else (),
                    )
                )

        if to_zone is Zone.GRAVEYARD:
            # "Is put into a graveyard from anywhere" (CR 603.6c): the arrival,
            # whatever the origin. Nothing emitted it, so every trigger written
            # that way - The Gitrog Monster's, every self-mill payoff - waited
            # for an event that never came. ``from_zone`` says where it came
            # from, for the triggers that name an origin ("from your
            # library"), and the pre-move object rides along in ``data``.
            self.emit(
                Event(
                    EventKind.PUT_INTO_GRAVEYARD,
                    object_id=obj.id,
                    player=obj.owner,
                    from_zone=from_zone,
                    to_zone=to_zone,
                    data=(previous.id,) if previous else (),
                )
            )

    def choose_protector(self, obj: GameObject) -> bool:
        """Designate a battle's protector (CR 310.9a, 310.11).

        Which players are eligible depends on the battle type (CR 310.12): a
        Siege must be protected by one of its controller's opponents
        (CR 310.12a), and a battle with no battle type by its controller and
        nobody else (CR 310.9a).

        Returns whether a protector could be chosen. When none can be, the
        caller puts the battle into its owner's graveyard - CR 310.11 makes
        that a state-based action, and CR 704.5x is where it is taken.

        The choice belongs to the controller, so an agent may make it; there
        is rarely anything to weigh, so the fallback is the first eligible
        player in turn order rather than a required hook.
        """
        eligible = self.eligible_protectors(obj)
        if not eligible:
            obj.protector = NO_PLAYER
            return False
        agent = self.agent_for(obj.controller)
        chooser = getattr(agent, "choose_protector", None)
        if chooser is not None:
            picked = chooser(self, obj.controller, obj.id, list(eligible))
            if picked in eligible:
                obj.protector = PlayerId(picked)
                return True
        obj.protector = eligible[0]
        return True

    def eligible_protectors(self, obj: GameObject) -> list[PlayerId]:
        """Who may protect this battle (CR 310.12, 310.12a, 310.9a)."""
        chars = self.characteristics(obj)
        if not chars.has_type(CardType.BATTLE):
            return []
        if chars.has_subtype("Siege"):
            # CR 310.12a: an opponent of its controller, and only that.
            return self.opponents(obj.controller)
        # CR 310.9a: with no battle type, only the controller.
        return [obj.controller] if not self.player(obj.controller).has_lost else []

    def rule_is_suspended(self, rule, *, obj=None, player: PlayerId = NO_PLAYER):
        """CR 101.1: whether a card has switched this rule off here.

        Returns the override that did it, so a log can say which card, or
        None. See ``cr100_game_concepts/cr101_rule_overrides.py``.
        """
        from ..cr100_game_concepts.cr101_rule_overrides import suspended

        return suspended(self, rule, obj=obj, player=player)

    def _may_enter_the_battlefield(self, obj: GameObject) -> bool:
        """CR 304.4, 307.4: only a permanent card can become a permanent.

        A double-faced card is one card with two faces (CR 712), and which of
        them it enters with is settled by the caller after the move - so the
        question here is whether *any* face could be a permanent. Asking only
        about the current face refuses a modal double-faced card with a
        sorcery on the front and a land on the back, which is a card that is
        played as a land all the time.
        """
        if self.characteristics(obj).type_line.is_permanent_type:
            return True
        return any(
            face.type_line.is_permanent_type for face in getattr(obj.card, "faces", ())
        )

    def _remove_from_zone(self, obj: GameObject) -> None:
        contents = self.zone_list(obj.zone, obj.owner)
        try:
            contents.remove(obj.id)
        except ValueError:
            pass

    def _detach_all(self, obj: GameObject) -> None:
        """Unattach anything attached to this object, and detach it from its host."""
        if obj.attached_to != NO_OBJECT:
            host = self.objects.get(obj.attached_to)
            if host is not None and obj.id in host.attachments:
                host.attachments.remove(obj.id)
            obj.attached_to = NO_OBJECT
        obj.attached_player = NO_PLAYER
        for attachment_id in list(obj.attachments):
            attachment = self.objects.get(attachment_id)
            if attachment is not None:
                attachment.attached_to = NO_OBJECT
        obj.attachments.clear()

    # ---------------------------------------------------------------------
    # Characteristics
    # ---------------------------------------------------------------------

    def invalidate_characteristics(self) -> None:
        """Mark every cached characteristic set stale.

        A single epoch counter beats per-object invalidation: continuous
        effects are global, so almost anything that changes one object's
        characteristics can change another's.
        """
        self.epoch += 1

    def board(self, requesting: GameObject | None = None) -> dict:
        """The whole-board layer computation, memoised against ``epoch``."""
        if self.board_in_progress is not None:
            return self.board_in_progress
        if self._board is not None and self._board_epoch == self.epoch:
            return self._board
        from ..cr600_spells_and_abilities.cr613_layers import compute_board

        self._board = compute_board(self)
        self._board_epoch = self.epoch
        return self._board

    def characteristics(self, obj: GameObject) -> Characteristics:
        """An object's current characteristics, after continuous effects.

        The layer system (CR 613) does the real work; this is the memoising
        front door everything else uses.
        """
        if self.board_in_progress is not None:
            found = self.board_in_progress.get(obj.id)
            if found is not None:
                return found
            if obj.face_down:
                # CR 406.3a: a card exiled face down has no characteristics.
                from ..cr700_additional_rules.cr708_face_down import (
                    hidden_characteristics,
                    is_hidden,
                )

                if is_hidden(obj):
                    return hidden_characteristics()
            return self.printed_characteristics(obj)

        if obj._characteristics is not None and obj._characteristics_epoch == self.epoch:
            return obj._characteristics

        from ..cr600_spells_and_abilities.cr613_layers import compute_characteristics

        result = compute_characteristics(self, obj)
        obj._characteristics = result
        obj._characteristics_epoch = self.epoch
        return result

    def printed_characteristics(self, obj: GameObject) -> Characteristics:
        """Characteristics before any continuous effect - the copiable values.

        CR 613.2: this is what a copy effect copies, and the base the layer
        system starts from.
        """
        # The provider's generation is part of the key. Nothing changes a
        # card's abilities mid-game in play - the parser reads them once - but
        # a test that rewrites the ability table must not be served a stale
        # copiable base, and a cache that is only correct in production is not
        # a cache anyone can reason about.
        key = (
            obj.face_index,
            obj.flipped,
            obj.face_down,
            getattr(self.ability_provider, "generation", 0),
        )
        if obj._printed is not None and obj._printed_key == key:
            return obj._printed

        printed = self._build_printed(obj)
        obj._printed = printed
        obj._printed_key = key
        return printed

    def _build_printed(self, obj: GameObject) -> Characteristics:
        card = obj.card
        if card is None:
            return Characteristics(name="", abilities=())
        # CR 710.2: a flipped permanent reads its bottom half instead. The
        # flip is not a face change everywhere else in the engine - a flip
        # card in any other zone, and an unflipped one on the battlefield, is
        # only ever its top half - so it is resolved here rather than by
        # rewriting face_index and having every other caller see it.
        face_index = 1 if obj.flipped and obj.face_index == 0 else obj.face_index
        # CR 718.3b: a prototyped spell, and the permanent it becomes, reads
        # its prototype face - which borrows the front face's abilities.
        from ..cr300_card_types.cr300_card_types import card_face

        face, ability_face = card_face(card, face_index)
        if face is None:
            return Characteristics(name=getattr(card, "name", ""))
        # Tokens and emblems have no card behind them, so they carry their
        # abilities directly rather than going through the provider - the
        # provider is a lookup by card face name, and a token's face name is
        # something it invented for itself.
        own = getattr(card, "abilities", None)
        # CR 111.10i: a double-faced token's faces each have their own.
        per_face = getattr(card, "face_abilities", ())
        if ability_face < len(per_face):
            abilities = tuple(per_face[ability_face])
        elif own is not None:
            abilities = tuple(own)
        else:
            abilities = self.ability_provider.abilities_for(card, ability_face)
        # CR 305.6: a land's basic land types carry mana abilities that are not
        # printed in its text box. A Swamp taps for {B} whether or not anything
        # says so, so they belong in the printed characteristics.
        from ..cr600_spells_and_abilities.cr613_layers import intrinsic_abilities

        printed = from_face(face, abilities + intrinsic_abilities(face.type_line))
        if face_index != obj.face_index:
            # CR 710.1c: flipping changes name, text, types and P/T, but not
            # colour and not mana cost. Kamigawa's flip creatures stay the
            # colour they were cast as, which is what makes them still hit by
            # colour-based removal after flipping.
            top = card.faces[obj.face_index]  # type: ignore[attr-defined]
            printed = printed.replace(
                mana_cost=top.mana_cost,
                has_mana_cost=top.has_mana_cost,
                colors=(
                    top.color_indicator
                    if top.color_indicator is not None
                    else top.colors
                ),
            )
        elif face_index == 1 and getattr(card, "layout", None) in _TRANSFORMING_LAYOUTS:
            # CR 712.8c, 712.8e: transformed or converted, it has only its back
            # face's characteristics but its front face's mana value.
            front = card.faces[0]  # type: ignore[attr-defined]
            printed = printed.replace(mana_value_from_front=front.mana_cost.mana_value)
        return printed

    # ---------------------------------------------------------------------
    # Events
    # ---------------------------------------------------------------------

    def emit(self, event: Event) -> None:
        """Announce that something happened.

        Triggered abilities that watch this event are collected into
        ``pending_triggers``; they go on the stack the next time a player would
        receive priority (CR 603.3b), not now.

        ``observer`` is how the simulator gathers statistics. It is a plain
        callback rather than a subscriber list because there is exactly one
        consumer and the hot loop runs this millions of times a run - a list
        walk and a virtual call per event is real money at 10,000 games.
        """
        self.events_emitted += 1
        self.log.record(self, str(event), kind="event", player=event.player)
        if self.observer is not None:
            self.observer(self, event)

        # DIVERGENCE. CR 702.179d makes the speed increase an inherent
        # triggered ability. It has no source, but it is a triggered ability
        # and belongs on the stack; applying it inline here skips that.
        self._record_this_turn(event)

        if event.kind is EventKind.LIFE_LOST:
            self._advance_speed(event)
        elif event.kind is EventKind.CONTROL_CHANGED:
            self._end_ring_bearer_on_control_change(event)
        if event.kind in _GENERAL_TERM_EVENTS:
            from ..cr700_additional_rules.cr700_general import note

            note(self, event)

        from ..cr600_spells_and_abilities.cr603_triggers import collect_triggers

        collect_triggers(self, event)

    def _record_this_turn(self, event: Event) -> None:
        """Tally an event so "did this happen this turn" can be answered."""
        key = (int(event.kind), int(event.player))
        history = self.turn_history
        history[key] = history.get(key, 0) + max(1, int(event.amount or 0))
        counted = (int(event.kind), int(event.player), "count")
        history[counted] = history.get(counted, 0) + 1
        if event.kind in TURN_OBJECT_EVENTS:
            obj = self.objects.get(event.object_id)
            if obj is not None:
                # CR 601.2: whoever cast the spell, whatever happened to it since.
                self.turn_objects.append(
                    (int(event.kind), int(event.player), obj.id, self.characteristics(obj))
                )
        if event.kind is EventKind.TARGETED:
            # Per object, by the targeting spell or ability's controller and
            # by anyone: "becomes the target of a spell or ability [you
            # control] for the first time each turn" (CR 603.2). A new
            # object is a new id (CR 400.7).
            for who in (int(event.source_controller), "any"):
                key = targeted_count_key(event.object_id, who)
                history[key] = history.get(key, 0) + 1

    def _end_ring_bearer_on_control_change(self, event: Event) -> None:
        """CR 701.54a: a creature stops being a player's Ring-bearer when
        another player gains control of it, and does not become one again if
        control comes back."""
        for player in self.players:
            if player.ring_bearer == event.object_id and event.player != player.id:
                player.ring_bearer = NO_OBJECT

    def _advance_speed(self, event: Event) -> None:
        """CR 702.179d: each player whose speed is 1-3 and who is the active
        player gains speed when an *opponent* loses life on their turn.

        At most once each turn, which the player object tracks.
        """
        loser = event.player
        if loser == NO_PLAYER:
            return
        active = self.player(self.active_player)
        if active.id == loser or active.speed == 0:
            return
        if active.increase_speed():
            self.emit_raw(
                Event(EventKind.SPEED_INCREASED, player=active.id, amount=active.speed)
            )

    #: Emit an event that has already been through replacement, or that is
    #: itself the *result* of one. Same thing today; named separately so the
    #: replacement layer never accidentally re-enters replacement.
    emit_raw = emit

    @property
    def has_replacements(self) -> bool:
        """Whether any replacement effect could apply to anything.

        The fast path every caller uses. It has to consider replacements
        derived from permanents' static abilities as well as those a
        resolution registered - testing the registry list alone meant
        Doubling Season and every card like it was skipped before it was ever
        asked, which looks exactly like the card not working.
        """
        if self.replacement_effects:
            return True
        from ..cr600_spells_and_abilities.cr614_replacement import static_replacements

        return bool(static_replacements(self))

    def replace(self, event: Event) -> Event | None:
        """Run replacement effects over an event that is about to happen."""
        if not self.has_replacements:
            return event
        from ..cr600_spells_and_abilities.cr614_replacement import apply_replacements

        return apply_replacements(self, event)

    # ---------------------------------------------------------------------
    # Library operations
    # ---------------------------------------------------------------------

    def shuffle_library(self, player_id: PlayerId) -> None:
        """CR 701.20. Uses the game's seeded RNG so replays match exactly."""
        self.rng.shuffle(self.players[player_id].library)
        self.emit(Event(EventKind.SHUFFLED, player=player_id))

    def draw(self, player_id: PlayerId, count: int = 1) -> list[GameObject]:
        """Draw cards (CR 121).

        Drawing from an empty library does not lose the game immediately: it
        sets a flag, and the loss happens as a state-based action the next time
        one would be checked (CR 704.5b). That delay is observable - a player
        can win before it is checked.

        On a bench with no library behind the board, the flag is not even set
        - see ``rules.relaxations``.
        """
        from ..cr500_turn_structure.restrictions import Act, prohibited

        player = self.players[player_id]
        drawn: list[GameObject] = []
        # "Players can't draw cards" (CR 101.2): the draw does not happen, and
        # an empty library is not drawn from either.
        if count > 0 and prohibited(self, Act.DRAW_CARD, player=player_id) is not None:
            return drawn
        for _ in range(count):
            if not player.library:
                if not self.relaxations.draws_from_an_empty_library_do_nothing:
                    player.attempted_draw_from_empty_library = True
                break
            obj = self.objects[player.library[0]]
            new_obj = self.move_object(obj, Zone.HAND, to_player=player_id)
            player.cards_drawn_this_turn += 1
            drawn.append(new_obj)
            self.emit(
                Event(EventKind.DREW_CARD, object_id=new_obj.id, player=player_id, amount=1)
            )
        return drawn

    # ---------------------------------------------------------------------
    # Losing the game
    # ---------------------------------------------------------------------

    def player_loses(self, player_id: PlayerId, reason: LossReason) -> None:
        """Remove a player from the game (CR 104.3, 800.4).

        Everything they own leaves with them, and any control-change effect
        that gave them control of someone else's permanent ends - which can
        hand permanents back mid-game.
        """
        player = self.players[player_id]
        if player.has_lost:
            return
        if player.cannot_lose and reason is not LossReason.CONCEDE:
            return

        player.has_lost = True
        player.loss_reason = reason
        player.left_on_turn = self.turn
        self.log.record(
            self, f"{player.name or f'P{player_id}'} loses ({reason.name})", kind="loss",
            player=player_id,
        )

        # CR 708.9: their face-down spells and permanents are revealed first.
        from ..cr700_additional_rules.cr708_face_down import reveal_all

        reveal_all(self, owner=player_id)
        # CR 800.4a: objects owned by the departing player leave the game.
        for object_id in list(self.objects):
            obj = self.objects.get(object_id)
            if obj is None or obj.owner != player_id:
                continue
            self._remove_from_zone(obj)
            del self.objects[object_id]

        # CR 800.4a: any effect giving them control of an object ends.
        for obj in list(self.permanents()):
            if obj.controller == player_id and obj.owner != player_id:
                obj.controller = obj.owner
                # The control-changing effect ends with the player, so the
                # *base* moves too - otherwise layer 2 hands the permanent
                # straight back to someone who is no longer in the game.
                obj.base_controller = obj.owner
                obj.summoning_sick = True
                obj.newly_controlled = True

        self.invalidate_characteristics()
        # CR 725.5: if the monarch leaves, the crown passes rather than vanishing.
        if player.is_monarch:
            player.is_monarch = False
            from ..cr700_additional_rules.cr725_designations import monarch_left_the_game

            monarch_left_the_game(self)
        # CR 726.4: likewise the initiative.
        if player.has_initiative:
            player.has_initiative = False
            from ..cr700_additional_rules.cr725_designations import initiative_left_the_game

            initiative_left_the_game(self)
        self.emit(Event(EventKind.PLAYER_LEFT_GAME, player=player_id))
        self._check_game_over()

    def commander_identity(self, object_id: ObjectId) -> ObjectId:
        """The original identity of a commander object (CR 903.10).

        A commander that dies and is recast is a different object every time,
        but the 21-damage clock follows the commander, not the object, so all
        of its incarnations resolve back to one id.
        """
        return self.commander_origin.get(object_id, object_id)

    def _check_game_over(self) -> None:
        living = self.living_players
        if len(living) <= 1:
            self.game_over = True
            self.winners = tuple(p.id for p in living)
            # CR 708.9: at the end of the game every face-down spell and
            # permanent is revealed.
            from ..cr700_additional_rules.cr708_face_down import reveal_all

            reveal_all(self)

    def player_wins(self, player_id: PlayerId) -> None:
        """CR 104.2b: a spell or ability says a player wins.

        Everyone else loses simultaneously, which is what actually ends the
        game.
        """
        player = self.players[player_id]
        if player.cannot_win:
            return
        player.has_won = True
        for other in self.players:
            if other.id != player_id:
                self.player_loses(other.id, LossReason.EFFECT)
        self.game_over = True
        self.winners = (player_id,)

    # ---------------------------------------------------------------------

    def describe_board(self) -> str:
        lines = [f"Turn {self.turn} - {self.step.name} - active P{self.active_player}"]
        for player in self.players:
            lines.append(f"  {player}  hand={player.hand_size} library={player.library_size}")
            controlled = [str(o) for o in self.permanents(player.id)]
            if controlled:
                lines.append("    " + ", ".join(controlled))
        if self.stack:
            lines.append("  Stack: " + ", ".join(str(self.objects[i]) for i in reversed(self.stack)))
        return "\n".join(lines)

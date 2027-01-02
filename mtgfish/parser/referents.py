"""Who "that player", "they" and "its controller" are.

A player pronoun means a player the ability has already mentioned, and which
one depends on the rest of the ability - never on the sentence it sits in.
"That player" after "whenever an opponent draws a card" is the drawer; after
"target player mills three cards" it is the player targeted. "Its controller"
after "destroy target creature" is the destroyed creature's controller; in
"counter target spell unless its controller pays {3}" it is the spell's; after
"whenever enchanted land becomes tapped" it is the land's.

The noun grammar cannot know any of that, so it reads the pronoun as an
unresolved reference (``PlayerScope.REFERRED_PLAYER``, or ``CONTROLLER_OF`` /
``OWNER_OF`` with no object) and this pass, which sees the whole ability,
binds it to a scope the engine answers from the resolution: the triggering
event's player or object, the objects acted on so far, or the player an
earlier instruction targeted.

What it cannot bind it refuses. A pronoun resolved to the wrong player is a
card that asks the wrong person to pay, and the owner's rule is that such a
card reports "not understood" instead. The engine resolves an unbound
reference to nobody, so nothing unbound is ever allowed through as read.
"""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass, fields, is_dataclass, replace

from ..rules.cr600_spells_and_abilities.abilities import Ability, AbilityKind
from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.enums import CardType, Zone
from ..rules.kernel.events import EventKind
from ..rules.kernel.query import Condition, ControllerRelation, ObjectFilter, PlayerFilter, PlayerScope, Value, ValueKind
from .nouns import ONE_GRAVEYARD
from .counter_moves import counts_none_removed
from .who_did import nobody_was_asked, picks_where_nobody_looks

#: The state is unknowable from the text - two candidates, or one that an
#: optional or conditional instruction may or may not have produced.
AMBIGUOUS = "ambiguous"

#: Referents for "its": what the engine can answer "its controller" about.
REMEMBERED = "remembered"  # the objects the resolution last acted on
THIS = "this"  # the source itself, which calls its controller "you" but its owner "its owner"
TRIGGER_OBJECT = "trigger object"  # the object the triggering event is about
TRIGGER_SOURCE = "trigger source"  # what caused the triggering event
CARD = "card"  # a card moved from a hand, library or graveyard: it has an owner and no controller (CR 108.4)

#: Opcodes whose executor asks the resolution who its players are
#: (``resolve._players``), so a bound scope reaches them. Any other opcode
#: reads ``players`` some other way or not at all, and a bound pronoun on it
#: would be carried and ignored - refused instead.
_ANSWERS_PLAYERS = frozenset(
    {
        EffectKind.CAST_WITHOUT_PAYING,
        EffectKind.ADD_ENERGY,
        EffectKind.AMASS,
        EffectKind.ADD_EXPERIENCE,
        EffectKind.ADD_PLAYER_COUNTERS,
        EffectKind.ADD_MANA,
        EffectKind.ADD_POISON,
        EffectKind.COPY_SPELL,
        EffectKind.CREATE_TOKEN,
        EffectKind.DAMAGE,
        EffectKind.DISCARD,
        EffectKind.DRAW,
        EffectKind.EXILE,
        EffectKind.EXTRA_TURN,
        EffectKind.GAIN_CONTROL,
        EffectKind.MANIFEST,
        EffectKind.GAIN_LIFE,
        EffectKind.LOOK_AT_TOP,
        EffectKind.TOP_CARDS_UNTIL,
        EffectKind.LOSE_LIFE,
        EffectKind.MILL,
        EffectKind.MOVE_ZONE,
        EffectKind.NOTHING,
        EffectKind.OPTIONAL,
        EffectKind.PAY_COST,
        EffectKind.PLAYER_LOSES,
        EffectKind.RETURN_TO_HAND,
        EffectKind.PUT_ONTO_BATTLEFIELD,
        EffectKind.RESTRICTION,
        EffectKind.REVEAL,
        EffectKind.SACRIFICE,
        EffectKind.KEEP_SOME,
        EffectKind.SCRY,
        EffectKind.SEARCH_LIBRARY,
        EffectKind.SET_LIFE,
        EffectKind.SHUFFLE,
        EffectKind.SURVEIL,
        EffectKind.UNLESS_PAYS,
    }
)

#: Scopes naming one player the engine works out from the resolution. After
#: an instruction naming one of them, "that player" means the same player.
_SINGLE_BOUND = frozenset(
    {
        PlayerScope.TRIGGER_PLAYER,
        PlayerScope.ATTACKED_PLAYER,
        PlayerScope.REMEMBERED_CONTROLLER,
        PlayerScope.REMEMBERED_OWNER,
        PlayerScope.TRIGGER_OBJECT_CONTROLLER,
        PlayerScope.TRIGGER_OBJECT_OWNER,
        PlayerScope.TRIGGER_SOURCE_CONTROLLER,
        PlayerScope.CHOSEN_PLAYER,
        PlayerScope.DEFENDING_PLAYER,
        PlayerScope.ACTIVE_PLAYER,
    }
)

#: Instructions whose children run in a resolution of their own (CR 603.7,
#: 603.12): nothing this resolution knows travels with them.
_OWN_RESOLUTION = frozenset({EffectKind.REFLEXIVE_TRIGGER, EffectKind.DELAYED_TRIGGER})

#: Players a delayed trigger can be told of as it is created.
_SETTLED_WHEN_CREATED = frozenset(
    {PlayerScope.REMEMBERED_CONTROLLER, PlayerScope.REMEMBERED_OWNER, PlayerScope.CHOSEN_PLAYER}
)

#: Instructions whose children always run, so what they establish holds after.
_ALWAYS_RUNS = frozenset({EffectKind.SEQUENCE})

#: Executors that overwrite ``Resolution.remembered`` with something other
#: than the object an instruction acted on (a payment, a discard, a pile).
_CLOBBERS_REMEMBERED = frozenset(
    {
        EffectKind.DISCARD,
        EffectKind.SEEK,
        EffectKind.CONJURE,
        EffectKind.PERPETUALLY,
        EffectKind.LOOK_AT_TOP,
        EffectKind.TOP_CARDS_UNTIL,
    }
)


@dataclass(slots=True)
class _State:
    #: The last single player the ability named in the third person, as the
    #: bound filter a later "that player" should copy; None for nobody yet.
    player: object = None
    #: What "its" would mean: one of the referent names above, or None.
    obj: object = None
    #: The state at the end of the last "you may ...", had it been done:
    #: what an "if you do" after it goes on from.
    done: "_State | None" = None
    #: Whether "them" is the player the trigger names, its object being one.
    them_is_player: bool = False
    #: ``player`` itself, where it is the target of an earlier instruction.
    target: object = None


class Unbound(Exception):
    """A reference this pass could not bind; the message says which."""


def bind_ability(ability: Ability) -> Ability:
    """The ability with every player reference bound; raises ``Unbound``."""
    if ability.unparsed:
        return ability
    ability = _the_player_chosen(ability)
    one_shot = ability.kind in (
        AbilityKind.SPELL,
        AbilityKind.TRIGGERED,
        AbilityKind.ACTIVATED,
    )
    if one_shot:
        ability = replace(ability, effects=tuple(_of_their_own(e, ability.text) for e in _an_opponent_chosen(ability.effects)))
        state = _initial_state(ability)
        ability = _bind_trigger_conditions(ability, state)
        subject = ability.trigger.subject if ability.trigger is not None else None
        state.them_is_player = (
            subject is not None
            and subject.count == Value.of(1)
            and not ability.trigger.batched
            and "damage to them" in ability.text
            and "damage to it" not in ability.text
        )
        effects = tuple(_bind_run(ability.effects, state))
        ability = _each_other_player(replace(ability, effects=effects))
    if _mentions_referred(ability):
        raise Unbound("unbound player reference")
    if picks_where_nobody_looks(ability):
        raise Unbound("which players, where nothing asks")
    if counts_none_removed(ability):
        raise Unbound("counters nothing removed")
    if nobody_was_asked(ability):
        raise Unbound("who did what nobody noted")
    if _mentions_referred(ability, PlayerScope.TRIGGER_OTHER_OPPONENTS) and not (
        ability.trigger is not None and _initial_state(ability).player == PlayerFilter(PlayerScope.TRIGGER_PLAYER)
    ):
        raise Unbound("other than an opponent no event names")
    if ability.trigger is not None:
        subject = ability.trigger.subject
        if subject is not None and (subject.attacks or subject.blocks):
            # "Whenever a creature blocking this creature dies": by then it
            # has left combat, and the event doesn't say what it blocked.
            raise Unbound("what an object leaving combat was fighting")
        if (subject is None or not subject.source_only) and _targets_what_blocks_it(ability.effects):
            raise Unbound("a target blocking a creature only the event names")
    if _one_graveyard_but_no_target(ability):
        # A cost, a count or a choice made as the ability resolves: only a
        # set of targets is held to one graveyard (``fromOneGraveyard``).
        raise Unbound("cards from a single graveyard that aren't targets")
    if _asks_about_the_defender(ability) and not (
        ability.trigger is not None and EventKind.ATTACKS in ability.trigger.event_kinds
    ):
        # Only an attack says who the defending player is (CR 508.5). "Can't
        # attack unless defending player controls an Island" is asked of each
        # player it might attack, which a standing condition can't be.
        raise Unbound("a condition about a defending player no event names")
    if ability.kind is AbilityKind.STATIC and _static_prohibits_the_referred(ability):
        raise Unbound("a standing prohibition on whatever was just referred to")
    return ability


_THEIRS = {frozenset({Zone.HAND}): ("their hand",), frozenset({Zone.GRAVEYARD}): ("their graveyard",)}

#: Instructions each player carries out on cards of their own choosing.
_EACH_WITH_THEIR_OWN = frozenset(
    {EffectKind.PUT_ONTO_BATTLEFIELD, EffectKind.MOVE_ZONE, EffectKind.EXILE, EffectKind.RETURN_TO_HAND}
)


#: Instructions "an opponent" carries out: one opponent, whom you choose as
#: you get there. The rest (demonstrate, tribute, "an opponent gains control
#: of it") are carried out by executors that choose the player themselves.
_DONE_BY_AN_OPPONENT = frozenset(
    {
        EffectKind.DRAW, EffectKind.DISCARD, EffectKind.CREATE_TOKEN, EffectKind.SCRY, EffectKind.MILL,
        EffectKind.GAIN_LIFE, EffectKind.LOSE_LIFE, EffectKind.SACRIFICE,
    }
)


def _the_player_chosen(ability: Ability) -> Ability:
    """Which choice "the chosen player" and "that player" look back to.

    "Choose target opponent. ... Then the chosen player loses X life" (Haunt
    the Network) is that target, not a player chosen as a permanent entered.
    "As this creature enters, choose an opponent. This creature enters with a
    -1/-1 counter on it for each creature that player controls" (Canker
    Abomination) is the one chosen as it enters."""
    text = ability.text.lower()
    if text.startswith("choose target ") and "the chosen player" in text:
        return _swapped(
            ability,
            {PlayerScope.PLAYER_CHOSEN_ON_ENTERING: PlayerScope.REFERRED_PLAYER},
            {ControllerRelation.CHOSEN_PLAYER: ControllerRelation.SPECIFIC},
        )
    if ability.kind is AbilityKind.STATIC and re.match(r"as [^.]* enters, choose an? (?:player|opponent)\.", text):
        return _swapped(
            ability,
            {PlayerScope.REFERRED_PLAYER: PlayerScope.PLAYER_CHOSEN_ON_ENTERING},
            {ControllerRelation.SPECIFIC: ControllerRelation.CHOSEN_PLAYER},
        )
    return ability


def _swapped(node, scopes: dict, relations: dict):
    """``node`` with each player scope and each controller or owner swapped."""
    if isinstance(node, tuple):
        return tuple(_swapped(each, scopes, relations) for each in node)
    if not is_dataclass(node) or isinstance(node, type):
        return node
    changes = {}
    for field in fields(node):
        value = getattr(node, field.name)
        if isinstance(value, PlayerScope):
            new = scopes.get(value, value)
        elif isinstance(value, ControllerRelation):
            new = relations.get(value, value)
        else:
            new = _swapped(value, scopes, relations)
        if new is not value:
            changes[field.name] = new
    return replace(node, **changes) if changes else node


def _an_opponent_chosen(effects: tuple[Effect, ...]) -> tuple[Effect, ...]:
    """"An opponent draws a card" (Baleful Mastery) is one of them, not each:
    you choose which (CR 608.2d), and "an opponent discards any number of
    cards, then draws that many" is the same one twice."""
    out: list[Effect] = []
    chosen = False
    for effect in effects:
        if (
            effect.kind in _DONE_BY_AN_OPPONENT
            and not effect.is_targeted
            and effect.players is not None
            and effect.players == PlayerFilter(PlayerScope.OPPONENT)
        ):
            if not chosen:
                out.append(Effect(EffectKind.CHOOSE_PLAYER, players=PlayerFilter(PlayerScope.EACH_OPPONENT), text="choose an opponent"))
            chosen = True
            effect = replace(effect, players=PlayerFilter(PlayerScope.CHOSEN_PLAYER))
        else:
            chosen = False
        if effect.children or effect.otherwise:
            effect = replace(
                effect, children=_an_opponent_chosen(effect.children), otherwise=_an_opponent_chosen(effect.otherwise)
            )
        out.append(effect)
    return tuple(out)


def _each_other_player(ability: Ability) -> Ability:
    """"Each other player" is everybody but the player just spoken of: you,
    in "you draw two cards, then each other player draws a card", which the
    noun phrase reads as your opponents, but the one who cast it in "whenever
    a player casts their first multicolored spell each turn, each other
    player draws a card" (Zenith Chronicler)."""
    text = ability.text.lower()
    if "each other player" not in text:
        return ability
    if re.search(r"its owner [^.]*each other player", text):
        raise Unbound("each player but its owner")  # Oft-Nabbed Goat
    trigger = ability.trigger
    if trigger is None or trigger.players is None or trigger.players.scope is not PlayerScope.EACH_PLAYER:
        return ability
    if "each opponent" in text:
        raise Unbound("each other player, and each opponent")

    def swap(effect: Effect) -> Effect:
        who = effect.players
        if who is not None and who.scope is PlayerScope.EACH_OPPONENT:
            who = replace(who, scope=PlayerScope.TRIGGER_OTHER_PLAYERS)
        return replace(
            effect, players=who, children=tuple(map(swap, effect.children)), otherwise=tuple(map(swap, effect.otherwise))
        )

    return replace(ability, effects=tuple(map(swap, ability.effects)))


def _of_their_own(effect: Effect, text: str, asked: bool = False) -> Effect:
    """"Each player may put a creature card from *their* hand onto the
    battlefield": from the hand of the player doing it. The noun phrase says
    only "hand", so each could put in anybody's card.

    The engine carries out what another player may do, or does with their own
    cards, as that player, so their hand is "yours" (``owner=YOU``). "You may
    cast a spell from their hand" is about the player just spoken of.
    """
    who = effect.players
    another = who is not None and who.scope is not PlayerScope.YOU
    inside = asked or (effect.kind is EffectKind.OPTIONAL and another and "have" not in effect.keywords)
    if effect.children or effect.otherwise:
        effect = replace(
            effect,
            children=tuple(_of_their_own(child, text, inside) for child in effect.children),
            otherwise=tuple(_of_their_own(child, text, inside) for child in effect.otherwise),
        )
    spec = effect.targets
    if (
        spec is not None
        and effect.is_targeted
        and who is None
        and spec.zones == frozenset({Zone.GRAVEYARD})
        and spec.owner is ControllerRelation.ANY
        and spec.controller is ControllerRelation.ANY
        and "from their graveyard" in text.lower()
    ):
        # "... to a player, exile up to that many target cards from their
        # graveyard" (Froghemoth): that player's, not any graveyard.
        return replace(effect, targets=replace(spec, owner=ControllerRelation.SPECIFIC))
    if (
        spec is None
        or effect.is_targeted
        or effect.kind is EffectKind.DUMMY
        or spec.from_pile
        or spec.remembered
        or spec.source_only
        or spec.owner is not ControllerRelation.ANY
        or spec.controller is not ControllerRelation.ANY
        or not any(words in text.lower() for words in _THEIRS.get(spec.zones, ()))
    ):
        return effect
    if asked and not another:
        return replace(effect, targets=replace(spec, owner=ControllerRelation.YOU))
    if spec.count is None and not spec.up_to:
        return effect  # every card there: "each player exiles all creature cards from their graveyard"
    if another and effect.kind in _EACH_WITH_THEIR_OWN:
        return replace(effect, targets=replace(spec, owner=ControllerRelation.YOU))
    if who is not None and not another:
        return replace(effect, targets=replace(spec, owner=ControllerRelation.SPECIFIC))
    if who is None and effect.kind is EffectKind.PUT_ONTO_BATTLEFIELD and _MILLED_FIRST.match(text):
        # "Target opponent mills three cards. Put a land card from their
        # graveyard onto the battlefield ..." (Realmbreaker): you choose it,
        # and it's from the graveyard of the player who milled.
        return replace(effect, targets=replace(spec, owner=ControllerRelation.SPECIFIC))
    raise Unbound("whose hand or graveyard")


#: One target player and nobody else before "their graveyard".
_MILLED_FIRST = re.compile(r"(?:[^:.]*: )?target (?:player|opponent) mills [^.]*\. put [^.]* from their graveyard", re.IGNORECASE)


#: Players a condition can be about because the trigger's own event says who
#: they are: the engine hands the event to the condition, here and as the
#: ability resolves (CR 603.4).
_KNOWN_FROM_THE_EVENT = frozenset(
    {
        PlayerScope.TRIGGER_PLAYER,
        PlayerScope.ATTACKED_PLAYER,
        PlayerScope.TRIGGER_OBJECT_CONTROLLER,
        PlayerScope.TRIGGER_SOURCE_CONTROLLER,
        # "Choose an opponent. If that player has ...": the resolution's own.
        PlayerScope.CHOSEN_PLAYER,
    }
)


#: What a player has, which the engines ask of the event's player (``theirOwn`` in conditions.ts).
_THEIR_OWN = frozenset({ValueKind.LIFE_TOTAL, ValueKind.CARDS_IN_HAND, ValueKind.POISON_COUNTERS})


def _known_player(state: _State) -> PlayerFilter:
    if not isinstance(state.player, PlayerFilter) or state.player.scope not in _KNOWN_FROM_THE_EVENT:
        raise Unbound("a condition about a player the event doesn't name")
    return state.player


def _bind_condition(condition, state: _State):
    """A condition with "that player" bound to the player the trigger names."""
    if condition is None:
        return condition
    changes: dict = {}
    if condition.players is not None and condition.players.scope is PlayerScope.REFERRED_PLAYER:
        if not isinstance(state.player, PlayerFilter) or state.player.scope not in _KNOWN_FROM_THE_EVENT:
            raise Unbound("a condition about a player the event doesn't name")
        changes["players"] = state.player
    asked = condition.value
    if (
        asked is not None
        and asked.kind is ValueKind.OBJECT_EVENTS_THIS_TURN
        and asked.players is not None
        and asked.players.scope is PlayerScope.REFERRED_PLAYER
    ):
        # "if that player didn't cast a creature spell this turn"
        if not isinstance(state.player, PlayerFilter) or state.player.scope not in _KNOWN_FROM_THE_EVENT:
            raise Unbound("a condition about a player the event doesn't name")
        changes["value"] = replace(asked, players=state.player)
    elif asked is not None and asked.kind in _THEIR_OWN and asked.players is not None and asked.players.scope is PlayerScope.REFERRED_PLAYER:
        changes["value"] = replace(asked, players=_known_player(state))
    against = condition.constraint.value if condition.constraint is not None else None
    if against is not None and against.kind in _THEIR_OWN and against.players is not None and against.players.scope is PlayerScope.REFERRED_PLAYER:
        # "no opponent has more life than *that player*"
        changes["constraint"] = replace(condition.constraint, value=replace(against, players=_known_player(state)))
    if condition.operands:
        operands = tuple(_bind_condition(c, state) for c in condition.operands)
        if any(a is not b for a, b in zip(operands, condition.operands)):
            changes["operands"] = operands
    return replace(condition, **changes) if changes else condition


def _bind_trigger_conditions(ability: Ability, state: _State) -> Ability:
    """"At the beginning of each opponent's upkeep, if *that player* has two
    or fewer cards in hand" (Lavaborn Muse)."""
    trigger = ability.trigger if ability.kind is AbilityKind.TRIGGERED else None
    if trigger is None:
        return ability
    changes = {}
    for name in ("trigger_if", "intervening_if"):
        asked = getattr(trigger, name)
        bound = _bind_condition(asked, state)
        if bound is not asked:
            changes[name] = bound
    return replace(ability, trigger=replace(trigger, **changes)) if changes else ability


def _targets_what_blocks_it(effects) -> bool:
    return any(
        effect.is_targeted and effect.targets is not None and effect.targets.blocks == "it"
        for top in effects
        for effect in top.walk()
    )


def _one_graveyard_but_no_target(node) -> bool:
    if isinstance(node, (tuple, list)):
        return any(map(_one_graveyard_but_no_target, node))
    if not dataclasses.is_dataclass(node) or isinstance(node, type):
        return False
    if isinstance(node, ObjectFilter) and node.together == ONE_GRAVEYARD:
        return True
    return any(
        _one_graveyard_but_no_target(getattr(node, f.name))
        for f in dataclasses.fields(node)
        if not (f.name == "targets" and isinstance(node, Effect) and node.is_targeted)
    )


def _asks_about_the_defender(node) -> bool:
    """Whether any condition in the IR is about "defending player"."""
    if isinstance(node, (tuple, list)):
        return any(_asks_about_the_defender(item) for item in node)
    if not dataclasses.is_dataclass(node) or isinstance(node, type):
        return False
    if (
        isinstance(node, Condition)
        and node.players is not None
        and node.players.scope is PlayerScope.DEFENDING_PLAYER
    ):
        return True
    return any(_asks_about_the_defender(getattr(node, f.name)) for f in dataclasses.fields(node))


def _static_prohibits_the_referred(ability: Ability) -> bool:
    """Whether a static ability forbids something to "they" or "it" as a
    back-reference ("Survivors your opponents control can't block, and *they*
    can't attack you").

    Nothing resolves in a static ability, so there is no "what was just acted
    on" for the reference to mean; the restrictions in force match it against
    every object, which forbids the act to all of them.
    """
    stack = list(ability.effects)
    while stack:
        effect = stack.pop()
        stack.extend(effect.children)
        if effect.kind is not EffectKind.RESTRICTION:
            continue
        for restriction in effect.restrictions:
            subject = restriction.subject or effect.targets
            if subject is not None and subject.remembered:
                return True
    return False


def _attacker_is_you_or_unnamed(players: PlayerFilter | None) -> bool:
    """"Whenever *you* attack a player, that player ...": the one attacked."""
    return players is None or players.scope is PlayerScope.YOU


def _only_whose(source: ObjectFilter) -> bool:
    """A source that says only whose it is ("whenever *you* put a counter on
    a creature", "a source *an opponent controls*"): nothing "it" could be."""
    return source == ObjectFilter(zones=frozenset(), controller=source.controller)


def _speaks_only_of_that_opponent(text: str, players) -> bool:
    words = text.lower()
    return (
        players is not None
        and players.scope is PlayerScope.EACH_PLAYER
        and "that opponent" in words
        and re.search(r"\b(?:that player|they|their|them)\b", words) is None
    )


def _initial_state(ability: Ability) -> _State:
    state = _State()
    trigger = ability.trigger if ability.kind is AbilityKind.TRIGGERED else None
    if trigger is None:
        return state
    if getattr(trigger, "alternatives", ()):
        # Halves about different things: "it" has no single antecedent.
        return _State(player=AMBIGUOUS, obj=AMBIGUOUS)
    players = trigger.players
    if getattr(trigger, "attacked", 0) == 3:
        # "Whenever a creature attacks one of your opponents, that player
        # ...": the player it attacks (CR 508.3a). With an opponent's
        # creature as the subject, two opponents are named.
        state.player = (
            PlayerFilter(PlayerScope.ATTACKED_PLAYER)
            if _attacker_is_you_or_unnamed(players)
            and (trigger.subject is None or trigger.subject.controller is ControllerRelation.ANY)
            # "Whenever *a player* attacks one of your opponents, that
            # attacking player ... *that opponent*" (Breena): told apart.
            or _speaks_only_of_that_opponent(ability.text, players)
            else AMBIGUOUS
        )
    elif getattr(trigger, "attacked", 0) == 6:
        # "Whenever one or more Warriors you control attack a player, ...
        # that player" (Gornog): the player attacked, one trigger each.
        state.player = (
            PlayerFilter(PlayerScope.ATTACKED_PLAYER)
            if _attacker_is_you_or_unnamed(players)
            and (
                trigger.subject is None
                or trigger.subject.controller in (ControllerRelation.ANY, ControllerRelation.YOU)
            )
            else AMBIGUOUS
        )
    elif getattr(trigger, "attacked", 0) == 7 and players is not None:
        # "Whenever a player attacks enchanted player with one or more
        # creatures, that *attacking* player ...": two players are named.
        state.player = AMBIGUOUS
    elif getattr(trigger, "attacked", 0) == 8 or (players is not None and players.most == 0):
        # "Whenever one or more opponents ...": several players, or maybe one.
        state.player = AMBIGUOUS
    elif players is not None and players.scope is not PlayerScope.YOU:
        # CR 603.2: the event matched the trigger's player filter, so the
        # event's player is the player the trigger names.
        state.player = PlayerFilter(PlayerScope.TRIGGER_PLAYER)
    elif players is None and getattr(trigger, "to_player", False):
        # "Whenever this creature deals combat damage to a player": the
        # damage event's player is the player dealt damage.
        state.player = PlayerFilter(PlayerScope.TRIGGER_PLAYER)
    elif (
        players is None
        and trigger.subject is not None
        and trigger.subject.controller is ControllerRelation.OPPONENT
    ):
        # "Whenever a creature an opponent controls dies, that player ...":
        # the opponent named is the one controlling the object the event is
        # about, as it last existed (CR 603.10a).
        state.player = PlayerFilter(PlayerScope.TRIGGER_OBJECT_CONTROLLER)
    elif (
        players is None
        and trigger.subject is not None
        and trigger.subject.owner is ControllerRelation.OPPONENT
        and trigger.subject.controller is ControllerRelation.ANY
    ):
        # "Whenever a card is put into an opponent's graveyard from anywhere,
        # that player ...": whose graveyard is whose card (CR 404.2).
        state.player = PlayerFilter(PlayerScope.TRIGGER_OBJECT_OWNER)
    elif (
        trigger.subject is None
        and trigger.source is not None
        and trigger.source.controller is ControllerRelation.OPPONENT
    ):
        # "Whenever a source an opponent controls deals damage to you, that
        # player ...": the event captured who controlled the source.
        state.player = PlayerFilter(PlayerScope.TRIGGER_SOURCE_CONTROLLER)
    if trigger.subject is not None and trigger.subject.source_only:
        # "When this Aura leaves the battlefield, enchanted permanent's
        # controller ...", "whenever this enchantment becomes the target of a
        # spell, that spell's controller ...": a card names its own
        # controller "you", so a possessive here is about some other object.
        # Becoming a target is the one event that says which - the spell or
        # ability targeting it, whose controller the event captured when it
        # happened (CR 603.2e). Anything else is refused.
        state.obj = (
            # A source filter here ("of a spell") only narrows that same
            # targeting object, so "that spell" is still it.
            TRIGGER_SOURCE
            if set(getattr(trigger, "event_kinds", ())) == {EventKind.TARGETED}
            # "Enchanted creature's owner" is somebody else.
            else AMBIGUOUS if re.search(r"\b(?:enchanted|equipped|attached)\b", ability.text, re.I)
            else THIS
        )
    elif trigger.subject is not None and trigger.source is not None and not _only_whose(trigger.source):
        state.obj = AMBIGUOUS
    elif trigger.subject is not None:
        state.obj = TRIGGER_OBJECT
    elif trigger.source is not None:
        state.obj = TRIGGER_SOURCE
    return state


def _bind_run(effects, state: _State) -> list[Effect]:
    out = []
    for effect in effects:
        if effect.kind in _ASKS_WHETHER_DONE:
            # Every question side by side is about the same step, so each
            # goes on from that step and not from the answer before it.
            if state.done is None:
                state.done = _State(state.player, state.obj)
        elif effect.kind is not EffectKind.OPTIONAL:
            state.done = None
        out.append(_bind_node(effect, state))
    return out


_ASKS_WHETHER_DONE = frozenset(
    {EffectKind.IF_YOU_DO, EffectKind.IF_YOU_DONT, EffectKind.REFLEXIVE_TRIGGER}
)


#: "It" or "them", as the noun reader has it.
_THEM = ObjectFilter(remembered=True)


#: Instructions whose amount is read again for each player they act on
#: (``amountFor`` in resolve.ts).
_READ_FOR_EACH_PLAYER = frozenset(
    {
        EffectKind.ADD_POISON,
        EffectKind.DAMAGE,
        EffectKind.DISCARD,
        EffectKind.DRAW,
        EffectKind.GAIN_LIFE,
        EffectKind.LOSE_LIFE,
    }
)


def _amount_of_theirs(value: Value) -> Value:
    """"... damage to each opponent equal to the number of cards *that player*
    has drawn this turn": the player being acted on, each for themselves."""
    changes: dict = {}
    if value.players is not None and value.players.scope is PlayerScope.REFERRED_PLAYER:
        changes["players"] = PlayerFilter(PlayerScope.THAT_PLAYER)
    if value.operands:
        changes["operands"] = tuple(map(_amount_of_theirs, value.operands))
    return replace(value, **changes) if changes else value


#: Players the engine binds "that player's graveyard" to (``boundPlayer``);
#: as the ability is put on the stack only the event's own (``candidatesFor``).
#: ``THAT_PLAYER`` is the one being gone through: each has slots of their own
#: (``eachSeat``).
_BOUND_FROM_THE_EVENT = frozenset({PlayerScope.TRIGGER_PLAYER, PlayerScope.ATTACKED_PLAYER, PlayerScope.THAT_PLAYER})


def _check_whose_zone(effect: Effect, state: _State) -> None:
    """"Target creature card from that player's graveyard": somebody must have
    been named, and for a target before the ability resolves (CR 603.3d)."""
    spec = effect.targets
    if (
        spec is None
        or not effect.is_targeted
        or spec.owner is not ControllerRelation.SPECIFIC
        or not spec.zones
        or not spec.zones <= {Zone.GRAVEYARD, Zone.HAND, Zone.EXILE}
    ):
        return
    if state.player is state.target and state.target is not None:
        return  # an earlier target of the same instruction: picked together (``candidatesForEach``, CR 601.2c)
    if not isinstance(state.player, PlayerFilter) or state.player.scope not in _BOUND_FROM_THE_EVENT:
        raise Unbound("whose graveyard the target is in")


def _bind_node(effect: Effect, state: _State) -> Effect:
    kind = effect.kind
    changes: dict = {}
    if (
        kind in _READ_FOR_EACH_PLAYER
        and effect.players is not None
        and effect.players.scope is not PlayerScope.YOU
        and effect.targets is None
        and effect.amount is not None
        and _mentions_referred(effect.amount)
    ):
        effect = replace(effect, amount=_amount_of_theirs(effect.amount))

    if kind is EffectKind.UNLESS_PAYS:
        # The payer is asked before the guarded instruction runs, but "its"
        # and "they" in "unless its controller pays", "target player loses 3
        # life unless they ..." are about that instruction's object or
        # player - so the guarded half is read first and the payer bound
        # from its shape, against what came before it.
        before = _State(state.player, state.obj)
        changes.update(_bind_children(effect, state))
        guarded = changes["children"][0] if changes.get("children") else None
        if effect.players is not None and _needs_binding(effect.players):
            changes["players"] = _bind_payer(effect, effect.players, before, guarded)
        bound_effect = replace(effect, **changes)
        _advance(bound_effect, state)
        return bound_effect

    if effect.players is not None and _needs_binding(effect.players):
        changes["players"] = _bind(effect, effect.players, state)
    _check_whose_zone(effect, state)
    if (
        kind is EffectKind.DAMAGE
        and effect.players is None
        and effect.targets == _THEM
        and (state.obj is None or state.them_is_player)
        and isinstance(state.player, PlayerFilter)
    ):
        # "Whenever an opponent draws a card, this creature deals 1 damage to
        # *them*" (Razorkin Needlehead): the damage reader takes "them" for
        # objects, and only a player has been named - or the one object named
        # ("an artifact", Vengeful Tracker) would be "it".
        changes.update(players=state.player, targets=None)
    if effect.actor is not None and _needs_binding(effect.actor):
        raise Unbound("player reference on a replacement's actor")
    if effect.condition is not None:
        asked = _bind_condition(effect.condition, state)
        if asked is not effect.condition:
            changes["condition"] = asked
    token = effect.token
    if token is not None and token.attacking_player is not None and _needs_binding(token.attacking_player):
        # "create a token that's tapped and attacking that player" (CR 508.4).
        changes["token"] = replace(token, attacking_player=_bind(effect, token.attacking_player, state))
    if effect.restrictions and kind is EffectKind.RESTRICTION:
        bound = []
        for restriction in effect.restrictions:
            players = getattr(restriction, "players", None)
            if players is not None and _needs_binding(players):
                restriction = replace(restriction, players=_bind(effect, players, state))
            bound.append(restriction)
        changes["restrictions"] = tuple(bound)

    if effect.children or effect.otherwise:
        asked = replace(effect, players=changes["players"]) if "players" in changes else effect
        changes.update(_bind_children(asked, state))

    bound_effect = replace(effect, **changes) if changes else effect
    _advance(bound_effect, state)
    return bound_effect


def _bind_children(effect: Effect, state: _State) -> dict:
    kind = effect.kind
    if kind in _OWN_RESOLUTION:
        fresh = _State()
        trigger = effect.trigger
        if kind is EffectKind.DELAYED_TRIGGER and trigger is not None and trigger.subject is None and trigger.players in (None, PlayerFilter(PlayerScope.YOU)):
            # "Its controller may draw up to two cards at the beginning of the
            # next turn's upkeep" (Arcane Denial): a step names nobody, so
            # they are who they were, settled as this is created (CR 603.7c;
            # resolve.ts, withPlayersSettled).
            if state.obj in (REMEMBERED, CARD):
                fresh.obj = state.obj
            if isinstance(state.player, PlayerFilter) and state.player.scope in _SETTLED_WHEN_CREATED:
                fresh.player = state.player
        return {
            "children": tuple(_bind_run(effect.children, fresh)),
            "otherwise": tuple(_bind_run(effect.otherwise, _State())),
        }
    if kind in _ALWAYS_RUNS:
        return {
            "children": tuple(_bind_run(effect.children, state)),
            "otherwise": tuple(_bind_run(effect.otherwise, state)),
        }
    # Branches that may or may not run - a mode, a "may", an "if", the
    # guarded half of an "unless". Each starts from what came before; what a
    # branch establishes is uncertain afterwards unless every branch left the
    # same thing.
    out = {}
    after: list[_State] = []
    if kind is EffectKind.IF_YOU_DO and state.done is not None:
        # The "may" before it was carried out, so what that established is
        # certain here (CR 608.2c).
        local = _State(state.done.player, state.done.obj)
        out["children"] = tuple(_bind_run(effect.children, local))
        if effect.otherwise:
            out["otherwise"] = tuple(_bind_run(effect.otherwise, _State(state.player, state.obj)))
        state.player = state.player if local.player == state.player else AMBIGUOUS
        state.obj = state.obj if local.obj == state.obj else AMBIGUOUS
        return out
    for name in ("children", "otherwise"):
        branch = getattr(effect, name)
        if not branch:
            continue
        if kind is EffectKind.CHOOSE_MODE and name == "children":
            modes = []
            for mode in branch:
                local = _State(state.player, state.obj)
                modes.append(_bind_node(mode, local))
                after.append(local)
            out[name] = tuple(modes)
            continue
        local = _State(state.player, state.obj)
        if kind is EffectKind.REPEAT and effect.amount.kind is ValueKind.COUNT:
            # "For each opponent, ... that player": the one being gone through.
            # "For each creature ..., its controller": likewise that creature's.
            if effect.amount.filter is not None:
                local.obj = REMEMBERED
            elif effect.amount.players is not None:
                local.player = PlayerFilter(PlayerScope.THAT_PLAYER)
        if kind is EffectKind.OPTIONAL and effect.players is not None and effect.players.scope in _SINGLE_BOUND:
            # "Then that permanent's controller may sacrifice a land. If the
            # player does, *they* may copy this spell" (Chain of Vapor): the
            # player asked, not the owner named a sentence before.
            local.player = effect.players
        out[name] = tuple(_bind_run(branch, local))
        after.append(local)
    if kind is EffectKind.OPTIONAL and after:
        state.done = after[0]
    for local in after:
        if local.player != state.player:
            state.player = AMBIGUOUS
        if local.obj != state.obj:
            state.obj = AMBIGUOUS
    return out


def _bind_payer(
    effect: Effect, players: PlayerFilter, before: _State, guarded: Effect | None
) -> PlayerFilter:
    """Who "unless that player / its controller pays" asks."""
    if guarded is not None:
        names_target_player = (
            guarded.is_targeted
            and guarded.targets is None
            and guarded.players is not None
            and guarded.players.scope
            in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT)
        )
        if players.scope is PlayerScope.REFERRED_PLAYER:
            if names_target_player:
                return PlayerFilter(PlayerScope.AFFECTED_CONTROLLER)
            if guarded.players is not None and guarded.players.scope in _SINGLE_BOUND:
                # "... deals 3 damage to that creature's controller unless
                # that player pays {3}": the same player, named twice.
                return guarded.players
            if (
                guarded.is_targeted
                and _single(guarded)
                and guarded.targets.controller is ControllerRelation.OPPONENT
            ):
                # "Counter target spell an opponent controls unless they pay
                # {1}": the opponent named is the spell's controller.
                return PlayerFilter(PlayerScope.AFFECTED_CONTROLLER)
        elif players.scope is PlayerScope.CONTROLLER_OF and _single(guarded):
            # One object, so one controller. "Creatures can't block unless
            # their controller pays {X} for each blocking creature" is a tax
            # each controller pays as blockers are declared (CR 509.1d), not
            # one question asked at resolution, and is refused.
            return PlayerFilter(PlayerScope.AFFECTED_CONTROLLER)
    return _bind(effect, players, before)


def _needs_binding(players: PlayerFilter) -> bool:
    if players.scope is PlayerScope.REFERRED_PLAYER:
        return True
    return (
        players.scope in (PlayerScope.CONTROLLER_OF, PlayerScope.OWNER_OF)
        and not players.reference
    )


def _hits_a_player_or_planeswalker(effect: Effect) -> bool:
    """Damage to one "target player or planeswalker": the DAMAGE executor
    records the player, or the planeswalker's controller, as the one chosen."""
    spec = effect.targets
    return (
        effect.kind is EffectKind.DAMAGE
        and effect.is_targeted
        and spec is not None
        and spec.includes_players
        and spec.types_any | spec.types_all == CardType.PLANESWALKER
        and spec.count in (None, 1)
    )


def _bind(effect: Effect, players: PlayerFilter, state: _State) -> PlayerFilter:
    if effect.kind not in _ANSWERS_PLAYERS:
        raise Unbound(f"player reference on {effect.kind.name}")
    if players.scope is PlayerScope.REFERRED_PLAYER:
        if isinstance(state.player, PlayerFilter):
            return state.player
        raise Unbound("'that player' with no single antecedent")

    owner = players.scope is PlayerScope.OWNER_OF
    if state.obj == REMEMBERED or (state.obj == CARD and owner):
        return PlayerFilter(
            PlayerScope.REMEMBERED_OWNER if owner else PlayerScope.REMEMBERED_CONTROLLER
        )
    if state.obj == TRIGGER_OBJECT:
        return PlayerFilter(
            PlayerScope.TRIGGER_OBJECT_OWNER
            if owner
            else PlayerScope.TRIGGER_OBJECT_CONTROLLER
        )
    if state.obj == THIS and owner:
        return PlayerFilter(PlayerScope.TRIGGER_OBJECT_OWNER)
    if state.obj == TRIGGER_SOURCE and not owner:
        # CR 603.3d-style capture: the event recorded who controlled its
        # source when it happened.
        return PlayerFilter(PlayerScope.TRIGGER_SOURCE_CONTROLLER)
    raise Unbound("'its controller' with no single antecedent")


def _advance(effect: Effect, state: _State) -> None:
    """What a later pronoun means once this instruction has been read."""
    from ..rules.cr600_spells_and_abilities.resolve import (
        _NAMING_ONLY,
        _REMEMBERING,
        _is_per_player_sacrifice,
    )

    kind = effect.kind
    # "This creature gets +X/+X": describing the source changes nothing the
    # resolution remembers (``resolve._execute_one``), so nor does it here.
    naming_self = (
        kind in _NAMING_ONLY and effect.targets is not None and effect.targets.source_only
    )
    players = effect.players
    if players is None and _hits_a_player_or_planeswalker(effect):
        # "Deals 3 damage to target player or planeswalker. That player or
        # that planeswalker's controller discards two cards."
        state.player = PlayerFilter(PlayerScope.CHOSEN_PLAYER)
        if effect.is_targeted:
            state.target = state.player
    if kind is EffectKind.CHOOSE_PLAYER:
        state.player = PlayerFilter(PlayerScope.CHOSEN_PLAYER)
    elif players is not None:
        scope = players.scope
        if scope in _SINGLE_BOUND:
            state.player = players
        elif scope in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT):
            # Only an executor that reads its players through the resolution
            # records whom it targeted for a later "that player".
            state.player = (
                PlayerFilter(PlayerScope.CHOSEN_PLAYER)
                if effect.targets_a_player
                and kind in _ANSWERS_PLAYERS
                else AMBIGUOUS
            )
            if state.player is not AMBIGUOUS:
                state.target = state.player
        elif scope is not PlayerScope.YOU and kind not in (
            EffectKind.SEQUENCE,
            EffectKind.CHOOSE_MODE,
        ):
            # "Each opponent", "an opponent", the UNLESS_PAYS payer peeked
            # from its child: nothing "that player" could safely copy.
            state.player = AMBIGUOUS

    if kind is EffectKind.CLASH:
        state.player = PlayerFilter(PlayerScope.CHOSEN_PLAYER)  # the opponent clashed with
    if (
        kind is EffectKind.REVEAL
        and state.player is None
        and effect.targets is not None
        and effect.targets.from_top == 1
        and effect.targets.owner is ControllerRelation.SPECIFIC
    ):
        # "The owner of target permanent shuffles it into their library, then
        # reveals the top card of their library. ... they put it onto the
        # battlefield" (Chaos Warp): a card in a library is that player's own.
        state.player = PlayerFilter(PlayerScope.REMEMBERED_OWNER)
    if naming_self:
        pass
    elif "and target" in effect.keywords:
        state.obj = AMBIGUOUS  # two objects named: "its controller" has no one answer
    elif kind in _REMEMBERING and effect.targets is not None:
        if _is_per_player_sacrifice(effect):
            state.obj = AMBIGUOUS
        elif _single(effect):
            state.obj = REMEMBERED
            if kind in _CARDS_ONLY and effect.targets.zones and effect.targets.zones <= _NO_CONTROLLER_THERE:
                # "Deals 6 damage to target creature. You may exile a card from
                # your graveyard. If you do, ... that creature's controller"
                # (Heated Argument): not that card's.
                state.obj = CARD
            if effect.targets.and_all is not None and effect.targets.and_all.controller is ControllerRelation.ANY:
                state.obj = AMBIGUOUS  # several objects, whoever controls them
            named = _player_named_by(effect)
            if named is not None:
                state.player = named
        else:
            state.obj = AMBIGUOUS
    elif kind is EffectKind.COUNTER_SPELL and effect.targets is not None:
        state.obj = REMEMBERED if _single(effect) else AMBIGUOUS
    elif kind in _CLOBBERS_REMEMBERED or (
        kind is EffectKind.SACRIFICE and effect.targets is not None
    ):
        state.obj = AMBIGUOUS
    elif effect.targets is not None and not (
        effect.targets.source_only
        or effect.targets.remembered
        or effect.targets.trigger_source
    ):
        # "Up to one target creature gets -2/-0. Its controller mills two
        # cards": a new object was named, and this instruction does not tell
        # the engine which - so "its" no longer has an answer it can give.
        state.obj = AMBIGUOUS


#: Where a card has no controller (CR 108.4), and what moves it somewhere it
#: still has none.
_NO_CONTROLLER_THERE = frozenset({Zone.HAND, Zone.LIBRARY, Zone.GRAVEYARD})
_CARDS_ONLY = frozenset({EffectKind.EXILE, EffectKind.RETURN_TO_HAND, EffectKind.PUT_ON_LIBRARY, EffectKind.DISCARD})


def _player_named_by(effect: Effect):
    """The player an instruction on one object names along the way, if any.

    "Destroy target creature *an opponent controls*. That player ..." and
    "Return target permanent to *its owner's* hand. Then that player ..."
    name a player without a player phrase of their own; which one is read
    off the object as it was (CR 608.2h). Both at once is two candidates.
    """
    spec = effect.targets
    by_control = spec is not None and (
        spec.controller is ControllerRelation.OPPONENT
        # "Exile target creature and all other creatures *its controller*
        # controls ...": everything acted on is that one player's.
        or (spec.and_all is not None and spec.and_all.controller is ControllerRelation.SPECIFIC)
    )
    by_owner = effect.kind is EffectKind.RETURN_TO_HAND
    if by_control and by_owner:
        return AMBIGUOUS
    if by_control:
        return PlayerFilter(PlayerScope.REMEMBERED_CONTROLLER)
    if by_owner:
        return PlayerFilter(PlayerScope.REMEMBERED_OWNER)
    return None


def _single(effect: Effect) -> bool:
    """Whether the instruction acts on exactly one object."""
    spec = effect.targets
    if spec is None:
        return False
    if spec.remembered or spec.trigger_source:
        return True
    count = spec.count
    if isinstance(count, int):
        count = Value.of(count)
    one = count is not None and count.is_constant and count.constant == 1
    if effect.is_targeted:
        return count is None or one
    return one and not spec.up_to


def _mentions_referred(root, scope: PlayerScope = PlayerScope.REFERRED_PLAYER) -> bool:
    """Whether an unresolved "that player" (or another scope) is anywhere in the IR."""
    stack = [root]
    seen: set[int] = set()
    while stack:
        node = stack.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, PlayerFilter):
            if node.scope is scope:
                return True
        if dataclasses.is_dataclass(node) and not isinstance(node, type):
            for field in dataclasses.fields(node):
                value = getattr(node, field.name, None)
                if value is None or isinstance(value, (str, int, float, bool)):
                    continue
                stack.append(value)
        elif isinstance(node, (tuple, list, frozenset, set)):
            stack.extend(item for item in node if not isinstance(item, (str, int)))
    return False

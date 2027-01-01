"""What is counted of a turn: "the number of creatures that died this turn",
"for each other instant and sorcery spell you've cast this turn", "for each
opponent who lost life this turn".

Each comes after "the number of", "the amount of" or "for each", and is read
to its end or not at all.
"""

from __future__ import annotations

from dataclasses import replace

from ..rules.kernel.enums import Zone
from ..rules.kernel.events import EventKind
from ..rules.kernel.query import (
    EACH_OPPONENT,
    EACH_PLAYER,
    YOU,
    ControllerRelation,
    PlayerFilter,
    PlayerScope,
    Value,
    ValueKind,
)
from .counter_moves import removed_this_way
from .tokens import Stream
from .who_did import who_did, who_is

THAT_PLAYER = PlayerFilter(PlayerScope.REFERRED_PLAYER)

#: Who, in front of the verb. "They've" is the player just named.
_WHO: tuple[tuple[str, PlayerFilter], ...] = (
    ("you've", YOU),
    ("you have", YOU),
    ("you", YOU),
    ("your opponents have", EACH_OPPONENT),
    ("your opponents", EACH_OPPONENT),
    ("they've", THAT_PLAYER),
    ("they have", THAT_PLAYER),
    ("they", THAT_PLAYER),
    ("that player has", THAT_PLAYER),
    ("that player", THAT_PLAYER),
)

#: Things counted without a description: (noun, verbs, event).
_COUNTED: tuple[tuple[tuple[str, ...], tuple[str, ...], EventKind], ...] = (
    (("card", "cards"), ("drawn", "drew"), EventKind.DREW_CARD),
    (("card", "cards"), ("discarded",), EventKind.DISCARDED),
    (("token", "tokens"), ("created",), EventKind.TOKEN_CREATED),
    (("time", "times"), ("descended",), EventKind.DESCENDED),
)

#: What a player did or had done to them, for counting the players it's true of.
_DEEDS: tuple[tuple[str, tuple[EventKind, ...], int], ...] = (
    ("lost life", (EventKind.LIFE_LOST,), 1),
    ("gained life", (EventKind.LIFE_GAINED,), 1),
    ("drew two or more cards", (EventKind.DREW_CARD,), 2),
    ("discarded a card", (EventKind.DISCARDED,), 1),
    ("were dealt combat damage", (EventKind.COMBAT_DAMAGE_DEALT,), 1),
    ("was dealt combat damage", (EventKind.COMBAT_DAMAGE_DEALT,), 1),
    ("were dealt damage", (EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT), 1),
    ("was dealt damage", (EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT), 1),
)


def turn_tally(stream: Stream) -> Value | None:
    """What follows "the number of" or "for each", when it's about this turn."""
    mark = stream.mark()
    for reader in (removed_this_way, _players_who, _life, _plainly_counted, _described):
        found = reader(stream)
        if found is not None:
            return found
        stream.reset(mark)
    return None


def _who(stream: Stream) -> PlayerFilter | None:
    for words, players in _WHO:
        if stream.accept_phrase(words):
            return players
    return None


def _players_who(stream: Stream) -> Value | None:
    """"Opponent who lost life", "of your opponents who were dealt combat
    damage": players, each once."""
    if stream.accept_phrase("of your opponents") or stream.accept_phrase("your opponents") or stream.accept("opponent", "opponents"):
        players = EACH_OPPONENT
    elif stream.accept("player", "players"):
        players = EACH_PLAYER
    else:
        return None
    if stream.accept_phrase("you attacked"):
        # "The number of opponents you attacked this turn", "for each opponent
        # you attacked" of an "if you attacked this turn" (Rose).
        if not stream.accept_phrase("this turn") and not stream.done and not stream.at("."):
            return None
        return Value(kind=ValueKind.PLAYERS_ATTACKED_THIS_TURN, players=players)
    which = who_did(stream)
    if which:
        # "You draw a card for each opponent who drew a card this way."
        return Value(kind=ValueKind.PLAYER_COUNT, players=replace(players, this_way=which))
    who = who_is(stream)
    if who is not None and not stream.at("this"):
        # "Draw a card for each opponent who controls fewer creatures than you."
        return Value(kind=ValueKind.PLAYER_COUNT, players=replace(players, who=who))
    if not stream.accept("who", "that"):
        return None
    for words, kinds, least in _DEEDS:
        if stream.accept_phrase(words) and stream.accept_phrase("this turn"):
            return Value(
                kind=ValueKind.PLAYER_COUNT,
                players=players,
                event_kinds=tuple(int(k) for k in kinds),
                constant=least,
            )
    return None


def _life(stream: Stream) -> Value | None:
    """"1 life your opponents have lost", "life you've gained": how much."""
    if stream.peek().text == "1":
        stream.next()
    if not stream.accept("life"):
        return None
    players = _who(stream)
    if players is None:
        return None
    kind = EventKind.LIFE_LOST if stream.accept("lost") else EventKind.LIFE_GAINED if stream.accept("gained") else None
    if kind is None or not stream.accept_phrase("this turn"):
        return None
    return Value(kind=ValueKind.EVENT_AMOUNT_THIS_TURN, players=players, event_kinds=(int(kind),))


def _plainly_counted(stream: Stream) -> Value | None:
    for nouns, verbs, kind in _COUNTED:
        look = stream.mark()
        if stream.accept(*nouns):
            players = _who(stream)
            if players is not None and stream.accept(*verbs) and stream.accept_phrase("this turn"):
                return Value(kind=ValueKind.EVENT_COUNT_THIS_TURN, players=players, event_kinds=(int(kind),))
        stream.reset(look)
    return None


def _what_happened(stream: Stream) -> tuple[EventKind, PlayerFilter] | None:
    """The verb after the noun, and whose doing or whose permanents."""
    if stream.accept_phrase("you had enter the battlefield under your control"):
        return EventKind.ENTERS_BATTLEFIELD, YOU
    stream.accept("that")
    stream.accept("was", "were")
    under_yours = "under your control"
    for words, kind in (
        ("entered the battlefield", EventKind.ENTERS_BATTLEFIELD),
        ("entered", EventKind.ENTERS_BATTLEFIELD),
        ("died", EventKind.DIES),
        ("put into graveyards from the battlefield", EventKind.DIES),
        ("put into a graveyard from the battlefield", EventKind.DIES),
        ("left the battlefield", EventKind.LEAVES_BATTLEFIELD),
        ("sacrificed", EventKind.SACRIFICED),
        ("attacked", EventKind.ATTACKS),
        ("cast", EventKind.CAST_SPELL),
    ):
        if stream.accept_phrase(words):
            yours = kind not in (EventKind.SACRIFICED, EventKind.ATTACKS, EventKind.CAST_SPELL) and stream.accept_phrase(under_yours)
            return kind, YOU if yours else EACH_PLAYER
    players = _who(stream)
    if players is None:
        return None
    for word, kind in (
        ("cast", EventKind.CAST_SPELL),
        ("sacrificed", EventKind.SACRIFICED),
        ("created", EventKind.TOKEN_CREATED),
    ):
        if stream.accept(word):
            return kind, players
    return None


def _described(stream: Stream) -> Value | None:
    """"Nontoken creature that died under your control", "noncreature spells
    they've cast", "other spell you've cast ... from anywhere other than your
    hand": asked of each as it was then (``turn_objects`` in the engine)."""
    from .conditions import _cast_from_where, _known_afterwards
    from .nouns import parse_object_filter

    spec = parse_object_filter(stream)
    if spec is None or spec.count is not None or spec.up_to:
        return None
    look = stream.mark()
    stream.accept("that")
    stream.accept("was", "were")
    yours = bool(stream.accept_phrase("put into your graveyard from the battlefield"))
    if not yours:
        stream.reset(look)
    happened = (EventKind.DIES, EACH_PLAYER) if yours else _what_happened(stream)
    if happened is None:
        return None
    kind, players = happened
    if kind is EventKind.CAST_SPELL:
        if spec.zones != frozenset({Zone.STACK}):
            return None
        spec = _cast_from_where(stream, spec)
        if spec is None:
            return None
    # "each other instant and sorcery spell you've cast *before it* this turn"
    # (Thousand-Year Storm): other than "it", the spell copied, not this.
    before = kind is EventKind.CAST_SPELL and spec.other_than_source and bool(stream.accept_phrase("before it"))
    if before:
        spec = replace(spec, other_than_source=False)
    if not stream.accept_phrase("this turn"):
        return None
    if kind is EventKind.CAST_SPELL and stream.at("from"):
        spec = _cast_from_where(stream, spec)
        if spec is None:
            return None
    if spec.controller is ControllerRelation.YOU:
        # "creatures you control that attacked"
        players, spec = YOU, replace(spec, controller=ControllerRelation.ANY)
    if not _known_afterwards(spec):
        return None
    if yours:
        # a card goes to its owner's graveyard, whoever controlled it (CR 404.2)
        spec = replace(spec, owner=ControllerRelation.YOU)
    return Value(
        kind=ValueKind.OBJECT_EVENTS_THIS_TURN,
        filter=replace(spec, zones=frozenset()),
        players=players,
        event_kinds=(int(kind),),
        of_affected=before,
    )


__all__ = ["turn_tally"]


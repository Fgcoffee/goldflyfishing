"""Parsing trigger conditions (CR 603).

A trigger is "At/When/Whenever <event>, <effect>", and the comma is the join.
Finding the comma is not enough, though - "When this creature enters, if you
control three artifacts, draw a card" puts an intervening-if clause between
them, and CR 603.4 makes that clause load-bearing: it is checked when the
ability triggers *and* again when it resolves, and failing either time means
the ability does nothing.

The events themselves are a small, closed vocabulary, which is why this module
is a table rather than a grammar.
"""

from __future__ import annotations

import re

from ..rules.cr600_spells_and_abilities.abilities import TriggerCondition
from ..rules.kernel.enums import CardType, Color, Phase, Zone
from ..rules.kernel.events import EventKind
from dataclasses import replace

from ..rules.kernel.query import (
    ALWAYS,
    Comparison,
    Condition,
    ConditionKind,
    ControllerRelation,
    NumericConstraint,
    ObjectFilter,
    PlayerFilter,
    PlayerScope,
    Value,
    ValueKind,
)
from .activation_triggers import cast_or_activate
from .nouns import parse_object_filter, parse_player_filter
from .tokens import Stream, TokenKind

SELF = ObjectFilter(source_only=True)
YOU = PlayerFilter(PlayerScope.YOU)

#: The nouns that can follow "this" and still mean the source object. Kept in
#: step with the same list in ``nouns``, because a card type missing from
#: either place silently turns a self-trigger into an unreadable one.
_SELF_NOUNS = (
    "creature", "permanent", "artifact", "enchantment", "land", "card",
    "spell", "planeswalker", "battle", "equipment", "aura", "vehicle",
    "token", "saga", "class", "case", "room", "siege", "spacecraft", "creature's",
)

#: Phase and step triggers. "At the beginning of your upkeep" and its
#: relatives, which are by far the most common triggers in the corpus.
_STEP_TRIGGERS: tuple[tuple[str, EventKind], ...] = (
    ("upkeep", EventKind.UPKEEP),
    ("draw step", EventKind.DRAW_STEP),
    ("end step", EventKind.END_STEP),
    ("untap step", EventKind.UNTAP_STEP),
    ("first main phase", EventKind.PHASE_BEGAN),
    ("precombat main phase", EventKind.PHASE_BEGAN),
    ("postcombat main phase", EventKind.PHASE_BEGAN),
    ("second main phase", EventKind.PHASE_BEGAN),
    ("main phase", EventKind.PHASE_BEGAN),
    ("combat", EventKind.PHASE_BEGAN),
)


#: CR 500.1: which phase a phase trigger's phrase names. The phrases share
#: one event, so without this "at the beginning of combat" would fire as
#: every phase begins.
_MAIN_PHASES = frozenset({int(Phase.PRECOMBAT_MAIN), int(Phase.POSTCOMBAT_MAIN)})
_PHASES: dict[str, frozenset[int]] = {
    "first main phase": frozenset({int(Phase.PRECOMBAT_MAIN)}),
    "precombat main phase": frozenset({int(Phase.PRECOMBAT_MAIN)}),
    "postcombat main phase": frozenset({int(Phase.POSTCOMBAT_MAIN)}),
    "second main phase": frozenset({int(Phase.POSTCOMBAT_MAIN)}),
    "main phase": _MAIN_PHASES,
    "combat": frozenset({int(Phase.COMBAT)}),
}


#: CR 120: combat damage is damage. The engine emits the two as different
#: events so "combat damage" can be asked for alone, which means "deals
#: damage" has to watch both - watching one never fired in combat.
_ANY_DAMAGE = frozenset({EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT})


def _combat_damage_to_players(stream: Stream, source) -> TriggerCondition | None:
    """"deals combat damage to an opponent / to you / to one of your
    opponents": the recipient is a kind of player, read as "to a player" is
    (``to_player``) with the players it names, as ``_deals_damage`` does for
    any damage. Anything else after "to" is left for the other readers."""
    mark = stream.mark()
    if not (stream.accept_phrase("deals combat damage to") or stream.accept_phrase("deal combat damage to")):
        return None
    players, _ = parse_player_filter(stream)
    if players is None or stream.peek().kind is not TokenKind.PUNCT:
        stream.reset(mark)
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.COMBAT_DAMAGE_DEALT}),
        source=source,
        players=players,
        to_player=True,
        text="whenever something deals combat damage to a player",
    )


def _combat_damage_to_permanents(stream: Stream, source) -> TriggerCondition | None:
    """"deals combat damage to a creature" (Stinkweed Imp): once for each
    creature it damaged. "Deals combat damage", naming nothing (Umezawa's
    Jitte): once for all it dealt at the same time (CR 603.2c), which the
    engines ask of a condition with a source and no recipient."""
    from dataclasses import replace

    mark = stream.mark()
    if not (stream.accept_phrase("deals combat damage") or stream.accept_phrase("deal combat damage")):
        return None
    recipient = None
    if stream.accept("to"):
        recipient, batched = _event_subject(stream)
        if recipient is None or recipient is _UNREADABLE or batched or recipient.zones != frozenset({Zone.BATTLEFIELD}):
            stream.reset(mark)
            return None
        recipient = replace(recipient, count=None)
    if not (stream.at(",") or stream.at("during")):
        stream.reset(mark)
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.COMBAT_DAMAGE_DEALT}),
        source=source,
        subject=recipient,
        text="whenever something deals combat damage" + (" to a permanent" if recipient is not None else ""),
    )


#: The text of ``_combat_damage_to_player_or``'s reading, so the batched
#: path can refuse it.
_PLAYER_OR_TEXT = "whenever something deals combat damage to a player or permanent"
_DAMAGE_PLAYER_OR_TEXT = "whenever something deals damage to a player or permanent"


def _combat_damage_to_player_or(stream: Stream, source) -> TriggerCondition | None:
    """"deals combat damage to a player or planeswalker" / "to a player or
    battle" (CR 510.2): one combat damage event, matched by either half: to a
    player (``to_player``), or to a permanent of that type (the event's
    object is the damaged permanent, as for "deals damage to a creature").
    Two whole halves under ``alternatives``, because ``to_player`` and a
    recipient filter can't be one condition.

    Not exact: a creature with trample over planeswalkers that assigns
    damage to a planeswalker and through to its controller (CR 702.19c)
    makes two damage events, and this
    triggers on both, where the printed trigger is one event of dealing
    combat damage. Not checked against the engines' event split."""
    from ..rules.kernel.query import ObjectFilter
    from ..rules.kernel.enums import CardType

    mark = stream.mark()
    events = frozenset({EventKind.COMBAT_DAMAGE_DEALT})
    said = "combat damage"
    if stream.accept_phrase("deals damage to a player or") or stream.accept_phrase("deal damage to a player or"):
        # "Whenever a creature you control with deathtouch deals damage to a
        # player or planeswalker" (Vraska, Swarm's Eminence): any damage,
        # combat or not (CR 120.1), one event to one recipient.
        events = frozenset({EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT})
        said = "damage"
    elif not (
        stream.accept_phrase("deals combat damage to a player or")
        or stream.accept_phrase("deal combat damage to a player or")
    ):
        return None
    kinds = {"planeswalker": CardType.PLANESWALKER, "battle": CardType.BATTLE}
    word = next((w for w in kinds if stream.accept(w)), None)
    if word is None:
        stream.reset(mark)
        return None
    if stream.peek().kind is not TokenKind.PUNCT:
        stream.reset(mark)
        return None
    to_player = TriggerCondition(
        event_kinds=events,
        source=source,
        to_player=True,
        text=f"whenever something deals {said} to a player",
    )
    to_permanent = TriggerCondition(
        event_kinds=events,
        source=source,
        subject=ObjectFilter(types_all=kinds[word]),
        text=f"whenever something deals {said} to a {word}",
    )
    return TriggerCondition(
        event_kinds=events,
        source=source,
        alternatives=(to_player, to_permanent),
        text=_PLAYER_OR_TEXT if said == "combat damage" else _DAMAGE_PLAYER_OR_TEXT,
    )


#: Turned off by ``compile._triggered`` to read a line the old way when its
#: body doesn't read with "that creature" as the blocker.
READ_BLOCKED_BY = True
#: Whether "one or more creatures attack you" is read (``_attacked``); off
#: for a re-read when the body names "those creatures", the batch neither
#: engine keeps.
READ_BATCHED_ATTACKED = True


def _becomes_blocked_by_a_creature(stream: Stream, subject) -> TriggerCondition | None:
    """"becomes blocked by a creature," (CR 509.3d): once for each blocker,
    the BECOMES_BLOCKED_BY event both engines emit with the blocker as its
    source. The body's "that creature" is that blocker (``compile``)."""
    from ..rules.kernel.query import ObjectFilter
    from ..rules.kernel.enums import CardType

    mark = stream.mark()
    if not READ_BLOCKED_BY:
        return None
    if not stream.accept_phrase("becomes blocked by"):
        return None
    # "by a creature", "by a non-Wall creature", "by an artifact creature",
    # "by a white creature": one blocker, of that kind, as the event's
    # source. Not "by two or more creatures" (a count of blockers).
    if not stream.at("a", "an"):
        stream.reset(mark)
        return None
    from dataclasses import replace as _r

    blocker = parse_object_filter(stream)
    if (
        blocker is None
        or stream.peek().kind is not TokenKind.PUNCT
        or not (blocker.types_all & CardType.CREATURE)
        or blocker.up_to
        or (blocker.count is not None and blocker.count != Value.of(1))
        or blocker.controller is not ControllerRelation.ANY
        or blocker.any_of
    ):
        stream.reset(mark)
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.BECOMES_BLOCKED_BY}),
        subject=subject,
        source=_r(blocker, count=None),
        text="whenever something becomes blocked by a creature",
    )


#: What "attacks ..." names, longest first (``TriggerCondition.attacked``).
_ATTACKED = tuple(
    sorted(
        (
            ("you or a planeswalker you control", 2),
            ("one of your opponents or a planeswalker they control", 4),
            ("one of your opponents or a planeswalker an opponent controls", 4),
            ("an opponent or a planeswalker they control", 4),
            ("an opponent or a planeswalker an opponent controls", 4),
            ("one of your opponents", 3),
            ("an opponent", 3),
            ("a battle", 5),
            ("a player", 6),
            ("enchanted player", 7),
            ("you", 1),
        ),
        key=lambda entry: -len(entry[0].split()),
    )
)


def _attacked(stream: Stream, subject) -> int:
    """CR 508.3a: "whenever [a creature] attacks [a player, planeswalker, or
    battle]" - what it must be attacking, when the words are the whole rest
    of the condition (a comma follows). For one creature at a time, and for
    "one or more creatures attack you": one trigger for the declaration
    (CR 603.2c, 508.3b), which ``_event_trigger`` keeps only when "one or
    more" was written; its "those creatures" isn't bound, the batch being
    kept by neither engine. Zero, with nothing consumed, when no such words
    are there."""
    one = subject.source_only or (subject.count is not None and subject.count == Value.of(1) and not subject.up_to)
    if not one and (subject.count is not None or subject.up_to):
        return 0
    for phrase, value in _ATTACKED:
        if not one and (value not in (1, 6) or not READ_BATCHED_ATTACKED):
            # "One or more creatures attack you" and "... attack a player"
            # only (see _event_trigger): the second triggers once for each
            # player attacked (both engines batch it by defending player).
            # With "one of your opponents" it isn't settled whether that is
            # one trigger or one for each opponent attacked.
            continue
        mark = stream.mark()
        if stream.accept_phrase(phrase):
            if stream.peek().kind is TokenKind.PUNCT and stream.peek().text == ",":
                return value
            stream.reset(mark)
    return 0


def _equipped_attacks_the_most_life(stream: Stream, subject) -> TriggerCondition | None:
    """"Whenever equipped creature attacks the player with the most life or
    tied for most life" (Seraphic Greatsword): dethrone's condition (CR
    702.105a) asked of the attacking creature, the event's object - part of
    the event (CR 603.2). A player, so ``attacked`` 6 and the body's "that
    player" is the player attacked. Only for "equipped" / "enchanted
    creature", one creature."""
    from ..rules.kernel.query import ConditionKind as _CK

    if subject is None or subject.has_attached is None or not subject.has_attached.source_only:
        return None
    mark = stream.mark()
    if not (stream.accept_phrase("attacks the player with the most life or tied for most life") and stream.at(",")):
        stream.reset(mark)
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.ATTACKS}),
        subject=subject,
        attacked=6,
        trigger_if=Condition(kind=_CK.ATTACKING_PLAYER_WITH_MOST_LIFE, text="it attacks the player with the most life"),
        text="whenever something attacks the player with the most life",
    )


def _attacks_while(stream: Stream, subject) -> TriggerCondition | None:
    """"Whenever this creature attacks while you control a creature with
    power 4 or greater, ...": the state is part of the trigger event (CR
    603.2), checked as the creature attacks and not again on resolution -
    only an "if" right after the trigger condition is an intervening "if"
    (CR 603.4), and "while" is not one. ``trigger_if``. The condition must
    be read whole and end the trigger condition (a comma follows); one that
    names an object referred to earlier ("its power") has nothing to name
    yet and is refused."""
    from ..rules.kernel.query import ConditionKind as _CK

    mark = stream.mark()
    if stream.accept_phrase("attacks the player with the most life or tied for most life"):
        # CR 508.3a, 702.105a (dethrone's wording): the player it attacks
        # has the most life as it attacks - part of the trigger event.
        if not subject.source_only or not stream.at(","):
            stream.reset(mark)
            return None
        return TriggerCondition(
            event_kinds=frozenset({EventKind.ATTACKS}),
            subject=subject,
            trigger_if=Condition(kind=_CK.ATTACKING_PLAYER_WITH_MOST_LIFE, text="it attacks the player with the most life"),
            text="when this attacks the player with the most life",
        )
    if not stream.accept_phrase("attacks while"):
        return None
    if stream.accept_phrase("you have the most life or are tied for most life"):
        condition = Condition(kind=_CK.YOU_HAVE_MOST_LIFE, text="you have the most life or are tied for it")
    else:
        look = stream.mark()
        condition = _count_condition(stream)
        if condition is None or not stream.at(","):
            from .clauses import _condition

            stream.reset(look)
            condition = _condition(stream)
    if condition is None or not stream.at(",") or _refers_back(condition):
        stream.reset(mark)
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.ATTACKS}),
        subject=subject,
        trigger_if=condition,
        text="when this attacks while ...",
    )


def _blocks_a_creature(stream: Stream, subject) -> TriggerCondition | None:
    """"blocks a creature" (CR 509.3b): once for each attacking creature it
    blocks, the BLOCKS_CREATURE event both engines emit with the attacker as
    its source; "blocks or becomes blocked by a creature" (509.3b, 509.3d):
    either event, so once for each creature on the other side of the block,
    which is the event's source. The body's "that creature" is that other
    creature (``compile``). The other creature's kind is read as for
    "becomes blocked by" (one creature, of that kind, any controller), and
    is checked as the event happens (CR 509.3f)."""
    from ..rules.kernel.enums import CardType

    if not READ_BLOCKED_BY:
        return None
    mark = stream.mark()
    if stream.accept_phrase("blocks or becomes blocked by"):
        kinds = frozenset({EventKind.BLOCKS_CREATURE, EventKind.BECOMES_BLOCKED_BY})
        text = "whenever something blocks or becomes blocked by a creature"
    elif stream.accept("blocks"):
        kinds = frozenset({EventKind.BLOCKS_CREATURE})
        text = "whenever something blocks a creature"
    else:
        return None
    if not stream.at("a", "an"):
        stream.reset(mark)
        return None
    from dataclasses import replace as _r

    other = parse_object_filter(stream)
    if (
        other is None
        or stream.peek().kind is not TokenKind.PUNCT
        or stream.peek().text != ","
        or not (other.types_all & CardType.CREATURE)
        or other.up_to
        or (other.count is not None and other.count != Value.of(1))
        or other.controller is not ControllerRelation.ANY
        or other.any_of
    ):
        stream.reset(mark)
        return None
    return TriggerCondition(event_kinds=kinds, subject=subject, source=_r(other, count=None), text=text)


def _deals_damage(stream: Stream, source, text: str) -> TriggerCondition:
    """"[source] deals damage", optionally "to a player", "to an opponent",
    "to a creature". The recipient narrows the trigger; it was read and
    thrown away, so "deals damage to an opponent" fired on damage to anything.
    """
    stream.accept("to")
    players, _ = parse_player_filter(stream)
    recipient, batched = (None, False)
    if players is None:
        recipient, batched = _event_subject(stream)
        if recipient is _UNREADABLE:
            return None
    return TriggerCondition(
        event_kinds=_ANY_DAMAGE,
        source=source,
        subject=recipient,
        players=players,
        to_player=players is not None,
        batched=batched,
        text=text,
    )


#: What a permanent named for several people does ("Whenever The Neutrinos
#: attack"), as it is written of one.
_OF_ONE = {"enter": "enters", "attack": "attacks", "block": "blocks", "die": "dies", "deal": "deals", "leave": "leaves", "become": "becomes"}


def _one_of_several(stream: Stream) -> None:
    """"When Bebop & Rocksteady attack or block, ...": the name stands for one
    permanent (CR 201.5), so the verbs are read as if it said "this attacks or
    blocks". Only the words of the trigger itself, up to its comma."""
    if not stream.at("this"):
        return
    at = stream.pos + 1
    while at < len(stream.tokens) and stream.tokens[at].lower in _OF_ONE:
        stream.tokens[at] = replace(stream.tokens[at], text=_OF_ONE[stream.tokens[at].lower])
        at += 1
        if at < len(stream.tokens) and stream.tokens[at].lower in ("or", "and"):
            at += 1


def _an_opponent_does_one_of(stream: Stream) -> TriggerCondition | None:
    """"Whenever an opponent attacks you with two or more creatures, draws
    their second card each turn, *or* casts their second spell each turn, ..."
    (Trouble in Pairs): each read as if it said "an opponent" itself."""
    start = stream.mark()
    if not stream.at_phrase("an opponent"):
        return None
    parts = [[]]
    at = start + 2
    while at < len(stream.tokens) and stream.tokens[at].text != ".":
        token = stream.tokens[at]
        if token.text == ",":
            if len(parts) > 2 and parts[-1][:1] and parts[-1][0].lower == "or":
                break
            parts.append([])
        else:
            parts[-1].append(token)
        at += 1
    if len(parts) < 3 or not parts[-1] or parts[-1][0].lower != "or":
        return None
    parts[-1] = parts[-1][1:]
    events = []
    for part in parts:
        one = Stream(tokens=[*stream.tokens[start : start + 2], *part, *Stream.of(",").tokens[:1]])
        event = _event_trigger(one)
        if event is None or not one.at(",") or event.alternatives or not event.intervening_if.is_always:
            return None
        events.append(event)
    stream.reset(at)
    return TriggerCondition(
        event_kinds=frozenset().union(*(event.event_kinds for event in events)),
        alternatives=tuple(events),
        text="whenever an opponent does one of several things",
    )


def parse_trigger(stream: Stream) -> TriggerCondition | None:
    """The condition half of a triggered ability, up to and including its comma."""
    start = stream.mark()
    if not stream.accept("at", "when", "whenever"):
        return None
    several = _an_opponent_does_one_of(stream)
    if several is not None:
        stream.skip_punct(",")
        return several
    _one_of_several(stream)

    condition = _players_together(_step_trigger(stream) or _event_trigger(stream))
    if condition is None and stream.tokens[start].lower == "when":
        from .trigger_events import state

        condition = state(stream)
        if condition is not None:
            stream.skip_punct(",")
            return condition
    if condition is None:
        return None
    condition = _first_time_for_this(stream, condition)
    condition = _while_it_has_counters(stream, condition)
    condition = _while_monarch(stream, condition)

    during = _during_tail(stream, condition)
    if during is not None:
        from dataclasses import replace

        if not condition.intervening_if.is_always:
            during = Condition(
                kind=ConditionKind.AND,
                operands=(condition.intervening_if, during),
                text=f"{condition.intervening_if.text} and {during.text}",
            )
        condition = replace(condition, intervening_if=during)

    condition = _and_whenever(stream, condition)
    if condition is None:
        stream.reset(start)
        return None

    asked_from = stream.mark()
    intervening = _not_their_turn(stream, condition) or _no_token_itself(stream, condition) or _intervening_if(stream)
    if (
        intervening is not None
        and _names_was_cast(intervening)
        and not (condition.subject is not None and condition.subject.source_only)
    ):
        # "Whenever another creature you control enters, if you cast it":
        # "it" is the entering creature, not the source (The Sibsig Ceremony),
        # and "you" is who cast it, whoever controls it now (Wild Pair).
        if EventKind.ENTERS_BATTLEFIELD not in condition.event_kinds:
            stream.reset(start)
            return None
        said = " ".join(t.lower for t in stream.tokens[asked_from : stream.mark()])
        intervening = _cast_of_the_trigger_object(intervening, by_you="you cast it" in said)
    if intervening is not None:
        # CR 603.4 adds a check to the trigger; it takes nothing away. The
        # condition used to be rebuilt field by field, and every field the
        # rebuild did not name was lost: "one or more creatures die, if ..."
        # stopped being one trigger per batch (CR 603.2c), "your second spell
        # each turn, if ..." fired on every spell, and a counter kind, an
        # origin zone or an expend total fell away the same way.
        from dataclasses import replace

        # A condition read with the event ("during your turn") stays; a
        # written one is checked as well, not instead.
        if not condition.intervening_if.is_always:
            intervening = Condition(
                kind=ConditionKind.AND,
                operands=(condition.intervening_if, intervening),
                text=f"{condition.intervening_if.text} and {intervening.text}",
            )
        condition = replace(condition, intervening_if=intervening)
    stream.skip_punct(",")
    return condition


def _first_time_for_this(stream: Stream, condition: TriggerCondition) -> TriggerCondition:
    """"Whenever this deals combat damage to a player *for the first time each
    turn*" (Raphael, Tag Team Tough): of what happens to this one object, the
    first time is the only time it triggers (CR 603.2). Not with an "if"
    after it, which the first time can fail and a later one meet, nor of a
    player's events, which can have come before this did."""
    from dataclasses import replace

    if (
        condition.ordinal
        or condition.once_each_turn
        or condition.alternatives
        or not any(who is not None and who.source_only for who in (condition.subject, condition.source))
    ):
        return condition
    mark = stream.mark()
    if stream.accept_phrase("for the first time each turn") and stream.at(",") and stream.peek(1).lower != "if":
        return replace(condition, once_each_turn=True)
    stream.reset(mark)
    return condition


def _entry_origin(stream: Stream, subject):
    """"enters from a graveyard / from your graveyard / from your hand /
    from exile" (Gitrog's lands, Ghoulcaller's Harvest-style): the zone the
    permanent came from, which both engines put on the ENTERS_BATTLEFIELD
    event (``from_zone``) and ``from_zones`` checks. "Your" graveyard or
    hand is the card's owner's (CR 404.2, 402.1), so it adds owner YOU.
    Returns ``(subject, zones)``; no zones when nothing is named."""
    from dataclasses import replace as _r

    if stream.accept_phrase("from anywhere other than your hand"):
        # "a land you control enters from anywhere other than your hand"
        # (The Lost and the Damned): any zone but a hand - its owner's, the
        # only hand it could come from (CR 400.3). A token, put onto the
        # battlefield from no zone (CR 111.1), isn't counted: the engines'
        # origin check needs a zone, so this errs towards firing less.
        return subject, frozenset(zone for zone in Zone if zone is not Zone.HAND)
    for phrase, zone, yours in (
        ("from a graveyard", Zone.GRAVEYARD, False),
        ("from your graveyard", Zone.GRAVEYARD, True),
        ("from your hand", Zone.HAND, True),
        ("from exile", Zone.EXILE, False),
    ):
        if stream.accept_phrase(phrase):
            if yours:
                subject = _r(subject, owner=ControllerRelation.YOU)
            return subject, frozenset({zone})
    return subject, frozenset()


_NAMES_TARGET = re.compile(
    r"\b(it|those)\b|\bits (?!owner|controller|power|toughness)|\bthat (creature|creatures|permanent|permanents|artifact|land|planeswalker|golem|enchantment)\b"
)


def _effect_names_target(stream: Stream) -> bool:
    """Whether the effect after the condition may mean the spell's target
    with "it", "its", "those" or "that creature": the body reads those as
    what the trigger is about, the spell (Fabled Hero's "put a +1/+1 counter
    on it" is the creature, Loki's "gain control of that creature" the
    target). Not when the effect has named a thing of its own first ("tap
    target creature ... that creature", "reveal a card ... put it"), nor
    "its owner", "its controller", "its power" (the source's). Reminder text
    in parentheses is left out."""
    effect = " ".join(t.lower for t in stream.tokens[stream.mark() :])
    effect = re.sub(r"\([^)]*(\)|$)", " ", effect)
    found = _NAMES_TARGET.search(effect)
    return found is not None and re.search(r"\b(target|cards?)\b", effect[: found.start()]) is None


def _names_targets_plurally(stream: Stream) -> bool:
    """Whether the effect names the targets only as "those <noun>", never
    "it" or "that <noun>" (which of them?)."""
    effect = " ".join(t.lower for t in stream.tokens[stream.mark() :])
    effect = re.sub(r"\([^)]*(\)|$)", " ", effect)
    found = [m.group(0) for m in _NAMES_TARGET.finditer(effect)]
    return bool(found) and all(word.startswith("those") for word in found)


def _player_or_object_target(stream: Stream, spec):
    """"a spell that targets *you*", "... *you or a creature you control*"
    (Reparations), "... *an opponent or a creature an opponent controls*"
    (Danitha, Spear of Agony): one of its targets is that player (CR 115.1)
    or such an object, as alternatives of the spell. Null, with nothing
    consumed, unless it ends the condition and the effect doesn't speak of
    the target ("it", "that creature")."""
    from dataclasses import replace

    from ..rules.kernel.query import PlayerFilter

    look = stream.mark()
    if stream.accept("you"):
        targeted_player = PlayerFilter(scope=PlayerScope.YOU)
    elif stream.accept_phrase("an opponent"):
        targeted_player = PlayerFilter(scope=PlayerScope.OPPONENT)
    else:
        return None
    other = None
    if stream.accept("or"):
        other = parse_object_filter(stream)
        if other is None or other.includes_players or other.count is None or other.up_to:
            stream.reset(look)
            return None
    if not stream.at(",") or spec.any_of or _effect_names_target(stream):
        stream.reset(look)
        return None
    player_alt = ObjectFilter(targets_player=targeted_player)
    if other is None:
        return replace(spec, targets_player=targeted_player)
    object_alt = ObjectFilter(targets_matching=replace(other, count=None, up_to=False))
    return replace(spec, any_of=(player_alt, object_alt))


def _same_name_in_graveyard(stream: Stream, spec, players):
    """"an instant or sorcery spell *that has the same name as a card in your
    graveyard*" (Pyromancer Ascension), "a creature or planeswalker spell
    *with the same name as a card in their graveyard*" (Dragonlord
    Kolaghan): the graveyard is the caster's - "your" after "you cast",
    "their" after another player's - and a name in common is CR 201.2a.
    Unread otherwise, the comma not next."""
    from dataclasses import replace

    look = stream.mark()
    if not (
        stream.accept_phrase("that has the same name as a card in")
        or stream.accept_phrase("with the same name as a card in")
    ):
        return spec
    yours = players is not None and players.scope is PlayerScope.YOU
    if stream.accept_phrase("your graveyard"):
        caster = yours
    elif stream.accept_phrase("their graveyard"):
        caster = players is not None and not yours
    else:
        caster = False
    if not caster or not stream.at(","):
        stream.reset(look)
        return spec
    return replace(spec, same_name_in_graveyard=True)


def _target_named_safely(stream: Stream) -> bool:
    """Whether an effect that names the spell's one target ("it", "that
    creature") can be read as naming it (``remembers_target``): only when the
    spell has one such target - "this creature", "only a single creature" -
    and the effect says nothing of spells or copies, where "it" could be the
    spell itself."""
    if not _effect_names_target(stream):
        return True
    effect = " ".join(t.lower for t in stream.tokens[stream.mark() :])
    effect = re.sub(r"\([^)]*(\)|$)", " ", effect)
    return re.search(r"\b(spells?|cop(y|ies))\b", effect) is None


def _spell_that_targets(stream: Stream, spec):
    """"a spell *that targets this creature*", "an instant or sorcery spell
    *that targets a creature you control*" (heroic, CR 207.2c): one of the
    spell's targets, as chosen while it was cast (CR 601.2c, 115.1), is such
    an object; the trigger is checked once the spell is cast (CR 601.2i).
    Read whole or not at all: only an object noun that ends the condition.
    Left unread (the trigger stays partly read): "targets *only* ...",
    "you or ..." (players), "a modified permanent" (CR 700.9 asks about
    Equipment and Auras too), and "one or more creatures" when the effect
    speaks of "those" or "that many", the targets rather than the spell."""
    from dataclasses import replace

    look = stream.mark()
    if stream.accept_phrase("with a single target") and stream.at(","):
        return replace(spec, targets_only=True)  # CR 115.9a
    stream.reset(look)
    if not stream.accept_phrase("that targets"):
        return spec
    # CR 115.9c: "targets only this creature", "targets only a single
    # creature you control" - one different object chosen as its targets,
    # and it is such an object ("a single" says the same again).
    only = stream.accept("only")
    if only and stream.accept_phrase("a single"):
        # Read as "a <noun>": the words after "single", the comma included.
        only_noun = Stream.of("a " + " ".join(t.text for t in stream.tokens[stream.mark() :]))
        targeted = parse_object_filter(only_noun)
        if targeted is None or not only_noun.at(","):
            stream.reset(look)
            return spec
        consumed = only_noun.mark() - 1
        stream.reset(stream.mark() + consumed)
        if targeted.includes_players or targeted.count is None or targeted.up_to or not _target_named_safely(stream):
            stream.reset(look)
            return spec
        return replace(spec, targets_matching=replace(targeted, count=None, up_to=False), targets_only=True)
    words = [t.lower for t in stream.tokens[stream.mark() :]]
    noun = words[: words.index(",")] if "," in words else words
    multiple = noun[:3] == ["one", "or", "more"]
    players = noun[:1] == ["you"] or noun[:2] == ["an", "opponent"]
    if players and not only:
        either = _player_or_object_target(stream, spec)
        if either is not None:
            return either
    targeted = None
    if not (players or "only" in noun or (only and multiple)):
        targeted = parse_object_filter(stream)
    if targeted is not None and "modified" in noun:
        # CR 700.9: modified is a counter on it, an Equipment attached, or an
        # Aura its controller controls attached; the noun reader writes the
        # first alone ("with a counter"), so it is put back as ``modified``.
        if targeted.has_counter != "*" or noun.count("modified") != 1:
            stream.reset(look)
            return spec
        targeted = replace(targeted, has_counter="", modified=True)
    effect = " ".join(t.lower for t in stream.tokens[stream.mark() :])
    # "one or more creatures, those creatures gain flying" (Storm, Windrider):
    # the spell's targets that are such things; "that many" is a count of
    # them, which no amount here says.
    plural = multiple and _names_targets_plurally(stream)
    if (
        targeted is None
        or not stream.at(",")
        or targeted.includes_players
        or (multiple and "that many" in effect)
        or (_effect_names_target(stream) and not ((targeted.source_only or plural) and _target_named_safely(stream)))
    ):
        stream.reset(look)
        return spec
    if only and not targeted.source_only:
        # "targets only a creature" without "a single" isn't printed; only "this".
        stream.reset(look)
        return spec
    return replace(spec, targets_matching=replace(targeted, count=None, up_to=False), targets_only=only)


def _spell_disjunction(stream: Stream):
    """"a blue or black spell", "a noncreature or Dragon spell", "a blue,
    black, or red spell": one head noun, "spell", after alternatives the
    noun reader takes one at a time. Each alternative is read as "a <word>
    spell" on its own and the spell matches any of them (``any_of``); null,
    with nothing consumed, unless every one reads whole."""
    from dataclasses import replace

    look = stream.mark()
    # "your first outlaw spell each turn" (Discreet Retreat): no article after the ordinal.
    article = stream.accept_phrase("an outlaw spell")
    if article or stream.accept_phrase("outlaw spell"):
        # CR 700.12: an outlaw has the Assassin, Mercenary, Pirate, Rogue, and/or Warlock type.
        outlaw = parse_object_filter(Stream.of("an Assassin, Mercenary, Pirate, Rogue, or Warlock spell ,"))
        if outlaw is not None and len(outlaw.subtypes_any) == 5:
            return outlaw if article else replace(outlaw, count=None)
        stream.reset(look)
        return None
    if not stream.accept("a", "an"):
        return None
    words = []
    while stream.peek().kind is TokenKind.WORD and not stream.at("spell", "or"):
        words.append(stream.next().text)
        if stream.accept(","):
            stream.accept("or")
        elif not stream.accept("or"):
            break
    if len(words) < 2 or not stream.accept("spell"):
        stream.reset(look)
        return None
    alternatives = []
    for word in words:
        alone = Stream.of(f"a {word} spell ,")
        spec = parse_object_filter(alone)
        if spec is None or not alone.at(",") or spec.zones != frozenset({Zone.STACK}):
            stream.reset(look)
            return None
        alternatives.append(replace(spec, count=None))
    return ObjectFilter(zones=frozenset({Zone.STACK}), any_of=tuple(alternatives))


#: "a kicked spell": any of its kicker costs was paid (CR 702.33d; a
#: multikicker cost is a kicker cost, CR 702.33c). Asked of the spell the
#: trigger is about (``remembered``); a fact of its casting, so the same
#: when checked again on resolution (CR 603.4).
_KICKED = Condition(
    kind=ConditionKind.OR,
    operands=(
        Condition(kind=ConditionKind.WAS_KICKED, filter=ObjectFilter(remembered=True), keyword="kicker", text="it was kicked"),
        Condition(kind=ConditionKind.WAS_KICKED, filter=ObjectFilter(remembered=True), keyword="multikicker", text="it was kicked"),
    ),
    text="that spell was kicked",
)


#: "a spell using teamwork" (CR 702.194b), asked the same way.
_BY_TEAMWORK = Condition(kind=ConditionKind.WAS_KICKED, filter=ObjectFilter(remembered=True), keyword="teamwork", text="it was cast using teamwork")


def _cast_or_enters(stream: Stream, players, kinds) -> TriggerCondition | None:
    """"Whenever you cast a black spell *or a Swamp you control enters*"
    (the Staffs of the Magi), "when a player casts a spell *or a creature
    attacks*" (Norin the Wary): two trigger events, either of which triggers
    it (CR 603.2), kept as ``alternatives``. The noun reader would join "a
    black spell or a Swamp you control" into one noun, so the words are
    split at "or a(n)" first and each half read alone: the first as a spell
    noun, the second as an event ("a Swamp you control enters"). Null, with
    nothing consumed, unless both halves read whole."""
    words = [t.lower for t in stream.tokens[stream.mark() :]]
    if "," not in words:
        return None
    comma = words.index(",")
    if comma < 2 or words[comma - 1] not in ("enters", "attacks", "dies") or kinds != {EventKind.CAST_SPELL}:
        return None
    split = next((i for i in range(1, comma - 1) if words[i] == "or" and words[i + 1] in ("a", "an")), None)
    if split is None:
        return None
    texts = [t.text for t in stream.tokens[stream.mark() : stream.mark() + comma]]
    first = Stream.of(" ".join(texts[:split]) + " ,")
    spell = parse_object_filter(first)
    if spell is None or not first.at(",") or spell.zones != frozenset({Zone.STACK}):
        return None
    second = Stream.of(" ".join(texts[split + 1 :]) + " ,")
    entering = _event_trigger(second)
    if entering is None or not second.at(",") or EventKind.CAST_SPELL in entering.event_kinds or entering.alternatives:
        return None
    cast = TriggerCondition(
        event_kinds=frozenset({EventKind.CAST_SPELL}), subject=spell, players=players, text="whenever a player casts a spell"
    )
    stream.reset(stream.mark() + comma)
    return TriggerCondition(
        event_kinds=cast.event_kinds | entering.event_kinds,
        alternatives=(cast, entering),
        text=f"{cast.text} or {entering.text}",
    )


_COLOR_WORDS = {"white": Color.WHITE, "blue": Color.BLUE, "black": Color.BLACK, "red": Color.RED, "green": Color.GREEN}


def _spell_relative(stream: Stream, spec):
    """What the noun reader leaves after "a spell": "that's both red and
    white" (both colours, CR 105.2), "that's one or more colors" (coloured,
    CR 105.2b), "that has flash / convoke" (CR 702.8, 702.51), and a second
    spell noun, "a noncreature spell *or a Dragon spell*" (either). Each
    only when it ends the condition; "that's exactly two colors" and the
    rest are left unread."""
    from dataclasses import replace

    from .nouns import _keyword_run

    if spec.zones != frozenset({Zone.STACK}):
        return spec
    look = stream.mark()
    if stream.accept_phrase("that's both"):
        first = stream.next().lower
        second = stream.next().lower if stream.accept("and") else ""
        if first in _COLOR_WORDS and second in _COLOR_WORDS and first != second and stream.at(","):
            return replace(spec, colors_all=spec.colors_all | _COLOR_WORDS[first] | _COLOR_WORDS[second])
    elif stream.accept_phrase("that's one or more colors"):
        if stream.at(","):
            return replace(spec, must_be_coloured=True)
    elif stream.accept_phrase("with the chosen name"):
        # "As this creature enters, choose a nonland card name" (CR 201.4):
        # the name recorded on the source, which ``of_chosen_name`` asks.
        if stream.at(",") and not spec.of_chosen_name:
            return replace(spec, of_chosen_name=True)
    elif (
        stream.accept_phrase("they don't own")
        or stream.accept_phrase("they do not own")
        # The noun reader stops after "they" (looking for "they control").
        or (look > 0 and stream.tokens[look - 1].lower == "they" and stream.accept_phrase("don't own"))
    ):
        # CR 108.3, 601.2a: who cast it controls it; owned by someone else.
        if stream.at(","):
            return replace(spec, owned_by_controller=False)
    elif stream.accept_phrase("that has"):
        names, any_one = _keyword_run(stream)
        if len(names) == 1 and stream.at(","):
            return replace(spec, has_keyword=(*spec.has_keyword, *names))
    elif stream.at("or") and stream.peek(1).lower in ("a", "an") and stream.accept("or"):
        other = parse_object_filter(stream)
        if other is not None and other.zones == frozenset({Zone.STACK}) and not stream.at(","):
            # "an Equipment spell or a spell that targets a creature you
            # control" (Danitha, Sword of Hope).
            other = _spell_that_targets(stream, other)
        if other is not None and other.zones == frozenset({Zone.STACK}) and stream.at(",") and not spec.any_of and not other.any_of:
            return ObjectFilter(zones=frozenset({Zone.STACK}), any_of=(replace(spec, count=None), replace(other, count=None)))
    elif stream.accept("or"):
        # "a Doctor spell *or creature spell with doctor's companion*" (Rose
        # Noble): a second spell noun with its article left out, read as "a
        # <words>" on its own, whole, up to the comma.
        words = []
        while not stream.done and not stream.at(",") and stream.peek().lower != ".":
            words.append(stream.next().text)
        alone = Stream.of("a " + " ".join(words) + " ,")
        other = parse_object_filter(alone) if "spell" in words else None
        if (
            other is not None
            and alone.at(",")
            and other.zones == frozenset({Zone.STACK})
            and stream.at(",")
            and not spec.any_of
            and not other.any_of
        ):
            return ObjectFilter(zones=frozenset({Zone.STACK}), any_of=(replace(spec, count=None), replace(other, count=None)))
    stream.reset(look)
    return spec


def _play_or_cast(stream: Stream, played: TriggerCondition, players) -> TriggerCondition | None:
    """"Whenever you play a land or cast a spell" (The Endstone, Flubs),
    "plays a land from exile or casts a spell from exile" (Pia Nalaar,
    Urianger, Rocco): two events (CR 305.1, 601.2i), either of which
    triggers it (CR 603.2), as ``alternatives``. "From exile" on the land
    is where it was played from (the event's origin zone). Refused when only
    one half says where from ("play a land or cast a spell from anywhere
    other than your hand", Shadow of the Goblin: the words may cover both).
    Null, with nothing consumed, unless the cast half reads whole."""
    look = stream.mark()
    land_from = played.from_zones
    if not (stream.accept("or") and stream.accept("cast", "casts")):
        stream.reset(look)
        return None
    spec = parse_object_filter(stream)
    if spec is not None:
        spec = _spell_cast_from(stream, spec, players)
    if spec is None or spec.zones != frozenset({Zone.STACK}):
        stream.reset(look)
        return None
    spell_from = spec.cast_from or spec.not_cast_from
    if not stream.at(",") or bool(land_from) != bool(spell_from) or (land_from and spec.cast_from != land_from):
        stream.reset(look)
        return None
    cast = TriggerCondition(
        event_kinds=frozenset({EventKind.CAST_SPELL}), subject=spec, players=players, text="whenever a player casts a spell"
    )
    land = played
    return TriggerCondition(
        event_kinds=land.event_kinds | cast.event_kinds,
        alternatives=(land, cast),
        text=f"{land.text} or {cast.text}",
    )


def _cast_while(stream: Stream) -> Condition | None:
    """"Whenever you cast a spell *while this is attacking*" (Fire Lord
    Azula), "*while this enchantment has two or more quest counters on it*"
    (Pyromancer Ascension), "When you cast this spell *while you control a
    creature*" (Social Snub): part of the trigger event (CR 603.2), checked
    as the spell is cast and not again - only an "if" right after the
    condition is an intervening "if" (CR 603.4). ``trigger_if``, as
    ``_attacks_while``. Read whole, ending the condition, and naming nothing
    referred to earlier."""
    from .clauses import _condition

    look = stream.mark()
    if not stream.accept("while"):
        return None
    condition = _condition(stream)
    if condition is None or not stream.at(",") or _refers_back(condition):
        stream.reset(look)
        return None
    return condition


def _not_first_spell(stream: Stream, players) -> Condition | None:
    """"a spell *other than your first spell each turn*" (Arcbound Tracker),
    "a spell *during your turn other than your first spell that turn*"
    (Geralf): you have cast two or more spells this turn, this one counted
    (CR 601.2i: it was cast before the trigger is checked). Only when you
    cast it ("your first spell"). Part of the cast event (CR 603.2):
    ``trigger_if``, asked once."""
    from ..rules.kernel.query import Comparison

    if players is None or players.scope is not PlayerScope.YOU:
        return None
    look = stream.mark()
    during = stream.accept_phrase("during your turn")
    if not (
        stream.accept_phrase("other than your first spell each turn")
        or stream.accept_phrase("other than your first spell that turn")
    ) or not stream.at(","):
        stream.reset(look)
        return None
    second = Condition(
        kind=ConditionKind.VALUE_COMPARE,
        value=Value(kind=ValueKind.EVENT_COUNT_THIS_TURN, players=YOU, event_kinds=(int(EventKind.CAST_SPELL),)),
        constraint=NumericConstraint(Comparison.GE, Value.of(2)),
        text="other than your first spell this turn",
    )
    if not during:
        return second
    yours = Condition(kind=ConditionKind.IS_YOUR_TURN, text="during your turn")
    return Condition(kind=ConditionKind.AND, operands=(yours, second), text="during your turn, other than your first spell")


def _mana_value_than_experience(stream: Stream, spec):
    """"an instant or sorcery spell *with mana value greater than the number
    of experience counters you have*" (Mizzix of the Izmagnus): the spell's
    mana value (CR 202.3) against your experience counters (CR 122.1), as
    the trigger is checked. Unread unless it ends the condition."""
    from dataclasses import replace

    from ..rules.kernel.query import Comparison

    look = stream.mark()
    if spec.mana_value is not None or not stream.accept_phrase(
        "with mana value greater than the number of experience counters you have"
    ):
        return spec
    if not stream.at(","):
        stream.reset(look)
        return spec
    experience = Value(kind=ValueKind.EXPERIENCE, players=YOU)
    return replace(spec, mana_value=NumericConstraint(Comparison.GT, experience))


def _spell_with_x(stream: Stream, spec, ordinal: bool = False):
    """"a spell *with {X} in its mana cost*" (CR 107.3): ``mana_cost_has_x``.
    An X the effect speaks of is the spell's (CR 107.3e; ``x_of_spell``,
    see ``_effect_x_is_spells``); refused when the effect defines an X of
    its own or has an {X} to pay."""
    from dataclasses import replace

    look = stream.mark()
    if not stream.accept_phrase("with {X} in its mana cost"):
        return spec
    ends = stream.at(",") or (ordinal and stream.at_phrase("each turn"))
    if not ends or (_mentions_x(stream) and not _effect_x_is_spells(stream)):
        stream.reset(look)
        return spec
    return replace(spec, mana_cost_has_x=True)


def _effect_x_is_spells(stream: Stream) -> bool:
    """Whether the effect after "a spell with {X} in its mana cost" speaks of
    an X that can only be the spell's (CR 107.3e: an ability that refers to
    the {X} in another object's mana cost uses that object's X): "put X
    +1/+1 counters on it" (Zaxara), "look at the top X cards" (Geometer's
    Arthropod). Not when the effect defines X ("where X is", "X is"), sets
    it ("the value of X"), or has an {X} of its own to pay."""
    words = [t.lower for t in stream.tokens[stream.mark() :]]
    if not _mentions_x(stream) or "{x}" in words:
        return False
    text = " ".join(words)
    return not re.search(r"\bx (is|are|become|becomes)\b|value of x", text)


def _mentions_x(stream: Stream) -> bool:
    """Whether the rest of the text speaks of an X: the word, or a P/T with
    one ("an X/X blue Shark", "+X/+0")."""
    return any(t.lower == "x" or ("/" in t.lower and "x" in t.lower) for t in stream.tokens[stream.mark() :])


_CAST_FROM_OWN = frozenset({Zone.HAND, Zone.GRAVEYARD, Zone.LIBRARY})


def _spell_cast_from(stream: Stream, spec, players):
    """"a spell *from your graveyard*", "*from exile*", "this spell *from your
    hand*", "*from anywhere other than your (their) hand*", "*other than
    exile*" (CR 601.2a: where it was cast from): ``cast_from`` /
    ``not_cast_from`` on the spell, which is on the stack. A hand, graveyard
    or library must be the caster's own ("your" when you cast it, "their"
    when another player does). Left as before (refused): "from a graveyard"
    and any other owner."""
    from dataclasses import replace

    you_cast = players is not None and players.scope is PlayerScope.YOU
    own = "your" if you_cast else "their"
    zones = spec.zones
    if len(zones) == 1 and zones <= _CAST_FROM_OWN | {Zone.EXILE}:
        # The noun reader took "from your graveyard" as where the spell is.
        (zone,) = zones
        if zone is Zone.EXILE and spec.owner is ControllerRelation.ANY:
            return replace(spec, zones=frozenset({Zone.STACK}), cast_from=zones)
        if zone in _CAST_FROM_OWN and you_cast and spec.owner is ControllerRelation.YOU:
            return replace(spec, zones=frozenset({Zone.STACK}), owner=ControllerRelation.ANY, cast_from=zones)
        return spec
    # "this spell" is the source, wherever the noun reader put it.
    if spec.zones != frozenset({Zone.STACK}) and not spec.source_only:
        return spec
    look = stream.mark()
    if stream.accept("from"):
        other = stream.accept_phrase("anywhere other than")
        if stream.accept_phrase(f"{own} hand"):
            zone = Zone.HAND
        elif other and stream.accept("exile"):
            zone = Zone.EXILE
        else:
            stream.reset(look)
            return spec
        if stream.at(","):
            field = "not_cast_from" if other else "cast_from"
            return replace(spec, **{field: frozenset({zone})})
    stream.reset(look)
    return spec


def _cast_spell_on_stack(spec) -> bool:
    """Whether a cast trigger's spell filter asks for the stack. A cast
    spell is on the stack as the trigger is checked (CR 601.2a); "a spell
    from a graveyard" (River Kelpie) read as a spell *in* a graveyard
    matched nothing, so the trigger never fired. Where it was cast from is
    the spell's ``cast_from``, which no filter asks about yet."""
    return not (spec.zones & {Zone.GRAVEYARD, Zone.EXILE, Zone.LIBRARY, Zone.HAND})


def _and_whenever(stream: Stream, first: TriggerCondition) -> TriggerCondition | None:
    """"When this creature enters and whenever a Detective you control is
    turned face up, ..." (CR 603.2): one ability with two trigger events,
    either of which triggers it. Each half is a whole condition, kept under
    ``alternatives`` as an "or" between subjects is. Returns ``first``
    untouched (the trigger then reads only partly, as before) when no "and
    when/whenever/at" follows, when the second half doesn't read, or when
    the halves can't share one ability: "when this is put into a graveyard"
    works from the graveyard while the other half works on the battlefield.
    A "when you cast this spell" half works on the stack (CR 113.6k), which
    the engines check per half."""
    from dataclasses import replace

    mark = stream.mark()
    if not (stream.accept("and") and stream.at("when", "whenever", "at")):
        stream.reset(mark)
        return first
    stream.next()
    second = None
    if first.subject is not None and first.subject.source_only and stream.accept("it"):
        # "When this creature enters and whenever it attacks while saddled"
        # (Autarch Mammoth): "it" is this, the first half's subject.
        second = _self_event(stream)
    if second is None:
        stream.reset(mark)
        stream.next()
        stream.next()
        second = _step_trigger(stream) or _event_trigger(stream)
    if second is None:
        stream.reset(mark)
        return first
    during = _during_tail(stream, second)
    if during is not None:
        if second.intervening_if.kind is not ConditionKind.ALWAYS:
            # Two conditions on one half; only one has a place.
            stream.reset(mark)
            return first
        second = replace(second, intervening_if=during)
    if not stream.at(","):
        stream.reset(mark)
        return first
    # What this object's own event triggers from somewhere other than the
    # battlefield: cast on the stack, discarded or put into a graveyard from
    # the graveyard it went to (CR 113.6k). Its dying or leaving the
    # battlefield isn't among these: a leaves-the-battlefield ability looks
    # back in time and triggers from the battlefield (CR 603.10a, 603.6c), as
    # the other half does ("when you cast this spell and when this creature
    # dies", Eldrazi Repurposer).
    off_battlefield = {
        EventKind.CAST_SPELL, EventKind.PUT_INTO_GRAVEYARD, EventKind.DISCARDED, EventKind.EXILED,
        EventKind.RETURNED_TO_HAND, EventKind.SHUFFLED_INTO_LIBRARY, EventKind.REVEALED,
    }  # fmt: skip
    # "When you cast this spell and whenever this creature attacks"
    # (Cityscape Leveler): CR 113.6k, a trigger condition that can't trigger
    # from the battlefield functions where it can, the other condition of the
    # same ability on the battlefield; the engine checks each half in its own
    # zone. Only with a battlefield half ("and when this creature dies" stays
    # refused: both halves off the battlefield).
    cast_this = (
        first.subject is not None
        and first.subject.source_only
        and first.event_kinds == frozenset({EventKind.CAST_SPELL})
        and first.intervening_if.kind is ConditionKind.ALWAYS
    )
    for half in (second,) if cast_this else (first, second):
        # An ordinal half ("whenever you draw your third card each turn") is
        # checked within its own alternative, which both matchers do; a
        # batch is folded on the whole ability, so a batched half isn't.
        if (
            half.alternatives
            or half.batched
            or (half.subject is not None and half.subject.source_only and half.event_kinds & off_battlefield)
        ):
            # Left as it was: the first half alone, read only partly.
            stream.reset(mark)
            return first
    return TriggerCondition(
        event_kinds=first.event_kinds | second.event_kinds,
        alternatives=(first, second),
        text=f"{first.text} and {second.text}",
    )


def _effect_says_they(stream: Stream) -> bool:
    """Whether the effect after the condition speaks of the player with
    "they", "them" or "their": the body has read Sandswirl Wanderglyph's
    "they can't attack you" as the spell, so such effects are left unread."""
    words = {t.lower for t in stream.tokens[stream.mark() :]}
    return bool(words & {"they", "them", "their", "they're"})


#: The player events whose event carries the acting player (who drew, or
#: gained or lost life), which "during their turn" asks about. A cast too,
#: by another player ("a player casts their second spell during their
#: turn", The Council of Four), unless the effect says "they": "an opponent
#: casts a spell during their turn, they can't attack you" (Sandswirl
#: Wanderglyph) has a body whose "they" is read as the spell.
_THEIR_TURN_EVENTS = frozenset({EventKind.DREW_CARD, EventKind.LIFE_GAINED, EventKind.LIFE_LOST})


def _names_their_player(trigger: TriggerCondition | None) -> bool:
    """Whether "their" after the event is the event's own player (who drew,
    gained or lost life, or cast): ``_THEIR_TURN_EVENTS``, with the player
    named."""
    return (
        trigger is not None
        and trigger.players is not None
        and not trigger.alternatives
        and bool(trigger.event_kinds)
        and (
            trigger.event_kinds <= _THEIR_TURN_EVENTS
            or (trigger.event_kinds == frozenset({EventKind.CAST_SPELL}) and trigger.players.scope is not PlayerScope.YOU)
        )
    )


def _not_their_turn(stream: Stream, condition: TriggerCondition) -> Condition | None:
    """"Whenever a player casts a spell, if it's not their turn, ..."
    (Glademuse, March of the World Ooze), "whenever an opponent draws their
    first card each turn, if it's not their turn" (Zurzoth): an
    intervening "if" (CR 603.4) on the event's player, not the active
    player (CR 102.1) - NOT EVENT_PLAYERS_TURN. Only after an event whose
    player "their" is (``_names_their_player``), and not before a cast
    trigger's body that says "they" or "them" (``_effect_says_they``)."""
    mark = stream.mark()
    stream.skip_punct(",")
    if not (stream.accept("if") and stream.accept_phrase("it's not their turn") and stream.at(",")):
        stream.reset(mark)
        return None
    stream.skip_punct(",")
    if not _names_their_player(condition) or (
        EventKind.CAST_SPELL in condition.event_kinds and _effect_says_they(stream)
    ):
        stream.reset(mark)
        return None
    theirs = Condition(kind=ConditionKind.EVENT_PLAYERS_TURN, text="their turn")
    return Condition(kind=ConditionKind.NOT, operands=(theirs,), text="it's not their turn")


def _and_trigger_if(condition: TriggerCondition, state: Condition) -> Condition:
    """``state`` added to what the trigger event already requires
    (``trigger_if``): both, asked once, as the event happens (CR 603.2)."""
    if condition.trigger_if.is_always:
        return state
    return Condition(
        kind=ConditionKind.AND,
        operands=(condition.trigger_if, state),
        text=f"{condition.trigger_if.text} and {state.text}",
    )


def _while_monarch(stream: Stream, condition: TriggerCondition) -> TriggerCondition:
    """"Whenever you tap a land for mana while you're the monarch" (Regal
    Behemoth), "... deal combat damage to you while you're the monarch"
    (Tamiyo, Upriser Crowned): whether you're the monarch (CR 724) as the
    event happens, part of the event (CR 603.2) - ``trigger_if``, as
    ``_while_it_has_counters``. Unchanged otherwise."""
    from dataclasses import replace

    if condition.alternatives:
        return condition
    mark = stream.mark()
    if not (stream.accept_phrase("while you're the monarch") and stream.at(",")):
        stream.reset(mark)
        return condition
    monarch = Condition(kind=ConditionKind.IS_MONARCH, text="you're the monarch")
    return replace(condition, trigger_if=_and_trigger_if(condition, monarch))


def _while_it_has_counters(stream: Stream, condition: TriggerCondition) -> TriggerCondition:
    """"Whenever another creature you control enters while this creature has
    a -1/-1 counter on it" (Bristlebane Battler, Reluctant Dounguard,
    Moonshadow), "whenever this creature becomes tapped while it has a -1/-1
    counter on it" (Encumbered Reejerey): the source's counters as the event
    happens, part of the trigger event (CR 603.2) and not asked again -
    ``trigger_if``, as ``_attacks_while``. Not after the source's own
    leaving ("when this dies while ..."), whose counters are gone by then.
    (Moonshadow put into the graveyard with the cards it watches is asked
    of the card it became, with no counters: it doesn't trigger then.)
    Unchanged when the words aren't there or aren't read whole."""
    from dataclasses import replace

    from .clauses import _condition

    if not stream.at("while") or condition.alternatives:
        return condition
    if condition.subject is None or (
        condition.subject.source_only and (condition.uses_last_known_information or condition.event_kinds & {EventKind.LEAVES_BATTLEFIELD, EventKind.DIES})
    ):
        return condition
    mark = stream.mark()
    stream.next()
    it = stream.at("it")
    if not (it or stream.at_phrase("this creature has") or stream.at_phrase("this has")):
        stream.reset(mark)
        return condition
    state = _condition(stream)
    if state is None or state.kind is not ConditionKind.COUNTER_COUNT or state.filter is None or not stream.at(","):
        stream.reset(mark)
        return condition
    if it:
        # "it" is this creature only where the event is its own.
        if not (condition.subject is not None and condition.subject.source_only and state.filter.remembered):
            stream.reset(mark)
            return condition
        state = replace(state, filter=ObjectFilter(source_only=True))
    if _refers_back(state) or not state.filter.source_only:
        stream.reset(mark)
        return condition
    return replace(condition, trigger_if=_and_trigger_if(condition, state))


def _during_tail(stream: Stream, condition: TriggerCondition | None = None) -> Condition | None:
    """"... during your turn", "during each opponent's turn", "during
    combat", "during the declare attackers step" after the event, before
    the comma (Wavebreak Hippocamp, Alela, Misleading Signpost).

    Read as an intervening "if" (CR 603.4), which is re-checked on
    resolution. For these it changes nothing: a step or phase, and so a
    turn, ends only once the stack is empty (CR 500.2), so the ability
    resolves in the same turn, phase and step it triggered in. Nothing else
    after "during" is read: "during their turn" would need the event's
    player, which IS_YOUR_TURN can't ask about: read as EVENT_PLAYERS_TURN,
    and only after a player's own event (``_THEIR_TURN_EVENTS``) whose
    player is named ("an opponent draws their second card during their
    turn", "loses life for the first time during each of their turns")."""
    from ..rules.kernel.enums import Step
    from ..rules.kernel.query import Comparison, NumericConstraint, Value

    mark = stream.mark()
    if not stream.accept("during"):
        return None
    yours = Condition(kind=ConditionKind.IS_YOUR_TURN, text="during your turn")

    def step(comparison, which, text):
        return Condition(
            kind=ConditionKind.IS_STEP,
            constraint=NumericConstraint(comparison, Value.of(int(which))),
            text=text,
        )

    trigger = condition
    if stream.accept_phrase("your turn") or stream.accept_phrase("each of your turns"):
        condition = yours
    elif stream.accept_phrase("each opponent's turn") or stream.accept_phrase("an opponent's turn"):
        condition = Condition(kind=ConditionKind.NOT, operands=(yours,), text="during an opponent's turn")
    elif (
        _names_their_player(trigger)
        and (stream.accept_phrase("their turn") or stream.accept_phrase("each of their turns"))
    ):
        if EventKind.CAST_SPELL in trigger.event_kinds and _effect_says_they(stream):
            stream.reset(mark)
            return None
        condition = Condition(kind=ConditionKind.EVENT_PLAYERS_TURN, text="during their turn")
    elif stream.accept_phrase("your main phase") or stream.accept_phrase("one of your main phases"):
        # CR 505.1: either main phase of your turn (Dovin's Acuity).
        condition = Condition(
            kind=ConditionKind.AND,
            operands=(yours, Condition(kind=ConditionKind.IS_MAIN_PHASE, text="during a main phase")),
            text="during your main phase",
        )
    elif stream.accept("combat"):
        condition = Condition(
            kind=ConditionKind.AND,
            operands=(
                step(Comparison.GE, Step.BEGINNING_OF_COMBAT, "during combat"),
                step(Comparison.LE, Step.END_OF_COMBAT, "during combat"),
            ),
            text="during combat",
        )
    elif stream.accept_phrase("the declare attackers step"):
        condition = step(Comparison.EQ, Step.DECLARE_ATTACKERS, "during the declare attackers step")
    elif stream.accept_phrase("the declare blockers step"):
        condition = step(Comparison.EQ, Step.DECLARE_BLOCKERS, "during the declare blockers step")
    else:
        stream.reset(mark)
        return None
    # "Whenever an opponent casts a spell during your turn and when this
    # creature dies" (Voice of Resurgence): the tail ends the first half.
    following = stream.mark() + 1
    and_when = stream.at("and") and following < len(stream.tokens) and stream.tokens[following].lower in ("when", "whenever")
    if not (stream.at(",") or stream.at("if") or and_when):
        stream.reset(mark)
        return None
    return condition


def parse_delayed_when(stream: Stream) -> TriggerCondition | None:
    """"at the beginning of the next end step", "at the beginning of the next
    turn's upkeep" - when a delayed trigger fires (CR 603.7).

    The same step vocabulary as an ordinary phase trigger, behind the words
    "the next", which is what makes it delayed rather than recurring.
    """
    mark = stream.mark()
    if stream.accept_phrase("at end of combat") or stream.accept_phrase("at the end of combat"):
        # "Sacrifice it at end of combat", "destroy that creature at end of
        # combat" (CR 511.1): the end of combat step, which both engines
        # mark with a STEP_BEGAN event carrying the step.
        from ..rules.kernel.enums import Step

        return TriggerCondition(
            event_kinds=frozenset({EventKind.STEP_BEGAN}),
            steps=frozenset({Step.END_OF_COMBAT}),
            text="at end of combat",
        )
    if not stream.accept_phrase("at the beginning of"):
        stream.reset(mark)
        return None
    # "*Your* next upkeep" is one of yours: the Pacts aren't paid for in the
    # upkeep of the opponent whose turn comes first.
    yours = not (stream.accept_phrase("the next turn's") or stream.accept_phrase("the next"))
    if yours and not stream.accept_phrase("your next"):
        stream.reset(mark)
        return None

    condition = _step_words(stream)
    if condition is None:
        stream.reset(mark)
        return None
    return replace(condition, players=PlayerFilter(PlayerScope.YOU)) if yours else condition


def _step_words(stream: Stream) -> TriggerCondition | None:
    """The step itself, shared with the ordinary phase-trigger reader."""
    from .tokens import Stream as _S  # noqa: F401  (documents the shared shape)

    for phrase, kind in (
        ("upkeep", EventKind.UPKEEP),
        ("draw step", EventKind.DRAW_STEP),
        ("end step", EventKind.END_STEP),
        ("cleanup step", EventKind.CLEANUP),
        ("untap step", EventKind.UNTAP_STEP),
        ("main phase", EventKind.PHASE_BEGAN),
        ("combat", EventKind.PHASE_BEGAN),
    ):
        if stream.accept_phrase(phrase):
            return TriggerCondition(
                event_kinds=frozenset({kind}),
                phases=_PHASES.get(phrase, frozenset()),
                text=f"at the next {phrase}",
            )
    return None


def _step_trigger(stream: Stream) -> TriggerCondition | None:
    """"At the beginning of your upkeep" and friends."""
    mark = stream.mark()
    if stream.accept_phrase("end of combat") or stream.accept_phrase("the end of combat"):
        # The end of combat step (CR 511.1), yours or every one.
        from ..rules.kernel.enums import Step

        yours = stream.accept_phrase("on your turn")
        if not stream.at(","):
            stream.reset(mark)
            return None

        return TriggerCondition(
            event_kinds=frozenset({EventKind.STEP_BEGAN}),
            steps=frozenset({Step.END_OF_COMBAT}),
            players=YOU if yours else None,
            text="at end of combat",
        )
    if not stream.accept_phrase("the beginning of") or stream.at_phrase("each combat this turn"):
        # (The latter is set up by a spell: ``delayed_abilities``.)
        stream.reset(mark)
        return None

    # "At the beginning of the upkeep of enchanted creature's controller"
    # (Unstable Mutation, Cursed Land, Lingering Death): that player's step.
    # Read first: the player reader takes "the upkeep of enchanted
    # creature's controller" for a player of its own.
    look = stream.mark()
    if READ_ENCHANTED_CONTROLLER_STEP and stream.accept("the"):
        for phrase, kind in _STEP_TRIGGERS:
            if kind is EventKind.PHASE_BEGAN or not stream.accept_phrase(phrase):
                continue
            if any(stream.accept_phrase(f"of enchanted {noun}'s controller") for noun in _ENCHANTED_NOUNS):
                return TriggerCondition(
                    event_kinds=frozenset({kind}),
                    players=PlayerFilter(PlayerScope.ENCHANTED_PERMANENT_CONTROLLER),
                    text=f"at the beginning of the {phrase} of enchanted permanent's controller",
                )
            break
    stream.reset(look)

    phases = _each_of_the_main_phases(stream)
    if phases is not None:
        return phases

    # "your upkeep", "each opponent's upkeep", "each end step". The possessive
    # forms are the same player phrases with an apostrophe-s, which the
    # tokenizer keeps attached to the word.
    players = _step_owner(stream)
    owned = players is not None
    if not owned:
        # CR 513.1, 507.1: "at the beginning of the end step" and "at the
        # beginning of combat" name no player, and every turn has one - so
        # the trigger fires on every turn, not only its controller's (Ball
        # Lightning's sacrifice happens on whichever turn it was cast). "The
        # next end step" is a delayed trigger (CR 603.7) that this recurring
        # reader cannot represent, and neither is "your next upkeep"; both
        # are left for ``parse_delayed_when`` or fail honestly.
        stream.accept("the")
    if stream.peek().lower == "next":
        stream.reset(mark)
        return None

    for phrase, kind in _STEP_TRIGGERS:
        if stream.accept_phrase(phrase):
            if not owned:
                # "at the beginning of combat *on your turn*" names the owner
                # after the step. The words are left for the effect grammar,
                # which reads them as its own turn condition; the owner is
                # recorded here as well so the trigger itself is not wider.
                look = stream.mark()
                players = (
                    YOU if stream.accept_phrase("on your turn") else None
                )
                if not (stream.at(",") and stream.peek(1).lower == "if"):
                    # ", if you control your commander, ..." is the trigger's
                    # own (CR 603.4) and has to come next.
                    stream.reset(look)
                if players is None:
                    # "at the beginning of combat on each opponent's turn"
                    # (Avatar of the Resolute-style), "on each player's
                    # turn": the turn's owner, read and consumed here as
                    # "each opponent's upkeep" is.
                    if stream.accept_phrase("on each opponent's turn"):
                        players = PlayerFilter(PlayerScope.EACH_OPPONENT)
                    elif stream.accept_phrase("on each player's turn"):
                        players = PlayerFilter(PlayerScope.EACH_PLAYER)

            return TriggerCondition(
                event_kinds=frozenset({kind}),
                players=players,
                phases=_PHASES.get(phrase, frozenset()),
                text=f"at the beginning of {phrase}",
            )

    stream.reset(mark)
    return None


def _each_of_the_main_phases(stream: Stream) -> TriggerCondition | None:
    """"At the beginning of each of your postcombat main phases" (Neheb, the
    Eternal), "each of your main phases" (Carpet of Flowers), "each of
    enchanted player's postcombat main phases" (CR 505.1a: every main phase
    after a combat phase is a postcombat one, extra ones too)."""
    mark = stream.mark()
    if stream.accept_phrase("each of your"):
        players = YOU
    elif stream.accept_phrase("each of enchanted player's"):
        players = PlayerFilter(PlayerScope.ENCHANTED_PLAYER)
    else:
        return None
    for phrase in ("precombat main phase", "postcombat main phase", "main phase"):
        if stream.accept_phrase(phrase + "s"):
            return TriggerCondition(
                event_kinds=frozenset({EventKind.PHASE_BEGAN}),
                players=players,
                phases=_PHASES[phrase],
                text=f"at the beginning of each of a player's {phrase}s",
            )
    stream.reset(mark)
    return None


#: "the upkeep of enchanted <noun>'s controller".
_ENCHANTED_NOUNS = ("creature", "land", "artifact", "enchantment", "permanent")
#: Off for a re-read when the body names an object ("that creature") that
#: isn't bound to the enchanted permanent.
READ_ENCHANTED_CONTROLLER_STEP = True


#: Whose step it is, including the possessive forms oracle text uses in
#: "at the beginning of each opponent's upkeep".
_STEP_OWNERS: tuple[tuple[str, PlayerScope], ...] = (
    ("each opponent's", PlayerScope.EACH_OPPONENT),
    ("each other player's", PlayerScope.EACH_OPPONENT),
    ("each player's", PlayerScope.EACH_PLAYER),
    ("target opponent's", PlayerScope.TARGET_OPPONENT),
    ("target player's", PlayerScope.TARGET_PLAYER),
    ("enchanted player's", PlayerScope.ENCHANTED_PLAYER),
    ("enchanted opponent's", PlayerScope.ENCHANTED_PLAYER),
    ("the chosen player's", PlayerScope.PLAYER_CHOSEN_ON_ENTERING),
    ("an opponent's", PlayerScope.OPPONENT),
    ("each", PlayerScope.EACH_PLAYER),
    ("your", PlayerScope.YOU),
)


def _step_owner(stream: Stream) -> PlayerFilter | None:
    for phrase, scope in _STEP_OWNERS:
        if stream.accept_phrase(phrase):
            return PlayerFilter(scope)
    return parse_player_filter(stream)[0]


#: What ``_event_subject`` returns for a subject whose quantity the
#: trigger cannot represent ("two or more creatures", "X creatures").
_UNREADABLE = object()


#: CR 702.29c: "when you cycle this card" triggers from whatever zone the
#: card winds up in after it's cycled - the graveyard, or exile, a library or
#: the command zone when something put it there instead.
_CYCLED_TO = frozenset({Zone.GRAVEYARD, Zone.EXILE, Zone.LIBRARY, Zone.COMMAND})


def _cycle_this(players, x_of_cost: bool = False) -> TriggerCondition:
    """"When you cycle this card" (CR 702.29c): this card, discarded to pay
    a cycling cost (CYCLED, CR 702.29f for typecycling), by you. With
    ``x_of_cost``, the effect's X is the X paid for the cycling cost (Shark
    Typhoon's "create an X/X", CR 107.3e: ``x_of_spell``, the event's X)."""
    return TriggerCondition(
        event_kinds=frozenset({EventKind.CYCLED}),
        subject=ObjectFilter(source_only=True),
        players=players,
        functions_in=_CYCLED_TO,
        text="when you cycle this card",
        **({"x_of_spell": True} if x_of_cost else {}),
    )


def _cycle_event(stream: Stream, players) -> TriggerCondition | None:
    """After "cycle(s)": "this card" / "this" (only "you": it's your card,
    CR 702.29c); "a card", "another card" (CYCLED, CR 702.29c, 702.29f);
    "or discard(s) a card / another card" - every discard, cycling one
    included, so the DISCARDED event alone: it triggers once for a cycled
    card (CR 702.29d). "... for the first time each turn" (Valiant
    Rescuer) is the first CYCLED by that player this turn, whenever it was
    (CR 603.2: the engines count each event kind per player per turn).
    Null, with nothing consumed, for anything else ("this card or cycle
    another card while ...")."""
    look = stream.mark()
    if stream.accept_phrase("this card") or stream.accept("this"):
        if players is None or players.scope is not PlayerScope.YOU or not stream.at(","):
            stream.reset(look)
            return None
        return _cycle_this(players, _effect_x_is_spells(stream))
    discards = stream.accept("or") and stream.accept("discard", "discards")
    if not discards:
        stream.reset(look)
    spec, batched = _event_subject(stream)
    ordinal = 0 if discards else _first_time_each_turn(stream)
    if spec is None or spec is _UNREADABLE or batched or not stream.at(","):
        stream.reset(look)
        return None
    # "a card": the card cycled or discarded, wherever it is now.
    if not spec.zones <= {Zone.HAND, Zone.GRAVEYARD} or spec.types_all or spec.types_any or spec.subtypes_any:
        stream.reset(look)
        return None
    from dataclasses import replace

    spec = replace(spec, zones=frozenset())
    return TriggerCondition(
        event_kinds=frozenset({EventKind.DISCARDED if discards else EventKind.CYCLED}),
        subject=spec,
        players=players,
        text="whenever a player cycles or discards a card" if discards else "whenever a player cycles a card",
        **({"ordinal": ordinal} if ordinal else {}),
    )


def _event_subject(stream: Stream):
    """The noun an event is about, and whether it was "one or more".

    CR 603.2c: "whenever *one or more* creatures die" triggers once for all
    the creatures that died at the same time, where "whenever *a* creature
    dies" triggers for each. The quantity is the whole difference, so it is
    recorded (``batched``) and stripped from the filter, which only says what
    kind of object counts. "Two or more creatures attack" is a threshold on
    the batch that nothing here represents, and is refused rather than read
    as "a creature attacks".

    Returns ``(filter, batched)``, ``(None, False)`` when there is no noun,
    or ``(_UNREADABLE, False)`` with the stream rewound.
    """
    from dataclasses import replace

    mark = stream.mark()
    batched = stream.accept_phrase("one or more")
    stream.reset(mark)
    spec = parse_object_filter(stream)
    if spec is None:
        return None, False
    if batched:
        return replace(spec, count=None), True
    count = spec.count
    if count is not None and (
        count.kind is not ValueKind.CONSTANT or count.constant != 1 or spec.up_to
    ):
        stream.reset(mark)
        return _UNREADABLE, False
    return spec, False


def _event_trigger(stream: Stream) -> TriggerCondition | None:
    """"Whenever <something> <does something>"."""
    from .trigger_events import named_event

    named = named_event(stream)
    if named is not None:
        return named
    mark = stream.mark()

    # "this creature enters" / "this permanent dies" - the source itself.
    # The noun varies with the card type and is decoration: after
    # normalization the card's own name is already "this", so anything
    # following it that names a permanent kind refers to the source.
    if stream.accept("this"):
        stream.accept(*_SELF_NOUNS)
        # "Whenever this creature or another creature you control dies" - the
        # source is one of two possible subjects, and reading only the first
        # half left the "or ..." stranded and failed the ability.
        widened = _or_another(stream)
        if widened is not None:
            return (
                _with_alternatives(_subject_event, stream, widened)
                or _reset(stream, mark)
            )
        return (
            _with_alternatives(lambda st, _s: _self_event(st), stream, None)
            or _reset(stream, mark)
        )

    haunted = _haunted_creature_dies(stream)
    if haunted is not None:
        return haunted

    # "one or more +1/+1 counters are put on ..." - the grammatical subject is
    # a pile of counters, which is not a noun phrase the object grammar can
    # read, so it needs its own path before the general one.
    counters = _counter_subject(stream)
    if counters is not None:
        return counters

    subject, batched = _event_subject(stream)
    if subject is _UNREADABLE:
        return None
    if subject is not None:
        condition = _with_alternatives(_subject_event, stream, subject)
        if condition is None:
            return _reset(stream, mark)
        if batched and condition.text in (_PLAYER_OR_TEXT, _DAMAGE_PLAYER_OR_TEXT):
            # "One or more creatures deal combat damage to a player or
            # battle" is one trigger for the batch (CR 603.2c); a batch
            # over two alternative halves isn't checked in either engine.
            return _reset(stream, mark)
        if condition.attacked and not batched and not (
            subject.source_only
            or subject.count is not None
            # "equipped creature", "enchanted creature": one creature.
            or (subject.has_attached is not None and subject.has_attached.source_only)
        ):
            # "Creatures attack you" without "one or more": not read.
            return _reset(stream, mark)
        return _batch(condition, batched)

    players, _ = parse_player_filter(stream)
    if players is not None:
        return _player_event(stream, players) or _reset(stream, mark)

    stream.reset(mark)
    return None


def _haunted_creature_dies(stream: Stream) -> TriggerCondition | None:
    """"When the creature it haunts dies" (CR 702.55c): the haunt card is in
    exile then, haunting that creature (CR 702.55b), so the ability works
    from exile; the creature dying looks back in time (CR 603.10a)."""
    mark = stream.mark()
    if not (
        stream.accept_phrase("the creature it haunts") or stream.accept_phrase("the creature this haunts")
    ) or not stream.accept("dies"):
        stream.reset(mark)
        return None
    from ..rules.kernel.enums import CardType as _CT

    return TriggerCondition(
        event_kinds=frozenset({EventKind.DIES}),
        subject=ObjectFilter(types_all=_CT.CREATURE, haunted_by_source=True),
        uses_last_known_information=True,
        functions_in=frozenset({Zone.EXILE}),
        text="when the creature it haunts dies",
    )


def _first_time_each_turn(stream: Stream) -> int:
    """"for the first time each turn" after a player event (CR 603.2): 1,
    the ordinal the engines count per event kind and player for the turn,
    which is what "you gain life for the first time each turn" asks. Only
    for player events: the count isn't kept per object, so "this creature
    becomes the target ... for the first time each turn" isn't read this
    way. Zero when the words aren't there."""
    if stream.accept_phrase("for the first time each turn"):
        return 1
    # "for the first time during each of their turns" (Valgavoth, Cat
    # Collector): the first this turn, and the turn is theirs - which the
    # "during" tail read next asks; refused without it.
    mark = stream.mark()
    if stream.accept_phrase("for the first time") and (
        stream.at_phrase("during each of their turns") or stream.at_phrase("during each of your turns")
    ):
        return 1
    stream.reset(mark)
    return 0


def _players_together(condition: TriggerCondition | None) -> TriggerCondition | None:
    """"Whenever *one or more opponents* lose life", "... deal combat damage
    to *one or more players*": once for all of them, where "an opponent
    loses life" triggers for each (CR 603.2c). The engines ask ``most``."""
    if condition is None or condition.players is None or condition.players.most != 0:
        return condition
    return _batch(condition, True)


def _batch(condition: TriggerCondition, batched: bool) -> TriggerCondition:
    """Mark a condition as triggering once per batch (CR 603.2c)."""
    if not batched:
        return condition
    from dataclasses import replace

    return replace(condition, batched=True)


def _with_alternatives(reader, stream: Stream, subject):
    """Read one event, then any number of "or <event>" alternatives.

    Disjunction is a general operator, not a fixed list of pairs. There was a
    table of compound events - "enters or attacks", "attacks or blocks" - and
    every phrasing outside it failed: "dies or is put into exile", "enters or
    is put into a graveyard", "attacks or becomes the target of a spell". The
    table can never be complete, because the operator combines freely.

    ``event_kinds`` is already a set, so an alternative costs nothing to
    represent: the trigger simply watches for more than one thing.
    """
    first = reader(stream, subject)
    if first is None:
        return None

    kinds = set(first.event_kinds)
    last_known = first.uses_last_known_information
    others: list = []
    while True:
        mark = stream.mark()
        # A three-way list punctuates: "dies, or is exiled, or leaves your
        # graveyard". Without the comma the second alternative was never
        # reached, and the whole ability failed on the word "or".
        stream.skip_punct(",")
        if not stream.accept("or"):
            stream.reset(mark)
            break
        alternative = reader(stream, subject)
        if alternative is None:
            # "or *a creature card* is put into a graveyard" - the alternative
            # names its own subject, so the reader bound to this one cannot
            # see it. A whole trigger is read instead and kept as a separate
            # alternative.
            stream.skip_punct(",")
            whole = _event_trigger(stream)
            if whole is not None:
                others.append(whole)
                continue
            stream.reset(mark)
            break
        # An alternative about a *different* subject cannot be folded into
        # one set of event kinds - the union would match combinations neither
        # half describes. It is kept whole instead, and the trigger becomes a
        # disjunction of complete conditions.
        #
        # Likewise one whose other constraints differ: "attacks or becomes
        # the target *of a spell*" folded into one set of kinds dropped the
        # spell filter, so the Dragon made Treasure off every ability that
        # targeted it - and a filter on the first half would equally have
        # been applied to the second.
        if not _same_but_events(alternative, first):
            others.append(alternative)
            continue
        kinds |= alternative.event_kinds
        last_known = last_known or alternative.uses_last_known_information

    from dataclasses import replace as _replace

    if kinds != set(first.event_kinds) or last_known:
        first = _replace(
            first,
            event_kinds=frozenset(kinds),
            uses_last_known_information=last_known,
        )
    if not others:
        return first
    zones = first.functions_in
    if any(other.subject is not None and other.subject.haunted_by_source for other in others):
        # "When this creature enters or the creature it haunts dies" (CR
        # 702.55c): one half works on the battlefield, the other from exile.
        # Neither can match in the other's zone - this permanent entering,
        # a creature this card haunts from exile.
        for other in others:
            zones = zones | other.functions_in
    return _replace(first, alternatives=(first, *others), functions_in=zones)


def _same_but_events(one: TriggerCondition, other: TriggerCondition) -> bool:
    """Whether two conditions differ only in what happened, so a single
    condition watching both events says the same as the pair."""
    from dataclasses import replace

    def bare(condition):
        return replace(
            condition,
            event_kinds=frozenset(),
            uses_last_known_information=False,
            text="",
        )

    return bare(one) == bare(other)


def _or_another(stream: Stream) -> ObjectFilter | None:
    """"... or another creature you control" following "this creature".

    The union of "the source" and "another matching permanent" is exactly the
    filter *without* the source exclusion: "this creature or another creature
    you control" means every creature you control. Expressing it that way
    keeps one filter instead of needing a disjunction node the matcher would
    have to learn.
    """
    from dataclasses import replace

    mark = stream.mark()
    if not stream.accept("or"):
        return None
    other = parse_object_filter(stream)
    if other is None or not other.other_than_source:
        stream.reset(mark)
        return None
    return replace(other, other_than_source=False)


def _reset(stream: Stream, mark: int) -> None:
    stream.reset(mark)
    return None


def _self_event(stream: Stream) -> TriggerCondition | None:
    against = _blocks_a_creature(stream, SELF)
    if against is not None:
        return against
    gone = _leaves_to(stream, SELF)
    if gone is not None:
        return gone
    compound = _compound_event(stream)
    if compound is not None:
        return TriggerCondition(
            event_kinds=compound,
            subject=SELF,
            uses_last_known_information=EventKind.DIES in compound,
            text="when this does one of two things",
        )

    if stream.accept_phrase("enters the battlefield") or stream.accept("enters"):
        # "When this land enters *untapped*" - the state is part of the
        # trigger, and the two lands in the format that say it were failing
        # on the word.
        entering, origin = _entry_origin(stream, _entry_state(stream, SELF))
        return TriggerCondition(
            event_kinds=frozenset({EventKind.ENTERS_BATTLEFIELD}),
            subject=entering,
            from_zones=origin,
            text="when this enters",
        )
    # "for the first time each turn" - the ordinal machinery, written the
    # long way round. Extra-combat cards use it to stop the loop being
    # infinite, so reading it as "whenever this attacks" would turn a bounded
    # effect into an unbounded one.
    #
    # The rewind point is *before* the verb: without the ordinal this is an
    # ordinary attack trigger and the general reader below has to see the
    # word, or "attacks or becomes the target of a spell" loses its first
    # alternative.
    before_verb = stream.mark()
    if stream.accept("attacks", "attack"):
        ordinal = 0
        if stream.accept_phrase("for the first time each turn"):
            ordinal = 1
        elif stream.accept_phrase("for the second time each turn"):
            ordinal = 2
        if ordinal:
            return TriggerCondition(
                event_kinds=frozenset({EventKind.ATTACKS}),
                subject=SELF,
                ordinal=ordinal,
                text="when this attacks for the nth time",
            )
    stream.reset(before_verb)

    look = stream.mark()
    if stream.accept("becomes"):
        if stream.accept("level"):
            level = stream.accept_number()
            if level is not None:
                from ..rules.kernel.query import (
                    Comparison,
                    NumericConstraint,
                    Value,
                )

                # CR 716.2a. Which level it became is part of the event (CR
                # 603.2): not asked again once the Class may have left.
                return TriggerCondition(
                    event_kinds=frozenset({EventKind.CLASS_LEVEL_GAINED}),
                    subject=SELF,
                    trigger_if=Condition(
                        kind=ConditionKind.CLASS_LEVEL,
                        constraint=NumericConstraint(
                            Comparison.GE, Value.of(level)
                        ),
                        text=f"level {level} or greater",
                    ),
                    text=f"when this becomes level {level}",
                )
    stream.reset(look)

    if stream.accept("dies"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.DIES}),
            subject=SELF,
            uses_last_known_information=True,
            text="when this dies",
        )
    unblocked = _attacks_unblocked(stream, SELF) or _attacks_alone(stream, SELF)
    if unblocked is not None:
        return unblocked
    if stream.accept_phrase("attacks while saddled"):
        # CR 702.171b: saddled as it attacks; part of the event (CR 603.2),
        # so a Mount that has left doesn't undo it.
        from ..rules.kernel.query import ConditionKind as _CK

        return TriggerCondition(
            event_kinds=frozenset({EventKind.ATTACKS}),
            subject=SELF,
            trigger_if=Condition(kind=_CK.IS_SADDLED, text="it's saddled"),
            text="when this attacks while saddled",
        )
    attacks_while = _attacks_while(stream, SELF)
    if attacks_while is not None:
        return attacks_while
    if stream.accept("attacks"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.ATTACKS}),
            subject=SELF,
            attacked=_attacked(stream, SELF),
            text="when this attacks",
        )
    if stream.accept("blocks", "block"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.BLOCKS}),
            subject=SELF,
            text="when this blocks",
        )
    if (
        stream.accept_phrase("leaves the battlefield")
        or stream.accept_phrase("leave the battlefield")
    ):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.LEAVES_BATTLEFIELD}),
            subject=SELF,
            uses_last_known_information=True,
            text="when this leaves the battlefield",
        )
    if stream.accept_phrase("becomes tapped"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.TAPPED}),
            subject=SELF,
            text="when this becomes tapped",
        )
    if stream.accept_phrase("is turned face up"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.TURNED_FACE_UP}),
            subject=SELF,
            text="when this is turned face up",
        )
    either = _combat_damage_to_player_or(stream, SELF)
    if either is not None:
        return either
    if (
        stream.accept_phrase("deals combat damage to a player")
        or stream.accept_phrase("deal combat damage to a player")
    ):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.COMBAT_DAMAGE_DEALT}),
            source=SELF,
            to_player=True,
            text="when this deals combat damage to a player",
        )
    combat = _combat_damage_to_players(stream, SELF) or _combat_damage_to_permanents(stream, SELF)
    if combat is not None:
        return combat
    if stream.accept_phrase("deals damage"):
        # "deals damage to a player", "deals damage to an opponent", or with
        # nothing after it at all. The recipient narrows the trigger, so it is
        # read if it is there and left general if it is not.
        return _deals_damage(stream, SELF, "when this deals damage")
    # Only when nothing follows: "... a spell or ability *an opponent
    # controls*" and "becomes blocked *by a creature*" narrow the event, and
    # the shared table below reads those tails.
    look = stream.mark()
    if (
        stream.accept_phrase("becomes the target of a spell or ability")
        and stream.peek().kind is TokenKind.PUNCT
    ):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.TARGETED}),
            subject=SELF,
            text="when this becomes the target of a spell or ability",
        )
    stream.reset(look)
    by_blocker = _becomes_blocked_by_a_creature(stream, SELF)
    if by_blocker is not None:
        return by_blocker
    if (
        stream.accept_phrase("becomes blocked")
        and stream.peek().kind is TokenKind.PUNCT
    ):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.BECOMES_BLOCKED}),
            subject=SELF,
            text="when this becomes blocked",
        )
    stream.reset(look)
    if stream.accept_phrase("attacks or blocks"):
        # Two events in one trigger, which the engine handles natively -
        # ``event_kinds`` is a set precisely so an "or" costs nothing.
        return TriggerCondition(
            event_kinds=frozenset({EventKind.ATTACKS, EventKind.BLOCKS}),
            subject=SELF,
            text="when this attacks or blocks",
        )
    if stream.accept_phrase("becomes untapped"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.UNTAPPED}),
            subject=SELF,
            text="when this becomes untapped",
        )
    if stream.accept_phrase("becomes monstrous"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.BECAME_MONSTROUS}),
            subject=SELF,
            text="when this becomes monstrous",
        )
    if stream.accept_phrase("becomes renowned"):
        # CR 702.112b: its own event, not the renown counters.
        return TriggerCondition(
            event_kinds=frozenset({EventKind.BECAME_RENOWNED}),
            subject=SELF,
            text="when this becomes renowned",
        )
    if stream.accept_phrase("transforms into this"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.TRANSFORMED}),
            subject=SELF,
            text="when this transforms",
        )

    # "When this card is put into your graveyard from your library" - the
    # same reader as for any other subject, so the owner and origin are kept.
    into_graveyard = _put_into_graveyard(stream, SELF)
    if into_graveyard is not None:
        return into_graveyard

    # The same table the general-subject path uses. Kept shared rather than
    # duplicated: "is dealt damage" means the same thing whether the subject
    # is this permanent or any other, and two copies drift.
    attached = _becomes_attached_to(stream, SELF)
    if attached is not None:
        return attached

    simple = _simple_event(stream)
    if simple is not None:
        kinds, last_known, acting = simple
        ordinal = 0
        if (
            kinds == frozenset({EventKind.TARGETED})
            and (acting is None or acting == ObjectFilter(zones=frozenset({Zone.STACK}), controller=ControllerRelation.YOU))
            and stream.accept_phrase("for the first time each turn")
        ):
            # "becomes the target of a spell or ability [you control] for the
            # first time each turn" (CR 603.2): the first such targeting of
            # this object this turn, the engines counting per object - by
            # your spells and abilities with "you control", else anyone's.
            ordinal = 1
        return TriggerCondition(
            event_kinds=kinds,
            subject=SELF,
            source=acting,
            ordinal=ordinal,
            uses_last_known_information=last_known,
            text="when this has something happen to it",
        )
    return None


#: Events written as one phrase covering two triggers. They have to be tried
#: before the single-verb forms, or "enters" consumes the first half of
#: "enters or attacks" and strands the rest - which fails an ability the
#: grammar otherwise understands completely.
_COMPOUND_EVENTS: tuple[tuple[str, tuple[EventKind, ...]], ...] = (
    ("enters or attacks", (EventKind.ENTERS_BATTLEFIELD, EventKind.ATTACKS)),
    ("enters or dies", (EventKind.ENTERS_BATTLEFIELD, EventKind.DIES)),
    ("attacks or blocks", (EventKind.ATTACKS, EventKind.BLOCKS)),
    ("blocks or becomes blocked", (EventKind.BLOCKS, EventKind.BECOMES_BLOCKED)),
    ("attacks or becomes blocked", (EventKind.ATTACKS, EventKind.BECOMES_BLOCKED)),
)


#: Leaving the battlefield for some zones only (CR 603.6c: a leaves-the-
#: battlefield ability, so it looks back in time, CR 603.10a). Read as the
#: LEAVES_BATTLEFIELD event with the zones it went to: "dies" is going to
#: a graveyard from the battlefield (CR 700.4); "without dying" is going
#: anywhere else - a hand, a library, exile, the command zone.
_ELSEWHERE = frozenset({Zone.LIBRARY, Zone.HAND, Zone.STACK, Zone.EXILE, Zone.COMMAND})
_LEAVES_TO: tuple[tuple[str, frozenset], ...] = (
    (
        "is put into a graveyard from the battlefield or is put into exile from the battlefield",
        frozenset({Zone.GRAVEYARD, Zone.EXILE}),
    ),
    ("dies or is put into exile from the battlefield", frozenset({Zone.GRAVEYARD, Zone.EXILE})),
    ("is put into exile from the battlefield", frozenset({Zone.EXILE})),
    ("is exiled from the battlefield", frozenset({Zone.EXILE})),
    ("leaves the battlefield without dying", _ELSEWHERE),
    ("leave the battlefield without dying", _ELSEWHERE),
)


def _leaves_to(stream: Stream, subject: ObjectFilter) -> TriggerCondition | None:
    """"When this dies or is put into exile from the battlefield" (the
    God-Eternals), "whenever a creature is exiled from the battlefield"
    (Soulherder), "whenever one or more other creatures you control leave
    the battlefield without dying" (Dour Port-Mage)."""
    for phrase, zones in _LEAVES_TO:
        if stream.accept_phrase(phrase):
            return TriggerCondition(
                event_kinds=frozenset({EventKind.LEAVES_BATTLEFIELD}),
                subject=subject,
                to_zones=zones,
                uses_last_known_information=True,
                text="whenever something leaves the battlefield for " + "/".join(sorted(z.name.lower() for z in zones)),
            )
    return None


def _becomes_attached_to(stream: Stream, subject: ObjectFilter) -> TriggerCondition | None:
    """"Whenever an Aura becomes attached to this creature" (Brood Keeper),
    "whenever this Equipment becomes attached to a creature" (CR 701.3): the
    ATTACHED event is about the Aura or Equipment and carries what it was
    attached to as its source, which "that creature" in the effect names."""
    mark = stream.mark()
    if not stream.accept_phrase("becomes attached to"):
        return None
    if stream.accept("this"):
        stream.accept(*_SELF_NOUNS)
        host = SELF
    else:
        host = parse_object_filter(stream)
        # "with mana value less than or equal to *that Aura's* mana value"
        # (Eriette): a bound on the event's other object, which matching
        # the host can't see.
        if host is None or host.source_only or "remembered=True" in repr(host):
            stream.reset(mark)
            return None
        count = host.count
        if count is not None and (count.kind is not ValueKind.CONSTANT or count.constant != 1 or host.up_to):
            stream.reset(mark)
            return None
        from dataclasses import replace

        host = replace(host, count=None)
    if not stream.at(","):
        stream.reset(mark)
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.ATTACHED}),
        subject=subject,
        source=host,
        text="whenever something becomes attached to something",
    )


def _transforms_into(stream: Stream, subject: ObjectFilter) -> TriggerCondition | None:
    """"Whenever a permanent you control transforms into a Phyrexian"
    (Norn's Inquisitor): the TRANSFORMED event, about a permanent that is
    what the words say once it has transformed (CR 701.27), which is when
    the event is announced. Only a bare "permanent [you control]" subject,
    whose constraints the new face's filter can carry whole."""
    from dataclasses import replace

    mark = stream.mark()
    if not stream.accept_phrase("transforms into"):
        return None
    if replace(subject, count=None) != ObjectFilter(zones=subject.zones, controller=subject.controller):
        stream.reset(mark)
        return None
    into = parse_object_filter(stream)
    if (
        into is None
        or into.source_only
        or into.controller is not ControllerRelation.ANY
        or not stream.at(",")
    ):
        stream.reset(mark)
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.TRANSFORMED}),
        subject=replace(into, count=None, controller=subject.controller),
        text="whenever something transforms into something",
    )


def _compound_event(stream: Stream) -> frozenset[EventKind] | None:
    for phrase, kinds in _COMPOUND_EVENTS:
        if stream.accept_phrase(phrase):
            return frozenset(kinds)
    return None


def _subject_event(stream: Stream, subject: ObjectFilter) -> TriggerCondition | None:
    """"Whenever a creature you control dies" and its family."""
    against = _blocks_a_creature(stream, subject)
    if against is not None:
        return against
    gone = _leaves_to(stream, subject)
    if gone is not None:
        return gone
    compound = _compound_event(stream)
    if compound is not None:
        return TriggerCondition(
            event_kinds=compound,
            subject=subject,
            uses_last_known_information=EventKind.DIES in compound,
            text="whenever something does one of two things",
        )

    if stream.accept_phrase("enters the battlefield") or stream.accept(
        "enters", "entered", "enter"
    ):
        if (
            stream.accept_phrase("under your control")
            and subject.controller is ControllerRelation.ANY
        ):
            # "Whenever another creature enters under your control" (older
            # wording of "another creature you control enters").
            from dataclasses import replace as _r

            subject = _r(subject, controller=ControllerRelation.YOU)
        elif stream.at_phrase("under an opponent's control") or stream.at_phrase("under your control"):
            return None
        subject, origin = _entry_origin(stream, _entry_state(stream, subject))
        return TriggerCondition(
            event_kinds=frozenset({EventKind.ENTERS_BATTLEFIELD}),
            subject=subject,
            from_zones=origin,
            text="whenever something enters",
        )
    if stream.accept("dies", "die"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.DIES}),
            subject=subject,
            uses_last_known_information=True,
            text="whenever something dies",
        )
    unblocked = _attacks_unblocked(stream, subject) or _attacks_alone(stream, subject)
    if unblocked is not None:
        return unblocked
    most_life = _equipped_attacks_the_most_life(stream, subject)
    if most_life is not None:
        return most_life
    if stream.accept("attacks", "attack"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.ATTACKS}),
            subject=subject,
            attacked=_attacked(stream, subject),
            text="whenever something attacks",
        )
    for_mana = _tapped_for_mana(stream, subject)
    if for_mana is not None:
        return for_mana

    into_graveyard = _put_into_graveyard(stream, subject)
    if into_graveyard is not None:
        return into_graveyard
    if (
        stream.accept_phrase("leaves the battlefield")
        or stream.accept_phrase("leave the battlefield")
    ):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.LEAVES_BATTLEFIELD}),
            subject=subject,
            uses_last_known_information=True,
            text="whenever something leaves the battlefield",
        )
    if stream.accept_phrase("is cast") or stream.accept("cast"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.CAST_SPELL}),
            subject=subject,
            functions_in=frozenset({Zone.BATTLEFIELD, Zone.STACK}),
            text="whenever something is cast",
        )
    if stream.accept("blocks", "block"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.BLOCKS}),
            subject=subject,
            text="whenever something blocks",
        )
    if stream.accept_phrase("becomes tapped"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.TAPPED}),
            subject=subject,
            text="whenever something becomes tapped",
        )
    either = _combat_damage_to_player_or(stream, subject)
    if either is not None:
        return either
    if (
        stream.accept_phrase("deals combat damage to a player")
        or stream.accept_phrase("deal combat damage to a player")
    ):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.COMBAT_DAMAGE_DEALT}),
            source=subject,
            to_player=True,
            text="whenever something deals combat damage to a player",
        )
    combat = _combat_damage_to_players(stream, subject) or _combat_damage_to_permanents(stream, subject)
    if combat is not None:
        return combat
    if stream.accept_phrase("deals damage"):
        return _deals_damage(stream, subject, "whenever something deals damage")
    by_blocker = _becomes_blocked_by_a_creature(stream, subject)
    if by_blocker is not None:
        return by_blocker

    from .trigger_events import cards_put_somewhere

    zoned = _leaves_zone(stream, subject) or cards_put_somewhere(stream, subject)
    if zoned is not None:
        return zoned

    counters = _counters_placed(stream, subject)
    if counters is not None:
        return counters

    attached = _becomes_attached_to(stream, subject)
    if attached is not None:
        return attached
    into = _transforms_into(stream, subject)
    if into is not None:
        return into

    simple = _simple_event(stream)
    if simple is not None:
        kinds, last_known, acting = simple
        return TriggerCondition(
            event_kinds=kinds,
            subject=subject,
            source=acting,
            uses_last_known_information=last_known,
            text="whenever something happens to it",
        )
    return None


def _entry_state(stream: Stream, subject):
    """"When this land enters *untapped*" - a state the entry has to satisfy.

    CR 603.4 makes this an intervening-if in all but spelling: the trigger
    fires only if the permanent entered in that state. Expressed as a
    constraint on the subject, which the matcher can already test.
    """
    from dataclasses import replace

    if stream.accept("untapped"):
        return replace(subject, tapped=False) if subject is not None else None
    if stream.accept("tapped"):
        return replace(subject, tapped=True) if subject is not None else None
    return subject


def _tapped_for_mana(stream: Stream, subject):
    """"is tapped for mana", "you tap a permanent for {C}".

    Both are the same event (CR 106.12a): a mana ability with {T} in its
    cost resolved and produced mana. The mana-doubling lands and every "adds
    an additional" enchantment in the format depend on it.
    """
    mark = stream.mark()
    if not (
        stream.accept_phrase("is tapped for mana")
        or stream.accept_phrase("are tapped for mana")
    ):
        stream.reset(mark)
        return None
    # "For mana of the chosen color" triggers only on that mana (CR 106.12a);
    # "for {C}" and the rest aren't read.
    if stream.accept_phrase("of the chosen color"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.TAPPED_FOR_MANA}),
            subject=subject,
            mana_of_chosen_color=True,
            text="whenever something is tapped for mana of the chosen color",
        )
    if stream.at("of"):
        stream.reset(mark)
        return None

    return TriggerCondition(
        event_kinds=frozenset({EventKind.TAPPED_FOR_MANA}),
        subject=subject,
        text="whenever something is tapped for mana",
    )


def _put_into_graveyard(stream: Stream, subject: ObjectFilter):
    """"is put into your graveyard from your library" and its family.

    Whose graveyard and where from both narrow the event, and both are kept:
    "another creature is put into *your* graveyard from the battlefield" is
    about creatures you own (a card goes to its owner's graveyard, CR 400.3),
    and "from your library" is a mill, not a discard. "From the battlefield"
    is a different event - that is what dying is (CR 603.6c).
    """
    from dataclasses import replace

    mark = stream.mark()
    if not (stream.accept("is", "are") and stream.accept_phrase("put into")):
        stream.reset(mark)
        return None
    # "... are put into graveyards from anywhere": whosever (Dennick, Pious Apparition).
    owner = ControllerRelation.ANY if stream.at("graveyards") else _graveyard_owner(stream)
    if owner is None or not stream.accept("graveyard", "graveyards"):
        stream.reset(mark)
        return None

    kind = EventKind.PUT_INTO_GRAVEYARD
    origins: frozenset = frozenset()
    if stream.accept_phrase("from the battlefield"):
        kind = EventKind.DIES
    else:
        origin = _graveyard_origin(stream)
        if origin is None:
            stream.reset(mark)
            return None
        origins, origin_owner = origin
        if origin_owner is not ControllerRelation.ANY:
            # "from your library": a card in your library is yours (CR 400.3).
            if owner not in (ControllerRelation.ANY, origin_owner):
                stream.reset(mark)
                return None
            owner = origin_owner
    if owner is not ControllerRelation.ANY:
        if subject.owner not in (ControllerRelation.ANY, owner):
            stream.reset(mark)
            return None
        subject = replace(subject, owner=owner)
    # "... from anywhere for the first time each turn" (Crawling Sensation): one of those, whenever this arrived.
    first = kind is EventKind.PUT_INTO_GRAVEYARD and not origins and stream.accept_phrase("for the first time each turn")
    return TriggerCondition(
        event_kinds=frozenset({kind}),
        subject=subject,
        from_zones=origins,
        ordinal=1 if first else 0,
        uses_last_known_information=True,
        text="whenever something is put into a graveyard",
    )


def _graveyard_owner(stream: Stream) -> ControllerRelation | None:
    """Whose graveyard: "a", "your", "an opponent's", "a player's", "their".

    "Their graveyard" and "its owner's graveyard" are the owner's, which is
    where every card goes anyway (CR 400.3), so they narrow nothing. Returns
    None, with nothing consumed, for anything else.
    """
    mark = stream.mark()
    if stream.accept("your"):
        return ControllerRelation.YOU
    if stream.accept_phrase("an opponent's"):
        return ControllerRelation.OPPONENT
    if (
        stream.accept_phrase("a player's")
        or stream.accept_phrase("its owner's")
        or stream.accept("a", "their")
    ):
        return ControllerRelation.ANY
    stream.reset(mark)
    return None


def _graveyard_origin(stream: Stream):
    """"from anywhere", "from your library", "from your hand or library".

    Returns ``(zones, owner)``: the zones the card may have come from (empty
    for anywhere) and whose they were ("your library" is the owner's,
    CR 400.3). No origin at all is anywhere. None, with the stream rewound,
    for an origin that cannot be read.
    """
    from .nouns import ZONE_WORDS

    mark = stream.mark()
    if not stream.accept("from"):
        return frozenset(), ControllerRelation.ANY
    if stream.accept_phrase("anywhere other than the battlefield"):
        return frozenset(z for z in Zone if z is not Zone.BATTLEFIELD), (
            ControllerRelation.ANY
        )
    if stream.accept("anywhere"):
        return frozenset(), ControllerRelation.ANY
    owner = ControllerRelation.ANY
    if stream.accept("your"):
        owner = ControllerRelation.YOU
    else:
        # "a library", "their library": the card's owner's, as always.
        stream.accept("a", "their")
    zones = set()
    while True:
        token = stream.peek()
        zone = ZONE_WORDS.get(token.lower)
        if zone is None or zone in (Zone.BATTLEFIELD, Zone.STACK, Zone.COMMAND):
            stream.reset(mark)
            return None
        stream.next()
        zones.add(zone)
        if not stream.accept("or"):
            break
    return frozenset(zones), owner


def _counter_subject(stream: Stream):
    """"Whenever one or more +1/+1 counters are put on <something>"."""
    from .tokens import TokenKind

    from dataclasses import replace

    mark = stream.mark()
    # "a +1/+1 counter is put on" and "one or more +1/+1 counters are put
    # on" are different triggers (CR 603.2c): the first fires once for each
    # counter, the second once for the placement. Any other count ("two
    # counters", "the twelfth counter", CR 122.7) is neither and is left
    # unread rather than widened to one of them.
    token = stream.peek()
    nth = _nth_counter(stream)
    if nth is not None:
        return nth
    if stream.accept_phrase("one or more"):
        each_counter = False
    elif token.kind is TokenKind.NUMBER and token.lower in ("a", "an"):
        stream.next()
        each_counter = True
    else:
        stream.reset(mark)
        return None

    # The kind is kept: "+1/+1 counters are put on" does not fire for a
    # -1/-1 counter. Only "one or more counters", naming no kind, is any.
    kind = ""
    token = stream.peek()
    if token.kind is TokenKind.PT:
        stream.next()
        kind = token.text
    elif token.kind is TokenKind.WORD and stream.peek(1).lower in (
        "counter",
        "counters",
    ):
        stream.next()
        kind = token.lower
    elif not (not each_counter and token.lower == "counters"):
        stream.reset(mark)
        return None

    if not stream.accept("counter", "counters"):
        stream.reset(mark)
        return None

    result = _counters_placed(stream, SELF)
    if result is None:
        stream.reset(mark)
        return None
    return replace(result, counter_kind=kind, each_counter=each_counter)


_NTH = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh", "twelfth", "thirteenth")


def _nth_counter(stream: Stream) -> TriggerCondition | None:
    """"When the twelfth hour counter is put on this artifact" (CR 122.7):
    it had fewer before and has as many now."""
    mark = stream.mark()
    if stream.accept("the") and stream.peek().lower in _NTH:
        number = _NTH.index(stream.next().lower) + 1
        kind = stream.next().text
        if stream.accept_phrase("counter is put on this"):
            stream.accept(*_SELF_NOUNS)
            return TriggerCondition(
                event_kinds=frozenset({EventKind.COUNTER_ADDED}),
                subject=SELF,
                counter_kind=kind,
                chapter=number,
                text="when the nth counter is put on this",
            )
    stream.reset(mark)
    return None


def _leaves_zone(stream: Stream, subject: ObjectFilter):
    """"... leave your graveyard", "... enters your graveyard from anywhere".

    The battlefield forms are handled above with their own event kinds; this
    is the general zone change, which is what "one or more cards leave your
    graveyard" is asking about.
    """
    from dataclasses import replace

    mark = stream.mark()
    if not stream.accept("leave", "leaves"):
        stream.reset(mark)
        return None

    from .nouns import ZONE_WORDS

    # Whose zone: "leave *your* graveyard" is about your cards, and dropping
    # the word fired Tormod on every card an opponent flashed back.
    owner = ControllerRelation.ANY
    if stream.accept("your"):
        owner = ControllerRelation.YOU
    elif stream.accept_phrase("an opponent's"):
        owner = ControllerRelation.OPPONENT
    else:
        stream.accept("a", "an", "the")
    token = stream.peek()
    zone = ZONE_WORDS.get(token.lower)
    if zone is None or subject.owner not in (ControllerRelation.ANY, owner):
        stream.reset(mark)
        return None
    stream.next()
    if owner is not ControllerRelation.ANY:
        subject = replace(subject, owner=owner)

    # The subject is a card *in that zone* right up until it leaves, so the
    # filter has to say so - a graveyard filter tested against the battlefield
    # matches nothing and the trigger never fires.
    return TriggerCondition(
        event_kinds=frozenset({EventKind.ZONE_CHANGE}),
        subject=replace(subject, zones=frozenset({zone})),
        functions_in=frozenset({Zone.BATTLEFIELD}),
        uses_last_known_information=True,
        text="whenever something leaves a zone",
    )


def _counters_placed(stream: Stream, subject: ObjectFilter):
    """"Whenever one or more +1/+1 counters are put on this creature"."""
    mark = stream.mark()
    if not (
        stream.accept_phrase("are put on")
        or stream.accept_phrase("is put on")
        or stream.accept_phrase("are placed on")
    ):
        stream.reset(mark)
        return None

    target, batched = _event_subject(stream)
    if target is None or target is _UNREADABLE:
        stream.reset(mark)
        return None
    # The *subject* of the sentence is the counters; the trigger is about the
    # permanent they land on, which is what the engine's event carries.
    # "Put on *a* creature you control" triggers for each creature that got
    # some; "on *one or more* Humans" once for all of them (CR 603.2c).
    return TriggerCondition(
        event_kinds=frozenset({EventKind.COUNTER_ADDED}),
        subject=target,
        batched=batched,
        text="whenever counters are put on something",
    )


#: Event phrasings that name the affected object rather than the actor. Every
#: one of these EventKinds is already emitted by the engine - the grammar
#: simply had no way to ask for them, which is why more than a thousand
#: abilities beginning "Whenever" gave up on their very first clause.
#:
#: Each entry is (phrase, event kinds, uses-last-known-information).
_SIMPLE_EVENTS: tuple[tuple[str, tuple[EventKind, ...], bool], ...] = (
    ("is dealt damage", (EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT), False),
    ("are dealt damage", (EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT), False),
    ("becomes the target", (EventKind.TARGETED,), False),
    ("become the target", (EventKind.TARGETED,), False),
    ("is targeted", (EventKind.TARGETED,), False),
    ("becomes blocked", (EventKind.BECOMES_BLOCKED,), False),
    ("becomes untapped", (EventKind.UNTAPPED,), False),
    ("become tapped", (EventKind.TAPPED,), False),
    ("explores", (EventKind.EXPLORED,), False),
    ("connives", (EventKind.CONNIVED,), False),
    ("become untapped", (EventKind.UNTAPPED,), False),
    ("becomes attached", (EventKind.ATTACHED,), False),
    ("is turned face up", (EventKind.TURNED_FACE_UP,), False),
    ("is turned face down", (EventKind.TURNED_FACE_DOWN,), False),
    ("is put into a graveyard from the battlefield", (EventKind.DIES,), True),
    ("is put into a graveyard from anywhere", (EventKind.PUT_INTO_GRAVEYARD,), True),
    ("is put into a graveyard", (EventKind.PUT_INTO_GRAVEYARD,), True),
    ("are put into a graveyard", (EventKind.PUT_INTO_GRAVEYARD,), True),
    ("is put into exile", (EventKind.EXILED,), True),
    ("is put onto the battlefield", (EventKind.ENTERS_BATTLEFIELD,), False),
    ("is sacrificed", (EventKind.SACRIFICED,), True),
    ("is destroyed", (EventKind.DESTROYED,), True),
    ("is exiled", (EventKind.EXILED,), True),
    ("is countered", (EventKind.COUNTERED,), False),
    ("is transformed", (EventKind.TRANSFORMED,), False),
    ("transforms", (EventKind.TRANSFORMED,), False),
    ("phases out", (EventKind.PHASED_OUT,), False),
    ("phases in", (EventKind.PHASED_IN,), False),
    ("is returned to its owner's hand", (EventKind.RETURNED_TO_HAND,), True),
    ("becomes monstrous", (EventKind.BECAME_MONSTROUS,), False),
    ("becomes renowned", (EventKind.BECAME_RENOWNED,), False),
    ("untaps", (EventKind.UNTAPPED,), False),
    ("taps", (EventKind.TAPPED,), False),
    ("attacks or blocks", (EventKind.ATTACKS, EventKind.BLOCKS), False),
    # "Whenever this creature attacks and isn't blocked" (CR 509.1h): once,
    # at the declare blockers step, for an attacker no creature blocked -
    # the ATTACKS_UNBLOCKED event both engines emit then.
    ("attacks and isn't blocked", (EventKind.ATTACKS_UNBLOCKED,), False),
    ("attack and aren't blocked", (EventKind.ATTACKS_UNBLOCKED,), False),
    ("blocks or becomes blocked", (EventKind.BLOCKS, EventKind.BECOMES_BLOCKED), False),
    ("enters or attacks", (EventKind.ENTERS_BATTLEFIELD, EventKind.ATTACKS), False),
    ("enters or dies", (EventKind.ENTERS_BATTLEFIELD, EventKind.DIES), True),
    ("attacks or dies", (EventKind.ATTACKS, EventKind.DIES), True),
)


def _attacks_unblocked(stream: Stream, subject) -> TriggerCondition | None:
    """"attacks and isn't blocked" (CR 509.1h): the ATTACKS_UNBLOCKED event
    both engines emit at the declare blockers step for an unblocked attacker."""
    if stream.accept_phrase("attacks and isn't blocked") or stream.accept_phrase("attack and aren't blocked"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.ATTACKS_UNBLOCKED}),
            subject=subject,
            text="whenever something attacks and isn't blocked",
        )
    return None


def _attacks_alone(stream: Stream, subject) -> TriggerCondition | None:
    """"attacks alone" (CR 506.5): the only creature declared as an attacker.
    All attackers are declared at once (CR 508.1a), so as the attack trigger
    triggers the attacking creatures are all of them: exactly one. Part of
    the event (CR 603.2), so not asked again on resolution, when a token may
    have entered attacking or the attacker may be gone. "Attacks a player
    alone" (Yuriko, Blade of the Mighty; Jiang Yanggu) is that, attacking a
    player (``attacked`` 6) rather than a planeswalker or battle."""
    attacked = 0
    if stream.accept_phrase("attacks a player alone"):
        attacked = 6
    elif not stream.accept_phrase("attacks alone"):
        return None
    from ..rules.kernel.query import Condition, ConditionKind, NumericConstraint, ObjectFilter
    from ..rules.kernel.enums import CardType

    return TriggerCondition(
        event_kinds=frozenset({EventKind.ATTACKS}),
        subject=subject,
        trigger_if=Condition(
            kind=ConditionKind.OBJECT_COUNT,
            filter=ObjectFilter(types_all=CardType.CREATURE, attacking=True),
            constraint=NumericConstraint.exactly(1),
            text="it attacks alone",
        ),
        attacked=attacked,
        text="whenever something attacks alone",
    )


def _simple_event(stream: Stream):
    """One of the phrasings in ``_SIMPLE_EVENTS``, longest first.

    Longest first because "attacks or blocks" and "attacks" both start the
    same way, and matching the short one would leave "or blocks" stranded and
    fail the whole ability.

    Returns ``(kinds, last_known, source)``: ``source`` is what acted, from
    an "of"/"by" tail - "becomes the target *of a spell*", "is dealt damage
    *by a source you control*" - or None.
    """
    for phrase, kinds, last_known in sorted(
        _SIMPLE_EVENTS, key=lambda entry: -len(entry[0])
    ):
        mark = stream.mark()
        if not stream.accept_phrase(phrase):
            continue
        tail = _TAILS.get(phrase)
        if tail is None or not stream.at(tail):
            # Any other "of"/"by" is left where it is, and fails the ability
            # rather than being read as nothing.
            return frozenset(kinds), last_known, None
        stream.next()
        acting = _acting_source(stream, spells=tail == "of")
        if acting is None:
            stream.reset(mark)
            return None
        if acting is _ANY_SOURCE:
            acting = None
        return frozenset(kinds), last_known, acting
    return None


#: The events whose "of"/"by" tail names what acted, and which word it is.
#: The engine puts that actor in the event's ``source``: the spell or ability
#: that targeted (CR 115.1), the source of the damage (CR 120.1).
#:
#: Not "becomes blocked by a creature": that is once per blocker (CR 509.3d),
#: a different event from becoming blocked (CR 509.3c), and its "that
#: creature" is the blocker rather than the object the event is about, which
#: the effect's pronouns cannot yet say - so it stays unread.
_TAILS = {
    "becomes the target": "of",
    "become the target": "of",
    "is dealt damage": "by",
    "are dealt damage": "by",
}

#: What ``_acting_source`` returns for "a spell or ability" with no owner:
#: every targeting object, so no constraint at all.
_ANY_SOURCE = object()


def _acting_source(stream: Stream, spells: bool):
    """The actor after "of"/"by": exactly one of something (CR 603.2c - a
    count would be a threshold nothing here records).

    With ``spells`` (a targeting tail) the actor is on the stack: "a spell or
    ability [you control]" is any of them, "an ability" only abilities and
    "a spell" only spells - a spell is not an ability (CR 113.1), and reading
    "the target of a spell" as either made those cards fire on activated
    abilities too. Returns None, rewound, for anything unread.
    """
    from dataclasses import replace

    from .nouns import _ownership

    mark = stream.mark()
    on_stack = ObjectFilter(zones=frozenset({Zone.STACK}))
    if spells:
        stream.accept("a", "an")
        if stream.accept_phrase("spell or ability"):
            spec = _ownership(stream, on_stack)
            return _ANY_SOURCE if spec == on_stack else spec
        if stream.accept("ability"):
            return _ownership(stream, replace(on_stack, is_ability=True))
        stream.reset(mark)

    # "a"/"an" and nothing else: "by one or more black creatures" and "by
    # two or more creatures" (CR 509.3e) are counts the filter does not keep.
    if not stream.at("a", "an"):
        return None
    spec = parse_object_filter(stream)
    count = spec.count if spec is not None else None
    if (
        spec is None
        or spec.up_to
        or count is None
        or count.kind is not ValueKind.CONSTANT
        or count.constant != 1
    ):
        stream.reset(mark)
        return None
    words = {token.lower for token in stream.tokens[mark : stream.pos]}
    if spells:
        if not words & {"spell", "spells"} or words & {"ability", "abilities"}:
            stream.reset(mark)
            return None
        return replace(spec, is_ability=False)
    if "source" in words:
        # A source of damage may be a spell on the stack, a card, or a
        # permanent (CR 120.1): "a source you control" names no zone.
        return replace(spec, zones=frozenset())
    return spec


#: "their second spell", "their first noncreature spell" - the ordinal words
#: cards actually use; "your fourth noncreature spell" is The Fantasticar's
#: (the engines count only the spells the noun names, F132).
_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4}
#: Further ordinals, read where every occurrence is counted: a draw ("your
#: fifth card each turn", Alandra).
_DRAW_ORDINALS = {**_ORDINALS, "fifth": 5}


def _ordinal_prefix(stream: Stream, ordinals: dict[str, int] = _ORDINALS) -> int:
    """"their second ..." - which occurrence of the event this turn fires it.

    Read before the noun, and paired with the "each turn" that always closes
    the phrase. Returns 0 when there is no ordinal, which means every
    occurrence.
    """
    mark = stream.mark()
    if not stream.accept("their", "his", "her", "your", "its"):
        return 0
    word = stream.peek().lower
    if word not in ordinals:
        stream.reset(mark)
        return 0
    stream.next()
    return ordinals[word]


def _judged_as_cast(spec: ObjectFilter) -> bool:
    """Whether an ordinal's noun is about the spell alone, as it was cast
    (F132): its characteristics, compared with fixed numbers. "With mana
    value less than this creature's power" would be judged later, not then."""
    from .conditions import _known_afterwards

    def fixed(each: ObjectFilter) -> bool:
        return all(
            bound is None or bound.value.is_constant
            for bound in (each.mana_value, each.power, each.toughness)
        ) and all(fixed(alt) for alt in each.any_of)

    return _known_afterwards(spec) and fixed(spec)


def _each_turn_tail(stream: Stream) -> None:
    """The "each turn" that closes an ordinal trigger, and its variants."""
    (
        stream.accept_phrase("each turn")
        or stream.accept_phrase("this turn")
        or stream.accept_phrase("each of their turns")
        # "When you draw your third card in a turn" (CR 603.2): the same count.
        or stream.accept_phrase("in a turn")
    )


def _player_event(stream: Stream, players: PlayerFilter) -> TriggerCondition | None:
    # Oracle text conjugates for the subject: "you gain" but "a player gains".
    # Both forms mean the same event, so both are accepted everywhere.
    if stream.accept_phrase("complete a dungeon") or stream.accept_phrase(
        "completes a dungeon"
    ):
        # CR 309.7: completing happens as the dungeon leaves the game.
        return TriggerCondition(
            event_kinds=frozenset({EventKind.DUNGEON_COMPLETED}),
            players=players,
            text="whenever a player completes a dungeon",
        )
    # CR 700.14: "whenever you expend N" - the total mana spent on spells
    # this turn was below N before a cost was paid and at least N after it
    # (the EXPENDED event, whose amount is the total reached).
    look = stream.mark()
    if stream.accept("expend", "expends"):
        number = stream.accept_number()
        if number is not None and number > 0:
            return TriggerCondition(
                event_kinds=frozenset({EventKind.EXPENDED}),
                players=players,
                expend=number,
                text=f"whenever a player expends {number}",
            )
        stream.reset(look)
    # CR 701.51c: opening an Attraction is the Attraction arriving from the
    # Attraction deck, which is one event per Attraction opened.
    if stream.accept_phrase("open an Attraction") or stream.accept_phrase(
        "opens an Attraction"
    ):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.ATTRACTION_OPENED}),
            players=players,
            text="whenever a player opens an Attraction",
        )
    # CR 701.52a: the roll itself, whatever it lights up.
    if stream.accept_phrase("roll to visit your Attractions") or stream.accept_phrase(
        "rolls to visit their Attractions"
    ):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.ROLLED_TO_VISIT}),
            players=players,
            text="whenever a player rolls to visit their Attractions",
        )
    # CR 701.52a: an Attraction that roll lit up "has been visited".
    if stream.accept_phrase("visit an Attraction") or stream.accept_phrase(
        "visits an Attraction"
    ):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.ATTRACTION_VISITED}),
            players=players,
            text="whenever a player visits an Attraction",
        )
    if stream.accept_phrase("gain life") or stream.accept_phrase("gains life"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.LIFE_GAINED}),
            players=players,
            ordinal=_first_time_each_turn(stream),
            text="whenever a player gains life",
        )
    if stream.accept_phrase("lose life") or stream.accept_phrase("loses life"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.LIFE_LOST}),
            players=players,
            ordinal=_first_time_each_turn(stream),
            text="whenever a player loses life",
        )
    if (
        stream.accept_phrase("draw a card")
        or stream.accept_phrase("draws a card")
        or stream.accept("draw", "draws")
    ):
        # "draws *their second card* each turn" - the same event, restricted
        # to one occurrence per turn.
        ordinal = _ordinal_prefix(stream, _DRAW_ORDINALS)
        if ordinal:
            look = stream.mark()
            if stream.accept("or") and stream.peek().lower in _DRAW_ORDINALS:
                # "your first or second card each turn" (Lady Octopus): either
                # occurrence, each half its own count (CR 603.2).
                other = _DRAW_ORDINALS[stream.next().lower]
                stream.accept("card", "cards")
                _each_turn_tail(stream)
                halves = tuple(
                    TriggerCondition(
                        event_kinds=frozenset({EventKind.DREW_CARD}),
                        players=players,
                        ordinal=n,
                        text="whenever a player draws",
                    )
                    for n in sorted({ordinal, other})
                )
                return TriggerCondition(
                    event_kinds=frozenset({EventKind.DREW_CARD}),
                    alternatives=halves,
                    text="whenever a player draws one of those cards",
                )
            stream.reset(look)
            stream.accept("card", "cards")
            if ordinal == 1 and (
                stream.accept_phrase("during each of your draw steps")
                or stream.accept_phrase("during each of their draw steps")
            ):
                # "Whenever you draw your first card during each of your draw
                # steps" (Wiretapping): the first card of the drawer's own
                # draw step (CR 504.1), part of the event (CR 603.2) - not
                # the turn's first.
                from ..rules.kernel.query import ConditionKind as _CK

                return TriggerCondition(
                    event_kinds=frozenset({EventKind.DREW_CARD}),
                    players=players,
                    trigger_if=Condition(kind=_CK.FIRST_DRAW_IN_OWN_DRAW_STEP, text="the first card of their draw step"),
                    text="whenever a player draws the first card of their draw step",
                )
            _each_turn_tail(stream)
        elif stream.accept_phrase("except the first one they draw in each of their draw steps") or stream.accept_phrase(
            "except the first one you draw in each of your draw steps"
        ):
            # CR 504.1 (Orcish Bowmasters, Xyris): every draw but the first
            # card of the player's own draw step - part of the trigger event
            # (CR 603.2), so asked as it happens and not again.
            from ..rules.kernel.query import ConditionKind as _CK

            return TriggerCondition(
                event_kinds=frozenset({EventKind.DREW_CARD}),
                players=players,
                trigger_if=Condition(
                    kind=_CK.NOT,
                    operands=(Condition(kind=_CK.FIRST_DRAW_IN_OWN_DRAW_STEP, text="the first card of their draw step"),),
                    text="not the first card of their draw step",
                ),
                text="whenever a player draws a card, except the first in their draw step",
            )
        return TriggerCondition(
            event_kinds=frozenset({EventKind.DREW_CARD}),
            players=players,
            ordinal=ordinal,
            text="whenever a player draws",
        )
    # Deliberately the bare verb rather than "cast a spell": the fixed phrase
    # matched first and swallowed the noun, so "casts a spell *of the chosen
    # type*" could never extend it and every such trigger failed on "of".
    if stream.accept("cast", "casts"):
        # "Whenever you cast *or copy* an instant or sorcery spell" - one
        # trigger watching two events. Reading only "cast" left the rest of
        # the sentence stranded; and because the trigger itself matched, the
        # failure surfaced as an unreadable *effect*, which points at the
        # wrong half of the card.
        kinds = {EventKind.CAST_SPELL}
        look = stream.mark()
        if stream.accept("or"):
            if stream.accept("copy", "copies"):
                kinds.add(EventKind.COPIED)
            elif stream.accept("cycle") and (stream.accept_phrase("this card") or stream.accept("this")) and stream.at(","):
                # "When you cast or cycle this" (Drownyard Lurker): cast on
                # the stack (CR 113.6k) or cycled, from wherever it went (CR
                # 702.29c) - either triggers it (CR 603.2).
                cast = _player_event(Stream.of("cast this spell ,"), players)
                if cast is None or players is None or players.scope is not PlayerScope.YOU:
                    stream.reset(look)
                    return None
                cycled = _cycle_this(players)
                return TriggerCondition(
                    event_kinds=cast.event_kinds | cycled.event_kinds,
                    alternatives=(cast, cycled),
                    functions_in=_CYCLED_TO,
                    text=f"{cast.text} or {cycled.text}",
                )
            else:
                stream.reset(look)

        # "casts *their second spell* each turn" - the commonest ordinal in
        # the format, and the reason a whole family of tax and draw engines
        # could not be read.
        ordinal = _ordinal_prefix(stream)
        either = None if ordinal else _cast_or_enters(stream, players, kinds)
        if either is not None:
            return either
        # "a kicked spell" (CR 702.33d): a spell, and the kicker is asked about below.
        kicked = not ordinal and stream.accept_phrase("a kicked spell")
        extra_if = _KICKED if kicked else None
        if not ordinal and not kicked and kinds == {EventKind.CAST_SPELL}:
            both = cast_or_activate(stream, players)
            if both is not None:
                return both
        spec = (kicked and parse_object_filter(Stream.of("a spell ,"))) or parse_object_filter(stream) or _spell_disjunction(stream) or ObjectFilter(
            zones=frozenset({Zone.STACK})
        )
        if spec.is_commander and spec.zones == frozenset({Zone.BATTLEFIELD}):
            # "When you cast your commander" (Skyfire Phoenix): what is cast
            # is a spell, on the stack (CR 601.2a), not the permanent the
            # bare noun would otherwise mean.
            from dataclasses import replace

            spec = replace(spec, zones=frozenset({Zone.STACK}))
        if not ordinal:
            # "your first spell from your graveyard each turn" counts only such
            # spells, which the ordinal (every spell cast) doesn't: unread.
            spec = _same_name_in_graveyard(stream, spec, players)
            spec = _spell_relative(stream, spec)
            spec = _spell_that_targets(stream, spec)
            spec = _spell_cast_from(stream, spec, players)
            spec = _spell_with_x(stream, spec)
            spec = _mana_value_than_experience(stream, spec)
            later = _not_first_spell(stream, players)
            if later is not None:
                kicked, extra_if = False, later
            meanwhile = _cast_while(stream)
        else:
            # "your first spell *with {X} in its mana cost* each turn": what the
            # spell is, judged as it was cast (F132), before the "each turn".
            spec = _spell_with_x(stream, spec, ordinal=True)
            meanwhile = None
        if not _cast_spell_on_stack(spec):
            return None
        if ordinal:
            # F132: "their first *noncreature* spell each turn" counts only
            # such spells, each judged as it was cast (CR 603.2) - which the
            # engines can do for what the spell itself was. A noun that needs
            # anything else ("of the chosen type", "that shares a type with a
            # creature you control") couldn't be judged for the spells cast
            # before: unread rather than counted wrong.
            if not _judged_as_cast(spec):
                return None
            _each_turn_tail(stream)
        # "put a +1/+1 counter on it": the target the spell has (see above).
        remembers = spec.targets_matching is not None and _effect_names_target(stream)
        # "put X +1/+1 counters on it": the spell's X (CR 107.3e).
        x_of_spell = spec.mana_cost_has_x is True and _effect_x_is_spells(stream)
        if extra_if is None and kinds == {EventKind.CAST_SPELL} and stream.accept_phrase("using teamwork"):
            extra_if = _BY_TEAMWORK
        event_state = extra_if
        if meanwhile is not None:
            event_state = meanwhile if event_state is None else Condition(
                kind=ConditionKind.AND, operands=(event_state, meanwhile), text=f"{event_state.text} and {meanwhile.text}"
            )
        return TriggerCondition(
            event_kinds=frozenset(kinds),
            subject=spec,
            players=players,
            ordinal=ordinal,
            text="whenever a player casts a spell",
            **({"remembers_target": True} if remembers else {}),
            **({"x_of_spell": True} if x_of_spell else {}),
            # "a kicked spell", "other than your first spell", "while you're
            # ...": what the cast is, part of the event (CR 603.2) and asked
            # once - no written ", if" (CR 603.4) to ask again on resolution.
            **({"trigger_if": event_state} if event_state is not None else {}),
        )
    done = _player_did(stream, players)
    if done is not None:
        return done
    look = stream.mark()
    if stream.accept("tap", "taps"):
        # "Whenever you tap a permanent for {C}" - the player is the one
        # doing the tapping and the permanent is what produced the mana.
        # "for {C}" is only that mana (CR 106.12a), which the event does
        # not record, so only "for mana" is read.
        tapped, batched = _event_subject(stream)
        if (
            tapped is not None
            and tapped is not _UNREADABLE
            and not batched
            and ((colourless := stream.accept_phrase("for {C}")) or stream.accept_phrase("for mana"))
            and not stream.at("of")
        ):
            return TriggerCondition(
                event_kinds=frozenset({EventKind.TAPPED_FOR_MANA}),
                subject=tapped,
                players=players,
                colorless_mana=bool(colourless),
                text="whenever a player taps something for mana",
            )
        stream.reset(look)

    if stream.accept_phrase("searches their library") or stream.accept_phrase(
        "search their library"
    ):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.SEARCHED_LIBRARY}),
            players=players,
            text="whenever a player searches their library",
        )

    if stream.accept("create", "creates"):
        # "Whenever you create *or sacrifice* a token" - two different things
        # happening to the same object, which is what the alternatives
        # machinery is for, but the verbs are the player's rather than the
        # object's so they are read here.
        kinds = {EventKind.TOKEN_CREATED}
        look = stream.mark()
        if stream.accept("or"):
            if stream.accept("sacrifice", "sacrifices"):
                kinds.add(EventKind.SACRIFICED)
            else:
                stream.reset(look)
        spec, batched = _event_subject(stream)
        if spec is _UNREADABLE:
            return None
        if spec is not None:
            # "Whenever you create one or more tokens for the first time each
            # turn" (Akim, the Soaring Wind): the turn's first token made by
            # that player, which the engines count per player (CR 603.2).
            # Only for any token: "creature tokens" would need each token
            # judged as it was made.
            ordinal = (
                _first_time_each_turn(stream)
                if kinds == {EventKind.TOKEN_CREATED} and spec == ObjectFilter(is_token=True)
                else 0
            )
            return TriggerCondition(
                event_kinds=frozenset(kinds),
                subject=spec,
                players=players,
                batched=batched,
                ordinal=ordinal,
                text="whenever a player creates or sacrifices something",
            )
        stream.reset(look)

    look = stream.mark()
    if stream.accept("play", "plays"):
        # "Whenever an opponent plays a land" (Burgeoning), "When you play
        # another land" (City of Traitors): CR 305.1's special action, its
        # own event, with the land as its object.
        land, batched = _event_subject(stream)
        if land is None or land is _UNREADABLE or batched or not (land.types_all & CardType.LAND or land.types_any & CardType.LAND):
            stream.reset(look)
        else:
            origin = frozenset()
            if land.zones == frozenset({Zone.EXILE}):
                # "plays a land from exile": the land is on the battlefield once
                # played; where it was played from is the event's origin.
                from dataclasses import replace as _replace

                land, origin = _replace(land, zones=frozenset({Zone.BATTLEFIELD})), land.zones
            played = TriggerCondition(
                event_kinds=frozenset({EventKind.LAND_PLAYED}),
                subject=land,
                players=players,
                from_zones=origin,
                text="whenever a player plays a land",
            )
            either = _play_or_cast(stream, played, players)
            if either is not None:
                return either
            return played
    if stream.accept_phrase("commit a crime") or stream.accept_phrase("commits a crime"):
        # CR 700.13: targeting an opponent, their stuff, or their graveyard's
        # cards; the engine sends CRIME_COMMITTED for the criminal.
        return TriggerCondition(
            event_kinds=frozenset({EventKind.CRIME_COMMITTED}),
            players=players,
            text="whenever a player commits a crime",
        )
    if players.scope is PlayerScope.YOU and stream.accept_phrase("attack with"):
        threshold = _attack_threshold(stream)
        if threshold is not None:
            return threshold
        stream.reset(look)
    if stream.accept("attack", "attacks"):
        # "Whenever you attack" (CR 506.2, as templated) means the declaration
        # happened, not that any particular creature did - so the trigger
        # watches the declaration event rather than an attacker. Whatever
        # follows - "attacks one or more planeswalkers you control" (CR
        # 508.3e) - narrows it in a way the declaration event cannot be
        # asked, and is left unread rather than dropped.
        if stream.accept("with"):
            # "Whenever you attack with one or more Elves" (CR 508.3c): an
            # attacker of that kind - the attacking player's own creature -
            # was declared, once for the declaration (CR 603.2c). Only the
            # batch: "with two or more creatures" is a threshold nothing
            # here records, and "with a creature" is not templated.
            if not stream.at_phrase("one or more"):
                stream.reset(look)
                return None
            attackers, batched = _event_subject(stream)
            if (
                attackers is None
                or attackers is _UNREADABLE
                or not batched
                or stream.peek().kind is not TokenKind.PUNCT
            ):
                stream.reset(look)
                return None
            return TriggerCondition(
                event_kinds=frozenset({EventKind.ATTACKS}),
                subject=attackers,
                players=players,
                batched=True,
                text="whenever a player attacks with one or more creatures",
            )
        if stream.peek().kind is not TokenKind.PUNCT:
            stream.reset(look)
            return None
        return TriggerCondition(
            event_kinds=frozenset({EventKind.ATTACKERS_DECLARED}),
            players=players,
            text="whenever a player attacks",
        )
    if stream.accept("cycle", "cycles"):
        return _cycle_event(stream, players)
    look = stream.mark()
    won = stream.accept_phrase("win a clash") or stream.accept_phrase("wins a clash")
    if won or stream.accept("clash", "clashes"):  # CR 701.30
        won = won or stream.accept_phrase("and win") or stream.accept_phrase("and wins")
        return TriggerCondition(
            event_kinds=frozenset({EventKind.CLASHED}),
            players=players,
            trigger_if=Condition(kind=ConditionKind.WON_THE_CLASH, text="you won it") if won else ALWAYS,
            text="whenever a player wins a clash" if won else "whenever a player clashes",
        )
    stream.reset(look)
    for verbs, kind in ((("win", "wins"), EventKind.COIN_FLIP_WON), (("lose", "loses"), EventKind.COIN_FLIP_LOST)):
        # CR 705.2: only the player who flips the coin wins or loses the flip.
        look = stream.mark()
        if stream.accept(*verbs) and stream.accept_phrase("a coin flip"):
            return TriggerCondition(
                event_kinds=frozenset({kind}), players=players, text=f"whenever a player {verbs[1]} a coin flip"
            )
        stream.reset(look)
    if stream.accept("discard", "discards"):
        # "Whenever an opponent discards *a creature card*" - the card is the
        # event's object, and dropping it made Waste Not's three abilities
        # all fire on every discard.
        spec, batched = _event_subject(stream)
        if spec is None or spec is _UNREADABLE:
            return None
        return TriggerCondition(
            event_kinds=frozenset({EventKind.DISCARDED}),
            subject=spec,
            players=players,
            batched=batched,
            text="whenever a player discards",
        )
    if stream.accept("sacrifice", "sacrifices"):
        spec, batched = _event_subject(stream)
        if spec is _UNREADABLE:
            return None
        if spec is not None and spec.source_only and not batched:
            # "Whenever you sacrifice Kingpin or another creature" (Kingpin,
            # Wilson Fisk; Esoteric Duplicator): every creature you
            # sacrifice, this one too - its own sacrifice is seen looking
            # back (CR 603.10a).
            widened = _or_another(stream)
            if widened is not None:
                spec = widened
        return TriggerCondition(
            event_kinds=frozenset({EventKind.SACRIFICED}),
            subject=spec,
            players=players,
            batched=batched,
            uses_last_known_information=True,
            text="whenever a player sacrifices something",
        )
    if stream.accept("tap", "taps"):
        spec, batched = _event_subject(stream)
        if spec is _UNREADABLE or stream.at("for"):
            # "for mana" that the reader above did not take is not read here
            # as a plain tap: tapping for mana is its own event (CR 106.12).
            return None
        return TriggerCondition(
            event_kinds=frozenset({EventKind.TAPPED}),
            subject=spec,
            players=players,
            batched=batched,
            text="whenever a player taps something",
        )
    if stream.accept_phrase("draws a card") or stream.accept("draws"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.DREW_CARD}),
            players=players,
            text="whenever a player draws",
        )
    if stream.accept_phrase("gains life"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.LIFE_GAINED}),
            players=players,
            ordinal=_first_time_each_turn(stream),
            text="whenever a player gains life",
        )
    if stream.accept_phrase("loses the game"):  # CR 104.3
        return TriggerCondition(
            event_kinds=frozenset({EventKind.PLAYER_LOST}), players=players, text="whenever a player loses the game"
        )
    if stream.accept_phrase("loses life"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.LIFE_LOST}),
            players=players,
            ordinal=_first_time_each_turn(stream),
            text="whenever a player loses life",
        )
    if stream.accept_phrase("casts a spell") or stream.accept("casts"):
        spec = parse_object_filter(stream) or ObjectFilter(
            zones=frozenset({Zone.STACK})
        )
        if not _cast_spell_on_stack(spec):
            return None
        return TriggerCondition(
            event_kinds=frozenset({EventKind.CAST_SPELL}),
            subject=spec,
            players=players,
            text="whenever a player casts a spell",
        )
    return None


#: What a player does that is one event for the whole of it, longest first.
_PLAYER_DID: tuple[tuple[tuple[str, ...], frozenset[EventKind]], ...] = (
    (("scry or surveil", "scries or surveils"), frozenset({EventKind.SCRIED, EventKind.SURVEILLED})),
    (("scry", "scries"), frozenset({EventKind.SCRIED})),  # CR 701.22d
    (("surveil", "surveils"), frozenset({EventKind.SURVEILLED})),  # CR 701.25d
    (("proliferate", "proliferates"), frozenset({EventKind.PROLIFERATED})),
    (("roll one or more dice", "rolls one or more dice"), frozenset({EventKind.DICE_ROLLED})),
)


def _player_did(stream: Stream, players: PlayerFilter) -> TriggerCondition | None:
    mark = stream.mark()
    for phrases, kinds in _PLAYER_DID:
        if not any(stream.accept_phrase(p) for p in phrases):
            continue
        first = _first_time_each_turn(stream) if len(kinds) == 1 else 0
        if stream.at(",") or stream.at("during", "or"):
            return TriggerCondition(
                event_kinds=kinds, players=players, ordinal=first, text=f"whenever a player {phrases[-1]}"
            )
        break
    stream.reset(mark)
    return None


def _attack_threshold(stream: Stream) -> TriggerCondition | None:
    """"Whenever you attack with two or more creatures" (Firemane Commando,
    Twenty-Toed Toad): the declaration (CR 508.1), once, when at least that
    many of your creatures attack. The declaration event carries no filter
    on what attacked, so the count is asked of your attacking creatures as
    the declaration happens: part of the event (CR 603.2), and not asked
    again once an attacker may have left combat."""
    number = stream.accept_number()
    if number is None or number < 2 or not stream.accept_phrase("or more"):
        return None
    spec = parse_object_filter(stream)
    if spec is None or spec.source_only or stream.peek().kind is not TokenKind.PUNCT:
        return None
    from dataclasses import replace

    attacking = replace(spec, count=None, up_to=False, attacking=True, controller=ControllerRelation.YOU)
    return TriggerCondition(
        event_kinds=frozenset({EventKind.ATTACKERS_DECLARED}),
        players=YOU,
        trigger_if=Condition(
            kind=ConditionKind.OBJECT_COUNT,
            filter=attacking,
            constraint=NumericConstraint.at_least(number),
            text=f"{number} or more of them attack",
        ),
        text=f"whenever you attack with {number} or more",
    )


def _no_token_itself(stream: Stream, condition: TriggerCondition) -> Condition | None:
    """"When this enchantment enters, *if it's not a token*, ...", "if
    they're not a token" (The Notary Hobbits): asked of the source."""
    if condition.subject is None or not condition.subject.source_only:
        return None
    mark = stream.mark()
    stream.skip_punct(",")
    for words in ("if it's not a token", "if they're not a token", "if it isn't a token"):
        if stream.accept_phrase(words) and stream.accept(","):
            from .conditions import itself_no_token

            return itself_no_token()
    stream.reset(mark)
    return None


def _intervening_if(stream: Stream) -> Condition | None:
    """CR 603.4: "..., if <condition>, <effect>".

    Only a handful of shapes appear often enough to be worth reading, and an
    unreadable one has to fail the whole ability rather than be dropped -
    dropping it would make the ability fire when the card says it should not.
    """
    mark = stream.mark()
    stream.skip_punct(",")
    if not stream.accept("if"):
        stream.reset(mark)
        return None

    look = stream.mark()
    condition = _count_condition(stream)
    if condition is not None and not stream.at(","):
        # "if you control an artifact and an enchantment" (Naomi), "if you
        # control a Desert or there is a Desert card in your graveyard"
        # (Desert's Hold): the count is only the first part; the whole is
        # left to the condition reader below.
        stream.reset(look)
        condition = None
    if condition is None:
        # Any other condition the effect grammar reads: "When you cast this
        # spell, if it was kicked, exile target land." CR 603.4 makes every
        # "if" in this position an intervening-if - checked as the event
        # happens and again on resolution. Left to the effect reader, it was
        # wrapped around the effect instead, so the unkicked trigger still
        # went on the stack and asked for a target (auditor's F52).
        from .clauses import _condition

        look = stream.mark()
        condition = _of_the_trigger_object(_condition(stream))
        if (
            condition is None
            # "a creature named Darkstar," - a name can hold a comma, and its
            # reader takes the one after it.
            or not (stream.at(",") or stream.tokens[stream.mark() - 1].text == ",")
            or _refers_back(condition)
        ):
            # "if its power is 6 or greater" names "the object just referred
            # to", which nothing has referred to yet as the event happens:
            # checked on the trigger it would never hold. Left on the effect,
            # where it is checked on resolution. ("If you cast it" goes on
            # the trigger: the cast mark is on the permanent as it enters.)
            stream.reset(look)
            condition = None
    if condition is None:
        # Unreadable: rewind, so the caller's full-consumption check sees the
        # leftover "if ..." and fails the ability honestly.
        stream.reset(mark)
        return None

    stream.skip_punct(",")
    return condition


def _of_the_trigger_object(condition: Condition | None) -> Condition | None:
    """"Whenever a nontoken creature you control enters, if *it* doesn't have
    the same name as another creature you control" (Guardian Project): asked
    of what the event was about, as it happens and again on resolution."""
    from dataclasses import replace

    if condition is None or condition.kind is not ConditionKind.REMEMBERED_MATCHES or not condition.filter.shares:
        return condition
    return replace(condition, kind=ConditionKind.TRIGGER_OBJECT_MATCHES, filter=replace(condition.filter, remembered=False))


def _cast_of_the_trigger_object(condition: Condition, by_you: bool) -> Condition:
    """"If you cast it", "if it wasn't cast", of what the event is about."""
    from dataclasses import replace

    if condition.operands:
        return replace(condition, operands=tuple(_cast_of_the_trigger_object(c, by_you) for c in condition.operands))
    if condition.kind not in (ConditionKind.WAS_CAST, ConditionKind.CAST_FROM):
        return condition
    return replace(condition, filter=ObjectFilter(remembered=True), players=PlayerFilter(PlayerScope.YOU) if by_you else None)


def _names_was_cast(condition) -> bool:
    """Whether a condition is, or contains, "if you cast it"."""
    if condition.kind in (ConditionKind.WAS_CAST, ConditionKind.CAST_FROM) and condition.filter is None:
        return True
    return any(_names_was_cast(c) for c in getattr(condition, "operands", ()) or ())


_READ_OF_EACH = frozenset(
    {ValueKind.GREATEST_AMONG, ValueKind.LEAST_AMONG, ValueKind.TOTAL_AMONG, ValueKind.DISTINCT_AMONG}
)


def _refers_back(value) -> bool:
    """Whether a condition, anywhere inside it, names a remembered object."""
    from dataclasses import fields, is_dataclass

    if isinstance(value, (tuple, list)):
        return any(_refers_back(item) for item in value)
    if not is_dataclass(value):
        return False
    if isinstance(value, Condition) and value.kind is ConditionKind.MANA_WAS_SPENT:
        return False  # "that spell" is the one the event is about: known as it happens
    if isinstance(value, Value) and value.kind in _READ_OF_EACH:
        # "creatures you control have total power 8 or greater": "its power"
        # is each creature's in turn.
        return _refers_back(value.filter)
    if getattr(value, "remembered", False) is True or getattr(value, "of_affected", False) is True:
        return True
    return any(_refers_back(getattr(value, f.name)) for f in fields(value))


def _count_condition(stream: Stream) -> Condition | None:
    """"if you control three or more artifacts", "if you control no Thopters"."""
    mark = stream.mark()

    if stream.accept_phrase("you control no"):
        # "no X" is "zero or more X" inverted, and reading it as the positive
        # form would make the ability fire exactly when it must not.
        spec = parse_object_filter(stream)
        if spec is None:
            stream.reset(mark)
            return None
        look = stream.mark()
        if (
            stream.accept_phrase("other than this creature")
            or stream.accept_phrase("other than this permanent")
            or stream.accept_phrase("other than this")
        ):
            # "if you control no Thopters other than this creature" (Thopter
            # Assembly): "no other Thopters" in other words.
            if stream.at(",") and not spec.source_only:
                from dataclasses import replace

                spec = replace(spec, other_than_source=True)
            else:
                stream.reset(look)
        return Condition(
            kind=ConditionKind.CONTROLS_MATCHING,
            filter=_owned(spec),
            constraint=NumericConstraint.exactly(0),
            text="if you control no ...",
        )

    if stream.accept_phrase("you control"):
        spec = parse_object_filter(stream)
        if spec is None:
            stream.reset(mark)
            return None
        among = _among_tail(stream, spec)
        if among is not None:
            return among
        constraint = spec.count
        return Condition(
            kind=ConditionKind.CONTROLS_MATCHING,
            filter=_owned(spec),
            constraint=NumericConstraint.at_least(
                constraint.constant if constraint is not None else 1
            ),
            text="if you control ...",
        )

    designation = designation_condition(stream)
    if designation is not None:
        return designation

    # "if no mana was spent to cast it" - a fact about how the spell was cast,
    # which the spell carries. Free spells are the whole point of the card,
    # and a condition read as always-true would counter everything.
    if stream.accept_phrase("no mana was spent to cast it"):
        return Condition(
            kind=ConditionKind.NO_MANA_SPENT, text="if no mana was spent to cast it"
        )

    if stream.accept_phrase("it's your turn"):
        return Condition(kind=ConditionKind.IS_YOUR_TURN, text="if it's your turn")

    if stream.accept_phrase("it's not your turn"):
        return Condition(
            kind=ConditionKind.NOT,
            operands=(Condition(kind=ConditionKind.IS_YOUR_TURN),),
            text="if it's not your turn",
        )

    stream.reset(mark)
    return None


def _among_tail(stream: Stream, spec: ObjectFilter) -> Condition | None:
    """What "N or more <permanents>" are asked after "you control", when
    it isn't their number (CR 603.4 conditions on list C):

    - "seven or more lands *with different names*" (Field of the Dead):
      the different names among them;
    - "three or more creatures *with different powers*": the different
      powers among them;
    - "three or more creatures *that share a creature type*": the most of
      them with one creature type (a changeling has every one, CR 702.73a);
    - "a creature *with power greater than its base power*" (Baird): one
      whose power is above its base power (CR 613.4b).

    Only before the comma that ends the condition; otherwise None with the
    stream where it was."""
    from dataclasses import replace

    mark = stream.mark()
    count = spec.count
    number = count.constant if count is not None and count.kind is ValueKind.CONSTANT else None
    plain = replace(spec, count=None, up_to=False, controller=ControllerRelation.YOU)
    value = None
    if number is not None and number >= 2 and stream.accept_phrase("with different names"):
        value = Value(kind=ValueKind.DISTINCT_NAMES_AMONG, filter=plain)
        text = f"{number} or more with different names"
    elif number is not None and number >= 2 and stream.accept_phrase("with different powers"):
        value = Value(kind=ValueKind.DISTINCT_AMONG, filter=plain, operands=(Value(kind=ValueKind.POWER),))
        text = f"{number} or more with different powers"
    elif number is not None and number >= 2 and stream.accept_phrase("that share a creature type"):
        value = Value(kind=ValueKind.MOST_SHARING_A_CREATURE_TYPE, filter=plain)
        text = f"{number} or more that share a creature type"
    elif number == 1 and stream.accept_phrase("with power greater than its base power"):
        if spec.power is not None:
            stream.reset(mark)
            return None
        above = NumericConstraint(
            Comparison.GT, Value(kind=ValueKind.BASE_POWER, of_affected=True)
        )
        if not stream.at(","):
            stream.reset(mark)
            return None
        return Condition(
            kind=ConditionKind.CONTROLS_MATCHING,
            filter=replace(plain, power=above),
            constraint=NumericConstraint.at_least(1),
            text="if you control one with power greater than its base power",
        )
    if value is None or not stream.at(","):
        stream.reset(mark)
        return None
    return Condition(
        kind=ConditionKind.VALUE_COMPARE,
        value=value,
        constraint=NumericConstraint.at_least(number),
        text=f"if you control {text}",
    )


def designation_condition(stream: Stream) -> Condition | None:
    """Conditions about what a player has done or holds rather than about
    the board: "you've completed a dungeon" (CR 309.7), "you haven't
    completed Tomb of Annihilation", "you have the initiative" (CR 726.1).
    """
    mark = stream.mark()
    negated = False
    if stream.accept("you've") or stream.accept_phrase("you have"):
        pass
    elif stream.accept_phrase("you haven't") or stream.accept_phrase("you have not"):
        negated = True
    else:
        return None

    if stream.accept_phrase("the initiative"):
        condition = Condition(kind=ConditionKind.HAS_INITIATIVE, text="you have the initiative")
    elif stream.accept("completed"):
        condition = _completed_dungeon(stream)
    else:
        condition = None
    if condition is None:
        stream.reset(mark)
        return None

    if negated:
        return Condition(
            kind=ConditionKind.NOT, operands=(condition,), text=f"not {condition.text}"
        )
    return condition


def _completed_dungeon(stream: Stream) -> Condition | None:
    """"completed a dungeon", or one dungeon by name (CR 309.7)."""
    if stream.accept_phrase("a dungeon"):
        return Condition(kind=ConditionKind.COMPLETED_DUNGEON, text="you've completed a dungeon")
    from ..rules.cr300_card_types.cr309_dungeons import DUNGEON_NAMES

    for full_name in DUNGEON_NAMES:
        name = full_name.split(" // ")[0]
        if stream.accept_phrase(name):
            return Condition(
                kind=ConditionKind.COMPLETED_DUNGEON,
                keyword=name,
                text=f"you've completed {name}",
            )
    return None


def _owned(spec: ObjectFilter) -> ObjectFilter:
    """The same filter, narrowed to permanents you control.

    Rebuilt rather than ``replace``d because the phrase "you control" already
    consumed the ownership words, so the parsed filter has no controller set
    and inheriting one from elsewhere would be wrong.
    """
    from dataclasses import replace

    return replace(spec, controller=ControllerRelation.YOU, count=None)


#: Exported for the tests that check the parser only builds triggers the
#: engine's trigger matcher understands.
KNOWN_EVENTS = frozenset(
    kind
    for _, kind in _STEP_TRIGGERS
) | {
    EventKind.ENTERS_BATTLEFIELD,
    EventKind.DIES,
    EventKind.ATTACKS,
    EventKind.BLOCKS,
    EventKind.LEAVES_BATTLEFIELD,
    EventKind.TAPPED,
    EventKind.TURNED_FACE_UP,
    EventKind.COMBAT_DAMAGE_DEALT,
    EventKind.PUT_INTO_GRAVEYARD,
    EventKind.CAST_SPELL,
    EventKind.DREW_CARD,
    EventKind.LIFE_GAINED,
    EventKind.LIFE_LOST,
}

_ = ALWAYS, CardType  # referenced by the condition vocabulary above

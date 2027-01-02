"""More of the conditions "if", "as long as" and "unless" ask about.

``clauses._single_condition`` reads the everyday ones and turns to
:func:`more_conditions` for the rest: designations (the city's blessing, the
monarch, day and night), what happened this turn or last turn and to what
(morbid, revolt, celebration, "you've cast a noncreature spell this turn"),
counts among a zone (delirium), graveyards, poison, life against the starting
total, and where a spell was cast from.

The same rule holds here as there: a condition that can't be read exactly is
``None``, never a guess.
"""

from __future__ import annotations

from dataclasses import fields, replace

from ..rules.kernel.enums import Zone
from ..rules.kernel.events import EventKind
from ..rules.kernel.gameobject import GameObject
from ..rules.kernel.query import (
    YOU,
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
from .nouns import parse_comparison, parse_object_filter, parse_value
from .mana_spent import spent_condition
from .tokens import Stream
from .votes import more_votes

OPPONENT = PlayerFilter(PlayerScope.OPPONENT)
EACH_OPPONENT = PlayerFilter(PlayerScope.EACH_OPPONENT)
EACH_PLAYER = PlayerFilter(PlayerScope.EACH_PLAYER)


def more_conditions(stream: Stream) -> Condition | None:
    """One condition of the kinds above, or ``None`` with the stream where it
    was."""
    for reader in (
        spent_condition,
        _cost_paid,
        _the_greatest,
        _designations,
        _day_or_night,
        _spells_last_turn,
        _combat_phase,
        more_votes,
        _objects_this_turn,
        _in_a_graveyard,
        _a_graveyard_holds,
        _their_graveyard,
        _counters_there_are,
        _poison,
        _hands_compared,
        _against_starting_life,
        _top_card,
        _dealt_damage,
        _opponents_control,
        _differently_named,
        _early_turn,
        _entered_or_attacked,
        _on_the_battlefield,
        _attacking_alone,
        _parity_of_counters,
        _who_controls_it,
        _prepared,
        _one_has_the_keyword,
        _lacks_the_keyword,
        _not_a_token,
        _what_the_cost_used,
        _library_emptied,
    ):
        mark = stream.mark()
        found = reader(stream)
        if found is not None:
            return found
        stream.reset(mark)
    return None


def where_it_was_cast(stream: Stream) -> Condition | None:
    """"You cast it from your hand", tried before the bare "you cast it"."""
    return _or_back(stream, _cast_from)


def counts_among(stream: Stream) -> Condition | None:
    """"There are four or more card types among cards in your graveyard",
    tried before a count of cards."""
    return _or_back(stream, _among)


def _or_back(stream: Stream, reader) -> Condition | None:
    mark = stream.mark()
    found = reader(stream)
    if found is None:
        stream.reset(mark)
    return found


def _not(condition: Condition) -> Condition:
    return Condition(
        kind=ConditionKind.NOT, operands=(condition,), text=f"not {condition.text}"
    )


def _compare(value: Value, constraint: NumericConstraint, text: str) -> Condition:
    return Condition(
        kind=ConditionKind.VALUE_COMPARE, value=value, constraint=constraint, text=text
    )


# ---------------------------------------------------------------------------
# Designations
# ---------------------------------------------------------------------------


def _designations(stream: Stream) -> Condition | None:
    """"You have the city's blessing" (CR 702.131c), "you're the monarch" (CR
    725.1), "you have an enduring story" (CR 702.195b), "you have a full
    party" (CR 700.8), and their negations; "there is no monarch"."""
    if stream.accept_phrase("there is no monarch"):
        return Condition(
            kind=ConditionKind.PLAYER_COUNT,
            players=PlayerFilter(PlayerScope.MONARCH),
            constraint=NumericConstraint.exactly(0),
            text="there is no monarch",
        )
    if stream.accept_phrase("you're the monarch") or stream.accept_phrase("you are the monarch"):
        return Condition(kind=ConditionKind.IS_MONARCH, text="you're the monarch")
    if stream.accept_phrase("you aren't the monarch") or stream.accept_phrase(
        "you're not the monarch"
    ):
        return _not(Condition(kind=ConditionKind.IS_MONARCH, text="you're the monarch"))

    negated = False
    if stream.accept_phrase("you have"):
        pass
    elif stream.accept_phrase("you don't have"):
        negated = True
    else:
        return None
    if stream.accept_phrase("the city's blessing"):
        found = Condition(
            kind=ConditionKind.HAS_CITYS_BLESSING, text="you have the city's blessing"
        )
    elif stream.accept_phrase("an enduring story"):
        found = Condition(
            kind=ConditionKind.HAS_ENDURING_STORY, text="you have an enduring story"
        )
    elif stream.accept_phrase("a full party"):
        found = _compare(
            Value(kind=ValueKind.PARTY_SIZE), NumericConstraint.at_least(4), "you have a full party"
        )
    else:
        return None
    return _not(found) if negated else found


def _day_or_night(stream: Stream) -> Condition | None:
    """"It's night", "it's neither day nor night" (CR 731.1)."""
    for phrase, asked in (
        ("it's neither day nor night", "neither"),
        ("it is neither day nor night", "neither"),
        ("it's day", "day"),
        ("it's night", "night"),
    ):
        if stream.accept_phrase(phrase):
            return Condition(kind=ConditionKind.DAY_OR_NIGHT, keyword=asked, text=phrase)
    return None


_CAST_ZONES = (
    ("your hand", "hand"),
    ("your graveyard", "graveyard"),
    ("a graveyard", "graveyard"),
    ("your library", "library"),
    ("exile", "exile"),
)


#: Keywords whose alternative cost a card asks about by name (CR 118.9).
_ALTERNATIVES = (
    "bestow", "blitz", "cleave", "dash", "disturb", "emerge", "escape", "evoke", "flashback", "freerunning", "impending",
    "madness", "mayhem", "miracle", "mutate", "overload", "prowl", "sneak", "spectacle", "surge", "warp", "web-slinging",
)

#: What the engine calls a cost a card states with no keyword ("You may pay
#: {1}{B} rather than pay this spell's mana cost").
STATED_COST = "alternative cost"


def _cost_paid(stream: Stream) -> Condition | None:
    """"Its surge cost was paid", "the {1}{B} cost was paid", "this spell was
    foretold": how the spell, or the spell this permanent was, was paid for
    (CR 118.9, 400.7d, 607.2)."""

    def paid(keyword: str, words: str) -> Condition:
        return Condition(kind=ConditionKind.ALTERNATIVE_COST_PAID, keyword=keyword, text=words)

    if stream.accept_phrase("it escaped") or stream.accept_phrase("this escaped"):
        return paid("escape", "it escaped")  # CR 702.138c
    if stream.accept_phrase("this spell was foretold"):
        return paid("foretell", "this spell was foretold")  # CR 702.143c
    if stream.accept("the"):
        if stream.peek().text[:1] != "{":
            return None
        while stream.peek().text[:1] == "{":
            stream.next()
        return paid(STATED_COST, "that cost was paid") if stream.accept_phrase("cost was paid") else None
    if stream.accept_phrase("that cost wasn't paid"):
        return _not(paid(STATED_COST, "that cost was paid"))
    if not (stream.accept_phrase("this spell's") or stream.accept_phrase("this creature's") or stream.accept("its", "this")):
        return None
    for keyword in _ALTERNATIVES:
        if stream.accept_phrase(f"{keyword} cost was paid"):
            return paid(keyword, f"its {keyword} cost was paid")
    return None


def _cast_from(stream: Stream) -> Condition | None:
    """"You cast it from your hand", "this spell was cast from a graveyard",
    "it was cast from exile", "it was cast" (CR 601.2a, 400.7d)."""
    if stream.accept_phrase("you didn't cast it from your hand"):
        # Phage the Untouchable: cast from elsewhere, or not cast at all.
        hand = Condition(kind=ConditionKind.CAST_FROM, keyword="hand", text="cast from hand")
        return Condition(kind=ConditionKind.NOT, operands=(hand,), text="you didn't cast it from your hand")
    if stream.accept_phrase("this spell wasn't cast from your hand"):
        hand = Condition(kind=ConditionKind.CAST_FROM, keyword="hand", text="cast from hand")
        return Condition(kind=ConditionKind.NOT, operands=(hand,), text="it wasn't cast from your hand")
    if stream.accept_phrase("it wasn't cast") and (stream.done or stream.at(",")):
        return Condition(kind=ConditionKind.NOT, operands=(Condition(kind=ConditionKind.WAS_CAST, text="it was cast"),), text="it wasn't cast")
    if stream.accept_phrase("you cast it") or stream.accept_phrase("you cast this spell"):
        cast_by_you = True
    elif (
        stream.accept_phrase("this spell was cast")
        or stream.accept_phrase("it was cast")
        or stream.accept_phrase("this creature was cast")
    ):
        cast_by_you = False
    else:
        return None
    if not stream.accept("from"):
        if cast_by_you or not (stream.done or stream.at(",")):
            # "you cast it" alone is read where the everyday ones are; "it was
            # cast using teamwork" is another question.
            return None
        return Condition(kind=ConditionKind.WAS_CAST, text="it was cast")
    # "Your hand", "your graveyard": a spell is cast from its caster's own
    # zones unless something said otherwise, so whose says nothing more.
    for words, zone in _CAST_ZONES:
        if stream.accept_phrase(words):
            return Condition(kind=ConditionKind.CAST_FROM, keyword=zone, text=f"cast from {zone}")
    return None


# ---------------------------------------------------------------------------
# What happened, this turn and last
# ---------------------------------------------------------------------------


def _spells_last_turn(stream: Stream) -> Condition | None:
    """"No spells were cast last turn", "a player cast two or more spells last
    turn" (the Innistrad Werewolves)."""
    from .clauses import _condition_quantity

    def asked(players: PlayerFilter, constraint: NumericConstraint) -> Condition:
        return Condition(
            kind=ConditionKind.EVENT_LAST_TURN,
            players=players,
            constraint=constraint,
            counter_type="count",
            event_kinds=(int(EventKind.CAST_SPELL),),
            text="spells cast last turn",
        )

    if stream.accept_phrase("no spells were cast last turn"):
        return asked(EACH_PLAYER, NumericConstraint.exactly(0))
    if not stream.accept_phrase("a player cast"):
        return None
    constraint = _condition_quantity(stream)
    if constraint is None or not stream.accept_phrase("spells last turn"):
        return None
    # "A player": you or some one opponent, never the table's total.
    return Condition(
        kind=ConditionKind.OR,
        operands=(asked(YOU, constraint), asked(OPPONENT, constraint)),
        text="a player cast spells last turn",
    )


#: What an object that has since moved can still be asked: what it was, not
#: what was happening to it.
_STILL_KNOWN = frozenset(
    {
        "types_any", "types_all", "types_none", "supertypes_all", "supertypes_none",
        "subtypes_any", "subtypes_all", "subtypes_none", "colors_any", "colors_all",
        "colors_none", "must_be_colorless", "must_be_coloured", "must_be_multicolored",
        "must_be_monocolored", "named", "not_named", "other_than_source", "is_token",
        "is_ability", "mana_value", "power", "toughness", "zones", "any_of",
        # "with {X} in its mana cost" (CR 107.3): the mana cost, a characteristic.
        "mana_cost_has_x",
        # where a spell was cast from stays known of it (CR 601.2a)
        "cast_from", "not_cast_from",
    }
)  # fmt: skip


def _known_afterwards(spec: ObjectFilter) -> bool:
    plain = ObjectFilter()
    return all(
        f.name in _STILL_KNOWN or getattr(spec, f.name) == getattr(plain, f.name)
        for f in fields(ObjectFilter)
    ) and all(_known_afterwards(each) for each in spec.any_of)


def _combat_phase(stream: Stream) -> Condition | None:
    """"It's the first combat phase of the turn", "you attacked with creatures
    with total power 6 or greater this combat" (pack tactics)."""
    if stream.accept_phrase("it's the first combat phase of"):
        first = Condition(kind=ConditionKind.FIRST_COMBAT_PHASE, text="it's the first combat phase of the turn")
        if stream.accept_phrase("the turn"):
            return first
        if not stream.accept_phrase("your turn"):
            return None
        yours = Condition(kind=ConditionKind.IS_YOUR_TURN, text="it's your turn")
        return Condition(kind=ConditionKind.AND, operands=(yours, first), text="it's the first combat phase of your turn")
    if stream.accept_phrase("you attacked with creatures with total power"):
        constraint = parse_comparison(stream)
        if constraint is None or not stream.accept_phrase("this combat"):
            return None
        return Condition(
            kind=ConditionKind.ATTACKED_WITH_TOTAL_POWER,
            constraint=constraint,
            text="you attacked with creatures with total power N or greater this combat",
        )
    return None


def _objects_this_turn(stream: Stream) -> Condition | None:
    """"A creature died this turn" (morbid), "a permanent left the battlefield
    under your control this turn" (revolt), "two or more nonland permanents
    entered the battlefield under your control this turn" (celebration),
    "you've cast a noncreature spell this turn", "you attacked with three or
    more Merfolk this turn".

    Asked of each object as it was then (``turn_objects`` in the engine), so
    it stays true after the object is gone.
    """
    from .clauses import _counted_filter

    verb: EventKind | None = None
    players = YOU
    negated = False
    if stream.accept_phrase("you had"):
        # "you had another creature enter the battlefield under your control"
        verb = EventKind.ENTERS_BATTLEFIELD
    elif stream.accept_phrase("you've cast") or stream.accept_phrase("you cast"):
        verb = EventKind.CAST_SPELL
    elif stream.accept_phrase("you haven't cast") or stream.accept_phrase("you didn't cast"):
        verb, negated = EventKind.CAST_SPELL, True
    elif stream.accept_phrase("an opponent has cast") or stream.accept_phrase("an opponent cast"):
        # one of them did (Veil of Summer): asked of all of them together
        # below only for "at least one"
        verb, players = EventKind.CAST_SPELL, PlayerFilter(PlayerScope.EACH_OPPONENT)
    elif stream.accept_phrase("that player didn't cast"):
        verb, negated, players = EventKind.CAST_SPELL, True, PlayerFilter(PlayerScope.REFERRED_PLAYER)
    elif stream.accept_phrase("you attacked with") or stream.accept_phrase("you've attacked with"):
        verb = EventKind.ATTACKS
    elif stream.accept_phrase("you've sacrificed") or stream.accept_phrase("you sacrificed"):
        verb = EventKind.SACRIFICED

    if verb is None and stream.at("no") and stream.accept("no"):
        # "No creatures attacked this turn" (Keldon Twilight).
        negated, spec, constraint = True, parse_object_filter(stream), NumericConstraint.at_least(1)
        if spec is None or spec.count is not None:
            return None
    else:
        constraint, spec = _counted_filter(stream)
    if spec is None or constraint is None:
        return None

    if verb is EventKind.ENTERS_BATTLEFIELD:
        if not (
            stream.accept_phrase("enter the battlefield under your control")
            or stream.accept_phrase("enter under your control")
        ):
            return None
    elif verb is None:
        controlled = bool(stream.accept_phrase("you controlled"))
        if stream.accept_phrase("entered the battlefield under your control") or stream.accept_phrase(
            "entered under your control"
        ):
            verb = EventKind.ENTERS_BATTLEFIELD
        elif stream.accept_phrase("died under your control"):
            verb = EventKind.DIES
        elif stream.accept("died"):
            verb = EventKind.DIES
            players = YOU if controlled else EACH_PLAYER
        elif stream.accept_phrase("left the battlefield under your control"):
            verb = EventKind.LEAVES_BATTLEFIELD
        elif stream.accept_phrase("left the battlefield"):
            verb = EventKind.LEAVES_BATTLEFIELD
            players = YOU if controlled else EACH_PLAYER
        elif stream.accept("attacked"):
            verb, players = EventKind.ATTACKS, EACH_PLAYER
        else:
            return None
    if verb is EventKind.CAST_SPELL:
        spec = _cast_from_where(stream, spec)
        if spec is None:
            return None
    if not stream.accept_phrase("this turn"):
        return None
    if players.scope is PlayerScope.EACH_OPPONENT and constraint != NumericConstraint.at_least(1):
        return None  # "an opponent cast two or more": one opponent, not all together
    if spec.controller is ControllerRelation.YOU:
        players, spec = YOU, replace(spec, controller=ControllerRelation.ANY)
    if not _known_afterwards(spec):
        return None
    if negated:
        if constraint != NumericConstraint.at_least(1):
            return None
        constraint = NumericConstraint.exactly(0)
    return _compare(
        Value(
            kind=ValueKind.OBJECT_EVENTS_THIS_TURN,
            # wherever it is now
            filter=replace(spec, zones=frozenset()),
            players=players,
            event_kinds=(int(verb),),
        ),
        constraint,
        "it happened this turn",
    )


def _the_greatest(stream: Stream) -> Condition | None:
    """"You control the creature with the greatest power or tied for the
    greatest power" (of all creatures); "it has the least power or is tied for
    least power among creatures on the battlefield"."""
    if stream.accept_phrase("you control the"):
        spec = parse_object_filter(stream)
        if spec is None or not any(
            bound is not None and bound.value.kind in (ValueKind.GREATEST_AMONG, ValueKind.LEAST_AMONG)
            for bound in (spec.power, spec.toughness, spec.mana_value)
        ):
            return None
        return Condition(
            kind=ConditionKind.CONTROLS_MATCHING,
            filter=replace(spec, controller=ControllerRelation.YOU),
            constraint=NumericConstraint.at_least(1),
            text="you control the one with the greatest ...",
        )
    if not stream.accept_phrase("it has the"):
        return None
    word = stream.peek().lower
    if word not in ("greatest", "least"):
        return None
    stream.next()
    field = "power" if stream.accept("power") else "toughness" if stream.accept("toughness") else None
    if field is None or not stream.accept_phrase(f"or is tied for {word} {field} among"):
        return None
    among = parse_object_filter(stream)
    if among is None:
        return None
    value = Value(
        kind=ValueKind.GREATEST_AMONG if word == "greatest" else ValueKind.LEAST_AMONG,
        filter=among,
        operands=(Value(kind=ValueKind.POWER if field == "power" else ValueKind.TOUGHNESS, of_affected=True),),
    )
    spec = ObjectFilter(remembered=True, zones=frozenset())
    return Condition(
        kind=ConditionKind.REMEMBERED_MATCHES,
        filter=replace(spec, **{field: NumericConstraint(Comparison.EQ, value)}),
        text=f"it has the {word} {field}",
    )


def _cast_from_where(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """"You haven't cast a spell *from your hand* this turn", "you've cast a
    spell *from a graveyard* this turn": where it was cast from (CR 601.2a)."""
    # The noun reader takes "a spell from your hand" for one *in* a hand.
    zones = spec.zones - {Zone.STACK}
    if zones:
        owner = spec.owner
        if zones == {Zone.HAND} and owner is ControllerRelation.YOU:
            owner = ControllerRelation.ANY  # who cast it says whose hand
        spec = replace(spec, zones=frozenset(), cast_from=frozenset(zones), owner=owner)
    if stream.accept_phrase("from anywhere other than your hand"):
        spec = replace(spec, not_cast_from=frozenset({Zone.HAND}))
    return None if stream.at("from") else spec


def _dealt_damage(stream: Stream) -> Condition | None:
    """"An opponent was dealt 7 or more damage this turn" (Spinerock Knoll),
    "you were dealt damage this turn", "it was dealt noncombat damage this
    turn"."""
    from .clauses import _about_one_object
    from .nouns import dealt_damage_this_turn

    for who, players in (("an opponent", EACH_OPPONENT), ("a player", EACH_PLAYER), ("you", YOU)):
        if not stream.accept_phrase(who):
            continue
        if not any(stream.accept_phrase(verb) for verb in ("was dealt", "were dealt", "has been dealt", "have been dealt")):
            return None
        least = stream.accept_number()
        if least is not None and not stream.accept_phrase("or more"):
            return None
        kinds = (
            (EventKind.COMBAT_DAMAGE_DEALT,)
            if stream.accept("combat")
            else (EventKind.DAMAGE_DEALT,)
            if stream.accept("noncombat")
            else (EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT)
        )
        if not stream.accept_phrase("damage this turn"):
            return None
        value = Value(
            kind=ValueKind.PLAYER_COUNT, players=players, event_kinds=tuple(int(k) for k in kinds), constant=least or 1
        )
        return _compare(value, NumericConstraint.at_least(1), f"{who} was dealt damage this turn")
    subject = parse_object_filter(stream)
    if subject is None or not (subject.source_only or subject.remembered) or subject.designated:
        return None
    damaged = dealt_damage_this_turn(stream, that=False)
    if not damaged:
        return None
    return _about_one_object(subject, replace(subject, designated=damaged), "it was dealt damage this turn")


def _opponents_control(stream: Stream) -> Condition | None:
    """"Your opponents control eight or more lands" (Turbulent Springs): all
    of theirs together, not some one opponent's."""
    from .clauses import _condition_quantity

    if not stream.accept_phrase("your opponents control"):
        return None
    constraint = _condition_quantity(stream)
    spec = parse_object_filter(stream) if constraint is not None else None
    if spec is None or spec.count is not None or spec.up_to or spec.controller is not ControllerRelation.ANY:
        return None
    return Condition(
        kind=ConditionKind.CONTROLS_MATCHING,
        filter=replace(spec, controller=ControllerRelation.OPPONENT),
        constraint=constraint,
        text="your opponents control ...",
    )


def _differently_named(stream: Stream) -> Condition | None:
    """"You control five or more differently named lands"."""
    from .clauses import _condition_quantity

    if not stream.accept_phrase("you control"):
        return None
    constraint = _condition_quantity(stream)
    if constraint is None or not stream.accept_phrase("differently named"):
        return None
    spec = parse_object_filter(stream)
    if spec is None or spec.count is not None or spec.up_to or spec.controller is not ControllerRelation.ANY:
        return None
    value = Value(kind=ValueKind.DISTINCT_NAMES_AMONG, filter=replace(spec, controller=ControllerRelation.YOU))
    return _compare(value, constraint, "you control ... differently named ...")


def first_three_turns(stream: Stream) -> bool:
    """"[your first], second, or third turn(s) of the game", after "first"."""
    stream.skip_punct(",")
    if not stream.accept("second"):
        return False
    stream.skip_punct(",")
    return bool(stream.accept_phrase("or third turn of the game") or stream.accept_phrase("or third turns of the game"))


def _early_turn(stream: Stream) -> Condition | None:
    """"It's your first, second, or third turn of the game" (Starting Town)."""
    if not stream.accept_phrase("it's your first") or not first_three_turns(stream):
        return None
    return early_turn()


def early_turn() -> Condition:
    """One of your first three turns: your turn, and you have begun no more."""
    few = _compare(Value(kind=ValueKind.TURNS_BEGUN, players=YOU), NumericConstraint(Comparison.LE, Value.of(3)), "your third turn or earlier")
    return Condition(
        kind=ConditionKind.AND,
        operands=(Condition(kind=ConditionKind.IS_YOUR_TURN, text="it's your turn"), few),
        text="it's one of your first three turns",
    )


def _entered_or_attacked(stream: Stream) -> Condition | None:
    """"This creature entered this turn", "it attacked this turn"."""
    from .clauses import _about_one_object

    subject = parse_object_filter(stream)
    if subject is None:
        return None
    if stream.accept("entered"):
        stream.accept_phrase("the battlefield")
        narrowed = replace(subject, entered_this_turn=True)
    elif stream.accept("attacked"):
        narrowed = replace(subject, attacked_this_turn=True)
    else:
        return None
    if not stream.accept_phrase("this turn"):
        return None
    if not (subject.source_only or subject.remembered or subject.has_attached is not None):
        # "a creature entered this turn" is asked of the turn, not the board
        return None
    return _about_one_object(subject, narrowed, "it entered or attacked this turn")


# ---------------------------------------------------------------------------
# Counts
# ---------------------------------------------------------------------------


def _among(stream: Stream) -> Condition | None:
    """"There are four or more card types among cards in your graveyard"
    (delirium), "... mana values among ...", "... colors among ..."."""
    from .clauses import _condition_quantity

    stream.accept_phrase("there are")
    constraint = _condition_quantity(stream)
    if constraint is None:
        return None
    each: tuple[Value, ...] = ()
    if stream.accept_phrase("card types"):
        kind = ValueKind.CARD_TYPES_AMONG
    elif stream.accept_phrase("mana values") or stream.accept_phrase("different mana values"):
        kind, each = ValueKind.DISTINCT_AMONG, (Value(kind=ValueKind.MANA_VALUE),)
    elif stream.accept("colors"):
        kind = ValueKind.COLOURS_AMONG
    elif stream.accept_phrase("basic land types"):
        kind = ValueKind.BASIC_LAND_TYPES_AMONG
    else:
        return None
    if not stream.accept("among"):
        return None
    spec = parse_object_filter(stream)
    if spec is None or spec.count is not None:
        return None
    return _compare(Value(kind=kind, filter=spec, operands=each), constraint, "a count among ...")


#: Whose graveyard, by the words for it.
_GRAVEYARDS = (
    ("in your graveyard", ControllerRelation.YOU),
    ("in a graveyard", ControllerRelation.ANY),
)


def _a_graveyard_holds(stream: Stream) -> Condition | None:
    """"A graveyard has twenty or more cards in it" (Jace, the Perfected
    Mind), "an opponent has eight or more cards in their graveyard" said of
    any one player's (CR 404.1: each player has their own)."""
    from .clauses import _counted_filter

    if not stream.accept_phrase("a graveyard has"):
        return None
    constraint, spec = _counted_filter(stream)
    if spec is None or constraint is None or not stream.accept_phrase("in it"):
        return None
    theirs = replace(spec, zones=frozenset({Zone.GRAVEYARD}))
    return Condition(
        kind=ConditionKind.OR,
        operands=tuple(
            Condition(kind=ConditionKind.COMPARE_COUNTS, players=players, filter=theirs, constraint=constraint, text="a graveyard has that many cards in it")
            for players in (YOU, OPPONENT)
        ),
        text="a graveyard has that many cards in it",
    )


def _in_a_graveyard(stream: Stream) -> Condition | None:
    """"Seven or more cards are in your graveyard", "a creature card is in
    your graveyard", "an instant card and a sorcery card are in your
    graveyard", "there's a Lesson card in your graveyard", "this card is in
    your graveyard"."""
    from .clauses import _counted_filter

    if stream.accept_phrase("this card is in your graveyard"):
        return Condition(
            kind=ConditionKind.OBJECT_COUNT,
            filter=ObjectFilter(source_only=True, zones=frozenset({Zone.GRAVEYARD})),
            constraint=NumericConstraint.at_least(1),
            text="this card is in your graveyard",
        )

    there = bool(stream.accept("there's"))
    parts = []
    while True:
        constraint, spec = _counted_filter(stream)
        if spec is None or constraint is None:
            return None
        parts.append((constraint, spec))
        if there or not stream.accept("and"):
            break
    if not there:
        if not stream.accept("is", "are"):
            return None
        for phrase, whose in _GRAVEYARDS:
            if stream.accept_phrase(phrase):
                parts = [
                    (c, replace(s, owner=whose, zones=frozenset({Zone.GRAVEYARD})))
                    for c, s in parts
                ]
                break
        else:
            return None
    elif parts[0][1].zones != frozenset({Zone.GRAVEYARD}):
        return None
    asked = tuple(
        Condition(
            kind=ConditionKind.OBJECT_COUNT, filter=s, constraint=c, text="cards in a graveyard"
        )
        for c, s in parts
    )
    if len(asked) == 1:
        return asked[0]
    return Condition(kind=ConditionKind.AND, operands=asked, text="cards in a graveyard")


#: What a cost does to the object it uses, as the text speaks of it after.
_USED_UP = ("sacrificed", "discarded", "exiled", "tapped")
_USED_NOUNS = ("creature", "permanent", "artifact", "land", "enchantment", "card", "token")


def _what_the_cost_used(stream: Stream) -> Condition | None:
    """"If the sacrificed creature was a Human", "if the discarded card
    wasn't a land card", "if the sacrificed creature's toughness was 4 or
    greater": the object the cost used, as it last existed (CR 608.2h).
    ``object_referents`` declines it where no cost used one."""
    from .nouns import parse_comparison, parse_description

    if not stream.accept("the") or not stream.accept(*_USED_UP):
        return None
    word = stream.next().lower
    negated = False
    if word.endswith("'s") and word[:-2] in _USED_NOUNS:
        field = (
            "mana_value"
            if stream.accept_phrase("mana value")
            else next((w for w in ("power", "toughness") if stream.accept(w)), None)
        )
        if field is None or not stream.accept("was", "is"):
            return None
        bound = parse_comparison(stream)
        if bound is None:
            return None
        spec = ObjectFilter(**{field: bound})
    elif word in _USED_NOUNS:
        if word in ("creature", "land", "artifact", "enchantment"):
            stream.accept("card")
        negated = bool(stream.accept("wasn't", "isn't"))
        if not negated and not stream.accept("was", "is"):
            return None
        mark = stream.mark()
        spec = parse_object_filter(stream)
        if spec is None:
            stream.reset(mark)
            spec = parse_description(stream)
        if spec is None or spec.controller is not ControllerRelation.ANY or spec.remembered or spec.includes_players or spec.designated:
            return None
    else:
        return None
    condition = Condition(
        kind=ConditionKind.COST_PAID_MATCHES,
        filter=replace(spec, count=None, zones=frozenset()),
        text="what the cost used was ...",
    )
    return _not(condition) if negated else condition


def _library_emptied(stream: Stream) -> Condition | None:
    """"Your library has no cards in it", "that library has twenty or more
    cards in it" is not read: only yours."""
    from .clauses import _condition_quantity

    if not (stream.accept_phrase("your library has") or stream.accept_phrase("you have")):
        return None
    constraint = _condition_quantity(stream)
    if constraint is None or not stream.accept("card", "cards"):
        return None
    if not (stream.accept_phrase("in it") or stream.accept_phrase("in your library")):
        return None
    return Condition(
        kind=ConditionKind.OBJECT_COUNT,
        filter=ObjectFilter(zones=frozenset({Zone.LIBRARY}), owner=ControllerRelation.YOU),
        constraint=constraint,
        text="cards in your library",
    )


def _their_graveyard(stream: Stream) -> Condition | None:
    """"An opponent has eight or more cards in their graveyard": some one
    opponent (CR 102.3), so asked opponent by opponent."""
    from .clauses import _condition_quantity

    if stream.accept_phrase("an opponent has"):
        players, theirs = OPPONENT, "in their graveyard"
    elif stream.accept_phrase("you have"):
        players, theirs = YOU, "in your graveyard"
    else:
        return None
    constraint = _condition_quantity(stream)
    if constraint is None:
        return None
    described = ObjectFilter()
    if not stream.accept("card", "cards"):
        # "four or more creature cards in your graveyard"
        described = parse_object_filter(stream)
        if (
            described is None
            or described.count is not None
            or described.up_to
            or described.controller is not ControllerRelation.ANY
            or (described.zones and described.zones != frozenset({Zone.GRAVEYARD}))
        ):
            return None
        if described.zones and described.owner is not ControllerRelation.ANY:
            # The noun phrase read "in your graveyard" itself.
            if described.owner is not ControllerRelation.YOU or players is not YOU:
                return None
            theirs = ""
    if theirs and not stream.accept_phrase(theirs):
        return None
    return Condition(
        kind=ConditionKind.COMPARE_COUNTS,
        players=players,
        filter=replace(described, zones=frozenset({Zone.GRAVEYARD}), owner=ControllerRelation.ANY),
        constraint=constraint,
        text="cards in a graveyard",
    )


_SELF_NOUNS = (
    "creature", "permanent", "artifact", "enchantment", "land", "planeswalker",
    "equipment", "aura", "vehicle", "saga", "case",
)  # fmt: skip


def _counters_there_are(stream: Stream) -> Condition | None:
    """"There are three or more quest counters on this enchantment", "there
    is exactly one tide counter on this creature", "it had counters on it"."""
    from .clauses import _condition_quantity, _counter_word

    if not (stream.accept_phrase("there are") or stream.accept_phrase("there is")):
        return None
    constraint = _condition_quantity(stream)
    if constraint is None:
        return None
    if stream.accept("counter", "counters"):
        counter = GameObject.ANY_COUNTER
    else:
        counter = _counter_word(stream)
        if counter is None:
            return None
    about = ObjectFilter(source_only=True)
    if stream.accept_phrase("on it"):
        # "if there are twenty or more counters on it": what "it" is is
        # settled with the ability (``compile._bind_it``).
        about = ObjectFilter(remembered=True)
    elif stream.accept_phrase("on this"):
        stream.accept(*_SELF_NOUNS)
    else:
        return None
    return Condition(
        kind=ConditionKind.COUNTER_COUNT,
        filter=about,
        counter_type=counter,
        constraint=constraint,
        text="counters on this",
    )


def _poison(stream: Stream) -> Condition | None:
    """"An opponent has three or more poison counters" (corrupted), "an
    opponent is poisoned" (CR 122.1f). The value over several players is the
    largest, which answers "some one opponent has at least N"."""
    from .clauses import _condition_quantity

    if stream.accept_phrase("that player has"):
        constraint = _condition_quantity(stream)
        if constraint is None or not (stream.accept_phrase("poison counters") or stream.accept_phrase("poison counter")):
            return None
        theirs = Value(kind=ValueKind.POISON_COUNTERS, players=PlayerFilter(PlayerScope.REFERRED_PLAYER))
        return _compare(theirs, constraint, "that player has poison counters")
    if stream.accept_phrase("an opponent is poisoned"):
        constraint = NumericConstraint.at_least(1)
    elif stream.accept_phrase("an opponent has"):
        constraint = _condition_quantity(stream)
        if constraint is None or constraint.comparison is not Comparison.GE:
            return None
        if not (stream.accept_phrase("poison counters") or stream.accept_phrase("poison counter")):
            return None
    else:
        return None
    return _compare(
        Value(kind=ValueKind.POISON_COUNTERS, players=EACH_OPPONENT),
        constraint,
        "an opponent has poison counters",
    )


def _hands_compared(stream: Stream) -> Condition | None:
    """"You have more cards in hand than each opponent", "you have fewer than
    seven cards in hand"."""
    # Of several players' totals the engine takes the largest, so "an opponent
    # has more than you" is that largest against yours.
    for words, kind in (
        ("an opponent has more cards in hand than you", ValueKind.CARDS_IN_HAND),
        ("an opponent has more life than you", ValueKind.LIFE_TOTAL),
    ):
        if stream.accept_phrase(words):
            return _compare(
                Value(kind=kind, players=EACH_OPPONENT),
                NumericConstraint(Comparison.GT, Value(kind=kind, players=YOU)),
                words,
            )
    mine = Value(kind=ValueKind.CARDS_IN_HAND, players=YOU)
    if stream.accept_phrase("you have more cards in hand than each opponent"):
        return _compare(
            mine,
            NumericConstraint(
                Comparison.GT, Value(kind=ValueKind.CARDS_IN_HAND, players=EACH_OPPONENT)
            ),
            "you have more cards in hand than each opponent",
        )
    if stream.accept_phrase("you have fewer than"):
        amount = parse_value(stream)
        if amount is None or not stream.accept_phrase("cards in hand"):
            return None
        return _compare(
            mine, NumericConstraint(Comparison.LT, amount), "you have fewer than N cards in hand"
        )
    return None


def _against_starting_life(stream: Stream) -> Condition | None:
    """"Your life total is less than or equal to half your starting life
    total", "you have at least 7 life more than your starting life total",
    "an opponent's life total is less than half their starting life total"
    (CR 103.4)."""
    start = Value(kind=ValueKind.STARTING_LIFE)
    mine = Value(kind=ValueKind.LIFE_TOTAL, players=YOU)
    if stream.accept_phrase("you have at least"):
        amount = stream.accept_number()
        if amount is None:
            return None
        if stream.accept_phrase("life more than your starting life total"):
            bound = Value(kind=ValueKind.SUM, operands=(start, Value.of(amount)))
            return _compare(
                mine, NumericConstraint(Comparison.GE, bound), "your life against the starting total"
            )
        return None
    if stream.accept_phrase("your life total is"):
        whose = "your"
    elif stream.accept_phrase("an opponent's life total is"):
        whose = "their"
    else:
        return None
    for words, comparison in (
        ("greater than or equal to", Comparison.GE),
        ("less than or equal to", Comparison.LE),
        ("greater than", Comparison.GT),
        ("less than", Comparison.LT),
    ):
        if stream.accept_phrase(words):
            break
    else:
        return None
    halved = bool(stream.accept("half"))
    if not stream.accept_phrase(f"{whose} starting life total"):
        return None
    if halved:
        # Half of 40 is whole; an odd starting total would be compared as a
        # fraction, which the doubled life total is.
        start = Value(kind=ValueKind.HALF_ROUNDED_DOWN, operands=(start,))
    constraint = NumericConstraint(comparison, start)
    if whose == "your":
        return _compare(mine, constraint, "your life against the starting total")
    return Condition(
        kind=ConditionKind.LIFE,
        players=OPPONENT,
        constraint=constraint,
        text="an opponent's life against the starting total",
    )


def _top_card(stream: Stream) -> Condition | None:
    """"The top card of your library is a creature card", "... is black"."""
    from .nouns import qualifiers_only

    if not stream.accept_phrase("the top card of your library is"):
        return None
    if stream.accept("a", "an"):
        spec = parse_object_filter(stream)
    else:
        spec = qualifiers_only(stream)
    if spec is None or spec.count is not None:
        return None
    described = replace(
        ObjectFilter(),
        types_all=spec.types_all,
        types_any=spec.types_any,
        types_none=spec.types_none,
        subtypes_any=spec.subtypes_any,
        subtypes_all=spec.subtypes_all,
        colors_any=spec.colors_any,
        supertypes_all=spec.supertypes_all,
    )
    if replace(spec, zones=described.zones) != described:
        return None
    return Condition(
        kind=ConditionKind.OBJECT_COUNT,
        filter=replace(
            described,
            controller=ControllerRelation.YOU,
            zones=frozenset({Zone.LIBRARY}),
            from_top=1,
        ),
        constraint=NumericConstraint.at_least(1),
        text="the top card of your library is ...",
    )


__all__ = ["more_conditions"]


# ---------------------------------------------------------------------------
# What is there, and about this or the permanent it is attached to
# ---------------------------------------------------------------------------


def _on_the_battlefield(stream: Stream) -> Condition | None:
    """"There's another creature on the battlefield" (Shauku), "an
    enchantment is on the battlefield" (Wirecat), "there are no creatures on
    the battlefield"."""
    least = NumericConstraint.at_least(1)
    opened = False
    if stream.accept("there's") or stream.accept_phrase("there is"):
        opened = True
    elif stream.accept_phrase("there are no"):
        opened, least = True, NumericConstraint.exactly(0)
    elif not stream.at("a", "an", "another"):
        return None
    spec = parse_object_filter(stream)
    if spec is None or spec.remembered or spec.up_to or (spec.count is not None and spec.count != Value.of(1)):
        return None
    words = [token.lower for token in stream.tokens[max(0, stream.mark() - 3) : stream.mark()]]
    if opened and words != ["on", "the", "battlefield"]:
        return None
    if not opened and not stream.accept_phrase("is on the battlefield"):
        return None
    if spec.zones != frozenset({Zone.BATTLEFIELD}):
        return None
    return Condition(kind=ConditionKind.OBJECT_COUNT, filter=replace(spec, count=None), constraint=least, text="there is ... on the battlefield")


def _one_known_object(stream: Stream) -> ObjectFilter | None:
    """"this", "this creature", "enchanted creature", "equipped creature"."""
    if not stream.at("this", "enchanted", "equipped"):
        return None
    spec = parse_object_filter(stream)
    return None if spec is None or not (spec.source_only or spec.has_attached is not None) else spec


def _attacking_alone(stream: Stream) -> Condition | None:
    """"It's attacking alone" (CR 506.5): it attacks, and nothing else does."""
    spec = _one_known_object(stream)
    if spec is None or not stream.accept_phrase("is attacking alone"):
        return None
    it = Condition(
        kind=ConditionKind.CONTROLS_MATCHING, filter=replace(spec, attacking=True), constraint=NumericConstraint.at_least(1), text="it is attacking"
    )
    alone = Condition(
        kind=ConditionKind.OBJECT_COUNT, filter=ObjectFilter(attacking=True), constraint=NumericConstraint.exactly(1), text="nothing else is attacking"
    )
    return Condition(kind=ConditionKind.AND, operands=(it, alone), text="it is attacking alone")


def _prepared(stream: Stream) -> Condition | None:
    """"This creature isn't prepared" (CR 722.3a)."""
    for who in ("this creature", "this permanent", "this", "it"):
        if stream.accept_phrase(who):
            break
    else:
        if not stream.accept("it's"):
            return None
    negated = stream.accept("isn't") or stream.accept("not") or not stream.accept("is") and not stream.at("prepared")
    if not stream.accept("prepared"):
        return None
    found = Condition(kind=ConditionKind.IS_PREPARED, filter=ObjectFilter(source_only=True), text="this is prepared")
    return _not(found) if negated else found


def _one_has_the_keyword(stream: Stream) -> Condition | None:
    """"A creature you control has first strike" (Odric, Lunarch Marshal), "a
    card exiled with it has flying", "enchanted creature has vigilance": there
    is such an object, with that keyword."""
    stream.accept("a", "an", "another")
    spec = parse_object_filter(stream)
    if spec is None or spec.count is not None or not stream.accept("has"):
        return None
    words = stream.peek().lower, f"{stream.peek().lower} {stream.peek(1).lower}"
    name = next((word for word in reversed(words) if word in _BY_NAME_ALONE), None)
    if name is None or not stream.accept_phrase(name):
        return None
    if stream.at("and", "or", ",") and stream.peek(1).lower in _BY_NAME_ALONE:
        return None
    having = Value(kind=ValueKind.COUNT, filter=replace(spec, has_keyword=(*spec.has_keyword, name)))
    return _compare(having, NumericConstraint.at_least(1), f"{spec.describe()} has {name}")


def _lacks_the_keyword(stream: Stream) -> Condition | None:
    """"(If) *it doesn't have suspend*", "this creature doesn't have first
    strike", "that creature doesn't have vanishing"."""
    source = stream.accept_phrase("this creature") or stream.accept_phrase("this permanent")
    if not source and not (
        stream.accept("it") or stream.accept_phrase("that card") or stream.accept_phrase("that creature")
        or stream.accept_phrase("the exiled card")
    ):
        return None
    if not stream.accept_phrase("doesn't have"):
        return None
    name = stream.peek().lower
    two = f"{name} {stream.peek(1).lower}"
    name = two if two in _BY_NAME_ALONE else name
    if name not in _BY_NAME_ALONE and name not in ("suspend", "vanishing") or not stream.accept_phrase(name):
        return None
    if not (stream.done or stream.at(",", ".")):
        return None
    which = ObjectFilter(source_only=True) if source else ObjectFilter(remembered=True, zones=frozenset())
    which = replace(which, lacks_keyword=(name,))
    if source:
        return _compare(Value(kind=ValueKind.COUNT, filter=which), NumericConstraint.at_least(1), f"it doesn't have {name}")
    return Condition(kind=ConditionKind.REMEMBERED_MATCHES, filter=which, text=f"it doesn't have {name}")


def _not_a_token(stream: Stream) -> Condition | None:
    """"(If) this creature isn't a token" (Progenitor Mimic)."""
    if not (stream.accept("this") and stream.accept("creature", "permanent", "artifact", "enchantment")):
        return None
    if not stream.accept_phrase("isn't a token"):
        return None
    return itself_no_token()


def itself_no_token() -> Condition:
    """That the source is a card, not a token."""
    count = Value(kind=ValueKind.COUNT, filter=ObjectFilter(source_only=True, is_token=False))
    return _compare(count, NumericConstraint.at_least(1), "it isn't a token")


#: Keywords asked for by name alone: no quality (protection, landwalk) or cost (ward) to tell apart.
_BY_NAME_ALONE = frozenset({
    "changeling", "deathtouch", "defender", "double strike", "fear", "first strike", "flash", "flying", "haste", "hexproof",
    "indestructible", "infect", "intimidate", "lifelink", "menace", "prowess", "reach", "shadow", "shroud", "skulk", "trample",
    "vigilance",
})


def _parity_of_counters(stream: Stream) -> Condition | None:
    """"It has an even number of counters on it" (Sab-Sunen): none is even."""
    spec = ObjectFilter(remembered=True) if stream.accept("it") else _one_known_object(stream)
    if spec is None or not (spec.source_only or spec.remembered) or not stream.accept_phrase("has an"):
        return None
    comparison = Comparison.EVEN if stream.accept("even") else Comparison.ODD if stream.accept("odd") else None
    if comparison is None or not stream.accept_phrase("number of counters on it"):
        return None
    return Condition(
        kind=ConditionKind.COUNTER_COUNT,
        filter=spec,
        counter_type=GameObject.ANY_COUNTER,
        constraint=NumericConstraint(comparison, Value.of(0)),
        text="how many counters are on it",
    )


def _who_controls_it(stream: Stream) -> Condition | None:
    """"Another player controls enchanted creature" (Dog Umbra), "you control
    enchanted creature" (Mishra's Domination)."""
    if stream.accept_phrase("you controlled it") or stream.accept_phrase("you controlled that permanent") or stream.accept_phrase("it entered under your control"):
        # "Exile another target nonland permanent. If you controlled it, ..."
        # (Unyielding Gatekeeper): as it last was (CR 608.2h).
        return Condition(
            kind=ConditionKind.REMEMBERED_MATCHES,
            filter=ObjectFilter(remembered=True, zones=frozenset(), controller=ControllerRelation.YOU),
            text="you controlled it",
        )
    if stream.accept_phrase("another player controls") or stream.accept_phrase("an opponent controls"):
        whose = ControllerRelation.OPPONENT
    elif stream.accept_phrase("you control"):
        whose = ControllerRelation.YOU
    else:
        return None
    if not stream.at("enchanted", "equipped"):
        return None
    spec = _one_known_object(stream)
    if spec is None or spec.controller is not ControllerRelation.ANY:
        return None
    return Condition(
        kind=ConditionKind.CONTROLS_MATCHING, filter=replace(spec, controller=whose), constraint=NumericConstraint.at_least(1), text="who controls it"
    )

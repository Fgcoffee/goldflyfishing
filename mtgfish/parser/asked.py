"""Still more of what "if" and "as long as" ask, read after everything in ``conditions.py`` has had its turn.

Each reader takes the whole of one question or nothing. The engine answers them with what it already keeps: the board,
this turn's events and what they were about (``turn_objects.ts``), what was paid, and where things came from.
"""
from __future__ import annotations

from dataclasses import replace

from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.enums import Zone
from ..rules.kernel.events import EventKind
from ..rules.kernel.query import (
    YOU, Comparison, Condition, ConditionKind, ControllerRelation, NumericConstraint, ObjectFilter, PlayerFilter, PlayerScope,
    Value, ValueKind,
)
from .nouns import parse_comparison, parse_description, parse_object_filter
from .tokens import Stream

ANYONE = PlayerFilter(PlayerScope.EACH_PLAYER)
EACH_OPPONENT = PlayerFilter(PlayerScope.EACH_OPPONENT)
_IT = ObjectFilter(remembered=True, zones=frozenset())
_ONE = NumericConstraint.at_least(1)
_THIS = ("this", "this card", "this creature", "this enchantment", "this artifact", "this permanent")


def asked(stream: Stream) -> Condition | None:
    for reader in (
        _nothing_there, _not_their_turn, _life_this_turn, _where_this_is, _this_attacked, _has_so_much, _what_it_was,
        _symbols_spent, _came_from, _both_cast, _moved_this_turn, _warped, _against_that_player, _cast_elsewhere, _two_named,
        _poisoned, _without_cards,
    ):
        mark = stream.mark()
        found = reader(stream)
        if found is not None:
            return found
        stream.reset(mark)
    return None


def _compare(value: Value, constraint: NumericConstraint, text: str) -> Condition:
    return Condition(kind=ConditionKind.VALUE_COMPARE, value=value, constraint=constraint, text=text)


def _all_of(*operands: Condition, text: str = "") -> Condition:
    return Condition(kind=ConditionKind.AND, operands=operands, text=text)


def _any_of(*operands: Condition, text: str = "") -> Condition:
    return Condition(kind=ConditionKind.OR, operands=operands, text=text)


def _not(condition: Condition) -> Condition:
    return Condition(kind=ConditionKind.NOT, operands=(condition,), text=f"not {condition.text}")


def _here(stream: Stream) -> bool:
    """Whether the question ends here."""
    return stream.done or stream.at(",", ".", "and", "or")


# -- the board -------------------------------------------------------------------------------------------------------


def _nothing_there(stream: Stream) -> Condition | None:
    """"No creatures are on the battlefield" (Pestilence)."""
    if not stream.accept("no"):
        return None
    spec = parse_object_filter(stream)
    if spec is None or spec.count is not None or spec.up_to or not stream.accept_phrase("are on the battlefield"):
        return None
    return Condition(kind=ConditionKind.OBJECT_COUNT, filter=replace(spec, zones=frozenset({Zone.BATTLEFIELD})), constraint=NumericConstraint.exactly(0), text="there are none on the battlefield")


def all_different(stream: Stream) -> Condition | None:
    """"You control seven or more lands *with different names*" (The Necrobloom), "three or more creatures *with different
    powers*" (coven)."""
    from .clauses import _condition_quantity

    if not stream.accept_phrase("you control"):
        return None
    constraint = None if stream.at("a", "an") else _condition_quantity(stream)
    spec = parse_object_filter(stream) if constraint is not None else None
    if spec is None or spec.count is not None or spec.up_to or spec.controller is not ControllerRelation.ANY:
        return None
    yours = replace(spec, controller=ControllerRelation.YOU)
    if stream.accept_phrase("with different names"):
        value = Value(kind=ValueKind.DISTINCT_NAMES_AMONG, filter=yours)
    elif stream.accept_phrase("with different powers"):
        value = Value(kind=ValueKind.DISTINCT_AMONG, filter=yours, operands=(Value(kind=ValueKind.POWER),))
    else:
        return None
    return _compare(value, constraint, "you control so many different ones")


def _two_named(stream: Stream) -> Condition | None:
    """"You control creatures *named Mine Worker and Power Plant Worker*": one of each."""
    if not stream.accept_phrase("you control"):
        return None
    words = [t.lower for t in stream.tokens[stream.mark() :]]
    if len(words) < 5 or words[1] != "named" or "and" not in words:
        return None
    kind = words[0]
    singular = {"artifacts": "artifact", "creatures": "creature", "lands": "land", "enchantments": "enchantment"}.get(kind)
    rest = stream.tokens[stream.mark() + 2 :]
    if singular is None:
        return None
    end = next((i for i, t in enumerate(rest) if t.text in (",", ".") or t.lower == "instead"), len(rest))
    cut = next((i for i, t in enumerate(rest[:end]) if t.lower == "and" and 0 < i < end - 1), None)
    if cut is None:
        return None
    found = []
    for name in (rest[:cut], rest[cut + 1 : end]):
        each = Stream([*Stream.of(f"a {singular} named").tokens, *name])
        each.accept("a")
        spec = parse_object_filter(each)
        if spec is None or not each.done or not spec.named:
            return None
        found.append(Condition(kind=ConditionKind.CONTROLS_MATCHING, filter=replace(spec, controller=ControllerRelation.YOU, count=None), constraint=_ONE, text="you control one named so"))
    stream.reset(stream.mark() + 2 + end)
    return _all_of(*found, text="you control both")


def _without_cards(stream: Stream) -> Condition | None:
    """"You have no land cards in hand" (Land Grant)."""
    if not stream.accept_phrase("you have no"):
        return None
    spec = parse_object_filter(stream)
    if spec is None or spec.count is not None or not (stream.accept_phrase("in hand") or spec.zones == frozenset({Zone.HAND})):
        return None
    return Condition(kind=ConditionKind.OBJECT_COUNT, filter=replace(spec, zones=frozenset({Zone.HAND}), owner=ControllerRelation.YOU), constraint=NumericConstraint.exactly(0), text="you have none in hand")


# -- this card -------------------------------------------------------------------------------------------------------


def _is_in(*zones: Zone) -> Condition:
    return Condition(kind=ConditionKind.OBJECT_COUNT, filter=ObjectFilter(source_only=True, zones=frozenset(zones)), constraint=_ONE, text="this is there")


def _named_this(stream: Stream) -> bool:
    return any(stream.accept_phrase(words) for words in sorted(_THIS, key=len, reverse=True))


def _where_this_is(stream: Stream) -> Condition | None:
    """"This is in the command zone or on the battlefield" (eminence), "this card is suspended" (CR 702.62b), "this creature
    is in your graveyard", "this card is exiled". Where it says it is, the ability functions (CR 113.6b)."""
    if not _named_this(stream):
        return None
    for words, zones in (
        ("is in the command zone or on the battlefield", (Zone.COMMAND, Zone.BATTLEFIELD)),
        ("is in the command zone", (Zone.COMMAND,)),
        ("is in your graveyard", (Zone.GRAVEYARD,)),
        ("is exiled", (Zone.EXILE,)),
        ("is on the battlefield", (Zone.BATTLEFIELD,)),
    ):
        if stream.accept_phrase(words) and _here(stream):
            return _is_in(*zones)
    if stream.accept_phrase("is suspended"):
        time = Condition(kind=ConditionKind.COUNTER_COUNT, counter_type="time", constraint=_ONE, text="it has a time counter on it")
        return _all_of(_is_in(Zone.EXILE), time, text="this card is suspended")
    return None


def _this_attacked(stream: Stream) -> Condition | None:
    """"This creature didn't attack this turn" (Erg Raiders)."""
    if not _named_this(stream) or not stream.accept_phrase("didn't attack this turn"):
        return None
    attacked = Condition(kind=ConditionKind.CONTROLS_MATCHING, filter=ObjectFilter(source_only=True, attacked_this_turn=True), constraint=_ONE, text="this attacked this turn")
    return _not(attacked)


# -- the one spoken of -----------------------------------------------------------------------------------------------

_THE_ONE = ("that creature", "that permanent", "that card", "that spell", "that land", "that artifact", "the creature", "it")


def _the_one(stream: Stream) -> bool:
    return any(stream.accept_phrase(words) for words in _THE_ONE)


def _about(subject: ObjectFilter | None, narrowed: ObjectFilter, text: str) -> Condition:
    if subject is None:
        return Condition(kind=ConditionKind.CONTROLS_MATCHING, filter=replace(narrowed, source_only=True, remembered=False, zones=frozenset({Zone.BATTLEFIELD})), constraint=_ONE, text=text)
    return Condition(kind=ConditionKind.REMEMBERED_MATCHES, filter=narrowed, text=text)


def _has_so_much(stream: Stream) -> Condition | None:
    """"That creature *has toughness 6 or greater*", "it had mana value 3 or less", "this has power 7 or greater"."""
    subject: ObjectFilter | None = _IT
    if not _the_one(stream):
        if not _named_this(stream):
            return None
        subject = None
    if not stream.accept("has", "had"):
        return None
    for words, field in (("power", "power"), ("toughness", "toughness"), ("mana value", "mana_value")):
        if stream.accept_phrase(words):
            constraint = parse_comparison(stream)
            if constraint is None or not constraint.value.is_constant:
                return None
            return _about(subject, replace(_IT, **{field: constraint}), f"it has {words} ...")
    return None


def _what_it_was(stream: Stream) -> Condition | None:
    """"That creature *was a Goblin or Orc*", "that land was nonbasic", "that creature was a token"."""
    if not _the_one(stream):
        return None
    negated = bool(stream.accept("wasn't", "isn't"))
    if not negated and not stream.accept("was"):
        return None
    spec = parse_object_filter(stream) or parse_description(stream)
    if spec is None or not _here(stream):
        return None
    condition = Condition(kind=ConditionKind.REMEMBERED_MATCHES, filter=replace(spec, remembered=True, count=None, zones=frozenset()), text="it was ...")
    return _not(condition) if negated else condition


def _came_from(stream: Stream) -> Condition | None:
    """"It entered from your graveyard or you cast it from your graveyard" (Prized Amalgam), "one or more of them entered
    from a graveyard or was cast from a graveyard" (Celes): where a permanent came from, or was cast from (CR 400.7d)."""
    for subject in ("one or more of them", "that creature", "it", "they"):
        if stream.accept_phrase(subject):
            break
    else:
        return None
    if stream.accept_phrase("entered or were cast from a graveyard"):
        return Condition(kind=ConditionKind.REMEMBERED_MATCHES, filter=replace(_IT, entered_from=frozenset({Zone.GRAVEYARD})), text="came from a graveyard")
    for whose, place, zone, owner in (
        ("your", "graveyard", Zone.GRAVEYARD, ControllerRelation.YOU),
        ("a", "graveyard", Zone.GRAVEYARD, ControllerRelation.ANY),
        ("your", "library", Zone.LIBRARY, ControllerRelation.YOU),
        ("", "exile", Zone.EXILE, ControllerRelation.ANY),
    ):
        where = f"from {whose} {place}".replace("  ", " ")
        for cast in ("was cast", "you cast it", "were cast"):
            if stream.accept_phrase(f"entered {where} or {cast} {where}"):
                return Condition(
                    kind=ConditionKind.REMEMBERED_MATCHES,
                    filter=replace(_IT, entered_from=frozenset({zone}), owner=owner),
                    text=f"it came {where}",
                )
    return None


def among_those_that_came(trigger, effects: list[Effect]):
    """"Whenever one or more creatures you control enter, if *one or more of them* entered from a graveyard ..." (Kotis):
    asked of each that entered, so it is what the trigger looks for among them."""
    gate = effects[0] if len(effects) == 1 and effects[0].kind is EffectKind.CONDITIONAL else None
    if gate is None or gate.otherwise or gate.condition.kind is not ConditionKind.REMEMBERED_MATCHES or trigger.subject is None:
        return trigger, effects
    came = gate.condition.filter.entered_from
    if not came or gate.condition.filter != replace(_IT, entered_from=came):
        return trigger, effects
    return replace(trigger, subject=replace(trigger.subject, entered_from=came)), list(gate.children)


# -- what was paid, and for what -------------------------------------------------------------------------------------


def _symbols_spent(stream: Stream) -> Condition | None:
    """"{G}{G} was spent to cast it" (Wistfulness), "{U}{B} was spent to cast this spell" (Mythos of Brokkos)."""
    from .mana_spent import _SYMBOLS, _asked, _spell

    colors: list = []
    while stream.peek().text in _SYMBOLS:
        colors.append(_SYMBOLS[stream.next().text])
    if len(colors) < 2 or not stream.accept_phrase("was spent to cast"):
        return None
    which = _spell(stream)
    if which is None:
        return None
    parts = [
        _asked(which, Value(kind=ValueKind.MANA_SPENT, colors=color), NumericConstraint.at_least(colors.count(color)), "that mana was spent to cast it")
        for color in dict.fromkeys(colors)
    ]
    return parts[0] if len(parts) == 1 else _all_of(*parts, text="all of that mana was spent to cast it")


def _cast_elsewhere(stream: Stream) -> Condition | None:
    """"This spell was cast from anywhere other than your hand" (See the Truth)."""
    if not (stream.accept_phrase("this spell was cast") or stream.accept_phrase("this was cast")):
        return None
    cast = Condition(kind=ConditionKind.WAS_CAST, text="it was cast")
    if stream.accept_phrase("from anywhere other than your hand"):
        hand = Condition(kind=ConditionKind.CAST_FROM, keyword="hand", text="cast from hand")
        return _all_of(cast, _not(hand), text="it was cast from elsewhere")
    return cast if _here(stream) else None


# -- this turn -------------------------------------------------------------------------------------------------------


def _not_their_turn(stream: Stream) -> Condition | None:
    """"It's not their turn", "it's not that player's turn": the event's player's."""
    if stream.accept_phrase("it's not their turn") or stream.accept_phrase("it's not that player's turn"):
        return _not(Condition(kind=ConditionKind.EVENT_PLAYERS_TURN, text="it's that player's turn"))
    return None


def _life_this_turn(stream: Stream) -> Condition | None:
    """"You gained and lost life this turn", "you gained or lost life this turn", "you didn't lose life this turn"."""
    gained, lost = (
        Condition(kind=ConditionKind.EVENT_THIS_TURN, players=YOU, event_kinds=(int(kind),), text=text)
        for kind, text in ((EventKind.LIFE_GAINED, "you gained life"), (EventKind.LIFE_LOST, "you lost life"))
    )
    if stream.accept_phrase("you gained and lost life this turn"):
        return _all_of(gained, lost, text="you gained and lost life this turn")
    if stream.accept_phrase("you gained or lost life this turn"):
        return _any_of(gained, lost, text="you gained or lost life this turn")
    if stream.accept_phrase("you didn't lose life this turn"):
        return _not(lost)
    if stream.accept_phrase("you didn't gain life this turn"):
        return _not(gained)
    if stream.accept_phrase("you didn't attack with a creature this turn"):
        return _compare(_happened(EventKind.ATTACKS, ObjectFilter(zones=frozenset()), YOU), NumericConstraint.exactly(0), "you didn't attack")
    return None


def _happened(kind: EventKind, what: ObjectFilter, players: PlayerFilter) -> Value:
    return Value(kind=ValueKind.OBJECT_EVENTS_THIS_TURN, filter=replace(what, zones=frozenset()), players=players, event_kinds=(int(kind),))


def _both_cast(stream: Stream) -> Condition | None:
    """"You've cast both a creature spell and a noncreature spell this turn" (Eshki Dragonclaw)."""
    if not stream.accept_phrase("you've cast both"):
        return None
    first = parse_object_filter(stream) if stream.accept("a", "an") else None
    second = parse_object_filter(stream) if first is not None and stream.accept_phrase("and a") else None
    if second is None or not stream.accept_phrase("this turn"):
        return None
    return _all_of(*(_compare(_happened(EventKind.CAST_SPELL, replace(each, count=None), YOU), _ONE, "you cast one this turn") for each in (first, second)), text="you've cast both this turn")


def _moved_this_turn(stream: Stream) -> Condition | None:
    """"A creature card *was put into your graveyard from anywhere this turn*", "a card *left your graveyard this turn*"."""
    from .conditions import _known_afterwards

    if not (stream.accept("a", "an") or stream.accept_phrase("one or more")):
        return None
    what = parse_object_filter(stream)
    if what is None:
        return None
    what = replace(what, count=None, zones=frozenset(), owner=ControllerRelation.ANY)
    if stream.accept_phrase("left your graveyard this turn"):
        kind, players = EventKind.ZONE_CHANGE, YOU
    elif stream.accept_phrase("was put into your graveyard from anywhere this turn"):
        kind, players = EventKind.PUT_INTO_GRAVEYARD, YOU
    else:
        return None
    happened = _happened(kind, what, players)
    if kind is EventKind.ZONE_CHANGE:
        happened = replace(happened, counter_type="GRAVEYARD")  # a permanent back in its owner's hand is noted too
    return _compare(happened, _ONE, "one moved this turn") if _known_afterwards(what) else None


def _warped(stream: Stream) -> Condition | None:
    """"A spell was warped this turn" (CR 702.185c)."""
    if not stream.accept_phrase("a spell was warped this turn"):
        return None
    return _compare(_happened(EventKind.CAST_SPELL, ObjectFilter(cast_for="warp"), ANYONE), _ONE, "a spell was warped this turn")


# -- players ---------------------------------------------------------------------------------------------------------


def _against_that_player(stream: Stream) -> Condition | None:
    """"No opponent has more life than that player" (the Backgrounds), "you have more life than an opponent"."""
    they = Value(kind=ValueKind.LIFE_TOTAL, players=PlayerFilter(PlayerScope.THAT_PLAYER))
    if stream.accept_phrase("you have more life than an opponent"):
        less = _compare(they, NumericConstraint(Comparison.LT, Value(kind=ValueKind.LIFE_TOTAL, players=YOU)), "less life than you")
        fewer = PlayerFilter(PlayerScope.EACH_OPPONENT, who=less)
        return _compare(Value(kind=ValueKind.PLAYER_COUNT, players=fewer), _ONE, "you have more life than an opponent")
    if stream.accept_phrase("that opponent has more life than another of your opponents"):
        # Breena, the Demagogue: the opponent attacked.
        attacked = Value(kind=ValueKind.LIFE_TOTAL, players=PlayerFilter(PlayerScope.ATTACKED_PLAYER))
        least = Value(kind=ValueKind.LIFE_TOTAL, players=PlayerFilter(PlayerScope.EACH_OPPONENT), counter_type="the least")
        return _compare(attacked, NumericConstraint(Comparison.GT, least), "that opponent has more life than another")
    return None


def _poisoned(stream: Stream) -> Condition | None:
    """"Defending player is poisoned" (Septic Rats): one or more poison counters (CR 122.1f)."""
    if not stream.accept_phrase("defending player is poisoned"):
        return None
    return _compare(Value(kind=ValueKind.POISON_COUNTERS, players=PlayerFilter(PlayerScope.DEFENDING_PLAYER)), _ONE, "defending player is poisoned")

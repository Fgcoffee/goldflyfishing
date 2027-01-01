"""And more of what "if" and "as long as" ask, one reader to a kind of question, after ``asked``."""
from __future__ import annotations

from dataclasses import replace

from ..rules.kernel.enums import CardType, Color, Zone
from ..rules.kernel.events import EventKind
from ..rules.kernel.query import (
    YOU, Comparison, Condition, ConditionKind, ControllerRelation, NumericConstraint, ObjectFilter, PlayerFilter, PlayerScope,
    Value, ValueKind,
)
from .asked import _IT, _ONE, ANYONE, EACH_OPPONENT, _all_of, _any_of, _compare, _here, _named_this, _not, _the_one
from .nouns import parse_object_filter
from .tokens import Stream

_THEY = PlayerFilter(PlayerScope.REFERRED_PLAYER)
_AN_OPPONENT = PlayerFilter(PlayerScope.OPPONENT)
_ALL_COLORS = Color.WHITE | Color.BLUE | Color.BLACK | Color.RED | Color.GREEN
_MY = ObjectFilter(source_only=True, zones=frozenset())


def asked_more(stream: Stream) -> Condition | None:
    for reader in _READERS:
        mark = stream.mark()
        found = reader(stream)
        if found is not None and _here(stream):
            return found
        stream.reset(mark)
    return None


def _one_of(stream: Stream, *phrases: str) -> bool:
    return any(stream.accept_phrase(words) for words in sorted(phrases, key=len, reverse=True))


def _phrases(table: dict[str, Condition]):
    """A reader of whole questions, each with its answer."""
    def reader(stream: Stream) -> Condition | None:
        return next((found for words, found in table.items() if stream.accept_phrase(words) and _here(stream)), None)
    return reader


def _noun(stream: Stream) -> ObjectFilter | None:
    """A noun phrase without its number, wherever it is."""
    spec = parse_object_filter(stream)
    return None if spec is None or spec.up_to or spec.includes_players else replace(spec, count=None, zones=frozenset())


def _count(spec: ObjectFilter, constraint: NumericConstraint, text: str) -> Condition:
    return Condition(kind=ConditionKind.OBJECT_COUNT, filter=spec, constraint=constraint, text=text)


def _it_is(spec: ObjectFilter, text: str) -> Condition:
    return Condition(kind=ConditionKind.REMEMBERED_MATCHES, filter=replace(spec, remembered=True, zones=frozenset()), text=text)


def _events(kinds: tuple[EventKind, ...], what: ObjectFilter, players: PlayerFilter, *, last: bool = False, how: str = "") -> Value:
    return Value(
        kind=ValueKind.OBJECT_EVENTS_LAST_TURN if last else ValueKind.OBJECT_EVENTS_THIS_TURN,
        filter=replace(what, zones=frozenset()), players=players, event_kinds=tuple(int(k) for k in kinds), counter_type=how,
    )


def _that_many(value: Value, number: int, text: str) -> Condition:
    return _compare(value, NumericConstraint.at_least(number), text)


def _done_this_way(kind: EventKind, text: str) -> Condition:
    """Whether the resolution has done such a thing by now (CR 608.2c)."""
    return _that_many(Value(kind=ValueKind.AMOUNT_THIS_WAY, event_kinds=(int(kind),)), 1, text)


def _this_turn(kind: EventKind, players: PlayerFilter, text: str, *, last: bool = False) -> Condition:
    return Condition(kind=ConditionKind.EVENT_LAST_TURN if last else ConditionKind.EVENT_THIS_TURN, players=players, event_kinds=(int(kind),), text=text)


_DAMAGE = (EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT)
_IN_COMBAT = (EventKind.ATTACKS, EventKind.BLOCKS)
_BEARER = ObjectFilter(types_all=CardType.CREATURE, ring_bearer=True, controller=ControllerRelation.YOU)
_ENCHANTED = ObjectFilter(types_all=CardType.ENCHANTMENT, subtypes_all=("Aura",), zones=frozenset())
_EQUIPPED = ObjectFilter(types_all=CardType.ARTIFACT, subtypes_all=("Equipment",), zones=frozenset())


def _spent_alike() -> Condition:
    each = [
        Condition(kind=ConditionKind.MANA_WAS_SPENT, value=Value(kind=ValueKind.MANA_SPENT, colors=color), constraint=NumericConstraint.at_least(3), text="three of it")
        for color in (Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN)
    ]
    return _any_of(*each, text="at least three mana of the same color was spent to cast it")


_MAIN = _all_of(Condition(kind=ConditionKind.IS_MAIN_PHASE), Condition(kind=ConditionKind.IS_YOUR_TURN), text="it's your main phase")
_FIRST_SPELL = _compare(Value(kind=ValueKind.SPELLS_CAST_THIS_GAME, players=YOU), NumericConstraint.exactly(0), "you've cast no spell this game")
_ACTIVATED_OFTEN = _that_many(Value(kind=ValueKind.TIMES_ACTIVATED_THIS_TURN), 4, "this ability has been activated four or more times this turn")
_TO_HAND = _done_this_way(EventKind.PUT_INTO_HAND, "a card was put into your hand this way")
_CAST = _done_this_way(EventKind.CAST_SPELL, "you cast a spell this way")
_EXCESS = _done_this_way(EventKind.EXCESS_DAMAGE, "excess damage was dealt this way")
_LAND_PLAYED = _this_turn(EventKind.LAND_PLAYED, YOU, "you played a land this turn")
_ATTACKERS = ObjectFilter(types_all=CardType.CREATURE, attacking=True)

_NAMESAKE = _that_many(Value(kind=ValueKind.SPELLS_CAST_THIS_GAME, players=YOU, counter_type="others named this"), 1, "you've cast another spell with this name this game")

_WHOLE = _phrases({
    "you've cast another spell named this this game": _NAMESAKE,
    # players
    "an opponent is the monarch": Condition(kind=ConditionKind.IS_MONARCH, players=EACH_OPPONENT, text="an opponent is the monarch"),
    "that player is the monarch": Condition(kind=ConditionKind.IS_MONARCH, players=_THEY, text="that player is the monarch"),
    "no opponent has more life than that player": _compare(
        # several players give the largest
        Value(kind=ValueKind.LIFE_TOTAL, players=EACH_OPPONENT), NumericConstraint(Comparison.LE, Value(kind=ValueKind.LIFE_TOTAL, players=_THEY)), "no opponent has more life than that player",
    ),
    "the player is your opponent and has four or more cards in hand": _all_of(
        _not(Condition(kind=ConditionKind.IS_YOUR_TURN, text="it's your end step")),
        _that_many(Value(kind=ValueKind.CARDS_IN_HAND, players=_THEY), 4, "that player has four or more cards in hand"),
        text="the player is your opponent and has four or more cards in hand",
    ),
    "you're the defending player": _it_is(ObjectFilter(attacking=True, attacks="you or yours"), "you're the defending player"),
    "you don't control a Ring-bearer": _count(_BEARER, NumericConstraint.exactly(0), "you don't control a Ring-bearer"),
    # a choice made when the Ring tempts you, of a creature you control if you have one (CR 701.54a)
    "you chose a creature other than this as your Ring-bearer": _count(replace(_BEARER, other_than_source=True), _ONE, "your Ring-bearer is another creature"),
    "you control no permanents other than this enchantment and have no cards in hand": _all_of(
        _count(ObjectFilter(controller=ControllerRelation.YOU, other_than_source=True), NumericConstraint.exactly(0), "you control no other permanents"),
        _compare(Value(kind=ValueKind.CARDS_IN_HAND, players=YOU), NumericConstraint.exactly(0), "you have no cards in hand"),
        text="you control no permanents other than this and have no cards in hand",
    ),
    "all nonland permanents you control are white": _count(
        ObjectFilter(types_none=CardType.LAND, colors_none=Color.WHITE, controller=ControllerRelation.YOU), NumericConstraint.exactly(0), "you control no nonland permanent that isn't white",
    ),
    "there are five basic land types among lands you control": _compare(
        Value(kind=ValueKind.BASIC_LAND_TYPES_AMONG, filter=ObjectFilter(types_all=CardType.LAND, controller=ControllerRelation.YOU)), NumericConstraint.at_least(5), "there are five basic land types among lands you control",
    ),
    "exactly one creature is attacking": _count(_ATTACKERS, NumericConstraint.exactly(1), "exactly one creature is attacking"),
    "two or more of those creatures are attacking you and/or planeswalkers you control": _count(
        replace(_ATTACKERS, attacks="you or yours"), NumericConstraint.at_least(2), "two or more of them are attacking you or yours",
    ),
    "three or more creatures are attacking": _count(_ATTACKERS, NumericConstraint.at_least(3), "three or more creatures are attacking"),
    "four or more creatures are attacking": _count(_ATTACKERS, NumericConstraint.at_least(4), "four or more creatures are attacking"),
    "they attacked you and or a planeswalker you control": _count(replace(_ATTACKERS, attacks="you or yours"), _ONE, "one of them attacks you or a planeswalker you control"),
    "it isn't your main phase": _not(_MAIN),
    "you cast it during your main phase": _all_of(Condition(kind=ConditionKind.WAS_CAST, text="it was cast"), *_MAIN.operands, text="you cast it during your main phase"),
    # this turn, and the one before
    "an opponent searched their library this turn": _this_turn(EventKind.SEARCHED_LIBRARY, _AN_OPPONENT, "an opponent searched their library this turn"),
    "you didn't play a land this turn": _not(_LAND_PLAYED),
    "you lost life last turn": _this_turn(EventKind.LIFE_LOST, YOU, "you lost life last turn", last=True),
    "an opponent lost life last turn": _this_turn(EventKind.LIFE_LOST, _AN_OPPONENT, "an opponent lost life last turn", last=True),
    "an opponent was dealt noncombat damage last turn": _that_many(_events((EventKind.DAMAGE_DEALT,), ObjectFilter(), EACH_OPPONENT, last=True), 1, "an opponent was dealt noncombat damage last turn"),
    "your team gained life this turn": _this_turn(EventKind.LIFE_GAINED, YOU, "your team gained life this turn"),
    "one or more cards were put into exile this turn": _this_turn(EventKind.PUT_INTO_EXILE, ANYONE, "a card was put into exile this turn"),
    "a creature or planeswalker an opponent controlled was dealt excess damage this turn": _this_turn(EventKind.EXCESS_DAMAGE, _AN_OPPONENT, "one an opponent controlled was dealt excess damage this turn"),
    "a permanent was put into your hand from the battlefield this turn": _that_many(_events((EventKind.ZONE_CHANGE,), ObjectFilter(), YOU, how="BATTLEFIELD"), 1, "a permanent was put into your hand this turn"),
    "a permanent was returned to your hand from the battlefield this turn": _that_many(_events((EventKind.ZONE_CHANGE,), ObjectFilter(), YOU, how="BATTLEFIELD"), 1, "a permanent was put into your hand this turn"),
    "you put a counter on a creature this turn": _that_many(_events((EventKind.PUT_A_COUNTER,), ObjectFilter(types_all=CardType.CREATURE), YOU), 1, "you put a counter on a creature this turn"),
    "you put a counter on this creature this turn": _that_many(_events((EventKind.PUT_A_COUNTER,), _MY, YOU), 1, "you put a counter on this creature this turn"),
    "a +1/+1 counter was put on a permanent under your control this turn": _that_many(_events((EventKind.COUNTER_ADDED,), ObjectFilter(), YOU, how="+1/+1"), 1, "a +1/+1 counter was put on a permanent under your control this turn"),
    "you've played a land or cast a spell this turn from anywhere other than your hand": _that_many(
        _events((EventKind.LAND_PLAYED, EventKind.CAST_SPELL), ObjectFilter(), YOU, how="not HAND"), 1, "you've played a card from elsewhere this turn",
    ),
    "you didn't play a card from exile this turn": _compare(
        _events((EventKind.LAND_PLAYED, EventKind.CAST_SPELL), ObjectFilter(), YOU, how="EXILE"), NumericConstraint.exactly(0), "you didn't play a card from exile this turn",
    ),
    "a Pirate and a Vehicle attacked this combat": _all_of(
        *(_that_many(_events((EventKind.ATTACKS,), ObjectFilter(subtypes_all=(name,)), ANYONE, how="this combat"), 1, f"a {name} attacked this combat") for name in ("Pirate", "Vehicle")),
        text="a Pirate and a Vehicle attacked this combat",
    ),
    "this ability has been activated four or more times this turn": _ACTIVATED_OFTEN,
    "you haven't added mana with this ability this turn": _not(Condition(kind=ConditionKind.NOTED_THIS_TURN, keyword="added mana", text="you've added mana with this ability this turn")),
    "this spell is the first spell you've cast this game": _FIRST_SPELL,
    "it isn't being declared as an attacker": _not(Condition(kind=ConditionKind.TAPPED_BY_ATTACKING, text="it's being declared as an attacker")),
    "it wasn't put onto the battlefield with this ability": _not(_it_is(ObjectFilter(designated="put there by this"), "it was put onto the battlefield with this ability")),
    # what was paid
    "at least three mana of the same color was spent to cast it": _spent_alike(),
    "at least three mana of the same color was spent to cast this spell": _spent_alike(),
    "the sacrificed creature was suspected": Condition(kind=ConditionKind.COST_PAID_MATCHES, filter=ObjectFilter(designated="suspected", zones=frozenset()), text="the sacrificed creature was suspected"),
    "they were cast using web-slinging": Condition(kind=ConditionKind.ALTERNATIVE_COST_PAID, keyword="web-slinging", text="its web-slinging cost was paid"),
    "it was kicked twice": Condition(kind=ConditionKind.WAS_KICKED, keyword="kicker twice", text="it was kicked twice"),
    # this way
    "you didn't put a card into your hand this way": _not(_TO_HAND),
    "you don't put a card into your hand this way": _not(_TO_HAND),
    "you put no cards into your hand this way": _not(_TO_HAND),
    "you didn't put a card onto the battlefield this way": _not(_done_this_way(EventKind.ENTERS_BATTLEFIELD, "a card was put onto the battlefield this way")),
    "you didn't create a token this way": _not(_done_this_way(EventKind.TOKEN_CREATED, "you created a token this way")),
    "you search your library this way": _done_this_way(EventKind.SEARCHED_LIBRARY, "you searched your library this way"),
    "you don't cast it": _not(_CAST),
    "you don't cast it this way": _not(_CAST),
    "you don't cast that card this way": _not(_CAST),
    "you lost life this way": _that_many(Value(kind=ValueKind.AMOUNT_THIS_WAY, event_kinds=(int(EventKind.LIFE_LOST),), counter_type="by you"), 1, "you lost life this way"),
    "a creature you controlled was destroyed this way": _it_is(ObjectFilter(types_all=CardType.CREATURE, controller=ControllerRelation.YOU, this_way="destroyed"), "a creature you controlled was destroyed this way"),
    "a permanent you controlled or a token was destroyed this way": _it_is(
        ObjectFilter(this_way="destroyed", any_of=(ObjectFilter(controller=ControllerRelation.YOU, zones=frozenset()), ObjectFilter(is_token=True, zones=frozenset()))), "one you controlled or a token was destroyed this way",
    ),
    "you control a Squirrel or returned a Squirrel card to your hand this way": _any_of(
        _count(ObjectFilter(subtypes_all=("Squirrel",), controller=ControllerRelation.YOU), _ONE, "you control a Squirrel"),
        _all_of(_TO_HAND, _it_is(ObjectFilter(subtypes_all=("Squirrel",)), "it's a Squirrel card"), text="you returned a Squirrel card to your hand this way"),
        text="you control a Squirrel or returned a Squirrel card to your hand this way",
    ),
    "there were three or more card types among the sacrificed permanents": _that_many(
        Value(kind=ValueKind.CARD_TYPES_AMONG, filter=replace(_IT, this_way="sacrificed")), 3, "three card types among the sacrificed permanents",
    ),
    "this creature deals damage to you this way": _done_this_way(EventKind.DAMAGED_PLAYER, "it deals damage to you this way"),
    "it deals damage to you this way": _done_this_way(EventKind.DAMAGED_PLAYER, "it deals damage to you this way"),
    "this creature is destroyed this way": _it_is(ObjectFilter(this_way="destroyed"), "this creature is destroyed this way"),
    "excess damage was dealt this way": _EXCESS,
    "excess damage was dealt to a permanent this way": _EXCESS,
    "excess damage was dealt to a creature this way": _EXCESS,
    "excess damage was dealt to that creature this way": _EXCESS,
    "the creature the opponent controls is dealt excess damage this way": _that_many(
        Value(kind=ValueKind.AMOUNT_THIS_WAY, event_kinds=(int(EventKind.EXCESS_DAMAGE),), players=EACH_OPPONENT), 1, "an opponent's creature is dealt excess damage this way",
    ),
    "a player is dealt damage this way": _done_this_way(EventKind.DAMAGED_PLAYER, "a player is dealt damage this way"),
    "the result is equal to or less than the number of Robots you control": _compare(
        Value(kind=ValueKind.DIE_ROLL_RESULT),
        NumericConstraint(Comparison.LE, Value(kind=ValueKind.COUNT, filter=ObjectFilter(subtypes_all=("Robot",), controller=ControllerRelation.YOU))), "the result is at most the number of Robots you control",
    ),
    "a land entered the battlefield under your control this turn and you control a prime number of lands": _all_of(
        _that_many(_events((EventKind.ENTERS_BATTLEFIELD,), ObjectFilter(types_all=CardType.LAND), YOU), 1, "a land entered under your control this turn"),
        _any_of(*(_count(ObjectFilter(types_all=CardType.LAND, controller=ControllerRelation.YOU), NumericConstraint.exactly(n), f"you control {n} lands") for n in range(2, 200) if all(n % d for d in range(2, n))), text="you control a prime number of lands"),
        text="a land entered under your control this turn and you control a prime number of lands",
    ),
    # this card
    "this creature didn't attack or come under your control this turn": _not(_any_of(
        _count(ObjectFilter(source_only=True, attacked_this_turn=True), _ONE, "this attacked this turn"),
        _count(ObjectFilter(source_only=True, arrived_since_last_turn=True), _ONE, "this came under your control this turn"),
        text="this attacked or came under your control this turn",
    )),
    "this is in your graveyard or on the battlefield": _count(ObjectFilter(source_only=True, zones=frozenset({Zone.GRAVEYARD, Zone.BATTLEFIELD})), _ONE, "this is there"),
    "this card is exiled with an egg counter on it": _all_of(
        _count(ObjectFilter(source_only=True, zones=frozenset({Zone.EXILE})), _ONE, "this is exiled"),
        Condition(kind=ConditionKind.COUNTER_COUNT, counter_type="egg", constraint=_ONE, text="it has an egg counter on it"),
        text="this card is exiled with an egg counter on it",
    ),
    "this creature didn't enter the battlefield this turn": _not(_count(ObjectFilter(source_only=True, entered_this_turn=True), _ONE, "this entered this turn")),
    "this creature is saddled": Condition(kind=ConditionKind.IS_SADDLED, text="this creature is saddled"),
    "this card is the only creature card in your graveyard": _all_of(
        _count(ObjectFilter(source_only=True, zones=frozenset({Zone.GRAVEYARD})), _ONE, "this is in your graveyard"),
        _count(ObjectFilter(types_all=CardType.CREATURE, zones=frozenset({Zone.GRAVEYARD}), owner=ControllerRelation.YOU), NumericConstraint.exactly(1), "it's the only creature card there"),
        text="this card is the only creature card in your graveyard",
    ),
    "this creature dealt damage to an opponent this turn": _that_many(_events(_DAMAGE, _MY, EACH_OPPONENT), 1, "this dealt damage to an opponent this turn"),
    "it dealt combat damage to a player this turn": _that_many(_events((EventKind.COMBAT_DAMAGE_DEALT,), _MY, ANYONE), 1, "this dealt combat damage to a player this turn"),
    "this creature attacked or blocked this turn": _that_many(_events(_IN_COMBAT, _MY, ANYONE), 1, "this attacked or blocked this turn"),
    "this creature attacked or blocked this combat": _that_many(_events(_IN_COMBAT, _MY, ANYONE, how="this combat"), 1, "this attacked or blocked this combat"),
    "this Vehicle attacked or blocked this combat": _that_many(_events(_IN_COMBAT, _MY, ANYONE, how="this combat"), 1, "this attacked or blocked this combat"),
    # the cards exiled with it
    "cards with five or more different mana values are exiled with this": _that_many(
        Value(kind=ValueKind.DISTINCT_AMONG, filter=ObjectFilter(linked_to_source=True, zones=frozenset({Zone.EXILE})), operands=(Value(kind=ValueKind.MANA_VALUE),)), 5, "five different mana values are exiled with it",
    ),
    "the result is greater than the damage dealt or the result is 12": _any_of(
        _compare(Value(kind=ValueKind.DIE_ROLL_RESULT), NumericConstraint(Comparison.GT, Value(kind=ValueKind.EVENT_AMOUNT)), "the result is greater than the damage dealt"),
        _compare(Value(kind=ValueKind.DIE_ROLL_RESULT), NumericConstraint.exactly(12), "the result is 12"),
        text="the result is greater than the damage dealt or the result is 12",
    ),
})


def _in_all_graveyards(stream: Stream) -> Condition | None:
    """"There are ten or more creature cards total in all graveyards" (Avatar of Woe), "there are thirty or more counters
    among artifacts and creatures you control" (Lux Artillery)."""
    if not stream.accept_phrase("there are"):
        return None
    number = stream.accept_number()
    if number is None or not stream.accept_phrase("or more"):
        return None
    if stream.accept_phrase("counters among"):
        spec = parse_object_filter(stream)
        if spec is None or spec.count is not None:
            return None
        return _that_many(Value(kind=ValueKind.COUNTERS, filter=spec), number, "there are that many counters among them")
    spec = _noun(stream)
    if spec is None or not stream.accept_phrase("total in all graveyards"):
        return None
    return _count(replace(spec, zones=frozenset({Zone.GRAVEYARD})), NumericConstraint.at_least(number), "that many in all graveyards")


def _alike(stream: Stream) -> Condition | None:
    """"You control eight or more artifacts with the same name as one another" (Mechanized Production), "two cards that share
    a color were milled this way" (Grindstone), "two or more of those cards have the same name" (Scalpelexis)."""
    if stream.accept_phrase("two or more of those cards have the same name"):
        return _that_many(Value(kind=ValueKind.MOST_ALIKE_AMONG, filter=replace(_IT, remembered=True), counter_type="name"), 2, "two of them have the same name")
    if stream.accept_phrase("you control"):
        number = stream.accept_number()
        spec = parse_object_filter(stream) if number is not None and stream.accept_phrase("or more") else None
        if spec is None or spec.count is not None or not stream.accept_phrase("with the same name as one another"):
            return None
        return _that_many(Value(kind=ValueKind.MOST_ALIKE_AMONG, filter=replace(spec, controller=ControllerRelation.YOU), counter_type="name"), number, "that many have the same name")
    if not stream.accept("two"):
        return None
    spec = _noun(stream)
    if spec is None or not stream.accept_phrase("that share"):
        return None
    how = next((how for words, how in (("a color", "color"), ("a card type", "card type"), ("all their card types", "all card types")) if stream.accept_phrase(words)), None)
    if how is None or not stream.accept_phrase("were milled this way"):
        return None
    return _that_many(Value(kind=ValueKind.MOST_ALIKE_AMONG, filter=replace(spec, remembered=True, this_way="milled"), counter_type=how), 2, f"two of them share {how}")


def _had_enter(stream: Stream) -> Condition | None:
    """"An opponent *had two or more creatures enter the battlefield under their control this turn*" (the Traps), "you had
    another creature enter the battlefield under your control last turn" (Ephara), "an opponent had three or more cards put
    into their graveyard from anywhere this turn" (Ravenous Trap): one opponent, all of them."""
    yours = stream.accept_phrase("you had")
    if not yours and not stream.accept_phrase("an opponent had"):
        return None
    number = stream.accept_number() if not stream.at("a", "an", "another") else 1
    if number is None or (number > 1 and not stream.accept_phrase("or more")):
        return None
    spec = _noun(stream)
    if spec is None:
        return None
    whose = "your" if yours else "their"
    if _one_of(stream, f"enter the battlefield under {whose} control", f"enter under {whose} control"):
        kind = EventKind.ENTERS_BATTLEFIELD
    elif stream.accept_phrase(f"put into {whose} graveyard from anywhere"):
        kind, spec = EventKind.PUT_INTO_GRAVEYARD, replace(spec, is_token=False)
    else:
        return None
    last = stream.accept_phrase("last turn")
    if not last and not stream.accept_phrase("this turn"):
        return None
    if yours:
        return _that_many(_events((kind,), spec, YOU, last=last), number, "you had that many")
    they = _that_many(_events((kind,), spec, PlayerFilter(PlayerScope.THAT_PLAYER), last=last), number, "they had that many")
    return _that_many(Value(kind=ValueKind.PLAYER_COUNT, players=PlayerFilter(PlayerScope.EACH_OPPONENT, who=they)), 1, "an opponent had that many")


def _one_did(stream: Stream) -> Condition | None:
    """"A creature *entered the battlefield under an opponent's control this turn*" (Lictor), "a creature died under an
    opponent's control this turn", "an enchantment was put into your graveyard from the battlefield this turn", "a player was
    dealt combat damage by a Zombie this turn", "an opponent cast a blue and/or black spell this turn"."""
    if stream.accept_phrase("a player was dealt combat damage by"):
        spec = _noun(stream)
        if spec is None or not stream.accept_phrase("this turn"):
            return None
        return _that_many(_events((EventKind.COMBAT_DAMAGE_DEALT,), spec, ANYONE), 1, "a player was dealt combat damage by one this turn")
    if stream.accept_phrase("an opponent cast a blue and or black spell this turn"):
        return _that_many(_events((EventKind.CAST_SPELL,), ObjectFilter(colors_any=Color.BLUE | Color.BLACK), EACH_OPPONENT), 1, "an opponent cast one this turn")
    if not stream.at("a", "an", "one"):
        return None
    stream.accept_phrase("one or more")
    spec = _noun(stream)
    if spec is None:
        return None
    yours, spec = spec.controller is ControllerRelation.YOU, replace(spec, controller=ControllerRelation.ANY, owner=ControllerRelation.ANY)
    if spec.face_down and stream.accept_phrase("entered the battlefield under your control this turn"):
        return _that_many(_events((EventKind.ENTERS_BATTLEFIELD,), replace(spec, face_down=None), YOU, how="face down"), 1, "one entered face down this turn")
    stream.accept_phrase("you controlled")
    if stream.tokens[stream.pos - 1].lower == "controlled":
        yours = True
    for words, kind, players, how in (
        ("entered the battlefield under an opponent's control this turn", EventKind.ENTERS_BATTLEFIELD, EACH_OPPONENT, ""),
        ("entered under an opponent's control this turn", EventKind.ENTERS_BATTLEFIELD, EACH_OPPONENT, ""),
        ("died under an opponent's control this turn", EventKind.DIES, EACH_OPPONENT, ""),
        ("was put into your graveyard from the battlefield this turn", EventKind.PUT_INTO_GRAVEYARD, YOU, "BATTLEFIELD"),
        ("was put into a graveyard from the battlefield this turn", EventKind.DIES, YOU if yours else ANYONE, ""),
    ):
        if stream.accept_phrase(words):
            return _that_many(_events((kind,), spec, players, how=how), 1, "one did this turn")
    return None


def _how_many_more(stream: Stream) -> Condition | None:
    """"An opponent controls at least four more creatures than you" (Avatar of Might), "an opponent has at least four more
    cards in hand than you", "you control more creatures than each other player" (Advice from the Fae)."""
    if stream.accept_phrase("an opponent has at least"):
        number = stream.accept_number()
        if number is None or not stream.accept_phrase("more cards in hand than you"):
            return None
        mine = Value(kind=ValueKind.SUM, operands=(Value(kind=ValueKind.CARDS_IN_HAND, players=YOU), Value.of(number)))
        return _compare(Value(kind=ValueKind.CARDS_IN_HAND, players=EACH_OPPONENT), NumericConstraint(Comparison.GE, mine), "an opponent has that many more cards in hand")
    at_least = stream.accept_phrase("an opponent controls at least")
    if not at_least and not stream.accept_phrase("you control more"):
        return None
    number = stream.accept_number() if at_least else 0
    if number is None or (at_least and not stream.accept("more")):
        return None
    spec = parse_object_filter(stream)
    if spec is None or spec.count is not None or spec.controller is not ControllerRelation.ANY:
        return None
    mine = Value(kind=ValueKind.COUNT, filter=replace(spec, controller=ControllerRelation.YOU))
    if at_least:
        return stream.accept_phrase("than you") and Condition(
            kind=ConditionKind.COMPARE_COUNTS, filter=spec, players=_AN_OPPONENT, constraint=NumericConstraint(Comparison.GE, Value(kind=ValueKind.SUM, operands=(mine, Value.of(number)))), text="an opponent controls that many more",
        ) or None
    if not stream.accept_phrase("than each other player"):
        return None
    return _not(Condition(kind=ConditionKind.COMPARE_COUNTS, filter=spec, players=_AN_OPPONENT, constraint=NumericConstraint(Comparison.GE, mine), text="an opponent controls as many"))


# -- the one spoken of -----------------------------------------------------------------------------------------------

_KEYWORDS = ("decayed", "madness", "mutate", "unearth", "toxic", "rampage")


def _of_that_one(stream: Stream) -> Condition | None:
    """"It didn't have decayed" (Wilhelt), "that creature has toxic", "that spell was all colors" (Jenson), "that target is
    white and/or blue", "you control that creature", "it was enchanted or equipped" (Koll), "that creature wasn't dealt damage
    this turn" (Faller's Faithful), "that creature's power is greater than this creature's" (Pelt Collector)."""
    for words, whose in (
        ("you control that creature", ControllerRelation.YOU), ("you controlled that creature", ControllerRelation.YOU),
        ("you controlled that artifact", ControllerRelation.YOU), ("an opponent controls that creature", ControllerRelation.OPPONENT),
    ):
        if stream.accept_phrase(words):
            return _it_is(ObjectFilter(controller=whose), words)
    if stream.accept_phrase("you control neither creature"):
        return _not(_it_is(ObjectFilter(controller=ControllerRelation.YOU), "you control one of them"))
    if stream.accept_phrase("that target is white and or blue"):
        return _it_is(ObjectFilter(colors_any=Color.WHITE | Color.BLUE), "that target is white and/or blue")
    if stream.accept_phrase("that creature was cast for its warp cost"):
        return _it_is(ObjectFilter(cast_for="warp"), "it was cast for its warp cost")
    if _one_of(stream, "that creature's power is greater than this creature's", "its power is greater than this creature's"):
        return _it_is(ObjectFilter(power=NumericConstraint(Comparison.GT, Value(kind=ValueKind.POWER))), "its power is greater than this creature's")
    if stream.accept_phrase("its power was different from its base power"):
        return _it_is(ObjectFilter(designated="off its base power"), "its power was different from its base power")
    if stream.accept_phrase("that card has the chosen name"):
        return _it_is(ObjectFilter(of_chosen_name=True), "that card has the chosen name")
    if stream.accept_phrase("they were a creature"):
        return _it_is(ObjectFilter(types_all=CardType.CREATURE), "they were a creature")
    token = stream.accept_phrase("the token")
    if not token and not _the_one(stream):
        # "it's"
        if not stream.accept("it's"):
            return None
        return _is_adorned(stream)
    if stream.accept_phrase("isn't a creature") and token:
        return _not(_it_is(ObjectFilter(types_all=CardType.CREATURE), "the token is a creature"))
    if stream.accept("has", "had", "doesn't", "didn't"):
        negated = stream.tokens[stream.pos - 1].lower in ("doesn't", "didn't")
        if negated and not stream.accept("have"):
            return None
        for name in _KEYWORDS:
            if stream.accept(name):
                return _it_is(ObjectFilter(**{"lacks_keyword" if negated else "has_keyword": (name,)}), f"it has {name}")
        if not negated and _one_of(stream, "greater power or toughness than this creature", "greater power or toughness than this"):
            more = [_it_is(ObjectFilter(**{field: NumericConstraint(Comparison.GT, Value(kind=kind))}), f"its {field} is greater") for field, kind in (("power", ValueKind.POWER), ("toughness", ValueKind.TOUGHNESS))]
            return _any_of(*more, text="it has greater power or toughness than this creature")
        return None
    if stream.accept_phrase("wasn't dealt damage this turn"):
        return _not(_it_is(ObjectFilter(designated="dealt damage this turn"), "it was dealt damage this turn"))
    if stream.accept_phrase("wasn't sacrificed"):
        return _not(_it_is(ObjectFilter(designated="sacrificed"), "it was sacrificed"))
    if stream.accept_phrase("is on the battlefield"):
        return None
    if stream.accept("was", "is"):
        if stream.accept_phrase("all colors"):
            return _it_is(ObjectFilter(colors_all=_ALL_COLORS), "it was all colors")
        if stream.accept("historic"):
            return _it_is(parse_object_filter(Stream.of("historic permanent")), "it was historic")
        if stream.accept_phrase("1/1"):
            one = NumericConstraint.exactly(1)
            return _it_is(ObjectFilter(power=one, toughness=one), "it is 1/1")
        if stream.tokens[stream.pos - 2].lower == "spell" and stream.accept_phrase("kicked"):
            from .triggers import _KICKED

            return _KICKED
        return _is_adorned(stream)
    return None


def _is_adorned(stream: Stream) -> Condition | None:
    """"(It was) enchanted or equipped", "(it's) an enchanted creature or enchantment creature"."""
    if stream.accept_phrase("enchanted or equipped"):
        return _it_is(ObjectFilter(any_of=tuple(ObjectFilter(has_attached=each, zones=frozenset()) for each in (_ENCHANTED, _EQUIPPED))), "it's enchanted or equipped")
    if stream.accept_phrase("an enchanted creature or enchantment creature"):
        creature = ObjectFilter(types_all=CardType.CREATURE, zones=frozenset())
        return _it_is(ObjectFilter(any_of=(replace(creature, has_attached=_ENCHANTED), replace(creature, types_all=CardType.CREATURE | CardType.ENCHANTMENT))), "it's enchanted or an enchantment")
    return None


def _was_dealt_so_much(stream: Stream) -> Condition | None:
    """"4 or more damage was dealt to it this turn" (the Zuberas)."""
    number = stream.accept_number()
    if number is None or not stream.accept_phrase("or more damage was dealt to it this turn"):
        return None
    return _it_is(ObjectFilter(designated=f"dealt {number} damage this turn"), "that much damage was dealt to it this turn")


def _still_there(stream: Stream) -> Condition | None:
    """"When this creature enters, if *it's on the battlefield*, it deals damage ..." (Stalking Yeti). Said last, of
    something else: "destroy that artifact if it's on the battlefield"."""
    if stream.accept_phrase("it's on the battlefield") and stream.peek().text == ",":
        return _count(ObjectFilter(source_only=True), _ONE, "this is on the battlefield")
    return None


def _as_a_team(stream: Stream) -> Condition | None:
    """"Your team controls another Warrior": you, where nobody has teammates (CR 102.2)."""
    if not stream.accept_phrase("your team controls"):
        return None
    said = [t.text for t in stream.tokens[stream.mark() :]]
    end = next((i for i, t in enumerate(said) if t in (",", ".")), len(said))
    stream.reset(stream.mark() + end)
    return _whole("you control " + " ".join(said[:end]))


def _paid_with(stream: Stream) -> Condition | None:
    """"An outlaw *was sacrificed this way*" (Boneyard Desecrator), "you sacrificed an Angel this way" (Shilgengar): what the
    cost used (CR 608.2h). An instruction that sacrifices is read by ``_if_it_happened``, as it comes first."""
    yours = stream.accept_phrase("you sacrificed")
    spec = _noun(stream) if stream.at("a", "an") else None
    if spec is None or not stream.accept_phrase("this way" if yours else "was sacrificed this way"):
        return None
    return Condition(kind=ConditionKind.COST_PAID_MATCHES, filter=spec, text="one was sacrificed to pay for it")


def _tougher_than_strong(stream: Stream) -> Condition | None:
    """"You control three or more creatures that each have toughness greater than their power" (Catapult Fodder)."""
    if not stream.accept_phrase("you control three or more creatures that each have toughness greater than their power"):
        return None
    found = _whole("you control three or more creatures with toughness greater than their power")
    return found or _whole("you control three or more creatures with toughness greater than its power")


def _not_kicked(stream: Stream) -> Condition | None:
    """"It wasn't kicked" (Sphinx of Lost Truths), "this creature wasn't kicked" (Skizzik)."""
    if not (_named_this(stream) or stream.accept("it")) or not stream.accept_phrase("wasn't kicked"):
        return None
    return _not(Condition(kind=ConditionKind.WAS_KICKED, text="it was kicked"))


# -- what it is attached to ------------------------------------------------------------------------------------------


def _of_the_enchanted(stream: Stream) -> Condition | None:
    """"Enchanted creature's power is 4 or greater" (Arachnus Web), "enchanted creature has toxic" (Maze's Mantle)."""
    from .nouns import parse_comparison

    if not stream.accept("enchanted", "equipped"):
        return None
    spec = ObjectFilter(types_all=CardType.CREATURE, has_attached=ObjectFilter(source_only=True))
    if stream.accept_phrase("creature's power is"):
        constraint = parse_comparison(stream)
        return None if constraint is None or not constraint.value.is_constant else _count(replace(spec, power=constraint), _ONE, "its power is ...")
    if stream.accept_phrase("creature has toxic"):
        return _count(replace(spec, has_keyword=("toxic",)), _ONE, "it has toxic")
    return None


def _counters_here(stream: Stream) -> Condition | None:
    """"This artifact has loyalty counters on it" (Gatewatch Beacon)."""
    if not _named_this(stream) or not stream.accept("has"):
        return None
    kind = stream.next().lower
    if not stream.accept_phrase("counters on it"):
        return None
    return Condition(kind=ConditionKind.COUNTER_COUNT, counter_type=kind, constraint=_ONE, text=f"it has {kind} counters on it")


def _above_it(stream: Stream) -> Condition | None:
    """"This card is in your graveyard with three or more creature cards above it" (Nether Shadow), "... with a creature card
    directly above it" (Krovikan Horror): a graveyard is a pile with the newest card on top (CR 404.2)."""
    if not stream.accept_phrase("this card is in your graveyard with"):
        return None
    if stream.accept_phrase("a creature card directly above it"):
        number, how = 1, "directly"
    elif stream.accept_phrase("three or more creature cards above it"):
        number, how = 3, ""
    else:
        return None
    return Condition(
        kind=ConditionKind.CARDS_ABOVE, keyword=how, filter=ObjectFilter(types_all=CardType.CREATURE, zones=frozenset()), constraint=NumericConstraint.at_least(number), text="creature cards are above it",
    )


# -- as it was cast --------------------------------------------------------------------------------------------------


def _as_it_was_cast(stream: Stream) -> Condition | None:
    """"You controlled a Mount *as you cast this spell*" (Steer Clear), "you revealed a Dragon card or controlled a Dragon as
    you cast this spell" (Silumgar's Scorn): what held then (CR 601.2i), whatever has changed since."""
    start = stream.mark()
    words = [t.lower for t in stream.tokens[start:]]
    end = next((i for i in range(len(words)) if words[i : i + 5] == ["as", "you", "cast", "this", "spell"]), None)
    stop = next((i for i, w in enumerate(words) if w in (",", ".")), len(words))
    if end is None or end > stop or words[0] not in ("you", "there"):
        return None
    said = stream.tokens[start : start + end]
    parts = None
    text = " ".join(t.text for t in said)
    if text.startswith("you revealed a ") and " card or controlled a " in text:
        shown, held = text.removeprefix("you revealed a ").split(" card or controlled a ")
        if shown != held:
            return None
        parts = (Condition(kind=ConditionKind.WAS_KICKED, text=f"you revealed a {shown} card"), _whole(f"you control a {held}"))
        found = None if parts[1] is None else _any_of(*parts, text=text)
    elif text == "you control an artifact and an enchantment":
        parts = (_whole("you control an artifact"), _whole("you control an enchantment"))
        found = None if None in parts else _all_of(*parts, text=text)
    else:
        found = _whole(text.replace("you controlled", "you control"))
    if found is None:
        return None
    stream.reset(start + end + 5)
    return Condition(kind=ConditionKind.AS_IT_WAS_CAST, operands=(found,), text=f"{text} as you cast this spell")


def _whole(text: str) -> Condition | None:
    from .clauses import parse_condition_text

    inner = Stream.of(text)
    found = parse_condition_text(inner)
    return found if inner.done else None


_READERS = (
    _as_it_was_cast, _WHOLE, _in_all_graveyards, _alike, _had_enter, _one_did, _how_many_more, _of_that_one, _was_dealt_so_much, _not_kicked, _still_there, _as_a_team, _paid_with, _tougher_than_strong,
    _of_the_enchanted, _counters_here, _above_it,
)


# -- triggers --------------------------------------------------------------------------------------------------------


def the_nth_time(trigger, stream: Stream):
    """"Whenever a creature you control becomes tapped, *if it's the first time that creature has become tapped this turn*"
    (Captain America), "whenever you cast a spell, if it's the second creature spell you cast this turn" (Vengevine): which
    of this turn's such events it was is settled as it happens (CR 603.2)."""
    if trigger is None or trigger.ordinal or trigger.alternatives or trigger.subject is None or trigger.batched and trigger.event_kinds != {EventKind.COUNTER_ADDED}:
        return trigger
    mark = stream.mark()
    if stream.accept_phrase("if it's the first time"):
        tapped = trigger.event_kinds == {EventKind.TAPPED} and stream.accept_phrase("that creature has become tapped this turn")
        counted = trigger.event_kinds == {EventKind.COUNTER_ADDED} and (
            _one_of(stream, "counters have been put on that creature this turn", "counters have been put on that permanent this turn") and not trigger.counter_kind
            or trigger.counter_kind == "+1/+1" and stream.accept_phrase("+1/+1 counters have been put on that permanent this turn")
        )
        if (tapped or counted) and stream.accept(","):
            return replace(trigger, ordinal=1)
    elif trigger.event_kinds == {EventKind.CAST_SPELL} and stream.accept_phrase("if it's the second"):
        spec = _noun(stream)
        spec = None if spec is None else replace(spec, controller=ControllerRelation.ANY)
        if spec is not None and _one_of(stream, "you cast this turn", "this turn") and stream.accept(",") and trigger.subject == parse_object_filter(Stream.of("a spell")):
            return replace(trigger, subject=replace(spec, zones=trigger.subject.zones), ordinal=2)
    stream.reset(mark)
    return trigger


def settled(effects: list, said: str) -> list:
    """What the sentences before decide about the ones after, or don't (CR 608.2c)."""
    from ..rules.cr600_spells_and_abilities.effects import EffectKind

    out = []
    for effect in effects:
        effect = _of_what_was_paid(that_much_excess(effect))
        if "from each graveyard" in said:
            effect = _one_of_each(effect)
        before = out[-1] if out else None
        if (
            before is not None
            and effect.kind is EffectKind.PERMISSION
            and effect.targets is not None
            and effect.targets.remembered
            and before.kind is EffectKind.CONDITIONAL
            and not before.otherwise
            and len(before.children) == 1
            and before.children[0].kind is EffectKind.EXILE
        ):
            # "Exile it if it's an instant or sorcery card. You may cast *that card*" (Cryptic Pursuit)
            out[-1] = replace(before, children=(*before.children, effect))
            continue
        out.extend(_apart(effect))
    return out


def what_was_asked(trigger, effects):
    """What the "if" of a trigger names, the sentence after it speaks of: "if *this is exiled*, you may put a voyage
    counter on *it*" (Cosima), "if you control a prime number of lands, ... put *that many* counters on it" (Zimone)."""
    asked = trigger.intervening_if
    if asked is None or asked.is_always:
        return effects
    about = list(asked.operands or (asked,))
    this = all(each.filter is not None and each.filter.source_only for each in about)
    it, that = ObjectFilter(remembered=True), ObjectFilter(source_only=True)
    lands = next((each.operands[0].filter for each in about if each.operands and each.text == "you control a prime number of lands"), None)

    def told(node):
        if this and trigger.subject is not None and not trigger.subject.source_only:
            value = node.amount
            if value is not None and value.filter == it:
                value = replace(value, filter=that)
            node = replace(node, targets=that if node.targets == it else node.targets, amount=value)
        if lands is not None and node.amount is not None and node.amount.kind is ValueKind.EVENT_AMOUNT:
            node = replace(node, amount=Value(kind=ValueKind.COUNT, filter=lands))
        return replace(node, children=tuple(map(told, node.children)), otherwise=tuple(map(told, node.otherwise)))

    return list(map(told, effects))


def _apart(effect) -> list:
    """"If it's a creature card ..., you may cast it. *If you don't cast it*, put it on the bottom of your library"
    (Descendants' Path): a card of another kind isn't cast either."""
    from ..rules.cr600_spells_and_abilities.effects import EffectKind

    if effect.kind not in (EffectKind.CONDITIONAL, EffectKind.IF_YOU_DO) or effect.otherwise or len(effect.children) < 2:
        return [effect]
    last = effect.children[-1]
    asked = last.condition if last.kind is EffectKind.CONDITIONAL else None
    if asked is None or asked.kind is not ConditionKind.NOT or asked.operands[0].value is None or asked.operands[0].value.kind is not ValueKind.AMOUNT_THIS_WAY:
        return [effect]
    return [*_apart(replace(effect, children=effect.children[:-1])), last]


def _one_of_each(effect):
    """"Exile an instant or sorcery card *from each graveyard*" (Summon: Esper Valigarmanda): one of each player's."""
    from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
    from ..rules.kernel.query import PlayerFilter, PlayerScope

    if effect.children:
        return replace(effect, children=tuple(map(_one_of_each, effect.children)))
    spec = effect.targets
    if effect.kind is not EffectKind.EXILE or effect.is_targeted or spec is None or spec.zones != frozenset({Zone.GRAVEYARD}) or spec.count is None:
        return effect
    theirs = replace(effect, targets=replace(spec, owner=ControllerRelation.SPECIFIC))
    return Effect(EffectKind.REPEAT, amount=Value(kind=ValueKind.COUNT, players=PlayerFilter(PlayerScope.EACH_PLAYER)), children=(theirs,), text="for each ...")


_OF_IT = frozenset({ValueKind.POWER, ValueKind.TOUGHNESS, ValueKind.MANA_VALUE})


def _of_what_was_paid(effect):
    """"If you sacrificed an Angel this way, create a number of Blood tokens equal to *its* toughness instead" (Shilgengar)."""
    from ..rules.cr600_spells_and_abilities.effects import EffectKind

    if effect.kind is not EffectKind.CONDITIONAL or effect.condition.kind is not ConditionKind.COST_PAID_MATCHES:
        return effect

    def told(node):
        amount = node.amount
        if amount is not None and amount.kind in _OF_IT and amount.filter is None:
            amount = Value(kind=ValueKind.COST_PAID, operands=(Value(kind=amount.kind),))
        return replace(node, amount=amount, children=tuple(map(told, node.children)))

    return replace(effect, children=tuple(map(told, effect.children)))


def that_much_excess(effect):
    """"If excess damage was dealt to a permanent this way, create *that many* Treasure tokens" (Bottle-Cap Blast), "if
    you lost life this way, draw that many cards" (Mister Negative)."""
    from ..rules.cr600_spells_and_abilities.effects import EffectKind

    asked = effect.condition.value if effect.kind is EffectKind.CONDITIONAL else None
    if asked is None or asked.kind is not ValueKind.AMOUNT_THIS_WAY or asked.event_kinds not in ((int(EventKind.EXCESS_DAMAGE),), (int(EventKind.LIFE_LOST),)):
        return effect

    def told(node):
        if node.amount2 is not None and node.amount2.kind is ValueKind.EVENT_AMOUNT:
            return replace(node, amount2=asked)  # "add that much {R}": {R} that many times
        amount = asked if node.amount is not None and node.amount.kind is ValueKind.EVENT_AMOUNT else node.amount
        return replace(node, amount=amount, children=tuple(map(told, node.children)))

    return replace(effect, children=tuple(map(told, effect.children)))

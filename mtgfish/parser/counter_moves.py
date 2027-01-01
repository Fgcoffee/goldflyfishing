"""Counters taken off in one go, counted, or put on something else (CR 122.5).

"Remove all charge counters from this artifact. Add one mana of any color for
each charge counter *removed this way*" (Coalition Relic); "if it had counters
on it, put *those counters* on target creature you control" (Iron Apprentice),
which are as many of each kind as the object last had.
"""
from __future__ import annotations

from dataclasses import fields, is_dataclass, replace

from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.query import Condition, ConditionKind, NumericConstraint, ObjectFilter, PlayerFilter, PlayerScope, Value, ValueKind
from .tokens import Stream, TokenKind

#: Marks a removal of every one of them, and a count of what it removed: ``resolve.ts`` keeps the number.
ALL_OF_THEM = "all"
REMOVED_THIS_WAY = "removed this way"
#: Marks counters that are put on something as often as another object has or had them, which keeps its own.
AS_MANY = "as many"

_IT, _THIS = ObjectFilter(remembered=True), ObjectFilter(source_only=True)
_ALL = Value(kind=ValueKind.COUNTERS)


def _kind_of_counter(stream: Stream) -> str | None:
    """"+1/+1 counters", "charge counter"; "" for a bare "counters"."""
    if stream.accept("counter", "counters"):
        return ""
    token = stream.peek()
    if token.kind not in (TokenKind.PT, TokenKind.WORD) or stream.peek(1).lower not in ("counter", "counters"):
        return None
    stream.next()
    stream.next()
    return token.text if token.kind is TokenKind.PT else token.lower


def _which_they_were(stream: Stream) -> tuple[str, ObjectFilter] | None:
    """"If this has one or more +1/+1 counters on it, you may remove all of *them*": the kind, and what they're on."""
    words = [t.lower for t in stream.tokens[: stream.mark()]]
    while words and words[-1] in ("remove", "all", "of", "them", "may", "you", ","):
        words.pop()
    if words[-3:] not in (["counters", "on", "it"], ["counter", "on", "it"]) or "if" not in words:
        return None
    asked = words[len(words) - 1 - words[::-1].index("if") :]
    if "has" not in asked and "had" not in asked:
        return None
    return asked[-4], _THIS if "this" in asked else _IT


def remove_all(stream: Stream) -> Effect | None:
    """After "remove": "all +1/+1 counters from this creature", "all of them"."""
    mark = stream.mark()
    if not stream.accept("all"):
        return None
    if stream.accept_phrase("of them"):
        they = _which_they_were(stream)
        if they is None:
            stream.reset(mark)
            return None
        return Effect(EffectKind.REMOVE_COUNTERS, targets=they[1], counter_type=they[0], amount=_ALL, keywords=(ALL_OF_THEM,), text="remove all counters")
    counter = _kind_of_counter(stream)
    if counter is not None and stream.accept("from"):
        from .nouns import parse_target

        targets, targeted = parse_target(stream)
        if targets is not None and not stream.at("or", "and"):
            return Effect(
                EffectKind.REMOVE_COUNTERS, targets=targets, is_targeted=targeted, counter_type=counter, amount=_ALL,
                keywords=(ALL_OF_THEM,), text="remove all counters",
            )
    stream.reset(mark)
    return None


#: Whose counters: "if *it* had counters on it, put those counters on ..."; "if *this* has counters on it, put the same number ...".
_WHOSE = (("those counters", _IT), ("its counters", _IT), ("the same number of each kind of counter", _THIS))


def put_as_many(stream: Stream) -> Effect | None:
    """After "put": "those counters on target creature"."""
    from .nouns import parse_target

    mark = stream.mark()
    for words, whose in _WHOSE:
        if stream.accept_phrase(words) and stream.accept("on", "onto"):
            onto, targeted = parse_target(stream)
            if onto is None:
                break
            had = Effect(EffectKind.REMOVE_COUNTERS, targets=whose, amount=_ALL, text="the counters it has")
            put = Effect(EffectKind.ADD_COUNTERS, targets=onto, is_targeted=targeted, amount=_ALL, text="put those counters on it")
            return Effect(EffectKind.MOVE_COUNTERS, amount=_ALL, children=(had, put), keywords=(AS_MANY,), text="put as many counters")
        stream.reset(mark)
    stream.reset(mark)
    return None


def removed_this_way(stream: Stream) -> Value | None:
    """After "for each" or "the number of": "charge counter removed this way"."""
    mark = stream.mark()
    if _kind_of_counter(stream) is not None and stream.accept_phrase("removed this way"):
        return Value(kind=ValueKind.EVENT_AMOUNT, counter_type=REMOVED_THIS_WAY)
    stream.reset(mark)
    return None


def were_removed(stream: Stream) -> Condition | None:
    """"If *no counters were removed this way*", "if *one or more +1/+1 counters are moved this way*"."""
    mark = stream.mark()
    some = stream.accept_phrase("one or more")
    if some or stream.accept("no"):
        if _kind_of_counter(stream) is not None and stream.accept("are", "were") and stream.accept("removed", "moved") and stream.accept_phrase("this way"):
            return Condition(
                kind=ConditionKind.VALUE_COMPARE,
                value=Value(kind=ValueKind.EVENT_AMOUNT, counter_type=REMOVED_THIS_WAY),
                constraint=NumericConstraint.at_least(1) if some else NumericConstraint.exactly(0),
                text="counters were removed",
            )
    stream.reset(mark)
    return None


def _counts_them(node) -> bool:
    if isinstance(node, Value) and node.kind is ValueKind.EVENT_AMOUNT and node.counter_type == REMOVED_THIS_WAY:
        return True
    if isinstance(node, (tuple, list)):
        return any(map(_counts_them, node))
    return is_dataclass(node) and any(_counts_them(getattr(node, f.name)) for f in fields(node))


def counts_none_removed(ability) -> bool:
    """Whether it counts counters "removed this way" that no instruction before it removed."""
    removed = False
    for top in ability.effects:
        for effect in top.walk():
            if not removed and any(_counts_them(getattr(effect, f.name)) for f in fields(effect) if f.name not in ("children", "otherwise")):
                return True
            removed = removed or effect.kind is EffectKind.MOVE_COUNTERS or (effect.kind is EffectKind.REMOVE_COUNTERS and ALL_OF_THEM in effect.keywords)
    return False


# -- "Each opponent attacking that player does the same" -----------------------------------

_DOES_THE_SAME = "each opponent attacking that player does the same ."
_ALONE = frozenset({EffectKind.DRAW, EffectKind.GAIN_LIFE, EffectKind.CREATE_TOKEN})


def without_the_same(stream: Stream) -> Stream | None:
    """The text up to "Each opponent attacking that player does the same" (Curse of Opulence), if it ends so."""
    words = _DOES_THE_SAME.split()
    if [t.lower for t in stream.tokens[-len(words) :]] != words:
        return None
    return Stream(stream.tokens[stream.mark() : -len(words)])


def and_the_same(effects: list[Effect]) -> list[Effect] | None:
    """Those instructions, and then again for an opponent who is attacking: only the player whose turn it is attacks
    (CR 508.1), so that's them unless it's you."""
    you = PlayerFilter(PlayerScope.YOU)
    if not effects or any(e.kind not in _ALONE or e.players != you or e.is_targeted for e in effects):
        return None
    theirs = tuple(replace(e, players=PlayerFilter(PlayerScope.ACTIVE_PLAYER)) for e in effects)
    yours = Condition(kind=ConditionKind.IS_YOUR_TURN, text="it's your turn")
    return [
        *effects,
        Effect(EffectKind.CONDITIONAL, condition=Condition(kind=ConditionKind.NOT, operands=(yours,), text="an opponent is attacking"), children=theirs, text="does the same"),
    ]


# -- "Remove any number of storage counters from this land: Add {C} for each storage counter removed this way." ------


def so_many_paid(cost, effects: list[Effect]) -> list[Effect] | None:
    """What a cost's counters paid for, counted as its X. None where the cost has another X."""
    from ..rules.cr100_game_concepts.cr118_costs import CostKind

    paid = [c for c in cost.components if c.kind is CostKind.REMOVE_COUNTERS and c.amount.kind is ValueKind.X and c.text != "remove counters"]
    if not paid:
        return effects
    if len(paid) > 1 or any(c.mana.variable_count for c in cost.components):
        return None
    x = Value(kind=ValueKind.X)

    def counted(node, that_much: bool):
        if isinstance(node, Value) and node.kind is ValueKind.EVENT_AMOUNT and (node.counter_type == REMOVED_THIS_WAY or that_much and not node.counter_type):
            return x
        if isinstance(node, tuple):
            new = tuple(counted(each, that_much) for each in node)
            return new if any(a is not b for a, b in zip(new, node)) else node
        if not is_dataclass(node) or isinstance(node, type):
            return node
        changes = {f.name: new for f in fields(node) if f.init and (new := counted(old := getattr(node, f.name), that_much)) is not old}
        return replace(node, **changes) if changes else node

    # "It deals that much damage to target creature" (Relic Amulet): only the first instruction can mean the cost.
    return [counted(effect, i == 0) for i, effect in enumerate(effects)]


def its_own_counters(effects: list[Effect]) -> list[Effect]:
    """"Whenever you cast an instant or sorcery spell, remove an ice counter from this creature. Then if *it* has no ice
    counters on it, transform it" (Thing in the Ice): the creature, though the ability is about a spell."""
    out: list[Effect] = []
    for effect in effects:
        before, asked = out[-1] if out else None, effect.condition
        if (
            before is not None
            and before.kind is EffectKind.REMOVE_COUNTERS
            and before.targets == _THIS
            and asked.kind is ConditionKind.COUNTER_COUNT
            and asked.filter == _IT
            and asked.counter_type == before.counter_type
        ):
            effect = replace(effect, condition=replace(asked, filter=_THIS))
        out.append(effect)
    return out


#: Marks a choice made as the effect resolves, not announced with the spell or ability (CR 608.2d).
AS_IT_RESOLVES = "as it resolves"


def choice_of_counters(stream: Stream) -> Effect | None:
    """After "put": "your choice of a reach counter, a vigilance counter, or a trample counter on it", "a flying,
    lifelink, or +1/+1 counter on it"."""
    from .nouns import parse_target, parse_value

    mark = stream.mark()
    stream.accept_phrase("your choice of")
    kinds: list[tuple[Value, str]] = []
    last = False
    while True:
        look = stream.mark()
        number = parse_value(stream) if stream.peek().kind is not TokenKind.PT else None
        if number is not None and not number.is_constant:
            stream.reset(look)
            break
        token = stream.next()
        if token.kind not in (TokenKind.WORD, TokenKind.PT) or token.lower in ("counter", "counters", "those", "its"):
            break
        kind = token.text if token.kind is TokenKind.PT else token.lower
        if kind in ("first", "double") and stream.accept("strike"):
            kind += " strike"
        said = stream.accept("counter", "counters")
        kinds.append((number or Value.of(1), kind))
        if last:
            if not said or len(kinds) < 2 or not stream.accept("on"):
                break
            onto, targeted = parse_target(stream)
            if onto is None or onto.up_to and not targeted:
                break
            it = onto if onto.source_only or onto.remembered else _IT
            modes = tuple(Effect(EffectKind.ADD_COUNTERS, targets=it, counter_type=k, amount=n, text="add counters") for n, k in kinds)
            choice = Effect(
                EffectKind.CHOOSE_MODE, children=modes, players=PlayerFilter(PlayerScope.YOU), keywords=(AS_IT_RESOLVES,),
                text="your choice of counter",
            )
            if it is onto:
                return choice
            named = Effect(EffectKind.NOTHING, targets=onto, is_targeted=targeted, text="what gets the counter")
            return Effect(EffectKind.SEQUENCE, children=(named, choice), text="your choice of counter")
        comma = stream.accept(",")
        last = stream.accept("or")
        if not comma and not last:
            break
    stream.reset(mark)
    return None

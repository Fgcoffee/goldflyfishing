"""What activated abilities cost to activate (CR 602.2b, 601.2f).

"Activated abilities of creatures you control cost {2} less to activate"
(Training Grounds), "Equip abilities you activate that target this creature
cost {3} less to activate" (Fervent Champion), "Activated abilities cost {2}
more to activate unless they're mana abilities" (Suppression Field). Read as a
MODIFY_COST aimed at abilities on the stack, the way "creature spells you cast
cost {1} less" is one aimed at spells: whose ability it is, what kind, what it
is of and what it targets are all asked of the ability being activated.

Also what an ability or a spell says of its own price when that turns on the
target chosen for it (CR 601.2c comes before 601.2f): "if it targets a tapped
creature", "for each color of the creature it targets". Those targets are what
the engine remembers while it works the price out.
"""

from __future__ import annotations

from dataclasses import replace

from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.enums import Duration, Zone
from ..rules.kernel.query import (
    Comparison,
    Condition,
    ConditionKind,
    ControllerRelation,
    NumericConstraint,
    ObjectFilter,
    Value,
    ValueKind,
)
from .activation_triggers import _KEYWORDS
from .nouns import parse_object_filter
from .tokens import Stream, TokenKind

#: "This effect can't reduce the mana in that cost to less than one mana", on
#: the MODIFY_COST it is about; the engine reads it by this name.
NOT_BELOW_ONE = "not below one mana"

_ABILITY = ObjectFilter(zones=frozenset({Zone.STACK}), is_ability=True)
_FLOORS = (
    "this effect can't reduce the mana in that cost to less than one mana",
    "this effect can't reduce the mana in that ability's activation cost to less than one mana",
)
_THE_TARGET = ObjectFilter(remembered=True, zones=frozenset())


def ability_costs(stream: Stream) -> Effect | None:
    """The whole sentence; the floor that may follow it is its own
    (``floor``, folded back into this)."""
    from .nouns import parse_for_each

    ability = _which_abilities(stream)
    if ability is None or not stream.accept("cost", "costs"):
        return None
    change = price_change(stream)
    if change is None or not stream.accept_phrase("to activate"):
        return None
    amount, mana = change
    if stream.at_phrase("for each"):
        per = parse_for_each(stream)
        if per is None:
            return None
        amount = Value(ValueKind.PRODUCT, operands=(amount, per))
    if stream.accept_phrase("unless they're mana abilities"):
        ability = replace(ability, mana_ability=False)
    if stream.accept_phrase("if it targets"):
        target = parse_object_filter(stream)
        if target is None or not _is_one(target) or ability.targets_matching is not None:
            return None
        ability = replace(ability, targets_matching=replace(target, count=None))
    return Effect(
        EffectKind.MODIFY_COST,
        targets=ability,
        amount=amount,
        mana_produced=mana,
        duration=Duration.PERMANENT,
        text="abilities cost less or more to activate",
    )


def floor(stream: Stream) -> Effect | None:
    """"This effect can't reduce the mana in that cost to less than one mana"."""
    if not any(stream.accept_phrase(words) for words in _FLOORS):
        return None
    return Effect(EffectKind.NOTHING, keywords=(NOT_BELOW_ONE,), text=_FLOORS[0])


def fold_floor(effects: list[Effect]) -> bool:
    """Put the floor on the reduction just before it, past an "X is ..."."""
    at = -2
    while -at <= len(effects) and effects[at].kind is EffectKind.NOTHING and effects[at].text == "where X is ...":
        at -= 1
    if -at > len(effects) or effects[at].kind is not EffectKind.MODIFY_COST or not effects[at].targets.is_ability:
        return False
    effects[at] = replace(effects[at], keywords=(*effects[at].keywords, NOT_BELOW_ONE))
    effects.pop()
    return True


def price_change(stream: Stream) -> tuple[Value, tuple[str, ...]] | None:
    """"{2} less", "{X} more", "{1}{U} less": the signed amount, and the
    symbols when it is more than generic mana (then the amount is how many
    times)."""
    from ..rules.cr100_game_concepts.cr106_mana import ManaCost, UnknownManaSymbol
    from .clauses import _more_than_generic

    symbols = []
    while stream.peek().kind is TokenKind.SYMBOL:
        symbols.append(stream.next().text)
    if not symbols:
        return None
    sign = -1 if stream.accept("less") else 1 if stream.accept("more") else 0
    if not sign:
        return None
    if symbols == ["{X}"]:
        # "... where X is this creature's power": filled in by what follows.
        return Value(ValueKind.PRODUCT, operands=(Value.of(sign), Value(kind=ValueKind.X))), ()
    if "{X}" in symbols:
        return None
    try:
        worth = ManaCost.parse("".join(symbols)).mana_value
    except UnknownManaSymbol:
        return None
    mana = _more_than_generic(symbols)
    return Value.of(sign if mana else sign * worth), mana


def _which_abilities(stream: Stream) -> ObjectFilter | None:
    """"Activated abilities of creatures you control", "equip abilities you
    activate that target this creature", "this Equipment's equip ability"."""
    owned = _somethings_abilities(stream)
    if owned is not None:
        return owned
    ability = _ABILITY
    if stream.accept_phrase("activated abilities"):
        pass
    elif stream.accept_phrase("loyalty abilities"):
        ability = replace(ability, ability_kind="loyalty")
    elif stream.accept("abilities"):
        # Only an activated ability has a cost to activate, so the words after
        # it have to say whose or which.
        if not stream.at("you", "your"):
            return None
    else:
        keyword = next((k for k in _KEYWORDS if stream.at(k) and stream.peek(1).lower == "abilities"), None)
        if keyword is None:
            return None
        stream.next()
        stream.next()
        ability = replace(ability, ability_keyword=keyword)
    if stream.accept_phrase("you activate"):
        ability = replace(ability, controller=ControllerRelation.YOU)
    elif stream.accept_phrase("your opponents activate"):
        ability = replace(ability, controller=ControllerRelation.OPPONENT)
    if stream.accept("of"):
        origin = _source(stream)
        if origin is None:
            return None
        ability = replace(ability, from_source=origin)
    if stream.accept_phrase("that aren't mana abilities"):
        ability = replace(ability, mana_ability=False)
    if stream.accept_phrase("that target"):
        target = parse_object_filter(stream)
        if target is None or not _is_one(target):
            return None
        ability = replace(ability, targets_matching=replace(target, count=None))
    return ability


def _somethings_abilities(stream: Stream) -> ObjectFilter | None:
    """"Enchanted artifact's activated abilities", "this Equipment's equip
    abilities": of one permanent, named by what it is to this one."""
    mark = stream.mark()
    words = []
    while not stream.done and len(words) < 3 and not stream.at("cost", "costs", "of", "you", "."):
        words.append(stream.next().text)
        if words[-1].lower().endswith("'s"):
            break
    if not words or not words[-1].lower().endswith("'s"):
        stream.reset(mark)
        return None
    owner = " ".join(words)[:-2]
    noun = Stream.of(f"{owner} .")
    origin = parse_object_filter(noun)
    if origin is None or not noun.at(".") or not (origin.source_only or origin.has_attached is not None):
        stream.reset(mark)
        return None
    ability = replace(_ABILITY, from_source=replace(origin, count=None))
    if stream.accept_phrase("activated abilities"):
        return ability
    keyword = next((k for k in _KEYWORDS if stream.accept(k)), None)
    if keyword is None or not stream.accept("ability", "abilities"):
        stream.reset(mark)
        return None
    return replace(ability, ability_keyword=keyword)


def _source(stream: Stream) -> ObjectFilter | None:
    """What the abilities are of. "Sources" are anywhere (CR 113.7)."""
    anywhere = stream.at("sources")
    origin = parse_object_filter(stream)
    if origin is None or origin.count is not None or origin.up_to or origin.includes_players or origin.remembered:
        return None
    return replace(origin, zones=frozenset()) if anywhere else origin


def _is_one(target: ObjectFilter) -> bool:
    """A description of one target, not a number of them."""
    count = target.count
    return (
        not (target.up_to or target.includes_players or target.remembered)
        and (count is None or (count.kind is ValueKind.CONSTANT and count.constant == 1))
    )


def if_it_targets(stream: Stream) -> Condition | None:
    """"... if it targets a tapped creature", "... two creatures you control",
    of a spell's or an ability's own price: how many of its targets are that."""
    mark = stream.mark()
    if not stream.accept_phrase("if it targets"):
        return None
    target = parse_object_filter(stream)
    count = target.count if target is not None else None
    if (
        target is None
        or target.up_to
        or target.includes_players
        or target.remembered
        or not stream.at(".")
        or (count is not None and count.kind is not ValueKind.CONSTANT)
    ):
        stream.reset(mark)
        return None
    wanted = max(1, count.constant if count is not None else 1)
    return Condition(
        ConditionKind.VALUE_COMPARE,
        value=Value(kind=ValueKind.COUNT, filter=replace(target, count=None, remembered=True)),
        constraint=NumericConstraint(Comparison.GE, Value.of(wanted)),
        text="if it targets ...",
    )


def of_the_target(stream: Stream) -> Value | None:
    """"... for each color of the creature it targets", "... for each +1/+1
    counter on the creature it targets" (after "for each"), and "the power of
    the creature it targets"."""
    mark = stream.mark()
    kind, each = None, ()
    if stream.accept_phrase("color of"):
        kind = ValueKind.COLOURS_AMONG
    elif stream.accept_phrase("+1/+1 counter on"):
        kind, each = ValueKind.TOTAL_AMONG, (Value(kind=ValueKind.COUNTERS, counter_type="+1/+1"),)
    elif stream.accept_phrase("the power of"):
        kind, each = ValueKind.TOTAL_AMONG, (Value(kind=ValueKind.POWER),)
    if kind is None or not stream.accept_phrase("the creature it targets"):
        stream.reset(mark)
        return None
    return Value(kind=kind, filter=_THE_TARGET, operands=each)

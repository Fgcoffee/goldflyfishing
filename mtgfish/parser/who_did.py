""""Each player *who can't* discards a card", "for each opponent *who does*, ...", "each player *who searched their
library this way* shuffles" (CR 608.2c): those among the players just told or asked to do something who did it, or
didn't. ``PlayerFilter.this_way`` says which; the engine keeps who did (``Resolution.whoDid``)."""

from __future__ import annotations

import re
from dataclasses import fields, is_dataclass, replace

from ..rules.cr600_spells_and_abilities.abilities import Ability, AbilityKind
from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.query import (
    YOU, Comparison, Condition, ConditionKind, ControllerRelation, NumericConstraint, PlayerFilter, PlayerScope, Value, ValueKind,
)
from .tokens import Stream

DID, DIDNT = "did", "didn't"

_THING = r"(?:an?|their) (?:card|permanent|creature|library|token|hand)"
_DEED = rf"(?:{{}}) {_THING}(?: or (?:{{}}) {_THING})?"
_PAST = "searches|searched|drew|discarded|sacrificed|created|returned|shuffled"
_PLAIN = "search|draw|discard|sacrifice|create|return|shuffle"
#: What can follow "who does" and "who doesn't" when they end there: a verb of what those players do, or the comma.
_GOES_ON = r"(?= (?:,|\.|can't|may|you|[a-z]+s\b)|$)"
_FORMS = (
    (re.compile(rf"who {_DEED.format(_PAST, _PAST)} this way\b"), DID),
    (re.compile(rf"who didn't {_DEED.format(_PLAIN, _PLAIN)} this way\b"), DIDNT),
    (re.compile(rf"who (?:does|did)(?: so)?{_GOES_ON}"), DID),
    (re.compile(rf"who (?:doesn't|didn't|can't|couldn't|cannot)(?: do so)?{_GOES_ON}"), DIDNT),
)


def who_did(stream: Stream) -> str:
    """Accept the phrase, and say which of them it means ("" if it isn't there)."""
    if not stream.at("who"):
        return ""
    words = [t.lower for t in stream.tokens[stream.mark() : stream.mark() + 14]]
    said = " ".join(words)
    for form, which in _FORMS:
        found = form.match(said)
        if found is not None:
            stream.reset(stream.mark() + len(found.group(0).split()))
            return which
    return ""


#: The instructions each player carries out that the engine notes the doers of (``resolve.ts`` ``DEED_OF``).
_NOTED = frozenset({EffectKind.DISCARD, EffectKind.SACRIFICE, EffectKind.DRAW, EffectKind.SEARCH_LIBRARY})
_EACH = frozenset({PlayerScope.EACH_PLAYER, PlayerScope.EACH_OPPONENT})


def asks_who_did(node) -> bool:
    if isinstance(node, PlayerFilter):
        return bool(node.this_way)
    if isinstance(node, (tuple, list, frozenset)):
        return any(map(asks_who_did, node))
    return is_dataclass(node) and any(asks_who_did(getattr(node, f.name)) for f in fields(node))


def nobody_was_asked(ability: Ability) -> bool:
    """Whether some "who did" comes before any instruction whose doers are known."""
    noted = False

    def walk(effect: Effect) -> bool:
        nonlocal noted
        if not noted and any(asks_who_did(getattr(effect, f.name)) for f in fields(effect) if f.name not in ("children", "otherwise")):
            return True
        if any(map(walk, effect.children)) or any(map(walk, effect.otherwise)):
            return True
        if effect.players is not None and not effect.players.this_way:
            if effect.kind is EffectKind.OPTIONAL and effect.players.scope is not PlayerScope.YOU:
                noted = True
            if effect.kind in _NOTED and effect.players.scope in _EACH:
                noted = True
        return False

    return asks_who_did(ability) and any(map(walk, ability.effects))


_WHO_IS = ("controls", "has", "drew", "lost", "gained", "discarded", "cast", "sacrificed")
#: "Who doesn't control an Elf": not one who does.
_IS_NOT = {"doesn't": {"control": "controls", "have": "has"}}
#: "The number of opponents who *control* a creature with power 4 or greater".
_OF_SEVERAL = {"control": "controls", "have": "has"}


def who_is(stream: Stream) -> Condition | None:
    """"Each player *who controls a creature with power 4 or greater*", "each opponent *who has more cards in hand than
    you*": the sentence "that player controls ..." asked of each of them."""
    from .clauses import _condition

    discarded = _who_discarded(stream)
    if discarded is not None:
        return discarded
    mark = stream.mark()
    if not stream.accept("who"):
        return None
    rest = stream.tokens[stream.mark() :]
    verb = rest[0].lower if rest else ""
    negative = _IS_NOT.get(verb, {}).get(rest[1].lower) if len(rest) > 1 else None
    verb = _OF_SEVERAL.get(verb, verb)
    if negative is None and verb not in _WHO_IS:
        stream.reset(mark)
        return None
    said = Stream.of(f"that player {negative or verb}").tokens
    asked = replace(stream, tokens=[*said, *rest[2 if negative else 1 :]], pos=0)
    about_life = _life_or_poison(asked)
    condition = about_life or _condition(asked)
    used = asked.pos - len(said)
    condition = None if condition is None or used <= 0 else about_life or _of_that_player(condition)
    if condition is None:
        stream.reset(mark)
        return None
    stream.reset(mark + 1 + used + (2 if negative else 1))
    return Condition(kind=ConditionKind.NOT, operands=(condition,), text="who doesn't") if negative else condition


def _who_discarded(stream: Stream) -> Condition | None:
    """"Who didn't discard *a nonland card* this way" (Kroxa), "who didn't discard two nonland cards this way"."""
    from .nouns import parse_object_filter

    mark = stream.mark()
    negative = stream.accept_phrase("who didn't discard")
    if negative or stream.accept_phrase("who discarded"):
        number = stream.accept_number() or 1
        cards = parse_object_filter(stream)
        if cards is not None and not cards.source_only and stream.accept_phrase("this way"):
            theirs = replace(cards, remembered=True, this_way="discarded", owner=ControllerRelation.SPECIFIC, zones=frozenset(), count=None)
            condition = Condition(
                kind=ConditionKind.VALUE_COMPARE,
                value=Value(kind=ValueKind.COUNT, filter=theirs),
                constraint=NumericConstraint.at_least(number),
                text="discarded this way",
            )
            return Condition(kind=ConditionKind.NOT, operands=(condition,), text="didn't") if negative else condition
    stream.reset(mark)
    return None


def _life_or_poison(stream: Stream) -> Condition | None:
    """"(that player) has less life than you", "has three or more poison counters"."""
    they = PlayerFilter(PlayerScope.THAT_PLAYER)
    for words, comparison in (("less", Comparison.LT), ("more", Comparison.GT)):
        if stream.accept_phrase(f"that player has {words} life than you"):
            value, than = Value(kind=ValueKind.LIFE_TOTAL, players=they), Value(kind=ValueKind.LIFE_TOTAL, players=YOU)
            return Condition(kind=ConditionKind.VALUE_COMPARE, value=value, constraint=NumericConstraint(comparison, than), text=f"{words} life than you")
    mark = stream.mark()
    if stream.accept_phrase("that player has"):
        number = stream.accept_number()
        if number is not None and stream.accept_phrase("or more poison counters"):
            value = Value(kind=ValueKind.POISON_COUNTERS, players=they)
            return Condition(kind=ConditionKind.VALUE_COMPARE, value=value, constraint=NumericConstraint.at_least(number), text="poison counters")
    stream.reset(mark)
    return None


def _of_that_player(condition: Condition) -> Condition | None:
    """The condition with the player it names made "that player"; None if it names nobody, or another."""
    if condition.operands:
        operands = tuple(map(_of_that_player, condition.operands))
        return None if None in operands else replace(condition, operands=operands)
    if condition.players is None or condition.players.scope is not PlayerScope.REFERRED_PLAYER:
        return None
    return replace(condition, players=replace(condition.players, scope=PlayerScope.THAT_PLAYER))


def picks_players(node) -> bool:
    """Whether a player phrase in here says which of several players, by what they did or by what they have."""
    if isinstance(node, PlayerFilter):
        return bool(node.this_way) or node.who is not None
    if isinstance(node, (tuple, list, frozenset)):
        return any(map(picks_players, node))
    return is_dataclass(node) and any(picks_players(getattr(node, f.name)) for f in fields(node))


def picks_where_nobody_looks(ability: Ability) -> bool:
    """Such a phrase in a standing ability, a trigger or a "can't": only an instruction's own players, and a number of
    players, are asked it (``resolve.ts`` ``playersOf``, ``values.ts``)."""
    if ability.kind is AbilityKind.STATIC and any(
        picks_players(getattr(effect, field.name))
        for top in ability.effects for effect in top.walk() for field in fields(effect)
        if field.name not in ("amount", "children", "otherwise") or field.name == "amount" and effect.amount.players is None
    ):
        return True  # "an additional counter for each opponent who lost life" (Gev) counts them, which is asked
    if picks_players(ability.trigger) or picks_players(ability.cost):
        return True
    return any(
        picks_players(effect.restrictions) or picks_players(effect.granted_abilities)
        or (effect.players is not None and picks_players(effect.players) and effect.kind in _THEIR_OWN_PLAYERS)
        for top in ability.effects
        for effect in top.walk()
    )


#: Kinds that read their players for themselves (a standing effect registered for a set of players).
_THEIR_OWN_PLAYERS = frozenset({EffectKind.RESTRICTION, EffectKind.PERMISSION, EffectKind.GRANT_ABILITY})

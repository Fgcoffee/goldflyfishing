"""More of what a noun phrase can say after its noun: "creatures you control
*that are enchanted*", "creatures *with power or toughness 1 or less*",
"each creature you control *that's a Wolf or a Werewolf*", "spells *with even
mana values*", "creatures you control *but don't own*".

``nouns._constraints`` tries :func:`more_said` for each; what isn't read to
its last word is left where it stands.
"""

from __future__ import annotations

from dataclasses import replace

from ..rules.kernel.enums import CardType, Zone
from ..rules.kernel.query import Comparison, ControllerRelation, NumericConstraint, ObjectFilter, Value
from .tokens import Stream

_AURA = ObjectFilter(subtypes_any=("Aura",))
_EQUIPMENT = ObjectFilter(subtypes_any=("Equipment",))
_ANYWHERE: frozenset[Zone] = frozenset()


def more_said(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    from .base_size import with_base_size

    for reader in (with_base_size, _parity, _power_or_toughness, _x_in_cost, _attached_to_it, _attached_to, _with_one_attached, _named_differently, _but_dont_own, _that_is_a, _whose_it_is, _no_counters, _no_abilities):
        mark = stream.mark()
        found = reader(stream, spec)
        if found is not None:
            return found
        stream.reset(mark)
    return None


def _parity(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """"with even mana values", "with an odd mana value" (CR 202.3)."""
    if spec.mana_value is not None or not stream.accept("with"):
        return None
    stream.accept("an")
    comparison = Comparison.EVEN if stream.accept("even") else Comparison.ODD if stream.accept("odd") else None
    if comparison is None or not (stream.accept_phrase("mana values") or stream.accept_phrase("mana value")):
        return None
    return replace(spec, mana_value=NumericConstraint(comparison, Value.of(0)))


def _power_or_toughness(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    from .nouns import parse_comparison

    if spec.any_of or not (stream.accept_phrase("with power or toughness") or stream.accept_phrase("with power and/or toughness")):
        return None
    bound = parse_comparison(stream)
    if bound is None:
        return None
    return replace(spec, any_of=(ObjectFilter(power=bound, zones=_ANYWHERE), ObjectFilter(toughness=bound, zones=_ANYWHERE)))


def _x_in_cost(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    if not stream.accept_phrase("with {X} in"):
        return None
    if any(stream.accept_phrase(words) for words in ("their mana costs", "its mana cost", "their mana cost")):
        return replace(spec, mana_cost_has_x=True)
    return None


def _attached_to_it(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """"that are enchanted" (CR 303.4), "that's enchanted by an Aura you
    control", "that aren't enchanted", "that's equipped" (CR 301.5)."""
    negated = False
    if stream.accept_phrase("that aren't") or stream.accept_phrase("that isn't"):
        negated = True
    elif not (stream.accept("that's") or stream.accept_phrase("that are") or stream.accept_phrase("that is")):
        return None
    stream.accept("either")
    kinds = []
    while True:
        if stream.accept("enchanted"):
            by = _AURA
            if stream.accept_phrase("by an Aura you control") or stream.accept_phrase("by Auras you control"):
                by = replace(by, controller=ControllerRelation.YOU)
            kinds.append(by)
        elif stream.accept("equipped"):
            kinds.append(_EQUIPMENT)
        else:
            return None
        if not stream.at_phrase("or equipped") and not stream.at_phrase("or enchanted"):
            break
        stream.next()
    if stream.at("by", "or", "and", "with", "and/or"):
        return None
    attached = tuple(ObjectFilter(has_attached=by, zones=_ANYWHERE) for by in kinds)
    if negated:
        return replace(spec, not_matching=(*spec.not_matching, *attached))
    if len(attached) > 1:
        return None if spec.any_of else replace(spec, any_of=attached)
    return None if spec.has_attached is not None else replace(spec, has_attached=kinds[0])


def _attached_to(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """"each Equipment *attached to it*", "an Aura *attached to this*", "target
    Aura *that's attached to a creature you control*" (CR 301.5, 303.4)."""
    from .nouns import parse_object_filter

    if spec.attached_to is not None or spec.remembered or spec.source_only or spec.zones not in (frozenset(), frozenset({Zone.BATTLEFIELD})):
        return None
    stream.accept("that's") or stream.accept_phrase("that are") or stream.accept_phrase("that is")
    if not stream.accept_phrase("attached to"):
        return None
    if stream.accept("it", "them"):
        host = ObjectFilter(remembered=True)
    elif stream.at("target", "another", "up", "one", "any"):
        return None  # a choice of its own
    else:
        host = parse_object_filter(stream)
    if host is None or host.includes_players or host.up_to or host.trigger_source:
        return None
    if stream.at_phrase("other than"):
        return None  # "... other than this" in a granted ability: the granting Aura, which can't be said
    return replace(spec, attached_to=replace(host, count=None))


def _with_one_attached(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """"a creature *with a legendary Equipment attached to it*", "enchant
    creature *with another Aura attached to it*"."""
    from .nouns import parse_object_filter

    if spec.has_attached is not None or not stream.accept("with") or not stream.at("a", "an", "another"):
        return None
    on_it = parse_object_filter(stream)
    if on_it is None or on_it.attached_to != ObjectFilter(remembered=True):
        return None
    return replace(spec, has_attached=replace(on_it, attached_to=None, count=None))


def _named_differently(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """"an Aura card *with a different name than each Aura you control*" (CR 201.2a)."""
    from .nouns import parse_object_filter

    if spec.shares or not stream.accept_phrase("with a different name than each"):
        return None
    other = parse_object_filter(stream)
    if other is None or other.count is not None:
        return None
    return replace(spec, shares="name", shares_with=(other,), shares_none=True)


def _but_dont_own(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """"creatures you control *but don't own*" (CR 108.3)."""
    if spec.controller is ControllerRelation.YOU and spec.owner is ControllerRelation.ANY and stream.accept_phrase("but don't own"):
        return replace(spec, owner=ControllerRelation.OPPONENT)
    return None


def _that_is_a(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """"that's a Wolf or a Werewolf", "that are Zombies and/or tokens", "that
    aren't legendary": card types, subtypes and supertypes it has (CR 205),
    "or" between them being either."""
    negated = False
    many = False
    if stream.accept_phrase("that aren't"):
        negated = many = True
    elif stream.accept_phrase("that isn't"):
        negated = True
    elif stream.accept_phrase("that are"):
        many = True
    elif not (stream.accept("that's") or stream.accept_phrase("that is")):
        return None
    kinds: list[ObjectFilter] = []
    while True:
        kind = _one_kind(stream, many)
        if kind is None:
            return None
        kinds.append(kind)
        look = stream.mark()
        stream.skip_punct(",")
        if stream.accept("or") or stream.accept_phrase("and/or") or (stream.accept("and") and stream.accept("or")):
            continue
        stream.reset(look)
        if stream.at(",") and stream.peek(1).lower in ("a", "an"):
            stream.next()
            continue
        break
    if stream.at("with", "that", "and") and not stream.at_phrase("and have") and not stream.at_phrase("and has"):
        return None
    if negated:
        return replace(spec, not_matching=(*spec.not_matching, *kinds))
    if len(kinds) == 1:
        # Every field of its own: a second thing the same permanent is.
        kind = kinds[0]
        return replace(
            spec,
            types_all=spec.types_all | kind.types_all,
            supertypes_all=spec.supertypes_all | kind.supertypes_all,
            subtypes_all=(*spec.subtypes_all, *kind.subtypes_all),
            is_token=kind.is_token if kind.is_token is not None else spec.is_token,
        )
    return None if spec.any_of else replace(spec, any_of=tuple(kinds))


def _one_kind(stream: Stream, many: bool) -> ObjectFilter | None:
    from .nouns import SUPERTYPE_WORDS, TYPE_WORDS, singular

    article = bool(stream.accept("a", "an"))
    kind = ObjectFilter(zones=_ANYWHERE)
    token = stream.peek()
    if not article and token.lower in SUPERTYPE_WORDS and token.lower != "basic":
        stream.next()
        if stream.peek().lower in TYPE_WORDS or singular(stream.peek().text) is not None:
            return None
        return replace(kind, supertypes_all=SUPERTYPE_WORDS[token.lower])
    if not article and not many:
        return None
    if token.lower in ("token", "tokens"):
        stream.next()
        return replace(kind, is_token=True)
    if token.lower in TYPE_WORDS and TYPE_WORDS[token.lower] is not CardType.NONE:
        stream.next()
        read = replace(kind, types_all=TYPE_WORDS[token.lower])
    else:
        subtype = singular(token.text) if token.text[:1].isupper() else None
        if subtype is None:
            return None
        stream.next()
        read = replace(kind, subtypes_all=(subtype,))
    # "an artifact creature", "an enchantment card": said whole elsewhere.
    after = stream.peek()
    if after.lower in TYPE_WORDS or after.lower in ("card", "cards", "token", "tokens", "spell", "spells") or singular(after.text) and after.text[:1].isupper():
        return None
    return read


def _whose_it_is(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """Whose it is, said last: "spells with flash *you cast*", "a creature
    with flying *you control*"."""
    from .nouns import _ownership

    if spec.controller is not ControllerRelation.ANY or spec.owner is not ControllerRelation.ANY or spec.source_only or spec.remembered:
        return None
    if stream.peek(-1).text == "," or not stream.at("you", "your", "an"):
        return None
    if spec.zones == frozenset({Zone.STACK}):
        if not any(stream.at_phrase(words) for words in ("you cast", "you control", "your opponents cast", "an opponent casts")):
            return None
    elif not any(stream.at_phrase(words) for words in ("you control", "you don't control", "your opponents control", "an opponent controls")):
        return None
    found = _ownership(stream, spec)
    return None if found == spec else found


def _no_abilities(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """"with no abilities" (Muraganda Petroglyphs), "creatures with abilities":
    what it has now, given and lost ones too (CR 613.1f)."""
    if spec.designated:
        return None
    for said in ("with no abilities", "with abilities"):
        if stream.accept_phrase(said):
            return replace(spec, designated=said)
    return None


def _no_counters(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """"with no counters on them", "without a counter on it" (CR 122.1)."""
    from .nouns import _counter_type

    if stream.accept_phrase("without a") or stream.accept_phrase("with no"):
        kind = "*" if stream.accept("counter", "counters") else _counter_type(stream)
        if kind and (stream.accept_phrase("on them") or stream.accept_phrase("on it")):
            had = ObjectFilter(has_counter=kind, counter_constraint=NumericConstraint.at_least(1), zones=_ANYWHERE)
            return replace(spec, not_matching=(*spec.not_matching, had))
    return None

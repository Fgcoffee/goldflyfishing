"""What mana may be spent on (CR 106.6): "Spend this mana only to cast
creature spells or activate abilities of creatures", "This mana can't be
spent to cast nonartifact spells".

Each is read whole or not at all: a purpose left out would make the mana
narrower than the card, and a limit left out would make it general-purpose.
"""

from __future__ import annotations

from dataclasses import replace

from ..rules.cr100_game_concepts.cr106_mana import SpendOnlyOn
from ..rules.kernel.enums import Zone
from ..rules.kernel.query import ControllerRelation, ObjectFilter
from .nouns import parse_object_filter
from .tokens import Stream

_ON_THE_STACK = frozenset({Zone.STACK})
_ANY_ABILITY = ObjectFilter(zones=frozenset())

#: Costs that are neither a spell's nor an ability's, or only some
#: abilities', by the name the engine gives them (``PaymentContext.named``).
_NAMED = (
    ("foretell cards", "foretell"),
    ("foretell a card from your hand", "foretell"),
    ("turn permanents face up", "turn face up"),
    ("turn a permanent face up", "turn face up"),
    ("turn creatures face up", "turn face up"),
    ("activate equip abilities", "equip"),
    ("activate an equip ability", "equip"),
    ("activate power-up abilities", "power-up"),
    ("gain a class level", "class level"),
)
_VERBS = ("cast", "activate", "foretell", "turn", "gain", "unlock", "pay", "to")


def spending(stream: Stream) -> SpendOnlyOn | None:
    """The restriction a sentence states, or ``None`` with the stream where it was."""
    mark = stream.mark()
    if stream.accept_phrase("spend this mana only"):
        start = stream.mark()
        if stream.accept_phrase("on costs that contain {X}"):
            return SpendOnlyOn(key=_said(stream, start), purposes=("{X}",))
        found = _purposes(stream) if stream.accept("to") else None
        if found is not None:
            return replace(found, key=_said(stream, start))
    elif stream.accept_phrase("this mana can't be spent to cast"):
        spell = _spells(stream)
        if spell is not None:
            return SpendOnlyOn(key="anything but " + _said(stream, mark + 6), filter=spell, forbids=True)
    stream.reset(mark)
    return None


def _said(stream: Stream, start: int) -> str:
    return " ".join(t.text for t in stream.tokens[start : stream.mark()]).replace(" ,", ",")


def _purposes(stream: Stream) -> SpendOnlyOn | None:
    """"cast creature spells or activate abilities of creatures", "foretell a
    card from your hand or cast an instant or sorcery spell"."""
    spells: ObjectFilter | None = None
    sources: ObjectFilter | None = None
    named: list[str] = []
    while True:
        known = next((name for words, name in _NAMED if stream.accept_phrase(words)), None)
        if known is not None:
            named.append(known)
        elif spells is None and stream.accept("cast"):
            spells = _spells(stream)
            if spells is None:
                return None
        elif sources is None and stream.accept("activate"):
            sources = _abilities_of(stream)
            if sources is None:
                return None
        else:
            return None
        look = stream.mark()
        stream.skip_punct(",")
        stream.accept("or", "and")
        if not stream.at(*_VERBS):
            stream.reset(look)
            return SpendOnlyOn(key="", filter=spells, abilities=sources, purposes=tuple(named))
        stream.accept("to")


def _abilities_of(stream: Stream) -> ObjectFilter | None:
    """"abilities", "an ability of a creature source of the chosen type"."""
    if not (stream.accept("abilities") or stream.accept_phrase("an ability")):
        return None
    if not stream.accept("of"):
        return _ANY_ABILITY
    source = parse_object_filter(stream)
    # An ability's source may be a card in a hand or graveyard (CR 113.7).
    return None if source is None else replace(source, zones=frozenset(), count=None)


def _spells(stream: Stream) -> ObjectFilter | None:
    """"a creature spell of the chosen type or a legendary creature spell",
    "spells with mana value 5 or greater or spells with {X} in their mana
    costs": one of them."""
    kinds: list[ObjectFilter] = []
    while True:
        spell = _spell(stream)
        if spell is None:
            return None
        kinds.append(spell)
        look = stream.mark()
        if not stream.accept("or", "and") or stream.at(*_VERBS) or stream.at("that"):
            stream.reset(look)
            break
    if len(kinds) == 1:
        return kinds[0]
    return ObjectFilter(zones=_ON_THE_STACK, any_of=tuple(kinds))


def _spell(stream: Stream) -> ObjectFilter | None:
    spec = parse_object_filter(stream)
    if spec is None:
        return None
    if spec.is_commander:
        # "to cast your commander" (Jeweled Lotus): the spell, not the permanent.
        return replace(spec, zones=_ON_THE_STACK, count=None)
    if spec.is_ability is not False:
        return None
    if spec.zones != _ON_THE_STACK:
        # "spells from your graveyard", "from exile": where it is cast from (CR 601.2a).
        owner = ControllerRelation.ANY if spec.owner is ControllerRelation.YOU else spec.owner
        spec = replace(spec, zones=_ON_THE_STACK, cast_from=spec.zones, owner=owner)
    if stream.accept_phrase("from anywhere other than your hand"):
        spec = replace(spec, not_cast_from=frozenset({Zone.HAND}))
    if stream.accept_phrase("with {X} in its mana cost") or stream.accept_phrase("with {X} in their mana costs"):
        spec = replace(spec, mana_cost_has_x=True)
    elif stream.accept_phrase("without {X} in its mana cost"):
        spec = replace(spec, mana_cost_has_x=False)
    return replace(spec, count=None)

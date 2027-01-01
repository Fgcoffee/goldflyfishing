"""Permission to play cards from somewhere other than the hand.

A player may play a land or cast a spell only from a zone a rule or an effect
allows (CR 305.1, 601.3). These sentences are such effects:

* standing ones, for as long as the permanent has the ability - "You may play
  lands from your graveyard" (Crucible of Worlds), "You may cast creature
  spells from the top of your library", "Once during each of your turns, you
  may cast a creature spell from your graveyard" (Karador);
* a card's own, which works from the zone it names (CR 113.6) - "You may cast
  this card from your graveyard as long as you control a Zombie";
* ones a spell or ability leaves behind, for a stated time - "Until the end of
  your next turn, you may play those cards", "You may play that card for as
  long as it remains exiled".

All become one PERMISSION effect with an entry per act it allows (playing a
land, casting a spell). A sentence with no stated time in a resolving spell or
ability is an instruction carried out then and there (CR 608.2g) and is not
read here.
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace

from ..rules.cr100_game_concepts.cr118_costs import AlternativeCost, Cost, CostComponent, CostKind
from ..rules.cr500_turn_structure.restrictions import Act, Restriction
from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.enums import CardType, Duration, Zone
from ..rules.kernel.query import (
    YOU,
    Condition,
    ConditionKind,
    ControllerRelation,
    ObjectFilter,
    Value,
    ValueKind,
)
from .nouns import parse_object_filter
from .tokens import Stream

#: Whether the line being read is a permanent's static ability, where a
#: permission needs no stated time: it lasts as long as the ability does.
_STATIC: ContextVar[bool] = ContextVar("_STATIC", default=False)

REMEMBERED = ObjectFilter(remembered=True)
#: "You may cast it *from your graveyard* this turn": the card spoken of, or
#: this card itself where the ability works from the graveyard (``compile``).
IN_YOUR_GRAVEYARD = ObjectFilter(remembered=True, zones=frozenset({Zone.GRAVEYARD}))

#: CR 205.3i. "Forests" in "you may play Forests from your graveyard" are lands
#: without the word being there.
_LAND_TYPES = frozenset(
    {
        "Plains", "Island", "Swamp", "Mountain", "Forest", "Desert", "Gate", "Lair", "Locus",
        "Cave", "Sphere", "Town", "Mine", "Power-Plant", "Tower", "Urza's", "Planet",
    }
)

_THOSE = (
    "that card", "those cards", "it", "them", "the exiled card", "the exiled cards",
    "cards exiled this way", "the card exiled this way", "those exiled cards",
)  # fmt: skip

#: After "from among": the cards just exiled or revealed.
AMONG_THOSE = (
    "those cards",
    "them",
    "those exiled cards",
    "the exiled cards",
    "those nonland cards",
    "cards exiled this way",
    "the cards exiled this way",
    "the nonland cards exiled this way",
    "cards revealed this way",
    "the revealed cards",
)

_DURATIONS = (
    ("until end of turn", Duration.END_OF_TURN),
    ("this turn", Duration.END_OF_TURN),
    ("until the end of your next turn", Duration.END_OF_YOUR_NEXT_TURN),
    ("until end of your next turn", Duration.END_OF_YOUR_NEXT_TURN),
    ("until your next end step", Duration.YOUR_NEXT_END_STEP),
    ("until your next turn", Duration.YOUR_NEXT_TURN),
    ("for as long as it remains exiled", Duration.WHILE_IN_ZONE),
    ("for as long as they remain exiled", Duration.WHILE_IN_ZONE),
    ("for as long as that card remains exiled", Duration.WHILE_IN_ZONE),
    ("for as long as those cards remain exiled", Duration.WHILE_IN_ZONE),
)

_ANY_MANA = (
    "you may spend mana as though it were mana of any color to cast",
    "you may spend mana as though it were mana of any type to cast",
    "mana of any type can be spent to cast",
)


@contextmanager
def standing(is_static: bool):
    """Read what follows as a static ability's text."""
    token = _STATIC.set(is_static)
    try:
        yield
    finally:
        _STATIC.reset(token)


def in_static_text() -> bool:
    return _STATIC.get()


def play_permission(stream: Stream) -> Effect | None:
    """One sentence of the kinds above, or None with the cursor untouched."""
    mark = stream.mark()
    found = _read(stream)
    if found is None:
        stream.reset(mark)
    return found


def _another_price(stream: Stream) -> Effect | None:
    """"You may pay {W}{U}{B}{R}{G} *rather than pay the mana cost for spells
    you cast*" (Fist of Suns; CR 118.9): leave to cast them that way, said of
    the spells rather than of the casting."""
    words = [token.text for token in stream.tokens[stream.pos :]]
    end = next((i for i, word in enumerate(words) if word == "."), len(words))
    found = re.fullmatch(
        r"(?P<when>once [^,]* , )?you may (?P<cost>(?:pay|collect) .+?) rather than pay the mana cost for (?P<what>(?:(?!,).)*?\bspells?) you cast"
        r"(?: from your (?P<hand>hand))?(?P<more>(?: with [^,]*)?)(?P<where> , where x is .*)?",
        " ".join(words[:end]),
        re.IGNORECASE,
    )
    if found is None or not _STATIC.get():
        return None
    its = "their mana costs" if found["what"].endswith("spells") else "its mana cost"
    verb, _, cost = found["cost"].partition(" ")
    verb = verb.lower()
    way = f"without paying {its}" if cost == "{0}" else f"by {verb}ing {cost} rather than paying {its}"
    place = " from your hand" if found["hand"] else ""
    sentence = Stream.of(f"{found['when'] or ''}you may cast {found['what']}{found['more']}{place} {way}.")
    act = _read(sentence)
    if act is None or not sentence.at("."):
        return None
    stream.reset(stream.pos + end - len((found["where"] or "").split()))
    return act


def _read(stream: Stream) -> Effect | None:
    priced = _another_price(stream)
    if priced is not None:
        return priced
    duration = _duration(stream)
    if duration is not None and not stream.accept(","):
        return None
    window, uses = _window(stream) if duration is None else (None, 0)
    looked = _may_look_at_them(stream)
    if not stream.accept_phrase("you may") or not stream.at("play", "cast"):
        return None

    one = stream.peek(1).lower in ("a", "an", "one")
    allowed = _allowed(stream)
    if allowed is None:
        return None
    named, entries = allowed
    theirs = REMEMBERED
    if stream.pos >= 3 and [stream.tokens[stream.pos - i].lower for i in (3, 2, 1)] == ["from", "your", "graveyard"]:
        theirs = IN_YOUR_GRAVEYARD
    if looked is not None:
        # "You may look at cards exiled with this, and you may play lands
        # and cast spells from among those cards."
        if not named or any(spec is None for _, spec in entries):
            return None
        named, entries = False, [(act, _from(spec, looked)) for act, spec in entries]
    one = one and uses == 0 and all(spec is not None for _, spec in entries)
    if named and one:
        uses = 1  # "you may cast *a* spell from among those cards"

    free = _free(stream)
    price = None if free else cast_by_paying(stream)
    if duration is None:
        duration = _duration(stream)
    free = free or _free(stream)
    any_mana = _any_mana(stream)
    if named and all(spec is None for _, spec in entries):
        only = _if_its(stream)
        if only is not None:
            entries = [(act, only) for act, _ in entries]
    if not _ends(stream):
        return None
    riders = _riders(stream)
    any_mana = any_mana or riders.pop("any_mana", False)
    if price is None:
        price = riders.pop("cost", None)
    if "cost" in riders or (free and price is not None):
        return None

    if duration is None:
        if not _STATIC.get() or named:
            return None
        duration = Duration.PERMANENT
    elif _STATIC.get() and not window:
        # "This turn" in a static ability's text says nothing a permanent can
        # hold; the sentence isn't one of these.
        return None

    if any(spec is not None and Zone.HAND in spec.zones for _, spec in entries) and not free and price is None:
        # Playing from the hand needs no permission: the sentence says
        # something else that isn't read here.
        return None

    apart = one and uses == 0 and duration is Duration.PERMANENT and len(entries) == 2
    if apart:
        uses = 1  # "During each of your turns, you may play *a* land and cast *a* spell" (Coram)
    if one and duration is not Duration.PERMANENT:
        # "Until end of turn, you may cast a creature spell from among cards
        # exiled with this artifact" (Idol of Endurance): that one.
        uses = 1
    text = "may play from elsewhere"
    restrictions = tuple(
        Restriction(
            act=act,
            subject=spec,
            players=YOU,
            per_turn=uses,
            without_paying=free and act is Act.CAST_SPELL,
            any_mana=any_mana and act is Act.CAST_SPELL,
            text=text,
            **({"cost": price, **riders} if act is Act.CAST_SPELL else {}),
        )
        for act, spec in entries
    )
    effect = Effect(
        EffectKind.PERMISSION,
        targets=theirs if named else None,
        players=YOU,
        duration=duration,
        restrictions=restrictions,
        text=text,
    )
    if apart:
        # One of each: every permission counts its own uses.
        each = tuple(replace(effect, restrictions=(r,)) for r in restrictions)
        effect = Effect(EffectKind.SEQUENCE, children=each, text=text)
    if window is None:
        return effect
    return Effect(
        EffectKind.CONDITIONAL, condition=window, children=(effect,), text=window.text
    )


# ---------------------------------------------------------------------------
# When, and for how long
# ---------------------------------------------------------------------------


def _duration(stream: Stream) -> Duration | None:
    for words, duration in _DURATIONS:
        if stream.accept_phrase(words):
            return duration
    return None


def _window(stream: Stream) -> tuple[Condition | None, int]:
    """"Once during each of your turns," - your turn, and one use of it."""
    mark = stream.mark()
    uses = 1 if stream.accept("once") else 0
    if stream.accept_phrase("during each of your turns") or stream.accept_phrase(
        "on each of your turns"
    ):
        window = Condition(kind=ConditionKind.IS_YOUR_TURN, text="it's your turn")
    elif uses and stream.accept_phrase("each turn"):
        window = None
    else:
        stream.reset(mark)
        return None, 0
    if not stream.accept(","):
        stream.reset(mark)
        return None, 0
    return window, uses


def _may_look_at_them(stream: Stream) -> ObjectFilter | None:
    """"You may look at (the) cards exiled with this creature, and": which
    cards they are; looking at them is nothing the rules need (CR 406.3a)."""
    mark = stream.mark()
    if stream.accept_phrase("you may look at"):
        kept = exiled_with_this(stream)
        stream.skip_punct(",")
        if kept is not None and stream.accept("and"):
            return kept
    stream.reset(mark)
    return None


def _if_its(stream: Stream) -> ObjectFilter | None:
    """"(Until your next turn, you may cast it) if it's an instant or sorcery
    spell" (Nivix, Aerie of the Firemind): which of those cards."""
    mark = stream.mark()
    if stream.accept("if") and stream.accept("it's"):
        described = parse_object_filter(stream)
        if described is not None and not described.up_to and described.controller is ControllerRelation.ANY:
            return replace(described, count=None, zones=frozenset(), is_ability=None)
    stream.reset(mark)
    return None


def _free(stream: Stream) -> bool:
    return stream.accept_phrase("without paying its mana cost") or stream.accept_phrase(
        "without paying their mana costs"
    )


def _any_mana(stream: Stream) -> bool:
    """", and mana of any type can be spent to cast that spell"."""
    mark = stream.mark()
    stream.skip_punct(",")
    if stream.accept("and") and any(stream.accept_phrase(words) for words in _ANY_MANA):
        if any(
            stream.accept_phrase(words)
            for words in ("that spell", "those spells", "it", "them", "spells this way")
        ):
            return True
    stream.reset(mark)
    return False


_MANA_RIDERS = (
    "mana of any type can be spent to cast those spells",
    "mana of any type can be spent to cast that spell",
    "if you cast a spell this way , mana of any type can be spent to cast it",
    "mana of any type can be spent to cast spells this way",
    "mana of any type can be spent to cast a spell this way",
    "if you cast a spell this way , you may spend mana as though it were mana of any color to cast it",
    "if you cast a spell this way , you may spend mana as though it were mana of any type to cast it",
)
_EXILE_RIDERS = (
    "if a spell cast this way would be put into your graveyard , exile it instead",
    "if a spell cast this way would be put into a graveyard , exile it instead",
    "if that spell would be put into your graveyard , exile it instead",
    "if that spell would be put into a graveyard , exile it instead",
    "if that spell would be put into a graveyard this turn , exile it instead",
)


#: "If you cast a spell this way, that creature enters with a finality counter
#: on it": the nouns are the ones the permission's own spells become.
_BECOMES = ("that creature", "that artifact", "that artifact creature", "that permanent", "that enchantment")


def _riders(stream: Stream) -> dict:
    """The sentences after it that say more about "a spell cast this way", as
    the ``Restriction`` fields they set."""
    said: dict = {}
    while True:
        mark = stream.mark()
        if not stream.accept("."):
            break
        found = _rider(stream)
        if not found or found.keys() & said.keys():
            stream.reset(mark)
            break
        said |= found
    return said


def _rider(stream: Stream) -> dict | None:
    if any(stream.accept_phrase(words) for words in _MANA_RIDERS):
        return {"any_mana": True}
    if any(stream.accept_phrase(words) for words in _EXILE_RIDERS):
        return {"exile_after": True}
    if any(stream.accept_phrase(words) for words in ("spells you cast this way cost", "a spell cast this way costs", "each spell cast this way costs")):
        cost = stream.peek().text
        more = _COST_CHANGE.fullmatch(cost)
        if more is not None:
            stream.next()
            if stream.at("more", "less") and stream.peek(1).lower == "to" and stream.peek(2).lower == "cast":
                sign = 1 if stream.next().lower == "more" else -1
                stream.next()
                stream.next()
                return {"cost_change": sign * int(more.group(1))}
        return None
    if not stream.accept_phrase("if you cast a spell this way ,"):
        return None
    if stream.accept_phrase("you may cast it as though it had flash"):
        return {"as_flash": True}
    if any(stream.accept_phrase(words) for words in _BECOMES):
        if stream.accept_phrase("enters tapped"):
            return {"enters_tapped": True}
        if stream.accept_phrase("enters with a finality counter on it"):
            return {"enters_with": "finality"}
        return None
    stream.accept("you")
    if stream.accept("pay"):
        amount = _its_mana_value(stream)
        if amount and stream.accept("rather") and stream.accept("than") and stream.accept("pay", "paying"):
            if stream.accept_phrase("its mana cost"):
                return {"cost": AlternativeCost(cost=Cost((_life_equal_to_it(),)), text="pay life rather than its mana cost")}
    return None


_COST_CHANGE = re.compile(r"\{(\d+)\}")
_ITS_MANA_VALUE = ("its mana value", "that spell's mana value", "the spell's mana value", "that card's mana value")


def _its_mana_value(stream: Stream) -> bool:
    """"(pay) life equal to its mana value"."""
    return stream.accept_phrase("life equal to") and any(stream.accept_phrase(words) for words in _ITS_MANA_VALUE)


def _life_equal_to_it() -> CostComponent:
    return CostComponent(CostKind.PAY_LIFE, amount=Value(kind=ValueKind.MANA_VALUE), text="pay life")


#: "By *sacrificing* a land": the cost's own verb.
_COST_VERBS = {
    "paying": "pay", "sacrificing": "sacrifice", "discarding": "discard", "exiling": "exile",
    "removing": "remove", "tapping": "tap", "foraging": "forage", "returning": "return", "revealing": "reveal",
    "collecting": "collect",
}


def cast_by_paying(stream: Stream) -> AlternativeCost | None:
    """"(You may cast this card from your graveyard) by paying 3 life and
    discarding a card in addition to paying its other costs", "... by paying
    {3} rather than paying its mana cost" (CR 118.8, 118.9)."""
    mark = stream.mark()
    stream.skip_punct(",")
    if not stream.accept("by"):
        stream.reset(mark)
        return None
    found = _cost_so_said(stream)
    if found is not None:
        for words, on_top in (
            ("rather than paying its mana cost", False),
            ("rather than paying their mana costs", False),
            ("rather than paying the spell's mana cost", False),
            ("in addition to paying its other costs", True),
            ("in addition to paying their other costs", True),
        ):
            if stream.accept_phrase(words):
                return AlternativeCost(cost=found, pays_mana_cost=on_top, text=f"cast it this way {words}")
    stream.reset(mark)
    return None


def _cost_so_said(stream: Stream) -> Cost | None:
    from .costs import parse_cost

    if stream.accept("paying"):
        if _its_mana_value(stream):
            return Cost((_life_equal_to_it(),))
        if stream.accept_phrase("an amount of {e} equal to"):
            if any(stream.accept_phrase(words) for words in _ITS_MANA_VALUE):
                return Cost(
                    (CostComponent(CostKind.PAY_ENERGY, amount=Value(kind=ValueKind.MANA_VALUE), text="pay energy"),)
                )
            return None
        stream.pos -= 1
    words: list[str] = []
    while not (stream.done or stream.at(".") or stream.at_phrase("rather than") or stream.at_phrase("in addition to")):
        token = stream.next()
        after = words[-1] if words else ","
        if token.lower in _COST_VERBS and after in (",", "and"):
            if after == "and":
                words[-1] = ","
            words.append(_COST_VERBS[token.lower])
        else:
            words.append(token.text)
    if not words or words[0] not in _COST_VERBS.values():
        return None
    cost, _ = parse_cost(" ".join(words))
    return cost


def _ends(stream: Stream) -> bool:
    """The sentence is over, or goes on with a condition read elsewhere."""
    return (
        stream.done
        or stream.at(".")
        or stream.at_phrase("as long as")
        or stream.at("if", "unless")
    )


# ---------------------------------------------------------------------------
# What may be played, and from where
# ---------------------------------------------------------------------------


def _allowed(stream: Stream):
    """(whether the cards are ones already spoken of, an entry per act)."""
    verb = stream.next().lower
    acts = (Act.PLAY_LAND, Act.CAST_SPELL) if verb == "play" else (Act.CAST_SPELL,)

    for words in _THOSE:
        if stream.accept_phrase(words):
            stream.accept_phrase("from exile") or stream.accept_phrase("from your graveyard")
            return True, [(act, None) for act in acts]

    if stream.accept_phrase("this card") or stream.accept_phrase("this creature"):
        zones = _own_zones(stream)
        if zones is None:
            return None
        subject = ObjectFilter(source_only=True, zones=zones)
        return False, [(act, subject) for act in acts]

    if stream.accept_phrase("one of those cards"):
        return True, [(act, ObjectFilter(zones=frozenset())) for act in acts]

    mark = stream.mark()
    stream.accept("a")
    kept = exiled_with_this(stream)
    if kept is not None:
        return False, [(act, kept) for act in acts]  # "you may play a card exiled with this"
    stream.reset(mark)

    if verb == "play" and stream.accept_phrase("the top card of your library"):
        return False, [(act, _TOP) for act in acts]

    wanted = _wanted(stream, verb)
    if wanted is None:
        return None
    mark = stream.mark()
    if verb == "play" and stream.accept("and", "or") and stream.accept("cast"):
        more = _wanted(stream, "cast")
        if more is None:
            return None
        wanted += more
    else:
        stream.reset(mark)

    if wanted[-1][1].from_pile:
        # "spells from among them", read whole by the noun phrase
        return True, [(act, replace(spec, zones=frozenset(), from_pile=False)) for act, spec in wanted]
    if stream.at("exiled"):
        # "You may play cards exiled with this", "cast a card exiled with it"
        stream.pos -= 1
        kept = exiled_with_this(stream)
        return None if kept is None else (False, [(act, _from(spec, kept)) for act, spec in wanted])
    if wanted[-1][1].has_counter and wanted[-1][1].zones == {Zone.EXILE}:
        return False, wanted  # "cards you don't own with stash counters on them from exile"
    said = _said_with_the_noun(wanted[-1][1])
    if said is not None:
        places = [said, *_or_place(stream)]
        return False, [(act, _from(spec, place)) for act, spec in wanted for place in places]
    if stream.at("by", "without") and verb == "cast":
        # "You may cast an enchantment spell by paying life ...", "you may cast
        # Dragon spells without paying their mana costs": a cost, or none, for
        # a spell cast from where it could be anyway (CR 118.9).
        return False, [(act, _from(spec, _ANYWAY)) for act, spec in wanted]
    if not stream.accept("from"):
        return None
    if stream.accept("among"):
        if any(stream.accept_phrase(words) for words in AMONG_THOSE):
            return True, [(act, replace(spec, zones=frozenset())) for act, spec in wanted]
        kept = exiled_with_this(stream) or cards_somewhere(stream)
        return None if kept is None else (False, [(act, _from(spec, kept)) for act, spec in wanted])
    place = _place(stream)
    if place is None:
        return None
    places = [place, *_or_place(stream)]
    return False, [(act, _from(spec, one)) for act, spec in wanted for one in places]


def _from(spec: ObjectFilter, place: ObjectFilter) -> ObjectFilter:
    return replace(
        spec,
        zones=place.zones,
        from_top=place.from_top,
        owner=place.owner,
        linked_to_source=place.linked_to_source,
        designated=place.designated or spec.designated,
        has_counter=place.has_counter or spec.has_counter,
        counter_constraint=place.counter_constraint if place.has_counter else spec.counter_constraint,
    )


def cards_somewhere(stream: Stream) -> ObjectFilter | None:
    """"(from among) cards in your graveyard that were milled this turn",
    "cards you own in exile with croak counters on them": a graveyard's or
    exile's cards, and no more said of them than the place carries."""
    mark = stream.mark()
    stream.accept("the")
    if stream.at("cards"):
        kept = parse_object_filter(stream)
        if kept is not None and kept.zones in ({Zone.GRAVEYARD}, {Zone.EXILE}) and (kept.designated or kept.has_counter):
            if kept == ObjectFilter(
                zones=kept.zones, owner=kept.owner, designated=kept.designated, has_counter=kept.has_counter,
                counter_constraint=kept.counter_constraint,
            ):
                return kept
    stream.reset(mark)
    return None


def exiled_with_this(stream: Stream) -> ObjectFilter | None:
    """"(The) cards (you own) exiled with this artifact" (CR 607.2a)."""
    mark = stream.mark()
    stream.accept("the")
    if stream.at("cards", "card"):
        kept = parse_object_filter(stream)
        if kept is not None and kept.linked_to_source and kept == ObjectFilter(
            zones=kept.zones, linked_to_source=True, owner=kept.owner
        ):
            return kept
    stream.reset(mark)
    return None


def _or_place(stream: Stream) -> list[ObjectFilter]:
    """"From your hand or the top of your library": the second place."""
    mark = stream.mark()
    if stream.accept("or"):
        stream.accept("from")
        place = _place(stream)
        if place is not None:
            return [place]
    stream.reset(mark)
    return []


def _said_with_the_noun(spec: ObjectFilter) -> ObjectFilter | None:
    """"Lands from your graveyard", which the noun phrase reads whole."""
    for place in (_GRAVEYARD, _HAND):
        if spec.zones == place.zones and spec.owner is ControllerRelation.YOU:
            return place
    return None


_TOP = ObjectFilter(
    zones=frozenset({Zone.LIBRARY}), from_top=1, owner=ControllerRelation.YOU
)
_GRAVEYARD = ObjectFilter(zones=frozenset({Zone.GRAVEYARD}), owner=ControllerRelation.YOU)
_ANYWAY = ObjectFilter(zones=frozenset({Zone.HAND, Zone.COMMAND}), owner=ControllerRelation.YOU)
_HAND = ObjectFilter(zones=frozenset({Zone.HAND}), owner=ControllerRelation.YOU)


def _place(stream: Stream) -> ObjectFilter | None:
    if stream.accept_phrase("your graveyard"):
        return _GRAVEYARD
    if stream.accept_phrase("the top of your library"):
        return _TOP
    if stream.accept_phrase("your hand"):
        return _HAND
    return None


def _own_zones(stream: Stream) -> frozenset[Zone] | None:
    """"From your graveyard or from exile"."""
    zones = set()
    while stream.accept("from"):
        if stream.accept_phrase("your graveyard"):
            zones.add(Zone.GRAVEYARD)
        elif stream.accept("exile"):
            zones.add(Zone.EXILE)
        else:
            return None
        if not stream.accept("or"):
            break
    return frozenset(zones) or None


def _wanted(stream: Stream, verb: str):
    """"Lands", "cards", "Desert lands"; "spells", "a permanent spell with mana
    value 2 or less". The count in "a creature spell" is the use the window
    already counts, so it isn't kept."""
    mark = stream.mark()
    if verb == "play" and stream.accept("a") and stream.at("card") or stream.at("cards"):
        cards = parse_object_filter(stream)
        if cards is not None and cards.has_counter and cards.zones == {Zone.EXILE}:
            cards = replace(cards, count=None)
            return [(Act.PLAY_LAND, cards), (Act.CAST_SPELL, cards)]
    stream.reset(mark)
    if verb == "play" and stream.accept("cards"):
        return [(Act.PLAY_LAND, ObjectFilter()), (Act.CAST_SPELL, ObjectFilter())]
    spec = parse_object_filter(stream)
    if spec is None or spec.controller is not ControllerRelation.ANY:
        return None
    if spec.source_only or spec.remembered or spec.up_to or spec.other_than_source:
        return None
    spec = replace(spec, count=None, is_ability=None)
    if verb == "play":
        if not _lands(spec):
            return None
        return [(Act.PLAY_LAND, spec)]
    if spec.types_all & CardType.LAND:
        return None
    return [(Act.CAST_SPELL, spec)]


def _lands(spec: ObjectFilter) -> bool:
    if spec.types_all & CardType.LAND:
        return True
    named = {*spec.subtypes_all, *spec.subtypes_any}
    return bool(named) and named <= _LAND_TYPES

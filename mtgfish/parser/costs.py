"""Parsing activation costs (CR 601.2f, 602.1).

A cost is a comma-separated list of components, and the components are a small
closed set: mana, tapping, sacrificing, discarding, paying life, removing
counters. Anything else, and the ability fails - a cost the engine cannot
charge would let a card be activated for free, which is worse than the card not
working at all.
"""

from __future__ import annotations

from dataclasses import replace

from ..rules.cr100_game_concepts.cr106_mana import ManaCost, UnknownManaSymbol
from ..rules.cr100_game_concepts.cr118_costs import EXILE_ZONES, Cost, CostComponent, CostKind
from ..rules.kernel.enums import Zone
from ..rules.kernel.query import ObjectFilter, Value, ValueKind
from .nouns import SELF_NOUNS, chosen_count, parse_object_filter, parse_value
from .tokens import Stream, TokenKind

SELF = ObjectFilter(source_only=True)
#: Counters of whatever kind (``GameObject.ANY_COUNTER``).
ANY_COUNTER = "*"


def parse_cost(text: str) -> tuple[Cost | None, str]:
    """Read a whole cost. Returns ``(None, reason)`` if any part is unreadable."""
    stream = Stream.of(text)
    _skip_keyword_prefix(stream)
    components: list[CostComponent] = []

    while not stream.done:
        stream.skip_punct(",")
        # "Pay 1 life and exile a blue card from your hand" - components are
        # joined by "and" as often as by a comma, and reading only one
        # separator failed the whole cost at the first conjunction.
        stream.accept("and")
        stream.skip_punct(",")
        if stream.done:
            break
        component = (
            _pronoun_for_this(stream, components)
            or _component(stream)
            or _sacrifice_continued(stream, components)
        )
        if component is None:
            return None, f"unreadable cost component at {stream.peek().text!r}"
        components.append(component)

    if not components:
        return None, "empty cost"
    return Cost(tuple(components)), ""


def _pronoun_for_this(stream: Stream, components: list[CostComponent]):
    """"Remove three quest counters from this enchantment and sacrifice it."

    After a component that acts on this permanent, "it" is that permanent:
    no other object has been named. Read only there - elsewhere a pronoun in a
    cost has no referent the payment can charge, and the cost stays unread.
    """
    last = components[-1].filter if components else None
    if last is None or not last.source_only:
        return None
    mark = stream.mark()
    if stream.accept_phrase("sacrifice it"):
        return CostComponent(
            CostKind.SACRIFICE, filter=SELF, amount=Value.of(1), text="sacrifice this"
        )
    if stream.accept_phrase("exile it"):
        return CostComponent(
            CostKind.EXILE_FROM_BATTLEFIELD, filter=SELF, amount=Value.of(1), text="exile this"
        )
    if stream.accept_phrase("return it to its owner's hand"):
        return CostComponent(
            CostKind.RETURN_TO_HAND, filter=SELF, amount=Value.of(1), text="return this to hand"
        )
    stream.reset(mark)
    return None


def _skip_keyword_prefix(stream: Stream) -> None:
    """A keyword name before the cost: "Boast - {1}{R}", "Exhaust - {2}".

    The keyword itself carries the timing rule and is expanded elsewhere by
    the keyword registry; here it is only in the way. Consumed rather than
    modelled, and only when a dash follows, so an ordinary cost that happens
    to start with a word is untouched.
    """
    mark = stream.mark()
    words = 0
    while words < 3 and stream.peek().kind is TokenKind.WORD:
        stream.next()
        words += 1
        if stream.peek().text in ("-", "--"):
            stream.next()
            return
    # "Descend 8 - {T}, Exile this artifact": an ability word with a number
    # (CR 207.2c); the ability spells out its own restriction.
    stream.reset(mark)
    if stream.accept("descend") and stream.accept_number() is not None and stream.peek().text in ("-", "--"):
        stream.next()
        return
    stream.reset(mark)


def _component(stream: Stream) -> CostComponent | None:
    mark = stream.mark()
    if stream.accept("exile", "sacrifice", "tap", "untap", "return") and stream.at_phrase("one or more"):
        # "Exile one or more creature cards from your graveyard" (Corpseweft):
        # as many as the player likes, which no component says; charged as
        # one, the "for each card exiled this way" would always be one.
        return None
    stream.reset(mark)
    return (
        _loyalty(stream)
        or _mana(stream)
        or _tap(stream)
        or _tap_other(stream)
        or _exert(stream)
        or _sacrifice(stream)
        or _discard(stream)
        or _pay_life(stream)
        or _pay_energy(stream)
        or _pay_mana(stream)
        or _waterbend(stream)
        or _mill(stream)
        or _put_counters(stream)
        or _blight(stream)
        or _reveal(stream)
        or _behold(stream)
        or _collect_evidence(stream)
        or _forage(stream)
        or _remove_counters(stream)
        or _exile_self(stream)
        or _exile_from_zone(stream)
        or _return_to_hand(stream)
    )


def _uncounted(spec) -> bool:
    """"Sacrifice all permanents you control": no number of objects, which
    a cost charged per object would pay with one. Unread rather than
    charged as the cheapest reading.

    "Enchanted creature" / "equipped creature" names exactly one object -
    the permanent this one is attached to - so it is counted, not "all".
    """
    if spec.source_only:
        return False
    attached = spec.has_attached
    if attached is not None and attached.source_only:
        return False
    return spec.count is None


def _exert(stream: Stream) -> CostComponent | None:
    """"Exert this land" as a cost (CR 701.43a): it won't untap during your
    next untap step. Tapping it is a cost of its own, where there is one."""
    mark = stream.mark()
    if not stream.accept("exert"):
        return None
    if not stream.accept("this"):
        stream.reset(mark)
        return None
    stream.accept(*_SELF_NOUNS)
    stream.accept("card")
    return CostComponent(CostKind.EXERT_SELF, text="exert this")


def _tap_other(stream: Stream) -> CostComponent | None:
    """"Tap an untapped creature you control" - the Convoke-shaped cost.

    Distinct from ``{T}``, which taps the source. This taps something else,
    and the something else has to be untapped already for the cost to be
    payable at all.
    """
    mark = stream.mark()
    if not stream.accept("tap", "untap"):
        return None
    tapping = stream.tokens[mark].lower == "tap"

    spec = parse_object_filter(stream)
    if spec is None or chosen_count(spec) or _uncounted(spec):
        stream.reset(mark)
        return None
    return CostComponent(
        CostKind.TAP_OTHER if tapping else CostKind.UNTAP_OTHER,
        filter=spec,
        amount=spec.count or Value.of(1),
        text="tap another permanent" if tapping else "untap another permanent",
    )


def _pay_mana(stream: Stream) -> CostComponent | None:
    """"Pay {2}" written out, as opposed to a bare run of symbols."""
    mark = stream.mark()
    if not stream.accept("pay"):
        return None
    component = _mana(stream)
    if component is None:
        stream.reset(mark)
        return None
    return component


def _exile_self(stream: Stream) -> CostComponent | None:
    """"Exile this artifact", "Exile this creature" - a cost, not an effect.

    With no zone named, "this artifact" is a permanent and the cost is paid
    from the battlefield. The default was the graveyard, so Inquisitive Puppet
    paid by exiling some other card from the graveyard and stayed in play.
    """
    mark = stream.mark()
    if not stream.accept("exile"):
        return None
    if not stream.accept("this"):
        stream.reset(mark)
        return None
    stream.accept(*_SELF_NOUNS)
    # "Exile this card from your hand" (Simian Spirit Guide, the Force cycle).
    # Which zone it leaves decides whether the ability works from hand at all,
    # so the phrase has to be read rather than skipped.
    kind = CostKind.EXILE_FROM_BATTLEFIELD
    if stream.accept("from"):
        if stream.accept_phrase("your hand"):
            kind = CostKind.EXILE_FROM_HAND
        elif stream.accept_phrase("your graveyard"):
            kind = CostKind.EXILE_FROM_GRAVEYARD
        elif stream.accept_phrase("your library"):
            kind = CostKind.EXILE_FROM_LIBRARY
        else:
            return None
    return CostComponent(
        kind, filter=SELF, amount=Value.of(1), text="exile this"
    )


#: One shared list, imported rather than repeated - see nouns.SELF_NOUNS for
#: why keeping a second copy here was a bug rather than a convenience.
_SELF_NOUNS = SELF_NOUNS


def _loyalty(stream: Stream) -> CostComponent | None:
    """CR 606.1: "+1", "-3" or "0" before the colon of a loyalty ability.

    Only at the very start of a cost, because a bare number anywhere else is
    part of something else entirely - "{1}, Remove 3 charge counters" must not
    read its 3 as a loyalty change.

    The sign is the whole point: a plus adds counters and a minus removes them,
    and CR 606.3 forbids activating a minus ability without the loyalty to pay
    it. Reading "-3" as "3" would make every ultimate free.
    """
    if stream.mark() != 0:
        return None

    mark = stream.mark()
    sign = 1
    if stream.accept("-", "−"):
        sign = -1
    else:
        stream.accept("+")

    amount = stream.accept_number()
    if amount is None and sign < 0 and stream.accept("x"):
        # CR 107.7: a negative loyalty symbol may show an X, "[-X]". The
        # controller announces X as the ability is activated (CR 107.3a) and
        # the cost removes that many counters; CR 606.6 forbids announcing
        # more than the permanent has. Only the minus symbol carries one.
        if not stream.done:
            stream.reset(mark)
            return None
        return CostComponent(
            CostKind.LOYALTY,
            amount=Value(ValueKind.DIFFERENCE, operands=(Value.of(0), Value(ValueKind.X))),
            text="-X",
        )
    if amount is None:
        stream.reset(mark)
        return None
    # A loyalty cost is the entire cost; anything following means this was a
    # number belonging to some other component.
    if not stream.done:
        stream.reset(mark)
        return None

    return CostComponent(
        CostKind.LOYALTY,
        amount=Value.of(sign * amount),
        text=f"{sign * amount:+d}",
    )


def _mana(stream: Stream) -> CostComponent | None:
    """A run of mana symbols. {T} is tapping, not mana, so it is excluded."""
    symbols: list[str] = []
    while stream.peek().kind is TokenKind.SYMBOL and stream.peek().text not in (
        "{T}",
        "{Q}",
    ):
        symbols.append(stream.next().text)
    if not symbols:
        return None
    try:
        mana = ManaCost.parse("".join(symbols))
    except UnknownManaSymbol:
        # A symbol the mana system does not know - "{TK}" and friends from
        # nontraditional cards. An unreadable symbol makes the whole cost
        # unreadable, which fails the ability rather than charging less.
        return None
    return CostComponent(CostKind.MANA, mana=mana)


def _tap(stream: Stream) -> CostComponent | None:
    token = stream.peek()
    if token.text == "{T}":
        stream.next()
        return CostComponent(CostKind.TAP_SELF, text="{T}")
    if token.text == "{Q}":
        stream.next()
        return CostComponent(CostKind.UNTAP_SELF, text="{Q}")
    return None


def _sacrifice(stream: Stream) -> CostComponent | None:
    if not stream.accept("sacrifice"):
        return None
    if stream.accept("this"):
        stream.accept(*_SELF_NOUNS)
        return CostComponent(
            CostKind.SACRIFICE,
            filter=SELF,
            amount=Value.of(1),
            text="sacrifice this",
        )
    spec = parse_object_filter(stream)
    if spec is None or chosen_count(spec) or _uncounted(spec):
        return None
    # "Sacrifice *two* creatures" - the count lives on the noun phrase, as it
    # does for an exile cost. Charged as one, every such cost was half price
    # or less.
    return CostComponent(
        CostKind.SACRIFICE,
        filter=spec,
        amount=spec.count if spec.count is not None else Value.of(1),
        text="sacrifice",
    )


def _discard(stream: Stream) -> CostComponent | None:
    if not stream.accept("discard"):
        return None
    if stream.accept("this"):
        stream.accept("card")
        return CostComponent(
            CostKind.DISCARD,
            filter=SELF,
            amount=Value.of(1),
            text="discard this",
        )
    # "Discard your hand" - however many cards happen to be in it, which is
    # not a number the counted-noun path can express.
    from ..rules.kernel.query import PlayerFilter, PlayerScope, ValueKind

    _YOU = PlayerFilter(PlayerScope.YOU)
    if stream.accept_phrase("your hand") or stream.accept_phrase("their hand"):
        return CostComponent(
            CostKind.DISCARD,
            amount=Value(kind=ValueKind.CARDS_IN_HAND, players=_YOU),
            text="discard your hand",
        )
    amount = parse_value(stream) or Value.of(1)
    spec = parse_object_filter(stream)
    if spec is not None and chosen_count(spec):
        return None
    if spec is None and not stream.accept("card", "cards"):
        return None
    # "at random" says *how* the card is chosen (CR 701.9b): the game picks,
    # not the payer. Consumed and dropped, it made the cost a chosen discard -
    # the payer keeping the card that mattered - so it is a kind of its own.
    if stream.accept_phrase("at random"):
        return CostComponent(
            CostKind.DISCARD_AT_RANDOM, filter=spec, amount=amount, text="discard at random"
        )
    return CostComponent(
        CostKind.DISCARD, filter=spec, amount=amount, text="discard"
    )


def _pay_life(stream: Stream) -> CostComponent | None:
    mark = stream.mark()
    if not stream.accept("pay"):
        return None
    # "Pay life equal to the number of colors in your commander's identity" -
    # the amount comes after the word, not before it.
    look = stream.mark()
    if stream.accept("life") and stream.accept_phrase("equal to"):
        amount = parse_value(stream)
        if amount is not None:
            return CostComponent(CostKind.PAY_LIFE, amount=amount, text="pay life")
    stream.reset(look)

    amount = parse_value(stream)
    if amount is None or not stream.accept("life"):
        stream.reset(mark)
        return None
    return CostComponent(CostKind.PAY_LIFE, amount=amount, text="pay life")


#: How many counters a cost may take without a number (CR 107.3): "one or more" is an X of at least 1.
HOW_MANY_COUNTERS = ("all", "any number of", "one or more")


def _remove_counters(stream: Stream) -> CostComponent | None:
    mark = stream.mark()
    if not stream.accept("remove"):
        return None
    # "Remove all charge counters from this", "remove any number of storage counters from this": an X, announced
    # with the ability or told by what's there (``paying.ts`` ``settledX``).
    so_many = next((words for words in HOW_MANY_COUNTERS if stream.accept_phrase(words)), "")
    amount = Value(kind=ValueKind.X) if so_many else parse_value(stream) or Value.of(1)
    token = stream.peek()
    if token.kind is TokenKind.PT:
        stream.next()
        counter = token.text
    elif token.lower in ("counter", "counters"):
        # "Remove a counter from a permanent you control" (Power Conduit):
        # of any kind, which the payer picks (CR 118.3).
        counter = ANY_COUNTER
    elif token.kind is TokenKind.WORD:
        stream.next()
        counter = token.lower
    else:
        stream.reset(mark)
        return None
    if not stream.accept("counter", "counters"):
        stream.reset(mark)
        return None
    if stream.accept("from") and not stream.at("this"):
        among = stream.accept("among")
        spec = parse_object_filter(stream)
        if (
            spec is None
            or spec.source_only
            or chosen_count(spec)
            or spec.zones != frozenset({Zone.BATTLEFIELD})
            or (among and spec.count is not None)
            or (not among and (spec.count is None or spec.count != Value.of(1)))
        ):
            stream.reset(mark)
            return None
        return CostComponent(
            CostKind.REMOVE_COUNTERS,
            counter_type=counter,
            amount=amount,
            filter=replace(spec, count=None),
            among=bool(among),
            text=f"remove {so_many} counters" if so_many else "remove counters",
        ) if so_many != "all" else None
    stream.accept("this")
    # The module already knows every noun a card uses for itself; this one
    # place listed three of them, so "remove a wish counter from this
    # *artifact*" failed and Wishclaw Talisman could never be activated.
    stream.accept(*SELF_NOUNS)
    return CostComponent(
        CostKind.REMOVE_COUNTERS,
        counter_type=counter,
        amount=amount,
        filter=SELF,
        text=f"remove {so_many} counters" if so_many else "remove counters",
    )


def _exile_from_zone(stream: Stream) -> CostComponent | None:
    mark = stream.mark()
    if not stream.accept("exile"):
        return None
    if stream.accept("this"):
        stream.reset(mark)
        return None  # "exile this ..." belongs to _exile_self, which reads
        # the zone as well - two readers claiming the same phrase and
        # disagreeing about its tail is how "Exile this card from your hand"
        # became an unreadable cost.
    spec = parse_object_filter(stream)
    if spec is None or chosen_count(spec) or _uncounted(spec):
        stream.reset(mark)
        return None
    # The zone was hardcoded to the graveyard, so Force of Will - "exile a
    # blue card *from your hand*" - was charged against the wrong zone
    # entirely, which makes it payable when it should not be and unpayable
    # when it should.
    # "Exile *three* cards from your graveyard" - the count lives on the noun
    # phrase, and dropping it made the cost one card rather than three: not a
    # hang, but a card that is three times cheaper than it prints.
    zone = _only_zone(spec)
    kind = CostKind.EXILE_FROM_GRAVEYARD if zone is None else _EXILE_KINDS.get(zone)
    if kind is None:
        # "Exile an instant or sorcery spell you control" names a zone no cost
        # is paid from. Unreadable is the safe reading: defaulting to the
        # graveyard is how City of Shadows' "Exile a creature you control"
        # exiled a graveyard card and kept the creature.
        stream.reset(mark)
        return None
    return CostComponent(
        kind,
        filter=spec,
        amount=spec.count if spec.count is not None else Value.of(1),
        text="exile a card",
    )


#: Which cost kind an exile-from-zone maps to: a permanent's filter names the
#: battlefield, and that is where "a creature you control" is exiled from.
_EXILE_KINDS = {zone: kind for kind, zone in EXILE_ZONES.items()}


def _only_zone(spec):
    """The single zone a filter names, or ``None`` if it names none or many."""
    zones = spec.zones
    return next(iter(zones)) if len(zones) == 1 else None


def _return_to_hand(stream: Stream) -> CostComponent | None:
    mark = stream.mark()
    if not stream.accept("return"):
        return None
    spec = parse_object_filter(stream)
    if spec is None or chosen_count(spec) or _uncounted(spec):
        stream.reset(mark)
        return None
    if not (
        stream.accept_phrase("to its owner's hand")
        or stream.accept_phrase("to their owner's hand")
        or stream.accept_phrase("to your hand")
    ):
        stream.reset(mark)
        return None
    # "Return *two* lands you control": the count is on the noun phrase, and
    # left unset the cost was floored to one land.
    return CostComponent(
        CostKind.RETURN_TO_HAND,
        filter=spec,
        amount=spec.count if spec.count is not None else Value.of(1),
        text="return to hand",
    )


def _sacrifice_continued(stream: Stream, components: list[CostComponent]) -> CostComponent | None:
    """The second and later objects of one "sacrifice": "Sacrifice a Swamp
    and a Forest", "Sacrifice this and a legendary artifact" (Mount Doom),
    "Sacrifice a green creature, a white creature, and a blue creature",
    "Sacrifice two lands and this artifact". Each object is a sacrifice of
    its own; read with no verb, the cost stopped at the first and the whole
    ability was unread. Only straight after a sacrifice, so a list after any
    other verb is never charged as a sacrifice."""
    last = components[-1] if components else None
    if last is None or last.kind is not CostKind.SACRIFICE:
        return None
    mark = stream.mark()
    if stream.accept("this"):
        stream.accept(*_SELF_NOUNS)
        return CostComponent(
            CostKind.SACRIFICE, filter=SELF, amount=Value.of(1), text="sacrifice this"
        )
    spec = parse_object_filter(stream)
    if spec is None or chosen_count(spec) or _uncounted(spec) or spec.source_only:
        stream.reset(mark)
        return None
    return CostComponent(
        CostKind.SACRIFICE,
        filter=spec,
        amount=spec.count if spec.count is not None else Value.of(1),
        text="sacrifice",
    )


def _pay_energy(stream: Stream) -> CostComponent | None:
    """"Pay {E}{E}", "Pay eight {E}", "Pay X {E}" (CR 107.14): energy
    counters taken from the player. Not mana, so the mana reader refused the
    {E} symbol and every energy cost was unread."""
    mark = stream.mark()
    if not stream.accept("pay"):
        return None
    amount: Value | None = None
    if stream.accept("x"):
        amount = Value(ValueKind.X)
    else:
        number = stream.accept_number()
        if number is not None:
            amount = Value.of(number)
    count = 0
    while stream.peek().text == "{E}":
        stream.next()
        count += 1
    if count == 0 or (amount is not None and count != 1):
        stream.reset(mark)
        return None
    return CostComponent(
        CostKind.PAY_ENERGY, amount=amount if amount is not None else Value.of(count), text="pay energy"
    )


def _waterbend(stream: Stream) -> CostComponent | None:
    """"Waterbend {4}": a mana cost that the payer may help pay by tapping
    untapped artifacts and creatures they control, each paying for {1}.
    Charged as the mana it also is - the conservative half, as exert is
    charged as the tap: the ability costs what it says and is never cheaper,
    only less flexible to pay until the engine knows the tapping."""
    mark = stream.mark()
    if not stream.accept("waterbend"):
        return None
    component = _mana(stream)
    if component is None:
        stream.reset(mark)
        return None
    from dataclasses import replace

    return replace(component, text="waterbend")


def _mill(stream: Stream) -> CostComponent | None:
    """"Mill a card", "Mill two cards" (Millikin, Deranged Assistant)."""
    mark = stream.mark()
    if not stream.accept("mill"):
        return None
    number = stream.accept_number()
    if number is None or not stream.accept("card", "cards"):
        stream.reset(mark)
        return None
    return CostComponent(CostKind.MILL, amount=Value.of(number), text="mill")


def _put_counters(stream: Stream) -> CostComponent | None:
    """"Put a -1/-1 counter on this creature" (Devoted Druid), "Put a page
    counter on this artifact" (Mazemind Tome): counters on the source. "Put
    a -1/-1 counter on a creature you control" (Lethal Sting): on one the
    payer chooses, which ``filter`` describes."""
    mark = stream.mark()
    if not stream.accept("put"):
        return None
    number = stream.accept_number()
    token = stream.peek()
    if number is None or token.kind not in (TokenKind.PT, TokenKind.WORD):
        stream.reset(mark)
        return None
    stream.next()
    counter = token.text if token.kind is TokenKind.PT else token.lower
    if not stream.accept("counter", "counters") or not stream.accept("on"):
        stream.reset(mark)
        return None
    if stream.at_phrase("a creature you control"):
        return CostComponent(
            CostKind.PUT_COUNTERS,
            counter_type=counter,
            amount=Value.of(number),
            filter=parse_object_filter(stream),
            text="put counters",
        )
    if not stream.accept("this"):
        stream.reset(mark)
        return None
    stream.accept(*SELF_NOUNS)
    return CostComponent(
        CostKind.PUT_COUNTERS,
        counter_type=counter,
        amount=Value.of(number),
        filter=SELF,
        text="put counters",
    )


def _blight(stream: Stream) -> CostComponent | None:
    """"Blight 2": put two -1/-1 counters on a creature you control (CR
    701.68a)."""
    mark = stream.mark()
    if not stream.accept("blight"):
        return None
    number = stream.accept_number()
    if number is None:
        stream.reset(mark)
        return None
    return CostComponent(
        CostKind.PUT_COUNTERS,
        counter_type="-1/-1",
        amount=Value.of(number),
        filter=parse_object_filter(Stream.of("a creature you control")),
        text="blight",
    )


def _reveal(stream: Stream) -> CostComponent | None:
    """"Reveal a Pirate card from your hand" (Daring Buccaneer), "Reveal this
    card from your hand" (forecast, CR 702.57b)."""
    mark = stream.mark()
    if stream.accept_phrase("reveal this card from your hand"):
        return CostComponent(
            CostKind.REVEAL, filter=replace(SELF, zones=frozenset({Zone.HAND})), amount=Value.of(1), text="reveal this card from your hand"
        )
    if not stream.accept("reveal") or stream.at("this"):
        stream.reset(mark)
        return None
    spec = parse_object_filter(stream)
    if spec is None or chosen_count(spec) or _uncounted(spec) or _only_zone(spec) is not Zone.HAND:
        stream.reset(mark)
        return None
    return CostComponent(CostKind.REVEAL, filter=spec, amount=spec.count, text="reveal")


def _behold(stream: Stream) -> CostComponent | None:
    """"Behold a Dragon" (CR 701.4a). "Behold a Kithkin and exile it" goes on
    with what was beheld, which no cost here can name: unread."""
    mark = stream.mark()
    if not stream.accept("behold"):
        return None
    spec = parse_object_filter(stream)
    if spec is None or chosen_count(spec) or _uncounted(spec) or stream.at("of", "and"):
        stream.reset(mark)
        return None
    return CostComponent(CostKind.BEHOLD, filter=spec, amount=spec.count, text="behold")


def _collect_evidence(stream: Stream) -> CostComponent | None:
    """"Collect evidence 6" (CR 701.59a)."""
    mark = stream.mark()
    if not stream.accept_phrase("collect evidence"):
        return None
    number = stream.accept_number()
    if number is None:
        stream.reset(mark)
        return None
    return CostComponent(CostKind.COLLECT_EVIDENCE, amount=Value.of(number), text="collect evidence")


def _forage(stream: Stream) -> CostComponent | None:
    """"Forage" (CR 701.61a)."""
    return CostComponent(CostKind.FORAGE, amount=Value.of(1), text="forage") if stream.accept("forage") else None

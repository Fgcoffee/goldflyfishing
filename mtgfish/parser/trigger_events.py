"""Trigger conditions that name their event as a whole phrase (CR 603.2).

``triggers`` reads "<something> <does something>" a noun and a verb at a time.
These don't come apart that way: an attack declared by several creatures
together, a player attacking a player, damage named by its source, counters by
who put them there. Each reader takes the whole condition, up to the comma (or
a "during ..." that ``triggers`` reads next), or takes nothing.
"""

from __future__ import annotations

from dataclasses import replace

from ..rules.cr600_spells_and_abilities.abilities import TriggerCondition
from ..rules.kernel.enums import CardType, Zone
from ..rules.kernel.events import EventKind
from ..rules.kernel.query import (
    Condition,
    ConditionKind,
    ControllerRelation,
    NumericConstraint,
    ObjectFilter,
    PlayerFilter,
    PlayerScope,
    ValueKind,
)
from .activation_triggers import activated
from .nouns import parse_comparison, parse_object_filter, parse_player_filter
from .tokens import Stream, TokenKind

SELF = ObjectFilter(source_only=True)
YOU = PlayerFilter(PlayerScope.YOU)
_ANY_DAMAGE = frozenset({EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT})

#: "A source you control", "you put counters": something acting for a player,
#: whatever it is and wherever (a spell on the stack, a card in a graveyard).
YOURS = ObjectFilter(zones=frozenset(), controller=ControllerRelation.YOU)
THEIRS = ObjectFilter(zones=frozenset(), controller=ControllerRelation.OPPONENT)

_YOUR_CREATURES = ObjectFilter(types_all=CardType.CREATURE, controller=ControllerRelation.YOU)
_CREATURES = ObjectFilter(types_all=CardType.CREATURE)


def named_event(stream: Stream) -> TriggerCondition | None:
    mark = stream.mark()
    for reader in _READERS:
        found = reader(stream)
        if found is not None and (stream.at(",") or stream.at("during")):
            return found
        stream.reset(mark)
    return None


def state(stream: Stream) -> TriggerCondition | None:
    """"When you control no Islands, ..." (CR 603.8): a state, not an event -
    it triggers once as the state comes true, and again only when this
    ability has left the stack and the state is still, or again, true."""
    from .clauses import _condition

    mark = stream.mark()
    condition = _condition(stream)
    if (
        condition is None
        or not stream.at(",")
        or condition.kind not in (ConditionKind.OBJECT_COUNT, ConditionKind.CONTROLS_MATCHING, ConditionKind.COUNTER_COUNT)
        or _names_another(condition)
    ):
        stream.reset(mark)
        return None
    return TriggerCondition(is_state_trigger=True, intervening_if=condition, text=f"when {condition.text or 'a state is true'}")


def _names_another(condition: Condition) -> bool:
    """"... on it" about something other than this: nothing named it yet."""
    return condition.filter is not None and condition.filter.remembered


# -- attacks (CR 508.3) ---------------------------------------------------------------


def _one_or_more(stream: Stream) -> ObjectFilter | None:
    """"one or more creatures with power 4 or greater": what, without how many."""
    if not stream.at_phrase("one or more"):
        return None
    spec = parse_object_filter(stream)
    return None if spec is None or spec.source_only else replace(spec, count=None, up_to=False)


def _attack_together(stream: Stream) -> TriggerCondition | None:
    """"Whenever this creature and at least two other creatures attack"
    (battalion), "you attack with this and another legendary creature": this
    one is declared as an attacker, with that many others at the same time
    (CR 508.1a). All attackers are the attacking player's. Part of the event
    (CR 603.2): not asked again once some have left combat."""
    with_ = stream.accept_phrase("you attack with")
    if stream.accept("this"):
        from .triggers import _SELF_NOUNS

        stream.accept(*_SELF_NOUNS)
        subject = SELF
    elif not with_ and stream.accept_phrase("equipped creature"):
        subject = ObjectFilter(types_all=CardType.CREATURE, has_attached=SELF)
    else:
        return None
    if not stream.accept("and"):
        return None
    number = 1
    if stream.accept_phrase("at least"):
        found = stream.accept_number()
        if found is None:
            return None
        number = found
        if not stream.accept("other"):
            return None
    elif not stream.accept("another"):
        return None
    others = parse_object_filter(stream)
    if others is None or others.source_only or (not with_ and not stream.accept("attack")):
        return None
    if subject is not SELF:
        number += 1  # counted with the equipped creature, which is one of them
        if others != _CREATURES:
            return None
    others = replace(others, count=None, up_to=False, attacking=True, other_than_source=subject is SELF)
    return TriggerCondition(
        event_kinds=frozenset({EventKind.ATTACKS}),
        subject=subject,
        trigger_if=Condition(
            kind=ConditionKind.OBJECT_COUNT,
            filter=others,
            constraint=NumericConstraint.at_least(number),
            text="enough others attack with it",
        ),
        text="whenever this and others attack",
    )


def _attack_a_player(stream: Stream) -> TriggerCondition | None:
    """"Whenever you attack a player" (CR 508.3e), "a player attacks one of
    your opponents", "an opponent attacks you": once for each player attacked
    that the words fit, however many creatures attack them. "Enchanted player
    is attacked" (CR 508.3b): once."""
    if stream.accept_phrase("enchanted player is attacked"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.ATTACKS}),
            subject=_CREATURES,
            attacked=7,
            batched=True,
            text="whenever enchanted player is attacked",
        )
    if stream.accept_phrase("one or more of your opponents are attacked"):
        return TriggerCondition(
            event_kinds=frozenset({EventKind.ATTACKS}),
            subject=_CREATURES,
            attacked=8,
            batched=True,
            text="whenever your opponents are attacked",
        )
    subject, players = _CREATURES, None
    if stream.accept_phrase("you attack"):
        subject = _YOUR_CREATURES
    elif stream.accept_phrase("a player attacks"):
        players = PlayerFilter(PlayerScope.EACH_PLAYER)
    elif stream.accept_phrase("an opponent attacks"):
        players = PlayerFilter(PlayerScope.OPPONENT)
    else:
        return None
    if subject is _YOUR_CREATURES:
        if not stream.accept_phrase("a player"):
            return None
        attacked = 6
        if stream.accept("with"):
            spec = _one_or_more(stream)
            if spec is None or spec.controller is not ControllerRelation.ANY:
                return None
            subject = replace(spec, controller=ControllerRelation.YOU)
    elif stream.accept_phrase("one of your opponents") or stream.accept_phrase("another one of your opponents"):
        attacked = 3
    elif players.scope is PlayerScope.EACH_PLAYER and stream.accept_phrase("enchanted player with"):
        # Curse of Shallow Graves: once, by whoever it is that attacks them.
        subject, attacked = _one_or_more(stream), 7
        if subject is None:
            return None
    elif stream.accept_phrase("one or more of your opponents"):
        attacked = 8  # once, however many of them (Jolene)
    elif players.scope is PlayerScope.OPPONENT and stream.accept_phrase("you and/or one or more planeswalkers you control"):
        attacked = 2
    elif players.scope is PlayerScope.OPPONENT and stream.accept("you"):
        attacked = 1
    else:
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.ATTACKS}),
        subject=subject,
        players=players,
        attacked=attacked,
        batched=True,
        text="whenever a player attacks a player",
    )


def _attack_with_several(stream: Stream) -> TriggerCondition | None:
    """"Whenever a player attacks with three or more creatures" (Aurelia, the
    Law Above): the declaration, when that many attack (CR 508.3d). The
    attacking creatures are all that player's (CR 508.1a). "Whenever you
    attack with creatures with total power 12 or greater for the first time
    each turn" (Desert Were-Worm)."""
    if stream.accept_phrase("you attack with creatures with total power"):
        power = parse_comparison(stream)
        if power is None:
            return None
        return TriggerCondition(
            event_kinds=frozenset({EventKind.ATTACKERS_DECLARED}),
            players=YOU,
            trigger_if=Condition(kind=ConditionKind.ATTACKED_WITH_TOTAL_POWER, constraint=power, text="with enough power"),
            once_each_turn=bool(stream.accept_phrase("for the first time each turn")),
            text="whenever you attack with enough power",
        )
    mark = stream.mark()
    if stream.accept_phrase("an opponent attacks with creatures") and stream.at(","):
        # "..., if two or more of those creatures are attacking you ..." (Mangara, the Diplomat).
        return TriggerCondition(
            event_kinds=frozenset({EventKind.ATTACKERS_DECLARED}), players=PlayerFilter(PlayerScope.OPPONENT), text="whenever an opponent attacks",
        )
    stream.reset(mark)
    whom = ""
    if stream.accept_phrase("a player attacks with"):
        players = PlayerFilter(PlayerScope.EACH_PLAYER)
    elif stream.accept_phrase("an opponent attacks you with"):
        players, whom = PlayerFilter(PlayerScope.OPPONENT), "you"
    elif stream.accept_phrase("an opponent attacks with") or stream.accept_phrase("another player attacks with"):
        players = PlayerFilter(PlayerScope.OPPONENT)
    else:
        return None
    number = stream.accept_number()
    if number is None or number < 2 or not stream.accept_phrase("or more"):
        return None
    spec = parse_object_filter(stream)
    if spec is None or spec.source_only or spec.controller is not ControllerRelation.ANY:
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.ATTACKERS_DECLARED}),
        players=players,
        trigger_if=Condition(
            kind=ConditionKind.OBJECT_COUNT,
            filter=replace(spec, count=None, up_to=False, attacking=True, attacks=whom),
            constraint=NumericConstraint.at_least(number),
            text=f"{number} or more of them attack",
        ),
        text=f"whenever a player attacks with {number} or more",
    )


# -- damage (CR 120) ------------------------------------------------------------------


def _noncombat_damage(stream: Stream) -> TriggerCondition | None:
    """"Whenever a source you control deals noncombat damage to an opponent"
    (CR 120.2b): DAMAGE_DEALT, which the engines keep for damage that isn't
    combat damage."""
    source = _source(stream)
    if source is None or not stream.accept_phrase("deals noncombat damage to"):
        return None
    players, _ = parse_player_filter(stream)
    if players is None:
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.DAMAGE_DEALT}),
        source=source,
        players=players,
        to_player=True,
        text="whenever a source deals noncombat damage to a player",
    )


def _source(stream: Stream) -> ObjectFilter | None:
    if stream.accept_phrase("a source you control"):
        return YOURS
    if stream.accept_phrase("another source you control"):
        return replace(YOURS, other_than_source=True)
    if stream.accept_phrase("a source an opponent controls"):
        return THEIRS
    return None


def _lands_mana(stream: Stream) -> TriggerCondition | None:
    """"Whenever a land's ability causes you to add one or more mana of the
    chosen color" (Caged Sun): once for the ability, however much it adds."""
    if not stream.accept_phrase("a land's ability causes you to add one or more mana of the chosen color"):
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.MANA_ADDED}), source=ObjectFilter(types_all=CardType.LAND), players=YOU,
        mana_of_chosen_color=True, batched=True, text="whenever a land's ability causes you to add mana of the chosen color",
    )


def _player_damaged(stream: Stream) -> TriggerCondition | None:
    """"Whenever you're dealt damage", "enchanted player is dealt damage":
    once for all the damage dealt to that player at the same time, with its
    total as "that much" (CR 603.2c)."""
    if stream.accept_phrase("you're dealt") or stream.accept_phrase("you are dealt"):
        players = YOU
    else:
        if stream.accept_phrase("enchanted player"):
            players = PlayerFilter(PlayerScope.ENCHANTED_PLAYER)
        elif stream.accept_phrase("an opponent"):
            players = PlayerFilter(PlayerScope.OPPONENT)
        elif stream.accept_phrase("a player"):
            players = PlayerFilter(PlayerScope.EACH_PLAYER)
        elif stream.at_phrase("one or more"):
            players, _ = parse_player_filter(stream)
            if players is None:
                return None
        else:
            return None
        if not (stream.accept_phrase("is dealt") or stream.accept_phrase("are dealt")):
            return None
    kinds = _ANY_DAMAGE
    if stream.accept("combat"):
        kinds = frozenset({EventKind.COMBAT_DAMAGE_DEALT})
    elif stream.accept("noncombat"):
        kinds = frozenset({EventKind.DAMAGE_DEALT})
    if not stream.accept("damage"):
        return None
    return TriggerCondition(event_kinds=kinds, players=players, to_player=True, text="whenever a player is dealt damage")


# -- counters, spells and cards ----------------------------------------------------------


def _you_put_counters(stream: Stream) -> TriggerCondition | None:
    """"Whenever you put one or more -1/-1 counters on a creature" (CR
    122.6): by a spell or ability you control, as a cost you pay, or as your
    permanent enters with them (CR 122.6a). Once for each permanent given
    some, "that many" being its share."""
    from .triggers import _UNREADABLE, _event_subject

    if not stream.accept_phrase("you put one or more"):
        return None
    kind = ""
    token = stream.peek()
    if token.kind is TokenKind.PT:
        kind = stream.next().text
    elif token.kind is TokenKind.WORD and stream.peek(1).lower == "counters":
        kind = stream.next().lower
    if not stream.accept("counters") or not stream.accept("on"):
        return None
    if stream.accept("this"):
        from .triggers import _SELF_NOUNS

        stream.accept(*_SELF_NOUNS)
        target = SELF
    else:
        target, batched = _event_subject(stream)
        if target is None or target is _UNREADABLE or batched:
            return None
        target = replace(target, count=None)
    return TriggerCondition(
        event_kinds=frozenset({EventKind.COUNTER_ADDED}),
        subject=target,
        source=YOURS,
        counter_kind=kind,
        text="whenever you put counters on something",
    )


def _counters_a_spell(stream: Stream) -> TriggerCondition | None:
    """"Whenever a spell or ability you control counters a spell" (CR 701.6)."""
    if not stream.accept_phrase("a spell or ability you control counters a spell"):
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.COUNTERED}),
        subject=ObjectFilter(zones=frozenset(), is_ability=False),
        source=YOURS,
        text="whenever something of yours counters a spell",
    )


def _made_to_discard(stream: Stream) -> TriggerCondition | None:
    """"When a spell or ability an opponent controls causes you to discard
    this card" (CR 701.9a): the discard, by what an opponent controls. The
    card is seen from wherever it was put."""
    if not (
        stream.accept_phrase("a spell or ability an opponent controls causes you to discard this")
    ):
        return None
    stream.accept("card")
    return TriggerCondition(
        event_kinds=frozenset({EventKind.DISCARDED}),
        subject=SELF,
        source=THEIRS,
        functions_in=frozenset({Zone.HAND, Zone.GRAVEYARD, Zone.EXILE}),
        text="when an opponent makes you discard this",
    )


def _milled(stream: Stream) -> TriggerCondition | None:
    """"Whenever one or more nonland cards are milled" (once for all of them
    at the same time, CR 603.2c), "a player mills a nonland card" (each)."""
    players = None
    mark = stream.mark()
    spec = _milled_cards(stream)
    if spec is not None and stream.accept_phrase("are milled"):
        batched = True
    else:
        stream.reset(mark)
        players, _ = parse_player_filter(stream)
        if players is None or not stream.accept("mill", "mills"):
            return None
        batched = stream.at_phrase("one or more")
        spec = _milled_cards(stream) if batched else _milled_card(stream)
    if spec is None:
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.CARD_MILLED}),
        # The card is wherever it was put (CR 701.17c).
        subject=replace(spec, zones=frozenset()),
        players=players,
        batched=batched,
        functions_in=frozenset({Zone.BATTLEFIELD}),
        text="whenever cards are milled",
    )


def _milled_cards(stream: Stream) -> ObjectFilter | None:
    return _one_or_more(stream)


def _milled_card(stream: Stream) -> ObjectFilter | None:
    spec = parse_object_filter(stream)
    if spec is None or spec.up_to or spec.count is None or spec.count.kind is not ValueKind.CONSTANT or spec.count.constant != 1:
        return None
    return replace(spec, count=None)


# -- the rest ----------------------------------------------------------------------------


def _exploits(stream: Stream) -> TriggerCondition | None:
    """"When this creature exploits a creature" (CR 702.110b): though it was
    itself the creature sacrificed."""
    if stream.accept("this"):
        stream.accept("creature")
        subject = SELF
    elif stream.accept_phrase("a creature you control"):
        subject = _YOUR_CREATURES
    else:
        return None
    if not stream.accept_phrase("exploits a creature"):
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.EXPLOITED}),
        subject=subject,
        uses_last_known_information=True,
        text="when this exploits a creature",
    )


def _finish_voting(stream: Stream) -> TriggerCondition | None:
    """"Whenever players finish voting" (CR 701.38)."""
    if not stream.accept_phrase("players finish voting"):
        return None
    return TriggerCondition(event_kinds=frozenset({EventKind.VOTED}), text="players finish voting")


def _exerts(stream: Stream) -> TriggerCondition | None:
    """"Whenever you exert a creature" (CR 701.43a), and the "when you do"
    linked to "you may exert this creature as it attacks" (``compile``)."""
    if not stream.accept_phrase("you exert"):
        return None
    subject = SELF if stream.accept("this") else parse_object_filter(stream)
    if subject is None or subject.remembered:
        return None
    stream.accept("creature")
    return TriggerCondition(
        event_kinds=frozenset({EventKind.EXERTED}),
        subject=replace(subject, count=None),
        players=YOU,
        text="whenever you exert a creature",
    )


def _ring_tempts(stream: Stream) -> TriggerCondition | None:
    """CR 701.54d: "Whenever the Ring tempts you"."""
    if not stream.accept_phrase("the Ring tempts you"):
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.RING_TEMPTED}), players=YOU, text="whenever the Ring tempts you"
    )


def _day_and_night(stream: Stream) -> TriggerCondition | None:
    """CR 731.1: "Whenever day becomes night or night becomes day"."""
    if not stream.accept_phrase("day becomes night or night becomes day"):
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.DAY_NIGHT_CHANGED}), text="whenever day becomes night or night becomes day"
    )


def _unattached(stream: Stream) -> TriggerCondition | None:
    """"Whenever this Equipment becomes unattached from a permanent" (CR
    701.3d): what it was attached to is the event's source, which "that
    permanent" names."""
    if not (stream.accept_phrase("this Equipment becomes unattached") or stream.accept_phrase("this becomes unattached")):
        return None
    if not stream.accept_phrase("from a permanent"):
        return None
    return TriggerCondition(
        event_kinds=frozenset({EventKind.UNATTACHED}),
        source=ObjectFilter(zones=frozenset()),
        subject=SELF,
        text="whenever this becomes unattached",
    )


_READERS = (
    activated,
    _attack_together,
    _attack_with_several,
    _attack_a_player,
    _noncombat_damage,
    _player_damaged,
    _lands_mana,
    _you_put_counters,
    _counters_a_spell,
    _made_to_discard,
    _milled,
    _exploits,
    _exerts,
    _finish_voting,
    _ring_tempts,
    _day_and_night,
    _unattached,
)


# -- cards put into exile or a library (CR 400.7, 406.2) ----------------------------------

#: "From your library and/or your graveyard", "from graveyards and/or the battlefield".
_ORIGINS = {
    "your library": (Zone.LIBRARY, True), "your graveyard": (Zone.GRAVEYARD, True), "your hand": (Zone.HAND, True),
    "graveyards": (Zone.GRAVEYARD, False), "the battlefield": (Zone.BATTLEFIELD, False),
}


def _origins(stream: Stream) -> tuple[frozenset[Zone], bool] | None:
    """Where from, and whether that is all yours; no zones at all for anywhere."""
    if not stream.accept("from"):
        return None
    if stream.accept("anywhere"):
        return frozenset(), False
    found = []
    while True:
        said = next((words for words in _ORIGINS if stream.accept_phrase(words)), None)
        if said is None:
            return None
        found.append(_ORIGINS[said])
        if not stream.accept_phrase("and or") and not stream.accept("and", "or"):
            break
    yours = {own for _, own in found}
    return None if len(yours) > 1 else (frozenset(zone for zone, _ in found), yours == {True})


def cards_put_somewhere(stream: Stream, subject: ObjectFilter) -> TriggerCondition | None:
    """"Whenever one or more cards are put into exile from your library and/or
    your graveyard" (Laelia), "... into a library from anywhere" (Wan Shi
    Tong). A token isn't a card (CR 108.2b), and moving a card about in one
    library isn't putting it there from anywhere."""
    mark = stream.mark()
    of_cards = mark > 0 and stream.tokens[mark - 1].lower in ("card", "cards")
    if of_cards and stream.accept("is", "are") and stream.accept_phrase("put into"):
        to = Zone.EXILE if stream.accept("exile") else Zone.LIBRARY if stream.accept_phrase("a library") else None
        whence = None if to is None else _origins(stream)
        if whence is not None:
            zones, yours = whence
            owner = ControllerRelation.YOU if yours else subject.owner
            return TriggerCondition(
                event_kinds=frozenset({EventKind.ZONE_CHANGE}),
                subject=replace(subject, zones=frozenset(), owner=owner, is_token=False),
                from_zones=zones or frozenset(zone for zone in Zone if zone is not to),
                to_zones=frozenset({to}),
                uses_last_known_information=True,
                text=f"whenever cards are put into {'exile' if to is Zone.EXILE else 'a library'}",
            )
    stream.reset(mark)
    return None

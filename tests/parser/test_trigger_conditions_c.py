"""List C trigger conditions: compound triggers (CR 603.2), "whenever you
expend N" (CR 700.14), intervening "if" conditions (CR 603.4) and zone-change
triggers, on real card texts. Near-miss wordings stay approximate-trigger."""

from __future__ import annotations

from mtgfish.parser.compile import parse_card
from mtgfish.parser.tokens import Stream
from mtgfish.parser.triggers import parse_trigger
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.events import EventKind
from mtgfish.rules.kernel.query import ConditionKind, PlayerScope


def _ability(card_db, name, start):
    card = parse_card(card_db.lookup(name))
    return next(a for f in card.faces for a in f.abilities if a.text.startswith(start))


def _dummies(ability):
    return [n.rule for e in ability.effects for n in e.walk() if n.kind is EffectKind.DUMMY]


def _whole(text):
    """The trigger, read up to and including its comma; None otherwise."""
    stream = Stream.of(text)
    condition = parse_trigger(stream)
    if condition is None or stream.mark() == 0 or stream.tokens[stream.mark() - 1].text != ",":
        return None
    return condition


# -- group 1: compound triggers ----------------------------------------------


def test_expend_alone(card_db):
    ability = _ability(card_db, "Junkblade Bruiser", "Whenever you expend")
    t = ability.trigger
    assert t.event_kinds == frozenset({EventKind.EXPENDED})
    assert t.expend == 4
    assert t.players.scope is PlayerScope.YOU
    assert _dummies(ability) == []


def test_enters_and_whenever_you_expend(card_db):
    """Hoarder's Overflow: "it" is the enchantment in both halves - bound to
    the source, since expending names no object."""
    ability = _ability(card_db, "Hoarder's Overflow", "When this enchantment enters")
    t = ability.trigger
    first, second = t.alternatives
    assert first.event_kinds == frozenset({EventKind.ENTERS_BATTLEFIELD}) and first.subject.source_only
    assert second.event_kinds == frozenset({EventKind.EXPENDED}) and second.expend == 4
    assert _dummies(ability) == []
    (counter,) = ability.effects
    assert counter.targets.source_only and not counter.targets.remembered


def test_enters_and_whenever_it_attacks_while_saddled(card_db):
    """Autarch Mammoth: "it" in the second half is this creature."""
    ability = _ability(card_db, "Autarch Mammoth", "When this creature enters")
    first, second = ability.trigger.alternatives
    assert second.event_kinds == frozenset({EventKind.ATTACKS})
    assert second.subject.source_only
    assert second.intervening_if.kind is ConditionKind.IS_SADDLED
    assert _dummies(ability) == []


def test_enters_and_whenever_it_deals_combat_damage(card_db):
    """Ivora: the damage is Ivora's, not anything's that an "it" left
    unbound would have remembered."""
    ability = _ability(card_db, "Ivora, Insatiable Heir", "When this enters")
    _, second = ability.trigger.alternatives
    assert second.event_kinds == frozenset({EventKind.COMBAT_DAMAGE_DEALT})
    assert second.source.source_only and not second.source.remembered
    assert second.to_player


def test_enters_and_an_ordinal_half(card_db):
    """Mindless Conscription: "your third card each turn" is checked within
    its own half."""
    ability = _ability(card_db, "Mindless Conscription", "When this enchantment enters")
    _, second = ability.trigger.alternatives
    assert second.event_kinds == frozenset({EventKind.DREW_CARD})
    assert second.ordinal == 3
    assert second.players.scope is PlayerScope.YOU
    assert "approximate-trigger" not in _dummies(ability)


def test_room_unlock_half_stays_approximate(card_db):
    """Room unlocking (CR 709.5) isn't built, so nothing would fire "whenever
    you fully unlock a Room": the whole ability stays approximate."""
    for name in ("Entity Tracker", "Ghostly Dancers", "Balemurk Leech"):
        ability = _ability(card_db, name, "Whenever an enchantment you control enters")
        assert "approximate-trigger" in _dummies(ability), name


def test_unreadable_halves_stay_approximate(card_db):
    # A dies half about the source works from a different zone.
    assert "approximate-trigger" in _dummies(_ability(card_db, "Bartered Cow", "When this creature dies"))
    # A batched half ("one or more Assassins ... deal combat damage").
    assert "approximate-trigger" in _dummies(_ability(card_db, "Layla Hassan", "When this"))
    # Solving a Case announces nothing the trigger could hear.
    assert "approximate-trigger" in _dummies(_ability(card_db, "Case File Auditor", "When this"))


def test_compound_near_misses():
    assert _whole("When this creature enters and whenever it dies, draw a card.") is None
    assert _whole("Whenever you expend, draw a card.") is None
    t = _whole("When this creature enters and whenever you expend 6, draw a card.")
    assert t is not None and t.alternatives[1].expend == 6


def test_it_with_a_half_naming_another_object_is_refused():
    """"It" can't be both another creature and nothing: approximate."""
    from mtgfish.parser.compile import _compound_it
    from mtgfish.parser.clauses import parse_effects

    t = _whole("Whenever another creature you control dies and whenever you expend 4, put a +1/+1 counter on it.")
    assert t is not None
    effects = parse_effects(Stream.of("put a +1/+1 counter on it."))
    _, read = _compound_it(t, effects)
    assert not read
    t = _whole("When this creature enters and whenever you expend 4, put a +1/+1 counter on it.")
    bound, read = _compound_it(t, effects)
    assert read and bound[0].targets.source_only


# -- group 2: intervening "if you control ..." (CR 603.4) --------------------


def _if(card_db, name):
    card = parse_card(card_db.lookup(name))
    ability = next(a for f in card.faces for a in f.abilities if ", if you control" in a.text)
    return ability, ability.trigger.intervening_if


def test_lands_with_different_names(card_db):
    from mtgfish.rules.kernel.enums import CardType
    from mtgfish.rules.kernel.query import ValueKind

    ability, condition = _if(card_db, "Field of the Dead")
    assert condition.kind is ConditionKind.VALUE_COMPARE
    assert condition.value.kind is ValueKind.DISTINCT_NAMES_AMONG
    assert condition.value.filter.types_all == CardType.LAND
    assert condition.constraint.value.constant == 7
    assert _dummies(ability) == []


def test_demons_with_different_names(card_db):
    from mtgfish.rules.kernel.query import ValueKind

    _, condition = _if(card_db, "Liliana's Contract")
    assert condition.value.kind is ValueKind.DISTINCT_NAMES_AMONG
    assert condition.value.filter.subtypes_all == ("Demon",)
    assert condition.constraint.value.constant == 4


def test_creatures_with_different_powers(card_db):
    from mtgfish.rules.kernel.query import ValueKind

    for name in ("Contortionist Troupe", "Redemption Choir"):
        ability, condition = _if(card_db, name)
        assert condition.value.kind is ValueKind.DISTINCT_AMONG, name
        (inner,) = condition.value.operands
        assert inner.kind is ValueKind.POWER
        assert condition.constraint.value.constant == 3
        assert "approximate-trigger" not in _dummies(ability)


def test_creatures_that_share_a_creature_type(card_db):
    from mtgfish.rules.kernel.query import ValueKind

    ability, condition = _if(card_db, "Littjara Kinseekers")
    assert condition.value.kind is ValueKind.MOST_SHARING_A_CREATURE_TYPE
    assert condition.constraint.value.constant == 3
    assert _dummies(ability) == []


def test_power_greater_than_base_power(card_db):
    from mtgfish.rules.kernel.query import Comparison, ValueKind

    ability, condition = _if(card_db, "Baird, Argivian Recruiter")
    assert condition.kind is ConditionKind.CONTROLS_MATCHING
    bound = condition.filter.power
    assert bound.comparison is Comparison.GT
    assert bound.value.kind is ValueKind.BASE_POWER and bound.value.of_affected
    assert _dummies(ability) == []


def test_among_near_misses():
    # Not "N or more": a single land with a different name means nothing.
    assert _whole("When this enters, if you control a land with different names, draw a card.") is None
    # Words after the tail before the comma aren't dropped.
    assert _whole("When this enters, if you control three or more creatures with different powers and toughnesses, draw a card.") is None
    assert _whole("When this enters, if you control two or more creatures that share a creature type with it, draw a card.") is None
    # "base toughness" isn't read as power.
    assert _whole("When this enters, if you control a creature with toughness greater than its base toughness, draw a card.") is None

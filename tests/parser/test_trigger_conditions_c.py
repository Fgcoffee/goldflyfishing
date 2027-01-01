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
    assert second.trigger_if.kind is ConditionKind.IS_SADDLED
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
    # A discard half about the source works from the graveyard it went to.
    assert "approximate-trigger" in _dummies(_ability(card_db, "Bartered Cow", "When this creature dies"))
    # A batched half ("one or more Assassins ... deal combat damage").
    assert "approximate-trigger" in _dummies(_ability(card_db, "Layla Hassan", "When this"))
    # Solving a Case announces nothing the trigger could hear.
    assert "approximate-trigger" in _dummies(_ability(card_db, "Case File Auditor", "When this"))


def test_compound_near_misses():
    # Dying looks back in time, from the battlefield (CR 603.10a): both halves work there.
    both = _whole("When this creature enters and whenever it dies, draw a card.")
    assert both is not None and {k for half in both.alternatives for k in half.event_kinds} == {
        EventKind.ENTERS_BATTLEFIELD,
        EventKind.DIES,
    }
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


def _if_unread(text):
    """The intervening "if" isn't read: the trigger stops short of it (and
    the line, whose body then starts with "if", stays off), or before it."""
    stream = Stream.of(text)
    condition = parse_trigger(stream)
    if condition is None or not (stream.mark() and stream.tokens[stream.mark() - 1].text == ","):
        return True
    return condition.intervening_if.is_always and stream.at("if")


def test_among_near_misses():
    # Not "N or more": a single land with a different name means nothing.
    assert _if_unread("When this enters, if you control a land with different names, draw a card.")
    # Words after the tail before the comma aren't dropped.
    assert _if_unread("When this enters, if you control three or more creatures with different powers and toughnesses, draw a card.")
    # "base toughness" isn't read as power.
    assert _if_unread("When this enters, if you control a creature with toughness greater than its base toughness, draw a card.")


# -- group 3: zone changes, haunt, attach, transform ------------------------


def _trigger_of(card_db, name, words):
    card = parse_card(card_db.lookup(name))
    return next(a for f in card.faces for a in f.abilities if words in a.text)


def test_dies_or_exiled_from_the_battlefield(card_db):
    from mtgfish.rules.kernel.enums import Zone

    for name in ("God-Eternal Oketra", "God-Eternal Kefnet", "Ilharg, the Raze-Boar"):
        t = _trigger_of(card_db, name, "When this dies or").trigger
        assert t.event_kinds == frozenset({EventKind.LEAVES_BATTLEFIELD}), name
        assert t.to_zones == frozenset({Zone.GRAVEYARD, Zone.EXILE})
        assert t.subject.source_only and t.uses_last_known_information


def test_exiled_from_the_battlefield(card_db):
    from mtgfish.rules.kernel.enums import Zone

    t = _trigger_of(card_db, "Soulherder", "exiled from the battlefield").trigger
    assert t.event_kinds == frozenset({EventKind.LEAVES_BATTLEFIELD})
    assert t.to_zones == frozenset({Zone.EXILE})
    t = _trigger_of(card_db, "Urza's Sylex", "put into exile from the battlefield").trigger
    assert t.to_zones == frozenset({Zone.EXILE}) and t.subject.source_only


def test_graveyard_or_exile_from_the_battlefield(card_db):
    from mtgfish.rules.kernel.enums import Zone

    ability = _trigger_of(card_db, "Shard of the Void Dragon", "Whenever an artifact")
    assert ability.trigger.to_zones == frozenset({Zone.GRAVEYARD, Zone.EXILE})
    assert _dummies(ability) == []
    # "this creature or another nontoken artifact you control": both halves.
    t = _trigger_of(card_db, "Psychomancer", "Whenever this creature or another").trigger
    assert all(half.to_zones == frozenset({Zone.GRAVEYARD, Zone.EXILE}) for half in (t.alternatives or (t,)))


def test_leaves_without_dying(card_db):
    from mtgfish.rules.kernel.enums import Zone

    t = _trigger_of(card_db, "Dour Port-Mage", "without dying").trigger
    assert t.event_kinds == frozenset({EventKind.LEAVES_BATTLEFIELD})
    assert Zone.GRAVEYARD not in t.to_zones and Zone.HAND in t.to_zones and Zone.COMMAND in t.to_zones
    assert t.batched
    for name in ("Aang, Airbending Master", "Imperial Cosmographer", "Three Tree Scribe"):
        ability = _trigger_of(card_db, name, "without dying")
        assert "approximate-trigger" not in _dummies(ability), name


def test_enters_or_the_creature_it_haunts_dies(card_db):
    from mtgfish.rules.kernel.enums import Zone

    for name in ("Absolver Thrull", "Blind Hunter", "Orzhov Pontiff", "Belfry Spirit"):
        ability = _trigger_of(card_db, name, "the creature it haunts dies")
        t = ability.trigger
        entering, haunted = t.alternatives
        assert entering.event_kinds == frozenset({EventKind.ENTERS_BATTLEFIELD}) and entering.subject.source_only
        assert haunted.event_kinds == frozenset({EventKind.DIES}) and haunted.subject.haunted_by_source
        assert t.functions_in == frozenset({Zone.BATTLEFIELD, Zone.EXILE}), name
        assert "approximate-trigger" not in _dummies(ability)


def test_becomes_attached_to(card_db):
    t = _trigger_of(card_db, "Brood Keeper", "becomes attached").trigger
    assert t.event_kinds == frozenset({EventKind.ATTACHED})
    assert t.subject.subtypes_all == ("Aura",) and t.source.source_only
    ability = _trigger_of(card_db, "Enormous Energy Blade", "becomes attached")
    assert ability.trigger.subject.source_only and not ability.trigger.source.source_only
    (tap,) = ability.effects
    assert tap.targets.trigger_source  # "that creature": what it was attached to
    t = _trigger_of(card_db, "Siona, Captain of the Pyleas", "becomes attached").trigger
    assert t.subject.subtypes_all == ("Aura",) and t.source.controller.name == "YOU"


def test_attached_to_a_host_bounded_by_the_aura_is_refused(card_db):
    """Eriette: "with mana value less than or equal to that Aura's mana
    value" is about the event's other object."""
    ability = _trigger_of(card_db, "Eriette, the Beguiler", "becomes attached")
    assert "approximate-trigger" in _dummies(ability)


def test_transforms_into(card_db):
    t = _trigger_of(card_db, "Norn's Inquisitor", "transforms into").trigger
    assert t.event_kinds == frozenset({EventKind.TRANSFORMED})
    assert t.subject.subtypes_all == ("Phyrexian",) and t.subject.controller.name == "YOU"
    t = _trigger_of(card_db, "Cult of the Waxing Moon", "transforms into").trigger
    assert t.subject.subtypes_none == ("Human",) and t.subject.controller.name == "YOU"


def test_zone_change_near_misses():
    assert _whole("Whenever a creature is put into exile from a graveyard, draw a card.") is None
    assert _whole("Whenever a creature you control transforms into a Phyrexian, draw a card.") is None
    assert _whole("Whenever an Aura becomes attached to this creature or another creature, draw a card.") is None
    assert _whole("Whenever a creature leaves the battlefield without dying or being sacrificed, draw a card.") is None


# -- group 4 -----------------------------------------------------------------


def test_draws_except_the_first_in_their_draw_step(card_db):
    ability = _ability(card_db, "Xyris, the Writhing Storm", "Whenever an opponent draws")
    t = ability.trigger
    assert t.event_kinds == frozenset({EventKind.DREW_CARD})
    assert t.players.scope is PlayerScope.OPPONENT
    assert t.trigger_if.kind is ConditionKind.NOT
    assert t.trigger_if.operands[0].kind is ConditionKind.FIRST_DRAW_IN_OWN_DRAW_STEP
    assert not t.intervening_if.operands and t.intervening_if.kind is ConditionKind.ALWAYS
    assert _dummies(ability) == []


def test_during_their_turn_after_a_players_event(card_db):
    t = _ability(card_db, "The Council of Four", "Whenever a player draws their second").trigger
    assert t.event_kinds == frozenset({EventKind.DREW_CARD}) and t.ordinal == 2
    assert t.intervening_if.kind is ConditionKind.EVENT_PLAYERS_TURN
    t = _ability(card_db, "Valgavoth, Harrower of Souls", "Whenever an opponent loses life").trigger
    assert t.event_kinds == frozenset({EventKind.LIFE_LOST}) and t.ordinal == 1
    assert t.intervening_if.kind is ConditionKind.EVENT_PLAYERS_TURN
    t = _ability(card_db, "Cat Collector", "Whenever you gain life").trigger
    assert t.ordinal == 1 and t.intervening_if.kind is ConditionKind.IS_YOUR_TURN


def test_first_or_second_and_fifth_card(card_db):
    t = _ability(card_db, "Lady Octopus, Inspired Inventor", "Whenever you draw").trigger
    assert sorted(a.ordinal for a in t.alternatives) == [1, 2]
    t = _ability(card_db, "Alandra, Sky Dreamer", "Whenever you draw your fifth").trigger
    assert t.ordinal == 5


def test_during_their_turn_near_misses():
    # A cast stays off (its body's "they"). (A fourth noncreature spell is now
    # counted by its noun, F132: tests/parser/test_trigger_ordinal_nouns.py.)
    assert _whole("Whenever an opponent casts a spell during their turn, they can't attack you.") is None
    # "for the first time" alone, without "each turn" or a turn of theirs.
    assert _whole("Whenever an opponent loses life for the first time, draw a card.") is None


def test_attack_a_player(card_db):
    t = _ability(card_db, "Meriadoc Brandybuck", "Whenever one or more Halflings").trigger
    assert t.attacked == 6 and t.batched
    assert _dummies(_ability(card_db, "Meriadoc Brandybuck", "Whenever one or more Halflings")) == []
    # "target creature that player controls": the player attacked's.
    assert [] == _dummies(_ability(card_db, "Gornog, the Red Reaper", "Whenever one or more Warriors"))


def test_no_thopters_other_than_this_creature(card_db):
    t = _ability(card_db, "Thopter Assembly", "At the beginning of your upkeep").trigger
    assert t.intervening_if.kind is ConditionKind.CONTROLS_MATCHING
    assert t.intervening_if.filter.other_than_source
    assert t.intervening_if.filter.subtypes_all == ("Thopter",)


def test_while_this_creature_has_a_counter(card_db):
    t = _ability(card_db, "Bristlebane Battler", "Whenever another creature").trigger
    assert t.trigger_if.kind is ConditionKind.COUNTER_COUNT and t.trigger_if.filter.source_only
    t = _ability(card_db, "Encumbered Reejerey", "Whenever this creature becomes tapped").trigger
    assert t.trigger_if.kind is ConditionKind.COUNTER_COUNT and t.trigger_if.filter.source_only
    # The source's own leaving: its power then isn't asked.
    assert "approximate-trigger" in _dummies(_ability(card_db, "Syr Vondam, Sunstar Exemplar", "When this dies"))


def test_compound_if_you_control(card_db):
    t = _ability(card_db, "Kami of Terrible Secrets", "When this creature enters").trigger
    assert t.intervening_if.kind is ConditionKind.AND
    t = _ability(card_db, "Desert's Hold", "When this Aura enters").trigger
    assert t.intervening_if.kind is ConditionKind.OR


def test_attacks_enchanted_player(card_db):
    t = _ability(card_db, "Curse of Predation", "Whenever a creature attacks").trigger
    assert t.attacked == 7


def test_attacks_a_player_alone(card_db):
    t = _ability(card_db, "Yuriko, Blade of the Mighty", "Whenever a creature you control attacks a player alone").trigger
    assert t.attacked == 6 and t.trigger_if.kind is ConditionKind.OBJECT_COUNT
    assert t.intervening_if.is_always  # not asked again on resolution (CR 506.5)


def test_upkeep_of_enchanted_creatures_controller(card_db):
    ability = _ability(card_db, "Unstable Mutation", "At the beginning of the upkeep")
    assert ability.trigger.players.scope is PlayerScope.ENCHANTED_PERMANENT_CONTROLLER
    assert ability.effects[0].targets.has_attached.source_only
    assert _dummies(ability) == []
    # "the creature" isn't read as the enchanted creature: off.
    assert _dummies(_ability(card_db, "Paralyze", "At the beginning of the upkeep"))


def test_if_its_not_their_turn(card_db):
    for name in ("Glademuse", "March of the World Ooze", "Zurzoth, Chaos Rider", "Scytheclaw Raptor"):
        ability = _ability(card_db, name, "Whenever")
        not_theirs = ability.trigger.intervening_if
        assert not_theirs.kind is ConditionKind.NOT
        assert not_theirs.operands[0].kind is ConditionKind.EVENT_PLAYERS_TURN
        assert _dummies(ability) == []
    # "This creature deals 4 damage to them": the player who cast the spell.
    (damage,) = _ability(card_db, "Scytheclaw Raptor", "Whenever").effects
    assert damage.players.scope.name == "TRIGGER_PLAYER" and damage.targets is None


def test_while_youre_the_monarch(card_db):
    ability = _ability(card_db, "Regal Behemoth", "Whenever")
    assert ability.trigger.trigger_if.kind is ConditionKind.IS_MONARCH
    assert _dummies(ability) == []


def test_equipped_creature_attacks_the_player_with_the_most_life(card_db):
    trigger = _ability(card_db, "Seraphic Greatsword", "Whenever").trigger
    assert trigger.attacked == 6
    assert trigger.trigger_if.kind is ConditionKind.ATTACKING_PLAYER_WITH_MOST_LIFE
    assert trigger.subject.has_attached.source_only


def test_you_sacrifice_this_or_another(card_db):
    trigger = _ability(card_db, "Kingpin, Wilson Fisk", "Whenever").trigger
    assert not trigger.subject.source_only and not trigger.subject.other_than_source
    assert trigger.once_each_turn
    duplicator = _ability(card_db, "Esoteric Duplicator", "Whenever")
    assert not duplicator.trigger.subject.source_only
    assert _dummies(duplicator) == []


def test_deals_damage_to_a_player_or_planeswalker(card_db):
    ability = _ability(card_db, "Vraska, Swarm's Eminence", "Whenever")
    to_player, to_walker = ability.trigger.alternatives
    assert to_player.to_player and EventKind.DAMAGE_DEALT in to_player.event_kinds
    assert EventKind.COMBAT_DAMAGE_DEALT in to_walker.event_kinds and to_walker.subject is not None
    assert _dummies(ability) == []


def test_that_player_may_pay_if_the_player_does(card_db):
    for name in ("Mind Whip", "Dance of the Dead", "Unifying Theory", "Mtenda Lion"):
        ability = _ability(card_db, name, "At the beginning" if name in ("Mind Whip", "Dance of the Dead") else "Whenever")
        assert ability.effects[0].kind is EffectKind.OPTIONAL
        assert ability.effects[1].kind in (EffectKind.IF_YOU_DO, EffectKind.IF_YOU_DONT)
        assert _dummies(ability) == [], name
    # An empty hand can't discard (CR 608.2d): engine/test/rules/they_do_real.test.ts.
    assert _dummies(_ability(card_db, "Apathy", "At the beginning")) == []
    # "If they do" after an instruction that isn't another player's offer: as before.
    assert _dummies(_ability(card_db, "Fraying Line", "At the beginning"))


def test_create_one_or_more_tokens_for_the_first_time_each_turn(card_db):
    trigger = _ability(card_db, "Akim, the Soaring Wind", "Whenever").trigger
    assert trigger.ordinal == 1 and trigger.batched
    assert trigger.event_kinds == frozenset({EventKind.TOKEN_CREATED})


def test_draw_your_first_card_during_each_of_your_draw_steps(card_db):
    trigger = _ability(card_db, "Wiretapping", "Whenever").trigger
    assert trigger.ordinal == 0
    assert trigger.trigger_if.kind is ConditionKind.FIRST_DRAW_IN_OWN_DRAW_STEP
    assert trigger.players.scope is PlayerScope.YOU


def test_token_tapped_and_attacking_that_player(card_db):
    from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind as _EK

    surfer = _ability(card_db, "Stampede Surfer", "Whenever")
    (create,) = surfer.effects[0].children
    assert create.kind is _EK.CREATE_TOKEN
    assert create.token.attacking_player.scope is PlayerScope.THAT_PLAYER
    sword = _ability(card_db, "Seraphic Greatsword", "Whenever")
    assert sword.effects[0].token.attacking_player.scope is PlayerScope.ATTACKED_PLAYER
    assert not create.token.or_their_planeswalker
    # "that player or a planeswalker they control": its controller's choice (CR 508.4).
    adeline = _ability(card_db, "Adeline, Resplendent Cathar", "Whenever")
    (human,) = adeline.effects[0].children
    assert human.token.attacking_player.scope is PlayerScope.THAT_PLAYER and human.token.or_their_planeswalker

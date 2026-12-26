"""List B triggers read whole: attack, block, damage and becomes-the-target conditions."""

from __future__ import annotations

from mtgfish.parser.tokens import Stream
from mtgfish.parser.triggers import parse_trigger
from mtgfish.rules.kernel.events import EventKind


def _read(text):
    stream = Stream.of(text)
    condition = parse_trigger(stream)
    assert condition is not None, text
    whole = stream.mark() > 0 and stream.tokens[stream.mark() - 1].text == ","
    return condition, whole


# -- group 1: blocks a creature / blocks or becomes blocked by a creature (CR 509.3b, 509.3d)


def test_blocks_a_creature_is_once_per_attacker_blocked():
    t, whole = _read("Whenever this creature blocks a creature, that creature doesn't untap during its controller's next untap step.")
    assert whole
    assert t.event_kinds == frozenset({EventKind.BLOCKS_CREATURE})
    assert t.subject.source_only
    assert t.source is not None and t.source.count is None


def test_blocks_or_becomes_blocked_by_a_creature_is_either_pair_event():
    t, whole = _read("Whenever this creature blocks or becomes blocked by a creature, this creature deals 1 damage to that creature.")
    assert whole
    assert t.event_kinds == frozenset({EventKind.BLOCKS_CREATURE, EventKind.BECOMES_BLOCKED_BY})
    assert t.subject.source_only


def test_equipped_creature_blocks_or_becomes_blocked_by_a_creature():
    t, whole = _read("Whenever equipped creature blocks or becomes blocked by a creature, destroy both creatures.")
    assert whole
    assert t.event_kinds == frozenset({EventKind.BLOCKS_CREATURE, EventKind.BECOMES_BLOCKED_BY})
    assert not t.subject.source_only


def test_plain_blocks_and_blocks_or_becomes_blocked_are_unchanged():
    t, whole = _read("Whenever this creature blocks, it gets +1/+1 until end of turn.")
    assert whole and t.event_kinds == frozenset({EventKind.BLOCKS})
    t, whole = _read("Whenever this creature blocks or becomes blocked, it gets +1/+1 until end of turn.")
    assert whole and t.event_kinds == frozenset({EventKind.BLOCKS, EventKind.BECOMES_BLOCKED})


def test_near_misses_stay_partly_read():
    # A count of creatures (CR 509.3e), or a controller on the other creature: not this reader.
    for text in (
        "Whenever this creature blocks two or more creatures, draw a card.",
        "Whenever this creature blocks a creature an opponent controls, draw a card.",
    ):
        t, whole = _read(text)
        assert EventKind.BLOCKS_CREATURE not in t.event_kinds or not whole, text


def test_that_creature_is_the_other_creature():
    from mtgfish.parser.compile import parse_effects  # noqa: F401  (the body binds through compile)
    from mtgfish.data.db import CardDatabase
    from mtgfish.parser.compile import parse_card

    db = CardDatabase()
    db.registry()
    ability = next(a for a in parse_card(db.lookup("Ashmouth Hound")).faces[0].abilities if a.trigger is not None)
    damage = ability.effects[0]
    assert damage.targets is not None and damage.targets.trigger_source


# -- group 2: attacks you / a planeswalker you control / one of your opponents (CR 508.3a)


def test_attacks_you_or_a_planeswalker_you_control():
    t, whole = _read("Whenever a creature attacks you or a planeswalker you control, that creature's controller loses 1 life.")
    assert whole and t.event_kinds == frozenset({EventKind.ATTACKS}) and t.attacked == 2


def test_attacks_you_is_the_player_only():
    t, whole = _read("Whenever a creature attacks you, its controller loses 1 life.")
    assert whole and t.attacked == 1


def test_attacks_one_of_your_opponents_with_and_without_planeswalkers():
    t, whole = _read("Whenever a creature attacks one of your opponents, that player loses 1 life.")
    assert whole and t.attacked == 3
    t, whole = _read("Whenever a creature attacks one of your opponents or a planeswalker an opponent controls, that creature gets +2/+0 until end of turn.")
    assert whole and t.attacked == 4
    t, whole = _read("Whenever this attacks an opponent, draw a card.")
    assert whole and t.attacked == 3 and t.subject.source_only


def test_creature_with_or_without_flying_attacks_you():
    t, whole = _read("Whenever a creature with flying attacks you, this enchantment deals 4 damage to it.")
    assert whole and t.attacked == 1 and t.subject is not None and not t.subject.source_only
    t, whole = _read("Whenever a creature without flying attacks you or a planeswalker you control, this enchantment deals 1 damage to that creature.")
    assert whole and t.attacked == 2


def test_attacks_a_battle():
    t, whole = _read("Whenever this creature attacks a battle, double its power until end of turn.")
    assert whole and t.attacked == 5


def test_attack_near_misses_stay_partly_read():
    for text in (
        # One trigger for the declaration (CR 603.2c): its batch isn't kept.
        "Whenever one or more creatures attack one of your opponents, those creatures gain menace until end of turn.",
        # More words after the player: not the whole condition.
        "Whenever one or more creatures an opponent controls attack you and aren't blocked, that player draws three cards.",
    ):
        t, whole = _read(text)
        assert t.attacked == 0 and not whole, text


def test_that_player_is_the_player_attacked():
    from mtgfish.data.db import CardDatabase
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.query import PlayerScope

    db = CardDatabase()
    db.registry()
    ability = next(a for a in parse_card(db.lookup("Calculating Lich")).faces[0].abilities if a.trigger is not None)
    assert ability.trigger.attacked == 3
    assert ability.effects[0].players.scope is PlayerScope.ATTACKED_PLAYER


# -- group 3: attacks while ..., attacks the player with the most life (CR 603.2, 603.4, 508.3a)


def test_attacks_while_is_part_of_the_trigger_event_not_an_intervening_if():
    from mtgfish.rules.kernel.query import ConditionKind

    t, whole = _read("Whenever this creature attacks while you control a creature with power 4 or greater, you gain 2 life.")
    assert whole and t.event_kinds == frozenset({EventKind.ATTACKS})
    assert t.trigger_if.kind is ConditionKind.CONTROLS_MATCHING
    assert t.intervening_if.is_always  # not rechecked on resolution (CR 603.4 is "if" alone)


def test_attacks_while_you_dont_control_another():
    from mtgfish.rules.kernel.query import ConditionKind

    t, whole = _read("Whenever this creature attacks while you don't control another Dinosaur, put a stun counter on it.")
    assert whole and t.trigger_if.kind is ConditionKind.CONTROLS_MATCHING
    assert t.trigger_if.constraint.value.constant == 0


def test_preacher_of_the_schism_both_triggers():
    from mtgfish.rules.kernel.query import ConditionKind

    t, whole = _read("Whenever this creature attacks the player with the most life or tied for most life, create a 1/1 white Vampire creature token with lifelink.")
    assert whole and t.trigger_if.kind is ConditionKind.ATTACKING_PLAYER_WITH_MOST_LIFE and t.subject.source_only
    t, whole = _read("Whenever this creature attacks while you have the most life or are tied for most life, you draw a card and you lose 1 life.")
    assert whole and t.trigger_if.kind is ConditionKind.YOU_HAVE_MOST_LIFE


def test_attacks_while_near_misses_stay_partly_read():
    for text in (
        # "its power" names an object nothing has referred to yet as it attacks.
        "Whenever this creature attacks while its power is 3 or greater, draw a card.",
        # "the player with the most life" for another creature: the condition asks about the source.
        "Whenever a creature you control attacks the player with the most life or tied for most life, draw a card.",
    ):
        t, whole = _read(text)
        assert t.trigger_if.is_always and not whole, text


def test_attacks_while_a_count_of_card_types():
    from mtgfish.rules.kernel.query import ConditionKind

    t, whole = _read("Whenever this creature attacks while there are four or more card types among cards in your graveyard, it gets +2/+0 and gains menace until end of turn.")
    assert whole and t.trigger_if.kind is ConditionKind.VALUE_COMPARE


# -- group 4: becomes the target of a spell or ability [you control] for the first time each turn (CR 603.2)


def test_valiant_first_time_each_turn_by_your_spells():
    from mtgfish.rules.kernel.query import ControllerRelation

    t, whole = _read("Whenever this creature becomes the target of a spell or ability you control for the first time each turn, put a +1/+1 counter on it.")
    assert whole and t.event_kinds == frozenset({EventKind.TARGETED}) and t.ordinal == 1
    assert t.source is not None and t.source.controller is ControllerRelation.YOU
    assert t.subject.source_only


def test_first_time_each_turn_by_anyone():
    t, whole = _read("Whenever this creature becomes the target of a spell or ability for the first time each turn, put a +1/+1 counter on it.")
    assert whole and t.ordinal == 1 and t.source is None


def test_first_time_each_turn_of_this_becoming_a_target():
    """About this creature alone, so once each turn says it."""
    for text in (
        "Whenever this creature becomes the target of a spell or ability an opponent controls for the first time each turn, draw a card.",
        "Whenever this creature becomes the target of a spell for the first time each turn, draw a card.",
    ):
        t, whole = _read(text)
        assert t.ordinal == 0 and t.once_each_turn and whole, text


# -- group 5: the other creature named in a delayed trigger (CR 509.3b, 509.3d, 603.7c)


def _ability(name, needle):
    from mtgfish.data.db import CardDatabase
    from mtgfish.parser.compile import parse_card

    db = CardDatabase()
    db.registry()
    return next(a for f in parse_card(db.lookup(name)).faces for a in f.abilities if needle in a.text)


def test_the_delayed_trigger_remembers_the_other_creature():
    from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind

    ability = _ability("Tolarian Entrancer", "blocked by")
    assert ability.trigger.event_kinds == frozenset({EventKind.BECOMES_BLOCKED_BY})
    (later,) = ability.effects
    assert later.kind is EffectKind.DELAYED_TRIGGER and later.targets.trigger_source
    (gain,) = later.children
    assert gain.targets.remembered and not gain.targets.trigger_source


def test_a_delayed_body_that_already_remembers_something_else_is_refused():
    from dataclasses import replace

    from mtgfish.parser.compile import _carry_other_creature
    from mtgfish.rules.cr600_spells_and_abilities.effects import Effect, EffectKind
    from mtgfish.rules.kernel.query import ObjectFilter

    ability = _ability("Kaijin of the Vanishing Touch", "blocks")
    (later,) = ability.effects
    # As the parser read it before carrying: "that creature" is the trigger source.
    raw = replace(later, targets=None, children=(
        replace(later.children[0], targets=ObjectFilter(trigger_source=True)),
        Effect(kind=EffectKind.DESTROY, targets=ObjectFilter(remembered=True)),
    ))
    assert _carry_other_creature(replace(ability, effects=(raw,))) is None


# -- group 6: one or more creatures attack you (CR 603.2c, 508.3b)


def test_one_or_more_creatures_attack_you_is_one_trigger():
    t, whole = _read("Whenever one or more creatures attack you, you gain 1 life for each attacking creature.")
    assert whole and t.batched and t.attacked == 1


def test_those_creatures_after_a_batched_attack_stays_off():
    ability = _ability("Sabotage Strategist", "attack you")
    assert any(getattr(e, "rule", "") == "approximate-trigger" for e in ability.effects)


def test_plural_without_one_or_more_and_opponents_stay_unread():
    t, whole = _read("Whenever one or more creatures attack one of your opponents, you draw a card.")
    assert t.attacked == 0 and not whole

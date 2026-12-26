"""Trigger list A: cast and activate triggers, read whole or not at all."""

from __future__ import annotations

import pytest

from mtgfish.data.db import CardDatabase
from mtgfish.parser.tokens import Stream
from mtgfish.parser.triggers import parse_trigger
from mtgfish.rules.kernel.enums import CardType, Zone
from mtgfish.rules.kernel.events import EventKind
from mtgfish.rules.kernel.query import ConditionKind, ControllerRelation, PlayerScope


@pytest.fixture(scope="module", autouse=True)
def _registry():
    # Subtypes ("Aura", "Vehicle") are read from the card database.
    CardDatabase().registry()


def _read(text):
    """The condition and whether it was read whole (up to its comma)."""
    stream = Stream.of(text)
    condition = parse_trigger(stream)
    assert condition is not None, text
    return condition, stream.tokens[stream.mark() - 1].text == ","


# -- "a spell that targets ..." (heroic, CR 207.2c, 601.2c, 115.1) ----------


def test_spell_that_targets_this_creature():
    t, whole = _read("Whenever you cast a spell that targets this creature, put a +1/+1 counter on this creature.")
    assert whole
    assert t.event_kinds == frozenset({EventKind.CAST_SPELL})
    assert t.players.scope is PlayerScope.YOU
    assert t.subject.targets_matching.source_only


def test_spell_that_targets_this():
    t, whole = _read("Whenever a player casts a spell that targets this, draw a card.")
    assert whole and t.subject.targets_matching.source_only


def test_spell_that_targets_a_creature_you_control():
    t, whole = _read("Whenever you cast a spell that targets a creature you control, draw a card.")
    assert whole
    tm = t.subject.targets_matching
    assert tm.types_all & CardType.CREATURE
    assert tm.controller is ControllerRelation.YOU
    assert tm.count is None and not tm.up_to


def test_instant_or_sorcery_that_targets_a_creature():
    t, whole = _read("Whenever you cast an instant or sorcery spell that targets a creature, draw a card.")
    assert whole
    assert t.subject.types_any & CardType.INSTANT and t.subject.types_any & CardType.SORCERY
    assert t.subject.targets_matching.types_all & CardType.CREATURE


def test_aura_spell_that_targets_an_opponents_creature():
    t, whole = _read("Whenever you cast an Aura spell that targets a creature an opponent controls, draw a card.")
    assert whole
    assert "Aura" in t.subject.subtypes_any + t.subject.subtypes_all
    assert t.subject.targets_matching.controller is ControllerRelation.OPPONENT


def test_one_or_more_permanents_without_those():
    t, whole = _read("Whenever you cast a spell that targets one or more permanents, incubate 2.")
    assert whole and t.subject.targets_matching is not None


@pytest.mark.parametrize(
    "text",
    [
        # "only" is read (CR 115.9c, test_targets_only below), but not "only you".
        "Whenever you cast a spell that targets only you, copy that spell.",
        # The effect speaks of the targets, not the spell.
        "Whenever you cast a spell that targets one or more creatures or Vehicles you control, put that many +1/+1 counters on this.",
    ],
)
def test_refused_wordings_stay_partly_read(text):
    stream = Stream.of(text)
    t = parse_trigger(stream)
    whole = t is not None and stream.tokens[stream.mark() - 1].text == ","
    assert not whole
    assert t is None or t.subject is None or t.subject.targets_matching is None


# -- where the spell was cast from (CR 601.2a) -------------------------------


def _zones(zones):
    return {z.name for z in zones}


@pytest.mark.parametrize(
    ("text", "cast_from", "not_cast_from"),
    [
        ("Whenever you cast a spell from anywhere other than your hand, draw a card.", set(), {"HAND"}),
        ("Whenever an opponent casts a spell from anywhere other than their hand, draw a card.", set(), {"HAND"}),
        ("Whenever another player casts a spell from anywhere other than their hand, draw a card.", set(), {"HAND"}),
        ("Whenever you cast a spell from your graveyard, draw a card.", {"GRAVEYARD"}, set()),
        ("Whenever a player casts a spell from exile, draw a card.", {"EXILE"}, set()),
        ("When you cast this spell from your hand, draw a card.", {"HAND"}, set()),
        ("When you cast this spell from anywhere other than exile, draw a card.", set(), {"EXILE"}),
    ],
)
def test_cast_from(text, cast_from, not_cast_from):
    t, whole = _read(text)
    assert whole
    assert t.event_kinds == frozenset({EventKind.CAST_SPELL})
    assert _zones(t.subject.cast_from) == cast_from
    assert _zones(t.subject.not_cast_from) == not_cast_from
    assert t.subject.source_only or t.subject.zones == frozenset({Zone.STACK})


@pytest.mark.parametrize(
    "text",
    [
        # Any graveyard, or someone else's: not the caster's own zone.
        "Whenever a player casts a spell from a graveyard, draw a card.",
        "Whenever an opponent casts a spell from your graveyard, draw a card.",
        "Whenever you cast a spell from anywhere other than their hand, draw a card.",
    ],
)
def test_cast_from_refused(text):
    stream = Stream.of(text)
    t = parse_trigger(stream)
    assert t is None or stream.tokens[stream.mark() - 1].text != ","


def test_ordinal_with_cast_from_is_refused():
    # Sevinne: the first spell *from your graveyard* each turn, not the first spell.
    stream = Stream.of("Whenever you cast your first instant or sorcery spell from your graveyard each turn, copy that spell.")
    t = parse_trigger(stream)
    assert t is None or not t.subject.cast_from


# -- "a blue or black spell", "a noncreature or Dragon spell" ----------------


@pytest.mark.parametrize(
    ("text", "n"),
    [
        ("Whenever you cast a noncreature or Dragon spell, this creature deals 1 damage to each opponent.", 2),
        ("Whenever an opponent casts a blue or black spell, you may create a 1/1 green Snake creature token.", 2),
        ("Whenever you cast a blue, black, or red spell, you gain 1 life.", 3),
        ("Whenever a player casts a green or white spell, that player discards a card.", 2),
    ],
)
def test_spell_disjunction(text, n):
    t, whole = _read(text)
    assert whole
    assert t.subject.zones == frozenset({Zone.STACK})
    # Colours alone the noun reader takes as colors_any; anything else is any_of.
    alternatives = len(t.subject.any_of) or bin(int(t.subject.colors_any)).count("1")
    assert alternatives == n
    assert all(alt.zones == frozenset({Zone.STACK}) and alt.count is None for alt in t.subject.any_of)


def test_spell_disjunction_alternatives():
    t, _ = _read("Whenever you cast a noncreature or Dragon spell, draw a card.")
    noncreature, dragon = t.subject.any_of
    assert noncreature.types_none & CardType.CREATURE
    assert "Dragon" in dragon.subtypes_any + dragon.subtypes_all


def test_instant_or_sorcery_unchanged():
    # The noun reader's own disjunction stays as it was.
    t, whole = _read("Whenever you cast an instant or sorcery spell, draw a card.")
    assert whole and not t.subject.any_of
    assert t.subject.types_any & CardType.INSTANT


def test_disjunction_with_unread_word_refused():
    stream = Stream.of("Whenever you cast a Phyrexian creature or artifact creature spell, draw a card.")
    t = parse_trigger(stream)
    assert t is None or stream.tokens[stream.mark() - 1].text != ","


def test_outlaw_spell():
    # CR 700.12: Assassin, Mercenary, Pirate, Rogue, and/or Warlock.
    t, whole = _read("Whenever you cast an outlaw spell, copy that spell.")
    assert whole
    assert set(t.subject.subtypes_any) == {"Assassin", "Mercenary", "Pirate", "Rogue", "Warlock"}
    assert t.subject.zones == frozenset({Zone.STACK})


# -- "a spell with {X} in its mana cost", "a kicked spell" -------------------


def test_spell_with_x():
    t, whole = _read("Whenever you cast a spell with {X} in its mana cost, put two charge counters on this artifact.")
    assert whole and t.subject.mana_cost_has_x is True


def test_kicked_spell():
    from mtgfish.rules.kernel.query import ConditionKind

    t, whole = _read("Whenever you cast a kicked spell, put a +1/+1 counter on this creature.")
    assert whole
    assert t.subject.zones == frozenset({Zone.STACK})
    # Part of the event (CR 603.2), asked once: no written ", if" (CR 603.4).
    assert t.intervening_if.is_always
    cond = t.trigger_if
    assert cond.kind is ConditionKind.OR
    # CR 702.33c-d: a multikicker cost is a kicker cost.
    assert {c.keyword for c in cond.operands} == {"kicker", "multikicker"}
    assert all(c.kind is ConditionKind.WAS_KICKED and c.filter.remembered for c in cond.operands)


# -- "other than your first spell each turn" ---------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Whenever you cast a spell other than your first spell each turn, put a +1/+1 counter on this creature.",
        "Whenever you cast a spell during your turn other than your first spell that turn, create a 2/2 blue and black Zombie Rogue creature token.",
    ],
)
def test_not_first_spell(text):
    t, whole = _read(text)
    assert whole
    assert "first spell" in t.trigger_if.text and t.intervening_if.is_always


def test_not_first_spell_needs_you():
    stream = Stream.of("Whenever an opponent casts a spell other than their first spell each turn, draw a card.")
    t = parse_trigger(stream)
    assert t is None or stream.tokens[stream.mark() - 1].text != ","


# -- "cast a black spell or a Swamp you control enters" ----------------------


def test_cast_or_enters():
    t, whole = _read("Whenever you cast a black spell or a Swamp you control enters, you gain 1 life.")
    assert whole
    cast, enters = t.alternatives
    assert cast.event_kinds == frozenset({EventKind.CAST_SPELL}) and cast.subject.zones == frozenset({Zone.STACK})
    assert cast.players.scope is PlayerScope.YOU
    assert EventKind.ENTERS_BATTLEFIELD in enters.event_kinds
    assert "Swamp" in enters.subject.subtypes_any + enters.subject.subtypes_all
    assert enters.subject.controller is ControllerRelation.YOU


# -- "that's both red and white", "that has flash", "or a Dragon spell" -----


def test_spell_both_colors():
    from mtgfish.rules.kernel.enums import Color

    t, whole = _read("Whenever you cast a spell that's both red and white, this creature gets +1/+1 until end of turn.")
    assert whole and t.subject.colors_all == Color.RED | Color.WHITE


def test_spell_one_or_more_colors():
    t, whole = _read("Whenever you cast a spell that's one or more colors, draw a card.")
    assert whole and t.subject.must_be_coloured


@pytest.mark.parametrize("keyword", ["flash", "convoke"])
def test_spell_that_has_keyword(keyword):
    t, whole = _read(f"Whenever you cast another spell that has {keyword}, draw a card.")
    assert whole and [k.lower() for k in t.subject.has_keyword] == [keyword]


def test_second_spell_noun():
    t, whole = _read("Whenever you cast a noncreature spell or a Dragon spell, this creature gets +2/+0 until end of turn.")
    assert whole and len(t.subject.any_of) == 2


def test_exactly_two_colors_refused():
    stream = Stream.of("Whenever you cast a spell that's exactly two colors, draw a card.")
    t = parse_trigger(stream)
    assert t is None or stream.tokens[stream.mark() - 1].text != ","


# -- "When you cast this spell and whenever this creature attacks" ----------


def test_cast_this_and_attacks():
    t, whole = _read(
        "When you cast this spell and whenever this creature attacks, put a +1/+1 counter on each colorless creature you control."
    )
    assert whole
    cast, attacks = t.alternatives
    assert cast.event_kinds == frozenset({EventKind.CAST_SPELL}) and cast.subject.source_only
    assert attacks.event_kinds == frozenset({EventKind.ATTACKS})


# -- "a spell that targets only ..." (CR 115.9c) -----------------------------


@pytest.mark.parametrize(
    ("text", "source_only"),
    [
        ("Whenever a player casts an instant or sorcery spell that targets only this creature, draw a card.", True),
        ("Whenever you cast an instant or sorcery spell that targets only this, draw a card.", True),
        ("Whenever you cast a spell that targets only a single creature you control, draw a card.", False),
        ("Whenever a player casts an instant or sorcery spell that targets only a single Golem, draw a card.", False),
    ],
)
def test_targets_only(text, source_only):
    t, whole = _read(text)
    assert whole
    assert t.subject.targets_only and t.subject.targets_matching is not None
    assert bool(t.subject.targets_matching.source_only) is source_only


@pytest.mark.parametrize(
    "text",
    [
        "Whenever you cast a spell that targets only you, draw a card.",
        "Whenever you cast a spell that targets only one or more creatures, draw a card.",
    ],
)
def test_targets_only_refused(text):
    stream = Stream.of(text)
    t = parse_trigger(stream)
    assert t is None or stream.tokens[stream.mark() - 1].text != ","


# -- "during their turn", "during each of your turns" -----------------------


@pytest.mark.parametrize(
    ("text", "ordinal", "theirs"),
    [
        ("Whenever a player casts their second spell during their turn, you create a 2/2 white Knight creature token.", 2, True),
        ("Whenever an opponent casts a spell during their turn, draw a card.", 0, True),
        ("Whenever an opponent loses life for the first time during each of their turns, draw a card.", 1, True),
        ("Whenever you cast your first spell during each of your turns, draw a card.", 1, False),
        ("Whenever you gain life for the first time during each of your turns, draw a card.", 1, False),
    ],
)
def test_during_their_turn(text, ordinal, theirs):
    t, whole = _read(text)
    assert whole and t.ordinal == ordinal
    expected = ConditionKind.EVENT_PLAYERS_TURN if theirs else ConditionKind.IS_YOUR_TURN
    assert t.intervening_if.kind is expected


def test_during_their_turn_needs_another_player():
    stream = Stream.of("Whenever you cast a spell during their turn, draw a card.")
    t = parse_trigger(stream)
    assert t is None or stream.tokens[stream.mark() - 1].text != ","


def test_during_their_turn_refused_when_the_effect_says_they():
    stream = Stream.of(
        "Whenever an opponent casts a spell during their turn, they can't attack you or planeswalkers you control this turn."
    )
    t = parse_trigger(stream)
    assert t is None or stream.tokens[stream.mark() - 1].text != ","


# -- "cast a spell while ..." (CR 603.2: part of the trigger event) ---------


@pytest.mark.parametrize(
    "text",
    [
        "Whenever you cast a spell while this is attacking, copy that spell. You may choose new targets for the copy.",
        "Whenever you cast an instant or sorcery spell while this enchantment has two or more quest counters on it, you may copy that spell.",
        "When you cast this spell while you control a creature, you may copy this spell.",
    ],
)
def test_cast_while(text):
    t, whole = _read(text)
    assert whole and t.trigger_if is not None and not t.trigger_if.is_always
    assert t.intervening_if.is_always


def test_cast_while_refers_back_refused():
    stream = Stream.of("Whenever you cast a spell while its power is 4 or greater, draw a card.")
    t = parse_trigger(stream)
    assert t is None or stream.tokens[stream.mark() - 1].text != ","


# -- "play a land or cast a spell" ------------------------------------------


def test_play_or_cast():
    t, whole = _read("Whenever you play a land or cast a spell, draw a card.")
    assert whole
    land, cast = t.alternatives
    assert land.event_kinds == frozenset({EventKind.LAND_PLAYED}) and not land.from_zones
    assert cast.event_kinds == frozenset({EventKind.CAST_SPELL}) and not cast.subject.cast_from


def test_play_or_cast_from_exile():
    t, whole = _read("Whenever a player plays a land from exile or casts a spell from exile, draw a card.")
    assert whole
    land, cast = t.alternatives
    assert land.from_zones == frozenset({Zone.EXILE}) and land.subject.zones == frozenset({Zone.BATTLEFIELD})
    assert cast.subject.cast_from == frozenset({Zone.EXILE})
    assert cast.players.scope is PlayerScope.EACH_PLAYER


def test_play_or_cast_one_sided_origin_refused():
    stream = Stream.of(
        "Whenever you play a land or cast a spell from anywhere other than your hand, this enchantment deals 1 damage to each opponent."
    )
    t = parse_trigger(stream)
    assert t is None or not t.alternatives


# -- "targets a modified permanent" (CR 700.9), "a spell they don't own" ----


def test_targets_a_modified_permanent():
    t, whole = _read("Whenever you cast an Aura spell that targets a modified permanent you control, draw a card.")
    assert whole
    assert t.subject.targets_matching.modified is True and t.subject.targets_matching.has_counter == ""


def test_spell_they_dont_own():
    t, whole = _read("Whenever a player casts a spell they don't own, that player creates a Treasure token.")
    assert whole and t.subject.owned_by_controller is False


# -- ordinals: "your first spell with {X} in its mana cost", "your first outlaw spell" (F132) --


def test_first_spell_with_x_each_turn():
    t, whole = _read("Whenever you cast your first spell with {X} in its mana cost each turn, put two +1/+1 counters on this.")
    assert whole and t.ordinal == 1 and t.subject.mana_cost_has_x is True


def test_first_outlaw_spell_each_turn():
    t, whole = _read("Whenever you cast your first outlaw spell each turn, you draw a card and you lose 1 life.")
    assert whole and t.ordinal == 1 and len(t.subject.subtypes_any) == 5 and t.subject.count is None


# -- the effect's "it" is the spell's one target (remembers_target) ----------


@pytest.mark.parametrize(
    "text",
    [
        "Whenever you cast a spell that targets this creature, put a +1/+1 counter on it.",
        "Whenever you cast a spell that targets this creature, put a +1/+1 counter on this creature and prevent all damage that would be dealt to it this turn.",
        "Whenever you cast a spell that targets only a single creature, gain control of that creature until end of turn.",
        "Whenever you cast a spell that targets one or more creatures, those creatures gain flying until end of turn.",
    ],
)
def test_effect_names_the_one_target(text):
    t, whole = _read(text)
    assert whole and t.remembers_target


@pytest.mark.parametrize(
    "text",
    [
        # More than one object could be "that creature".
        "Whenever you cast a spell that targets a creature you control, put a +1/+1 counter on that creature.",
        "Whenever you cast a spell that targets one or more creatures, put a +1/+1 counter on it.",
        # "It" could be the spell.
        "Whenever you cast a spell that targets only a single creature, copy it.",
        "Whenever you cast a spell that targets this creature, that spell's controller may put a counter on it.",
    ],
)
def test_effect_names_a_target_refused(text):
    stream = Stream.of(text)
    t = parse_trigger(stream)
    assert t is None or stream.tokens[stream.mark() - 1].text != ","


def test_effect_without_it_doesnt_remember_the_target():
    t, whole = _read("Whenever you cast a spell that targets this creature, put a +1/+1 counter on this creature.")
    assert whole and not t.remembers_target


# -- "during your main phase" (CR 505.1) -------------------------------------


def test_during_your_main_phase():
    t, whole = _read("Whenever you cast an instant spell during your main phase, you may return this enchantment to its owner's hand.")
    assert whole
    cond = t.intervening_if
    assert cond.kind is ConditionKind.AND
    assert {c.kind for c in cond.operands} == {ConditionKind.IS_YOUR_TURN, ConditionKind.IS_MAIN_PHASE}


# -- "... and when this creature dies" (CR 113.6k, 603.10a) ------------------


def test_cast_this_and_when_this_dies():
    t, whole = _read("When you cast this spell and when this creature dies, draw a card.")
    assert whole
    cast, dies = t.alternatives
    assert cast.event_kinds == frozenset({EventKind.CAST_SPELL}) and cast.subject.source_only
    assert dies.event_kinds == frozenset({EventKind.DIES}) and dies.subject.source_only


def test_opponent_casts_during_your_turn_and_when_this_dies():
    t, whole = _read("Whenever an opponent casts a spell during your turn and when this creature dies, draw a card.")
    assert whole
    cast, dies = t.alternatives
    assert cast.intervening_if.kind is ConditionKind.IS_YOUR_TURN
    assert dies.event_kinds == frozenset({EventKind.DIES})


def test_and_when_you_discard_this_refused():
    # Discarded, it triggers from the graveyard, not where the other half does.
    stream = Stream.of("When this creature dies and when you discard this card, create a Food token.")
    t = parse_trigger(stream)
    assert t is None or not t.alternatives


# -- "the same name as a card in your / their graveyard" (CR 201.2a) ---------


@pytest.mark.parametrize(
    "text",
    [
        "Whenever you cast an instant or sorcery spell that has the same name as a card in your graveyard, you may put a quest counter on this enchantment.",
        "Whenever an opponent casts a creature or planeswalker spell with the same name as a card in their graveyard, that player loses 10 life.",
    ],
)
def test_same_name_as_a_card_in_the_casters_graveyard(text):
    t, whole = _read(text)
    if "in their" in text:
        assert whole and t.subject.same_name_in_graveyard  # the caster's
        return
    (graveyard,) = t.subject.shares_with
    assert whole and t.subject.shares == "name"
    assert graveyard.owner is ControllerRelation.YOU and graveyard.zones == frozenset({Zone.GRAVEYARD})


def test_same_name_in_your_graveyard_after_an_opponents_cast():
    # "Your" graveyard is yours, whoever cast the spell.
    t, whole = _read("Whenever an opponent casts a spell with the same name as a card in your graveyard, draw a card.")
    (graveyard,) = t.subject.shares_with
    assert whole and graveyard.owner is ControllerRelation.YOU and not t.subject.same_name_in_graveyard


# -- "targets you or a creature you control", "an Equipment spell or a spell that targets" --


def test_targets_you_or_a_creature_you_control():
    t, whole = _read("Whenever an opponent casts a spell that targets you or a creature you control, you may draw a card.")
    assert whole
    player_alt, object_alt = t.subject.any_of
    assert player_alt.targets_player.scope is PlayerScope.YOU
    assert object_alt.targets_matching.controller is ControllerRelation.YOU


def test_targets_an_opponent_or_their_creature():
    t, whole = _read("Whenever you cast a spell that targets an opponent or a creature an opponent controls, put a +1/+1 counter on this.")
    assert whole
    player_alt, object_alt = t.subject.any_of
    assert player_alt.targets_player.scope is PlayerScope.OPPONENT
    assert object_alt.targets_matching.controller is ControllerRelation.OPPONENT


def test_equipment_spell_or_a_spell_that_targets():
    t, whole = _read("Whenever you cast an Equipment spell or a spell that targets a creature you control, draw a card.")
    assert whole
    equipment, targeting = t.subject.any_of
    assert "Equipment" in equipment.subtypes_all and targeting.targets_matching is not None


def test_targets_you_or_a_creature_naming_it_refused():
    _, whole = _read("Whenever an opponent casts a spell that targets you or a creature you control, put a +1/+1 counter on it.")
    assert not whole


# -- "a land you control enters from anywhere other than your hand or you cast a spell from ..." --


def test_land_enters_from_anywhere_other_than_your_hand_or_cast():
    t, whole = _read(
        "Whenever a land you control enters from anywhere other than your hand or you cast a spell from anywhere other than your hand, create a 2/2 red Spawn creature token."
    )
    assert whole
    land, cast = t.alternatives
    assert land.event_kinds == frozenset({EventKind.ENTERS_BATTLEFIELD})
    assert Zone.HAND not in land.from_zones and Zone.GRAVEYARD in land.from_zones and Zone.EXILE in land.from_zones
    assert cast.subject.not_cast_from == frozenset({Zone.HAND})


# -- "with mana value greater than the number of experience counters you have" --


def test_mana_value_greater_than_experience():
    from mtgfish.rules.kernel.query import Comparison, ValueKind

    t, whole = _read(
        "Whenever you cast an instant or sorcery spell with mana value greater than the number of experience counters you have, you get an experience counter."
    )
    assert whole
    bound = t.subject.mana_value
    assert bound.comparison is Comparison.GT and bound.value.kind is ValueKind.EXPERIENCE


# -- "an opponent casts a spell with the chosen name" --


def test_spell_with_the_chosen_name():
    t, whole = _read("Whenever an opponent casts a spell with the chosen name, they lose 3 life and you draw a card.")
    assert whole
    assert t.subject.of_chosen_name


def test_spell_with_the_chosen_name_not_at_the_end_is_unread():
    # Kai Winn's "with the chosen name or activates an ability of a source
    # with the chosen name" is a second event this reading doesn't cover.
    t, whole = _read(
        "Whenever an opponent casts a spell with the chosen name or activates an ability of a source with the chosen name, you draw a card."
    )
    assert not (whole and t.subject is not None and t.subject.of_chosen_name and not t.alternatives)


# -- "a creature spell that doesn't share a creature type with ... or ..." --


def test_spell_that_doesnt_share_a_creature_type():
    t, whole = _read(
        "Whenever you cast a creature spell that doesn't share a creature type with a creature you control or a creature card in your graveyard, copy that spell."
    )
    assert whole
    assert t.subject.shares == "creature type" and t.subject.shares_none
    yours, graveyard = t.subject.shares_with
    assert yours.zones == frozenset({Zone.BATTLEFIELD}) or not yours.zones
    assert graveyard.zones == frozenset({Zone.GRAVEYARD})
    assert yours.count is None and graveyard.count is None


def test_spell_that_doesnt_share_a_creature_type_unreadable_noun():
    t, whole = _read("Whenever you cast a creature spell that doesn't share a creature type with each blorp you control, draw a card.")
    assert not (whole and t.subject.shares)


# -- event state ANDed onto trigger_if (CR 603.2) ----------------------------


def test_kicked_while_monarch_is_both():
    from mtgfish.rules.kernel.query import ConditionKind

    t, whole = _read("Whenever you cast a kicked spell while you're the monarch, draw a card.")
    assert whole and t.intervening_if.is_always
    assert t.trigger_if.kind is ConditionKind.AND
    kinds = {c.kind for c in t.trigger_if.operands}
    assert ConditionKind.IS_MONARCH in kinds and ConditionKind.OR in kinds


# -- the effect's X is the spell's X (CR 107.3e) ------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Whenever you cast a spell with {X} in its mana cost, create a 0/0 green Hydra creature token, then put X +1/+1 counters on it.",
        "Whenever you cast your first spell with {X} in its mana cost each turn, put X +1/+1 counters on this.",
        "Whenever you cast a spell with {X} in its mana cost, look at the top X cards of your library. Put one of them into your hand and the rest on the bottom of your library in a random order.",
    ],
)
def test_x_of_spell(text):
    t, whole = _read(text)
    assert whole and t.x_of_spell and t.subject.mana_cost_has_x


def test_x_without_x_in_the_effect_is_not_the_spells():
    t, whole = _read("Whenever you cast a spell with {X} in its mana cost, put two charge counters on this artifact.")
    assert whole and not t.x_of_spell


@pytest.mark.parametrize(
    "text",
    [
        "Whenever you cast a spell with {X} in its mana cost, you may pay {X}. If you do, draw X cards.",
        "Whenever you cast a spell with {X} in its mana cost, draw X cards, where X is the number of artifacts you control.",
    ],
)
def test_x_defined_or_paid_by_the_effect_is_refused(text):
    t, whole = _read(text)
    assert not (whole and t.x_of_spell)


# -- "a Doctor spell or creature spell with doctor's companion" ---------------


def test_second_spell_noun_without_its_article():
    t, whole = _read("Whenever you cast a Doctor spell or creature spell with doctor's companion, draw a card.")
    assert whole
    doctor, companion = t.subject.any_of
    assert doctor.subtypes_any == ("Doctor",) or "Doctor" in (doctor.subtypes_any + doctor.subtypes_all)
    assert companion.has_keyword == ("doctor's companion",)


def test_second_noun_without_its_article_must_be_a_spell():
    stream = Stream.of("Whenever you cast a Doctor spell or creature, draw a card.")
    t = parse_trigger(stream)
    assert t is None or stream.tokens[stream.mark() - 1].text != ","

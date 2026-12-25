"""The third batch of wordings: "becomes ...", "for as long as ...", counters
on the way to the battlefield, who a sentence's damage and changes are for,
and coins. Each test names a card whose words prove it."""

from __future__ import annotations

import pytest

from mtgfish.parser.clauses import parse_effects
from mtgfish.parser.compile import parse_card, working
from mtgfish.parser.tokens import Stream
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.enums import CardType, Color, Duration
from mtgfish.rules.kernel.query import ControllerRelation, PlayerScope, ValueKind


def nodes(card_db, name, starts=""):
    """Every effect node of the card's one ability that starts like this; it must work."""
    abilities = [a for a in parse_card(card_db.lookup(name)).faces[0].abilities if a.effects and a.text.startswith(starts)]
    assert abilities and all(working(a) for a in abilities), name
    return [n for e in abilities[0].effects for n in e.walk()]


def only(found, kind):
    (node,) = [n for n in found if n.kind is kind]
    return node


def reads(text):
    stream = Stream.of(text)
    return parse_effects(stream) is not None and stream.done


# -- "becomes ..." (CR 205.1a-b, 613.1d-f, 613.4b) -----------------------------


def test_becomes_sets_types_colours_and_size(card_db):
    found = nodes(card_db, "Dragonshift", "Until end of turn")
    types = only(found, EffectKind.ADD_TYPE)
    assert types.keywords == ("Dragon",) and types.rule == "replaces-types"
    assert only(found, EffectKind.SET_COLOR).colors == Color.BLUE | Color.RED
    size = only(found, EffectKind.SET_PT)
    assert (size.amount.constant, size.amount2.constant) == (4, 4)
    assert only(found, EffectKind.REMOVE_ABILITIES).keywords == ("*",)
    # One creature, chosen once, for the whole sentence.
    assert sum(n.is_targeted and not n.same_target for n in found) == 1


def test_becomes_keeps_what_the_words_keep(card_db):
    found = nodes(card_db, "Phantasmal Form", "Until end of turn")
    assert only(found, EffectKind.ADD_TYPE).rule != "replaces-types"


def test_becomes_as_big_as_its_mana_value(card_db):
    size = only(nodes(card_db, "Karn's Touch"), EffectKind.SET_PT)
    assert size.amount.kind is ValueKind.MANA_VALUE and size.amount.of_affected


@pytest.mark.parametrize("name", ["Figure of Destiny", "Opal Champion"])
def test_it_in_if_this_is_x_it_becomes_is_this(card_db, name):
    for ability in parse_card(card_db.lookup(name)).faces[0].abilities:
        for node in (n for e in ability.effects for n in e.walk()):
            assert node.targets is None or node.targets.source_only


@pytest.mark.parametrize("name", ["Ray of Frost", "Volition Reins", "Howl of the Hunt"])
def test_it_in_if_enchanted_creature_is_x_is_that_creature(card_db, name):
    """Before, "it" was the Aura, which entered."""
    (acts,) = nodes(card_db, name, "When this Aura enters")
    assert acts.targets.has_attached.source_only and not acts.targets.source_only


@pytest.mark.parametrize(
    "name, starts, kind",
    [("Draconic Destiny", "Enchanted creature gets", EffectKind.ADD_TYPE), ("Heliod's Punishment", "Enchanted creature can't", EffectKind.REMOVE_ABILITIES)],
)
def test_it_in_a_static_ability_is_what_it_was_about(card_db, name, starts, kind):
    """Nothing resolves, so nothing is remembered."""
    assert only(nodes(card_db, name, starts), kind).targets.has_attached.source_only


def test_all_abilities_but_some_is_not_all():
    assert not reads("Target creature loses all abilities except flying until end of turn.")


# -- "for as long as ..." (CR 611.2b) ------------------------------------------


@pytest.mark.parametrize(
    "name, starts, kind, duration",
    [
        ("Roil Elemental", "Whenever", EffectKind.GAIN_CONTROL, Duration.WHILE_YOU_CONTROL_SOURCE),
        ("Dungeon Geists", "When", EffectKind.RESTRICTION, Duration.WHILE_YOU_CONTROL_SOURCE),
        ("Endoskeleton", "{2}", EffectKind.MODIFY_PT, Duration.WHILE_SOURCE_TAPPED),
        ("Vedalken Shackles", "{2}", EffectKind.GAIN_CONTROL, Duration.WHILE_SOURCE_TAPPED),
    ],
)
def test_as_long_as_this(card_db, name, starts, kind, duration):
    assert only(nodes(card_db, name, starts), kind).duration is duration


def test_a_duration_only_for_what_can_last():
    assert not reads("Destroy target creature for as long as you control this creature.")


# -- counters on the way to the battlefield (CR 122.6) --------------------------


@pytest.mark.parametrize(
    "name, kind, counter",
    [
        ("Persist", EffectKind.PUT_ONTO_BATTLEFIELD, "-1/-1"),
        ("Unbreakable Bond", EffectKind.PUT_ONTO_BATTLEFIELD, "lifelink"),
        ("Neoform", EffectKind.SEARCH_LIBRARY, "+1/+1"),
    ],
)
def test_onto_the_battlefield_with_a_counter(card_db, name, kind, counter):
    assert only(nodes(card_db, name), kind).counter_type == counter


# -- whose creatures, and who else is hit ---------------------------------------


@pytest.mark.parametrize("name", ["Earthquake", "Volcanic Fallout"])
def test_each_creature_and_each_player_is_one_event(card_db, name):
    """The players were a flag the engine never read: they took nothing."""
    damage = only(nodes(card_db, name, "this deals"), EffectKind.DAMAGE)
    assert damage.targets.types_all == CardType.CREATURE
    assert damage.players.scope is PlayerScope.EACH_PLAYER


@pytest.mark.parametrize("name", ["Goblin Chainwhirler", "End the Festivities"])
def test_they_are_the_players_just_hit(card_db, name):
    starts = "When" if name == "Goblin Chainwhirler" else ""
    damage = only(nodes(card_db, name, starts), EffectKind.DAMAGE)
    assert damage.targets.controller is ControllerRelation.OPPONENT
    assert damage.players.scope is PlayerScope.EACH_OPPONENT


@pytest.mark.parametrize("name", ["Sudden Spoiling", "Polymorphist's Jest", "Shields of Velis Vel"])
def test_target_players_creatures_have_a_target_player(card_db, name):
    found = [n for n in nodes(card_db, name, "Creatures" if name.startswith("Shields") else "Until") if n.targets is not None]
    assert found and all(n.players.scope is PlayerScope.TARGET_PLAYER and n.is_targeted for n in found)
    assert sum(not n.same_target for n in found) == 1


@pytest.mark.parametrize("name", ["Theft of Dreams", "Encircling Fissure", "Divine Congregation"])
def test_counting_what_a_target_player_controls_chooses_the_player(card_db, name):
    found = nodes(card_db, name)
    (player,) = [n for n in found if n.is_targeted]
    assert player.kind is EffectKind.NOTHING
    assert player.players.scope in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT)


def test_each_creature_deals_the_damage_itself(card_db):
    """"Each creature deals damage to itself equal to its power": its own
    power, not the spell's."""
    damage = only(nodes(card_db, "Wave of Reckoning"), EffectKind.DAMAGE)
    assert damage.damage_source.remembered and damage.targets.remembered


def test_he_is_this_creature(card_db):
    """A legendary creature's text calls it he, she or they."""
    texts = [a.text for a in parse_card(card_db.lookup("Okaun, Eye of Chaos")).faces[0].abilities]
    assert any("double" in t for t in texts)


# -- awaken (CR 702.113) and coins (CR 705) --------------------------------------


def test_awaken_asks_whether_its_cost_was_paid(card_db):
    (spell,) = [
        a for a in parse_card(card_db.lookup("Ruinous Path")).faces[0].abilities if a.keyword == "Awaken" and a.effects
    ]
    (guarded,) = spell.effects
    assert guarded.kind is EffectKind.CONDITIONAL and guarded.condition.keyword == "Awaken"
    assert {EffectKind.SET_PT, EffectKind.GRANT_ABILITY} <= {n.kind for n in guarded.walk()}


@pytest.mark.parametrize("name", ["Mana Crypt", "Stitch in Time", "Goblin Archaeologist", "Okaun, Eye of Chaos"])
def test_coin_cards_work(card_db, name):
    assert any(
        n.kind is EffectKind.FLIP_COIN
        for a in parse_card(card_db.lookup(name)).faces[0].abilities
        if working(a)
        for e in a.effects
        for n in e.walk()
    )


def test_until_you_lose_a_flip(card_db):
    found = [
        n
        for a in parse_card(card_db.lookup("Zndrsplt, Eye of Wisdom")).faces[0].abilities
        for e in a.effects
        for n in e.walk()
        if n.kind is EffectKind.FLIP_COIN
    ]
    assert [n.until_loss for n in found] == [True]

"""The six structural gaps from docs/parser-gaps.md, pinned.

Each of these was a whole *category* of card rather than a single template, so
each test names the category and one card that proves it. The point of pinning
them is that grammar work tends to trade one template for another, and a
category regressing is much harder to notice than a card regressing.
"""

from __future__ import annotations

from mtgfish.parser.compile import understood as _understood

import pytest

from mtgfish.parser.clauses import parse_effects
from mtgfish.parser.nouns import parse_object_filter, parse_value, singular
from mtgfish.parser.tokens import Stream
from mtgfish.parser.triggers import parse_trigger
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.enums import CardType
from mtgfish.rules.kernel.query import PlayerScope, ValueKind


def _reads(text, parser=parse_effects):
    """Whether the grammar reads the whole of ``text`` and nothing less."""
    stream = Stream.of(text)
    result = parser(stream)
    return result is not None and stream.done


# ---------------------------------------------------------------------------
# 1. Noun phrases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "phrase",
    [
        "artifact, enchantment, or planeswalker",
        "artifact, creature, or land",
        "instant or sorcery spell",
        "creature or planeswalker you control",
    ],
)
def test_a_comma_separated_type_list_is_a_disjunction(card_db, phrase):
    """"or" is written once, before the last item only. Requiring a
    conjunction at every step stopped dead at the first comma."""
    card_db.registry()
    stream = Stream.of(phrase)
    spec = parse_object_filter(stream)
    assert spec is not None and stream.done
    assert spec.types_any, "a list of types must be ANY, never ALL"
    assert not spec.types_all, "read as ALL it would match almost nothing"


@pytest.mark.parametrize(
    ("plural", "expected"),
    [("Goblins", "Goblin"), ("Elves", "Elf"), ("Ninjas", "Ninja"), ("Allies", "Ally")],
)
def test_plural_creature_types_are_understood(card_db, plural, expected):
    """The registry holds singulars and oracle text pluralises freely, so
    every tribal card in the format failed on its own creature type."""
    card_db.registry()
    assert singular(plural) == expected


def test_a_leading_state_adjective_reads(card_db):
    card_db.registry()
    stream = Stream.of("Attacking Ninjas you control")
    spec = parse_object_filter(stream)
    assert spec is not None and stream.done
    assert spec.attacking is True
    assert spec.subtypes_all == ("Ninja",)


def test_a_subtype_disjunction_is_not_a_conjunction(card_db):
    card_db.registry()
    stream = Stream.of("Elf or Goblin creature")
    spec = parse_object_filter(stream)
    assert spec is not None and stream.done
    assert set(spec.subtypes_any) == {"Elf", "Goblin"}
    assert not spec.subtypes_all, "nothing is both an Elf and a Goblin"


def test_the_top_of_a_library_is_a_position_not_just_a_zone(card_db):
    """CR 401.2: a library is ordered. An effect on "the top card" must not be
    free to pick any card in the library."""
    card_db.registry()
    stream = Stream.of("the top card of your library")
    spec = parse_object_filter(stream)
    assert spec is not None and stream.done
    assert spec.from_top == 1

    stream = Stream.of("the top three cards of their library")
    spec = parse_object_filter(stream)
    assert spec is not None and stream.done
    assert spec.from_top == 3


def test_a_superlative_reads_over_a_filter(card_db):
    card_db.registry()
    stream = Stream.of("the greatest mana value among permanents you control")
    value = parse_value(stream)
    assert value is not None and stream.done
    assert value.kind is ValueKind.GREATEST_AMONG
    assert value.filter is not None
    assert value.operands and value.operands[0].kind is ValueKind.MANA_VALUE


# ---------------------------------------------------------------------------
# 2. Conditions
# ---------------------------------------------------------------------------


def test_unless_modifies_the_effect_before_it(card_db):
    """The dangerous failure, not the loud one.

    Read as a sibling clause, "draw a card unless that player pays {1}" became
    "draw a card" *and* something else entirely - Rhystic Study parsed into a
    cost increase, which is a completely different card that still ran.
    """
    card_db.registry()
    stream = Stream.of("you may draw a card unless that player pays {1}.")
    effects = parse_effects(stream)
    assert effects is not None and stream.done
    assert len(effects) == 1, "the unless clause is not a second effect"

    kinds = {node.kind for effect in effects for node in effect.walk()}
    assert EffectKind.UNLESS_PAYS in kinds
    assert EffectKind.MODIFY_COST not in kinds, "this is not a cost increase"


def test_unless_carries_the_cost_that_stops_it(card_db):
    card_db.registry()
    effects = parse_effects(
        Stream.of("you may draw a card unless that player pays {1}.")
    )
    escape = next(
        node
        for effect in effects
        for node in effect.walk()
        if node.kind is EffectKind.UNLESS_PAYS
    )
    assert escape.pay_cost is not None
    assert escape.children, "the effect it guards must survive"


@pytest.mark.parametrize(
    "text",
    [
        "This creature gets +1/+1 as long as you control an artifact.",
        "As long as you control an artifact, this creature gets +1/+1.",
        "This creature has flying as long as you control an artifact.",
    ],
)
def test_as_long_as_reads_on_either_side(card_db, text):
    """Oracle text puts the condition before or after the effect and means the
    same thing. Only the leading form was read, and the trailing one is the
    commoner of the two."""
    card_db.registry()
    assert _reads(text)


# ---------------------------------------------------------------------------
# 3. Trigger conditions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Whenever this creature or another creature you control dies, draw a card",
        "Whenever this creature is dealt damage, you gain 2 life",
        "Whenever this creature becomes the target of a spell, draw a card",
        "Whenever a creature you control attacks or blocks, draw a card",
        "Whenever this creature becomes untapped, draw a card",
    ],
)
def test_trigger_conditions_that_used_to_give_up_immediately(card_db, text):
    card_db.registry()
    stream = Stream.of(text)
    assert parse_trigger(stream) is not None


def test_a_disjunctive_subject_includes_the_source(card_db):
    """"this creature or another creature you control" is every creature you
    control - the union of the source and the others."""
    card_db.registry()
    trigger = parse_trigger(
        Stream.of(
            "Whenever this creature or another creature you control dies, draw a card"
        )
    )
    assert trigger is not None
    assert trigger.subject is not None
    assert not trigger.subject.other_than_source


# ---------------------------------------------------------------------------
# 4. Characteristic-defining abilities
# ---------------------------------------------------------------------------


def test_a_defined_pt_is_marked_characteristic_defining(card_db):
    """CR 604.3 puts these in layer 7a, before every other P/T effect. Read as
    an ordinary setting effect it would land in 7b and overwrite counters."""
    from mtgfish.parser import parse_card

    card = card_db.lookup("Nightmare")
    assert card is not None
    abilities = [a for face in parse_card(card).faces for a in face.abilities]
    defined = [a for a in abilities if a.is_characteristic_defining]
    assert defined, [a.text for a in abilities]

    effect = defined[0].effects[0]
    assert effect.kind is EffectKind.SET_PT
    assert effect.amount.kind is ValueKind.COUNT


def test_a_cda_functions_outside_the_battlefield(card_db):
    """CR 604.3: a CDA applies in every zone."""
    from mtgfish.parser import parse_card
    from mtgfish.rules.kernel.enums import Zone

    card = card_db.lookup("Nightmare")
    defined = [
        a
        for face in parse_card(card).faces
        for a in face.abilities
        if a.is_characteristic_defining
    ]
    assert Zone.GRAVEYARD in defined[0].functions_in


# ---------------------------------------------------------------------------
# 5. Prevention
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Prevent all combat damage that would be dealt this turn.",
        "Prevent all combat damage that would be dealt to this creature.",
        "Prevent the next 3 damage that would be dealt to target creature this turn.",
        "Prevent all damage that would be dealt to you this turn.",
    ],
)
def test_prevention_shapes(card_db, text):
    card_db.registry()
    assert _reads(text)


# ---------------------------------------------------------------------------
# 6. Mana restrictions
# ---------------------------------------------------------------------------


def test_restricted_mana_cannot_pay_for_the_wrong_spell(card_db, tmp_path):
    """The whole point of reading the rider.

    Mana that is supposed to be narrow being spendable on anything is a
    straightforward overstatement of how fast a deck is - and it would show up
    in a run as nothing but good draws.
    """
    from mtgfish.parser.verdicts import VerdictStore
    from mtgfish.rules.cr100_game_concepts.cr106_mana import ManaKind, SpendOnlyOn
    from mtgfish.rules.kernel.enums import Color, Zone
    from mtgfish.rules.kernel.query import ObjectFilter
    from mtgfish.ui.sandbox import Sandbox

    box = Sandbox(db=card_db, verdicts=VerdictStore(tmp_path / "v.json"))
    only_creatures = SpendOnlyOn(
        key="creature spells",
        filter=ObjectFilter(
            types_all=CardType.CREATURE, zones=frozenset({Zone.STACK})
        ),
    )
    pool = box.game.player(0).mana_pool
    for color in (Color.NONE, Color.RED, Color.GREEN):
        pool.add(ManaKind(color, restriction=only_creatures), 4)

    box.put("Grizzly Bears", "hand", 0)
    box.put("Lightning Bolt", "hand", 0)

    offered = [action["description"] for action in box.legal()]
    assert any("Grizzly Bears" in text for text in offered)
    assert not any("Lightning Bolt" in text for text in offered), (
        "restricted mana must not make a noncreature spell look castable"
    )


@pytest.mark.parametrize(
    "name, in_graveyard",
    [
        # CR 113.6m: the effect moves this card out of the graveyard.
        ("Bloodghast", True),
        ("Skyfire Phoenix", True),
        # About what it enchants: triggers on the battlefield, looking back.
        ("Screams from Within", False),
        ("Genju of the Realm", False),
    ],
)
def test_a_trigger_that_returns_this_card_from_the_graveyard_works_there(card_db, name, in_graveyard):
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.enums import Zone

    triggers = [
        a.trigger
        for face in parse_card(card_db.lookup(name)).faces
        for a in face.abilities
        if a.trigger is not None and "graveyard" in a.text
    ]
    assert triggers, name
    assert all((t.functions_in == frozenset({Zone.GRAVEYARD})) is in_graveyard for t in triggers)


def test_your_commander_from_the_command_zone(card_db):
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.enums import Zone
    from mtgfish.rules.kernel.query import ControllerRelation

    face = parse_card(card_db.lookup("Command Beacon")).faces[0]
    move = face.abilities[-1].effects[0]
    assert move.kind is EffectKind.MOVE_ZONE and move.zone is Zone.HAND
    assert move.targets.is_commander and move.targets.owner is ControllerRelation.YOU
    assert move.targets.zones == frozenset({Zone.COMMAND})


def test_discarding_at_random_is_not_the_players_choice(card_db):
    from mtgfish.parser.compile import parse_card

    effect = parse_card(card_db.lookup("Hymn to Tourach")).faces[0].abilities[0].effects[0]
    assert effect.kind is EffectKind.DISCARD and effect.amount.constant == 2
    assert "at random" in effect.keywords
    plain = parse_effects(Stream.of("Target player discards two cards."))[0]
    assert "at random" not in plain.keywords


def test_unless_any_player_pays_is_left_unread(card_db):
    """The first player who pays stops it; the IR can only ask each player in
    turn, so the card stays unread rather than misread."""
    from mtgfish.parser.compile import parse_card

    assert not parse_card(card_db.lookup("Icy Prison")).fully_parsed
    # A condition about "a player" still reads.
    assert parse_card(card_db.lookup("Abandoned Campground")).fully_parsed


def test_a_basic_land_type_is_any_of_the_five():
    """CR 305.6: "a land card with a basic land type" (Boseiju)."""
    spec = parse_object_filter(Stream.of("a land card with a basic land type"))
    assert spec is not None and set(spec.subtypes_any) == {"Plains", "Island", "Swamp", "Mountain", "Forest"}
    assert spec.types_all & CardType.LAND


@pytest.mark.parametrize("text, targeted", [
    ("The owner of target permanent shuffles it into their library.", True),
    ("Target creature's owner shuffles it into their library.", True),
])
def test_the_owner_of_a_target_shuffles_that_target_in(text, targeted):
    """Chaos Warp: the target is what moves, and it's shuffled in."""
    effect = parse_effects(Stream.of(text))[0]
    assert effect.kind is EffectKind.MOVE_ZONE and effect.is_targeted is targeted
    assert not effect.targets.remembered and "shuffle" in effect.keywords


def test_shuffle_this_into_its_owners_library():
    """The Zenith and Beacon cycles: the card itself, shuffled in."""
    effect = parse_effects(Stream.of("Shuffle this into its owner's library."))[0]
    assert effect.kind is EffectKind.MOVE_ZONE and effect.targets.source_only
    assert "shuffle" in effect.keywords


def test_if_instead_replaces_the_effect_before_it():
    """Field Research: the kicked draw replaces the plain one, not both."""
    effects = parse_effects(Stream.of("Draw two cards. If this spell was kicked, draw three cards instead."))
    assert len(effects) == 1
    only = effects[0]
    assert only.kind is EffectKind.CONDITIONAL
    assert only.children[0].amount.constant == 3 and only.otherwise[0].amount.constant == 2


@pytest.mark.parametrize("text", [
    # ("that creature" as the first effect's target reads now: the
    # conditional holds the target, test_choose_the_target_then_the_branch.)
    # Different kinds of effect after more than one instruction: what
    # "instead" replaces isn't plain. (After a single instruction it is that
    # one: Withering Curse, tests/parser/test_instead_conditionals.py.)
    "Draw a card. Scry 1. If you control a Forest, create a 1/1 white Spirit creature token instead.",
])
def test_if_instead_is_left_unread_when_it_refers_back(text):
    assert parse_effects(Stream.of(text)) is None


@pytest.mark.parametrize("word, subtype", [("equipped", "Equipment"), ("enchanted", "Aura")])
def test_this_is_equipped_or_enchanted(word, subtype):
    """"As long as this creature is equipped": something of that kind is attached."""
    from mtgfish.parser.clauses import parse_condition_text

    condition = parse_condition_text(Stream.of(f"this creature is {word}"))
    assert condition is not None
    attached = condition.filter.has_attached
    assert attached is not None and attached.subtypes_any == (subtype,)


@pytest.mark.parametrize("name, subject", [
    ("Kor Duelist", "source"),            # "this creature is equipped, it has ..."
    ("Clout of the Dominus", "attached"), # "enchanted creature is blue, it gets ..."
    ("Narcolepsy", "attached"),           # a step trigger: "tap it"
])
def test_it_in_a_static_ability_is_the_conditions_object(card_db, name, subject):
    """readings_queue.md: "it" here once meant whatever was just referred to,
    which in a static ability is nothing, so the bonus reached every permanent."""
    from mtgfish.parser.compile import parse_card

    nodes = [n for face in parse_card(card_db.lookup(name)).faces for a in face.abilities
             for e in a.effects for n in e.walk() if n.targets is not None]
    assert nodes and not any(n.targets.remembered for n in nodes)
    if subject == "source":
        assert any(n.targets.source_only for n in nodes)
    else:
        assert any(n.targets.has_attached is not None and n.targets.has_attached.source_only for n in nodes)


def test_that_creature_with_nothing_to_name_is_a_placeholder(card_db):
    """Deadly Wanderings: "that creature" is the one creature you control,
    which the IR can't name; a named placeholder that stays off rather than
    a reading that covers every creature."""
    from mtgfish.parser.compile import parse_card, working

    (ability,) = parse_card(card_db.lookup("Deadly Wanderings")).faces[0].abilities
    assert ability.effects[0].kind is EffectKind.DUMMY and not working(ability)


@pytest.mark.parametrize("name", ["Dovin's Veto", "Carnage Tyrant"])
def test_cant_be_countered_works_on_the_stack(card_db, name):
    """readings_queue.md: on an instant it was a spell effect (runs on
    resolution, too late); on a permanent, it worked on the battlefield."""
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.cr600_spells_and_abilities.abilities import AbilityKind
    from mtgfish.rules.kernel.enums import Zone

    face = parse_card(card_db.lookup(name)).faces[0]
    line = next(a for a in face.abilities if a.text.lower().startswith("this spell can't be countered"))
    assert line.kind is AbilityKind.STATIC and line.functions_in == frozenset({Zone.STACK})


def test_every_basic_land_type_is_all_five(card_db):
    """Dryad of the Ilysian Grove (readings_queue.md): read as no types."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Dryad of the Ilysian Grove")).faces[0]
    added = [n for a in face.abilities for e in a.effects for n in e.walk() if n.kind is EffectKind.ADD_TYPE]
    assert added and set(added[0].keywords) == {"Plains", "Island", "Swamp", "Mountain", "Forest"}


@pytest.mark.parametrize("name", ["The Great Henge", "Ghalta, Primal Hunger", "Drag to the Underworld"])
def test_costs_x_less_keeps_its_definition(card_db, name):
    """readings_queue.md: "costs {X} less ..., where X is ..." read as "costs
    0 less" ({X} has mana value 0). X is now the trailing definition."""
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.query import ValueKind

    face = parse_card(card_db.lookup(name)).faces[0]
    change = next(n for a in face.abilities for e in a.effects for n in e.walk() if n.kind is EffectKind.MODIFY_COST)
    assert change.amount.kind is ValueKind.PRODUCT
    sign, x = change.amount.operands
    assert sign.constant == -1 and x.kind not in (ValueKind.X, ValueKind.CONSTANT)


@pytest.mark.parametrize("name, tapped", [
    ("Rom and Leeta, Unlikely Pair", True),  # "create two tapped Treasure tokens"
    ("Fallaji Excavation", True),  # "Create three tapped Powerstone tokens"
    ("Smothering Tithe", False),  # "create a Treasure token"
])
def test_a_tapped_token_enters_tapped(card_db, name, tapped):
    """The noun reader took "tapped" as a filter constraint and nothing carried
    it to the token, so every "create a tapped ..." token entered untapped."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup(name)).faces[0]
    made = [n for a in face.abilities for e in a.effects for n in e.walk() if n.kind is EffectKind.CREATE_TOKEN]
    assert made and all(n.token.enters_tapped is tapped for n in made)


@pytest.mark.parametrize("name, events", [
    ("Teysa Karlov", {"DIES"}),
    ("Panharmonicon", {"ENTERS_BATTLEFIELD"}),
    ("Gandalf the White", {"ENTERS_BATTLEFIELD", "LEAVES_BATTLEFIELD"}),
    ("Wulfgar of Icewind Dale", {"ATTACKS"}),
])
def test_an_extra_trigger_keeps_its_causing_event(card_db, name, events):
    """"If a creature *dying* causes a triggered ability ... to trigger": the
    participle was skipped, so Teysa doubled a creature's entering triggers."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup(name)).faces[0]
    extra = next(e for a in face.abilities for e in a.effects if e.kind is EffectKind.EXTRA_TRIGGER)
    assert {k.name for k in extra.trigger.event_kinds} == events


def test_an_extra_trigger_with_an_unknown_event_is_unread():
    from mtgfish.parser.clauses import _causing_event

    assert _causing_event("drawing a card") is None


def test_its_inside_a_target_filters_x_is_the_source(card_db):
    """Julian Bashir (readings_queue.md): "mana value X or less ..., where X
    is its power". With "its" as the affected object, the engine compared each
    card's mana value with that card's own power."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Julian Bashir, Frontier Doctor")).faces[0]
    put = next(e for a in face.abilities for e in a.effects if e.kind is EffectKind.PUT_ONTO_BATTLEFIELD)
    bound = put.targets.mana_value.value
    assert bound.kind.name == "POWER" and not bound.of_affected


@pytest.mark.parametrize("name, free", [
    ("Ragavan, Nimble Pilferer", False),  # "you may cast that card"
    ("Yawgmoth's Will", False),  # "you may play lands and cast spells from your graveyard"
    ("Torrential Gearhulk", True),  # "... without paying its mana cost"
])
def test_cast_pays_unless_it_says_free(card_db, name, free):
    """readings_queue.md: the keyword-action table made every "cast" free,
    so Ragavan's and Yawgmoth's Will's casts cost nothing."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup(name)).faces[0]
    kinds = {n.kind for a in face.abilities for e in a.effects for n in e.walk()}
    assert (EffectKind.CAST_WITHOUT_PAYING in kinds) is free
    if not free:
        permitted = [r for a in face.abilities for e in a.effects for n in e.walk() for r in n.restrictions]
        assert permitted and not any(r.without_paying for r in permitted)


def test_a_free_cast_keeps_its_count(card_db):
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Sram's Expertise")).faces[0]
    cast = next(n for a in face.abilities for e in a.effects for n in e.walk() if n.kind is EffectKind.CAST_WITHOUT_PAYING)
    assert cast.targets.count is not None


def test_cast_this_spell_only_during_is_not_an_instruction(card_db):
    """Delirium: a timing restriction, read as the spell casting itself."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Delirium")).faces[0]
    line = next(a for a in face.abilities if a.text.startswith("Cast this spell only"))
    # Now the named restriction kind, never a cast instruction.
    assert [e.rule for e in line.effects] == ["cast-only-restriction"]
    assert not any(n.kind is EffectKind.CAST_WITHOUT_PAYING for e in line.effects for n in e.walk())


@pytest.mark.parametrize("name", ["Purphoros, God of the Forge", "Xenagos, God of Revels"])
def test_a_god_isnt_a_creature_below_its_devotion(card_db, name):
    """The Theros gods' "As long as your devotion to red is less than five,
    this isn't a creature" was unread."""
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.enums import CardType

    parsed = parse_card(card_db.lookup(name))
    assert parsed.fully_parsed
    line = next(a for a in parsed.faces[0].abilities if "isn't a creature" in a.text)
    assert [(e.kind, e.types) for e in line.effects] == [(EffectKind.REMOVE_TYPE, CardType.CREATURE)]
    assert line.static_condition.value.kind.name == "DEVOTION"


@pytest.mark.parametrize("name, scope", [
    ("Primeval Light", "TARGET_PLAYER"),  # "Destroy all enchantments target player controls."
    ("Overwhelming Forces", "TARGET_OPPONENT"),  # "Destroy all creatures target opponent controls."
])
def test_target_player_controls_targets_the_player(card_db, name, scope):
    """The rules session (rules.md, 28 Nov): "target player controls" read as
    a controller with no player and no target, so there was no player to
    choose. The instruction targets the player now."""
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.query import ControllerRelation

    effect = parse_card(card_db.lookup(name)).faces[0].abilities[0].effects[0]
    assert effect.is_targeted and effect.players.scope.name == scope
    assert effect.targets.controller is ControllerRelation.SPECIFIC


def test_each_player_carries_through_living_death(card_db):
    """rules.md (28 Nov): Living Death's sacrifice read as yours, and the
    returned creatures entered under your control."""
    from mtgfish.parser.compile import parse_card

    line = parse_card(card_db.lookup("Living Death")).faces[0].abilities[0]
    exile, sacrifice, put = line.effects
    assert exile.players.scope.name == sacrifice.players.scope.name == "EACH_PLAYER"
    assert put.under_owners_control


def test_target_player_exiles_targets_the_player(card_db):
    from mtgfish.parser.compile import parse_card

    effect = parse_card(card_db.lookup("Tombfire")).faces[0].abilities[0].effects[0]
    assert effect.is_targeted and effect.players.scope.name == "TARGET_PLAYER"


@pytest.mark.parametrize("name", ["Explosive Growth", "Electrostatic Bolt", "Elder Cathar"])
def test_choose_the_target_then_the_branch(card_db, name):
    """"Target creature gets +2/+2. If this spell was kicked, that creature
    gets +5/+5 instead" (decided yes, 28 Nov): the conditional holds the one
    target; both branches act on it (same_target)."""
    from mtgfish.parser.compile import parse_card

    parsed = parse_card(card_db.lookup(name))
    assert parsed.fully_parsed
    line = next(a for a in parsed.faces[0].abilities if "instead" in a.text)
    branch = next(n for e in line.effects for n in e.walk() if n.kind is EffectKind.CONDITIONAL)
    assert branch.is_targeted and not branch.same_target
    assert all(child.same_target for child in (*branch.children, *branch.otherwise))


def test_a_replacement_with_its_own_target(card_db):
    """Tear Asunder's kicked half exiles "target nonland permanent": which of
    the two is chosen is settled by how it was cast (CR 601.2b-c)."""
    from mtgfish.parser.compile import parse_card

    card = parse_card(card_db.lookup("Tear Asunder"))
    assert card.fully_parsed
    (choice,) = card.faces[0].abilities[-1].effects
    assert choice.condition.kind.name == "WAS_KICKED"
    assert choice.children[0].is_targeted and choice.otherwise[0].is_targeted
    assert choice.children[0].targets is not choice.otherwise[0].targets


@pytest.mark.parametrize("name", ["Fertile Ground", "Utopia Sprawl", "Dawn's Reflection"])
def test_land_auras_that_add_an_additional_mana(card_db, name):
    """"Whenever enchanted Forest is tapped for mana, its controller adds an
    additional one mana of ..." - the maker, "additional", and a subtype as
    the enchanted noun all read now."""
    from mtgfish.parser.compile import parse_card

    parsed = parse_card(card_db.lookup(name))
    assert parsed.fully_parsed
    trigger = next(a for a in parsed.faces[0].abilities if "tapped for mana" in a.text)
    add = trigger.effects[0]
    assert add.kind is EffectKind.ADD_MANA and add.players.scope.name != "YOU"


@pytest.mark.parametrize("name, phases", [
    ("Hellkite Charger", [2]),  # an additional combat phase
    ("Aggravated Assault", [3, 2]),  # combat followed by main, listed last phase first
])
def test_an_additional_phase_names_the_phase(card_db, name, phases):
    """The extra-phase effect's amount is the phase the engine adds (CR 500.8).
    It was the number of phases: "an additional combat phase" added a main
    phase, and "combat followed by main" only the combat."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup(name)).faces[0]
    found = [n.amount.constant for a in face.abilities for e in a.effects for n in e.walk() if n.kind is EffectKind.EXTRA_PHASE]
    assert found == phases


def test_its_your_main_phase_is_your_turn_in_a_main_phase():
    from mtgfish.parser.clauses import parse_condition_text
    from mtgfish.rules.kernel.query import ConditionKind

    condition = parse_condition_text(Stream.of("it's your main phase"))
    assert condition.kind is ConditionKind.AND
    assert {c.kind for c in condition.operands} == {ConditionKind.IS_YOUR_TURN, ConditionKind.IS_MAIN_PHASE}


@pytest.mark.parametrize("name", ["Flicker", "Ephemerate", "Worldgorger Dragon"])
def test_under_its_owners_control_is_kept(card_db, name):
    """"Return it to the battlefield under its owner's control" was consumed as
    the default, but the engines return a permanent under the resolving
    ability's controller unless told otherwise: a blinked opponent's creature
    came back to the caster."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup(name)).faces[0]
    returns = [n for a in face.abilities for e in a.effects for n in e.walk() if n.kind is EffectKind.PUT_ONTO_BATTLEFIELD]
    assert returns and all(n.under_owners_control for n in returns)


@pytest.mark.parametrize("name", ["Wolfir Silverheart", "Silverblade Paladin"])
def test_soulbond_pair_body_is_the_pair(card_db, name):
    """"As long as this creature is paired with another creature, both
    creatures / each of those creatures ..." (CR 702.95b): IS_PAIRED, and the
    body applies to the pair, not to remembered objects."""
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.query import ConditionKind

    face = parse_card(card_db.lookup(name)).faces[0]
    ability = face.abilities[1]
    assert ability.static_condition.kind is ConditionKind.IS_PAIRED
    assert all(e.targets.in_pair_with_source for e in ability.effects)


def test_each_of_those_creatures_outside_a_pair_is_not_the_pair():
    found = parse_object_filter(Stream.of("each of those creatures"))
    assert not (found and found.in_pair_with_source)


def test_as_long_as_monstrous_and_enchanted_permanent_is_a_creature(card_db):
    from mtgfish.parser.compile import parse_card

    lion = parse_card(card_db.lookup("Fleecemane Lion")).faces[0].abilities[-1]
    assert lion.static_condition.filter.has_counter == "monstrous"
    paint = parse_card(card_db.lookup("Akki War Paint")).faces[0].abilities[1]
    assert CardType.CREATURE in paint.static_condition.filter.types_all


def test_if_this_is_a_type_then_it_is_this(card_db):
    """"If this creature is a Spirit, it becomes ...": "it" is the object the
    "if" named, this creature, not whatever the resolution remembers."""
    from mtgfish.parser.compile import parse_card, working

    ability = parse_card(card_db.lookup("Figure of Destiny")).faces[0].abilities[1]
    assert ability.cost is not None and working(ability)
    (guarded,) = ability.effects
    assert guarded.kind is EffectKind.CONDITIONAL
    changes = [n for n in guarded.walk() if n.targets is not None]
    assert changes and all(n.targets.source_only and not n.targets.remembered for n in changes)


@pytest.mark.parametrize(
    "text, kind",
    [
        ("you may have this creature deal 1 damage to target player or planeswalker", EffectKind.DAMAGE),
        ("you may have it fight target creature you don't control", EffectKind.FIGHT),
        ("you may have that player lose 1 life", EffectKind.LOSE_LIFE),
        ("you may have target creature get +2/+0 until end of turn", EffectKind.MODIFY_PT),
    ],
)
def test_you_may_have_is_an_option_over_the_plain_sentence(text, kind):
    """"You may have X <verb>" (CR 608.2d): the controller chooses; the effect
    is the sentence with the bare verb."""
    stream = Stream.of(text)
    found = parse_effects(stream)
    assert stream.done and len(found) == 1
    assert found[0].kind is EffectKind.OPTIONAL and found[0].children[0].kind is kind


def test_you_may_have_this_enter_as_a_copy_is_still_the_copy():
    stream = Stream.of("you may have this creature enter as a copy of any creature on the battlefield")
    found = parse_effects(stream)
    assert stream.done and len(found) == 1
    assert any(n.kind is EffectKind.COPY_PERMANENT for n in found[0].walk())


def test_spell_subtypes_are_known(card_db):
    """Arcane, Lesson, Adventure: the instant/sorcery subtypes (CR 205.3k)
    were dropped from the registry, so "a Spirit or Arcane spell" failed."""
    found = parse_object_filter(Stream.of("a Spirit or Arcane spell"))
    assert set(found.subtypes_any) == {"Spirit", "Arcane"}
    assert parse_object_filter(Stream.of("a Lesson card")).subtypes_all == ("Lesson",)


def test_historic_is_artifact_legendary_or_saga(card_db):
    """Historic: artifact, legendary or Saga (the glossary)."""
    found = parse_object_filter(Stream.of("a historic spell"))
    assert len(found.any_of) == 3


def test_combat_on_your_turn_trigger_is_whole(card_db):
    """"At the beginning of combat on your turn, <unread body>" is a plain
    outline, not an approximate trigger: the owner is already read."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Alacrian Armory")).faces[0]
    rules = [n.rule for a in face.abilities for e in a.effects for n in e.walk() if n.kind is EffectKind.DUMMY]
    assert rules and "approximate-trigger" not in rules


def test_you_control_a_and_b_is_one_of_each(card_db):
    from mtgfish.parser.clauses import parse_condition_text
    from mtgfish.rules.kernel.query import ConditionKind

    stream = Stream.of("you control an Urza's Mine and an Urza's Power-Plant")
    condition = parse_condition_text(stream)
    assert stream.done and condition.kind is ConditionKind.AND
    assert [c.kind for c in condition.operands] == [ConditionKind.CONTROLS_MATCHING] * 2


@pytest.mark.parametrize("name", ["Gemstone Caverns", "River of Tears", "Entish Restoration"])
def test_if_then_instead_reads_with_its_otherwise(card_db, name):
    """"If X, instead <effect>" and "If you played a land this turn, add {B}
    instead": the earlier effect is the otherwise branch."""
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup(name)).faces[0]
    ability = next(a for a in face.abilities if "instead" in a.text)
    assert not _unread(ability)
    assert any(n.kind is EffectKind.CONDITIONAL and n.otherwise for e in ability.effects for n in e.walk())


@pytest.mark.parametrize(
    "text, tapped",
    [
        ("target artifact, enchantment, or tapped creature", [None, None, True]),
        ("target enchantment, tapped artifact, or tapped creature", [None, True, True]),
    ],
)
def test_each_list_item_keeps_its_own_qualifier(card_db, text, tapped):
    """Banishing Slash, Nahiri: "tapped" belongs to its own item."""
    found = parse_object_filter(Stream.of(text))
    assert [alt.tapped for alt in found.any_of] == tapped


def test_you_become_the_monarch():
    stream = Stream.of("you become the monarch")
    found = parse_effects(stream)
    assert stream.done and found[0].kind is EffectKind.BECOME_MONARCH


def test_an_emblem_is_a_named_placeholder_with_its_abilities(card_db):
    """CR 114: no emblem effect kind yet; ``create-emblem`` carries the
    emblem's abilities, read in full."""
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Elspeth, Sun's Champion")).faces[0]
    ability = next(a for a in face.abilities if "emblem" in a.text)
    dummy = next(n for e in ability.effects for n in e.walk() if n.kind is EffectKind.DUMMY)
    assert dummy.rule == "create-emblem" and len(dummy.granted_abilities) == 1
    assert not _unread(dummy.granted_abilities[0])


def test_as_long_as_you_control_your_commander(card_db):
    from mtgfish.parser.clauses import parse_condition_text
    from mtgfish.rules.kernel.query import ConditionKind

    stream = Stream.of("you control your commander")
    condition = parse_condition_text(stream)
    assert stream.done and condition.kind is ConditionKind.CONTROLS_MATCHING
    assert condition.filter.is_commander


def test_this_is_attached_to_a_creature_but_not_another_objects_host(card_db):
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_card

    flail = parse_card(card_db.lookup("Conqueror's Flail")).faces[0]
    assert not _unread(next(a for a in flail.abilities if "attached to" in a.text))
    hex_ = parse_card(card_db.lookup("Artificer's Hex")).faces[0]
    assert _unread(next(a for a in hex_.abilities if "attached to" in a.text))


def test_a_pile_cast_from_and_an_emblem_after_it(card_db):
    """Chandra, Dressed to Kill's -7: the red spells are among the five
    cards exiled, for this turn, and the emblem is its own instruction."""
    from mtgfish.parser.compile import parse_card, working
    from mtgfish.rules.kernel.enums import Color

    face = parse_card(card_db.lookup("Chandra, Dressed to Kill")).faces[0]
    ability = next(a for a in face.abilities if a.text.startswith("-7"))
    assert working(ability)
    exile, permission, emblem = ability.effects
    assert (exile.kind, exile.targets.from_top) == (EffectKind.EXILE, 5)
    assert permission.kind is EffectKind.PERMISSION and permission.targets.remembered
    assert permission.restrictions[0].subject.colors_any == Color.RED
    assert emblem.rule == "create-emblem"


@pytest.mark.parametrize("noun", ["enchantment", "artifact", "creature", ""])
def test_exile_until_this_type_leaves(noun):
    text = f"exile target creature until this {noun} leaves the battlefield".replace("  ", " ")
    stream = Stream.of(text)
    found = parse_effects(stream)
    assert stream.done and found[0].kind is EffectKind.EXILE


def test_cant_be_blocked_by_a_filter_is_the_counterpart(card_db):
    """Questing Beast (CR 509.1b): the blockers it can't be blocked by."""
    stream = Stream.of("this can't be blocked by creatures with power 2 or less")
    restriction = parse_effects(stream)[0].restrictions[0]
    assert stream.done and restriction.counterpart.power is not None


def test_cant_block_or_be_blocked_by_covers_both_acts(card_db):
    """Sneaky Homunculus: not "can't block" at all."""
    stream = Stream.of("this creature can't block or be blocked by creatures with power 2 or greater")
    restrictions = parse_effects(stream)[0].restrictions
    assert all(r.counterpart is not None for r in restrictions)


def test_cant_be_blocked_by_more_than_one_is_not_a_filter():
    from mtgfish.rules.cr500_turn_structure.restrictions import Act

    stream = Stream.of("this can't be blocked by more than one creature")
    (effect,) = parse_effects(stream)
    (restriction,) = effect.restrictions
    assert stream.done
    assert restriction.act is Act.BE_BLOCKED_BY_MORE_THAN_ONE
    assert restriction.counterpart is None


def test_static_it_refusal_keeps_an_outline_and_stays_unread(card_db):
    """Liesa: "it" names nothing in a static ability; the ability stays
    unread but keeps its outline with ``unread-static-it``."""
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Liesa, Forgotten Archangel")).faces[0]
    ability = next(a for a in face.abilities if "would" in a.text)
    assert not ability.unparsed
    # Liesa's wording is now the registered family kind (families/
    # c_replacement_costs.py), which a refused static takes in preference to
    # the anonymous ``unread-static-it``.
    assert ability.effects[0].rule == "would-die-instead"


@pytest.mark.parametrize(
    "text, zone",
    [
        ("target player searches their library for a card, then shuffles and puts that card on top", "LIBRARY"),
        ("each player searches their library for a basic land card, puts it onto the battlefield, then shuffles", "BATTLEFIELD"),
    ],
)
def test_another_player_searching_reads_its_steps(card_db, text, zone):
    """Varragoth, Field of Ruin: the search steps in the third person."""
    stream = Stream.of(text)
    found = parse_effects(stream)
    assert stream.done and len(found) == 1
    assert found[0].kind is EffectKind.SEARCH_LIBRARY and found[0].zone.name == zone


def test_target_player_searches_is_targeted(card_db):
    stream = Stream.of("target player searches their library for a basic land card, puts it onto the battlefield tapped, then shuffles")
    found = parse_effects(stream)
    assert stream.done and found[0].is_targeted


def test_take_an_extra_turn_after_this_one():
    stream = Stream.of("take an extra turn after this one")
    found = parse_effects(stream)
    assert stream.done and found[0].kind is EffectKind.EXTRA_TURN


@pytest.mark.parametrize(
    "name, rule",
    [
        ("Tears of Rage", "cast-only-during-declare-attackers"),
        ("Daretti, Scrap Savant", "can-be-your-commander"),
    ],
)
def test_whole_ability_kinds_are_registered(card_db, name, rule):
    from mtgfish.parser.compile import parse_card

    rules = {n.rule for f in parse_card(card_db.lookup(name)).faces for a in f.abilities for e in a.effects for n in e.walk()}
    assert rule in rules


def test_a_refused_static_takes_a_registered_whole_kind(card_db):
    """Luminous Phantom: the grammar read the replacement, the "it" check
    refused it, and the registered kind is used instead."""
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_face

    face = parse_face(card_db.lookup("Lunarch Veteran // Luminous Phantom"), 1)
    ability = next(a for a in face.abilities if "from anywhere" in a.text)
    assert not _unread(ability) and ability.effects[0].rule == "self-exile-instead-of-graveyard"


def test_attacking_or_blocking_is_either(card_db):
    found = parse_object_filter(Stream.of("target attacking or blocking creature"))
    assert [(a.attacking, a.blocking) for a in found.any_of] == [(True, None), (None, True)]
    assert found.types_all & CardType.CREATURE
    assert parse_object_filter(Stream.of("a Saga or enchantment creature")) is None


@pytest.mark.parametrize("name", ["Frost Breath", "Rhonas's Last Stand"])
def test_next_untap_step_is_a_named_kind_never_the_permanent_lock(card_db, name):
    from mtgfish.parser.compile import parse_card
    from mtgfish.parser.dummies import flags_of

    face = parse_card(card_db.lookup(name)).faces[0]
    nodes = [n for a in face.abilities for e in a.effects for n in e.walk()]
    assert any(n.rule == "doesnt-untap-next-untap-step" for n in nodes)
    assert not any(n.kind is EffectKind.RESTRICTION for n in nodes)
    assert flags_of("doesnt-untap-next-untap-step") == frozenset()


def test_at_end_of_combat_is_a_delayed_trigger_on_that_step():
    from mtgfish.rules.kernel.enums import Step

    stream = Stream.of("sacrifice it at end of combat")
    found = parse_effects(stream)
    assert stream.done and found[0].kind is EffectKind.DELAYED_TRIGGER
    assert found[0].trigger.steps == frozenset({Step.END_OF_COMBAT})


@pytest.mark.parametrize("name", ["Silent Assassin"])
def test_end_of_combat_with_a_target_or_nothing_remembered_is_a_placeholder(card_db, name):
    """Silent Assassin's target is chosen on activation. (Clockwork Dragon's
    "it" is now the source: test_end_of_combat_it_is_the_source.)"""
    from mtgfish.parser.compile import parse_card, working

    face = parse_card(card_db.lookup(name)).faces[0]
    assert not working(next(a for a in face.abilities if "end of combat" in a.text))


@pytest.mark.parametrize(
    "text, kind",
    [
        ("{1}: This land becomes a 2/2 creature with all creature types until end of turn. It's still a land.", "becomes-creature-until-end-of-turn"),
        ("Cast this spell only during combat on your turn.", "cast-only-restriction"),
        ("Cast this spell only during the declare attackers step.", "cast-only-during-declare-attackers"),
        ("A deck can have any number of cards named Rat Colony.", "deck-construction-only"),
        ("As this enters, choose a color.", "as-enters-choose"),
        ("Exchange control of two target permanents that share a card type.", "exchange-control"),
        ("All creatures able to block this creature do so.", "lure"),
        ("Empower Jace 2.", "empower"),
    ],
)
def test_family_kinds_match(text, kind):
    from mtgfish.parser import dummies

    assert dummies.whole(text).name == kind


def test_animation_kind_is_not_a_copy():
    from mtgfish.parser import dummies

    found = dummies.whole("This creature becomes a copy of target creature until end of turn.")
    assert found is None or found.name != "becomes-creature-until-end-of-turn"


def test_kicked_it_enters_with_counters(card_db):
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Gnarlid Colony")).faces[0]
    ability = next(a for a in face.abilities if "enters with" in a.text)
    assert not _unread(ability)
    assert any(n.kind is EffectKind.ADD_COUNTERS for e in ability.effects for n in e.walk())


def test_you_control_enchanted_is_the_gain_control_static(card_db):
    """F84: Control Magic is read, not a placeholder (CR 613.1b)."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Control Magic")).faces[0]
    ability = next(a for a in face.abilities if "control enchanted" in a.text)
    assert ability.effects[0].kind is EffectKind.GAIN_CONTROL
    assert ability.effects[0].targets.has_attached.source_only


@pytest.mark.parametrize("text", ["This enchantment becomes a 7/7 Beast creature in addition to its other types."])
def test_a_permanent_animation_is_not_the_until_end_of_turn_kind(text):
    """F83."""
    from mtgfish.parser import dummies

    found = dummies.whole(text)
    assert found is None or found.name != "becomes-creature-until-end-of-turn"


@pytest.mark.parametrize("text, extra", [("choose a card name", ()), ("choose a nonland card name", ("nonland",)), ("choose a basic land type", ("basic",))])
def test_choose_a_name_or_basic_land_type(text, extra):
    stream = Stream.of(text)
    found = parse_effects(stream)
    assert stream.done and found[0].kind is EffectKind.CHOOSE_QUALITY
    assert found[0].keywords[1:] == extra


def test_hand_attack_is_the_named_kind_with_its_filter(card_db):
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Inquisition of Kozilek")).faces[0]
    node = next(n for a in face.abilities for e in a.effects for n in e.walk() if n.kind is EffectKind.DUMMY)
    assert node.rule == "choose-discard-from-hand" and node.targets.mana_value is not None


@pytest.mark.parametrize("text, kind", [
    ("target activated or triggered ability", ""),
    ("target activated ability", "activated"),
    ("target triggered ability you control", "triggered"),
])
def test_the_filter_holds_the_kind_of_ability(card_db, text, kind):
    """Stifle takes either; Squelch's "counter target activated ability" must
    not counter a triggered one (audit note, 12 Dec; the kind is kept now)."""
    stream = Stream.of(text)
    found = parse_object_filter(stream)
    assert found is not None and stream.done and found.is_ability
    assert found.ability_kind == kind


@pytest.mark.parametrize("name", ["Energy Storm", "Choke", "Back to Basics", "Meekstone"])
def test_group_untap_lock_is_the_untap_restriction(card_db, name):
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.cr500_turn_structure.restrictions import Act

    face = parse_card(card_db.lookup(name)).faces[0]
    ability = next(a for a in face.abilities if "untap" in a.text)
    acts = [r.act for e in ability.effects for n in e.walk() for r in (n.restrictions or ())]
    assert acts == [Act.UNTAP_DURING_UNTAP_STEP]


def test_shuffle_your_graveyard_into_your_library():
    stream = Stream.of("shuffle your graveyard into your library")
    found = parse_effects(stream)
    assert stream.done and found[0].kind is EffectKind.MOVE_ZONE and "shuffle" in found[0].keywords
    stream = Stream.of("target player shuffles their graveyard into their library")
    found = parse_effects(stream)
    # The player named shuffles theirs (CR 701.24): `playersWhoseZoneIsShuffledIn`.
    assert stream.done and found[0].kind is EffectKind.MOVE_ZONE and found[0].is_targeted
    assert found[0].players.scope is PlayerScope.TARGET_PLAYER


@pytest.mark.parametrize("name", ["Phyrexian Purge", "Scapegoat"])
def test_any_number_of_target_is_targeted(card_db, name):
    """F90 (CR 115.1): "any number of target creatures" is a target."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup(name)).faces[0]
    nodes = [n for a in face.abilities for e in a.effects for n in e.walk() if n.targets is not None and n.targets.up_to]
    assert nodes and all(n.is_targeted for n in nodes)


def test_double_the_power_is_plus_x_plus_zero(card_db):
    """F89 (CR 701.10b)."""
    from mtgfish.parser.compile import parse_card

    effect = parse_card(card_db.lookup("Unleash Fury")).faces[0].abilities[0].effects[0]
    assert effect.kind is EffectKind.MODIFY_PT and effect.amount2.kind is ValueKind.CONSTANT and effect.amount2.constant == 0


@pytest.mark.parametrize("name", ["Sword of War and Peace", "Black Vise"])
def test_cards_in_their_hand_is_that_players_hand(card_db, name):
    """F88: the count's owner is the player the sentence is about."""
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.enums import Zone
    from mtgfish.rules.kernel.query import ControllerRelation

    face = parse_card(card_db.lookup(name)).faces[0]
    ability = next(a for a in face.abilities if "their hand" in a.text)

    def filters(value):
        if value is None:
            return []
        own = [value.filter] if value.filter is not None else []
        return own + [f for op in value.operands for f in filters(op)]

    found = [f for e in ability.effects for n in e.walk() for f in filters(n.amount) if f.zones == frozenset({Zone.HAND})]
    assert any(f.owner is ControllerRelation.SPECIFIC for f in found)
    assert not any(f.owner is ControllerRelation.ANY for f in found)


@pytest.mark.parametrize("name", ["Turn to Frog", "Frogify", "Kenrith's Transformation"])
def test_becomes_a_type_replaces_types(card_db, name):
    """F85 (CR 205.1a)."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup(name)).faces[0]
    adds = [n for a in face.abilities for e in a.effects for n in e.walk() if n.kind is EffectKind.ADD_TYPE]
    assert adds and all(n.rule == "replaces-types" for n in adds)


@pytest.mark.parametrize("name, event", [("Abyssal Nightstalker", "ATTACKS_UNBLOCKED"), ("Alacrian Jaguar", "ATTACKS"), ("Agent 13, Sharon Carter", "ATTACKS")])
def test_attack_trigger_tails_read_whole(card_db, name, event):
    """CR 509.1h (attacks and isn't blocked), 702.171c (while saddled), 506.5
    (attacks alone): read as the event plus its condition, not approximate."""
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.events import EventKind

    face = parse_card(card_db.lookup(name)).faces[0]
    ability = next(a for a in face.abilities if a.trigger is not None and a.text.startswith("Whenever"))
    assert not _unread(ability)
    assert ability.trigger.event_kinds == frozenset({getattr(EventKind, event)})


@pytest.mark.parametrize("name", ["Twisted Image", "Aquamoeba"])
def test_switch_power_and_toughness(card_db, name):
    """F94 (CR 613.4d)."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup(name)).faces[0]
    assert any(n.kind is EffectKind.SWITCH_PT for a in face.abilities for e in a.effects for n in e.walk())


def test_double_its_power_possessive(card_db):
    """F94: "double its power" is +X/+0."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Two-Handed Axe // Sweeping Cleave")).faces[0]
    pumps = [n for a in face.abilities for e in a.effects for n in e.walk() if n.kind is EffectKind.MODIFY_PT]
    assert pumps and pumps[0].amount.kind is ValueKind.POWER and pumps[0].amount2.constant == 0


def test_exchange_control_of_two_targets(card_db):
    from mtgfish.parser.compile import parse_card

    effect = parse_card(card_db.lookup("Switcheroo")).faces[0].abilities[0].effects[0]
    assert effect.kind is EffectKind.EXCHANGE_CONTROL and effect.is_targeted and effect.targets.count.constant == 2


@pytest.mark.parametrize("name, word", [("Psychic Frog", "PLANESWALKER"), ("Archpriest of Shadows", "BATTLE")])
def test_combat_damage_to_a_player_or_permanent(card_db, name, word):
    """CR 510.2: "deals combat damage to a player or planeswalker / battle" is
    one event matched by either half, read whole rather than approximate."""
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup(name)).faces[0]
    ability = next(a for a in face.abilities if a.trigger is not None)
    assert not _unread(ability)
    to_player, to_permanent = ability.trigger.alternatives
    assert to_player.to_player and to_player.subject is None
    assert not to_permanent.to_player and to_permanent.subject.types_all == getattr(CardType, word)


def test_batched_combat_damage_to_a_player_or_battle_is_not_read(card_db):
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Zurgo and Ojutai")).faces[0]
    ability = next(a for a in face.abilities if a.text.startswith("Whenever one or more Dragons"))
    assert _unread(ability)


@pytest.mark.parametrize("name", ["Vanguard Seraph", "Vengeful Warchief"])
def test_life_for_the_first_time_each_turn(card_db, name):
    """CR 603.2: the first life gain / loss event of the turn for that player."""
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_card

    ability = next(a for a in parse_card(card_db.lookup(name)).faces[0].abilities if a.trigger is not None)
    assert not _unread(ability) and ability.trigger.ordinal == 1


def test_a_spell_you_dont_own(card_db):
    """CR 108.3: "a spell you don't own" is owned by another player."""
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.query import ControllerRelation

    ability = next(a for a in parse_card(card_db.lookup("Tasha, the Witch Queen")).faces[0].abilities if "don't own" in a.text)
    assert ability.trigger.subject.owner is ControllerRelation.OPPONENT


@pytest.mark.parametrize("name", ["Evil Eye of Urborg", "Quagmire Lamprey"])
def test_becomes_blocked_by_a_creature_names_the_blocker(card_db, name):
    """CR 509.3d: once per blocker; "that creature" is the blocker, the
    BECOMES_BLOCKED_BY event's source."""
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.events import EventKind

    ability = next(a for a in parse_card(card_db.lookup(name)).faces[0].abilities if a.trigger is not None)
    assert not _unread(ability)
    assert ability.trigger.event_kinds == frozenset({EventKind.BECOMES_BLOCKED_BY})
    assert ability.effects[0].targets.trigger_source


def test_blocked_by_that_creatures_controller(card_db):
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.query import PlayerScope

    ability = next(a for a in parse_card(card_db.lookup("Vicious Battlerager")).faces[0].abilities if "blocked by" in a.text)
    assert ability.effects[0].players.scope is PlayerScope.TRIGGER_SOURCE_CONTROLLER


@pytest.mark.parametrize("name", ["Acolyte of the Inferno"])
def test_blocked_by_falls_back_when_the_body_cant_name_the_blocker(card_db, name):
    """"It deals 2 damage to that creature" names the attacker with "it": it
    stays as it was. (A delayed trigger carries the blocker since list B
    group 6: Tolarian Entrancer, tests/parser/test_trigger_conditions_b.py.)"""
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.events import EventKind

    ability = next(a for a in parse_card(card_db.lookup(name)).faces[0].abilities if a.trigger is not None)
    assert EventKind.BECOMES_BLOCKED_BY not in ability.trigger.event_kinds


@pytest.mark.parametrize("name, kind", [("Polukranos, World Eater", "MONSTROSITY"), ("Rockalanche", "ADD_COUNTERS")])
def test_keyword_action_with_x(card_db, name, kind):
    """CR 107.3, 107.3b: "Monstrosity X" with X paid, "earthbend X, where X
    is ..." with X defined after."""
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_card

    ability = next(a for a in parse_card(card_db.lookup(name)).faces[0].abilities if "X" in a.text)
    assert not _unread(ability)
    node = next(n for e in ability.effects for n in e.walk() if n.kind.name == kind)
    assert not node.amount.is_constant


@pytest.mark.parametrize("name, kind", [("Flame of Anor", "AS_IT_WAS_CAST"), ("Molten Collapse", "EVENT_THIS_TURN")])
def test_mode_upgrade_on_a_single_condition(card_db, name, kind):
    """CR 700.2: "Choose one. If <condition>, you may choose two/both instead."
    The printed one stays the floor."""
    from mtgfish.parser.compile import parse_card

    mode = next(e for a in parse_card(card_db.lookup(name)).faces[0].abilities for e in a.effects if e.kind is EffectKind.CHOOSE_MODE)
    condition, budget, up_to, at_least = mode.modes_instead
    assert condition.kind.name == kind and budget == 2 and up_to and at_least == 1


def test_mode_upgrade_on_a_compound_condition_asks_both(card_db):
    """"You control an artifact and an enchantment": one of each, not either one."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Soul Transfer")).faces[0]
    (mode,) = [e for a in face.abilities for e in a.effects if e.kind is EffectKind.CHOOSE_MODE]
    (both,) = mode.modes_instead[0].operands
    assert both.kind.name == "AND" and [c.filter.types_all.name for c in both.operands] == ["ARTIFACT", "ENCHANTMENT"]


def test_exactly_n_life_and_descended_conditions():
    from mtgfish.parser.clauses import parse_condition_text

    life = parse_condition_text(Stream.of("you have exactly 13 life,"))
    assert life.kind.name == "LIFE" and life.constraint.comparison.name == "EQ"
    descended = parse_condition_text(Stream.of("you descended this turn,"))
    assert descended.kind.name == "EVENT_THIS_TURN"


@pytest.mark.parametrize("name", ["Runaway Carriage", "Clockwork Dragon"])
def test_end_of_combat_it_is_the_source(card_db, name):
    """CR 603.7e: "When this creature attacks or blocks, sacrifice it at end
    of combat": "it" is the delayed trigger's source, the creature."""
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_card

    ability = next(a for a in parse_card(card_db.lookup(name)).faces[0].abilities if "end of combat" in a.text)
    assert not _unread(ability)
    inner = ability.effects[0].children[0]
    assert inner.targets.source_only and not inner.targets.remembered


@pytest.mark.parametrize("name, kind", [("Wavebreak Hippocamp", "NOT"), ("Mongrel Pack", "AND")])
def test_trigger_during_tail_is_an_intervening_if(card_db, name, kind):
    """CR 603.4, 500.2: "during each opponent's turn", "during combat"."""
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_card

    ability = next(a for a in parse_card(card_db.lookup(name)).faces[0].abilities if a.trigger is not None and "during" in a.text)
    assert not _unread(ability) and ability.trigger.intervening_if.kind.name == kind


def test_enters_from_a_graveyard(card_db):
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.enums import Zone

    ability = next(a for a in parse_card(card_db.lookup("Oscorp Industries")).faces[0].abilities if "from a graveyard" in a.text)
    assert ability.trigger.from_zones == frozenset({Zone.GRAVEYARD})


@pytest.mark.parametrize("name", ["Ash Zealot", "Burning Vengeance"])
def test_cast_from_a_zone_is_not_read_as_a_spell_in_that_zone(card_db, name):
    """CR 601.2a: the cast spell is on the stack; "from your graveyard" is
    where it was cast from, which a filter asks with ``cast_from``."""
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.enums import Zone

    ability = next(a for a in parse_card(card_db.lookup(name)).faces[0].abilities if "cast" in a.text and "from" in a.text)
    assert _unread(ability) or (
        ability.trigger.subject.zones == frozenset({Zone.STACK})
        and ability.trigger.subject.cast_from == frozenset({Zone.GRAVEYARD})
    )


def test_keyword_or_is_any_of():
    from mtgfish.parser.nouns import parse_object_filter

    spec = parse_object_filter(Stream.of("creature with flying or reach."))
    assert not spec.has_keyword and [a.has_keyword for a in spec.any_of] == [("flying",), ("reach",)]
    spec = parse_object_filter(Stream.of("creature without flying or reach."))
    assert spec.lacks_keyword == ("flying", "reach")


def test_combat_on_each_opponents_turn_and_in_a_turn(card_db):
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.query import PlayerScope

    ability = next(a for a in parse_card(card_db.lookup("Sentinel of the Eternal Watch")).faces[0].abilities if a.trigger is not None)
    assert ability.trigger.players.scope is PlayerScope.EACH_OPPONENT
    ability = next(a for a in parse_card(card_db.lookup("Sneaky Snacker")).faces[0].abilities if a.trigger is not None)
    assert ability.trigger.ordinal == 3


def test_becomes_blocked_by_a_kind_of_creature(card_db):
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.enums import Color

    ability = next(a for a in parse_card(card_db.lookup("Phyrexian Slayer")).faces[0].abilities if a.trigger is not None)
    assert ability.trigger.source.colors_any == Color.WHITE or ability.trigger.source.colors_all == Color.WHITE


@pytest.mark.parametrize("name", ["Citadel Siege", "Frontier Siege"])
def test_anchor_word_abilities_are_gated(card_db, name):
    """CR 607.2m: "• Khans - ..." exists only if Khans was chosen: each such
    ability is one the permanent has while that word is the one chosen."""
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.query import ConditionKind

    anchored = [a for a in parse_card(card_db.lookup(name)).faces[0].abilities if a.text.startswith("•")]
    assert len(anchored) == 2
    words = [a.text[2:].split(" - ")[0] for a in anchored]
    assert [a.static_condition.kind for a in anchored] == [ConditionKind.WORD_WAS_CHOSEN] * 2
    assert [a.static_condition.counter_type for a in anchored] == words
    assert words[0] != words[1]


@pytest.mark.parametrize("name", ["Shrine of Piercing Vision", "MACH-1, Swooping Scoundrel"])
def test_when_and_whenever_is_two_alternatives(card_db, name):
    """CR 603.2: "At the beginning of your upkeep and whenever you cast a
    blue spell": either event triggers the one ability."""
    from mtgfish.ir.codec import _unread
    from mtgfish.parser.compile import parse_card

    ability = next(a for a in parse_card(card_db.lookup(name)).faces[0].abilities if a.trigger is not None and " and " in a.text.split(",")[0])
    assert not _unread(ability) and len(ability.trigger.alternatives) == 2


@pytest.mark.parametrize("name, kind", [("Fight or Flight", "piles-choose-attackers"), ("Bogardan Hellkite", "divided-damage")])
def test_a_known_body_keeps_its_trigger(card_db, name, kind):
    """A trigger that reads whole, with a body in a known shape the engine
    can't do yet: that kind for the body, the trigger kept."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup(name)).faces[0]
    ability = next(a for a in face.abilities if a.trigger is not None and a.effects and a.effects[0].rule == kind)
    assert ability.trigger.event_kinds and not face.failures


def test_a_built_kind_is_not_put_in_a_new_context(card_db):
    """A kind the engine already builds stays unread in a trigger's body:
    its builder was written for the line alone."""
    from mtgfish.parser import dummies
    from mtgfish.parser.compile import _named_body
    from mtgfish.rules.cr600_spells_and_abilities.abilities import Ability, AbilityKind, TriggerCondition
    from mtgfish.rules.cr600_spells_and_abilities.effects import Effect
    from mtgfish.rules.kernel.events import EventKind

    built = next(iter(sorted(k for k in dummies.ENGINE_IMPLEMENTED if any(d.name == k and d.whole for d in dummies.DUMMIES))))
    assert built  # a built kind with patterns exists
    body = Effect(EffectKind.DUMMY, rule="unread-triggered-x", text="draw a card .")
    ability = Ability(AbilityKind.TRIGGERED, effects=(body,), trigger=TriggerCondition(event_kinds=frozenset({EventKind.UPKEEP})))
    assert _named_body(ability) is None  # "draw a card" is no kind at all

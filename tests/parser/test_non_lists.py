"""A comma and one more "non-" word narrow the same noun ("nonartifact,
nonblack creature", Shriekmaw); a list with "or" is alternatives. And two
keywords whose "a creature" and "defending player" were read too widely."""

import pytest

from mtgfish.parser.nouns import parse_object_filter
from mtgfish.parser.tokens import Stream
from mtgfish.rules.kernel.enums import CardType, Color
from mtgfish.rules.kernel.query import PlayerScope


def _whole(text):
    stream = Stream.of(text)
    spec = parse_object_filter(stream)
    return spec if spec is not None and stream.done else None


@pytest.mark.parametrize(
    "text, types, colours, subtypes",
    [
        ("nonartifact, nonblack creature", CardType.ARTIFACT, Color.BLACK, ()),
        ("nonwhite, nonblack creature", CardType.NONE, Color.WHITE | Color.BLACK, ()),
        ("noncreature, nonland permanent", CardType.CREATURE | CardType.LAND, Color.NONE, ()),
        ("non-Vampire, non-Werewolf, non-Zombie creature", CardType.NONE, Color.NONE, ("Vampire", "Werewolf", "Zombie")),
        ("non-Saga, nonland permanent", CardType.LAND, Color.NONE, ("Saga",)),
    ],
)
def test_each_one_narrows_the_same_noun(card_db, text, types, colours, subtypes):
    spec = _whole(text)
    assert spec is not None
    assert (spec.types_none, spec.colors_none, spec.subtypes_none) == (types, colours, subtypes)


def test_a_nonland_nontoken_permanent_is_no_token():
    spec = _whole("nonland, nontoken permanent")
    assert spec.types_none == CardType.LAND and spec.is_token is False


def test_the_comma_that_ends_the_noun_phrase_stays():
    stream = Stream.of("nonland permanents, nonland cards in your hand")
    parse_object_filter(stream)
    assert stream.peek().text == ","


def test_blighting_chooses_and_does_not_target():
    from mtgfish.rules.cr700_additional_rules.cr701_keyword_actions import ActionInstance, _blight

    (effect,) = _blight(ActionInstance("Blight", amount=1))
    assert not effect.is_targeted and effect.targets.count.constant == 1


def test_afflict_names_the_defending_player():
    from mtgfish.rules.cr700_additional_rules.cr702_keyword_impl import _afflict
    from mtgfish.rules.cr700_additional_rules.cr702_keyword_impl import KeywordInstance

    (ability,) = _afflict(KeywordInstance("Afflict", amount=3))
    assert ability.effects[0].players.scope is PlayerScope.DEFENDING_PLAYER


@pytest.mark.parametrize(
    "text, acts",
    [
        ("Creatures your opponents control with hexproof can be the targets of spells and abilities you control as though they didn't have hexproof.", ["TARGET_DESPITE_HEXPROOF"]),
        ("Your opponents and permanents your opponents control with hexproof can be the targets of spells and abilities you control as though they didn't have hexproof.", ["TARGET_DESPITE_HEXPROOF", "TARGET_PLAYER_DESPITE_HEXPROOF"]),
        ("Creatures your opponents control can be the targets of spells and abilities as though they didn't have hexproof. Ward abilities of those creatures don't trigger.", ["TARGET_DESPITE_HEXPROOF", "WARD_TRIGGERS"]),
    ],
)
def test_as_though_they_had_no_hexproof(text, acts):
    """CR 609.4, 702.11e: Glaring Spotlight, Kaya, Nowhere to Run."""
    from mtgfish.parser.compile import ParsedFace, _parse_line, split_abilities

    (line,) = split_abilities(text, is_permanent=True)
    (ability,) = _parse_line(line, ParsedFace(), is_permanent=True)
    found = [r for top in ability.effects for e in top.walk() for r in e.restrictions]
    assert [r.act.name for r in found] == acts
    assert all("Hexproof" not in (r.subject.has_keyword if r.subject else ()) for r in found)


def test_a_token_or_a_land_is_either():
    """West Wind Avatar: not a land token."""
    spec = _whole("a token or a land")
    assert spec.is_token is None and spec.types_all == CardType.NONE and spec.count.constant == 1
    assert [(s.is_token, s.types_all) for s in spec.any_of] == [(True, CardType.NONE), (None, CardType.LAND)]


def test_choose_one_that_hasnt_been_chosen():
    """Monument to Endurance, Demonic Pact: CR 700.2, 603.3c."""
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind

    from mtgfish.data.db import CardDatabase

    db = CardDatabase()
    for name, when in (("Monument to Endurance", 2), ("Demonic Pact", 1), ("The Vision", 2)):
        nodes = [e for a in parse_card(db.lookup(name)).faces[0].abilities for t in a.effects for e in t.walk()]
        assert [e.modes_unchosen for e in nodes if e.kind is EffectKind.CHOOSE_MODE] == [when], name


@pytest.mark.parametrize(
    "text, kinds",
    [
        ("You lose the game.", ["PLAYER_LOSES"]),
        ("Target player's life total becomes 10.", ["SET_LIFE"]),
        ("Your life total becomes equal to your starting life total.", ["SET_LIFE"]),
        ("You can't lose the game and your opponents can't win the game.", ["LOSE_GAME", "WIN_GAME"]),
        ("Players can't lose the game or win the game this turn.", ["LOSE_GAME", "WIN_GAME"]),
    ],
)
def test_losing_winning_and_life_totals(text, kinds):
    """CR 104.3e, 119.5, 101.2."""
    from mtgfish.parser.clauses import parse_effects

    stream = Stream.of(text)
    nodes = [e for t in parse_effects(stream) for e in t.walk()]
    assert stream.done
    assert ([r.act.name for e in nodes for r in e.restrictions] or [e.kind.name for e in nodes]) == kinds


def _copy_exception(name):
    from mtgfish.data.db import CardDatabase
    from mtgfish.parser.compile import parse_card

    faces = parse_card(CardDatabase().lookup(name)).faces
    return [e.copy_except for f in faces for a in f.abilities for t in a.effects for e in t.walk() if e.copy_except]


@pytest.mark.parametrize(
    "name, fields",
    [
        ("Thespian's Stage", dict(this_ability=True)),
        ("Helm of the Host", dict(nonlegendary=True)),
        ("Quicksilver Gargantuan", dict(power=7, toughness=7)),
        ("Copy Artifact", dict(types=CardType.ENCHANTMENT, in_addition=True)),
        ("The Scarab God", dict(power=4, toughness=4, colors=Color.BLACK, subtypes=("Zombie",), in_addition=False)),
        ("The Cloning of Shredder", dict(nonlegendary=True, subtypes=("Mutant",), in_addition=True)),
        ("Grist, Voracious Larva // Grist, the Plague Swarm", dict(colors=Color.BLACK | Color.GREEN, subtypes=("Insect",))),
    ],
)
def test_copy_exceptions(card_db, name, fields):
    """CR 707.9."""
    (found,) = {repr(e): e for e in _copy_exception(name)}.values()  # each chapter of a Saga says the same
    assert {key: getattr(found, key) for key in fields} == fields


def test_copy_exceptions_with_abilities(card_db):
    (image,) = _copy_exception("Phantasmal Image")
    assert image.subtypes == ("Illusion",) and [a.kind.name for a in image.abilities] == ["TRIGGERED"]
    (kiki,) = _copy_exception("Kiki-Jiki, Mirror Breaker")
    assert [a.keyword.lower() for a in kiki.abilities] == ["haste"]


def test_a_copy_exception_it_cannot_read_is_not_dropped(card_db):
    """Spark Double "enters with an additional counter": unread, not a plain copy."""
    assert not _copy_exception("Spark Double")
    from mtgfish.data.db import CardDatabase
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind

    kinds = [e.kind for a in parse_card(CardDatabase().lookup("Spark Double")).faces[0].abilities for t in a.effects for e in t.walk()]
    assert EffectKind.COPY_PERMANENT not in kinds


@pytest.mark.parametrize("name, costs, most", [("Three Steps Ahead", 3, 3), ("Fire Magic", 3, 1), ("Restoration Magic", 3, 1)])
def test_spree_and_tiered(card_db, name, costs, most):
    """CR 702.172a, 702.183a: each mode's cost; one or more of them, or one."""
    from mtgfish.data.db import CardDatabase
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind

    (ability,) = parse_card(CardDatabase().lookup(name)).faces[0].abilities
    (modal,) = ability.effects
    assert modal.kind is EffectKind.CHOOSE_MODE and len(modal.mode_costs) == len(modal.children) == costs
    assert (modal.amount.constant or 1) == most and modal.modes_up_to == (most > 1)

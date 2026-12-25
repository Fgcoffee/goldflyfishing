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

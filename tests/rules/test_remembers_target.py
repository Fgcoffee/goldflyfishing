"""A cast trigger whose effect names the spell's one target ("put a +1/+1
counter on it", "gain control of that creature"): what the effect's "it"
means is that target, as chosen while the spell was cast (CR 601.2c,
115.1), not the spell; one that has changed zones since is a new object
(CR 400.7). TS: ``spellsTarget`` in stack.ts."""

from __future__ import annotations

import pytest
from harness import ScriptedAbilities, make_board

from mtgfish.parser.tokens import Stream
from mtgfish.parser.triggers import parse_trigger
from mtgfish.rules.cr600_spells_and_abilities.abilities import Ability
from mtgfish.rules.cr600_spells_and_abilities.cr608_stack import _trigger_subject
from mtgfish.rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from mtgfish.rules.kernel.enums import Zone
from mtgfish.rules.kernel.events import Event, EventKind
from mtgfish.rules.kernel.ids import PlayerId, player_target

HEROIC = "Whenever you cast a spell that targets this creature, put a +1/+1 counter on it."
STORM = "Whenever you cast a spell that targets one or more creatures, those creatures gain flying until end of turn."
LOKI = "Whenever you cast a spell that targets only a single creature, gain control of that creature until end of turn."


@pytest.fixture
def board(card_db):
    return make_board(card_db, ScriptedAbilities())


def ability(text: str) -> Ability:
    trigger = parse_trigger(Stream.of(text))
    assert trigger is not None and trigger.remembers_target, text
    return Ability.triggered(trigger, Effect(EffectKind.NOTHING, text=text), text=text)


def cast_at(board, name: str, targets):
    spell = board._place(name, 0, Zone.STACK)
    spell.targets = [list(targets)]
    return spell, Event(EventKind.CAST_SPELL, object_id=spell.id, player=PlayerId(0))


def test_heroic_it_is_the_creature(board):
    hero = board.play("Grizzly Bears", 0)
    _, event = cast_at(board, "Giant Growth", [hero.id])
    assert _trigger_subject(board.game, ability(HEROIC), event, hero.id) == [hero.id]


def test_heroic_creature_moved_is_not_it(board):
    hero = board.play("Grizzly Bears", 0)
    _, event = cast_at(board, "Giant Growth", [hero.id])
    board.game.move_object(hero, Zone.GRAVEYARD)
    assert _trigger_subject(board.game, ability(HEROIC), event, hero.id) == []


def test_targets_only_a_single_creature_is_that_creature(board):
    loki = board.play("Llanowar Elves", 0)
    bears = board.play("Grizzly Bears", 1)
    _, event = cast_at(board, "Giant Growth", [bears.id])
    assert _trigger_subject(board.game, ability(LOKI), event, loki.id) == [bears.id]


def test_a_player_target_is_not_it(board):
    loki = board.play("Llanowar Elves", 0)
    _, event = cast_at(board, "Shock", [player_target(1)])
    assert _trigger_subject(board.game, ability(LOKI), event, loki.id) == []


def test_those_creatures_are_its_creature_targets(board):
    storm = board.play("Llanowar Elves", 0)
    bears = board.play("Grizzly Bears", 0)
    other = board.play("Grizzly Bears", 1)
    _, event = cast_at(board, "Giant Growth", [bears.id, player_target(1), other.id])
    assert _trigger_subject(board.game, ability(STORM), event, storm.id, 0) == [bears.id, other.id]


def test_same_name_in_its_controllers_graveyard(board):
    """CR 201.2a: Pyromancer Ascension's "the same name as a card in your
    graveyard"; the caster's graveyard, not another player's."""
    from mtgfish.rules.kernel.matching import matches
    from mtgfish.rules.kernel.query import ObjectFilter

    spec = ObjectFilter(zones=frozenset({Zone.STACK}), same_name_in_graveyard=True)
    spell, _ = cast_at(board, "Shock", [player_target(1)])
    assert not matches(board.game, spell, spec, source=spell.id, controller=0)
    board._place("Shock", 1, Zone.GRAVEYARD)
    assert not matches(board.game, spell, spec, source=spell.id, controller=0)
    board._place("Shock", 0, Zone.GRAVEYARD)
    assert matches(board.game, spell, spec, source=spell.id, controller=0)


def test_targets_player_is_a_chosen_player_target(board):
    """CR 115.1: "a spell that targets you" - one of its targets is you."""
    from mtgfish.rules.kernel.matching import matches
    from mtgfish.rules.kernel.query import ObjectFilter, PlayerFilter, PlayerScope

    spec = ObjectFilter(zones=frozenset({Zone.STACK}), targets_player=PlayerFilter(scope=PlayerScope.YOU))
    at_them, _ = cast_at(board, "Shock", [player_target(1)])
    at_you, _ = cast_at(board, "Shock", [player_target(0)])
    assert not matches(board.game, at_them, spec, source=at_them.id, controller=0)
    assert matches(board.game, at_you, spec, source=at_you.id, controller=0)


def test_mana_value_greater_than_your_experience(board):
    """Mizzix of the Izmagnus (CR 122.1, 202.3): the spell's mana value
    against your experience counters, as the trigger is checked."""
    from mtgfish.rules.kernel.matching import matches
    from mtgfish.rules.kernel.query import YOU, Comparison, NumericConstraint, ObjectFilter, Value, ValueKind

    bound = NumericConstraint(Comparison.GT, Value(kind=ValueKind.EXPERIENCE, players=YOU))
    spec = ObjectFilter(zones=frozenset({Zone.STACK}), mana_value=bound)
    shock, _ = cast_at(board, "Shock", [player_target(1)])
    assert matches(board.game, shock, spec, source=shock.id, controller=0)
    board.game.player(0).experience = 1
    assert not matches(board.game, shock, spec, source=shock.id, controller=0)


def test_shares_no_creature_type_with(board):
    """Volo, Guide to Monsters (CR 205.3m, 702.73a): a creature spell that
    shares no creature type with a creature you control or a creature card
    in your graveyard; TS `inCommon`."""
    from mtgfish.rules.kernel.matching import matches
    from mtgfish.rules.kernel.query import ObjectFilter
    from mtgfish.parser.nouns import parse_object_filter

    yours = parse_object_filter(Stream.of("a creature you control ,"))
    graveyard = parse_object_filter(Stream.of("a creature card in your graveyard ,"))
    spec = ObjectFilter(zones=frozenset({Zone.STACK}), shares="creature type", shares_with=(yours, graveyard), shares_none=True)
    board.play("Grizzly Bears", 0)
    bears = board._place("Grizzly Bears", 0, Zone.STACK)
    elves = board._place("Llanowar Elves", 0, Zone.STACK)
    shock = board._place("Shock", 0, Zone.STACK)
    assert not matches(board.game, bears, spec, source=bears.id, controller=0)
    assert matches(board.game, elves, spec, source=elves.id, controller=0)
    # No creature type: shares none.
    assert matches(board.game, shock, spec, source=shock.id, controller=0)
    board._place("Llanowar Elves", 0, Zone.GRAVEYARD)
    assert not matches(board.game, elves, spec, source=elves.id, controller=0)
    # Another player's creature isn't yours.
    assert matches(board.game, bears, ObjectFilter(zones=frozenset({Zone.STACK}), shares="creature type", shares_with=(yours,), shares_none=True), source=bears.id, controller=1)


def test_shares_no_creature_type_with_a_card_in_your_library(board):
    """Menagerie Curator: "... with a creature card in your library"."""
    from mtgfish.rules.kernel.matching import matches
    from mtgfish.rules.kernel.query import ObjectFilter
    from mtgfish.parser.nouns import parse_object_filter

    library = parse_object_filter(Stream.of("a creature card in your library ,"))
    spec = ObjectFilter(zones=frozenset({Zone.STACK}), shares="creature type", shares_with=(library,), shares_none=True)
    elves = board._place("Llanowar Elves", 0, Zone.STACK)
    assert matches(board.game, elves, spec, source=elves.id, controller=0)
    board._place("Llanowar Elves", 0, Zone.LIBRARY)
    assert not matches(board.game, elves, spec, source=elves.id, controller=0)

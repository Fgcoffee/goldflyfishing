"""Dummy abilities: recognised shapes the engine can't do yet (parser/dummies.py)."""

from __future__ import annotations

from mtgfish.parser.compile import understood as _understood

import pytest

from mtgfish.parser import dummies, parse_card
from mtgfish.parser.dummies import ENGINE_IMPLEMENTED
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind


def _dummy_rules(ability):
    return [node.rule for effect in ability.effects for node in effect.walk() if node.kind is EffectKind.DUMMY]


@pytest.mark.parametrize("name, kind", [
    ("Seedborn Muse", "untap-during-others-untap-step"),
    ("Leyline of Anticipation", "begin-game-on-battlefield"),
    ("Mistrise Village", "next-spell-rider"),
])
def test_a_whole_ability_is_recognised(card_db, name, kind):
    from mtgfish.parser.compile import parse_card

    parsed = parse_card(card_db.lookup(name))
    assert parsed.fully_parsed
    rules = [r for face in parsed.faces for a in face.abilities for r in _dummy_rules(a)]
    assert rules == [kind]


def test_a_rider_keeps_the_part_that_reads(card_db):
    """Path of Ancestry still taps for mana; only the scry rider is a dummy."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Path of Ancestry")).faces[0]
    mana = next(a for a in face.abilities if a.is_mana_ability)
    assert [e.kind for e in mana.effects] == [EffectKind.ADD_MANA, EffectKind.DUMMY]
    assert mana.effects[-1].rule == "mana-spent-trigger"


def test_patterns_match_whole_text_only():
    assert dummies.whole("Untap all permanents you control during each other player's untap step.")
    # A longer ability that only contains the words is not the shape.
    assert dummies.whole(
        "Untap all permanents you control during each other player's untap step. Draw a card."
    ) is None
    assert dummies.rider("When that mana is spent to cast a creature spell, scry 1.") is None  # nothing before it


def test_every_dummy_names_what_the_engine_needs():
    names = [d.name for d in dummies.DUMMIES]
    assert len(names) == len(set(names))
    assert all(d.needs and (d.whole or d.rider or d.grammar) for d in dummies.DUMMIES)


def test_a_whole_dummy_on_an_activated_ability_keeps_its_cost(card_db):
    """Mistrise Village: "{U}, {T}: The next spell ... can't be countered" is
    still activated, with its cost, and the dummy as its effect."""
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.cr600_spells_and_abilities.abilities import AbilityKind

    face = parse_card(card_db.lookup("Mistrise Village")).faces[0]
    rider = next(a for a in face.abilities if _dummy_rules(a))
    assert rider.kind is AbilityKind.ACTIVATED
    assert len(rider.cost.components) == 2


def test_this_ability_costs_less_is_not_an_effect_on_resolution(card_db):
    """Boseiju (readings_queue.md): the reduction was the ability's last
    effect, so it ran after the cost was paid and cheapened the card's cast.
    Now it's a recognised dummy carrying its amount; the ability works at full
    cost."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Boseiju, Who Endures")).faces[0]
    channel = next(a for a in face.abilities if "less to activate" in a.text)
    kinds = [n.kind for e in channel.effects for n in e.walk()]
    assert EffectKind.MODIFY_COST not in kinds
    marker = channel.effects[-1]
    assert marker.kind is EffectKind.DUMMY and marker.rule == "activation-cost-change"
    assert marker.amount.operands[0].constant == -1


def test_engine_implemented_matches_the_browser_engine():
    """dummies.ENGINE_IMPLEMENTED is engine/src/rules/dummies.ts's IMPLEMENTED_DUMMIES."""
    import re
    from pathlib import Path

    source = (Path(__file__).resolve().parents[2] / "engine/src/rules/dummies.ts").read_text(encoding="utf-8")
    line = next(l for l in source.splitlines() if "IMPLEMENTED_DUMMIES" in l and "new Set" in l)
    assert set(re.findall(r'"([a-z0-9-]+)"', line)) == set(dummies.ENGINE_IMPLEMENTED)
    assert dummies.ENGINE_IMPLEMENTED <= {d.name for d in dummies.DUMMIES}


@pytest.mark.parametrize("name, how, source", [
    ("Exotic Orchard", "could-produce", "land an opponent controls"),
    ("Reflecting Pool", "could-produce-type", "land you control"),
    ("Chrome Mox", "exiled-card", None),
    ("Mox Amber", "colours-among", "legendary creature or planeswalker you control"),
    ("Bloom Tender", "one-of-each-colour-among", "object you control"),
])
def test_a_colour_limited_mana_ability_tracks_its_limit(card_db, name, how, source):
    """The auditor's choice (a): the mana stays any colour (no game changes),
    and the limit is a tracked dummy carrying what limits it, for the rules
    session to switch on."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup(name)).faces[0]
    mana = next(a for a in face.abilities if any(e.kind is EffectKind.ADD_MANA for e in a.effects))
    limit = mana.effects[-1]
    assert limit.kind is EffectKind.DUMMY and limit.rule == "mana-colour-limit"
    assert limit.keywords == (how,)
    if source is None:
        assert limit.targets is None
    else:
        assert source in limit.targets.describe()


def test_an_unlimited_colour_choice_has_no_limit(card_db):
    from mtgfish.parser.compile import parse_card

    for name in ("Birds of Paradise", "Command Tower"):
        face = parse_card(card_db.lookup(name)).faces[0]
        assert not [n for a in face.abilities for e in a.effects for n in e.walk() if n.kind is EffectKind.DUMMY]


@pytest.mark.parametrize("name, targeted", [("Mother of Runes", True), ("Cartel Aristocrat", False)])
def test_protection_from_the_colour_of_your_choice_carries_its_target(card_db, name, targeted):
    """A dummy carrying what the engine needs: who gains it, whether that's a
    target, and for how long."""
    from mtgfish.parser.compile import parse_card
    from mtgfish.rules.kernel.enums import Duration

    face = parse_card(card_db.lookup(name)).faces[0]
    dummy = next(e for a in face.abilities for e in a.effects if e.kind is EffectKind.DUMMY)
    assert dummy.rule == "protection-chosen-colour"
    assert dummy.is_targeted is targeted and dummy.targets is not None
    assert dummy.duration is Duration.END_OF_TURN


def test_that_land_is_not_every_land(card_db):
    """F70 (Benthic Explorers): "any type that land could produce" read
    "land" as every land, so the limit allowed every colour. "That land" is
    the land the cost untapped; nothing binds it yet, so it's unread."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup("Benthic Explorers")).faces[0]
    mana = next(a for a in face.abilities if "could produce" in a.text)
    # unread, or named as a kind the engine hasn't built; never mana of any colour
    assert [e.rule for e in mana.effects] == ["adds-mana-described"]
    assert "adds-mana-described" not in ENGINE_IMPLEMENTED


@pytest.mark.parametrize("name", ["Utopia Sprawl", "Shimmerwilds Growth"])
def test_an_additional_one_mana_of_the_chosen_color(card_db, name):
    """F71: "an additional one mana of the chosen color" was read as any colour."""
    from mtgfish.parser.compile import parse_card

    face = parse_card(card_db.lookup(name)).faces[0]
    add = next(e for a in face.abilities if "tapped for mana" in a.text for e in a.effects if e.kind is EffectKind.ADD_MANA)
    assert add.colors_chosen


def test_dummy_names_are_unique_and_each_has_needs_and_patterns():
    """Families (mtgfish/parser/families/) add to the registry; a name may
    appear once, and every kind says what the engine must do."""
    from collections import Counter

    from mtgfish.parser.dummies import DUMMIES

    names = Counter(d.name for d in DUMMIES)
    assert [n for n, c in names.items() if c > 1] == []
    assert all(d.needs.strip() for d in DUMMIES)


def test_a_partly_built_kind_works_only_for_the_wordings_the_engine_reads():
    """F95: engine/status/partial_kinds.json (the engine's UNDERSTOOD table, kept in step by
    engine/test/rules/partial_kinds.test.ts) decides "working" for those kinds."""
    partial = dummies.PARTIAL_KINDS
    assert set(partial) <= set(dummies.ENGINE_IMPLEMENTED)
    assert "becomes-creature-until-end-of-turn" in partial
    read = "This land becomes a 2/2 creature with all creature types until end of turn. It's still a land."
    assert read in partial["becomes-creature-until-end-of-turn"]
    assert dummies.is_working("becomes-creature-until-end-of-turn", (), read)
    assert not dummies.is_working("becomes-creature-until-end-of-turn", (), "This land becomes an X/X creature until end of turn.")
    assert not dummies.is_working("becomes-creature-until-end-of-turn")  # no text: not known to be read
    assert dummies.is_working("keyword-ripple")  # a fully built kind needs no text


def test_a_built_kind_in_a_body_is_named_but_off(card_db):
    """"When this creature enters, it deals 3 damage divided ...": the kind is built for a
    spell's own line. In a trigger's body it is read and named, and stays off until its
    builder signs the context off (engine/status/body_kinds.json)."""
    text = "this creature can attack this turn as though it didn't have defender."
    assert "attack-as-though-no-defender" in ENGINE_IMPLEMENTED
    assert dummies.body_flags("attack-as-though-no-defender", text) == (dummies.UNCHECKED,)
    assert not dummies.is_working("keyword-ripple", (dummies.UNCHECKED,))
    assert dummies.body_flags("move-described-target", "anything") == ()  # unbuilt: off as it is
    ability = parse_card(card_db.lookup("Skyclave Squid")).faces[0].abilities[-1]
    (body,) = ability.effects
    assert ability.trigger.event_kinds
    assert (body.rule, body.keywords) == ("attack-as-though-no-defender", (dummies.UNCHECKED,))

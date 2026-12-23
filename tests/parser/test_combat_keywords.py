"""Combat keywords read from real cards (CR 702).

The keyword builders are tested on a board in ``tests/rules``; these check
the parser hands each keyword line to its builder with the right parameter,
and that a keyword the engine does not implement still reports as unread.
"""

from __future__ import annotations

from mtgfish.parser import parse_face
from mtgfish.parser.split import LineKind, split_abilities
from mtgfish.rules.cr600_spells_and_abilities.abilities import AbilityKind
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.events import EventKind


def _keyword_abilities(card_db, name: str, keyword: str):
    parsed = parse_face(card_db.lookup(name), 0)
    return [a for a in parsed.abilities if a.keyword.lower() == keyword.lower()]


# ---------------------------------------------------------------------------
# Keyword lines separated by semicolons
# ---------------------------------------------------------------------------


def test_semicolon_separated_keywords_are_several_abilities():
    """"Flying; flanking" is the same list as "Flying, flanking"."""
    lines = split_abilities("Flying; flanking")
    assert [line.text for line in lines] == ["Flying", "flanking"]
    assert all(line.kind is LineKind.KEYWORD for line in lines)


def test_a_protection_quality_does_not_swallow_the_next_keyword(card_db):
    """"Protection from black; flanking": the flanking is its own ability,
    not part of the quality protection is from."""
    assert _keyword_abilities(card_db, "Riftmarked Knight", "Flanking")
    assert _keyword_abilities(card_db, "Riftmarked Knight", "Protection")


# ---------------------------------------------------------------------------
# Bushido, rampage, flanking
# ---------------------------------------------------------------------------


def test_bushido_reads_its_amount(card_db):
    (ability,) = _keyword_abilities(card_db, "Konda, Lord of Eiganjo", "Bushido")
    assert ability.kind is AbilityKind.TRIGGERED
    assert ability.trigger.event_kinds == frozenset(
        {EventKind.BLOCKS, EventKind.BECOMES_BLOCKED}
    )
    (effect,) = ability.effects
    assert effect.kind is EffectKind.MODIFY_PT
    assert effect.amount.constant == 5 and effect.amount2.constant == 5


def test_rampage_scales_with_blockers_and_reads_its_amount(card_db):
    (ability,) = _keyword_abilities(card_db, "Craw Giant", "Rampage")
    assert ability.trigger.event_kinds == frozenset({EventKind.BECOMES_BLOCKED})
    (effect,) = ability.effects
    assert effect.kind is EffectKind.MODIFY_PT
    assert effect.amount.constant == 2  # the multiplier
    assert not effect.amount.is_constant


def test_flanking_triggers_once_per_blocker_and_shrinks_the_blocker(card_db):
    (ability,) = _keyword_abilities(card_db, "Benalish Cavalry", "Flanking")
    assert ability.trigger.event_kinds == frozenset({EventKind.BECOMES_BLOCKED_BY})
    assert ability.trigger.source.lacks_keyword == ("Flanking",)
    (effect,) = ability.effects
    assert effect.targets.trigger_source
    assert effect.amount.constant == -1 and effect.amount2.constant == -1


def test_an_unimplemented_combat_keyword_is_a_named_dummy(card_db):
    """Owner's rule 1: a keyword with no faithful builder does nothing; it is
    a named dummy (L2), never a stand-in."""
    (ability,) = _keyword_abilities(card_db, "Goldlust Triad", "Myriad")
    assert [e.kind for e in ability.effects] == [EffectKind.DUMMY]
    assert ability.effects[0].rule == "keyword-myriad"


def test_provoke_is_an_optional_targeted_attack_trigger(card_db):
    (ability,) = _keyword_abilities(card_db, "Goblin Grappler", "Provoke")
    assert ability.trigger.event_kinds == frozenset({EventKind.ATTACKS})
    (optional,) = ability.effects
    assert optional.kind is EffectKind.OPTIONAL
    block, untap = optional.children
    assert block.kind is EffectKind.BLOCKS_SOURCE_IF_ABLE and block.is_targeted
    assert untap.kind is EffectKind.UNTAP and untap.targets.remembered


# ---------------------------------------------------------------------------
# Mobilize
# ---------------------------------------------------------------------------


def test_mobilize_reads_its_amount_and_sacrifices_what_it_made(card_db):
    (ability,) = _keyword_abilities(card_db, "Dalkovan Packbeasts", "Mobilize")
    assert ability.trigger.event_kinds == frozenset({EventKind.ATTACKS})
    create, later = ability.effects
    assert create.kind is EffectKind.CREATE_TOKEN
    assert create.amount.constant == 3
    assert create.token.subtypes == ("Warrior",)
    assert create.token.enters_tapped and create.token.enters_attacking
    assert later.kind is EffectKind.DELAYED_TRIGGER
    assert later.trigger.event_kinds == frozenset({EventKind.END_STEP})
    (sacrifice,) = later.children
    assert sacrifice.kind is EffectKind.SACRIFICE and sacrifice.targets.remembered


def test_mobilize_x_is_named_but_not_working(card_db):
    """"Mobilize X, where X is ..." has a definition of X no builder reads: it
    is a placeholder, and the ability doesn't count as working."""
    from mtgfish.parser.compile import working

    parsed = parse_face(card_db.lookup("Avenger of the Fallen"), 0)
    (mobilize,) = [a for a in parsed.abilities if a.text.startswith("Mobilize")]
    assert [e.rule for e in mobilize.effects] == ["keyword-number-counted"]
    assert not working(mobilize)


# ---------------------------------------------------------------------------
# Firebending
# ---------------------------------------------------------------------------


def test_firebending_adds_red_mana_kept_until_end_of_combat(card_db):
    from mtgfish.rules.kernel.enums import Duration

    (ability,) = _keyword_abilities(card_db, "Mai and Zuko", "Firebending")
    assert ability.trigger.event_kinds == frozenset({EventKind.ATTACKS})
    (effect,) = ability.effects
    assert effect.kind is EffectKind.ADD_MANA
    assert effect.mana_produced == ("{R}", "{R}", "{R}")
    assert effect.duration == int(Duration.END_OF_COMBAT)


def test_firebending_x_is_a_named_placeholder(card_db):
    """"Firebending X, where X is its power": no engine rule counts the X
    yet, so the ability is a placeholder rather than adding some other amount."""
    from mtgfish.parser.compile import working

    firebending = next(a for a in parse_face(card_db.lookup("Fire Lord Zuko"), 0).abilities if a.text.startswith("Firebending"))
    assert [e.rule for e in firebending.effects] == ["keyword-number-counted"]
    assert not working(firebending)


# ---------------------------------------------------------------------------
# Renown
# ---------------------------------------------------------------------------


def test_renown_reads_its_amount(card_db):
    (ability,) = _keyword_abilities(card_db, "Constable of the Realm", "Renown")
    assert ability.trigger.event_kinds == frozenset({EventKind.COMBAT_DAMAGE_DEALT})
    assert ability.trigger.to_player
    counters, renowned = ability.effects
    assert counters.kind is EffectKind.ADD_COUNTERS and counters.amount.constant == 2
    assert renowned.kind is EffectKind.BECOME_RENOWNED


def test_becomes_renowned_is_a_trigger(card_db):
    parsed = parse_face(card_db.lookup("Relic Seeker"), 0)
    assert parsed.fully_parsed
    (seeker,) = [a for a in parsed.abilities if not a.keyword]
    assert seeker.trigger.event_kinds == frozenset({EventKind.BECAME_RENOWNED})


def test_enlist_is_a_static_cost_marker(card_db):
    """CR 702.154b: the static half is an optional cost to attack, which the
    engine pays as attackers are declared; its trigger comes from paying it."""
    (ability,) = _keyword_abilities(card_db, "Yavimaya Steelcrusher", "Enlist")
    assert ability.kind is AbilityKind.STATIC
    assert not ability.effects and not ability.unparsed

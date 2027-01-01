""""Choose target creature." as an instruction of its own (CR 601.2c, 115.1),
"Otherwise, ..." (CR 608.2c), and one verb with several targets (CR 115.3)."""

from __future__ import annotations

import pytest

from mtgfish.parser.clauses import parse_effects
from mtgfish.parser.tokens import Stream
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.rules.kernel.enums import CardType, Zone
from mtgfish.rules.kernel.query import ControllerRelation, PlayerScope


def read(text: str):
    stream = Stream.of(text)
    effects = parse_effects(stream)
    return effects if effects and stream.done else None


def kinds(text: str) -> list[str] | None:
    effects = read(text)
    return effects and [e.kind.name for e in effects]


def test_choose_target_creature_targets_and_does_nothing():
    chosen, *_ = read("Choose target creature. You lose 2 life. Until end of turn, that creature gains flying.")
    assert chosen.kind is EffectKind.NOTHING and chosen.is_targeted
    assert chosen.targets.types_all | chosen.targets.types_any == CardType.CREATURE


def test_choose_target_opponent():
    chosen, lose = read("Choose target opponent. That player loses 2 life.")
    assert chosen.is_targeted and chosen.players.scope is PlayerScope.TARGET_OPPONENT
    assert lose.kind is EffectKind.LOSE_LIFE


@pytest.mark.parametrize("text", [
    # By then "that creature" is the card exiled, or revealed.
    "Choose target creature. Exile the top card of your library. This deals 2 damage to that creature.",
    # A static ability's "otherwise" is no second instruction.
    "This creature has trample as long as it has two or fewer oil counters on it. Otherwise, it has hexproof.",
])
def test_left_unread(text):
    assert read(text) is None


def test_otherwise_after_a_may_holds_when_it_was_declined_too():
    """Fecund Greenshell: a land you choose not to put onto the battlefield goes to your hand."""
    asked, otherwise = read("If it's a land card, you may put it onto the battlefield tapped. Otherwise, put it into your hand.")
    assert asked.kind is EffectKind.CONDITIONAL and asked.children[0].kind is EffectKind.OPTIONAL
    assert otherwise.kind is EffectKind.IF_YOU_DONT


def test_otherwise_is_the_other_branch():
    *_, asked = read("Reveal the top card of your library. If it's a land card, put it onto the battlefield. Otherwise, put that card into your hand.")
    assert asked.kind is EffectKind.CONDITIONAL
    assert [e.kind.name for e in asked.children] == ["PUT_ONTO_BATTLEFIELD"]
    assert [e.zone for e in asked.otherwise] == [Zone.HAND]


def test_otherwise_after_if_you_do_and_what_follows_it():
    offer, asked, after = read("You may sacrifice two creatures. If you do, draw a card. Otherwise, you lose 1 life. You gain 1 life.")
    assert (offer.kind, asked.kind, after.kind) == (EffectKind.OPTIONAL, EffectKind.IF_YOU_DO, EffectKind.GAIN_LIFE)
    assert [e.kind.name for e in asked.otherwise] == ["LOSE_LIFE"]


def test_destroy_two_targets_is_two_targets():
    first, second = (e for whole in read("Destroy target creature and target land.") for e in whole.walk() if e.kind is EffectKind.DESTROY)
    assert first.is_targeted and second.is_targeted
    assert first.targets.types_all | first.targets.types_any == CardType.CREATURE
    assert second.targets.types_all | second.targets.types_any == CardType.LAND


def test_destroy_four_targets():
    (all_four,) = read("Destroy target artifact, target creature, target enchantment, and target land.")
    assert [e.kind.name for e in all_four.children] == ["DESTROY"] * 4


def test_tap_two_targets():
    assert kinds("Tap target creature and target land.") == ["TAP", "TAP"]


def test_creature_or_land_is_still_one_target():
    assert kinds("Destroy target creature or land.") == ["DESTROY"]


def test_return_yours_and_theirs():
    (both,) = read("Return target creature you control and target creature you don't control to their owners' hands.")
    assert [e.targets.controller for e in both.children] == [ControllerRelation.YOU, ControllerRelation.OPPONENT]


def test_from_your_graveyard_is_said_once_for_both():
    (both,) = read("Return up to one target instant card and up to one target sorcery card from your graveyard to your hand.")
    assert all(e.targets.zones == frozenset({Zone.GRAVEYARD}) and e.targets.owner is ControllerRelation.YOU for e in both.children)


def test_its_owner_does_both():
    *_, clue = read("Choose target creature. Its owner shuffles it into their library, then investigates.")
    assert clue.players.scope is PlayerScope.OWNER_OF


def test_a_target_chosen_before_a_dice_roll(card_db):
    """"Choose target creature, then roll a d20" (Spiked Pit Trap): both rows
    deal their damage to that creature."""
    from mtgfish.parser.compile import parse_card, working

    ability = parse_card(card_db.lookup("Spiked Pit Trap")).faces[0].abilities[-1]
    assert working(ability)
    chosen, roll, *rows = ability.effects
    assert chosen.is_targeted and roll.kind is EffectKind.ROLL_DICE
    assert all(row.children[0].kind is EffectKind.DAMAGE and row.children[0].targets.remembered for row in rows)


def test_two_questions_in_a_row_are_two(card_db):
    """Druidic Satchel: a land card isn't also a creature card (CR 608.2c)."""
    from mtgfish.parser.compile import parse_card

    [ability] = parse_card(card_db.lookup("Druidic Satchel")).faces[0].abilities
    assert [e.kind for e in ability.effects].count(EffectKind.CONDITIONAL) == 3


@pytest.mark.parametrize("name", ["Scavenging Ooze", "Nissa's Revelation"])
def test_both_halves_of_a_sentence_stay_in_its_question(card_db, name):
    """"If it was a creature card, put a +1/+1 counter on this creature and you gain 1 life."""
    from mtgfish.parser.compile import parse_card

    asked = [e for a in parse_card(card_db.lookup(name)).faces[0].abilities for e in a.effects if e.kind is EffectKind.CONDITIONAL]
    assert [len(e.children) for e in asked] == [2]


def test_a_triggers_own_if_covers_all_of_it(card_db):
    from mtgfish.parser.compile import parse_card

    (ability,) = [a for a in parse_card(card_db.lookup("Loyal Unicorn")).faces[0].abilities if "combat" in a.text]
    # CR 603.4: the "if" is the trigger's own, so both instructions wait on it.
    assert not ability.trigger.intervening_if.is_always
    assert [e.kind for e in ability.effects] == [EffectKind.PREVENT_DAMAGE, EffectKind.GRANT_ABILITY]


def test_otherwise_after_two_questions_is_for_neither(card_db):
    """"If creature, A. If land, B. Otherwise, C." (Misfortune Teller): a creature land is both, and C is for neither."""
    from mtgfish.parser.compile import parse_card

    exile, creature = parse_card(card_db.lookup("Misfortune Teller")).faces[0].abilities[1].effects
    rogue, land_too = creature.children
    assert (rogue.kind, land_too.kind) == (EffectKind.CREATE_TOKEN, EffectKind.CONDITIONAL) and not land_too.otherwise
    (land,) = creature.otherwise
    assert [e.kind for e in land.children] == [EffectKind.CREATE_TOKEN] and [e.kind for e in land.otherwise] == [EffectKind.GAIN_LIFE]

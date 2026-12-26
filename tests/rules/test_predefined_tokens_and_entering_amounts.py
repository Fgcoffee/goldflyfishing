"""CR 111.10: a Treasure can be tapped for mana, a Food gains life. CR 107.3m,
614.1c: "enters with X counters" is X counters, not one."""

from __future__ import annotations

import pytest

from mtgfish.parser.verdicts import VerdictStore
from mtgfish.rules.cr100_game_concepts.cr111_predefined import PREDEFINED, predefined_abilities
from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind
from mtgfish.ui.sandbox import Sandbox


@pytest.fixture
def box(card_db, tmp_path):
    card_db.registry()
    return Sandbox(db=card_db, verdicts=VerdictStore(tmp_path / "v.json"))


def _named(box, name):
    return [
        obj for obj in box.game.objects.values()
        if obj.zone.name == "BATTLEFIELD" and box.game.characteristics(obj).name == name
    ]


@pytest.mark.parametrize("subtype", sorted(PREDEFINED))
def test_every_predefined_token_can_do_something(card_db, subtype):
    card_db.registry()
    abilities = predefined_abilities(subtype)
    assert abilities and all(ability.effects or ability.keyword for ability in abilities)


def test_a_treasure_makes_mana(box):
    from mtgfish.rules.cr100_game_concepts.cr111_tokens import create_tokens
    from mtgfish.rules.kernel.enums import CardType
    from mtgfish.rules.cr600_spells_and_abilities.effects import TokenSpec

    [treasure] = create_tokens(box.game, TokenSpec(types=CardType.ARTIFACT, subtypes=("Treasure",)), 0, 1)
    [ability] = [a for a in box.game.characteristics(treasure).abilities]
    assert ability.effects[0].kind is EffectKind.ADD_MANA


def test_counted_counters_as_it_enters(box):
    for _ in range(3):
        box.put("Grizzly Bears", "graveyard", 0)
    box.put("Golgari Grave-Troll", "battlefield", 0)
    [troll] = _named(box, "Golgari Grave-Troll")
    assert troll.counter_count("+1/+1") == 3


def test_the_engines_copy_is_current(card_db):
    from pathlib import Path

    from mtgfish.ir.predefined_tokens import predefined_tokens_typescript

    card_db.registry()
    generated = Path(__file__).resolve().parents[2] / "engine" / "src" / "ir" / "predefined_tokens.ts"
    assert generated.read_text(encoding="utf-8") == predefined_tokens_typescript(), (
        "run `python -m mtgfish.tools.ir_export tokens`"
    )

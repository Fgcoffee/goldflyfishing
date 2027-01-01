"""stated-restriction wordings read as real restrictions, on real cards, in
the Python engine.

- "This creature can't block <attackers>" (Ironclaw Orcs, Hunted Ghoul): a
  BLOCK restriction whose counterpart is the attacker (CR 509.1b, 101.2).

"This creature can't attack unless/if defending player controls ..." (CR
508.1c, 802.2a) is played by the engine in TypeScript only
(``engine/test/rules/stated_restriction_real.test.ts``).
"""

from __future__ import annotations

import pytest

from mtgfish.parser.verdicts import VerdictStore
from mtgfish.rules.cr500_turn_structure.cr506_combat import can_block
from mtgfish.rules.kernel.enums import Zone
from mtgfish.ui.sandbox import Sandbox


@pytest.fixture
def box(card_db, tmp_path):
    return Sandbox(db=card_db, verdicts=VerdictStore(tmp_path / "v.json"))


def _put(box, name, player):
    before = set(box.game.objects)
    box.put(name, "battlefield", player)
    return next(
        o
        for oid, o in box.game.objects.items()
        if oid not in before and o.card is not None and o.card.name == name and o.zone is Zone.BATTLEFIELD
    )


def test_ironclaw_orcs_cant_block_power_two_or_greater(box):
    orcs = _put(box, "Ironclaw Orcs", 0)
    bears = _put(box, "Grizzly Bears", 1)
    goblin = _put(box, "Raging Goblin", 1)
    assert not can_block(box.game, orcs, bears)
    assert can_block(box.game, orcs, goblin)


def test_hunted_ghoul_cant_block_humans(box):
    ghoul = _put(box, "Hunted Ghoul", 0)
    assert not can_block(box.game, ghoul, _put(box, "Elite Vanguard", 1))
    assert can_block(box.game, ghoul, _put(box, "Savannah Lions", 1))


def test_heat_wave_blue_creatures_cant_block_your_creatures(box):
    box.put("Heat Wave", "battlefield", 0)
    bears = _put(box, "Grizzly Bears", 0)
    drake = _put(box, "Wind Drake", 1)
    wurm = _put(box, "Craw Wurm", 1)
    box.game.invalidate_characteristics()
    assert not can_block(box.game, drake, bears)
    assert can_block(box.game, wurm, bears)

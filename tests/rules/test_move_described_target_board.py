"""move-described-target on a Python board: targets the noun reader now
scopes (CR 115.1) - "target non-Vampire, non-Werewolf, non-Zombie creature"
(each negation narrows the same filter) and "target creature that's one or
more colors" (CR 105.2)."""

from __future__ import annotations

from harness import ScriptedAbilities, make_board

from mtgfish.parser.compile import parse_card
from mtgfish.rules.cr600_spells_and_abilities.cr601_casting import _candidates_for
from mtgfish.rules.kernel.enums import Zone
from mtgfish.rules.kernel.ids import PlayerId


def _offered(card_db, spell_name, *creatures):
    board = make_board(card_db, ScriptedAbilities())
    placed = [board.play(name, 1) for name in creatures]
    (effect,) = parse_card(card_db.lookup(spell_name)).faces[0].abilities[0].effects
    spell = board._place(spell_name, 0, Zone.HAND)
    found = set(_candidates_for(board.game, spell, effect, PlayerId(0)))
    return [board.chars(o).name for o in placed if o.id in found]


def test_victim_of_night_skips_each_named_subtype(card_db):
    offered = _offered(card_db, "Victim of Night", "Grizzly Bears", "Gravecrawler", "Vampire Nighthawk")
    assert offered == ["Grizzly Bears"]


def test_power_word_kill_skips_angels_demons_devils_dragons(card_db):
    offered = _offered(card_db, "Power Word Kill", "Grizzly Bears", "Serra Angel", "Shivan Dragon")
    assert offered == ["Grizzly Bears"]


def test_reach_of_shadows_needs_a_coloured_creature(card_db):
    offered = _offered(card_db, "Reach of Shadows", "Grizzly Bears", "Ornithopter")
    assert offered == ["Grizzly Bears"]

"""Predefined tokens (CR 111.10): "create a Treasure token" names a
definition in the rules, not on the card.

The parser gives such a token its type and subtype; what it can do is
written here, in the rules' words, and read by the same parser that reads
cards. The TypeScript engine gets the same abilities from the generated
``engine/src/ir/predefined_tokens.ts``. The Incubator token (CR 111.10i) is
built whole by ``incubate``, and a Role token (CR 111.10j-r) carries its
abilities from the instruction that makes it (``role_abilities``).
"""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from ..kernel.enums import CardType

if TYPE_CHECKING:
    from ..cr600_spells_and_abilities.abilities import Ability
    from ..cr600_spells_and_abilities.effects import TokenSpec

#: Subtype -> card type, keywords and quoted abilities. CR 111.10a-c, e-h, s-w.
PREDEFINED: dict[str, tuple[CardType, tuple[str, ...]]] = {
    "Treasure": (CardType.ARTIFACT, ("{T}, Sacrifice this token: Add one mana of any color.",)),
    "Food": (CardType.ARTIFACT, ("{2}, {T}, Sacrifice this token: You gain 3 life.",)),
    "Gold": (CardType.ARTIFACT, ("Sacrifice this token: Add one mana of any color.",)),
    "Shard": (CardType.ENCHANTMENT, ("{2}, Sacrifice this token: Scry 1, then draw a card.",)),
    "Clue": (CardType.ARTIFACT, ("{2}, Sacrifice this token: Draw a card.",)),
    "Blood": (CardType.ARTIFACT, ("{1}, {T}, Discard a card, Sacrifice this token: Draw a card.",)),
    "Powerstone": (CardType.ARTIFACT, ("{T}: Add {C}. This mana can't be spent to cast a nonartifact spell.",)),
    "Map": (
        CardType.ARTIFACT,
        ("{1}, {T}, Sacrifice this token: Target creature you control explores. Activate only as a sorcery.",),
    ),
    "Junk": (
        CardType.ARTIFACT,
        (
            "{T}, Sacrifice this token: Exile the top card of your library. You may play that card this turn."
            " Activate only as a sorcery.",
        ),
    ),
    "Lander": (
        CardType.ARTIFACT,
        (
            "{2}, {T}, Sacrifice this token: Search your library for a basic land card, put it onto the"
            " battlefield tapped, then shuffle.",
        ),
    ),
    "Mutagen": (
        CardType.ARTIFACT,
        ("{1}, {T}, Sacrifice this token: Put a +1/+1 counter on target creature. Activate only as a sorcery.",),
    ),
    "Vibranium": (
        CardType.ARTIFACT,
        ("Indestructible", "{T}: Add {C}. This mana can't be spent to cast a nonartifact spell."),
    ),
}


#: Role -> its abilities besides enchant creature (CR 111.10j-r). A Role is a
#: colorless Aura Role enchantment token with the name given here.
ROLES: dict[str, tuple[str, ...]] = {
    "Cursed": ("Enchanted creature has base power and toughness 1/1.",),
    "Monster": ("Enchanted creature gets +1/+1 and has trample.",),
    "Royal": ("Enchanted creature gets +1/+1 and has ward {1}.",),
    "Sorcerer": ('Enchanted creature gets +1/+1 and has "Whenever this creature attacks, scry 1."',),
    "Virtuous": ("Enchanted creature gets +1/+1 for each enchantment you control.",),
    "Wicked": (
        "Enchanted creature gets +1/+1.",
        "When this token is put into a graveyard from the battlefield, each opponent loses 1 life.",
    ),
    "Young Hero": (
        'Enchanted creature has "Whenever this creature attacks, if its toughness is 3 or less, put a +1/+1'
        ' counter on it."',
    ),
}


@lru_cache(maxsize=None)
def role_abilities(name: str) -> tuple[Ability, ...]:
    """Enchant creature, and what CR 111.10j-r gives the Role of this name."""
    from ...parser.compile import parse_inner_ability

    abilities = tuple(parse_inner_ability(text) for text in ("Enchant creature", *ROLES[name]))
    assert None not in abilities, name
    return abilities


@lru_cache(maxsize=None)
def predefined_abilities(subtype: str) -> tuple[Ability, ...]:
    """The abilities CR 111.10 gives a token of this subtype."""
    from ...parser.compile import parse_inner_ability

    abilities = tuple(parse_inner_ability(text) for text in PREDEFINED[subtype][1])
    assert None not in abilities, subtype
    return abilities


def defined_abilities(spec: TokenSpec) -> tuple[Ability, ...]:
    """What a token has besides what the effect creating it says: nothing,
    unless it is one of the predefined ones."""
    known = PREDEFINED.get(spec.subtypes[0]) if len(spec.subtypes) == 1 else None
    return predefined_abilities(spec.subtypes[0]) if known is not None and spec.types == known[0] else ()

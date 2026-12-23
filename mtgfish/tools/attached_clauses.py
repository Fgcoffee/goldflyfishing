"""The parser's IR for clauses of an Aura's or Equipment's attached-object static.

"Enchanted creature gets +1/+1 for each enchantment you control and has first
strike." (Ethereal Armor): the parser reads the whole sentence as the
attached-object-static placeholder and keeps only its words. The engine splits
it into its clauses (engine/src/rules/dummies.ts, `attachedStaticOf`) and
reads the simple ones itself; for the rest it needs each clause as the parser
reads it alone, "Enchanted creature gets +1/+1 for each enchantment you
control." on an Aura. A quoted ability the creature is given ("Equipped
creature has "Whenever this creature attacks, you gain 1 life,"") is parsed
as the text of a creature, as mtgfish.tools.quoted_abilities does: a quoted
"this creature" is the object that has the ability.

A condition on the whole ability ("Enchanted creature gets an additional
+2/+0 as long as you have no cards in hand.", Taste for Mayhem) is read as the
parser reads it on "This creature has flying as long as ...": only conditions
about the Aura's or Equipment's controller and the game, none naming the
object with the ability (whose source in the engine is the Aura or Equipment,
not the creature), CR 611.3a.

Only clauses and quoted abilities the parser reads in full, with no
placeholder, are written, to engine/src/rules/attached_clauses.ts. The lists
below are the kind's wordings the engine does not read itself, each checked
by hand against the Comprehensive Rules (a "for each" count, a blocking
restriction, a keyword lost; quoted abilities that name no "this" other than
"this creature", or "this artifact" where the same sentence makes the object
an artifact, since a bare "this" on an Equipment means the Equipment).

    python -m mtgfish.tools.attached_clauses --write
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "engine" / "src" / "rules" / "attached_clauses.ts"

#: Clauses of the kind's texts (all_kind_texts, 22 Dec), as "Enchanted creature <clause>.".
CLAUSES = (
    "gets +1/+1 for each enchantment you control",
    "gets +2/+2 for each artifact you control",
    "gets +1/+1 for each land you control",
    "gets +1/+1 for each creature card in your graveyard",
    "gets +1/+1 for each +1/+1 counter on this Aura",
    "gets +1/+1 for each soul counter on this Equipment",
    "gets +1/+1 for each charge counter on this Equipment",
    "can't be blocked by creatures with power 2 or less",
    "can't be blocked by creatures with power 3 or less",
    "can't be blocked by creatures with flying",
    "loses flying",
)

#: Quoted abilities of the kind's texts, as the text of the creature given them.
QUOTED = (
    "Whenever you cast a noncreature spell, this creature deals 1 damage to each opponent",
    "Whenever you cast a noncreature spell, this creature gets +2/+0 until end of turn",
    "Other commanders you control get +2/+2 and have lifelink",
    "Whenever this creature attacks, you gain 1 life",
    "Whenever you cast a noncreature spell and whenever you draw your third card each turn, put a +1/+1 counter on this creature.",
    "Whenever this creature attacks, untap target attacking creature",
    "Whenever this creature deals combat damage to a player, draw a card",
    "Whenever this creature deals combat damage to a player, draw a card, then discard a card. That player loses life equal to the discarded card's mana value.",
    # Given with a type that makes "this artifact" the object itself (Imprisoned in the Moon, Minimus Containment,
    # In Too Deep, Sugar Coat).
    "{T}: Add {C}",
    "{T}, Sacrifice this artifact: Add one mana of any color",
    "{2}, Sacrifice this artifact: Draw a card",
    "{2}, {T}, Sacrifice this artifact: You gain 3 life",
    "{1}: This creature gets +1/+0 until end of turn.",
    "At the beginning of your upkeep, you lose 1 life unless you sacrifice this creature.",
)


#: Conditions that end the kind's texts ("... as long as <condition>."), about "you" (the Aura's or Equipment's
#: controller) and the cards you own, never about the enchanted or equipped creature itself.
CONDITIONS = (
    "you have no cards in hand",
    "there are seven or more cards in your graveyard",
    "there are four or more card types among cards in your graveyard",
)

#: Filter fields that name the object with the ability: a condition with one isn't the same on an Aura.
_SOURCE_FIELDS = ("source_only", "other_than_source", "attached_to", "has_attached", "linked_to_source", "specific")


def _creature(text: str):
    """A 1/1 creature card with `text`."""
    from ..data.cards import CardDef, FaceDef
    from ..rules.cr100_game_concepts.cr106_mana import ManaCost
    from ..rules.cr200_parts_of_a_card.cr205_typeline import TypeLine
    from ..rules.kernel.enums import CardType, Color, Layout

    face = FaceDef(
        name="Condition Host",
        mana_cost=ManaCost.parse("{1}"),
        has_mana_cost=True,
        type_line=TypeLine(types=CardType.CREATURE),
        oracle_text=text,
        power="1",
        toughness="1",
    )
    return CardDef(
        oracle_id="00000000-0000-0000-0000-000000000002",
        name="Condition Host",
        layout=Layout(0),
        faces=(face,),
        mana_value=1,
        color_identity=Color.NONE,
        commander_legal=True,
    )


def _aura(text: str):
    """An Aura card: "Enchant creature" and `text`."""
    from ..data.cards import CardDef, FaceDef
    from ..rules.cr100_game_concepts.cr106_mana import ManaCost
    from ..rules.cr200_parts_of_a_card.cr205_typeline import TypeLine
    from ..rules.kernel.enums import CardType, Color, Layout

    face = FaceDef(
        name="Clause Host",
        mana_cost=ManaCost.parse("{1}"),
        has_mana_cost=True,
        type_line=TypeLine(types=CardType.ENCHANTMENT, subtypes=("Aura",)),
        oracle_text="Enchant creature\n" + text,
    )
    return CardDef(
        oracle_id="00000000-0000-0000-0000-000000000001",
        name="Clause Host",
        layout=Layout(0),
        faces=(face,),
        mana_value=1,
        color_identity=Color.NONE,
        commander_legal=True,
    )


def _fully_read(abilities: list) -> bool:
    encoded = json.dumps(abilities)
    return not re.search(r'"kind": 99[89]\b', encoded) and '"unparsed": true' not in encoded


def read_clauses(clauses=CLAUSES) -> dict[str, list]:
    """Each clause the parser reads in full on an Aura: the effects of its one static ability."""
    os.environ["MTGFISH_PARSE_STORE"] = "off"
    from ..ir import encode_face
    from ..parser.compile import parse_face

    out: dict[str, list] = {}
    for clause in clauses:
        card = _aura(f"Enchanted creature {clause}.")
        parsed = parse_face(card, 0)
        if parsed.failures or len(parsed.abilities) != 2:
            continue
        abilities = encode_face(card, 0, tuple(parsed.abilities), [], "clause").get("abilities") or []
        if len(abilities) != 2 or not _fully_read(abilities):
            continue
        ability = abilities[1]
        # One plain static ability: no condition, nothing but its effects.
        if ability.get("kind") != 3 or set(ability) - {"$", "kind", "effects", "text"}:
            continue
        out[clause] = ability["effects"]
    return out


def read_conditions(conditions=CONDITIONS) -> dict[str, dict]:
    """Each condition the parser reads in full, as the static_condition of "This creature has flying as long as
    <condition>.", left out if it names the object with the ability."""
    os.environ["MTGFISH_PARSE_STORE"] = "off"
    from ..ir import encode_face
    from ..parser.compile import parse_face

    out: dict[str, dict] = {}
    for text in conditions:
        card = _creature(f"This creature has flying as long as {text}.")
        parsed = parse_face(card, 0)
        if parsed.failures or len(parsed.abilities) != 1:
            continue
        abilities = encode_face(card, 0, tuple(parsed.abilities), [], "condition").get("abilities") or []
        if len(abilities) != 1 or not _fully_read(abilities):
            continue
        condition = abilities[0].get("static_condition")
        names_source = re.search('"(?:{})"'.format("|".join(_SOURCE_FIELDS)), json.dumps(condition or {}))
        if not condition or not condition.get("kind") or names_source:
            continue
        out[text] = condition
    return out


def read_quoted(texts=QUOTED) -> dict[str, list]:
    from .quoted_abilities import read

    return read(texts)


def render(clauses: dict[str, list], quoted: dict[str, list], conditions: dict[str, dict] | None = None) -> str:
    body_c = json.dumps(clauses, indent=1, ensure_ascii=False, sort_keys=True)
    body_q = json.dumps(quoted, indent=1, ensure_ascii=False, sort_keys=True)
    body_k = json.dumps(conditions or {}, indent=1, ensure_ascii=False, sort_keys=True)
    return (
        "// Generated by `python -m mtgfish.tools.attached_clauses --write`: the parser's IR for\n"
        "// clauses of an Aura's or Equipment's attached-object static (attached-object-static),\n"
        "// each read alone, and for the quoted abilities those give. Only what the parser reads\n"
        "// in full, with no placeholder, is listed, and the conditions (\"as long as you have no cards\n"
        "// in hand\") that end a whole one. Do not edit.\n"
        'import type { Ability, Condition, Effect } from "../ir";\n\n'
        f"export const ATTACHED_CLAUSES: Readonly<Record<string, readonly Effect[]>> = {body_c} as unknown as Record<string, readonly Effect[]>;\n\n"
        f"export const ATTACHED_QUOTED: Readonly<Record<string, readonly Ability[]>> = {body_q} as unknown as Record<string, readonly Ability[]>;\n\n"
        f"export const ATTACHED_CONDITIONS: Readonly<Record<string, Condition>> = {body_k} as unknown as Record<string, Condition>;\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--write", action="store_true", help=f"write {OUT.relative_to(ROOT)}")
    args = parser.parse_args(argv)
    clauses = read_clauses()
    quoted = read_quoted()
    conditions = read_conditions()
    for text in CLAUSES:
        print(("read    " if text in clauses else "unread  ") + text)
    for text in QUOTED:
        print(("read    " if text in quoted else "unread  ") + '"' + text + '"')
    for text in CONDITIONS:
        print(("read    " if text in conditions else "unread  ") + "as long as " + text)
    if args.write:
        OUT.write_text(render(clauses, quoted, conditions), encoding="utf-8", newline="\n")
        print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

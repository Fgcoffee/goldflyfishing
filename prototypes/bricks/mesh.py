"""Mesh: the old parser's pipeline, with the brick glue reading the effects it can't.

The old parser reads an ability in two halves. ``compile.py`` works out what kind
of ability it is and reads its trigger, cost or static condition; then
``parse_effects`` reads the instructions, and passes over the whole ability
settle "that player", "its controller" and "it" (``referents``,
``object_referents``). The mesh changes only the middle step:

1. **Old first.** ``parse_effects`` reads the instructions when it can, and its
   reading stands.
2. **Glue where it can't.** The brick layer finds the glue in each sentence
   ("X may", "unless X pays", "if you do", "then", "until end of turn") and the
   stretches of words between it. The old parser reads each stretch (the
   longest it can), and its player reader reads each "X" in the glue.
3. **Wrapped the old parser's way.** "may" -> OPTIONAL (whoever chooses carries
   it out as "you", CR 608.2d), "unless X pays" -> UNLESS_PAYS around it, "if
   you do" -> REFLEXIVE_TRIGGER, "if they don't" -> IF_YOU_DONT.

Everything after (binding pronouns, lifting a static condition, the checks that
refuse a reading) runs on the mesh's reading exactly as on the old one.

``split`` mode makes the glue do its job even where the old parser could read
the sentence whole, so the two can be compared on abilities both read:

    python prototypes/bricks/mesh.py --top 5000
"""

from __future__ import annotations

import argparse
import dataclasses
import itertools
import json
import re
import sys
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bricks import BRICK_RX, PLURALS, normalise

import mtgfish.parser.compile as compile_mod
from mtgfish.parser.clauses import parse_condition_text, parse_effects
from mtgfish.parser.costs import parse_cost
from mtgfish.parser.normalize import normalize
from mtgfish.parser.nouns import parse_player_filter
from mtgfish.parser.tokens import Stream, TokenKind
from mtgfish.rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from mtgfish.rules.kernel.enums import Duration, Zone
from mtgfish.rules.kernel.query import ObjectFilter, PlayerFilter

_PLURAL_OF = {v: k for k, v in PLURALS.items()}


class Gap(Exception):
    """Something the glue can't express yet; the reading fails rather than guess."""


def unfuzz(text: str, quotes: list[str]) -> str:
    """Brick text back to words the old parser reads."""
    t = re.sub(r"@quote=(\d+)", lambda m: '"' + quotes[int(m.group(1))] + '"', text)
    t = re.sub(r"@types=(\S+)", lambda m: _PLURAL_OF.get(m.group(1), m.group(1) + "s"), t)
    t = re.sub(r"@noncolor=(\S+)|@nontype=(\S+)", lambda m: "non" + (m.group(1) or m.group(2)), t)
    t = re.sub(r"@(?:type|color)=(\S+)", r"\1", t)
    t = re.sub(r"@kw=(\S+)", lambda m: m.group(1).replace("_", " "), t)
    t = re.sub(r"@sub=(\S+)", lambda m: m.group(1).capitalize(), t)
    t = re.sub(r"@mana=(\S+)", lambda m: m.group(1).upper(), t)
    t = re.sub(r"@(?:n|pt)=(\S+)", r"\1", t)
    t = re.sub(
        r"(?<![{\w])x\b", "X", t
    )  # the brick text is lower case; X is a name to the old parser
    return t.replace("@self", "this").replace("@tap", "{T}").replace(" 's", "'s").replace(" ,", ",")


GLUE = {"cond", "may", "unless", "duration", "delayed", "exception", "amount", "foreach", "seq"}
#: glue the old parser must not be handed in split mode: the glue under test
TESTED_GLUE = {
    "cond",
    "may",
    "unless",
    "foreach",
}  # "cond" covers "if you do" and "if <condition>,"


def _bad(effects) -> bool:
    """An unparsed bit, or an outline placeholder, anywhere in the tree."""
    from mtgfish.parser.dummies import is_unread_placeholder

    for e in effects:
        if e.kind == EffectKind.UNPARSED or (
            e.kind == EffectKind.DUMMY and is_unread_placeholder(getattr(e, "rule", "") or "")
        ):
            return True
        if _bad(e.children):
            return True
    return False


_CACHE: dict[str, list | None] = {}


def old_read(words: str) -> list[Effect] | None:
    if words not in _CACHE:
        stream = Stream.of(normalize(words))
        try:
            effects = parse_effects(stream)
        except Exception:  # noqa: BLE001
            effects = None
        _CACHE[words] = (
            effects if effects is not None and stream.done and not _bad(effects) else None
        )
    return _CACHE[words]


def _remap(effects, fn):
    """``effects`` with ``fn`` applied to every node, children first."""
    out = []
    for e in effects:
        if e.children:
            e = dataclasses.replace(e, children=tuple(_remap(e.children, fn)))
        out.append(fn(e))
    return out


def _end_of_next_turn(e):
    if e.duration == int(Duration.YOUR_NEXT_TURN):
        return dataclasses.replace(e, duration=int(Duration.END_OF_YOUR_NEXT_TURN))
    return e


def _or_ability(e):
    # "target spell or ability": the old parser's "target spell" (an object on the
    # stack that is not an ability) with the "not an ability" dropped
    t = e.targets
    if t is not None and t.is_ability is False and Zone.STACK in t.zones:
        return dataclasses.replace(e, targets=dataclasses.replace(t, is_ability=None))
    return e


def _loses_the_game(e):
    if e.kind is EffectKind.PLAYER_WINS:
        return dataclasses.replace(e, kind=EffectKind.PLAYER_LOSES, text="loses the game")
    return e


def _amassed(subtype: str):
    """The Army token as CR 701.47a has it: a 0/0 black [subtype] Army (the old
    builder's is a colourless Army of no other type)."""
    from mtgfish.rules.kernel.enums import Color

    def fix(e):
        if e.kind is EffectKind.CREATE_TOKEN and e.token is not None and e.token.name == "Army":
            token = dataclasses.replace(
                e.token,
                name=f"{subtype} Army",
                subtypes=(subtype, "Army"),
                colors=Color.BLACK,
            )
            return dataclasses.replace(e, token=token)
        return e

    return fix


def _amass(m: re.Match) -> str:
    return f"amass {m.group(2)}"


def _blockable_only(m: re.Match) -> str:
    who = (
        f"creatures without {m.group('kw')}"
        if m.group("kw")
        else f"non{m.group('quality')} creatures"
    )
    return f"can't be blocked by {who}" + (" this turn" if m.group("when") else "")


def _other_than_this(m: re.Match) -> str:
    lead = {
        "target": "another target",
        "a": "another",
        "an": "another",
        "all": "all other",
        "each": "each other",
    }[m.group("det").lower()]
    return f"{lead} {m.group('what')}"


def _for_the_turn(when: Duration):
    """ "attacks this turn if able": the requirement the old parser reads as a
    granted "attacks each combat if able" (CR 508.1d), for the turn or the
    combat only rather than for good."""
    from mtgfish.parser.clauses import ATTACKS_IF_ABLE

    def fix(e):
        if (
            e.kind is EffectKind.GRANT_ABILITY
            and ATTACKS_IF_ABLE in (e.keywords or ())
            and e.duration == int(Duration.PERMANENT)
        ):
            return dataclasses.replace(
                e,
                duration=int(when),
                text=e.text.replace(
                    "each combat", f"this {when.name.lower().removeprefix('end_of_')}"
                ),
            )
        return e

    return fix


#: words after "her" that make it the object pronoun, not the possessive
_NOT_A_NOUN = frozenset(
    [
        "and",
        "or",
        "to",
        "from",
        "for",
        "with",
        "on",
        "in",
        "into",
        "onto",
        "until",
        "unless",
        "if",
        "this",
        "that",
        "the",
        "a",
        "an",
        "each",
        "as",
        "at",
        "by",
        "than",
        "then",
        "where",
        "while",
        "instead",
    ]
)


def _self_pronoun(m: re.Match) -> str:
    """A character card's "he", "him", "her", "his" (Oracle's pronouns for the
    card itself; players are "they"): "this" and "this's", as the mesh spells
    the card's own name."""
    word = m.group(0)
    low = word.lower()
    if low in ("himself", "herself"):
        out = "itself"
    elif low in ("he's", "she's"):
        out = "this is"
    elif low in ("he", "she", "him"):
        out = "this"
    elif low == "his":
        out = "this's"
    else:  # "her": "on her" or "her power"
        nxt = re.match(r" ([a-z]+)", m.string[m.end() :])
        out = "this's" if nxt and nxt.group(1) not in _NOT_A_NOUN else "this"
    return out[:1].upper() + out[1:] if word[:1].isupper() else out


def _tapped_copy(e):
    if e.kind is EffectKind.CREATE_TOKEN and e.token is not None and e.token.copy_of is not None:
        return dataclasses.replace(e, token=dataclasses.replace(e.token, enters_tapped=True))
    return e


def _spell_or_permanent(e):
    # "return target spell or permanent": the old parser's "target permanent"
    # with the stack added (a spell: an object on the stack that isn't an ability)
    t = e.targets
    if (
        e.kind is EffectKind.RETURN_TO_HAND
        and e.is_targeted
        and t is not None
        and t.zones == frozenset({Zone.BATTLEFIELD})
        and not t.types_all
        and not t.types_any
    ):
        return dataclasses.replace(
            e,
            targets=dataclasses.replace(
                t, zones=frozenset({Zone.STACK, Zone.BATTLEFIELD}), is_ability=False
            ),
        )
    return e


def _that_is_a(m: re.Match) -> str:
    """ "each other creature you control that's a Wolf or a Werewolf": the old
    parser's "each other Wolf or Werewolf creature you control" (subtypes_any).
    Left as it is unless every item is a subtype."""
    from mtgfish.parser.nouns import singular

    items = re.split(r",? (?:and/or|or|and) |, ", m.group("list"))
    names = []
    for item in items:
        word = re.sub(r"^(?:an?|the) ", "", item.strip())
        name = singular(word[:1].upper() + word[1:]) if word else None
        if name is None:
            return m.group(0)
        names.append(name)
    joined = (
        names[0]
        if len(names) == 1
        else ", ".join(names[:-1]) + (", or " if len(names) > 2 else " or ") + names[-1]
    )
    noun = "creatures" if m.group("noun").endswith("s") else "creature"
    return f"{m.group('det')}{joined} {noun} you control"


_COLOURS = ("white", "blue", "black", "red", "green")


def _blocked_except_by(m: re.Match) -> str:
    """ "can't be blocked except by Walls and/or creatures with flying": the
    blockers allowed are those matching any of the list, so the ones forbidden
    match none of it (CR 509.1b) - the old parser's "can't be blocked by non-Wall
    creatures without flying". The wording is left as it is when an item has no
    complement the old filters spell."""
    prefixes, suffix = [], None
    for item in m.group("what").split(" and/or "):
        item = item.strip()
        one = re.fullmatch(
            r"(?:(?P<adj>[a-z]+) )?creatures(?: with (?P<kw>[a-z]+))?", item, re.IGNORECASE
        )
        if one and (one.group("adj") or one.group("kw")):
            adj, kw = one.group("adj"), one.group("kw")
            if adj and adj.lower() not in _COLOURS + ("artifact", "legendary"):
                return m.group(0)
            if adj and kw:
                return m.group(0)
            if adj:
                prefixes.append(f"non{adj.lower()}")
            elif suffix is None:
                suffix = f" without {kw}"
            else:
                return m.group(0)
            continue
        sub = re.fullmatch(r"(?P<sub>[A-Za-z]+)s", item)
        if sub and item.lower() not in ("creatures", "others"):
            prefixes.append(f"non-{sub.group('sub')[:1].upper()}{sub.group('sub')[1:]}")
            continue
        return m.group(0)
    return f"can't be blocked by {' '.join(prefixes + ['creatures'])}{suffix or ''}"


def _while_exiled(e):
    if e.kind in (EffectKind.PLAY_FROM_ZONE, EffectKind.CAST_WITHOUT_PAYING):
        return dataclasses.replace(
            e, duration=int(Duration.PERMANENT), text=e.text + " for as long as it remains exiled"
        )
    return e


_POSSESSIVE = r"(?P<subj>this's|(?:target|this|that|enchanted|equipped|each) creature's)"
_PT_OF = r"the power(?P<both2> and toughness)? of (?P<obj>(?:each of )?[^,.]+?)"


def _pt_subject(m) -> str:
    """The subject a doubled or switched power reads as: "its" -> "it",
    "target creature's" -> "target creature", "the power of each Dragon you
    control" -> "each Dragon you control"."""
    if m.groupdict().get("subj") == "its":
        subj = "it"  # bound in parse_full (_bind_its)
    elif m.groupdict().get("subj"):
        subj = "this creature" if m.group("subj") == "this's" else m.group("subj")[:-2]
    else:
        subj = re.sub(
            r"^each of (?=(?:up to \w+|any number of|two|three) target\b)", "", m.group("obj")
        )
    return subj[:1].upper() + subj[1:] if m.group(0)[:1].isupper() else subj


def _doubled_pt(m) -> str:
    # CR 701.10b: doubling a creature's power gives it +X/+0, where X is its
    # power as the effect resolves (and +X/+Y for both); with a negative power
    # the same +X is the -X of CR 701.10c
    both = "+X/+X" if m.groupdict().get("both") or m.groupdict().get("both2") else "+X/+0"
    verb = (
        "get" if re.search(r"\b(?:creatures|up to \w+|any number of)\b", _pt_subject(m)) else "gets"
    )
    return f"{_pt_subject(m)} {verb} {both} until end of turn, where X is its power"


def _toughness_too(e):
    """The second X of a doubled power and toughness is the toughness."""
    from mtgfish.rules.kernel.query import ValueKind

    p = e.amount
    if (
        e.kind is EffectKind.MODIFY_PT
        and e.text.endswith("+X/+X")
        and e.amount2 == p
        and p is not None
        and p.kind is ValueKind.POWER
        and p.of_affected
    ):
        return dataclasses.replace(e, amount2=dataclasses.replace(p, kind=ValueKind.TOUGHNESS))
    return e


def _switched_pt(m) -> str:
    verb = (
        "get" if re.search(r"\b(?:creatures|up to \w+|any number of)\b", _pt_subject(m)) else "gets"
    )
    return f"{_pt_subject(m)} {verb} +0/+0 until end of turn"


def _switch(e):
    """ "+0/+0" read for "switch ... power and toughness": a layer 7d switch
    (CR 613.4d) instead."""
    if e.kind is EffectKind.MODIFY_PT and e.text.endswith("+0/+0"):
        return dataclasses.replace(
            e, kind=EffectKind.SWITCH_PT, text="switches power and toughness"
        )
    return e


def _all_abilities(e):
    """ "loses all abilities", read as the old parser's "loses horsemanship" (a
    keyword no such sentence names): every ability, as the engine's "*" (layer
    6, CR 613.1f)."""
    if e.kind is EffectKind.REMOVE_ABILITIES and e.keywords == ("horsemanship",):
        return dataclasses.replace(e, keywords=("*",), text="loses all abilities")
    return e


_LOSES_ALL_AND = re.compile(
    r"(?P<pre>[Uu]ntil end of turn, )?(?P<subj>[^,.]+?) (?P<v>loses|lose) all abilities and"
    r" (?P<rest>(?:has|have|is|are|gets|get|becomes|become|can't|gains|gain)\b[^.]+?)"
    r"(?P<post> until end of turn)?\.?"
)


def _loses_all_and(words: str):
    """ "enchanted creature loses all abilities and has base power and toughness
    1/1", "target creature loses all abilities and becomes a 0/1 ... until end of
    turn": the two halves read alone, the second acting on the first's object
    (one filter object, which the compile pass makes one target: CR 115.3)."""
    m = _LOSES_ALL_AND.fullmatch(words.strip())
    if m is None or re.search(r"\btarget (?:player|opponent)\b", m.group("subj")):
        # "creatures target player controls": a player target, which the shared
        # object filter doesn't share
        return None
    pre, post = m.group("pre") or "", m.group("post") or ""
    lose = old_read_rephrased(f"{pre}{m.group('subj')} {m.group('v')} all abilities{post}")
    rest = old_read(f"{pre}{m.group('subj')} {m.group('rest')}{post}")
    if rest is None and pre[:1] == "u":
        rest = old_read(f"U{pre[1:]}{m.group('subj')} {m.group('rest')}{post}")
    if lose is None or rest is None:
        return None
    first = [n for x in lose for n in x.walk() if n.kind is EffectKind.REMOVE_ABILITIES]
    if len(first) != 1 or first[0].keywords != ("*",):
        return None
    spec = first[0].targets
    if any(
        n.targets is not None and n.targets != spec
        for x in rest
        for n in x.walk()
        if n.targets is not None and n.kind is not EffectKind.SEQUENCE
    ):
        return None

    def same(e):
        return (
            dataclasses.replace(e, targets=spec)
            if e.targets is not None and e.targets == spec
            else e
        )

    return lose + _remap(rest, same)


_SELF_DAMAGE = re.compile(
    r"(?P<subj>[Tt]arget [^,.]*?creature[^,.]*?) deals damage"
    r" (?:to itself equal to its power|equal to its power to itself)\.?"
)


_ITS = "mesh-its"


def _its(fix):
    """``fix``, then a mark on the doubled or switched "it", for _bind_its."""

    def marked(e):
        e = fix(e)
        if (
            e.kind in (EffectKind.MODIFY_PT, EffectKind.SWITCH_PT)
            and e.targets is not None
            and e.targets.remembered
        ):
            return dataclasses.replace(e, rule=_ITS)
        return e

    return marked


#: "... attacks, double its power": the trigger names a creature "its" is
_ATTACK_TRIGGER = re.compile(r"(?i)^(?:[^.]*? — )?whenever [^,.]*?\battacks\b")


def _bind_its(ability):
    """The normalizer makes the card's own name "its" ("double Tifa Lockhart's
    power", "switch Flatman's power and toughness"), so a doubled or switched
    "its" is the card itself unless an attack trigger has just named the
    creature it is ("whenever a Mutant you control attacks, double its power").
    In the engine a triggered ability's "it" is the trigger's object
    (stack.ts), which for landfall is the land, and an activated ability's is
    nothing."""
    attacker = bool(_ATTACK_TRIGGER.match(ability.text or ""))

    def bind(e):
        if e.rule != _ITS:
            return e
        if attacker:
            return dataclasses.replace(e, rule="")
        return dataclasses.replace(e, rule="", targets=ObjectFilter(source_only=True))

    if not any(n.rule == _ITS for x in ability.effects for n in x.walk()):
        return ability
    return dataclasses.replace(ability, effects=tuple(_remap(ability.effects, bind)))


#: Wordings the old parser doesn't know that say exactly what one it knows says,
#: and how to turn the reading of the one into the reading of the other.
_REPHRASE = (
    # "each player returns all creature cards from their graveyard to the
    # battlefield" (Twilight's Call): each player puts their own cards there, so
    # under their owners' control; to the hand, their owners' hands
    (
        re.compile(
            r"\b[Ee]ach player returns all (?P<what>[a-z ,]+?) cards from their graveyard to the battlefield\b"
        ),
        r"return all \g<what> cards from all graveyards to the battlefield under their owners' control",
        None,
    ),
    (
        re.compile(
            r"\b[Ee]ach player returns all (?P<what>[a-z ,]+?) cards from their graveyard to their hand\b"
        ),
        r"return all \g<what> cards from all graveyards to their owners' hands",
        None,
    ),
    # "each other creature you control that's a Wolf or a Werewolf": "each other
    # Wolf or Werewolf creature you control"
    (
        re.compile(
            r"\b(?P<det>(?:[Ee]ach (?:other )?|[Oo]ther |[Aa]ll other |[Aa]ll )?)(?P<noun>creatures?) you control"
            r" that(?:'s| is| are) (?P<list>(?:(?:an? )?[A-Za-z]+, )*(?:an? )?[A-Za-z]+,? (?:and/or|or) (?:an? )?[A-Za-z]+)\b"
        ),
        _that_is_a,
        None,
    ),
    # "create a tapped token that's a copy of it": the copy, entering tapped
    (
        re.compile(
            r"\b([Cc]reate (?:a|an|one|two|three|four|five|x|X|that many)) tapped"
            r" (tokens? that(?:'s| are) (?:a )?cop(?:y|ies) of)\b"
        ),
        r"\1 \2",
        _tapped_copy,
    ),
    # "discard all the cards in your hand": "discard your hand"
    (
        re.compile(r"\b([Dd]iscards?) all (?:the )?cards in (your|their) hand\b"),
        r"\1 \2 hand",
        None,
    ),
    # "return target spell or permanent to its owner's hand" (Venser)
    (
        re.compile(r"\b([Rr]eturn) target spell or permanent\b"),
        r"\1 target permanent",
        _spell_or_permanent,
    ),
    # a character card's own pronouns: "this enters with a shield counter on
    # him", "put a +1/+1 counter on her", "equal to his power"
    (re.compile(r"(\benters\b[^.]*?\bcounters? on )(?:him|her)\b"), r"\1it", None),
    (
        re.compile(
            r"\b(?:[Hh]e's|[Ss]he's|[Hh]imself|[Hh]erself|[Hh]e|[Ss]he|[Hh]im|[Hh]is|[Hh]er)\b"
        ),
        _self_pronoun,
        None,
    ),
    # "can't be blocked except by Walls": "can't be blocked by non-Wall creatures"
    (
        re.compile(
            r"\bcan't be blocked except by (?P<what>(?!(?:two|three|four|five|six|seven|x) )[^.,;]+?)"
            r"(?=(?: this turn)?(?:[.,;]|$))"
        ),
        _blocked_except_by,
        None,
    ),
    # "enchanted creature loses all abilities", "all creatures lose all abilities"
    (
        re.compile(r"\b(los(?:es|e)) all abilities\b(?![^.]*\bhorsemanship\b)"),
        r"\1 horsemanship",
        _all_abilities,
    ),
    # "double target creature's power until end of turn", "double the power and
    # toughness of each creature you control until end of turn" (CR 701.10b)
    (
        re.compile(
            rf"\b[Dd]ouble (?:{_POSSESSIVE} power(?P<both> and toughness)?|{_PT_OF}) until end of turn\b"
        ),
        _doubled_pt,
        _toughness_too,
    ),
    (
        re.compile(r"\b[Dd]ouble (?P<subj>its) power(?P<both> and toughness)? until end of turn\b"),
        _doubled_pt,
        _its(_toughness_too),
    ),
    # "switch target creature's power and toughness until end of turn" (CR 613.4d)
    (
        re.compile(
            rf"\b[Ss]witch (?:{_POSSESSIVE} power and toughness|the power and toughness of"
            r" (?P<obj>(?:each of )?[^,.]+?)) until end of turn\b"
        ),
        _switched_pt,
        _switch,
    ),
    (
        re.compile(r"\b[Ss]witch (?P<subj>its) power and toughness until end of turn\b"),
        _switched_pt,
        _its(_switch),
    ),
    # "target creature attacks this turn if able", "that token ... attacks this
    # combat if able": the old parser's permanent requirement, for the turn or
    # the combat
    (
        re.compile(r"\b(attacks?) this turn if able\b"),
        r"\1 each combat if able",
        _for_the_turn(Duration.END_OF_TURN),
    ),
    (
        re.compile(r"\b(attacks?) this combat if able\b"),
        r"\1 each combat if able",
        _for_the_turn(Duration.END_OF_COMBAT),
    ),
    # "target nonartifact, nonblack creature": a list of "non-" words is one
    # filter, as the old parser reads it without the commas (CR 205.4b)
    (re.compile(r"\b(non[a-z]+), (?=non[a-z]+\b)"), r"\1 ", None),
    # "creatures you control with +1/+1 counters on them": one or more, as the
    # old parser's "with a +1/+1 counter on them" (a counter of that kind)
    (
        re.compile(
            r"\bwith ([+-]\d+/[+-]\d+|(?!(?:no|any|more|fewer|those|these|the|its|their|other|different"
            r"|two|three|four|five|six|seven|x|that|all|some|many|several)\b)[a-z]+) counters on (them|it)\b"
        ),
        lambda m: (
            f"with {'an' if m.group(1)[0] in 'aeiou' else 'a'} {m.group(1)} counter on {m.group(2)}"
        ),
        None,
    ),
    # "counter target activated or triggered ability": every ability on the stack
    # is one or the other (mana abilities never use it, CR 605.3a), so the old
    # parser's "target ability"
    # (countering only: the copy that may choose new targets is one the old
    # parser refuses, CR 707.10c)
    (
        re.compile(
            r"\b([Cc]ounter (?:up to one )?)target activated or triggered (abilit(?:y|ies))\b"
        ),
        r"\1target \2",
        None,
    ),
    # "counter target spell, activated ability, or triggered ability", "target
    # spell or ability": any object on the stack
    (
        re.compile(
            r"\btarget spell(?:, activated ability, or triggered ability| or ability"
            r"| or activated or triggered ability)\b"
        ),
        "target spell",
        _or_ability,
    ),
    # "exile target card from an opponent's graveyard": the old parser's "in an
    # opponent's graveyard", a card there whose controller is its owner (the
    # engine sets a card's controller to its owner off the battlefield)
    (
        re.compile(r"\b(target (?:[\w-]+ ){0,3}cards? )from an opponent's graveyard\b"),
        r"\1in an opponent's graveyard",
        None,
    ),
    # "up to two target creatures each get +2/+2": "each" adds nothing (CR 608.2c)
    (re.compile(r"\b(\w+s) each (get|gain|have)\b"), r"\1 \2", None),
    # "draw two additional cards": drawing is drawing, however many before
    (re.compile(r"\b(draws?) an additional card\b"), r"\1 a card", None),
    (re.compile(r"\b(draws?) (\S+) additional cards\b"), r"\1 \2 cards", None),
    # "until the end of your next turn" lasts one turn longer than "until your next turn"
    (re.compile(r"\buntil the end of your next turn\b"), "until your next turn", _end_of_next_turn),
    # "that creature also gains trample": "also" only says there was something before
    (re.compile(r"\balso (gets?|gains?|has|have|loses?|deals?)\b"), r"\1", None),
    # "he connives", "damage that would be dealt to him": a card's pronoun is the card
    (re.compile(r"\b(?:he|she|him)\b", re.IGNORECASE), "this", None),
    # "equipped creature gets +1/+0, has "...": a list, as "gets ... and has ..." - not
    # when an item has its own condition ("gets +2/+0, gains trample if it's red"),
    # which the "and" would stretch over the whole list; a condition opening the
    # sentence ("As long as ..., this gets +2/+2, has flying") covers the list whole
    (
        re.compile(
            r"^((?:[Aa]s long as [^,]+, )?)(?!.*\b(?:if|unless|as long as)\b)(.*?)\b(gets? [+-]\S+), (has|gains?) "
        ),
        r"\1\2\3 and \4 ",
        None,
    ),
    # "you lose the game": the old parser reads only the winning; the engine has both
    (
        re.compile(r"\b(lose|loses) the game\b"),
        lambda m: ("win" if m.group(1) == "lose" else "wins") + " the game",
        _loses_the_game,
    ),
    # "shuffle it into its owner's library" is "its owner shuffles it into their library"
    (
        re.compile(
            r"\bshuffle (it|this|that card|that creature|that permanent) into its owner's library\b"
        ),
        r"its owner shuffles \1 into their library",
        None,
    ),
    # "creatures you control named this": the card's name, as the old parser has it
    (re.compile(r"\bnamed this\b"), "named CARDNAME", None),
    # "target creature you control other than this", "a blue permanent other than
    # this", "all creatures other than this": "another target creature you
    # control", "another blue permanent", "all other creatures"
    (
        re.compile(
            r"\b(?P<det>[Tt]arget|[Aa]n?|[Aa]ll|[Ee]ach) (?P<what>(?:[\w/+-]+ ){0,4}?[\w/+-]+)"
            r" other than (?:this|CARDNAME)"
            r"(?: (?:creature|permanent|equipment|vehicle|artifact|enchantment|land|aura))?\b"
        ),
        _other_than_this,
        None,
    ),
    # "can't be blocked except by creatures with flying" / "... except by black
    # creatures": the same as "can't be blocked by creatures without flying" /
    # "... by nonblack creatures" (CR 509.1b), which the old parser reads
    (
        re.compile(
            r"\bcan't be blocked (?P<when>this turn )?except by (?:creatures with (?P<kw>\w+(?: or \w+)?)"
            r"|(?P<quality>white|blue|black|red|green|artifact|legendary) creatures)\b(?! and| or|,)"
        ),
        _blockable_only,
        None,
    ),
    # "you may play it this turn without paying its mana cost": the same words in
    # the order the old parser reads them ("... without paying its mana cost this turn")
    (
        re.compile(
            r"\b((?:play|cast) (?:it|them|that card|those cards|the exiled card|that spell))"
            r" this turn (without paying (?:its|their) mana costs?)\b"
        ),
        r"\1 \2 this turn",
        None,
    ),
    # "You control enchanted creature" (Control Magic): the Aura's static control
    # change (CR 613.1b), which is the old parser's static "gain control of
    # enchanted creature" - the engine applies it while the Aura is on the battlefield
    (
        re.compile(r"^[Yy]ou control enchanted (creature|permanent|artifact|land|planeswalker)\b"),
        r"Gain control of enchanted \1",
        None,
    ),
    # "amass Zombies 2" is the Oracle wording of the older "amass 2" (CR 701.47d);
    # the token is a black [subtype] Army (CR 701.47a)
    *(
        (re.compile(rf"\b([Aa]mass) {plural} (\d+)\b"), _amass, _amassed(single))
        for plural, single in (
            ("Zombies", "Zombie"),
            ("Orcs", "Orc"),
            ("Goblins", "Goblin"),
            ("Slivers", "Sliver"),
        )
    ),
    # "you may cast that card for as long as it remains exiled": the old parser
    # keeps no duration on a permission to play (the engine plays the card as the
    # instruction resolves), and none is the exact reading here - once the card
    # leaves exile it is a new object the permission doesn't name (CR 400.7)
    (
        re.compile(
            r"\b((?:play|cast)\b.*?) for as long as (?:it|they|that card|those cards) remains? exiled\b"
        ),
        r"\1 this turn",
        _while_exiled,
    ),
    # "create a tapped 2/2 black Zombie creature token" is "... token that's tapped"
    (re.compile(r"\bcreate (a|an) tapped (.+? token)\b"), r"create \1 \2 that's tapped", None),
    (re.compile(r"\bcreate (\S+) tapped (.+? tokens)\b"), r"create \1 \2 that are tapped", None),
    # "create a number of Treasure tokens equal to its power" is "create X Treasure
    # tokens, where X is its power" - unless the words already have an X of their own
    (
        re.compile(r"^(?!.*\b[xX]\b)(.*?)\ba number of (.+?) equal to (.+)$"),
        r"\1X \2, where X is \3",
        None,
    ),
)


def _damage_to_both(m: re.Match) -> list[Effect] | None:
    """ "deals 2 damage to each opponent and each creature they control", "each
    creature with flying and each player": one damage event to the objects of
    one half and the players of the other (CR 120.3, dealt at once), which the
    engine's DAMAGE does when it carries both a filter and players. ``None``
    unless one half is players only and the other objects only."""
    a, b = m.group("a"), m.group("b")
    if re.search(r"\b(?:and|or|that|unless|if|for|equal|where)\b", a) or re.search(
        r"\b(?:unless|if|for each|equal|where|then)\b", b
    ):
        return None
    if a == "opponent":
        b = re.sub(r"\bthey control\b", "your opponents control", b)
    elif re.search(r"\bthey\b", b):
        return None
    lead = f"{m.group('src')} {m.group('verb')} {m.group('n')} damage to each"
    first, second = old_read(f"{lead} {a}."), old_read(f"{lead} {b}.")
    if not first or not second or len(first) != 1 or len(second) != 1:
        return None
    first, second = first[0], second[0]
    if first.kind is not EffectKind.DAMAGE or second.kind is not EffectKind.DAMAGE:
        return None
    if first.amount != second.amount or first.children or second.children:
        return None
    halves = sorted((first, second), key=lambda e: e.players is None)
    players, objects = halves
    if (
        players.targets is not None
        or players.players is None
        or objects.players is not None
        or objects.targets is None
        or objects.targets.includes_players
        or objects.is_targeted
        or players.is_targeted
    ):
        return None
    return [dataclasses.replace(objects, players=players.players)]


#: a count the old parser reads, put in place of an amount it can't, then
#: swapped for the engine's value for that amount (Ouphe: a creature type no
#: amount phrase is about)
_SENTINEL_COUNT, _SENTINEL_EACH = "the number of Ouphes you control", "for each Ouphe you control"
_OWN_SPELL = r"(?:this spell|this creature|this card|this)"


def _amount_values():
    from mtgfish.rules.kernel.query import PlayerScope, Value, ValueKind

    opponents = Value(
        kind=ValueKind.PLAYER_COUNT, players=PlayerFilter(scope=PlayerScope.EACH_OPPONENT)
    )
    colours = Value(kind=ValueKind.COLORS_OF_MANA_SPENT)
    return (
        # CR 702.125b: players who have left aren't counted (the engine's PLAYER_COUNT)
        (re.compile(r"\bthe number of opponents you have\b"), _SENTINEL_COUNT, opponents),
        (re.compile(r"\bfor each opponent you have\b"), _SENTINEL_EACH, opponents),
        # CR 702.44a's count (converge): the colours of mana spent on the source,
        # which the engine carries from the spell to the permanent
        (
            re.compile(rf"\bthe number of colors of mana spent to cast {_OWN_SPELL}\b"),
            _SENTINEL_COUNT,
            colours,
        ),
        (
            re.compile(rf"\bfor each color of mana spent to cast {_OWN_SPELL}\b"),
            _SENTINEL_EACH,
            colours,
        ),
        # "gets +2/+2 for each Aura attached to it": the Auras (Equipment) on the
        # one object the effect is about - this, or the creature it enchants or
        # equips; "for each Equipment attached to this creature": on the source
        (
            re.compile(
                r"\bfor each (?P<a>[Aa]ura|[Ee]quipment)(?: and (?P<b>[Aa]ura|[Ee]quipment))?"
                r" attached to (?P<to>it|this creature|this)\b(?! other than)"
            ),
            _SENTINEL_EACH,
            _attached_count,
        ),
    )


def _attached_count(e, m: re.Match):
    from mtgfish.rules.kernel.query import ObjectFilter, Value, ValueKind

    kinds = tuple(k.capitalize() for k in (m.group("a"), m.group("b")) if k)
    if m.group("to") == "it":
        t = e.targets
        one = t is not None and (
            t.source_only
            or (t.has_attached is not None and t.has_attached.source_only and not t.types_all)
        )
        if not one:
            return None
        host = t
    else:
        host = ObjectFilter(source_only=True)
    return Value(kind=ValueKind.COUNT, filter=ObjectFilter(subtypes_any=kinds, attached_to=host))


def _swap_value(v, new):
    """``v`` with every count of Ouphes in it replaced by ``new``."""
    from mtgfish.rules.kernel.query import ValueKind

    if v is None:
        return v
    if (
        v.kind is ValueKind.COUNT
        and v.filter is not None
        and "Ouphe" in (v.filter.subtypes_any + v.filter.subtypes_all)
    ):
        return new
    if v.operands:
        return dataclasses.replace(v, operands=tuple(_swap_value(o, new) for o in v.operands))
    return v


def _amount_swapped(words: str):
    """The reading of ``words`` with an amount the old parser doesn't read (see
    ``_amount_values``) read as the engine's value for it. ``_NOT_THIS`` when
    there is no such amount."""
    if "Ouphe" in words or "ouphe" in words:
        return _NOT_THIS
    # "for each color of mana spent to cast it" is the card's own spell only on
    # its own enters line; in "whenever you cast a spell" it is that spell
    words2 = re.sub(r"(\bthis enters\b.*\bspent to cast) it\b", r"\1 this", words)
    for rx, sentinel, value in _amount_values():
        m = rx.search(words2)
        if m is None:
            continue
        effects = old_read_rephrased(words2[: m.start()] + sentinel + words2[m.end() :])
        if effects is None:
            return None

        def swapped(e, value=value, m=m):
            if not e.amount and not e.amount2:
                return e
            new = value(e, m) if callable(value) else value
            if new is None:
                return e
            return dataclasses.replace(
                e, amount=_swap_value(e.amount, new), amount2=_swap_value(e.amount2, new)
            )

        effects = _remap(effects, swapped)
        if "Ouphe" in repr(effects):
            return None
        return effects
    return _NOT_THIS


#: "half the number of Zombies you control, rounded down", "half X damage,
#: rounded up", "you lose half your life, rounded up"
_HALF = re.compile(r"\bhalf (?:of )?(?P<inner>[^,.]+?), rounded (?P<dir>up|down)\b(?:,(?= to\b))?")


def _halved(words: str):
    """CR 107.1a: a half rounded as the card says, the engine's HALF_ROUNDED_UP /
    _DOWN of the amount read without "half". Only a sentence with one amount,
    so the half can't land on another. ``_NOT_THIS`` when there is no half."""
    from mtgfish.rules.kernel.query import Value, ValueKind

    m = _HALF.search(words)
    if m is None:
        return _NOT_THIS
    inner = m.group("inner")
    if re.match(r"(?:their|that player's|his or her|its controller's) life\b", inner):
        # "each opponent loses half their life": the engine's life total takes the
        # largest of the players named, not each one's own
        return None
    rest = words[: m.start()] + inner + words[m.end() :]
    rest = re.sub(r"\b([Yy]ou) lose your life\b", r"\1 lose life equal to your life total", rest)
    effects = old_read_rephrased(rest)
    if effects is None:
        return None
    amounts = [
        n
        for e in effects
        for n in e.walk()
        if n.amount is not None and n.amount.kind is not ValueKind.CONSTANT
    ]
    if len(amounts) != 1:
        return None
    kind = ValueKind.HALF_ROUNDED_UP if m.group("dir") == "up" else ValueKind.HALF_ROUNDED_DOWN
    target = amounts[0]

    def halve(e):
        if e is target or (
            e.kind is target.kind and e.amount == target.amount and e.text == target.text
        ):
            return dataclasses.replace(e, amount=Value(kind=kind, operands=(e.amount,)))
        return e

    return _remap(effects, halve)


_NOT_THIS = object()

#: "shuffle your graveyard into your library", "each player shuffles their
#: hand and graveyard into their library"
_SHUFFLE_GY = re.compile(
    r"\b(?:(?P<each>[Ee]ach player) shuffles their|(?P<you>[Ss]huffle) your)"
    r" (?P<what>hand and graveyard|graveyard and hand|graveyard) into (?:their|your) library\b"
)


def _shuffle_graveyard(words: str):
    """CR 701.24a: shuffling a graveyard (and a hand) into a library is putting
    those cards into it and shuffling it, which the old parser reads from "put
    all cards from your graveyard into your library, then shuffle". ``_NOT_THIS``
    when the wording isn't there."""
    from mtgfish.rules.kernel.query import ControllerRelation, PlayerScope

    m = _SHUFFLE_GY.search(words)
    if m is None:
        return _NOT_THIS
    hand = "hand" in m.group("what")

    def zoned(e):
        t = e.targets
        if (
            hand
            and e.kind is EffectKind.MOVE_ZONE
            and t is not None
            and t.zones == frozenset({Zone.GRAVEYARD})
        ):
            return dataclasses.replace(
                e, targets=dataclasses.replace(t, zones=frozenset({Zone.HAND, Zone.GRAVEYARD}))
            )
        return e

    if m.group("you"):
        put = "Put" if m.group("you")[0] == "S" else "put"
        effects = old_read_rephrased(
            words[: m.start()]
            + f"{put} all cards from your graveyard into your library, then shuffle"
            + words[m.end() :]
        )
        moves = [
            n
            for e in effects or ()
            for n in e.walk()
            if n.kind is EffectKind.MOVE_ZONE
            and n.targets is not None
            and n.targets.zones == frozenset({Zone.GRAVEYARD})
        ]
        if effects is None or len(moves) != 1:
            return None
        return _remap(effects, zoned)
    # "Each player shuffles their hand and graveyard into their library, then
    # draws seven cards" (Timetwister): every graveyard into its owner's library
    # (CR 400.3), each library shuffled, then the rest for each player
    whole = re.fullmatch(
        r"[Ee]ach player shuffles their [a-z ]+ into their library(?:,? then (?P<rest>[^.,]+))?\.?",
        words.strip(),
    )
    if whole is None:
        return None
    base = old_read("Put all cards from your graveyard into your library, then shuffle.")
    if base is None:
        return None
    each = PlayerFilter(scope=PlayerScope.EACH_PLAYER)

    def everyone(e):
        e = zoned(e)
        if e.kind is EffectKind.MOVE_ZONE and e.targets is not None:
            return dataclasses.replace(
                e, targets=dataclasses.replace(e.targets, owner=ControllerRelation.ANY)
            )
        if e.kind is EffectKind.SHUFFLE:
            return dataclasses.replace(e, players=each)
        return e

    effects = _remap(base, everyone)
    if whole.group("rest"):
        rest = old_read_rephrased(f"Each player {whole.group('rest')}.")
        if rest is None:
            return None
        effects = effects + list(rest)
    return effects


#: an amount the old parser can't count, after the instruction it sizes:
#: "you gain life equal to your speed", "it deals damage equal to that spell's
#: mana value to any target", "draw cards equal to the number of ...", "gets
#: +1/+1 for each ...": (pattern, the instruction with X for the amount)
_AMOUNT_UNREAD = (
    (
        re.compile(
            r"(?is)(?P<subj>.*?\b)(?P<verb>gain|gains|lose|loses) life equal to (?P<val>[^,.]+?)\.?"
        ),
        r"\g<subj>\g<verb> X life",
    ),
    (
        re.compile(
            r"(?is)(?P<subj>.*?\b)(?P<verb>deal|deals) damage equal to (?P<val>[^,.]+?) to (?P<to>[^,.]+?)\.?"
        ),
        r"\g<subj>\g<verb> X damage to \g<to>",
    ),
    (
        re.compile(
            r"(?is)(?P<subj>.*?\b)(?P<verb>deal|deals) damage to (?P<to>[^,.]+?) equal to (?P<val>[^,.]+?)\.?"
        ),
        r"\g<subj>\g<verb> X damage to \g<to>",
    ),
    (
        re.compile(
            r"(?is)(?P<subj>.*?\b)(?P<verb>draw|draws|mill|mills) cards equal to (?P<val>[^,.]+?)\.?"
        ),
        r"\g<subj>\g<verb> X cards",
    ),
    (
        re.compile(
            r"(?is)(?P<subj>(?:.*? )?)(?P<verb>creates?) a number of (?P<what>[^,.]*?\btokens\b[^,.]*?)"
            r" equal to (?P<val>[^,.]+?)\.?"
        ),
        r"\g<subj>\g<verb> X \g<what>",
    ),
)


#: "gets +1/+1 for each ...", "gains 2 life for each ...", "deals 1 damage to ...
#: for each ...": (pattern, the instruction with X) when the count is unread
_FOR_EACH_UNREAD = (
    re.compile(
        r"(?is)(?P<subj>.*?\b(?:gets?|get)) (?P<p>[+-]\d+)/(?P<t>[+-]\d+) for each (?P<val>[^,.]+?)"
        r"(?P<tail> until end of turn)?\.?"
    ),
    re.compile(
        r"(?is)(?P<subj>.*?\b(?:gain|gains|lose|loses)) (?P<n>\d+) life for each (?P<val>[^,.]+?)\.?"
    ),
    re.compile(
        r"(?is)(?P<subj>.*?\b(?:deal|deals)) (?P<n>\d+) damage to (?P<to>[^,.]+?) for each (?P<val>[^,.]+?)\.?"
    ),
    re.compile(r"(?is)(?P<subj>.*?\b(?:draw|draws)) (?P<card>a card) for each (?P<val>[^,.]+?)\.?"),
    re.compile(
        r"(?is)(?P<subj>(?:.*? )?creates?) an? (?P<token>[^,.]*?\btoken)(?P<tail>\b[^,.]*?)"
        r" for each (?P<val>[^,.]+?)\.?"
    ),
    re.compile(r"(?is)(?P<subj>)(?P<clue>investigate) once for each (?P<val>[^,.]+?)\.?"),
)

#: "for each spell you've cast this turn, create a 1/2 ... token": the same as
#: "create a 1/2 ... token for each spell you've cast this turn"
_EACH_FIRST = re.compile(
    r"(?is)for each (?P<val>[^,.]+), (?P<body>create an? [^,.]*?\btoken\b[^,.]*?)\.?"
)


def _for_each_unread(words: str) -> list[Effect] | None:
    """The instruction read with X for a "for each" count the old parser can't
    count, the count kept as a placeholder."""
    text = words.strip()
    if re.search(r"\bX\b", text):
        return None
    for pattern in _FOR_EACH_UNREAD:
        m = pattern.fullmatch(text)
        if not m or re.search(r"\btargets?\b", m.group("val")):
            continue
        g = m.groupdict()
        if g.get("p") is not None:

            def x(v: str) -> str:
                return v[0] + ("X" if v[1:] != "0" else "0")

            instruction = f"{g['subj']} {x(g['p'])}/{x(g['t'])}{g.get('tail') or ''}"
        elif g.get("token") is not None:
            instruction = f"{g['subj']} X {g['token']}s{g['tail']}"
        elif g.get("clue") is not None:
            instruction = "create X Clue tokens"
        elif g.get("to") is not None:
            instruction = f"{g['subj']} X damage to {g['to']}"
        elif g.get("card") is not None:
            instruction = f"{g['subj']} X cards"
        else:
            instruction = f"{g['subj']} X life"
        if _refers_back(instruction):
            return None
        body = old_read(instruction + ".")
        if body is None:
            continue
        return list(body) + [placeholder("amount", "for each " + g["val"])]
    return None


def _amount_unread(words: str) -> list[Effect] | None:
    """The instruction read with X for an amount the old parser can't count, the
    amount kept as a placeholder (it does nothing until read)."""
    text = words.strip()
    for pattern, repl in _AMOUNT_UNREAD:
        m = pattern.fullmatch(text)
        if not m or re.search(r"\bX\b", text):
            continue
        val = m.group("val")
        if re.search(r"\btargets?\b", val):
            continue  # a target inside the amount must be chosen: not a placeholder's to hide
        if old_read(f"you gain life equal to {val}.") is not None:
            continue  # the old parser counts it: the trouble is elsewhere
        instruction = m.expand(repl).rstrip(".")
        if _refers_back(instruction):
            return None
        body = old_read(instruction + ".")
        if body is None:
            continue
        return list(body) + [placeholder("amount", "equal to " + val)]
    return None


#: an instruction naming something an earlier sentence chose: "this deals X
#: damage to that player", "exile the top X cards of their library"
_BACK_REFERENCE = re.compile(r" that (?!much\b|many\b)\w+| those \w+| this way | (?:their|its) \w+")


def _refers_back(instruction: str) -> bool:
    """Read alone, such an instruction has nothing to name: the mesh's reading of
    the whole ability binds it, and a placeholder for the sentence keeps it."""
    return bool(_BACK_REFERENCE.search(f" {instruction} "))


#: an instruction with X, then its definition: "..., where X is ..."
_WHERE_TAIL = re.compile(r"(?is)(?P<body>[^,]*?\bX\b[^.]*?),? where X is [^.]+?\.?")


_EOT_VERB = r"(?:becomes?|gets?|gains?|has|have|loses?|lose|is|are)"
_EOT_LIST = re.compile(
    r"(?is)until end of turn, (?P<subj>(?:up to [a-z]+ )?target [^,.\"]+?|this(?: [a-z]+)?|it|they"
    r"|(?:enchanted|equipped|that) [a-z]+|(?:each|all|other|each other)? ?[^,.\"]*?creatures? you control)"
    rf"(?: each)? (?P<verbs>{_EOT_VERB}\b.+?)\.?"
)
_EOT_NEXT = re.compile(rf",? and (?={_EOT_VERB}\b)|, (?={_EOT_VERB}\b)")


def _until_eot_list(words: str) -> list[Effect] | None:
    """ "Until end of turn, this becomes a Dragon, gets +5/+3, and gains flying and
    trample": each verb read as its own sentence about the same object. They
    begin and end together, in the order written, so the reading is the same
    (CR 611.2a, 613.7)."""
    m = _EOT_LIST.fullmatch(words.strip())
    if m is None or re.search(r"\bX\b|\bif\b", m["verbs"]):
        return None
    parts = _EOT_NEXT.split(m["verbs"])
    if len(parts) < 2 and m["subj"].lower().startswith("this"):
        return None
    joined = []
    for part in parts:
        if joined and re.fullmatch(r"loses? all abilities", joined[-1]) and part.startswith("gain"):
            joined[-1] += " and " + part  # the parser reads these two as one (CR 613.1f)
        else:
            joined.append(part)
    parts = joined
    subj = m["subj"]
    low = subj.lower()
    if low.startswith("up to") and not low.startswith("up to one"):
        again = "those creatures"
    elif "target" in low:
        again = "it"
    else:
        again = subj
    parts = [re.sub(r"^(?:is|are)(?= an? )", "becomes", part) for part in parts]
    said = [f"{again if n else subj} {part} until end of turn." for n, part in enumerate(parts)]
    effects = old_read(" ".join(w[0].upper() + w[1:] for w in said))
    if effects is not None:
        return effects
    said, held = [], []
    for n, part in enumerate(parts):
        who = again if n else subj
        if re.match(r"becomes? ", part):
            # a named kind, not a reading: a stand-in keeps "it" bound to its object
            kind = placeholder("effect", f"{who} {part} until end of turn")
            if kind.rule.startswith(PHRASE_PREFIX):
                return None
            held.append(kind)
            part = ("get" if part.startswith("become ") else "gets") + f" +97/+{97 + len(held)}"
        said.append(f"{who} {part} until end of turn.")
    effects = old_read(" ".join(w[0].upper() + w[1:] for w in said))
    if effects is None:
        return None

    def named(e):
        if e.kind is EffectKind.MODIFY_PT and getattr(e.amount, "constant", None) == 97:
            return held[e.amount2.constant - 98]
        return e

    return _remap(effects, named)


_SUBJECT = re.compile(
    r"(?is)(?P<pre>(?:until end of turn, )?)(?P<subj>[^.:\"]+?)"
    r" (?P<pred>(?:gets?|gains?|has|have|loses?|becomes?|can't|don't|doesn't) .+?)\.?"
)
#: subjects that aren't objects: a player, or words standing for something else
_NOT_OBJECTS = re.compile(
    r"(?i)^(?:(?:each|target|any|every|that|the|your|an?|its|their|this|another|attacking|defending|enchanted|active|next|other|all"
    r"|monarch|chosen|two|three|up to [a-z]+|any number of)\b ?)*(?:[a-z' ]*'s? )?"
    r"(?:players?|opponents?|controllers?|owners?|you|teammates?|they|it|this|who|that|those|he|she)\b(?: who .*)?$"
    r"|^(?:you|they|it|its|this|that|those|if|then|when|whenever|at|as|until|for|may|instead|spells?|this [a-z]+)\b"
)
_PLURAL_VERB = re.compile(r"(?i)^(?:get|gain|have|lose|become|can't|don't) ")
UNREAD_SUBJECT = "Unread subject"


def _ouphes_unread(effects: list[Effect], held: Effect) -> list[Effect] | None:
    """A reading made with Ouphes standing in for a noun phrase: their filter
    becomes one that matches nothing, beside the placeholder for the phrase."""
    found = []

    def swap(e):
        f = e.targets
        if f is None or "Ouphe" not in (*f.subtypes_any, *f.subtypes_all):
            return e
        found.append(e)
        return dataclasses.replace(
            e, targets=dataclasses.replace(f, subtypes_any=(UNREAD_SUBJECT,), subtypes_all=())
        )

    effects = _remap(effects, swap)
    if not found or "Ouphe" in repr(effects):
        return None
    return [*effects, held]


def _subject_unread(words: str) -> list[Effect] | None:
    """What happens is read, who it happens to is the placeholder: "creatures you
    control that are enchanted or equipped get +1/+1 and have flying". Read with
    Ouphes for the noun phrase, whose filter is then one that matches nothing."""
    if "ouphe" in words.lower():
        return None
    m = _SUBJECT.fullmatch(words.strip())
    if m is None:
        return None
    subj, low = m["subj"], m["subj"].lower()
    if _NOT_OBJECTS.search(low) and not re.match(
        r"this(?: [a-z]+)? and (?:each other|other|another|up to) ", low
    ):
        return None
    if re.search(
        r"^(?:and|or)\b| - |\b(?:when|whenever|during|at the|as long as|as though|can|didn't)\b",
        low,
    ):
        return None  # a trigger, a time or another verb, not only a noun phrase
    many = re.match(r"(one or more|any number of|up to [a-z]+(?: other)?|two|three) target\b", low)
    if many is not None:
        stand_in = f"{many.group(1)} target Ouphes" if "one" != low.split()[-1] else "target Ouphe"
        if low.startswith("up to one"):
            stand_in = "up to one target Ouphe"
    elif re.match(r"(?:another )?target\b", low):
        stand_in = "target Ouphe"
    elif low.startswith("each ") or re.match(r"the (?:last )?chosen [a-z]+$", low):
        stand_in = "Ouphes" if low.endswith("s") and low.startswith("the") else "each Ouphe"
    elif _PLURAL_VERB.match(m["pred"]):
        stand_in = "Ouphes"
    else:
        return None
    # a phrase that isn't one noun phrase: another verb, a choice, an amount
    if re.search(r"\b(?:if|then|may|chooses?|deals?|gets?|gains?|equal|for each|x)\b", low):
        return None
    singular = stand_in in ("target Ouphe", "each Ouphe", "up to one target Ouphe")
    probe = "gains flying" if singular else "gain flying"
    if old_read(f"{subj} {probe} until end of turn.") is not None:
        return None  # the subject reads: the trouble is elsewhere
    effects = old_read_rephrased(f"{m['pre']}{stand_in} {m['pred']}.")
    if effects is None:
        return None
    return _ouphes_unread(effects, placeholder("subject", subj))


#: a duration the old parser doesn't know: "until its controller's next untap
#: step", "for as long as this Saga remains on the battlefield" (CR 611.2a-b)
_DURATION_TAIL = re.compile(
    r"(?is)(?P<body>[^\".]*\b(?:gets?|gains?|has|have|loses?|becomes?|can't|doesn't|don't)\b[^\".]*?)"
    r",? (?P<dur>(?:until (?!end of turn|your next turn)|for as long as |for the rest of )[^\".]+?)\.?"
)


def _duration_unread(words: str) -> list[Effect] | None:
    """The effect read as lasting until end of turn, and its real duration kept
    as a placeholder."""
    m = _DURATION_TAIL.fullmatch(words.strip())
    if m is None or re.search(r"\b(?:until|as long as)\b", m["body"]):
        return None
    effects = old_read_rephrased(f"{m['body']} until end of turn.")
    if effects is None:
        return None
    leaves = [n for e in effects for n in e.walk() if not n.children]
    if not any(getattr(n, "duration", 0) == int(Duration.END_OF_TURN) for n in leaves):
        return None
    return [*effects, placeholder("duration", m["dur"])]


#: what an instruction does something to: "return to its owner's hand each
#: creature that player controls with power greater than ..."
_OBJECT_VERBS = (
    (
        re.compile(
            r"(?is)(?P<pre>(?:you may )?return) (?P<to>to (?:its owner's hand|their owners' hands|their owner's hand)) (?P<obj>[^,.\"]+?)\.?"
        ),
        "{pre} {obj} {to}.",
    ),
    (
        re.compile(
            r"(?is)(?P<pre>(?:you may )?(?:return|put)) (?P<obj>[^,.\"]+?)"
            r" (?P<to>(?:from (?:your|a|their|its owner's|an opponent's) (?:graveyard|hand|library) )?"
            r"(?:to|onto|into) (?:its owner's hand|their owners' hands|your hand|the battlefield)[^,.\"]*?)\.?"
        ),
        "{pre} {obj} {to}.",
    ),
    (
        re.compile(
            r"(?is)(?P<pre>(?:you may )?(?:destroy|exile|tap|untap|sacrifice|goad|regenerate)) (?P<obj>[^,.\"]+?)\.?"
        ),
        "{pre} {obj}.",
    ),
)


#: words in a noun phrase that belong to something else: a second instruction,
#: a time, an amount, a choice
_MORE_THAN_AN_OBJECT = re.compile(
    r"\b(?:if|then|may|chooses?|or have|unless|instead|until|during|for each|with (?:a number of|[a-z]+) [a-z]+ counters? on (?:it|them) equal"
    r"|(?:and|or) (?:put|exile|return|destroy|tap|untap|sacrifice|draw|create)s?"
    r"|(?:and|or) (?:this|it|you|they|that player) [a-z]+s?|deals?)\b"
)


def _object_unread(words: str) -> list[Effect] | None:
    """What is done is read, what it is done to is the placeholder: "exile a
    creature with the greatest power among creatures target opponent controls".
    As with an unread subject, Ouphes stand in for the noun phrase."""
    text = words.strip()
    if "ouphe" in text.lower():
        return None
    for pattern, form in _OBJECT_VERBS:
        m = pattern.fullmatch(text)
        if m is None:
            continue
        g = m.groupdict()
        obj, low = g["obj"], g["obj"].lower()
        if _MORE_THAN_AN_OBJECT.search(low):
            return None
        card = " card" if re.search(r"\bcards?\b", low.split(" with ")[0]) else ""
        many = re.match(
            r"(one or more|any number of|up to (?:two|three|four|x)|two|three|x) (other )?target\b",
            low,
        )
        if many is not None:
            stand_in = f"{many.group(1)} target Ouphe{card}s"
        elif re.match(r"up to one (?:other )?target\b", low):
            stand_in = f"up to one target Ouphe{card}"
        elif re.match(r"(?:another )?target\b", low):
            stand_in = f"target Ouphe{card}"
        elif re.match(r"(?:each|the chosen)\b", low):
            stand_in = f"each Ouphe{card}"
        elif re.match(r"all\b", low):
            stand_in = f"all Ouphe{card}s" if card else "all Ouphes"
        elif re.match(r"(?:an?|another)\b", low):
            stand_in = f"an Ouphe{card}"
        else:
            return None
        effects = old_read(form.format(**{**{k: v or "" for k, v in g.items()}, "obj": stand_in}))
        if effects is None:
            return None
        return _ouphes_unread(effects, placeholder("object", obj))
    return None


#: "have this become a 3/3 Vampire", "have you draw a card": what "you may have"
#: asks for, said as the thing itself (CR 608.2d: the choice is the "may")
_HAVE = re.compile(
    r"(?is)(?P<may>(?:you may |then )?)have (?P<subj>this(?: [a-z]+)?|it|you|that creature|(?:up to [a-z]+ |another )?target [^,.\"]+?|[^,.\"]+? you control)"
    r" (?P<verb>become|gain|get|draw|lose|deal|fight|enter|assign|explore|connive) (?P<rest>.+?)\.?"
)
_ADDITIONAL_PT = re.compile(r"(?i)\b(gets?) an additional ([+-]\d+/[+-]\d+)")
_PT_AND_KEYWORDS = re.compile(
    r"(?i)\b(?P<v>has|have) (?P<pt>base power and toughness \d+/\d+)(?:, | and |, and )(?P<kw>(?!has\b|have\b|is\b|are\b|gains?\b|loses?\b|gets?\b|becomes?\b)[a-z, ]+?)(?=\.?$| until end of turn)"
)
_TURN_LAST = re.compile(
    rf"(?is)(?P<list>[^,.\"]+? {_EOT_VERB}\b[^.\"]*\bbecomes? [^.\"]+?|[^,.\"]+? becomes? [^.\"]+?) until end of turn\.?"
)


#: "as long as this creature is renowned, it has menace": what "it" is, said
#: outright, for a condition the old parser's own binding can't see through
_IT_IS = re.compile(
    r"(?is)(?P<lead>as long as (?:[^,]*? )??(?P<it>this(?: (?:creature|permanent|artifact|enchantment|land|vehicle|spacecraft))?|enchanted [a-z]+|equipped creature)\b[^,]*, )it (?=\w)"
)
#: "as long as you control exactly one creature, that creature gets ...": the
#: creatures you control are then that one
_EXACTLY_ONE = re.compile(
    r"(?is)(?P<lead>as long as you control exactly one (?P<what>[a-z]+), )that (?P=what) (?P<verb>gets|has) (?P<rest>[^.]+)"
)


def _it_named(words: str) -> str:
    said = _IT_IS.sub(lambda m: f"{m['lead']}{m['it']} ", words)
    m = _EXACTLY_ONE.fullmatch(said.strip().rstrip("."))
    if m is not None:
        rest = re.sub(r"\band has\b", "and have", m["rest"])
        verb = "get" if m["verb"].lower() == "gets" else "have"
        said = f"{m['lead']}{m['what']}s you control {verb} {rest}."
    return said


def _said_otherwise(words: str) -> list[Effect] | None:
    """The same instruction in words the readers know."""
    text = words.strip()
    changed = _ADDITIONAL_PT.sub(r"\1 \2", text)  # it adds to what's there either way (CR 613.4c)
    changed = _PT_AND_KEYWORDS.sub(r"\g<v> \g<pt> and \g<v> \g<kw>", changed)
    m = _HAVE.fullmatch(changed)
    if m is not None:
        subj, verb = m["subj"], m["verb"]
        if subj.lower() != "you" and re.match(
            r"(?i)(?:this|it|that|another|target|up to one)\b", subj
        ):
            verb += "es" if verb.endswith(("ss",)) else "s"
        changed = f"{m['may']}{subj} {verb} {m['rest']}."
    if changed != text:
        effects = old_read_rephrased(changed)
        named = _named_sentence(changed) if effects is None else None
        return [named] if named is not None else effects
    m = _TURN_LAST.fullmatch(text)
    if m is not None and len(_EOT_NEXT.split(m["list"])) > 1:
        # "target creature becomes green and gets +1/+0 until end of turn"
        return _until_eot_list(f"until end of turn, {m['list']}.")
    return None


_STATIC_LIST = re.compile(
    r"(?is)(?P<lead>(?:as long as [^,]+, |during your turn, )?)"
    r"(?P<subj>(?!you\b|if\b|when|at\b|until\b)[^,.\"]+?)"
    r" (?P<verbs>(?:gets?|has|have|is|are|loses?|can't|isn't|doesn't)\b.+?)\.?"
)
_STATIC_VERB = r"(?:gets?|has|have|is|are|loses?|can't|isn't|aren't|doesn't|don't)"
_STATIC_NEXT = re.compile(rf",? and (?={_STATIC_VERB}\b)|, (?={_STATIC_VERB}\b)")


def _quoted_spans(text: str) -> list[tuple[int, int]]:
    return [m.span() for m in re.finditer(r"\"[^\"]*\"", text)]


def _static_list(words: str) -> list[Effect] | None:
    """A static ability's list of things true of one object: "this creature gets
    +1/+1, is black, and has "..."", each read as its own sentence (CR 604.1,
    613.1: each part applies in its own layer whichever sentence says it). A part
    that is a named kind stays one."""
    text = words.strip()
    if re.search(
        r"\buntil\b|\binstead\b|\bX\b|\btarget\b(?=[^\"]*$)", re.sub(r"\"[^\"]*\"", "", text)
    ):
        return None
    m = _STATIC_LIST.fullmatch(text)
    if m is None:
        return None
    verbs, spans = m["verbs"], _quoted_spans(m["verbs"])
    cuts = [c for c in _STATIC_NEXT.finditer(verbs) if not any(a < c.start() < b for a, b in spans)]
    if not cuts:
        return None
    parts, at = [], 0
    for c in cuts:
        parts.append(verbs[at : c.start()])
        at = c.end()
    parts.append(verbs[at:])
    if any(re.search(r"\bas long as\b", p) for p in parts):
        return None
    out: list[Effect] = []
    for part in parts:
        said = f"{m['subj']} {part}."
        effects = old_read_rephrased(said)
        if effects is None:
            kind = placeholder("effect", said)
            if kind.rule.startswith(PHRASE_PREFIX):
                return None
            effects = [kind]
        out.extend(effects)
    if m["lead"]:
        return _under_condition(m["lead"].strip(" ,"), out)
    return out


def _under_condition(lead: str, effects: list[Effect]) -> list[Effect] | None:
    """The effects under "as long as ..." or "during your turn" (CR 604.2), the
    condition the old parser's own when it reads it."""
    probe = old_read(f"{lead}, creatures you control get +1/+1.")
    if (
        probe
        and len(probe) == 1
        and probe[0].kind is EffectKind.CONDITIONAL
        and not probe[0].otherwise
    ):
        return [dataclasses.replace(probe[0], children=tuple(effects))]
    if probe is not None or not lead.lower().startswith("as long as "):
        return None
    probe = old_read(f"as long as {_PROBE_CONDITION}, creatures you control get +1/+1.")
    from mtgfish.rules.kernel.query import Condition, ConditionKind

    unread = Condition(kind=ConditionKind.UNPARSED, text=lead)
    return [dataclasses.replace(probe[0], condition=unread, children=tuple(effects))]


def old_read_rephrased(words: str) -> list[Effect] | None:
    """The old parser's reading, or that of a wording it knows that says the same;
    failing those, the instruction read with an amount it can't count left as a
    placeholder."""
    words = _it_named(re.sub(r"\bnon- (?=[A-Z])", "non-", words))
    effects = _rephrased(words)
    if effects is not None:
        return effects
    effects = _until_eot_list(words)
    if effects is not None:
        return effects
    for reader in (
        _said_otherwise,
        _static_list,
        _subject_unread,
        _object_unread,
        _duration_unread,
    ):
        effects = reader(words)
        if effects is not None:
            return effects
    first = _EACH_FIRST.fullmatch(words.strip())
    if first is not None:
        return old_read_rephrased(f"{first['body']} for each {first['val']}.")
    amount = _amount_unread(words)
    if amount is None:
        amount = _for_each_unread(words)
    if amount is not None:
        return amount
    m = _WHERE_TAIL.fullmatch(words.strip())
    if (
        m
        and not re.search(r"\btargets?\b", words[m.end("body") :])
        and not _refers_back(m.group("body"))
    ):
        # "draw X cards, where X is the greatest power among creatures you
        # controlled as you cast this": the instruction read without its X, which
        # ``finish`` binds from the same words (CR 107.3c) or, if the old parser
        # can't read the definition, keeps as an amount placeholder
        return old_read_rephrased(m.group("body"))
    return None


def _rephrased(words: str) -> list[Effect] | None:
    effects = old_read(words)
    if effects is not None:
        return effects
    if words[:1].islower():
        # the brick text is lower case, so a sentence's first word comes back so
        # ("vehicles you control have ..."): the old parser knows subtypes by case
        effects = old_read(words[:1].upper() + words[1:])
        if effects is not None:
            return effects
    m = re.fullmatch(
        r"(?P<who>.+?) blocks? (?:this|this creature|CARDNAME) this (?P<when>turn|combat) if able\.?",
        words.strip(),
    )
    if m:
        # "Target creature blocks this creature this turn if able": the block
        # requirement (CR 509.1c) the old parser makes of provoke, for the targets
        from mtgfish.parser import clauses

        stream = Stream.of(normalize(m.group("who")))
        spec, targeted = clauses.parse_target(stream)
        if spec is None or not targeted or not stream.done:
            return None
        return [
            Effect(
                kind=EffectKind.BLOCKS_SOURCE_IF_ABLE,
                targets=spec,
                is_targeted=True,
                duration=int(
                    Duration.END_OF_TURN if m.group("when") == "turn" else Duration.END_OF_COMBAT
                ),
                text=f"blocks this creature this {m.group('when')} if able",
            )
        ]
    m = re.fullmatch(
        r"(?P<src>.+?) (?P<verb>deals?) (?P<n>[^ ]+) damage to each (?P<a>[^.]+?) and each (?P<b>[^.]+?)\.?",
        words.strip(),
    )
    if m:
        merged = _damage_to_both(m)
        if merged is not None:
            return merged
    both = _loses_all_and(words)
    if both is not None:
        return both
    m = _SELF_DAMAGE.fullmatch(words.strip())
    if m:
        # "target creature deals damage to itself equal to its power" (Justice
        # Strike): the old parser's bite, the creature both source and recipient
        bite = old_read(f"{m.group('subj')} deals damage equal to its power to target creature.")
        if bite is not None:
            hits = [n for x in bite for n in x.walk() if n.kind is EffectKind.DAMAGE]
            if (
                len(hits) == 1
                and hits[0].damage_source is not None
                and hits[0].damage_source.remembered
            ):

                def itself(e):
                    if e.kind is EffectKind.DAMAGE:
                        return dataclasses.replace(
                            e, targets=ObjectFilter(remembered=True), is_targeted=False
                        )
                    return e

                return _remap(bite, itself)
    halved = _halved(words)
    if halved is not _NOT_THIS:
        return halved
    swapped = _amount_swapped(words)
    if swapped is not _NOT_THIS:
        return swapped
    shuffled = _shuffle_graveyard(words)
    if shuffled is not _NOT_THIS:
        return shuffled
    m = re.fullmatch(
        r"(?P<subj>.+?) can't block (?P<what>(?!(?:this|alone|unless|each|that|any|target|it|or|and|if|as|for|with|more)\b)[^,.]+?)\.?",
        words.strip(),
    )
    if m and not re.search(r"\b(?:unless|if|as long as|for as long as)\b", m.group("what")):
        # "This creature can't block creatures with power 2 or greater", "Cowards
        # can't block Warriors": the old parser's block prohibition with the
        # blocked creature as its counterpart (CR 509.1b), which it makes of
        # "can't block or be blocked by <creatures>" (Sneaky Homunculus); the
        # half kept is the block
        effects = old_read(f"{m.group('subj')} can't block or be blocked by {m.group('what')}.")
        if effects is None or len(effects) != 1 or effects[0].kind is not EffectKind.RESTRICTION:
            return None
        acts = [r.act.name for r in effects[0].restrictions]
        if acts != ["BLOCK", "BE_BLOCKED"] or effects[0].restrictions[0].counterpart is None:
            return None
        return [
            dataclasses.replace(
                effects[0],
                restrictions=effects[0].restrictions[:1],
                text=f"can't block {m.group('what')}",
            )
        ]
    m = re.search(r"\b[Cc]hoose an? (?P<non>(?:non\w+,? )*)card name\b", words)
    if m:
        # "As this enters, choose a card name" (Pithing Needle): the old parser's
        # choice of a quality, of a name - the engine records it (``chosenName``).
        # "nonland", "nonartifact, nonland" stay on it as a second keyword
        non = tuple(w.strip(",") for w in m.group("non").split())
        effects = old_read_rephrased(words[: m.start()] + "choose a card type" + words[m.end() :])

        def named(e):
            if e.kind is EffectKind.CHOOSE_QUALITY and e.keywords == ("card type",):
                return dataclasses.replace(e, keywords=("card name", *non), text=m.group(0))
            return e

        return None if effects is None else _remap(effects, named)
    m = re.search(r"\b[Cc]hoose a basic land type\b", words)
    if m:
        # "choose a basic land type": the old parser's choice of a land type,
        # narrowed to the basic ones (CR 205.3i) as a second keyword
        effects = old_read_rephrased(words[: m.start()] + "choose a land type" + words[m.end() :])

        def basic(e):
            if e.kind is EffectKind.CHOOSE_QUALITY and e.keywords == ("land type",):
                return dataclasses.replace(e, keywords=("land type", "basic"), text=m.group(0))
            return e

        return None if effects is None else _remap(effects, basic)
    m = re.fullmatch(r"[Cc]hoose (?P<what>target .+?)\.?", words.strip())
    if m and _CHOOSING:
        # "Choose target creature you control.": the old parser's DESIGNATE, the
        # one target chosen for what the next instructions do to "that creature"
        # (it makes the same of "Target creature you control deals damage ...")
        from mtgfish.parser import clauses

        stream = Stream.of(normalize(m.group("what")))
        spec, targeted = clauses.parse_target(stream)
        stream.skip_punct(".")
        if spec is None or not targeted or not stream.done:
            return None
        designated = clauses._designate(spec)
        if designated is None:
            return None
        return [dataclasses.replace(designated, text=_CHOSEN)]
    m = re.fullmatch(r"(?P<act>.+?),? twice\.?", words.strip())
    if m:
        # "investigate twice", "proliferate twice": the instruction, done two times
        once = old_read_rephrased(m.group("act"))
        if once is not None and len(once) == 1 and not once[0].children:
            return [once[0], once[0]]
        return None
    m = re.fullmatch(r"(?P<act>.+?),? X times\.?", words.strip())
    if m:
        # "investigate X times", "proliferate X times": the instruction repeated X
        # times (REPEAT, which the engine carries out); X as the old parser reads it
        once = old_read_rephrased(m.group("act"))
        x = old_read("draw X cards")
        if once is not None and len(once) == 1 and not once[0].children and x:
            return [
                Effect(
                    kind=EffectKind.REPEAT, amount=x[0].amount, children=(once[0],), text="X times"
                )
            ]
        return None
    m = re.search(r"\b(first|double) strike (counters?)\b", words)
    if (
        m
        and not re.search(r"\bdeathtouch counter", words)
        and not re.search(
            r"\b(?:first|double) strike counter.*\b(?:first|double) strike counter", words
        )
    ):
        # "put a double strike counter on target creature": a keyword counter
        # (CR 122.1b) the engine grants (KEYWORD_COUNTERS), read through the
        # old parser's one-word keyword counters and renamed
        name = f"{m.group(1)} strike"
        effects = old_read_rephrased(
            words[: m.start()] + f"deathtouch {m.group(2)}" + words[m.end() :]
        )

        def renamed(e):
            if e.counter_type == "deathtouch":
                e = dataclasses.replace(e, counter_type=name)
            if e.targets is not None and e.targets.has_counter == "deathtouch":
                e = dataclasses.replace(e, targets=dataclasses.replace(e.targets, has_counter=name))
            return e

        return None if effects is None else _remap(effects, renamed)
    m = _ENTERS_WITH.search(words)
    if m:
        # "return it to the battlefield with a +1/+1 counter on it" (Persist,
        # Feign Death, Rite of the Moth): the put onto the battlefield with its
        # counters, which the engine places as the permanent arrives (the put
        # executor's ``counter_type``); type and number as the old parser reads
        # them in "put N <type> counters on"
        put = old_read(
            f"Put {m.group('n')} {m.group('type')} {m.group('noun')} on target creature."
        )
        rest = old_read_rephrased(words[: m.start()] + m.group(1) + words[m.end() :])
        if not put or len(put) != 1 or put[0].kind is not EffectKind.ADD_COUNTERS or rest is None:
            return None
        bare = [
            n
            for e in rest
            for n in e.walk()
            if n.kind is EffectKind.PUT_ONTO_BATTLEFIELD and not n.counter_type
        ]
        if len(bare) != 1:
            return None

        def counted(e):
            if e.kind is EffectKind.PUT_ONTO_BATTLEFIELD and not e.counter_type:
                return dataclasses.replace(
                    e, counter_type=put[0].counter_type, amount=put[0].amount
                )
            return e

        return _remap(rest, counted)
    changed, fixes = words, []
    for rx, repl, fix in _REPHRASE:
        new = rx.sub(repl, changed)
        if new != changed:
            changed = new
            if fix is not None:
                fixes.append(fix)
    if changed == words:
        return None
    effects = old_read(changed)
    if effects is None:
        return None
    for fix in fixes:
        effects = _remap(effects, fix)
    return effects


#: "... to the battlefield with a +1/+1 counter on it", at the end of the put
_ENTERS_WITH = re.compile(
    r"(?<=the battlefield)((?: tapped)?(?: under [a-z' ]+? control)?(?: tapped)?)"
    r" with (?P<n>a|an|one|two|three|four|five|x|X)(?: additional)? (?P<type>[+-]\d+/[+-]\d+|[a-z]+)"
    r" (?P<noun>counters?) on (?:it|them|each of them|that creature|that card)"
    r"(?=[.,;]|$| and\b| then\b)"
)


def _taxes_some_blocks(effect: Effect) -> bool:
    """A cost to block only certain attackers ("can't block creatures with power
    3 or greater unless you pay {1}", Hipparion): the engine's block tax is
    asked without the attacker (combat_costs ``blockCost``), so it would never
    be charged and the block would be free. Left a hole instead."""
    return effect.kind is EffectKind.RESTRICTION and any(
        r.act.name == "BLOCK" and r.counterpart is not None for r in effect.restrictions
    )


def scope_of(who: str | None, quotes) -> PlayerFilter:
    """The chooser or payer, read by the old parser's player reader (left
    unbound - "that player" - for the referents pass to settle)."""
    if who in (None, "you"):
        return PlayerFilter()
    stream = Stream.of(unfuzz(who, quotes))
    found, _ = parse_player_filter(stream)
    if found is None or not stream.done:
        raise Gap(f"chooser/payer {who}")
    return found


#: "you may play that card this turn" is a permission (PLAY_FROM_ZONE), not a choice
_PERMISSION = re.compile(r"^(?:play|cast|spend|look at|activate)\b")


def units_of(sentence: str) -> list[tuple]:
    """Glue bricks, and the stretches of words between them ('chunk').

    Bricks are matched longest first, as the brick layer does, so a brick that
    holds a glue word ("you may choose not to untap") keeps it; but only glue
    becomes a unit, and no word is dropped. A comma before glue goes with the
    glue (", you may"), and one after it too ("if you do ,")."""
    toks = sentence.split()
    units: list[tuple] = []
    chunk: list[str] = []
    i = 0
    while i < len(toks):
        rest = " ".join(toks[i:])
        best = None
        for role, name, rx in BRICK_RX:
            m = rx.match(rest)
            if m and m.end() > 0 and (m.end() == len(rest) or rest[m.end()] == " "):
                n = len(rest[: m.end()].split())
                if best is None or n > best[0]:
                    best = (n, role, name, m)
        if best is None:
            chunk.append(toks[i])
            i += 1
            continue
        n, role, name, m = best
        words = toks[i : i + n]
        i += n
        if role not in GLUE or (role == "duration" and words == ["this", "turn"]):
            # "this turn" qualifies as often as it lasts ("for each other spell cast
            # this turn"): the old parser decides
            chunk.extend(words)
            continue
        if (
            role == "seq"
            and words[-1] == "and"
            and i < len(toks)
            and (toks[i] == "toughness" or toks[i].startswith("@quote="))
        ):
            # "power and toughness" is one noun, and a quoted ability ending a list
            # ("with flying, haste, and "When ...") belongs to what has it: neither
            # "and" joins two instructions
            chunk.extend(words)
            continue
        if (
            role == "cond"
            and name == "DID"
            and (units or chunk or i >= len(toks) or toks[i] != "," or m.group("who") == "it")
        ):
            # "if you do," opens a sentence; "if you didn't cast a spell this turn" is a
            # condition, and "if it doesn't" means "otherwise" - both for the old parser
            chunk.extend(words)
            continue
        if chunk and chunk[-1] == ",":
            words = [","] + words
            chunk.pop()
        if chunk:
            units.append(("chunk", None, {}, " ".join(chunk)))
            chunk = []
        if i < len(toks) and toks[i] == ",":
            words = words + [","]
            i += 1
        units.append((role, name, {k: v for k, v in m.groupdict().items() if v}, " ".join(words)))
    if chunk:
        units.append(("chunk", None, {}, " ".join(chunk)))
    merged = []
    for k, u in enumerate(units):
        if (
            u[0] == "may"
            and k + 1 < len(units)
            and units[k + 1][0] == "chunk"
            and _PERMISSION.match(units[k + 1][3])
        ):
            units[k + 1] = ("chunk", None, {}, u[3].lstrip(", ") + " " + units[k + 1][3])
            continue
        merged.append(u)
    return merged


#: "If <condition>, <instructions>." - not "if you do" (the DID brick), not a replacement ("would")
_IF = re.compile(
    r"^(?:then )?if (?!(?:you|they|that player|the player|it) (?:do|does|did|don't|doesn't|didn't)\b)(?P<cond>.+?) , (?P<rest>.+)$"
)


#: "On your turn, ...", "During an opponent's turn, ...": what's left of a trigger for the effect grammar
_FRAME = re.compile(
    r"^(?P<lead>(?:on|during) (?:your|an opponent 's|each opponent 's|each of your) turns?) , (?P<rest>.+)$"
)


def units_of_sentence(sentence: str) -> list[tuple]:
    m = _FRAME.match(sentence)
    if m:
        return [
            ("cond", "FRAME", {"lead": m.group("lead")}, f"{m.group('lead')} ,")
        ] + units_of_sentence(m.group("rest"))
    m = _IF.match(sentence)
    if m and " would " not in f" {m.group('cond')} " and " instead" not in f" {sentence} ":
        return [
            ("cond", "IF", {"cond": m.group("cond")}, m.group(0)[: m.start("rest")].strip())
        ] + units_of(m.group("rest"))
    return units_of(sentence)


def frame_condition(lead: str, quotes):
    """The condition the old parser makes of a leading frame, found by handing it
    the frame in front of an instruction it surely reads."""
    probe = old_read(unfuzz(lead, quotes) + ", draw a card")
    if (
        probe
        and len(probe) == 1
        and probe[0].kind is EffectKind.CONDITIONAL
        and len(probe[0].children) == 1
        and probe[0].children[0].kind is EffectKind.DRAW
    ):
        return probe[0].condition
    raise Gap(f"old parser can't read the frame: {unfuzz(lead, quotes)}")


#: A named placeholder's rule: the stretch is read as "something the engine
#: can't do yet", with its words kept, so the rest of the ability stays read.
PHRASE_PREFIX = "phrase-"


def _named_sentence(words: str, broad: bool = False) -> Effect | None:
    """A whole sentence that is a registered kind, as its placeholder. A kind that
    only names a class of effect ("a restriction") waits until nothing reads more
    of the words."""
    from mtgfish.parser import dummies

    named = dummies.whole(words, broad=broad)
    if named is None:
        return None
    return Effect(kind=EffectKind.DUMMY, rule=named.name, text=words)


def _named_run(units: list[tuple], i: int, quotes) -> tuple[int, Effect] | None:
    """The longest run of two or more units from ``i`` that is exactly one
    registered kind, and where it ends: "you may [put a land card from among them
    onto the battlefield and shuffle]", "..., then [target creature and all other
    creatures with its name get +2/+2]". Cut at its "and", the kind was two
    fragments that name nothing."""
    for j in range(len(units), i + 1, -1):
        if units[j - 1][0] in ("seq", "may"):
            continue
        named = _named_sentence(unfuzz(" ".join(u[3] for u in units[i:j]), quotes))
        if named is not None:
            return j, named
    return None


def _named_piece(units: list[tuple], quotes) -> object | None:
    """Whether some unit of the sentence reads, or is a kind, by itself: then the
    pieces say more than the class of effect the whole sentence belongs to."""
    if len(units) < 2:
        return None
    for unit in units:
        if unit[0] in ("seq", "may"):
            continue
        words = unfuzz(unit[3], quotes)
        found = old_read_rephrased(words) or _named_sentence(words)
        if found:
            return found
    return None


def placeholder(part: str, words: str) -> Effect:
    """A stretch the old parser can't read. If its words are a kind the parser has
    named ("roll a d20", "this can be your commander"), it is that kind: read,
    waiting on the rules engine. The old parser looks for named kinds only in a
    whole ability or its last sentences; the mesh finds them anywhere."""
    from mtgfish.parser import dummies

    named = dummies.whole(words)
    if named is not None:
        return Effect(kind=EffectKind.DUMMY, rule=named.name, text=words)
    return Effect(kind=EffectKind.DUMMY, rule=PHRASE_PREFIX + part, text=words)


def unread_condition(words: str, reading: Reading):
    from mtgfish.rules.kernel.query import Condition, ConditionKind

    reading.unread.append(words)
    return Condition(kind=ConditionKind.UNPARSED, text=words)


def delayed_trigger(words: str):
    """The delayed trigger the old parser makes of "at the beginning of the next
    end step", found by handing it the phrase in front of an instruction it
    surely reads."""
    probe = old_read(words.strip(" ,") + ", draw a card")
    if (
        probe
        and len(probe) == 1
        and probe[0].kind is EffectKind.DELAYED_TRIGGER
        and len(probe[0].children) == 1
        and probe[0].children[0].kind is EffectKind.DRAW
    ):
        return probe[0].trigger
    raise Gap(f"old parser can't read the delay: {words}")


#: Words that point back at something named earlier (CR 608.2c's "that player",
#: piles "exiled this way", pronouns): after a placeholder, the thing named may
#: be inside it, and the passes after the instructions refuse the reading
_REFERS_BACK = re.compile(
    r" (?:that|those|the) (?:player|players|card|cards|creature|creatures|permanent|permanents|spell|opponent)s? "
    r"| (?:its|their) (?:controller|owner)s? | this way | the (?:exiled|revealed|chosen) | the rest "
    r"| (?:it|them|they|their|its) "
)


class Reading:
    """What one call of the glue did, for the report."""

    def __init__(self, partial: bool = False, absorb: bool = False):
        self.glued = Counter()
        #: keep going past a stretch the old parser can't read, noting it
        self.partial = partial
        #: after the first placeholder, a stretch that refers back ("that player",
        #: "this way") is a placeholder too: what it names may be in the hole
        self.absorb = absorb
        self.unread: list[str] = []

    @property
    def holed(self) -> bool:
        return bool(self.unread)

    def refers_back(self, words: str) -> bool:
        return self.absorb and self.holed and bool(_REFERS_BACK.search(f" {words} "))


#: a condition the old parser reads, put in place of one it can't to find the
#: structure it gives the rest of the sentence
_PROBE_CONDITION = "you control a creature"
#: "as long as <condition>, <instructions>"
_COND_HEAD = re.compile(r"^as long as (?P<cond>[^,]+), (?P<eff>.+)$")
#: "<instructions> if <condition>", "<instructions> as long as <condition>" (not
#: "for as long as", a duration, nor "only if", a restriction on casting)
_COND_TAIL = re.compile(
    r"^(?P<eff>.+?) (?<!\bfor )(?<!\bonly )(?P<conj>if|as long as|unless) (?P<cond>.+)$"
)
#: "unless they sacrifice a creature", "unless you tap an untapped permanent":
#: a player's choice to do something (CR 118.12), not a condition
_UNLESS_ACTION = re.compile(
    r"\b(?:sacrifices?|discards?|pays?|taps?|exiles?|returns?|reveals?|puts?|removes?|mills?)\b"
    r"|\bha(?:s|ve) \S+ deal\b"
)


def condition_glue(words: str, reading: Reading) -> list[Effect] | None:
    """A sentence whose condition the old parser can't read but whose
    instructions it can: its reading of the sentence with a condition it knows,
    that condition swapped for the unread one. Only a condition that ends the
    sentence after a single "if", or opens it ("As long as ..., "), with nothing
    after it the condition could swallow (a comma, another "if", "able")."""
    m = _COND_HEAD.match(words)
    if m:
        cond, eff = m["cond"], m["eff"]
        about = re.search(r"\b(?:enchanted|equipped) creature\b|\bthis\b", cond)
        if about is not None and re.match(r"(?i)it ", eff):
            eff = about.group(0) + eff[2:]
        probe = f"as long as {_PROBE_CONDITION}, {eff}"
        text = "as long as " + cond
    else:
        m = _COND_TAIL.match(words)
        if not m:
            return None
        cond, eff = m["cond"], m["eff"]
        if re.search(r"\binstead$", eff) or re.search(r"\b(?:if|as long as|unless)\b|,", cond):
            return None
        if m["conj"] == "unless" and _UNLESS_ACTION.search(cond):
            return None
        if re.match(r"(?:they're|they are)\b", cond) or (
            re.match(r"(?:it|it's|its|it is)\b", cond) and re.search(r"\b(?:each|all)\b", eff)
        ):
            # "exile each permanent unless it's colorless": a test of each object
            # (a filter), not one condition for the whole instruction
            return None
        probe = f"{eff} {m['conj']} {_PROBE_CONDITION}"
        text = f"{m['conj']} {cond}"
    if cond.strip() in ("able", "possible") or cond.startswith(("able ", "possible ")):
        return None
    from mtgfish.rules.kernel.query import ConditionKind

    effects = old_read_rephrased(probe)
    if (
        effects is None
        or len(effects) != 1
        or effects[0].kind is not EffectKind.CONDITIONAL
        or effects[0].otherwise
        or effects[0].condition is None
    ):
        return None
    probed = effects[0].condition
    if text.startswith("unless "):
        # the old parser's "unless": the condition it reads, negated
        if probed.kind is not ConditionKind.NOT or [o.kind for o in probed.operands] != [
            ConditionKind.CONTROLS_MATCHING
        ]:
            return None
    elif probed.kind is not ConditionKind.CONTROLS_MATCHING:
        return None
    reading.glued["condition"] += 1
    return [dataclasses.replace(effects[0], condition=unread_condition(text, reading))]


#: a stretch that starts with a third-person verb ("..., then draws that many
#: cards") has its subject earlier in the sentence; read alone, the old parser
#: makes "you" its subject
_SUBJECTLESS = re.compile(
    r"^[\s,]*(?:(?:and|then|and then)\s+)?(?:draws|discards|loses|gains|sacrifices|creates|puts|returns"
    r"|exiles|mills|shuffles|reveals|searches|chooses|gets|takes|untaps|taps|scries|surveils"
    r"|pays|attacks|blocks|casts|plays|investigates|proliferates|connives|explores)\b"
)


def read_sentence(units: list[tuple], quotes, mode: str, reading: Reading) -> list[Effect]:
    """The old parser takes the longest run of units it can read; the glue handles the rest."""
    if reading.partial and units:
        words = unfuzz(" ".join(u[3] for u in units), quotes)
        if old_read_rephrased(words) is None:
            named = _named_sentence(words)
            if named is not None:
                # a sentence that is exactly one registered kind ("if this would be
                # put into a graveyard from anywhere, reveal this and shuffle it into
                # its owner's library instead"): kept whole, not cut at its "and"
                reading.unread.append(words)
                return [named]
            if not reading.refers_back(words):
                glued = condition_glue(words, reading)
                if glued is not None:
                    return glued
            named = _named_sentence(words, broad=True)
            if named is not None and _named_piece(units, quotes) is None:
                reading.unread.append(words)
                return [named]
    out: list[Effect] = []
    may = None
    i = 0
    while i < len(units):
        role, name, slots, text = units[i]
        best = None
        for j in range(len(units), i, -1):
            run = units[i:j]
            if mode == "split" and any(u[0] in TESTED_GLUE for u in run):
                continue
            if run[0][0] in GLUE - {"duration"} and len(run) == 1:
                continue
            if reading.refers_back(unfuzz(" ".join(u[3] for u in run), quotes)):
                continue
            effects = old_read_rephrased(unfuzz(" ".join(u[3] for u in run), quotes))
            if (
                effects is not None
                and i > 0
                and _SUBJECTLESS.match(unfuzz(" ".join(u[3] for u in run), quotes))
                and any(n.players == PlayerFilter() for e in effects for n in e.walk())
            ):
                # "..., then draws that many cards": the player is the sentence's
                # subject, not the "you" the old parser gives a verb with none
                continue
            if effects is not None:
                best = (j, effects)
                break
        if best is not None:
            j, effects = best
            if may is not None:
                run_words = " ".join(u[3] for u in units[i:j]).split()
                if may != "you" and any(w in ("you", "your", "yours") for w in run_words):
                    # as the old parser: another player's "may" is carried out with that
                    # player as "you" (CR 608.2d), so a "you" inside it is a second
                    # player the IR can't tell apart from the first - refused
                    raise Gap("another player's may with 'you' in it")
                # "you may exile it, then return that card": the old parser puts only
                # the first instruction under the "may" (the rest acts on nothing if
                # it wasn't done), and so does the glue; "you may destroy it if it's
                # tapped", "... at the beginning of the next end step": the condition or
                # the delay goes outside the choice, as the old parser has it
                first = effects[0]
                hoist = (
                    first.kind in (EffectKind.CONDITIONAL, EffectKind.DELAYED_TRIGGER)
                    and len(first.children) == 1
                    and not first.otherwise
                )
                inner = first.children[0] if hoist else first
                wrapped = Effect(
                    kind=EffectKind.OPTIONAL, players=scope_of(may, quotes), children=(inner,)
                )
                out.append(dataclasses.replace(first, children=(wrapped,)) if hoist else wrapped)
                out.extend(effects[1:])
                reading.glued["may"] += 1
                may = None
            else:
                out.extend(effects)
            i = j
            continue
        if role == "chunk":
            if reading.partial:
                named_run = _named_run(units, i, quotes)
                if named_run is not None:
                    i, hole = named_run
                    reading.unread.append(hole.text)
                    if may is not None:
                        hole = Effect(
                            kind=EffectKind.OPTIONAL,
                            players=scope_of(may, quotes),
                            children=(hole,),
                        )
                        may = None
                    out.append(hole)
                    continue
                reading.unread.append(unfuzz(text, quotes))
                hole = placeholder("effect", unfuzz(text, quotes))
                if may is not None:
                    hole = Effect(
                        kind=EffectKind.OPTIONAL, players=PlayerFilter(), children=(hole,)
                    )
                    may = None
                out.append(hole)
                i += 1
                continue
            raise Gap(f"old parser can't read: {unfuzz(text, quotes)}")
        if role == "seq":
            pass
        elif role == "may":
            may = slots.get("who") or "you"
        elif role == "unless" and out:
            cost, rest = (
                (None, "") if name == "UNLESS_DO" else parse_cost(unfuzz(slots["cost"], quotes))
            )
            if cost is None or rest.strip() or _taxes_some_blocks(out[-1]):
                if not reading.partial:
                    raise Gap("unless cost")
                # the whole "unless ..." is the hole: the instruction it guards stays read
                reading.unread.append(unfuzz(text, quotes))
                out.append(placeholder("unless", unfuzz(text, quotes)))
                i += 1
                continue
            out[-1] = Effect(
                kind=EffectKind.UNLESS_PAYS,
                players=scope_of(slots["who"], quotes),
                pay_cost=cost,
                children=(out[-1],),
            )
            reading.glued["unless"] += 1
        elif role == "amount" and name == "WHERE_X":
            pass  # bound over the whole reading by ``finish``, as the old parser does
        elif role == "delayed" and name == "NEXT_END_STEP":
            trigger = delayed_trigger(unfuzz(text, quotes))
            if out and may is None:
                # "return it to the battlefield at the beginning of the next end step":
                # the instruction before it happens later (the old parser's trailing delay)
                out[-1] = Effect(
                    kind=EffectKind.DELAYED_TRIGGER,
                    trigger=trigger,
                    children=(out[-1],),
                    text="later",
                )
            elif not out and may is None:
                # "At the beginning of the next end step, X and Y": the rest of the sentence
                later = read_sentence(units[i + 1 :], quotes, mode, reading)
                out.append(
                    Effect(
                        kind=EffectKind.DELAYED_TRIGGER,
                        trigger=trigger,
                        children=tuple(later),
                        text="later",
                    )
                )
                reading.glued["next end step"] += 1
                break
            else:
                raise Gap("glue: NEXT_END_STEP under a may")
            reading.glued["next end step"] += 1
        elif role == "duration" and name == "UNTIL_EOT" and out:
            out[-1] = dataclasses.replace(out[-1], duration=int(Duration.END_OF_TURN))
            reading.glued["until end of turn"] += 1
        else:
            if not reading.partial:
                raise Gap(f"glue: {name}")
            # glue the mesh can't join yet ("for each", "for as long as", "except"):
            # it and the rest of the sentence are one hole, so nothing it governs is
            # read as if it stood alone
            rest = unfuzz(" ".join(u[3] for u in units[i:]), quotes)
            reading.unread.append(rest)
            hole = placeholder("glue-" + str(name).lower(), rest)
            if may is not None:
                hole = Effect(kind=EffectKind.OPTIONAL, players=PlayerFilter(), children=(hole,))
                may = None
            out.append(hole)
            break
        i += 1
    if may is not None:
        raise Gap("glue: dangling may")
    return out


def mesh_text(text: str, mode: str, reading: Reading) -> list[Effect]:
    """The instructions in ``text`` (already past any trigger, cost or ability word).

    Sentences with no glue under test go to the old parser together, so a
    sentence that leans on the one before ("Spend this mana only ...") is read
    with it."""
    text = re.sub(
        r"\bthis\b(?! (?:turn|way|ability|emblem|game|combat|phase|step|mana|spell|creature|"
        r"artifact|enchantment|land|planeswalker|card|permanent|token|aura|equipment|vehicle|saga)\b)",
        "CARDNAME",
        text,
    )
    s, quotes = normalise(text, "CARDNAME", keep_words=True)
    s = re.sub(r"^[a-z' -]+ — (?!.*@kw)", "", s)
    # "+ {1} - Exchange control of two target creatures." (Spree, CR 702.172a): the
    # mode's additional cost, kept as a placeholder, then the mode's instructions.
    # "{P}{P} - Exile target nonland permanent." (CR 700.2i): the mode's pawprints,
    # likewise; they are no cost, only what the mode counts for
    spree = re.match(r"^\+ ((?:@mana=\S+ ?)+)- ", s)
    paws = None if spree else re.match(r"^(@mana=(?:\{p\})+) - ", s)
    tier = (
        None
        if spree or paws
        else re.match(
            r"^((?:[a-z'][a-z'-]*|@(?:sub|type|kw)=\S+)(?: (?:[a-z'][a-z'-]*|@(?:sub|type|kw)=\S+))*) - ((?:@mana=\S+ ?)+)- ",
            s,
        )
    )
    if spree or paws or tier:
        s = s[(spree or paws or tier).end() :]
    sentences = [units_of_sentence(x.strip(" ,.")) for x in s.split(" . ") if x.strip(" .,")]
    if not sentences:
        raise Gap("no instructions")
    global _CHOOSING
    glued, unread = Counter(reading.glued), list(reading.unread)
    cost = (
        [placeholder("spree mode cost", "+ " + unfuzz(spree.group(1), quotes).strip())]
        if spree
        else [placeholder("pawprint mode", unfuzz(paws.group(1), quotes).strip().upper())]
        if paws
        else [
            placeholder(
                "tiered mode cost", unfuzz(f"{tier.group(1)} - {tier.group(2)}", quotes).strip()
            )
        ]
        if tier
        else []
    )
    try:
        return cost + finish(
            read_sentences(sentences, quotes, mode, reading), unfuzz(s, quotes), reading
        )
    except Gap as gap:
        if not str(gap).startswith(_CHOSEN_GAP) or not reading.partial:
            raise
    # "that creature" can't name the chosen target: once more, with "Choose
    # target ..." a placeholder as before
    reading.glued, reading.unread = glued, unread
    _CHOOSING = False
    try:
        return cost + finish(
            read_sentences(sentences, quotes, mode, reading), unfuzz(s, quotes), reading
        )
    finally:
        _CHOOSING = True


#: "Otherwise, ..." opening a sentence
_OTHERWISE = re.compile(r"^otherwise ,? ")


def _otherwise_split(sentences: list[list[tuple]], k: int):
    """For an "if" sentence at ``k``: the sentences between it and an "Otherwise,"
    sentence, that sentence's units without the "Otherwise,", and the sentences
    after it. None when there is no such sentence, or another condition comes
    first (the "Otherwise" would be that condition's)."""
    for j in range(k + 1, len(sentences)):
        text = " ".join(u[3] for u in sentences[j])
        if _OTHERWISE.match(text):
            rest = _OTHERWISE.sub("", text, count=1).strip(" ,")
            return sentences[k + 1 : j], units_of_sentence(rest), sentences[j + 1 :]
        if any(u[0] == "cond" for u in sentences[j]) or " if " in f" {text} ":
            return None
    return None


def read_sentences(
    sentences: list[list[tuple]], quotes, mode: str, reading: Reading
) -> list[Effect]:
    out: list[Effect] = []
    k = 0
    while k < len(sentences):
        first = sentences[k]
        opener = first[0][1] if first and first[0][0] == "cond" else None
        if opener and mode == "mesh":
            whole = unfuzz(
                " . ".join(" ".join(u[3] for u in sent) for sent in sentences[k:]), quotes
            )
            rest = None if reading.refers_back(whole) else old_read(whole)
            if rest is not None:
                return out + rest
        if opener and opener not in ("DID", "FRAME", "IF") and reading.partial:
            # a sentence led by glue the mesh can't join ("If you control a Bird,
            # counter that spell ... instead"): the sentence is one placeholder, and
            # the sentences around it stay read
            words = unfuzz(" ".join(u[3] for u in first), quotes)
            reading.unread.append(words)
            out.append(placeholder("glue-" + opener.lower(), words))
            k += 1
            continue
        if opener:
            # "If <condition>, A. B." / "If you do, A. B." / "On your turn, A. B.": in the
            # old parser these cover the rest of the ability ("... return it to the
            # battlefield. It's an enchantment.")
            slots = first[0][2]
            if (
                opener == "IF"
                and slots["cond"].startswith("@self ")
                and len(first) > 1
                and first[1][3].startswith("it enters with ")
            ):
                # "If this creature was kicked, it enters with two +1/+1 counters on
                # it": after a condition about this card, "it" is this card
                role1, name1, slots1, text1 = first[1]
                first = [first[0], (role1, name1, slots1, "@self" + text1[2:]), *first[2:]]
            split = _otherwise_split(sentences, k) if opener in ("IF", "DID") else None
            if split is not None:
                # "If it's a land card, put it onto the battlefield. Otherwise, put it
                # into your hand.": the "Otherwise" sentence is the other branch, and
                # what follows it comes after both
                mid, else_units, after = split
                body = read_sentences([first[1:]] + mid, quotes, mode, reading)
                otherwise = read_sentences([else_units], quotes, mode, reading)
                after = read_sentences(after, quotes, mode, reading) if after else []
                reading.glued["otherwise"] += 1
            else:
                body = read_sentences([first[1:]] + sentences[k + 1 :], quotes, mode, reading)
                otherwise, after = [], []
            if opener == "DID":
                before = out[-1] if out else None
                if before is not None and (
                    before.kind is EffectKind.UNLESS_PAYS
                    or getattr(before, "rule", "") == PHRASE_PREFIX + "unless"
                ):
                    raise Gap("glue: 'if they do' after 'unless they pay'")
                done = slots["neg"] in ("do", "does", "did")
                reflexive = (
                    Effect(
                        kind=EffectKind.REFLEXIVE_TRIGGER if done else EffectKind.IF_YOU_DONT,
                        children=tuple(body),
                    ),
                )
                if otherwise:
                    # "If you do, A. Otherwise, B.": B is "if you don't, B" (and the reverse)
                    reflexive += (
                        Effect(
                            kind=EffectKind.IF_YOU_DONT if done else EffectKind.REFLEXIVE_TRIGGER,
                            children=tuple(otherwise),
                        ),
                    )
                reading.glued["if you do / don't"] += 1
                if before is not None and before.kind is EffectKind.DELAYED_TRIGGER:
                    # "At the beginning of your next upkeep, return it. If you do, ...":
                    # what was or wasn't done happens in the delayed trigger, so the
                    # "if you do" is part of it (the old parser has it so too)
                    out[-1] = dataclasses.replace(before, children=before.children + reflexive)
                    return out + after
                out.extend(reflexive)
                return out + after
            if opener == "FRAME":
                try:
                    condition = frame_condition(slots["lead"], quotes)
                except Gap:
                    if not reading.partial:
                        raise
                    condition = unread_condition(unfuzz(slots["lead"], quotes), reading)
                reading.glued["on your turn"] += 1
            elif opener == "IF":
                words = Stream.of(normalize(unfuzz(slots["cond"], quotes)))
                condition = parse_condition_text(words)
                if condition is None or not words.done:
                    if not reading.partial:
                        raise Gap(
                            f"old parser can't read the condition: {unfuzz(slots['cond'], quotes)}"
                        )
                    condition = unread_condition("if " + unfuzz(slots["cond"], quotes), reading)
                reading.glued["if <condition>"] += 1
            else:
                raise Gap(f"glue: {opener}")
            out.append(
                Effect(
                    kind=EffectKind.CONDITIONAL,
                    condition=condition,
                    children=tuple(body),
                    otherwise=tuple(otherwise),
                    text="if",
                )
            )
            return out + after
        if mode == "split":
            m = k
            while m < len(sentences) and not any(u[0] in TESTED_GLUE for u in sentences[m]):
                m += 1
            if m > k + 1:
                together = old_read(
                    unfuzz(
                        " . ".join(" ".join(u[3] for u in sent) for sent in sentences[k:m]), quotes
                    )
                )
                if together is not None:
                    out.extend(together)
                    k = m
                    continue
        got = read_sentence(sentences[k], quotes, mode, reading)
        if (
            out
            and got
            and out[-1].kind is EffectKind.DELAYED_TRIGGER
            and got[0].kind in (EffectKind.REFLEXIVE_TRIGGER, EffectKind.IF_YOU_DONT)
        ):
            # "At the beginning of the next end step, put it on the bottom of your
            # library. When you do, draw a card.": done or not in the delayed trigger,
            # so part of it (as "if you do" above, and as the old parser has it)
            out[-1] = dataclasses.replace(out[-1], children=out[-1].children + (got[0],))
            got = got[1:]
        if (
            reading.partial
            and len(got) == 1
            and got[0].kind is EffectKind.CONDITIONAL
            and not got[0].otherwise
            and got[0].condition is not None
            and got[0].condition.text.startswith("if ")
            and got[0].condition.text in reading.unread
            and k + 1 < len(sentences)
            and _OTHERWISE.match(" ".join(u[3] for u in sentences[k + 1]))
        ):
            # "Draw a card if <condition>. Otherwise, you gain 2 life.": the
            # "Otherwise" sentence is the other branch of the condition the glue read
            text = " ".join(u[3] for u in sentences[k + 1])
            rest = _OTHERWISE.sub("", text, count=1).strip(" ,")
            otherwise = read_sentences([units_of_sentence(rest)], quotes, mode, reading)
            got = [dataclasses.replace(got[0], otherwise=tuple(otherwise))]
            reading.glued["otherwise"] += 1
            k += 1
        out.extend(got)
        k += 1
    return out


#: the text of the mesh's "Choose target ..." (the old parser's DESIGNATE)
_CHOSEN = "choose target"
_CHOSEN_GAP = "glue: 'that creature' after something else was remembered"
#: whether "Choose target ..." is read (off for a second reading, see ``mesh_text``)
_CHOOSING = True
#: kinds that, acting on objects other than the remembered ones, make those
#: objects what a later "it" / "that creature" names in the engine (its
#: REMEMBERING kinds, and the executors that set what they found or made)
_REMEMBERS = frozenset(
    (
        *("DESTROY", "EXILE", "SACRIFICE", "TAP", "UNTAP", "BLOCKS_SOURCE_IF_ABLE"),
        *("RETURN_TO_HAND", "PUT_ONTO_BATTLEFIELD", "CREATE_TOKEN", "ADD_COUNTERS"),
        *("GAIN_CONTROL", "COPY_PERMANENT", "SEARCH_LIBRARY", "DAMAGE", "MOVE_ZONE"),
        *("PUT_ON_LIBRARY", "COUNTER_SPELL", "REGENERATE", "DOUBLE_COUNTERS", "CHANGE_TARGETS"),
        *("MODIFY_PT", "GRANT_ABILITY", "DESIGNATE", "RESTRICTION", "GOAD", "DISCARD"),
        *("LOOK_AT_TOP", "SEEK", "CONJURE", "REVEAL"),
    )
)


def _chosen_kept(effects) -> None:
    """After "Choose target creature.", "that creature" names it only while no
    instruction in between has made something else the remembered object (in the
    engine, one slot): "Choose target creature. Reveal the top card of your
    library. This deals damage equal to that card's mana value to that creature"
    would deal it to the revealed card. Refused rather than read so."""

    def nodes(es):
        for e in es:
            yield e
            yield from nodes(e.children)
            yield from nodes(e.otherwise)

    chosen = moved = False
    for n in nodes(effects):
        if n.kind is EffectKind.DESIGNATE and n.text == _CHOSEN:
            chosen, moved = True, False
            continue
        if not chosen:
            continue
        names_it = n.targets is not None and n.targets.remembered
        if names_it and moved:
            raise Gap(_CHOSEN_GAP)
        if not names_it and n.kind.name in _REMEMBERS:
            moved = True


def finish(effects: list[Effect], words: str, reading: Reading | None = None) -> list[Effect]:
    """The passes the old parser makes over a whole run of instructions, made
    over the glue's run: X from its "where X is" in another sentence (CR
    107.3c), a "spend this mana only" rider folded into its mana."""
    from mtgfish.parser import clauses

    m = re.search(r"\bwhere X is (.+?)(?: \.|\.|$)", words)
    if m:
        stream = Stream.of(normalize("where X is " + m.group(1)))
        definition = clauses._where_x_is(stream)
        stream.skip_punct(".")
        if definition is None or not stream.done:
            # read whole or not at all: "the number of creatures with defender" is
            # not "... you control"
            if reading is None or not reading.partial:
                raise Gap(f"old parser can't read the X: {m.group(1)}")
            reading.unread.append("where X is " + m.group(1))
            effects = list(effects) + [placeholder("amount", "where X is " + m.group(1))]
        else:
            effects = clauses._bind_x(list(effects) + [definition])
    _chosen_kept(effects)
    return clauses._attach_mana_restriction(list(effects))


# -- the hook into the old parser's pipeline ---------------------------------

_ORIGINAL = compile_mod.parse_effects
_SOURCE: dict[int, tuple] = {}
_STATE = {"mode": None, "why": {}, "glued": {}, "holes": {}, "holes_why": {}}
_original_of = Stream.of.__func__


def _of(cls, text):
    stream = _original_of(cls, text)
    _SOURCE[id(stream.tokens)] = (stream.tokens, text)
    return stream


def _rest(stream: Stream, start: int) -> str:
    """The card's words from token ``start`` on, as printed."""
    _tokens, src = _SOURCE.get(id(stream.tokens), (None, None))
    if src is not None:
        pos = 0
        for k, tok in enumerate(stream.tokens):
            found = src.find(tok.text, pos)
            if found < 0:
                break
            if k == start:
                return src[found:]
            pos = found + len(tok.text)
    out = []
    for tok in stream.tokens[start:]:
        glued = tok.kind is TokenKind.PUNCT and tok.text in ",.:;)"
        out.append(("" if glued or not out else " ") + tok.text)
    return "".join(out)


def _clean_start(stream: Stream, start: int) -> bool:
    """Whether the instructions start at a boundary. The trigger reader stops at the
    first point it can ("deals combat damage to a player" + "or planeswalker"); the
    old parser relies on the instructions then failing, and so must the glue."""
    if start == 0 or stream.tokens[start - 1].text in (",", ":", ".", "—"):
        # not after "•": a mode line ("• Dragons - At the beginning of your upkeep, ...")
        # is the modal reader's to make sense of, not an instruction to carry out
        return True
    return [t.lower for t in stream.tokens[start : start + 4]] == ["on", "your", "turn", ","]


#: "Fira - {2} - Fire Magic deals 2 damage to each creature." (Tiered, CR 702.183a):
#: a mode, its name and the additional cost paid for it, then its instructions
_TIERED_LINE = re.compile(r"^[A-Z][\w'-]*(?: [\w'-]+)* - (?:\{[^}]+\})+ - \S")


def _hooked(stream: Stream):
    start = stream.mark()
    key = stream.text()
    meshing = _STATE["mode"] in ("mesh", "deep", "full", "absorb")
    if meshing:
        effects = _ORIGINAL(stream)
        if effects is not None and stream.done and not _bad(effects):
            return effects
    if not _clean_start(stream, start):
        _STATE["why"][key] = "starts partway through a phrase"
        return effects if meshing else None
    if re.match(r"^(?!(?:\{P\})+ - )\S+ - ", _rest(stream, start)) and not _TIERED_LINE.match(
        _rest(stream, start)
    ):
        # "Dragons - At the beginning of your upkeep, ...": a mode's label; the mode
        # is the modal reader's to make sense of, not an instruction to carry out
        _STATE["why"][key] = "a mode line"
        return effects if meshing else None
    reading = Reading()
    _MESHING[0] += 1
    try:
        mine = mesh_text(
            _rest(stream, start), "split" if _STATE["mode"] == "split" else "mesh", reading
        )
    except Gap as gap:
        _STATE["why"][key] = str(gap)
        if meshing:
            holes = Reading(partial=True, absorb=_STATE["mode"] == "absorb")
            try:
                placed = mesh_text(_rest(stream, start), "mesh", holes)
                _STATE["holes"][key] = holes.unread
                if (
                    _STATE["mode"] in ("full", "absorb")
                    and not _bad(placed)
                    and not _search_split(placed)
                ):
                    # every stretch the old parser can't read is a named placeholder
                    stream.reset(len(stream.tokens))
                    return placed
            except Gap as stuck:
                # even reading on past unread stretches, something else stops it
                _STATE["holes_why"][key] = str(stuck)
        return effects if meshing else None
    finally:
        _MESHING[0] -= 1
    if _bad(mine):
        _STATE["why"][key] = "glue reading has an unread piece"
        return effects if meshing else None
    if _search_split(mine):
        # the old parser folds "search ..., put it onto the battlefield, then shuffle"
        # into one SEARCH_LIBRARY; pieces read apart lose where the card goes
        _STATE["why"][key] = "a search read apart from where the card goes"
        return effects if meshing else None
    _STATE["glued"][key] = reading.glued
    stream.reset(len(stream.tokens))
    return mine


import mtgfish.parser.clauses as clauses_mod

_MESHING = [0]
_DEEP_CACHE: dict[str, object] = {}


def _inner_hook(stream: Stream):
    """``deep``: every ``parse_effects`` the old parser makes for itself ("if
    <condition>, <effects>", "for each X, <effects>", a modal choice) falls back
    to the glue when it fails. Never inside the glue's own reading."""
    start = stream.mark()
    effects = _ORIGINAL(stream)
    if (effects is not None and not _bad(effects)) or _MESHING[0]:
        return effects
    text = _rest(stream, start)
    if text not in _DEEP_CACHE:
        _MESHING[0] += 1
        try:
            mine = mesh_text(text, "mesh", Reading())
            _DEEP_CACHE[text] = None if _bad(mine) else mine
        except Gap:
            _DEEP_CACHE[text] = None
        finally:
            _MESHING[0] -= 1
    mine = _DEEP_CACHE[text]
    if mine is None:
        return effects
    stream.reset(len(stream.tokens))
    return mine


def _search_split(effects) -> bool:
    for a, b in itertools.pairwise(effects):
        if a.kind is EffectKind.SEARCH_LIBRARY and b.kind in (
            EffectKind.PUT_ONTO_BATTLEFIELD,
            EffectKind.MOVE_ZONE,
            EffectKind.RETURN_TO_HAND,
            EffectKind.REVEAL,
        ):
            return True
    return any(_search_split(e.children) for e in effects)


@contextmanager
def meshed(mode: str):
    """Within this, ``parse_card`` reads with the mesh (``mode`` "mesh" or "split")."""
    global _STATE
    _STATE = {"mode": mode, "why": {}, "glued": {}, "holes": {}, "holes_why": {}}
    Stream.of = classmethod(_of)
    compile_mod.parse_effects = _hooked
    if mode == "deep":
        clauses_mod.parse_effects = _inner_hook
    try:
        yield _STATE
    finally:
        clauses_mod.parse_effects = _ORIGINAL
        compile_mod.parse_effects = _ORIGINAL
        Stream.of = classmethod(_original_of)
        _SOURCE.clear()


def canon(effects) -> str:
    from mtgfish.ir import codec

    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items() if k not in ("text", "$")}
        if isinstance(x, list):
            return [strip(v) for v in x]
        return x

    return json.dumps(strip(codec.encode(list(effects))), sort_keys=True)


def kinds(effects) -> str:
    return " ".join(
        f"{e.kind.name}" + (f"[{kinds(e.children)}]" if e.children else "") for e in effects
    )


def _why_category(why: str) -> str:
    """A glue failure's reason without its particular words."""
    for prefix, label in (
        ("old parser can't read the condition", "an 'if ...,' condition the old parser can't read"),
        ("old parser can't read the frame", "an 'on your turn,' frame the old parser can't read"),
        ("old parser can't read the X", "a 'where X is' the old parser can't read"),
        (
            "old parser can't read",
            "a stretch the old parser can't read (in a sentence the glue can't cut)",
        ),
        ("chooser/payer", "a chooser or payer the old parser can't read"),
    ):
        if why.startswith(prefix):
            return label
    return why


def has_phrase_placeholder(ab) -> bool:
    return any(
        n.kind is EffectKind.DUMMY and n.rule.startswith(PHRASE_PREFIX)
        for e in ab.effects
        for n in e.walk()
    )


def placeheld(ab, outlines: bool = False) -> bool:
    """Read, but for named placeholders: every stretch it can't read is a
    phrase-sized placeholder - in the instructions, the trigger, a condition, an
    amount or a cost - never a whole body kept as an outline, an unparsed
    instruction, or an ability refused whole. Placeholders do nothing in a
    game, so such an ability is read but not on the engine.

    With ``outlines``, a body read as nothing but placeholders (or kept as the
    old parser's outline) also counts: the trigger, cost and conditions are
    read, the instructions not at all."""
    from mtgfish.parser.compile import understood
    from mtgfish.parser.dummies import UNREAD_PREFIX
    from mtgfish.rules.cr600_spells_and_abilities.abilities import Ability

    if ab.unparsed:
        return False
    if understood(ab) and not has_phrase_placeholder(ab):
        return True  # fully read (a registered dummy is read)
    leaves = [n for e in ab.effects for n in e.walk() if not n.children]
    if (
        not outlines
        and leaves
        and all(
            n.kind is EffectKind.DUMMY and n.rule.startswith((PHRASE_PREFIX, UNREAD_PREFIX))
            for n in leaves
        )
    ):
        # every instruction a placeholder: an outline by another name, not a
        # phrase missing from an ability otherwise read
        return False
    for e in ab.effects:
        for n in e.walk():
            if n.kind is EffectKind.UNPARSED:
                return False
            if (
                not outlines
                and n.kind is EffectKind.DUMMY
                and n.rule.startswith(UNREAD_PREFIX)
                and not n.rule.startswith(UNREAD_PREFIX + "trigger-")
            ):
                return False  # an outline around an unread body
            for g in n.granted_abilities:
                if isinstance(g, Ability) and not placeheld(g, outlines):
                    return False
    return True


def _only_broad(ab) -> bool:
    """An ability that is nothing but the name of a class of effect."""
    from mtgfish.parser import dummies

    leaves = [n for e in ab.effects for n in e.walk() if not n.children]
    return bool(leaves) and all(
        n.kind is EffectKind.DUMMY and (kind := dummies.by_name(n.rule)) is not None and kind.broad
        for n in leaves
    )


def parse_full(card):
    """The card read by the old parser, with each ability it doesn't fully read
    replaced by the mesh's reading with named placeholders. Per ability, not per
    card: the old parser's named dummies ("untap during each other player's
    untap step") match only when its grammar fails, and a placeholder reading
    would get there first."""
    from mtgfish.parser import parse_card
    from mtgfish.parser.compile import understood

    old = parse_card(card)
    with meshed("full") as state:
        full = parse_card(card)
    retry = None
    if any(
        not understood(o) and not placeheld(f)
        for fo, ff in zip(old.faces, full.faces)
        if len(fo.abilities) == len(ff.abilities)
        for o, f in zip(fo.abilities, ff.abilities)
    ):
        # refused after the instructions, often because a placeholder holds what a
        # later "that player" names: once more, with such stretches placeholders too
        with meshed("absorb"):
            retry = parse_card(card)
    faces = []
    for n, (fo, ff) in enumerate(zip(old.faces, full.faces)):
        if len(fo.abilities) != len(ff.abilities):
            faces.append(fo)
            continue
        fr = retry.faces[n].abilities if retry is not None else ff.abilities
        if len(fr) != len(ff.abilities):
            fr = ff.abilities
        abilities = tuple(
            o
            if understood(o) and not (_only_broad(o) and placeheld(f) and not _only_broad(f))
            else _bind_its(f if placeheld(f) or not placeheld(r) else r)
            for o, f, r in zip(fo.abilities, ff.abilities, fr)
        )
        kept = {a.text for a in abilities}
        failures = tuple(
            x
            for x in ff.failures
            if x.text not in kept or any(a.text == x.text and a.unparsed for a in abilities)
        )
        faces.append(dataclasses.replace(fo, abilities=abilities, failures=failures))
    faces = _chosen_options(card, faces)
    faces = _restricted_headers(card, faces)
    faces = _held_sentences(card, faces)
    faces = _held_triggers(card, faces)
    faces = _held_riders(card, faces)
    return old, dataclasses.replace(old, faces=tuple(faces)), state


#: Modal headers whose count the old parser reads but whose rider on the choice it
#: refuses, so the whole modal ability goes unread: "choose one that hasn't been
#: chosen [this turn] -" (Demonic Pact, Galadriel) and "choose one or more. Each
#: mode must target a different player." (Vindictive Lich, CR 700.2 as the card
#: amends it). The rider is a named placeholder; the modes are read as written.
_RESTRICTED_HEADERS = (
    (
        re.compile(r"(?i)\b(choose (?:one|two)) (that hasn't been chosen(?: this turn)?) —"),
        "mode not chosen before",
    ),
    (
        re.compile(
            r"(?i)\b(choose (?:one or more|one or both|two|three|any number))\. "
            r"(each mode must target a different player)\."
        ),
        "each mode a different player",
    ),
    (
        # "Choose one. If this spell was cast using teamwork, choose both instead."
        re.compile(
            r"(?i)\b(choose one)\. (if [^.\n]+, (?:you may )?choose (?:both|one or more|any number) instead\.)"
        ),
        "more modes if",
    ),
)


def _restricted_headers(card, faces: list) -> list:
    """Each restricted modal header read as its bare count, its rider a named
    placeholder ahead of the choice."""
    sources = getattr(card, "faces", ())
    if len(sources) != len(faces):
        return faces
    out = []
    for face, src in zip(faces, sources):
        text = getattr(src, "oracle_text", "") or ""
        riders = [(m[2], part) for rx, part in _RESTRICTED_HEADERS for m in rx.finditer(text)]
        if not riders or all(placeheld(a) for a in face.abilities):
            out.append(face)
            continue
        bare_text = text
        for rx, _ in _RESTRICTED_HEADERS:
            bare_text = rx.sub(lambda m: f"{m[1]} —", bare_text)
        bare = dataclasses.replace(
            card,
            faces=tuple(
                dataclasses.replace(f, oracle_text=bare_text) if f is src else f for f in sources
            ),
        )
        _, read, _ = parse_full(bare)
        inner = read.faces[list(sources).index(src)].abilities
        if len(inner) != len(face.abilities):
            out.append(face)
            continue
        abilities = []
        for a, b in zip(face.abilities, inner):
            rider = next((r for r in riders if r[0].lower() in a.text.lower()), None)
            if rider is not None and not placeheld(a) and placeheld(b) and b.effects:
                held = placeholder(rider[1], rider[0])
                a = dataclasses.replace(b, effects=(held, *b.effects), text=a.text)
            abilities.append(a)
        kept = {a.text for a in abilities if placeheld(a)}
        failures = tuple(x for x in face.failures if x.text not in kept)
        out.append(dataclasses.replace(face, abilities=tuple(abilities), failures=failures))
    return out


#: A sentence no card has, put where a refused one stood to find what the rest of
#: the ability reads as; its leaf is then swapped for the placeholder.
_STAND_IN = "You gain 97 life."
#: A later sentence that needs what the held one did: "if you do", "that card"
_NEEDS_EARLIER = re.compile(
    r"(?i)\b(?:if (?:you|they|that player|the player) (?:do|does|don't|doesn't|can't)|when you do|otherwise"
    r"|instead|repeat this process|do the same|this way|that much|that many|the same)\b"
)
_SENTENCE_END = re.compile(r"(?<=\.)\s+(?=[A-Z{])")
_TRIGGER_COMMA = re.compile(r", ")
#: set while a card is re-read with the stand-in, so that reading isn't held again
_holding = False


def _is_stand_in(e: Effect) -> bool:
    return e.kind is EffectKind.GAIN_LIFE and getattr(e.amount, "constant", None) == 97


def _swapped(effects, held: Effect) -> tuple:
    """The effects with the stand-in's leaf replaced."""
    return tuple(
        held
        if _is_stand_in(e)
        else dataclasses.replace(
            e, children=_swapped(e.children, held), otherwise=_swapped(e.otherwise, held)
        )
        for e in effects
    )


def _sentences(text: str) -> list[str]:
    """The sentences of a line, a quoted ability's own full stops not among them."""
    out, start, quoted = [], 0, False
    for at, ch in enumerate(text):
        if ch in '"\u201c\u201d':
            quoted = not quoted
        ends = (ch == "." and not quoted) or (
            ch in '"\u201d' and not quoted and text[at - 1] == "."
        )
        if ends and re.match(r"\s+[A-Z{]", text[at + 1 :]):
            out.append(text[start : at + 1].strip())
            start = at + 1
    if text[start:].strip():
        out.append(text[start:].strip())
    return out


#: The player an event or an earlier line names, when the old parser can't tell which
_PLAYER_NAMED = re.compile(
    r"(?i)^(?:then )?(?P<who>that player|that opponent|the player|its controller|its owner"
    r"|(?:that|the|target) [a-z' ]+?'s (?:controller|owner)|each other player)(?P<may> may)? (?P<rest>.+)$"
)


def _player_unread(words: str) -> list[Effect] | None:
    """ "that player loses 1 life" where nothing says which player: the instruction
    is read as a target player's and the player is a placeholder. No target is
    left: "that player" is never one (CR 115.10a)."""
    m = _PLAYER_NAMED.match(words)
    if m is None:
        return None
    effects = old_read(f"Target player{m['may'] or ''} {m['rest']}")
    if not effects:
        return None

    def untargeted(e: Effect) -> Effect:
        return dataclasses.replace(
            e,
            is_targeted=False,
            children=tuple(untargeted(c) for c in e.children),
            otherwise=tuple(untargeted(c) for c in e.otherwise),
        )

    held = Effect(kind=EffectKind.DUMMY, rule=PHRASE_PREFIX + "player", text=m["who"])
    return [held, *(untargeted(e) for e in effects)]


def _held_hole(words: str) -> Effect:
    """The held words as one node: a named kind, or each of their sentences as far
    as it can be named or read by itself."""
    whole = placeholder("held", words)
    if not whole.rule.startswith(PHRASE_PREFIX):
        return whole
    pieces: list[Effect] = []
    for sentence in _sentences(words):
        piece = placeholder("held", sentence)
        if piece.rule.startswith(PHRASE_PREFIX):
            pieces += _player_unread(sentence) or [piece]
        else:
            pieces.append(piece)
    if len(pieces) == 1:
        return pieces[0]
    return Effect(kind=EffectKind.SEQUENCE, children=tuple(pieces), text=words)


def _held_ranges(line: str):
    """(line with a stand-in, held words), the smallest stretches first. A stretch
    is whole sentences, and none kept after it refers back to it; one that opens
    the ability starts after its cost or trigger."""
    text = re.sub(r"\s*\([^)]*\)", "", line).strip()
    sentences = _sentences(text)
    if not sentences:
        return
    heads = [""]
    cost = re.match(r"^[^.:]+: ", sentences[0])
    if cost:
        heads = [cost.group(0)]
    elif re.match(r"(?i)^(?:[\w' ]+ [\u2014-] )?(?:when|whenever|at) ", sentences[0]):
        heads = [
            sentences[0][: m.end()] for m in _TRIGGER_COMMA.finditer(sentences[0].partition('"')[0])
        ]
    n = len(sentences)
    for size in range(1, n + 1):
        for k in range(n - size, -1, -1):
            after = sentences[k + size :]
            if any(
                _REFERS_BACK.search(f" {x.lower()} ") or _NEEDS_EARLIER.search(x) for x in after
            ):
                continue
            for head in heads if k == 0 else [""]:
                held = " ".join(sentences[k : k + size])[len(head) :]
                lead = [head + (_STAND_IN if not head else _STAND_IN[0].lower() + _STAND_IN[1:])]
                yield " ".join(sentences[:k] + lead + after), held


def _keeps_an_instruction(ab) -> bool:
    """Whether anything besides the holes is an instruction: "Activate only once
    each turn" beside a held "Equip - Pay 3 life" is a restriction on nothing."""
    return any(
        n.kind is not EffectKind.NOTHING
        and not (n.kind is EffectKind.DUMMY and n.rule.startswith((PHRASE_PREFIX, "unread")))
        for e in ab.effects
        for n in e.walk()
        if not n.children
    )


def _settled(ab) -> bool:
    """An ability with nothing left to hold: it counts as read, or an instruction
    was read beside its placeholders and what refuses it is something else."""
    return placeheld(ab) or has_phrase_placeholder(ab) and _keeps_an_instruction(ab)


def _held_sentences(card, faces: list) -> list:
    """An ability refused whole because one sentence names what the old parser
    can't bind ("that player" with two candidates, "its controller", a pile it
    can't see): that sentence is the placeholder, and the rest stays read. A body
    that is nothing but the held words counts only if they are a named kind."""
    global _holding
    sources = getattr(card, "faces", ())
    if _holding or len(sources) != len(faces):
        return faces
    out = []
    for n, (face, src) in enumerate(zip(faces, sources)):
        lines = (getattr(src, "oracle_text", "") or "").split("\n")
        abilities = list(face.abilities)
        for at, line in enumerate(lines):
            if all(map(_settled, abilities)):
                break
            for changed, held in _held_ranges(line):
                text = "\n".join([*lines[:at], changed, *lines[at + 1 :]])
                bare = dataclasses.replace(
                    card,
                    faces=tuple(
                        dataclasses.replace(f, oracle_text=text) if f is src else f for f in sources
                    ),
                )
                _holding = True
                try:
                    read = parse_full(bare)[1].faces[n].abilities
                finally:
                    _holding = False
                if len(read) != len(abilities):
                    continue
                hit = next(
                    (
                        i
                        for i, (a, b) in enumerate(zip(abilities, read))
                        if not _settled(a)
                        and a.text != b.text
                        and placeheld(b)
                        and any(_is_stand_in(x) for e in b.effects for x in e.walk())
                    ),
                    None,
                )
                if hit is None:
                    continue
                words = held.replace(getattr(src, "name", card.name), "this")
                words = re.sub(r"(?i)^then ", "", words)
                hole = _held_hole(words)
                swapped = dataclasses.replace(
                    read[hit],
                    effects=_swapped(read[hit].effects, hole),
                    text=abilities[hit].text,
                )
                named = any(
                    not n.children
                    and not (n.kind is EffectKind.DUMMY and n.rule.startswith(PHRASE_PREFIX))
                    for n in hole.walk()
                )
                if placeheld(swapped) and (named or _keeps_an_instruction(swapped)):
                    abilities[hit] = swapped
                    break
        kept = {a.text for a in abilities if placeheld(a)}
        failures = tuple(x for x in face.failures if x.text not in kept)
        out.append(dataclasses.replace(face, abilities=tuple(abilities), failures=failures))
    return out


#: Words the old parser refuses whose removal leaves an ability it reads: a rider
#: on a modal choice, or an "if" condition. They are taken out, the rest is read,
#: and they stay as a placeholder ahead of it, so the engine keeps the ability off.
_HELD_RIDERS = (
    # "Choose one at random —" / "choose one that hasn't been chosen and you lose 2 life —"
    (
        re.compile(
            r"(?i)\b(?P<keep>choose (?:one|two)) (?P<held>(?:at random|that hasn't)[^—\n]*) —"
        ),
        "{keep} —",
    ),
    (
        re.compile(
            r"(?i)\b(?P<keep>choose one) (?P<held>at random\. if [^.\n]+, you choose one instead)\."
        ),
        "{keep} —",
    ),
    # "An opponent chooses one —"
    (re.compile(r"(?i)(?P<held>\ban opponent) chooses (?P<keep>one|two) —"), "choose {keep} —"),
    # "choose up to one —", "choose up to X, where X is ... —"
    (re.compile(r"(?i)\bchoose (?P<held>up to (?:one|two|x)\b[^—\n]*?) —"), "choose one —"),
    # "you may choose two. Each mode must target a different player."
    (
        re.compile(r"(?i)\b(?P<held>you may) choose (?P<keep>one|two)\. (?:each mode [^.\n]+\.)"),
        "choose {keep} —",
    ),
    # "{T}: Choose one. X is the number of spells you've cast this turn."
    (re.compile(r"(?i)\b(?P<keep>choose one)\. (?P<held>x is [^.\n]+)\.$"), "{keep} —"),
    # "..., you may sacrifice another creature. When you do, choose two —": reflexive (CR 603.12)
    (
        re.compile(
            r"(?i)(?P<held>\b(?:you may|exile|put|discard|sacrifice)\b[^—\n]*?\. when you [^,\n]+),"
            r" choose (?P<keep>one|two) —"
        ),
        "choose {keep} —",
    ),
    # an "if" clause the condition reader can't read
    (
        re.compile(
            r"(?i)(?P<lead>^|, |: |\. )(?P<held>(?:if|unless) [^,.\n\"]+(?:, [^,.\n\"]+ or [^,.\n\"]+)?), (?=\S)"
        ),
        "{lead}",
    ),
)


def _held_riders(card, faces: list) -> list:
    """An ability refused for one rider or condition: read without it, the words
    taken out kept as a placeholder ahead of what was read."""
    global _holding
    sources = getattr(card, "faces", ())
    if _holding or len(sources) != len(faces):
        return faces
    out = []
    for n, (face, src) in enumerate(zip(faces, sources)):
        lines = (getattr(src, "oracle_text", "") or "").split("\n")
        abilities = list(face.abilities)
        for at, line in enumerate(lines):
            if all(placeheld(a) for a in abilities):
                break
            line = re.sub(r"\s*\([^)]*\)", "", line).strip()
            for rx, keep in _HELD_RIDERS:
                m = rx.search(line)
                if not m or _NEEDS_EARLIER.search(m["held"].partition(".")[0]):
                    continue
                said = {k: v or "" for k, v in m.groupdict().items()}
                rest = line[m.end() :]
                if "lead" in said and said["lead"] != ", ":
                    rest = rest[:1].upper() + rest[1:]
                changed = line[: m.start()] + keep.format(**said) + rest
                text = "\n".join([*lines[:at], changed, *lines[at + 1 :]])
                bare = dataclasses.replace(
                    card,
                    faces=tuple(
                        dataclasses.replace(f, oracle_text=text) if f is src else f for f in sources
                    ),
                )
                _holding = True
                try:
                    read = parse_full(bare)[1].faces[n].abilities
                finally:
                    _holding = False
                if len(read) != len(abilities):
                    continue
                hit = next(
                    (
                        i
                        for i, (a, b) in enumerate(zip(abilities, read))
                        if not placeheld(a) and placeheld(b) and a.text != b.text and b.effects
                    ),
                    None,
                )
                if hit is None or not _keeps_an_instruction(read[hit]):
                    continue
                words = m["held"].replace(getattr(src, "name", card.name), "this")
                abilities[hit] = dataclasses.replace(
                    read[hit],
                    effects=(placeholder("rider", words), *read[hit].effects),
                    text=abilities[hit].text,
                )
                break
        kept = {a.text for a in abilities if placeheld(a)}
        failures = tuple(x for x in face.failures if x.text not in kept)
        out.append(dataclasses.replace(face, abilities=tuple(abilities), failures=failures))
    return out


#: Conditions the old parser reads, each naming what a body may refer back to:
#: "that player" / "that spell" / "its controller", a creature, the card itself
_STAND_IN_TRIGGERS = (
    (
        "target",
        "Whenever this creature becomes the target of a spell or ability an opponent controls, ",
    ),
    ("player", "Whenever an opponent casts a spell, "),
    ("player", "Whenever a player casts a spell, "),
    ("creature", "Whenever a creature an opponent controls dies, "),
    ("creature", "Whenever a creature you control attacks, "),
    ("this", "Whenever this creature attacks, "),
)
_TRIGGER_LINE = re.compile(r"(?i)^(?:when|whenever|at) ")


#: The commas inside a condition are a list's, closed by "or": "an artifact,
#: creature, or land"; anything else after a comma is the body
_LIST_END = re.compile(r", (?:and/)?or [^,]+$")
_LIST_GOES_ON = re.compile(r"^(?:(?:and/)?or |[^,.]{1,40}, (?:[^,.]{1,40}, )*(?:and/)?or )")


def _reads_as_trigger(condition: str) -> bool:
    from mtgfish.parser.triggers import parse_trigger

    stream = Stream.of(condition + ", you gain 97 life.")
    trigger = parse_trigger(stream)
    if trigger is None or stream.mark() == 0:
        return False
    # the whole condition, not "with power 4" of "with power 4, 5, or 6"
    rest = [t.text for t in stream.tokens[stream.mark() - 1 :][:3]]
    return rest == [",", "you", "gain"]


def _stand_in_triggers(condition: str):
    """The stand-ins that introduce something the condition itself introduces."""
    low = condition.lower()
    has = {
        "target": "becomes the target" in low,
        "player": bool(re.search(r"\b(?:opponent|player|spell)s?\b", low)),
        "creature": bool(re.search(r"\b(?:creature|permanent|artifact|token|land)s?\b", low)),
        "this": True,
    }
    return [t for needs, t in _STAND_IN_TRIGGERS if has[needs]]


def _held_triggers(card, faces: list) -> list:
    """An ability refused because its trigger condition can't be read: the
    condition is the placeholder (as the old parser keeps it, a trigger that
    watches no event) and the body is read. The old parser does this only when
    the body stands alone after the first comma; here the condition may hold
    commas ("attacks you, draws their second card each turn, or casts ...") and
    the body may refer to what the condition names ("that player", "its
    controller"), so it is read under a condition that names the same thing."""
    from mtgfish.parser.compile import _self_names
    from mtgfish.parser.dummies import UNREAD_PREFIX
    from mtgfish.parser.normalize import normalize
    from mtgfish.rules.cr600_spells_and_abilities.abilities import TriggerCondition

    global _holding
    sources = getattr(card, "faces", ())
    if _holding or len(sources) != len(faces):
        return faces
    out = []
    for n, (face, src) in enumerate(zip(faces, sources)):
        # the card's own name, short forms included, is "this" to the trigger reader
        lines = normalize(
            getattr(src, "oracle_text", "") or "", card_name=src.name, **_self_names(src)
        ).split("\n")
        types = str(getattr(src, "type_line", ""))
        is_permanent = not re.search(r"\b(?:Instant|Sorcery)\b", types)
        abilities = list(face.abilities)
        for at, line in enumerate(lines):
            if all(placeheld(a) or _settled(a) and not _unread_trigger(a) for a in abilities):
                break
            line = re.sub(r"\s*\([^)]*\)", "", line).strip()
            if not _TRIGGER_LINE.match(line) or re.search(r"\bnext\b", line.partition(",")[0]):
                continue
            if not (is_permanent or "this card" in line):
                continue  # a delayed trigger the spell creates (CR 603.7), not an ability
            hit = body = None
            for comma in _TRIGGER_COMMA.finditer(line):
                condition = line[: comma.start()]
                if _LIST_GOES_ON.match(line[comma.end() :]):
                    continue
                if "." in condition or '"' in condition or _reads_as_trigger(condition):
                    break  # the trigger is readable: what's refused is the body
                if "," in condition and not _LIST_END.search(condition):
                    continue
                body_words = line[comma.end() :].replace("that attacking player", "that player")
                for stand_in in _stand_in_triggers(condition):
                    text = "\n".join([*lines[:at], stand_in + body_words, *lines[at + 1 :]])
                    bare = dataclasses.replace(
                        card,
                        faces=tuple(
                            dataclasses.replace(f, oracle_text=text) if f is src else f
                            for f in sources
                        ),
                    )
                    _holding = True
                    try:
                        read = parse_full(bare)[1].faces[n].abilities
                    finally:
                        _holding = False
                    if len(read) != len(abilities):
                        continue
                    hit = next(
                        (
                            i
                            for i, (a, b) in enumerate(zip(abilities, read))
                            if not placeheld(a)
                            and a.text != b.text
                            and placeheld(b)
                            and _keeps_an_instruction(b)
                            and not any(
                                x.kind is EffectKind.DUMMY and x.rule.startswith(UNREAD_PREFIX)
                                for e in b.effects
                                for x in e.walk()
                            )
                        ),
                        None,
                    )
                    if hit is not None:
                        body = read[hit]
                        break
                if hit is not None:
                    break
            if hit is None:
                continue
            words = condition
            hole = placeholder("trigger", words)
            if hole.rule.startswith(PHRASE_PREFIX):
                head = [
                    w.lower().replace("'", "") for w in re.findall(r"[A-Za-z][A-Za-z']*", words)
                ]
                hole = dataclasses.replace(
                    hole, rule=UNREAD_PREFIX + "-".join(["trigger", *head[1:4]])
                )
            abilities[hit] = dataclasses.replace(
                body,
                effects=(hole, *body.effects),
                trigger=TriggerCondition(text=words),
                text=abilities[hit].text,
            )
        kept = {a.text for a in abilities if placeheld(a)}
        failures = tuple(x for x in face.failures if x.text not in kept)
        out.append(dataclasses.replace(face, abilities=tuple(abilities), failures=failures))
    return out


def _unread_trigger(ab) -> bool:
    return any(
        x.kind is EffectKind.DUMMY and x.rule.startswith("unread-trigger-")
        for e in ab.effects
        for x in e.walk()
    )


#: "As this enchantment enters, choose Khans or Dragons." (the Sieges, Battle of
#: Hoover Dam): each "• Khans - <ability>" line under it is an ability the
#: permanent has only if that option was chosen as it entered (CR 614.12)
_CHOICE_OF_TWO = re.compile(r"\bchoose (?P<a>[A-Z][\w']*) or (?P<b>[A-Z][\w']*)\.")
_OPTION_LINE = re.compile(r"^• (?P<label>[A-Z][\w']*) [—-] (?P<body>[A-Z{].+)$")


def _chosen_options(card, faces: list) -> list:
    """Each option's ability read as written, under a placeholder condition "as
    long as <option> was chosen". The old parser takes such a line for a
    sentence starting with a bullet and refuses it."""
    from mtgfish.rules.kernel.query import Condition, ConditionKind

    sources = getattr(card, "faces", ())
    if len(sources) != len(faces):
        return faces
    out = []
    for face, src in zip(faces, sources):
        text = getattr(src, "oracle_text", "") or ""
        m = _CHOICE_OF_TWO.search(text)
        if m is None or not any(
            t.startswith("• ") and not placeheld(a) for a in face.abilities for t in [a.text]
        ):
            out.append(face)
            continue
        labels = {m["a"], m["b"]}
        lines, chosen = [], []
        for line in text.split("\n"):
            o = _OPTION_LINE.match(line.strip())
            if o is not None and o["label"] in labels:
                lines.append(o["body"])
                chosen.append(o["label"])
            else:
                lines.append(line)
        if not chosen:
            out.append(face)
            continue
        bare = dataclasses.replace(
            card,
            faces=tuple(
                dataclasses.replace(f, oracle_text="\n".join(lines)) if f is src else f
                for f in sources
            ),
        )
        _, read, _ = parse_full(bare)
        inner = read.faces[list(sources).index(src)].abilities
        if len(inner) != len(face.abilities):
            out.append(face)
            continue
        abilities, k = [], 0
        for a, b in zip(face.abilities, inner):
            if a.text.startswith("• "):
                label = chosen[k] if k < len(chosen) else None
                k += 1
                if label is not None and not placeheld(a) and placeheld(b) and b.effects:
                    cond = Condition(
                        kind=ConditionKind.UNPARSED, text=f"as long as {label} was chosen"
                    )
                    wrapped = Effect(
                        kind=EffectKind.CONDITIONAL, condition=cond, children=tuple(b.effects)
                    )
                    a = dataclasses.replace(b, effects=(wrapped,), text=a.text)
            abilities.append(a)
        kept = {a.text for a in abilities if placeheld(a)}
        failures = tuple(x for x in face.failures if x.text not in kept)
        out.append(dataclasses.replace(face, abilities=tuple(abilities), failures=failures))
    return out


def full_report(top: int, examples: int = 2, queue: str | None = None) -> None:
    """What the mesh, with every unread stretch a named placeholder, actually
    reads - not a projection: the placeholders go through every pass after the
    instructions, as the old parser's readings do."""
    from mtgfish.data.db import CardDatabase
    from mtgfish.parser.compile import understood, working

    db = CardDatabase()
    db.registry()
    cards, blockers, parts = Counter(), Counter(), Counter()
    eg: dict[str, list] = {}
    #: the phrases of abilities whose every instruction is a placeholder, by
    #: pattern: what to read next, and how many cards each would free
    whole, whole_cards, whole_eg = Counter(), Counter(), {}
    for i, card in enumerate(db.iter_by_play_rate()):
        if i >= top:
            break
        old, full, state = parse_full(card)
        if not any(f.abilities or f.failures for f in full.faces):
            continue
        cards["cards with text"] += 1
        o_abs = [a for f in old.faces for a in f.abilities]
        f_abs = [a for f in full.faces for a in f.abilities]
        lost = [
            x for f in full.faces for x in f.failures if x.text not in {a.text for a in f.abilities}
        ]
        if not lost and all(understood(a) for a in o_abs):
            cards["old parser: fully read"] += 1
        if not lost and all(understood(a) and not has_phrase_placeholder(a) for a in f_abs):
            cards["mesh: fully read, no placeholders"] += 1
        if not lost and all(working(a) for a in f_abs):
            cards["mesh: working"] += 1
        if not lost and all(placeheld(a, outlines=True) for a in f_abs):
            cards["mesh: read with named placeholders, whole-body placeholders counted"] += 1
        bad = []
        for a in f_abs:
            for e in a.effects:
                for n in e.walk():
                    if n.kind is EffectKind.DUMMY and n.rule.startswith(PHRASE_PREFIX):
                        parts[n.rule] += 1
                    if n.condition.is_unparsed:
                        parts["phrase-condition"] += 1
            if not placeheld(a):
                if a.unparsed:
                    f = next(
                        (x for fc in full.faces for x in fc.failures if x.text == a.text), None
                    )
                    bad.append(
                        f"refused whole: {f.rule}: {f.reason[:50]}" if f else "refused whole"
                    )
                elif any(n.kind is EffectKind.UNPARSED for e in a.effects for n in e.walk()):
                    bad.append("an unparsed instruction")
                elif placeheld(a, outlines=True):
                    bad.append("every instruction a placeholder")
                    for e in a.effects:
                        for n in e.walk():
                            if (
                                n.kind is EffectKind.DUMMY
                                and n.rule.startswith(PHRASE_PREFIX)
                                and n.text
                            ):
                                pattern = normalise(n.text, card.name)[0]
                                whole[pattern] += 1
                                whole_eg.setdefault(pattern, (card.name, n.text))
                else:
                    k = Stream.of(a.text).text()
                    why = next(
                        (v for kk, v in state["holes_why"].items() if k.endswith(kk)), None
                    ) or next((v for kk, v in state["why"].items() if k.endswith(kk)), None)
                    bad.append(
                        "body outline: " + (_why_category(why) if why else "never reached the glue")
                    )
        bad += [f"line made no ability: {x.rule}: {x.reason[:40]}" for x in lost]
        if not bad:
            cards["mesh: read with named placeholders"] += 1
            continue
        if set(bad) == {"every instruction a placeholder"}:
            for a in f_abs:
                if not placeheld(a):
                    for e in a.effects:
                        for n in e.walk():
                            if (
                                n.kind is EffectKind.DUMMY
                                and n.rule.startswith(PHRASE_PREFIX)
                                and n.text
                            ):
                                whole_cards[normalise(n.text, card.name)[0]] += 1
        for b in set(bad):
            blockers[b] += 1
            eg.setdefault(b, [])
            if len(eg[b]) < examples:
                eg[b].append(
                    f"{card.name}: {next((a.text for a in f_abs if not placeheld(a)), '')[:100]}"
                )
    n = cards["cards with text"]
    print(f"top {top} cards:")
    for k, v in cards.items():
        print(f"  {k}: {v:,} ({v / n:.1%})")
    print("\nnamed placeholders, by part:")
    for k, v in parts.most_common():
        print(f"  {v:7,}  {k}")
    if queue:
        lines = [
            "abilities\tcards blocked only by such abilities\tpattern\texample card\texample words"
        ]
        for pattern, count in whole.most_common():
            name, words = whole_eg[pattern]
            lines.append(f"{count}\t{whole_cards[pattern]}\t{pattern}\t{name}\t{words}")
        Path(queue).write_text("\n".join(lines) + "\n")
        print(f"\nwrote {len(whole):,} whole-body patterns to {queue}")
    print("\ncards not read even with named placeholders, by blocker (a card can have several):")
    for k, v in blockers.most_common():
        print(f"  {v:7,}  {k}")
        for e in eg[k]:
            print(f"             e.g. {e}")


def project(top: int, examples: int = 3) -> None:
    """Cards fully read, and working, if each stretch the mesh can't read became a
    named placeholder (read, not built by the engine) - and, for the cards that
    still aren't, what stops them."""
    from mtgfish.data.db import CardDatabase
    from mtgfish.parser import parse_card
    from mtgfish.parser.compile import _unread_cost, understood, working
    from mtgfish.parser.dummies import APPROXIMATE, UNREAD_PREFIX

    def lookup(table, ab):
        k = Stream.of(ab.text).text()
        found = table.get(k)
        if found is None:
            found = next((v for kk, v in table.items() if k.endswith(kk)), None)
        return found

    def outside(ab, failures) -> str | None:
        """What, other than the instructions, the old parser can't read."""
        if ab.unparsed:
            f = failures.get(ab.text)
            return f"refused whole: {f.rule}: {f.reason[:50]}" if f else "refused whole"
        rules = [n.rule for e in ab.effects for n in e.walk() if n.kind is EffectKind.DUMMY]
        if any(
            r.startswith(UNREAD_PREFIX + "trigger-") for r in rules
        ):  # not "unread-triggered-", a body
            return "trigger: can't be read"
        if any(r in APPROXIMATE for r in rules):
            return (
                "trigger or other part: read short ("
                + next(r for r in rules if r in APPROXIMATE)
                + ")"
            )
        if _unread_cost(ab):
            return "cost: can't be read"
        if ab.activation_condition is not None and ab.activation_condition.is_unparsed:
            return "activation restriction: can't be read"
        if ab.static_condition is not None and ab.static_condition.is_unparsed:
            return "static condition: can't be read"
        gate = getattr(ab.trigger, "intervening_if", None) if ab.trigger is not None else None
        if gate is not None and gate.is_unparsed:
            return "trigger's 'if': can't be read"
        return None

    db = CardDatabase()
    db.registry()
    cards, abilities_by, alone, touched = Counter(), Counter(), Counter(), Counter()
    eg: dict[str, list] = {}
    for i, card in enumerate(db.iter_by_play_rate()):
        if i >= top:
            break
        old = parse_card(card)
        with meshed("mesh") as state:
            mesh = parse_card(card)
        statuses = []
        for fo, fm in zip(old.faces, mesh.faces):
            pairs = (
                list(zip(fo.abilities, fm.abilities))
                if len(fo.abilities) == len(fm.abilities)
                else [(a, a) for a in fo.abilities]
            )
            failures = {f.text: f for f in fo.failures}
            texts = {a.text for a in fo.abilities}
            for f in fo.failures:
                if f.text not in texts:
                    statuses.append(
                        ("blocked", f"line made no ability: {f.rule}: {f.reason[:40]}", f.text)
                    )
            for ao, am in pairs:
                if understood(ao):
                    statuses.append(("working" if working(ao) else "read", None, ao.text))
                    continue
                if understood(am):
                    statuses.append(("working" if working(am) else "read", None, ao.text))
                    abilities_by["newly read by the mesh"] += 1
                    continue
                problem = outside(ao, failures)
                if problem is None:
                    holes = lookup(state["holes"], ao)
                    if holes:
                        n = min(len(holes), 3)
                        statuses.append((f"holes{n}", None, ao.text))
                        abilities_by[
                            f"instructions: {n}{'+' if n == 3 else ''} stretch(es) short"
                        ] += 1
                        continue
                    why = lookup(state["holes_why"], ao) or lookup(state["why"], ao)
                    problem = "instructions: " + (
                        _why_category(why) if why else "never reached the glue"
                    )
                statuses.append(("blocked", problem, ao.text))
                abilities_by[problem] += 1
        if not statuses:
            continue
        cards["cards with text"] += 1
        for label, allowed in (
            ("old parser", None),
            ("mesh", {"working", "read"}),
            ("mesh + one-stretch holes as placeholders", {"working", "read", "holes1"}),
            (
                "mesh + every hole as a placeholder",
                {"working", "read", "holes1", "holes2", "holes3"},
            ),
        ):
            if allowed is None:
                full = old.fully_parsed
                work = full and all(working(a) for f in old.faces for a in f.abilities)
            else:
                full = all(st in allowed for st, _, _ in statuses)
                work = all(st == "working" for st, _, _ in statuses)
            if full:
                cards[f"{label}: fully read"] += 1
                cards[
                    f"{label}: read but not on the engine" if not work else f"{label}: working"
                ] += 1
        blockers = {problem for st, problem, _ in statuses if st == "blocked"}
        if blockers:
            cards["not fully read even with every hole a placeholder"] += 1
            for b in blockers:
                touched[b] += 1
            if len(blockers) == 1:
                b = next(iter(blockers))
                alone[b] += 1
                eg.setdefault(b, [])
                if len(eg[b]) < examples:
                    eg[b].append((card.name, next(t for st, pr, t in statuses if pr == b)))
    print(f"top {top} cards:")
    for k, v in cards.items():
        print(f"  {k}: {v:,}")
    print("\nabilities the old parser doesn't fully read, by what stops them:")
    for k, v in abilities_by.most_common():
        print(f"  {v:6,}  {k}")
    print("\ncards still not fully read (with every hole a placeholder), by blocker:")
    print(
        "  alone = the only thing between the card and fully read; touched = cards it blocks at all"
    )
    print(f"  {'alone':>6} {'touched':>8}  blocker")
    for k, v in sorted(touched.items(), key=lambda kv: -alone[kv[0]]):
        if alone[k] or v >= 50:
            print(f"  {alone[k]:6,} {v:8,}  {k}")
            for name, text in eg.get(k, []):
                print(f"{'':20}e.g. {name}: {text[:90]}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=5000, help="the most played N cards")
    ap.add_argument("--show", type=int, default=12, help="examples of each outcome to print")
    ap.add_argument(
        "--dump", help="write every newly read ability, with its reading explained, to this file"
    )
    ap.add_argument(
        "--holes",
        help="write every 'one stretch short' phrase, with its count and examples, to this file",
    )
    ap.add_argument(
        "--project",
        action="store_true",
        help="only count cards read if every hole were a placeholder",
    )
    ap.add_argument(
        "--queue",
        help="with --full: write the phrases of abilities whose every instruction is a placeholder, by pattern",
    )
    ap.add_argument(
        "--full",
        action="store_true",
        help="count what the mesh reads with every unread stretch a named placeholder",
    )
    args = ap.parse_args()
    if args.project:
        project(args.top, args.show)
        return 0
    if args.full:
        full_report(args.top, args.show, args.queue)
        return 0
    from mtgfish.data.db import CardDatabase
    from mtgfish.parser import parse_card
    from mtgfish.parser.compile import has_unread_placeholder, parsed, working
    from mtgfish.parser.explain import explain_ability

    def ok(ab) -> bool:
        return parsed(ab) and not has_unread_placeholder(ab)

    def key(ab) -> str:
        return Stream.of(ab.text).text()

    def why_of(state, k):
        """The glue's reason, recorded under the effect's own words (after a cost or trigger)."""
        return state["why"].get(k) or next(
            (v for kk, v in state["why"].items() if k.endswith(kk)), None
        )

    db = CardDatabase()
    db.registry()
    tally, gaps, glue_used, cards = Counter(), Counter(), Counter(), Counter()
    gaps_new = {"mesh": Counter(), "deep": Counter()}
    one_short, one_short_eg = Counter(), {}
    one_short_all: dict[str, list] = {}
    dump: list[str] = []
    examples: dict[str, list] = {"differ": [], "new mesh": [], "new deep": [], "changed": []}
    for i, card in enumerate(db.iter_by_play_rate()):
        if i >= args.top:
            break
        name = card.name
        old = parse_card(card)
        runs = {}
        for mode in ("split", "mesh", "deep"):
            with meshed(mode) as state:
                runs[mode] = (parse_card(card), state)
        for label, pc in (("old", old), ("mesh", runs["mesh"][0]), ("deep", runs["deep"][0])):
            if pc.fully_parsed:
                cards[f"fully read: {label}"] += 1
            abilities = [a for f in pc.faces for a in f.abilities]
            if abilities and all(parsed(a) and working(a) for a in abilities):
                cards[f"working:    {label}"] += 1
        split_state = runs["split"][1]
        faces = zip(old.faces, runs["split"][0].faces, runs["mesh"][0].faces, runs["deep"][0].faces)
        for fo, fs, fm, fd in faces:
            if not (
                len(fo.abilities) == len(fs.abilities) == len(fm.abilities) == len(fd.abilities)
            ):
                tally["(ability count differs; face skipped)"] += 1
                continue
            refused = {Stream.of(f.text).text(): f"{f.rule}: {f.reason}" for f in fs.failures}
            for ao, as_, am, ad in zip(fo.abilities, fs.abilities, fm.abilities, fd.abilities):
                if not ao.text or not (ao.effects or as_.effects or am.effects or ad.effects):
                    continue
                k = key(ao)
                if ok(ao):
                    for label, a in (("mesh", am), ("deep", ad)):
                        if canon(a.effects) != canon(ao.effects) or not ok(a):
                            tally[f"old reads, {label.upper()} CHANGES IT"] += 1
                            examples["changed"].append(
                                (label, name, ao.text, kinds(ao.effects), kinds(a.effects))
                            )
                    glued = split_state["glued"].get(k) or next(
                        (v for kk, v in split_state["glued"].items() if k.endswith(kk)), None
                    )
                    if not ok(as_):
                        tally["glue check: glue can't split it"] += 1
                        why = why_of(split_state, k) or "refused after the glue: " + refused.get(
                            k, "?"
                        )
                        gaps[why[:70]] += 1
                    elif not glued:
                        tally["glue check: no glue in it (trivially the same)"] += 1
                    else:
                        glue_used.update(glued)
                        if canon(as_.effects) == canon(ao.effects):
                            tally["glue check, glue used: identical"] += 1
                        elif kinds(as_.effects) == kinds(ao.effects):
                            tally["glue check, glue used: same shape, details differ"] += 1
                            examples["differ"].append(
                                (
                                    name,
                                    ao.text,
                                    kinds(as_.effects),
                                    canon(as_.effects)[:300],
                                    canon(ao.effects)[:300],
                                )
                            )
                        else:
                            tally["glue check, glue used: different shape"] += 1
                            examples["differ"].append(
                                (name, ao.text, kinds(as_.effects), kinds(ao.effects), "")
                            )
                    continue
                for label, a, st in (("mesh", am, runs["mesh"][1]), ("deep", ad, runs["deep"][1])):
                    if ok(a):
                        tally[f"old can't read: {label} reads"] += 1
                        if label == "mesh" or not ok(am):
                            examples[f"new {label}"].append((name, ao.text, kinds(a.effects)))
                            dump.append(f"## {name} [{label}]\n{ao.text}\n\n{explain_ability(a)}\n")
                    else:
                        tally[f"old can't read: {label} can't either"] += 1
                        if label == "mesh":
                            holes = st["holes"].get(k) or next(
                                (v for kk, v in st["holes"].items() if k.endswith(kk)), None
                            )
                            if holes is not None:
                                tally[
                                    f"old can't read: mesh reads all but {min(len(holes), 3)}{'+' if len(holes) >= 3 else ''} stretch(es)"
                                ] += 1
                                if len(holes) == 1:
                                    one_short[" ".join(holes[0].split()[:5])] += 1
                                    one_short_eg.setdefault(
                                        " ".join(holes[0].split()[:5]), (name, holes[0])
                                    )
                                    one_short_all.setdefault(
                                        " ".join(holes[0].split()[:5]), []
                                    ).append((name, holes[0]))
                        why = why_of(st, k)
                        gaps_new[label][
                            why[:60] if why else "outside the effects (trigger, cost, referents)"
                        ] += 1
    if args.dump:
        Path(args.dump).write_text("\n".join(dump))
    if args.holes:
        lines = ["count\tphrase (first five words)\texamples (card: the whole stretch)"]
        for k, v in one_short.most_common():
            egs = one_short_all[k]
            lines.append(f"{v}\t{k}\t" + " | ".join(f"{n}: {h}" for n, h in egs[:3]))
        Path(args.holes).write_text("\n".join(lines) + "\n")
    print(f"top {args.top} cards, abilities:")
    for k, v in sorted(tally.items()):
        print(f"  {k}: {v:,}")
    used = sum(v for k, v in tally.items() if k.startswith("glue check, glue used"))
    if used:
        print(
            f"  -> where the glue did the joining, it matches the old parser exactly on "
            f"{tally['glue check, glue used: identical'] / used:.1%} ({tally['glue check, glue used: identical']:,} of {used:,})"
        )
    print("  glue used in those: " + ", ".join(f"{k} {v}" for k, v in glue_used.most_common()))
    print("\ncards:")
    for k, v in sorted(cards.items()):
        print(f"  {k}: {v:,}")
    print("\nwhy the glue couldn't split an ability the old parser reads (top reasons):")
    for k, v in gaps.most_common(15):
        print(f"  {v:5}  {k}")
    print("\nwhat stops the deep mesh where the old parser fails (top reasons):")
    for k, v in gaps_new["deep"].most_common(25):
        print(f"  {v:5}  {k}")
    print("\nabilities one stretch short: the stretch (first five words), how many, an example")
    for k, v in one_short.most_common(40):
        print(f"  {v:5}  {k:45}  {one_short_eg[k][0]}: {one_short_eg[k][1][:70]}")
    for label in ("mesh", "deep"):
        print(f"\nnewly read by the {label} (sample):")
        for name, text, k in examples[f"new {label}"][: args.show]:
            print(f"  {name}: {text[:150]}\n     -> {k}")
    print("\nread by the old parser, changed by the mesh (should be none):")
    for label, name, text, k, k2 in examples["changed"][: args.show]:
        print(f"  [{label}] {name}: {text[:110]}\n     old: {k}\n     now: {k2}")
    print("\nwhere split and old differ (sample):")
    for e in examples["differ"][: args.show]:
        print(
            f"  {e[0]}: {e[1][:110]}\n     mesh: {e[2]}\n     old:  {e[3]}"
            + (f"\n     old:  {e[4]}" if e[4] else "")
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

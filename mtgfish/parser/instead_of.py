""""A. If <condition>, B instead": B in place of A (CR 608.2c, 614.1a).

``clauses._fold_instead`` reads the plain ones, where both are the same
instruction and nothing in the second looks back at the first. Here are the
rest: one target for both, chosen once as the spell is cast, which the
condition or B calls "that creature", "that spell" or "that player"; a
condition about what the ability triggered on; "those creatures", the group A
is about; and a whole sentence replaced by another.

Each returns what the instructions so far become, or None where it can't be
said plainly what is replaced.
"""
from __future__ import annotations

from dataclasses import replace

from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.enums import CardType
from ..rules.kernel.query import Condition, ConditionKind, ControllerRelation, ObjectFilter, PlayerFilter, PlayerScope

_IT = ObjectFilter(remembered=True)
_TARGETED = frozenset({PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT})
_THAT_PLAYER = PlayerFilter(PlayerScope.REFERRED_PLAYER)

#: What "that <noun>" can be said of, by the card types of a target.
_NOUNS = {
    "creature": CardType.CREATURE, "land": CardType.LAND, "artifact": CardType.ARTIFACT, "enchantment": CardType.ENCHANTMENT,
    "planeswalker": CardType.PLANESWALKER,
}


def _asked_about(said) -> tuple[str, str]:
    """"that land is a Plains" -> ("that", "land"); "it's a Unicorn" -> ("it", "")."""
    words = [t.lower for t in said]
    start = words.index("if") + 1 if "if" in words else 0
    for i, word in enumerate(words[start:], start):
        if word in ("that", "the") and i + 1 < len(words) and words[i + 1] in (*_NOUNS, "permanent", "spell", "card", "token", "player"):
            return "that", words[i + 1]
        if word in ("it", "it's"):
            return "it", ""
        if word == ",":
            break
    return "", ""


def _looks_back(condition) -> bool:
    if condition is None or condition.kind is ConditionKind.MANA_WAS_SPENT:
        return False
    return bool(condition.filter is not None and condition.filter.remembered) or any(map(_looks_back, condition.operands or ()))


def _of_the_event(condition: Condition) -> Condition | None:
    """The condition asked of what the ability triggered on, whatever has been done since."""
    if condition.operands:
        operands = tuple(_of_the_event(each) if _looks_back(each) else each for each in condition.operands)
        return None if None in operands else replace(condition, operands=operands)
    if condition.kind is not ConditionKind.REMEMBERED_MATCHES:
        return None
    return replace(condition, kind=ConditionKind.TRIGGER_OBJECT_MATCHES, filter=replace(condition.filter, remembered=False))


def _names_its_own(effect: Effect) -> bool:
    """Whether it chooses a target, or speaks of a player nothing here names."""
    for node in effect.walk():
        if node.is_targeted or node.same_target or node.players is not None and node.players.scope in _TARGETED:
            return True
        for spec in (node.targets, node.damage_source):
            if spec is not None and ControllerRelation.SPECIFIC in (spec.controller, spec.owner):
                return True
    return False


def _the_one_target(effects: list[Effect]) -> tuple[Effect, list[Effect]] | None:
    """The one target these instructions have, and the instructions done to it as "it" or "that player"."""
    nodes = [n for e in effects for n in e.walk() if n.is_targeted]
    if len(nodes) != 1:
        return None
    (node,) = nodes
    if node.same_target or node.distinct_from_earlier_targets or node.divided:
        return None
    if node.players is not None:
        if node.players.scope not in _TARGETED or node.targets is not None:
            return None
        named = Effect(EffectKind.NOTHING, players=node.players, is_targeted=True, text="target player")
        acting = replace(node, players=_THAT_PLAYER, is_targeted=False)
    elif node.targets is None or node.targets.includes_players:
        return None  # "any target": the remembered are objects
    else:
        named = Effect(EffectKind.NOTHING, targets=node.targets, is_targeted=True, text="the target")
        acting = replace(node, targets=_IT, is_targeted=False)

    def swapped(effect: Effect) -> Effect:
        if effect is node:
            return acting
        children = tuple(map(swapped, effect.children))
        return replace(effect, children=children) if any(a is not b for a, b in zip(children, effect.children)) else effect

    return named, [swapped(effect) for effect in effects]


def _deals_to_nobody(effect: Effect) -> bool:
    return effect.kind is EffectKind.DAMAGE and effect.targets is None and effect.players is None


def _can_be(node_targets: ObjectFilter, noun: str) -> bool:
    """Whether "that <noun>" can be the target of this description."""
    kind = _NOUNS.get(noun)
    if kind is None:
        return True
    types = node_targets.types_all | node_targets.types_any
    return not node_targets.types_none & kind and (not types or bool(types & kind))


def _the_same_ones(said: ObjectFilter | None, about: ObjectFilter) -> bool:
    """Whether "it", "those creatures" is the group ``about`` describes."""
    if said is None or not said.remembered:
        return False
    return replace(said, types_all=CardType.NONE) == _IT and said.types_all in about.types_all


def in_place_of(effects: list[Effect], said, whole: bool) -> list[Effect] | None:
    """``effects`` with the last, an "if ... instead", put in place of what it replaces. ``said``: its tokens.
    ``whole``: everything before it is one sentence."""
    last = effects[-1]
    if len(effects) < 2 or not last.children or last.is_targeted:
        return None
    before, body = effects[-2], list(last.children)
    if before.kind is EffectKind.IF_YOU_DO and before.children:
        # "You may pay {G/W}. If you do, put a counter on it. If it's a Unicorn, put two counters on it instead."
        inner = in_place_of([*before.children, last], said, len(before.children) == 1)
        return None if inner is None else [*effects[:-2], replace(before, children=tuple(inner))]
    if before.kind in (EffectKind.CONDITIONAL, EffectKind.CHOOSE_MODE, EffectKind.DELAYED_TRIGGER) or any(map(_names_its_own, body)):
        return None
    same = len(body) == 1 and body[0].kind is before.kind
    if same:
        replaced, kept = [before], effects[:-2]
        if body[0].duration != before.duration:
            return None
    elif whole:
        replaced, kept = effects[:-1], []
    else:
        return None
    if any(e.kind is EffectKind.SEARCH_LIBRARY for e in replaced):
        return None  # "Reveal those cards, put them into your hand": what follows is said of either
    condition = last.condition
    how, noun = _asked_about(said)
    if condition.kind is ConditionKind.WON_THE_CLASH:
        # "Clash with an opponent, then return target creature to its owner's hand. If you win, ... instead" (Whirlpool Whelm)
        clash = next((i for i, e in enumerate(effects) if e.kind is EffectKind.CLASH), None)
        if clash is None or clash >= len(effects) - 2:
            return None
        replaced, kept = effects[clash + 1 : -1], effects[: clash + 1]

    def fold(condition, then, otherwise):
        if len(then) == 1 and then[0].kind is EffectKind.OPTIONAL:
            # "If that creature is attacking, you *may* put it on top of its owner's library instead": if you don't, it
            # is returned to its owner's hand (Sweep Away).
            then = [*then, Effect(EffectKind.IF_YOU_DONT, children=tuple(otherwise), text="if you don't")]
        return replace(last, condition=condition, keywords=(), children=tuple(then), otherwise=tuple(otherwise), text="if ... instead")

    if any(n.is_targeted for e in replaced for n in e.walk()):
        found = _the_one_target(replaced)
        if found is None:
            return None
        named, acting = found
        if len(body) == 1 and _deals_to_nobody(body[0]):
            # "It deals 5 damage instead if that target is white and/or blue" (Lithomantic Barrage): to the same one.
            if len(acting) != 1 or acting[0].kind is not EffectKind.DAMAGE:
                return None
            body = [replace(acting[0], amount=body[0].amount)]
        if _looks_back(condition) and how == "that" and (named.targets is None or not _can_be(named.targets, noun)):
            condition = _of_the_event(condition)
            if condition is None:
                return None
        return [*kept, named, fold(condition, body, acting)]
    if any(map(_deals_to_nobody, body)):
        return None
    about = before.targets if same else None
    refers = any(n.targets is not None and n.targets.remembered for e in body for n in e.walk())
    if about is not None and about.remembered:
        return [*kept, fold(condition, body, replaced)]  # "it", throughout, is what the ability is about
    if _looks_back(condition):
        if how != "that" or about is not None and not about.source_only and about.types_all & _NOUNS.get(noun, CardType.NONE):
            return None
        condition = _of_the_event(condition)
        if condition is None:
            return None
    if refers:
        # "Creatures you control get +1/+1. If ..., those creatures get +2/+2 instead"; "equipped creature ... it".
        if about is None or about.up_to or not _the_same_ones(body[0].targets, about) or len(list(body[0].walk())) != 1:
            return None
        body = [replace(body[0], targets=about)]
    return [*kept, fold(condition, body, replaced)]

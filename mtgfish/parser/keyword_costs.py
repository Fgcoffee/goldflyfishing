"""Keywords given with a cost a later sentence says: "gains flashback until
end of turn. *The flashback cost is equal to its mana cost.*" (CR 113.3,
702.34a). The cost is the mana cost of each object that has the ability
(``CostKind.OWN_MANA_COST``), worked out as the ability is given to it."""

from __future__ import annotations

from ..rules.cr100_game_concepts.cr118_costs import Cost, CostComponent, CostKind
from ..rules.kernel.query import Value, ValueKind
from .tokens import Stream

#: Keywords that mean nothing without a cost: never given without one.
NEEDS_A_COST = frozenset({
    "blitz", "bestow", "dash", "disturb", "embalm", "emerge", "encore", "escape", "eternalize", "evoke", "flashback",
    "foretell", "harmonize", "madness", "mayhem", "miracle", "mutate", "ninjutsu", "overload", "plot", "replicate",
    "scavenge", "sneak", "spectacle", "unearth", "warp",
})

_WHOSE = ("its", "their", "that card's", "that spell's", "the card's", "the spell's")


def cost_said_next(stream: Stream, keyword: str) -> Cost | None:
    """The cost the next sentence gives this keyword; the cursor stays."""
    mark = stream.mark()
    while not stream.done and stream.peek().text != ".":
        stream.next()
    cost = _said(stream, keyword.lower())
    stream.reset(mark)
    return cost


def cost_from_mana_value(stream: Stream) -> Cost | None:
    """"encore {X}, *where X is its mana value*" (Sliver Gravemother)."""
    mark = stream.mark()
    stream.skip_punct(",")
    if stream.accept_phrase("where X is its mana value"):
        return Cost((CostComponent(CostKind.OWN_MANA_COST, scale=Value(kind=ValueKind.MANA_VALUE), text="its mana value"),))
    stream.reset(mark)
    return None


def keyword_cost_tail(stream: Stream, effect) -> object | None:
    """Steps over that sentence, once its cost is in the ability given."""
    if stream.peek().text != ".":
        return None
    for keyword in _given_at_its_own_cost(effect):
        mark = stream.mark()
        if _said(stream, keyword) is not None:
            return effect
        stream.reset(mark)
    return None


def _said(stream: Stream, keyword: str) -> Cost | None:
    stream.skip_punct(".")
    if not stream.accept("the", "its") or not stream.accept_phrase(keyword) or not stream.accept_phrase("cost is equal to"):
        return None
    if not any(stream.accept_phrase(whose) for whose in _WHOSE) or not stream.accept_phrase("mana cost"):
        return None
    less = 0
    if stream.accept_phrase("reduced by"):
        symbol = stream.next().text.strip("{}")
        if not symbol.isdigit():
            return None
        less = int(symbol)
    own = CostComponent(CostKind.OWN_MANA_COST, amount=Value.of(less), text="its mana cost")
    if not stream.accept("plus"):
        return Cost((own,)) if stream.done or stream.peek().text == "." else None
    # "plus exile three other cards from your graveyard" (CR 702.138a).
    more = _rest_of_the_cost(stream)
    return Cost((own, *more.components)) if more is not None else None


def _rest_of_the_cost(stream: Stream) -> Cost | None:
    from .costs import parse_cost

    words = []
    while not stream.done and stream.peek().text != ".":
        words.append(stream.next().text)
    found, _ = parse_cost(" ".join(words))
    return found


def _given_at_its_own_cost(node) -> set[str]:
    """The keywords of the abilities in an effect that charge the object's own mana cost."""
    from dataclasses import fields, is_dataclass

    found: set[str] = set()
    if isinstance(node, (tuple, list)):
        for one in node:
            found |= _given_at_its_own_cost(one)
    elif is_dataclass(node) and not isinstance(node, type):
        keyword = getattr(node, "keyword", "")
        for field in fields(node):
            found |= _given_at_its_own_cost(getattr(node, field.name))
        if isinstance(node, CostComponent) and node.kind is CostKind.OWN_MANA_COST:
            found.add("")
        if keyword and "" in found:
            found.discard("")
            found.add(keyword.lower())
    return found

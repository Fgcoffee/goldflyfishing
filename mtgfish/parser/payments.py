"""Paying as an instruction: "you may pay {E}{E}", "pay any amount of life".

Not a price of activation but something done as an ability resolves (CR
118.12, 608.2c-d), whose "if you do" asks whether it was paid. An amount the
payer chooses then ("any amount of {E}", "one or more {E}") is
``ValueKind.CHOSEN_AS_PAID``, at least its ``constant``; what was paid is the
"that much" of the next sentence and "the amount of {E} paid this way" of a
later one.
"""

from __future__ import annotations

from ..rules.cr100_game_concepts.cr106_mana import ManaCost
from ..rules.cr100_game_concepts.cr118_costs import Cost, CostComponent, CostKind
from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.events import EventKind
from ..rules.kernel.query import YOU, Value, ValueKind
from .tokens import Stream

#: What is paid, by the word for it: the cost, and the event "paid this way" is tallied under.
_PAID = {
    "{e}": (CostKind.PAY_ENERGY, EventKind.ENERGY_PAID),
    "life": (CostKind.PAY_LIFE, EventKind.LIFE_LOST),
    "mana": (CostKind.MANA, EventKind.MANA_SPENT),
}


def pay_instruction(stream: Stream) -> Effect | None:
    """After "pay": an amount of energy, or a chosen amount of anything."""
    mark = stream.mark()
    cost = _chosen_amount(stream) or _energy(stream)
    if cost is None:
        stream.reset(mark)
        return None
    return Effect(EffectKind.PAY_COST, players=YOU, pay_cost=Cost((cost,)), text=cost.text)


def _chosen_amount(stream: Stream) -> CostComponent | None:
    if stream.accept_phrase("any amount of"):
        least = 0
    elif stream.accept_phrase("one or more"):
        least = 1
    else:
        return None
    what = _PAID.get(stream.peek().lower)
    if what is None:
        return None
    stream.next()
    amount = Value(kind=ValueKind.CHOSEN_AS_PAID, constant=least)
    mana = ManaCost.generic(1) if what[0] is CostKind.MANA else ManaCost()
    return CostComponent(what[0], mana=mana, amount=amount, text="pay an amount you choose")


def _energy(stream: Stream) -> CostComponent | None:
    """"{E}{E}", "eight {E}", "X {E}", "an amount of {E} equal to its mana value"."""
    from .nouns import parse_value

    if stream.accept_phrase("an amount of {E} equal to"):
        amount = parse_value(stream)
        return None if amount is None else CostComponent(CostKind.PAY_ENERGY, amount=amount, text="pay energy")
    if stream.accept("x"):
        amount = Value(kind=ValueKind.X)
    else:
        number = stream.accept_number()
        amount = None if number is None else Value.of(number)
    symbols = 0
    while stream.accept("{E}"):
        symbols += 1
    if symbols == 0 or (amount is not None and symbols != 1):
        return None
    return CostComponent(CostKind.PAY_ENERGY, amount=amount if amount is not None else Value.of(symbols), text="pay energy")


def paid_this_way(stream: Stream) -> Value | None:
    """"The amount of {E} paid this way", "the total amount of mana paid this
    way"; after "for each", "{E} paid this way"."""
    mark = stream.mark()
    stream.accept_phrase("the total amount of") or stream.accept_phrase("the amount of")
    what = _PAID.get(stream.peek().lower)
    if what is not None:
        stream.next()
        if stream.accept_phrase("paid this way") or stream.accept_phrase("you paid this way"):
            return Value(kind=ValueKind.AMOUNT_THIS_WAY, event_kinds=(int(what[1]),))
    stream.reset(mark)
    return None


__all__ = ["paid_this_way", "pay_instruction"]

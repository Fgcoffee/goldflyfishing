"""Describing sets of objects, sets of players, and numbers that vary.

Almost every line of Magic text names a set of objects ("each creature you
control with power 3 or greater"), a set of players ("each opponent"), or a
number that depends on the board ("equal to the number of Swamps you control").
Those three shapes recur so relentlessly that getting them right here is worth
more than any individual card.

These are pure data - no closures - so the parser can build them, tests can
compare them, and the whole structure serialises for the native port.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import IntEnum

from .enums import CardType, Color, Supertype, Zone
from .ids import NO_OBJECT, ObjectId, PlayerId


class Comparison(IntEnum):
    EQ = 0
    NE = 1
    LT = 2
    LE = 3
    GT = 4
    GE = 5
    #: "With even mana values" (Void Winnower), "an odd number of": nothing to
    #: compare with. Zero is even (CR 202.3a, and the card's own reminder).
    EVEN = 6
    ODD = 7
    #: "With mana value of the chosen quality" (Extinction Event): odd or even,
    #: as the source recorded. Nothing to compare with either.
    CHOSEN_PARITY = 8

    def holds(self, left: int, right: int) -> bool:
        if self is Comparison.EVEN:
            return left % 2 == 0
        if self is Comparison.ODD:
            return left % 2 != 0
        if self is Comparison.CHOSEN_PARITY:
            return False  # asked of the source's record (the engine's matcher)
        if self is Comparison.EQ:
            return left == right
        if self is Comparison.NE:
            return left != right
        if self is Comparison.LT:
            return left < right
        if self is Comparison.LE:
            return left <= right
        if self is Comparison.GT:
            return left > right
        return left >= right

    def __str__(self) -> str:
        return {
            Comparison.EQ: "exactly",
            Comparison.NE: "other than",
            Comparison.LT: "less than",
            Comparison.LE: "or less",
            Comparison.GT: "greater than",
            Comparison.GE: "or greater",
            Comparison.EVEN: "even, whatever",
            Comparison.ODD: "odd, whatever",
            Comparison.CHOSEN_PARITY: "of the chosen quality, whatever",
        }[self]


# ---------------------------------------------------------------------------
# Dynamic values
# ---------------------------------------------------------------------------


class ValueKind(IntEnum):
    """How a number is arrived at."""

    CONSTANT = 0
    #: The X chosen when the spell was cast (CR 601.2b).
    X = 1
    #: Count of objects matching a filter.
    COUNT = 2
    #: A characteristic of a specific object.
    POWER = 3
    TOUGHNESS = 4
    MANA_VALUE = 5
    #: Player-scoped quantities.
    LIFE_TOTAL = 6
    CARDS_IN_HAND = 7
    POISON_COUNTERS = 8
    ENERGY = 9
    #: Counters of a named kind on an object.
    COUNTERS = 10
    #: Arithmetic over other values, so "twice the number of Elves plus one"
    #: composes rather than needing its own kind.
    SUM = 11
    PRODUCT = 12
    DIFFERENCE = 13
    HALF_ROUNDED_UP = 14
    HALF_ROUNDED_DOWN = 15
    MAXIMUM = 16
    MINIMUM = 17
    #: A characteristic taken across every object matching a filter: "the
    #: greatest mana value among permanents you control". Distinct from
    #: MAXIMUM, which compares a fixed list of operands - here the *number* of
    #: things being compared is a game-state question.
    #:
    #: ``filter`` says which objects; ``operands[0]`` says which characteristic
    #: to read, evaluated once per object. Reusing a Value for the second half
    #: means POWER, TOUGHNESS and MANA_VALUE need no special casing.
    GREATEST_AMONG = 18
    LEAST_AMONG = 19
    #: "Leave this characteristic alone." Needed because a CDA can define one
    #: half of a creature's P/T and not the other - "Mendicant Core's power is
    #: equal to the number of artifacts you control" leaves the printed
    #: toughness standing. Without a sentinel the missing half reads as zero
    #: and every such creature becomes an X/0 that dies immediately.
    UNCHANGED = 20
    #: CR 700.5: mana symbols of a colour among the mana costs of permanents
    #: a player controls. Not a count of permanents - one Gray Merchant is
    #: worth two, and a hybrid symbol counts for both of its colours.
    DEVOTION = 22
    #: How many distinct colours appear among a set of objects. Not a count of
    #: the objects: two green permanents are one colour.
    COLOURS_AMONG = 23
    #: CR 601.2g: mana actually spent casting a spell, which differs from its
    #: mana value whenever X or a cost modification was involved. ``colors``
    #: counts only mana of those colours; ``counter_type`` "colorless", or
    #: "from treasure" and the like: mana such a source produced (CR 106.3).
    MANA_SPENT = 24
    #: The total power of whatever was consumed to pay this ability's cost.
    #: Station is the reason: "put charge counters equal to that creature's
    #: power" asks about the creature the cost tapped, which nothing else in
    #: the resolution has any way to name. An operand names the act
    #: (``restrictions.Act``) the power is used for, where something may say
    #: to use another number for it (CR 702.184c).
    COST_PAID_POWER = 21
    #: Any other characteristic of what the cost consumed: "the sacrificed
    #: creature's toughness", "the exiled card's mana value". ``operands[0]``
    #: says which characteristic, read off each consumed object as it last
    #: existed (CR 608.2h) and totalled. Power keeps its own kind above.
    COST_PAID = 30
    #: How big the event that triggered this ability was. "Whenever this deals
    #: combat damage to a player, create that many Treasure tokens" has no
    #: other way to ask - the number is a fact about the event, not about any
    #: object still on the battlefield, and by resolution the damage is over.
    EVENT_AMOUNT = 25
    #: How many times something happened this turn: "for each spell you've
    #: cast this turn", "for each time it has attacked this turn". The game
    #: keeps the tally; there was a Condition that could ask whether it
    #: happened and no Value that could ask how often.
    EVENT_COUNT_THIS_TURN = 26
    #: CR 700.8: the size of the player's party.
    PARTY_SIZE = 60
    #: CR 702.44a: how many colours of mana were spent casting this object -
    #: sunburst and the converge ability word.
    COLORS_OF_MANA_SPENT = 61
    #: A characteristic summed across every object matching a filter: "the
    #: total power of creatures you control". The third way to ask about a
    #: set, alongside GREATEST_AMONG and LEAST_AMONG, and read the same way -
    #: ``filter`` says which objects, ``operands[0]`` which characteristic.
    TOTAL_AMONG = 27
    #: CR 903.4: how many colours are in the commander's colour identity.
    #: A deck-level fact rather than a board one - it counts mana symbols in
    #: rules text as well as the card's own colours, so it is not the same
    #: question as COLOURS_AMONG and cannot be answered by counting
    #: permanents.
    COMMANDER_COLOUR_IDENTITY = 28
    #: CR 706.4: the result of the die roll this ability just made. An
    #: ability with no results table says what to do with the number, and
    #: this is how the number gets there. With several dice it is their
    #: total, which is what "the result" means for a multi-die roll.
    DIE_ROLL_RESULT = 29
    #: CR 705: how many of the coins the last flip instruction of this
    #: resolution flipped were won, were lost, came up heads, came up tails.
    COIN_FLIPS_WON = 705001
    COIN_FLIPS_LOST = 705002
    COINS_HEADS = 705003
    COINS_TAILS = 705004
    #: How many turns the player has begun this game, this one included.
    TURNS_BEGUN = 705005
    #: Domain: how many of the five basic land types there are among the
    #: objects matching ``filter`` (CR 305.6, 207.2c).
    BASIC_LAND_TYPES_AMONG = 705006
    #: "The chosen number" (Talion, the Kindly Lord): what the source recorded
    #: as it entered, or as its spell or ability resolved. Nothing until then.
    CHOSEN_NUMBER = 705007
    #: "The greatest number of artifacts an opponent controls": the most
    #: ``operands[0]`` comes to for any one of ``players``, who is "you" in it.
    MOST_OF_A_PLAYER = 705008
    #: CR 608.2c: "the life lost this way", "the damage dealt this way" - how
    #: much of something the resolving spell or ability has itself done so
    #: far. ``event_kinds`` names the events whose amounts are totalled. Not a
    #: count of objects: an opponent losing 5 life is one event of amount 5.
    AMOUNT_THIS_WAY = 7001
    #: "The amount of life you gained this turn": the *total amount* of the
    #: named events this turn for the named players, where
    #: EVENT_COUNT_THIS_TURN counts how many times they happened. Gaining 2
    #: life twice is 4 life and two events.
    EVENT_AMOUNT_THIS_TURN = 7002
    #: "Each creature blocking it" (CR 702.23a, rampage): how many creatures
    #: are blocking the ability's source right now. Read from the combat, not
    #: from the event that declared them - CR 702.23b counts at resolution, so
    #: a blocker removed from combat in between is not counted.
    BLOCKERS_OF_SOURCE = 18001
    #: How many players ``players`` names, counting only those still in the
    #: game: "for each opponent you have" (CR 702.125a-b, undaunted). Players
    #: who have left are not opponents any more. With ``event_kinds``, only
    #: those it happened to this turn, at least ``constant`` times: "for each
    #: opponent who drew two or more cards this turn", "the number of
    #: opponents that were dealt combat damage this turn".
    PLAYER_COUNT = 18002
    #: "if you control seven or more lands *with different names*" (Field of
    #: the Dead): how many different names appear among the objects matching
    #: ``filter``. An object with no name (face down, CR 708.2a) adds none.
    DISTINCT_NAMES_AMONG = 7101
    #: "three or more creatures *with different powers*", "five or more mana
    #: values among cards in your graveyard": how many different values
    #: ``operands[0]`` takes, read once per object matching ``filter`` with
    #: that object as the source (as GREATEST_AMONG reads it).
    DISTINCT_AMONG = 7102
    #: "three or more creatures *that share a creature type*": the most
    #: objects matching ``filter`` that all have one creature type. A
    #: changeling has every creature type (CR 702.73a).
    MOST_SHARING_A_CREATURE_TYPE = 7103
    #: A creature's base power: its power before counters and effects that
    #: raise or lower it, after effects that set it (layer 7b, CR 613.4b).
    #: With ``of_affected`` in a filter's bound, the tested object's own:
    #: "a creature with power greater than its base power" (Baird).
    BASE_POWER = 7104
    #: CR 205.2a: "four or more card types among cards in your graveyard"
    #: (delirium): the number of different card types among the objects the
    #: filter matches.
    CARD_TYPES_AMONG = 22001
    #: CR 103.4: the life total each player began the game with.
    STARTING_LIFE = 22003
    #: "Two or more nonland permanents entered the battlefield under your
    #: control this turn", "a creature died this turn", "you've cast an
    #: instant or sorcery spell this turn": how many events of ``event_kinds``
    #: this turn were about an object that fits the filter, as it was when it
    #: happened, under the control of one of ``players``. The per-turn tallies
    #: behind EVENT_COUNT_THIS_TURN know who and how many, not what.
    OBJECT_EVENTS_THIS_TURN = 22004
    #: "The number of opponents you attacked this turn" (CR 508.6): of
    #: ``players``, those the controller attacked with a creature - the
    #: player, not a planeswalker or battle of theirs.
    PLAYERS_ATTACKED_THIS_TURN = 22005
    #: "Any amount of {E}", "one or more {E}" (CR 107.1c): chosen by whoever
    #: pays, as they pay it, and at least ``constant``. Only in a PAY_COST.
    CHOSEN_AS_PAID = 22016
    #: "For each time it has attacked this turn": declared as an attacker, by
    #: the one object spoken of (the source, or the one affected).
    TIMES_ATTACKED_THIS_TURN = 22017
    #: ``OBJECT_EVENTS_THIS_TURN`` of the turn before ("if you had another
    #: creature enter under your control last turn", Ephara).
    OBJECT_EVENTS_LAST_TURN = 22018
    #: The most of what ``filter`` finds that are alike in ``counter_type``:
    #: "eight or more artifacts with the same name as one another" ("name"),
    #: "two cards that share a color" ("color"), "a card type", "all card types".
    MOST_ALIKE_AMONG = 201002
    #: "This ability has been activated four or more times this turn" (Dragon Whelp).
    TIMES_ACTIVATED_THIS_TURN = 602005
    #: Spells a player has cast this game (Once Upon a Time).
    SPELLS_CAST_THIS_GAME = 601013
    #: "The number of time votes" (CR 701.38): in the last vote, for the
    #: choice ``counter_type`` names.
    VOTES = 701380
    #: "If this is the second time this ability has resolved this turn" (Rumor
    #: Gatherer): how often the resolving ability has, this time included.
    TIMES_RESOLVED_THIS_TURN = 22006
    #: CR 122.1: "the number of experience counters you have" (Mizzix of the
    #: Izmagnus): a player's experience counters, like POISON_COUNTERS.
    EXPERIENCE = 22071
    #: CR 903.8: "for each time you've cast your commander from the command
    #: zone this game" - every commander the player has, all counted together.
    COMMANDER_CASTS = 22080


@dataclass(frozen=True, slots=True)
class Value:
    """A number that may depend on the game state.

    A plain integer is ``Value(ValueKind.CONSTANT, constant=3)``; use
    ``Value.of(3)``. Evaluation lives in the engine, not here, because it needs
    the game state.
    """

    kind: ValueKind = ValueKind.CONSTANT
    constant: int = 0
    #: For COUNT and characteristic lookups.
    filter: ObjectFilter | None = None
    players: PlayerFilter | None = None
    counter_type: str = ""
    #: Which colour a DEVOTION value counts. Several bits means devotion to a
    #: combination, which counts a symbol once if it matches any of them
    #: (CR 700.5).
    colors: Color = Color.NONE
    #: Operands for the arithmetic kinds.
    operands: tuple[Value, ...] = ()
    #: Whether a characteristic lookup refers to the object the effect is
    #: applying to rather than the ability's source. Opalescence's "has base
    #: power and toughness each equal to its mana value" means the enchantment
    #: being animated, not Opalescence.
    #:
    #: Of OBJECT_EVENTS_THIS_TURN: only what happened before the event about
    #: the object spoken of - "each other instant and sorcery spell you've
    #: cast *before it* this turn" (Thousand-Year Storm).
    of_affected: bool = False
    #: For EVENT_COUNT_THIS_TURN: which events to total, as plain ints so
    #: this module need not import the event enum.
    event_kinds: tuple[int, ...] = ()

    @classmethod
    def of(cls, amount: int) -> Value:
        return cls(ValueKind.CONSTANT, constant=amount)

    @property
    def is_constant(self) -> bool:
        return self.kind is ValueKind.CONSTANT

    def __str__(self) -> str:
        if self.kind is ValueKind.CONSTANT:
            return str(self.constant)
        if self.kind is ValueKind.UNCHANGED:
            return "unchanged"
        if self.kind is ValueKind.COST_PAID_POWER:
            return "the power of what was used to pay for this"
        if self.kind is ValueKind.COST_PAID:
            what = self.operands[0].kind.name.lower().replace("_", " ") if self.operands else "?"
            return f"the {what} of what was consumed to pay for this"
        if self.kind is ValueKind.X:
            return "X"
        if self.kind is ValueKind.COUNT:
            return f"the number of {self.filter}"
        if self.kind is ValueKind.MANA_SPENT and self.filter is None:
            return "the mana spent to cast " + ("it" if self.of_affected else "this")
        if self.kind is ValueKind.BLOCKERS_OF_SOURCE:
            return "the number of creatures blocking this creature"
        if self.kind is ValueKind.PLAYER_COUNT and self.event_kinds:
            from .events import EventKind

            what = "/".join(EventKind(k).name.lower().replace("_", " ") for k in self.event_kinds)
            return f"the number of players ({self.players}) it happened to this turn ({what}), {self.constant} or more times"
        if self.kind is ValueKind.PLAYER_COUNT:
            if self.players is not None and self.players.scope is PlayerScope.EACH_OPPONENT:
                return "the number of opponents you have"
            return f"the number of players ({self.players}) still in the game"
        if self.kind is ValueKind.COLOURS_AMONG:
            return f"the number of colors among {self.filter}"
        if self.kind is ValueKind.DISTINCT_NAMES_AMONG:
            return f"the number of different names among {self.filter}"
        if self.kind is ValueKind.DISTINCT_AMONG and self.operands:
            return f"the number of different values of {self.operands[0]} among {self.filter}"
        if self.kind is ValueKind.MOST_SHARING_A_CREATURE_TYPE:
            return f"the most {self.filter} sharing a creature type"
        if self.kind is ValueKind.CARD_TYPES_AMONG:
            return f"the number of card types among {self.filter}"
        if self.kind is ValueKind.BASIC_LAND_TYPES_AMONG:
            return f"the number of basic land types among {self.filter}"
        if self.kind is ValueKind.STARTING_LIFE:
            return "the starting life total"
        if self.kind is ValueKind.OBJECT_EVENTS_THIS_TURN:
            from .events import EventKind

            what = "/".join(EventKind(k).name.lower().replace("_", " ") for k in self.event_kinds)
            who = str(self.players) if self.players is not None else "you"
            return f"how many times this turn ({what}, by {who}) it was {self.filter}"
        if self.kind in (ValueKind.AMOUNT_THIS_WAY, ValueKind.EVENT_AMOUNT_THIS_TURN):
            what = _event_amount_phrase(self.event_kinds)
            if self.kind is ValueKind.AMOUNT_THIS_WAY:
                return f"the {what} this way"
            who = str(self.players) if self.players is not None else "you"
            return f"the total {what} this turn (by {who})"
        if self.kind is ValueKind.DEVOTION and self.filter is not None:
            return "your devotion to the chosen colour"
        if self.kind is ValueKind.DEVOTION:
            names = " and ".join(c.name.lower() for c in self.colors) or "nothing"
            return f"your devotion to {names}"
        if self.kind is ValueKind.MOST_OF_A_PLAYER:
            return f"the most of {self.operands[0]} for any one of {self.players}"
        if self.kind in (ValueKind.GREATEST_AMONG, ValueKind.LEAST_AMONG):
            word = (
                "greatest" if self.kind is ValueKind.GREATEST_AMONG else "least"
            )
            what = str(self.operands[0]) if self.operands else "value"
            what = what.replace("this permanent's ", "").replace("its ", "")
            return f"the {word} {what} among {self.filter}"
        if self.filter is not None and self.kind in (
            ValueKind.POWER,
            ValueKind.TOUGHNESS,
            ValueKind.MANA_VALUE,
            ValueKind.COUNTERS,
            ValueKind.MANA_SPENT,
        ):
            # A characteristic of the object the filter names ("that card's
            # mana value"), not of the source or of the affected object.
            if self.kind is ValueKind.COUNTERS:
                return f"the number of {self.counter_type or '+1/+1'} counters on {self.filter}"
            if self.kind is ValueKind.MANA_SPENT:
                return f"the mana spent to cast {self.filter}"
            what = self.kind.name.lower().replace("_", " ")
            return f"the {what} of {self.filter}"
        if self.kind is ValueKind.COUNTERS:
            whose = "its" if self.of_affected else "this permanent's"
            return f"the number of {self.counter_type or '+1/+1'} counters on {whose}"

        whose = "its" if self.of_affected else "this permanent's"
        characteristic = {
            ValueKind.POWER: f"{whose} power",
            ValueKind.TOUGHNESS: f"{whose} toughness",
            ValueKind.MANA_VALUE: f"{whose} mana value",
        }.get(self.kind)
        if characteristic is not None:
            return characteristic

        player = str(self.players) if self.players is not None else "your"
        player_value = {
            ValueKind.LIFE_TOTAL: f"{player} life total",
            ValueKind.CARDS_IN_HAND: f"the cards in {player} hand",
            ValueKind.POISON_COUNTERS: f"{player} poison counters",
            ValueKind.ENERGY: f"{player} energy",
            ValueKind.EXPERIENCE: f"{player} experience counters",
            ValueKind.TURNS_BEGUN: f"the number of {player} turns so far",
            ValueKind.COMMANDER_CASTS: f"the times {player} cast their commander from the command zone",
        }.get(self.kind)
        if player_value is not None:
            return player_value

        joiner = {
            ValueKind.SUM: " plus ",
            ValueKind.PRODUCT: " times ",
            ValueKind.DIFFERENCE: " minus ",
            ValueKind.MAXIMUM: " or ",
            ValueKind.MINIMUM: " or ",
        }.get(self.kind)
        operands = [str(o) for o in self.operands]
        if joiner is not None:
            # ``constant`` is part of the arithmetic for these kinds - a
            # multiplier for PRODUCT and an addend for SUM - and leaving it out
            # made Affinity's "-1 times the number of artifacts you control"
            # print as "the number of artifacts you control", so a correct cost
            # *reduction* read as an increase. A round-trip that accuses a
            # working card is as expensive as one that clears a broken one.
            if self.kind is ValueKind.PRODUCT and self.constant not in (0, 1):
                operands = [str(self.constant), *operands]
            elif self.kind is ValueKind.SUM and self.constant:
                operands = [*operands, str(self.constant)]
            return joiner.join(operands)
        if self.kind is ValueKind.HALF_ROUNDED_UP:
            return f"half of {operands[0] if operands else '?'}, rounded up"
        if self.kind is ValueKind.HALF_ROUNDED_DOWN:
            return f"half of {operands[0] if operands else '?'}, rounded down"
        return f"{self.kind.name.lower()}({', '.join(operands)})"


def _event_amount_phrase(event_kinds: tuple[int, ...]) -> str:
    """"life lost", "damage dealt" - what an amount-of-events value totals.

    Named from the event kinds themselves, so a value that totals something
    unexpected says so rather than borrowing a plausible phrase.
    """
    from .events import EventKind

    names = {
        int(EventKind.LIFE_LOST): "life lost",
        int(EventKind.LIFE_GAINED): "life gained",
        int(EventKind.DAMAGE_DEALT): "damage dealt",
        int(EventKind.COMBAT_DAMAGE_DEALT): "damage dealt",
    }
    phrases: list[str] = []
    for kind in event_kinds:
        phrase = names.get(int(kind)) or EventKind(kind).name.lower().replace("_", " ")
        if phrase not in phrases:
            phrases.append(phrase)
    return " and ".join(phrases) or "nothing"


ZERO = Value.of(0)
ONE = Value.of(1)


@dataclass(frozen=True, slots=True)
class NumericConstraint:
    """A comparison against a possibly-dynamic value, e.g. "power 3 or greater"."""

    comparison: Comparison
    value: Value

    @classmethod
    def at_least(cls, amount: int) -> NumericConstraint:
        return cls(Comparison.GE, Value.of(amount))

    @classmethod
    def at_most(cls, amount: int) -> NumericConstraint:
        return cls(Comparison.LE, Value.of(amount))

    @classmethod
    def exactly(cls, amount: int) -> NumericConstraint:
        return cls(Comparison.EQ, Value.of(amount))

    def __str__(self) -> str:
        # "3 or greater" and "greater than 3" put the operator on opposite
        # sides, and oracle text uses both.
        if self.comparison in (Comparison.GE, Comparison.LE):
            return f"{self.value} {self.comparison}"
        return f"{self.comparison} {self.value}"


# ---------------------------------------------------------------------------
# Players
# ---------------------------------------------------------------------------


class PlayerScope(IntEnum):
    """Who a spell or ability is talking about.

    Resolved relative to the ability's controller unless stated otherwise
    (CR 109.5: "you" is the controller of the spell or ability).
    """

    YOU = 0
    OPPONENT = 1
    EACH_PLAYER = 2
    EACH_OPPONENT = 3
    TARGET_PLAYER = 4
    TARGET_OPPONENT = 5
    ACTIVE_PLAYER = 6
    CONTROLLER_OF = 7  # of some referenced object
    OWNER_OF = 8
    SPECIFIC = 9  # a resolved PlayerId, used once choices are made
    MONARCH = 10
    DEFENDING_PLAYER = 11
    #: "That player" inside an instruction given to each of several players
    #: in turn - facing a villainous choice (CR 701.55a) above all. Resolved
    #: by the resolution, which knows whose turn in the sequence it is.
    THAT_PLAYER = 12
    #: The player who controls the spell or ability that caused the event a
    #: triggered ability fired on - ward's "that player" (CR 702.21a), who
    #: controls the spell or ability that targeted the warded permanent.
    #: Captured on the event (``Event.source_controller``) when it happened,
    #: so it is right even if the spell has left the stack by resolution.
    TRIGGER_SOURCE_CONTROLLER = 4001
    #: "That player", "they", "them" as the parser first reads them: a player
    #: the sentence has already named, not yet worked out which. The parser
    #: binds it to one of the scopes below (``mtgfish.parser.referents``) or
    #: refuses the ability; the engine resolves it to nobody.
    REFERRED_PLAYER = 13001
    #: The player the triggering event is about - "whenever an opponent draws
    #: a card, *that player* ...". ``Event.player`` is the player the
    #: trigger's player filter matched (CR 603.2), so it is read off the event.
    TRIGGER_PLAYER = 13002
    #: CR 508.3a: the player the attacking creature attacks - "whenever a
    #: creature attacks one of your opponents, *that player* ...". The ATTACKS
    #: event carries the defending player as its ``amount``.
    ATTACKED_PLAYER = 13020
    #: The controller / owner of the object(s) the resolution last acted on -
    #: "Destroy target creature. *Its controller* ...". CR 608.2h: an object
    #: that has left its zone is asked about as it last existed there.
    REMEMBERED_CONTROLLER = 13003
    REMEMBERED_OWNER = 13004
    #: The controller / owner of the object the triggering event is about -
    #: "whenever enchanted land becomes tapped, *its controller* ..." - as it
    #: last existed (CR 603.10, 608.2h).
    TRIGGER_OBJECT_CONTROLLER = 13005
    TRIGGER_OBJECT_OWNER = 13006
    #: For UNLESS_PAYS: the player the guarded instruction acts on - its
    #: target player, or the controller of its object: "counter target spell
    #: unless *its controller* pays {3}", "target player loses 3 life unless
    #: *they* sacrifice a nonland permanent".
    AFFECTED_CONTROLLER = 13007
    #: The player an earlier instruction of the same resolution targeted -
    #: "Target player mills three cards. *That player* ..." (CR 115.1, 608.2c).
    CHOSEN_PLAYER = 13008
    #: "Whenever this deals combat damage to an opponent, it deals that much
    #: damage to *each other opponent*": every opponent but the event's.
    TRIGGER_OTHER_OPPONENTS = 13009
    #: "Whenever a player casts their first multicolored spell each turn, *each
    #: other player* draws a card": every player but the event's.
    TRIGGER_OTHER_PLAYERS = 13010
    #: "Each opponent who voted for a choice you voted for", "... you didn't
    #: vote for" (CR 701.38), in the last vote.
    OPPONENTS_VOTED_ALIKE = 701381
    OPPONENTS_VOTED_OTHERWISE = 701382
    #: CR 303.4b: "enchanted player" - the player the source Aura is
    #: attached to. Nobody when the source enchants no player.
    ENCHANTED_PLAYER = 14001
    #: "The chosen player" (Stuffy Doll, CR 607.2d): who the source's
    #: controller chose as it entered.
    PLAYER_CHOSEN_ON_ENTERING = 14003
    #: "At the beginning of the upkeep of enchanted creature's controller":
    #: the controller of the permanent the source is attached to (CR 303.4,
    #: 301.5). Nobody when the source is attached to nothing.
    ENCHANTED_PERMANENT_CONTROLLER = 14002


@dataclass(frozen=True, slots=True)
class PlayerFilter:
    scope: PlayerScope = PlayerScope.YOU
    #: Populated once a choice has been made or a reference resolved.
    specific: PlayerId | None = None
    reference: ObjectId = NO_OBJECT
    #: Further narrowing, e.g. "each opponent who controls a creature".
    controls: ObjectFilter | None = None
    life_constraint: NumericConstraint | None = None
    #: How many target players (CR 601.2c, 115.6): "up to one target player"
    #: is 0 and 1, "two target players" 2 and 2, "any number of target
    #: players" 0 and 0 - no most.
    fewest: int = 1
    most: int = 1
    #: "Each player *who can't* discards a card", "for each opponent *who does*"
    #: (CR 608.2c): "did" or "didn't" do what this resolution just had them do.
    this_way: str = ""
    #: "Each player *who controls a creature with power 4 or greater*": asked
    #: of each of them as ``PlayerScope.THAT_PLAYER``.
    who: Condition | None = None

    @property
    def is_single(self) -> bool:
        return self.most == 1 and self.scope not in (
            PlayerScope.EACH_PLAYER,
            PlayerScope.EACH_OPPONENT,
            PlayerScope.TRIGGER_OTHER_OPPONENTS,
            PlayerScope.TRIGGER_OTHER_PLAYERS,
            PlayerScope.OPPONENTS_VOTED_ALIKE,
            PlayerScope.OPPONENTS_VOTED_OTHERWISE,
        )

    def __str__(self) -> str:
        names = {
            PlayerScope.YOU: "you",
            PlayerScope.OPPONENT: "an opponent",
            PlayerScope.EACH_PLAYER: "each player",
            PlayerScope.EACH_OPPONENT: "each opponent",
            PlayerScope.TARGET_PLAYER: "target player",
            PlayerScope.TARGET_OPPONENT: "target opponent",
            PlayerScope.ACTIVE_PLAYER: "the active player",
            PlayerScope.CONTROLLER_OF: "its controller",
            PlayerScope.OWNER_OF: "its owner",
            PlayerScope.MONARCH: "the monarch",
            PlayerScope.DEFENDING_PLAYER: "the defending player",
            PlayerScope.TRIGGER_SOURCE_CONTROLLER: (
                "the controller of the spell or ability that triggered this"
            ),
            PlayerScope.REFERRED_PLAYER: "that player (unresolved)",
            PlayerScope.TRIGGER_PLAYER: "the player the trigger is about",
            PlayerScope.ATTACKED_PLAYER: "the player it attacks",
            PlayerScope.REMEMBERED_CONTROLLER: "the controller of that object",
            PlayerScope.REMEMBERED_OWNER: "the owner of that object",
            PlayerScope.TRIGGER_OBJECT_CONTROLLER: (
                "the controller of the object the trigger is about"
            ),
            PlayerScope.TRIGGER_OBJECT_OWNER: "the owner of the object the trigger is about",
            PlayerScope.AFFECTED_CONTROLLER: "the player it acts on (or its controller)",
            PlayerScope.CHOSEN_PLAYER: "the player targeted earlier",
            PlayerScope.TRIGGER_OTHER_OPPONENTS: "each other opponent",
            PlayerScope.TRIGGER_OTHER_PLAYERS: "each other player",
            PlayerScope.OPPONENTS_VOTED_ALIKE: "each opponent who voted for a choice you voted for",
            PlayerScope.OPPONENTS_VOTED_OTHERWISE: "each opponent who voted for a choice you didn't vote for",
            PlayerScope.ENCHANTED_PLAYER: "enchanted player",
            PlayerScope.PLAYER_CHOSEN_ON_ENTERING: "the chosen player",
            PlayerScope.ENCHANTED_PERMANENT_CONTROLLER: "enchanted permanent's controller",
        }
        base = names.get(self.scope, self.scope.name.lower().replace("_", " "))
        if self.controls is not None:
            base += f" who controls {self.controls.describe()}"
        if self.life_constraint is not None:
            base += f" with life {self.life_constraint}"
        if self.who is not None:
            base += f" of whom it's true that {self.who}"
        if self.this_way:
            base += " who did" if self.this_way == "did" else " who didn't"
        return base


YOU = PlayerFilter(PlayerScope.YOU)
EACH_OPPONENT = PlayerFilter(PlayerScope.EACH_OPPONENT)
EACH_PLAYER = PlayerFilter(PlayerScope.EACH_PLAYER)


# ---------------------------------------------------------------------------
# Objects
# ---------------------------------------------------------------------------


class ControllerRelation(IntEnum):
    ANY = 0
    YOU = 1
    OPPONENT = 2
    #: Same or different controller as the ability's source.
    SAME_AS_SOURCE = 3
    #: Controlled by a specific player, once resolved.
    SPECIFIC = 4
    DEFENDING_PLAYER = 5
    #: CR 303.4b: controlled by the player the source Aura is attached to.
    ENCHANTED_PLAYER = 6
    #: CR 607.2d: controlled (or, as an owner, owned) by "the chosen player".
    CHOSEN_PLAYER = 7


@dataclass(frozen=True, slots=True)
class ObjectFilter:
    """A description of which objects something applies to.

    Type constraints come in three flavours because English does:

    ``types_any``   "creature or enchantment" - at least one bit must match
    ``types_all``   "artifact creature" - every bit must match
    ``types_none``  "nonland permanent" - no bit may match

    The same three-way split applies to subtypes and colors. Getting this wrong
    is how a simulator ends up letting a Wrath of God kill a land.
    """

    # -- types --------------------------------------------------------------
    types_any: CardType = CardType.NONE
    types_all: CardType = CardType.NONE
    types_none: CardType = CardType.NONE
    supertypes_all: Supertype = Supertype.NONE
    supertypes_none: Supertype = Supertype.NONE
    subtypes_any: tuple[str, ...] = ()
    subtypes_all: tuple[str, ...] = ()
    subtypes_none: tuple[str, ...] = ()

    # -- colors (CR 105) ----------------------------------------------------
    colors_any: Color = Color.NONE
    colors_all: Color = Color.NONE
    colors_none: Color = Color.NONE
    #: "colorless" is a real constraint, distinct from "no color constraint".
    must_be_colorless: bool = False
    #: "permanents that are one or more colors" - the opposite question, and
    #: not the same as "not colourless" being unset, which asks nothing.
    must_be_coloured: bool = False
    must_be_multicolored: bool = False
    must_be_monocolored: bool = False
    #: CR 702.78a conspire: "creatures that each share a color with it" -
    #: at least one color in common with the ability's source.
    shares_color_with_source: bool = False

    # -- identity -----------------------------------------------------------
    named: tuple[str, ...] = ()
    not_named: tuple[str, ...] = ()
    #: "another" - excludes the source of the ability (CR 109.2).
    other_than_source: bool = False
    #: "this creature" and friends - only the source itself.
    source_only: bool = False
    #: CR 115.4: "any target" - this filter's objects, *or* a player. Kept as
    #: a flag on the object filter rather than a separate field because every
    #: place that asks "what may this target?" already has the filter to hand.
    includes_players: bool = False
    #: "it", "them", "that creature" - whatever the resolution last acted on.
    #: Distinct from ``source_only`` because they are usually different
    #: objects: "Destroy target creature. Its controller loses 2 life" means
    #: the *target's* controller, not this card's.
    remembered: bool = False
    #: "That spell or ability" in a triggered ability: the object that caused
    #: the event the ability triggered on (``Event.source``) - the spell or
    #: ability that targeted a warded permanent (CR 702.21a). Answered from
    #: the triggered ability's own event at resolution, never by searching.
    #: Left out of ``repr`` so that adding it did not change the census hash
    #: of every ability that carries a filter.
    trigger_source: bool = field(default=False, repr=False)
    specific: tuple[ObjectId, ...] = ()
    #: CR 607.2a-c: "the exiled cards", "cards exiled with this", "creatures
    #: put onto the battlefield with this" - what the source's linked ability
    #: did, and nothing any other object or ability did. ``link_id`` names the
    #: partner ability (``Ability.link_id``); zero accepts any ability of the
    #: source.
    linked_to_source: bool = False
    link_id: int = 0
    #: "from among them", "the rest", "all cards revealed this way" - the
    #: cards an earlier instruction of this same resolution looked at or
    #: revealed (``EffectKind.LOOK_AT_TOP``), and only those not yet dealt
    #: with. They are still in the library they were looked at in (CR 701.20:
    #: revealing moves nothing), so the filter's ``zones`` say nothing here;
    #: the rest of it narrows which of the pile may be chosen.
    from_pile: bool = False
    #: "An instant or sorcery card *at random* from your graveyard": ``count``
    #: of them, and nobody chooses which.
    at_random: bool = False
    #: "an instant or sorcery card *milled this way*": the participle, when a
    #: description picks among what this resolution did it to (CR 608.2c).
    #: With ``remembered`` alone the filter's words only name what is meant
    #: ("that creature"); with this they choose among it.
    this_way: str = ""

    # -- zone and control ---------------------------------------------------
    zones: frozenset[Zone] = frozenset({Zone.BATTLEFIELD})
    #: "the top card of your library", "the top three cards of their library".
    #: Zero means no position constraint. A library is ordered (CR 401.2), so
    #: this is a real narrowing and not a shorthand for "a card in a library".
    from_top: int = 0
    controller: ControllerRelation = ControllerRelation.ANY
    controller_specific: PlayerId | None = None
    owner: ControllerRelation = ControllerRelation.ANY

    # -- battlefield state --------------------------------------------------
    tapped: bool | None = None
    attacking: bool | None = None
    blocking: bool | None = None
    blocked: bool | None = None
    #: Whom the attacking creature attacks (CR 508.6): "you", "you or yours"
    #: (or a planeswalker you control), "yours" (only that), "opponents", "opponents or theirs",
    #: "that player", "that player or theirs".
    attacks: str = ""
    #: Which attacking creature it blocks (CR 509.1h): "this" (the source),
    #: "it" (what the resolution is about, or the source), "host" (what the
    #: source is attached to).
    blocks: str = ""
    #: A designation it has: "suspected" (CR 701.60b), "goaded" (CR
    #: 701.15b) or "renowned" (CR 702.112b); also "with no abilities" and "with
    #: abilities", of whatever it has now.
    designated: str = ""
    #: CR 701.54e: "your Ring-bearer" - the Ring-bearer of the player the
    #: filter is read for.
    ring_bearer: bool | None = None
    #: CR 700.9: modified - counters, equipped, or enchanted by its
    #: controller's Aura.
    modified: bool | None = None
    #: CR 702.95b: this creature and the creature it is paired with - "each
    #: of those creatures has ...". Matches nothing while it is unpaired.
    in_pair_with_source: bool | None = None
    #: CR 702.55b: "the creature it haunts" - the object the source, a card
    #: exiled by its haunt ability, haunts. Matches nothing otherwise.
    haunted_by_source: bool | None = None
    #: CR 700.10: the source of an ability activated this turn.
    activated_this_turn: bool | None = None
    face_down: bool | None = None
    #: CR 715.2a, 720.2a: "that has an Adventure", "that has an Omen" - the
    #: subtype of the inset spell the card carries, whether or not the object
    #: is using those characteristics now. Empty for no such requirement.
    has_inset: str = ""
    is_token: bool | None = None
    #: "creatures of the chosen type", "permanents of the chosen color" -
    #: matched against the choice recorded on the ability's source, so the
    #: filter cannot be resolved until there is a game to ask.
    of_chosen_type: bool = False
    of_chosen_color: bool = False
    #: CR 201.4 with CR 201.2: "the chosen name". Compared the way any other
    #: name is (CR 201.2a), against the choice recorded on the ability's
    #: source.
    of_chosen_name: bool = False
    #: "creatures that aren't of the chosen type". Its own flag rather than
    #: ``of_chosen_type = False``, which is indistinguishable from not asking
    #: at all - and a filter that does not ask matches everything.
    not_of_chosen_type: bool = False
    #: An ability on the stack (CR 113.7) rather than a card or permanent.
    #: Not expressible any other way: an ability has no card type, so every
    #: type-based constraint is silent about it.
    is_ability: bool | None = None
    #: "Target *triggered* ability", "a *loyalty* ability": what kind of
    #: ability it is - "activated" (CR 113.3b, a loyalty ability among them,
    #: CR 606.2), "triggered" (CR 113.3c) or "loyalty". Empty for any.
    ability_kind: str = ""
    #: "An *exhaust* ability", "a boast ability": the keyword it is of.
    ability_keyword: str = ""
    #: "an ability that isn't a mana ability" (CR 605.1).
    mana_ability: bool | None = None
    #: "from an enchantment source", "an ability of equipped creature": what
    #: its source (CR 113.7) is, as it last existed if it is gone (CR 113.7a).
    from_source: "ObjectFilter | None" = None
    is_commander: bool | None = None
    phased_out: bool | None = None
    #: "a creature that entered the battlefield this turn", etc.
    entered_this_turn: bool | None = None
    #: "each creature that convoked this spell" (CR 702.51c): tapped to pay
    #: for the source, the spell or the permanent it became.
    convoked_source: bool = field(default=False, repr=False)
    #: "It attacked this turn": it was declared as an attacker (CR 508.1). A
    #: creature put onto the battlefield attacking never attacked (CR 508.4).
    attacked_this_turn: bool | None = field(default=None, repr=False)
    summoning_sick: bool | None = None
    #: CR 702.30a: "came under your control since the beginning of your last
    #: upkeep", as recorded by the untap step.
    arrived_since_last_turn: bool | None = None

    # -- numeric ------------------------------------------------------------
    power: NumericConstraint | None = None
    toughness: NumericConstraint | None = None
    #: CR 208.4b: "with base power 1", "base toughness 3 or greater".
    base_power: NumericConstraint | None = None
    base_toughness: NumericConstraint | None = None
    mana_value: NumericConstraint | None = None
    loyalty: NumericConstraint | None = None

    # -- counters and attachments -------------------------------------------
    has_counter: str = ""
    counter_constraint: NumericConstraint | None = None
    attached_to: ObjectFilter | None = None
    has_attached: ObjectFilter | None = None
    #: "A spell *that targets a creature you control*" (heroic, CR 115.1,
    #: 601.2c): a spell or ability on the stack one of whose chosen object
    #: targets matches this filter, read with the same source and controller.
    targets_matching: ObjectFilter | None = None
    #: "a spell *they don't own*" (Gonti, Night Minister): whether its owner
    #: is its controller (CR 108.3, 110.2; a spell's controller is who cast
    #: it, CR 601.2a). None is no constraint.
    owned_by_controller: bool | None = None
    #: "a spell that targets *you*", "... *an opponent* or a creature an
    #: opponent controls" (Reparations, Danitha): one of the spell's or
    #: ability's targets is such a player (CR 115.1). None is no constraint.
    targets_player: PlayerFilter | None = None
    #: "a spell *that has the same name as a card in your graveyard*"
    #: (Pyromancer Ascension), "*with the same name as a card in their
    #: graveyard*" (Dragonlord Kolaghan): a card in its controller's
    #: graveyard - for a spell, its caster's (CR 601.2a) - has a name in
    #: common with it (CR 201.2a). False is no constraint.
    same_name_in_graveyard: bool = False
    #: "... with the same name as that permanent", "that shares a creature
    #: type with it", "that doesn't have the same name as another creature
    #: you control or a creature card in your graveyard": what is had in
    #: common ("name", "creature type", "card type", "color", "land type";
    #: CR 201.2a, 205.2a, 205.3i, 205.3m, 105.2) with an object, other than
    #: itself, that matches one of ``shares_with`` - or, with
    #: ``shares_none``, with no such object. A remembered filter there is
    #: the object spoken of (in a static ability, the one it applies to).
    shares: str = ""
    shares_with: tuple[ObjectFilter, ...] = ()
    shares_none: bool = False
    #: "a card *other than a basic land card*", "all permanents *except for
    #: basic lands*": none of these.
    not_matching: tuple[ObjectFilter, ...] = ()
    #: "Destroy target creature *and all other creatures with the same name
    #: as that creature*": beside the target, these too, found as it
    #: happens and part of the one event (CR 608.2c, 608.2h).
    and_all: ObjectFilter | None = None
    #: CR 115.9c: "a spell that targets *only* [something]" - one different
    #: object or player was chosen as its targets, and it is
    #: ``targets_matching``. False is no constraint.
    targets_only: bool = False
    #: "A spell *from your graveyard*", "*from exile*" (CR 601.2a): the
    #: spell was cast from one of these zones. A hand, graveyard or library
    #: is its caster's own ("your", "their"): a card there is its owner's
    #: (CR 400.3), so the spell's owner is its controller.
    cast_from: frozenset[Zone] = frozenset()
    #: "A spell *from anywhere other than your hand*": it was cast, and not
    #: from one of these zones (read as ``cast_from`` is).
    not_cast_from: frozenset[Zone] = frozenset()
    #: "*The first* creature spell you cast *each turn*": the nth spell like
    #: this its caster has cast this turn; zero is no constraint.
    nth_cast: int = 0
    #: "It entered from your graveyard or you cast it from your graveyard": a
    #: permanent that was put onto the battlefield from one of these zones, or
    #: was cast from one (CR 400.7d).
    entered_from: frozenset[Zone] = frozenset()
    #: "A spell was *warped*" (CR 702.185): the alternative cost it was cast for.
    cast_for: str = ""
    #: "a spell *with {X} in its mana cost*" (CR 107.3, 202.1): True, an
    #: {X} among its mana cost's symbols; False, none; None, either.
    mana_cost_has_x: bool | None = None
    #: "a card *with mana cost {0} or {1}*" (CR 202.1): its printed mana cost is
    #: one of these. Not its mana value: a land has no mana cost at all.
    mana_costs: tuple[str, ...] = ()

    # -- abilities ----------------------------------------------------------
    has_keyword: tuple[str, ...] = ()
    lacks_keyword: tuple[str, ...] = ()

    # -- targeting (CR 115) -------------------------------------------------
    #: How many of these to pick. ``None`` means "all matching", which is what
    #: mass effects like Wrath of God want.
    count: Value | None = None
    up_to: bool = False
    #: With ``up_to`` on a target: at least this many ("one or two target
    #: creatures", "one or more target creatures", CR 601.2c). 0 for "up to".
    fewest: int = 0
    #: "Creature or Vehicle", "instant, sorcery, or Wizard spell": the object
    #: must match at least one of these as well as every other field here.
    #: Each alternative is a whole filter, matched with the same source and
    #: controller; leave its zones empty to inherit this filter's.
    any_of: tuple = ()
    #: What the chosen objects must be as a group (CR 701.23, "up to two basic
    #: land cards that share a land type"): "different names", "different
    #: powers", "different mana values", "share a land type", "share a
    #: creature type", or "one of each" of ``any_of`` ("a Forest card and a
    #: Plains card"), read where searches choose; or "one graveyard" of
    #: targets ("up to two target cards from a single graveyard", CR 601.2c).
    together: str = ""
    #: "any number of creature cards with total mana value 6 or less".
    total_mana_value: NumericConstraint | None = None

    def describe(self, *, quantified: bool = True) -> str:
        """Say every constraint this filter carries, in English.

        Completeness matters more than elegance here. This is what the sandbox
        shows when asking "did the parser read this card correctly?", and a
        constraint that is held but not printed renders identically to one the
        parser dropped - which would make the whole review worthless. So every
        field that narrows the match appears, even the awkward ones.
        """
        parts: list[str] = []

        quantity = self._quantity() if quantified else []
        parts.extend(quantity)
        if self.other_than_source:
            parts.append("another")
        parts.extend(self._colors())
        parts.extend(self._types())
        if parts == quantity:
            parts.append("object")

        parts.extend(self._identity())
        parts.extend(self._control())
        parts.extend(self._numeric())
        parts.extend(self._state())
        parts.extend(self._attachments())
        if self.any_of:
            parts.append(
                "that is "
                + " or ".join(alt.describe(quantified=False) for alt in self.any_of)
            )
        parts.extend(self._zone_phrase())
        return " ".join(parts)

    # -- describe() in pieces, so no constraint has to fight for room --------

    def _quantity(self) -> list[str]:
        if self.count is None:
            if self.up_to:
                return [f"{self.fewest} or more" if self.fewest else "any number of"]
            return (
                ["all"]
                if not self.source_only and not self.remembered and not self.trigger_source
                else []
            )
        if self.fewest:
            return [f"{self.fewest} to {self.count}"]
        return [f"up to {self.count}"] if self.up_to else [str(self.count)]

    def _colors(self) -> list[str]:
        parts: list[str] = []
        if self.colors_any:
            parts.append(" or ".join(c.name.lower() for c in self.colors_any))
        if self.colors_all:
            parts.extend(c.name.lower() for c in self.colors_all)
        if self.colors_none:
            parts.extend(f"non{c.name.lower()}" for c in self.colors_none)
        if self.must_be_colorless:
            parts.append("colorless")
        if self.must_be_multicolored:
            parts.append("multicolored")
        if self.must_be_monocolored:
            parts.append("monocolored")
        return parts

    def _types(self) -> list[str]:
        parts: list[str] = []
        if self.supertypes_all:
            parts.extend(t.name.lower() for t in self.supertypes_all)
        if self.supertypes_none:
            parts.extend(f"non{t.name.lower()}" for t in self.supertypes_none)
        if self.subtypes_any:
            parts.append(" or ".join(self.subtypes_any))
        if self.subtypes_all:
            parts.extend(self.subtypes_all)
        if self.subtypes_none:
            parts.extend(f"non-{t}" for t in self.subtypes_none)
        if self.types_all:
            parts.extend(t.name.lower() for t in self.types_all)
        if self.types_any:
            parts.append(" or ".join(t.name.lower() for t in self.types_any))
        if self.types_none:
            parts.extend(f"non{t.name.lower()}" for t in self.types_none)
        return parts

    def _identity(self) -> list[str]:
        parts: list[str] = []
        if self.source_only:
            parts.append("(this permanent itself)")
        if self.this_way and not self.from_pile:
            parts.append(f"among those {self.this_way} this way")
        elif self.remembered:
            parts.append("(whatever was just referred to)")
        if self.trigger_source:
            parts.append("(the spell or ability that triggered this)")
        if self.from_pile:
            parts.append("from among the cards looked at")
        if self.linked_to_source:
            parts.append("(affected by this object's linked ability)")
        if self.named:
            parts.append("named " + " or ".join(self.named))
        if self.not_named:
            parts.append("not named " + " or ".join(self.not_named))
        if self.includes_players:
            parts.append("or player")
        return parts

    def _control(self) -> list[str]:
        parts: list[str] = []
        if self.controller is ControllerRelation.YOU:
            parts.append("you control")
        elif self.controller is ControllerRelation.OPPONENT:
            parts.append("an opponent controls")
        elif self.controller is ControllerRelation.SPECIFIC:
            parts.append("that player controls")
        if self.owner is ControllerRelation.YOU:
            parts.append("you own")
        elif self.owner is ControllerRelation.OPPONENT:
            parts.append("an opponent owns")
        return parts

    def _numeric(self) -> list[str]:
        parts: list[str] = []
        for label, constraint in (
            ("power", self.power),
            ("toughness", self.toughness),
            ("mana value", self.mana_value),
            ("loyalty", self.loyalty),
        ):
            if constraint is not None:
                parts.append(f"with {label} {constraint}")
        if self.of_chosen_type:
            parts.append("of the chosen type")
        if self.not_of_chosen_type:
            parts.append("that aren't of the chosen type")
        if self.of_chosen_color:
            parts.append("of the chosen colour")
        if self.has_counter:
            if self.counter_constraint is not None:
                parts.append(
                    f"with {self.counter_constraint} {self.has_counter} counters"
                )
            else:
                parts.append(f"with a {self.has_counter} counter on it")
        return parts

    def _designation(self) -> str:
        """``designated`` as a card would say it: "was milled this turn", "is goaded"."""
        if self.designated.startswith("with "):
            return f"is {self.designated}"
        return self.designated if self.designated == "died" else f"{'was' if ' ' in self.designated else 'is'} {self.designated}"

    def _state(self) -> list[str]:
        parts: list[str] = []
        if self.attacks:
            parts.append(f"attacking {self.attacks}")
        if self.blocks:
            parts.append(f"blocking {self.blocks}")
        flags = (
            ("attacking", "not attacking", self.attacking),
            ("blocking", "not blocking", self.blocking),
            ("blocked", "unblocked", self.blocked),
            ("tapped", "untapped", self.tapped),
            ("face down", "face up", self.face_down),
            ("token", "nontoken", self.is_token),
            ("commander", "noncommander", self.is_commander),
            ("phased out", "phased in", self.phased_out),
            (
                "that entered this turn",
                "that didn't enter this turn",
                self.entered_this_turn,
            ),
            ("that attacked this turn", "that didn't attack this turn", self.attacked_this_turn),
            (f"that {self._designation()}", "", bool(self.designated) or None),
            ("summoning sick", "not summoning sick", self.summoning_sick),
            (
                "that came under its controller's control since their last upkeep",
                "controlled since its controller's last upkeep",
                self.arrived_since_last_turn,
            ),
            # On the stack: an ability, or a spell and not an ability.
            ("that is an ability", "that is a spell", self.is_ability),
        )
        for yes, no, value in flags:
            if value is True:
                parts.append(yes)
            elif value is False:
                parts.append(no)
        if self.ability_kind or self.ability_keyword:
            parts.append(f"that is a {self.ability_keyword.lower() or self.ability_kind} ability")
        if self.mana_ability is not None:
            parts.append("that is a mana ability" if self.mana_ability else "that isn't a mana ability")
        if self.from_source is not None:
            parts.append(f"from a source that is {self.from_source.describe()}")
        if self.has_keyword:
            parts.append("with " + " and ".join(self.has_keyword))
        if self.has_inset:
            parts.append(f"that has an {self.has_inset}")
        if self.lacks_keyword:
            parts.append("without " + " or ".join(self.lacks_keyword))
        return parts

    def _attachments(self) -> list[str]:
        parts: list[str] = []
        if self.attached_to is not None:
            parts.append(f"attached to {self.attached_to.describe()}")
        if self.has_attached is not None:
            parts.append(f"with {self.has_attached.describe()} attached")
        if self.convoked_source:
            parts.append("that convoked it")
        if self.targets_matching is not None:
            parts.append(f"that targets {'only ' if self.targets_only else ''}{self.targets_matching.describe()}")
        elif self.targets_only:
            parts.append("with a single target")
        if self.targets_player is not None:
            parts.append(f"that targets {self.targets_player}")
        if self.same_name_in_graveyard:
            parts.append("with the same name as a card in its controller's graveyard")
        if self.together:
            parts.append({"one of each": "(one of each)"}.get(self.together, f"with {self.together}" if self.together.startswith("different") else f"that {self.together}"))
        if self.total_mana_value is not None:
            parts.append(f"with total mana value {self.total_mana_value}")
        if self.shares:
            parts.append(
                ("that shares no " if self.shares_none else "that shares a ")
                + f"{self.shares} with "
                + " or ".join(f.describe() for f in self.shares_with)
            )
        for left_out in self.not_matching:
            parts.append("other than " + left_out.describe(quantified=False))
        if self.and_all is not None:
            parts.append("and all " + self.and_all.describe(quantified=False))
        if self.owned_by_controller is not None:
            parts.append("its controller owns" if self.owned_by_controller else "its controller doesn't own")
        if self.cast_from:
            parts.append("cast from " + " or ".join(sorted(z.name.lower() for z in self.cast_from)))
        if self.mana_cost_has_x is not None:
            parts.append(("with" if self.mana_cost_has_x else "without") + " {X} in its mana cost")
        if self.mana_costs:
            parts.append("with mana cost " + " or ".join(self.mana_costs))
        if self.entered_from:
            parts.append("entered or cast from " + " or ".join(sorted(z.name.lower() for z in self.entered_from)))
        if self.cast_for:
            parts.append(f"cast for its {self.cast_for} cost")
        if self.nth_cast:
            parts.append(f"number {self.nth_cast} of those cast this turn")
        if self.not_cast_from:
            parts.append("cast from anywhere other than " + " or ".join(sorted(z.name.lower() for z in self.not_cast_from)))
        return parts

    def _zone_phrase(self) -> list[str]:
        """Only when it is not the battlefield, which is the default."""
        if self.from_top:
            where = "library"
            if self.owner is ControllerRelation.YOU:
                where = "your library"
            elif self.owner is ControllerRelation.OPPONENT:
                where = "an opponent's library"
            return [f"from the top {self.from_top} of {where}"]
        if self.from_pile or self.zones == frozenset({Zone.BATTLEFIELD}):
            return []
        names = sorted(z.name.lower().replace("_", " ") for z in self.zones)
        return ["in " + " or ".join(names)] if names else []

    def __str__(self) -> str:
        return self.describe()


# ---------------------------------------------------------------------------
# Conditions
# ---------------------------------------------------------------------------


class ConditionKind(IntEnum):
    """A boolean test over the game state.

    Used by intervening-if clauses (CR 603.4), by "if" and "unless" in effects,
    and by "as long as" in static abilities. One representation for all three,
    because they are genuinely the same question asked at different times.
    """

    ALWAYS = 0
    NEVER = 1
    #: At least/exactly/at most N objects match a filter.
    OBJECT_COUNT = 2
    #: A player-scoped numeric test, e.g. "if you have 5 or less life".
    LIFE = 3
    CARDS_IN_HAND = 4
    #: Threshold, metalcraft, delirium and friends are all OBJECT_COUNT, but
    #: these earn their own kinds because they read from specific zones.
    CONTROLS_MATCHING = 5
    #: "if it's your turn", "during combat".
    IS_YOUR_TURN = 6
    IS_MAIN_PHASE = 7
    #: Something happened earlier this turn.
    EVENT_THIS_TURN = 8
    #: CR 716.2a: "as long as this Class is level N or greater".
    CLASS_LEVEL = 9
    #: CR 719.3c: "Solved - ..." functions only while the Case is solved.
    IS_SOLVED = 10
    #: CR 607.2m: ``counter_type`` is the word chosen as this entered
    #: ("Khans", of "choose Khans or Dragons").
    WORD_WAS_CHOSEN = 60702
    #: CR 722.3a: the permanent has the prepared designation.
    IS_PREPARED = 72203
    #: CR 608.2h: "if the sacrificed creature was a Human" - an object the
    #: cost used, described as it last existed.
    COST_PAID_MATCHES = 60803
    #: CR 702.178a: "Max speed - ..." functions only while the ability's
    #: controller is at maximum speed. A condition rather than an ability word,
    #: because unlike Landfall it genuinely gates whether the ability works.
    AT_MAX_SPEED = 16
    #: "if it's blue", "if it was a creature", "if its power is 3 or greater"
    #: - a test on whatever the resolution last acted on. Needs the resolution
    #: rather than the board, which is why ``holds`` takes the remembered
    #: objects: nothing else in the game state knows what "it" means.
    REMEMBERED_MATCHES = 18
    #: How many players match a filter - "if you have two or more opponents".
    #: A question about the table rather than the board, which none of the
    #: object-count kinds can ask.
    PLAYER_COUNT = 17
    #: "activate only during your upkeep" (CR 702.57a forecast) and the like.
    #: The step is carried in ``constraint`` as the Step's integer value.
    IS_STEP = 13
    #: "if you cast it" - whether this permanent arrived as a spell rather
    #: than being put onto the battlefield. Distinct from NO_MANA_SPENT,
    #: which is about *how* it was paid for.
    WAS_CAST = 23
    #: CR 202.3 and 601.2g: whether any mana was spent casting this spell.
    #: Free spells - cascade, "without paying its mana cost", zero-cost casts
    #: - are what this exists to catch.
    NO_MANA_SPENT = 15
    #: "If at least three red mana was spent to cast this spell", "if five or
    #: more mana was spent to cast that spell" (CR 601.2h, 400.7d): ``value``,
    #: a MANA_SPENT or COLORS_OF_MANA_SPENT, counted on the spell itself or,
    #: with a remembered ``filter``, on the one spoken of, against
    #: ``constraint`` ("less than its mana value": that spell's).
    MANA_WAS_SPENT = 601208
    #: CR 702.33: whether this spell's optional additional cost was paid.
    #: Answered from the spell object, because "kicked" is a fact about how
    #: this particular spell was cast rather than about the board.
    WAS_KICKED = 14
    #: CR 701.54c: how many times the Ring has tempted this player, measured
    #: against ``constraint``.
    RING_TEMPTED_TIMES = 26
    #: CR 702.195b: "if you have an enduring story" / "as long as you have".
    HAS_ENDURING_STORY = 27
    #: CR 702.186b: whether this permanent is harnessed.
    IS_HARNESSED = 28
    #: CR 702.105a: this creature is attacking the player with the most life
    #: or tied for the most life - a player, not a planeswalker or battle.
    ATTACKING_PLAYER_WITH_MOST_LIFE = 85
    #: CR 702.171b: whether this permanent is saddled ("attacks while
    #: saddled").
    IS_SADDLED = 86
    #: CR 702.95b: whether this creature is paired.
    IS_PAIRED = 87
    #: "If it's the first combat phase of the turn" (CR 506.1, 500.8): in a
    #: combat phase, and none has begun this turn before it.
    FIRST_COMBAT_PHASE = 5001
    #: Pack tactics' "if you attacked with creatures with total power 6 or
    #: greater this combat": their power as they were declared as attackers.
    ATTACKED_WITH_TOTAL_POWER = 5002
    #: "You have the most life or are tied for most life": no player still
    #: in the game has more life than you (Preacher of the Schism).
    YOU_HAVE_MOST_LIFE = 2201
    #: CR 702.112b: whether this permanent is renowned.
    IS_RENOWNED = 18001
    #: CR 701.30d: "if you win", "if you won" - the last clash.
    WON_THE_CLASH = 70130
    #: CR 702.191a (increment): "if this permanent is a creature and the
    #: amount of mana spent to cast that spell is greater than this
    #: creature's power or this creature's toughness". "That spell" is the
    #: one the trigger event was about; asked again on resolution (CR 603.4).
    SPELL_MANA_EXCEEDS_POWER_OR_TOUGHNESS = 18002
    #: "Sacrifice a creature. *If you can't*, sacrifice this artifact": asked
    #: of the instruction it guards, just before it's carried out (CR 609.3).
    CAN_BE_DONE = 60903
    #: CR 309.7: "if you've completed a dungeon". ``Condition.keyword``, when
    #: set, names the dungeon ("if you haven't completed Tomb of
    #: Annihilation" is the negation of the named form).
    COMPLETED_DUNGEON = 30
    #: CR 726.1: "if you have the initiative".
    HAS_INITIATIVE = 31
    #: CR 702.131c: "if you have the city's blessing".
    HAS_CITYS_BLESSING = 22001
    #: CR 725.1: "if you're the monarch".
    IS_MONARCH = 22002
    #: "If a player cast two or more spells last turn": EVENT_THIS_TURN asked
    #: of the turn before this one.
    EVENT_LAST_TURN = 22003
    #: CR 601.2a: "if you cast it from your hand", "if this spell was cast
    #: from a graveyard". ``Condition.keyword`` is the zone's name; the
    #: permanent a spell became still knows it (CR 400.7d).
    CAST_FROM = 22004
    #: CR 731.1: "if it's night", "as long as it's day", "if it's neither day
    #: nor night". ``Condition.keyword`` is "day", "night" or "neither".
    DAY_OR_NIGHT = 22005
    #: CR 601.2b / 118.9: "if its [keyword] cost was paid" - which alternative
    #: cost the spell was cast for, named by ``Condition.keyword``. An empty
    #: keyword asks whether any alternative cost was paid.
    ALTERNATIVE_COST_PAID = 24
    #: CR 702.173a freerunning: a player was dealt combat damage this turn by
    #: a source that, as it dealt the damage, was under your control and
    #: matched ``filter`` (its creature types, whether it was a commander).
    COMBAT_DAMAGE_DEALT_BY = 75
    #: CR 702.76a prowl: a player was dealt combat damage this turn by a
    #: source that, as it dealt the damage, was under your control and had
    #: any of this object's creature types.
    COMBAT_DAMAGE_BY_SHARED_CREATURE_TYPE = 76
    #: CR 702.192a: "if this is the first time a spell you control with this
    #: spell's name has resolved this game". Asked while the spell resolves,
    #: so it counts earlier resolutions only.
    FIRST_RESOLUTION_OF_NAME = 25
    #: "as long as this permanent has N or more [kind] counters on it" - the
    #: shape shared by level bands (711.2a) and station symbols (721.2a).
    #: Distinct from an ObjectFilter's counter constraint because it asks about
    #: one known object rather than searching for objects that satisfy it.
    COUNTER_COUNT = 11
    #: "an opponent controls more lands than you" - a count for one player
    #: measured against a count for another. Asked per player and true if any
    #: one of them satisfies it: totalling every opponent's permanents
    #: together answers a different and much easier question, which in a
    #: four-player game is true nearly always.
    COMPARE_COUNTS = 19
    #: Boolean composition, so arbitrarily complex clauses stay expressible.
    AND = 20
    OR = 21
    NOT = 22
    #: "Whenever a creature you control dies, if it was a Human, ..." - "it"
    #: in a triggered ability, before the ability has acted on anything, is
    #: the object the trigger event was about (CR 603.2, 603.4). Asked of that
    #: object as the event left it: a creature that died is asked about as it
    #: last existed on the battlefield (CR 603.10a, 608.2h), which is the only
    #: way "if it had counters on it" can ever be true. Distinct from
    #: REMEMBERED_MATCHES because nothing in the resolution has touched it -
    #: the event is the only thing that knows which object is meant.
    TRIGGER_OBJECT_MATCHES = 2001
    #: "Counter target instant spell if it's blue", "put a +1/+1 counter on
    #: target creature you control if it's legendary" - a condition about the
    #: objects the very effect it guards would act on. Asked before that
    #: effect happens (CR 608.2c: the instruction is followed only if the
    #: condition holds), so nothing is remembered yet: the guarded effect's
    #: own targets are the referent.
    AFFECTED_MATCHES = 2002
    #: "as long as your devotion to red is less than five", "if X is 5 or
    #: more", "if creatures you control have total power 10 or greater" - a
    #: number the game can already compute, measured against a constraint.
    #: ``value`` is the left-hand side and ``constraint`` the right.
    VALUE_COMPARE = 2003
    #: The parser could not read the clause. A condition that is never true is
    #: the safe failure: the ability simply does not apply.
    #: "except the first one they draw in each of their draw steps" (CR
    #: 504.1): the draw being matched (the trigger's DREW_CARD event) is the
    #: first card its player has drawn in this step, and this is their own
    #: draw step. Asked of the event, as part of the trigger event.
    FIRST_DRAW_IN_OWN_DRAW_STEP = 7101
    #: "during their turn", "during each of their turns" after a player's
    #: event: the trigger event's player (who drew, gained or lost life, or
    #: cast the spell) is the active player (CR 102.1).
    EVENT_PLAYERS_TURN = 7102
    #: ``operands`` as they stood when the source was cast (CR 601.2i): "if you
    #: controlled a Dragon as you cast this spell". Never of a copy (CR 707.10).
    AS_IT_WAS_CAST = 601209
    #: The trigger's permanent was tapped by being declared as an attacker (CR 508.1f).
    TAPPED_BY_ATTACKING = 50801
    #: ``keyword`` was noted of the source this turn: "added mana with this
    #: ability" (Carpet of Flowers).
    NOTED_THIS_TURN = 60904
    #: How many cards that fit ``filter`` are above this card in its graveyard
    #: (CR 404.2), or just the next one up with ``keyword`` "directly".
    CARDS_ABOVE = 40402
    #: "Any time they could cast a sorcery" (CR 307.1): one of ``players`` has
    #: a main phase of their own turn now, and the stack is empty.
    SORCERY_TIMING = 30701
    UNPARSED = 99


@dataclass(frozen=True, slots=True)
class Condition:
    kind: ConditionKind = ConditionKind.ALWAYS
    filter: ObjectFilter | None = None
    players: PlayerFilter | None = None
    constraint: NumericConstraint | None = None
    counter_type: str = ""
    #: For EVENT_THIS_TURN: which events count. A tuple because one condition
    #: may watch several ("cast or copied a spell this turn"), stored as plain
    #: ints so this module need not import the event enum.
    event_kinds: tuple[int, ...] = ()
    operands: tuple[Condition, ...] = ()
    #: For ALTERNATIVE_COST_PAID: the keyword whose cost is asked about. For
    #: COMPLETED_DUNGEON: the dungeon's name, or empty for any dungeon.
    keyword: str = ""
    text: str = ""
    #: For VALUE_COMPARE: the quantity measured against ``constraint``.
    value: Value | None = None

    def __repr__(self) -> str:
        """The dataclass repr, leaving ``value`` out while it is unset.

        Written by hand for one reason: the parse census fingerprints every
        ability by its repr, and a new field printed as ``value=None`` on every
        condition in the pool would make all of them look changed. Unset, the
        repr is exactly what it was before the field existed; set, it says so.
        """
        from dataclasses import fields

        parts = [
            f"{f.name}={getattr(self, f.name)!r}"
            for f in fields(self)
            if not (f.name == "value" and self.value is None)
        ]
        return f"{type(self).__qualname__}({', '.join(parts)})"

    @property
    def is_always(self) -> bool:
        return self.kind is ConditionKind.ALWAYS

    @property
    def is_unparsed(self) -> bool:
        """Whether any part of this condition was left unread.

        An ``UNPARSED`` condition never holds, so the effect it guards never
        happens - which is the safe direction, and exactly why it needs
        reporting. An ability gated by a condition nobody could read does
        nothing at all, and without this it was counted as understood: Ward
        creatures parsed perfectly and never warded anything.

        Recursive, because ``NOT``, ``AND`` and ``OR`` carry their operands
        underneath and an unreadable one buried in a conjunction is as inert
        as an unreadable one on top.
        """
        if self.kind is ConditionKind.UNPARSED:
            return True
        return any(operand.is_unparsed for operand in self.operands)

    def __str__(self) -> str:
        """Describe the condition from its fields, never from ``text``.

        ``text`` is a placeholder the clause writes for debugging - "you
        control ..." with the constraint literally elided. Rendering it made
        the ability explainer say "if you control ..." for a card that reads
        "as long as you control a Teferi planeswalker", which hides exactly
        the thing a reviewer is checking: whether the filter survived the
        parse. Same rule as Effect - the data is the output.
        """
        kind = self.kind

        if kind is ConditionKind.ALWAYS:
            return "always"
        if kind is ConditionKind.NEVER:
            return "never"
        if kind is ConditionKind.NOT:
            inner = ", ".join(str(c) for c in self.operands)
            return f"not ({inner})"
        if kind is ConditionKind.AND:
            return " and ".join(str(c) for c in self.operands)
        if kind is ConditionKind.OR:
            return " or ".join(str(c) for c in self.operands)

        if kind in (ConditionKind.CONTROLS_MATCHING, ConditionKind.OBJECT_COUNT):
            verb = (
                "you control"
                if kind is ConditionKind.CONTROLS_MATCHING
                else "there are"
            )
            if self.filter is None:
                return f"{verb} something"
            # The condition already says who controls them and how many, so
            # the filter should not repeat either. "you control 1 or greater
            # all Teferi planeswalker you control" is honest but unreadable,
            # and an explanation nobody can follow is not much better than a
            # missing one.
            spec = self.filter
            if kind is ConditionKind.CONTROLS_MATCHING:
                spec = replace(spec, controller=ControllerRelation.ANY)
            what = spec.describe(quantified=False)
            if self.constraint is None:
                return f"{verb} {what}"
            return f"{verb} {_count_phrase(self.constraint)} {what}"

        if kind in (
            ConditionKind.REMEMBERED_MATCHES,
            ConditionKind.TRIGGER_OBJECT_MATCHES,
            ConditionKind.AFFECTED_MATCHES,
        ):
            who = {
                ConditionKind.REMEMBERED_MATCHES: "the object just referred to",
                ConditionKind.TRIGGER_OBJECT_MATCHES: "the object the trigger was about",
                ConditionKind.AFFECTED_MATCHES: "the object this affects",
            }[kind]
            if self.filter is None:
                return f"{who} is something"
            spec = replace(self.filter, remembered=False, zones=frozenset())
            return f"{who} is {spec.describe(quantified=False)}"
        if kind is ConditionKind.COMPARE_COUNTS:
            who = str(self.players) if self.players is not None else "an opponent"
            if self.filter is None or self.constraint is None:
                return f"{who} controls something"
            spec = replace(self.filter, controller=ControllerRelation.ANY)
            return f"{who} controls {_count_phrase(self.constraint)} {spec.describe(quantified=False)}"
        if kind is ConditionKind.VALUE_COMPARE:
            return f"{self.value} is {self.constraint}"
        if kind is ConditionKind.EVENT_THIS_TURN:
            who = str(self.players) if self.players is not None else "you"
            from .events import EventKind

            what = "/".join(
                EventKind(k).name.lower() for k in self.event_kinds
            )
            how = "times" if self.counter_type == "count" else "in total"
            amount = f" {self.constraint} {how}" if self.constraint else ""
            return f"{who}: event {what} happened this turn{amount}"
        if kind is ConditionKind.PLAYER_COUNT:
            who = str(self.players) if self.players is not None else "players"
            return f"you have {self.constraint} {who}"
        if kind is ConditionKind.AT_MAX_SPEED:
            return "you are at max speed"
        if kind is ConditionKind.IS_YOUR_TURN:
            return "it is your turn" if self.players is None else f"it is the turn of {self.players}"
        if kind is ConditionKind.SORCERY_TIMING:
            return f"{self.players or 'you'} could cast a sorcery"
        if kind is ConditionKind.IS_MAIN_PHASE:
            return "it is a main phase"
        if kind is ConditionKind.NO_MANA_SPENT:
            return "no mana was spent casting it"
        if kind is ConditionKind.MANA_WAS_SPENT:
            return f"{self.value} {self.constraint}"
        if kind is ConditionKind.SPELL_MANA_EXCEEDS_POWER_OR_TOUGHNESS:
            return (
                "this is a creature and the mana spent to cast that spell is"
                " greater than its power or its toughness"
            )
        if kind is ConditionKind.CAN_BE_DONE:
            return "that can be done"
        if kind is ConditionKind.WAS_KICKED:
            return "it was kicked"
        if kind is ConditionKind.ALTERNATIVE_COST_PAID:
            return f"its {self.keyword or 'alternative'} cost was paid"
        if kind is ConditionKind.FIRST_RESOLUTION_OF_NAME:
            return "this is the first time a spell with this name has resolved"
        if kind is ConditionKind.IS_SOLVED:
            return "this case is solved"
        if kind is ConditionKind.WORD_WAS_CHOSEN:
            return f"{self.counter_type} was chosen"
        if kind is ConditionKind.IS_PREPARED:
            return "it's prepared"
        if kind is ConditionKind.COST_PAID_MATCHES:
            return f"what the cost used was {self.filter.describe() if self.filter else 'there'}"
        if kind is ConditionKind.CLASS_LEVEL:
            return f"this class is level {self.constraint}"
        if kind is ConditionKind.COUNTER_COUNT:
            return f"it has {self.constraint} {self.counter_type or 'counters'}"
        if kind in (ConditionKind.LIFE, ConditionKind.CARDS_IN_HAND):
            who = str(self.players) if self.players is not None else "you"
            what = "life" if kind is ConditionKind.LIFE else "cards in hand"
            return f"{who} has {self.constraint} {what}"
        if kind is ConditionKind.UNPARSED:
            return "(a condition that was not understood)"

        # Named rather than guessed at, so a missing case reads as missing.
        described = self.kind.name.lower().replace("_", " ")
        return f"{described}{f' {self.constraint}' if self.constraint else ''}"


def _count_phrase(constraint: NumericConstraint) -> str:
    """"at least one", "exactly two" - a count read as a quantity.

    ``NumericConstraint`` prints as oracle text ("3 or greater"), which reads
    correctly after a noun and badly before one.
    """
    value = str(constraint.value)
    return {
        Comparison.GE: f"at least {value}",
        Comparison.LE: f"at most {value}",
        Comparison.EQ: f"exactly {value}",
        Comparison.NE: f"other than {value}",
        Comparison.GT: f"more than {value}",
        Comparison.LT: f"fewer than {value}",
    }[constraint.comparison]


ALWAYS = Condition(ConditionKind.ALWAYS)
NEVER = Condition(ConditionKind.NEVER)


def creatures(controller: ControllerRelation = ControllerRelation.ANY) -> ObjectFilter:
    """Shorthand used constantly by tests and hand-written abilities."""
    return ObjectFilter(types_all=CardType.CREATURE, controller=controller)


def permanents(controller: ControllerRelation = ControllerRelation.ANY) -> ObjectFilter:
    from .enums import PERMANENT_TYPES

    return ObjectFilter(types_any=PERMANENT_TYPES, controller=controller)


#: "any target" (CR 115.4): a creature, player, planeswalker, or battle.
ANY_TARGET = ObjectFilter(
    types_any=CardType.CREATURE | CardType.PLANESWALKER | CardType.BATTLE,
    zones=frozenset({Zone.BATTLEFIELD}),
)

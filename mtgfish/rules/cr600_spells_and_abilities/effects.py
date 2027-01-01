"""Effects: what a spell or ability actually does, as data.

This is the instruction set. The parser's whole job is to turn oracle text into
these opcodes, and it is only allowed to emit opcodes that appear here and have
an executor in the engine. That constraint is the project's central safety
property: a mis-parse can produce a wrong effect, but never an effect the rules
do not know how to police.

An ``Effect`` is a node in a small tree. ``EffectKind.SEQUENCE`` chains them,
``CONDITIONAL`` branches, and ``REPEAT`` loops, so multi-sentence cards compose
out of the same primitives as one-liners.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum

from ..kernel.enums import CardType, Color, Supertype, Zone
from ..kernel.query import ALWAYS, ZERO, Condition, ObjectFilter, PlayerFilter, PlayerScope, Value


class EffectKind(IntEnum):
    """One-shot and continuous effect opcodes.

    Numbered in blocks by area so new members slot in without renumbering.

    Every number must be **unique**. Two members sharing one are not two
    opcodes: ``IntEnum`` folds the second into an alias of the first, so
    ``EffectKind.BECOME_SOLVED is EffectKind.EXTRA_TRIGGER`` came out true,
    the executor table silently kept one entry for both, and a parsed
    "As this enters, choose a creature type" was dispatched to the reflexive
    trigger executor - the parser emitting one opcode and the engine running
    another, which is the one thing the opcode contract exists to prevent.
    ``test_no_two_opcodes_share_a_number`` guards it.
    """

    # -- control flow -------------------------------------------------------
    SEQUENCE = 0
    CONDITIONAL = 1  # "if X, do Y. Otherwise Z."
    REPEAT = 2  # "repeat this process N times"
    CHOOSE_MODE = 3  # CR 700.2 modal spells
    OPTIONAL = 4  # "you may ..."
    NOTHING = 5
    #: "... unless that player pays {1}." A named player may pay a cost; if
    #: they decline or cannot, ``children`` happen. Its own opcode rather than
    #: a CONDITIONAL because the condition is a *choice made during
    #: resolution* by someone who is usually not the controller - there is no
    #: game state to test before asking.
    UNLESS_PAYS = 6

    # -- cards and zones ----------------------------------------------------
    DRAW = 20
    DISCARD = 21
    MILL = 22
    SEARCH_LIBRARY = 23
    SHUFFLE = 24
    REVEAL = 25
    SCRY = 26
    SURVEIL = 27
    MOVE_ZONE = 28  # The general case; the ones below are the common shapes.
    DESTROY = 29
    EXILE = 30
    SACRIFICE = 31
    RETURN_TO_HAND = 32
    PUT_ONTO_BATTLEFIELD = 33
    PUT_ON_LIBRARY = 34
    CREATE_TOKEN = 35
    EXPLORE = 36
    #: CR 701.50: each of ``targets`` connives ``amount``.
    CONNIVE = 701050
    #: "Look at the top N cards of your library" / "reveal the top N cards"
    #: (CR 701.20 with ``keywords`` holding "reveal"). Nothing moves: the
    #: cards are set aside, where they are, as the pile the rest of the
    #: resolution chooses among - "put one of them into your hand", "the rest
    #: on the bottom in a random order" (``ObjectFilter.from_pile``). It is
    #: not scry: looking puts nothing anywhere, and a scry that the default
    #: agent used to bottom cards with was how "look at the top card" dug.
    LOOK_AT_TOP = 10001
    #: "Reveal cards from the top of your library until you reveal a land
    #: card" (``keywords`` "reveal"), "exile cards ... until they exile a
    #: nonland card" ("exile"): each player of ``players`` in their own
    #: library, one card at a time, up to and including the last of as many as
    #: ``targets`` describes, or all of them. All are the pile; those
    #: described are what "that card" and "those cards" are.
    TOP_CARDS_UNTIL = 10011

    # -- life and damage ----------------------------------------------------
    DAMAGE = 50
    GAIN_LIFE = 51
    LOSE_LIFE = 52
    SET_LIFE = 53
    EXCHANGE_LIFE = 54
    PREVENT_DAMAGE = 55
    REDIRECT_DAMAGE = 56
    ADD_POISON = 57
    FIGHT = 58
    #: "*Target creature you control* deals damage equal to its power to
    #: ...", "*target creature you control* fights ...": a target chosen
    #: only to be the one who acts (CR 115.1). Nothing is done to it; the
    #: resolution remembers it, legal or not (CR 608.2b), for the
    #: instruction that follows to name as its dealer or fighter.
    DESIGNATE = 59

    # -- permanents ---------------------------------------------------------
    TAP = 70
    UNTAP = 71
    ADD_COUNTERS = 72
    REMOVE_COUNTERS = 73
    PROLIFERATE = 74
    ATTACH = 75
    UNATTACH = 76
    GAIN_CONTROL = 77
    EXCHANGE_CONTROL = 78
    TRANSFORM = 79
    #: CR 701.10e: "double the number of +1/+1 counters on ..." - each object
    #: gets as many more of that kind as it already has. ``counter_type``
    #: empty means each kind of counter on it ("double the number of each
    #: kind of counter"). Not ADD_COUNTERS with an amount: the amount is a
    #: different number for every object.
    DOUBLE_COUNTERS = 88
    #: CR 122.5: ``children`` are the taking (REMOVE_COUNTERS) and the putting
    #: (ADD_COUNTERS), each naming its own object; one instruction, because
    #: neither happens without the other.
    MOVE_COUNTERS = 89
    TURN_FACE_UP = 80
    TURN_FACE_DOWN = 81
    PHASE_OUT = 82
    REGENERATE = 83
    COPY_PERMANENT = 84
    GOAD = 85
    MONSTROSITY = 86
    ADAPT = 87

    # -- the stack ----------------------------------------------------------
    COUNTER_SPELL = 100
    COPY_SPELL = 101
    CHANGE_TARGETS = 102
    CAST_WITHOUT_PAYING = 103
    PLAY_FROM_ZONE = 104

    # -- mana ---------------------------------------------------------------
    ADD_MANA = 120

    # -- continuous effects (CR 611) ----------------------------------------
    #: These create a continuous effect that the layer system applies. They
    #: carry a Duration, and the layer they apply in is implied by the opcode.
    MODIFY_PT = 140  # layer 7c
    SET_PT = 141  # layer 7b
    SWITCH_PT = 142  # layer 7e
    GRANT_ABILITY = 143  # layer 6
    REMOVE_ABILITIES = 144  # layer 6
    SET_COLOR = 145  # layer 5
    ADD_TYPE = 146  # layer 4
    REMOVE_TYPE = 147  # layer 4
    SET_TYPE = 148  # layer 4
    TEXT_CHANGE = 149  # layer 3
    #: Prohibitions and permissions: "can't attack", "can't be countered",
    #: "may cast from your graveyard".
    RESTRICTION = 150
    PERMISSION = 151
    #: CR 101.1: switch a rule off outright - "creatures don't suffer
    #: summoning sickness". Not a prohibition and not a permission: it
    #: suspends a rule of the game rather than constraining an act. See
    #: ``cr100_game_concepts/cr101_rule_overrides.py`` for the list of rules
    #: that can be named, and how to add one.
    SUSPEND_RULE = 154
    #: Cost modification, e.g. "spells cost {1} more to cast".
    MODIFY_COST = 152
    #: Replacement effects created by a resolved spell, e.g. "if a creature
    #: would die this turn, exile it instead".
    REPLACEMENT = 153

    # -- turn structure -----------------------------------------------------
    EXTRA_TURN = 170
    EXTRA_PHASE = 171
    EXTRA_STEP = 172
    #: "At the beginning of *that combat*, ...", "only land creatures can
    #: attack during *that combat phase*": the children are carried out as
    #: the extra combat phase this resolution just added begins (CR 500.8) -
    #: a delayed trigger waiting for that beginning, or a restriction for
    #: that phase only.
    IN_EXTRA_PHASE = 5003
    SKIP_STEP = 173
    END_TURN = 174
    UNTAP_STEP_SKIP = 175
    EXTRA_LAND_DROP = 176

    # -- players ------------------------------------------------------------
    PLAYER_WINS = 190
    PLAYER_LOSES = 191
    BECOME_MONARCH = 192
    TAKE_INITIATIVE = 193
    #: CR 731.1: it becomes day, or night (``keywords[0]``); with "if
    #: neither", only while the game has neither designation.
    BECOME_DAY_NIGHT = 731
    ADD_ENERGY = 194
    ADD_EXPERIENCE = 195
    #: CR 122.1, 728.1: a player gets counters of a kind with no instruction
    #: of its own ("target player gets two rad counters"): ``counter_type`` is
    #: the kind, ``amount`` how many, ``players`` who.
    ADD_PLAYER_COUNTERS = 258
    #: CR 701.38: each player votes, from the controller on, for one of the
    #: ``keywords`` or one of the ``targets`` (the most voted for remembered).
    VOTE = 196
    #: "For each money vote, ...": ``children`` once per vote for the choice
    #: ``keywords`` names, the voter being "that player".
    FOR_EACH_VOTE = 701383
    #: "Repeat this process": ``children`` are the process, and the
    #: ``REPEAT_PROCESS`` among them sends it back to the first of them, at
    #: most ``amount`` times ("once", "six more times").
    PROCESS = 608201
    REPEAT_PROCESS = 608202
    #: "Choose an opponent.": one of ``players``, whom the controller chooses
    #: (at random, if ``keywords`` says so); "that player" from then on.
    CHOOSE_PLAYER = 608203
    #: "Exile that card instead of putting it into your graveyard as it
    #: resolves" (CR 608.2n, 614.1a): marks a spell still on the stack; its
    #: ``children`` are done to the card once it is exiled.
    EXILE_AS_IT_RESOLVES = 608204
    #: Static: "While voting, you may vote an additional time" (CR 701.38d).
    EXTRA_VOTE = 701384
    VENTURE = 197
    RING_TEMPTS = 198
    #: CR 702.179a: "Start your engines!" - if the player has no speed, it
    #: becomes 1.
    START_ENGINES = 199
    #: "You may pay {2}." inside a resolution - an action taken, not a price
    #: of activation. Distinct from MODIFY_COST, which changes what *other*
    #: spells cost: reading a payment as a cost modification produces a card
    #: that taxes the table instead of one that spends two mana.
    PAY_COST = 200
    #: "If you don't, ..." - the negative twin of ``IF_YOU_DO``
    #: (CR 608.2c). Its own opcode rather than an inverted condition, because
    #: "did the player decline?" is a fact about this resolution and not a
    #: question about the game state, and encoding it as a condition would
    #: mean every condition evaluator had to learn about resolutions.
    IF_YOU_DONT = 201
    #: CR 706: roll one or more dice, then act on the results. One opcode for
    #: the whole of it - the dice, the modifiers, the results table and
    #: "ignore the lowest" are all one ability (CR 706.3b), so splitting them
    #: would mean an ability that could half-happen.
    ROLL_DICE = 202
    #: CR 705: ``amount`` coins, or one coin again and again until a flip is
    #: lost (``until_loss``). What was won, lost, heads and tails is read by
    #: whatever follows in the same resolution (``ValueKind.COIN_FLIPS_WON``).
    FLIP_COIN = 203

    #: "You may sacrifice a creature. If you do, draw a card.": the next
    #: instruction of the same resolution, followed only if the one before it
    #: was carried out (CR 608.2c). Not "when you do", which is an ability of
    #: its own (CR 603.12, ``REFLEXIVE_TRIGGER``).
    IF_YOU_DO = 204

    # -- card-type designations (CR 716, 719) -------------------------------
    #: A Class's level (CR 716.2a). A designation on the permanent, not a
    #: characteristic, so it is set rather than layered.
    SET_CLASS_LEVEL = 210
    #: CR 603.2b: a static ability making some other ability trigger an extra
    #: time. Not a replacement effect and not a copy - the ability genuinely
    #: triggers twice, and both instances go on the stack independently.
    #: ``targets`` says whose abilities, ``trigger_cause`` what has to have
    #: caused the event, and ``amount`` how many extra times.
    EXTRA_TRIGGER = 211
    #: CR 614.1b: "As this enters, choose a creature type." The choice is
    #: recorded on the permanent; ``keywords[0]`` says what kind of thing is
    #: being chosen. It was previously a CHOOSE_MODE with no children, which
    #: recorded nothing at all, so no later sentence could refer back to it.
    CHOOSE_QUALITY = 214
    #: A Case becomes solved (CR 719.3b).
    BECOME_SOLVED = 218
    #: CR 710: flip a permanent to its bottom half.
    FLIP_PERMANENT = 212
    #: CR 603.7: set up an ability that fires later. The condition lives in
    #: ``trigger``; what it does lives in ``children``.
    DELAYED_TRIGGER = 213
    #: CR 603.12: "when you do, ..." - a reflexive trigger, created and
    #: triggered during a resolution rather than watching the event stream.
    REFLEXIVE_TRIGGER = 219
    #: CR 723.1: control another player's next turn (Mindslaver).
    CONTROL_PLAYER = 215
    #: CR 727.1: restart the game (Karn Liberated).
    RESTART_GAME = 216
    #: CR 722.3a: give a permanent with a prepare spell the prepared
    #: designation, which puts a copy of its prepare spell into exile.
    BECOME_PREPARED = 217
    #: "The blocking creature's controller sacrifices it at end of combat" -
    #: each creature blocking the triggering attacker, at the beginning of
    #: the end of combat step (CR 511.2). The Ring's third ability.
    SACRIFICE_BLOCKERS_AT_END_OF_COMBAT = 220
    #: CR 702.85a: exile from the top until a nonland card with lesser mana
    #: value than this spell; you may cast it free; the rest go to the bottom
    #: in a random order.
    CASCADE = 221
    #: CR 701.57a: the same, up to mana value ``amount``, and a card not cast
    #: goes to its owner's hand.
    DISCOVER = 222
    #: CR 701.55: each player in ``players`` chooses one of ``children`` and
    #: performs all of it; "that player" inside it is the chooser.
    VILLAINOUS_CHOICE = 223
    #: CR 701.64a: "harness [this permanent]" - it becomes harnessed.
    HARNESS = 224
    #: CR 701.60a: the creatures in ``targets`` become suspected, which gives
    #: them ``granted_abilities`` for as long as they are.
    SUSPECT = 70160
    #: The permanents in ``targets`` are no longer what ``keywords`` says:
    #: "suspected", "goaded".
    END_DESIGNATION = 70161
    #: CR 701.63a: each permanent in ``targets`` endures ``amount``.
    ENDURE = 70163
    #: CR 701.56a: time travel.
    TIME_TRAVEL = 70156
    #: CR 701.29a: look at the top ``amount`` cards of an opponent's library
    #: and put any number of them on the bottom.
    FATESEAL = 70129
    #: CR 701.30b: you and one of ``players`` each clash; whether you won is
    #: ``ConditionKind.WON_THE_CLASH``, and "that player" is the other one.
    CLASH = 70130
    #: CR 702.112a-b: the permanents in ``targets`` (the source, if none)
    #: become renowned.
    BECOME_RENOWNED = 18001
    #: "[target creature] blocks this creature [this combat] if able" - each
    #: object in ``targets`` is under a blocking requirement (CR 509.1c)
    #: naming the source as what it must block, for ``duration``.
    BLOCKS_SOURCE_IF_ABLE = 18002
    #: CR 702.55a-b: "exile it haunting target creature" - the card the
    #: source became in its graveyard is exiled, haunting the creature in
    #: ``targets``.
    HAUNT = 18003
    #: CR 208.2b: "as this enters [or is turned face up], it becomes your
    #: choice of" - ``children`` are the options, each the continuous effects
    #: that make it that choice. Applied as a self-entry replacement.
    ENTERS_AS_CHOICE = 280
    #: CR 702.171a: "this permanent becomes saddled until end of turn".
    BECOME_SADDLED = 285
    #: CR 702.95a: pair this creature with another unpaired creature you
    #: control - "that creature" from the triggering event if there is one,
    #: otherwise one you choose.
    PAIR = 286
    #: CR 700.3: ``actor`` separates the ``targets`` objects (a filter, or
    #: ``from_pile`` for cards just revealed) into two piles, and ``players``
    #: chooses one. ``children`` act on the chosen pile and ``otherwise`` on
    #: the other, each as "them"/"it" (``remembered``). "Put one pile into
    #: your hand and the other into your graveyard", "sacrifices all
    #: permanents in the pile of their choice".
    SEPARATE_INTO_PILES = 287
    #: "Each player chooses two creatures they control, then sacrifices the
    #: rest" (CR 101.4, 608.2d): each child's ``targets`` is a choice made
    #: from ``targets``; what nobody chose goes as ``keywords[0]`` says, and
    #: what was chosen gets a ``counter_type`` counter if there is one.
    KEEP_SOME = 701211
    #: CR 701.12d, 701.12f: every card in one of the players' zones and every
    #: card in another (``from_zone``, ``zone``) change places, an empty zone
    #: too.
    EXCHANGE_ZONES = 701121
    #: CR 701.40a, 701.58a, 701.62a: manifest, cloak, or manifest dread -
    #: ``keywords[0]`` says which. Put the ``targets`` cards onto the
    #: battlefield face down, one at a time; for manifest dread, look at the
    #: top two and manifest one.
    MANIFEST = 240

    # -- Attractions (CR 717) -----------------------------------------------
    #: CR 701.51b: each of ``players`` opens ``amount`` Attractions - the top
    #: card of their Attraction deck, onto the battlefield under their
    #: control, one at a time.
    OPEN_ATTRACTION = 270
    #: CR 701.52a: each of ``players`` rolls a six-sided die to visit their
    #: Attractions.
    ROLL_TO_VISIT = 271

    # -- cost keywords (CR 702) ---------------------------------------------
    #: CR 702.33d, 702.157a: "for each time it was kicked", "for each time
    #: its squad cost was paid" - ``children`` once for each payment of the
    #: optional additional cost whose keyword is ``keywords[0]``.
    REPEAT_PER_PAYMENT = 300
    #: CR 702.174b: the gift - ``children`` carried out for the opponent the
    #: gift was promised to, as "that player" (``PlayerScope.THAT_PLAYER``).
    #: Does nothing when no gift was promised.
    GIVE_GIFT = 301
    #: "Remove target attacking creature from combat" (CR 506.4).
    REMOVE_FROM_COMBAT = 302
    #: "Amass Orcs 2" (CR 701.47a): ``keywords`` holds the subtype.
    AMASS = 303

    # -- digital-only mechanics (MTG Arena) ---------------------------------
    #: These are not in the Comprehensive Rules at all; they exist only on MTG
    #: Arena, whose own published descriptions are the rules they follow. See
    #: ``cr700_additional_rules/digital_mechanics.py`` for each one's source.
    #:
    #: "[objects] perpetually [change]": ``targets`` names the objects, settled
    #: as the effect resolves; ``children`` are the layered changes (MODIFY_PT,
    #: GRANT_ABILITY, SET_PT, ADD_TYPE ...), each aimed at its own object
    #: (``targets`` None). The change is bound to each card for the rest of the
    #: game, following it from zone to zone. ``keywords`` holds "at random"
    #: when the objects are a random pick among those matching.
    PERPETUALLY = 6000
    #: "conjure [N] card(s) named X [into a zone]": create cards from outside
    #: the game, owned by ``players``. a ``keywords`` entry "named:X" names the card (see
    #: ``digital_mechanics.conjured_name``); or
    #: ``targets`` gives objects whose card is used - a "duplicate" (marked in
    #: ``keywords``) also keeps the original's perpetual changes. ``zone`` is
    #: where they go, ``amount`` how many, and ``amount2`` a library position
    #: counted from the top (zero for none).
    CONJURE = 6001
    #: "seek [N] [filter] card(s)": each of ``players`` puts ``amount`` cards
    #: at random from among the cards in their library matching ``targets``
    #: into their hand (``zone``, which defaults to the hand).
    SEEK = 6002

    # -- recognised, not implemented ----------------------------------------
    #: A shape the parser recognises (``mtgfish.parser.dummies``) but the
    #: engine has no meaning for yet. ``rule`` names the shape; ``text`` is the
    #: words. Like UNPARSED it never executes, and an executor logs it as
    #: unimplemented; unlike UNPARSED the reading is complete, and the shape is
    #: on the rules session's backlog.
    DUMMY = 998

    # -- fallback -----------------------------------------------------------
    #: The parser could not read this. It never executes; it exists so the
    #: coverage report can name exactly what was lost, and so an ability that
    #: is partly understood is not half-executed.
    UNPARSED = 999


#: Effects that create a continuous effect rather than changing the game state
#: once. These need a Duration and go through the layer system (CR 613).
#: CR 610.1: every other opcode is a one-shot effect - it does its thing once
#: and has no duration - which is why the set is listed rather than a flag on
#: each opcode. Damage, destruction, token creation and zone changes are all
#: outside it.
CONTINUOUS_KINDS = frozenset(
    {
        EffectKind.MODIFY_PT,
        EffectKind.SET_PT,
        EffectKind.SWITCH_PT,
        EffectKind.GRANT_ABILITY,
        EffectKind.REMOVE_ABILITIES,
        EffectKind.SET_COLOR,
        EffectKind.ADD_TYPE,
        EffectKind.REMOVE_TYPE,
        EffectKind.SET_TYPE,
        EffectKind.TEXT_CHANGE,
        EffectKind.RESTRICTION,
        EffectKind.PERMISSION,
        EffectKind.SUSPEND_RULE,
        EffectKind.MODIFY_COST,
        EffectKind.REPLACEMENT,
    }
)


@dataclass(frozen=True, slots=True)
class TokenSpec:
    """What a CREATE_TOKEN effect makes (CR 111.2, 111.4)."""

    name: str = ""
    types: CardType = CardType.CREATURE
    #: "a *legendary* 2/2 white Cat creature token", "a *snow* artifact token".
    supertypes: Supertype = Supertype.NONE
    subtypes: tuple[str, ...] = ()
    colors: Color = Color.NONE
    power: Value = ZERO
    toughness: Value = ZERO
    keywords: tuple[str, ...] = ()
    abilities: tuple = ()
    enters_tapped: bool = False
    enters_attacking: bool = False
    #: "that's tapped and attacking *that player*": whom it attacks, when the
    #: sentence says (CR 508.4); ``None`` leaves it to the default.
    attacking_player: PlayerFilter | None = None
    #: "... attacking that player *or a planeswalker they control*": its
    #: controller chooses which (CR 508.4).
    or_their_planeswalker: bool = False
    #: A token copy of an existing object rather than a fresh definition.
    copy_of: ObjectFilter | None = None
    #: CR 111.10i, 712: a double-faced token's back face. The token is made
    #: front face up and transforms into this.
    back: TokenSpec | None = None

    def __str__(self) -> str:
        """What this token is, for the round-trip explainer.

        Power and toughness only when it is a creature: a Treasure rendered as
        "0/0 Treasure" reads like a creature token that dies on arrival, which
        is the bug this spelling used to be hiding rather than reporting. The
        keywords are named for the same reason - a token created with flying
        and one created without look identical without them.
        """
        parts = []
        if self.types & CardType.CREATURE:
            parts.append(f"{self.power}/{self.toughness}")
        parts.extend(s.name.lower() for s in self.supertypes)
        parts.append(" ".join(self.subtypes) or self.name)
        if self.subtypes and self.name and self.name not in self.subtypes:
            parts.append(f"named {self.name}")
        if self.keywords:
            parts.append("with " + ", ".join(self.keywords))
        if self.abilities:
            parts.append(f"with {len(self.abilities)} written ability/ies")
        return " ".join(part for part in parts if part).strip() or self.name


@dataclass(frozen=True, slots=True)
class CopyExceptions:
    """CR 707.9: ", except ..." - what a copy has that the object copied hasn't.

    All of it is copiable (CR 707.9a-b), and a characteristic it sets takes no
    characteristic-defining ability with it (CR 707.9d).
    """

    nonlegendary: bool = False
    #: "it's 7/7", "it's a 4/4 ..."; ``None`` leaves the size alone.
    power: int | None = None
    toughness: int | None = None
    #: "it's a white ...": the only colours; none said, none changed.
    colors: Color = Color.NONE
    #: "in addition to its other *colors* and types": ``colors`` are added.
    add_colors: bool = False
    supertypes: Supertype = Supertype.NONE
    types: CardType = CardType.NONE
    subtypes: tuple[str, ...] = ()
    #: "in addition to its other types"; otherwise the creature types named
    #: replace those it had, and so do the card types (CR 205.1a). "It's
    #: legendary" names a supertype alone, which only ever adds.
    in_addition: bool = False
    no_mana_cost: bool = False
    #: "it has flying", "it has "When this creature dies, ..."".
    abilities: tuple = ()
    #: "it has this ability": the one making the copy (CR 707.9a).
    this_ability: bool = False
    #: "its name is Mishra's Warform"; "its name is Lazav" on Lazav, the
    #: Multifarious: the name it has anyway (``own_name``).
    name: str = ""
    own_name: bool = False
    #: "it has its other abilities" (Sakashima of a Thousand Faces): those
    #: printed on it besides the one making the copy.
    other_abilities: bool = False
    #: "its power and toughness are equal to this creature's power and
    #: toughness" (Hulking Metamorph): the size it has as itself.
    own_size: bool = False
    #: "their power is half that creature's power and their toughness is half
    #: that creature's toughness. Round up each time." (Saw in Half).
    halved: bool = False
    #: "its starting loyalty is 1".
    loyalty: int | None = None
    #: "it loses soulbond": keywords it doesn't have.
    loses: tuple[str, ...] = ()
    #: "it has vanishing 3 if that creature doesn't have vanishing".
    abilities_if_missing: tuple = ()
    #: "it enters with an additional +1/+1 counter on it if it's a creature":
    #: ADD_COUNTERS, each for what its ``targets`` describes (CR 614.1c).
    enters_with: tuple = ()


@dataclass(frozen=True, slots=True)
class DiceOutcome:
    """One striation of a results table (CR 706.3a).

    "1-3", "4+" and "6" are all the same shape: a range and an effect. A range
    with a single endpoint ("N+") is written with ``high`` left at zero, which
    reads as no upper bound - the alternative was a sentinel large number that
    someone would eventually compare against.
    """

    low: int
    high: int = 0
    effects: tuple = ()
    text: str = ""

    def covers(self, result: int) -> bool:
        """CR 706.3a: whether a result falls in this striation."""
        if result < self.low:
            return False
        return self.high <= 0 or result <= self.high


@dataclass(frozen=True, slots=True)
class Effect:
    """One instruction.

    Most fields are unused by most opcodes; that is the price of a flat struct,
    and it buys dispatch on an integer plus a representation that serialises
    without ceremony.
    """

    kind: EffectKind = EffectKind.NOTHING

    #: What the effect acts on. ``None`` means the effect's own source, or
    #: nothing at all for player-scoped effects.
    targets: ObjectFilter | None = None
    players: PlayerFilter | None = None

    amount: Value = ZERO
    #: Second quantity, for effects that need two (e.g. MODIFY_PT).
    amount2: Value = ZERO

    #: Whether ``targets`` is chosen at announcement (CR 115.1) or merely
    #: described at resolution. This distinction decides whether the spell can
    #: be cast with no legal object, and whether it fizzles (CR 608.2b).
    is_targeted: bool = False
    #: CR 115.3, 601.2c: one word "target" governing two verbs - "target
    #: creature gets +2/+0 *and gains* first strike". The second instruction
    #: acts on the target chosen for the targeted instruction just before it
    #: and holds no target of its own, so the two can never be pointed at
    #: different objects. Checked for legality on its own filter as it
    #: resolves (CR 608.2b), exactly as the first half is.
    same_target: bool = False
    #: "Target creature gets +2/+2. *Another* target creature gets -2/-2":
    #: after an earlier target, "other" is other than that target. CR 115.3
    #: would let one object be chosen for each instance of the word
    #: "target"; the text forbids it here, so nothing chosen for this target
    #: may be something chosen for an earlier target of the same spell or
    #: ability (CR 601.2c: targets must fit the targeting criteria).
    distinct_from_earlier_targets: bool = False

    duration: int = 0  # rules.kernel.enums.Duration; int to avoid a circular import
    zone: Zone | None = None
    from_zone: Zone | None = None
    counter_type: str = ""
    #: For UNLESS_PAYS: what the player may pay to stop the effect.
    pay_cost: object | None = None
    #: For REPLACEMENT: which ReplacementKind this creates, as an int to keep
    #: this module from importing the replacement layer. Zero means the parser
    #: read a replacement whose shape the engine has no kind for, and such an
    #: effect is never registered.
    replacement_kind: int = 0
    #: For REPLACEMENT: multiply the replaced event's amount. Doubling Season
    #: doubles; Hardened Scales adds. Both exist, so both are expressible, and
    #: the multiplier applies before the addition.
    multiplier: int = 1
    #: For PREVENT_DAMAGE and a damage REPLACEMENT: whose damage is caught -
    #: "dealt by non-Spider creatures", "if a source you control would deal
    #: damage". ``targets`` and ``players`` are the *recipient*, which is a
    #: different object entirely.
    damage_source: ObjectFilter | None = None
    #: For PREVENT_DAMAGE: "dealt to *and dealt by*" ``targets`` (CR 615) -
    #: the shield catches damage whichever way round the object is involved.
    both_ways: bool = False
    #: For REPLACEMENT: the player doing the replaced thing - "if *you* would
    #: put one or more counters", "if an opponent would".
    actor: PlayerFilter | None = None
    #: For a zone-change REPLACEMENT: where the replaced move was headed
    #: ("would be put into a graveyard"). ``zone`` is where it goes instead,
    #: and ``from_zone`` narrows where it was coming from.
    event_zone: Zone | None = None
    #: CR 610.3c: an object returned to the battlefield by the second one-shot
    #: effect of an "until" exile returns under its owner's control, not under
    #: the control of whoever is returning it.
    under_owners_control: bool = False
    #: For ADD_MANA: a "spend this mana only on ..." rider (CR 106.6).
    mana_restriction: object | None = None
    #: For ADD_MANA: the exact symbols produced, e.g. ``("{G}", "{U}")``.
    #: A count plus a set of colors cannot express this - "Add {G}{U}" and
    #: "Add two mana of any one of green or blue" have the same count and the
    #: same color set and are different abilities. Storing the symbols keeps
    #: a dual land making two mana instead of one per color.
    #: For MODIFY_COST: the mana the cost changes by, ``amount`` times, when
    #: that isn't all generic - "{U}{U} less" (CR 118.7b-d).
    mana_produced: tuple[str, ...] = ()
    token: TokenSpec | None = None
    keywords: tuple[str, ...] = ()
    types: CardType = CardType.NONE
    colors: Color = Color.NONE

    #: For CAST_WITHOUT_PAYING and PLAY_FROM_ZONE: "If that spell would be put
    #: into your graveyard, exile it instead" (CR 614.1a), about the spell cast
    #: here. "spell" for any, "instant or sorcery" for those only.
    exile_after: str = ""

    #: Guard for CONDITIONAL and for "if" clauses inside an effect.
    condition: Condition = ALWAYS
    #: CR 603.7: for DELAYED_TRIGGER, when the delayed ability fires. Typed
    #: loosely to keep effects.py from importing abilities.py, which imports
    #: effects.py.
    trigger: object | None = None
    #: CR 603.7b: a delayed trigger fires once, unless the effect that made it
    #: says otherwise - "at the beginning of each of your upkeeps". Its own
    #: flag because the duration cannot say it: ``Duration.PERMANENT`` is 0,
    #: the same as an unset duration, so reading it made *every* delayed
    #: trigger repeat and "at the beginning of the next end step, draw a card"
    #: drew every end step for the rest of the game.
    repeats: bool = False
    #: Sub-effects for SEQUENCE, CONDITIONAL, REPEAT, OPTIONAL, CHOOSE_MODE.
    children: tuple[Effect, ...] = ()
    #: CR 700.2i: what each mode of a CHOOSE_MODE costs against ``amount``,
    #: one entry per child. Empty means every mode costs one, which is the
    #: ordinary bulleted "choose one" - so a pawprint spell is not a second
    #: mechanism, just this one with weights that are not all 1. A card
    #: printing "{P}{P} -" gives that mode a 2.
    mode_weights: tuple[int, ...] = ()
    #: CR 702.172a: spree - what each mode of a CHOOSE_MODE costs, one
    #: ``Cost`` per child, paid as an additional cost for each mode chosen.
    #: Empty for an ordinary modal spell. A spree spell chooses one or more
    #: modes, so at least one is always chosen.
    mode_costs: tuple = ()
    #: CR 707.9: ", except it has haste" on a copy (COPY_PERMANENT, CREATE_TOKEN).
    copy_except: CopyExceptions | None = None
    #: What becomes the copy (COPY_PERMANENT), when that isn't the ability's
    #: source: "*each other creature* becomes a copy of that creature".
    copiers: ObjectFilter | None = None
    #: What a copied spell targets instead (COPY_SPELL), or what a spell's
    #: target becomes (CHANGE_TARGETS), CR 707.10d-e and 115.7: "The copy
    #: targets *that token*", "change the target ... to *this creature*".
    #: With the keyword ``for each`` a copy is made for each of them.
    new_targets: ObjectFilter | None = None
    #: CR 700.2d: normally a mode may not be chosen twice, and some cards say
    #: otherwise in so many words ("You may choose the same mode more than
    #: once"). Every pawprint spell printed so far does.
    modes_may_repeat: bool = False
    #: CR 700.2i: "choose *up to* N worth of modes" - the budget is a
    #: ceiling, not a requirement. Plain "choose one" is not up-to: a mode has
    #: to be chosen where a legal one exists.
    modes_up_to: bool = False
    #: CR 700.2: the floor under an up-to budget. "Choose one or both" and
    #: "choose one or more" are up-to choices that still demand one mode;
    #: "choose any number" and "choose up to one" demand none. Zero, and
    #: meaningless, when ``modes_up_to`` is not set: the budget is then both
    #: the floor and the ceiling.
    modes_at_least: int = 0
    #: "Choose one that hasn't been chosen" (Demonic Pact) is 1, "... hasn't
    #: been chosen this turn" (Monument to Endurance) is 2, 0 is no such
    #: words. What this ability of this object chose is remembered; with
    #: every mode chosen there is none to choose (CR 700.2b, 603.3c).
    modes_unchosen: int = 0
    #: CR 700.2: a header that changes when a condition holds as the modes
    #: are chosen - "Choose one. If this spell was kicked, choose any number
    #: instead." Empty, or ``(condition, budget, up_to, at_least)``: the
    #: budget, ``modes_up_to`` and ``modes_at_least`` that replace this
    #: effect's own when ``condition`` is true.
    modes_instead: tuple = ()
    #: The "otherwise" branch of a CONDITIONAL.
    otherwise: tuple[Effect, ...] = ()

    #: Whole abilities granted by GRANT_ABILITY, for the cases where a keyword
    #: name is not enough ("gains '{T}: draw a card'").
    granted_abilities: tuple = ()
    #: Prohibitions created by a RESTRICTION effect (CR 101.2). Data rather
    #: than code, so a new "can't" is a new entry and not a new special case.
    restrictions: tuple = ()
    #: For ROLL_DICE: how many faces each die has (CR 706.1). ``amount`` is
    #: how many dice.
    dice_sides: int = 0
    #: CR 706.2: added to the natural result to give the result. Modifiers
    #: from other sources are continuous effects and do not live here.
    dice_modifier: int = 0
    #: CR 706.2, the same for a modifier worked out as the die is rolled:
    #: "roll a d20 and add the number of cards in your hand".
    dice_add: Value | None = None
    #: CR 706.6: how many of the lowest rolls to ignore, as "ignore the lowest
    #: roll" asks. An ignored roll never happened, so nothing triggers on it.
    dice_ignore_lowest: int = 0
    #: For FLIP_COIN: "flip a coin until you lose a flip".
    until_loss: bool = False
    #: For FLIP_COIN: the text asks only for heads or tails, so nobody calls
    #: the coin and the flip is neither won nor lost (CR 705.2).
    uncalled: bool = False
    #: CR 706.3a: the results table, if the ability has one. Each entry is a
    #: range and what happens for a result inside it. Empty means CR 706.4 -
    #: no table, and the result is read by whatever comes after.
    outcomes: tuple = ()
    #: For CAST_WITHOUT_PAYING: which face to cast. CR 310.12b's "cast it
    #: transformed" is the only thing that needs it - everything else casts
    #: the front face, which is index 0 and the default.
    face_index: int = 0
    #: For CAST_WITHOUT_PAYING: cast a *copy* of the object rather than the
    #: object (CR 707.12), created in ``zone`` - or where the object is - and
    #: cast from there. Paradigm's "create a copy of this object in exile.
    #: You may cast the copy".
    cast_a_copy: bool = False
    #: For ADD_TYPE: supertypes to add - "is legendary in addition to its
    #: other types" (CR 205.4a).
    supertypes: Supertype = Supertype.NONE
    #: For SUSPEND_RULE: which rule is switched off, as its CR number - a
    #: member of ``cr101_rule_overrides.Rule``. ``targets`` and ``players``
    #: then say for whom, exactly as they do for a prohibition.
    rule: str = ""
    #: For COPY_PERMANENT: which object's copiable values to take (CR 613.2).
    copy_source: int = 0
    #: CR 601.2d: the amount is *divided* among the targets rather than
    #: applied to each of them. Two counters among two creatures is one each,
    #: not two each - which is a different card.
    divided: bool = False
    #: For ADD_TYPE: add the creature type this permanent recorded, rather
    #: than one named on the card.
    of_chosen_type: bool = False
    #: For ADD_MANA: produce the colour this permanent's controller chose,
    #: rather than a colour fixed when the card was parsed.
    colors_chosen: bool = False
    #: For ADD_MANA: "of any type that land produced" - one of the types
    #: the tapping this ability triggered on produced (the TAPPED_FOR_MANA
    #: event's ``data``, CR 106.12a); none without one (CR 106.5).
    colors_from_trigger: bool = False
    #: For ADD_MANA: "of any color in your commander's color identity" - the
    #: colours on offer are narrowed to that identity (CR 903.4), and there
    #: are none without a commander (CR 903.4f).
    colors_in_commander_identity: bool = False
    #: For ENTERS_AS_CHOICE: "as this enters *or is turned face up*" (CR
    #: 208.2b) - the choice is made again as it turns face up.
    also_when_turned_face_up: bool = False
    #: For ATTACH: what is being attached, when it is not the ability's own
    #: source. "Attach *that Equipment* to target creature" names a different
    #: permanent, and attaching the source instead would move the wrong one.
    attached_to: ObjectFilter | None = None
    #: For EXTRA_TRIGGER: what must have caused the event, when the card says
    #: so ("if a *land* entering causes..."). None means any cause at all.
    trigger_cause: ObjectFilter | None = None
    #: For VENTURE: CR 701.49d's "venture into [quality]" - the quality a
    #: dungeon entered this way must have, e.g. "Undercity". Empty for the
    #: plain "venture into the dungeon".
    dungeon_quality: str = ""

    #: For MOVE_COUNTERS: "any number of", "one or more" - the player says how
    #: many as it resolves (CR 608.2d). Otherwise ``amount`` of them, or all.
    up_to: bool = False

    #: The oracle text this came from, kept for the replay log and for the
    #: coverage report.
    text: str = ""

    @property
    def is_unparsed(self) -> bool:
        if self.kind is EffectKind.UNPARSED:
            return True
        return any(child.is_unparsed for child in self.children + self.otherwise)

    @property
    def is_continuous(self) -> bool:
        return self.kind in CONTINUOUS_KINDS

    @property
    def targets_its_player(self) -> bool:
        """Whether the target is the *player*, with ``targets`` describing
        what of theirs the instruction acts on.

        "Target player sacrifices a creature", "exile target player's
        graveyard", "look at target opponent's hand": the word "target"
        belongs to the player (CR 115.1), who is chosen as the spell or
        ability goes on the stack (CR 601.2c). The creature, graveyard or hand
        is not a target - it is found, or chosen by that player, as the
        instruction is carried out (CR 608.2d).
        """
        return (
            self.is_targeted
            and self.targets is not None
            and self.players is not None
            and self.players.scope in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT)
        )

    @property
    def targets_a_player(self) -> bool:
        """Whether this instruction's target is a player and only a player."""
        return self.is_targeted and (self.targets is None or self.targets_its_player)

    @property
    def target_optional(self) -> bool:
        """"Up to one target ...": the target may be left unchosen (CR 601.2c).
        A player named as the target is never optional however many of their
        objects the instruction then acts on."""
        return (
            self.targets is not None
            and self.targets.up_to
            and not self.targets.fewest
            and not self.targets_its_player
        )

    def walk(self):
        """Yield this effect and every descendant."""
        yield self
        for child in self.children + self.otherwise:
            yield from child.walk()

    def __str__(self) -> str:
        if self.text:
            return self.text
        parts = [self.kind.name.lower()]
        if not self.amount.is_constant or self.amount.constant:
            parts.append(str(self.amount))
        if self.targets is not None:
            parts.append(str(self.targets))
        if self.players is not None:
            parts.append(str(self.players))
        return " ".join(parts)


def unparsed(text: str) -> Effect:
    """An effect the parser could not read.

    Deliberately constructible so that a partly-understood ability records what
    it failed on instead of silently producing a shorter effect list.
    """
    return Effect(EffectKind.UNPARSED, text=text)


NO_EFFECT = Effect(EffectKind.NOTHING)

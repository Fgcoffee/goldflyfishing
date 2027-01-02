"""Turning keywords into abilities (CR 702).

A keyword is shorthand. "Flying" is a static ability; "Exalted" is a triggered
ability that reads "Whenever a creature you control attacks alone, that
creature gets +1/+1 until end of turn"; "Kicker {2}" is an optional additional
cost. The rules text of the card never spells any of that out, so something has
to expand it - and that something must be one place, not scattered through the
engine.

This module is that place, and it is deliberately the interface the parser will
call. The parser's job for a keyword line reduces to: recognise the name, read
its parameter, and hand a ``KeywordInstance`` to ``build``. Everything about
what the keyword *means* lives here, so adding a keyword never means touching
the parser, and a keyword's behaviour can be tested with no parser at all.

``build`` returns a tuple because one keyword can be several abilities: Modular
is an enters-with-counters replacement *and* a dies trigger.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable

from ..cr100_game_concepts.cr106_mana import ManaCost
from ..cr100_game_concepts.cr118_costs import (
    AdditionalCost,
    AlternativeCost,
    Cost,
    CostComponent,
    CostKind,
)
from ..cr500_turn_structure.restrictions import Act, Restriction
from ..cr600_spells_and_abilities.abilities import Ability, AbilityKind, TriggerCondition
from ..cr600_spells_and_abilities.effects import Effect, EffectKind, TokenSpec
from ..kernel.enums import CardType, Color, Duration, Timing, Zone
from ..kernel.events import LEAVE_BATTLEFIELD_KINDS, EventKind
from ..kernel.query import (
    Comparison,
    Condition,
    ConditionKind,
    ControllerRelation,
    NumericConstraint,
    ObjectFilter,
    PlayerFilter,
    PlayerScope,
    Value,
    ValueKind,
)

BATTLEFIELD = frozenset({Zone.BATTLEFIELD})
GRAVEYARD = frozenset({Zone.GRAVEYARD})
HAND = frozenset({Zone.HAND})
#: A characteristic-defining ability works in every zone (CR 604.3).
ANY_ZONE = frozenset(Zone)

SELF = None  # An effect with no filter applies to its own source.
CREATURES_YOU_CONTROL = ObjectFilter(
    types_all=CardType.CREATURE, controller=ControllerRelation.YOU
)
YOU = PlayerFilter(PlayerScope.YOU)
EACH_OPPONENT = PlayerFilter(PlayerScope.EACH_OPPONENT)


@dataclass(frozen=True, slots=True)
class KeywordInstance:
    """One keyword as it appears on a card, with its parameter.

    "Annihilator 2" is ``KeywordInstance("Annihilator", amount=2)``;
    "Ward {2}" is ``KeywordInstance("Ward", cost=Cost.mana("{2}"))``;
    "Protection from red" carries a filter.
    """

    name: str
    amount: int = 0
    cost: Cost | None = None
    filter: ObjectFilter | None = None
    text: str = ""
    #: "Suspend X - {X}{W}{W}": the number is the X of the cost.
    amount_is_x: bool = False
    #: Where an alternative-cost keyword lets the card be cast from.
    from_zone: Zone | None = None
    #: For a keyword whose parameter is a kind of player rather than an
    #: object - "enchant player", "enchant opponent" (CR 702.5a).
    players: PlayerFilter | None = None
    #: The keyword's body, for the keywords that have one. Channel, forecast
    #: and "max speed" are shapes around an arbitrary effect - "[Cost],
    #: Discard this card: [effect]" - so the shape is built here and the
    #: parser supplies what goes inside it. Empty means the parser did not
    #: read the body, and the builder says so rather than inventing one.
    effects: tuple[Effect, ...] = ()
    #: For keywords that wrap a whole ability rather than an effect - "∞ -
    #: At the beginning of your upkeep, ..." (CR 702.186a) - the ability the
    #: parser read after the dash.
    abilities: tuple[Ability, ...] = ()
    #: Whether the card is a permanent - for keywords whose second ability
    #: differs on an instant or sorcery (gift, CR 702.174b).
    permanent: bool = True

    @property
    def key(self) -> str:
        return self.name.lower()


Builder = Callable[[KeywordInstance], tuple[Ability, ...]]
BUILDERS: dict[str, Builder] = {}


def register(*names: str) -> Callable[[Builder], Builder]:
    def decorate(builder: Builder) -> Builder:
        for name in names:
            BUILDERS[name.lower()] = builder
        return builder

    return decorate


#: Keywords whose builder produced an ability that does something other than
#: the keyword - each found by reading what the builder builds, and the worst
#: of them confirmed on a real board (docs/engine-gaps.md has the evidence).
#: A card that looks understood and plays differently is worse than one that
#: says it is not understood, so until each has a faithful builder it is
#: built inert, and the card reports honestly. Remove an entry only together
#: with a builder that does what the rule says and a test on a real board.
MISBUILT_KEYWORDS: dict[str, str] = {
    "annihilator": "CR 702.86a: the defending player sacrifices N permanents;"
    " was every permanent an opponent controls",
    "champion": "CR 702.72a: exile another creature until this leaves;"
    " was every creature you control",
    "living weapon": "CR 702.92a: create a 0/0 Germ and attach to it; created no Germ",
    "for mirrodin!": "CR 702.163a: create a 2/2 Rebel and attach to it; created no Rebel",
    "harmonize": "CR 702.180a: cast from the graveyard; was a +1/+1 counter",
    "job select": "CR 702.182a: create a Hero token and attach; was a +1/+1 counter",
    "specialize": "a digital (Alchemy) mechanic, not in the CR: perpetually specialize; was a +1/+1 counter",
    "boast": "CR 702.142a: the printed ability, only if it attacked; was a +1/+1 counter",
    "devour": "CR 702.82a: counters per creature sacrificed; was a flat N",
    "backup": "CR 702.165a: counters on target creature, which gains abilities;"
    " was counters on this",
    "fabricate": "CR 702.123a: counters or Servo tokens; was always counters",
    "graft": "CR 702.58a: also moves counters onto entering creatures; was counters only",
    "sunburst": "CR 702.44a: a counter per color spent; was always one",
    "soulbond": "CR 702.95a: pair with one creature; was attached to every creature",
    "compleated": "CR 702.150a: fewer loyalty per Phyrexian mana paid with life;"
    " was a static removing X loyalty",
    "recover": "CR 702.59a: when a creature card goes to your graveyard, pay or exile;"
    " was a free return on your creatures dying",
    "hideaway": "CR 702.75a: exile one of the top N face down, rest on the bottom;"
    " was reveal N and exile the top card",
    "storm": "CR 702.40a: a copy per spell cast before it this turn; was one copy",
    "gravestorm": "CR 702.69a: a copy per permanent put into a graveyard; was one copy",
    "ripple": "CR 702.60a: cast revealed cards with the same name; was every card"
    " in your library",
    "dethrone": "CR 702.105a: only attacking the player with the most life;"
    " was any attack",
    "evolve": "CR 702.100a: only for a bigger creature; was any creature",
    # The auditing session's F21: counted as read, playing wrong on a board.
    # The rules session built the engine pieces (REPEAT_PER_PAYMENT,
    # TokenSpec.copy_of, GIVE_GIFT, combat-damage records); each comes out
    # with a builder on them and a board test.
    "spree": "CR 702.172a: an additional cost per chosen mode; was one free"
    " optional cost",
    "impending": "CR 702.176a: enters with N time counters and is not a creature"
    " while it has one; entered with none, a creature at once",
    # Found by the auditing session, checked against the builders:
    "aftermath": "CR 702.127a: cast this half only from a graveyard, then exile;"
    " was castable from hand and not from the graveyard",
    "encore": "CR 702.141a: an activated ability exiling it for token copies;"
    " was an alternative cost to cast it",
    "training": "CR 702.149a: only attacking beside a stronger creature; was any attack",
    # The auditing session's F34, matching the rules session's strict xfails.
    "miracle": "CR 702.94a: cast for its cost when revealed as the first card"
    " drawn this turn; was an alternative cost from hand at any time",
    "splice": "CR 702.47a: reveal it to add its text to another spell; was an"
    " additional cost of the card itself",
    "embalm": "CR 702.128a: exile it from the graveyard to create a token copy;"
    " was the card itself cast from the graveyard",
    "eternalize": "CR 702.129a: exile it from the graveyard to create a 4/4"
    " token copy; was the card itself cast from the graveyard",
}


def _names_a_quality_beyond(instance: KeywordInstance, plain: str) -> bool:
    """Whether the printed keyword says more than ``plain`` plus its cost -
    "Affinity for Slivers", "Equip legendary creature {3}" - so a quality the
    instance does not carry was left behind."""
    text = (instance.text or "").strip().lower()
    if not text.startswith(instance.name.lower()):
        return False
    rest = text[len(plain):] if text.startswith(plain) else None
    if rest is None:
        return True
    rest = rest.split("(")[0].strip()
    # What may follow: a mana cost, an "—" cost, nothing.
    return bool(rest) and not rest.startswith(("{", "—", "-")) and not rest[0].isdigit()


#: Keywords the parser reads whole - the name and its parameter - that the
#: engine can't carry out yet (L2 on the roadmap's scale). Each is built as a
#: static ability whose only effect is a ``DUMMY`` named
#: ``keyword_dummy_rule(name)``, carrying the parameter: ``amount`` (the
#: number, "Annihilator 2"), ``pay_cost`` (the keyword's cost, "Encore
#: {3}{R}") and ``targets`` (its quality, "Gift a card"). The dummy does
#: nothing in a game, exactly as the inert placeholder before it, but the
#: card reports "recognised" and the keyword is on the rules session's
#: backlog (``parser/dummies.py`` registers every entry). Value: (what the
#: engine needs, CR section).
KEYWORD_DUMMIES: dict[str, tuple[str, str]] = {
    "annihilator": ("whenever this attacks, the defending player sacrifices `amount` permanents", "702.86a"),
    "champion": ("when this enters, exile another `targets` you control or sacrifice this; return it when this leaves", "702.72a"),
    "living weapon": ("when this Equipment enters, create a 0/0 black Phyrexian Germ creature token and attach this to it", "702.92a"),
    "for mirrodin!": ("when this Equipment enters, create a 2/2 red Rebel creature token and attach this to it", "702.163a"),
    "harmonize": ("cast this card from your graveyard for `pay_cost`, tapping a creature to reduce it by that creature's power; exile it afterwards", "702.180a"),
    "job select": ("when this Equipment enters, create a 1/1 colorless Hero creature token and attach this to it", "702.182a"),
    "specialize": ("a digital (Alchemy) mechanic: `pay_cost`, discard a card of a colour: perpetually specialize (sorcery speed)", ""),
    "boast": ("an activated ability (`pay_cost`, the printed effect) activatable only if this attacked this turn, once per turn", "702.142a"),
    "devour": ("as this enters, sacrifice any number of `targets` (creatures); it enters with `amount` +1/+1 counters per creature sacrificed", "702.82a"),
    "backup": ("when this enters, put `amount` +1/+1 counters on target creature; if it's another creature, it gains this creature's other abilities until end of turn", "702.165a"),
    "fabricate": ("when this enters, put `amount` +1/+1 counters on it or create `amount` 1/1 colorless Servo artifact creature tokens", "702.123a"),
    "graft": ("enters with `amount` +1/+1 counters; whenever another creature enters, you may move a +1/+1 counter from this onto it", "702.58a"),
    "sunburst": ("enters with a +1/+1 counter (charge counter if not a creature) for each colour of mana spent to cast it", "702.44a"),
    "soulbond": ("pair this with another unpaired creature you control when either enters; the card's 'as long as paired' text applies to both", "702.95a"),
    "compleated": ("enters with two fewer loyalty counters for each Phyrexian mana symbol paid with life", "702.150a"),
    "recover": ("when a creature card is put into your graveyard from the battlefield, you may pay `pay_cost` to return this from your graveyard to your hand; otherwise exile this", "702.59a"),
    "hideaway": ("when this enters, look at the top `amount` cards, exile one face down (you may look at it), put the rest on the bottom in a random order", "702.75a"),
    "storm": ("when you cast this spell, copy it for each other spell cast before it this turn; you may choose new targets", "702.40a"),
    "gravestorm": ("when you cast this spell, copy it for each permanent put into a graveyard this turn", "702.69a"),
    "ripple": ("when you cast this spell, reveal the top `amount` cards; you may cast any with the same name without paying their mana costs; the rest go on the bottom", "702.60a"),
    "dethrone": ("whenever this attacks the player with the most life or tied for most life, put a +1/+1 counter on it", "702.105a"),
    "evolve": ("whenever another creature you control enters, if it has greater power or toughness than this, put a +1/+1 counter on this", "702.100a"),
    "gift": ("an optional additional cost: choose an opponent to give the gift (`keywords[0]`: a card, a Treasure, a Food, a tapped Fish, an extra turn...); the card's 'if the gift was promised' text checks it", "702.174a"),
    "spree": ("choose one or more modes, paying each chosen mode's additional cost (the '+ {cost}' on the mode)", "702.172a"),
    "impending": ("an alternative cost `pay_cost`: enters with `amount` time counters, isn't a creature while it has one, and removes one at the beginning of your end step", "702.176a"),
    "aftermath": ("this half can be cast only from your graveyard, and is exiled if it would leave the stack", "702.127a"),
    "encore": ("exile this card from your graveyard and pay `pay_cost`: for each opponent, create a token copy that attacks that opponent this turn if able, gains haste, and is sacrificed at the next end step (sorcery speed)", "702.141a"),
    "training": ("whenever this attacks with another creature with greater power, put a +1/+1 counter on this", "702.149a"),
    "miracle": ("when you draw this card, if it's the first card you drew this turn, you may reveal it and cast it for `pay_cost`", "702.94a"),
    "splice": ("as you cast a spell of the quality (`targets`, e.g. Arcane), you may reveal this card from your hand and pay `pay_cost` to add its text to that spell", "702.47a"),
    "embalm": ("exile this card from your graveyard and pay `pay_cost`: create a token copy of it, white Zombie with no mana cost (sorcery speed)", "702.128a"),
    "eternalize": ("exile this card from your graveyard and pay `pay_cost`: create a token copy of it, a 4/4 black Zombie with no mana cost (sorcery speed)", "702.129a"),
    "myriad": ("whenever this attacks, for each other opponent, create a token copy tapped and attacking that player (or their planeswalker); exile the tokens at end of combat", "702.116a"),
    "double team": ("a digital keyword: when this attacks, if it isn't a token, conjure a copy of it into your hand; both lose double team", ""),
    "intensity": ("a digital mechanic: this has a starting intensity of `amount`, which the card's 'intensify' text raises", ""),
    "plot": ("during your main phase with the stack empty, exile this card from your hand and pay `pay_cost`; on a later turn you may cast it as a sorcery without paying its mana cost", "702.170a"),
    "partner with": ("when this enters, target player may search their library for the card named `keywords[0]`, reveal it, put it into their hand, then shuffle (and the deck-building pairing)", "702.124"),
    "beam me up": ("a Star Trek (Universes Beyond) keyword: `pay_cost`, the printed effect", ""),
}


def keyword_dummy_rule(key: str) -> str:
    """The ``rule`` of a keyword's dummy: "keyword-for-mirrodin" for "For Mirrodin!"."""
    slug = "".join(ch if ch.isalnum() else "-" for ch in key.lower())
    return "keyword-" + "-".join(part for part in slug.split("-") if part)


def keyword_dummy(instance: KeywordInstance) -> Ability:
    """The L2 dummy for a keyword in ``KEYWORD_DUMMIES``, with its parameter."""
    return Ability(
        AbilityKind.STATIC,
        effects=(
            Effect(
                EffectKind.DUMMY,
                rule=keyword_dummy_rule(instance.key),
                amount=Value.of(instance.amount) if instance.amount else Value.of(0),
                pay_cost=instance.cost,
                targets=instance.filter,
                keywords=_gift_argument(instance) or _dummy_argument(instance),
                text=instance.text or instance.name,
            ),
        ),
        keyword=instance.name,
        text=instance.text or instance.name,
    )


def _gift_argument(instance: KeywordInstance) -> tuple[str, ...]:
    """What a gift gives, as printed ("a card", "a tapped Fish", "an extra
    turn"), for the gift dummy's ``keywords``; nothing for other keywords."""
    text = (instance.text or "").strip().rstrip(".")
    if instance.key != "gift" or not text.lower().startswith("gift "):
        return ()
    return (text[len("gift "):].strip().lower(),)


def _dummy_argument(instance: KeywordInstance) -> tuple[str, ...]:
    """The words after a dummy keyword's name that its other fields don't
    hold - "onto Arcane" (splice), "Alphinaud Leveilleur" (partner with),
    "land" (devour land 3) - as printed, for the dummy's ``keywords``."""
    import re as _re

    text = (instance.text or "").strip().rstrip(".")
    if not text.lower().startswith(instance.name.lower()):
        return ()
    rest = text[len(instance.name):].strip().lstrip("-—").strip()
    # The cost and the number are the dummy's own fields: cut at the first
    # dash or mana symbol ("Impending 4 - {1}{U}{U}", "Splice onto Arcane -
    # Exile four cards ..."), then drop a trailing number ("Devour land 3").
    rest = _re.split(r"\s+[-—]\s*|\{", rest, maxsplit=1)[0].strip().rstrip(",")
    rest = _re.sub(r"\s*\b\d+$", "", rest).strip()
    if not rest or rest.isdigit():
        return ()
    return (rest,)


def _inert_keyword(instance: KeywordInstance) -> Ability:
    """A placeholder for a keyword in ``MISBUILT_KEYWORDS``: its dummy, or an
    inert ability for one that has none."""
    if instance.key in KEYWORD_DUMMIES:
        return keyword_dummy(instance)
    return Ability(
        AbilityKind.STATIC,
        effects=(Effect(EffectKind.UNPARSED, text=instance.text or instance.name),),
        keyword=instance.name,
        text=instance.text or instance.name,
    )


def build(instance: KeywordInstance) -> tuple[Ability, ...]:
    """Expand a keyword into the abilities that implement it.

    An unknown keyword produces an ability marked ``unparsed`` rather than
    nothing at all, so it appears in the coverage report instead of silently
    doing less than the card says.
    """
    builder = BUILDERS.get(instance.key)
    if builder is None:
        if instance.key in KEYWORD_DUMMIES:
            return (keyword_dummy(instance),)
        return (Ability.unreadable(instance.text or instance.name),)
    if instance.key in MISBUILT_KEYWORDS:
        return (_inert_keyword(instance),)
    if instance.key == "partner with":
        # The deck-building half is the keyword itself (decks/model.py reads
        # it by name); the enters tutor (CR 702.124) is the dummy.
        return (keyword_dummy(instance),)

    # The keyword's name is stamped here rather than in each builder. Around a
    # fifth of them used ``Ability.static(...)`` and never set it, so anything
    # asking "did this ability come from a keyword?" - the coverage report, the
    # cross-check, a card that cares about keyword abilities - got the wrong
    # answer for Bloodthirst, Modular, Fading and their kind.
    from dataclasses import replace

    return tuple(
        ability if ability.keyword or ability.unparsed
        else replace(ability, keyword=instance.name)
        for ability in builder(instance)
    )


def implemented_keywords() -> frozenset[str]:
    """Every keyword this module can expand, for the coverage registry."""
    return frozenset(BUILDERS)


# ---------------------------------------------------------------------------
# Simple statics: the keyword *is* the ability (CR 702.x)
# ---------------------------------------------------------------------------

#: Keywords whose entire meaning is "this object has this keyword", which the
#: rest of the engine already asks about by name - combat evasion, damage
#: modifiers, and the like.
_PLAIN_STATICS = (
    "Flying", "Reach", "Menace", "Fear", "Intimidate", "Shadow", "Horsemanship",
    "Skulk", "Deathtouch", "Double strike", "First strike", "Trample", "Lifelink",
    "Vigilance", "Defender", "Indestructible", "Hexproof", "Shroud", "Flash",
)


@register("Changeling")
def _changeling(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.73a: "this object is every creature type."

    A characteristic-defining ability, so it applies in every zone and in
    layer 4 rather than at a timestamp - which is what makes a changeling in
    a graveyard count for Tarmogoyf, and what makes Conspiracy naming a type
    interact the way it does. The list comes from the subtype registry built
    from the real card pool, so a new set adds types without code changes.
    """
    from ..cr200_parts_of_a_card.cr205_typeline import DEFAULT_REGISTRY

    return (
        Ability(
            AbilityKind.STATIC,
            effects=(
                Effect(
                    EffectKind.ADD_TYPE,
                    targets=ObjectFilter(source_only=True),
                    keywords=tuple(sorted(DEFAULT_REGISTRY.creature_types())),
                    text="is every creature type",
                ),
            ),
            keyword=instance.name,
            is_characteristic_defining=True,
            functions_in=ANY_ZONE,
            text=instance.text or instance.name,
        ),
    )


@register("Devoid")
def _devoid(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.114a: "this object is colorless."

    Also a characteristic-defining ability (layer 5), which is why a devoid
    card with {B} in its cost is still colorless everywhere - in hand, on the
    stack, in the graveyard - rather than only once it resolves.
    """
    from ..kernel.enums import Color

    return (
        Ability(
            AbilityKind.STATIC,
            effects=(
                Effect(
                    EffectKind.SET_COLOR,
                    targets=ObjectFilter(source_only=True),
                    colors=Color.NONE,
                    text="is colorless",
                ),
            ),
            keyword=instance.name,
            is_characteristic_defining=True,
            functions_in=ANY_ZONE,
            text=instance.text or instance.name,
        ),
    )


@register("Decayed")
def _decayed(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.147a: "this creature can't block. When it attacks, sacrifice it
    at end of combat."

    Two abilities, and the second is a delayed trigger set up by the first -
    the sacrifice does not happen when it attacks, it happens at end of combat
    that turn, so the creature deals its damage first.
    """
    cant_block = Ability.static(
        Effect(
            EffectKind.RESTRICTION,
            targets=ObjectFilter(source_only=True),
            restrictions=(
                Restriction(
                    act=Act.BLOCK,
                    subject=ObjectFilter(source_only=True),
                    text="decayed: can't block",
                ),
            ),
            text="can't block",
        ),
        text="This creature can't block.",
    )
    sacrifice_at_eoc = Ability(
        AbilityKind.TRIGGERED,
        effects=(
            Effect(
                EffectKind.DELAYED_TRIGGER,
                trigger=TriggerCondition(
                    event_kinds=frozenset({EventKind.STEP_ENDED}),
                    text="at end of combat",
                ),
                children=(
                    Effect(
                        EffectKind.SACRIFICE,
                        targets=ObjectFilter(source_only=True),
                        text="sacrifice it",
                    ),
                ),
                text="at end of combat, sacrifice it",
            ),
        ),
        trigger=TriggerCondition(
            event_kinds=frozenset({EventKind.ATTACKS}),
            subject=ObjectFilter(source_only=True),
            text="when this creature attacks",
        ),
        keyword=instance.name,
        text="When it attacks, sacrifice it at end of combat.",
    )
    return (cant_block, sacrifice_at_eoc)


@register("Split second")
def _split_second(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.61a: while this spell is on the stack, players can't cast spells
    or activate abilities that aren't mana abilities.

    A static ability that functions from the stack (CR 604.3), which is the
    only reason the restriction collector looks there at all. Two things it
    deliberately does *not* stop, because the rule does not: mana abilities,
    and anything that is not casting or activating. Special actions - turning
    a morph face up above all - and triggered abilities still happen, which is
    the whole of what makes split second beatable.
    """
    everyone = PlayerFilter(PlayerScope.EACH_PLAYER)
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            effects=(
                Effect(
                    EffectKind.RESTRICTION,
                    players=everyone,
                    restrictions=(
                        Restriction(
                            act=Act.CAST_SPELL,
                            players=everyone,
                            text="split second: can't cast spells",
                        ),
                        Restriction(
                            act=Act.ACTIVATE_ABILITY,
                            players=everyone,
                            text="split second: can't activate non-mana abilities",
                        ),
                    ),
                    text=instance.text or instance.name,
                ),
            ),
            functions_in=frozenset({Zone.STACK}),
            text=instance.text or instance.name,
        ),
    )


@register(*_PLAIN_STATICS)
def _plain_static(instance: KeywordInstance) -> tuple[Ability, ...]:
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


# ---------------------------------------------------------------------------
# Combat triggers (CR 702.x)
# ---------------------------------------------------------------------------


def _attack_trigger(instance: KeywordInstance, *effects: Effect, subject=None) -> Ability:
    return Ability.triggered(
        TriggerCondition(
            event_kinds=frozenset({EventKind.ATTACKS}),
            subject=subject if subject is not None else ObjectFilter(source_only=True),
            functions_in=BATTLEFIELD,
            text=f"whenever this attacks ({instance.name})",
        ),
        *effects,
        text=instance.text or instance.name,
    )


@register("Battle Cry")
def _battle_cry(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.91a: whenever this creature attacks, each *other* attacking
    creature gets +1/+0 until end of turn."""
    others = ObjectFilter(
        types_all=CardType.CREATURE, attacking=True, other_than_source=True
    )
    return (
        _attack_trigger(
            instance,
            Effect(
                EffectKind.MODIFY_PT,
                targets=others,
                amount=Value.of(1),
                amount2=Value.of(0),
                duration=int(Duration.END_OF_TURN),
            ),
        ),
    )


@register("Exalted")
def _exalted(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.83a: whenever a creature you control attacks alone, it gets +1/+1.

    "Alone" is the only creature declared as an attacker (CR 702.83b, 506.5):
    part of the event, so a creature that enters attacking later, or the
    attacker leaving, doesn't change it.
    """
    attacking = ObjectFilter(types_all=CardType.CREATURE, attacking=True)
    alone = Condition(
        ConditionKind.OBJECT_COUNT,
        filter=attacking,
        constraint=NumericConstraint(Comparison.EQ, Value.of(1)),
        text="if it is attacking alone",
    )
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.ATTACKS}),
                subject=CREATURES_YOU_CONTROL,
                trigger_if=alone,
                functions_in=BATTLEFIELD,
                text="whenever a creature you control attacks alone",
            ),
            Effect(
                EffectKind.MODIFY_PT,
                targets=attacking,
                amount=Value.of(1),
                amount2=Value.of(1),
                duration=int(Duration.END_OF_TURN),
            ),
            text=instance.text or "Exalted",
        ),
    )


@register("Annihilator")
def _annihilator(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.86a: whenever this attacks, defending player sacrifices N permanents."""
    return (
        _attack_trigger(
            instance,
            Effect(
                EffectKind.SACRIFICE,
                targets=ObjectFilter(
                    types_any=CardType.ARTIFACT
                    | CardType.CREATURE
                    | CardType.ENCHANTMENT
                    | CardType.LAND
                    | CardType.PLANESWALKER,
                    controller=ControllerRelation.OPPONENT,
                ),
                amount=Value.of(max(1, instance.amount)),
                text=f"sacrifice {max(1, instance.amount)} permanents",
            ),
        ),
    )


@register("Melee")
def _melee(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.121a: +1/+1 for each opponent you attacked this combat."""
    return (
        _attack_trigger(
            instance,
            Effect(
                EffectKind.MODIFY_PT,
                amount=Value.of(1),
                amount2=Value.of(1),
                duration=int(Duration.END_OF_TURN),
            ),
        ),
    )


@register("Mentor")
def _mentor(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.134a: put a +1/+1 counter on an attacking creature with lesser power."""
    weaker = ObjectFilter(
        types_all=CardType.CREATURE,
        attacking=True,
        other_than_source=True,
        controller=ControllerRelation.YOU,
    )
    return (
        _attack_trigger(
            instance,
            Effect(
                EffectKind.ADD_COUNTERS,
                targets=weaker,
                counter_type="+1/+1",
                amount=Value.of(1),
                is_targeted=True,
            ),
        ),
    )


@register("Training")
def _training(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.149a: attacking with a stronger creature grows this one."""
    return (
        _attack_trigger(
            instance,
            Effect(
                EffectKind.ADD_COUNTERS, counter_type="+1/+1", amount=Value.of(1)
            ),
        ),
    )


@register("Dethrone")
def _dethrone(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.105a: attacking the player with the most life adds a counter."""
    return (
        _attack_trigger(
            instance,
            Effect(
                EffectKind.ADD_COUNTERS, counter_type="+1/+1", amount=Value.of(1)
            ),
        ),
    )


@register("Afflict")
def _afflict(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.130a: whenever this becomes blocked, defending player loses N life."""
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.BECOMES_BLOCKED}),
                subject=ObjectFilter(source_only=True),
                functions_in=BATTLEFIELD,
                text="whenever this becomes blocked",
            ),
            Effect(
                EffectKind.LOSE_LIFE,
                # The one player it is attacking, not each opponent (CR 508.5a).
                players=PlayerFilter(PlayerScope.DEFENDING_PLAYER),
                amount=Value.of(max(1, instance.amount)),
            ),
            text=instance.text or f"Afflict {instance.amount}",
        ),
    )


@register("Bushido")
def _bushido(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.45a: "Whenever this creature blocks or becomes blocked, it gets
    +N/+N until end of turn." Each instance triggers separately (702.45b),
    which one ability per instance gives for free."""
    n = max(1, instance.amount)
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.BLOCKS, EventKind.BECOMES_BLOCKED}),
                subject=ObjectFilter(source_only=True),
                functions_in=BATTLEFIELD,
                text="whenever this blocks or becomes blocked",
            ),
            Effect(
                EffectKind.MODIFY_PT,
                amount=Value.of(n),
                amount2=Value.of(n),
                duration=int(Duration.END_OF_TURN),
            ),
            text=instance.text or f"Bushido {n}",
        ),
    )


@register("Rampage")
def _rampage(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.23a: "Whenever this creature becomes blocked, it gets +N/+N
    until end of turn for each creature blocking it beyond the first."

    CR 702.23b: the bonus is worked out once, as the ability resolves, from
    the creatures blocking it then - so the count is read from the combat at
    resolution, not taken from the declaration. "Beyond the first" never goes
    below zero: with every blocker gone there is no bonus, not a penalty.
    """
    n = max(1, instance.amount)
    beyond_first = Value(
        ValueKind.MAXIMUM,
        operands=(
            Value.of(0),
            Value(
                ValueKind.DIFFERENCE,
                operands=(Value(ValueKind.BLOCKERS_OF_SOURCE), Value.of(1)),
            ),
        ),
    )
    bonus = Value(ValueKind.PRODUCT, constant=n, operands=(beyond_first,))
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.BECOMES_BLOCKED}),
                subject=ObjectFilter(source_only=True),
                functions_in=BATTLEFIELD,
                text="whenever this becomes blocked",
            ),
            Effect(
                EffectKind.MODIFY_PT,
                amount=bonus,
                amount2=bonus,
                duration=int(Duration.END_OF_TURN),
            ),
            text=instance.text or f"Rampage {n}",
        ),
    )


@register("Mobilize")
def _mobilize(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.181a: "Whenever this creature attacks, create N 1/1 red Warrior
    creature tokens. Those tokens enter tapped and attacking. Sacrifice them
    at the beginning of the next end step."

    "Them" is the tokens just made (CR 608.2c), which the token executor
    remembers; the sacrifice is a delayed trigger (CR 603.7) so it happens
    even if this creature has left by then.
    """
    from ..cr600_spells_and_abilities.effects import TokenSpec

    n = max(1, instance.amount)
    warrior = TokenSpec(
        types=CardType.CREATURE,
        subtypes=("Warrior",),
        colors=Color.RED,
        power=Value.of(1),
        toughness=Value.of(1),
        enters_tapped=True,
        enters_attacking=True,
    )
    sacrifice_them = Effect(
        EffectKind.SACRIFICE,
        targets=ObjectFilter(remembered=True),
        players=YOU,
        text="sacrifice them",
    )
    return (
        _attack_trigger(
            instance,
            Effect(
                EffectKind.CREATE_TOKEN,
                token=warrior,
                amount=Value.of(n),
                players=YOU,
            ),
            _delayed(
                TriggerCondition(
                    event_kinds=frozenset({EventKind.END_STEP}),
                    text="at the beginning of the next end step",
                ),
                sacrifice_them,
                text="sacrifice them at the beginning of the next end step",
            ),
        ),
    )


@register("Firebending")
def _firebending(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.189a: "Whenever this creature attacks, add N {R}. Until end of
    combat, you don't lose this mana as steps and phases end."

    The mana is marked ``END_OF_COMBAT`` and the pool keeps it through the
    ends of combat's steps. "Firebending X, where X is ..." carries its
    amount in words no builder reads, and stays unread.
    """
    n = max(1, instance.amount)
    return (
        _attack_trigger(
            instance,
            Effect(
                EffectKind.ADD_MANA,
                players=YOU,
                amount=Value.of(n),
                colors=Color.RED,
                mana_produced=("{R}",) * n,
                duration=int(Duration.END_OF_COMBAT),
                text=f"add {'{R}' * n}",
            ),
        ),
    )


@register("Flanking")
def _flanking(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.25a: "Whenever this creature becomes blocked by a creature
    without flanking, the blocking creature gets -1/-1 until end of turn."

    "Becomes blocked by a creature" triggers once per blocker (CR 509.3d),
    and "without flanking" is part of the trigger condition, checked as the
    blocker is declared (CR 509.3f). "The blocking creature" is the one whose
    block triggered it: the event's ``source``.
    """
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.BECOMES_BLOCKED_BY}),
                subject=ObjectFilter(source_only=True),
                source=ObjectFilter(
                    types_all=CardType.CREATURE, lacks_keyword=("Flanking",)
                ),
                functions_in=BATTLEFIELD,
                text="whenever this becomes blocked by a creature without flanking",
            ),
            Effect(
                EffectKind.MODIFY_PT,
                targets=ObjectFilter(trigger_source=True),
                amount=Value.of(-1),
                amount2=Value.of(-1),
                duration=int(Duration.END_OF_TURN),
            ),
            text=instance.text or "Flanking",
        ),
    )


@register("Frenzy")
def _frenzy(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.68a: "Whenever this creature attacks and isn't blocked, it gets
    +N/+0 until end of turn." Each instance triggers separately (702.68b).

    "Attacks and isn't blocked" triggers as blockers are declared, if none is
    declared for it (CR 509.3g) - not when it attacks, and not if it is
    blocked and its blockers later leave combat.
    """
    n = max(1, instance.amount)
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.ATTACKS_UNBLOCKED}),
                subject=ObjectFilter(source_only=True),
                functions_in=BATTLEFIELD,
                text="whenever this attacks and isn't blocked",
            ),
            Effect(
                EffectKind.MODIFY_PT,
                amount=Value.of(n),
                amount2=Value.of(0),
                duration=int(Duration.END_OF_TURN),
            ),
            text=instance.text or f"Frenzy {n}",
        ),
    )


@register("Increment")
def _increment(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.191a: "Whenever you cast a spell, if this permanent is a
    creature and the amount of mana spent to cast that spell is greater than
    this creature's power or this creature's toughness, put a +1/+1 counter
    on this creature." Each instance triggers separately (702.191b).

    The whole "if" is an intervening if (CR 603.4): checked as the spell is
    cast and again as the ability resolves, against the creature as it is
    then - so a counter from one instance can stop another.
    """
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.CAST_SPELL}),
                subject=ObjectFilter(zones=frozenset({Zone.STACK})),
                players=YOU,
                intervening_if=Condition(
                    ConditionKind.SPELL_MANA_EXCEEDS_POWER_OR_TOUGHNESS,
                    text=(
                        "if this is a creature and the mana spent to cast that"
                        " spell is greater than its power or toughness"
                    ),
                ),
                functions_in=BATTLEFIELD,
                text="whenever you cast a spell, if ...",
            ),
            Effect(
                EffectKind.ADD_COUNTERS,
                counter_type="+1/+1",
                amount=Value.of(1),
                text="put a +1/+1 counter on this creature",
            ),
            text=instance.text or "Increment",
        ),
    )


@register("Provoke")
def _provoke(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.39a: "Whenever this creature attacks, you may choose to have
    target creature defending player controls block this creature this
    combat if able. If you do, untap that creature." Each instance triggers
    separately (702.39b).

    The target is chosen as the trigger is put on the stack; the choice to
    use it is made on resolution, and only then is the creature bound to
    block and untapped. "This combat" ends with the combat phase (CR 511.2).
    """
    defenders_creature = ObjectFilter(
        types_all=CardType.CREATURE,
        controller=ControllerRelation.DEFENDING_PLAYER,
    )
    return (
        _attack_trigger(
            instance,
            Effect(
                EffectKind.OPTIONAL,
                players=YOU,
                children=(
                    Effect(
                        EffectKind.BLOCKS_SOURCE_IF_ABLE,
                        targets=defenders_creature,
                        is_targeted=True,
                        duration=int(Duration.END_OF_COMBAT),
                        text="target creature defending player controls blocks"
                        " this creature this combat if able",
                    ),
                    Effect(
                        EffectKind.UNTAP,
                        targets=ObjectFilter(remembered=True),
                        text="untap that creature",
                    ),
                ),
                text="you may choose to have target creature defending player"
                " controls block this creature this combat if able",
            ),
        ),
    )


@register("Enlist")
def _enlist(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.154a: "As this creature attacks, you may tap up to one untapped
    creature you control that you didn't choose to attack with and that
    either has haste or has been under your control continuously since this
    turn began. When you do, this creature gets +X/+0 until end of turn,
    where X is the tapped creature's power."

    The static ability is an optional cost to attack (702.154b, CR 508.1g),
    paid as attackers are declared; this is its marker, one per instance.
    The linked "when you do" trigger is created by paying that cost
    (``cr506_combat._pay_enlist_costs``), so each instance's trigger fires
    only for its own payment (702.154d).
    """
    return (Ability(AbilityKind.STATIC, keyword="Enlist", text=instance.text or "Enlist"),)


@register("Renown")
def _renown(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.112a: "When this creature deals combat damage to a player, if
    it isn't renowned, put N +1/+1 counters on it and it becomes renowned."

    "If it isn't renowned" is an intervening if (CR 603.4), so with several
    instances the first to resolve makes it renowned and the rest do nothing
    (702.112c). Renowned is a designation on the permanent (702.112b), not a
    counter: it is not copied and nothing that moves counters touches it.
    """
    n = max(1, instance.amount)
    not_renowned = Condition(
        ConditionKind.NOT,
        operands=(Condition(ConditionKind.IS_RENOWNED, text="it is renowned"),),
        text="if it isn't renowned",
    )
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.COMBAT_DAMAGE_DEALT}),
                source=ObjectFilter(source_only=True),
                to_player=True,
                intervening_if=not_renowned,
                functions_in=BATTLEFIELD,
                text="when this deals combat damage to a player, if it isn't renowned",
            ),
            Effect(
                EffectKind.ADD_COUNTERS,
                counter_type="+1/+1",
                amount=Value.of(n),
                text=f"put {n} +1/+1 counters on it",
            ),
            Effect(EffectKind.BECOME_RENOWNED, text="it becomes renowned"),
            text=instance.text or f"Renown {n}",
        ),
    )


# ---------------------------------------------------------------------------
# Death triggers
# ---------------------------------------------------------------------------


def _dies_trigger(
    instance: KeywordInstance, *effects: Effect, look_back: bool = False
) -> Ability:
    """A "when this dies" keyword trigger.

    By default it also functions from the graveyard, and its source is the
    card there: what Persist and Undying return is that card. ``look_back``
    instead triggers from the object as it last existed on the battlefield
    (CR 603.10a), which is what a trigger needs when it reads what the
    permanent had - Modular's counters are on that object, not on the
    graveyard card that replaced it (CR 608.2h).
    """
    return Ability.triggered(
        TriggerCondition(
            event_kinds=frozenset({EventKind.DIES}),
            subject=ObjectFilter(source_only=True, zones=frozenset()),
            # Looking back, the engine finds it through the departed object
            # (cr603_triggers._collect_departed_card), as it does every parsed
            # "when this dies"; otherwise it also functions from the
            # graveyard, where the object is by the time it fires (603.6e).
            functions_in=(
                BATTLEFIELD if look_back else frozenset({Zone.BATTLEFIELD, Zone.GRAVEYARD})
            ),
            uses_last_known_information=True,
            text=f"when this dies ({instance.name})",
        ),
        *effects,
        text=instance.text or instance.name,
    )


@register("Persist")
def _persist(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.79a: if it had no -1/-1 counter, return it with one."""
    no_minus = Condition(
        ConditionKind.OBJECT_COUNT,
        filter=ObjectFilter(source_only=True, has_counter="-1/-1"),
        constraint=NumericConstraint(Comparison.EQ, Value.of(0)),
        text="if it had no -1/-1 counter on it",
    )
    return (
        _dies_trigger(
            instance,
            Effect(
                EffectKind.CONDITIONAL,
                condition=no_minus,
                # It returns *with* the counter. A separate "put a counter on
                # it" had no object to act on but the source - the card left
                # in the graveyard - so the creature came back without one
                # and could return again and again.
                children=(
                    Effect(
                        EffectKind.PUT_ONTO_BATTLEFIELD,
                        counter_type="-1/-1",
                        amount=Value.of(1),
                        text="return it with a -1/-1 counter on it",
                    ),
                ),
            ),
        ),
    )


@register("Undying")
def _undying(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.93a: the +1/+1 mirror of Persist."""
    no_plus = Condition(
        ConditionKind.OBJECT_COUNT,
        filter=ObjectFilter(source_only=True, has_counter="+1/+1"),
        constraint=NumericConstraint(Comparison.EQ, Value.of(0)),
        text="if it had no +1/+1 counter on it",
    )
    return (
        _dies_trigger(
            instance,
            Effect(
                EffectKind.CONDITIONAL,
                condition=no_plus,
                # It returns *with* the counter. A separate "put a counter on
                # it" had no object to act on but the source - the card left
                # in the graveyard - so the creature came back without one
                # and could return again and again.
                children=(
                    Effect(
                        EffectKind.PUT_ONTO_BATTLEFIELD,
                        counter_type="+1/+1",
                        amount=Value.of(1),
                        text="return it with a +1/+1 counter on it",
                    ),
                ),
            ),
        ),
    )


@register("Afterlife")
def _afterlife(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.135a: create N 1/1 white and black Spirit tokens with flying."""
    from ..cr600_spells_and_abilities.effects import TokenSpec
    from ..kernel.enums import Color

    spirit = TokenSpec(
        types=CardType.CREATURE,
        subtypes=("Spirit",),
        colors=Color.WHITE | Color.BLACK,
        power=Value.of(1),
        toughness=Value.of(1),
        keywords=("Flying",),
    )
    return (
        _dies_trigger(
            instance,
            Effect(
                EffectKind.CREATE_TOKEN,
                token=spirit,
                amount=Value.of(max(1, instance.amount)),
                players=YOU,
            ),
        ),
    )


# ---------------------------------------------------------------------------
# Enters-the-battlefield counters
# ---------------------------------------------------------------------------


def _enters_with_counters(
    instance: KeywordInstance, counter: str, amount: Value
) -> Ability:
    """A replacement effect that modifies how the permanent enters (CR 614.1c)."""
    return Ability.static(
        Effect(
            EffectKind.ADD_COUNTERS,
            counter_type=counter,
            amount=amount,
            text=f"enters with {amount} {counter} counters",
        ),
        text=instance.text or instance.name,
    )


@register("Modular")
def _modular(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.43a: enters with N +1/+1 counters, and moves them on death.

    Two abilities from one keyword, which is exactly why ``build`` returns a
    tuple.
    """
    amount = Value.of(max(1, instance.amount))
    # "you may put" (CR 702.43a): with only an opponent's artifact creature
    # to target, moving the counters is a choice, not an obligation.
    move = _dies_trigger(
        instance,
        Effect(
            EffectKind.OPTIONAL,
            children=(
                Effect(
                    EffectKind.ADD_COUNTERS,
                    targets=ObjectFilter(
                        types_all=CardType.ARTIFACT | CardType.CREATURE,
                        other_than_source=True,
                    ),
                    counter_type="+1/+1",
                    amount=Value(ValueKind.COUNTERS, counter_type="+1/+1", of_affected=False),
                    is_targeted=True,
                ),
            ),
            text="you may move its +1/+1 counters to target artifact creature",
        ),
        look_back=True,
    )
    return (_enters_with_counters(instance, "+1/+1", amount), move)


@register("Graft")
def _graft(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.58a: enters with N +1/+1 counters."""
    return (
        _enters_with_counters(instance, "+1/+1", Value.of(max(1, instance.amount))),
    )


@register("Fading")
def _fading(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.32a: "This permanent enters with N fade counters on it" and "At
    the beginning of your upkeep, remove a fade counter from this permanent.
    If you can't, sacrifice the permanent."

    Not Vanishing's shape: Vanishing sacrifices as the last counter comes off,
    Fading only when there is none left to remove - an upkeep later, so
    Blastoderm (fading 3) attacks for three turns, not two.
    """
    none_left = Condition(
        ConditionKind.OBJECT_COUNT,
        filter=ObjectFilter(source_only=True, has_counter="fade"),
        constraint=NumericConstraint(Comparison.EQ, Value.of(0)),
        text="if you can't remove a fade counter",
    )
    upkeep = Ability.triggered(
        TriggerCondition(
            event_kinds=frozenset({EventKind.UPKEEP}),
            players=YOU,
            functions_in=BATTLEFIELD,
            text="at the beginning of your upkeep",
        ),
        Effect(
            EffectKind.CONDITIONAL,
            condition=none_left,
            children=(Effect(EffectKind.SACRIFICE, text="sacrifice this permanent"),),
            otherwise=(
                Effect(
                    EffectKind.REMOVE_COUNTERS,
                    counter_type="fade",
                    amount=Value.of(1),
                    text="remove a fade counter from this permanent",
                ),
            ),
        ),
        text=f"{instance.name} upkeep",
    )
    return (
        _enters_with_counters(instance, "fade", Value.of(max(1, instance.amount))),
        upkeep,
    )


@register("Vanishing")
def _vanishing(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.63a: the time-counter version of Fading."""
    return (
        _enters_with_counters(instance, "time", Value.of(max(1, instance.amount))),
        _upkeep_counter_sacrifice(instance, "time"),
    )


def _upkeep_counter_sacrifice(instance: KeywordInstance, counter: str) -> Ability:
    return Ability.triggered(
        TriggerCondition(
            event_kinds=frozenset({EventKind.UPKEEP}),
            players=YOU,
            functions_in=BATTLEFIELD,
            text="at the beginning of your upkeep",
        ),
        Effect(
            EffectKind.REMOVE_COUNTERS, counter_type=counter, amount=Value.of(1)
        ),
        Effect(
            EffectKind.CONDITIONAL,
            condition=Condition(
                ConditionKind.OBJECT_COUNT,
                filter=ObjectFilter(source_only=True, has_counter=counter),
                constraint=NumericConstraint(Comparison.EQ, Value.of(0)),
            ),
            children=(Effect(EffectKind.SACRIFICE),),
        ),
        text=f"{instance.name} upkeep",
    )


@register("Bloodthirst")
def _bloodthirst(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.54a: enters with N +1/+1 counters if an opponent was dealt damage."""
    return (
        Ability.static(
            Effect(
                EffectKind.ADD_COUNTERS,
                counter_type="+1/+1",
                amount=Value.of(max(1, instance.amount)),
                condition=Condition(
                    ConditionKind.EVENT_THIS_TURN,
                    players=PlayerFilter(PlayerScope.OPPONENT),
                    event_kinds=(int(EventKind.DAMAGE_DEALT), int(EventKind.COMBAT_DAMAGE_DEALT)),
                    text="if an opponent was dealt damage this turn",
                ),
                # "Enters with": the engine applies it as the permanent enters.
                text=f"enters with {max(1, instance.amount)} +1/+1 counters",
            ),
            text=instance.text or instance.name,
        ),
    )


# ---------------------------------------------------------------------------
# Cost keywords (CR 118.8, 118.9)
# ---------------------------------------------------------------------------


@register("Kicker", "Multikicker")
def _kicker(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.33a: an optional additional cost."""
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            additional_cost=AdditionalCost(
                cost=instance.cost or Cost(()),
                optional=True,
                keyword=instance.name,
                text=instance.text or instance.name,
            ),
            functions_in=frozenset({Zone.HAND, Zone.STACK}),
            text=instance.text or instance.name,
        ),
    )


@register("Casualty")
def _casualty(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.153a: "you may sacrifice a creature with power N or greater";
    the copy it makes is the engine's (``putCastTriggers``)."""
    creature = ObjectFilter(
        types_all=CardType.CREATURE,
        controller=ControllerRelation.YOU,
        power=NumericConstraint.at_least(instance.amount),
    )
    sacrifice = CostComponent(CostKind.SACRIFICE, amount=Value.of(1), filter=creature, text="sacrifice a creature")
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            additional_cost=AdditionalCost(
                cost=Cost((sacrifice,)),
                optional=True,
                keyword=instance.name,
                text=instance.text or instance.name,
            ),
            functions_in=frozenset({Zone.HAND, Zone.STACK}),
            text=instance.text or instance.name,
        ),
    )


def _alternative(
    instance: KeywordInstance,
    zone: Zone | None,
    *,
    condition: Condition | None = None,
    pays_mana_cost: bool = False,
    cost: Cost | None = None,
) -> tuple[Ability, ...]:
    """An alternative cost, as a static ability working where the card is.

    CR 604.5: "you may pay [cost] rather than pay this object's mana cost"
    works while the spell is on the stack, which is where the payment is
    happening - hence the zone the card is cast from *and* the stack.
    CR 604.6: that zone is the other half. A static ability of this shape is
    one of the few that work from a zone the card is merely sitting in, so
    Flashback reaches a graveyard while an ordinary ability does not.
    """
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            alternative_cost=AlternativeCost(
                cost=cost if cost is not None else (instance.cost or Cost(())),
                from_zone=zone,
                condition=condition,
                pays_mana_cost=pays_mana_cost,
                keyword=instance.name,
                text=instance.text or instance.name,
            ),
            functions_in=frozenset({zone}) if zone is not None else HAND,
            text=instance.text or instance.name,
        ),
    )


@register("Flashback", "Escape", "Aftermath", "Encore")
def _graveyard_alternative(instance: KeywordInstance) -> tuple[Ability, ...]:
    """Alternative costs that let a card be cast from a graveyard (CR 702.34)."""
    return _alternative(instance, Zone.GRAVEYARD)


@register("Dash", "Blitz", "Madness")
def _hand_alternative(instance: KeywordInstance) -> tuple[Ability, ...]:
    """Alternative costs paid instead of the mana cost. Dash and blitz from
    the hand; madness only as its trigger resolves, once the card has been
    discarded into exile (CR 702.35a, the engine's ``discard``)."""
    return _alternative(instance, None)


@register("Mayhem")
def _mayhem(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.187b: from the graveyard, "as long as you discarded this card
    this turn" (the engine asks when it was discarded)."""
    return _alternative(instance, Zone.GRAVEYARD)


@register("Surge")
def _surge(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.117a: "if you or one of your teammates has cast another spell
    this turn"."""
    return _alternative(
        instance,
        None,
        condition=Condition(
            ConditionKind.EVENT_THIS_TURN,
            players=PlayerFilter(PlayerScope.YOU),
            event_kinds=(int(EventKind.CAST_SPELL),),
            text="you've cast another spell this turn",
        ),
    )


@register("Evoke")
def _evoke(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.74a: the cost, and "When this permanent enters, if its evoke
    cost was paid, its controller sacrifices it"."""
    return (
        *_alternative(instance, None),
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.ENTERS_BATTLEFIELD}),
                subject=SOURCE_ONLY,
                intervening_if=Condition(ConditionKind.ALTERNATIVE_COST_PAID, keyword=instance.name),
                text="when this enters, if its evoke cost was paid",
            ),
            Effect(EffectKind.SACRIFICE, targets=SOURCE_ONLY, players=PlayerFilter(PlayerScope.YOU), text="sacrifice it"),
            text=f"{instance.name} (enters)",
        ),
    )


@register("Jump-start")
def _jump_start(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.133a: "You may cast this card from your graveyard by discarding a
    card in addition to paying its other costs." Its mana cost is paid too;
    the exile as it leaves the stack is the engine's, keyed on the keyword."""
    return _alternative(
        instance,
        Zone.GRAVEYARD,
        pays_mana_cost=True,
        cost=Cost((CostComponent(CostKind.DISCARD, amount=Value.of(1), text="discard a card"),)),
    )


@register("Retrace")
def _retrace(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.81a: "You may cast this card from your graveyard by discarding
    a land card in addition to paying its other costs." Its mana cost is paid
    too. Built as a bare graveyard alternative cost, it was free."""
    return _alternative(
        instance,
        Zone.GRAVEYARD,
        pays_mana_cost=True,
        cost=Cost((
            CostComponent(
                CostKind.DISCARD,
                amount=Value.of(1),
                filter=ObjectFilter(types_all=CardType.LAND),
                text="discard a land card",
            ),
        )),
    )


@register("Prowl")
def _prowl(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.76a: castable for the prowl cost only if a creature sharing a
    creature type with it dealt combat damage to a player this turn."""
    return _alternative(
        instance,
        None,
        condition=Condition(
            ConditionKind.COMBAT_DAMAGE_BY_SHARED_CREATURE_TYPE,
            text="a creature sharing a creature type dealt combat damage to a player this turn",
        ),
    )


@register("Freerunning")
def _freerunning(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.173a: castable for the freerunning cost only if an Assassin or
    a commander you control dealt combat damage to a player this turn."""
    return _alternative(
        instance,
        None,
        condition=Condition(
            ConditionKind.OR,
            operands=(
                Condition(
                    ConditionKind.COMBAT_DAMAGE_DEALT_BY,
                    filter=ObjectFilter(types_all=CardType.CREATURE, subtypes_any=("Assassin",)),
                ),
                Condition(
                    ConditionKind.COMBAT_DAMAGE_DEALT_BY,
                    filter=ObjectFilter(types_all=CardType.CREATURE, is_commander=True),
                ),
            ),
            text="an Assassin or your commander dealt combat damage to a player this turn",
        ),
    )


@register("Spectacle")
def _spectacle(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.137a: castable for the spectacle cost only if an opponent lost
    life this turn."""
    return _alternative(
        instance,
        None,
        condition=Condition(
            ConditionKind.EVENT_THIS_TURN,
            players=PlayerFilter(PlayerScope.OPPONENT),
            event_kinds=(int(EventKind.LIFE_LOST),),
            text="an opponent lost life this turn",
        ),
    )


@register("Assist")
def _assist(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.132a: another player may pay some of the generic mana. The engine
    has no way for another player to pay part of a cost, so the keyword is a
    bare marker: the card is cast for its own cost, which is what a game where
    nobody assists does. It was a free alternative cost."""
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            functions_in=HAND,
            text=instance.text or instance.name,
        ),
    )


@register("Morph", "Megamorph", "Disguise")
def _morph(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.37a: morph is two abilities that look nothing alike.

    The first is a static ability functioning from hand: cast this card face
    down as a 2/2 colourless creature with no name, no types and no text, for
    {3}. That is an alternative cost, and the engine already knows what to do
    with one.

    The second is the permission to turn it face up for its morph cost - and
    that is a *special action* (CR 116.2b), not an activated ability. It uses
    no stack, so it cannot be responded to, which is the entire reason anyone
    plays morph creatures. It lives in ``special_actions``, which reads this
    ability off the card to find the cost; the ability is registered here so
    that the cost is attached to something.

    Disguise (702.168a) differs only in that the face-down creature has ward
    {2}; megamorph (702.37b) in that turning it up leaves a +1/+1 counter.
    Both of those live where they take effect rather than here.
    """
    face_down_cost = Cost((CostComponent(CostKind.MANA, mana=ManaCost.parse("{3}")),))
    abilities = [
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            # CR 702.37c, 702.168b: from any zone the card could be cast from
            # - the hand, and the command zone for a commander (CR 903.8).
            alternative_cost=AlternativeCost(
                cost=face_down_cost,
                from_zone=None,
                keyword=instance.name,
                text=f"cast face down as a 2/2 for {{3}} ({instance.name})",
            ),
            functions_in=HAND,
            text=instance.text or instance.name,
        ),
        # The turn-face-up permission. Its cost is what the special action
        # charges; it is deliberately not an ACTIVATED ability, because an
        # activated ability would use the stack.
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            cost=instance.cost or Cost(()),
            functions_in=frozenset({Zone.BATTLEFIELD}),
            text=f"turn face up: {instance.cost or 'its morph cost'}",
        ),
    ]
    # CR 702.168a: a disguised creature is face down *with ward {2}*. That is
    # one of the characteristics the face-down object has, not an ability of
    # the card granting it - the card has no abilities while face down - so
    # it lives with the rest of them in ``cr708_face_down``.
    return tuple(abilities)


@register("Convoke", "Delve", "Improvise")
def _cost_helper(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.51, 702.66, 702.126: alternate ways to pay part of the cost.

    Registered as a keyword the payment step consults rather than as a cost
    reduction, because they change *what may be spent*, not what is owed - the
    spell still has its full mana value, which matters for everything that
    asks.
    """
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            functions_in=frozenset({Zone.HAND, Zone.STACK}),
            text=instance.text or instance.name,
        ),
    )


# ---------------------------------------------------------------------------
# Activated-ability keywords
# ---------------------------------------------------------------------------


@register("Equip")
def _equip(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.6a: attach to a creature you control. Sorcery speed only."""
    # CR 702.6c: "equip [quality] [cost]" may attach only to a creature of
    # that quality. With the quality (or the cost) not read, the ability is
    # reported as not understood rather than equipping anything for free.
    if instance.filter is None and _names_a_quality_beyond(instance, "equip"):
        return (_inert_keyword(instance),)
    # Every equip ability has a cost (CR 702.6a); none read means the line
    # was not read whole - "Equip legendary creature {3}" lost both.
    if instance.cost is None:
        return (_inert_keyword(instance),)
    # CR 702.6c: the quality narrows the target; it is still a creature you
    # control (CR 702.6a), so the quality is one more condition on top.
    target = CREATURES_YOU_CONTROL
    if instance.filter is not None:
        target = replace(CREATURES_YOU_CONTROL, any_of=(instance.filter,))
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(
                Effect(
                    EffectKind.ATTACH,
                    targets=target,
                    is_targeted=True,
                    text="attach to target creature you control",
                ),
            ),
            cost=instance.cost or Cost(()),
            timing=Timing.SORCERY,
            keyword="Equip",
            text=instance.text or "Equip",
        ),
    )


def _discard_this_card(cost: Cost | None) -> Cost:
    """A keyword's cost with "Discard this card" on the end.

    The parser hands over only what is printed after the keyword - the {2} of
    "Cycling {2}" - and the discard lives in the reminder text. Without it the
    card never leaves hand and the ability can be activated again and again.
    It names the source, so payment discards this card rather than whichever
    card the player would rather lose.
    """
    cost = cost or Cost(())
    if any(
        c.kind is CostKind.DISCARD and c.filter is not None and c.filter.source_only
        for c in cost.components
    ):
        return cost
    return cost.with_component(
        CostComponent(
            CostKind.DISCARD,
            filter=SOURCE_ONLY,
            amount=Value.of(1),
            text="discard this card",
        )
    )


@register("Cycling")
def _cycling(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.29a: discard this card to draw a card. Functions from hand."""
    cost = _discard_this_card(instance.cost)
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(Effect(EffectKind.DRAW, players=YOU, amount=Value.of(1)),),
            cost=cost,
            keyword="Cycling",
            functions_in=HAND,
            text=instance.text or "Cycling",
        ),
    )


#: CR 702.122a / 702.171a: "Tap any number of OTHER untapped creatures you
#: control with total power N or greater". Without "other", a crewed Vehicle
#: - a creature by then - could tap itself to pay its own crew cost. Untapped
#: is the cost's own requirement (TAP_OTHER only taps untapped permanents).
_OTHER_CREATURES_YOU_CONTROL = ObjectFilter(
    types_all=CardType.CREATURE,
    controller=ControllerRelation.YOU,
    other_than_source=True,
)


def _tap_total_power(n: int, verb: str) -> Cost:
    return Cost(
        (
            CostComponent(
                CostKind.TAP_OTHER,
                amount=Value.of(max(1, n)),
                filter=_OTHER_CREATURES_YOU_CONTROL,
                total_power=True,
                text=f"tap other untapped creatures you control with total power {n} or greater"
                f" ({verb})",
            ),
        )
    )


@register("Crew")
def _crew(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.122a: tap other creatures with total power N to animate the Vehicle."""
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(
                Effect(
                    EffectKind.ADD_TYPE,
                    types=CardType.CREATURE,
                    duration=int(Duration.END_OF_TURN),
                    text="becomes an artifact creature until end of turn",
                ),
            ),
            cost=_tap_total_power(instance.amount, "crew"),
            keyword="Crew",
            text=instance.text or f"Crew {instance.amount}",
        ),
    )


@register("Saddle")
def _saddle(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.171a: "Tap any number of other untapped creatures you control
    with total power N or greater: This permanent becomes saddled until end of
    turn. Activate only as a sorcery." The saddled designation (702.171b) is
    the engine's; "attacks while saddled" reads ConditionKind.IS_SADDLED.
    """
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(Effect(EffectKind.BECOME_SADDLED, text="becomes saddled until end of turn"),),
            cost=_tap_total_power(instance.amount, "saddle"),
            timing=Timing.SORCERY,
            keyword="Saddle",
            text=instance.text or f"Saddle {instance.amount}",
        ),
    )


@register("Unearth")
def _unearth(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.84a: "[Cost]: Return this card from your graveyard to the
    battlefield. It gains haste. Exile it at the beginning of the next end
    step. If it would leave the battlefield, exile it instead of putting it
    anywhere else. Activate only as a sorcery."

    Four sentences, and the first two alone are a reanimation spell: without
    the other two a Dregscape Zombie stayed for good. "It" is the permanent
    the card became, which a source-only filter finds across that one zone
    change. The card itself is looked for in the graveyard only, so a card
    exiled in response is a new object (CR 400.7) and nothing comes back.
    """
    from ..cr600_spells_and_abilities.cr614_replacement import ReplacementKind

    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(
                Effect(
                    EffectKind.PUT_ONTO_BATTLEFIELD,
                    targets=ObjectFilter(source_only=True, zones=GRAVEYARD),
                    from_zone=Zone.GRAVEYARD,
                    text="return this card from your graveyard to the battlefield",
                ),
                # No duration: the rule says "it gains haste", not "until end
                # of turn". It is gone by then anyway unless the exile is
                # stopped, and then it keeps haste.
                Effect(
                    EffectKind.GRANT_ABILITY,
                    targets=SOURCE_ONLY,
                    keywords=("Haste",),
                    duration=int(Duration.PERMANENT),
                    text="it gains haste",
                ),
                _delayed(
                    TriggerCondition(
                        event_kinds=frozenset({EventKind.END_STEP}),
                        text="at the beginning of the next end step",
                    ),
                    Effect(EffectKind.EXILE, targets=SOURCE_ONLY, text="exile it"),
                    text="exile it at the beginning of the next end step",
                ),
                Effect(
                    EffectKind.REPLACEMENT,
                    targets=SOURCE_ONLY,
                    zone=Zone.EXILE,
                    replacement_kind=int(ReplacementKind.REDIRECT_ZONE_CHANGE),
                    text="if it would leave the battlefield, exile it instead",
                ),
            ),
            cost=instance.cost or Cost(()),
            timing=Timing.SORCERY,
            keyword="Unearth",
            functions_in=GRAVEYARD,
            text=instance.text or "Unearth",
        ),
    )


# ---------------------------------------------------------------------------
# Spell-cast triggers
# ---------------------------------------------------------------------------


@register("Prowess")
def _prowess(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.108a: +1/+1 until end of turn whenever you cast a noncreature spell."""
    noncreature = ObjectFilter(
        types_none=CardType.CREATURE, zones=frozenset({Zone.STACK})
    )
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.CAST_SPELL}),
                subject=noncreature,
                players=YOU,
                functions_in=BATTLEFIELD,
                text="whenever you cast a noncreature spell",
            ),
            Effect(
                EffectKind.MODIFY_PT,
                amount=Value.of(1),
                amount2=Value.of(1),
                duration=int(Duration.END_OF_TURN),
            ),
            text=instance.text or "Prowess",
        ),
    )


@register("Extort")
def _extort(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.101a: whenever you cast a spell, you may pay {W/B} to drain."""
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.CAST_SPELL}),
                players=YOU,
                functions_in=BATTLEFIELD,
                text="whenever you cast a spell",
            ),
            Effect(
                EffectKind.OPTIONAL,
                children=(
                    Effect(
                        EffectKind.LOSE_LIFE,
                        players=EACH_OPPONENT,
                        amount=Value.of(1),
                    ),
                    Effect(EffectKind.GAIN_LIFE, players=YOU, amount=Value.of(1)),
                ),
            ),
            text=instance.text or "Extort",
        ),
    )


@register("Evolve")
def _evolve(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.100a: a bigger creature entering puts a +1/+1 counter on this."""
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.ENTERS_BATTLEFIELD}),
                subject=CREATURES_YOU_CONTROL,
                functions_in=BATTLEFIELD,
                text="whenever a creature you control enters",
            ),
            Effect(
                EffectKind.ADD_COUNTERS, counter_type="+1/+1", amount=Value.of(1)
            ),
            text=instance.text or "Evolve",
        ),
    )


# ---------------------------------------------------------------------------
# Protection, ward, and landwalk (CR 702.14, 702.16, 702.21)
# ---------------------------------------------------------------------------


@register("Protection", "Hexproof from")
def _protection(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.16a: "protection from [quality]", and the quality is load-bearing.

    CR 702.16b-e is the DEBT rule: it can't be Damaged, Enchanted or Equipped,
    Blocked, or Targeted by anything with the stated quality. All four consult
    ``quality``; a blanket ban would stop a white spell with protection from
    red.
    """
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            quality=instance.filter,
            text=instance.text or instance.name,
        ),
    )


@register("Ward")
def _ward(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.21a: ward is a *triggered* ability, not a targeting ban.

    "Whenever this permanent becomes the target of a spell or ability an
    opponent controls, counter that spell or ability unless that player pays
    [cost]." Modelling it as a targeting restriction would wrongly stop the
    spell being cast at all, rather than taxing it - and would make an unpaid
    ward uncounterable.

    Three references carry the rule, and each is read off the event the
    ability triggered on rather than guessed: "an opponent controls" is a
    constraint on the event's source, "that spell or ability" is that source
    (``ObjectFilter.trigger_source``), and "that player" is its controller
    (``PlayerScope.TRIGGER_SOURCE_CONTROLLER``) - not ward's controller, who
    is the one player who never pays.

    The cost is paid by a player with no activation behind it, so it has to be
    one ``can_pay_cost`` can charge. Any other ("Ward - Collect evidence 4",
    "Ward - Waterbend {4}") is left UNPARSED rather than built: a ward nobody
    could pay counters everything, and one that is never charged counters
    nothing.
    """
    from ..cr600_spells_and_abilities.cr601_casting import PLAYER_PAYABLE_KINDS

    cost = instance.cost
    payable = (
        cost is not None
        and bool(cost.components)
        and not cost.choices
        and all(c.kind in PLAYER_PAYABLE_KINDS for c in cost.components)
    )
    trigger = TriggerCondition(
        event_kinds=frozenset({EventKind.TARGETED}),
        subject=ObjectFilter(source_only=True),
        source=ObjectFilter(
            zones=frozenset({Zone.STACK}), controller=ControllerRelation.OPPONENT
        ),
        functions_in=BATTLEFIELD,
        text="whenever this becomes the target of a spell or ability an opponent controls",
    )
    if not payable:
        return (
            Ability.triggered(
                trigger,
                Effect(EffectKind.UNPARSED, text=instance.text or "Ward"),
                text=instance.text or "Ward",
            ),
        )
    counter = Effect(
        EffectKind.COUNTER_SPELL,
        targets=ObjectFilter(trigger_source=True, zones=frozenset({Zone.STACK})),
        text="counter that spell or ability",
    )
    return (
        Ability.triggered(
            trigger,
            Effect(
                EffectKind.UNLESS_PAYS,
                players=PlayerFilter(PlayerScope.TRIGGER_SOURCE_CONTROLLER),
                pay_cost=cost,
                children=(counter,),
                text="unless that player pays the ward cost",
            ),
            text=instance.text or "Ward",
        ),
    )


#: CR 702.14: landwalk, one per basic land type plus the general forms. Each is
#: "can't be blocked as long as defending player controls a [type]", which is a
#: property of the *defender's* board rather than of any blocker.
_LANDWALK_TYPES = {
    "plainswalk": "Plains",
    "islandwalk": "Island",
    "swampwalk": "Swamp",
    "mountainwalk": "Mountain",
    "forestwalk": "Forest",
    "desertwalk": "Desert",
}


@register(
    "Landwalk", "Plainswalk", "Islandwalk", "Swampwalk", "Mountainwalk",
    "Forestwalk", "Desertwalk", "Legendary landwalk", "Nonbasic landwalk",
)
def _landwalk(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.14c."""
    from ..kernel.enums import Supertype

    key = instance.key
    if instance.filter is not None:
        quality = instance.filter
    elif key in _LANDWALK_TYPES:
        quality = ObjectFilter(
            types_all=CardType.LAND, subtypes_any=(_LANDWALK_TYPES[key],)
        )
    elif key == "legendary landwalk":
        quality = ObjectFilter(
            types_all=CardType.LAND, supertypes_all=Supertype.LEGENDARY
        )
    elif key == "nonbasic landwalk":
        quality = ObjectFilter(
            types_all=CardType.LAND, supertypes_none=Supertype.BASIC
        )
    else:
        quality = ObjectFilter(types_all=CardType.LAND)

    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            quality=quality,
            text=instance.text or instance.name,
        ),
    )


# ---------------------------------------------------------------------------
# Poison and -1/-1 damage (CR 702.80, 702.90, 702.164)
# ---------------------------------------------------------------------------


@register("Infect", "Wither")
def _infect(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.90a / 702.80a: damage as -1/-1 counters, and to players as poison.

    Both are static abilities the damage routine consults, because the change
    happens as the damage is dealt rather than afterwards - it is still damage,
    and everything watching for damage still sees it.
    """
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


@register("Toxic")
def _toxic(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.164a: toxic is a static ability. "Toxic N" is read by the
    damage routine (CR 702.164c, 120.3g): the player this creature deals
    combat damage to gets poison counters equal to its total toxic value.

    Built as a trigger poisoning each opponent, it hit players the creature
    never touched, and only after a trip through the stack.
    """
    return (
        Ability(
            AbilityKind.STATIC,
            keyword="Toxic",
            # CR 702.164b: this instance's N, summed across instances.
            quality=Value.of(max(1, instance.amount)),
            text=instance.text or f"{instance.name} {instance.amount}",
        ),
    )


@register("Poisonous")
def _poisonous(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.70a: "Whenever this creature deals combat damage to a player,
    that player gets N poison counters." That player is the one damaged."""
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.COMBAT_DAMAGE_DEALT}),
                source=ObjectFilter(source_only=True),
                players=PlayerFilter(PlayerScope.EACH_PLAYER),
                functions_in=BATTLEFIELD,
                text="whenever this deals combat damage to a player",
            ),
            Effect(
                EffectKind.ADD_POISON,
                players=PlayerFilter(PlayerScope.TRIGGER_PLAYER),
                amount=Value.of(max(1, instance.amount)),
            ),
            text=instance.text or f"{instance.name} {instance.amount}",
        ),
    )


@register("Phasing")
def _phasing(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.26: phases out and back during its controller's untap steps."""
    return (
        Ability(AbilityKind.STATIC, keyword="Phasing", text=instance.text or "Phasing"),
    )


# ---------------------------------------------------------------------------
# The cycling family (CR 702.29)
# ---------------------------------------------------------------------------

_CYCLING_SEARCH = {
    "plainscycling": "Plains",
    "islandcycling": "Island",
    "swampcycling": "Swamp",
    "mountaincycling": "Mountain",
    "forestcycling": "Forest",
    "slivercycling": "Sliver",
    "wizardcycling": "Wizard",
}


@register(
    "Basic landcycling", "Landcycling", "Typecycling", "Plainscycling",
    "Islandcycling", "Swampcycling", "Mountaincycling", "Forestcycling",
    "Slivercycling", "Wizardcycling",
)
def _typecycling(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.29e: discard this card to search for a card of the named type.

    A variant of Cycling that fetches instead of drawing, so it shares the
    discard-as-cost shape and differs only in the effect.
    """
    from ..kernel.enums import Supertype

    # CR 702.29e: "a [type] card" - one card. A filter with no count
    # means every matching card, which is what the ability claimed to find.
    one = Value.of(1)
    key = instance.key
    if key in _CYCLING_SEARCH:
        wanted = ObjectFilter(
            subtypes_any=(_CYCLING_SEARCH[key],),
            zones=frozenset({Zone.LIBRARY}),
            count=one,
        )
    elif key == "basic landcycling":
        wanted = ObjectFilter(
            types_all=CardType.LAND,
            supertypes_all=Supertype.BASIC,
            zones=frozenset({Zone.LIBRARY}),
            count=one,
        )
    else:
        wanted = ObjectFilter(
            types_all=CardType.LAND, zones=frozenset({Zone.LIBRARY}), count=one
        )

    cost = _discard_this_card(instance.cost)
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(
                Effect(
                    EffectKind.SEARCH_LIBRARY,
                    targets=wanted,
                    amount=Value.of(1),
                    players=YOU,
                    text="search your library for a card",
                ),
            ),
            cost=cost,
            keyword=instance.name,
            functions_in=HAND,
            text=instance.text or instance.name,
        ),
    )


# ---------------------------------------------------------------------------
# Remaining combat triggers
# ---------------------------------------------------------------------------


#: Combat keywords the engine does not implement yet, with what each really
#: does. They were once built by one shared helper as "put a +1/+1 counter on
#: this when it attacks" or "+N/+N when it attacks or blocks" - a card that
#: looked understood while doing something its keyword does not say (myriad
#: makes token copies, undaunted reduces a cost, flanking shrinks blockers).
#: Each is inert until it has a builder of its own.
UNIMPLEMENTED_COMBAT_KEYWORDS = {
    "myriad": "CR 702.116a: token copies attacking each other opponent",
    "double team": "a digital keyword: conjure a copy into hand when it attacks",
    "teamwork": "CR 702.194a: tap creatures as an additional cost for a bonus",
    "intensity": "a digital intensity counter mechanic",
}


@register("Myriad", "Double team", "Teamwork", "Intensity")
def _unimplemented_combat(instance: KeywordInstance) -> tuple[Ability, ...]:
    """A dummy: see ``UNIMPLEMENTED_COMBAT_KEYWORDS`` and ``KEYWORD_DUMMIES``."""
    return (_inert_keyword(instance),)


# ---------------------------------------------------------------------------
# Remaining cast/ETB triggers
# ---------------------------------------------------------------------------


@register("Cascade", "Storm", "Gravestorm", "Ripple")
def _cast_copy_trigger(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.85 / 702.40: triggers on this spell being cast, from the stack."""
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.CAST_SPELL}),
                subject=ObjectFilter(source_only=True, zones=frozenset({Zone.STACK})),
                functions_in=frozenset({Zone.STACK}),
                text=f"when you cast this spell ({instance.name})",
            ),
            Effect(
                EffectKind.COPY_SPELL,
                targets=ObjectFilter(source_only=True, zones=frozenset({Zone.STACK})),
                amount=Value.of(max(1, instance.amount)),
                text=instance.text or instance.name,
            )
            if instance.key in ("storm", "gravestorm")
            else Effect(EffectKind.UNPARSED, text=instance.name),
            text=instance.text or instance.name,
        ),
    )


@register("Soulbond", "Soulshift", "Champion", "Tribute", "Unleash",
          "Riot", "Demonstrate", "Ravenous", "Backup", "For Mirrodin!", "Hideaway",
          "Ingest", "Awaken", "Devour", "Fabricate", "Sunburst",
          )
def _etb_trigger(instance: KeywordInstance) -> tuple[Ability, ...]:
    """Keywords that trigger, or modify how the permanent enters.

    Grouped by shape: all of them fire on this permanent entering the
    battlefield, and differ only in what they then do.
    """
    amount = Value.of(max(1, instance.amount))
    if instance.key in ("devour", "fabricate", "sunburst", "backup"):
        return (
            Ability.static(
                Effect(
                    EffectKind.ADD_COUNTERS, counter_type="+1/+1", amount=amount
                ),
                text=instance.text or instance.name,
            ),
        )
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.ENTERS_BATTLEFIELD}),
                subject=ObjectFilter(source_only=True),
                functions_in=BATTLEFIELD,
                text=f"when this enters ({instance.name})",
            ),
            Effect(EffectKind.UNPARSED, text=instance.name),
            text=instance.text or instance.name,
        ),
    )


@register("Echo", "Cumulative upkeep", "Suspend")
def _upkeep_keyword(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.30 / 702.24: upkeep-triggered costs and counters."""
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.UPKEEP}),
                players=YOU,
                functions_in=BATTLEFIELD,
                text="at the beginning of your upkeep",
            ),
            Effect(EffectKind.UNPARSED, text=instance.name),
            text=instance.text or instance.name,
        ),
    )


# ---------------------------------------------------------------------------
# Remaining alternative and additional costs
# ---------------------------------------------------------------------------


@register("Emerge")
def _emerge(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.119a: "You may cast this spell by paying [cost] and sacrificing
    a creature rather than paying its mana cost", reduced by the sacrificed
    creature's mana value (the engine's ``emerge_discount``). Built without
    the sacrifice, it was a plain cheaper cost."""
    sacrifice = CostComponent(
        CostKind.SACRIFICE,
        amount=Value.of(1),
        filter=ObjectFilter(types_all=CardType.CREATURE, controller=ControllerRelation.YOU),
        text="sacrifice a creature",
    )
    return _alternative(instance, None, cost=(instance.cost or Cost(())).with_component(sacrifice))


@register("Overload", "Foretell", "Bestow", "Miracle",
          "Warp", "Impending", "Offering", "Cleave", "Gift", "Disturb",
          "Embalm", "Eternalize", "Mutate")
def _more_alternatives(instance: KeywordInstance) -> tuple[Ability, ...]:
    zone = Zone.GRAVEYARD if instance.key in ("disturb", "embalm", "eternalize") else None
    if instance.key == "warp":
        # CR 702.185a: "cast this card from your hand". No zone means hand or
        # command zone (CR 903.8), which would let a warp commander warp.
        zone = Zone.HAND
    return _alternative(instance, zone)


@register("Prototype")
def _prototype(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.160a: the permission to cast this card prototyped.

    Not an alternative cost. Casting prototyped chooses the card's other set
    of characteristics (CR 718.3), whose mana cost is then the spell's mana
    cost - so "without paying its mana cost" and cost reductions apply to it
    as they would to any other. The choice is offered as a face to cast
    (``castable_face_indices``), and the prototype mana cost, power and
    toughness are read from the card itself (``prototype_face``); the cost is
    kept here only so the keyword says what it costs.
    """
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            cost=instance.cost or Cost(()),
            functions_in=HAND,
            text=instance.text or instance.name,
        ),
    )


@register("Entwine", "Escalate", "Replicate", "Splice",
          "Spree", "Tiered", "Buyback")
def _more_additionals(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 118.8: optional additional costs that change what the spell does."""
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            additional_cost=AdditionalCost(
                cost=instance.cost or Cost(()),
                optional=True,
                keyword=instance.name,
                text=instance.text or instance.name,
            ),
            functions_in=frozenset({Zone.HAND, Zone.STACK}),
            text=instance.text or instance.name,
        ),
    )


def _if_paid_enters(instance: KeywordInstance, *effects: Effect) -> Ability:
    """"When this enters, if its [keyword] cost was paid, ..." - the linked
    trigger of an optional additional cost (CR 607), keyed on this keyword's
    own payment so another cost's payment cannot pay for it."""
    return Ability.triggered(
        TriggerCondition(
            event_kinds=frozenset({EventKind.ENTERS_BATTLEFIELD}),
            subject=ObjectFilter(source_only=True),
            intervening_if=Condition(ConditionKind.WAS_KICKED, keyword=instance.key),
            text=f"when this enters, if its {instance.key} cost was paid",
        ),
        *effects,
        text=f"{instance.name} (enters)",
    )


def _token_copy_of_this(power: int = 0, toughness: int = 0, text: str = "") -> Effect:
    """A token that's a copy of this permanent; a nonzero power/toughness is
    the copy's stated exception (CR 707.9b)."""
    return Effect(
        EffectKind.CREATE_TOKEN,
        players=YOU,
        token=TokenSpec(
            copy_of=ObjectFilter(source_only=True),
            power=Value.of(power),
            toughness=Value.of(toughness),
        ),
        text=text or "create a token that's a copy of it",
    )


@register("Squad")
def _squad(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.157a: an optional additional cost payable any number of times,
    and "When this creature enters, if its squad cost was paid, create a
    token that's a copy of it for each time its squad cost was paid."
    """
    (cost,) = _more_additionals(instance)
    return (
        cost,
        _if_paid_enters(
            instance,
            Effect(
                EffectKind.REPEAT_PER_PAYMENT,
                keywords=("squad",),
                children=(_token_copy_of_this(),),
                text="for each time its squad cost was paid",
            ),
        ),
    )


@register("Offspring")
def _offspring(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.175a: an optional additional cost, and "When this permanent
    enters, if its offspring cost was paid, create a token that's a copy of
    it, except it's 1/1."
    """
    (cost,) = _more_additionals(instance)
    return (
        cost,
        _if_paid_enters(
            instance,
            _token_copy_of_this(1, 1, "create a 1/1 token that's a copy of it"),
        ),
    )


def _optional_cost(instance: KeywordInstance, cost: Cost) -> Ability:
    """An optional additional cost the keyword states itself (CR 118.8b)."""
    return Ability(
        AbilityKind.STATIC,
        keyword=instance.name,
        additional_cost=AdditionalCost(
            cost=cost, optional=True, keyword=instance.name, text=instance.text or instance.name
        ),
        functions_in=frozenset({Zone.HAND, Zone.STACK}),
        text=instance.text or instance.name,
    )


@register("Bargain")
def _bargain(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.166a: "As an additional cost to cast this spell, you may
    sacrifice an artifact, enchantment, or token." Two choices, because no one
    filter says "or token"; "if it was bargained" reads the payment
    (702.166b)."""
    yours = ControllerRelation.YOU
    sacrifice = lambda spec, text: CostComponent(  # noqa: E731
        CostKind.SACRIFICE, amount=Value.of(1), filter=spec, text=text
    )
    return (
        _optional_cost(
            instance,
            Cost(
                choices=(
                    Cost((sacrifice(
                        ObjectFilter(types_any=CardType.ARTIFACT | CardType.ENCHANTMENT, controller=yours),
                        "sacrifice an artifact or enchantment",
                    ),)),
                    Cost((sacrifice(
                        ObjectFilter(is_token=True, controller=yours), "sacrifice a token"
                    ),)),
                )
            ),
        ),
    )


@register("Teamwork")
def _teamwork(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.194a: "As an additional cost to cast this spell, you may tap any
    number of creatures you control with total power N or more." "If this
    spell was cast using teamwork" reads the payment (702.194b)."""
    return (
        _optional_cost(
            instance,
            Cost(
                (
                    CostComponent(
                        CostKind.TAP_OTHER,
                        amount=Value.of(max(1, instance.amount)),
                        filter=ObjectFilter(types_all=CardType.CREATURE, controller=ControllerRelation.YOU),
                        total_power=True,
                        text=f"tap any number of creatures you control with total power {instance.amount} or more",
                    ),
                )
            ),
        ),
    )


@register("Conspire")
def _conspire(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.78a: "As an additional cost to cast this spell, you may tap two
    untapped creatures you control that each share a color with it" and
    "When you cast this spell, if its conspire cost was paid, copy it" - the
    copy trigger is the engine's, keyed on the payment."""
    return (
        _optional_cost(
            instance,
            Cost(
                (
                    CostComponent(
                        CostKind.TAP_OTHER,
                        amount=Value.of(2),
                        filter=ObjectFilter(
                            types_all=CardType.CREATURE,
                            controller=ControllerRelation.YOU,
                            shares_color_with_source=True,
                        ),
                        text="tap two untapped creatures you control that each share a color with it",
                    ),
                )
            ),
        ),
    )


@register("Affinity")
def _affinity(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.41: this spell costs {1} less for each matching permanent."""
    # CR 702.41a: "affinity for [text]" counts what the text names. Without
    # the quality read, counting artifacts would be a wrong reading of every
    # "affinity for Slivers"; it is reported as not understood instead.
    if instance.filter is None and _names_a_quality_beyond(instance, "affinity for artifacts"):
        return (_inert_keyword(instance),)
    return (
        Ability.static(
            Effect(
                EffectKind.MODIFY_COST,
                targets=ObjectFilter(source_only=True, zones=frozenset({Zone.STACK})),
                # Negative, because the engine's convention is
                # negative-is-cheaper and Affinity makes a spell *cheaper*.
                # A bare COUNT is positive, which read as a cost increase.
                amount=Value(
                    ValueKind.PRODUCT,
                    constant=-1,
                    operands=(
                        Value(
                            ValueKind.COUNT,
                            filter=instance.filter
                            or ObjectFilter(
                                types_all=CardType.ARTIFACT,
                                controller=ControllerRelation.YOU,
                            ),
                        ),
                    ),
                ),
                text=instance.text or instance.name,
            ),
            text=instance.text or instance.name,
        ),
    )


@register("Undaunted")
def _undaunted(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.125a: "This spell costs {1} less to cast for each opponent you
    have."

    The Affinity shape with players counted instead of permanents. Players
    who have left the game are not counted (702.125b), which the count asks
    as it is evaluated; each instance is its own reduction (702.125c).
    """
    return (
        Ability.static(
            Effect(
                EffectKind.MODIFY_COST,
                targets=ObjectFilter(source_only=True, zones=frozenset({Zone.STACK})),
                # Negative is cheaper (see Affinity).
                amount=Value(
                    ValueKind.PRODUCT,
                    constant=-1,
                    operands=(Value(ValueKind.PLAYER_COUNT, players=EACH_OPPONENT),),
                ),
                text=instance.text or instance.name,
            ),
            text=instance.text or instance.name,
        ),
    )


# ---------------------------------------------------------------------------
# Remaining activated abilities
# ---------------------------------------------------------------------------


@register("Fortify", "Reconfigure")
def _fortify(instance: KeywordInstance) -> tuple[Ability, ...]:
    """The Equip pattern, applied to lands and to Equipment Creatures."""
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(
                Effect(
                    EffectKind.ATTACH,
                    targets=ObjectFilter(
                        types_all=CardType.LAND
                        if instance.key == "fortify"
                        else CardType.CREATURE,
                        controller=ControllerRelation.YOU,
                    ),
                    is_targeted=True,
                ),
            ),
            cost=instance.cost or Cost(()),
            timing=Timing.SORCERY,
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


@register("Start your engines!")
def _start_your_engines(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.179a: a static ability, applied as a state-based action.

    "If a player controls a permanent with start your engines! and that player
    has no speed, their speed becomes 1. This is a state-based action."

    So there is nothing for the ability itself to do: it is a marker the
    state-based action looks for, and CR 704.5aa in ``cr704_sba`` is what
    actually starts the engine. Modelling it as an enters-the-battlefield
    trigger instead put it on the stack, where it could be responded to and
    countered, and left a permanent that arrived any other way - reanimated,
    blinked, a token copy, a change of control - never starting at all.
    """
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


@register("∞")
def _infinity(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.186b: "∞ - [Ability]" means "as long as this permanent is
    harnessed, it has [Ability]".

    The wrapped ability keeps its own shape and gains the condition as its
    static condition: a static one applies only while it holds, and a
    triggered one cannot trigger while it does not (``cr603_triggers``). An
    ∞ static effect with no ability around it - the parser's effects alone -
    becomes a static ability under the same condition.
    """
    from dataclasses import replace as _replace

    harnessed = Condition(kind=ConditionKind.IS_HARNESSED, text="this is harnessed")
    wrapped = instance.abilities or (
        (Ability(AbilityKind.STATIC, effects=instance.effects),) if instance.effects else ()
    )
    return tuple(
        _replace(
            ability,
            static_condition=harnessed,
            keyword=instance.name,
            text=instance.text or ability.text or instance.name,
        )
        for ability in wrapped
    )


@register("Visit")
def _visit(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.159a: "Visit - [effect]" is a triggered ability of an
    Attraction: whenever its controller rolls to visit their Attractions and
    the result is lit up on it, [effect].

    CR 701.52a states the same thing from the roll's side - each Attraction
    with that number lit up "has been visited" and its visit ability
    triggers - and ``cr717_attractions`` emits one visit per Attraction it
    lit, so the trigger is this Attraction being visited. Only the roller's
    own Attractions are ever visited, which is the "you" of CR 702.159a.
    The effect after the dash is ordinary card text, supplied by the parser.
    CR 702.159b's prize is part of the same ability, but claiming it is not
    modelled, so a visit that says to claim the prize does not parse.
    """
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.ATTRACTION_VISITED}),
                subject=SOURCE_ONLY,
                functions_in=BATTLEFIELD,
                text="whenever you roll to visit your Attractions, if the "
                "result is lit up on this Attraction",
            ),
            *_body(instance),
            text=instance.text or instance.name,
        ),
    )


@register("Storied")
def _storied(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.195a: a static ability the engine reads by name - see
    ``cr704_sba._grant_enduring_stories``, which gives the designation."""
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


@register("Station")
def _station(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 721: "Tap another untapped creature you control: Put charge counters
    equal to that creature's power on this Spacecraft. Station only as a
    sorcery."

    Three things this shares with no other keyword, and all three were wrong
    when it was lumped in with the generic counter-adders:

    * the cost taps *another* creature, not this permanent, so the Spacecraft
      itself may be summoning sick and it still works;
    * the creature tapped may itself be summoning sick, because CR 302.6
      restricts only the {T} symbol in a permanent's own cost;
    * the number of counters is that creature's power, not one.
    """
    from ..cr100_game_concepts.cr118_costs import Cost, CostComponent, CostKind
    from ..cr500_turn_structure.restrictions import Act
    from ..cr600_spells_and_abilities.effects import Effect, EffectKind
    from ..kernel.enums import CardType
    from ..kernel.query import ControllerRelation, ObjectFilter, Value, ValueKind

    creature = ObjectFilter(
        types_all=CardType.CREATURE,
        controller=ControllerRelation.YOU,
        other_than_source=True,
        tapped=False,
    )
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(
                Effect(
                    EffectKind.ADD_COUNTERS,
                    counter_type="charge",
                    # Or its toughness, or more, where something says so (CR 702.184c).
                    amount=Value(kind=ValueKind.COST_PAID_POWER, operands=(Value.of(int(Act.STATION)),)),
                ),
            ),
            cost=Cost(
                (
                    CostComponent(
                        CostKind.TAP_OTHER,
                        filter=creature,
                        amount=Value.of(1),
                        text="tap another untapped creature you control",
                    ),
                )
            ),
            timing=Timing.SORCERY,
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


@register("Outlast")
def _outlast(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.107a: "[Cost], {T}: Put a +1/+1 counter on this creature.
    Activate only as a sorcery." Built without the {T}, it could be
    activated any number of times a turn, and by a creature still sick."""
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(
                Effect(
                    EffectKind.ADD_COUNTERS,
                    counter_type="+1/+1",
                    amount=Value.of(1),
                    text="put a +1/+1 counter on this creature",
                ),
            ),
            cost=(instance.cost or Cost(())).plus(Cost.tap()),
            timing=Timing.SORCERY,
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


@register("Level Up", "Boast", "Exhaust",
          "Harmonize", "Job select", "Specialize")
def _counter_activated(instance: KeywordInstance) -> tuple[Ability, ...]:
    """Activated keywords whose effect is putting counters on this permanent."""
    counter = "level" if instance.key == "level up" else "+1/+1"
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(
                Effect(
                    EffectKind.ADD_COUNTERS,
                    counter_type=counter,
                    amount=Value.of(max(1, instance.amount)),
                ),
            ),
            cost=instance.cost or Cost(()),
            timing=Timing.SORCERY,
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


@register("Craft")
def _craft(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.167a: "[Cost], Exile this permanent, Exile [materials] from
    among permanents you control and/or cards in your graveyard: Return this
    card to the battlefield transformed under its owner's control. Activate
    only as a sorcery."

    The cards exiled as materials are recorded as what paid the cost, which
    is what "the exiled cards used to craft it" reads (CR 702.167c). With
    the materials or the cost not read, the ability is reported as not
    understood.
    """
    if instance.filter is None or instance.cost is None:
        return (_inert_keyword(instance),)
    cost = instance.cost.with_component(
        CostComponent(
            CostKind.EXILE_MATERIALS,
            filter=instance.filter,
            amount=Value.of(max(1, instance.amount)),
            text="exile the materials",
        )
    ).with_component(
        CostComponent(
            CostKind.EXILE_FROM_BATTLEFIELD,
            filter=ObjectFilter(source_only=True),
            amount=Value.of(1),
            text="exile this permanent",
        )
    )
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(
                Effect(
                    EffectKind.PUT_ONTO_BATTLEFIELD,
                    targets=ObjectFilter(source_only=True, zones=frozenset({Zone.EXILE})),
                    keywords=("transformed",),
                    under_owners_control=True,
                    text="return this card to the battlefield transformed",
                ),
            ),
            cost=cost,
            timing=Timing.SORCERY,
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


@register("Transfigure", "Scavenge", "Reinforce", "Channel", "Forecast", "Aura Swap")
def _zone_activated(instance: KeywordInstance) -> tuple[Ability, ...]:
    """Activated keywords that function from hand or graveyard (CR 113.6)."""
    zone = (
        Zone.GRAVEYARD
        if instance.key in ("scavenge", "unearth")
        else Zone.HAND
    )
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(Effect(EffectKind.UNPARSED, text=instance.name),),
            cost=instance.cost or Cost(()),
            keyword=instance.name,
            functions_in=frozenset({zone}),
            text=instance.text or instance.name,
        ),
    )


# ---------------------------------------------------------------------------
# Remaining statics and state
# ---------------------------------------------------------------------------


@register("Living metal", "Living weapon", "Umbra armor", "Compleated", "Solved",
          "Max speed", "Epic", "Daybound", "Nightbound",
          "Ascend", "Companion", "Double agenda",
          "Hidden agenda", "Absorb", "Cipher", "Fuse", "Recover", "Rebound",
          "Haunt", "Read Ahead", "More Than Meets the Eye", "Augment", "Dredge",
)
def _remaining_statics(instance: KeywordInstance) -> tuple[Ability, ...]:
    """Keywords whose behaviour is a static the engine reads by name.

    Registered so a card carrying them is not treated as unreadable. The
    behaviour beyond "the object has this keyword" is not modelled for all of
    them yet, which the coverage report reflects.
    """
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


# ---------------------------------------------------------------------------
# Keywords whose behaviour is a shape the engine already executes
#
# Everything below replaces a catch-all bucket. Each one is the CR's own
# wording turned into effects, and the docstring quotes the rule it came from
# so a wrong expansion is visible without opening the rulebook.
# ---------------------------------------------------------------------------


SOURCE_ONLY = ObjectFilter(source_only=True)
#: CR 603.6c: the events a leaves-the-battlefield trigger watches.
LEAVE_BATTLEFIELD_TRIGGER = LEAVE_BATTLEFIELD_KINDS


def _body(instance: KeywordInstance) -> tuple[Effect, ...]:
    """The effects a keyword wraps, or a loud placeholder if there are none.

    Channel, forecast and "max speed" are grammar, not behaviour: "[Cost],
    Discard this card: [effect]" is a shape, and the effect inside it is
    ordinary card text. The shape belongs here and the body belongs to the
    parser, so a builder called without one reports the gap rather than
    guessing at it.
    """
    if instance.effects:
        return instance.effects
    return (Effect(EffectKind.UNPARSED, text=instance.text or instance.name),)


def _amount(instance: KeywordInstance, default: int = 1) -> Value:
    """The keyword's numeric parameter - "absorb 2", "soulshift 4"."""
    return Value.of(instance.amount if instance.amount else default)

CREATURES_YOU_CONTROL = ObjectFilter(
    types_all=CardType.CREATURE, controller=ControllerRelation.YOU
)


def _delayed(trigger: TriggerCondition, *effects: Effect, text: str = "") -> Effect:
    return Effect(
        EffectKind.DELAYED_TRIGGER,
        trigger=trigger,
        children=effects,
        text=text,
    )


def _at_next_upkeep(text: str = "at the beginning of your next upkeep") -> TriggerCondition:
    return TriggerCondition(
        event_kinds=frozenset({EventKind.UPKEEP}),
        players=PlayerFilter(PlayerScope.YOU),
        text=text,
    )


# -- damage prevention -------------------------------------------------------


@register("Absorb")
def _absorb(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.64a: "If a source would deal damage to this creature, prevent N
    of that damage."

    A prevention shield that never runs out - it applies to every source
    separately and resets nothing, which is why absorb 1 blanks an army of
    1/1s rather than one of them.
    """
    return (
        Ability.static(
            Effect(
                EffectKind.PREVENT_DAMAGE,
                targets=SOURCE_ONLY,
                amount=_amount(instance),
                duration=Duration.PERMANENT,
                text=f"prevent {instance.amount} damage from each source",
            ),
            text=instance.text or instance.name,
        ),
    )


@register("Umbra armor")
def _umbra_armor(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.89a (totem armor): "If enchanted permanent would be destroyed,
    instead remove all damage from it and destroy this Aura."

    A replacement effect on the *enchanted* permanent, not on the Aura, which
    is why totem armor saves a creature from a wrath and dies doing it.
    """
    return (
        Ability.static(
            Effect(
                EffectKind.REPLACEMENT,
                targets=ObjectFilter(attached_to=SOURCE_ONLY),
                children=(
                    Effect(
                        EffectKind.DESTROY,
                        targets=SOURCE_ONLY,
                        text="destroy this Aura instead",
                    ),
                ),
                duration=Duration.WHILE_SOURCE_PERSISTS,
                text="totem armor",
            ),
            text=instance.text or instance.name,
        ),
    )


# -- enters-the-battlefield triggers ----------------------------------------


@register("Living weapon")
def _living_weapon(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.92a: "When this Equipment enters, create a 0/0 black Phyrexian
    Germ creature token, then attach this to it."

    The Germ is 0/0 and survives only because the Equipment is attached: take
    the Equipment away and a state-based action kills it.
    """
    germ = TokenSpec(
        types=CardType.CREATURE,
        subtypes=("Phyrexian", "Germ"),
        colors=Color.BLACK,
        power=Value.of(0),
        toughness=Value.of(0),
    )
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.ENTERS_BATTLEFIELD}),
                subject=SOURCE_ONLY,
                text="when this Equipment enters",
            ),
            Effect(EffectKind.CREATE_TOKEN, token=germ, players=YOU),
            Effect(
                EffectKind.ATTACH,
                targets=SOURCE_ONLY,
                text="attach this to it",
            ),
            text=instance.text or instance.name,
        ),
    )


@register("For Mirrodin!")
def _for_mirrodin(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.163a: "When this Equipment enters, create a 2/2 red Rebel
    creature token, then attach this to it."
    """
    rebel = TokenSpec(
        name="Rebel",
        types=CardType.CREATURE,
        subtypes=("Rebel",),
        colors=Color.RED,
        power=Value.of(2),
        toughness=Value.of(2),
    )
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.ENTERS_BATTLEFIELD}),
                subject=SOURCE_ONLY,
                text="when this Equipment enters",
            ),
            Effect(EffectKind.CREATE_TOKEN, token=rebel, players=YOU),
            Effect(EffectKind.ATTACH, targets=SOURCE_ONLY, text="attach this to it"),
            text=instance.text or instance.name,
        ),
    )


@register("Exploit")
def _exploit(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.110a: "When this creature enters, you may sacrifice a creature."

    The sacrifice is optional and is its own trigger; whatever the card does
    *because* it exploited is a separate "when this exploits a creature"
    trigger printed on the card, for the event ``keywords`` "exploit" asks
    of the sacrifice (EXPLOITED, CR 702.110b).
    """
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.ENTERS_BATTLEFIELD}),
                subject=SOURCE_ONLY,
                text="when this creature enters",
            ),
            Effect(
                EffectKind.OPTIONAL,
                children=(
                    Effect(
                        EffectKind.SACRIFICE,
                        players=YOU,
                        targets=replace(CREATURES_YOU_CONTROL, count=Value.of(1)),
                        keywords=("exploit",),
                        text="sacrifice a creature",
                    ),
                ),
                text="you may sacrifice a creature",
            ),
            text=instance.text or instance.name,
        ),
    )


@register("Champion")
def _champion(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.72a: "When this permanent enters, sacrifice it unless you exile
    another [quality] you control. When this permanent leaves the battlefield,
    that card returns to the battlefield."

    Two linked abilities (CR 607), which is why blinking the championing
    creature returns the exiled one - the link is to the exile event, not to
    the object.
    """
    quality = instance.filter or CREATURES_YOU_CONTROL
    exile_one = Ability.triggered(
        TriggerCondition(
            event_kinds=frozenset({EventKind.ENTERS_BATTLEFIELD}),
            subject=SOURCE_ONLY,
            text="when this permanent enters",
        ),
        Effect(
            EffectKind.CONDITIONAL,
            condition=Condition(
                kind=ConditionKind.CONTROLS_MATCHING,
                filter=quality,
                constraint=NumericConstraint.at_least(1),
                text="you control something to champion",
            ),
            children=(
                Effect(
                    EffectKind.EXILE,
                    targets=quality,
                    zone=Zone.EXILE,
                    text="exile another one you control",
                ),
            ),
            otherwise=(
                Effect(EffectKind.SACRIFICE, targets=SOURCE_ONLY, text="sacrifice it"),
            ),
            text="exile another one you control, or sacrifice this",
        ),
        text="champion (enter)",
    )
    return_it = Ability.triggered(
        TriggerCondition(
            event_kinds=LEAVE_BATTLEFIELD_TRIGGER,
            subject=SOURCE_ONLY,
            uses_last_known_information=True,
            text="when this permanent leaves the battlefield",
        ),
        Effect(
            EffectKind.PUT_ONTO_BATTLEFIELD,
            from_zone=Zone.EXILE,
            targets=ObjectFilter(zones=frozenset({Zone.EXILE}), controller=ControllerRelation.YOU),
            text="return the championed card",
        ),
        text="champion (leave)",
    )
    return (exile_one, return_it)


@register("Amplify")
def _amplify(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.38a: "As this object enters, reveal any number of cards from
    your hand that share a creature type with it. This permanent enters with
    N +1/+1 counters on it for each card revealed this way."

    A replacement on entering (CR 614.1c). N is the amount per card; how many
    cards are revealed is asked as it enters
    (``cr614_replacement.amplify_reveals``), each instance on its own
    (CR 702.38b).
    """
    amount = max(1, instance.amount)
    return (
        Ability.static(
            Effect(
                EffectKind.ADD_COUNTERS,
                counter_type="+1/+1",
                amount=Value.of(amount),
                text=f"enters with {amount} +1/+1 counters for each card revealed",
            ),
            text=instance.text or instance.name,
        ),
    )


@register("Riot")
def _riot(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.136a: "This creature enters with your choice of a +1/+1 counter
    on it or haste."

    A replacement effect with a mode, chosen as it enters - so the choice is
    made once and cannot be changed later.
    """
    return (
        Ability.static(
            Effect(
                EffectKind.CHOOSE_MODE,
                children=(
                    Effect(
                        EffectKind.ADD_COUNTERS,
                        counter_type="+1/+1",
                        amount=Value.of(1),
                        text="a +1/+1 counter",
                    ),
                    Effect(
                        EffectKind.GRANT_ABILITY,
                        targets=SOURCE_ONLY,
                        granted_abilities=(
                            Ability(AbilityKind.STATIC, keyword="Haste", text="Haste"),
                        ),
                        duration=Duration.PERMANENT,
                        text="haste",
                    ),
                ),
                text="a +1/+1 counter or haste",
            ),
            text=instance.text or instance.name,
        ),
    )


@register("Unleash")
def _unleash(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.98a: "You may have this creature enter with a +1/+1 counter on
    it. It can't block as long as it has a +1/+1 counter on it."

    The drawback is conditioned on the counter, not on the choice, so removing
    the counter later lets it block again.
    """
    has_counter = Condition(
        kind=ConditionKind.COUNTER_COUNT,
        filter=SOURCE_ONLY,
        counter_type="+1/+1",
        constraint=NumericConstraint.at_least(1),
        text="it has a +1/+1 counter on it",
    )
    return (
        Ability.static(
            Effect(
                EffectKind.OPTIONAL,
                children=(
                    Effect(
                        EffectKind.ADD_COUNTERS,
                        counter_type="+1/+1",
                        amount=Value.of(1),
                        text="enters with a +1/+1 counter",
                    ),
                ),
                text="you may have it enter with a +1/+1 counter",
            ),
            text=instance.text or instance.name,
        ),
        Ability.static(
            Effect(
                EffectKind.RESTRICTION,
                targets=SOURCE_ONLY,
                restrictions=(
                    Restriction(
                        act=Act.BLOCK,
                        subject=SOURCE_ONLY,
                        text="unleash: can't block with a +1/+1 counter on it",
                    ),
                ),
                text="can't block",
            ),
            condition=has_counter,
            text="It can't block as long as it has a +1/+1 counter on it.",
        ),
    )


@register("Ravenous")
def _ravenous(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.156a: "This creature enters with X +1/+1 counters on it. If X is
    5 or more, draw a card when it enters."
    """
    x_counters = Ability.static(
        Effect(
            EffectKind.ADD_COUNTERS,
            counter_type="+1/+1",
            amount=Value(kind=ValueKind.X),
            text="enters with X +1/+1 counters",
        ),
        text="This creature enters with X +1/+1 counters on it.",
    )
    draw = Ability.triggered(
        TriggerCondition(
            event_kinds=frozenset({EventKind.ENTERS_BATTLEFIELD}),
            subject=SOURCE_ONLY,
            intervening_if=Condition(
                kind=ConditionKind.COUNTER_COUNT,
                filter=SOURCE_ONLY,
                counter_type="+1/+1",
                constraint=NumericConstraint.at_least(5),
                text="X is 5 or more",
            ),
            text="when it enters, if X is 5 or more",
        ),
        Effect(EffectKind.DRAW, players=YOU, amount=Value.of(1)),
        text="If X is 5 or more, draw a card when it enters.",
    )
    return (x_counters, draw)


# -- dies and leaves triggers ------------------------------------------------


@register("Soulshift")
def _soulshift(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.46a: "When this permanent dies, you may return target Spirit card
    with mana value N or less from your graveyard to your hand."
    """
    spirits = ObjectFilter(
        types_all=CardType.CREATURE,
        subtypes_any=("Spirit",),
        zones=frozenset({Zone.GRAVEYARD}),
        owner=ControllerRelation.YOU,
        mana_value=NumericConstraint.at_most(instance.amount or 1),
    )
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.DIES}),
                subject=SOURCE_ONLY,
                uses_last_known_information=True,
                text="when this permanent dies",
            ),
            Effect(
                EffectKind.OPTIONAL,
                children=(
                    Effect(
                        EffectKind.RETURN_TO_HAND,
                        targets=spirits,
                        is_targeted=True,
                        text=f"return a Spirit with mana value {instance.amount} or less",
                    ),
                ),
                text="you may return it to your hand",
            ),
            text=instance.text or instance.name,
        ),
    )


@register("Recover")
def _recover(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.59a: "When a creature is put into your graveyard from the
    battlefield, you may pay [cost]. If you do, return this card from your
    graveyard to your hand. Otherwise, exile it."

    Functions from the graveyard, which is the whole point - an ability that
    only worked on the battlefield would never fire.
    """
    return (
        Ability(
            AbilityKind.TRIGGERED,
            effects=(
                Effect(
                    EffectKind.OPTIONAL,
                    children=(
                        Effect(
                            EffectKind.RETURN_TO_HAND,
                            targets=SOURCE_ONLY,
                            text="return this card to your hand",
                        ),
                    ),
                    otherwise=(
                        Effect(EffectKind.EXILE, targets=SOURCE_ONLY, text="exile it"),
                    ),
                    text="you may pay the recover cost",
                ),
            ),
            cost=instance.cost or Cost(()),
            trigger=TriggerCondition(
                event_kinds=frozenset({EventKind.DIES}),
                subject=ObjectFilter(
                    types_all=CardType.CREATURE, controller=ControllerRelation.YOU
                ),
                functions_in=frozenset({Zone.GRAVEYARD}),
                uses_last_known_information=True,
                text="when a creature you control dies",
            ),
            functions_in=frozenset({Zone.GRAVEYARD}),
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


@register("Haunt")
def _haunt(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.55a: on a permanent, "When this permanent is put into a
    graveyard from the battlefield, exile it haunting target creature"; on an
    instant or sorcery, "When this spell is put into a graveyard during its
    resolution, exile it haunting target creature."

    Both halves are built: each can only trigger for its own kind of card.
    What the haunt does is printed on the card as a further trigger that
    names "the creature it haunts" (CR 702.55b-c), which works from exile.
    """
    haunting = Effect(
        EffectKind.HAUNT,
        targets=ObjectFilter(types_all=CardType.CREATURE),
        is_targeted=True,
        text="exile it haunting target creature",
    )
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.DIES}),
                subject=SOURCE_ONLY,
                uses_last_known_information=True,
                text="when this permanent dies",
            ),
            haunting,
            text=instance.text or instance.name,
        ),
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.PUT_INTO_GRAVEYARD}),
                subject=SOURCE_ONLY,
                from_zones=frozenset({Zone.STACK}),
                during_own_resolution=True,
                functions_in=frozenset({Zone.GRAVEYARD}),
                text="when this spell is put into a graveyard during its resolution",
            ),
            haunting,
            text=instance.text or instance.name,
        ),
    )


# -- upkeep costs ------------------------------------------------------------


def _pay_or_sacrifice(
    cost: Cost, text: str, times: Value | None = None
) -> tuple[Effect, ...]:
    """"Sacrifice it unless you pay [cost]": you may pay; if you don't -
    declined, or the payment could not be made - sacrifice it.

    CR 608.2d: the choice is made on resolution, and an unpaid cost is an
    option not taken, which ``IF_YOU_DONT`` reads from the resolution.
    """
    pay = Effect(
        EffectKind.PAY_COST,
        players=YOU,
        pay_cost=cost,
        amount=times if times is not None else Value.of(0),
        text=text,
    )
    return (
        Effect(EffectKind.OPTIONAL, children=(pay,), text=f"you may {text}"),
        Effect(
            EffectKind.IF_YOU_DONT,
            children=(
                Effect(EffectKind.SACRIFICE, targets=SOURCE_ONLY, text="sacrifice it"),
            ),
            text="if you don't, sacrifice it",
        ),
    )


@register("Echo")
def _echo(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.30a: "At the beginning of your upkeep, if this came under your
    control since the beginning of your last upkeep, sacrifice it unless you
    pay its echo cost."

    The intervening-if is what makes echo cost you once rather than every turn.
    """
    return (
        Ability(
            AbilityKind.TRIGGERED,
            effects=_pay_or_sacrifice(
                instance.cost or Cost(()), "pay the echo cost"
            ),
            trigger=TriggerCondition(
                event_kinds=frozenset({EventKind.UPKEEP}),
                players=PlayerFilter(PlayerScope.YOU),
                # CR 702.30a, 603.4: checked as it triggers and as it resolves.
                intervening_if=Condition(
                    kind=ConditionKind.CONTROLS_MATCHING,
                    filter=ObjectFilter(source_only=True, arrived_since_last_turn=True),
                    constraint=NumericConstraint.at_least(1),
                    text="it came under your control since your last upkeep",
                ),
                text="at the beginning of your upkeep",
            ),
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


@register("Cumulative upkeep")
def _cumulative_upkeep(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.24a: "At the beginning of your upkeep, put an age counter on this
    permanent, then sacrifice it unless you pay its upkeep cost for each age
    counter on it."

    The counter goes on first, so the first upkeep already costs one - a
    detail that decides whether a Fading-style card lives an extra turn.
    """
    age = Value(ValueKind.COUNTERS, counter_type="age")
    return (
        Ability(
            AbilityKind.TRIGGERED,
            effects=(
                Effect(
                    EffectKind.ADD_COUNTERS,
                    targets=SOURCE_ONLY,
                    counter_type="age",
                    amount=Value.of(1),
                    text="put an age counter on it",
                ),
                # CR 702.24a: the cost once for each age counter, as one payment.
                *_pay_or_sacrifice(
                    instance.cost or Cost(()),
                    "pay the upkeep cost for each age counter",
                    times=age,
                ),
            ),
            trigger=TriggerCondition(
                event_kinds=frozenset({EventKind.UPKEEP}),
                players=PlayerFilter(PlayerScope.YOU),
                text="at the beginning of your upkeep",
            ),
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


# -- cast-from-elsewhere and free casts -------------------------------------


@register("Cascade")
def _cascade(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.85a: when you cast this spell, exile from the top of your library
    until a nonland card with lesser mana value; you may cast it without
    paying its mana cost; the rest go to the bottom in a random order.

    One opcode, because the steps share state the effect list cannot carry:
    which cards this cascade exiled. Built as three generic effects, the
    exile took the cascading spell itself, the free cast was offered any
    nonland card in exile, and the last step put every card its owner had in
    exile - foretold, adventuring, imprinted - on the bottom of the library.
    """
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.CAST_SPELL}),
                subject=SOURCE_ONLY,
                functions_in=frozenset({Zone.STACK}),
                text="when you cast this spell",
            ),
            Effect(EffectKind.CASCADE, text="cascade"),
            text=instance.text or instance.name,
        ),
    )


@register("Ripple")
def _ripple(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.60a: "When you cast this spell, you may reveal the top N cards of
    your library. You may cast any revealed cards with the same name as this
    spell without paying their mana costs. Put the rest on the bottom."
    """
    same_name = ObjectFilter(
        zones=frozenset({Zone.LIBRARY}), owner=ControllerRelation.YOU
    )
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.CAST_SPELL}),
                subject=SOURCE_ONLY,
                functions_in=frozenset({Zone.STACK}),
                text="when you cast this spell",
            ),
            Effect(
                EffectKind.REVEAL,
                players=YOU,
                from_zone=Zone.LIBRARY,
                amount=_amount(instance),
                text=f"reveal the top {instance.amount} cards",
            ),
            Effect(
                EffectKind.CAST_WITHOUT_PAYING,
                targets=same_name,
                text="cast the ones with the same name for free",
            ),
            text=instance.text or instance.name,
        ),
    )


@register("Rebound")
def _rebound(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.88a: "If this spell was cast from your hand, instead of putting it
    into your graveyard as it resolves, exile it and, at the beginning of your
    next upkeep, you may cast it from exile without paying its mana cost."

    A replacement on its own resolution plus a delayed trigger - which is why
    a countered rebound spell rebounds nothing.
    """
    return (
        Ability.static(
            Effect(
                EffectKind.EXILE,
                targets=SOURCE_ONLY,
                text="exile it instead of putting it into your graveyard",
            ),
            Effect(
                EffectKind.DELAYED_TRIGGER,
                trigger=_at_next_upkeep(),
                children=(
                    Effect(
                        EffectKind.CAST_WITHOUT_PAYING,
                        targets=SOURCE_ONLY,
                        text="you may cast it from exile for free",
                    ),
                ),
                text="at the beginning of your next upkeep, cast it for free",
            ),
            text=instance.text or instance.name,
        ),
    )


@register("Epic")
def _epic(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.50a: "For the rest of the game, you can't cast spells. At the
    beginning of each of your upkeeps, copy this spell except for its epic
    ability. You may choose new targets for the copy."
    """
    return (
        Ability.spell(
            Effect(
                EffectKind.RESTRICTION,
                players=YOU,
                restrictions=(
                    Restriction(
                        act=Act.CAST_SPELL,
                        players=PlayerFilter(PlayerScope.YOU),
                        text="epic: you can't cast spells",
                    ),
                ),
                duration=Duration.PERMANENT,
                text="for the rest of the game, you can't cast spells",
            ),
            Effect(
                EffectKind.DELAYED_TRIGGER,
                trigger=_at_next_upkeep("at the beginning of each of your upkeeps"),
                repeats=True,
                children=(
                    Effect(
                        EffectKind.COPY_SPELL,
                        targets=SOURCE_ONLY,
                        text="copy this spell except for its epic ability",
                    ),
                ),
                text="copy this spell at each of your upkeeps",
            ),
            text=instance.text or instance.name,
        ),
    )


# -- graveyard and hand alternatives -----------------------------------------


@register("Dredge")
def _dredge(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.52a: "If you would draw a card, you may instead mill N cards and
    return this card from your graveyard to your hand."

    A replacement effect that functions from the graveyard, and one that
    replaces the *draw* - so a player with fewer than N cards in library
    cannot dredge, and must draw and lose.
    """
    return (
        Ability(
            AbilityKind.STATIC,
            effects=(
                Effect(
                    EffectKind.REPLACEMENT,
                    players=YOU,
                    children=(
                        Effect(
                            EffectKind.MILL,
                            players=YOU,
                            amount=_amount(instance),
                            text=f"mill {instance.amount} cards",
                        ),
                        Effect(
                            EffectKind.RETURN_TO_HAND,
                            targets=SOURCE_ONLY,
                            text="return this card to your hand",
                        ),
                    ),
                    text="instead of drawing, dredge",
                ),
            ),
            keyword=instance.name,
            functions_in=frozenset({Zone.GRAVEYARD}),
            text=instance.text or instance.name,
        ),
    )


@register("Scavenge")
def _scavenge(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.97a: "[Cost], Exile this card from your graveyard: Put a number of
    +1/+1 counters equal to this card's power on target creature. Activate only
    as a sorcery."

    The exile is in the reminder text, not after the keyword, so the parser
    hands over only the mana. Without it the card stayed in the graveyard and
    could scavenge every turn. The power is read from the card as it last
    existed in the graveyard (CR 608.2h), since by resolution it is in exile.
    """
    exile_this = CostComponent(
        CostKind.EXILE_FROM_GRAVEYARD,
        filter=SOURCE_ONLY,
        amount=Value.of(1),
        text="exile this card from your graveyard",
    )
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(
                Effect(
                    EffectKind.ADD_COUNTERS,
                    targets=ObjectFilter(types_all=CardType.CREATURE),
                    is_targeted=True,
                    counter_type="+1/+1",
                    amount=Value(kind=ValueKind.POWER, of_affected=False),
                    text="+1/+1 counters equal to this card's power",
                ),
            ),
            cost=(instance.cost or Cost(())).with_component(exile_this),
            timing=Timing.SORCERY,
            keyword=instance.name,
            functions_in=frozenset({Zone.GRAVEYARD}),
            text=instance.text or instance.name,
        ),
    )


@register("Transmute")
def _transmute(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.53a: "[Cost], Discard this card: Search your library for a card
    with the same mana value as the discarded card, reveal that card, and put
    it into your hand. Then shuffle your library. Activate only as a sorcery."

    The mana value is the source's, not the candidate's, which is what
    ``of_affected=False`` says in a filter's bound. The source is the object
    that was discarded: by resolution the card is a new object in the
    graveyard (CR 400.7), and the one the ability came from is kept as it was
    in hand - last-known information.
    """
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(
                Effect(
                    EffectKind.SEARCH_LIBRARY,
                    players=YOU,
                    targets=ObjectFilter(
                        zones=frozenset({Zone.LIBRARY}),
                        mana_value=NumericConstraint(
                            Comparison.EQ,
                            Value(kind=ValueKind.MANA_VALUE, of_affected=False),
                        ),
                    ),
                    zone=Zone.HAND,
                    amount=Value.of(1),
                    keywords=("not shuffled yet",),
                    text="search for a card with the same mana value as the discarded card",
                ),
                Effect(EffectKind.SHUFFLE, players=YOU, text="then shuffle"),
            ),
            cost=_discard_this_card(instance.cost),
            timing=Timing.SORCERY,
            keyword=instance.name,
            functions_in=HAND,
            text=instance.text or instance.name,
        ),
    )


_SACRIFICE_THIS = CostComponent(
    CostKind.SACRIFICE, amount=Value.of(1), filter=SOURCE_ONLY, text="sacrifice this creature"
)


@register("Transfigure")
def _transfigure(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.71a: "[Cost], Sacrifice this creature: Search your library for a
    creature card with the same mana value as this creature, put it onto the
    battlefield, then shuffle. Activate only as a sorcery."
    """
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(
                Effect(
                    EffectKind.SEARCH_LIBRARY,
                    players=YOU,
                    targets=ObjectFilter(
                        types_all=CardType.CREATURE,
                        zones=frozenset({Zone.LIBRARY}),
                        # "As this creature": what it last was (CR 608.2h).
                        mana_value=NumericConstraint(
                            Comparison.EQ,
                            Value(kind=ValueKind.MANA_VALUE, of_affected=False),
                        ),
                    ),
                    zone=Zone.BATTLEFIELD,
                    amount=Value.of(1),
                    keywords=("not shuffled yet",),
                    text="search for a creature with the same mana value",
                ),
                Effect(EffectKind.SHUFFLE, players=YOU, text="then shuffle"),
            ),
            # The cost printed is all but the sacrifice, as transmute's is all but the discard.
            cost=Cost((*(instance.cost or Cost(())).components, _SACRIFICE_THIS)),
            timing=Timing.SORCERY,
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


@register("Reinforce")
def _reinforce(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.77a: "[Cost], Discard this card: Put N +1/+1 counters on target
    creature."
    """
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(
                Effect(
                    EffectKind.ADD_COUNTERS,
                    targets=ObjectFilter(types_all=CardType.CREATURE),
                    is_targeted=True,
                    counter_type="+1/+1",
                    amount=_amount(instance),
                    text=f"put {instance.amount} +1/+1 counters on target creature",
                ),
            ),
            cost=_discard_this_card(instance.cost),
            keyword=instance.name,
            functions_in=HAND,
            text=instance.text or instance.name,
        ),
    )


@register("Channel")
def _channel(instance: KeywordInstance) -> tuple[Ability, ...]:
    """Channel is an ability word (CR 207.2c), not a keyword ability, so it has
    no CR 702 entry of its own. The shape is "[Cost], Discard this card:
    [Effect]. Activate only as a sorcery."

    The effect is card text, so the shape is here and the body comes from the
    parser. It is an activated ability from hand, which is the part the engine
    has to get right.
    """
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=_body(instance),
            cost=_discard_this_card(instance.cost),
            timing=Timing.SORCERY,
            keyword=instance.name,
            functions_in=HAND,
            text=instance.text or instance.name,
        ),
    )


@register("Forecast")
def _forecast(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.57a: "[Cost]: [Effect]. Activate only during your upkeep and only
    once each turn."

    Activated from hand while the card is revealed, which is the only reason
    it needs its own builder rather than the generic activated one.
    """
    from ..kernel.enums import Step

    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=_body(instance),
            cost=instance.cost or Cost(()),
            once_each_turn=True,
            activation_condition=Condition(
                kind=ConditionKind.IS_STEP,
                players=PlayerFilter(PlayerScope.YOU),
                constraint=NumericConstraint.exactly(int(Step.UPKEEP)),
                text="only during your upkeep",
            ),
            keyword=instance.name,
            functions_in=HAND,
            text=instance.text or instance.name,
        ),
    )


@register("Aura Swap")
def _aura_swap(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.65a: "[Cost]: Exchange this Aura with an Aura card in your hand."
    """
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(
                Effect(
                    EffectKind.EXCHANGE_CONTROL,
                    targets=SOURCE_ONLY,
                    zone=Zone.HAND,
                    text="exchange this Aura with an Aura card in your hand",
                ),
            ),
            cost=instance.cost or Cost(()),
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


# -- attacking and blocking --------------------------------------------------


@register("Ninjutsu", "Commander ninjutsu")
def _ninjutsu(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.49a: "[Cost], Reveal this card from your hand, Return an unblocked
    attacking creature you control to its owner's hand: Put this card onto the
    battlefield from your hand tapped and attacking."

    Returning the attacker is part of the cost, so the ability can only be
    activated while there is one to return - and CR 509.1h means there is none
    until blockers have been declared. The Ninja then attacks whatever the
    returned creature was attacking (CR 702.49c), which the resolution reads
    from the creature the cost returned.

    Commander ninjutsu (CR 702.49d) is the same ability that also works from
    the command zone, which is the only difference between the two.
    """
    from ..kernel.enums import Step

    zones = (
        frozenset({Zone.HAND, Zone.COMMAND})
        if instance.key == "commander ninjutsu"
        else HAND
    )
    cost = instance.cost or Cost(())
    if not any(c.kind is CostKind.RETURN_TO_HAND for c in cost.components):
        cost = cost.with_component(
            CostComponent(
                CostKind.RETURN_TO_HAND,
                filter=ObjectFilter(
                    types_all=CardType.CREATURE,
                    controller=ControllerRelation.YOU,
                    attacking=True,
                    blocked=False,
                ),
                amount=Value.of(1),
                text="return an unblocked attacking creature you control to its owner's hand",
            )
        )
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=(
                Effect(
                    EffectKind.PUT_ONTO_BATTLEFIELD,
                    # This card, and only while it is still where the ability
                    # works from: a Ninja discarded in response is not put onto
                    # the battlefield from the graveyard.
                    targets=ObjectFilter(source_only=True, zones=zones),
                    keywords=("tapped", "attacking"),
                    text="put this onto the battlefield tapped and attacking",
                ),
            ),
            cost=cost,
            # The declare blockers step through the end of combat step: the
            # only window in which an attacker can be unblocked (CR 509.1h,
            # 506.3d).
            activation_condition=Condition(
                kind=ConditionKind.AND,
                operands=(
                    Condition(
                        kind=ConditionKind.IS_STEP,
                        constraint=NumericConstraint(
                            Comparison.GE, Value.of(int(Step.DECLARE_BLOCKERS))
                        ),
                    ),
                    Condition(
                        kind=ConditionKind.IS_STEP,
                        constraint=NumericConstraint(
                            Comparison.LE, Value.of(int(Step.END_OF_COMBAT))
                        ),
                    ),
                ),
                text="only once blockers have been declared",
            ),
            keyword=instance.name,
            functions_in=zones,
            text=instance.text or instance.name,
        ),
    )


@register("Soulbond")
def _soulbond(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.95a: "You may pair this creature with another unpaired creature
    when either enters. They remain paired for as long as you control both."

    Two triggers, because either arrival can make the pair. What the pairing
    *grants* is printed separately on the card.
    """
    unpaired = ObjectFilter(
        types_all=CardType.CREATURE,
        controller=ControllerRelation.YOU,
        other_than_source=True,
    )
    pair = Effect(
        EffectKind.OPTIONAL,
        children=(
            Effect(
                EffectKind.ATTACH,
                targets=unpaired,
                text="pair with another unpaired creature",
            ),
        ),
        text="you may pair this creature with another unpaired creature",
    )
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.ENTERS_BATTLEFIELD}),
                subject=SOURCE_ONLY,
                text="when this creature enters",
            ),
            pair,
            text="soulbond (this enters)",
        ),
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.ENTERS_BATTLEFIELD}),
                subject=unpaired,
                text="when another creature you control enters",
            ),
            pair,
            text="soulbond (another enters)",
        ),
    )


@register("Ingest")
def _ingest(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.115a: "Whenever this creature deals combat damage to a player,
    that player exiles the top card of their library."
    """
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.COMBAT_DAMAGE_DEALT}),
                source=SOURCE_ONLY,
                text="whenever this creature deals combat damage to a player",
            ),
            Effect(
                EffectKind.EXILE,
                players=PlayerFilter(PlayerScope.TARGET_PLAYER),
                from_zone=Zone.LIBRARY,
                amount=Value.of(1),
                text="that player exiles the top card of their library",
            ),
            text=instance.text or instance.name,
        ),
    )


@register("Tribute")
def _tribute(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.104a: "As this creature enters, an opponent of your choice may
    place N +1/+1 counters on it."

    A replacement effect an *opponent* chooses, which is the unusual part - the
    controller does not get to decide, and the "if tribute wasn't paid" trigger
    printed on the card reads the outcome.
    """
    return (
        Ability.static(
            Effect(
                EffectKind.OPTIONAL,
                players=PlayerFilter(PlayerScope.OPPONENT),
                children=(
                    Effect(
                        EffectKind.ADD_COUNTERS,
                        counter_type="+1/+1",
                        amount=_amount(instance),
                        text=f"enters with an additional {instance.amount} +1/+1 counters",
                    ),
                ),
                text="an opponent may pay tribute",
            ),
            text=instance.text or instance.name,
        ),
    )


@register("Demonstrate")
def _demonstrate(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.144a: "When you cast this spell, you may copy it and you may
    choose new targets for the copy. If you copy the spell, choose an
    opponent. That player copies the spell and may choose new targets for
    that copy."

    The second copy is the chosen opponent's (``players`` OPPONENT on the
    COPY_SPELL), so it is theirs to control and to retarget (CR 707.10,
    707.10c). It goes on the stack above the caster's copy.
    """
    from .cr707_faces import MAY_CHOOSE_NEW_TARGETS

    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.CAST_SPELL}),
                subject=SOURCE_ONLY,
                functions_in=frozenset({Zone.STACK}),
                text="when you cast this spell",
            ),
            Effect(
                EffectKind.OPTIONAL,
                children=(
                    Effect(
                        EffectKind.COPY_SPELL,
                        targets=SOURCE_ONLY,
                        players=YOU,
                        keywords=(MAY_CHOOSE_NEW_TARGETS,),
                        text="copy it",
                    ),
                    Effect(
                        EffectKind.COPY_SPELL,
                        targets=SOURCE_ONLY,
                        players=PlayerFilter(PlayerScope.OPPONENT),
                        keywords=(MAY_CHOOSE_NEW_TARGETS,),
                        text="the chosen opponent copies it",
                    ),
                ),
                text="you may copy it; if you do, an opponent you choose copies it",
            ),
            text=instance.text or instance.name,
        ),
    )


# -- designations ------------------------------------------------------------


@register("Ascend")
def _ascend(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.131: on a permanent a static ability, on an instant or sorcery a
    spell ability, both giving the city's blessing for the rest of the game to
    a player who controls ten or more permanents. The engine reads it by name:
    ``cr704_sba._grant_city_blessings`` (sba.ts) for permanents, and the spell's
    resolution (stack.ts). Nothing triggers and nothing uses the stack."""
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


@register("Daybound", "Nightbound")
def _day_night(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.145b, 702.145e: static abilities the engines apply themselves
    (``cr725_designations.settle_day_night``): it becomes day, or night, as
    such a permanent is there, and the permanent transforms with it."""
    return (Ability(AbilityKind.STATIC, keyword=instance.name, text=instance.text or instance.name),)


@register("Living metal")
def _living_metal(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.161a: "As long as it's your turn, this Vehicle is an artifact
    creature."

    Layer 4, conditioned on whose turn it is - so a Transformer blocks on your
    turn only if something gave it vigilance, and never attacks on someone
    else's.
    """
    return (
        Ability.static(
            Effect(
                EffectKind.ADD_TYPE,
                targets=SOURCE_ONLY,
                types=CardType.CREATURE,
                duration=Duration.WHILE_SOURCE_PERSISTS,
                text="is an artifact creature",
            ),
            condition=Condition(kind=ConditionKind.IS_YOUR_TURN, text="it's your turn"),
            text=instance.text or instance.name,
        ),
    )


# ---------------------------------------------------------------------------
# Cost-payment helpers, hideaway, and the formats this simulator does not run
# ---------------------------------------------------------------------------


@register("Convoke", "Improvise")
def _tap_to_help_cast(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.51a convoke, CR 702.126a improvise.

    "Your creatures can help cast this spell" and "your artifacts can help cast
    this spell": each permanent tapped this way pays for {1} or, for convoke,
    one mana of its colour. It is not a cost reduction - the spell's mana value
    is unchanged, which matters for everything that asks - so it is registered
    as a permission the payment step consults.
    """
    helper = (
        ObjectFilter(types_all=CardType.CREATURE, controller=ControllerRelation.YOU)
        if instance.key == "convoke"
        else ObjectFilter(types_all=CardType.ARTIFACT, controller=ControllerRelation.YOU)
    )
    return (
        Ability(
            AbilityKind.STATIC,
            effects=(
                Effect(
                    EffectKind.PERMISSION,
                    targets=helper,
                    keywords=(instance.name,),
                    text=f"{instance.name}: tap to help pay",
                ),
            ),
            keyword=instance.name,
            quality=helper,
            functions_in=frozenset({Zone.HAND, Zone.STACK}),
            text=instance.text or instance.name,
        ),
    )


@register("Hideaway")
def _hideaway(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.75a: "When this permanent enters, look at the top N cards of your
    library, exile one face down, then put the rest on the bottom in a random
    order."

    The exiled card is remembered by a linked ability (CR 607); the condition
    that lets you play it is printed separately on the card.
    """
    return (
        Ability.triggered(
            TriggerCondition(
                event_kinds=frozenset({EventKind.ENTERS_BATTLEFIELD}),
                subject=SOURCE_ONLY,
                text="when this permanent enters",
            ),
            Effect(
                EffectKind.REVEAL,
                players=YOU,
                from_zone=Zone.LIBRARY,
                amount=_amount(instance, 4),
                text=f"look at the top {instance.amount or 4} cards",
            ),
            Effect(
                EffectKind.EXILE,
                players=YOU,
                from_zone=Zone.LIBRARY,
                amount=Value.of(1),
                text="exile one face down",
            ),
            Effect(
                EffectKind.PUT_ON_LIBRARY,
                players=YOU,
                text="put the rest on the bottom in a random order",
            ),
            text=instance.text or instance.name,
        ),
    )


@register("Suspend")
def _suspend(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.62a: three abilities in one keyword.

    Exiling the card is a *special action* (CR 116.2f) and lives in
    ``special_actions``. What remains here is the pair of abilities that
    function from exile: remove a time counter at each of your upkeeps, and
    cast it for free when the last one comes off. The creature also gains haste
    until it next leaves the battlefield (702.62e).
    """
    tick = Ability(
        AbilityKind.TRIGGERED,
        effects=(
            Effect(
                EffectKind.REMOVE_COUNTERS,
                targets=SOURCE_ONLY,
                counter_type="time",
                amount=Value.of(1),
                text="remove a time counter",
            ),
        ),
        trigger=TriggerCondition(
            event_kinds=frozenset({EventKind.UPKEEP}),
            players=PlayerFilter(PlayerScope.YOU),
            intervening_if=Condition(
                kind=ConditionKind.COUNTER_COUNT,
                filter=SOURCE_ONLY,
                counter_type="time",
                constraint=NumericConstraint.at_least(1),
                text="it has a time counter on it",
            ),
            functions_in=frozenset({Zone.EXILE}),
            text="at the beginning of your upkeep, if it is suspended",
        ),
        keyword=instance.name,
        functions_in=frozenset({Zone.EXILE}),
        text="At the beginning of your upkeep, remove a time counter.",
    )
    cast_it = Ability(
        AbilityKind.TRIGGERED,
        effects=(
            Effect(
                EffectKind.CAST_WITHOUT_PAYING,
                targets=SOURCE_ONLY,
                keywords=(instance.name,),
                text="cast it without paying its mana cost",
            ),
        ),
        trigger=TriggerCondition(
            event_kinds=frozenset({EventKind.COUNTER_REMOVED}),
            subject=SOURCE_ONLY,
            intervening_if=Condition(
                kind=ConditionKind.COUNTER_COUNT,
                filter=SOURCE_ONLY,
                counter_type="time",
                constraint=NumericConstraint.exactly(0),
                text="the last time counter was removed",
            ),
            functions_in=frozenset({Zone.EXILE}),
            text="when the last time counter is removed",
        ),
        keyword=instance.name,
        functions_in=frozenset({Zone.EXILE}),
        text="When the last time counter is removed, cast it without paying its mana cost.",
    )
    haste = Ability(
        AbilityKind.STATIC,
        effects=(
            Effect(
                EffectKind.GRANT_ABILITY,
                targets=SOURCE_ONLY,
                granted_abilities=(Ability(AbilityKind.STATIC, keyword="Haste", text="Haste"),),
                duration=Duration.WHILE_SOURCE_PERSISTS,
                text="it has haste",
            ),
        ),
        static_condition=Condition(ConditionKind.ALTERNATIVE_COST_PAID, keyword=instance.name, text="it was cast this way"),
        text="If you cast it this way, it gains haste until you lose control of it.",
    )
    if instance.cost is None:  # "it gains suspend": already in exile
        return (tick, cast_it, haste)
    # What the special action charges, and how many counters it puts on
    # (``special_actions``): it works from the hand.
    counters = Value(kind=ValueKind.X) if instance.amount_is_x else Value.of(max(1, instance.amount))
    in_hand = Ability(
        AbilityKind.STATIC,
        effects=(Effect(EffectKind.NOTHING, amount=counters, counter_type="time", text="exile it with time counters on it"),),
        keyword=instance.name,
        cost=instance.cost,
        functions_in=HAND,
        text=instance.text or instance.name,
    )
    return (in_hand, tick, cast_it, haste)


@register("Awaken")
def _awaken(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.113a: "If this spell's awaken cost was paid, put N +1/+1
    counters on target land you control. That land becomes a 0/0 Elemental
    creature with haste. It's still a land."
    """
    lands = ObjectFilter(types_all=CardType.LAND, controller=ControllerRelation.YOU)

    def on_the_land(kind: EffectKind, text: str, **what) -> Effect:
        """The rest is about the one land already chosen (CR 115.3)."""
        return Effect(
            kind, targets=lands, is_targeted=True, same_target=True, duration=Duration.PERMANENT, text=text, **what
        )

    animate = Ability.spell(
        Effect(
            EffectKind.CONDITIONAL,
            # CR 702.113b: with the target it has only then.
            condition=Condition(ConditionKind.ALTERNATIVE_COST_PAID, keyword=instance.name),
            children=(
                Effect(
                    EffectKind.ADD_COUNTERS,
                    targets=lands,
                    is_targeted=True,
                    counter_type="+1/+1",
                    amount=_amount(instance),
                    text=f"put {instance.amount} +1/+1 counters on target land you control",
                ),
                on_the_land(
                    EffectKind.ADD_TYPE,
                    "it becomes an Elemental creature; it's still a land",
                    types=CardType.CREATURE,
                    keywords=("Elemental",),
                ),
                on_the_land(
                    EffectKind.SET_PT,
                    "it is 0/0",
                    amount=Value.of(0),
                    amount2=Value.of(0),
                ),
                on_the_land(
                    EffectKind.GRANT_ABILITY,
                    "it has haste",
                    granted_abilities=(Ability(AbilityKind.STATIC, keyword="Haste", text="haste"),),
                ),
            ),
            text="if this spell's awaken cost was paid",
        ),
        text=instance.text or instance.name,
    )
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            alternative_cost=AlternativeCost(
                cost=instance.cost or Cost(()),
                from_zone=Zone.HAND,
                keyword=instance.name,
                text=instance.text or instance.name,
            ),
            functions_in=HAND,
            text=instance.text or instance.name,
        ),
        animate,
    )


@register("Cipher")
def _cipher(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.99a: "Then you may exile this spell card encoded on a creature you
    control. Whenever that creature deals combat damage to a player, its
    controller may cast a copy of this card without paying its mana cost."
    """
    yours = ObjectFilter(types_all=CardType.CREATURE, controller=ControllerRelation.YOU)
    return (
        Ability.spell(
            Effect(
                EffectKind.OPTIONAL,
                children=(
                    Effect(
                        EffectKind.EXILE,
                        targets=SOURCE_ONLY,
                        text="exile this spell card encoded on a creature you control",
                    ),
                ),
                text="you may encode this on a creature you control",
            ),
            text=instance.text or instance.name,
        ),
        Ability(
            AbilityKind.TRIGGERED,
            effects=(
                Effect(
                    EffectKind.CAST_WITHOUT_PAYING,
                    targets=SOURCE_ONLY,
                    text="cast a copy without paying its mana cost",
                ),
            ),
            trigger=TriggerCondition(
                event_kinds=frozenset({EventKind.COMBAT_DAMAGE_DEALT}),
                source=yours,
                functions_in=frozenset({Zone.EXILE}),
                text="whenever the encoded creature deals combat damage to a player",
            ),
            keyword=instance.name,
            functions_in=frozenset({Zone.EXILE}),
            text=instance.text or instance.name,
        ),
    )


@register("Fuse")
def _fuse(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.102a: "You may cast one or both halves of this card from your hand."

    A permission on the split card rather than an effect - CR 709 already knows
    how to cast either half, so fuse only removes the "one of" restriction.
    """
    return (
        Ability(
            AbilityKind.STATIC,
            effects=(
                Effect(
                    EffectKind.PERMISSION,
                    targets=SOURCE_ONLY,
                    keywords=("Fuse",),
                    text="you may cast both halves from your hand",
                ),
            ),
            keyword=instance.name,
            functions_in=HAND,
            text=instance.text or instance.name,
        ),
    )


@register("More Than Meets the Eye")
def _more_than_meets_the_eye(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.162a: "You may cast this card converted for [cost]."

    An alternative cost that also picks the other face, which is exactly what
    ``CastMode`` was built for.
    """
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            alternative_cost=AlternativeCost(
                cost=instance.cost or Cost(()),
                from_zone=Zone.HAND,
                keyword=instance.name,
                text="cast this card converted",
            ),
            functions_in=HAND,
            text=instance.text or instance.name,
        ),
    )


@register("Compleated")
def _compleated(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.150a: "[Phyrexian symbol] can be paid with 2 life. If life was
    paid, this planeswalker enters with that many fewer loyalty counters."

    The mana half is already handled by Phyrexian symbols in ``mana.py``; what
    is left is the loyalty penalty, as a replacement on entering.
    """
    return (
        Ability.static(
            Effect(
                EffectKind.REMOVE_COUNTERS,
                targets=SOURCE_ONLY,
                counter_type="loyalty",
                amount=Value(kind=ValueKind.X),
                text="enters with that many fewer loyalty counters",
            ),
            text=instance.text or instance.name,
        ),
    )


@register("Solved")
def _solved(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.169a / 719.3c: "Solved - [ability]" works only once the Case has
    the solved designation."""
    from ..cr300_card_types.cr300_card_types import solved_ability

    inner = Ability(
        AbilityKind.STATIC,
        effects=(Effect(EffectKind.UNPARSED, text=instance.text or instance.name),),
        keyword=instance.name,
        text=instance.text or instance.name,
    )
    return solved_ability(inner)


@register("Max speed")
def _max_speed(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.178a: "[Ability] - Active only while you have max speed."

    Speed is a player designation that starts at 1 and rises to 4 (CR 702.178,
    "Start your engines!"); max speed is speed 4.
    """
    return (
        Ability.static(
            *_body(instance),
            condition=Condition(
                kind=ConditionKind.COUNTER_COUNT,
                players=PlayerFilter(PlayerScope.YOU),
                counter_type="speed",
                constraint=NumericConstraint.at_least(4),
                text="you have max speed",
            ),
            text=instance.text or instance.name,
        ),
    )


#: Keywords that belong to formats this simulator does not run. Named rather
#: than omitted, because a card carrying one must be *reported* as out of
#: scope rather than quietly doing nothing and looking implemented.
#:
#: Augment/Host is Unstable; agendas are Conspiracy Draft. Neither is
#: Commander-legal, so no deck this program simulates can contain them.
OUT_OF_FORMAT = ("Augment", "Double agenda", "Hidden agenda")


@register(*OUT_OF_FORMAT)
def _out_of_format(instance: KeywordInstance) -> tuple[Ability, ...]:
    """Registered so the coverage report names them, never silently ignored."""
    return (Ability.unreadable(instance.text or instance.name),)


#: Mechanics from sets released after this engine's card pool snapshot, whose
#: rules text the Comprehensive Rules describes but which no Commander-legal
#: card in the pool uses yet. They are shapes without bodies, and the registry
#: says so.
NOT_YET_MODELLED: tuple[str, ...] = ()


@register(*NOT_YET_MODELLED)
def _not_yet_modelled(instance: KeywordInstance) -> tuple[Ability, ...]:
    return (
        Ability(
            AbilityKind.STATIC,
            effects=(Effect(EffectKind.UNPARSED, text=instance.text or instance.name),),
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


@register("Banding")
def _banding(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.22: banding, the oldest and strangest evasion-ish keyword.

    Two halves. The declaration half - attacking creatures forming a band that
    must all attack the same defender (702.22c-d) - is a choice the attacking
    player makes, and lives with attacker declaration. The half that decides
    games is 702.22j: while a creature with banding is blocking, the *defending*
    player orders the attacker's blockers for damage assignment, so the
    attacker can no longer aim lethal damage where they please. ``combat.py``
    reads the keyword for exactly that swap.

    "Bands with other [quality]" (702.22b) is the same ability with a
    restriction on who may join, so it carries a quality filter and is
    otherwise identical.
    """
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            quality=instance.filter,
            text=instance.text or instance.name,
        ),
    )


@register("Companion")
def _companion(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.139a: companion, an ability that functions outside the game.

    Nothing in play reads it. It matters twice, and both times the card is
    outside the game with no object to carry it: before the game, when
    ``cr400_outside_game.reveal_companion`` accepts only a card with this
    ability (CR 103.2b), and during it, when the special action of CR 116.2g
    pays {3} and brings the revealed card into its owner's hand
    (``cr116_special_actions``). Those read this ability off the card, which
    is why it is built rather than left a bare word.

    CR 400.11: outside the game is not a zone, so the ability functions in
    none of the zones - once the card is in the game it is an ordinary card,
    and its companion ability does nothing (CR 702.139c).

    The quality is the deck-building condition as far as the parser reads it.
    It is carried for display only: conditions are card-specific and nothing
    checks one generically.
    """
    return (
        Ability(
            AbilityKind.STATIC,
            effects=(
                Effect(
                    EffectKind.PERMISSION,
                    targets=ObjectFilter(source_only=True),
                    keywords=("Companion",),
                    text="you may pay {3} to put this into your hand from outside the game",
                ),
            ),
            keyword=instance.name,
            quality=instance.filter,
            functions_in=frozenset(),
            text=instance.text or instance.name,
        ),
    )


@register("Mutate")
def _mutate(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.140a and CR 730: mutate is an alternative cost *plus* a merge.

    "If you cast this spell for its mutate cost, put it over or under target
    non-Human creature you own. They merge into a mutated creature."

    The merge is what makes mutate strange, and CR 730.2c is the part engines
    get wrong: the merged permanent is *the same object it was before*. It has
    not just entered the battlefield, it keeps its counters, its damage, its
    auras and its summoning sickness. So this is not "exile one and make a
    copy" - it is a copy effect in layer 1 applied to a permanent that never
    left, which is why mutating onto a creature with a +1/+1 counter keeps the
    counter.
    """
    non_human_you_own = ObjectFilter(
        types_all=CardType.CREATURE,
        subtypes_none=("Human",),
        owner=ControllerRelation.YOU,
    )
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            alternative_cost=AlternativeCost(
                cost=instance.cost or Cost(()),
                from_zone=Zone.HAND,
                keyword=instance.name,
                text=instance.text or instance.name,
            ),
            functions_in=HAND,
            text=instance.text or instance.name,
        ),
        Ability.spell(
            Effect(
                EffectKind.COPY_PERMANENT,
                targets=non_human_you_own,
                is_targeted=True,
                # CR 730.2a: the merged permanent has the characteristics of
                # its topmost component, and that is a copiable effect - so it
                # goes through the copy machinery rather than replacing the
                # object.
                duration=Duration.PERMANENT,
                text="merge with target non-Human creature you own",
            ),
            text="Mutate: put this over or under the target; they merge.",
        ),
    )


@register("Haste")
def _haste(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.10b: ignores summoning sickness.

    A bare name, and that is the whole implementation - ``can_attack`` and the
    tap-ability check ask ``has_keyword("Haste")`` directly. It needs a builder
    all the same: without one the parser produces an *unreadable* ability, the
    keyword never reaches the characteristics, and every hasty creature in the
    pool sits summoning-sick. Nothing failed, because the registry's
    hand-written table said "implemented" and no builder existed to contradict
    it.
    """
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


@register("Enchant")
def _enchant(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.5b: what this Aura may be attached to.

    The quality is load-bearing: it decides what the Aura can legally enchant
    when it enters, and CR 704.5n puts it into the graveyard if it is ever
    attached to something it does not match.
    """
    # CR 303.4b: an Aura can enchant a player; "enchant player" and "enchant
    # opponent" carry a player filter as the quality instead.
    quality = instance.filter if instance.filter is not None else instance.players
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            quality=quality,
            functions_in=frozenset({Zone.BATTLEFIELD, Zone.STACK}),
            text=instance.text or instance.name,
        ),
    )


@register("Partner", "Partner with", "Friends forever", "Choose a Background",
          "Doctor's companion")
def _partner(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.124 and the Commander variants (CR 903.3b-f).

    These are deck-construction abilities: they change how many commanders a
    deck may have, and ``decks/model.py`` enforces that. On the battlefield
    they do nothing at all, which is why a bare name is the right expansion -
    but only a *readable* one, or the commander itself parses as unreadable.
    """
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            quality=instance.filter,
            functions_in=ANY_ZONE,
            text=instance.text or instance.name,
        ),
    )


# ---------------------------------------------------------------------------
# Returning a creature to hand as an alternative cost
#
# Sneak and web-slinging are the same shape as ninjutsu - pay something and
# bounce one of your own creatures - but they are *alternative costs on a
# spell* rather than an activated ability, so the card is genuinely cast and
# everything that watches casting sees it.
# ---------------------------------------------------------------------------


def _return_creature_cost(
    cost: Cost, creature: ObjectFilter, description: str
) -> Cost:
    """Add "return a creature you control to its owner's hand" to a cost.

    Skipped when the parser already read a return component out of the
    keyword's own text, so a cost is never charged twice.
    """
    if any(c.kind is CostKind.RETURN_TO_HAND for c in cost.components):
        return cost
    return cost.with_component(
        CostComponent(
            CostKind.RETURN_TO_HAND,
            filter=creature,
            amount=Value.of(1),
            text=description,
        )
    )


@register("Web-slinging")
def _web_slinging(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.188a: web-slinging is an alternative cost (CR 601.2b, 601.2f-h).

    "Web-slinging [cost]" lets the spell be cast for that cost plus returning
    a *tapped* creature you control to its owner's hand, instead of its mana
    cost. The tapped creature is the whole restriction - it is normally one
    that has just attacked - so it belongs in the cost rather than in a
    condition: a cost that cannot be paid is what makes the option disappear
    from the list of legal casts, and CR 118.9a still allows only one
    alternative cost on the spell.

    Unlike sneak (CR 702.190a) there is no timing clause: the spell's own
    timing rules apply unchanged.
    """
    tapped_creature = ObjectFilter(
        types_all=CardType.CREATURE,
        controller=ControllerRelation.YOU,
        tapped=True,
    )
    cost = _return_creature_cost(
        instance.cost or Cost(()),
        tapped_creature,
        "return a tapped creature you control to its owner's hand",
    )
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            alternative_cost=AlternativeCost(
                cost=cost,
                from_zone=None,
                keyword=instance.name,
                text=instance.text or instance.name,
            ),
            functions_in=HAND,
            text=instance.text or instance.name,
        ),
    )


@register("Sneak")
def _sneak(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.190a: an alternative cost with a timing window of its own.

    "Sneak [cost]" is the cost, plus returning an unblocked creature you
    control to its owner's hand, and it may only be paid when you could cast
    an instant during your declare blockers step.

    Both halves are expressed where the engine already enforces them. The
    returned creature is a cost component, exactly as it is for ninjutsu
    (CR 702.49a), so the dry run in cost payment refuses the cast while there
    is nothing unblocked to return - and CR 509.1h means nothing is unblocked
    until blockers have been declared. The step itself is the alternative
    cost's condition.

    CR 702.190b - a permanent spell cast this way enters tapped and attacking
    what the returned creature was attacking - is a flag on the alternative
    cost. The spell records which alternative cost paid for it, and
    resolution reads that record, so only a sneak cast arrives attacking.
    """
    from ..kernel.enums import Step

    unblocked_attacker = ObjectFilter(
        types_all=CardType.CREATURE,
        controller=ControllerRelation.YOU,
        attacking=True,
        blocked=False,
    )
    cost = _return_creature_cost(
        instance.cost or Cost(()),
        unblocked_attacker,
        "return an unblocked creature you control to its owner's hand",
    )
    return (
        Ability(
            AbilityKind.STATIC,
            keyword=instance.name,
            alternative_cost=AlternativeCost(
                cost=cost,
                from_zone=None,
                condition=Condition(
                    kind=ConditionKind.IS_STEP,
                    players=YOU,
                    constraint=NumericConstraint.exactly(
                        int(Step.DECLARE_BLOCKERS)
                    ),
                    text="during your declare blockers step",
                ),
                instant_speed=True,
                enters_tapped_and_attacking=True,
                keyword=instance.name,
                text=instance.text or instance.name,
            ),
            functions_in=HAND,
            text=instance.text or instance.name,
        ),
    )


# ---------------------------------------------------------------------------
# Power-up
# ---------------------------------------------------------------------------


@register("Power-up")
def _power_up(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.193a: "Power-up - [Cost]: [Effect]" is an activated ability with
    two riders - a cost reduction on the turn the permanent entered, and a
    limit of one activation.

    The ability itself is ordinary, so it is built as one: the parser supplies
    the body, the keyword supplies the cost. Both riders are flags the
    activation code reads: the reduction (CR 702.193b, applied as CR 118.7
    applies any reduction by specific mana) in ``activation_mana_cost``, and
    "only once" - once for the life of the object, not once a turn - in
    ``activation_limit_reached``.
    """
    return (
        Ability(
            AbilityKind.ACTIVATED,
            effects=_body(instance),
            cost=instance.cost or Cost(()),
            only_once=True,
            reduced_by_own_mana_cost_on_entry=True,
            keyword=instance.name,
            text=instance.text or instance.name,
        ),
    )


# ---------------------------------------------------------------------------
# Paradigm
# ---------------------------------------------------------------------------


@register("Paradigm")
def _paradigm(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.192a: two spell abilities, one of which delays a repeating
    trigger that copies the spell into exile for a free cast each precombat
    main phase, and one of which exiles the spell.

    * "if this is the first time a spell you control with this spell's name
      has resolved this game" is FIRST_RESOLUTION_OF_NAME, answered from the
      game's record of resolutions, which is written after the spell's
      abilities run so the spell does not count itself;
    * "at the beginning of each of your precombat main phases for the rest of
      the game" is a repeating delayed trigger on the phase beginning;
    * "create a copy of this object in exile. You may cast the copy without
      paying its mana cost" is CR 707.12's cast-a-copy, made from the spell as
      it last existed. The copy has paradigm too, but by then the name has
      resolved before, so it starts no second stream.
    """
    from ..kernel.enums import Phase

    return (
        Ability.spell(
            Effect(
                EffectKind.CONDITIONAL,
                condition=Condition(
                    kind=ConditionKind.FIRST_RESOLUTION_OF_NAME,
                    text="if this is the first time a spell you control with "
                    "this spell's name has resolved this game",
                ),
                children=(
                    Effect(
                        EffectKind.DELAYED_TRIGGER,
                        trigger=TriggerCondition(
                            event_kinds=frozenset({EventKind.PHASE_BEGAN}),
                            players=YOU,
                            phases=frozenset({int(Phase.PRECOMBAT_MAIN)}),
                            text="at the beginning of each of your precombat "
                            "main phases",
                        ),
                        repeats=True,
                        children=(
                            Effect(
                                EffectKind.CAST_WITHOUT_PAYING,
                                targets=SOURCE_ONLY,
                                zone=Zone.EXILE,
                                cast_a_copy=True,
                                text="create a copy of this object in exile; "
                                "you may cast the copy without paying its mana cost",
                            ),
                        ),
                        text="each of your precombat main phases, a free copy",
                    ),
                ),
            ),
            Effect(
                EffectKind.EXILE,
                targets=SOURCE_ONLY,
                text="exile this spell",
            ),
            text=instance.text or instance.name,
        ),
    )


def _gift_effect(what: str) -> Effect | None:
    """What "the chosen player" gets for "Gift [what]" (CR 702.174a: "the [something] listed"), or
    None for a gift this doesn't know."""
    from ..kernel.enums import Color as _Color

    chosen = PlayerFilter(PlayerScope.THAT_PLAYER)

    def token(spec: TokenSpec, text: str) -> Effect:
        return Effect(EffectKind.CREATE_TOKEN, token=spec, players=chosen, amount=Value.of(1), text=text)

    if what == "a card":
        return Effect(EffectKind.DRAW, players=chosen, amount=Value.of(1), text="the chosen player draws a card")
    if what == "a food":
        return token(TokenSpec(types=CardType.ARTIFACT, subtypes=("Food",)), "the chosen player creates a Food token")
    if what == "a treasure":
        return token(TokenSpec(types=CardType.ARTIFACT, subtypes=("Treasure",)), "the chosen player creates a Treasure token")
    if what == "a tapped fish":
        return token(
            TokenSpec(types=CardType.CREATURE, subtypes=("Fish",), colors=_Color.BLUE,
                      power=Value.of(1), toughness=Value.of(1), enters_tapped=True),
            "the chosen player creates a tapped 1/1 blue Fish creature token",
        )
    if what == "an octopus":
        return token(
            TokenSpec(types=CardType.CREATURE, subtypes=("Octopus",), colors=_Color.BLUE,
                      power=Value.of(8), toughness=Value.of(8)),
            "the chosen player creates an 8/8 blue Octopus creature token",
        )
    if what == "an extra turn":
        return Effect(EffectKind.EXTRA_TURN, players=chosen, amount=Value.of(1),
                      text="the chosen player takes an extra turn after this one")
    return None


@register("Gift")
def _gift(instance: KeywordInstance) -> tuple[Ability, ...]:
    """CR 702.174a-b: "As an additional cost to cast this spell, you may
    choose an opponent" (the engine's ``promiseGift`` makes the choice when
    the cost is paid), then the gift: on a permanent, "When this permanent
    enters, if its gift cost was paid, [effect]"; on an instant or sorcery,
    "If this spell's gift cost was paid, [effect]", before the spell's other
    abilities (the keyword line comes first). The effect is
    given inside GIVE_GIFT, which makes the chosen opponent "that player"
    and is the gift-given event (CR 702.174c). A gift this doesn't know
    stays the keyword's dummy."""
    (what,) = _gift_argument(instance) or ("",)
    effect = _gift_effect(what)
    if effect is None:
        return (keyword_dummy(instance),)
    give = Effect(EffectKind.GIVE_GIFT, children=(effect,), text="give the gift")
    cost = _optional_cost(instance, Cost(()))
    if instance.permanent:
        return (cost, _if_paid_enters(instance, give))
    paid = Condition(ConditionKind.WAS_KICKED, keyword="gift", text="if the gift was promised")
    spell = Ability.spell(
        Effect(EffectKind.CONDITIONAL, condition=paid, children=(give,), text="if the gift was promised, give the gift"),
        text=f"{instance.text or instance.name} (the gift)",
    )
    return (cost, spell)

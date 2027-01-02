"""Parsing the things effects act on: object filters, players, zones, counts.

``ObjectFilter`` is the most reused node in the whole IR and the hardest to
read, because a noun phrase in oracle text can carry almost any combination of
constraints: "another target nonlegendary creature you control with power 3 or
greater that's attacking". Every one of those fragments is optional, they
appear in a fixed order, and the order is the only thing that makes the phrase
unambiguous.

That order, which this module follows exactly:

    [each|all|target|another|up to N|N]
    [nonlegendary|legendary|basic|snow]
    [colour...]  [nontoken|token]
    <type or subtype>
    [you control | an opponent controls | you own]
    [with <constraint> | that's <state> | named <name>]
    [in <zone> | from <zone>]

Anything left over after that walk means the phrase was not understood, and the
whole ability fails. That is deliberate: a filter that silently drops "you
control" turns a board wipe into a one-sided one.
"""

from __future__ import annotations

import re
from contextvars import ContextVar
from dataclasses import replace

from ..rules.cr200_parts_of_a_card.cr205_typeline import active_registry
from ..rules.kernel.enums import PERMANENT_TYPES, CardType, Color, Supertype, Zone
from ..rules.kernel.query import (
    Comparison,
    ControllerRelation,
    NumericConstraint,
    ObjectFilter,
    PlayerFilter,
    PlayerScope,
    Value,
    ValueKind,
)
from .noun_clauses import more_said
from .tokens import Stream, TokenKind
from .who_did import who_did, who_is

#: Card types by the word oracle text uses. Plural and singular both appear -
#: "destroy all creatures", "target creature" - and both mean the same type.
TYPE_WORDS: dict[str, CardType] = {
    "artifact": CardType.ARTIFACT,
    "artifacts": CardType.ARTIFACT,
    "battle": CardType.BATTLE,
    "battles": CardType.BATTLE,
    "creature": CardType.CREATURE,
    "creatures": CardType.CREATURE,
    "enchantment": CardType.ENCHANTMENT,
    "enchantments": CardType.ENCHANTMENT,
    "instant": CardType.INSTANT,
    "instants": CardType.INSTANT,
    "land": CardType.LAND,
    "lands": CardType.LAND,
    "planeswalker": CardType.PLANESWALKER,
    "planeswalkers": CardType.PLANESWALKER,
    "sorcery": CardType.SORCERY,
    "sorceries": CardType.SORCERY,
    "kindred": CardType.KINDRED,
    "tribal": CardType.KINDRED,
}

COLOUR_WORDS: dict[str, Color] = {
    "white": Color.WHITE,
    "blue": Color.BLUE,
    "black": Color.BLACK,
    "red": Color.RED,
    "green": Color.GREEN,
}

SUPERTYPE_WORDS: dict[str, Supertype] = {
    "basic": Supertype.BASIC,
    "legendary": Supertype.LEGENDARY,
    "snow": Supertype.SNOW,
    "world": Supertype.WORLD,
}

ZONE_WORDS: dict[str, Zone] = {
    "battlefield": Zone.BATTLEFIELD,
    "graveyard": Zone.GRAVEYARD,
    "graveyards": Zone.GRAVEYARD,
    "hand": Zone.HAND,
    "hands": Zone.HAND,
    "library": Zone.LIBRARY,
    "libraries": Zone.LIBRARY,
    "exile": Zone.EXILE,
    "stack": Zone.STACK,
    "command": Zone.COMMAND,
}

#: The words that name a permanent generically. "Permanent" is any of the
#: permanent types, and the type filter stays empty rather than listing them,
#: because CardType.NONE means "no constraint" and that is exactly right.
#: "source" belongs here for the same reason "permanent" does: it names a
#: thing without describing it. Damage replacements ("if a source you control
#: would deal damage...") are written about sources, and without the word the
#: whole family had no subject.
GENERIC_NOUNS = (
    "permanent", "permanents", "card", "cards", "spell", "spells", "object",
    "source", "sources",
)


#: Nouns that mean "the object this ability is printed on" (CR 201.5). After
#: normalization the card's own name is already ``this``, so these are the
#: whole set.
#:
#: Exported, and deliberately the *only* copy. Three modules each kept their
#: own shorter list and they drifted: the damage clause knew "this creature"
#: and "this permanent" but not "this land", so every damage-dealing land and
#: artifact in the format failed on its own first word. A card type is not a
#: reason for a clause to stop working.
SELF_NOUNS = (
    "creature", "permanent", "artifact", "enchantment", "land", "card",
    "spell", "planeswalker", "battle", "equipment", "aura", "vehicle",
    "token", "saga", "creature's", "spacecraft", "sorcery", "instant",
    "kindred", "class", "room", "case", "emblem", "dungeon",
)

#: Backwards-compatible alias for the module's own internal uses.
_SELF_NOUNS = SELF_NOUNS

#: Nouns that name an ability on the stack. They are objects (CR 113.7) and
#: can be copied and targeted, but they are not permanents and no card type
#: describes them.
_ABILITY_NOUNS = ("ability", "abilities")


def singular(word: str) -> str | None:
    """The subtype a plural noun names, or ``None`` if it names none.

    Oracle text pluralises freely - "Goblins you control", "Attacking Ninjas",
    "Elves" - and the subtype registry holds only singulars, so every tribal
    card in the format failed on its own creature type. English is irregular
    enough that guessing one rule is wrong; the registry is the arbiter, so
    candidates are simply tried against it in order of likelihood.
    """
    registry = active_registry()
    if registry.known(word):
        return word

    candidates: list[str] = []
    if word.endswith("ies"):
        candidates.append(word[:-3] + "y")
    if word.endswith("ves"):
        candidates.extend((word[:-3] + "f", word[:-3] + "fe"))
    if word.endswith("es"):
        candidates.append(word[:-2])
    if word.endswith("s"):
        candidates.append(word[:-1])

    for candidate in candidates:
        if registry.known(candidate):
            return candidate
    return None


def _your_commander(stream: Stream) -> ObjectFilter | None:
    """"your commander", "your commanders" (CR 903.3): the commander you own.
    A zone said after it ("from the command zone") says where to look; with
    none, it is the battlefield, as for any other noun. "your commander's
    power" and "your commander card" go to the ordinary grammar."""
    mark = stream.mark()
    if not stream.accept("your"):
        return None
    if not stream.accept("commander", "commanders"):
        stream.reset(mark)
        return None
    if stream.peek().lower in ("card", "cards", "creature", "creatures", "spell", "spells"):
        stream.reset(mark)
        return None
    spec = ObjectFilter(is_commander=True, owner=ControllerRelation.YOU)
    return _zone(stream, spec)


def parse_object_filter(stream: Stream) -> ObjectFilter | None:
    """Read a noun phrase. Returns ``None`` and rewinds if it is not one."""
    special = _self_or_attached(stream)
    if special is not None:
        return special

    library = _top_of_library(stream)
    if library is not None:
        return library

    mark = stream.mark()
    spec = ObjectFilter()

    commander = _your_commander(stream)
    if commander is not None:
        return commander

    spec, _targeted, count, up_to = _quantifier(stream, spec)
    spec = _qualifiers(stream, spec)

    # Nouns and type alternatives interleave: "instant or sorcery spell" is a
    # noun, a disjunction, and then the *head* noun. Running each once left
    # "spell" and "card" stranded on two of the commonest templates in the
    # language, which failed the whole ability every time.
    several = _spells_and_abilities(stream, spec)
    if several is not None:
        return _ownership(stream, several)
    ability = _ability_noun(stream, spec)
    if ability is not None:
        return _from_a_source(stream, _ownership(stream, ability))

    saw_noun = False
    first = True
    while True:
        # A type list crosses commas - "artifact, creature, or land" - and
        # the alternatives pass below reads it inside a single iteration.
        # What must not cross is the search for a *second* head noun: doing
        # so let "six or more lands, lands you control have ..." read the
        # subject of the next clause as part of this noun phrase, and the
        # condition swallowed half the sentence.
        if not first and stream.peek().text == ",":
            break
        first = False
        # Alternatives that name types ("Saga or enchantment"): a type word
        # after them is ambiguous. Alternatives of qualifiers only
        # ("attacking or blocking", "historic") are qualified by it whole.
        had_alternatives = any(
            alt.types_all or alt.types_any or alt.subtypes_all or alt.subtypes_any or alt.supertypes_all
            for alt in spec.any_of
        ) and not _historic(spec.any_of)
        spec, saw = _noun(stream, spec)
        saw_noun = saw_noun or saw
        if had_alternatives and (spec.types_all or spec.subtypes_all):
            # "Saga or enchantment *creature*": a type word after a mixed
            # list may qualify every alternative or only the last one ("a
            # Saga, or an enchantment creature"), and the two read
            # differently. Left unread rather than guessed.
            stream.reset(mark)
            return None
        before = stream.mark()
        spec = _alternatives(stream, spec)
        if spec.any_of and not had_alternatives:
            # "another creature or a Blood *token*": a qualifier after a
            # mixed list may belong to the last alternative only. Read with
            # nothing after it but a head noun, or not at all.
            qualified = _qualifiers(stream, spec)
            if qualified != spec:
                stream.reset(mark)
                return None
        # "creature tokens you control", "artifact creature tokens" - English
        # puts the qualifier after the head noun as readily as before it, and
        # running the qualifier pass only once, up front, stranded every one
        # of them.
        spec = _qualifiers(stream, spec)
        if not saw and stream.mark() == before:
            break

    # "token" is both an adjective and a noun - "token creature you control"
    # and "for each token you control" - and the qualifier pass eats it either
    # way. When nothing else followed it, it *was* the noun.
    if not saw_noun and (spec.is_token or (spec.any_of and spec.any_of[0].is_token)):
        saw_noun = True

    if not saw_noun:
        stream.reset(mark)
        return None

    # "target player or planeswalker" - a disjunction spanning a player and an
    # object type. CR 115.4 already models that on the filter, so the player
    # half is a flag rather than a second filter.
    look = stream.mark()
    if stream.accept("or"):
        if stream.accept("player", "players", "opponent", "opponents"):
            spec = replace(spec, includes_players=True)
        else:
            stream.reset(look)
    spec = _ownership(stream, spec)
    # "a creature card *from among them*" - the pile the resolution is
    # holding: the cards an earlier "look at the top N" or "reveal the top N"
    # set aside, and only those not yet dealt with. It was read as the plain
    # pronoun, which the engine answers with *everything* remembered and no
    # filter at all, so "a creature card from among them" took every card.
    # "... the number of lands you control *from among them*" is about the
    # card the number describes: nobody controls cards in a pile (CR 109.4).
    if spec.controller is ControllerRelation.ANY and pile_phrase(stream):
        spec = replace(spec, from_pile=True)

    # "Creatures you control *of the chosen type*", "permanents of that
    # type", "creatures that aren't of the chosen type" - a reference to the
    # choice the permanent made as it entered, which it records.
    if stream.accept_phrase("that aren't of the chosen type") or stream.accept_phrase(
        "that isn't of the chosen type"
    ):
        spec = replace(spec, not_of_chosen_type=True)
    elif stream.accept_phrase("of the chosen type") or stream.accept_phrase(
        "of that type"
    ):
        spec = replace(spec, of_chosen_type=True)
    elif (
        stream.accept_phrase("of the chosen color")
        or stream.accept_phrase("of the chosen colour")
        or stream.accept_phrase("of that color")
        or stream.accept_phrase("of that colour")
    ):
        spec = replace(spec, of_chosen_color=True)

    # "with mana cost {0} or {1}" - the printed cost rather than its value.
    # Read as a mana-value constraint only when every symbol is generic,
    # where the two questions have the same answer; a coloured cost is a
    # different question and is left unread rather than approximated.
    spec = _printed_mana_cost(stream, spec)
    spec = _basic_land_type(stream, spec)
    spec = _in_a_players_zone(stream, spec)
    spec = _whole_phrase_disjunction(stream, spec)
    stream.accept_phrase("of the chosen color")
    stream.accept_phrase("of the chosen colour")

    # "each creature destroyed this way", "the cards exiled this way" - the
    # participle names what this very resolution did to them, which the
    # resolution already remembers. It is the same phrase whatever the verb,
    # so it is read here rather than in each clause that can precede one.
    spec = _put_into_a_graveyard_this_way(stream, spec) or spec
    look = stream.mark()
    # "cards *they* exiled this way", "cards *you* exiled this way" - the
    # relative clause names its own subject, which sits between the noun and
    # the participle.
    theirs = stream.at("they")
    stream.accept("they", "you", "it", "he", "she")
    participle = stream.peek()
    if participle.kind is TokenKind.WORD and participle.lower.endswith("ed"):
        stream.next()
        # "each card exiled *from their hand* this way" (Test of Talents)
        hand = participle.lower == "exiled" and stream.accept_phrase("from their hand")
        if participle.lower == "exiled" and participle is stream.tokens[look] and _with_the_source(stream):
            spec = _linked(spec)
            if spec is None:
                return None
        elif hand and stream.accept_phrase("this way"):
            spec = replace(spec, remembered=True, this_way="exiled from hand")
        elif hand:
            stream.reset(look)
        elif stream.accept_phrase("this way"):
            # "All creature cards *revealed* this way" are the pile a reveal
            # set aside - a set to choose from with a filter, not a pronoun.
            if participle.lower == "revealed":
                spec = replace(spec, from_pile=True, this_way="revealed")
                if theirs:  # "for each card *they* revealed this way" (Kamahl's Summons)
                    spec = replace(spec, owner=ControllerRelation.SPECIFIC)
            else:
                spec = replace(spec, remembered=True, this_way=participle.lower)
                if theirs and participle.lower == "discarded":
                    # "3 minus the number of cards they discarded this way"
                    # (Mind Bomb): each player's own.
                    spec = replace(spec, owner=ControllerRelation.SPECIFIC)
        else:
            stream.reset(look)
    else:
        stream.reset(look)
    # Constraints and zones interleave: "creature *on the battlefield* with
    # mana value 3 or less" writes the zone in the middle. Running each once
    # left the trailing constraint stranded - the same shape as the noun and
    # disjunction interleaving above.
    unconstrained = spec
    while True:
        before = stream.mark()
        spec = _constraints(stream, spec)
        spec = _at_random(stream, spec)
        spec = _zone(stream, spec)
        if stream.at("exiled") and stream.mark() != look:
            # "creature card with mana value X exiled with this"
            at = stream.mark()
            stream.next()
            if _with_the_source(stream):
                spec = _linked(spec)
                if spec is None:
                    return None
            else:
                stream.reset(at)
        if stream.mark() == before:
            break
    spec = _said_of_the_creature(unconstrained, spec)
    # "a creature card with power 3 or less *from among them*" - the pile
    # phrase follows the constraints as often as it precedes them.
    if not spec.from_pile and spec.controller is ControllerRelation.ANY and pile_phrase(stream):
        spec = replace(spec, from_pile=True)

    if count is not None:
        spec = replace(spec, count=Value.of(count), up_to=up_to)
    elif up_to:
        # "any number of" - see ``_quantifier``.
        spec = replace(spec, up_to=True)
    if spec.together == ONE_GRAVEYARD and spec.count in (None, Value.of(1)) and spec.owner is ControllerRelation.OPPONENT:
        spec = replace(spec, together="")  # one card is in one graveyard
    return spec


def _said_of_the_creature(before: ObjectFilter, spec: ObjectFilter) -> ObjectFilter:
    """"Destroy target artifact, enchantment, or creature *with flying*"
    (Broken Wings), "... or creature *with power 4 or greater*" (Exorcise):
    flying, power and toughness are a creature's, so they ask that of the
    creature alone. "Artifact or creature with mana value 3 or less" asks it
    of either."""
    others = before.types_any & ~CardType.CREATURE
    if not others or others == before.types_any or spec.types_any != before.types_any or spec.any_of:
        return spec
    of_creatures = {
        name: getattr(spec, name)
        for name in ("has_keyword", "lacks_keyword", "power", "toughness")
        if getattr(spec, name) != getattr(before, name)
    }
    if not of_creatures:
        return spec
    creature = ObjectFilter(types_all=CardType.CREATURE, zones=frozenset(), **of_creatures)
    return replace(
        spec,
        types_any=CardType.NONE,
        any_of=(ObjectFilter(types_any=others, zones=frozenset()), creature),
        **{name: getattr(before, name) for name in of_creatures},
    )


def _at_random(stream: Stream, spec: ObjectFilter) -> ObjectFilter:
    """"(a creature card) *at random* from your graveyard", "a card from your
    graveyard *at random*". Not "discards a card at random", whose card says
    no zone: there the instruction itself says how it is chosen."""
    if stream.at_phrase("at random") and (
        stream.peek(2).lower in ("from", "in", "exiled")
        or spec.zones != frozenset({Zone.BATTLEFIELD})
        or stream.tokens[stream.mark() - 1].lower not in ("card", "cards", "one", "two", "them")
    ):
        stream.next()
        stream.next()
        return replace(spec, at_random=True)
    return spec


#: Whom an attacker attacks (``ObjectFilter.attacks``), longest first.
_ATTACKED = (
    ("you or a planeswalker you control", "you or yours"),
    ("you or planeswalkers you control", "you or yours"),
    ("you and/or planeswalkers you control", "you or yours"),
    ("you", "you"),
    ("a planeswalker you control", "yours"),
    ("your opponents and/or planeswalkers they control", "opponents or theirs"),
    ("your opponents", "opponents"),
    ("one of your opponents", "opponents"),
    ("an opponent", "opponents"),
    ("that player or a planeswalker they control", "that player or theirs"),
    ("that player", "that player"),
)
#: Which creature a blocker blocks (``ObjectFilter.blocks``).
_BLOCKED = (
    ("this creature", "this"),
    ("this", "this"),
    ("it", "it"),
    ("that creature", "it"),
    ("equipped creature", "host"),
    ("enchanted creature", "host"),
)


def _in_combat_with(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """"(creatures) attacking you", "(target creature) blocking it" (CR 508.6,
    509.1h). Not "attacking creatures you control", which says nothing of it."""
    mark = stream.mark()
    if stream.accept("attacking"):
        for words, whom in _ATTACKED:
            if stream.accept_phrase(words):
                return replace(spec, attacking=True, attacks=whom)
    elif stream.accept("blocking"):
        for words, whom in _BLOCKED:
            if stream.accept_phrase(words):
                return replace(spec, blocking=True, blocks=whom)
    stream.reset(mark)
    return None


#: ``ObjectFilter.together`` of "from a single graveyard": all of them from one
#: player's (CR 601.2c). Kept only where targets are chosen.
ONE_GRAVEYARD = "one graveyard"


def _linked(spec: ObjectFilter) -> ObjectFilter | None:
    """What this object's linked ability exiled (CR 607.2a). "Each *other*
    card exiled with this" (Mimic Vat) is other than the card just exiled,
    which isn't this, and is left unread."""
    if spec.other_than_source:
        return None
    return replace(spec, linked_to_source=True, zones=frozenset({Zone.EXILE}))


def _with_the_source(stream: Stream) -> bool:
    """"(cards exiled) with this artifact", "with it"."""
    mark = stream.mark()
    if stream.accept("with"):
        if stream.accept("this"):
            stream.accept(*_SELF_NOUNS)
        elif not stream.accept("it"):
            stream.reset(mark)
            return False
        if not stream.at_phrase("this turn"):
            return True
    stream.reset(mark)
    return False


def chosen_count(spec: ObjectFilter) -> bool:
    """Whether a noun phrase said "any number of" (CR 107.1c): no count, and
    the player picks how many. A reader that turns the phrase into a fixed
    amount - a cost, a discard - has to refuse it rather than pick one."""
    return spec.count is None and spec.up_to


#: The ways oracle text names the pile a look, a reveal or a mill has just
#: set aside (``ObjectFilter.from_pile``).
_PILE_PHRASES = (
    "from among them",
    "from among those cards",
    "from among the revealed cards",
    "from among cards revealed this way",
    "from among the cards revealed this way",
    "from among the milled cards",
    "from among the cards milled this way",
)


def pile_phrase(stream: Stream) -> bool:
    """Consume "from among them" or one of its spellings."""
    return any(stream.accept_phrase(phrase) for phrase in _PILE_PHRASES)


def _the_one_spoken_of(stream: Stream) -> ObjectFilter | None:
    """"Sacrifice *the creature* at the beginning of the next end step."
    (Sneak Attack), "counter *the spell*" (Split Decision): the one just named,
    said without "that". Not "the creature with the least power", nor "the
    creature you chose", which go on to say which."""
    noun = stream.peek(1).lower
    if not stream.at("the") or noun not in ("creature", "spell", "permanent", "artifact", "land"):
        return None
    after = stream.peek(2)
    if after.kind is TokenKind.WORD and after.lower not in _AFTER_THE_ONE_SPOKEN_OF:
        return None
    before = [token.lower for token in stream.tokens[: stream.pos]]
    named = [i for i, word in enumerate(before) if word == noun]
    if not named:
        return None
    if named[-1] > 0 and before[named[-1] - 1] in ("equipped", "enchanted"):
        words = Stream(stream.tokens[named[-1] - 1 : named[-1] + 1])
        host = _self_or_attached(words)
        if host is None or not words.done:
            return None
    else:
        host = ObjectFilter(remembered=True, zones=frozenset({Zone.STACK})) if noun == "spell" else ObjectFilter(remembered=True)
    stream.next()
    stream.next()
    return host


#: What can follow "the creature" when nothing more is said of which one.
_AFTER_THE_ONE_SPOKEN_OF = frozenset(
    """at and or for until during gets gains loses becomes has doesn't can't deals instead attacks blocks isn't is to from onto under""".split()
)


def _self_or_attached(stream: Stream) -> ObjectFilter | None:
    """"this creature", "enchanted creature", "equipped creature".

    Three phrases that name an object without describing it. "This" is the
    source (CR 201.5). "Enchanted" and "equipped" are the permanent this Aura
    or Equipment is attached to (CR 702.5, 702.6) - which is a different object
    from the source, and confusing the two is how an Aura ends up buffing
    itself.
    """
    mark = stream.mark()

    if stream.accept("this"):
        stream.accept(*_SELF_NOUNS)
        return ObjectFilter(source_only=True)

    # Pronouns. "It gains flying", "put a counter on it", "sacrifice them".
    # The referent is whatever the resolution last acted on, which is usually
    # *not* the source - "Destroy target creature. Its controller loses 2
    # life" means the target's controller. So this is its own filter kind,
    # answered from the resolution's memory rather than from the source.
    if stream.accept("it", "them", "they") or stream.accept_phrase("each of them"):
        return ObjectFilter(remembered=True)
    if getattr(stream, "blocker_is_trigger_source", False) and (
        stream.accept_phrase("that creature") or stream.accept_phrase("the blocking creature")
    ):
        # "Whenever this creature becomes blocked by a creature, destroy
        # that creature": the blocker, which the BECOMES_BLOCKED_BY event
        # carries as its source (CR 509.3d).
        return ObjectFilter(trigger_source=True)
    if stream.accept_phrase("that creature") or stream.accept_phrase("that permanent"):
        return ObjectFilter(remembered=True)
    if stream.accept_phrase("the amassed army") or stream.accept_phrase("the army you amassed"):
        return ObjectFilter(remembered=True)  # CR 701.47c
    if stream.accept_phrase("that card") or stream.accept_phrase("those cards"):
        return ObjectFilter(remembered=True)
    if getattr(stream, "spell_is_trigger_source", False) and (
        stream.accept_phrase("that spell or ability")
        or stream.accept_phrase("that spell")
        or stream.accept_phrase("that ability")
    ):
        return ObjectFilter(trigger_source=True, zones=frozenset({Zone.STACK}))
    named = _the_one_spoken_of(stream)
    if named is not None:
        return named
    if stream.accept_phrase("that spell") or stream.accept_phrase("those spells"):
        # A spell lives on the stack, and the pronoun refers to the one the
        # trigger fired on - so the zone matters as much as the reference.
        return ObjectFilter(remembered=True, zones=frozenset({Zone.STACK}))
    if stream.accept_phrase("that player") or stream.accept_phrase("that opponent"):
        return None  # A player, not an object; the player parser handles it.

    # References back to something the resolution produced a moment ago.
    # "Copy the exiled card. You may cast *the copy*" is one sentence
    # referring to the object the sentence before it made, which is exactly
    # what the remembered reference is for.
    if stream.accept_phrase("the exiled card") or stream.accept_phrase(
        "the exiled cards"
    ):
        return ObjectFilter(remembered=True, zones=frozenset({Zone.EXILE}))
    if stream.accept_phrase("the copy") or stream.accept_phrase("the copies"):
        return ObjectFilter(remembered=True, zones=frozenset({Zone.STACK}))
    if stream.accept_phrase("that token") or stream.accept_phrase("those tokens"):
        return ObjectFilter(remembered=True)
    if stream.at("the") and stream.peek(1).lower in ("token", "tokens") and any(
        token.lower in ("token", "tokens") for token in stream.tokens[: stream.pos]
    ):
        # "Create a token ... . Exile *the token* at end of combat." With none
        # made before it in this ability it's one another ability made (Dance
        # of Many), which isn't read here.
        stream.next()
        stream.next()
        return ObjectFilter(remembered=True)
    if getattr(stream, "pair_context", False) and (
        stream.accept_phrase("both creatures") or stream.accept_phrase("each of those creatures")
    ):
        # Soulbond (CR 702.95b): this creature and the one it's paired with.
        return ObjectFilter(in_pair_with_source=True)

    how = stream.peek().lower
    if stream.accept("enchanted", "equipped", "fortified"):
        if stream.done or stream.peek().text in (".", ",", ";"):
            # "If it's equipped," "as long as it's enchanted.": what it is,
            # by anything (CR 301.5, 303.4), not by this object.
            by = {"enchanted": "Aura", "equipped": "Equipment", "fortified": "Fortification"}[how]
            return ObjectFilter(has_attached=ObjectFilter(subtypes_any=(by,)))
        # "Equipped creature" is the permanent this Equipment is attached
        # *to* - which, from that permanent's point of view, is the one with
        # this Equipment among its attachments.
        #
        # It was written the other way round: ``attached_to`` asks "is this
        # object attached to the source", which is true of the Equipment and
        # false of the creature. So the filter matched nothing and every
        # static ability on every Aura and Equipment in the format was inert
        # - the text was read, the opcode was right, and it applied to no
        # object at all.
        if not stream.accept(*_SELF_NOUNS):
            # "enchanted Forest" (Utopia Sprawl): a subtype as the noun. It
            # names what the Aura can enchant, which the attachment already
            # settles, so it narrows nothing here.
            from ..rules.cr200_parts_of_a_card.cr205_typeline import active_registry

            word = stream.peek()
            if word.kind is TokenKind.WORD and word.text[:1].isupper() and active_registry().types_for(word.text):
                stream.next()
        return ObjectFilter(has_attached=ObjectFilter(source_only=True))

    stream.reset(mark)
    return None


def parse_description(stream: Stream) -> ObjectFilter | None:
    """A description with no head noun: "blue", "tapped", "legendary".

    ``parse_object_filter`` insists on a noun, which is right for a target -
    "destroy target blue" is not a card - but wrong for a test about a known
    object, where "if it's blue" names no noun because it does not need to.
    """
    mark = stream.mark()
    spec = _qualifiers(stream, ObjectFilter())
    if stream.mark() == mark:
        return None
    return spec


#: Verbs after "two target creatures each ...".
_PLURAL_VERBS = frozenset({"get", "gain", "have", "lose", "become", "can't", "deal"})


def parse_target(stream: Stream) -> tuple[ObjectFilter | None, bool]:
    """A noun phrase, plus whether it said "target" (CR 115.1).

    Also reads the player-first disjunction, "target player or planeswalker":
    the object grammar cannot start on the word "player", so without this the
    phrase failed on the "or".

    Targeting is not a property of the noun - it is a property of the *effect*,
    which is why it comes back separately rather than being folded into the
    filter. An effect that targets is checked twice, on announcement and on
    resolution (CR 608.2b), and one that does not is checked once.
    """
    mark = stream.mark()
    if stream.chosen is not None and stream.accept_phrase("the chosen"):
        # "Choose two target creature cards ... return *the chosen cards*".
        if stream.accept("card", "cards", "creature", "creatures", "permanent", "permanents", "artifacts", "lands"):
            return stream.chosen, True
        stream.reset(mark)
    targeted = _peek_targeted(stream)
    spec = parse_object_filter(stream)
    if spec is not None:
        if targeted:
            if spec.attached_to is not None and spec.attached_to.remembered:
                stream.reset(mark)
                return None, False  # "target Equipment attached to that creature": chosen before "that creature" is known
            spec = _that_targets(stream, _and_all_others(stream, _targets_together(stream, spec)))
        elif spec.has_attached is not None or spec.source_only or spec.remembered:
            spec = _and_all_others(stream, spec)  # "enchanted creature and all Auras attached to it"
        # "Up to two target creatures *each* get +1/+1": what all of them do.
        if (spec.count is not None or spec.up_to) and stream.at("each") and stream.peek(1).lower in _PLURAL_VERBS:
            stream.next()
        return spec, targeted

    stream.reset(mark)
    player_first = _player_or_object(stream)
    if player_first is not None:
        return player_first, targeted

    stream.reset(mark)
    return None, False


#: Where "put there ... this turn" says it came from, and the engine's word.
_CAME_FROM = (
    ("from the battlefield", " from the battlefield"),
    ("from your library", " from library"),
    ("from their library", " from library"),
    ("from libraries", " from library"),
    ("from anywhere other than the battlefield", " from elsewhere"),
    ("from anywhere", ""),
    ("", ""),
)


def _came_this_turn(stream: Stream) -> str:
    """"(card in your graveyard) *that was put there from the battlefield
    this turn*", "... that was milled this turn": the ``designated`` word."""
    mark = stream.mark()
    if not (stream.accept_phrase("that was") or stream.accept_phrase("that were")):
        return ""
    if stream.accept("milled", "discarded"):
        how = stream.tokens[stream.pos - 1].lower
        if stream.accept_phrase("this turn"):
            return f"{how} this turn"
    elif stream.accept_phrase("put there"):
        for words, said in _CAME_FROM:
            if (not words or stream.accept_phrase(words)) and stream.accept_phrase("this turn"):
                return f"put there{said} this turn"
    stream.reset(mark)
    return ""


def _that_targets(stream: Stream, spec: ObjectFilter) -> ObjectFilter:
    """"(counter target spell) *that targets a creature you control*",
    "(target spell) *or ability that targets you or a permanent you
    control*": one of its targets, as chosen (CR 115.1), is such a player or
    object. "That targets *only* this creature" is CR 115.9c. Unread, and
    nothing consumed, where it can't be said."""
    if spec.zones != frozenset({Zone.STACK}):
        return spec
    if stream.accept_phrase("with a single target"):
        return replace(spec, targets_only=True)  # CR 115.9a
    mark = stream.mark()
    asked = spec
    if spec.is_ability is False and stream.at_phrase("or ability that targets"):
        stream.next()
        stream.next()
        asked = replace(spec, is_ability=None)
    if not stream.accept_phrase("that targets"):
        stream.reset(mark)
        return spec
    only = bool(stream.accept("only"))
    if only and stream.accept_phrase("a single"):
        # "a single creature" is "a creature", the "only" having said the rest.
        inner = Stream.of("a " + " ".join(t.text for t in stream.tokens[stream.mark() :]))
        wanted = parse_object_filter(inner)
        stream.reset(stream.mark() + inner.mark() - 1)
    else:
        player = None
        if stream.accept("you"):
            player = PlayerFilter(scope=PlayerScope.YOU)
        elif stream.accept_phrase("a player"):
            player = PlayerFilter(scope=PlayerScope.EACH_PLAYER)
        if player is not None:
            if only:
                stream.reset(mark)
                return spec
            if not stream.accept("or"):
                return replace(asked, targets_player=player)
        wanted = parse_object_filter(stream)
        if player is not None:
            if wanted is None or wanted.includes_players or asked.any_of or wanted.count is None or wanted.up_to:
                stream.reset(mark)
                return spec
            return replace(
                asked,
                any_of=(
                    ObjectFilter(targets_player=player, zones=frozenset()),
                    ObjectFilter(targets_matching=replace(wanted, count=None), zones=frozenset()),
                ),
            )
    if (
        wanted is None
        or wanted.includes_players
        or wanted.remembered
        or wanted.up_to
        or (wanted.count is None and not wanted.source_only)
        or stream.at("or", "and", "with", "that")
    ):
        stream.reset(mark)
        return spec
    return replace(asked, targets_matching=replace(wanted, count=None), targets_only=only)


_TOGETHER_AS_TARGETS = (
    ("controlled by different players", "different controllers"),
    ("with different names", "different names"),
    ("with different mana values", "different mana values"),
    ("that share a creature type", "share a creature type"),
    ("that share a card type", "share a card type"),
    ("that share a permanent type", "share a card type"),
)


def _targets_together(stream: Stream, spec: ObjectFilter) -> ObjectFilter:
    """"Two target creatures *controlled by different players*", "up to six
    target creature cards *with different names* from your graveyard": what
    the targets must be as a group (CR 601.2c)."""
    several = spec.count is not None and spec.count != Value.of(1) or spec.count is None and spec.up_to
    if not several or spec.together:
        return spec
    for words, together in _TOGETHER_AS_TARGETS:
        if stream.accept_phrase(words):
            return replace(_zone(stream, spec), together=together)
    return spec


def _and_all_others(stream: Stream, spec: ObjectFilter) -> ObjectFilter:
    """"target creature *and all other creatures with the same name as that
    creature*": found with the target as the effect happens, and one event
    with it. Only what is described by the target; "target creature and each
    other creature" and the like are other readers'."""
    mark = stream.mark()
    if not (stream.accept("and") and stream.accept("all", "each")):
        stream.reset(mark)
        return spec
    stream.beside_a_target = True  # "all other creatures its controller controls": the target's
    try:
        others = parse_object_filter(stream)
    finally:
        stream.beside_a_target = False
    of_it = others is not None and others.attached_to is not None and others.attached_to.remembered
    if others is None or others.shares_none or not (of_it or any(o.remembered for o in others.shares_with)):
        stream.reset(mark)
        return spec
    return replace(spec, and_all=replace(others, other_than_source=False, count=None, up_to=False))


def _player_or_object(stream: Stream) -> ObjectFilter | None:
    """"target player or planeswalker" - a player named before the object.

    CR 115.4 models "or player" as a flag on the object filter, so the two
    halves collapse into one filter whichever order the card writes them.
    """
    mark = stream.mark()
    players, _ = parse_player_filter(stream)
    if players is None:
        stream.reset(mark)
        return None
    if not stream.accept("or"):
        stream.reset(mark)
        return None
    if players.scope not in (
        PlayerScope.TARGET_PLAYER,
        PlayerScope.TARGET_OPPONENT,
        PlayerScope.EACH_PLAYER,
    ):
        # "that player or a planeswalker that player controls": the flag
        # below means *any* player, so a named one would be lost - Curse of
        # the Pierced Heart could hit its own controller. Not read.
        stream.reset(mark)
        return None

    spec = parse_object_filter(stream)
    if spec is None:
        stream.reset(mark)
        return None
    return replace(spec, includes_players=True)


def _another_target_ahead(stream: Stream) -> bool:
    """Whether "[and] [up to one] [other] target ..." comes next."""
    mark = stream.mark()
    stream.accept("and")
    if stream.accept("up") and stream.accept("to"):
        stream.next()
    stream.accept("another", "other")
    found = stream.at("target")
    stream.reset(mark)
    return found


def _peek_targeted(stream: Stream) -> bool:
    """Whether the coming noun phrase is a target, without consuming it."""
    mark = stream.mark()
    found = False
    # "up to one other target creature" - target is never deeper than this.
    # "each of up to four target creatures" (Arcade Cabinet) is one word
    # deeper, and "of" has to be skipped too, or the target is lost.
    # So has "each of up to two other target creatures".
    for _ in range(9):
        token = stream.peek()
        if token.kind is TokenKind.END:
            break
        if token.lower == "target":
            found = True
            break
        # "any number of target creatures" (Phyrexian Purge, Scapegoat; F90):
        # "number" after "any" was not skipped, so they read untargeted.
        # "X target creatures", "one or two target creatures", "one, two, or
        # three target creatures", "one or more target creatures" (F206).
        if token.lower in ("up", "to", "another", "other", "each", "of", "all", "any", "x", "or", "more", ",") or (
            token.lower == "that" and stream.peek(1).lower == "many"
        ) or (
            token.lower == "many" and stream.tokens[stream.mark() - 1].lower == "that"
        ) or (            token.lower in ("a", "third") and stream.tokens[mark].lower == "a" and stream.tokens[mark + 1].lower == "third"
        ) or (
            token.kind is TokenKind.NUMBER
        ) or (token.lower == "number" and stream.tokens[stream.mark() - 1].lower == "any"):
            stream.next()
            continue
        break
    stream.reset(mark)
    return found


def _ability_noun(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """"target triggered ability you control", "target activated ability from
    an artifact source".

    An ability on the stack is an object and can be copied or countered, but
    it has no card type, so the type-driven noun reader could never see one.
    "Activated or triggered ability" is any ability; a lone "activated" (CR
    113.3b), "triggered" (CR 113.3c) or "loyalty" (CR 606.2) is that kind
    only. "Mana ability" isn't read: one is never on the stack (CR 605.3b).
    """
    mark = stream.mark()
    stream.accept("a", "an", "the")
    targeted = bool(stream.accept("target"))
    kind = ""
    if not (stream.accept_phrase("activated or triggered") or stream.accept_phrase("triggered or activated")):
        kind = next((k for k in ("activated", "triggered", "loyalty") if stream.accept(k)), "")
    if stream.peek().lower not in _ABILITY_NOUNS:
        stream.reset(mark)
        return None
    stream.next()
    return replace(
        spec,
        zones=frozenset({Zone.STACK}),
        is_ability=True,
        ability_kind=kind,
        count=Value.of(1) if targeted else None,
    )


def _spells_and_abilities(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """"target *spell, activated ability, or triggered ability*" (Disallow),
    "*triggered ability or colorless spell*" (Consign to Memory): a list of
    things on the stack, an ability among them, as alternatives. Each item is
    a few words and its noun, and is read on its own."""
    mark = stream.mark()
    items: list[list[str]] = [[]]
    joined = False
    while not stream.done and len(items[-1]) < 4:
        word = stream.peek().lower
        if word not in (",", "or"):
            stream.next()
            items[-1].append(word)
            if word not in ("spell", "ability"):
                continue
            if not stream.at(",", "or"):
                break
        elif not items[-1] or items[-1][-1] not in ("spell", "ability") or joined:
            break
        look = stream.mark()
        stream.accept(",")
        joined = bool(stream.accept("or"))
        if joined or stream.peek().lower in ("activated", "triggered", "loyalty", "instant", "sorcery"):
            items.append([])
            continue
        stream.reset(look)
        break
    heads = [item[-1] if item else "" for item in items]
    if not joined or len(items) < 2 or any(h not in ("spell", "ability") for h in heads) or "ability" not in heads:
        stream.reset(mark)
        return None
    if items == [["spell"], ["ability"]]:  # "spell or ability" is anything there, and has its own reader
        stream.reset(mark)
        return None
    choices = []
    for item in items:
        alone = Stream.of("a " + " ".join(item) + " .")
        read = parse_object_filter(alone)
        if read is None or not alone.at(".") or read.zones != frozenset({Zone.STACK}):
            stream.reset(mark)
            return None
        choices.append(replace(read, count=None))
    return replace(spec, zones=frozenset({Zone.STACK}), is_ability=None, any_of=tuple(choices))


def _from_a_source(stream: Stream, spec: ObjectFilter) -> ObjectFilter:
    """"... ability you control *from an enchantment source*", "*from another
    legendary source that's not a commander*", "*from an artifact, creature,
    enchantment, or land*": what its source is (CR 113.7) - a source of any
    kind, wherever it is, or one that is such a permanent. Left where it
    stands when it isn't read whole."""
    mark = stream.mark()
    if not stream.accept("from"):
        return spec
    words = []
    while not stream.done and not stream.at(".", "source", "unless", "and", "that") and len(words) < 12:
        words.append(stream.next().text)
    anywhere = bool(stream.accept("source"))
    phrase = Stream.of(" ".join(words) + (" permanent ." if anywhere else " ."))
    origin = parse_object_filter(phrase) if words else None
    if origin is None or not phrase.at(".") or origin.includes_players or origin.remembered or origin.up_to:
        stream.reset(mark)
        return spec
    if stream.accept_phrase("that's not a commander"):
        origin = replace(origin, is_commander=False)
    origin = replace(origin, count=None, **({"zones": frozenset()} if anywhere else {}))
    return replace(spec, from_source=origin)


def _quantifier(
    stream: Stream, spec: ObjectFilter
) -> tuple[ObjectFilter, bool, int | None, bool]:
    """How many, and whether they are targets."""
    targeted = False
    count: int | None = None
    up_to = False
    at_most = False
    fewest = 0  # of a target: "one or two target creatures" takes one at least

    # "each of up to two target creatures", "each of those creatures" - the
    # quantifier that follows is the real one, so "each of" is read and then
    # the rest of this function runs as usual.
    stream.accept_phrase("each of")

    # "those creatures", "these cards" - a back-reference to what the
    # resolution just acted on, which it already remembers. Without it every
    # two-sentence effect that referred back to its own first half failed.
    if stream.accept("those", "these"):
        spec = replace(spec, remembered=True)
    else:
        # "that Equipment", "that creature" - the singular demonstrative,
        # naming one thing the sentence already mentioned. Only the plural
        # was read, so every trigger that referred back to its own subject
        # failed on the word "that".
        look = stream.mark()
        if stream.accept("that"):
            if stream.peek().kind is TokenKind.WORD:
                spec = replace(spec, remembered=True)
            else:
                stream.reset(look)

    if stream.accept("each", "all", "every"):
        pass  # No count constraint: the filter matches everything it can.
    elif stream.at("the") and _an_extreme_ahead(stream):
        stream.next()  # "the creature with the least power": one of them
        count = 1
    elif stream.accept_phrase("up to"):
        up_to = True
        count = stream.accept_number()
        if count is None and stream.accept_phrase("that many"):
            spec = replace(spec, count=Value(kind=ValueKind.EVENT_AMOUNT))  # "up to that many target creatures"
        elif count is None and stream.accept("X"):
            spec = replace(spec, count=Value(kind=ValueKind.X))  # "up to X basic land cards"
        elif count is None:
            count = 1
    elif stream.accept_phrase("any number of"):
        # A count the player picks, zero or more (CR 107.1c). It is "up to"
        # with no ceiling: no count, and ``up_to`` set - which is not "all",
        # and must not read as it.
        up_to = True
    elif stream.accept("any"):
        pass
    elif stream.accept("X"):
        # "Sacrifice X Treasures", "Exile X target creatures". X is a
        # quantity like any other; reading only literal numbers meant every
        # X-cost effect in the format failed on its own quantifier.
        spec = replace(spec, count=Value(kind=ValueKind.X))
    else:
        number = stream.accept_number()
        if number is not None:
            count = number
            # "One or two target creatures" - a range written as a choice.
            # The larger bound is what the chooser may take, and "up to" is
            # exactly that.
            look = stream.mark()
            if stream.accept(",") and stream.accept_number() is not None:
                stream.accept(",")  # "one, two, or three target creatures"
            else:
                stream.reset(look)
            if stream.accept("or"):
                higher = stream.accept_number()
                if higher is not None:
                    fewest, count = min(count, higher), max(count, higher)
                    up_to = True
                else:
                    stream.reset(look)
            else:
                stream.reset(look)
            # "three or more artifacts": the count is a floor rather than an
            # exact number. Whether that floor is compared with >= or == is
            # the asking side's business - a condition counts permanents, a
            # target choice counts choices - so the quantifier only records
            # that the phrase was there and consumes it.
            if stream.accept_phrase("or more") or stream.accept_phrase("or greater"):
                if stream.at("target") or (stream.at("other") and stream.peek(1).lower == "target"):
                    fewest, count, up_to = count, None, True
            elif stream.accept_phrase("or fewer") or stream.accept_phrase("or less"):
                at_most = True

    if stream.accept("other"):
        spec = replace(spec, other_than_source=True)
    if stream.accept("another"):
        spec = replace(spec, other_than_source=True)
        # "Sacrifice another creature" is "sacrifice a creature other than
        # this one": the article is inside the word, and it counts one just
        # as "a" does. Without the count the filter read as "all", and every
        # edict and cost that says "another" took every other creature.
        # "Another target creature" leaves the count to the targeting, as
        # "target creature" does.
        if count is None and stream.peek().lower != "target":
            count = 1
    if stream.accept("target"):
        targeted = True
        # "another target creature" and "target another creature" both occur.
        if stream.accept("another"):
            spec = replace(spec, other_than_source=True)

    # "or more" / "or fewer" change how the count is compared, not what the
    # filter matches. The comparison lives on whatever asks the question - a
    # condition, or an "up to" target choice - so it is carried out through
    # ``up_to`` and the count itself.
    if at_most:
        up_to = True
    if targeted and fewest:
        spec = replace(spec, fewest=fewest)
    return spec, targeted, count, up_to


def _colour_run(stream: Stream) -> Color:
    """"red", "red or green", "white, blue, or black" - a list of colours.

    Returned as a single mask because the filter asks "any of these", which
    is what every card using the phrase means.
    """
    found = Color.NONE
    while True:
        word = stream.peek().lower
        if word not in COLOUR_WORDS:
            break
        stream.next()
        found |= COLOUR_WORDS[word]
        look = stream.mark()
        stream.skip_punct(",")
        if not stream.accept("or", "and"):
            stream.reset(look)
            break
    return found


def _or_colours(stream: Stream) -> Color:
    """The rest of "red *or white* permanent", "white*, blue, or black*
    creature": the other colours that will do, or none, with the stream left
    where it was."""
    mark = stream.mark()
    found = Color.NONE
    while True:
        look = stream.mark()
        comma = stream.peek().text == ","
        if comma:
            stream.next()
        last = bool(stream.accept("or"))
        word = stream.peek().lower
        if not (comma or last) or word not in COLOUR_WORDS:
            stream.reset(look)
            break
        stream.next()
        found |= COLOUR_WORDS[word]
        if last:
            return found
    # A list with no "or" is not this one.
    stream.reset(mark)
    return Color.NONE


def _and_colours(stream: Stream) -> Color:
    """The rest of "a 1/1 *red*, green, and white Sand Warrior creature
    token": one token that is all of them. Only right after a token's power
    and toughness; a list of colours anywhere else says something different."""
    mark = stream.mark()
    if mark < 2 or stream.tokens[mark - 2].kind is not TokenKind.PT:
        return Color.NONE
    found = Color.NONE
    while stream.accept(","):
        last = bool(stream.accept("and"))
        colour = COLOUR_WORDS.get(stream.peek().lower)
        if colour is None:
            break
        stream.next()
        found |= colour
        if last:
            return found
    stream.reset(mark)
    return Color.NONE


def _another_negation(stream: Stream) -> bool:
    """Whether a comma and one more "non-" word come next: "nonartifact*,
    nonblack* creature" (Shriekmaw), "nonland*, nontoken* permanent",
    "non-Vampire*, non-Werewolf*, ...". Said with no conjunction, each word
    narrows the same noun. "Nonwhite, nonblue, or ..." would be a list of
    alternatives and is left alone."""
    if stream.peek().text != ",":
        return False
    word = stream.peek(1)
    lower = word.lower
    if not lower.startswith("non") or stream.peek(2).lower == "or":
        return False
    if stream.peek(2).text == "," and stream.peek(3).lower == "or":
        return False
    base = lower[3:].lstrip("-")
    return (
        base in TYPE_WORDS
        or base in SUPERTYPE_WORDS
        or base in COLOUR_WORDS
        or base in ("token", "tokens", "attacking", "blocking")
        or singular(word.text[3:].lstrip("-")) is not None
    )


def _asks_what_it_is(stream: Stream) -> bool:
    """Whether a printed "1/1" here describes what is looked for, and not what something becomes or is made."""
    return stream.peek(-1).lower in ("a", "another") and stream.peek(-2).lower in ("control", "controls", "whenever", "when")


def _qualifiers(stream: Stream, spec: ObjectFilter) -> ObjectFilter:
    """Supertypes, colours and token-ness, in any order and any number."""
    start = stream.mark()
    while True:
        if stream.mark() != start and _another_negation(stream):
            stream.skip_punct(",")
        token = stream.peek()
        word = token.lower

        negated = word.startswith("non") and len(word) > 3
        # Cards write both "nonland" and "non-Human". Stripping three
        # characters left "-human" on the hyphenated form, so no type and no
        # subtype ever matched one - and every "non-X" noun phrase in the
        # game failed.
        base = word[3:].lstrip("-") if negated else word
        # "untapped", "unblocked", "unattached" - English negates a state
        # adjective with "un-", not "non-". Only the "non-" form was handled,
        # so "an untapped creature you control" failed the whole noun phrase
        # and with it every cost and effect that used one.
        if not negated and word.startswith("un") and word[2:] in _UN_NEGATABLE:
            negated = True
            base = word[2:]

        if negated and base in TYPE_WORDS:
            # "nonartifact, nonland card" - a *conjunction* of negations,
            # which is why it has no "or" anywhere and why the disjunction
            # reader cannot have it. Each one narrows the same filter
            # (``_another_negation`` crosses the comma).
            stream.next()
            spec = replace(spec, types_none=spec.types_none | TYPE_WORDS[base])
            continue

        if base in SUPERTYPE_WORDS:
            stream.next()
            value = SUPERTYPE_WORDS[base]
            spec = (
                replace(spec, supertypes_none=spec.supertypes_none | value)
                if negated
                else replace(spec, supertypes_all=spec.supertypes_all | value)
            )
            continue

        if base in COLOUR_WORDS:
            stream.next()
            value = COLOUR_WORDS[base]
            spec = (
                replace(spec, colors_none=spec.colors_none | value)
                if negated
                else replace(spec, colors_any=spec.colors_any | value | (_or_colours(stream) or _and_colours(stream)))
            )
            continue

        if negated:
            # "non-Human", "non-Zombie" - a negated *subtype*. The affirmative
            # form is read by the noun pass, which never sees these because
            # the word is one token with the negation attached.
            # The registry holds subtypes capitalised, and the qualifier
            # pass works in lower case, so the original spelling is what has
            # to be looked up.
            subtype = singular(token.text[3:].lstrip("-"))
            if subtype is not None:
                stream.next()
                spec = replace(spec, subtypes_none=spec.subtypes_none + (subtype,))
                continue

        if base == "colorless":
            stream.next()
            spec = replace(spec, must_be_colorless=not negated)
            continue
        if base == "multicolored":
            stream.next()
            spec = replace(spec, must_be_multicolored=not negated)
            continue
        if base == "monocolored":
            stream.next()
            spec = replace(spec, must_be_monocolored=not negated)
            continue
        if base == "modified":
            # CR 701.48: a permanent with a counter on it, an Aura you
            # control attached to it, or an Equipment attached to it. The
            # first is by far the commonest and is what the filter can
            # express; the definition is one the matcher already has pieces
            # of, so it is written as "has a counter" rather than invented.
            stream.next()
            spec = replace(spec, has_counter="*")
            continue

        if base in ("suspected", "goaded", "renowned") and not negated and not spec.designated:
            stream.next()  # "suspected creatures you control" (CR 701.60b, 701.15b, 702.112b)
            spec = replace(spec, designated=base)
            continue

        if base in ("token", "tokens"):
            stream.next()
            spec = replace(spec, is_token=not negated)
            continue
        if token.kind is TokenKind.PT and re.fullmatch(r"\d+/\d+", token.text) and spec.power is None and _asks_what_it_is(stream):
            # "unless you control a 1/1 creature" (Lovestruck Beast): what it is now.
            stream.next()
            power, toughness = (Value.of(int(n)) for n in token.text.split("/"))
            spec = replace(spec, power=NumericConstraint(Comparison.EQ, power), toughness=NumericConstraint(Comparison.EQ, toughness))
            continue
        if base == "tapped":
            stream.next()
            spec = replace(spec, tapped=not negated)
            continue
        if base in ("attacking", "blocking") and not negated:
            fighting = _in_combat_with(stream, spec)
            if fighting is not None:
                return fighting
        if base == "attacking":
            stream.next()
            if not negated and not spec.any_of and stream.at_phrase("or blocking"):
                # "target attacking or blocking creature" (Steer Clear,
                # Razorgrass Ambush): either, a disjunction across fields.
                stream.accept_phrase("or blocking")
                spec = replace(
                    spec,
                    any_of=(
                        ObjectFilter(attacking=True, zones=frozenset()),
                        ObjectFilter(blocking=True, zones=frozenset()),
                    ),
                )
                continue
            spec = replace(spec, attacking=not negated)
            continue
        if base == "blocking":
            stream.next()
            spec = replace(spec, blocking=not negated)
            continue
        # "blocked" is the passive of "block" and a different constraint from
        # "blocking": an unblocked attacker is not the same as one that is not
        # blocking anything.
        if base == "blocked":
            stream.next()
            spec = replace(spec, blocked=not negated)
            continue

        return spec


#: State adjectives that oracle text negates with "un-" rather than "non-".
#: Deliberately a closed list: "unearth" and "unless" also start with "un" and
#: are not negations of anything.
_UN_NEGATABLE = frozenset({"tapped", "blocked", "blocking", "attacking"})


def _noun(stream: Stream, spec: ObjectFilter) -> tuple[ObjectFilter, bool]:
    """The head noun: a card type, a subtype, or a generic word.

    Several may appear - "artifact creature", "Goblin Warrior" - and a type
    word after a subtype is still a type word, so this loops rather than taking
    the first thing it sees.
    """
    saw = False
    while True:
        token = stream.peek()
        word = token.lower
        negated = word.startswith("non") and len(word) > 3
        base = word[3:].lstrip("-") if negated else word

        if base in TYPE_WORDS:
            stream.next()
            value = TYPE_WORDS[base]
            spec = (
                replace(spec, types_none=spec.types_none | value)
                if negated
                else replace(spec, types_all=spec.types_all | value)
            )
            saw = True
            continue

        # "a historic spell", "historic permanents you control" (the glossary's "Historic"):
        # artifacts, legendaries and Sagas, a disjunction across fields.
        if base == "historic" and not negated and not spec.any_of:
            stream.next()
            spec = replace(
                spec,
                any_of=(
                    ObjectFilter(types_all=CardType.ARTIFACT, zones=frozenset()),
                    ObjectFilter(supertypes_all=Supertype.LEGENDARY, zones=frozenset()),
                    ObjectFilter(subtypes_any=("Saga",), zones=frozenset()),
                ),
            )
            continue

        if base in ("face-down", "face-up") and not negated and spec.face_down is None:
            stream.next()  # CR 708.2, 110.5
            spec = replace(spec, face_down=base == "face-down")
            continue

        # "an outlaw you control", "target non-outlaw creature", "outlaw creature cards"
        if base in ("outlaw", "outlaws") and not spec.subtypes_any:
            stream.next()
            spec = replace(spec, subtypes_none=(*spec.subtypes_none, *_OUTLAWS)) if negated else replace(spec, subtypes_any=_OUTLAWS)
            saw = True
            continue

        # "a commander", "your commanders" (CR 903.3). A designation rather
        # than a card type, which is why it is not in TYPE_WORDS - but it is
        # the head noun of the phrase and without it the free-spell cycle,
        # among the most played cards in the format, had no subject at all.
        if base in ("commander", "commanders"):
            stream.next()
            spec = replace(spec, is_commander=not negated)
            saw = True
            continue

        if base in GENERIC_NOUNS:
            stream.next()
            if base in ("permanent", "permanents") and (
                negated or stream.peek().lower in ("spell", "spells", "card", "cards")
            ):
                # "permanent spell", "permanent card", "nonpermanent spell":
                # off the battlefield "permanent" is a constraint - one of the
                # permanent types (CR 110.4a) - and not a bare noun. Dropped,
                # Codie's "you can't cast permanent spells" forbade every spell
                # and "whenever you cast a nonpermanent spell" fired on all.
                if negated:
                    spec = replace(spec, types_none=spec.types_none | PERMANENT_TYPES)
                elif spec.types_any == CardType.NONE:
                    spec = replace(spec, types_any=PERMANENT_TYPES)
                saw = True
                continue
            if base in ("spell", "spells"):
                # CR 112.1: a spell, not an ability on the stack (CR 113.7).
                # Without it Counterspell could counter a triggered ability.
                spec = replace(spec, zones=frozenset({Zone.STACK}), is_ability=False)
            elif base in ("card", "cards") and spec.zones == frozenset(
                {Zone.BATTLEFIELD}
            ):
                # A "card" is not on the battlefield (CR 109.1) - permanents
                # there are permanents. The zone is settled later by an
                # explicit "in your graveyard" if there is one.
                spec = replace(spec, zones=frozenset())
            saw = True
            continue

        # Subtypes are capitalised in oracle text, which is the only reliable
        # signal that "Forest" is a land type and not the English word.
        if token.kind is TokenKind.WORD and token.text[:1].isupper():
            name = singular(token.text)
            if name is not None:
                stream.next()
                spec = replace(spec, subtypes_all=(*spec.subtypes_all, name))
                saw = True
                continue

        return spec, saw


#: CR 700.12: an outlaw has one of these creature types.
_OUTLAWS = ("Assassin", "Mercenary", "Pirate", "Rogue", "Warlock")


def _alternatives(stream: Stream, spec: ObjectFilter) -> ObjectFilter:
    """"artifact or creature", "artifact, creature, or enchantment".

    A list of alternatives is a *disjunction* of types, which is ``types_any``
    rather than ``types_all`` - and the difference is the whole clause. Read as
    a conjunction it would match only objects that are both, which is almost
    nothing.
    """
    mark = stream.mark()
    entry = spec
    collected = spec.types_all
    subtypes = list(spec.subtypes_all)
    matched = False
    # An Oxford list spells its conjunction once, before the last item, so a
    # comma alone has to be allowed to continue it. But a comma *without* any
    # conjunction anywhere is not a list at all - it is the end of this noun
    # phrase and the start of the next clause, and reading it as a list let
    # "six or more lands, lands you control have ..." swallow the subject of
    # the sentence it was a condition on. The state before the first
    # comma-only step is kept so it can be undone if no conjunction arrives.
    joined_once = False
    before_comma: tuple | None = None
    # Each later alternative with its own qualifiers ("artifact cards and
    # *red* creature cards"): pooled onto the whole phrase, "red" made the
    # artifacts red too (F17, Tannuk). Kept per alternative instead, and
    # used when any later alternative has a qualifier of its own.
    alternatives: list[ObjectFilter] = []
    late_qualified = False

    while True:
        look = stream.mark()
        # A qualifier read on an alternative that turns out not to be one
        # ("artifact spells and *colorless* spells", whose second half is a
        # whole phrase) must not stay on the filter.
        spec_at_look = spec
        # A comma alone continues the list: "artifact, enchantment, or
        # planeswalker" spells "or" once, before the last item only. Requiring
        # a conjunction at every step stopped dead at the first comma, which
        # is how one of the commonest templates in the language failed.
        comma = False
        if stream.peek().text == ",":
            stream.skip_punct(",")
            comma = True
        # "and", "or", and Scryfall's "and/or" all mean the same thing here:
        # an object matching any of the listed types qualifies. "Instant and
        # sorcery cards" is not asking for a card that is both.
        if stream.at("and") and (
            stream.peek(1).lower in ("a", "an")
            # Scryfall's "and/or" before a second determiner: "a creature
            # card and/or a land card" is two noun phrases too.
            or (stream.peek(1).lower == "or" and stream.peek(2).lower in ("a", "an"))
            # "target creature *and all other* creatures with the same name"
            or (stream.peek(1).lower in ("all", "each") and stream.peek(2).lower == "other")
        ):
            # "Sacrifices an artifact *and a* land": two objects, one of each,
            # not one object that may be either. A second determiner after
            # "and" starts a second noun phrase, which this filter cannot be;
            # the list ends here and whoever reads on must say what the rest
            # means, or fail.
            stream.reset(look)
            break
        if (comma or stream.at("and")) and _another_target_ahead(stream):
            # "Destroy target creature *and target* land" (Fumarole): two
            # targets (CR 115.3), not one that may be either.
            stream.reset(look)
            break
        joined = stream.accept("or") or stream.accept("and")
        if joined:
            stream.accept("or")
            joined_once = True
        elif not comma:
            stream.reset(look)
            break
        elif before_comma is None:
            before_comma = (look, collected, tuple(subtypes), matched, spec_at_look)

        # "a Swamp or *a* Mountain" - each alternative may carry its own
        # determiner. The check-land cycle is written this way and every one
        # of them stopped at the second "a".
        stream.accept("a", "an", "the", "another")

        # And its own qualifiers: "artifact, enchantment, or *nonbasic* land",
        # "noncreature artifact or *noncreature* enchantment". Reading only a
        # bare type word meant an alternative with any adjective at all ended
        # the list one item early.
        before_qualifiers = spec
        # This item's own qualifiers, read on a fresh filter: a diff against
        # the pooled one missed a qualifier an earlier item already set
        # ("tapped artifact, or *tapped* creature", Nahiri).
        q_start = stream.mark()
        own_spec = _qualifiers(stream, _PLAIN)
        stream.reset(q_start)
        spec = _qualifiers(stream, spec)
        own_fresh = _qualifier_diff(_PLAIN, own_spec)

        # "noncreature artifact or *noncreature* enchantment" - the negation
        # is repeated on each alternative, and it is a type rather than a
        # qualifier so ``_qualifiers`` does not see it.
        token = stream.peek()
        word = token.lower
        if word.startswith("non") and word[3:] in TYPE_WORDS:
            stream.next()
            spec = replace(spec, types_none=spec.types_none | TYPE_WORDS[word[3:]])
            token = stream.peek()

        if token.lower in TYPE_WORDS:
            stream.next()
            collected |= TYPE_WORDS[token.lower]
            matched = True
            own = own_fresh
            late_qualified = late_qualified or bool(own)
            alternatives.append(
                ObjectFilter(types_all=TYPE_WORDS[token.lower], zones=frozenset(), **own)
            )
            continue
        # "Elf or Goblin", "Zombies and Skeletons" - a disjunction of creature
        # types reads exactly like one of card types.
        if token.kind is TokenKind.WORD and token.text[:1].isupper():
            name = singular(token.text)
            if name is not None:
                stream.next()
                subtypes.append(name)
                matched = True
                own = own_fresh
                late_qualified = late_qualified or bool(own)
                alternatives.append(
                    ObjectFilter(subtypes_any=(name,), zones=frozenset(), **own)
                )
                continue
        stream.reset(look)
        spec = spec_at_look
        break

    if before_comma is not None and not joined_once:
        # Commas all the way and never a conjunction: this was not a list.
        position, collected, kept, matched, spec = before_comma
        stream.reset(position)
        subtypes = list(kept)

    if not matched:
        stream.reset(mark)
        return spec

    if entry.is_token and entry == ObjectFilter(is_token=True, zones=entry.zones, count=entry.count, up_to=entry.up_to):
        # "Sacrifice a token or a land" (West Wind Avatar): either, where the
        # pooled filter asked for a land token.
        first = ObjectFilter(is_token=True, zones=frozenset())
        return replace(entry, is_token=None, any_of=(first, *alternatives))

    # A comma list that had a conjunction ("artifact, enchantment, or
    # *tapped* creature", Banishing Slash) is as much a list as "A or B": its
    # last item's qualifier is its own. Pooled, every item had to be tapped.
    if late_qualified and (before_comma is None or joined_once) and (entry.types_all or entry.subtypes_all):
        # One alternative per item, each with only its own qualifiers; what
        # was read before the first item (and everything after the list -
        # "cards in your hand") stays on the whole phrase.
        # A qualifier said before the first item belongs to that item when
        # the later ones carry their own: "*green* creatures and *white*
        # creatures" is green creatures or white creatures, not green ones
        # that are also white-or-creature.
        leading = {
            name: getattr(entry, name)
            for name in _ALTERNATIVE_QUALIFIERS
            if getattr(entry, name) != getattr(_PLAIN, name)
        }
        first = ObjectFilter(
            types_all=entry.types_all,
            subtypes_all=entry.subtypes_all,
            zones=frozenset(),
            **leading,
        )
        parent = replace(
            entry,
            types_all=CardType.NONE,
            subtypes_all=(),
            any_of=(first, *alternatives),
            **{name: getattr(_PLAIN, name) for name in leading},
        )
        return parent

    # "artifact or Goblin spell", "noncreature or Otter spell", "another
    # creature or a Treasure": the alternatives are a card type and a
    # subtype. Pooled into one filter the list read as an AND - an artifact
    # that is a Goblin (auditor's F46, Harnesser of Storms; Skullport
    # Merchant, Satsuki). It is a disjunction across fields, ``any_of``: one
    # alternative for the card types, one for the subtypes.
    added_types = collected != spec.types_all
    added_subtypes = len(subtypes) > len(spec.subtypes_all)
    first_is_type = bool(spec.types_all or spec.types_none or spec.types_any)
    first_is_subtype = bool(spec.subtypes_all)
    if (added_types and (added_subtypes or first_is_subtype)) or (
        added_subtypes and first_is_type
    ):
        # Only the plain shape: bare type words and subtype names. A negated
        # type ("noncreature or Otter"), a type list already open, or a
        # qualifier read on a later alternative ("artifact or legendary
        # Goblin") would belong to one alternative, and this reader pools
        # those onto the whole phrase - so those stay unread.
        # And nothing but a determiner before the first one: "nontoken
        # creature or Treasure" puts "nontoken" on the creature only.
        bare = ObjectFilter(
            types_all=entry.types_all,
            subtypes_all=entry.subtypes_all,
            other_than_source=entry.other_than_source,
            count=entry.count,
            up_to=entry.up_to,
            fewest=entry.fewest,
        )
        if (
            spec != entry
            or entry != bare
            or entry.types_any
            or entry.types_none
            or entry.subtypes_any
            or entry.any_of
            or not collected
            or not subtypes
        ):
            stream.reset(mark)
            return entry
        # "artifact creature or Plan": a first noun of two types is one
        # alternative that is both, never "artifact or creature or Plan".
        added = collected & ~entry.types_all
        if entry.types_all and added:
            if bin(entry.types_all.value).count("1") > 1:
                stream.reset(mark)
                return entry
            types = ObjectFilter(types_any=collected, zones=frozenset())
        elif entry.types_all:
            types = ObjectFilter(types_all=entry.types_all, zones=frozenset())
        else:
            types = ObjectFilter(types_any=added, zones=frozenset())
        return replace(
            entry,
            types_all=CardType.NONE,
            subtypes_all=(),
            any_of=(
                types,
                ObjectFilter(subtypes_any=tuple(subtypes), zones=frozenset()),
            ),
        )

    if len(subtypes) > len(spec.subtypes_all):
        # A list of subtypes is a disjunction too: "Elf or Goblin" must not
        # become "a permanent that is both an Elf and a Goblin".
        spec = replace(spec, subtypes_all=(), subtypes_any=tuple(subtypes))
    if collected:
        spec = replace(spec, types_all=CardType.NONE, types_any=collected)
    return spec


#: What describes one item of a list rather than the whole phrase: colours,
#: supertypes, negated types, tapped, token, power... Counts, zones and who
#: controls it stay on the phrase.
_ALTERNATIVE_QUALIFIERS = (
    "types_none", "supertypes_all", "supertypes_none", "subtypes_none",
    "colors_any", "colors_all", "colors_none", "must_be_colorless",
    "must_be_coloured", "must_be_multicolored", "must_be_monocolored",
    "tapped", "attacking", "blocking", "blocked", "is_token", "power",
    "toughness", "mana_value",
)
_PLAIN = ObjectFilter()


def _qualifier_diff(before: ObjectFilter, after: ObjectFilter) -> dict:
    """The fields a qualifier reader changed, as keyword arguments."""
    from dataclasses import fields

    from enum import Flag

    out = {}
    for f in fields(ObjectFilter):
        old, new = getattr(before, f.name), getattr(after, f.name)
        if new == old:
            continue
        # Flag masks accumulate ("green ... white" ORs into one colour mask):
        # this alternative's own part is only the bits it added.
        out[f.name] = (new & ~old) if isinstance(new, Flag) and isinstance(old, Flag) else new
    return out


def _ownership(stream: Stream, spec: ObjectFilter) -> ObjectFilter:
    """"you control", "an opponent controls", "you own"."""
    mark = stream.mark()

    if stream.accept_phrase("you don't control") or stream.accept_phrase(
        "you do not control"
    ):
        # Not the same as "an opponent controls" - it includes permanents no
        # one controls - but for every card that says it, an opponent's is
        # what it means, and reading it as "any" would make Vandalblast blow
        # up your own board.
        return replace(spec, controller=ControllerRelation.OPPONENT)
    # "Artifact spells *you cast*" - who cast a spell is who controls it
    # (CR 601.2a), so the cost reducers' phrasing is a controller constraint
    # written a different way. Without it Foundry Inspector and its whole
    # family had no readable noun phrase at all.
    if stream.accept_phrase("you cast"):
        return replace(spec, controller=ControllerRelation.YOU)
    if stream.accept_phrase("your opponents cast") or stream.accept_phrase(
        "an opponent casts"
    ):
        return replace(spec, controller=ControllerRelation.OPPONENT)

    if stream.accept_phrase("you control") or stream.accept_phrase("you already control"):
        return replace(spec, controller=ControllerRelation.YOU)
    if stream.accept_phrase("you own"):
        return replace(spec, owner=ControllerRelation.YOU)
    if stream.accept_phrase("owned by the voter"):
        return replace(spec, owner=ControllerRelation.SPECIFIC)
    if stream.accept_phrase("you neither own nor control"):
        return replace(spec, owner=ControllerRelation.OPPONENT, controller=ControllerRelation.OPPONENT)
    if stream.accept_phrase("you don't own") or stream.accept_phrase("you do not own"):
        # Owned by another player (CR 108.3). Both engines' matchers read an
        # OPPONENT owner as "not owned by you", which is what this says; in
        # a team game a teammate is not an opponent, and the field name
        # would mislead there, but the check is the same.
        return replace(spec, owner=ControllerRelation.OPPONENT)
    if stream.accept_phrase("an opponent controls"):
        return replace(spec, controller=ControllerRelation.OPPONENT)
    if stream.accept_phrase("your opponents control"):
        return replace(spec, controller=ControllerRelation.OPPONENT)
    if stream.accept_phrase("target player controls"):
        return replace(spec, controller=ControllerRelation.SPECIFIC)
    if stream.accept_phrase("target opponent controls"):
        return replace(spec, controller=ControllerRelation.OPPONENT)
    if stream.accept_phrase("that player controls") or stream.accept_phrase(
        "that player or that planeswalker's controller controls"
    ):
        return replace(spec, controller=ControllerRelation.SPECIFIC)
    if stream.accept_phrase("they control"):
        return replace(spec, controller=ControllerRelation.SPECIFIC)
    if stream.accept_phrase("defending player controls"):
        return replace(spec, controller=ControllerRelation.DEFENDING_PLAYER)
    if stream.accept_phrase("they own"):
        return replace(spec, owner=ControllerRelation.SPECIFIC)
    if stream.beside_a_target and stream.accept_phrase("its controller controls"):
        return replace(spec, controller=ControllerRelation.SPECIFIC)
    if stream.accept_phrase("the chosen player controls"):
        return replace(spec, controller=ControllerRelation.CHOSEN_PLAYER)
    if stream.accept_phrase("enchanted player controls"):
        return replace(spec, controller=ControllerRelation.ENCHANTED_PLAYER)

    stream.reset(mark)
    return spec


def _zone(stream: Stream, spec: ObjectFilter) -> ObjectFilter:
    """"in your graveyard", "from a library", "on the battlefield".

    An explicit zone overrides whatever the noun implied, which matters for
    "creature card in your graveyard": the noun said card, the zone says
    where, and only together do they mean anything.
    """
    mark = stream.mark()
    if stream.at("from") and spec.controller is not ControllerRelation.ANY and spec.zones != {Zone.STACK}:
        # "a permanent card with mana value less than or equal to the number
        # of lands you control *from your hand*": the card's place, since
        # only permanents are controlled (CR 109.4). A spell "you cast from
        # your hand" is another matter: that says where it was cast from.
        return spec
    if not stream.accept("in", "from", "on"):
        return spec

    owner = None
    look = stream.mark()
    if stream.accept("your"):
        owner = ControllerRelation.YOU
        stream.reset(look)
    elif stream.accept_phrase("an opponent's"):
        # One opponent's: "exile two target cards from an opponent's graveyard"
        owner = ControllerRelation.OPPONENT
        if stream.at("graveyard"):
            spec = replace(spec, together=ONE_GRAVEYARD)
    elif stream.at_phrase("a single graveyard"):
        stream.next()
        stream.next()
        spec = replace(spec, together=ONE_GRAVEYARD)
    elif stream.accept_phrase("opponents'"):
        owner = ControllerRelation.OPPONENT
    elif any(stream.accept_phrase(words) for words in ("each opponent's", "all opponents'", "your opponents'")):
        # "all cards from each opponent's graveyard"; "a card from each
        # opponent's graveyard" is one from each, which one filter can't say.
        if spec.count is not None or spec.up_to:
            stream.reset(mark)
            return spec
        owner = ControllerRelation.OPPONENT
    elif stream.accept_phrase("that player's"):
        # The player the sentence before names (``referents`` checks one does).
        owner = ControllerRelation.SPECIFIC
    elif stream.accept("all") or stream.accept_phrase("each player's") or (stream.at_phrase("each graveyard") and stream.accept("each")):
        # "cards in all graveyards" - every player's, which is the absence of
        # an owner constraint rather than a special kind of one.
        owner = None

    zone = parse_zone(stream)
    if zone is None:
        stream.reset(mark)
        return spec

    zones = {zone}
    # "cast noncreature spells from graveyards *or exile*": two zones, either
    # of which matches. Only where the second zone word ends the phrase -
    # "from your graveyard or exile target creature" is a second instruction
    # whose verb happens to name a zone.
    # A hand or a graveyard is never a verb: "from your hand or graveyard onto
    # the battlefield", "... and/or graveyard", "or from the command zone".
    look = stream.mark()
    both = stream.accept("and")
    if stream.accept("or"):
        again = stream.accept("from")
        other = parse_zone(stream)
        ends = stream.done or stream.peek().text in (".", ",", ";")
        if other is not None and (ends or other in (Zone.HAND, Zone.GRAVEYARD) or (again and other is Zone.COMMAND)):
            zones.add(other)
        else:
            stream.reset(look)
    elif both:
        stream.reset(look)
    spec = replace(spec, zones=frozenset(zones))
    if owner is not None:
        spec = replace(spec, owner=owner)
    return spec


def _constraints(stream: Stream, spec: ObjectFilter) -> ObjectFilter:
    """"with power 3 or greater", "that's attacking", "named X"."""
    while True:
        # "creatures you control *each* with power 3 or greater" - "each" is
        # decoration on a plural subject. Skipped before the mark is taken,
        # because the readers below probe and rewind to it, which would undo
        # the skip and leave the word to fail the phrase.
        if stream.at("each") and stream.peek(1).lower == "with":
            stream.next()
        # "sacrifices a creature *of their choice* with flying" (CR 701.21a):
        # who picks is whoever sacrifices.
        if stream.at_phrase("of their choice with") or stream.at_phrase("of their choice that"):
            stream.accept_phrase("of their choice")

        mark = stream.mark()

        named, negated = stream.accept("named"), False
        if not named and stream.at("not") and stream.peek(1).lower == "named":
            named = negated = stream.accept_phrase("not named")
        if named:
            name = _card_name(stream)
            if name and negated:
                spec = replace(spec, not_named=(*spec.not_named, name))
                continue
            if name:
                spec = replace(spec, named=(*spec.named, name))
                continue
            stream.reset(mark)
            return spec

        if stream.accept_phrase("that convoked this spell") or stream.accept_phrase("that convoked it") or stream.accept_phrase("that convoked this creature"):
            spec = replace(spec, convoked_source=True)  # CR 702.51c
            continue

        if stream.at_phrase("with the most votes"):
            from .votes import with_most_votes

            voted = with_most_votes(stream, spec)
            if voted is None:
                return spec
            spec = voted
            continue
        if stream.at("with") and stream.peek(1).lower in ("the", "greatest", "highest", "least", "lowest"):
            # "a creature with the greatest power among creatures they control"
            stream.next()
            extreme = _extreme(stream, spec)
            if extreme is not None and all(getattr(spec, field) is None for field in extreme):
                spec = replace(spec, **extreme)
                continue
            stream.reset(mark)

        said = more_said(stream, spec)
        if said is not None:
            spec = said
            continue

        if stream.accept_phrase("with power") or stream.accept_phrase("with toughness"):
            stream.reset(mark)
            stream.accept("with")
            attribute = stream.next().lower
            constraint = _comparison(stream)
            if constraint is None:
                stream.reset(mark)
                return spec
            spec = (
                replace(spec, power=constraint)
                if attribute == "power"
                else replace(spec, toughness=constraint)
            )
            continue

        if stream.at_phrase("with mana value , power , or toughness"):
            # Talion, the Kindly Lord: any of them is.
            stream.next()
            asked = []
            while stream.accept("or") or stream.at("mana", "power", "toughness"):
                asked.append("mana_value" if stream.accept_phrase("mana value") else stream.next().lower)
                stream.skip_punct(",")
            constraint = _comparison(stream)
            if constraint is None or spec.any_of:
                stream.reset(mark)
                return spec
            spec = replace(spec, any_of=tuple(ObjectFilter(**{one: constraint}) for one in asked))
            continue

        if stream.accept_phrase("with mana value"):
            constraint = _no_more_than_that(stream) or _comparison(stream)
            if constraint is None:
                stream.reset(mark)
                return spec
            spec = replace(spec, mana_value=constraint)
            continue

        lesser = _lesser(stream)
        if lesser is not None and all(getattr(spec, field) is None for field in lesser):
            spec = replace(spec, **lesser)
            continue
        stream.reset(mark)

        # "creatures with flying", "a creature with deathtouch". Expressible
        # for power and mana value already; keywords were the obvious gap.
        look = stream.mark()
        if stream.accept("with"):
            names, any_one = _keyword_run(stream)
            if names and any_one and not spec.any_of:
                # "a creature with flying or reach": one of them (CR 702.1).
                spec = replace(spec, any_of=tuple(ObjectFilter(has_keyword=(n,)) for n in names))
                continue
            if names and not any_one:
                spec = replace(spec, has_keyword=(*spec.has_keyword, *names))
                continue
            stream.reset(look)
        if stream.accept("without"):
            # "without flying or reach" is without either: lacks every one.
            names, _ = _keyword_run(stream)
            if names:
                spec = replace(spec, lacks_keyword=(*spec.lacks_keyword, *names))
                continue
            stream.reset(look)

        # "with counters on them" - the bare plural, with no article and no
        # kind. The same question as "with a counter on it", written for a
        # set rather than for one permanent.
        look = stream.mark()
        if stream.accept("with"):
            kind = "*" if stream.accept("counter", "counters") else _counter_type(stream)
            if kind and (kind == "*" or stream.at_phrase("on them") or stream.at_phrase("on it")):
                # "Creatures with bounty counters on them", "with counters on them"
                stream.accept_phrase("on them")
                stream.accept_phrase("on it")
                spec = replace(spec, has_counter=kind, counter_constraint=NumericConstraint.at_least(1))
                continue
        stream.reset(look)

        if stream.accept_phrase("with a") or stream.accept_phrase("with an"):
            counter = _counter_type(stream)
            if not counter and stream.at("counter", "counters"):
                # "with a counter on it" - any kind at all, which is what
                # the counters-matter cards and Modified both ask.
                stream.next()
                counter = "*"
            if counter:
                stream.accept_phrase("on it")
                stream.accept_phrase("on them")
                spec = replace(
                    spec,
                    has_counter=counter,
                    counter_constraint=NumericConstraint.at_least(1),
                )
                continue
            stream.reset(mark)
            return spec

        # CR 715.2a, 720.2a: "a creature spell that has an Adventure" - a
        # question about the card's inset spell, not about what it is now.
        look = stream.mark()
        if stream.accept_phrase("that has an") or stream.accept_phrase("that have an"):
            inset = next(
                (word for word in ("Adventure", "Omen") if stream.accept(word.lower())),
                "",
            )
            if inset:
                spec = replace(spec, has_inset=inset)
                continue
            stream.reset(look)

        # "spells you cast *that's red or green*", "a creature that's white"
        # - a relative clause about colour, which is a constraint the filter
        # has had all along with no wording that reached it.
        look = stream.mark()
        if stream.accept_phrase("that's") or stream.accept_phrase("that are"):
            colours = _colour_run(stream)
            if colours:
                spec = replace(spec, colors_any=spec.colors_any | colours)
                continue
            stream.reset(look)

        if stream.accept_phrase("with the chosen name") or (
            stream.at_phrase("with that name") and _names_a_card(stream) and stream.accept_phrase("with that name")
        ):
            spec = replace(spec, of_chosen_name=True)
            continue
        if not spec.shares and stream.accept_phrase("with that name"):
            # The name of the object spoken of (Legion's End, Eye of Singularity).
            said = ObjectFilter(remembered=True, zones=frozenset())
            spec = replace(spec, shares="name", shares_with=(said,))
            continue

        if not spec.other_than_source and not spec.source_only and _other_than_this(stream):
            spec = replace(spec, other_than_source=True)
            continue

        left_out = _other_than(stream)
        if left_out is not None:
            spec = replace(spec, not_matching=(*spec.not_matching, left_out))
            continue

        shared = _in_common(stream)
        if shared is not None and not spec.shares:
            spec = replace(spec, **shared)
            continue

        if stream.accept_phrase("that entered this turn") or stream.accept_phrase(
            "that entered the battlefield this turn"
        ):
            spec = replace(spec, entered_this_turn=True)
            continue
        if stream.accept_phrase("that attacked this turn"):
            spec = replace(spec, attacked_this_turn=True)
            continue
        came = _came_this_turn(stream) if not spec.designated else ""
        if came:
            spec = replace(spec, designated=came)
            continue
        damaged = dealt_damage_this_turn(stream) if not spec.designated else ""
        if damaged:
            spec = replace(spec, designated=damaged)
            continue

        # "permanents they control *that are one or more colors*" - coloured
        # rather than colourless, which the filter says the other way round.
        if (
            stream.accept_phrase("that are one or more colors")
            or stream.accept_phrase("that are one or more colours")
            or stream.accept_phrase("that's one or more colors")
        ):
            spec = replace(spec, must_be_colorless=False, must_be_coloured=True)
            continue

        look = stream.mark()
        stream.accept("that's") or stream.accept_phrase("that are") or stream.accept_phrase("that is")
        fighting = _in_combat_with(stream, spec)
        if fighting is not None:
            spec = fighting
            continue
        stream.reset(look)
        if stream.accept_phrase("that's attacking") or stream.accept_phrase(
            "that are attacking"
        ):
            spec = replace(spec, attacking=True)
            continue
        if stream.accept_phrase("that's blocking") or stream.accept_phrase(
            "that are blocking"
        ):
            spec = replace(spec, blocking=True)
            continue
        if stream.accept_phrase("that's tapped") or stream.accept_phrase(
            "that are tapped"
        ):
            spec = replace(spec, tapped=True)
            continue
        if stream.accept_phrase("that's untapped") or stream.accept_phrase(
            "that are untapped"
        ):
            spec = replace(spec, tapped=False)
            continue

        stream.reset(mark)
        return spec


def _no_more_than_that(stream: Stream) -> NumericConstraint | None:
    """"with mana value less than or equal to *that Aura*" (Light-Paws): the
    mana value of the one just named, without saying so."""
    mark = stream.mark()
    if stream.accept_phrase("less than or equal to that"):
        word = stream.next().lower
        if (word in _SPOKEN_OF or word in ("aura", "equipment")) and (stream.done or stream.at("and") or stream.peek().text in (",", ".")):
            stream.accept("and")
            return NumericConstraint(Comparison.LE, Value(kind=ValueKind.MANA_VALUE, filter=ObjectFilter(remembered=True)))
    stream.reset(mark)
    return None


def _other_than_this(stream: Stream) -> bool:
    """"Each creature *other than this creature*" (Massacre Girl)."""
    mark = stream.mark()
    if stream.accept_phrase("other than this"):
        stream.accept("creature", "permanent", "artifact", "enchantment", "land", "card", "spell")
        return True
    stream.reset(mark)
    return False


def _other_than(stream: Stream) -> ObjectFilter | None:
    """"other than a basic land card", "except for basic lands"."""
    mark = stream.mark()
    if stream.accept_phrase("other than") or stream.accept_phrase("except for"):
        stream.accept("a", "an")
        if stream.accept_phrase("basic land") or stream.accept_phrase("basic lands"):
            stream.accept("card", "cards")
            return ObjectFilter(types_all=CardType.LAND, supertypes_all=Supertype.BASIC, zones=frozenset())
    stream.reset(mark)
    return None


def _names_a_card(stream: Stream) -> bool:
    """Whether a card name was chosen earlier in this ability, which is what
    "that name" then is: "Choose a nonland card name. ..." (CR 201.4)."""
    said = [t.lower for t in stream.tokens[: stream.mark()]]
    return any(a == "card" and b == "name" for a, b in zip(said, said[1:]))


#: What two objects can have in common (CR 201.2a, 205.2a, 205.3i, 205.3m, 105.2).
_IN_COMMON = {
    "creature type": "creature type", "creature types": "creature type",
    "card type": "card type", "permanent type": "card type",
    "color": "color", "colour": "color", "land type": "land type",
}


def _in_common(stream: Stream) -> dict | None:
    """"[that has] the same name as that creature", "that shares a creature
    type with it", "that doesn't share a color with this creature": the
    fields of a filter that say it, or ``None`` with the stream where it was.

    ``said_of_it`` below reads the same words after "if it"."""
    mark = stream.mark()
    if stream.accept_phrase("with the same name as"):
        found = _shared_with(stream, "name", False)
    elif stream.accept("that", "which"):
        found = said_of_it(stream)
    else:
        return None
    if found is None:
        stream.reset(mark)
    return found


def said_of_it(stream: Stream) -> dict | None:
    """"has the same name as ...", "doesn't share a creature type with ..."."""
    mark = stream.mark()
    none = bool(stream.accept("doesn't", "don't"))
    if stream.accept("have" if none else "has") or (not none and stream.accept("have")):
        if stream.accept_phrase("the same name as"):
            return _shared_with(stream, "name", none)
    elif stream.accept("share") or (not none and stream.accept("shares")):
        if stream.accept("a", "an") or stream.accept_phrase("at least one"):
            for words, quality in _IN_COMMON.items():
                if stream.accept_phrase(words):
                    if stream.accept("with"):
                        return _shared_with(stream, quality, none)
                    break
    stream.reset(mark)
    return None


#: "that creature", "those cards": what was spoken of before.
_SPOKEN_OF = (
    "card", "creature", "permanent", "spell", "artifact", "enchantment", "land", "token", "planeswalker",
)


def _shared_with(stream: Stream, quality: str, none: bool) -> dict | None:
    """What it is had in common with: "it", "that creature", "this creature",
    "the exiled card", or "a creature you control or a creature card in your
    graveyard" - any of them. "One another" and a new target aren't read."""
    said = ObjectFilter(remembered=True, zones=frozenset())
    if stream.accept("it") or (stream.at("that") and stream.peek(1).lower in _SPOKEN_OF and stream.next() and stream.next()):
        others = [said]
    elif stream.accept_phrase("the exiled card"):
        others = [ObjectFilter(linked_to_source=True, zones=frozenset({Zone.EXILE}))]
    elif stream.at("this", "a", "an", "another", "enchanted", "equipped"):
        others = []
        while True:
            start = stream.mark()
            other = parse_object_filter(stream)
            if other is None or "their" in {t.lower for t in stream.tokens[start : stream.mark()]}:
                return None  # "a card in their graveyard" is the caster's (``same_name_in_graveyard``)
            others.append(replace(other, count=None, up_to=False, fewest=0))
            look = stream.mark()
            if not (stream.accept("or") and stream.at("a", "an", "another")):
                stream.reset(look)
                break
    else:
        return None
    return {"shares": quality, "shares_with": tuple(others), "shares_none": none}


def _keyword_names(stream: Stream) -> tuple[str, ...]:
    """A run of keyword names joined by "and" (every one): "flying",
    "flying and haste", "flying, vigilance, and haste". A run joined by
    "or" is refused here (``has_keyword`` means every one); see
    ``_keyword_run``."""
    names, any_one = _keyword_run(stream)
    return () if any_one else names


def _keyword_run(stream: Stream) -> tuple[tuple[str, ...], bool]:
    """A run of keyword names, and whether it was joined by "or" ("with
    flying or reach", "with deathtouch, hexproof, reach, or trample"):
    then any one of them is meant."""
    from ..rules.cr700_additional_rules.keywords import is_known

    names: list[str] = []
    listed = False
    any_one = False
    while True:
        token = stream.peek()
        if token.kind is not TokenKind.WORD:
            break
        pair = f"{token.text} {stream.peek(1).text}".strip()
        if is_known(pair):
            stream.next()
            stream.next()
            names.append(pair)
        elif is_known(token.text):
            stream.next()
            names.append(token.text)
        else:
            if names and not any_one:
                # "to each creature with flying and each player": the "and"
                # joins what comes after the phrase, not another keyword.
                stream.reset(look)
            break
        nxt = stream.peek()
        if (nxt.kind is TokenKind.NUMBER and nxt.text.isdigit()) or nxt.kind is TokenKind.SYMBOL or (
            nxt.lower == "from" and names[-1].lower() in ("protection", "hexproof")
        ):
            # "token with toxic 1", "with ward {2}", "with flying and devour 2",
            # "with protection from red" (not "with flashback from a graveyard",
            # where "from" is the zone; nor "with flying an opponent controls",
            # where "an" is the article): a keyword with an argument is no
            # filter on a noun. Taken as one, "toxic" became a constraint and
            # "1" was left over, so the token sentence failed; the whole run
            # is left to the reader of the token's abilities instead.
            return (), False
        look = stream.mark()
        comma = stream.peek().text == ","
        stream.skip_punct(",")
        conjunction = stream.peek().lower
        joined = stream.accept("and", "or")
        if joined and conjunction == "or":
            # "with flying or reach", "with deathtouch, hexproof, reach, or
            # trample": any one of them, which ``has_keyword`` (every one of
            # them) can't say; the caller decides
            any_one = True
        elif joined and any_one:
            # "or" then "and" in one run: no single reading
            return (), False
        nxt = stream.peek()
        if (joined or comma) and nxt.text == '"':
            # "token with flying and "This token can block only creatures with
            # flying."": the quoted ability is the token's, and the reader of the
            # token's abilities takes the whole run, keywords and all
            return (), False
        if not joined and not (comma and nxt.kind is TokenKind.WORD and _starts_keyword(stream)):
            # "with flying, vigilance, and haste": a comma joins the run too, if
            # a keyword follows it
            stream.reset(look)
            break
        listed = listed or (comma and not joined)
    if any_one and len(names) < 2:
        return (), False
    return tuple(names), any_one


def _starts_keyword(stream: Stream) -> bool:
    """Whether a keyword ability's name starts at the stream's position ("first
    strike"); not a keyword action ("with defender, reveal it")."""
    from ..rules.cr700_additional_rules.keywords import KEYWORD_ABILITIES

    token = stream.peek()
    pair = f"{token.text} {stream.peek(1).text}".strip().lower()
    return pair in KEYWORD_ABILITIES or token.lower in KEYWORD_ABILITIES


def _put_into_a_graveyard_this_way(stream: Stream, spec: ObjectFilter) -> ObjectFilter | None:
    """"Each creature card *put into your graveyard this way*", "each
    permanent *put into a graveyard this way*": a card is looked at where it
    is now, a permanent as it last was (CR 608.2h)."""
    mark = stream.mark()
    words = [token.lower for token in stream.tokens]
    card = mark > 0 and words[mark - 1] in ("card", "cards")
    if stream.accept_phrase("put into"):
        owner = spec.owner
        if stream.accept("your"):
            owner = ControllerRelation.YOU
        elif stream.accept("their"):
            # One player's: "target player mills four cards"; of several, each would count their own.
            if "each" in words and words[words.index("each") + 1] in ("player", "opponent"):
                stream.reset(mark)
                return None
        elif not stream.accept("a") and not stream.at("graveyards"):
            stream.reset(mark)
            return None
        if stream.accept("graveyard", "graveyards") and stream.accept_phrase("this way"):
            return replace(spec, remembered=True, owner=owner, this_way="put into a graveyard" + ("" if card else ", as it was"))
    stream.reset(mark)
    return None


def parse_comparison(stream: Stream) -> NumericConstraint | None:
    """Public entry to the comparison reader, for callers outside this module."""
    return _comparison(stream)


def _comparison(stream: Stream) -> NumericConstraint | None:
    """"3 or greater", "2 or less", "exactly 4", "X", "greater than <count>"."""
    # "greater than the number of lands that player controls" - the bound is a
    # counted quantity rather than a literal, and the whole point of the card
    # is that it moves.
    mark = stream.mark()
    if stream.accept_phrase("of the chosen quality"):  # odd or even (Extinction Event)
        return NumericConstraint(Comparison.CHOSEN_PARITY, Value.of(0))
    # "less than or equal to" and "greater than or equal to" have to be tried
    # before their prefixes, or "less than" matches and the "or equal to"
    # half is left behind - which fails the whole noun phrase.
    if stream.accept_phrase("greater than or equal to"):
        value = parse_value(stream)
        if value is None:
            stream.reset(mark)
            return None
        return NumericConstraint(Comparison.GE, value)
    if stream.accept_phrase("less than or equal to"):
        value = parse_value(stream)
        if value is None:
            stream.reset(mark)
            return None
        return NumericConstraint(Comparison.LE, value)
    if stream.accept_phrase("greater than each other creature's power"):
        among = ObjectFilter(types_all=CardType.CREATURE, other_than_source=True)
        greatest = Value(kind=ValueKind.GREATEST_AMONG, filter=among, operands=(Value(kind=ValueKind.POWER, of_affected=True),))
        return NumericConstraint(Comparison.GT, greatest)
    if stream.accept_phrase("greater than"):
        value = parse_value(stream)
        if value is None:
            stream.reset(mark)
            return None
        return NumericConstraint(Comparison.GT, value)
    if stream.accept_phrase("less than"):
        value = parse_value(stream)
        if value is None:
            stream.reset(mark)
            return None
        return NumericConstraint(Comparison.LT, value)
    if stream.accept_phrase("equal to"):
        value = parse_value(stream)
        if value is None:
            stream.reset(mark)
            return None
        return NumericConstraint(Comparison.EQ, value)

    # A bound is a bound whether the number is written out or is X. Reading
    # the two separately meant "mana value 3 or less" worked and "mana value X
    # or less" - the whole tutor-for-X family - did not.
    amount = stream.accept_number()
    if amount is not None:
        bound = Value.of(amount)
    elif stream.accept("X"):
        bound = Value(kind=ValueKind.X)
    else:
        return None

    if stream.accept_phrase("or greater") or stream.accept_phrase("or more"):
        return NumericConstraint(Comparison.GE, bound)
    if stream.accept_phrase("or less") or stream.accept_phrase("or fewer"):
        return NumericConstraint(Comparison.LE, bound)
    return NumericConstraint(Comparison.EQ, bound)


def _counter_type(stream: Stream) -> str:
    """"+1/+1 counter", "loyalty counter", "charge counter"."""
    mark = stream.mark()
    token = stream.peek()

    if token.kind is TokenKind.PT:
        stream.next()
        if stream.accept("counter", "counters"):
            return token.text
        stream.reset(mark)
        return ""

    if token.kind is TokenKind.WORD:
        stream.next()
        if stream.accept("counter", "counters"):
            return token.lower
        stream.reset(mark)
    return ""


#: The name of the face being read, for "named this".
OWN_NAME: ContextVar[str] = ContextVar("OWN_NAME", default="")


def _card_name(stream: Stream) -> str:
    """A quoted or capitalised card name, or this card's own ("a card named
    this", once ``normalize`` has put "this" for the name: the printed name,
    whatever the object is called now)."""
    if stream.at("this") and OWN_NAME.get():
        stream.next()
        return OWN_NAME.get()
    if stream.accept('"'):
        words = []
        while stream and not stream.at('"'):
            words.append(stream.next().text)
        stream.accept('"')
        return " ".join(words)

    start = stream.mark()
    known, end = _known_card_name(stream)
    stream.reset(start)
    words = []
    while stream.peek().kind is TokenKind.WORD and stream.peek().text[:1].isupper():
        words.append(stream.next().text)
    if known and end >= stream.mark():
        # "a card named Halvar, God of Battle", "... named Ajani, Inspiring
        # Leader, reveal it": commas and small words belong to the name.
        stream.reset(end)
        return known
    return " ".join(words)


def _known_card_name(stream: Stream) -> tuple[str, int]:
    """The longest printed card name the next words spell, and where it ends."""
    if not stream.peek().text[:1].isupper():
        return "", stream.mark()
    names = active_registry().card_names
    key, best, end = "", "", stream.mark()
    for _ in range(14):
        if not stream or stream.peek().text in (".", '"', ":"):
            break
        key += "".join(filter(str.isalnum, stream.next().lower))
        if key in names:
            best, end = names[key], stream.mark()
    return best, end


# ---------------------------------------------------------------------------
# Players
# ---------------------------------------------------------------------------

#: After "the player", said again of the one just named ("the player with the
#: most life", "the player to your right" are others).
_THE_PLAYER_DOES = frozenset({"puts", "casts", "sacrifices", "discards", "shuffles", "creates", "may", "exiles", "loses"})

_PLAYER_PHRASES: tuple[tuple[str, PlayerScope], ...] = (
    ("each opponent", PlayerScope.EACH_OPPONENT),
    ("each other opponent", PlayerScope.TRIGGER_OTHER_OPPONENTS),
    ("the voter", PlayerScope.THAT_PLAYER),
    ("each other player", PlayerScope.EACH_OPPONENT),
    ("each player", PlayerScope.EACH_PLAYER),
    ("target opponent", PlayerScope.TARGET_OPPONENT),
    ("target player", PlayerScope.TARGET_PLAYER),
    # The tokenizer keeps a possessive as one word, so "target player's
    # graveyard" never matches "target player". Listing the possessive forms
    # is cheaper than teaching the tokenizer to split them, which would
    # ripple through every phrase in the grammar.
    ("target player's", PlayerScope.TARGET_PLAYER),
    ("target opponent's", PlayerScope.TARGET_OPPONENT),
    ("each player's", PlayerScope.EACH_PLAYER),
    ("each opponent's", PlayerScope.EACH_OPPONENT),
    ("that player's", PlayerScope.REFERRED_PLAYER),
    # CR 303.4: the player an Aura with "enchant player" is attached to.
    ("enchanted player's", PlayerScope.ENCHANTED_PLAYER),
    ("enchanted player", PlayerScope.ENCHANTED_PLAYER),
    # CR 607.2d: the player chosen as this entered.
    ("the chosen player's", PlayerScope.PLAYER_CHOSEN_ON_ENTERING),
    ("the chosen player", PlayerScope.PLAYER_CHOSEN_ON_ENTERING),
    # "That creature's controller", "That land's controller" - the possessive
    # names an object the sentence already referred to, and the tokenizer
    # keeps it whole, so each form has to be listed.
    ("that creature's controller", PlayerScope.CONTROLLER_OF),
    ("that permanent's controller", PlayerScope.CONTROLLER_OF),
    ("that land's controller", PlayerScope.CONTROLLER_OF),
    ("that spell's controller", PlayerScope.CONTROLLER_OF),
    ("that card's owner", PlayerScope.OWNER_OF),
    ("that creature's owner", PlayerScope.OWNER_OF),
    ("that permanent's owner", PlayerScope.OWNER_OF),
    ("an opponent", PlayerScope.OPPONENT),
    # "Deals 3 damage to target player or planeswalker. That player or that
    # planeswalker's controller discards two cards": one player either way.
    ("that player or that planeswalker's controller", PlayerScope.REFERRED_PLAYER),
    ("that player or that permanent's controller", PlayerScope.REFERRED_PLAYER),
    ("that player", PlayerScope.REFERRED_PLAYER),
    # The pronoun for a player the same sentence has already named. Read the
    # same way as "that player", which is what it stands in for. Which player
    # that is depends on the rest of the ability, so it is left unresolved
    # here and bound by ``referents`` - or the ability is refused.
    ("they", PlayerScope.REFERRED_PLAYER),
    ("them", PlayerScope.REFERRED_PLAYER),
    ("its controller", PlayerScope.CONTROLLER_OF),
    ("its owner", PlayerScope.OWNER_OF),
    ("their controller", PlayerScope.CONTROLLER_OF),
    ("their owner", PlayerScope.OWNER_OF),
    ("the monarch", PlayerScope.MONARCH),
    ("defending player", PlayerScope.DEFENDING_PLAYER),
    ("active player", PlayerScope.ACTIVE_PLAYER),
    # CR 506.2: during combat the active player is the attacking player.
    ("that attacking player", PlayerScope.ACTIVE_PLAYER),
    ("the attacking player", PlayerScope.ACTIVE_PLAYER),
    # "a player" / "another player" / "a player other than you". The
    # indefinite forms were missing entirely, so "Whenever a player casts a
    # spell" - one of the most common trigger shapes there is - could not
    # find a subject at all.
    ("another player", PlayerScope.EACH_OPPONENT),
    ("a player", PlayerScope.EACH_PLAYER),
    ("any player", PlayerScope.EACH_PLAYER),
    ("one or more players", PlayerScope.EACH_PLAYER),
    ("one or more opponents", PlayerScope.EACH_OPPONENT),
    ("one or more of your opponents", PlayerScope.EACH_OPPONENT),
    ("an opponent's", PlayerScope.OPPONENT),
    ("opponents", PlayerScope.EACH_OPPONENT),
    ("players", PlayerScope.EACH_PLAYER),
    ("your opponents", PlayerScope.EACH_OPPONENT),
    ("you", PlayerScope.YOU),
)


_EACH_OF_THEM = frozenset({"each opponent", "each player", "each other player"})


#: What "any player may" gives every player the right to, rather than asks them now.
A_RIGHT = frozenset({"activate", "cast", "play", "spend", "look", "ignore"})


def parse_player_filter(stream: Stream) -> tuple[PlayerFilter | None, bool]:
    """A player phrase, plus whether it targets.

    Longest phrase first, because "a player" is a prefix of nothing but
    "each player" contains "player" and "your opponents" contains
    "opponents" - a shorter match would strand the rest of the phrase and
    fail the ability that contains it.
    """
    mark = stream.mark()
    if stream.at_phrase("each opponent who voted"):
        from .votes import voted_like_you

        voters = voted_like_you(stream)
        return voters, False
    several = _several_target_players(stream)
    if several is not None:
        return several, True
    if getattr(stream, "blocker_is_trigger_source", False) and stream.accept_phrase(
        "that creature's controller"
    ):
        # The blocker's controller, captured on the event (CR 509.3d).
        return PlayerFilter(PlayerScope.TRIGGER_SOURCE_CONTROLLER), False
    if stream.at_phrase("the player") and stream.peek(2).lower in _THE_PLAYER_DOES:
        # "That player exiles the top card of their library. If it's a land
        # card, *the player puts* it onto the battlefield" (Omen Machine).
        stream.next()
        stream.next()
        return PlayerFilter(PlayerScope.REFERRED_PLAYER), False
    for phrase, scope in sorted(
        _PLAYER_PHRASES, key=lambda entry: -len(entry[0].split())
    ):
        if phrase == "any player" and stream.peek(2).lower == "may" and stream.peek(3).lower not in A_RIGHT:
            continue  # an offer to each of them in turn (``clauses._anyone_may``)
        if stream.accept_phrase(phrase):
            which = who_did(stream) if phrase in _EACH_OF_THEM else ""
            who = who_is(stream) if phrase in _EACH_OF_THEM and not which else None
            # "One or more players": any of them, together (CR 603.2c).
            most = 0 if phrase.startswith("one or more") else 1
            return PlayerFilter(scope, this_way=which, who=who, most=most), phrase.startswith("target")

    possessive = _possessive_player(stream)
    if possessive is not None:
        return possessive, False

    stream.reset(mark)
    return None, False


def _several_target_players(stream: Stream) -> PlayerFilter | None:
    """"Any number of target players each", "two target players each", "up to
    one target player" (CR 115.1d, 601.2c): the subject of an instruction
    each of them carries out."""
    if not (stream.at("any", "up", "two", "three")):
        return None
    mark = stream.mark()
    fewest, most = 0, 0
    if not stream.accept_phrase("any number of"):
        up_to = stream.accept_phrase("up to")
        number = stream.accept_number()
        if number is not None:
            fewest, most = 0 if up_to else number, number
    if most or stream.at("target"):
        for words, scope in (("target players", PlayerScope.TARGET_PLAYER), ("target opponents", PlayerScope.TARGET_OPPONENT)):
            if most != 1 and stream.accept_phrase(words) and stream.accept("each"):
                return PlayerFilter(scope, fewest=fewest, most=most)
        for words, scope in (("target player", PlayerScope.TARGET_PLAYER), ("target opponent", PlayerScope.TARGET_OPPONENT)):
            if (fewest, most) == (0, 1) and stream.accept_phrase(words) and not stream.at("or"):
                return PlayerFilter(scope, fewest=fewest, most=most)
    stream.reset(mark)
    return None


def _possessive_player(stream: Stream) -> PlayerFilter | None:
    """"that creature's controller", "the exiled card's owner".

    Any noun can take a possessive, so listing the ones that do was always
    going to be one short - "that creature's controller" was listed and
    "that token's controller" was not. The possessive is recognised by its
    shape and only the *role* after it has to be one of the two that exist.
    """
    mark = stream.mark()
    stream.accept("the", "that", "this", "each", "a", "an")

    # "the owner of target permanent", "the controller of that spell" - the
    # of-form of the same phrase, and the only one that can open a sentence.
    if stream.accept("owner", "owners", "controller", "controllers"):
        role = (
            PlayerScope.OWNER_OF
            if stream.peek(-1).lower.startswith("owner")
            else PlayerScope.CONTROLLER_OF
        )
        if stream.accept("of") and not stream.at("each") and parse_object_filter(stream) is not None:
            return PlayerFilter(role)
        stream.reset(mark)
        return None

    steps = 0
    while not stream.done and steps < 4:
        token = stream.peek()
        if token.kind is not TokenKind.WORD:
            break
        stream.next()
        steps += 1
        if token.text.endswith("'s"):
            if stream.accept("controller"):
                return PlayerFilter(PlayerScope.CONTROLLER_OF)
            if stream.accept("owner"):
                return PlayerFilter(PlayerScope.OWNER_OF)
            break

    stream.reset(mark)
    return None


# ---------------------------------------------------------------------------
# Counts and zones
# ---------------------------------------------------------------------------


#: Which characteristic a superlative is taken over.
_CHARACTERISTIC_WORDS = {
    "power": ValueKind.POWER,
    "toughness": ValueKind.TOUGHNESS,
}


#: Characteristics of an object the sentence already referred to, and the
#: possessive forms cards write them with. The tokenizer keeps a possessive
#: whole, so these are phrases rather than a noun plus an apostrophe.
_REMEMBERED_OWNERS = (
    "that card's", "that creature's", "that permanent's", "that spell's",
    "its", "their",
)

_CHARACTERISTIC_OF = {
    "power": ValueKind.POWER,
    "toughness": ValueKind.TOUGHNESS,
}


def _amount_this_way(stream: Stream) -> Value | None:
    """"the life lost this way", "the damage dealt this way".

    A quantity the sentence before it produced, which the resolution tallies
    as it goes (CR 608.2c). Gray Merchant of Asphodel is the shape: drain
    each opponent, then gain that much.

    It is an *amount*, not a count of objects. It was read as "the number of
    whatever was just referred to", which counted every permanent on the
    battlefield - so Gray Merchant gained a life for each land in play.
    Only the amounts the resolution tallies are read; "the cards drawn this
    way" and "the mana spent this way" have no tally and stay unread.
    """
    from ..rules.kernel.events import EventKind
    from .payments import paid_this_way
    from .prevention import damage_prevented

    paid = paid_this_way(stream) or damage_prevented(stream)
    if paid is not None:
        return paid
    mark = stream.mark()
    stream.accept("the")
    measured = {
        ("life", "lost"): (EventKind.LIFE_LOST,),
        ("life", "gained"): (EventKind.LIFE_GAINED,),
        ("damage", "dealt"): (EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT),
    }
    key = (stream.peek().lower, stream.peek(1).lower)
    if key not in measured:
        stream.reset(mark)
        return None
    stream.next()
    stream.next()
    if not stream.accept_phrase("this way"):
        stream.reset(mark)
        return None
    return Value(
        kind=ValueKind.AMOUNT_THIS_WAY,
        event_kinds=tuple(int(kind) for kind in measured[key]),
    )


def _life_this_turn(stream: Stream) -> Value | None:
    """"the amount of life you gained this turn", "the total amount of life
    your opponents have lost this turn", "the life you've lost this turn".

    How *much* life, totalled over the turn - not the life total, which is
    what it was read as, so every "where X is the amount of life you gained
    this turn" card used the whole of your life total instead.

    Only players whose identity the value can settle on its own are read:
    you, and your opponents taken together. "The amount of life *they* lost"
    names a player some other part of the sentence chose, and stays unread.
    """
    from ..rules.kernel.events import EventKind

    mark = stream.mark()
    stream.accept("the")
    stream.accept("total")
    stream.accept_phrase("amount of")
    if not stream.accept("life"):
        stream.reset(mark)
        return None

    if stream.accept("you've"):
        players = PlayerFilter(PlayerScope.YOU)
    elif stream.accept_phrase("your opponents"):
        players = PlayerFilter(PlayerScope.EACH_OPPONENT)
        stream.accept("have")
    elif stream.accept("you"):
        players = PlayerFilter(PlayerScope.YOU)
        stream.accept("have")
    else:
        stream.reset(mark)
        return None

    if stream.accept("gained"):
        kind = EventKind.LIFE_GAINED
    elif stream.accept("lost"):
        kind = EventKind.LIFE_LOST
    else:
        stream.reset(mark)
        return None
    if not stream.accept_phrase("this turn"):
        stream.reset(mark)
        return None
    return Value(
        kind=ValueKind.EVENT_AMOUNT_THIS_TURN,
        players=players,
        event_kinds=(int(kind),),
    )


#: Words that never appear inside a possessive owner phrase, and so end the
#: scan for one.
_NOT_IN_A_POSSESSIVE = frozenset(
    {
        "equal", "to", "than", "for", "with", "from", "on", "in", "by",
        "as", "life", "damage", "and", "or", "plus", "minus", "times",
    }
)


#: Whether this card's additional cost reveals a card (Induce Despair), which
#: is then what "the revealed card" means; otherwise it is one an earlier
#: instruction revealed.
REVEALED_AS_A_COST: ContextVar[bool] = ContextVar("REVEALED_AS_A_COST", default=False)


def _possessive_characteristic(stream: Stream) -> Value | None:
    """"the sacrificed creature's power", "that spell's mana value".

    Any noun phrase at all can carry a possessive, so a fixed list of owners
    was always going to be one short - "the sacrificed creature's",
    "equipped creature's", "the exiled card's" and so on are unbounded. The
    owner is read generically; only the *characteristic* has to be one the
    engine can actually read.
    """
    mark = stream.mark()
    lead = stream.peek().lower
    if not stream.accept("the", "a", "an", "each", "that", "this"):
        lead = ""

    words: list[str] = []
    while not stream.done and len(words) < 5:
        token = stream.peek()
        if token.kind is not TokenKind.WORD:
            break
        # A possessive owner is one noun phrase, and these words never sit
        # inside one. Without the stop list the scan walked straight through
        # "life equal to" and swallowed the noun the caller was waiting for,
        # so "you lose life equal to that permanent's mana value" read its
        # own verb's object as part of the amount.
        if token.lower in _NOT_IN_A_POSSESSIVE:
            break
        stream.next()
        words.append(token.lower)
        if token.text.endswith("'s"):
            break

    if not words or not words[-1].endswith("'s"):
        stream.reset(mark)
        return None

    if stream.accept_phrase("mana value"):
        kind = ValueKind.MANA_VALUE
    else:
        word = stream.peek().lower
        if word not in _CHARACTERISTIC_WORDS:
            stream.reset(mark)
            return None
        stream.next()
        kind = _CHARACTERISTIC_WORDS[word]

    # "the sacrificed creature's power" asks about what the cost consumed,
    # which nothing else in the resolution can name: by then the creature is
    # in the graveyard and the ability's own source is a different object.
    consumed = {"sacrificed", "tapped", "exiled", "discarded"}
    if REVEALED_AS_A_COST.get():
        consumed.add("revealed")
    if consumed.intersection(words):
        # What a cost consumed - or what an earlier instruction did, which
        # is settled with the rest of the ability (``object_referents``).
        # Never ``of_affected``: in a filter bound that asks the very card
        # being matched ("mana value X or less, where X is 2 plus the
        # sacrificed creature's mana value" matched every creature).
        if kind is ValueKind.POWER:
            return Value(kind=ValueKind.COST_PAID_POWER)
        return Value(kind=ValueKind.COST_PAID, operands=(Value(kind=kind),))

    if lead == "this" and len(words) == 1:
        # "this creature's power" is the source's, wherever it is read - in
        # a continuous effect as much as in a one-shot one ("creatures you
        # control get +X/+X, where X is this creature's power").
        return Value(kind=kind)
    if lead in ("that", "the"):
        # "that creature's toughness", "the revealed card's mana value" point back at an object already
        # mentioned; which one is settled with the rest of the ability
        # (``referents``).
        return Value(kind=kind, filter=ObjectFilter(remembered=True))
    if lead:
        stream.reset(mark)
        return None
    # "enchanted creature's power", "your commander's mana value": the owner
    # is a noun phrase of its own, read as one. A targeted owner is not -
    # its target is chosen by some other instruction - and neither is one
    # the object grammar cannot read whole.
    owner = " ".join([*words[:-1], words[-1][:-2]])
    inner = Stream.of(owner)
    spec = None if "target" in words else parse_object_filter(inner)
    if spec is None or not inner.done or spec.remembered or spec.count is not None:
        stream.reset(mark)
        return None
    if spec.source_only:
        return Value(kind=kind)
    return Value(kind=kind, filter=spec)


def _of_object(stream: Stream, kind: ValueKind, *, counter_type: str = "") -> Value | None:
    """The object half of "the power of X", "the number of +1/+1 counters on
    X", "the amount of mana spent to cast X".

    The noun names whose characteristic it is, so it is read, not skipped:
    "the power of target creature" is not the source's power. The shapes
    mirror the possessive ones (``_possessive_characteristic``):

    * "this spell", "this creature" - the source;
    * "it" - a pronoun, settled against the rest of the ability
      (``object_referents``) exactly as "its power" is;
    * "that creature", "the exiled card" - something already mentioned;
    * "enchanted creature", "creatures you control" - a noun phrase of its
      own, whose objects are read (and totalled when there are several).

    A targeted object is not read here - its target is chosen by some other
    instruction - and neither is a counted one ("a creature you control"),
    which names no particular object.
    """
    mark = stream.mark()
    if stream.accept("it", "them"):
        # "For each counter on them" in "creatures you don't control get
        # -1/-1 for each slime counter on them" is each affected creature,
        # as "it" is; a one-shot "it" is settled like "its power".
        return Value(kind=kind, counter_type=counter_type, of_affected=True)
    if stream.at("target") or stream.at("another"):
        return None
    spec = parse_object_filter(stream)
    if spec is None or spec.count is not None or spec.up_to:
        stream.reset(mark)
        return None
    if spec.source_only:
        return Value(kind=kind, counter_type=counter_type)
    if spec.remembered and spec.zones == frozenset({Zone.EXILE}):
        # "The power of the exiled card" is "the exiled card's power": what a
        # cost or an earlier instruction exiled (``_possessive_characteristic``),
        # not whatever the sentence mentioned last.
        stream.reset(mark)
        if kind is ValueKind.POWER:
            consumed = Value(kind=ValueKind.COST_PAID_POWER)
        elif kind in (ValueKind.TOUGHNESS, ValueKind.MANA_VALUE):
            consumed = Value(kind=ValueKind.COST_PAID, operands=(Value(kind=kind),))
        else:
            return None
        parse_object_filter(stream)
        return consumed
    if spec.remembered:
        return Value(
            kind=kind, counter_type=counter_type, filter=ObjectFilter(remembered=True)
        )
    return Value(kind=kind, counter_type=counter_type, filter=spec)


def _arithmetic_tail(stream: Stream, value: Value) -> Value:
    """"... plus one", "... minus 1", "... times two".

    Cards build amounts by arithmetic on other amounts, and the tail can
    follow any of them, so it belongs here rather than in each phrase that
    might be followed by one.
    """
    while True:
        mark = stream.mark()
        if stream.accept("plus"):
            kind = ValueKind.SUM
        elif stream.accept("minus"):
            kind = ValueKind.DIFFERENCE
        elif stream.accept("times"):
            kind = ValueKind.PRODUCT
        else:
            return value

        operand = _plain_number(stream)
        if operand is None and kind is ValueKind.DIFFERENCE:
            operand = parse_value(stream)  # "3 minus the number of cards in their hand" (The Rack)
        if operand is None:
            stream.reset(mark)
            return value
        value = Value(kind=kind, operands=(value, operand))


def _plain_number(stream: Stream) -> Value | None:
    """A bare number or X, without the phrase machinery around it."""
    if stream.accept("X"):
        return Value(kind=ValueKind.X)
    amount = stream.accept_number()
    return None if amount is None else Value.of(amount)


def _remembered_characteristic(stream: Stream) -> Value | None:
    """"that card's mana value", "its power" - a characteristic of whatever
    the sentence last acted on.

    Reanimate's life loss is the clearest case: the amount is a fact about the
    creature just reanimated, which the resolution remembers.
    """
    mark = stream.mark()
    for owner in _REMEMBERED_OWNERS:
        if stream.accept_phrase(owner):
            break
    else:
        return None

    # "Its" and "that card's" are settled against the rest of the ability
    # (``referents``), and differently: "its" may be the dealer of the
    # damage or the source, "that card's" only something already mentioned.
    if owner.startswith("that ") or owner == "their":
        # "Their power" is plural: never the source, always what was just
        # mentioned (or, in a continuous effect, each affected object).
        reference = {"filter": ObjectFilter(remembered=True)}
    else:
        reference = {"of_affected": True}
    if stream.accept_phrase("mana value"):
        return Value(kind=ValueKind.MANA_VALUE, **reference)
    if stream.accept_phrase("base power"):
        return Value(kind=ValueKind.BASE_POWER, of_affected=True)  # CR 208.4b
    word = stream.peek().lower
    if word in _CHARACTERISTIC_OF:
        stream.next()
        return Value(kind=_CHARACTERISTIC_OF[word], **reference)

    stream.reset(mark)
    return None


def _devotion_value(stream: Stream) -> Value | None:
    """"your devotion to black", "your devotion to blue and black" (CR 700.5).

    "To that color" appears on cards that chose a colour earlier (Nykthos:
    "Choose a color. Add an amount of mana of that color equal to your
    devotion to that color"). It is devotion to the one colour chosen, which
    the source records; it used to be read as devotion to all five colours
    at once, which counts every coloured symbol.
    """
    mark = stream.mark()
    stream.accept("your", "their", "his", "her")
    if not stream.accept("devotion"):
        stream.reset(mark)
        return None
    if not stream.accept("to"):
        stream.reset(mark)
        return None

    colours = Color.NONE
    if (
        stream.accept_phrase("that color")
        or stream.accept_phrase("that colour")
        or stream.accept_phrase("the chosen color")
    ):
        # The filter says which colour counts: the one the source chose.
        return Value(kind=ValueKind.DEVOTION, filter=ObjectFilter(of_chosen_color=True))
    else:
        while True:
            word = stream.peek().lower
            if word not in COLOUR_WORDS:
                break
            stream.next()
            colours |= COLOUR_WORDS[word]
            stream.skip_punct(",")
            if not stream.accept("and", "or"):
                break

    if not colours:
        stream.reset(mark)
        return None
    return Value(kind=ValueKind.DEVOTION, colors=colours)


def _an_extreme_ahead(stream: Stream) -> bool:
    words = [stream.peek(i).lower for i in range(1, 8)]
    at = words.index("with") if "with" in words else -1
    return 0 < at < 6 and words[at + 1] == "the" and stream.peek(at + 3).lower in ("greatest", "least", "highest", "lowest")


#: Whose damage: the ability's source, or the permanent it is attached to.
_DEALT_IT = (("this creature", "this"), ("equipped creature", "its host"), ("enchanted creature", "its host"), ("this", "this"))


def dealt_damage_this_turn(stream: Stream, that: bool = True) -> str:
    """"[creature] that was dealt damage this turn": the ``designated`` word
    for it, or "" with the stream where it was."""
    mark = stream.mark()
    if that and stream.accept_phrase("dealt damage by"):
        # "A creature dealt damage by this creature this turn" (Sengir Vampire).
        whose = next((whose for words, whose in _DEALT_IT if stream.accept_phrase(words)), "")
        if whose and stream.accept_phrase("this turn"):
            return f"dealt damage by {whose} this turn"
        stream.reset(mark)
    if (not that or stream.accept("that")) and any(
        stream.accept_phrase(verb) for verb in ("was dealt", "were dealt", "has been dealt", "have been dealt")
    ):
        which = "combat " if stream.accept("combat") else "noncombat " if stream.accept("noncombat") else ""
        if stream.accept_phrase("damage this turn"):
            return f"dealt {which}damage this turn"
    stream.reset(mark)
    return ""


def _lesser(stream: Stream) -> dict | None:
    """"... with lesser mana value", "with equal or lesser power", "with
    lesser mana value than the creature that died": less than the object the
    ability was talking about (``object_referents`` settles which)."""
    if not stream.accept("with"):
        return None
    equal = stream.accept_phrase("equal or lesser")
    if not equal and not stream.accept("lesser"):
        return None
    if stream.accept_phrase("mana value"):
        field, kind = "mana_value", ValueKind.MANA_VALUE
    elif stream.accept("power"):
        field, kind = "power", ValueKind.POWER
    elif stream.accept("toughness"):
        field, kind = "toughness", ValueKind.TOUGHNESS
    else:
        return None
    if stream.accept("than"):
        if not (
            stream.accept("it")
            or stream.accept_phrase("the creature that died")
            or (stream.accept("that") and stream.accept("spell", "creature", "permanent", "card", "artifact"))
        ):
            return None
    bound = Value(kind=kind, filter=ObjectFilter(remembered=True))
    return {field: NumericConstraint(Comparison.LE if equal else Comparison.LT, bound)}


def _extreme(stream: Stream, spec: ObjectFilter) -> dict | None:
    """"... with the greatest power among creatures they control", "the
    artifact with the greatest mana value or tied for the greatest mana
    value" (of all artifacts there are): one whose number is that one."""
    mark = stream.mark()
    value = _superlative_value(stream)
    if value is None:
        stream.reset(mark)
        stream.accept("the")
        kind = ValueKind.GREATEST_AMONG if stream.accept("greatest", "highest") else ValueKind.LEAST_AMONG if stream.accept("least", "lowest") else None
        if kind is None:
            return None
        said = ("mana", "value") if stream.at_phrase("mana value") else (stream.peek().lower,)
        inner = ValueKind.MANA_VALUE if len(said) == 2 else _CHARACTERISTIC_WORDS.get(said[0])
        if inner is None or not stream.accept_phrase(" ".join(said)):
            return None
        word = "greatest" if kind is ValueKind.GREATEST_AMONG else "least"
        stream.accept_phrase(f"or tied for the {word} {' '.join(said)}")
        # With no "among", of all that the words before it describe: "the
        # creature with the least power", "target creature you control with ...".
        among = replace(spec, count=None, up_to=False, fewest=0)
        if among != ObjectFilter(types_any=spec.types_any, types_all=spec.types_all, controller=spec.controller):
            return None
        value = Value(kind=kind, filter=among, operands=(Value(kind=inner, of_affected=True),))
    field = {ValueKind.POWER: "power", ValueKind.TOUGHNESS: "toughness", ValueKind.MANA_VALUE: "mana_value"}.get(value.operands[0].kind)
    if field is None or value.filter.controller is ControllerRelation.YOU and spec.controller not in (ControllerRelation.YOU, ControllerRelation.ANY):
        return None
    return {field: NumericConstraint(Comparison.EQ, value)}


def _superlative_value(stream: Stream) -> Value | None:
    """"the greatest mana value among permanents you control".

    "Among" is the giveaway: it names a *set* of objects to compare, so the
    number of things being compared is itself a game-state question and the
    plain MAXIMUM opcode - which compares a fixed list - cannot express it.
    """
    mark = stream.mark()
    stream.accept("the")

    if stream.accept("greatest", "highest"):
        kind = ValueKind.GREATEST_AMONG
    elif stream.accept("least", "lowest", "smallest"):
        kind = ValueKind.LEAST_AMONG
    else:
        stream.reset(mark)
        return None

    if stream.accept_phrase("mana value"):
        inner = ValueKind.MANA_VALUE
    else:
        word = stream.peek().lower
        if word not in _CHARACTERISTIC_WORDS:
            stream.reset(mark)
            return None
        stream.next()
        inner = _CHARACTERISTIC_WORDS[word]

    if inner is ValueKind.MANA_VALUE and stream.accept_phrase(
        "of a commander you own on the battlefield or in the command zone"
    ):
        return Value(
            kind=kind,
            filter=ObjectFilter(
                is_commander=True, owner=ControllerRelation.YOU, zones=frozenset({Zone.BATTLEFIELD, Zone.COMMAND})
            ),
            operands=(Value(kind=inner, of_affected=True),),
        )
    if not stream.accept("among"):
        stream.reset(mark)
        return None

    spec = parse_object_filter(stream)
    if spec is None:
        stream.reset(mark)
        return None

    return Value(
        kind=kind,
        filter=spec,
        operands=(Value(kind=inner, of_affected=True),),
    )


def qualifiers_only(stream: Stream) -> ObjectFilter | None:
    """A run of adjectives with no head noun: "legendary", "white", "tapped".

    "As long as equipped creature *is legendary*" describes the subject
    rather than naming a second one, so there is no noun for the ordinary
    reader to find.
    """
    mark = stream.mark()
    stream.accept("a", "an", "the")
    spec = _qualifiers(stream, ObjectFilter())
    if spec == ObjectFilter():
        stream.reset(mark)
        return None
    return spec


def _dimensions(spec: ObjectFilter) -> set[str]:
    """Which identity dimensions a filter constrains: card types, negated
    types, subtypes, colors. Zones are not among them - an "or" across zones
    is what ``zones`` already is."""
    out = set()
    if spec.types_any or spec.types_all:
        out.add("types")
    if spec.types_none:
        out.add("types_none")
    if spec.subtypes_any or spec.subtypes_all:
        out.add("subtypes")
    if spec.colors_any or spec.must_be_colorless:
        out.add("colors")
    return out


_IDENTITY_FIELDS = {
    "types_any": CardType.NONE,
    "types_all": CardType.NONE,
    "types_none": CardType.NONE,
    "supertypes_all": Supertype.NONE,
    "subtypes_any": (),
    "subtypes_all": (),
    "colors_any": Color.NONE,
    "must_be_colorless": False,
}


def _historic(alternatives) -> bool:
    """Whether ``alternatives`` is the "historic" disjunction (artifact,
    legendary, Saga), which a following type word qualifies whole."""
    return len(alternatives) == 3 and any(alt.subtypes_any == ("Saga",) for alt in alternatives) and any(
        alt.supertypes_all for alt in alternatives
    )


def _any_of_halves(spec: ObjectFilter, other: ObjectFilter) -> ObjectFilter | None:
    """"artifact spells and colorless spells" as one filter: ``any_of`` the
    two halves' identities, the rest shared. None when the halves differ in
    anything but identity, controller and count."""
    if spec.any_of or other.any_of or spec.zones != other.zones:
        return None
    rest_first = replace(spec, **_IDENTITY_FIELDS)
    rest_second = replace(other, **_IDENTITY_FIELDS)
    controller = (
        other.controller if other.controller is not ControllerRelation.ANY else spec.controller
    )
    if spec.controller not in (ControllerRelation.ANY, controller):
        return None
    shared = {"controller": controller, "count": spec.count, "up_to": spec.up_to, "fewest": spec.fewest}
    if replace(rest_first, **shared) != replace(rest_second, **shared):
        return None

    def identity(half: ObjectFilter) -> ObjectFilter:
        return ObjectFilter(
            zones=frozenset(), **{name: getattr(half, name) for name in _IDENTITY_FIELDS}
        )

    return replace(rest_first, **shared, any_of=(identity(spec), identity(other)))


def _whole_phrase_disjunction(stream: Stream, spec: ObjectFilter) -> ObjectFilter:
    """"artifact spells and colorless spells", "target spell or nonland
    permanent an opponent controls".

    Two complete noun phrases joined, each with its own head noun. The
    alternatives pass can only share one head - by the time it runs, the
    first noun has been taken - so a second full phrase needs its own reader.

    Only the *identity* halves are merged: types, subtypes and zones, which
    is what the disjunction is about. Everything else stays as the first
    phrase set it, because a trailing "an opponent controls" belongs to both
    halves and is read once, on the second.
    """
    mark = stream.mark()
    if stream.at("and") and stream.peek(1).lower in ("a", "an"):
        # "Sacrifices an artifact *and a* land": one of each, two objects.
        # Merged into one filter it read "an artifact or a land", and a player
        # with both sacrificed one.
        return spec
    if stream.at("and") and _another_target_ahead(stream):
        return spec  # "target creature and target land": two targets (CR 115.3)
    if stream.at("and") and stream.peek(1).lower in ("all", "each") and stream.peek(2).lower == "other":
        return spec  # "... and all other creatures with the same name": ``_and_all_others``
    if not stream.accept("or", "and"):
        return spec
    if stream.at("or", "and"):
        stream.reset(mark)
        return spec
    # "target Plains and *target* white creature": a determiner of its own
    # after the conjunction makes the second half a second object.
    second_object = stream.at("target", "a", "an", "another", "each", "all", "up")

    other = parse_object_filter(stream)
    if other is None:
        stream.reset(mark)
        return spec

    if spec.controller is not ControllerRelation.ANY and other.controller is not spec.controller:
        # "All nonland permanents you control and all nonland permanents that
        # player controls": whose they are is said of each apart. "Each land
        # you control and each land card in your graveyard" are both yours.
        if other.controller is not ControllerRelation.ANY or (second_object and other.owner is not spec.controller):
            stream.reset(mark)
            return spec

    # A second phrase that constrains nothing is not a disjunction - it is
    # the start of another clause that happened to begin with a noun.
    # "Colorless spells" names no card type and is still a real half, so the
    # test is on whether it narrows anything at all.
    if not (
        other.types_all
        or other.types_any
        or other.types_none
        or other.subtypes_all
        or other.subtypes_any
        or other.colors_any
        or other.must_be_colorless
    ):
        stream.reset(mark)
        return spec

    # The merge below pools each half's fields into one filter, all of which
    # must match - which is a faithful "or" only when the two halves differ
    # along the same single dimension ("artifact or enchantment", "Elf or
    # Goblin"). "artifact or Goblin spell" became an artifact that is a
    # Goblin, and "artifact spells and colorless spells" a colorless artifact
    # (auditor's F46). The filter has no disjunction across fields, so such
    # a phrase is left unread rather than misread. A half that names only a
    # zone ("target spell or nonland permanent") constrains nothing the other
    # half could contradict.
    first, second = _dimensions(spec), _dimensions(other)
    if len(first) > 1 or len(second) > 1 or (first and second and first != second):
        # Across fields it is ``any_of``: each half's identity is one
        # alternative, and everything else must be the same on both halves
        # (or set on one only, as a trailing "an opponent controls" is), so
        # it can sit on the outer filter. Halves in different zones are
        # left unread: the alternatives inherit one set of zones.
        first_half = spec
        if stream.tokens[mark - 1].lower == "card" and stream.tokens[mark].lower == "or" and not spec.zones and spec.owner is ControllerRelation.ANY:
            # "Target Dragon creature *card* or Ugin planeswalker *card* from your graveyard":
            # a card on the battlefield is called a permanent, so the zone is said of both.
            first_half = replace(spec, zones=other.zones, owner=other.owner, from_pile=other.from_pile, this_way=other.this_way)
            second_object = second_object and not stream.tokens[mark + 1].lower in ("a", "an")
        merged = None if second_object else _any_of_halves(first_half, other)
        if merged is None:
            stream.reset(mark)
            return spec
        return merged

    # What only the second half says ("... with the same name as it") must not
    # be lost: after one determiner it is said of both, as a trailing "you
    # control" is; of a second object, it can't be pooled.
    more = _said_only_of(other, spec)
    if more:
        more = _not_said_by_the_zone(more, spec, other)
    # "A colorless spell you control or *another* colorless permanent": this
    # permanent isn't a spell, so "another" can be asked of both halves.
    of_both = {"other_than_source"} if spec.zones == {Zone.STACK} else set()
    if more is None or (second_object and more.keys() - of_both):
        stream.reset(mark)
        return spec
    return replace(
        replace(spec, **more),
        types_any=(spec.types_any | spec.types_all)
        | (other.types_any | other.types_all),
        types_all=CardType.NONE,
        types_none=spec.types_none | other.types_none,
        colors_any=spec.colors_any | other.colors_any,
        must_be_colorless=spec.must_be_colorless or other.must_be_colorless,
        subtypes_any=spec.subtypes_any + other.subtypes_any + other.subtypes_all,
        zones=spec.zones | other.zones,
        controller=(
            other.controller
            if other.controller is not ControllerRelation.ANY
            else spec.controller
        ),
    )


#: The fields the pooled reading of two noun phrases puts together.
_POOLED = frozenset({
    "types_any", "types_all", "types_none", "colors_any", "must_be_colorless", "subtypes_any", "subtypes_all",
    "zones", "controller", "count", "up_to", "fewest",
})


def _said_only_of(other: ObjectFilter, spec: ObjectFilter) -> dict | None:
    """What the second noun phrase asks beyond what is pooled; ``None`` where
    the first asks the same thing differently."""
    from dataclasses import fields

    more = {}
    for f in fields(ObjectFilter):
        said, plain, first = getattr(other, f.name), getattr(_PLAIN, f.name), getattr(spec, f.name)
        if f.name in _POOLED or said == plain or said == first:
            continue
        if first != plain:
            return None
        more[f.name] = said
    return more


def _not_said_by_the_zone(more: dict, spec: ObjectFilter, other: ObjectFilter) -> dict:
    """What ``_said_only_of`` found, without what only repeats which zone the
    second half is in. "Each land you control and each land card *in your
    graveyard*": a graveyard is its owner's, so the owner is the controller
    the filter already asks for, and asked of the battlefield half as well it
    would leave out a land you control and don't own. "A creature you control
    or a creature *spell*": a permanent is no ability either."""
    if spec.zones & other.zones:
        return more
    said = dict(more)
    if said.get("owner") is spec.controller:
        said.pop("owner")
    if "is_ability" in said and Zone.STACK in other.zones:
        said.pop("is_ability")
    return said


def _in_a_players_zone(stream: Stream, spec: ObjectFilter) -> ObjectFilter:
    """"card in target opponent's hand", "cards in each player's graveyard".

    A zone belonging to somebody other than you. The zone reader knows the
    zones and the player reader knows the owners; nothing put the two
    together, so every count of an opponent's hand failed.
    """
    mark = stream.mark()
    if not stream.accept("in"):
        return spec
    if stream.at("your"):
        # "cards in your hand" is ``_zone``'s, which keeps the owner. Read
        # here, "your" fell to ``parse_zone`` - which accepts it as an
        # article - and the count was of every player's hand.
        stream.reset(mark)
        return spec
    if stream.at("their", "his", "her") or stream.at_phrase("that player's"):
        # "the number of cards in their hand" (Sword of War and Peace, Black
        # Vise; F88): the hand of the player the sentence is about - the
        # owner SPECIFIC, which the engine binds to that player (one target,
        # or each in turn), as "they control" does for the controller.
        # Fell to ``parse_zone`` as an article, it counted every hand.
        look = stream.mark()
        if not stream.accept("their", "his", "her"):
            stream.accept_phrase("that player's")
        zone = parse_zone(stream)
        if zone is not None and zone is not Zone.BATTLEFIELD:
            return replace(spec, zones=frozenset({zone}), owner=ControllerRelation.SPECIFIC)
        stream.reset(look)
    if stream.accept_phrase("the chosen player's"):
        zone = parse_zone(stream)
        if zone is not None and zone is not Zone.BATTLEFIELD:
            return replace(spec, zones=frozenset({zone}), owner=ControllerRelation.CHOSEN_PLAYER)
        stream.reset(mark)
        return spec
    owner, _ = parse_player_filter(stream)
    zone = parse_zone(stream)
    if zone is None:
        stream.reset(mark)
        return spec
    return replace(
        spec,
        zones=frozenset({zone}),
        controller=(
            ControllerRelation.OPPONENT
            if owner is not None and owner.scope in (
                PlayerScope.OPPONENT,
                PlayerScope.EACH_OPPONENT,
                PlayerScope.TARGET_OPPONENT,
            )
            else spec.controller
        ),
    )


#: CR 305.6: the five basic land types.
BASIC_LAND_TYPES = ("Plains", "Island", "Swamp", "Mountain", "Forest")


def _basic_land_type(stream: Stream, spec: ObjectFilter) -> ObjectFilter:
    """"a land card with a basic land type" (Boseiju, Who Endures): any one
    of the five (CR 305.6), so Plains or Island or ... - a Tundra counts,
    a Wastes doesn't. Only where nothing already narrows the subtypes."""
    mark = stream.mark()
    if not stream.accept("with"):
        return spec
    if not stream.accept("a", "an") or not stream.accept_phrase("basic land type"):
        stream.reset(mark)
        return spec
    if spec.subtypes_any or spec.subtypes_all or spec.any_of:
        stream.reset(mark)
        return spec
    return replace(spec, subtypes_any=BASIC_LAND_TYPES)


def _printed_mana_cost(stream: Stream, spec: ObjectFilter) -> ObjectFilter:
    """"with mana cost {0} or {1}": the printed cost itself (CR 202.1), which
    an artifact land (no mana cost) and a {W} artifact haven't."""
    mark = stream.mark()
    if not stream.accept_phrase("with mana cost"):
        return spec
    costs: list[str] = []
    while stream.peek().kind is TokenKind.SYMBOL:
        cost = ""
        while stream.peek().kind is TokenKind.SYMBOL:
            cost += stream.next().text
        costs.append(cost)
        look = stream.mark()
        if not stream.accept("or"):
            break
        if stream.peek().kind is not TokenKind.SYMBOL:
            stream.reset(look)
            break
    if not costs:
        stream.reset(mark)
        return spec
    return replace(spec, mana_costs=tuple(costs))


def _total_among(stream: Stream) -> Value | None:
    """"the total power of creatures you control", "the total mana value of
    historic permanents you control".

    A sum across a set, which is the third of the three ways to ask about a
    set - the greatest, the least, and the total. Two of them were readable.
    """
    mark = stream.mark()
    stream.accept("the")
    if not stream.accept("total"):
        stream.reset(mark)
        return None

    if stream.accept_phrase("mana value"):
        inner = ValueKind.MANA_VALUE
    else:
        word = stream.peek().lower
        if word not in _CHARACTERISTIC_WORDS:
            stream.reset(mark)
            return None
        stream.next()
        inner = _CHARACTERISTIC_WORDS[word]

    if not stream.accept("of", "among"):
        stream.reset(mark)
        return None

    spec = parse_object_filter(stream)
    if spec is None:
        stream.reset(mark)
        return None

    return Value(
        kind=ValueKind.TOTAL_AMONG,
        filter=spec,
        operands=(Value(kind=inner, of_affected=True),),
    )


def _top_of_library(stream: Stream) -> ObjectFilter | None:
    """"the top card of your library", "the top three cards of their library".

    A library is ordered (CR 401.2), so this names a position and not merely a
    zone - and the difference matters: an effect that exiles "the top card"
    must not be free to pick any card in the library.
    """
    mark = stream.mark()
    stream.accept("the")
    if not stream.accept("top"):
        stream.reset(mark)
        return None

    depth = stream.accept_number() or 1
    # "the top *card* of your library" names one card; "from the top of your
    # library" names the position with no noun at all, and both are common.
    stream.accept("card", "cards")
    if not stream.accept("of"):
        stream.reset(mark)
        return None

    owner = ControllerRelation.ANY
    if stream.accept("your"):
        owner = ControllerRelation.YOU
    elif stream.accept("their", "his", "her") or stream.accept_phrase(
        "that player's"
    ):
        owner = ControllerRelation.SPECIFIC
    elif stream.accept_phrase("an opponent's") or stream.accept_phrase(
        "target opponent's"
    ):
        owner = ControllerRelation.OPPONENT
    elif stream.accept_phrase("target player's"):
        owner = ControllerRelation.SPECIFIC

    if not stream.accept("library", "libraries"):
        stream.reset(mark)
        return None

    return ObjectFilter(
        zones=frozenset({Zone.LIBRARY}),
        from_top=depth,
        owner=owner,
        count=Value.of(depth),
    )


def coin_tally(stream: Stream) -> Value | None:
    """"flip you won", "flips you lose", "coin that comes up heads", "coins
    that came up tails" (CR 705.2): of the coins this resolution flipped."""
    mark = stream.mark()
    if stream.accept("flip", "flips") and stream.accept("you"):
        if stream.accept("win", "won"):
            return Value(kind=ValueKind.COIN_FLIPS_WON)
        if stream.accept("lose", "lost"):
            return Value(kind=ValueKind.COIN_FLIPS_LOST)
    stream.reset(mark)
    if stream.accept("coin", "coins") and stream.accept("that") and stream.accept("comes", "come", "came") and stream.accept("up"):
        if stream.accept("heads"):
            return Value(kind=ValueKind.COINS_HEADS)
        if stream.accept("tails"):
            return Value(kind=ValueKind.COINS_TAILS)
    stream.reset(mark)
    return None


#: Counters a player has (CR 122.1), and whose. "Poison counters your
#: opponents have" are all of theirs together ("in all"), where
#: POISON_COUNTERS of several players is otherwise the most any one has.
_PLAYERS_COUNTERS: tuple[tuple[str, Value], ...] = (
    ("experience {} you have", Value(kind=ValueKind.EXPERIENCE, players=PlayerFilter(PlayerScope.YOU))),
    ("poison {} that player has", Value(kind=ValueKind.POISON_COUNTERS, players=PlayerFilter(PlayerScope.REFERRED_PLAYER))),
    ("poison {} they have", Value(kind=ValueKind.POISON_COUNTERS, players=PlayerFilter(PlayerScope.REFERRED_PLAYER))),
    ("poison {} you have", Value(kind=ValueKind.POISON_COUNTERS, players=PlayerFilter(PlayerScope.YOU))),
    (
        "poison {} your opponents have",
        Value(kind=ValueKind.POISON_COUNTERS, players=PlayerFilter(PlayerScope.EACH_OPPONENT), counter_type="in all"),
    ),
)


def _players_counters(stream: Stream) -> Value | None:
    for words, value in _PLAYERS_COUNTERS:
        if stream.accept_phrase(words.format("counters")) or stream.accept_phrase(words.format("counter")):
            return value
    return None


def _counted_noun(stream: Stream) -> Value | None:
    """What is counted without being an object: "opponents you have", "card
    types among cards in your graveyard" (CR 205.2a), "creatures in your
    party" (CR 700.8), "cards you've drawn this turn"."""
    from .turn_tallies import turn_tally

    from .payments import paid_this_way
    from .votes import vote_tally

    from .mana_spent import spent_for_each

    this_turn = _players_counters(stream) or turn_tally(stream) or paid_this_way(stream) or vote_tally(stream) or spent_for_each(stream)
    if this_turn is not None:
        return this_turn
    mark = stream.mark()
    if (
        (stream.accept_phrase("time you've cast") or stream.accept_phrase("times you've cast"))
        and (stream.accept_phrase("your commander") or stream.accept_phrase("a commander"))
        and stream.accept_phrase("from the command zone this game")
    ):
        # CR 903.8; "your commander" is each of them, their casts together.
        return Value(kind=ValueKind.COMMANDER_CASTS, players=PlayerFilter(PlayerScope.YOU))
    stream.reset(mark)
    if (stream.accept("time", "times")) and stream.accept_phrase("it's been cast from the command zone this game"):
        # The one commander's (Opal Palace, Study Hall).
        return Value(kind=ValueKind.COMMANDER_CASTS, players=PlayerFilter(PlayerScope.YOU), filter=ObjectFilter(remembered=True))
    stream.reset(mark)
    if stream.accept_phrase("opponents you have") or stream.accept_phrase("opponent you have"):
        return Value(kind=ValueKind.PLAYER_COUNT, players=PlayerFilter(PlayerScope.EACH_OPPONENT))
    if stream.accept_phrase("creatures in your party") or stream.accept_phrase("creature in your party"):
        return Value(kind=ValueKind.PARTY_SIZE)
    if stream.accept_phrase("card types among") or stream.accept_phrase("card type among"):
        spec = parse_object_filter(stream)
        # "... among cards in your graveyard and cards you own in exile": two sets.
        if spec is not None and spec.count is None and not stream.at("and"):
            return Value(kind=ValueKind.CARD_TYPES_AMONG, filter=spec)
    stream.reset(mark)
    different = _different_ones(stream)
    if different is not None:
        return different
    stream.reset(mark)
    return None


def _different_ones(stream: Stream) -> Value | None:
    """"Basic land types among lands you control" (domain), "differently
    named lands you control", "mana values among cards in your graveyard":
    how many different ones there are, not how many objects."""
    each: tuple[Value, ...] = ()
    if stream.accept_phrase("basic land types among") or stream.accept_phrase("basic land type among"):
        kind = ValueKind.BASIC_LAND_TYPES_AMONG
    elif stream.accept_phrase("differently named"):
        kind = ValueKind.DISTINCT_NAMES_AMONG
    elif any(stream.accept_phrase(w) for w in ("different mana values among", "mana values among", "different mana value among", "mana value among")):
        kind, each = ValueKind.DISTINCT_AMONG, (Value(kind=ValueKind.MANA_VALUE),)
    else:
        return None
    spec = parse_object_filter(stream)
    if spec is None or spec.count is not None or spec.up_to or spec.remembered or stream.at("and"):
        return None
    return Value(kind=kind, filter=spec, operands=each)


def parse_for_each(stream: Stream) -> Value | None:
    """A trailing "for each <filter>" or "for each <kind> counter on X".

    Exported because the operator attaches to a whole *effect*, not to the
    number beside it: "deals 1 damage **to any target** for each creature you
    control" puts the target in between. The clause layer applies it.
    """
    from .counter_moves import removed_this_way
    from .prevention import damage_prevented

    mark = stream.mark()
    if not stream.accept_phrase("for each"):
        stream.reset(mark)
        return None
    # "for each *of* those creatures" - the partitive, which reads as the
    # same count over the same set.
    stream.accept("of")

    theirs = _players_counters(stream) or removed_this_way(stream) or damage_prevented(stream)
    if theirs is not None:
        return theirs
    look = stream.mark()
    if stream.accept_phrase("counter on"):
        # "for each counter on this creature": of every kind (CR 122.1).
        counted = _of_object(stream, ValueKind.COUNTERS, counter_type="*")
        if counted is None:
            stream.reset(mark)
        return counted
    token = stream.peek()
    # A counter kind is a word ("charge") or a P/T ("+1/+1"), and only the
    # word form was read - so "for each +1/+1 counter on this creature", the
    # commoner of the two, fell through to the object reader and found no
    # object called "+1/+1".
    if token.kind in (TokenKind.WORD, TokenKind.PT):
        kind = token.text
        stream.next()
        if stream.accept("counter", "counters"):
            # Whose counters is the object phrase after "on" - read, not
            # skipped: "for each +1/+1 counter on that creature" is not a
            # count of the source's counters.
            counted = (
                _of_object(stream, ValueKind.COUNTERS, counter_type=kind)
                if stream.accept("on")
                else None
            )
            if counted is None:
                stream.reset(mark)
                return None
            return counted
    stream.reset(look)

    coins = coin_tally(stream) or _counted_noun(stream)
    if coins is not None:
        return coins

    # "for each color among permanents you control" - how many distinct
    # colours, which is not a count of objects: two green permanents are one
    # colour.
    look = stream.mark()
    if stream.accept("color", "colour", "colors", "colours"):
        if stream.accept("among"):
            among = parse_object_filter(stream)
            if among is not None:
                return Value(kind=ValueKind.COLOURS_AMONG, filter=among)
    stream.reset(look)

    tally = _events_this_turn(stream)
    if tally is not None:
        return tally

    spec = parse_object_filter(stream)
    if spec is None:
        stream.reset(mark)
        return None
    return Value(kind=ValueKind.COUNT, filter=spec)


#: The event a "this turn" tally counts, by the verb the card uses.
_TURN_TALLY_VERBS = {
    "created": "TOKEN_CREATED",
    "create": "TOKEN_CREATED",
    "sacrificed": "SACRIFICED",
    "cast": "CAST_SPELL",
    "attacked": "ATTACKS",
    "attacks": "ATTACKS",
    "drawn": "DREW_CARD",
    "drew": "DREW_CARD",
    "gained": "LIFE_GAINED",
    "lost": "LIFE_LOST",
}

#: Contractions the tokenizer keeps whole. Each is a subject and an auxiliary
#: at once, so "you've" never matched the player phrase "you".
_CONTRACTED_SUBJECTS = {
    "you've": PlayerScope.YOU,
    "they've": PlayerScope.TARGET_PLAYER,
    "it's": PlayerScope.YOU,
}


def _events_this_turn(stream: Stream) -> Value | None:
    """"for each spell you've cast this turn", "for each time it has attacked
    this turn".

    A count of *occurrences*. No filter over the battlefield can express it -
    the spells are in graveyards and the attacks are over - so the game keeps
    a per-turn tally, which until now only a yes-or-no condition could read.
    """
    from ..rules.kernel.events import EventKind

    mark = stream.mark()
    if any(
        stream.accept_phrase(words)
        for words in ("time it has attacked this turn", "time it's attacked this turn", "time it attacked this turn")
    ):
        # That creature's own attacks, whoever's effect counts them (Moraug).
        return Value(kind=ValueKind.TIMES_ATTACKED_THIS_TURN, of_affected=True)

    # "for each spell you've cast this turn" names the noun before the verb;
    # "for each time it has attacked this turn" uses "time" as the unit.
    stream.accept("time", "times")
    stream.accept("spell", "spells", "card", "cards", "creature", "creatures")

    players, _ = parse_player_filter(stream)
    if players is None:
        word = stream.peek().lower
        if word in _CONTRACTED_SUBJECTS:
            stream.next()
            players = PlayerFilter(_CONTRACTED_SUBJECTS[word])
        else:
            stream.accept("it", "this", "they")

    stream.accept("has", "have")
    verb = stream.peek().lower
    if verb not in _TURN_TALLY_VERBS:
        stream.reset(mark)
        return None
    stream.next()

    stream.accept("a", "an", "card", "cards", "spell", "spells", "life")
    if not stream.accept_phrase("this turn"):
        stream.reset(mark)
        return None

    return Value(
        kind=ValueKind.EVENT_COUNT_THIS_TURN,
        players=players,
        event_kinds=(int(getattr(EventKind, _TURN_TALLY_VERBS[verb])),),
    )


def _most_of_a_player(stream: Stream) -> Value | None:
    """"[The greatest number of] artifacts an opponent controls",
    "creatures a player controls": counted for each of them apart."""
    spec = parse_object_filter(stream)
    if spec is None or not (spec.types_any or spec.types_all or spec.subtypes_all):
        return None
    if spec.controller is ControllerRelation.YOU:
        # "... creatures you control that have a creature type in common".
        alike = stream.accept_phrase("that have a creature type in common")
        return Value(kind=ValueKind.MOST_SHARING_A_CREATURE_TYPE, filter=spec) if alike else None
    if spec.controller is ControllerRelation.OPPONENT:
        each = PlayerScope.EACH_OPPONENT
    elif spec.controller is ControllerRelation.ANY and stream.accept_phrase("a player controls"):
        each = PlayerScope.EACH_PLAYER
    else:
        return None
    count = Value(kind=ValueKind.COUNT, filter=replace(spec, controller=ControllerRelation.YOU))
    return Value(kind=ValueKind.MOST_OF_A_PLAYER, players=PlayerFilter(each), operands=(count,))


def parse_value(stream: Stream) -> Value | None:
    """A number, X, or a counted quantity like "the number of creatures"."""
    from .turn_tallies import turn_tally

    mark = stream.mark()

    if stream.accept("X"):
        return Value(kind=ValueKind.X)

    if stream.at("half", "twice") or stream.at_phrase("three times"):
        from .scaled_amounts import scaled_amount

        scaled = scaled_amount(stream)
        if scaled is not None or stream.at("half", "twice"):
            return scaled
        stream.reset(mark)  # "investigate three times": how often, not an amount

    if stream.accept_phrase("the greatest number of"):
        return _most_of_a_player(stream) or stream.reset(mark)

    if stream.accept_phrase("the difference between"):
        from .base_size import difference_between

        return difference_between(stream) or stream.reset(mark)

    if stream.accept_phrase("for each"):
        # "1 damage for each artifact you control" - the count *is* the amount.
        noun = _counted_noun(stream)
        if noun is not None:
            return noun
        spec = parse_object_filter(stream)
        if spec is not None:
            return Value(kind=ValueKind.COUNT, filter=spec)
        players = parse_player_filter(stream)[0]
        if players is not None:
            return Value(kind=ValueKind.PLAYER_COUNT, players=players)
        stream.reset(mark)
        return None

    for said in ("the chosen number", "the last chosen number", "the number chosen"):
        if stream.accept_phrase(said):
            return _arithmetic_tail(stream, Value(kind=ValueKind.CHOSEN_NUMBER))

    this_way = _amount_this_way(stream)
    if this_way is not None:
        return this_way

    if stream.accept_phrase("the amount of") or stream.accept_phrase("the total amount of") or stream.accept("the"):
        # "the amount of life you gained this turn", "the life that player lost this turn"
        life = turn_tally(stream) if stream.at("life") else None
        if life is not None:
            return _arithmetic_tail(stream, life)
        stream.reset(mark)

    remembered = _remembered_characteristic(stream)
    if remembered is not None:
        return _arithmetic_tail(stream, remembered)

    possessive = _possessive_characteristic(stream)
    if possessive is not None:
        return _arithmetic_tail(stream, possessive)

    devotion = _devotion_value(stream)
    if devotion is not None:
        return devotion

    superlative = _superlative_value(stream)
    if superlative is not None:
        return _arithmetic_tail(stream, superlative)

    total = _total_among(stream)
    if total is not None:
        return _arithmetic_tail(stream, total)

    look = stream.mark()
    if stream.accept_phrase("the amount of mana spent to cast"):
        # CR 601.2g: what was actually paid, which is not the mana value when
        # X or a cost modification was involved. The engine records it on the
        # spell as it is cast - on *which* spell is what the object phrase
        # says: "this spell" is the source, "that spell" the one a cast
        # trigger saw.
        spent = _of_object(stream, ValueKind.MANA_SPENT)
        if spent is not None:
            return spent
    stream.reset(look)

    if stream.at("any") and stream.peek(1).lower == "number":
        # "Discard any number of cards", "remove any number of +1/+1
        # counters": a quantity the player picks (CR 107.1c), zero or more.
        # It used to be read as "as many as there are", which is "all" - a
        # different instruction - so it is not a value at all. A clause that
        # can carry the choice reads the phrase as an object count
        # ("any number of target creatures") instead.
        return None

    if stream.accept_phrase("that many") or stream.accept_phrase("that much"):
        return _arithmetic_tail(stream, Value(kind=ValueKind.EVENT_AMOUNT))
    if stream.accept_phrase("that damage") or (stream.at_phrase("the damage dealt") and not stream.at_phrase("the damage dealt this way") and stream.accept_phrase("the damage dealt")):
        # "With mana value less than or equal to *that damage*" (Buster Sword)
        return Value(kind=ValueKind.EVENT_AMOUNT)

    for phrase in (
        "the number of colors in your commander's color identity",
        "the number of colors in your commanders' color identity",
        "the number of colours in your commander's colour identity",
    ):
        if stream.accept_phrase(phrase):
            return Value(kind=ValueKind.COMMANDER_COLOUR_IDENTITY)

    for phrase in ("the total of those results", "the result", "that result"):
        if stream.at_phrase(phrase):
            stream.accept_phrase(phrase)
            if not stream.at("of"):
                # CR 706.2, 706.4: of the dice just rolled, modifiers and all.
                return _arithmetic_tail(stream, Value(kind=ValueKind.DIE_ROLL_RESULT))
            stream.reset(mark)

    if stream.accept_phrase("the number of") or stream.accept_phrase("a number of"):
        noun = _counted_noun(stream)
        if noun is not None:
            return _arithmetic_tail(stream, noun)
        # "the number of colors among permanents you control" (Aurora
        # Awakener, Moonveil Regent): distinct colours, as "for each color
        # among" already reads (COLOURS_AMONG).
        look = stream.mark()
        if stream.accept("colors", "colours") and stream.accept("among"):
            among = parse_object_filter(stream)
            if among is not None:
                return _arithmetic_tail(stream, Value(kind=ValueKind.COLOURS_AMONG, filter=among))
        stream.reset(look)
        # "The number of counters on this creature": of every kind.
        counter = "*" if stream.at_phrase("counters on") and stream.accept("counters") else _counter_type(stream)
        if counter:
            # "the number of +1/+1 counters on it" counts counters, not
            # objects - a different question with the same wording. Whose
            # counters is the object phrase after "on".
            if not stream.accept("on"):
                stream.reset(mark)
                return None
            counted = _of_object(stream, ValueKind.COUNTERS, counter_type=counter)
            if counted is None:
                stream.reset(mark)
                return None
            return _arithmetic_tail(stream, counted)
        spec = parse_object_filter(stream)
        if spec is not None:
            return _arithmetic_tail(stream, Value(kind=ValueKind.COUNT, filter=spec))
        stream.reset(mark)
        return None

    amount = stream.accept_number()
    if amount is not None:
        # "2 plus the sacrificed creature's mana value" (Eldritch Evolution,
        # Birthing Pod): the number leads and the value follows, the other
        # way round from ``_arithmetic_tail``'s "... plus one".
        look = stream.mark()
        if stream.accept("plus"):
            operand = parse_value(stream)
            if operand is not None and not operand.is_constant:
                return Value(kind=ValueKind.SUM, operands=(Value.of(amount), operand))
            stream.reset(look)
        elif stream.accept("minus"):  # "3 minus the number of cards in their hand" (The Rack)
            operand = parse_value(stream)
            if operand is not None and not operand.is_constant:
                return Value(kind=ValueKind.DIFFERENCE, operands=(Value.of(amount), operand))
            stream.reset(look)
        # "discard one of them" - the count is the whole quantity and "of
        # them" says which pile, which the effect already knows.
        look = stream.mark()
        if stream.accept("of"):
            if not (
                stream.accept("them", "those", "it")
                or stream.accept_phrase("those cards")
                or stream.accept_phrase("these cards")
            ):
                stream.reset(look)
        return Value.of(amount)

    if stream.accept_phrase("equal to"):
        return parse_value(stream)

    # "the power of the card you exiled", "the sacrificed creature's toughness".
    # The possessive and the "of" form mean the same thing and both appear.
    for phrase, kind in (
        ("the power of", ValueKind.POWER),
        ("the toughness of", ValueKind.TOUGHNESS),
        ("the mana value of", ValueKind.MANA_VALUE),
    ):
        if stream.accept_phrase(phrase):
            owned = _of_object(stream, kind)
            if owned is None:
                stream.reset(mark)
                return None
            return _arithmetic_tail(stream, owned)

    life_this_turn = _life_this_turn(stream)
    if life_this_turn is not None:
        return life_this_turn

    if stream.accept_phrase("your life total"):
        return Value(kind=ValueKind.LIFE_TOTAL)
    if stream.accept_phrase("the number of"):
        spec = parse_object_filter(stream)
        if spec is not None:
            return Value(kind=ValueKind.COUNT, filter=spec)
        stream.reset(mark)
        return None
    if stream.accept_phrase("the number of cards in your hand"):
        return Value(kind=ValueKind.CARDS_IN_HAND, players=PlayerFilter(PlayerScope.YOU))

    stream.reset(mark)
    return None


def colour_among_tail(stream: Stream) -> bool:
    """"of any color among legendary permanents you control".

    The menu is the colours present on some set of permanents. Which set it
    is changes nothing the grammar can act on - the engine reads the board at
    resolution either way - so the phrase is consumed and the mana is "any
    colour", which is what the ability offers.
    """
    mark = stream.mark()
    if not stream.accept("among"):
        return False
    if parse_object_filter(stream) is None:
        stream.reset(mark)
        return False
    return True


def could_produce_tail(stream: Stream) -> bool:
    """A relative clause narrowing "any color" to what some source can make.

    "That a land you control could produce", "that a land an opponent
    controls could produce", "that a Plains could produce" - the list of
    these was written out card by card and was always one short. Which
    source it names changes nothing the grammar can act on: the engine
    settles the available colours from the board at resolution either way.
    """
    mark = stream.mark()
    if not stream.accept("that", "which"):
        return False
    steps = 0
    while not stream.done and steps < 10:
        if stream.accept_phrase("could produce") or stream.accept_phrase(
            "could add"
        ):
            return True
        if stream.peek().text in (".", ";", ":", ","):
            break
        stream.next()
        steps += 1
    stream.reset(mark)
    return False


def parse_zone(stream: Stream) -> Zone | None:
    """"your graveyard", "the battlefield", "their libraries"."""
    mark = stream.mark()
    stream.accept("the", "your", "their", "its", "a", "an")
    stream.accept("owner's", "owners", "owners'", "controller's")
    token = stream.peek()
    if token.lower in ZONE_WORDS:
        stream.next()
        zone = ZONE_WORDS[token.lower]
        if zone is Zone.COMMAND:
            # "the command zone": the zone's name is two words (CR 408.1).
            stream.accept("zone")
        return zone
    stream.reset(mark)
    return None

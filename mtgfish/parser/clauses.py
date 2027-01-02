"""The effect grammar: one sentence in, one Effect tree out.

Each clause is a small function that either consumes a sentence and returns an
``Effect``, or consumes nothing and returns ``None``. They are tried in
registration order and the first that succeeds wins, so more specific patterns
register before more general ones - "destroy all creatures" is not a special
case of "destroy target creature", but "deal N damage to each opponent" *is*
close enough to "deal N damage to target creature" that order decides.

Every clause returns an opcode the engine executes. There is no clause here
whose output the engine cannot run, and the test suite proves it by walking the
registry against ``EXECUTORS``.
"""

from __future__ import annotations

import collections
import re
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import Callable

from ..rules.cr600_spells_and_abilities.effects import CONTINUOUS_KINDS, CopyExceptions, Effect, EffectKind, TokenSpec
from ..rules.kernel.enums import CardType, Color, Duration, Supertype, Zone
from ..rules.kernel.query import (
    ConditionKind,
    ControllerRelation,
    ObjectFilter,
    PlayerFilter,
    PlayerScope,
    Value,
    ValueKind,
)
from .counter_moves import and_the_same, choice_of_counters, its_own_counters, put_as_many, remove_all, were_removed, without_the_same
from .exchanges import double_life, exchange
from .nouns import (
    _known_card_name,
    BASIC_LAND_TYPES,
    COLOUR_WORDS,
    SELF_NOUNS,
    SUPERTYPE_WORDS,
    TYPE_WORDS,
    chosen_count,
    parse_comparison,
    _with_the_source,
    parse_description,
    parse_object_filter,
    parse_player_filter,
    parse_target,
    parse_value,
    parse_zone,
    singular,
)
from .permissions import AMONG_THOSE, _any_mana, cast_by_paying, cards_somewhere, exiled_with_this, in_static_text, standing
from .keyword_costs import NEEDS_A_COST, cost_from_mana_value, cost_said_next, keyword_cost_tail
from .scaled_amounts import HALVES, half_of_a_library, half_of_theirs, rounding_tail, scaled_amount
from .who_did import picks_players
from .tokens import ORDINALS, Stream, TokenKind

Clause = Callable[[Stream], "Effect | None"]
CLAUSES: list[tuple[str, Clause]] = []

#: How many times each clause raised rather than returning cleanly. A raising
#: clause is a bug in the grammar, not a card the grammar cannot read, and the
#: two are indistinguishable from the outside without this.
CLAUSE_ERRORS: collections.Counter[str] = collections.Counter()

#: When true, a clause that raises propagates instead of being swallowed.
#: Tests turn this on so a broken rule fails loudly rather than quietly
#: reducing coverage.
STRICT_CLAUSES = False

YOU = PlayerFilter(PlayerScope.YOU)
SELF = ObjectFilter(source_only=True)
#: CR 115.4: "any target" means a creature, player, planeswalker or battle.
#: Modelled as the object types, because the engine's damage executor already
#: handles a player target through ``players``.
#:
#: Handed out as a fresh copy (``replace(ANY_TARGET)``) each time it is
#: read: two instructions holding the *same* filter object are one word
#: "target" read as two verbs (``compile._share_targets``), and two separate
#: "any target"s sharing this constant would be merged into one choice.
ANY_TARGET = ObjectFilter(
    types_any=CardType.CREATURE | CardType.PLANESWALKER | CardType.BATTLE,
    includes_players=True,
)


def clause(name: str):
    """Register a clause pattern. Order of registration is order of attempt."""

    def decorate(fn: Clause) -> Clause:
        CLAUSES.append((name, fn))
        return fn

    return decorate


@clause("play-permission")
def _play_permission(stream: Stream) -> Effect | None:
    """Permission to play cards from elsewhere; first, so that a sentence the
    general "you may" also reads to its end is read as the permission."""
    from .permissions import play_permission

    return play_permission(stream)


@clause("repeat-process")
def _repeat_process(stream: Stream) -> Effect | None:
    """"Repeat this process", "repeat the following process X times"."""
    from .processes import repeat_process

    return repeat_process(stream)


@clause("vote")
def _vote(stream: Stream) -> Effect | None:
    """"Starting with you, each player votes for time or money" (CR 701.38)
    and "for each time vote, ..."."""
    from .votes import additional_vote, for_each_vote, vote

    return vote(stream) or for_each_vote(stream) or additional_vote(stream)


@clause("delayed-ability")
def _delayed_ability(stream: Stream) -> Effect | None:
    """"When you next cast a creature spell this turn, ...", "until end of
    turn, whenever ...": a triggered ability of its own (CR 603.7)."""
    if not stream.at("when", "whenever", "until", "at"):
        return None
    from .delayed_abilities import delayed_ability, each_combat_this_turn

    return each_combat_this_turn(stream) if stream.at("at") else delayed_ability(stream)


def parse_effect(stream: Stream) -> Effect | None:
    """One effect, or ``None`` with the cursor untouched.

    The clause that consumes the **most tokens** wins, not the one that
    happens to be registered first. Oracle text is full of specific forms that
    begin exactly like general ones - "You may cast spells as though they had
    flash" starts like "You may <do something>", "You may play an additional
    land" likewise - and under first-match-wins the general clause ate the
    prefix and stranded the rest, failing an ability the grammar could read
    perfectly well.

    Registration order then decides ties only, which keeps the behaviour
    predictable when two clauses genuinely read the same span.
    """
    stream.skip_punct(",", ";")
    if stream.done:
        return None

    start = stream.mark()
    best: Effect | None = None
    best_end = start

    for _name, fn in CLAUSES:
        stream.reset(start)
        stream.while_source = False
        try:
            effect = fn(stream)
        except Exception:  # noqa: BLE001
            # A clause that raises looks exactly like a clause that declined,
            # which hid a NameError in a brand-new rule behind "this card does
            # not parse". Counted so a diagnostic can say so, and re-raised
            # when the caller asks - tests do.
            CLAUSE_ERRORS[_name] += 1
            if STRICT_CLAUSES:
                raise
            continue
        if effect is None or (stream.while_source and not _keeps_its_while(effect)):
            continue
        if stream.mark() > best_end:
            best, best_end = effect, stream.mark()

    stream.reset(best_end if best is not None else start)
    if best is not None:
        best = _player_target_in_filter(best, stream.tokens[start:best_end])
        best = _keep_the_target(best, stream.tokens[start:best_end])
        best = _asked_of_the_spell(best)
    return best


def _asked_of_the_spell(effect: Effect) -> Effect:
    """"Spells you cast *from exile* have convoke", "... *from your
    graveyard* cost {1} less": the spell is on the stack by then, and was cast
    from there (CR 601.2a)."""
    spec = effect.targets
    if effect.kind not in (EffectKind.GRANT_ABILITY, EffectKind.MODIFY_COST) or spec is None or spec.is_ability is not False:
        return effect
    if not spec.zones or Zone.STACK in spec.zones or Zone.BATTLEFIELD in spec.zones or spec.cast_from:
        return effect
    owner = ControllerRelation.ANY if spec.owner is spec.controller else spec.owner
    return replace(effect, targets=replace(spec, zones=frozenset({Zone.STACK}), cast_from=spec.zones, owner=owner))


#: "The target of", "becomes a target", "each target", "abilities that target it": the word, but not one chosen.
_NOT_A_CHOICE_BEFORE = frozenset({"that", "the", "a", "single", "each", "every", "new", "another's", "same", "legal", "could"})


def targets_said(tokens) -> list[int]:
    """Where a text says "target" of something it has chosen (CR 115.1),
    outside quotations: "target creature", not "becomes the target"."""
    said, quoted = [], False
    for i, token in enumerate(tokens):
        if token.text == '"':
            quoted = not quoted
        elif token.lower == "target" and not quoted:
            before = tokens[i - 1].lower if i else ""
            after = tokens[i + 1].lower if i + 1 < len(tokens) else ""
            if before not in _NOT_A_CHOICE_BEFORE and after not in ("of", "beyond"):
                said.append(i)
    return said


def _targets_nothing(effects) -> bool:
    """No step targets, and none is a placeholder, whose words the engine reads."""
    nodes = [node for effect in effects for node in effect.walk()]
    # A delayed trigger's own ability chooses its targets as it triggers.
    nodes += [n for node in nodes if node.kind is EffectKind.DELAYED_TRIGGER for a in node.granted_abilities for e in a.effects for n in e.walk()]
    return not any(node.is_targeted or node.kind in (EffectKind.DUMMY, EffectKind.UNPARSED) for node in nodes)


_TARGET_SCOPES = (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT)


def _keep_the_target(effect: Effect, tokens) -> Effect:
    """An instruction whose reader took the noun and dropped its "target"
    (F206), so nothing was chosen and it applied to all or to the wrong ones:
    "target opponent creates a token", "prevent all damage that would be dealt
    by target creature", "you may cast target instant card from your
    graveyard". The choice comes first (CR 115.1)."""
    if len(targets_said(tokens)) != 1 or not _targets_nothing([effect]):
        return effect
    named = [node for node in effect.walk() if node.players is not None and node.players.scope in _TARGET_SCOPES]
    if named == [effect] and effect.targets is None and not effect.children:
        return replace(effect, is_targeted=True)
    if len(named) == 1:
        chosen = Effect(EffectKind.NOTHING, players=named[0].players, is_targeted=True, text="choose target")

        def theirs(node: Effect) -> Effect:
            if node is named[0]:
                node = replace(node, players=PlayerFilter(PlayerScope.CHOSEN_PLAYER))
            return replace(node, children=tuple(theirs(child) for child in node.children))

        return Effect(EffectKind.SEQUENCE, children=(chosen, theirs(effect)), text=effect.text)
    if effect.kind is EffectKind.PREVENT_DAMAGE and effect.damage_source is not None and not effect.damage_source.remembered:
        chosen = Effect(EffectKind.NOTHING, targets=effect.damage_source, is_targeted=True, text="choose target")
        of_it = replace(effect, damage_source=ObjectFilter(remembered=True))
        return Effect(EffectKind.SEQUENCE, children=(chosen, of_it), text=effect.text)
    asked = effect.restrictions[0].subject if effect.kind is EffectKind.PERMISSION and len(effect.restrictions) == 1 else None
    if asked is not None and effect.targets is None and asked.zones == frozenset({Zone.GRAVEYARD}):
        cast_it = replace(effect.restrictions[0], subject=None)
        return replace(effect, targets=asked, is_targeted=True, restrictions=(cast_it,))
    return effect


def _that_target_players(stream: Stream, start: int, effects: list[Effect]) -> list[Effect]:
    """"... for each card in *target opponent's* hand", "the top card of
    *target player's* library", "among creatures *target opponent controls*":
    the player is chosen first, and the rest is about "that player" (F206)."""
    tokens = stream.tokens[start : stream.mark()]
    said = targets_said(tokens)
    if len(said) != 1 or not _targets_nothing(effects):
        return effects
    if len(effects) == 1 and (kept := _keep_the_target(effects[0], tokens)) is not effects[0]:
        return [kept]  # "... unless target opponent pays 3 life", read around the instruction
    at = said[0]
    whose = " ".join(token.lower for token in tokens[at + 1 : at + 3])
    scope = {"player": PlayerScope.TARGET_PLAYER, "opponent": PlayerScope.TARGET_OPPONENT}.get(whose.split("'")[0].split(" ")[0])
    if scope is None or not (whose.split(" ")[0].endswith("'s") or whose.endswith(" controls")):
        return effects
    word = "player's" if "'s" in whose.split(" ")[0] else "player"
    words = [replace(tokens[at], text="that"), replace(tokens[at + 1], text=word)]
    about = replace(stream, tokens=[*tokens[:at], *words, *tokens[at + 2 :]], pos=0)
    again = _effect_run(about, allow_or=False)
    if not again or not about.done:
        return effects
    chosen = Effect(EffectKind.NOTHING, players=PlayerFilter(scope), is_targeted=True, text="choose target")
    return [chosen, *again]


def _player_target_in_filter(effect: Effect, tokens) -> Effect:
    """"Destroy all enchantments target player controls" (Primeval Light),
    "Creatures target player controls get +2/+0" (How to Start a Riot).

    The noun reader takes "target player controls" as a controller relation
    with no player named, and nothing put the target on the instruction, so
    there was no player to choose and nothing to bind "that player" to. The
    player is the instruction's target (CR 115.1): marked here, once the
    clause that read the words is known.
    """
    words = [t.lower for t in tokens]
    scopes = []
    for i in range(len(words) - 2):
        if words[i] == "target" and words[i + 2] == "controls" and words[i + 1] in ("player", "opponent"):
            scopes.append(PlayerScope.TARGET_PLAYER if words[i + 1] == "player" else PlayerScope.TARGET_OPPONENT)
    # "... controls loses all abilities and becomes a Frog": several changes
    # to that one player's creatures, one target between them.
    leaves = [effect]
    while any(leaf.kind is EffectKind.SEQUENCE for leaf in leaves):
        leaves = [part for leaf in leaves for part in (leaf.children if leaf.kind is EffectKind.SEQUENCE else (leaf,))]
    spec = leaves[0].targets if leaves else None
    them = ObjectFilter(remembered=True)
    beside = [leaf for leaf in leaves if not leaf.is_targeted]
    if len(scopes) == 1 and len(beside) == 1 and len(leaves) > 1 and beside[0].players is None:
        # "2 damage to any target and 1 damage to each nonartifact creature
        # *target opponent controls*" (Seismic Wave): a target of its own.
        its = beside[0].targets
        if its is not None and its.controller in (ControllerRelation.SPECIFIC, ControllerRelation.OPPONENT):
            aimed_at = replace(
                beside[0], players=PlayerFilter(scope=scopes[0]), is_targeted=True,
                targets=replace(its, controller=ControllerRelation.SPECIFIC),
            )

            def put(part: Effect) -> Effect:
                return aimed_at if part is beside[0] else replace(part, children=tuple(put(child) for child in part.children))

            return put(effect)
    if (
        len(scopes) != 1
        or spec is None
        or spec.controller not in (ControllerRelation.SPECIFIC, ControllerRelation.OPPONENT)
        or any(leaf.players is not None or leaf.is_targeted or leaf.targets not in (spec, them) for leaf in leaves)
    ):
        return _counting_what_a_target_controls(effect, scopes)
    theirs = replace(spec, controller=ControllerRelation.SPECIFIC)

    def aimed(part: Effect) -> Effect:
        if part.kind is EffectKind.SEQUENCE:
            return replace(part, children=tuple(aimed(child) for child in part.children))
        return replace(part, players=PlayerFilter(scope=scopes[0]), is_targeted=True, targets=theirs)

    return aimed(effect)


def _counting_what_a_target_controls(effect: Effect, scopes: list) -> Effect:
    """"Draw a card for each tapped creature *target opponent controls*"
    (Theft of Dreams), "prevent all damage by creatures target opponent
    controls": the player is chosen first (CR 115.1a), and what is counted is
    that player's."""
    if len(scopes) != 1 or effect.kind is EffectKind.SEQUENCE:
        return effect
    if effect.players is not None and effect.players.scope in scopes:
        return effect  # chosen already (Clone Legion's "for each creature target player controls")
    named = {PlayerScope.TARGET_PLAYER: ControllerRelation.SPECIFIC, PlayerScope.TARGET_OPPONENT: ControllerRelation.OPPONENT}[scopes[0]]
    found = 0

    def theirs(value):
        nonlocal found
        if isinstance(value, tuple):
            return tuple(theirs(item) for item in value)
        if isinstance(value, ObjectFilter) and value.controller is named:
            found += 1
            return replace(value, controller=ControllerRelation.SPECIFIC)
        if isinstance(value, Value):
            return replace(value, filter=theirs(value.filter), operands=theirs(value.operands))
        return value

    counted = replace(
        effect, amount=theirs(effect.amount), amount2=theirs(effect.amount2), damage_source=theirs(effect.damage_source)
    )
    if found != 1:
        return effect
    player = Effect(EffectKind.NOTHING, players=PlayerFilter(scopes[0]), is_targeted=True, text="choose a player")
    return Effect(EffectKind.SEQUENCE, children=(player, counted), text=effect.text)


#: How many ``parse_effects`` are at work: a sentence inside another ("if you
#: do, ...") is part of what the outermost one reads.
_reading = 0


#: Whether "A. If ..., instead B." is read whole with each before the ordinary
#: reading, which came to nothing (``either_way``).
both_ways_first = False


@contextmanager
def either_way_first():
    global both_ways_first
    before, both_ways_first = both_ways_first, True
    try:
        yield
    finally:
        both_ways_first = before


@contextmanager
def an_ability_of_its_own():
    """While an ability written inside another one is read: it starts afresh."""
    global _reading
    outer, _reading = _reading, 0
    try:
        yield
    finally:
        _reading = outer


def parse_effects(stream: Stream) -> list[Effect] | None:
    """An ability's instructions, and "repeat this process" with the process
    it repeats (``processes``)."""
    global _reading
    from .processes import as_processes

    start = stream.mark()
    _reading += 1
    try:
        said = {t.lower for t in stream.tokens[start:]}
        if both_ways_first and "instead" in said:
            from .either_way import either_way

            effects = either_way(stream, start)
            if effects is not None:
                return effects
            stream.reset(start)
        effects = _parse_effects(stream)
        if not said.isdisjoint(("instead", "also")) and (
            effects is None or not stream.done or any(node.kind is EffectKind.UNPARSED for e in effects for node in e.walk())
        ):
            from .either_way import either_way, without_also

            stuck = stream.mark()
            again = either_way(stream, start) if "instead" in said else None
            if again is None and "also" in said:
                again = without_also(stream, start)
            if again is None:
                stream.reset(stuck)
            else:
                effects = again
    finally:
        _reading -= 1
    return effects if effects is None or _reading else as_processes(effects)


def _parse_effects(stream: Stream) -> list[Effect] | None:
    """Every effect in a sentence, in order.

    Returns ``None`` if anything is left unconsumed. That is the
    full-consumption rule, and it is the single most important line in the
    parser: an ability the grammar only partly understood must not fire at all.

    On failure the cursor is left *where the parser got stuck*, not rewound to
    the start. That distinction is what makes the coverage report a work queue
    rather than a histogram of first words - "1,200 abilities stopped at
    'instead'" names a rule to write; "1,200 stopped at 'Whenever'" names
    nothing.
    """
    start = stream.mark()
    otherwise = _otherwise_at(stream)
    if otherwise is not None:
        effects = _with_otherwise(stream, otherwise)
        if effects is not None:
            return _one_shuffle(effects)
        stream.reset(start)
        effects = _otherwise_if_you_dont(stream, otherwise)
        if effects is not None:
            return _one_shuffle(effects)
        stream.reset(start)
    first = without_the_same(stream)
    if first is not None:
        done = parse_effects(first)
        both = and_the_same(done) if done and first.done else None
        if both is not None:
            stream.reset(len(stream.tokens))
            return both
    effects = _effect_run(stream, allow_or=False)
    if effects is not None:
        effects = _limited_x(effects)
        effects = _the_spell_copied(_as_they_are_copied(_done_to_the_exiled(effects)), stream.tokens[start : stream.pos])
        from .asked_more import settled

        from .entering_with import as_they_enter

        effects = [_that_many_of_its(each) for each in _asked_of_each(_those_the_roll_counted(effects))]
        effects = settled(effects, " ".join(t.lower for t in stream.tokens[start : stream.mark()]))
        effects = _unless_it_can_be_done(_if_it_was_yours(its_own_counters(effects)))
        if effects is None:
            return None
        return _one_shuffle(_that_target_players(stream, start, _all_that_was_revealed(_into_the_offer(as_they_enter(_the_rest_outside(_it_is_this_card(effects)))))))

    # "Sacrifice an artifact *or* discard a card." A sentence whose effects
    # are joined by "or" is a choice between them, not a sequence of them -
    # doing both would be a strictly stronger card. Tried only after the
    # ordinary reading has failed, so no sentence that already parsed changes
    # meaning; and wrapped in a mode choice rather than chained, so the
    # engine picks one.
    stuck = stream.mark()
    if not stream.at("or"):
        # The retry below re-parses the whole sentence, which is the single
        # most expensive thing this module does. It can only ever help when
        # the parse died *on* the conjunction, so that is the only case worth
        # paying for - without this guard the second pass ran on every
        # unreadable sentence in the pool and cost 40% of the parse time.
        stream.reset(stuck)
        return None

    stream.reset(start)
    joins: list[str] = []
    chosen = _effect_run(stream, allow_or=True, joins=joins)
    if chosen is None:
        stream.blocked = max(stream.blocked, stuck)
        stream.reset(stuck)
        return None
    if len(chosen) < 2:
        return chosen
    grouped = _group_choices(chosen, joins)
    if grouped is not None:
        return grouped
    return [
        Effect(
            EffectKind.CHOOSE_MODE,
            children=tuple(chosen),
            players=YOU,
            text="one of several",
        )
    ]


def _those_the_roll_counted(effects: list[Effect]) -> list[Effect]:
    """"Roll a d20 and add the number of creature cards in your graveyard that
    were put there from the battlefield this turn. ... | 15+ | Return *those
    cards* from your graveyard to the battlefield" (Revivify)."""
    added = effects[0].dice_add if effects else None
    if added is None or added.kind is not ValueKind.COUNT or added.filter is None or added.filter.zones != {Zone.GRAVEYARD}:
        return effects

    def named(row: Effect) -> Effect:
        first = row.children[0] if row.kind is EffectKind.CONDITIONAL and row.children else None
        if first is None or first.from_zone is not Zone.GRAVEYARD or first.targets is None or not first.targets.remembered:
            return row
        return replace(row, children=(replace(first, targets=added.filter), *row.children[1:]))

    return [effects[0], *map(named, effects[1:])]


def _asked_of_each(effects: list[Effect]) -> list[Effect]:
    """"For each nonland card exiled this way, put a number of time counters
    on that card .... If *it* doesn't have suspend, it gains suspend." (The
    Parting of the Ways): "it" is each of them in turn, not all of them if any."""
    out: list[Effect] = []
    for effect in effects:
        before = out[-1] if out else None
        if (
            before is not None
            and before.kind is EffectKind.REPEAT
            and effect.kind is EffectKind.CONDITIONAL
            and effect.condition.kind is ConditionKind.REMEMBERED_MATCHES
            and effect.condition.filter is not None
            and effect.condition.filter.lacks_keyword
        ):
            out[-1] = replace(before, children=(*before.children, effect))
        else:
            out.append(effect)
    return out


def _that_many_of_its(effect: Effect) -> Effect:
    """"If its mana value was 1 or greater, you may remove *that many* reprieve
    counters from this creature" (Magnanimous Magistrate)."""
    asked = effect.condition.filter
    if effect.kind is not EffectKind.CONDITIONAL or effect.condition.kind is not ConditionKind.REMEMBERED_MATCHES or asked is None:
        return effect
    if asked.mana_value is None or replace(asked, mana_value=None) != ObjectFilter(remembered=True, zones=frozenset()):
        return effect
    its = Value(kind=ValueKind.MANA_VALUE, filter=ObjectFilter(remembered=True))

    def counted(node: Effect) -> Effect:
        children = tuple(map(counted, node.children))
        if node.kind is EffectKind.REMOVE_COUNTERS and node.amount is not None and node.amount.kind is ValueKind.EVENT_AMOUNT:
            node = replace(node, amount=its)
        return replace(node, children=children) if children != node.children else node

    return counted(effect)


def _otherwise_at(stream: Stream) -> int | None:
    """Where a sentence of this text starts "Otherwise," (not one in a quotation)."""
    quoted = False
    for i in range(stream.pos, len(stream.tokens)):
        token = stream.tokens[i]
        if token.text == '"':
            quoted = not quoted
        elif token.text == "|":
            return None  # a results table: each row is read by itself
        elif not quoted and token.lower == "otherwise" and i > stream.pos and stream.tokens[i - 1].text in (".", '"'):
            return i if i + 1 < len(stream.tokens) and stream.tokens[i + 1].text == "," else None
    return None


def _otherwise_if_you_dont(stream: Stream, at: int) -> list[Effect] | None:
    """"If it's a land card, you may put it onto the battlefield tapped.
    *Otherwise*, put it into your hand." (Fecund Greenshell): a land kept back
    goes to your hand too, as the card's rulings have it, and the words are
    "If you don't," - as they are after "You may sacrifice a Food. If you do,
    target creature gets +4/+4. *Otherwise*, that creature gets +2/+2"."""
    head = replace(stream, tokens=stream.tokens[:at])
    effects = parse_effects(head)
    if not effects or not head.done:
        return None
    asked = effects[-1]
    if asked.kind is EffectKind.IF_YOU_DO:
        if asked.otherwise or any(node.kind is EffectKind.CONDITIONAL for node in asked.walk()):
            return None
    elif asked.kind is EffectKind.CONDITIONAL:
        offered = asked.children[0] if len(asked.children) == 1 else None
        if asked.otherwise or offered is None or offered.kind is not EffectKind.OPTIONAL:
            return None
    elif asked.kind is not EffectKind.OPTIONAL or asked.condition.kind is ConditionKind.ALWAYS:
        return None
    instead = Stream.of("if you don't,").tokens
    end = _full_stop_after(stream, at)
    plain = replace(stream, tokens=[*stream.tokens[:at], *(t for t in instead if t.text != ""), *stream.tokens[at + 2 : end + 1]])
    effects = parse_effects(plain)
    if not effects or not plain.done:
        return None
    if (
        asked.kind is EffectKind.CONDITIONAL
        and len(effects) > 2
        and effects[-1].kind is EffectKind.IF_YOU_DONT
        and effects[-3].kind is EffectKind.CONDITIONAL
        and any(node.kind is EffectKind.OPTIONAL for node in effects[-3].walk())
    ):
        # "If it's a Bison card, you may put it onto the battlefield. If it's
        # a creature card, you may reveal it and put it into your hand.
        # Otherwise, ..." (Bison Whistle): the second isn't offered for a card
        # already put somewhere.
        effects[-2:] = [Effect(EffectKind.IF_YOU_DONT, children=tuple(effects[-2:]), text="if you don't")]
    if asked.kind is not EffectKind.IF_YOU_DO and not any(
        e.kind is EffectKind.IF_YOU_DONT and _speaks_of_it(e.children) for e in effects
    ):
        return None  # "Otherwise, draw a card": whether that's for a card kept back too isn't said
    if asked.kind is EffectKind.IF_YOU_DO:
        effects = _of_the_one_targeted(effects)
    return _after_otherwise(stream, end, effects)


def _of_the_one_targeted(effects: list[Effect]) -> list[Effect]:
    """"If you do, target creature gets +4/+4. Otherwise, *that creature* gets
    +2/+2" (Pippin's Bravery): the target is chosen whichever happens (CR
    601.2c), so the other branch is about it, not about the Food."""
    if len(effects) < 2 or effects[-1].kind is not EffectKind.IF_YOU_DONT or effects[-2].kind is not EffectKind.IF_YOU_DO:
        return effects
    targeted = [e for e in effects[-2].children if e.is_targeted and e.targets is not None]
    if len(targeted) != 1:
        return effects
    aim = targeted[0].targets
    others = tuple(
        replace(e, targets=aim, is_targeted=True, same_target=True) if e.targets is not None and e.targets.remembered and not e.is_targeted else e
        for e in effects[-1].children
    )
    return [*effects[:-1], replace(effects[-1], children=others)]


def _full_stop_after(stream: Stream, at: int) -> int:
    """Where the sentence at ``at`` has its full stop, quotes aside."""
    end, quoted = at, False
    while end < len(stream.tokens) and (quoted or stream.tokens[end].text != "."):
        quoted ^= stream.tokens[end].text == '"'
        end += 1
    return end


def _with_otherwise(stream: Stream, at: int) -> list[Effect] | None:
    """"If it's a land card, put it onto the battlefield. Otherwise, put that
    card into your hand." (CR 608.2c): the sentence is the other branch of the
    question asked just before it.

    Unread, rather than guessed: after "if it's a land card, you *may* put it
    onto the battlefield", where "otherwise" may be the land kept back too;
    after two questions in a row ("If it was a creature card, A. If it was a
    land card, B. Otherwise, C."); where the branch speaks of what the first
    one targeted, or of "that much"; and where what comes after speaks of
    "it", which is whatever either branch made it. A static ability's ("...
    has trample as long as ... . Otherwise, it has hexproof") is not one
    instruction after another.
    """
    head = replace(stream, tokens=stream.tokens[:at])
    effects = parse_effects(head)
    if not effects or not head.done:
        return None
    asked = effects[-1]
    if asked.kind not in (EffectKind.CONDITIONAL, EffectKind.IF_YOU_DO) or asked.otherwise or asked.keywords:
        return None
    chained = len(effects) > 1 and effects[-2].kind is asked.kind is EffectKind.CONDITIONAL
    if chained and (
        effects[-2].otherwise
        or (len(effects) > 2 and effects[-3].kind is EffectKind.CONDITIONAL)
        or any(node.is_targeted or node.kind is EffectKind.OPTIONAL for node in (*effects[-2].walk(), *asked.walk()))
    ):
        return None
    done = [node for child in asked.children for node in child.walk()]
    if asked.kind is EffectKind.CONDITIONAL and any(node.kind is EffectKind.OPTIONAL for node in done):
        return None
    end = _full_stop_after(stream, at)
    sentence = replace(stream, tokens=stream.tokens[: end + 1], pos=at + 2)
    other = parse_effects(sentence)
    if not other or not sentence.done:
        return None
    if any(node.is_targeted for node in done) and _speaks_of_it(other):
        return None
    named = " ".join(token.lower for token in stream.tokens[at : end])
    if "that much" in named or "that many" in named:
        return None
    others = [node for effect in other for node in effect.walk()]
    if any(node.kind in CONTINUOUS_KINDS and node.duration is Duration.PERMANENT for node in (*done, *others)):
        return None
    inner = asked.children[0] if len(asked.children) == 1 else None
    if asked.kind is EffectKind.IF_YOU_DO and inner is not None and inner.kind is EffectKind.CONDITIONAL:
        # "If a land was destroyed this way, A. Otherwise, B.": B when nothing
        # was destroyed, and when what was is no land.
        if inner.otherwise or any(node.is_targeted for node in others):
            return None
        asked = replace(asked, children=(replace(inner, otherwise=tuple(other)),))
    if chained:
        # "If it was a creature card, A. If it was a land card, B. Otherwise,
        # C." (Misfortune Teller): C when it was neither; A and B when both.
        if any(node.is_targeted for node in others):
            return None
        first = effects[-2]
        effects[-2:] = [replace(first, children=(*first.children, asked), otherwise=(replace(asked, otherwise=tuple(other)),))]
        return _after_otherwise(stream, end, effects)
    effects[-1] = replace(asked, otherwise=tuple(other))
    return _after_otherwise(stream, end, effects)


def _after_otherwise(stream: Stream, end: int, effects: list[Effect]) -> list[Effect] | None:
    """What comes after the "Otherwise" sentence, which speaks of nothing the
    branches did: "Then if *this enchantment* has three or more invitation
    counters on it, transform *it*" (Wedding Announcement) names its own."""
    stream.pos = min(end + 1, len(stream.tokens))
    if not stream.done:
        look = stream.mark()
        itself = stream.accept_phrase("then if this")
        stream.reset(look)
        rest = parse_effects(stream)
        if rest is None or not stream.done:
            return None
        if itself and len(rest) == 1 and rest[0].kind is EffectKind.CONDITIONAL:
            rest = [replace(rest[0], children=tuple(replace(c, targets=SELF) if c.targets is not None and c.targets.remembered else c for c in rest[0].children))]
        if _speaks_of_it(rest):
            return None
        effects.extend(rest)
    return effects


def _speaks_of_it(effects: list[Effect]) -> bool:
    """Whether any of these is about something named before ("it", "that card")."""
    return any(
        spec is not None and spec.remembered
        for effect in effects
        for node in effect.walk()
        for spec in (node.targets, node.damage_source)
    )


def _group_choices(effects: list[Effect], joins: list[str]) -> list[Effect] | None:
    """Only the effects joined by "or" are the choice; the rest follow it.

    "You may sacrifice an artifact or discard a card. If you do, draw a card."
    (Chandra, Spark Hunter): the choice is between the first two, and the
    draw comes after whichever was done. Wrapping every effect of the
    ability in the choice made the draw a third option. A comma list ending
    in "or" is one choice ("sacrifice a creature, discard a card, or pay 4
    life"). A leading "you may" covers the whole choice ("you may X or Y" -
    neither is required), so an optional first option is hoisted over it.

    ``joins[i]`` is how effect ``i`` was joined to the one before: "or",
    "comma", or "seq". None - the caller keeps the old reading - when the
    lists don't line up (a later pass merged or split effects), or when the
    first effect itself came after an "or" (the sentence was split inside a
    disjunction, and no grouping of its pieces is a reading).
    """
    if len(joins) != len(effects) or "or" not in joins or joins[0] == "or":
        return None
    groups: list[list[int]] = []
    for i, joined in enumerate(joins):
        if joined == "or" and groups:
            groups[-1].append(i)
        else:
            groups.append([i])
    # A comma list before the "or" belongs to the choice.
    k = len(groups) - 1
    while k > 0:
        group = groups[k]
        if len(group) > 1:
            while k > 0 and joins[group[0]] == "comma" and len(groups[k - 1]) == 1:
                group[:0] = groups.pop(k - 1)
                k -= 1
        k -= 1

    out: list[Effect] = []
    for group in groups:
        run = [effects[i] for i in group]
        if len(run) == 1:
            out.append(run[0])
            continue
        first = run[0]
        hoist = (
            first.kind is EffectKind.OPTIONAL
            and len(first.children) == 1
            and not any(e.kind is EffectKind.OPTIONAL for e in run[1:])
        )
        options = (first.children[0], *run[1:]) if hoist else tuple(run)
        choice = Effect(
            EffectKind.CHOOSE_MODE, children=options, players=YOU, text="one of several"
        )
        out.append(replace(first, children=(choice,)) if hoist else choice)
    return out


#: Verbs an object is the subject of, which can follow "and" with that
#: subject left out: "gains flying *and becomes blue*".
_OBJECT_VERBS = frozenset({
    "becomes", "become", "gains", "gain", "gets", "get", "loses", "lose", "has", "have", "can't", "attacks", "attack",
    "blocks", "block", "doesn't", "don't", "must", "isn't", "aren't", "is", "are", "can", "assigns", "assign",
})


def _same_object_again(stream: Stream, effects: list[Effect], said: int) -> Effect | None:
    """"Target creature gains flying *and becomes blue* until end of turn":
    the clause at the cursor, about the object the clause at ``said`` named.

    Read with that subject put back, on the very same filter, so a target is
    one target (CR 115.3, 601.2c; ``_share_targets``). A duration at the end
    of the sentence is all its verbs' (CR 611.2)."""
    at = stream.mark()
    if stream.peek().lower not in _OBJECT_VERBS:
        return None
    subject = Stream(stream.tokens[said:at])
    spec, targeted = parse_target(subject)
    if spec is None or subject.mark() == 0 or subject.peek().lower not in _OBJECT_VERBS:
        return None
    before = effects[-1]
    # "creatures target player controls": the player is the target, and the
    # clause marks it (``_one_target_player``), so the words alone say.
    anchor = next((
        n.targets for e in reversed(effects) for n in e.walk()
        if n.targets == spec and (n.is_targeted == targeted or n.players is not None)
    ), None)
    if anchor is None:
        return None
    trial = Stream(stream.tokens[said : said + subject.mark()] + stream.tokens[at:])
    effect = parse_effect(trial)
    if effect is None or trial.mark() <= subject.mark():
        return None

    def on_the_same(node: Effect) -> Effect:
        node = replace(node, children=tuple(on_the_same(c) for c in node.children))
        return replace(node, targets=anchor) if node.targets == spec else node

    effect = on_the_same(effect)
    lasting = [n for n in before.walk() if n.kind in CONTINUOUS_KINDS]
    durations = {n.duration for n in effect.walk() if n.kind in CONTINUOUS_KINDS} - {Duration.PERMANENT}
    if durations and any(n.duration is Duration.PERMANENT for n in lasting):
        words = " ".join(t.lower for t in trial.tokens[: trial.mark()])
        if len(durations) != 1 or not ("until " in words or "for as long as" in words):
            return None  # "becomes blue and can't be blocked this turn": blue for how long?
        effects[-1] = _stamp(before, durations.pop())
    stream.reset(at + trial.mark() - subject.mark())
    return effect


def _effect_run(stream: Stream, *, allow_or: bool, joins: list[str] | None = None) -> list[Effect] | None:
    """The body of ``parse_effects``, with and without "or" as a separator."""
    effects: list[Effect] = []
    used_or = False
    said = 0  # where the last clause that names its own subject starts
    while True:
        gap = stream.mark()
        stream.skip_punct(",", ".", ";")
        if stream.done:
            break
        gap_text = [token.text for token in stream.tokens[gap:stream.mark()]]
        joined = "comma" if ("," in gap_text and "." not in gap_text) else "seq"
        if allow_or and stream.accept("or"):
            used_or = True
            joined = "or"
        elif stream.accept("then", "and"):
            joined = "seq"
        stream.skip_punct(",", ".", ";")
        if stream.done:
            break
        stuck = stream.mark()
        stream.mana_limit = None
        stream.offer_to_another_player = _offered_to_another_player(effects)
        stream.offer_to_anyone = bool(effects) and effects[-1].text == ANYONE_MAY
        try:
            effect = parse_effect(stream)
        finally:
            stream.offer_to_another_player = stream.offer_to_anyone = False
        if effect is None and joined != "or" and "." not in gap_text:
            effect = _to_another_target(stream, effects)
        shared = False
        if effect is None and joined != "or" and "." not in gap_text and effects:
            stream.reset(stuck)
            effect = _same_object_again(stream, effects, said)
            shared = effect is not None
        if not shared:
            said = stuck
        if effect is None:
            stream.reset(stuck)
            # Where no clause could match, which is the honest failure point.
            # Kept as a maximum because an outer clause may retry from further
            # back and its shallower give-up says less.
            stream.blocked = max(stream.blocked, stuck)
            return None
        same_sentence = not any(
            token.text == "." for token in stream.tokens[gap:stuck]
        )
        # The elided subject is the last one the sentence expressed. An
        # instruction with no player of its own - the NOTHING that "of their
        # choice" reads as, the "put it onto the battlefield" of a search -
        # did not express one.
        spoken = [e for e in map(_done_by_the_chosen, effects) if e.players is not None]
        if same_sentence and not spoken and effects and _said_its_owner(stream, gap):
            # "Its owner shuffles it into their library, then investigates."
            # (Blink): the owner does both.
            spoken = [replace(effects[-1], players=PlayerFilter(PlayerScope.OWNER_OF), is_targeted=False)]
        if spoken and same_sentence:
            effect = _elided_subject(_said_of_one(stream, stuck), effect, spoken[-1])
            if effect is None:
                stream.reset(stuck)
                stream.blocked = max(stream.blocked, stuck)
                return None
        effects.append(effect)
        if joins is not None:
            joins.append(joined)
        if stream.mana_limit is not None:
            limit = _mana_limit_dummy(stream)
            if limit is not None and any(n.kind is EffectKind.ADD_MANA for n in effect.walk()):
                # "Add one mana of any color that a land an opponent controls
                # could produce": the mana is read as any colour, and the
                # limit is tracked beside it (dummies.py, mana-colour-limit).
                effects.append(limit)
                if joins is not None:
                    joins.append("seq")
        if effect.kind is EffectKind.CONDITIONAL and "instead" in effect.keywords:
            if not _fold_instead(effects) and not _put_in_place(effects, stream.tokens, stuck, stream.mark()):
                stream.reset(stuck)
                stream.blocked = max(stream.blocked, stuck)
                return None
            if joins is not None:
                joins.pop()
        folding = effect.kind is EffectKind.NOTHING and next((_FOLDED[k] for k in effect.keywords if k in _FOLDED), None)
        if folding:
            if not folding(effects):
                stream.reset(stuck)
                stream.blocked = max(stream.blocked, stuck)
                return None
            if joins is not None:
                joins.pop()

        # Some clauses modify the effect just read rather than following it.
        # Read as siblings, "draw a card unless that player pays {1}" became
        # "draw a card" *and* something else entirely - which is how Rhystic
        # Study parsed into a cost increase.
        # "under its owner's control", "under your control" - a trailing
        # phrase on any effect that moves something. It had a reader,
        # reachable from exactly one clause, so every other way of moving a
        # permanent failed on it: return, exile-and-return, blink.
        #
        # Read *before* the modifiers, not after: it sits between the effect
        # and its "at the beginning of the next end step", so leaving it for
        # last put it in front of the delayed-trigger reader and every blink
        # in the format failed on its own timing clause.
        if _under_control(stream) == "owner" and effects[-1].kind in (
            EffectKind.PUT_ONTO_BATTLEFIELD, EffectKind.MOVE_ZONE,
        ):
            effects[-1] = replace(effects[-1], under_owners_control=True)
        # Some clauses modify the effect just read rather than following it.
        # Read as siblings, "draw a card unless that player pays {1}" became
        # "draw a card" *and* something else entirely - which is how Rhystic
        # Study parsed into a cost increase.
        for modifier in (
            rounding_tail,
            keyword_cost_tail,
            _in_any_order_tail,
            _face_down_tail,
            _arrives_tapped_tail,
            _arrives_with_counters_tail,
            _entering_attached,
            _for_each_tail,
            _unless_tail,
            _as_long_as_tail,
            _during_tail,
            _if_tail,
            _delayed_tail,
        ):
            changed = modifier(stream, effects[-1])
            if changed is not None:
                effects[-1] = changed
            if modifier is _arrives_tapped_tail and changed is not None and _under_control(stream) == "owner":
                # "return it to the battlefield tapped under its owner's control with ..."
                effects[-1] = replace(effects[-1], under_owners_control=True)
        if _under_control(stream) == "owner" and effects[-1].kind in (
            EffectKind.PUT_ONTO_BATTLEFIELD, EffectKind.MOVE_ZONE,
        ):
            effects[-1] = replace(effects[-1], under_owners_control=True)
        if (
            same_sentence
            and joined != "or"
            and len(effects) > 1
            and effects[-2].kind is EffectKind.OPTIONAL
            and effects[-1].kind not in _APART_FROM_A_MAY
            and not _is_the_rest(effects[-1])
            and not effects[-1].text.startswith(_X_DEFINITION)
            # "Each player may draw a card, then *each player who drew a card this way* gains 1 life."
            and not picks_players(effects[-1])
        ):
            # "You may pay {1} and discard a card": one offer, taken or
            # declined whole. Left outside it, the discard happened anyway.
            last = effects.pop()
            effects[-1] = replace(effects[-1], children=(*effects[-1].children, last))
            if joins is not None:
                joins.pop()
        if same_sentence and len(effects) > 1 and _follows_the_later_exile(effects[-2], effects[-1]):
            # "Exile it at end of combat, *then* return it to the battlefield
            # transformed" (Conqueror's Galleon): both happen then.
            last = effects.pop()
            effects[-1] = replace(effects[-1], children=(*effects[-1].children, last))
            if joins is not None:
                joins.pop()
        effects[-1:] = _questions_apart(effects[-1])
        if joins is not None:
            joins.extend(["seq"] * (len(effects) - len(joins)))
    if not effects or _named_target_lost(effects):
        return None
    if allow_or and not used_or:
        # Nothing changed, so let the caller keep the ordinary reading.
        return None
    return _bind_x(_attach_mana_restriction(effects))


def _it_is_this_card(effects: list[Effect]) -> list[Effect]:
    """"Transform this enchantment, then attach it to a creature you control"
    (Sidequest: Play Blitzball), "if this spell was cast from a graveyard,
    exile it, then put it onto the battlefield transformed" (Esper Origins):
    "it" is what was just said to be this card, whatever a trigger was about."""
    it, this = ObjectFilter(remembered=True), ObjectFilter(source_only=True)
    settled: list[Effect] = []
    for effect in effects:
        before = settled[-1] if settled else None
        if (
            effect.kind is EffectKind.ATTACH
            and effect.attached_to == it
            and before is not None
            and before.kind is EffectKind.TRANSFORM
            and before.targets == this
        ):
            effect = replace(effect, attached_to=this)
        elif (
            effect.kind is EffectKind.CONDITIONAL
            and effect.condition is not None
            and effect.condition.kind is ConditionKind.CAST_FROM
            and effect.children[0].kind is EffectKind.EXILE
        ):
            children = (
                replace(child, targets=this)
                if child.targets == it and child.kind in (EffectKind.EXILE, EffectKind.PUT_ONTO_BATTLEFIELD)
                else child
                for child in effect.children
            )
            effect = replace(effect, children=tuple(children))
        settled.append(effect)
    return settled


def _follows_the_later_exile(before: Effect, effect: Effect) -> bool:
    """Whether an instruction puts back what a delayed one before it exiles."""
    return (
        before.kind is EffectKind.DELAYED_TRIGGER
        and bool(before.children)
        and before.children[-1].kind is EffectKind.EXILE
        and effect.kind is EffectKind.PUT_ONTO_BATTLEFIELD
        and effect.targets is not None
        and effect.targets.remembered
    )


#: What an "and" or "then" after "you may ..." starts afresh rather than adds
#: to the offer: another offer ("and you may play lands from ..."), and a
#: question about the one just made. "Then put the rest on the bottom" isn't
#: part of an offer to reveal some of them either.
_APART_FROM_A_MAY = frozenset(
    {
        EffectKind.OPTIONAL,
        EffectKind.IF_YOU_DO,
        EffectKind.IF_YOU_DONT,
        EffectKind.REFLEXIVE_TRIGGER,
        EffectKind.PERMISSION,
        EffectKind.NOTHING,
    }
)


#: Marks an instruction done to one more target of the same verb, at the same
#: time ("Destroy target creature and target land"): "they" names both.
AND_TARGET = "and target"

_TAKES_ANOTHER_TARGET = frozenset({
    EffectKind.DESTROY, EffectKind.EXILE, EffectKind.TAP, EffectKind.UNTAP, EffectKind.GOAD, EffectKind.NOTHING, EffectKind.ADD_COUNTERS,
})


def _to_another_target(stream: Stream, effects: list[Effect]) -> Effect | None:
    """"Destroy target creature *and target land*." (Fumarole): the verb once,
    each target its own (CR 115.3, 601.2c)."""
    before = effects[-1] if effects else None
    if before is None or before.kind not in _TAKES_ANOTHER_TARGET or not before.is_targeted or before.targets is None:
        return None
    mark = stream.mark()
    targets, targeted = parse_target(stream)
    if targets is None or not targeted:
        stream.reset(mark)
        return None
    return replace(before, targets=targets, keywords=(*(k for k in before.keywords if k != AND_TARGET), AND_TARGET))


#: Instructions whose own object a later "it" names instead.
_NAMES_ANOTHER = frozenset({
    EffectKind.EXILE, EffectKind.RETURN_TO_HAND, EffectKind.PUT_ONTO_BATTLEFIELD, EffectKind.CREATE_TOKEN, EffectKind.MOVE_ZONE,
    EffectKind.SEARCH_LIBRARY, EffectKind.REVEAL, EffectKind.LOOK_AT_TOP, EffectKind.TOP_CARDS_UNTIL, EffectKind.SACRIFICE, EffectKind.DISCARD, EffectKind.TAP,
    EffectKind.UNTAP, EffectKind.DESTROY, EffectKind.ADD_COUNTERS, EffectKind.CAST_WITHOUT_PAYING, EffectKind.COPY_PERMANENT,
})


def _named_target_lost(effects: list[Effect]) -> bool:
    """"Choose target creature. Exile the top card of your library. You may
    have this deal damage to *that creature* equal to the exiled card's mana
    value." (Spark of Creativity): the engine remembers one thing at a time,
    and by then it is the card. Better unread than aimed at the wrong one."""
    chosen = next((i for i, e in enumerate(effects) if e.kind is EffectKind.NOTHING and e.is_targeted and e.targets is not None), None)
    if chosen is None:
        return False
    lost = False
    for effect in effects[chosen + 1 :]:
        nodes = list(effect.walk())
        if lost and any(spec is not None and spec.remembered for node in nodes for spec in (node.targets, node.damage_source, node.amount.filter)):
            return True
        lost = lost or any(
            node.kind in _NAMES_ANOTHER and AND_TARGET not in node.keywords and not (node.targets is not None and (node.targets.remembered or node.targets.source_only))
            for node in nodes
        )
    return False


def _stands_alone(effect: Effect) -> bool:
    """A later sentence in "if you do, A. B." that doesn't hang on A or on the
    answer: "Then if this enchantment has no hope counters on it, sacrifice
    it" (Dawn of a New Age)."""
    from ..rules.kernel.query import ConditionKind

    return (
        effect.kind is EffectKind.CONDITIONAL
        and effect.text == "if"
        and effect.condition.kind is ConditionKind.COUNTER_COUNT
    )


def _not_asked_here(effect: Effect, index: int) -> bool:
    """Whether the instruction at ``index`` of "If <question>, A. B." is a
    question of its own (CR 608.2c, auditor's F182): "If it's a creature
    card, A. If it's a land card, B." (Druidic Satchel) asks the same sort of
    thing twice, side by side. A trigger's own "if" ("At the beginning of
    combat, if another Human entered ..., A. Then if you control six or more
    Humans, B.") covers all of it (CR 603.4), so a different question is left
    as read; so is an instruction without one, which may belong to the same
    sentence ("put a +1/+1 counter on this creature and you gain 1 life",
    Scavenging Ooze)."""
    from ..rules.kernel.query import ConditionKind

    asked, child = effect.condition, effect.children[index]
    if effect.text != "if" or effect.keywords:
        return False
    if child.kind is not EffectKind.CONDITIONAL or child.text != "if" or child.keywords:
        return False
    plain = [c.operands[0].kind if c.kind is ConditionKind.NOT and c.operands else c.kind for c in (asked, child.condition)]
    return plain[0] is plain[1]


RESULTS_TABLE = "results table"


def _questions_apart(effect: Effect) -> list[Effect]:
    """"If you do, A. If you don't, B." and "If a land card was milled this
    way, A. If a creature card was milled this way, B.": two questions about
    the same step, side by side. "If you do" reads on to the end of the
    text, which put the second question inside the first, asked only when
    the answer to that one was yes (F130).
    """
    kind = effect.kind
    if kind is EffectKind.CONDITIONAL and not effect.otherwise:
        if effect.text == RESULTS_TABLE:
            return [effect]  # what a row says is all asked of that result
        # "If it's a land card, you may put it onto the battlefield. If you
        # don't put the card onto the battlefield, put it into your hand":
        # nor do you when it's no land card.
        for index, child in enumerate(effect.children):
            if index and child.kind is EffectKind.IF_YOU_DONT:
                return [replace(effect, children=effect.children[:index]), *effect.children[index:]]
            if index and _not_asked_here(effect, index):
                after = [part for later in effect.children[index:] for part in _questions_apart(later)]
                return [replace(effect, children=effect.children[:index]), *after]
        return [effect]
    if kind not in (EffectKind.IF_YOU_DO, EffectKind.REFLEXIVE_TRIGGER) or effect.otherwise:
        return [effect]
    this_way = not effect.condition.is_always
    children = effect.children
    inside = children[0] if this_way and len(children) == 1 and children[0].kind is EffectKind.CONDITIONAL else None
    body = inside.children if inside is not None else children
    for index, child in enumerate(body):
        if child.kind is EffectKind.OPTIONAL:
            # A question after this one is about this offer.
            return [effect]
        again = child.kind is EffectKind.IF_YOU_DONT or (
            this_way and child.kind is EffectKind.IF_YOU_DO and not child.condition.is_always
        )
        # "Until end of turn, you may cast a spell from among those cards"
        # (Locke) isn't only for when one of them was a land.
        if this_way and index and child.kind is EffectKind.PERMISSION and child.targets == ObjectFilter(remembered=True):
            # Those are the cards milled, not what was created since.
            child = replace(child, targets=ObjectFilter(from_pile=True))
            body = (*body[:index], child, *body[index + 1 :])
        of_them_all = this_way and any(map(_uses_pile, child.walk())) and not any(map(_makes_pile, body[:index]))
        if index and (again or of_them_all or _stands_alone(child)):
            kept, rest = body[:index], body[index:]
            children = (replace(inside, children=kept),) if inside is not None else kept
            return [replace(effect, children=children), *rest]
    return [effect]


#: Verbs in the third person that open a clause with no subject of its own:
#: "that player loses 1 life *and mills a card*". An imperative ("mill a
#: card") is the ability's controller; this form is the previous subject.
_THIRD_PERSON_VERBS = frozenset(
    {
        "adds", "creates", "discards", "draws", "gains", "gets", "loses",
        "mills", "pays", "reveals", "sacrifices", "scries", "shuffles",
        "surveils", "investigates", "proliferates",
    }
)

#: Third-person verbs that move cards, which the sentence then goes on to put
#: somewhere with no subject at all ("searches their library for a basic land
#: card, puts it onto the battlefield tapped"). The engine carries those
#: follow-ups out as the ability's controller, so the land would enter under
#: the wrong player's control (CR 110.2a) - refused rather than half-read.
_THIRD_PERSON_MOVERS = frozenset({"exiles", "puts", "searches"})


def _said_its_owner(stream: Stream, at: int) -> bool:
    """Whether the sentence being read, up to ``at``, starts "Its owner"."""
    start = at
    while start > 0 and stream.tokens[start - 1].text != ".":
        start -= 1
    return stream.tokens[start].lower == "its" and stream.tokens[start + 1].lower == "owner"


def _said_of_one(stream: Stream, at: int):
    """The verb at ``at``; after "any number of target players *each* lose 2
    life and *sacrifice* a creature of their choice" (Priest of Forgotten
    Gods) in the form a single player's would have, the subject being those
    players still."""
    verb = stream.tokens[at]
    word = verb.lower
    before = at
    while before > 0 and stream.tokens[before - 1].text not in (".", '"', ":"):
        before -= 1
    said = [token.lower for token in stream.tokens[before:at]]
    several = any(who in ("players", "opponents") and each == "each" for who, each in zip(said, said[1:]))
    for ending in ("s", "es"):
        if several and word + ending in _THIRD_PERSON_VERBS | _THIRD_PERSON_MOVERS:
            return replace(verb, text=word + ending)
    return verb


def _done_by_the_chosen(effect: Effect) -> Effect:
    """"Target opponent exiles two cards from their hand *and loses 2 life*"
    (Witness the End): a player chosen, and what that player does."""
    if effect.kind is EffectKind.SEQUENCE and effect.players is None and len(effect.children) == 2:
        chosen, done = effect.children
        if chosen.kind is EffectKind.NOTHING and done.players is not None and done.players.scope is PlayerScope.CHOSEN_PLAYER:
            return done
    return effect


def _elided_subject(first, effect: Effect, previous: Effect) -> Effect | None:
    """"That player loses 1 life and discards a card" - the second verb's
    subject is the first's, left out, not the ability's controller.

    The clause grammar reads a subjectless verb as "you", which gave Gibbering
    Descent's discard to the Descent's controller. A targeted subject is not
    copied - that would be a second target - but named as "that player", for
    ``referents`` to bind to the player chosen (CR 608.2c). None refuses
    the sentence.
    """
    if first.kind is not TokenKind.WORD:
        return effect
    word = first.lower
    if word not in _THIRD_PERSON_VERBS and word not in _THIRD_PERSON_MOVERS and word != "returns":
        return effect
    if (
        word == "puts"
        and previous.players is not None
        and previous.players.scope is PlayerScope.EACH_PLAYER
        and effect.kind is EffectKind.PUT_ONTO_BATTLEFIELD
        and effect.targets is not None
        and effect.targets.remembered
    ):
        # "Each player ... then puts all cards they exiled this way onto the
        # battlefield" (Living Death): each card was exiled by its owner, from
        # their own graveyard, so each enters under its owner's control.
        return replace(effect, under_owners_control=True)
    subject = previous.players
    if (
        word in ("exiles", "puts", "returns")
        and effect.players is None
        and effect.targets is not None
        and effect.targets.zones in (frozenset({Zone.HAND}), frozenset({Zone.GRAVEYARD}))
        and (effect.targets.count is not None or effect.targets.up_to)
        and not effect.is_targeted
        and subject is not None
        and subject.scope is not PlayerScope.YOU
    ):
        # "Target player draws a card, then exiles a card from their hand"
        return replace(effect, players=PlayerFilter(PlayerScope.REFERRED_PLAYER) if previous.is_targeted else subject)
    if word == "puts" and effect.players is None and effect.kind is EffectKind.PUT_ONTO_BATTLEFIELD:
        # "Its controller reveals cards from the top of their library until
        # they reveal a creature card, puts that card onto the battlefield":
        # under the control of whoever put it there (CR 110.2a).
        if subject is None or subject.scope is PlayerScope.YOU:
            return effect
        return replace(effect, players=PlayerFilter(PlayerScope.REFERRED_PLAYER) if previous.is_targeted else subject)
    if effect.players is None or effect.players.scope is not PlayerScope.YOU:
        return effect
    if subject is None or subject.scope is PlayerScope.YOU:
        return effect
    if word in _THIRD_PERSON_MOVERS:
        return None
    if previous.is_targeted or subject.scope in (
        PlayerScope.TARGET_PLAYER,
        PlayerScope.TARGET_OPPONENT,
    ):
        # Even an instruction the grammar did not mark as targeting: copied,
        # "target opponent" untargeted is read as every opponent.
        subject = PlayerFilter(PlayerScope.REFERRED_PLAYER)
    return replace(effect, players=subject)


#: Instructions that set a pile aside for "from among them" and "the rest".
PILE_MAKERS = frozenset({EffectKind.LOOK_AT_TOP, EffectKind.TOP_CARDS_UNTIL, EffectKind.MILL})

#: Children that run in a resolution of their own - a reflexive or delayed
#: trigger goes on the stack later (CR 603.7, 603.12), and the pile does not
#: go with it.
_OWN_RESOLUTION = frozenset({EffectKind.REFLEXIVE_TRIGGER, EffectKind.DELAYED_TRIGGER})


def _makes_pile(effect: Effect) -> bool:
    """A look, a reveal, a mill, "exile the top five cards of your library", or
    a hand looked at or revealed ("a spell from among those cards")."""
    if effect.kind in PILE_MAKERS:
        return True
    if effect.kind is EffectKind.REVEAL:
        spec = effect.targets
        if spec is None:
            return effect.from_zone is Zone.HAND
        return spec.zones == frozenset({Zone.HAND}) and spec.count is None and not spec.up_to
    if effect.kind is EffectKind.CONDITIONAL:
        # "Look at the top four cards of your library. If this spell was bargained, look at the top eight ... instead."
        return all(branch and _makes_pile(branch[-1]) for branch in (effect.children, effect.otherwise))
    return effect.kind is EffectKind.EXILE and (
        effect.from_zone is Zone.LIBRARY if effect.targets is None else bool(effect.targets.from_top)
    )


def pile_references_ok(effects, have_pile: bool = False, local: bool = False) -> bool:
    """Whether every "from among them" / "the rest" in an ability has a pile.

    The grammar reads those phrases wherever they stand, but they mean
    something only after a look, a reveal or a mill *in the same
    resolution*. Two shapes are refused:

    * a pile reference with no pile before it - including one inside a "when
      you do", which is a separate triggered ability (CR 603.12);
    * "the rest" anywhere but alongside the instruction that made the pile.
      "You may put a land from among them onto the battlefield. If you
      don't, put a card from among them into your hand. Put the rest on the
      bottom" reads its last sentence into the "if you don't", where it
      would happen only on one branch - a different card.

    """
    previous = None
    for effect in effects:
        offered = previous is not None and previous.kind is EffectKind.OPTIONAL and any(map(_makes_pile, previous.children))
        previous = effect
        if offered and effect.kind is EffectKind.IF_YOU_DO:
            # "You may look at the top five cards of your library. If you do, ...": done with those cards.
            if not pile_references_ok(effect.children, have_pile, True):
                return False
            continue
        if _uses_pile(effect):
            if not (have_pile or local):
                return False
            if _is_the_rest(effect) and not local:
                return False
        if effect.kind is EffectKind.SEQUENCE:
            # A sequence is the same level spelled as one node.
            if not pile_references_ok(effect.children, have_pile, local):
                return False
            if any(map(_makes_pile, effect.children)):
                local = True
        elif effect.kind is EffectKind.CHOOSE_MODE:
            for mode in effect.children:
                if not pile_references_ok((mode,), have_pile or local):
                    return False
        elif effect.children or effect.otherwise:
            inherited = False if effect.kind in _OWN_RESOLUTION else (have_pile or local)
            if local and effect.kind is EffectKind.CONDITIONAL and _the_rest_either_way(effect):
                continue
            for branch in (effect.children, effect.otherwise):
                if not _nested_ok(branch, inherited):
                    return False
        if _makes_pile(effect):
            local = True
    return True


def _nested_ok(effects, have_pile: bool) -> bool:
    """A nested branch: its pile references may lean on an outer pile, but
    its "the rest" may not - only on a pile made in the same branch."""
    if not effects:
        return True
    for effect in effects:
        if _is_the_rest(effect) and not any(map(_makes_pile, effects)):
            return False
    return pile_references_ok(effects, have_pile)


def _the_rest_either_way(effect: Effect) -> bool:
    """"If you control nine or more Gates, put the rest into your hand.
    Otherwise, put the rest on the bottom of your library" (Nine-Fingers Keene)."""

    def steps(branch) -> list[Effect]:
        return [step for e in branch for step in (steps(e.children) if e.kind is EffectKind.SEQUENCE else [e])]

    def all_of_them(branch) -> bool:
        # "..., put each of those cards into your hand instead" (See the Truth): no rest to speak of.
        (step,) = branch if len(branch) == 1 else (None,)
        return step is not None and step.kind is EffectKind.MOVE_ZONE and step.targets == ObjectFilter(remembered=True, zones=frozenset())

    return all(
        all_of_them(branch) or branch and _is_the_rest(steps(branch)[-1]) and not any(map(_is_the_rest, steps(branch)[:-1])) and pile_references_ok(branch, True, True)
        for branch in (effect.children, effect.otherwise)
    )


def _the_rest_outside(effects: list[Effect]) -> list[Effect]:
    """"You may put a land card from among them onto the battlefield tapped. If
    you don't, put a card from among them into your hand. Put the rest on the
    bottom of your library": the last sentence is about the rest of what was
    looked at, whichever happened."""
    asks = (EffectKind.IF_YOU_DO, EffectKind.IF_YOU_DONT, EffectKind.CONDITIONAL)
    out: list[Effect] = []
    pile = False
    for effect in effects:
        inside = effect.children
        if (
            pile
            and effect.kind in asks
            and not effect.otherwise
            and len(inside) > 1
            and _is_the_rest(inside[-1])
            and not any(_makes_pile(node) for child in inside for node in child.walk())
        ):
            out += [replace(effect, children=inside[:-1]), inside[-1]]
            continue
        pile = pile or any(map(_makes_pile, effect.children if effect.kind is EffectKind.SEQUENCE else (effect,)))
        out.append(effect)
    return out


def _into_the_offer(effects: list[Effect]) -> list[Effect]:
    """"You may reveal cards from the top of your library until you reveal a
    creature card. Put that card into your hand and the rest on the bottom of
    your library" (Spinner of Souls): what is done with the cards belongs to
    the offer, since with nothing revealed there is no "that card"."""
    for index, effect in enumerate(effects):
        if effect.kind is not EffectKind.OPTIONAL or not any(map(_makes_pile, effect.children)):
            continue
        if not any(child.kind is EffectKind.TOP_CARDS_UNTIL for child in effect.children) and pile_references_ok(effects):
            continue
        about = [i for i, e in enumerate(effects) if i > index and any(map(_uses_pile, e.walk()))]
        between = effects[index + 1 : about[-1] + 1] if about else []
        asks = (EffectKind.IF_YOU_DO, EffectKind.IF_YOU_DONT, EffectKind.REFLEXIVE_TRIGGER)
        if not between or between[0].kind in asks:
            continue
        offered = replace(effect, children=(*effect.children, *between))
        return [*effects[:index], offered, *effects[about[-1] + 1 :]]
    return effects


def _all_that_was_revealed(effects: list[Effect]) -> list[Effect]:
    """"... until they reveal a land card, then puts *those cards* into their
    graveyard" (Balustrade Spy): with nothing said of the rest, everything
    revealed, not only the land."""
    out = list(effects)
    for i, (before, after) in enumerate(zip(effects, effects[1:]), 1):
        if (
            before.kind is EffectKind.TOP_CARDS_UNTIL
            and after.kind is EffectKind.MOVE_ZONE
            and after.zone is Zone.GRAVEYARD
            and after.targets == ObjectFilter(remembered=True)
            and not any(map(_uses_pile, effects[i + 1 :]))
        ):
            out[i] = replace(after, targets=ObjectFilter(from_pile=True))
    return out


def _uses_pile(effect: Effect) -> bool:
    return effect.targets is not None and effect.targets.from_pile


def _is_the_rest(effect: Effect) -> bool:
    spec = effect.targets
    return (
        spec is not None
        and spec.from_pile
        and spec.count is None
        and not spec.up_to
        and spec == ObjectFilter(from_pile=True)
    )


def _attach_mana_restriction(effects: list[Effect]) -> list[Effect]:
    """Fold a "spend this mana only on ..." rider into the mana it restricts.

    The rider is a separate sentence on the card but not a separate effect:
    it narrows what the mana just added may pay for. Left as its own node it
    would be a no-op, and the mana would stay general-purpose - which makes
    every ritual and every narrow ramp source better than it is.
    """
    rider = next((e for e in effects if e.kind is EffectKind.NOTHING and e.mana_restriction is not None), None)
    if rider is None:
        return effects

    def restricted(effect: Effect) -> Effect:
        if effect.kind is EffectKind.ADD_MANA:
            return replace(effect, mana_restriction=rider.mana_restriction)
        if effect.kind in (EffectKind.CHOOSE_MODE, EffectKind.OPTIONAL, EffectKind.SEQUENCE):
            # "Add {R}, {W}, or {B}. Spend this mana only to ..."
            return replace(effect, children=tuple(map(restricted, effect.children)))
        return effect

    return [restricted(effect) for effect in effects if effect is not rider] or effects


def _unless_tail(stream: Stream, effect: Effect) -> Effect | None:
    """A trailing "unless <player> pays <cost>" wrapped around ``effect``.

    CR 601.2 shape: the named player may pay; if they decline, the effect
    happens. Dropping the clause turns every tax effect into an unconditional
    one, which is a much stronger card than the one printed.
    """
    from ..rules.kernel.query import Condition, ConditionKind

    mark = stream.mark()
    if not stream.accept("unless"):
        return None
    if (stream.at_phrase("any player") or stream.at_phrase("a player")) and stream.peek(2).lower in (
        "pay", "pays",
    ):
        # "unless any player pays {3}" (Icy Prison): the first player who
        # pays stops it. The IR can only ask each player in turn, which
        # charges every willing player and runs the effect once per refusal.
        # Left unread rather than read as that. ("unless a player has 13 or
        # less life" is a condition, read below.)
        stream.reset(mark)
        return None

    payer, targeted = parse_player_filter(stream)
    if payer is not None:
        cost = _either_cost(stream)
        if cost is not None and (
            stream.at("or") or (stream.at("of") and stream.peek(1).lower == "their")
        ):
            # A second way to pay that isn't one of the costs read here.
            stream.reset(mark)
            return None
        if cost is not None:
            if payer.scope is PlayerScope.REFERRED_PLAYER and _goes_through_players(effect):
                # "*Each opponent* loses 3 life unless *that player* discards
                # a card": each of them is asked, and it happens to those
                # who don't pay.
                payer, effect = effect.players, replace(effect, players=PlayerFilter(PlayerScope.THAT_PLAYER))
            return Effect(
                EffectKind.UNLESS_PAYS,
                players=payer,
                is_targeted=targeted,
                pay_cost=cost,
                children=(effect,),
                text=f"unless {payer} pays {cost}",
            )

    # "unless you control a Forest" and friends: a plain state condition.
    stream.reset(mark)
    stream.accept("unless")
    condition = _condition(stream)
    if condition is None:
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.CONDITIONAL,
        condition=Condition(
            kind=ConditionKind.NOT, operands=(condition,), text="unless ..."
        ),
        children=(effect,),
        text="unless ...",
    )


def _goes_through_players(effect: Effect) -> bool:
    """"Each opponent loses 3 life", "each player sacrifices a permanent of
    their choice": one plain instruction to each of several players."""
    return (
        effect.players is not None
        and effect.players.scope in (PlayerScope.EACH_OPPONENT, PlayerScope.EACH_PLAYER)
        and effect.kind in (EffectKind.LOSE_LIFE, EffectKind.SACRIFICE, EffectKind.DISCARD, EffectKind.MILL)
        and not effect.is_targeted
    )


def _as_long_as_tail(stream: Stream, effect: Effect) -> Effect | None:
    """A trailing "as long as <condition>" wrapped around ``effect``.

    Oracle text puts the condition on either side of the effect - "As long as
    you control a Forest, this gets +1/+1" and "this gets +1/+1 as long as you
    control a Forest" are the same card - so both orders have to be read. Only
    the leading form was, and the trailing one is the commoner of the two.
    """
    mark = stream.mark()
    stream.skip_punct(",")
    if not stream.accept_phrase("as long as"):
        stream.reset(mark)
        return None
    condition = _condition(stream)
    if condition is None:
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.CONDITIONAL,
        condition=condition,
        children=(effect,),
        # Checked continuously, not once - that is what separates this from an
        # "if" clause, and reading it as one-shot would leave a pump in place
        # after its condition stopped holding.
        duration=Duration.WHILE_SOURCE_PERSISTS,
        text="as long as",
    )


def _attached_to(stream: Stream) -> Effect | None:
    """"(onto the battlefield) *attached to target creature*", "... to this",
    "... to that player": what an Aura or Equipment enters on (CR 303.4i,
    301.5e), as a child of the instruction that puts it there."""
    mark = stream.mark()
    if not stream.accept_phrase("attached to"):
        return None
    start = stream.mark()
    host, targeted = parse_target(stream)
    if host is not None and not host.includes_players:
        return Effect(EffectKind.DESIGNATE, targets=host, is_targeted=targeted, text="what it enters attached to")
    stream.reset(start)
    who, targeted = parse_player_filter(stream)
    if who is not None:
        return Effect(EffectKind.DESIGNATE, players=who, is_targeted=targeted, text="who it enters attached to")
    stream.reset(mark)
    return None


def _entering_attached(stream: Stream, effect: Effect) -> Effect | None:
    """The end of "return this card to the battlefield *attached to that
    creature*"; "you may put an Aura card from your hand onto the battlefield
    attached to it" says it of what may be put there."""
    if effect.kind is EffectKind.OPTIONAL and len(effect.children) == 1:
        inside = _entering_attached(stream, effect.children[0])
        return None if inside is None else replace(effect, children=(inside,))
    if effect.kind is not EffectKind.PUT_ONTO_BATTLEFIELD or effect.children or effect.targets is None:
        return None
    host = _attached_to(stream)
    return None if host is None else replace(effect, keywords=(*effect.keywords, ATTACHED_TO), children=(host,))


def _delayed_tail(stream: Stream, effect: Effect) -> Effect | None:
    """A trailing "at the beginning of the next end step" (CR 603.7).

    "You draw a card *at the beginning of the next turn's upkeep*" is not a
    draw now - it is a delayed trigger that draws later, and reading it as an
    immediate draw makes Arcane Denial a straight two-card draw for its
    controller.
    """
    from .triggers import parse_delayed_when

    mark = stream.mark()
    stream.skip_punct(",")
    trigger = parse_delayed_when(stream)
    if trigger is None:
        stream.reset(mark)
        return None
    if trigger.text == "at end of combat" and any(n.is_targeted for n in effect.walk()):
        # "Destroy target blocking creature at end of combat" (Silent
        # Assassin): the target is chosen as the ability is activated, not
        # when the delayed trigger fires. Not read.
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.DELAYED_TRIGGER,
        trigger=trigger,
        children=(effect,),
        text="later",
    )


def _during_tail(stream: Stream, effect: Effect) -> Effect | None:
    """A trailing "during your turn" / "during each opponent's turn".

    This used to be a consume-and-forget: anything after "during", up to eight
    tokens of it, was swallowed so the sentence would complete. That is not a
    neutral simplification. "Creatures you control get +1/+1 during your turn"
    came out as an unconditional anthem - a strictly better card than the one
    printed, on the axis a goldfishing tool exists to measure.

    So the two phrasings the engine can actually ask about become a condition,
    and every other "during ..." declines. Seedborn Muse's "during each other
    player's untap step" is the shape that declines: the engine has no
    schedule for a continuous effect confined to someone else's step, and an
    ability that says so and does nothing is honest where a permanent untap
    would not be.
    """
    from ..rules.kernel.query import Condition, ConditionKind

    mark = stream.mark()
    stream.skip_punct(",")
    if not stream.accept("during"):
        stream.reset(mark)
        return None

    yours = Condition(kind=ConditionKind.IS_YOUR_TURN, text="during your turn")
    if stream.accept_phrase("your turn") or stream.accept_phrase(
        "each of your turns"
    ):
        condition = yours
    elif (
        stream.accept_phrase("an opponent's turn")
        or stream.accept_phrase("each opponent's turn")
        or stream.accept_phrase("your opponents' turns")
        or stream.accept_phrase("each other player's turn")
        # "during turns other than yours": any turn but yours, the same test
        or stream.accept_phrase("turns other than yours")
    ):
        condition = Condition(
            kind=ConditionKind.NOT,
            operands=(yours,),
            text="during an opponent's turn",
        )
    else:
        stream.reset(mark)
        return None

    return Effect(
        EffectKind.CONDITIONAL,
        condition=condition,
        children=(effect,),
        # Checked continuously, exactly as a trailing "as long as" is: the
        # turn changes under a continuous effect that outlives it.
        duration=Duration.WHILE_SOURCE_PERSISTS,
        text=condition.text,
    )


#: An instruction that says no number: it is done once.
_UNCOUNTED = Value()


def _for_each_tail(stream: Stream, effect: Effect) -> Effect | None:
    """A trailing "for each <filter>" multiplying whatever the effect counted.

    One operator rather than one rule per card. "Deals 1 damage for each
    creature you control", "add {B} for each Swamp", "you gain 2 life for each
    charge counter" are the same construct in three different clauses, and it
    sits at the end of the sentence rather than beside the number - which is
    why attaching it to the amount reader did not work.
    """
    from dataclasses import replace as _replace

    from .nouns import parse_for_each

    mark = stream.mark()
    multiplier = parse_for_each(stream)
    if multiplier is None:
        stream.reset(mark)
        return None

    if effect.kind is EffectKind.ADD_MANA and effect.mana_produced:
        # Mana is produced from a symbol list, so a scaled *amount* would be
        # ignored: "Add {B} for each Swamp you control" would make one black
        # mana however many Swamps were out. The repeat count goes in
        # ``amount2``, which ADD_MANA does not otherwise use.
        return _replace(effect, amount2=multiplier)

    if effect.kind in (EffectKind.NOTHING, EffectKind.SACRIFICE):
        # Neither reads ``amount``: a sacrifice counts in its filter, and a
        # consumed "of their choice" does nothing at all. "Sacrifices a
        # creature of their choice for each black creature you control"
        # multiplied the words "of their choice" and sacrificed one.
        stream.reset(mark)
        return None

    if effect.kind is EffectKind.COPY_SPELL and effect.amount == _UNCOUNTED:
        return _replace(effect, amount=multiplier)  # "copy it": once for each

    scaled = _multiply(effect.amount, multiplier)
    if scaled is None:
        stream.reset(mark)
        return None

    if effect.kind is EffectKind.MODIFY_PT and not (
        effect.amount2.kind is ValueKind.CONSTANT and effect.amount2.constant == 0
    ):
        # "+1/+1 for each creature you control" scales both halves. Scaling
        # only the power made the toughness half a flat +1, which is a
        # different card and a quietly plausible one.
        return _replace(
            effect, amount=scaled, amount2=_multiply(effect.amount2, multiplier)
        )
    return _replace(effect, amount=scaled)


def _multiply(amount: Value, multiplier: Value) -> Value | None:
    """``amount`` times ``multiplier``, simplified where it is obvious."""
    if amount.kind is ValueKind.CONSTANT:
        if amount.constant in (0, 1):
            # "for each creature you control" with no leading number, and the
            # zero case where the clause never read an amount at all.
            return multiplier
        return Value(
            kind=ValueKind.PRODUCT,
            operands=(amount, multiplier),
        )
    return Value(kind=ValueKind.PRODUCT, operands=(amount, multiplier))


def _if_tail(stream: Stream, effect: Effect) -> Effect | None:
    """A trailing "if <condition>" wrapped around ``effect``.

    The same shape as ``unless`` and ``as long as``, and commoner than both -
    but only the leading form was read, so "draw a card if you control a
    Forest" failed on the word "if" while "if you control a Forest, draw a
    card" parsed perfectly.

    Checked once, on resolution (CR 603.4 governs the intervening-if form,
    which the trigger parser handles separately).
    """
    mark = stream.mark()
    stream.skip_punct(",")
    if stream.peek().text == "If":
        # '... with "This token can't block." *If* X is 5 or more, destroy
        # ...': the sentence ended inside the quote, and this begins the next.
        stream.reset(mark)
        return None
    if not stream.accept("if"):
        stream.reset(mark)
        return None

    condition = _condition(stream)
    if condition is None or any(node.copy_except is not None for node in effect.walk()):
        # "... except it has vanishing 3 if that creature doesn't": of the copy, not whether to copy.
        stream.reset(mark)
        return None
    if effect.is_targeted and effect.targets is not None:
        condition = _asked_of_the_target(condition)
    return Effect(
        EffectKind.CONDITIONAL,
        condition=condition,
        children=(effect,),
        text="if ...",
    )


def _asked_of_the_target(condition):
    """"Destroy target creature if it's white", "exile target creature if its
    power is less than ...": "it" is the target of the very instruction the
    condition is on, which nothing has acted on yet, so nothing remembers it
    (F131)."""
    from ..rules.kernel.query import ConditionKind

    if condition.kind is ConditionKind.REMEMBERED_MATCHES:
        return replace(condition, kind=ConditionKind.AFFECTED_MATCHES)
    if condition.kind is ConditionKind.NO_MANA_SPENT and condition.filter is None:
        # "Counter target spell if no mana was spent to cast it" (Nix).
        return replace(condition, filter=ObjectFilter(remembered=True), keyword="the target")
    if not condition.operands:
        return condition
    return replace(condition, operands=tuple(map(_asked_of_the_target, condition.operands)))


class CostKindName:
    """The name of a CostKind, resolved late.

    The table below is module-level and ``costs`` is imported inside the
    functions that need it, to keep the parser importable without the engine.
    """

    __slots__ = ("name",)

    def __init__(self, name: str) -> None:
        self.name = name


def _payment_cost(stream: Stream, said_pay: bool = False):
    """The "pays {2}" / "pays 3 life" / "sacrifices a creature" half.

    Read as a *cost* rather than as an effect, because that is what it is: the
    player pays it or the effect happens. Reading it as an effect is how
    "pays {1}" turned into a cost-modification clause - the parser found a
    grammar rule that fitted the words and produced a completely different
    card.
    """
    from ..rules.cr100_game_concepts.cr106_mana import ManaCost, UnknownManaSymbol
    from ..rules.cr100_game_concepts.cr118_costs import Cost, CostComponent, CostKind

    from .payments import pay_instruction

    mark = stream.mark()
    if not stream.accept("pays", "pay") and not (said_pay and _an_amount_to_pay(stream)):
        # Not every cost is paid with the word "pay": "unless you sacrifice a
        # land" is a cost too, and returning here meant every upkeep-or-
        # sacrifice permanent failed to parse and then sat on the battlefield
        # for free.
        stream.reset(mark)
        return _action_cost(stream)

    energy = pay_instruction(stream)  # "unless you pay {E}{E}" (CR 107.14)
    if energy is not None:
        if any(part.amount.kind is ValueKind.CHOSEN_AS_PAID for part in energy.pay_cost.components):
            stream.reset(mark)
            return None
        return energy.pay_cost

    symbols: list[str] = []
    while stream.peek().kind is TokenKind.SYMBOL:
        symbols.append(stream.next().text)
    if symbols:
        try:
            mana = ManaCost.parse("".join(symbols))
        except UnknownManaSymbol:
            stream.reset(mark)
            return None
        # "{2} for each creature they control that's attacking you" - the
        # tax is per attacker, and a flat one is a much weaker card.
        # The shared reader, so a tax scales by anything an effect can scale
        # by - including "for each of those creatures", which the local copy
        # of this logic could not read.
        from .nouns import parse_for_each

        scale = parse_for_each(stream)
        flat = CostComponent(CostKind.MANA, mana=mana, scale=scale)
        plus = stream.mark()
        if scale is None and stream.accept_phrase("plus an additional") and stream.peek().text in ("{1}", "{2}"):
            # "pays {2} plus an additional {1} for each Faerie you control"
            # (Spell Stutter): the one, and the other as often as it says.
            more = ManaCost.parse(stream.next().text)
            each = parse_for_each(stream)
            if each is not None:
                return Cost((flat, CostComponent(CostKind.MANA, mana=more, scale=each)))
        stream.reset(plus)
        return Cost((flat,))

    amount = stream.accept_number()
    if amount is not None and stream.accept("life"):
        return Cost(
            (CostComponent(CostKind.PAY_LIFE, amount=Value.of(amount), text="pay life"),)
        )

    stream.reset(mark)
    return None


def _an_amount_to_pay(stream: Stream) -> bool:
    """The second amount of "unless they pay {B} *or {3}*", "pays {1} *or 1 life*"."""
    return stream.peek().kind is TokenKind.SYMBOL or stream.peek(1).lower == "life"


#: The verbs that can stand as a cost, and what paying them consumes.
_ACTION_COSTS = {
    "sacrifice": CostKindName("SACRIFICE"),
    "sacrifices": CostKindName("SACRIFICE"),
    "discard": CostKindName("DISCARD"),
    "discards": CostKindName("DISCARD"),
    "exile": CostKindName("EXILE_FROM_GRAVEYARD"),
    "exiles": CostKindName("EXILE_FROM_GRAVEYARD"),
    "mill": CostKindName("MILL"),
    "mills": CostKindName("MILL"),
}


def _either_cost(stream: Stream):
    """"discard a card or pay 3 life", "sacrifice an artifact or discard a card".

    An additional cost written as a choice (CR 601.2b). Read as the cheaper
    of the two is wrong and reading only the first is wrong; both are kept
    and the payment step picks whichever can be paid.
    """
    first = _payment_cost(stream)
    if first is None:
        return None
    look = stream.mark()
    if not stream.accept("or"):
        return first
    second = _payment_cost(stream, said_pay=stream.tokens[look - 1].kind is TokenKind.SYMBOL or stream.tokens[look - 1].lower == "life")
    if second is None:
        stream.reset(look)
        return first
    from ..rules.cr100_game_concepts.cr118_costs import Cost

    return Cost(choices=(first, second))


def _action_cost(stream: Stream):
    """"unless you sacrifice a land", "unless that player discards a card".

    A cost need not be mana. This reader claimed in its own docstring to
    handle "sacrifices a creature" and in fact handled only mana and life, so
    every upkeep-or-sacrifice permanent in the format failed to parse and
    then sat on the battlefield for free.
    """
    from ..rules.cr100_game_concepts.cr118_costs import Cost, CostComponent, CostKind

    mark = stream.mark()
    word = stream.peek().lower
    if word in ("return", "returns"):
        # "unless you return another creature you control to its owner's
        # hand" (Faerie Impostor): a cost the payer pays with their own
        # permanent, as an activated ability's "Return a land you control
        # to its owner's hand:" is.
        stream.next()
        spec = parse_object_filter(stream)
        if (
            spec is None
            or chosen_count(spec)
            or spec.controller is not ControllerRelation.YOU
            or not (
                stream.accept_phrase("to its owner's hand")
                or stream.accept_phrase("to their owner's hand")
                or stream.accept_phrase("to their owners' hands")
            )
        ):
            stream.reset(mark)
            return None
        return Cost(
            (
                CostComponent(
                    CostKind.RETURN_TO_HAND,
                    filter=spec,
                    amount=spec.count if spec.count is not None else Value.of(1),
                    text="return to hand",
                ),
            )
        )
    if word not in _ACTION_COSTS:
        stream.reset(mark)
        return None
    stream.next()

    every = stream.at("all")
    spec = parse_object_filter(stream)
    if spec is None or chosen_count(spec):
        stream.reset(mark)
        return None
    if word in ("sacrifice", "sacrifices"):
        # "a nonland permanent *of their choice*": the payer's, chosen by them (CR 701.21a)
        stream.accept_phrase("of their choice")

    kind = getattr(CostKind, _ACTION_COSTS[word].name)
    if kind is CostKind.EXILE_FROM_GRAVEYARD and spec.zones != {Zone.GRAVEYARD}:
        kind = {
            frozenset({Zone.HAND}): CostKind.EXILE_FROM_HAND,
            frozenset({Zone.LIBRARY}): CostKind.EXILE_FROM_LIBRARY,
        }.get(spec.zones)
        if kind is None:
            stream.reset(mark)
            return None
    amount = spec.count if spec.count is not None else Value.of(1)
    if every:
        # "Unless its controller exiles all cards from their graveyard" (Grip
        # of Amnesia): however many the payer has, none included.
        spec = replace(spec, owner=ControllerRelation.YOU)
        amount = Value(kind=ValueKind.COUNT, filter=spec)
    return Cost(
        (
            CostComponent(
                kind,
                filter=spec,
                amount=amount,
                text=f"{word} {spec}",
            ),
        )
    )


#: How a "where X is ..." definition is recognised once parsed.
_X_DEFINITION = "where X is"


def _bind_x(effects: list[Effect]) -> list[Effect]:
    """Replace X with its trailing definition (CR 107.3b).

    "Draw X cards, where X is the number of creatures you control" defines X
    *after* using it. The definition arrives as its own effect carrying the
    value; this walks back over the sentence, substitutes, and drops the
    definition, which does nothing on its own.
    """
    # "... where X is the number of Islands *target opponent* controls" (Carpet
    # of Flowers): the player is chosen first (``_counting_what_a_target_controls``).
    about = next((e for e in effects if e.kind is EffectKind.SEQUENCE and e.text.startswith(_X_DEFINITION)), None)
    if about is not None:
        rest = [effect for effect in effects if effect is not about]
        effects = [*about.children[:-1], *rest, about.children[-1]]
    definition = next(
        (
            effect.amount
            for effect in effects
            if effect.kind is EffectKind.NOTHING
            and effect.text.startswith(_X_DEFINITION)
        ),
        None,
    )
    if definition is None:
        return effects
    bound = [
        _substitute_x(effect, definition)
        for effect in effects
        if not (
            effect.kind is EffectKind.NOTHING
            and effect.text.startswith(_X_DEFINITION)
        )
    ]
    bound = [_bind_combat_tax_x(effect, definition) for effect in bound]
    if any(_mentions_x(effect) for effect in bound):
        # An X the definition could not reach ("unless that player pays
        # {X}"): paying the announced X - zero - is not what the card says.
        return [Effect(EffectKind.UNPARSED, text="where X is (unbound X)")]
    return bound


def _bind_combat_tax_x(effect: Effect, value: Value) -> Effect:
    """"Can't attack you unless their controller pays {X} for each of those
    creatures, where X is the number of enchantments you control."

    A cost to attack (CR 508.1h) is determined by the combat step, not
    announced, so its {X} is the definition's number: {X} of generic mana is
    exactly X times {1} (CR 107.3, 107.4b). Rewritten so - the definition
    becomes a factor of the cost's scale - only for a lone generic {X} in a
    cost that lifts a restriction; any other {X} stays unbound and the
    sentence is refused.
    """
    import dataclasses

    from ..rules.cr100_game_concepts.cr106_mana import ManaCost
    from ..rules.cr100_game_concepts.cr118_costs import Cost, CostKind

    if effect.kind in (EffectKind.UNLESS_PAYS, EffectKind.PAY_COST):
        # Asked as the ability resolves, "unless that player pays {X}, where X
        # is this creature's power" is that many {1} too (Esper Sentinel).
        cost = effect.pay_cost
        if cost is None or cost.choices or len(cost.components) != 1:
            return effect
        component = cost.components[0]
        symbols = tuple(component.mana) if component.kind is CostKind.MANA else ()
        if len(symbols) != 1 or symbols[0].text != "{X}":
            return effect
        scale = (
            value
            if component.scale is None
            else Value(kind=ValueKind.PRODUCT, operands=(component.scale, value))
        )
        component = dataclasses.replace(component, mana=ManaCost.generic(1), scale=scale)
        return dataclasses.replace(effect, pay_cost=Cost((component,)))
    if effect.kind is EffectKind.GRANT_ABILITY and any(a.keyword == "Ward" for a in effect.granted_abilities):
        # "This has ward {X}, where X is the number of experience counters
        # you have" (Minthara): counted as the ward trigger resolves.
        abilities = tuple(
            dataclasses.replace(a, effects=tuple(_bind_combat_tax_x(e, value) for e in a.effects))
            if a.keyword == "Ward"
            else a
            for a in effect.granted_abilities
        )
        return dataclasses.replace(effect, granted_abilities=abilities)
    if effect.kind in (EffectKind.CONDITIONAL, EffectKind.OPTIONAL) and effect.children:
        children = tuple(_bind_combat_tax_x(child, value) for child in effect.children)
        if any(a is not b for a, b in zip(children, effect.children)):
            return dataclasses.replace(effect, children=children)
    return effect


def _substitute_x(effect: Effect, value: Value) -> Effect:
    """Every X the effect uses, wherever it sits (CR 107.3b).

    Not only the top-level amounts: "-X/-X" is arithmetic with X as an
    operand, "mana value X or less" is a bound inside a filter, "an X/X
    token" is the token's power and toughness. Substituting only the amounts
    left all of those at the announced X - zero for a spell without X in its
    cost - so the card parsed and did nothing.

    An X that cannot be reached this way - a mana symbol, "pays {X}" - is left
    as it is, and ``_bind_x`` refuses the sentence rather than pay {0}.
    """
    return _replace_x(effect, value)


#: Fields that hold abilities of their own - a granted ability or a token's
#: text - whose X, if any, is theirs rather than this sentence's.
_OWN_X_FIELDS = frozenset({"granted_abilities", "abilities", "trigger"})


def _replace_x(node, value: Value, kind: ValueKind = ValueKind.X):
    """``node`` with each ``Value`` of kind X (or another kind) replaced,
    rebuilt only where something changed."""
    import dataclasses

    if isinstance(node, Value) and node.kind is kind:
        return value
    if isinstance(node, tuple):
        rebuilt = tuple(_replace_x(item, value, kind) for item in node)
        return rebuilt if any(a is not b for a, b in zip(rebuilt, node)) else node
    if not dataclasses.is_dataclass(node) or isinstance(node, type):
        return node
    if isinstance(node, ObjectFilter):
        # "return target creature card with mana value X or less ..., where
        # X is its power" (Julian Bashir): inside the filter, "its" can't be
        # the candidate (that would be "mana value less than its power"); it
        # is the source. Left as the affected object, the engine compared
        # each card's mana value with that card's own power.
        value = _of_source(value)
    changes = {}
    for field in dataclasses.fields(node):
        if field.name in _OWN_X_FIELDS:
            continue
        current = getattr(node, field.name)
        if not isinstance(current, tuple) and not dataclasses.is_dataclass(current):
            continue
        rebuilt = _replace_x(current, value, kind)
        if rebuilt is not current:
            changes[field.name] = rebuilt
    return dataclasses.replace(node, **changes) if changes else node


def _of_source(value: Value) -> Value:
    """``value`` with every "its" (``of_affected``) read as the source's."""
    import dataclasses

    operands = tuple(_of_source(o) for o in value.operands)
    if not value.of_affected and all(a is b for a, b in zip(operands, value.operands)):
        return value
    return dataclasses.replace(value, of_affected=False, operands=operands)


def _mentions_x(node) -> bool:
    """Whether an X is still in the sentence after substitution - a value of
    kind X, or an {X} mana symbol, which a value cannot replace."""
    import dataclasses

    if isinstance(node, Value) and node.kind is ValueKind.X:
        return True
    if getattr(node, "text", None) == "{X}":
        return True
    if isinstance(node, tuple):
        return any(_mentions_x(item) for item in node)
    if not dataclasses.is_dataclass(node) or isinstance(node, type):
        return False
    return any(
        _mentions_x(getattr(node, field.name))
        for field in dataclasses.fields(node)
        if field.name not in _OWN_X_FIELDS
    )


# ---------------------------------------------------------------------------
# Cards and library
# ---------------------------------------------------------------------------


@clause("draw")
def _draw(stream: Stream) -> Effect | None:
    """"Draw a card.", "Target player draws two cards.", "Each player draws."."""
    players, targeted = parse_player_filter(stream)
    if not stream.accept("draw", "draws"):
        return None
    # "draws *an additional* card" - the adjective says the draw is on top of
    # a draw that already happened, which changes nothing about this one.
    stream.accept("an", "a")
    stream.accept("additional")
    up_to = stream.accept_phrase("up to")
    amount = parse_value(stream) or Value.of(1)
    if not stream.accept("card", "cards"):
        return None
    amount = _scaled(stream, amount)
    if not amount.is_constant and stream.accept("plus"):
        # "draw that many cards plus one" (Valakut Awakening)
        more = parse_value(stream)
        if more is None or not more.is_constant:
            return None
        amount = Value(kind=ValueKind.SUM, operands=(amount, more))
    return Effect(
        EffectKind.DRAW,
        players=players or YOU,
        amount=amount,
        is_targeted=targeted,
        keywords=("up to",) if up_to else (),
        text="draw",
    )


@clause("discard")
def _discard(stream: Stream) -> Effect | None:
    players, targeted = parse_player_filter(stream)
    if not stream.accept("discard", "discards"):
        return None
    amount = parse_value(stream) or Value.of(1)
    stream.accept("card", "cards")
    # "discards two cards at random" (Hymn to Tourach, Gamble): not the
    # player's choice.
    at_random = stream.accept_phrase("at random")
    amount = _scaled(stream, amount)
    return Effect(
        EffectKind.DISCARD,
        players=players or YOU,
        amount=amount,
        is_targeted=targeted,
        keywords=("at random",) if at_random else (),
        text="discard",
    )


@clause("discard-described")
def _discard_described(stream: Stream) -> Effect | None:
    """"Discard a creature card", "discards all nonland cards", "discard up
    to two cards", "discard any number of cards" (CR 701.9).

    The cards are described, so they go on the filter: one of them ("a"),
    all of them, or as many as the player likes. The keyword action read
    these too, but with neither the player nor how many: Amnesia's caster
    discarded one card of their own.
    """
    players, targeted = parse_player_filter(stream)
    if not stream.accept("discard", "discards"):
        return None
    one = stream.at("a") or stream.at("an")
    if not (one or stream.at("all") or stream.at("up", "to") or stream.at("any", "number")):
        return None
    spec, aimed = parse_target(stream)
    if spec is None or aimed or spec.includes_players or spec.remembered or spec.source_only:
        return None
    if spec.zones - {Zone.HAND} or (spec.up_to and spec.count is not None and not spec.count.is_constant):
        return None
    return Effect(
        EffectKind.DISCARD,
        players=players or YOU,
        targets=replace(spec, count=Value.of(1)) if one else spec,
        amount=Value.of(1),
        is_targeted=targeted,
        text="discard",
    )


@clause("mill")
def _mill(stream: Stream) -> Effect | None:
    players, targeted = parse_player_filter(stream)
    if not stream.accept("mill", "mills"):
        return None
    amount = parse_value(stream) or Value.of(1)
    stream.accept("card", "cards")
    amount = _scaled(stream, amount)
    return Effect(
        EffectKind.MILL,
        players=players or YOU,
        amount=amount,
        is_targeted=targeted,
        text="mill",
    )


@clause("scry-surveil")
def _scry(stream: Stream) -> Effect | None:
    """CR 701.18 and 701.43: the same shape, different destination."""
    # "An opponent creates two Treasure tokens and *they* scry 2" (Ingenious
    # Mastery): that player, whom ``referents`` finds.
    who = PlayerFilter(PlayerScope.REFERRED_PLAYER) if stream.accept("they") else YOU
    if stream.at_phrase("you scry"):
        stream.next()  # "... and you scry 1"
    if stream.accept("scry"):
        kind = EffectKind.SCRY
    elif stream.accept("surveil"):
        kind = EffectKind.SURVEIL
    else:
        return None
    amount = parse_value(stream) or Value.of(1)
    return Effect(kind, players=who, amount=amount, text="scry/surveil")


@clause("shuffle")
def _shuffle(stream: Stream) -> Effect | None:
    players, _ = parse_player_filter(stream)
    if not stream.accept("shuffle", "shuffles"):
        return None
    stream.accept("your", "their")
    stream.accept("library", "libraries")
    return Effect(EffectKind.SHUFFLE, players=players or YOU, text="shuffle")


# ---------------------------------------------------------------------------
# Life and damage
# ---------------------------------------------------------------------------


@clause("damage")
def _damage(stream: Stream) -> Effect | None:
    """"[Source] deals N damage to [target]."."""
    mark = stream.mark()
    found = _damage_body(stream)
    if found is None:
        stream.reset(mark)
        return None
    designated, effect = found
    if designated is None:
        return effect
    if not _bite_recipient_ok(effect):
        stream.reset(mark)
        return None
    # "Target creature you control deals damage equal to its power to
    # target creature you don't control": two targets (CR 115.1), the first
    # the damage's source (CR 120.3) and the owner of "its power". The
    # first is chosen and remembered, and the damage names what was
    # remembered - so when it has become an illegal target, nothing can be
    # learned about it and no damage is dealt (CR 608.2b).
    return Effect(
        EffectKind.SEQUENCE, children=(designated, effect), text="deal damage"
    )


def _is_one(count) -> bool:
    """Whether a filter's count is the number one ("up to one")."""
    if isinstance(count, int):
        return count == 1
    return count.is_constant and count.constant == 1


def _designate(spec: ObjectFilter) -> Effect | None:
    """The instruction choosing one target to act next ("*target creature
    you control* deals damage ...", "... fights ..."), or None where the
    words chose more than one or maybe none."""
    if spec.count is not None or spec.up_to or spec.includes_players:
        return None
    return Effect(
        EffectKind.DESIGNATE, targets=spec, is_targeted=True, text="choose a target"
    )


def _bite_recipient_ok(effect: Effect) -> bool:
    return all(_one_bite_recipient_ok(e) for e in (effect.children if effect.kind is EffectKind.SEQUENCE else (effect,)))


def _one_bite_recipient_ok(effect: Effect) -> bool:
    """Whether what a designated target deals damage to is read faithfully.

    After a targeted dealer, "each *other* creature" means other than the
    dealer: a spell's "other" is other than what it last acted on, and
    ``compile`` refuses it on a permanent's ability, where it would be other
    than that permanent. ("Another *target* creature" is a target, settled
    against the earlier one by ``compile``.) "That player"
    names the dealer's controller, which nothing here binds, and "that
    creature" something the choice of dealer has replaced.
    """
    from ..rules.kernel.query import ControllerRelation, PlayerScope

    spec = effect.targets
    if spec is not None:
        if effect.text == _TO_ITSELF:
            return True
        if spec.remembered:
            # "Target land deals 3 damage to that creature": choosing the
            # dealer replaces what the resolution remembers, so "that
            # creature" would name the dealer.
            return False
        if spec.controller == ControllerRelation.SPECIFIC:
            return False
        if spec.count is not None:
            # "Each of two other target creatures", "each of X targets": a
            # slot of several targets, whose number the engine does not
            # enforce when they are chosen.
            return False
    players = effect.players
    if players is not None and players.scope in (
        PlayerScope.REFERRED_PLAYER,
        PlayerScope.CONTROLLER_OF,
    ):
        return False
    return True


def _damage_body(stream: Stream):
    """The damage clause, and the instruction designating its dealer when
    the dealer is a target."""
    mark = stream.mark()
    # Who deals it. "This creature deals ..." is the common case, but any
    # noun phrase can be the dealer - "Each creature deals 1 damage to its
    # controller", "Target creature you control deals damage equal to its
    # power" - and reading only the source form failed all of them.
    dealer = None
    each = None
    look = stream.mark()
    if stream.accept("this"):
        stream.accept(*SELF_NOUNS, "source")
    else:
        every = stream.at("each")
        dealer, _dealer_targeted = parse_target(stream)
        if every and dealer is not None and not _dealer_targeted and dealer.count is None and not dealer.remembered:
            each = dealer
        if dealer is None:
            stream.reset(look)
    if stream.accept_phrase("it deals"):
        dealer, _dealer_targeted = ObjectFilter(remembered=True), False
    elif dealer is None and (stream.accept_phrase("he deals") or stream.accept_phrase("she deals")):
        pass  # a legendary character's own card: this object
    elif not stream.accept("deals", "deal"):
        stream.reset(mark)
        return None
    designated = None
    if dealer is not None:
        # The dealer is part of the event (CR 120.1): its lifelink and
        # deathtouch apply, and "damage dealt by" watches it. Only a dealer
        # the engine can name is kept - the source, the object the
        # resolution is talking about, or one target chosen to deal it. Any
        # other dealer ("each creature deals 1 damage to its controller")
        # needs a per-object loop, and stays unread.
        if dealer.source_only:
            dealer = None
        elif _dealer_targeted:
            designated = _designate(dealer)
            if designated is None:
                return None
            dealer = ObjectFilter(remembered=True)
        elif each is not None:
            # "Each creature you control deals damage equal to its power to
            # target creature": once for each, that object the dealer.
            dealer = ObjectFilter(remembered=True)
        elif not dealer.remembered:
            return None

    first = _damage_amount_to(stream, dealer, each)
    if first is None:
        return None
    dealt = [first]
    while each is None:
        # "... deals 4 damage to target creature and 2 damage to that
        # creature's controller", "1 damage to any target, 2 damage to another
        # target, and 3 damage to a third target": one dealer, each amount
        # with its own recipient (CR 608.2c).
        look = stream.mark()
        comma = stream.accept(",")
        if not stream.accept("and") and not comma:
            break
        same = None if comma else _same_amount_to(stream, dealt[-1])
        if same is not None:
            dealt.append(same)
            continue
        number = stream.mark()
        if parse_value(stream) is None or not stream.at_phrase("damage to"):
            stream.reset(look)
            break
        stream.reset(number)
        more = _damage_amount_to(stream, dealer, None)
        if more is None:
            stream.reset(look)
            break
        dealt.append(more)
    if len(dealt) == 1:
        return designated, first
    return designated, Effect(EffectKind.SEQUENCE, children=tuple(dealt), text="deal damage")


def _same_amount_to(stream: Stream, before: Effect) -> Effect | None:
    """"... deals 4 damage to target player *and each creature that player
    controls*", "1 damage to you *and each creature you control*": the same
    amount to other recipients, whose own words may name the first."""
    if before.kind is not EffectKind.DAMAGE:
        return None
    mark = stream.mark()
    if stream.accept("each"):
        stream.reset(mark)
        spec, targeted = parse_target(stream)
        if spec is not None and not targeted and (stream.done or stream.at(".", ",", "and", "equal")):
            return replace(before, targets=spec, players=None, is_targeted=False, text="deal damage")
    stream.reset(mark)
    return None


def _damage_amount_to(stream: Stream, dealer: ObjectFilter | None, each: ObjectFilter | None) -> Effect | None:
    """"N damage to <recipient>", "damage equal to its power to <recipient>"."""
    amount = parse_value(stream)
    if not stream.accept("damage"):
        return None
    # "deals damage *equal to its power*" - the amount after the noun, which
    # every other counted clause reads and this one did not, so the whole
    # fight-and-ping family failed.
    if amount is None:
        amount = _scaled(stream, Value.of(1))
        if amount.is_constant and amount.constant == 1:
            amount = None
    if not stream.accept("to"):
        return None

    if stream.accept("itself"):
        # The dealer itself: the target or the object the sentence names, or
        # this object.
        itself = dealer if dealer is not None else ObjectFilter(source_only=True)
        return _once_for(each, Effect(
            EffectKind.DAMAGE,
            targets=itself,
            amount=_scaled(stream, amount or Value.of(1)),
            damage_source=dealer,
            text=_TO_ITSELF,
        ))
    if each is not None and stream.accept_phrase("its controller"):
        # "Each creature deals 1 damage to its controller" (Rakdos Charm).
        return _once_for(each, Effect(
            EffectKind.DAMAGE,
            players=PlayerFilter(PlayerScope.REMEMBERED_CONTROLLER),
            amount=_scaled(stream, amount or Value.of(1)),
            damage_source=dealer,
            text="deal damage",
        ))
    if each is not None:
        # "Each of those creatures ...": they are what "that creature" was.
        rest = [token.lower for token in stream.tokens[stream.mark() :]]
        to = rest[: rest.index(".")] if "." in rest else rest
        if {"that", "those", "its", "their", "it", "them"} & set(to):
            return None

    attacker = _the_one_attacking(stream)
    if attacker is not None:
        # Hellrider: whoever or whatever that creature attacks (CR 508.1b).
        return None if each is not None else Effect(
            EffectKind.DAMAGE, targets=attacker, amount=_scaled(stream, amount or Value.of(1)), damage_source=dealer,
            keywords=(WHAT_IT_ATTACKS,), text="deal damage",
        )

    # CR 115.4: "any target" is a creature, player, planeswalker or battle.
    # "Any other target", "another target", "a third target": other than this
    # object, or than the targets before it (``_other_than_earlier_targets``).
    look = stream.mark()
    other = stream.accept_phrase("any other target") or stream.accept_phrase("another target") or stream.accept_phrase("a third target")
    if other and not (stream.done or stream.at(".", ",", "and", "equal", "instead")):
        stream.reset(look)
        other = False
    if other or stream.accept_phrase("any target"):
        after = parse_value(stream) if amount is None else None
        return _once_for(each, Effect(
            EffectKind.DAMAGE,
            targets=replace(ANY_TARGET, other_than_source=bool(other)),
            amount=amount or after or Value.of(1),
            is_targeted=True,
            damage_source=dealer,
            text="deal damage to any target",
        ))

    if stream.accept_phrase("each of up to two other targets"):
        # Drakuseth: up to two of any target, other than the one before (CR 115.4, 601.2c)
        return _once_for(each, Effect(
            EffectKind.DAMAGE,
            targets=replace(ANY_TARGET, other_than_source=True, count=Value.of(2), up_to=True),
            amount=amount or Value.of(1),
            is_targeted=True,
            damage_source=dealer,
            text="deal damage to any target",
        ))

    targets, targeted = parse_target(stream)
    if targets is not None:
        # "to each other creature *and each opponent*": the same amount to
        # those players too, as one event when neither is a target. (It was a
        # flag on the filter, which only a target's reader looks at, so
        # Earthquake and Pestilence dealt the players nothing.)
        look = stream.mark()
        also = None
        if stream.accept("and"):
            also, also_targeted = parse_player_filter(stream)
            # "... to target creature and *you gain* 2 life" (Last Kiss)
            # starts another instruction: nobody else is dealt damage.
            ends = stream.done or stream.at(".", ",", ";", "and", "equal", "where", "for", "instead", "unless", "if")
            if also is None or also_targeted or not ends:
                stream.reset(look)
                also = None
        dealt = Effect(
            EffectKind.DAMAGE,
            targets=targets,
            players=None if targeted else also,
            amount=_scaled(stream, amount or Value.of(1)),
            is_targeted=targeted,
            damage_source=dealer,
            text="deal damage",
        )
        if targeted and also is not None:
            theirs = replace(dealt, targets=None, players=also, is_targeted=False)
            dealt = Effect(EffectKind.SEQUENCE, children=(dealt, theirs), text="deal damage")
        return _once_for(each, dealt)
    players, player_targeted = parse_player_filter(stream)
    if players is None:
        return None
    return _once_for(each, Effect(
        EffectKind.DAMAGE,
        targets=None if player_targeted else _and_what_they_control(stream, players),
        players=players,
        amount=_scaled(stream, amount or Value.of(1)),
        is_targeted=player_targeted,
        damage_source=dealer,
        text="deal damage",
    ))


#: ``keywords`` of a DAMAGE dealt not to its ``targets`` but to what they attack.
WHAT_IT_ATTACKS = "what it's attacking"


def _the_one_attacking(stream: Stream) -> ObjectFilter | None:
    """"(to) the player or planeswalker *it*'s attacking"."""
    look = stream.mark()
    if stream.accept_phrase("the player or planeswalker"):
        for said, one in (
            ("it's attacking", ObjectFilter(remembered=True)), ("that creature is attacking", ObjectFilter(remembered=True)),
            ("this creature is attacking", ObjectFilter(source_only=True)),
        ):
            if stream.accept_phrase(said):
                return one
    stream.reset(look)
    return None


def _and_what_they_control(stream: Stream, players: PlayerFilter) -> ObjectFilter | None:
    """"To each opponent *and each creature and planeswalker they control*":
    "they" are those players, whoever controls the source, and it is all one
    event (CR 120.1)."""
    whose = {PlayerScope.EACH_OPPONENT: ControllerRelation.OPPONENT, PlayerScope.EACH_PLAYER: ControllerRelation.ANY}.get(players.scope)
    look = stream.mark()
    if whose is not None and stream.accept("and") and stream.at("each"):
        spec, targeted = parse_target(stream)
        if spec is not None and not targeted and spec.controller is ControllerRelation.SPECIFIC:
            return replace(spec, controller=whose)
    stream.reset(look)
    return None


#: Damage a permanent deals to itself: the one recipient that is the dealer.
_TO_ITSELF = "deal damage to itself"


def _once_for(each: ObjectFilter | None, effect: Effect) -> Effect:
    """The instruction done once for each of those objects, each being "it"
    in turn; or as it is, for one dealer."""
    from .object_referents import ONCE_FOR_EACH

    if each is None:
        return effect
    return Effect(
        EffectKind.REPEAT, amount=Value(kind=ValueKind.COUNT, filter=each), children=(effect,), text=ONCE_FOR_EACH
    )


def _life_amount(stream: Stream) -> Value | None:
    """The amount in a life clause, which sits on either side of "life".

    "gain 3 life" puts it before; "gain life equal to its toughness" puts it
    after. Both forms are common enough that handling only one costs hundreds
    of cards.
    """
    amount = parse_value(stream)
    if amount is not None:
        if amount.kind in HALVES and amount.operands[0].kind is ValueKind.LIFE_TOTAL:
            return amount  # "loses half their life"
        return amount if stream.accept("life") else None
    if not stream.accept("life"):
        return None
    return parse_value(stream)


@clause("gain-life")
def _gain_life(stream: Stream) -> Effect | None:
    players, targeted = parse_player_filter(stream)
    if not stream.accept("gain", "gains"):
        return None
    amount = _life_amount(stream)
    if amount is None:
        return None
    amount = _scaled(stream, amount)
    return Effect(
        EffectKind.GAIN_LIFE,
        players=players or YOU,
        amount=amount,
        is_targeted=targeted,
        text="gain life",
    )


@clause("lose-life")
def _lose_life(stream: Stream) -> Effect | None:
    players, targeted = parse_player_filter(stream)
    if not stream.accept("lose", "loses"):
        return None
    amount = _life_amount(stream)
    if amount is None:
        return None
    amount = _scaled(stream, amount)
    return Effect(
        EffectKind.LOSE_LIFE,
        players=players or YOU,
        amount=amount,
        is_targeted=targeted,
        text="lose life",
    )


@clause("extra-turn-skipped")
def _extra_turn_skipped(stream: Stream) -> Effect | None:
    """"If an opponent would begin an extra turn, that player skips that turn
    instead." (Stranglehold; CR 614.1b.)"""
    from ..rules.cr500_turn_structure.restrictions import Act, Restriction

    if not stream.accept("if"):
        return None
    whose = PlayerScope.EACH_PLAYER if stream.accept_phrase("a player") else PlayerScope.EACH_OPPONENT if stream.accept_phrase("an opponent") else None
    if whose is None or not stream.accept_phrase("would begin an extra turn") or not stream.accept(",") or not stream.accept_phrase("that player skips that turn instead"):
        return None
    return Effect(
        EffectKind.RESTRICTION, restrictions=(Restriction(act=Act.BEGIN_EXTRA_TURN, players=PlayerFilter(whose), text="skips extra turns"),), text="extra turns are skipped"
    )


@clause("extra-turn")
def _extra_turn(stream: Stream) -> Effect | None:
    """"Take an extra turn after this one." "Take two extra turns after this
    one." (CR 500.7.) With "At the beginning of that turn's end step, you
    lose the game" (Final Fortune), the delayed ability waits for that very
    turn: not the next end step, nor another extra turn taken first."""
    players, targeted = parse_player_filter(stream)
    if not stream.accept("take", "takes"):
        return None
    turns = Value.of(1) if stream.accept_phrase("an extra turn after this one") else None
    if turns is None:
        number = stream.accept_number()
        if number is None or number < 2 or not stream.accept_phrase("extra turns after this one"):
            return None
        turns = Value.of(number)
    extra = Effect(
        EffectKind.EXTRA_TURN,
        players=players or YOU,
        is_targeted=targeted,
        amount=turns,
        text="take an extra turn" if turns.constant == 1 else "take extra turns",
    )
    mark = stream.mark()
    if turns.constant == 1 and players in (None, YOU) and stream.accept(".") and stream.accept_phrase("at the beginning of that turn's end step"):
        stream.accept(",")
        then = parse_effect(stream)
        if then is not None:
            from .triggers import parse_delayed_when

            at_end = Effect(
                EffectKind.DELAYED_TRIGGER,
                trigger=parse_delayed_when(Stream.of("at the beginning of the next end step")),
                children=(then,),
                keywords=("that-extra-turn",),
                text="at that turn's end step",
            )
            return Effect(EffectKind.SEQUENCE, children=(extra, at_end), text="take an extra turn, and at its end step")
    stream.reset(mark)
    return extra


@clause("you-control-enchanted")
def _you_control_enchanted(stream: Stream) -> Effect | None:
    """"You control enchanted creature." (Control Magic, Treachery, Mind
    Control): the Aura's static control change, layer 2 (CR 613.1b) - the
    same effect as "gain control of enchanted creature", which the engine
    applies while the Aura is on the battlefield."""
    mark = stream.mark()
    if not stream.accept_phrase("you control") or not stream.at("enchanted"):
        stream.reset(mark)
        return None
    spec = parse_object_filter(stream)
    if spec is None or spec.has_attached is None or not spec.has_attached.source_only:
        stream.reset(mark)
        return None
    return Effect(EffectKind.GAIN_CONTROL, targets=spec, duration=Duration.PERMANENT, text="gain control")


@clause("choose-discard-from-hand")
def _choose_discard_from_hand(stream: Stream) -> Effect | None:
    """"You choose a nonland card from it. That player discards that card."
    (Duress, Thoughtseize, Inquisition of Kozilek; CR 701.9b): after a hand
    is revealed, its caster picks a card matching the filter and that player
    discards it. The engine's DISCARD has neither the chooser nor the filter,
    so this is the named kind ``choose-discard-from-hand`` with the filter as
    its ``targets``."""
    mark = stream.mark()
    if not stream.accept_phrase("you choose"):
        return None
    spec = parse_object_filter(stream)
    if spec is None or spec.up_to:
        stream.reset(mark)
        return None
    if not stream.accept_phrase("from it"):
        stream.reset(mark)
        return None
    # "... from it with mana value 3 or less" (Inquisition): the filter's tail.
    if stream.at("with"):
        end = stream.mark()
        while end < len(stream.tokens) and stream.tokens[end].text != ".":
            end += 1
        words = " ".join(t.text for t in stream.tokens[stream.mark() : end])
        probe = Stream.of("card " + words)
        tail = parse_object_filter(probe)
        if tail is None or not probe.done or tail.mana_value is None:
            stream.reset(mark)
            return None
        spec = replace(spec, mana_value=tail.mana_value)
        stream.reset(end)
    stream.skip_punct(".")
    if not (stream.accept_phrase("that player discards that card") or stream.accept_phrase("that player discards it")):
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.DUMMY,
        rule="choose-discard-from-hand",
        targets=replace(spec, count=None, zones=frozenset({Zone.HAND})),
        text="you choose a card from it; that player discards it",
    )


@clause("becomes-day-or-night")
def _becomes_day_or_night(stream: Stream) -> Effect | None:
    """"It becomes night." (CR 731.1); "If it's neither day nor night, it
    becomes day as this creature enters", done as it enters (CR 614.1c)."""
    neither = stream.accept_phrase("if it's neither day nor night")
    if neither:
        stream.skip_punct(",")
    if not stream.accept_phrase("it becomes"):
        return None
    now = stream.next().lower
    if now not in ("day", "night"):
        return None
    becomes = Effect(
        EffectKind.BECOME_DAY_NIGHT,
        keywords=(now, "if neither") if neither else (now,),
        text=f"it becomes {now}",
    )
    if not stream.accept("as"):
        return becomes
    entering = parse_object_filter(stream)
    if entering is None or not entering.source_only or not stream.accept("enters"):
        return None
    return Effect(EffectKind.SEQUENCE, children=(becomes,), duration=Duration.PERMANENT, text="as this enters")


@clause("become-monarch")
def _become_monarch(stream: Stream) -> Effect | None:
    """"You become the monarch." (CR 724). The monarch's draw at end step and
    the steal on combat damage are the rules' own; both engines carry them
    out (engine/src/rules/cr700_additional_rules/designations.ts)."""
    players, targeted = parse_player_filter(stream)
    if not stream.accept("become", "becomes"):
        return None
    if not stream.accept_phrase("the monarch"):
        return None
    return Effect(
        EffectKind.BECOME_MONARCH,
        players=players or YOU,
        is_targeted=targeted,
        text="become the monarch",
    )


@clause("create-emblem")
def _create_emblem(stream: Stream) -> Effect | None:
    """"You get an emblem with "<ability>"." (CR 114). There is no emblem
    effect kind yet, so this is the named placeholder ``create-emblem``
    carrying the emblem's abilities, read in full, as ``granted_abilities``:
    the engine's ``doCreateEmblem`` (resolve.ts) takes exactly that."""
    players, targeted = parse_player_filter(stream)
    if not stream.accept("get", "gets"):
        return None
    if not stream.accept_phrase("an emblem with"):
        return None
    granted = _quoted_run(stream)
    if not granted or any("exiled with this" in (ability.text or "") for ability in granted):
        # "Cards exiled with Tibalt": with the permanent, not the emblem.
        return None
    return Effect(
        EffectKind.DUMMY,
        rule="create-emblem",
        players=players or YOU,
        is_targeted=targeted,
        granted_abilities=tuple(granted),
        text="get an emblem",
    )


@clause("take-initiative")
def _take_initiative(stream: Stream) -> Effect | None:
    """"You take the initiative." (CR 726). What taking it sets off - the
    venture into Undercity - is the rules' own triggered ability, not part
    of the card's effect."""
    players, targeted = parse_player_filter(stream)
    if not stream.accept("take", "takes"):
        return None
    if not stream.accept_phrase("the initiative"):
        return None
    return Effect(
        EffectKind.TAKE_INITIATIVE,
        players=players or YOU,
        is_targeted=targeted,
        text="take the initiative",
    )


# ---------------------------------------------------------------------------
# Removal
# ---------------------------------------------------------------------------


@clause("destroy")
def _destroy(stream: Stream) -> Effect | None:
    if not stream.accept("destroy", "destroys"):
        return None
    targets, targeted = parse_target(stream)
    if targets is None:
        return None

    # "Destroy target artifact, target creature, target enchantment, and
    # target land." Four separate choices, so four separate effects: a union
    # filter with a count of four would let all four be artifacts.
    extra = _more_targets(stream)
    first = Effect(
        EffectKind.DESTROY, targets=targets, is_targeted=targeted, text="destroy"
    )
    if not extra:
        return first
    return Effect(
        EffectKind.SEQUENCE,
        children=(
            first,
            *(
                Effect(
                    EffectKind.DESTROY,
                    targets=spec,
                    is_targeted=flag,
                    keywords=(AND_TARGET,),
                    text="destroy",
                )
                for spec, flag in extra
            ),
        ),
        text="destroy several separate targets",
    )


def _one_or_more(spec: ObjectFilter) -> ObjectFilter:
    """"Sacrifice one or more Treasures", "exile one or more creature cards
    from your graveyard": as many as the player likes, one at least (CR
    107.1c), not exactly one."""
    return replace(spec, count=None, up_to=True, fewest=1)


@clause("exile")
def _exile(stream: Stream) -> Effect | None:
    mark = stream.mark()
    # "*Each player* exiles all creature cards from their graveyard" - the
    # exiler need not be you, and reading it as your own exile pointed the
    # whole effect at the wrong graveyards.
    who, who_targeted = parse_player_filter(stream)
    if not stream.accept("exile", "exiles"):
        stream.reset(mark)
        return None
    if who is None and stream.accept_phrase("the spell you cast"):
        # "Copy it, then exile the spell you cast ..." (Taigam, Master Opportunist).
        return Effect(
            EffectKind.EXILE, targets=ObjectFilter(remembered=True, zones=frozenset({Zone.STACK})),
            keywords=(THE_COPIED_SPELL,), text="exile the spell copied",
        )
    some = stream.at_phrase("one or more")
    targets, targeted = parse_target(stream)
    if targets is None:
        return None
    if some and not targeted:
        targets = _one_or_more(targets)
    if (
        who is not None
        and who.scope is not PlayerScope.YOU
        and (targets.count is not None or targeted)
    ):
        # "That player exiles two cards from their graveyard": that player
        # chooses, from their own graveyard. The effect has no chooser and
        # the zone no owner here, so it read as you exiling any two cards
        # from any graveyard (Curse of Oblivion). "Each player exiles all
        # ..." is the same whoever does it, and stays read.
        stream.reset(mark)
        return None
    # "exile them from your graveyard" - the zone says where they are, which
    # a pronoun noun phrase cannot carry on its own.
    origin = None
    mark = stream.mark()
    if stream.accept("from"):
        origin = parse_zone(stream)
        if origin is None:
            stream.reset(mark)
    return Effect(
        EffectKind.EXILE,
        targets=targets,
        from_zone=origin,
        # "Each player exiles all creature cards from their graveyard": kept,
        # so the sentence's next verbs ("then sacrifices ...") are each
        # player's too, not yours (Living Death).
        players=who if who is not None and who.scope is not PlayerScope.YOU else None,
        # "Target player exiles all cards with flashback from their
        # graveyard" (Tombfire): the player is the target (CR 115.1), and
        # the cards are theirs.
        is_targeted=targeted or bool(who_targeted),
        text="exile",
    )


@clause("exile-with-counters")
def _exile_with_counters(stream: Stream) -> Effect | None:
    """"Exile it *with three time counters on it*", "exile a card from your
    hand with a number of time counters on it equal to its mana value": two
    instructions, the second about what the first exiled."""
    mark = stream.mark()
    for read in (_exile_top, _exile):
        stream.reset(mark)
        exiled = read(stream)
        if exiled is None or exiled.duration or exiled.kind is not EffectKind.EXILE:
            continue
        before = stream.mark()
        stream.accept_phrase("face down")
        if stream.at("with"):
            break
        stream.reset(before)
        # "Exile target nonland card from your graveyard with two time
        # counters on it": no card there has any; they are put on it.
        spec = exiled.targets
        if spec is None or not spec.has_counter or spec.zones & {Zone.BATTLEFIELD, Zone.EXILE} or not spec.zones:
            continue
        back = next((i for i in range(before - 1, mark, -1) if stream.tokens[i].lower == "with"), None)
        if back is None:
            continue
        exiled = replace(exiled, targets=replace(spec, has_counter="", counter_constraint=None))
        stream.reset(back)
        break
    else:
        stream.reset(mark)
        return None
    face_down = stream.tokens[stream.mark() - 1].lower == "down"
    stream.accept("with")
    start = stream.mark()
    end = next((i for i in range(start, len(stream.tokens)) if stream.tokens[i].lower == "on"), None)
    if end is None or stream.tokens[end - 1].lower not in ("counter", "counters"):
        stream.reset(mark)
        return None
    # "Put a croak counter on it", which the counters' own reader takes, and
    # its "equal to" after it.
    inner = Stream.of("put " + " ".join(t.text for t in stream.tokens[start:]))
    counters = parse_effect(inner)
    if (
        counters is None or counters.kind is not EffectKind.ADD_COUNTERS or counters.is_targeted
        or counters.targets is None or not counters.targets.remembered
    ):
        stream.reset(mark)
        return None
    stream.reset(start + inner.mark() - 1)
    if face_down:
        exiled = replace(exiled, keywords=(*exiled.keywords, "face down"))
    return Effect(EffectKind.SEQUENCE, children=(exiled, counters), text="exile with counters on it")


@clause("sacrifice")
def _sacrifice(stream: Stream) -> Effect | None:
    players, player_targeted = parse_player_filter(stream)
    if not stream.accept("sacrifice", "sacrifices"):
        return None
    half = half_of_theirs(stream)
    some = half is None and stream.at_phrase("one or more")
    targets, targeted = (half, False) if half is not None else parse_target(stream)
    if some and targets is not None:
        targets = _one_or_more(targets)
    if targets is None or targeted:
        # Nothing is sacrificed as a target: CR 701.21a lets a player
        # sacrifice only what they control, chosen as the instruction is
        # carried out.
        return None
    # "a creature of their choice" says who picks, which is the player
    # sacrificing anyway. Read here, as part of the noun phrase: left for
    # the next clause it became an effect of its own, and "sacrifices a
    # permanent of their choice unless they pay {1}" hung the "unless" on
    # the empty "of their choice" and sacrificed unconditionally.
    look = stream.mark()
    if not (stream.accept("of") and stream.accept_phrase("their choice")):
        stream.reset(look)
    return Effect(
        EffectKind.SACRIFICE,
        targets=targets,
        players=players or YOU,
        # "Target player sacrifices a creature": the *player* is the target
        # (CR 115.1), chosen as the spell or ability goes on the stack
        # (CR 601.2c), and the spell fizzles if they are gone (CR 608.2b).
        is_targeted=bool(players is not None and player_targeted),
        text="sacrifice",
    )


@clause("counter")
def _counter_spell(stream: Stream) -> Effect | None:
    if not stream.accept("counter", "counters"):
        return None
    targets, targeted = parse_target(stream)
    if targets is None:
        return None
    return Effect(
        EffectKind.COUNTER_SPELL,
        targets=targets,
        is_targeted=targeted,
        text="counter",
    )


@clause("return-to-hand")
def _return_to_hand(stream: Stream) -> Effect | None:
    """"Return target creature to its owner's hand.", "each player returns all
    creature cards from their graveyard to the battlefield" (each their own)."""
    who, who_targeted = parse_player_filter(stream)
    if not stream.accept("return", "returns"):
        return None
    if who is not None:
        return None if who_targeted else _somebody_returns(stream, who)
    if stream.accept_phrase("to your hand"):
        # "Return to your hand target artifact card in your graveyard with lesser mana value"
        targets, targeted = parse_target(stream)
        if not targeted or targets.zones != frozenset({Zone.GRAVEYARD}) or targets.owner is not ControllerRelation.YOU:
            return None
        return Effect(EffectKind.RETURN_TO_HAND, targets=targets, is_targeted=True, text="return to hand")
    targets, targeted = parse_target(stream)
    if targets is None:
        return None
    others: list[ObjectFilter] = []
    while targeted:
        look = stream.mark()
        stream.skip_punct(",")
        stream.accept("and")
        other, again = parse_target(stream) if stream.mark() != look else (None, False)
        if other is None or not again:
            stream.reset(look)
            break
        others.append(other)
    if others:
        return _return_each(stream, [targets, *others])
    # The plural is a different string entirely - the tokenizer keeps a
    # possessive whole, so "owners'" and "owner's" share no prefix - and mass
    # bounce is written in the plural without exception.
    if (
        stream.accept_phrase("to its owner's hand")
        or stream.accept_phrase("to their owner's hand")
        or stream.accept_phrase("to their owners' hands")
        or stream.accept_phrase("to their owners' hand")
        or stream.accept_phrase("to your hand")
    ):
        return Effect(
            EffectKind.RETURN_TO_HAND,
            targets=targets,
            is_targeted=targeted,
            text="return to hand",
        )
    if stream.accept("to"):
        zone = parse_zone(stream)
        if zone is None:
            return None
        kind = (
            EffectKind.PUT_ONTO_BATTLEFIELD
            if zone is Zone.BATTLEFIELD
            else EffectKind.MOVE_ZONE
        )
        return Effect(
            kind,
            targets=targets,
            zone=zone,
            is_targeted=targeted,
            text="return",
        )
    return None


# ---------------------------------------------------------------------------
# Permanents
# ---------------------------------------------------------------------------


def _somebody_returns(stream: Stream, who: PlayerFilter) -> Effect | None:
    """After "each player returns": cards of their own graveyard."""
    if who.scope is PlayerScope.YOU:
        return None
    start = stream.mark()
    targets, targeted = parse_target(stream)
    if targets is None or targeted or targets.zones != frozenset({Zone.GRAVEYARD}):
        return None
    if "from their graveyard" not in " ".join(token.lower for token in stream.tokens[start : stream.pos]):
        return None
    targets = replace(targets, owner=ControllerRelation.YOU)  # each one's own
    if stream.accept_phrase("to their hand"):
        return Effect(EffectKind.RETURN_TO_HAND, targets=targets, players=who, text="return to hand")
    if not stream.accept_phrase("to the battlefield"):
        return None
    tapped = stream.accept("tapped")
    return Effect(
        EffectKind.PUT_ONTO_BATTLEFIELD, targets=targets, players=who, zone=Zone.BATTLEFIELD, keywords=("tapped",) if tapped else (), text="return"
    )


def _return_each(stream: Stream, specs: list[ObjectFilter]) -> Effect | None:
    """"Return target creature you control and target creature you don't
    control to their owners' hands." (Peel from Reality); "Return up to one
    target instant card and up to one target sorcery card from your graveyard
    to your hand." - "from your graveyard" is said once, for both."""
    if not (stream.accept_phrase("to their owners' hands") or stream.accept_phrase("to your hand")):
        return None
    last = specs[-1]
    if Zone.BATTLEFIELD not in last.zones:
        # "a target creature *card*" names no zone of its own.
        specs = [s if s.owner is not ControllerRelation.ANY or Zone.GRAVEYARD in s.zones else replace(s, zones=last.zones, owner=last.owner) for s in specs]
    each = [Effect(EffectKind.RETURN_TO_HAND, targets=s, is_targeted=True, keywords=(AND_TARGET,) if i else (), text="return to hand") for i, s in enumerate(specs)]
    return Effect(EffectKind.SEQUENCE, children=tuple(each), text="return each")


#: "It" here is the target just chosen, whatever was targeted before (``compile``).
TAP_OR_UNTAP_IT = "tap or untap it"


@clause("tap-or-untap")
def _tap_or_untap(stream: Stream) -> Effect | None:
    """"Tap or untap target permanent" (Pestermite): one target, and which of
    the two is chosen as it resolves (CR 608.2d). "Untap and goad that
    creature" (Besmirch): both are done to it."""
    if stream.accept_phrase("tap or untap"):
        kinds, choice = (EffectKind.TAP, EffectKind.UNTAP), True
    elif stream.accept_phrase("untap and goad"):
        kinds, choice = (EffectKind.UNTAP, EffectKind.GOAD), False
    else:
        return None
    targets, targeted = parse_target(stream)
    if targets is None:
        return None
    done = tuple(Effect(kind, targets=ObjectFilter(remembered=True) if targeted else targets, text=TAP_OR_UNTAP_IT) for kind in kinds)
    if choice:
        done = (Effect(EffectKind.CHOOSE_MODE, children=done, players=YOU, keywords=("as it resolves",), text="tap it or untap it"),)
    if targeted:
        done = (Effect(EffectKind.NOTHING, targets=targets, is_targeted=True, text="choose target"), *done)
    return done[0] if len(done) == 1 else Effect(EffectKind.SEQUENCE, children=done, text="tap or untap")


@clause("tap-untap")
def _tap(stream: Stream) -> Effect | None:
    mark = stream.mark()
    # "and you untap all lands you control" (Sword of Feast and Famine): the
    # subject said after another player's action; tapping is yours anyway.
    if stream.accept("you") and not stream.at("tap", "untap"):
        stream.reset(mark)
    if stream.accept("tap", "taps"):
        kind = EffectKind.TAP
    elif stream.accept("untap", "untaps"):
        kind = EffectKind.UNTAP
    else:
        return None
    targets, targeted = parse_target(stream)
    if targets is None:
        return None
    first = Effect(kind, targets=targets, is_targeted=targeted, text="tap/untap")
    look = stream.mark()
    if not targeted and stream.accept("and") and not stream.at("target", "up"):
        # "Untap it *and all Samurai you control*" (Godo, Bandit Warlord).
        others = parse_object_filter(stream)
        if others is not None and (stream.done or stream.at(".", ",", "and")):
            also = Effect(kind, targets=others, text="tap/untap")
            return Effect(EffectKind.SEQUENCE, children=(first, also), text="tap/untap each")
    stream.reset(look)
    return first


@clause("add-counters")
def _add_counters(stream: Stream) -> Effect | None:
    """"Put a +1/+1 counter on target creature." "Put a +1/+1 counter on each
    creature you control and a loyalty counter on each planeswalker you
    control": one verb, each kind and number with its own recipient."""
    if stream.at_phrase("you put"):
        stream.next()  # "they lose 1 life and *you put* a -1/-1 counter on ..."
    if not stream.accept("put", "puts"):
        return None
    first = _counters_on(stream)
    if first is None:
        return None
    put = [first]
    while True:
        look = stream.mark()
        comma = stream.accept(",")
        if not stream.accept("and") and not comma:
            break
        count = stream.mark()
        if _how_many_counters(stream) is None or not stream.at("on"):
            stream.reset(look)
            break
        stream.reset(count)
        more = _counters_on(stream)
        if more is None:
            stream.reset(look)
            break
        put.append(more)
    return first if len(put) == 1 else Effect(EffectKind.SEQUENCE, children=tuple(put), text="add counters")


def _counters_on(stream: Stream) -> Effect | None:
    """"a +1/+1 counter on target creature", after "put"; "two +1/+1 counters
    and a flying counter on this creature", every kind on the one object."""
    kinds = [_how_many_counters(stream, said_later=True)]
    if kinds[0] is None:
        return None
    while not stream.at("on"):
        stream.accept(",")
        if not (stream.accept("and") or stream.tokens[stream.mark() - 1].text == ","):
            return None
        more = _how_many_counters(stream)
        if more is None:
            return None
        kinds.append(more)
    stream.next()
    targets, targeted = parse_target(stream)
    if targets is None:
        return None
    amount = kinds[0][0]
    if stream.accept_phrase("equal to"):
        # "put a number of +1/+1 counters on it equal to its power" - the
        # count trails the target rather than preceding the counter.
        trailing = parse_value(stream)
        if trailing is None or len(kinds) > 1:
            return None
        amount = trailing
    if any(count is A_NUMBER for count in (amount, *(k[0] for k in kinds[1:]))):
        return None  # "a number of counters", and the text doesn't say what number
    if len(kinds) == 1:
        kinds = [(_scaled(stream, amount), kinds[0][1])]
    put = tuple(
        Effect(
            EffectKind.ADD_COUNTERS,
            targets=targets,
            counter_type=counter,
            amount=count,
            is_targeted=targeted,
            text="add counters",
        )
        for count, counter in kinds
    )
    return put[0] if len(put) == 1 else Effect(EffectKind.SEQUENCE, children=put, text="add counters")


#: "A number of ...", until "equal to ..." says what number.
A_NUMBER = Value(constant=1)


def _number_said(stream: Stream, amount: Value) -> Value | None:
    """"... equal to its power", which "a number of ..." needs after it."""
    if amount is not A_NUMBER:
        return amount
    return parse_value(stream) if stream.accept_phrase("equal to") else None


def _how_many_counters(stream: Stream, *, said_later: bool = False) -> tuple[Value, str] | None:
    """"a +1/+1 counter", "three charge counters", "a number of oil counters
    equal to its power": how many and which. ``said_later``: the caller reads
    the "equal to ..." that comes after "on it"."""
    amount = A_NUMBER if stream.accept_phrase("a number of") else parse_value(stream) or Value.of(1)
    stream.accept("additional")
    token = stream.peek()
    if token.kind is TokenKind.PT:
        counter = token.text
    elif token.kind is TokenKind.WORD and token.lower != "fewer" and token.lower not in _NO_KIND_OF_COUNTER:
        counter = token.lower
    else:
        return None
    stream.next()
    if stream.at("strike") and counter in ("first", "double"):
        stream.next()
        counter += " strike"
    if not stream.accept("counter", "counters"):
        return None
    if amount is A_NUMBER and (stream.at_phrase("equal to") or not said_later):
        amount = _number_said(stream, amount)
    return None if amount is None else (amount, counter)


@clause("remove-counters")
def _remove_counters(stream: Stream) -> Effect | None:
    """"Remove a +1/+1 counter from target creature."

    The mirror of ``_add_counters``, and it simply did not exist: putting a
    counter on something parsed and taking one off did not, although
    ``REMOVE_COUNTERS`` has had an executor all along. Every -1/-1 counter
    payoff, every vanishing and suspend rider written out in full, and every
    "remove a charge counter" engine failed on a sentence whose twin the
    grammar already read.

    "Remove all X counters" is ``counter_moves.remove_all``: how many are
    there is a question about the game state rather than about the card.
    """
    if not stream.accept("remove", "removes"):
        return None
    everything = remove_all(stream)
    if everything is not None:
        return everything
    amount = parse_value(stream)
    if amount is None:
        return None
    counter = _counter_word(stream)
    if counter is None:
        return None
    if not stream.accept("from"):
        return None
    targets, targeted = parse_target(stream)
    if targets is None:
        return None
    return Effect(
        EffectKind.REMOVE_COUNTERS,
        targets=targets,
        counter_type=counter,
        amount=amount,
        is_targeted=targeted,
        text="remove counters",
    )


@clause("pump")
def _pump(stream: Stream) -> Effect | None:
    """"Target creature gets +2/+2 until end of turn."."""
    targets, targeted = parse_target(stream)
    if targets is None:
        targets, targeted = SELF, False
        if not stream.accept("this"):
            return None
        stream.accept("creature", "permanent")
    if not stream.accept("gets", "get"):
        return None
    stream.accept_phrase("an additional")  # "+2/+2" on top of an earlier one (Fistful of Force)
    token = stream.peek()
    if token.kind is not TokenKind.PT:
        return None
    stream.next()
    power, _, toughness = token.text.partition("/")
    power_value, toughness_value = _pt_value(power), _pt_value(toughness)

    # "gets +2/+2 and has trample and lifelink" is one sentence granting two
    # different things in two different layers. Reading only the P/T half and
    # failing on the rest cost more abilities than any other single gap.
    granted = _also_gains(stream)
    lost = _also_loses(stream)
    duration = _duration(stream)

    pump = Effect(
        EffectKind.MODIFY_PT,
        targets=targets,
        amount=power_value,
        amount2=toughness_value,
        duration=duration,
        is_targeted=targeted,
        text=f"gets {token.text}",
    )
    if not granted and not lost:
        return pump
    parts = [pump]
    if granted:
        parts.append(
            Effect(
                EffectKind.GRANT_ABILITY,
                targets=targets,
                granted_abilities=granted,
                duration=duration,
                is_targeted=targeted,
                text="and has " + ", ".join(a.text for a in granted),
            )
        )
    if lost:
        # Layer 6 removal alongside a layer 7 change, in one sentence.
        parts.append(
            Effect(
                EffectKind.REMOVE_ABILITIES,
                targets=targets,
                keywords=lost,
                duration=duration,
                is_targeted=targeted,
                text="and loses " + ", ".join(lost),
            )
        )
    return Effect(
        EffectKind.SEQUENCE,
        children=tuple(parts),
        text="gets P/T and gains abilities",
    )


def _all_creature_types(stream: Stream) -> bool:
    """"gains all creature types" - changeling, written out (CR 702.73a)."""
    return bool(
        stream.accept_phrase("all creature types")
        or stream.accept_phrase("every creature type")
    )


def _also_loses(stream: Stream) -> tuple:
    """A trailing "and loses flying" on a pump clause (layer 6, removal).

    The mirror of ``_also_gains``, and the reason Sword-style "gets +10/+10
    and loses flying" failed: the sentence grants and removes at once, and
    only the granting half had a reader.
    """
    mark = stream.mark()
    stream.skip_punct(",")
    if not stream.accept("and"):
        stream.reset(mark)
        return ()
    if not stream.accept("loses", "lose"):
        stream.reset(mark)
        return ()

    if stream.accept_phrase("all abilities"):
        return ("*",)
    granted = _quoted_run(stream)
    if not granted:
        stream.reset(mark)
        return ()
    return tuple(a.keyword or a.text for a in granted)


def _also_gains(stream: Stream) -> tuple:
    """A trailing "and has flying and trample" on a pump clause."""
    mark = stream.mark()
    stream.skip_punct(",")
    if not stream.accept("and"):
        stream.reset(mark)
        return ()
    if not stream.accept("has", "have", "gains", "gain"):
        stream.reset(mark)
        return ()

    # The same reader the grant clause uses, so "gets +2/+2 and has protection
    # from black" works in either order. This half used to have its own,
    # simpler list reader that knew nothing of quotations or of keywords that
    # take an argument, so the two orders disagreed about what a keyword is.
    granted = _quoted_run(stream)
    if granted:
        return granted
    # "have base power and toughness X/X *and gain all creature types*" -
    # changeling by another name, which a keyword run cannot express because
    # there is no keyword in the sentence.
    if _all_creature_types(stream):
        from ..rules.cr600_spells_and_abilities.abilities import Ability, AbilityKind

        return (
            Ability(AbilityKind.STATIC, keyword="Changeling", text="changeling"),
        )
    return _reset_empty(stream, mark)


def _reset_empty(stream: Stream, mark: int) -> tuple:
    stream.reset(mark)
    return ()


def _pt_value(text: str) -> Value:
    text = text.strip()
    if text in ("X", "+X"):
        return Value(kind=ValueKind.X)
    if text == "-X":
        return Value(
            kind=ValueKind.DIFFERENCE,
            operands=(Value.of(0), Value(kind=ValueKind.X)),
        )
    try:
        return Value.of(int(text))
    except ValueError:
        return Value.of(0)


def _quoted_run(stream: Stream) -> tuple:
    """A comma/and separated run of quoted abilities and bare keywords.

    Cards mix the two freely - "gains flying and '{T}: Draw a card'" - so one
    reader handles both. An unreadable quotation returns nothing at all rather
    than a partial list, because granting some of what a card says is a
    quieter kind of wrong than granting none of it.
    """
    from ..rules.cr600_spells_and_abilities.abilities import Ability, AbilityKind
    from ..rules.cr700_additional_rules.keywords import is_known

    granted: list = []
    while True:
        # "protection from black", "ward {2}", "protection from each color" -
        # keywords that take an argument. The run reader only knew bare names,
        # so a list stopped dead at the first one that carried a parameter.
        parameterised = _keyword_with_argument(stream)
        if parameterised == ():
            # A parameterised keyword whose argument cannot be read: the whole
            # grant fails rather than granting the keyword unqualified.
            return ()
        if parameterised is not None:
            granted.extend(parameterised)
        elif stream.peek().text == '"':
            inner = _read_quotation(stream)
            if inner is None:
                return ()
            granted.append(inner)
        else:
            token = stream.peek()
            if token.kind is not TokenKind.WORD:
                break
            pair = f"{token.text} {stream.peek(1).text}".strip()
            if is_known(pair):
                stream.next()
                stream.next()
                name = pair
            elif is_known(token.text):
                stream.next()
                name = token.text
            else:
                break
            built = _granted_keyword(name, stream)
            if built is None:
                return ()
            granted.extend(built)
        if not _another_keyword_follows(stream):
            break
    return tuple(granted)


def _granted_keyword(name: str, stream: Stream):
    """A keyword named in a grant, expanded exactly as a printed one would be.

    "Creatures you control have prowess" grants prowess - the triggered
    ability CR 702.108a defines - not an inert ability that happens to be
    called Prowess. Granted keywords used to be built as a bare name, which is
    right for flying (the engine asks for it by name) and silently wrong for
    every keyword that is really a trigger or carries a quality: granted
    prowess, exalted, annihilator 2 and swampwalk all did nothing while the
    card read as understood. So the keyword registry expands it, and the grant
    fails when the registry's expansion is itself not understood - a keyword
    the engine cannot run is not granted as if it could.

    A numeric argument ("afflict 3", "toxic 1") or a mana cost ("ninjutsu
    {2}{U}{B}") is read here; nothing else is. Where the expansion is just the
    named static ability, the bare form is kept, which is the same ability.
    """
    from ..rules.cr600_spells_and_abilities.abilities import Ability, AbilityKind
    from ..rules.cr700_additional_rules.cr702_keyword_impl import KeywordInstance, build
    from .compile import understood

    amount = 0
    cost = None
    look = stream.mark()
    number = stream.accept_number()
    if number is not None:
        # "mobilize X, where X is ..." is not read here; a plain number is.
        amount = number
    elif stream.peek().kind is TokenKind.SYMBOL:
        from ..rules.cr100_game_concepts.cr118_costs import Cost

        symbols = _mana_run(stream)
        if not symbols:
            stream.reset(look)
            return None
        cost = Cost.mana("".join(symbols))
        if symbols == ["{X}"] and name.lower() in NEEDS_A_COST:
            cost = cost_from_mana_value(stream)
            if cost is None:
                return None
    elif stream.peek().text == "X":
        return None
    elif name.lower() in NEEDS_A_COST:
        cost = cost_said_next(stream, name)
        if cost is None:
            return None

    built = build(KeywordInstance(name, amount=amount, cost=cost, text=name))
    if not built or not all(understood(ability) for ability in built):
        stream.reset(look)
        return None
    if (
        len(built) == 1
        and amount == 0
        and cost is None
        and built[0].kind is AbilityKind.STATIC
        and not built[0].effects
        and built[0].quality is None
        and built[0].trigger is None
        and built[0].additional_cost is None
        and built[0].alternative_cost is None
    ):
        # Not for conspire or casualty: shrunk to the bare name, a granted
        # conspire lost the cost it lets the spell's controller pay.
        return (Ability(AbilityKind.STATIC, keyword=name, text=name),)
    return built


def _another_keyword_follows(stream: Stream) -> bool:
    """Step over the separator between two granted abilities, if there is one.

    Only when another ability actually follows. "gain trample *and* get
    +3/+3" ends its keyword list at trample, and swallowing that "and" left
    the pump half of the sentence with no conjunction to recognise itself by.
    The separator may be a comma, a conjunction, or both.
    """
    look = stream.mark()
    stream.skip_punct(",")
    stream.accept("and", "or")
    if stream.mark() != look and _starts_a_keyword(stream):
        return True
    stream.reset(look)
    return False


def _starts_a_keyword(stream: Stream) -> bool:
    """Whether the next token begins another granted ability."""
    from ..rules.cr700_additional_rules.keywords import is_known

    token = stream.peek()
    if token.text == '"':
        return True
    if token.lower in _PARAMETERISED_KEYWORDS:
        return True
    if token.kind is not TokenKind.WORD:
        return False
    pair = f"{token.text} {stream.peek(1).text}".strip()
    return is_known(token.text) or is_known(pair)


#: Keywords whose name is followed by something that belongs to it.
_PARAMETERISED_KEYWORDS = ("protection", "ward", "hexproof", "landwalk")


def _keyword_with_argument(stream: Stream):
    """"protection from black and from green", "ward {2}", "hexproof from blue".

    Returns the abilities the phrase grants; ``None`` when the next words are
    not one of these keywords; and ``()`` when they are but the argument
    cannot be read, which fails the grant.

    CR 702.16g: "protection from black and from green" is two protection
    abilities, one per quality. The quality is the whole point of the keyword.
    Read as a bare "Protection", which is what this used to produce, every
    Sword granted protection from *everything*; and the argument reader ate
    up to fourteen words, so "gains protection from the color of your choice
    until end of turn" lost its duration as well, and Mother of Runes handed
    out permanent protection from everything.
    """
    from ..rules.cr700_additional_rules.cr702_keyword_impl import KeywordInstance, build
    from .compile import understood

    mark = stream.mark()
    word = stream.peek().lower
    if word not in _PARAMETERISED_KEYWORDS:
        return None
    stream.next()

    # "ward {2}". Built by the registry, so a granted ward is the same ability
    # as a printed one - and, while the registry's ward cannot collect its
    # payment, not understood either. It used to be a bare "Ward" that did
    # nothing and counted as read.
    if word == "ward":
        from ..rules.cr100_game_concepts.cr118_costs import Cost

        symbols = _mana_run(stream)
        if not symbols:
            stream.reset(mark)
            return ()
        built = build(
            KeywordInstance("Ward", cost=Cost.mana("".join(symbols)), text="Ward")
        )
        if not all(understood(ability) for ability in built):
            stream.reset(mark)
            return ()
        return built

    if word == "landwalk" or not stream.at("from"):
        stream.reset(mark)
        return None
    qualities = _protection_qualities(stream)
    if qualities is None:
        stream.reset(mark)
        return ()
    name = "Protection" if word == "protection" else "Hexproof from"
    out: list = []
    for quality in qualities:
        out.extend(build(KeywordInstance(name, filter=quality, text=name)))
    return tuple(out)


#: The colour words a protection quality can name (CR 105.1).
_COLOUR_QUALITIES = ("white", "blue", "black", "red", "green")

#: "Protection from everything" (CR 702.16j): a quality every object matches -
#: no constraint and no zone. Not ``None``, which the engine reads as a quality
#: that was never stated and so protects from nothing.
_EVERYTHING = object()


def _protection_qualities(stream: Stream):
    """"from red", "from red and from blue", "from everything", "from Humans".

    One filter per quality (everything is a filter with no constraint), or
    ``None`` overall for a quality that cannot be expressed. The filters carry no zone,
    because a quality is asked of a source wherever it is - a spell on the
    stack, an ability's source, an attacking creature.

    Declined: "the color of your choice" and "the chosen color", which need a
    choice this reader cannot make; qualities that name players ("from your
    opponents"); and any noun phrase narrowing more than type and subtype.
    """
    qualities: list = []
    while True:
        if not stream.accept("from"):
            return None
        quality = _one_quality(stream)
        if quality is None:
            return None
        qualities.append(ObjectFilter(zones=frozenset()) if quality is _EVERYTHING else quality)
        look = stream.mark()
        stream.skip_punct(",")
        stream.accept("and")
        if stream.at("from"):
            continue
        stream.reset(look)
        return qualities


def _one_quality(stream: Stream):
    from ..rules.kernel.enums import Color

    word = stream.peek().lower
    if word == "everything":
        stream.next()
        return _EVERYTHING
    if word in _COLOUR_QUALITIES:
        stream.next()
        return ObjectFilter(colors_any=Color[word.upper()], zones=frozenset())
    if word == "multicolored":
        stream.next()
        return ObjectFilter(must_be_multicolored=True, zones=frozenset())
    if word == "monocolored":
        stream.next()
        return ObjectFilter(must_be_monocolored=True, zones=frozenset())
    if word == "colorless":
        stream.next()
        return ObjectFilter(must_be_colorless=True, zones=frozenset())
    if stream.accept_phrase("each color that's not in your commander's color identity"):
        return ObjectFilter(designated="outside your commander's color identity", zones=frozenset())
    if stream.accept_phrase("ring-bearers"):
        return ObjectFilter(designated="a Ring-bearer", zones=frozenset())
    if stream.accept_phrase("all colors") or stream.accept_phrase("each color"):
        # "Protection from all colors" is protection from each color: a
        # source is stopped by it exactly when it has at least one.
        if stream.at("that's", "that", "not"):
            return None
        return ObjectFilter(must_be_coloured=True, zones=frozenset())
    chosen = _chosen_quality(stream)
    if chosen is not None:
        return chosen

    look = stream.mark()
    spec = parse_object_filter(stream)
    if spec is None:
        stream.reset(look)
        return None
    # "from Goblins" is subtypes_all, "from non-Spirit creatures" a type with
    # subtypes_none: type and subtype words, and nothing that asks more.
    simple = ObjectFilter(
        types_any=spec.types_any,
        types_all=spec.types_all,
        types_none=spec.types_none,
        subtypes_any=spec.subtypes_any,
        subtypes_all=spec.subtypes_all,
        subtypes_none=spec.subtypes_none,
        is_ability=spec.is_ability,
        of_chosen_type=spec.of_chosen_type,
        zones=spec.zones,
    )
    if spec != simple or not (
        spec.types_any or spec.types_all or spec.subtypes_any or spec.subtypes_all
    ):
        stream.reset(look)
        return None
    return replace(spec, zones=frozenset())


def _chosen_quality(stream: Stream) -> ObjectFilter | None:
    """"The chosen color", "the chosen player", "each of your opponents" (CR
    702.16k), "each mana value of the chosen quality": a quality the source
    recorded, asked of it each time (the engine settles a granted one)."""
    from ..rules.kernel.query import Comparison, NumericConstraint

    nowhere = frozenset()
    for said, asked in (
        ("the chosen color", {"of_chosen_color": True}),
        ("the last chosen color", {"of_chosen_color": True}),
        ("the chosen card type", {"of_chosen_type": True}),
        ("the chosen creature type", {"of_chosen_type": True}),
        ("the chosen card name", {"of_chosen_name": True}),
        ("the chosen player", {"controller": ControllerRelation.CHOSEN_PLAYER}),
        ("each of your opponents", {"controller": ControllerRelation.OPPONENT}),
        ("each mana value of the chosen quality", {"mana_value": NumericConstraint(Comparison.CHOSEN_PARITY, Value.of(0))}),
        (
            "each mana value other than the chosen number",
            {"mana_value": NumericConstraint(Comparison.NE, Value(kind=ValueKind.CHOSEN_NUMBER))},
        ),
    ):
        if stream.accept_phrase(said):
            return ObjectFilter(zones=nowhere, **asked)
    return None


def _read_quotation(stream: Stream):
    """Consume a '"..."' run and parse what is inside it as an ability."""
    from .compile import parse_inner_ability

    mark = stream.mark()
    if not stream.accept('"'):
        return None

    words: list[str] = []
    depth = 0
    while not stream.done:
        token = stream.peek()
        if token.text == '"' and depth == 0:
            stream.next()
            break
        stream.next()
        words.append(token.text)
    else:
        stream.reset(mark)
        return None

    said = " ".join(words)
    with standing(False):  # "... you may play that card this turn" in a triggered ability granted
        inner = parse_inner_ability(said)
    if inner is None:
        stream.reset(mark)
        return None
    if inner.text == said:
        inner = replace(inner, text=_as_printed(said))
    return inner


def _as_printed(words: str) -> str:
    """Words joined by spaces as a card prints them; the comma that ends a
    quotation in mid-sentence is the sentence's, not the ability's."""
    import re

    return re.sub(r" (?=[.,:;])", "", words).removesuffix(",").replace("‹ ", "'").replace(" ›", "'")


@clause("grant-ability")
def _grant_keyword(stream: Stream) -> Effect | None:
    """"gains flying", "gains '{T}: Add {G}'", and any mixture of the two.

    One clause rather than one per form, because cards combine them in a
    single list and a reader that handles only keywords stops at the first
    quotation mark.
    """
    targets, targeted = parse_target(stream)
    if targets is None:
        if not stream.accept("this"):
            return None
        stream.accept("creature", "permanent")
        targets, targeted = SELF, False
    stream.accept("also")  # "permanents you control also gain indestructible"
    if not stream.accept("gains", "gain", "has", "have"):
        return None

    granted = _quoted_run(stream)
    if not granted:
        # "gain all creature types" - changeling by another name, and a
        # keyword run cannot express it because there is no keyword.
        if not _all_creature_types(stream):
            return None
        from ..rules.cr600_spells_and_abilities.abilities import Ability, AbilityKind

        granted = (
            Ability(AbilityKind.STATIC, keyword="Changeling", text="changeling"),
        )

    # "gain trample and get +X/+X", "gets +2/+2 and has protection from black"
    # - one sentence granting an ability and changing power in either order.
    # The pump half is read here so the sentence does not have to be split.
    pump = _trailing_pump(stream, targets, targeted)
    duration = _duration(stream)

    grant = Effect(
        EffectKind.GRANT_ABILITY,
        targets=targets,
        granted_abilities=granted,
        duration=duration,
        is_targeted=targeted,
        text="gains " + ", ".join(a.keyword or a.text for a in granted),
    )
    if pump is None:
        return grant
    from dataclasses import replace as _replace

    return Effect(
        EffectKind.SEQUENCE,
        children=(grant, _replace(pump, duration=duration)),
        text="gains abilities and changes power",
    )


def _trailing_pump(stream: Stream, targets, targeted):
    """A trailing "and get +2/+2" on a grant."""
    mark = stream.mark()
    stream.skip_punct(",")
    if not stream.accept("and"):
        stream.reset(mark)
        return None
    if not stream.accept("get", "gets"):
        stream.reset(mark)
        return None

    token = stream.peek()
    if token.kind is not TokenKind.PT:
        stream.reset(mark)
        return None
    stream.next()
    left, _, right = token.text.partition("/")
    power, toughness = _pt_value(left), _pt_value(right)
    # "gains trample and gets +1/+0 for each card you've drawn this turn"
    # (Fists of Flame): the count scales the pump it follows, not the whole
    # grant - read here, or the trailing chain hangs it on the sequence,
    # where nothing repeats it and the pump stays a flat +1.
    from .nouns import parse_for_each

    multiplier = parse_for_each(stream)
    if multiplier is not None:
        power, toughness = _times(power, multiplier), _times(toughness, multiplier)
    return Effect(
        EffectKind.MODIFY_PT,
        targets=targets,
        amount=power,
        amount2=toughness,
        is_targeted=targeted,
        text=f"gets {token.text}",
    )


def _times(amount: Value, multiplier: Value) -> Value:
    """``amount`` "for each" ``multiplier``: 0 stays 0, 1 becomes the count."""
    if amount.is_constant and amount.constant == 0:
        return amount
    if amount.is_constant and amount.constant == 1:
        return multiplier
    return Value(kind=ValueKind.PRODUCT, operands=(amount, multiplier))


# ---------------------------------------------------------------------------
# MTG Arena's "perpetually" (see rules/cr700_additional_rules/digital_mechanics)
# ---------------------------------------------------------------------------


@clause("perpetually")
def _perpetually(stream: Stream) -> Effect | None:
    """"Creature cards in your hand perpetually get +1/+1", "It perpetually
    gains flash", "A random land card in your library perpetually gains ...".

    The subject is read here; what happens to it is read by the ordinary
    continuous-effect clauses, applied to "this" - the same words, minus the
    adverb, are a pump or a grant the grammar already knows. The result is
    accepted only if every part is a layered change aimed at that "this" with
    no duration of its own, which is what a perpetual change can be. Anything
    else - "perpetually ... until end of turn", a change the clauses read
    with a target of their own, a "for each" or "as long as" after it - is
    left unread rather than re-aimed.

    Also reads the two-sentence form "Choose a nonland card in your hand. It
    perpetually gains flash." - the choice is the subject.
    """
    mark = stream.mark()
    subject = _perpetual_subject(stream)
    if subject is None:
        stream.reset(mark)
        return None
    targets, targeted, at_random = subject
    if not stream.accept("perpetually"):
        stream.reset(mark)
        return None

    changes = _perpetual_changes(stream)
    if changes is None:
        stream.reset(mark)
        return None
    # "... and perpetually gains 'This spell costs {1} less to cast.'"
    while True:
        look = stream.mark()
        stream.skip_punct(",")
        if not stream.accept_phrase("and perpetually"):
            stream.reset(look)
            break
        more = _perpetual_changes(stream)
        if more is None:
            stream.reset(mark)
            return None
        changes += more

    # A trailing modifier would be applied to the wrapper rather than to the
    # change: "for each" would scale nothing, and "as long as"/"during" would
    # turn a continuous condition into a one-off check.
    look = stream.mark()
    stream.skip_punct(",")
    if stream.at("for", "as", "during", "until", "this"):
        if (
            stream.at_phrase("for each")
            or stream.at_phrase("as long as")
            or stream.at("during", "until")
            or stream.at_phrase("this turn")
        ):
            stream.reset(mark)
            return None
    stream.reset(look)

    return Effect(
        EffectKind.PERPETUALLY,
        targets=targets,
        is_targeted=targeted,
        keywords=("at random",) if at_random else (),
        children=tuple(changes),
        text="perpetually",
    )


#: "The duplicate", "those duplicates": what a conjure just made.
_DUPLICATE_PHRASES = (
    "the duplicates", "the duplicate", "that duplicate", "those duplicates",
)


def _perpetual_subject(stream: Stream):
    """(filter, targeted, at random) for the thing a perpetual change is on."""
    mark = stream.mark()
    for phrase in _DUPLICATE_PHRASES:
        if stream.accept_phrase(phrase):
            return ObjectFilter(remembered=True), False, False

    # "Choose a creature card in your hand. It perpetually gets +1/+1."
    if stream.accept("choose"):
        start = stream.mark()
        if not stream.accept("a", "an"):
            stream.reset(mark)
            return None
        spec = parse_object_filter(stream)
        if spec is None or not _cards_elsewhere(stream, start, spec):
            stream.reset(mark)
            return None
        stream.skip_punct(".")
        if not (
            stream.accept("it")
            or stream.accept_phrase("that card")
            or stream.accept_phrase("that creature card")
        ):
            stream.reset(mark)
            return None
        spec = _owned_zone(stream, start, spec)
        if spec is None:
            stream.reset(mark)
            return None
        return replace(spec, count=Value.of(1), up_to=False), False, False

    # "a random nonland card in your hand"
    if stream.accept("a", "an") and stream.accept("random"):
        start = stream.mark()
        spec = parse_object_filter(stream)
        if spec is None or spec.count is not None or spec.remembered:
            stream.reset(mark)
            return None
        spec = _owned_zone(stream, start, spec)
        if spec is None:
            stream.reset(mark)
            return None
        return replace(spec, count=Value.of(1), up_to=False), False, True
    stream.reset(mark)

    start = stream.mark()
    targets, targeted = parse_target(stream)
    if targets is None or targets.includes_players:
        stream.reset(mark)
        return None
    targets = _owned_zone(stream, start, targets)
    if targets is None:
        stream.reset(mark)
        return None
    return targets, targeted, False


def _cards_elsewhere(stream: Stream, start: int, spec: ObjectFilter) -> bool:
    """A chosen card must be named as a card in a zone - "a creature card in
    your hand" - since "choose a creature" alone would be a permanent."""
    return bool(spec.zones) and Zone.BATTLEFIELD not in spec.zones


def _owned_zone(stream: Stream, start: int, spec: ObjectFilter):
    """Hold "in your hand/graveyard/library" to *your* zone, or decline.

    The noun reader reads "cards in your graveyard" as cards in any graveyard
    - the "your" is dropped (reported; it is not this construct's to fix) -
    and a perpetual change on every player's cards is not the card. So the
    words consumed are checked here: "in your <zone>" pins the owner, and any
    other player's zone ("in that player's hand") is declined outright, as is
    a "permanent card" off the battlefield, which the noun reader reads as a
    card of any type at all.
    """
    from ..rules.kernel.query import ControllerRelation

    words = [token.lower for token in stream.tokens[start : stream.mark()]]
    offboard = spec.zones and Zone.BATTLEFIELD not in spec.zones
    if offboard and any(w in ("permanent", "permanents") for w in words):
        return None
    for index, word in enumerate(words):
        if word != "in" or index + 1 >= len(words):
            continue
        owner_word = words[index + 1]
        if owner_word == "your":
            if spec.owner is ControllerRelation.ANY:
                spec = replace(spec, owner=ControllerRelation.YOU)
        elif owner_word in ("the",):
            continue
        else:
            return None
    return spec


def _perpetual_changes(stream: Stream) -> list[Effect] | None:
    """The change after "perpetually", read as if it were said of "this".

    Returns the layered changes, re-aimed at the object they will be bound to
    (``targets`` None), or ``None`` if what follows is not purely that.
    """
    from ..rules.cr700_additional_rules.digital_mechanics import PERPETUAL_KINDS
    from .tokens import Token

    start = stream.mark()
    this = Token(TokenKind.WORD, "this")
    sub = Stream([this, *stream.tokens[start:]])
    inner = parse_effect(sub)
    if inner is None or sub.mark() <= 1:
        return None

    out: list[Effect] = []
    for node in inner.walk():
        if node.kind is EffectKind.SEQUENCE:
            if node.duration or not node.condition.is_always:
                return None
            continue
        if node.kind not in PERPETUAL_KINDS:
            return None
        if node.duration or node.is_targeted or not node.condition.is_always:
            return None
        if node.text.startswith(CDA_MARK):
            return None
        if node.targets is not None and replace(
            node.targets, zones=ObjectFilter().zones
        ) != SELF:
            return None
        if node.kind is EffectKind.GRANT_ABILITY and any(
            ability.keyword == "Ward" for ability in node.granted_abilities
        ):
            # "gains ward {1}" is read without its cost; granting a Ward that
            # asks for nothing is not the card.
            return None
        out.append(replace(node, targets=None))
    if not out:
        return None
    stream.reset(start + sub.mark() - 1)
    return out


@clause("create-token")
def _create_token(stream: Stream) -> Effect | None:
    """"Create a 1/1 white Soldier creature token."

    The maker is usually you but need not be: "Destroy target permanent. Its
    controller creates a 3/3 green Beast" hands the token to the victim, and
    reading that as your own token turns a drawback into an upside.
    """
    mark = stream.mark()
    maker, _ = parse_player_filter(stream)
    if not stream.accept("create", "creates"):
        stream.reset(mark)
        return None
    named = _legendary_token_by_name(stream, maker)
    if named is not None:
        return named
    if stream.accept_phrase("a number of"):
        # "... Goblin creature tokens equal to its power": the number comes last.
        made = _token_effect(stream, maker, Value.of(1))
        amount = _number_said(stream, A_NUMBER)
        if made is None or amount is None or made.kind is not EffectKind.CREATE_TOKEN:
            return None
        return replace(made, amount=amount)
    amount = parse_value(stream) or Value.of(1)
    made = _token_effect(stream, maker, amount)
    if made is None or made.kind is not EffectKind.CREATE_TOKEN:
        return made
    more = []
    while (another := _another_kind_of_token(stream, maker)) is not None:
        more.append(another)
    return Effect(EffectKind.SEQUENCE, children=(made, *more), text="create tokens") if more else made


def _another_kind_of_token(stream: Stream, maker) -> Effect | None:
    """"create a 3/3 Golem token with flying*, a 3/3 Golem token with
    vigilance, and* a 3/3 Golem token with trample" (Triplicate Titan): made
    with the ones before it, at once."""
    mark = stream.mark()
    # "with deathtouch *and* a 3/3 ...": the reader of its keywords took the "and".
    comma = stream.accept(",") or (0 < mark <= len(stream.tokens) and stream.tokens[mark - 1].lower in ("and", ","))
    if stream.accept("and") or comma:
        amount = parse_value(stream)
        made = _token_effect(stream, maker, amount) if amount is not None else None
        if made is not None and made.kind is EffectKind.CREATE_TOKEN:
            return replace(made, keywords=(*made.keywords, "at once"))
    stream.reset(mark)
    return None


def _legendary_token_by_name(stream: Stream, maker) -> Effect | None:
    """"create *Boo, a legendary* 1/1 red Hamster creature token with trample
    and haste": the name comes first (CR 111.4, 205.4d). In the token's own
    quoted abilities the name is the token (CR 201.5): "Jumblebones can't
    block" is "this token can't block"."""
    from .tokens import Token

    start = stream.mark()
    ahead = stream.tokens[start:]
    end = next((i for i, t in enumerate(ahead) if t.text in (".", '"') or t.kind is TokenKind.PT), len(ahead))
    at = next(
        (i for i in range(1, end - 2) if ahead[i].text == "," and ahead[i + 1].lower == "a"
         and "legendary" in (ahead[i + 2].lower, ahead[i + 3].lower if ahead[i + 2].lower == "tapped" else "")),
        None,
    )
    if at is None or not ahead[0].text[:1].isupper():
        return None
    words = [t.text for t in ahead[:at]]
    if "this" in words:  # part of the name was taken for the card's own
        return None
    # The rest, with the name said as "this token", and where each word came from.
    said: list = []
    origin: list[int] = []
    i = at + 2
    while i < len(ahead):
        run = [t.text for t in ahead[i : i + len(words)]]
        possessive = run[:-1] == words[:-1] and run[-1:] == [words[-1] + "'s"]
        if run == words or possessive:
            for text in ("this", "token's" if possessive else "token"):
                said.append(Token(TokenKind.WORD, text))
                origin.append(i)
            i += len(words)
        else:
            said.append(ahead[i])
            origin.append(i)
            i += 1
    origin.append(len(ahead))
    # "a legendary 1/1 red Hamster": the power and toughness first, as the
    # token reader has them.
    size = next((i for i, t in enumerate(said[:3]) if t.kind is TokenKind.PT), 0)
    said[: size + 1] = [said[size], *said[:size]]
    rest = Stream(said)
    made = _token_effect(rest, maker, Value.of(1))
    if made is None or made.token is None or made.token.name:
        return None
    stream.reset(start + origin[rest.mark()])
    return replace(made, token=replace(made.token, name=" ".join(words).replace(" ,", ",")))


#: ``keywords`` of a CREATE_TOKEN whose token enters attached to ``targets`` (CR 303.4i).
ATTACHED_TO = "attached to"


def _role(stream: Stream, maker, amount: Value) -> Effect | None:
    """"create a Wicked Role token attached to target creature you control"
    (CR 111.10j-r, 303.7): an Aura token on the creature named, and none
    where it can't be (CR 303.4i)."""
    from ..rules.cr100_game_concepts.cr111_predefined import ROLES, role_abilities

    mark = stream.mark()
    name = next((role for role in ROLES if stream.accept_phrase(f"{role} Role token attached to")), None)
    if name is None:
        return None
    host, targeted = parse_target(stream)
    if host is None and stream.accept("it"):
        host = ObjectFilter(remembered=True)
    if host is None or host.includes_players or not (targeted or host.remembered or host.source_only):
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.CREATE_TOKEN,
        token=TokenSpec(name=name, types=CardType.ENCHANTMENT, subtypes=("Aura", "Role"), abilities=role_abilities(name)),
        targets=host, is_targeted=targeted, players=maker or YOU, amount=amount, keywords=(ATTACHED_TO,),
        text=f"create a {name} Role token attached to it",
    )


def _walker(stream: Stream, maker, amount: Value) -> Effect | None:
    """"create three Walker tokens": "a 2/2 black Zombie creature token named
    Walker" (CR 111.10d). Walker is a name, not a subtype, so no noun."""
    mark = stream.mark()
    tapped = bool(stream.accept("tapped"))
    if stream.accept("Walker") and stream.accept("token", "tokens"):
        two = Value.of(2)
        spec = TokenSpec(
            name="Walker", types=CardType.CREATURE, subtypes=("Zombie",), colors=Color.BLACK,
            power=two, toughness=two, enters_tapped=tapped,
        )
        return Effect(EffectKind.CREATE_TOKEN, token=spec, players=maker or YOU, amount=amount, text="create token")
    stream.reset(mark)
    return None


def _token_effect(stream: Stream, maker, amount: Value) -> Effect | None:
    """The token part of a create: "1/1 white Soldier creature token with
    flying", read after the count."""
    walker = _walker(stream, maker, amount) or _role(stream, maker, amount)
    if walker is not None:
        return walker

    # "create two tapped 2/2 black Zombie creature tokens"
    tapped = stream.peek(1).kind is TokenKind.PT and bool(stream.accept("tapped"))
    # "create a tapped and attacking 1/1 red Devil creature token"
    attacking = stream.peek(3).kind is TokenKind.PT and stream.accept_phrase("tapped and attacking")
    token = stream.peek()
    power = toughness = None
    if token.kind is TokenKind.PT:
        stream.next()
        left, _, right = token.text.partition("/")
        power, toughness = _pt_value(left), _pt_value(right)

    spec = parse_object_filter(stream)
    if spec is None:
        return None
    if tapped:
        spec = replace(spec, tapped=True)
    if attacking:
        spec = replace(spec, tapped=True, attacking=True)
    if not stream.accept("token", "tokens") and not spec.is_token:
        # "create a Treasure token" puts the word before the noun sometimes;
        # if it is absent this was not a token clause at all. The noun reader
        # may also have taken the word itself - "1/1 white Soldier creature
        # token" ends in a qualifier it now recognises - in which case the
        # filter says so and there is nothing left here to accept.
        return None

    # "that are tapped *and attacking*": the noun reader stops at "and". Whom
    # it attacks is its controller's choice (CR 508.4) unless the sentence
    # says, which isn't read here.
    if spec.tapped and stream.accept_phrase("and attacking"):
        spec = replace(spec, attacking=True)
    attacking_player, or_walker = None, False
    if spec.attacking and spec.tapped and stream.at("that"):
        # "... that's tapped and attacking *that player*" (Seraphic Greatsword,
        # Stampede Surfer's "that opponent"): the player named before, bound
        # like any "that player" (CR 508.4), or a planeswalker of theirs.
        look = stream.mark()
        stream.next()
        if stream.accept("player", "opponent"):
            attacking_player = PlayerFilter(PlayerScope.REFERRED_PLAYER)
            or_walker = bool(stream.accept_phrase("or a planeswalker they control"))
        if attacking_player is None or stream.at("or"):
            stream.reset(look)
            attacking_player = None
    if spec.attacking and attacking_player is None and stream.at("that", "a", "the", "you", "target"):
        return None
    if power is None and stream.at_phrase("with base power and toughness"):
        # "create a green Fungus Dinosaur creature token *with base power and toughness each equal to* ..."
        from .base_size import size_after_has

        stream.next()
        power, toughness = size_after_has(stream) or (None, None)
        if power is None:
            return None
    keywords, abilities = _token_abilities(stream)
    # "... token with flying" is read by the *noun* reader, which takes
    # "with flying" as a constraint and puts it in ``has_keyword``. Nothing
    # then carried it to the token, so every token printed with an ability -
    # every Spirit with flying, every Angel, every deathtouch Snake - was
    # created vanilla, and the sentence parsed perfectly while doing it.
    keywords = tuple(dict.fromkeys(keywords + tuple(spec.has_keyword)))
    # "a token that's a copy of target creature you control, *except the
    # token has flying and it isn't legendary*". The becomes-a-copy clause
    # read this tail and the token-copy clause did not, so the two halves of
    # one construct disagreed.
    _copy_exceptions(stream)

    if not spec.subtypes_all and len(spec.subtypes_any) >= 2 and power is None:
        # "create a Food token or a Treasure token" (Tireless Provisioner):
        # the noun list joins the two, and a token can't be both - it is a
        # choice of one, each made as its own token.
        options = []
        for name in spec.subtypes_any:
            one = replace(spec, subtypes_all=(name,), subtypes_any=())
            types = _token_types(one)
            if types is None or types & CardType.CREATURE:
                return None
            options.append(_token(one, types, None, None, keywords, abilities, maker, amount))
        return Effect(
            EffectKind.CHOOSE_MODE,
            children=tuple(options),
            players=maker or YOU,
            text="create one of these tokens",
        )
    types = _token_types(spec)
    if types is None:
        return None
    made = _token(spec, types, power, toughness, keywords, abilities, maker, amount)
    if made is not None and attacking_player is not None:
        made = replace(
            made, token=replace(made.token, attacking_player=attacking_player, or_their_planeswalker=or_walker)
        )
    return made


def _token(spec, types, power, toughness, keywords, abilities, maker, amount) -> Effect | None:
    """The CREATE_TOKEN effect for one token description."""
    if types & CardType.CREATURE and power is None:
        # A creature token whose power and toughness the sentence never gave.
        # Defaulted to 0/0 it is created and then dies to state-based actions
        # before anything can use it, which is a card that does nothing
        # wearing the costume of one that does.
        return None

    # "a 1/1 *red and white Soldier* creature token": after two colours the
    # noun reader keeps the first type as one of several that would do, which
    # for a thing being made is simply its type.
    if len(spec.subtypes_any) > 1 or len(spec.named) > 1:
        return None
    subtypes = spec.subtypes_any + spec.subtypes_all

    return Effect(
        EffectKind.CREATE_TOKEN,
        token=TokenSpec(
            # "create two tapped Treasure tokens": the noun reader takes
            # "tapped" as a constraint on the filter, and nothing carried it
            # to the token, so it entered untapped.
            enters_tapped=spec.tapped is True,
            # CR 508.4: "... that's tapped and attacking", "that's attacking".
            enters_attacking=spec.attacking is True,
            # CR 111.4: the name it's given ("named Cadet"), else none here:
            # its subtypes and the word "Token".
            name=spec.named[0] if spec.named else "",
            types=types,
            supertypes=spec.supertypes_all,
            subtypes=subtypes,
            colors=spec.colors_any,
            power=power or Value.of(0),
            toughness=toughness or Value.of(0),
            keywords=keywords,
            abilities=abilities,
        ),
        players=maker or YOU,
        amount=amount,
        text="create token",
    )


def _token_types(spec: ObjectFilter) -> CardType | None:
    """The card types of a token whose sentence may not have named any.

    "Create a Treasure token" says no card type at all, and defaulting to
    creature made a **0/0 creature** named Treasure that died to state-based
    actions the instant it arrived - for one of the most-played effects in the
    format. The subtype registry already knows what a Treasure is, so it is
    asked rather than guessed at.

    ``None`` means the sentence did not say and nothing can tell, which fails
    the ability. A token of the wrong card type is not a near miss: it is a
    permanent that dies immediately, or one that never dies at all.
    """
    from ..rules.cr200_parts_of_a_card.cr205_typeline import active_registry

    if spec.types_all:
        return spec.types_all
    if len(spec.subtypes_all) != 1:
        return None
    types = active_registry().types_for(spec.subtypes_all[0])
    # More than one card type means the word alone does not decide - a bare
    # subtype that is both a creature type and an artifact type could be
    # either, and the sentence has to say.
    if types is CardType.NONE or types.bit_count() != 1:
        return None
    return types


def _token_abilities(stream: Stream) -> tuple[tuple[str, ...], tuple]:
    """"... token with flying" and "... token with 'Whenever this attacks...'".

    Returns the keyword names and the written-out abilities separately: the
    token spec keeps keywords as names so the keyword registry expands them,
    and anything quoted is already a built ability.
    """
    mark = stream.mark()
    if not stream.accept("with"):
        return (), ()

    granted = _quoted_run(stream)
    if not granted:
        stream.reset(mark)
        return (), ()

    # One keyword can expand to several abilities (CR 702.16g: protection
    # from two colours is two abilities), and the token spec keeps names: but
    # only for a keyword that is its bare name ("flying"). A name is all the
    # token gets of it, so "crew 1", "ward {2}", "toxic 1" or "protection from
    # red" kept as one became a crew, ward or protection that asks or names
    # nothing; those keep the ability the keyword registry built.
    from ..rules.cr600_spells_and_abilities.abilities import Ability, AbilityKind

    def bare(a) -> bool:
        return bool(a.keyword) and a == Ability(AbilityKind.STATIC, keyword=a.keyword, text=a.keyword)

    keywords = tuple(dict.fromkeys(a.keyword for a in granted if bare(a)))
    written = tuple(a for a in granted if not bare(a))
    return keywords, written


# ---------------------------------------------------------------------------
# Mana
# ---------------------------------------------------------------------------


@clause("add-mana")
def _add_mana(stream: Stream) -> Effect | None:
    """"Add {G}.", "Add {C}{C}.", "Add {R} or {G}.", "its controller adds {G}."."""
    mark = stream.mark()
    # "*Its controller* adds an additional {G}" - the mana need not be yours.
    # Reading it as your own turns a symmetrical land enchantment into a
    # one-sided one.
    maker, _ = parse_player_filter(stream)
    if not stream.accept("add", "adds"):
        stream.reset(mark)
        return None

    # "Add six {G}" and "Add an additional {B}" - a count or an adjective in
    # front of the symbols. The count multiplies them; "additional" is a
    # description of when it happens and changes nothing here.
    repeat = 1
    look = stream.mark()
    count = stream.accept_number()
    if count is not None and stream.peek().kind is TokenKind.SYMBOL:
        repeat = max(1, count)
    else:
        stream.reset(look)
    # "an additional {B}" - "an" tokenizes as the number one, so the count
    # probe above consumes it and then rewinds; the article has to be taken
    # again here before the adjective.
    stream.accept("a", "an", "one")
    stream.accept("additional")
    # "an additional *one* mana of the chosen color" (Utopia Sprawl): the
    # count again after the adjective. Missed, the chosen-colour reader
    # failed on "one" and the any-colour reader took the phrase as any
    # colour (F70's sibling, F71).
    stream.accept("one")

    if stream.at_phrase("that much"):
        # "Add that much {R}." (Neheb, Dreadhorde Champion): the symbol, as
        # many times as the number the event or the instruction before gave.
        much = parse_value(stream)
        symbols = _mana_run(stream)
        produced = _mana_effect(symbols) if much is not None and len(symbols) == 1 else None
        if produced is None:
            return None
        return replace(produced, players=maker or produced.players, amount=much, amount2=much)

    look = stream.mark()
    several = stream.accept_number()
    if several is not None and several > 1 and stream.at("mana"):
        repeat = several  # "four mana of the chosen color" (Throne of Eldraine)
    else:
        stream.reset(look)

    # "one mana of the chosen color", "four mana of the chosen color" - the
    # colour was picked as the permanent entered and is recorded on it, so
    # there is no symbol here to read.
    chosen = _chosen_colour_mana(stream)
    if chosen is None:
        stream.reset(look)
    else:
        produced = _replace_amount(chosen, repeat)
        if maker is not None:
            from dataclasses import replace as _replace2

            produced = _replace2(produced, players=maker)
        return produced

    symbols = _mana_run(stream)
    if not symbols:
        return None
    symbols = symbols * repeat

    alternatives = [symbols]
    chosen_alternative = None
    while True:
        look = stream.mark()
        # "Add {W}, {U}, or {B}" spells the "or" once, before the last item -
        # exactly like a list of card types, and it was failing for exactly
        # the same reason: a conjunction was required at every step.
        comma = stream.peek().text == ","
        if comma:
            stream.skip_punct(",")
        joined = stream.accept("or")
        if not comma and not joined:
            stream.reset(look)
            break
        # CR 106.1b: "Add {R} or {G}" is one mana, chosen on resolution - not
        # two. A parser that produced both effects would hand out double mana
        # from every dual land in the pool.
        more = _mana_run(stream)
        if not more:
            # "Add {U} or one mana of the chosen color" - the second half of
            # the choice names a recorded colour instead of a symbol.
            stream.accept("a", "an", "one")
            chosen = _chosen_colour_mana(stream)
            if chosen is not None:
                chosen_alternative = chosen
                break
            stream.reset(look)
            break
        alternatives.append(more)

    modes = [_mana_effect(group) for group in alternatives]
    if chosen_alternative is not None:
        modes.append(chosen_alternative)
    if any(mode is None for mode in modes):
        return None
    if len(modes) == 1:
        # The "for each" tail is deliberately *not* read here. Mana comes from
        # a symbol list, so scaling the amount would be ignored; the trailing
        # modifier puts the repeat count in amount2, which is what ADD_MANA
        # actually honours.
        single = modes[0]
        if maker is not None:
            from dataclasses import replace as _replace

            return _replace(single, players=maker)
        return single
    return Effect(
        EffectKind.CHOOSE_MODE,
        children=tuple(modes),
        players=YOU,
        text="add one of several",
    )


#: Every way oracle text says "and you pick the colour". They differ in which
#: colours are on the menu - the engine settles that at resolution from the
#: board - so as far as the grammar is concerned they are one construct.
#: Written once, because writing them one per card is how "of any color" and
#: "of any one color" ended up in separate branches that could drift.
#: Kept for the fixed phrases that carry no relative clause. The open-ended
#: "... that <something> could produce" forms are read by rule instead, in
#: ``_could_produce_tail`` - writing them out card by card was always going
#: to be one short, and Exotic Orchard and Fellwar Stone were the two it was
#: short by.
_COLOUR_SOURCES = (
    "of any color",
    "of any colour",
    "of any one color",
    "of any type that a land you control could produce",
    "of any color that a land you control could produce",
    "of any of the exiled card's colors",
    "of any of the exiled cards' colors",
    "of any of this creature's colors",
    "of the chosen color",
    "of that color",
    "of any color among permanents you control",
)

#: Tails that narrow which colour is chosen without changing how much mana
#: appears. Consumed for the same reason - the choice is the engine's.
_COLOUR_TAILS = (
    "in your commander's color identity",
    "in your commanders' color identity",
    "among colors of permanents you control",
    "that a land you control could produce",
)

def _any_colour():
    """WUBRG. A function rather than a constant because ``Color`` is imported
    inside the mana clauses, not at module scope."""
    from ..rules.kernel.enums import Color

    return Color.WHITE | Color.BLUE | Color.BLACK | Color.RED | Color.GREEN


def _amount_of_mana(stream: Stream) -> Effect | None:
    """"an amount of mana of that color equal to <value>" (Nykthos and family).

    The whole effect, because the quantity and the colour arrive in the
    opposite order from every other mana ability and separating them buys
    nothing.
    """
    from ..rules.kernel.query import YOU

    mark = stream.mark()
    if not stream.accept_phrase("an amount of"):
        stream.reset(mark)
        return None
    # "an amount of *{C}* equal to that spell's mana value" - the symbol
    # names the mana directly instead of describing its colour. Same effect,
    # and only the described form was read.
    symbols = _mana_run(stream)
    if symbols:
        if not stream.accept_phrase("equal to"):
            stream.reset(mark)
            return None
        amount = parse_value(stream)
        if amount is None:
            stream.reset(mark)
            return None
        produced = _mana_effect(symbols)
        if produced is None:
            stream.reset(mark)
            return None
        from dataclasses import replace as _replace

        return _replace(produced, amount=amount, amount2=amount)

    if not stream.accept("mana"):
        stream.reset(mark)
        return None

    # "of that color", "of the chosen color": the one colour the source
    # chose, not a menu - Nykthos makes mana of the colour it chose.
    chosen = (
        stream.accept_phrase("of that color")
        or stream.accept_phrase("of that colour")
        or stream.accept_phrase("of the chosen color")
        or stream.accept_phrase("of the chosen colour")
    )
    colours = None if chosen else _mana_colour_source(stream)
    if colours is None and not chosen:
        stream.reset(mark)
        return None
    if not stream.accept_phrase("equal to"):
        stream.reset(mark)
        return None

    amount = parse_value(stream)
    if amount is None:
        stream.reset(mark)
        return None

    if chosen:
        return Effect(
            EffectKind.ADD_MANA,
            players=YOU,
            amount=amount,
            colors_chosen=True,
            text="add an amount of mana of the chosen colour",
        )
    return Effect(
        EffectKind.ADD_MANA,
        players=YOU,
        amount=amount,
        colors=colours,
        text="add an amount of mana",
    )


def _chosen_colour_mana(stream: Stream):
    """"mana of the chosen color" - the colour this permanent recorded - and
    "mana of any type that land produced", the types the tapping that
    triggered the ability produced (CR 106.12a, 106.1b)."""
    mark = stream.mark()
    stream.accept("mana")
    if stream.accept_phrase("of any type that land produced") or stream.accept_phrase("of any type that permanent produced"):
        # Not "any color": colorless is a type too, and a Forest's tapping
        # offers green alone. Read off the triggering event at resolution.
        return Effect(
            EffectKind.ADD_MANA,
            players=YOU,
            amount=Value.of(1),
            colors_from_trigger=True,
            text="add mana of a type that land produced",
        )
    if not (
        stream.accept_phrase("of the chosen color")
        or stream.accept_phrase("of the chosen colour")
        or stream.accept_phrase("of that color")
    ):
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.ADD_MANA,
        players=YOU,
        amount=Value.of(1),
        colors_chosen=True,
        text="add mana of the chosen colour",
    )


def _replace_amount(effect: Effect, repeat: int) -> Effect:
    from dataclasses import replace as _replace

    return effect if repeat == 1 else _replace(effect, amount=Value.of(repeat))


#: ADD_MANA keywords: each mana's color is chosen on its own, and no two alike.
ANY_COMBINATION = "any combination"
DIFFERENT_COLOURS = "different colors"


def _each_its_own_colour(stream: Stream) -> tuple[object, str] | None:
    """"... in any combination of colors", "... in any combination of {U},
    {B}, and/or {R}" and "... of different colors" (CR 106.1b, 608.2d): the
    color is chosen for each of the mana, not once for them all."""
    from ..rules.kernel.enums import Color

    mark = stream.mark()
    if stream.accept_phrase("of different colors"):
        return _any_colour(), DIFFERENT_COLOURS
    if not stream.accept_phrase("in any combination of"):
        return None
    if stream.accept("colors"):
        return _any_colour(), ANY_COMBINATION
    colours = Color.NONE
    while True:
        run = _mana_run(stream)
        made = _mana_effect(run) if len(run) == 1 else None
        if made is None or not made.colors:
            stream.reset(mark)
            return None
        colours |= made.colors
        look = stream.mark()
        stream.skip_punct(",")
        stream.accept_phrase("and / or") or stream.accept_phrase("and or") or stream.accept("or", "and")
        if stream.mark() == look or stream.peek().kind is not TokenKind.SYMBOL:
            stream.reset(look)
            return colours, ANY_COMBINATION


def _mana_colour_source(stream: Stream):
    """Which colours a mana ability may produce, or ``None`` if this is not
    one of the "you choose" forms."""
    from .nouns import colour_among_tail, could_produce_tail

    for phrase in sorted(_COLOUR_SOURCES, key=lambda p: -len(p.split())):
        if stream.accept_phrase(phrase):
            tail_start = stream.mark()
            tail_used = None
            for tail in _COLOUR_TAILS:
                if stream.accept_phrase(tail):
                    tail_used = tail
                    break
            # "of any color *that a land an opponent controls could produce*"
            # and every other source a card can name. The mana stays any
            # colour (the engine can't compute the limit yet), and the limit
            # is recorded as a mana-colour-limit dummy so the overstatement
            # is tracked (``_note_mana_limit``).
            produce_start = stream.mark()
            if _back_reference_source(stream):
                return None
            produced = could_produce_tail(stream)
            among_start = stream.mark()
            among = colour_among_tail(stream)
            _note_mana_limit(stream, phrase, tail_used, tail_start, produced, produce_start, among, among_start)
            return _any_colour()

    mark = stream.mark()
    if stream.accept_phrase("of any color") or stream.accept_phrase("of any type"):
        typed = stream.tokens[mark + 2].lower == "type" if mark + 2 < len(stream.tokens) else False
        produce_start = stream.mark()
        if _back_reference_source(stream):
            stream.reset(mark)
            return None
        produced = could_produce_tail(stream)
        among_start = stream.mark()
        among = (not produced) and colour_among_tail(stream)
        if produced or among:
            _note_mana_limit(
                stream, "of any type" if typed else "of any color", None, produce_start,
                produced, produce_start, among, among_start,
            )
            return _any_colour()
        stream.reset(mark)
    return None


def _back_reference_source(stream: Stream) -> bool:
    """"any type *that land* could produce" (Benthic Explorers): "that land"
    is the land the cost untapped, not every land. Read as a filter it
    limited by all lands, so the card offered every colour (F70). Nothing
    binds it yet, so the ability is left unread."""
    tokens = stream.tokens
    i = stream.mark()
    return (
        i + 2 < len(tokens)
        and tokens[i].lower in ("that", "which")
        and tokens[i + 1].lower not in ("a", "an", "one", "any", "your", "each")
        and any(t.lower == "could" for t in tokens[i + 1 : i + 6])
    )


#: The fixed colour phrases that are limits, not free choices, and which
#: kind of limit each is.
_LIMITING_PHRASES = {
    "of any type that a land you control could produce": "could-produce-type",
    "of any color that a land you control could produce": "could-produce",
    "of any of the exiled card's colors": "exiled-card",
    "of any of the exiled cards' colors": "exiled-card",
    "of any of this creature's colors": "own-colours",
    "of any color among permanents you control": "colours-among",
}


def _note_mana_limit(stream, phrase, tail, tail_start, produced, produce_start, among, among_start) -> None:
    """Record the limit a colour phrase put on a mana ability, if any."""
    from .nouns import parse_object_filter as _filter
    from .tokens import Stream as _Stream

    def source(start: int, words: tuple[str, ...]) -> ObjectFilter | None:
        tokens = [t for t in stream.tokens[start:stream.mark()] if t.lower not in words]
        return _filter(_Stream(tokens)) if tokens else None

    kind = spec = None
    if produced:
        kind = "could-produce-type" if phrase == "of any type" else "could-produce"
        spec = source(produce_start, ("that", "which", "could", "produce", "add"))
    elif among:
        kind, spec = "colours-among", source(among_start, ("among",))
    elif phrase in _LIMITING_PHRASES:
        kind = _LIMITING_PHRASES[phrase]
        if kind == "own-colours":
            kind, spec = "colours-among", SELF
        elif kind.startswith("could-produce"):
            spec = ObjectFilter(types_all=CardType.LAND, controller=ControllerRelation.YOU)
        elif kind == "colours-among":
            spec = ObjectFilter(controller=ControllerRelation.YOU)
    elif tail in ("that a land you control could produce",):
        kind, spec = "could-produce", ObjectFilter(types_all=CardType.LAND, controller=ControllerRelation.YOU)
    elif tail == "among colors of permanents you control":
        kind, spec = "colours-among", ObjectFilter(controller=ControllerRelation.YOU)
    if kind is not None:
        words = " ".join(t.text for t in stream.tokens[tail_start - len(phrase.split()):stream.mark()])
        stream.mana_limit = (stream.mark(), kind, spec, words)


def _mana_limit_dummy(stream) -> Effect | None:
    """The mana-colour-limit dummy for a limit recorded during the last
    effect, then cleared."""
    noted, stream.mana_limit = stream.mana_limit, None
    if noted is None or noted[0] > stream.mark():
        return None
    _end, kind, spec, words = noted
    return Effect(
        EffectKind.DUMMY,
        rule="mana-colour-limit",
        targets=spec,
        keywords=(kind,),
        text=words,
    )


def _mana_run(stream: Stream) -> list[str]:
    symbols: list[str] = []
    while stream.peek().kind is TokenKind.SYMBOL:
        symbols.append(stream.next().text)
    return symbols


def _mana_effect(symbols: list[str]) -> Effect | None:
    from ..rules.cr100_game_concepts.cr106_mana import ManaCost, UnknownManaSymbol
    from ..rules.kernel.enums import Color

    try:
        cost = ManaCost.parse("".join(symbols))
    except UnknownManaSymbol:
        return None

    colors = 0
    for symbol in cost.symbols:
        colors |= int(symbol.colors)

    return Effect(
        EffectKind.ADD_MANA,
        players=YOU,
        amount=Value.of(cost.mana_value or len(symbols)),
        colors=Color(colors),
        mana_produced=tuple(symbols),
        text="add " + "".join(symbols),
    )


# ---------------------------------------------------------------------------
# Duration
# ---------------------------------------------------------------------------


def _scaled(stream: Stream, amount: Value) -> Value:
    """"... for each artifact you control" - a multiplier on what came before.

    Oracle text puts the count *after* the thing it scales: "draw a card for
    each creature you control", "deals 1 damage to each opponent for each
    Mountain". Dropping the suffix would leave the effect at its base value,
    which is a quiet, plausible wrong answer - the worst kind.
    """
    mark = stream.mark()

    # "Draw cards equal to the greatest power among creatures you control" -
    # oracle text puts the amount *after* the noun as often as before it, and
    # the clauses all read their amount before. Reading the tail here means
    # every clause that already scales gets the other word order for free.
    if stream.accept_phrase("equal to"):
        value = parse_value(stream)
        if value is None:
            stream.reset(mark)
            return amount
        return _scaled(stream, value)

    from .nouns import parse_for_each

    # One reader for "for each", shared with the trailing-modifier chain.
    # Two readers is how one of them learned about counters and the other did
    # not, and the counted clauses each call whichever they happen to reach.
    multiplier = parse_for_each(stream)
    if multiplier is not None:
        if amount.is_constant and amount.constant in (0, 1):
            return multiplier
        return Value(kind=ValueKind.PRODUCT, operands=(amount, multiplier))

    if not stream.accept_phrase("for each"):
        return amount

    players, _ = parse_player_filter(stream)
    if players is None:
        stream.reset(mark)
        return amount
    count = Value(kind=ValueKind.COUNT, players=players)

    if amount.is_constant and amount.constant == 1:
        return count
    return Value(kind=ValueKind.PRODUCT, operands=(amount, count))


#: On a permanent put onto the battlefield attacking: whom (CR 508.4), when
#: the card says - else its controller chooses.
ATTACKING_THAT_PLAYER = "attacking that player"
OR_THEIR_PLANESWALKER = "or their planeswalker"


def _and_attacking(stream: Stream) -> tuple[str, ...]:
    """"... tapped *and attacking [that player [or a planeswalker they
    control]]*", for something put onto the battlefield."""
    if not stream.accept_phrase("and attacking"):
        return ()
    if not (stream.accept_phrase("that player") or stream.accept_phrase("that opponent")):
        return ("attacking",)
    if stream.accept_phrase("or a planeswalker they control"):
        return ("attacking", ATTACKING_THAT_PLAYER, OR_THEIR_PLANESWALKER)
    return ("attacking", ATTACKING_THAT_PLAYER)


def _arrives_tapped_tail(stream: Stream, effect: Effect) -> Effect | None:
    """A trailing "tapped", "tapped and attacking", "tapped and transformed".

    The word describes how the permanent arrives, so it belongs to whichever
    effect just put it there rather than to any one verb. Only offered to
    effects that actually move something onto the battlefield: "tapped" after
    a draw would be a different word entirely.
    """
    if effect.kind is EffectKind.OPTIONAL and len(effect.children) == 1:
        # "You may return target creature card ... to the battlefield *tapped*."
        inner = _arrives_tapped_tail(stream, effect.children[0])
        return None if inner is None else replace(effect, children=(inner,))
    if effect.kind not in (EffectKind.PUT_ONTO_BATTLEFIELD, EffectKind.MOVE_ZONE):
        return None
    if effect.zone is not Zone.BATTLEFIELD:
        return None
    if "tapped" in effect.keywords:
        return None

    mark = stream.mark()
    if "transformed" not in effect.keywords and stream.accept("transformed", "converted"):
        # CR 712.14a: it enters with its back face up. It isn't put there and
        # then transformed (CR 712.18): the front face never entered.
        return replace(effect, keywords=(*effect.keywords, "transformed"))
    if not stream.accept("tapped"):
        return None

    extra = ["tapped", *_and_attacking(stream)]
    while True:
        look = stream.mark()
        if not stream.accept("and"):
            break
        if stream.accept("transformed", "converted"):
            extra.append("transformed")
        else:
            stream.reset(look)
            break

    if stream.mark() == mark:
        return None
    from dataclasses import replace as _replace

    return _replace(effect, keywords=tuple(effect.keywords) + tuple(extra))


def _arrives_with_counters_tail(stream: Stream, effect: Effect) -> Effect | None:
    """A trailing "with a finality counter on it", "with two additional +1/+1
    counters on them": given to what was just put onto the battlefield as it
    enters (CR 122.6). One kind only, which is all ``counter_type`` holds."""
    if effect.kind in (EffectKind.SEQUENCE, EffectKind.OPTIONAL) and effect.children:
        last = _arrives_with_counters_tail(stream, effect.children[-1])
        return None if last is None else replace(effect, children=(*effect.children[:-1], last))
    if effect.kind is not EffectKind.PUT_ONTO_BATTLEFIELD or effect.counter_type:
        return None
    put = _with_counters_on_it(stream)
    return None if put is None else replace(effect, amount=put[0], counter_type=put[1])


def _with_counters_on_it(stream: Stream) -> tuple[Value, str] | None:
    """"with two additional +1/+1 counters on it": how many and which."""
    mark = stream.mark()
    if not stream.accept("with"):
        return None
    put = _how_many_counters(stream, said_later=True)
    if put is None or not (stream.accept_phrase("on it") or stream.accept_phrase("on them") or stream.accept_phrase("on each")):
        stream.reset(mark)
        return None
    amount, counter = put
    if stream.accept_phrase("equal to"):
        # "with a number of +1/+1 counters on it equal to that result"
        amount = parse_value(stream)
        if amount is None:
            stream.reset(mark)
            return None
    if amount is A_NUMBER:
        stream.reset(mark)
        return None
    return amount, counter


def _face_down_tail(stream: Stream, effect: Effect) -> Effect | None:
    """A trailing "face down" on an exile or a put-onto-the-battlefield.

    CR 708: the object has no characteristics anyone can see. It attaches to
    the move rather than to any one verb, so it is read with the other
    trailing modifiers.
    """
    if effect.kind not in (EffectKind.EXILE, EffectKind.PUT_ONTO_BATTLEFIELD):
        return None
    mark = stream.mark()
    if not stream.accept_phrase("face down"):
        return None
    if stream.mark() == mark:
        return None
    from dataclasses import replace as _replace

    return _replace(effect, keywords=(*effect.keywords, "face down"))


def _more_targets(stream: Stream) -> list:
    """", target creature, and target enchantment" - further separate targets.

    Not a filter matching several things: each is chosen independently and
    each has its own type, so a union with a count of four would happily take
    four artifacts. Returned as a list so the caller can emit one effect per
    target.
    """
    found: list = []
    while True:
        look = stream.mark()
        stream.skip_punct(",")
        stream.accept("and")
        if not stream.at("target"):
            stream.reset(look)
            break
        spec, targeted = parse_target(stream)
        if spec is None:
            stream.reset(look)
            break
        found.append((spec, targeted))
    return found


def _in_any_order_tail(stream: Stream, effect: Effect) -> Effect | None:
    """A trailing "in any order" / "in a random order" on a library move.

    CR 401.4: several cards put into a library at once are ordered by their
    owner unless the effect says otherwise - "in any order" is that choice,
    "in a random order" takes it away. It was consumed after *any* effect and
    changed nothing, so a random bottom was a chosen one. Only a move into a
    library has an order to speak of.
    """
    if effect.kind is not EffectKind.PUT_ON_LIBRARY:
        return None
    if "random" in effect.keywords:
        return None
    mark = stream.mark()
    order = _library_order_words(stream)
    if stream.mark() == mark:
        return None
    return replace(effect, keywords=(*effect.keywords, *order))


def _under_control(stream: Stream) -> str | None:
    """A trailing "under its owner's control" / "under your control".

    "your" and "its controller's" are the default (CR 110.2a: whoever puts
    it there controls it). "Its owner's" is not: the engines put a permanent
    under the resolving ability's controller unless the effect says
    ``under_owners_control``, so a stolen creature returned "under its
    owner's control" came back to the thief. Returns ``"owner"`` for that
    phrase, for the caller to set the flag.
    """
    mark = stream.mark()
    if not stream.accept("under"):
        return None
    if stream.accept_phrase("its owner's control") or stream.accept_phrase("their owner's control") or (
        stream.accept_phrase("their owners' control")
    ):
        return "owner"
    if stream.accept_phrase("your control") or stream.accept_phrase("its controller's control"):
        return "default"
    stream.reset(mark)
    return None


def _duration(stream: Stream) -> Duration:
    """How long a continuous effect lasts (CR 611.2).

    "This turn" and "until end of turn" are the same duration written two
    ways - the first is used when the effect is phrased as an event, the
    second when it is phrased as a state. Both end in the cleanup step.
    """
    if stream.accept_phrase("until end of turn"):
        return Duration.END_OF_TURN
    if stream.accept_phrase("this turn"):
        return Duration.END_OF_TURN
    if stream.accept_phrase("until your next turn"):
        return Duration.YOUR_NEXT_TURN
    if stream.accept_phrase("until end of combat"):
        return Duration.END_OF_COMBAT
    if stream.accept_phrase("until end of your next turn") or stream.accept_phrase(
        "until the end of your next turn"
    ):
        return Duration.END_OF_YOUR_NEXT_TURN
    lasting = _while_the_source(stream)
    if lasting is not None:
        stream.while_source = True
        return lasting
    return Duration.PERMANENT


#: What "for as long as ..." its source means (CR 611.2b).
WHILE_THE_SOURCE = frozenset({
    Duration.WHILE_SOURCE_PERSISTS, Duration.WHILE_YOU_CONTROL_SOURCE, Duration.WHILE_SOURCE_TAPPED,
    Duration.WHILE_YOURS_AND_TAPPED,
})


def _while_the_source(stream: Stream) -> Duration | None:
    """"for as long as you control this creature", "... this artifact remains
    tapped", "until this Aura leaves the battlefield"."""

    def this() -> bool:
        if not stream.accept("this"):
            return False
        stream.accept(*SELF_NOUNS)
        return True

    mark = stream.mark()
    if stream.accept("until") and this() and stream.accept_phrase("leaves the battlefield"):
        return Duration.WHILE_SOURCE_PERSISTS
    stream.reset(mark)
    if not stream.accept_phrase("for as long as"):
        return None
    if stream.accept_phrase("you control") and this():
        look = stream.mark()
        if stream.accept("and") and (this() or stream.accept("it")) and stream.accept_phrase("remains tapped"):
            return Duration.WHILE_YOURS_AND_TAPPED
        stream.reset(look)
        return Duration.WHILE_YOU_CONTROL_SOURCE
    stream.reset(mark)
    stream.accept_phrase("for as long as")
    if this() and stream.accept("remains"):
        if stream.accept_phrase("on the battlefield"):
            return Duration.WHILE_SOURCE_PERSISTS
        if stream.accept("tapped"):
            return Duration.WHILE_SOURCE_TAPPED
    stream.reset(mark)
    return None


#: Kinds the engine keeps apart, without asking whether "for as long as" has started.
_OWN_REGISTERS = frozenset({EffectKind.PERMISSION, EffectKind.SUSPEND_RULE, EffectKind.MODIFY_COST, EffectKind.REPLACEMENT})


def _keeps_its_while(effect: Effect) -> bool:
    """Whether every instruction in ``effect`` is one that can last "for as
    long as you control this", and has that duration: the phrase was read,
    and an instruction that ignores it would last for ever."""
    leaves = [n for n in effect.walk() if not n.children and not n.otherwise]
    lasting = CONTINUOUS_KINDS - _OWN_REGISTERS | {EffectKind.GAIN_CONTROL}
    return bool(leaves) and all(n.kind in lasting and n.duration in WHILE_THE_SOURCE for n in leaves)


# ---------------------------------------------------------------------------
# Entering the battlefield (CR 614.1c)
# ---------------------------------------------------------------------------


@clause("as-this-enters")
def _as_this_enters(stream: Stream) -> Effect | None:
    """"As this land enters, you may pay 2 life. If you don't, it enters tapped."

    CR 614.1c: an "as ... enters" clause is a replacement, and the whole
    sentence is one effect - the choice and its consequence together. The
    shock-land cycle is the most played version of it.
    """
    mark = stream.mark()
    if not stream.accept("as"):
        stream.reset(mark)
        return None
    subject = parse_object_filter(stream)
    if subject is None or not subject.source_only:
        stream.reset(mark)
        return None
    if not stream.accept("enters", "enter"):
        stream.reset(mark)
        return None
    stream.skip_punct(",")

    body = parse_effects(stream)
    if body is None:
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.SEQUENCE,
        children=tuple(body),
        text="as this enters",
    )


@clause("it-enters-tapped")
def _it_enters_tapped(stream: Stream) -> Effect | None:
    """"...it enters tapped." - the consequence half of an "as it enters"."""
    mark = stream.mark()
    if not (stream.accept("it") or stream.accept("this")):
        stream.reset(mark)
        return None
    stream.accept(*SELF_NOUNS)
    if not stream.accept("enters", "enter"):
        stream.reset(mark)
        return None
    if not stream.accept("tapped"):
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.TAP,
        targets=SELF,
        duration=Duration.PERMANENT,
        text="enters tapped",
    )


@clause("enters-tapped")
def _enters_tapped(stream: Stream) -> Effect | None:
    """"This land enters tapped." - a replacement effect, not an action.

    It modifies how the permanent enters rather than tapping it afterwards,
    which is why nothing sees it enter untapped and no "becomes tapped" trigger
    fires.
    """
    subject = parse_object_filter(stream)
    if subject is None or not subject.source_only:
        return None
    if not stream.accept("enters", "enter"):
        return None
    if not stream.accept("tapped"):
        return None
    tapped = Effect(
        EffectKind.TAP,
        targets=SELF,
        duration=Duration.PERMANENT,
        text="enters tapped",
    )
    # "This land enters tapped *with two charge counters on it*" (the
    # Vivid lands). Read without the counters, the tail was left over and
    # the whole line failed - so the land entered untapped.
    look = stream.mark()
    if stream.accept("with"):
        amount = parse_value(stream) or Value.of(1)
        counter = _counter_word(stream)
        if counter is None:
            stream.reset(look)
            return tapped
        stream.accept_phrase("on it")
        return Effect(
            EffectKind.SEQUENCE,
            children=(
                tapped,
                Effect(
                    EffectKind.ADD_COUNTERS,
                    counter_type=counter,
                    amount=amount,
                    text="enters with counters",
                ),
            ),
            text="enters tapped with counters",
        )
    return tapped


#: What is said of the spell just cast: "that creature *enters with* two
#: additional +1/+1 counters on it" (Yuna, Grand Summoner).
AS_IT_ENTERS = "as it enters"


@clause("spell-enters-with-counters")
def _spell_enters_with_counters(stream: Stream) -> Effect | None:
    """"(Whenever you cast a creature spell,) that creature enters with an
    additional +1/+1 counter on it" (CR 614.1c). Only a trigger on casting it
    has a spell still to enter (``compile`` refuses the rest)."""
    from .entering_with import entering_as, whether_it_is

    mark = stream.mark()
    entering = entering_as(stream)
    said = any(stream.accept_phrase(words) for words in ("that creature", "that spell", "that permanent", "that planeswalker", "it", "each of them"))
    if not said or not stream.accept("enters") or getattr(stream, "it_is_source", False):
        stream.reset(mark)
        return None
    put = _with_counters_on_it(stream)
    if put is None:
        stream.reset(mark)
        return None

    def given(amount: Value, counter: str, when: Condition | None) -> Effect:
        more = Effect(
            EffectKind.ADD_COUNTERS,
            targets=ObjectFilter(remembered=True),
            counter_type=counter,
            amount=amount,
            keywords=(AS_IT_ENTERS,),
            text="it enters with counters",
        )
        return more if when is None else Effect(EffectKind.CONDITIONAL, condition=when, children=(more,), text="if it enters as that")

    when = whether_it_is(stream)
    first = given(put[0], put[1], when or entering)
    joined = stream.mark()
    if when is not None and stream.accept("and"):
        # "an additional +1/+1 counter on it if it's a creature and an
        # additional loyalty counter on it if it's a planeswalker" (Semester's End)
        other = _how_many_counters(stream)
        also = whether_it_is(stream) if other is not None and stream.accept_phrase("on it") else None
        if also is not None:
            return Effect(EffectKind.SEQUENCE, children=(first, given(other[0], other[1], also)), text="enters with both")
        stream.reset(joined)
    return first


@clause("enters-with-counters")
def _enters_with_counters(stream: Stream) -> Effect | None:
    """"This creature enters with two +1/+1 counters on it." (CR 614.1c)."""
    if getattr(stream, "it_is_source", False) and stream.at_phrase("it enters"):
        # "If this creature was kicked, it enters with two +1/+1 counters on
        # it" (Gnarlid Colony): the condition is about this card's casting,
        # so "it" is this card.
        stream.next()
    else:
        subject = parse_object_filter(stream)
        if subject is None or not subject.source_only:
            return None
    if not stream.accept("enters", "enter"):
        return None
    if not stream.accept("with"):
        return None
    amount = A_NUMBER if stream.accept_phrase("a number of") else parse_value(stream) or Value.of(1)
    counter = _counter_word(stream)
    if counter is None:
        return None
    stream.accept_phrase("on it")
    amount = _number_said(stream, amount)
    if amount is None:
        return None
    return Effect(
        EffectKind.ADD_COUNTERS,
        counter_type=counter,
        amount=amount,
        text="enters with counters",
    )


def _counter_word(stream: Stream) -> str | None:
    token = stream.peek()
    if token.kind is TokenKind.PT:
        stream.next()
        name = token.text
    elif token.kind is TokenKind.WORD and token.lower not in _NO_KIND_OF_COUNTER:
        stream.next()
        name = token.lower
    else:
        return None
    if not stream.accept("counter", "counters"):
        return None
    return name


#: Words before "counters" that name no kind of them: "put *those* counters on target creature".
_NO_KIND_OF_COUNTER = frozenset({
    "those", "these", "its", "their", "the", "that", "this", "all", "any", "each", "every", "other", "another", "both", "such", "more", "additional", "of", "and", "or",
})


# ---------------------------------------------------------------------------
# Prohibitions (CR 101.2)
# ---------------------------------------------------------------------------


@clause("player-cant")
def _player_cant(stream: Stream) -> Effect | None:
    """"Each opponent can't cast noncreature spells with mana value ...".

    A prohibition whose subject is a player and whose object is a filtered set
    of spells. Distinct from the bare "this creature can't block" form: the
    filter is the whole card, and reading it as a blanket "can't cast" would
    turn a tax effect into a lock.

    The players are the whole point (CR 101.2): "your opponents can't cast
    spells" leaves its caster free, and "target player can't ..." is one
    player chosen as the spell is cast (CR 601.2c) - a target, not whoever
    the engine could find later.
    """
    from ..rules.cr500_turn_structure.restrictions import Act, Restriction

    opening = stream.peek().lower
    players, _ = parse_player_filter(stream)
    if players is None:
        return None
    if (
        players.scope in (PlayerScope.CONTROLLER_OF, PlayerScope.OWNER_OF)
        and opening != "its"
    ):
        # "Enchanted creature's controller can't ...": the object it is the
        # controller of is not carried, so the restriction could only guess.
        # "Its controller" is a back-reference the referent pass binds to
        # what the ability acted on (Render Silent), and stays.
        return None
    if not (stream.accept("can't") or stream.accept("cannot")):
        return None

    # "can't cast spells *or activate abilities of* artifacts, creatures, or
    # enchantments" - one prohibition covering two acts, and reading only the
    # first turned Grand Abolisher into half a card. Each act keeps its own
    # object: the abilities are of artifacts, creatures or enchantments, the
    # spells are any spells.
    acts: list = []
    #: Per act read: whether its object phrase named where from ("from your
    #: hand"). Activations add three acts for one phrase; only the last
    #: phrase's entry is consulted.
    from_zone: list[bool] = []
    while True:
        if stream.accept("cast"):
            act = Act.CAST_SPELL
        elif stream.accept("play"):
            act = Act.PLAY_LAND
        elif stream.accept_phrase("search their library") or stream.accept("search"):
            act = Act.SEARCH_LIBRARY
        elif stream.accept("draw"):
            act = Act.DRAW_CARD
        elif stream.accept("gain"):
            act = Act.GAIN_LIFE
        elif stream.accept_phrase("win the game") or stream.accept_phrase("lose the game"):
            # Platinum Angel: no effect or state-based action does it (CR 101.2,
            # 104.3a: conceding still does).
            acts.append((Act.WIN_GAME if stream.peek(-3).lower == "win" else Act.LOSE_GAME, None))
            from_zone.append(False)
            look = stream.mark()
            if stream.accept("or", "and") and stream.at("win", "lose"):
                continue
            stream.reset(look)
            break
        elif stream.accept_phrase("activate abilities of") or stream.accept(
            "activate"
        ):
            act = Act.ACTIVATE_ABILITY
        else:
            break

        start = stream.mark()
        found = parse_object_filter(stream)
        stream.accept("card", "cards", "spell", "spells", "life")
        if act is Act.CAST_SPELL and stream.accept_phrase("from anywhere other than"):
            # Drannith Magistrate: "can't cast spells from anywhere other than
            # their hands" - every zone a card can be cast from but the hand
            # (CR 601.2a: the card is cast from where it is). "Their" is the
            # prohibited players, and the hand is whichever one the card is in.
            if found is None or not (
                stream.accept_phrase("their hands")
                or stream.accept_phrase("their hand")
                or stream.accept_phrase("your hand")
            ):
                return None
            found = replace(found, zones=_CAST_FROM_ELSEWHERE)
        if found is not None and _names_the_prohibited_player(stream, start):
            # "... with mana value greater than the number of lands *that
            # player* controls": that player is whoever is casting, and the
            # restriction evaluates its numbers for its own controller.
            return None
        if act is Act.SEARCH_LIBRARY:
            # Nothing in the engine asks whether a search is forbidden, so
            # reading one would be a prohibition that stops nothing.
            return None
        if act in (Act.DRAW_CARD, Act.GAIN_LIFE):
            # "can't draw cards", "can't gain life": the noun names what is
            # drawn, not which draws. Anything narrower ("can't draw more
            # than one card each turn") is a different rule.
            if found is not None and found != ObjectFilter(zones=found.zones):
                return None
            found = None
        if act is Act.CAST_SPELL and found is not None and found.source_only:
            # "You can't cast this unless ...": a rule about a card in a hand,
            # which the restrictions in force - read from the battlefield and
            # the stack - never see.
            return None
        if act is Act.ACTIVATE_ABILITY:
            # CR 602.1: mana abilities and loyalty abilities are activated
            # abilities too, and the engine asks about each as its own act.
            acts.extend(
                (each, found)
                for each in (
                    Act.ACTIVATE_ABILITY,
                    Act.ACTIVATE_MANA_ABILITY,
                    Act.ACTIVATE_LOYALTY_ABILITY,
                )
            )
        else:
            acts.append((act, found))
        from_zone.append(
            any(t.lower == "from" for t in stream.tokens[start : stream.mark()])
        )

        look = stream.mark()
        stream.skip_punct(",")
        if not stream.accept("or", "and"):
            stream.reset(look)
            break
        if not stream.at(*_PROHIBITED_VERBS):
            # "from graveyards *or exile*" is a second zone, not a second
            # act: leave it for the caller to fail on rather than letting
            # it start a sentence of its own.
            stream.reset(look)
            break

    if not acts:
        return None
    acts = _share_the_origin(acts, from_zone)
    # "Your opponents can't cast spells *this turn*." A prohibition from a
    # resolved spell nearly always carries a duration, and reading it as
    # permanent turns a one-turn Silence into a lock.
    duration = _duration(stream)
    return Effect(
        EffectKind.RESTRICTION,
        players=players,
        targets=acts[0][1],
        # "Target player can't cast spells this turn": the player is chosen
        # as the spell is cast (CR 601.2c) and the objects are not targets.
        is_targeted=players.scope
        in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT),
        restrictions=tuple(
            Restriction(
                act=each,
                subject=subject,
                players=players,
                text=f"can't {each.name.lower()}",
            )
            for each, subject in acts
        ),
        duration=duration,
        text="a player can't ...",
    )


def _share_the_origin(acts: list, from_zone: list[bool]) -> list:
    """"You can't play lands or cast spells *from your hand*": the zone at the
    end of the list belongs to every play and cast in it, as it does in
    English (Experimental Frenzy lets lands be played from the top of the
    library and from nowhere else). Read as belonging to the casts alone, the
    first prohibition stopped the very land plays the card permits.

    Only a play or cast with no origin of its own takes it; a list whose last
    act names none is left alone.
    """
    from ..rules.cr500_turn_structure.restrictions import Act

    if len(from_zone) < 2 or not from_zone[-1] or any(from_zone[:-1]):
        return acts
    last_act, last = acts[-1]
    if last_act not in (Act.CAST_SPELL, Act.PLAY_LAND) or last is None:
        return acts
    out = []
    for act, subject in acts:
        if act in (Act.CAST_SPELL, Act.PLAY_LAND) and subject is not None and subject is not last:
            subject = replace(subject, zones=last.zones, owner=last.owner)
        elif act not in (Act.CAST_SPELL, Act.PLAY_LAND):
            # "can't activate abilities or cast spells from graveyards": the
            # zone would have to say where the abilities' sources are too.
            return acts
        out.append((act, subject))
    return out


#: Every zone a card can be cast from except the hand.
_CAST_FROM_ELSEWHERE = frozenset(
    {Zone.LIBRARY, Zone.GRAVEYARD, Zone.EXILE, Zone.COMMAND}
)

#: The verbs ``_player_cant`` reads, for telling "or <another act>" apart
#: from an "or" inside the object phrase.
_PROHIBITED_VERBS = ("cast", "play", "search", "draw", "gain", "win", "lose", "activate")


def _names_the_prohibited_player(stream: Stream, start) -> bool:
    """Whether the words read since ``start`` say "that player"."""
    words = [token.lower for token in stream.tokens[start : stream.mark()]]
    return any(
        words[i : i + 2] == ["that", "player"] for i in range(len(words) - 1)
    )


#: Whose abilities: what the sentence before acted on.
_WHOSE_ABILITIES = ("its", "their", "that permanent's", "that creature's", "that artifact's", "that land's", "those permanents'", "those creatures'")


@clause("its-abilities-cant-be-activated")
def _its_abilities_cant(stream: Stream) -> Effect | None:
    """"(Tap target permanent.) *Its activated abilities can't be activated
    this turn.*", "Activated abilities of that permanent can't be activated
    ..." (CR 602.1, 606.1: loyalty and mana abilities are activated abilities
    too, unless the text leaves them out)."""
    from ..rules.cr500_turn_structure.restrictions import Act, Restriction

    if any(stream.accept_phrase(whose) for whose in _WHOSE_ABILITIES):
        if not stream.accept_phrase("activated abilities"):
            return None
    elif not (stream.accept_phrase("activated abilities of that") and stream.accept("permanent", "creature", "artifact", "land")):
        return None
    if not stream.accept_phrase("can't be activated"):
        return None
    duration = _duration(stream)
    acts = [Act.ACTIVATE_ABILITY, Act.ACTIVATE_MANA_ABILITY, Act.ACTIVATE_LOYALTY_ABILITY]
    if stream.accept_phrase("unless they're mana abilities"):
        acts.remove(Act.ACTIVATE_MANA_ABILITY)
    elif stream.at("unless"):
        return None
    it = ObjectFilter(remembered=True)
    return Effect(
        EffectKind.RESTRICTION,
        targets=it,
        duration=duration,
        restrictions=tuple(Restriction(act=act, subject=it, text=f"can't {act.name.lower()}") for act in acts),
        text="its activated abilities can't be activated",
    )


@clause("cant")
def _cant(stream: Stream) -> Effect | None:
    """"This creature can't block.", "Enchanted creature can't attack."

    A "can't" beats every "can" (CR 101.2), so these have to reach the
    restriction system rather than being modelled as an absence of something.
    """
    from ..rules.cr500_turn_structure.restrictions import Act, Restriction

    subject, targeted = parse_target(stream)
    if subject is None:
        return None
    if not stream.accept_phrase("can't") and not stream.accept("cannot"):
        return None

    this_turn = False
    acts: list[Act] = []
    #: Who or what an "attack" is forbidden against, per act: the player for
    #: ATTACK_PLAYER, the planeswalker filter for ATTACK_PLANESWALKER.
    protected_by_act: dict[Act, object] = {}
    while True:
        if stream.accept("block"):
            acts.append(Act.BLOCK)
            # "This creature can't block creatures with power 2 or greater"
            # (Ironclaw Orcs), "... can't block Humans" (Hunted Ghoul),
            # "Cowards can't block Warriors": the attackers it can't block,
            # BLOCK's counterpart, asked of each attacker (CR 509.1a-b).
            # Not "unless ..." (Hipparion pays to), nor "this turn", nor a
            # pronoun: "... can't block it" names this creature, which the
            # built blocker-filter-restriction kind reads (Den Protector).
            look = stream.mark()
            if not (stream.at("unless", "or", "and", ",", ".", "this", "it", "them", "that", "those") or stream.done):
                attackers = parse_object_filter(stream)
                if attackers is None or attackers.up_to or (attackers.count is not None and attackers.count != Value.of(1)):
                    stream.reset(look)
                elif stream.at("unless"):
                    return None
                else:
                    protected_by_act[Act.BLOCK] = replace(attackers, count=None)
        elif stream.accept("attack"):
            # "can't attack *you*" / "can't attack you or planeswalkers you
            # control". Who the prohibition protects is the whole point of
            # Propaganda and Blazing Archon (CR 508.1c: a restriction on
            # whom a creature attacks); read as "can't attack at all" it
            # also stopped its controller's own creatures, and every attack
            # on another opponent.
            look = stream.mark()
            protected, _ = parse_player_filter(stream)
            if protected is None:
                stream.reset(look)
                acts.append(Act.ATTACK)
            else:
                if protected.scope is not PlayerScope.YOU:
                    # "its owner", "that player", "a player it has already
                    # attacked": a defender the restriction cannot name on
                    # its own.
                    return None
                acts.append(Act.ATTACK_PLAYER)
                protected_by_act[Act.ATTACK_PLAYER] = protected
                look = stream.mark()
                if stream.accept("or"):
                    walkers = parse_object_filter(stream)
                    if walkers is None:
                        stream.reset(look)
                    elif (
                        walkers.types_all != CardType.PLANESWALKER
                        or walkers.controller is not ControllerRelation.YOU
                    ):
                        # "you or permanents you control", "or block
                        # creatures you control": not the planeswalkers.
                        return None
                    else:
                        acts.append(Act.ATTACK_PLANESWALKER)
                        protected_by_act[Act.ATTACK_PLANESWALKER] = walkers
        elif stream.accept_phrase("be blocked"):
            acts.append(Act.BE_BLOCKED)
            allowed = _blocked_only_by(stream)
            if allowed is not None:
                protected_by_act[Act.BE_BLOCKED] = allowed
                this_turn = True
                break
            # "can't be blocked by creatures with power 2 or less" (Questing
            # Beast), "... by Walls": the blockers it can't be blocked by, the
            # counterpart both engines ask with (CR 509.1b). Not "by more than
            # one creature" (a limit on the number, a different rule) or
            # "except by" (the filter has no negation).
            look = stream.mark()
            if stream.accept("by") and not stream.at("more", "two"):
                blockers = _either_kind(stream) or parse_object_filter(stream)
                if blockers is None or blockers.up_to or (blockers.count is not None and blockers.count != Value.of(1)):
                    stream.reset(look)
                else:
                    protected_by_act[Act.BE_BLOCKED] = replace(blockers, count=None)
                    if Act.BLOCK in acts:
                        # "can't block or be blocked by creatures with power
                        # 2 or greater" (Sneaky Homunculus): the "by" phrase
                        # covers both acts; the attacker is BLOCK's
                        # counterpart. Without it, it couldn't block at all.
                        protected_by_act[Act.BLOCK] = replace(blockers, count=None)
            else:
                stream.reset(look)
        elif stream.accept_phrase("be countered"):
            acts.append(Act.BE_COUNTERED)
        elif stream.accept_phrase("be regenerated"):
            acts.append(Act.BE_REGENERATED)
        elif stream.accept_phrase("be targeted"):
            acts.append(Act.BE_TARGETED)
        elif stream.accept("untap"):
            acts.append(Act.UNTAP)
        else:
            break
        # "can't attack or block", "can't attack and can't block" - the same
        # prohibition written two ways. Requiring the second "can't" meant the
        # shorter and commoner form stopped after the first act.
        #
        # The separator is only consumed when another *act* follows it.
        # "can't be blocked and has shroud" ends the list at "blocked", and
        # swallowing that "and" left the grant half with no conjunction to
        # recognise itself by.
        look = stream.mark()
        stream.skip_punct(",")
        if not stream.accept("or", "and"):
            stream.reset(look)
            break
        stream.accept_phrase("can't")
        if not _starts_an_act(stream):
            stream.reset(look)
            break

    if not acts:
        return None

    # "Equipped creature can't be blocked *and has shroud*." One sentence,
    # one subject, two different layers - exactly like "gets +2/+2 and has
    # trample", which was read, while this was not.
    granted = _also_gains(stream)

    # "Target creature can't be blocked *this turn*". A prohibition from a
    # resolved spell nearly always has a duration, and reading it as permanent
    # left the phrase unconsumed and failed the whole ability - which is why
    # "this turn ." was the single largest remaining failure cluster.
    duration = Duration.END_OF_TURN if this_turn else _duration(stream)
    # "Target creature can't block this turn": the creature chosen as a
    # target, not every creature (auditor's F43 - read untargeted, Chainwhip
    # Cyclops stopped all creatures from blocking).
    forbidden = Effect(
        EffectKind.RESTRICTION,
        targets=subject,
        is_targeted=targeted,
        restrictions=tuple(_cant_restriction(act, subject, protected_by_act) for act in acts),
        duration=duration,
        text="can't",
    )
    if not granted:
        return forbidden
    return Effect(
        EffectKind.SEQUENCE,
        children=(
            forbidden,
            Effect(
                EffectKind.GRANT_ABILITY,
                targets=subject,
                granted_abilities=granted,
                duration=duration,
                text="and has " + ", ".join(a.keyword or a.text for a in granted),
            ),
        ),
        text="can't, and has abilities",
    )


@clause("bans")
def _bans(stream: Stream) -> Effect | None:
    """The rest of what a static ability forbids (``bans``)."""
    from .bans import bans

    return bans(stream)


def _blocked_only_by(stream: Stream) -> ObjectFilter | None:
    """"(can't be blocked) *this turn except by Walls*", "*except by artifact
    creatures and/or red creatures*": the creatures that can't block it, every
    creature but those (CR 509.1b). "This turn" is left where it was for the
    duration reader."""
    from .bans import _things

    mark = stream.mark()
    this_turn = bool(stream.accept_phrase("this turn"))
    if not this_turn or not stream.accept_phrase("except by"):
        stream.reset(mark)
        return None
    words = []
    while not stream.done and not stream.at(".", ","):
        words.append(stream.next().text)
    allowed = None if "two or more" in " ".join(words) else _things(" ".join(words).replace("and or", "and/or"))
    if allowed is None:
        stream.reset(mark)
        return None
    return ObjectFilter(types_all=CardType.CREATURE, not_matching=(replace(allowed, zones=frozenset()),))


@clause("keep-some")
def _keep_some(stream: Stream) -> Effect | None:
    """"Each player chooses a creature they control, then sacrifices the rest" (``keep_some``)."""
    from .keep_some import keep_some

    return keep_some(stream)


@clause("is-all-colors")
def _is_all_colors(stream: Stream) -> Effect | None:
    """"This is all colors" (a characteristic-defining ability, CR 604.3),
    "each nonland permanent you control is all colors" (layer 5, CR 105.3)."""
    subject, targeted = parse_target(stream)
    if subject is None or targeted or subject.remembered or not stream.accept("is", "are") or not stream.accept_phrase("all colors"):
        return None
    if stream.accept_phrase("until end of turn"):
        return None
    return Effect(
        EffectKind.SET_COLOR, targets=subject, colors=_any_colour(), duration=Duration.PERMANENT,
        text=f"{CDA_MARK if subject.source_only else ''}is all colors",
    )


def _either_kind(stream: Stream) -> ObjectFilter | None:
    """"Creatures with power 2 or less and/or Walls" (Doorman), to the end of the sentence."""
    from .bans import _things

    mark = stream.mark()
    words = []
    while not stream.done and not stream.at("."):
        words.append(stream.next().text)
    kinds = _things(" ".join(words)) if "and or" in " ".join(words) else None
    if kinds is None:
        stream.reset(mark)
    return kinds


@clause("becomes-prepared")
def _becomes_prepared(stream: Stream) -> Effect | None:
    """"This creature becomes prepared", "each creature you control becomes
    prepared" (CR 722.3a), "it becomes unprepared" (CR 722.3b)."""
    subject, targeted = parse_target(stream)
    if subject is None or not stream.accept("becomes", "become"):
        return None
    how = stream.peek().lower
    if not stream.accept("prepared", "unprepared"):
        return None
    return Effect(
        EffectKind.BECOME_PREPARED, targets=subject, is_targeted=targeted, text=f"becomes {how}",
        keywords=("unprepared",) if how == "unprepared" else (),
    )


@clause("mana-spent-rider")
def _mana_spent_rider(stream: Stream) -> Effect | None:
    """"When you spend this mana to cast a Dragon creature spell, you gain 2 life"."""
    from .mana_riders import mana_rider

    return mana_rider(stream)


@clause("spend-only-the-chosen-colour")
def _spend_only_the_chosen_colour(stream: Stream) -> Effect | None:
    """"Spend only mana of the chosen color to activate this ability" (Throne
    of Eldraine): of how its cost is paid (CR 602.2b), nothing on resolution."""
    if not stream.accept_phrase("spend only mana of the chosen color to activate this ability"):
        return None
    return Effect(
        EffectKind.DUMMY, rule="activation-cost-change", keywords=("of the chosen color only",),
        text="spend only mana of the chosen color to activate this ability",
    )


@clause("two-piles")
def _two_piles(stream: Stream) -> Effect | None:
    """"An opponent separates those cards into two piles. Put one pile into your
    hand and the other into your graveyard" (``piles``)."""
    from .piles import two_piles

    return two_piles(stream)


@clause("as-though")
def _as_though(stream: Stream) -> Effect | None:
    """"... can attack this turn as though it didn't have defender", "... assigns
    combat damage equal to its toughness rather than its power" (``as_though``)."""
    from .as_though import as_though

    return as_though(stream)


def _cant_restriction(act, subject, protected_by_act):
    """One act of a "can't" sentence, carrying whom an attack may not be
    made against: the attacked player for ``ATTACK_PLAYER`` (asked with the
    defending player), the attacked planeswalker for ``ATTACK_PLANESWALKER``
    (asked with it as the counterpart)."""
    from ..rules.cr500_turn_structure.restrictions import Act, Restriction

    protected = protected_by_act.get(act)
    if act is Act.ATTACK_PLAYER:
        return Restriction(
            act=act, subject=subject, players=protected, text="can't attack you"
        )
    if act is Act.BLOCK and protected is not None:
        return Restriction(act=act, subject=subject, counterpart=protected, text="can't block")
    if act is Act.BE_BLOCKED and protected is not None:
        return Restriction(act=act, subject=subject, counterpart=protected, text="can't be blocked by")
    if act is Act.ATTACK_PLANESWALKER:
        return Restriction(
            act=act,
            subject=subject,
            counterpart=protected,
            text="can't attack planeswalkers you control",
        )
    return Restriction(act=act, subject=subject, text=f"can't {act.name.lower()}")


#: The words that begin a prohibited act, for deciding whether a conjunction
#: continues the list or starts a new half of the sentence.
_ACT_WORDS = ("block", "attack", "untap", "be")


def _starts_an_act(stream: Stream) -> bool:
    """Whether the next token begins another prohibited act."""
    return stream.peek().lower in _ACT_WORDS


#: The text the engine knows a read condition by (CONDITION_READ in dummies.ts).
CAST_ONLY_IF = "cast this only if (condition)"


@clause("cast-only-if")
def _cast_only_if(stream: Stream) -> Effect | None:
    """"Cast this spell only if you control two or more Vampires" (Feast of
    Blood), "You can't cast this if you've played a land this turn" (Rock
    Jockey), "... during your first, second, or third turns of the game"
    (Serra Avenger): asked as it would be cast (CR 601.3)."""
    from ..rules.kernel.query import Condition, ConditionKind
    from .conditions import early_turn, first_three_turns

    if stream.accept_phrase("cast this spell only if") or stream.accept_phrase("cast this only if"):
        if stream.at_phrase("you've cast another spell") or stream.at_phrase("you've been attacked"):
            return None  # the timing words read them ("cast-only-restriction" in dummies.ts)
        allowed = _condition(stream)
    elif stream.accept_phrase("you can't cast this spell") or stream.accept_phrase("you can't cast this"):
        if stream.accept_phrase("during your first"):
            forbidden = early_turn() if first_three_turns(stream) else None
        else:
            forbidden = _condition(stream) if stream.accept("if") else None
        allowed = None if forbidden is None else Condition(kind=ConditionKind.NOT, operands=(forbidden,), text="not that")
    else:
        return None
    if allowed is None or not (stream.done or stream.at(".")):
        return None
    return Effect(EffectKind.DUMMY, rule="cast-only-restriction", condition=allowed, text=CAST_ONLY_IF)


@clause("attack-only-if-defender-controls")
def _attack_if_defender_controls(stream: Stream) -> Effect | None:
    """"This creature can't attack unless defending player controls a blue
    permanent" (Whimwader), "... can't attack if defending player controls an
    untapped land" (Veteran Brawlers). Asked of each player it could attack
    (CR 508.1c, each defending player in turn), so it is the built kind
    behind Dandan, here with the description read: ``targets`` is what the
    defending player must (or, with the keyword "if", must not) control."""
    mark = stream.mark()
    if not (stream.accept_phrase("this creature") or stream.accept("this")):
        return None
    word = None
    if stream.accept_phrase("can't attack"):
        word = "unless" if stream.accept("unless") else "if" if stream.accept("if") else None
    if word is None or not stream.accept_phrase("defending player controls"):
        stream.reset(mark)
        return None
    spec = parse_object_filter(stream)
    if spec is None or spec.up_to or (spec.count is not None and spec.count != Value.of(1)) or not (stream.done or stream.at(".")):
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.DUMMY,
        rule="attack-only-if-defender-controls",
        targets=replace(spec, count=None),
        keywords=("if",) if word == "if" else (),
        text=f"this creature can't attack {word} defending player controls the described permanent",
    )


@clause("doesnt-untap")
def _doesnt_untap(stream: Stream) -> Effect | None:
    """"Enchanted creature doesn't untap during its controller's untap step."

    The permanent form only. "Doesn't untap during its controller's *next*
    untap step" is a different card - one turn of freeze rather than a lock -
    and there is no ``Duration`` that ends at a particular player's next untap
    step, so it cannot be told apart from the permanent form once built.

    It used to be told apart by nobody: the "next" was left on the stream and
    swallowed by a rule that ate any trailing "during ...", so every Frost
    Breath and every Sleep in the format tapped a board down *permanently*.
    Declining is the version of this the coverage report can see.
    """
    from ..rules.cr500_turn_structure.restrictions import Act, Restriction

    subject, _ = parse_target(stream)
    if subject is None:
        return None
    plural = stream.at("don't")
    if not (stream.accept("doesn't", "don't") or stream.accept_phrase("does not")):
        return None
    if not stream.accept("untap"):
        return None
    if any(
        stream.accept_phrase(f"during {whose} next untap step")
        for whose in ("its controller's", "their controller's", "that player's", "your")
    ) or stream.accept_phrase("during their controllers' next untap steps") or stream.accept_phrase(
        "during their next untap step"
    ):
        # One turn of freeze (Frost Breath's second sentence): no Duration
        # ends at a player's next untap step, so it is the named kind
        # ``doesnt-untap-next-untap-step``, unflagged (a bonus on an
        # opponent's creatures, a drawback on your own lands). Never the
        # permanent restriction (see above).
        return Effect(
            EffectKind.DUMMY,
            rule="doesnt-untap-next-untap-step",
            targets=subject,
            text="doesn't untap during its controller's next untap step",
        )
    if plural:
        # "Creatures with flying don't untap during their controllers' untap
        # steps" (Energy Storm, Choke, Back to Basics): the same standing
        # restriction over a group. "Those creatures ..." (a back-reference)
        # without "next" is not read.
        if not stream.accept_phrase("during their controllers' untap steps"):
            return None
        if subject.remembered and not stream.at_phrase("for as long as"):
            return None
        return Effect(
            EffectKind.RESTRICTION,
            targets=subject,
            restrictions=(
                Restriction(
                    act=Act.UNTAP_DURING_UNTAP_STEP,
                    subject=subject,
                    text="don't untap during their controllers' untap steps",
                ),
            ),
            duration=_duration(stream),
            text="don't untap",
        )
    if not (
        stream.accept_phrase("during its controller's untap step")
        or stream.accept_phrase("during your untap step")
        or stream.accept_phrase("during their untap step")
    ) and stream.at("during"):
        return None
    return Effect(
        EffectKind.RESTRICTION,
        targets=subject,
        restrictions=(
            Restriction(
                act=Act.UNTAP_DURING_UNTAP_STEP,
                subject=subject,
                text="doesn't untap during its controller's untap step",
            ),
        ),
        duration=_duration(stream),
        text="doesn't untap",
    )


# ---------------------------------------------------------------------------
# Optional and conditional
# ---------------------------------------------------------------------------


@clause("targets-despite-hexproof")
def _targets_despite_hexproof(stream: Stream) -> Effect | None:
    """"Your opponents and permanents your opponents control with hexproof
    can be the targets of spells and abilities you control as though they
    didn't have hexproof." (Kaya, Detection Tower, Glaring Spotlight)

    A permission (CR 609.4): hexproof is still there for everything else.
    "With hexproof" is left out of the subject - without hexproof there is
    nothing to ignore - so that "hexproof from" is covered too (CR 702.11e).
    """
    from ..rules.cr500_turn_structure.restrictions import Act, Restriction

    mark = stream.mark()
    whom, _ = parse_player_filter(stream)
    if whom is not None and not stream.accept("and"):
        stream.reset(mark)
        return None
    subject = parse_object_filter(stream)
    if subject is None or not stream.accept_phrase("can be the targets of spells and abilities"):
        stream.reset(mark)
        return None
    yours = stream.accept_phrase("you control")
    if not stream.accept_phrase("as though they didn't have hexproof") or (whom is not None and not yours):
        stream.reset(mark)
        return None
    subject = replace(subject, has_keyword=tuple(k for k in subject.has_keyword if k.lower() != "hexproof"))
    by = PlayerFilter(PlayerScope.YOU) if yours else None
    text = "be targeted as though they didn't have hexproof"
    permissions = [Restriction(act=Act.TARGET_DESPITE_HEXPROOF, subject=subject, players=by, text=text)]
    if whom is not None:
        permissions.append(Restriction(act=Act.TARGET_PLAYER_DESPITE_HEXPROOF, players=whom, text=text))
    allowed = Effect(EffectKind.PERMISSION, targets=subject, restrictions=tuple(permissions), text=text)
    look = stream.mark()
    if whom is None and stream.accept(".") and stream.accept_phrase("ward abilities of those creatures don't trigger"):
        # Nowhere to Run's second sentence, about the same creatures.
        quiet = "can't trigger ward"
        ban = Restriction(act=Act.WARD_TRIGGERS, subject=subject, text=quiet)
        return Effect(
            EffectKind.SEQUENCE,
            children=(allowed, Effect(EffectKind.RESTRICTION, targets=subject, restrictions=(ban,), text=quiet)),
            text=text,
        )
    stream.reset(look)
    return allowed


@clause("as-though-flash")
def _as_though_flash(stream: Stream) -> Effect | None:
    """"You may cast spells as though they had flash." (CR 113.6, CR 307.1).

    A *permission*, not a prohibition with a "not" in front - which is why it
    needs its own layer in the engine. The rules are maximally restrictive by
    default, so without something that says "yes" these cards do nothing at
    all.
    """
    from ..rules.cr500_turn_structure.restrictions import Act, Restriction

    mark = stream.mark()
    players, _ = parse_player_filter(stream)
    if players is None:
        stream.reset(mark)
        return None
    if not stream.accept("may"):
        stream.reset(mark)
        return None
    if not stream.accept("cast", "play"):
        stream.reset(mark)
        return None

    spec = parse_object_filter(stream)
    if spec is None:
        stream.reset(mark)
        return None

    # "You may cast spells *this turn* as though they had flash" puts the
    # duration in the middle of the sentence; the more usual wording puts it
    # at the end. Reading it in both places costs one line and covers both.
    duration = _duration(stream)

    if not (
        stream.accept_phrase("as though they had flash")
        or stream.accept_phrase("as though it had flash")
        or stream.accept_phrase("as though they had flash this turn")
    ):
        stream.reset(mark)
        return None

    # "Spells" as a noun phrase implies the stack, which is where a spell
    # lives - but a permission about *casting* is asked while the card is
    # still in hand. Keeping the zone here made the permission match nothing
    # and the card do nothing.
    castable = replace(spec, zones=frozenset())

    if duration is Duration.PERMANENT:
        duration = _duration(stream)
    return Effect(
        EffectKind.PERMISSION,
        targets=castable,
        players=players,
        duration=duration,
        restrictions=(
            Restriction(
                act=Act.CAST_AS_THOUGH_FLASH,
                subject=castable,
                players=players,
                text="cast as though it had flash",
            ),
        ),
        text="may cast as though it had flash",
    )


@clause("you-may")
def _you_may(stream: Stream) -> Effect | None:
    """"You may draw a card", "Its controller may search their library".

    The chooser is whoever the sentence names. Hardcoding "you" meant that
    every card handing an *opponent* a choice - Path to Exile among them -
    had no clause at all, and the option silently belonged to the wrong
    player wherever it did parse.
    """
    mark = stream.mark()
    players, targeted = parse_player_filter(stream)
    if players is None:
        stream.reset(mark)
        return None
    if not stream.accept("may"):
        stream.reset(mark)
        return None
    if not targeted:
        return _may_after(stream, mark, players)
    if players.scope not in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT):
        stream.reset(mark)
        return None
    offer = _may_after(stream, mark, PlayerFilter(PlayerScope.CHOSEN_PLAYER))
    if offer is None:
        return None
    chosen = Effect(EffectKind.NOTHING, players=players, is_targeted=True, text="choose target")
    return Effect(EffectKind.SEQUENCE, children=(chosen, offer), text="may")


def _pays_nothing_or_more(effect: Effect) -> bool:
    return any(
        part.amount.kind is ValueKind.CHOSEN_AS_PAID and part.amount.constant == 0
        for part in effect.pay_cost.components
    )


#: On an ``OPTIONAL`` for a player other than you: "that player may *have you
#: draw a card*". They choose, and the ability's controller carries it out.
_HAVE = "have"


def _may_after(stream: Stream, mark: int, players: PlayerFilter) -> Effect | None:
    """What ``players`` may do, after "may"."""
    # "You may have this creature deal 1 damage to target player", "you may
    # have it fight target creature", "you may have target player mill X
    # cards": the controller chooses whether the named object or player does
    # it (CR 608.2d), and what is done is the plain sentence, with the bare
    # verb the clauses already read.
    if stream.at("have"):
        causative = stream.mark()
        stream.next()
        inner = parse_effect(stream)
        if inner is not None:
            return Effect(
                EffectKind.OPTIONAL,
                children=(inner,),
                players=players,
                keywords=() if players.scope is PlayerScope.YOU else (_HAVE,),
                text="may have",
            )
        stream.reset(causative)
    body = stream.mark()
    inner = parse_effect(stream)
    if inner is None:
        stream.reset(mark)
        return None
    if inner.kind is EffectKind.PAY_COST and _pays_nothing_or_more(inner):
        # "You may pay any amount of {E}": not paying is paying none of it.
        return replace(inner, players=players)
    if players.scope is not PlayerScope.YOU and any(
        token.lower in ("you", "your", "yours", "you've", "you're")
        for token in stream.tokens[body : stream.mark()]
    ):
        # The engine carries out another player's "may" with that player as
        # its "you" (CR 608.2d) - which is what the sentence's own subject-
        # less verbs and "their" mean. A "you" inside it is the ability's
        # controller, a second player the IR cannot tell apart from the
        # first, so the sentence is refused rather than handed to the wrong
        # one.
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.OPTIONAL, children=(inner,), players=players, text="may"
    )


@clause("if-it-happened")
def _if_it_happened(stream: Stream) -> Effect | None:
    """"If a card is exiled this way, ...", "If a creature dies this way, ...".

    "If you do" (CR 608.2c) written about the *object* the preceding
    effect acted on rather than about the player's choice. "This way" is the
    giveaway: it refers back to what just happened, which the resolution
    already remembers, so the condition is whether anything was acted on -
    and, when the subject names a kind of object ("if a *creature card* is
    exiled this way", "if you put an *artifact* onto the battlefield this
    way"), whether one of those was.

    The subject used to be skipped unread, up to "this way": "If you didn't
    put a card into your hand this way" read as its opposite, and Oviya's
    "If you put an artifact onto the battlefield this way" put counters on
    any creature. It is read now, or the sentence is not.

    Massimo, the Magician is the motivating card, and it is worth being exact
    about what it does: the second half *grants the creature an ability*.
    That grant comes from a resolving ability with no duration, so by
    CR 611.2b the creature keeps it after Massimo leaves - and only loses it
    by changing zones (CR 400.7).
    """
    from ..rules.kernel.query import Comparison, Condition, ConditionKind, NumericConstraint

    mark = stream.mark()
    if not stream.accept("if"):
        stream.reset(mark)
        return None

    you_did = _IF_YOU_THIS_WAY.get(stream.peek(1).lower) if stream.at("you") else None
    spec = _this_way_subject(stream)
    if spec is None or not stream.accept_phrase("this way"):
        stream.reset(mark)
        return None
    stream.skip_punct(",")

    body = _asked_sentence(stream, mark) or parse_effects(stream)
    if body is None:
        stream.reset(mark)
        return None
    children = tuple(body)
    if spec.count is not None:
        # "If eight or more cards were returned to your hand this way" (Long
        # Rest): how many of them there were.
        children = (
            Effect(
                EffectKind.CONDITIONAL,
                children=children,
                condition=Condition(
                    kind=ConditionKind.VALUE_COMPARE,
                    value=Value(
                        kind=ValueKind.COUNT,
                        filter=replace(spec, remembered=True, count=None, up_to=False, zones=frozenset()),
                    ),
                    constraint=NumericConstraint(Comparison.GE, spec.count),
                    text="if so many of them ...",
                ),
                text="if ... this way",
            ),
        )
    elif spec is not _ANYTHING:
        # This is about what the resolution acted on, so "a creature card"
        # is asked of those objects.
        children = (
            Effect(
                EffectKind.CONDITIONAL,
                children=children,
                condition=Condition(
                    kind=ConditionKind.REMEMBERED_MATCHES,
                    filter=replace(spec, remembered=True, count=None, up_to=False,
                                   zones=frozenset()),
                    text="if one of them is ...",
                ),
                text="if ... this way",
            ),
        )
    return Effect(
        EffectKind.IF_YOU_DO,
        children=children,
        condition=Condition(
            kind=ConditionKind.NEVER, text="if it happened this way"
        ),
        text=you_did or "if ... this way",
    )


#: A "this way" subject that names nothing narrower than what was acted on:
#: "if you revealed it", "if a card is put into exile".
_ANYTHING = ObjectFilter(zones=frozenset())

#: The verbs a "this way" subject is written with, active and passive.
_THIS_WAY_VERBS = frozenset({
    "put", "exiled", "exile", "discarded", "discard", "sacrificed", "sacrifice",
    "milled", "mill", "revealed", "reveal", "returned", "return", "destroyed",
    "destroy", "drawn", "draw",
})

#: Where it went, which the action already says.
_THIS_WAY_DESTINATIONS = (
    "into your hand", "into their hand", "into its owner's hand", "to your hand",
    "to its owner's hand", "onto the battlefield", "into exile", "into a graveyard",
    "into your graveyard", "into their graveyard",
)


def _this_way_subject(stream: Stream):
    """The subject of "if ... this way": "you exiled a nonland card", "a
    creature card is exiled", "it was returned". A filter on what was acted
    on, ``_ANYTHING`` for a pronoun or a bare "card", None if not read."""
    mark = stream.mark()
    if stream.accept("you"):
        # "you put an artifact onto the battlefield", "you discarded a card".
        if not _accept_this_way_verb(stream):
            stream.reset(mark)
            return None
        spec = _this_way_object(stream)
    else:
        # "a creature card is exiled", "it was returned", "at least one
        # Zombie card is milled", "a Werewolf is dealt damage".
        stream.accept_phrase("at least one")
        spec = ObjectFilter(zones=frozenset()) if stream.accept_phrase("that creature") else _this_way_object(stream)
        if spec is not None and stream.accept("dies", "die", "died"):
            # CR 700.4: put into a graveyard from the battlefield, which a
            # regenerated or an indestructible creature wasn't.
            if stream.at_phrase("this way"):
                return replace(spec, designated="died")
            stream.reset(mark)
            return None
        if spec is None or not stream.accept("is", "are", "was", "were"):
            stream.reset(mark)
            return None
        if stream.at("sacrificed"):
            # "If a Saproling was sacrificed this way" is about the cost
            # (Thallid Omnivore), which the resolution does not remember.
            stream.reset(mark)
            return None
        if stream.accept_phrase("dealt damage"):
            pass
        elif not _accept_this_way_verb(stream):
            stream.reset(mark)
            return None
    if spec is None:
        stream.reset(mark)
        return None
    for phrase in _THIS_WAY_DESTINATIONS:
        if stream.accept_phrase(phrase):
            break
    if not stream.at_phrase("this way"):
        stream.reset(mark)
        return None
    return spec


def _accept_this_way_verb(stream: Stream) -> bool:
    if stream.peek().lower in _THIS_WAY_VERBS:
        stream.next()
        return True
    return False


def _this_way_object(stream: Stream):
    """"it", "that card", "a card", "a creature card", "an instant or sorcery
    card": what was acted on, narrowed or not."""
    if stream.accept("it", "them") or stream.accept_phrase("that card"):
        return _ANYTHING
    spec = parse_object_filter(stream)
    if spec is None or spec.source_only or spec.remembered:
        return None
    if spec.count is not None and spec.count.is_constant and spec.count.constant > 1:
        return replace(spec, up_to=False, zones=frozenset())
    bare = replace(
        spec,
        count=None,
        up_to=False,
        zones=frozenset(),
        controller=ControllerRelation.ANY,
        owner=ControllerRelation.ANY,
    )
    if bare == _ANYTHING:
        return _ANYTHING
    if spec.controller is not ControllerRelation.ANY or spec.owner is not ControllerRelation.ANY:
        # "a creature you controlled": whose it was is a second question,
        # asked of an object that has left; not read.
        return None
    return bare


#: How "if you don't" may spell out the step it asks about: "you may put it
#: onto the battlefield. If you don't put the card onto the battlefield, ...".
_OFFERS_NAMED = (
    ("put", ("it", "the card", "that card"), ("into your hand", "onto the battlefield")),
    ("reveal", ("it", "the card", "that card"), ("",)),
    ("draw", ("a card",), ("",)),
)


def _names_the_offer(stream: Stream) -> bool:
    """The rest of "if you don't <do what was just offered>," read up to its
    comma. "If you *didn't* put a card into your hand this way" is not among
    them: another instruction stands between that and the offer."""
    mark = stream.mark()
    for verb, things, places in _OFFERS_NAMED:
        for thing in things:
            for place in places:
                if stream.accept_phrase(f"{verb} {thing} {place}".strip()):
                    stream.accept_phrase("this way")
                    if stream.at(","):
                        return True
                stream.reset(mark)
    if stream.accept_phrase("or can't make an exchange"):
        return True
    if stream.accept("sacrifice") and stream.at("a", "an"):
        spec = parse_object_filter(stream)
        if spec is not None and stream.at(","):
            return True
    stream.reset(mark)
    return False


#: An offer to several players at once: "if a player does" and "if no one does" ask about it.
ANYONE_MAY = "anyone may"


@clause("anyone-may")
def _anyone_may(stream: Stream) -> Effect | None:
    """"*Any player may* sacrifice a creature of their choice. If a player does, ..." (Brain Gorgers), "*any opponent may*
    have it deal 4 damage to them" (Vexing Devil): each of them in turn order is asked, as for "each player may"."""
    mark = stream.mark()
    who = "player" if stream.accept_phrase("any player may") else "opponent" if stream.accept_phrase("any opponent may") else ""
    from .nouns import A_RIGHT

    if not who or stream.peek().lower in A_RIGHT:
        stream.reset(mark)
        return None
    said = Stream.of(f"each {who} may").tokens
    offer = replace(stream, tokens=[*said, *stream.tokens[stream.mark() :]], pos=0)
    effect = parse_effect(offer)
    if effect is None or effect.kind is not EffectKind.OPTIONAL or offer.pos <= len(said):
        stream.reset(mark)
        return None
    if offer.at_phrase("for that player to"):
        stream.reset(mark)
        return None  # "may pay {2} for that player to ignore this effect" (Leonin Arbiter)
    words = " ".join(t.lower for t in offer.tokens[: offer.pos])
    stream.reset(stream.mark() + offer.pos - len(said))
    done = effect.children
    if len(done) == 1 and done[0].kind is EffectKind.DAMAGE and (" damage to them" in words or " damage to that player" in words):
        # "May have it deal 4 damage to *them*": to the one who chose so.
        done = (replace(done[0], targets=None, players=PlayerFilter(PlayerScope.THAT_PLAYER)),)
    elif "have" in effect.keywords:
        words = words.split(" have ", 1)[-1]
        if " them" in words or "that player" in words or " their " in words:
            stream.reset(mark)
            return None
    return replace(effect, children=done, text=ANYONE_MAY)


@clause("if-you-dont")
def _if_you_dont(stream: Stream) -> Effect | None:
    """"If you don't, <effect>." - the other half of an optional action.

    "If you do" has a negative twin: "You may sacrifice a
    creature. If you don't, draw a card." Only the positive form was read, so
    every card that punishes declining an option failed - and these are
    common, because "may ... if you don't" is how a drawback is written.
    """
    mark = stream.mark()
    if stream.offer_to_anyone and (stream.accept_phrase("if no one does") or stream.accept_phrase("if no player does")):
        stream.skip_punct(",")
        body = parse_effects(stream)
        if body is None:
            stream.reset(mark)
            return None
        return Effect(EffectKind.IF_YOU_DONT, children=tuple(body), text="if no one does")
    if not stream.accept("if"):
        stream.reset(mark)
        return None
    if not (
        stream.accept_phrase("you don't")
        or stream.accept_phrase("you do not")
        or stream.accept_phrase("they don't")
        or stream.accept_phrase("that player doesn't")
        or stream.accept_phrase("the player doesn't")
        or stream.accept_phrase("that player does not")
        or stream.accept_phrase("they do not")
    ):
        stream.reset(mark)
        return None
    if not stream.at(",") and not _names_the_offer(stream):
        # "If you don't control a Forest, ..." asks about something else.
        stream.reset(mark)
        return None
    stream.skip_punct(",")

    body = parse_effects(stream)
    if body is None:
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.IF_YOU_DONT,
        children=tuple(body),
        text="if you don't",
    )


_CANT = "can't"


@clause("if-you-cant")
def _if_you_cant(stream: Stream) -> Effect | None:
    """"Sacrifice a creature. *If you can't*, sacrifice this artifact" (Eldrazi Monument): ``_unless_it_can_be_done``
    puts it with the instruction before it."""
    if not stream.accept("if"):
        return None
    if not any(map(stream.accept_phrase, ("you can't", "they can't", "that player can't", "the player can't", "that opponent can't"))):
        return None
    if not stream.accept(","):
        return None
    body = parse_effects(stream)
    return None if body is None else Effect(EffectKind.IF_YOU_DONT, children=tuple(body), keywords=(_CANT,), text="if you can't")


#: What the engine can tell beforehand whether a player can do (``resolve.ts`` ``canBeDone``).
_TOLD_TO = frozenset({
    EffectKind.SACRIFICE, EffectKind.DISCARD, EffectKind.EXILE, EffectKind.RETURN_TO_HAND, EffectKind.MOVE_ZONE,
    EffectKind.PAY_COST, EffectKind.REMOVE_COUNTERS,
})


def _unless_it_can_be_done(effects: list[Effect]) -> list[Effect] | None:
    """An instruction and its "if you can't": either it can be done, or as much of it as can be is, and then the rest
    (CR 609.3). None where nothing before it says what can't be done."""
    from ..rules.kernel.query import Condition

    out: list[Effect] = []
    for effect in effects:
        if effect.kind is not EffectKind.IF_YOU_DONT or _CANT not in effect.keywords:
            out.append(effect)
            continue
        told = out.pop() if out else None
        if told is None or told.kind not in _TOLD_TO or told.condition.kind is not ConditionKind.ALWAYS:
            return None
        if told.is_targeted:
            if told.kind not in (EffectKind.SACRIFICE, EffectKind.DISCARD) or told.players is None:
                return None
            # "Target opponent sacrifices a creature. If they can't, ...": the target is one, whichever way it goes.
            out.append(Effect(EffectKind.NOTHING, players=told.players, is_targeted=True, text="target player"))
            told = replace(told, players=PlayerFilter(PlayerScope.CHOSEN_PLAYER), is_targeted=False)
        paid = told.kind is EffectKind.PAY_COST  # a payment is made in full or not at all (CR 118.3)
        out.append(Effect(
            EffectKind.CONDITIONAL,
            condition=Condition(kind=ConditionKind.CAN_BE_DONE, text="that can be done"),
            children=(told,),
            otherwise=effect.children if paid else (told, *effect.children),
            text=effect.text,
        ))
    return out


@clause("no-maximum-hand-size")
def _no_maximum_hand_size(stream: Stream) -> Effect | None:
    """"You have no maximum hand size." (CR 402.2)."""
    from ..rules.cr500_turn_structure.restrictions import Act, Restriction

    mark = stream.mark()
    players, _ = parse_player_filter(stream)
    if players is None:
        stream.reset(mark)
        return None
    if not stream.accept_phrase("have no maximum hand size") and not (
        stream.accept_phrase("has no maximum hand size")
    ):
        stream.reset(mark)
        return None
    stream.accept_phrase("for the rest of the game")  # how long it lasts anyway (CR 611.2a)
    return Effect(
        EffectKind.PERMISSION,
        players=players,
        restrictions=(
            Restriction(
                act=Act.DISCARD_TO_HAND_SIZE,
                players=players,
                text="skip the cleanup discard",
            ),
        ),
        text="no maximum hand size",
    )


@clause("additional-land")
def _additional_land(stream: Stream) -> Effect | None:
    """"You may play an additional land on each of your turns." (CR 305.2)."""
    mark = stream.mark()
    # The subject is optional: "You may play an additional land" reaches here
    # with "You may" already eaten by the general optional clause, so the
    # clause has to read from "play" as well as from the start.
    players, _ = parse_player_filter(stream)
    stream.accept("may")
    if not stream.accept("play"):
        stream.reset(mark)
        return None
    players = players or YOU

    amount = parse_value(stream) or Value.of(1)
    if not stream.accept("additional"):
        stream.reset(mark)
        return None
    if not stream.accept("land", "lands"):
        stream.reset(mark)
        return None
    # When the extra drop applies. "This turn" is the one-shot version -
    # Explore and its family - and the rest are the default anyway.
    stream.accept_phrase("on each of your turns")
    stream.accept_phrase("each turn")
    stream.accept_phrase("this turn")
    return Effect(
        EffectKind.EXTRA_LAND_DROP,
        players=players,
        amount=amount,
        text="an additional land drop",
    )


#: The text of an "if they do" / "if the player does" ``IF_YOU_DO``.
_IF_THEY_DO = "if they do"


def _offered_to_another_player(effects: list[Effect]) -> bool:
    """Whether the instruction before is one other player's "may" ("that
    player may pay {4}"), whose choice and payment the engines give that
    player (``_another_player_may``) - what "if they do" asks about. Not
    after "each opponent may": that choice isn't each player's yet. Nobody
    may choose what can't be done (CR 608.2d; ``canBeDone``, resolve.ts), so
    a choice made is a thing done. After "unless that player pays {2}" it
    asks about the payment, and after "that player sacrifices a creature"
    whether one was sacrificed (CR 608.2c)."""
    if not effects:
        return False
    before = effects[-1]
    if before.kind is EffectKind.SEQUENCE and len(before.children) == 2 and before.children[0].kind is EffectKind.NOTHING:
        before = before.children[1]  # "target opponent may ..."
    if before.kind not in _DONE_BY_SOMEBODY:
        return False
    players = before.players
    return players is not None and players.scope not in (
        PlayerScope.YOU,
        PlayerScope.EACH_PLAYER,
        PlayerScope.EACH_OPPONENT,
        PlayerScope.OPPONENT,
    )


#: What "if they do" can be about: a choice, a payment, or an instruction
#: the engine sees carried out or not (``ANNOUNCED_IF_DONE``, resolve.ts).
_DONE_BY_SOMEBODY = frozenset(
    {EffectKind.OPTIONAL, EffectKind.UNLESS_PAYS, EffectKind.SACRIFICE, EffectKind.DISCARD, EffectKind.GAIN_CONTROL}
)


_IF_ANYONE_DOES = "if a player does"


@clause("if-you-do")
def _if_you_do(stream: Stream) -> Effect | None:
    """"If you do, draw a card." and "When you do, draw a card."

    Both happen *because* the preceding action was taken, and not at all if
    it was not. "If" goes on with the same resolution (CR 608.2c); "when" is
    a reflexive triggered ability, put on the stack afterwards with targets
    of its own (CR 603.12).
    """
    mark = stream.mark()
    blocked = stream.blocked
    if stream.offer_to_anyone and (
        stream.accept_phrase("if a player does") or stream.accept_phrase("if an opponent does") or stream.accept_phrase("if they do")
    ):
        kind, text = EffectKind.IF_YOU_DO, _IF_ANYONE_DOES
    elif stream.accept_phrase("if you do") or (
        # "You may pay eight {E}. *If you pay*, ..." (Lightning Runner).
        stream.at_phrase("if you pay") and stream.peek(3).text == "," and stream.accept_phrase("if you pay")
    ):
        kind, text = EffectKind.IF_YOU_DO, "if you do"
    elif stream.offer_to_another_player and (
        stream.accept_phrase("if they do")
        or stream.accept_phrase("if the player does")
        or stream.accept_phrase("if that player does")
    ):
        # "That player may pay {1}{B}. If the player does, untap that
        # creature" (Dance of the Dead): whether the player offered the
        # choice took it (CR 608.2c-d). Only right after such an offer
        # (``_effect_run`` sets the flag, ``_offered_to_another_player``).
        kind, text = EffectKind.IF_YOU_DO, _IF_THEY_DO
    elif stream.accept_phrase("when you do"):
        kind, text = EffectKind.REFLEXIVE_TRIGGER, "when you do"
    else:
        return None
    other = None
    if stream.accept_phrase("or if"):
        # "If you do or if you control another Dinosaur, you gain 3 life"
        # (Armored Kincaller): either will do.
        other = parse_condition_text(stream)
        if other is None or not stream.at(",") or kind is not EffectKind.IF_YOU_DO:
            stream.reset(mark)
            return None
    stream.skip_punct(",")
    inner = parse_effects(stream)
    if inner is None:
        stream.reset(mark)
        if text == _IF_THEY_DO:
            # Unread as before, stuck where it was ("if the player does").
            stream.blocked = blocked
        return None
    if text == _IF_ANYONE_DOES and any(
        players is not None and players.scope is PlayerScope.REFERRED_PLAYER
        for effect in inner for node in effect.walk() for players in (node.players, getattr(node.amount, "players", None))
    ):
        stream.reset(mark)
        return None  # "deals damage to *that player*" (Sin Prodder): which of those who did
    if other is None:
        return Effect(kind, children=tuple(inner), text=text)
    if any(node.is_targeted for effect in inner for node in effect.walk()):
        # Two copies would ask for two sets of targets.
        stream.reset(mark)
        return None
    return Effect(
        kind,
        children=tuple(inner),
        otherwise=(Effect(EffectKind.CONDITIONAL, condition=other, children=tuple(inner), text="or if"),),
        text=text,
    )


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


#: The little steps that follow a search, in the order the card happens to
#: write them. Each maps to the zone the found card ends up in, or ``None``
#: for a step that is bookkeeping the engine already does.
#:
#: A loop rather than a fixed pair, because tutors combine these freely -
#: "reveal it, put it into your hand, then shuffle", "put that card onto the
#: battlefield tapped, then shuffle", "reveal that card and put it into your
#: hand" - and a rigid tail failed every ordering it had not been told about.
#: Path to Exile, Cultivate and most of the format's ramp died here.
_SEARCH_STEPS: tuple[tuple[str, "Zone | None"], ...] = (
    ("put that card onto the battlefield", Zone.BATTLEFIELD),
    ("put it onto the battlefield", Zone.BATTLEFIELD),
    ("put them onto the battlefield", Zone.BATTLEFIELD),
    ("put those cards onto the battlefield", Zone.BATTLEFIELD),
    ("put that card into your hand", Zone.HAND),
    ("put it into your hand", Zone.HAND),
    ("put them into your hand", Zone.HAND),
    ("put those cards into your hand", Zone.HAND),
    ("put that card into your graveyard", Zone.GRAVEYARD),
    ("put it into your graveyard", Zone.GRAVEYARD),
    ("put them into your graveyard", Zone.GRAVEYARD),
    # The tutors that leave the card on top (Vampiric Tutor, Worldly Tutor
    # and their cycles) always shuffle *first* and then put it on top; the
    # tail checks that order, because the other order would shuffle the card
    # away.
    ("put that card on top of your library", Zone.LIBRARY),
    ("put it on top of your library", Zone.LIBRARY),
    ("put that card on top", Zone.LIBRARY),
    ("put the card on top", Zone.LIBRARY),
    ("put it on top", Zone.LIBRARY),
    ("exile that card", Zone.EXILE),
    ("exile it", Zone.EXILE),
    ("exile them", Zone.EXILE),
    ("exile those cards", Zone.EXILE),
    ("put it into their graveyard", Zone.GRAVEYARD),
    ("put them into their graveyard", Zone.GRAVEYARD),
    ("put that card into their graveyard", Zone.GRAVEYARD),
    ("put those cards into their graveyard", Zone.GRAVEYARD),
    ("put it into their hand", Zone.HAND),
    ("put them into their hand", Zone.HAND),
    ("put that card into their hand", Zone.HAND),
    ("put those cards into their hand", Zone.HAND),
    ("put those cards on top in any order", Zone.LIBRARY),
    ("put them on top in any order", Zone.LIBRARY),
    ("put those cards on top of your library in any order", Zone.LIBRARY),
    ("put them on top of your library in any order", Zone.LIBRARY),
    ("put them on top", Zone.LIBRARY),
    ("put those cards on top", Zone.LIBRARY),
    # CR 701.23e: revealing is part of the instruction but changes nothing
    # about where the card goes; the engine emits no reveal for a search.
    ("reveal that card", None),
    ("reveal those cards", None),
    ("reveal it", None),
    ("reveal them", None),
    # The shuffle every search ends with (CR 701.23) - the executor does it.
    ("shuffle your library", None),
    ("shuffle their library", None),
    ("shuffle", None),
)

#: "Put one onto the battlefield tapped and the other into your hand"
#: (Cultivate), "put two of them onto the battlefield tapped and the rest into
#: your hand", "put one into your hand and the other into your graveyard":
#: where the first of the cards found go, and where the rest do.
_SPLIT_PLACES: tuple[tuple[str, "Zone"], ...] = (
    ("onto the battlefield", Zone.BATTLEFIELD),
    ("into your hand", Zone.HAND),
    ("into your graveyard", Zone.GRAVEYARD),
)
_SPLIT_REST = {Zone.HAND: "other to hand", Zone.GRAVEYARD: "other to graveyard", Zone.BATTLEFIELD: "other to battlefield"}


@dataclass
class _Found:
    """Where a search puts what it finds (``_search_tail``)."""

    destination: Zone | None = None
    #: "put it onto the battlefield tapped" (CR 614.1c)
    tapped: bool = False
    #: For a split: how many go to the destination, and where the rest go.
    first: int = 0
    rest: Zone | None = None
    #: "... onto the battlefield under your control"
    yours: bool = False
    shuffled: bool = False
    counters: tuple[Value, str] | None = None
    #: "... onto the battlefield attached to that creature" (``_attached_to``)
    onto: Effect | None = None


def _third_person(phrase: str) -> str:
    """A search step as written when another player searches: "target player
    searches their library ..., then shuffles and puts that card on top"
    (Varragoth). The verb takes an s and "your" becomes "their"."""
    words = phrase.split()
    verb = words[0]
    if verb in ("put", "shuffle", "exile", "reveal"):
        words[0] = verb + "s"
    return " ".join("their" if w == "your" else w for w in words)


def _search_split(stream: Stream) -> tuple[int, Zone, bool, Zone] | None:
    """"put one (of them) onto the battlefield tapped and the other into your
    hand": how many go first, where, tapped or not, and where the rest go."""
    mark = stream.mark()
    if stream.accept("put", "puts"):
        number = {"one": 1, "two": 2}.get(stream.next().lower)
        for words in ("of them", "of those cards"):
            stream.accept_phrase(words)
        places = []
        tapped = False
        for lead in ("", "and the"):
            if lead and not (stream.accept_phrase(lead) and stream.accept("other", "rest")):
                break
            place = next((zone for words, zone in _SPLIT_PLACES if stream.accept_phrase(words)), None)
            if place is None:
                break
            places.append(place)
            if place is Zone.BATTLEFIELD and stream.accept("tapped"):
                if lead:
                    break
                tapped = True
        if number and len(places) == 2 and places[0] is not places[1] and not stream.at("tapped", "attached", "under", "with"):
            return number, places[0], tapped, places[1]
    stream.reset(mark)
    return None


def _search_tail(stream: Stream) -> _Found | None:
    """Where a search puts what it finds, whether it arrives tapped, whether
    the found cards are split between two places, and the counters it arrives
    with.

    With no step that says where (``destination`` is None) the cards found stay
    in the library, and the sentences that follow move them: "Search your
    library for a card. If ..., put it onto the battlefield. Otherwise, ...".
    ``None`` when the steps are in an order the executor would not follow: a
    card put on top and *then* shuffled is not on top.

    Only steps whose meaning is carried are read. "Discard a card at random",
    "pay 2 life", "put the rest into your graveyard" were once consumed here
    and dropped, which turned Gamble into a free Demonic Tutor; the tail now
    stops at them and they must be read as effects of their own.
    """
    found = _Found()
    while True:
        before = stream.mark()
        if found.destination is None and stream.accept("."):
            # "... for up to three basic land cards and reveal them. Put two of
            # them onto the battlefield tapped and the other into your hand."
            stream.accept("then")
            split = _search_split(stream)
            if split is None:
                stream.reset(before)
                return found
            found.first, found.destination, found.tapped, found.rest = split
            continue
        stream.skip_punct(",")
        stream.accept("then", "and")
        stream.skip_punct(",")

        split = _search_split(stream) if found.destination is None else None
        if split is not None:
            found.first, found.destination, found.tapped, found.rest = split
            continue
        for phrase, zone in _SEARCH_STEPS:
            if not (stream.accept_phrase(phrase) or stream.accept_phrase(_third_person(phrase))):
                continue
            if zone is not None:
                if zone is Zone.LIBRARY and not found.shuffled:
                    return None
                if zone is Zone.LIBRARY:
                    stream.accept_phrase("in any order")
                found.destination = zone
            if phrase.startswith("shuffle"):
                if found.destination is Zone.LIBRARY:
                    return None
                found.shuffled = True
            # "put it onto the battlefield tapped" - how it arrives (CR
            # 614.1c), a word after the step rather than a step of its own.
            if zone is Zone.BATTLEFIELD:
                if stream.accept("tapped"):
                    found.tapped = True
                if stream.accept_phrase("under your control"):
                    found.yours = True
                found.counters = _with_counters_on_it(stream)
                found.onto = _attached_to(stream)
            break
        else:
            stream.reset(before)
            return found


#: What a group of cards must be together (``ObjectFilter.together``).
_TOGETHER = (
    ("with different names", "different names"),
    ("that have different names", "different names"),
    ("that each have different names", "different names"),
    ("with different powers", "different powers"),
    ("with different mana values", "different mana values"),
    ("that share a land type", "share a land type"),
    ("that share a creature type", "share a creature type"),
)


def _cards_sought(stream: Stream) -> ObjectFilter | None:
    """What a search looks for: "a card", "a Forest card and a Plains card",
    "an instant card or a card with flash", "up to two basic land cards and/or
    Gate cards", "up to four land cards with different names"."""
    spec = parse_object_filter(stream)
    if spec is None:
        return None
    kinds = [spec]
    joined = ""
    while True:
        look = stream.mark()
        comma = stream.accept(",")
        word = ("and" if stream.accept("and") else "") + ("or" if stream.accept("or") else "")
        if not (comma or word):
            break
        start = stream.mark()
        named = _known_card_name(stream) if kinds[-1].named and word else None
        if named is not None and named[0]:
            # "a card named Festering Newt or Bubbling Cauldron"
            stream.reset(named[1])
            other = replace(kinds[-1], named=(named[0],))
        else:
            stream.reset(start)
            other = parse_object_filter(stream)
            words = [t.lower for t in stream.tokens[start:stream.mark()]]
            if other is None or not {"card", "cards"} & set(words) or other.up_to:
                stream.reset(look)
                break
        kinds.append(other)
        joined = word or joined
    if len(kinds) > 1:
        one = Value.of(1)
        if not joined:
            return None
        if joined == "or" and all(kind.count in (None, one) for kind in kinds) and spec.count == one:
            count, up_to, together = one, False, ""
        elif all(kind.count == one for kind in kinds) and not spec.up_to:
            # "a Forest card and a Plains card", "an Aura card and/or an
            # Equipment card": one card for each.
            count, up_to, together = Value.of(len(kinds)), joined == "andor", "one of each"
        elif joined in ("andor", "or") and all(kind.count is None for kind in kinds[1:]):
            count, up_to, together = spec.count, spec.up_to, ""
        else:
            return None
        spec = ObjectFilter(
            zones=spec.zones,
            any_of=tuple(replace(kind, count=None, up_to=False, zones=frozenset()) for kind in kinds),
            count=count,
            up_to=up_to,
            together=together,
        )
    for words, together in _TOGETHER:
        if stream.accept_phrase(words):
            if spec.together:
                return None
            spec = replace(spec, together=together)
            break
    look = stream.mark()
    if stream.accept_phrase("with total mana value"):
        total = parse_comparison(stream)
        if total is None:
            stream.reset(look)
        else:
            spec = replace(spec, total_mana_value=total)
    return spec


_SEARCHED_ZONES = {"graveyard": Zone.GRAVEYARD, "hand": Zone.HAND, "library": Zone.LIBRARY, "libraries": Zone.LIBRARY}


def _zones_searched(stream: Stream) -> tuple[PlayerFilter | None, bool, frozenset, bool] | None:
    """"your library", "your graveyard, hand, and/or library", "its
    controller's graveyard, hand, and library", "the graveyard, hand, and
    library of that spell's controller": whose zones if not the searching
    player's own, whether that player is a target, which zones, and whether
    the player says which of them to search ("and/or")."""
    whose, targeted, of_whom = None, False, False
    if not stream.accept("your", "their", "his", "her"):
        look = stream.mark()
        for owner in ("its", "that spell's", "that card's", "that creature's", "that permanent's"):
            for role, scope in (("controller's", PlayerScope.CONTROLLER_OF), ("owner's", PlayerScope.OWNER_OF)):
                if whose is None and stream.accept_phrase(f"{owner} {role}"):
                    whose = PlayerFilter(scope)
        if whose is None and stream.accept("the"):
            of_whom = True
        elif whose is None:
            whose, targeted = parse_player_filter(stream)
            if whose is None or whose.scope not in (
                PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT, PlayerScope.REFERRED_PLAYER
            ):
                stream.reset(look)
                if not stream.at("library", "libraries"):
                    return None
                whose, targeted = None, False
    zones = set()
    optional = False
    while True:
        zone = _SEARCHED_ZONES.get(stream.peek().lower)
        if zone is None or zone in zones:
            return None
        stream.next()
        zones.add(zone)
        look = stream.mark()
        stream.skip_punct(",")
        if stream.accept("and"):
            optional = stream.accept("or") or optional
        if stream.peek().lower not in _SEARCHED_ZONES:
            stream.reset(look)
            break
    if Zone.LIBRARY not in zones:
        return None
    if of_whom:
        if not stream.accept("of"):
            return None
        whose, targeted = parse_player_filter(stream)
        if whose is None:
            return None
    return whose, targeted, frozenset(zones), bool(optional)


@clause("searched-this-way")
def _searched_this_way(stream: Stream) -> Effect | None:
    """"If you search your library this way, shuffle.": the search does it
    (CR 701.23), if the library was one of the zones the player searched."""
    if stream.accept_phrase("if you search your library this way") or stream.accept_phrase(
        "if you searched your library this way"
    ):
        stream.skip_punct(",")
        if stream.accept("shuffle") and stream.at("."):
            return Effect(EffectKind.NOTHING, text="the search shuffles")
    return None


@clause("search")
def _search(stream: Stream) -> Effect | None:
    """"Search your library for a basic land card, put it onto the battlefield"."""
    players, targeted = parse_player_filter(stream)
    if not stream.accept("search", "searches"):
        return None
    where = _zones_searched(stream)
    if where is None or not stream.accept("for"):
        return None
    whose, theirs, zones, optional = where
    if whose is not None and players not in (None, YOU):
        return None
    every = stream.at("all")
    spec = _cards_sought(stream)
    if spec is None:
        return None
    if len(zones) > 1:
        spec = replace(spec, zones=zones)
    if every:
        # "for all cards with that name": every one of them, but a player
        # needn't find those in a hidden zone (CR 701.23b).
        spec = replace(spec, up_to=True)
    if spec.count is not None and spec.count.kind is ValueKind.X:
        # "... for up to X basic land cards, where X is the number of lands
        # you control, put them onto the battlefield tapped": said before the
        # sentence is over, so it is filled in here.
        look = stream.mark()
        stream.skip_punct(",")
        defined = _where_x_is(stream)
        if defined is None:
            stream.reset(look)
        else:
            spec = replace(spec, count=defined.amount)

    found = _search_tail(stream)
    if found is None:
        return None
    if found.rest is not None and spec.count not in (Value.of(2), Value.of(3)):
        return None

    keywords: tuple[str, ...] = ()
    if every:
        keywords += ("all",)
    if whose is not None:
        # "Search target opponent's graveyard, hand, and library": you search
        # that player's zones, and the text says who shuffles.
        players, targeted = whose, theirs
        keywords += ("you search",)
    if optional:
        keywords += ("and/or library",)
    if found.tapped and found.destination is Zone.BATTLEFIELD:
        # Carried the same way every other put-onto-the-battlefield carries
        # it, so the executor has one thing to look for (CR 614.1c).
        keywords += ("tapped",)
    if found.rest is not None:
        keywords += (_SPLIT_REST[found.rest], *(("first two",) if found.first == 2 else ()))
    if found.yours:
        keywords += ("under your control",)
    if found.onto is not None:
        keywords += (ATTACHED_TO,)
    if found.destination is None:
        keywords += ("stays",)
    if not found.shuffled and whose is None and _shuffles_later(stream):
        # The text shuffles after the rest of what it does (Gamble).
        keywords += ("not shuffled yet",)
    return Effect(
        EffectKind.SEARCH_LIBRARY,
        players=players or YOU,
        # "Target player searches their library" (Varragoth, Fertilid): the
        # player is a target (CR 115.1); dropped, nobody was targeted.
        is_targeted=targeted,
        targets=spec,
        zone=found.destination if found.destination is not None else Zone.LIBRARY,
        # "Up to two basic land cards" finds up to two: the count is the
        # filter's, and "a card" is one. "Any number of" has no count; the
        # executor reads that off the filter (``chosen_count``).
        amount=spec.count if spec.count is not None else Value.of(1),
        # "... onto the battlefield with two +1/+1 counters on it" (CR 122.6)
        **({"amount2": found.counters[0], "counter_type": found.counters[1]} if found.counters else {}),
        children=(found.onto,) if found.onto is not None else (),
        keywords=keywords,
        text="search library",
    )


#: "If *you* sacrificed a creature this way": ``_if_this_way`` marks it, for what every player was told to do.
_IF_YOU_THIS_WAY = {"sacrificed": "if you sacrificed it this way", "discarded": "if you discarded it this way"}


def _if_it_was_yours(effects: list[Effect]) -> list[Effect]:
    """"*Each player* sacrifices a creature. If *you* sacrificed a creature this way, you may ..." (Rise of the
    Witch-king): not if only an opponent did."""
    from ..rules.kernel.query import Condition

    out = list(effects)
    for i, (before, asked) in enumerate(zip(effects, effects[1:]), 1):
        if asked.text not in _IF_YOU_THIS_WAY.values() or before.players is None or before.players.scope is not PlayerScope.EACH_PLAYER:
            continue
        sacrificed = before.kind is EffectKind.SACRIFICE
        if not sacrificed and before.kind is not EffectKind.DISCARD:
            continue
        inner = asked.children
        described = ObjectFilter(zones=frozenset())
        if len(inner) == 1 and inner[0].kind is EffectKind.CONDITIONAL and inner[0].condition.kind is ConditionKind.REMEMBERED_MATCHES:
            described, inner = inner[0].condition.filter, inner[0].children
        yours = {"controller" if sacrificed else "owner": ControllerRelation.YOU}
        condition = Condition(
            kind=ConditionKind.REMEMBERED_MATCHES, filter=replace(described, remembered=True, zones=frozenset(), **yours), text=asked.text,
        )
        out[i] = Effect(EffectKind.CONDITIONAL, condition=condition, children=inner, text=asked.text)
    return out


def _one_shuffle(effects: list[Effect]) -> list[Effect]:
    """"Search your library for a card .... Otherwise, put that card into your
    hand. *Then shuffle.*" (Ruin in Their Wake): the search reads as far as
    its branch and can't see the shuffle that is to come."""
    last = effects[-1]
    if last.kind is not EffectKind.SHUFFLE:
        return effects
    if last.players is not None and last.players.this_way == "did":
        # "Then each player who searched a library this way shuffles" (Tempt with Discovery): a search ends with a
        # shuffle unless told to wait, and those who searched are not all asked by one instruction.
        return effects[:-1]

    def waits(effect: Effect) -> Effect:
        children = tuple(map(waits, effect.children))
        if effect.kind is EffectKind.SEARCH_LIBRARY and "stays" in effect.keywords and effect.players == last.players:
            effect = replace(effect, keywords=(*effect.keywords, *({"not shuffled yet"} - set(effect.keywords))))
        return replace(effect, children=children) if children != effect.children else effect

    return [*map(waits, effects[:-1]), last]


def _shuffles_later(stream: Stream) -> bool:
    """Whether a "then shuffle" of the text is still to come."""
    words = [t.lower for t in stream.tokens[stream.mark():]]
    if "shuffle" not in words:
        return False
    at = words.index("shuffle")
    return words[max(0, at - 3) : at] != ["this", "way", ","] and words[at + 1 : at + 2] in ([], ["."], [","])


# ---------------------------------------------------------------------------
# MTG Arena's conjure and seek (see rules/cr700_additional_rules/digital_mechanics)
# ---------------------------------------------------------------------------


@clause("conjure")
def _conjure(stream: Stream) -> Effect | None:
    """"Conjure a card named Lightning Bolt into your hand", "conjure four
    cards named Volcanic Geyser into your library, then shuffle", "conjure a
    duplicate of it onto the battlefield", "conjure a card named this ...".

    The name is everything between "named" and the destination, as printed -
    the engine looks it up when the effect happens. Only the destinations the
    engine can place a card in are read; "into the top five cards of your
    library at random", "onto the battlefield attached to ...", and a library
    with no position and no shuffle after it are left unread.
    """
    mark = stream.mark()
    stream.accept("you")
    if not stream.accept("conjure"):
        stream.reset(mark)
        return None

    amount = _conjure_count(stream)
    if amount is None:
        stream.reset(mark)
        return None

    card_name = ""
    targets = None
    keywords: list[str] = []
    if stream.accept("duplicate", "duplicates"):
        if not stream.accept("of"):
            stream.reset(mark)
            return None
        start = stream.mark()
        targets, targeted = parse_target(stream)
        if targets is None or targets.includes_players or targets.count is not None:
            stream.reset(mark)
            return None
        if not _conjure_source_ok(stream, start, targets):
            stream.reset(mark)
            return None
        keywords.append("duplicate")
    elif stream.accept("card", "cards"):
        if not stream.accept("named"):
            stream.reset(mark)
            return None
        if stream.accept("this"):
            # Normalisation wrote the card's own name as "this": a card with
            # this card's name, which is this card's own definition.
            targets, targeted = SELF, False
        else:
            card_name = _conjured_name(stream)
            if not card_name:
                stream.reset(mark)
                return None
            targeted = False
    else:
        stream.reset(mark)
        return None

    destination = _conjure_destination(stream)
    if destination is None:
        stream.reset(mark)
        return None
    zone, tapped, from_top = destination
    if tapped:
        keywords.append("tapped")
    if card_name:
        from ..rules.cr700_additional_rules.digital_mechanics import named

        keywords.append(named(card_name))
    return Effect(
        EffectKind.CONJURE,
        players=YOU,
        targets=targets,
        is_targeted=targeted,
        zone=zone,
        amount=amount,
        amount2=Value.of(from_top),
        keywords=tuple(keywords),
        text="conjure",
    )


def _conjure_count(stream: Stream) -> Value | None:
    number = stream.accept_number()
    if number is not None:
        return Value.of(number)
    if stream.accept("X"):
        return Value(kind=ValueKind.X)
    return None


def _conjure_source_ok(stream: Stream, start: int, spec: ObjectFilter) -> bool:
    """A duplicate of a card elsewhere must name whose zone it is in."""
    from ..rules.kernel.query import ControllerRelation

    words = [token.lower for token in stream.tokens[start : stream.mark()]]
    if "random" in words:
        return False
    offboard = spec.zones and Zone.BATTLEFIELD not in spec.zones
    if offboard and "in" in words:
        # "a duplicate of target card in an opponent's graveyard" is read with
        # the opponent; "in your graveyard" loses its "your" in the noun
        # reader, so only the opponent form is trusted.
        return spec.controller is ControllerRelation.OPPONENT or spec.owner is not ControllerRelation.ANY
    return True


#: What may follow a conjured card's name.
_CONJURE_DESTINATIONS = (
    ("onto the battlefield tapped", Zone.BATTLEFIELD, True),
    ("onto the battlefield", Zone.BATTLEFIELD, False),
    ("into your hand", Zone.HAND, False),
    ("into your graveyard", Zone.GRAVEYARD, False),
    ("into your library", Zone.LIBRARY, False),
    ("into exile", Zone.EXILE, False),
    ("on top of your library", Zone.LIBRARY, False),
)


def _at_conjure_destination(stream: Stream) -> bool:
    return any(stream.at_phrase(phrase) for phrase, _, _ in _CONJURE_DESTINATIONS)


def _conjured_name(stream: Stream) -> str:
    """The printed name after "named", up to the destination.

    A name starts with a capital and runs to the first word that begins a
    destination; commas and apostrophes are part of names ("Fblthp, the
    Lost"). Nothing is guessed: no destination, no name.
    """
    words: list[str] = []
    first = stream.peek()
    if first.kind is not TokenKind.WORD or not first.text[:1].isupper():
        return ""
    while not stream.done:
        if words and _at_conjure_destination(stream):
            break
        token = stream.peek()
        if token.text in (".", ";", '"'):
            return ""
        words.append(token.text)
        stream.next()
        if len(words) > 10:
            return ""
    if stream.done:
        return ""
    name = ""
    for word in words:
        if word == ",":
            name += ","
        elif not name:
            name = word
        else:
            name += " " + word
    return name


def _conjure_destination(stream: Stream):
    """(zone, tapped, position from the top) - or ``None``."""
    for phrase, zone, tapped in _CONJURE_DESTINATIONS:
        if not stream.accept_phrase(phrase):
            continue
        if zone is Zone.BATTLEFIELD and stream.at("attached", "and", "under"):
            if stream.at_phrase("and attacking") or stream.at("attached", "under"):
                return None
        if phrase == "on top of your library":
            return zone, False, 1
        if zone is Zone.LIBRARY:
            ordinal = stream.peek().lower
            from .tokens import ORDINALS

            if ordinal in ORDINALS and stream.peek(1).lower == "from":
                stream.next()
                if not stream.accept_phrase("from the top"):
                    return None
                return zone, False, ORDINALS[ordinal]
            # No position: only a library about to be shuffled is fine.
            look = stream.mark()
            stream.skip_punct(",", ".")
            stream.accept("then")
            shuffled = stream.accept("shuffle")
            stream.reset(look)
            if not shuffled:
                return None
            return zone, False, 0
        return zone, tapped, 0
    return None


@clause("seek")
def _seek(stream: Stream) -> Effect | None:
    """"Seek a land card", "seek two nonland cards", "seek a land card and a
    nonland card", "seek that many nonland cards".

    Only from your own library, which is the only kind printed without a
    subject; "seek ... from among the top ten cards" is a different pool and
    is left unread.
    """
    mark = stream.mark()
    stream.accept("you")
    if not stream.accept("seek"):
        stream.reset(mark)
        return None

    seeks = []
    while True:
        one = _one_seek(stream)
        if one is None:
            stream.reset(mark)
            return None
        seeks.append(one)
        look = stream.mark()
        if stream.accept("and") and stream.peek().kind is TokenKind.NUMBER:
            continue
        stream.reset(look)
        break
    if len(seeks) == 1:
        return seeks[0]
    return Effect(EffectKind.SEQUENCE, children=tuple(seeks), text="seek")


def _one_seek(stream: Stream) -> Effect | None:
    start = stream.mark()
    # "seeks that many nonland cards" counts whatever the sentence before did
    # ("discards all the cards in their hand"), which no value here can name.
    amount = _conjure_count(stream)
    if amount is None:
        stream.reset(start)
        return None
    noun_start = stream.mark()
    # "a land card *and a nonland card*" is two seeks; the noun reader would
    # read both as one filter (a card that is land and nonland), so it is
    # given only the words up to the second count.
    end = noun_start
    while end < len(stream.tokens) and stream.tokens[end].text not in (".", ";"):
        if (
            stream.tokens[end].lower == "and"
            and end + 1 < len(stream.tokens)
            and stream.tokens[end + 1].kind is TokenKind.NUMBER
        ):
            break
        end += 1
    sub = Stream(stream.tokens[:end], pos=noun_start)
    spec = parse_object_filter(sub)
    if spec is None:
        stream.reset(start)
        return None
    stream.reset(sub.mark())
    words = [t.lower for t in stream.tokens[noun_start : stream.mark()]]
    if "card" not in words and "cards" not in words:
        stream.reset(start)
        return None
    if (
        spec.count is not None
        or spec.remembered
        or spec.source_only
        or spec.zones not in (frozenset(), ObjectFilter().zones)
        or spec.controller is not ObjectFilter().controller
        or spec.owner is not ObjectFilter().owner
        or any(w in ("permanent", "permanents") for w in words)
    ):
        # A zone, owner or controller of its own is a different pool; and
        # "permanent card" is read as a card of any type by the noun reader.
        stream.reset(start)
        return None
    return Effect(
        EffectKind.SEEK,
        players=YOU,
        targets=replace(spec, zones=frozenset({Zone.LIBRARY})),
        amount=amount,
        zone=Zone.HAND,
        text="seek",
    )


@clause("return-from-graveyard")
def _return_from_graveyard(stream: Stream) -> Effect | None:
    """"Return target creature card from your graveyard to the battlefield."."""
    if not stream.accept("return", "returns"):
        return None
    targets, targeted = parse_target(stream)
    if targets is None:
        return None
    if not stream.accept("from"):
        return None
    origin = parse_zone(stream)
    if origin is None:
        return None
    if not stream.accept("to"):
        return None
    destination = parse_zone(stream)
    if destination is None:
        if stream.accept_phrase("its owner's hand") or stream.accept_phrase(
            "your hand"
        ):
            destination = Zone.HAND
        else:
            return None
    kind = (
        EffectKind.PUT_ONTO_BATTLEFIELD
        if destination is Zone.BATTLEFIELD
        else EffectKind.MOVE_ZONE
    )
    # "Return all land cards from your graveyard to the battlefield *tapped*."
    # The put-onto-the-battlefield clause already read this tail and this one
    # did not, so mass reanimation arrived untapped and ready to attack.
    tapped = ("tapped", *_and_attacking(stream)) if stream.accept("tapped") else ()
    owners = _under_control(stream) == "owner"
    if targets.source_only:
        # "Return this card from your graveyard to your hand" looks for the
        # card where the sentence says it is. Left on the battlefield, the
        # filter never found it and Eternal Dragon's ability did nothing; and
        # a card exiled in response must not come back from exile.
        targets = replace(targets, zones=frozenset({origin}))
    return Effect(
        kind,
        targets=targets,
        from_zone=origin,
        zone=destination,
        is_targeted=targeted,
        keywords=tapped,
        under_owners_control=owners and destination is Zone.BATTLEFIELD,
        text="return from a zone",
    )


@clause("put-onto-battlefield")
def _put_onto_battlefield(stream: Stream) -> Effect | None:
    """"Put target creature card from your graveyard onto the battlefield."."""
    mark = stream.mark()
    # "*Each player* puts all cards they exiled this way onto the
    # battlefield" - the putter need not be you, and reading it as you turns
    # a symmetrical effect into a one-sided one.
    who, _ = parse_player_filter(stream)
    if not stream.accept("put", "puts"):
        stream.reset(mark)
        return None
    targets, targeted = parse_target(stream)
    if targets is None:
        return None
    origin = None
    if stream.accept("from"):
        origin = parse_zone(stream)
        if origin is None:
            return None
    if not stream.accept_phrase("onto the battlefield"):
        return None
    tapped = ("tapped", *_and_attacking(stream)) if stream.accept("tapped") else ()
    owners = _under_control(stream) == "owner"
    if not tapped and stream.accept("tapped"):
        # "... under your control tapped and attacking" (Chorale of the Void)
        tapped = ("tapped", *_and_attacking(stream))
    return Effect(
        EffectKind.PUT_ONTO_BATTLEFIELD,
        targets=targets,
        players=who if who is not None and who.scope is not PlayerScope.YOU else None,
        from_zone=origin,
        zone=Zone.BATTLEFIELD,
        is_targeted=targeted,
        under_owners_control=owners,
        keywords=tapped,
        text="put onto the battlefield",
    )


@clause("exile-until")
def _exile_until(stream: Stream) -> Effect | None:
    """"Exile target creature until this creature leaves the battlefield."

    The "until" half is what makes it a temporary answer rather than removal,
    and dropping it would turn every flicker-removal creature into a Swords to
    Plowshares.
    """
    if not stream.accept("exile", "exiles"):
        return None
    targets, targeted = parse_target(stream)
    if targets is None:
        return None
    if not stream.accept("until"):
        return None
    # "until this enchantment / artifact / creature / Equipment leaves the
    # battlefield" (Banishing Light, Portable Hole, Cast Out): any name for
    # the source itself.
    if not stream.accept("this"):
        return None
    stream.accept(*SELF_NOUNS)
    if not stream.accept_phrase("leaves the battlefield"):
        return None
    return Effect(
        EffectKind.EXILE,
        targets=targets,
        is_targeted=targeted,
        duration=Duration.WHILE_SOURCE_PERSISTS,
        text="exile until this leaves",
    )


# ---------------------------------------------------------------------------
# Static shapes: "as long as", "costs less", base P/T, requirements
# ---------------------------------------------------------------------------


@clause("as-long-as")
def _as_long_as(stream: Stream) -> Effect | None:
    """"As long as <condition>, <effect>." - a conditioned continuous effect.

    The condition is checked continuously rather than once, which is what
    separates it from a one-shot. It is attached to the effect rather than to
    the ability so that a sentence with two clauses keeps them independent.
    """
    from ..rules.kernel.query import ConditionKind as _Kind

    if not stream.accept_phrase("as long as"):
        return None
    condition = _condition(stream)
    if condition is None:
        return None
    stream.skip_punct(",")
    paired = condition.kind is _Kind.IS_PAIRED
    stream.pair_context = paired
    try:
        inner = parse_effects(stream)
    finally:
        stream.pair_context = False
    if inner is None:
        return None
    return Effect(
        EffectKind.CONDITIONAL,
        condition=condition,
        children=tuple(inner),
        duration=Duration.WHILE_SOURCE_PERSISTS,
        text="as long as",
    )


@clause("dies-this-turn-exiled")
def _dies_this_turn_exiled(stream: Stream) -> Effect | None:
    """"If that creature would die this turn, exile it instead." (Lava Coil),
    "If a creature dealt damage this way would die this turn, exile it
    instead." (Anger of the Gods), "If a creature would die this turn, exile
    it instead." (Flaying Tendrils).

    CR 614.1a: a replacement effect the resolving spell makes, lasting the
    turn. "Die" is going to a graveyard from the battlefield (CR 700.4).
    "That creature" and "dealt damage this way" are settled as it resolves;
    "a creature" is any creature that would die, whenever it arrived
    (CR 611.2c: it changes no object's characteristics or controller).
    """
    from ..rules.cr600_spells_and_abilities.cr614_replacement import ReplacementKind

    if not stream.accept("if"):
        return None
    if (
        stream.accept_phrase("that creature or planeswalker")
        or stream.accept_phrase("that creature")
        or stream.accept_phrase("that permanent")
        or stream.accept("it")
    ):
        spec = ObjectFilter(remembered=True)
    else:
        spec = parse_object_filter(stream)
        if spec is None or spec.source_only or spec.remembered:
            return None
        spec = replace(spec, count=None, up_to=False)
        if stream.accept_phrase("dealt damage this way"):
            spec = replace(spec, remembered=True, this_way="dealt damage")
    if not stream.accept_phrase("would die this turn"):
        return None
    stream.skip_punct(",")
    if not (stream.accept_phrase("exile it instead") or stream.accept_phrase("instead exile it")):
        return None
    return Effect(
        EffectKind.REPLACEMENT,
        replacement_kind=int(ReplacementKind.REDIRECT_ZONE_CHANGE),
        targets=spec,
        from_zone=Zone.BATTLEFIELD,
        event_zone=Zone.GRAVEYARD,
        zone=Zone.EXILE,
        duration=Duration.END_OF_TURN,
        text="if it would die this turn, exile it instead",
    )


@clause("leaves-exiled")
def _leaves_exiled(stream: Stream) -> Effect | None:
    """"If it would leave the battlefield, exile it instead of putting it
    anywhere else." (Whip of Erebos; CR 614.1a, as unearth's, CR 702.84a), and
    as an ability something gains, "If this land would leave the battlefield,
    ..." (Realmbreaker). It lasts as long as the permanent does: once it has
    left, it is a new object (CR 400.7)."""
    from ..rules.cr600_spells_and_abilities.cr614_replacement import ReplacementKind

    if not stream.accept("if"):
        return None
    if any(stream.accept_phrase(words) for words in ("this creature", "this permanent", "this land", "this")):
        spec = ObjectFilter(source_only=True)
    elif any(stream.accept_phrase(words) for words in ("that creature", "that permanent", "the creature", "it")):
        spec = ObjectFilter(remembered=True)
    else:
        return None
    if not stream.accept_phrase("would leave the battlefield"):
        return None
    stream.skip_punct(",")
    if not stream.accept_phrase("exile it instead of putting it anywhere else"):
        return None
    return Effect(
        EffectKind.REPLACEMENT,
        replacement_kind=int(ReplacementKind.REDIRECT_ZONE_CHANGE),
        targets=spec,
        from_zone=Zone.BATTLEFIELD,
        zone=Zone.EXILE,
        duration=Duration.PERMANENT,
        text="if it would leave the battlefield, exile it instead",
    )


#: The keyword of the marker ``_exiled_after_the_cast`` returns, for the run
#: it is in to put on the cast before it (``_fold_exile_after``).
_EXILE_AFTER = "exile-after"


@clause("exiled-after-the-cast")
def _exiled_after_the_cast(stream: Stream) -> Effect | None:
    """"You may cast target instant card from your graveyard ... If that spell
    would be put into your graveyard, exile it instead." (Torrential
    Gearhulk): CR 614.1a, about the one spell the instruction before it casts,
    wherever on the stack it leaves from (resolved, countered). It says
    nothing alone, so the run it stands in moves it onto that cast."""
    if not stream.accept("if"):
        return None
    if stream.accept_phrase("that spell") or stream.accept_phrase("a spell cast this way"):
        which = "spell"
    elif stream.accept_phrase("an instant or sorcery spell cast this way"):
        which = "instant or sorcery"
    else:
        return None
    if not (
        stream.accept_phrase("would be put into your graveyard")
        or stream.accept_phrase("would be put into a graveyard")
        or stream.accept_phrase("would be put into its owner's graveyard")
        or stream.accept_phrase("would be put into their graveyard")
    ):
        return None
    stream.accept_phrase("this turn")
    stream.skip_punct(",")
    if not (stream.accept_phrase("exile it instead") or stream.accept_phrase("instead exile it")):
        return None
    return Effect(EffectKind.NOTHING, exile_after=which, keywords=(_EXILE_AFTER,), text="exile it instead")


_CASTS = frozenset({EffectKind.CAST_WITHOUT_PAYING, EffectKind.PLAY_FROM_ZONE})


def _fold_exile_after(effects: list[Effect]) -> bool:
    """Put the marker's ``exile_after`` on the one cast in the instruction
    before it. False when there isn't exactly one: "that spell" is then some
    other spell."""
    marker = effects[-1]
    if len(effects) < 2:
        return False
    before = effects[-2]
    if sum(node.kind in _CASTS and not node.cast_a_copy for node in before.walk()) != 1:
        return False

    def mark(effect: Effect) -> Effect:
        if effect.kind in _CASTS:
            return replace(effect, exile_after=marker.exile_after)
        return replace(
            effect,
            children=tuple(mark(c) for c in effect.children),
            otherwise=tuple(mark(c) for c in effect.otherwise),
        )

    effects[-2:] = [mark(before)]
    return True


#: Words by which a later sentence speaks of the one before, or of what the
#: "if" asked about.
_HANGS_ON = frozenset(
    {
        "it", "its", "them", "that", "those", "they", "their", "way", "otherwise", "instead", "do", "does", "don't",
        "rest", "chosen", "exiled", "revealed", "if", "when", "whenever", "also", "additional", "repeat",
    }
)


def _asked_sentence(stream: Stream, asked_at: int) -> list[Effect] | None:
    """What "if ..., A. B." does only on a yes, where that is A alone and B
    speaks for itself: "If this spell was kicked, draw a card. This deals
    damage to target creature ..." (Fires of Victory). The cursor is left at
    the end of A's sentence. None where nothing follows, where B hangs on A
    ("That creature gains haste"), and for a trigger's own "if" (CR 603.4),
    which covers all of it."""
    if asked_at == stream.trigger_body:
        return None
    end, quoted = stream.mark(), False
    while end < len(stream.tokens) and (quoted or stream.tokens[end].text != "."):
        quoted ^= stream.tokens[end].text == '"'
        end += 1
    after = [token.lower for token in stream.tokens[end + 1 :] if token.kind is TokenKind.WORD]
    if after == ["then", "that", "player", "shuffles"]:
        # The player named before the "if" (Prophecy), unless A names one
        # itself: "search its controller's ... library for ..." (Deicide).
        asked = [token.lower.removesuffix("'s") for token in stream.tokens[asked_at:end]]
        if {"controller", "owner", "player", "opponent"} & set(asked):
            return None
    elif not after or after[0] == "otherwise" or not (_HANGS_ON.isdisjoint(after) or stream.at_phrase("you win the game .")):
        return None
    sentence = replace(stream, tokens=stream.tokens[: end + 1])
    body = parse_effects(sentence)
    if body is None or not sentence.done:
        return None
    stream.reset(end)
    return body


@clause("if-condition")
def _if_condition(stream: Stream) -> Effect | None:
    """"If <condition>, <effect>." - checked once, when this resolves."""
    asked_at = stream.mark()
    if not stream.accept("if"):
        return None
    condition = _condition(stream)
    if condition is None:
        return None
    stream.skip_punct(",")
    from ..rules.kernel.query import ConditionKind as _CK

    if condition.kind is _CK.WAS_KICKED and stream.at_phrase("it enters with"):
        stream.it_is_source = True
        try:
            inner = parse_effects(stream)
        finally:
            stream.it_is_source = False
        if inner is None:
            return None
        return Effect(EffectKind.CONDITIONAL, condition=condition, children=tuple(inner), text="if")
    if stream.at("instead"):
        # "If this has a luck counter on it, instead add one mana of any
        # color" (Gemstone Caverns): the same replacement, "instead" in front.
        look = stream.mark()
        stream.next()
        inner = parse_effects(stream)
        if inner is None:
            stream.reset(look)
            return None
        return Effect(
            EffectKind.CONDITIONAL,
            condition=condition,
            children=tuple(inner),
            keywords=("instead",),
            text="if ... instead",
        )
    instead = _instead_end(stream)
    if instead is not None:
        # "If this spell was kicked, draw three cards instead." The effect is
        # read up to "instead"; the run this sentence is in folds the
        # effect before it into the otherwise branch (``_fold_instead``).
        inner = _instead_body(stream.tokens[stream.mark() : instead])
        if inner is None:
            return None
        stream.reset(instead + 1)
        return Effect(
            EffectKind.CONDITIONAL,
            condition=condition,
            children=tuple(inner),
            keywords=("instead",),
            text="if ... instead",
        )
    inner = _asked_sentence(stream, asked_at) or parse_effects(stream)
    if inner is None:
        return None
    if condition.value is not None and condition.value.kind is ValueKind.DIE_ROLL_RESULT:
        # "If the result is 3 or less, you lose *that much* life": the result.
        inner = [_replace_x(e, condition.value, ValueKind.EVENT_AMOUNT) for e in inner]
    if any(e.kind is EffectKind.CONDITIONAL and e.otherwise and e.text == "if" and e.condition.kind is condition.kind for e in inner[1:]):
        # "If it was a creature card, A. If it was a land card, B. Otherwise,
        # C." (Misfortune Teller): C is for neither, which isn't read.
        return None
    return Effect(
        EffectKind.CONDITIONAL,
        condition=condition,
        children=tuple(inner),
        text="if",
    )


#: The text of the replacement "it deals 4 damage instead" stands for: the
#: damage before it with only the amount changed (``_same_damage_instead``).
_SAME_DAMAGE = "that damage, another amount"


#: "Create five of those tokens instead": the tokens before it, another number.
_SAME_TOKENS = "those tokens, another number"


def _same_tokens_instead(stream: Stream) -> Effect | None:
    """"create five of those tokens" before "instead" (Gather the Townsfolk,
    Safana): the tokens the instruction before made, another number. The
    whole stream or nothing."""
    mark = stream.mark()
    if not stream.accept("create"):
        return None
    number = stream.accept_number()
    amount = Value.of(number) if number is not None else Value(kind=ValueKind.X) if stream.accept("x") else None
    if amount is None or not stream.accept_phrase("of those tokens") or not stream.done:
        stream.reset(mark)
        return None
    return Effect(EffectKind.CREATE_TOKEN, amount=amount, text=_SAME_TOKENS)


def _instead_body(tokens) -> list[Effect] | None:
    """What an "instead" does, read whole from ``tokens``: ordinary
    instructions, or one of the shapes that only mean something next to the
    instruction they replace ("it deals 4 damage", "create five of those
    tokens"). "It"/"she" dealing damage there is this object, as in the
    instruction before it ("The Destined Black Mage deals 1 damage to each
    opponent. If ..., it deals 3 damage to each opponent instead"); a fold
    whose dealers differ is refused (``_fold_instead``)."""
    body = Stream(tokens)
    inner = parse_effects(body)
    if inner is not None and body.done:
        return inner
    for shape in (_same_damage_instead, _same_tokens_instead):
        body = Stream(tokens)
        found = shape(body)
        if found is not None:
            return [found]
    if len(tokens) > 2 and tokens[0].lower in ("it", "she", "he") and tokens[1].lower == "deals":
        body = Stream(Stream.of("this").tokens[:1] + list(tokens[1:]))
        inner = parse_effects(body)
        if inner is not None and body.done:
            return inner
    return None


def _same_damage_instead(stream: Stream) -> Effect | None:
    """"This deals 4 damage", "it deals 7 damage", "this deals X plus 2
    damage" - with no recipient, before "instead": the instruction before it
    with only the amount changed (Galvanic Blast, Court of Ire; CR 608.2c).
    The whole stream or nothing. Only ``_fold_instead`` can place it, and a
    fold that can't makes the sentence unread."""
    mark = stream.mark()
    if stream.accept("this"):
        stream.accept(*SELF_NOUNS, "source")
    elif not stream.accept("it"):
        return None
    amount = parse_value(stream) if stream.accept("deals") else None
    if amount is None or not stream.accept("damage") or not stream.done:
        stream.reset(mark)
        return None
    return Effect(EffectKind.DAMAGE, amount=amount, text=_SAME_DAMAGE)


@clause("effect-instead-if")
def _effect_instead_if(stream: Stream) -> Effect | None:
    """"Add {B}{B}{B}{B}{B} instead if there are seven or more cards in your
    graveyard." (Cabal Ritual), "That creature gets -13/-13 until end of turn
    instead if a creature died this turn." (Tragic Slip), "This deals 4
    damage instead if you control three or more artifacts." (Galvanic Blast):
    the condition written after the instruction, the same as "If <condition>,
    <instruction> instead." - checked once as the instruction is followed,
    and the instruction before it is the otherwise branch (CR 608.2c,
    ``_fold_instead``)."""
    start = stream.mark()
    tokens = stream.tokens
    at = start
    while at + 1 < len(tokens) and tokens[at].text != ".":
        if tokens[at].lower == "instead" and tokens[at + 1].lower == "if":
            break
        at += 1
    else:
        return None
    if at == start or tokens[at].text == ".":
        return None
    inner = _instead_body(tokens[start:at])
    if inner is None:
        return None
    stream.reset(at + 2)
    condition = _condition(stream)
    if condition is None or not (stream.done or stream.at(".")):
        stream.reset(start)
        return None
    return Effect(
        EffectKind.CONDITIONAL,
        condition=condition,
        children=tuple(inner),
        keywords=("instead",),
        text="if ... instead",
    )


def _same_damage_branch(before: Effect, last: Effect) -> Effect | None:
    """"This deals 2 damage to any target. ... This deals 4 damage instead if
    ..." (CR 608.2c): the same damage to the same recipients, another amount.
    A target is chosen once, as the spell is cast, by the conditional, and
    both branches deal damage to it (``same_target``, as Explosive Growth's).
    ``None`` unless the damage before is dealt by this object to one target,
    or to recipients no one chooses."""
    amount = last.children[0].amount
    if before.kind is not EffectKind.DAMAGE or before.damage_source is not None:
        return None
    if not before.is_targeted:
        return replace(
            last,
            keywords=(),
            children=(replace(before, amount=amount),),
            otherwise=(before,),
            text="if ... instead",
        )
    if before.same_target or before.targets is None or before.players is not None:
        return None
    if _condition_refers(last.condition):
        # "... deals 1 damage to any target. If that land is a Mountain, this
        # deals 2 damage instead" (Akoum Hellkite): the conditional holding the
        # target makes the target what the condition calls "that", and that
        # land isn't the target.
        return None
    return replace(
        last,
        keywords=(),
        targets=before.targets,
        is_targeted=True,
        children=(replace(before, amount=amount, same_target=True),),
        otherwise=(replace(before, same_target=True),),
        text="target, then if ... instead",
    )


def _condition_refers(condition) -> bool:
    """Whether a condition asks about something remembered ("that land")."""
    if condition is None or condition.kind is ConditionKind.MANA_WAS_SPENT:
        return False  # "that spell" is the one the trigger is about, whatever was done before
    spec = getattr(condition, "filter", None)
    if spec is not None and (spec.remembered):
        return True
    return any(_condition_refers(op) for op in getattr(condition, "operands", ()) or ())


def _refers_back(effect: Effect) -> bool:
    """Whether an "if ... instead" names what an earlier effect acted on, or
    chooses targets of its own."""
    condition_refers = _condition_refers

    if condition_refers(effect.condition):
        return True
    for node in effect.children[0].walk():
        if node.is_targeted:
            return True
        for spec in (node.targets, node.damage_source):
            if spec is not None and (
                spec.remembered
                # "each creature target player controls": a player target.
                or ControllerRelation.SPECIFIC in (spec.controller, spec.owner)
            ):
                return True
        if node.players is not None and node.players.scope in (
            PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT,
        ):
            return True
        if condition_refers(node.condition):
            return True
    return False


def _instead_end(stream: Stream) -> int | None:
    """The index of a sentence-final "instead" in this sentence, if any."""
    i = stream.mark()
    tokens = stream.tokens
    while i < len(tokens) and tokens[i].text != ".":
        if tokens[i].lower == "instead":
            after = tokens[i + 1].text if i + 1 < len(tokens) else "."
            return i if after == "." else None
        i += 1
    return None


#: "Return target creature card from your graveyard to your hand. ... return
#: that card to the battlefield instead" (Stitch Together, Aerith): the same
#: card, put somewhere else - two instruction kinds, one move.
_INSTEAD_DESTINATIONS = frozenset({(EffectKind.RETURN_TO_HAND, EffectKind.PUT_ONTO_BATTLEFIELD)})


#: Instructions that wrap others or ask a choice: another kind of
#: instruction "instead" of one of these leaves open how much it replaces
#: ("You may draw a card. If ..., draw two cards instead": still "may"?).
_NOT_ALONE = frozenset({
    EffectKind.OPTIONAL, EffectKind.CHOOSE_MODE, EffectKind.UNLESS_PAYS, EffectKind.SEQUENCE,
    EffectKind.REPEAT, EffectKind.DELAYED_TRIGGER, EffectKind.CONDITIONAL,
})


#: Conditions on how a spell was cast, settled before its targets are chosen
#: (CR 601.2b-c); targeting.ts has the same set.
_SETTLED_AS_CAST = frozenset({ConditionKind.WAS_KICKED, ConditionKind.ALTERNATIVE_COST_PAID})


def _put_in_place(effects: list[Effect], tokens, start: int, end: int) -> bool:
    """The rest of the "if ... instead"s (``instead_of.in_place_of``); the last effect was read from ``start`` to ``end``."""
    from .instead_of import in_place_of

    before = [token.text for token in tokens[:start]]
    found = in_place_of(effects, tokens[start:end], "." not in before[:-1])
    if found is None:
        return False
    effects[:] = found
    return True


def _fold_instead(effects: list[Effect]) -> bool:
    """"Draw two cards. If this spell was kicked, draw three cards instead."
    (CR 608.2c): the last effect is an "if ... instead"; it replaces the one
    before it when the condition holds, so that one becomes its otherwise
    branch. Only when both are the same kind of effect - what "instead"
    replaces is then plain. False when it can't be folded."""
    last = effects[-1]
    if len(effects) < 2 or len(last.children) != 1:
        return False
    before = effects[-2]
    replacement = last.children[0]
    if replacement.kind is EffectKind.DAMAGE and replacement.text == _SAME_DAMAGE:
        folded = _same_damage_branch(before, last)
        if folded is None:
            return False
        effects[-2:] = [folded]
        return True
    if before.kind is EffectKind.CONDITIONAL or replacement.kind is EffectKind.CONDITIONAL:
        return False
    if replacement.kind is EffectKind.CREATE_TOKEN and replacement.text == _SAME_TOKENS:
        # "Create two 1/1 white Human creature tokens. ... create five of
        # those tokens instead" (Gather the Townsfolk): the same tokens, more.
        if before.kind is not EffectKind.CREATE_TOKEN or before.token is None:
            return False
        if before.is_targeted and last.condition.kind not in _SETTLED_AS_CAST:
            return False  # one target, and which branch isn't known until it resolves
        more = replace(before, amount=replacement.amount)
        if before.targets is not None:
            more = replace(more, targets=replace(before.targets))  # a target of its own: only one branch is announced
        effects[-2:] = [replace(last, keywords=(), children=(more,), otherwise=(before,), text="if ... instead")]
        return True
    if (
        before.kind is EffectKind.DAMAGE
        and replacement.kind is EffectKind.DAMAGE
        and before.damage_source is None
        and not before.is_targeted
        and replacement.damage_source is not None
        and replacement.damage_source.remembered
    ):
        # "The Destined Black Mage deals 1 damage to each opponent. If you
        # have a full party, it deals 3 damage to each opponent instead": "it"
        # is the one dealing the damage before it, this object.
        replacement = replace(replacement, damage_source=None)
        last = replace(last, children=(replacement,))
    if before.kind is not replacement.kind:
        if (before.kind, replacement.kind) in _INSTEAD_DESTINATIONS:
            if not _refers_back(last):
                return False
        elif len(effects) != 2 or _refers_back(last) or {before.kind, replacement.kind} & _NOT_ALONE:
            # "All creatures get -2/-2 until end of turn. If you gained life
            # this turn, destroy all creatures instead." (Withering Curse):
            # another kind of instruction replaces the one before it only
            # when that is the only one there is.
            return False
    elif replacement.duration != before.duration:
        # "Target creature gets -1/-1 until end of turn. That creature gets
        # -4/-4 instead if ..." (Festering Newt): the replacement doesn't say
        # how long, and read as written it would last forever.
        return False
    if (
        last.condition.kind in _SETTLED_AS_CAST
        and replacement.is_targeted
        and len(effects) == 2
        and not any(n.targets is not None and n.targets.remembered for n in replacement.walk())
    ):
        # "Exile target artifact or enchantment. If this spell was kicked,
        # exile target nonland permanent instead." (Tear Asunder): how it was
        # cast is settled before targets are chosen (CR 601.2b-c), so only
        # one of the two is (targeting.ts, howItWasCast).
        effects[-2:] = [replace(last, keywords=(), otherwise=(before,), text="if ... instead")]
        return True
    if _refers_back(last):
        # "If that creature is a Human, put two counters on it instead": "that
        # creature" is the target the first effect chose, and with the first
        # effect moved into the otherwise branch nothing has been referred to
        # when the condition holds. When the first effect's target is the
        # only thing referred to, the target is chosen once, by the
        # conditional itself, and both branches act on it
        # (``_target_then_branch``). A replacement with a target of its own
        # ("exile target nonland permanent instead") changes what was
        # targeted as the spell was cast: left unread.
        folded = _target_then_branch(before, last)
        if folded is None:
            return False
        effects[-2:] = [folded]
        return True
    effects[-2:] = [
        replace(last, keywords=(), otherwise=(before,), text="if ... instead")
    ]
    return True


def _target_then_branch(before: Effect, last: Effect) -> Effect | None:
    """"Target creature gets +2/+2 until end of turn. If this spell was
    kicked, that creature gets +5/+5 until end of turn instead." (Explosive
    Growth and its family; CR 601.2c, 608.2c.)

    One target, chosen as the spell is cast, and the branch chosen as it
    resolves. The conditional holds the target (``is_targeted``, the first
    effect's filter); the otherwise branch is the first effect acting on it
    (``same_target``), and the replacement acts on it too in place of "that
    creature". The engine makes the target "that creature" for the
    condition (resolve.ts, the CONDITIONAL executor). ``None`` when anything
    else is referred to or targeted.
    """
    replacement = last.children[0]
    if not before.is_targeted or before.same_target or before.targets is None or before.players is not None:
        return None
    if any(node.is_targeted for node in before.walk() if node is not before):
        return None
    referred = []
    for node in replacement.walk():
        if node.is_targeted or (node.players is not None and node.players.scope in (
            PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT,
        )):
            return None
        for spec in (node.targets, node.damage_source):
            if spec is not None and ControllerRelation.SPECIFIC in (spec.controller, spec.owner):
                return None
        if node.damage_source is not None and node.damage_source.remembered:
            return None
        if node.targets is not None and node.targets.remembered:
            referred.append(node)
    if len(referred) != 1 or referred[0] is not replacement:
        return None
    acting = replace(replacement, targets=before.targets, is_targeted=True, same_target=True)
    return replace(
        last,
        keywords=(),
        targets=before.targets,
        is_targeted=True,
        children=(acting,),
        otherwise=(replace(before, same_target=True),),
        text="target, then if ... instead",
    )


def parse_condition_text(stream: Stream):
    """Public entry to the condition grammar, for callers outside this module."""
    return _condition(stream)


class PlayerScopeName:
    """The name of a PlayerScope, resolved late.

    The table above is module-level and the query module is imported inside
    the functions that need it, to keep the parser importable without pulling
    the whole engine in behind it.
    """

    __slots__ = ("name",)

    def __init__(self, name: str) -> None:
        self.name = name


def _condition(stream: Stream):
    """One condition, and any others joined to it by "and" or "or".

    Conjunction is an operator, not a shape: any clause can be joined to any
    other. AND, OR and NOT have been condition kinds since the engine was
    written and nothing in the grammar produced one, so every compound clause
    - "as long as this card is in your graveyard and you control a Mountain"
    - failed on the conjunction.
    """
    from ..rules.kernel.query import Condition, ConditionKind, NumericConstraint

    first = _single_condition(stream)
    if first is None:
        return None

    operands = [first]
    kind = None
    while True:
        mark = stream.mark()
        stream.skip_punct(",")
        if stream.accept("and"):
            joined = ConditionKind.AND
        elif stream.accept("or"):
            joined = ConditionKind.OR
            stream.accept("if")  # "if A or *if* B" (Reptilian Recruiter, Dark Fortress)
        else:
            stream.reset(mark)
            break
        # A mixed "A and B or C" is not something oracle text writes; the
        # first conjunction fixes which operator this clause is.
        if kind is not None and joined is not kind:
            stream.reset(mark)
            break
        nxt = _single_condition(stream)
        if (
            nxt is None
            and joined is ConditionKind.AND
            and operands[-1].kind is ConditionKind.CONTROLS_MATCHING
            and operands[-1].constraint == NumericConstraint.at_least(1)
            and stream.at("a", "an")
        ):
            # "If you control an Urza's Mine and an Urza's Power-Plant" (the
            # Urza lands): the second noun phrase shares "you control", one
            # of each.
            nxt = _shared_control(stream, operands[-1])
        if nxt is None:
            stream.reset(mark)
            break
        kind = joined
        operands.append(nxt)

    if kind is None:
        return first
    return Condition(
        kind=kind,
        operands=tuple(operands),
        text=" and ".join(str(each) for each in operands),
    )


def _shared_control(stream: Stream, previous):
    """"... and an Urza's Tower": a CONTROLS_MATCHING like ``previous`` over
    the next noun phrase, or ``None``."""
    from dataclasses import replace as _replace

    mark = stream.mark()
    stream.next()
    spec = parse_object_filter(stream)
    if spec is None or spec.count is not None or spec.controller is not ControllerRelation.ANY:
        stream.reset(mark)
        return None
    return _replace(
        previous,
        filter=_replace(spec, controller=ControllerRelation.YOU),
        text="you control ...",
    )


#: "If it was bargained" and its kin: the keyword whose optional additional
#: cost the participle reports as paid (CR 702.166b). "Kicked" stays any
#: optional additional cost, as the spell clause reads it (CR 702.33b).
_PAID_PARTICIPLES = {"kicked": "", "bargained": "bargain"}


def _optional_cost_paid(stream: Stream):
    """"This spell was kicked", "it was bargained", "this creature was
    kicked": whether an optional additional cost was paid as the spell was
    cast, which the permanent it became still knows (CR 702.33b, 702.166b).
    """
    from ..rules.kernel.query import Condition, ConditionKind

    mark = stream.mark()
    # An optional additional cost by what it asked for (CR 607.1, 701.4b, 701.59c).
    if stream.accept_phrase("this spell's additional cost was paid"):
        return Condition(kind=ConditionKind.WAS_KICKED, text="this spell's additional cost was paid")
    for said, promised in (("the gift was promised", True), ("the gift wasn't promised", False)):
        if stream.accept_phrase(said):
            asked = Condition(kind=ConditionKind.WAS_KICKED, keyword="gift", text="the gift was promised")  # CR 702.174
            return asked if promised else Condition(kind=ConditionKind.NOT, operands=(asked,), text=said)
    if stream.accept_phrase("tribute wasn't paid"):
        # CR 702.104b: the opponent chosen as it entered didn't put the counters on it.
        asked = Condition(kind=ConditionKind.WAS_KICKED, keyword="tribute", text="tribute was paid")
        return Condition(kind=ConditionKind.NOT, operands=(asked,), text="tribute wasn't paid")
    if stream.accept_phrase("evidence was collected"):
        return Condition(kind=ConditionKind.WAS_KICKED, keyword="collect evidence", text="evidence was collected")
    if stream.accept("a", "an"):
        if stream.next().kind is TokenKind.WORD and stream.accept_phrase("was beheld"):
            return Condition(kind=ConditionKind.WAS_KICKED, keyword="behold", text="one was beheld")
        stream.reset(mark)
        return None
    if stream.accept("this"):
        stream.accept("spell", "creature", "permanent", "artifact", "enchantment")
    elif not stream.accept("it"):
        return None
    if not stream.accept("was"):
        stream.reset(mark)
        return None
    if stream.accept_phrase("cast using teamwork"):
        return Condition(kind=ConditionKind.WAS_KICKED, keyword="teamwork", text="it was cast using teamwork")  # CR 702.194b
    for participle, keyword in _PAID_PARTICIPLES.items():
        if stream.accept(participle):
            return Condition(
                kind=ConditionKind.WAS_KICKED,
                keyword=keyword,
                text=f"it was {participle}",
            )
    stream.reset(mark)
    return None


def _times_resolved(stream: Stream):
    """"This is the second time this ability has resolved this turn", "this is
    the first or second time ...", and the sentences after it that say only
    "it's the third time" (Omnath, Locus of Creation)."""
    from ..rules.kernel.query import Comparison, Condition, ConditionKind, NumericConstraint

    mark = stream.mark()
    short = not stream.accept_phrase("this is the")
    if short and not stream.accept_phrase("it's the"):
        return None
    times = []
    while stream.peek().lower in ORDINALS:
        times.append(ORDINALS[stream.next().lower])
        if not stream.accept("or"):
            break
    if not times or not stream.accept("time"):
        stream.reset(mark)
        return None
    if not stream.accept_phrase("this ability has resolved this turn") and not (
        short and any(t.lower == "resolved" for t in stream.tokens[:mark])
    ):
        stream.reset(mark)
        return None

    def on_the(nth: int):
        return Condition(
            kind=ConditionKind.VALUE_COMPARE,
            value=Value(kind=ValueKind.TIMES_RESOLVED_THIS_TURN),
            constraint=NumericConstraint(Comparison.EQ, Value.of(nth)),
            text=f"this ability is resolving for the time numbered {nth} this turn",
        )

    if len(times) == 1:
        return on_the(times[0])
    return Condition(kind=ConditionKind.OR, operands=tuple(map(on_the, times)), text="this is one of its first resolutions this turn")


def _single_condition(stream: Stream):
    """The conditions that appear often enough to be worth reading.

    An unreadable condition returns ``None`` and fails the ability, rather
    than defaulting to true - a condition read as always-true makes the card
    do something it should only sometimes do, which is strictly worse than
    doing nothing.

    Every branch reads its quantity itself and says exactly how it is
    compared. An earlier "you have ..." branch accepted a number and then
    skipped any of "or more", "or fewer", "life", "cards", "in hand" and
    "this turn" as it found them, and answered with a life total: "as long as
    you have one or fewer cards in hand" became "you have 1 or more life",
    true for the whole game.
    """
    from ..rules.kernel.query import Condition, ConditionKind

    mark = stream.mark()
    removed = were_removed(stream)
    if removed is not None:
        return removed
    from .asked import all_different

    different = all_different(stream)  # before "you control seven or more lands" is read without it
    if different is not None:
        return different
    stream.reset(mark)
    from .asked_more import asked_more

    more = asked_more(stream)
    if more is not None:
        return more
    stream.reset(mark)

    from .triggers import designation_condition

    designation = designation_condition(stream)
    if designation is not None:
        return designation
    resolved = _times_resolved(stream)
    if resolved is not None:
        return resolved
    if stream.accept_phrase("it's attacking the player with the most life or tied for most life"):
        # Scourge of the Throne; dethrone's question (CR 702.105a).
        return Condition(kind=ConditionKind.ATTACKING_PLAYER_WITH_MOST_LIFE, text="it's attacking the player with the most life")
    if stream.accept_phrase("you cast this spell during your main phase"):
        # Addendum. The stack empties before a phase ends (CR 500.2), so a
        # spell cast in your main phase resolves in it; a copy isn't cast.
        return Condition(
            kind=ConditionKind.AND,
            operands=tuple(Condition(kind=k) for k in (ConditionKind.WAS_CAST, ConditionKind.IS_MAIN_PHASE, ConditionKind.IS_YOUR_TURN)),
            text="you cast this spell during your main phase",
        )
    if stream.accept_phrase("it isn't that player's turn"):
        turn = Condition(kind=ConditionKind.EVENT_PLAYERS_TURN, text="it's that player's turn")
        return Condition(kind=ConditionKind.NOT, operands=(turn,), text="it isn't that player's turn")

    paid = _optional_cost_paid(stream)
    if paid is not None:
        return paid

    if stream.accept_phrase("you have max speed"):
        # CR 702.178a: "max speed" is speed 4, the condition the max speed
        # ability is gated on, written out (Surge of Acclaim).
        return Condition(kind=ConditionKind.AT_MAX_SPEED, text="you have max speed")

    coins = _coin_condition(stream)
    if coins is not None:
        return coins

    about_it = _about_the_remembered(stream)
    if about_it is not None:
        return about_it

    this_turn = _happened_this_turn(stream)
    if this_turn is not None:
        return this_turn

    opponents = _opponent_count(stream)
    if opponents is not None:
        return opponents

    from .conditions import counts_among, more_conditions, where_it_was_cast

    # "Four or more card types among cards ...", before "four or more card"
    # reads as a count of cards.
    among = counts_among(stream)
    if among is not None:
        return among

    there_are = _there_are(stream)
    if there_are is not None:
        return there_are

    comparison = _controls_more_than(stream)
    if comparison is not None:
        return comparison

    controls = _player_controls(stream)
    if controls is not None:
        return controls

    # "<player> has N or more life", "<player> has no cards in hand".
    life = _life_condition(stream)
    if life is not None:
        return life
    hand = _hand_condition(stream)
    if hand is not None:
        return hand

    # "this creature has four or more +1/+1 counters on it".
    counters = _counter_condition(stream)
    if counters is not None:
        return counters

    cast = where_it_was_cast(stream)
    if cast is not None:
        return cast
    if stream.accept_phrase("you cast it") or stream.accept_phrase(
        "you cast this spell"
    ):
        return Condition(kind=ConditionKind.WAS_CAST, text="you cast it")

    supertype = _is_supertype(stream)
    if supertype is not None:
        return supertype

    if stream.accept_phrase("it's your turn"):
        return Condition(kind=ConditionKind.IS_YOUR_TURN, text="it's your turn")

    if stream.accept_phrase("it's your main phase"):
        # "If it's your main phase, there is an additional combat phase after
        # this phase" (Moraug, All-Out Assault): your turn, in a main phase.
        return Condition(
            kind=ConditionKind.AND,
            operands=(
                Condition(kind=ConditionKind.IS_YOUR_TURN, text="it's your turn"),
                Condition(kind=ConditionKind.IS_MAIN_PHASE, text="it's a main phase"),
            ),
            text="it's your main phase",
        )

    if stream.accept_phrase("it's not your turn"):
        # The Force cycle's window. Written as its own branch rather than by
        # a general negation reader, because "not" attaches to different
        # words in different clauses and a blanket rule would misplace it.
        return Condition(
            kind=ConditionKind.NOT,
            operands=(
                Condition(kind=ConditionKind.IS_YOUR_TURN, text="it's your turn"),
            ),
            text="it's not your turn",
        )

    # "as long as this artifact is untapped", "as long as this creature is
    # attacking". A state on the source, which the object filter can already
    # express - so it is read as a filter and asked as a count of one.
    state = _state_condition(stream)
    if state is not None:
        return state

    value = _value_condition(stream)
    if value is not None:
        return value

    stream.reset(mark)
    more = more_conditions(stream)
    if more is not None:
        return more

    from .asked import asked

    stream.reset(mark)
    more = asked(stream)
    if more is not None:
        return more

    stream.reset(mark)
    return None


def _condition_quantity(stream: Stream):
    """How many, in a condition: "three or more", "two or fewer", "no",
    "exactly two", "at least five", "a", "one or more".

    Read here rather than taken from the noun phrase, because the noun reader
    folds "three or more" and a bare "three" into the same count - which is
    right for choosing targets and wrong for a test. A bare number above one
    is not a condition oracle text writes ("if you control three artifacts"
    would be "three or more"), so it is declined rather than guessed at.
    """
    from ..rules.kernel.query import NumericConstraint

    mark = stream.mark()
    if stream.accept("no"):
        return NumericConstraint.exactly(0)
    if stream.at("another"):
        # "another Goblin" - one, other than the source. The word itself is
        # left for the noun reader, which records the exclusion.
        return NumericConstraint.at_least(1)
    if stream.accept("exactly"):
        amount = stream.accept_number()
        if amount is None:
            stream.reset(mark)
            return None
        return NumericConstraint.exactly(amount)
    if stream.accept_phrase("at least"):
        amount = stream.accept_number()
        if amount is None:
            stream.reset(mark)
            return None
        return NumericConstraint.at_least(amount)
    if stream.accept_phrase("more than"):
        # "you've drawn more than one card this turn"
        amount = stream.accept_number()
        if amount is None:
            stream.reset(mark)
            return None
        return NumericConstraint.at_least(amount + 1)
    if stream.accept_phrase("fewer than") or stream.accept_phrase("less than"):
        # "fewer than three +1/+1 counters on it": two or fewer. "Less than 8 life": seven or less.
        amount = stream.accept_number()
        if not amount:
            stream.reset(mark)
            return None
        return NumericConstraint.at_most(amount - 1)
    amount = stream.accept_number()
    if amount is None:
        return None
    if stream.accept_phrase("or more") or stream.accept_phrase("or greater"):
        return NumericConstraint.at_least(amount)
    if stream.accept_phrase("or fewer") or stream.accept_phrase("or less"):
        return NumericConstraint.at_most(amount)
    if amount == 1:
        # "a Forest", "an artifact", "one creature" - at least one.
        return NumericConstraint.at_least(1)
    stream.reset(mark)
    return None


def _counted_filter(stream: Stream):
    """A quantity and the noun phrase it counts, or ``None`` for both.

    The noun phrase must not carry a count of its own: the quantity was
    already read, and a second one ("two or more three creatures") is not
    something a condition says.
    """
    mark = stream.mark()
    if stream.at_phrase("your commander"):
        # "As long as you control your commander" (CR 903.3): at least one
        # commander you own, on the battlefield under your control.
        spec = parse_object_filter(stream)
        if spec is not None and spec.is_commander and spec.count is None:
            from ..rules.kernel.query import NumericConstraint

            return NumericConstraint.at_least(1), spec
        stream.reset(mark)
        return None, None
    another = stream.at("another")
    constraint = _condition_quantity(stream)
    if constraint is None:
        return None, None
    spec = parse_object_filter(stream)
    if (
        another
        and spec is not None
        and spec.other_than_source
        and spec.count == Value.of(1)
        and not spec.up_to
    ):
        # "another Goblin" carries its "one" inside the word, and the noun
        # reader counts it; the condition has already read that "one" as
        # its constraint, so it is not a second count.
        spec = replace(spec, count=None)
    if spec is None or spec.count is not None:
        stream.reset(mark)
        return None, None
    return constraint, spec


def _is_exiled_with_this(stream: Stream):
    """"a card is exiled with it", "three or more cards have been exiled with
    this artifact" (CR 607.2a)."""
    from ..rules.kernel.query import Condition, ConditionKind, NumericConstraint

    mark = stream.mark()
    if stream.accept_phrase("a card is"):
        constraint = NumericConstraint.at_least(1)
    else:
        number = stream.accept_number()
        if number is None or not stream.accept_phrase("or more cards have been"):
            stream.reset(mark)
            return None
        constraint = NumericConstraint.at_least(number)
    if not stream.accept("exiled") or not _with_the_source(stream):
        stream.reset(mark)
        return None
    return Condition(
        kind=ConditionKind.OBJECT_COUNT,
        filter=ObjectFilter(linked_to_source=True, zones=frozenset({Zone.EXILE})),
        constraint=constraint,
        text="there are cards exiled with this",
    )


def _one_of_each(stream: Stream):
    """"(there is) an instant card and a sorcery card in your graveyard" (Flow State)."""
    from ..rules.kernel.query import Condition, ConditionKind, NumericConstraint

    words = [t.lower for t in stream.tokens[stream.mark() :]]
    joint = next((i for i in range(2, 6) if words[i : i + 1] == ["and"] and words[i + 1 : i + 2] in (["a"], ["an"])), None)
    end = words.index(",") if "," in words else len(words)
    if words[:1] not in (["a"], ["an"]) or joint is None or joint > end or "in" not in words[joint:end]:
        return None
    where = words.index("in", joint)
    asked = []
    for first, last in ((1, joint), (joint + 2, where)):
        noun = Stream.of(" ".join([*words[first:last], *words[where:end]]))
        spec = parse_object_filter(noun)
        if spec is None or not noun.done or not spec.zones:
            return None
        asked.append(Condition(
            kind=ConditionKind.OBJECT_COUNT, filter=replace(spec, count=None), constraint=NumericConstraint.at_least(1), text="there are ...",
        ))
    stream.reset(stream.mark() + end)
    return Condition(kind=ConditionKind.AND, operands=tuple(asked), text="there is one of each")


def _there_are(stream: Stream):
    """"there are seven or more cards in your graveyard", "there are no
    creatures on the battlefield" - a count with no controller in it."""
    from ..rules.kernel.query import Condition, ConditionKind, NumericConstraint

    mark = stream.mark()
    if not (stream.accept_phrase("there are") or stream.accept_phrase("there is")):
        return _is_exiled_with_this(stream)
    each = _one_of_each(stream)
    if each is not None:
        return each
    if stream.at("cards"):
        # "if there are cards exiled with this enchantment": any at all
        constraint, spec = NumericConstraint.at_least(1), parse_object_filter(stream)
    else:
        constraint, spec = _counted_filter(stream)
    if spec is None:
        stream.reset(mark)
        return None
    return Condition(
        kind=ConditionKind.OBJECT_COUNT,
        filter=spec,
        constraint=constraint,
        text="there are ...",
    )


def _player_controls(stream: Stream):
    """"you control three or more artifacts", "an opponent controls two or
    more creatures", "no opponent controls a Forest", "you don't control a
    Swamp".

    Who counts matters as much as what is counted. "An opponent controls
    three or more creatures" is about one opponent (CR 102.3), so it is asked
    opponent by opponent; it used to be read as "an opponent controls a
    creature", the count dropped outright.
    """
    from ..rules.kernel.query import (
        Condition,
        ConditionKind,
        ControllerRelation,
        NumericConstraint,
        PlayerFilter,
        PlayerScope,
    )

    mark = stream.mark()
    negated = False
    if stream.accept_phrase("you control"):
        scope = PlayerScope.YOU
    elif stream.accept_phrase("you don't control") or stream.accept_phrase(
        "you do not control"
    ):
        scope, negated = PlayerScope.YOU, True
    elif stream.accept_phrase("an opponent controls"):
        scope = PlayerScope.OPPONENT
    elif stream.accept_phrase("no opponent controls"):
        scope, negated = PlayerScope.OPPONENT, True
    elif stream.accept_phrase("each opponent controls"):
        scope = PlayerScope.EACH_OPPONENT
    elif stream.accept_phrase("that player controls") or stream.accept_phrase("they control"):
        # "At the beginning of each player's upkeep, if that player controls
        # a Plains" (Spiritual Sanctuary): bound by ``referents``.
        scope = PlayerScope.REFERRED_PLAYER
    elif stream.accept_phrase("defending player controls"):
        scope = PlayerScope.DEFENDING_PLAYER
    else:
        return None

    constraint, spec = _counted_filter(stream)
    if spec is None:
        stream.reset(mark)
        return None
    if negated:
        # "you don't control a Swamp": the quantity is the indefinite article
        # and nothing else. "You don't control three or more" is not a shape
        # oracle text uses, and inverting it by hand is how a bound goes wrong.
        if constraint != NumericConstraint.at_least(1):
            stream.reset(mark)
            return None
        constraint = NumericConstraint.exactly(0)
        if scope is PlayerScope.OPPONENT:
            scope = PlayerScope.EACH_OPPONENT

    if scope is PlayerScope.YOU:
        from dataclasses import replace as _replace

        return Condition(
            kind=ConditionKind.CONTROLS_MATCHING,
            filter=_replace(spec, controller=ControllerRelation.YOU, count=None),
            constraint=constraint,
            text="you control ...",
        )
    if spec.controller is not ControllerRelation.ANY:
        stream.reset(mark)
        return None
    return Condition(
        kind=ConditionKind.COMPARE_COUNTS,
        players=PlayerFilter(scope),
        filter=spec,
        constraint=constraint,
        text="a player controls ...",
    )


def _condition_player(stream: Stream):
    """The player a "has ..." condition is about, and how it is quantified.

    Returns the filters to ask and whether one of them is enough. "A player
    has 13 or less life" is you *or* an opponent (CR 102.1), which no single
    player scope says - the scope the noun reader gives "a player" is every
    player, and every player at 13 life is a different condition.
    """
    from ..rules.kernel.query import PlayerFilter, PlayerScope

    if stream.accept_phrase("a player") or stream.accept_phrase("any player"):
        return (PlayerFilter(PlayerScope.YOU), PlayerFilter(PlayerScope.OPPONENT))
    mark = stream.mark()
    players, targeted = parse_player_filter(stream)
    if players is None:
        return None
    if targeted or players.scope not in (
        PlayerScope.YOU,
        PlayerScope.OPPONENT,
        PlayerScope.EACH_OPPONENT,
        PlayerScope.EACH_PLAYER,
        # "that player", "they": ``referents`` binds it to the player the
        # trigger names, or refuses the ability.
        PlayerScope.REFERRED_PLAYER,
        PlayerScope.DEFENDING_PLAYER,
    ):
        # "target player", "its controller": the engine has no binding for
        # who is meant when a condition is asked, so the question would
        # always come out false. Declined rather than inert.
        stream.reset(mark)
        return None
    if players.scope is PlayerScope.EACH_PLAYER and not stream.tokens[mark].lower == "each":
        # "players" and "one or more players" - not a condition shape.
        stream.reset(mark)
        return None
    return (players,)


def _any_player(kind, players, constraint, text):
    """One condition per player filter, joined by OR when there are several."""
    from ..rules.kernel.query import Condition, ConditionKind

    parts = tuple(
        Condition(kind=kind, players=each, constraint=constraint, text=text)
        for each in players
    )
    if len(parts) == 1:
        return parts[0]
    return Condition(kind=ConditionKind.OR, operands=parts, text=text)


def _hand_condition(stream: Stream):
    """"you have seven or more cards in hand", "an opponent has no cards in
    hand", "you have one or fewer cards in your hand"."""
    from ..rules.kernel.query import (
        Comparison,
        ConditionKind,
        NumericConstraint,
        PlayerFilter,
        PlayerScope,
        ValueKind,
    )

    mark = stream.mark()
    players = _condition_player(stream)
    if players is None:
        return None
    if not stream.accept("has", "have"):
        stream.reset(mark)
        return None
    look = stream.mark()
    if players[0].scope in (PlayerScope.REFERRED_PLAYER, PlayerScope.DEFENDING_PLAYER) and (
        stream.accept_phrase("more cards in hand than you")
    ):
        # "if defending player has more cards in hand than you" (Robber of
        # the Rich).
        return _any_player(
            ConditionKind.CARDS_IN_HAND,
            players,
            NumericConstraint(
                Comparison.GT, Value(kind=ValueKind.CARDS_IN_HAND, players=PlayerFilter(PlayerScope.YOU))
            ),
            "more cards in hand than you",
        )
    stream.reset(look)
    constraint = _condition_quantity(stream)
    if constraint is None or not stream.accept("card", "cards"):
        stream.reset(mark)
        return None
    if not stream.accept("in"):
        stream.reset(mark)
        return None
    stream.accept("your", "their", "his", "her")
    if not stream.accept("hand"):
        stream.reset(mark)
        return None
    return _any_player(
        ConditionKind.CARDS_IN_HAND, players, constraint, "cards in hand"
    )


def _value_condition(stream: Stream):
    """"your devotion to red is less than five", "X is 5 or more", "creatures
    you control have total power 10 or greater", "your life total is less
    than half your starting life total".

    Only quantities whose meaning the value reader states exactly are taken:
    devotion, X, a count, a total among a set, and your life total.
    """
    from ..rules.kernel.query import Condition, ConditionKind, ValueKind
    from .nouns import parse_value

    mark = stream.mark()
    total = _total_power_among(stream)
    if total is not None:
        value = total
    else:
        value = parse_value(stream)
        if value is None:
            return None
        if value.kind not in (
            ValueKind.DEVOTION,
            ValueKind.X,
            ValueKind.COUNT,
            ValueKind.TOTAL_AMONG,
            ValueKind.LIFE_TOTAL,
            ValueKind.DIE_ROLL_RESULT,
        ):
            stream.reset(mark)
            return None
        if value.kind is ValueKind.LIFE_TOTAL and stream.tokens[mark].lower != "your":
            stream.reset(mark)
            return None
        if not stream.accept("is", "are"):
            stream.reset(mark)
            return None
    constraint = parse_comparison(stream)
    if constraint is None:
        stream.reset(mark)
        return None
    return Condition(
        kind=ConditionKind.VALUE_COMPARE,
        value=value,
        constraint=constraint,
        text="a value comparison",
    )


def _total_power_among(stream: Stream):
    """"creatures you control have total power 10 or greater"."""
    from ..rules.kernel.query import ValueKind

    mark = stream.mark()
    spec = parse_object_filter(stream)
    if spec is None or spec.count is not None:
        stream.reset(mark)
        return None
    if not stream.accept("have", "has"):
        stream.reset(mark)
        return None
    if not stream.accept("total"):
        stream.reset(mark)
        return None
    if stream.accept("power"):
        inner = ValueKind.POWER
    elif stream.accept("toughness"):
        inner = ValueKind.TOUGHNESS
    elif stream.accept_phrase("mana value"):
        inner = ValueKind.MANA_VALUE
    else:
        stream.reset(mark)
        return None
    return Value(
        kind=ValueKind.TOTAL_AMONG,
        filter=spec,
        operands=(Value(kind=inner, of_affected=True),),
    )


#: Who a "controls more X than" comparison is about, by the phrase it opens
#: with. The comparison is asked of each of them separately.
_COMPARISON_SUBJECTS = (
    ("an opponent controls", PlayerScopeName("OPPONENT")),
    ("that player controls", PlayerScopeName("REFERRED_PLAYER")),
    ("they control", PlayerScopeName("REFERRED_PLAYER")),
    ("defending player controls", PlayerScopeName("DEFENDING_PLAYER")),
    ("each opponent controls", PlayerScopeName("EACH_OPPONENT")),
    ("you control", PlayerScopeName("YOU")),
)


def _word_at(stream: Stream, offset: int) -> str:
    """The word this far from where the stream stands."""
    at = stream.mark() + offset
    return stream.tokens[at].lower if 0 <= at < len(stream.tokens) else ""


def _controls_more_than(stream: Stream):
    """"an opponent controls more lands than you", "you control more creatures
    than each opponent".

    Two counts compared, which no single count could express. The filter is
    read once and applied to both sides: the thing being counted is the same
    thing, and only whose it is differs.
    """
    from ..rules.kernel.query import (
        Comparison,
        Condition,
        ConditionKind,
        NumericConstraint,
        PlayerFilter,
        PlayerScope,
        Value,
        ValueKind,
    )

    mark = stream.mark()
    for phrase, scope in _COMPARISON_SUBJECTS:
        if stream.accept_phrase(phrase):
            subject = PlayerFilter(getattr(PlayerScope, scope.name))
            break
    else:
        return None

    if stream.accept("more"):
        comparison = Comparison.GT
    elif stream.accept("fewer") or stream.accept("less"):
        comparison = Comparison.LT
    else:
        stream.reset(mark)
        return None

    spec = parse_object_filter(stream)
    if spec is None:
        stream.reset(mark)
        return None
    if not stream.accept("than"):
        stream.reset(mark)
        return None

    other, _ = parse_player_filter(stream)
    if other is None:
        stream.reset(mark)
        return None

    from dataclasses import replace as _replace

    from ..rules.kernel.query import ControllerRelation

    if (
        subject.scope is PlayerScope.YOU
        and other.scope is PlayerScope.EACH_OPPONENT
        and _word_at(stream, -2) in ("each", "any")
    ):
        # "You control more lands than each opponent": every opponent's own
        # count is under yours. Counted together, three opponents with two
        # lands apiece would have beaten your five.
        return Condition(
            kind=ConditionKind.COMPARE_COUNTS,
            players=other,
            filter=_replace(spec, controller=ControllerRelation.ANY),
            constraint=NumericConstraint(
                Comparison.LT if comparison is Comparison.GT else Comparison.GT,
                Value(
                    kind=ValueKind.COUNT,
                    filter=_replace(spec, controller=ControllerRelation.YOU),
                ),
            ),
            text=f"{subject} controls more {spec} than {other}",
        )
    if other.scope is not PlayerScope.YOU:
        # "Than each other player" of somebody else, "than that spell's
        # controller": one player's count, which no relation to you says.
        stream.reset(mark)
        return None

    # The other side is counted by *relation* rather than by player filter,
    # because that is how a filter says whose permanents it means.
    relation = ControllerRelation.YOU

    return Condition(
        kind=ConditionKind.COMPARE_COUNTS,
        players=subject,
        filter=_replace(spec, controller=ControllerRelation.ANY),
        constraint=NumericConstraint(
            comparison,
            Value(
                kind=ValueKind.COUNT,
                filter=_replace(spec, controller=relation),
            ),
        ),
        text=f"{subject} controls more {spec} than {other}",
    )


def _type_it_has(stream: Stream, subject: ObjectFilter) -> ObjectFilter | None:
    """"[is] a creature", "[is] an Assassin": the subject with that card type
    or subtype too. None when the words say more than that."""
    if not stream.accept("a", "an"):
        return None
    kind = parse_object_filter(stream)
    if kind is None or kind != ObjectFilter(
        types_all=kind.types_all, types_any=kind.types_any, subtypes_any=kind.subtypes_any,
        subtypes_all=kind.subtypes_all, zones=kind.zones,
    ):
        return None
    return replace(
        subject,
        types_all=subject.types_all | kind.types_all,
        types_any=kind.types_any or subject.types_any,
        subtypes_any=kind.subtypes_any or subject.subtypes_any,
        subtypes_all=subject.subtypes_all + kind.subtypes_all,
    )


def _about_one_object(subject, narrowed, text: str):
    """A test on one named object, by who that object is.

    * "it", "that creature" - whatever the resolution last acted on, asked
      of that object (REMEMBERED_MATCHES). Searching the board for *any*
      object that fits - what counting the filter did - made "if it's
      tapped" true whenever anything at all was tapped.
    * "this creature" - the source, which ``find`` locates wherever it is.
    * "enchanted creature", "equipped creature" and "a creature ..." - some
      object on the battlefield that fits, which a count of one answers.

    Anything else ("creatures you control are ...", "target creature is")
    is not one known object and is declined.
    """
    from ..rules.kernel.query import (
        Condition,
        ConditionKind,
        NumericConstraint,
        ValueKind,
    )

    if subject.remembered:
        return Condition(
            kind=ConditionKind.REMEMBERED_MATCHES,
            filter=replace(narrowed, remembered=True, count=None, zones=frozenset()),
            text=text,
        )
    single = (
        subject.count is not None
        and subject.count.kind is ValueKind.CONSTANT
        and subject.count.constant == 1
        and not subject.up_to
    )
    if subject.source_only or subject.has_attached is not None or single:
        return Condition(
            kind=ConditionKind.CONTROLS_MATCHING,
            filter=replace(narrowed, count=None),
            constraint=NumericConstraint.at_least(1),
            text=text,
        )
    return None


def _is_supertype(stream: Stream):
    """"as long as equipped creature is legendary", "if that creature is a
    Dragon".

    A description of one object rather than a count of many, so it is asked
    as "does this object match" against the filter the sentence already
    built.
    """
    mark = stream.mark()
    subject = parse_object_filter(stream)
    if subject is None:
        stream.reset(mark)
        return None
    if not stream.accept("is", "are"):
        stream.reset(mark)
        return None

    # "is legendary", "is white" - a bare qualifier with no head noun, which
    # the noun reader will not return on its own.
    from .nouns import qualifiers_only

    narrowed = qualifiers_only(stream)
    if narrowed is None:
        stream.reset(mark)
        return None
    # Only the qualifiers carried across are allowed: anything else the
    # description said would be read and then dropped.
    carried = replace(
        ObjectFilter(),
        supertypes_all=narrowed.supertypes_all,
        types_all=narrowed.types_all,
        subtypes_all=narrowed.subtypes_all,
        colors_any=narrowed.colors_any,
    )
    if replace(narrowed, count=None) != carried:
        stream.reset(mark)
        return None

    condition = _about_one_object(
        subject,
        replace(
            subject,
            supertypes_all=subject.supertypes_all | narrowed.supertypes_all,
            types_all=subject.types_all | narrowed.types_all,
            subtypes_all=subject.subtypes_all + narrowed.subtypes_all,
            colors_any=subject.colors_any | narrowed.colors_any,
        ),
        "that object is ...",
    )
    if condition is None:
        stream.reset(mark)
    return condition


def _life_condition(stream: Stream):
    """"an opponent has 10 or less life", "you have 5 or more life", "a
    player has 13 or less life"."""
    from ..rules.kernel.query import Comparison, ConditionKind, NumericConstraint

    mark = stream.mark()
    players = _condition_player(stream)
    if players is None:
        return None
    if not stream.accept("has", "have"):
        stream.reset(mark)
        return None
    exactly = stream.accept("exactly")
    amount = parse_value(stream)
    if amount is None:
        stream.reset(mark)
        return None

    if exactly:
        # "you have exactly 13 life" (Disciple of Perdition).
        comparison = Comparison.EQ
    elif stream.accept_phrase("or less") or stream.accept_phrase("or fewer"):
        comparison = Comparison.LE
    elif stream.accept_phrase("or more") or stream.accept_phrase("or greater"):
        comparison = Comparison.GE
    else:
        # "you have 20 life" - a bare number is not a threshold, and reading
        # it as one would be a guess.
        stream.reset(mark)
        return None

    if not stream.accept("life"):
        stream.reset(mark)
        return None
    return _any_player(
        ConditionKind.LIFE,
        players,
        NumericConstraint(comparison, amount),
        "a life-total condition",
    )


def _counter_condition(stream: Stream):
    """"this creature has four or more +1/+1 counters on it", "it has a
    +1/+1 counter on it", "if it had no counters on it"."""
    from ..rules.kernel.gameobject import GameObject
    from ..rules.kernel.query import Condition, ConditionKind, NumericConstraint

    mark = stream.mark()
    subject = parse_object_filter(stream)
    if subject is None:
        return None
    if stream.accept_phrase("doesn't have a") or stream.accept_phrase("doesn't have an"):
        constraint = NumericConstraint.exactly(0)
    elif stream.accept("has", "have", "had"):
        # "if it had counters on it" (The Ozolith): one or more
        constraint = NumericConstraint.at_least(1) if stream.at_phrase("counters on") else _condition_quantity(stream)
    else:
        constraint = None
    if constraint is None:
        stream.reset(mark)
        return None

    if stream.accept("counter", "counters"):
        # "counters on it" with no kind named - any counter at all.
        counter = GameObject.ANY_COUNTER
    else:
        counter = _counter_word(stream)
        if counter is None:
            stream.reset(mark)
            return None
    if not stream.accept("on"):
        stream.reset(mark)
        return None
    if not stream.accept("it", "them"):
        if not stream.accept("this"):
            stream.reset(mark)
            return None
        stream.accept(*_SELF_NOUNS_FOR_COUNTERS)

    if subject.source_only or subject.remembered:
        # "This creature has ...", and "it has ..." in a static ability of the
        # creature itself ("has reach as long as it has a +1/+1 counter on
        # it"), where "it" is the source. Asked of the source, as before.
        return Condition(
            kind=ConditionKind.COUNTER_COUNT,
            filter=subject,
            counter_type=counter,
            constraint=constraint,
            text="a counter condition",
        )
    condition = _about_one_object(
        subject,
        replace(subject, has_counter=counter, counter_constraint=constraint),
        "a counter condition",
    )
    if condition is None:
        stream.reset(mark)
    return condition


_SELF_NOUNS_FOR_COUNTERS = (
    "creature", "permanent", "artifact", "enchantment", "land", "card",
    "planeswalker", "equipment", "aura", "vehicle", "saga",
)


def _state_condition(stream: Stream):
    """"<something> is tapped / untapped / attacking / blocking"."""
    from ..rules.kernel.query import Condition, ConditionKind

    mark = stream.mark()
    subject = parse_object_filter(stream)
    if subject is None:
        return None
    if subject.source_only and stream.accept("isn't"):
        # "If this enchantment isn't a creature, it becomes a 3/3 Angel".
        narrowed = _type_it_has(stream, subject)
        condition = None if narrowed is None else _about_one_object(subject, narrowed, "it is ...")
        if condition is None:
            stream.reset(mark)
            return None
        return Condition(kind=ConditionKind.NOT, operands=(condition,), text="it isn't ...")
    if not stream.accept("is", "are"):
        stream.reset(mark)
        return None

    negated = (stream.at_phrase("not suspected") or stream.at_phrase("not goaded")) and stream.accept("not")
    if stream.accept("tapped"):
        narrowed = replace(subject, tapped=True)
    elif stream.accept("untapped"):
        narrowed = replace(subject, tapped=False)
    elif stream.accept("suspected"):  # CR 701.60b
        narrowed = replace(subject, designated="suspected")
    elif stream.accept("goaded"):  # CR 701.15b
        narrowed = replace(subject, designated="goaded")
    elif stream.accept("attacking"):
        if stream.at("alone"):  # CR 506.5 (``conditions._attacking_alone``)
            stream.reset(mark)
            return None
        narrowed = replace(subject, attacking=True)
    elif stream.accept("blocking"):
        narrowed = replace(subject, blocking=True)
    elif stream.accept("blocked"):
        narrowed = replace(subject, blocked=True)
    elif stream.accept("equipped"):
        # "As long as this is equipped" (CR 301.5): an Equipment is attached.
        narrowed = replace(subject, has_attached=ObjectFilter(subtypes_any=("Equipment",)))
    elif stream.accept("enchanted"):
        # "As long as this is enchanted" (CR 303.4): an Aura is attached.
        narrowed = replace(subject, has_attached=ObjectFilter(subtypes_any=("Aura",)))
    elif subject.source_only and stream.accept_phrase("attached to"):
        # Only "this ... is attached to": "if enchanted Equipment is attached
        # to a creature, destroy that creature" (Artificer's Hex) would need
        # "that creature" to be the host, which nothing binds yet.
        # "As long as this Equipment is attached to a creature" (Conqueror's
        # Flail, The Aetherspark): what it's attached to (CR 301.5, 303.4).
        host = parse_object_filter(stream)
        if host is None or host.up_to or (host.count is not None and host.count != Value.of(1)):
            stream.reset(mark)
            return None
        narrowed = replace(subject, attached_to=replace(host, count=None))
    elif stream.accept("monstrous"):
        # CR 701.37b: monstrosity marks it with a "monstrous" counter, which
        # both engines read (resolve's MONSTROSITY executor).
        narrowed = replace(subject, has_counter="monstrous")
    elif stream.accept("renowned"):  # CR 702.112b
        narrowed = replace(subject, designated="renowned")
    elif subject.source_only and stream.accept_phrase("paired with another creature"):
        # CR 702.95b: soulbond.
        return Condition(kind=ConditionKind.IS_PAIRED, text="it is paired")
    elif stream.at("a", "an"):
        # "As long as enchanted permanent is a creature, it gets +2/+1" (Akki
        # War Paint, the Runes), "If this creature is a Spirit, it becomes ..."
        # (Figure of Destiny): a card type or subtype the object has.
        narrowed = _type_it_has(stream, subject)
        if narrowed is None:
            stream.reset(mark)
            return None
    else:
        stream.reset(mark)
        return None

    condition = _about_one_object(subject, narrowed, "a state condition")
    if condition is None:
        stream.reset(mark)
    elif negated:  # "if it's not suspected"
        return Condition(kind=ConditionKind.NOT, operands=(condition,), text="it is not ...")
    return condition


def _theirs(spec):
    from dataclasses import replace

    from ..rules.kernel.query import ControllerRelation

    return replace(spec, controller=ControllerRelation.OPPONENT, count=None)


#: "<who> <did something> [N or more] <noun> this turn" - the events cards ask
#: about after the fact: the verb as it can be written (past tense and
#: participle), the event, whether the question is "how many times" or "how
#: much", and the only nouns the verb may take.
#:
#: The noun is part of the question and has to be one the tally can answer.
#: The game keeps a count per event kind and player, nothing finer, so "cast
#: a spell" can be asked and "cast a noncreature spell" cannot; a noun with
#: any qualifier on it is declined rather than read as the bare noun. Damage
#: is absent on purpose: the tally files damage to a creature under its
#: controller, so "was dealt damage this turn" cannot be told apart from
#: "controls a creature that was".
_THIS_TURN_EVENTS: tuple[tuple[tuple[str, ...], str, bool, tuple[str, ...]], ...] = (
    (("lost", "lose"), "LIFE_LOST", False, ("life",)),
    (("gained",), "LIFE_GAINED", False, ("life",)),
    (("cast",), "CAST_SPELL", True, ("spell", "spells")),
    (("drew", "drawn"), "DREW_CARD", True, ("card", "cards")),
    (("attacked with",), "ATTACKS", True, ("creature", "creatures")),
    (("sacrificed",), "SACRIFICED", True, ("permanent", "permanents")),
    (("discarded",), "DISCARDED", True, ("card", "cards")),
    (("created",), "TOKEN_CREATED", True, ("token", "tokens")),  # Idol of Oblivion
    # "if you played a land this turn" (River of Tears): the engine tallies
    # LAND_PLAYED per player like every event it emits.
    (("played",), "LAND_PLAYED", True, ("land", "lands")),
    # "if you attacked this turn" (raid): one attack event per attacking
    # creature, so having attacked at all is a count of at least one.
    (("attacked",), "ATTACKS", True, ()),
    # "if you descended this turn" (CR 700.11): a permanent card was put
    # into your graveyard from anywhere this turn. Both engines emit
    # DESCENDED for each such card, to its owner, and tally it per player.
    (("descended",), "DESCENDED", True, ()),
    # "if you've committed a crime this turn" (CR 700.13): both engines
    # announce each one as it happens.
    (("committed a crime",), "CRIME_COMMITTED", True, ()),
    (("scried or surveilled",), "SCRIED|SURVEILLED", True, ()),
    (("surveilled",), "SURVEILLED", True, ()),
    (("scried",), "SCRIED", True, ()),
)


#: "Its", spelled out: the object the sentence before acted on.
_ITS = ("that card's", "that creature's", "that permanent's", "that spell's", "the exiled card's")


def _about_the_remembered(stream: Stream):
    """"if it's blue", "if it was a creature", "if its power is 3 or greater".

    All of them ask about the object the sentence before them acted on, which
    is one construct written three ways: a colour, a type, or a
    characteristic. "Was" rather than "is" matters on a dies trigger - the
    creature is in a graveyard by the time the ability resolves - and the
    engine answers from last-known information for exactly that reason.
    """
    from dataclasses import replace as _replace

    from ..rules.kernel.query import Condition, ConditionKind, ObjectFilter

    mark = stream.mark()

    # "its power is 3 or greater" - a characteristic rather than a description.
    if stream.accept("its") or any(stream.accept_phrase(words) for words in _ITS):
        # "Create a token. Put a +1/+1 counter on it if *the exiled card's*
        # mana value is 4 or greater" (Summoner's Sending).
        this_way = "exiled" if stream.tokens[stream.pos - 1].lower == "card's" and stream.tokens[stream.pos - 2].lower == "exiled" else ""
        for word, field in (("power", "power"), ("toughness", "toughness"), ("mana value", "mana_value")):
            if stream.accept_phrase(word):
                stream.accept("is", "was")
                constraint = parse_comparison(stream)
                if constraint is None:
                    stream.reset(mark)
                    return None
                spec = ObjectFilter(remembered=True, zones=frozenset(), this_way=this_way)
                return Condition(
                    kind=ConditionKind.REMEMBERED_MATCHES,
                    filter=_replace(spec, **{field: constraint}),
                    text=f"its {word} ...",
                )
        stream.reset(mark)
        return None

    # "it shares a creature type with this creature", "it doesn't have the
    # same name as another creature you control".
    if stream.at("it") or stream.at_phrase("that card") or stream.at_phrase("that creature"):
        from .nouns import said_of_it

        stream.next()
        stream.accept("card", "creature")
        shared = said_of_it(stream)
        if shared is not None and not any(o.remembered for o in shared["shares_with"]):
            return Condition(
                kind=ConditionKind.REMEMBERED_MATCHES,
                filter=ObjectFilter(remembered=True, zones=frozenset(), **shared),
                text=f"it shares {'no' if shared['shares_none'] else 'a'} {shared['shares']} with ...",
            )
        stream.reset(mark)

    # "it's blue", "it was a creature", "it's a land card", "it isn't a creature".
    negated = bool(
        stream.accept_phrase("it isn't") or stream.accept_phrase("it's not") or stream.accept_phrase("it wasn't")
    )
    if not negated and not (
        stream.accept_phrase("it's")
        or stream.accept_phrase("it is")
        or stream.accept_phrase("it was")
        or stream.accept_phrase("that card is")
        or stream.accept_phrase("that creature is")
    ):
        stream.reset(mark)
        return None

    spec = parse_object_filter(stream)
    if spec is None:
        # "it's blue" names no noun, because a test about a known object does
        # not need one.
        spec = parse_description(stream)
    if spec is None:
        stream.reset(mark)
        return None
    # The description came from a noun phrase, so it carries a quantity and a
    # zone it should not: this is a test on one known object, not a search.
    spec = _replace(spec, remembered=True, count=None, zones=frozenset())
    condition = Condition(
        kind=ConditionKind.REMEMBERED_MATCHES, filter=spec, text="it is ..."
    )
    if negated:
        return Condition(kind=ConditionKind.NOT, operands=(condition,), text="it isn't ...")
    return condition


def _happened_this_turn(stream: Stream):
    """"if an opponent lost 2 or more life this turn", "if you've cast two or
    more spells this turn", "if you attacked this turn".

    The trailing "this turn" is what makes it a question about history rather
    than about the board, and the engine keeps a per-turn tally to answer it.
    An amount ("3 or more life") and a count ("two or more spells") are both
    expressible; which one is meant depends on the verb.
    """
    from ..rules.kernel.events import EventKind
    from ..rules.kernel.query import Condition, ConditionKind, PlayerScope

    mark = stream.mark()
    if stream.accept("you've"):
        players = (YOU,)
    else:
        players = _condition_player(stream)
        if players is None:
            stream.reset(mark)
            return None
        stream.accept("has", "have")

    for phrases, event_name, counting, nouns in _THIS_TURN_EVENTS:
        for phrase in phrases:
            look = stream.mark()
            if not stream.accept_phrase(phrase):
                continue
            constraint = _condition_quantity(stream)
            if nouns:
                if not stream.accept(*nouns):
                    stream.reset(look)
                    continue
            elif constraint is not None:
                stream.reset(look)
                continue
            if not stream.accept_phrase("this turn"):
                stream.reset(look)
                continue
            if constraint is not None and constraint.comparison.name == "GE" and (
                constraint.value.constant == 1
            ):
                # "a spell", "one or more cards": it happened at all.
                constraint = None
            if any(p.scope is PlayerScope.EACH_PLAYER for p in players):
                stream.reset(mark)
                return None
            parts = tuple(
                Condition(
                    kind=ConditionKind.EVENT_THIS_TURN,
                    players=each,
                    constraint=constraint,
                    counter_type="count" if counting else "",
                    event_kinds=tuple(int(EventKind[name]) for name in event_name.split("|")),
                    text=f"{phrase} ... this turn",
                )
                for each in players
            )
            if len(parts) == 1:
                return parts[0]
            return Condition(kind=ConditionKind.OR, operands=parts, text=phrase)

    stream.reset(mark)
    return None


def _opponent_count(stream: Stream):
    """"you have two or more opponents" - the Battlebond land cycle.

    A question about the table, not the board, so none of the object-count
    conditions fit. Multiplayer is the default here and the answer is almost
    always yes, but a four-player game is exactly the setting this simulator
    exists to model, so it is asked properly rather than assumed.
    """
    from ..rules.kernel.query import (
        Condition,
        ConditionKind,
        NumericConstraint,
        PlayerFilter,
        PlayerScope,
    )

    mark = stream.mark()
    if not (stream.accept_phrase("you have") or stream.accept_phrase("you don't have")):
        stream.reset(mark)
        return None
    negated = stream.tokens[mark + 1].lower in ("don't", "do")

    amount = stream.accept_number()
    if amount is None:
        stream.reset(mark)
        return None
    at_least = True
    if stream.accept_phrase("or more"):
        at_least = True
    elif stream.accept_phrase("or fewer") or stream.accept_phrase("or less"):
        at_least = False

    if not stream.accept("opponent", "opponents"):
        stream.reset(mark)
        return None

    condition = Condition(
        kind=ConditionKind.PLAYER_COUNT,
        players=PlayerFilter(PlayerScope.EACH_OPPONENT),
        constraint=(
            NumericConstraint.at_least(amount)
            if at_least
            else NumericConstraint.at_most(amount)
        ),
        text="you have N opponents",
    )
    if negated:
        return Condition(
            kind=ConditionKind.NOT, operands=(condition,), text="you don't have N"
        )
    return condition


def _yours(spec):
    from dataclasses import replace

    from ..rules.kernel.query import ControllerRelation

    return replace(spec, controller=ControllerRelation.YOU, count=None)


@clause("base-pt")
def _base_pt(stream: Stream) -> Effect | None:
    """"Target creature has base power and toughness 4/4 until end of turn."

    Layer 7b, not 7c: it *sets* rather than modifies, so a +1/+1 counter
    applied afterwards still counts and an earlier anthem does not.
    """
    targets, targeted = parse_target(stream)
    if targets is None:
        return None
    stream.accept("also")
    if not (stream.accept("has", "have", "gets", "get")):
        return None
    from .base_size import size_after_has

    size = size_after_has(stream)
    if size is None:
        return None
    # "have base power and toughness X/X *and gain all creature types*" - the
    # same and-grant tail every other P/T clause reads.
    granted = _also_gains(stream)
    duration = _duration(stream)
    setting = Effect(
        EffectKind.SET_PT,
        targets=targets,
        amount=size[0],
        amount2=size[1],
        duration=duration,
        is_targeted=targeted,
        text="base power and toughness",
    )
    if not granted:
        return setting
    return Effect(
        EffectKind.SEQUENCE,
        children=(
            setting,
            Effect(
                EffectKind.GRANT_ABILITY,
                targets=targets,
                granted_abilities=granted,
                duration=duration,
                is_targeted=targeted,
                text="and gains " + ", ".join(a.keyword or a.text for a in granted),
            ),
        ),
        text="base power and toughness, and abilities",
    )


@clause("base-size-becomes")
def _base_size_becomes(stream: Stream) -> Effect | None:
    """"This creature's base power becomes equal to ..." (CR 613.4b)."""
    from .base_size import base_size_becomes

    return base_size_becomes(stream)


#: The marker that tells the compiler an ability is characteristic-defining.
#: Carried on the effect's text rather than in a new field because CDA-ness is
#: a property of the *ability* (CR 604.3), and the effect is what the clause
#: has to hand.
CDA_MARK = "cda: "


@clause("defined-pt")
def _defined_pt(stream: Stream) -> Effect | None:
    """"Its power and toughness are each equal to the number of ..." (CR 604.3).

    A characteristic-defining ability, which applies in layer 7a - before any
    other P/T effect, and everywhere the object is, not just on the
    battlefield. Reading it as an ordinary setting effect would put it in
    layer 7b and let a +1/+1 counter be overwritten by it.
    """
    mark = stream.mark()

    targets, targeted = parse_target(stream)
    if targets is None:
        if not stream.accept("its"):
            stream.reset(mark)
            return None
        targets, targeted = SELF, False
    else:
        stream.accept("'s")

    both = stream.accept_phrase("power and toughness")
    if not both and not stream.accept("power"):
        stream.reset(mark)
        return None
    stream.accept("are", "is")
    stream.accept("each")
    if not stream.accept_phrase("equal to"):
        stream.reset(mark)
        return None

    amount = parse_value(stream)
    if amount is None:
        stream.reset(mark)
        return None

    # "*Its power* is equal to X and its toughness is equal to that plus 1"
    # (Tarmogoyf). The two halves are one CDA, and the second is written
    # relative to the first - but it is often absent, because the card prints
    # a real toughness and defines only its power.
    if both:
        toughness = amount
    else:
        toughness = _defined_toughness(stream, amount)
        if toughness is None:
            toughness = Value(kind=ValueKind.UNCHANGED)

    return Effect(
        EffectKind.SET_PT,
        targets=targets,
        amount=amount,
        amount2=toughness,
        duration=Duration.PERMANENT,
        is_targeted=targeted,
        text=f"{CDA_MARK}power and toughness equal to {amount}",
    )


def _defined_toughness(stream: Stream, power: Value) -> Value | None:
    """The "and its toughness is equal to that plus 1" half."""
    from ..rules.kernel.query import ValueKind

    mark = stream.mark()
    stream.skip_punct(",")
    if not stream.accept("and"):
        stream.reset(mark)
        return None
    stream.accept("its")
    if not stream.accept("toughness"):
        stream.reset(mark)
        return None
    stream.accept("is", "are")
    if not stream.accept_phrase("equal to"):
        stream.reset(mark)
        return None

    # "that plus 1" - "that" is the power just read, so the toughness is an
    # arithmetic node over it rather than an independent count.
    if stream.accept("that"):
        if stream.accept("plus"):
            extra = parse_value(stream) or Value.of(1)
            return Value(kind=ValueKind.SUM, operands=(power, extra))
        if stream.accept("minus"):
            extra = parse_value(stream) or Value.of(1)
            return Value(kind=ValueKind.DIFFERENCE, operands=(power, extra))
        return power

    other = parse_value(stream)
    if other is None:
        stream.reset(mark)
        return None
    return other


@clause("becomes-type")
def _becomes_type(stream: Stream) -> Effect | None:
    """"This creature becomes a Human Warrior with base power and toughness 3/3."

    Layer 4 plus, usually, layer 7b. CR 205.1b: becoming a type *adds* it
    unless the card says "in addition to its other types" is absent - the
    common templating replaces creature types and keeps card types, which is
    what ADD_TYPE with subtypes expresses.
    """
    targets, targeted = parse_target(stream)
    if targets is None:
        return None

    # "Enchanted creature *loses all abilities and* is a green Elk creature
    # with base power and toughness 3/3." Lignify and its cycle put the layer
    # 6 removal first and use "is" rather than "becomes"; the clause read
    # neither, so the whole family failed.
    stripped = bool(
        stream.accept_phrase("loses all abilities and")
        or stream.accept_phrase("lose all abilities and")
    )
    if not stream.accept("becomes", "become") and not (
        stripped and stream.accept("is", "are")
    ):
        return None
    # "... creature *with base power and toughness 1/1*" is what it becomes
    # below (layer 7b), not a description of which creature.
    end = stream.mark()
    while end < len(stream.tokens) and not (
        stream.tokens[end].lower == "with" and end + 1 < len(stream.tokens) and stream.tokens[end + 1].lower == "base"
    ):
        end += 1
    words = Stream(stream.tokens[stream.mark() : end])
    spec = parse_object_filter(words)
    if spec is None:
        return None
    if len(spec.subtypes_any) > 1:
        return None  # "becomes a Plains or an Island" (Tundra Kavu): one of them
    stream.reset(stream.mark() + words.mark())

    effects = []
    if stripped:
        effects.append(
            Effect(
                EffectKind.REMOVE_ABILITIES,
                targets=targets,
                keywords=("*",),
                duration=Duration.PERMANENT,
                is_targeted=targeted,
                text="loses all abilities",
            )
        )
    # F85, CR 205.1a: "becomes a blue Frog", "is a green Elk creature" set
    # the types (the new ones replace the old of the same kind) unless the
    # sentence keeps them ("in addition to its other types", "still a ...":
    # CR 205.1b). The engine sets them for rule "replaces-types" (layer 4).
    end = stream.mark()
    while end < len(stream.tokens) and stream.tokens[end].text != ".":
        end += 1
    rest = " ".join(t.lower for t in stream.tokens[stream.mark() : end])
    keeps = "in addition to" in rest or "still" in rest.split()
    # "a green and white Citizen creature": the one noun, either way it is held.
    subtypes = spec.subtypes_all or spec.subtypes_any
    becoming = Effect(
        EffectKind.ADD_TYPE,
        targets=targets,
        types=spec.types_all,
        keywords=subtypes,
        duration=Duration.PERMANENT,
        is_targeted=targeted,
        rule="" if keeps else "replaces-types",
        text="becomes",
    )
    if not keeps and spec.types_all & CardType.ARTIFACT and spec.types_all & CardType.CREATURE:
        # "becomes an *artifact creature*" keeps all it was; only its creature
        # types go, where it is given others (CR 205.1b).
        effects.append(replace(becoming, keywords=(), rule=""))
        if subtypes:
            effects.append(replace(becoming, types=CardType.NONE, same_target=targeted))
    else:
        effects.append(becoming)
    # "becomes a *blue* Frog", "is a *green* Elk creature": the colour words
    # set its colour (CR 105.3, layer 5). They were read into the filter and
    # dropped, so Turn to Frog's Frog kept its own colours.
    colours = spec.colors_any | spec.colors_all
    if colours:
        effects.append(
            Effect(
                EffectKind.SET_COLOR,
                targets=targets,
                colors=colours,
                duration=Duration.PERMANENT,
                is_targeted=targeted,
                text="becomes " + colours.name.lower().replace("|", " and "),
            )
        )
    if stream.at_phrase("with base"):
        from .base_size import size_after_has

        stream.next()
        size = size_after_has(stream)
        if size is None:
            return None
        effects.append(
            Effect(
                EffectKind.SET_PT,
                targets=targets,
                amount=size[0],
                amount2=size[1],
                duration=Duration.PERMANENT,
                # The same "target" as the type change: without it "up to one
                # other target creature ... becomes a Lizard with base power
                # and toughness 4/4" set the base of whichever creature the
                # filter found, not the one targeted (CR 115.1).
                is_targeted=targeted,
                text="base power and toughness",
            )
        )

    # "and has indestructible", "and it loses all other abilities, card types,
    # and creature types" - the tails the transformation cycle writes. The
    # second says again what the leading "loses all abilities" already did.
    granted = _also_gains(stream)
    if granted:
        effects.append(
            Effect(
                EffectKind.GRANT_ABILITY,
                targets=targets,
                granted_abilities=granted,
                duration=Duration.PERMANENT,
                is_targeted=targeted,
                text="and has " + ", ".join(a.keyword or a.text for a in granted),
            )
        )
    if stream.accept("named"):
        # "... named Legitimate Businessperson": it loses the names it had and
        # has only that one (CR 612.8, layer 3).
        name = []
        while not stream.done and stream.peek().text not in (".", ","):
            name.append(stream.next().text)
        if not name:
            return None
        effects.append(
            Effect(
                EffectKind.TEXT_CHANGE,
                targets=targets,
                keywords=(" ".join(name),),
                rule="sets-name",
                duration=Duration.PERMANENT,
                is_targeted=targeted,
                text="is named " + " ".join(name),
            )
        )
    look = stream.mark()
    lost = _all_others_lost(stream)
    if "abilities" in lost and not any(effect.kind is EffectKind.REMOVE_ABILITIES for effect in effects):
        stream.reset(look)  # said nowhere else, so it isn't only said again

    duration = _duration(stream)
    return Effect(
        EffectKind.SEQUENCE,
        children=tuple(
            effect if duration is Duration.PERMANENT else _with_duration(effect, duration)
            for effect in effects
        ),
        text="becomes",
    )


#: Words that end the description of what something becomes.
_DESCRIPTION_ENDS = frozenset({"with", "in", "that's", "that", "until", "where", "for", ",", ".", "if", "gains", "gain", "loses"})
#: The ADD_TYPE rule for types that replace what was there (CR 205.1a).
_REPLACES_TYPES = "replaces-types"
#: The marker "It's still a land." leaves for ``_fold_still``.
_STILL = "still"



@clause("becomes-described")
def _becomes_described(stream: Stream) -> Effect | None:
    """"Target land becomes a 3/3 Elemental creature with haste", "it becomes a
    5/5 white Soldier creature that's still a planeswalker", "this creature
    becomes blue": the types in layer 4, the colours in layer 5, abilities in
    layer 6 and the power and toughness in layer 7b (CR 613.1d-f, 613.4b).

    New card types and creature types replace the old ones (CR 205.1a) unless
    the words keep them (CR 205.1b): "in addition to its other types", "still
    a land", "artifact creature" (which keeps all but the creature types)."""
    if stream.accept("it's", "they're"):
        # "Return it to the battlefield. It's a Demon in addition to its other types."
        targets, targeted = ObjectFilter(remembered=True), False
    else:
        targets, targeted = parse_target(stream)
        if targets is None:
            return None
        if not (stream.accept("becomes", "become") or (targets.remembered and stream.accept("is", "are"))):
            return None
    changes = _what_it_becomes(stream)
    if changes is None:
        return None
    duration = _duration(stream)
    # "Each noncreature artifact you control becomes a 4/4 artifact creature":
    # which ones is settled once (CR 611.2c), before the first change makes
    # them creatures; the others are about the same ones.
    group = not targeted and not targets.source_only and not targets.remembered
    children = tuple(
        replace(
            change,
            targets=ObjectFilter(remembered=True) if group and index else targets,
            is_targeted=targeted,
            duration=duration,
        )
        for index, change in enumerate(changes)
    )
    return Effect(EffectKind.SEQUENCE, children=children, text="becomes")


def _what_it_becomes(stream: Stream) -> list[Effect] | None:
    """The changes "a 3/3 red Dragon creature with flying in addition to its
    other types" makes, still without the object and the duration."""
    stream.accept("a", "an")
    legendary = bool(stream.accept("legendary"))  # "a legendary 4/4 red Dragon creature"
    token = stream.peek()
    size = None
    if token.kind is TokenKind.PT:
        stream.next()
        left, _, right = token.text.partition("/")
        size = (_pt_value(left), _pt_value(right))
    end = stream.mark()
    while end < len(stream.tokens) and stream.tokens[end].lower not in _DESCRIPTION_ENDS:
        end += 1
    if end == stream.mark():
        return None
    words = Stream(stream.tokens[stream.mark() : end])
    pair = _two_colours(words)  # "a blue and red Dragon"
    spec = parse_object_filter(words)
    if spec is not None and pair:
        spec = replace(spec, colors_all=spec.colors_all | pair)
    if spec is None or words.mark() == 0:
        # "Becomes blue", "becomes colorless": a colour and no noun.
        words = Stream(stream.tokens[stream.mark() : end])
        spec = _colours_alone(words)
        if spec is None:
            return None
    if legendary:
        spec = replace(spec, supertypes_all=spec.supertypes_all | Supertype.LEGENDARY)
    types, colours = spec.types_all, spec.colors_any | spec.colors_all
    subtypes = spec.subtypes_any + spec.subtypes_all
    plain = replace(
        spec, types_all=CardType.NONE, colors_any=Color.NONE, colors_all=Color.NONE, subtypes_any=(), subtypes_all=(),
        supertypes_all=type(spec.supertypes_all)(0), must_be_colorless=False, count=None, zones=ObjectFilter().zones,
    )
    if plain != ObjectFilter() or len(spec.subtypes_any) > 1:
        return None  # a description this reader doesn't know all of
    if size is not None and not (types & CardType.CREATURE or subtypes):
        return None
    stream.reset(stream.mark() + words.mark())

    kept = adds_colours = False
    granted: tuple = ()
    while True:
        look = stream.mark()
        whose = stream.accept_phrase("in addition to its") or stream.accept_phrase("in addition to their")
        if whose:
            if not stream.accept("other"):
                return None
            if stream.accept_phrase("colors and types") or (stream.accept("colors") and not (types or subtypes)):
                adds_colours = True
            elif not (stream.accept_phrase("creature types") or stream.accept("types")):
                return None
            kept = True
            continue
        if stream.accept("that's", "that") and (stream.at("still") or stream.accept("is", "are")):
            if not _still_words(stream):
                return None
            kept = True
            continue
        stream.reset(look)
        if stream.accept("with") or (granted and stream.accept("and")):
            if stream.accept_phrase("base power and toughness") or stream.accept_phrase("power and toughness"):
                token = stream.peek()
                if size is not None:
                    return None
                if stream.accept_phrase("each equal to"):
                    # "... each equal to its mana value": its own, whatever
                    # that is as this happens (CR 608.2h).
                    each_value = parse_value(stream)
                    if each_value is None:
                        return None
                    size = (each_value, each_value)
                    continue
                if token.kind is not TokenKind.PT:
                    return None
                stream.next()
                left, _, right = token.text.partition("/")
                size = (_pt_value(left), _pt_value(right))
                # "... 8/8, flying, and first strike", "... 2/3 and lifelink"
                look = stream.mark()
                if stream.accept(",") or stream.accept("and"):
                    more = () if stream.at("gains", "gain", "has", "loses") else _every_type_or_abilities(stream)
                    if more:
                        granted += more
                        continue
                    stream.reset(look)
                continue
            more = _every_type_or_abilities(stream)
            if more:
                granted += more
                continue
        stream.reset(look)
        more = _also_gains(stream)
        if not more:
            break
        granted += more
    none = stream.accept_phrase("and has no abilities") or stream.accept_phrase("and have no abilities")
    lost = "abilities" if none and not granted else _all_others_lost(stream)
    if lost and kept and not none:
        return None

    changes: list[Effect] = []
    if kept or not (types or subtypes):
        if types or subtypes or spec.supertypes_all:
            changes.append(Effect(EffectKind.ADD_TYPE, types=types, keywords=subtypes, text="becomes"))
    elif types & CardType.ARTIFACT and types & CardType.CREATURE:
        changes.append(Effect(EffectKind.ADD_TYPE, types=types, text="becomes"))
        if subtypes:
            changes.append(Effect(EffectKind.ADD_TYPE, keywords=subtypes, rule=_REPLACES_TYPES, text="becomes"))
    else:
        changes.append(Effect(EffectKind.ADD_TYPE, types=types, keywords=subtypes, rule=_REPLACES_TYPES, text="becomes"))
    if spec.supertypes_all:
        changes[0] = replace(changes[0], supertypes=spec.supertypes_all)
    if colours or spec.must_be_colorless:
        changes.append(Effect(
            EffectKind.SET_COLOR, colors=colours, rule="adds-colours" if adds_colours else "", text="becomes that color",
        ))
    if "abilities" in lost:
        # Before what it gains: "all *other* abilities" (CR 613.1f, 613.7).
        changes.append(Effect(EffectKind.REMOVE_ABILITIES, keywords=("*",), text="loses all other abilities"))
    if granted:
        changes.append(Effect(EffectKind.GRANT_ABILITY, granted_abilities=granted, text="and has " + ", ".join(a.keyword or a.text for a in granted)))
    if size is not None:
        changes.append(Effect(EffectKind.SET_PT, amount=size[0], amount2=size[1], text="base power and toughness"))
    return changes or None


def _all_others_lost(stream: Stream) -> str:
    """"... and loses all other card types and abilities", "..., and it loses
    all other card types": what goes, past what the new types replace anyway."""
    look = stream.mark()
    stream.skip_punct(",")
    stream.accept("and")
    stream.accept("it")
    for said in ("card types and abilities", "abilities and card types", "abilities, card types, and creature types", "abilities", "card types"):
        if stream.accept_phrase(f"loses all other {said}"):
            return said
    stream.reset(look)
    return ""


def _every_type_or_abilities(stream: Stream) -> tuple:
    """"haste", "vigilance, indestructible, and haste", "all creature types"."""
    from ..rules.cr600_spells_and_abilities.abilities import Ability, AbilityKind

    if _all_creature_types(stream):
        return (Ability(AbilityKind.STATIC, keyword="Changeling", text="changeling"),)
    return _quoted_run(stream)


def _two_colours(stream: Stream) -> Color:
    """The first of two or more colours joined by "and" before a noun: "blue
    and red Dragon", "white, blue, and black Sphinx". The last is left for the noun's reader."""
    found = Color.NONE
    while True:
        look = stream.mark()
        colour = _COLOUR_WORDS.get(stream.peek().lower)
        if colour is None:
            break
        stream.next()
        comma = stream.peek().text == ","
        if comma:
            stream.next()
        if not (stream.accept("and") or comma) or stream.peek().lower not in _COLOUR_WORDS:
            stream.reset(look)
            break
        found |= colour
    return found


def _colours_alone(stream: Stream) -> ObjectFilter | None:
    """"blue", "white and blue", "colorless" with no noun after it."""
    if stream.accept("colorless"):
        return ObjectFilter(must_be_colorless=True)
    colours = Color.NONE
    while True:
        one = _COLOUR_WORDS.get(stream.peek().lower)
        if one is None:
            return None
        stream.next()
        colours |= one
        look = stream.mark()
        if not stream.accept("and"):
            break
        if stream.peek().lower not in _COLOUR_WORDS:
            stream.reset(look)
            break
    return ObjectFilter(colors_any=colours)


_COLOUR_WORDS = {"white": Color.WHITE, "blue": Color.BLUE, "black": Color.BLACK, "red": Color.RED, "green": Color.GREEN}


def _still_words(stream: Stream) -> bool:
    """"still a land", "still artifacts", "still a Cave land"."""
    if not stream.accept("still"):
        return False
    stream.accept("a", "an")
    spec = parse_object_filter(stream)
    return spec is not None and bool(spec.types_all)


@clause("still-a")
def _still_a(stream: Stream) -> Effect | None:
    """"... becomes a 3/3 Elemental creature until end of turn. *It's still a
    land*": CR 205.1b, said about the change before it (``_fold_still``)."""
    if not (stream.accept("it's", "they're") or stream.accept_phrase("that land is")):
        return None
    if not _still_words(stream):
        return None
    return Effect(EffectKind.NOTHING, keywords=(_STILL,), text="it's still that type")


def _fold_still(effects: list[Effect]) -> bool:
    """Make the change of types just before keep what was there. False when
    there is none: the sentence would then be read and lost."""
    at = -2
    while -at <= len(effects) and effects[at].kind is EffectKind.NOTHING and effects[at].text == "where X is ...":
        at -= 1  # "..., where X is the number of Allies you control. It's still a land."
    if -at > len(effects):
        return False
    found = False

    def keep(effect: Effect) -> Effect:
        nonlocal found
        if effect.kind is EffectKind.ADD_TYPE:
            found = True
            return replace(effect, rule="" if effect.rule == _REPLACES_TYPES else effect.rule)
        return replace(effect, children=tuple(keep(c) for c in effect.children), otherwise=tuple(keep(c) for c in effect.otherwise))

    before = keep(effects[at])
    if not found:
        return False
    effects[at] = before
    effects.pop()
    return True


def _with_duration(effect: Effect, duration: Duration) -> Effect:
    from dataclasses import replace

    return replace(effect, duration=duration)


def _more_than_generic(symbols) -> tuple[str, ...]:
    """The mana of a cost change when it isn't all generic: "{U}{U}{U} less",
    "{B} more" (Even the Score, the Leeches) are about mana of those colours,
    not that much generic mana (CR 118.7a-d). Empty when it is."""
    if all(symbol.strip("{}").isdigit() or symbol == "{X}" for symbol in symbols):
        return ()
    return tuple(symbols)


@clause("costs-less")
def _costs_less(stream: Stream) -> Effect | None:
    """"This spell costs {1} less to cast." (CR 601.2f).

    A cost reduction, not a discount applied afterwards - the spell's mana
    value is unchanged, which matters for everything that asks.
    """
    from ..rules.cr100_game_concepts.cr106_mana import ManaCost, UnknownManaSymbol

    targets, _ = parse_target(stream)
    if targets is None:
        return None
    if not stream.accept("costs", "cost"):
        return None

    symbols = []
    while stream.peek().kind is TokenKind.SYMBOL:
        symbols.append(stream.next().text)
    amount = parse_value(stream) if not symbols else None
    if not (symbols or amount):
        return None

    reduction = 0
    if symbols:
        try:
            reduction = ManaCost.parse("".join(symbols)).mana_value
        except UnknownManaSymbol:
            return None
    # The word decides the sign, and it was being read and thrown away:
    # ``sign`` was hardcoded to 1, so every cost *reducer* in the format was
    # compiled as a cost *increase*. Urza's Incubator made creature spells
    # cost two more. The engine's convention is negative-is-cheaper, and both
    # cost_reductions and cost_increases read it that way.
    if stream.accept("less"):
        sign = -1
    elif stream.accept("more"):
        sign = 1
    else:
        return None
    stream.accept_phrase("to cast")
    stream.accept_phrase("to activate")

    if symbols == ["{X}"]:
        # "This spell costs {X} less to cast, where X is the greatest power
        # among creatures you control" (The Great Henge, Ghalta). {X} has
        # mana value 0, so this read as "costs 0 less"; X stays a variable
        # for the trailing definition to fill in (``_bind_x``, CR 107.3b).
        changed = Value(ValueKind.PRODUCT, operands=(Value.of(sign), Value(kind=ValueKind.X)))
    else:
        changed = Value.of(sign * (reduction or (amount.constant if amount else 0)))
    mana = _more_than_generic(symbols)
    if mana:
        changed = Value.of(sign)
    look = stream.mark()
    keywords: tuple[str, ...] = ()
    if (
        mana
        and sign < 0
        and stream.accept(".")
        and stream.accept_phrase("this effect reduces only the amount of colored mana you pay")
    ):
        # Edgewalker: what the cost has no such mana for doesn't come off its
        # generic mana, as it otherwise would (CR 118.7b, 118.7c).
        keywords = (COLORED_MANA_ONLY,)
    else:
        stream.reset(look)
    return Effect(
        EffectKind.MODIFY_COST,
        targets=targets,
        amount=changed,
        mana_produced=mana,
        keywords=keywords,
        duration=Duration.PERMANENT,
        text="costs less to cast",
    )


#: "This effect reduces only the amount of colored mana you pay", on the
#: MODIFY_COST effect it is about; the engine reads it by this name.
COLORED_MANA_ONLY = "colored mana only"


#: The engine's own spelling of the attack requirement, checked by
#: ``combat._must_attack``. A string rather than an ``Act`` because a
#: requirement is not a prohibition and the two live in different mechanisms.
ATTACKS_IF_ABLE = "Attacks each combat if able"


@clause("attacks-if-able")
def _attacks_if_able(stream: Stream) -> Effect | None:
    """"This creature attacks each combat if able." - a requirement (CR 508.1d).

    Requirements are not restrictions, and this clause used to emit one: an
    ``Act.ATTACK`` prohibition, which is the *opposite* card. A creature that
    must attack every combat became a creature that could never attack, and
    nothing downstream could tell, because a well-formed restriction is
    exactly what a "can't attack" card produces.

    ``Restriction`` has no requirement flag and should not grow one - CR 508.1d
    makes requirements a separate step of the declaration, which combat.py
    already implements by looking for this keyword on the attacker. So the
    grammar asks for the thing the engine already enforces.
    """
    targets, _ = parse_target(stream)
    if targets is None:
        return None
    if not stream.accept("attacks", "attack"):
        return None
    stream.accept_phrase("each combat")
    stream.accept_phrase("each turn")
    if not stream.accept_phrase("if able"):
        return None
    return Effect(
        EffectKind.GRANT_ABILITY,
        targets=targets,
        keywords=(ATTACKS_IF_ABLE,),
        duration=Duration.PERMANENT,
        text="attacks each combat if able",
    )


def _complement(spec: ObjectFilter) -> ObjectFilter | None:
    """"creatures with flying" -> "creatures without flying", or ``None``.

    ``Restriction.counterpart`` forbids the act when the other participant
    *matches* it, so a permission - "can block only X" - has to be written as
    the prohibition "can't block anything that is not X". That needs the
    complement of the filter, and ``ObjectFilter`` can only express the
    complement of one constraint at a time: there is no general negation, and
    inventing one by hand is how "can block only creatures with flying" became
    "can't block creatures with flying", which is the same card upside down.

    So exactly one constraint is inverted and everything else declines. The
    creature type itself is dropped first rather than inverted: the counterpart
    of a block is always an attacking creature, so "creature" narrows nothing.
    """
    from ..rules.kernel.enums import CardType as _CardType

    reduced = replace(spec, types_all=spec.types_all & ~_CardType.CREATURE)
    blank = ObjectFilter(zones=reduced.zones)

    for field, inverse in (
        ("has_keyword", "lacks_keyword"),
        ("subtypes_any", "subtypes_none"),
        ("subtypes_all", "subtypes_none"),
        ("named", "not_named"),
        ("types_all", "types_none"),
        ("types_any", "types_none"),
        ("colors_all", "colors_none"),
        ("colors_any", "colors_none"),
    ):
        value = getattr(reduced, field)
        if not value:
            continue
        # Every *other* constraint has to be at its default, or the complement
        # would quietly widen: "only green creatures you control" is not
        # "anything that is not green".
        if reduced != replace(blank, **{field: value}):
            return None
        return replace(blank, **{inverse: value})
    return None


@clause("can-block-only")
def _can_block_only(stream: Stream) -> Effect | None:
    """"This creature can block only creatures with flying."

    A restriction on what it may block, so everything *else* becomes illegal -
    the inverse of how it reads, and the inversion has to be done to the
    filter rather than assumed by the reader. See ``_complement``: where the
    engine cannot express the complement, this declines and the ability fails
    to parse, which leaves the creature blocking freely. That is a worse
    blocker than the card prints and a better one than the inverted reading
    gave, and unlike the inverted reading it is visible in the coverage report.
    """
    from ..rules.cr500_turn_structure.restrictions import Act, Restriction

    targets, _ = parse_target(stream)
    if targets is None:
        return None
    if not stream.accept("can"):
        return None
    if not stream.accept("block"):
        return None
    if not stream.accept("only"):
        return None
    allowed = parse_object_filter(stream)
    if allowed is None:
        return None
    forbidden = _complement(allowed)
    if forbidden is None:
        return None
    return Effect(
        EffectKind.RESTRICTION,
        targets=targets,
        restrictions=(
            Restriction(
                act=Act.BLOCK,
                subject=targets,
                counterpart=forbidden,
                text="can't block anything it isn't allowed to block",
            ),
        ),
        duration=Duration.PERMANENT,
        text="can block only",
    )


@clause("loses-keyword")
def _loses_keyword(stream: Stream) -> Effect | None:
    """"Target creature loses flying until end of turn." - layer 6, removal."""
    from ..rules.cr700_additional_rules.keywords import is_known

    targets, targeted = parse_target(stream)
    if targets is None:
        return None
    if not stream.accept("loses", "lose"):
        return None
    # "loses your choice of flying, first strike, or trample" and "loses
    # first strike or swampwalk" take away *one* of the list, chosen as the
    # effect resolves. Read as a list both lost every keyword named - a
    # stronger card - so the choice is declined until there is an opcode
    # that chooses.
    if stream.at_phrase("your choice of"):
        return None
    if stream.accept_phrase("all abilities"):
        # Every one it has, whatever gave it (CR 613.1f), and none "except" some.
        if stream.at("except"):
            return None
        return Effect(
            EffectKind.REMOVE_ABILITIES, targets=targets, keywords=("*",), duration=_duration(stream),
            is_targeted=targeted, text="loses all abilities",
        )

    names: list[str] = []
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
            break
        look = stream.mark()
        stream.skip_punct(",")
        if stream.accept("or"):
            return None
        stream.reset(look)
        stream.skip_punct(",")
        stream.accept("and")

    if not names:
        return None
    duration = _duration(stream)
    return Effect(
        EffectKind.REMOVE_ABILITIES,
        targets=targets,
        keywords=tuple(names),
        duration=duration,
        is_targeted=targeted,
        text="loses " + ", ".join(names),
    )


# ---------------------------------------------------------------------------
# "As ..." clauses, paying, and revealing
# ---------------------------------------------------------------------------


@clause("as-enters")
def _as_enters(stream: Stream) -> Effect | None:
    """"As this enchantment enters, choose a creature type." (CR 614.1b).

    An "as ... enters" effect is a replacement, made *as* the permanent
    enters rather than after - so nothing can respond and the choice is
    already made by the time anything sees the permanent.
    """
    if not stream.accept("as"):
        return None
    # "As *it* enters" - the pronoun form, used when an earlier sentence on
    # the same card already named the permanent. Read as the source, which is
    # what it refers to.
    if stream.accept("it"):
        pass
    else:
        subject = parse_object_filter(stream)
        if subject is None or not subject.source_only:
            return None
    if not stream.accept("enters", "enter"):
        return None
    stream.skip_punct(",")
    inner = parse_effects(stream)
    if inner is None:
        return None
    return Effect(
        EffectKind.SEQUENCE,
        children=tuple(inner),
        duration=Duration.PERMANENT,
        text="as this enters",
    )


@clause("choose-a-type")
def _choose_a_type(stream: Stream) -> Effect | None:
    """"Choose a creature type." / "Choose a color."

    The choice is recorded on the object for later sentences to read; the
    engine's mode machinery already stores exactly that.
    """
    if not stream.accept("choose"):
        return None
    stream.accept("a", "an")
    # "choose artifact, creature, enchantment, instant, or sorcery" - the
    # menu is written out instead of named. It is still a card type being
    # chosen, and which types are on the menu changes nothing the engine
    # records.
    look = stream.mark()
    listed = _listed_card_types(stream)
    if listed:
        return Effect(
            EffectKind.CHOOSE_QUALITY,
            players=YOU,
            keywords=("card type", *listed),
            text="choose a card type",
        )
    stream.reset(look)

    restriction: tuple[str, ...] = ()
    if stream.accept_phrase("odd or even"):
        kind = "odd or even"
    elif stream.tokens[0].lower == "as" and stream.accept("player", "opponent"):
        # "As this enters, choose a player" (Stuffy Doll): kept by the
        # permanent. A spell's own "choose an opponent" is for its next words.
        kind = stream.tokens[stream.pos - 1].lower
    elif (span := _number_span(stream)) is not None:
        kind, restriction = "number", span
    elif stream.accept_phrase("nonland card name"):
        # Pithing Needle, Meddling Mage: the engine records the name
        # (CHOOSE_QUALITY "card name", obj.chosenName); "nonland" narrows the
        # menu and rides along as a second keyword.
        kind, restriction = "card name", ("nonland",)
    elif (narrowed := _narrowed_card_name(stream)) is not None:
        kind, restriction = "card name", narrowed
    elif stream.accept_phrase("card name"):
        kind = "card name"
        if stream.accept_phrase("other than a basic land card name"):
            restriction = ("not basic land",)
    elif stream.accept_phrase("basic land type"):
        kind, restriction = "land type", ("basic",)
    elif stream.accept_phrase("creature type"):
        kind = "creature type"
    elif stream.accept_phrase("permanent type"):
        # CR 110.4: the six types a permanent may have.
        kind, restriction = "card type", ("Artifact", "Battle", "Creature", "Enchantment", "Land", "Planeswalker")
    elif stream.accept_phrase("card type"):
        kind = "card type"
    elif stream.accept_phrase("land type"):
        kind = "land type"
    elif stream.accept("color", "colour"):
        kind = "color"
        # "choose a color other than blue" (the Thriving lands): the colour
        # barred rides along as a second keyword, "not blue".
        look = stream.mark()
        if stream.accept("other") and stream.accept("than"):
            barred = stream.peek().lower
            if _colour_word(stream):
                restriction = (f"not {barred}",)
            else:
                stream.reset(look)
        else:
            stream.reset(look)
    else:
        return _choose_a_word(stream)

    # This used to be a CHOOSE_MODE with no children: an effect that recorded
    # nothing, so "the chosen type" in a later sentence had nothing to read.
    return Effect(
        EffectKind.CHOOSE_QUALITY,
        players=YOU,
        keywords=(kind, *restriction),
        text=f"choose a {kind}",
    )


def _number_span(stream: Stream) -> tuple[str, ...] | None:
    """"Choose a number", "a number between 1 and 10", "a number greater than
    0": the least and, if there is one, the greatest it may be (CR 107.1)."""
    mark = stream.mark()
    if not stream.accept("number"):
        return None
    if stream.accept("between"):
        least = stream.accept_number()
        most = stream.accept_number() if stream.accept("and") else None
        if least is not None and most is not None:
            return (str(least), str(most))
        stream.reset(mark)
        return None
    if stream.accept_phrase("greater than"):
        over = stream.accept_number()
        if over is not None:
            return (str(over + 1),)
        stream.reset(mark)
        return None
    return ("0",)


_COLOUR_NAMES = ("white", "blue", "black", "red", "green")
_BASIC_TYPES = ("Plains", "Island", "Swamp", "Mountain", "Forest")


def _choose_a_word(stream: Stream) -> Effect | None:
    """"Choose Khans or Dragons" (the Sieges): an anchor word (CR 607.2m),
    which the abilities after it ask about. "Choose black or red", "choose
    Island or Swamp": of a colour or a land type, those two."""
    words = []
    while True:
        token = stream.peek()
        if token.kind is not TokenKind.WORD or (words and words[-1] == "or") or token.lower == "or":
            return None
        words.append(stream.next().text)
        if stream.at("."):
            break
        joined = stream.accept(",")
        if not stream.accept("or") and not joined:
            return None
    if len(words) < 2:
        return None
    if all(word.lower() in _COLOUR_NAMES for word in words):
        kind = "color"
        words = [f"not {colour}" for colour in _COLOUR_NAMES if colour not in {w.lower() for w in words}]
    elif all(word in _BASIC_TYPES for word in words):
        kind = "land type"
    elif all(word[:1].isupper() for word in words):
        kind = "word"
    else:
        return None
    return Effect(EffectKind.CHOOSE_QUALITY, players=YOU, keywords=(kind, *words), text=f"choose a {kind}")


def _narrowed_card_name(stream: Stream) -> tuple[str, ...] | None:
    """"an artifact card name", "a creature card name", "a nonartifact,
    nonland card name": what the card named must be (CR 201.4)."""
    mark = stream.mark()
    words = []
    while stream.peek().lower in ("artifact", "creature", "nonartifact", "nonland", "noncreature"):
        words.append(stream.next().lower)
        stream.skip_punct(",")
    if words and stream.accept_phrase("card name"):
        return tuple(words)
    stream.reset(mark)
    return None


def _listed_card_types(stream: Stream) -> tuple[str, ...]:
    """A written-out menu of card types, "artifact, creature, or
    enchantment": those on it, or none for a single one."""
    from .nouns import TYPE_WORDS

    seen = []
    while True:
        stream.accept("or", "and")
        word = stream.peek().lower
        if word not in TYPE_WORDS:
            break
        stream.next()
        seen.append(word.capitalize())
        look = stream.mark()
        stream.skip_punct(",")
        if not stream.at("or", "and") and stream.peek().lower not in TYPE_WORDS:
            stream.reset(look)
            break
    return tuple(seen) if len(seen) >= 2 else ()


def _colour_word(stream: Stream) -> bool:
    """One colour name, for the "other than blue" tail."""

    if stream.peek().lower in COLOUR_WORDS:
        stream.next()
        return True
    return False


@clause("pay")
def _pay(stream: Stream) -> Effect | None:
    """"Pay {2}." and "Pay 3 life." as *effects*.

    Distinct from a cost: this appears inside a resolution - "you may pay
    {2}. If you do, ..." - where it is an action taken, not a price of
    activation.

    This used to emit MODIFY_COST, which is the opcode for *changing what
    other spells cost*. That turned "you may pay {1}" into "spells cost {1}
    more" - a completely different card that still ran, and the reason
    Rhystic Study taxed the table instead of drawing a card.
    """
    from ..rules.cr100_game_concepts.cr106_mana import ManaCost, UnknownManaSymbol
    from ..rules.cr100_game_concepts.cr118_costs import Cost, CostComponent, CostKind

    if not stream.accept("pay", "pays"):
        return None

    from .payments import pay_instruction

    chosen = pay_instruction(stream)
    if chosen is not None:
        return chosen

    symbols = _mana_run(stream)
    if symbols:
        try:
            mana = ManaCost.parse("".join(symbols))
        except UnknownManaSymbol:
            return None
        parts = [CostComponent(CostKind.MANA, mana=mana)]
        look = stream.mark()
        if stream.accept("and"):  # "pay {1} and 3 life" (Ripples of Undeath)
            life = parse_value(stream)
            if life is not None and stream.accept("life"):
                parts.append(CostComponent(CostKind.PAY_LIFE, amount=life))
            else:
                stream.reset(look)
        paid = Effect(
            EffectKind.PAY_COST,
            players=YOU,
            pay_cost=Cost(tuple(parts)),
            text="pay " + "".join(symbols),
        )
        look = stream.mark()
        if "{X}" in symbols and stream.accept(",") and stream.accept_phrase("where X is less than or equal to"):
            most = parse_value(stream)
            if most is None and stream.accept_phrase("the amount of life you gained"):
                most = Value(kind=ValueKind.EVENT_AMOUNT)  # Well of Lost Dreams: that time
            if most is None:
                return None
            return replace(paid, amount2=most)
        stream.reset(look)
        return paid

    amount = parse_value(stream)
    if amount is not None and stream.accept("life"):
        return Effect(
            EffectKind.LOSE_LIFE, players=YOU, amount=amount, text="pay life"
        )
    return None


@clause("reveal-hand")
def _reveal_hand(stream: Stream) -> Effect | None:
    """"Target player reveals their hand."."""
    players, targeted = parse_player_filter(stream)
    if players is None:
        return None
    if not stream.accept("reveals", "reveal"):
        return None
    if not (stream.accept_phrase("their hand") or stream.accept_phrase("your hand")):
        return None
    return Effect(
        EffectKind.REVEAL,
        players=players,
        from_zone=Zone.HAND,
        is_targeted=targeted,
        text="reveal hand",
    )


@clause("from-their-hand")
def _from_their_hand(stream: Stream) -> Effect | None:
    """"Target opponent reveals a card at random from their hand." (Goblin
    Secret Agent), "that player exiles a card from their hand at random"
    (Rona): a card of their own, which they choose unless it's at random
    (CR 701.20a, 608.2d). ``owner`` you is each one's own (``REVEAL`` and
    ``EXILE`` are done by the player named)."""
    who, targeted = parse_player_filter(stream)
    if who is None or who.scope is PlayerScope.YOU:
        return None
    if stream.accept("reveals", "reveal"):
        kind = EffectKind.REVEAL
    elif stream.accept("exiles", "exile"):
        kind = EffectKind.EXILE
    else:
        return None
    if not stream.at("a", "an", "two", "three", "x"):
        return None
    spec = parse_object_filter(stream)
    if (
        spec is None or spec.zones != frozenset({Zone.HAND}) or spec.count is None or spec.up_to
        or spec.owner not in (ControllerRelation.ANY, ControllerRelation.SPECIFIC) or spec.controller is not ControllerRelation.ANY
    ):
        return None
    spec = replace(spec, owner=ControllerRelation.YOU)
    if not targeted:
        return Effect(kind, players=who, targets=spec, text="from their hand")
    chosen = Effect(EffectKind.NOTHING, players=who, is_targeted=True, text="choose target")
    done = Effect(kind, players=PlayerFilter(PlayerScope.CHOSEN_PLAYER), targets=spec, text="from their hand")
    return Effect(EffectKind.SEQUENCE, children=(chosen, done), text="from their hand")


@clause("reveal-top")
def _reveal_top(stream: Stream) -> Effect | None:
    """"Reveal the top four cards of your library." (CR 701.20).

    The same instruction as looking at them, shown to everyone: the cards stay
    where they are and become the pile the next sentences choose among. It
    used to be read by a clause that could not get past the word "top", and
    what did read it produced a reveal of *this* object, so "reveal the top
    card of your library. If it's a creature card, put it into your hand"
    asked its question about the wrong card.
    """
    return _top_cards_pile(stream, ("reveal", "reveals"), reveal=True)


@clause("sacrifice-it")
def _sacrifice_it(stream: Stream) -> Effect | None:
    """"Sacrifice it." / "Sacrifice this creature." - the bare form.

    Distinct from the targeted form because "it" refers to whatever the
    previous sentence acted on, which the resolution remembers.
    """
    if not stream.accept("sacrifice", "sacrifices"):
        return None
    if not stream.accept("it", "them"):
        return None
    return Effect(EffectKind.SACRIFICE, targets=SELF, text="sacrifice it")


# ---------------------------------------------------------------------------
# Library manipulation
# ---------------------------------------------------------------------------


@clause("look-at-top")
def _look_at_top(stream: Stream) -> Effect | None:
    """"Look at the top four cards of your library."

    This was read as SCRY, which it is not: scrying *moves* the cards it
    rejects to the bottom (CR 701.22a), and the default agent bottoms
    anything it does not like, so "look at the top card" dug through the
    library, and Impulse's "put one of them into your hand" then took
    whatever the resolution happened to remember. Looking moves nothing. It
    sets the cards aside as a pile (``EffectKind.LOOK_AT_TOP``) that "one of
    them", "a creature card from among them" and "the rest" choose among.
    """
    return _top_cards_pile(stream, ("look", "looks"), reveal=False)


def _top_cards_pile(
    stream: Stream, verbs: tuple[str, ...], *, reveal: bool
) -> Effect | None:
    """[subject] look at / reveal "the top N cards of <whose> library".

    Whose library is said three ways, and each is kept: "your library" is
    the controller's; "target player's library" / "target opponent's
    library" is a player chosen as the ability is put on the stack (CR
    115.1); and a named subject's "their library" is that player's. Anything
    else - "each player's library", "that player's library" - names a player
    this cannot pin down and is left unread.
    """
    mark = stream.mark()
    subject, subject_targeted = parse_player_filter(stream)
    if not stream.accept(*verbs):
        stream.reset(mark)
        return None
    if not reveal and not stream.accept("at"):
        stream.reset(mark)
        return None
    # "Look at twice X cards from the top of your library" (Stargaze).
    scaled = scaled_amount(stream)
    if not (stream.accept_phrase("cards from the top") if scaled is not None else stream.accept_phrase("the top")):
        stream.reset(mark)
        return None
    amount = scaled or Value.of(1)
    if scaled is not None or stream.accept("card"):
        pass
    else:
        amount = parse_value(stream)
        if amount is None or not stream.accept("cards"):
            stream.reset(mark)
            return None
    if not stream.accept("of"):
        stream.reset(mark)
        return None

    players, targeted = None, False
    if stream.accept_phrase("your library"):
        players = YOU
        if subject is not None and subject.scope is not PlayerScope.YOU:
            stream.reset(mark)
            return None
    elif stream.accept_phrase("target player's library"):
        players, targeted = PlayerFilter(PlayerScope.TARGET_PLAYER), True
    elif stream.accept_phrase("target opponent's library"):
        players, targeted = PlayerFilter(PlayerScope.TARGET_OPPONENT), True
    elif (subject is None or subject.scope is PlayerScope.YOU) and stream.accept_phrase("that player's library"):
        players = PlayerFilter(PlayerScope.REFERRED_PLAYER)
    elif stream.accept_phrase("their library") or stream.accept_phrase(
        "his or her library"
    ):
        if subject is None or subject.scope not in (
            PlayerScope.TARGET_PLAYER,
            PlayerScope.TARGET_OPPONENT,
            PlayerScope.REFERRED_PLAYER,
        ):
            stream.reset(mark)
            return None
        players, targeted = subject, subject_targeted
    else:
        stream.reset(mark)
        return None
    if subject is not None and players is not subject and subject.scope is not (
        PlayerScope.YOU
    ):
        stream.reset(mark)
        return None

    return Effect(
        EffectKind.LOOK_AT_TOP,
        players=players,
        is_targeted=targeted,
        amount=amount,
        keywords=("reveal",) if reveal else (),
        text="reveal the top" if reveal else "look at the top",
    )


@clause("top-cards-until")
def _top_cards_until(stream: Stream) -> Effect | None:
    """"Reveal cards from the top of your library until you reveal a land
    card", "that player exiles cards from the top of their library until they
    exile a nonland card" (``EffectKind.TOP_CARDS_UNTIL``)."""
    who, targeted = parse_player_filter(stream)
    verb = "exile" if stream.at("exile", "exiles") else "reveal"
    if not stream.accept(verb, verb + "s") or not stream.accept_phrase("cards from the top of"):
        return None
    if stream.accept_phrase("your library"):
        if who is not None and who.scope is not PlayerScope.YOU:
            return None
        who = YOU
    elif who is None or not stream.accept_phrase("their library"):
        return None
    if not stream.accept("until"):
        return None
    if not (stream.accept_phrase("you") if who.scope is PlayerScope.YOU else stream.accept_phrase("they") or stream.accept_phrase("that player")):
        return None
    if not stream.accept(verb, verb + "s"):
        return None
    wanted, _ = parse_target(stream)
    if wanted is None or wanted.count is None or wanted.up_to or wanted.is_token or stream.at("with", "of", "for", "that", "or"):
        return None  # more is said of the card
    return Effect(
        EffectKind.TOP_CARDS_UNTIL,
        players=who,
        targets=replace(wanted, zones=frozenset()),
        is_targeted=targeted,
        keywords=(verb,),
        text=f"{verb} cards from the top until",
    )


_WHOSE_LIBRARY = (
    ("each player's", PlayerFilter(PlayerScope.EACH_PLAYER)),
    ("each opponent's", PlayerFilter(PlayerScope.EACH_OPPONENT)),
    ("that player's", PlayerFilter(PlayerScope.REFERRED_PLAYER)),
    ("target opponent's", PlayerFilter(PlayerScope.TARGET_OPPONENT)),
    ("target player's", PlayerFilter(PlayerScope.TARGET_PLAYER)),
)


def _of_the_library_shuffled(stream: Stream) -> bool:
    """"Shuffle your library, then exile the top card" (Urza, Lord High
    Artificer): of the library just named."""
    if not (stream.done or stream.at(".", ",")):
        return False
    before = [token.lower for token in stream.tokens[: stream.pos]]
    return " ".join(before[-9:-4]) == "shuffle your library , then"


@clause("exile-top")
def _exile_top(stream: Stream) -> Effect | None:
    """"Exile the top card of your library." - impulse draw's first half."""
    players, _ = parse_player_filter(stream)
    if not stream.accept("exile", "exiles"):
        return None
    stream.accept("the")
    if not stream.accept("top"):
        return None
    half = half_of_a_library(stream)
    amount = half or parse_value(stream) or Value.of(1)
    if half is None and not stream.accept("card", "cards"):
        return None
    if half is not None:
        if (players or YOU).scope is PlayerScope.YOU and half.operands[0].filter.owner is not ControllerRelation.YOU:
            return None
    elif stream.accept_phrase("of your library"):
        pass
    elif players is not None and stream.accept_phrase("of their library"):
        pass
    elif players is None or players.scope is PlayerScope.YOU:
        # "Exile the top card of each player's library" (Etali): theirs, not yours
        players = next((whose for words, whose in _WHOSE_LIBRARY if stream.accept_phrase(f"of {words} library")), None)
        if players is None and not _of_the_library_shuffled(stream):
            return None
    else:
        return None
    return Effect(
        EffectKind.EXILE,
        players=players or YOU,
        from_zone=Zone.LIBRARY,
        amount=amount,
        is_targeted=(players or YOU).scope in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT),
        text="exile from the top of a library",
    )


@clause("graveyard-to-library-bottom")
def _graveyard_to_library_bottom(stream: Stream) -> Effect | None:
    """"Up to one target player puts all the cards from their graveyard on
    the bottom of their library in a random order" (Endurance)."""
    who, targeted = parse_player_filter(stream)
    if who is None or not targeted or who.scope not in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT):
        return None
    if not stream.accept_phrase("puts all"):
        return None
    stream.accept("the")
    if not stream.accept_phrase("cards from their graveyard on the bottom of their library"):
        return None
    return Effect(
        EffectKind.PUT_ON_LIBRARY,
        targets=ObjectFilter(zones=frozenset({Zone.GRAVEYARD})),
        players=who,
        is_targeted=True,
        keywords=("bottom", *_library_order_words(stream)),
        text="put their graveyard on the bottom of their library",
    )


@clause("put-on-library")
def _put_on_library(stream: Stream) -> Effect | None:
    """"Put it on top of your library." / "... on the bottom of your library."."""
    if not stream.accept("put", "puts"):
        return None
    targets, targeted = parse_target(stream)
    if targets is None and not stream.accept("it"):
        if not stream.accept("them"):
            return None
    elif (nth := _nth_from_the_top(stream)) and (targets is None or targets.count in (None, 1)):
        # "Put target nonland permanent into its owner's library third from
        # the top" (Teferi, Hero of Dominaria; the God-Eternals' "it"): one
        # object, placed with N - 1 cards above it, or on the bottom of a
        # library with fewer than N cards (CR 401.7).
        return Effect(
            EffectKind.PUT_ON_LIBRARY,
            targets=targets,
            players=YOU,
            is_targeted=targeted,
            amount2=Value.of(nth),
            text="put into library nth from the top",
        )
    if not stream.accept("on"):
        return None
    stream.accept("the")
    # Top or bottom is the whole difference between Condemn and a card that
    # hands the attacker back as next turn's draw; it was accepted and dropped.
    bottom = stream.at("bottom")
    if not stream.accept("top", "bottom"):
        return None
    if not (
        stream.accept_phrase("of your library")
        or stream.accept_phrase("of their library")
        or stream.accept_phrase("of its owner's library")
    ):
        return None
    order = _library_order_words(stream)
    return Effect(
        EffectKind.PUT_ON_LIBRARY,
        targets=targets,
        players=YOU,
        is_targeted=targeted,
        keywords=("bottom", *order) if bottom else order,
        text="put on library",
    )


def _nth_from_the_top(stream: Stream) -> int:
    """"into its owner's library third from the top": N (second to tenth),
    else 0 with nothing read."""
    from .tokens import ORDINALS

    look = stream.mark()
    if _library_words(stream, "into"):
        n = ORDINALS.get(stream.peek().lower, 0)
        if n >= 2:
            stream.next()
            if stream.accept_phrase("from the top"):
                return n
    stream.reset(look)
    return 0


# ---------------------------------------------------------------------------
# Mana of any colour
# ---------------------------------------------------------------------------


@clause("add-any-colour")
def _add_any_colour(stream: Stream) -> Effect | None:
    """"Add one mana of any color." and "Add two mana in any combination".

    CR 106.6: the colour is chosen as the ability resolves, so the effect
    carries no colour and the pool records whatever was picked. Modelled as
    every colour being available, which is what "any" means at the point the
    payment is solved.
    """

    # "its controller adds an additional one mana of any color" (Fertile
    # Ground and the other aura land-enchantments): the maker is whoever the
    # trigger names, and "additional" says when, as in the symbol reader.
    mark = stream.mark()
    maker, maker_targeted = parse_player_filter(stream)
    if not stream.accept("add", "adds"):
        stream.reset(mark)
        return None
    look = stream.mark()
    if not (stream.accept("an", "a") and stream.accept("additional")):
        stream.reset(look)
        stream.accept("additional")

    # "Add *an amount of* mana of that color equal to your devotion" puts the
    # quantity after the colour instead of before it. Checked first, because
    # "an" tokenizes as the number one and the ordinary reader below would
    # take it as the amount and then fail on the word "amount".
    scaled = _amount_of_mana(stream)
    if scaled is not None:
        return scaled

    amount = parse_value(stream)
    if amount is None:
        return None
    if not stream.accept("mana"):
        return None
    if (
        stream.at_phrase("of the chosen color")
        or stream.at_phrase("of the chosen colour")
        or stream.at_phrase("of that color")
    ):
        # One recorded colour, not a menu: the chosen-colour reader's (F71).
        return None

    # CR 903.4: "in your commander's color identity" narrows the menu, and
    # the engine does the narrowing; the tail is otherwise swallowed with the
    # other colour tails, which offered Command Tower's owner all five.
    mark = stream.mark()
    in_identity = bool(
        stream.accept_phrase("of any color")
        and (
            stream.accept_phrase("in your commander's color identity")
            or stream.accept_phrase("in your commanders' color identity")
        )
    )
    stream.reset(mark)

    each = _each_its_own_colour(stream)
    colours = _mana_colour_source(stream) if each is None else each[0]
    if colours is None:
        return None

    return Effect(
        EffectKind.ADD_MANA,
        players=maker or YOU,
        # "Target player adds three mana ..." (Radiant Lotus): the player is
        # the target (CR 115.1).
        is_targeted=bool(maker_targeted),
        amount=amount,
        colors=colours,
        colors_in_commander_identity=in_identity,
        keywords=() if each is None else (each[1],),
        text="add mana of any color",
    )


# ---------------------------------------------------------------------------
# Control, regeneration, prevention
# ---------------------------------------------------------------------------


@clause("gain-control")
def _gain_control(stream: Stream) -> Effect | None:
    """"Gain control of target creature until end of turn." (CR 613.1b).

    "Target opponent gains control of ...", "that player gains control of
    ...", "each player gains control of all creatures they own": whoever is
    named does (the engine registers it as that player's). A targeted player
    is a target apart from a targeted object, so it is chosen first.
    """
    who, who_targeted = parse_player_filter(stream)
    if not stream.accept("gain", "gains"):
        return None
    if not stream.accept("control"):
        return None
    if not stream.accept("of"):
        return None
    targets, targeted = parse_target(stream)
    if targets is None:
        return None
    duration = _duration(stream)
    if who is not None and who.scope is PlayerScope.YOU:
        who = None
    effect = Effect(
        EffectKind.GAIN_CONTROL,
        targets=targets,
        players=PlayerFilter(PlayerScope.CHOSEN_PLAYER) if who_targeted else who,
        duration=duration,
        is_targeted=targeted,
        text="gain control",
    )
    if not who_targeted:
        return effect
    if who.scope not in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT):
        return None
    chosen = Effect(EffectKind.NOTHING, players=who, is_targeted=True, text="choose target")
    return Effect(EffectKind.SEQUENCE, children=(chosen, effect), text="gain control")


@clause("remove-from-combat")
def _remove_from_combat(stream: Stream) -> Effect | None:
    """"Remove target attacking creature you control from combat and untap
    it." (Reconnaissance; CR 506.4)."""
    if not stream.accept("remove"):
        return None
    targets, targeted = parse_target(stream)
    if targets is None or not stream.accept_phrase("from combat"):
        return None
    return Effect(EffectKind.REMOVE_FROM_COMBAT, targets=targets, is_targeted=targeted, text="remove from combat")


@clause("somebody-manifests")
def _somebody_manifests(stream: Stream) -> Effect | None:
    """"Its controller manifests the top card of their library." (Reality
    Shift; CR 701.40a): that player does, from their own library."""
    players, targeted = parse_player_filter(stream)
    if players is None or targeted or players.scope is PlayerScope.YOU:
        return None
    if not (stream.accept_phrase("manifests the top card of their library")):
        return None
    return Effect(EffectKind.MANIFEST, players=players, amount=Value.of(1), keywords=("manifest",), text="manifest")


#: How long an attack requirement lasts; "each combat", "if able" alone: as
#: long as the words around it say.
_ATTACKS_FOR = (
    ("this turn", Duration.END_OF_TURN),
    ("this combat", Duration.END_OF_COMBAT),
    ("each combat", Duration.PERMANENT),
)


@clause("attack-requirement")
def _attack_requirement(stream: Stream) -> Effect | None:
    """"Creatures your opponents control attack this turn if able.", "Target
    creature attacks this turn if able.", "this creature attacks that player
    this combat if able", "creatures your opponents control attack each
    combat if able and attack a player other than you if able" (CR 508.1d).

    A rule about the creatures, not a change to them: those that come later
    are under it too (CR 611.2c)."""
    from ..rules.cr500_turn_structure.restrictions import Act, Restriction

    targets, targeted = parse_target(stream)
    if targets is None or not stream.accept("attack", "attacks"):
        return None
    whom = None
    chosen = ()
    if stream.accept_phrase("a player"):
        whom = PlayerFilter(PlayerScope.EACH_PLAYER)
    elif not stream.at("this", "each", "if"):
        whom, whom_targeted = parse_player_filter(stream)
        if whom is None:
            return None
        if whom_targeted:
            if targeted and whom.scope not in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT):
                return None
            chosen = (Effect(EffectKind.NOTHING, players=whom, is_targeted=True, text="choose target"),)
            whom = PlayerFilter(PlayerScope.CHOSEN_PLAYER)
        elif whom.scope not in (PlayerScope.THAT_PLAYER, PlayerScope.REFERRED_PLAYER, PlayerScope.CHOSEN_PLAYER, PlayerScope.YOU):
            return None
    duration = Duration.PERMANENT
    for words, lasts in _ATTACKS_FOR:
        if stream.accept_phrase(words):
            duration = lasts
            break
    if not stream.accept_phrase("if able"):
        return None
    required = [Restriction(Act.ATTACK_IF_ABLE, players=whom, text="attack if able")]
    if stream.accept_phrase("and attack a player other than you if able") or stream.accept_phrase("and attacks a player other than you if able"):
        required.append(Restriction(Act.ATTACK_ANOTHER_IF_ABLE, players=YOU, text="attack a player other than you if able"))
    effect = Effect(
        EffectKind.RESTRICTION, targets=targets, is_targeted=targeted, duration=duration, restrictions=tuple(required),
        text="attacks if able",
    )
    return Effect(EffectKind.SEQUENCE, children=(*chosen, effect), text="attacks if able") if chosen else effect


#: On the marker "if that spell is countered this way, ...": where the spell
#: goes instead of its owner's graveyard (CR 701.6a, 614.1a).
_COUNTERED_TO = "countered to"


@clause("countered-this-way")
def _countered_this_way(stream: Stream) -> Effect | None:
    """"If that spell is countered this way, exile it instead of putting it
    into its owner's graveyard.", "... put it on top of its owner's library
    instead of into that player's graveyard.": the counter's own destination,
    folded into it (``_fold_countered``)."""
    if not (
        stream.accept_phrase("if that spell is countered this way")
        or stream.accept_phrase("if the spell is countered this way")
    ):
        return None
    stream.skip_punct(",")
    bottom = False
    then: tuple[Effect, ...] = ()
    if stream.at_phrase("exile it with"):
        # "... exile it with three time counters on it instead of ..." (Delay).
        both = _exile_with_counters(stream)
        if both is None:
            return None
        zone, then = Zone.EXILE, both.children[1:]
    elif stream.accept_phrase("exile it"):
        zone = Zone.EXILE
    elif stream.accept_phrase("put it into its owner's hand"):
        zone = Zone.HAND
    elif stream.accept_phrase("put it on top of its owner's library"):
        zone = Zone.LIBRARY
    elif stream.accept_phrase("put it on the bottom of its owner's library"):
        zone, bottom = Zone.LIBRARY, True
    else:
        return None
    if not stream.accept_phrase("instead of"):
        return None
    stream.accept_phrase("putting it")
    if not (
        stream.accept_phrase("into its owner's graveyard") or stream.accept_phrase("into that player's graveyard")
    ):
        return None
    return Effect(
        EffectKind.NOTHING, zone=zone, children=then,
        keywords=(_COUNTERED_TO, *(("bottom",) if bottom else ())), text="countered this way",
    )


@clause("exile-as-it-resolves")
def _exile_as_it_resolves(stream: Stream) -> Effect | None:
    """"(Whenever you cast an instant or sorcery spell,) *exile that card
    instead of putting it into your graveyard as it resolves*" (Feather):
    the spell still on the stack is marked, and goes to exile once it has
    resolved (CR 608.2n, 614.1a). What is done to the exiled card - counters,
    "if you do, ..." - is its ``children``."""
    if not stream.at("exile"):
        return None
    mark = stream.mark()
    both = _exile_with_counters(stream)
    if both is None:
        stream.reset(mark)
        exiled, then = _exile(stream), ()
    else:
        exiled, then = both.children[0], both.children[1:]
    if (
        exiled is None or exiled.is_targeted or exiled.targets is None or not exiled.targets.remembered
        or not stream.accept_phrase("instead of putting it into")
    ):
        return None
    if not (stream.accept_phrase("your graveyard") or stream.accept_phrase("a graveyard") or stream.accept_phrase("its owner's graveyard")):
        return None
    if not stream.accept_phrase("as it resolves"):
        return None
    return Effect(EffectKind.EXILE_AS_IT_RESOLVES, targets=exiled.targets, children=then, text="exile it as it resolves")


def _done_to_the_exiled(effects: list[Effect]) -> list[Effect]:
    """What follows "exile that card ... as it resolves" in the same run is
    about the card exiled, so it waits for it: "If you do, it becomes
    plotted", "Then if the exiled card doesn't have suspend, ..."."""
    for i, effect in enumerate(effects[:-1]):
        if effect.kind is EffectKind.EXILE_AS_IT_RESOLVES:
            rest = []
            for each in effects[i + 1 :]:
                rest.extend(each.children if each.kind is EffectKind.IF_YOU_DO and not each.otherwise else (each,))
            return [*effects[:i], replace(effect, children=(*effect.children, *rest))]
    return effects


def _fold_countered(effects: list[Effect]) -> bool:
    """Give the counter in the instruction before the marker its destination.
    False when there isn't exactly one."""
    marker = effects[-1]
    if len(effects) < 2 or sum(n.kind is EffectKind.COUNTER_SPELL for n in effects[-2].walk()) != 1:
        return False

    def mark(effect: Effect) -> Effect:
        if effect.kind is EffectKind.COUNTER_SPELL:
            return replace(
                effect, zone=marker.zone, children=marker.children, keywords=(*effect.keywords, *marker.keywords[1:])
            )
        return replace(
            effect,
            children=tuple(mark(c) for c in effect.children),
            otherwise=tuple(mark(c) for c in effect.otherwise),
        )

    effects[-2:] = [mark(effects[-2])]
    return True


@clause("regenerate")
def _regenerate(stream: Stream) -> Effect | None:
    """"Regenerate this creature." (CR 701.15).

    A replacement shield, not a heal: the next time it would be destroyed
    this turn, it taps, clears damage and is removed from combat instead.
    """
    if not stream.accept("regenerate"):
        return None
    targets, targeted = parse_target(stream)
    if targets is None:
        return None
    return Effect(
        EffectKind.REGENERATE,
        targets=targets,
        is_targeted=targeted,
        text="regenerate",
    )


@clause("copy")
def _copy(stream: Stream) -> Effect | None:
    """"Copy it", "Copy target instant or sorcery spell", "Copy that spell".

    A spell on the stack and a permanent on the battlefield are copied by
    different opcodes (CR 707.10 vs 707.2), and the noun phrase says which:
    anything scoped to the stack is a spell copy. Getting this backwards would
    put a copy of a spell onto the battlefield.
    """
    mark = stream.mark()
    who = YOU
    if stream.accept_phrase("that player"):
        who = PlayerFilter(PlayerScope.REFERRED_PLAYER)  # "that player copies it" (Bonus Round)
    if not stream.accept("copy", "copies"):
        stream.reset(mark)
        return None

    targets, targeted = parse_target(stream)
    if targets is None:
        stream.reset(mark)
        return None
    if targets.remembered and not targeted:
        stream.accept_phrase("or ability")  # "copy that spell or ability": whichever it was

    # "twice", "X times" (CR 107.3): how many copies. "For each ..." is read
    # by the tail every instruction shares.
    amount = _UNCOUNTED
    if stream.accept("twice"):
        amount = Value.of(2)
    else:
        look = stream.mark()
        times = parse_value(stream)
        if times is not None and stream.accept("times"):
            amount = times
        else:
            stream.reset(look)
    exceptions = _copy_exceptions(stream)  # CR 707.9, 707.10
    onto, each = _what_the_copy_targets(stream)

    # "You may choose new targets for the copy" is a rider on the copy (CR
    # 707.10c): the choice is made as the copy is created, and a copy keeps
    # the original's targets unless the effect allows it. It may sit in the
    # same sentence ("copy that spell, and you may choose new targets for the
    # copy") or open the next one ("Copy target instant or sorcery
    # spell. You may choose new targets for the copy."); either way it is
    # carried as the copy's MAY_CHOOSE_NEW_TARGETS keyword. The closing period
    # is left for the sentence reader.
    may_retarget = False
    look = stream.mark()
    if onto is not None:
        pass
    elif not stream.accept("."):
        stream.skip_punct(",")
        stream.accept("and")
    # "You may copy this spell *and may choose a new target for the copy*."
    if onto is None and (
        (stream.accept("you") or who is not YOU and stream.accept("they") or stream.at("may"))
        and stream.accept("may")
        and (stream.accept_phrase("choose new targets for") or stream.accept_phrase("choose a new target for"))
        and stream.accept("the", "that")
        and stream.accept("copy", "copies")
    ):
        may_retarget = True
    else:
        stream.reset(look)

    # "Copy this spell" is the spell still resolving; "copy it" of a permanent
    # that says so is a permanent.
    this_spell = targets.source_only and any(t.lower == "spell" for t in stream.tokens[mark : look])
    on_stack = targets.zones == frozenset({Zone.STACK}) or targets.remembered or this_spell
    from ..rules.cr700_additional_rules.cr707_faces import MAY_CHOOSE_NEW_TARGETS

    return Effect(
        EffectKind.COPY_SPELL if on_stack else EffectKind.COPY_PERMANENT,
        targets=targets,
        is_targeted=targeted,
        players=who,
        amount=amount,
        keywords=(MAY_CHOOSE_NEW_TARGETS,) if may_retarget and on_stack else (FOR_EACH_IT_COULD_TARGET,) if each else (),
        copy_except=exceptions,
        new_targets=onto,
        text="copy",
    ) if onto is None or on_stack else None


#: A copy for each player or object the spell could target (CR 707.10d).
FOR_EACH_IT_COULD_TARGET = "for each it could target"


def _what_the_copy_targets(stream: Stream) -> tuple[ObjectFilter | None, bool]:
    """"(copy that spell) *for each other creature you control that the spell
    could target. Each copy targets a different one of those creatures*" (CR
    707.10d), "... *The copy targets that token*" (CR 707.10e). What it may
    be, and whether there is a copy for each."""
    mark = stream.mark()
    if stream.accept_phrase("for each other"):
        start = stream.mark()
        end = next(
            (i for i in range(start, len(stream.tokens)) if stream.tokens[i].lower == "could"), None
        )
        if end is None:
            stream.reset(mark)
            return None, False
        words = [t.text for t in stream.tokens[start:end]]
        for said in (("that", "the", "spell"), ("that", "spell"), ("the", "spell"), ("the", "spell", "or", "ability"), ("that", "ability")):
            if tuple(w.lower() for w in words[-len(said):]) == said:
                words = words[: -len(said)]
                break
        else:
            stream.reset(mark)
            return None, False
        what = _every_one(" ".join(words))
        stream.reset(end)
        if what is None or not stream.accept_phrase("could target") or not stream.accept("."):
            stream.reset(mark)
            return None, False
        if not stream.accept_phrase("each copy targets a different one of those"):
            stream.reset(mark)
            return None, False
        while not stream.done and not stream.at("."):
            stream.next()
        return what, True
    if not stream.accept("."):
        stream.skip_punct(",")
        stream.accept("and")
    if stream.accept_phrase("the copy targets"):
        what, targeted = parse_target(stream)
        if what is not None and not targeted and (what.source_only or what.remembered):
            return what, False
    stream.reset(mark)
    return None, False


def _every_one(words: str) -> ObjectFilter | None:
    """"creature you control", "permanent or player": all of those, as one
    filter; or None."""
    players = words.lower().endswith(" or player")
    inner = Stream.of("a " + (words[: -len(" or player")] if players else words))
    what = parse_object_filter(inner)
    if what is None or not inner.done or what.up_to:
        return None
    return replace(what, count=None, includes_players=players or what.includes_players)


@clause("ability-cost-change")
def _ability_cost_change(stream: Stream) -> Effect | None:
    """"This ability costs {1} less to activate for each legendary creature
    you control." (the Kamigawa channel lands, and their cycle.)

    A cost modification aimed at *this ability* rather than at spells, which
    is why it cannot reuse the spell-cost clause: the thing being made cheaper
    is the ability the sentence sits in.
    """
    mark = stream.mark()
    own_ability = stream.accept_phrase("this ability costs")
    if not own_ability and not stream.accept_phrase("this spell costs"):
        stream.reset(mark)
        return None

    from .activation_costs import if_it_targets, of_the_target, price_change

    change = price_change(stream)
    if change is None:
        stream.reset(mark)
        return None
    amount, mana = change
    stream.accept_phrase("to activate")
    stream.accept_phrase("to cast")

    # "for each legendary creature you control" scales the reduction.
    from .nouns import parse_for_each

    look = stream.mark()
    per = of_the_target(stream) if stream.accept_phrase("for each") else None
    if per is None:
        stream.reset(look)
        per = parse_for_each(stream)
    look = stream.mark()
    if per is None and stream.accept(",") and stream.accept_phrase("where X is"):
        # "... where X is the power of the creature it targets"; any other X
        # is filled in as everywhere else (``_bind_x``).
        theirs = of_the_target(stream)
        if theirs is None:
            stream.reset(look)
        else:
            amount = _replace_x(amount, theirs)
    else:
        stream.reset(look)
    if per is not None:
        amount = Value(
            kind=ValueKind.PRODUCT,
            operands=(amount, per),
        )
    if_target = if_it_targets(stream)
    if own_ability:
        # It changes the cost of activating the ability it sits in (CR
        # 601.2f via 602.2b): asked as the cost is worked out, and nothing on
        # resolution, when a MODIFY_COST of the card itself would make the
        # card cheaper to *cast* (readings_queue.md: the channel lands).
        return _if_its_target(if_target, Effect(
            EffectKind.DUMMY,
            rule="activation-cost-change",
            amount=amount,
            mana_produced=mana,
            text=" ".join(t.text for t in stream.tokens[mark : stream.mark()]),
        ))
    return _if_its_target(if_target, Effect(
        EffectKind.MODIFY_COST,
        targets=SELF,
        amount=amount,
        mana_produced=mana,
        duration=Duration.PERMANENT,
        text="this ability costs less",
    ))


def _if_its_target(condition, effect: Effect) -> Effect:
    if condition is None:
        return effect
    return Effect(EffectKind.CONDITIONAL, condition=condition, children=(effect,), text="if it targets ...")


@clause("abilities-cost")
def _abilities_cost(stream: Stream) -> Effect | None:
    """"Activated abilities of creatures you control cost {2} less to activate"."""
    from .activation_costs import ability_costs

    return ability_costs(stream)


@clause("abilities-cost-floor")
def _abilities_cost_floor(stream: Stream) -> Effect | None:
    """"This effect can't reduce the mana in that cost to less than one mana"."""
    from .activation_costs import floor

    return floor(stream)


def _fold_cost_floor(effects: list[Effect]) -> bool:
    from .activation_costs import fold_floor

    return fold_floor(effects)


@clause("enter-as-copy")
def _enter_as_copy(stream: Stream) -> Effect | None:
    """"You may have this creature enter as a copy of any creature on the
    battlefield." (CR 706.2, applied as an entry replacement.)

    Clone, Spark Double, Phyrexian Metamorph and the rest of a large family.
    The choice is made as the permanent enters, so it is a replacement rather
    than a triggered ability - nothing ever sees the original.
    """
    mark = stream.mark()
    stream.accept("you")
    stream.accept("may")
    if not stream.accept("have"):
        stream.reset(mark)
        return None
    if not stream.accept("this"):
        stream.reset(mark)
        return None
    stream.accept(*SELF_NOUNS)
    if not stream.accept("enter", "enters"):
        stream.reset(mark)
        return None
    tapped = ("tapped",) if stream.accept("tapped") else ()
    if not (
        stream.accept_phrase("as a copy of") or stream.accept_phrase("as a copy")
    ):
        stream.reset(mark)
        return None

    spec = parse_object_filter(stream)
    if spec is None:
        stream.reset(mark)
        return None
    stream.accept_phrase("on the battlefield")

    return Effect(
        EffectKind.COPY_PERMANENT,
        targets=spec,
        players=YOU,
        copy_except=_copy_exceptions(stream),
        keywords=tapped,
        text="enters as a copy",
    )


@clause("become-a-copy-as-it-enters")
def _become_a_copy_as_it_enters(stream: Stream) -> Effect | None:
    """"As this artifact enters, *you may have it become a copy of any creature
    on the battlefield until end of turn, except it has haste*" (Cursed
    Mirror): the same choice, for a time (CR 614.1c, 707.2)."""
    mark = stream.mark()
    if not stream.accept("as") or not stream.accept("this"):
        stream.reset(mark)
        return None
    stream.accept(*SELF_NOUNS)
    if not stream.accept("enters") or not stream.accept(",") or not stream.accept_phrase("you may have it become a copy of"):
        stream.reset(mark)
        return None
    spec = parse_object_filter(stream)
    if spec is None:
        stream.reset(mark)
        return None
    stream.accept_phrase("on the battlefield")
    duration = _duration(stream)
    return Effect(
        EffectKind.COPY_PERMANENT, targets=spec, players=YOU, duration=duration, copy_except=_copy_exceptions(stream),
        text="enters as a copy",
    )


#: "You may choose new targets for the copy": about the copies just made.
_THE_COPIES = "new targets for the copies"


def _as_they_are_copied(effects: list[Effect]) -> list[Effect]:
    """"Copy target instant or sorcery spell, then return it to its owner's
    hand. You may choose new targets for the copy." (Narset's Reversal): the
    new targets are chosen as the copy is put on the stack (CR 707.10c), so
    the sentence belongs to the copies made before it - every one of them,
    when the instruction before it is a copy or a different number of copies
    "instead"."""
    from ..rules.cr700_additional_rules.cr707_faces import MAY_CHOOSE_NEW_TARGETS

    def chosen(effect: Effect) -> Effect:
        said = effect.kind is EffectKind.COPY_SPELL and MAY_CHOOSE_NEW_TARGETS not in effect.keywords
        return replace(
            effect,
            keywords=(*effect.keywords, MAY_CHOOSE_NEW_TARGETS) if said else effect.keywords,
            children=tuple(chosen(c) for c in effect.children),
            otherwise=tuple(chosen(c) for c in effect.otherwise),
        )

    out: list[Effect] = []
    for effect in effects:
        said = effect.children[0] if effect.kind is EffectKind.OPTIONAL and len(effect.children) == 1 else effect
        if said.kind is EffectKind.CHANGE_TARGETS and said.text == _THE_COPIES:
            copied = [i for i, e in enumerate(out) if any(n.kind is EffectKind.COPY_SPELL for n in e.walk())]
            if copied:
                out[copied[-1]] = chosen(out[copied[-1]])
                continue
        out.append(effect)
    return out


#: "Copy target spell, then return *it* to its owner's hand": the spell, while
#: "the copy" is what was made of it.
THE_COPIED_SPELL = "the copied spell"
_DONE_TO_IT = {
    EffectKind.RETURN_TO_HAND: "return", EffectKind.EXILE: "exile", EffectKind.MOVE_ZONE: "put",
    EffectKind.PUT_ON_LIBRARY: "put",
}  # fmt: skip


def _the_spell_copied(effects: list[Effect], tokens) -> list[Effect]:
    """Say of what is done to "it", "that spell" or "the spell you cast" after
    a spell was copied that it isn't done to the copy."""
    if not any(e.kind is EffectKind.COPY_SPELL for e in effects):
        return effects
    said = " ".join(token.lower for token in tokens)
    copied, out = False, []
    for effect in effects:
        verb = _DONE_TO_IT.get(effect.kind)
        if copied and verb and effect.targets is not None and effect.targets.remembered and re.search(
            rf"\bcopy\b.*\b{verb} (it|that spell|the spell)\b", said
        ):
            effect = replace(effect, keywords=(*effect.keywords, THE_COPIED_SPELL))
        copied = copied or effect.kind is EffectKind.COPY_SPELL
        out.append(effect)
    return out


@clause("retarget")
def _retarget(stream: Stream) -> Effect | None:
    """"Change the target of target spell or ability with a single target."

    And "You may choose new targets for target spell or ability", which is the
    same opcode asked politely.
    """
    mark = stream.mark()
    optional = False
    if stream.accept("you"):
        if not stream.accept("may"):
            stream.reset(mark)
            return None
        optional = True

    to_this = False
    if stream.accept_phrase("change the target of") or stream.accept_phrase(
        "change the targets of"
    ):
        pass
    elif stream.accept_phrase("change a target of"):
        to_this = True  # "change a target of target spell or ability to this creature" (Spellskite)
    elif stream.accept_phrase("choose new targets for"):
        look = stream.mark()
        if stream.accept("the") and stream.accept("copy", "copies"):
            # CR 707.10c: chosen as the copies are made (``_as_they_are_copied``).
            return Effect(EffectKind.CHANGE_TARGETS, targets=ObjectFilter(remembered=True), players=YOU, text=_THE_COPIES)
        stream.reset(look)
    else:
        stream.reset(mark)
        return None

    targets, targeted = parse_target(stream)
    if targets is None:
        stream.reset(mark)
        return None
    # "target spell *or ability*". An ability on the stack is not an object
    # the noun grammar reads, so the noun phrase stops at "spell" and leaves
    # the rest - which failed every card in this family.
    look = stream.mark()
    if stream.accept("or"):
        if stream.accept("ability", "abilities"):
            targets = replace(targets, is_ability=None)
        else:
            stream.reset(look)

    if stream.accept_phrase("with a single target"):
        targets = replace(targets, targets_only=True)  # CR 115.9a
    onto = None
    if stream.accept("to"):
        onto, aimed = parse_target(stream)
        if onto is None or aimed or not onto.source_only:
            stream.reset(mark)
            return None
    elif to_this:
        stream.reset(mark)
        return None
    effect = Effect(
        EffectKind.CHANGE_TARGETS,
        new_targets=onto,
        targets=targets,
        is_targeted=targeted,
        players=YOU,
        text="change targets",
    )
    if not optional:
        return effect
    return Effect(
        EffectKind.OPTIONAL, children=(effect,), players=YOU, text="you may"
    )


@clause("trigger-rider")
def _trigger_rider(stream: Stream) -> Effect | None:
    """"This ability triggers only once each turn." (CR 603.2f.)

    A sentence about the ability it sits in rather than about the board, so it
    produces no game action - but it has to be *read*, because an unread
    sentence fails the whole ability and takes the trigger with it. Whether the
    limit is enforced is the trigger's business; the compiler lifts it off this
    marker.
    """
    mark = stream.mark()
    if stream.accept_phrase("do this only once each turn"):
        return Effect(EffectKind.NOTHING, text=DO_THIS_ONCE_MARK)
    if not stream.accept_phrase("this ability triggers only"):
        stream.reset(mark)
        return None
    if not (
        stream.accept_phrase("once each turn")
        or stream.accept_phrase("once a turn")
    ):
        stream.reset(mark)
        return None
    return Effect(EffectKind.NOTHING, text=ONCE_EACH_TURN_MARK)


#: Marks the effect that carries a "triggers only once each turn" rider, so
#: the compiler can lift it onto the trigger where it belongs.
ONCE_EACH_TURN_MARK = "once each turn"

#: "Do this only once each turn." (CR 603.2h): about what the ability has just
#: offered, not about how often it triggers. The compiler puts it on that
#: instruction, as this keyword.
DO_THIS_ONCE_MARK = "do this once each turn"


@clause("exile-cards-of-a-target-player")
def _exile_cards_of_a_target_player(stream: Stream) -> Effect | None:
    """"Exile all creature cards from *target player's* graveyard" (Crypt
    Incursion), "exile all cards from target opponent's hand" (Hypnox)."""
    mark = stream.mark()
    if not stream.accept("exile") or not stream.at("all"):
        stream.reset(mark)
        return None
    spec = parse_object_filter(stream)
    if spec is not None and spec.count is None and not spec.up_to and stream.accept("from"):
        players, targeted = parse_player_filter(stream)
        zone = parse_zone(stream)
        if targeted and players.scope in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT) and zone in (Zone.GRAVEYARD, Zone.HAND):
            return Effect(
                EffectKind.EXILE,
                targets=replace(spec, zones=frozenset({zone})),
                players=players,
                is_targeted=True,
                text="exile a player's cards",
            )
    stream.reset(mark)
    return None


@clause("exile-graveyard")
def _exile_graveyard(stream: Stream) -> Effect | None:
    """"Exile target player's graveyard." - the whole zone, not a card in it.

    Bojuka Bog and the graveyard-hate family. The noun phrase names a *zone*
    belonging to a player, which the object grammar cannot express: it reads
    descriptions of objects, and "their graveyard" is a container.
    """
    mark = stream.mark()
    if not stream.accept("exile"):
        stream.reset(mark)
        return None

    players, targeted = parse_player_filter(stream)
    if players is None:
        stream.reset(mark)
        return None
    if not stream.accept("graveyard", "graveyards"):
        stream.reset(mark)
        return None

    # Whose graveyard. A targeted player is found as the instruction is
    # carried out (``targets_its_player``); anyone else has to be on the
    # filter, or "exile each opponent's graveyard" exiled yours as well
    # (Soul-Guide Lantern).
    owner = ControllerRelation.ANY
    if not targeted:
        owners = {
            PlayerScope.EACH_OPPONENT: ControllerRelation.OPPONENT,
            PlayerScope.YOU: ControllerRelation.YOU,
            PlayerScope.EACH_PLAYER: ControllerRelation.ANY,
        }
        if players.scope not in owners:
            stream.reset(mark)
            return None
        owner = owners[players.scope]

    return Effect(
        EffectKind.EXILE,
        targets=ObjectFilter(zones=frozenset({Zone.GRAVEYARD}), owner=owner),
        players=players,
        is_targeted=targeted,
        text="exile a graveyard",
    )


@clause("that-much")
def _that_much(stream: Stream) -> Effect | None:
    """"You lose life equal to that much", "target opponent loses that much
    life".

    "That much" refers to a quantity the sentence before it produced - the
    life gained, the damage dealt - which the resolution already remembers.
    Reanimate and the whole drain family are written this way.
    """
    mark = stream.mark()
    players, targeted = parse_player_filter(stream)
    if players is None:
        stream.reset(mark)
        return None

    if stream.accept("lose", "loses"):
        kind = EffectKind.LOSE_LIFE
    elif stream.accept("gain", "gains"):
        kind = EffectKind.GAIN_LIFE
    else:
        stream.reset(mark)
        return None

    # "loses that much life" and "lose life equal to that much" both occur.
    if stream.accept_phrase("that much life"):
        pass
    elif stream.accept("life") and stream.accept_phrase("equal to that much"):
        pass
    else:
        stream.reset(mark)
        return None

    return Effect(
        kind,
        players=players,
        amount=Value(kind=ValueKind.COUNT, filter=ObjectFilter(remembered=True)),
        is_targeted=targeted,
        text="that much life",
    )


@clause("for-each-colour")
def _for_each_colour(stream: Stream) -> Effect | None:
    """"For each color among permanents you control, add one mana of that
    color." (Bloom Tender, Faeburrow Elder and their family.)

    One mana per colour *present*, which is neither a fixed amount nor a count
    of permanents - two green permanents still make one green mana.
    """
    from ..rules.kernel.query import YOU

    mark = stream.mark()
    if not stream.accept_phrase("for each color among") and not (
        stream.accept_phrase("for each colour among")
    ):
        stream.reset(mark)
        return None
    spec = parse_object_filter(stream)
    if spec is None:
        stream.reset(mark)
        return None
    stream.skip_punct(",")

    if not stream.accept("add", "adds"):
        stream.reset(mark)
        return None
    stream.accept("one", "a", "an")
    stream.accept("mana")
    if not _mana_colour_source(stream):
        stream.reset(mark)
        return None

    # One mana of each colour present, not any colours: the colours are free
    # until the engine computes them; tracked as a mana-colour-limit dummy.
    stream.mana_limit = (stream.mark(), "one-of-each-colour-among", spec, " ".join(t.text for t in stream.tokens[mark:stream.mark()]))
    return Effect(
        EffectKind.ADD_MANA,
        players=YOU,
        amount=Value(kind=ValueKind.COLOURS_AMONG, filter=spec),
        colors=_any_colour(),
        text="one mana of each colour present",
    )


@clause("protection-chosen-colour")
def _protection_chosen_colour(stream: Stream) -> Effect | None:
    """"Target creature you control gains protection from the color of your
    choice until end of turn." (Mother of Runes, Giver of Runes, Gods
    Willing; CR 702.16.)

    The colour is chosen as the instruction resolves, which the engine can't
    do yet: a ``protection-chosen-colour`` dummy carrying what it needs - who
    (``targets``, ``is_targeted``) and for how long (``duration``).
    """
    mark = stream.mark()
    targets, targeted = parse_target(stream)
    if targets is None:
        stream.reset(mark)
        return None
    if not stream.accept("gains", "gain", "has", "have"):
        stream.reset(mark)
        return None
    if not stream.accept_phrase("protection from"):
        stream.reset(mark)
        return None
    # "Protection from colorless or from the color of your choice" (Giver of Runes).
    other = next((word for word in ("colorless", "artifacts") if stream.accept_phrase(f"{word} or from")), None)
    if not (stream.accept_phrase("the color of your choice") or stream.accept_phrase("the colour of your choice")):
        stream.reset(mark)
        return None
    duration = _duration(stream)
    return Effect(
        EffectKind.DUMMY,
        rule="protection-chosen-colour",
        targets=targets,
        is_targeted=targeted,
        keywords=(other,) if other else (),
        duration=duration,
        text=f"gains protection from {other + ' or from ' if other else ''}the color of your choice",
    )


_NTH = {"first": 1, "second": 2, "third": 3}
_CAST_FROM = {
    "from exile": ({Zone.EXILE}, ()),
    "from your graveyard": ({Zone.GRAVEYARD}, ()),
    "from your hand": ({Zone.HAND}, ()),
    "from your graveyard or from exile": ({Zone.GRAVEYARD, Zone.EXILE}, ()),
    "from anywhere other than your hand": ((), {Zone.HAND}),
}


@clause("spells-by-how-they-were-cast")
def _spells_by_how_they_were_cast(stream: Stream) -> Effect | None:
    """"Spells you cast *from exile* have convoke", "*The first* creature
    spell you cast *each turn* costs {2} less to cast" (Shadow in the Warp),
    and "... have affinity for artifacts": read without where it is cast from
    and which of the turn's it is, which are then asked of the spell."""
    from ..rules.kernel.query import ControllerRelation as Relation

    nth = 0
    if stream.at("the") and stream.peek(1).lower in _NTH:
        stream.next()
        nth = _NTH[stream.next().lower]
    else:
        stream.accept("each")
    words = [token.lower for token in stream.tokens[stream.mark() :]]
    at = next((i for i, word in enumerate(words) if word in ("spell", "spells")), None)
    if at is None or at > 8 or words[at + 1 : at + 3] != ["you", "cast"] or "." in words[:at]:
        return None
    noun = stream.tokens[stream.mark() : stream.mark() + at]
    stream.reset(stream.mark() + at + 3)
    places: tuple = ((), ())
    for phrase in sorted(_CAST_FROM, key=len, reverse=True):
        if stream.accept_phrase(phrase):
            places = _CAST_FROM[phrase]
            break
    if bool(nth) != stream.accept_phrase("each turn"):
        return None
    of = Stream.of("spells you cast").tokens[:3]
    limits = []
    while not nth and stream.at("with") and not stream.at_phrase("with {X}"):  # "with mana value 7 or greater"
        while not stream.done and not stream.at("have", "has", "cost", "costs", "."):
            limits.append(stream.next())
    verb = stream.next().lower
    rest = {"has": "have", "have": "have", "cost": "cost", "costs": "cost"}.get(verb)
    if rest is None:
        return None
    if rest == "have" and stream.accept_phrase("affinity for"):
        counted = parse_object_filter(stream)
        if counted is None or counted.zones != frozenset({Zone.BATTLEFIELD}):
            return None
        spec = parse_object_filter(Stream(tokens=[*noun, *of, *limits, *Stream.of(".").tokens[:1]]))
        if spec is None or spec.is_ability is not False:
            return None
        yours = Value(kind=ValueKind.COUNT, filter=replace(counted, count=None, controller=Relation.YOU))
        act = Effect(
            EffectKind.MODIFY_COST, targets=replace(spec, count=None), amount=Value(kind=ValueKind.PRODUCT, operands=(Value.of(-1), yours)), text="have affinity"
        )
    elif nth or any(places):
        twice = [token.lower for token in stream.tokens[stream.mark() : stream.mark() + 6]] == ['"', "cascade", ",", "cascade", ".", '"']
        said = Stream.of("cascade").tokens[:1] if twice else stream.tokens[stream.mark() :]
        sentence = Stream(tokens=[*noun, *of, *limits, *Stream.of(rest).tokens[:1], *said])
        inner = len(sentence.tokens) - len(said)
        act = parse_effect(sentence)
        if act is None or sentence.mark() <= inner:
            return None
        if twice:  # CR 702.85c: each instance triggers separately (Zhulodok, Void Gorger)
            act = replace(act, granted_abilities=act.granted_abilities * 2)
            stream.reset(stream.mark() + 6)
        else:
            stream.reset(stream.mark() + sentence.mark() - inner)
    else:
        return None
    if act.kind not in (EffectKind.GRANT_ABILITY, EffectKind.MODIFY_COST) or act.targets is None or act.targets.is_ability is not False:
        return None
    asked = replace(act.targets, zones=frozenset({Zone.STACK}), cast_from=frozenset(places[0]), not_cast_from=frozenset(places[1]), nth_cast=nth)
    return replace(act, targets=asked)


@clause("cards-have-flash")
def _cards_have_flash(stream: Stream) -> Effect | None:
    """"Creature cards you own that aren't on the battlefield have flash"
    (Teferi, Mage of Zhalfir): what flash does for a card is let its owner
    cast it whenever they could cast an instant (CR 702.8a)."""
    from ..rules.cr500_turn_structure.restrictions import Act, Restriction

    if not stream.accept_phrase("creature cards you own that aren't on the battlefield have flash"):
        return None
    yours = ObjectFilter(types_all=CardType.CREATURE, zones=frozenset(), owner=ControllerRelation.YOU)
    return Effect(
        EffectKind.PERMISSION,
        targets=yours,
        players=YOU,
        restrictions=(Restriction(act=Act.CAST_AS_THOUGH_FLASH, subject=yours, players=YOU, text="cast as though it had flash"),),
        text="may cast as though it had flash",
    )


@clause("becomes-colour-of-your-choice")
def _becomes_colour_of_your_choice(stream: Stream) -> Effect | None:
    """"This creature becomes the color of your choice until end of turn"
    (Spiritmonger; CR 105.3): one colour, chosen as it resolves, in place of
    the ones it had. "The color or colors of your choice" (Prismatic Lace)
    is another choice, left unread."""
    targets, targeted = parse_target(stream)
    if targets is None or targets.includes_players:
        return None
    if not stream.accept("becomes", "become"):
        return None
    if not (stream.accept_phrase("the color of your choice") or stream.accept_phrase("the colour of your choice")):
        return None
    return Effect(
        EffectKind.SET_COLOR,
        targets=targets,
        is_targeted=targeted,
        keywords=("colour-of-your-choice",),
        duration=_duration(stream),
        text="becomes the color of your choice",
    )


@clause("windfall")
def _windfall(stream: Stream) -> Effect | None:
    """Jace's Archivist: what Windfall does, in an activated ability."""
    words = "each player discards their hand, then draws cards equal to the greatest number of cards a player discarded this way"
    if not all(stream.accept(token.lower) for token in Stream.of(words).tokens if token.text):
        return None
    return Effect(EffectKind.DUMMY, rule="discards-counted-cards", text=words[0].upper() + words[1:] + ".")


@clause("your-graveyard-exiled-this-turn")
def _your_graveyard_exiled_this_turn(stream: Stream) -> Effect | None:
    """"If a card would be put into your graveyard from anywhere this turn,
    exile that card instead." as an instruction (Magus of the Will, Forgotten
    Cellar): a replacement for the rest of the turn (CR 614.1a)."""
    if not stream.accept_phrase("if a card would be put into your graveyard from anywhere this turn"):
        return None
    stream.skip_punct(",")
    if not (stream.accept_phrase("exile that card instead") or stream.accept_phrase("exile it instead")):
        return None
    return Effect(
        EffectKind.DUMMY, rule="graveyard-replacement",
        text="If a card would be put into your graveyard from anywhere this turn, exile that card instead.",
    )


@clause("exiled-cards-owner")
def _exiled_cards_owner(stream: Stream) -> Effect | None:
    """"When this creature leaves the battlefield, *the exiled card's owner*
    creates an X/X blue Illusion creature token, where X is the mana value of
    the exiled card" (Skyclave Apparition): the card the other ability exiled
    (CR 607.2a) is named first, then what its owner does, or may do with it."""
    if "exile" in {token.lower for token in stream.tokens[: stream.mark()]} or not stream.accept_phrase("the exiled card's owner"):
        return None
    it = ObjectFilter(remembered=True)
    who = PlayerFilter(PlayerScope.REMEMBERED_OWNER)
    if stream.accept_phrase("may cast that card without paying its mana cost"):
        act = Effect(EffectKind.CAST_WITHOUT_PAYING, targets=it, players=who, text="they cast it free")
    elif stream.accept_phrase("manifests dread"):
        act = Effect(EffectKind.MANIFEST, players=who, keywords=("manifest dread",), text="manifest dread")
    elif stream.accept("creates"):
        end = next((i for i in range(stream.mark(), len(stream.tokens)) if stream.tokens[i].text == ","), len(stream.tokens))
        sentence = replace(stream, tokens=[*Stream.of("create").tokens[:1], *stream.tokens[stream.mark() : end], *Stream.of(".").tokens[:1]], pos=0)
        act = parse_effect(sentence)
        if act is None or act.kind is not EffectKind.CREATE_TOKEN or not sentence.at("."):
            return None
        stream.reset(end)
        if not (stream.accept(",") and stream.accept_phrase("where X is the mana value of the exiled card")):
            return None
        size = Value(kind=ValueKind.TOTAL_AMONG, filter=replace(it, zones=frozenset({Zone.EXILE})), operands=(Value(kind=ValueKind.MANA_VALUE, of_affected=True),))
        act = replace(_substitute_x(act, size), players=who)
    else:
        return None
    named = Effect(EffectKind.NOTHING, targets=replace(it, zones=frozenset({Zone.EXILE})), text="the exiled card")
    return Effect(EffectKind.SEQUENCE, children=(named, act), text="what the exiled card's owner does")


#: The kind a limit on X stays when nothing here pays {X}: a spell's is announced.
_X_AT_MOST = "x-value-limited"


@clause("x-at-most")
def _x_at_most(stream: Stream) -> Effect | None:
    """"You may pay {X}. If you do, draw X cards. *X can't be greater than the
    amount of life you gained this turn*" (Shanna, Purifying Blade)."""
    if stream.mark() == 0 or not stream.accept_phrase("X can't be greater than"):
        return None
    most = parse_value(stream)
    return None if most is None else Effect(EffectKind.DUMMY, amount=most, rule=_X_AT_MOST, text="X can't be greater")


def _limited_x(effects: list[Effect]) -> list[Effect]:
    """The {X} paid in an earlier sentence, held to what the last one, "X
    can't be greater than ...", says; it sits inside the "if you do" before it."""
    def without(run: list[Effect]) -> tuple[list[Effect], Value | None]:
        last = run[-1] if run else None
        if last is None:
            return run, None
        if last.kind is EffectKind.DUMMY and last.rule == _X_AT_MOST:
            return run[:-1], last.amount
        if last.kind in (EffectKind.IF_YOU_DO, EffectKind.REFLEXIVE_TRIGGER):
            inner, limit = without(list(last.children))
            if limit is not None:
                return [*run[:-1], replace(last, children=tuple(inner))], limit
        return run, None

    rest, limit = without(list(effects))
    found = 0

    def held(effect: Effect) -> Effect:
        nonlocal found
        if effect.kind is EffectKind.PAY_COST and "{X}" in effect.text:
            found += 1
            return replace(effect, amount2=limit)
        return replace(effect, children=tuple(map(held, effect.children))) if effect.children else effect

    if limit is None:
        return effects
    done = [held(effect) for effect in rest]
    return done if found == 1 else effects


@clause("isnt-a-type")
def _isnt_a_type(stream: Stream) -> Effect | None:
    """"As long as your devotion to red is less than five, this isn't a
    creature." (The Theros gods; CR 205.1, 613.1d.)

    The card type is removed while the condition holds; the condition is the
    static ability's, read by the "as long as" wrapper. Only a bare card type
    ("a creature"), nothing that would need a filter.
    """
    mark = stream.mark()
    targets, targeted = parse_target(stream)
    if targets is None:
        stream.reset(mark)
        return None
    if not (stream.accept("isn't") or stream.accept_phrase("is not")):
        stream.reset(mark)
        return None
    stream.accept("a", "an")
    spec = parse_object_filter(stream)
    if spec is None or not spec.types_all or spec != ObjectFilter(types_all=spec.types_all, zones=spec.zones):
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.REMOVE_TYPE,
        targets=targets,
        types=spec.types_all,
        is_targeted=targeted,
        text="isn't a " + spec.describe(),
    )


@clause("in-addition-to-types")
def _in_addition_to_types(stream: Stream) -> Effect | None:
    """"Each land is a Swamp in addition to its other land types." (CR 205.1b.)

    Layer 4 type addition, written as a copula rather than as a verb -
    "*is* a Swamp", not "becomes a Swamp" - which is why the "becomes" clause
    never saw it. Urborg, Yavimaya, Dryad of the Ilysian Grove, Maskwood Nexus
    and every "is an X in addition" line share this shape.
    """
    mark = stream.mark()
    targets, targeted = parse_target(stream)
    if targets is None:
        stream.reset(mark)
        return None

    if not stream.accept("is", "are", "becomes", "become"):
        stream.reset(mark)
        return None

    # "This creature is *the chosen type* in addition to its other types."
    # The type is not named on the card - it was chosen as the permanent
    # entered - so there is no noun phrase here to read, only a reference.
    if stream.accept_phrase("the chosen type") or stream.accept_phrase("the chosen creature type"):
        keeps = any(
            stream.accept_phrase(f"in addition to {whose} other {kinds}")
            for whose in ("its", "their")
            for kinds in ("types", "creature types")
        )
        if not keeps and not stream.at(".") and not stream.done:
            stream.reset(mark)
            return None
        return Effect(
            EffectKind.ADD_TYPE,
            targets=targets,
            types=CardType.NONE,
            of_chosen_type=True,
            duration=_duration(stream),
            is_targeted=targeted,
            # CR 205.1a: without "in addition", it replaces those of its kind.
            rule="" if keeps else _REPLACES_TYPES,
            text="is the chosen type" + (" in addition to its other types" if keeps else ""),
        )
    if stream.accept_phrase("the chosen color"):
        keeps = stream.accept_phrase("in addition to its other colors") or stream.accept_phrase("in addition to their other colors")
        return Effect(
            EffectKind.SET_COLOR,
            targets=targets,
            colors_chosen=True,
            duration=_duration(stream),
            is_targeted=targeted,
            rule="adds-colours" if keeps else "",  # CR 105.3
            text="is the chosen color" + (" in addition to its other colors" if keeps else ""),
        )
    if stream.accept_phrase("every creature type") or stream.accept_phrase("all creature types"):
        # Every one there is, as changeling (CR 702.73a) but in layer 4: no
        # list of subtypes says that.
        return Effect(
            EffectKind.ADD_TYPE,
            targets=targets,
            types=CardType.NONE,
            duration=_duration(stream),
            is_targeted=targeted,
            rule="every-creature-type",
            text="is every creature type",
        )

    # "every basic land type" - all of them, rather than a named one.
    every = stream.accept_phrase("every basic land type")
    described = stream.mark()
    spec = None if every else parse_object_filter(stream)
    if spec is not None and replace(spec, types_all=CardType.NONE, subtypes_all=(), zones=ObjectFilter().zones, count=None) != ObjectFilter():
        # "is a creature *with base power and toughness 5/5* in addition to
        # its other types" (Ensoul Artifact), "is a *black* Zombie ...": more
        # than types, each in its own layer.
        stream.reset(described)
        changes = _what_it_becomes(stream)
        if changes is None or any(change.rule == _REPLACES_TYPES for change in changes):
            stream.reset(mark)
            return None
        lasting = _duration(stream)
        return Effect(
            EffectKind.SEQUENCE,
            children=tuple(replace(change, targets=targets, is_targeted=targeted, duration=lasting) for change in changes),
            text="is all that in addition to its other types",
        )
    if spec is None and not every:
        stream.reset(mark)
        return None

    if not (
        stream.accept_phrase("in addition to its other types")
        or stream.accept_phrase("in addition to their other types")
        or stream.accept_phrase("in addition to its other land types")
        or stream.accept_phrase("in addition to their other land types")
        or stream.accept_phrase("in addition to its other creature types")
        or stream.accept_phrase("in addition to their other creature types")
    ):
        stream.reset(mark)
        return None

    duration = _duration(stream)
    return Effect(
        EffectKind.ADD_TYPE,
        targets=targets,
        types=spec.types_all if spec is not None else CardType.NONE,
        # "every basic land type" (Dryad of the Ilysian Grove): all five
        # (CR 305.6); it was read as none (readings_queue.md).
        keywords=spec.subtypes_all if spec is not None else BASIC_LAND_TYPES,
        duration=duration,
        is_targeted=targeted,
        text="is X in addition to its other types",
    )


@clause("skip-step")
def _skip_step(stream: Stream) -> Effect | None:
    """"Skip your draw step." (CR 500.8.)"""
    from ..rules.kernel.enums import Step

    mark = stream.mark()
    if not stream.accept("skip", "skips"):
        stream.reset(mark)
        return None
    players, _ = parse_player_filter(stream)
    stream.accept("your", "their", "his", "her")

    steps = {
        "untap": Step.UNTAP,
        "upkeep": Step.UPKEEP,
        "draw": Step.DRAW,
        "combat": Step.MAIN,
    }
    word = stream.peek().lower
    if word not in steps:
        stream.reset(mark)
        return None
    stream.next()
    stream.accept("step", "phase")

    return Effect(
        EffectKind.SKIP_STEP,
        players=players or YOU,
        amount=Value.of(int(steps[word])),
        text=f"skip the {word} step",
    )


@clause("double-pt")
def _double_pt(stream: Stream) -> Effect | None:
    """"Double the power and toughness of each creature you control."

    Doubling is a modification by the creature's own current power, which is
    what makes it layer 7c rather than 7b - it stacks with counters rather
    than overwriting them.
    """
    mark = stream.mark()
    if not stream.accept("double"):
        stream.reset(mark)
        return None
    both = stream.accept_phrase("the power and toughness of")
    if both or stream.accept_phrase("the power of"):
        targets, targeted = parse_target(stream)
    else:
        # "double target creature's power and toughness", "double its power"
        # (Two-Handed Axe; audit F94): the possessive form.
        targets, targeted, both = _possessive_pt(stream)
    if targets is None:
        stream.reset(mark)
        return None
    duration = _duration(stream)

    return Effect(
        EffectKind.MODIFY_PT,
        targets=targets,
        amount=Value(kind=ValueKind.POWER, of_affected=True),
        # "Double the power of" (Unleash Fury) is +X/+0 (CR 701.10b; F89).
        amount2=Value(kind=ValueKind.TOUGHNESS, of_affected=True) if both else Value.of(0),
        duration=duration,
        is_targeted=targeted,
        text="double power and toughness" if both else "double power",
    )


def _possessive_pt(stream: Stream):
    """"target creature's power and toughness" / "its power": (targets,
    targeted, both) with the stream after the words, or (None, False, False)."""
    mark = stream.mark()
    if stream.accept("its"):
        targets, targeted = ObjectFilter(remembered=True), False
    else:
        end = stream.mark()
        while end < len(stream.tokens) and end - stream.mark() < 8 and not stream.tokens[end].text.endswith("'s"):
            end += 1
        if end >= len(stream.tokens) or not stream.tokens[end].text.endswith("'s"):
            return None, False, False
        words = [t.text for t in stream.tokens[stream.mark() : end]] + [stream.tokens[end].text[:-2]]
        inner = Stream.of(" ".join(words))
        targets, targeted = parse_target(inner)
        if targets is None or not inner.done:
            stream.reset(mark)
            return None, False, False
        stream.reset(end + 1)
    both = stream.accept_phrase("power and toughness")
    if not both and not stream.accept("power"):
        stream.reset(mark)
        return None, False, False
    return targets, targeted, both


@clause("exchange")
def _exchange(stream: Stream) -> Effect | None:
    """"Exchange control of ...", "exchange life totals with ..." (``exchanges``; CR 701.12)."""
    return exchange(stream)


@clause("end-the-turn")
def _end_the_turn(stream: Stream) -> Effect | None:
    """"End the turn", "the player whose turn it is may end the turn" (CR 724.1)."""
    mark = stream.mark()
    whose = stream.accept_phrase("the player whose turn it is may")
    if not stream.accept_phrase("end the turn"):
        stream.reset(mark)
        return None
    end = Effect(EffectKind.END_TURN, text="end the turn")
    if whose:
        return Effect(EffectKind.OPTIONAL, players=PlayerFilter(PlayerScope.ACTIVE_PLAYER), children=(end,), text="may end the turn")
    return end


@clause("double-life-total")
def _double_life(stream: Stream) -> Effect | None:
    """"Double your life total" (CR 701.10d)."""
    return double_life(stream)


@clause("switch-pt")
def _switch_pt(stream: Stream) -> Effect | None:
    """"Switch target creature's power and toughness until end of turn",
    "switch this creature's power and toughness" (Twisted Image, Aquamoeba;
    audit F94): layer 7d (CR 613.4d), SWITCH_PT, which both engines run."""
    mark = stream.mark()
    if not stream.accept("switch"):
        return None
    # The owner of the possessive: the words up to the one ending in "'s".
    end = stream.mark()
    while end < len(stream.tokens) and end - stream.mark() < 8 and not stream.tokens[end].text.endswith("'s"):
        end += 1
    if end >= len(stream.tokens) or not stream.tokens[end].text.endswith("'s"):
        stream.reset(mark)
        return None
    words = [t.text for t in stream.tokens[stream.mark() : end]] + [stream.tokens[end].text[:-2]]
    inner = Stream.of(" ".join(words))
    targets, targeted = parse_target(inner)
    if targets is None or not inner.done:
        stream.reset(mark)
        return None
    stream.reset(end + 1)
    if not stream.accept_phrase("power and toughness"):
        stream.reset(mark)
        return None
    duration = _duration(stream)
    return Effect(
        EffectKind.SWITCH_PT,
        targets=targets,
        is_targeted=targeted,
        duration=duration,
        text="switches power and toughness",
    )


@clause("double-counters")
def _double_counters(stream: Stream) -> Effect | None:
    """"Double the number of +1/+1 counters on each creature you control",
    "double the number of each kind of counter on target permanent"
    (CR 701.10e).
    """
    from .nouns import _counter_type

    mark = stream.mark()
    if not stream.accept_phrase("double the number of"):
        return None
    if stream.accept_phrase("each kind of counter"):
        counter = ""
    else:
        counter = _counter_type(stream)
        if not counter:
            stream.reset(mark)
            return None
    if not stream.accept("on"):
        stream.reset(mark)
        return None
    targets, targeted = parse_target(stream)
    if targets is None:
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.DOUBLE_COUNTERS,
        targets=targets,
        counter_type=counter,
        is_targeted=targeted,
        text="double counters",
    )


@clause("look-at-hand")
def _look_at_hand(stream: Stream) -> Effect | None:
    """"Look at target player's hand." - information, not a card moved."""
    mark = stream.mark()
    if not stream.accept("look"):
        stream.reset(mark)
        return None
    if not stream.accept("at"):
        stream.reset(mark)
        return None

    players, targeted = parse_player_filter(stream)
    if players is None:
        stream.reset(mark)
        return None
    if not stream.accept("hand", "hands"):
        stream.reset(mark)
        return None

    return Effect(
        EffectKind.REVEAL,
        players=players,
        targets=ObjectFilter(zones=frozenset({Zone.HAND})),
        is_targeted=targeted,
        text="look at a hand",
    )


@clause("flip-coin")
def _flip_coin(stream: Stream) -> Effect | None:
    """"Flip a coin", "flip five coins", "flip a coin until you lose a flip"
    (CR 705.1). The conditions and counts after it ("if you win the flip",
    "for each flip you win") read what came of it."""
    if not stream.accept("flip"):
        return None
    count = parse_value(stream)
    if count is None or count.kind not in (ValueKind.CONSTANT, ValueKind.X) or not stream.accept("coin", "coins"):
        return None
    until_loss = stream.accept_phrase("until you lose a flip")
    if stream.at("until", "or", "at", "that"):
        # "... or choose to stop flipping", "at the beginning of the next end
        # step": another way of flipping.
        return None
    if until_loss and (stream.at("or") or count != Value.of(1)):
        return None
    rest = {token.lower for token in stream.tokens[stream.mark() :]}
    return Effect(
        EffectKind.FLIP_COIN,
        amount=count,
        until_loss=until_loss,
        # CR 705.2: where only heads or tails is asked for, nobody calls it.
        uncalled=bool(rest & {"heads", "tails"}),
        text="flip a coin",
    )


_SIDES = {"four-sided": 4, "six-sided": 6, "eight-sided": 8, "ten-sided": 10, "twelve-sided": 12, "twenty-sided": 20}


@clause("roll-dice")
def _roll_dice(stream: Stream) -> Effect | None:
    """"Roll a d20", "roll two six-sided dice", "roll a d20 and add the number
    of cards in your hand", "roll two d20 and ignore the lower roll" (CR
    706.1, 706.2, 706.6). "The result" after it reads what came of it."""
    if not stream.accept("roll"):
        return None
    count = parse_value(stream)
    if count is None or count.kind not in (ValueKind.CONSTANT, ValueKind.X):
        return None
    if stream.accept("d"):
        sides = stream.accept_number()
    else:
        sides = _SIDES.get(stream.next().lower)
        if not stream.accept("die", "dice"):
            return None
    if not sides:
        return None
    ignore, added = 0, None
    if stream.accept_phrase("and ignore the lower roll") or stream.accept_phrase("and ignore the lowest roll"):
        if not count.is_constant or count.constant < 2:
            return None
        ignore = 1
    if stream.at_phrase("and add") or stream.at_phrase("and subtract"):
        stream.next()
        less = stream.next().lower == "subtract"
        added = parse_value(stream)
        if added is None:
            return None
        if less:
            added = Value(kind=ValueKind.PRODUCT, operands=(Value.of(-1), added))
    if stream.at("for", "plus", "again", "or", "until", "to"):
        return None  # "... for each player being attacked", "to visit your Attractions"
    return Effect(
        EffectKind.ROLL_DICE, amount=count, dice_sides=sides, dice_ignore_lowest=ignore, dice_add=added, text="roll dice"
    )


@clause("die-result-row")
def _die_result_row(stream: Stream) -> Effect | None:
    """"| 10 - 19 | Create two Treasure tokens. |": a row of a results table,
    which means "if the result was in this range, [effect]" (CR 706.3a). The
    lines of the table are joined to the roll in ``compile``: it is all one
    ability (CR 706.3b)."""
    from ..rules.kernel.query import Condition, ConditionKind, NumericConstraint

    if not stream.accept("|"):
        return None
    low = high = stream.accept_number()
    if low is None:
        return None
    if stream.accept("-"):
        high = stream.accept_number()
        if high is None:
            return None
    elif stream.accept("+"):
        high = None
    elif stream.accept_phrase("or less"):
        low = None
    if not stream.accept("|"):
        return None
    start = end = stream.mark()
    while end < len(stream.tokens) and stream.tokens[end].text != "|":
        end += 1
    said = Stream(stream.tokens[start:end])
    done = parse_effects(said)
    if not done or not said.done:
        stream.blocked = max(stream.blocked, start + said.blocked)
        return None
    stream.reset(end)
    if stream.peek(1).kind is not TokenKind.NUMBER:
        stream.accept("|")  # the last row

    def asks(constraint):
        return Condition(
            kind=ConditionKind.VALUE_COMPARE,
            value=Value(kind=ValueKind.DIE_ROLL_RESULT),
            constraint=constraint,
            text="the result was in this range",
        )

    if low == high:
        asked = asks(NumericConstraint.exactly(low))
    elif low is None:
        asked = asks(NumericConstraint.at_most(high))
    else:
        asked = asks(NumericConstraint.at_least(low))
        if high is not None:
            both = (asked, asks(NumericConstraint.at_most(high)))
            asked = Condition(kind=ConditionKind.AND, operands=both, text="the result was in this range")
    return Effect(EffectKind.CONDITIONAL, condition=asked, children=tuple(done), text=RESULTS_TABLE)


#: "The flip", one coin: what the check in compile asks for.
ONE_FLIP = "the flip"


def _coin_condition(stream: Stream):
    """"you win the flip", "you lose the flip", "it comes up heads", "both
    coins come up heads", "you win all the flips", "you won five flips this
    way" (CR 705.2)."""
    from ..rules.kernel.query import Condition, ConditionKind, NumericConstraint

    def asks(kind, constraint, text):
        return Condition(kind=ConditionKind.VALUE_COMPARE, value=Value(kind=kind), constraint=constraint, text=text)

    some = NumericConstraint.at_least(1)
    mark = stream.mark()
    if stream.accept("you"):
        won = stream.accept("win", "won")
        if won and stream.peek().kind is TokenKind.PUNCT:
            # "Clash with an opponent. If you win, ..." (CR 701.30d): checked
            # in compile, as coins are.
            return Condition(kind=ConditionKind.WON_THE_CLASH, text="you won the clash")
        if won or stream.accept("lose", "lost"):
            kind = ValueKind.COIN_FLIPS_WON if won else ValueKind.COIN_FLIPS_LOST
            other = ValueKind.COIN_FLIPS_LOST if won else ValueKind.COIN_FLIPS_WON
            if stream.accept_phrase("the flip"):
                return asks(kind, some, ONE_FLIP)
            if stream.accept_phrase("all the flips"):
                return asks(other, NumericConstraint.exactly(0), "all the flips")
            if stream.accept_phrase("both flips"):
                return asks(kind, NumericConstraint.at_least(2), "both flips")
            amount = stream.accept_number()
            if amount is not None:
                stream.accept_phrase("or more")
                if stream.accept("flip", "flips"):
                    stream.accept_phrase("this way")
                    return asks(kind, NumericConstraint.at_least(amount), "that many flips")
    stream.reset(mark)
    one = stream.accept("it") or stream.accept_phrase("the coin")
    both = not one and stream.accept_phrase("both coins")
    if (one or both) and stream.accept("comes", "come") and stream.accept("up"):
        for side, kind in (("heads", ValueKind.COINS_HEADS), ("tails", ValueKind.COINS_TAILS)):
            if stream.accept(side):
                if both:
                    return asks(kind, NumericConstraint.at_least(2), "both coins")
                return asks(kind, some, ONE_FLIP)
    stream.reset(mark)
    return None


def _each_of_those(stream: Stream) -> ObjectFilter | None:
    """"(for each) *of them*", "*of those creatures*": what the sentence
    before, or the event, was about."""
    mark = stream.mark()
    if stream.accept_phrase("of them"):
        found = ObjectFilter(remembered=True, zones=frozenset())
    elif stream.accept_phrase("of those"):
        said = parse_object_filter(stream)
        plain = said is not None and ObjectFilter(types_all=said.types_all, is_token=said.is_token, zones=said.zones)
        found = ObjectFilter(remembered=True, zones=frozenset()) if plain and said == plain else None
    else:
        return None
    if found is None or not stream.at(","):
        stream.reset(mark)
        return None
    return found


@clause("for-each-do")
def _for_each_do(stream: Stream) -> Effect | None:
    """"For each token you control, create a token that's a copy of it."

    A leading "for each" is a *loop* over matching objects, not a multiplier
    on an amount - the effect happens once per match rather than once at N
    times the size. Adeline and Second Harvest are the shape.
    """
    mark = stream.mark()
    if not stream.accept("for"):
        stream.reset(mark)
        return None

    # "for each opponent" is a *player* phrase whose first word is "each", so
    # the player reader has to see the "each" - consuming it first left it
    # with a bare "opponent", which names nobody.
    look = stream.mark()
    players, _ = parse_player_filter(stream)
    spec = None
    targeted = None
    coins = None
    if stream.tokens[look].lower == "each" and not (players is not None and (players.this_way or players.who is not None)):
        from .nouns import coin_tally
        from .turn_tallies import turn_tally

        after = stream.mark()
        stream.reset(look)
        stream.next()
        # "for each opponent who lost life this turn, ...", "for each spell
        # you've cast this turn, create a 1/1 ..."
        coins = turn_tally(stream)
        if coins is not None:
            players = None
        else:
            stream.reset(after)
    if players is None and coins is None and stream.accept("each"):
        coins = coin_tally(stream)  # "for each flip you win, draw a card"
        if coins is None:
            stream.reset(look)
    if players is None and coins is None:
        stream.reset(look)
        if not stream.accept("each", "every"):
            stream.reset(mark)
            return None
        spec = _each_of_those(stream) or parse_object_filter(stream)
        if spec is None:
            stream.reset(mark)
            return None
        words = [t.lower for t in stream.tokens[look : stream.mark()]]
        if "target" in words:
            # "For each creature target player controls" (Clone Legion): the
            # player is this instruction's target (CR 115.1).
            whom = words[words.index("target") + 1 : words.index("target") + 2]
            targeted = {
                "player": PlayerScope.TARGET_PLAYER,
                "player's": PlayerScope.TARGET_PLAYER,
                "opponent": PlayerScope.TARGET_OPPONENT,
                "opponent's": PlayerScope.TARGET_OPPONENT,
            }.get(whom[0] if whom else "")
            if targeted is None or words.count("target") > 1:
                stream.reset(mark)
                return None
            spec = _that_players(spec)
            if spec is None:
                stream.reset(mark)
                return None
    stream.skip_punct(",")

    # Only this sentence is done once for each: "Untap those creatures", "The
    # Ring tempts you" after it happen once, about all of them.
    start = stream.mark()
    end = next((i for i in range(start, len(stream.tokens)) if stream.tokens[i].text == "."), len(stream.tokens))
    sentence = replace(stream, tokens=stream.tokens[:end], pos=start)
    body = parse_effects(sentence)
    if body is None:
        stream.blocked = max(stream.blocked, sentence.blocked)
        stream.reset(mark)
        return None
    stream.reset(end)

    count = coins or (
        Value(kind=ValueKind.COUNT, filter=spec)
        if spec is not None
        else Value(kind=ValueKind.COUNT, players=players)
    )
    return Effect(
        EffectKind.REPEAT,
        amount=count,
        children=tuple(body),
        players=PlayerFilter(targeted) if targeted is not None else None,
        is_targeted=targeted is not None,
        text="for each ...",
    )


@clause("each-ones-controller")
def _each_ones_controller(stream: Stream) -> Effect | None:
    """"The controller of each of those artifacts gains life equal to its mana
    value" (Seeds of Innocence): once for each of them, its controller, its
    mana value."""
    mark = stream.mark()
    stream.accept("the")
    role = next((word for word in ("controller", "owner") if stream.accept(word)), None)
    if role is None or not stream.accept_phrase("of each of those"):
        stream.reset(mark)
        return None
    spec = parse_object_filter(stream)
    if spec is None:
        stream.reset(mark)
        return None
    start = stream.mark()
    end = next((i for i in range(start, len(stream.tokens)) if stream.tokens[i].text == "."), len(stream.tokens))
    said = Stream.of(f"its {role}")
    sentence = replace(stream, tokens=[*said.tokens, *stream.tokens[start:end]], pos=0)
    body = parse_effects(sentence)
    if body is None or not sentence.done:
        stream.reset(mark)
        return None
    stream.reset(end)
    each = replace(spec, remembered=True, count=None, zones=ObjectFilter().zones)
    return Effect(EffectKind.REPEAT, amount=Value(kind=ValueKind.COUNT, filter=each), children=tuple(body), text="for each ...")


def _that_players(spec: ObjectFilter) -> ObjectFilter | None:
    """The description with the player it names made "that player": who
    controls the objects, or owns the cards in a zone of theirs (CR 108.4)."""
    if spec.zones & {Zone.GRAVEYARD, Zone.HAND, Zone.LIBRARY}:
        return replace(spec, owner=ControllerRelation.SPECIFIC, controller=ControllerRelation.ANY)
    if spec.controller in (ControllerRelation.SPECIFIC, ControllerRelation.OPPONENT):
        return replace(spec, controller=ControllerRelation.SPECIFIC)
    return None


@clause("others-enter-tapped")
def _others_enter_tapped(stream: Stream) -> Effect | None:
    """"Creatures your opponents control enter tapped.", "Lands you control
    enter untapped."

    A replacement effect (CR 614) about somebody else's permanents. The
    self-referring form - a tapland's own "this enters tapped" - was already
    read; this is the same sentence with a filter in front of it instead of
    "this", and it was failing on every stax piece in the format.
    """
    from ..rules.cr600_spells_and_abilities.cr614_replacement import ReplacementKind

    mark = stream.mark()
    spec = parse_object_filter(stream)
    if spec is None:
        stream.reset(mark)
        return None
    if not stream.accept("enter", "enters"):
        stream.reset(mark)
        return None

    if stream.accept("tapped"):
        kind = ReplacementKind.ENTERS_TAPPED
        word = "tapped"
    elif stream.accept("untapped"):
        kind = ReplacementKind.ENTERS_UNTAPPED
        word = "untapped"
    else:
        stream.reset(mark)
        return None

    return Effect(
        EffectKind.REPLACEMENT,
        replacement_kind=int(kind),
        targets=spec,
        text="those permanents enter " + word,
    )


@clause("others-enter-with-counters")
def _others_enter_with_counters(stream: Stream) -> Effect | None:
    """"Each other Angel you control enters with an additional +1/+1 counter on
    it for each Angel you already control" (CR 614.1c): said of whatever
    enters, by a permanent or for the turn. What is counted is counted as it
    enters, without it ("already"); "it" and "them" are the one entering."""
    from ..rules.cr600_spells_and_abilities.cr614_replacement import ReplacementKind
    from .nouns import parse_for_each

    mark = stream.mark()
    spec = parse_object_filter(stream)
    if spec is None or spec.source_only or spec.remembered or not stream.accept("enter", "enters") or not stream.accept("with"):
        stream.reset(mark)
        return None
    if stream.accept_phrase("an additional X"):
        token = stream.next()
        put = (Value(kind=ValueKind.X), token.text) if token.kind is TokenKind.PT and stream.accept("counters") else None
    else:
        put = _how_many_counters(stream, said_later=True)
    if put is None or not (stream.accept_phrase("on it") or stream.accept_phrase("on them")):
        stream.reset(mark)
        return None
    amount, counter = put
    if amount is A_NUMBER:
        amount = parse_value(stream) if stream.accept_phrase("equal to") else None
    else:
        each = parse_for_each(stream)
        if each is not None:
            if each.of_affected:
                each = replace(each, of_affected=False, filter=ObjectFilter(remembered=True))
            amount = each if amount == Value.of(1) else Value(kind=ValueKind.PRODUCT, operands=(amount, each))
    if amount is None:
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.REPLACEMENT,
        replacement_kind=int(ReplacementKind.ENTERS_WITH_COUNTERS),
        targets=spec,
        counter_type=counter,
        amount=amount,
        text="those permanents enter with counters",
    )


@clause("poison")
def _poison(stream: Stream) -> Effect | None:
    """"That player gets two poison counters." (CR 122, CR 704.5c.)"""
    mark = stream.mark()
    players, targeted = parse_player_filter(stream)
    if players is None:
        stream.reset(mark)
        return None
    if not stream.accept("get", "gets"):
        stream.reset(mark)
        return None
    counted = stream.accept_phrase("a number of")
    amount = None if counted else parse_value(stream) or Value.of(1)
    if not (
        stream.accept_phrase("poison counters")
        or stream.accept_phrase("poison counter")
    ):
        stream.reset(mark)
        return None
    if counted:
        # "they get a number of poison counters equal to ..."
        amount = parse_value(stream) if stream.accept_phrase("equal to") else None
        if amount is None:
            stream.reset(mark)
            return None
    return Effect(
        EffectKind.ADD_POISON,
        players=players,
        amount=amount,
        is_targeted=targeted,
        text="poison counters",
    )


@clause("if-target-player")
def _if_target_player(stream: Stream) -> Effect | None:
    """"If target opponent has more cards in hand than you, draw ..." (Balance
    of Power): the player is targeted whatever the answer (CR 601.2c), so it
    is "Choose target opponent. If that player has ..."."""
    from dataclasses import replace as _replace

    start = stream.mark()
    if not stream.accept_phrase("if target"):
        return None
    who = PlayerScope.TARGET_OPPONENT if stream.accept("opponent") else PlayerScope.TARGET_PLAYER if stream.accept("player") else None
    if who is None or not stream.at("has"):
        return None
    words = stream.tokens[start : stream.mark()]
    that = [words[0], _replace(words[1], text="that"), _replace(words[2], text="player")]
    end = next((i for i in range(stream.mark(), len(stream.tokens)) if stream.tokens[i].text == "."), len(stream.tokens))
    sub = Stream([*that, *stream.tokens[stream.mark() : end]])
    effects = parse_effects(sub)
    if not effects or not sub.done or any(node.is_targeted for effect in effects for node in effect.walk()):
        return None
    stream.reset(end)
    chosen = Effect(EffectKind.NOTHING, players=PlayerFilter(who), is_targeted=True, text="choose target player")
    return Effect(EffectKind.SEQUENCE, children=(chosen, *effects), text="if target player")


@clause("library-order")
def _library_order(stream: Stream) -> Effect | None:
    """What happens to the cards a look or a reveal set aside.

    "Put one of them into your hand and the rest on the bottom of your
    library in any order", "Put all Goblin cards revealed this way into your
    hand and the rest into your graveyard", "put them back in any order".
    Each part names some of the pile and a place, and a sentence may list
    several parts with the verb said once (Telling Time: "one into your hand,
    one on top of your library, and one on the bottom").

    The parts used to become moves of whatever the resolution *remembered*,
    with no filter and no count: "put a creature card from among them into
    your hand" moved every remembered card, and "the rest" was the same set
    again. Now a part chooses from the pile (``ObjectFilter.from_pile``) by
    its own description and count, and "the rest" is what is left.
    """
    mark = stream.mark()
    who = None
    if not stream.accept("put", "puts"):
        # "That player puts the rest on the bottom of their library"
        who = _the_one_revealing(stream)
        if who is None or not stream.accept("puts"):
            stream.reset(mark)
            return None

    # "put them back in any order" - the whole pile, where it already is.
    look = stream.mark()
    if stream.accept("them", "it") or stream.accept_phrase("those cards"):
        if stream.accept("back"):
            _library_words(stream, "on top of")
            return Effect(
                EffectKind.PUT_ON_LIBRARY,
                targets=ObjectFilter(remembered=True),
                keywords=_library_order_words(stream),
                text="put them back",
            )
        stream.reset(look)

    parts = _pile_parts(stream)
    if not parts:
        stream.reset(mark)
        return None
    if who is not None:
        # They control what they put onto the battlefield (CR 110.2a).
        parts = [
            replace(part, players=who) if part.kind is EffectKind.PUT_ONTO_BATTLEFIELD and part.players is None else part
            for part in parts
        ]
    if len(parts) == 1:
        return parts[0]
    return Effect(EffectKind.SEQUENCE, children=tuple(parts), text="put them")


def _the_one_revealing(stream: Stream) -> PlayerFilter | None:
    """"That player", "the player", "its controller": somebody already spoken of."""
    mark = stream.mark()
    if stream.accept_phrase("the player") and stream.at("puts", "shuffles"):
        return PlayerFilter(PlayerScope.REFERRED_PLAYER)
    stream.reset(mark)
    who, targeted = parse_player_filter(stream)
    if who is None or targeted or who.scope not in (PlayerScope.REFERRED_PLAYER, PlayerScope.CONTROLLER_OF, PlayerScope.OWNER_OF):
        stream.reset(mark)
        return None
    return who


@clause("shuffle-the-rest")
def _shuffle_the_rest(stream: Stream) -> Effect | None:
    """"... then shuffles the rest into their library", "shuffle all other
    cards revealed this way into your library": the library they came from is
    shuffled, whether or not any are left (CR 701.24)."""
    mark = stream.mark()
    who = None
    if not stream.accept("shuffle", "shuffles"):
        who = _the_one_revealing(stream)
        if who is None or not stream.accept("shuffles"):
            stream.reset(mark)
            return None
    if not any(stream.accept_phrase(phrase) for phrase in _THE_REST) or not _library_words(stream, "into"):
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.MOVE_ZONE,
        targets=ObjectFilter(from_pile=True),
        zone=Zone.LIBRARY,
        keywords=("shuffle",),
        text="shuffle the rest into the library",
    )


@clause("each-returns-their-own")
def _each_returns_their_own(stream: Stream) -> Effect | None:
    """"Each player returns to the battlefield all cards they own exiled with
    it" (Parallax Wave); "... to their hand" (Parallax Nexus)."""
    mark = stream.mark()
    if stream.accept_phrase("each player returns to"):
        to_hand = stream.accept_phrase("their hand")
        if (to_hand or stream.accept_phrase("the battlefield")) and stream.accept_phrase("all cards they own exiled"):
            if _with_the_source(stream):
                theirs = ObjectFilter(linked_to_source=True, zones=frozenset({Zone.EXILE}))
                if to_hand:
                    return Effect(EffectKind.MOVE_ZONE, targets=theirs, zone=Zone.HAND, text="return to hand")
                return Effect(
                    EffectKind.PUT_ONTO_BATTLEFIELD,
                    targets=theirs,
                    zone=Zone.BATTLEFIELD,
                    under_owners_control=True,
                    text="return to the battlefield",
                )
    stream.reset(mark)
    return None


@clause("put-that-card-as-them")
def _they_put_it(stream: Stream) -> Effect | None:
    """"The player puts that card onto the battlefield" (Polymorph): under
    that player's control (CR 110.2a)."""
    mark = stream.mark()
    who = _the_one_revealing(stream)
    if who is None or not stream.accept("puts"):
        stream.reset(mark)
        return None
    if not (stream.accept("it", "them") or stream.accept_phrase("that card") or stream.accept_phrase("those cards")):
        stream.reset(mark)
        return None
    moved = _pile_destination(stream, ObjectFilter(remembered=True))
    if moved is None:
        stream.reset(mark)
        return None
    if moved.kind is EffectKind.PUT_ONTO_BATTLEFIELD and moved.players is None:
        moved = replace(moved, players=who)
    return moved


def _pile_parts(stream: Stream, *, after_first: bool = False) -> list[Effect]:
    """One or more "<some of the pile> <place>" parts, joined by commas and
    "and". The ones after the first may be a bare number ("one on top of your
    library"), which only makes sense once "of them" has been said."""
    parts: list[Effect] = []
    while True:
        look = stream.mark()
        if parts or after_first:
            stream.skip_punct(",")
            stream.accept("and")
        part = _pile_part(stream, continuation=bool(parts) or after_first)
        if part is None:
            stream.reset(look)
            break
        parts.append(part)
    return parts


def _pile_pair(stream: Stream) -> Effect | None:
    """"a creature card and/or a land card from among them into your hand"
    (Relentless Pursuit): up to one of each, not one card that is either.
    Read as two moves to the same place, each up to one."""
    mark = stream.mark()
    # Only "a X and/or a Y": "any number of land and/or legendary cards" is
    # one description with no limit (Kamahl's Druidic Vow).
    if not stream.at("a", "an"):
        return None
    first = parse_object_filter(stream)
    if first is None or first.from_pile or not stream.accept("and"):
        stream.reset(mark)
        return None
    if not stream.accept("or"):
        stream.reset(mark)
        return None
    second = parse_object_filter(stream)
    if second is None or not second.from_pile:
        stream.reset(mark)
        return None
    one = Value.of(1)
    specs = (
        replace(first, from_pile=True, zones=second.zones, count=one, up_to=True),
        replace(second, count=one, up_to=True),
    )
    moves = []
    for spec in specs:
        look = stream.mark()
        move = _pile_destination(stream, spec)
        if move is None:
            stream.reset(mark)
            return None
        moves.append(move)
        if len(moves) == 1:
            stream.reset(look)  # one destination, said once for both
    return Effect(EffectKind.SEQUENCE, children=tuple(moves), text="put one of each")


def _pile_part(stream: Stream, *, continuation: bool) -> Effect | None:
    mark = stream.mark()
    if not continuation:
        pair = _pile_pair(stream)
        if pair is not None:
            return pair
        stream.reset(mark)
    spec = _pile_object(stream, continuation=continuation)
    if spec is None:
        stream.reset(mark)
        return None
    part = _pile_destination(stream, spec)
    if part is None:
        stream.reset(mark)
        return None
    return part


#: "The rest", however a card spells it: everything in the pile not yet put
#: somewhere. "The other" is the same thing when two cards were looked at.
_THE_REST = (
    "all revealed cards not cast this way",
    "all exiled cards not cast this way",
    "the exiled cards not cast this way",
    "the exiled cards that weren't cast this way",
    "all exiled cards that weren't cast this way",
    "all cards exiled this way that weren't cast this way",
    "all cards exiled this way that weren't cast",
    "all cards exiled this way that aren't cast this way",
    "any cards not cast this way",
    "all other cards exiled this way",
    "all the other cards exiled this way",
    "the rest of the exiled cards",
    "the rest of the cards exiled this way",
    "all other cards revealed this way",
    "all the other cards revealed this way",
    "all cards revealed this way that weren't put onto the battlefield",
    "the rest of the cards revealed this way",
    "the rest of the cards",
    "the rest of those cards",
    "the rest of the revealed cards",
    "the rest of them",
    "the rest",
    "the others",
    "the other",
)


def _pile_object(stream: Stream, *, continuation: bool) -> ObjectFilter | None:
    """Which of the pile a part is about.

    "the rest" is all that is left; "two of them" / "up to one of them" /
    "one of those cards" is a count from the pile; "a creature card from among
    them" and "all land cards revealed this way" are descriptions, read by the
    noun grammar, which marks them as choosing from the pile.
    """
    for phrase in _THE_REST:
        if stream.accept_phrase(phrase):
            return ObjectFilter(from_pile=True)

    mark = stream.mark()
    up_to = stream.accept_phrase("up to")
    number = stream.accept_number()
    if number is None and stream.accept("X"):
        count = Value(kind=ValueKind.X)
    elif number is not None:
        count = Value.of(number)
    else:
        count = None
    if count is not None:
        if stream.accept_phrase("of them") or stream.accept_phrase("of those cards"):
            return ObjectFilter(from_pile=True, count=count, up_to=up_to)
        if continuation and not up_to:
            # "..., one on top of your library, and one on the bottom" - the
            # "of them" was said once for the whole list.
            return ObjectFilter(from_pile=True, count=count)
    stream.reset(mark)

    any_number = stream.at_phrase("any number of")
    spec = parse_object_filter(stream)
    if spec is None or not spec.from_pile:
        stream.reset(mark)
        return None
    if any_number:
        # "any number of" is a choice of how many, which is not "all" - it is
        # kept apart so the round-trip says which. The engine's choice with
        # no agent is every match, which is one legal answer.
        spec = replace(spec, count=None, up_to=True)
    return spec


def _library_order_words(stream: Stream) -> tuple[str, ...]:
    """CR 401.4: "in any order" is the owner's choice (with no agent, the
    order the cards are in), "in a random order" is not a choice at all."""
    if stream.accept_phrase("in any order"):
        return ()
    if stream.accept_phrase("in a random order") or stream.accept_phrase(
        "in random order"
    ):
        return ("random",)
    return ()


def _pile_destination(stream: Stream, spec: ObjectFilter) -> Effect | None:
    """Where a part of the pile goes, as the effect that puts it there."""
    if (
        stream.accept_phrase("into your hand")
        or stream.accept_phrase("into their owner's hand")
        or stream.accept_phrase("into its owner's hand")
        or stream.accept_phrase("into their owners' hands")
    ):
        return Effect(
            EffectKind.MOVE_ZONE, targets=spec, zone=Zone.HAND, text="put into hand"
        )
    if (
        stream.accept_phrase("into your graveyard")
        or stream.accept_phrase("into their owner's graveyard")
        or stream.accept_phrase("into its owner's graveyard")
        or stream.accept_phrase("into their owners' graveyards")
        or stream.accept_phrase("into that player's graveyard")
        or (spec == ObjectFilter(from_pile=True) and stream.accept_phrase("into their graveyard"))
    ):
        return Effect(
            EffectKind.MOVE_ZONE,
            targets=spec,
            zone=Zone.GRAVEYARD,
            text="put into graveyard",
        )
    if stream.accept_phrase("onto the battlefield"):
        keywords: tuple[str, ...] = ()
        look = stream.mark()
        if stream.accept("tapped"):
            attacking = _and_attacking(stream)
            if stream.at("and"):
                stream.reset(look)
                return None
            keywords = ("tapped", *attacking)
        # CR 110.2a: a permanent is controlled by the player who put it onto
        # the battlefield, which is what the executor does - so "under your
        # control" is that default said aloud, unless another player puts it.
        yours = stream.accept_phrase("under your control")
        if yours and not keywords and stream.accept("tapped"):
            keywords = ("tapped", *_and_attacking(stream))
        return Effect(
            EffectKind.PUT_ONTO_BATTLEFIELD,
            targets=spec,
            players=YOU if yours else None,
            zone=Zone.BATTLEFIELD,
            keywords=keywords,
            text="put onto the battlefield",
        )

    top = None
    if stream.accept("back"):
        top = True
        _library_words(stream, "on top of")
    elif _library_words(stream, "on top of") or _library_words(stream, "on the top of"):
        top = True
    elif stream.accept_phrase("on top"):
        top = True
    elif _library_words(stream, "on the bottom of"):
        top = False
    elif stream.accept_phrase("on the bottom"):
        top = False
    if top is None:
        return None
    order = _library_order_words(stream)
    keywords = order if top else ("bottom", *order)
    return Effect(
        EffectKind.PUT_ON_LIBRARY,
        targets=spec,
        keywords=keywords,
        text="put on top of library" if top else "put on the bottom of library",
    )


def _library_words(stream: Stream, preposition: str) -> bool:
    """"<preposition> your library" and its owner-naming spellings. CR 400.3
    sends a card to its *owner's* library whatever the sentence says, so the
    spellings all mean the same place."""
    for owner in (
        "your library",
        "their library",
        "its owner's library",
        "their owner's library",
        "their owners' libraries",
        "that player's library",
        "that library",
    ):
        if stream.accept_phrase(f"{preposition} {owner}"):
            return True
    return False


@clause("pile-reveal-and-put")
def _pile_reveal_and_put(stream: Stream) -> Effect | None:
    """"Reveal a creature card from among them and put it into your hand."

    CR 701.20: the reveal shows the card; the put moves it. One card, chosen
    once, does both - so the pair is one effect carrying "reveal", not a
    reveal of one choice and a move of whatever the resolution remembered.
    """
    mark = stream.mark()
    if not stream.accept("reveal", "reveals"):
        return None
    spec = _pile_object(stream, continuation=False)
    if spec is None:
        stream.reset(mark)
        return None
    stream.skip_punct(",")
    if not (stream.accept("and") or stream.accept("then")):
        stream.reset(mark)
        return None
    if not stream.accept("put"):
        stream.reset(mark)
        return None
    if not (
        stream.accept("it", "them")
        or stream.accept_phrase("that card")
        or stream.accept_phrase("those cards")
        or stream.accept_phrase("the revealed cards")
        or stream.accept_phrase("the revealed card")
    ):
        stream.reset(mark)
        return None
    moved = _pile_destination(stream, spec)
    if moved is None or moved.kind is EffectKind.PUT_ONTO_BATTLEFIELD:
        stream.reset(mark)
        return None
    moved = replace(moved, keywords=("reveal", *moved.keywords), text="reveal and put")
    # "..., then put that card on top of your library and the rest on the
    # bottom" - the rest of the pile, in the same sentence.
    rest = _pile_parts(stream, after_first=True)
    if rest:
        return Effect(
            EffectKind.SEQUENCE, children=(moved, *rest), text="reveal and put"
        )
    return moved


@clause("pile-exile")
def _pile_exile(stream: Stream) -> Effect | None:
    """"Exile one of them face down", "exile two of those cards" - a count
    from the pile, which the ordinary exile clause's noun grammar cannot read
    ("of them" has no head noun)."""
    mark = stream.mark()
    if not stream.accept("exile"):
        return None
    number = stream.accept_number()
    if number is None or not (
        stream.accept_phrase("of them") or stream.accept_phrase("of those cards")
    ):
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.EXILE,
        targets=ObjectFilter(from_pile=True, count=Value.of(number)),
        text="exile from the pile",
    )


@clause("exile-zone")
def _exile_zone(stream: Stream) -> Effect | None:
    """"Exile all graveyards." - a zone as the object of a verb.

    Every other effect names cards and says where they are; this one names the
    zone and means everything in it. Read as "every card in every graveyard",
    which is what it does.
    """
    mark = stream.mark()
    if not stream.accept("exile"):
        stream.reset(mark)
        return None
    if not (
        stream.accept_phrase("all graveyards") or stream.accept_phrase("each graveyard")
    ):
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.EXILE,
        targets=ObjectFilter(zones=frozenset({Zone.GRAVEYARD})),
        zone=Zone.EXILE,
        text="exile every graveyard",
    )


@clause("discard-hand")
def _discard_hand(stream: Stream) -> Effect | None:
    """"Each player discards their hand."

    "Their hand" is a quantity, not a card - however many they happen to be
    holding - so it cannot go through the counted-noun path every other
    discard uses.
    """
    mark = stream.mark()
    players, targeted = parse_player_filter(stream)
    if not stream.accept("discard", "discards"):
        stream.reset(mark)
        return None
    if not (
        stream.accept_phrase("their hand")
        or stream.accept_phrase("your hand")
        or stream.accept_phrase("their hands")
    ):
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.DISCARD,
        players=players or YOU,
        amount=Value(kind=ValueKind.CARDS_IN_HAND, players=players or YOU),
        is_targeted=targeted,
        text="discard your hand",
    )


@clause("top-card-visible")
def _top_card_visible(stream: Stream) -> Effect | None:
    """"Play with the top card of your library revealed.", "You may look at
    the top card of your library any time."

    Two wordings of one permission (CR 715 style continuous effect): the
    controller may see the top card. Bolas's Citadel, Mystic Forge, Vizier of
    the Menagerie and Future Sight all depend on it, and every one of them
    also grants "you may play it", which is a separate sentence and already
    read.
    """
    from ..rules.cr500_turn_structure.restrictions import Act, Restriction

    mark = stream.mark()
    players, _ = parse_player_filter(stream)

    if stream.accept("play"):
        if not stream.accept("with"):
            stream.reset(mark)
            return None
    else:
        stream.accept("may")
        if not stream.accept("look"):
            stream.reset(mark)
            return None
        stream.accept("at")

    if not (
        stream.accept_phrase("the top card of your library")
        or stream.accept_phrase("the top card of their library")
    ):
        stream.reset(mark)
        return None

    # "revealed" and "any time" say the same thing from the two ends: the
    # card is visible. Neither adds a constraint the engine can act on.
    if not (stream.accept("revealed") or stream.accept_phrase("any time")):
        stream.reset(mark)
        return None

    return Effect(
        EffectKind.PERMISSION,
        players=players or YOU,
        targets=ObjectFilter(zones=frozenset({Zone.LIBRARY}), from_top=True, count=1),
        duration=Duration.PERMANENT,
        restrictions=(
            Restriction(
                act=Act.LOOK_AT_TOP_CARD,
                players=players or YOU,
                text="may look at the top card of their library",
            ),
        ),
        text="the top card of your library is visible",
    )


@clause("life-total-locked")
def _life_total_locked(stream: Stream) -> Effect | None:
    """"Your life total can't change." (Teferi's Protection, Flare of Fortitude.)

    Not a prohibition on gaining or on losing but on both at once, and on
    every other way a total moves - so it is one act rather than a pair.
    """
    from ..rules.cr500_turn_structure.restrictions import Act, Restriction

    mark = stream.mark()
    players, _ = parse_player_filter(stream)
    if players is None:
        if not stream.accept("your"):
            stream.reset(mark)
            return None
        players = YOU
    if not stream.accept_phrase("life total"):
        stream.reset(mark)
        return None
    if not (stream.accept_phrase("can't change") or stream.accept_phrase("cannot change")):
        stream.reset(mark)
        return None

    duration = _duration(stream)
    return Effect(
        EffectKind.RESTRICTION,
        players=players,
        duration=duration,
        restrictions=(
            Restriction(
                act=Act.LIFE_TOTAL_CHANGE,
                players=players,
                text="life total can't change",
            ),
        ),
        text="life total can't change",
    )


@clause("phase-out")
def _phase_out(stream: Stream) -> Effect | None:
    """"Any number of target nonland permanents you control phase out."
    (CR 702.26, CR 702.26b.)

    Phasing is its own zone-like state rather than a move, which is why it
    has an opcode of its own; the engine has had one all along and no
    sentence could reach it.
    """
    mark = stream.mark()
    targets, targeted = parse_target(stream)
    if targets is None:
        stream.reset(mark)
        return None
    if not (
        stream.accept_phrase("phase out")
        or stream.accept_phrase("phases out")
    ):
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.PHASE_OUT,
        targets=targets,
        is_targeted=targeted,
        text="phase out",
    )


@clause("and-the-rest")
def _and_the_rest(stream: Stream) -> Effect | None:
    """"... and the rest on the bottom of your library in any order."

    The verb is elided: "Put one of them into your hand *and the rest on the
    bottom*" says "put" once and means it twice. The put clause reads the
    whole list itself; this is for the rest standing after something else
    took the first half.
    """
    mark = stream.mark()
    stream.skip_punct(",")
    stream.accept("and")
    for phrase in _THE_REST:
        if stream.at_phrase(phrase):
            break
    else:
        stream.reset(mark)
        return None
    part = _pile_part(stream, continuation=False)
    if part is None:
        stream.reset(mark)
        return None
    return part


@clause("becomes-a-copy")
def _becomes_a_copy(stream: Stream) -> Effect | None:
    """"This land becomes a copy of target land, except it has this ability."
    (CR 707.2, applied in layer 1.)

    Distinct from creating a token copy: nothing new enters, an object
    already on the battlefield takes another object's copiable values. The
    engine has had the opcode since the layer system was written.
    """
    mark = stream.mark()
    subject, said_targeted = parse_target(stream)
    if subject is None:
        if not stream.accept("this"):
            stream.reset(mark)
            return None
        stream.accept(*SELF_NOUNS)
        subject = SELF

    if not stream.accept("becomes", "become"):
        stream.reset(mark)
        return None
    if not stream.accept("a", "an"):
        stream.reset(mark)
        return None
    if not stream.accept("copy"):
        stream.reset(mark)
        return None
    if not stream.accept("of"):
        stream.reset(mark)
        return None

    original, targeted = _copied(stream)
    if original is None:
        stream.reset(mark)
        return None

    exceptions = _copy_exceptions(stream)
    duration = _duration(stream)
    exceptions = exceptions or _copy_exceptions(stream)

    # The copier is the ability's own source, which is what the executor
    # uses; ``targets`` names the object whose copiable values are taken.
    # That is the convention the other copy clauses already follow.
    # "*Target artifact* becomes a copy of ...", "*each other creature*
    # becomes a copy of that creature": ``copiers`` says what does.
    copy = Effect(
        EffectKind.COPY_PERMANENT,
        targets=original,
        players=YOU,
        duration=duration,
        is_targeted=targeted,
        copy_except=exceptions,
        text="becomes a copy",
    )
    if subject.source_only:
        return copy
    if said_targeted:
        # Two targets (CR 115.1): the first is chosen and is "it" for the copy.
        first = _designate(subject)
        if first is None or original.remembered:
            stream.reset(mark)
            return None
        return Effect(EffectKind.SEQUENCE, children=(first, replace(copy, copiers=ObjectFilter(remembered=True))), text="becomes a copy")
    if subject.remembered and original.remembered:
        stream.reset(mark)
        return None
    # "Each *other* creature becomes a copy of that creature": other than that one, which the engine sees to.
    other = subject.other_than_source and not original.remembered
    return replace(copy, copiers=replace(subject, count=None, other_than_source=other))


def _copied(stream: Stream) -> tuple[ObjectFilter | None, bool]:
    """What is copied: "a second target artifact you control" is another target."""
    if stream.at("a") and stream.peek(1).lower == "second" and stream.peek(2).lower == "target":
        stream.next()
        stream.next()
        found, targeted = parse_target(stream)
        return (None, False) if found is None else (replace(found, other_than_source=True), targeted)
    return parse_target(stream)


_COPY_SUBJECTS = {"it": False, "the": False, "they": True, "he": False, "she": False}


#: ``keywords`` of counters a copy enters with only "if you control that creature", the one copied.
COPIES_YOURS = "if you control what it copies"


def _copy_exceptions(stream: Stream) -> CopyExceptions | None:
    """", except it isn't legendary", ", except it's a 1/1 Spirit in addition
    to its other types and it has flying" (CR 707.9).

    A tail this can't read to its last word is left in the stream, so that the
    ability fails its full-consumption check: a dropped "it's a 1/1" plays a
    different card.
    """
    mark = stream.mark()
    stream.skip_punct(",")
    if not stream.accept("except"):
        stream.reset(mark)
        return None
    found: dict = {}
    while True:
        if not _copy_exception(stream, found):
            stream.reset(mark)
            return None
        look = stream.mark()
        comma = stream.peek().text == ","
        stream.skip_punct(",")
        if stream.accept("and") or comma:
            if stream.at("it", "it's", "the", "they", "they're", "he", "he's", "she", "she's", "has", "have", "is", "isn't",
                         "its", "his", "her", "their", "this", "loses", "lose", "enters"):  # fmt: skip
                continue
            stream.reset(look)
        break
    if found.get("half") not in (None, {"power", "toughness"}) or (found.pop("half", None) and not stream.accept_phrase(". Round up each time")):
        stream.reset(mark)
        return None
    return CopyExceptions(**found)


def _copy_exception(stream: Stream, found: dict) -> bool:
    """One exception, added to ``found``; False for one not read."""
    if stream.accept("it's", "they're", "he's", "she's"):
        return _copy_is(stream, found)
    if stream.accept("its", "his", "her", "their"):
        return _copy_its(stream, found)
    if stream.accept("it", "they", "he", "she", "this"):
        pass
    elif stream.accept("the"):
        if not stream.accept("token", "tokens", "copy"):
            return False
    if stream.accept("isn't", "aren't"):
        found["nonlegendary"] = True
        if not stream.accept("legendary"):
            return False
        stream.accept_phrase("if the spell is legendary")  # only then is there anything to except
        return True
    if stream.accept("is", "are"):
        return _copy_is(stream, found)
    if stream.accept("enters", "enter"):
        return _copy_enters_with(stream, found)
    if stream.accept("loses", "lose"):
        if stream.accept_phrase("all other card types"):
            return bool(found.get("types")) and not found.get("in_addition")  # CR 205.1a: what was set says so already
        word = stream.peek().text
        if not word.isalpha() or not (stream.at("soulbond")):
            return False
        stream.next()
        found["loses"] = (word,)
        return True
    if not stream.accept("has", "have"):
        return False
    return _copy_has(stream, found)


def _copy_has(stream: Stream, found: dict) -> bool:
    """After "it has": "this ability", "flying and this ability", "its other abilities"."""
    if any(stream.accept_phrase(words) for words in ("its other abilities", "his other abilities", "her other abilities")):
        found["other_abilities"] = True
        return True
    if stream.accept_phrase("this ability"):
        found["this_ability"] = True
        # "... this ability and "Whenever ...""
        return not (stream.at("and") and stream.peek(1).text == '"') or (bool(stream.accept("and")) and _copy_has(stream, found))
    granted = _quoted_run(stream)
    if not granted:
        return False
    look = stream.mark()
    if stream.accept_phrase("if that creature doesn't have") and {stream.peek().lower} == {(each.keyword or "").lower() for each in granted}:
        stream.next()
        found["abilities_if_missing"] = granted
        return True
    stream.reset(look)
    found["abilities"] = found.get("abilities", ()) + granted
    if stream.accept_phrase("and this ability") or stream.accept_phrase(", and this ability"):
        found["this_ability"] = True
    return True


def _copy_its(stream: Stream, found: dict) -> bool:
    """After "its": "name is this", "power is half that creature's power", "starting loyalty is 1"."""
    if stream.accept_phrase("name is"):
        if stream.accept("this"):
            stream.accept(*SELF_NOUNS)
            found["own_name"] = True
            return True
        words = []
        while stream.peek().text[:1].isupper():
            words.append(stream.next().text)
        found["name"] = " ".join(words)
        return bool(words)
    if stream.accept_phrase("starting loyalty is"):
        found["loyalty"] = stream.accept_number()
        return found["loyalty"] is not None
    if stream.accept_phrase("power and toughness are equal to this creature's power and toughness"):
        found["own_size"] = True
        return True
    for what in ("power", "toughness"):
        if stream.accept_phrase(f"{what} is half that creature's {what}"):
            found["halved"] = True
            found["half"] = found.get("half", set()) | {what}
            return True
    return False


def _copy_enters_with(stream: Stream, found: dict) -> bool:
    """After "it enters": "with an additional +1/+1 counter on it if it's a
    creature", "with X additional +1/+1 counters on it"."""
    if not stream.accept("with"):
        return False
    amount = parse_value(stream)
    if amount is None or not (stream.accept("additional") or amount.is_constant):
        return False
    kind = stream.next().text
    if not stream.accept("counter", "counters") or not stream.accept("on") or not stream.accept("it", "them", "him", "her"):
        return False
    onto = ObjectFilter(source_only=True)
    said: tuple[str, ...] = ()
    look = stream.mark()
    if stream.accept("if"):
        if stream.accept_phrase("you control that creature"):
            said = (COPIES_YOURS,)
        elif stream.accept("it's", "they're") and (described := parse_object_filter(stream)) is not None:
            onto = replace(described, source_only=True, count=None)
        else:
            stream.reset(look)
            return False
    found["enters_with"] = (*found.get("enters_with", ()), Effect(
        EffectKind.ADD_COUNTERS, targets=onto, amount=amount, counter_type=kind, keywords=said, text="enters with counters",
    ))
    return True


def _copy_is(stream: Stream, found: dict) -> bool:
    """After "it's": "not legendary", "7/7", "a 4/4 black Zombie", "an
    artifact in addition to its other types"."""
    if stream.accept_phrase("not legendary"):
        found["nonlegendary"] = True
        return True
    article = stream.accept("a", "an")
    token = stream.peek()
    said = False
    if token.kind is TokenKind.PT:
        power, _, toughness = token.text.partition("/")
        if not (power.isdigit() and toughness.isdigit()):
            return False
        stream.next()
        found.update(power=int(power), toughness=int(toughness))
        following = stream.peek()
        described = following.lower in {**COLOUR_WORDS, **TYPE_WORDS} or (
            following.text[:1].isupper() and singular(following.text)
        )
        if not article and not described:
            return True
        said = True
    colors, types, supertypes, subtypes = Color.NONE, CardType.NONE, Supertype.NONE, []
    while True:
        token = stream.peek()
        word = token.lower
        if word in COLOUR_WORDS:
            colors |= COLOUR_WORDS[word]
        elif word in TYPE_WORDS:
            types |= TYPE_WORDS[word]
        elif word in SUPERTYPE_WORDS:
            supertypes |= SUPERTYPE_WORDS[word]
        elif word == "and" and (colors or supertypes) and stream.peek(1).lower in {**COLOUR_WORDS, **SUPERTYPE_WORDS}:
            pass
        elif token.kind is TokenKind.WORD and token.text[:1].isupper() and singular(token.text):
            subtypes.append(singular(token.text))
        else:
            break
        stream.next()
    added = add_colors = False
    if stream.accept_phrase("in addition to"):
        if not stream.accept("its", "their", "his", "her") or not stream.accept("other"):
            return False
        add_colors = bool(stream.accept_phrase("colors and"))
        stream.accept("creature", "card")
        if not stream.accept("types"):
            return False
        added = True
    if not (said or colors or types or supertypes or subtypes):
        return False
    if any(key in found for key in ("colors", "types", "subtypes")):
        return False
    if colors:
        found.update(colors=colors, add_colors=add_colors)
    if types or supertypes or subtypes:
        found.update(types=types, supertypes=supertypes, subtypes=tuple(subtypes), in_addition=added)
    if stream.accept_phrase("with no mana cost"):
        found["no_mana_cost"] = True
    if stream.at("with"):
        # "... a 6/6 green Dinosaur creature *with trample*"
        stream.next()
        granted = _quoted_run(stream)
        found["abilities"] = found.get("abilities", ()) + granted
        return bool(granted)
    return True


@clause("extra-trigger")
def _extra_trigger(stream: Stream) -> Effect | None:
    """"If a triggered ability of a Shaman you control triggers, that ability
    triggers an additional time." (CR 603.2b.)

    And the other half of the family, which names the *cause* instead: "if a
    land entering causes a triggered ability of a permanent you control to
    trigger, that ability triggers an additional time." Same effect, and the
    two clauses differ only in which filter is which.
    """
    mark = stream.mark()
    if not stream.accept("if"):
        stream.reset(mark)
        return None

    cause = None
    whose = None
    event = None

    if stream.accept_phrase("a triggered ability of"):
        whose = parse_object_filter(stream)
        if whose is None:
            stream.reset(mark)
            return None
        if not stream.accept("triggers", "trigger"):
            stream.reset(mark)
            return None
    else:
        # "if a land entering causes a triggered ability of a permanent you
        # control to trigger" - the cause comes first and the affected
        # permanents second.
        cause = parse_object_filter(stream)
        if cause is None:
            stream.reset(mark)
            return None
        # "entering", "dying", "attacking" - the participle names the event,
        # and it matters: it was skipped, so Teysa ("a creature dying")
        # doubled a creature's *entering* triggers too. Only the events
        # below are read; any other participle leaves the ability unread.
        # It starts with the participle: anything else is the cause's noun
        # phrase going on unread ("a land *or Bird you control* entering" -
        # skipped, Traveling Chocobo counted only lands).
        if not stream.peek().lower.endswith("ing"):
            stream.reset(mark)
            return None
        words = []
        while not stream.done and not stream.at("causes"):
            if stream.peek().text in (".", ";", ","):
                stream.reset(mark)
                return None
            words.append(stream.next().lower)
        if not stream.accept("causes"):
            stream.reset(mark)
            return None
        event = _causing_event(" ".join(words))
        if event is None:
            stream.reset(mark)
            return None
        if not stream.accept_phrase("a triggered ability of"):
            stream.reset(mark)
            return None
        whose = parse_object_filter(stream)
        if whose is None:
            stream.reset(mark)
            return None
        if not stream.accept_phrase("to trigger"):
            stream.reset(mark)
            return None

    stream.skip_punct(",")
    # "that ability triggers an additional time" and "it triggers an
    # additional time" are the same sentence with a shorter pronoun.
    if not (
        stream.accept_phrase("that ability triggers an additional time")
        or stream.accept_phrase("it triggers an additional time")
    ):
        stream.reset(mark)
        return None

    return Effect(
        EffectKind.EXTRA_TRIGGER,
        targets=whose,
        trigger_cause=cause,
        trigger=event,
        amount=Value.of(1),
        text="that ability triggers an additional time",
    )


def _causing_event(words: str):
    """The event named by "a creature *dying* causes ..." (CR 603.2b), as
    the trigger condition the extra-trigger check compares against.

    ``None`` for a participle not listed here: better unread than doubling
    every trigger the cause takes part in.
    """
    from ..rules.cr600_spells_and_abilities.abilities import TriggerCondition
    from ..rules.kernel.events import EventKind as Kind

    events = {
        "entering": (Kind.ENTERS_BATTLEFIELD,),
        "entering the battlefield": (Kind.ENTERS_BATTLEFIELD,),
        "entering or leaving the battlefield": (Kind.ENTERS_BATTLEFIELD, Kind.LEAVES_BATTLEFIELD),
        "dying": (Kind.DIES,),
        "attacking": (Kind.ATTACKS,),
        "becoming the target of a spell or ability": (Kind.TARGETED,),
        "dealing combat damage to a player": (Kind.COMBAT_DAMAGE_DEALT,),
    }
    kinds = events.get(words)
    if kinds is None:
        return None
    return TriggerCondition(
        event_kinds=frozenset(kinds),
        to_player=words.endswith("to a player"),
        text=words,
    )


@clause("player-gains-keyword")
def _player_gains_keyword(stream: Stream) -> Effect | None:
    """"You gain protection from everything until your next turn."

    A player with a keyword, which is rare but real - protection and
    hexproof are both granted to players by the protection package. The
    grant clause reads objects only, so these failed on their own subject.
    """
    mark = stream.mark()
    players, targeted = parse_player_filter(stream)
    if players is None:
        stream.reset(mark)
        return None
    if not stream.accept("gain", "gains", "have", "has"):
        stream.reset(mark)
        return None

    granted = _quoted_run(stream)
    if not granted:
        stream.reset(mark)
        return None
    duration = _duration(stream)

    return Effect(
        EffectKind.GRANT_ABILITY,
        players=players,
        granted_abilities=granted,
        duration=duration,
        is_targeted=targeted,
        text="a player gains " + ", ".join(a.keyword or a.text for a in granted),
    )


@clause("you-and-permanents")
def _you_and_permanents(stream: Stream) -> Effect | None:
    """"You and permanents you control gain hexproof until end of turn."

    A subject that is a player and a set of objects at once, which no single
    filter can be. Read as the two effects it is: the player gains the
    ability, and so do the permanents. Teferi's Protection and the whole
    protection-package family are written this way.
    """
    mark = stream.mark()
    players, _ = parse_player_filter(stream)
    if players is None:
        stream.reset(mark)
        return None
    if not stream.accept("and"):
        stream.reset(mark)
        return None

    spec = parse_object_filter(stream)
    if spec is None:
        stream.reset(mark)
        return None
    if not stream.accept("gain", "gains", "have", "has"):
        stream.reset(mark)
        return None

    granted = _quoted_run(stream)
    if not granted:
        stream.reset(mark)
        return None
    duration = _duration(stream)

    names = ", ".join(a.keyword or a.text for a in granted)
    return Effect(
        EffectKind.SEQUENCE,
        children=(
            Effect(
                EffectKind.GRANT_ABILITY,
                players=players,
                granted_abilities=granted,
                duration=duration,
                text=f"you gain {names}",
            ),
            Effect(
                EffectKind.GRANT_ABILITY,
                targets=spec,
                granted_abilities=granted,
                duration=duration,
                text=f"those permanents gain {names}",
            ),
        ),
        text=f"you and your permanents gain {names}",
    )


@clause("its-type-now")
def _its_type_now(stream: Stream) -> Effect | None:
    """"It's an enchantment." - a sentence that changes a type (CR 205.1b).

    The subject is the pronoun for whatever the sentence before it acted on,
    which the resolution remembers. The Enduring cycle is the shape: the
    creature comes back, and it comes back as an enchantment.
    """
    mark = stream.mark()
    if not (
        stream.accept_phrase("it's")
        or stream.accept_phrase("it is")
        or stream.accept_phrase("they're")
    ):
        stream.reset(mark)
        return None
    stream.accept("still")
    stream.accept("a", "an")

    spec = parse_object_filter(stream)
    if spec is None or not spec.types_all:
        stream.reset(mark)
        return None

    return Effect(
        EffectKind.ADD_TYPE,
        targets=ObjectFilter(remembered=True),
        types=spec.types_all,
        keywords=spec.subtypes_all,
        duration=Duration.PERMANENT,
        text="it's an ... now",
    )


@clause("shuffle-into-library")
def _shuffle_into_library(stream: Stream) -> Effect | None:
    """"The owner of target permanent shuffles it into their library."

    A move to the library dressed as a shuffle, and the only sentence in the
    grammar whose subject is a possessive player and whose object is the
    permanent that possessive was taken from. Chaos Warp is the reason it
    matters: read as a plain shuffle it removes nothing.
    """
    mark = stream.mark()
    subject, targeted = _owned_object(stream)
    if subject is None:
        players, _ = parse_player_filter(stream)
        if players is None:
            stream.reset(mark)
            return None
        targeted = False

    if not stream.accept("shuffles", "shuffle"):
        stream.reset(mark)
        return None
    if subject is None:
        if not stream.accept("it", "them"):
            stream.reset(mark)
            return None
        targeted = False
    else:
        stream.accept("it", "them")

    if not stream.accept("into"):
        stream.reset(mark)
        return None
    if not (
        stream.accept_phrase("their library")
        or stream.accept_phrase("its owner's library")
        or stream.accept_phrase("their owner's library")
        or stream.accept_phrase("your library")
    ):
        stream.reset(mark)
        return None

    return Effect(
        EffectKind.MOVE_ZONE,
        targets=subject if subject is not None else ObjectFilter(remembered=True),
        zone=Zone.LIBRARY,
        is_targeted=targeted,
        # CR 701.24a: shuffled in, not put on the bottom.
        keywords=("shuffle",),
        text="shuffle it into its owner's library",
    )


def _owned_object(stream: Stream):
    """The object in "the owner of target permanent" and "target creature's
    owner": what the sentence then moves. The player phrase alone kept only
    "its owner" and dropped the object, so Chaos Warp moved nothing. (None,
    False) and nothing consumed when the subject isn't one of these."""
    mark = stream.mark()
    stream.accept("the")
    if stream.accept("owner"):
        if stream.accept("of"):
            subject, targeted = parse_target(stream)
            if subject is not None and not subject.includes_players:
                return subject, targeted
        stream.reset(mark)
        return None, False
    stream.reset(mark)
    # "target creature's owner": the possessive ends a noun phrase.
    for offset in range(1, 6):
        token = stream.peek(offset - 1)
        if token.kind is not TokenKind.WORD:
            break
        if token.text.endswith("'s") and stream.peek(offset).lower == "owner":
            words = [stream.peek(i).text for i in range(offset - 1)] + [token.text[:-2]]
            inner = Stream.of(" ".join(words))
            subject, targeted = parse_target(inner)
            if subject is None or not inner.done or subject.includes_players:
                return None, False
            for _ in range(offset + 1):
                stream.next()
            return subject, targeted
    return None, False


@clause("shuffle-cards-into-library")
def _shuffle_cards_into_library(stream: Stream) -> Effect | None:
    """"Shuffle your graveyard into your library", "each player shuffles their
    hand and graveyard into their library", "shuffle this into its owner's
    library" (CR 701.24a). A spell that moves itself this way is not also put
    into the graveyard (CR 608.2m)."""
    from .shuffled_in import shuffled_into_library

    return shuffled_into_library(stream)


@clause("attach")
def _attach(stream: Stream) -> Effect | None:
    """"Attach it to target creature you control." (CR 701.3.)

    The Equipment moves to a new permanent without changing zone, so it is
    its own keyword action rather than a move. Every "when this enters,
    attach it" and every Equipment-matters trigger in the format needs it.
    """
    mark = stream.mark()
    stream.accept("you")
    stream.accept("may")
    if not stream.accept("attach", "attaches"):
        stream.reset(mark)
        return None

    # "attach it", "attach that Equipment", "attach this Aura".
    what, what_is_targeted = parse_target(stream)
    if what is None:
        stream.reset(mark)
        return None

    if not stream.accept("to"):
        stream.reset(mark)
        return None
    to_the_token = stream.at_phrase("the token")
    recipient, targeted = parse_target(stream)
    if recipient is not None and what.attached_to is not None and recipient.other_than_source:
        # "Attach target Aura attached to a creature to *another* creature":
        # other than that one, which staying on does nothing (CR 701.3b).
        recipient = replace(recipient, other_than_source=False)
    if recipient is not None and recipient.of_chosen_type and not recipient.subtypes_any:
        stream.reset(mark)
        return None  # "to another permanent of that type": the old host's
    if recipient is None or to_the_token and what.remembered:
        # "You may attach it to the token" (Ajani's Chosen): two objects, and
        # only one of them is "it" to the resolution.
        stream.reset(mark)
        return None

    return Effect(
        EffectKind.ATTACH,
        targets=recipient,
        attached_to=what,
        is_targeted=targeted,
        # "Attach target Equipment you control to ...": a target of its own.
        children=(
            Effect(
                EffectKind.DESIGNATE,
                targets=what,
                is_targeted=True,
                text="the one attached",
            ),
        )
        if what_is_targeted
        else (),
        text="attach it to something",
    )


@clause("put-a-counter-of-choice")
def _put_a_counter_of_choice(stream: Stream) -> Effect | None:
    """"Put your choice of a reach counter, a vigilance counter, or a trample counter on it"."""
    return choice_of_counters(stream) if stream.accept("put") else None


@clause("put-as-many-counters")
def _put_as_many_counters(stream: Stream) -> Effect | None:
    """"Put those counters on target creature you control" (Iron Apprentice)."""
    return put_as_many(stream) if stream.accept("put") else None


@clause("move-counters")
def _move_counters(stream: Stream) -> Effect | None:
    """"Move a counter from target permanent you control onto a second target
    permanent." (CR 122.5.)

    One instruction about two objects: nothing is removed unless it is put,
    and nothing is put unless it is removed. Its two children say what it is
    taken from and what it is put onto. No kind named ("a counter", "all
    counters") is an empty ``counter_type``.
    """
    mark = stream.mark()
    if not stream.accept("move"):
        return None

    everything = stream.accept("all")
    any_number = not everything and bool(
        stream.accept_phrase("any number of") or stream.accept_phrase("one or more")
    )
    amount = Value(kind=ValueKind.COUNTERS)
    if not everything and not any_number:
        number = stream.accept_number()
        if number is not None:
            amount = Value.of(number)
        elif stream.accept("x"):
            amount = Value(kind=ValueKind.X)
        else:
            amount = Value.of(1)

    counter = "" if stream.accept("counter", "counters") else _counter_word(stream)
    if counter is None or not stream.accept("from"):
        stream.reset(mark)
        return None
    stream.accept("among")
    origin, origin_targeted = parse_target(stream)
    if origin is None or not stream.accept("onto", "to", "on"):
        stream.reset(mark)
        return None
    second = stream.accept("a", "an") and stream.accept("second")
    recipient, targeted = parse_target(stream)
    if recipient is None or (second and not (targeted and origin_targeted)):
        stream.reset(mark)
        return None
    if everything or any_number:
        amount = replace(amount, counter_type=counter)

    return Effect(
        EffectKind.MOVE_COUNTERS,
        counter_type=counter,
        amount=amount,
        up_to=any_number,
        children=(
            Effect(
                EffectKind.REMOVE_COUNTERS,
                targets=origin,
                counter_type=counter,
                amount=amount,
                is_targeted=origin_targeted,
                text="remove counters",
            ),
            Effect(
                EffectKind.ADD_COUNTERS,
                targets=recipient,
                counter_type=counter,
                amount=amount,
                is_targeted=targeted,
                distinct_from_earlier_targets=bool(second),
                text="put those counters on it",
            ),
        ),
        text="move counters",
    )


@clause("delayed-sentence")
def _delayed_sentence(stream: Stream) -> Effect | None:
    """"At the beginning of the next end step, exile it." (CR 603.7.)

    A delayed trigger written as its own sentence rather than as a tail. Same
    ability, and the trailing form was the only one read - so "Counter target
    spell. At the beginning of your next main phase, add ..." failed on the
    second sentence and lost the first.
    """
    from .triggers import parse_delayed_when

    mark = stream.mark()
    when = parse_delayed_when(stream)
    if when is None:
        stream.reset(mark)
        return None
    stream.skip_punct(",")

    body = parse_effects(stream)
    if not body:
        stream.reset(mark)
        return None

    return Effect(
        EffectKind.DELAYED_TRIGGER,
        trigger=when,
        children=tuple(body),
        text="later",
    )


@clause("extra-phase")
def _extra_phase(stream: Stream) -> Effect | None:
    """"After this phase, there is an additional combat phase."

    And "after this main phase, there is an additional combat phase followed
    by an additional main phase", "there are two additional combat phases".
    One EXTRA_PHASE per phase, its ``amount`` the phase (CR 500.8; the
    engines read it as the phase to add). They were one effect whose amount
    was the *number* of phases, so "an additional combat phase" (1) added a
    main phase and "combat followed by main" (2) only the combat. The engine
    runs the most recently added extra phase first, so they're listed last
    phase first.
    """
    from ..rules.kernel.enums import Phase

    mark = stream.mark()
    when = Value.of(0)
    if stream.accept_phrase("after the second main phase this turn"):
        when = Value.of(2)  # World at War
    else:
        stream.accept("after")
        stream.accept("this")
        stream.accept("main", "combat")
        stream.accept("phase")
    stream.skip_punct(",")

    if not (
        stream.accept_phrase("there is") or stream.accept_phrase("there's") or stream.accept_phrase("there are")
    ):
        stream.reset(mark)
        return None
    repeat = 1
    look = stream.mark()
    count = stream.accept_number()
    if count is not None and stream.at("additional"):
        repeat = count
    else:
        stream.reset(look)
        stream.accept("an", "a")
    if not stream.accept("additional"):
        stream.reset(mark)
        return None

    phases: list = []
    while True:
        word = stream.peek().lower
        if word not in ("combat", "main"):
            break
        stream.next()
        stream.accept("phase", "phases")
        phases.append(Phase.COMBAT if word == "combat" else Phase.POSTCOMBAT_MAIN)
        look = stream.mark()
        # "an additional combat phase *after this phase* followed by an
        # additional main phase" (All-Out Assault): the timing mid-list.
        stream.accept_phrase("after this phase")
        if stream.accept_phrase("followed by"):
            stream.accept("an", "a")
            stream.accept("additional")
            continue
        stream.reset(look)
        break

    if not phases or (repeat != 1 and len(phases) != 1):
        stream.reset(mark)
        return None
    phases = phases * repeat
    # "after this phase" and "after this main phase" say when; the engine
    # inserts the phase after the current one either way.
    stream.accept_phrase("after this phase")
    stream.accept_phrase("after this main phase")

    effects = tuple(
        Effect(EffectKind.EXTRA_PHASE, players=YOU, amount=Value.of(int(phase)), amount2=when, text="an additional phase")
        for phase in reversed(phases)
    )
    if len(effects) == 1:
        return effects[0]
    return Effect(EffectKind.SEQUENCE, children=effects, text="additional phases")


@clause("in-that-combat")
def _in_that_combat(stream: Stream) -> Effect | None:
    from .extra_phases import in_that_combat

    return in_that_combat(stream)


@clause("distribute-counters")
def _distribute_counters(stream: Stream) -> Effect | None:
    """"Distribute two +1/+1 counters among one or two target creatures you
    control." (CR 601.2d.)

    The division is chosen at announcement and every target must get at
    least one, so the *number of targets* is bounded by the number of
    counters. Read as an ordinary "put N counters on each" it would give two
    counters to each of two creatures - twice the card.
    """
    mark = stream.mark()
    if not stream.accept("distribute"):
        stream.reset(mark)
        return None

    amount = parse_value(stream) or Value.of(1)
    counter = _counter_word(stream)
    if counter is None:
        stream.reset(mark)
        return None
    if not stream.accept("among"):
        stream.reset(mark)
        return None

    targets, targeted = parse_target(stream)
    if targets is None:
        stream.reset(mark)
        return None

    return Effect(
        EffectKind.ADD_COUNTERS,
        targets=targets,
        counter_type=counter,
        amount=amount,
        divided=True,
        is_targeted=targeted,
        text=f"distribute {amount} {counter} counters",
    )


@clause("win-the-game")
def _win_the_game(stream: Stream) -> Effect | None:
    """"You win the game." (CR 104.2a.)"""
    mark = stream.mark()
    players, targeted = parse_player_filter(stream)
    if players is None:
        stream.reset(mark)
        return None
    if not stream.accept("win", "wins"):
        stream.reset(mark)
        return None
    if not stream.accept_phrase("the game"):
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.PLAYER_WINS,
        players=players,
        is_targeted=targeted,
        text="wins the game",
    )


@clause("lose-the-game")
def _lose_the_game(stream: Stream) -> Effect | None:
    """"You lose the game." (Demonic Pact), "that player loses the game"
    (Phage), "target player loses the game" (Door to Nothingness). CR 104.3e."""
    mark = stream.mark()
    players, targeted = parse_player_filter(stream)
    if players is None or not stream.accept("lose", "loses") or not stream.accept_phrase("the game"):
        stream.reset(mark)
        return None
    return Effect(EffectKind.PLAYER_LOSES, players=players, is_targeted=targeted, text="loses the game")


@clause("life-total-becomes")
def _life_total_becomes(stream: Stream) -> Effect | None:
    """"Your life total becomes 10", "target opponent's life total becomes
    10", "each player's life total becomes the number of creatures they
    control". They gain or lose the difference (CR 119.5)."""
    mark = stream.mark()
    whose = _life_total_of(stream)
    if whose is None or not stream.accept_phrase("life total becomes"):
        stream.reset(mark)
        return None
    players, targeted = whose
    value = _new_life_total(stream)
    if value is None:
        stream.reset(mark)
        return None
    return Effect(EffectKind.SET_LIFE, players=players, is_targeted=targeted, amount=value, text="life total becomes")


def _life_total_of(stream: Stream):
    """"your", "target player's", "each player's", "that player's"."""
    for words, scope in (
        ("your", PlayerScope.YOU),
        ("target player's", PlayerScope.TARGET_PLAYER),
        ("target opponent's", PlayerScope.TARGET_OPPONENT),
        ("each player's", PlayerScope.EACH_PLAYER),
        ("each opponent's", PlayerScope.EACH_OPPONENT),
        ("that player's", PlayerScope.REFERRED_PLAYER),
    ):
        if stream.accept_phrase(words):
            return PlayerFilter(scope), scope in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT)
    return None


def _new_life_total(stream: Stream) -> Value | None:
    """A number, a count, "[equal to] your starting life total", or "half
    your starting life total, rounded up"."""
    stream.accept_phrase("equal to")
    start = Value(kind=ValueKind.STARTING_LIFE)
    if stream.accept_phrase("your starting life total") or stream.accept_phrase("their starting life total"):
        return start
    if stream.accept_phrase("half your starting life total") or stream.accept_phrase("half their starting life total"):
        stream.skip_punct(",")
        if stream.accept_phrase("rounded up"):
            return Value(kind=ValueKind.HALF_ROUNDED_UP, operands=(start,))
        if stream.accept_phrase("rounded down"):
            return Value(kind=ValueKind.HALF_ROUNDED_DOWN, operands=(start,))
        return None
    return parse_value(stream)


@clause("two-player-subject")
def _two_player_subject(stream: Stream) -> Effect | None:
    """"You and target opponent each draw a card."

    Two player phrases sharing one verb. No single PlayerFilter names both,
    so it is read as the two effects it is - which is also what the rules
    say happens, simultaneously and to each of them.
    """
    mark = stream.mark()
    first, first_targeted = parse_player_filter(stream)
    if first is None:
        stream.reset(mark)
        return None
    if not stream.accept("and"):
        stream.reset(mark)
        return None
    second, second_targeted = parse_player_filter(stream)
    if second is None:
        stream.reset(mark)
        return None
    if not stream.accept("each"):
        stream.reset(mark)
        return None

    # What the two of them do is said in this sentence: "You and defending player each discard
    # a card or sacrifice a permanent. *You* draw a card for each land card ..." is you alone.
    start = stream.mark()
    end = next((i for i in range(start, len(stream.tokens)) if stream.tokens[i].text == "."), len(stream.tokens))
    sentence = replace(stream, tokens=stream.tokens[:end], pos=start)
    body = parse_effects(sentence)
    if not body:
        stream.blocked = max(stream.blocked, sentence.blocked)
        stream.reset(mark)
        return None
    stream.reset(sentence.mark())

    from dataclasses import replace as _replace

    def _for(who, targeted):
        done = []
        for effect in body:
            effect = _replace(effect, players=who, is_targeted=targeted)
            if effect.kind is EffectKind.CHOOSE_MODE:
                # "... each discard a card or sacrifice a permanent": each picks their own, as it happens.
                from .counter_moves import AS_IT_RESOLVES

                effect = _replace(effect, children=tuple(_replace(one, players=who) for one in effect.children), keywords=(AS_IT_RESOLVES,))
            done.append(effect)
        return tuple(done)

    return Effect(
        EffectKind.SEQUENCE,
        children=(*_for(first, first_targeted), *_for(second, second_targeted)),
        text="each of two players",
    )


@clause("class-level")
def _class_level(stream: Stream) -> Effect | None:
    """"Level 2" as the whole effect of an activated ability (CR 716.2a).

    A Class's level-up ability is written as a bare "Level N" after the cost.
    The engine already tracks the level and gates the bands on it; only the
    two-word sentence was unreadable.
    """
    mark = stream.mark()
    if not stream.accept("level"):
        stream.reset(mark)
        return None
    level = stream.accept_number()
    if level is None:
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.SET_CLASS_LEVEL,
        targets=SELF,
        amount=Value.of(level),
        text=f"level {level}",
    )


@clause("spend-only")
def _spend_only(stream: Stream) -> Effect | None:
    """"Spend this mana only to cast creature spells." (CR 106.6).

    A rider on mana already in the pool rather than an effect of its own, so
    it produces no opcode - it narrows the ADD_MANA that came before it, which
    ``_attach_mana_restriction`` does once the sentence is complete.
    """
    from .spending import spending

    said = spending(stream)
    return None if said is None else Effect(EffectKind.NOTHING, mana_restriction=said, text="spend only: " + said.key)


@clause("prevent-damage")
def _prevent_damage(stream: Stream) -> Effect | None:
    """"Prevent all damage that would be dealt to you this turn." (CR 615)."""
    if not stream.accept("prevent"):
        return None
    if stream.accept("all"):
        amount = Value.of(-1)  # -1 means "all", which the executor reads.
    elif stream.accept_phrase("the next"):
        # "Prevent the next 3 damage that would be dealt to any target this
        # turn" - a shield of a fixed size rather than a blanket.
        amount = parse_value(stream)
        if amount is None:
            amount = Value.of(1)
    else:
        amount = parse_value(stream)
        if amount is None:
            return None

    # "combat damage" is narrower than "damage", and Fog effects are written
    # both ways. The word used to be consumed and forgotten, which turned every
    # Fog into a blanket that also stopped a Lightning Bolt. The shield already
    # chooses which events it watches, so the narrowing is carried on the
    # effect and read by ``_do_prevent_damage``.
    marker = ("combat",) if stream.accept("combat") else ("noncombat",) if stream.accept("noncombat") else ()
    if not stream.accept("damage"):
        return None
    from .prevention import by_a_source_of_choice, its_damage, to_you_and_yours

    if not stream.accept_phrase("that would be dealt"):
        return its_damage(stream, amount, marker)
    # "that would be dealt *by* non-Spider creatures" - whose damage, rather
    # than to whom. It can sit before the recipient or after the duration.
    source = _dealt_by(stream)
    # "that would be dealt *this turn* to Dogs you control": how long, said first.
    early = Duration.PERMANENT
    if source is None and stream.at_phrase("this turn to"):
        early = _duration(stream)
    # "that would be dealt *to and dealt by* that creature" - the shield runs
    # both ways round one object (CR 615). Read before the recipient because
    # that is where the card writes it. It used to be consumed and dropped,
    # so Maze of Ith stopped the damage dealt *to* the attacker and let the
    # attacker's own damage through.
    both_ways = source is None and stream.accept_phrase("to and dealt by")
    targets = players = None
    targeted = False
    if both_ways or stream.accept("to"):
        both = to_you_and_yours(stream)
        if both is not None:
            targets, players = both
        elif stream.accept_phrase("any target"):
            targets, targeted = replace(ANY_TARGET), True
        else:
            targets, targeted = parse_target(stream)
        if both is not None:
            pass
        elif targets is None:
            players, targeted = parse_player_filter(stream)
            if players is None:
                return None
        elif stream.accept_phrase("and each player"):
            # "to each creature and each player" (Kitsune Palliator).
            players = PlayerFilter(PlayerScope.EACH_PLAYER)
        # "dealt to that creature *and dealt by* it" - the trailing form.
        if not both_ways and targets is not None and source is None:
            look = stream.mark()
            if stream.accept_phrase("and dealt by") and stream.accept_phrase(
                "that creature"
            ) or _accepted_pronoun(stream, look):
                both_ways = True
            else:
                stream.reset(look)
        if both_ways and (targets is None or players is not None):
            return None
    duration = _duration(stream)
    if duration is Duration.PERMANENT:
        duration = early
    chosen = None
    if source is None and not both_ways:
        source = _dealt_by(stream)
        chosen = by_a_source_of_choice(stream) if source is None else None
        if chosen is not None:
            source, more = chosen
            marker = (*marker, *more)
        if duration is Duration.PERMANENT:
            duration = _duration(stream)
    if targets is None and players is None and source is None and chosen is None and targeted:
        return None
    from .prevention import with_the_rest

    shield = Effect(
        EffectKind.PREVENT_DAMAGE,
        targets=targets,
        players=players,
        damage_source=source,
        both_ways=both_ways,
        amount=amount,
        duration=duration,
        is_targeted=targeted,
        keywords=marker,
        text="prevent damage",
    )
    # "You gain life equal to the damage prevented this way." (CR 615.5)
    return with_the_rest(stream, shield, standing=False) if stream.at(".") else shield


@clause("prevent-that-damage")
def _prevents_that_damage(stream: Stream) -> Effect | None:
    """"If damage would be dealt to this creature, prevent that damage and
    put that many +1/+1 counters on it" (CR 615.1, 615.5)."""
    from .prevention import prevents_that

    return prevents_that(stream)


def _dealt_by(stream: Stream):
    """"by <sources>" after "damage that would be dealt" - ``None`` if absent.

    The filter is kept as the noun reader gives it: "by creatures" means
    creatures on the battlefield, "by this artifact" the source itself.
    """
    mark = stream.mark()
    if not stream.accept("by"):
        return None
    if stream.at("a", "an") and stream.at_phrase("a source of your choice"):
        stream.reset(mark)
        return None
    spec = parse_object_filter(stream)
    if spec is None or spec.includes_players:
        stream.reset(mark)
        return None
    spec = replace(spec, count=None, up_to=False)
    if spec.zones == frozenset({Zone.BATTLEFIELD}) and any(t.lower in ("source", "sources") for t in stream.tokens[mark : stream.mark()]):
        spec = replace(spec, zones=frozenset())  # CR 609.7: a spell as much as a permanent
    return spec


def _accepted_pronoun(stream: Stream, look: int) -> bool:
    """"and dealt by it" / "and dealt by them" - the recipient again."""
    stream.reset(look)
    return stream.accept_phrase("and dealt by it") or stream.accept_phrase(
        "and dealt by them"
    )


# ---------------------------------------------------------------------------
# "Where X is ..." (CR 107.3)
# ---------------------------------------------------------------------------


@clause("where-x-is")
def _where_x_is(stream: Stream) -> Effect | None:
    """A trailing "where X is ..." clause.

    The definition trails the effect that uses it (CR 107.3b), so this cannot
    fill it in from where it sits - ``parse_effects`` substitutes once the
    whole sentence is read. Discarding the definition instead would leave X at
    whatever the spell announced, which for a non-X spell is zero: the card
    would parse, resolve, and do nothing at all.
    """
    if not stream.accept("where"):
        return None
    if not stream.accept("X", "x"):
        return None
    if not stream.accept("is"):
        return None
    value = parse_value(stream)
    if value is None:
        return None
    return Effect(EffectKind.NOTHING, amount=value, text="where X is ...")


# ---------------------------------------------------------------------------
# Leading durations and timing qualifiers
# ---------------------------------------------------------------------------


@clause("leading-duration")
def _leading_duration(stream: Stream) -> Effect | None:
    """"Until end of turn, target creature gains flying."

    Oracle text puts the duration first about as often as last, and the
    meaning is identical. Rather than teach every clause to look both ways,
    the leading form parses the rest of the sentence and stamps the duration
    onto whatever came back.
    """
    mark = stream.mark()
    # "Whenever a creature enters this turn, you may draw a card": the
    # trigger reader stops before "this turn", which names how long the
    # trigger lasts, not its effects - a permanent change it makes stays.
    window = stream.at("this")
    duration = _duration(stream)
    if duration is Duration.PERMANENT:
        stream.reset(mark)
        return None
    stream.skip_punct(",")

    # Only this sentence: "Until end of turn, target creature gains flying.
    # Goad it." - the goad is not until end of turn (auditor's F44). The
    # sentence is read on its own and the cursor moves past it; what follows
    # is read by the caller as the next sentence.
    end = _sentence_end(stream)
    sentence = Stream(stream.tokens[stream.pos:end])
    inner = parse_effects(sentence)
    if inner is None or not sentence.done:
        stream.reset(mark)
        return None
    # A reader can step past the end of its tokens; the sentence ends here.
    stream.pos += min(sentence.pos, len(sentence.tokens))
    return Effect(
        EffectKind.SEQUENCE,
        children=tuple(inner) if window else tuple(_stamp(effect, duration) for effect in inner),
        duration=duration,
        text="for a duration",
    )


def _sentence_end(stream: Stream) -> int:
    """The index of the period closing the sentence at the cursor.

    The period itself is left for the caller: it is what tells the effect
    reader that a following "If that creature is legendary, draw a card." is
    a sentence of its own, not an "if" trailing the effect just read (Venat).
    A period inside a quoted ability ("... gains "{T}: Add {G}."") does not
    close the sentence it sits in.
    """
    quoted = False
    for index in range(stream.pos, len(stream.tokens)):
        text = stream.tokens[index].text
        if text == '"':
            quoted = not quoted
        elif text == "." and not quoted:
            return index
    return len(stream.tokens)


#: Wrappers whose children happen as part of the same instruction, and so
#: fall under a leading duration. Not a delayed trigger or a choice of modes:
#: their children are not this sentence's effects.
_DURATION_WRAPPERS = frozenset({EffectKind.SEQUENCE, EffectKind.OPTIONAL, EffectKind.CONDITIONAL})


def _stamp(effect: Effect, duration: Duration) -> Effect:
    """Give an effect a duration, unless it already chose one of its own.

    Into the wrappers too: the engine reads a duration off each effect it
    runs, never off a SEQUENCE. "Until end of turn, target creature loses
    all abilities and becomes a blue Frog with base power and toughness 1/1"
    is one SEQUENCE of three, and only the SEQUENCE got the duration - Turn to
    Frog was permanent (auditor's F33).
    """
    from dataclasses import replace

    if effect.kind in _DURATION_WRAPPERS and effect.children:
        effect = replace(effect, children=tuple(_stamp(c, duration) for c in effect.children))
    # ``!=``, not ``is not``: a duration is often a plain int, and 0 is not
    # the enum member - which skipped every one of them.
    if effect.duration != Duration.PERMANENT:
        return effect
    return replace(effect, duration=duration)


@clause("timing-qualifier")
def _timing_qualifier(stream: Stream) -> Effect | None:
    """"Activate only as a sorcery.", "Activate only if you control a Forest."

    Consumed whole, to the end of its sentence, and deliberately *not*
    interpreted here. What the restriction means is ``compile``'s to decide,
    because it is a property of the ability rather than an effect the ability
    produces - it changes the ability's timing, its once-per-turn limit or its
    activation condition, none of which a clause can reach.

    Reading it in two places is what made "Activate only as a sorcery and only
    if you control a Goblin" fail: this clause recognised the first half, left
    the second, and the ability died on a conjunction. One reader, one answer,
    and ``compile._activation_condition`` fails the ability when that answer
    is "not understood".
    """
    mark = stream.mark()
    if not stream.accept("activate"):
        return None
    stream.accept_phrase("this ability")
    if not stream.accept("only"):
        stream.reset(mark)
        return None
    while not stream.done and stream.peek().text not in (".", ";"):
        stream.next()
    if stream.mark() == mark:
        return None
    return Effect(EffectKind.NOTHING, text="activate only ...")


# "Spend this mana only to cast creature spells" (CR 106.6) is deliberately
# absent. Consuming it without attaching the restriction to the mana would make
# the engine *more* permissive than the card - mana usable on anything - and a
# parser that loosens a restriction is worse than one that fails: the game
# keeps running and quietly allows plays the card forbids. Until the mana
# system carries the restriction through, these abilities stay unread.


# ---------------------------------------------------------------------------
# Permission to play, and additional costs
# ---------------------------------------------------------------------------


def _if_its_mana_value(stream: Stream, targets: ObjectFilter) -> ObjectFilter | None:
    """"You may cast that card without paying its mana cost *if that spell's
    mana value is 8 or less*", "... *if it's a spell with mana value less than
    4*": which spell it lets you cast (CR 601.3e)."""
    mark = stream.mark()
    if not stream.accept("if"):
        return targets
    if any(
        stream.accept_phrase(words)
        for words in (
            "that spell's mana value is", "the spell's mana value is", "the resulting spell's mana value is",
            "that card's mana value is", "its mana value is",
        )
    ):
        limit = parse_comparison(stream)
        if limit is not None and targets.mana_value is None:
            return replace(targets, mana_value=limit)
    elif stream.accept("it's"):
        described = parse_object_filter(stream)
        if described is not None and targets == ObjectFilter(remembered=True) and not described.up_to:
            return replace(described, remembered=True, count=None, zones=frozenset(), is_ability=None)
    stream.reset(mark)
    return targets


@clause("may-play")
def _may_play(stream: Stream) -> Effect | None:
    """"You may play that card." / "You may cast this card from your graveyard."

    CR 601.3: permission to play from an unusual zone. Playing is not free -
    the spell still pays its cost - so this is PLAY_FROM_ZONE rather than the
    free-cast opcode, and confusing the two would make every impulse-draw card
    a Black Lotus.
    """
    if in_static_text():
        return None  # nothing resolves: a standing permission (``permissions``) or nothing read
    mark = stream.mark()
    stream.accept("you")
    if not stream.accept("may"):
        stream.reset(mark)
        return None
    if not stream.accept("play", "cast"):
        stream.reset(mark)
        return None

    targets, targeted = parse_target(stream)
    if targets is None:
        if not stream.accept("it", "them", "that"):
            return None
        stream.accept("card", "cards")
        targets, targeted = SELF, False

    origin = None
    if targets.zones == {Zone.STACK} and not targeted and (targets.from_pile or stream.accept_phrase("from among")):
        # "any number of spells with mana value X or less from among them"
        kept = None
        if not targets.from_pile and not any(stream.accept_phrase(words) for words in AMONG_THOSE):
            kept = exiled_with_this(stream) or cards_somewhere(stream)
            if kept is None:
                return None
        if kept is not None and (kept.designated or kept.has_counter):
            # "... from among cards you own in exile with dream counters on them"
            targets = replace(
                targets, designated=kept.designated or targets.designated,
                has_counter=kept.has_counter or targets.has_counter,
                counter_constraint=kept.counter_constraint if kept.has_counter else targets.counter_constraint,
            )
        targets = replace(
            targets,
            zones=frozenset() if kept is None else kept.zones,
            owner=targets.owner if kept is None else kept.owner,
            linked_to_source=kept is not None and kept.linked_to_source,
            is_ability=None,
            from_pile=kept is None,
            types_none=targets.types_none | CardType.LAND,
        )
    elif stream.accept("from"):
        origin = parse_zone(stream)
        if origin is None:
            return None

    free = bool(
        stream.accept_phrase("without paying its mana cost")
        or stream.accept_phrase("without paying their mana costs")
    )
    price = None if free else cast_by_paying(stream)
    look = stream.mark()
    _duration(stream)
    if stream.mark() != look:
        # "... this turn": permission for a time (``permissions``), and not
        # something done now (CR 608.2g).
        return None
    if free:
        targets = _if_its_mana_value(stream, targets)
        if targets is None:
            return None

    if price is not None and price.pays_mana_cost:
        return None
    any_mana = not free and price is None and _any_mana(stream)
    return Effect(
        EffectKind.CAST_WITHOUT_PAYING if free or price is not None else EffectKind.PLAY_FROM_ZONE,
        targets=targets,
        pay_cost=None if price is None else price.cost,
        from_zone=origin,
        players=YOU,
        is_targeted=targeted,
        keywords=("any mana",) if any_mana else (),
        text="you may play it",
    )


@clause("somebody-casts-free")
def _somebody_casts_free(stream: Stream) -> Effect | None:
    """"They may cast that card without paying its mana cost" (Tibalt's
    Trickery), "the player casts it without paying its mana cost if able"
    (Omen Machine): ``players`` cast it, and "if able" gives no choice
    (``MUST_CAST``; CR 608.2g, 118.9)."""
    if in_static_text():
        return None
    who, targeted = parse_player_filter(stream)
    if who is None or targeted or who.scope in (PlayerScope.YOU, PlayerScope.EACH_PLAYER, PlayerScope.EACH_OPPONENT):
        return None
    may = stream.accept("may")
    if not stream.accept("cast" if may else "casts"):
        return None
    if stream.accept_phrase("the card") or stream.accept_phrase("the spell"):
        targets = ObjectFilter(remembered=True, zones=frozenset())
    else:
        targets, targeted = parse_target(stream)
        if targets is None or targeted:
            return None
    if not (stream.accept_phrase("without paying its mana cost") or stream.accept_phrase("without paying their mana costs")):
        return None
    must = bool(stream.accept_phrase("if able"))
    if must == bool(may) or not (stream.done or stream.at(".")):
        return None
    return Effect(
        EffectKind.CAST_WITHOUT_PAYING, targets=targets, players=who, keywords=(MUST_CAST,) if must else (), text="they cast it free"
    )


#: On a CAST_WITHOUT_PAYING: it's cast if able, and not if its caster likes.
MUST_CAST = "if able"


@clause("only-during")
def _only_during(stream: Stream) -> Effect | None:
    """"Only on your turn." / "During your turn, ..." - a timing qualifier.

    Consumed so the sentence completes. When it qualifies an activated
    ability the compiler has already set the timing from the line; when it
    qualifies a continuous effect the condition is the active player, which
    the engine reads from ``IS_YOUR_TURN``.
    """
    from ..rules.kernel.query import Condition, ConditionKind

    mark = stream.mark()
    stream.accept("only")
    if not stream.accept("during", "on"):
        stream.reset(mark)
        return None
    yours = Condition(kind=ConditionKind.IS_YOUR_TURN, text="during your turn")
    if stream.accept_phrase("your turn") or stream.accept_phrase("each of your turns"):
        condition = yours
    elif (
        stream.accept_phrase("an opponent's turn")
        or stream.accept_phrase("each opponent's turn")
        or stream.accept_phrase("turns other than yours")
    ):
        # "During turns other than yours, ..." (Mesa Lynx): any turn but yours.
        # Read as "your turn" before, which turned the condition around.
        condition = Condition(kind=ConditionKind.NOT, operands=(yours,), text="during an opponent's turn")
    else:
        stream.reset(mark)
        return None
    stream.skip_punct(",")

    inner = parse_effects(stream)
    if inner is None:
        if condition is not yours:
            # a timing restriction the compiler reads only for "your turn"
            stream.reset(mark)
            return None
        return Effect(EffectKind.NOTHING, text="only during your turn")
    return Effect(
        EffectKind.CONDITIONAL,
        condition=condition,
        children=tuple(inner),
        text=condition.text,
    )


@clause("of-their-choice")
def _of_their_choice(stream: Stream) -> Effect | None:
    """A trailing "of their choice" / "of your choice".

    It says *who* picks, which the engine already routes through the affected
    player's agent (CR 616.1). Consumed so the sentence completes.
    """
    mark = stream.mark()
    if not stream.accept("of"):
        return None
    if not (
        stream.accept_phrase("their choice")
        or stream.accept_phrase("your choice")
        or stream.accept_phrase("its controller's choice")
    ):
        stream.reset(mark)
        return None
    return Effect(EffectKind.NOTHING, text="of their choice")


@clause("planechase-only")
def _planechase_only(stream: Stream) -> Effect | None:
    """"Planeswalk.", "chaos ensues": a player may planeswalk only during a
    Planechase game (CR 701.31a), and only plane cards say what happens as
    chaos ensues (CR 311.7). In any other game these do nothing."""
    if not (stream.accept("planeswalk", "planeswalks") or stream.accept_phrase("chaos ensues")):
        return None
    if not (stream.done or stream.at(".", ",")):
        return None
    return Effect(EffectKind.NOTHING, text="nothing outside Planechase")


@clause("owners-put-on-library")
def _owners_put_on_library(stream: Stream) -> Effect | None:
    """"The owner of each card exiled with this Saga puts that card on the
    bottom of their library." (Trial of a Time Lord): all of them, each into
    its owner's library (CR 400.3)."""
    if not stream.accept_phrase("the owner of") or not stream.at("each"):
        return None
    cards = parse_object_filter(stream)
    if cards is None or not (stream.accept_phrase("puts that card on the") or stream.accept_phrase("puts it on the")):
        return None
    bottom = stream.at("bottom")
    if not stream.accept("top", "bottom") or not stream.accept_phrase("of their library"):
        return None
    return Effect(EffectKind.PUT_ON_LIBRARY, targets=cards, keywords=("bottom",) if bottom else (), text="put on library")


@clause("choose-an-opponent")
def _choose_an_opponent(stream: Stream) -> Effect | None:
    """"Choose an opponent (at random)." as an instruction on its own: "that
    player" after it. Not "As this enters, choose an opponent", which the
    permanent remembers."""
    if stream.accept_phrase("choose a player with the most life or tied for most life"):
        # The Black Gate; yourself too, if it is you.
        return Effect(EffectKind.CHOOSE_PLAYER, players=PlayerFilter(PlayerScope.EACH_PLAYER), keywords=(MOST_LIFE,), text="choose a player with the most life")
    if not stream.accept_phrase("choose an opponent"):
        return None
    if stream.accept_phrase("with the most life among your opponents"):
        return Effect(EffectKind.CHOOSE_PLAYER, players=PlayerFilter(PlayerScope.EACH_OPPONENT), keywords=(MOST_LIFE,), text="choose an opponent with the most life")
    chance = stream.accept_phrase("at random")
    if not (stream.at(".", ",") or stream.done) or "as" in (stream.tokens[0].lower, stream.peek(1).lower):
        return None
    return Effect(
        EffectKind.CHOOSE_PLAYER, players=PlayerFilter(PlayerScope.EACH_OPPONENT), keywords=("at random",) if chance else (), text="choose an opponent"
    )


#: On CHOOSE_PLAYER: among those with the most life of the players named.
MOST_LIFE = "most life"
#: On an instruction every player carries out: the ability's controller first.
STARTING_WITH_YOU = "starting with you"
_ONE_AFTER_ANOTHER = frozenset({EffectKind.OPTIONAL, EffectKind.PAY_COST, EffectKind.PUT_ONTO_BATTLEFIELD})


@clause("starting-with-you")
def _starting_with_you(stream: Stream) -> Effect | None:
    """"Starting with you, each player may pay any amount of mana." (Minds
    Aglow): in turn order from you, not from the active player (CR 101.4)."""
    if not stream.accept_phrase("starting with you"):
        return None
    stream.accept(",")
    if not stream.at_phrase("each player"):
        return None
    inner = parse_effect(stream)
    if inner is None or inner.kind not in _ONE_AFTER_ANOTHER or inner.players is None or inner.players.scope is not PlayerScope.EACH_PLAYER:
        return None
    return replace(inner, keywords=(*inner.keywords, STARTING_WITH_YOU))


@clause("return-said-first")
def _return_said_first(stream: Stream) -> Effect | None:
    """"Return to the battlefield tapped *all creature cards in your
    graveyard that ...*", "Put onto the battlefield under your control all
    ...": the place said before the cards. Read in the usual order."""
    verb = "return" if stream.accept("return") else "put" if stream.accept("put") else ""
    where = ("to" if verb == "return" else "onto", "the", "battlefield")
    if not verb or not stream.accept_phrase(" ".join(where)):
        return None
    how = []
    for words in ("tapped", "under your control", "under their owners' control", "tapped"):
        if stream.accept_phrase(words):
            how.append(words)
    start = stream.mark()
    if not stream.at("all", "target", "up"):
        return None
    end = next((i for i in range(start, len(stream.tokens)) if stream.tokens[i].text == "."), len(stream.tokens))
    words = " ".join(t.text for t in stream.tokens[start:end])
    inner = Stream.of(f"{verb} {words} {' '.join(where)} {' '.join(how)}".strip())
    found = parse_effects(inner)  # the whole sentence, for the "tapped" it may end with
    if found is None or not inner.done or len(found) != 1:
        return None
    stream.reset(end)
    return found[0]


#: "Choose a creature you control", as the spell or ability resolves (CR 608.2d).
CHOOSES_ONE = "chooses one"


@clause("choose-one-of-yours")
def _choose_one_of_yours(stream: Stream) -> Effect | None:
    """"(you may) *choose a token you control*. If you do, each other token
    you control becomes a copy of that token" (Brudiclad): chosen as the
    ability resolves, not targeted, and nothing is done to it yet."""
    if not stream.accept("choose") or not stream.at("a", "an", "another"):
        return None
    spec = parse_object_filter(stream)
    if (
        spec is None or spec.source_only or spec.remembered or spec.includes_players or spec.up_to
        or spec.count is None
        or not (
            # "Choose a creature at random": nobody chooses, so whose it is says nothing of who does.
            spec.at_random
            or (spec.controller is ControllerRelation.YOU and spec.zones == frozenset({Zone.BATTLEFIELD}))
            # "For each player, choose a creature card in that player's graveyard" (Breach the Multiverse)
            or (spec.owner in (ControllerRelation.YOU, ControllerRelation.SPECIFIC) and spec.zones == frozenset({Zone.GRAVEYARD}))
        )
        or not (stream.done or stream.at(".") or (spec.at_random and stream.at(",", "and", "then")))
    ):
        return None
    return Effect(EffectKind.NOTHING, targets=spec, keywords=(CHOOSES_ONE,), text="choose one of yours")


@clause("choose-target")
def _choose_target(stream: Stream) -> Effect | None:
    """"Choose target creature. You lose 2 life. Until end of turn, that
    creature gains ..." (Malakir Rebirth): the target is chosen as the spell
    is cast or the ability put on the stack (CR 601.2c, 115.1), and nothing
    is done to it yet; what follows calls it "it", "that creature" or "the
    chosen creature"."""
    if not stream.accept("choose", "chooses"):
        return None
    if not (
        stream.at("target", "another", "up")
        or (stream.at("two", "three", "four", "x") and stream.peek(1).lower == "target")
        or stream.at_phrase("any number of target")
    ):
        return None
    look = stream.mark()
    who, _ = parse_player_filter(stream)
    if who is not None and who.scope in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT):
        return Effect(EffectKind.NOTHING, players=who, is_targeted=True, text="choose target")
    stream.reset(look)
    targets, targeted = parse_target(stream)
    if targets is None or not targeted:
        return None
    stream.chosen = targets
    return Effect(EffectKind.NOTHING, targets=targets, is_targeted=True, text="choose target")


@clause("modal-inline")
def _modal_inline(stream: Stream) -> Effect | None:
    """A "choose one -" that sits inside a sentence rather than starting one.

    The bullets have already been folded into the line by the splitter when
    they are on their own paragraphs; this handles the inline form, where the
    modes are separated by bullets on the same line.
    """
    if not stream.accept("choose"):
        return None
    if not (
        stream.accept("one")
        or stream.accept("two")
        or stream.accept_phrase("one or both")
        or stream.accept_phrase("up to one")
        or stream.accept_phrase("up to two")
    ):
        return None
    stream.skip_punct("-", "--")
    if stream.done:
        return None

    inner = parse_effects(stream)
    if inner is None:
        return None
    return Effect(
        EffectKind.CHOOSE_MODE, children=tuple(inner), text="choose one"
    )


# ---------------------------------------------------------------------------
# Unless, delayed triggers, copies, energy
# ---------------------------------------------------------------------------


@clause("delayed-trigger")
def _delayed_trigger(stream: Stream) -> Effect | None:
    """"At the beginning of the next end step, sacrifice it." (CR 603.7).

    A delayed trigger created by a resolution. It belongs to the effect that
    made it, not to any object, so it still fires when its source has left.
    """
    from ..rules.cr600_spells_and_abilities.abilities import TriggerCondition
    from ..rules.kernel.events import EventKind as Kind

    mark = stream.mark()
    if not stream.accept("at"):
        return None
    if not stream.accept_phrase("the beginning of"):
        stream.reset(mark)
        return None
    stream.accept("the", "your")
    stream.accept("next")

    if stream.accept_phrase("end step"):
        kind = Kind.END_STEP
    elif stream.accept("upkeep"):
        kind = Kind.UPKEEP
    else:
        stream.reset(mark)
        return None
    stream.skip_punct(",")

    inner = parse_effects(stream)
    if inner is None:
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.DELAYED_TRIGGER,
        trigger=TriggerCondition(
            event_kinds=frozenset({kind}), text="at the beginning of the next step"
        ),
        children=tuple(inner),
        text="delayed trigger",
    )


@clause("delayed-this-turn")
def _delayed_this_turn(stream: Stream) -> Effect | None:
    """"When that creature dies this turn, draw a card" (Rushed Rebirth,
    Together Forever), "Whenever that creature deals combat damage to a
    player this turn, ..." (Hunter's Insight): a delayed triggered ability
    about the creature named before it, until the turn ends (CR 603.7a-c).
    Read only as the last thing said: whether a sentence after it belongs to
    the delayed ability isn't written."""
    from dataclasses import fields

    from ..rules.cr600_spells_and_abilities.abilities import TriggerCondition
    from .triggers import _subject_event

    mark = stream.mark()
    word = "whenever" if stream.accept("whenever") else "when" if stream.accept("when") else None
    if word is None or not (stream.accept_phrase("that creature") or stream.accept("it")):
        stream.reset(mark)
        return None
    trigger = _subject_event(stream, ObjectFilter(remembered=True))
    if trigger is None or not stream.accept_phrase("this turn") or not stream.accept(","):
        stream.reset(mark)
        return None
    plain = TriggerCondition(event_kinds=trigger.event_kinds)
    asked = {"event_kinds", "subject", "source", "to_player", "players", "uses_last_known_information", "text"}
    said = {f.name for f in fields(trigger) if getattr(trigger, f.name) != getattr(plain, f.name)}
    rest = stream.tokens[stream.pos :]
    if said - asked or any(t.text == "." for t in rest[:-1]):
        stream.reset(mark)
        return None
    inner = parse_effects(stream)
    if not inner:
        stream.reset(mark)
        return None
    return Effect(
        EffectKind.DELAYED_TRIGGER,
        trigger=trigger,
        children=tuple(inner),
        repeats=word == "whenever",
        duration=Duration.END_OF_TURN,
        text="delayed trigger this turn",
    )


@clause("copy-permanent")
def _copy_permanent(stream: Stream) -> Effect | None:
    """"Create a token that's a copy of target creature." (CR 707.2).

    A copy takes only the copiable values - layer 1 - so counters, damage and
    auras on the original are not copied. The engine's copy machinery already
    knows that; the parser only has to point it at the right object.
    """
    mark = stream.mark()
    who, who_targeted = parse_player_filter(stream)
    if not stream.accept("create", "creates"):
        stream.reset(mark)
        return None
    count = parse_value(stream)
    # "a tapped token", "a tapped and attacking token that's a copy of ..."
    tapped = bool(stream.accept("tapped"))
    attacking = bool(stream.accept_phrase("and attacking")) if tapped else False
    if not stream.accept("token", "tokens"):
        stream.reset(mark)
        return None
    if not (stream.accept_phrase("that's a copy of") or stream.accept_phrase(
        "that are copies of"
    )):
        stream.reset(mark)
        return None
    targets, targeted = parse_target(stream)
    if targets is None:
        return None
    if any(stream.accept_phrase(words) for words in ("and that's tapped and attacking", "and that are tapped and attacking", "tapped and attacking")):
        tapped = attacking = True
    attacked, or_walker = None, False
    if attacking and (stream.accept_phrase("that player") or stream.accept_phrase("that opponent")):
        attacked = PlayerFilter(PlayerScope.REFERRED_PLAYER)
        or_walker = bool(stream.accept_phrase("or a planeswalker they control"))
    # ", except the token has flying and it isn't legendary" - the same tail
    # the becomes-a-copy clause reads. Two clauses for one construct, and
    # only one of them knew about it.
    exceptions = _copy_exceptions(stream)
    # A new token, built from the target's copiable values (CR 707.2) - not
    # COPY_PERMANENT, which makes the *source* become a copy. Read that way,
    # "create a token that's a copy of target permanent you control" turned
    # the resolving spell into the copy and made no token (auditor's F58,
    # Replication Technique).
    made = Effect(
        EffectKind.CREATE_TOKEN,
        targets=targets,
        is_targeted=targeted,
        players=PlayerFilter(PlayerScope.CHOSEN_PLAYER) if who_targeted else who or YOU,
        amount=count if count is not None else Value.of(1),
        token=TokenSpec(
            copy_of=targets,
            enters_tapped=tapped,
            enters_attacking=attacking,
            attacking_player=attacked,
            or_their_planeswalker=or_walker,
        ),
        copy_except=exceptions,
        text="create a token copy",
    )
    if not who_targeted:
        return made
    if who.scope not in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT):
        return None
    chosen = Effect(EffectKind.NOTHING, players=who, is_targeted=True, text="choose target")
    return Effect(EffectKind.SEQUENCE, children=(chosen, made), text="create a token copy")


#: On the marker "the token enters tapped and attacking": how the token of
#: the instruction before enters (CR 614.1c, 508.4).
_TOKEN_ENTERS = "the token enters"


@clause("the-token-enters")
def _the_token_enters(stream: Stream) -> Effect | None:
    """"Create a token that's a copy of ... . The token enters tapped and
    attacking [that player]." "Put a creature card from your hand onto the
    battlefield. It enters tapped and attacking." "Create Ragavan, a ...
    token. Ragavan enters tapped and attacking." """
    named = ""
    if not any(stream.accept_phrase(words) for words in ("the token enters", "the tokens enter", "it enters", "they enter")):
        at = next((n for n in range(1, 4) if stream.peek(n).lower == "enters"), 0)
        if not at or not stream.peek().text[:1].isupper():
            return None
        named = " ".join(stream.next().text for _ in range(at))
        stream.next()
    if not stream.accept("tapped"):
        return None
    how = _and_attacking(stream)
    if stream.at("and"):
        return None
    return Effect(
        EffectKind.NOTHING,
        keywords=(_TOKEN_ENTERS, "tapped", *how),
        token=TokenSpec(name=named),
        text="the token enters tapped",
    )


def _fold_token_enters(effects: list[Effect]) -> bool:
    """Say it of the token the instruction before makes, or of the card it
    puts onto the battlefield; False when that isn't one such instruction."""
    if len(effects) < 2:
        return False
    said = effects[-1]
    before = effects[-2]
    entering = before.children[0] if before.kind is EffectKind.OPTIONAL and len(before.children) == 1 else before
    how = said.keywords[1:]
    if entering.kind is EffectKind.CREATE_TOKEN and entering.token is not None:
        if said.token.name and entering.token.name != said.token.name:
            return False
        entering = replace(
            entering,
            token=replace(
                entering.token,
                enters_tapped=True,
                enters_attacking="attacking" in how,
                attacking_player=PlayerFilter(PlayerScope.REFERRED_PLAYER) if ATTACKING_THAT_PLAYER in how else None,
                or_their_planeswalker=OR_THEIR_PLANESWALKER in how,
            ),
        )
    elif entering.kind is EffectKind.PUT_ONTO_BATTLEFIELD and not said.token.name and "tapped" not in entering.keywords:
        entering = replace(entering, keywords=(*entering.keywords, *how))
    else:
        return False
    effects[-2:] = [replace(before, children=(entering,)) if before.kind is EffectKind.OPTIONAL else entering]
    return True


@clause("energy")
def _energy(stream: Stream) -> Effect | None:
    """"You get {E}{E}." - energy counters (CR 122.1, 107.14)."""
    players, _ = parse_player_filter(stream)
    if not stream.accept("get", "gets"):
        return None
    count = 0
    while stream.peek().kind is TokenKind.SYMBOL and stream.peek().text.upper() == "{E}":
        stream.next()
        count += 1
    if not count:
        return None
    return Effect(
        EffectKind.ADD_ENERGY,
        players=players or YOU,
        amount=Value.of(count),
        text=f"get {count} energy",
    )


#: The kinds of counter a player gets (CR 122.1) read here; poison and energy
#: have instructions of their own (``_poison``, ``_energy``). Rad counters
#: (CR 728.1) are ADD_PLAYER_COUNTERS of that kind.
_PLAYER_COUNTER_KINDS = {"experience": EffectKind.ADD_EXPERIENCE, "rad": EffectKind.ADD_PLAYER_COUNTERS}


@clause("player-counters")
def _player_counters(stream: Stream) -> Effect | None:
    """"You get an experience counter" (Meren, Mizzix; CR 122.1), "target
    player gets two rad counters" (Mirelurk Queen; CR 728.1); "you get
    six {E}", "you get that many {E}" (the trigger's amount), "you get an
    amount of {E} equal to the number of creatures you control" (CR 107.14).
    The sentence ends there: "an experience counter for each player who ..."
    is not read."""
    mark = stream.mark()
    players, targeted = parse_player_filter(stream)
    if players is None or not stream.accept("get", "gets"):
        stream.reset(mark)
        return None

    def ends() -> bool:
        return stream.done or stream.at(".") or (stream.at(",") and stream.peek(1).lower == "then")

    def energy_symbol() -> bool:
        token = stream.peek()
        if token is not None and token.kind is TokenKind.SYMBOL and token.text.upper() == "{E}":
            stream.next()
            return True
        return False

    if stream.accept_phrase("an amount of"):
        amount = parse_value(stream) if energy_symbol() and stream.accept_phrase("equal to") else None
        if amount is None or not ends():
            stream.reset(mark)
            return None
        return Effect(EffectKind.ADD_ENERGY, players=players, amount=amount, is_targeted=targeted, text="get energy")
    if stream.at("that", "X"):
        amount = parse_value(stream)
    else:
        number = stream.accept_number()
        amount = None if number is None else Value.of(number)
    if amount is None:
        stream.reset(mark)
        return None
    if energy_symbol():
        if not ends():
            stream.reset(mark)
            return None
        return Effect(EffectKind.ADD_ENERGY, players=players, amount=amount, is_targeted=targeted, text="get energy")
    word = next((w for w in _PLAYER_COUNTER_KINDS if stream.accept(w)), None)
    if word is None or not stream.accept("counter", "counters") or not ends():
        stream.reset(mark)
        return None
    kind = _PLAYER_COUNTER_KINDS[word]
    counter = word if kind is EffectKind.ADD_PLAYER_COUNTERS else ""
    return Effect(kind, players=players, amount=amount, counter_type=counter, is_targeted=targeted, text="get counters")


@clause("kicked")
def _kicked(stream: Stream) -> Effect | None:
    """"If this spell was kicked, ..." (CR 702.33).

    Whether the optional additional cost was paid is recorded on the spell, so
    the condition is about the object rather than the board.
    """
    from ..rules.kernel.query import Condition, ConditionKind

    mark = stream.mark()
    if not stream.accept("if"):
        return None
    if not stream.accept("this"):
        stream.reset(mark)
        return None
    stream.accept("spell", "creature", "permanent")
    if not stream.accept("was"):
        stream.reset(mark)
        return None
    participle = next((w for w in _PAID_PARTICIPLES if stream.accept(w)), None)
    if participle is None:
        stream.reset(mark)
        return None
    stream.skip_punct(",")

    inner = _asked_sentence(stream, mark) or parse_effects(stream)
    if inner is None:
        stream.reset(mark)
        return None
    # "Bargained" is linked to bargain's own cost (CR 607, 702.166b);
    # "kicked" is any optional additional cost, as before (CR 702.33b).
    keyword = _PAID_PARTICIPLES[participle]
    return Effect(
        EffectKind.CONDITIONAL,
        condition=Condition(
            kind=ConditionKind.WAS_KICKED,
            keyword=keyword,
            text=f"this spell was {participle}",
        ),
        children=tuple(inner),
        text=f"if this spell was {participle}",
    )


@clause("put-into-hand")
def _put_into_hand(stream: Stream) -> Effect | None:
    """"Put it into your hand." - the tail of a search or a reveal."""
    if not stream.accept("put", "puts"):
        return None
    targets, targeted = parse_target(stream)
    if targets is None:
        if not stream.accept("it", "them", "that"):
            return None
        stream.accept("card", "cards")
        targets, targeted = ObjectFilter(remembered=True), False
    if not stream.accept("into"):
        return None
    zone = parse_zone(stream)
    if zone is None:
        return None
    look = stream.mark()
    if stream.accept("from"):
        # "Put your commander into your hand from the command zone" (Command
        # Beacon): where it comes from, said after where it goes.
        source = parse_zone(stream)
        if source is None:
            stream.reset(look)
        else:
            targets = replace(targets, zones=frozenset({source}))
    return Effect(
        EffectKind.MOVE_ZONE,
        targets=targets,
        zone=zone,
        is_targeted=targeted,
        text="put into a zone",
    )


# ---------------------------------------------------------------------------
# Keyword actions (CR 701)
# ---------------------------------------------------------------------------


@clause("attraction-action")
def _attraction_action(stream: Stream) -> Effect | None:
    """"Open an Attraction", "open two Attractions", "roll to visit your
    Attractions" (CR 701.51, 701.52).

    Both are keyword actions the registry expands, but neither reads as one
    to the generic clause: "an" and "two" are counts, so the action's name
    is split by its own number, and "roll to visit" is four words ahead of
    the noun it acts on.
    """
    from ..rules.cr700_additional_rules.cr701_keyword_actions import build

    mark = stream.mark()
    stream.accept("you")
    if stream.accept("open", "opens"):
        count = stream.accept_number()
        if count is not None and stream.accept("Attraction", "Attractions"):
            return build(
                "Open an Attraction", amount=count, text="open an Attraction"
            )[0]
    elif stream.accept("roll", "rolls") and stream.accept_phrase("to visit"):
        if stream.accept("your", "their") and stream.accept("Attractions"):
            return build(
                "Roll to Visit Your Attractions", text="roll to visit your Attractions"
            )[0]
    stream.reset(mark)
    return None


@clause("fight")
def _fight(stream: Stream) -> Effect | None:
    """"[Creature] fights [another creature]" (CR 701.14a).

    The creature told to fight is held as the instruction's
    ``damage_source`` and the one it fights as its object. A fighter that
    is a target ("target creature you control fights target creature you
    don't control") is chosen by a ``DESIGNATE`` instruction first, so it
    is a target of its own (CR 115.1) and the fight names what was
    remembered of it. Read for the source ("this creature fights"), a
    pronoun ("it fights", "then that creature fights"), and the permanent
    an Aura or Equipment is attached to; any other fighter - "creatures you
    control fight", "each of those creatures fights" - stays unread.
    """
    mark = stream.mark()
    fighter, fighter_targeted = parse_target(stream)
    if fighter is None or not stream.accept("fights", "fight"):
        stream.reset(mark)
        return None
    designated = None
    if fighter_targeted:
        designated = _designate(fighter)
        if designated is None:
            stream.reset(mark)
            return None
        fighter = ObjectFilter(remembered=True)
    elif not (
        fighter.source_only
        or fighter.remembered
        or (
            fighter.has_attached is not None
            and fighter.has_attached.source_only
            and fighter.count is None
        )
    ):
        stream.reset(mark)
        return None
    opponent, targeted = parse_target(stream)
    if (
        opponent is None
        or opponent.includes_players
        or (opponent.count is not None and not (opponent.up_to and _is_one(opponent.count)))
        or (opponent.other_than_source and not targeted)
        or (designated is not None and opponent.remembered)
    ):
        # One creature to fight; "each other creature" or two of them would
        # be several fights, and an untargeted "other" after the fighter
        # means other than the fighter, which a filter cannot say. After a
        # designated fighter, "that creature" would name the fighter.
        stream.reset(mark)
        return None
    fight = Effect(
        EffectKind.FIGHT,
        targets=opponent,
        is_targeted=targeted,
        damage_source=fighter,
        text="fight",
    )
    if designated is None:
        return fight
    return Effect(EffectKind.SEQUENCE, children=(designated, fight), text="fight")


#: The keyword actions whose count may be X (``_keyword_action``), and
#: the count they're built with so the one amount carrying it can be found.
_X_ACTIONS = frozenset({"monstrosity", "earthbend", "connive", "endure", "discover"})
_X_MARKER = 7919


def _x_for_marker(effects, x: Value):
    """The built effects with the one top-level amount equal to the marker
    given ``x``, and the marker's digits in their texts written "X"; None
    when the marker shows up anywhere else, or not exactly once."""
    marker = Value.of(_X_MARKER)
    if sum(1 for e in effects if e.amount == marker) != 1:
        return None
    out = []
    for effect in effects:
        if effect.amount == marker:
            effect = replace(effect, amount=x, text=effect.text.replace(str(_X_MARKER), "X"))
        elif any(
            node.amount == marker or node.amount2 == marker or str(_X_MARKER) in node.text
            for node in effect.walk()
        ):
            return None
        out.append(effect)
    return tuple(out)


@clause("tied-you-choose")
def _tied_you_choose(stream: Stream) -> Effect | None:
    """"If two or more creatures are tied for least power, you choose one of
    them.": the choice "the creature with the least power" already leaves you
    (CR 608.2d)."""
    if not stream.accept_phrase("if two or more"):
        return None
    if parse_object_filter(stream) is None or not stream.accept_phrase("are tied for"):
        return None
    stream.accept("the")
    if not stream.accept("greatest", "least", "highest", "lowest"):
        return None
    if not (stream.accept("power", "toughness") or stream.accept_phrase("mana value")):
        return None
    if not (stream.accept(",") and stream.accept_phrase("you choose one of them")):
        return None
    return Effect(EffectKind.NOTHING, text="you choose among the tied")


@clause("amass")
def _amass(stream: Stream) -> Effect | None:
    """"Amass Orcs 2", "amass Zombies X, where X is ...", "its controller
    amasses Goblins X" (CR 701.47a): one instruction with the subtype as its
    keyword, since its number is worked out before the token is made ("that
    spell's mana value", Saruman)."""
    from .nouns import singular

    players, targeted = parse_player_filter(stream)
    if not stream.accept("amass", "amasses"):
        return None
    kind = singular(stream.peek().text)
    if kind is None:
        return None
    stream.next()
    amount = parse_value(stream)
    if amount is None:
        return None
    return Effect(EffectKind.AMASS, players=players or YOU, is_targeted=targeted, amount=amount, keywords=(kind,), text="amass")


@clause("investigate")
def _investigate(stream: Stream) -> Effect | None:
    """"Its controller investigates", "investigate twice", "investigate X
    times, where X is ...", "that player investigates for each nontoken
    creature exiled this way": once is a Clue token (CR 701.16a), so that
    many times is that many of them."""
    from ..rules.cr700_additional_rules.cr701_keyword_actions import build
    from .nouns import parse_for_each

    players, targeted = parse_player_filter(stream)
    if not stream.accept("investigate", "investigates"):
        return None
    (clue,) = build("investigate", amount=0, filter=None, text="investigate")
    times = None
    if stream.accept("twice"):
        times = Value.of(2)
    elif stream.accept_phrase("that many times"):
        times = Value(kind=ValueKind.EVENT_AMOUNT)
    elif stream.at("for") or stream.at_phrase("once for"):
        stream.accept("once")
        times = parse_for_each(stream)
        if times is None:
            return None
    else:
        look = stream.mark()
        times = parse_value(stream)
        if times is not None and not stream.accept("times"):
            stream.reset(look)
            return None
    if players is None and times is None:
        return None  # the bare action is ``_keyword_action``'s
    return replace(clue, players=players or YOU, is_targeted=targeted, amount=times or Value.of(1))


@clause("clash")
def _clash(stream: Stream) -> Effect | None:
    """"Clash with an opponent", "clash with defending player" (CR 701.30b):
    the opponent is one you choose, not a target, unless it says so."""
    from ..rules.kernel.query import PlayerScope

    if not stream.accept_phrase("clash with"):
        return None
    if stream.accept_phrase("an opponent"):
        return Effect(EffectKind.CLASH, players=PlayerFilter(PlayerScope.EACH_OPPONENT), text="clash")
    players, targeted = parse_player_filter(stream)
    if players is None:
        return None
    return Effect(EffectKind.CLASH, players=players, is_targeted=targeted, text="clash")


@clause("time-travel-times")
def _time_travel_times(stream: Stream) -> Effect | None:
    """"Time travel three times" (CR 701.56a)."""
    if not stream.accept_phrase("time travel"):
        return None
    times = Value.of(2) if stream.accept("twice") else parse_value(stream)
    if times is None or not (times == Value.of(2) or stream.accept("times")):
        return None
    return Effect(
        EffectKind.REPEAT, amount=times, text="time travel that many times",
        children=(Effect(EffectKind.TIME_TRAVEL, players=YOU, text="time travel"),),
    )


@clause("goaded-or-suspected-no-longer")
def _designation(stream: Stream) -> Effect | None:
    """"The token is goaded for the rest of the game", "it's no longer
    suspected", and in a static ability "creatures your opponents control
    with power less than Baeloth's power are goaded" (CR 701.15b, 701.60a)."""
    from .permissions import in_static_text

    if stream.accept("it's", "they're"):
        spec, targeted = ObjectFilter(remembered=True), False
    elif any(stream.at_phrase(f"{tokens} {be}") for tokens, be in (("the token", "is"), ("the tokens", "are"))):
        stream.accept_phrase("the")
        stream.accept("token", "tokens")
        stream.accept("is", "are")
        spec, targeted = ObjectFilter(remembered=True), False
    else:
        spec, targeted = parse_target(stream)
        if spec is None or targeted or not stream.accept("is", "are"):
            return None
    if stream.accept_phrase("no longer"):
        what = next((w for w in ("suspected", "goaded") if stream.accept(w)), None)
        if what is None:
            return None
        return Effect(EffectKind.END_DESIGNATION, targets=spec, keywords=(what,), text=f"no longer {what}")
    if not stream.accept("goaded"):
        return None
    if stream.accept_phrase("for the rest of the game"):
        return Effect(EffectKind.GOAD, targets=spec, keywords=("for the rest of the game",), text="goad for the rest of the game")
    if in_static_text() and (stream.done or stream.at(".")):
        return Effect(EffectKind.GOAD, targets=spec, text="are goaded")
    return None


#: Keyword actions that are always done to something named (CR 701).
_DONE_TO_SOMETHING = frozenset({"tap", "untap", "destroy", "exile", "goad", "regenerate", "attach", "counter", "transform"})


@clause("keyword-action")
def _keyword_action(stream: Stream) -> Effect | None:
    """A bare keyword action: "proliferate", "investigate", "populate".

    CR 701 defines these as verbs that expand into effects, and the engine
    already owns that expansion in ``keyword_actions``. The parser's whole job
    is to notice the verb and hand over the parameter.

    Registered late so the hand-written clauses above win where they exist -
    "draw a card" is not a keyword action and "scry 2" has a clause that also
    reads its count. What reaches here is everything else, which until now was
    nothing: fifty-nine working keyword actions were unreachable from oracle
    text because nothing ever called the registry. A card that said
    "proliferate" failed to parse, and every card in the pool whose only
    effect was a keyword action was inert.
    """
    from ..rules.cr700_additional_rules.cr701_keyword_actions import BUILDERS, build

    mark = stream.mark()
    # "it connives", "that creature explores" - the subject comes first, and
    # the engine resolves the pronoun from what the resolution remembers.
    subject, subject_targeted = parse_target(stream)
    # Longest match first: "venture into the dungeon" and "collect evidence"
    # are single actions whose first word is not one. Each candidate length
    # records where it ends, so backing off restores the cursor exactly -
    # the old arithmetic reset relative to the *subject's* start and landed
    # in the wrong place whenever there was a subject.
    words: list[str] = []
    ends: list[int] = []
    for _ in range(4):
        token = stream.peek()
        if token.kind is not TokenKind.WORD:
            break
        words.append(token.text)
        stream.next()
        ends.append(stream.mark())

    matched: str | None = None
    while words:
        matched = _known_action(" ".join(words), BUILDERS)
        if matched is not None:
            stream.reset(ends[len(words) - 1])
            break
        words.pop()

    if matched is not None and words[0].lower().endswith("ed") and not matched.lower().startswith(words[0].lower()):
        # "Whenever a permanent you control enters *transformed*, ...": what
        # was done to something, not an instruction to do it.
        matched = None
    if matched is None or matched == "fight":
        # Fights are read by ``_fight``, which keeps the creature told to
        # fight; read here, the subject was dropped and the fight had one
        # creature in it.
        stream.reset(mark)
        return None

    if matched.lower() == "proliferate":
        # "Proliferate twice", "proliferate X times, where X is ...": the one after the other.
        times = Value.of(2) if stream.accept("twice") else parse_value(stream)
        if times is not None and times != Value.of(2) and not stream.accept("times"):
            stream.reset(mark)
            return None
        if times is not None and subject is None:
            return Effect(EffectKind.PROLIFERATE, amount=times, text="proliferate so many times")
    amount = parse_value(stream)
    paid_x = None
    if (
        amount is not None
        and amount.kind is ValueKind.X
        and matched.lower() in _X_ACTIONS
        and stream.peek().kind is TokenKind.PUNCT
    ):
        # "{X}{X}{G}: Monstrosity X." (Polukranos), "earthbend X, where X is
        # ..." (Rockalanche): X paid for the ability (CR 107.3, 701.37a) or
        # defined after it (CR 107.3b, bound by ``_bind_x``). Built with a
        # marker count, then the one amount carrying it is given X.
        paid_x, amount = amount, None
    if amount is not None and not amount.is_constant:
        # The builders take a printed number. A computed one ("amass X",
        # "reveal the number of ...") would be dropped to nothing, which is
        # swallowing the quantity; left unread instead.
        stream.reset(mark)
        return None
    spec, targeted = parse_target(stream)
    if (
        spec is not None
        and spec.up_to
        and spec.count is None
        and matched.lower() not in _ANY_NUMBER_ACTIONS
    ):
        # "Discard any number of cards": the player's chosen count (CR
        # 107.1c) lives on the filter, and only the actions whose executor
        # picks from the filter can honour it. Discard counts by amount and
        # would discard one.
        stream.reset(mark)
        return None
    if (
        spec is not None and amount is not None and spec.count is None
        and matched.lower() in ("reveal", "manifest", "cloak")
        and not (targeted or spec.up_to or spec.remembered or spec.source_only)
    ):
        # "Reveal *a* creature card from among them", "manifest a card from
        # your hand": one, which its player chooses, and which "it" is after
        # that. The number was left out, so all of them were revealed.
        spec = replace(spec, count=amount)
    if spec is None and subject is not None:
        spec, targeted = subject, subject_targeted
    if spec is None and matched.lower() in _DONE_TO_SOMETHING and stream.at("or", "and"):
        # "*Tap* or untap target permanent": the object comes after the other
        # verb. Read alone, this one was done to nothing.
        stream.reset(mark)
        return None
    effects = build(
        matched,
        amount=_X_MARKER if paid_x is not None else (amount.constant if amount is not None and amount.is_constant else 0),
        filter=spec,
        text=" ".join(words),
    )
    if not effects:
        stream.reset(mark)
        return None
    if paid_x is not None:
        effects = _x_for_marker(effects, paid_x)
        if effects is None:
            stream.reset(mark)
            return None
    if any(node.is_unparsed for effect in effects for node in effect.walk()):
        # The registry knows the name but not the behaviour. Failing here is
        # the honest outcome: an ability that half-happens is worse than one
        # that visibly did not parse.
        stream.reset(mark)
        return None

    if matched.lower() == "cast":
        if stream.at("only"):
            # "Cast this spell only during an opponent's turn" (Delirium,
            # Seedtime) is a timing restriction (CR 601.3), not an
            # instruction to cast it. It read as the spell casting itself.
            stream.reset(mark)
            return None
        effects = _paid_unless_free(stream, effects)

    if len(effects) == 1:
        return effects[0] if not targeted else _retarget(effects[0], targeted)
    if targeted:
        # "Airbend target creature": the step about it is the one that targets (F206).
        at = next((i for i, e in enumerate(effects) if e.targets == spec), None)
        if at is None:
            stream.reset(mark)
            return None
        effects = [*effects[:at], _retarget(effects[at], targeted), *effects[at + 1 :]]
    return Effect(
        EffectKind.SEQUENCE, children=tuple(effects), text=" ".join(words)
    )


def _paid_unless_free(stream: Stream, effects: list[Effect]) -> list[Effect]:
    """"You may cast that card" pays for it (CR 601.2f); only "... without
    paying its mana cost" is free.

    The keyword-action table expands "cast" to the free-cast opcode, so
    Ragavan's "Until end of turn, you may cast that card" cast it for free
    (readings_queue.md). Without the phrase it is a paid cast: the
    play-from-zone opcode, with lands excluded, since a land can't be cast.
    """
    if stream.at("without"):
        # Left in the stream, as before: the clauses that read the free cast
        # whole ("a spell with mana value 3 or less ... without paying its
        # mana cost") keep the count this route would lose.
        return effects
    out = []
    for effect in effects:
        if effect.kind is EffectKind.CAST_WITHOUT_PAYING:
            targets = effect.targets or ObjectFilter()
            effect = replace(
                effect,
                kind=EffectKind.PLAY_FROM_ZONE,
                targets=replace(targets, types_none=targets.types_none | CardType.LAND),
            )
        out.append(effect)
    return out


#: Keyword actions whose executor acts on the objects its filter picks, and so
#: can carry "any number of" as the player's choice (``resolve._objects``).
_ANY_NUMBER_ACTIONS = frozenset(
    {"destroy", "exile", "sacrifice", "tap", "untap", "reveal"}
)


def _known_action(phrase: str, builders) -> str | None:
    """The registry name for a verb as a card conjugates it.

    Oracle text writes keyword actions in whatever person the sentence needs:
    "proliferate", "it connives", "that player mills". The registry is keyed
    on the bare verb, so every third-person form missed - a card saying
    "connives" parsed as nothing at all.
    """
    lowered = phrase.lower()
    if lowered in builders:
        return lowered
    for stripped in _deconjugate(lowered):
        if stripped in builders:
            return stripped
    return None


def _deconjugate(phrase: str) -> list[str]:
    """Candidate base forms of a conjugated verb, commonest first."""
    head, _, tail = phrase.partition(" ")
    forms = []
    if head.endswith("ies"):
        forms.append(head[:-3] + "y")
    if head.endswith("es"):
        forms.append(head[:-2])
        forms.append(head[:-1])
    if head.endswith("s"):
        forms.append(head[:-1])
    if head.endswith("ed"):
        forms.append(head[:-2])
    return [f"{form} {tail}".strip() for form in forms]


def _retarget(effect: Effect, targeted: bool) -> Effect:
    from dataclasses import replace

    return replace(effect, is_targeted=targeted)


@clause("amount-replacement")
def _amount_replacement(stream: Stream) -> Effect | None:
    """CR 614, the amount-changing family, read as one grammar.

    Every one of these is the same sentence::

        If <event> would <happen>, <the same event, resized> instead.

    "twice that many counters", "double that damage", "twice that much life",
    "that many plus one" - the substitute is not a *new* effect, it is the
    original event with a different number. Read as a new effect they would
    each produce a second batch rather than a bigger one: a card that still
    runs and does the wrong thing.

    So the event half chooses the ReplacementKind and says exactly which
    events it catches - whose damage, dealt to whom, which kind of counter,
    which tokens, whose life - and the substitute half supplies a multiplier
    and an addend. Every word of the substitute is either the number or a
    restatement of the event ("to that permanent or player", "of those
    tokens"); anything else declines. The first version of this clause
    skipped up to 24 words before "instead", and with them "plus 1", "minus
    1", "draw ... cards" and "that many 4/4 Angel tokens" - so Lich gained
    life instead of drawing and every "+1" damage and life card was a no-op.
    """
    mark = stream.mark()
    if not stream.accept("if"):
        return None

    event = _replaced_event(stream)
    if event is None:
        stream.reset(mark)
        return None
    # "If a source you control would deal damage to an opponent this turn"
    # (Goblin Goliath, Quest for Pure Flame): made by a resolving ability, it
    # lasts the turn (CR 611.2); with no duration it lasts as long as the
    # static ability that says it.
    duration = Duration.PERMANENT
    if stream.accept_phrase("this turn"):
        duration = Duration.END_OF_TURN
    elif event.family == "damage" and stream.at("while"):
        # "... to a permanent or player while there are four or more card
        # types among cards in your graveyard" (The Rollercrusher Ride): the
        # replacement applies only while that is true (CR 614.1a), asked as
        # the damage would be dealt.
        stream.accept("while")
        comma = next((i for i in range(stream.mark(), len(stream.tokens)) if stream.tokens[i].text in (",", ".")), None)
        if comma is None or event.condition is None or not event.condition.is_always:
            stream.reset(mark)
            return None
        inner = Stream(stream.tokens[stream.mark() : comma])
        condition = parse_condition_text(inner)
        if condition is None or not inner.done:
            stream.reset(mark)
            return None
        event.condition = condition
        stream.reset(comma)
    if not stream.accept(","):
        stream.reset(mark)
        return None

    resized = _resized_event(stream, event)
    if resized is None or not stream.accept("instead"):
        stream.reset(mark)
        return None
    kind, multiplier, extra = resized
    if isinstance(extra, Value) and duration is Duration.PERMANENT:
        # "plus X" is the X paid for the ability that makes the replacement,
        # worked out as it resolves (CR 107.3, 608.2h); a static ability has
        # no X.
        stream.reset(mark)
        return None

    return Effect(
        EffectKind.REPLACEMENT,
        targets=event.subject,
        players=event.players,
        counter_type=event.counter,
        amount=extra if isinstance(extra, Value) else Value.of(extra),
        multiplier=multiplier,
        replacement_kind=int(kind),
        damage_source=event.damage_source,
        actor=event.actor,
        keywords=event.keywords,
        condition=event.condition,
        duration=duration,
        text="replacement: change the amount",
    )


@clause("double-all-damage")
def _double_all_damage(stream: Stream) -> Effect | None:
    """"Double all damage this would deal" (Wolverine, Best There Is),
    "... equipped creature would deal" (Mjolnir), "... that creature sources
    you control would deal" (Absorbing Man and Titania): CR 614.1a, the
    damage that source would deal, to anything, is doubled - the same
    replacement as "it deals double that damage instead", with no recipient
    named."""
    from ..rules.cr600_spells_and_abilities.cr614_replacement import ReplacementKind

    mark = stream.mark()
    if not stream.accept_phrase("double all damage"):
        return None
    stream.accept("that")
    start = stream.mark()
    source = parse_object_filter(stream)
    if source is None or source.includes_players or not stream.accept_phrase("would deal") or not (stream.done or stream.at(".")):
        stream.reset(mark)
        return None
    named = {w.lower() for w in _words_since(stream, start)}
    source = replace(source, count=None, up_to=False)
    if named & {"source", "sources"}:
        # CR 609.7: a source is an object wherever it is (_damage_event).
        source = replace(source, zones=frozenset())
    return Effect(
        EffectKind.REPLACEMENT,
        amount=Value.of(0),
        multiplier=2,
        replacement_kind=int(ReplacementKind.MODIFY_DAMAGE),
        damage_source=source,
        duration=Duration.PERMANENT,
        text="replacement: change the amount",
    )


class _ReplacedEvent:
    """What the "if ... would ..." half of an amount replacement catches."""

    __slots__ = (
        "kind", "family", "subject", "players", "counter", "actor",
        "damage_source", "keywords", "condition", "recipient_words",
    )

    def __init__(self, kind, family, **fields) -> None:
        from ..rules.kernel.query import ALWAYS

        self.kind = kind
        self.family = family
        self.subject = fields.get("subject")
        self.players = fields.get("players")
        self.counter = fields.get("counter", "")
        self.actor = fields.get("actor")
        self.damage_source = fields.get("damage_source")
        self.keywords = fields.get("keywords", ())
        self.condition = fields.get("condition", ALWAYS)
        self.recipient_words = fields.get("recipient_words", ())


def _replaced_event(stream: Stream):
    """Which event a replacement catches, or ``None``.

    Four families, each with its own reader because each names different
    participants: counters (a kind and a recipient), tokens (a kind of token
    and whose control), damage (a source and a recipient) and life (a player).
    Draws are not here: the engine does not replace draws event by event.
    """
    for reader in (_counter_event, _token_event, _damage_event, _life_event):
        mark = stream.mark()
        event = reader(stream)
        if event is not None:
            return event
        stream.reset(mark)
    return None


def _counter_event(stream: Stream):
    """"one or more +1/+1 counters would be put on a creature you control",
    "an effect / you / an opponent would put one or more counters on ..."."""
    from ..rules.cr600_spells_and_abilities.cr614_replacement import ReplacementKind

    actor = None
    keywords: tuple[str, ...] = ()
    if stream.accept_phrase("one or more"):
        counter = _any_counter(stream)
        if counter is None:
            return None
        if not (
            stream.accept_phrase("would be put on")
            or stream.accept_phrase("would be placed on")
        ):
            return None
    else:
        if stream.accept_phrase("an effect"):
            # CR 118: counters put as a *cost* are not put by an effect, and
            # neither are the turn-based lore counters of CR 714.3b.
            keywords = ("an effect",)
        elif stream.accept("you"):
            actor = YOU
        elif stream.accept_phrase("an opponent"):
            actor = PlayerFilter(PlayerScope.OPPONENT)
        else:
            return None
        if not stream.accept_phrase("would put one or more"):
            return None
        counter = _any_counter(stream)
        if counter is None or not stream.accept("on"):
            return None

    start = stream.mark()
    spec = parse_object_filter(stream)
    if spec is None:
        return None
    if stream.at("or"):
        # "on a permanent or player", "or on yourself": the counters a player
        # gets (poison, energy, experience) do not pass through the
        # replacement layer, so a card that multiplies them cannot be
        # represented and is left unread rather than half-applied.
        return None
    return _ReplacedEvent(
        ReplacementKind.MODIFY_COUNTERS,
        "counters",
        subject=replace(spec, count=None, up_to=False),
        counter=counter,
        actor=actor,
        keywords=keywords,
        recipient_words=_words_since(stream, start),
    )


def _token_event(stream: Stream):
    """"one or more [creature] tokens would be created [under your control]",
    "an effect would create one or more tokens", "you would create ..."."""
    from ..rules.cr600_spells_and_abilities.cr614_replacement import ReplacementKind

    players = None
    passive = stream.accept_phrase("one or more")
    if not passive:
        # CR 111.1: tokens are only ever created by effects, so "an effect
        # would create" says nothing "would be created" does not.
        if stream.accept("you"):
            players = YOU
        elif not stream.accept_phrase("an effect"):
            return None
        if not stream.accept_phrase("would create one or more"):
            return None

    spec = parse_object_filter(stream)
    took_token = spec is not None and spec.is_token
    if not (stream.accept("token", "tokens") or took_token):
        return None
    wanted = _token_kind(spec)
    if wanted is False:
        return None

    if passive and not stream.accept_phrase("would be created"):
        return None
    if stream.accept_phrase("under your control"):
        players = YOU
    return _ReplacedEvent(
        ReplacementKind.MODIFY_TOKENS, "tokens", subject=wanted, players=players
    )


def _token_kind(spec):
    """The kind of token a token replacement names - ``None`` for any token,
    or ``False`` when the description says something a token definition that
    does not exist yet cannot answer ("tokens you control with flying")."""
    if spec is None:
        return None
    blank = ObjectFilter()
    kind = ObjectFilter(
        types_any=spec.types_any,
        types_all=spec.types_all,
        types_none=spec.types_none,
        subtypes_any=spec.subtypes_any,
        subtypes_all=spec.subtypes_all,
        subtypes_none=spec.subtypes_none,
        colors_any=spec.colors_any,
        colors_all=spec.colors_all,
        colors_none=spec.colors_none,
    )
    rest = replace(
        spec,
        types_any=blank.types_any,
        types_all=blank.types_all,
        types_none=blank.types_none,
        subtypes_any=(),
        subtypes_all=(),
        subtypes_none=(),
        colors_any=blank.colors_any,
        colors_all=blank.colors_all,
        colors_none=blank.colors_none,
        is_token=None,
        count=None,
        up_to=False,
        zones=blank.zones,
    )
    if rest != blank:
        return False
    return None if kind == blank else kind


def _damage_event(stream: Stream):
    """"a source you control would deal [combat|noncombat] damage [to ...]"."""
    from ..rules.cr600_spells_and_abilities.cr614_replacement import ReplacementKind

    start = stream.mark()
    source = parse_object_filter(stream)
    if source is None:
        return None
    named = {w.lower() for w in _words_since(stream, start)}
    if not stream.accept_phrase("would deal"):
        return None
    keywords: tuple[str, ...] = ()
    if stream.accept("combat"):
        keywords = ("combat",)
    elif stream.accept("noncombat"):
        keywords = ("noncombat",)
    if not stream.accept("damage"):
        return None

    source = replace(source, count=None, up_to=False)
    if named & {"source", "sources"}:
        # CR 609.7: a source of damage is an object wherever it is - a spell
        # on the stack as much as a permanent - so the noun "source" carries
        # no zone. Left at the battlefield, "a source you control" never
        # caught a Lightning Bolt.
        source = replace(source, zones=frozenset())
    if source == ObjectFilter(zones=frozenset()):
        source = None  # "a source": any damage at all.

    subject = players = None
    words: tuple[str, ...] = ()
    if stream.accept("to"):
        recipient = _damage_recipient(stream)
        if recipient is None:
            return None
        subject, players, words = recipient
    return _ReplacedEvent(
        ReplacementKind.MODIFY_DAMAGE,
        "damage",
        subject=subject,
        players=players,
        damage_source=source,
        keywords=keywords,
        recipient_words=words,
    )


#: The players a damage or prevention recipient can name, as the words say
#: them. "an opponent" is any one of them: the replacement asks whether the
#: player being dealt damage is an opponent.
_RECIPIENT_PLAYERS = (
    ("enchanted player", PlayerScope.ENCHANTED_PLAYER),
    ("the chosen player", PlayerScope.PLAYER_CHOSEN_ON_ENTERING),
    ("you", PlayerScope.YOU),
    ("an opponent", PlayerScope.OPPONENT),
    ("a player", PlayerScope.EACH_PLAYER),
    ("player", PlayerScope.EACH_PLAYER),
)


#: "They" beside the player the same recipient names.
_RECIPIENTS_OWN = {
    PlayerScope.PLAYER_CHOSEN_ON_ENTERING: ControllerRelation.CHOSEN_PLAYER,
    PlayerScope.ENCHANTED_PLAYER: ControllerRelation.ENCHANTED_PLAYER,
    PlayerScope.YOU: ControllerRelation.YOU,
    PlayerScope.OPPONENT: ControllerRelation.OPPONENT,
}


def _damage_recipient(stream: Stream):
    """Who is dealt the damage: an object, a player, or "X or Y" of the two.

    Returns ``(object filter, player filter, the words read)``. More than one
    object description or more than one kind of player declines - the shield
    and the replacement hold one of each.
    """
    start = stream.mark()
    subject = players = None
    while True:
        for phrase, scope in _RECIPIENT_PLAYERS:
            if stream.accept_phrase(phrase):
                if players is not None:
                    return None
                players = PlayerFilter(scope)
                break
        else:
            spec = parse_object_filter(stream)
            if spec is None or subject is not None:
                return None
            if spec.includes_players:
                # "a permanent or player" - the noun reader folds the player
                # into the filter as it does for "any target".
                if players is not None:
                    return None
                players = PlayerFilter(PlayerScope.EACH_PLAYER)
                spec = replace(spec, includes_players=False)
            subject = replace(spec, count=None, up_to=False)
            whose = _RECIPIENTS_OWN.get(players.scope) if players is not None else None
            if whose is not None and subject.controller is ControllerRelation.SPECIFIC:
                # "to the chosen player or a permanent they control"
                subject = replace(subject, controller=whose)
        if stream.accept("or"):
            continue
        # "to a creature, battle, or opponent" (Disciples of the Inferno):
        # the noun reader takes "a creature, battle"; ", or opponent" is the
        # last of the list, "an" said once at its head.
        if subject is not None and players is None and stream.accept_phrase(", or opponent"):
            players = PlayerFilter(PlayerScope.OPPONENT)
        break
    return subject, players, _words_since(stream, start)


def _life_event(stream: Stream):
    """"you would gain life", "an opponent would lose life during your turn"."""
    from ..rules.cr600_spells_and_abilities.cr614_replacement import ReplacementKind
    from ..rules.kernel.query import Condition, ConditionKind

    players = None
    for phrase, scope in (
        ("you", PlayerScope.YOU),
        ("an opponent", PlayerScope.OPPONENT),
        ("a player", PlayerScope.EACH_PLAYER),
    ):
        if stream.accept_phrase(phrase):
            players = PlayerFilter(scope)
            break
    if players is None or not stream.accept("would"):
        return None
    if stream.accept("gain"):
        kind, family = ReplacementKind.MODIFY_LIFE_CHANGE, "gain"
    elif stream.accept("lose"):
        kind, family = ReplacementKind.MODIFY_LIFE_LOSS, "loss"
    else:
        return None
    if not stream.accept("life"):
        return None
    condition = None
    if stream.accept_phrase("during your turn"):
        condition = Condition(kind=ConditionKind.IS_YOUR_TURN, text="during your turn")
    event = _ReplacedEvent(kind, family, players=players)
    if condition is not None:
        event.condition = condition
    return event


def _words_since(stream: Stream, start: int) -> tuple[str, ...]:
    return tuple(token.lower for token in stream.tokens[start : stream.mark()])


#: What each family's substitute may say it does, and who may say it.
_RESIZE_VERBS = {
    "counters": ("put", "puts"),
    "tokens": ("create", "creates"),
    "damage": ("deal", "deals"),
    "gain": ("gain", "gains"),
    "loss": ("lose", "loses"),
}
_RESIZE_SUBJECTS = {
    "counters": ("it", "they", "you"),
    "tokens": ("it", "they", "you"),
    "damage": ("it", "that source"),
}

#: Pronouns that point back at the event's own recipient. Each is only a
#: restatement when the event named that kind of recipient.
_ANAPHORA = {
    "that permanent or player": ("object", "player"),
    "that player or permanent": ("object", "player"),
    "that player": ("player",),
    "that permanent": ("object",),
    "that creature": ("object",),
    "it": ("object",),
    "them": ("object",),
}


def _resized_event(stream: Stream, event):
    """The substitute half: the same event with a different number.

    Returns ``(kind, multiplier, addend)``, or ``None`` when the substitute is
    anything other than the event resized.
    """
    from ..rules.cr600_spells_and_abilities.cr614_replacement import ReplacementKind

    family = event.family
    kind = event.kind

    # Who does it: a pronoun for the actor or the source, or for a life event
    # the player it happens to.
    if family in ("gain", "loss"):
        scope = event.players.scope
        if scope is PlayerScope.YOU:
            if not stream.accept("you"):
                return None
        elif not (stream.accept("they") or stream.accept_phrase("that player")):
            return None
    else:
        for word in _RESIZE_SUBJECTS.get(family, ()):
            if stream.accept_phrase(word):
                break

    verb = stream.accept(*_RESIZE_VERBS[family])
    if family == "gain" and not verb and stream.accept("lose", "loses"):
        # CR 614.1a: "that player loses that much life instead" - the gain
        # becomes a loss of the same size (Tainted Remedy).
        if not (stream.accept_phrase("that much life")):
            return None
        return ReplacementKind.LIFE_GAIN_BECOMES_LOSS, 1, 0
    if family in ("gain", "loss", "damage") and not verb:
        return None

    multiplier = 1
    if stream.accept("twice", "double"):
        multiplier = 2
    elif stream.accept("triple"):
        multiplier = 3
    else:
        mark = stream.mark()
        count = stream.accept_number()
        if count is not None and stream.accept("times"):
            multiplier = count
        else:
            stream.reset(mark)
    if not stream.accept("that"):
        return None
    stream.accept("many", "much")

    extra = _plus_minus(stream)
    if not _resized_noun(stream, event):
        return None
    if extra is None:
        extra = _plus_minus(stream)
    if extra is None:
        extra = 0

    if not verb:
        passive = {"counters": ("are put", "are placed"), "tokens": ("are created",)}
        if not any(stream.accept_phrase(p) for p in passive.get(family, ())):
            return None
    if not _restated_recipient(stream, event):
        return None
    if multiplier == 1 and extra == 0:
        return None  # "that many" and nothing else changes nothing.
    if isinstance(extra, Value) and (family != "damage" or multiplier != 1):
        return None
    return kind, multiplier, extra


def _plus_minus(stream: Stream) -> int | Value | None:
    """"plus 2", "minus 1"; "plus X" is the X paid (Taii Wakeen), a Value.
    "plus an amount of damage equal to ..." (Fated Firepower) is none of
    these: "an" is not a number here."""
    mark = stream.mark()
    sign = 1 if stream.accept("plus") else -1 if stream.accept("minus") else 0
    if not sign:
        return None
    if sign == 1 and stream.accept("x"):
        return Value(kind=ValueKind.X)
    if stream.at("a", "an"):
        stream.reset(mark)
        return None
    number = stream.accept_number()
    if number is None:
        stream.reset(mark)
        return None
    return sign * number


def _resized_noun(stream: Stream, event) -> bool:
    """The thing counted, restated: "+1/+1 counters", "of those tokens"."""
    family = event.family
    if family == "counters":
        for phrase in (
            "of each of those kinds of counters",
            "of those kinds of counters",
            "of those counters",
        ):
            if stream.accept_phrase(phrase):
                return True
        mark = stream.mark()
        named = _counter_word(stream)
        if named is None:
            stream.reset(mark)
            return True  # "that many plus one are put on it"
        # A named kind has to be the kind the event caught.
        return bool(event.counter) and named == event.counter
    if family == "tokens":
        stream.accept_phrase("of those tokens")
        return True
    if family == "damage":
        stream.accept("damage")
        return True
    stream.accept("life")
    return True


def _restated_recipient(stream: Stream, event) -> bool:
    """"on that permanent", "to that permanent or player", "to you" - where
    the resized event lands, which must be where it was going anyway."""
    family = event.family
    if family == "counters":
        preposition = "on"
    elif family == "damage":
        preposition = "to"
    else:
        return True
    mark = stream.mark()
    if not stream.accept(preposition):
        return True
    has = set()
    if event.subject is not None:
        has.add("object")
    if event.players is not None:
        has.add("player")
    for phrase, needs in _ANAPHORA.items():
        if stream.accept_phrase(phrase):
            if set(needs) <= has:
                return True
            stream.reset(mark)
            return False
    words = event.recipient_words
    if words and stream.accept_phrase(" ".join(words)):
        return True
    stream.reset(mark)
    return False


def _any_counter(stream: Stream) -> str | None:
    """A counter kind, or the bare word "counters" with no kind named.

    "one or more +1/+1 counters" and "one or more counters" are both real
    templating - Hardened Scales names a kind, Doubling Season does not - and
    a reader that insisted on a kind missed every card in the second group.
    Empty string means "any kind", which is what the card means.
    """
    mark = stream.mark()
    named = _counter_word(stream)
    if named:
        return named
    stream.reset(mark)
    if stream.accept("counter", "counters"):
        return ""
    stream.reset(mark)
    return None


@clause("replacement")
def _replacement(stream: Stream) -> Effect | None:
    """CR 614.1: "If [event] would [happen], instead [effect]."

    The whole family, which the grammar had no shape for at all: damage
    prevention and doubling, counter doubling, "if it would die, exile it
    instead". They share one skeleton - an event, the word "instead", and what
    happens in its place.

    The event half is consumed rather than modelled. That is a real limit and
    worth stating: the engine's replacement layer decides *which* events an
    effect applies to, and a half-read event condition would apply it to the
    wrong ones. So this records that a replacement exists and what it
    substitutes, and the event stays the engine's business.
    """
    mark = stream.mark()
    if not stream.accept("if"):
        return None

    # The event clause runs to the comma; "instead" then sits on either side
    # of the substitute. Both orders are common and mean the same thing:
    #
    #   If you would draw a card, instead draw two cards.
    #   If a creature would die, exile it instead.
    #
    # Reading only the first order missed every card written the second way.
    comma = -1
    steps = 0
    while not stream.done and not stream.at("instead"):
        token = stream.peek()
        if token.text in (".", ";"):
            break
        if token.text == "," and comma < 0:
            comma = stream.mark() + 1
        stream.next()
        steps += 1
        if steps > 40:
            stream.reset(mark)
            return None

    if stream.accept("instead"):
        after = stream.mark()
        # "..., exile it instead. Shuffle this into its owner's library." (Red
        # Sun's Zenith): what follows the full stop is the next sentence.
        inner = None if stream.at(".") else parse_effects(stream)
        if inner is not None:
            return _replacement_effect(inner)
        # Nothing after "instead": the substitute was the clause before it.
        if comma < 0:
            stream.reset(mark)
            return None
        stream.reset(comma)
        inner = _effects_until(stream, after - 1)
        if inner is not None:
            stream.reset(after)
            return _replacement_effect(inner)

    stream.reset(mark)
    return None


def _replacement_effect(inner) -> Effect:
    """A replacement whose event half was consumed but not identified.

    Marked ``UNPARSED`` on purpose. The engine registers a replacement only
    when it carries a ``ReplacementKind`` (see ``replacement._static``, which
    skips a kind of zero), so this effect has never done anything - but as a
    ``REPLACEMENT`` node it counted as *understood*, and a card whose whole
    text is "if X would happen, do Y instead" was scored as fully read while
    being inert.

    That is the one outcome the coverage report exists to prevent: it looks
    like coverage. The behaviour is unchanged; what changes is that the card
    now says so, and lands in the work queue with the phrase that beat it.
    """
    return Effect(
        EffectKind.UNPARSED,
        children=tuple(inner),
        duration=Duration.PERMANENT,
        text="if ... would ..., ... instead",
    )


def _effects_until(stream: Stream, limit: int):
    """Parse effects, refusing to read past a point.

    Used for the suffix order, where the substitute sits between the comma and
    the word "instead" - so the parse has to stop exactly there rather than
    running on and swallowing the word it is anchored to.
    """
    effects = []
    while stream.mark() < limit:
        stream.skip_punct(",", ".", ";")
        stream.accept("then", "and")
        if stream.mark() >= limit:
            break
        effect = parse_effect(stream)
        if effect is None or stream.mark() > limit:
            return None
        effects.append(effect)
    return effects or None


#: On "until end of turn, you don't lose this mana as steps and phases end".
_KEPT_MANA = "kept mana"


@clause("mana-kept")
def _mana_kept(stream: Stream) -> Effect | None:
    """"(Add {R} for each ...) *Until end of turn, you don't lose this mana
    as steps and phases end.*" (CR 106.4, 500.5): said of the mana the
    instruction before it adds, whose ``duration`` it becomes."""
    for words, duration in (("until end of turn", Duration.END_OF_TURN), ("until end of combat", Duration.END_OF_COMBAT)):
        if stream.accept_phrase(words):
            break
    else:
        return None
    stream.skip_punct(",")
    if not (stream.accept("you", "they")) or not stream.accept_phrase("don't lose this mana as steps"):
        return None
    stream.accept_phrase("and phases")
    if not stream.accept("end"):
        return None
    return Effect(EffectKind.NOTHING, duration=duration, keywords=(_KEPT_MANA,), text="this mana is kept")


def _fold_mana_kept(effects: list[Effect]) -> bool:
    marker = effects[-1]
    if len(effects) < 2 or not any(n.kind is EffectKind.ADD_MANA for n in effects[-2].walk()):
        return False

    def mark(effect: Effect) -> Effect:
        if effect.kind is EffectKind.ADD_MANA:
            return replace(effect, duration=marker.duration)
        return replace(
            effect, children=tuple(mark(c) for c in effect.children), otherwise=tuple(mark(c) for c in effect.otherwise)
        )

    effects[-2:] = [mark(effects[-2])]
    return True


#: Sentences that say how the instruction before them is done, by their
#: marker's keyword: each is folded into that instruction.
_FOLDED = {
    _EXILE_AFTER: _fold_exile_after,
    _STILL: _fold_still,
    _COUNTERED_TO: _fold_countered,
    _KEPT_MANA: _fold_mana_kept,
    _TOKEN_ENTERS: _fold_token_enters,
    "not below one mana": _fold_cost_floor,
}

"""Prevention effects that say "prevent that damage" (CR 615), and the more
that they do besides (CR 615.5).

    If damage would be dealt to you, prevent that damage and mill twice that
    many cards.
    The next time a source of your choice would deal damage to you this turn,
    prevent that damage. You gain life equal to the damage prevented this way.
    Prevent all combat damage that would be dealt to you this turn. For each
    1 damage prevented this way, create a 2/1 ... Inkling creature token.

All are one PREVENT_DAMAGE effect; what it does besides is its ``children``,
carried out right after the damage is prevented. There "that much", "that
many" and "the damage prevented this way" are the amount, "that creature" is
what would have been dealt it, and "the source's controller" is the
controller of what would have dealt it.
"""

from __future__ import annotations

from dataclasses import replace

from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.enums import Duration, Zone
from ..rules.kernel.query import ObjectFilter, PlayerScope, Value, ValueKind
from .tokens import Stream

#: CR 615.8: the next instance of damage, all of it, and then no more.
NEXT_TIME = "next time"
#: CR 609.7a: the source is chosen as the effect is created.
OF_YOUR_CHOICE = "source of your choice"
#: "If *a source* would deal damage": each source's damage is an event of its
#: own, where "if damage would be dealt" is all of it at once.
EACH_SOURCE = "each source"
#: The more is done only when damage was prevented (CR 615.12).
ONLY_IF_PREVENTED = "prevented this way"

_ANY_AMOUNT = Value.of(-1)
_THAT_MUCH = Value(kind=ValueKind.EVENT_AMOUNT)


def damage_prevented(stream: Stream) -> Value | None:
    """"1 damage prevented this way", "the damage prevented this way"."""
    if not stream.damage_prevented:
        return None
    for said in ("1 damage prevented this way", "the damage prevented this way", "the amount of damage prevented this way"):
        if stream.accept_phrase(said):
            return _THAT_MUCH
    return None


def prevents_that(stream: Stream) -> Effect | None:
    """"If / The next time [damage would be dealt], prevent that damage ..."."""
    next_time = stream.accept_phrase("the next time")
    if not next_time and not stream.accept("if"):
        return None
    shield = _would_be_dealt(stream, next_time)
    if shield is None:
        return None
    stream.skip_punct(",")
    if not stream.accept_phrase("prevent that damage"):
        return None
    lasting = next_time or shield.duration is not Duration.PERMANENT
    return with_the_rest(stream, shield, standing=not lasting)


def with_the_rest(stream: Stream, shield: Effect, *, standing: bool) -> Effect | None:
    """``shield`` with what else it does. Everything after a static ability's
    is that; after a spell's, only what says so ("prevented this way")."""
    targeted = shield.damage_source if OF_TARGET in shield.keywords else None
    shield = replace(shield, keywords=tuple(k for k in shield.keywords if k != OF_TARGET))
    also, only_if = [], False
    if not stream.done and not stream.at("."):
        here = stream.mark()
        stream.skip_punct(",")
        stream.accept("and", "then")
        end = len(stream.tokens) if standing else _sentence_end(stream, stream.mark())
        read = _one_sentence(stream, stream.tokens[stream.mark() : end], shield)
        if read is None:
            stream.reset(here)
            return None
        if any(effect.kind is EffectKind.GRANT_ABILITY and effect.duration is Duration.PERMANENT for effect in read[0]):
            # "... and it has defender" (Woolly Razorback): true all along, not once damage is prevented.
            stream.reset(here)
            return shield if targeted is None else None
        also += read[0]
        stream.reset(end)
    while stream.at("."):
        start = stream.mark() + 1
        end = _sentence_end(stream, start)
        sentence = stream.tokens[start:end]
        said = " ".join(t.lower for t in sentence)
        if not sentence or not (standing or "prevented this way" in said):
            break
        read = _one_sentence(stream, sentence, shield)
        if read is None:
            return None
        also += read[0]
        only_if = only_if or read[1]
        stream.reset(end)
    if any(_targets(effect) for effect in also) and standing:
        return None  # CR 115.1: a static ability chooses no targets
    if also:
        keywords = (*shield.keywords, *((ONLY_IF_PREVENTED,) if only_if else ()))
        shield = replace(shield, children=tuple(also), keywords=keywords)
    if targeted is None:
        return shield
    chosen = Effect(EffectKind.NOTHING, targets=targeted, is_targeted=True, text="choose target")
    of_it = replace(shield, damage_source=ObjectFilter(remembered=True))
    return Effect(EffectKind.SEQUENCE, children=(chosen, of_it), text="prevent its damage")


#: Set while reading, never on what is returned: the source is a target.
OF_TARGET = "target source"


def _targets(effect: Effect) -> bool:
    return effect.kind is not EffectKind.REFLEXIVE_TRIGGER and (effect.is_targeted or any(_targets(c) for c in effect.children))


def _sentence_end(stream: Stream, start: int) -> int:
    quoted = False
    for i in range(start, len(stream.tokens)):
        text = stream.tokens[i].text
        if text == '"':
            quoted = not quoted
        elif text == "." and not quoted:
            return i
    return len(stream.tokens)


def its_damage(stream: Stream, amount: Value, marks: tuple[str, ...]) -> Effect | None:
    """After "prevent all [combat] damage": "target creature would deal this
    turn", "that black and/or red sources would deal to creatures you control
    this turn", "this creature would deal to snow creatures"."""
    from . import clauses

    stream.accept("that")
    start = stream.mark()
    end = _sentence_end(stream, start)
    would = next((i for i in range(start, end) if stream.tokens[i].lower == "would"), None)
    read = None if would is None else _the_source(stream, would)
    if read is None or not stream.accept_phrase("would deal"):
        return None
    source, more = read
    subject = players = None
    targeted = False
    if stream.accept("to"):
        found = _recipient(stream)
        if found is None:
            return None
        subject, players, targeted = found
    shield = Effect(
        EffectKind.PREVENT_DAMAGE, targets=subject, players=players, damage_source=source, amount=amount,
        duration=clauses._duration(stream), is_targeted=targeted, keywords=(*marks, *more), text="prevent damage",
    )
    return with_the_rest(stream, shield, standing=False)


def to_you_and_yours(stream: Stream):
    """"to you and/or permanents you control": ``(filter, players)``."""
    mark = stream.mark()
    if not stream.at("you"):
        return None
    found = _recipient(stream)
    if found is None or found[0] is None or found[1] is None:
        stream.reset(mark)
        return None
    return found[:2]


def by_a_source_of_choice(stream: Stream):
    """"by a source of your choice", "by a red source of your choice" (CR 609.7a)."""
    mark = stream.mark()
    if not stream.accept("by"):
        return None
    words = [t.lower for t in stream.tokens[stream.mark() : stream.mark() + 10]]
    for i in range(len(words) - 2):
        if words[i : i + 3] == ["of", "your", "choice"] and words[i - 1] in ("source", "creature"):
            read = _the_source(stream, stream.mark() + i + 3)
            if read is not None:
                return read
    return stream.reset(mark)


def _would_be_dealt(stream: Stream, next_time: bool) -> Effect | None:
    """The damage, up to the comma, as a shield that prevents all of it."""
    from . import clauses

    start = stream.mark()
    words = [t.lower for t in stream.tokens[start:]]
    comma = next((i for i, w in enumerate(words) if w in (",", ".")), len(words))
    words = words[:comma]
    if "would" not in words:
        return None
    at = words.index("would")
    keywords: list[str] = [NEXT_TIME] if next_time else []
    source = subject = players = None
    targeted = False

    def which() -> None:
        for narrower in ("combat", "noncombat"):
            if stream.accept(narrower):
                keywords.append(narrower)

    if words[at + 1 : at + 3] == ["be", "dealt"]:
        if words[at - 1] == "damage":
            which()
            if not stream.accept_phrase("damage would be dealt to"):
                return None
            found = _recipient(stream)
        else:
            found = _recipient(stream)
            if found is None or not stream.accept_phrase("would be dealt"):
                return None
            which()
            if not stream.accept("damage"):
                return None
        if found is None:
            return None
        subject, players, targeted = found
    elif words[at + 1 : at + 2] == ["deal"]:
        read = _the_source(stream, start + at)
        if read is None:
            return None
        source, marks = read
        keywords += marks
        if not stream.accept_phrase("would deal"):
            return None
        which()
        if not stream.accept("damage"):
            return None
        if stream.accept("to"):
            found = _recipient(stream)
            if found is None:
                return None
            subject, players, targeted = found
        if not next_time:
            keywords.append(EACH_SOURCE)
    else:
        return None
    condition = None
    if stream.accept("while"):
        condition = _while(stream, subject)
        if condition is None:
            return None
    duration = clauses._duration(stream)
    if next_time and duration is Duration.PERMANENT:
        return None
    if stream.mark() != start + comma:
        return None
    shield = Effect(
        EffectKind.PREVENT_DAMAGE, targets=subject, players=players, damage_source=source, amount=_ANY_AMOUNT,
        duration=duration, is_targeted=targeted, keywords=tuple(keywords), text="prevent damage",
    )
    return shield if condition is None else replace(shield, condition=condition)


def _while(stream: Stream, subject):
    """"while it has a +1/+1 counter on it": "it" is what would be dealt the damage."""
    from . import clauses

    condition = clauses.parse_condition_text(stream)
    if condition is None:
        return None
    about = condition.filter
    if about is not None and about.remembered:
        if subject is None or not subject.source_only:
            return None
        condition = replace(condition, filter=replace(about, remembered=False, source_only=True))
    return condition


def _the_source(stream: Stream, would: int):
    """Whose damage, up to "would": ``(filter, or None for any; keywords)``."""
    from .nouns import parse_object_filter, parse_target

    tokens = stream.tokens[stream.mark() : would]
    words = [t.lower for t in tokens]
    marks: list[str] = []
    if "target" in words:
        sub = Stream(tokens)
        spec, targeted = parse_target(sub)
        if spec is None or not targeted or not sub.done or spec.includes_players:
            return None
        stream.reset(would)
        return spec, [OF_TARGET]
    for i in range(len(words) - 2):
        if words[i : i + 3] == ["of", "your", "choice"]:
            del tokens[i : i + 3]
            marks.append(OF_YOUR_CHOICE)
            break
    # "black and/or red sources" are black sources and red ones.
    sub = Stream([t for i, t in enumerate(tokens) if not (t.lower == "and" and [w.lower for w in tokens[i + 1 : i + 2]] == ["or"])])
    spec = parse_object_filter(sub)
    if spec is None or not sub.done or spec.includes_players:
        return None
    spec = replace(spec, count=None, up_to=False)
    if {"source", "sources"} & set(words):
        # CR 609.7: an object wherever it is, a spell as much as a permanent.
        spec = replace(spec, zones=frozenset())
    stream.reset(would)
    return (None if spec == ObjectFilter(zones=frozenset()) else spec), marks


def _recipient(stream: Stream):
    """Who would be dealt it: ``(filter, players, targeted)``."""
    from . import clauses
    from .nouns import parse_target

    if stream.accept_phrase("any target"):
        return replace(clauses.ANY_TARGET), None, True
    if stream.at("target"):
        spec, targeted = parse_target(stream)
        return None if spec is None else (spec, None, targeted)
    start = stream.mark()
    words = [t.lower for t in stream.tokens[start : start + 12]]
    found = clauses._damage_recipient(stream)
    if found is None:
        return None
    subject, players, _ = found
    if subject is None and words[:1] == ["you"] and (stream.accept_phrase("and or") or stream.accept("and")):
        # "to you and/or creatures you control", "to you and permanents you control"
        rest = clauses._damage_recipient(stream)
        if rest is None or rest[1] is not None or rest[0] is None:
            return None
        subject = rest[0]
    return subject, players, False


def _one_sentence(stream: Stream, tokens, shield: Effect):
    """What else it does, as one sentence says: ``(effects, only if damage was prevented)``."""
    from . import clauses
    from .nouns import parse_object_filter

    said = " ".join(t.lower for t in tokens)
    sub = Stream(list(tokens))
    sub.damage_prevented = True
    only_if = "prevented this way" in said
    each = reflexive = False
    source = None
    if sub.accept_phrase("for each 1 damage prevented this way"):
        each = True
    elif sub.accept_phrase("if damage is prevented this way"):
        pass
    elif sub.accept_phrase("when damage is prevented this way"):
        reflexive = True
    elif sub.accept_phrase("if damage from") or sub.accept_phrase("whenever damage from"):
        reflexive = said.startswith("whenever")
        source = parse_object_filter(sub)
        if source is None or source.includes_players or not sub.accept_phrase("is prevented this way"):
            return None
        sub.accept_phrase("this turn")
        source = replace(source, count=None, up_to=False, zones=frozenset())
    else:
        each = None
    if each is not None and not sub.accept(","):
        return None
    effects = clauses.parse_effects(sub)
    if not effects or not sub.done:
        return None
    if each:
        if len(effects) != 1 or effects[0].children or effects[0].kind not in _COUNTED:
            return None
        amount = clauses._multiply(effects[0].amount, _THAT_MUCH)
        effects = [replace(effects[0], amount=amount)]
    if "source's controller" in said:
        effects = [_of_the_source(effect) for effect in effects]
    if source is not None and "that creature" in said:
        effects = [_the_source_itself(effect) for effect in effects]
    if "source's owner" in said or any(_unsaid(effect, said) for effect in effects):
        return None
    if reflexive:
        effects = [Effect(EffectKind.REFLEXIVE_TRIGGER, children=tuple(effects), text="when damage is prevented this way")]
    if source is not None:
        effects = [Effect(EffectKind.SEQUENCE, damage_source=source, children=tuple(effects), text="if the damage is from that source")]
    return list(effects), only_if


_COUNTED = frozenset({EffectKind.CREATE_TOKEN, EffectKind.ADD_COUNTERS, EffectKind.DRAW, EffectKind.GAIN_LIFE, EffectKind.LOSE_LIFE, EffectKind.MILL})

#: Players only a trigger, or an instruction before, could name.
_NOBODY_HERE = frozenset({PlayerScope.REFERRED_PLAYER, PlayerScope.TRIGGER_PLAYER, PlayerScope.THAT_PLAYER, PlayerScope.CONTROLLER_OF})


def _unsaid(effect: Effect, said: str) -> bool:
    """A player nothing here says: "that player"."""
    return any(node.players is not None and node.players.scope in _NOBODY_HERE for node in effect.walk())


def _of_the_source(effect: Effect) -> Effect:
    """"The source's controller" is the event's (``TRIGGER_SOURCE_CONTROLLER``)."""
    players = effect.players
    if players is not None and players.scope in (PlayerScope.CONTROLLER_OF, PlayerScope.REMEMBERED_CONTROLLER):
        players = replace(players, scope=PlayerScope.TRIGGER_SOURCE_CONTROLLER)
    return replace(effect, players=players, children=tuple(_of_the_source(c) for c in effect.children))


def _the_source_itself(effect: Effect) -> Effect:
    """"If damage from a creature source is prevented this way, ... to *that creature*"."""
    targets = effect.targets
    if targets is not None and targets.remembered:
        targets = ObjectFilter(trigger_source=True, zones=frozenset({Zone.BATTLEFIELD}))
    return replace(effect, targets=targets, children=tuple(_the_source_itself(c) for c in effect.children))

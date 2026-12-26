"""Triggers on activating an ability (CR 602.2, 603.2).

"Whenever you activate an ability of an artifact, if it isn't a mana ability"
(Kurkesh), "Whenever an ability of equipped creature is activated"
(Illusionist's Bracers), "Whenever you activate an exhaust ability". The event
is about the ability on the stack: what kind it is, what its source is and
what it targets are asked of it, and "that ability" after it is that object.
A mana ability is an ability like any other (CR 605.1) unless the card leaves
it out, so only the words "isn't a mana ability" do.
"""

from __future__ import annotations

from dataclasses import replace

from ..rules.cr600_spells_and_abilities.abilities import TriggerCondition
from ..rules.kernel.enums import Zone
from ..rules.kernel.events import EventKind
from ..rules.kernel.query import ControllerRelation, ObjectFilter, PlayerFilter, PlayerScope
from .nouns import parse_object_filter
from .tokens import Stream

_WHO = (
    ("you activate", PlayerScope.YOU),
    ("an opponent activates", PlayerScope.EACH_OPPONENT),
    ("a player activates", PlayerScope.EACH_PLAYER),
)
#: The keywords whose abilities a card speaks of by name.
_KEYWORDS = ("exhaust", "boast", "ninjutsu", "power-up", "outlast", "eternalize", "embalm", "equip", "cycling")
_NOT_MANA = "that isn't a mana ability"
_ABILITY = ObjectFilter(zones=frozenset({Zone.STACK}), is_ability=True)


def activated(stream: Stream) -> TriggerCondition | None:
    """The whole condition, up to the comma; an "if it isn't a mana ability"
    after it says what the ability is, not something to ask again later."""
    for words, scope in _WHO:
        if stream.accept_phrase(words):
            return activates(stream, PlayerFilter(scope))
    if not stream.accept_phrase("an ability of"):
        return None
    origin = _source_before(stream, "is activated", None)
    if origin is None:
        return None
    return _trigger(stream, replace(_ABILITY, from_source=origin), None)


def activates(stream: Stream, players: PlayerFilter) -> TriggerCondition | None:
    """What follows "you activate"."""
    ability = _which(stream)
    if ability is None:
        return None
    if stream.accept("of"):
        origin = _source_before(stream, "", players)
        if origin is None:
            return None
        ability = replace(ability, from_source=origin)
    ability = _that(stream, ability)
    return None if ability is None else _trigger(stream, ability, players)


def _trigger(stream: Stream, ability: ObjectFilter, players: PlayerFilter | None) -> TriggerCondition:
    look = stream.mark()
    if stream.accept(",") and stream.accept_phrase("if it isn't a mana ability") and stream.at(","):
        ability = replace(ability, mana_ability=False)
    else:
        stream.reset(look)
    return TriggerCondition(
        event_kinds=frozenset({EventKind.ABILITY_ACTIVATED}),
        subject=ability,
        players=players,
        text="whenever an ability is activated",
    )


def _which(stream: Stream) -> ObjectFilter | None:
    if stream.accept_phrase("this creature's") or stream.accept_phrase("this's"):
        keyword = next((k for k in _KEYWORDS if stream.accept(k)), None)
        if keyword is None or not stream.accept("ability"):
            return None
        return replace(_ABILITY, ability_keyword=keyword, from_source=ObjectFilter(source_only=True, zones=frozenset()))
    if not stream.accept("a", "an"):
        return None
    if stream.accept_phrase("loyalty ability"):
        return replace(_ABILITY, ability_kind="loyalty")
    if stream.accept_phrase("eternalize or embalm ability"):
        return replace(_ABILITY, any_of=tuple(replace(_ABILITY, ability_keyword=k) for k in ("eternalize", "embalm")))
    keyword = next((k for k in _KEYWORDS if stream.accept(k)), None)
    if not stream.accept("ability"):
        return None
    return _ABILITY if keyword is None else replace(_ABILITY, ability_keyword=keyword)


def _that(stream: Stream, ability: ObjectFilter) -> ObjectFilter | None:
    if stream.accept_phrase(_NOT_MANA):
        ability = replace(ability, mana_ability=False)
    if stream.accept_phrase("with {X} in its activation cost"):
        ability = replace(ability, mana_cost_has_x=True)
    if stream.accept_phrase(_NOT_MANA):
        ability = replace(ability, mana_ability=False)
    if stream.accept_phrase("that targets a creature or player"):
        # One of its targets is a creature, or a player (CR 115.1).
        from ..rules.kernel.enums import CardType

        return replace(
            ability,
            any_of=(
                replace(_ABILITY, targets_matching=ObjectFilter(types_all=CardType.CREATURE)),
                replace(_ABILITY, targets_player=PlayerFilter(PlayerScope.EACH_PLAYER)),
            ),
        )
    if stream.at_phrase("that targets"):
        from .triggers import _spell_that_targets

        read = _spell_that_targets(stream, ability)
        return None if read == ability else read
    return ability


def _source_before(stream: Stream, ending: str, players: PlayerFilter | None) -> ObjectFilter | None:
    """What the ability is of: a permanent, or a card where the card says."""
    start = stream.mark()
    words = [t.text for t in stream.tokens[start:]]
    lower = [w.lower() for w in words]
    if ending:
        last = ending.split()
        end = next((i for i in range(len(lower)) if lower[i : i + len(last)] == last), -1)
    else:
        end = _end_of_source(lower)
    if end <= 0:
        return None
    phrase = " ".join(words[:end])
    phrase = phrase.replace(" on the battlefield", "")
    anywhere = phrase.lower().startswith("a source")
    if anywhere:
        phrase = "a permanent" + phrase[len("a source") :]
    noun = Stream.of(f"{phrase} ,")
    origin = parse_object_filter(noun)
    if origin is None or not noun.at(",") or origin.includes_players or origin.remembered or origin.up_to:
        return None
    if origin.controller is ControllerRelation.SPECIFIC:
        # "an ability of an artifact they control" (Avalanche of Sector 7).
        if players is None or players.scope is not PlayerScope.EACH_OPPONENT:
            return None
        origin = replace(origin, controller=ControllerRelation.OPPONENT)
    if anywhere:
        origin = replace(origin, zones=frozenset(), types_any=type(origin.types_any)(0), types_all=type(origin.types_all)(0))
    stream.reset(start + end + (len(ending.split()) if ending else 0))
    return replace(origin, count=None)


def _end_of_source(words: list[str]) -> int:
    """Where the source's noun ends: at "that isn't", "that targets", "with
    {X} in its" or the comma that ends the condition - a comma inside a list
    ("an artifact, creature, or land") is the noun's own."""
    for i, word in enumerate(words):
        if word == "that" and words[i + 1 : i + 2] in (["isn't"], ["targets"]):
            return i
        if word == "without" or (word == "with" and words[i + 1 : i + 2] in (["{t}"], ["{x}"])):
            return i
        if word == "," and not _list_goes_on(words[i + 1 :]):
            return i
    return -1


def _list_goes_on(rest: list[str]) -> bool:
    if rest[:1] == ["or"]:
        return True
    after = rest[: rest.index(",")] if "," in rest else rest
    return len(after) <= 2 and rest[len(after) + 1 : len(after) + 2] == ["or"]


def cast_or_activate(stream: Stream, players: PlayerFilter) -> TriggerCondition | None:
    """"Whenever you cast *a spell from your graveyard or activate an ability
    of a card in your graveyard*" (Neerdiv): either event triggers it (CR
    603.2), each asked its own question. After it, ", if that spell's mana
    cost or that ability's activation cost contains {X}" (Unbound Flourishing)
    asks the same of both."""
    from .triggers import _cast_spell_on_stack, _spell_cast_from, _spell_that_targets, _spell_with_x

    start = stream.mark()
    lower = [t.lower for t in stream.tokens[start:]]
    at = next((i for i in range(len(lower) - 1) if lower[i] == "or" and lower[i + 1] in ("activate", "activates")), -1)
    if at < 1 or "," in lower[:at] or "." in lower[:at]:
        return None
    first = Stream.of(" ".join(t.text for t in stream.tokens[start : start + at]) + " ,")
    spell = parse_object_filter(first)
    if spell is not None:
        spell = _spell_cast_from(first, _spell_that_targets(first, spell), players)
        spell = _spell_with_x(first, spell)
    if spell is None or not first.at(",") or not _cast_spell_on_stack(spell):
        return None
    stream.reset(start + at + 2)
    ability = activates(stream, players)
    if ability is None or not stream.at(","):
        stream.reset(start)
        return None
    asked = ability.subject
    look = stream.mark()
    if (
        stream.accept(",")
        and stream.accept_phrase("if that spell's mana cost or that ability's activation cost contains {X}")
        and stream.at(",")
    ):
        spell, asked = replace(spell, mana_cost_has_x=True), replace(asked, mana_cost_has_x=True)
    else:
        stream.reset(look)
    cast = TriggerCondition(
        event_kinds=frozenset({EventKind.CAST_SPELL}), subject=spell, players=players, text="whenever a player casts a spell"
    )
    ability = replace(ability, subject=asked)
    return TriggerCondition(
        event_kinds=cast.event_kinds | ability.event_kinds,
        alternatives=(cast, ability),
        text=f"{cast.text} or {ability.text}",
    )

"""What a static ability forbids: "Players can't untap more than one land
during their untap steps", "Activated abilities of artifacts can't be
activated", "Counters can't be put on artifacts, creatures, enchantments, or
lands" (CR 101.2, 604.1, 614.17).

A "can't" is data: one ``Restriction`` per act forbidden, which the engine
asks about wherever that act would happen (``restrictions.ts``). This module
reads the sentence, whole or not at all: who or what it is about, what they
can't do, and when ("unless defending player is poisoned", "during combat").
``clauses._cant`` and ``_player_cant`` read the plainer ones and the ones a
spell says for a turn.
"""

from __future__ import annotations

import re
from dataclasses import replace

from ..rules.cr500_turn_structure.restrictions import Act, Restriction
from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.enums import CardType, Zone
from ..rules.kernel.query import (
    ALWAYS,
    Comparison,
    Condition,
    ConditionKind,
    ControllerRelation,
    NumericConstraint,
    ObjectFilter,
    PlayerFilter,
    PlayerScope,
    Value,
)
from .tokens import Stream

ANY_STACK = frozenset({Zone.STACK})
OPPONENTS = PlayerFilter(PlayerScope.EACH_OPPONENT)
_COUNT = {"one": 1, "two": 2, "three": 3}

#: The abilities of a permanent (CR 602.1, 605.1a, 606.1), which the engine asks about one by one.
_ACTIVATE = (Act.ACTIVATE_ABILITY, Act.ACTIVATE_MANA_ABILITY, Act.ACTIVATE_LOYALTY_ABILITY)


def bans(stream: Stream) -> Effect | None:
    """One sentence that forbids something for as long as its source is there."""
    mark = stream.mark()
    words = []
    while not stream.done and not stream.at("."):
        words.append(stream.next().text)
    sentence = " ".join(words).replace(" ,", ",")
    if ("can't" not in words and not _ONLY_WHEN.fullmatch(sentence)) or '"' in sentence or "this turn" in sentence or "until " in sentence.lower():
        stream.reset(mark)
        return None
    found = _sentence(sentence)
    if not found:
        stream.reset(mark)
        return None
    if isinstance(found, Effect):
        return found
    return Effect(EffectKind.RESTRICTION, restrictions=tuple(found), text=sentence)


#: A "can only" is a "can't" at any other time (CR 101.2, 307.1).
_ONLY_WHEN = re.compile(
    r"(?P<who>each opponent|your opponents|players|each player|you) can cast spells(?P<more> and activate abilities)? only"
    r" (?P<when>during (?:their own turns?|your turn)|any time (?:they|you) could cast a sorcery)"
    r"(?: and you can cast no more than (?P<number>one|two|three) spells? each turn)?",
    re.IGNORECASE,
)


def _only_when(who: str, more: str | None, when: str, number: str | None) -> list[Restriction] | None:
    """"Players can cast spells only during their own turns" (Dosan), "each
    opponent can cast spells only any time they could cast a sorcery" (Teferi)."""
    players = _players(who)
    yours = players is not None and players.scope is PlayerScope.YOU
    if players is None or yours != ("you" in when.split() or "your" in when.split()):
        return None
    kind = ConditionKind.SORCERY_TIMING if "sorcery" in when else ConditionKind.IS_YOUR_TURN
    then = Condition(kind=kind, players=None if yours else PlayerFilter(PlayerScope.THAT_PLAYER), text=when)
    otherwise = Condition(kind=ConditionKind.NOT, operands=(then,), text="at any other time")
    acts = (Act.ACTIVATE_ABILITY, Act.ACTIVATE_MANA_ABILITY, Act.ACTIVATE_LOYALTY_ABILITY) if more else ()
    out = [_ban(act, players=players, condition=otherwise) for act in (Act.CAST_SPELL, *acts)]
    if number:
        out.append(_ban(Act.CAST_SPELL, subject=ObjectFilter(zones=ANY_STACK), players=players, per_turn=_COUNT[number]))
    return out


_LED = re.compile(r"(?P<how>As long as|During) (?P<when>[^,]+), (?P<rest>.+)", re.IGNORECASE)


def _sentence(sentence: str):
    led = _LED.fullmatch(sentence)
    if led is not None:
        # "As long as enchanted creature is blue, *it* can't be blocked",
        # "During combat, players can't cast spells ...".
        rest = _named(led.group("rest"), re.sub(r"(?<=^)((?:this|enchanted|equipped)(?: [a-z]+)?) (?:is|has)\b.*", r"\1", led.group("when")))
        asked, of_them = _when(led.group("how").lower(), led.group("when"))
        if asked is None or of_them or rest.lower().startswith(("as long as", "during", "it ", "they ")):
            return None
        found = _sentence(rest)
        if not isinstance(found, list) or any(not r.condition.is_always for r in found):
            return None
        return [replace(r, condition=asked) for r in found]
    only = _ONLY_WHEN.fullmatch(sentence)
    if only is not None:
        return _only_when(**only.groupdict())
    for pattern, read in _SENTENCES:
        said = pattern.fullmatch(sentence)
        if said is not None:
            found = read(**said.groupdict())
            if found:
                return found
    said = re.fullmatch(r"(?P<who>.+?) can't (?P<what>.+?)(?: (?P<how>unless|if|as long as|during) (?P<when>.+))?", sentence)
    if said is None:
        return None
    who, what, how, when = said.group("who", "what", "how", "when")
    asked, of_them = ALWAYS, False
    if how is not None:
        asked, of_them = _when(how, _named(when, who))
        if asked is None:
            # "... more than one land during their untap steps" is part of what is forbidden.
            what, asked = f"{what} {how} {when}", ALWAYS
    found = _forbidden(who, what)
    if not found or asked.is_always:
        return found
    if of_them:
        if not all(r.act in (Act.ATTACK, Act.BLOCK, Act.BE_BLOCKED) for r in found):
            return None
        found = [replace(r, act=Act.ATTACK_DEFENDING_PLAYER) if r.act is Act.ATTACK else r for r in found]
    return [replace(r, condition=asked) for r in found]


def _forbidden(who: str, what: str) -> list[Restriction] | None:
    players = _players(who)
    if players is not None:
        for pattern, read in _BY_PLAYERS:
            said = pattern.fullmatch(what)
            if said is not None:
                found = read(players, **said.groupdict())
                if found:
                    return found
        return None
    subject = _things(who)
    if subject is None:
        # "Lands on the battlefield and land cards in graveyards": two kinds
        # of thing in two places (Tomik).
        both = [_forbidden(part, what) for part in who.split(" and ")] if who.count(" and ") == 1 else [None]
        return None if any(not isinstance(each, list) for each in both) else [r for each in both for r in each]
    for pattern, read in _OF_OBJECTS:
        said = pattern.fullmatch(what)
        if said is not None:
            found = read(subject, **said.groupdict())
            if found:
                return found
    return None


# -- who and what -------------------------------------------------------------


def _players(words: str) -> PlayerFilter | None:
    from .nouns import parse_player_filter

    stream = Stream.of(words + " .")
    players, targeted = parse_player_filter(stream)
    if players is None or targeted or not stream.at("."):
        return None
    if players.scope is PlayerScope.OPPONENT:
        return OPPONENTS
    if players.scope not in (PlayerScope.YOU, PlayerScope.EACH_OPPONENT, PlayerScope.EACH_PLAYER, PlayerScope.ENCHANTED_PLAYER):
        return None
    return players


def _things(words: str) -> ObjectFilter | None:
    """A noun phrase read to its end, or nothing."""
    from .nouns import parse_object_filter

    zones = None
    beside = re.fullmatch(r"(.+ in graveyards) and libraries", words)
    if beside is not None:
        words, zones = beside.group(1), frozenset({Zone.GRAVEYARD, Zone.LIBRARY})
    either = re.split(r" and(?:/| )or ", words)
    if len(either) == 2:
        # "Walls and/or creatures with flying" (Elven Riders): only the latter with flying.
        kinds = [_things(part) for part in either]
        if all(kind is not None for kind in kinds):
            return ObjectFilter(any_of=tuple(replace(kind, zones=frozenset()) for kind in kinds))
    stream = Stream.of(words + " .")
    spec = parse_object_filter(stream)
    if spec is None or not stream.at(".") or spec.up_to or spec.remembered or spec.includes_players:
        return None
    if spec.count is not None and spec.count != Value.of(1):
        return None
    return replace(spec, count=None, **({"zones": zones} if zones else {}))


# -- when -----------------------------------------------------------------------


def _named(when: str, who: str) -> str:
    """"... as long as *it's* attacking alone": the one just named."""
    if re.fullmatch(r"(?:this|enchanted|equipped)(?: [a-z]+)?", who, re.IGNORECASE) is None:
        return when
    who = who[0].lower() + who[1:]
    when = re.sub(r"^it (?=has |can't )", f"{who} ", when)
    return re.sub(r"^it's ", f"{who} is ", when)


def _when(how: str, words: str) -> tuple[Condition | None, bool]:
    """When it is forbidden, and whether that is asked of the other side of
    the attack: "unless *defending player* controls an Island" is a question
    about each player it could attack (CR 508.1c, 508.5)."""
    from .clauses import parse_condition_text

    if how == "during":
        return _WINDOWS.get(words), False
    of_them = _of_them(words)
    asked = of_them
    if asked is None:
        stream = Stream.of(words + " .")
        asked = parse_condition_text(stream)
        if asked is None or not stream.at(".") or asked.is_unparsed:
            return None, False
    if how == "unless":
        asked = Condition(kind=ConditionKind.NOT, operands=(asked,), text="unless ...")
    return asked, of_them is not None


def _of_them(words: str) -> Condition | None:
    from .clauses import parse_condition_text

    more = re.fullmatch(r"you control more (.+) than (?:defending|attacking) player", words)
    theirs = re.fullmatch(r"(?:defending|attacking) player (.+)", words)
    if more is not None:
        tries = (f"that player controls more {more.group(1)} than you",)
    elif theirs is not None:
        tries = (f"that player {theirs.group(1)}", f"an opponent {theirs.group(1)}")
    else:
        return None
    for text in tries:
        stream = Stream.of(text + " .")
        asked = parse_condition_text(stream)
        if asked is None or not stream.at(".") or asked.is_unparsed:
            continue
        asked = _said_of_that_player(asked)
        if more is not None:
            if asked.constraint is None or asked.constraint.comparison is not Comparison.GT:
                return None
            asked = replace(asked, constraint=replace(asked.constraint, comparison=Comparison.LT))
        return asked
    return None


_THEM = (PlayerScope.OPPONENT, PlayerScope.EACH_OPPONENT, PlayerScope.REFERRED_PLAYER)


def _said_of_that_player(asked: Condition) -> Condition:
    that = PlayerFilter(PlayerScope.THAT_PLAYER)

    def of(players):
        return that if players is not None and players.scope in _THEM else players

    value = asked.value
    if value is not None:
        value = replace(value, players=of(value.players))
    return replace(asked, players=of(asked.players), value=value)


def _step(comparison: Comparison, step) -> Condition:
    return Condition(
        kind=ConditionKind.IS_STEP,
        players=PlayerFilter(PlayerScope.ACTIVE_PLAYER),
        constraint=NumericConstraint(comparison, Value.of(int(step))),
        text="during combat",
    )


def _windows() -> dict[str, Condition]:
    from ..rules.kernel.enums import Step

    yours = Condition(kind=ConditionKind.IS_YOUR_TURN, text="during your turn")
    combat = Condition(
        kind=ConditionKind.AND,
        operands=(_step(Comparison.GE, Step.BEGINNING_OF_COMBAT), _step(Comparison.LE, Step.END_OF_COMBAT)),
        text="during combat",
    )
    return {"your turn": yours, "combat": combat}


_WINDOWS = _windows()


# -- what an object can't do or have done to it ---------------------------------


def _ban(act: Act, **rest) -> Restriction:
    return Restriction(act=act, **{"text": "can't " + act.name.lower().replace("_", " "), **rest})


def _plain(*acts: Act):
    return lambda subject: [_ban(act, subject=subject) for act in acts]


def _counters(subject, kind=None, them=None):
    return [_ban(Act.HAVE_COUNTERS_PLACED, subject=subject, counter=(kind or "").strip())]


def _only_by(subject, others):
    if re.search(r"\btwo or more\b", others):
        return None
    allowed = _things(others)
    if allowed is None:
        return None
    return [_ban(Act.BE_BLOCKED, subject=subject, counterpart=ObjectFilter(types_all=CardType.CREATURE, not_matching=(allowed,)))]


def _blocked_by(subject, others):
    blockers = _things(others)
    return None if blockers is None else [_ban(Act.BE_BLOCKED, subject=subject, counterpart=blockers)]


def _block(subject, others):
    attackers = _things(others)
    return None if attackers is None else [_ban(Act.BLOCK, subject=subject, counterpart=attackers)]


def _its_owner(subject, walkers=None):
    if not subject.source_only:
        return None
    act = Act.ATTACK_DEFENDING_PLAYER if walkers else Act.ATTACK_PLAYER
    return [_ban(act, subject=subject, players=PlayerFilter(PlayerScope.OWNER_OF))]


def _attacked(subject):
    return [_ban(Act.ATTACK_PLANESWALKER, subject=ObjectFilter(types_all=CardType.CREATURE), counterpart=subject)]


def _have_keyword(subject, keyword):
    """"Creatures your opponents control can't have or gain flying" (CR
    113.11): nothing adds it, whenever it would have."""
    from .nouns import _keyword_run

    stream = Stream.of(keyword + " .")
    names, _ = _keyword_run(stream)
    if len(names) != 1 or not stream.at("."):
        return None
    return Effect(EffectKind.REMOVE_ABILITIES, targets=subject, keywords=tuple(names), rule="cant-have", text=f"can't have {keyword}")


def _be_cast(subject):
    if subject.zones != ANY_STACK or subject.of_chosen_name:
        return None  # "spells with the chosen name can't be cast" is a kind of its own, built
    return [_ban(Act.CAST_SPELL, subject=subject)]


def _enter(subject):
    """What can't enter, where it is: cards somewhere, or (``ENTER``'s
    subject with no zone) anything that would be such a permanent."""
    if subject.zones == frozenset({Zone.BATTLEFIELD}):
        subject = replace(subject, zones=frozenset())
    return [_ban(Act.ENTER_BATTLEFIELD, subject=subject)]


def _targeted(subject, by):
    """"... of spells or abilities your opponents control", "... of red
    spells or abilities from red sources" (CR 115.1, 109.1): the spells, the
    abilities, and whose they are."""
    said = re.fullmatch(
        r"(?:(?P<spells>(?:[^ ]+ )*?spells)(?P<whose> your opponents control)?)?(?:(?<=.) or )?"
        r"(?:(?P<abilities>abilities)(?: from (?P<source>.+?) sources)?(?P<theirs> your opponents control)?)?",
        by,
    )
    if said is None or not (said.group("spells") or said.group("abilities")):
        return None
    spells, abilities = said.group("spells"), said.group("abilities")
    theirs = said.group("theirs") or said.group("whose")
    if spells and abilities and said.group("whose") and not said.group("theirs"):
        return None
    if spells and abilities and said.group("theirs") and said.group("source") and not said.group("whose"):
        return None
    out = []
    players = OPPONENTS if theirs else None
    if spells:
        which = _things(spells)
        if which is None or which.zones != ANY_STACK:
            return None
        out.append(_ban(Act.BE_TARGETED, subject=subject, players=players, counterpart=replace(which, is_ability=False)))
    if abilities:
        source = None
        if said.group("source"):
            source = _things(said.group("source") + " permanents")
            if source is None:
                return None
            source = replace(source, zones=frozenset())
        out.append(
            _ban(Act.BE_TARGETED, subject=subject, players=players, counterpart=ObjectFilter(zones=ANY_STACK, is_ability=True, from_source=source))
        )
    return out


_OF_OBJECTS = tuple(
    (re.compile(pattern), read)
    for pattern, read in (
        (r"be sacrificed", _plain(Act.BE_SACRIFICED)),
        (r"be countered", lambda subject: _plain(Act.BE_COUNTERED)(subject) if subject.zones == ANY_STACK or subject.source_only else None),
        (r"be cast", _be_cast),
        (r"be attacked", _attacked),
        (r"have (?P<kind>[^ ]+ )?counters put on (?P<them>it|them)", _counters),
        (r"be the targets? of (?P<by>.+)", _targeted),
        (r"enter the battlefield", _enter),
        (r"be blocked", _plain(Act.BE_BLOCKED)),
        (r"be blocked by more than one creature", _plain(Act.BE_BLOCKED_BY_MORE_THAN_ONE)),
        (r"be blocked except by (?P<others>.+)", _only_by),
        (r"be blocked by (?!more than )(?P<others>.+)", _blocked_by),
        (r"attack", _plain(Act.ATTACK)),
        (r"block", _plain(Act.BLOCK)),
        (r"block (?P<others>(?!or |and ).+)", _block),
        (r"attack or block", _plain(Act.ATTACK, Act.BLOCK)),
        (r"attack, block, or crew Vehicles", _plain(Act.ATTACK, Act.BLOCK, Act.CREW)),
        (r"attack, block, or transform", _plain(Act.ATTACK, Act.BLOCK, Act.TRANSFORM)),
        (r"attack its owner(?P<walkers> or planeswalkers its owner controls)?", _its_owner),
        (r"transform", _plain(Act.TRANSFORM)),
        (r"be turned face up", _plain(Act.TURN_FACE_UP)),
        (r"become untapped", _plain(Act.UNTAP)),
        (r"have or gain (?P<keyword>.+)", _have_keyword),
        (r"be copied", _plain(Act.COPY)),
    )
)


# -- what players can't do --------------------------------------------------------


def _cast(players, what, mana=None):
    subject = _things(what)
    if subject is None or subject.zones != ANY_STACK:
        return None
    out = [_ban(Act.CAST_SPELL, subject=subject, players=players)]
    if mana:
        out += [_ban(act, players=players) for act in (Act.ACTIVATE_ABILITY, Act.ACTIVATE_LOYALTY_ABILITY)]
    return out


def _cast_more_than(players, number, what):
    subject = _things(what)
    if subject is None or subject.zones != ANY_STACK:
        return None
    return [_ban(Act.CAST_SPELL, subject=subject, players=players, per_turn=_COUNT[number])]


def _activate(players, which):
    kinds = {
        "abilities that aren't mana abilities or loyalty abilities": (Act.ACTIVATE_ABILITY,),
        "abilities that aren't mana abilities": (Act.ACTIVATE_ABILITY, Act.ACTIVATE_LOYALTY_ABILITY),
        "planeswalkers' loyalty abilities": (Act.ACTIVATE_LOYALTY_ABILITY,),
        "loyalty abilities": (Act.ACTIVATE_LOYALTY_ABILITY,),
    }.get(which)
    return None if kinds is None else [_ban(act, players=players) for act in kinds]


def _get_counters(players, kind=None):
    return [_ban(Act.GET_COUNTERS, players=players, counter=(kind or "").strip())]


def _search(players):
    return [_ban(Act.SEARCH_LIBRARY, players=players)]


def _pay(players, what=None, mana=None):
    """"Players can't pay life or sacrifice creatures to cast spells or
    activate abilities" (CR 118.3, 614.17b)."""
    acts = [_ban(Act.PAY_LIFE_FOR_COST, players=players)]
    if not mana:
        acts.append(_ban(Act.PAY_LIFE_FOR_MANA_ABILITY, players=players))
    if what:
        subject = _things(what)
        if subject is None:
            return None
        acts.append(_ban(Act.SACRIFICE_FOR_COST, subject=subject, players=players))
        if not mana:
            acts.append(_ban(Act.SACRIFICE_FOR_MANA_ABILITY, subject=subject, players=players))
    return acts


def _untap(players, number, what):
    subject = _things(what if number != "one" or what.endswith("s") else what)
    if subject is None:
        return None
    return [_ban(Act.UNTAP_DURING_UNTAP_STEP, subject=subject, players=players, per_turn=_COUNT[number])]


_RELATION = {PlayerScope.YOU: ControllerRelation.YOU, PlayerScope.EACH_OPPONENT: ControllerRelation.OPPONENT}


def _theirs(players, what) -> ObjectFilter | None:
    subject = _things(what)
    if subject is None or subject.controller is not ControllerRelation.ANY:
        return None
    if players.scope is PlayerScope.EACH_PLAYER:
        return subject
    relation = _RELATION.get(players.scope)
    return None if relation is None else replace(subject, controller=relation)


def _sacrifice(players, what):
    subject = _theirs(players, what)
    return None if subject is None else [_ban(Act.BE_SACRIFICED, subject=subject)]


def _block_with(players, what):
    subject = _theirs(players, what)
    return None if subject is None else [_ban(Act.BLOCK, subject=subject)]


_BY_PLAYERS = tuple(
    (re.compile(pattern), read)
    for pattern, read in (
        (r"cast more than (?P<number>one|two|three) (?P<what>.*spells?) each turn", _cast_more_than),
        (r"cast (?P<what>[^ ]* ?spells)(?P<mana> or activate abilities that aren't mana abilities)", _cast),
        (r"cast (?P<what>(?!more ).*spells(?: with .+)?)", _cast),
        (r"activate (?P<which>.+)", _activate),
        (r"get (?P<kind>[^ ]+ )?counters", _get_counters),
        (r"search libraries", _search),
        (
            r"pay life(?: or sacrifice (?P<what>.+))? to cast spells or (?:to )?activate abilities(?P<mana> that aren't mana abilities)?",
            _pay,
        ),
        (r"untap more than (?P<number>one|two|three) (?P<what>.+) during (?:their|your) untap steps?", _untap),
        (r"sacrifice (?P<what>.+)", _sacrifice),
        (r"block with (?P<what>.+)", _block_with),
    )
)


# -- sentences with a subject of their own ---------------------------------------


def _activated(what=None, whose=None, mana=None):
    subject = _things(what or whose)
    if subject is None or subject.of_chosen_name:
        return None  # "of sources with the chosen name": a kind of its own, built
    acts = [act for act in _ACTIVATE if not (mana and act is Act.ACTIVATE_MANA_ABILITY)]
    return [_ban(act, subject=subject) for act in acts]


def _put_on(what, kind=None):
    subject = _things(what)
    return None if subject is None else _counters(subject, (kind or "").lower())


def _everything_uncounterable():
    return [_ban(Act.BE_COUNTERED, subject=ObjectFilter(zones=ANY_STACK))]


def _unpreventable(first=None):
    """What this spell deals (CR 615.12)."""
    this = ObjectFilter(source_only=True)
    return [_ban(act, subject=this) for act in ((Act.BE_COUNTERED, Act.PREVENT_DAMAGE) if first else (Act.PREVENT_DAMAGE,))]


def _caused(first, second=None):
    """"Spells and abilities your opponents control can't cause you to
    sacrifice permanents" (CR 101.2): whoever's instruction it is."""
    out = []
    for words in (first, second):
        if words is None:
            continue
        verb, _, what = words.partition(" ")
        if verb == "discard" and what == "cards":
            out.append(_ban(Act.DISCARD, players=PlayerFilter(PlayerScope.YOU), cause=ControllerRelation.OPPONENT))
            continue
        subject = _theirs(PlayerFilter(PlayerScope.YOU), what) if verb == "sacrifice" else None
        if subject is None:
            return None
        out.append(_ban(Act.BE_SACRIFICED, subject=subject, cause=ControllerRelation.OPPONENT))
    return out


def _own_search():
    return [_ban(Act.SEARCH_LIBRARY, players=OPPONENTS, cause=ControllerRelation.SPECIFIC)]


_SENTENCES = tuple(
    (re.compile(pattern, re.IGNORECASE), read)
    for pattern, read in (
        (r"Activated abilities of (?P<what>.+?) can't be activated(?P<mana> unless they're mana abilities)?", _activated),
        (r"(?P<whose>(?:enchanted|equipped) [a-z]+|this(?: [a-z]+)?)'s activated abilities can't be activated(?P<mana> unless they're mana abilities)?", _activated),
        (r"(?P<kind>[^ ]+ )?Counters can't be put on (?P<what>.+)", _put_on),
        (r"Spells and abilities can't be countered", _everything_uncounterable),
        (r"(?P<first>this spell can't be countered and )?the damage can't be prevented", _unpreventable),
        (
            r"Spells and abilities your opponents control can't cause you to (?P<first>(?:sacrifice|discard) .+?)"
            r"(?: or (?P<second>(?:sacrifice|discard) .+))?",
            _caused,
        ),
        (r"Spells and abilities your opponents control can't cause their controller to search their library", _own_search),
    )
)

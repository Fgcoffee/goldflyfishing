"""Delayed triggered abilities set up inside another ability (CR 603.7).

"{T}: Add one mana of any color. *When you next cast a creature spell this
turn, that creature enters with two additional +1/+1 counters on it.*" "Until
end of turn, *whenever a creature an opponent controls blocks, draw a card*."
"*Whenever a creature dies this turn*, you gain 1 life."

What is set up is a whole triggered ability of its own: a condition, and
instructions whose "it", "that creature" and "that player" are the ones its
condition names (CR 603.7c). So it is read as one, by the reader every
triggered ability goes through, and carried whole in the instruction's
``granted_abilities`` - nothing outside it can rebind what it says, and nothing
in it is taken for the ability around it.

Of the things named before it, only the one just acted on can be what its
condition is about ("whenever *that creature* deals combat damage to a player
this turn"), which the engine settles as it is set up. ``delayed-this-turn`` in
``clauses`` reads those too, with its instructions as part of this ability.
"""

from __future__ import annotations

import re

from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.enums import Duration
from .permissions import standing
from .tokens import Stream

#: How long it lasts, said first: "*until your next turn*, whenever a creature attacks you, ...".
_LASTS = {
    "until end of turn": Duration.END_OF_TURN,
    "until your next turn": Duration.YOUR_NEXT_TURN,
    "until the end of your next turn": Duration.END_OF_YOUR_NEXT_TURN,
}
EACH_COMBAT = ("at", "the", "beginning", "of", "each", "combat", "this", "turn")

#: What a condition can't say here: its own target, or something named before.
_NAMED_BEFORE = re.compile(
    r"\b(?:targets?|targeted|this way|chosen|exiled card|that|those|it|he|she|they)\b"
)
_THAT_ONE = re.compile(r"^(?:that creature|it) (?!enters)")
#: "whenever *either of those creatures* deals combat damage": each is "that creature" in turn.
_ONE_OF_THOSE = re.compile(r"^(?:either|any|one) of those (creature)s\b", re.IGNORECASE)
#: "that creature" in what the ability does.
_REFERS = re.compile(r"\b(?:that|those) ([a-z'-]+)")
#: A sentence after it that is no part of it.
_ITS_OWN_SENTENCE = re.compile(r"[.] (?:at the beginning|when|whenever|until|if this spell|if this ability)\b")
#: What a word of the condition is called again: "cast an instant or sorcery
#: *spell* ... copy that spell", "a *player* casts ... that player".
_SAME = {
    "creature": ("creature", "creatures"), "spell": ("spell", "spells"), "ability": ("ability", "abilities"),
    "player": ("player", "players", "opponent", "opponents", "you"),
}  # fmt: skip


def delayed_ability(stream: Stream) -> Effect | None:
    mark = stream.mark()
    found = _read(stream)
    if found is None:
        stream.reset(mark)
    return found


def each_combat_this_turn(stream: Stream) -> Effect | None:
    """"At the beginning of each combat this turn, untap all creatures that
    attacked this turn" (Full Throttle), which a spell sets up as it resolves."""
    from .compile import parse_inner_ability

    mark = stream.mark()
    if not (stream.accept_phrase(" ".join(EACH_COMBAT)) and stream.accept(",")):
        stream.reset(mark)
        return None
    does = [token.text for token in stream.tokens[stream.pos :]]
    if _ITS_OWN_SENTENCE.search(" ".join(word.lower() for word in does)):
        stream.reset(mark)
        return None
    with standing(False):
        ability = parse_inner_ability(" ".join(["At the beginning of each combat ,", *does]))
    if ability is None or ability.trigger is None or ability.keyword:
        stream.reset(mark)
        return None
    while not stream.done:
        stream.next()
    return Effect(
        EffectKind.DELAYED_TRIGGER,
        granted_abilities=(ability,),
        repeats=True,
        duration=Duration.END_OF_TURN,
        text="at the beginning of each combat this turn",
    )


def _read(stream: Stream) -> Effect | None:
    from .compile import parse_inner_ability

    before = " ".join(token.lower for token in stream.tokens[: stream.pos])
    lasts = next((how_long for said, how_long in _LASTS.items() if stream.accept_phrase(said)), None)
    timed = lasts is not None
    if timed and not stream.accept(","):
        return None
    word = "whenever" if stream.accept("whenever") else "when" if stream.accept("when") else None
    if word is None or (timed and word == "when"):
        return None
    words = [token.text for token in stream.tokens[stream.pos :]]
    if before and _ONE_OF_THOSE.match(" ".join(words)):
        words = ["that", "creature", *words[4:]]
    lower = [text.lower() for text in words]
    if timed:
        said, rest = [], []  # the whole of what follows; the reader finds the comma
        whole = words
        condition = " ".join(lower[: lower.index(",")]) if "," in lower else ""
    else:
        end = next((i for i in range(len(lower) - 2) if lower[i : i + 3] == ["this", "turn", ","]), None)
        if end is None or "." in lower[:end] or '"' in lower[:end]:
            return None
        said, rest = words[:end], words[end + 3 :]
        condition = " ".join(lower[:end])
        if word == "when":
            # "When you *next* cast ... this turn": once, the next time (CR 603.7b).
            if "next" not in lower[:end]:
                return None
            said.pop(lower.index("next"))
        whole = [*said, ",", *rest]
    asked = condition.replace("that player or", "")
    if before:
        # "Whenever *that creature* deals combat damage to a player or
        # planeswalker this turn": the one just spoken of (Hunter's Insight).
        asked = _THAT_ONE.sub("", asked)
    if not condition or _NAMED_BEFORE.search(asked):
        return None
    does = " ".join(lower)
    if _ITS_OWN_SENTENCE.search(does) or '"' in lower and lower.count('"') % 2:
        return None
    if before and _of_something_before(" ".join(w.lower() for w in whole), condition):
        return None

    with standing(False):
        ability = parse_inner_ability(" ".join(["Whenever", *whole]))
    if ability is None or ability.trigger is None or ability.keyword:
        return None
    while not stream.done:
        stream.next()
    return Effect(
        EffectKind.DELAYED_TRIGGER,
        granted_abilities=(ability,),
        repeats=word == "whenever",
        duration=lasts or Duration.END_OF_TURN,
        text="for this long, whenever" if word == "whenever" else "the next time this turn",
    )


def _of_something_before(whole: str, condition: str) -> bool:
    """Whether it speaks of "that creature" when neither its condition nor an
    earlier instruction of its own names one ("the number of attacking
    creatures" names none: Jaya, Fiery Negotiator)."""
    for match in _REFERS.finditer(whole):
        noun = match.group(1).removesuffix("'s")
        if noun in ("much", "many", "turn", "way"):
            continue
        same = next((words for words in _SAME.values() if noun in words), (noun, noun.removesuffix("s"), noun + "s"))
        kinds = "|".join(re.escape(word) for word in same)
        instructions = whole[len(condition) : match.start()] if match.start() > len(condition) else ""
        if re.search(rf"\b(?:{kinds})\b", condition) or re.search(
            rf"\b(?:an?|another|target|one|two|three|the top|cards?)\b[^.,]*\b(?:{kinds})\b", instructions
        ):
            continue
        return True
    return False

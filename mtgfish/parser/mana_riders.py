"""What mana does when it is spent (CR 106.6): "{T}: Add {G}. *When you spend
this mana to cast a Dragon creature spell, you gain 2 life.*" "*If this mana is
spent to cast a creature spell, that creature enters with an additional +1/+1
counter on it.*"

What follows the comma speaks of the spell ("it", "that creature") as the
instructions of an ability that triggers on casting it do, so it is read as one
and carried whole. "When" is a trigger of its own (CR 603.12); "if" is said of
the spell as the mana is paid.
"""

from __future__ import annotations

from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from .permissions import standing
from .tokens import Stream

RULE = "mana-spent-rider"
TRIGGERS, AT_ONCE = "when", "if"
_SPENT = (
    "you spend this mana", "you spend that mana", "this mana is spent", "that mana is spent", "any of that mana is spent",
)  # fmt: skip


def mana_rider(stream: Stream) -> Effect | None:
    from .compile import parse_inner_ability

    mark = stream.mark()
    how = TRIGGERS if stream.accept("when") else AT_ONCE if stream.accept("if") else None
    if how is None or not any(stream.accept_phrase(words) for words in _SPENT) or not (stream.accept_phrase("to cast") or stream.accept("on")):
        stream.reset(mark)
        return None
    words = [token.text for token in stream.tokens[stream.pos :]]
    lower = [word.lower() for word in words]
    # Only what one sentence says: another one could be about something else.
    # A copy, and a spell that can't be countered, are ``mana-spent-trigger``'s:
    # the copy is of a spell that may have left the stack by then.
    if "," not in lower or "." in lower[:-1] or '"' in lower or "copy" in lower or "countered" in lower:
        stream.reset(mark)
        return None
    at = lower.index(",")
    spell = words[:at]
    if lower[max(0, at - 2) : at] == ["this", "turn"]:  # mana lasts no longer than that
        spell = spell[:-2]
    if "activate" in lower[:at]:
        stream.reset(mark)
        return None
    with standing(False):
        ability = parse_inner_ability(" ".join(["Whenever you cast", *spell, *words[at:]]))
    if ability is None or ability.trigger is None or ability.keyword or ability.trigger.subject is None:
        stream.reset(mark)
        return None
    while not stream.done:
        stream.next()
    return Effect(
        EffectKind.DUMMY, rule=RULE, keywords=(how,), granted_abilities=(ability,),
        text=" ".join(token.text for token in stream.tokens[mark:]),
    )

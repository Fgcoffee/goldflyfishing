"""Voting (CR 701.38): the vote, and what is said about how it went.

"Starting with you, each player votes for time or money. For each time vote,
take an extra turn after this one. For each money vote, choose a permanent
owned by the voter and gain control of it."

The vote is ``VOTE``: its ``keywords`` are the words to choose from, or its
``targets`` the objects (CR 701.38b). The game keeps who voted for what, which
the sentences after it ask about: ``ValueKind.VOTES`` ("the number of time
votes", "if time gets more votes"), ``FOR_EACH_VOTE`` with the voter as "that
player", and for objects the ones with the most votes, remembered.
"""

from __future__ import annotations

from dataclasses import replace

from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.query import (
    EACH_PLAYER,
    YOU,
    Comparison,
    Condition,
    ConditionKind,
    NumericConstraint,
    PlayerScope,
    Value,
    ValueKind,
)
from .tokens import Stream, TokenKind

_REVEALED = "then those votes are revealed"


def vote(stream: Stream) -> Effect | None:
    from .nouns import parse_object_filter, parse_player_filter

    mark = stream.mark()
    secretly = False
    if stream.accept_phrase("starting with you"):
        stream.accept(",")
    if not stream.accept_phrase("each player"):
        stream.reset(mark)
        return None
    if stream.accept("secretly"):
        secretly = True
    if not stream.accept_phrase("votes for"):
        stream.reset(mark)
        return None
    here = stream.mark()
    options = _options(stream)
    if options is not None:
        return _ends(stream, mark, secretly, Effect(EffectKind.VOTE, players=EACH_PLAYER, keywords=options, text="vote"))
    stream.reset(here)
    if parse_player_filter(stream)[0] is not None:
        stream.reset(mark)  # "votes for a player": no such ballot here
        return None
    stream.reset(here)
    spec = parse_object_filter(stream)
    if spec is None or spec.count is None or not spec.count.is_constant or spec.count.constant != 1 or spec.up_to:
        stream.reset(mark)
        return None
    return _ends(stream, mark, secretly, Effect(EffectKind.VOTE, players=EACH_PLAYER, targets=spec, text="vote"))


def _ends(stream: Stream, mark: int, secretly: bool, effect: Effect) -> Effect | None:
    if secretly and not (stream.accept(",") and stream.accept_phrase(_REVEALED)):
        stream.reset(mark)
        return None
    if not (stream.done or stream.at(".")):
        stream.reset(mark)
        return None
    return effect


def _options(stream: Stream) -> tuple[str, ...] | None:
    """"time or money", "Redhorn Pass or Mines of Moria", "blue, black, red, or green"."""
    options: list[str] = []
    words: list[str] = []
    if stream.at("a", "an", "up", "another", "one"):
        return None
    while not (stream.done or stream.at(".")):
        if stream.at(",") and stream.tokens[stream.pos + 1].lower == "then":
            break
        token = stream.next()
        if token.lower in (",", "or"):
            if words:
                options.append(" ".join(words))
            words = []
        elif token.kind is TokenKind.WORD:
            words.append(token.lower)
        else:
            return None
    if words:
        options.append(" ".join(words))
    return tuple(options) if len(options) > 1 and len(set(options)) == len(options) else None


def _choices(stream: Stream) -> tuple[str, ...]:
    """What the vote earlier in this ability was between."""
    words = [token.lower for token in stream.tokens[: stream.pos]]
    for i in range(len(words) - 1, 0, -1):
        if words[i - 1 : i + 1] == ["votes", "for"]:
            ballot = Stream(stream.tokens[i + 1 :])
            return _options(ballot) or ()
    return ()


def _choice(stream: Stream) -> str | None:
    for option in sorted(_choices(stream), key=len, reverse=True):
        if stream.accept_phrase(option):
            return option
    return None


def _votes_for(option: str) -> Value:
    return Value(kind=ValueKind.VOTES, counter_type=option)


def vote_tally(stream: Stream) -> Value | None:
    """After "the number of" or "for each": "time votes", "money vote"."""
    mark = stream.mark()
    option = _choice(stream)
    if option is not None and stream.accept("vote", "votes"):
        return _votes_for(option)
    stream.reset(mark)
    return None


def for_each_vote(stream: Stream) -> Effect | None:
    """"For each money vote, choose a permanent owned by the voter ..."."""
    from .clauses import parse_effect

    mark = stream.mark()
    stream.accept_phrase("then")
    if stream.accept_phrase("for each"):
        option = _choice(stream)
        if option is not None and stream.accept("vote") and stream.accept(","):
            does = parse_effect(stream)
            if does is not None and (stream.done or stream.at(".")):
                return Effect(EffectKind.FOR_EACH_VOTE, keywords=(option,), children=(does,), text=f"for each {option} vote")
    stream.reset(mark)
    return None


def more_votes(stream: Stream) -> Condition | None:
    """"Time gets more votes", "knowledge gets more votes or the vote is tied"."""
    mark = stream.mark()
    option = _choice(stream)
    if option is None or not stream.accept_phrase("gets more votes"):
        stream.reset(mark)
        return None
    others = [other for other in _choices(stream) if other != option]
    if len(others) != 1:
        stream.reset(mark)
        return None
    tied = stream.accept_phrase("or the vote is tied")
    return Condition(
        kind=ConditionKind.VALUE_COMPARE,
        value=_votes_for(option),
        constraint=NumericConstraint(Comparison.GE if tied else Comparison.GT, _votes_for(others[0])),
        text="gets more votes",
    )


def additional_vote(stream: Stream) -> Effect | None:
    """"While voting, you may vote an additional time" (CR 701.38d)."""
    mark = stream.mark()
    if (
        stream.accept_phrase("while voting")
        and stream.accept(",")
        and (stream.accept_phrase("you may vote an additional time") or stream.accept_phrase("you get an additional vote"))
    ):
        return Effect(EffectKind.EXTRA_VOTE, players=YOU, amount=Value.of(1), text="you may vote an additional time")
    stream.reset(mark)
    return None


def voted_like_you(stream: Stream):
    """"[Each] opponent *who voted for a choice you voted for*"."""
    from ..rules.kernel.query import PlayerFilter

    if stream.accept_phrase("each opponent who voted for a choice you voted for"):
        return PlayerFilter(PlayerScope.OPPONENTS_VOTED_ALIKE)
    if stream.accept_phrase("each opponent who voted for a choice you didn't vote for"):
        return PlayerFilter(PlayerScope.OPPONENTS_VOTED_OTHERWISE)
    return None


def with_most_votes(stream: Stream, spec):
    """"[Each permanent] with the most votes or tied for most votes"."""
    if stream.accept_phrase("with the most votes or tied for most votes"):
        return replace(spec, remembered=True, zones=frozenset())
    return None


__all__ = [
    "additional_vote", "for_each_vote", "more_votes", "vote", "vote_tally", "voted_like_you", "with_most_votes",
]

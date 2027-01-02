"""Two piles (CR 700.3): who separates what, who chooses one, and what happens
to it and to the other.

"An opponent separates those cards into two piles. Put one pile into your hand
and the other into your graveyard." (Fact or Fiction), "... and separate them
into two piles. An opponent chooses one of those piles. Put that pile ..."
(Steam Augury), "Separate all permanents target player controls into two
piles. That player sacrifices all permanents in the pile of their choice."
(Liliana of the Veil). It is one instruction however many sentences say it.
"""

from __future__ import annotations

from dataclasses import replace

from ..rules.cr500_turn_structure.restrictions import Act, Restriction
from ..rules.cr600_spells_and_abilities.effects import Effect, EffectKind
from ..rules.kernel.enums import Duration, Zone
from ..rules.kernel.query import ControllerRelation, ObjectFilter, PlayerFilter, PlayerScope, Value
from .tokens import Stream, TokenKind

_THEM = ObjectFilter(remembered=True)
_YOU = PlayerFilter()
_OPPONENT = PlayerFilter(PlayerScope.OPPONENT)
#: Said to the engine: the pile chosen is lost to, or kept from, whoever chooses it.
LESSER = "the lesser pile"
#: The first pile is face down: nobody else knows what is in it.
FACE_DOWN = "the first face down"
#: Each of several players separates their own.
EACH = "each their own"


def _says(stream: Stream, sentence: str) -> bool:
    """These words, stops and commas included."""
    mark = stream.mark()
    for token in Stream.of(sentence).tokens:
        if stream.peek().lower != token.lower:
            stream.reset(mark)
            return False
        stream.next()
    return True


def two_piles(stream: Stream) -> Effect | None:
    looked = _looked_at_by_another(stream)
    if looked is not None:
        return looked
    each = _says(stream, "each opponent separates the creatures they control into two piles.")
    if each:
        return _each_of_theirs(stream)
    actor = _OPPONENT if _says(stream, "an opponent separates") else _YOU
    if actor is _YOU and not stream.accept("separate"):
        return None
    whose = None
    if _says(stream, "those cards") or stream.accept("them"):
        what = _THEM
    else:
        said = _whose(stream)
        if said is None:
            return None
        what, whose = said
    said_how: tuple[str, ...] = ()
    if _says(stream, "into a face-down pile and a face-up pile"):
        said_how = (FACE_DOWN,)
    elif not _says(stream, "into two piles"):
        return None
    stream.skip_punct(".")
    done = _chosen(stream, whose)
    if done is None:
        return None
    chooser, how, one, other = done
    return Effect(
        EffectKind.SEPARATE_INTO_PILES,
        targets=what,
        actor=actor,
        players=chooser,
        is_targeted=whose is not None and whose.scope in (PlayerScope.TARGET_PLAYER, PlayerScope.TARGET_OPPONENT),
        keywords=said_how + how,
        children=one,
        otherwise=other,
        text="separated into two piles",
    )


def _looked_at_by_another(stream: Stream) -> Effect | None:
    """"Target opponent looks at the top four cards of your library and
    separates them into a face-down pile and a face-up pile. Put one pile ..."
    (Fortune's Favor), "Choose an opponent. They look at ..." (Sauron's Ransom)."""
    start = stream.mark()
    if _says(stream, "target opponent looks at the top"):
        first = Effect(EffectKind.NOTHING, players=PlayerFilter(PlayerScope.TARGET_OPPONENT), is_targeted=True, text="choose target")
    elif _says(stream, "choose an opponent. they look at the top"):
        first = Effect(EffectKind.CHOOSE_PLAYER, players=PlayerFilter(PlayerScope.EACH_OPPONENT), text="choose an opponent")
    else:
        return None
    many = stream.next() if stream.peek().kind is TokenKind.NUMBER else None
    if many is None or not (_says(stream, "cards of your library and separates them into") or _says(stream, "cards of your library and separate them into")):
        stream.reset(start)
        return None
    how: tuple[str, ...] = ()
    if _says(stream, "a face-down pile and a face-up pile"):
        how = (FACE_DOWN,)
    elif not _says(stream, "two piles"):
        stream.reset(start)
        return None
    stream.skip_punct(".")
    done = _chosen(stream, None)
    if done is None:
        stream.reset(start)
        return None
    chooser, more, one, other = done
    look = Effect(EffectKind.LOOK_AT_TOP, players=_YOU, amount=Value.of(many.value), text="they look at the top cards of your library")
    piles = Effect(
        EffectKind.SEPARATE_INTO_PILES, targets=_THEM, actor=PlayerFilter(PlayerScope.CHOSEN_PLAYER), players=chooser,
        keywords=how + more, children=one, otherwise=other, text="separated into two piles",
    )
    return Effect(EffectKind.SEQUENCE, children=(first, look, piles), text="that player separates them into two piles")


def _whose(stream: Stream) -> tuple[ObjectFilter, PlayerFilter | None] | None:
    """"All permanents target player controls", "all creature cards in your
    graveyard", "all creatures that player controls"."""
    from .nouns import parse_object_filter

    if not stream.accept("all"):
        return None
    start = stream.mark()
    what = parse_object_filter(stream)
    if what is None:
        return None
    theirs = replace(what, controller=ControllerRelation.SPECIFIC, count=ObjectFilter().count)
    words = " ".join(t.lower for t in stream.tokens[start : stream.mark()])
    for said, scope in (("target player controls", PlayerScope.TARGET_PLAYER), ("target opponent controls", PlayerScope.TARGET_OPPONENT), ("that player controls", PlayerScope.REFERRED_PLAYER)):
        if words.endswith(said) or _says(stream, said):
            return theirs, PlayerFilter(scope)
    return what, None


def _chosen(stream: Stream, whose: PlayerFilter | None):
    """Who chooses a pile, whether they part with it, and what is done with it and with the other."""
    if _says(stream, "put one pile"):
        return _the_two(stream, _YOU, ())
    if _says(stream, "an opponent chooses one of those piles.") or _says(stream, "an opponent chooses one of the piles."):
        if _says(stream, "put that pile"):
            return _the_two(stream, _OPPONENT, (LESSER,))
        if _says(stream, "put a card from the chosen pile into your hand"):
            one = Effect(EffectKind.MOVE_ZONE, targets=replace(_THEM, count=Value.of(1)), zone=Zone.HAND, text="put a card from it into your hand")
            return _OPPONENT, (LESSER,), (one,), ()
        return None
    if _says(stream, "put all cards from the pile of your choice"):
        return _the_two(stream, _YOU, (), rest=True)
    if _says(stream, "exile the pile of an opponent's choice and return the other to the battlefield"):
        return _OPPONENT, (), (Effect(EffectKind.EXILE, targets=_THEM, text="exile it"),), (_onto_the_battlefield(),)
    if whose is None:
        return None
    if _says(stream, "that player sacrifices all permanents in the pile of their choice"):
        lost = Effect(EffectKind.SACRIFICE, targets=_THEM, players=PlayerFilter(PlayerScope.REMEMBERED_CONTROLLER), text="sacrifice them")
        return whose, (LESSER,), (lost,), ()
    if _says(stream, "destroy all creatures in the pile of that player's choice"):
        never: tuple[Effect, ...] = ()
        look = stream.mark()
        stream.skip_punct(".")
        if _says(stream, "they can't be regenerated"):
            never = (Effect(EffectKind.RESTRICTION, targets=_THEM, restrictions=(Restriction(Act.BE_REGENERATED, subject=_THEM),), text="they can't be regenerated"),)
        else:
            stream.reset(look)
        return whose, (LESSER,), (*never, Effect(EffectKind.DESTROY, targets=_THEM, text="destroy them")), ()
    if _says(stream, "only creatures in the pile of their choice can attack this turn"):
        stay = Effect(
            EffectKind.RESTRICTION, targets=_THEM, duration=Duration.END_OF_TURN,
            restrictions=(Restriction(Act.ATTACK, subject=_THEM),), text="they can't attack this turn",
        )
        return whose, (), (), (stay,)
    return None


def _the_two(stream: Stream, chooser: PlayerFilter, how: tuple[str, ...], *, rest: bool = False):
    """"... into your hand and the other into your graveyard"."""
    one = _goes(stream)
    if one is None or not _says(stream, "and the rest" if rest else "and the other"):
        return None
    other = _goes(stream)
    return None if other is None else (chooser, how, (one,), (other,))


def _goes(stream: Stream) -> Effect | None:
    if _says(stream, "into your hand"):
        return Effect(EffectKind.MOVE_ZONE, targets=_THEM, zone=Zone.HAND, text="put it into your hand")
    if _says(stream, "into your graveyard") or _says(stream, "into their owners' graveyards"):
        return Effect(EffectKind.MOVE_ZONE, targets=_THEM, zone=Zone.GRAVEYARD, text="put it into the graveyard")
    if _says(stream, "on the bottom of your library in any order"):
        return Effect(EffectKind.PUT_ON_LIBRARY, targets=_THEM, players=_YOU, keywords=("bottom",), text="put it on the bottom of your library")
    if _says(stream, "onto the battlefield under your control"):
        return _onto_the_battlefield()
    return None


def _onto_the_battlefield() -> Effect:
    return Effect(EffectKind.PUT_ONTO_BATTLEFIELD, targets=_THEM, zone=Zone.BATTLEFIELD, text="put it onto the battlefield")


def _each_of_theirs(stream: Stream) -> Effect | None:
    """"For each opponent, you choose one of their piles. Each opponent
    sacrifices the creatures in their chosen pile." (Make an Example)."""
    from ..rules.kernel.enums import CardType

    if not _says(stream, "for each opponent, you choose one of their piles."):
        return None
    if not _says(stream, "each opponent sacrifices the creatures in their chosen pile"):
        return None
    lost = Effect(EffectKind.SACRIFICE, targets=_THEM, players=PlayerFilter(PlayerScope.EACH_OPPONENT), text="sacrifice them")
    return Effect(
        EffectKind.SEPARATE_INTO_PILES,
        targets=ObjectFilter(types_all=CardType.CREATURE, controller=ControllerRelation.OPPONENT),
        actor=PlayerFilter(PlayerScope.EACH_OPPONENT),
        players=_YOU,
        keywords=(EACH,),
        children=(lost,),
        text="each opponent's creatures separated into two piles",
    )

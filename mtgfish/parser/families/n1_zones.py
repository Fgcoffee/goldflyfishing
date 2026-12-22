"""Family N1: zone moves the grammar can't read (reading-gap pack 1).

Kinds for sentences that return, exile, put, destroy, sacrifice, shuffle,
search, mill, draw or discard objects described in a way the target and
filter grammar doesn't cover, grouped by the rule they need. They are matched
against the stretch's own words (``dummies.whole``): lower case, "this" for
the card's name, the "you may" before a sentence left to the reader's glue.
"""

from __future__ import annotations

from ..dummies import Dummy

#: A described object: everything up to the words that close the phrase, but
#: never a second instruction, a condition or a duration.
_X = (
    r"(?:(?!\b(?:instead|unless|if|then|until|where|equal|except)\b"
    r"| and (?:you|it|that|they|draws?|creates?|puts?|exiles?|destroys?|returns?|sacrifices?|gains?"
    r"|loses?|shuffles?|gets?|has|have|deals?|discards?|taps?|untaps?|mills?|search(?:es)?)\b)[^.:\"])+?"
)
#: A small number, as printed.
_N = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|x|\d+)"
#: A number of targets.
_UP_TO = r"(?:up to (?:" + _N[3:-1] + r")|any number of|" + _N[3:-1] + r")"
#: A player who carries out an instruction.
_PLAYER = (
    r"(?:target player|target opponent|up to one target player|each player|each opponent|each other player"
    r"|defending player|that player|they|you|its controller|its owner)"
)
#: Whose hand, library or graveyard a card goes to: its owner's (CR 400.3).
_OWNERS = r"(?:its owner's|their owner's|their owners'|that card's owner's)"

DUMMIES = (
    # -- Positions in a library ------------------------------------------------
    Dummy(
        "put-into-library-nth-from-top",
        "the object named (a target, this, the enchanted creature; one target per opponent where it"
        " says so) is put into its owner's library in the stated position from the top: second, third"
        " ... or just beneath the top X cards; a library with fewer cards gets it on the bottom",
        "401.7",
        whole=(
            r"(?:for each opponent, )?put "
            + _X
            + r" into (?:its owner's|their owner's|your|that player's) library"
            r" (?:second|third|fourth|fifth|sixth|seventh) from the top\.",
            r"put (?:up to one )?(?:other )?target "
            + _X
            + r" into its owner's library just beneath the top (?:x|one|two|three|four|five) cards"
            r" of that library(?:, where x is [^.]+)?\.",
            r"that player puts that card into their library (?:second|third|fourth|fifth) from the top\.",
            r"put that card (?:second|third|fourth|fifth) from the top\.",
        ),
    ),
    Dummy(
        "owner-puts-second-from-top-or-bottom",
        "the owner of the target puts it into their library second (or third) from the top or on the"
        " bottom: that player chooses which as this resolves"
        " (related: owner-puts-top-or-bottom, put-into-library-nth-from-top)",
        "401.7",
        whole=(
            r"the owner of (?:up to one (?:other )?)?target "
            + _X
            + r" puts it into their library (?:second|third) from the top or on the bottom\.",
            r"(?:up to one (?:other )?)?target "
            + _X
            + r"'s owner puts it into their library (?:second|third) from the top or on the bottom\.",
        ),
    ),
    Dummy(
        "put-on-top-or-bottom-by-choice",
        "the object named is put on the top or the bottom of its owner's library; the player the words"
        " name (its owner, or you) chooses which as this resolves"
        " (related: owner-puts-top-or-bottom, for the plain targets)",
        "608.2d",
        whole=(
            r"the owner of (?:up to one (?:other )?)?target "
            + _X
            + r" puts it on their choice of the top or bottom of their library\.",
            r"(?:(?:up to one (?:other )?)?target "
            + _X
            + r"'s|its|that creature's|that permanent's) owner puts it on their choice of the top or bottom of"
            r" their library\.",
            r"put (?:it|that card|target card from a graveyard) on your choice of the top or bottom of"
            r" (?:its owner's|your) library\.",
        ),
    ),
    # -- Mill --------------------------------------------------------------------
    Dummy(
        "mill-half-library",
        "the named player(s) mill half the cards in their library, rounded as stated: the number is"
        " worked out once, from the library as this resolves",
        "701.17a",
        whole=(
            r"(?:"
            + _PLAYER[3:-1]
            + r"|any number of target players each) mills? half (?:their|your) library, rounded (?:down|up)\.",
        ),
    ),
    # -- Looking back at this turn's zone changes --------------------------------
    Dummy(
        "move-cards-put-there-this-turn",
        "the cards of the stated kind that were put into the stated graveyard(s) this turn (from the"
        " battlefield, from anywhere, by a mill, by a discard or a cycling) are returned to your hand or"
        " put onto the battlefield, tapped or under your control where stated: the game keeps, for the"
        " turn, where each card in a graveyard came from and how; all of them, or the one target",
        "608.2i",
        whole=(
            r"return to your hand (?:all|target) "
            + _X
            + r" in your graveyard that (?:(?:were|was) put there from (?:the battlefield|anywhere|your library|your hand)"
            r"|you cycled or discarded) this turn\.",
            r"return to your hand all "
            + _X
            + r" that were put into your graveyard from (?:the battlefield|anywhere) this turn\.",
            r"return to the battlefield (?:tapped )?(?:all|target|up to "
            + _N
            + r" target) "
            + _X
            + r" in your"
            r" graveyard that (?:were|was) put there from (?:the battlefield|anywhere|your library|your hand) this turn\.",
            r"put onto the battlefield under your control all "
            + _X
            + r" in (?:all graveyards|your opponents' graveyards|your graveyard) that were put there from"
            r" (?:the battlefield|anywhere|libraries) this turn\.",
            r"put target "
            + _X
            + r" in a graveyard that was milled this turn onto the battlefield (?:tapped )?under your control\.",
        ),
    ),
    # -- Cards exiled with this --------------------------------------------------
    Dummy(
        "return-exiled-with-this-to-battlefield",
        "the cards this object exiled (linked abilities: only the cards exiled by its own ability): all"
        " of them, each one of the stated kind, or as many as stated, chosen as this resolves, are put"
        " onto the battlefield, under your control or their owners' and tapped or face down where"
        " stated; no targets",
        "607.2a",
        whole=(
            r"(?:return|put) (?:all(?: other)?|each(?: other)?|an?|one|two|three|the) (?:"
            + _X
            + r" )?cards?"
            r" (?:you own )?exiled with (?:this|it)(?: [a-z]+)? (?:to|onto) the battlefield(?: tapped| face down)?"
            r"(?: under (?:your|its owner's|their owner's|their owners') control"
            r"| under the control of that card's owner)?\.",
            r"return (?:two|three) cards exiled with this(?: [a-z]+)? to the battlefield under their owners' control"
            r" and put the rest on the bottom of their owners' libraries\.",
            r"return the exiled cards? to the battlefield under (?:its owner's|their owners'|your) control\.",
        ),
    ),
    Dummy(
        "return-exiled-with-this-to-hand",
        "the cards this object exiled (linked abilities: only the cards exiled by its own ability), all"
        " of them or as many as stated, chosen as this resolves, are put into their owners' hands; no"
        " targets",
        "607.2a",
        whole=(
            r"(?:return|put) (?:all(?: other)?|each(?: other)?|an?|one|two|the) (?:"
            + _X
            + r" )?cards?"
            r" (?:you own )?exiled with (?:this|it)(?: [a-z]+)?(?: at random)? (?:to|into) (?:your|"
            + _OWNERS[3:-1]
            + r") hands?\.",
            r"return this(?: [a-z]+)? and the exiled card to (?:their owner's hand|their owners' hands)\.",
            r"return the exiled cards? to (?:its owner's hand|their owners' hands)\.",
        ),
    ),
    Dummy(
        "put-exiled-with-this-into-graveyard",
        "the cards this object exiled (linked abilities: only the cards exiled by its own ability), all"
        " of them or as many as stated, are put from exile into their owners' graveyards",
        "607.2a",
        whole=(
            r"(?:return|put) (?:all(?: other)?|each(?: other)?|an?|one|two|the) (?:"
            + _X
            + r" )?cards?"
            r" (?:you own )?exiled with (?:this|it)(?: [a-z]+)? (?:to|into) "
            + _OWNERS
            + r" graveyards?\.",
        ),
    ),
    # -- Onto the battlefield ----------------------------------------------------
    Dummy(
        "put-graveyard-card-under-your-control",
        "a target card of the stated kind in the graveyard named (that player's, the defending"
        " player's, any; one target per opponent where it says so) is put onto the battlefield under"
        " your control, tapped or attacking where stated; a card its player chooses, where it says so,"
        " isn't targeted"
        " (related: move-described-target)",
        "110.2a",
        whole=(
            r"(?:for each opponent, (?:you may )?)?put (?:up to one )?target "
            + _X
            + r" from (?:that player's|defending player's|target opponent's|a|your) graveyard onto the"
            r" battlefield (?:tapped )?under your control(?: tapped and attacking)?\.",
            r"put target "
            + _X
            + r" with mana value x from an opponent's graveyard onto the battlefield tapped under your control\.",
            r"target opponent puts an? "
            + _X
            + r" card of their choice from their graveyard onto the battlefield under your control\.",
        ),
    ),
    Dummy(
        "put-card-from-hand-or-graveyard-onto-battlefield",
        "you choose, as this resolves, a card of the stated kind in your hand or your graveyard (either"
        " zone, or the hand alone with an unusual restriction, or one of each of two kinds) and put it"
        " onto the battlefield, tapped where stated; no target",
        "110.2a",
        whole=(
            r"put an? "
            + _X
            + r" card from your hand or graveyard onto the battlefield(?: tapped)?\.",
            r"put an? "
            + _X
            + r" card from your hand that shares a creature type with each creature tapped this way onto the"
            r" battlefield\.",
            r"put an? [a-z]+ card and/or an? [a-z]+ card from your hand onto the battlefield(?: tapped)?\.",
            r"put up to "
            + _N
            + r" [a-z ]+ cards from your hand and/or graveyard onto the battlefield(?: tapped)?\.",
        ),
    ),
    Dummy(
        "put-aura-or-equipment-onto-battlefield-attached",
        "Aura or Equipment cards (one you choose in your hand or graveyard, a target in a graveyard,"
        " any number, or all) are put onto the battlefield attached to the object the words name; an"
        " Aura that can't legally enchant it stays where it is (CR 303.4i), and with nothing named"
        " you choose what each Aura enchants as it enters (only a creature, where it says so)",
        "303.4f",
        whole=(
            r"put an? (?:aura|equipment|aura or equipment) card from your hand(?: or graveyard)? onto the battlefield"
            r" attached to (?:this|it|that creature|[a-z ]+ you control)\.",
            r"put target (?:aura|equipment|aura or equipment) card from (?:a|your) graveyard onto the battlefield"
            r" under your control attached to (?:this|it|an? creature you control)\.",
            r"return (?:any number of(?: target)?|each) (?:aura|equipment|aura and/or equipment) cards?"
            r"(?: that were attached to it)? from your graveyard to the battlefield"
            r"(?: attached to (?:enchanted creature|target creature|creatures you control|this|it))?\.",
            r"put onto the battlefield attached to it any number of aura cards that could enchant it from your"
            r" graveyard and/or hand\.",
            r"only creatures can be enchanted this way\.",
        ),
    ),
    # -- Shuffling into a library --------------------------------------------------
    Dummy(
        "shuffle-target-graveyard-cards-into-library",
        "target cards in a graveyard (as many as stated, or every card of the stated kind in the target"
        " player's graveyard) are shuffled into their owner's library; the library is shuffled even if"
        " none of them is left to shuffle in (CR 701.24c-d)"
        " (related: shuffle-graveyard-into-library)",
        "701.24d",
        whole=(
            r"target player shuffles "
            + _UP_TO
            + r" target cards from their graveyard into their library\.",
            r"shuffle "
            + _UP_TO
            + r" target (?:[a-z ]+ )?cards from your graveyard into your library\.",
            r"shuffle all "
            + _X
            + r" cards from target player's graveyard into that player's library\.",
            r"choose (?:two|three|four) cards in each graveyard\. their owners shuffle those cards into their"
            r" libraries\.",
        ),
    ),
    Dummy(
        "shuffle-permanent-into-owners-library",
        "the permanent named (a target with a restriction, the enchanted creature, this) is shuffled"
        " into its owner's library, whether you or its owner does it; anything its owner draws comes"
        " after"
        " (related: move-described-target)",
        "701.24c",
        whole=(
            r"shuffle (?:enchanted (?:creature|permanent|land|artifact)|target "
            + _X
            + r") into its owner's library\.",
            r"its owner shuffles (?:him|her|it|them|this) into their library(?: and draws "
            + _N
            + r" cards)?\.",
            r"the owner of (?:up to one )?target "
            + _X
            + r" (?:draws "
            + _N
            + r" cards, then )?shuffles (?:it|that creature|that permanent) into their library\.",
        ),
    ),
    # -- Returning permanents to hands ---------------------------------------------
    Dummy(
        "return-permanent-you-control-of-stated-kind",
        "you (or the player named) return a permanent they control of the stated colours or kind to its"
        " owner's hand: chosen as this resolves, not targeted, and it can be the source itself if it"
        " fits",
        "608.2d",
        whole=(
            r"return an? (?:white|blue|black|red|green) or (?:white|blue|black|red|green)"
            r" (?:creature|enchantment|artifact|permanent) you control to its owner's hand\.",
            r"return another permanent you control that shares a (?:permanent|card) type with it to its owner's hand\.",
            r"(?:they return|each foe returns|that player returns) an? [a-z]+ they control to its owner's hand\.",
        ),
    ),
    Dummy(
        "return-all-described-to-hands",
        "every object the words describe (each permanent that isn't of the named types, all but the"
        " named types, all of a chosen colour, all that a player owns, creature cards in graveyards as"
        " well) is returned to its owner's hand at once; no targets",
        "400.3",
        whole=(
            r"return all " + _X + r" to their owners' hands(?: except for [^.]+)?\.",
            r"return each " + _X + r" to its owner's hand\.",
            r"return all [a-z]+ target player owns to their hand\.",
        ),
    ),
)

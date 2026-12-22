"""Family N1: zone moves the grammar can't read (reading-gap pack 1).

Kinds for sentences that return, exile, put, destroy, sacrifice, shuffle,
search, mill, draw or discard objects described in a way the target and
filter grammar doesn't cover, grouped by the rule they need. They are matched
against the stretch's own words (``dummies.whole``): lower case, "this" for
the card's name, the "you may" before a sentence left to the reader's glue.
"""

from __future__ import annotations

from ..dummies import COST, Dummy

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
#: A plain target the grammar reads by itself.
_PLAIN = r"(?:nonland permanent|creature|artifact|permanent|land|enchantment|planeswalker|creature you control)"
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
    # -- Destroying and exiling groups ---------------------------------------------
    Dummy(
        "destroy-all-described",
        "every permanent the words describe is destroyed at once, without targeting: all but the named"
        " types or commanders, the Auras and Equipment attached to the object or player named, the"
        " creatures of a colour or type you choose as this resolves, those with a property the filter"
        " grammar can't state (not all colours, dealt damage this turn, tapped to pay this's cost)",
        "701.8a",
        whole=(
            r"destroy (?:all|each) (?!.*\btokens created with\b)"
            + _X
            + r"(?: except for [^.]+)?\.",
            r"destroy all [^.,]+ you control, all other auras attached to [^.,]+, and all other auras attached to"
            r" [^.,]+\.",
        ),
    ),
    Dummy(
        "exile-all-described",
        "every permanent the words describe is exiled at once, without targeting (this as well, where it"
        " says so): those that aren't legendary, are one or more colours, share a type with something, or"
        " all but the named ones"
        " (related: exile-whole-zone, for cards in hands, graveyards and libraries)",
        "701.13a",
        whole=(
            r"exile (?:all|each) (?!.*\b(?:cards?|graveyards?|tokens? created)\b)" + _X + r"\.",
            r"exile this and each " + _X + r"\.",
            r"exile all creatures except those that "
            + _X
            + r", all artifacts, and all enchantments\.",
            r"exile all artifacts, creatures, and lands from the battlefield, all cards from all graveyards, and"
            r" all cards from all hands\.",
        ),
    ),
    Dummy(
        "exile-whole-zone",
        "every card in the zone named is exiled at once: a player's hand, graveyard or library (or all"
        " but its bottom card), every opponent's, or that of any number of target players; cards of a"
        " kind the words leave out stay",
        "701.13a",
        whole=(
            r"exile all (?:the )?cards from (?:target player's|target opponent's|all opponents'|that player's|your|all)"
            r" (?:hands?|librar(?:y|ies)|graveyards?)(?: and (?:hands?|graveyards?))?(?: face down)?"
            r"(?: other than basic land cards)?\.",
            r"exile all opponents' graveyards\.",
            r"exile any number of target players' graveyards\.",
            r"exile all but the bottom card of (?:target player's|each opponent's|that player's) library\.",
            r"target player exiles all cards from their hand face down\.",
        ),
    ),
    Dummy(
        "remove-objects-made-with-this",
        "the tokens created with this, or the permanent put onto the battlefield with this (linked"
        " abilities: only those its own ability made), are exiled or destroyed",
        "607.2c",
        whole=(
            r"(?:exile|destroy) all (?:other )?tokens created with (?:this|it)\.",
            r"exile the token\.",
            r"exile the (?:creature|permanent|artifact|land) put onto the battlefield with this\.",
        ),
    ),
    # -- Unusual sets of targets -----------------------------------------------------
    Dummy(
        "exile-targets-on-battlefield-or-in-graveyards",
        "one set of targets that may mix permanents of the stated kind on the battlefield and cards in"
        " graveyards, up to the stated number altogether (or up to one of each), is exiled",
        "115.2",
        whole=(
            r"exile up to "
            + _N
            + r" (?:other )?target [a-z]+ from the battlefield (?:and/)?or [a-z]+ cards? from (?:a graveyard|graveyards)\.",
            r"exile up to one target [a-z ]+ and up to one target [a-z ]+ card from a graveyard\.",
        ),
    ),
    Dummy(
        "targets-controlled-by-different-players",
        "the targets must each be controlled by a different player: no two of the chosen objects may"
        " have the same controller, both as they are chosen and as this resolves; they are exiled,"
        " destroyed or chosen as stated, until this leaves the battlefield where it says so",
        "601.2c",
        whole=(
            r"(?:exile|destroy|choose) "
            + _UP_TO
            + r" (?:other )?target "
            + _X
            + r" (?:controlled by different players|with different controllers)"
            r"(?: until this leaves the battlefield)?\.",
        ),
    ),
    Dummy(
        "one-target-for-each-player",
        "for each opponent (or player, or as many of them as you like), one target that player controls,"
        " or up to one, chosen as this is put on the stack; the instruction (destroy, exile, tap, goad,"
        " choose) acts on all of them; an exile may last until this leaves the battlefield (CR 610.3)",
        "601.2c",
        whole=(
            r"for (?:each player|each opponent|any number of opponents), (?:destroy|exile|tap|goad|choose)"
            r" (?:up to one )?(?:other )?target "
            + _X
            + r" (?:that player controls|that opponent controls|they control)(?: with (?:an even|an odd) mana value"
            r"| with an? [a-z]+ counter on it)?(?: until this(?: [a-z]+)? leaves the battlefield)?\.",
            r"for each player, choose up to one (?:other )?target "
            + _X
            + r" in that player's graveyard\.",
        ),
    ),
    Dummy(
        "several-target-players-each",
        "the stated number of target players (two, up to two, any number of target opponents, any number"
        " of target players other than the one named) each do what the instruction says"
        " (related: any-number-of-target-players)",
        "601.2c",
        whole=(
            r"(?:up to )?(?:two|three) target (?:players|opponents) each " + _X + r"\.",
            r"any number of target opponents each " + _X + r"\.",
            r"any number of target players other than that player each draw cards equal to [^.,]+\.",
        ),
    ),
    # -- Hand size, conditional replacements of one's own instruction ------------------
    Dummy(
        "maximum-hand-size-set",
        "the named player's maximum hand size is set to the stated number (eight to twenty, a count, or"
        " seven minus a count) while this applies"
        " (related: maximum-hand-size-change)",
        "402.2",
        whole=(
            r"your maximum hand size is (?:six|seven|eight|nine|ten|eleven|twelve|thirteen|fifteen|twenty)\.",
            r"the chosen player's maximum hand size is (?:one|two|three|four|five|six|eight|ten)\.",
            r"your maximum hand size is equal to the number of [^.,]+\.",
            r"as long as [^.,]+, each opponent's maximum hand size is equal to seven minus the number of [^.,]+\.",
        ),
    ),
    # -- Searching other players' zones -------------------------------------------------
    Dummy(
        "search-players-library-and-exile",
        "you search the named player's library for as many cards as stated (any cards, or of a kind) and"
        " exile them, face down where it says so; that player then shuffles",
        "701.23a",
        whole=(
            COST
            + r"(?:for each player, )?search (?:target player's|target opponent's|that player's) library for"
            r" (?:an?|(?:up to )?"
            + _N
            + r") (?:"
            + _X
            + r" )?cards?(?:, where x is [^.,]+,)?(?: and exile (?:it|them)|, exile them)(?: face down)?"
            r"(?:, then (?:that|the) player shuffles)?\.(?: then that player shuffles\.)?",
        ),
    ),
    Dummy(
        "search-opponents-library-onto-battlefield",
        "you search the named player's library for a card of the stated kind (or, for each permanent"
        " named, one with its name) and put it onto the battlefield under your control; that player"
        " then shuffles",
        "701.23a",
        whole=(
            r"search (?:target opponent's|target player's|that player's) library for an? [^.:\"]+? card(?: with the same"
            r" name)?(?: and|\.) put (?:that card|it) onto the battlefield under your control\."
            r"(?: then that player shuffles\.)?",
            r"for each "
            + _X
            + r", search that player's library for a card with the same name as that permanent\."
            r" put those cards onto the battlefield under your control, then that player shuffles\.",
        ),
    ),
    Dummy(
        "exile-same-name-from-graveyard-hand-and-library",
        "you search the named player's graveyard, hand and library for the cards with a given name (the"
        " chosen name, or that of the object named) and exile them: any number of them, all of them, or"
        " up to the stated number, though a card in a hidden zone needn't be found (CR 701.23b); that"
        " player then shuffles; what comes after may count the cards exiled from the hand",
        "701.23a",
        whole=(
            r"(?:choose target card in a graveyard other than a basic land card\. |choose an? (?:[a-z]+ )?card name"
            r"(?: other than a basic land card name)?\. |if there are four or more card types among cards in your"
            r" graveyard, )?"
            r"search (?:its owner's|its controller's|target opponent's|target player's|that player's) graveyard, hand,"
            r" and library for (?:any number of|all|up to four) cards with (?:that name|the chosen name|the same name as"
            r" (?:that|the) [a-z ]+?)(?: and exile them|, exile those cards, then that player shuffles)\."
            r"(?: then that player shuffles\.| that player shuffles, then creates [^.,]+ for each card exiled from their"
            r" hand this way\.)?",
            r"(?:exile all cards from target player's graveyard other than basic land cards\. )?for each card exiled this"
            r" way, search that player's library for all cards with the same name as that card and exile them\."
            r"(?: then that player shuffles\.)?",
        ),
    ),
    Dummy(
        "replace-hand-by-search",
        "the target opponent puts the cards from their hand on top of their library; you search that"
        " library for as many cards, which become that player's hand, and the library is shuffled",
        "701.23a",
        whole=(
            COST
            + r"target opponent puts the cards from their hand on top of their library\. search that player's library"
            r" for that many cards\. (?:the|that) player puts those cards into their hand, then shuffles\.",
            r"search that player's library for that many cards\.",
            r"(?:the|that) player puts those cards into their hand, then shuffles\.",
        ),
    ),
    Dummy(
        "search-library-into-graveyard",
        "you search the target player's library for up to the stated number of cards of the kind named"
        " and put them into that player's graveyard; that player then shuffles",
        "701.23a",
        whole=(
            r"search (?:target player's|target opponent's) library for up to "
            + _N
            + r" [^.:\"]+? and put them into (?:that player's|their) graveyard\.(?: then (?:the|that) player shuffles\.)?",
        ),
    ),
    # -- Splitting cards between zones ----------------------------------------------------
    Dummy(
        "split-found-cards",
        "the cards just found, chosen or revealed are split: you put the stated number of them (or the"
        " chosen ones) in the first place named and the rest in the second (hand, graveyard,"
        " battlefield, library)",
        "608.2d",
        whole=(
            r"put (?:one|two)(?: of them)? into your hand and the (?:other|rest) into your graveyard\.",
            r"put (?:one|two)(?: of them)? onto the battlefield(?: tapped)? and the (?:other|rest) into your hand"
            r"(?:, then shuffle)?\.",
            r"put the chosen cards? into your (?:graveyard|hand) and the (?:rest|other) (?:into your (?:hand|graveyard)|onto the"
            r" battlefield(?: tapped)?)(?:, then shuffle)?\.",
            r"shuffle the chosen cards into your library and put the rest (?:into your hand|onto the battlefield)\.",
        ),
    ),
    Dummy(
        "look-and-separate-into-piles",
        "the named player looks at (or reveals, or exiles) the stated cards and separates them into two"
        " piles, one face down and one face up where it says so; a player who isn't shown a face-down"
        " pile can't look at it (CR 700.3)"
        " (related: separate-into-piles, for piles of permanents)",
        "700.3",
        whole=(
            r"(?:look at|reveal|they look at|target opponent looks at|an opponent looks at) the top (?:"
            + _N
            + r"|x plus one) cards of your library and separates? them into (?:two(?: face-down)? piles|a face-down pile"
            r" and a face-up pile)\.",
            r"exile (?:up to )?" + _N + r" target " + _X + r" and separate them into two piles\.",
            r"an opponent separates those cards into two piles\.",
            r"separate all " + _X + r" into two piles\.",
            r"exile the top "
            + _N
            + r" cards of your library in a face-down pile, then exile the top "
            + _N
            + r" cards of your library in (?:another face-down|a face-up) pile\.",
        ),
    ),
    Dummy(
        "choose-between-piles",
        "the named player chooses one of the piles just made (turning it face up where it says so), and"
        " each pile's cards go where stated: one pile into your hand and the other into your graveyard,"
        " one exiled and the other onto the battlefield",
        "700.3",
        whole=(
            r"(?:put (?:one|that) pile into your hand and the other (?:into your graveyard|on the bottom of your library"
            r" in any order))\.",
            r"an opponent chooses one of (?:those|the) piles\.",
            r"look at the cards in each pile, then turn a pile of your choice face up\.",
            r"exile the pile of an opponent's choice and return the other to the battlefield\.",
            r"exile one of those piles\.",
            r"search the other pile for a card, put it into your hand, then shuffle the rest of that pile into your"
            r" library\.",
            r"put all cards from the pile of your choice onto the battlefield under your control and the rest into their"
            r" owners' graveyards\.",
        ),
    ),
    # -- More unusual sets of objects -------------------------------------------------------
    Dummy(
        "return-any-number-described",
        "any number of (or X, two, that many) objects of the kind the words describe - cards in your"
        " graveyard, targeted where it says so, with a limit on the set as a whole (total mana value or"
        " power, different names, a shared type, one of each colour), or permanents of a type of your"
        " choice - are returned to the battlefield or to a hand"
        " (related: return-up-to-described)",
        "115.1",
        whole=(
            r"return (?:any number of(?: other)?(?: target)?|x target|two target|three target|that many) "
            + _X
            + r" from your graveyard to (?:the battlefield|your hand)(?: tapped)?(?:, where x is [^.]+)?\.",
            r"return (?:any number of|x) target "
            + _X
            + r" to their (?:owner's hand|owners' hands)\.",
            r"for each color, return up to one target (?:[a-z]+ )?card of that color from your graveyard to your hand\.",
        ),
    ),
    Dummy(
        "exile-targets-from-one-graveyard",
        "exactly the stated number of target cards, all in the same graveyard, are exiled"
        " (related: targets-from-single-graveyard, for up to that many)",
        "601.2c",
        whole=(r"exile " + _N + r" target (?:[a-z ]+ )?cards from a single graveyard\.",),
    ),
    Dummy(
        "exile-until-event",
        "the permanent(s) named, targeted or not, are exiled until the stated event (this leaves the"
        " battlefield, another target leaves it, an opponent becomes the monarch); right after it they"
        " return, and if it has already happened nothing is exiled (CR 610.3a)",
        "610.3",
        whole=(
            r"exile (?!target "
            + _PLAIN
            + r" until this)(?:up to one |any number of )?(?:other )?(?:target )?"
            + _X
            + r" until (?:(?:this|it|target "
            + _X
            + r")(?: [a-z]+)? leaves the battlefield|an opponent becomes the monarch)\.",
        ),
    ),
    Dummy(
        "exile-up-to-described",
        "up to the stated number of targets the words describe are exiled (permanents that are one or"
        " more colours, cards in the graveyard named, one of each of several kinds, X as the words"
        " define it)"
        " (related: destroy-up-to-described)",
        "115.1",
        whole=(
            r"exile (?!up to one target "
            + _PLAIN
            + r"\.)(?:up to (?:"
            + _N[3:-1]
            + r"|that many|twice x)|any number of|x|two|three) (?:other )?target (?!.*\bsingle graveyard\b)"
            + _X
            + r"(?:, where x is [^.]+)?\.",
        ),
    ),
    Dummy(
        "exile-chosen-graveyard-cards",
        "without targeting: one card of the stated kind from each graveyard, up to one from the"
        " graveyard named, or a graveyard's bottom card, is exiled; you choose as this resolves",
        "608.2d",
        whole=(
            r"exile (?:an?|up to one) "
            + _X
            + r" card from (?:each|that player's|an opponent's) graveyard\.",
            r"exile the (?:bottom|top) card of (?:target player's|your|each opponent's) graveyard\.",
        ),
    ),
    Dummy(
        "this-and-another-move-together",
        "this (or the enchanted creature, or a target) and the other objects named move at the same"
        " time to the same place: exile, their owners' hands, or the battlefield",
        "608.2f",
        whole=(
            r"(?:exile|return) this and (?:up to one (?:other )?|another )?target "
            + _X
            + r"(?: to (?:their owner's hand|their owners' hands|the battlefield(?: tapped)?))?\.",
            r"return enchanted (?:creature|permanent) and (?:this|all "
            + _X
            + r") to their owners' hands\.",
            r"return another target " + _X + r" and all " + _X + r" to their owner's hand\.",
        ),
    ),
    # -- Returning to the battlefield in a stated form or at a stated time ------------------
    Dummy(
        "return-in-stated-form",
        "the card returns to the battlefield flipped, face down (or face up, your choice), or"
        " transformed: with its back face up, and attached to the target the words name where it says"
        " so; a card without that form stays where it is (CR 712.14a)",
        "110.5b",
        whole=(
            r"return (?:it|this(?: from your graveyard)?) to the battlefield (?:flipped|face up or face down"
            r"|under your control face down and tapped)\.",
            r"return (?:it|this) to the battlefield transformed under your control attached to target "
            + _X
            + r"\.",
        ),
    ),
    Dummy(
        "return-at-players-next-step",
        "the card returns to the battlefield, under the stated player's control and tapped where it says"
        " so, at the beginning of that player's next upkeep or end step (or the next end step): a delayed"
        " trigger that follows that one card",
        "603.7",
        whole=(
            r"return (?:it|this|that card|the first card) to the battlefield (?:tapped )?under (?:its owner's|that"
            r" player's|your) control at the beginning of (?:their|that player's|the) next (?:upkeep|end step)\.",
        ),
    ),
    Dummy(
        "move-this-from-stated-zone",
        "an ability that functions in the zone it moves this card from: from the command zone, your"
        " graveyard, or your graveyard or exile, this card goes onto the battlefield (tapped where"
        " stated) or on top of your library",
        "113.6m",
        whole=(
            r"put this onto the battlefield from the command zone\.",
            r"return this from your graveyard or from exile to the battlefield(?: tapped)?\.",
            r"put this from your graveyard on (?:top|the bottom) of your library\.",
        ),
    ),
    Dummy(
        "return-target-when-it-dies-this-turn",
        "a delayed trigger set up for the rest of the turn on one target creature: when it dies (or is"
        " put into your graveyard) this turn, that card returns to the battlefield, under your control"
        " where stated",
        "603.7c",
        whole=(
            COST
            + r"when target creature(?: other than this(?: [a-z]+)?)? (?:dies|is put into your graveyard) this turn, return"
            r" that card to the battlefield(?: under your control)?\.",
        ),
    ),
    # -- Libraries: tops, bottoms, hands --------------------------------------------------------
    Dummy(
        "put-described-on-library",
        "the objects named (two targets, every permanent of a kind, target cards of a kind in a"
        " graveyard, the card just looked at) are put on the top or the bottom of their owners'"
        " libraries; an owner of two or more arranges them, unless the words let you",
        "401.4",
        whole=(
            r"put (?!target "
            + _PLAIN
            + r" on )(?:target|two target|three target|all|each|any number of target|up to "
            + _N
            + r" target (?!cards\b)) "
            + _X
            + r" on (?:top|the bottom) of (?:its owner's library|their owner's library|their owners' libraries"
            r"|their library in any order)\.",
            r"put that card on (?:top|the bottom) of (?:that player's|its owner's) library\.",
            r"put the top card of your graveyard on the bottom of your library\.",
        ),
    ),
    Dummy(
        "put-this-and-others-on-library-then-shuffle",
        "this and the creatures named (a target, those it blocks or is blocked by) are put on top of"
        " their owners' libraries, then each of those players shuffles",
        "701.24c",
        whole=(
            r"put this and (?:each|target) "
            + _X
            + r" on top of their owners' libraries, then those players shuffle(?: their libraries)?\.",
        ),
    ),
    Dummy(
        "player-puts-hand-cards-on-library",
        "the named player(s) choose the stated number of cards in their hand (or take all of them) and"
        " put them on the top or the bottom of their library, in the order they like",
        "401.4",
        whole=(
            r"(?:"
            + _PLAYER[3:-1]
            + r") puts? (?:an?|two|three|the|any number of) cards? (?:from|in) (?:their|your) hand on (?:top|the bottom) of"
            r" (?:their|your) library(?: in any order)?\.",
            r"target player chooses (?:two|three) cards from their hand and puts them on top of their library in any"
            r" order\.",
        ),
    ),
    Dummy(
        "bring-card-from-outside-the-game",
        "you choose a card (or up to the stated number) you own from outside the game - your sideboard, in"
        " a tournament - and put it into your hand or on top of your library, or shuffle the cards into"
        " your library",
        "400.11b",
        whole=(
            r"put a card you own from outside the game (?:into your hand|on top of your library)\.",
            r"shuffle up to " + _N + r" cards you own from outside the game into your library\.",
        ),
    ),
)

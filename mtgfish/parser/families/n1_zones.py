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

#: The controller of a target or enchanted permanent sacrifices, and what follows.
_CONTROLLER_SACRIFICES = (
    r"(?:the controller of target "
    + _X
    + r"|(?:enchanted|target) "
    + _X
    + r"'s controller) sacrifices (?:it|an? [a-z ]+ of their choice)"
    r"(?:,? (?:then that player|and you) (?:creates? (?:a|two|three) [^.\"]+? tokens?(?: with [a-z]+)?|loses? \d life))?\."
)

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
            r"return enchanted (?:creature|permanent) and (?:this(?: aura)?|all "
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
    # -- Going through a library ------------------------------------------------------------------
    Dummy(
        "exile-until",
        "the player exiles cards from the top of their library until they exile a card of the kind named"
        " (or as many, or as much total mana value, as named); what is done with the exiled cards is"
        " read apart"
        " (related: reveal-until)",
        "701.13a",
        whole=(
            r"(?:(?:"
            + _PLAYER[3:-1]
            + r"|that spell's controller) )?exiles? cards from the top of (?:your|their) library until (?:you|they) (?:have )?exiled?"
            r" (?:an?|x|two|three|cards with total) " + _X + r"(?:, where x is [^.]+)?\.",
        ),
    ),
    Dummy(
        "reveal-until-into-graveyard",
        "the player reveals cards from the top of their library until the stated number of cards of the"
        " kind named are revealed; all the revealed cards are put into their graveyard, in this sentence"
        " or a later one"
        " (related: reveal-until)",
        "701.20a",
        whole=(
            r"(?:"
            + _PLAYER[3:-1]
            + r") reveals? cards from the top of their library until (?:they reveal (?:an?|x|two|three|four) [a-z]+ cards?"
            r"|(?:two|three|four|x) [a-z]+ cards are revealed)(?:, then puts (?:those cards|all cards revealed this way)"
            r" into their graveyard)?\.",
            r"that player puts (?:all cards revealed this way|the revealed cards) into their graveyard\.",
        ),
    ),
    Dummy(
        "exile-from-library-described",
        "the stated number of cards (that many, X, one for each opponent) are exiled from the top or the"
        " bottom of the library named - yours, each opponent's, the player's the ability is about - face"
        " down where it says so (CR 406.3)",
        "701.13a",
        whole=(
            r"exile the (?:top|bottom) (?:card|(?:"
            + _N[3:-1]
            + r") cards) of (?:each opponent's|each player's|target opponent's|target player's|each of those opponents'|their)"
            r" (?:library|libraries)(?: face down)?(?:, where x is [^.]+)?\.",
            r"exile that many cards from the (?:top|bottom) of (?:your|their) library\.",
            r"exile a card from the top of your library face down for each opponent you have\.",
        ),
    ),
    Dummy(
        "play-exiled-cards-for-duration",
        "the named player may play (or cast) the cards just exiled for as long as they stay exiled, or"
        " until the stated time, looking at face-down ones and spending mana as though it were of any"
        " type where it says so; timing rules and costs still apply"
        " (related: play-from-exile-with-this)",
        "601.3",
        whole=(
            r"(?:for each of those cards, )?(?:(?:you|they|its owner|that player) may )?(?:look at and )?(?:play|cast)"
            r" (?:those cards|that card|it|them|up to two of those cards|spells from among those cards)"
            r" (?:for as long as (?:they remain|it remains) exiled|until the end of (?:your|their) next turn"
            r"|until your next end step|for as long as you control this)"
            r"(?:, and (?:you may spend mana as though it were mana of any color to cast"
            r"|mana of any type can be spent to cast) (?:them|it|that spell|those spells))?\.",
        ),
    ),
    # -- Cards leaving the stack, and cards that can't move ---------------------------------------
    Dummy(
        "exile-instead-of-graveyard-as-it-resolves",
        "the spell the trigger is about goes to exile, not its owner's graveyard, as the last part of its"
        " resolution, with the stated counter on it where it says so; if it is countered or leaves the"
        " stack another way nothing changes",
        "608.2n",
        whole=(
            r"exile (?:it|that card|that spell)(?: with an? [a-z]+ counter on it)? instead of putting it into"
            r" (?:a|your|its owner's) graveyard as it resolves\.",
        ),
    ),
    Dummy(
        "cards-cant-enter-the-battlefield",
        "objects of the stated kind (lands, or creature or permanent cards in graveyards or libraries)"
        " can't enter the battlefield: whatever would put one there leaves it where it is, and a"
        " resolving spell goes to the graveyard (CR 608.3e)",
        "101.2",
        whole=(
            r"(?:(?:nonland )?(?:permanent|creature|artifact) cards in graveyards(?: and libraries)?|lands|creatures|artifacts)"
            r" can't enter the battlefield\.",
        ),
    ),
    Dummy(
        "library-searches-limited",
        "your opponents can't search libraries (any shuffle they are told to do still happens), or, when"
        " an opponent would search a library, they look through only the top four cards of it instead"
        " (CR 614.1a)"
        " (related: players-cant-search-libraries)",
        "101.2",
        whole=(
            r"your opponents can't search libraries\.",
            r"if an opponent would search a library, that player searches the top (?:four|three|five) cards of that library"
            r" instead\.",
        ),
    ),
    Dummy(
        "reveal-drawn-card",
        "the named player reveals the first card they draw each turn (or each card they draw) as it is"
        " drawn, by choice where it says so (CR 121.9); a linked trigger asks what was revealed this way",
        "603.11",
        whole=(
            r"(?:you may )?reveal the first card you draw (?:each turn|on each of your turns)(?: as you draw it)?\.",
            r"the chosen player reveals each card they draw\.",
        ),
    ),
    # -- Triggers of cards that are not on the battlefield ------------------------------------------
    Dummy(
        "cycled-spell-trigger",
        "an instant or sorcery with a trigger for being cycled: when you discard this card to pay for its"
        " cycling, the ability triggers from the graveyard (or wherever the card went) and, as it"
        " resolves, does the one simple thing stated, by choice where it says so",
        "702.29c",
        whole=(
            r"when you cycle this card, (?:you may )?(?:"
            r"(?:have )?it deals? \d+ damage to (?:each creature|target creature|any target)"
            r"|(?:have )?target creature (?:gains?|gets?) [^.,]+ until end of turn"
            r"|all creatures get [^.,]+ until end of turn"
            r"|each opponent mills (?:two|three|four|five) cards"
            r"|destroy all (?:artifacts and enchantments|lands|creatures)"
            r"|gain \d+ life|tap target creature"
            r"|put (?:a|two|three|four) \+1/\+1 counters? on target creature"
            r"|counter target spell unless its controller pays \{\d\}"
            r"|create an? \d/\d [a-z]+ [a-z]+ creature token"
            r"|pay \{x\}\. if you do, create x \d/\d [a-z]+ [a-z]+ creature tokens"
            r"|exile up to two target attacking creatures"
            r"|return two target permanents to their owners' hands"
            r"|prevent the next \d damage that would be dealt to any target this turn"
            r"|target player discards (?:two|three) cards at random)\.",
        ),
    ),
    Dummy(
        "haunted-creature-dies-trigger",
        "haunt on an instant or sorcery: this card is in exile, and when the creature it haunts dies, its"
        " effect happens again - the stated player discards, you gain life for each player, or the"
        " stated creature is destroyed and you create a Spirit",
        "702.55c",
        whole=(
            r"when the creature this card haunts dies, (?:target player discards a card|you gain 1 life for each player"
            r"|destroy target nonwhite, nonblack creature\. create a 1/1 white spirit creature token with flying)\.",
        ),
    ),
    # -- Sacrifices, discards, and the ways out of them --------------------------------------------
    Dummy(
        "controller-sacrifices-named-permanent",
        "the controller of the permanent named (a target, or the one this Aura enchants or enchanted)"
        " sacrifices that permanent, or one of their choice of the stated kind; the token made or life"
        " lost after it goes to the player the words name"
        " (related: player-moves-own-objects)",
        "701.21a",
        whole=(
            r"(?:when this aura leaves the battlefield, |at the beginning of your upkeep, |-\d: )?"
            + _CONTROLLER_SACRIFICES,
        ),
    ),
    Dummy(
        "instruction-unless-player-acts",
        "the stated thing (a sacrifice, a discard, a return, a card drawn) happens unless the player"
        " named - each affected player for themselves, any player, a target opponent - pays the stated"
        " mana or life or does the stated thing as this resolves"
        " (related: damage-unless-punisher, unless-pays-described-amount)",
        "118.12a",
        whole=(
            r"(?:when this [a-z]+ enters, )?each opponent (?:sacrifices an? [a-z ]+? of their choice|discards (?:a card|two cards))"
            r" unless they (?:pay \{\d\}|discard an? (?:[a-z]+ )?card)\.",
            r"for each [a-z]+, (?:its controller sacrifices (?:it|a permanent of their choice)|return it to its owner's hand)"
            r" unless (?:they pay|that player pays) (?:x life|\{\d\})\.",
            r"(?:sacrifice this|return two target creature cards from your graveyard to your hand) unless any player pays"
            r" \{(?:\d|x)\}\.",
            r"unless you pay (?:\{[^}]+\})+, tap this(?: [a-z]+)? and sacrifice a land of an opponent's choice\.",
            r"draw a card unless target opponent sacrifices a creature of their choice or pays 3 life\.",
            r"(?:destroy target [a-z]+|return that card to your hand) unless (?:its controller|target opponent) has this"
            r"(?: [a-z]+)? deal \d damage to them\.",
            r"that player returns a permanent they control to its owner's hand unless they pay \d life\.",
        ),
    ),
    Dummy(
        "sacrifice-described",
        "you, or the players named, sacrifice as many permanents as the words say: any number, that many"
        " (the damage dealt), half of a kind, two for a player with the most lands, or one of a stated"
        " kind; each player chooses their own"
        " (related: player-moves-own-objects)",
        "701.21a",
        whole=(
            r"sacrifice (?:that many|any number of|half the) "
            + _X
            + r"(?:, rounded (?:up|down))?\.",
            r"sacrifice an? (?:permanent|creature) that's " + _X + r"\.",
            r"that source's controller sacrifices that many permanents of their choice\.",
            r"each (?:player|opponent) who controls the most [a-z]+ sacrifices (?:an?|two|three) [a-z]+ of their choice\.",
            r"their controllers sacrifice them\.",
        ),
    ),
    Dummy(
        "defending-player-moves-own-permanents",
        "the player this creature is attacking (or, if it attacks a planeswalker or battle, that"
        " object's controller or protector) exiles or sacrifices the stated permanents of their own,"
        " which they choose"
        " (related: player-moves-own-objects)",
        "508.5",
        whole=(
            r"defending player (?:exiles|sacrifices) (?!an? (?:creature|permanent|land|artifact)(?: of their choice)?\.)(?:an?|two|three) "
            + _X
            + r"\.",
        ),
    ),
    Dummy(
        "discard-described",
        "the player named (the enchanted one, or the opponent the trigger is about, where it says so)"
        " discards as many cards as the words say: one, any number they choose (of a kind, where stated),"
        " half their hand, all but one, one for each time this was kicked or for each counter they have,"
        " or their whole hand",
        "701.9a",
        whole=(
            r"(?:as this enters, )?discard (?:any number of|one or more|up to (?:x|two|three)) (?:[a-z]+ )?cards\.",
            r"(?:"
            + _PLAYER[3:-1]
            + r"|an opponent) (?:may )?discards? (?:any number of cards|half the cards in their hand, rounded (?:up|down)"
            r"|a card for each (?:time (?:it|this) was kicked|[a-z]+ counter they have))\.",
            r"target player chooses a card in their hand and discards the rest\.",
            r"at the beginning of enchanted player's end step, that player discards their hand\.",
            r"that opponent discards a card\.",
        ),
    ),
    Dummy(
        "discard-chosen-from-shown-cards",
        "the player reveals the stated number of cards from their hand, which they choose (or at random),"
        " or you look at the hand; you then choose the stated number of the cards you have seen, and"
        " those are discarded"
        " (related: choose-discard-from-hand)",
        "701.9b",
        whole=(
            r"target player reveals (?:a card|two cards|three cards|four cards) (?:at random )?from their hand"
            r"(?:, then discards each nonland card revealed this way)?\.",
            r"target (?:player|opponent) reveals a number of cards from their hand equal to [^.]+\.",
            r"you choose two of them\.",
            r"that player discards those cards\.",
            r"(?:whenever this [a-z]+ deals combat damage to a player, )?look at that player's hand and choose a card from it\."
            r" (?:the|that) player discards that card\.",
        ),
    ),
    # -- Named actions and keywords with unusual costs ----------------------------------------------
    Dummy(
        "assimilate",
        "the card named (a target in a graveyard, one just exiled or revealed, or a permanent) is put"
        " onto the battlefield under your control with a +1/+1 counter; it is a Borg artifact creature"
        " and loses its other creature types (the reminder text of a keyword action newer than the"
        " local rules)",
        "110.2a",
        whole=(
            r"(?:for each opponent, )?assimilate (?:up to one )?(?:target |an? |one of the |that )"
            + _X
            + r"\.",
        ),
    ),
    Dummy(
        "meld-pair",
        "if you both own and control this and the other card of its meld pair, exile them, then put them"
        " onto the battlefield as the one permanent named, back faces up and combined; objects that"
        " can't be melded stay in exile (CR 701.42c)",
        "701.42a",
        whole=(
            r"(?:exile them, then )?meld them into [^.]+\.",
            r"at the beginning of your (?:end step|upkeep), if (?:there are four or more land cards in your graveyard and )?"
            r"you both own and control this and an? (?:creature|land) named [^.]+, exile them, then meld them into [^.]+\.",
        ),
    ),
    Dummy(
        "morph-reveal-cost",
        "morph whose cost to turn the permanent face up is revealing a card of the stated colour from"
        " your hand",
        "702.37a",
        whole=(r"morph - reveal an? [a-z]+ card in your hand\.",),
    ),
    Dummy(
        "cumulative-upkeep-action",
        "cumulative upkeep whose cost is an action, or more than mana: at your upkeep put an age counter"
        " on this, then do the stated thing once for each age counter on it or sacrifice this",
        "702.24a",
        whole=(r"cumulative upkeep - (?!pay (?:\{[^}]+\})+\.)[^.]+\.",),
    ),
    Dummy(
        "equip-other-cost",
        "equip whose cost isn't only mana: life, a permanent to sacrifice, or a choice between mana and"
        " an action (a discard, a counter removed); once each turn where it says so",
        "702.6a",
        whole=(
            r"equip - (?:pay|sacrifice|discard|tap|exile|remove) [^.:]+\.(?: activate only once each turn\.)?",
        ),
    ),
    Dummy(
        "forecast-ability",
        "an ability you can activate only from your hand, during your upkeep and once each turn, paying"
        " the cost and revealing this card, which stays revealed until that upkeep ends (CR 702.57b);"
        " its effect is the one stated",
        "702.57a",
        whole=(
            r"forecast - [^.:]*reveal this card from your hand: (?:draw a card|target creature becomes the color or colors of"
            r" your choice until end of turn|whenever target creature deals damage this turn, you gain that much life)\.",
        ),
    ),
    Dummy(
        "case-solve-condition",
        "at the beginning of your end step, if this Case isn't solved and the stated condition holds"
        " (counted over the turn, or over what you control), it becomes solved",
        "719.3a",
        whole=(r"to solve - [^.]+\.",),
    ),
    Dummy(
        "graveyard-trigger-on-spell-card",
        "an instant or sorcery whose triggered ability works while the card is in your graveyard: when"
        " the stated event happens (a sticker put on a creature, a natural 20 rolled, a scry), the card"
        " returns to your hand, or you may exile it to draw a card",
        "113.6m",
        whole=(
            r"when you roll a natural 20, return this card from your graveyard to your hand\.",
            r"whenever you put an? (?:art|name|ability|power and toughness) sticker on a creature, you may return this card"
            r" from your graveyard to your hand\.",
            r"whenever you scry, if you control an? [a-z]+, you may exile this card from your graveyard\. if you do, draw a"
            r" card\.",
        ),
    ),
    # -- Counted mills, draws and clues ------------------------------------------------------------
    Dummy(
        "mill-described-amount",
        "the named player mills a number of cards that is worked out as this resolves: twice or three"
        " times X, as many as a power, a mana value or a number of cards, or some for each thing counted"
        " (related: mill-half-library, mill-more-instead)",
        "701.17a",
        whole=(
            r"(?:(?:"
            + _PLAYER[3:-1]
            + r"|you) )?mills? (?:fourteen|x|(?:twice|three times) (?:x|that many)) cards(?:, where x is [^.]+)?\.",
            r"(?:" + _PLAYER[3:-1] + r") mills? cards equal to " + _X + r"\.",
            r"(?:as this(?: [a-z]+)? enters, )?(?:(?:"
            + _PLAYER[3:-1]
            + r") )?mills? (?:a card|two cards|three cards|four cards) for each "
            + _X
            + r"\.",
        ),
    ),
    Dummy(
        "draw-up-to",
        "each player named may draw up to the stated number of cards, choosing how many as this"
        " resolves; where the words say so, a player gains life for each card they chose not to draw",
        "608.2d",
        whole=(
            r"(?:(?:each player|each opponent|each other player|its controller|you) may )?draw up to (?:two|three) cards\.",
            r"for each card less than (?:two|three) a player draws this way, that player gains \d life\.",
        ),
    ),
    Dummy(
        "investigate-counted-times",
        "you investigate as many times as stated (that many, X as the words define it): you create a Clue"
        " each time",
        "701.16a",
        whole=(r"(?:you )?investigate (?:that many times|x times, where x is [^.]+)\.",),
    ),
    Dummy(
        "catch-up-with-the-leader",
        "each player with fewer cards in hand (or lands) than the player with the most works out the"
        " difference once, as this applies, and draws that many cards, or searches their library for up"
        " to that many basic lands and puts them onto the battlefield tapped",
        "608.2h",
        whole=(
            r"each player with fewer cards in hand than the player with the most cards in hand draws cards equal to the"
            r" difference\.",
            r"each player who controls fewer lands than the player who controls the most lands searches their library for a"
            r" number of basic land cards less than or equal to the difference, puts those cards onto the battlefield tapped,"
            r" then shuffles\.",
        ),
    ),
    # -- Hidden cards seen by others ------------------------------------------------------------------
    Dummy(
        "look-at-players-hidden-cards",
        "you look at the cards named: the defending player's hand, a random card in a target player's"
        " hand, or a target player's hand and the top card of their library; no one else sees them",
        "701.20e",
        whole=(
            r"(?:you may )?look at defending player's hand\.",
            r"look at a card at random in target player's hand\.",
            r"look at target player's hand, the top card of that player's library, and any face-down creatures they control\.",
        ),
    ),
    Dummy(
        "player-reveals-top-card",
        "each player named reveals the top card of their library, and puts it into their hand where the"
        " words after it say so; the card stays on top otherwise",
        "701.20a",
        whole=(
            r"(?:defending player|each player|each opponent|two target players each|target player|that player) reveals? the top"
            r" card of their library\.",
            r"that player puts (?:it|that card) into their hand\.",
        ),
    ),
    Dummy(
        "each-player-reveals-and-deploys",
        "each player reveals the stated number of cards from the top of their library (counted per"
        " player: the permanents they shuffled in or control), puts the revealed cards of the kinds named"
        " onto the battlefield, all at once per step, and the rest where stated (exile, graveyard, the"
        " bottom of the library)",
        "701.20a",
        whole=(
            r"each player reveals (?:the top (?:five|six) cards of their library|a number of cards from the top of their"
            r" library equal to "
            + _X
            + r"), puts all [a-z]+ cards (?:they )?revealed this way onto the battlefield(?: tapped)?, and (?:exiles the rest"
            r"|puts the rest into their graveyard)\.",
            r"each player shuffles all permanents they own into their library, then reveals that many cards from the top of"
            r" their library\. each player puts all artifact, creature, and land cards revealed this way onto the battlefield,"
            r" then does the same for enchantment cards, then puts all cards revealed this way that weren't put onto the"
            r" battlefield on the bottom of their library\.",
        ),
    ),
    # -- Replacements, swaps and copies ------------------------------------------------------------
    Dummy(
        "cards-to-library-instead-of-graveyard",
        "a card that would go to a graveyard (discarded because of an effect, or any card of the"
        " enchanted player's) goes to the top or the bottom of its owner's library instead, revealed or"
        " by choice where it says so",
        "614.1a",
        whole=(
            r"if an effect causes you to discard a card, discard it, but you may put it on top of your library instead of into"
            r" your graveyard\.",
            r"if a card would be put into enchanted player's graveyard from anywhere, instead that card is revealed and put on"
            r" the bottom of that player's library\.",
        ),
    ),
    Dummy(
        "exchange-hand-with-zone",
        "every card in your hand and every card in the other zone named (graveyard, library) change"
        " places at once; an empty zone counts, and a library is shuffled after where it says so",
        "701.12d",
        whole=(r"exchange your hand and (?:graveyard|library)(?:, then shuffle)?\.",),
    ),
    Dummy(
        "put-same-counters",
        "as many counters of each kind as were just put on the other creature, or are on this, are put on"
        " the permanent named"
        " (related: another-counter-of-each-kind)",
        "122.6",
        whole=(
            r"(?:they )?put the same number and kind of counters on this(?: [a-z]+)?\.",
            r"put the same number of each kind of counter on that creature\.",
        ),
    ),
    Dummy(
        "put-two-kinds-of-counters",
        "the stated +1/+1 counters and keyword counters are put on the permanent named together",
        "122.1",
        whole=(
            r"put (?:a|two|three) \+1/\+1 counters? and an? [a-z ]+? counter on (?:this|that creature|target creature(?: you"
            r" control)?)\.",
        ),
    ),
    Dummy(
        "sacrificed-target-replaced-from-library",
        "the target's controller sacrifices it, then finds a card of the stated kind in their library (by"
        " searching, or by revealing cards until one turns up) and puts it onto the battlefield, then"
        " shuffles the rest",
        "701.21a",
        whole=(
            COST
            + r"target "
            + _X
            + r"'s controller sacrifices it\. (?:that player may search their library for an? [a-z ]+ card"
            r"|if the player does, they reveal cards from the top of their library until they reveal an? "
            + _X
            + r"), put (?:it|that card) onto the battlefield, then shuffle\.",
            r"the controller of target [a-z]+ sacrifices it, then reveals cards from the top of their library until they reveal"
            r" an? [a-z]+ card\. that player puts that card onto the battlefield, then shuffles all other cards revealed this"
            r" way into their library\.",
        ),
    ),
    # -- Lasting effects on zones and on what enters ---------------------------------------------------
    Dummy(
        "cant-be-sacrificed",
        "the permanents named can't be sacrificed - ever, this turn, or because of the abilities named"
        " (your own triggered ones, or your opponents' spells and abilities, which can't make you discard"
        " either where stated): an instruction to does nothing, and a cost that asks for it can't be paid",
        "101.2",
        whole=(
            r"you can't sacrifice (?:those creatures this turn|[a-z]+ tokens)\.",
            r"this (?:artifact |creature )?can't be sacrificed\.",
            r"(?:spells and abilities your opponents control|triggered abilities you control) can't cause you to (?:discard"
            r" cards or )?sacrifice (?:or exile )?(?:permanents|creature tokens you control)\.",
        ),
    ),
    Dummy(
        "others-enter-tapped",
        "the lands or creatures of the player named enter tapped, always or for the rest of this turn",
        "614.1d",
        whole=(
            r"creatures enchanted player controls enter tapped\.",
            r"lands you control enter tapped this turn\.",
        ),
    ),
    Dummy(
        "described-entering-doesnt-trigger",
        "objects of the kinds listed entering the battlefield (or dying, where stated) don't cause any"
        " abilities to trigger, or only not those of your opponents' permanents"
        " (related: entering-doesnt-trigger)",
        "603.6a",
        whole=(
            r"artifacts and creatures entering (?:the battlefield )?don't cause abilities to trigger\.",
            r"creatures entering or dying don't cause abilities to trigger\.",
            r"permanents entering don't cause abilities of permanents your opponents control to trigger\.",
        ),
    ),
    Dummy(
        "type-change-beyond-the-battlefield",
        "a type-changing effect that also reaches cards in other zones: the lands you control and the"
        " land cards named, or the creature cards in your graveyard, have the stated or chosen type as"
        " well, or are basic"
        " (related: same-is-true-off-battlefield)",
        "613.1d",
        whole=(
            r"lands you control and land cards (?:you own that aren't on the battlefield|in your library) are [a-z]+(?: in"
            r" addition to their other types)?\.",
            r"each creature card in your graveyard has the chosen creature type in addition to its other types\.",
        ),
    ),
    Dummy(
        "other-players-play-exiled-cards",
        "each player, or the player whose turn it is, may play or cast the stated cards exiled with this"
        " (those they exiled, those they don't own), with mana of any kind where it says so"
        " (related: play-from-exile-with-this)",
        "601.3",
        whole=(
            r"(?:during each player's turn, )?(?:that player|they) may (?:play a land or )?cast a spell from among"
            r" (?:other |the )?cards (?:they don't own )?exiled with this(?: without paying its mana cost)?"
            r"(?:, and (?:mana of any type can be spent to cast it|they may spend mana as though it were mana of any color to"
            r" cast (?:it|that spell)))?\.",
            r"(?:until your next end step,? )?each player may play the card they exiled this way\.",
            r"each player may play lands and cast spells from among cards they exiled with this this turn\.",
        ),
    ),
    Dummy(
        "move-one-of-those-cards",
        "one of the cards the trigger or the instruction before it is about, chosen as this resolves, is"
        " put onto the battlefield or into your hand, or exiled from your graveyard",
        "608.2d",
        whole=(
            r"put one of them onto the battlefield\.",
            r"put a card you put into your graveyard this way into your hand\.",
            r"exile one of them from your graveyard\.",
        ),
    ),
    Dummy(
        "return-attached-to-stated",
        "this Aura (or the Curse the trigger is about) returns from the graveyard to the battlefield"
        " attached to the object or player named - you, a target, the creature the trigger is about - or"
        " to one its new controller chooses; if it can't be attached there it stays where it is (CR"
        " 303.4g)"
        " (related: return-self-attached)",
        "303.4f",
        whole=(
            r"return it to the battlefield attached to you(?: at the beginning of the next end step)?\.",
            r"return this from your graveyard to the battlefield attached to target creature\.",
            r"return this from its owner's graveyard to the battlefield attached to that creature\.",
            r"when enchanted creature leaves the battlefield, that creature's controller returns this aura from its owner's"
            r" graveyard to the battlefield\.",
        ),
    ),
    Dummy(
        "manifest-another-players-card",
        "the top card of the library named (that player's, or its controller's own) is put onto the"
        " battlefield face down as a 2/2 creature, under the control of the player who manifests it",
        "701.40a",
        whole=(
            r"(?:you )?manifest the top card of that player's library\.",
            r"its controller manifests the top card of their library\.",
        ),
    ),
    Dummy(
        "each-creature-deals-its-power",
        "each creature named deals damage equal to its own power to the player, planeswalker or creature"
        " named: every creature is the source of its own damage, all dealt at once",
        "120.1",
        whole=(
            r"each (?:other )?(?:[a-z]+ )?(?:creature|bird) you control deals damage equal to its power to (?:target player or"
            r" planeswalker|each opponent|that creature|target creature an opponent controls)\.",
            r"each wolf tapped this way deals damage equal to its power to target creature\.",
        ),
    ),
    Dummy(
        "pump-for-each-until-end-of-turn",
        "each creature named gets the stated bonus or penalty once for every thing counted (lands of a"
        " type, creatures blocking it, cards discarded this way, colours of mana spent); it is counted"
        " once, as this resolves (CR 608.2h), and the change lasts until end of turn",
        "613.4c",
        whole=(
            r"(?:then )?(?:(?! and )[^.,:\"])+? gets? [+-][x0-9]+/[+-][x0-9]+ until end of turn for each "
            r"(?:(?! and (?:can't|gains?|has|have|it|you)\b|\binstead\b)[^.,:\"])+\.",
        ),
    ),
    Dummy(
        "opponents-of-stated-player-draw",
        "every opponent of the player named (the dead creature's controller, or the player who cast the"
        " spell), which can include you, draws the stated number of cards and gains the stated life",
        "121.1",
        whole=(
            r"each of (?:its controller's|that player's) opponents draws (?:a card|two cards|three cards)"
            r"(?: and gains \d life)?\.",
        ),
    ),
    Dummy(
        "draw-at-next-turns-upkeep",
        "a delayed trigger: at the beginning of the next turn's upkeep, whoever's turn it is, the player"
        " named draws the stated number of cards, or up to that many where it says so",
        "603.7a",
        whole=(
            r"(?:that player draws|(?:its controller may )?draw) (?:a card|two cards|up to two cards) at the beginning of the"
            r" next turn's upkeep\.",
        ),
    ),
    Dummy(
        "rest-back-into-that-library",
        "the cards of another player's library just looked at and not chosen go back into that library:"
        " on top in the order you choose, or on the bottom, in a random order where it says so",
        "401.4",
        whole=(
            r"(?:then )?put the (?:rest|other) on (?:top|the bottom) of that library(?: in (?:any|a random) order)?\.",
        ),
    ),
)

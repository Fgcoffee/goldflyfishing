"""Family C: replacement and prevention, costs, control, life, choices of a quality.

Every replacement or prevention kind is flagged ``REPLACEMENT`` (it must never
be applied while it is a placeholder). Patterns match the normalised words of
a whole ability, or of a stretch the mesh can't read (``dummies.whole``):
lowercased, the card's name read as "this", a final ".".
"""

from __future__ import annotations

from ..dummies import BONUS, COST, DRAWBACK, REPLACEMENT, Dummy

#: A mana amount: one or more mana symbols ("{2}", "{x}", "{w}{u}{b}{r}{g}").
_MANA = r"(?:\{[^}]+\})+"
#: A leading condition or duration on a static or one-shot effect.
_LEAD = r"(?:(?:until end of turn|until your next turn|as long as [^.,]+|if you control [^.,]+|during [^.,]+), )?"

DUMMIES: tuple[Dummy, ...] = (
    # -- Replacement: zone changes ------------------------------------------
    Dummy(
        "would-die-instead",
        "if a creature or permanent matching the filter (an opponent's, another, this, that creature, one"
        " dealt damage by this this turn...) would die, it goes to the named zone instead: exile (with the"
        " named counters, if any), its owner's hand, or the top or bottom of its owner's library",
        "614.1a",
        whole=(
            _LEAD + r"if (?:[^.,]+ )?would die(?: this turn)?, (?:instead exile it|exile (?:it|that card)"
            r"(?: with (?:an?|one|two|three) [a-z]+ counters? on it)? instead|instead exile it with"
            r" (?:an?|one|two|three) [a-z]+ counters? on it|return it to its owner's hand instead"
            r"|put it on (?:the )?(?:top|bottom) of its owner's library instead)\.",
        ),
    ),
    Dummy(
        "graveyard-replacement",
        "if a card, token, spell or permanent matching the filter would be put into the named graveyard"
        " (any, yours, an opponent's; from anywhere or not; this turn or always), it is exiled instead"
        " (with the named counter, if any) or put on the bottom of its owner's library instead",
        "614.1a",
        whole=(
            _LEAD + r"if (?!this\b)[^.]+? would be put into (?:a|your|an opponent's|its owner's) graveyard"
            r"(?: from anywhere)?(?: this turn)?, (?:exile (?:it|that card) instead"
            r"|instead exile it(?: with an? [a-z]+ counter on it)?"
            r"|put it on the bottom of its owner's library instead)\.",
        ),
    ),
    # -- Replacement: damage ---------------------------------------------------
    Dummy(
        "damage-redirect",
        "a redirection effect: all damage (or the next N damage) that would be dealt to the named"
        " recipients, from the named sources and for the named duration, is dealt to the named other"
        " permanent or player instead",
        "614.9",
        whole=(
            _LEAD + r"all (?:combat )?damage that would be dealt [^.]+? is dealt to [^.]+ instead\.",
            _LEAD + r"the next (?:\d+|x) damage that (?:would be dealt|a source of your choice would deal)"
            r" [^.]+? is dealt to [^.]+ instead\.",
        ),
    ),
    Dummy(
        "damage-amount-increase",
        "if a source matching the filter would deal damage (to the named recipients, for the named"
        " duration), it deals double or triple that damage, or that much plus the named amount, instead;"
        " \"double all damage X would deal\" is the same with no recipient filter",
        "614.1a",
        whole=(
            _LEAD + r"(?:if|each time) [^.]+? would deal [^.]+?, (?:it|that source|instead it) deals"
            r" (?:(?:double|triple) that damage|that much damage plus [^.]+?)(?: to that (?:player|permanent"
            r" or player))?(?: instead)?\.",
            r"double all damage (?:that )?[^.]+? would deal\.",
        ),
    ),
    Dummy(
        "life-total-floor",
        "if damage would reduce the player's life total below N (1, or the named number), it reduces it"
        " to N instead, under the named condition or duration",
        "614.1a",
        whole=(
            _LEAD + r"damage that would reduce your life total to less than (\d+) reduces it to \1 instead\.",
        ),
    ),
    # -- Replacement: other events --------------------------------------------
    Dummy(
        "draw-more-instead",
        "if the named player would draw a card (under the named condition), they draw two cards, or that"
        " many plus one, instead",
        "614.1a",
        whole=(
            _LEAD + r"if (?:you|a player) would draw (?:a card|one or more cards)(?: [^.,]+)?,"
            r" (?:you )?draw (?:two cards|that many cards plus one) instead\.",
        ),
    ),
    Dummy(
        "extra-tokens-instead",
        "if one or more tokens matching the filter would be created under your control, those tokens plus"
        " the named additional token(s) are created instead",
        "614.1a",
        whole=(
            r"if one or more (?:[a-z ]+ )?tokens would be created under your control, those tokens plus"
            r" [^.]+ (?:is|are) created instead\.",
            r"if you would create one or more (?:[a-z ]+ )?tokens, instead create those tokens plus [^.]+\.",
        ),
    ),
    Dummy(
        "replacement-tokens-instead",
        "if tokens matching the filter would be created under your control, that many of the named other"
        " token are created instead (or the named token instead of one named token)",
        "614.1a",
        whole=(
            r"if one or more (?:[a-z ]+ )?tokens would be created under your control, that many [^.]+ tokens"
            r" [^.]*are created instead\.",
            r"if you would create an? [a-z]+ token, create an? [^.]+ token instead\.",
        ),
    ),
    Dummy(
        "mill-more-instead",
        "if an opponent would mill one or more cards, they mill twice that many, or that many plus N, instead",
        "614.1a",
        whole=(
            r"if an opponent would mill one or more cards, they mill (?:twice that many cards|that many cards"
            r" plus [a-z0-9]+) instead\.",
        ),
    ),
    Dummy(
        "mana-production-multiplied",
        "if you tap a permanent (or a basic land) for mana, it produces twice or three times as much of"
        " that mana instead",
        "106.12b",
        whole=(
            _LEAD + r"if you tap an? (?:basic land|land|permanent) for mana, it produces (?:twice|three times)"
            r" as much of that mana instead\.",
        ),
    ),
    Dummy(
        "unspent-mana-becomes",
        "if you would lose unspent mana as a step or phase ends, that mana becomes the named type"
        " (colorless, red, black...) instead and stays in your mana pool (emptying is CR 500.4)",
        "614.1a",
        whole=(r"if you would lose unspent mana, that mana becomes [a-z]+ instead\.",),
    ),
    Dummy(
        "extra-turn-skipped",
        "if the named player (any player, or an opponent) would begin an extra turn, that player skips that"
        " turn instead",
        "614.1b",
        whole=(r"if (?:a player|an opponent) would begin an extra turn, that player skips that turn instead\.",),
    ),
    # -- Prevention ------------------------------------------------------------
    Dummy(
        "prevent-all-damage",
        "a prevention effect: prevent all (combat, or noncombat) damage that the named sources would deal,"
        " or that would be dealt to the named recipients, for the named duration (this turn, this combat,"
        " until your next turn, or while the named condition holds)",
        "615.1a",
        whole=(
            COST + _LEAD + r"prevent all (?:combat |noncombat )?damage (?!.*\b(?:unless|if it|and it)\b)[^.]*?"
            r"\bwould (?:be dealt|deal)\b[^.]*\.",
        ),
    ),
    Dummy(
        "prevent-damage-if-would-be-dealt",
        "a static prevention shield: if a source matching the filter would deal (combat, noncombat) damage"
        " to the named recipients, prevent that damage, N of it, half of it rounded up, or all but N of it",
        "615.1a",
        whole=(
            _LEAD + r"if (?:[^.,]+ would deal [^.,]+|(?:combat |noncombat )?damage would be dealt to [^.,]+),"
            r" prevent (?:that damage|(?:\d+|x|all but \d+) of that damage|half (?:of )?that damage, rounded (?:up|down)"
            r"|\d+ damage that spell would deal to that permanent or player)(?:, where x is [^.]+)?\.",
        ),
    ),
    Dummy(
        "damage-cant-be-prevented",
        "the named damage (all damage, combat damage, the damage this deals or that creatures you control"
        " deal; for the named duration) can't be prevented: prevention effects still apply but prevent"
        " nothing",
        "615.12",
        whole=(
            r"(?:the |combat )?damage can't be prevented(?: this turn)?\.",
            r"(?:combat )?damage that would be dealt by [^.]+? can't be prevented\.",
        ),
    ),
    # -- Losing the game, life -------------------------------------------------
    Dummy(
        "dont-lose-for-zero-life",
        "the player doesn't lose the game for having 0 or less life (the state-based action is skipped"
        " for them while the named condition holds)",
        "704.5a",
        whole=(_LEAD + r"you don't lose the game for having 0 or less life\.",),
    ),
    Dummy(
        "damage-doesnt-cause-life-loss",
        "while the named condition holds, damage dealt to you doesn't cause you to lose life (its other"
        " results still happen)",
        "120.3a",
        whole=(_LEAD + r"damage doesn't cause you to lose life\.",),
    ),
    Dummy(
        "lose-half-life",
        "the named player(s) lose half their life, rounded up or down as stated (or up, if unstated)",
        "119.3",
        whole=(
            r"(?:(?:target|each|that|defending) (?:opponent|player)|they|its owner) loses? half their life"
            r"(?:, rounded (?:up|down))?\.",
            r"(?:each|target|that) (?:player|opponent) loses a third of their life[^.\"]*\.",
        ),
    ),
    Dummy(
        "life-total-becomes",
        "set the named player's life total to the named number (a constant, half the starting life total"
        " rounded as stated, the starting life total, a count, or the highest/lowest among players): they"
        " gain or lose life to reach it",
        "119.5",
        whole=(
            r"(?:at the beginning of [^.,]+, )?(?:(?:your|(?:up to one )?target (?:player|opponent)'s"
            r"|each player's) life total becomes|have your life total become) [^.]+\.",
        ),
    ),
    Dummy(
        "double-life-total",
        "double the named player's life total: they gain life equal to it",
        "701.10d",
        whole=(r"double (?:your|its controller's|target player's) life total\.",),
    ),
    Dummy(
        "exchange-life-total",
        "exchange two players' life totals (701.12c), or a player's life total with a creature's power or"
        " toughness (701.12g): each becomes the other's previous value",
        "701.12c",
        whole=(
            r"(?:have )?two target players exchange life totals\.",
            r"exchange life totals with (?:that|target) player\.",
            r"exchange (?:your|target opponent's) life total with (?:this's|its) (?:power|toughness)\.",
        ),
    ),
    # -- Costs ----------------------------------------------------------------
    Dummy(
        "spell-cost-reduction",
        "spells you cast matching the filter (type, zone, the first/second/next each turn...) cost the"
        " named mana less to cast, or that much less for each counted thing",
        "601.2f",
        whole=(
            _LEAD + r"(?![^.]*\bopponents? casts?\b)[^.\"]*\b(?:you cast|your commander)\b[^.\"]*? costs? " + _MANA
            + r" less to cast(?: (?:for each|if) [^.]+|, where x is [^.]+)?\.",
        ),
    ),
    Dummy(
        "self-cost-reduction",
        "this spell costs the named mana less to cast (X as defined, or that much for each counted thing;"
        " under the named condition)",
        "601.2f",
        whole=(
            _LEAD + r"this costs " + _MANA + r" less to cast(?: this way)?(?: during [^.,]+)?"
            r"(?:,? (?:where x is|for each) [^.]+)?\.",
        ),
    ),
    Dummy(
        "self-cost-increase",
        "this spell costs the named mana more to cast (for each target beyond the first, or during the"
        " named turns)",
        "601.2f",
        whole=(
            _LEAD + r"this costs " + _MANA + r" more to cast(?: for each [^.]+)?\.",
        ),
    ),
    Dummy(
        "spell-cost-increase",
        "spells matching the filter (your opponents', that target the named permanent, with the chosen"
        " name, each spell...) cost the named mana (or life) more to cast, under the named condition",
        "601.2f",
        whole=(
            _LEAD + r"(?![^.]*\byou cast\b)(?!this costs)[^.\"]*\bspells?\b[^.\"]* costs? (?:" + _MANA
            + r" more|an additional \d+ life) to cast(?: (?:for each|except|until) [^.]+)?\.",
        ),
    ),
    Dummy(
        "ability-cost-reduction",
        "activated abilities matching the filter (of the named permanents, equip, ninjutsu, cycling, boast,"
        " exhaust abilities you activate, those that target the named permanent...) cost the named mana"
        " less to activate",
        "601.2f",
        whole=(
            _LEAD + r"(?!this ability\b)[^.\"]*\babilit(?:y|ies)\b[^.\"]* costs? " + _MANA
            + r" less to activate(?: (?:for each|if) [^.]+)?\.",
        ),
    ),
    Dummy(
        "ability-cost-increase",
        "activated abilities matching the filter cost the named mana more (or the named additional cost)"
        " to activate, except mana abilities where stated",
        "601.2f",
        whole=(
            _LEAD + r"(?!this ability\b)[^.\"]*\babilities\b[^.\"]* cost (?:" + _MANA
            + r" more|an additional \"[^\"]+\") to activate(?: unless they're mana abilities)?\.",
        ),
    ),
    Dummy(
        "keyword-cost-change",
        "the named keyword costs (flashback, equip, dash, blitz, buyback, morph, unlock; plotting or"
        " foretelling cards) cost the named mana less or more, for the named players",
        "601.2f",
        whole=(
            r"(?:all )?[a-z]+ costs (?:you pay |your opponents pay )?cost " + _MANA
            + r" (?:less|more)(?: for each [^.]+)?\.",
            r"(?:plotting|foretelling) cards from your hand costs " + _MANA + r" less\.",
        ),
    ),
    Dummy(
        "cost-reduction-minimum-one",
        "the cost reduction it qualifies can't reduce the mana in the cost to less than one mana",
        "601.2f",
        whole=(
            r"this effect can't reduce the mana in (?:that cost|that ability's activation cost) to less than"
            r" one mana\.",
        ),
    ),
    Dummy(
        "additional-cost-to-cast",
        "an additional cost to cast this spell (sacrifice, discard, waterbend, blight, collect evidence,"
        " choose or reveal...): it must be paid as the spell is cast, along with its mana cost",
        "118.8",
        whole=(r"as an additional cost to cast this(?: spell)?, (?!choose a number\b)[^.]+\.",),
    ),
    Dummy(
        "cast-from-graveyard-with-additional-cost",
        "permission to cast this (or a spell matching the filter) from your graveyard, paying the named"
        " additional cost (discard, sacrifice, remove counters...) on top of its other costs",
        "118.8",
        whole=(
            r"(?:during [^.,]+, )?you may cast (?:this|an? [^.]+? spell) from your graveyard by [^.]+? in"
            r" addition to paying its other costs\.",
        ),
    ),
    Dummy(
        "alternative-cost",
        "an alternative cost (rather than the mana cost) for this spell or for spells matching the filter:"
        " the named mana, life, or action (reveal, exile, sacrifice, collect evidence...); where it says so,"
        " it also lets the spell be cast from the named zone",
        "118.9",
        whole=(
            r"(?:you may )?(?!rather\b)[^.]+? rather than pay(?:ing)? (?:this's|its|the) mana cost"
            r"(?: (?:for|of) [^.]+?)?(?:, where x is [^.]+)?\.",
        ),
    ),
    Dummy(
        "alternative-ability-cost",
        "pay the named cost ({0}, or an action) rather than the named activation or keyword cost (equip,"
        " cycling, crew, power-up) of the matching abilities or permanents",
        "602.2b",
        whole=(
            r"(?:pay [^.]+?|remove [^.]+?) rather than pay (?:the |its )?(?!echo\b)(?:[a-z-]+ )?(?:cost|costs)"
            r"(?: (?:of|for) [^.]+)?\.",
        ),
    ),
    Dummy(
        "cast-without-paying-mana-cost",
        "the player may cast (or play) the named number of spells matching the filter, from the named"
        " zone or cards, without paying their mana costs (an alternative cost of nothing)",
        "118.9",
        whole=(
            r"(?:until end of turn, |for each opponent, )?(?:you may )?(?:cast|play) [^.]+? without paying"
            r" (?:its|their) mana costs?(?:, where x is [^.]+)?\.",
            r"the next [^.]+ spell you cast this turn(?: of the chosen type)? can be cast without paying its"
            r" mana cost\.",
        ),
    ),
    # -- Control --------------------------------------------------------------
    Dummy(
        "gain-control",
        "the ability's controller gains control of the named permanent(s), for the named duration (for as"
        " long as this remains on the battlefield, until the end of your next turn...) or indefinitely",
        "613.1b",
        whole=(
            COST + r"(?:for each opponent, |unless [^.,]+, |for as long as [^.,]+, )?(?:you )?gain control of"
            r" (?!target opponent during|that player during)[^.]+\.",
        ),
    ),
    Dummy(
        "give-control",
        "the named player (target player or opponent, an opponent) gains control of the named"
        " permanent(s) you control (Donate, Harmless Offering)",
        "613.1b",
        whole=(
            r"(?:target (?:opponent|player)|an opponent|that (?:player|opponent)) gains control of"
            r" (?:target|any number of target|all other|that) [^.]+\.",
        ),
    ),
    Dummy(
        "give-control-of-this",
        "the named player (target opponent, an opponent, the player with the most life, that source's"
        " controller...) gains control of this permanent, for the named duration if any",
        "613.1b",
        whole=(
            r"(?:have )?(?:target opponent(?: chosen at random)?|an opponent(?: of your choice)?|that (?:player"
            r"|opponent|source's controller|creature's controller)|they|the player (?:with|who) [^.,]+?"
            r"|the player to your right) gains? control of (?:this|it)(?: equipment)?"
            r"(?: until end of combat| if [^.]+)?\.",
        ),
    ),
    Dummy(
        "each-player-gains-control-of-owned",
        "each player gains control of every permanent matching the filter that they own",
        "613.1b",
        whole=(r"each player gains control of (?:all|each) [^.]+? they own(?: that you control)?\.",),
    ),
    # -- Choices of a quality ------------------------------------------------
    Dummy(
        "becomes-chosen-colour",
        "the named object(s) become the colour (or colours) the controller chooses as it resolves,"
        " replacing their colours, for the named duration (indefinitely if none)",
        "105.3",
        whole=(
            r"(?:until end of turn, )?(?:have )?(?:this|it|enchanted creature|any number of target creatures"
            r"|target [^.]+?) becomes? the color(?: or colors)? of your choice(?: until end of turn)?\.",
        ),
    ),
    Dummy(
        "becomes-chosen-creature-type",
        "the named creature becomes the creature type the controller chooses, replacing its creature types,"
        " for the named duration (indefinitely if none)",
        "205.1b",
        whole=(
            r"(?:until end of turn, )?(?:this|it|enchanted creature|target creature) becomes the creature type"
            r" of your choice(?: until end of turn)?\.",
        ),
    ),
    Dummy(
        "becomes-chosen-basic-land-type",
        "the named land becomes the basic land type the controller chooses (replacing its land types, or in"
        " addition to its other types where stated), for the named duration",
        "305.7",
        whole=(
            r"(?:until end of turn, )?target land(?: you control)? becomes the basic land type of your choice"
            r"(?: in addition to its other types)?(?: until end of turn)?\.",
        ),
    ),
    Dummy(
        "protection-from-chosen-quality",
        "the named creature, permanent or player gains protection from a quality chosen as it resolves: a"
        " colour chosen by the target's controller, a card type, or \"artifacts/colorless or the colour of"
        " your choice\", until end of turn",
        "702.16a",
        whole=(
            r"(?:until end of turn, )?(?:this|(?:another )?target [^.]+?) gains protection from"
            r" (?:the color of its controller's choice|the card type of your choice"
            r"|(?:artifacts|colorless) or from the color of your choice)(?: until end of turn)?\.",
            r"(?:until end of turn, )?you gain protection from the color of your choice(?: until end of turn)?\.",
        ),
    ),
)

FLAGS: dict[str, frozenset[str]] = {
    **{
        name: frozenset({REPLACEMENT})
        for name in (
            "would-die-instead", "graveyard-replacement", "damage-redirect", "damage-amount-increase",
            "life-total-floor", "draw-more-instead", "extra-tokens-instead", "replacement-tokens-instead",
            "mill-more-instead", "mana-production-multiplied",
            "unspent-mana-becomes", "extra-turn-skipped", "prevent-all-damage",
            "prevent-damage-if-would-be-dealt",
        )
    },
    # Only a benefit to the card's controller: without it, the card is weaker.
    "spell-cost-reduction": frozenset({BONUS}),
    "self-cost-reduction": frozenset({BONUS}),
    # Without these the card is stronger than printed.
    "self-cost-increase": frozenset({DRAWBACK}),
    "cost-reduction-minimum-one": frozenset({DRAWBACK}),
    "additional-cost-to-cast": frozenset({DRAWBACK}),
    "give-control-of-this": frozenset({DRAWBACK}),
}


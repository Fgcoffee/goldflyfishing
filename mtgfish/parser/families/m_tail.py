"""Family M: the mesh's unread tail (prototypes/bricks/reports/whole_body.tsv).

Kinds for stretches the mesh can't read and that are exactly one mechanic,
grouped by the rule they need rather than by card. They are matched against
the stretch's own words (``dummies.whole``), so each pattern covers the
sentence as the mesh hands it over: lower case, "this" for the card's name.
Rows starting "this", "each", "if", "as", "where", "until" and "you"; the
parser session's families take the rest.
"""

from __future__ import annotations

from ..dummies import COST, Dummy

#: "creature", "artifact creature", "nonland permanent" ...: a few words of a filter.
_W = r"[a-z0-9+/' -]+?"
#: A player phrase.
_PLAYER = r"(?:you|each player|each opponent|each other player|your opponents|players|target player|target opponent)"
_UNTIL = r"(?:until end of turn, |this turn, )?"
_UNTIL_TAIL = r"(?: until end of turn| this turn)?"

_BECOMES_COLOUR_OR_TYPE = (
    r"[^.,\"]+? becomes? (?:an? (?:(?:white|blue|black|red|green|colorless)(?: and [a-z]+)? )?"
    r"(?!copy\b|creature\b|[a-z]+ creature\b)[a-z-]+"
    r"|(?:white|blue|black|red|green|colorless)(?: and [a-z]+)?(?: [a-z-]+s)?)"
    r"(?: in addition to (?:its|their) other (?:colors and types|creature types|colors|types))?"
    r"(?: with base power and toughness \d+/\d+(?:, (?!loses|gains|gets|has|is)[a-z ]+)*"
    r"(?:,? and (?!loses|gains|gets|has|is)[a-z ]+)?)?"
)

DUMMIES = (
    # -- Mana -----------------------------------------------------------------
    Dummy(
        "spend-mana-as-any-type",
        "the named player may spend mana (or mana of the stated colour or source) as though it were"
        " mana of any colour or type, for the stated spells or abilities only",
        "118.14",
        whole=(
            COST
            + r"(?:until end of turn, )?(?:you|each player|players) (?:may|can) spend (?:[a-z]+ )?mana(?: from [a-z ]+)?"
            r" (?:only )?as though it were (?:mana of any (?:color|type)|colorless mana)(?: to [^.]+)?\.",
            r"you can spend mana of any type to [^.]+\.",
        ),
    ),
    Dummy(
        "mana-doesnt-empty",
        "the named player's unspent mana (of the stated colour) isn't lost as steps and phases end"
        " (for the stated duration)"
        " (related: mana-not-lost (built, Birgi) for other wordings)",
        "500.5",
        whole=(
            r"(?:until end of turn, )?(?:you|each player|players) (?:don't|doesn't) lose (?:this |unspent )(?:[a-z]+ )?mana"
            r" as steps(?: and phases end)?(?: until end of turn)?\.",
        ),
    ),
    # -- Casting and activating -----------------------------------------------
    Dummy(
        "spell-count-limit",
        "the named players can't cast more than N spells (of the stated kind) each turn; a cast"
        " beyond the limit is illegal",
        "101.2",
        whole=(
            r"(?:each player|each opponent|you|your opponents) can(?:'t| no) cast (?:more than (?:one|two)|no more than (?:one|two))"
            r" (?:[a-z]+ )?spells? (?:each|this) turn\.",
            r"(?:each player|each opponent|you) can't cast more than one (?:(?:non- ?)?[a-z]+ )?spell (?:each|this) turn\.",
            r"you can cast no more than (?:one|two|three) spells each turn\.",
            r"each player who has cast a (?:non)?[a-z]+ spell this turn can't cast additional (?:non)?[a-z]+ spells\.",
            r"you can't cast more than one spell this way each turn\.",
        ),
    ),
    Dummy(
        "cast-timing-only-as-sorcery",
        "the named players can cast spells (of the stated kind) only during their own turn, or only"
        " any time they could cast a sorcery",
        "307.1",
        whole=(
            r"(?:each opponent|your opponents|each player|you) can cast spells only (?:any time (?:they|you) could cast a sorcery"
            r"|during (?:their|your) (?:own )?turn)\.",
            r"each opponent can't cast (?:instant or sorcery|noncreature) spells during that player's next turn\.",
        ),
    ),
    Dummy(
        "cast-from-graveyard-permission",
        "this card (or the stated cards) may be cast from the graveyard (or exile), with the stated"
        " alternative or additional cost or keyword ability, and only that way if stated"
        " (related: cast-from-graveyard-with-additional-cost)",
        "601.3",
        whole=(
            r"you may cast this (?:card )?from your graveyard(?: or from exile)?"
            r"(?: using its [a-z]+ ability| by paying [0-9a-z]+ life|, but not from anywhere else)?\.",
            r"you may cast (?:[a-z ]+ )?spells(?: [^.]+?)? from your graveyard(?: [^.]+)?\.",
            r"you may cast it from your graveyard as an adventure until the end of your next turn\.",
        ),
    ),
    Dummy(
        "play-from-exile-with-this",
        "the named player may play lands and cast spells from among the cards exiled with this (of"
        " the stated kind, with the stated cost or limit)",
        "601.3",
        whole=(
            r"(?:until end of turn, )?you may (?:play|cast) (?:a |an )?(?:[a-z ]+? )?(?:cards?|spells?|lands?)(?: you own)?"
            r" (?:exiled with this(?: [a-z]+)?|from among (?:those exiled cards|(?:the )?cards (?:you own )?"
            r"(?:exiled with this(?: [a-z]+)?|in exile [^,.]+)))(?: [^,.]+)?"
            r"(?:, and you may spend mana as though it were mana of any colou?r(?: to cast (?:those spells|them|that spell))?)?\.",
            r"you may look at cards exiled with this\.",
        ),
    ),
    Dummy(
        "activate-as-though-haste",
        "the named creatures' activated abilities with {T} or {Q} in the cost may be activated as"
        " though they had haste",
        "302.6",
        whole=(
            r"you may activate abilities of (?:other )?creatures you control as though those creatures had haste\.",
        ),
    ),
    Dummy(
        "loyalty-ability-timing",
        "loyalty abilities of the named planeswalkers may be activated at instant speed, on any"
        " player's turn, or twice each turn rather than once",
        "606.3",
        whole=(
            r"you may activate (?:the )?loyalty abilities of (?:this|planeswalkers you control)(?: on any player's turn)?"
            r"(?: any time you could cast an instant| twice (?:each|this) turn rather than only once)\.",
            r"you may activate (?:her|his|its|their) loyalty abilities any time you could cast an instant\.",
            r"you may activate equip abilities any time you could cast an instant\.",
        ),
    ),
    Dummy(
        "additional-land-plays",
        "the named players may play N additional lands on each of their turns (or this turn)",
        "305.2",
        whole=(
            r"(?:each player|you) may play (?:an|up to (?:one|two|three)) additional lands?"
            r" (?:(?:on|during) each of (?:their|your) turns|this turn)\.",
        ),
    ),
    # -- Game results and player limits --------------------------------------
    Dummy(
        "cant-lose-or-win",
        "the named player can't lose (or can't win) the game, or can't lose life / get poison"
        ' counters (for the stated duration); "can\'t" beats the game rules that would',
        "104.3",
        whole=(
            r"you can't (?:lose|win) the game(?: this turn)?\.",
            r"you can't lose life this turn, you can't lose the game this turn\.",
            r"you can't get (?:additional )?poison counters(?: this turn)?\.",
        ),
    ),
    Dummy(
        "draw-count-limit",
        "the named players can't draw more than one card each turn",
        "101.2",
        whole=(r"(?:each opponent|each player) can't draw more than one card each turn\.",),
    ),
    Dummy(
        "maximum-hand-size-change",
        "the named players' maximum hand size is reduced (or increased) by N, or set to N",
        "402.2",
        whole=(
            r"(?:each opponent's|your|each player's) maximum hand size is (?:reduced|increased) by [a-z0-9]+\.",
            r"(?:each opponent's|your|each player's) maximum hand size is (?:one|two|three|four|five|zero)\.",
        ),
    ),
    Dummy(
        "control-player-turn",
        "the named player controls the target player during that player's next turn (or combat"
        " phase): makes their decisions",
        "723.1",
        whole=(
            r"you (?:gain )?control (?:of )?target (?:player|opponent) during (?:that player's|their) next (?:turn|combat phase)\.",
            r"the first player controls the second player during [^.\"]+\.",
        ),
    ),
    Dummy(
        "emblem-with-ability",
        "the named player gets an emblem with the quoted ability (or abilities), which function in"
        " the command zone"
        " (as create-emblem (built), whose emblem abilities the grammar reads; here the quoted ability isn't read yet)",
        "114.2",
        whole=(
            r"(?:as this transforms into this, )?you get an emblem with \"[^\"]+\"(?: and \"[^\"]+\")?\.",
        ),
    ),
    # -- Combat ----------------------------------------------------------------
    Dummy(
        "blocked-by-at-most-one",
        "the named creatures can't be blocked by more than one creature"
        " (max-one-blocker (built) for a group of creatures)",
        "509.1b",
        whole=(
            r"each creature you control(?: with power [0-9]+ or greater)? can't be blocked by more than one creature\.",
        ),
    ),
    # -- Characteristics --------------------------------------------------------
    Dummy(
        "sets-own-color",
        "this is (or becomes) the stated colour(s): all colours, colourless, or the chosen colour"
        " (layer 5)"
        " (related: becomes-chosen-colour)",
        "613.1e",
        whole=(
            r"(?:until end of turn, )?(?:this|target [^.,\"]+?) (?:is|becomes) (?:all colors|colorless|the chosen color)"
            r"(?: until end of turn)?\.",
            r"each nonland permanent you control is all colors\.",
        ),
    ),
    Dummy(
        "has-extra-creature-types",
        "this has the stated creature types in addition to its own, or every creature type (layer 4)",
        "205.3m",
        whole=(
            r"this is also an? [a-z]+(?:, [a-z]+)*,? and [a-z]+\.",
            r"this is every creature type\.",
        ),
    ),
    Dummy(
        "has-abilities-of-others",
        "this has the activated (or loyalty, or all) abilities of the named other objects (cards"
        " exiled with it, cards in a graveyard, permanents), with the stated exceptions (layer 6)",
        "613.1f",
        whole=(
            r"(?:as long as [^,]+, )?(?:this|it) has (?:all|each) (?:activated |loyalty )?abilit(?:y|ies) of [^.]+\.",
            r"[^.,\"]+? (?:has|have) (?:all|each|the) (?:activated |loyalty |activated and triggered )?abilities of [^.\"]+\.",
            r"[^.,\"]+? (?:has|have) each of the chosen abilities\.",
            r"this gains all activated abilities of target creature(?: until end of turn)?\.",
        ),
    ),
    Dummy(
        "gains-keyword-of-choice",
        "the named creature gains your choice of the listed keyword abilities (chosen as this"
        " resolves) until end of turn",
        "608.2d",
        whole=(
            r"(?:until end of turn, )?(?:this|it|(?:another )?target [^.,\"]+?) gains your choice of"
            r" [a-z ]+(?:, [a-z ]+)*,? or [a-z ]+(?: until end of turn)?\.",
            r"[^.,\"]+? gains? that ability until [^.\"]+\.",
            r"(?:this creature and )?up to one other target [^.,\"]+? (?:both )?gains? your choice of [^.\"]+\.",
        ),
    ),
    Dummy(
        "pt-swap-choice",
        "the named creature gets your choice of the two stated modifiers (+N/-N or -N/+N) until end"
        " of turn",
        "608.2d",
        whole=(
            r"(?:until end of turn, )?(?:this|(?:another )?target [^.,\"]+?) gets \+(\d+)/-(\d+) or -\1/\+\2"
            r"(?: until end of turn)?\.",
        ),
    ),
    Dummy(
        "cant-be-targeted-by-quality",
        "this (or the objects named) can't be the target of spells (or abilities) with the stated"
        " quality or controller: it isn't a legal target for them",
        "601.2c",
        whole=(
            r"this can't be the target of [^.]+\.",
            r"(?!(?:if|when|whenever|at|until|as|cards)\b)[^.,\"]+? can't be the targets? of [^.\"]+\.",
        ),
    ),
    Dummy(
        "protection-keeps-attached",
        "a protection-granting Aura's rider: its protection doesn't make the stated Auras (or this"
        " Aura) fall off",
        "702.16n",
        whole=(
            r"this effect doesn't remove (?:this aura|auras(?: already attached to those artifacts)?|this)\.",
        ),
    ),
    # -- Damage ----------------------------------------------------------------
    Dummy(
        "damage-amount-instead-if",
        "the spell's damage is the second, larger amount instead if the stated condition holds as it"
        " resolves",
        "608.2c",
        whole=(r"this deals (?:[0-9]+|x plus [0-9]+) damage instead(?: if [^.]+)?\.",),
    ),
    Dummy(
        "damage-unless-punisher",
        "the named player or controller may do the stated thing; unless they do, this deals the"
        " stated damage (or they lose the stated life)",
        "118.12a",
        whole=(
            r"this deals [0-9]+ damage to [^.]+? unless [^.]+\.",
            r"each opponent loses [0-9]+ life unless [^.]+\.",
        ),
    ),
    Dummy(
        "damage-to-each-of-n-targets",
        "this deals the stated damage to each of the chosen targets (up to N of them, or X)",
        "115.4",
        whole=(
            r"this deals (?:[0-9]+|x|five times x) damage to each of (?:up to )?(?:[a-z0-9]+) targets\.",
        ),
    ),
    Dummy(
        "protection-from-chosen-or-each",
        "the named permanent or player has (or gains, for the stated time) protection from the chosen"
        " quality (colour, player, card type, card name, creature type), from each quality of the stated"
        " set, or from each of its own colours"
        " (related: protection-chosen-colour (built), protection-from-chosen-quality)",
        "702.16k",
        whole=(
            r"(?:(?!(?:if|when|whenever|at|until|as)\b)[^.\":]+?)"
            r" (?:has|have|gains?) protection from (?:the chosen (?:color|player|card type|card name)|each [^.\"]+"
            r"|ring-bearers|creatures of the chosen type)(?: until end of turn)?\.",
        ),
    ),
    # -- Delayed triggers and replacements ---------------------------------------
    Dummy(
        "delayed-trigger-for-duration",
        "a delayed triggered ability that lasts the stated duration (until end of turn, until your"
        " next turn) and triggers each time its event happens in that time",
        "603.7b",
        whole=(
            r"until (?:end of turn|your next turn|the end of your next turn), whenever [^,]+, [^.]+\.",
        ),
    ),
    Dummy(
        "mana-production-replacement",
        "lands (or the named mana sources) tapped for mana produce the stated mana instead of any other"
        " type or amount (for the stated duration)",
        "106.12b",
        whole=(
            r"(?:until end of turn, )?if (?:a|an|target|you tap a|a player taps a) [^,]*?for (?:two or more )?mana,"
            r" it produces [^.]+ instead of [^.]+\.",
            r"if tapped for mana, [^.]+ instead of any other type\.",
            r"(?:until end of turn, )?lands tapped for mana produce [^.]+ instead of any other colou?r\.",
            r"(?:until end of turn, )?spells and abilities you control that would add colored mana instead add [^.]+\.",
        ),
    ),
    Dummy(
        "draw-replacement",
        "a replacement effect for card draws: if the named player would draw (a card, or two or more),"
        " the stated event happens instead"
        " (related: draw-more-instead)",
        "614.11",
        whole=(
            r"(?:until end of turn, )?if (?:you|a player|an opponent|target player) would draw [^,]+,"
            r" (?:[^.]* instead|instead [^.]+)\.",
        ),
    ),
    Dummy(
        "damage-event-replacement",
        "a replacement effect for damage: if the named source would deal (or the named object would be"
        " dealt) damage, the stated event happens instead (different amount, counters, mill, redirect)",
        "614.1a",
        whole=(
            r"(?:until end of turn, )?(?=.*\binstead\b)if (?:(?:a|an|any) [^,]*?source[^,]*?|damage) would"
            r" (?:deal|be dealt) [^,]+, [^.]+\.",
        ),
    ),
    Dummy(
        "life-gain-replacement",
        "a replacement effect for life gain: if the named player would gain life, the stated event"
        " happens instead (gain none, lose it, draw that many, gain twice that much)",
        "119.10",
        whole=(
            r"(?=.*\binstead\b)if (?:you|a player|a spell or ability) would (?:gain life|cause its controller to gain life)"
            r"[^,]*, [^.]+\.",
        ),
    ),
    Dummy(
        "enters-replacement",
        "a replacement effect for a permanent entering: if the named object would enter (not cast, under"
        " an opponent's control, from exile), it is exiled, enters tapped or under your control instead",
        "614.12",
        whole=(
            r"(?:until end of turn, )?(?=.*\binstead\b)if (?:a|an|one or more|this) [^,]*?would enter[^,]*, [^.]+\.",
        ),
    ),
    Dummy(
        "action-amount-replacement",
        "a replacement effect for one of the named player's actions (create tokens, proliferate, scry,"
        " copy, put counters, get poison counters, pay life, roll dice): it happens differently or more"
        " times instead",
        "614.1a",
        whole=(
            r"(?=.*\binstead\b)if you would (?:create [^,]+|proliferate|scry [^,]+|copy a spell [^,]+"
            r"|put one or more [^,]+ counters on [^,]+|get one or more poison counters|pay life[^,]*|roll [^,]+), [^.]+\.",
        ),
    ),
    Dummy(
        "discarded-to-battlefield",
        "a replacement effect: if an opponent's spell or ability makes you discard this, it is put onto"
        " the battlefield (with the stated counters) instead of into your graveyard",
        "614.1a",
        whole=(
            r"if a spell or ability an opponent controls causes you to discard this, put it onto the battlefield"
            r"(?: with [^.]+?)? instead of putting it into your graveyard\.",
        ),
    ),
    Dummy(
        "self-shuffle-instead-of-graveyard",
        "if this would be put into a graveyard from anywhere, it is revealed and shuffled into its"
        " owner's library instead",
        "614.1a",
        whole=(
            r"if this (?:card |creature |permanent |artifact )?would be put into a graveyard from anywhere,"
            r" (?:reveal this and )?shuffle (?:it|this) into its owner's library instead\.",
        ),
    ),
    Dummy(
        "regenerate-replacement",
        "if this would be destroyed, it is regenerated instead (tapped, removed from combat, damage"
        " removed)",
        "614.8",
        whole=(r"if this would be destroyed, regenerate it\.",),
    ),
    Dummy(
        "more-modes-if",
        "the controller chooses (or may choose) both modes, or one or more, in place of one if the"
        " condition holds as the modes are chosen (CR 601.2b, 700.2a)",
        "700.2",
        whole=(
            r"if [^.]+, (?:you may )?choose (?:both|one or more|any number|two|three|all)(?: of them)? instead\.",
        ),
    ),
    Dummy(
        "alternative-effect-if",
        "the ability does its second, stated effect instead of the first if the condition holds as it"
        " resolves (threshold, ferocious, landfall, delirium and the like)",
        "608.2c",
        whole=(
            r"(?!.*\bwould\b)(?=.*\binstead\b)if (?:there (?:are|is)|you (?:control|had|have|gained|cast this|attacked)"
            r"|you're|you've|at least|a creature died|[^,]*was spent)[^,]*, [^.]+\.",
        ),
    ),
    Dummy(
        "becomes-choice-of-characteristics",
        "as this enters (or is turned face up), it becomes your choice of the listed sets of power,"
        " toughness, types and abilities",
        "614.1c",
        whole=(r"as this enters(?: or is turned face up)?, it becomes your choice of [^.]+\.",),
    ),
    Dummy(
        "grants-keyword-to-cards",
        "the named cards in a graveyard (or outside the battlefield), or the named spells you cast,"
        " have the stated keyword ability (flashback, jump-start, unearth, encore, madness, replicate)",
        "613.1f",
        whole=(
            r"(?:each (?:other )?)?[a-z ,/-]*?(?:card|cards) (?:in your graveyard|you own that (?:isn't|aren't) on the battlefield)"
            r"(?: that[^.]*?)? (?:has|have) [a-z-]+(?: \{[^}]+\}(?:\{[^}]+\})*| x)?(?:, where x is its mana value)?\.",
            r"each [a-z ,-]*?spell you cast(?: that's [^.]+?)? has [a-z-]+(?: \{[^}]+\}(?:\{[^}]+\})*)?\.",
            r"(?:target|each) [^.\"]*?cards? in your graveyard[^.,\"]*? (?:gains?|has) (?!the\b)[a-z -]+(?: until end of turn)?\.",
            r"the [a-z -]+ cost is equal to [^.\"]+\.",
        ),
    ),
    Dummy(
        "separate-into-piles",
        "the named player separates the stated objects into piles (face up unless stated); a later"
        " instruction acts on a chosen pile",
        "700.3",
        whole=(
            r"(?:each|target) (?:opponent|player|defending player) (?:separates|divides) [^.]+? into (?:two|\"left\") piles?[^.]*\.",
        ),
    ),
    Dummy(
        "skip-step",
        "the named players skip their (next) untap step, draw step or turn",
        "614.10",
        whole=(
            r"(?:each opponent|each player|you|target player) skips? (?:their|your) (?:next )?(?:untap step|draw step|turn)\.",
            r"players skip their (?:untap|upkeep|draw) steps\.",
            r"(?:you|each player|each opponent|target player|target opponent|that player|the player|that opponent|its owner|its controller|enchanted opponent|enchanted player|that attacking player|the attacking player|the exiled card's owner|defending player) skips? (?:their|your|the|all|each|two) [^.\"]*?(?:phases?|steps?|turns?)\b[^.\"]*\.",
        ),
    ),
    # -- Entering, choosing, statics with a condition ---------------------------
    Dummy(
        "conditional-becomes-creature",
        "while the stated condition holds, the named permanent is a creature (with the stated power,"
        " toughness, types and abilities) in addition to its other types (layer 4, and 7b for its"
        " power and toughness)",
        "613.1d",
        whole=(
            r"as long as [^,]+, (?:this(?: vehicle)?|it|he|she|enchanted permanent|enchanted artifact)"
            r"(?: is|'s) an? (?:[^.]*? )?(?:artifact )?creature\b[^.]*\.",
            r"as long as [^,]+, each other non-aura enchantment you control is a creature in addition to its other types\.",
        ),
    ),
    Dummy(
        "pay-life-as-enters",
        "as this enters, its controller pays any amount of life; the amount is remembered for its"
        " other abilities",
        "614.1c",
        whole=(r"as this enters, pay any amount of life\.",),
    ),
    Dummy(
        "secretly-choose-opponent",
        "as this enters, its controller secretly chooses an opponent, revealed when an ability says so",
        "614.1c",
        whole=(
            r"as this enters, secretly choose an opponent\.",
            r"secretly choose an opponent\.",
        ),
    ),
    Dummy(
        "enters-under-opponents-control",
        "this enters under the control of an opponent of its owner's choice",
        "614.1d",
        whole=(r"this enters under the control of an opponent of your choice\.",),
    ),
    Dummy(
        "spell-cant-be-copied",
        "this spell can't be copied: an effect that would copy it does nothing",
        "707.10",
        whole=(r"this (?:spell )?can't be copied\.",),
    ),
    Dummy(
        "attack-each-player-once",
        "this can't attack a player it has already attacked this turn (an attack restriction for each"
        " additional combat)",
        "508.1c",
        whole=(r"this can't attack a player it has already attacked this turn\.",),
    ),
    Dummy(
        "each-player-chooses-objects",
        "each named player chooses the stated objects they control (or a colour, type, name, card in"
        " hand) as this resolves; the next instruction acts on the chosen or the unchosen ones",
        "608.2d",
        whole=(
            r"each (?:player|opponent) chooses (?:from among the permanents they control |from the lands they control )?"
            r"(?:an? |any number of |one |two |three |a number of )[^.]+\.",
        ),
    ),
    # -- Leveler P/T boxes, flip cards, prepare (CR 711, 710, 722) ---------------
    Dummy(
        "level-band-pt",
        "the power/toughness box of a leveler band: while the band's level-counter range holds, this"
        " creature has that base power and toughness (part of the band's static ability; related:"
        " level-band)",
        "711.2a",
        whole=(r"\d+/\d+\.",),
    ),
    Dummy(
        "flip-permanent",
        "flip this flip-card permanent: from now on it has the alternative name, text box, type line,"
        " power and toughness printed upside down on the card (one way; forgotten if it leaves the"
        " battlefield)",
        "710.2",
        whole=(r"(?:you may )?flip (?:it|this(?: creature)?)\.",),
    ),
    Dummy(
        "becomes-prepared",
        "this permanent becomes prepared (unless it already is): its controller makes a copy of its"
        ' prepare spell in exile and may cast it while this stays prepared ("it" naming this; related:'
        ' prepared, built for the "this" wordings)',
        "722.3a",
        whole=(
            r"(?:it|target creature(?: you control)?|each creature you control) becomes prepared\.",
        ),
    ),
    # -- Prohibitions by chosen name, ETB triggers, targets (CR 601-603) ---------
    Dummy(
        "chosen-name-cant-be-cast",
        "spells with the name chosen as this entered can't be cast (by the named players)",
        "601.3",
        whole=(
            r"(?:your opponents|players|you) can't cast spells with the chosen name\.",
            r"spells with the chosen name can't be cast\.",
        ),
    ),
    Dummy(
        "chosen-name-cant-be-activated",
        "activated abilities of sources with the name chosen as this entered can't be activated"
        " (mana abilities excepted when the card says so)",
        "602.5",
        whole=(
            r"activated abilities of sources with the chosen name can't be activated"
            r"(?: unless they're mana abilities)?\.",
        ),
    ),
    Dummy(
        "entering-doesnt-trigger",
        "permanents of the stated kind entering don't cause abilities to trigger (their enters"
        " triggers, and other permanents' \"whenever ... enters\", don't trigger)",
        "603.6a",
        whole=(
            r"(?:creatures|permanents|nontoken creatures) entering (?:the battlefield )?don't cause abilities to trigger\.",
        ),
    ),
    Dummy(
        "target-damaged-this-turn",
        "a target that must be a creature dealt damage this turn (or one that dealt damage to its"
        " controller this turn): the game keeps per-object damage history for the turn",
        "601.2c",
        whole=(
            r"destroy target creature (?:an opponent controls )?that was dealt damage this turn\.",
            r"this deals \d+ damage to target creature that was dealt damage this turn\.",
            r"destroy target creature that dealt damage to you this turn\.",
        ),
    ),
    Dummy(
        "targets-from-single-graveyard",
        "the target cards must all be in the same graveyard (chosen as the spell or ability is put"
        " on the stack), then the instruction acts on them",
        "601.2c",
        whole=(
            r"exile up to (?:one|two|three|four|five|x) target cards from a single graveyard\.",
        ),
    ),
    Dummy(
        "graveyard-cards-untargetable",
        "cards in graveyards can't be chosen as targets of spells or abilities",
        "601.2c",
        whole=(r"cards in graveyards can't be the targets of spells or abilities\.",),
    ),
    # -- Reveals, ending the turn, land types ----------------------------------
    Dummy(
        "play-with-revealed",
        "the named players play with their hands (or the top card of their libraries) revealed: a"
        " hidden zone's card shown to all players for as long as this lasts",
        "400.2",
        whole=(
            r"(?:players|you|each player|your opponents) plays? with (?:their|your) hands? revealed\.",
            r"(?:players|you|each player) plays? with the top card of (?:their|your) librar(?:y|ies) revealed\.",
            r"play with your hand revealed\.",
        ),
    ),
    Dummy(
        "end-the-turn",
        "end the turn: exile every object on the stack, remove creatures from combat, then go to the"
        " cleanup step",
        "724.1",
        whole=(r"end the turn\.",),
    ),
    Dummy(
        "enchanted-land-is-basic-type",
        "enchanted land's land type is the named basic land type: it loses its other land types and"
        " rules-text abilities and has the basic type's mana ability",
        "305.7",
        whole=(r"enchanted land is an? (?:plains|island|swamp|mountain|forest)\.",),
    ),
    Dummy(
        "cast-not-in-first-turns",
        "this can't be cast during its caster's first, second or third turns of the game",
        "601.3",
        whole=(
            r"you can't cast this (?:spell )?during your first, second, or third turns of the game\.",
        ),
    ),
    # -- Libraries, abilities on the stack, mana, text changes -------------------
    Dummy(
        "owner-puts-top-or-bottom",
        "the object's owner puts it on the top or the bottom of their library, their choice as this"
        " resolves",
        "608.2d",
        whole=(
            r"target (?:creature|nonland permanent|permanent|artifact|creature or planeswalker|attacking creature)"
            r"'s owner puts it on (?:their choice of )?the top or bottom of their library\.",
            COST
            + r"the owner of target (?:nonland permanent|creature|permanent) puts it on their choice of the top or"
            r" bottom of their library\.",
        ),
    ),
    Dummy(
        "counter-activated-ability",
        "counter the target activated ability (mana abilities can't be targeted): it's removed from"
        " the stack and none of its effects happen",
        "701.6a",
        whole=(
            r"counter target activated ability(?: you don't control| an opponent controls| from an artifact source"
            r"| from an artifact, creature, enchantment, or land)?\.",
        ),
    ),
    Dummy(
        "shuffle-graveyard-into-library",
        "the named player shuffles all the cards from their graveyard into their library",
        "701.24a",
        whole=(
            r"(?:target player|each player|target opponent|its owner) shuffles their graveyard into their library\.",
        ),
    ),
    Dummy(
        "mana-of-different-colours",
        "add the stated amount of mana, each of a different colour, chosen as the ability resolves",
        "106.1a",
        whole=(COST + r"add (?:two|three) mana of different colors\.",),
    ),
    Dummy(
        "mana-in-any-combination",
        "add X mana in any combination of the named colours (X as the card defines it)",
        "106.1a",
        whole=(
            COST
            + r"add (?:x|two|three|four) mana in any combination of \{[wubrgc]\}(?:, \{[wubrgc]\})*,? and/or \{[wubrgc]\}\.",
        ),
    ),
    Dummy(
        "text-change-word",
        "change the text of the target: every instance of one colour word (or basic land type) used as"
        " such is replaced with another, chosen as it resolves",
        "612.2",
        whole=(
            r"change the text of target (?:spell or permanent|permanent|spell) by replacing all instances of one"
            r" (?:color word|basic land type) with another(?: or one basic land type with another)?(?: until end of turn)?"
            r"(?:\. \(this effect lasts indefinitely\.\))?\.",
        ),
    ),
    # -- Opening hand, tokens, anthems, blocks ----------------------------------
    Dummy(
        "reveal-from-opening-hand",
        "its owner may reveal this card from their opening hand once mulligans are done; the next"
        ' sentence ("if you do, ...") says what that does',
        "103.6",
        whole=(r"(?:you may )?reveal this (?:card )?from your opening hand\.",),
    ),
    Dummy(
        "create-mite-token",
        "create the stated number of 1/1 colorless Phyrexian Mite artifact creature tokens with toxic 1"
        ' and "This token can\'t block."',
        "111.1",
        whole=(
            r"create (?:a|two|three|x|that many) 1/1 colorless phyrexian mite artifact creature tokens? with toxic 1"
            r" and \"this token can't block\.\"\.?",
        ),
    ),
    Dummy(
        "enchanted-creatures-you-control-get",
        "creatures its controller controls that are enchanted (have an Aura attached) get the stated"
        " +N/+N",
        "613.4c",
        whole=(r"creatures you control that are enchanted get \+\d+/\+\d+\.",),
    ),
    Dummy(
        "target-must-be-blocked",
        "the target creature must be blocked this turn if able: a blocking requirement on the"
        ' defending player (related: must-be-blocked-if-able, built for "this")',
        "509.1c",
        whole=(r"target creature must be blocked this turn if able\.",),
    ),
    # -- Legend rule, land types, searching, phases (CR 704, 305, 701, 500) -------
    Dummy(
        "legend-rule-off",
        'the "legend rule" doesn\'t apply to the named permanents (or at all): its controller may keep'
        " two or more legendary permanents with the same name",
        "704.5j",
        whole=(
            r"(?:if there are exactly two permanents named this on the battlefield, )?the \"legend rule\" doesn't"
            r" apply(?: to (?:them|[a-z ]+ you control))?\.",
        ),
    ),
    Dummy(
        "nonbasic-lands-are-type",
        "nonbasic lands have the named basic land type instead of their other land types: they lose"
        " their rules-text abilities and have the basic type's mana ability (Blood Moon)",
        "305.7",
        whole=(r"nonbasic lands are (?:mountains|islands|swamps|forests|plains)\.",),
    ),
    Dummy(
        "players-cant-search-libraries",
        "players can't search libraries (this turn, if it says so): an instruction to search does"
        " nothing for them",
        "701.23a",
        whole=(r"players can't search libraries(?: this turn)?\.",),
    ),
    Dummy(
        "additional-beginning-phase",
        "an additional beginning phase (untap, upkeep, draw) is added directly after this phase",
        "500.8",
        whole=(r"there is an additional beginning phase after this phase\.",),
    ),
    Dummy(
        "cant-cast-during-combat",
        "the named players can't cast spells during combat",
        "601.3",
        whole=(r"(?:your opponents|players|each opponent) can't cast spells during combat\.",),
    ),
    Dummy(
        "any-number-of-target-players",
        "any number of target players (chosen as it's put on the stack) each do what the instruction"
        " says",
        "601.2c",
        whole=(r"any number of target players each [^.]+\.",),
    ),
    Dummy(
        "return-self-attached",
        "this Aura returns from the graveyard to the battlefield attached to the creature named,"
        " without targeting it",
        "303.4f",
        whole=(
            r"return this (?:card )?from your graveyard to the battlefield attached to"
            r" (?:that creature|a creature [^.]+)\.",
        ),
    ),
    Dummy(
        "exiled-name-cant-be-cast",
        "the named players can't cast spells with the same name as the card (or a card) exiled with"
        " this",
        "601.3",
        whole=(
            r"your opponents can't cast spells with the same name as (?:the exiled card|a card exiled"
            r" with (?:this|cardname))\.",
        ),
    ),
    Dummy(
        "counter-spell-that-targets",
        "counter target spell (or ability) that targets what is named: only such a spell can be"
        " chosen as the target",
        "701.6a",
        whole=(
            r"counter target (?:spell|instant spell|sorcery spell|instant or sorcery spell|spell or"
            r" ability|activated ability|activated or triggered ability) that targets [^.]+\.",
        ),
    ),
    Dummy(
        "lace-colour",
        "target spell or permanent becomes the colour named (its mana symbols unchanged): a colour"
        " change, layer 5",
        "105.3",
        whole=(r"target spell or permanent becomes (?:white|blue|black|red|green|colorless)\.",),
    ),
    Dummy(
        "change-target-of-spell",
        "change the target of target spell (or ability) with a single target, to this or another"
        " legal target",
        "115.7",
        whole=(
            r"change the target of target (?:spell|instant spell|instant or sorcery spell|spell or"
            r" ability)(?: that targets only [^.]+?| with a single target)(?: to (?:this|cardname))?\.",
        ),
    ),
    Dummy(
        "commander-creatures-have",
        "commander creatures their owner owns have the ability quoted (a Background's grant)",
        "903.3",
        whole=(r'commander creatures you own have ".+"\.',),
    ),
    Dummy(
        "planeswalkers-have-loyalty-ability",
        "planeswalkers you control have the loyalty ability quoted, activated as their own (CR 606)",
        "606.3",
        whole=(r'planeswalkers you control have "\[[+\-−]?(?:\d+|x)\]: .+"\.',),
    ),
    Dummy(
        "same-is-true-off-battlefield",
        "the previous sentence's effect also applies to the named spells you control and cards you"
        " own that aren't on the battlefield",
        "611.3",
        whole=(
            r"the same is true for (?:creature spells you control and creature cards|spells you control"
            r" and nonland cards) you own that aren't on the battlefield\.",
        ),
    ),
    Dummy(
        "pay-any-number-of-times",
        "the player may pay the cost named any number of times (or up to the number named); what"
        " follows counts the times it was paid",
        "118.1",
        whole=(
            r"(?:you may )?pay (?:\{[^}]+\})+ (?:any number of times|up to (?:two|three|four) times)\.",
        ),
    ),
    Dummy(
        "target-becomes-creature",
        "the target permanent (or each one matching) becomes a creature with the stated power and"
        " toughness, colours, creature types and abilities, keeping its other types where stated;"
        " until end of turn if stated, otherwise for as long as the effect lasts (layers 4 and 7b)",
        "613.1d",
        whole=(
            r"(?:until end of turn, )?(?:up to one |another )?(?:target|each|all) (?:(?!\bcopy\b)[^.])*?"
            r" becomes? an? (?:(?!\bcopy\b)[^.])*?\bcreatures?\b(?:(?!\bcopy\b)[^.])*\.",
        ),
    ),
    Dummy(
        "it-becomes-creature",
        'this permanent (or the one "it" names) becomes a creature with the stated power and'
        " toughness, creature types and abilities, from now on: an effect of a resolved ability with"
        " no duration lasts indefinitely (layers 4 and 7b)",
        "611.2c",
        whole=(
            r"(?:it|this(?: permanent| enchantment| artifact| land)?) becomes an? \d+/\d+"
            r" (?:(?!\bcopy\b)[^.])*?\bcreature\b(?:(?!\bcopy\b|\buntil\b)[^.])*\.",
        ),
    ),
    Dummy(
        "villainous-choice",
        "the player faces a villainous choice: they choose one of the two options, and everything in"
        " it is done (an impossible option may be chosen and done as far as possible)",
        "701.55a",
        whole=(
            r"(?:each opponent|target opponent|that player|an opponent) faces? a villainous choice - [^.]+(?:\.[^.]+)*\.",
            r"defending player faces a villainous choice - [^\"]+\.",
        ),
    ),
    Dummy(
        "shuffle-hand-into-library",
        "each named player shuffles the cards in their hand into their library (what follows, such"
        " as drawing that many, counts them)",
        "701.24a",
        whole=(r"each player shuffles (?:the cards from )?their hand into their library\.",),
    ),
    Dummy(
        "draw-that-many",
        "the player (or each player) of the previous instruction draws as many cards as it counted"
        " (cards discarded, shuffled in, put back), plus or minus one where stated",
        "608.2c",
        whole=(r"(?:then )?draws? that many cards(?: plus one| minus one)?\.",),
    ),
    Dummy(
        "saddles-crews-as-though-greater",
        "for saddle (and crew) costs, this creature's power counts as the number named greater",
        "702.171a",
        whole=(
            r"this(?: creature)? saddles mounts(?: and crews vehicles)? as though its power were \w+ greater\.",
            r"this(?: creature)? saddles mounts\.",
            r"this(?: creature)? crews vehicles as though its power were \w+ greater\.",
        ),
    ),
    Dummy(
        "assigns-no-combat-damage",
        "this creature assigns no combat damage this turn (or while the stated condition holds),"
        " though it still attacks or blocks",
        "510.1a",
        whole=(r"this(?: creature)? assigns no combat damage(?: this turn)?\.",),
    ),
    Dummy(
        "becomes-creature-with-quoted-ability",
        "this permanent (or the one named) becomes a creature with the stated power and toughness,"
        " colours, creature types and keywords, and has the quoted ability, keeping its other types"
        ' ("it\'s still a land"); until end of turn if stated, otherwise indefinitely (layers 4,'
        " 5, 6 and 7b; the man-lands, the Genju, Druid Class)",
        "613.1d",
        whole=(
            COST
            + r"(?:until end of turn, )?(?:if [^,.\"]+, )?(?:this(?: land| artifact| enchantment| vehicle"
            r"| permanent)?|it|enchanted [a-z]+|target [a-z ]+?) becomes an? (?:(?!\bcopy\b)[^.\"])*?"
            r"\bcreature\b(?:(?!\bcopy\b)[^.\"])* with (?:[^.\"]+ and )?\"[^\"]+\""
            r"(?: until end of turn)?\.?(?: it's still an? [a-z]+\.)?",
        ),
    ),
    Dummy(
        "damage-to-described-recipients",
        "the source deals the stated damage (a number, or X as the words define it; each amount to"
        " its own recipient where several are stated, Char, Arc Trail) to each"
        ' recipient the words describe: a group with a rider ("each creature that shares a colour'
        ' with it", "each opponent who chose silence"), a target with an unusual restriction, or'
        " the player or planeswalker named by the event; the damage grammar can't scope them",
        "120.3",
        whole=(
            r"(?:this|it)(?: creature| spell| permanent| land| artifact| enchantment)? deals"
            r" (?:\d+|x|x plus \d+) damage(?: divided evenly, rounded down,)? (?:to|among)"
            r" (?!(?:any target|you|target (?:creature|player|opponent|planeswalker|creature or"
            r" planeswalker|player or planeswalker)|each (?:other )?(?:creature|opponent|player))\.)"
            r"(?:(?!\binstead\b)[^.])+\.",
            r"target creature(?: you control)? deals damage equal to its power to (?:each other creature and"
            r" each opponent|each opponent|each other creature)\.",
        ),
    ),
    Dummy(
        "counters-on-described-recipients",
        "the stated number of +N/+N (or -N/-N) counters is put on each object the words describe (a"
        ' target with an unusual restriction, "each of up to X target creatures", "each creature'
        " that attacked this turn\"); the counter grammar can't scope them",
        "122.1",
        whole=(
            r"put (?:a|an|one|two|three|four|five|x|\d+) [+-]\d+/[+-]\d+ counters?(?: or an?"
            r" [+-]\d+/[+-]\d+ counter)? on (?!(?:target creature|this(?: creature)?|it|each creature"
            r" you control|target creature you control|each other creature you control)\.)"
            r"(?:(?!\binstead\b)[^.])+\.",
            r"put an? [+-]\d+/[+-]\d+ counter or an? [+-]\d+/[+-]\d+ counter on [^.]+\.",
        ),
    ),
    Dummy(
        "create-described-tokens",
        "the tokens are created as the words describe them where the token grammar can't: several"
        ' different tokens in one instruction, a number counted ("for each ..."), a named token, a'
        ' token with an odd colour ("that\'s all colors") or a quoted ability, or one created'
        " blocking",
        "111.2",
        whole=(
            r"create (?:a|an|one|two|three|four|five|x|\d+|that many) (?=[^.]*?(?:\btokens?,"
            r" (?:an?|two|three) |\bfor each\b|\bfor every\b|\bnamed\b|\ball colors\b|\"|\bblocking\b))"
            r"(?:(?!\binstead\b)[^.\"])*?"
            r"\btokens?\b(?:(?!\binstead\b)[^.\"]|\"[^\"]*\")*\.",
            r"(?:(?:you|each player|each opponent|target player|target opponent|that player|the player|that opponent|its owner|its controller|enchanted opponent|enchanted player|that attacking player|the attacking player|the exiled card's owner|defending player) (?:may )?)?creates? [a-z][^.,\"]*?(?:, [^.,\"]+?)?, an? (?:tapped )?legendary (?:[^.\"]|\"[^\"]*\")*?tokens?\b(?:[^.\"]|\"[^\"]*\")*\.",
            r"creates? (?:an?|one|two|three|x) (?:tapped )?\d+/\d+ [^.\"]*?tokens?\b[^.,\"]*, (?:and )?an? \d+/\d+ (?:[^.\"]|\"[^\"]*\")+\.",
            r"creates? (?:an?|two|three|x|\d+) (?:tapped )?\d+/\d+ (?:[a-z]+, )+and [a-z]+ [^.\"]*?tokens?\b(?:[^.\"]|\"[^\"]*\")*\.",
            r"creates? (?:[^.\"]|\"[^\"]*\")*?tokens? that(?:'s|'re| are) (?!a cop|cop)(?:[^.\"]|\"[^\"]*\")+\.",
            r"(?!you )(?:you|each player|each opponent|target player|target opponent|that player|the player|that opponent|its owner|its controller|enchanted opponent|enchanted player|that attacking player|the attacking player|the exiled card's owner|defending player) (?:may )?creates? (?!that many tokens|an? copy)(?:[^.\"]|\"[^\"]*\")*?tokens?\b(?! that's a copy| that are copies)(?:[^.\"]|\"[^\"]*\")*\.",
            r"creates? (?:that many|a number of|x minus one) (?:tapped )?(?:\d+/\d+ )?(?:[^.\"]|\"[^\"]*\")*?tokens?\b(?! that's a copy| that are copies)(?:[^.\"]|\"[^\"]*\")*\.",
            r"create a [^.\"]*?token with those characteristics\.",
        ),
    ),
    Dummy(
        "return-up-to-described",
        "up to the stated number of objects the words describe (a total mana value, different names,"
        " a chosen creature type, X as the words define it, several kinds of target each up to one)"
        " are returned where stated: to the battlefield or to a hand",
        "115.1",
        whole=(
            r"return up to (?:one|two|three|four|five|six|seven|x|\d+|that many) (?:(?!\binstead\b)[^.])+?"
            r" to (?:the battlefield|its owner's hand|their owners' hands|their owner's hand|your"
            r" hand)(?: tapped| under your control)?(?:, where x is [^.]+)?\.",
        ),
    ),
    Dummy(
        "attached-object-static",
        "a static ability of an Aura or Equipment that changes the object it's attached to in a way"
        " the grammar can't read: several changes in one sentence (\"gets +1/+1, is a Ninja in"
        ' addition to its other types"), a type or base power and toughness, a quoted ability, a'
        " restriction, or the same for each equipped or enchanted creature you control (layers 4-7)",
        "613.1",
        whole=(
            r"(?:equipped|enchanted) (?:creature|permanent|land|artifact|creatures you control|permanents"
            r" you control)(?:'s)? (?:has|have|gets?|gains?|is|are|can't|each get|deals|loses)"
            r" (?!(?:[+-]\d+/[+-]\d+|[a-z]+|[+-]\d+/[+-]\d+ and has [a-z]+)\.)"
            r"(?:(?!\binstead\b)[^.\"]|\"[^\"]*\")+\.?",
            # Two halves with opposite conditions on the creature (Gift of Fangs, Serra's Boon, Bonds of Faith,
            # Burden of Proof), only the wordings the engine builds: "gets +N/+M as long as it's <colour | card type
            # | subtype [you control]>. Otherwise, it gets -N/-M / can't attack or block / has base power and
            # toughness N/M and can't block <subtype>s."
            r"enchanted creature gets [+-]\d+/[+-]\d+ as long as it's (?:white|blue|black|red|green"
            r"|an? (?:artifact|enchantment|land)|an? [a-z]+(?: you control)?)\. otherwise, it (?:gets [+-]\d+/[+-]\d+"
            r"|can't attack or block|has base power and toughness \d+/\d+ and can't block [a-z]+s)\.",
        ),
    ),
    Dummy(
        "destroy-up-to-described",
        "up to the stated number of objects the words describe are destroyed (several kinds of"
        " target each up to one, X as the words define it, a target with an unusual restriction)",
        "701.8a",
        whole=(
            r"destroy up to (?:one|two|three|four|five|x|\d+) (?:(?!\binstead\b)[^.])+\.",
            r"destroy target (?:creature|artifact|enchantment|planeswalker|permanent)[^.]* that was dealt"
            r" damage this turn\.",
        ),
    ),
    Dummy(
        "move-described-target",
        "the target (or each target the words name) is destroyed, exiled or returned where stated;"
        ' an "if" after it is checked as the instruction resolves (CR 608.2c); its kind is described in a way'
        ' the target grammar can\'t scope ("target black or red permanent", "with the greatest'
        ' power among creatures on the battlefield", "that dealt damage to you this turn", "not'
        ' named this"), sometimes with every other object of the same name (CR 701.8a, 701.13a)',
        "115.1",
        whole=(
            r"(?:destroy|exile|return) target (?!(?:creature|artifact|enchantment|planeswalker|permanent"
            r"|nonland permanent|land|creature or planeswalker|artifact or enchantment)(?: an opponent"
            r" controls| you control| you don't control)?(?: to its owner's hand)?\.)"
            r"(?:(?!\binstead\b|\buntil\b)[^.])+\.",
        ),
    ),
    Dummy(
        "player-moves-own-objects",
        "the player named sacrifices, exiles or returns the objects the words describe from among"
        ' their own (they choose which, CR 701.21a for a sacrifice): "a creature or planeswalker'
        ' with the greatest mana value among ...", "half the permanents they control, rounded'
        ' down", "a card from their hand", "two land cards from their graveyard to the'
        ' battlefield", "all cards they own exiled with it"',
        "701.21a",
        whole=(
            r"(?:each player|that player|target player|target opponent|each opponent|each other player)"
            r" (?:sacrifices|exiles|returns) (?!an? (?:creature|permanent|land|artifact|enchantment|"
            r"nonland permanent|planeswalker)(?: of their choice)?\.)"
            r"(?:(?!\binstead\b|\bunless\b|\band (?:loses|gains|gets|draws|discards|puts|creates)\b|, then\b)[^.])+\.",
        ),
    ),
    Dummy(
        "enters-tapped-unless-early-turn",
        "this land enters tapped unless it's its controller's first, second or third turn of the"
        " game: a replacement on how it enters, checked as it enters",
        "614.1c",
        whole=(
            r"this(?: land)? enters tapped unless it's your first, second, or third turn of the game\.",
        ),
    ),
    Dummy(
        "control-searching-opponents",
        "you control each opponent while they search their library (Opposition Agent): you make"
        " their choices and see what they see for the search only",
        "723.1",
        whole=(r"you control your opponents while they're searching their libraries\.",),
    ),
    Dummy(
        "boast-twice",
        "creatures you control may activate boast abilities twice during each of your turns rather"
        " than once (Birgi): a change to boast's once-each-turn restriction",
        "702.142a",
        whole=(
            r"creatures you control can boast twice during each of your turns rather than once\.",
        ),
    ),
    Dummy(
        "effect-instead-if",
        "the stated instruction replaces the one before it if the condition after it holds as the"
        " spell or ability resolves (threshold, morbid, corrupted, metalcraft): a self-replacement"
        " effect, so only one of the two is carried out",
        "614.15",
        whole=(r"[^.\"]+? instead(?: of [^.\"]+?)? if [^.\"]+\.",),
    ),
    Dummy(
        "chain-copy-offer",
        "the named player (the target's controller, or that player) may do what's stated; if they"
        " do, they may copy this spell and may choose a new target for the copy, which carries the"
        " same offer",
        "707.10c",
        rider=(
            r"(?:then )?that [^.]+? may [^.]+\. if the player does, they may copy this spell and may choose"
            r" (?:a new target|new targets) for that copy\.",
            r"then that player may copy this spell and may choose new targets for the copy\.",
        ),
    ),
    Dummy(
        "for-each-moved-this-way",
        "once for each object the spell just exiled, destroyed or had sacrificed (as it last"
        " existed), do what's stated: usually its controller creates a token, searches or reveals",
        "608.2c",
        rider=(
            r"for each [^.,]+? (?:exiled|destroyed|sacrificed|returned|discarded|milled) this way, (?![^.]*\binstead\b)[^.]+\.",
        ),
    ),
    Dummy(
        "upkeep-pay-or-lose",
        "a delayed trigger at the beginning of your next upkeep: you may pay the stated cost; if you"
        " don't, you lose the game (the Pacts)",
        "603.7a",
        whole=(
            r"at the beginning of your next upkeep, pay (?:\{[^}]+\})+\. if you don't, you lose the game\.",
        ),
    ),
    Dummy(
        "mana-at-next-main-phase",
        "a delayed trigger at the beginning of your next main phase: add the stated mana (an amount"
        " equal to the countered spell's mana value, for example)",
        "603.7a",
        whole=(
            r"at the beginning of (?:your|the) next main phase(?: this turn)?, (?:you may )?add [^.]+\.",
            r"add (?:\{[^}]+\})+ at the beginning of your next main phase(?: this turn)?\.",
        ),
        rider=(
            r"at the beginning of (?:your|the) next main phase(?: this turn)?, (?:you may )?add [^.]+\.",
        ),
    ),
    Dummy(
        "enchant-described-object",
        "the Aura can target as a spell, and be attached to, only an object of the kinds the words"
        " list or describe (one of several types, colours or attached Auras)",
        "702.5a",
        whole=(r"enchant (?!player\.|opponent\.)[a-z][^.:\"]*?(?:,| or | with )[^.:\"]+\.",),
    ),
    Dummy(
        "return-with-lesser-mana-value",
        "the target card (or a card you choose) moves from the graveyard or hand where stated; its"
        " mana value has to be less than (or no more than) that of the object the trigger was about,"
        " as it last existed",
        "202.3",
        whole=(
            r"(?:return|put) [^.]*?(?:with|of) (?:equal or )?lesser mana value [^.]*?(?:to|onto) [^.]+\.",
            r"return to your hand target [^.]+? with (?:equal or )?lesser mana value\.",
        ),
    ),
    Dummy(
        "unless-pays-described-amount",
        "the instruction happens unless the named player pays {X} as it resolves, where X is counted"
        " from the game (a power, a mana value, a number of counters, a devotion)",
        "118.12a",
        whole=(
            r"[^.\"]+? unless (?:that player|its controller|their controller|any player|they|you) pays? \{x\}, where x is [^.]+\.",
        ),
    ),
    Dummy(
        "unless-name-is-shared",
        "do what's stated if the object that entered shares no name with the listed objects, checked"
        " as the trigger happens and again as it resolves (CR 603.4)",
        "201.2a",
        whole=(r"if (?:it|that [a-z]+) doesn't have the same name as [^.]+?, [^.]+\.",),
    ),
    Dummy(
        "copy-then-return-spell",
        "copy the target spell, then return the original from the stack to its owner's hand; you may"
        " choose new targets for the copy",
        "707.10",
        whole=(
            r"copy target [^.]+? spell, then return it to its owner's hand\. you may choose new targets for the copy\.",
        ),
    ),
    Dummy(
        "return-distinct-mana-values",
        "any number of target cards return to the battlefield; no two chosen targets may have the"
        " same mana value, and each is within the stated limit",
        "115.1",
        whole=(
            r"return (?:from your graveyard to the battlefield )?any number of target [^.]+? that each have a different"
            r" mana value [^.]+\.",
        ),
    ),
    Dummy(
        "keep-some-sacrifice-rest",
        "the named player chooses (or puts a counter on) the stated number of objects they control,"
        " then sacrifices the rest of that kind",
        "701.21a",
        whole=(
            r"(?:each player|that player|target player|each opponent|target opponent)(?: who [^.,]+?)? (?:chooses|puts an? [a-z]+ counter on)"
            r" [^.]+? they control(?:,)?(?: and| then) sacrifices the rest\.",
        ),
    ),
    Dummy(
        "restriction-while-counter-remains",
        "each object the counters were just put on can't attack (or do what's stated) for as long as"
        " it has that counter on it",
        "611.2b",
        whole=(
            r"(?:each of those [a-z]+|that [a-z]+|it) (?:can't|doesn't) [^.]+? for as long as it has an? [a-z]+ counter on it\.",
        ),
    ),
    Dummy(
        "reveal-until",
        "the player reveals cards from the top of their library until they reveal a card of the kind"
        " named (or as many as named); what is done with the revealed cards is read apart",
        "701.20a",
        whole=(
            r"(?:(?:you|target player|target opponent|each player|that player|its controller"
            r"|that creature's controller) )?reveals? cards from the top of (?:your|their) library"
            r" until (?:you|they) reveals? (?:an? |two |three |x )[^.,]*?\bcards?\b[^.,]*\.",
        ),
    ),
    # -- keywords with a cost in words, a described quality or X (22 Dec) --
    Dummy(
        "keyword-cost-in-words",
        "the keyword's cost is the stated action (pay life, reveal, sacrifice, move or remove a"
        " counter, or a choice of two costs), paid wherever that keyword's mana cost would be"
        " (related: morph-reveal-cost, cumulative-upkeep-action, equip-other-cost)",
        "118.1",
        whole=(r"(?:reconfigure|megamorph|madness|echo|unearth|disguise) - [^:.\"]+\.",),
    ),
    Dummy(
        "equip-described",
        'equip that may target only a creature you control with the stated quality; "equip'
        ' planeswalker" attaches to a planeswalker you control as though it were a creature'
        " (CR 702.6e)",
        "702.6c",
        whole=(
            r"equip [a-z][a-z', ]*? (?:\{[^}]+\})+\.",
            r"equipment you control have equip [a-z]+ (?:\{[^}]+\})+\.",
        ),
    ),
    Dummy(
        "protection-from-described",
        "protection from everything with the stated quality (a supertype, a mana value range, being"
        " cast this turn, a counter on it): it can't be damaged, enchanted, equipped, blocked or"
        " targeted by such objects",
        "702.16a",
        whole=(r"protection from [^.\"]+\.",),
    ),
    Dummy(
        "hexproof-from-described",
        "your opponents can't target this (or the objects named) with spells or abilities of the stated"
        " kind, or of any of the colours the object is",
        "702.11d",
        whole=(
            r"hexproof from [^.\"]+\.",
            r"[^.,\"]+? (?:has|have) hexproof from each of (?:its|their) colors\.",
        ),
    ),
    Dummy(
        "affinity-for-described",
        "this spell costs {1} less to cast for each object of the stated kind you control",
        "702.41a",
        whole=(r"affinity for [^.\"]+\.",),
    ),
    Dummy(
        "suspend-x",
        "suspend with X chosen as the card is exiled: it gets X time counters, X is part of the"
        " cost paid then, and X can't be 0",
        "702.62a",
        whole=(r"suspend x - (?:\{[^}]+\})+\. x can't be 0\.",),
    ),
    Dummy(
        "craft-with-described",
        "craft whose materials are the stated objects, exiled from among permanents you control and"
        " cards in your graveyard as part of the cost",
        "702.167a",
        whole=(r"craft with [^.\"{]+ (?:\{[^}]+\})+\.",),
    ),
    Dummy(
        "emerge-from-quality",
        "emerge that sacrifices a permanent with the stated quality instead of a creature; the cost"
        " is reduced by that permanent's mana value",
        "702.119b",
        whole=(r"emerge from [a-z ]+ (?:\{[^}]+\})+\.",),
    ),
    Dummy(
        "trample-over-planeswalkers",
        "attacking a planeswalker, this may assign its combat damage past the planeswalker's loyalty"
        " to the planeswalker's controller",
        "702.19c",
        whole=(r"trample over planeswalkers\.",),
    ),
    Dummy(
        "bloodthirst-x",
        "this enters with X +1/+1 counters on it, where X is the total damage your opponents have"
        " been dealt this turn",
        "702.54b",
        whole=(r"bloodthirst x\.",),
    ),
    Dummy(
        "modular-sunburst",
        "modular whose number is the number of colours of mana spent to cast this",
        "702.44c",
        whole=(r"modular - sunburst\.",),
    ),
    Dummy(
        "attack-cost-other-than-mana",
        "this creature can't attack (or block) unless you pay the stated cost as attackers (or"
        " blockers) are declared: sacrifice, return or discard what's named",
        "508.1h",
        whole=(
            r"this creature can't (?:attack|block|attack or block) unless you (?:sacrifice|return|discard|exile|tap) [^.\"]+\.",
        ),
    ),
    Dummy(
        "creatures-deal-damage-by-own-stat",
        "each creature named (one target, every creature of a kind, this one) is the source of damage"
        " equal to its own power or toughness, dealt to the recipient named, or to itself; its"
        " lifelink, deathtouch and other damage abilities apply",
        "120.7",
        whole=(
            r"(?:you may have )?[^.,\":]+? deals? damage equal to (?:its|their) (?:power|toughness)"
            r"(?: plus [a-z0-9]+)? to [^.,\"]+\.",
            r"[^.,\":]+? deals? damage to [^.,\"]+? equal to (?:its|their) (?:power|toughness)\.",
        ),
    ),
    Dummy(
        "base-pt-becomes-equal-to",
        "base power, toughness or both are set (layer 7b) to an amount: another creature's own"
        " values or a count; set once as it resolves if it lasts until end of turn, kept up to date"
        " if it is a static ability",
        "613.4b",
        whole=(
            r"[^.,\"]*?\bbase power(?: and toughness)?\b[^.,\"]*? equal to [^.,\"]+\.",
            r"[^.,\"]*? base power and toughness become equal to [^.,\"]+\.",
            r"[^.,\"]+?'s (?:base )?(?:power|toughness) becomes [^\"]+\.",
        ),
    ),
    Dummy(
        "others-enter-with-counters-scaled",
        "the objects of the stated kind enter with additional counters, one for each of the things"
        " counted as they enter: a replacement effect of this permanent on other permanents",
        "614.1c",
        whole=(
            r"[^.,\"]+? enters? with (?:an additional|a number of additional|[a-z]+ additional)"
            r" [^.,\"]*?counters? on (?:it|them) (?:for each|equal to) [^.\"]+\.",
        ),
    ),
    Dummy(
        "attack-or-block-cost-for-each",
        "the creatures named can't attack (or block) unless their controller pays the stated cost,"
        " mana, life or sacrificed permanents, once for each such creature as they are declared",
        "508.1h",
        whole=(
            r"[^.,\"]+? can't (?:attack|block)[^.,\"]*? unless their controller (?:pays|sacrifices)"
            r" [^.,\"]+? for each [^.\"]+\.",
        ),
    ),
    Dummy(
        "reselect-attacked-player-or-permanent",
        "you may choose anew which player, planeswalker or battle the attacking creature named is"
        " attacking; it isn't removed from combat and hasn't attacked a second time",
        "508.7",
        whole=(
            r"(?:for each (?:attacking creature|of them), )?you may reselect which player or permanent"
            r" (?:that creature|this|this creature|target [^.,]+?|it) is attacking\.",
            r"those creatures are now attacking [^.\"]+\.",
        ),
    ),
    Dummy(
        "becomes-stated-colour-or-type",
        "until end of turn the object named is the stated colour(s), creature type, or both, in place"
        ' of the ones it had unless the words say "in addition", with the stated base power and'
        " toughness and abilities where given"
        " (related: becomes-chosen-colour, target-becomes-creature)",
        "205.1a",
        whole=(
            rf"{_BECOMES_COLOUR_OR_TYPE} until end of turn\.",
            rf"until end of turn, {_BECOMES_COLOUR_OR_TYPE}\.",
        ),
    ),
)

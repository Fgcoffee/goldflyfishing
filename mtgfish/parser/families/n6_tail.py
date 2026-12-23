"""Family N6: one-shot effects, permissions and restrictions at the end of the
gap (CR 101.2, 603, 608, 701).

Placeholders only: each names one mechanic the engine doesn't do yet, with the
rule it follows. Patterns are matched against the whole instruction, lower case,
the card's name already "this", and only where nothing before them reads it.

BROAD at the end lists the kinds that name a class of effect the rules define (a
replacement effect, a restriction, a delayed trigger) rather than one card's
instruction. They come last, and a count of named cards should say how many rest
on them alone."""

from __future__ import annotations

import dataclasses

from ..dummies import Dummy

_N = r"(?:an?|one|two|three|four|five|six|seven|eight|nine|ten|x|that many|\d+)"
_WHO = (
    r"(?:you|each player|each opponent|each other player|target player|target opponent|that player|that opponent|they"
    r"|defending player|enchanted player|the active player|its controller|its owner|that attacking player"
    r"|the attacking player|the exiled card's owner|the player|an opponent|any other player|enchanted opponent"
    r"|any player|each friend|each foe)"
)
#: one sentence, quoted abilities allowed
_S = r"(?:[^.\"]|\"[^\"]*\")"
_COUNTER = r"(?:[+-]\d+/[+-]\d+|[a-z]+(?: strike)?)"

_KINDS = (
    # -- Tokens (CR 111) ----------------------------------------------------------
    Dummy(
        "create-token-of-named-card",
        "create the stated number of tokens that are the card with that name in the Oracle card"
        " reference: all its characteristics, none stated in the text",
        "111.11",
        whole=(
            rf"(?:{_WHO} (?:may )?)?creates? {_N} (?:tapped )?"
            r"(?!(?:creature|artifact|enchantment|token|copy)\b)(?:(?!\b(?:creature|artifact|enchantment|copy|copies|that's|that|named|with)\b)"
            r"[a-z',\- ])+ tokens?\.",
        ),
    ),
    # -- Life, damage, winning ------------------------------------------------------
    Dummy(
        "deals-event-amount-of-damage",
        "the object named deals damage equal to the damage or life the event names (that much, or"
        " twice that much) to the stated recipient",
        "120.3",
        whole=(
            rf"(?:you may have )?[^.,\"]+? deals? (?:that much|twice that much) damage to {_S}+\.",
            r"[^.,\"]+? deals? damage equal to the excess to [^.\"]+\.",
        ),
    ),
    Dummy(
        "deals-counted-damage",
        "the object named deals damage equal to a number the words count, worked out as the effect"
        " applies, to the stated recipient or recipients",
        "608.2h",
        whole=(
            r"[^.,\"]+? deals? damage (?:to [^.\"]+? )?equal to [^.\"]+\.",
            r"[^.,\"]+? deals? damage equal to [^.\"]+? to [^.\"]+\.",
            r"[^.,\"]+? deals? x damage to [^.\"]+, where x is [^.\"]+\.",
            r"[^.,\"]+? deals? x damage to [^.\"]+ and x damage to [^.\"]+, where x is [^.\"]+\.",
        ),
    ),
    Dummy(
        "life-change-counted",
        "the players named gain or lose an amount of life the words count (that much, equal to a"
        " number, X plus or times a number)",
        "119.3",
        whole=(
            rf"(?:(?:the )?other chosen player|that source's controller|{_WHO})(?: also)? (?:may )?(?:gains?|loses?)"
            r" (?:that much|twice that much|(?:half )?x(?: plus \w+| minus \w+)?|(?:two|three) times x) life[^.\"]*\.",
            rf"{_WHO} (?:may )?(?:gains?|loses?) (?:an amount of )?life equal to [^.\"]+\.",
            rf"{_WHO} (?:may )?(?:gains?|loses?) life rather than [^.\"]+\.",
            rf"{_WHO} (?:may )?(?:gains?|loses?) \d+ life (?:for each|plus an additional) [^.\"]+\.",
            r"you gain half x life and draw half x cards\.",
        ),
    ),
    Dummy(
        "life-total-set-by-words",
        "a player's life total becomes the stated number or the life totals are handed out again:"
        " each gains or loses the difference (CR 119.5)",
        "119.5",
        whole=(
            r"(?:you|[^.,\"]+?) loses? all but \w+ life\.",
            r"it becomes equal to your starting life total\.",
            r"redistribute any number of players' life totals\.",
        ),
    ),
    Dummy(
        "described-players-lose-the-game",
        "each player the words describe loses the game",
        "104.3e",
        whole=(
            r"(?:each (?:opponent|player)|that player|target player|they)(?: (?:who|with|this)[^.,\"]+?)? loses? the game[^.,\"]*\.",
        ),
    ),
    Dummy("game-is-a-draw", "the game ends as a draw", "104.4c", whole=(r"the game is a draw\.",)),
    Dummy(
        "described-players-act",
        "each player the words pick out (by what they control, hold, have lost or have had done to"
        " them) follows the instruction; who qualifies is worked out as the effect applies",
        "608.2h",
        whole=(
            r"(?:each|target) (?:other )?(?:opponent|player)s? (?:who|with|other than|dealt|and)\b[^.,\"]*?"
            rf" (?:loses?|gains?|draws?|discards?|sacrifices?|creates?|mills?|skips?|exiles?|puts?|chooses?|gets?|scries|tops?)\b{_S}*\.",
            r"(?:you and )?(?:another |each other )target player each [^.\"]+\.",
            rf"each (?:friend|foe) {_S}+\.",
            rf"(?:target|that|the|enchanted) [a-z' ]+?'s controller (?:(?!\binstead\b){_S})+\.",
            rf"(?:target opponent|target player|that player) may have you {_S}+\.",
        ),
    ),
    # -- Turns, phases, steps ---------------------------------------------------------
    Dummy(
        "several-extra-turns",
        "the player named takes more than one extra turn, or one for each of something counted: the"
        " turns are added after this one, the last added taken first",
        "500.7",
        whole=(
            rf"(?:{_WHO} )?takes? (?:two|three|x|that many) extra turns after this one\.",
            r"for each [^.,\"]+, take an extra turn after this one\.",
        ),
    ),
    Dummy(
        "additional-steps",
        "the turn gets the stated number of additional steps of the named kind, straight after the"
        " step or phase named",
        "500.9",
        whole=(
            rf"{_WHO} gets? (?:an|that many|two|x) additional [a-z]+ steps? after this (?:step|phase)\.",
        ),
    ),
    Dummy(
        "end-the-combat-phase",
        "the combat phase ends at once",
        "724.2",
        whole=(r"end the combat phase\.",),
    ),
    Dummy(
        "reverse-turn-order",
        "turn order runs the other way from now on",
        "103.1",
        whole=(r"reverse the game's turn order\.",),
    ),
    # -- Countering, copying, retargeting ----------------------------------------------
    Dummy(
        "counter-described-target",
        "counter the targeted spell or ability of the kinds described (activated or triggered ability,"
        " a spell of a stated colour, mana value, name or history)",
        "701.6a",
        whole=(r"counter (?:up to \w+ )?target [^.,\"]+(?:, [^.\"]+)?\.",),
    ),
    Dummy(
        "counter-that-unless-pays",
        "counter the spell or ability the event names, or each one described, unless its controller"
        " pays the stated cost",
        "701.6a",
        whole=(
            r"counter (?:that|the) [^.\"]+\.",
            r"counter all [^.\"]+\.",
            r"for each spell and ability your opponents control, counter it unless its controller pays [^.\"]+\.",
        ),
    ),
    Dummy(
        "copy-described",
        "copy the spell or ability named, as often as stated and under the control of the player named;"
        " new targets may be chosen only where the words say so",
        "707.10",
        whole=(
            r"copy (?:it|that [^.\"]+)\.",
            r"the controller of target [^.\"]+ copies it\.",
        ),
    ),
    Dummy(
        "targets-changed-as-described",
        "change a target of the spell or ability named, or choose new targets for several, each to a"
        " legal target as described",
        "115.7",
        whole=(
            r"(?:you may )?change (?:a|the) targets? of target [^.\"]+\.",
            r"change (?:the|that spell's) target to [^.\"]+\.",
            r"(?:you may )?choose new targets for any number of [^.\"]+\.",
            r"if [^,\"]+, (?:reselect its target|change (?:that spell's|the) target)[^.\"]*\.",
            r"reselect its target at random\.",
        ),
    ),
    # -- Choices -------------------------------------------------------------------------
    Dummy(
        "choose-targets-for-later",
        "choose the stated number of targets of the stated kind; a later sentence acts on them",
        "601.2c",
        whole=(
            r"choose (?:up to )?(?:\w+ |any number of )?(?:other |another )?target [^.\"]+\.",
            r"for each [^.,\"]+, choose (?:up to )?\w+ target [^.\"]+\.",
        ),
    ),
    Dummy(
        "choose-counter-kind",
        "choose a kind of counter on the object or player named; a later instruction adds or removes one"
        " of that kind",
        "122.1",
        whole=(
            r"(?:for each [^.,\"]+, )?choose a (?:kind of )?counter [^.\"]+\.",
            r"(?:you may )?(?:put|give) [^.\"]*?another counter of that kind[^.\"]*\.",
            r"(?:you may )?put (?:a|an additional) counter of that kind on [^.\"]+\.",
            r"(?:for each kind of counter on [^.,\"]+, )(?:you may )?put [^.\"]+\.",
            r"remove that counter from that permanent[^.\"]*\.",
        ),
    ),
    Dummy(
        "choose-from-stated-words",
        "a player chooses one of the words listed (a keyword, a direction, a quality, friend or foe) as"
        " the effect applies; later text says what each choice does",
        "608.2d",
        whole=(
            rf"(?:for each player, )?(?:(?:then )?{_WHO} )?chooses? (?!target\b|up to\b|any\b|that\b|which\b|new\b|one of\b|an? )"
            r"[a-z0-9' ]+?(?:, [a-z0-9' ]+?)*,? or [a-z0-9' ]+\.",
            rf"(?:{_WHO} )?chooses? one of (?:them|those [a-z]+)[^.\"]*\.",
        ),
    ),
    Dummy(
        "choose-stated-quality",
        "choose a card name or a creature type, with the exceptions stated; later text refers to it",
        "608.2d",
        whole=(r"choose an? (?:[a-z]+ )?(?:card name|creature type)(?: other than [a-z ]+)?\.",),
    ),
    Dummy(
        "choose-objects-described",
        "the player named chooses the stated number of objects as the effect applies; the choice doesn't"
        " target",
        "608.2d",
        whole=(
            rf"(?:for each [^.,\"]+, )?(?:starting with [^.,\"]+, )?(?:(?:then )?{_WHO} )?chooses? (?:up to |the same number of )?"
            rf"(?:any number of |{_N} |another )?(?!target\b)[^.\"]*?(?:creatures?|permanents?|lands?|artifacts?|cards?|opponent|player|counters?)\b[^.\"]*\.",
        ),
    ),
    Dummy(
        "secret-number-or-bid",
        "players bid life, or choose numbers in secret and reveal them together; the highest or lowest"
        " is what later text uses",
        "608.2d",
        whole=(
            r"each player may bid life(?: for [^.\"]+)?\.",
            r"you start the bidding with a bid of [^.\"]+\.",
            r"in turn order, each player may top the high bid\.",
            r"the bidding ends if the high bid stands\.",
            r"the high bidder loses life equal to the high bid and [^.\"]+\.",
            r"each player secretly chooses a number[^.\"]*\.",
        ),
    ),
    Dummy(
        "players-pay-into-shared-x",
        "in turn order each player may pay any amount of mana; X is the total paid",
        "101.4",
        whole=(
            r"starting with you, each player may pay any amount of mana\.",
            r"each player searches their library for up to x [^.\"]+, where x is the total amount of mana paid this way\.",
        ),
    ),
    # -- Keyword actions with a number or a player the words give -------------------------
    Dummy(
        "keyword-action-as-described",
        "do the keyword action named with the number, the times or the player the words give (bolster,"
        " support, incubate, connive, endure, monstrosity, investigate, blight, airbend, manifest,"
        " clash, recruit, explore, time travel, fight, scry, venture, phase out)",
        "701.1",
        whole=(
            rf"(?:(?:{_WHO}|target [^.,\"]+?|it|this|that creature|each opponent) )?(?:may )?(?:bolsters?|supports?|incubates?|connives?|endures?"
            r"|monstrosity|investigates?|blights?|airbends?|recruits?|explores?|fights?|manifests?|scry|scries|surveils?|time travel)"
            r"(?: [^.\"]+)?\.",
            r"clash with (?:defending player|an opponent|target opponent)\.",
            r"(?:[^.,\"]+? )?phases? out(?: at end of combat)?\.",
            r"(?:the exiled card's owner|its controller|that player) manifests dread\.",
            r"[^.,\"]*? fight each other\.",
        ),
    ),
    # -- Attaching ----------------------------------------------------------------------------
    Dummy(
        "move-attachment",
        "attach the Auras or Equipment named to the object or player named, if they can legally be"
        " attached to it",
        "701.3a",
        whole=(
            r"(?:you may )?attach (?!this to target creature you control\.)[^.\"]+ to [^.\"]+\.",
        ),
    ),
    # -- Counters ---------------------------------------------------------------------------------
    Dummy(
        "put-stated-counters",
        "put the stated number of counters of the stated kind on the objects described",
        "122.1",
        whole=(
            rf"(?:{_WHO} )?puts? {_N} {_COUNTER} counters? on (?:(?! and (?:this|it|you|they) )[^.\"])+?(?: or remove one from it)?\.",
            r"put your choice of [^.\"]*?counters?[^.\"]* on [^.\"]+\.",
            rf"put (?:its|this's|their) {_COUNTER} counters on [^.\"]+\.",
            r"put one of each of those kinds of counters on [^.\"]+\.",
            r"put an? [^.\"]*?counter and an? counter from among [^.\"]+ on [^.\"]+\.",
            r"put a number of [^.\"]+? counters on [^.\"]+\.",
        ),
    ),
    Dummy(
        "remove-counters-from-described",
        "remove the stated counters from the objects named, or all of them",
        "122.1",
        whole=(rf"removes? (?:up to {_N} |all |{_N} )?(?:{_COUNTER} )?counters? from [^.\"]+\.",),
    ),
    Dummy(
        "enters-with-several-kinds-of-counters",
        "this enters with one counter of each kind listed, or with the stated number of different"
        " counters from the list",
        "614.1c",
        whole=(
            r"this(?: [a-z]+)? enters with an? [^.\"]+? counter, an? [^.\"]+? counter[^.\"]* on it\.",
            r"this(?: [a-z]+)? enters with your choice of two different counters on it from among [^.\"]+\.",
        ),
    ),
    Dummy(
        "cast-creature-enters-with-counters",
        "the creature the spell being cast becomes (or each creature named) enters with the stated"
        " counters on it",
        "614.1c",
        whole=(
            r"that (?:creature|permanent) enters with [^.\"]+? counters? on it(?:, where x is [^.\"]+)?\.",
            r"(?:[^.,\"]+? )?enters with an additional x [^.\"]+? counters on it, where x is [^.\"]+\.",
            r"(?:for each kind of counter on this, )[^.,\"]+ enters with a counter of that kind on it\.",
        ),
    ),
    # -- Combat ----------------------------------------------------------------------------------------
    Dummy(
        "becomes-blocked",
        "the attacking creatures named become blocked though nothing blocks them: they deal no combat"
        " damage unless they have trample",
        "509.1h",
        whole=(r"[^.,\"]*?attacking creatures? becomes? blocked\.",),
    ),
    Dummy(
        "blocks-or-attacks-as-told",
        "the creatures named attack or block the player or creature named if able, or may attack only"
        " the player named",
        "508.1d",
        whole=(
            r"(?:until [^,\"]+, )?[^.,\"]+? (?:attacks?|blocks?) [^.\"]+? if able\.",
            r"(?:until [^,\"]+, )?each player may attack only [^.\"]+\.",
        ),
    ),
    Dummy(
        "attack-tax-for-a-time",
        "until the stated time, creatures can't attack (you) or block unless their controller pays the"
        " cost for each",
        "508.1h",
        whole=(
            r"(?:until|this|as long as)[^,\"]*, creatures can't (?:attack|block)[^.\"]* unless their controller pays [^.\"]+\.",
        ),
    ),
    Dummy(
        "assigns-combat-damage-as-told",
        "combat damage is assigned by the player, or by the number, the words name in place of the"
        " attacking player or the creature's power",
        "510.1a",
        whole=(
            r"[^.\"]+? assigns combat damage [^.\"]+\.",
            r"rather than the attacking player, you assign [^.\"]+\.",
            r"you can divide that creature's combat damage [^.\"]+\.",
            r"[^.\"]*?you may (?:assign this creature's combat damage divided|have it assign its combat damage) [^.\"]+\.",
        ),
    ),
    # -- What an object becomes, for a time or for good --------------------------------------------------
    Dummy(
        "becomes-saddled-or-crewed",
        "the permanent named becomes saddled until end of turn, or an artifact creature as though crewed",
        "702.171b",
        whole=(r"[^.,\"]+? becomes saddled(?: until end of turn)?[^.\"]*\.",),
    ),
    Dummy(
        "no-longer-suspected-or-goaded",
        "the creatures named are no longer goaded, suspected or attached to that designation",
        "701.15a",
        whole=(
            r"(?:then )?[^.,\"]+? (?:is|are) no longer (?:goaded|suspected|renowned|monstrous)\.",
        ),
    ),
    Dummy(
        "becomes-stated-characteristics",
        "the objects named become what the words say (card types, creature types, colours, a name, base"
        " power and toughness, abilities), keeping what they were only where the words say so",
        "205.1a",
        whole=(
            rf"(?:until [^,\"]+, |if [^,\"]+, )?(?!(?:if|when|whenever|as long as|until|as)\b)[^.,\"]+? (?:each )?(?:becomes?|are|is) (?:an? |all |that |saddled ){_S}+\.",
            rf"(?:until [^,\"]+, )?[^.,\"]+? (?:each )?becomes? \d+/\d+ {_S}+\.",
            rf"(?:you may )?have [^.\"]+? become {_S}+\.",
            r"(?:until [^,\"]+, )?all [^.\"]+? become [^.\"]+ and all [^.\"]+? become [^.\"]+\.",
        ),
    ),
    Dummy(
        "loses-stated-ability",
        "the object named loses the keyword ability, the quoted ability, or the creature types stated for"
        " the stated time",
        "613.1f",
        whole=(
            rf"(?:until end of turn, )?(?!(?:if|when|whenever|as long as|until|as)\b)[^.,\"]+? loses? (?!the game|(?:all but )?[\w,]+ life|life|that much|all poison|all unspent){_S}+\.",
        ),
    ),
    # -- Mana ------------------------------------------------------------------------------------------------
    Dummy(
        "adds-mana-described",
        "the player named adds mana of a type or amount the words work out (a type the land could or did"
        " produce, the chosen colour, an amount for each of something)",
        "106.4",
        whole=(
            rf"(?:(?:a player of your choice|{_WHO}) )?adds? [^.\"]*?(?:\{{[wubrgcs]\}}|\bmana\b)[^.\"]*\.",
            r"for each [^.,\"]+, add [^.\"]+\.",
            r"double the amount of each type of unspent mana you have\.",
            r"(?:then )?that player loses all unspent mana and you add [^.\"]+\.",
        ),
    ),
    # -- Drawing, hands, libraries ------------------------------------------------------------------------------
    Dummy(
        "draws-counted-cards",
        "the player named draws a number of cards the words count, worked out as the effect applies",
        "121.2",
        whole=(
            rf"(?:mill a card, then )?(?:(?:the )?{_WHO} )?draws? (?:cards equal to|x cards|half x cards|that many cards|(?:an )?additional cards?)[^.\"]*\.",
            r"if [^,\"]+, draw another card\.",
        ),
    ),
    Dummy(
        "discards-counted-cards",
        "the player named discards a counted number of cards or their whole hand, then does what follows",
        "701.9a",
        whole=(
            rf"{_WHO} discards (?:cards equal to|all the cards in|their hand|a third of|two cards|x cards)[^.\"]*\.",
        ),
    ),
    Dummy(
        "player-reveals-hand",
        "the player named reveals their hand, or lets you look at it; a card is chosen from it by you",
        "701.20a",
        whole=(
            rf"{_WHO} reveals? their hand\.",
            r"(?:you may )?(?:look at|reveal) (?:that player's|your|target opponent's) hand\.",
            r"you choose an? [^.\"]*?card from it\.",
        ),
    ),
    Dummy(
        "look-at-counted-top-cards",
        "look at (or reveal, or exile) a counted number of cards from the top of a library, or the top"
        " card of each",
        "701.20e",
        whole=(
            r"(?:you may )?(?:look at|reveal|exile) (?:that many cards from |the top (?:\w+ )?cards? of (?:each|that) )[^.\"]+\.",
            rf"{_WHO} exiles the top (?:\w+ )?cards? of their library\.",
            r"you may look at an additional \w+ cards each time you surveil\.",
        ),
    ),
    Dummy(
        "described-player-searches",
        "the players named search a library for the cards described and put them where stated, then"
        " shuffle",
        "701.23a",
        whole=(
            rf"(?:each of them|each friend|{_WHO}) (?:loses \d+ life, )?searches (?:their|its) library for [^.\"]+\.",
            r"(?:if [^,\"]+, )?search [^.,\"]+(?:, [^.,\"]+)*,? and [^.\"]+? for [^.\"]+\.",
            r"search your library for up to two [^.\"]+\.",
        ),
    ),
    # -- Face down, doors, dungeons and other designations -----------------------------------------------------------
    Dummy(
        "turn-described-face-down-or-up",
        "turn the permanents or exiled cards named face down or face up; face-down ones are 2/2 creatures"
        " unless the words say otherwise",
        "708.2",
        whole=(
            rf"(?:{_WHO} )?turns? [^.\"]+? face (?:down|up)[^.\"]*\.",
            r"they're 2/2 [^.\"]+ creatures\.",
            rf"{_WHO} turns? face (?:up|down) [^.\"]+\.",
        ),
    ),
    Dummy(
        "unlock-locked-door",
        "unlock a locked door of a Room you control, for no mana",
        "709.5f",
        whole=(r"(?:[^.\"]+? or )?unlock a locked door [^.\"]+\.",),
    ),
    Dummy(
        "player-becomes-designated",
        "the player named becomes the monarch (or takes the initiative)",
        "725.1",
        whole=(rf"{_WHO} becomes the monarch\.",),
    ),
    Dummy(
        "players-gain-control-around-the-table",
        "each player gains control of permanents of the player beside them, or the player named gains"
        " control of the object named",
        "613.1b",
        whole=(
            r"each player gains control of [^.\"]+\.",
            r"[^.,\"]+? gains control of (?!target\b)[^.\"]+\.",
        ),
    ),
    # -- Costs and permissions ------------------------------------------------------------------------------------------
    Dummy(
        "ward-other-cost",
        "ward whose cost is something other than mana or life alone (an action, counters, or a choice of"
        " costs)",
        "702.21a",
        whole=(r"ward - [^.\"]+\.",),
    ),
    Dummy(
        "keyword-cost-reduced-as-described",
        "the keyword ability's own cost is reduced (or varies) by the amount the words count",
        "601.2f",
        whole=(r"[a-z]+ (?:\{[^}]+\})+\. this (?:ability|cost) (?:costs|is reduced) [^\"]+\.",),
    ),
    Dummy(
        "x-value-limited",
        "the value chosen for X is limited: it can't be 0, can't be more than the number stated, or may be"
        " paid only with the mana stated",
        "107.3a",
        whole=(
            r"x can't be [^.\"]+\.",
            r"spend only [a-z/ ]+ mana on x\.",
        ),
    ),
    Dummy(
        "cost-paid-another-way",
        "a cost may be paid in the stated way in place of mana",
        "118.9",
        whole=(
            r"rather than pay [^.\"]+\.",
            r"(?:as long as [^,\"]+, )?you may pay (?:\{[^}]+\})+ to cast this(?: spell)?\.",
            r"[^.,\"]+? may be cast without paying its mana cost\.",
            r"the next spell [^.\"]+ can be cast without paying its mana cost\.",
        ),
    ),
    Dummy(
        "cast-as-though-flash-described",
        "the spells named may be cast (or cards played) any time you could cast an instant",
        "601.3b",
        whole=(r"[^.\"]+? (?:cast|played?)\b[^.\"]* as though (?:it|they) had flash[^.\"]*\.",),
    ),
    Dummy(
        "costs-cant-be-paid-with",
        "players can't pay the stated cost (life, sacrifices) to cast spells or activate abilities",
        "118.3",
        whole=(r"players can't pay life [^.\"]+\.",),
    ),
    Dummy(
        "loyalty-permission-described",
        "loyalty abilities may be activated at a time, or as often, as the words say",
        "606.3",
        whole=(r"[^\"]*?you may activate (?:its |one of its )?loyalty abilit(?:y|ies)[^\"]*\.",),
    ),
    # -- Triggers made by an effect -----------------------------------------------------------------------------------------
    Dummy(
        "delayed-trigger-described",
        "a delayed triggered ability made by the effect: each time (or the next time) the event happens"
        " within the stated time, do the stated instruction",
        "603.7a",
        whole=(
            # the time must close the event: a printed trigger whose instruction says "this turn"
            # is the card's own trigger, not one the effect makes
            rf"(?:whenever|when) [^,\"]+?(?:, [^,\"]+, or [^,\"]+?)? (?:this turn|this combat|this way), {_S}+\.",
            rf"this turn, (?:whenever|when) [^\"]+?, {_S}+\.",
            rf"at the beginning of (?:the|your) next [^,\"]+, {_S}+\.",
            rf"at end of combat, {_S}+\.",
            rf"when (?:that|those) [^,\"]+, {_S}+\.",
            rf"(?!(?:when|whenever)\b)(?:{_S}+? )?at end of combat\.",
        ),
    ),
    # -- Text and characteristics of cards ------------------------------------------------------------------------------------
    Dummy(
        "text-changed-as-described",
        "the text of the objects named is changed as described: words swapped, text boxes exchanged, or"
        " another card's text gained",
        "612.1",
        whole=(
            r"(?:for as long as [^,\"]+, )?exchange the text boxes of [^.\"]+\.",
            r"all instances of [^.\"]+ are changed to [^.\"]+\.",
            r"change the text of [^.\"]+\.",
            r"(?:as long as [^,\"]+, )?[^.,\"]+? has the full text of that card[^\"]*(?:\"[^\"]*\")?\.?",
        ),
    ),
    Dummy(
        "power-exchanged-for-a-time",
        "the powers of the two creatures named are exchanged for the stated time",
        "701.12",
        whole=(r"exchange its power and the power of [^.\"]+\.",),
    ),
    Dummy(
        "deck-or-command-zone-rule",
        "changes how the deck is built, or what counts for your commander's colour identity",
        "903.4",
        whole=(
            r"as you create your deck, [^.\"]+\.",
            r"if this is your commander, [^.\"]+\.",
        ),
    ),
    Dummy(
        "coin-flips-come-up-heads",
        "the coins named come up heads, and you win those flips",
        "705.1",
        whole=(r"[^\"]*?coins? come up heads[^.\"]*\.",),
    ),
    Dummy(
        "devotion-increased",
        "your devotion to each colour and combination of colours is one higher",
        "700.5",
        whole=(r"your devotion to [^.\"]+ is increased by \w+\.",),
    ),
    Dummy(
        "described-player-wins",
        "you win the game if the stated thing is true",
        "104.2b",
        whole=(r"(?:if you do, )?you win the game if [^.\"]+\.",),
    ),
    Dummy(
        "gives-emblem",
        "the player named (not you) gets an emblem with the quoted ability",
        "114.1",
        whole=(rf"(?:{_WHO}) gets an emblem with \"[^\"]+\"\.?",),
    ),
    Dummy(
        "repeat-process",
        "do the instructions before this one again, for the things named or as long as the stated thing"
        " is true",
        "608.2c",
        whole=(r"(?:if [^,\"]+, )?(?:that player )?repeats? this process[^.\"]*\.",),
    ),
    Dummy(
        "x-defined-by-words",
        "X isn't chosen: it is the number the words count",
        "107.3c",
        whole=(r"x is [^.\"]+\.",),
    ),
    Dummy(
        "round-each-time",
        "each fraction in the instructions before this one is rounded the way stated",
        "107.1a",
        whole=(r"round (?:up|down) each time\.",),
    ),
    Dummy(
        "mana-spending-described",
        "the mana may be spent only on what the words describe",
        "106.6",
        whole=(
            r"spend this mana only to [^.\"]+\.",
            r"no more than one mana of each color may be spent this way\.",
        ),
    ),
    Dummy(
        "player-may-pay-described",
        "the player named may pay the stated cost as the effect applies; later text says what follows if"
        " they do or don't",
        "118.12",
        whole=(rf"{_WHO} may pay [^.\"]+\.",),
    ),
    Dummy(
        "unattach-equipment",
        "the Aura or Equipment named stops being attached and stays on the battlefield",
        "701.3d",
        whole=(r"unattach [^.\"]+\.",),
    ),
    Dummy(
        "look-at-face-down",
        "look at the face of the targeted face-down permanent",
        "701.20e",
        whole=(r"look at target face-down [^.\"]+\.",),
    ),
    Dummy(
        "tap-or-untap-described",
        "the player named taps or untaps the stated number of permanents of the stated kind",
        "701.26a",
        whole=(
            rf"{_WHO} (?:may )?(?:taps?|untaps?) (?:or untaps? )?[^.\"]+\.",
            r"untap up to x [^.\"]+\.",
        ),
    ),
    Dummy(
        "goad-described",
        "the creatures named are goaded",
        "701.15a",
        whole=(r"goad (?!target creature\.)[^.\"]+\.",),
    ),
    Dummy(
        "additional-cost-for-group",
        "the spells or abilities named cost something more than mana, in addition to their other costs",
        "118.8",
        whole=(
            r"[^\"]+? costs? an additional (?:\"[^\"]+\"|\[[^\]]+\]) to (?:cast|activate)[^.\"]*\.",
            r"as an additional cost to cast [^,\"]+? spells, you may [^.\"]+\.",
            r"this(?: spell)? costs \d+ life more to cast [^.\"]+\.",
            r"as an additional cost to cast this spell, choose [^.\"]+\.",
        ),
    ),
    Dummy(
        "described-creature-deals-damage",
        "the creatures or permanents named, not this one, deal the stated damage to the stated recipient",
        "120.3",
        whole=(
            rf"(?:target creature|each enchantment|each [a-z]+)[^.,\"]*? deals {_S}*?damage to {_S}+\.",
        ),
    ),
    Dummy(
        "keywords-by-own-quality",
        "each object named has (or gains) the keyword that goes with a quality it has, one check for each"
        " quality listed",
        "613.1f",
        whole=(r"[^\"]+? (?:has|gains?|gets?) [^.\"]+? if it(?:'s| has) [^.\",]+, [^.\"]+\.",),
    ),
    Dummy(
        "gets-counted-bonus",
        "the creature named gets a power and toughness bonus whose size the words count",
        "613.4c",
        whole=(
            r"[^.,\"]+? gets? [+-](?:x|\d+)/[+-](?:x|y|\d+), where x is [^.\"]+\.",
            r"(?:until end of turn, )?[^.,\"]+? gets? [+-]\d+/[+-]\d+ for (?:each|every) [^\"]+\.",
        ),
    ),
    Dummy(
        "must-target-flagbearer",
        "an opponent choosing targets has to choose at least one object of the stated kind if able",
        "601.2c",
        whole=(r"while an opponent is choosing targets [^\"]+\.",),
    ),
    Dummy(
        "lethal-damage-by-power",
        "the damage that destroys the creatures named is counted against their power, not their toughness",
        "704.5g",
        whole=(r"lethal damage dealt to [^.\"]+\.",),
    ),
    Dummy(
        "stays-with-no-loyalty",
        "planeswalkers named aren't put into the graveyard for having no loyalty",
        "704.5i",
        whole=(r"planeswalkers you control aren't put into [^.\"]+\.",),
    ),
    Dummy(
        "draws-from-the-bottom",
        "you draw from the bottom of your library in place of the top",
        "121.1",
        whole=(r"you draw cards from the bottom of your library rather than the top\.",),
    ),
    Dummy(
        "losing-unspent-mana-costs-life",
        "a player who loses unspent mana loses that much life",
        "106.4",
        whole=(r"a player losing unspent mana causes [^.\"]+\.",),
    ),
    Dummy(
        "noted-or-counted-for-later",
        "a number, name or type is counted or noted, and later text uses it",
        "607.2d",
        whole=(r"(?:note|count) [^.\"]+\.",),
    ),
    Dummy(
        "counts-as-another-card-name",
        "effects looking for cards with the stated name count this card in a graveyard too",
        "201.2",
        whole=(r"if this card is in a graveyard, effects from spells named [^.\"]+\.",),
    ),
    Dummy(
        "ignore-this-effect-for",
        "the effect doesn't apply to the objects, or for the player, named",
        "608.2c",
        whole=(
            r"(?:ignore this effect for|[^.\"]+? for that player to ignore this effect) ?[^.\"]*\.",
        ),
    ),
    Dummy(
        "put-seen-cards-as-described",
        "the cards just looked at, revealed, exiled or milled go where the words say, some to one zone and"
        " the rest to another",
        "608.2c",
        whole=(
            r"(?:then |you may )?put (?:one|any number|an?|two)\b[^.\"]*? (?:from among them|revealed this way|of them)[^.\"]* (?:into|onto) [^.\"]+\.",
            r"put one into your hand and [^.\"]+ the rest[^.\"]*\.",
            r"(?:you may )?put the exiled card onto the battlefield[^.\"]*\.",
            r"put (?:the|that) [^.\"]*?cards? (?:into|onto|on) [^.\"]+\.",
            r"put target [^.\"]*?\bexiled\b[^.\"]* into [^.\"]+\.",
        ),
    ),
    Dummy(
        "return-described-objects",
        "the objects described move to the zone stated: which ones is worked out as the effect applies",
        "608.2h",
        whole=(
            r"return to the battlefield target [^.\"]+\.",
            r"return (?:all|half|each|those|two|the) [^.\"]+ to [^.\"]+\.",
            r"(?:if they don't, |if the player does, )?return this card to the battlefield [^.\"]+\.",
        ),
    ),
    Dummy(
        "deals-damage-to-those-named",
        "the object named deals the stated damage to recipients the damage grammar can't scope: two groups,"
        " or a player or permanent the event names",
        "120.3",
        whole=(r"[^.,\"]+? deals? (?:\d+|x) damage to [^.\"]+\.",),
    ),
    Dummy(
        "one-player-follows-a-list",
        "one player does each listed thing in order",
        "608.2c",
        whole=(
            rf"{_WHO} (?:loses|gains|draws|gets|discards|mills|sacrifices) [^.,\"]+, (?:[^.,\"]+, )*(?:and |then )[^.\"]+\.",
        ),
    ),
    Dummy(
        "several-subjects-get-or-have",
        "each of the players and objects listed gets the bonus or has the keyword abilities stated, for as"
        " long as stated",
        "613.1f",
        whole=(
            r"(?:during [^,\"]+, )?(?:this(?: [a-z]+)?|you|it)(?:,| and) [^.\"]+? (?:have|gain|get) [^.\"]+\.",
            r"the creature you control (?:gets|gains) [^.\"]+\.",
        ),
    ),
    Dummy(
        "static-list-described",
        "each object named gets the bonus, has the abilities, is the types and follows the requirement"
        " listed, all from one static ability",
        "611.3a",
        whole=(
            r"each [^.,\"]+? (?:gets|has) [^.,\"]+, (?:has|gets|attacks) [^.\"]+?,? and (?:is|gets|has) [^.\"]+\.",
        ),
    ),
    # -- Classes of effect the rules define; kept last ---------------------------------------------------------------------------
    Dummy(
        "stated-replacement-effect",
        "a replacement effect: as the stated event would happen, the stated change is made to it or the"
        " stated instruction is followed in its place",
        "614.1a",
        whole=(
            rf"(?:as long as [^,\"]+, )?(?:until [^,\"]+, )?if [^\"]+? would [^\"]+?, {_S}+\.",
            rf"the (?:first|next) time [^\"]+? would [^\"]+?, {_S}+\.",
            rf"(?:this turn, )?instead of [^\"]+?, {_S}+\.",
            r"each token that would be created [^.\"]+ instead\.",
        ),
    ),
    Dummy(
        "stated-restriction",
        "the objects or players named can't do what the words say, for as long as stated; it beats any"
        " effect that says they can",
        "101.2",
        whole=(
            r"(?!(?:when|whenever|at) )[^.\"]+? can't [^.\"]+\.",
            r"(?!(?:when|whenever|at) )[^.\"]+? (?:doesn't|don't) untap [^.\"]+\.",
        ),
    ),
    Dummy(
        "stated-permission",
        "the player named may play or cast the cards described from the zone, at the time or at the cost"
        " stated",
        "601.3",
        whole=(
            r"(?:until [^,\"]+, |as long as [^,\"]+, )?(?:you|they|that player|each player|that creature's controller) may (?:play|cast|plot) [^.\"]+\.",
        ),
    ),
    Dummy(
        "stated-conditional-static",
        "a static ability that applies only while its stated condition is true",
        "611.3a",
        whole=(
            rf"as long as {_S}+\.",
            rf"[^.\"]+? (?:gets?|has|have|is|are) {_S}+? as long as {_S}+\.",
        ),
    ),
    Dummy(
        "repeat-for-each-described",
        "do the stated instruction for each object, player or amount the words count; how many is worked"
        " out as the effect applies",
        "608.2h",
        whole=(rf"(?!for each player, choose\b)for each {_S}+?, {_S}+\.",),
    ),
)

#: the kinds that name a class of effect rather than one instruction
BROAD = frozenset(
    {
        "stated-replacement-effect",
        "stated-restriction",
        "stated-permission",
        "stated-conditional-static",
        "repeat-for-each-described",
        "becomes-stated-characteristics",
        "delayed-trigger-described",
    }
)

#: what a pattern may not start with: a printed trigger or a cost, which the parser
#: splits off (a kind that swallowed one would lose it). A delayed trigger is the
#: exception, and its own patterns say how its event must read.
_NOT_A_TRIGGER = r"(?!(?:when|whenever|at the beginning)\b)"

#: A broad kind goes by a sentence's shape, so it must also speak of the game: "The moon
#: becomes a cheese." has the shape of an effect that changes what something is.
_WHAT_IT_IS = (
    r"(?:creature|artifact|enchantment|land|planeswalker|battle|permanent|spell|card|token|aura|equipment|vehicle"
    r"|spacecraft|colou?r|white|blue|black|red|green|colorless|type|copy|copies|commander|plains|island|swamp"
    r"|mountain|forest|wall|saproling|zombie|human|abilit(?:y|ie)|power|toughness|monarch|snow)s?"
)
_THING = (
    rf"(?:{_WHAT_IT_IS}|(?:mana|life|damage|hand|graveyard|library|exile|battlefield|counter|opponent|step|phase"
    r"|extra turn|game|dungeon|room|ring|emblem)s?)"
)
_DEED = (
    r"(?:attack|block|cast|activate|play|draw|discard|target|deal|damage|sacrifice|destroy|regenerate|untap|tap|gain"
    r"|lose|get|enter|leave|search|cycle|trigger|spend|pay|cost|put|create|counter|exile|return|prevent|transform"
    r"|crew|equip|attach|shuffle|look|reveal|die|win|add|scry|proliferate|skip|unlock|phase|copy|choose|have|has"
    r"|explore|plot|connive|mill|investigate|venture|assign|foretell|cascade|end|turned fac|face|assemble|convert)"
    r"(?:s|es|e|ed|ing)?"
)
_SPEAKS_OF = {
    "stated-replacement-effect": (_THING, _DEED),
    "stated-restriction": (
        rf"(?:can't|cannot|can|only|don't|doesn't)\b[^\"]*?\b(?:be )?(?:{_DEED}|{_WHAT_IT_IS})",
    ),
    "stated-permission": (_THING, _DEED),
    "stated-conditional-static": (_THING, rf"(?:{_DEED}|is|are|it's)"),
    "repeat-for-each-described": (_THING, _DEED),
    "becomes-stated-characteristics": (_WHAT_IT_IS,),
    "delayed-trigger-described": (_THING, _DEED),
    "loses-stated-ability": (
        rf"(?:{_THING}|flying|trample|haste|vigilance|reach|menace|defender|shroud|hexproof"
        r"|indestructible|lifelink|deathtouch|infect|toxic|(?:first|double) strike|fear"
        r"|intimidate|protection|persist|undying|[a-z]*walk|suspend|ward)",
    ),
}


def _speaks_of_the_game(kind: str) -> str:
    return "".join(rf"(?=.*?\b{words}\b)" for words in _SPEAKS_OF.get(kind, ()))


_NO_COST = r"(?![^\".]*: )"

DUMMIES = tuple(
    dataclasses.replace(
        kind,
        broad=kind.name in BROAD,
        whole=tuple(
            _speaks_of_the_game(kind.name)
            + (_NO_COST if kind.name == "delayed-trigger-described" else _NO_COST + _NOT_A_TRIGGER)
            + pattern
            for pattern in kind.whole
        ),
    )
    for kind in _KINDS
)

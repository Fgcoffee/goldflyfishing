"""Family N4: choices, tokens, counters, keyword variants and standing rules the grammar can't read.

The reading-gap pack 4 (22 Dec): cards whose unread words were mostly choices
("choose target opponent", "choose left or right"), instructions to each
player, named or counted tokens, counters of a named or chosen kind, keyword
abilities with an odd quality, cost or number, and one-sentence static
abilities. Each kind is one mechanic with its Comprehensive Rules number; the
patterns are matched against the stretch as the mesh hands it over: lower
case, "this" for the card's name.
"""

from __future__ import annotations

from ..dummies import Dummy

_NUM = r"(?:an?|one|two|three|four|five|six|seven|eight|nine|ten|x|\d+)"
#: A counter's kind: "+1/+1", "first strike", "loyalty" ...
_CTR = r"(?:[+-]\d+/[+-]\d+|first strike|double strike|[a-z]+)"
_NAMED_CTR = r"(?:first strike|double strike|(?!additional\b)[a-z]+)"
_COSTS = r"(?:\{[^}]+\})+"
_COLOR = r"(?:white|blue|black|red|green)"
_BASIC = r"(?:plains|islands?|swamps?|mountains?|forests?)"
_WHERE = r"(?:,? where x is [^.:\"]+)?"
#: Keyword abilities a player may be offered a choice of.
_KW = (
    r"(?:flying|first strike|double strike|deathtouch|haste|hexproof|indestructible|lifelink|menace"
    r"|reach|trample|vigilance|shroud|fear|intimidate|rampage \d+|protection from [a-z]+)"
)
_KW_LIST = rf"{_KW}(?:, {_KW})*,? or {_KW}"
#: The players (other than the ability's controller) an instruction can name.
_OTHERS = (
    r"(?:each (?:other )?(?:player|opponent)(?: (?:who|other than) [^.,:\"]+?)?|target (?:player|opponent)"
    r"|enchanted (?:player|opponent)|(?:its|their) (?:owner|controller)|(?:that|the) player"
    r"|that creature's controller)"
)
#: No second instruction joined to a token's description.
_NO_SECOND = (
    r"(?!.*(?:\binstead\b|\bunless\b|\bthen\b|\bcop(?:y|ies)\b|\band (?:you|that player|they|loses?|draws?"
    r"|gains?|sacrifices?|puts?|investigates?|discards?|exiles?|destroys?|attach(?:es)?|scry|mills?)\b))"
)

DUMMIES = (
    # -- Tokens -----------------------------------------------------------------
    Dummy(
        "create-named-legendary-token",
        "create one token with the stated name (the words before the comma), the supertype legendary,"
        " and the stated power, toughness, colours, types and abilities (keywords, a quoted ability);"
        " the legend rule applies to it by that name (Boo, Angelo, Voja); where it says so, only if"
        " you don't already control a creature with that name",
        "111.4",
        whole=(
            _NO_SECOND
            + r"(?:if you don't control a creature named [^,.\"]+, )?create [^.:\"]+?, an? legendary"
            r" (?:\d+|x)/(?:\d+|x) [^.:\"]*?\btoken\b(?: (?:with|that's) (?:[^.:\"]|\"[^\"]*\")+)?\.",
        ),
    ),
    Dummy(
        "create-token-of-named-card",
        "create the stated number of tokens that are the card with the stated name (a Tarmogoyf"
        " token, ten Scryb Sprites tokens), tapped if stated: each has the characteristics that card"
        " has in the Oracle card reference; created by the player named",
        "111.11",
        whole=(
            r"(?:(?:target (?:opponent|player)|each player|you) )?creates? "
            + _NUM
            + r" (?:tapped )?(?!tapped\b|(?:treasure|food|clue|blood|gold|map|powerstone|junk|shard"
            r"|incubator|lander|mutagen|vibranium|walker|heartwood|additional|colorless|legendary|of)\b)(?!.*(?:\brole\b|\bcop(?:y|ies)\b|\b(?:creature|artifact|enchantment"
            r"|land|vehicle|equipment|aura) tokens?\b|\d|\bnamed\b|\bthose\b|\bor\b|\band\b))"
            r"(?:[a-z'-]+,? )+?tokens?\.",
        ),
    ),
    Dummy(
        "create-several-different-tokens",
        "create one token of each kind listed, all at once, each with its own power, toughness,"
        " colours, types and keywords"
        " (related: create-described-tokens, for the lists it matches)",
        "111.3",
        whole=(
            _NO_SECOND
            + r"create an? (?:\d+/\d+ )?[^.,:\"]+? token(?: with [^.,:\"]+)?(?:, an? (?:\d+/\d+ )?[^.,:\"]+?"
            r" token(?: with [^.,:\"]+)?)+,? and an? (?:\d+/\d+ )?[^.,:\"]+? token(?: with [^.,:\"]+)?\.",
        ),
    ),
    Dummy(
        "create-token-of-your-choice",
        "as this resolves, choose one of the listed kinds of token and create one of it",
        "608.2d",
        whole=(
            r"create your choice of an? [^.,:\"]+? token(?:, an? [^.,:\"]+? token)*,? or an? [^.,:\"]+?"
            r" token\.",
        ),
    ),
    Dummy(
        "player-creates-tokens",
        "the player or players named (each player, each opponent, the owner of this, the enchanted"
        " opponent; those a clause picks out: who controls the fewest creatures, other than the"
        " target) each create the stated tokens and own and control them; the number may be counted"
        ' as this resolves ("for each quest counter on it", "X minus one", per life that player'
        " paid)",
        "111.2",
        whole=(
            r"(?!.*\bwhere x is\b)"
            + _NO_SECOND
            + _OTHERS
            + r" creates (?:[a-z0-9 ]+ )?(?=[^.:\"]*\btokens?\b)(?:[^.:\"]|\"[^\"]*\")+\.",
            r"enchanted opponent creates [^.:\"]+? token, [^.:\"]+? token,? and [^.:\"]+? token\.",
        ),
    ),
    Dummy(
        "create-multicolored-tokens",
        "create the stated tokens, each of which is all of the three or more colours listed"
        ' ("that\'s red, green, and white")',
        "105.2",
        whole=(
            rf"create {_NUM} \d+/\d+ {_COLOR}(?:, {_COLOR})+,? and {_COLOR} [^.,:\"]+? tokens?"
            r"(?: with [^.,:\"]+)?\.",
            rf"create {_NUM} \d+/\d+ [^.,:\"]+? tokens? that(?:'s| are) {_COLOR}(?:, {_COLOR})+,? and"
            rf" {_COLOR}\.",
        ),
    ),
    # -- Keyword abilities with an odd quality, cost or number --------------------
    Dummy(
        "equip-quality",
        "equip whose target must be one of the creature types listed, for the stated cost; at"
        " sorcery speed"
        " (related: equip-described, for one quality)",
        "702.6c",
        whole=(rf"equip [a-z]+(?:, [a-z]+)*,? or [a-z]+ {_COSTS}\.",),
    ),
    Dummy(
        "equip-with-cost-reduction",
        "an equip ability with the stated cost, reduced as it's activated by the stated amount for"
        " each thing counted, or by {X} as defined (colours, counters or power of the creature it"
        " targets; other Equipment you control)",
        "601.2f",
        whole=(
            rf"equip {_COSTS}\. this ability costs {_COSTS} less to activate"
            r"(?: for each [^.:\"]+|, where x is [^.:\"]+)\.",
        ),
    ),
    Dummy(
        "typecycling-other-type",
        "typecycling for the type named (a creature type, or two card types together, as in"
        " artifact landcycling): the cost, discard this card, then search your library for a card"
        " of that type, reveal it, put it into your hand and shuffle",
        "702.29e",
        whole=(rf"(?:[a-z]+ )?[a-z]+cycling {_COSTS}\.",),
    ),
    Dummy(
        "offering",
        "[quality] offering: you may sacrifice a permanent of that quality as an additional cost;"
        " then the spell costs its mana cost less and may be cast any time you could cast an"
        " instant",
        "702.48a",
        whole=(r"[a-z]+ offering\.",),
    ),
    Dummy(
        "snow-landwalk",
        "the creature can't be blocked as long as the defending player controls a snow land (of the"
        " stated basic type, if one is stated)",
        "702.14c",
        whole=(r"snow (?:land|plains|island|swamp|mountain|forest)walk\.",),
    ),
    Dummy(
        "ward-action-cost",
        "ward whose cost is a keyword action (blight N, collect evidence N): the spell or ability is"
        " countered unless its controller does it",
        "702.21a",
        whole=(r"ward ?[-–—] ?(?:blight|collect evidence) \d+\.",),
    ),
    Dummy(
        "keyword-with-counted-x",
        "the keyword ability with its number X as the words define it, counted as its triggered"
        " ability resolves (firebending, mobilize) or as the creature enters (devour)",
        "608.2h",
        whole=(r"(?:firebending|mobilize|devour) x(?:,? where x is [^.:\"]+)?\.",),
    ),
    Dummy(
        "keyword-action-with-counted-x",
        "do the keyword action named (amass, bolster, connive, discover, endure, incubate,"
        " monstrosity, support) with its number X as the words define it, counted once as this"
        ' resolves; "twice" or "X times" repeats the whole action',
        "608.2h",
        whole=(
            r"(?:(?:target [^.,:\"]+|it|this) (?:connives|endures|explores)|amass [a-z]+|bolster|discover"
            r"|incubate|monstrosity|support) x(?: twice)?(?:,? where x is [^.:\"]+)?\.",
            r"incubate \d+ (?:x times|twice)(?:,? where x is [^.:\"]+)?\.",
        ),
    ),
    Dummy(
        "investigate-several-times",
        "investigate (create a Clue token) as many times as stated: three times, once for each thing"
        " counted, or one additional time"
        " (related: investigate-counted-times)",
        "701.16a",
        whole=(
            r"investigate (?:an additional time|(?:three|four|five|six) times"
            r"|(?:once )?for each (?!opponent who lost\b)[^.,:\"]+)\.",
        ),
    ),
    Dummy(
        "other-player-does-keyword-action",
        "the player named (each opponent, the exiled card's owner; you, for recruit) does the keyword action"
        " (blight N, recruit, scry N, manifest dread) with their own cards and permanents",
        "701.1",
        whole=(
            r"you recruit\.",
            r"(?:each (?:other )?(?:player|opponent)|(?:that|the) [a-z' ]+?)"
            r" (?:blights? \d+|recruits?|scry (?:\d+|x)|scries (?:\d+|x)|manifests? dread)\.",
        ),
    ),
    # -- Designations -------------------------------------------------------------
    Dummy(
        "goad-described",
        "goad the creatures described (up to X targets, every creature with a chosen name): until"
        " your next turn each attacks each combat if able, and a player other than you if able",
        "701.15a",
        whole=(
            r"goad (?:all|each|any number of|up to (?:x|one|two|three|four)) [^.,:\"]+?"
            + _WHERE
            + r"\.",
        ),
    ),
    Dummy(
        "is-goaded-for-duration",
        "the creature named (the enchanted one, the tokens just created) is goaded for as long as"
        " stated (while the Aura is attached, while this remains, for the rest of the game) rather"
        " than until a player's next turn",
        "701.15b",
        whole=(
            r"(?:enchanted creature|the tokens?|those tokens|it) (?:is|are) goaded"
            r"(?: for (?:as long as|the rest of) [^.,:\"]+)?\.",
        ),
    ),
    Dummy(
        "no-longer-suspected-or-goaded",
        "the creatures named (this, every suspected creature, each creature you control) lose the"
        " suspected or goaded designation",
        "701.60a",
        whole=(
            r"(?:this|it|all suspected creatures|each creature you control) (?:is|are) no longer"
            r" (?:suspected|goaded)\.",
        ),
    ),
    # -- Standing rules and restrictions --------------------------------------------
    Dummy(
        "activated-abilities-cant-be-activated",
        "no player can activate the activated abilities (mana abilities included, unless the words"
        " except them) of the permanents described: every artifact, your opponents' creatures, the"
        " chosen or enchanted permanent; or the enchanted player can't activate the kinds of"
        " ability stated"
        " (related: chosen-name-cant-be-activated (built))",
        "602.5",
        whole=(
            r"activated abilities of [^.:\"]+? can't be activated\.",
            r"enchanted (?:creature|permanent|artifact|land)'s activated abilities can't be activated\.",
            r"enchanted player can't activate abilities that aren't mana abilities or loyalty"
            r" abilities\.",
        ),
    ),
    Dummy(
        "several-extra-turns",
        "the player named takes the stated number of extra turns after this one (or one for each"
        " thing counted), added one at a time",
        "500.7",
        whole=(
            r"(?:target player )?takes? (?:two|three|four|x) extra turns after this one\.",
            r"for each [^.,:\"]+, take an extra turn after this one\.",
        ),
    ),
    Dummy(
        "skips-steps-or-turns",
        "the players named skip the stated step of every turn (their untap or upkeep steps), or the"
        " next one, or their next two turns; nothing scheduled in a skipped one happens"
        " (related: skip-step)",
        "614.10",
        whole=(
            r"(?:players|each player|that player|you|target player) skips? (?:their|your)"
            r" (?:next )?(?:(?:two|three) )?(?:(?:untap|upkeep|draw) steps?|combat phases?|turns)\.",
        ),
    ),
    Dummy(
        "untap-described-during-others-untap-step",
        "untap the permanents described (each creature you control with a +1/+1 counter, all Archers"
        " you control) during each other player's untap step, while the stated condition holds"
        " (related: untap-during-others-untap-step (built), for its plainer groups)",
        "502.3",
        whole=(
            r"(?:as long as [^.,:\"]+, )?untap (?:all|each) [^.,:\"]+? during each other player's untap"
            r" step\.",
        ),
    ),
    Dummy(
        "described-permanents-phase-out",
        "the permanents named phase out as this resolves (up to X targets, every permanent that"
        " wasn't chosen)",
        "702.26b",
        whole=(r"(?:up to (?:x|one|two|three) (?:other )?target|all) [^.,:\"]+? phase out\.",),
    ),
    Dummy(
        "cant-phase-in-or-out",
        "the permanents named can't phase out (until your next upkeep), or no permanent can phase"
        " in",
        "101.2",
        whole=(
            r"(?:until your next upkeep, )?(?:target permanent|this|permanents) can't phase (?:in|out)\.",
        ),
    ),
    Dummy(
        "permanent-cant-be-acted-on",
        "what's stated can't be done to the permanents named: be equipped, transform,"
        " be turned face up (at any time, or during your turn), or have stun counters removed; an"
        " effect or player that would do it does nothing",
        "101.2",
        whole=(
            r"(?:as long as enchanted creature is face down, it"
            r"|(?:this|stun counters|permanents your opponents control|[a-z -]+ you control)) can't (?:be"
            r" equipped|transform|be turned face up|be removed from permanents"
            r" your opponents control)(?: during your turn)?\.",
        ),
    ),
    Dummy(
        "player-cant-do-action",
        "the players named can't take the stated action at all (cycle cards), or more than once each"
        " turn or step (venture into the dungeon, untap a land)",
        "101.2",
        whole=(
            r"(?:players|each opponent|your opponents|you) can't (?:cycle cards|venture into the dungeon"
            r" more than once each turn|untap more than one [a-z]+ during your untap step)\.",
        ),
    ),
    # -- Types, colours and abilities (layers 4 to 7) -------------------------------
    Dummy(
        "lands-become-land-type",
        "the lands named are the stated basic land type (or the chosen one): it replaces their land"
        " types and the abilities from their rules text, and they have its mana ability"
        " (related: nonbasic-lands-are-type (built))",
        "305.7",
        whole=(
            rf"(?:lands you control|all {_BASIC}|basic lands of the first chosen type|this(?: land)?"
            rf"|that land) (?:are|is)(?: an?)? (?:{_BASIC}|the (?:first |second )?chosen type)"
            r"(?: for as long as it has an? [a-z]+ counter on it)?\.",
        ),
    ),
    Dummy(
        "group-has-types-in-addition",
        "the objects described have the stated types too: a creature type, the chosen one, every"
        " creature type or every (nonbasic) land type, on top of the types they have; a basic land"
        " type brings its mana ability",
        "205.1b",
        whole=(
            r"are (?!artifacts\b)[a-z]+ in addition to their other (?:creature )?types\.",
            r"(?!(?:as long|if|until)\b)(?!.*\b(?:have|has|gets?|gains?|loses?)\b)[^.,:\"]+? (?:is|are)"
            r" (?!artifacts?\b)(?:the chosen (?:creature )?type"
            r"|every (?:creature|land|nonbasic land) type|[a-z]+) in addition to (?:its|their)"
            r" other (?:(?:creature|land) )?types\.",
            r"(?:this(?: land)?|each [^.,:\"]+?) is every (?:creature|land|nonbasic land) type\.",
        ),
    ),
    Dummy(
        "group-are-creatures",
        "each permanent of the kind described is also a creature with the stated power and toughness"
        " (or ones equal to its mana value or loyalty counters), colours, types and abilities,"
        " keeping its other types where stated; while the stated turn lasts, if one is stated",
        "613.1d",
        whole=(
            r"(?:all [a-z]+|[a-z]+ you control) are \d+/\d+ (?:[a-z]+ )*creatures that are still"
            r" lands\.",
            r"all [a-z]+ and all [a-z]+ are \d+/\d+ (?:[a-z]+ )*creatures and [a-z]+ lands in addition to"
            r" their other types\.",
            r"(?:during your turn, )?each (?:(?!\binstead\b|\bunless\b|\bif\b)[^.,:\"])+? is an? (?:\d+/\d+"
            r" )?(?:[a-z]+ )?creature in addition to its other types and has (?:[^.:\"]|\"[^\"]*\")+\.",
            r"each [^.,:\"]+? loses all abilities and is a creature with power and toughness each equal"
            r" to [^.,:\"]+\.",
        ),
    ),
    Dummy(
        "this-is-creature-while",
        "during the stated turns (yours, or everyone else's), or while the stated condition holds,"
        " this is a creature with the stated power, toughness, types and abilities (still a"
        " planeswalker, if stated)"
        " (related: conditional-becomes-creature)",
        "613.1d",
        whole=(
            r"during (?:your turn|turns other than yours), this(?: [a-z]+)? is an? [^.,:\"]*?\bcreature\b"
            r"[^.,:\"]*\.",
            r"this(?: [a-z]+)? is an? \d+/\d+ [^.,:\"]*?\bcreature\b[^.,:\"]*? as long as [^.,:\"]+\.",
        ),
    ),
    Dummy(
        "supertype-gained-or-lost",
        "the objects named gain or lose the supertype legendary or snow: a permanent that becomes"
        " legendary is subject to the legend rule, a snow land's mana is snow mana; from the static"
        " ability for as long as it lasts, or from a resolved ability indefinitely",
        "205.4b",
        whole=(
            r"(?:all nonland permanents|enchanted (?:permanent|land|creature)|permanents with [a-z]+"
            r" counters on them|all lands|target (?:snow|nonsnow basic) land) (?:is|are|becomes?)"
            r" (?:no longer )?(?:legendary|snow)\.",
            r"this isn't legendary if it's a token\.",
            r"the copy isn't legendary(?: and has starting loyalty x)?\.",
        ),
    ),
    Dummy(
        "group-set-to-colour",
        "every object of the kind described is the stated colour (or the chosen one, or colorless),"
        " replacing its colours; and has the stated creature type too, where stated",
        "105.3",
        whole=(
            rf"all [^.,:\"]+? are (?:{_COLOR}|colorless|the chosen color)"
            r"(?: and are [a-z]+ in addition to their other creature types)?\.",
        ),
    ),
    Dummy(
        "creature-types-replaced",
        "as this resolves, choose a creature type other than the one excluded; the target creature"
        " (or each creature) becomes that type, replacing its creature types; or the target loses"
        " all its creature types; until end of turn if stated",
        "205.1a",
        whole=(
            r"choose a creature type other than [a-z]+\.(?: (?:target|each) creature becomes that type"
            r"(?: until end of turn)?\.)?",
            r"(?:target|each) creature becomes that type(?: until end of turn)?\.",
            r"target creature loses all creature types(?: until end of turn)?\.",
        ),
    ),
    Dummy(
        "target-loses-named-ability",
        "the target creature loses the abilities named (one of two listed, your choice of those"
        " listed, all landwalk, protection from a colour) until end of turn",
        "613.1f",
        whole=(
            r"target creature loses (?!all (?:other )?abilities|all creature types|[a-z]+ and all\b)"
            r"(?:(?!\band (?:gets?|gains?|becomes?|has|is)\b)[^.])+?(?: until end of turn)?\.",
        ),
    ),
    Dummy(
        "group-loses-abilities-and-base-pt",
        "every creature of the kind described loses all abilities and has the stated base power and"
        " toughness (layers 6 and 7b)",
        "613.1f",
        whole=(
            r"(?:non-?[a-z]+ creatures with [a-z]+ counters on them|creatures enchanted player controls)"
            r" lose all abilities and have base power and toughness \d+/\d+\.",
        ),
    ),
    Dummy(
        "group-are-equipment",
        "the permanents described (your Treasures, Clues, Blood tokens, noncreature artifacts) are"
        " also Equipment, with the quoted ability for the creature they equip and the stated equip"
        " costs",
        "301.5",
        whole=(
            r"(?:[^.:\"]+?) you control are equipment in addition to their other types and have"
            rf" \"[^\"]+\",?(?: equip [a-z]+ {_COSTS},)? and equip {_COSTS}\.",
        ),
    ),
    Dummy(
        "described-group-gets-or-has",
        "the permanents described by their relation to something else (those that share a colour or"
        " type with the equipped creature, of the chosen type, of any type listed, controlled by the"
        " players who chose a word, attacking your opponents, with the chosen name) get the stated"
        " bonus or have the stated ability",
        "611.3a",
        whole=(
            r"creatures that share an? [a-z ]+? with [^.,:\"]+? get [+-]\d+/[+-]\d+\.",
            r"each creature you control of the chosen type other than this(?: [a-z]+)? gets"
            r" [+-]\d+/[+-]\d+\.",
            r"other [a-z]+(?:, [a-z]+)+,? and [a-z]+ you control get [+-]\d+/[+-]\d+\.",
            r"creatures controlled by players who chose [a-z]+ get [+-]\d+/[+-]\d+\.",
            r"creatures attacking your opponents have [a-z ]+\.",
            r"equipment named [^.:\"]+? have [a-z ]+\.",
            r"lands with the chosen name have \"[^\"]+\"\.",
        ),
    ),
    Dummy(
        "creature-and-others-get",
        "two objects or groups change together, chosen or found as this resolves: this creature (or"
        " the target) and the others named (another target, every creature with its name, every"
        " creature that shares a colour with it, the enchanted creature) each get the stated bonus or"
        " gain the stated keyword (your choice of the two, where stated), until end of turn",
        "611.2c",
        whole=(
            r"(?:this|target creature)(?: creature)? and (?:(?:up to (?:one|two|three) )?(?:an)?other target"
            r"|(?:each|all) other|enchanted) [^.,:\"]+? (?:gets?|gains?) [^.:\"]+?(?: until end of turn)?\.",
        ),
    ),
    # -- Counters -------------------------------------------------------------------
    Dummy(
        "group-enters-with-counters",
        "a replacement: each permanent described (nontoken, legendary, colorless, face-down, of a"
        " type) you control enters with the stated counters, the number fixed or counted as it"
        " enters, or one of each kind on this"
        " (related: others-enter-with-additional-counters (built), for its plainer wordings)",
        "614.1c",
        whole=(
            r"(?:each other )?(?:[a-z-]+ )*?you control enters? with (?:an additional|(?:one|two|three|x)"
            rf" additional|an additional x|an?) {_CTR} counters? on (?:it|them)"
            r"(?:,? for each [^.:\"]+|,? where x is [^.:\"]+)?\.",
            r"for each kind of counter on this, each other [a-z]+ you control enters with a counter of"
            r" that kind on it\.",
        ),
    ),
    Dummy(
        "cast-creature-enters-with-counters",
        "the creature the trigger's (or this) spell becomes or returns enters with the stated"
        " number of additional +1/+1 counters, fixed or counted as this resolves",
        "614.1c",
        whole=(
            rf"that creature enters with (?:an|{_NUM}) additional [+-]\d+/[+-]\d+ counters? on it"
            r"(?: for each [^.:\"]+|,? where x is [^.:\"]+)?\.",
        ),
    ),
    Dummy(
        "counters-as-turned-face-up",
        "as this is turned face up (or enters, where stated), the stated number of +1/+1 counters"
        " is put on it: a replacement, so it is never face up without them",
        "614.1e",
        whole=(
            rf"as this (?:enters or )?is turned face up, put {_NUM} [+-]\d+/[+-]\d+ counters on"
            r" (?:it|him|her)(?:,? where x is [^.:\"]+)?\.",
        ),
    ),
    Dummy(
        "enters-with-several-kinds-of-counters",
        "a replacement: this enters with one of each kind of counter listed, or with your choice of"
        " two different counters from the list, or with a keyword and counted +1/+1 counters"
        " (related: enters-with-counters (built), for one kind)",
        "614.1c",
        whole=(
            rf"(?:this|it) enters with an? {_CTR} counter(?:, an? {_CTR} counter)*,? and an? {_CTR}"
            r" counter on it\.",
            r"(?:this|it) enters with your choice of [^.:\"]+? counters on it from among [^.:\"]+\.",
            r"(?:this|it) enters with [a-z ]+ and with x [+-]\d+/[+-]\d+ counters on it,? where x is"
            r" [^.:\"]+\.",
        ),
    ),
    Dummy(
        "put-counter-of-your-choice",
        "as this resolves, choose one of the listed kinds (or numbers) of counters and put it on"
        " the permanent named; done once for each thing counted, where stated",
        "608.2d",
        whole=(
            r"(?:for each kind of counter on permanents you control, )?(?:you may )?put your choice of"
            r" (?:an?|one|two|three) [^.:\"]*?\bcounters?\b[^.:\"]* on [^.,:\"]+\.",
        ),
    ),
    Dummy(
        "another-counter-of-chosen-kind",
        "choose a counter (or a kind of counter) on the permanent, player or suspended card named,"
        " then put another counter of that kind on it or on the others named (one that doesn't have"
        " that kind, where stated); or put one of each of the kinds just counted"
        " (related: another-counter-of-each-kind)",
        "608.2d",
        whole=(
            r"(?:for each non-saga permanent, )?choose a (?:kind of )?counter on [^.,:\"]+\."
            r"(?: (?:you may )?(?:put|give) [^.,:\"]+?\.)?",
            r"(?:you may )?put (?:an additional|another|a) counter of that kind on [^.,:\"]+?"
            r"(?: if it doesn't have a counter of that kind on it)?\.",
            r"put one of each of those kinds of counters on [^.,:\"]+\.",
        ),
    ),
    Dummy(
        "put-or-remove-counter",
        "as this resolves, choose to put one more of the counter named on the permanent (or card)"
        " or to remove one from it",
        "608.2d",
        whole=(
            r"put an? [a-z]+ counter on [^.,:\"]+? or remove one from it\.",
            r"remove (?:an? [a-z]+|that) counter from [^.,:\"]+? or put another [^.,:\"]+? on it\.",
        ),
    ),
    Dummy(
        "remove-counters-from-described",
        "remove all counters (of the kind named, or of every kind), or up to the stated number,"
        " from what's named: a target, every creature or land, the permanents that player controls"
        " (related: remove-counters)",
        "122.1",
        whole=(
            r"remove all of them\.",
            rf"remove (?:all|up to {_NUM})(?: [a-z]+)? counters from (?:(?:up to one )?(?:another |other )?"
            r"target [^.:\"]+|all (?:(?!\band\b)[^.,:\"])+|permanents that player controls)\.",
        ),
    ),
    Dummy(
        "move-counters-to-another",
        "move +1/+1 counters (one, or any number) from the first object onto the target: remove them"
        " from one and put them on the other; for a permanent that has left, put as many as it had"
        " (related: move-counters)",
        "122.5",
        whole=(
            r"move (?:a|any number of|all) [+-]\d+/[+-]\d+ counters? from [^.,:\"]+? onto [^.,:\"]+\.",
            r"put its [+-]\d+/[+-]\d+ counters on [^.,:\"]+\.",
        ),
    ),
    Dummy(
        "put-named-counters-on-described",
        "put the stated number of the named counters (aim, blaze, divinity, fade) on what's named:"
        " a target with a restriction, each permanent described, each of those just chosen; the"
        " counter does nothing by itself, other text checks for it"
        " (related: counters-on-described-recipients, for +1/+1 counters)",
        "122.1",
        whole=(
            rf"put {_NUM} {_NAMED_CTR} counters? on (?!(?:this|it|target (?:creature|permanent|land"
            r"|artifact))\.)(?:(?!\band (?!\w+ed\b)[a-z]+)[^.,:\"])+\.",
            r"choose (?:two|three|four|five) [^.,:\"]+? and put an? [a-z]+ counter on each of them\.",
        ),
    ),
    Dummy(
        "player-puts-counters",
        "the player named puts the stated counter on a permanent they choose of their own (or on"
        " each creature they control)",
        "122.1",
        whole=(
            r"(?:target opponent|that player|each opponent|each player|each friend) puts an?"
            rf" {_CTR} counter on (?:an?|each|target) [^.,:\"]+? they control(?: of their choice)?\.",
        ),
    ),
    Dummy(
        "ability-while-counter-remains",
        "the permanent the counter was just put on has the quoted ability for as long as that"
        " counter is on it, even if this leaves the battlefield"
        " (related: restriction-while-counter-remains)",
        "611.2b",
        whole=(
            r"for as long as [^.,:\"]+? has an? [a-z]+ counter on it, it has \"[^\"]+\"\.",
            r"each of those [a-z]+ has \"[^\"]+\" for as long as it has an? [a-z]+ counter on it\.",
        ),
    ),
    Dummy(
        "exile-with-named-counters",
        "exile what's named (this, the top card of each player's library) with the stated counters on"
        " it, which other abilities check for"
        " (related: exile-with-counter)",
        "122.6",
        whole=(
            r"exile (?:this|the top card of [^.,:\"]+?) with (?:an?|two|three) [a-z]+ counters? on it\.",
        ),
    ),
    # -- Choices --------------------------------------------------------------------
    Dummy(
        "choose-targets-for-later",
        "the sentence only declares targets, chosen as the spell is cast or the ability is put on the"
        " stack: the stated number (up to one, up to two, any number) of the kinds described, which"
        ' the sentences after it act on ("that creature", "the chosen player", "each of them")',
        "115.1",
        whole=(
            r"(?!choose target creature you control and target |choose up to four target cards in your\b)"
            r"choose (?:any number of |up to (?:one|two|three|four|five|x) |two |three )?(?:an)?(?:other )?"
            r"target (?:(?!\bthen\b|\bif\b|\binstead\b|\bat random\b|\band (?!(?:any number of |another )?target\b)[a-z]+)"
            r"[^.:\"])+\.",
        ),
    ),
    Dummy(
        "choose-direction",
        "choose left or right; then each player (starting with you, in that direction) chooses or"
        " gains control of the permanents described that the next player in that direction controls",
        "608.2d",
        whole=(
            r"choose left or right\.",
            r"each player gains control of (?:the creature they chose|all [^.,:\"]+? controlled by the next"
            r" player in the chosen direction)\.",
            r"starting with you and proceeding in the chosen direction, each player chooses an? [a-z]+"
            r" controlled by the next player in that direction\.",
        ),
    ),
    Dummy(
        "attack-only-in-chosen-direction",
        "an attack restriction: each player may attack only the nearest opponent in the last chosen"
        " direction (left or right) and planeswalkers that opponent controls; until your next turn"
        " or while this remains",
        "508.1c",
        whole=(
            r"(?:until your next turn, )?(?:each player may )?attack only the nearest opponent in the last"
            r" chosen direction and planeswalkers controlled by that opponent\.",
        ),
    ),
    Dummy(
        "choose-odd-or-even",
        "choose odd or even (zero is even) as this resolves; the creatures whose mana value is of"
        " that quality can't block this turn (or what the next sentence says of them)",
        "608.2d",
        whole=(
            r"choose odd or even\.",
            r"creatures with mana value of that quality can't block this turn\.",
        ),
    ),
    Dummy(
        "choose-number",
        "the player named chooses a number within the stated range as this resolves (secretly, all"
        " revealed at once, where stated); later text uses the number chosen",
        "608.2d",
        whole=(
            r"choose a number between \d+ and \d+\.",
            r"each player secretly chooses a number \d+ or greater, then all players reveal those numbers"
            r" simultaneously and determine the highest and lowest numbers revealed this way\.",
        ),
    ),
    Dummy(
        "friend-or-foe",
        "for each player, choose friend or foe as this resolves; then each friend, and each foe,"
        " does what's stated for them with their own cards and permanents",
        "608.2e",
        whole=(
            r"for each player, choose friend or foe\.",
            r"each (?:friend|foe) (?:sacrifices|returns|puts|draws|discards|creates)"
            r" (?:(?!, then\b|\band (?:puts|taps|draws|sacrifices|loses|gains)\b)[^.:\"])+\.",
        ),
    ),
    Dummy(
        "players-choose-in-turn-order",
        "starting with the player named and going around in turn order, each player chooses (secretly,"
        " where stated) the objects described, without targeting; what was chosen this way (or"
        " everything not chosen) is then destroyed",
        "101.4",
        whole=(
            r"starting with (?:you|the next opponent in turn order), each player chooses [^.,:\"]+\.",
            r"destroy (?:each creature chosen this way|the chosen creatures)\.",
            r"each player secretly chooses an? [^.,:\"]+? and an? [^.,:\"]+?\.",
        ),
    ),
    Dummy(
        "each-player-pays-any-amount",
        "starting with you and going around in turn order, each player may pay any amount of mana or"
        " life as this resolves (the whole round repeated until nobody pays, where stated); later"
        " text counts what was paid",
        "608.2g",
        whole=(
            r"starting with you, each player may pay any amount of (?:mana|life)\.",
            r"repeat this process until no one pays life\.",
        ),
    ),
    Dummy(
        "players-choose-words",
        "each player (or opponent) named chooses one of the listed words as this resolves or enters;"
        " then for each player who chose a given word, you and that player each do what's stated",
        "608.2d",
        whole=(
            r"(?:as this enters, )?each (?:player|opponent) chooses (?!an? |any |one |two |up to )[a-z]+"
            r"(?:, [a-z]+)*,? or [a-z]+\.",
            r"for each (?:player|opponent) who chose [a-z]+, you and that player each"
            r" (?:(?!\bthen\b|\binstead\b)[^.:\"])+\.",
        ),
    ),
    Dummy(
        "other-player-may-act",
        "the player named (each other player, any other player, the controller of the creature the"
        " trigger is about) may do what's stated as this resolves: that player decides, and makes"
        " every choice in it, targets included",
        "608.2d",
        whole=(
            r"(?:each other player|any other player|that creature's controller) may (?:draw|pay|put|have)"
            r" (?:(?!\bthen\b|\binstead\b|\bunless\b|\bif\b)[^.:\"])+\.",
        ),
    ),
    Dummy(
        "opponent-chooses-mode",
        "a modal spell whose mode an opponent chooses (you pick which opponent) as you cast it;"
        ' "that player" in a mode is that opponent',
        "700.2e",
        whole=(
            r"an opponent chooses one ?[-–—]?\.",
            r"you put a -1/-1 counter on each creature that player controls and this deals \d+ damage to"
            r" that player\.",
        ),
    ),
    Dummy(
        "as-enters-another-choice",
        "as this enters, the choice stated is made by the players named (an opponent, you and an"
        " opponent, each player), or you may choose the permanent described; abilities refer to it"
        " while this stays"
        " (related: as-enters-choose, for the controller's own choice)",
        "614.12a",
        whole=(
            r"as this enters, (?:an opponent chooses|you and an opponent each choose) [^.:\"]+\.",
            r"as this enters, you may choose an? [^.,:\"]+\.",
        ),
    ),
    Dummy(
        "as-transforms-choice",
        "as this transforms (applied while it's transforming, not a trigger), make the stated choice"
        " (an opponent) or attach it to a player",
        "712.20",
        whole=(r"as this transforms into this, (?:choose an opponent|attach it to a player)\.",),
    ),
    Dummy(
        "choose-card-name",
        "choose the name of a card of the stated kind in the Oracle card reference as this resolves;"
        " later text refers to objects with that name",
        "201.4a",
        whole=(r"choose an? (?:[a-z]+ )+card name(?: other than [^.,:\"]+)?\.",),
    ),
    Dummy(
        "grant-keyword-of-choice",
        "choose one of the keyword abilities listed as this resolves; the creatures named (those you"
        " control, a target, this) gain it until end of turn, or until your next upkeep if stated"
        " (related: gains-keyword-of-choice, for this alone)",
        "608.2d",
        whole=(
            rf"choose {_KW_LIST}\.",
            r"(?:creatures you control|this|that creature) gains? that ability"
            r"(?: until (?:end of turn|your next upkeep))?\.",
            r"(?:(?:(?:up to (?:one|two) )?(?:(?:an)?other )?target|creatures) (?:(?!\bgets?\b)[^.,:\"])+? )?gains?"
            r" your choice of"
            rf" {_KW_LIST}(?: until end of turn)?\.",
        ),
    ),
    # -- Taps, untaps, attachments, faces -------------------------------------------
    Dummy(
        "tap-or-untap-described",
        "tap or untap what's described: every permanent that fits (enchanted permanents you control,"
        " creatures of the type you choose, all lands that player controls, those that share a type"
        " with the creature that died), up to X targets, or what the player named chooses among"
        " their own",
        "701.26a",
        whole=(
            r"(?:(?:that|target|each) player )?(?:un)?taps? (?:all|each|up to x target|an?) "
            r"(?:(?!\bduring\b|\bthen\b|\binstead\b|\bif\b|\bunless\b|\band\b)"
            r"[^.,:\"])+?(?:,? where x is [^.:\"]+)?\.",
            r"that player taps an? [^.:\"]+? they control for each [^.,:\"]+\.",
        ),
    ),
    Dummy(
        "tap-or-untap-two-targets",
        "for each of two different targets, chosen as the spell is cast, you may tap or untap it as"
        " this resolves",
        "701.26a",
        whole=(
            r"you may tap or untap target permanent, then you may tap or untap another target"
            r" permanent\.",
        ),
    ),
    Dummy(
        "move-attachment",
        "attach the Aura or Equipment named (a target Aura, every Aura on the target permanent, any"
        " number of target Equipment you control, this Aura) to the object named, if it can legally"
        " be attached there; otherwise it doesn't move",
        "701.3a",
        whole=(
            r"attach (?!this(?: aura)? to target creature(?: you control)?\.)"
            r"(?:target aura|all auras|all equipment|any number of target equipment|up to one target"
            r" equipment|this(?: aura)?|those equipment)(?: you control)?(?: (?:attached|enchanting)"
            r" (?:(?!\bto another\b)[^.,:\"])*?)? to (?!this\.)[^.,:\"]+\.",
            r"attach all equipment attached to that creature to this\.",
        ),
    ),
    Dummy(
        "unattach-equipment",
        "unattach the Equipment named (the enchanted one, every Equipment on the target creature):"
        " it stays on the battlefield, attached to nothing",
        "701.3d",
        whole=(r"unattach (?:enchanted equipment|all equipment from [^.,:\"]+)\.",),
    ),
    Dummy(
        "turn-described-face-down-or-up",
        "turn the permanents (or exiled cards) named face down, each a 2/2 creature with no other"
        " characteristics but those stated, or face up: any number of targets, every other nontoken"
        " creature as this enters, the cards exiled with this; or a +1/+1 counter instead, your"
        " choice, where stated"
        " (related: turn-face-down-or-up)",
        "708.2",
        whole=(
            r"(?:as this enters, )?turn (?:any number of target|all(?: other)?|target face-down) [^.,:\"]+?"
            r" face (?:down|up)\.",
            r"turn that creature face up or put a \+1/\+1 counter on it\.",
        ),
    ),
    Dummy(
        "look-at-face-down",
        "you may look at the face-down creatures named (any you don't control, at any time, while"
        " this lasts; or one target)",
        "708.5",
        whole=(
            r"(?:until end of turn, )?you may look at face-down creatures (?:your opponents|you don't)"
            r" control any time\.",
            r"look at target face-down creature\.",
        ),
    ),
    # -- Instructions to players, groups and game rules -------------------------------
    Dummy(
        "described-players-lose-the-game",
        "each player who fits the words as this resolves (those this attacked this turn, each"
        " opponent who controls none of the permanents named) loses the game",
        "104.3e",
        whole=(r"each (?:player|opponent) (?:who |this )[^.,:\"]+? loses the game\.",),
    ),
    Dummy(
        "described-creatures-cant-attack-or-block",
        "for this turn, only the creatures in the named pile or sector can attack or block, or the"
        " creatures described (by power, against the number just counted) can't block",
        "509.1b",
        whole=(
            r"only creatures in the (?:pile of their choice|chosen piles) can (?:attack|block) this turn\.",
            r"creatures in each sector can be blocked this turn only by creatures in the same sector\.",
            r"creatures your opponents control with power less than or equal to that number can't block"
            r" this turn\.",
        ),
    ),
    Dummy(
        "separate-creatures-into-piles",
        "the creatures the player named controls are separated into two piles (by you, or by that"
        " player, labelled left and right); a player chooses one, and the piles decide what may"
        " attack or block"
        " (related: separate-into-piles)",
        "700.3",
        whole=(
            r"(?:for each defending player, )?separate all creatures that player controls into two piles"
            r"(?: and that player chooses one)?\.",
            r"each defending player divides all creatures without flying they control into a \"left\" pile"
            r" and a \"right\" pile\.",
        ),
    ),
    Dummy(
        "x-value-limited",
        "the value chosen for X as the spell is cast (or its kicker cost paid) can't be 0, or can't"
        " be greater than the number counted",
        "601.2b",
        whole=(r"(?:kicker \{x\}\. )?x can't be (?:0|greater than [^.,:\"]+)\.",),
    ),
    Dummy(
        "add-counted-mana",
        "add the stated mana as many times as the words count (that much, twice that much, X, one"
        " for each counter on this), or X of either of two colours",
        "106.4",
        whole=(
            r"add (?:twice )?that much \{[^}]+\}\.",
            r"add \{[^}]+\} for each (?!creature\b)[^.,:\"]+\.",
            r"add x \{[^}]+\} or x \{[^}]+\}(?:,? where x is [^.:\"]+)?\.",
            r"add an amount of \{[^}]+\} equal to (?!the number of\b)[^.,:\"]+\.",
        ),
    ),
    Dummy(
        "create-tokens-at-next-upkeep",
        "a delayed trigger: at the beginning of your next upkeep, once, create the stated tokens, X"
        " counted at that time"
        " (related: mana-at-next-main-phase, return-at-players-next-step)",
        "603.7a",
        whole=(
            r"create x [^.:\"]+? tokens [^.:\"]*?at the beginning of your next upkeep"
            r"(?:, where x is [^.:\"]+)?\.",
        ),
    ),
    Dummy(
        "delayed-trigger-this-turn",
        "a delayed trigger lasting this turn, on the creature just chosen (or those that fought, or"
        " your creatures and the chosen player): each time the stated event happens to it this turn,"
        " do what's stated"
        " (related: delayed-trigger-for-duration (built), return-target-when-it-dies-this-turn)",
        "603.7b",
        whole=(
            r"when(?:ever)? (?:that creature|it's|it|a creature that fought this way|a creature you control)"
            r" [^.,:\"]*? this turn, (?:(?!\binstead\b|\bunless\b)[^.:\"])+\.",
        ),
    ),
    Dummy(
        "lose-game-at-next-end-step",
        "a delayed trigger: at the beginning of your next end step, you lose the game",
        "603.7a",
        whole=(r"at the beginning of your next end step, you lose the game\.",),
    ),
    Dummy(
        "action-repeated-instead",
        "a replacement: if the keyword action named (explore, assemble a Contraption, face a"
        " villainous choice) would be done, it's done and then done once more",
        "614.1a",
        whole=(
            r"if a [a-z]+ you control would explore, instead it explores, then it explores again\.",
            r"if a [a-z]+ you control would assemble a contraption, it assembles two contraptions"
            r" instead\.",
            r"if an opponent would face a villainous choice, they face that choice an additional time\.",
        ),
    ),
    Dummy(
        "remove-counters-instead",
        "a replacement: if the permanent described would untap or be destroyed, the stated counters"
        " are removed from it instead (and its damage is removed, where stated)",
        "614.1a",
        whole=(
            r"if (?:an?|another) [^.,:\"]+? would (?:untap|be destroyed)[^.,:\"]*,"
            r" (?:instead remove all [^.,:\"]+? counters from it(?: and all damage already dealt to it is"
            r" healed)?|remove all [^.,:\"]+? counters from it instead)\.",
        ),
    ),
    Dummy(
        "change-target-of-described",
        "change the target of the spell or ability named (a target activated ability, the spell the"
        " trigger is about) to another legal one: your choice, the enchanted creature, or one picked"
        " at random"
        " (related: change-target-of-spell)",
        "115.7a",
        whole=(
            r"change the target of target activated ability with a single target\.",
            r"change the target to [^.,:\"]+? if able\.",
            r"reselect its target at random\.",
        ),
    ),
    Dummy(
        "counter-ability-from-described-source",
        "counter the target activated (or triggered) ability whose source is of the kind stated,"
        " unless its controller pays the stated cost, where there is one"
        " (related: counter-activated-ability)",
        "701.6a",
        whole=(
            r"counter target activated (?:or triggered )?ability from an? [^.,:\"]+? source"
            r"(?: unless that ability's controller pays (?:\{[^}]+\})+)?\.",
        ),
    ),
    Dummy(
        "regenerate-described",
        "regenerate the creatures described (a target of either colour, each other creature you"
        " control): each has a shield for the next time it would be destroyed this turn",
        "701.19a",
        whole=(
            r"(?:also )?regenerate (?:target [a-z]+ or [a-z]+ creature|each other creature you control)\.",
        ),
    ),
    Dummy(
        "exchange-text-boxes",
        "exchange the text boxes of the two creatures named: each has the other's rules text in"
        " place of its own, for as long as this remains or as this enters",
        "612.5",
        whole=(
            r"for as long as this remains on the battlefield, exchange the text boxes of those"
            r" creatures\.",
            r"(?:as this enters, you may )?exchange (?:his|her|its) text box and another creature's\.",
        ),
    ),
    Dummy(
        "attraction-visit",
        "an Attraction's visit ability: whenever you roll to visit your Attractions and the result"
        " is lit up on this, do what's stated (a creature phased out until the die roll named);"
        ' claiming the prize does what follows "Prize"',
        "702.159a",
        whole=(
            r"visit\.",
            r"visit ?[-–—] ?target creature that hasn't been phased out with this attraction phases out"
            r" until you roll [^.,:\"]+ while rolling to visit your attractions\.",
            r"prize ?[-–—] ?create two treasure tokens, then sacrifice this and open an attraction\.",
        ),
    ),
    Dummy(
        "deck-building-choice",
        "a choice made as the deck is built, kept for the game (two colours circled on the card), or"
        " a change to which cards the commander's deck may contain; during play only the choice"
        " matters"
        " (related: deck-construction-only (built))",
        "903.5",
        whole=(
            r"as you create your deck, circle two of the colors below\.",
            r"the color identity of [^.:\"]+? in your deck can include [^.:\"]+\.",
            r"add one mana of either of the circled colors\.",
        ),
    ),
    Dummy(
        "ability-while-attached-or-enchanted",
        "while the stated condition about this permanent's attachments or counters holds, it has the"
        " quoted ability (and can't be attacked, where stated)",
        "613.1f",
        whole=(
            r"as long as this is [^.:\"]+?, this (?:has|can't be attacked and has) \"[^\"]+\"\.",
        ),
    ),
    Dummy(
        "player-controls-enchanted",
        "the player named (you, the monarch at any moment) controls the enchanted permanent",
        "613.1b",
        whole=(
            r"the monarch controls enchanted creature\.",
            r"you control enchanted artifact creature\.",
        ),
    ),
    Dummy(
        "group-enters-tapped",
        "a replacement: every permanent described (all of them, this turn; creatures your opponents"
        " play) enters tapped",
        "614.1d",
        whole=(
            r"permanents enter tapped this turn\.",
            r"creatures played by your opponents enter tapped\.",
        ),
    ),
    # -- Variants and rules a card or two needs --------------------------------------
    Dummy(
        "disguise-with-cost-reduction",
        "disguise whose cost to turn this face up is reduced by the stated amount for each thing"
        " counted",
        "702.168a",
        whole=(rf"disguise {_COSTS}\. this cost is reduced by {_COSTS} for each [^.,:\"]+\.",),
    ),
    Dummy(
        "space-sculptor",
        "space sculptor: each creature without a sector designation is given alpha, beta or gamma by"
        " its controller while this is on the battlefield",
        "702.158a",
        whole=(r"space sculptor\.",),
    ),
    Dummy(
        "airbend-targets",
        "airbend the targets described: exile them; while each stays exiled, its owner may cast it"
        " for {2} rather than its mana cost",
        "701.65a",
        whole=(r"airbend (?:any number of|up to [a-z]+) (?:other )?target [^.,:\"]+\.",),
    ),
    Dummy(
        "clash-with-named-player",
        "you and the player named (the defending player) each clash: reveal the top card of your"
        " library, then may put it on the bottom; the higher mana value wins",
        "701.30b",
        whole=(r"clash with (?:defending player|that player)\.",),
    ),
    Dummy(
        "manifest-counted",
        "manifest as many cards from the top of your library as the words count, one at a time",
        "701.40a",
        whole=(r"manifest a number of cards from the top of your library equal to [^.,:\"]+\.",),
    ),
    Dummy(
        "unlock-locked-door",
        "choose a locked half of the target Room and give it the unlocked designation, without paying"
        " its cost",
        "709.5f",
        whole=(r"unlock a locked door of (?:up to one )?target room you control\.",),
    ),
    Dummy(
        "exhaust-again",
        "while you haven't activated an exhaust ability this turn, you may activate one as though it"
        " hadn't been activated before",
        "702.177b",
        whole=(
            r"(?:during your turn, )?(?:as long as you haven't activated an exhaust ability this turn, )?"
            r"you may activate exhaust abilities as though they haven't been activated\.",
        ),
    ),
    Dummy(
        "reroll-stored-results",
        "reroll any number of the die results stored on this; the new results replace those",
        "706.8b",
        whole=(r"reroll any number of (?:this's|its) stored results\.",),
    ),
    Dummy(
        "surveil-looks-at-more",
        "each time you surveil you may look at the stated number of extra cards, which are put into"
        " your graveyard or back on top along with the rest",
        "701.25b",
        whole=(r"you may look at an additional [a-z]+ cards each time you surveil\.",),
    ),
    Dummy(
        "devotion-increased",
        "your devotion to each colour and each combination of colours counts as one more",
        "700.5a",
        whole=(
            r"your devotion to each color and each combination of colors is increased by one\.",
        ),
    ),
    Dummy(
        "triple-power-and-toughness",
        "the target creature gets +X/+Y until end of turn, twice its power and twice its toughness as"
        " this resolves"
        " (related: double-power-toughness)",
        "701.11b",
        whole=(r"triple target creature's power and toughness(?: until end of turn)?\.",),
    ),
    Dummy(
        "stations-crews-as-though-multiplied",
        "when this creature is tapped to station a Spacecraft or crew a Vehicle, its power counts as"
        " the stated multiple of what it is"
        " (related: saddles-crews-as-though-greater)",
        "702.184c",
        whole=(
            r"this stations spacecraft and crews vehicles as though (?:his|her|its) power were"
            r" (?:doubled|tripled)\.",
        ),
    ),
    Dummy(
        "target-that-crewed-this-turn",
        "the target must be a creature that was tapped to crew this Vehicle this turn; it does the"
        " stated keyword action (explore)",
        "702.122c",
        whole=(r"target creature that crewed it this turn (?:explores|connives)\.",),
    ),
    Dummy(
        "described-abilities-trigger-again",
        "triggered abilities of the source named (room abilities of dungeons you own; the creature"
        " just chosen, while this stays tapped) trigger one additional time"
        " (related: triggers-additional-time)",
        "603.2d",
        whole=(
            r"room abilities of dungeons you own trigger an additional time\.",
            r"for as long as this remains tapped, if a triggered ability of that creature triggers, that"
            r" ability triggers an additional time\.",
        ),
    ),
    Dummy(
        "coin-flips-come-up-heads",
        "a replacement: the first time each turn you flip coins, they all come up heads and you win"
        " those flips"
        " (related: coin-flip-replacement)",
        "614.1a",
        whole=(
            r"the first time you flip one or more coins each turn, those coins come up heads and you win"
            r" those flips\.",
        ),
    ),
    Dummy(
        "has-chosen-cards-abilities",
        "choose a card exiled with this as the cost's ability resolves; this has every activated and"
        " triggered ability of the last card chosen that way"
        " (related: has-abilities-of-others)",
        "613.1f",
        whole=(
            r"choose an? [a-z]+ card exiled with this\.",
            r"this has all activated and triggered abilities of the last chosen card\.",
        ),
    ),
    Dummy(
        "secretly-choose-player",
        "as the enters trigger resolves, choose an opponent without revealing who; the choice is"
        " revealed by the ability that uses it"
        " (related: secretly-choose-opponent, made as the permanent enters)",
        "608.2d",
        whole=(r"secretly choose an opponent\.",),
    ),
    Dummy(
        "compare-with-chosen-number",
        "every permanent whose power or mana value compares as stated with the number just chosen or"
        " counted (at least the chosen number; no more than the counters removed) is destroyed or"
        " exiled at once",
        "608.2h",
        whole=(
            r"(?:destroy all|exile each other|exile all|destroy each) [^.,:\"]+? with (?:power|mana value)"
            r" (?:greater|less) than or equal to (?:the chosen number|the number of counters removed this"
            r" way)\.",
        ),
    ),
    Dummy(
        "can-attach-only-to",
        "this Equipment can be attached only to a creature of the stated quality: an effect or equip"
        " ability that would attach it elsewhere doesn't move it, and it becomes unattached if the"
        " creature stops fitting",
        "701.3b",
        whole=(r"this can be attached only to an? [^.,:\"]+\.",),
    ),
    Dummy(
        "tokens-created-under-your-control-instead",
        "a replacement for this turn: each token that would be created under an opponent's control is"
        " created under yours",
        "614.1a",
        whole=(
            r"each token that would be created under an opponent's control this turn is created under"
            r" your control instead\.",
        ),
    ),
    Dummy(
        "modular-puts-one-more",
        "a replacement: if a modular triggered ability would put +1/+1 counters on a creature you"
        " control, that many plus one are put on it"
        " (related: counter-placement-replacement (built))",
        "614.16",
        whole=(
            r"if a modular triggered ability would put one or more \+1/\+1 counters on a creature you"
            r" control, that many plus one \+1/\+1 counters are put on it instead\.",
        ),
    ),
    Dummy(
        "move-exiled-cards-with-counter",
        "every exiled card with the named counter on it (all of them, or those you own) moves where"
        " stated: to its owner's hand, or to the battlefield under its owner's control",
        "122.1",
        whole=(
            r"put all exiled cards you own with [a-z]+ counters on them into your hand\.",
            r"return all exiled cards with [a-z]+ counters on them to the battlefield under their owners'"
            r" control\.",
        ),
    ),
    Dummy(
        "destroy-all-but-chosen",
        "choose up to the stated number of creatures as this resolves, without targeting; all the"
        " others are destroyed",
        "608.2d",
        whole=(
            r"choose up to (?:one|two|three) (?:creatures?|permanents?)\.(?: destroy the rest\.)?",
            r"destroy the rest\.",
        ),
    ),
    Dummy(
        "chosen-player-adds-mana",
        "choose a player as this resolves; that player adds the stated mana",
        "106.4",
        whole=(rf"a player of your choice adds {_COSTS}\.",),
    ),
    Dummy(
        "add-noted-mana",
        "add mana of the type and amount this last noted, to be spent only on the card stated",
        "106.4",
        whole=(r"add this's last noted type and amount of mana\.",),
    ),
    Dummy(
        "each-player-plays-from-exile-with-this",
        "during each player's turn that player may play a land or cast a spell from among the cards"
        " exiled with this, spending mana as though it were any colour for that spell; when they do,"
        " they exile the top card of their library"
        " (related: play-from-exile-with-this)",
        "601.3",
        whole=(r"when they do, exile the top card of their library\.",),
    ),
    Dummy(
        "alternative-cost-while",
        "while the stated condition holds, you may pay the stated cost to cast this, instead of its"
        " (missing) mana cost"
        " (related: alternative-cost)",
        "118.9",
        whole=(rf"as long as [^.,:\"]+, you may pay {_COSTS} to cast this(?: spell)?\.",),
    ),
    Dummy(
        "next-spell-of-chosen-type-free",
        "the next spell of the chosen type you cast this turn may be cast without paying its mana"
        " cost"
        " (related: next-spell-rider (built), cast-without-paying-mana-cost)",
        "611.2f",
        whole=(
            r"the next spell you cast this turn of the chosen type can be cast without paying its mana"
            r" cost\.",
        ),
    ),
    Dummy(
        "untap-only-chosen-kind",
        "while the stated condition holds, during their untap step each player chooses one of the"
        " kinds of permanent listed and can untap only permanents of that kind",
        "502.3",
        whole=(
            r"as long as this is untapped, each player chooses [a-z]+, [a-z]+, or [a-z]+ during their"
            r" untap step\.",
            r"that player can untap only permanents of the chosen type this step\.",
        ),
    ),
    Dummy(
        "exchange-control-of-chosen-groups",
        "choose any number of creatures the first target player controls and the same number the"
        " second controls; those players exchange control of them, all or none",
        "701.12b",
        whole=(
            r"choose (?:any number|the same number) of creatures (?:another )?target player controls\.",
            r"those players exchange control of those creatures\.",
        ),
    ),
    Dummy(
        "sacrifice-at-random-and-repeat",
        "the target opponent sacrifices a permanent they control chosen at random; if it wasn't a"
        " land, do the same again until a land is sacrificed"
        " (related: random-choice)",
        "608.2d",
        whole=(
            r"target opponent chooses a permanent they control at random and sacrifices it\."
            r"(?: if a nonland permanent is sacrificed this way, repeat this process\.)?",
        ),
    ),
    Dummy(
        "each-player-puts-exiled-permanents-out",
        "each player turns face up the cards they own exiled with this, then puts the permanent cards"
        " among them onto the battlefield",
        "406.3",
        whole=(
            r"each player turns face up all cards they own exiled with this, then puts all permanent cards"
            r" among them onto the battlefield\.",
        ),
    ),
    Dummy(
        "you-and-target-each",
        "you and the target player each do the stated thing (draw a card), in turn order",
        "608.2f",
        whole=(
            r"you and (?:another )?target (?:player|opponent) each (?:draws?|mills?|gains?|loses?|discards?)"
            r" (?:(?!\band\b|\bthen\b|\binstead\b)[^.:\"])+\.",
        ),
    ),
    Dummy(
        "exile-until-for-each-counter",
        "for each of the named counters on this, exile up to one target of the kind described until"
        " this leaves the battlefield: that many separate targets"
        " (related: exile-until-event)",
        "610.3",
        whole=(
            r"for each [a-z]+ counter on it, exile up to one target [^.,:\"]+? until this leaves the"
            r" battlefield\.",
        ),
    ),
    Dummy(
        "choose-up-to-x-modes",
        "a modal ability: choose up to X of the modes, X as this last had it (its enters counters)",
        "700.2",
        whole=(r"choose up to x ?[-–—]?\.",),
    ),
    Dummy(
        "other-player-chooses-target",
        "the player named (the controller of the creature that died) chooses the target as the"
        " ability is put on the stack: a creature one of that player's opponents controls",
        "603.3d",
        whole=(r"its controller chooses target creature one of their opponents controls\.",),
    ),
    Dummy(
        "enchanted-doesnt-untap-while",
        "while the enchanted creature isn't legendary, it doesn't untap during its controller's"
        " untap step",
        "502.3",
        whole=(
            r"as long as enchanted creature isn't legendary, it doesn't untap during its controller's"
            r" untap step\.",
        ),
    ),
    Dummy(
        "chosen-names-cant-be-played",
        "nobody can cast spells or play lands with any of the names chosen for this"
        " (related: chosen-name-cant-be-cast (built))",
        "601.3",
        whole=(
            r"spells with the chosen names can't be cast and lands with the chosen names can't be"
            r" played\.",
        ),
    ),
    Dummy(
        "sacrificed-by-original-expansion",
        "each nontoken permanent whose name was first printed in the expansion named is sacrificed by"
        " its controller; the names are listed in the rules",
        "206.3b",
        whole=(
            r"each nontoken permanent with a name originally printed in the [a-z ]+ expansion is"
            r" sacrificed by its controller\.",
        ),
    ),
    Dummy(
        "result-row-grants-keyword",
        "a row of this card's die table: for that result, the creature gains the keyword shown until"
        " end of turn"
        " (related: die-result-row)",
        "706.3a",
        whole=(rf"(?:• ?)?\d+ ?[-–—] ?{_KW}\.",),
    ),
    Dummy(
        "ring-tempts-if-no-ring-bearer",
        "if you control no Ring-bearer as this resolves, the Ring tempts you",
        "701.54a",
        whole=(r"if you don't control a ring-bearer, the ring tempts you\.",),
    ),
    Dummy(
        "controls-how-players-vote",
        "this turn you make each player's choice whenever they vote",
        "701.38a",
        whole=(r"you choose how each player votes this turn\.",),
    ),
    Dummy(
        "create-tokens-equal-to-count",
        "create as many of the stated tokens as the words count (that many, from the instruction"
        " before; the number of counters among the creatures the target player controls), the count"
        " taken once as this resolves",
        "608.2h",
        whole=(
            _NO_SECOND + r"create that many (?:tapped )?[^.:\"]+? tokens?(?: with [^.:\"]+)?\.",
            _NO_SECOND
            + r"create a number of [^.:\"]+? tokens(?: with [^.:\"]+?)? equal to the number of counters"
            r" among [^.,:\"]+\.",
        ),
    ),
    Dummy(
        "target-damages-itself",
        "the target creature is the source of the stated damage and also what it's dealt to: its"
        " own abilities (lifelink, deathtouch) apply",
        "120.2b",
        whole=(r"target creature deals \d+ damage to itself\.",),
    ),
)

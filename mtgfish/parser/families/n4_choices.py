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
        "create-described-tokens",
        "",
        "",
        whole=(
            _NO_SECOND
            + r"(?:if you don't control a creature named [^,.\"]+, )?create [^.:\"]+?, an? legendary"
            r" (?:\d+|x)/(?:\d+|x) [^.:\"]*?\btoken\b(?: (?:with|that's) (?:[^.:\"]|\"[^\"]*\")+)?\.",
        ),
    ),
    Dummy(
        "create-token-of-named-card",
        "",
        "",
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
        "create-described-tokens",
        "",
        "",
        whole=(
            _NO_SECOND
            + r"create an? (?:\d+/\d+ )?[^.,:\"]+? token(?: with [^.,:\"]+)?(?:, an? (?:\d+/\d+ )?[^.,:\"]+?"
            r" token(?: with [^.,:\"]+)?)+,? and an? (?:\d+/\d+ )?[^.,:\"]+? token(?: with [^.,:\"]+)?\.",
        ),
    ),
    Dummy(
        "create-predefined-token",
        "",
        "",
        whole=(
            r"create your choice of an? [^.,:\"]+? token(?:, an? [^.,:\"]+? token)*,? or an? [^.,:\"]+?"
            r" token\.",
        ),
    ),
    Dummy(
        "create-described-tokens",
        "",
        "",
        whole=(
            r"(?!.*\bwhere x is\b)"
            + _NO_SECOND
            + _OTHERS
            + r" creates (?:[a-z0-9 ]+ )?(?=[^.:\"]*\btokens?\b)(?:[^.:\"]|\"[^\"]*\")+\.",
            r"enchanted opponent creates [^.:\"]+? token, [^.:\"]+? token,? and [^.:\"]+? token\.",
        ),
    ),
    Dummy(
        "create-described-tokens",
        "",
        "",
        whole=(
            rf"create {_NUM} \d+/\d+ {_COLOR}(?:, {_COLOR})+,? and {_COLOR} [^.,:\"]+? tokens?"
            r"(?: with [^.,:\"]+)?\.",
            rf"create {_NUM} \d+/\d+ [^.,:\"]+? tokens? that(?:'s| are) {_COLOR}(?:, {_COLOR})+,? and"
            rf" {_COLOR}\.",
        ),
    ),
    # -- Keyword abilities with an odd quality, cost or number --------------------
    Dummy(
        "equip-described",
        "",
        "",
        whole=(rf"equip [a-z]+(?:, [a-z]+)*,? or [a-z]+ {_COSTS}\.",),
    ),
    Dummy(
        "keyword-cost-reduced-as-described",
        "",
        "",
        whole=(
            rf"equip {_COSTS}\. this ability costs {_COSTS} less to activate"
            r"(?: for each [^.:\"]+|, where x is [^.:\"]+)\.",
        ),
    ),
    Dummy(
        "landcycling-described",
        "",
        "",
        whole=(rf"(?:[a-z]+ )?[a-z]+cycling {_COSTS}\.",),
    ),
    Dummy(
        "offering",
        "",
        "",
        whole=(r"[a-z]+ offering\.",),
    ),
    Dummy(
        "described-landwalk",
        "",
        "",
        whole=(r"snow (?:land|plains|island|swamp|mountain|forest)walk\.",),
    ),
    Dummy(
        "ward-other-cost",
        "",
        "",
        whole=(r"ward ?[-–—] ?(?:blight|collect evidence) \d+\.",),
    ),
    Dummy(
        "keyword-number-counted",
        "",
        "",
        whole=(r"(?:firebending|mobilize|devour) x(?:,? where x is [^.:\"]+)?\.",),
    ),
    Dummy(
        "keyword-action-as-described",
        "",
        "",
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
        "keyword-action-as-described",
        "",
        "",
        whole=(
            r"you recruit\.",
            r"(?:each (?:other )?(?:player|opponent)|(?:that|the) [a-z' ]+?)"
            r" (?:blights? \d+|recruits?|scry (?:\d+|x)|scries (?:\d+|x)|manifests? dread)\.",
        ),
    ),
    # -- Designations -------------------------------------------------------------
    Dummy(
        "goad-described",
        "",
        "",
        whole=(
            r"goad (?:all|each|any number of|up to (?:x|one|two|three|four)) [^.,:\"]+?"
            + _WHERE
            + r"\.",
        ),
    ),
    Dummy(
        "group-is-goaded",
        "",
        "",
        whole=(
            r"(?:enchanted creature|the tokens?|those tokens|it) (?:is|are) goaded"
            r"(?: for (?:as long as|the rest of) [^.,:\"]+)?\.",
        ),
    ),
    Dummy(
        "no-longer-suspected-or-goaded",
        "",
        "",
        whole=(
            r"(?:this|it|all suspected creatures|each creature you control) (?:is|are) no longer"
            r" (?:suspected|goaded)\.",
        ),
    ),
    # -- Standing rules and restrictions --------------------------------------------
    Dummy(
        "activated-abilities-cant-be-activated",
        "",
        "",
        whole=(
            r"activated abilities of [^.:\"]+? can't be activated\.",
            r"enchanted (?:creature|permanent|artifact|land)'s activated abilities can't be activated\.",
            r"enchanted player can't activate abilities that aren't mana abilities or loyalty"
            r" abilities\.",
        ),
    ),
    Dummy(
        "several-extra-turns",
        "",
        "",
        whole=(
            r"(?:target player )?takes? (?:two|three|four|x) extra turns after this one\.",
            r"for each [^.,:\"]+, take an extra turn after this one\.",
        ),
    ),
    Dummy(
        "skip-step",
        "",
        "",
        whole=(
            r"(?:players|each player|that player|you|target player) skips? (?:their|your)"
            r" (?:next )?(?:(?:two|three) )?(?:(?:untap|upkeep|draw) steps?|combat phases?|turns)\.",
        ),
    ),
    Dummy(
        "untap-group-during-others-untap-step",
        "",
        "",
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
        "cant-have-done-to-it",
        "",
        "",
        whole=(
            r"(?:until your next upkeep, )?(?:target permanent|this|permanents) can't phase (?:in|out)\.",
        ),
    ),
    Dummy(
        "cant-have-done-to-it",
        "",
        "",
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
        "is-stated-type",
        "",
        "",
        whole=(
            rf"(?:lands you control|all {_BASIC}|basic lands of the first chosen type|this(?: land)?"
            rf"|that land) (?:are|is)(?: an?)? (?:{_BASIC}|the (?:first |second )?chosen type)"
            r"(?: for as long as it has an? [a-z]+ counter on it)?\.",
        ),
    ),
    Dummy(
        "is-stated-type",
        "",
        "",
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
        "is-creature-with-stated-pt",
        "",
        "",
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
        "is-stated-type",
        "",
        "",
        whole=(
            r"during (?:your turn|turns other than yours), this(?: [a-z]+)? is an? [^.,:\"]*?\bcreature\b"
            r"[^.,:\"]*\.",
            r"this(?: [a-z]+)? is an? \d+/\d+ [^.,:\"]*?\bcreature\b[^.,:\"]*? as long as [^.,:\"]+\.",
        ),
    ),
    Dummy(
        "is-stated-type",
        "",
        "",
        whole=(
            r"(?:all nonland permanents|enchanted (?:permanent|land|creature)|permanents with [a-z]+"
            r" counters on them|all lands|target (?:snow|nonsnow basic) land) (?:is|are|becomes?)"
            r" (?:no longer )?(?:legendary|snow)\.",
            r"this isn't legendary if it's a token\.",
            r"the copy isn't legendary(?: and has starting loyalty x)?\.",
        ),
    ),
    Dummy(
        "is-stated-colour",
        "",
        "",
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
        "loses-stated-ability",
        "",
        "",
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
        "others-enter-with-stated-counters",
        "",
        "",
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
        "",
        "",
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
        "",
        "",
        whole=(
            rf"(?:this|it) enters with an? {_CTR} counter(?:, an? {_CTR} counter)*,? and an? {_CTR}"
            r" counter on it\.",
            r"(?:this|it) enters with your choice of [^.:\"]+? counters on it from among [^.:\"]+\.",
            r"(?:this|it) enters with [a-z ]+ and with x [+-]\d+/[+-]\d+ counters on it,? where x is"
            r" [^.:\"]+\.",
        ),
    ),
    Dummy(
        "put-stated-counters",
        "",
        "",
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
        "put-stated-counters",
        "",
        "",
        whole=(
            r"put an? [a-z]+ counter on [^.,:\"]+? or remove one from it\.",
            r"remove (?:an? [a-z]+|that) counter from [^.,:\"]+? or put another [^.,:\"]+? on it\.",
        ),
    ),
    Dummy(
        "remove-counters-from-described",
        "",
        "",
        whole=(
            r"remove all of them\.",
            rf"remove (?:all|up to {_NUM})(?: [a-z]+)? counters from (?:(?:up to one )?(?:another |other )?"
            r"target [^.:\"]+|all (?:(?!\band\b)[^.,:\"])+|permanents that player controls)\.",
        ),
    ),
    Dummy(
        "move-counters",
        "",
        "",
        whole=(
            r"move (?:a|any number of|all) [+-]\d+/[+-]\d+ counters? from [^.,:\"]+? onto [^.,:\"]+\.",
            r"put its [+-]\d+/[+-]\d+ counters on [^.,:\"]+\.",
        ),
    ),
    Dummy(
        "put-stated-counters",
        "",
        "",
        whole=(
            rf"put {_NUM} {_NAMED_CTR} counters? on (?!(?:this|it|target (?:creature|permanent|land"
            r"|artifact))\.)(?:(?!\band (?!\w+ed\b)[a-z]+)[^.,:\"])+\.",
            r"choose (?:two|three|four|five) [^.,:\"]+? and put an? [a-z]+ counter on each of them\.",
        ),
    ),
    Dummy(
        "put-stated-counters",
        "",
        "",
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
        "exile-with-counter",
        "",
        "",
        whole=(
            r"exile (?:this|the top card of [^.,:\"]+?) with (?:an?|two|three) [a-z]+ counters? on it\.",
        ),
    ),
    # -- Choices --------------------------------------------------------------------
    Dummy(
        "choose-targets-for-later",
        "",
        "",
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
        "players-pay-into-shared-x",
        "",
        "",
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
        "choose-stated-quality",
        "",
        "",
        whole=(r"choose an? (?:[a-z]+ )+card name(?: other than [^.,:\"]+)?\.",),
    ),
    Dummy(
        "gains-keyword-of-choice",
        "",
        "",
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
        "",
        "",
        whole=(
            r"(?:(?:that|target|each) player )?(?:un)?taps? (?:all|each|up to x target|an?) "
            r"(?:(?!\bduring\b|\bthen\b|\binstead\b|\bif\b|\bunless\b|\band\b)"
            r"[^.,:\"])+?(?:,? where x is [^.:\"]+)?\.",
            r"that player taps an? [^.:\"]+? they control for each [^.,:\"]+\.",
        ),
    ),
    Dummy(
        "tap-or-untap-described",
        "",
        "",
        whole=(
            r"you may tap or untap target permanent, then you may tap or untap another target"
            r" permanent\.",
        ),
    ),
    Dummy(
        "move-attachment",
        "",
        "",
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
        "",
        "",
        whole=(r"unattach (?:enchanted equipment|all equipment from [^.,:\"]+)\.",),
    ),
    Dummy(
        "turn-described-face-down-or-up",
        "",
        "",
        whole=(
            r"(?:as this enters, )?turn (?:any number of target|all(?: other)?|target face-down) [^.,:\"]+?"
            r" face (?:down|up)\.",
            r"turn that creature face up or put a \+1/\+1 counter on it\.",
        ),
    ),
    Dummy(
        "may-look-at-hidden-cards",
        "",
        "",
        whole=(
            r"(?:until end of turn, )?you may look at face-down creatures (?:your opponents|you don't)"
            r" control any time\.",
            r"look at target face-down creature\.",
        ),
    ),
    # -- Instructions to players, groups and game rules -------------------------------
    Dummy(
        "described-players-lose-the-game",
        "",
        "",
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
        "",
        "",
        whole=(r"(?:kicker \{x\}\. )?x can't be (?:0|greater than [^.,:\"]+)\.",),
    ),
    Dummy(
        "adds-mana-described",
        "",
        "",
        whole=(
            r"add (?:twice )?that much \{[^}]+\}\.",
            r"add \{[^}]+\} for each (?!creature\b)[^.,:\"]+\.",
            r"add x \{[^}]+\} or x \{[^}]+\}(?:,? where x is [^.:\"]+)?\.",
            r"add an amount of \{[^}]+\} equal to (?!the number of\b)[^.,:\"]+\.",
        ),
    ),
    Dummy(
        "create-described-tokens",
        "",
        "",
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
        "targets-changed-as-described",
        "",
        "",
        whole=(
            r"change the target of target activated ability with a single target\.",
            r"change the target to [^.,:\"]+? if able\.",
            r"reselect its target at random\.",
        ),
    ),
    Dummy(
        "counter-described-target",
        "",
        "",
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
        "deck-or-command-zone-rule",
        "",
        "",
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
        "controls-enchanted-described",
        "",
        "",
        whole=(
            r"the monarch controls enchanted creature\.",
            r"you control enchanted artifact creature\.",
        ),
    ),
    Dummy(
        "others-enter-tapped",
        "",
        "",
        whole=(
            r"permanents enter tapped this turn\.",
            r"creatures played by your opponents enter tapped\.",
        ),
    ),
    # -- Variants and rules a card or two needs --------------------------------------
    Dummy(
        "keyword-cost-reduced-as-described",
        "",
        "",
        whole=(rf"disguise {_COSTS}\. this cost is reduced by {_COSTS} for each [^.,:\"]+\.",),
    ),
    Dummy(
        "space-sculptor",
        "",
        "",
        whole=(r"space sculptor\.",),
    ),
    Dummy(
        "keyword-action-as-described",
        "",
        "",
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
        "",
        "",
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
        "",
        "",
        whole=(
            r"your devotion to each color and each combination of colors is increased by one\.",
        ),
    ),
    Dummy(
        "double-power-toughness",
        "",
        "",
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
        "abilities-trigger-additional-time-described",
        "",
        "",
        whole=(
            r"room abilities of dungeons you own trigger an additional time\.",
            r"for as long as this remains tapped, if a triggered ability of that creature triggers, that"
            r" ability triggers an additional time\.",
        ),
    ),
    Dummy(
        "coin-flips-come-up-heads",
        "",
        "",
        whole=(
            r"the first time you flip one or more coins each turn, those coins come up heads and you win"
            r" those flips\.",
        ),
    ),
    Dummy(
        "has-abilities-of-others",
        "",
        "",
        whole=(
            r"choose an? [a-z]+ card exiled with this\.",
            r"this has all activated and triggered abilities of the last chosen card\.",
        ),
    ),
    Dummy(
        "secretly-choose-opponent",
        "",
        "",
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
        "cost-paid-another-way",
        "",
        "",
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
        "exchange-control",
        "",
        "",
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
        "die-result-row",
        "",
        "",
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
        "create-described-tokens",
        "",
        "",
        whole=(
            _NO_SECOND + r"create that many (?:tapped )?[^.:\"]+? tokens?(?: with [^.:\"]+)?\.",
            _NO_SECOND
            + r"create a number of [^.:\"]+? tokens(?: with [^.:\"]+?)? equal to the number of counters"
            r" among [^.,:\"]+\.",
        ),
    ),
    Dummy(
        "described-creature-deals-damage",
        "",
        "",
        whole=(r"target creature deals \d+ damage to itself\.",),
    ),
)

"""Family B: counters, tokens, copies, power/toughness.

Counters (CR 122): entering, escaping or returning with counters, counted
amounts, player counters (experience, rad, poison, energy), removing, moving,
distributing and doubling counters, keyword counters, replacements on placing
counters, "can't have counters put on it". Tokens (CR 111): predefined tokens
the engine doesn't know (Lander, Mutagen, Vibranium...), Role tokens, token
copies. Copies (CR 707): becoming a copy, entering as a copy, copying a spell.
Power/toughness (CR 613.4, 604.3, 701.10, 510.1a): switching, doubling,
characteristic-defining P/T, setting base P/T, damage or crew by toughness.

Notes for the grammar side:
- "put-counters-counted", "enters-with-counters" (the fixed-number forms on
  "him"/"her") and "put-onto-battlefield-with-counters" are mostly grammar
  gaps: the engine can put counters and return cards; what is missing is the
  counted amount ("for each", "where X is", "equal to"), the gendered
  pronoun, or the "with ... counters on it" rider on a zone move.
- "set-base-power-toughness" with a fixed N/N could be a real reading if the
  engine has a layer-7b set effect.
- Anthems with unusual subjects ("each other creature you control that's a
  Wolf or a Werewolf gets +1/+1") are grammar (subject filters), not kinds.
"""

from __future__ import annotations

from ..dummies import COST, Dummy

#: dummies.REPLACEMENT (defined after the families are loaded, so spelled here).
REPLACEMENT = "replacement"

#: How many.
_N = (r"(?:a|an|one|two|three|four|five|six|seven|eight|nine|ten|\d+|x|twice x|that many|a number of"
      r"|an additional|one fewer|(?:two|three|four|x|that many) additional)")
#: A counter kind: "+1/+1", "-0/-2", "charge", "double strike"...
_KIND = r"(?:[+-]\d+/[+-]\d+|[+-]x/[+-]x|first strike|double strike|[a-z]+)"
#: Keyword counters (CR 122.1b).
_KW = (r"(?:flying|first strike|double strike|deathtouch|decayed|exalted|haste|hexproof|indestructible"
       r"|lifelink|menace|reach|shadow|trample|vigilance)")
#: The object pronoun.
_IT = r"(?:it|him|her|them)"
#: "this", "this creature", "it", "he", "she".
_THIS = r"(?:this(?: [a-z]+)?|it|he|she)"
#: Player-counter subjects.
_PLAYER = (r"(?:you|target player|target opponent|each player|each opponent|that player|that opponent"
           r"|they|defending player|enchanted player)")
#: Predefined tokens (CR 111.10) the engine doesn't create yet; Heartwood is
#: newer than the CR copy (its reminder text defines it).
_PREDEF = r"(?:lander|mutagen|vibranium|heartwood|walker|map|incubator|powerstone|junk|shard|gold)"
#: Role tokens (CR 111.10j-r).
_ROLE = r"(?:cursed|monster|royal|sorcerer|virtuous|wicked|young hero)"
#: The rest of a sentence, quoted abilities (which hold their own full stops) included.
#: A quoted ability ending in a full stop may be followed only by the sentence's end, a comma or
#: "and" (so "...activate.\" sacrifice that token ..." is not swallowed).
_REST = r'(?:[^."]|"[^"]*[^."]"|"[^"]*\."(?=\.$|,| and ))+'
#: A creature reference for P/T effects.
_WHOSE = (r"(?:this's|its|target creature's|equipped creature's|enchanted creature's|each creature's"
          r"|that creature's)")

DUMMIES: tuple[Dummy, ...] = (
    # -- Counters -------------------------------------------------------------
    Dummy(
        "enters-with-counters",
        "this permanent enters with counters of the named kind(s) on it: a fixed number, a chosen kind"
        " (\"your choice of a flying counter or a hexproof counter\"), or a number counted as it enters"
        " (\"for each color of mana spent to cast it\", \"for each time it was kicked\", \"where X is ...\")",
        "614.1c",
        whole=(
            _THIS + r" enters with " + _N + r" " + _KIND + r" counters? on " + _IT
            + r"(?: for each [^.]+|, where x is [^.]+)?\.",
            _THIS + r" enters with a number of " + _KIND + r" counters on " + _IT + r"(?: equal to [^.]+)?\.",
            _THIS + r" enters with your choice of [^.]*\bcounters?\b[^.]* on " + _IT + r"\.",
            _THIS + r" enters with a \+1/\+1 counter on it plus an additional \+1/\+1 counter on it\.",
        ),
    ),
    Dummy(
        "others-enter-with-additional-counters",
        "a replacement: each permanent matching the filter (other creatures you control, of the chosen"
        " type, ...) enters with N additional counters of the named kind (N fixed or counted, e.g. for"
        " each mana from an artifact source spent to cast it)",
        "614.1c",
        whole=(
            r"(?:(?:as long as [^,]+|this turn), )?(?:each|other|all)\b[^.]* enters? with " + _N
            + r" (?:additional )?" + _KIND + r" counters? on (?:it|them)"
            r"(?: for each [^.]+|, where x is [^.]+| if its mana value is \d+ or less)?\.",
        ),
    ),
    Dummy(
        "next-creature-enters-with-additional-counters",
        "a delayed one-shot replacement: the next creature spell you cast this turn (of the chosen type,"
        " if stated) enters with N additional counters of the named kind",
        "614.1c",
        whole=(
            r"when you next cast a creature spell(?: of that type)? this turn, that creature enters with "
            + _N + r" (?:additional )?" + _KIND + r" counters? on it(?:, where x is [^.]+)?\.",
        ),
    ),
    Dummy(
        "escapes-with-counters",
        "if this permanent escaped (was cast from a graveyard with escape), it enters with the stated"
        " counters (or the chosen one of them)",
        "702.138c",
        whole=(
            _THIS + r" escapes with (?:" + _N + r" " + _KIND + r" counters?|your choice of [^.]+ counters?)"
            r" on " + _IT + r"\.",
        ),
    ),
    Dummy(
        "put-onto-battlefield-with-counters",
        "the card returned or put onto the battlefield enters with the stated counters on it (\"with two"
        " additional +1/+1 counters\", \"with a finality counter\", \"with one fewer revival counter\")",
        "122.6",
        whole=(
            COST + r"return [^.]+ to the battlefield[^.]* with " + _N + r" " + _KIND + r" counters? on " + _IT
            + r"(?: for each [^.]+)?\.",
            COST + r"put [^.]+ onto the battlefield[^.]* with " + _N + r" " + _KIND + r" counters? on " + _IT
            + r"\.",
        ),
    ),
    Dummy(
        "exile-with-counter",
        "exile the card with a counter of the named kind on it (the counter stays on the card in exile and"
        " other abilities check for it: void, hit, stash, delay counters...)",
        "122.1",
        whole=(
            r"exile (?:it|that card)(?: from their graveyard)? with " + _N + r" [a-z]+"
            r" counters? on it\.",
            r"(?:target spell's controller|its owner) exiles it with " + _N + r" [a-z]+ counters? on it\.",
            r"exile (?:this|it) with \w+ [a-z]+ counters on it(?: and it gains suspend)?\.",
        ),
    ),
    Dummy(
        "put-counters-counted",
        "put counters of the named kind on the named objects, the number counted as the ability resolves"
        " (\"for each 1 damage dealt to you this turn\", \"where X is ...\", \"equal to that spell's mana"
        " value\", \"that number\")",
        "122.1",
        whole=(
            COST + r"put (?:a|an|one|two|three) " + _KIND + r" counters? on [^.]+? for each [^.]+\.",
            COST + r"(?:when you do, )?put x " + _KIND + r" counters on [^.]+, where x is [^.]+\.",
            COST + r"put a number of " + _KIND + r" counters (?:equal to [^.]+ )?on [^.]+\.",
            COST + r"put that number of " + _KIND + r" counters on [^.]+\.",
        ),
    ),
    Dummy(
        "keyword-counter",
        "put a keyword counter (flying, double strike, lifelink...; or the chosen one of the listed kinds)"
        " on the named objects: each gives the object that keyword while it's on it",
        "122.1b",
        whole=(
            COST + r"put (?:a|an|two) " + _KW + r" counters? on [^.]+\.",
            COST + r"put (?:your choice of )?(?:a|an) (?:" + _KW + r"|\+1/\+1)(?:, (?:" + _KW + r"|\+1/\+1))*,?"
            r" or (?:" + _KW + r"|\+1/\+1) counter on [^.]+\.",
        ),
    ),
    Dummy(
        "player-gets-counters",
        "the named player(s) get N counters of the named kind on themselves (experience, rad, poison,"
        " energy {E}); N fixed or counted (\"that many\", \"equal to ...\", \"for each ...\")",
        "122.1",
        whole=(
            r"(?:" + _PLAYER + r" )?gets? (?:a|an|one|two|three|four|five|six|x|that many|a number of)"
            r" (?:experience|rad|poison) counters?(?: equal to [^.]+| for each [^.]+"
            r"| if they don't have any rad counters)?\.",
            r"(?:" + _PLAYER + r" )?gets? (?:\{e\}|(?:a|one|two|three|four|five|six|x|that many) \{e\}"
            r"|an amount of \{e\})(?: equal to [^.]+|, where x is [^.]+)?\.",
            r"give (?:each|target) player (?:a|an|one|two) (?:rad|poison) counters?(?: for each [^.]+)?\.",
            r"that player gets (?:an additional|twice that many) (?:poison|rad) counters?\.",
        ),
    ),
    Dummy(
        "remove-counters",
        "remove the stated number (or all, or up to N, or any number) of counters, of the named kind or"
        " any kind, from the named objects",
        "122.1",
        whole=(
            COST + r"remove (?:a|an|one|two|three|x|all|any number of|up to (?:x|one|two|three|four))"
            r"(?: " + _KIND + r")? counters? from (?:target [^.]+|this|it|them|each [^.]+|among [^.]+"
            r"|all permanents)\.",
        ),
    ),
    Dummy(
        "for-each-counter-removed",
        "count the counters removed to pay this ability's cost (\"removed this way\") and scale the"
        " effect by it: add that much mana, put that many counters, or give +N/+0",
        "601.2h",
        whole=(
            r"add (?:\{[wubrgc]\}|one mana of any color) for each [a-z]+ counter removed this way\.",
            r"put a " + _KIND + r" counter on this for each [a-z+/1 ]*counter removed this way\.",
            r"for each counter removed this way, this gets [+-]\d+/[+-]\d+(?: until end of turn)?\.",
        ),
    ),
    Dummy(
        "move-counters",
        "move counters (one, all, any number, or one of each kind) from one object onto another: remove"
        " each from the first and put it on the second, or move none if either can't happen",
        "122.5",
        whole=(
            COST + r"move (?:a|all|any number of|x) counters?(?: of each kind not on this)? from [^.]+"
            r" onto [^.]+\.",
            COST + r"move a counter of each kind not on this from [^.]+ onto [^.]+\.",
            r"move (?:a|an|one|any number of) [^.\"]*?counters? from [^.\"]+? onto [^.\"]+\.",
        ),
    ),
    Dummy(
        "distribute-counters",
        "distribute N counters of the named kind among the targets, the division announced as the spell"
        " or ability is put on the stack (each target gets at least one)",
        "601.2d",
        whole=(COST + r"distribute [^.]*\bcounters\b[^.]* among [^.]+\.",),
    ),
    Dummy(
        "double-counters",
        "double the number of counters (of the named kind) on the named objects: give each as many of"
        " those counters as it already has",
        "701.10e",
        whole=(COST + r"double the number of (?:" + _KIND + r" |each kind of )?counters on [^.]+\.",),
    ),
    Dummy(
        "another-counter-of-each-kind",
        "for each kind of counter already on the target permanent (or player), give it another counter of"
        " that kind (or, where stated, remove one of that kind instead)",
        "122.1",
        whole=(
            COST + r"for each kind of counter on target permanent(?: or player)?, (?:give that permanent or"
            r" player another counter of that kind|put another counter of that kind on it(?: or remove one"
            r" from it)?)\.",
        ),
    ),
    Dummy(
        "counter-placement-replacement",
        "a replacement on putting counters: if counters would be put on the named objects or players (or a"
        " player would get counters, or energy), twice / half / that many plus one of each kind are put"
        " instead",
        "614.1a",
        whole=(
            r"if (?:you|an opponent) would put one or more counters on [^.]+, (?:they )?put (?:twice that"
            r" many|half that many|that many plus one) of each of those kinds of counters on [^.]+ instead(?:, rounded (?:up|down))?\.",
            r"if you would get one or more (?:counters|\{e\}), you get (?:that many plus one|twice that many)"
            r"(?: of each of those kinds of counters| \{e\})? instead\.",
            r"if one or more counters would be put on [^.]+, that many plus one of each of those kinds of"
            r" counters are put on that permanent instead\.",
        ),
    ),
    Dummy(
        "counters-cant-be-put",
        "the named objects can't have counters (of the named kind) put on them, including as they enter;"
        " or the named players can't get counters",
        "122.6",
        whole=(
            r"(?:this|it|creatures you control|target creature) can't have (?:" + _KIND + r" )?counters put on"
            r" (?:it|them)\.",
            r"players can't get counters\.",
            r"counters can't be put on [^.]+\.",
        ),
    ),
    Dummy(
        "counters-remain-across-zones",
        "this keeps its counters as it moves to any zone other than a hand or library (an exception to"
        " counters ceasing to exist on a zone change)",
        "122.2",
        whole=(r"counters remain on this as it moves to any zone other than a player's hand or library\.",),
    ),
    # -- Tokens ---------------------------------------------------------------
    Dummy(
        "create-predefined-token",
        "create N of the named predefined token (Lander, Mutagen, Vibranium, Map, Incubator, Powerstone,"
        " Junk, Shard, Gold, Walker, Heartwood), tapped if stated, with the characteristics its"
        " definition gives",
        "111.10",
        whole=(
            COST + r"(?:" + _PLAYER + r" )?creates? (?:a|an|one|two|three|four|x|\d+) (?:tapped )?" + _PREDEF
            + r" tokens?(?: for each [^.]+|, where x is [^.]+)?\.",
            r"(?:(?:you|each player|each opponent|target player|target opponent|that player|the player|that opponent|its owner|its controller|enchanted opponent|enchanted player|that attacking player|the attacking player|the exiled card's owner|defending player) )?creates? (?:your choice of )?(?:an? (?:clue|food|treasure|blood|map|junk|powerstone) token, )+(?:or|and) an? (?:clue|food|treasure|blood|map|junk|powerstone) token\.",
        ),
    ),
    Dummy(
        "create-role-token",
        "create the named Role token (Cursed, Monster, Royal, Sorcerer, Virtuous, Wicked, Young Hero)"
        " attached to the named creature; a creature keeps only the newest Role its controller put on it",
        "111.10j",
        whole=(
            COST + r"(?:for each [^,]+, )?create an? " + _ROLE + r" role token attached to [^.]+\.",
        ),
    ),
    Dummy(
        "create-token-copy",
        "create N tokens that are copies of the named object (tapped, attacking, if stated), with the"
        " stated exceptions to the copiable values (\"except it isn't legendary\", \"except it's a 1/1\")",
        "707.2",
        whole=(
            COST + r"(?:(?:when you do|for each [^,]+), )?(?:have [^.]+? |(?:you|target player|target opponent"
            r"|each opponent|its controller|each friend|each of your teammates|that player) )?creates?"
            r" (?:a|an|one|two|three|x|that many) (?:tapped )?(?:and attacking )?(?:token that's a copy"
            r"|tokens that are copies) of " + _REST + r"\.",
            r"instead create that many tokens that are copies of [^.]+\.",
        ),
    ),
    # -- Copies ---------------------------------------------------------------
    Dummy(
        "becomes-copy",
        "the named permanent becomes a copy of the named object (for the stated duration), with the stated"
        " exceptions (\"except it has this ability\", \"except its name is this\")",
        "707.2",
        whole=(
            COST + r"(?:(?:until [^,]+|when you do), )?(?:have )?(?:this(?: vehicle| creature)?|it|that creature|enchanted creature"
            r"|target [^.]+?|each [^.]+?|any number of [^.]+?|up to one [^.]+?) (?:each )?becomes? a copy of"
            r" " + _REST + r"\.",
            r"(?:enchanted|equipped) creature is a copy of the (?:last )?chosen (?:creature|card)\.",
        ),
    ),
    Dummy(
        "enters-as-copy",
        "this (or the named permanents) may enter as a copy of a chosen object (Clone), tapped if stated,"
        " with the stated exceptions to the copiable values",
        "707.5",
        whole=(
            r"(?:you may )?have this enter (?:tapped )?as a copy of " + _REST + r"\.",
            r"(?:nontoken )?creatures you control enter as a copy of [^.]+\.",
        ),
    ),
    Dummy(
        "copy-spell",
        "put a copy of the named spell (or ability) on the stack, once, N times, or once for each of"
        " something counted; with the stated exceptions; its controller may choose new targets",
        "707.10",
        whole=(
            COST + r"(?:when you next cast [^,]+ this turn, )?(?:also |each other player )?cop(?:y|ies)"
            r" (?:it|that spell(?: or ability)?|the spell|target [^.,]*spell(?: [^.,]*)?)"
            r"(?: for each [^.]+| (?:twice|three times|x times)|, except [^.]+)?\."
            r"(?: you may choose new targets for the cop(?:y|ies)\.)?",
        ),
    ),
    # -- Power / toughness ----------------------------------------------------
    Dummy(
        "switch-power-toughness",
        "switch the named creature(s)' power and toughness (for the stated duration): layer 7d",
        "613.4d",
        whole=(
            COST + r"(?:until end of turn, )?switch " + _WHOSE + r" power and toughness(?: until end of turn)?\.",
            COST + r"switch the power and toughness of (?:each of (?:any number of|up to (?:one|two|three))"
            r" target creatures|target creature)(?: until end of turn)?\.",
        ),
    ),
    Dummy(
        "double-power-toughness",
        "double the named creature's power and/or toughness (it gets +X/+0 etc., X its value as this"
        " resolves; N times if stated) until end of turn",
        "701.10b",
        whole=(
            COST + r"(?:until end of turn, )?double " + _WHOSE + r" (?:power|toughness|power and toughness)"
            r"(?: (?:x|two|three) times)?(?: until end of turn)?\.",
            COST + r"double the (?:power|toughness|power and toughness) of (?:each creature you control"
            r"|target creature)(?: until end of turn)?\.",
            r"triple [^.\"]+? power(?: and toughness)?[^.\"]*\.",
        ),
    ),
    Dummy(
        "assigns-damage-by-toughness",
        "the named creatures assign combat damage equal to their toughness rather than their power (for"
        " the stated duration)",
        "510.1a",
        whole=(
            r"(?:until end of turn, )?(?:each creature you control|target creature you control|this|creatures"
            r" you control) assigns? combat damage equal to its toughness rather than its power(?: this turn)?\.",
            # The stretch the mesh leaves after "each creature you control assigns combat damage".
            r"equal to its toughness rather than its power(?: this turn)?\.",
        ),
    ),
    Dummy(
        "crew-station-using-toughness",
        "the named creatures crew Vehicles (or station permanents) using their toughness rather than"
        " their power",
        "702.122a",
        whole=(
            r"(?:this )?crews vehicles using its toughness rather than its power\.",
            r"each creature you control with toughness greater than its power stations permanents using its"
            r" toughness rather than its power\.",
        ),
    ),
    Dummy(
        "pt-defined-by-count",
        "this creature's power and/or toughness are each equal to the stated count or value (\"the number of"
        " differently named lands you control\", \"the life paid as it entered\"), recomputed continuously:"
        " a characteristic-defining ability (layer 7a), or for values fixed as it entered, layer 7b",
        "604.3",
        whole=(
            r"(?:its|this's) power and toughness are each equal to [^.]+\.",
            r"(?:its|this's) power is equal to [^.]+?(?: and its toughness is equal to [^.]+)?\.",
            r"its toughness is equal to [^.]+\.",
        ),
    ),
    Dummy(
        "set-base-power-toughness",
        "set the named creature's base power and/or toughness to N/N (or to the stated value) for the"
        " stated duration: layer 7b",
        "613.4b",
        whole=(
            r"(?:until end of turn, )?(?:target (?:attacking )?creature(?: you control| with flying| an opponent"
            r" controls)?|enchanted creature|equipped creature"
            r"|this|nonlegendary creatures enchanted player controls|other creatures you control that are"
            r" enchanted by auras you control) (?:has|have) base (?:power and toughness \d+/\d+|power \d+"
            r"|toughness \d+)(?: until end of turn)?\.",
            r"(?:until end of turn, )?(?:have )?(?:its|this's|that creature's) base power and toughness"
            r" become \d+/\d+(?: or \d+/\d+)?\.",
            r"(?:until (?:end of turn|your next turn), )?this's base power becomes (?:equal to [^.]+|twice [^.]+)\.",
            r"have its base power become [^.]+\.",
        ),
    ),
    Dummy(
        "becomes-creature-pt-equal-to-mana-value",
        "the named noncreature artifact(s) become artifact creatures with power and toughness each equal"
        " to their mana value, for the stated duration (layers 4 and 7b)",
        "613.1d",
        whole=(
            r"(?:until (?:end of turn|your next turn|your next upkeep), )?(?:up to one )?target noncreature"
            r" artifact becomes an artifact creature with power and toughness each equal to its mana value"
            r"(?: until end of turn)?\.",
            r"each noncreature artifact is an artifact creature with power and toughness each equal to its"
            r" mana value\.",
        ),
    ),
)

FLAGS = {
    "counter-placement-replacement": frozenset({REPLACEMENT}),
    "others-enter-with-additional-counters": frozenset({REPLACEMENT}),
    "next-creature-enters-with-additional-counters": frozenset({REPLACEMENT}),
}

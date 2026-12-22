"""Family D: combat (attack/block rules, damage assignment, extra combats),
timing and activation limits, modes, and choices made on resolution.

Patterns are matched against ``dummies._norm`` text (lowercase, the card's
own name already "this", a final "."). Each pattern carries the mechanic's
own words; the subjects and filters around them are the kind's parameters.
"""

from __future__ import annotations

from ..dummies import Dummy

# dummies.DRAWBACK is defined after the family modules are imported.
DRAWBACK = "drawback"

# A combat subject: the creature(s) the rule is about ("this", "enchanted
# creature", "target creature an opponent controls", "each creature you
# control with a +1/+1 counter on it"). No commas or periods, so it can't run
# across clauses.
# Word by word, never "and", "must", "untap" or "attacks" (a second clause
# or a different requirement, not a subject).
_W = r"(?!(?:and|must|untap|attacks)\b)[a-z0-9+/'{}-]+"
_SUBJ = r"(?:" + _W + r"(?: " + _W + r")*?)"
# An optional leading "as long as ..., " condition (the engine must check it).
_COND = r"(?:as long as [^.,]+, )?"
# An optional trailing condition.
_TAIL = r"(?: (?:as long as|unless) [^.]+)?"
_PRON = r"(?:it|they|he|she)"
_NUM = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)"

DUMMIES: tuple[Dummy, ...] = (
    # -- Blocking ------------------------------------------------------------
    Dummy(
        "block-additional-creatures",
        "the subject can block N additional attackers each combat (or this turn), or any number of"
        " attackers; N may be counted (\"for each Equipment attached to this\"), and a stated"
        " \"as long as\" condition gates it",
        "509.1a",
        whole=(
            _COND + _SUBJ + r" can block (?:an additional (?:" + _NUM + r" )?creatures?|any number of creatures)"
            r"(?: each combat| this turn)?(?: for each [^.]+)?" + _TAIL + r"\.",
        ),
    ),
    Dummy(
        "block-as-though-evasion",
        "the subject can block attackers with the named evasion (shadow, flying) as though it had that"
        " ability or as though they didn't, or block the named creatures as though it had reach",
        "509.1b",
        whole=(
            _SUBJ + r" can block (?:creatures with shadow|[a-z]+) as though (?:it had (?:shadow|reach|flying)"
            r"|they didn't have shadow)\.",
        ),
    ),
    Dummy(
        "landwalk-ignored",
        "creatures with the named landwalk can be blocked as though they didn't have it (the landwalk"
        " evasion is switched off for blocking)",
        "702.14",
        whole=(
            r"creatures with (?:[a-z]+walk|landwalk abilities) can be blocked as though they didn't have"
            r" (?:[a-z]+walk|those abilities)\.",
        ),
    ),
    Dummy(
        "blocker-filter-restriction",
        "a blocking restriction on the attacker side: the subject can't be blocked by creatures matching"
        " the filter (or, with \"except by\", by creatures not matching it), or the filtered creatures"
        " can't block it; for the stated duration (static, this turn, this combat)",
        "509.1b",
        whole=(
            _COND + _SUBJ + r" can't be blocked(?: this turn| this combat)? by (?!more than )[^.]+\.",
            _COND + _SUBJ + r" can't be blocked(?: this turn| this combat)? except by (?!" + _NUM
            + r" or more creatures)[^.]+\.",
            _COND + r"(?:creatures|[a-z0-9 +/'-]+ creatures?)(?: [a-z0-9 +/'-]+)? can't block"
            r" (?:this|it|him|her)(?: this turn| this combat)?\.",
            r"target (?:[a-z ]+ )?creature(?: [a-z ]+)? can't block this this turn\.",
        ),
    ),
    Dummy(
        "min-blockers",
        "the subject can't be blocked except by N or more creatures (a minimum number of blockers, as"
        " menace with N=2)",
        "509.1b",
        whole=(
            _COND + _SUBJ + r" can't be blocked(?: this turn)? except by " + _NUM + r" or more creatures"
            r"(?: this turn)?\.",
        ),
    ),
    Dummy(
        "block-requirement",
        "a blocking requirement: the named creature(s) block this turn / this combat / each combat if"
        " able, either any attacker or the named one (\"blocks it\", \"blocks target creature\", \"block"
        " each attacking creature\")",
        "509.1c",
        whole=(
            r"(?:" + _SUBJ + r" )?blocks?(?: (?:this|it|that [a-z]+|target creature|each attacking creature))?"
            r"(?: this turn| this combat| each combat) if able\.",
            r"(?:you may )?have " + _SUBJ + r" block (?:it|this)(?: this turn| this combat) if able\.",
        ),
    ),
    Dummy(
        "lure-this-turn",
        "a one-shot lure: until end of turn, every creature able to block the target creature does so"
        " (the 509.1c requirement created by a resolving effect; the static form is \"lure\")",
        "509.1c",
        whole=(r"all creatures able to block target creature this turn do so\.",),
    ),
    Dummy(
        "max-attackers-blockers",
        "a cap on the number of creatures that can attack (a player or permanent, if named) or block"
        " each combat: no more than N, checked when attackers or blockers are declared",
        "508.1c",
        whole=(
            _COND + r"no more than " + _NUM + r" creatures? can (?:attack|block)(?: you| this)? each combat\.",
            r"each opponent can't block with more than " + _NUM + r" creatures? this combat\.",
        ),
    ),
    Dummy(
        "choose-attackers-blockers",
        "the controller of this effect, not the active or defending player, declares which creatures"
        " attack or block (and how those creatures block) for the stated turn or combat",
        "508.1",
        whole=(
            r"you choose which creatures (?:attack|block) this (?:turn|combat)(?: and how those creatures block)?\.",
            r"(?:and )?how those creatures block\.",
        ),
    ),
    # -- Attacking -----------------------------------------------------------
    Dummy(
        "attack-requirement",
        "an attack requirement: the named creature(s) attack this turn / this combat / each combat (or"
        " during the named later turn) if able, the named player or permanent if one is named; with"
        " \"or blocks\" it also blocks if able; \"unless ...\" switches it off",
        "508.1d",
        whole=(
            r"(?:(?:during|until) [^,.]+, )?(?:" + _SUBJ + r" )?(?:also )?attacks?(?: or blocks)?"
            r"(?: (?:you|this|target opponent|that player|a player|an opponent)(?! each)[a-z ]*?)?"
            r"(?: this turn| this combat| each combat| during (?:its|their) controller's next (?:turn|combat phase))?"
            r" if able(?: unless [^.]+)?\.",
        ),
    ),
    Dummy(
        "attack-as-though-no-defender",
        "the subject can attack (this turn, or while the stated condition holds) as though it didn't"
        " have defender",
        "702.3b",
        whole=(
            _COND + _SUBJ + r" can attack(?: this turn)? as though (?:it|they) didn't have defender"
            + _TAIL + r"\.",
            _COND + r"this can attack players who attacked you during their last turn as though it didn't"
            r" have defender\.",
        ),
    ),
    Dummy(
        "attack-as-though-haste",
        "the subject can attack (the named players) as though it had haste (ignores summoning sickness"
        " for attacking only), unless the stated condition holds",
        "302.6",
        whole=(
            _SUBJ + r" can attack(?: [a-z ]+?)? as though (?:it|they|those creatures) had haste"
            r"(?: unless [^.]+)?\.",
        ),
    ),
    Dummy(
        "attack-block-alone-restriction",
        "the subject can't attack (or block, or either) alone, or can attack only alone; \"unless ...\""
        " switches it off",
        "508.1c",
        whole=(
            r"this(?: creature)? can't (?:attack|block|attack or block) alone(?: unless [^.]+)?\.",
            r"this(?: creature)? can only attack alone\.",
        ),
    ),
    Dummy(
        "exert-as-attacks",
        "an optional cost to attack: as the creature is declared an attacker its controller may exert"
        " it (it won't untap during their next untap step); \"when you exert\" abilities key off it",
        "701.43",
        whole=(r"(?:you may )?exert (?:this|it)(?: creature)? as it attacks\.",),
    ),
    # -- Combat damage, removal, extra combats ---------------------------------
    Dummy(
        "assign-damage-as-though-unblocked",
        "the named blocked creature(s) (optionally, for each one) may assign combat damage this turn"
        " as though they weren't blocked (to the player or permanent they attack)",
        "510.1c",
        whole=(
            r",? ?(?:for each [^,.]+, )?(?:you may )?have " + _SUBJ + r" assign (?:its|their|his|her)"
            r" combat damage(?: this turn)? as though " + _PRON + r" (?:weren't|wasn't) blocked\.",
            _SUBJ + r" assign their combat damage(?: this turn)? as though they weren't blocked\.",
        ),
    ),
    # "assigns combat damage equal to its toughness rather than its power" is
    # family B's "assigns-damage-by-toughness" (b_counters_tokens.py).
    Dummy(
        "remove-from-combat",
        "remove the named creature(s) from combat: they stop being attacking or blocking creatures"
        " and deal and receive no combat damage",
        "506.4",
        whole=(
            r"remove (?:target (?:attacking or blocking |attacking |blocking )?creature(?: [a-z ]+?)?|this"
            r"|both of them|it) from combat\.",
        ),
    ),
    Dummy(
        "additional-combat-phase",
        "add an additional combat phase after the named phase (this phase, the first combat phase,"
        " the second main phase), optionally followed by an additional main phase",
        "500.8",
        whole=(
            r"after (?:this phase|the (?:first|second) (?:combat|main) phase this turn), there(?: is|'s) an"
            r" additional combat phase(?:,? followed by an additional main phase)?\.",
            r"there is an additional combat phase after this phase(?:,? followed by an additional main phase)?\.",
        ),
    ),
    Dummy(
        "untap-attackers",
        "untap every creature (you control, if stated) that attacked this turn (needs a record of"
        " this turn's attackers)",
        "701.26",
        whole=(
            r"(?:at the beginning of that combat, )?untap all creatures(?: you control)? that attacked this turn\.",
        ),
    ),
    Dummy(
        "untap-limit",
        "during their untap steps, players can't untap more than N permanents of the named kind (each"
        " player chooses which), while the stated condition holds",
        "502.3",
        whole=(
            _COND + r"players can't untap more than " + _NUM + r" [a-z ]+? during their untap steps\.",
        ),
    ),
    # -- Timing and activation limits ------------------------------------------
    Dummy(
        "once-per-turn-permission",
        "the permission the sentence grants (play or cast from a zone, an alternative cost) can be used"
        " only once each turn, or once during each of its controller's turns: a per-source, per-turn use"
        " count",
        "601.3",
        whole=(r"once (?:each turn|during each of your turns)\.",),
    ),
    Dummy(
        "trigger-once-each-turn",
        "\"do this only once each turn\": the triggered ability triggers only if its controller hasn't"
        " yet taken the indicated action this turn",
        "603.2h",
        whole=(r"do this only once each turn\.",),
    ),
    Dummy(
        "activation-by-other-players",
        "who may activate the ability: any player, or only the controller's opponents (the subject"
        " before \"may\"; when the mesh split it off, the card's \"any player\" or \"only your opponents\")"
        " each paying the cost, with the stated timing (\"but only during their turn\", \"only as a sorcery\")",
        "602.2",
        whole=(
            r"(?:any player |only your opponents )?may activate this ability"
            r"(?:,? (?:but|and) only (?:during [^.]+|as a sorcery|any time they could cast a sorcery))?\.",
        ),
    ),
    # -- Modes, choices, triggers, face down -----------------------------------
    Dummy(
        "choose-same-mode-more-than-once",
        "a modal spell or ability whose controller may choose the same mode more than once",
        "700.2d",
        whole=(r"(?:you may )?choose the same mode more than once\.",),
    ),
    Dummy(
        "pawprint-modes",
        "pawprint modes: choose up to N {P} worth of modes, each mode costing its number of pawprints"
        " (the same mode may be chosen more than once)",
        "700.2i",
        whole=(r"choose up to " + _NUM + r" \{p\} worth of modes\.(?: you may choose the same mode more than once\.)?",),
    ),
    Dummy(
        "choose-on-resolution",
        "as the effect resolves, the named player chooses (without targeting) one object or player"
        " matching the filter - for each player or opponent if stated - or one of the objects the previous"
        " sentence named (\"you choose one of them\"); later words (\"that creature\", \"that card\") refer"
        " to the choice",
        "608.2d",
        whole=(
            r"(?:for each (?:player|opponent), )?(?:you )?choose (?:a|an|one) (?!target\b)(?:creature|artifact"
            r"|enchantment|planeswalker|land|permanent|nonland permanent)(?: or (?:creature|artifact|enchantment"
            r"|planeswalker|land))?(?: card)? (?:you control|you don't control|an opponent controls|that player"
            r" controls)\.",
            r"(?:you )?choose (?:a player|an opponent)\.",
            r"(?:and )?you choose one of (?:them|those cards)\.",
        ),
    ),
    Dummy(
        "triggers-additional-time",
        "a triggered ability matching the filter (of the named sources, or caused by the named event)"
        " triggers one additional time, while the stated condition holds",
        "603.2d",
        whole=(
            _COND + r"(?:if [^.]+ triggers?, )?that ability triggers an additional time\.",
        ),
    ),
    Dummy(
        "piles-choose-attackers",
        "separate the named player's creatures into two piles; that player chooses a pile, and only"
        " creatures in it can attack this turn (Fight or Flight; the piles as in 700.3)",
        "508.1c",
        whole=(
            r"separate all creatures (?:that player|target opponent|an opponent|defending player) controls"
            r" into two piles\. only creatures in the pile of their choice can attack this turn\.",
        ),
    ),
    Dummy(
        "pay-or-cant-attack-you",
        "the named player may pay the stated amount (X counted as stated); if they don't, they can't"
        " attack you this combat (Champions of Minas Tirith); an \"if you're the monarch\" lead-in gates it",
        "508.1d",
        whole=(
            r"(?:if you're the monarch, )?that (?:player|opponent) may pay \{[^}]+\}(?:, where x is [^.]+)?\."
            r" if they don't, they can't attack you this combat\.",
        ),
    ),
    Dummy(
        "turn-face-down-or-up",
        "turn the named permanent(s) face down (a 2/2 face-down creature with no text, name, subtypes or"
        " mana cost) or face up (regaining its characteristics; 708.8)",
        "708.2",
        whole=(
            r"turn (?:this|it|target creature(?: with a morph ability)?|a face-down creature you control"
            r"|target face-down creature|target face-down attacking creature you control) face (?:down|up)\.",
        ),
    ),
)

#: Drawbacks: switching them off makes the card stronger than printed.
FLAGS = {
    "attack-block-alone-restriction": frozenset({DRAWBACK}),
    "once-per-turn-permission": frozenset({DRAWBACK}),
    "trigger-once-each-turn": frozenset({DRAWBACK}),
    "activation-by-other-players": frozenset({DRAWBACK}),
}


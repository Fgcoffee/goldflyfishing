"""Family N5: static abilities at the end of the gap - what objects are, which
spells have a keyword, and what can't be done (CR 604, 613, 101.2).

Placeholders only: each names one shape the engine doesn't do yet, with the
rule it follows. Patterns are matched against the whole ability, lower case,
the card's name already "this"."""

from __future__ import annotations

from ..dummies import Dummy

_COLOUR = r"(?:white|blue|black|red|green|colorless|all colors|the chosen color)"
_BASIC = r"(?:plains|islands?|swamps?|mountains?|forests?)"
#: a noun phrase with no verb that would make the sentence something else
_WHAT = r"(?!(?:it|they|that|those|if|when|whenever|at|you|its|there)\b)[^.,\"]+?"
_LEAD = r"(?:(?:as long as|during|if) [^.,\"]+, )?"
_NUMBER = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)"

DUMMIES = (
    # -- What objects are (layers 4, 5 and 6) ------------------------------------
    Dummy(
        "is-stated-colour",
        "the objects named are the stated colour(s), in place of their own unless the words say in"
        " addition (layer 5)"
        " (related: sets-own-color for this permanent alone, becomes-stated-colour-or-type for a turn)",
        "613.1e",
        whole=(
            rf"{_LEAD}{_WHAT} (?:is|are) (?:also )?{_COLOUR}(?: and {_COLOUR})*\.",
            rf"all cards that aren't on the battlefield, spells, and permanents are {_COLOUR}(?: in addition to their other colors)?\.",
        ),
    ),
    Dummy(
        "is-stated-type",
        "the objects named are the stated card type, subtype or supertype (or no longer are), for as"
        " long as the static ability applies (layer 4); types are kept only where the words say so",
        "613.1d",
        whole=(
            rf"{_LEAD}{_WHAT} (?:is|are) (?:also )?(?:an? )?[a-z][a-z' -]*? in addition to (?:its|their) other"
            r" (?:[a-z]+ )?types?\.",
            rf"{_LEAD}{_WHAT} (?:is|are|isn't|aren't) (?:no longer )?(?:legendary|snow|basic)(?: if it's a token)?\.",
            rf"{_LEAD}{_WHAT} (?:is|are) (?:the (?:second )?chosen (?:basic land |land |creature )?type|every [a-z ]*type|{_BASIC})\.",
            rf"{_LEAD}(?:this|it)(?: [a-z]+)? (?:isn't an? [a-z]+|is an artifact creature)\.",
            r"it's still an? (?!land\b)[a-z]+\.",
        ),
    ),
    Dummy(
        "is-creature-with-stated-pt",
        "the objects named are creatures with the stated base power and toughness (layer 7b) and the"
        " stated colours, creature types and abilities (layers 4 to 6), for as long as the static"
        " ability applies",
        "613.4b",
        whole=(
            rf"{_LEAD}{_WHAT} (?:is|are) (?:an? )?\d+/\d+ (?:[a-z]+ )*?creatures?(?: with [^.\"]+)?"
            r"(?: that are still [a-z]+)?(?: in addition to (?:its|their) other types)?\.",
            rf"{_LEAD}{_WHAT} (?:is|are) an? [a-z ]+? with base power and toughness \d+/\d+(?:, [a-z]+)*(?:,? and [a-z]+)?\.",
        ),
    ),
    Dummy(
        "sets-base-power-or-toughness-alone",
        "the object named has the stated base power, or the stated base toughness, the other left as it"
        " is (layer 7b); until end of turn where stated",
        "613.4b",
        whole=(
            rf"(?:until end of turn, )?(?:it|{_WHAT}) (?:has|have) base (?:power|toughness) \d+"
            r"(?: or base (?:power|toughness) \d+)?(?: and gains? [a-z ]+)?(?: until end of turn)?\.",
        ),
    ),
    Dummy(
        "group-has-quoted-ability",
        "the objects named have the ability in quotation marks (layer 6), itself one the parser can't"
        " read yet; for the stated time, or as long as this static ability applies",
        "613.1f",
        whole=(
            rf"(?:until end of turn, )?{_LEAD}{_WHAT} (?:has|have|gains?) (?:[a-z ,]+ and )?\"[^\"]+\""
            r"(?: until end of turn)?\.?",
            r"(?:it|that [a-z]+|those tokens) (?:gains?|has|have) [^.\"]*\"[^\"]+\"[^.\"]*\.?",
            r"for as long as [^,\"]+, it has \"[^\"]+\"\.?",
        ),
    ),
    Dummy(
        "loses-abilities-described",
        "the objects named lose all their abilities, except the kind stated (layer 6)",
        "613.1f",
        whole=(rf"{_WHAT} loses? all abilities except [^.\"]+\.",),
    ),
    Dummy(
        "controls-enchanted-described",
        "the player named controls the permanent this Aura is attached to (layer 2)",
        "613.1b",
        whole=(r"(?:you|the monarch) controls? enchanted [a-z ]+\.",),
    ),
    Dummy(
        "your-spells-have-keyword",
        "the spells named (the first of each turn where stated) have the stated keyword ability as"
        " they're cast, with everything the keyword does then or on resolution (affinity, convoke,"
        " improvise, cascade, casualty, demonstrate, offspring)",
        "613.1f",
        whole=(
            r"(?:the first )?[^.,\"]*?spells? you cast(?: from [a-z ]+)?(?: each turn)?(?: from [a-z ]+)?"
            r" (?:has|have|gains?) (?!base\b)[a-z][^.,\"]*\.",
            r"the (?:next|first) [^.,\"]*?spell you cast [^.,\"]*? has [^.\"]+\.",
        ),
    ),
    Dummy(
        "keyword-number-counted",
        "the keyword's number is the count stated: worked out as the ability it stands for resolves,"
        " or as the keyword action is done",
        "107.3",
        whole=(
            r"(?:this has )?(?:firebending|mobilize|bushido|soulshift|annihilator|devour|afflict|toxic|discover"
            r"|earthbend|amass [a-z]+|bloodthirst|crew|renown|fabricate|scry|surveil|mill) x"
            r"(?:, where x is [^.\"]+)?\.",
        ),
    ),
    Dummy(
        "casualty-x-starting-loyalty",
        "casualty X, X being the sacrificed creature's power; the copy isn't legendary and enters with"
        " X loyalty counters",
        "702.153a",
        whole=(r"casualty x\. the copy isn't legendary and has starting loyalty x\.",),
    ),
    Dummy(
        "kicker-x-not-zero",
        "kicker with {X} in its cost, where the X announced can't be 0",
        "702.33a",
        whole=(r"kicker (?:\{[^}]+\})+\. x can't be 0\.",),
    ),
    Dummy(
        "offering",
        "you may cast this as though it had flash by sacrificing a permanent of the quality named; the"
        " cost is reduced by that permanent's mana cost",
        "702.48a",
        whole=(r"[a-z]+ offering\.",),
    ),
    Dummy(
        "described-landwalk",
        "landwalk for a kind of land given in words: snow lands, or a type chosen or counted (can't be"
        " blocked while the defending player controls one)",
        "702.14a",
        whole=(
            r"snow [a-z]*walk\.",
            rf"(?:for each [^.,\"]+, )?{_WHAT} (?:has|have|gains?) (?:snow )?landwalk of [^.\"]+\.",
        ),
    ),
    Dummy(
        "landcycling-described",
        "typecycling that finds a land with the card type named (an artifact land)",
        "702.29e",
        whole=(
            r"[a-z]+ landcycling (?:\{[^}]+\})+\.",
            r"[a-z]+cycling (?:\{[^}]+\})+\.",
        ),
    ),
    # -- What can't be done, and to whom (CR 101.2) ---------------------------------
    Dummy(
        "activated-abilities-cant-be-activated",
        "nobody can begin to activate the activated abilities named (all but mana abilities, where"
        " stated)"
        " (related: chosen-name-cant-be-activated (built))",
        "602.5",
        whole=(
            r"activated abilities of [^.\"]+? can't be activated(?: unless they're mana abilities)?\.",
            r"(?:enchanted|equipped) [a-z]+'s activated abilities can't be activated(?: unless they're mana abilities)?\.",
            r"players can't (?:activate [^.\"]+|cycle cards)\.",
        ),
    ),
    Dummy(
        "spells-cant-be-cast",
        "the spells named can't be cast by the players named: a kind of spell, one sharing a name with"
        " the object stated, or more than the stated number each turn",
        "601.3a",
        whole=(
            r"[^.,\"]*?\bspells?\b(?: with [^.\"]+?)? can't be cast\.",
            r"(?:players|each player|your opponents|each opponent|enchanted player|enchanted creature's controller)"
            r" can't cast [^.\"]+\.",
            r"players can cast spells only during their own turns\.",
            r"players can cast spells and activate abilities only during their own turns\.",
        ),
    ),
    Dummy(
        "cast-this-condition",
        "this can't be cast unless (or if) the condition stated holds as it would be cast",
        "601.3",
        whole=(r"you can't cast this (?:unless|if) [^.\"]+\.",),
    ),
    Dummy(
        "cant-after-doing-this-turn",
        "a player who has done the first thing named this turn can't do the second for the rest of it",
        "101.2",
        whole=(
            r"each (?:opponent|player) who (?:cast|attacked)[^.,\"]*? this turn can't (?:attack|cast)[^.,\"]*\.",
            r"you can't play lands if [^.\"]+\.",
            r"each opponent who controls more [a-z]+ than you can't (?:play|cast) [^.\"]+\.",
        ),
    ),
    Dummy(
        "cant-have-done-to-it",
        "the action named can't happen to the objects named: turning face up, transforming, phasing"
        " in, being equipped or enchanted",
        "101.2",
        whole=(
            rf"{_LEAD}(?:it|{_WHAT}) can't (?:phase in|phase out|be turned face up|transform|be equipped|be enchanted"
            r"|be attached to [^.\"]+)\.",
        ),
    ),
    Dummy(
        "attach-only-to-described",
        "this can be attached only to a creature with the quality named: an attempt to attach it to"
        " anything else does nothing, and it falls off one that stops qualifying",
        "701.3b",
        whole=(r"this(?: [a-z]+)? can be attached only to an? [^.\"]+\.",),
    ),
    Dummy(
        "counters-limited",
        "counters of the kind named can't be put on, or removed from, the objects named (or not beyond"
        " the number stated)"
        " (related: counters-cant-be-put)",
        "122.1",
        whole=(
            rf"(?:it|{_WHAT}) can't have (?:more than {_NUMBER} )?[^.,\" ]+(?: strike)? counters (?:put )?on (?:it|them)\.",
            r"[a-z]+ counters can't be removed from [^.\"]+\.",
        ),
    ),
    # -- Combat ----------------------------------------------------------------------
    Dummy(
        "all-able-block-this",
        "every creature named that's able to block this creature (or the one named) must do so",
        "509.1c",
        whole=(
            r"all [^.,\"]*?(?:creatures|walls)[^.,\"]* able to block [^.,\"]+? do so\.",
            r"all [a-z ]+ able to block [^.,\"]+? do so\.",
        ),
    ),
    Dummy(
        "must-be-blocked-described",
        "this creature must be blocked if able, by the number of creatures stated where one is, for the"
        " turn or while the condition holds"
        " (related: must-be-blocked-if-able (built))",
        "509.1c",
        whole=(
            rf"{_LEAD}(?:it|this(?: creature)?) must be blocked(?: by exactly one creature)?(?: this turn| each combat)? if able\.",
            r"this must be blocked [^.\"]*if able(?:, and this must be blocked [^.\"]+)?\.",
        ),
    ),
    Dummy(
        "attack-requirement-described",
        "the creatures or players named must attack the player named, or with at least the stated number"
        " of creatures, each combat if able"
        " (related: attack-requirement)",
        "508.1d",
        whole=(
            r"all creatures attack [^.,\"]+ each combat if able\.",
            r"each opponent must attack with at least one creature each combat if able\.",
            r"enchanted creature attacks each combat if able and can't attack you\.",
        ),
    ),
    Dummy(
        "attack-or-block-restriction-described",
        "the creatures named can't attack the player, or block (or be blocked by) the creatures, named",
        "509.1b",
        whole=(
            rf"{_WHAT} can't attack you or block creatures you control\.",
            rf"{_WHAT} can't block creatures you control\.",
            rf"{_WHAT} can't be blocked by more than one creature(?: each combat)?(?: this turn)?\.",
            r"your opponents can't block with [^.\"]+\.",
            r"this can't attack during extra turns\.",
        ),
    ),
    Dummy(
        "tapped-creatures-can-block",
        "the tapped creatures named may be declared as blockers",
        "509.1a",
        whole=(r"tapped creatures you control can block as though they were untapped\.",),
    ),
    Dummy(
        "group-is-goaded",
        "the creatures named are goaded for as long as this static ability applies: they attack each"
        " combat if able, and a player other than this permanent's controller if able",
        "701.15b",
        whole=(
            rf"{_WHAT} (?:is|are) goaded\.",
            r"(?:the|those) tokens? (?:is|are) goaded for [^.\"]+\.",
        ),
    ),
    # -- As this enters, turns, transforms or is attached -----------------------------
    Dummy(
        "as-enters-do",
        "what follows is done as this permanent enters, before anything can respond or see it without:"
        " a choice (yours or another player's), a note, or a change to other permanents"
        " (related: as-enters-choose)",
        "614.1c",
        whole=(
            r"as this(?: [a-z]+)? enters, (?!choose )[^.\"]+\.",
            r"as an? (?!this)[^.,\"]+? enters, it becomes [^.\"]+\.",
        ),
    ),
    Dummy(
        "as-turned-face-up-do",
        "what follows is done as this permanent is turned face up, as part of turning it",
        "614.1e",
        whole=(
            r"as this(?: [a-z]+)? is turned face up, [^.\"]+\.",
            r"as this(?: [a-z]+)? enters or is turned face up, [^.\"]+\.",
        ),
    ),
    Dummy(
        "as-transforms-do",
        "what follows is done as this permanent transforms into this face, as part of transforming",
        "701.27a",
        whole=(r"as this(?: [a-z]+)? transforms into this(?: [a-z]+)?, [^.\"]+\.",),
    ),
    Dummy(
        "as-becomes-attached-choose",
        "the value named is chosen each time this becomes attached; this card's other abilities mean the"
        ' last one chosen by "the chosen ..."',
        "607.2d",
        whole=(r"as this(?: [a-z]+)? becomes attached to an? [a-z]+, choose [^.\"]+\.",),
    ),
    Dummy(
        "others-enter-with-stated-counters",
        "the permanents named enter with the stated counters: a replacement effect of this permanent on"
        " others' entering"
        " (related: others-enter-with-additional-counters (built), others-enter-with-counters-scaled)",
        "614.1c",
        whole=(
            rf"{_WHAT} enters? with (?:an?|{_NUMBER}) (?:additional )?[^.,\" ]+ counters? on (?:it|them)\.",
        ),
    ),
    # -- Costs and mana --------------------------------------------------------------
    Dummy(
        "spend-only-or-as-described",
        "a limit or freedom in what mana pays for this spell or its abilities: only mana from the source"
        " named, no mana at all, any type, or one colour as though another",
        "601.2h",
        whole=(
            r"spend only mana produced by [^.\"]+ to cast this(?: spell)?\.",
            r"you can't spend mana to cast this(?: spell)?\.",
            r"mana of any type can be spent to [^.\"]+\.",
            r"you may spend [a-z]+ mana as though it were [a-z]+ mana\.",
        ),
    ),
    Dummy(
        "described-cost-changed",
        "the cost named (to foretell, echo, a mana ability of this land, a spell that targets this) is"
        " changed to, by or with the amount stated",
        "601.2f",
        whole=(
            r"the first card you [a-z]+ each turn costs (?:\{[^}]+\})+ to [a-z]+\.",
            r"you may pay (?:\{[^}]+\})+ rather than pay the [a-z]+ cost for [^.\"]+\.",
            r"mana abilities of [^.\"]+ cost an additional \d+ life to activate\.",
            r"spells that target [^.\"]+ cost (?:\{[^}]+\})+ (?:less|more) to cast\.",
            r"for each \{[^}]+\} in a cost, you may pay \d+ life rather than pay that mana\.",
            r"spells [^.\"]*?that target [^.\"]+ cost (?:\{[^}]+\})+ (?:less|more) to cast\.",
        ),
    ),
    # -- The rest --------------------------------------------------------------------
    Dummy(
        "untap-group-during-others-untap-step",
        "the permanents named untap during each other player's untap step"
        " (related: untap-during-others-untap-step (built))",
        "502.3",
        whole=(r"untap (?:all|each) [^.,\"]+ during each other player's untap step\.",),
    ),
    Dummy(
        "own-untap-limit",
        "you can't untap more than the stated number of permanents of the kind named during your untap step",
        "502.3",
        whole=(r"you can't untap more than one [a-z]+ during your untap step\.",),
    ),
    Dummy(
        "may-look-at-hidden-cards",
        "you may look at the face-down permanents or cards named at any time",
        "708.5",
        whole=(
            r"you may look at (?:face-down creatures|cards exiled with)[^.\"]*?(?: any time)?\.",
            r"until end of turn, you may look at face-down creatures [^.\"]+\.",
        ),
    ),
    Dummy(
        "abilities-trigger-additional-time-described",
        "each time an ability of the kind named triggers, it triggers once more"
        " (related: triggers-additional-time (built))",
        "603.2d",
        whole=(r"[a-z]+ abilities of [^.\"]+ trigger an additional time\.",),
    ),
    Dummy(
        "ability-limit-raised",
        "each ability of the kind named may be activated once more than its own limit allows",
        "602.5",
        whole=(r"each [a-z-]+ ability of [^.\"]+ can be activated an additional time\.",),
    ),
    Dummy(
        "damage-dealt-as-though-wither",
        "all damage is dealt as though its source had wither: to creatures, as that many -1/-1 counters",
        "702.80a",
        whole=(r"all damage is dealt as though its source had wither\.",),
    ),
    Dummy(
        "marked-damage-stays",
        "damage marked on this creature stays through the cleanup step",
        "514.2",
        whole=(r"damage isn't removed from this(?: creature)? during cleanup steps\.",),
    ),
    Dummy(
        "discard-any-time",
        "you may discard this card whenever you could cast an instant",
        "701.9a",
        whole=(r"you may discard this(?: card)? any time you could cast an instant\.",),
    ),
    Dummy(
        "attacker-chooses-blocks",
        "the attacking player chooses which creatures block and how",
        "509.1",
        whole=(r"the attacking player chooses how each creature blocks each combat\.",),
    ),
    Dummy(
        "space-sculptor",
        "the three sectors, and the blocks and abilities that use them",
        "702.158a",
        whole=(r"space sculptor\.",),
    ),
)

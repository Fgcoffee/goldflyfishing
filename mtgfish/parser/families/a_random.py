"""Family A: randomness and non-paper mechanics.

Dice (CR 706), coin flips (705), leveler bands (711), divided damage and
prevention (601.2d), secret votes and vote results (701.38), Conspiracy draft
actions (905), stickers and tickets (123, 107.17), day/night (731) and
random choices (608.2d, 601.2c, 701.9b).

Notes for the grammar side:
- "die-result-row": the effect after the "|" in a results-table row is
  usually plain grammar ("20 | create three Treasure tokens"); a row reader
  that keeps the range and reads the rest would be a real reading once the
  engine has die rolls.
- "library-bottom-random-order": the engine already puts cards on the bottom
  of a library; "in a random order" could be a real reading (a shuffle of the
  moved cards) if the grammar carried the order.
- Alchemy "empower Jace X" is not covered: the existing "empower" kind
  (dummies.py) only takes a number; its pattern should take "x" too rather
  than a second kind being added here.
"""

from __future__ import annotations

from ..dummies import COST, Dummy

#: dummies.REPLACEMENT (defined after the families are loaded, so spelled here).
REPLACEMENT = "replacement"

#: How many: "a", "two", "x", "that many"...
_N = r"(?:a|an|one|two|three|four|five|six|seven|eight|nine|ten|x|\d+|that many)"
#: A die: "d20", "six-sided die/dice" (the queue writes "six -sided").
_DIE = r"(?:d\d+s?|[a-z]+ ?-sided (?:die|dice))"
#: A die-result number or range: "20", "1-9", "15+" (the queue writes "1 -9", "15 +").
_RANGE = r"\d+(?: ?[-–—] ?\d+| ?\+)?"
#: Who deals the damage.
_DEALER = r"(?:this|it|he|she|they|[a-z]+)"
#: Among whom divided damage goes.
_AMONG = (r"(?:one or two|one, two, or three|any number of|up to (?:two|three)|x|two|three)"
          r" (?:target|targets)[^.]*")

DUMMIES: tuple[Dummy, ...] = (
    # -- Dice (CR 706) ------------------------------------------------------
    Dummy(
        "roll-die",
        "roll the stated number of dice with the stated number of sides (\"a d20\", \"X six-sided dice\","
        " \"twice\", \"plus an additional die for each ...\"), by the stated player; the results are"
        " kept for the rest of the ability (its results table or \"the result\")",
        "706.1",
        whole=(
            COST + r"(?:as this enters, )?(?:each player rolls|you roll|roll) " + _N + r" " + _DIE
            + r"(?: twice| plus an additional [a-z]+ ?-sided die for each [^.]+)?\.",
        ),
    ),
    Dummy(
        "die-result-row",
        "one row of a die-roll results table: if the roll's result is the stated number or in the"
        " stated range (N1-N2, or N+), do the row's effect (the words after \"|\")",
        "706.3a",
        whole=(
            _RANGE + r" \| [^|]+\.",
            r"(?:• ?)?\d+(?: or \d+)? - [^|]+?\.?",
        ),
    ),
    Dummy(
        "die-result-value",
        "the stated effect, with an amount (or X) equal to the result of the die roll made earlier"
        " in this ability (\"the other result\" is the second die's, \"the total of those results\""
        " their sum), or done once for each odd/even/different result",
        "706.4",
        whole=(
            r"(?!if |when you do)[^.|]*\bequal to (?:the|that|the other|the total of those) results?\b[^.|]*\.",
            r"(?!if |when you do)(?:[^.|]*, )?where x is the result\.",
            r"for each (?:odd|even|different) result, [^.]+\.",
            r"its base (?:power|toughness) becomes the (?:first|second) result\.",
        ),
    ),
    Dummy(
        "ignore-die-roll",
        "of the dice just rolled, ignore the lowest (\"the lower\") roll: it is treated as never having"
        " happened, and the rest of the ability reads only the other results",
        "706.6",
        whole=(r"(?:then )?ignore the (?:lowest|lower) roll\.",),
    ),
    Dummy(
        "choose-die-result",
        "of the two dice just rolled, the player chooses one result for the next instruction; the"
        " other is \"the other result\" for the instruction after it",
        "706.4",
        whole=(r"(?:then )?choose one result\.",),
    ),
    Dummy(
        "die-roll-replacement",
        "a replacement on die rolls: if its controller would roll one or more dice (of the stated"
        " kind, or planar dice), they instead roll that many plus one (and ignore the lowest, as the"
        " card says)",
        "614.1a",
        whole=(
            r"if you would roll one or more (?:[a-z]+ ?-sided |planar )?dice, instead roll that many"
            r" (?:[a-z]+ ?-sided |planar )?dice plus one(?: and ignore the lowest roll)?\.",
        ),
    ),
    # -- Coin flips (CR 705) --------------------------------------------------
    Dummy(
        "flip-coin",
        "the stated player(s) flip the stated number of coins (\"a coin\", \"five coins\", \"that many"
        " coins\", \"at end of combat\": then), or keep flipping until a flip is lost (or a stated number of times); each flip"
        " is won or lost (a call) and comes up heads or tails, for the rest of the ability to read",
        "705.1",
        whole=(
            COST + r"(?:as this enters, )?(?:each player flips|flip) " + _N
            + r" coins?(?: at end of combat)?\.",
            COST + r"flip a coin until you lose a flip\.",
            COST + r"flip a coin that many times or until you lose a flip, whichever comes first\.",
        ),
    ),
    Dummy(
        "coin-flip-result",
        "the stated effect, done once per flip won or lost, per coin that came up heads or tails, or"
        " to each player or object whose coin came up as stated, from the coin flips made earlier in"
        " this ability (\"repeat this process until ...\" flips again)",
        "705.2",
        whole=(
            r"for each flip you (?:win|lose|won|lost), [^.]+\.",
            r"[^.|]* for each flip you (?:win|lose|won|lost)\.",
            r"[^.|]* for each coin that comes up (?:heads|tails)\.",
            r"[^.|]*\b(?:each|any) (?:player|creature|permanent) whose coin comes up (?:heads|tails)[^.]*\.",
            r"(?:[^.|]*, )?where x is the number of coins that came up (?:heads|tails)\.",
            r"repeat this process until [^.]*coins come up (?:heads|tails)[^.]*\.",
        ),
    ),
    Dummy(
        "coin-flip-replacement",
        "a replacement on coin flips: if its controller would flip a coin, they instead flip the"
        " stated number of coins and ignore all but one of them, as the card says",
        "614.1a",
        whole=(r"if you would flip a coin, instead flip [a-z]+ coins(?: and ignore [^.]+)?\.",),
    ),
    # -- Level up (CR 711) ----------------------------------------------------
    Dummy(
        "level-band",
        "a leveler band: while this creature has at least N1 and at most N2 level counters (\"level"
        " N1-N2\") or N3 or more (\"level N3+\"), it has the band's base power/toughness and abilities",
        "711.2",
        whole=(r"level \d+ ?[-–—] ?\d+\.", r"level \d+ ?\+\."),
    ),
    # -- Divided damage and prevention (CR 601.2d) ------------------------------
    Dummy(
        "divided-damage",
        "deal the stated amount of damage divided as its controller chooses among the stated number"
        " of targets (announced as the spell is cast or the ability put on the stack, at least 1 to"
        " each target), with X as the card defines it",
        "601.2d",
        whole=(
            _DEALER + r" deals (?:x|\d+|x plus \d+|twice x) damage divided as you choose among " + _AMONG + r"\.",
            _DEALER + r" deals damage equal to [^.]+ divided as you choose among " + _AMONG + r"\.",
        ),
    ),
    Dummy(
        "divided-prevention",
        "a prevention shield: prevent the next N damage that would be dealt this turn to any number"
        " of targets, the N divided among them as its controller chooses when casting",
        "601.2d",
        whole=(
            r"prevent the next (?:x|\d+) damage that would be dealt this turn to any number of targets,"
            r" divided as you choose(?:, where x is [^.]+)?\.",
        ),
    ),
    # -- Voting (CR 701.38) ---------------------------------------------------
    Dummy(
        "secret-vote",
        "a secret vote: each player chooses one of the stated options in secret (players, creatures"
        " or words), then the votes are revealed at once; the outcome follows the votes as the card"
        " says",
        "701.38a",
        whole=(
            r"each player secretly votes for [^.]+\.",
            r"(?:then )?those votes are revealed\.",
        ),
    ),
    Dummy(
        "vote-result",
        "the stated effect done for each vote of the stated kind (or each vote a player or object"
        " received), or to the players who voted as stated, after a vote made earlier in this ability",
        "701.38a",
        whole=(
            r"for each (?:[a-z]+ )?vote (?:you|an opponent|a player) received, [^.]+\.",
            r"for each [a-z]+ vote, [^.]+\.",
            r"for each [a-z]+ with one or more votes, [^.]+\.",
            r"[^.|]* for each [a-z]+ vote\.",
            r"[^.|]* equal to the number of [a-z]+ votes\.",
            r"each (?:player|opponent) who voted for [^.]+\.",
        ),
    ),
    Dummy(
        "extra-vote",
        "while voting, this ability's controller votes one additional time (both votes are cast at"
        " the time they would vote)",
        "701.38d",
        whole=(
            r"(?:while voting, )?you (?:get|may get) an additional vote\.",
            r"(?:while voting, )?(?:you may )?vote an additional time\.",
        ),
    ),
    # -- Conspiracy draft (CR 905) ---------------------------------------------
    Dummy(
        "draft-action",
        "a Conspiracy draft instruction, carried out while drafting (not during the game): nothing"
        " to do during play",
        "905.2",
        whole=(
            r"[^.|]*\b(?:during|immediately after) the draft\.",
            r"[^.|]*\bbooster packs?\b[^.]*\.",
            r"[^.|]*\bdraft (?:each|three|cards?|this)\b[^.]*\.",
            r"[^.|]*\byou can't draft [^.]+\.",
            r"[^.|]*\bmust draft cards at random\.",
            r"look at the next card drafted by [^.]+\.",
        ),
    ),
    Dummy(
        "drafted-choice",
        "an in-game effect that reads what was noted while drafting cards named this (the chosen"
        " colours): the engine needs those choices recorded at deck setup",
        "905.2b",
        whole=(
            r"[^.|]* chosen as you drafted cards named this\.",
            r"[^.|]* of the colors chosen as you drafted cards named this\.",
        ),
    ),
    Dummy(
        "drafted-card-outside-deck",
        "exile (as a cost or effect) the stated card(s) the player drafted that aren't in their deck"
        " (their sideboard in a Conspiracy game)",
        "905.1d",
        whole=(r"exile (?:an?|one|two|three or more) [^.]* cards? you drafted that (?:isn't|aren't) in your deck\.",),
    ),
    # -- Stickers and tickets (CR 123, 107.17) ----------------------------------
    Dummy(
        "put-sticker",
        "put one (or the stated number) of the player's stickers of the stated kind (name, art,"
        " ability, power and toughness, or any) on the stated object they own, paying any ticket cost"
        " unless told not to",
        "123.3",
        whole=(
            r"put (?:a|an|up to (?:two|three)) (?:(?:name|art|ability|power and toughness) )?stickers?"
            r"(?: with ticket cost [^.]+?)? on [^.]+\.",
            r"distribute up to [a-z]+ (?:name |art |ability )?stickers among [^.]+\.",
        ),
    ),
    Dummy(
        "name-sticker-letters",
        "an amount counted from name stickers: the number of unique vowels on that sticker, or of"
        " the stated letter (\"u's\") in the name stickers on this, or the name stickers on this with"
        " the stated number of letters",
        "123.6d",
        whole=(
            r"[^.|]*\bunique vowels? on that sticker\.",
            r"[^.|]*\bnumber of [a-z]'s in name stickers on this[^.]*\.",
            r"[^.|]* for each name sticker on this [a-z]+ with [a-z]+ or (?:more|fewer) letters\.",
        ),
    ),
    Dummy(
        "sticker-filter",
        "the stated effect on a target that has a sticker of the stated kind on it (a stickered"
        " object)",
        "123.4",
        whole=(r"another target creature with an? (?:name|art|ability) sticker on it (?:gains|gets) [^.]+\.",),
    ),
    Dummy(
        "get-tickets",
        "its controller gets the stated number of ticket counters ({TK} each)",
        "107.17",
        whole=(COST + r"you get (?:\{tk\})+\.",),
    ),
    # -- Day and night (CR 731) -----------------------------------------------
    Dummy(
        "becomes-day-or-night",
        "the game gets the day (or night) designation, losing the other (\"as this enters\": as it"
        " enters the battlefield)",
        "731.1",
        whole=(r"(?:if it's neither day nor night, )?it becomes (?:day|night)(?: as this enters)?\.",),
    ),
    # -- Random choices -------------------------------------------------------
    Dummy(
        "random-choice",
        "as the effect is applied, the game picks the stated card, object or player uniformly at"
        " random from those that qualify (no player chooses), then the effect applies to it",
        "608.2d",
        whole=(
            r"choose an? (?:opponent|creature|player)(?: [^.]+?)? at random(?: [^.]+)?\.",
            r"choose (?:[a-z]+ or [a-z]+) at random\.",
            r"(?:return|exile|put) (?:an?|one|two|three) [^.]*?cards? at random from [^.]+\.",
            r"(?:return|exile) an? [^.]*?card from [^.]+ at random\.",
            r"(?:that|each|target) player (?:reveals|exiles) an? card at random from their hand\.",
            r"(?:destroy|exile) one of (?:them|those [a-z]+) (?:chosen )?at random\.",
            r"[^.|]* to (?:a|an|any|another one of) [^.]* chosen at random\.",
            r"attach this (?:aura|equipment) to another one of your opponents chosen at random\.",
            r"return two of them at random [^.\"]+\.",
        ),
    ),
    Dummy(
        "random-target",
        "a target chosen at random among the legal targets as the spell or ability is put on the"
        " stack, instead of by its controller",
        "601.2c",
        whole=(r"[^.|]*\btarget (?:opponent|creature|player)[^.]* chosen at random[^.]*\.",),
    ),
    Dummy(
        "random-discard",
        "the stated player discards the stated number of cards chosen at random from their hand",
        "701.9b",
        whole=(r"(?:target player|that player|each opponent|each player|you) discards? (?:a card|[a-z]+ cards) at random\.",),
    ),
    Dummy(
        "library-bottom-random-order",
        "put the stated cards on the bottom of their owner's library in a random order (not an order"
        " the player chooses)",
        "401.4",
        whole=(r"[^.,|]*\bputs? [^.,]* on the bottom(?: of (?:your|their|its owner's) library)? in a random order\.",),
    ),
)

FLAGS: dict[str, frozenset[str]] = {
    "die-roll-replacement": frozenset({REPLACEMENT}),
    "coin-flip-replacement": frozenset({REPLACEMENT}),
    "divided-prevention": frozenset({REPLACEMENT}),
}

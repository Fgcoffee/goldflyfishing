# Authored-reading drafts

How these were made: the repo's own `mtgfish.tools.authored write` logic (paraphrase -> parser -> encoded IR), with `store.DIRECTORY` redirected to this folder so no repository file was touched. The format matches `mtgfish/ir/authored/<oracle_id>.json`. Validation: `mtgfish.tools.authored.problems()` run against this folder, which checks the card hash, decoding and that there are no unread nodes. Result: 0 problems.

## Drafts (play-rank order)

### #125 Victimize — `240e85d3-e495-4877-8609-4b4056c402f7.json`
- Oracle: "Choose two target creature cards in your graveyard. Sacrifice a creature. If you do, return the chosen cards to the battlefield tapped."
- Authored: 0.0, the whole spell, read as: "Sacrifice a creature. If you do, return two target creature cards from your graveyard to the battlefield tapped."
- IR: sacrifice (kind 31, 1 creature), then if-you-do (219) -> return (33) of targeted creature cards you own in your graveyard, count 2, to the battlefield, tapped.
- Dummies: none.
- Confidence: medium-high. The targets are chosen on cast, as in the Oracle text. The one thing to check: the engine must pick targets inside an `if you do` child when the spell is cast, the same way it does for other "Sacrifice X. If you do, return target..." cards. `explain` words it "when you do", which is just how it phrases kind 219.

## Tried and left out (why)
- #369 Pact of Negation: the unread line "At the beginning of your next upkeep, pay {N}. If you don't, you lose the game." is shared by Summoner's Pact and the other Pacts. That makes it grammar work, not an authored reading.
- #885 Tragic Slip: three paraphrases ("... instead", an "additional -12/-12" form, "Otherwise") did not read. The morbid condition plus the "instead" P/T override has no wording the parser already reads.
- #878 Rite of Replication and #849 Tear Asunder: the parser does not read "kicked -> five copies" or a target that changes when kicked, in any wording I tried.
- #642 Rite of Flame, #465 Chandra's Ignition, #658 Sea Gate Restoration: every paraphrase was "not fully consumed". No equivalent read wording exists.
- #269 Force of Negation: the "countered this way, exile it instead" line is Dissipate's wording, so it is shared (grammar). "Exile target noncreature spell" would be wrong for spells that can't be countered.
- Not attempted for lack of time, though the wording is one-of-a-kind: Myriad Landscape (#26, "share a land type"), Arcane Denial (#47), Urza's Saga (#111), Mana Drain (#115), Windfall (#157), Idol of Oblivion (#185), Animate Dead (#217), Sylvan Library (#256). For each, dropping the hard clause gives a wrong reading, so it needs hand-built IR or a DUMMY with a `rule`, not a paraphrase.

# Combined bricks: prototype

This tries reading card text as **bricks** joined by a few attachment rules, instead of whole-sentence patterns. It is standalone: nothing in `mtgfish/` imports it, and it changes no reading.

Each brick has a role. The roles are:

- who (the actor);
- may (optional, with who chooses);
- action ("draw" and "draws" are one brick; who does it is a slot);
- object;
- condition;
- duration;
- exception;
- amount;
- unless;
- for-each;
- sequence.

Words no brick matches are kept and marked unread. A reading never hides a gap.

```
python prototypes/bricks/run.py                                # a varied sample of cards
python prototypes/bricks/run.py --cards "Rhystic Study" ...    # chosen cards
python prototypes/bricks/run.py --census FILE                  # every card in a census, against the current parser
```

`--census` takes a census file written by `python -m mtgfish.tools.census --out FILE`.

## Results on 9 Dec 2026

The prototype has about 45 action and modifier bricks, plus the who and object grammar: about 400 lines.

- **The sample:** 41 of the 43 abilities on 34 varied cards are read. Anointed Procession's replacement and Sylvan Library are not.
- **Every card:** the prototype alone reads 26,182 of 63,627 abilities (41%).
- **Against the current parser:**
  - of the abilities the current parser can't read, the prototype reads 540 and has a placeholder for 73;
  - a random sample of 15 of those 540 were all right by eye.

## The mesh: the old parser and the bricks together

`mesh.py` puts the brick layer inside the old parser instead of beside it.

### How it works

The old parser reads an ability in two halves:

1. `compile.py` works out the kind of ability and reads its trigger, cost or static condition.
2. `parse_effects` reads the instructions.

After that, passes over the whole ability settle "that player", "its controller" and "it", and refuse what doesn't fit together.

The mesh replaces only `parse_effects`, and only where it fails:

- **Old first.** The old reading stands wherever there is one.
- **Glue where it can't.** The brick layer finds the glue in each sentence:
  - "X may";
  - "unless X pays";
  - "if you do" and "if you don't";
  - "if <condition>,";
  - "on your turn,";
  - "then";
  - "until end of turn".
- **Old reads the pieces.**
  - The old parser reads the stretches of words between the glue, taking the longest run it can.
  - Its player reader reads each "X".
  - Its condition reader reads each condition.
  - Its "where X is" and "spend this mana only" passes run over the joined result.
- **Old checks the result.** Every pass after `parse_effects` runs on the mesh's reading as on the old one.

```
python prototypes/bricks/mesh.py --top 5000          # most played 5,000 (about 30 s per 1,000 cards)
python prototypes/bricks/mesh.py --top 100000 --dump new.md --holes reports/one_stretch_short.tsv
```

There are three modes:

- **`split`** makes the glue do the joining even where the old parser reads the sentence whole. This checks the glue against the old parser.
- **`mesh`** is the combined parser.
- **`deep`** also falls back to the glue inside the old parser's own nested reads ("if <condition>, <effects>").

### Results on the whole pool (9 Dec 2026)

- **The glue agrees with the old parser.** Where the glue did the joining, it matches the old parser exactly on 2,238 of 2,239 abilities. That covers:
  - "may": 1,645;
  - "if you do" and "if you don't": 555;
  - "if <condition>": 293;
  - "on your turn": 203;
  - "unless": 136.
- **It reads little that the old parser doesn't.**
  - 65 abilities are newly read, on 50 cards: 18,693 → 18,743 fully read and 18,209 → 18,259 working.
  - 50 of the 65 are one phrase: "exile … until this enchantment leaves the battlefield" (Banishing Light, Cast Out, Leyline Binding). The old parser reads "until this leaves" but not "until this enchantment leaves". The brick normaliser happens to smooth that over; one rule in the old parser would do the same.
  - `deep` reads no more than `mesh`.
- **The old parser's misses are missing phrases, not glue.**
  - Of the abilities it can't read, the mesh reads all but one stretch on 8,219, all but two on 1,553, and all but three or more on 407.
  - `reports/one_stretch_short.tsv` ranks the 3,785 missing phrases by how many abilities each one blocks. Grouped by their first five words, the top 25 block 930 abilities, the top 100 block 2,047 and the top 300 block 3,421.
  - The top of the list:
    - "this can't be blocked by creatures with power 2 or less" (116);
    - "spend this mana only to …" (57);
    - "you may choose not to untap this" (46);
    - "this costs {2} less to cast as long as …" (44).

### If every hole were a placeholder

`python prototypes/bricks/mesh.py --top 100000 --project` counts cards, not abilities. It treats each stretch the mesh can't read as a named placeholder: read, but not built by the engine. It counts only abilities whose kind, trigger, cost and conditions the old parser already reads. Of 32,220 cards with text:

| | fully read | working | read but not on the engine |
|---|---|---|---|
| old parser | 18,338 | 18,209 | 129 |
| mesh | 18,390 | 18,261 | 129 |
| mesh, one-stretch holes as placeholders | 24,882 (77%) | 18,261 | 6,621 |
| mesh, every hole as a placeholder | 26,866 (83%) | 18,261 | 8,605 |

This is an upper bound:

- The hole readings have not been through the passes after `parse_effects`.
- Some holes are cut in the wrong place ("attacking", "that died"). Those need a better cut, not a placeholder of their own.

### What stops the other 5,354 cards

These 17% stay unread even with every hole a placeholder, because the problem is outside the instructions the mesh reads. The table counts cards by blocker. "Alone" means it is the only thing between the card and fully read; 324 cards have more than one blocker.

| blocker | cards (alone) | e.g. |
|---|---|---|
| the trigger: unreadable (968) or read short (719, "approximate-trigger"), or refused (52) | 1,739 | Kutzil, Orcish Bowmasters, Field of the Dead |
| an "if …," condition the condition reader can't read | 1,436 | Animate Dead ("if it's on the battlefield"), Mangara, Arena of Glory |
| glue the mesh lacks: "for each" 224, a leading "until end of turn," 183, "for as long as" 79, a trailing "if you control" 41, "at the beginning of the next end step" 38, "except" 23, "until … leaves" 11, "unless" 13 | 616 | Sylvan Library, High Tide, Kellogg, Stubborn Denial |
| an amount: "where X is …" 319, "equal to …" 178 | 497 | Spymaster's Vault, Chandra's Ignition |
| a cost (178) or an activation restriction (108) | 286 | Tekuthal, Sunforger, Idol of Oblivion |
| refused whole by the later passes: "it", "that player" or "its controller" with nothing to name, a pile with no pile, a characteristic of an object it can't name | 240 | Liesa, Etali, Skyclave Apparition, Mana Drain |
| keyword arguments, modal headers, Saga chapters, Case solve conditions | 78 | Flame of Anor, Case of the Ransacked Lab |
| mode lines, readings that never reach the glue ("choose one that hasn't been chosen"), other | 138 | Restoration Magic, Monument to Endurance |

Also, 187 cards have a line that made no ability at all (an unreadable mode). That line is never the only blocker.

Most of this is the same problem as the holes: vocabulary, here in the trigger, condition, amount and cost readers rather than in the instructions. The same treatment would work. A named placeholder for an unread trigger, condition, amount or cost covers 3,958 more cards (about 96%), and the missing glue another 616 (about 98%). Each placeholder only gets the card read; it does not put the card on the engine. An unread trigger is the weakest of these, because the engine can't know when to fire it. The ~240 whole refusals are deliberate. Each needs the referent pass taught the case, not a placeholder.

Reading every placeholder for real is the long route to 100%. The one-stretch phrases have a long tail: 3,785 distinct phrases, of which 2,671 appear once. The top 100 cover a quarter of the 8,219 one-stretch abilities, the top 500 half and the top 1,000 two thirds.

### Full mode: the placeholders in the output (9 Dec, night)

`python prototypes/bricks/mesh.py --top 100000 --full` reads the cards, rather than projecting. Each unread stretch is a named placeholder in the reading itself, and the placeholders go through every pass after the instructions, as the old parser's readings do.

- **Per ability.** The old parser reads the card first, and each ability it fully reads is kept as it is. The old parser's named dummies (Seedborn Muse, the Leylines) only match when its grammar fails, so a placeholder reading must not get there first.
- **Placeholders.** These are DUMMY effects named `phrase-<part>`, with the words kept:
  - `phrase-effect`: a stretch of instructions.
  - `phrase-amount`: a "where X is" the old parser can't read.
  - `phrase-unless`: an unreadable "unless" cost.
  - `phrase-glue-<name>`: glue the mesh can't join yet. The glue and the rest of its sentence are one placeholder, so nothing it governs is read as if it stood alone.
  - An unreadable "if …," or "on your turn," is an unread condition carrying its words.
  - The trigger, cost and activation-restriction placeholders are the old parser's own: the unread-trigger outline, approximate triggers, and unread costs.
- **New glue read properly.** "At the beginning of the next end step", leading or trailing, becomes a delayed trigger, using the old parser's own trigger. A "when you do" or "if you do" after it nests inside it. In split mode it matches the old parser on all 165 abilities that have it.
- **The status.** An ability is "read with named placeholders" (`placeheld`) when every unread part is a placeholder, nothing is refused whole, and at least one instruction is really read. An ability whose instructions are all placeholders is the old parser's outline under another name, so it is counted separately.

| | whole pool (32,220) | top 5,000 | top 1,000 |
|---|---|---|---|
| old parser, fully read | 24,542 (76.2%) | 3,867 (77.6%) | 906 (91.6%) |
| mesh, fully read, no placeholders | 27,341 (84.9%) | 4,293 (86.1%) | 937 (94.7%) |
| mesh, working | 21,736 (67.5%) | 3,461 (69.4%) | 878 (88.8%) |
| **mesh, read with named placeholders** | **32,141 (99.8%)** | **4,973 (99.8%)** | **988 (99.9%)** |
| mesh, the same, counting abilities whose instructions are all placeholders | 32,206 (100.0%) | 4,981 (99.9%) | 988 (99.9%) |

(Cards are ranked by play rate. These are the runs of 25 Dec, at about 03:45 UTC, on the parser of commit 6798de4. The strict row says that every ability is read or named, not that the card plays: 10,405 of those cards have at least one ability the engine leaves switched off, because its kind isn't built. "Working" is the row for what plays. Many of the named kinds are broad ("stated-restriction", "approximate-trigger", "stated-conditional-static", "move-described-target"): they say what sort of thing the text does, not what it does exactly.)

(At the start of the 22 Dec window the table read 20,899 / 23,259 / 20,145 / 30,012 (93.1%) / 31,830 for the whole pool, and 4,645 (93.2%) and 973 (98.4%) strict for the top 5,000 and top 1,000.)

(Earlier runs. On 19 Dec, at about 03:30 UTC on commit f875cd7, the table read 20,332 / 22,340 / 20,065 / 29,379 (91.2%) / 31,806 for the whole pool, and 4,552 (91.3%) and 965 (97.6%) strict for the top 5,000 and top 1,000. On 18 Dec, at about 22:00 UTC on commit 3faecb2, the table read 20,212 / 22,181 / 19,927 / 29,211 (90.7%) / 31,804 for the whole pool, and 4,507 (90.4%) and 962 (97.3%) strict for the top 5,000 and top 1,000. At the start of that window (74a6ca9) the whole pool stood at 19,848 fully read, 21,407 mesh fully read, 19,828 working, 28,477 (88.4%) strict and 31,800 counting outlines. On 12 Dec the table read 19,841 / 21,399 / 19,820 / 28,470 (88.4%) / 31,799 for the whole pool, and 4,380 (87.9%) and 954 (96.5%) strict for the top 5,000 and top 1,000. Those were the last runs of 12 Dec, at about 23:05 UTC, on commit c2b1de0: this window's mesh wordings and the parser session's cf330b4 family kinds. The 11 Dec runs gave 26,666 (82.8%) strict and 19,610 (60.9%) fully read. The parser's fd7fcf6 (F85, F88–F90 fixes) and the rules session's later builds landed after this run. They change how cards are read and played rather than how many are read (census +7 fully read).)

**19 Dec (window 01:40–04:00 UTC).** Strict reads went from 29,211 (90.7%) to 29,379 (91.2%), +168. Fully read (old parser) rose by 120, mesh fully read by 159 and working by 138. Every change was measured before and after on the cards it touches; only one card was lost and not won back (Storrev, Devkarin Lich, whose "that wasn't put there this combat" now reaches the mesh as an unread hole).

- **Mesh wordings** (`mesh.py`):
  - Spree mode costs (CR 702.172a), +15. The "+ {cost} —" before each mode is a named `spree mode cost` placeholder, and the mode is read after it.
  - Pawprint modes (CR 700.2i), +5.
  - "Draw a card for each …", +8. It's read as "draw X cards" with the count as the amount.
- **Family M, 11 more kinds** (`m_tail.py`), +101:
  - reveal-until (CR 701.20a).
  - any-number-of-target-players (601.2c), return-self-attached (303.4f), exiled-name-cant-be-cast (601.3), counter-spell-that-targets (701.6a), lace-colour (105.3), change-target-of-spell (115.7).
  - Backgrounds' "commander creatures you own have" (903.3) and "planeswalkers have a loyalty ability" (606.3).
  - same-is-true-off-battlefield (611.3) and pay-any-number-of-times (118.1).
- **Token keywords** (`nouns.py`, `clauses.py`): 28 cards partial → read.
  - Comma lists ("with flying, vigilance, and lifelink") are read.
  - Argument keywords (crew 1, toxic 1, ward {2}, protection from red) keep their argument.
  - A list joined by "or" is left unread, since a keyword test means every one of them.
- **The parser session** read trigger tails whole (67a7632, 50 partial → read). It read mode upgrades on any single condition, "you descended this turn" and "exactly N life" (9e9ec3a, 12 partial → read).
- **The rules session** built:
  - the Blightsteel shuffle, the legend rule off, Torpor Orb, Meddling Mage and Pithing Needle;
  - Blood Moon, levelers, players-can't-search-libraries and High Tide's delayed mana triggers;
  - exiled-name-cant-be-cast.
- **Audit:** F99–F102 were found and closed by the rules session. F103 (Blood Moon left a nonbasic land its old types) was fixed by the auditor. See `audit/AUDIT_LOG.md`.

**18 Dec (window 20:27–22:27 UTC).** Strict reads went from 28,477 (88.4%) at the window's start (74a6ca9) to 29,211 (90.7%), +734. Fully read rose by 364 and working by 99. Working rises less because a family kind is read, but its card stays inactive until the rules side builds the kind. The rules session's F95 fix also stopped counting partly built kinds as working outside the wordings the engine reads. The mesh's new wordings account for about 140 of them, and the named kinds for the rest. Each change was measured before and after on the cards it touches.

- **Family M, 76 named kinds** (`mtgfish/parser/families/m_tail.py`, tested in `tests/parser/test_families_m.py`). These are the unread tail rows of `reports/whole_body.tsv` that start "this", "each", "if", "as", "where", "until" and "you"; the parser session's families take the rest. Each kind is exactly one mechanic and cites its rule. Groups:
  - Mana: spend as any type, doesn't empty, different colours, any combination.
  - Casting and timing: from the graveyard, from exile until end of turn, sorcery timing, spell counts, not in the first three turns.
  - Replacements: draws, damage, life gain, enters, "instead" variants, regeneration, shuffle instead of the graveyard.
  - Statics on players and the game: maximum hand size, can't lose, extra land plays, emblems, skip a step, extra beginning phase.
  - Leveler P/T boxes (CR 711.2a), flip cards (710.2) and prepared (722.3a).
  - Chosen names: Pithing Needle and Meddling Mage (601.3, 602.5).
  - Torpor Orb (603.6a), the legend rule (704.5j), Blood Moon (305.7), Leonin Arbiter (701.23a), "end the turn" (724.1) and Sleight of Mind (612.2).

  A kind is read but stays inactive until the rules session builds it. Four of them overlap a built kind, and their needs lines say so.
- **The mesh.**
  - A whole sentence the mesh can't read, but which a registered kind names, becomes that kind rather than a phrase placeholder. This is checked before the refers-back and condition paths (Blightsteel Colossus).
  - "…, where X is …": when the old parser reads the instruction with X, it is read, and `finish` binds X (CR 107.3c) or keeps it as an amount placeholder.
  - "Equal to …" and "for each …" amounts the old parser can't count: the instruction is read with X and the amount becomes a placeholder. This covers gain or lose life, damage, draw, mill and ±N/±N.
  - These fallbacks skip two things. One is an amount that names a target, which has to be chosen. The other is an instruction that names something an earlier sentence chose ("that player", "their library"): read alone it has nothing to name, and as a placeholder for the whole sentence the mesh's reading of the ability still binds it.
  - "Each player returns all … cards from their graveyard to the battlefield / to their hand" is said as the old parser's "return all … from all graveyards … under their owners' control / to their owners' hands" (Twilight's Call, Empty the Catacombs, Roar of Reclamation).
- **Lost: 11 cards that were strict at the start no longer are.**
  - Ten have triggers the parser session now reads for real in 0f23fc2: "attacks and isn't blocked", "attacks alone", "attacks while saddled" (Coral Fighters, Giant Beaver, Senu). Their trigger used to be an approximate-trigger placeholder. Now it is read, which leaves instructions that are all placeholders, so they count as outlines. The reading is better, not worse.
  - One is Primordial Ooze: its "where X" reading is now refused by a later pass.
- **The other sessions in this window.**
  - Rules built extra-tokens-instead (applied in rounds, CR 616.1f), enters-with-counters, others-enter-with-additional-counters and spell-cost-increase (per extra target, and opponents' spells that target it). It also closed audit F95–F97.
  - The parser read the commonest approximate-trigger tails, made F94's switch and double P/T real, and read the two-target exchange of control.
  - F98 ("attacks alone" is checked again on resolution) is open.

On 12 Dec, strict reads had risen by 1,804 cards since 11 Dec. This window's mesh wordings (below) account for about 160 of them. Nearly all the rest come from the parser session's family kinds, which name a mechanic the engine hasn't built yet. That is also why fully read rose by 1,789 but working by only 504: a family kind is read, but its card stays inactive until the rules side builds the kind.

**12 Dec (window 13:19 UTC to midnight).** New wordings the mesh reads for real. Each was measured before and after on the cards that have the wording, with no card lost (strict / fully read):

| wording | strict | fully read |
|---|---|---|
| "double X's power [and toughness]", "switch X's power and toughness" (CR 701.10b, 613.4d) | +33 | +32 |
| "loses all abilities", alone or with a second half such as "and has base power and toughness 1/1" (layer 6) | +26 | +15 |
| amounts in a shape the old parser knows: "the number of opponents you have", "for each color of mana spent to cast this" | +21 | +21 |
| "deals N damage to each A and each B" (players and objects in one DAMAGE) | +19 | +21 |
| "for each Aura (and Equipment) attached to it" | +18 | +16 |
| "attacks this turn / this combat if able" (the requirement for that turn or combat only) | +12 | +16 |
| the card's own pronouns (he, she, his, her) | +12 | +9 |
| "creatures you control that are Wolves or Werewolves" | +10 | +8 |
| "can't be blocked except by X", read as its complement | +9 | +9 |
| "target creature deals damage to itself equal to its power" (the old parser's bite, aimed back at the creature) | +8 | +7 |
| "half X, rounded up / down" | +6 | +4 |
| shuffling a graveyard into a library | +4 | +14 |
| keyword counters, tapped copies, "discard all the cards in your hand", "target spell or permanent" | about +10 | about +11 |
| correctness: "…, then draws a card" after another player's action is no longer read as "you draw" | −34 | +2 |

Doubling or switching "its" power needs care. The normalizer turns the card's own name into "its" ("double Tifa Lockhart's power"), and in the engine a triggered ability's "it" is the trigger's object, which for landfall is the land. So "its" is the card itself unless an attack trigger has just named the creature ("whenever a Mutant you control attacks, double its power").

The strict share went 79.9% (9 Dec) → 81.7% (interim, 18:54, mostly the condition glue) → 82.8% (11 Dec) → 88.4% (12 Dec) → 90.7% (18 Dec) → 91.2% (19 Dec) → 93.1% (22 Dec) → 99.8% (25 Dec). Fully read (old parser) went 59.4% → 60.9% → 76.2% (25 Dec), and working 59.0% → 60.0% → 67.5% (25 Dec).

Earlier, on 9 Dec, the strict share went 78.2% → 78.4% (absorb retry) → 78.6% (rephrasings) → 79.1% (the parser's named kinds) → 79.9% (the evening's wordings).

**The absorb retry.** About 300 abilities are refused after the instructions because a placeholder holds what a later phrase points back to: in Praetor's Grasp, the unread search holds the opponent that "that player" names. Such an ability is read once more. After the first placeholder, any stretch that points back ("that player", "its controller", "this way", "it") becomes a placeholder too, and what is read before the hole stays read. This frees 90 cards, among them Chain of Vapor.

**Brick blame (9 Dec, afternoon).** For each whole-body phrase, `analysis/brick_blame.py` finds the shortest stretch (1–4 words) whose removal lets the old parser read the rest. That stretch is the brick nobody has taught it. `reports/brick_blame.txt` ranks them: "attacking or blocking" (124 abilities), "prepared" (67), "each get" (54), keyword X and level up (50 each), "at end of combat" (35), "until the end of your next turn" (33), "attacks this turn if able" (32), "twice" (22). No hidden big brick turned up. The list is a ranked worklist of small ones. About 6,900 abilities have no 1–4 word blame: each needs a new clause, not a word.

**Rephrasings.** When a stretch won't read as written, the mesh tries a wording the old parser knows. "Target creatures each get" becomes "get". "Draw two additional cards" becomes "draw two cards". "X twice" becomes X, X. "Until the end of your next turn" becomes "until your next turn", with the duration moved to the end of that turn. The parser session turned "prepared", "can be your commander", "can't be blocked by more than one creature", "must be blocked if able" and three more into named kinds ("read, waiting on rules"), and taught the old parser "take an extra turn after this one".

**Families (9 Dec, evening).** `analysis/holes.py` dumps every phrase placeholder in the pool (4 processes, about 3 minutes). `analysis/families.py` groups the ones that still block a card by their first three words, with numbers, mana and the subject normalised. `reports/families.txt` is the result. No single brick covers hundreds of cards. The largest families are:

| family | cards blocked | what it needs |
|---|---|---|
| leading "as long as …" | 195 | conditions the old parser can't read, a long tail ("this is untapped", "this is in your graveyard", "N or more cards in your graveyard", an enduring story, …) |
| "deals N …" variants | 187 | damage shapes: divided, "N times X", "to each of up to X targets" |
| "enters with … counters" | 140 | kicked, "for each", "a number of": the parser's list |
| "may cast …" permissions | 126 | casting from exile ("from among", "without paying", "any number of") |
| "as this enters" | 99 | not glue yet, and no IR for "as this enters, choose …" |
| "becomes a …" (animation, copies) | 86, or 220 counting every "becomes … creature" hole | **a brick nobody had noticed**: the old parser has no reading for "this land becomes a 3/3 … creature until end of turn", and the IR has no effect for it. Mutavault, Celestial Colonnade, Raging Ravine and the other creature-lands are unread placeholders today. It needs an effect kind (type, colour and P/T setting, with a duration) and an engine executor. |
| replacements ("if you would", "if a source would", "if a creature would") | about 110 | replacement effects |
| "the next time … this turn" | 72 | one-shot replacements and preventions |

**More wordings (9 Dec, evening).** "Also" before a verb is dropped ("that creature also gains trample"). A card's "he" or "him" is the card ("he connives"). "Gets +1/+0, has …" is read as "gets +1/+0 and has …", but not when an item carries its own condition: on Aurelia ("gets +2/+0, gains trample if it's red") the "and" would stretch the condition over the +2/+0. That gave 33 more cards read with named placeholders (the Vows, Angelic Destiny, Black Mage's Rod), none lost.

Later the same evening:
- **"Create a tapped 2/2 … token"** is read as "… token that's tapped" (`enters_tapped`). That gave 45 more cards fully read (Diregraf Colossus, Kuja), none lost.
- **"You lose the game"** is read as the winning and then made the losing. The IR and the engine have `PLAYER_LOSES`; the old parser never made it. With **"shuffle it into its owner's library"** read as "its owner shuffles it into their library", that gave 8 more fully read (Door to Nothingness, Archfiend of the Dross).
- **"Investigate X times"** is a REPEAT X times, with X bound by the old parser's own "where X is" pass (Tromell, Expansion Algorithm).

Each of these is a wording the old parser should learn itself; the mesh says it in the form the old parser knows until then.

**Conditions and more wordings (11 Dec, 18:22–21:22).** Each was measured before and after on every card it touches. Nothing was lost except misreadings, and each was spot-checked:

- **Condition glue (+392 cards).**
  - A sentence whose condition the old parser can't read, but whose instructions it can, takes the old parser's own structure. The mesh reads the sentence with a condition it knows ("you control a creature") and swaps the unread one in, as an unread condition carrying its words. This covers "X if C", "X as long as C", "As long as C, X" and "X unless C".
  - A following "Otherwise, …" sentence becomes the other branch (Cosmos Elixir).
  - Not used for:
    - "for as long as" (a duration);
    - "only if" (a casting restriction);
    - "if able";
    - "X instead if C";
    - a condition with a comma or another "if" in it (Scion of Draco's list);
    - "unless" followed by a player's action ("unless they sacrifice a creature", "unless that player has this deal 4 damage to them"), which is a choice (CR 118.12);
    - a condition that tests each object ("exile each permanent unless it's colorless"), which is a filter.
  - Examples: Selvala, Wretched Banquet, Red Alert!, Mogg Jailer, the {U}-was-spent cycle, and the "unless your opponents control eight or more lands" lands.
- **Amass Orcs / Zombies / Goblins N (+46, 45 fully read).** It is read as the old parser's "amass N", the pre-errata wording (CR 701.47d). Its token is made a black [subtype] Army, as CR 701.47a has it; the old builder's token is a colourless Army with no other type.
- **"You control enchanted creature/permanent" (+31, 27 fully read).** It is the Aura's static "gain control of enchanted creature". The engine applies a static GAIN_CONTROL in layer 2 while the Aura is on the battlefield (CR 613.1b). Covers Control Magic, Mind Control, Treachery and Confiscate.
- **"Choose target creature." (+43, 15 fully read).** It is the old parser's DESIGNATE, so "that creature" afterwards names the target. When an instruction in between makes something else the remembered object, the sentence stays a placeholder: on Judge Unworthy the revealed card would take the damage, because the engine keeps one remembered slot.
- **"If this creature was kicked, it enters with N +1/+1 counters on it" (+37, 20 fully read).** After a condition about this card, "it" is this card. The reading is identical to the old parser's for "this enters with".
- **"You may cast that card for as long as it remains exiled" (+10).** It is read as the old parser's permission to play, which keeps no duration (the engine plays the card as the instruction resolves). Having no duration is exactly right here: once the card leaves exile it is a new object (CR 400.7). Covers Thief of Sanity and Brainstealer Dragon.
- **"Target creature blocks this creature this turn/combat if able" (+5, all fully read).** It is the block requirement the old parser makes of provoke (CR 509.1c).
- **"As long as C, this gets +2/+2, has flying".** The list is joined with "and" under a leading condition (+1).
- **"X can't block <creatures>" (+20, 16 fully read).** It is the old parser's block prohibition with the blocked creature as the counterpart (CR 509.1b). The mesh reads it through the parser's own "can't block or be blocked by …" (Sneaky Homunculus) and keeps the block half. Covers Zurgo Bellstriker, Spectral Grasp, "Cowards can't block Warriors" and Bower Passage. Hipparion's "unless you pay {1}" on such a block stays a hole, because the engine asks a block tax without the attacker (audit F86).
- **"Target card from an opponent's graveyard" (+19, 24 fully read).** It is the old parser's "in an opponent's graveyard". Off the battlefield the engine sets a card's controller to its owner, so the two are the same. Covers Memory Plunder, Crime // Punishment, General Kudro and the Advocate cycle.
- **"Counter target activated or triggered ability", "target spell or ability" (+11, one lost; 9 fully read).** An ability on the stack is always activated or triggered (CR 605.3a), so the first is "target ability". The second is "target spell" with "not an ability" dropped. Covers Stifle, Disallow, Voidslime and Sublime Epiphany. Ertai Resurrected is lost because its modes now reach a parser check that doesn't treat modes apart. Copying such an ability is left alone, because the old parser refuses a copy that may choose new targets.
- **"Choose a card name" / "choose a basic land type" (+16).** It is the old parser's CHOOSE_QUALITY, narrowed. The engine records the name (`chosenName`).
- **"Can't be blocked except by creatures with flying" / "by artifact creatures" (+17, all fully read).** It is the old parser's "can't be blocked by creatures without flying" / "by nonartifact creatures".
- **"Target/each/all X other than this" (+13, 11 fully read).** It is "another target X", "each other X" or "all other X".
- **Smaller fixes.**
  - A sentence's first word is capitalised again for the old parser ("vehicles you control have …"), and "named this" is "named CARDNAME" (+7).
  - "Play it this turn without paying its mana cost" is reordered for the old parser (+1).

Looked at and left to the parser and rules sessions, which own the vocabulary:
- **Hand attack, 54 cards** (Duress, Thoughtseize, Inquisition of Kozilek). "You choose a … card from it. That player discards that card." The engine's DISCARD ignores the filter and who chooses.
- **Divided damage, about 40 cards.** The old parser divides only counters.
- **Dice, 66 cards.** The engine has ROLL_DICE with results tables and "the result"; the parser never makes them.
- **Level up, about 25 cards.**
- **"As this enters, choose …", about 35 cards.**
- **Blocking more than one creature, 18 cards.** The engine has no support.
- **Lure, strive and "a deck can have any number of cards named this".**
- **"Becomes the color / creature type / basic land type of your choice", 28 cards.** The parser has no colour change, and the engine has no colour or type set from a choice.
- **"Gain control … for as long as this remains on the battlefield", 21 cards (Sower of Temptation).** The engine has no duration that ends when a resolved effect's source leaves.

The 98% target is met only in the second sense. It is close to the old parser's "parsed" (98.3% in the census): the trigger, cost and conditions are read, and the instructions are named but unread. The real gap is the 2,427 cards (19 Dec; 2,593 on 18 Dec, 3,358 on 12 Dec, 5,158 on 11 Dec, 6,080 on 9 Dec) stopped only by an ability whose every instruction is a placeholder. `reports/whole_body.tsv` lists their phrases, by pattern, and `reports/families.txt` groups them. It is a tail of near-singletons, not a few big shapes. That is the vocabulary tail: verbs the old parser doesn't know ("connives"), one-sentence statics ("enters with a charge counter on it for each time it was kicked"), and temporary triggers ("Until end of turn, whenever a player taps an Island …").

Next, by size:

- **Read the commonest whole-body phrases for real.** `reports/full.txt` lists the blockers, and `reports/one_stretch_short.tsv` the phrases.
- **Refusals where a placeholder hides what a later phrase points back to (about 300 cards).** In Praetor's Grasp, the unread search is the antecedent of "that player". Each needs that phrase read, or the case taught by hand.
- **Glue still read as placeholders:** "for each" (202 holes), a leading "until end of turn," (129), "equal to" (158), "for as long as" (46). Checked on 9 Dec, evening, what each needs:
  - **Leading "until end of turn,"**: moving it to the end gains nothing. Of 129 holes, the old parser reads none of them moved, because it already reads the leading form whenever it reads what follows. What follows is the problem: creature-lands and animation ("this land becomes a 3/3 … creature"), temporary triggers ("until end of turn, whenever a player taps an Island …") and mana that doesn't empty.
  - **"For each" before an instruction** ("for each of them, create a token that's a copy of it"; "for each opponent who doesn't, …"): the IR has no loop over objects or players, so this needs an effect kind and an engine executor, not glue. A trailing "for each" is the old parser's own and already read.
  - **"Equal to"**: where the old parser reads the same thing with "X … where X is …", the mesh now says it so ("create a number of Treasure tokens equal to its power"; 8 more cards fully read). The rest are mostly "equal to its power" after an instruction the old parser can't read.
  - **"Otherwise, …"** after an "if" sentence is now the conditional's other branch, which the engine already carries out. After "if you do" it is "if you don't". Not when another condition comes between, and not after "as long as". This made 31 more cards fully read (Call of the Wild, Charnel Troll, Behold the Unspeakable); one is refused by a later pass (Thought-Stalker Warlock).
  - **"For as long as you control this"**: the IR has no duration for it (the old parser's `WHILE_SOURCE_PERSISTS` means until the source leaves, which is narrower). That needs a rules decision. Read as "until it leaves", Kellogg would keep control after the source changed hands.

**Never run a placeheld reading in the engine as it is.** The placeholders do nothing, so what is read around them can be wrong in play. Kellogg would gain control for good, because its "for as long as you control this" is a placeholder. These abilities are "read, not working", and the engine plays only working ones.

### What the old parser's code holds that glue must copy

The old parser refuses readings inside its clause code, not only in the passes after it. Glue that skips those refusals turns refusals into wrong readings. The full-pool runs found these, and the mesh now copies each:

- **"You" inside another player's "may".** The engine carries that out with the chooser as "you", so the old parser refuses it.
- **A trigger read short.** The trigger reader stops at the first point it can ("deals combat damage to a player" + "or planeswalker"). The old parser relies on the instructions then failing.
- **Mode lines** ("• Dragons - At the beginning of your upkeep, …").
- **Conditions that look like glue.** "If you didn't cast a spell this turn" is a condition, not "if you don't". "If it doesn't" means otherwise.
- **"This turn" as a qualifier** ("each other spell cast this turn"), not a duration.
- **A search read apart from where the card goes.**
- **"If they do" after "unless they pay".**
- **A definition read short.** "Where X is the number of creatures with defender" is not "… you control"; definitions are now read whole or not at all.

The old parser also reads some fragments wrongly when they are handed to it alone. For example, Ambitious Augmenter's "put this creature's counters on that token" becomes one counter of a kind called "this's". The mesh's 65 new readings were checked by eye. The O-ring cards are uniform. Among the rest, Augmenter is wrong and Prying Questions needs a second look (whose hand). Otherwise they look right.

### Known limits

- **Some text is lost on the way back.** The brick text is lower case with slots, and the words handed back to the old parser are rebuilt from it ("Wolves" and similar can come back wrong). This only costs readings; the old parser refuses what it can't read.
- **The "and" cut no longer splits "power and toughness" or a quoted ability ending a list** (fixed 9 Dec, evening, at the cut itself: no slowdown). On the 459 cards with either shape it costs two readings that were wrong: Druid Class read "becomes a creature with haste" without its power/toughness ability (a 0/0), and Honest Work lost its granted mana ability. The queue now shows whole phrases.
- **"For each" and "as this enters"** are not glue yet. They are the commonest reasons the glue can't split an ability the old parser reads. A leading "as long as" is glue since 11 Dec, wherever the old parser reads what follows it.

## The analysis behind it

The scripts in `analysis/` take a census file:

- `phrases.py`: the 28,136 repeated phrase patterns.
- `phrases_projection.py`: how many cards a combined-bricks parser could fully read.
- `blocks.py`:
  - bricks found automatically by where the next word becomes unpredictable;
  - the blocks of bricks that sit together;
  - brick categories, grouped by the bricks around them.

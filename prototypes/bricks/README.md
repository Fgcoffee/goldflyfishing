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

| | cards | share |
|---|---|---|
| | whole pool (32,220) | top 5,000 | top 1,000 |
|---|---|---|---|
| old parser, fully read | 18,606 (57.7%) | 3,043 (61.1%) | 848 (85.7%) |
| mesh, fully read, no placeholders | 18,819 (58.4%) | 3,081 (61.8%) | 849 (85.8%) |
| mesh, working | 18,668 (57.9%) | 3,067 (61.5%) | 849 (85.8%) |
| **mesh, read with named placeholders** | **25,490 (79.1%)** | **3,998 (80.2%)** | **931 (94.1%)** |
| mesh, the same, counting abilities whose instructions are all placeholders | 31,776 (98.6%) | 4,922 (98.8%) | 983 (99.4%) |

(Cards ranked by play rate. Final run of 9 Dec at 16:38, on everything merged that day: the absorb retry and the rephrasings below, and the parser session's named kinds and extra turn. The strict share went 78.2% → 78.4% (absorb retry) → 78.6% (rephrasings) → 79.1% (the parser's named kinds).)

**The absorb retry.** About 300 abilities are refused after the instructions because a placeholder holds what a later phrase points back to: in Praetor's Grasp, the unread search holds the opponent that "that player" names. Such an ability is read once more. After the first placeholder, any stretch that points back ("that player", "its controller", "this way", "it") becomes a placeholder too, and what is read before the hole stays read. This frees 90 cards, among them Chain of Vapor.

**Brick blame (9 Dec, afternoon).** For each whole-body phrase, `analysis/brick_blame.py` finds the shortest stretch (1–4 words) whose removal lets the old parser read the rest. That stretch is the brick nobody has taught it. `reports/brick_blame.txt` ranks them: "attacking or blocking" (124 abilities), "prepared" (67), "each get" (54), keyword X and level up (50 each), "at end of combat" (35), "until the end of your next turn" (33), "attacks this turn if able" (32), "twice" (22). No hidden big brick turned up. The list is a ranked worklist of small ones. About 6,900 abilities have no 1–4 word blame: each needs a new clause, not a word.

**Rephrasings.** When a stretch won't read as written, the mesh tries a wording the old parser knows. "Target creatures each get" becomes "get". "Draw two additional cards" becomes "draw two cards". "X twice" becomes X, X. "Until the end of your next turn" becomes "until your next turn", with the duration moved to the end of that turn. The parser session turned "prepared", "can be your commander", "can't be blocked by more than one creature", "must be blocked if able" and three more into named kinds ("read, waiting on rules"), and taught the old parser "take an extra turn after this one".

The 98% target is met only in the second sense. It is close to the old parser's "parsed" (98.3% in the census): the trigger, cost and conditions are read, and the instructions are named but unread. The real gap is the 6,332 cards stopped only by an ability whose every instruction is a placeholder. `reports/whole_body.tsv` lists their phrases, by pattern. There are 6,777 patterns. The commonest are a quoted ability cut loose by the "and" cut (40 cards, see Known limits), "roll a d20" (34), "you control enchanted creature" (26) and the "toughness" / "its power" fragments, also from the "and" cut (46). It is a tail of near-singletons, not a few big shapes. That is the vocabulary tail: verbs the old parser doesn't know ("connives"), one-sentence statics ("enters with a charge counter on it for each time it was kicked"), and temporary triggers ("Until end of turn, whenever a player taps an Island …").

Next, by size:

- **Read the commonest whole-body phrases for real.** `reports/full.txt` lists the blockers, and `reports/one_stretch_short.tsv` the phrases.
- **Refusals where a placeholder hides what a later phrase points back to (about 300 cards).** In Praetor's Grasp, the unread search is the antecedent of "that player". Each needs that phrase read, or the case taught by hand.
- **Glue still read as placeholders:** "for each" (244), a leading "until end of turn," (199), "equal to" (192), "for as long as" (87).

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
- **The "and" cut splits some noun pairs and lists.** "Double target creature's power and toughness" comes out as two pieces ("… power", "toughness"), and so does a quoted ability at the end of a keyword list ("with flying, haste, and "When … dies, …""). The queue then shows fragments ("toughness", "its power", a bare quote). A fix that kept them whole cost 14 cards and doubled the full run's time, so it was reverted until the slow case is found.
- **"For each", "as this enters" and leading "as long as"** are not glue yet. They are the commonest reasons the glue can't split an ability the old parser reads.

## The analysis behind it

The scripts in `analysis/` take a census file:

- `phrases.py`: the 28,136 repeated phrase patterns.
- `phrases_projection.py`: how many cards a combined-bricks parser could fully read.
- `blocks.py`:
  - bricks found automatically by where the next word becomes unpredictable;
  - the blocks of bricks that sit together;
  - brick categories, grouped by the bricks around them.

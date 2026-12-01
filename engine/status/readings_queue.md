# Readings queue: cards read wrong

Input for the parser agent. Each entry is a card the parser marks **fully read**
whose reading doesn't match its Oracle text. Coverage numbers can't see these.

Found by checking the 300 most-played cards (EDHREC rank) by hand: each
ability's Oracle line against `explain_card`, which renders from the opcodes,
and the IR where the English is ambiguous. The cards that read right are pinned
in `tests/ir/golden/readings.json` (`tests/ir/test_golden_readings.py`).

Format: **card** (play-rate rank). Oracle line, then what the IR says and what
it should say. Grouped by cause, most-played first within each group. Tick an
entry with your commit hash when it's fixed. I re-check it and move the card
into the golden set.

Not misreads, just how the read-back words things. No action needed:
- A nested player prints as "you": "its controller may *you* searches" (Path
  to Exile, Assassin's Trophy, Smothering Tithe). The engine has the right
  player choose and act (`_another_player_may`).
- "enters tapped" prints as "Continuously: tap object". Read correctly as a
  replacement.

## Spot check: parser batch b2ce87b ("as long as this is equipped / enchanted")

Ran `python -m tests.ir.readings_spot_check b2ce87b~1`. 17 cards became fully
read, and all 17 were checked. The condition reads right; the subject doesn't.

- [x] **"It" in a static ability is `remembered`, so the bonus goes to every
  permanent.** (0100e79, parser: "it" binds to the condition's object)
  - In "As long as this creature is equipped, it has double strike", "it"
    becomes `targets: {remembered: true}`.
  - A static ability has no resolution and so no remembered object.
    `matches` ignores the flag, so the filter has no constraint at all.
  - **Confirmed on the TS engine:** with Kor Duelist equipped (Sword of Fire
    and Ice), a Grizzly Bears elsewhere on the board also has double strike.
    (Scratch vitest on `RealBoard`, not committed.) The parser's board test
    only checked the Duelist itself.
  - "It" here should be `source_only` (the creature itself).
  - Affected (12): Kor Duelist, Armed Assailant, Kitesail Apprentice,
    Fireblade Charger, Sunspear Shikari, Leonin Lightbringer, Dwarfhold
    Champion, Armory Veteran, Leonin Den-Guard, Thran Golem, Skyhunter Cub,
    Auriok Glaivemaster.
  - The other five in the batch read right: Patriot, Young Avenger; Raksha
    Golden Cub; Gate Hound; Dreampod Druid; Fireblade Charger's death
    trigger.
  - Worth a guard: a static (or continuous) effect whose targets are
    `remembered` is always a misread.
- [x] **Avacynian Missionaries** (same batch). (0100e79: "transform it" is the source) "At the beginning of your end
  step, if this creature is equipped, transform it." IR: `transform object
  (whatever was just referred to)`. In a trigger with nothing acted on yet,
  "it" should be the source. Same cause, unconfirmed on a board.

## Spot check: parser batch 0100e79 (dummy abilities; the "it" fix)

`readings_spot_check 0100e79~1`: +37 fully read, -2 (Deadly Wanderings and
Homicidal Seclusion, unread on purpose). I checked a sample of 30, most of
them dummies.
- The "it" fix holds on all 13 cards above: "it" is now `this permanent
  itself`. They're in the golden set now, so this mistake can't come back
  unnoticed.
- The dummies name the right shapes, and the readable parts beside them read
  right: Photon, Leyline of Abundance, Leyline Axe, Endbringer's other
  abilities, Kessig Naturalist.
- [x] **A whole dummy on an activated ability drops its cost and becomes
  static.** (1b04e2e: activated, with its cost; the bot won't activate it) Re-checked by web: all four read `Pay <cost>: (recognised ...)`; pinned in the golden set.
  - Cards: Sloppity Bilepiper ("{2}, {T}, Sacrifice a creature: The next
    creature spell you cast this turn has cascade"), Mistrise Village ("{U},
    {T}: The next spell ... can't be countered"), Wand of the Worldsoul
    ("{T}: The next spell ... has convoke"), Dark Apostle.
  - All read as `Continuously: (recognised, not implemented yet:
    next-spell-rider)`.
  - Harmless while the engine skips dummies. But the shape is wrong for
    whoever implements it, and the ability can no longer be activated: the
    sacrifice and the tap are gone.
  - Should keep the ability's kind and cost, with the dummy as its effect.
    Low priority.
- [x] **Branch of Vitu-Ghazi.** (Not a misread, parser's answer: morph, megamorph and disguise expand on purpose to two abilities, CR 702.37a: the face-down cast from hand, and the turn-face-up special action, whose cost the special action reads (cr702_keyword_impl.py `_morph`). Every morph card has both. The read-back labels both by the keyword; its text is "turn face up: {3}". Lossy read-back only.) The reminder-style line "turn face up: {3}"
  reads as a second `Has Disguise`, so the card has Disguise twice. Should be
  absorbed into the keyword. Low priority.

## Spot check: parser batches 91575eb and f51ee2e (and rules 88e6a7a)

`readings_spot_check d5e41a4`: +10 fully read, -0. All 10 are the new
snapshot's "whenever you draw your second card each turn" cards (Ro Laren,
Worf, Data ×2, Dr. Pulaski, Chief O'Brien, Tom Paris, Rom and Leeta, Beverly
Crusher, Julian Bashir). The trigger reads right on all 10, as `drew card
(player: you) (only the #2 such event each turn)`. Beverly Crusher's "up to
three target creatures" is `count 3, up_to` in the IR; the read-back drops
the count.
- [x] **Julian Bashir, Frontier Doctor** (0047f5f: confirmed a misread. With `of_affected` the engine read each candidate card's own power, so it returned creatures whose mana value was at most their own power. Inside a target filter, "its" in a where-X definition is now the source. Census: only this card changed.) (to confirm, not a confirmed
  misread). "return target creature card with mana value X or less from your
  graveyard to the battlefield, where X is its power". "Its" is Bashir. The
  target filter has `mana_value <= Value(POWER, of_affected: true)`. If
  `of_affected` makes the engine read each candidate card's own power while
  matching targets, that's wrong: it should be the source's power. Please
  check which it does.

## Mana abilities lose their colour restriction

All of these read as "add one mana of any colour", so in a game the source
makes any colour, more than it should.

- [ ] **Exotic Orchard** (4), **Fellwar Stone** (12). "{T}: Add one mana of any
  color that a land an opponent controls could produce." IR: `adds 1 mana of
  any color`. Should be limited to the colours opponents' lands could produce.
- [ ] **Chrome Mox** (146). "{T}: Add one mana of any of the exiled card's
  colors." IR: any colour. Should be limited to the exiled card's colours, and
  produce nothing if nothing was exiled.
- [ ] **Reflecting Pool** (165). "{T}: Add one mana of any type that a land you
  control could produce." IR: any colour. Should be limited to the types your
  lands could produce, colourless included. As it stands it's a free
  five-colour land.
- [ ] **Mox Amber** (199). "{T}: Add one mana of any color among legendary
  creatures and planeswalkers you control." IR: any colour. Should be limited
  to those colours, and produce nothing when you control none.
- [ ] **Bloom Tender** (253). "{T}: For each color among permanents you control,
  add one mana of that color." IR: `adds the number of colors among all object
  you control mana of any color`. The count is right but the colours are free.
  It should add one of each of those colours.

## "This ability costs {1} less to activate" read as an effect on resolution

The channel lands' cost reduction ends up as the last effect of the ability,
`then object (this permanent itself) costs -1 times the number of all legendary
creature you control to cast`. So it does nothing to the activation cost, and
at resolution it reduces the cost of *casting* the land.

- [x] **Boseiju, Who Endures** (71). (1b04e2e: no longer an effect on resolution; a recognised dummy carrying the reduction, so the ability works at full cost until the engine can reduce it.) Re-checked by web, with Otawara and Takenuma; all three pinned in the golden set. Should reduce the activation cost by {1}
  per legendary creature you control (CR 601.2f, via 602.2b).
- [x] **Otawara, Soaring City** (83). Same.
- [x] **Takenuma, Abandoned Mire** (239). Same.

## Other misreads

- [x] **Mystic Sanctuary** (169). [web: my misread of the read-back; the IR has `tapped: false`, confirmed. Pinned in the golden set.] (e2bce20: the reading was right, `subject: {source_only, tapped: false}`; the read-back doesn't print it. The real fault was the engine's: every "enters tapped unless ..." land entered tapped regardless, so it never entered untapped. Fixed in replacement.ts, with a board test.) "When this land enters untapped, you may put
  target instant or sorcery card from your graveyard on top of your library."
  IR: `Whenever this permanent enters battlefield` with no untapped condition,
  so it also triggers when it entered tapped. Should be an intervening "if it
  entered untapped" check.
- [x] **The Great Henge** (222). [web: re-checked; costs -1 x greatest power among your creatures. Pinned.] (91575eb: reduced by -X, X bound to the definition; 18 other cards with the same line; engine test.) "This spell costs {X} less to cast, where X is
  the greatest power among creatures you control." IR: `costs +0 to cast`. The
  reduction is lost, so it always costs {7}{G}{G}. Should reduce by the
  greatest power among your creatures (generic part only).
- [x] **Dovin's Veto** (233) [web: re-checked at 47f80ac, pinned in the golden set] (47f80ac: a static ability that works on the stack, CR 113.6g; Carnage Tyrant and 50 more had the same line working only on the battlefield. The engine doesn't enforce BE_COUNTERED yet: rules.) "This spell can't be countered." Read as a spell
  effect, `Object (this permanent itself) can't be_countered`, which runs on
  resolution, too late to matter. Should be a static ability that works on the
  stack, as Hullbreaker Horror's same line already is ("Continuously: ... can't
  be_countered").
- [x] **Rishkar's Expertise** (238) [web: re-checked at 47f80ac, pinned in the golden set] (Not a misread, parser's answer: the engine's CAST_WITHOUT_PAYING asks before each cast (`wants`), so "may" is part of the opcode, as for cascade. No OPTIONAL wrapper needed.) "You may cast a spell with mana value 5 or
  less from your hand without paying its mana cost." IR: `[cast_without_paying]`
  with no optional wrapper, so it must cast. Should be "you may". Minor.
- [x] **Panharmonicon** (262). [web: re-checked; IR has `trigger: entering` + `trigger_cause: artifact or creature`. Pinned in the golden set.] (f51ee2e: the cause filter was there, but its event, "entering", was skipped, so a creature attacking or dying also doubled triggers. Now checked by both engines; Teysa and 10 more had the same gap.) "If an artifact or creature entering causes a
  triggered ability of a permanent you control to trigger, that ability triggers
  an additional time." IR: `[extra_trigger] 1 object you control`, without the
  "artifact or creature entering" condition, so every trigger you control would
  double. Should be limited to triggers caused by an artifact or creature
  entering the battlefield.
- [x] **Ragavan, Nimble Pilferer** (275). [web: re-checked. The cast is a paid `play_from_zone` (nonland, until end of turn): right. The exile still has `owner: 4` (TARGET_PLAYER) with no target, so it stays out of the golden set until the rules fix for unbound "that player" lands.] (89cb727: the cast now pays, 18 other cards too. The exile of "that player's library" is an engine gap shared by 110 cards, for the rules session: audit/unbound_that_player.md.) "... exile the top card of that
  player's library. Until end of turn, you may cast that card." IR: `you may
  [cast_without_paying] object`. Ragavan lets you cast it **paying its cost**,
  not for free. The exile also doesn't name the damaged player's library.
  Should be: exile the top card of the damaged player's library, then you may
  cast it this turn, paying its costs. Mana of any type may not be spent; that
  is Ragavan's own clause, which this text doesn't have.

- [x] **Dryad of the Ilysian Grove** (300) [web: re-checked at 47f80ac, pinned in the golden set] (47f80ac: all five basic land types; also Nylea's Presence, Prismatic Omen. "Every creature type" is now unread rather than adding nothing.) "Lands you control are every basic
  land type in addition to their other types." IR: the add-types effect (146)
  has no `keywords`, so no types are added. Urborg's and Yavimaya's carry
  `["Swamp"]` / `["Forest"]`. Should carry all five basic land types.

Note on Dovin's Veto: no part of the engine consumes `Act.BE_COUNTERED` yet
(`mtgfish/rules`), so Hullbreaker Horror's static isn't enforced either. That
gap is the rules agent's; this entry is only about the parse.

## Checked against the IR: read correctly, the read-back is lossy

These went into the golden set. The `explain` wording is the thing to fix, if
anyone does, and refreshing their golden entries is then expected.
- Urborg, Tomb of Yawgmoth (68), Yavimaya, Cradle of Growth (72), Roaming
  Throne (127). The added type prints as `is also 0`, but the IR has
  `keywords: ["Swamp"]`, `["Forest"]` and `of_chosen_type`. The explainer
  reads the wrong field.
- Bojuka Bog (19). Prints `exile all object in graveyard`, but the IR is
  targeted with a target-player scope.
- Chaos Warp (24). The reveal reads from the owner's library (`owner: 4`).
- Ash Barrens (201). The landcycling search has no zone, which the engine
  sends to the hand (`_do_search_library`).

### From the auditor's spot check of the 28 Nov batch (30 most-played of 106 changed cards: 24 right, 4 honestly partial)

- [x] (29a22ee: "one" after "additional" is taken, so the chosen-colour reader gets it; the any-colour reader no longer accepts "of the chosen color". Shimmerwilds Growth and Throne of Eldraine too. The other land auras checked: Fertile Ground and its kin really are any colour; Dawn's Reflection any combination. Radiant Lotus is unread now rather than any colour.) **Utopia Sprawl (350): wrong, and marked fully read.** The trigger adds one mana of any colour (`colors: 31`, no `colors_chosen`). The card adds an additional mana of the colour chosen as it entered. Likely cause: in `mtgfish/parser/clauses.py` (~2742-2751), "an additional one mana of the chosen color" never reaches `_chosen_colour_mana`, because "one" isn't consumed before the chosen-colour check. Check the other 9 land auras from 5973aa5 too.
- **Field of Ruin (929), minor.** The search puts each basic land into the hand (`zone: 1`) before moving it to the battlefield; the card puts it straight onto the battlefield. The board ends up the same, but the zone path is wrong (zone-change triggers).
- **Bloodthirster (2657), unsure.** "Untap it" in its combat-damage trigger reads as `targets: {remembered: true}`, not the creature itself (`source_only`); nothing is remembered yet at that point. Confirm it untaps.
- [x] (29a22ee: a "that <noun> could produce" back-reference leaves the ability unread; nothing binds it to the cost's land yet.) **Benthic Explorers: overstated, from the auditor's parser review.** In `mtgfish/parser/clauses.py`, `_note_mana_limit` (~3036) strips "that" as a stopword, so "any type **that land** could produce" becomes a limit over every land on the battlefield. "That land" is the one untapped as the cost. The dummy is carried out by the engine, so the card offers every colour any land in play can make. Fix: keep "that/the + noun" as a back-reference (bind it to the cost object, or leave it unread); strip only the leading relative "that/which".
- **Utopia Sprawl, more detail from the same review:** "of the chosen color" was already read as any colour before this batch, and "additional" is dropped, as the symbol reader does. The land-aura reading just reaches it. Unverified risk: a limit dummy noted in a parse attempt that backtracked, or nested inside a conditional, could attach outside its ADD_MANA (no card found).
- Checked and right in the same review: all 20 target-then-branch cards; Living Death; 20 of 21 colour-limit cards; 28 protection-chosen-colour cards; the extra combat phases.

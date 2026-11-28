# Dummy audit

Scope: the six dummies named in the task (untap-during-others-untap-step, activation-cost-change,
begin-game-on-battlefield, next-spell-rider, mana-spent-trigger, mana-not-lost). Implementation:
engine/src/rules/dummies.ts. (mana-colour-limit and protection-chosen-colour were added since; not in scope.)

## 1. untap-during-others-untap-step (Seedborn Muse, Unwinding Clock, Victory Chimes, Drumbellower ...)

verdict: **bug** (one rules bug) + **gap** (two wordings silently skipped)

Code: engine/src/rules/dummies.ts:64-97 (untapFilter, untapDuringOthersUntapStep), called from
engine/src/rules/cr500_turn_structure/turn.ts:312 after the active player's untap.

### Bug A: "doesn't untap during its controller's untap step" wrongly stops Seedborn Muse / Unwinding Clock
- dummies.ts:90 checks `prohibited(game, Act.UNTAP_DURING_UNTAP_STEP, { obj })` in *another* player's untap step.
- The parser emits Act.UNTAP_DURING_UNTAP_STEP only for "doesn't untap during its controller's / your / their
  untap step" (mtgfish/parser/clauses.py:3809-3848, restriction text "doesn't untap during its controller's untap
  step"). restrictions.ts:84-116 (`restrictionApplies`) has no notion of whose untap step it is.
- Rules: the restriction only applies in the controller's own untap step. Gatherer rulings (cache/cards.sqlite):
  Seedborn Muse: "many effects say that the permanent does not untap during its controller's untap step, and this
  card's ability occurs during other players' untap steps. If a card does say this, then Seedborn Muse can untap it."
  Unwinding Clock: "Some effects, such as ... Rust Tick's ability, state that an artifact doesn't untap during its
  controller's untap step. These effects won't apply ..." (CR 502.3 + the card's own wording).
- Failing scenario: P0 controls Unwinding Clock and a tapped Mana Vault / Grim Monolith / Basalt Monolith ("doesn't
  untap during your untap step"), or Seedborn Muse and a creature under Claustrophobia / Frozen in Place. In P1's
  untap step the engine leaves it tapped; it should untap. (The Seedborn + Mana Vault/Grim Monolith line is a real
  cEDH interaction.)
- Fix: in untapDuringOthersUntapStep drop the `Act.UNTAP_DURING_UNTAP_STEP` check and keep only
  `prohibited(game, Act.UNTAP, { obj })` (a general "can't untap"/"doesn't untap" with no untap-step wording).
  Add a test with a scripted "doesn't untap during your untap step" restriction under Unwinding Clock.

### Gap B: wordings the parser marks with this rule that the engine skips with no log
- untapFilter (dummies.ts:70) accepts only "untap all|each (permanents|artifacts|creatures|lands) you control ...",
  but the parser pattern (mtgfish/parser/dummies.py:60-64) allows a qualifier `(?:[a-z ]+ )?`. Parse store
  (cache/parse_store.sqlite) lists 8 cards with the rule; Prophet of Kruphix ("untap all creatures and lands you
  control ...") gets `null` -> silently does nothing while IMPLEMENTED_DUMMIES says it is done. (Prophet is banned
  in Commander, so low impact; any future "untap all green creatures ..." card would hit the same hole.)
- Fix: accept "X and Y" type lists in untapFilter (types_any), or log "unimplemented" when untapFilter returns null.

### Checked and fine
- Scope: only permanents the ability's controller controls (`obj.controller !== p.id`, filter controller YOU),
  only in other players' untap steps (`p.id === active` skipped), losers skipped. "Untap this artifact/creature"
  (Victory Chimes, Bender's Waterskin, Endbringer, Thousand Moons Infantry) -> source_only. Several Clocks untap once
  (idempotent: `!obj.tapped` skip). Same "simultaneous" step: no event is emitted between the two untaps
  (UNTAP_STEP emitted after both, turn.ts:313).
- Iteration order: game.players / permanents() arrays, deterministic.
- Tests: engine/test/rules/dummies_real.test.ts:23-55 (3 cases, pass). No test with a "doesn't untap" restriction.

Confirmed on the parser's IR (exported to scratchpad with mtgfish.ir.store.card_document): Mana Vault's restriction is
`{"act": 99 (UNTAP_DURING_UNTAP_STEP), "subject": source_only, "text": "doesn't untap during its controller's untap step"}`,
so dummies.ts:90 does block it under Unwinding Clock / Seedborn Muse. Prophet of Kruphix's dummy text is
"Untap all creatures and lands you control during each other player's untap step." (untapFilter -> null).

## 2. activation-cost-change (Boseiju/Otawara/Takenuma/Sokenzan/Eiganjo channel, Mirror of Galadriel, ...)

verdict: **correct for the channel lands**; **gap** for other cards carrying the same rule

Code: dummies.ts:105-112 (activationCostChange), paying.ts:588-606 (activationManaCost -> withCostChange), used by
canPayActivation (paying.ts:649), payActivation (paying.ts:681) and mana_host.ts:108, so legality, the bot's
affordability check and payment agree.

### Checked and fine
- CR 601.2f / 602.2b: the reduction is on the generic part only (mana/cost.ts:254 reducedBy), never below {0}, the
  coloured pip stays (Boseiju {1}{G} -> {G} with 1+ legendary creatures). Count evaluated for the source's
  controller at activation (channel from hand: controller = owner). Increases work (Loreseeker's Stone "+{1} for each
  card in your hand": PRODUCT(1, COUNT)).
- Tests: dummies_real.test.ts:57-81 (Boseiju with/without a legend; pass).

### Gap A: conditional reductions are never applied (overcharge)
- activationCostChange scans only the ability's top-level `effects` (dummies.ts:107). For Esquire of the King
  ("costs {2} less ... if you control a legendary creature"), Starport Security, Hylda's Crown of Winter ("during your
  turn") and Kami of Jealous Thirst, the parser puts the dummy inside a CONDITIONAL (IR path
  `abilities/N/effects/1/children/0`), so the reduction never applies, and the dummy runs at resolution and is logged
  "unimplemented" (resolve.ts:1583-1587). These cards are counted as implemented.
- Scenario: Esquire of the King with a legendary creature: the engine charges {4}{W}, should be {2}{W}.
- Fix: in activationCostChange walk CONDITIONAL nodes and add the child's amount only when the condition holds
  (matchHooks().holds(game, node.condition, {source, controller})).
- Also Kami of Jealous Thirst: the parser's amount is `-5` generic for "{4}{B} less" (clauses.py:7154
  `sign * cost.mana_value`), which would leave the {B} to pay; correct is {0}. Needs a mana-cost reduction
  (reducedByMana), not a generic count.

### Gap B: amount-less dummy silently skipped
- Baru, Wurmspeaker ("costs {X} less to activate, where X is the greatest power among Wurms you control") has no
  `amount` -> skipped (dummies.ts:108); listed as implemented. Low impact.

### Minor: log noise
- The top-level dummy (Boseiju) is also executed when the ability resolves; resolveDummy returns false for this rule,
  so every channel activation logs an "unimplemented" entry (resolve.ts:1583-1587). Fix: return true for
  "activation-cost-change" (and "untap-during-others-untap-step"/"begin-game-on-battlefield" if ever reached) in
  resolveDummy, as is done for mana-colour-limit (dummies.ts:209).

## 3. begin-game-on-battlefield (the Leylines, Gemstone Caverns, Welcome to Australia)

verdict: **bug** (Gemstone Caverns can duplicate a card) + small gaps

Code: dummies.ts:114-163, called once from engine/src/rules/play.ts:135 after the opening hand is recorded and
before runGame (play.ts does not call takeMulligans, so "after mulligans" holds trivially).

### Bug A (reproduced): the card Caverns exiles can still "begin the game on the battlefield"
- The loop walks a snapshot `p.hand.slice()` (dummies.ts:137). Caverns exiles `p.hand[p.hand.length - 1]`
  (dummies.ts:151-153). moveObject leaves the old object in game.objects with its old zone (zones.ts:179
  "The old object keeps its old zone"), so the `card.zone === undefined` guard (dummies.ts:139) never skips it. When
  the loop reaches the exiled card's old id and it is a Leyline, it is moved again, from the husk, to the battlefield.
- Repro (scratchpad test with the real IR): P1 not starting, hand [Gemstone Caverns, Leyline of the Void]. Result:
  battlefield [Gemstone Caverns, Leyline of the Void], exile [Leyline of the Void], hand []. One card in two zones.
- Fix: skip husks: `if (card === undefined || !isLive(card) || card.zone !== Zone.HAND) continue;` (isLive in
  kernel/gameobject.ts:223), or re-read `p.hand.includes(id)` at each step.

### Gap B: Caverns' "exile a card from your hand" is a fixed choice, not the agent's
- Always the last card in hand (dummies.ts:151), and SimpleAgent.chooseOptional always says yes
  (ai/simple.ts:243), so the bot may exile its best card (or another Caverns/Leyline, see Bug A). Deterministic, so
  not a reproducibility problem. Fix: ask the agent (chooseDiscard-like: SimpleAgent already has "discard the most
  expensive card", ai/simple.ts:247) and decline when the only card left is essential.

### Checked and fine
- CR 103.6 / 103.6a order: starting player first, then turn order (dummies.ts:128-131, starting =
  game.activePlayer = turnOrder[0] from setup.ts:103-104). "May": agent.chooseOptional consulted.
- Caverns only for a player who isn't starting (dummies.ts:144), with one luck counter (kernel addCounters).
- Leyline of Transformation-style "as this enters, choose": moveObject applies self-entry replacements
  (zones.ts:214 -> replacement.ts:572), so the choice is made.
- Triggers suppressed during setup (dummies.ts:132-162). CR doesn't say they don't trigger; the Caverns ruling
  says SBAs (legend rule) wait until the first upkeep's priority, and triggered abilities would also wait. No current
  Leyline has an ETB trigger, so no visible effect (unverified for Welcome to Australia, which is an Un-card).
- Tests: dummies_real.test.ts:83-102 (Leyline of the Void, decline). No Gemstone Caverns test at all (not in
  schema/fixtures.txt).

## 4. next-spell-rider (Mistrise Village, Archway of Innovation, Insist, Overmaster, Dark Apostle, Wand of the Worldsoul)

verdict: **correct** on the rules side; **gap**: the bot never activates the abilities that create a rider

Code: dummies.ts:167-298; taken at casting.ts:123 (CR 601.2a, after the face is chosen at casting.ts:118, rewound
by `riders.undo()` at casting.ts:164); improvise/convoke visible to cost payment via total_cost.ts:238; cascade as a
cast trigger (casting.ts:181-195, CR 702.85a).

### Checked and fine
- Scope: only the rider's controller's spells (`r.player === playerId`), only this turn (`r.turn === game.turn`,
  stale ones purged), only fitting spells (creature / noncreature / instant-or-sorcery, read on the chosen face). A
  rider for "the next creature spell" survives a noncreature spell cast first, which matches the wording. All fitting
  riders go on the one next spell. Copies aren't cast, so they take nothing.
- Tests: next_spell_rider_real.test.ts (5 cases, pass): Counterspell vs Mistrise, Archway improvise, expiry, wordings.

### Gap A (verified by reading): SimpleAgent never activates an all-dummy ability, implemented or not
- ai/simple.ts:208-213 `doesNothing`: any ability whose effects are all DUMMY is "a loss", with no check of
  IMPLEMENTED_DUMMIES. Mistrise Village, Archway of Innovation, Wand of the Worldsoul, Dark Apostle, Theorist's Proxy,
  Sloppity Bilepiper are all-dummy activated abilities, so in bot games the rider is only ever made by spells (Insist,
  Overmaster). dummy_abilities.test.ts:43-57 still pins this ("the bot doesn't pay for nothing" on Mistrise Village).
  (The same applies to Mother of Runes' protection-chosen-colour ability; out of scope.)
- Fix: `effects.every((e) => num(e.kind) === DUMMY && !IMPLEMENTED_DUMMIES.has(String(e.rule)))`, plus a simple
  heuristic for when a rider is worth it (e.g. before casting a spell this turn), and update that test.

## 5. mana-spent-trigger (Path of Ancestry, Pyromancer's Goggles, Primal Wellspring, Boseiju Who Shelters All, Hall of the Bandit Lord, Carnelian Orb)

verdict: **correct** for the main cases; two **gaps**

Code: dummies.ts:300-409 (tagSpentRider marks exactly the mana the same resolution added; manaSpentOn), called
from paying.ts:126 for each unit kind actually removed while paying a spell on the stack.

### Checked and fine
- CR 106.6 / 106.6a (the backlog's "CR 106.12" is the wrong number; 106.12 is "tap for mana"): one trigger per mana
  unit spent (dummies.ts:406-408), as the Path / Goggles / Wellspring rulings say (two mana -> two scries / copies).
  A mana-doubling *replacement* (Mana Reflection) is tagged too (snapshot diff, resolve.ts:742-750), while the extra
  mana from a triggered mana ability (Mana Flare, Zendikar Resurgent) is not, because TAPPED_FOR_MANA is emitted
  after the ability's effects (resolve.ts:766-775). Both are correct.
- Only mana spent on a spell counts (pay() with the spell as context; payActivation and payCost never call
  manaSpentOn). Hall of the Bandit Lord: haste with no end, carried onto the permanent; Carnelian Orb: until end of
  turn, Dragon only; Boseiju: instant/sorcery only. Unknown wordings (Domri Chaos Bringer's riot, Guildmages'
  Forum's counter) return false and are logged as unimplemented.
- Tests: mana_spent_trigger_real.test.ts (8 cases, pass).

### Gap A (verified by reading): Goggles / Wellspring copy nothing if the spell left the stack
- The trigger's COPY_SPELL names `specific: [spell.id], zones: STACK` (dummies.ts:391-397); matching.ts:84 rejects
  a non-live object, so if the spell is countered in response to the trigger, no copy is made.
- Gatherer rulings (Pyromancer's Goggles, Primal Amulet): "A copy is created even if the spell ... has been countered
  or otherwise left the stack without resolving by the time that ability resolves" (CR 707.10, last known info).
- Scenario: Goggles' {R} pays for Lightning Bolt; an opponent counters the Bolt with the copy trigger on the stack:
  the engine makes no copy, it should make one.
- Fix: copy from last known information (copySpell from the husk, with allowStale) for this trigger.

### Gap B (minor): Path of Ancestry reads the commander's *printed* creature types
- commanderCreatureTypes uses printedCharacteristics (dummies.ts:343). The ruling says the types are checked as the
  spell is cast, with whatever the commander has then. Changeling isn't applied anywhere in the engine
  (typeline.ts:59 `creatureTypes()` has no caller), so a changeling commander or spell never matches more than its
  printed types (unverified whether changeling is handled some other way).

## 6. mana-not-lost (Birgi, Savage Ventmaw, Klauth, Neheb, Sakiko, Grand Warlord Radha ...)

verdict: **correct**

Code: dummies.ts:183-193 (keepManaUntilEndOfTurn converts exactly what the same resolution added, up to what is
still in the pool), pool.ts:199-208 (clearPool keepTurnMana), turn.ts:228-256 (kept at every step end) and
turn.ts:342-357 (lost as the cleanup step ends, including after a cleanup with priority).
- CR 500.5 (mana empties as a step or phase ends; the task's "500.4" is the effect-expiry rule) and CR 514.2 (the
  "until end of turn" effect ends in cleanup, then the mana goes as cleanup ends): matches.
- Restrictions (Klauth "spend only on spells") and snow are kept (`{...kind, untilEndOfTurn: true}`); mana already
  in the pool of the same kind isn't converted beyond the added amount; other players' pools (Shizuko-style) are
  covered by the per-player manaAdded entries.
- Tests: mana_not_lost_real.test.ts (3 cases, pass).
- Not covered: "until end of combat, you don't lose this mana as steps end" (Avatar Roku, Fire Lord Ozai) isn't
  parsed as this dummy, so it isn't affected.

## Reproductions

Scratchpad test (not in the repo): /tmp/claude-0/-home-user-goldflyfishing/47acfcfa-993c-53d0-bd6f-a49534fa80b4/scratchpad/caverns.test.ts,
run with `cd engine && npx vitest run --config /tmp/claude-0/-home-user-goldflyfishing/47acfcfa-993c-53d0-bd6f-a49534fa80b4/scratchpad/vitest.config.mjs`,
using the parser's real IR (Gemstone Caverns, Mana Vault exported to the scratchpad's ir/ folder; Leyline of the Void,
Unwinding Clock from schema/fixtures). Both fail on the current branch:
- Caverns + Leyline: battlefield [Gemstone Caverns, Leyline of the Void], exile [Leyline of the Void].
- Unwinding Clock in P1's untap step: the tapped Clock untaps (control), the tapped Mana Vault stays tapped.

Repo tests run: test/rules/dummies_real, next_spell_rider_real, mana_spent_trigger_real, dummy_abilities,
mana_not_lost_real: 27/27 pass.

## Ranked findings

1. **begin-game-on-battlefield, bug (reproduced)**: the card Gemstone Caverns exiles can still begin the game on the
   battlefield if it is a Leyline later in the hand: one card in two zones. dummies.ts:137-153; skip husks with
   isLive / `card.zone !== Zone.HAND`.
2. **untap-during-others-untap-step, bug (reproduced)**: "doesn't untap during its controller's untap step" (Mana
   Vault, Grim Monolith, Basalt Monolith, Claustrophobia, Rust Tick) wrongly stops Seedborn Muse / Unwinding Clock in
   other players' untap steps (dummies.ts:90; Gatherer rulings say they untap). Drop the UNTAP_DURING_UNTAP_STEP check.
3. **next-spell-rider, gap**: SimpleAgent treats every all-dummy ability as doing nothing (ai/simple.ts:208-213), so
   Mistrise Village, Archway of Innovation, Wand of the Worldsoul, Dark Apostle and others are never activated in bot
   games (and Mother of Runes, out of scope).
4. **activation-cost-change, gap**: a conditional "costs {N} less ... if/during ..." (Esquire of the King, Starport
   Security, Hylda's Crown of Winter, Kami of Jealous Thirst) is nested in a CONDITIONAL and never applied
   (dummies.ts:107); Kami's "{4}{B} less" is read as 5 generic. Baru's "{X} less" has no amount. All are counted as
   implemented.
5. **mana-spent-trigger, gap**: Goggles / Wellspring copy nothing once the spell has left the stack (ruling: copy
   anyway, last known info).
6. **Minor**: Prophet of Kruphix's "creatures and lands" silently skipped (banned in Commander); Caverns always exiles
   the last card in hand; Path of Ancestry reads printed commander types (changeling unverified); channel activations
   log a spurious "unimplemented" entry at resolution; the backlog cites CR 106.12 for mana-spent riders (should be
   106.6/106.6a).
7. **mana-not-lost**: no issue found.

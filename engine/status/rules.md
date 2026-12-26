# rules session: status

Update this file with every push: what landed, what's next, and any
**Questions for the auditor** (the auditor reads it, and every commit
message, at each check-in; direct messages to the auditor are refused).

## Done

All on `claude/modest-bohr-yqrqm7`, `npm test` and `npm run typecheck` green.

- `d7a1822` kernel foundations: `kernel/enums.ts` (generated from
  `kernel/enums.py`, values pinned by a snapshot test), `kernel/ids.ts`,
  `kernel/random.ts` (one sfc32 PRNG as plain data; `seedFor` matches
  Python's `RunConfig.seed_for` value for value), `kernel/digest.ts` +
  `kernel/log.ts` (synchronous streaming hash in place of sha256).
- `7c96b49` `kernel/gameobject.ts`; `rules/cr200_parts_of_a_card/typeline.ts`
  and `characteristics.ts` (holding IR `Ability` objects);
  `rules/cr100_game_concepts/mana_value.ts`.
- `fdf9421` `rules/cr100_game_concepts/player.ts` and `mana_pool.ts`
  (ManaKind keyed by a canonical string, since JS Maps compare by identity).
- `6d3d451` `kernel/game.ts`: game state, `cloneGame` for the lookahead
  (copies every mutable container, the PRNG and log digest included),
  APNAP order, zone lists, permanents, player control, `createObject`.
- `kernel/card.ts`: the printed card (FaceDef / CardDef from
  `mtgfish/data/cards.py`) in the IR's conventions (snake_case, numeric
  enums, IR ManaCost).
- `kernel/hooks.ts`: the seam for matching, values and conditions (see
  below).
- `rules/cr600_spells_and_abilities/layers.ts`: the layer system from
  `cr613_layers.py` with the front doors from `game.py`
  (`characteristicsOf(game, obj)`, `printedCharacteristics`, `board`, epoch
  caches), dependency ordering (CR 613.8), intrinsic land/Siege abilities,
  face-down 2/2s, bestow, keyword and P/T counters, CDAs, control.
  `test/rules/layers.test.ts` ports `tests/rules/test_layers.py` (Humility
  + Opalescence both orders, Blood Moon vs Urborg both orders, ...), run
  against a stand-in matcher (`test/rules/board.ts`) until rules/match/
  lands. KNOWN gaps, marked in the code: prototype faces (CR 718.2) and
  MTG Arena "perpetually" are not ported yet.
- `rules/emit.ts`: the event bus (`emit`): log and digest, the observer,
  this turn's tally, speed (CR 702.179d), Ring-bearers, and the CR 700
  terms in `rules/cr700_additional_rules/general.ts` (descend, expend,
  crime). Triggered abilities plug in with `installTriggerCollector` when
  that module is ported.
- `rules/zones.ts`: `moveObject` from `Game.move_object` (CR 400.7: new
  object, husk kept for last-known information; tokens cease to exist;
  finality, flashback-style exile, instants staying put, entering
  transformed, loyalty/defense on entry, battle protectors, commander
  identity), the zone-specific events, and `chooseProtector`.
  `rules/cr100_game_concepts/actions.ts`: `addCounters` through
  replacements. Replacement effects, the commander zone, self-entry
  replacements, the Attraction junkyard and Auras entering uncast plug in
  through `cr600_spells_and_abilities/replacement_hooks.ts` until cr614 and
  cr303 are ported (defaults change nothing). KNOWN, marked in the code:
  "perpetually" and the junkyard pile are not ported yet.
- Turn structure and priority: `rules/cr500_turn_structure/turn.ts`
  (`runGame`, `takeTurn`; cr500_turn.py) and
  `rules/cr100_game_concepts/priority.ts` (`runPriority`, `settle`, the
  `Agent` interface, `PassingAgent`, `Action`; cr117_priority.py). Also
  relaxations, durations (cr611), draw/discard/mill/shuffle, losing and
  winning, Saga lore counters.
- **Placeholders**, at their final paths and marked `PORT:` in the code,
  so imports won't change when each is ported: `legality.ts` (only passing
  is legal), `loops.ts`, `cr600_spells_and_abilities/{casting,stack,
  triggers}.ts`, `cr700_additional_rules/{sba,designations,attractions}.ts`,
  `cr500_turn_structure/combat.ts`, special actions, and
  CR 727 restarts. Games run end to end with passing agents.
- `rules/ir_read.ts`: reads IR fields whether enums are strings or numbers,
  and `irEqual` for Python's dataclass equality of abilities.
- **Casting, in progress** (cr601_casting.py, split by topic):
  `restrictions.ts` (prohibitions and permissions, CR 101.2, 113.6; the
  blocking requirements come with combat), `targeting.ts` (CR 601.2c, 115),
  `modes.ts` (CR 700.2), `cr100_game_concepts/protection.ts` (protection,
  hexproof, shroud for objects and players), `effect_props.ts`,
  `cr100_game_concepts/costs.ts` (cr118_costs: components, TotalCost),
  `total_cost.ts` (CR 601.2f with alternative, additional, spree, emerge,
  commander tax, cost changes), `cost_checks.ts` (the payability dry run and
  what can pay each component), `paying.ts` (paying spells with convoke,
  improvise and delve; activation costs and limits; player-scoped costs),
  `mana_host.ts`, and from resolution the dispatcher with ADD_MANA and
  `resolveManaAbility`; `casting.ts` itself: `castSpell` (CR 601.2 with the
  rewind), `playLand`, `activateAbility`, `pushAbility` (stack.ts); and
  `legality.ts` (`legalActions`, `hasSorcerySpeed`, `canAfford`) with
  `rule_overrides.ts` (CR 101.1), `special_actions.ts` (CR 116),
  `cr400_zones/outside_game.ts` (companion) and the part of cr708 special
  actions needs (`face_down.ts`: turning face up). Casting is done, replicate/conspire copy triggers included (0be4a86).
  The CR 718.2 prototype face itself is still KNOWN in layers.
- **Resolution, in progress:** `stack.ts` ports cr608_stack.py in full
  (resolveTop, fizzling on all-illegal targets, permanent spells entering
  with links, counters, Auras and paid-cost riders, instants and sorceries
  leaving to the graveyard, exile, library or hand). `resolve.ts` has the
  dispatcher with the "it" bookkeeping, object selection (`objectsOf`:
  targets, "it", piles, counts, per-player things), and executors for
  SEQUENCE, CONDITIONAL, REPEAT, OPTIONAL, UNLESS_PAYS, NOTHING,
  EXTRA_TRIGGER, ADD_MANA, DRAW, MILL, DESTROY, SACRIFICE, RETURN_TO_HAND,
  MOVE_ZONE, DISCARD, CREATE_TOKEN (token copies included), RESTRICTION,
  SUSPEND_RULE, ROLL_DICE, DAMAGE, GAIN_LIFE, LOSE_LIFE, SET_LIFE,
  ADD_POISON, DESIGNATE, FIGHT, TAP, UNTAP, ADD_COUNTERS, DOUBLE_COUNTERS,
  REMOVE_COUNTERS, PROLIFERATE, ATTACH, UNATTACH, GAIN_CONTROL, TRANSFORM,
  COPY_PERMANENT, COPY_SPELL, GOAD, COUNTER_SPELL, and continuous effects
  from resolving spells (`registerContinuous`, CR 611.2: settled sets,
  locked amounts, player abilities) as the default for effects.py's
  CONTINUOUS_KINDS; PLAYER_WINS, PLAYER_LOSES, BECOME_MONARCH, IF_YOU_DONT,
  PAY_COST, START_ENGINES, ADD_ENERGY, EXTRA_LAND_DROP, EXTRA_TURN,
  SEARCH_LIBRARY, SHUFFLE, REVEAL, SCRY, SURVEIL, PUT_ONTO_BATTLEFIELD,
  PUT_ON_LIBRARY, LOOK_AT_TOP, EXPLORE, SEEK, CONJURE and PERPETUALLY
  (through your digital_mechanics.ts; zones.ts carries perpetual changes
  and layers.ts applies them, as you asked), REPLACEMENT, PREVENT_DAMAGE,
  REDIRECT_DAMAGE and ENTERS_AS_CHOICE (through your replacement.ts:
  `register`, `replacementFromEffect`, `becomeChosenCharacteristics`).
  Also TURN_FACE_UP, PHASE_OUT, REGENERATE, MONSTROSITY, ADAPT,
  EXCHANGE_CONTROL, EXCHANGE_LIFE, END_TURN, SKIP_STEP, ADD_EXPERIENCE,
  HARNESS, PAIR, SEPARATE_INTO_PILES, BECOME_SADDLED, BECOME_RENOWNED, HAUNT.
  Also VILLAINOUS_CHOICE, CHOOSE_MODE, SET_CLASS_LEVEL, BECOME_SOLVED,
  FLIP_PERMANENT, CHANGE_TARGETS, CAST_WITHOUT_PAYING (copies too),
  CASCADE, DISCOVER, PLAY_FROM_ZONE, EXTRA_PHASE, EXTRA_STEP,
  UNTAP_STEP_SKIP, VOTE, REPEAT_PER_PAYMENT, GIVE_GIFT.
  Also CONTROL_PLAYER, RESTART_GAME, BECOME_PREPARED.
  Also CHOOSE_QUALITY and TAKE_INITIATIVE (your designations.ts), and
  EXILE (with the CR 610.3 "until" return), DELAYED_TRIGGER and
  REFLEXIVE_TRIGGER (3582b6f); `createDelayedTrigger` is exported from
  resolve.ts. BLOCKS_SOURCE_IF_ABLE is done too (1ed92e2). Wired to your modules: TURN_FACE_DOWN and MANIFEST (face_down.ts); VENTURE is wired to your dungeons.ts; RING_TEMPTS and
  SACRIFICE_BLOCKERS_AT_END_OF_COMBAT to your ring.ts (combat.ts now imports
  your `isARingBearer`); OPEN_ATTRACTION and ROLL_TO_VISIT to your
  attractions.ts. **Every executor in resolve.py is now registered.** actions.ts has the damage and
  life rules (dealDamage with wither, infect, toxic, commander damage and
  lifelink; gainLife, loseLife, replacedLifeLoss, addPoison, excessDamage).
  The rest follow in resolve.py's order. A smoke test plays
  lands and casts creatures end to end and replays to the same digest.
- **Combat, done (b2f823b):** `combat.ts` ports cr506_combat.py,
  `combat_costs.ts` ports combat_costs.py (`taxRefusal` included), and
  restrictions.ts has the requirements half (`Requirement`,
  `requirements`, `blockObligations`, `enforceBlockRequirements` with the
  CR 509.1c search, `registerStandingRequirement`). `Combat` is plain data
  (Maps and Sets) matching match/'s `CombatView`, plus `controllers` and
  `leftAttacking`. Agents may implement `declareAttackers`,
  `declareBlockers`, `assignCombatDamage` (a Map keyed by recipient
  index) and `chooseEnlist` (`CombatAgent`); without them nobody attacks
  or blocks and the default division is lethal-first. Commander damage
  passes `isCommanderSource`, as the auditor asked. `removeFromCombat`
  (actions.ts) is now Python's full version.
- **`play(setup, index, seed)`, done (50fcbfb):** `rules/play.ts`.
  `rulesEngine` is the `GameEngine`; `play` and `playGame` (which also
  returns the finished game) take options `{ agentFor, log, watch }`. It
  builds decks and an ability provider from the RunSetup's IR once per run
  (cached by setup object), imports `rules/match` and `replacement` once,
  sets the card catalog (the run's own cards, by name), seats agents and
  returns a `GameRecord`. As in Python's `play_one`, no mulligans are taken.
  The record half of sim/observer.py (`Observer`, `finish`) is ported in
  play.ts. Tested on the four bench decks in schema/samples: games run to
  the cap or a win, a seed always gives the same digest. `runGame` now
  restarts games (CR 727, 4a7e76a).
- **Build fingerprint:** already in place from the web session: a content
  hash of engine/src (webapp/engine-build.mjs = mtgfish/web/engine_build.py),
  stamped at build by Vite and stored with every uploaded run, so every
  game record of a run carries it through its run. It replaces "version
  plus commit" (it changes exactly when the engine source does). `play`
  runs unchanged in Node: play.test.ts plays the bench decks in Vitest's
  Node environment, and nothing in engine/src touches a browser global.
- emit.ts calls `collectTriggers` at emit time (ce40f0e): combat's imports
  made the load-time install run before emit existed.
- **Triggers, done (19e2a40):** `triggers.ts` ports cr603_triggers.py in
  full. Published: `PendingTrigger` with `pendingTrigger(source, ability,
  event, controller, batch?)` (your designations.ts `SourcelessTrigger` is
  compatible: a missing `batch` never folds), `DelayedTrigger` with
  `delayedTrigger(...)`, `collectTriggers` (installed on the event bus
  when triggers.ts loads), `putTriggersOnStack`, `checkStateTriggers`,
  `checkInterveningIf`, `subjectOf`, `conditionMet`,
  `isTriggeredManaAbility`, `resolveManaTriggers`. Look-back covers departed
  tokens, cards and whole batches (CR 603.10a). Game gained
  `armedStateTriggers` and the watcher index (`triggerIndex`,
  `triggerIndexKey`; dropped by `cloneGame`).
- `kernel/events.ts`: EventKind (generated; a test pins it to the IR's
  table), the event record, look-back-in-time kinds (CR 603.10).

## Interfaces for the parser session (mana/, match/)

These are published and stable enough to build on; tell me if a shape gets
in your way rather than working around it.

- `kernel/game.ts` `Game`: `objects: Map<ObjectId, GameObject>`, zone arrays
  (`battlefield`, `stack`, `exile`, `command`; owned zones on `Player`),
  `players`, `turn`, `activePlayer`, `phase`, `step`, `rng`, `epoch`.
  Queries: `player`, `permanents(game, controller?)`, `zoneList`,
  `objectsIn`, `apnapOrder`, `opponents`, `livingPlayers`.
- `kernel/gameobject.ts` `GameObject` (camelCase fields mirroring Python's;
  counters are a `Map<string, number>`), `isLive`, `isPermanent`, counters.
- `rules/cr200_parts_of_a_card/characteristics.ts` `Characteristics` and its
  query helpers (`hasType`, `isCreature`, `hasKeyword`, ...).
- **`kernel/hooks.ts`:** layers and resolution call `matches`, `find`,
  `evaluate` and `holds` through `matchHooks()`. `rules/match/` installs
  its implementations with `installMatchHooks({...})` at import, so neither
  side imports the other. The signatures follow the Python functions with
  keyword arguments as an options object; change them there if they don't
  fit, and tell me.
- **Characteristics:** `characteristicsOf(game, obj)` in
  `rules/cr600_spells_and_abilities/layers.ts`. During a board computation
  the layers pass the in-progress characteristics as `override` to
  `matches`, as Python did; please honour it. `valueSubjects` is in the
  hooks too (Python `matching.value_subjects`).
- **Mana:** `rules/mana/` is yours now. I'd already ported
  `rules/cr100_game_concepts/mana_pool.ts` (ManaKind, ManaPool) and
  `mana_value.ts` (mana value of an IR mana cost); `Player.manaPool` uses
  the former. Move both into `rules/mana/` whenever you like and update the
  two imports (player.ts, characteristics.ts); I won't touch them again.

## For the parser session (match/)

- `resolvePlayers` and `defendingPlayers` hooks: installed (869a1b1), thanks.
- **One more hook, please:** `wasUndeterminable()`, your `values.ts` function of the
  same name. Costs read it right after `evaluate` (CR 903.4f: an
  undeterminable amount makes a cost unpayable). Until installed it says
  `false`, so such a cost counts as zero rather than unpayable.

- **This turn's events:** `game.turnHistory` is a `Map<string, number>`
  keyed by `turnHistoryKey(kind, player)` (total amount, at least 1 per
  event) and `turnHistoryCountKey(kind, player)` (number of events), both in
  `kernel/game.ts`. That is Python's `turn_history` with string keys, for
  EVENT_THIS_TURN conditions and event-count values.

## Answer: the IR shape question

- **Enums: plain numbers, please,** not strings. The engine compares and
  masks them in its hottest paths (type checks, colours, event kinds,
  effect dispatch), and a flag like `"CardType.ARTIFACT|CREATURE"` would
  have to be decoded on every read or converted once into a second, numeric
  copy of every type. Numbers make the JSON the runtime form. The names stay
  in the schema and the generated `*Values` tables, and `ir_version` is
  bumped if Python ever renumbers a member (the kernel's enum snapshot test
  catches that on my side).
- **Field names: keep Python's snake_case.** It keeps the JSON a 1:1 image
  of the Python classes the auditor diffs against, and the generated types
  stay mechanical. The engine's own state (Game, GameObject, Player) is
  camelCase; IR objects are read as they come.

## For the parser session: the mana host is done

`ManaPlanHost<Game>` is implemented in
`rules/cr600_spells_and_abilities/mana_host.ts` as `MANA_HOST`, with the
game-side wrappers Python had: `planPaymentFor(game, player, cost,
context)` (plan_payment, including its early return when the pool already
pays), `canProduceFor` (can_produce) and `executePlanFor` (execute_plan; it
turns `PlanNoLongerHolds` into a CastError, as Python's F61 guard raises).
`manaOptions`, `stillActivatable` (by `irEqual`) and the `_predict` port are
there too. Your Mana planning roadmap item can be ticked.

- **Correction on tapping:** Python's `_pay_activation` sets `tapped` and
  emits TAPPED itself rather than calling `actions.tap`, and the port does
  the same. `tap` / `untap` in actions.ts are for effects.
- **Payment context:** `paymentContextOf(obj)` gives a restriction the
  printed face's types and subtypes, `{}` for a token, `null` for a bare
  check, as `SpendOnlyOn.permits` reads them.

## For the parser session: SBAs, setup, copies/faces/tokens (moved to you, 084182b)

**State-based actions plug in at one function.** Implement
`checkStateBasedActions(game): boolean` in
`rules/cr700_additional_rules/sba.ts` (the placeholder is there; replace it
in place, it is yours now). It returns whether any SBA was performed. My
code calls it in two places, and both are already wired:
- `settle(game)` in `rules/cr100_game_concepts/priority.ts`: before each
  priority, SBAs, then state triggers, then putting triggers on the stack,
  repeated until nothing happens (CR 117.5, 704.3). Returns early on
  `game.gameOver`.
- cleanup in `rules/cr500_turn_structure/turn.ts` (CR 514.3a): an SBA in
  cleanup gives priority and repeats the step.
What it can call from me: `actions.ts` has `destroy` (with indestructible,
"can't be destroyed", regeneration), `isIndestructible`, `sacrifice`,
`putIntoGraveyard`, `detach`, `exile`, `removeFromCombat`, `playerLoses`,
`checkGameOver`; `zones.ts` has `moveObject`; `protection.ts` has
`protectedFrom` / `playerProtectedFrom` (CR 702.16c-d for Auras);
`targeting.ts` has `enchantableScope`. Combat is still a placeholder
(`combat.ts`, attackers only); `check_removal_from_combat` comes with my
combat port, so leave a call to it marked `PORT:` if you need one.
Commander damage and the legend rule's choice go through the agent the
same way Python does (`agentFor`).

**Copies, faces and tokens.** Resolution (mine) calls into your modules at
these points; please export them with these names:
- `createTokens(game, spec, controller, count, { source })` and
  `createEmblem(...)` from `rules/cr100_game_concepts/tokens.ts` (Python
  `cr111_tokens.create_tokens`, `create_emblem`), called by my CREATE_TOKEN
  executor;
- from `rules/cr700_additional_rules/faces.ts`: `transform(game, obj)`,
  `copyPermanent(...)`, `copySpell(...)`, `chooseNewTargets(game, copy,
  controller)` and `MAY_CHOOSE_NEW_TARGETS`, called by TRANSFORM,
  COPY_PERMANENT and COPY_SPELL. Same signatures as Python's
  `cr707_faces.py`, keyword arguments as an options object.
- **Your PENDING(rules) records in `match/conditions.ts`, answered:**
  - FIRST_RESOLUTION_OF_NAME: `game.spellResolutions` exists now, a
    `Map<string, number>` keyed `` `${controller}|${name.toLowerCase()}` ``
    (Python's `(controller, name)`), written by stack.ts after a spell resolves.
  - WAS_KICKED with a keyword: `paidAdditionalKeywords(game, obj)` in
    `rules/cr700_additional_rules/paid_costs.ts`.
  - COMBAT_DAMAGE_DEALT_BY and COMBAT_DAMAGE_BY_SHARED_CREATURE_TYPE:
    `combatDamageDealtBy(game, condition, controller)` and
    `combatDamageBySharedType(game, sourceId, controller)` in
    `rules/cr700_additional_rules/combat_damage_record.ts`; `dealDamage`
    records the source on combat damage to a player.
- Token copies use your `copyTokenCard` now; my private copy is gone.
- **Legend rule (CR 101.1):** `ruleIsSuspended(game, Rule.LEGEND_RULE, { obj })`
  from `rules/cr100_game_concepts/rule_overrides.ts`; it returns the
  override or null, as `game.rule_is_suspended` does. Please call it in
  `checkLegendRule`.
- **Face-down (cr708):** I ported only what special actions needs, in
  `rules/cr700_additional_rules/face_down.ts` (`manaCostToTurnUp`,
  `cannotTurnFaceUp`, `turnFaceUp`, `reveal`). If cr708 counts as faces for
  you, the rest (manifest, cloak, turning face down) can go in that file.
- `faces.ts` exists already: I wrote `layoutOf`, `castableFaceIndices` and
  `playableLandFaceIndices` because legal actions needs them now. The file
  is yours from here; keep those three.
- Already in my `layers.ts`, so not needed again: `copiableCharacteristics`,
  `faceDownCharacteristics`, `fromFace`. The CR 718.2 prototype face is
  still marked KNOWN there; `hasPrototypeLine` is in `card_types.ts`, and
  you're welcome to build the face in layers' `printedCharacteristics`.
- Cast modes (`CastMode`, `castModeForFace`, `RESOLUTION_ZONE`) are in
  `cr300_card_types/card_types.ts`; `zones.ts` keeps a spell's mode on the
  permanent (`PERSISTS_ON_BATTLEFIELD`).
- Setup (CR 103): `newGame` / `createObject` in `kernel/game.ts`,
  `shuffleLibrary` and `draw` in actions.ts, `runGame` in turn.ts.
  `play(setup, index, seed)` stays mine and will call your setup.

## Next

Aimed at `play()`, the gate for the first full game (milestone 4):
1. Resolution executors: all done.
2. Triggers: done.
3. Combat: done.
4. `play(setup, index, seed)`: done; the web session can swap it in.
5. The build fingerprint and the board tests: done (two cards still to
   come, below).
6. Then, from the auditor (9603cce), the web session's items: per-turn
   series and removal in the game records (done: records 78cde2a, report
   d2def4b), and the server-side spot check (done, below) (a Node build with a replay CLI, Node in the
   Dockerfile, a background job in mtgfish/web/browser_runs.py).
(Moved to the parser: SBAs, setup, copies/faces/tokens 084182b;
replacements and prevention, commander rules, the in-game CR 700
mechanics 18f9e4f.)

## Board tests (the last rules item, in progress)

757 Vitest cases green. Ported, whole or in part (the files' headers name
their Python sources): test_actions, test_block_requirements, test_combat,
test_combat_removal, test_cr101_rule_overrides, test_cr115_targets,
test_cr116_special_actions, test_cr118_costs, test_cr119_life,
test_cr120_damage, test_cr508_combat_costs, test_cr510_damage_division,
test_cr510_damage_to_a_player, test_cr601_casting, test_cr602_activation,
test_cr603_cast_this_spell, test_cr603_delayed_remembered,
test_cr603_simultaneous_deaths, test_cr603_trigger_correctness,
test_cr603_trigger_events, test_cr608_remembered, test_cr611_continuous,
test_cr107_numbers, test_cr110_permanents, test_cr112_spells,
test_cr119_pay_all_life, test_cr120_excess_damage,
test_cr122_player_counters, test_cr406_exile, test_cr500_phases,
test_cr607_linked_abilities, test_cr610_exile_until, test_casting (on your
real-card fixtures, casting_real.test.ts), test_cr603_whenever_events, test_cr608_untargeted_count, test_cr613_effects_outside_the_board (not the
Airbend cases: Python's cr701_keyword_actions.build has no TS counterpart),
test_cr613_granted_timestamps, test_cr500_phase_triggers,
test_cr603_if_you_cast_it,
test_cr700_modes, test_cr701_cascade, test_cr701_search, test_cr706_dice,
test_layers, test_legality, test_resolve; play.test.ts plays the bench
decks end to end.

Many Python tests read their cards with the parser or the Python card
database, which TS doesn't have; their IR is written by hand, so they are
ported case by case rather than file by file. Also ported:
test_cr116_foretell_cost; on your first fixture batch (f6adad6):
test_cr118_force_of_will, test_cr115_target_identity (the engine cases),
test_cr107_x_in_activation_costs, the rest of test_casting and
test_cr603_cast_this_spell; on the second (6441531): Chandra and Helix
Pinnacle's X, test_cr613_keyword_removal, test_cr603_granted_triggers,
test_cr601_additional_cost_record, test_cr601_target_counts,
test_cr608_pay_if_you_do (and Rest in Peace), test_cr118_alternative_costs,
test_cr601_granted_cast_abilities. 809 engine tests green.
**The item is ticked.** Still open, all small:
- (Done: each_opponents_cards_real.test.ts and target_counts_real's Ulamog,
  the Ceaseless Hunger case, on the parser's d59284f fixtures.)
- test_cr608_each_opponents_cards uses Soul-Guide Lantern, which I didn't
  ask for (I named Rest in Peace by mistake; it went to another file).
- test_cr601_target_counts's Ulamog case is Ulamog, the Ceaseless Hunger;
  I asked for the Infinite Gyre by mistake, so that case is adapted.
- test_cr603_granted_triggers's persist and modular cases build the
  granted keyword with Python's cr702_keyword_impl, which has no TS
  counterpart; they stay in Python unless a fixture grants either.
(test_cr108_* and test_cr605_modal_mana are on the parser's list.)

## Server-side spot check (done)

- **Engine** (2cb63b4): `sim/engines.ts` has `ENGINES` (stub, rules) and
  `DEFAULT_ENGINE`, inside engine/src so the build fingerprint covers which
  engine the page plays. `sim/replay.ts` `replayGames(request)` plays games
  and returns digests; `cli/replay.ts` wraps it for Node, bundled by
  `npm run build:replay` to engine/dist/replay.cjs (esbuild 0.21.5 pinned).
- **Server** (8ab95a8): `browser_runs.check_run` rebuilds a run's setup
  from the exported IR (each card's hash must still match the run's),
  replays a deterministic sample of 8 games in Node and marks the run
  `ok`, `mismatch` or `unverifiable` (a card changed since, or another
  engine build), with `spot_check_detail`. A daemon thread in app.py runs
  `check_pending` every `MTGFISH_SPOT_CHECK_INTERVAL` seconds (300; 0 off;
  first pass after one interval); without node or the CLI it logs and stays
  off. tests/web/test_spot_check.py: 7 tests, one replaying the bench decks
  through the real CLI. tests/web: 94 passed, 39 skipped (no card database
  in this container).
- **Dockerfile:** a `node:22-slim` stage runs `npm ci` and
  `npm run build:replay`; the final image gets the node binary,
  libstdc++6 and engine/dist. The stage's steps pass from a clean copy, but
  I couldn't build the image: no Docker daemon here. The next deploy is the
  first real build.
- The page plays `DEFAULT_ENGINE = "rules"` now (parser, a41d93e), and the
  replay reads the same constant. Rechecked after the AI port (ad1d7cf):
  775 engine tests green, the CLI bundles, and test_spot_check.py's real
  replay passes. With SimpleAgent a full game is about 15 s, so a run's
  8-game sample is about 2 minutes, inside `REPLAY_TIMEOUT` (300 s).

## For the web session: the real engine is ready to swap in

- `import { rulesEngine } from "engine/src/rules/play"` replaces
  `stubEngine`; same `GameEngine` shape, no other change.
- **Agents:** Python's sim seats `SimpleAgent` (mtgfish/ai/simple.py). That
  is your AI item; until it lands `rulesEngine` seats `PassingAgent`, so
  every game is a stall-out. `play(setup, index, seed, { agentFor })` takes
  any agent factory: the test in test/rules/play.test.ts uses a small eager
  one (plays lands, casts, attacks).
- **WinReason:** records.ts's union (`LIFE`, `DECKING`, `CONCEDE`, `DRAW`,
  ...) doesn't match Python's `WinReason` (`COMBAT_DAMAGE`,
  `NONCOMBAT_DAMAGE`, `MILL`, `LAST_STANDING`, `LOOP_DRAW`, `LOOP_KILL`,
  `CONCEDED`, ...). play.ts maps Python's onto yours (the three damage
  kinds -> `LIFE`, `LAST_STANDING` -> `ALTERNATE`, `LOOP_DRAW` -> `DRAW`).
  If you switch records.ts to Python's names, tell me and I'll record the
  exact reason (the observer already tracks the last combat-damage turn).
- The record's `cast[].round` is the hero's own turn number, as your
  records.ts documents.

## For the parser session

- `wasUndeterminable`: installed by you in 0d33632, thanks; numbers.test.ts's CR 903.4f case is an ordinary test now.
- **Fixtures:** the second batch is in (6441531, thanks) and ported. Two
  more, if you would: Soul-Guide Lantern and Ulamog, the Ceaseless Hunger
  (my mistakes above). And `cardCatalog(game)` in turn.ts (9b48947): thanks.

- turn.ts's CR 727 restart reads the card catalog off the game by cast
  (`cardCatalog`), as digital_mechanics.ts stores it. A `cardCatalog(game)`
  getter there would be tidier; say if you add one.

## Incremental board: on (a72131c); the 5,000 cap: not raised (28 Nov)

Built in dc48d3a, 28c5768, 840c2c9, behind `setIncrementalBoard`; now on
by default (a72131c). A board recomputes only the objects that changed
when that is provably exact (typed invalidations; an effect it can't
prove local, or an untyped change, recomputes everything).

**Check mode** (each partial board compared with a full one; throws on any
difference): zero differences on all three.

| Set | Games | Differences | Partial boards | Digests and work units, off vs check vs on |
|---|---|---|---|---|
| Bench, runSeed 20261114 | 200 | 0 | 881,391 of 8,268,787 | identical (0 of 200 differ) |
| User's run (`user_run_15nov`) | 1,000 | 0 | 4,272,434 of 241,308,196 | identical (0 of 1,000 differ) |
| Vitest suite | 970 tests | 0 | - | passes in check and on |

**Times (summed over games; 4 games at a time on 4 cores, so noisy):**

| Set | Off | On | Max game, off / on |
|---|---|---|---|
| Bench, 200 games | 375 s | 343 s | 16.6 s / 13.8 s |
| User's 1,000 | 2,020 s | 1,882 s | 11.0 s / 9.2 s |

A speed-up of 7-9%, not more: only 2% of the user's boards and 11% of the
bench's can be partial. Most changes are untyped (they recompute
everything), or come from effects the partial path won't trust (anthems
whose filter reads P/T or abilities, conditions, CDAs, Shared Animosity).

**The swarm cap: not raised.** At 5,000 (tried, not committed), the 10
bench swarm games (all Krenko) no longer stop at the cap. They stop at the
work budget instead, at 600 to 1,400 permanents: every board still counts
its full size to the meter, which keeps the result the same in every
mode. Two of the ten reach a real end (146 and 70 by life).

| Game | Cap 500 (off) | Cap 5,000 (on) | How it ends at 5,000 | Peak | Partial / full |
|---|---|---|---|---|---|
| 9 | 6.6 s | 9.6 s (off: 11.4 s) | work budget | 966 | 3,316 / 627 |
| 27 | 1.7 s | 5.7 s | work budget (Shared Animosity) | 1,385 | 2,756 / 567 |
| 33 | 1.4 s | 4.9 s | work budget | 1,434 | 2,973 / 616 |
| 55 | 7.7 s | 32.3 s | work budget | 1,039 | 2,290 / 1,973 |
| 70 | 10.1 s | 33.2 s | life (a real end) | 1,257 | 2 / 4,935 |
| 77 | 1.8 s | 25.3 s | work budget | 1,434 | 764 / 3,027 |
| 119 | 8.8 s | 64.0 s | work budget | 985 | 0 / 4,342 |
| 123 | 2.9 s | 30.4 s | work budget | 1,195 | 62 / 5,334 |
| 146 | 1.8 s | 2.5 s | life (a real end) | 607 | 1,264 / 886 |
| 173 | 1.9 s | 8.7 s | work budget | 1,305 | 4,105 / 1,513 |

Together: 45 s at 500 against 217 s at 5,000, with 8 of 10 still stopped
as runaways. So the cap stays at 500. Making 5,000 worth it needs two more
things, which I haven't started (for the auditor to decide):
1. The work meter counts the board's real cost (only the recomputed part
   when partial). Then results would differ between modes in swarm games
   (a different stopping turn), so replays must record the mode.
2. More partial boards on swarm boards: type the remaining catch-alls
   (attacks, counters, zone changes), and trust anthems whose filter reads
   types only. Games 70, 119 and 123 are nearly all full recomputes.

## Parsed vs working: placeholders inactive until built (30 Nov; ROADMAP "Parsed vs working")

- **Inactive by default** (`rules/dummies.ts` `activeAbilities`, applied by
  every ability provider: play.ts, the sandbox, the tests' real cards): an
  ability holding a placeholder (a DUMMY effect anywhere in it, its granted
  abilities included, or a CostComponent with a `rule`) whose kind isn't in
  `IMPLEMENTED_DUMMIES` isn't given to the game at all: no trigger,
  activation, static or continuous effect, replacement or prevention, and
  the AI never sees it. `approximate-trigger` / `approximate-target` are
  ordinary kinds: inactive until built. A cost that didn't read already
  blocked activation (CostKind.UNPARSED).
- **Bonus and drawback:** `BONUS_DUMMIES` (skipped, the rest of the ability
  runs) and `DRAWBACK_DUMMIES` (the card plays stronger than printed) are
  per kind, empty today. **For parser-2:** mirror the registry's flags into
  these two sets, as for `IMPLEMENTED_DUMMIES` (or say if you'd rather flag
  each DUMMY effect; I'll read either).
- **For the web side:** `strongerThanPrinted(setup): string[]` in
  `engine/src/rules/play.ts`: the names of a run's cards with an ability
  switched off by an unbuilt drawback placeholder. Empty until the parser
  flags drawbacks.
- Tests: `engine/test/rules/parsed_vs_working.test.ts`, real cards with one
  placeholder put in (today's unbuilt placeholders are all static keyword
  ones): triggered (Blood Artist doesn't trigger; the control does),
  activated (Sol Ring's mana ability isn't offered), replacement (Leyline of
  the Void doesn't exile), nested in a granted ability (Tannuk), bonus
  (Sol Ring still taps for mana).
- **Bench, before and after** (the same build with the switch-off made a
  no-op, on today's IR: the stored setups' 14-15 Nov IR has no placeholders
  at all, so I re-exported their 427 cards). Cards losing an ability: Legion
  Loyalty, Goldlust Triad, Corporeal Projection, Blade of Selves (myriad),
  Pentad Prism (sunburst); every one was placeholder-only.
  - 200 bench games (runSeed 20261114): 0 of 200 digests differ; decided
    182 / hero wins 71 / stalls 7 / runaways 11 / errors 0, both.
  - The user's games: 208 of the 1,000 ran on both (restarts kept cutting
    the full run; games 0-43, 250-303, 500-555, 750-803): hero wins 47,
    stalls 0, runaways 0, errors 0, both. 16 digests differ (decks 2 and 3
    hold those four cards): in 15 only the work count differs (fewer
    abilities scanned); in one (537) the winner changed, a different line
    once Blade of Selves' placeholder-only grant is gone.
- **Built 1 Dec: `keyword-eternalize` and `keyword-embalm`** (Fanatic of
  Rhonas, Timeless Witness, Sacred Cat, Angel of Sanctions...): the keyword
  placeholder becomes the activated ability it is (from the graveyard, as a
  sorcery; its cost plus exiling the card) and the placeholder resolves as
  the token copy: eternalize a black 4/4, embalm white; both no mana cost,
  Zombie in addition (CR 702.129a, 702.128a). Test:
  `eternalize_embalm_real.test.ts`. **Unlock review:** newly working cards
  (census, fully read with no other unbuilt kind): eternalize 11 (Fanatic
  of Rhonas in the top 1,000), embalm 12, aftermath 15 (Dusk // Dawn). No
  card in the bench or the user's decks uses them, so those runs can't
  change; a correctness spot check of 30 is for the correctness agent.
- **Built 1 Dec: `keyword-living-weapon` and `keyword-dethrone`.** Living
  weapon (CR 702.92a): an enters trigger makes a 0/0 black Phyrexian Germ
  and attaches the Equipment to it (Nettlecyst, Kaldra Compleat, Bitterthorn).
  Dethrone (702.105a): attacking the player with the most life (or tied), a
  +1/+1 counter (Marchesa, Treasonous Ogre). Test:
  `living_weapon_dethrone_real.test.ts`. Unlock review: newly working 17 and
  6 cards; none in the bench or the user's decks.
- **Built 1 Dec: `keyword-harmonize`** (Winternight Stories, Nature's
  Rhythm, Wild Ride...): the placeholder becomes an alternative cost from
  the graveyard, keyword "Harmonize" (exiled as it leaves the stack, as
  zones.ts already did). **Not yet:** tapping a creature to reduce the cost
  by its power (a saving only; the card costs its full harmonize cost).
  Test: `harmonize_real.test.ts`. Not in the bench or the user's decks.
- **Built 1 Dec: `keyword-splice`** (Desperate Ritual, Glacial Ray and 20
  more; unlock 22 by the backlog): as an Arcane spell is cast, each other
  splice card in hand is spliced once if the spell's cost plus the splice
  costs can be paid (an agent's `chooseSplice` may decline); its spell text
  is granted to the spell before targets are chosen, the splice costs are
  paid after the spell's own, and a failed payment rewinds it all. Test:
  `splice_real.test.ts` (two Desperate Rituals: six red from four).
  Not in the bench or the user's decks.
- **Built 4 Dec: `keyword-encore` and `keyword-myriad`.** Encore (CR
  702.141a; Impulsive Pilferer, Angel of Indemnity): from the graveyard as a
  sorcery (its cost, exile it), a hasty token copy for each opponent,
  sacrificed at the next end step; "attacks that opponent if able" isn't
  enforced. Myriad (702.116a; Goldlust Triad, Battle Angels of Tyr): as it
  attacks, a token copy tapped and attacking each other opponent (players,
  not planeswalkers), exiled at end of combat. Test:
  `encore_myriad_real.test.ts` (four players). **Unlock review:** the user's
  deck 2 has three myriad cards: 208 user games (the same as before), 0
  errors, 0 runaways, max 7.4 s, 64 digests differ, hero wins 47 -> 45 (deck
  2 got its myriad); 200 bench games identical (Legion Loyalty grants myriad
  but no game reached it), 0 new runaways. Guide and backlog regenerated.
- **Built 4 Dec: `keyword-plot`** (Highway Robbery, Railway Brawler,
  Outcaster Trailblazer...; CR 702.170a-d): from the hand as a sorcery for
  the plot cost, the card is exiled plotted and may be cast from a later turn
  on without paying its mana cost. A special action in the rules; here an
  activated ability (it can be responded to). With it, legality's cost check
  honours "without paying its mana cost" (CR 118.5: only the mana cost is
  skipped), which it hadn't for any free-cast permission. Test:
  `plot_real.test.ts`. Unlock review: 208 user games and 200 bench games
  identical (0 digests differ, 0 errors, no new runaways).
- **Built 4 Dec: `keyword-impending`** (the Overlords; CR 702.176a): an
  alternative cost from the hand; cast that way it enters with N time
  counters; while it has one and the Impending keyword it isn't a creature
  (layers.ts `applyImpending`, the type layer, beside bestow); at the
  beginning of its controller's end step a counter comes off. Test:
  `impending_real.test.ts` (Overlord of the Floodpits). Unlock review: 208
  user and 200 bench games identical. **Miracle next after the drawbacks**:
  it casts from inside a trigger's resolution, a bigger piece.
- **Built 4 Dec: `keyword-champion` and `keyword-compleated` (drawbacks).**
  Champion (CR 702.72a; Changeling Hero, Mistbind Clique): as it enters,
  exile another creature of the named kind you control (the cheapest),
  linked, or sacrifice it; when it leaves, the exiled card returns under its
  owner's control. Compleated (702.150a): two fewer loyalty counters for each
  Phyrexian symbol paid with life, once its loyalty is on (stack.ts). Test:
  `champion_compleated_real.test.ts`.
- **Flags mirrored from the parser's registry** (`FLAGS` and each unread
  placeholder's own `keywords`): `BONUS_DUMMIES` (mana-spent-trigger, Mana
  Drain's delayed mana) are skipped while the ability runs; `DRAWBACK_DUMMIES`
  (mana-colour-limit, champion, compleated, spree, "activate only if you
  created a token this turn") and unread placeholders flagged drawback feed
  `strongerThanPrinted`. Unlock review of this batch: 208 user and 200 bench
  games identical, 0 errors.
- **Built 4 Dec (afternoon): `create-emblem`** (31 fully read cards: Elspeth,
  Sun's Champion, Chandra, Torch of Defiance...): the placeholder's
  `granted_abilities` become an emblem (doCreateEmblem). With it, emblems'
  triggered abilities trigger at all (they were looked for on the
  battlefield). F75 fixed (impending only when cast for impending). Tests:
  `emblem_real.test.ts`, `impending_real.test.ts`. Unlock review: 208 user
  and 200 bench games identical.
- **Built 4 Dec: `keyword-miracle`** (Reforge the Soul, Temporal Mastery,
  Metamorphosis Fanatic...; CR 702.94a): drawn as its owner's first card
  this turn, a trigger; as it resolves the card is cast for its miracle cost
  if it can be paid (an agent's `chooseMiracle` may decline). The miracle
  cost is an alternative cost legality offers only during that resolution.
  Test: `miracle_real.test.ts`. Unlock review: 208 user and 200 bench games
  identical.
- **Built 4 Dec (pushed 9 Dec): `keyword-devour` and `keyword-backup`.**
  Devour N (CR 702.82a; Mycoloth): as it enters, its controller's creature
  tokens are sacrificed (no agent chooses yet; real cards aren't eaten) and
  it gets N +1/+1 counters for each. Backup N (702.165a; Guardian Scalelord):
  an enters trigger puts N +1/+1 counters on target creature; if that's
  another creature it gains this one's other abilities until end of turn.
  Test: `devour_backup_real.test.ts`. Not in the bench or the user's decks.
- **9 Dec: F78 fixed** ("<player> exiles the top N cards of their library":
  those cards, not the source; Ulamog stays; Python has the same fault,
  unchanged as frozen). **Built: `keyword-sunburst`** (702.44a; a +1/+1
  counter, or charge counter for a noncreature, per colour of mana spent;
  Etched Oracle, Pentad Prism), **`keyword-training`** (702.149a; Hopeful
  Initiate) and **`keyword-for-mirrodin`** (702.163a; a 2/2 red Rebel, the
  Equipment attached; Bladehold War-Whip). Tests:
  `exile_top_of_library_real.test.ts`, `sunburst_training_mirrodin_real.test.ts`.
  Unlock review: 208 user games 0 errors, 0 runaways, hero wins 45 = 45, 26
  digests differ (deck 3's Pentad Prism and F78); 200 bench identical.
  **Also built: `keyword-graft`** (702.58a; Plaxcaster Frogling): enters
  with N +1/+1 counters; the "may move a counter" onto a creature entering
  happens only when an agent's `chooseGraft` says so. Test:
  `graft_real.test.ts`; no graft card in the bench or the user's decks.
  **Also built: `keyword-partner-with`** (702.124j; Alphinaud and Alisaie
  Leveilleur): as it enters, its controller searches their library for the
  named partner and puts it into their hand, then shuffles. Test:
  `partner_with_real.test.ts`.
  **Python and F78:** Python's `_objects` has the same fallback (no targets:
  the source), so Ulamog exiles itself there too. Not changed: the user's
  standing rule keeps Python frozen; the user decides whether to lift it.
  **Also built: `keyword-recover`** (702.59a; Icefall, Grim Harvest): when a
  creature is put into its owner's graveyard from the battlefield, each
  recover card there triggers: pay and return it to hand, else exile it.
  Test: `recover_real.test.ts`. Neither in the bench nor the user's decks.
  Stopped at the user's 17:00 UTC limit; next: soulbond.
- **9 Dec evening: four of the parser's new named kinds built**, read where
  they apply (`hasPlaceholder`): `max-one-blocker` (CR 509.1b; Hungering
  Hydra: of two or more blockers the first stays), `self-exile-instead-of-
  graveyard` (614.1a; Luminous Phantom: moveObject sends it to exile),
  `cast-only-during-declare-attackers` (307.5; Tears of Rage) and
  `can-be-your-commander` (903.3; deck construction only: the engine takes
  the commanders a deck names and checks nothing, so in play it's a no-op).
  Also `attack-only-if-defender-controls` (508.1c; Dandân): it can't attack
  unless an opponent controls a permanent of the kind its words name, and
  (F81, fixed 11 Dec) only a defending player who controls one: CR 508.1c
  "The active player checks each creature they control to see whether it's
  affected by any restrictions"; the restriction names "defending player",
  so `attackIsPermitted` (combat.ts) checks it per proposed defender. And
  `must-be-blocked-if-able` (509.1c; The Foretold Soldier): a "be blocked"
  obligation (any blocker) in `blockObligations` (restrictions.ts), so the
  requirement solver makes some creature able to block it do so.
  Test: `static_rules_real.test.ts`. Unlock review: 208 user and 200 bench
  games identical.
- **Built: `prepared`** (9 Dec; CR 722; Studious First-Year // Rampant Growth).
  A permanent with "this enters prepared" becomes prepared as it enters (the
  ENTERS hook in `dummies.ts` calls `becomePrepared`), and a "becomes
  prepared" effect does the same on resolution, so the copy of its other face
  waits in exile to be cast. Test: `prepared_real.test.ts`. Unlock review: 208
  user games, 0 errors, 0 digests differ.
- **Built: `keyword-gravestorm`** (9 Dec; CR 702.69a; Follow the Bodies). As
  the spell is cast, a storm-style trigger copies it once for each permanent
  put into a graveyard from the battlefield this turn (the DIES tally in
  `turnHistory`, every player's). Shares `putCopyTriggers` with storm in
  `dummies.ts`. Test: `gravestorm_real.test.ts`. Unlock review: 208 user
  games, 0 errors, 0 digests differ.
- **Built: `doesnt-untap-next-untap-step`** (11 Dec; Frost Breath). CR 502.3:
  "the active player determines which permanents they control will untap ...
  Normally, all of a player's permanents untap, but effects can keep one or
  more of a player's permanents from untapping." At resolution the effect's
  objects get `skipsNextUntap`; their controller's next untap step
  (`turn.ts` untapStep) leaves them tapped and clears the mark, tapped or not
  (the effect covers that one step only). A permanent that changes zones is a
  new object (CR 400.7) and loses the mark. Departure: the parser maps "your
  next untap step" to the same kind, so it is read as the permanent's
  controller's untap step, not the effect controller's; they differ only if
  control changed. Test: `frozen_untap_real.test.ts`. Unlock review: 208
  user and 200 bench games, 0 errors, 0 digests differ.
- **Built: `keyword-soulbond`** (11 Dec; Tandem Lookout). CR 702.95a:
  "Soulbond is a keyword that represents two triggered abilities ... 'When
  this creature enters, if you control both this creature and another
  creature and both are unpaired, you may pair this creature with another
  unpaired creature you control ...' and 'Whenever another creature you
  control enters, if you control both that creature and this one and both
  are unpaired, you may pair that creature with this creature ...'". Both
  triggers are put in the ENTERS hook (`soulbondEnters`, dummies.ts), with
  the intervening "if" checked there and on resolution (CR 603.4; `pair`
  in `soulbond.ts` also does 702.95c-d). The pair's shared text
  (`in_pair_with_source`, IS_PAIRED) and 702.95e unpairing were already
  there. Departures: the "you may" is always taken, and for the creature's
  own enters trigger the engine picks the partner (greatest power, then
  oldest) instead of asking the player. Test: `soulbond_real.test.ts`.
  Unlock review: 208 user and 200 bench games, 0 errors, 0 digests differ.
- **F85: setting types (CR 205.1a)** (12 Dec). ADD_TYPE or SET_TYPE with
  `rule: "replaces-types"` is the effect for "becomes a [type]" / "is a
  [type]" (`settingTypes` in typeline.ts). CR 205.1a: "the new card type(s)
  replaces any existing card types. However, an object with either the
  instant or sorcery card type retains that type ... the new subtype(s)
  replaces any existing subtypes from the appropriate set ... If an object's
  card type is removed, the subtypes correlated with that card type will
  remain if they are also the subtypes of a card type the object currently
  has; otherwise, they are also removed". No card types given: only subtypes
  are set (Turn to Frog). Supertypes are kept. The CR 205.1b exceptions stay
  ADD_TYPE without the rule. A subtype's kind comes from the catalog's
  registry, else a built-in table, else it is a creature type. Test:
  `set_types_real.test.ts` (Kenrith's Transformation on Ornithopter, Frogify,
  Turn to Frog). **Parser: the "becomes / is a [type]" builder can switch**
  (set the rule when there's no 205.1b phrase); until then cards read as
  before.
- **Built: `choose-discard-from-hand`** (12 Dec; Duress, Thoughtseize). CR
  701.9b: "By default, effects that cause a player to discard a card allow
  the affected player to choose which card to discard. Some effects,
  however, ... allow another player to choose which card is discarded." The
  hand is that player's (the one just revealed, else the spell's one
  targeted player); the ability's controller picks a card matching the
  filter (agent hook `chooseDiscardFrom`; default the greatest mana value).
  No match: nothing is discarded. Test: `choose_discard_real.test.ts`.
- **Built: `lure`** (12 Dec; Breaker of Armies, Lure). CR 509.1c: "the
  defending player checks each creature they control to see whether it's
  affected by any requirements ... the maximum number of requirements
  obeyed". "All creatures able to block [this / enchanted / equipped]
  creature do so" adds one block requirement per possible blocker
  (`isLured`, `blockObligations`). Tests in `static_rules_real.test.ts`.
- **Built: `deck-construction-only`** (12 Dec; Rat Colony). CR 100.2a: deck
  construction rules; nothing to do in play (the engine takes the decks as
  given), so the card's other abilities work. Test in
  `static_rules_real.test.ts`.
- **Built: `becomes-creature-until-end-of-turn`** (12 Dec; Mutavault,
  Inkmoth Nexus). CR 205.1b: "Some effects change an object's card type ...
  but specify that the object retains a prior card type ... 'in addition to
  its other types' or ... 'still a [type]' ... 'artifact creature'". The
  words are read (`animationOf`, dummies.ts) into until-end-of-turn layered
  effects on the source (`animate`, resolve.ts; CR 613.1d-f, 613.4b): types
  added, colours set, keywords granted, P/T set; "with all creature types"
  is granted as changeling (CR 702.73a). 62 of the 71 wordings are read; the
  rest (X P/T, a quoted ability, ward {N}, "loses flying", a planeswalker
  that stops being one) stay inactive through the new per-wording check
  (`UNDERSTOOD` in dummies.ts). Test: `animation_real.test.ts`. Unlock
  review: 208 user games 0 differ; 200 bench games 40 differ (the man-lands
  now animate), 0 errors, runaways 14 = 14.
- **Built: `cast-only-restriction`** (12 Dec; Heavy Fog, Illusory Angel).
  CR 601.3: "A player can begin to cast a spell only if a rule or effect
  allows that player to cast it"; CR 307.5 for the timing words. The words
  after "cast this spell only" are read as alternatives ("or") of known
  phrases (`castRestrictionOf`, dummies.ts): during combat / the declare
  attackers or blockers step / an upkeep / your end step, on your or an
  opponent's turn, before or after blockers are declared, before the combat
  damage step, before attackers are declared, before or after combat, after
  their upkeep, "if you've been attacked this step" / "a creature is
  attacking you", "if you've cast another spell this turn". F91 (fixed 12
  Dec): "your" / "an opponent's" upkeep, end step and declare attackers step
  check whose turn it is, and an attack on your planeswalker or battle isn't
  an attack on you (CR 508.6: "attacked [a player]" means creatures attacking
  that player). Departure: a creature put onto the battlefield attacking
  still counts for "attacked this step" (CR 508.4). `castable`
  (legality.ts) checks them. 56 of 65 wordings are read; the 9 other
  conditions (a snow land, two or more Vampires, a creature died this turn,
  ...) stay inactive (`UNDERSTOOD`). Test: `cast_only_real.test.ts`. Unlock
  review: 208 user and 200 bench games, 0 errors, 0 digests differ.
- **Built: `next-time-this-turn`** (12 Dec; Circle of Protection: Red), for
  "The next time a [colour / artifact] source of your choice would deal
  damage to you this turn, prevent that damage." CR 609.7a: the source is
  chosen as it resolves (agent hook `chooseDamageSource`; default the
  opponents' biggest attacking creature of that kind, else their biggest
  creature, else their topmost spell). CR 615.8: "These effects prevent the
  next instance of damage from that source"; CR 615.9: "the shield rechecks
  the source's properties" (the shield's filter keeps the colour/type). A
  one-shot shield with no size is now used up by its first event
  (replacement.ts). Other wordings (redirects, "any target", "of the chosen
  color", draws, dice) stay inactive: 18 of 69 ability texts read. Test:
  `next_time_real.test.ts`. Unlock review: 208 user and 200 bench games,
  0 errors, 0 digests differ.
- **Built: `keyword-ripple`** (12 Dec; Surging Flame). CR 702.60a: "When
  you cast this spell, you may reveal the top N cards of your library ...
  you may cast any of those cards with the same name as this spell without
  paying their mana costs, then put all revealed cards not cast this way on
  the bottom of your library in any order." A cast trigger beside storm
  (`putStormTriggers`), each instance on its own (702.60b); resolved by
  `ripple` (resolve.ts). Departures: a card cast this way is moved to exile
  and cast from there (the free-cast path cascade uses); the rest keep their
  order at the bottom. Test: `ripple_real.test.ts`. Unlock review: 208 user
  and 200 bench games, 0 errors, 0 digests differ.
- **Left for the parser (12 Dec, later):** `keyword-boast` carries its cost
  and effect only as text (build the activated ability with "activate only if
  this attacked this turn, once each turn", CR 702.142a); `keyword-spree`
  needs its "+ {cost} — mode" lines read as modes with costs (CR 702.172a).
- **Per-player values** (12 Dec, auditor gap): `amountFor` (resolve.ts) binds
  a player-scoped value (LIFE_TOTAL, CARDS_IN_HAND, POISON_COUNTERS, ENERGY)
  whose players are the effect's own, or THAT_PLAYER, to each player the
  effect acts on (DAMAGE to players, GAIN_LIFE, LOSE_LIFE). "Each opponent
  loses half their life, rounded up" now gives each opponent their own half.
  Test: `per_player_value.test.ts` (scripted; no card builds it yet).
- **"For as long as [source] remains on the battlefield"** (12 Dec, engine
  gap for Sower of Temptation's 21 cards). CR 611.2b: "If the 'for as long
  as' duration never starts, the effect does nothing ... It doesn't start and
  immediately stop again, and it doesn't last forever." A continuous effect
  with Duration.WHILE_SOURCE_PERSISTS is not registered if its source has
  already left, and ends when the source leaves the battlefield
  (`endWhileSourcePersists`, zones.ts). Not covered: "for as long as you
  control [source]" (control change), which needs its own duration. Test:
  `while_source_persists.test.ts` (scripted: Sower's wording is unread).
- **Next (12 Dec, not started):** `divided-damage` (Arc Lightning, Forked
  Bolt) is a static placeholder with no targets; CR 601.2c-d needs the
  targets and the division chosen as the spell is cast, so the parser should
  emit a targeted DAMAGE with `divided` and the engine then needs the
  division announced at casting (ADD_COUNTERS already splits `divided`
  evenly at resolution). Also open: colour / creature type from a choice
  (28 cards), blocking several creatures (18), "for as long as you control"
  durations.
- **F95 (18 Dec): partly built kinds count honestly.** `UNDERSTOOD` kinds
  (animation, cast-only-restriction, next-time-this-turn) are listed with
  every wording in the pool in `engine/status/partial_kinds.json` (accepted /
  rejected, from the engine itself via `engine/scripts/understood.ts`);
  `is_working` reads it, so the backlog and the census count only the read
  wordings. Regenerate after changing UNDERSTOOD: `python -m
  mtgfish.tools.partial_kinds --write` (the vitest fails until you do).
- **Built: `extra-tokens-instead`** (18 Dec; Peregrin Took, Xorn,
  Chatterfang). CR 614.1a: "Effects that use the word 'instead' are
  replacement effects"; CR 614.5: "A replacement effect doesn't invoke
  itself repeatedly; it gets only one opportunity to affect an event". Read
  (`extraTokensOf`): "those tokens plus an additional [Food/Treasure/...]
  token", "if you would create one or more [Treasure] tokens ... plus an
  additional [Treasure] token", "plus that many N/N [colour] [Type] creature
  tokens". `createTokens` (tokens.ts) adds the extras from each such
  permanent its controller controls, each once per event (the extras carry
  the set already applied). F96 (fixed 18 Dec, CR 616.1f): they apply in
  rounds, each checked against the event as modified so far ("artifact
  tokens" tests the card type), so Peregrin Took's Food sets off Worldwalker
  Helm's Map, and Chatterfang's "that many" counts the event as it stands.
  Departure: the order is by object id (CR 616.1 lets the player choose). 4 of 9 wordings read (partial_kinds.json). Test:
  `extra_tokens_real.test.ts`. Unlock review (bench rebuilt 18 Dec from
  bench/decks and the user_run_15nov decks, today's IR): 208 user games 35
  differ (Xorn in a user deck; 7 winners), 200 bench 0; 0 errors, runaways
  14 = 14.
- **Built: `enters-with-counters`** (18 Dec; Everflowing Chalice,
  Crystalline Crawler). CR 614.1c: "Effects that read '[This permanent]
  enters with . . . ,' ... are replacement effects." Read
  (`enteringCountersOf`): a fixed count of a named counter; "for each color
  of mana spent to cast it" (the colours the permanent's payment record
  carries); "for each time it was kicked" (its additional costs paid); "a
  number of ... equal to the amount of mana spent to cast it"; "your choice
  of a [A] counter or [B]" (departure: the first is taken). Put on in the
  enters hook (`entersWithCounters`), as sunburst's are. X and board counts
  stay unread: 16 of 49 wordings (partial_kinds.json). Test:
  `enters_with_counters_real.test.ts`. Unlock review: 208 user games 35
  differ (both cards are in user decks; 3 winners), 200 bench 0; 0 errors.
- **Built: `others-enter-with-additional-counters`** (18 Dec; Renata,
  Grumgully, Bramblewood Paragon, Metallic Mimic). CR 614.1c ("enters with"
  is a replacement effect). Read (`othersEnteringCountersOf`): "[each]
  [other] [nontoken] [non-X / X] [creature / planeswalker] you control [of
  the chosen type] enter(s) with [an / two] additional [kind] counter(s)".
  Each such permanent of the entering one's controller adds its counters in
  the enters hook (`othersEnterWithCounters`). F97 (fixed 18 Dec, CR
  614.12: only "continuous effects that already exist"): a giver that
  entered in the same event batch (`enteredBatch`) gives nothing, so Renata
  returned by Living Death with a creature doesn't give it a counter.
  Departure: entries one after another in a single resolution share a batch
  too. Conditions ("as long as ...")
  and counts ("for each ...") stay unread: 12 of 22 wordings. Test:
  `others_enter_counters_real.test.ts`. Unlock review: 208 user and 200
  bench games, 0 errors, 0 digests differ.
- **Built: `spell-cost-increase`, the per-target wording** (18 Dec;
  Blinding Flare, Kiora's Dismissal, Harness by Force). CR 601.2f: the total
  cost is determined after the targets are chosen (601.2c): "This spell
  costs {M} more to cast for each target beyond the first" adds M per extra
  target (`computeTotalCost`, total_cost.ts). A cast that then can't be paid
  is rewound (CR 601.2h) and counts as a pass; the agent hears it
  (`actionFailed`). The other wordings (opponents' spells that target this,
  chosen names, Damping Sphere) stay unread. Later the same day: "Spells
  your opponents cast that target this [creature] / a [Merfolk / creature or
  planeswalker] you control cost {N} more to cast" (Boreal Elemental,
  Charix, Kopala, Kasmina; `targetTaxOf`), added once per giver if the spell
  targets what it names: 19 of 36 wordings read. Test:
  `per_target_cost_real.test.ts`. Unlock review: 208 user and 200 bench
  games, 0 errors, 0 digests differ.
- **Built 19 Dec (statics on heavily played cards):**
  `self-shuffle-instead-of-graveyard` (Blightsteel Colossus; CR 614.1a: moveObject sends it to its owner's library and shuffles);
  `legend-rule-off` (Mirror Box, Mirror Gallery, Sliver Gravemother; CR 704.5j switched off for the permanents the wording names; 7 of 8 wordings, Brothers Yamazaki's "exactly two" unread);
  `entering-doesnt-trigger` (Torpor Orb, Hushwing Gryff; CR 603.6a: a creature's entering triggers nothing, its replacements still apply);
  `chosen-name-cant-be-cast` (Meddling Mage, Alhammarret; CR 601.3) and
  `chosen-name-cant-be-activated` (Pithing Needle, Phyrexian Revoker; CR 602.5; "unless they're mana abilities" honoured), reading the permanent's `chosenName`.
  Test: `statics_19dec_real.test.ts`. Unlock review: 208 user and 200 bench games (setups refreshed 19 Dec), 0 errors, 0 digests differ.
- **19 Dec, later:** F99 (Revoker stops mana abilities in payment too:
  `manaOptions` / `stillActivatable`), F100 (Meddling Mage reads the name of
  the face being cast, CR 601.3e, also on alternative costs), F101 (a token
  Blightsteel is shuffled in too). **Built: `nonbasic-lands-are-type`**
  (Blood Moon, Harbinger of the Seas): the placeholder is expanded into a
  static SET_TYPE on nonbasic lands with the basic type (CR 305.7, layer 4);
  test `blood_moon_real.test.ts`.
- **Built: `level-band`, `level-band-pt`** (19 Dec; the 25 levelers,
  Hexdrinker, Joraga Treespeaker). CR 711.2a: "As long as this creature has
  at least N1 level counters on it, but no more than N2 level counters on
  it, it has base power and toughness [P/T] and has [abilities]"; 711.2b
  for "N3+". `withLevelBands` (dummies.ts) is applied to each object's
  printed characteristics before the layers run (layers.ts computeOn): the
  abilities before the first band always, a band's P/T and abilities only
  in its range. Departure: the band's base P/T is set before every layer,
  not as a layer-7b effect with its own timestamp (the same unless another
  effect also sets base P/T). Test: `level_bands_real.test.ts`. Unlock
  review: 208 user and 200 bench games, 0 errors, 0 digests differ.
- **Built: `players-cant-search-libraries`** (19 Dec; Mindlock Orb, Shadow
  of Doubt). CR 101.2 ("can't" wins) and 101.3 (the impossible part of an
  instruction is ignored): while Mindlock Orb is on the battlefield, or for
  the rest of the turn once Shadow of Doubt resolves (its static, taken as
  it resolves: `spellStaticsAsItResolves`), SEARCH_LIBRARY finds nothing;
  the rest of the effect (a shuffle) still happens. Test:
  `search_ban_real.test.ts`. Unlock review: 0 errors, 0 digests differ.
- **Built: `delayed-trigger-for-duration`, the mana wordings** (19 Dec;
  High Tide, Bubbling Muck, Molten Tide). CR 603.7: a delayed triggered
  ability created as the spell resolves (`spellStaticsAsItResolves`; the
  sentence is a static on the instant), repeating, ended after this turn
  (new `lastTurn` on delayed triggers); it is a mana ability (CR 605.1b)
  shaped like Mana Flare's: TAPPED_FOR_MANA of a land of the basic type,
  the trigger's player adds the named mana. 3 of 10 wordings read (Bonus
  Round, False Cure and the others stay inactive). Test:
  `high_tide_real.test.ts`. Unlock review: 208 user games 19 differ (High
  Tide is in a user deck; 0 winners change), 200 bench 0; 0 errors.
- **20 Dec: haste and summoning sickness (CR 302.6) fixed; built
  `activate-as-though-haste` and `draw-count-limit`.** `tapSick`
  (paying.ts): a creature's {T}/{Q} abilities were held back by summoning
  sickness even with haste; now haste (CR 702.10b) or a Shang-Chi /
  Thousand-Year Elixir effect lets them be used. Spirit of the Labyrinth /
  Leovold: a draw past the first of the turn doesn't happen (CR 101.2).
  Test: `haste_draw_real.test.ts`. Unlock review: 81 of 208 user games and
  51 of 200 bench games differ (Thousand-Year Elixir, Swiftfoot Boots,
  Lightning Greaves, Goblin Chieftain now let {T} abilities be used at
  once); runaways 15 vs 14 (two new token-swarm stops, Krenko, Mob Boss
  with haste, the engine's battlefield cap, not a rule; one old runaway
  gone); 0 errors.
- **Built: `triggers-additional-time`** (20 Dec; Isshin, Veyran, Krang,
  Dr. Beverly Crusher, Panoptic Projektor). CR 603.2d: "determine how many
  times it should trigger, then that ability triggers that many times." In
  collectTriggers each permanent's trigger for an event gets one more copy
  per doubler its controller controls whose named cause matches (a creature
  attacking, a player drawing, you gaining life, you casting an instant or
  sorcery, a face-down permanent turned up). Delayed triggers aren't
  doubled. Departure: Veyran's "or copying" half isn't read (the engine has
  no spell-copied event yet). 5 of 9 wordings. Test:
  `additional_trigger_real.test.ts`. Unlock review: 41 of 208 user games
  differ (Veyran is in a user deck; 11 winners), bench 0; 0 errors.
- **Built: `counter-placement-replacement`** (20 Dec; Lae'zel, Pir,
  Innkeeper's Talent's and Vorinclex's doubling line). CR 614.1a, 122.6: the
  placeholder is expanded into the static counter replacement (REPLACEMENT,
  MODIFY_COUNTERS) that Doubling Season and Hardened Scales are read as:
  twice / that many plus one, on the permanents named, with "you would put"
  as the actor. Departure: the "or player" / "or on yourself" half isn't
  covered (counters on players don't pass through this replacement). 3 of 7
  wordings (halving, energy and "you get" stay unread). Test:
  `counter_replacement_real.test.ts`. Unlock review: 0 errors, 0 differ.
- **Built: `graveyard-replacement`, `would-die-instead`** (20 Dec; Rest in
  Peace, Leyline of the Void, Dauthi Voidwalker, Forbidden Crypt, Dryad
  Militant; Corpseweaver Prodigy, Gloomshrieker, Void Maw, Draugr
  Necromancer, Darigaaz, Gravebane Zombie). CR 614.1a, 614.6 (the modified
  event replaces the original: no "dies"), 700.4. `graveyardRedirect`
  (dummies.ts), called from moveObject, sends a card or token about to go to
  a graveyard to exile (or the top/bottom of its library), with a counter if
  named. Departure: with several, the object's own first, then by object id
  (CR 616.1 lets the affected player choose). 8 of 11 and 9 of 14 wordings
  (Anafenza, Sanctifier en-Vec, "dealt damage this turn" ones unread). Test:
  `graveyard_redirect_real.test.ts`. Unlock review: bench 44 differ (Rest in
  Peace is in a bench deck; 2 winners), user 0; 0 errors.
- **Built: `spell-count-limit`, `damage-cant-be-prevented`,
  `mana-production-multiplied`** (20 Dec). Arcane Laboratory / Archon of
  Emeria / Colfenor's Plans: a second spell a turn can't be cast (CR 101.2,
  601.3; "noncreature", "nonartifact" counts unread). Everlasting Torment,
  Excruciator, Questing Beast, Frenzied Baloth, Flaring Pain ("this turn",
  as it resolves): CR 615.12, prevention effects (shields and protection's
  damage prevention, CR 702.16e) apply and prevent nothing; one-shot shields
  aren't used up by it (judgement call). Mana Reflection, Nyxbloom Ancient,
  Virtue of Strength: a {T} mana ability's mana is multiplied (CR 106.12b),
  several multiply together. Test: `limits_prevention_mana_real.test.ts`.
  Unlock review: bench 40 differ (Archon of Emeria in a bench deck; 7
  winners; runaways 12 vs 15), user 0; 0 errors.
- **Built: `lace-colour`** (20 Dec; Chaoslace and the cycle). Expanded into
  the spell it is: a targeted SET_COLOR on a spell or permanent with no
  duration (CR 105.3, layer 5 CR 613.1e, CR 611.2a); mana symbols unchanged.
  Test: `lace_real.test.ts`. `counter-spell-that-targets` is left for the
  parser: "a spell that targets X" isn't an ObjectFilter, so it needs a
  target filter field (say `ObjectFilter.targets_matching: ObjectFilter`),
  which the engine will then check on announcement and resolution (CR
  601.2c, 608.2b).
- **Answers to the parser's 19 Dec proposals (20 Dec):**
  - **F98: `TriggerCondition.trigger_if` — accepted, built.** Checked only as
    the event happens (CR 603.2), never again on resolution
    (the trigger check in triggers.ts; `intervening_if` stays CR 603.4,
    re-checked). JSON key `trigger_if`, left out when ALWAYS. Emit it for
    "attacks alone" (CR 506.5) and exalted. Test: `trigger_if.test.ts`.
  - **CYCLED — accepted: `EventKind.CYCLED = 89` proposed.** The engine's
    event kinds must equal the IR's EventKind (events.test.ts), so it needs
    89 added on the Python/IR side first. Then the engine will emit it from
    payActivation once a cycling (or typecycling) ability's "discard this
    card" cost is paid, with the cycled card (now in the graveyard) as
    `objectId` and its controller as `player` (CR 702.29c); "When you cycle
    this card" is ``event_kinds {CYCLED}``, subject source_only,
    functions_in graveyard. (Built and tested on 20 Dec, then held back for
    the enum.)
  - The other trigger tails (what was attacked, cast-from zone, EXILED's
    from_zone, BLOCKS_CREATURE): not yet; next window.
- **Built: `prevent-all-damage`, the untargeted wordings** (20 Dec; Divine
  Light, Safe Passage, Endure, Chameleon Blur; Mark of Asylum, Crystal
  Barricade, Blessed Sanctuary, The Wanderer, Drogskol Reinforcements). CR
  615.1a: read into the engine's PREVENT_DAMAGE (all of it): the "this
  turn" spells register an end-of-turn prevention as they resolve
  (`spellStaticsAsItResolves`); the permanents' "prevent all noncombat
  damage that would be dealt to ..." become static prevention effects.
  Targeted and chosen-source wordings stay unread (9 of 46). Test:
  `prevent_all_real.test.ts`. Unlock review: 0 errors, 0 differ.
- **Built: `pt-defined-by-count`, the counted wordings** (22 Dec; Tarmogoyf
  and the goyfs, Lhurgoyf, Consuming Aberration, Nighthawk Scavenger, Daxos,
  Wintermoor Commander, Dauntless Dourbark, Masumaro, Territorial Kavu,
  Duelist of the Mind, ...). CR 604.3, 613.4a: the placeholder becomes the
  characteristic-defining ability it is, a static SET_PT on itself (the
  other value UNCHANGED) that functions in every zone, so it is applied in
  layer 7a and recomputed whenever characteristics are. Counts are COUNT
  values (cards in graveyards by owner, CR 400.3; hands; exile; permanents
  you control or on the battlefield), "card types among" and "basic land
  types among" are sums of 0/1 terms (CR 205.2a, 305.6), devotion (700.5),
  party (700.8), counters on it, cards drawn this turn; "twice", "N plus",
  "X plus Y", "that number plus 1". layers.ts: a CDA's count that meets the
  object itself (a Tarmogoyf in a graveyard) now reads it without that P/T
  instead of recursing. Unread: values fixed as it entered (layer 7b),
  chosen players and colours, "differently named", craft and exiled cards,
  and life totals (a life change doesn't mark characteristics stale, so the
  P/T would lag). 43 of 71 texts (43 cards). Test:
  `pt_defined_by_count_real.test.ts` (cards in test/rules/data/).
- **Built: `becomes-creature-with-quoted-ability`** (22 Dec; Raging Ravine,
  Restless Spire, Lavaclaw Reaches, Wandering Fumarole, Great Hall of the
  Biblioplex, Svogthos, Chimeric Mass, Genju of the Fields and Fens). The
  animation as `becomes-creature-until-end-of-turn` (layers 4, 5, 7b; types
  kept per CR 205.1b), plus the quoted ability granted in layer 6 (CR
  613.1f) with the effect's timestamp (CR 613.7a). The quoted ability's IR
  is the parser's own reading of it, generated into
  `engine/src/rules/quoted_abilities.ts` by `python -m
  mtgfish.tools.quoted_abilities --write`. Affected object fixed at
  resolution (CR 611.2c): the source, or the land the Genju enchants. No
  stated duration: until the game ends (CR 611.2a, Great Hall); "if this
  land isn't a creature": nothing happens if it is one. A quoted "power
  and toughness are each equal to" is no CDA once granted (CR 604.3a (2),
  (4)): it applies in layer 7b, not 7a. Engine fix in layers.ts: a static
  ability granted in layer 6 whose own effect is a layer-6 grant (Restless
  Spire's "this creature has first strike") now applies after the grant
  (CR 613.8a); before, it was collected only for layers 7 on. Unread (3 of
  12): Den of the Bugbear and Hive of the Eye Tyrant (the parser doesn't
  read their quoted triggers), Iron Man Armor (an Equipment that becomes a
  creature must become unattached, CR 301.5c, a state-based action the
  engine lacks). Test: `quoted_animation_real.test.ts`.
- **Built: `blocker-filter-restriction`** (22 Dec; Signal Pest, Prowler's
  Helm, Canopy Cover, Wandering Wolf, Silumgar Assassin, Prehistoric Pet,
  Shifting Sliver, Midnight Pathlighter, Dread Charge, ...). CR 509.1b: read
  into the engine's BE_BLOCKED restriction with the forbidden blockers as
  its counterpart, which `canBlock` already asks (so the AI, the CR 509.1c
  search and declared blocks all obey it). "except by A and/or B" is the
  blockers that are neither (types_none / colors_none / subtypes_none /
  supertypes_none / lacks_keyword); "creatures with power less / greater
  than this creature's power" compares with the source's power when
  blockers are declared. Dread Charge's "this turn" is a standing
  restriction registered as it resolves (CR 611.2b), ending at cleanup; it
  isn't locked to the creatures there then (CR 611.2c: it changes no
  characteristics). 45 of 49 texts (44 of 48 cards); unread: the monarch,
  "no abilities", "don't have a name", Arctic Foxes' snow-land condition.
  Test: `blocker_filter_real.test.ts`, whose cards are in
  `engine/test/fixtures/blocking_real/` (read by `test/rules/extra_cards.ts`),
  since schema/fixtures* is regenerated by others.
- **Built: `min-blockers`** (22 Dec; Troll of Khazad-dûm, Pathrazer of
  Ulamog, Phyrexian Colossus, Hexmark Destroyer's six, Sonorous
  Howlbonder's "Each creature you control with menace ..."). CR 509.1b, on
  menace's model (CR 702.111b): `fewestBlockers` (combat.ts) is the largest
  of menace's two and every min-blockers restriction naming the attacker;
  a declaration with fewer is illegal and its blocks of that attacker are
  removed (as for menace), and the CR 509.1c search (`blockCountBounds`)
  uses the same minimum. 10 of 10 texts (10 cards). Test:
  `min_blockers_real.test.ts`.
- **Built: `max-attackers-blockers`** (22 Dec; Silent Arbiter, Dueling
  Grounds, Caverns of Despair, Crawlspace, Judoon Enforcers, The Eternal
  Wanderer, Mirri's "As long as this is tapped, ..."). CR 508.1c / 509.1b:
  a cap on the whole declaration. Attackers past a cap are dropped
  (`obeyAttackLimits`, combat.ts), those that must attack kept first (CR
  508.1d), then the player's own order; "attack you" counts attacks on that
  player, not on a planeswalker or battle (CR 506.3). Blockers: the CR
  509.1c search takes the cap (`blocksAreLegal`), and `obeyBlockLimit` keeps
  whole blocks in the defender's order, an attacker's only with as many
  blockers as it needs (menace, min-blockers). 10 of 10 texts (7 cards).
  Departures: with several defending players the cap is filled in player
  order (CR 509.1 has them declare at once); with a cap and attack
  requirements, the forced creatures are kept greedily, which can miss the
  CR 508.1d maximum when the caps differ per defender. Test:
  `max_attackers_blockers_real.test.ts`.
- **Built: `copy-spell`, 7 of 15 wordings (14 of the 22 card texts)** (22
  Dec). "Copy target instant or sorcery spell twice" (Echo Mage) and "Copy
  target permanent spell you control three times" (Myojin of Cryptic
  Dreams) are the engine's targeted COPY_SPELL (CR 707.10; new targets only
  where the text says so, 707.10c; a permanent spell's copy becomes a token
  as it resolves, 707.10f, 608.3f). "When you next cast an instant or sorcery
  spell [with mana value N or less] this turn, copy (that spell | it)
  [twice]. You may choose new targets ..." (Galvanic Iteration, Doublecast,
  Ral, Complete the Circuit, Dual Strike, Gadwick's First Duel, Rimefire
  Torque, ...) creates a delayed trigger as it resolves (CR 603.7a) that
  triggers once (603.7b, "next") and only this turn; its copy is made from
  the spell as it last existed if it has left the stack (Doublecast's
  rulings). Unread: counts from the game (Thunderclap Drake, "X times",
  Loki), "except ..." (Fork, Double Major, The Clone Saga), "that targets
  you", "that wasn't cast". Test: `copy_spell_real.test.ts` (no such card
  is in the fixtures, so Twincast's card carries the placeholder).
- **Built: `create-token-copy`, 5 of 19 wordings (8 of the 22 card texts)**
  (22 Dec). "Create a [tapped] token that's a copy of target creature [you
  control] | target token you control[, except ...]" with the exceptions
  "it isn't legendary", "the token has flying and it isn't legendary", "it
  has haste and \"At the beginning of the end step, sacrifice | exile this
  token.\"" (Quantum Misalignment, Multiversal Recruitment, Irenicus's Vile
  Duplication, Electroduplicate, Kindle the Inner Flame, Chandra,
  Flameshaper, Heat Shimmer, Replicator). CR 707.2: the copiable values of
  the target; CR 707.9a-b: the exceptions are part of the token's copiable
  values (its type line loses legendary; the keyword and the end-step
  trigger are its own abilities, so a copy of the token has them too); CR
  111.1, token doublers apply (CR 614.1c). Unread: "for each ...", "target
  player creates", "except it's a 1/1 ...", named exceptions. Test:
  `create_token_copy_real.test.ts`.
- **Built: `damage-to-described-recipients`, first slice** (22 Dec;
  Earthquake, Hurricane, Magmaquake, Rolling Earthquake, Tectonic Hazard,
  Soul Immolation, End the Festivities, Char, Psionic Blast, Orcish
  Cannonade, Arc Trail, Boulder Dash, Shower of Sparks, Hungry Flames,
  Cunning Strike, Insult // Injury, Punish the Enemy). CR 120.3: expanded in
  place into the engine's DAMAGE effects. "Each creature with[out]
  flying|horsemanship and each player", "each creature without flying and
  each planeswalker" and "each opponent and each creature [and
  planeswalker] they control" are one effect over one set of recipients,
  so each is dealt damage once, all at once. Two amounts to two recipients
  are two effects in order; "any other target" must differ (CR 115.3),
  "to you" is untargeted. The spell's text is in a static ability in the
  parser's output, so it becomes the SPELL ability (CR 113.3a). 17 of 63
  wordings read; Fireball (divided, any number of targets), "where X is",
  "that creature's controller", "that player or that planeswalker's
  controller", conditional and "dealt damage this turn" wordings stay
  rejected. Test: `damage_to_described_recipients_real.test.ts`.
  Second slice (22 Dec): "N damage to target creature [or planeswalker]
  and N damage to that creature's / that permanent's controller" (Chandra's
  Outrage, First Volley, Carnival // Carnage, Unleash Shell): the second
  effect is dealt to the controller of the object the first was dealt to,
  as last known (CR 608.2h); 21 of 63 wordings read.
- **Built: `block-additional-creatures`** (22 Dec; Brave the Sands, High
  Ground, Wall of Glare, Entangler, Echo Circlet, Watcher in the Web, Kemba's
  Legion, Entourage of Trest, Cenn's Tactician, Foriysian Totem). CR 509.1a:
  each blocker blocks one attacker unless an effect allows more; the engine
  now holds every blocker to that (`blockCapacity`, applied in
  declareBlockers; extra attackers proposed beyond it are dropped, as before
  it took any number). "Can block an additional [seven] creature[s] each
  combat" adds its number, several add up; "any number" lifts the limit;
  riders read as blocks are declared (a +1/+1 counter, Equipment attached,
  being the monarch). Read 28 of 29 texts; Valor Made Real's "this turn"
  grant stays unread. The bot still blocks one attacker with each creature.
  Test: `block_additional_creatures_real.test.ts` (card IR in
  `test/rules/combat_permission_cards/`, exported by `ir_export fixtures
  --names`, since schema/fixtures.txt isn't ours to edit).
- **Built: `attack-as-though-no-defender`** (22 Dec; High Alert, Felothar
  the Steadfast, Ghalta the Immovable, Rolling Stones, Animate Wall,
  Guardians of Oboro, Warmonger's Chariot, and the "as long as" defenders:
  Demon Wall, Scuttlegator, Skyclave Sentinel, Thoughtbound Phantasm,
  Faithbound Judge, Karsus Depthguard, Bristlepack Sentry, Drowsing
  Tyrannodon, Ogre Jailbreaker, Slithering Shade, Novice Knight, Pillar of
  War, Platypus-Bear, Backstreet Bruiser, Geist of the Lonely Vigil). CR
  702.3b: a creature with defender can't attack; canAttack now asks
  `attacksDespiteDefender` (an "as though" permission, CR 609.4), its
  conditions read as attackers are declared (CR 508.1a): counters on it,
  its power, a creature with power N you control, an empty hand, a Gate, an
  Aura or Equipment on it, a Lesson in your graveyard, counters among your
  creatures, card types in your graveyard; "modified" is CR 700.9. Read 22
  of 27 texts; the "this turn" conditions (an artifact entered, you've cast
  / scried) and "As long as its power is 7 or greater" (whose "its" isn't
  said) stay unread. Test: `attack_as_though_no_defender_real.test.ts`.
- **Built: `escapes-with-counters`** (22 Dec; Woe Strider, Chainweb
  Aracnir, Ox of Agonas, Phoenix of Ash, Voracious Typhon, Tizerus Charger,
  ...). CR 702.138c: "escapes with [counters]" means "if this permanent
  escaped, it enters with [those counters]" (a replacement effect, CR
  614.1c); CR 702.138b: it escaped if the spell that became it was cast from
  a graveyard with escape, read off the payment record the permanent keeps
  (`alternativeCostPaid` "Escape", `wasCast`). The counters go on in the
  enters hook, as enters-with-counters' do, but through the replaceable
  `addCounters` (CR 122.6: counters it enters with are "put" on it), so
  Hardened Scales adds one. Tizerus Charger's "your choice of a +1/+1
  counter or a flying counter": the first is taken (no agent decides yet).
  10 of 10 texts (4 wordings). Test: `escapes_with_counters_real.test.ts`.
- **Built: `divided-damage`** (22 Dec; Fire Covenant, Pyrokinesis,
  Electrolyze, Forked Bolt, Arc Lightning, Rolling Thunder ...). The
  sentence becomes a targeted DAMAGE with `divided` (a spell ability), the
  targets "one or two" / "one, two, or three" / "any number of" (any
  target, or the creatures named: attacking, attacking or blocking, with or
  without flying, white and/or blue). CR 601.2d: the division is announced
  with the targets as the spell is cast (or an activated ability put on the
  stack): agent hook `chooseDivision`, an answer that isn't a division
  replaced by the even split; stored on the stack object
  (`GameObject.dividedAmounts`, one group per targeting node, copied with a
  copy, CR 707.10, and kept with new targets, CR 115.7f). Each target gets
  at least 1, so at least one target and no more than the amount
  (`targetBounds`; a divided node isn't optional). CR 608.2d: the amount is
  fixed then too, so "where X is ... as you cast this spell" (Monstrous
  Onslaught, Volcanic Wind, Jaws of Stone) is counted on casting. CR 608.2b:
  on resolution each still-legal target is dealt its own share; an illegal
  target's share is lost, not moved. The simple AI finishes the opponents'
  creatures and planeswalkers it can and sends the rest at the opponent with
  the lowest life. 34 of 36 texts read; Meteor Swarm ("X target creatures")
  and Impact Resonance (damage dealt this turn) stay unread. Departure: the
  AI casts X spells with X = 0, which a divided spell can't be (no target
  could get 1), so it doesn't cast Fire Covenant or Rolling Thunder yet.
  Test: `divided_damage_real.test.ts`.
- **Built: `attack-block-alone-restriction`** (22 Dec; Mogg Flunkies, Loyal
  Pegasus, Wojek Bodyguard, Bonded Horncrest, Jackal Familiar, Ember Beast,
  Bonded Construct, Militia Rallier, Sightless Brawler, Raging Kronch,
  Trusty Companion, Pet Sehlat, Pipsqueak, Craven Hulk, Master of
  Cruelties). CR 506.5: a creature attacks / blocks alone if it's the only
  creature declared as an attacker / blocker; CR 508.1c, 509.1b: these are
  restrictions on the whole declaration (two that can't attack alone may
  attack together, 508.1c's example). declareAttackers drops a lone
  "can't attack alone" attacker (also when another attacker's unpaid cost
  leaves it alone) and a "can only attack alone" one declared with others;
  CR 508.1d: a goaded one that can't attack alone brings along another
  creature that can attack at no cost, and a goaded "only alone" one is kept
  alone when none of the others must attack. declareBlockers drops a lone
  "can't block alone" blocker, counting every defending player's blockers.
  All 15 texts (5 wordings) read; Pipsqueak's "unless he has a +1/+1
  counter" read as attackers are declared. Not done: a "blocks each combat
  if able" requirement on a creature that can't block alone doesn't pull in
  a second blocker. Test: `attack_block_alone_restriction_real.test.ts`.
- **Built: `damage-to-each-of-n-targets`** (22 Dec; Crackle with Power,
  Jaya's Immolating Inferno, Fall of the Titans, Firestorm, Meteor Blast,
  Furious Reprisal, Shower of Coals, Pinnacle of Rage). "This deals N (X,
  five times X) damage to each of [up to] two / three / X targets" becomes
  one targeted DAMAGE whose one "targets" takes that many targets (CR
  115.1d, 601.2c: exactly that many, or up to it; a different object or
  player for each, CR 115.3), any target each (CR 115.4), each dealt the
  whole amount; on resolution an illegal target is left out and the rest
  are still dealt damage (CR 608.2b). The simple AI now aims a DAMAGE with
  a number of targets at as many of the opponents' things as it may: those
  the damage finishes, then the opponent with the lowest life, then the
  rest. 8 of 8 texts read. Shower of Coals' threshold sentence is another
  kind ("... or players instead"), still unread, so it deals 2 with
  threshold too. Test: `damage_to_each_of_n_targets_real.test.ts`
  (Furious Reprisal, Crackle with Power, Meteor Blast; also Electrolyze in
  `divided_damage_real.test.ts`, its cards in
  `engine/test/fixtures/each_target_real/`).
- **Audit fix (22 Dec): zero targets.** Divided "among any number of
  targets" may take none (CR 107.1c, 115.6), as with X = 0 or nothing to
  target; "among one or two (one, two, or three) targets" still takes one.
  "Each of X targets" with X = 0 takes none (CR 601.2c: the number is the
  text's), for spells and activated abilities alike. A spell or ability
  with no target chosen at all isn't targeted, so it resolves rather than
  being removed for illegal targets (CR 115.6, 608.2b; `allTargetsIllegal`).
  Tests: Pyrokinesis with no creature, Rolling Thunder X = 0 and 2, Meteor
  Blast X = 0 (cards in `engine/test/fixtures/divided_real/`).
- **Bodies (23 Dec): divided damage and damage to each of N targets in
  triggers and activated abilities.** The readers take the source as dealer
  ("this", "it", "he", "this creature" ...), "among up to N targets",
  creatures and/or planeswalkers (your opponents control), and X as "the
  number of lands you control" or "the greatest power among creatures you
  control as you activate this ability". CR 603.3d, 601.2d: a triggered
  ability's division is announced by its controller (the agent's
  `chooseDivision`) as it goes on the stack, with its targets
  (`triggerDivision`, triggers.ts), so its amount is counted then (Ureni);
  an activated ability's as it is activated (CR 602.2b). Signed off in
  `body_kinds.json`: 12 divided wordings (Inferno Titan, Gang of Devils,
  Bogardan Hellkite, Dragonlord Atarka, Ureni, Fury, Skirk Volcanist,
  Gandalf, Mogg Mob, Ral, Samut, Chandra Flameshaper, Lukka) and 3 of "each
  of up to N targets" (Chandra, the Firebrand; Jeska; Chandra, Hope's
  Beacon). Refused: Orca's "damage equal to its power" from a dies trigger
  (its last known power, CR 608.2h, not checked). Tests:
  `divided_bodies_real.test.ts` (cards in `engine/test/fixtures/divided_bodies_real/`).
- **Triggers (25 Dec): cycling - the CYCLED event (CR 702.29c-f).** New
  EventKind CYCLED (89), emitted by both engines' activation payment
  (`cr601_casting.py` `_pay_activation`, `paying.ts` `payActivation`) once
  the card is discarded to pay a cycling cost - any ability whose keyword
  ends in "cycling", so typecycling and landcycling are cycling (CR
  702.29e-f). It is about the card as it is after the discard (CR 400.7:
  "when you cycle this card" triggers from wherever it went, CR 702.29c),
  names the player who cycled it, and carries the X paid as `amount`. It
  comes after the card's DISCARDED, so the discard is still a discard.
  Readings (`triggers.py` `_cycle_event`, whole up to the comma):
  "when you cycle this card / this" (you; works in graveyard, exile,
  library, command zone - not the hand it left); "whenever you cycle a
  card / another card"; "whenever a player / an opponent cycles a card";
  "whenever you cycle or discard a card / another card" is read as
  DISCARDED alone, which a cycle already is, so it triggers once (CR
  702.29d); "when you cast or cycle this" is two alternatives, cast on the
  stack (CR 113.6k) or cycled (CR 603.2) - Python's
  `_cast_trigger_on_the_stack` now looks into alternatives, as TS's
  `castAlternativeOnTheStack` did. "When you cycle this card, ... X" with
  the X not defined by the effect takes the X paid for the cycling cost
  (`x_of_spell`, CR 107.3e; Shark Typhoon). The X test in the effect now
  also sees an X in a P/T ("an X/X Shark"), for the cast trigger too.
  **Refused:** a typed card ("cycle a creature card": what it was is not
  asked), "when you cycle this card and when this creature dies" (the
  five Sojourners: the halves work in different zones, and a dies event
  names the card in the graveyard too, so the cycle half's zones would
  let it fire twice), Astral Drift's "while" form, Complicate (its "you
  may counter target spell unless ..." does not read in a trigger, so
  it keeps `cycled-spell-trigger`). **Later (25 Dec):** "whenever you
  cycle another card for the first time each turn" (Valiant Rescuer) is
  `ordinal` 1 on CYCLED - the first cycle by you this turn, including one
  before it was on the battlefield (CR 603.2; both engines already count
  every event kind per player per turn). 141 cards with "cycle" or "first
  time each turn": 1 changed (Valiant Rescuer).
  Changed (97 cards with "cycle"; 83 change): the
  `unread-trigger-you-cycle-this / -a / -another / -or`,
  `unread-trigger-a-player-cycles` placeholders and Drownyard Lurker's and
  Warped Tusker's approximate-trigger are gone; the 23
  `cycled-spell-trigger` cards (Decree of Pain, Fractured Sanity,
  Dismantling Wave, Decree of Justice ...) are now real triggered
  abilities working from the graveyard rather than the dummy; Radiant
  Smite's trigger is read and its ", if you weren't the starting player"
  is an unbuilt placeholder (`unread-triggered-if-you-werent`), as is
  the effect of 8 others (Valor's Flagship, Shefet Monitor, Reptilian
  Reflection, Crystalline Resonance, Sanctuary Smasher, Cunning Survivor,
  Yidaro, Rampaging War Mammoth). Tests: `cycling_triggers_real.test.ts`
  (Decree of Pain cycled kills 2/2s, cast does not trigger; Shark Typhoon
  X = 3 makes a 3/3; Drownyard Lurker cast and cycled; Archfiend of Ifnir
  once per cycle, Ash Barrens' basic landcycling counts; Fleeting Aven on
  an opponent's cycle; Benalish Partisan not on its own cycle; Valiant
  Rescuer only on the first cycle of the turn),
  `tests/rules/test_cycling_triggers.py` (the same in Python),
  `tests/parser/test_trigger_cycling.py`.
- **Triggers, list A (24 Dec): "a Doctor spell or creature spell with
  doctor's companion".** A second spell noun after "or" with its article
  left out, read as "a <words>" on its own, whole, up to the comma, and
  only if it names a spell; either matches (`any_of`, CR 603.2). The
  "or a <noun>" branch now looks ahead before taking the "or", so the two
  don't shadow each other. Doctor's companion is a keyword ability on the
  card (CR 702.124m), matched by name. Rose Noble loses
  approximate-trigger; 74 cards with "cast ... spell or", 1 changed.
  Tests: `triggers_a_real.test.ts` (Donna Noble and The Tenth Doctor
  each draw; Grizzly Bears doesn't), `test_trigger_conditions_a.py`.
- **Triggers, list A (24 Dec): "a spell with {X} in its mana cost, ...
  put X +1/+1 counters".** CR 107.3e: an ability that refers to the {X}
  in another object's mana cost uses that object's X. New TriggerCondition
  field `x_of_spell` (False is no change): as the ability goes on the
  stack its X is set from the cast spell (`cr603_triggers.py`,
  `triggers.ts`), and while it resolves its source answers with that X
  (CR 107.3f; TS `resolveAbility` already did this, Python gains
  `_triggered_x` in `cr608_stack.py`). Read only after "with {X} in its
  mana cost" with an X in the effect; refused when the effect defines X
  ("where X is", "the value of X") or has an {X} to pay. Zaxara, the
  Exemplary, Nev, the Practical Dean and Geometer's Arthropod lose
  approximate-trigger; Anina's trigger is read but its conjure effect
  isn't. Tests: `triggers_a_real.test.ts` (Zaxara: Blaze X = 3 makes a
  Hydra with three counters; Nev: two, first spell only),
  `tests/rules/test_trigger_x_of_spell.py` (Nev in the Python engine),
  `test_trigger_conditions_a.py` (read; no X, X defined, {X} to pay).
- **Triggers, list A (24 Dec): "a kicked spell", "other than your first
  spell" are part of the cast event.** Moved from `intervening_if` to
  `trigger_if` (F153's rule): what the cast is, asked once as it happens
  (CR 603.2); only a written ", if" is asked again on resolution (CR
  603.4). ANDed with a "while ..." on the same cast. `_while_monarch` and
  `_while_it_has_counters` now AND onto a `trigger_if` already there
  (`_and_trigger_if`) instead of giving up. 10 cards' IR changed, each
  only by the move (Vine Gecko, Verazol, Roost of Drakes, Arcbound
  Tracker, ...). Not moved: "during your turn" and the rest of
  `_during_tail` (parse_trigger and `_and_whenever` put it in
  `intervening_if`; list C's tests assert that) - left for F153. Tests:
  `test_trigger_conditions_a.py` (kicked, not first, kicked while you're
  the monarch), `triggers_a_real.test.ts` (Vine Gecko: the kicked spell
  gone before the trigger resolves still gives the counter - which the
  old reading also did, the engines' WAS_KICKED reading the event).
- **Triggers, list A (24 Dec): "a creature spell that doesn't share a
  creature type with a creature you control or a creature card in your
  graveyard".** New ObjectFilter field `shares_no_creature_type_with`
  (a tuple of filters; empty is no constraint): no object matching one of
  them, other than the spell, has a creature type (CR 205.3m) in common
  with it. Changeling is every type (CR 702.73a); an object with no
  creature type shares none, so it passes. Both matchers enumerate each
  filter with `find` (`_shares_creature_type` / `sharesCreatureType`).
  The nouns are read one at a time, split at "or a" (the noun reader
  folds "you control" into both). Volo, Guide to Monsters and Menagerie
  Curator ("... with a creature card in your library") lose
  approximate-trigger. Tests: `triggers_a_real.test.ts` (Bears copied
  into a token; a second Bears, an Elf with an Elf in the graveyard, a
  Human beside Volo don't trigger; a changeling spell shares, Shock
  doesn't), `tests/rules/test_remembers_target.py`.
- **Triggers, list A (24 Dec): "an opponent casts a spell with the chosen
  name".** The name chosen as the source entered (CR 201.4), on the
  source (`chosenName` / `chosen_name`), which the existing
  `of_chosen_name` asks in both matchers; read only when it ends the
  condition, so Kai Winn's "... or activates an ability of a source with
  the chosen name" stays unread. Silverquill Silencer loses
  approximate-trigger. Doubt: a split card's name against a chosen half
  (CR 201.4b, 709) is the matcher's existing comparison, not checked here.
  Tests: `triggers_a_real.test.ts` (Shock named: the opponent's Shock
  costs them 3 life and draws you a card, their Giant Growth doesn't).
- **Triggers, list A (24 Dec): "an instant or sorcery spell with mana
  value greater than the number of experience counters you have".** New
  ValueKind `EXPERIENCE` (22071): a player's experience counters (CR
  122.1), evaluated like POISON_COUNTERS in both engines (`values.py`,
  `values.ts`, `match/enums.ts`); the spell's mana value (CR 202.3) is
  bounded by it as the trigger is checked. Mizzix of the Izmagnus loses
  approximate-trigger, but its effect "you get an experience counter" is
  `player-gets-counters`, not built, so the ability stays off until that
  is. Not added: `resolve.ts`'s PLAYER_VALUE_KINDS (player binding of a
  value in an effect), which no effect needs yet. Tests:
  `triggers_a_real.test.ts` (the fixture's spell filter: Shock is greater
  than no counters, not one; Think Twice greater than one, not three),
  `tests/rules/test_remembers_target.py`.
- **Triggers, list A (24 Dec): "a land you control enters from anywhere
  other than your hand or you cast a spell from anywhere other than your
  hand".** The land's origin is any zone but a hand - its owner's, the
  only hand it could come from (CR 400.3) - on the ENTERS_BATTLEFIELD
  event's origin (`from_zones`); the spell half was already read
  (`not_cast_from`, CR 601.2a), and the two are alternatives (CR 603.2).
  The Lost and the Damned loses approximate-trigger. Doubt: a land token
  comes from no zone (CR 111.1) and isn't counted - errs towards firing
  less. Tests: `triggers_a_real.test.ts` (a Swamp played and Think Twice
  cast from the hand don't; a Swamp put onto the battlefield from the
  graveyard and Think Twice flashed back do).
- **Triggers, list A (23 Dec): "a spell that targets you or a creature
  you control", "an opponent or a creature an opponent controls", "an
  Equipment spell or a spell that targets a creature you control".** New
  ObjectFilter field `targets_player` (a PlayerFilter, default null): one
  of the spell's targets is such a player (CR 115.1); "you or a creature
  you control" is two alternatives of the spell (`any_of`), the player and
  the object (Reparations, Danitha, Spear of Agony). A second spell noun
  after "or" may carry its own "that targets" (Danitha, Sword of Hope,
  whose "only once each turn" was already read). Both matchers; schema
  regenerated. Refused: such a trigger whose effect says "it" or "that
  creature" (which target?), and "targets only you". Tests:
  `triggers_a_real.test.ts` (Reparations: the opponent's Shock at you and
  Giant Growth on your Bears trigger, at themselves and on their Bears
  don't; Danitha's counters; Sword of Hope's Bonesplitter draws, once a
  turn), `tests/rules/test_remembers_target.py`.
- **Triggers, list A (23 Dec): "a spell that has the same name as a card
  in your graveyard", "with the same name as a card in their graveyard".**
  New ObjectFilter field `same_name_in_graveyard` (default false): a card
  in the object's controller's graveyard - for a spell its caster's (CR
  601.2a) - has a name in common with it (CR 201.2a; a split card has both
  names, an object with no name has none in common). Read only when the
  graveyard is the caster's: "your" after "you cast", "their" after
  another player's. Both matchers; schema regenerated. Pyromancer
  Ascension and Dragonlord Kolaghan lose approximate-trigger. Tests:
  `triggers_a_real.test.ts` (the Ascension's first Shock doesn't, its
  second does; Kolaghan: a Bears with Bears only in your graveyard
  doesn't, with one in theirs costs them 10 life),
  `tests/rules/test_remembers_target.py`.
- **Triggers, list A (23 Dec): "when you cast this spell and when this
  creature dies", "whenever an opponent casts a spell during your turn and
  when this creature dies".** A leaves-the-battlefield ability looks back
  in time and triggers from the battlefield (CR 603.10a, 603.6c), so a
  "dies" half of this object no longer stops two halves sharing one
  ability; a "cast this spell" half works on the stack (CR 113.6k), which
  the engine checks per half. A "during" tail can end the first half before
  "and when". Eldrazi Repurposer reads and works; Voice of Resurgence and
  Tombstone Stairwell's triggers read (their effects' own placeholders
  remain). Refused now as well: a half of this object's that triggers from
  where it went - discarded (Bartered Cow), exiled, returned to hand,
  shuffled, revealed - which the ability's other half doesn't share. Tests:
  `triggers_a_real.test.ts` (Repurposer: cast, then dies, one Spawn each;
  a Shock cast meanwhile doesn't).
- **Triggers, list A (23 Dec): "a spell that targets one or more
  creatures, *those creatures* gain flying".** `remembers_target` for
  "those <noun>" after "one or more": each of the spell's targets that is
  such a thing (CR 115.1), players and other objects left out (Storm,
  Windrider; Dack Fayden's emblem's ability reads too, its emblem still
  doesn't). Refused: "it"/"that creature" after "one or more" (which?),
  and "that many" (a count no amount here says). Tests:
  `triggers_a_real.test.ts` (Storm: Hunt the Weak on two Bears gives both
  flying, a third Bears doesn't), `tests/rules/test_remembers_target.py`.
- **Triggers, list A (23 Dec): the effect's "it" is the spell's one
  target; "during your main phase".** "Whenever you cast a spell that
  targets this creature, put a +1/+1 counter on *it*" (Fabled Hero, Sage
  of Hours, Bloodcrazed Hoplite, Lagonna-Band Trailblazer, Favored
  Hoplite's "prevent all damage ... to it") and "a spell that targets only
  a single creature, gain control of *that creature*" (Loki, God of Lies):
  the body reads "it" as what the trigger is about, which for a cast
  trigger is the spell; these were refused. New TriggerCondition field
  `remembers_target` (default false): "it" is the object the spell targets
  that the trigger asked about, as chosen while it was cast (CR 601.2c,
  115.1) - this creature, or the one target of "targets only a single"
  (CR 115.9c) - and one that has since changed zones is a new object and
  isn't it (CR 400.7). Both engines (`spellsTarget` / `_spell_target`);
  schema regenerated. Refused still: "a spell that targets a creature you
  control, ... that creature" (which one, if it targets two?), and any such
  effect that speaks of spells or copies ("copy it" could be the spell).
  "During your main phase" (Dovin's Acuity): your turn and a main phase,
  either of the two (CR 505.1), as an intervening "if" like the other
  "during" tails. Tests: `triggers_a_real.test.ts` (Fabled Hero's counter
  on the Hero; none once it has left and come back; Loki takes the Bears,
  untapped and hasty; Shock at a player doesn't trigger Loki; Dovin's
  Acuity in your main phase, not in combat or on the opponent's turn),
  `tests/rules/test_remembers_target.py`.
- **Triggers, list A (23 Dec): "your first spell with {X} in its mana
  cost each turn", "your first outlaw spell each turn".** Ordinals that
  count only what they name (F132, CR 603.2): the mana cost is a
  characteristic (CR 202.1, 107.3), judged from the spell as it was cast,
  so `mana_cost_has_x` joins what an ordinal may ask; "outlaw" (CR 700.12)
  after an ordinal has no article. Zimone, Owlin Spiralmancer, Discreet
  Retreat and Lattice Library's trigger read whole. Refused: an X in the
  effect (Nev, the Practical Dean's "put X counters": the spell's X).
  Tests: `triggers_a_real.test.ts` (Zimone: a Shock first doesn't use up
  the first, the first Blaze triggers, the second doesn't; Discreet
  Retreat the same with Spectral Sailor).
- **Triggers, list A (23 Dec): "an Aura spell that targets a modified
  permanent you control", "a spell they don't own".** Modified is CR
  700.9: a counter on it, an Equipment attached, or an Aura its controller
  controls attached (the matchers' `modified`); the noun reader writes only
  the first ("with a counter on it"), so the trigger reader puts
  `modified` back for the spell's target (Pearl-Ear). "A spell they don't
  own" (Gonti, Night Minister): new ObjectFilter field
  `owned_by_controller` (default null), false here: the spell's owner
  (CR 108.3) isn't its controller, who cast it (CR 601.2a); both
  matchers, schema regenerated. Tests: `triggers_a_real.test.ts`
  (Pearl-Ear: Pacifism on plain Bears doesn't, on Bears with a counter
  does; Gonti: a Shock its caster owns doesn't, one owned by the other
  player does).
- **Triggers, list A (23 Dec): "play a land or cast a spell", "plays a land
  from exile or casts a spell from exile".** Two events (CR 305.1 playing
  a land, 601.2i casting), either of which triggers it (CR 603.2), as
  `alternatives`. The land is on the battlefield once played; "from exile"
  is where it was played from: the LAND_PLAYED event now carries its
  origin (`fromZone`, both engines) and the trigger's `from_zones` asks it.
  Before, these read as the land half alone, silently dropping "or cast a
  spell" (The Endstone, Infernal Sovereign fired on lands only), and "a
  land from exile" asked for a land still in exile, which never matched
  (Pia Nalaar, Urianger, Gwen Stacy never fired). Refused: one half only
  saying where from (Shadow of the Goblin's "or cast a spell from anywhere
  other than your hand" may cover both). Flubs, Rocco and the Cemetery
  pair now stop at their effects. Tests: `triggers_a_real.test.ts` (The
  Endstone: a land and a Shock each draw; Pia Nalaar: a land from the hand
  and a Shock don't, a land from exile does).
- **Triggers, list A (23 Dec): "cast a spell while ...".** "Whenever you
  cast a spell while this is attacking" (Fire Lord Azula), "while this
  enchantment has two or more quest counters on it" (Pyromancer
  Ascension), "When you cast this spell while you control a creature /
  your commander" (Social Snub, Ancestral Communion): part of the trigger
  event (CR 603.2), checked as the spell is cast and not again; only an
  "if" right after the condition is an intervening "if" (CR 603.4).
  `trigger_if`, as `_attacks_while` already writes it, read with the
  clause condition reader, whole and ending the condition; refused when
  it names something referred to earlier ("its power"). Fire Lord Azula
  and Social Snub read whole; Ancestral Communion stops at its effect.
  Tests: `triggers_a_real.test.ts` (Azula: Shock not attacking, then
  copied while attacking; Social Snub with and without a creature).
- **Triggers, list A (23 Dec): "during their turn", "during each of your
  turns", "for the first time during each of ... turns".** An intervening
  if (CR 603.4; a turn can't end while the ability waits, CR 500.2, so the
  same on resolution). "During your turn / each of your turns": it's your
  turn. "During their turn / each of their turns", after a trigger about
  another player ("a player casts their second spell", "an opponent loses
  life"): it's that player's turn - EVENT_PLAYERS_TURN (built for draws
  and life by the list C triggers, 23 Dec), here extended to a cast by
  another player.
  With an ordinal the count is per player per turn, so "their second spell
  during their turn" is the second that turn, in their turn. "For the
  first time during ..." is the ordinal 1 and the "during" reader. Refused:
  "during their turn" after "you cast", and when the effect says "they",
  "them" or "their" (the body read Unstable Glyphbridge's "they can't
  attack you" as the spell). The Council of Four (both abilities), Cat
  Collector and Valgavoth read whole; Rashmi and Ragavan stops at its
  effect. Tests: `triggers_a_real.test.ts` (The Council of Four: the
  other player's two spells don't, the active player's second does).
- **Triggers, list A (23 Dec): "a spell that targets only this creature /
  only a single creature you control"; fix to "a spell that targets".**
  CR 115.9c: one different object or player was chosen as its targets (the
  same object chosen twice is one), and its current state matches (CR
  115.9b: an object gone from its zone is ignored). New ObjectFilter field
  `targets_only` (default false) beside `targets_matching`; Python and TS
  matchers. "A single" reads as "a". Refused: "only you", "only one or
  more ...", Ivy's "a single creature other than this" (the noun doesn't
  read). Fix: the effect's "it", "its", "those", "that creature" were read
  by the body as the spell the trigger is about, so Fabled Hero, Favored
  Hoplite, Lagonna-Band Trailblazer, Sage of Hours and Bloodcrazed
  Hoplite ("put a +1/+1 counter on it": the creature) were putting
  counters on the spell, and Loki's "gain control of that creature" would
  take the spell: such effects are refused again, unless the effect named
  a thing of its own first ("tap target creature ... that creature",
  "reveal a card ... put it") or says "its owner/controller/power".
  Leyline of Resonance and Reflective Golem read whole; Zada, Mirrorwing
  Dragon, Precursor Golem, Feather, Frontline Heroism and Exterminator
  Magmarch stop at their effects. Tests: `triggers_a_real.test.ts`
  (Leyline of Resonance with Giant Growth on your Bears and theirs, Shock;
  the matcher with one target twice, two targets, a player).
- **Triggers, list A (23 Dec): "When you cast this spell and whenever this
  creature attacks".** CR 113.6k: a trigger condition that can't trigger
  from the battlefield functions in the zones it can trigger from, and
  other conditions of the same ability may function in different zones.
  The parser now keeps the two halves as `alternatives` when the first is
  "when you cast this spell" and the second a battlefield trigger; the
  engine (`triggers.ts` `alternativeFunctionsHere`) checks the cast half
  only while the object is on the stack and the other half only off it
  (unless the ability says it functions on the stack). Cityscape Leveler
  and Titans' Vanguard read whole. Refused: Eldrazi Repurposer's "and when
  this creature dies" (both halves off the battlefield; the departed-card
  path isn't checked for it). Tests: `triggers_a_real.test.ts` (Titans'
  Vanguard cast with another on the battlefield, then that one attacks).
- **Triggers, list A (23 Dec): "other than your first spell each turn",
  "cast a black spell or a Swamp you control enters".** "A spell other than
  your first spell each turn / that turn" (Arcbound Tracker; Geralf with
  "during your turn" too) is an intervening if: you have cast two or more
  spells this turn, this one counted (CR 601.2i; the count only grows, so
  the same on resolution, CR 603.4); only when you cast it (refused:
  "their first spell", Ichneumon Druid's "first instant spell that player
  casts"). The Staffs of the Magi's "cast a <colour> spell or a <basic>
  you control enters" are two trigger events (CR 603.2) as
  `alternatives`: the words split at "or a(n)" and each half read alone,
  since the noun reader would join the two nouns; Norin the Wary's "a
  player casts a spell or a creature attacks" the same way (the second
  half any event but a cast). Tests: `triggers_a_real.test.ts` (Arcbound
  Tracker, two Shocks; Staff of the Death Magus with Duress, Shock, a
  Swamp and a Mountain; Norin exiled by a Shock).
- **Triggers, list A (23 Dec): "a spell that's both red and white", "a
  spell that has flash", "a spell that's one or more colors", "a
  noncreature spell or a Dragon spell".** What the noun reader leaves after
  "a spell", read only when it ends the condition: both colours
  (`colors_all`, CR 105.2), coloured (`must_be_coloured`, CR 105.2b), one
  keyword the spell has (`has_keyword`; flash CR 702.8, convoke 702.51),
  and a second spell noun (`any_of`). Refused: "that has an Adventure"
  (not a keyword: Edgewall Innkeeper, Garenbrig Squire, Wandermare), "that
  has the same name as a card in your graveyard" (Pyromancer Ascension),
  "that's exactly two colors". 12 of 19 cards with these wordings changed;
  the Mimics, Ancient Cornucopia and Joyful Stormsculptor now stop at
  their effects. Tests: `triggers_a_real.test.ts` (Slitherwisp with
  Ambush Viper and Shock).
- **Triggers, list A (23 Dec): "a spell with {X} in its mana cost", "a
  kicked spell".** ObjectFilter `mana_cost_has_x` (CR 107.3): an {X} among
  the spell's mana cost symbols. Refused when the effect speaks of X (the
  spell's X, which the effect would read as the source's: Zaxara,
  Geometer's Arthropod) and with an ordinal ("your first spell with {X}
  ... each turn" counts only those; the ordinal counts every spell). "A
  kicked spell": an intervening-if on the spell the trigger is about, any
  of its kicker costs paid (CR 702.33d; multikicker is kicker, 702.33c), a
  fact of its casting, so the same on resolution. Tests:
  `triggers_a_real.test.ts` (Elementalist's Palette with Blaze and Shock;
  Vine Gecko with Burst Lightning kicked and not).
- **Triggers, list A (23 Dec): "a noncreature or Dragon spell", "an outlaw
  spell".** The cast trigger reads a spell noun whose alternatives the noun
  reader doesn't join ("a noncreature or Dragon spell", "a noncreature or
  Otter spell"; colours alone it reads itself): each read alone as "a
  <word> spell", the spell matching any of them (`any_of`); refused unless
  every word reads. "An outlaw spell" is an Assassin, Mercenary, Pirate,
  Rogue, and/or Warlock spell (CR 700.12). Tests: `triggers_a_real.test.ts`
  (Firespitter Whelp with Giant Growth, Grizzly Bears and Shivan Dragon;
  God-Pharaoh's Faithful with Shock, Giant Growth and Think Twice).
- **Triggers, list A (23 Dec): where the spell was cast from.** Cast
  triggers read "a spell from anywhere other than your (their) hand", "from
  your graveyard", "from exile", "this spell from your hand", "this spell
  from anywhere other than exile" (CR 601.2a): ObjectFilter `cast_from` /
  `not_cast_from` against the spell's `castFrom`. A hand, graveyard or
  library is the caster's own: a card there is its owner's (CR 400.3), so
  the spell's owner is its controller; a commander cast from the command
  zone is "other than your hand". Refused (as before): "from a graveyard",
  "an opponent casts a spell from your graveyard". Tests:
  `triggers_a_real.test.ts` (Vega, the Watcher; Ghostly Pilferer; Ominous
  Roost; Think Twice's flashback).
- **Triggers, list A (23 Dec): "a spell that targets ...".** Cast triggers
  read "a spell that targets this creature / a creature you control / a
  creature an opponent controls / an artifact or land" (heroic, CR
  207.2c): ObjectFilter `targets_matching`, one of the spell's object
  targets as chosen while it was cast (CR 601.2c, 115.1), checked when it
  becomes cast (CR 601.2i, 603.2). Refused (partly read, off): "targets
  only ...", players among the targets, "a modified permanent" (CR 700.9),
  "one or more creatures" with "those"/"that many" in the effect. Tests:
  `triggers_a_real.test.ts` (Hero of Iroas, Season of Growth, Informed
  Inkwright, Grakk the Pacifist), `tests/parser/test_trigger_conditions_a.py`.
- **Triggers, list C (23 Dec): compound triggers.** "When this enters and
  whenever ..." (CR 603.2): each half its own condition under
  `alternatives`. New: "whenever you expend N" (CR 700.14, the EXPENDED
  event both engines emit per total crossed), alone (Junkblade Bruiser and
  11 more) and as a half (Hoarder's Overflow); an ordinal half (Mindless
  Conscription's third draw); "whenever it ..." in the second half is this
  (Autarch Mammoth, Ivora); "it" in a one-instruction body whose halves
  name this or nothing is bound to the source. Refused, still
  approximate-trigger: "whenever you fully unlock a Room" (CR 709.5:
  unlocking isn't built, so nothing would emit it; ~18 cards), "an
  opponent loses the game" (no loss event emitted), "you solve a Case",
  "you play a card with two or more card types", power-up abilities,
  batched halves (Layla Hassan, Inspired Skypainter), a self dies/discard
  half (Bartered Cow).
- **Triggers, list C (23 Dec): intervening "if you control ..." counts.**
  CR 603.4 (checked on trigger and on resolution, as both engines do):
  "N or more <X> with different names" (Field of the Dead, Liliana's
  Contract; ValueKind DISTINCT_NAMES_AMONG, a nameless face-down object
  adds none, CR 708.2a), "N or more creatures with different powers"
  (Contortionist Troupe, Redemption Choir, Wall of Mourning, Sigarda;
  DISTINCT_AMONG over POWER), "N or more creatures that share a creature
  type" (Littjara Kinseekers; MOST_SHARING_A_CREATURE_TYPE, a changeling
  has every type, CR 702.73a), "a creature with power greater than its
  base power" (Baird; power > BASE_POWER of the object, CR 613.4b).
  Refused: words after the tail ("... and toughnesses", "... with it").
- **Triggers, list C (23 Dec): zone changes, haunt, attach, transform.**
  "dies or is put into exile from the battlefield" (God-Eternals), "is put
  into a graveyard from the battlefield or is put into exile from the
  battlefield" (Shard of the Void Dragon, Psychomancer, Slagstone
  Refinery), "is exiled from the battlefield" (Soulherder, Urza's Sylex),
  "leave(s) the battlefield without dying" (Dour Port-Mage, Aang, Three
  Tree Scribe, Imperial Cosmographer): LEAVES_BATTLEFIELD with the new
  TriggerCondition `to_zones` (CR 603.6c leaves-the-battlefield, looking
  back, CR 603.10a; "dies" is to a graveyard, CR 700.4). "When this enters
  or the creature it haunts dies" (CR 702.55c): the haunt half works from
  exile. "<Aura/Equipment> becomes attached to <X>" (CR 701.3): ATTACHED,
  the host as the event's source, "that creature" in the body is the host
  (Enormous Energy Blade); refused when the host is bounded by the Aura
  (Eriette). "A permanent you control transforms into <X>" (Norn's
  Inquisitor, Cult of the Waxing Moon; CR 701.27). Tests:
  `triggers_c_real.test.ts`, `tests/parser/test_trigger_conditions_c.py`.
- **Triggers, list C (23 Dec): draws and turns.** "Whenever an opponent
  draws a card except the first one they draw in each of their draw steps"
  (Xyris, Leela; CR 504.1): DREW_CARD with `trigger_if` NOT
  FIRST_DRAW_IN_OWN_DRAW_STEP, the draw step noting each active player's
  draws so far as it begins (turn history), so the first card of the step
  is the one past that count, in their own draw step only. Orcish
  Bowmasters' trigger now reads but its body doesn't ("amass Orcs 1", the
  subtype form of CR 701.47a, isn't built): still off. "During their turn",
  "during each of their (your) turns" after a draw or a life gain or loss
  (ConditionKind EVENT_PLAYERS_TURN, the event's player is the active
  player): The Council of Four's draw half, Valgavoth, Cat Collector ("for
  the first time during each of ..." is the first this turn, on their
  turn). "Your fifth card" (Alandra) and "your first or second card" (Lady
  Octopus, two halves). Refused: "during their turn" after a cast (Sandswirl
  Wanderglyph's "they can't attack you" reads "they" as the spell; Council
  of Four's cast half waits with it), "your fourth noncreature spell" (the
  spell count isn't by noun, F132). (A first draw that a replacement skips,
  Notion Thief, leaves the next card the first one drawn in the step, as
  the text says.) Tests: `triggers_c_real.test.ts`, `tests/rules/test_triggers_c_board.py`.
- **Triggers, list C (23 Dec): "attack a player", "no X other than this".**
  "Whenever one or more <X> you control attack a player" (Meriadoc, Demonic
  Covenant, Dollmaker's Shop, Attuma, Crimson Cowl): TriggerCondition
  `attacked` 6, a player and not a planeswalker or battle (CR 506.2,
  508.3a); batched, one trigger for each player attacked (both engines fold
  ATTACKS events of one declaration by defending player, the trigger's
  amount that player, "that player" ATTACKED_PLAYER). Refused (off): a body
  with something "that player controls" (Gornog: SPECIFIC isn't bound to
  the player attacked), "that many" with it, "those creatures" (as
  before). Single "this creature attacks a player" reads too; Elder Brain,
  Shredder and Owlbear Cub stay off on their bodies. "If you control no
  Thopters other than this creature" (Thopter Assembly): "no other
  Thopters". Refused: "four or more creatures named this" (Biovisionary;
  "named this" isn't a noun the reader has), Reyhan's "dies or is put into
  the command zone, if it had counters ... that many" ("that many" reads as
  the event's amount, not the counters it had).
- **Triggers, list C (23 Dec): enchanted player, "while it has a
  counter", compound "if you control".** "Whenever a creature attacks
  enchanted player" (Curse of Predation, Curse of the Forsaken): `attacked`
  7, the player the source Aura is attached to (CR 303.4b), attacked
  directly. "... while this creature has a -1/-1 counter on it"
  (Bristlebane Battler, Reluctant Dounguard, Moonshadow; "while it has"
  after the source's own event, Encumbered Reejerey): the source's counters
  as `trigger_if`, part of the event (CR 603.2). Refused after the source's
  own leaving (Syr Vondam's "dies ... while its power is 4"). An intervening
  "if you control ..." that the count reader takes only part of now goes to
  the condition reader whole: "an artifact and an enchantment" (Naomi, Kami
  of Terrible Secrets: AND, one artifact enchantment satisfies both), "a
  Desert or there is a Desert card in your graveyard" (Desert's Hold, Sand
  Strangler, Gilded Cerodon, Wretched Camel, Unquenchable Thirst). Refused,
  still off: "no permanents other than this enchantment and ..." (Barren
  Glory), "named this" (Faerie Miscreant, Biovisionary), "that attacked this
  turn" (Warrior's Resolve). "A creature you control attacks a player
  alone" (Yuriko, Blade of the Mighty): attacks alone (CR 506.5) and
  `attacked` 6; Jiang Yanggu stays off on its body.
- **Triggers, list C (23 Dec): "the upkeep of enchanted creature's
  controller".** "At the beginning of the upkeep / draw step / end step of
  enchanted creature's (land's, artifact's, enchantment's, permanent's)
  controller": the step of that player only (CR 303.4, 301.5), new
  PlayerScope ENCHANTED_PERMANENT_CONTROLLER (14002) - the controller of
  the permanent the source is attached to, nobody when it's attached to
  nothing. "That creature" in the body is the enchanted permanent. 21
  cards read whole (Righteous Authority, Lingering Death, Unstable
  Mutation, Cursed Land, Stab Wound, Super Intelligence, Takklemaggot,
  Festering Wound, Slow Motion, Power Taint, ...). Refused, off as before:
  a body that doesn't read whole (Apathy, Erosion, Paralyze, Aggression's
  "if it didn't attack", Soul Tithe keeps its named placeholder), "that
  player may pay ... If they don't" (Mind Whip: the body reads you as the
  payer), and any remembered object other than the enchanted permanent.
- **Triggers, list C (24 Dec): "if it's not their turn", "while you're
  the monarch", "equipped creature attacks the player with the most
  life".** ", if it's not their turn," after a player's own event (a cast
  by a player or an opponent, a draw, life gained or lost): an intervening
  "if" (CR 603.4) on the event's player against the active player (CR
  102.1), NOT EVENT_PLAYERS_TURN (Glademuse, March of the World Ooze,
  Zurzoth's first ability). Refused before a cast trigger's body that says
  "they"/"them" (Scytheclaw Raptor, Adrenaline Jockey: "them" is read as
  the spell). "... while you're the monarch," after the event: IS_MONARCH
  as `trigger_if`, part of the event (CR 603.2, 724) - Regal Behemoth's
  mana trigger, a mana ability (CR 605.1b). "Whenever equipped creature
  attacks the player with the most life or tied for most life" (Seraphic
  Greatsword): dethrone's condition (CR 702.105a) now asks about the attack
  event's creature, the source when there's no event; `attacked` 6, so
  "that player" is the player attacked. Its body ("a token that's tapped
  and attacking that player") is still unread: tokens entering attacking
  aren't built. "Equipped / enchanted creature attacks ..." counts as one
  creature for the attack-target reader.
- **Triggers, list C (24 Dec): "you sacrifice this or another creature",
  "deals damage to a player or planeswalker".** "Whenever you sacrifice
  Kingpin or another creature" (Kingpin, Wilson Fisk; Esoteric Duplicator;
  Effluence Devourer): every creature (artifact) you sacrifice, this one
  too, its own sacrifice seen looking back (CR 603.10a, 701.21a); Kingpin's
  "triggers only once each turn" kept. "Whenever a creature you control
  with deathtouch deals damage to a player or planeswalker" (Vraska, Swarm's
  Eminence): the combat-damage reader's two halves (to a player, to a
  planeswalker) on any damage, combat or not (CR 120.1, 120.2), one event
  per recipient; "that creature" is the damage's source. Refused, still off:
  "while this card is in your graveyard" after a dies event (Furious
  Forebear, Boneyard Scourge: CR 113.6b puts it in the graveyard, but a
  card dying with the creature would hear the event the engines collect
  after the move, where looking back (CR 603.10a) it doesn't); "and when
  you discard this card" (Bartered Cow: the two halves work in different
  zones); "mills one or more cards" (Lo and Li: no per-batch mill event
  read); "a Spirit card or a card with disturb" (Shipwreck Sifters: no
  noun disjunction with a keyword); "whenever you fully unlock a Room"
  (unlocking isn't built).
- **Bodies (24 Dec): "that player may pay ... If the player does / If
  they don't".** "If they do", "if the player does", "if that player does"
  are read as IF_YOU_DO, but only right after one other player's "may pay"
  (a `Stream` flag set by `_effect_run`): the player the instruction names
  chooses and pays from their own mana (CR 608.2d; both engines make them
  the resolution's "you" for the offer), and a payment records whether it
  was made, which is what "if they do" asks (CR 608.2c). Mind Whip (its
  refusal in the enchanted-controller step trigger is lifted), Dance of the
  Dead, Unifying Theory, Mtenda Lion. Refused: Apathy's "may discard a card
  at random. If the player does" (a discard from an empty hand counts as
  done in both engines: DISCARD sets no did-it), Paralyze ("untap the
  creature" isn't read as the enchanted creature), "each opponent may ...
  If they do" (that choice is still the controller's), and every other
  "if they do" (after an instruction that isn't such an offer: unchanged).
- **Triggers, list C (24 Dec): Akim, Wiretapping.** "Whenever you create
  one or more tokens for the first time each turn" (Akim, the Soaring
  Wind): ordinal 1 on TOKEN_CREATED, counted per player for the turn (CR
  603.2); a batch's first token triggers it, the rest of the batch and its
  own Bird don't. Only for any token: "creature tokens" would need each
  token judged as made (F132). "Whenever you draw your first card during
  each of your draw steps" (Wiretapping): FIRST_DRAW_IN_OWN_DRAW_STEP as
  `trigger_if` (CR 504.1, 603.2), not the turn's first card.
- **Bodies (24 Dec): put-into-library-nth-from-top (CR 401.7).** "Put
  <object> into its owner's / your / their library <second ... tenth> from
  the top" is PUT_ON_LIBRARY with `amount2` = N, for one object (a target,
  "it", "this"). Both executors put it with N - 1 cards above it, or on the
  bottom of a library with fewer than N cards (CR 401.7); a card already in
  that library is moved within it. Read now: the God-Eternals (Oketra,
  Kefnet, Rhonas), Ilharg, Teferi, Hero of Dominaria's -3, Oust, Commit,
  Isolation at Orthanc, Chronostutter, Bury in Books, Lost to Legend,
  Synchronized Eviction, Shattered Ego, Enigma Sphinx, Richlau, Gandalf,
  White Rider, Borborygmos and Fblthp, Braided Net (20 changed, all from a
  placeholder or unread to read). Left on the placeholder: "just beneath
  the top X cards" (Unexpectedly Absent), "for each opponent, put up to one
  target ... third from the top" (Riptide Gearhulk), "put that card Nth
  from the top", and "this card from your graveyard" (Bookwurm, Screaming
  Swarm: activated from the graveyard).
- **Bodies (25 Dec): tokens "tapped and attacking that player / that
  opponent" (CR 508.4).** `TokenSpec.attacking_player` holds the player named,
  bound like any "that player": the attacked player in an attack trigger
  (Seraphic Greatsword) or the one being gone through in "for each opponent"
  (Stampede Surfer, Endless Foot Assault). Both executors make it attack
  that player if that player is an opponent of the token's controller (Python
  `create_tokens(defender=)` / `enter_attacking(defender=)`, TS `createTokens`
  `defender`); otherwise it enters tapped and isn't attacking. Left unread:
  "that player or a planeswalker they control" (Adeline: the controller's
  choice, which no agent is asked yet), "that attacking player creates"
  (Combat Calligrapher, Ellie), "whenever you attack a player" (Soaring
  Lightbringer: its trigger) and Ainok Strike Leader's "and/or" trigger.
  Python's REPEAT doesn't go through players one at a time for "for each
  opponent", so Stampede Surfer makes no tokens there; this is tested in TS
  only.
- **Targets (25 Dec): move-described-target, first part (CR 115.1).** The
  noun reader reads "that's one or more colors" as coloured (CR 105.2;
  Reach of Shadows, and outside this placeholder Ugin, the Spirit Dragon's
  -X, Ugin, the Ineffable, Ugin, Eye of the Storms, Ugin's Construct,
  Devourer of Destiny, Peter Parker's web-slinging grant): 8 from unread or
  a placeholder to read, and Titans' Nest from one unread name to another.
  Lists of negations ("non-Vampire, non-Werewolf, non-Zombie", Victim of
  Night, Power Word Kill) are the coordinator's `_another_negation`.
  Still on the placeholder (76 cards where it's the only blocker):
  flicker "with a +1/+1 counter on it" (Daydream, Spaceshift, Planar
  Incision; returning with counters is its own placeholder), "spell or
  permanent" (Venser, Shaper Savant, Divide by Zero), "card with flashback
  you own from exile" (Rootcoil Creeper, Runic Repetition), "all other ...
  with the same name" (Maelstrom Pulse, the Echoing cycle), "enchanted
  permanent" as a target (Venomous Vines, Cut the Earthly Bond), "power or
  toughness 4 or greater", "non-outlaw", and the "if it ..." checks at
  resolution (Fatal Push, Prismatic Ending).
- **Triggers, list B (23 Dec): "blocks a creature", "blocks or becomes
  blocked by a creature".** New event BLOCKS_CREATURE (18021), emitted by
  both engines once for each (blocker, attacker) pair with the attacker as
  its source (CR 509.3b); "blocks or becomes blocked by a creature" is
  BLOCKS_CREATURE | BECOMES_BLOCKED_BY (509.3b, 509.3d), once for each
  creature on the other side, and the body's "that creature" is that other
  creature (the event's source, `trigger_source`). The other creature's kind
  is checked as the block happens (509.3f). 12 cards (Ashmouth Hound,
  Engulfing Slagwurm, Meglonoth, Wall of Frost, Flailing Drake, ...).
  Refused (off, as before): bodies that name the other creature inside a
  delayed trigger ("... at end of combat"), "both creatures", "this creature
  and that creature", counts of creatures (509.3e). Tests:
  `triggers_b_real.test.ts`, `tests/parser/test_trigger_conditions_b.py`.
- **Triggers, list B (23 Dec): what an attacker attacks.** "Whenever [a
  creature] attacks you / you or a planeswalker you control / one of your
  opponents [or a planeswalker they control] / an opponent / a battle"
  (CR 508.3a): TriggerCondition `attacked` (0 none; 1 you; 2 you or your
  planeswalker; 3 an opponent; 4 an opponent or their planeswalker; 5 a
  battle). The ATTACKS event carries the attacked planeswalker or battle in
  `data[0]`; "attacks you" is the player only (506.2, 508.1b). New
  PlayerScope ATTACKED_PLAYER (13020): "that player" after "attacks one of
  your opponents" is the player attacked. 30 cards (Revenge of Ravens,
  Calculating Lich, Gahiji, Circle of Flame, Raking Canopy, War-Trained
  Slasher, ...; Garruk, Apex Predator's emblem too). Refused: "one or more
  creatures attack ..." (one trigger for the declaration, CR 603.2c, whose
  batch "those creatures" neither engine keeps), "attack you and aren't
  blocked".
- **Triggers, list B (23 Dec): "attacks while ...", "attacks the player with
  the most life".** "While" is part of the trigger event (CR 603.2), checked
  as the creature attacks and not again on resolution: only an "if" right
  after the trigger condition is an intervening "if" (CR 603.4). New
  TriggerCondition field `trigger_if` (the TS engine already checked it,
  F98; now in the IR and the Python engine). "Attacks the player with the
  most life or tied for most life" (dethrone's wording, CR 702.105a) is
  `trigger_if` ATTACKING_PLAYER_WITH_MOST_LIFE for the creature itself; new
  ConditionKind YOU_HAVE_MOST_LIFE (2201) for Preacher of the Schism. 15
  cards. Refused: Kirk, Enterprising Captain ("total power" reads as a
  reference back), "the player with the most life" for another creature.
- **Triggers, list B (23 Dec): "becomes the target of a spell or ability [you
  control] for the first time each turn".** TARGETED with `ordinal` 1,
  counted per object this turn (a new object is a new id, CR 400.7): by
  your spells and abilities with "you control", else anyone's (CR 603.2);
  an opponent's spell doesn't count toward "you control". 14 cards (Heartfire
  Hero, Emberheart Challenger, Angelic Cub, Mouse Trapper, ...; bodies still
  decide: Glyph Keeper's "counter that spell or ability" stays off).
  Refused: "a spell or ability an opponent controls for the first time",
  "a spell for the first time".
- **Triggers, list B (23 Dec): the other creature in a delayed trigger.**
  "Whenever this creature blocks [or becomes blocked by] a creature, destroy
  (return, gain control of, deal 1 damage to) that creature at end of
  combat": the delayed ability is about the other creature, fixed as the
  block trigger resolves (CR 603.7c). Its DELAYED_TRIGGER effect now names
  it (`targets` = the trigger source) and both engines make it what the
  delayed ability remembers; inside, "that creature" is the remembered
  object, and if it has left the battlefield by end of combat nothing
  happens (603.7c, 400.7). 15 cards (Cockatrice, Thicket and Rock Basilisk,
  Gorgon Recluse, Tangle Asp, Kaijin, Wall of Tears, Tolarian Entrancer,
  Sawtooth Ogre, ...). Refused: a delayed body that already remembers
  something else ("it", "its controller") or names the other creature other
  than as what an instruction acts on; Venom's "the other creature", Basalt
  Golem, Infinite Authority, Battering Ram (bodies not read).
- **Triggers, list B (23 Dec): "one or more creatures attack you".** One
  trigger for the declaration if at least one creature is declared
  attacking you (CR 603.2c; as "whenever [a player] is attacked", 508.3b):
  ATTACKS `batched` with `attacked` 1, folded into one trigger per event
  batch. 2 cards (Orim's Prayer, Reveille Squad). Refused: a body naming
  "those creatures" (Sabotage Strategist: the batch isn't kept by either
  engine), "one or more creatures attack one of your opponents" (Frenzied
  Gorespawn, Frontier Warmonger, Firkraag, Squall: whether that is one
  trigger or one per opponent attacked isn't settled by the CR text, and
  "those creatures" again), Coveted Jewel ("and aren't blocked").
- **F132 (23 Dec): an ordinal that names what it counts.** "Whenever an
  opponent casts their first noncreature spell each turn" fires on that
  player's first *noncreature* spell this turn, not their first spell (CR
  603.2: the ability's own words); both engines counted every spell, so a
  creature spell first switched Esper Sentinel off for the turn. Now
  `isNthThisTurn` / `_is_nth_this_turn` count, for an ordinal with a
  subject, only this turn's events of that kind by that player about
  something the subject matches, each as it was then: TS `turnObjects`,
  Python's new `Game.turn_objects` (CAST_SPELL and ATTACKS, characteristics
  taken when the event happened; cleared with `turn_history`). The spell is
  on the stack when it becomes cast (CR 601.2i), so it is judged then; one
  that resolved or was countered since still counted, spells cast before
  the permanent arrived count, and a copy put on the stack was never cast
  (CR 707.10). The same bug hit "whenever this creature attacks for the
  first time each turn" (Aurelia, Fear of Missing Out): every attacker the
  player declared counted, so another creature earlier in the declaration
  used up Aurelia's first attack; it now counts this creature's attacks.
  Cards: Esper Sentinel (condition; its effect is still unread), Shadow in
  the Warp, The Frightful Four, Queen of Dale, Valeria Richards, Tuvasa,
  Arcane Bombardment, Double Vision, Kalamax, Psemilla, Aquatic Alchemist,
  Zenith Chronicler, Torgal, Lady Loki, Sapphire Collector ("second ... in a
  turn"), The Fantasticar ("fourth", now read). Refused in the parser: a
  noun that couldn't be judged from the spell as cast (anything outside
  what `_known_afterwards` keeps, or a mana value / power compared with
  something other than a number, e.g. "of the chosen type", "greater than
  this creature's power"; no printed card yet). Not touched: Sevinne ("from
  your graveyard", unread as before), Discreet Retreat ("outlaw spell"
  isn't a noun the reader knows), "draws their second card" (no noun). Not
  scaled by a loop shortcut: Python's `turn_objects` keeps only the cycles
  actually played.
- **"Instead", group 1 (23 Dec): read as a CONDITIONAL with otherwise, not
  built as placeholders** (`effect-instead-if`, `damage-amount-instead-if`,
  `alternative-effect-if`). The parser already folded "If X, Y instead"
  into the instruction before it (CR 608.2c: asked once, as it is followed;
  only that instruction replaced). New: (1) the condition written after
  ("Y instead if X", Tragic Slip, Feed the Clan); (2) "it deals 4 damage
  instead" with no recipient: the damage before it with another amount, to
  the same one target, chosen once by the conditional (Galvanic Blast,
  Court of Ire); (3) an instant's or sorcery's ability-word paragraph that
  does something instead joins the paragraph before it, both being one
  spell ability (CR 113.3a; Galvanic Blast's metalcraft, Fiery Impulse's
  spell mastery). 34 cards newly read, no read card changed (text search
  over every card with "instead"): Tragic Slip, Galvanic Blast, Court of
  Ire, Burst Lightning, Unholy Heat, Demonic Counsel, Traverse the
  Ulvenwald, Far Wanderings, Groundswell, Winds of Qal Sisma, Grizzly Fate,
  Join the Dead, Feed the Clan, That's Rough Buddy, Chandra's Triumph,
  Predator's Howl, Hunger of the Howlpack, Fiery Impulse, Brimstone Volley,
  Voltage Surge, Invasive Maneuvers, Frost Bite, Roil Eruption, Tragic
  Fall, Mysteries of the Deep, Firecannon Blast, Shivan Fire, Tomb Hex,
  Might Beyond Reason, Mirran Mettle, Cackling Flames, Raka Sanctuary,
  Thermal Blast, Planetary Bombardment. Refused: a condition about "that
  ..." when the conditional holds a damage target (Akoum Hellkite's "if that
  land is a Mountain" would ask about the target; Burning Hands too), a
  replacement that drops the duration (Festering Newt's "gets -4/-4
  instead"), "X plus 2 damage" (Crater's Claws: the amount isn't read), and
  conditions not read (Slaying Fire's mana spent, Summary Judgment's main
  phase, Plasma Bolt's "or a spell was warped", poison counters).
- **"Instead", group 2 (23 Dec).** The same fold, three more shapes: "return
  that card to the battlefield instead" after "return target ... card ...
  to your hand" (one card, another destination: Stitch Together, Aerith,
  Doctor Jane Foster, Shepherd of the Clouds, Zuko's Conviction); another
  kind of instruction when the one before it is the only instruction there
  is and nothing is referred back (Withering Curse's "destroy all creatures
  instead", Overcooked; not after "you may", a choice, "unless", a
  sequence or a delayed trigger, where how much it replaces is open);
  "create five of those tokens instead" (the same token, another number:
  Gather the Townsfolk, Safana, Saproling Migration, Increasing Devotion,
  Conqueror's Pledge, Conquest Mission); and "it deals 3 damage to each
  opponent instead" after the source's own untargeted damage, "it" being
  the source (The Destined Black Mage, Cinderclasm; Rowan's "she deals").
  15 cards newly read, none of the cards already read changed. Refused:
  Epicenter ("all lands they control": each player's own), Court of
  Ardenvale ("that permanent card" isn't read), Stubborn Denial (the
  counter is inside "unless": left for the UNLESS_PAYS work).
- **damage-amount-increase (24 Dec): read by the amount-replacement grammar,
  not built as a placeholder** (CR 614.1a, 701.10g; each applies once, CR
  614.5; ordered against a prevention by the affected player, CR 616.1).
  New wordings: "double all damage <source> would deal" (Wolverine,
  Mjolnir, Raphael, Absorbing Man and Titania, Collective Inferno's chosen
  type); "this turn" after the event, from an activated or chapter ability
  or a spell, lasts the turn (CR 611.2a: Goblin Goliath, Quest for Pure
  Flame, The Flame of Keld, Blind Fury, Rankle and Torbran's third mode);
  "plus X" is the X paid, worked out as the ability resolves (CR 107.3,
  608.2h; Taii Wakeen) - refused in a static, and an unworked amount makes
  no replacement in either engine; "while <condition>" after the event
  (The Rollercrusher Ride's delirium); "enchanted player" as the recipient
  (Curse of Bloodletting: the replacement's recipient check now passes its
  source, CR 303.4b); "a creature, battle, or opponent" (Disciples of the
  Inferno). 20 abilities in the pool: 14 read, none of the cards already
  read changed. Unread: Fated Firepower ("plus an amount equal to the
  number of fire counters"; "plus an" was being taken as plus 1 and is now
  refused), Hawkeye ("plus X, where X is its power", each source's own),
  Obosh (odd mana value), Sawhorn Nemesis (the chosen player), Overblaze
  (a targeted source), Pyromancer's Gauntlet (two kinds of source),
  Lightning, Army of One ("that player" from the trigger, for a lasting
  effect: F135), Don't Try This at Home ("hot").
- **player-gets-counters (24 Dec): read by the grammar** (CR 122.1). "You
  get an experience counter" is ADD_EXPERIENCE (11 abilities: Meren, Mizzix,
  Daxos, Ezuri, Kalemne, Toph, the Avatar masters ...); energy by number
  ("you get six {E}"), "that many {E}" (the trigger's amount) and "an
  amount of {E} equal to <value>" are ADD_ENERGY (CR 107.14: Aethertide
  Whale, Sphinx of the Revelation, Robobrain War Mind, Peema, Scurry of
  Gremlins, Aetherflux Conduit, Electrosiphon); rad counters are a new
  instruction, ADD_PLAYER_COUNTERS with the kind in `counter_type` (CR
  728.1: Mirelurk Queen, The Wise Mothman, Screeching Scorchbeast, Glowing
  One, Infesting Radroach, Nightkin Ambusher, Acquired Mutation, The Master,
  Vault 12), done by givePlayerCounters (TS) and Player.add_counters
  (Python). 29 of the 33 abilities read; none of the cards already read
  changed. Unread: Azula ("for each player who discarded a card this
  turn"), Feral Ghoul ("equal to its power", the dying creature's), Norn's
  Decree ("that opponent"), Necrogen Rotpriest ("an additional poison
  counter").
- **20 Dec, late:** F104 (Isshin also doubles "whenever you attack"
  triggers: ATTACKERS_DECLARED with at least one attacker; test with Araña).
  And mana abilities' activation conditions are now honoured when paying
  (CR 602.5b; `manaOptions`): Mox Opal, Spire of Industry, the station
  thresholds on The Eternity Elevator and Uthros, Lavinia's "only during an
  opponent's turn". Unlock review: 123 of 208 user games differ (36
  winners): those cards are in the user's decks and used to pay regardless.
- **Built: `prevent-damage-if-would-be-dealt`** (22 Dec; Gisela, Temple
  Altisaur, Reidane, Rem Karolus, Djeru, Orbs of Warding, Heart-Shaped Herb,
  Hyperion, Urza's Armor, Guardian Seraph, Plated Pegasus, Hedron-Field
  Purists, Shield of the Realm, Protection of the Hekma, the five Spheres,
  Daunting Defender). CR 615.1a, 615.6: "If [source] would deal [combat]
  damage to [recipient], prevent N of that damage / that damage" become
  static PREVENT_DAMAGE effects (amount N, not a shield: each event, CR
  615.7 is for spell-made shields). New in replacement.ts: `preventShare`,
  "half that damage, rounded up" (Gisela) and "all but N" (Temple
  Altisaur). Sources: "a source [an opponent controls]", a coloured source
  (any zone), "a spell" (on the stack, CR 112.1), "a creature" / "an
  artifact" (permanents, CR 109.2). Gisela's halving against a doubling is
  ordered by the affected player (CR 616.1, the agent's
  `orderReplacements`). Unread: Thunderstaff ("As long as ..."), Cover of
  Winter and Shield of the Avatar (X), Callous Giant ("3 or less"): 21 of
  25 texts (20 of 24 distinct wordings). Test: `prevent_some_real.test.ts`; its cards' IR is in
  `engine/test/rules/fixtures_damage/` (`addRealDocuments`), since
  schema/fixtures is others' to regenerate.
- **Built: `damage-redirect`, the static wordings** (22 Dec; Pariah,
  Pariah's Shield, With Great Power . . ., Protector of the Crown, Empyrial
  Archangel, Palisade Giant, Ancient Adamantoise). CR 614.9: "All damage
  that would be dealt to you [and other permanents you control] is dealt to
  this creature / enchanted creature / equipped creature instead" is a
  static REDIRECT_DAMAGE whose destination is read as the damage would be
  dealt (`redirectRule` "self" / "host"); if that permanent has left the
  battlefield or is no longer a battle, creature or planeswalker, the
  effect does nothing (CR 614.9). dealDamage deals the redirected damage to
  the new recipient (same source, still combat damage if it was); then the
  other replacements are asked again (CR 616.2) and each applies once (CR
  614.5), so Pariah with Urza's Armor is the affected player's order (CR
  616.1): 3 or 2 to the creature. Unread: the targeted and "this turn"
  spells (Mirror Strike, Kor Chant, Harm's Way, Captain's Maneuver ...),
  the untapped Bodyguards, Treacherous Link (to a player): 7 of 21 texts (4
  of 17 wordings). Test: `damage_redirect_real.test.ts`.
- **Rules session, hand-over (25 Dec, late).** Mox Diamond is already
  built (e7b193a). `unless-name-is-shared` dropped as the auditor asked.
  I'm stopping here: this session re-reads about 900k tokens per step, so
  a fresh builder will do the rest of the list much more cheaply. Notes
  for whoever takes it:
  - `mana-at-next-main-phase` (Mana Drain): needs the countered spell's
    mana value kept with the delayed trigger (CR 603.7c: it uses the
    value as it was when the delayed trigger was created).
  - "Spend this mana only to ...": the engine already carries riders on
    mana (mana/pool.ts ManaRider, dummies.ts tagMana / withColourLimit),
    so an engine half means extending the rider with a spending filter
    checked where the mana is spent (CR 106.6). In today's census most
    of these texts are still `unread-*` or sit inside quoted abilities
    (`group-has-quoted-ability`, `attached-object-static`), so most of
    the work is on the parser side.
  - `enters-tapped-unless-early-turn` (Starting Town): the kernel has
    only the game's turn number; it needs a count of each player's own
    turns (CR 500.1 / 103.8 for who starts).
  - `protection-from-chosen-or-each`: Commander's Plate's text overlaps
    attached-object-static; Order of the Stars needs the colour chosen as
    it enters (as-enters-do).
- **Built: `stated-replacement-effect`, the "would enter ... instead"
  wordings** (25 Dec). Mox Diamond ("If this artifact would enter, you may
  discard a land card instead. If you do, put this artifact onto the
  battlefield. If you don't, put it into its owner's graveyard."), Lotus
  Vale / Scorched Ruins ("sacrifice two untapped lands"), Heart of
  Yavimaya, Kjeldoran Outpost, Lake of the Dead, Balduvian Trading Post,
  Soldevi Excavations ("sacrifice [an untapped] <basic type>"). CR 614.1a,
  614.12: the card's own replacement, applied as it would enter from any
  zone (zones.ts moveObject). Unpaid: its owner's graveyard; a land
  played that way still uses the land play (CR 305.2). Mox Diamond's "may"
  defaults to discarding a land card when there is one; a sacrifice
  without "may" is made when possible (CR 101.3), tapped lands first.
  Doubt: token copies of these cards aren't covered (the hook reads only
  cards). Refused: the other 65 stated-replacement texts. Test:
  `enter_instead_real.test.ts`.
- **attack-requirement, engine form (25 Dec), for the parser to read into.**
  DUMMY rule `attack-requirement` with `targets` (a target, or a group such
  as "creatures your opponents control", read as for any effect on
  objects) and the text ending "attack(s) this turn if able". As it
  resolves, the objects then on the battlefield get a requirement until
  the turn ends (CR 508.1d; CR 611.2c, so a creature that arrives later
  is not bound). The engine keeps it in the turn's history, keyed by the
  object's entry: losing all abilities doesn't end it, and a new object
  after a zone change doesn't have it (CR 400.7). combat.ts `mustAttack`
  reads it. Refused: "attacks you", "attacks target opponent", "attacks or
  blocks", "each combat", and any text without `targets`. The kind is not
  in IMPLEMENTED_DUMMIES / ENGINE_IMPLEMENTED yet, because no IR has
  `targets` today; add it to both lists and to UNDERSTOOD
  (`attackRequirementThisTurn`) with the parser change. Test:
  `attack_requirement.test.ts` (hand-built IR).
- **Built: `action-amount-replacement`, the token wordings** (25 Dec).
  Academy Manufactor ("If you would create a Clue, Food, or Treasure
  token, instead create one of each": each such token becomes one of each,
  so two Manufactors make three of each, and two Foods make two of each)
  and Bilbo ("... a Food token, instead create a Food token and a Treasure
  token": one Treasure per Food). They join Peregrin Took / Xorn /
  Chatterfang in `extraTokensInstead`'s rounds: CR 614.1a, 614.5 (each
  once per event), 616.1f (the modified event is checked again). Refused
  (10 texts): Ashiok, Eligeth, Flitwing, Ichor Elixir, Jinnie Fay,
  Kenessos, Geordi La Forge, Melira, ... Test:
  `action_amount_tokens_real.test.ts`.
- **For the parser, no engine work needed (25 Dec):**
  - `upkeep-pay-or-lose` (the five Pacts): read "At the beginning of your
    next upkeep, pay {cost}. If you don't, you lose the game." as
    DELAYED_TRIGGER(your next upkeep)[PAY_COST(cost), IF_YOU_DONT[
    PLAYER_LOSES(you)]]. The engine half has run since 28 Nov
    (`pact_upkeep.test.ts`, hand-built IR, real turns). CR 603.7, 117.3.
  - **Superseded (25 Dec, later):** the engine now keeps the requirement
    itself; see "attack-requirement, engine form" below.
  - `attack-requirement`, "Target creature attacks this turn if able"
    (Basandra, 7 cards) and "Creatures your opponents control attack this
    turn if able" (Bident of Thassa): the engine's attack requirement
    (combat.ts `mustAttack`, CR 508.1d) reads the keyword "Attacks each
    combat if able", so GRANT_ABILITY of that keyword until end of turn to
    the target / the group works today. Doubt: a requirement from a
    resolved effect is not an ability, so a creature that later loses all
    abilities would wrongly lose it; rare, and the auditor may prefer an
    engine flag instead. Iron Golem ("attacks or blocks"), Alluring Siren
    / Dulcet Sirens ("attacks you / target opponent") are not covered.
- **Not done yet from group 1:** `mana-at-next-main-phase` (Mana Drain
  needs the countered spell's mana value kept for the delayed trigger),
  `protection-from-chosen-or-each` (Commander's Plate's text overlaps
  attached-object-static, which another builder holds), `adds-mana-described`,
  `as-enters-do`, `unless-name-is-shared`, `enters-tapped-unless-early-turn`
  (needs a count of each player's own turns; the kernel has only the game
  turn number), `stated-replacement-effect`.
- **Built: `discards-counted-cards`** (25 Dec). Windfall, Whispering
  Madness ("Each player discards their hand, then draws cards equal to the
  greatest number of cards a player discarded this way") and Dark Deal
  ("... discards all the cards in their hand, then draws that many cards
  minus one"). CR 701.9a ("this way" counts the cards discarded), CR 101.4
  (the discards happen at once; draws then go in APNAP order). Refused (5
  texts): Arcane Omens, Awaken the Erstwhile, Forget, Mind Burst,
  Skullscorch. **For the parser:** these one-line sorceries come through
  as a STATIC ability (kind 3), not a SPELL ability, so the engine reads
  them in `spellStaticsAsItResolves` (the Shadow of Doubt path). If the
  parser gives them as SPELL abilities, `resolveDummy` handles them too.
  Test: `discards_counted_real.test.ts`.
- **Built: `draw-more-instead`, `draw-replacement`** (25 Dec). CR 121.6 /
  614.11: each single draw is checked for a replacement before it happens
  (`drawSingle` in actions.ts, `replaceDraw` in dummies.ts), also with an
  empty library (CR 121.6a). CR 614.5: an effect replaces a given draw once;
  the draws it makes can still be replaced by others (two Archives: four
  cards). Read: "If you would draw a card[ while you have no cards in hand |
  while your library has no cards in it | except the first one you draw in
  each of your draw steps], draw two cards instead / you win the game
  instead / skip that draw instead / instead you draw two cards and you
  lose 1 life", and Notion Thief's opponent wording. Refused (ability stays
  off): Quantum Riddler, Alms Collector, Asmodeus, Hullbreacher, Obstinate
  Familiar, Ormos, Plagiarize and the other draw-replacement texts. CR
  616.1: with several, the player who would draw chooses through the
  agent's `orderDrawReplacements`; with no answer, the first on the
  battlefield applies first (deterministic for replays).
  Test: `draw_replacement_real.test.ts` (Archive, Laboratory Maniac, Notion
  Thief, Phial of Galadriel, each with a case where it must not apply).
- **Built: `maximum-hand-size-change`, `additional-land-plays`,
  `mana-doesnt-empty`** (22 Dec). CR 402.2 / 514.1: Minamo Scrollkeeper, the
  Misers, Thought Eaters, Null Profusion, Necrodominance change the maximum
  hand size used at cleanup (set values first, then changes). CR 305.2:
  Ghirapur Orrery / Storm Cauldron give each player an additional land play
  on each of their turns; Summer Bloom three more this turn (as it
  resolves). CR 500.4: Upwelling keeps all unspent mana as steps and phases
  end, Ashling / Fangorn one colour, The Last Agni Kai red until end of turn.
  Test: `hand_lands_mana_real.test.ts`. Unlock review: 0 errors, 0 differ.
  Stopped here at the auditor's request (22 Dec); next free kinds:
  spell-cost-reduction, alternative-cost, commander-creatures-have,
  draw-replacement, spend-mana-as-any-type.
- **Left for the parser (12 Dec):** `exchange-control` carries no targets
  (they're only in its text; on spells it even sits in a static ability):
  the parser should build EXCHANGE_CONTROL with its two target filters,
  which the engine already runs (CR 701.10). `vote` is free text with
  card-specific outcomes; VOTE (CR 701.38) already runs in the engine.
  `as-enters-choose`: 65 cards, 30 wordings ("an opponent" 10, "a player" 5,
  modal "Khans or Dragons" pairs whose modes are unread); turning it on
  wholesale would make the modal cards wrong, so not yet.
- **Stopped 4 Dec at the auditor's usage cap** (4 batches: encore + myriad,
  plot, impending, champion + compleated). Next: miracle (casts from inside a
  trigger's resolution), then soulbond, devour, backup, sunburst, graft,
  partner-with, training; spree still waits on the parser reading its modes.
- **`approximate-trigger` (unlock 863) is the parser's:** "read the trigger
  condition whole" is a reading, not something the engine builds.
- **`keyword-spree`: the parser's.** Its modes don't read ("+ {1} - ..."
  unparsed). The engine already does spree from IR: a CHOOSE_MODE whose
  `mode_costs` gives each mode's added cost (at least one mode, CR
  702.172a; total_cost.ts, modes.ts). Read it that way and it works.
- `keyword-aftermath` marked built: the engine already did aftermath from
  the keyword (casting only from the graveyard; exiled as it leaves); its
  tests (audit_triage_real F6/F7) failed once the keyword ability was
  switched off, which is how this showed.

## Week of 29 Nov: audit gaps and the grammar proposals' engine half

- F73 (c48b80c), F74, F69, F68 fixed; each logged under "TS fixes" in
  audit/AUDIT_LOG.md with its test. F69 found two wider gaps, both fixed
  since: creature types without a catalog (a creature's or kindred card's
  subtypes, other card types' aside; amplify and the shared-type combat
  check matched nothing before) and changeling (every creature type in
  `hasSubtype` and filters).
- **Counter into exile:** COUNTER_SPELL honours `effect.zone` (exile; the
  library on top, or bottom with keyword "bottom"); no zone = graveyard.
  Test: `counter_destination.test.ts`. **For the parser:** emit
  `zone=EXILE` on the COUNTER_SPELL for "countered this way, exile it
  instead" as proposed; the engine is ready.
- **PLAYER_LOSES** has an executor already; nothing to do.
- **Pact upkeep:** the engine runs the proposed IR as it is
  (DELAYED_TRIGGER[PAY_COST, IF_YOU_DONT[PLAYER_LOSES]]): pays on my next
  upkeep if able, else I lose; not on the opponent's upkeep. Test:
  `pact_upkeep.test.ts` (real turns). **For the parser:** the delayed
  trigger must carry `players` (YOU) for "your next upkeep". Without it,
  it fires at the next upkeep of anyone (I checked: the Pact player then
  loses on the opponent's upkeep). Today "your next upkeep" reads with no
  `players` (Casey Jones, Vigilante: "at the next upkeep"), so those cards
  already fire a turn early in multiplayer or on the opponent's turn.

## Dummy abilities carried out (28 Nov): cbfb1b9, ff7df0e

`engine/src/rules/dummies.ts` gives behaviour to the parser's DUMMY effects
by `rule`, and exports **`IMPLEMENTED_DUMMIES`**:
- `untap-during-others-untap-step` (Seedborn Muse, Unwinding Clock): in
  each other player's untap step, the controller untaps what it names,
  under the usual "doesn't untap" restrictions (CR 502.3).
- `activation-cost-change` (Boseiju, Otawara and the other channel lands):
  `activationManaCost` applies the ability's own amount to the generic part
  (CR 601.2f), so Boseiju's channel costs {G} with a legendary creature.
- `begin-game-on-battlefield` (the Leylines, CR 103.6): after the opening
  hands, starting player first, each may put them onto the battlefield; no
  "enters" triggers. Gemstone Caverns' version for a player who isn't
  starting: a luck counter, and the last card in hand is exiled (fixed
  choice, no agent decides it yet).
- `next-spell-rider` (Mistrise Village, Archway of Innovation, Overmaster,
  Insist, Wand of the Worldsoul, Dark Apostle; 28 Nov): read from the
  dummy's words, "the next [instant or sorcery | creature | noncreature]
  spell you cast this turn can't be countered / has improvise | convoke |
  cascade". The rider waits in `game.spellRiders` (this turn only); the
  controller's next spell that fits takes every waiting rider as it goes on
  the stack (CR 601.2a), so improvise and convoke count when paying, and
  the cost check before casting sees them too. A rewound cast gives them
  back. Cascade becomes a cast trigger. Another wording stays a no-op
  (`spellRiderOf` returns null): **for the parser**, a `spells` filter and
  a `keywords` list on the dummy would let me drop the regex.
  Test: `engine/test/rules/next_spell_rider_real.test.ts`.
- `mana-not-lost` (Birgi, Savage Ventmaw, Klauth, Su-Chi Cave Guard and 10
  more; 28 Nov): "this mana" is what the same resolution's ADD_MANA added
  (`Resolution.manaAdded`); it becomes mana kept until end of turn
  (`ManaKind.untilEndOfTurn`, like firebending's combat mana), kept through
  step and phase ends and lost as the cleanup step ends (CR 500.4).
  Test: `engine/test/rules/mana_not_lost_real.test.ts`.
- `mana-spent-trigger` (Path of Ancestry, Pyromancer's Goggles, Primal
  Amulet, Boseiju, Who Shelters All; 28 Nov): the mana the ability added
  carries the rider (`ManaKind.spentRider`: source and words, so it stays
  apart in the pool). Spent on a spell that fits (CR 601.2h), each unit:
  Path, a trigger to scry 1 (creature sharing a type with the commander);
  Goggles and Amulet, a trigger to copy the spell (new targets allowed);
  Boseiju, the spell can't be countered.
  Hall of the Bandit Lord and Carnelian Orb of Dragonkind: the creature
  gains haste (it follows the spell onto the battlefield; the Orb's until
  end of turn).
  **Not done; for these words the rider does nothing yet:** "it gains riot"
  (Domri, Chaos Bringer) and "enters with an additional +1/+1 counter"
  (Guildmages' Forum). `spentRiderOf` returns null for them. **For the
  parser:** give those two a separate rule name (e.g. `mana-spent-enters`)
  so they still read as not implemented, or leave them and I'll do them.
  Test: `engine/test/rules/mana_spent_trigger_real.test.ts`.
- `mana-colour-limit` (Exotic Orchard, Fellwar Stone, Chrome Mox, Reflecting
  Pool, Mox Amber, Bloom Tender and 15 more; 28 Nov), CR 106.7: the mana
  ability's ADD_MANA is narrowed before it runs, both when it resolves and
  when the payment planner predicts it (`withColourLimit`), by `keywords[0]`:
  could-produce / could-produce-type (what the `targets` permanents' mana
  abilities could make, costs aside; two Exotic Orchards facing each other
  make nothing and don't loop), colours-among (Mox Amber), exiled-card
  (Chrome Mox's imprint, through the link) and one-of-each-colour-among
  (Bloom Tender adds one of each). With nothing allowed it adds nothing.
  Limit: Reflecting Pool offers colorless only when no colour is possible
  (the "any colour" menu has no {C}); a mix of colours and {C} offers the
  colours. Test: `engine/test/rules/mana_colour_limit_real.test.ts`.
  `engine/status/dummy_backlog.md` row set to implemented.
- `protection-chosen-colour` (Mother of Runes, Alseid of Life's Bounty,
  Sejiri Shelter and 25 more; 28 Nov), CR 702.16: as it resolves the colour
  is chosen (the agent's `chooseQuality("color")` if it has one; else the
  colour of the opponents' newest coloured spell or ability on the stack,
  else the commonest colour among their permanents), then it is an ordinary
  grant of "Protection from <colour>" to the targets for the dummy's
  duration. Test: `engine/test/rules/protection_chosen_colour_real.test.ts`.
  Backlog row set to implemented.
- `keyword-storm` (Grapeshot, Brain Freeze, Flusterstorm and 32 more; 30
  Nov), CR 702.40a: as the spell is cast, a trigger copies it once for each
  spell cast before it this turn (all players' spells; counted then), new
  targets allowed; each Storm instance triggers. Test:
  `engine/test/rules/storm_real.test.ts`. Backlog row set to implemented.
- `keyword-hideaway` (Mosswort Bridge, Windbrisk Heights, Spinerock Knoll
  and 12 more; 30 Nov), CR 702.75a: as the permanent enters, a trigger
  looks at the top N, exiles one linked to it (the costliest nonland card;
  no agent chooses yet), the rest to the bottom in a random order. Exiled
  face up: a face-down card has no characteristics here, so it couldn't be
  played later. "The exiled card" reads as `remembered` in exile; with
  nothing remembered the engine now uses what the source exiled (CR 607.2).
  **For the parser:** `linked_to_source` there would be the exact reading.
  Test: `engine/test/rules/hideaway_real.test.ts` (enters, exiles Hill
  Giant, then plays it free at power 10). Backlog row set to implemented.
- `keyword-evolve` (Gyre Sage and 22 more) and `keyword-fabricate` (Angel
  of Invention, Marionette Master and 14 more; 30 Nov): "enters" triggers
  with the dummy as their effect. Evolve (CR 702.100a-b): when another
  creature of its controller's enters bigger in power or toughness, checked
  again on resolution, a +1/+1 counter. Fabricate N (702.123a): N +1/+1
  counters; **Servo tokens aren't offered yet** (no agent choice).
  Test: `engine/test/rules/evolve_fabricate_real.test.ts`.
- `keyword-annihilator` (Kozilek, Butcher of Truth, Artisan of Kozilek,
  Ulamog's Crusher and 11 more; 30 Nov), CR 702.86a: whenever it attacks,
  the defending player sacrifices N permanents (an ordinary per-player
  sacrifice; the cheapest by default). Test: `annihilator_real.test.ts`.
- **`keyword-gift`: not done, on purpose.** The cards' own "if the gift was
  promised" text doesn't read (Dawn's Truce, Into the Flood Maw: unparsed),
  so carrying out the gift alone would only help the opponent. The engine
  already has the machinery: the gift as an additional cost with keyword
  "gift" (`promiseGift` chooses the opponent), `GIVE_GIFT` (the gift, with
  that opponent as "that player") and the paid-cost check. **For the
  parser:** read Gift that way (an AdditionalCost "gift", a GIVE_GIFT
  first, and "if the gift was promised" as the paid-cost condition) rather
  than as a dummy; then it works.
- Before the keyword batch, every registered dummy shape was in `IMPLEMENTED_DUMMIES`. The
  examples in `sim/payload.test.ts` and `tests/ui/test_deckview.py` that
  used mana-spent-trigger as "not implemented" now use a made-up rule and
  expect Path of Ancestry to read as done (parser's tests; changed only
  there).
- Tests: `engine/test/rules/dummies_real.test.ts` (real cards).
- **For the parser:** these eight can report as read (`IMPLEMENTED_DUMMIES`,
  e.g. `parseStatus` treating them as ok, or switch the readings off DUMMY:
  your call). For untap-during-others, the engine reads the dummy's
  `targets` when you give one; without it, it reads the words for "this
  creature/artifact/permanent" and "all permanents/artifacts/creatures/
  lands you control" only. Next on your list: next-spell-rider,
  mana-spent-trigger, mana-not-lost (1 to 2 top-1,000 cards each); say
  which you want first, or send the next ranking.

## Resumed 28 Nov: "that player" in object filters (17bf183)

- Matching takes `thatPlayer`: a filter whose owner or controller is
  SPECIFIC with no player named binds to it (unset: matches nothing, as
  before). Values pass it to counts. resolve.ts `boundPlayer`: the player
  an executor is carrying the instruction out for, else the one player
  chosen earlier, else the trigger event's player. Damage, life gain and
  loss, and per-player sacrifice evaluate per player when their filter
  reads it (`readsThatPlayer`; otherwise unchanged). Trigger targets are
  chosen and checked with the event's player.
- Tests (real cards): All Is Dust, Stronghold Discipline, Acidic Soil,
  Ragavan (exiles the damaged player's top card), Throat Slitter (targets
  the damaged player's creature, and doesn't fizzle).
- **For the parser:** Ragavan's exile works now (your 864afae). Primeval
  Light and How to Start a Riot read with no "target player" (no player
  in the IR, nothing to bind): the reading needs the player target.
  Living Death's sacrifice lost "each player". Cards in the list whose
  "that player" is another target's controller (Public Execution's "each
  other creature that player controls") would need the targeted object's
  controller: not done yet; say which shapes matter most.
- Next (auditor's order): the dummy-ability backlog, then the incremental
  board.

## PAUSED (15 Nov, 19:20 UTC, at the user's request via the auditor)

Stopped before writing any incremental-board code; nothing half-done.
The approved plan (with the auditor's conditions) is the proposal below.
Where it stood, for resuming:
- Design settled: a dirty-object journal next to the epoch
  (`invalidateObjects(game, ids)` typed; `invalidateAllCharacteristics`
  stays global); a partial recompute that runs the existing layer code
  on scope = dirty objects + every object with static abilities, and keeps
  the cached characteristics for the rest; preconditions checked each
  time (no expiry or removal of effects since the cache, every effect's
  amounts constant, no static conditions, filters reading only the object
  itself, `noDependencyPossible` in every layer, no control, CDA or
  perpetual effects); a mode switch off / check (compute both, throw on
  any difference) / on, off by default.
- First typed call sites: `createTokens` (the new token),
  `registerContinuous` for effects with a `specific` target list (those
  targets), and resolveTop's catch-all when the resolving ability's
  effect tree is only MODIFY_PT, GRANT_ABILITY, CREATE_TOKEN, SEQUENCE.
- Then: check mode on the 200 bench games, the user's 1,000 and the Vitest
  suite; turn it on; measure game 9; raise the cap to 5,000.

## Wide boards: what's left, and a proposal (for the auditor)

- Measured and dropped (no commit): starting the lookahead's clones from
  the original's board, trigger-index and restriction caches. Exact
  (identical digests on 26 games) but no gain (52.1 s vs 53.1 s), so the
  clones' first recompute is not the bottleneck.
- Where game 9's remaining time goes: about three full board recomputes
  per token (its own epoch bump, each Ogre Battledriver trigger's
  resolution, the catch-all bump after every resolution), each O(board).
  Every exact shortcut within one recompute is done (0454f23, 7e1d3ba).
- **Proposal: an incremental board, exact by construction and checked.**
  1. Typed invalidation: `invalidate(game, { objects?, global? })` in place
     of the blanket epoch bump, call site by call site (68 sites plus the
     catch-all in resolveTop). Anything not yet typed stays global, so
     each step is safe on its own.
  2. A partial recompute when the only changes since the cached board are
     to listed objects (a token entering, counters, tapping) and the
     effect set is "closed": every effect's amount constant, no filter
     reading other objects or counts, and `noDependencyPossible` in every
     layer. Then only the listed objects are recomputed; otherwise a full
     recompute, as now.
  3. A check mode (tests and the bench): compute both, assert equal. Run
     on the 200 bench games and the user's 1,000 before turning it on.
  Effort: a day or two; risk medium, contained by (3). Expected gain on
  swarms: most of the per-token recomputes become O(1). Median games gain
  little (their time is the bot's decisions and payment planning).
  **Shall I go ahead?** Until then the 500 cap stays, and the parser's AI
  fix (attacking with tokens) is what keeps swarms small.

## For the parser (answers, 15 Nov)

- **F37 engine half: fixed** (85b2113). `componentAmount` takes the
  paying object as its source; for a spell (context.ability === null) X
  is the spell's own, so Toxic Deluge cast with X = 3 pays 3 life as it's
  cast. Your "cast with X = 3" test is a plain `it` now. An ability's X
  isn't on its source permanent, so abilities are evaluated as before.
  Legality offering X: neither engine picks an X above 0 for a spell (the
  bot casts every X spell at 0, in Python too); the action brings the X.
  Choosing X is the AI's (yours) if you want it.
- **F3 `resolvePlayers` in EvaluateOptions: yes, suits me.** Add the
  option in values.ts and wire it in resolve.ts's `evaluateContext` from
  `playersOf` / `referredPlayers` yourself; a one-line change in my file is
  fine, no need to wait for me.
- **Reviewed fb9edb1's engine fixes:** both right.
  `commanderZoneReplacement` skipping the CR 903.9b choice for a commander
  already in the command zone is correct (nobody moving it out would choose
  "instead"). `restrictionPermits`' commander check is right for the usual
  case; note `commander` is a boolean, so "your commander" doesn't check
  ownership (casting an opponent's commander with Jeweled Lotus mana would
  pass). Rare; log it if you like.

## The user's decks: 1,000 games in Node (15 Nov)

Fixture `engine/test/fixtures/user_run_15nov/` (Vraska x2, Muddle, Kilo;
runSeed 0, maxRounds 25), engine at a4f3ccf, `playGame` with SimpleAgent,
60 s watchdog per game:
- **0 crashes, 0 timeouts, 0 runaways** (no TOKEN SWARM, no WORK BUDGET,
  no action budget); every game decided: 954 LIFE, 37 DECKING, 9
  COMMANDER_DAMAGE, 0 stalls.
- Times: median 1.37 s, p99 6.7 s, **max 8.6 s**; nothing over 10 s, so
  nothing to profile. Work: median 59,000 units, max 456,000 (under a
  quarter of the budget). Widest board: 251 permanents.
- The games that hung before F65 (169, 190, 271, 284, 307, 360, 386, 424,
  435, 497, 581) and the web session's 16 (157, 182, 283, 297, 334, 431,
  470, 537, 560, 581, 598, 627, 715, 850, 883, 941) all finish, in 0.6-2.8 s.
- Loops found in 54 games: mostly the bot re-equipping the same equipment
  ("stopped": Lost Jitte 20, Skullclamp 14, Paradise Mantle 14, Wizard's
  Staff 13, Hawkeye's Bow 11, The Reality Chip 3), Pemmin's Aura untaps (5,
  stopped), and real shortcuts: Aura of Dominion's tap-proliferate (3) and
  Sensei's Divining Top with a cast-token trigger (1).

## Loop detection ported; no game runs for minutes (15 Nov)

- **loops.ts** is a port of `mtgfish/rules/kernel/loops.py` (687ef75):
  optional loops are shortcut to their result (CR 732.2a: far enough to
  kill every opponent they can reach, never their controller, never past
  their fuel; re-aimed one opponent at a time), an unstoppable mandatory
  loop is a draw (CR 104.4b), a loop that changes nothing is stopped and
  recorded. `game.loops` lists them; SimpleAgent's activation cap spares a
  loop being re-aimed (`isContinuing`). Tests: `test/rules/loops.test.ts`,
  every case of `tests/rules/test_loops.py` (Sanguine Bond + Exquisite
  Blood to exactly 81 life, and 161 at a four-player table; Zulaport
  Cutthroat under a 30-token wipe is not a loop; the synthetic cycles and
  `decide`'s arithmetic), except the WinReason.LOOP_KILL one (the TS record
  maps loop kills to LIFE, as it maps every life loss). No Python bug found.
  Where Python iterated a set union of keys (arbitrary order), TS uses a
  fixed order.
- **Its effect on the 200 bench games** (674b258 vs 687ef75): outcomes
  identical (163 LIFE, 22 COMMANDER_DAMAGE, 11 TOKEN SWARM, 2 STALL_OUT, 2
  DECKING). 14 digests change because a loop was found: 10 Sanguine Bond +
  Exquisite Blood games shortcut (same winner), 4 Lightning Greaves
  re-equip loops stopped as "changes nothing". The 11 swarm games' digests
  change only by the reworded runaway log line.
- **Work budget** (687ef75, 4d77859): every board computation adds its
  object count to `game.work.units`, shared with the bot's lookahead
  clones; past `WORK_BUDGET` (2,000,000) the priority loop stops the game
  as a runaway ("WORK BUDGET <top of stack>"). Deterministic, so replayable.
  Bench: finished games use median 42,000 and at most 600,000 units (about
  22 us each here); game 9 used 1.35 million.
- **F65 follow-up (auditor's (b)):** paying.ts:533, triggers.ts:195,
  resolve.ts:2235, stack.ts:129 and values.ts:211 read `supersededBy` one
  step and then check `isLive`, which a self-linked husk never is: no loop,
  no change needed.
- **For the auditor:** I can't run the web session's 16 hanging seeds: the
  user's decks (Archidekt 27600141, 26926766, 26074514) aren't in the repo.
  If you commit their RunSetup JSON (e.g. under `engine/test/fixtures/`), I'll
  run them in Node.

## Speed on wide boards (auditor's top priority, 15 Nov)

Three exact optimizations (0454f23, 7e1d3ba, 5df22d0). **All 200 bench
games give identical digests** before (1d6b8df) and after (5df22d0).
- Finished games: median 1.15 s -> 0.98 s (-15%); total 304 s -> 243 s.
- All 200 games: 478 s -> 309 s (-35%).
- Swarm games (stopped at the 500 cap): game 9 79 s -> 19 s; 70 19 s ->
  6.9 s; 107 13.7 s -> 5.4 s; 184 10.4 s -> 2.8 s; 187 12.0 s -> 4.9 s.
- What changed:
  - layers: an effect is applied only to the objects its filter names; the
    CR 613.8 dependency search pairs only effects that can meet, walks the
    smaller side, skips objects where B changed nothing A's filter reads,
    and is skipped outright when every effect in a layer only changes P/T
    or only adds abilities and no filter there reads those fields;
    `dependsOn`'s "what it does" comparison was dead (it reads the game,
    never the characteristics handed to it) and is gone;
  - casting: each permanent's cost-changing and stack-granting statics are
    read once per epoch, not once per card in hand per listing; granted
    keywords are one object per word, so grants compare by reference.
- **Not reached: game 9 under 5 s.** What's left is the number of full
  board recomputes: about three per token (the token's own epoch bump,
  each Ogre Battledriver trigger's two effects, the catch-all bump after
  every resolution), each O(board). An incremental board needs every
  mutation to say what it changed (68 invalidation sites plus the
  catch-all in resolveTop, which tapping, counters and other live fields
  rely on). That's a redesign; I'd rather agree the plan first.
- **Median-game hotspots now:** the bot's `decide` is ~48% (legalActions
  27%, of which payment planning in `affordable` ~9%; the lookahead
  `project` 21%), board recomputes ~33%, trigger collection ~14%.
- **The cap stays at 500 for now.** Swarm cost grows with the square of
  the board, so a game run to 5,000 permanents would take many minutes at
  today's speed. Raise it once the parser's AI fix (attacking with
  tokens) keeps swarms small; then I'll rerun the bench and report how
  often the cap is hit.

## Token swarms: the cap (1d6b8df) and the bench after it

**200-game bench** (same decks, runSeed 20261114, maxRounds 25, Node,
SimpleAgent, 90 s watchdog), engine at 1d6b8df:
- **0 crashes** (F63 and game 63's hang are fixed on the parser's side).
- Endings: 129 LIFE, 47 COMMANDER_DAMAGE, 5 DECKING, 5 STALL_OUT (the
  100-turn cap), **14 TOKEN SWARM runaways (7%)**, all Krenko, Mob Boss:
  games 9, 27, 33, 40, 47, 70, 77, 102, 107, 117, 155, 173, 184, 187. No
  game hit the watchdog.
- Finished games: median 1.15 s, p90 3.0 s, slowest 11.6 s. The widest
  finished game peaked at 422 permanents (p99 388, median 55), so the cap
  of 500 stops only the swarms.
- Game 9 (seed 1673232466) still takes 79 s to reach the cap: Ogre
  Battledriver's continuous effects make each step costly on a wide board.
  Games 70 (19 s) and 107 (14 s) are the next slowest.
- **Runaways are their own line** (this commit): the record's win reason
  is `RUNAWAY` (new; Python had none), and `buildReport` counts them in
  `runawayGames` and `winReasons.RUNAWAY`, never in `stalls` (Python
  counted them as stalls). `report.runaways` still names what was stopped.
  - **For the web session:** `webapp/src/results.ts` passes `stalls`
    and `win_reasons` through; `runawayGames` isn't in the payload yet, and
    main.ts's note only mentions stalls. Worth a line such as "N games
    stopped as runaways (Krenko, Mob Boss)".
- **Cheaper steps on wide boards (layers, this commit), exact:** an
  effect is applied only to the objects its filter names (as the
  dependency probe already did), the dependency search pairs an effect
  only with effects that change what it can reach, and each pair walks the
  smaller side. Same digests on 26 games (0-23, 102, 117, and game 9's
  b30cd7d31ff179bb). Those 26 games: 104 s -> 84 s in all; game 9 67 s ->
  41 s. What's left in game 9 is board recomputation itself (each token
  invalidates the board; broad effects such as anthems are matched against
  every object each time), which needs an incremental board, a larger
  design change.
- Next (the auditor's (c), after the open findings): make a step cheaper
  on wide boards, then raise the cap. Leads: the parser's profile (per-token
  trigger collection recomputes the board; the bot's lookahead clones the
  big board).

## Rules findings in TS: triage and fixes (ROADMAP "Now, in parallel")

Tests: `engine/test/rules/audit_triage_real.test.ts` (real cards; 44
fixtures added to `schema/fixtures.txt`) and `audit_findings.test.ts`
(hand-written IR). Fixes are logged in AUDIT_LOG.md under "TS fixes".

**Fixed now, in TS:** F28 overload (b28f152), F62 MOVE_ZONE to the library
(3ceafeb), F64 VOTE (3ceafeb, marker out), karoo lands (c4232df: Coral
Atoll-style "unless you return a land" could never be paid).

**Already fine in TS** (fixed in Python before the port), each with its
test:
- F8 modular by LKI: "F8" (Arcbound Worker's counter reaches Ornithopter).
- F15/F19 granted triggers: granted_triggers_real (Abnormal Endurance).
- F22 granted undying/persist return once: granted_triggers_real (Mikaeus),
  audit_triage_real "F22" (Rattleblaze Scarecrow).
- F27 protection from a colour: "F27" (Bolt targets White Knight).
- F29 "you may pay. If you do": pay_if_you_do_real.
- F30 simultaneous deaths: "F30" (Damnation + Blood Artist + 4 Bears: 5
  triggers).
- F32 can't be regenerated: "F32" (Wrath of God vs Drudge Skeletons).
- F35 Doubling Season and loyalty: "F35" (Liliana Vess enters with 10).
- F36 Rest in Peace: pay_if_you_do_real.
- F41/F52 cast triggers and intervening-if: "F41/F52".
- F42 goad ends: "F42".
- F51 N targets: target_counts_real (Wicked Pact, Ulamog).
- F53/F53b player protection, hexproof: "F53/F53b".
- F54 echo, cumulative upkeep: "F54" (unpaid: sacrificed; accepted: the
  Mountains are tapped).
- F55 Sly Instigator goads: "F55".
- F56 Force of Will's alternative cost: alternative_costs_real.
- F57 bestow needs a creature: "F57".
- F60 Curse attached to nothing: "F60" (fixed as reported; note the Curse
  is cast with no target and attaches to its caster, a separate gap).

**Second batch, all already fine in TS** (audit_triage_real, "second
batch"): F5 jump-start (mana and a discard, then exiled), F6/F7 aftermath
(Dusk from hand only; Dawn from the graveyard, then exiled), F11 crew
can't tap the Vehicle itself, F12 buyback offered (Capsize), F13
Phyrexian life down to 0 (Gitaxian Probe at 2 life), F20/F23 copies
retarget through `chooseNewTargets` (Twincast; SimpleAgent has it), F24
replicate paid twice (Pyromatics), F26 granted conspire
(commander_free_and_conspire_real), F39/F47/F48/F50 convoke and delve
(Siege Wurm from lands + Bears and from 7 Bears; Stoke the Flames with
green Bears refused; Treasure Cruise from 1 Island + 7 cards; Rosemane
Centaur with Watchwolf first), F40 mana spent (Treasure Cruise, 3 Islands
+ 5 delved: 3), F45 emerge needs its colour.
- F16: replicate copies may retarget (`paid_costs.ts` sets
  MAY_CHOOSE_NEW_TARGETS); blitz's draw is a granted ability (`paid_costs.ts`);
  warp is cast from hand only (the IR's builder sets the zone). By code
  reading; no board test.
- F2 (WARN, enlist then the total cost to attack as one): by code reading
  (`combat.ts` declareAttackers: enlist first, then the locked-in total);
  no board test (no enlist card in the fixtures).
- Also fixed with F28: overload is offered with nothing to target (it has
  no targets, CR 702.96b).

Every rules-owned finding in AUDIT_LOG.md is now triaged. Open: none of
the listed rules findings reproduces on the TS engine after the fixes
above. (F38 was the Python Sandbox; F1 Sandbox.put; not engine findings.)

## Bench: 200 games through `rulesEngine` (auditor's ask)

The four bench decks from `schema/samples` (aggro, combo, control, stax),
runSeed 20261114, maxRounds 25, played in Node by `playGame` with
SimpleAgent, games 0-199, with a 90 s per-game watchdog (an `opts.watch`
that throws). Engine at ce0b202. To reproduce one game:
`playGame(setup, index, seedFor(20261114, index))`.

**Outcomes:** 124 LIFE, 44 COMMANDER_DAMAGE, 5 DECKING, 5 STALL_OUT (games
39, 85, 94, 143, 198: the 100-turn cap, i.e. 25 rounds; no loop draw).
No runaways and no loop draws. Median game 1.1 s, p90 2.4 s, slowest
finished game 81 s. Median 50 turns.

**Rerun after the parser's F63 fix (20610f4):** 9 of the 10 now finish
(55, 57, 73, 103, 142, 144, 149, 157, 194). **Game 63 (seed 3756024319)
now hangs instead**: turn 52-54, only ~50 permanents, still going at
90 s. Profile: 92% in declareAttackers -> attackCosts -> `affordable` ->
canPayCost -> planPayment -> canProduceFor -> search -> pays ->
`findPayment` -> `branches`. An unpayable attack tax of 12+ Phyrexian
symbols makes each `findPayment` walk all 2^12 branches before it fails,
the mana planner's search calls it for each candidate, and `affordable`
asks again after dropping each attacker. Python raised here, so this
hang is new with the fix. **For the parser** (mana/payment.ts is
yours): a cheap necessary check before the branch loop would end it,
e.g. fail at once if the pool's total plus what life can cover is less
than the cost's minimum, or prune branches whose life already exceeds
the budget in bulk. I've left payment.ts alone.

**Crashes (before the fix): 10, all F63** (`RangeError: unreasonable number of hybrid
symbols in a cost`, via findPayment <- canPayCost <- affordable, the attack
costs). Games and seeds: 55 (114627385), 57 (253192874), 63 (3756024319),
73 (3349215499), 103 (3740255445), 142 (4085659038), 144 (3216302316),
149 (152809110), 157 (3415405777), 194 (766788920). The parser has it in
mana/payment.ts. **No port-introduced crash** was found.

**Slow games: 12 hit the 90 s watchdog**, every one a token swarm
(Krenko, Mob Boss doubling its goblins): games 9 (1673232466), 27
(1046943031), 33 (1135086036), 40 (3870538508), 47 (3942470300), 70
(734201371), 77 (3471723094), 107 (3215577216), 155 (413110111), 173
(4250891339), 184 (1731394866), 187 (3714759409). They had 800-5800
permanents at turn 37-67. None is a loop: the game keeps advancing,
every step costs more.
- Profile of game 33 (60 s): 70% in `createTokens` -> `prohibited`
  (CR 111.5, each new token is checked against prohibitions on entering)
  -> `active` -> `collect` -> `characteristicsOf` -> `computeBoard`. Each
  token bumps the epoch, so each one rebuilds the restriction list over
  every permanent, and that recomputes the board: O(n^2) per swarm.
  Python's `create_tokens`/`_active` do exactly the same, so this is
  **inherited, not port-introduced** (Python is slower still).
- Game 9's earlier cost, layer dependency ordering with Ogre Battledriver
  on the board, was fixed exactly in ce0b202 (same digests, games 0-8).
  The same O(n^2) on Python's side is what the docstring of
  `_DependencyProbe` in cr613_layers.py describes.
- An exact fix is possible but is a design call, so I have left it for
  you: e.g. batch the CR 111.5 check per createTokens call when no
  restriction on ENTER_BATTLEFIELD is in force (a token that enters can
  itself add one, so the batch must re-check after a token with a static
  RESTRICTION ability). Say if you want it; tokens.ts is the parser's.

## Questions for the auditor

- **Bench (above):** F63's fix turns game 63 (seed 3756024319) into a
  hang in findPayment's branch search: for the parser, see above.
- **Bench (above):** 10 crashes, all F63; no port-introduced crash; 12
  slow token-swarm games, inherited O(n^2) in createTokens' CR 111.5
  check. Want the exact batching fix, from me or the parser?

- Answered (auditor): the VOTE crash is F64; resolve.ts says `KNOWN: F64`
  now. paying.ts's note on a null payment context was also marked F61; it
  is no crash (no caller reaches it), so it is a plain comment now.
- Answered (auditor): no build fingerprint per record; the run's is enough.
- **Built: `gain-control`, 6 of 25 wordings** (22 Dec; Olivia Voldaren,
  Infernal Denizen, Cytoplast Manipulator, Aladdin, Thrull Champion, Ritual
  of the Machine). Read into the engine's GAIN_CONTROL (CR 613.1b, layer 2;
  timestamp order, CR 613.7; summoning sick, CR 302.6): no duration lasts
  indefinitely (CR 611.2a); "for as long as this [creature] remains on the
  battlefield" is WHILE_SOURCE_PERSISTS; "for as long as you control this
  [creature]" is that plus the keyword `while-you-control-source`, which
  `applyControl` ends once the source's controller isn't the effect's, for
  good (CR 611.2b), and which does nothing if you don't control the source
  as it resolves. A spell's (static-kind) ability is read as the spell.
  Not read: "this Saga" (the parser gives chapter I no trigger: The Akroan
  War, Vault 87, The Horus Heresy, The Super Hero Civil War - for the
  parser), "remains tapped", "is enchanted", opponent's choice, power
  comparisons, "unless an opponent pays". Test: `gain_control_real.test.ts`.
- **Built: `attached-object-static`, first group: 89 of 295 texts (66
  wordings, 89 cards)** (22 Dec; Brotherhood Regalia, Angelic Destiny, Nim
  Deathmantle, Arrest, Faith's Fetters, the Vows, T-45 Power Armor, Utter
  Insignificance, On Serra's Wings, ...). An Aura's or Equipment's
  "Enchanted/Equipped creature (or permanent) X, Y, and Z" is split into its
  comma/"and" clauses; the text is read only when every clause is, and each
  clause becomes the effect the parser builds for it alone ("Equipped
  creature gets +2/+0.", "Enchanted creature can't block."), all in the one
  static ability, so they share its timestamp across layers (CR 613.6,
  613.7e). Clauses: "gets +N/+M" (MODIFY_PT, 7c, CR 613.4c); "has base
  power and toughness N/M" (SET_PT, 7b); "has" plain keywords and "ward {N}"
  (GRANT_ABILITY, layer 6; ward as the parser grants it, CR 702.21a); "loses
  all abilities" (REMOVE_ABILITIES, layer 6) - but not beside a grant in the
  same ability, whose result would hang on their order; "is a Knight [and
  Spider Hero] in addition to its other [creature] types" / "is an artifact
  in addition ..." (ADD_TYPE, CR 205.1b); plain "is a [colour] Zombie"
  (creature types replaced, card types kept: CR 205.1a, the engine's
  `replaces-types`; colour set, CR 105.3, layer 5); "is legendary"; "is
  black"; "can't attack", "can't block", "can't attack or block", "can't be
  blocked", "can't attack you or planeswalkers you control" (the parser's
  restrictions, CR 508.1c, 509.1b); "doesn't untap during its controller's
  untap step" (CR 502.3); "attacks each combat if able" (as the parser reads
  the sentence alone: a granted requirement, CR 508.1d); "its activated
  abilities can't be activated [unless they're mana abilities]" (CR 602.5,
  mana and loyalty abilities included unless excepted). Engine fix with it:
  a prohibition on activating mana abilities now holds while paying
  (manaOptions, stillActivatable), not only for the listed action (Arrest
  on Llanowar Elves). Not read yet: "is goaded", "for each" counts, "as long
  as", "other" abilities/types, colours "in addition", quoted abilities,
  protection, "is a ... creature with base power and toughness", names.
  Test: `attached_object_static_real.test.ts` (IR exported to
  attached_object_static_cards.json; Ward against Lightning Bolt included).
- **Built: `attached-object-static`, the goad clause: 99 of 295 texts now
  (71 wordings, 99 cards)** (22 Dec; Shiny Impetus, Bloodthirsty Blade,
  Ghoulish, Parasitic, Martial, Coercive Impetus, Redemption Arc, ...).
  "Enchanted/Equipped creature ... is goaded" (CR 701.15b): goaded by the
  controller of the Aura or Equipment, for as long as it is attached and
  has the ability - no "until your next turn" (that is CR 701.15a's goad
  action). The clause is no continuous effect (goaded is a designation, not
  an ability or a copiable value), so the expanded ability keeps the
  placeholder and combat.ts's `goadersOf` adds `staticGoaders` (dummies.ts)
  to `goadedBy`: it attacks each combat if able, and a player other than
  the goader if able (with two players, the goader). Test: the two goad
  cases in `attached_object_static_real.test.ts` (three players: it attacks
  the third; two: the goader; unattached: not goaded).
- **Built: `attached-object-static`, clauses as the parser reads them alone:
  118 of 295 texts now (90 wordings, 118 cards)** (22 Dec; Ethereal Armor,
  Black Mage's Rod, Wrecking Ball Arm, Nyxborn Hydra, Dancer's Chakrams,
  Machinist's Arsenal, Reaper's Scythe, White Mage's Staff, Ninja's Blades,
  Red Mage's Rapier, Crystalline Armor, Mace of the Valiant, Thief's Knife,
  Sage's Nouliths, Avatar Destiny, Skyblinder Staff, Dust Corona, Saddle of
  the Cavalier, Sky Tether). A clause the engine doesn't read itself is
  looked up in `engine/src/rules/attached_clauses.ts`, generated by
  `python -m mtgfish.tools.attached_clauses --write`: the parser's IR for
  "Enchanted creature <clause>." on an Aura (one plain static ability, read
  in full), for a vetted list - "for each" counts (enchantments, artifacts,
  lands you control; creature cards in your graveyard, CR 404; counters on
  this Aura or Equipment, read on the source, not the creature), "can't be
  blocked by creatures with power N or less / with flying" (CR 509.1b), and
  "loses flying" (CR 613.1f; beside "has defender" the order in layer 6
  doesn't matter, so that pair is read; a loss of all abilities beside a
  grant, or of a keyword also granted, still isn't). Quoted abilities
  ("has "Whenever this creature attacks, you gain 1 life,"") are parsed as
  the text of a creature, as `quoted_abilities` does (a quoted "this
  creature" is the object that has it), and granted in layer 6 (CR 613.1f),
  not as characteristic-defining abilities (CR 604.3a); quoted abilities
  that say a bare "this" (on an Equipment, the Equipment: Hankyu's aim
  counters, "Unattach this") are left out. Regenerate the table when the
  parser's reading of these clauses changes. Tests: seven more cases in
  `attached_object_static_real.test.ts` (Black Mage's Rod's quoted trigger
  dealt by Brainstorm, Mace's counters on the Equipment only, Sky Tether
  keeps exalted, the two blocking restrictions).
- **Built: `attached-object-static`, counts and the attacker's own combat
  rules: 148 of 295 texts now (119 wordings, 148 cards)** (23 Dec; Strong
  Back, Mantle of the Ancients, With Great Power . . ., Thran Power Suit,
  Auramancer's Guise, Golem-Skin Gauntlets, Sage's Reverie, Armored
  Ascension, Crown of Skemfar, Claws of Valakut, Glaive of the Guildpact,
  Strength of Unity, Manaforce Mace, Exotic Curse, Blazing Sunsteel,
  Ravager's Mace, Gavel of the Righteous, Vorrac Battlehorns, Rope, Alpha
  Authority, Meltstrider's Resolve, Wolfrider's Saddle, Predatory Impetus,
  Indrik Umbra, Vanguard's Shield, Iona's Blessing, Errantry, Sightless
  Brawler, Frozen in Ice, Spectral Grasp). "gets +N/+M for each ..." is
  read by the engine (CR 613.4c; a static's count is read again whenever
  the power and toughness are, CR 611.3a): Auras and/or Equipment attached
  to it, this one included (CR 301.5, 303.4); Auras you control attached to
  a creature; permanents of one subtype you control (Plains, Elf, Gate);
  opponents still in the game (CR 102.3, 800.4a); your party (CR 700.8);
  basic land types among lands you control, each counted once (CR 305.6:
  the sum over the five types of min(1, lands of that type)); counters of
  any kind on the Aura or Equipment itself (CR 122.1); other counts are the
  parser's, as before. "can't be blocked by more than one creature" (CR
  509.1b), "must be blocked if able", "all creatures able to block it do
  so" (CR 509.1c), "can block an additional creature each combat" (CR
  509.1a), "can only attack alone" / "can't attack alone" (CR 506.5, 508.1c)
  are the placeholders the engine already runs for "This creature ...",
  read for the attached creature while the Aura or Equipment is attached
  (`hasPlaceholder`, `isLured`, `blockCapacity`, `aloneRestrictions`).
  "can't become untapped": a restriction on untapping (CR 701.26b), in the
  untap step or by an effect. "can't block creatures you control": "you" is
  the Aura's controller (CR 509.1b). Tests: fifteen more cases in
  `attached_object_static_real.test.ts` (two blockers cut to one; Predatory
  Impetus attacks and must be blocked; Strong Back counting Auras and
  Equipment of either player on it; domain with an opponent's Island not
  counted; Blazing Sunsteel after a player loses; party; Frozen in Ice in
  the untap step and by an untap effect; Spectral Grasp in three players;
  Indrik Umbra blocked by both).
- **Built: `attached-object-static`, types with base power and toughness
  and "loses all other abilities": 163 of 295 texts now (133 wordings, 163
  cards)** (23 Dec; Darksteel Mutation, Imprisoned in the Moon, Lignify,
  Eye of Nidhogg, Unable to Scream, Puppet Crafting, Ensoul Artifact,
  Tezzeret's Touch, Mightstone's Animation, Zoetic Glyph, Minimus
  Containment, In Too Deep, Sugar Coat, Stasis Field, Stasis Cocoon). "is a
  [colour] [subtypes] [card types] [with base power and toughness N/M]
  [with "ability"] [in addition to its other types]": layer 4 type, layer 5
  colour (CR 105.2c "colorless"), layer 7b base power and toughness (CR
  613.4b), a quoted ability in layer 6, all with the Aura's one timestamp
  (CR 613.6, 613.7). A card type set replaces the old ones and a subtype
  set replaces those of its kind, subtypes of a card type it loses going
  too (CR 205.1a: Imprisoned in the Moon on a creature leaves no creature
  types, on a Forest keeps the Forest type and supertypes); "in addition to
  its other types" keeps them all (CR 205.1b). "[creature type] artifact
  creature" alone keeps the old card types and replaces only creature
  types (CR 205.1b), which the engine can't express: read only where the
  text adds that it loses all other card types and creature types
  (Darksteel Mutation), which is 205.1a's setting. A subtype must go with a
  card type it's given (CR 205.3d). "Loses all other abilities" removes
  every ability but the ones the same sentence gives, so that loss is
  applied first among the sentence's layer-6 effects; a later effect's
  grants stay (Darksteel Mutation then Angelic Destiny: flying and first
  strike; the other order: indestructible only). "Enchanted artifact /
  land" subjects read like "enchanted creature" (the noun is what it can
  enchant, CR 303.4a). Quoted mana abilities and "Sacrifice this artifact"
  costs on an object the sentence makes an artifact are parsed as before
  (four added to `attached_clauses.py`). Not read: Song of the Dryads ("is
  a colorless Forest land": whether CR 305.7 also takes a nonland
  permanent's abilities when the effect makes it a land and sets a basic
  land type is left to the auditor) and "in addition to its other colors"
  (no colour-adding effect in the engine). Tests: eleven more cases
  (Darksteel Mutation on Birds of Paradise, and against Angelic Destiny in
  both orders; Imprisoned in the Moon on Llanowar Elves and on a Forest,
  by mana it can make; Lignify; Eye of Nidhogg goaded; Unable to Scream;
  Puppet Crafting and Ensoul Artifact on Sol Ring; Minimus Containment;
  Stasis Field; Song of the Dryads inactive).
- **Built: `attached-object-static`, seven more wordings: 170 of 295 texts
  now (140 wordings, 170 cards)** (23 Dec; Treetop Bracers, Spirespine,
  Blessing of the Nephilim, Civic Saber, Draconic Destiny, Withercrown,
  Dalakos, Crafter of Wonders). "can't be blocked except by ..." is read as
  blocker-filter-restriction reads it for "enchanted creature" (CR 509.1b:
  the creatures that aren't the exception can't block it). "blocks each
  combat if able" is the requirement the engine reads from that ability
  (CR 509.1c). "for each of its colors": the colours the creature has, after
  layer 5 (CR 613.1e, 613.4c). "has base power N" sets the power only (CR
  613.4b). A second sentence after a quoted ability ("... end of turn."
  It's a Dragon in addition to its other types") is about the same
  creature. "Equipped creatures you control have <keywords>": each creature
  you control with an Equipment attached (CR 301.5), keywords only. Two
  more quoted abilities are parsed into `attached_clauses.ts`. Not read:
  Cloak of Invisibility's phasing (the engine's untap step phases the
  creature out but not its Auras and Equipment with it, CR 702.26g),
  Commander's Plate (protection from colours outside the Equipment's
  controller's commander's identity: the engine's protection quality can't
  name that player), Assault Suit's "can't be sacrificed" (no prohibition on
  sacrifice in the engine). Tests: six more cases (Treetop Bracers against
  Elves and Birds; Spirespine's requirement in combat; the colour count
  before and after Eye of Nidhogg; Draconic Destiny; Withercrown with
  Ethereal Armor; Dalakos against an unequipped and an opponent's creature).
- **Built: `attached-object-static`, four more wordings: 174 of 295 texts
  now (144 wordings, 174 cards)** (23 Dec; Luxior, Giada's Gift, Aspect of
  Wolf, One with the Stars, Living Terrain). "for each counter on it":
  counters of any kind on the equipped creature, not on the Equipment (CR
  122.1). Aspect of Wolf's "+X/+Y, where X is half the number of Forests
  you control, rounded down, and Y is half ..., rounded up" (CR 107.1a).
  "is an enchantment and loses all other card types": the card type set,
  its creature types going with the creature type (CR 205.1a). "is a 5/6
  green Treefolk creature that's still a land": "still a [type]" keeps the
  old types (CR 205.1b), the size is its base power and toughness (CR
  613.4b), the colour replaces its colours (CR 105.3). Tests: four more
  cases (Luxior with counters on the creature and on itself; Aspect of Wolf
  at one and three Forests; One with the Stars can't attack; Living Terrain
  on a Forest still taps for {G}).
- **Built: `attached-object-static`, "in addition to its other colors and
  types": 178 of 295 texts now (148 wordings, 178 cards)** (23 Dec; Blade
  of the Oni, Angelic Armaments, Deep Freeze, Ghoulflesh). CR 105.3: a new
  colour replaces the old ones unless the effect says "in addition to its
  other colors"; the engine's SET_COLOR now has that form (`rule:
  "adds-colours"`, layers.ts, layer 5), and the type half keeps the old
  types (CR 205.1b). Tests: three more cases (Angelic Armaments on Grizzly
  Bears: green and white, Bear Angel; Deep Freeze on Sublime Archangel:
  white and blue, Angel Wall, defender only; Ghoulflesh).
- **Built: `attached-object-static`, "... as long as it's X. Otherwise, it
  ...": 186 of 303 texts now (156 wordings, 186 cards)** (23 Dec; Gift of
  Fangs, Clutch of Undeath, Sea Legs, Serra's Boon, Phyrexian Boon, Nyx
  Infusion, Bonds of Faith, Burden of Proof). The parser names the whole
  text as the kind (one anchored alternative in m_tail.py, only these
  wordings; a pool scan finds these 8 and no others, all previously unread).
  CR 611.3a: the condition is asked at every moment; the two halves'
  subjects are the enchanted creature narrowed by the quality and by its
  exact negation ("a Detective you control": not a Detective, or controlled
  by an opponent; CR 109.5, "you" is the Aura's controller). Each half is
  matched against the creature as it is when its layer applies (CR 613.1,
  613.6): type after layer 4, colour after layer 5. Tests: Ghoulflesh making
  a Craw Wurm a black Zombie moves it to Clutch of Undeath's and Phyrexian
  Boon's first half, and back when it's unattached; Angelic Armaments making
  it white does the same for Serra's Boon. Refused: Tahngarth's Rage ("as
  long as it's attacking", not a quality of the creature's characteristics,
  waits on conditions) and Armament of Nyx ("Otherwise, prevent all damage
  ...": prevention, not this kind). Both stay unread in the parser.
- **Built: `attached-object-static`, "... gets an additional +N/+M as long
  as <condition>.": 189 of 303 texts now (159 wordings, 189 cards)** (23
  Dec; Taste for Mayhem, Patriarch's Desire, Strange Augmentation). CR
  611.3a: the condition is the whole ability's, asked at every moment; it
  is the parser's own reading of the phrase ("This creature has flying as
  long as <condition>.", generated into attached_clauses.ts
  ATTACHED_CONDITIONS by mtgfish.tools.attached_clauses), put on the
  expanded ability's static_condition, so the layer system checks it as it
  does any other. "You" and "your graveyard" are the Aura's controller's
  (CR 109.5): the generator refuses a condition with any field that names
  the object with the ability, which in the engine is the Aura and not the
  creature. Tests: hand emptied and filled; a seventh card for threshold;
  four card types for delirium, with the creature's controller's graveyard
  not counting; an opponent's Taste for Mayhem on my creature reads the
  opponent's hand. Refused: Favorable Destiny and Predator's Gambit ("its
  controller controls another creature": the creature, read on the Aura,
  would be the wrong object) and Brass Knuckles ("two or more Equipment are
  attached to it", the same). The Runemarks are no longer this kind: the
  merged parser reads them itself (GRANT_ABILITY with static_condition).
- `attachedReads` (goad and the creature's own placeholders) now uses
  static_effects.ts `functionsHere` and `standingConditionHolds`.
- **Built: `attached-object-static`, Astrologian's Planisphere and Lush
  Growth: 191 of 303 texts now (161 wordings, 191 cards)** (23 Dec). The
  Planisphere's quoted "Whenever you cast a noncreature spell and whenever
  you draw your third card each turn, put a +1/+1 counter on this
  creature." is now read in full by the parser (one trigger with two
  alternatives, CR 603.2; the third draw by ordinal), so it's in
  attached_clauses.ts; "you" is the creature's controller, the granted
  ability's controller. Test: Brainstorm on its own puts two counters (the
  noncreature spell, the third card drawn). Lush Growth: "Enchanted land is
  a Mountain, Forest, and Plains." is CR 305.7: the land loses its other
  land types and its rules-text abilities, keeps its other types, and has
  the three mana abilities (SET_TYPE's basic land type form, layer 4, as
  Blood Moon is built). Tests: Shivan Reef taps for {R}, {G} or {W} only;
  Dryad Arbor stays a Dryad creature land. Refused: Instill Furor (its
  quote now reads in full, but "unless it attacked this turn" is read as
  the remembered object, and an end step trigger remembers none, so it
  would sacrifice the creature even after it attacked); "Put a blood/aim
  counter on this" (a bare "this" on an Equipment is the Equipment, CR
  201.5); Blossombind's "can't have counters put on it" (counters are put
  on outside the one function that could check it: costs, the stack,
  replacement effects).
- **stated-restriction, block and defending-player wordings (25 Dec)**.
  "<creatures> can't block <attackers>" is now a BLOCK restriction whose
  counterpart is the attacker, asked of each attacker (CR 509.1a-b, 101.2):
  Ironclaw Orcs, Brassclaw Orcs, Ironclaw Buzzardiers, Zurgo Bellstriker,
  Sunweb, Cyclops Tyrant, Orcish Veteran, Hinterland Drake, Gibbering
  Hyenas, Hunted Ghoul, Spitfire Handler (power greater than its own), the
  block halves of Goblin Mutant and Orgg, Sidar Kondo, the "Cowards can't
  block Warriors" three; and, from the unbuilt
  attack-or-block-restriction-described kind, Heat Wave, Bower Passage,
  Champion of Lambholt, Storm, Windrider. Spectral Grasp's block sentence
  moves from attached-object-static to the same restriction (tested).
  "This creature can't attack unless/if defending player controls <a
  described permanent>" is the built Dandan kind with the permanent read
  into `targets` and "if" as a keyword; `attackConditionHolds` (TS) and
  `_defender_condition_holds` (Python, new) ask it of each player the
  creature could attack (CR 508.1c, 802.2a): Whimwader, Lurking Green
  Dragon, Ronom Serpent, Mogg Jailer, Goblin Mutant, Orgg, Veteran and
  Branded Brawlers; the Island/Forest/Swamp cards now go through the same
  filter. Refused, left on the placeholder: "can't block it" (stays with
  blocker-filter-restriction), Hipparion's "unless you pay {1}", Godhunter
  Octopus ("an enchantment or an enchanted permanent"), Vantress Gargoyle
  (cards in graveyard), Chained Throatseeker (poisoned), Crown-Hunter
  Hireling (monarch), the "unless you control more creatures than
  defending player" pair, and "can't be blocked as long as defending
  player ..." (not built in this batch).

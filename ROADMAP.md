# Roadmap

Single list of what's being built, split by agent. **Each agent ticks off its
own items** (`- [x]`) in the commit that finishes them, and adds the commit
hash. Edit only your own section: `git pull --rebase` first, small commits.
The auditor reviews ticked items and merges into `main` at milestones.

Owners:
- **rules:** rules session.
- **parser:** parser session.
- **web:** web builder session.
- **auditor:** auditor session, which coordinates the three.

The paths each owns are in [`engine/README.md`](engine/README.md).

## Milestones (what the user is told about)

1. [x] Game state and card characteristics work in TypeScript
2. [x] Casting spells and paying mana work (56f037f)
3. [x] The stack, triggers and combat work (db1ac32, 19e2a40, b2f823b)
4. [x] A first full game plays to the end in TypeScript (50fcbfb). Checked 14 Nov: 40 games on the bench decks with a simple test agent, 0 crashes, every game won on life or commander damage. The ported AI is next
5. [ ] Games run in the browser, in Web Workers
6. [ ] The website runs its simulations in the browser instead of on the server

---

## Phase 1: the TypeScript port (current)

Python is frozen. Magic rules bugs were ported as they are, marked
`// KNOWN: Fxx`. **From 15 Nov they are fixed in the TS engine; see "Now, in
parallel" below.**

### rules
- [x] Kernel foundations: enums, ids, seeded PRNG with `seedFor`, log digest (d7a1822)
- [x] Game state with `cloneGame`, players, mana pool, game objects, card shape (fdf9421, 6d3d451)
- [x] Layer system and characteristics on the IR (d73eadc)
- [x] Event kinds (d86e864); hook seam for `rules/match` (6d3cd35)
- [x] Read IR enums as numbers (IR v2). Switch first; the parser then re-lands v2 ("Read IR enums as numbers or strings" commit)
- [x] Event bus: emit, observers, per-turn records ("Event bus" commit)
- [x] Moving objects between zones (`move_object`), with replacement and trigger hooks ("Moving objects" commit)
- [x] Turn structure (CR 500-514): steps, untap/upkeep/draw, priority loop ("Turn structure" commit)
- [x] Casting spells (CR 601) and activating abilities (602), using the parser's mana code ("Legal actions" commit)
- [x] Resolving the stack: effect executors (`resolve.py`) (stack.ts; every executor registered, the last in 8184567)
- [x] Triggered abilities (CR 603), including look-back (19e2a40, 3582b6f, 0be4a86)
- [x] Combat (CR 506-511): attack and block requirements, costs, damage (b2f823b, 1ed92e2)
- [x] `play(setup, index, seed)` entry point for the runner, agreed with web (50fcbfb; CR 727 restarts 4a7e76a)
- [x] Engine build fingerprint (version plus commit, stamped at build), recorded in every game record. `play` runs unchanged in Node, so the server can replay uploaded games (the fingerprint is web's content hash of engine/src, stamped by Vite and stored with every uploaded run; `play` runs in Node in play.test.ts, see status/rules.md)
- [x] Each module's Python board tests ported as Vitest tests (each module's own commit, then the files listed in status/rules.md on hand-written IR and the parser's real-card fixtures; the last two fixtures' cases ported in each_opponents_cards_real and target_counts_real; open: two granted-keyword cases need Python's keyword builder (Cauldron of Souls doesn't parse yet))

### parser
- [x] IR v1: JSON schema, codec, exporter; every face round-trips (70c670b)
- [x] TS types, defaults and reader in `engine/src/ir` (faff6f4)
- [x] Bench-deck samples (5c0016d); `IRStore` for serving decks (e7c8c7d)
- [x] IR v2, enums as numbers: re-land once rules has switched; verify every face; refresh samples (b09ae5e)
- [x] Exporter writes every file as UTF-8 (it crashes on Windows today) (fe93356)
- [x] Parser-code fingerprint in `index.json`; `IRStore` treats a stale export as stale (fe93356)
- [x] Printed card data (name, mana cost, type line, P/T, colours: `CardDef`/`FaceDef`) exported with each card's IR, matching `kernel/card.ts` (ff6dec3)
- [x] Mana core: port `cr106_mana.py` to `engine/src/rules/mana/`, with its tests (0719d8e)
- [x] Mana planning: port `mana_plan.py`, keeping the F61 guard (26c37d7; the game-side `ManaPlanHost` is the rules session's, in `mana_host.ts`, per e1d7969)
- [x] Matching, values and conditions: port `matching.py`, `values.py` and `conditions.py` to `engine/src/rules/match/` (d20edb7)

- [x] *(moved from rules, 13 Nov)* State-based actions (CR 704) (ff39b13)
- [x] *(moved from rules, 13 Nov)* Game setup (CR 103): shuffles, mulligans (bfd46b2)
- [x] *(moved from rules, 13 Nov)* Copies, faces and tokens (CR 707, 711, 712) (80d8ede tokens, 38f0866 faces and copies)
- [x] *(moved from rules, 14 Nov)* Replacement and prevention effects (CR 614-616): port `cr614_replacement.py` into the seams in `replacement_hooks.ts` and `zones.ts`. Rules' `resolve.ts` needs `register`, `replacement_from_effect` and `become_chosen_characteristics` from it, so publish those first (6e05490)
- [x] *(moved from rules, 14 Nov)* Commander rules (CR 903): `wants_command_zone` and the command-zone choice; check tax (rules' `total_cost.ts`) and commander damage (your `sba.ts`) end to end (d5dc038)
- [x] *(moved from rules, 14 Nov)* Keyword runtime and the other CR 700 mechanics that run during a game (9ad1ad5 digital, de31695 soulbond, 928b7e9 designations, e25664c dungeons, e093445 Ring, 4fd5043 face-down, 1a047e2 Attractions; 6e05490 preparation; cr702_cost_keyword_rules already ported where used, see engine/status/parser.md):
  - face-down (`cr708_face_down.py`);
  - designations, monarch and initiative (`cr725_designations.py`);
  - dungeons (`cr309_dungeons.py`);
  - the Ring (`cr701_ring.py`);
  - attractions, preparation and digital mechanics;
  - soulbond and `cr702_cost_keyword_rules.py`.

  Keyword *expansion* (`cr702_keyword_impl.py`, `cr701_keyword_actions.py`) runs at export time and is already in the IR; confirm that in your status file and skip it.
- [x] Port the Python board tests for every module you own as Vitest tests (each module's own commit; mana/ and match/: 782379a, e01e481, 323b664, e9f38b1, a804ba2, c277632, 038ad26, bf242a9, 0b5136a)
- [x] *(moved from web, 14 Nov)* **AI port: the gate for real results.** (ad1d7cf: SimpleAgent and lookahead, 14 tests; bench in line with Python, see status/parser.md) `mtgfish/ai/simple.py` (SimpleAgent) then `lookahead.py`, into `engine/src/ai`, seated through `play()`'s `agentFor`; `rulesEngine` seats it by default. The lookahead's shadow game gets a cloned PRNG
- [x] *(moved from web, 14 Nov)* Swap the stub for the real engine in `webapp/src/worker/handle.ts` (`ENGINES`), and check real games in the browser: the harness page, several workers, the replay check (a41d93e; see status/parser.md)

### web

*The web session was archived on 14 Nov and is back the same day; it has its open items again.*

- [x] Vite app and Web Worker harness (4bedd13)
- [x] IR serving endpoint and `IrClient` (249dc1b)
- [x] Run protocol and `WorkerPool`, with a stub engine (2195208)
- [x] `/api/ir/decks` uses `IRStore`. Live-parsed cards aren't cached as immutable; cache keys include the build fingerprint (b357de9, 958fee4)
- [x] End-to-end harness page: decklist in, IR fetched, stub games in workers, results table out (b357de9)
- [x] Report and stats port (`stats.py` summarize) in TS. Partial (a3e0cd6, 22e390e): outcomes, commander histogram, card impact. Per-turn series, removal, runaways and loop draws: game records carry them (78cde2a) and the report aggregates them (rules)
- [x] Results and replay screens read browser runs *(parser, 15 Nov: 43fe6e7 replay view, d565832 payloads, 7fa0361 endpoint, 07b9098 site bundle, 9897e43 History; card art in browser replays is still to do, see status/parser.md)*. Results payload: web's `reportPayload` (1a7917e), which the site bundle uses
- [ ] Switch the website from server simulations to browser simulations
- [x] **Every browser run is sent back to the server and stored.** (22e390e; uploads from another engine build refused with "reload": engine build gate commit) Required before the switch-over. Each run records:
  - the run seed (master seed), the game range, and each game's own seed and log digest;
  - the engine build fingerprint, the IR build fingerprint and the card-data snapshot;
  - the decks as resolved: oracle ids and card hashes, seat order, the hero seat;
  - the turn cap;
  - every game record, and every crashed game with its seed, error and stack;
  - whether the run finished.

  A cancelled or partial run uploads what it completed. Uploads are compressed. The privacy page says that decklists and simulation results are sent to and kept by the server.
- [x] *(rules)* **Server-side spot check of uploaded runs.** (2cb63b4 engine CLI, 8ab95a8 server job, Dockerfile in the next commit; the image build itself not run here: no Docker daemon) The server replays a random sample of each upload in Node with the same engine build, and compares log digests. Mismatches, from a tampered or broken client, are flagged and kept out of any shared statistics (brackets, card impact).

### auditor
- [x] Shared branch, ownership, status files, this roadmap
- [x] IR v1 verified: all 42,027 faces round-trip with 0 problems
- [ ] Language-neutral test fixtures from the Python board tests, with a runner checking both engines
- [ ] Review each module as it lands; run the bench decks on the TS engine once it plays
- [ ] Merge the shared branch into `main` at each milestone
- [ ] Check that uploaded browser runs replay identically: a sample across browsers, so the same seed gives the same digest in Chrome, Firefox and Safari, and in Node

---

## Urgent, from the user's live test (15 Nov): get these live

- [x] *(parser)* **History shows browser runs properly:** the deck's name (not "Played in your browser") and its win rate, like a server run. (cf771e8: named as a server run is, by saved deck version, Archidekt name or commander; runs stored before get both when listed)
- [x] *(parser)* **Card art in Replay for browser runs.** (ef2db75: bridge `card_pictures`; the Replay card window also shows the printed text and the per-ability reading, for every run) Today `board_cards[].art` is empty (`engine/src/sim/payload.ts`). The server adds image URLs per card name, tokens included, to the browser-run response, by the same lookup as `Bridge._board_cards`.
- [x] *(web, new cloud session; 9217363, 137c3c7)* **Restore Cut lab and Recs** from PR #28 (`worktree-cut-lab-recs`), merged into the current code on the server engine as before. A browser-engine version can follow.
- [x] *(parser, after the two above)* **Reports,** as in the Reports section below, **plus a generic "Report a problem" button** (ad96101, 2f60213; what's left is listed under Reports) on every page: free text, the page, the current run or deck if any, and an optional screenshot-free description. Stored with the others and shown on the admin review page.

## Parsed vs working: placeholders that stay inactive until the engine builds them (from 30 Nov, top priority)

The user's model:
- the parser reads the outline of every ability (its kind, when it fires, its cost, what it targets);
- any part with no engine support yet is a **placeholder**: fully read, shipped in the build, but doing nothing;
- an ability containing an unbuilt placeholder is **inactive for the game**: it never fires, can't be activated and has no effect, exactly like an unread card;
- when the rules engine builds that placeholder's kind, every card waiting on it starts working at once, with no re-parsing.

Two numbers everywhere: **parsed** (every part understood, placeholders included) and **working** (every part plays).

How the loop runs:
1. Parsers group unread wordings by shape ("200 cards with storm"). They make the shape a placeholder kind, so those cards become parsed.
2. For the cards still not parsed, they look at what else is missing ("50 need prowess"), add that kind, and so on.
3. Rules builds kinds in order of how many cards each one would make fully working.

Items:
- [ ] *(parser-2)* **Keep the outline when the body fails.** In `compile.py`, an ability whose kind, trigger condition and cost read, but whose body doesn't, keeps its outline with a placeholder body carrying the unread words and its cluster key, instead of being thrown away. About 15,000 of the 17,700 unread abilities have a readable outline.
- [ ] *(rules)* **Inactive by default.** At game build, an ability containing any placeholder whose kind isn't in `IMPLEMENTED_DUMMIES` is switched off: no trigger, no activation, no static effect, no replacement. The one exception is a placeholder kind explicitly marked `bonus` (only adds a benefit, like Path of Ancestry's scry); it's skipped while the rest runs.
- [ ] *(rules and parser)* **Unlock ranking.** For each placeholder kind, count the cards for which it is the *only* missing kind, weighted by play rate. Rules builds in that order. `dummy_backlog.md` shows the count.
- [ ] *(parser and web)* **Parsed and working reported separately:** census, status files and the site (the deck line "87% of abilities understood" becomes parsed and working).

Safeguards:
1. **Never stronger than printed.** Inactive is safe only for abilities that help their controller. A placeholder that is a **drawback** gets a `drawback` flag, decided by the parser and reviewed. Examples:
   - enters tapped; doesn't untap; can't attack or block;
   - sacrifice it at end of turn; upkeep costs; echo; cumulative upkeep;
   - life loss to you; "opponents may…".

   Switching it off would make the card stronger than printed, so a card with an unbuilt drawback is listed on the deck and in Results as "plays stronger than printed". A deck with many such cards gets a warning banner.
2. **Costs:** an ability with any unread or placeholder cost component can never be activated.
3. **Replacement and prevention** ("If … would …, instead …", "prevent …") with a placeholder are never applied, so nothing gets swallowed.
4. **Approximate parts are placeholders too:**
   - a trigger condition or target filter read only partly ("enters from anywhere other than a graveyard") is a placeholder kind of its own (`approximate-trigger`, `approximate-target`);
   - the ability stays inactive until that kind is built, even if its effect is built.
5. **Building a kind turns on many cards at once,** so before it's marked built:
   - real-card tests on 2-3 cards;
   - the bench and the user's 1,000 games, with no crashes or new runaways;
   - the census of newly working cards;
   - a correctness spot check of 30 of them.
6. **Replays stay exact:** `IMPLEMENTED_DUMMIES` is part of the engine source, so the engine build fingerprint changes whenever a kind is built. Old runs replay on their build, and shared statistics are grouped by build.
7. **Placeholder readings are checked like real ones:** the readings lock and census for every change, golden tests for top cards, and correctness spot checks of placeholder parameters (a placeholder with the wrong parameters turns on wrong).
8. **The AI never sees inactive abilities**, by construction.

## The week of 29 Nov to 5 Dec: every card represented, then placeholders filled in

The user has given the agents up to 70% of the week's usage, until midnight UK time on 5 Dec. The goal is that every ability of every card is either real IR or a named dummy with its parameters, never silently unread, most-played first. The rules engine fills in dummies from the top of the backlog as they land.

Each ability is at one of four levels:
- **L0, unread.**
- **L1, catch-all dummy:** tracked by failure cluster, not understood.
- **L2, specific dummy:** understood, with the parameters the engine needs, but not yet executable.
- **L3, real IR:** executes.

Baseline on 29 Nov: 44,840 of 63,494 abilities read (70.6%); cards fully read 17,635 of 33,032 (53.4%); top 1,000: 829; top 5,000: 2,854. 5,570 failure clusters.

Who does what (one owner per file area, so agents don't collide):
- [ ] **parser (lead):** effects and statics (`clauses.py`, `nouns.py`).
  - A catch-all first, so that no ability stays L0: an unread ability becomes an L1 dummy named by its cluster, so the backlog covers the whole pool.
  - Then turn clusters into L2/L3 by play-weighted impact; "As long as", "you may have", "Until end of turn" and so on.
  - Owns the lock and the dummy registry.
- [ ] **parser-2 (new cloud session):** keywords, costs, trigger conditions and activation restrictions: `costs.py`, `triggers.py`, `compile.py`, and the keyword builders in `mtgfish/rules/cr700_additional_rules/`. Biggest clusters: 1,021 inert keyword abilities (Fabricate, Evolve, modal "Choose one"), 331 costs, 228 keywords, 178 activation restrictions, 113 "Whenever this creature" triggers.
- [ ] **authored-A and authored-B (new cloud sessions):** authored readings, with dummies for any part the engine can't do. A takes one-off wordings in play ranks 1-2,500, B ranks 2,501-5,000. One file per card; reviewed drafts from `audit/authored_drafts/` first.
- [ ] **rules:** the dummy backlog from the top (L2 to L3), and the audit gaps (F68, F69, F73, F74).
- [ ] **correctness (cloud):**
  - review every authored reading and every implemented dummy on real cards;
  - spot-check 30 changed cards per batch;
  - grow the golden set.
- [ ] **auditor:**
  - coordinate; keep the agents busy;
  - verify and release to the live site every one to two days;
  - audits with helper agents;
  - pace usage against the 70% budget.

Rules for everyone this week:
- On a rebase conflict in `schema/readings.lock`, regenerate it with the tool; never edit it by hand.
- Every batch: a census before and after, tests green, numbers in your status file.

## Top priority from 16 Nov: the card database read to nearly 100% (parser)

The user's plan: the parser reads every card into the static database (the IR export, rebuilt at every deploy). We sample what's broken, fix the parser, and repeat until only tiny classes of cards stay unread (stickers and the like). Anything the parser recognises but the engine can't yet do becomes a named **dummy ability**, logged so the rules session can flesh it out later.

- [ ] **Refresh the card data first** (a new set is out). The rest is measured against the current pool. Needs Scryfall's hosts (`api.scryfall.com`, `data.scryfall.io`) allowed in the environment.
  - `python -m mtgfish.tools.fetch_scryfall`, then rebuild the card database.
  - Census the old against the new.
  - Commit the new dumps.
- [ ] **Baseline numbers,** reported after every batch in `engine/status/parser.md`:
  - abilities read;
  - cards fully read: the whole pool, and the top 100 / 1,000 / 5,000 by play rate (`play_rate_report`);
  - the failure clusters (`parse_report`);
  - the dummy-ability registry.
- [ ] **Dummy abilities.** When a shape is recognised but has no engine meaning yet, the parser emits a named placeholder effect instead of leaving the ability unread.
  - It's additive to the schema: the engine logs it as unimplemented and skips it, as it does today.
  - A registry lists each dummy kind with how many cards, weighted by play rate, use it. That's the rules session's backlog.
  - The site shows such abilities as "recognised, not implemented yet", distinct from unread.
- [ ] **The loop:** take the top failure clusters by play-weighted impact, not random samples. Each grammar rule fixes many cards.
  - Fix it, with a test.
  - Census before and after: no reading changes except the intended ones.
  - Re-export the IR and refresh the samples. Repeat.
  - Similar shapes (e.g. "when" read, but "whenever their first noncreature spell each turn" not, as on Esper Sentinel) are handled as one pattern.
- [ ] **A static, locked database** (28 Nov, the user's question: "is the parser switching over to static?"):
  - **A readings lock:** a committed census of every card's reading. A test fails when any reading differs, so the database changes only deliberately, in a reviewed commit that names every card whose reading moved.
  - **Per-card authored readings** for one-off wordings among the most-played cards: a committed store the export uses in place of the parser's reading. Schema-validated, a test per card, and reviewed by the correctness agent. Grammar rules stay first for any wording shared by several cards.
- [ ] **Correctness, measured separately from coverage** (read is not the same as read right):
  - golden snapshot tests for the 300 most-played cards, each checked against its Oracle text;
  - a random spot check of fully read cards in every batch;
  - the users' "Report this reading" queue.
- **Targets, in order:**
  1. 95% of the top 1,000 played cards fully read (81% today);
  2. 95% of the top 5,000 (56%);
  3. the whole pool (54%), with only dummy abilities and tiny classes left.

## Now, in parallel (from 15 Nov)

The engine is ported (milestones 1-4), so rules fixes start now in the TypeScript engine, alongside the web work.
- Python stays frozen. It is retired at the switch-over, so fixes go into TS only.
- Each fix comes with a Vitest test that reproduces the finding. When it's fixed, its `// KNOWN: Fxx` comment comes out.
- Tick an item with the commit, and record the fix in `audit/AUDIT_LOG.md` (the auditor checks it).

### rules
- [x] **Triage** every rules-owned finding in `audit/AUDIT_LOG.md` on the TS engine: a test that shows whether it still happens. List them, open or already fixed, in `engine/status/rules.md`. (d31cae2, 071192b, list in status/rules.md)
- [x] **Fix the open rules findings,** BLOCK first (F28 b28f152 + 071192b, F62 and F64 3ceafeb, karoo c4232df; F54, F56 and F60 were already fine in TS). For example:
  - F28 overload;
  - F54;
  - F56;
  - F60;
  - F62 (MOVE_ZONE to the library);
  - F64 (VOTE, guarded);
  - karoo lands always sacrificed.
- [ ] **Token swarms:** 12 of 200 bench games hit the 90 s watchdog, with 800-5,800 permanents (Krenko, Mob Boss). Make each step cheaper, or end the game as a runaway the way Python's observer does, so no browser game runs for minutes.
- [x] **Port the loop detection** (687ef75; tests in test/rules/loops.test.ts) (`kernel/loops.py` to `engine/src/rules/loops.ts`, still a placeholder; found 15 Nov). It covers CR 732.2a optional loops run to their result, and CR 104.4b mandatory loops that are a draw. Without it, infinite combos never win and mandatory loops end as runaways. Port its tests too.
- [x] **No game can run for minutes.** (687ef75, 4d77859: a deterministic work budget per game, lookahead included; F65 by the auditor, 674b258) Bound each priority round's cost, or cap the action budget by time as well as rounds. Found from the user's live test: browser runs stop advancing on their decks.
- [ ] **Wide boards fast, so the swarm cap is only a safety net** (15 Nov, top priority):
  - one board recompute per token batch, not per token;
  - trigger watchers cached per characteristics epoch;
  - continuous effects not recomputed in full for each one.
  - Same digests before and after. Target: bench game 9 (seed 1673232466) to turn 52 in under 5 s.
  - Then profile a median game and fix the top three hotspots. Then raise the cap from 500 to 5,000.
  - [x] Incremental board, on by default (dc48d3a, 28c5768, 840c2c9, a72131c): check mode found 0 differences on the 200 bench games, the user's 1,000 and the Vitest suite; same digests off/check/on; 7-9% faster.
  - **Decided 28 Nov (auditor): the cap stays at 500.** At 5,000 the work budget stops swarms near 1,000 permanents anyway, and the 10 swarm games took 217 s against 45 s (0f96c02, engine/status/rules.md). A recorded runaway is better than a 60 s game.
- [ ] **Interaction reports from users** (see Reports): replay to the reported step, then fix or log.

### parser
- [x] **Triage** the parser-owned findings the same way (c99699c: audit_triage_parser_real.test.ts; open ones listed in status/parser.md). For example:
  - F37 Toxic Deluge;
  - F49 spot-check cards;
  - F58;
  - F59 Soul-Guide Lantern.
- [ ] **Fix the open card-reading findings,** BLOCK first. Re-export the IR and refresh the samples.
- [ ] **Cards that don't read yet:** "Choose any number of target creatures" (Cauldron of Souls), then the most-played unread abilities by deck usage.
- [x] **The AI attacks with its swarms** (15 Nov, top priority after F37). (be2499a, 1cb2be4: the bot already attacked all-out; 5 of the 14 runaways were an engine bug, standing restrictions that never expired, and the bot now passes over a player whose damage is always prevented. Runaways 14 -> 11 on the 200-game bench, all locks the rules allow. No lookahead size budget: capping it changes which actions the bot picks, so it waits for a call from the user or auditor; see engine/status/parser.md.) Today a 1/1 token never attacks while the opponent has any creature, so token armies grow until the cap stops the game with no winner (14 of 200 bench games).
  - A lethal check (alpha strike) and a swarm rule.
  - A size budget for the lookahead on huge boards.
  - Check on the 200-game bench: swarm runaways near 0, and win rates in normal games not reckless.
- After that, **no more polish on the hand-written AI**; it will be replaced (Phase 3). Only fixes that make results wrong.
- [ ] **Card reports from users** (see Reports): fix the reading, or answer the report.

### web
- [ ] The switch-over (Phase 1, above): behind a flag first. The auditor and the user give the go for the live site. *Behind the flag: done (switch-over commit; ?engine=browser). Live go pending.*
- [ ] **A browser run always finishes** (urgent, 15 Nov: the user's live runs hang).
  - A per-game watchdog: a worker that reports nothing for 60 s is replaced, and its game recorded as timed out, with its seed.
  - A worker that dies is respawned, and its game recorded the same way.
  - Results lists the games that didn't finish.
- [ ] **Sandbox on the TS engine,** in the browser, so a sandbox game replays from its setup and can be reported.
- [ ] Reports, below.

## Reports: users tell us where a card or an interaction is wrong

Owner: web (screens, storage, review page). The parser acts on card reports, rules on interaction reports, and the auditor checks the fixes.

- [x] **Report a card,** wherever a card is shown (decklists, Results, card impact, Replay, Sandbox). (ad96101, 2f60213: the Deck drawer, Replay's card window and the Sandbox card panel. **Not yet:** Results' card-impact chart, which has no card window.)
  - Clicking a card opens its reading (the card drawer that exists today). Add "Report this reading": what's wrong (a missing, wrong or extra ability, or other), and what it should do, in the user's words.
  - Stored with:
    - the oracle id and name;
    - the IR card hash and IR build;
    - the reading the user saw;
    - their text;
    - the page it came from;
    - the account, if signed in.
- [x] **Report a step in a game (Replay).** (ad96101: the highlighted log line, else the board's position) Replay shows the game step by step, as log and board, and any step can be reported: "this went wrong here", and what should have happened.
  - Stored with:
    - the run id, game index and seed;
    - the engine and IR builds;
    - the decks;
    - the step's index in the game log.
  - So we can replay the game to exactly that point.
- [ ] **Report a step in Sandbox:** the same, stored with the sandbox's setup, its seed and every action taken, so the position is rebuilt exactly.
- [ ] **Review page for us,** for admin accounts only (named in a server setting). (ad96101, 2f60213: the Reports tab, `MTGFISH_ADMIN_EMAILS` / `MTGFISH_ADMIN_DISCORD_IDS`; filter by status and kind; status and note; reporters see the status in their account window. **Not yet:** opening the replay at the reported step, and filtering by card.)
  - Every report, newest first, filtered by card, kind and status: new, confirmed, fixed, not a bug, duplicate.
  - Opens the replay or sandbox at the reported step, and the card's reading.
  - A confirmed report gets an F number in `audit/AUDIT_LOG.md` or a test. When it's fixed, the engine or IR build that fixed it is recorded.
  - Reporters see their reports' status on their account page.
- [x] **Reports and privacy:** (ad96101: 5 a minute and 60 a day per address; anonymous ones purged after 12 months; export, deletion and the Privacy Policy updated)
  - Reports are rate-limited and need no account; anonymous reports carry no link to a person.
  - Signed-in reports are in the account export and deleted with the account.
  - The privacy page says so.

---

## New cards: pulled automatically, and users can flag them

- [ ] *(parser)* **Automatic pull.** A daily check of Scryfall. When new cards appear, the update is prepared on its own:
  - new card data and card database;
  - the IR export;
  - which new cards read fully and which don't;
  - new keywords (the keyword registry test names them);
  - the changes in the Comprehensive Rules.

  It lands as an update ready to deploy (a commit or pull request with its tests run), never straight onto the live site untested.
- [ ] *(web)* **Alert us at once** when new cards are found: on the admin page, and as a message to a private Discord channel or by email (the owner picks which in a server setting).
- [ ] *(web)* **"New cards are out" button** for signed-in users, to tell us something new is out, or a card is missing, so we check, update and parse it as soon as possible.
  - It runs the check straight away and alerts us.
  - A user can press it at most once every 2 months.
- [ ] *(rules)* **Review the new Comprehensive Rules** with each set. The citation baseline test flags every rule we cite whose wording changed; review each, update the code, re-record the baseline.

---

## Phase 2: after the TypeScript conversion

Started once the switch-over is done, apart from the reports above.

### web
- [ ] **Restore the Cut lab and Recs tabs** on the TS engine. They were taken off the live Render page for now.
- [ ] **Deck slot picker:** a dropdown in the deck section to choose which seat (1-4) a deck goes into.
- [ ] **Archidekt linking that doesn't look like data harvesting.** Today the site asks for your Archidekt username and password and signs in for you, because Archidekt has no API or OAuth. People will reasonably assume we're collecting their data. Replace it with:
  - import by public deck link, or by username for public decks only, with no Archidekt password at all;
  - a plain statement of what is fetched (only the decks you pick), that nothing else is read, and that nothing is stored beyond the decklist you save;
  - one-click deletion of any imported deck;
  - if signed-in import of private decks is ever kept, make it explicit opt-in, never store the token, and say so on screen.

### parser and web (bracket estimates)
- [ ] **Estimated bracket** from the decklist alone, similar to Archidekt's Commander Brackets. Count:
  - Game Changers;
  - tutors;
  - extra turns;
  - mass land denial;
  - known two-card combos.

  Show the bracket with the reasons that drove it. Card classification: parser. Screen: web.
  - [x] Card classification: each card document's `bracket` tags and `mtgfish.ir.bracket.estimate` (a073ae9). Combos wait on a combo list.
- [ ] **Actual bracket** from simulations, once a deck has been played enough for a reliable win turn. It comes from win turn and win rate against reference decks, with a confidence level and the number of games it's based on. Shown next to the estimate, flagged when they disagree. Stats: web. Reference decks and sanity checks: auditor.

## Phase 3: a learned AI that knows how to play each deck

The user's plan (15 Nov). It starts when about 95% of played cards are fully read and the rules are complete; the measure is weighted by play rate, see `play_rate_report`.
- **Deck profile** (the "political score"): a vector computed from the deck's cards, so one card's difference moves it a little.
- **A grid of profile nodes,** each with learned weights for card genres (ramp, draw, removal, threats and so on) and for attacking and targeting. The weights come from self-play over many decks.
- **A user's deck** gets weights interpolated from the nearest nodes. Decks far from every node are saved and trained on at the next monthly run.

Groundwork, which can be done earlier because it costs little and changes no behaviour:
- [ ] *(parser)* **Card genre tags** from the IR (ramp, draw, removal, wipe, counter, tutor, threat, protection), next to the bracket tags.
- [ ] *(parser)* **The AI reads its priorities from a weight list.** Today's values become the default weights, so games are unchanged.
- [ ] *(parser, AI)* **The "hover" preview records more.** The lookahead already plays one action out on a private copy (the spell, everything it triggers, nobody responding, draws counted but not seen) and summarises what changed. Add:
  - power, toughness and keyword changes (Craterhoof: +X/+X and trample);
  - damage dealt to players and creatures;
  - counters, mana and tokens with their stats;
  - the combat damage the board could deal afterwards.

  So "deal damage this turn" and "draw a card this turn" can both be scored (Lightning Bolt with Archmage of Runes).
- [ ] *(rules)* **Cheaper previews:** copy only what changes (copy-on-write, or an undo log) instead of the whole game for every option.
- [ ] *(web)* **Model weights are part of the engine build fingerprint,** so replays and the spot check stay exact. Inference stays in plain TS maths, never GPU, so every browser gets the same digest.

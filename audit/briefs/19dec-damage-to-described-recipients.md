Your kind: damage-to-described-recipients (86 texts, new today, CR 120.3): Fireball (X damage divided evenly, rounded down, among any number of targets, plus its extra cost per target beyond the first, CR 601.2f), Earthquake/Hurricane (each creature without flying and each player), Char and Arc Trail (two amounts to two recipients), Hellrider (the player or planeswalker it is attacking), The Rack (where X is 3 minus the number of cards in their hand). Build the most-played shapes by expanding into the engine's DAMAGE effects with the right recipients; leave the rest rejected.

# Brief for a rules-building agent (read all of it first)

You are building engine rules for named placeholder kinds in the MTG Commander simulator
(repo Fgcoffee/goldflyfishing). You are in a fresh clone of it on branch claude/modest-bohr-yqrqm7 (work on that branch). HARD DEADLINE: your work must be
pushed by 23:55 UTC (check `date -u` often). Push a smaller, green, correct build rather than nothing.

## How placeholders work
- The parser emits `DUMMY` effects whose `rule` is the kind name and whose `text` is the card's words.
  Kinds are declared in `mtgfish/parser/dummies.py` and `mtgfish/parser/families/*.py` (each has a
  `needs` sentence and a CR rule). `engine/status/dummy_backlog.md` lists kinds, sample cards, needs.
- The TypeScript engine (`engine/src`) switches off any ability holding an unbuilt placeholder
  (`isInactive` in `engine/src/rules/dummies.ts`).
- To list every text of your kinds, ranked by play rate, run from the repo root (takes a few
  minutes; run it in the background while you read the code):
  `MTGFISH_PARSE_STORE=off python -c "import sys; from mtgfish.data.db import CardDatabase; from mtgfish.parser import parse_card; from mtgfish.rules.cr600_spells_and_abilities.effects import EffectKind; K=set(sys.argv[1:]); db=CardDatabase(); db.registry(); [print(f'{x.rule}\t{c.name}\t{i}\t{x.text}') for i,c in enumerate(db.iter_by_play_rate()) for f in parse_card(c).faces for a in f.abilities for e in a.effects for x in e.walk() if x.kind is EffectKind.DUMMY and x.rule in K]" <kind> <kind> > /tmp/kind_texts.tsv`
  If the card database isn't available in this container, use the samples and needs in
  `engine/status/dummy_backlog.md` and the kind's patterns in `mtgfish/parser/dummies.py` /
  `mtgfish/parser/families/*.py`.

## How to build a kind (follow the existing models in engine/src/rules/dummies.ts)
Models: `laceColourOf`/`laceSpell` (a spell), `preventAllOf`/`preventAllStatic` (a static),
`bloodMoonTypeOf`/`bloodMoonStatic`, `counterReplacementStatic`, and the "this turn" spell
registration in `spellStaticsAsItResolves`. Steps:
1. A reader `xxxOf(text)` that returns the IR (or a parsed shape) for the wordings you handle and
   `null` otherwise. Handle the most-played wordings first.
2. Expand the DUMMY into IR the engine already executes (Effect/Ability JSON objects, kinds via
   `ir("EffectKind.X")`), or add engine logic where nothing existing fits. Hook it into
   `activeAbilities` / `isExpanded` (or wherever the kind's timing needs it).
3. Add the kind to `IMPLEMENTED_DUMMIES` in `engine/src/rules/dummies.ts` AND to
   `ENGINE_IMPLEMENTED` in `mtgfish/parser/dummies.py` (the two sets must stay equal), and an
   `UNDERSTOOD` entry `(e) => xxxOf(String(e.text ?? "")) !== null` so only wordings you read count.
4. In `engine/status/partial_kinds.json`, add `"<kind>": {"accepted": [exact texts you handle],
   "rejected": [...]}` (keys sorted like the file).
5. A real-card test `engine/test/rules/<kind>_real.test.ts`, modelled on
   `engine/test/rules/prevent_all_real.test.ts` or `lace_real.test.ts`: the card does what it says
   in a game, and an unhandled wording stays inactive.
6. Append a short dated entry to `engine/status/rules.md` (what is built, CR basis, wordings).

## Correctness: the Comprehensive Rules decide
Every behaviour must match the CR and the card's rulings as you know them. Cite CR numbers in
comments. Look up the CR text locally:
`python -c "from mtgfish.rules.kernel import citations as c; print(c.rule('613.1d').text)"`.
The auditor checks every build against the CR; a wrong rule is worse than an unbuilt one.

## Setup and checks
- Setup once: `cd engine && npm ci` (if node_modules is missing).
- For Python always set `MTGFISH_PARSE_STORE=off`. If the Python tests can't load the card
  database in this container, say so in your commit message and rely on the engine checks.
- Before committing: `cd engine && npx tsc --noEmit && npx vitest run` must be all green, and
  `python -m pytest -q tests/parser/test_dummies.py tests/tools/test_placeholder_guide.py -p no:cacheprovider`.
- Run vitest on your own test file while developing (`npx vitest run test/rules/<file>`), the
  full suite once before committing.
- Do NOT edit: the parser grammar, `schema/readings.lock`, `schema/fixtures*`, `docs/PLACEHOLDERS.md`,
  `engine/status/dummy_backlog.md` (others regenerate them). Don't run `ruff format` on parser files.

## Commit and push
- Message: `[rules] Built: <kinds>` then a body with the CR basis, the wordings accepted (n of m
  texts), the tests, and these trailers on their own lines at the end:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
  `Claude-Session: <your own session link>`
- Then: `git fetch -q origin claude/modest-bohr-yqrqm7 && git merge --no-edit FETCH_HEAD`.
  Conflicts: in `IMPLEMENTED_DUMMIES`, `ENGINE_IMPLEMENTED`, `UNDERSTOOD`, the `activeAbilities`
  chain and `isExpanded`, keep BOTH sides' additions; in `partial_kinds.json` keep both entries
  (valid JSON); `schema/readings.lock`, `schema/fixtures*`, `docs/*`, `engine/status/dummy_backlog.md`:
  `git checkout --theirs <file>`; `engine/status/rules.md`: keep both. After a conflicted merge
  re-run tsc and vitest. Then `git push origin HEAD:claude/modest-bohr-yqrqm7`; if rejected,
  fetch, merge and push again (up to 5 tries).
- Never force-push. Never rewrite history.

Other agents are building other kinds on the same branch at the same time; expect merges.

## Report back (your final message)
Kinds built; wordings accepted out of the kind's texts (and how many cards); CR basis in one line
each; test results; the pushed commit hash; anything you were unsure of against the CR.

## Your kinds' texts (kind, card, play rank, placeholder text), most played first
```
damage-to-described-recipients	Chandra's Ignition	464	Target creature you control deals damage equal to its power to each other creature and each opponent.
damage-to-described-recipients	End the Festivities	2300	this deals 1 damage to each opponent and each creature and planeswalker they control.
damage-to-described-recipients	Tectonic Hazard	2743	this deals 1 damage to each opponent and each creature they control.
damage-to-described-recipients	Earthquake	2947	this deals X damage to each creature without flying and each player.
damage-to-described-recipients	Volcanic Torrent	4036	this deals X damage to each creature and planeswalker your opponents control, where X is the number of spells you've cast this turn.
damage-to-described-recipients	Fireball	4540	this deals X damage divided evenly, rounded down, among any number of targets.
damage-to-described-recipients	Magmaquake	5366	this deals X damage to each creature without flying and each planeswalker.
damage-to-described-recipients	Soul Immolation	5657	this deals X damage to each opponent and each creature they control.
damage-to-described-recipients	Insult // Injury	6185	this deals 2 damage to target creature and 2 damage to target player or planeswalker.
damage-to-described-recipients	Needle Drop	6787	this deals 1 damage to any target that was dealt damage this turn.
damage-to-described-recipients	Rolling Earthquake	7938	this deals X damage to each creature without horsemanship and each player.
damage-to-described-recipients	Hurricane	9049	this deals X damage to each creature with flying and each player.
damage-to-described-recipients	Hobbit's Sting	9292	this deals X damage to target creature, where X is the number of creatures you control plus the number of Foods you control.
damage-to-described-recipients	Impending Flux	9297	this deals X damage to each opponent and each creature they control, where X is 1 plus the number of spells you've cast from anywhere other than your hand this turn.
damage-to-described-recipients	Lavalanche	9439	this deals X damage to target player or planeswalker and each creature that player or that planeswalker's controller controls.
damage-to-described-recipients	Let the Galaxy Burn	9940	this deals X plus 2 damage to each creature that didn't enter this turn.
damage-to-described-recipients	Volcanic Offering	11164	this deals 7 damage to target creature you don't control and 7 damage to target creature of an opponent's choice you don't control.
damage-to-described-recipients	Bonfire of the Damned	11549	this deals X damage to target player or planeswalker and each creature that player or that planeswalker's controller controls.
damage-to-described-recipients	Reckless Rage	11998	this deals 4 damage to target creature you don't control and 2 damage to target creature you control.
damage-to-described-recipients	Molten Disaster	12289	this deals X damage to each creature without flying and each player.
damage-to-described-recipients	Squall Line	13430	this deals X damage to each creature with flying and each player.
damage-to-described-recipients	Frantic Firebolt	14065	this deals X damage to target creature, where X is 2 plus the number of cards in your graveyard that are instant cards, sorcery cards, and/or have an Adventure.
damage-to-described-recipients	Rending Volley	14067	this deals 4 damage to target white or blue creature.
damage-to-described-recipients	Judgment Bolt	14691	this deals 5 damage to target creature and X damage to that creature's controller, where X is the number of Equipment you control.
damage-to-described-recipients	Shower of Sparks	15445	this deals 1 damage to target creature and 1 damage to target player or planeswalker.
damage-to-described-recipients	Coward // Killer	15836	this deals 3 damage to target creature and each other creature that shares a creature type with it.
damage-to-described-recipients	Conduct Electricity	15915	this deals 6 damage to target creature and 2 damage to up to one target creature token.
damage-to-described-recipients	Fault Line	16208	this deals X damage to each creature without flying and each player.
damage-to-described-recipients	Chandra's Fury	16613	this deals 4 damage to target player or planeswalker and 1 damage to each creature that player or that planeswalker's controller controls.
damage-to-described-recipients	Chandra's Outrage	16622	this deals 4 damage to target creature and 2 damage to that creature's controller.
damage-to-described-recipients	Zenith Flare	16635	this deals X damage to any target and you gain X life, where X is the number of cards with a cycling ability in your graveyard.
damage-to-described-recipients	Searing Blaze	17302	this deals 1 damage to target player or planeswalker and 1 damage to target creature that player or that planeswalker's controller controls.
damage-to-described-recipients	Disaster Radius	17535	this deals X damage to each creature your opponents control, where X is the revealed card's mana value.
damage-to-described-recipients	Volcanic Spray	18090	this deals 1 damage to each creature without flying and each player.
damage-to-described-recipients	Street Spasm	18485	this deals X damage to target creature without flying you don't control.
damage-to-described-recipients	Thunder Salvo	18520	this deals X damage to target creature, where X is 2 plus the number of other spells you've cast this turn.
damage-to-described-recipients	Flame Sweep	18716	this deals 2 damage to each creature except for creatures you control with flying.
damage-to-described-recipients	Radiating Lightning	19551	this deals 3 damage to target player and 1 damage to each creature that player controls.
damage-to-described-recipients	Arc Trail	19923	this deals 2 damage to any target and 1 damage to any other target.
damage-to-described-recipients	Seismic Wave	20294	this deals 2 damage to any target and 1 damage to each nonartifact creature target opponent controls.
damage-to-described-recipients	Boulder Dash	20525	this deals 2 damage to any target and 1 damage to any other target.
damage-to-described-recipients	Trick Shot	20974	this deals 6 damage to target creature and 2 damage to up to one other target creature token.
damage-to-described-recipients	Orcish Cannonade	21327	this deals 2 damage to any target and 3 damage to you.
damage-to-described-recipients	Char	21431	this deals 4 damage to any target and 2 damage to you.
damage-to-described-recipients	Radiant Flames	21931	this deals X damage to each creature, where X is the number of colors of mana spent to cast this spell.
damage-to-described-recipients	Hungry Flames	22475	this deals 3 damage to target creature and 2 damage to target player or planeswalker.
damage-to-described-recipients	Psionic Blast	22634	this deals 4 damage to any target and 2 damage to you.
damage-to-described-recipients	Cunning Strike	22920	this deals 2 damage to target creature and 2 damage to target player or planeswalker.
damage-to-described-recipients	Homing Lightning	23150	this deals 4 damage to target creature and each other creature with the same name as that creature.
damage-to-described-recipients	Firespout	23395	this deals 3 damage to each creature without flying if {R} was spent to cast this spell and 3 damage to each creature with flying if {G} was spent to cast this spell.
damage-to-described-recipients	Flame Wave	23673	this deals 4 damage to target player or planeswalker and each creature that player or that planeswalker's controller controls.
damage-to-described-recipients	Carnival // Carnage	23741	this deals 1 damage to target creature or planeswalker and 1 damage to that permanent's controller.
damage-to-described-recipients	Cone of Flame	24558	this deals 1 damage to any target, 2 damage to another target, and 3 damage to a third target.
damage-to-described-recipients	First Volley	24717	this deals 1 damage to target creature and 1 damage to that creature's controller.
damage-to-described-recipients	Tribal Flames	25174	this deals X damage to any target, where X is the number of basic land types among lands you control.
damage-to-described-recipients	Unleash Shell	25205	this deals 5 damage to target creature or planeswalker and 2 damage to that permanent's controller.
damage-to-described-recipients	Artillery Blast	26098	this deals X damage to target tapped creature, where X is 1 plus the number of basic land types among lands you control.
damage-to-described-recipients	Inflame	26174	this deals 2 damage to each creature dealt damage this turn.
damage-to-described-recipients	Sizzling Barrage	26979	this deals 4 damage to target creature that blocked this turn.
damage-to-described-recipients	Borrowing the East Wind	27158	this deals X damage to each creature with horsemanship and each player.
damage-to-described-recipients	Cleansing Beam	27355	this deals 2 damage to target creature and each other creature that shares a color with it.
damage-to-described-recipients	Dwarven Catapult	27381	this deals X damage divided evenly, rounded down, among all creatures target opponent controls.
damage-to-described-recipients	Punish the Enemy	27861	this deals 3 damage to target player or planeswalker and 3 damage to target creature.
damage-to-described-recipients	Calamitous Cave-In	28299	this deals X damage to each creature and each planeswalker, where X is the number of Caves you control plus the number of Cave cards in your graveyard.
damage-to-described-recipients	Kaleidoscorch	28490	this deals X damage to any target, where X is the number of colors of mana spent to cast this spell.
damage-to-described-recipients	Galvanic Bombardment	28577	this deals X damage to target creature, where X is 2 plus the number of cards named this in your graveyard.
damage-to-described-recipients	Synchronized Spellcraft	28876	this deals 4 damage to target creature and X damage to that creature's controller, where X is the number of creatures in your party.
damage-to-described-recipients	Hail Storm	29009	this deals 2 damage to each attacking creature and 1 damage to you and each creature you control.
damage-to-described-recipients	Claws of Wirewood	29374	this deals 3 damage to each creature with flying and each player.
damage-to-described-recipients	Eternal Flame	29873	this deals X damage to target opponent or planeswalker and half X damage, rounded up, to you, where X is the number of Mountains you control.
```

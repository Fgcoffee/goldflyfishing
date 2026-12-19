Your kinds: becomes-creature-with-quoted-ability (12: the man-lands Raging Ravine, Den of the Bugbear, Restless Spire, Lavaclaw Reaches, Celestial-style animation plus a quoted granted ability; CR 613.1d, layers 4, 5, 6, 7b; indefinite without a duration, CR 611.2c; the built becomes-creature-until-end-of-turn kind is the model), then create-described-tokens (CR 111.2) and counters-on-described-recipients (CR 122.1) shapes if time allows.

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
becomes-creature-with-quoted-ability	Raging Ravine	2818	Until end of turn, this land becomes a 3/3 red and green Elemental creature with "Whenever this creature attacks, put a +1/+1 counter on it." It's still a land.
becomes-creature-with-quoted-ability	Den of the Bugbear	3051	Until end of turn, this land becomes a 3/2 red Goblin creature with "Whenever this creature attacks, create a 1/1 red Goblin creature token that's tapped and attacking." It's still a land.
becomes-creature-with-quoted-ability	Restless Spire	4242	Until end of turn, this land becomes a 2/1 blue and red Elemental creature with "During your turn, this creature has first strike." It's still a land.
becomes-creature-with-quoted-ability	Lavaclaw Reaches	7921	Until end of turn, this land becomes a 2/2 black and red Elemental creature with "{X}: This creature gets +X/+0 until end of turn." It's still a land.
becomes-creature-with-quoted-ability	Wandering Fumarole	8002	Until end of turn, this land becomes a 1/4 blue and red Elemental creature with "{0}: Switch this creature's power and toughness until end of turn." It's still a land.
becomes-creature-with-quoted-ability	Hive of the Eye Tyrant	8013	Until end of turn, this land becomes a 3/3 black Beholder creature with menace and "Whenever this creature attacks, exile target card from defending player's graveyard." It's still a land.
becomes-creature-with-quoted-ability	Great Hall of the Biblioplex	8074	If this land isn't a creature, it becomes a 2/4 Wizard creature with "Whenever you cast an instant or sorcery spell, this creature gets +1/+0 until end of turn." It's still a land.
becomes-creature-with-quoted-ability	Iron Man Armor	8924	If this Equipment isn't a creature, it becomes a 0/0 Construct Hero artifact creature with flying and "This creature gets +1/+1 for each artifact you control" until end of turn.
becomes-creature-with-quoted-ability	Svogthos, the Restless Tomb	12876	Until end of turn, this land becomes a black and green Plant Zombie creature with "This creature's power and toughness are each equal to the number of creature cards in your graveyard." It's still a land.
becomes-creature-with-quoted-ability	Chimeric Mass	14611	Until end of turn, this artifact becomes a Construct artifact creature with "This creature's power and toughness are each equal to the number of charge counters on it."
becomes-creature-with-quoted-ability	Genju of the Fields	26054	Until end of turn, enchanted Plains becomes a 2/5 white Spirit creature with "Whenever this creature deals damage, its controller gains that much life." It's still a land.
becomes-creature-with-quoted-ability	Genju of the Fens	26663	Until end of turn, enchanted Swamp becomes a 2/2 black Spirit creature with "{B}: This creature gets +1/+1 until end of turn." It's still a land.
create-described-tokens	Revenge of the Rats	6028	Create a tapped 1/1 black Rat creature token for each creature card in your graveyard.
create-described-tokens	Birth of the Imperium	7578	Create a 2/2 white Astartes Warrior creature token with vigilance for each opponent you have.
create-described-tokens	Rise from the Tides	7803	Create a tapped 2/2 black Zombie creature token for each instant and sorcery card in your graveyard.
create-described-tokens	Audience with Trostani	9809	Create a 0/1 green Plant creature token, then draw cards equal to the number of differently named creature tokens you control.
create-described-tokens	Indulge // Excess	11417	Create a Treasure token for each creature you controlled that dealt combat damage to a player this turn.
create-described-tokens	Fresh Meat	12234	Create a 3/3 green Beast creature token for each creature put into your graveyard from the battlefield this turn.
create-described-tokens	Crash the Party	13160	Create a tapped 4/4 green Rhino Warrior creature token for each tapped creature you control.
create-described-tokens	The Eleventh Hour	13230	Create a Food token and a 1/1 white Human creature token with "Doctor spells you cast cost {1} less to cast."
create-described-tokens	Form a Posse	14007	Create X 1/1 red Mercenary creature tokens with "{T}: Target creature you control gets +1/+0 until end of turn. Activate only as a sorcery."
create-described-tokens	Seize the Storm	14659	Create a red Elemental creature token with trample and "This token's power and toughness are each equal to the number of instant and sorcery cards in your graveyard plus the number of cards with flashback you own in exile."
create-described-tokens	Rite of Belzenlok	16153	Create a 6/6 black Demon creature token with flying, trample, and "At the beginning of your upkeep, sacrifice another creature. If you can't, this token deals 6 damage to you."
create-described-tokens	Ratcatcher Trainee // Pest Problem	17084	Create two 1/1 black Rat creature tokens with "This token can't block."
create-described-tokens	Exotic Pets	17442	Create two 1/1 blue Fish creature tokens with "This token can't be blocked." Then for each kind of counter among creatures you control, put a counter of that kind on either of those tokens.
create-described-tokens	Satyr's Cunning	18748	Create a 1/1 red Satyr creature token with "This token can't block."
create-described-tokens	Bestial Menace	19088	Create a 1/1 green Snake creature token, a 2/2 green Wolf creature token, and a 3/3 green Elephant creature token.
create-described-tokens	Flash Foliage	19950	Create a 1/1 green Saproling creature token that's blocking target creature attacking you.
create-described-tokens	Herd Migration	20703	Create a 3/3 green Beast creature token for each basic land type among lands you control.
create-described-tokens	Invasion of Kylem // Valor's Reach Tag Team	21178	Create two 3/2 red and white Warrior creature tokens with "Whenever this token and at least one other creature token attack, put a +1/+1 counter on this token."
create-described-tokens	Goblin Gathering	21266	Create a number of 1/1 red Goblin creature tokens equal to two plus the number of cards named this in your graveyard.
create-described-tokens	Unified Front	21320	Create a 1/1 white Kor Ally creature token for each color of mana spent to cast this spell.
create-described-tokens	Sweep the Skies	22103	Create a 1/1 colorless Thopter artifact creature token with flying for each color of mana spent to cast this spell.
create-described-tokens	Spore Burst	25878	Create a 1/1 green Saproling creature token for each basic land type among lands you control.
create-described-tokens	Ordered Migration	28061	Create a 1/1 blue Bird creature token with flying for each basic land type among lands you control.
counters-on-described-recipients	Silkguard	2326	Put a +1/+1 counter on each of up to X target creatures you control.
counters-on-described-recipients	Fangs of Kalonia	2596	Put a +1/+1 counter on target creature you control, then double the number of +1/+1 counters on each creature that had a +1/+1 counter put on it this way.
counters-on-described-recipients	Incremental Blight	6123	Put a -1/-1 counter on target creature, two -1/-1 counters on another target creature, and three -1/-1 counters on a third target creature.
counters-on-described-recipients	Vault 12: The Necropolis	6688	Put two +1/+1 counters on each creature you control that's a Zombie or Mutant.
counters-on-described-recipients	Signature Slam	7992	Put a +1/+1 counter on target creature you control, then each modified creature you control deals damage equal to its power to target creature you don't control.
counters-on-described-recipients	Incremental Growth	18230	Put a +1/+1 counter on target creature, two +1/+1 counters on another target creature, and three +1/+1 counters on a third target creature.
counters-on-described-recipients	River Heralds' Boon	25130	Put a +1/+1 counter on target creature and a +1/+1 counter on up to one target Merfolk.
counters-on-described-recipients	Stand Together	30922	Put two +1/+1 counters on target creature and two +1/+1 counters on another target creature.
```

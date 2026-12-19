Your kinds: copy-spell (22 texts: Thunderclap Drake, Galvanic Iteration, Double Major: put a copy of the named spell on the stack, its controller may choose new targets, CR 707.10, 707.10c) and create-token-copy (22 texts: create a token that is a copy of the named object, with the stated exceptions to the copiable values, CR 707.2, 707.9, 111.4). Check what COPY_SPELL and COPY_PERMANENT support in the engine first and expand into them.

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
copy-spell	Thunderclap Drake	2198	When you next cast an instant or sorcery spell this turn, copy it for each time you've cast your commander from the command zone this game. You may choose new targets for the copies.
copy-spell	Galvanic Iteration	3020	When you next cast an instant or sorcery spell this turn, copy that spell. You may choose new targets for the copy.
copy-spell	Double Major	3169	Copy target creature spell you control, except it isn't legendary if the spell is legendary.
copy-spell	Ral, Storm Conduit	3821	When you next cast an instant or sorcery spell this turn, copy that spell. You may choose new targets for the copy.
copy-spell	Storm King's Thunder	5807	When you next cast an instant or sorcery spell this turn, copy that spell X times. You may choose new targets for the copies.
copy-spell	Fork	7615	Copy target instant or sorcery spell, except that the copy is red. You may choose new targets for the copy.
copy-spell	Teach by Example	7768	When you next cast an instant or sorcery spell this turn, copy that spell. You may choose new targets for the copy.
copy-spell	Myojin of Cryptic Dreams	7857	Copy target permanent spell you control three times.
copy-spell	Errant, Street Artist	8922	Copy target spell you control that wasn't cast. You may choose new targets for the copy.
copy-spell	The Clone Saga	9137	When you next cast a creature spell this turn, copy it, except the copy isn't legendary.
copy-spell	Complete the Circuit	9173	When you next cast an instant or sorcery spell this turn, copy that spell twice. You may choose new targets for the copies.
copy-spell	Dual Strike	10236	When you next cast an instant or sorcery spell with mana value 4 or less this turn, copy that spell. You may choose new targets for the copy.
copy-spell	Rimefire Torque	10448	When you next cast an instant or sorcery spell this turn, copy it. You may choose new targets for the copy.
copy-spell	Cursed Recording	10739	When you next cast an instant or sorcery spell this turn, copy that spell. You may choose new targets for the copy.
copy-spell	Doublecast	11654	When you next cast an instant or sorcery spell this turn, copy that spell. You may choose new targets for the copy.
copy-spell	Pigment Wrangler // Striking Palette	13848	When you next cast an instant or sorcery spell this turn, copy that spell. You may choose new targets for the copy.
copy-spell	Chandra, the Firebrand	14047	When you next cast an instant or sorcery spell this turn, copy that spell. You may choose new targets for the copy.
copy-spell	Howl of the Horde	14092	When you next cast an instant or sorcery spell this turn, copy that spell. You may choose new targets for the copy.
copy-spell	Loki Laufeyson	15029	When you next cast an instant or sorcery spell with mana value less than or equal to its power this turn, copy that spell. You may choose new targets for the copy.
copy-spell	Echo Mage	16664	Copy target instant or sorcery spell twice. You may choose new targets for the copies.
copy-spell	Gadwick's First Duel	20200	When you next cast an instant or sorcery spell with mana value 3 or less this turn, copy that spell. You may choose new targets for the copy.
copy-spell	Mirror Sheen	26706	Copy target instant or sorcery spell that targets you. You may choose new targets for the copy.
create-token-copy	Irenicus's Vile Duplication	957	Create a token that's a copy of target creature you control, except the token has flying and it isn't legendary.
create-token-copy	Quantum Misalignment	1713	Create a token that's a copy of target creature you control, except it isn't legendary.
create-token-copy	Electroduplicate	2088	Create a token that's a copy of target creature you control, except it has haste and "At the beginning of the end step, sacrifice this token."
create-token-copy	Doppelgang	3012	For each of X target permanents, create X tokens that are copies of that permanent.
create-token-copy	Heat Shimmer	3327	Create a token that's a copy of target creature, except it has haste and "At the beginning of the end step, exile this token."
create-token-copy	Echocasting Symposium	4020	Target player creates a token that's a copy of target creature you control.
create-token-copy	Urza, Prince of Kroog	4545	Create a token that's a copy of target artifact you control, except it's a 1/1 Soldier creature in addition to its other types.
create-token-copy	Cleaver Skaab	4657	Create two tokens that are copies of the sacrificed creature.
create-token-copy	Grist, Voracious Larva // Grist, the Plague Swarm	4747	For each creature card in your graveyard, create a token that's a copy of it, except it's a 1/1 black and green Insect.
create-token-copy	Chandra, Flameshaper	5649	Create a token that's a copy of target creature you control, except it has haste and "At the beginning of the end step, sacrifice this token."
create-token-copy	Croaking Counterpart	6100	Create a token that's a copy of target non-Frog creature, except it's a 1/1 green Frog.
create-token-copy	Aggressive Biomancy	6901	Create X tokens that are copies of target creature you control, except they have "When this token enters, it fights up to one target creature you don't control."
create-token-copy	Elminster's Simulacrum	7002	For each opponent, you create a token that's a copy of up to one target creature that player controls.
create-token-copy	Multiversal Recruitment	8973	Create a token that's a copy of target creature you control, except it isn't legendary.
create-token-copy	Multiversal Incursion	9789	For each nontoken creature you control, create a token that's a copy of that creature, except it isn't legendary.
create-token-copy	Jace, Cunning Castaway	10806	Create two tokens that are copies of this, except they're not legendary.
create-token-copy	Parallel Evolution	12035	For each creature token on the battlefield, its controller creates a token that's a copy of that creature.
create-token-copy	Kindle the Inner Flame	12847	Create a token that's a copy of target creature you control, except it has haste and "At the beginning of the end step, sacrifice this token."
create-token-copy	The Eleventh Hour	13230	Create a token that's a copy of target creature, except it's a legendary Alien named Prisoner Zero.
create-token-copy	Face Yourself	14937	For each creature target player controls, create a token that's a copy of that creature, except it has haste and "At the beginning of the end step, if you don't control a planeswalker, sacrifice this token."
create-token-copy	Romana II	15968	Create a tapped token that's a copy of target token that entered this turn.
create-token-copy	Replicator	21484	Create a tapped token that's a copy of target token you control.
```

Your kinds: gain-control (13 texts: Olivia Voldaren, The Akroan War: gain control of the named permanent for the stated duration, CR 613.1b layer 2, 800.4a), exchange-control (10: Oko, Thief of Crowns, Role Reversal: exchange control of two permanents, CR 701.12b, both must still be legal or nothing happens), and vote (16: Council's Judgment, Expropriate, CR 701.38) if time allows. Check what GAIN_CONTROL and EXCHANGE_CONTROL already do in the engine and expand into them.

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
gain-control	Olivia Voldaren	6513	Gain control of target Vampire for as long as you control this.
gain-control	The Akroan War	7750	Gain control of target creature for as long as this Saga remains on the battlefield.
gain-control	The Horus Heresy	9521	For each opponent, gain control of up to one target nonlegendary creature that player controls for as long as this Saga remains on the battlefield.
gain-control	Vault 87: Forced Evolution	11391	Gain control of target non-Mutant creature for as long as you control this Saga.
gain-control	Vedalken Shackles	11925	Gain control of target creature with power less than or equal to the number of Islands you control for as long as this artifact remains tapped.
gain-control	Simic Manipulator	12910	{T}, Remove one or more +1/+1 counters from this creature: Gain control of target creature with power less than or equal to the number of +1/+1 counters removed this way.
gain-control	Cytoplast Manipulator	13936	Gain control of target creature with a +1/+1 counter on it for as long as this creature remains on the battlefield.
gain-control	Helm of Possession	15162	Gain control of target creature for as long as you control this artifact and this artifact remains tapped.
gain-control	Callous Oppressor	15987	Gain control of target creature that isn't of the chosen type for as long as this creature remains tapped.
gain-control	Ritual of the Machine	18316	Gain control of target nonartifact, nonblack creature.
gain-control	The Super Hero Civil War	18695	Gain control of up to two target creatures with total mana value 6 or less for as long as this Saga remains on the battlefield.
gain-control	Rubinia Soulsinger	19472	Gain control of target creature for as long as you control this and this remains tapped.
gain-control	Seasinger	21485	Gain control of target creature whose controller controls an Island for as long as you control this creature and this creature remains tapped.
gain-control	Aladdin	22436	Gain control of target artifact for as long as you control this creature.
gain-control	Preacher	22497	For as long as this creature remains tapped, gain control of target creature of an opponent's choice they control.
gain-control	Rootwater Matriarch	24528	Gain control of target creature for as long as that creature is enchanted.
gain-control	Willow Satyr	24563	Gain control of target legendary creature for as long as you control this creature and this creature remains tapped.
gain-control	Evangelize	25019	Gain control of target creature of an opponent's choice they control.
gain-control	Exert Influence	26169	Gain control of target creature if its power is less than or equal to the number of colors of mana spent to cast this spell.
gain-control	Old Man of the Sea	26248	Gain control of target creature with power less than or equal to this creature's power for as long as this creature remains tapped and that creature's power remains less than or equal to this creature's power.
gain-control	Jabari's Influence	27382	Gain control of target nonartifact, nonblack creature that attacked you this turn and put a -1/-0 counter on it.
gain-control	Infernal Denizen	27847	Gain control of target creature for as long as this creature remains on the battlefield.
gain-control	Scarwood Bandits	28479	Unless an opponent pays {2}, gain control of target artifact for as long as this creature remains on the battlefield.
gain-control	Thrull Champion	29785	Gain control of target Thrull for as long as you control this creature.
gain-control	Hivis of the Scale	30510	Gain control of target Dragon for as long as you control this and this remains tapped.
exchange-control	Oko, Thief of Crowns	2084	Exchange control of target artifact or creature you control and target creature an opponent controls with power 3 or less.
exchange-control	Role Reversal	7822	Exchange control of two target permanents that share a permanent type.
exchange-control	Bilbo, Luckwearer // Burglar's Plot	9768	Exchange control of two target nonland permanents that share a card type.
exchange-control	Avarice Totem	14369	Exchange control of this artifact and target nonland permanent.
exchange-control	Legerdemain	15722	Exchange control of target artifact or creature and another target permanent that shares one of those types with it.
exchange-control	Trade the Helm	16242	Exchange control of target artifact or creature you control and target artifact or creature an opponent controls.
exchange-control	Political Trickery	18231	Exchange control of target land you control and target land an opponent controls.
exchange-control	Shifting Loyalties	21906	Exchange control of two target permanents that share a card type.
exchange-control	Shrewd Negotiation	25258	Exchange control of target artifact you control and target artifact or creature you don't control.
exchange-control	Phyrexian Infiltrator	26266	Exchange control of this creature and target creature.
vote	Expropriate	2506	Starting with you, each player votes for time or money. For each time vote, take an extra turn after this one. For each money vote, choose a permanent owned by the voter and gain control of it. Exile this.
vote	Council's Judgment	3561	Starting with you, each player votes for a nonland permanent you don't control. Exile each permanent with the most votes or tied for most votes.
vote	Selvala's Stampede	4011	Starting with you, each player votes for wild or free. Reveal cards from the top of your library until you reveal a creature card for each wild vote. Put those creature cards onto the battlefield, then shuffle the rest into your library. You may put a permanent card from your hand onto the battlefield for each free vote.
vote	Plea for Power	5720	Starting with you, each player votes for time or knowledge. If time gets more votes, take an extra turn after this one. If knowledge gets more votes or the vote is tied, draw three cards.
vote	Path of the Pyromancer	6915	Starting with you, each player votes for planeswalk or chaos. If planeswalk gets more votes, planeswalk. If chaos gets more votes or the vote is tied, chaos ensues.
vote	Capital Punishment	9573	Starting with you, each player votes for death or taxes. Each opponent sacrifices a creature of their choice for each death vote and discards a card for each taxes vote.
vote	Sail into the West	10004	Starting with you, each player votes for return or embark. If return gets more votes, each player returns up to two cards from their graveyard to their hand, then you exile this. If embark gets more votes or the vote is tied, each player may discard their hand and draw seven cards.
vote	Tyrant's Choice	10811	Starting with you, each player votes for death or torture. If death gets more votes, each opponent sacrifices a creature of their choice. If torture gets more votes or the vote is tied, each opponent loses 4 life.
vote	Trial of a Time Lord	10868	Starting with you, each player votes for innocent or guilty. If guilty gets more votes, the owner of each card exiled with this Saga puts that card on the bottom of their library.
vote	Path of the Animist	10995	Starting with you, each player votes for planeswalk or chaos. If planeswalk gets more votes, planeswalk. If chaos gets more votes or the vote is tied, chaos ensues.
vote	Bite of the Black Rose	12085	Starting with you, each player votes for sickness or psychosis. If sickness gets more votes, creatures your opponents control get -2/-2 until end of turn. If psychosis gets more votes or the vote is tied, each opponent discards two cards.
vote	Travel Through Caradhras	12834	Starting with you, each player votes for Redhorn Pass or Mines of Moria. For each Redhorn Pass vote, search your library for a basic land card and put it onto the battlefield tapped. If you search your library this way, shuffle. For each Mines of Moria vote, return a card from your graveyard to your hand.
vote	Fateful Tempest	14061	Starting with you, each player votes for past or present. You mill a card for each past vote, then this deals damage to each opponent equal to the total mana value of cards milled this way. Exile the top card of your library for each present vote. Until the end of your next turn, you may play the exiled cards.
vote	Path of the Ghosthunter	16219	Starting with you, each player votes for planeswalk or chaos. If planeswalk gets more votes, planeswalk. If chaos gets more votes or the vote is tied, chaos ensues.
vote	Path of the Schemer	17983	Starting with you, each player votes for planeswalk or chaos. If planeswalk gets more votes, planeswalk. If chaos gets more votes or the vote is tied, chaos ensues.
vote	Path of the Enigma	19817	Starting with you, each player votes for planeswalk or chaos. If planeswalk gets more votes, planeswalk. If chaos gets more votes or the vote is tied, chaos ensues.
```

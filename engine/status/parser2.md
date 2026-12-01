# parser-2 session: status

Area: keywords, costs, trigger conditions and activation restrictions
(`costs.py`, `triggers.py`, `compile.py`, and the keyword builders in
`mtgfish/rules/cr700_additional_rules/`). Commits are prefixed `[ir2]`.

## Done

- **Batch 1: keyword dummies (L2).** Keywords the parser reads whole but the
  engine can't do yet are now a named `DUMMY` (`keyword-<name>`) carrying the
  keyword's parameter: `amount` (Annihilator 4, Hideaway 4, Fabricate 3,
  Impending 4), `pay_cost` (Plot, Encore, Eternalize, Impending...), `targets`
  (a quality) and, for Gift, `keywords[0]` = what is given ("a card", "a
  tapped fish"). Before, they were inert (UNPARSED) or unread.
  - 39 keywords: every `MISBUILT_KEYWORDS` entry (storm, hideaway, gift,
    spree, evolve, fabricate, annihilator, living weapon, miracle, encore,
    embalm/eternalize, aftermath, soulbond, ...) plus myriad, double team,
    teamwork, intensity, plot and beam me up.
  - Registry: `cr702_keyword_impl.KEYWORD_DUMMIES` (what the engine needs, CR
    section). `parser/dummies.py` appends one `Dummy` per entry
    (`_keyword_dummies()`, a 12-line addition at the end of the registry;
    lead, that's the only change in your file), so they're on the backlog.
  - Census: +645 abilities, +363 cards, 0 lost, 0 changed meaning.
  - Tests: `tests/parser/test_keyword_dummies.py`; the "misbuilt keyword is
    inert/unread" tests now check it's the named dummy. Engine:
    `audit_triage_parser_real.test.ts` F34 embalm now expects the dummy.
  - Rules session: the new rows are at the top of `dummy_backlog.md`
    (`keyword-storm` 3 top-1,000 cards, `keyword-hideaway` 3, `keyword-gift` 2).

- **Batch 2: costs and station thresholds (L3).**
  - Costs now read: energy ("Pay {E}{E}", "Pay eight {E}", "Pay X {E}"; 60
    cards: Aether Hub, Aetherworks Marvel...), "Mill a card" (Millikin),
    "Put a -1/-1 counter on this creature" (Devoted Druid, Wall of Roots,
    Mazemind Tome), sacrifice lists ("Sacrifice a Swamp and a Forest",
    "Sacrifice this and a legendary artifact", the Heralds' three colours),
    "Waterbend {N}" (charged as its mana: the conservative half, like exert;
    tapping artifacts/creatures to help pay is not modelled), and "Descend N
    -" before a cost.
  - Station thresholds (CR 721.2a): "12+ | ..." on Spacecraft and Planets gates
    the abilities of that box (the paragraphs after it too, until the next
    threshold) on "this has N or more charge counters": intervening-if on a
    trigger, `activation_condition` on an activated ability, a self-grant on a
    keyword (the engine's `hasKeyword` never reads a condition on the keyword
    itself), `static_condition` otherwise. Only on a card with Station, so
    die-roll rows ("15+ |") are untouched. Rules session: CR 721.2b (a creature
    with the box's P/T at N+) is the printed card's, not the parser's.
  - Census: +107 cards (+194 abilities), 0 lost; Reiterating Bolt's replicate
    energy cost reads (test updated), Angel's Herald's cost reads as three
    sacrifices (its "stays unread" case removed).
  - Tests: `tests/parser/test_costs_batch2.py`.

- **Batch 3: Gift as real IR (L3), the rules session's request.** "Gift a
  card / a Food / a Treasure / a tapped Fish / an Octopus / an extra turn"
  (CR 702.174) is an optional additional cost (keyword "gift", empty cost;
  `promiseGift` picks the opponent) plus the gift: on an instant or sorcery a
  SPELL ability first, `CONDITIONAL[WAS_KICKED "gift"] -> GIVE_GIFT[effect]`;
  on a permanent "when this enters, if its gift cost was paid, GIVE_GIFT[...]".
  The effect's player is THAT_PLAYER (the recipient GIVE_GIFT binds). The
  builder needs to know permanent vs spell: `KeywordInstance.permanent`, set by
  `compile._keyword`. 27 cards; no card is fully read yet, because each card's
  own "if the gift was promised" text is the lead's (clauses.py): **lead**,
  read it as `Condition(WAS_KICKED, keyword="gift")`. Census: 0 gained,
  0 lost; Octomancer's reading changed (the dummy became the gift).
  Explain phrases GIVE_GIFT.

- **Batch 4: activation timing (L3).** "Activate only during your turn,
  before attackers are declared" (26 cards: Alaborn Veteran...), "before
  attackers are declared", "during combat", "during the declare blockers /
  end of combat / declare attackers / end step", "during any upkeep step",
  "as an instant" (the default) and "only once" (`Ability.only_once`, which
  the engine already keeps). "Before attackers are declared" is NOT(the
  ATTACKERS_DECLARED event this turn): the engine sends it even when nobody
  attacks, so it's exact; step numbers alone can't tell the two main phases
  apart (both Step.MAIN). Census: +31 cards, 0 lost, 0 changed. Tests:
  `tests/parser/test_activation_timing.py`. What's left of the cluster (118)
  is mostly "only if <condition>" the condition grammar can't read
  (clauses.py's `parse_condition_text`: card types in graveyard, a creature
  died this turn, poison counters...), so the lead's.

- **Batch 5: keyword lines.**
  - Ability words with a number or a lower-case ability are stripped
    (`normalize._ABILITY_WORD`): "Descend 4 - ...", "Domain - its power ...",
    Converge, Threshold, Radiance, Vivid, "Strange new worlds". Only words on
    the ability-word list.
  - "Solved - [ability]" and "∞ - [ability]" read the ability after the dash
    as a line of its own and gate it (`solved_ability`, the ∞ builder).
    "To solve - [condition]" is `to_solve` (CR 719.3a) with `players=YOU`
    added (the builder named no player, so it would check at every end step).
  - "Partner - Friends forever / Character select / Father & son" and
    "Companion - [deck rule]" read as the bare keyword; "Partner with [name]"
    is a new dummy `keyword-partner-with` (the enters tutor; `keywords[0]` =
    the name; the deck model still sees keyword "Partner with").
  - Dummy keywords with a quality the argument reader refused now build
    their dummy with the words in `keywords[0]` and any trailing mana as
    `pay_cost`: "Splice onto Arcane {1}{R}", "Devour land 3". Every keyword
    dummy now carries leftover words ("Champion a Goblin" -> "a Goblin").
  - Census: +51 cards (+103 abilities), 0 lost; 12 changed (dummies gaining
    their quality words). Tests: `tests/parser/test_keyword_lines.py`.

- **Batch 6: trigger conditions (L3).** "Whenever a player / an opponent /
  you play(s) a land" and "When you play another land" (LAND_PLAYED, the land
  as subject: Burgeoning, City of Traitors, Horn of Greed); "commit(s) a
  crime" (CRIME_COMMITTED: Magda, Patrolling Peacemaker); "Whenever you
  attack with two or more creatures" (ATTACKERS_DECLARED + an intervening-if
  counting your attacking creatures, which differs from the printed trigger
  only if attackers leave combat before it resolves: Firemane Commando,
  Twenty-Toed Toad); "deals combat damage to an opponent / to you"
  (Coastal Piracy, Questing Beast). Census: +46 cards, 0 lost, 0 changed.
  Tests: `tests/parser/test_trigger_batch6.py`.

- **Batch 7: parsed vs working (ROADMAP "Parsed vs working", the auditor's
  top priority from 1 Dec).**
  - **Outlines kept** (`compile._outline`): an ability whose kind, trigger,
    cost and restrictions read but whose body doesn't keeps its outline, with
    a DUMMY body named `unread-<rule>-<first words unread>` (the census
    cluster, e.g. `unread-plain-as-long-as`), the unread words as `text` and
    its flags as `keywords`. The ParseFailure stays recorded, so "fully read",
    the readings of every read card and the "not read" tests are unchanged;
    such an ability is *parsed* (`compile.parsed`), not read (`understood`).
  - **Inert nodes:** an UNPARSED node inside an otherwise read ability becomes
    an `unread-inert-*` placeholder in place (`_inert_to_placeholders`).
  - **Safeguard 2, costs:** an unreadable cost becomes one `CostKind.UNPARSED`
    component (the engine already refuses to pay it: never activatable) and
    the rest of the ability is still read; an unreadable activation
    restriction is kept as the UNPARSED activation condition (never holds).
  - **Safeguards 1 and 3, flags** (`dummies.py`): `drawback`, `bonus`,
    `replacement`. Named kinds in `FLAGS` (bonus: mana-spent-trigger;
    drawback: mana-colour-limit, keyword-champion, keyword-compleated,
    keyword-spree); `unread-*` placeholders get theirs from their words
    (`placeholder_flags`: enters tapped, doesn't untap, can't attack/block,
    sacrifice it, upkeep payments, echo, cumulative upkeep, life loss or
    damage to you, opponents may...; would...instead / prevent ->
    `replacement`), never `bonus`. `is_working(rule, keywords)`: built
    (ENGINE_IMPLEMENTED) or bonus.
  - **Numbers:** the census prints Parsed and Working (cards and abilities,
    whole pool and top 100/1,000/5,000); `dummy_backlog.md` carries them, an
    **unlock** column (cards for which the kind is the only missing kind, top
    1,000 / 5,000 / all) and is sorted by it, and lists the top 60 `unread-*`
    kinds separately.
  - Census against the pushed head: 0 gained, 0 lost, 0 changed; the ability
    count grows by 46 (a Saga line covering several chapters now gives one
    outline per chapter instead of one unreadable ability).
  - **Safeguard 4:** `approximate-trigger` (registered): when the trigger
    reader stopped before the comma (Harnesser of Storms: "whenever you cast"
    + an unread "a noncreature or Otter spell"), the outline's placeholder is
    `approximate-trigger` whatever the body, so a wider trigger is never kept
    as if read. `approximate-target` is registered; nothing emits it yet.
    Wholly unread triggers stay unread (no outline without a trigger).
  - **Rules session:** the gate reads `rule.startswith("unread-")` placeholders'
    flags from `keywords`, named kinds' from `dummies.FLAGS` (mirror it as you
    did IMPLEMENTED_DUMMIES). Until the gate lands the engine skips and logs
    every placeholder as before; an outline trigger now fires and does nothing
    (logged), an outline activated ability is skipped by the bot (F72), and a
    placeholder cost is never payable.

- **Batch 8: unread triggers keep an outline.** A triggered ability whose
  trigger condition can't be read (1,159 abilities) is now a triggered ability
  whose trigger watches no event (never fires), with an `unread-trigger-<first
  words>` placeholder first in its body and the body itself after it when that
  reads whole (`_unread_trigger_outline`): building the trigger is then all it
  waits on. Not on an instant or sorcery, and not for "your *next* ..." (a
  delayed trigger the spell creates: Pact of Negation stays unread).
  Census: parsed 98.15% of cards (32,421 of 33,032), 0 lost, 0 changed.

- **Batch 9: unreadable modes are placeholder modes.** A modal spell whose
  header reads keeps it and its readable modes; an unreadable mode is an
  `unread-modal-*` placeholder (`_unread_placeholder`). Census: 0 lost, 0
  changed. **Lead, a misreading this made visible** (harmless while the spell
  is inactive): Rakdos Charm's first mode, "Exile all cards from target
  player's graveyard", reads as "exile all cards in graveyards" (the target
  player is dropped).

## Numbers (census, format pool)

| | 29 Nov baseline | after batch 1 | after batch 2 |
|---|---|---|---|
| abilities read | 44,840 / 63,494 | 45,485 (71.64%) | 45,679 / 63,518 (71.92%) |
| cards fully read | 17,635 | 17,998 | 18,105 |
| top 100 | 97 | 97 | 97 |
| top 1,000 | 829 | 840 | 842 |
| top 5,000 | 2,854 | 2,928 | 2,948 |

After batch 4: abilities 45,745 / 63,545 (71.99%); cards 18,136; top 1,000:
843; top 5,000: 2,950.
After batch 5: abilities 45,862 / 63,545 (72.17%); cards 18,196 of 33,032
(55.09%); top 100: 97; top 1,000: 845; top 5,000: 2,956.
After batch 6: abilities 45,924 (72.27%); cards 18,242 (55.23%); top 1,000:
846; top 5,000: 2,968.

**Parsed vs working (after batch 7, 1 Dec):**

| | parsed | working | fully read (old) |
|---|---|---|---|
| cards, whole pool | 32,421 of 33,032 (98.15%) | 18,047 (54.63%) | 18,302 |
| abilities | 62,832 of 63,591 (98.81%) | 45,544 (71.62%) | 45,996 |
| top 100 | 100 | 97 | 97 |
| top 1,000 | 993 | 845 | 846 |
| top 5,000 | 4,893 | 2,941 | 2,972 |

(After batch 8, 1 Dec. Batch 7 alone: parsed 31,362 cards, top 1,000 985,
top 5,000 4,744.)

(Working counts a built or bonus placeholder; fully read counts every named
dummy as read, built or not, so it's a little above working.)

Next (from 1 Dec, the auditor's top priority, ROADMAP "Parsed vs working"):
outlines kept when the body fails, the safety rules, drawback/bonus flags,
and the parsed and working numbers.

(Batch 2 splits station boxes into their own abilities, so the total grew.)

## Next

1. Rest of `[cost]` (216): "Remove a counter from ..." another permanent or
   of any kind (the engine removes only named counters from the source),
   "Blight N", "Collect evidence N", "Forage", "{3}, {T} or {U}, {T}",
   "Unattach". These need engine support: a cost dummy (L2) would need a new
   CostKind; for now they stay unread (safe: never activatable).
2. `[keyword]` cluster (228): cumulative upkeep with non-mana costs, ward
   with non-mana costs, perpetual.
4. "Whenever this creature" trigger shapes (113).
5. L3 upgrades of the keyword dummies where the engine already has the
   effect kind (annihilator, fabricate, living weapon...).

## Questions / requests

- **Lead (clauses.py `_delayed_trigger`), for the rules session's Pact
  request:** "at the beginning of *your* next upkeep" drops "your", so the
  delayed trigger fires on anyone's upkeep (Pact of Negation loses on the
  opponent's upkeep). Proposed patch: `yours = stream.accept("your")` in
  place of `stream.accept("the", "your")` (keep accepting "the"), and
  `players=PlayerFilter(PlayerScope.YOU) if yours else None` on the
  TriggerCondition. It's your file, so I haven't touched it.
- **Lead:** "If the gift was promised" -> `Condition(ConditionKind.WAS_KICKED,
  keyword="gift")` (27 gift cards wait on it; the keyword side is done).

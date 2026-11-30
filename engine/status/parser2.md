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

## Numbers (census, format pool)

| | 29 Nov baseline | after batch 1 | after batch 2 |
|---|---|---|---|
| abilities read | 44,840 / 63,494 | 45,485 (71.64%) | 45,679 / 63,518 (71.92%) |
| cards fully read | 17,635 | 17,998 | 18,105 |
| top 100 | 97 | 97 | 97 |
| top 1,000 | 829 | 840 | 842 |
| top 5,000 | 2,854 | 2,928 | 2,948 |

(Batch 2 splits station boxes into their own abilities, so the total grew.)

## Next

1. Rest of `[cost]` (216): "Remove a counter from ..." another permanent or
   of any kind (the engine removes only named counters from the source),
   "Blight N", "Collect evidence N", "Forage", "{3}, {T} or {U}, {T}",
   "Unattach". These need engine support: a cost dummy (L2) would need a new
   CostKind; for now they stay unread (safe: never activatable).
2. `[keyword]` cluster (228): cumulative upkeep with non-mana costs, ward
   with non-mana costs, perpetual.
3. `[activation-restriction]` (178).
4. "Whenever this creature" trigger shapes (113).
5. L3 upgrades of the keyword dummies where the engine already has the
   effect kind (annihilator, fabricate, living weapon...).

## Questions

- None yet.

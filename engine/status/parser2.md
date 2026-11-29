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

## Numbers (census, format pool)

| | 29 Nov baseline | after batch 1 |
|---|---|---|
| abilities read | 44,840 (70.62%) | 45,485 (71.64%) |
| cards fully read | 17,635 | 17,998 |
| top 100 | 97 | 97 |
| top 1,000 | 829 | 840 |
| top 5,000 | 2,854 | 2,928 |

## Next

1. `[cost]` cluster (331): "Waterbend {N}", "12+ |" (max speed-like
   thresholds), "Mill a card", "Put a -1/-1 counter on", "Remove N counters
   from among", "Pay {E}", "Unattach", "Forage", "Sacrifice X and Y".
2. `[keyword]` cluster (228): cumulative upkeep with non-mana costs, ward
   with non-mana costs, perpetual.
3. `[activation-restriction]` (178).
4. "Whenever this creature" trigger shapes (113).
5. L3 upgrades of the keyword dummies where the engine already has the
   effect kind (annihilator, fabricate, living weapon...).

## Questions

- None yet.

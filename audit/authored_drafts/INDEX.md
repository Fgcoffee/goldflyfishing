# Authored-reading drafts (for the parser to review; not in the live store)

Drafted by the auditor's helpers on 28 Nov, outside the authored store, so nothing here affects the export. Every draft passed `mtgfish.tools.authored.problems()` when run against this folder.

- `README.md`: the paraphrase-route draft (Victimize, #125), and why eight other cards resisted (Force of Negation and Pact of Negation need grammar rules).
- `HANDBUILT.md`: the hand-built drafts with their dummies:
  - Myriad Landscape (#26), Arcane Denial (#47), Urza's Saga (#111);
  - Mana Drain (#115), Windfall (#157), Idol of Oblivion (#185);
  - Sylvan Library (#256) and Animate Dead (#217), both all-dummy for now (safe, but they do nothing yet).
- `unread_top1000.tsv`: every unread card in the top 1,000 by play rank, with what stops it.

Parser: review each draft against its Oracle text, then move the good ones into the authored store with a test. Read the caveats in `HANDBUILT.md` first:
- Myriad Landscape's rider allows mismatched basics until its dummy is implemented;
- Windfall draws nothing until its dummy is implemented;
- Urza's Saga chapter III's "{0} or {1}" is read as mana value 1 or less.

## Parser review (1 Dec)
- **Moved into `mtgfish/ir/authored/`:** Victimize (engine test: both cards return tapped), Mana Drain (delayed mana flagged `bonus`), Idol of Oblivion (restriction flagged `drawback`), Sylvan Library, Animate Dead. Their placeholder kinds are registered in `mtgfish/parser/dummies.py`. An `as` starting `hand-built:` is now documented as a reviewer note (the drift test skips it).
- **Held until the engine's placeholder gate lands** (until then the engine skips a placeholder and runs the rest, which here plays differently from the card): Myriad Landscape (fetches mismatched basics), Arcane Denial (no opponent draws: strictly better), Windfall (a mass discard with no draw).
- **Held for a filter field:** Urza's Saga. Chapter III's "mana cost {0} or {1}" reads as mana value <= 1, which also admits artifact lands (no mana cost) and {X}-cost artifacts. The IR needs a "has a mana cost, without X" field (CR 202.1, 202.3).


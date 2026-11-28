# Hand-built authored drafts

Built by `../hb/build.py`. Each part is either the parser's own reading of a line, a parsed fragment (a wording the parser reads, shown in `as`), or a DUMMY effect (kind 998) with a `rule` and the clause `text`. They are combined by hand.
Validation: `../hb/check.py` runs `mtgfish.tools.authored.problems()` with `store.DIRECTORY` set to this folder. Result: **0 problems, 7 files** (Victimize included). Every ability decodes, and none has an unread node.

## #26 Myriad Landscape (2549bc57-...)
- Oracle: "This land enters tapped. / {T}: Add {C}. / {2}, {T}, Sacrifice this land: Search your library for up to two basic land cards that share a land type, put them onto the battlefield tapped, then shuffle."
- Real: lines 1-2 are the parser's own reading. Line 3 has a real cost ({2}, {T}, sacrifice this) and a real search (kind 23) for up to two basic lands, put onto the battlefield tapped.
- Dummy rider: `search-cards-share-a-land-type` ("that share a land type").
- Validation: OK. Confidence: medium-high. Caveat: the search can find two basics of different types until the dummy is implemented, which is more than the card allows.

## #47 Arcane Denial (ab1cc360-...)
- Oracle: "Counter target spell. Its controller may draw up to two cards at the beginning of the next turn's upkeep. / You draw a card at the beginning of the next turn's upkeep."
- Real: counter target spell (kind 100), plus a delayed trigger (kind 213, "at the next upkeep", copied from line 2's reading). Line 2 is the parser's own reading.
- Dummy: inside the delayed trigger, `delayed-draw-up-to-n-by-countered-spell-controller` ("Its controller may draw up to two cards"). The parser has no "up to N" draw, and "its controller" has no antecedent inside a delayed trigger.
- Validation: OK. Confidence: medium. Check that a delayed trigger whose only child is a dummy is harmless in the engine.

## #111 Urza's Saga (4c6a0c30-...)
- Oracle: "I — This Saga gains "{T}: Add {C}." / II — This Saga gains "{2}, {T}: Create a 0/0 colorless Construct artifact creature token with 'This token gets +1/+1 for each artifact you control.'" / III — Search your library for an artifact card with mana cost {0} or {1}, put it onto the battlefield, then shuffle."
- Real: chapters I and III are the parser's own reading. Chapter II is hand-built: chapter I's grant (kind 143) structure set to chapter 2, granting the activated ability the parser reads, in an artifact's context, for Karn's wording "...token with "This creature gets +1/+1 for each artifact you control."". That gives a token with MODIFY_PT (+X/+X, X = artifacts you control).
- Dummy: none.
- Validation: OK. Confidence: medium-high.
- Flag (left unchanged): the parser reads chapter III's "mana cost {0} or {1}" as mana value <= 1. That also admits cards with no mana cost or an {X} cost.

## #115 Mana Drain (74d3277a-...)
- Oracle: "Counter target spell. At the beginning of your next main phase, add an amount of {C} equal to that spell's mana value."
- Real: counter target spell.
- Dummy: `delayed-mana-equal-to-countered-spell-mana-value` (the whole second sentence). There is no "your next main phase" delayed trigger and no Value for the countered spell's mana value.
- Validation: OK. Confidence: high (the counter is exact; the mana does nothing for now).

## #157 Windfall (08becc07-...)
- Oracle: "Each player discards their hand, then draws cards equal to the greatest number of cards a player discarded this way."
- Real: each player discards their hand (kind 21), as the parser reads that wording.
- Dummy: `draw-equal-to-greatest-discarded-this-way`.
- Validation: OK. Confidence: medium. Until the draw is implemented, the card is a one-sided hand wipe for everyone. Also check the parser's discard amount (Value kind 7 over scope "each player"), which `explain` words oddly.

## #185 Idol of Oblivion (c232d974-...)
- Oracle: "{T}: Draw a card. Activate only if you created a token this turn. / {8}, {T}, Sacrifice this artifact: Create a 10/10 colorless Eldrazi creature token."
- Real: line 2 is the parser's own reading.
- Dummy: line 1 is a whole-ability dummy `activate-only-if-you-created-a-token-this-turn` (static, no cost, as the parser's "whole" dummies are). There is no Condition for "created a token this turn". A real "{T}: Draw a card" without the restriction would draw every turn, which is more than the card.
- Validation: OK. Confidence: high that this is safe. The engine has the TOKEN_CREATED event, so a Condition could be added later.

## Not done
- #217 Animate Dead: out of time. It needs an ETB return-and-attach, a dummy for the enchant-quality swap, and an LTB sacrifice by "that creature's controller". It has several references the parser does not read, so it was not attempted.
- #256 Sylvan Library: out of time, and there is a correctness concern. A real "may draw two cards" with the "pay 4 life or put back" part as a dummy would be strictly stronger than the card (free +2 cards every turn). It needs a real choose-and-pay-or-put-back effect, or a whole-ability dummy.

## Second pass (built by `../hb/build2.py sylvan` / `../hb/build2.py animate`; build2.py reuses build.py's helpers)
Validation after both: `../hb/check.py` gives **0 problems, 9 files**.

## #256 Sylvan Library (92eed395-62ca-4293-882b-8565c40daab5)
- Oracle: "At the beginning of your draw step, you may draw two additional cards. If you do, choose two cards in your hand drawn this turn. For each of those cards, pay 4 life or put the card on top of your library."
- Real: the trigger only. It comes from the parser's reading of "At the beginning of your draw step, draw two cards." (kind 2, event 128, player you).
- Dummy: the whole effect is one DUMMY `sylvan-library-draw-and-return` with the full Oracle text. The draw is NOT real: a real draw two with the pay-or-return part as a dummy would give more than the card.
- Validation: OK. `explain`: "Whenever draw step (player: you), (recognised, not implemented yet: sylvan-library-draw-and-return)."
- Confidence: high that it never gives more than the card. The card does nothing until the dummy is implemented. This is the first authored trigger whose only effect is a dummy. The checker accepts it, but an engine test should confirm that it resolves as a no-op.

## #217 Animate Dead (c0d8fef4-65f4-4769-982d-b397d2b7e977)
- Oracle: "Enchant creature card in a graveyard / When this Aura enters, if it's on the battlefield, it loses "enchant creature card in a graveyard" and gains "enchant creature put onto the battlefield with this Aura." Return enchanted creature card to the battlefield under your control and attach this Aura to it. When this Aura leaves the battlefield, that creature's controller sacrifices it. / Enchanted creature gets -1/-0."
- Real: line 1 (Enchant keyword, quality = creature card in a graveyard) and line 3 (kind 140, -1/-0 to the creature this Aura is attached to) are the parser's own readings.
- Dummy: line 2 is a whole-line static dummy (kind 3, no trigger, no cost, as with Idol of Oblivion). It has three named dummies:
  - `animate-dead-swap-enchant-quality`
  - `return-enchanted-graveyard-card-and-attach-this-aura`
  - `aura-leaves-that-creatures-controller-sacrifices-it`
- Why not partly real:
  - The parser only reads a TARGETED return ("return target creature card from a graveyard", kind 33). That would pick any graveyard creature at resolution, with no attach, so no -1/-0 and no sacrifice link: a free permanent reanimation, which is more than the card.
  - "return enchanted creature card ..." does not parse.
  - "that creature's controller sacrifices it" fails with "'its controller' with no single antecedent".
  - "sacrifice enchanted creature" parses (LTB, kind 31, LKI), but as "you sacrifice", and one oracle line maps to one Ability row, so the line's two triggers cannot be split. Since nothing is ever returned, a real LTB would have nothing to act on.
  - So no correct partial combination exists for line 2.
- Validation: OK. `explain`: "Has Enchant. / Continuously: (dummy x3) / Continuously: all object with object (this permanent itself) attached gets -1/+0."
- Confidence: high that it never does more than the card. In effect the card does nothing: it can be cast onto a graveyard creature card and returns nothing.
- Open questions for the engine:
  - How does it handle an Aura on the battlefield attached to a card in a graveyard (functions_in {2,4})?
  - `explain` prints "-1/+0" for the parser's -1/-0 reading. This is the parser's own line, unchanged, and it looks like a wording quirk (power -1, toughness unchanged).

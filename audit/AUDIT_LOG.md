# Audit log

The auditor's record of rule conformance for the parser and rules sessions.
Standard: the Comprehensive Rules (`MagicCompRules 20260925.pdf`) and
`docs/parser-working-rules.md`. When it is unclear whether something is right,
it is blocked.

Status: **BLOCK** (must not merge), **WARN** (fix soon, does not block),
**OK** (verified), **LOGGED** (known issue the owner reported).

## Branch status

As of round 18 (2026-10-26): PRs #17 (parser) and #18 (rules) are **merged into main** (228bb35, 19:41 UTC, merged by the rules session). The merged tree is byte-identical to the head I verified (scratch merge 9b45447, tree b51470f): suite 3031 passed, 5 xfailed, 0 failed, and all four benches complete. The earlier per-branch verdicts are in the round records below.

Open BLOCKs on main after round 22 (2026-11-09; rules @ bee40c1 and parser @ c2b9eb6 merged). None of them makes play worse than before the merge.
- **parser:**
  - F28 (overload), F37 (Toxic Deluge cost).
  - F49 (spot check: the 7 stronger-than-printed cards and the remaining misreads).
  - F58 (Replication Technique's token copy).
  - F59 (Soul-Guide Lantern's enters trigger can exile from your own graveyard).
- **rules:**
  - F53b (static player hexproof and shroud).
  - F54 (echo and cumulative upkeep free when accepted).
  - F55 (Sly Instigator's goad).
  - F56 (Force of Will's alternative cost).
  - Fixes for F53b, F55 and F57 are on the rules branch, for round 23.

Fixed in rounds 19-21: F40, F41, F42, F43, F44, F45, F46, F48, F50, F51, F52, F53 (granted protection), most F49 keyword builders (outlast, typecycling, landcycling, bolster, incubate, detain, affinity for X), bestow, amplify, demonstrate, and the web Inert-cards list.

Open WARNs: F57 (bestow offered with no creature to enchant); the rendering of "up to N target ... can't" hides N.

## Verified on the sandbox (parser branch @ 043206d)

| Interaction | Expected (CR) | Result |
|---|---|---|
| Ghostly Prison, 2 attackers, 3 lands | one pays {2}, other doesn't attack, stays untapped (508.1h-j) | OK |
| 2x Propaganda | {4} per attacker; 3 lands is not enough | OK |
| Propaganda, the attacking Llanowar Elves can't pay for itself | tapped before cost (508.1f) | OK |
| Archangel of Tithes untapped vs tapped | tax only while untapped | OK |
| Silence | only opponents can't cast (101.2) | OK |
| Ward {4} (Kappa Cannoneer) vs Bolt, no mana | countered (702.21a) | OK |
| Diabolic Edict on opponent | only target player sacrifices | OK |
| Prey Upon 2/2 vs 3/3 | both deal damage, bears die (701.14) | OK |
| Rabid Bite | one-way damage (701.14) | OK |
| Maro | counts only your hand | OK |
| The Eldest Reborn placed | lore 1, chapter I triggers (714.3a) | OK |
| Ugin -X | left unread (honest), "that's one or more colors" | OK (honest gap) |

## Findings

| # | Sev | Owner | Finding | Evidence |
|---|---|---|---|---|
| F4 | **BLOCK** | parser (keyword builder) | Crew N taps N creatures instead of any number with total power N or more (CR 702.122a). `_crew` in `cr702_keyword_impl.py` builds `TAP_OTHER amount=N` but its text says "total power". Wrong reading counted as understood. Pre-existing on main. | Cultivator's Caravan (Crew 3): 3x Llanowar Elves can crew; one Hill Giant can't; Bears + Elves can't |
| F5 | **BLOCK** | parser (builder) + rules (legality) | Jump-start is cast from the graveyard for FREE with no discard (702.133a: pay the mana cost and discard a card as an additional cost). It's built as a graveyard *alternative* cost with no cost. On main it then goes back to the graveyard: a free spell, recast forever. On a0c91e7 it's exiled, but still free. | Radical Idea: offered with no mana and an empty hand; pool unchanged after the cast |
| F6 | **BLOCK** | parser (builder) + rules (legality) | Aftermath is inverted (702.127a): the aftermath half (Dawn) is cast FROM HAND for its mana cost, and can't be cast from the graveyard even with mana. | Dusk // Dawn: face_index 1 offered from hand and resolved; nothing offered from the graveyard with 60 mana |
| F7 | WARN | rules | `_EXILED_WHEN_IT_LEAVES_THE_STACK` keys aftermath on an alternative cost, but 702.127a exiles it whenever it "was cast from a graveyard", whatever cost was paid. Harmonize's entry is dead, because Harmonize is built as a +1/+1-counter ability (class A6). | a0c91e7 game.py |
| F8 | **BLOCK** | parser (builder) / rules (LKI) | Modular moves NO counters. The dies trigger targets an artifact creature and resolves, but the target gets 0 counters: the count is read from the card in the graveyard, not from last-known information (CR 702.43a, 608.2h). Main and branch. This contradicts the parser's 13:15 correction. | Arcbound Worker (1 counter) Shocked, trigger targets Ornithopter, Ornithopter `{}` |
| F9 | **BLOCK** | parser | The branch's own suite is red: `tests/rules/test_citations.py::test_the_baseline_covers_every_cited_rule`, "702.34a" cited (tools/engine_gaps.py) but absent from the baseline. 1 failed, 2457 passed. | `pytest tests/parser tests/rules` @ 043206d |
| F6b | **BLOCK** | rules (legality) → resolved on PR #18 | With Aftermath inert on PR #17, Dawn is still castable FROM HAND: the castability comes from split-card legality, not the keyword. PR #18 fixes it (only face 0 from hand; face 1 from the graveyard for {3}{W}{W}, then exiled). PR #17 must not merge without PR #18's fix. | Dusk // Dawn on 745e50e: CAST_SPELL faces 0 and 1 from hand |
| F10 | **BLOCK** | both | Merge order and integration. (a) PR #17 and PR #18 CONFLICT in 5 files (cr_baseline.json, resolve.py, conditions.py, gameobject.py, query.py). (b) PR #17 makes Crew, Jump-start and Aftermath inert while PR #18 fixes Aftermath's legality and adds the Crew and jump-start primitives, so whoever merges second must decide each table entry and rerun the board checks. (c) Flashback (117 cards) stays a wrong reading counted as read on PR #17 until PR #18's exile lands. (d) Dies triggers ("When this creature dies") don't fire on main or PR #18 (Requisitioner makes no Treasure); PR #17 fixes this. | combo worktree; t_req.py |
| F11 | **BLOCK** (before Crew is wired) | rules + parser | PR #18's total-power TAP_OTHER lets a Vehicle TAP ITSELF to pay its own Crew: after Cultivator's Caravan is crewed (a 5/5 creature), Crew is offered again and taps the Caravan. CR 702.122a and 702.171a say "OTHER untapped creatures". The candidates must exclude the source (or the builder must use an "another creature" filter). Otherwise correct, wired in a scratch merge: Hill Giant alone OK, Bears + Elves OK, two Elves refused, three 0-power refused, a summoning-sick creature may crew (302.6), the chooser taps the fewest. | t_crew2.py on cherry-pick e85e13d + total_power=True |
| F12 | WARN | rules | Buyback works when chosen (Capsize: {1}{U}{U}+{3} paid, returns to hand), but `legal_actions` never offers the buyback variant, so bots never pay it. | t_bb.py |
| F13 | WARN | rules | `find_payment(life_available=player.life - 1)` won't pay Phyrexian life down to 0; CR 119.4 allows paying life equal to your total. Pre-existing. | cr601_casting._pay |
| F14 | WARN | parser | The inert placeholders also drop the correct half: Modular creatures (19 Arcbound) now die on entry as 0/0; Fading creatures enter with no counters and never fade (Blastoderm stays a permanent 5/5 shroud). This is the honest-unread outcome rule 1 accepts, but it distorts the simulation, so prioritise the faithful builders. | t_inert.py |
| F15 | **BLOCK** | rules (engine) + parser (refuse until fixed) | Granted triggered abilities never trigger (the rules session confirms: "granted triggered abilities don't trigger"). 116 cards counted as FULLY READ grant one ('gains "When this creature dies..."', 'Equipped creature has "Whenever..."', Aura Flux, Agent of the Iron Throne...). | Abnormal Endurance on Grizzly Bears: the ability is listed on the Bears, Shock kills them, nothing returns (parser branch @ 745e50e) |
| F16 | WARN→verify | rules | Rules-session gaps that may be wrong readings counted as read: replicate copies can't choose new targets (702.56a lets them); warp's builder allows casting from the command zone (702.185a says "from your hand", so per 903.8 it's not castable from the command zone); blitz's draw is a delayed trigger, not a granted ability (DIVERGENCE: under ability loss, such as Humility, it would still draw). | rules session report 12:36 |
| F17 | WARN | parser | (Reported by the parser session, pre-existing.) Tannuk, Steadfast Second: "Artifact cards and red creature cards in your hand have warp" reads as "all red artifact or creature": the adjective is distributed over the whole list. Any "X cards and <adj> Y cards" may share the bug. | parser report 10-17 |
| F19 | **BLOCK** (before F15 is lifted) | rules | Granted LEAVES-THE-BATTLEFIELD keyword triggers that return the card do nothing, even with 5d767e8. The trigger goes on the stack and resolves (ABILITY_RESOLVED) but the card stays in the graveyard. Printed undying works (Young Wolf returns with +1/+1). Not yet tested: afterlife and modular granted. | Mikaeus, the Unhallowed + Grizzly Bears, Bolted: not back. Rattleblaze Scarecrow (persist while you control a black creature) + Vampire Nighthawk, Bolted: not back. Rules head 5d767e8 and scratch merge. |
| F20 | WARN | rules | 89c8f14: `copy_spell(..., may_choose_new_targets=True)` is the default and no caller passes False, so EVERY copy may retarget. CR 707.10c lets a copy choose new targets only when "some effects ... state that its controller may" do so; 707.10d-e copies have their targets fixed (Precursor Golem, Mirrorwing Dragon, Ivy). No read card plays wrong today (the 40 read copy effects without "new targets" are untargeted or copy-watchers), but the default is backwards. Make it False and pass True from storm, replicate, Twincast-style text. | cr707_faces.copy_spell |
| F21 | **BLOCK** | parser (builders) | Cost keywords whose builders the rules session reports as wrong (strict xfails in tests/rules/test_cost_keywords_board_b.py) are still counted as FULLY READ: ~91 cards (bloodthirst 18, offspring 17, squad 12, conspire 12, assist 11, freerunning 7, spectacle 6, impending 4, prowl 3, gift 1). On the board on rules 1540150, parser bdcf1fd and their merge: Stormblood Berserker gets no counters after the opponent is Shocked (1/1, should be 3/3); Overlord of the Mistmoors cast for impending gets NO time counters and IS a creature; Agate Instigator (offspring) and Powder Ganger (squad) are offered the extra cost, take the mana, and make NO token; Wort's granted conspire is never offered. Put them in MISBUILT_KEYWORDS (and stop offering the costs) until faithful. | t_batch2b.py, t_sq.py |
| F22 | **BLOCK** (before persist/undying grants are lifted) | rules | After c1bb0ff a granted undying/persist RETURNS the card (F19 fixed), but its intervening-if ("if it had no +1/+1 [-1/-1] counters on it", 702.93a/702.79a) is not read from last-known information, so it returns EVERY time: an infinite loop. Printed undying and persist stop correctly. | Merge 31df145 with the parser's refusal switched off: Mikaeus + Grizzly Bears, Bolted twice, comes back both times; Rattleblaze + Nighthawk, back both times. Young Wolf and Kitchen Finks stay dead on the 2nd death. |
| F23 | **BLOCK** (regression from c1bb0ff) | parser (set the keyword) + rules (coordinate) | c1bb0ff makes copies keep their targets unless COPY_SPELL carries MAY_CHOOSE_NEW_TARGETS, but the parser consumes "You may choose new targets for the copy" without setting it. **49 read cards** (Twincast, Reverberate, Dualcaster Mage, Double Vision, Echo Mage, Fury Storm, Aziza...) now play wrong: their copies can never be retargeted. A swallowed phrase, rule 3. | Opponent Bolts my Bears and I Twincast it with an agent that wants the copy on Hill Giant. Parser head 44ebe85 (old default): agent asked, Giant dies. Rules head 9966349: agent never asked, the copy hits the Bears. |
| F24 | WARN | rules | `legal_actions` offers replicate (and presumably multikicker, squad) with at most ONE payment: Pyromatics shows () and (0,), never (0,0). Paying twice works when chosen (6 mana, 2 copies). Bots never pay "any number of times" more than once. Strategy gap, not a wrong reading. | t_batchA.py / t_batchA2.py |
| F25 | **BLOCK** (new in 24774b2) | parser | Ertai's Trickery, "Counter target spell if it was kicked.", is newly counted as FULLY READ, but its condition is WAS_KICKED on the Trickery itself, not on the target spell (CR 702.33d: "kicked" is a property of the spell that was kicked). On the board: the opponent casts a KICKED Goblin Bushwhacker (its kicked trigger fires) and I cast Ertai's Trickery on it; the Trickery resolves and does NOT counter it. "It" must bind to its antecedent (the target), or the card must stay unread. Also the logged general risk: unkeyed "kicked" is true after any optional additional cost. | t_ertai.py |
| F26 | **BLOCK** | parser (refuse) + rules (grant visible while casting) | Granted conspire is never offered. Wort, the Raidmother and Raiding Schemes ("each red or green instant or sorcery spell you cast has conspire") became FULLY READ with batch B, but the grant is a continuous effect on spells "in stack", while the optional-cost menu is built from the card in hand. CR 601.2a-b moves the spell to the stack before its costs are chosen, so the grant must be seen there. | Wort + 2 untapped Goblin Pikers: Lightning Bolt offered only (). Control: Burn Trail (printed conspire) offered () and (0,). On 64bbd26. |
| F1 | WARN | sandbox → fixed on PR #18 | `Sandbox.put` places planeswalkers with no loyalty counters (CR 306.5b); casting gives 7. Tests built with `put` see a 0-loyalty walker. | Ugin via put: counters `{}` |
| F2 | WARN | rules | Enlist (an optional cost to attack, 702.154a) is paid after the attack tax rather than being part of one locked-in total cost (508.1g-h). | `cr506_combat.declare_attackers` |
| F3 | WARN | parser | "cards in that player's hand" (Sudden Impact) counts every hand, the same defect as "their hand". The fix must cover "that player's" and "its owner's" too. Pre-existing on main. | Sudden Impact: "the number of all object in hand" |

## Known issues logged (reported by the parser session, 2026-10-13)

Class A (read as understood but wrong, the worst class). All of these violate
working rule 1 and must be placeholders (unread) until they are built
faithfully:

Parser correction (13:15), board-checked: **Vanishing OK** (Keldon Marauders sacrificed as its last counter comes off, 702.63a). **Unleash OK** (a Cackler with a counter can't block; Hill Giant control blocks). **Fading off by one, confirmed**: Blastoderm sacrificed on the upkeep that removes its last counter (turn 6), should be the following one (turn 8, 702.32a). **Modular NOT correct**: see F8.

1. Annihilator sacrifices every permanent (parser). **Reproduced**: Ulamog's Crusher, 6 Forests all gone (main too).
2. Flashback card goes back to the graveyard, not exile, 702.34a (rules). **Reproduced**: Think Twice back in graveyard (main too).
3. Exploit sacrifices all your creatures (parser).
4. Champion exiles all your creatures (parser).
5. Living weapon and For Mirrodin! make 0 tokens (parser).
6. Built as +1/+1 counters: Saddle, Craft, Harmonize, Job select, Specialize, Boast.
7. Flat counter counts: Amplify, Devour, Backup, Fabricate, Graft, Modular, Sunburst.
8. Missing halves: Fading, Vanishing, Haunt, Recover, Hideaway, Compleated.
9. Wrong copies: Storm, Gravestorm (once), Demonstrate (wrong player), Ripple (whole library).
10. Dropped conditions: Dethrone, Evolve, Training, Unleash.
11. Soulbond pairs with every creature.

Class B (paid but never read afterwards, suspected): Buyback, Dash, Blitz,
Bestow, Warp, Entwine, Splice, Aftermath, Encore, Miracle, Retrace, Embalm,
Eternalize, Emerge, Escalate, Replicate, Squad, Offspring, Spectacle, Prowl,
Jump-start, Gift, Bargain, Spree, Multikicker, Cleave, Assist, Conspire,
Freerunning, Impending, More Than Meets the Eye.

Class C:
- keywords.py Status field stale (DECLARED for working Scry/Equip/Ward).
- "cards in their hand"/"its" counts every hand (see F3: also "that player's").
- Bot always pays attack taxes (strategy, not rules).
- Unread so far: War Tax-style one-turn taxes, Station N+, "up to two target artifacts".

## Census diff: parser branch @ 043206d vs main @ ab752fa

- Fully read: 17578 of 32402 (54.25%). Gained 983, lost 379.
- **LOST 379**: every cluster sampled was a wrong reading on main that is now refused, as rule 1 requires. Main read "gains protection from the color of your choice" as bare Protection, "discard X" as discard 1, "incubate X" as 0 tokens, Double team as a +1/+1 counter, "one that hasn't been chosen" as a plain choose one, "two or more creatures attack" as exactly 2, and "its controller"/"that player" with no antecedent. Accepted as corrections. The PR must still list them.
- **CHANGED**: every ability hash changed (the IR dataclass changed shape), so I diffed the rendered IR text instead: 8953 abilities. The top clusters are fuller renderings (zones, "(once)", "you own", payment counts) or explained corrections ("another X" trigger is one, not all; scry → look at the top; "you" → "the player targeted earlier"). One cluster exposed F4 (Crew): the explainer now honestly renders the engine's N-creatures reading.

## Rules session: fixes verified (main-n8yjai @ a0c91e7)

- Flashback (702.34a), Think Twice: from the graveyard it is exiled on resolution; countered by Counterspell, it is still exiled; cast from hand, it goes to the graveyard (control). Force of Will's pitch cost from hand still goes to the graveyard (other alternative costs are unaffected). **OK.**
- Library redirect (`or` on Zone.LIBRARY = 0): the code is correct. No parsed card in the pool has a "would be put into a graveyard ... library instead" replacement (Legacy Weapon's is honestly unread), so only the unit test covers it. **OK.**

## Known issues reported by the rules session (2026-10-13)

A. No engine state: Saddle, Soulbond, Haunt, Sunburst, Amplify, Compleated, Craft, Specialize, Harmonize's power reduction, Demonstrate, Dethrone, Myriad, Double team, Teamwork, piles (~45 cards); reveal/exile can't name a player; attack costs are mana only.
B. ~30 cost keywords paid but maybe never read (same list as the parser's B). Note F5/F6: jump-start and aftermath are worse than "never read".
C. CR 208.2b P/T choices are continuous effects, not copiable values.
D. Bots see hidden information (708.5, hands, libraries).
E. Attractions never visited (no attraction_lights data); prize and Visit modes not done.
F. Companion conditions not checked.
G. 201.3 interchangeable names: no data.
H. Dungeons: Baldur's Gate Wilderness never offered; Hama Pashar not done.
I. Linked abilities (607): no link ids from the parser; 607.1d not modelled.
J. "Same name as" filters missing (Guardian Project, Maelstrom Pulse).
K. The bots' mana-plan lookahead hasn't been audited.
L. keywords.py Status field stale.

## Round 3 (2026-10-14)

Parser PR #17 @ 745e50e: 65b723b + 745e50e census vs 043206d gives 0 gained, 426 lost, 0 changed; every lost card's text contains a MISBUILT_KEYWORDS keyword. On the board: Annihilator inert (6 lands stay), Crew not offered (the Caravan's mana ability still is), Radical Idea not castable from the graveyard, Batterskull makes no Germ. Dawn is still castable from hand (F6b).

Rules PR #18 @ 599bdb1: aftermath OK (from the graveyard only, exiled); dash OK (haste, returns at end step); blitz OK (haste, sacrificed, draws); buyback OK when chosen (F12); sandbox loyalty OK. Jump-start is still free on PR #18 alone, because its builder doesn't use `pays_mana_cost` yet (parser wiring). Soulbond is a primitive only (the builder still reads "attach to all"; the paired static is unread). 461017e (sunburst colours, compleated, dethrone): code-reviewed OK, F13.

Rules session PR #18 overview (12:36): builder-side items it lists as parser-owned are Crew/Saddle total_power, Sunburst, Compleated, Dethrone, Soulbond, Jump-start/Retrace pays_mana_cost, the Aftermath marker, the Emerge sacrifice, and Miracle/Splice/Bestow/Embalm/Eternalize/Encore misbuilt (strict xfails). Gaps logged: bestow as an Aura spell; token copies of a card (TokenSpec.copy_of never read); splice naming; replicate new targets; warped designation; warp from the command zone; enlist not wired (so F2 is moot for now); queue: haunt, amplify, craft, specialize, demonstrate, myriad, double team, teamwork, piles, REVEAL/EXILE player, Status field.

## Round 4 (2026-10-17)

**F10 resolved.** The rules session merged PR #17 into main-n8yjai (d5a4a3b); the parser fast-forwarded to it. **F6b resolved** on the combined head (Dawn is only castable from the graveyard).

Parser PR #17 @ 127dad9 (combined head + 486f3b7 F15 refusals + 127dad9 replicate/warp):
- Every earlier board check rerun: taxes, Silence, ward, edict, fights, Maro, flashback exile (countered too), aftermath (from the graveyard only, exiled), dash, blitz (now with the Treasure: dies triggers fire), buyback when chosen, the inert keywords (Annihilator, Crew, jump-start, Living weapon, Modular, Fading). All as expected.
- Census vs 745e50e: 0 gained, 240 lost, 0 rendered-IR changes. Lost reasons are exactly "grants a triggered ability the engine never collects" (231 abilities) and "replicate copies of a targeted spell cannot choose new targets" (11). Warp's from_zone change doesn't render; the parser unit test covers it, and the sandbox can't designate a commander to show it on the board.
- On this head alone, ability loss isn't respected for leaves-the-battlefield triggers: a Requisitioner hit by Turn to Frog (no abilities) still makes its Treasure on death. Fixed by rules 5d767e8 (below).

Rules main-n8yjai @ 5d767e8 (be1ec5e + 5d767e8, NOT yet in the parser head):
- be1ec5e: **F11 fixed** (with Crew wired to total_power in a scratch copy: a crewed Caravan is no longer offered Crew to tap itself; Hill Giant alone, the fewest tapped, summoning-sick all still OK). **F13 fixed** (Gitaxian Probe castable at 2 life with no mana). **F12 fixed** (Capsize buyback and Burst Lightning kicker each offered both ways).
- 5d767e8: **granted triggers fire**. Abnormal Endurance: the Bears die and return tapped. Sublime Archangel + 2 Bears, one attacking alone: 5/5 (three exalted). **Ability loss respected**: Turn to Frog'd Requisitioner makes no Treasure (603.10a). Humility is honestly unread, so it can't be used for this check.
- The rules head and parser head merge **cleanly** (scratch merge fe1419f).

**New divergence (F18, process):** parser 486f3b7 refuses granted triggers (229 cards) because the engine never collected them, and rules 5d767e8 now collects them. Neither head has the other. Required: merge main-n8yjai into the parser branch, then lift the F15 refusal in its own commit with a census diff. I'll verify granted quoted triggers and the granted keywords (exalted, ward, cascade, flanking, persist, prowess, melee, undying, battle cry, afflict, afterlife) on the board before it counts as read again.

Pre-check for lifting F15 (scratch merge fe1419f with the refusal switched off): granted quoted dies trigger OK (Abnormal Endurance); granted exalted OK (Sublime Archangel 5/5); granted ward OK (Storvald: Bolt countered); granted prowess OK (Bria: Bears 3/3 after Opt); ability loss removes a granted trigger OK (Abnormal Endurance then Turn to Frog: no return). **Granted persist and undying FAIL (F19).** Maelstrom Nexus (cascade) and Cauldron of Souls (persist) are honestly unread, so not testable.

## Round 5 (2026-10-17, later)

Rules main-n8yjai @ 91196be: 89c8f14 (copies choose new targets via choose_new_targets; F20 WARN on the default) and 91196be (blitz draw as a granted ability; their Humility test is scripted because real Humility is unread). **F19 still reproduces on 91196be** (Mikaeus-granted undying: not back). F5 note: 5bf6bdb's title overstates it, since it adds only the primitive (the rules session acknowledges this; the pushed message stays as it is).

Parser @ c6f58cc (Faithful Modular and Fading, on top of 127dad9; does NOT contain main-n8yjai 91196be): **Modular OK** (Arcbound Worker with 1 counter: Ornithopter gets 1; with 3 counters: gets 3). **Fading OK** (Blastoderm: counters off on turns 2, 4 and 6, sacrificed on turn 8, per 702.32a). Vanishing unchanged (OK). Parser head 127dad9 suite: 2556 passed, 7 xfailed (my run; the worktree moved to c6f58cc near its end, and the parser's own run on 127dad9 was 2552 passed).

Rules session's open list (logged): enlist (F2) and non-mana attack costs; haunt, amplify, craft, specialize, demonstrate, piles, REVEAL/EXILE player; bestow as an Aura; token copies of cards; back-face mana value (712.8c/e: back faces get 0); the second cost-keyword batch (squad, offspring, multikicker, gift, bargain, spree, conspire, impending, prowl, freerunning, MTMtE) is being redone.

## Round 6 (2026-10-17, evening)

Heads diverged again: rules main-n8yjai @ 1540150 contains parser 127dad9 but not c6f58cc or bdcf1fd; parser @ bdcf1fd contains neither be1ec5e nor anything after 599bdb1 on the rules side. Scratch merge 0f622d7 (bdcf1fd + 1540150) is CLEAN. The earlier scratch merge suite (127dad9 + 5d767e8) had 1 failure, test_cr603_granted_triggers::test_a_granted_dies_trigger_returns_the_creature, which was expected (the parser's refusal makes Abnormal Endurance unread); the rules session has since made it a strict xfail.

Parser bdcf1fd (faithful Crew and Saddle): **Crew OK** on bdcf1fd alone and on the merge (Hill Giant alone, Bears + Elves, two Elves refused, three 0-power refused, a summoning-sick creature may crew, the fewest tapped, never itself). Explainer cosmetic: the type change renders as "is also 4". **Saddle OK** (Quilled Charger, Saddle 2: one Elf refused; Hill Giant pays at sorcery speed only, saddled_turn set, never itself). The Charger's "attacks while saddled" trigger is honestly unread.

Rules 1540150: **F19 still reproduces** (Mikaeus-granted undying: not back). Granted exalted: now refused by the merged parser 486f3b7 (Sublime Archangel's grant line is unread), so a lone attacker is 3/3, which is consistent. Batch-2 cost keywords: see F21. Gaps logged: assist (another player paying), cleave (bracket removal), back-face mana value (Goldbug cast converted has MV 0, should be 3; 712.8c/e).

Scratch merge 0f622d7 (parser bdcf1fd + rules 1540150), full suite `pytest tests`: **2893 passed, 21 xfailed, 0 failed.** The two heads are compatible; what remains is F18 (one head), F19 and F21.

## Round 7 (2026-10-17 to 18)

Heads: parser @ 44ebe85 (F18 merges up to rules 1540150, F15 lifted except persist, undying, afterlife and modular (11b577b), F21 inert (44ebe85), Specialize citation corrected) and rules @ 9966349 (c1bb0ff F19/F20 + merge of parser 9ce5b8c, which already carried 11b577b). **Still not one head:** the rules head lacks 44ebe85 (F21), and the parser head lacks c1bb0ff. Scratch merge 31df145 (44ebe85 + 9966349) is CLEAN.

Parser 44ebe85, census vs 127dad9: gained 360 (220 lifted grants; 138 previously-inert Crew 107, Modular 19, Fading 12; plus Astor and Kotori, which grant Crew N), lost 91 (all F21 keywords), 0 rendered-IR changes. ACCEPTED. On the merge: offspring and squad costs no longer offered; Stormblood, Overlord and Wort not fully read; Abnormal Endurance returns; Sublime Archangel lone attacker 5/5; Storvald ward and Bria prowess work; Turn to Frog removes the grant; Mikaeus and Rattleblaze grants still refused (correct, see F22).

Rules c1bb0ff: **F19 return fixed** (granted undying back with +1/+1, persist with -1/-1, Rattleblaze without a black creature stays dead), but **F22**: the counter condition isn't checked. **F20 fixed** in the engine (default False; replicate and conspire pass it) but causes **F23**. On the rules head alone, F21's wrong readings are still live (no 44ebe85).

The test run on 44ebe85 was killed by a worker restart; the full suite on merge 31df145 is rerunning.

Scratch merge 31df145 (parser 44ebe85 + rules 9966349), full suite `pytest tests`: **2916 passed, 16 xfailed, 0 failed.** Green, but no test covers F22 (granted undying/persist second death) or F23 (Twincast-style copies retargeting): both reproduce on the board. Each fix needs a board test.

## Round 8 (2026-10-18): first real single head

**F18 RESOLVED.** Parser claude/lucid-einstein-dml803 @ 810e89c contains rules main-n8yjai @ 9966349 (c1bb0ff included); the rules head has not moved since. **F23 RESOLVED:** Twincast's copy is offered new targets (agent asked, Hill Giant dies); the 3 riders after another instruction (Narset's Reversal, Lumaret's Favor, Mica) are refused; replicate copies carry the permission.

Board checks on 810e89c (all earlier scripts rerun, all as expected): attack taxes, Silence, ward, edict, fights, Maro, flashback (countered too), aftermath, dash, blitz + Treasure, buyback both ways, Turn to Frog LKI, Modular x3, Crew (all cases, never itself), Saddle, granted Abnormal Endurance/exalted/ward/prowess, ability loss removes a grant, granted persist and undying still refused (F22 open), offspring and squad not offered.
New batch A: **bloodthirst OK** (Stormblood 1/1, or 3/3 after an opponent is Shocked); **jump-start OK** (Radical Idea pays {1}{U} plus discards the Island, exiled; not offered without mana or without a card in hand); **spectacle OK** (Skewer offered after an opponent lost life, not after I did); **prowl OK** (Thieves' Fortune prowl offered after Oona's Prowler (Rogue) dealt combat damage, not after Grizzly Bears); **replicate OK** (x2: 6 mana, 2 copies, each retargeted, see F24). Assist/freerunning not board-tested (the sandbox can't announce X for Gang Up; freerunning needs a commander).

Census 810e89c vs 44ebe85: **+64** (bloodthirst 18, assist 11, replicate 11, jump-start 8, freerunning 7, spectacle 6, prowl 3), **-3** (the three refused riders), **50 abilities changed**, each now carrying "(you may choose new targets for the copy)". ACCEPTED.

Open: F22 (rules: granted undying/persist intervening-if), F20 explainer cosmetic, F24, F3/F17 (parser queue), plus the logged gaps.

810e89c full suite `pytest tests`: **2924 passed, 11 xfailed, 0 failed.**

**Verdict on 810e89c (PR #17, which contains PR #18's head 9966349): no BLOCK found in the work it adds.** Remaining before it can be called rules-faithful: F22 (rules; granted persist/undying are refused meanwhile, so no read card plays wrong). Everything else open is WARN or queued (F3, F17, F20 explainer, F24, logged gaps), or is honestly unread.

## Round 9 (2026-10-18): batch B @ 24774b2

Contains rules 9966349. Census vs 810e89c: +96, -0, 0 rendered-IR changes (the 28 "changed" are condition text fields only, as stated). Of the 48 gained "kicked" cards, 47 have kicker or multikicker; the 48th is Ertai's Trickery (F25).

Board on real cards:
- **Offspring OK:** Agate Instigator paid makes a 1/1 token copy, and the original's "another creature enters" pings once (opponent 39); unpaid makes none.
- **Squad OK:** Powder Ganger with squad x2 makes 3 bodies, and the copies don't squad again.
- **Kicker OK:** Goblin Bushwhacker kicked gives +1/+0; unkicked does nothing.
- **Bargain OK** (Troublemaker Ouphe): not offered with nothing to sacrifice or with only a nontoken creature; offered with an offspring token or Sol Ring, which is sacrificed, and the opponent's Mind Stone is exiled. Torch the Tower is still partly unread (honest).
- **Conspire OK:** Burn Trail offered with Raging Goblin + Goblin Piker (also when summoning-sick), not with Grizzly Bears + Piker.
- **F25 BLOCK:** Ertai's Trickery.

## Round 10 (2026-10-18): rules 06453f8

Heads diverged AGAIN: rules 06453f8 contains parser f79b00b (batch A) but not c1e4849, 810e89c or 24774b2; parser 24774b2 lacks rules 3322de3, 8306425 and 06453f8. Scratch merge f0bc5e6 (24774b2 + 06453f8) is CLEAN.
- **F22 FIXED** (on the merge, with the parser's persist/undying grant refusal switched off): Mikaeus-granted undying and Rattleblaze persist return once and stay dead on the 2nd death, exactly like printed Young Wolf and Kitchen Finks. The parser may now lift that refusal, with a census diff.
- **F23, two fixes, compatible.** On rules 06453f8 alone, Twincast's rider is an OPTIONAL CHANGE_TARGETS: the copy is retargeted when the agent accepts the "may". On the merge, the parser's MAY_CHOOSE_NEW_TARGETS path asks the agent exactly ONCE (no double prompt), and the copy is retargeted.
- **Unearth regression check OK** (merge): Dregscape Zombie unearthed has haste and is exiled when Bolted; Relic of Progenitus exiling all graveyards in response means it isn't returned.
- **F25 (Ertai's Trickery) still open** on the parser side.

24774b2 (batch B) full suite `pytest tests`: **2927 passed, 9 xfailed, 0 failed.** No test covers F25 (Ertai's Trickery).
Scratch merge f0bc5e6 (parser 24774b2 + rules 06453f8) full suite: **2931 passed, 9 xfailed, 0 failed.** Safe to merge into one head. Open BLOCK: F25 only (plus lifting the F22 refusal, now allowed).

## Round 11 (2026-10-18): rules 64bbd26, the single head

64bbd26 contains parser 24774b2 (and 810e89c); the parser head has not moved. **F24 FIXED:** Pyromatics with 1 red: (); with 3 red: (), (0,), (0,0) (exactly affordable); Powder Ganger squad up to 7 payments within 18 mana; Capsize buyback still once. Every earlier board script rerun on 64bbd26: all as before (taxes, flashback, aftermath, jump-start, dash, blitz, buyback, dies triggers, LKI, Modular, Crew, Saddle, granted triggers, bloodthirst, spectacle, prowl, replicate retarget, offspring, squad, kicker, bargain, unearth, Twincast with both paths). **F25 still reproduces** (Ertai's Trickery). **New F26** (granted conspire).

64bbd26 full suite: **2933 passed, 9 xfailed, 0 failed.**

## Round 12 (2026-10-26): single head 18e91f0

Parser 18e91f0 contains rules 64bbd26; neither branch moved Oct 18-26. Census vs 24774b2: **+9** (Afterlife Insurance, Antler Skulkin, Dusk Legion Sergeant, Eirdu, Indebted Spirit, Mikaeus, Rattleblaze Scarecrow, Undying Evil, Wingrattle Scarecrow; the F22 grant refusal lifted), **-1** (Ertai's Trickery, F25 refused), 0 rendered-IR changes. ACCEPTED.
- **F25 RESOLVED** (Trickery unread; Bushwhacker still read and correct).
- **F22 lift verified on real cards:** Mikaeus-granted undying returns once, then stays dead; Rattleblaze persist returns once with a black creature, never without one, and stays dead the 2nd time; Afterlife Insurance + a Bolted Bear leaves a Spirit.
- Narset's Reversal, Lumaret's Favor and Mica stay refused (the parser board-checked that the engine's CHANGE_TARGETS path doesn't redirect there; strict xfail recorded). Logged for the rules session.
- All regression scripts rerun on 18e91f0: unchanged and correct.
- **F26 STILL OPEN:** Wort + 2 Goblin Pikers, Bolt offered only (); Burn Trail offered () and (0,).

**F26 widened (2026-10-26):** it isn't only conspire. On 18e91f0 EVERY keyword granted to "spells you cast" is ignored, while the printed keyword works:
- Chief Engineer (artifact spells have convoke): Mind Stone not castable by tapping 2 creatures. Control Siege Wurm (printed convoke): castable.
- Inspiring Statuary (nonartifact spells have improvise): Grizzly Bears not castable with Forest + 2 artifacts. Control Reverse Engineer (printed improvise): castable.
- The First Sliver (Sliver spells have cascade): Sliver Hivelord cast, no cascade. Control Bloodbraid Elf: cascades.
- Wort (conspire): see above.
9 FULLY READ cards: convoke (Chief Engineer, Eirdu), cascade (Flamekin Herald, The First Sliver), improvise (Inspiring Statuary, Ironheart), conspire (Wort, Raiding Schemes), delve (Teval).

18e91f0 full suite `pytest tests`: **2938 passed, 10 xfailed, 0 failed** (matches the parser's report). No test covers F26.

## Round 13 (2026-10-26): rules d4f6a3e, parser ccd2b9a

Heads diverged again: rules d4f6a3e contains parser 18e91f0, but not parser ccd2b9a, and vice versa. Scratch merge 9c309aa is CLEAN.
- **Back-face MV FIXED** (95b6ba6): a transformed Delver // Insectile Aberration has MV 1 on the merge; 0 without the fix (712.8e).
- **F26 NOT fixed on real cards.** On d4f6a3e alone (Wort fully read there), Wort + 2 Goblin Pikers still offers Bolt only (). Cause: the engine part works (as_it_would_be_cast gives the Bolt Wort's granted ability), but the PARSED granted ability is a bare `STATIC keyword="conspire"` with no AdditionalCost and functions_in={BATTLEFIELD}. It's a marker, not the keyword built by its builder. The rules session's scripted test passes a real conspire ability, so it doesn't exercise this.
- **Parser ccd2b9a refuses only the cost-type grants** (conspire: Wort, Raiding Schemes; prowl: Hunting Velociraptor; casualty: Silverquill), -4. On the merge those are unread (OK). **Still FULLY READ and wrong** on the merge:
  - Chief Engineer (convoke): Mind Stone not payable by tapping creatures. Control: Siege Wurm works.
  - Inspiring Statuary (improvise): Bears not payable with an artifact. Control: Reverse Engineer works.
  - The First Sliver (cascade): no cascade. Control: Bloodbraid Elf works.
  - Teval (delve): Hill Giant not payable with Mountain + 3 graveyard cards. Control: Treasure Cruise works.
  - Also Eirdu, Flamekin Herald and Ironheart (same grants).
  **F26 stays BLOCK for these 7.**

## Round 14 (2026-10-26): independent peer audit, re-verified

A separate audit session (session_016Cy2ntzq8cWGNRNT9B8Ngr, "Codebase audit and verification") reported 12 violations not in this log. I re-ran each on the board myself, on scratch merge 9c309aa (parser ccd2b9a + rules d4f6a3e) unless noted. **All 12 reproduce.** All are pre-existing unless noted. Owner = who must act first.

| # | Sev | Owner | Finding (CR) | My board evidence |
|---|---|---|---|---|
| F27 | **BLOCK** | parser (quality dropped) + rules (`_protected_from` treats quality=None as "everything") | Printed "Protection from <colour>" is protection from EVERYTHING (702.16a-b). Every pro-colour creature plays wrong while counted as read. | Lightning Bolt can't target opp's White Knight (pro-black); my Giant Growth can't target my Soltari Priest (pro-red); green Grizzly Bears can't block White Knight (control: Bears block Hill Giant). Sword of Fire and Ice not checked (equip didn't attach in my harness). |
| F28 | **BLOCK** | parser (builder) + rules | Overload never applies (702.96a: "target" becomes "each"). | Cyclonic Rift cast for its overload cost (alt cost 0) bounced only the targeted Bears; Hill Giant and Sol Ring stayed. |
| F29 | **BLOCK** | rules | "You may pay {N}. If you do, ..." does the effect for FREE when the cost can't be paid (608.2d/601.2h: an unpayable cost can't be chosen). New impact since dies triggers fire (F10d): Nim Deathmantle + a sacrifice outlet loops (peer: bench/decks/combo.txt, seed 0, 30/200 runaway games; I didn't rerun the bench). | Mentor of the Meek, 0 mana: draws on a Bears entering. Nim Deathmantle, 0 mana: a Shocked Bears returns. |
| F30 | **BLOCK** | rules | Simultaneous deaths under-trigger look-back abilities (603.10a): Blood Artist dying with others triggers once. | Damnation with Blood Artist + 4 Bears: 1 trigger, opp 39 (expect 5 triggers, 35). Pyroclasm killing Blood Artist + 4 Bears: also 1. |
| F31 | **BLOCK** | parser (filter "spell" lost) | Counterspell ("counter target spell") can target a triggered ability (abilities aren't spells, 112.1/113). | With Blood Artist's dies trigger on the stack, Counterspell is offered with candidate #8 (the ability). |
| F32 | **BLOCK** | parser (bind "they can't be regenerated" to the destroy) + rules | "Can't be regenerated" doesn't stop an existing shield (701.19c; 608.2c). | Drudge Skeletons with 1 regeneration shield: Wrath of God logs REGENERATED, and it survives. Control without a shield: destroyed. |
| F33 | **BLOCK** | parser | Leading "Until end of turn, ..." durations are lost on the inner effects: Turn to Frog is PERMANENT. (Main was worse: two targets, every creature 1/1 forever.) **Methodology:** my census acceptances compared rendered IR, which doesn't render durations or zones, so they're blind to this class. Future diffs will also compare a structural fingerprint (effect kind, duration, zones, keywords). | Opp Hill Giant frogged: 1/1 this turn AND after next_turn (expect 3/3). |
| F34 | **BLOCK** | parser (MISBUILT) | Rule-1 violation, same class as F21: the rules session's strict xfails mark emerge, miracle, retrace, splice, bestow, embalm and eternalize builders as wrong, yet the cards count as read. | FULLY READ: Sacred Cat, Champion of Wits, Boon Satyr, Glacial Ray, Desperate Ritual. Sacred Cat's embalm is a CAST from the graveyard: the card itself goes to the battlefield, no token, not exiled (702.128a), so it recurs forever. Terminus (not fully read) offers its miracle alt cost from hand at any time (702.94a). |
| F35 | **BLOCK** | rules | Doubling Season doesn't double a planeswalker's entering loyalty (306.5b is a replacement effect, 614.1c; the card's ruling says twice the loyalty). | Doubling Season + Liliana Vess cast: loyalty 5 (expect 10). |
| F36 | **BLOCK** (crash) | parser (raw int count) + rules (executor) | Rest in Peace's ETB crashes the engine when graveyards hold cards: AttributeError "'int' object has no attribute 'kind'" from resolve_top. | Crash on the merge, on parser 18e91f0 and on main, with Bears in opp's graveyard + Shock in mine. Empty graveyards: no crash. |
| F37 | **BLOCK** | parser | Toxic Deluge's "As an additional cost to cast this spell, pay X life" is read as an EFFECT ("You loses X life"), not a cost (601.2h, 119.4). | IR: "You loses X life." then "All creature gets -X/-X". |
| F38 | WARN (instrument) | rules (sandbox owner) | `Sandbox.resolve_top` resolves before putting pending triggers on the stack (117.5): Lightning Bolt goes through Kappa Cannoneer's ward unless settle() is called first. The UI Resolve button hits this. My earlier ward checks settled first, so they stand. | Bolt at Kappa, resolve_top without settle: Kappa damage 3 (expect 0, countered by ward). |
| — | unverified | web | Peer: web Results shows "Inert cards: none" while the CLI lists 6 for the same run. Not re-run by me. | — |

d4f6a3e full suite: **2944 passed, 10 xfailed in 645.66s (0:10:45)**. No test covers F26 on real cards or F27-F38.

## Round 15 (2026-10-26): single head f0a71f4 (rules 15f6b8f + parser ccd2b9a)

f0a71f4 contains parser ccd2b9a: one head.
- **F26 resolved for offering and triggering, not for payment.**
  - Granted convoke (Chief Engineer + Bears casts Mind Stone, both tapped): OK.
  - Granted cascade (The First Sliver: Hivelord cascades into Muscle Sliver): OK.
  - Wort and Raiding Schemes: unread (OK).
  - Granted improvise (Inspiring Statuary) and delve (Teval) are now OFFERED but FAIL to pay when the rest of the mana must come from a land: "cannot pay {1}{G}", "cannot pay {3}{R}". That is F39 below, not specific to grants.
- **F39 BLOCK (rules, pre-existing on main): convoke, improvise and delve can't be paid whenever any of the remaining mana has to come from tapping lands.** They only work when the mana is already in the pool, which is why the unit tests (and my earlier "controls", which only checked the spell was OFFERED) passed. On main and on the head:
  - Siege Wurm {5}{G}{G} with 4 Forests + 3 Bears: offered, "cannot pay".
  - Reverse Engineer {3}{U}{U} with 2 Islands + 3 Ornithopters: offered, "cannot pay".
  - Treasure Cruise {7}{U} with 1 Island + 7 graveyard cards: offered, "cannot pay".
  **Worse, a failed delve payment keeps the delved cards in exile** even though the log says "Cast rewound; the game state is unchanged": all 7 graveyard cards stay exiled (601.2h: no partial payment; the rewind must restore them). Every convoke, improvise and delve card in the pool plays wrong.
- **Peer follow-ups confirmed on f0a71f4:**
  - F36: `python -m mtgfish.tools.simulate bench/decks/stax.txt --games 20 --seed 0` aborts the whole run (exit 1, traceback, AttributeError 'int' object has no attribute 'kind'; stax.txt contains Rest in Peace). No report is produced.
  - The web "Inert cards: none" is VERIFIED in code: `report.unparsed_cards` is filled only by tools/simulate.py:81 (`_inert_cards`); ui/bridge.py reads the field but its run path never sets it, so the web always shows none. Owner: rules/ui. WARN, because it hides unread cards from the user.

f0a71f4 full suite `pytest tests`: **2950 passed, 1 skipped, 10 xfailed, 0 failed.** No test covers F27-F39.
**F29 confirmed on the bench:** `simulate bench/decks/combo.txt --games 50 --seed 0` on f0a71f4: win 20.0%, stalls 14.0%, **7 runaways "RESOLVE ?"** (the peer reported the same 7 in games 1-50). The replay of game 1 shows the loop: Nim Deathmantle's "you may pay {4}. If you do, return ..." resolving repeatedly while that player's lands are tapped, alongside a "whenever this or another creature you control dies, each opponent loses 1 life" trigger, until the priority loop's iteration cap stops it. The engine's runaway label blames "a card"; the cause is F29.

## Round 16 (2026-10-26): parser e298898, rules 636daa5

Diverged again: parser e298898 merges rules 15f6b8f but not 0fb749b or 636daa5. Scratch merge 5dd7ecf (e298898 + 636daa5) is CLEAN. Checked on the merge unless noted.
- **F39 FIXED** (0fb749b). From lands: Siege Wurm (4 Forests + 3 Bears), Reverse Engineer (2 Islands + 3 Ornithopters) and Treasure Cruise (1 Island + 7 graveyard cards; 2 Islands + 6) all resolve. A forced Treasure Cruise with only a Mountain fails and its 7 graveyard cards stay in the graveyard (601.2h).
- **F29 FIXED** (636daa5):
  - Mentor of the Meek with 0 mana: no draw. With a Plains: draws and taps it. With an agent that declines: no draw, Plains untapped.
  - Nim Deathmantle with 0 mana: no return. With 4 Swamps: returns, all 4 tapped.
- **F26 CLOSED** (e298898 + 15f6b8f + 0fb749b), all on real cards:
  - Chief Engineer convoke: Mind Stone, Engineer + Bears tapped.
  - Inspiring Statuary improvise: Bears paid with Forest + Statuary.
  - Teval delve: Hill Giant, Mountain + 3 graveyard cards exiled.
  - The First Sliver cascade: Hivelord cascades into Muscle Sliver.
  - Wort conspire end to end: Bolt + copy, opp to 34; it tapped Wort + a Piker, legal since Wort is red (702.78a).
  - Rassilon's "cast from exile" conspire is NOT given to a Bolt cast from hand (correct scope).
- **Retrace (part of F34) FIXED:** Raven's Crime is offered only with a land in hand and {B}; it discards the Forest, the opponent discards, and the card returns to the graveyard.
- Census e298898 vs 18e91f0: +0/-0, 22 abilities on 16 cards changed STRUCTURALLY (hash), all with identical rendered text: 19 printed retrace cards, Deeproot Historian and Six (granted retrace), Wort, Raiding Schemes and Rassilon (granted conspire). All explained by the retrace and granted-keyword builders. ACCEPTED. (Methodology: I now diff hashes as well as rendered text.)
- Bench on merge 5dd7ecf: `combo.txt --games 50 --seed 0`: win 20.0%, **stalls 0.0%, 0 runaways** (f0a71f4 had 14.0% stalls and 7 runaways). F29 confirmed fixed in play. `stax.txt --games 20 --seed 0` **still aborts** (AttributeError 'int' object has no attribute 'kind', Rest in Peace): **F36 still open**.
- e298898 full suite: **2967 passed, 9 xfailed, 0 failed.**

Open BLOCKs after round 16:
- parser: F27 (protection), F28 (overload), F31 (Counterspell targets abilities), F33 (lost "until end of turn"), F34 (emerge/miracle/splice/bestow/embalm/eternalize still read; inert costs still offered), F37 (Toxic Deluge cost).
- rules: F30 (simultaneous-death look-back), F35 (Doubling Season loyalty).
- shared: F32 (can't be regenerated), F36 (Rest in Peace crash; stax bench aborts).
- WARN: F38 (sandbox resolve_top), the web Inert-cards list.
- PROCESS: one head needed (parser e298898 lacks rules 0fb749b and 636daa5).

## Round 17 (2026-10-26): merging PR #18 (rules 7fbd923) and PR #17 (parser 2c48a11) into main, at the user's request

The user asked for both PRs to be merged. The rules head 7fbd923 already merges parser 8a5b950; the parser head adds 28dd319 (F31) and 2c48a11 (F33). Scratch merge f41ece1 (7fbd923 + 2c48a11) is CLEAN. Everything below was checked on f41ece1, the tree main gets.

Fixed, checked on the board:
- **F27 FIXED** (b05a6e6, ea4baf7): Lightning Bolt can target White Knight (pro-black); Giant Growth targets my Soltari Priest (pro-red); green Bears can block White Knight.
- **F30 FIXED** (2664b34): Damnation with Blood Artist + 4 Bears: 5 triggers, opp 35, me 45. Pyroclasm killing Blood Artist + 4 Bears (Nighthawk and Hill Giant survive): 5 triggers.
- **F31 FIXED** (28dd319): with only Blood Artist's trigger on the stack, Counterspell is not offered; with Shock on the stack it targets Shock.
- **F32 FIXED** (fe2be18): Drudge Skeletons with a regeneration shield is destroyed by Wrath of God.
- **F33 FIXED** (2c48a11): Turn to Frog makes Hill Giant 1/1 this turn and 3/3 next turn. Control: Giant Growth 5, then 2.
- **F34 FIXED** (8a5b950): Sacred Cat, Champion of Wits, Boon Satyr, Glacial Ray, Desperate Ritual and Terminus are no longer fully read. Sacred Cat offers no embalm from the graveyard. Terminus offers only its normal cost. Emerge on Wretched Gryff ({5}{U}):
  - 2 Islands + Hill Giant (MV 4): cast for {1}{U}, Hill Giant sacrificed.
  - 1 Island + Ulamog's Crusher (MV 8): cast for {U}.
  - Refused with 1 Island + Hill Giant, 2 Islands + Bears (MV 2), and no lands + Crusher.
- **F35 FIXED** (2a8f147): Doubling Season + Liliana Vess enters with loyalty 10.
- **F36 FIXED** (dfa605c): Rest in Peace exiles both graveyards; the stax bench completes.
- **F38 FIXED** (287f498): Bolt at Kappa Cannoneer, resolve_top without settle: ward counters it.
- Ninjutsu (98f0d96): Ninja of the Deep Hours for {1}{U} after blockers: the Bears go back to hand, and the Ninja enters tapped and attacking the same player.

Census f41ece1 vs e298898: +5 / -88, 1364 abilities changed. ACCEPTED.
- LOST 88: 24 bestow, 21 splice, 13 miracle, 12 embalm, 11 eternalize (F34, now honest refusals) and 7 protection qualities now refused instead of misread (Emrakul the World Anew, Geyadrone Dihada, Icewind Stalwart, ...).
- GAINED 5: protection from a creature type, now read (Feline Sovereign, Haytham Kenway, Hungry Lynx, Masked Gorgon, Spare from Evil).
- CHANGED: about 1000 are "in stack" becoming "that is a spell" (F31); 133 protection hash-only (F27); 59 abilities gain "until end of turn" / "until your next turn" from a leading duration (F33); 9 emerge hash-only.
- Cross-sentence reach (F44 below): 4 cards.

Still open after this merge:
- **F28** (overload): Cyclonic Rift is still fully read, and its overload still bounces only the target.
- **F37** (Toxic Deluge): still fully read, and "pay X life" is still an effect, not a cost.

New findings (all pre-existing, not introduced by these PRs):

| # | Sev | Owner | Finding (CR) | My board evidence |
|---|---|---|---|---|
| F40 | **BLOCK** | rules | A spell's `mana_spent` is its base mana value (`cr601_casting.py:257`, since 56e8bfd), not the mana actually spent (601.2h). Reductions and increases are ignored, and creatures tapped for convoke and cards exiled for delve count as mana, though they pay "rather than pay that mana" (702.51a, 702.66a). Expend (700.14) and every "mana spent to cast" check read it. | Emerged Wretched Gryff paid with 2 Islands: EXPENDED 1-6. Treasure Cruise with 3 Islands + 5 delved: MANA_SPENT 8, EXPENDED 1-8. |
| F41 | **BLOCK** | rules (+ parser) | A spell's own "When you cast this spell" trigger never triggers. It functions on the stack (113.6k) and triggers as the spell becomes cast (601.2i). 27 fully-read cards (cascade excluded: it is built separately and works), among them Ulamog the Ceaseless Hunger, Sowing Mycospawn, Bruna the Fading Light, Emrakul the World Anew, Desolation Twin, World Breaker, Elder Deep-Fiend, Hope-Ender Coatl, Wretched Gryff. Same on e298898 and f0a71f4. | Wretched Gryff cast for {7}{U}: no draw. Sowing Mycospawn: no land. Kozilek, Butcher of Truth (not fully read): no draw. Control: Maelstrom Wanderer cascades twice. |
| F42 | **BLOCK** | rules | Goad never ends: `goaded_by` is only ever added to, never cleared (701.15a: goaded "until the next turn of the controller of that spell or ability"). The goaded creature must attack forever and can never attack the goader. Also on main. (The comment cites 701.38, which is voting in this CR.) | Disrupt Decorum on turn 1: opp's Hill Giant still goaded by me on turns 2, 3 and 4. |
| F43 | **BLOCK** | parser | Sly Instigator's "target creature an opponent controls can't be blocked. Goad that creature." is read as ALL creatures an opponent controls, with no target (rule 3/4). Counted as read. Same IR on e298898. | The ability is offered with no target group; IR "all creature an opponent controls can't be_blocked". |
| F47 | **BLOCK** (regression, red suite) | rules | 0fb749b (the F39 fix) broke convoke paying COLOURED mana (702.51a: a creature of that colour may pay a coloured pip). The new plan asks whether the lands can pay `mana_cost.reduced_by(helped)`, and `reduced_by` only reduces generic mana. The old whole-shortfall fallback is gone, so a cast paid by creatures alone is offered (helper_capacity upper bound) and then abandoned. Creatures + 1 land for coloured pips is still never offered (F39 remainder). `tests/rules/test_end_to_end_cards.py::test_convoke_lets_creatures_pay_for_a_spell` and `::test_convoke_taps_only_what_it_needs` FAIL on 0fb749b, 636daa5, 00a6db5, 2fc5b8f, 7fbd923 (PR #18 head) and f41ece1; they pass on 15f6b8f and on the parser head 2c48a11. **My round-16 F39 verification tested only mixed payments and missed this, and I ran the suite only on e298898, not on the rules head.** | 15f6b8f → 0fb749b: Siege Wurm with 7 Bears and Stoke the Flames with 4 Raging Goblins both go from cast to 'Action abandoned: cannot pay'; Chord of Calling (X=0) with 3 Bears likewise. Siege Wurm with 3 Bears + 4 Forests goes from abandoned to cast. Not offered at either commit: 6 Bears + Forest, 3 Goblins + Mountain, Chord with 2 Bears + Forest. |
| F44 | WARN | parser | 2c48a11's leading duration reaches past its own sentence: Algorithmic Ferocity (the fight), Besmirch (untap, goad), Sly Instigator (goad), Teferi's Protection (phase out). Harmless on the board today (the fight happens; phasing still returns on my next untap step), but goad "until end of turn" would be wrong once F42 is fixed. Fatal Frenzy, Voyager Glidecar and Dowsing Device are scoped correctly. | Census sentence scan (8 cards with a leading duration followed by another sentence). |
| F45 | WARN | rules | Emerge's cast is offered when the reduced cost's coloured part can't be paid. The cast is then rewound, so the state stays legal. | 1 Mountain + Ulamog's Crusher: Wretched Gryff offered; perform rewinds. |

Harness note: `Sandbox.next_turn()` runs a WHOLE further turn for the active player, then hands over ("Turn 2: You"). Two of my checks first misread a phase-in on my own turn 2 as the opponent's turn; re-run, Teferi's Protection is correct.
| F46 | **BLOCK** | parser | Harnesser of Storms' "Whenever you cast a noncreature or Otter spell" is read as a noncreature Otter spell (AND instead of OR). Counted as read; same IR on e298898. | Shock cast with Harnesser on the battlefield: no trigger, nothing exiled. |

Suite on f41ece1: **2 failed, 3020 passed, 5 xfailed** (929.88s). Both failures are F47.

Benches on f41ece1 (`--games 20 --seed 0`):

| Deck | Win rate | Stall-outs | Notes |
|---|---|---|---|
| stax | 30.0% | **45.0%** | Completes now (F36). No baseline: it always crashed before. It plays three copies of itself, so lock-piece stalls are plausible, but I haven't checked them. 12 inert cards. |
| combo | 15.0% | 0.0% | |
| aggro | 20.0% | 0.0% | |
| control | 35.0% | 0.0% | |

**Merge verdict: BLOCK, on F47.** A red suite and a convoke regression would land on main. The other new findings (F40-F43, F46) are pre-existing and don't get worse with this merge. F28 and F37 remain open. The merge decision goes back to the user.

## Round 18 (2026-10-26): new heads, rules 995d45d (F47 fix 3c609c0) and parser 0a9c068 (stored parse 7e274c5, spot check)

Scratch merge 9b45447 (995d45d + 0a9c068) is CLEAN; the two heads have criss-cross merge bases 2c48a11 and 7fbd923. Checked on 9b45447.

- **F47 FIXED** (3c609c0):
  - Siege Wurm: 7 Bears, 6 Bears + Forest, and 3 Bears + 4 Forests all cast.
  - Stoke the Flames: 4 Goblins and 3 Goblins + Mountain cast; 2 Goblins + Mountain is not offered.
  - Chord of Calling (X=0): 3 or 6 Bears alone, 2 Bears + Forest, and 3 Elves all cast.
  - The two convoke tests pass.
  - **The F39 remainder is also fixed:** creatures + 1 land for coloured pips is now offered and cast.
- Colour limits hold in payment:
  - 4 green Bears can't pay Stoke's {R}{R}.
  - 3 Bears + Mountain is not offered.
  - Delve can't pay Treasure Cruise's {U}, and improvise can't pay Reverse Engineer's {U}{U}.
- **F48 WARN** (rules, pre-existing): `legality._affordable` still has its count-only shortcut ("pool + helpers >= mana value: True") ahead of the new colour-aware check. So Stoke the Flames with 4 green Bears, Treasure Cruise with 8 graveyard cards and no land, and Reverse Engineer with 5 Ornithopters are offered, then rewound ("Action abandoned"). The state stays legal.
- **Stored parse (7e274c5) ACCEPTED:**
  - It's a read-only cache, served only while the code fingerprint matches (every .py under mtgfish/parser and mtgfish/rules, plus data/cards.py), the data fingerprint matches (snapshot hash, subtypes, vocabulary), and each card's `repr` hash matches.
  - Manual inert verdicts are applied before the store.
  - The census parses live (`parse_card`), so census checks stay independent. The suite sets MTGFISH_PARSE_STORE=off.
  - I built it on 9b45447 (42,027 faces, 73s) and ran **`verify` over every card: 42,027 faces checked, 0 mismatched, 0 missing.**
  - With the store serving (sandbox provider: 3 served, 0 live), my round-17 board scripts give the same results as live.
  - Note (WARN, minor): vocabulary is loaded through mtgfish/data/db.py, which is not in `_CODE_FILES`; a change to that loader alone would not mark the store stale.
- Census: parser code since f41ece1 is only the store hook in `OracleAbilities`, so the round-17 census still stands.
- **Parser's 500-card spot check** (docs/spot-check/2026-10-26-report.md) LOGGED as owner-reported, F49 below. Board-confirmed by me: Bolster (Elite Scaleguard: +2 on every creature, expected only the one with least toughness). Llanowar Wastes damages on its {B}/{G} ability, but my harness can't choose the colour, so that one is unsettled. Toxic needs three or more players; the sandbox has two.

| # | Sev | Owner | Finding | Evidence |
|---|---|---|---|---|
| F49 | **BLOCK** (LOGGED: owner-reported) | parser (+ rules for builders) | Spot check of 500 random cards: 19 of 250 fully-read cards misread (7.6%), plus 9 read right and played wrong:<br>• Keyword builders: echo and cumulative upkeep never sacrifice; toxic poisons every opponent; outlast has no {T}; "affinity for X" counts artifacts; bolster hits every creature; incubate makes a token with no counters or transform; basic landcycling fetches every basic; "Equip Hero" and "Equip planeswalker" are free and reach any creature.<br>• Target read as "all": Chainwhip Cyclops, Phase Dolphin, Insufferable Balladeer.<br>• Wrong player: Witness the End, Architects of Will, Viseling, Borrowed Knowledge, Soul-Guide Lantern.<br>• "or" read as AND: Skullport Merchant, Satsuki, Relentless Pursuit.<br>• Pain lands damage only on {G}.<br>• Others: Enduring Innocence loops; Fists of Flame gives a flat +1; detain has no duration; Arcade Cabinet's targets aren't targeted; Chandra, Spark Hunter's +2 is read as a third mode; Jaya Ballard's "up to three" is read as one.<br>• Seven PARTIAL cards play STRONGER than printed (a drawback left unread): Savage Beating, Changeling Titan, Benevolent Geist, Faerie Impostor, Mox Diamond, Vintara Elephant, Vivid Marsh. | The report. Bolster checked on the board. |

Suite on 9b45447: **3031 passed, 5 xfailed, 0 failed** (932s). Benches (`--games 20 --seed 0`): stax 30% / 45% stalls, combo 15% / 0%, aggro 20% / 0%, control 35% / 0%, identical to round 17. All four complete.

**Merged.** At 19:41-19:42 UTC, PRs #18, #17 and #16 were merged into main by the rules session (per its 19:46 message, acting on the user's instruction to merge once ready; GitHub shows the owner's account), main 228bb35 then fa48e1b with this log. I didn't run that merge. The rules session's own suite on d0bd33c (-n 6): 3030 passed, 5 xfailed, 1 test_cancel timing failure that passed alone; my serial run on the identical tree had 0 failures. I checked what landed: 228bb35's tree equals my tested 9b45447 tree (b51470f), and fa48e1b adds only audit/AUDIT_LOG.md. So main carries the verified head and none of the round 17-18 BLOCKs.

## Round 19 (2026-10-31): PR #20, rules main-n8yjai @ f8bbf67 (F40, F41, F42, F48), merged at the user's request

Three commits on top of main fa48e1b, rules code and tests only. Suite on f8bbf67: **3037 passed, 5 xfailed, 0 failed** (943s). Checked on f8bbf67:
- **F42 FIXED** (7e2ff1c). Disrupt Decorum on my turn: still goaded through the opponent's turn, where the goaded Hill Giant attacks me (40 to 37); the goad ends as my next turn begins. The gameobject.py citation is corrected to 701.15.
- **F48 FIXED** (7e2ff1c). Stoke the Flames with 4 green Bears, Treasure Cruise with 8 graveyard cards and no land, and Reverse Engineer with 5 Ornithopters are no longer offered. Every legal convoke case from rounds 17-18 is still offered and cast.
- **F41 FIXED** (0758f74). Each cast trigger goes on the stack above the spell and resolves first:
  - Wretched Gryff draws a card. Sowing Mycospawn fetches a Forest. Desolation Twin makes its 10/10 Eldrazi.
  - No false triggers: Gryff on the battlefield doesn't draw when Shock is cast.
  - No doubles: Maelstrom Wanderer cascades exactly twice, and each cascaded Writhing Chrysalis's own cast trigger makes 2 Spawn (4 in all).
  - Sowing Mycospawn kicked exiles the opponent's Mountain; unkicked keeps it.
- **F40 FIXED** (f8bbf67). `mana_spent` (with EXPENDED as shown):

  | Cast | mana_spent | EXPENDED |
  |---|---|---|
  | Emerged Gryff, 2 Islands | 2 | 1-2 |
  | Treasure Cruise, 3 Islands + 5 delved | 3 | 1-3 |
  | Siege Wurm, 7 Bears | 0 | none |
  | Siege Wurm, 4 Forests + 3 Bears | 4 | |
  | Divination under Thalia, 4 Islands | 4 | |

New findings:

| # | Sev | Owner | Finding | Evidence |
|---|---|---|---|---|
| F50 | WARN | rules | `cost_left_for_sources` assigns coloured pips greedily in source order, so a multicoloured convoke creature can take the pip a mono-coloured one needed. Legality then hides a legal cast. Same on main (from 3c609c0). | Rosemane Centaur ({3}{G}{W}, convoke) with 3 Islands, Watchwolf (G/W) and Grizzly Bears: not offered when Watchwolf is put first; offered and cast (Bears G, Watchwolf W) when Bears is first. |
| F51 | **BLOCK** | parser | Ulamog, the Ceaseless Hunger's "When you cast this spell, exile two target permanents" is read as ONE target ("exile target object"). Counted as read. Pre-existing; only visible now that F41 makes the trigger fire. | Opp has Sol Ring + Hill Giant: only Sol Ring is exiled. |
| F52 | WARN | rules | An intervening-if trigger goes on the stack when its condition is false and does nothing on resolution (603.4: it should not trigger). The board outcome is right. | Unkicked Sowing Mycospawn: 2 cast triggers on the stack (the "if it was kicked" one included); the Mountain is kept. |

Not a regression: Grapeshot isn't fully read (storm is inert, honestly), so a third-spell Grapeshot deals 1, same as main.

Benches on f8bbf67 (`--games 20 --seed 0`): stax 30% / 45% stalls, combo 15% / 0%, aggro 20% / 0%, control 35% / 0%, identical to round 18. All four complete.

**Verdict: OK to merge.** Every fix is verified on the board, the suite is green, and the benches are unchanged. F50 and F52 are WARNs, and F51 is a pre-existing parser BLOCK that this PR only exposes. The user asked for all progress to be merged into main; I merged PR #20 (rules) and then PR #19 (this log).

Open BLOCKs on main after this merge: parser F28, F37, F43, F46, F49, F51; rules F49 keyword builders. WARN: F44, F45, F50, F52, stored-parse fingerprint missing data/db.py, the web Inert-cards list.

## Round 20 (2026-10-31): PR #21, parser acc2374 (protection from everything, exile all graveyards)

**Regression on main, found by the parser session:** since rules ea4baf7 (F27: a quality of None protects from NOTHING), "protection from everything", which the parser emitted with quality None, protects from nothing. On main 799f347, Lightning Bolt targets the opponent's Progenitus, my Giant Growth targets my Progenitus, and Grizzly Bears can block it. **I passed F27 in round 17 after testing only colour protection; I should have tested "everything" too.** Affected cards include Progenitus, Hexdrinker, The Stasis Coffin, Vexilus Praetor, The One Ring and Teferi's Protection.

Checked on acc2374 (one commit on main 799f347, parser only):
- **Fixed:** Bolt can't target Progenitus; Giant Growth can't target it; Bears can't block it. Wrath of God still destroys it (protection doesn't stop an untargeted destroy, 702.16).
- Controls unchanged: Bolt targets White Knight and Disfigure can't; Raging Goblin can't block Foothill Guide (pro-Goblins) and Grizzly Bears can.
- "Exile all graveyards" now has no count, where it was 0. Rest in Peace and Relic of Progenitus empty both graveyards on main and on the PR alike, so this is a cleanup.
- The stored-parse fingerprint now includes data/db.py (my round-18 WARN, closed).
- Census acc2374 vs main's parser (f41ece1): +0 / -0, 12 cards, 18 abilities changed, all protection from everything or "exile all graveyards". ACCEPTED.

New findings:

| # | Sev | Owner | Finding | Evidence |
|---|---|---|---|---|
| F51 | **BLOCK** (reassigned to rules) | rules + AI | The parser reads Ulamog's "two target permanents" as count=2, targeted (the user's rule: a correct reading is the parser's job done). Every target chooser (PassingAgent, the sandbox agent, and the bots' SimpleAgent `choose_targets`) takes ONE target per group whatever the count, and the cast accepts it (601.2c: "two target" needs two). So every "N target" spell or ability resolves on one target in simulations. | Wicked Pact ("destroy two target nonblack creatures") with the default choice: only Grizzly Bears dies. With both targets passed explicitly: both die, so resolution is right. |
| F53 | **BLOCK** | rules | A player's "protection from everything" (Teferi's Protection, The One Ring, The Stasis Coffin) does nothing for targeting. Teferi's Protection is counted fully read. Same on main and on acc2374. | After Teferi's Protection resolves, the opponent's Lightning Bolt still lists "You" as a target. |

Suite on acc2374: **3038 passed, 5 xfailed, 0 failed.** **Verdict: OK.** The user asked for all progress to be merged; I merged PR #21 into main (1cedc9c).

### Rules 350af08: convoke creatures matched to pips (F50)

One commit on 799f347; checked merged with main 1cedc9c (scratch a38da50, clean). `colour_matching` is a maximum bipartite matching (augmenting paths), used by both legality (`cost_left_for_sources`) and payment (`_pay_with_helpers`, which taps the matched creatures first for their matched colour).
- **F50 FIXED.** Rosemane Centaur ({3}{G}{W}) with 3 Islands + Watchwolf + Bears casts in either order. With 2 Watchwolves + 3 Islands it casts. With 4 mixed creatures + 1 Island it casts.
- Correctly not offered: 2 Bears (no white source) and 1 Watchwolf + 4 Islands (one pip unpaid).
- Every earlier convoke, delve and improvise case (rounds 17-19) gives the same result. mana_spent and EXPENDED are unchanged (2, 3, 0, 4, 4).
- Suite on a38da50: **3040 passed, 5 xfailed, 0 failed.** Benches (`--games 20 --seed 0`): stax 30% / 45% stalls, combo 15% / 0%, aggro 20% / 0%, control 35% / 0%, identical to rounds 18-19.
- **Verdict: OK.** There was no PR for it, so at the user's request ("merge all the progress into main") I opened PR #22 for main-n8yjai and merged it (main 0be4605).

## Round 21 (2026-11-01 to 11-07): PR #25 (rules), PR #24 (docs), then rules @ 1f97c70 and parser @ 77fe879 (PR #26), merged at the user's request

The user asked for all progress to be merged into main ("merge all the progress across into main", then "Try again" twice after interrupted turns).

### PR #25, rules 0b62905: merged as b104cbd

- **F51 FIXED** (390cbfe):
  - Wicked Pact destroys both targets by default; it isn't offered with one legal creature; one named target is refused ("2 targets are required").
  - Ulamog's cast trigger exiles both targets; Decimate needs all four types.
  - "Up to two" (Dual Shot) takes up to two, and Ravenous Chupacabra's single ETB target is unchanged.
- **F53 PARTIAL** (0b62905):
  - Teferi's Protection and The One Ring (granted on resolution) stop every Bolt targeting me, mine included (protection from everything), until my next turn.
  - **Still open (F53b, BLOCK, rules):** the static "You have hexproof/shroud" (True Believer, Aegis of the Gods, both fully read; Leyline of Sanctity) still leaves me targetable.
- **F49 builders:**
  - Fixed on the board: outlast ({T}, sorcery speed), swampcycling and basic landcycling (one card), bolster (least toughness only), incubate (Incubator with N counters, transforms to a 3/3 Phyrexian), detain (only the target; the detained Hill Giant didn't attack).
  - Echo and cumulative upkeep: declining now sacrifices. **New F54 (BLOCK, rules):** accepting is FREE. Mogg War Marshal and Mystic Remora stay with no mana paid, no land tapped, even with no lands at all, while the F29 path (Mentor of the Meek) does charge.
  - Note: the sandbox defaults to `no_summoning_sickness=True`, which hides echo. Checked with sickness on.
- Census vs main: +0 / -0. 342 IR-text changes, all from the builders (cycling 94, cumulative upkeep 81, echo 53, toxic 48, bolster 18, incubate 16, outlast 13, detain 11). 28,962 hash-only changes, because `TokenSpec.back` and `ObjectFilter.arrived_since_last_turn` entered every repr. ACCEPTED.
- Suite: 3074 passed, 5 xfailed.
- Benches: stax 30% / 35% stalls (was 45%), combo 15/0, aggro 20/0, control 50% / 5% (1 stall-out, no runaway, normal game times; was 35/0). The shift fits the bots now taking the full target count.

### PR #24 (README and docs, another session): merged as 2b4604d

Docs only; it also repairs `.\scripts\review.ps1`, where `\r` had been written as a line break.

### Rules 1f97c70 + parser 77fe879, merged by me on claude/modest-bohr-yqrqm7

Tested merge 8a11126 (main 2b4604d + rules 1f97c70 + parser 77fe879), tree 742fd2a. The merge I pushed has the same tree.

Parser:
- **F44 FIXED** (c34cd27):
  - Durations that should stay still do: Turn to Frog 1/1 then 3/3; Aspirant's Ascent 3/5 flying then 2/2.
  - Besmirch's goad now outlives the end of turn and ends as my next turn begins (F42).
  - Algorithmic Ferocity still fights; Teferi's Protection's phase out still returns.
- **F43 FIXED (parser half)** (2dd722c, 25a4a97): Sly Instigator now targets one creature, and Chainwhip Cyclops restricts only its target (strict xfail lifted). "Up to two/three target creatures can't block" keeps its count (two named targets accepted; castable with none), though the rendering hides it.
- **F46 FIXED** (9fb62ae):
  - Mixed "or" lists and part-read keyword qualities are now unread: Harnesser of Storms, Skullport Merchant, Satsuki, Icebreaker Kraken, Equip Hero, Partner with, Enchant creature or Vehicle.
  - Affinity counts its quality: Brine Giant is castable with 2 enchantments + 5 Islands, not with 2 Ornithopters (main counted artifacts).
- **F52 FIXED** (77fe879):
  - Unkicked Sowing Mycospawn puts 1 cast trigger on the stack, kicked 2. Felidar Sovereign triggers at 40 life (and wins), not at 39.
  - Geological Appraiser plays as on main: it discovers when cast, not when put.

Rules:
- **F45 FIXED** (7a05098): emerge isn't offered with Mountain + Ulamog's Crusher, and is with an Island. Evoke, Fireblast, dash and flashback are still offered.
- Bestow (f4e36c6, test fix 93a566e): Boon Satyr bestowed is an Aura spell, then an Aura giving +4/+2. When the enchanted creature dies it becomes a 4/2 creature (702.103f). With its target gone on resolution it resolves as a creature (702.103e). Cast normally it's a 4/2.
- Amplify (adaba6f): Canopy Crawler gets 2 counters with 2 Beasts in hand and 0 with none (a Bear doesn't count).
- Demonstrate (cc9d8d4): Excavation Technique plays legally. My agents keep the copies' targets, so the copies fizzle; the rules session's own tests cover retargeting.
- Alongside: affinity and equip with an unread quality reported as not understood (bbdcc2f); the web report lists unread cards (84cd906; that WARN is closed); enlist paid as part of the attack cost (f1b4fc4); two piles, ObjectFilter.any_of and equip [quality] (93a566e, 0163cee, 1f97c70). No card gains full read from the last three yet: the parser still leaves those texts unread.

Census vs main's parser:
- Parser commits: +1 (Valley Floodcaller) / -166.
  - The 166 are honest refusals: 79 mixed "or" lists, 16 equip qualities, 14 partner-with, 9 enchant qualities, 1 affinity, 47 others (e.g. non-mana cumulative upkeep).
  - Changed: 137 targeted "can't", 22 affinity, 6 leading durations, Reign of Chaos (now two targets), and 177 intervening-ifs moved onto the trigger.
- Rules commits: +24 bestow and +12 (7 amplify, 5 demonstrate) / -0, plus 21,741 hash-only (new ObjectFilter fields).
- ACCEPTED.

Suite on 8a11126: **3125 passed, 4 xfailed, 0 failed.** (Before 93a566e, rules f4e36c6 was red on its own: its F34 test still asserted that bestow was misbuilt.)

New findings:

| # | Sev | Owner | Finding | Evidence |
|---|---|---|---|---|
| F53b | **BLOCK** | rules | Static player hexproof and shroud ("You have hexproof/shroud") don't stop targeting; only granted protection does. | True Believer, Aegis of the Gods (fully read): the opponent's Bolt still lists me. |
| F54 | **BLOCK** | rules | Echo and cumulative upkeep cost nothing when the controller accepts: no mana is paid, and the permanent stays even with no lands. | Mogg War Marshal and Mystic Remora with 0 lands and an accepting agent are kept; with lands, none are tapped. |
| F55 | **BLOCK** | rules | Sly Instigator: "Goad that creature" after a "can't be blocked" effect goads nothing (the reference isn't carried). Same on main. | Hill Giant targeted: goaded_by empty. Besmirch's "goad it" works. |
| F56 | **BLOCK** | rules or parser | Force of Will's alternative cost (pay 1 life, exile a blue card) is never offered, though the card counts as fully read. Same on main. | No mana, Brainstorm in hand, opponent's Divination on the stack: no alt cost offered. |
| F57 | WARN | rules | Bestow is offered with no creature to enchant. Taken, it resolves as a creature for the higher bestow cost. A bestowed spell needs a target (702.103b); casting it as an Aura spell could dodge "counter target creature spell". 93a566e replaced the test that caught this. | Boon Satyr with 5 Forests and no creature: bestow offered and cast. |
| F58 | **BLOCK** | parser (or engine COPY) | Replication Technique's "Create a token that's a copy of target permanent you control" is read as "Copy target object you control" and makes no token. It became fully read when demonstrate left the misbuilt list. In play it's the same as main, where it was unread and did nothing. | Cast with demonstrate declined: no Bears token. |

Benches on 8a11126 (`--games 20 --seed 0`): stax 35% / 30% stalls, combo 15% / 0%, aggro 30% / 0% (was 20%), control 50% / 5%. All complete, with normal game times and no runaways.

**Verdict: OK to merge.** The suite is green and every claimed fix holds on the board. F53b, F54, F55, F56 and F58 are open but don't make play worse than main; F57 is a WARN. I merged exactly the verified heads (rules 1f97c70, parser 77fe879) through this branch, so later pushes wait for the next round.

## Round 22 (2026-11-07 to 11-09): rules @ bee40c1 and parser @ c2b9eb6, merged at the user's request

Tested merge 3872d47 (main 2ff070c + rules bee40c1 + parser c2b9eb6), tree 97ac283. The merge I pushed has the same tree.

Parser:
- **79e028d:** mixed type/subtype "or" lists read via `any_of`, and equip reads its quality.
  - Bounce Off targets Bears and Smuggler's Copter, not Sol Ring.
  - Blackblade Reforged equips only a legendary creature (Isamaru), not Bears.
  - Hulkbuster Armor's "Equip Hero {3}" isn't offered without a Hero; only its plain "Equip {6}" is.
- **c2b9eb6:** "If … this way" reads its subject. Smashing Success makes a Treasure for Sol Ring, not for a Forest.

Rules:
- **9935d45:** Auras can enchant players, and protection sheds Auras and Equipment of its quality. Curse cards are still honestly unread, so not testable end to end; see F60.
- **4e4201a:** an Aura put onto the battlefield without being cast chooses a host. Replenish returns Pacifism attached to the Bears.
- **9559379:** "if you cast it" holds as the permanent enters. Geological Appraiser discovers when cast, not when put.
- **9446331:** craft. Inert on real cards until the parser passes craft materials.
- **bee40c1:** "exile each opponent's graveyard" exiles only theirs. Soul-Guide Lantern's sacrifice keeps my graveyard.

Census vs main's parser: +89 / -29 / 33 changed, consistent with the parser session's own review.
- The 29 lost were misread before ("If … this way" subjects skipped).
- The 89 gained are `any_of` lists and equip qualities.
- The 33 changes are "this way" conditions.
- ACCEPTED.

Suite on 3872d47: **3149 passed, 4 xfailed, 0 failed.**

Benches on 3872d47 (`--games 20 --seed 0`): stax 35% / 30% stalls, combo 15% / 0%, aggro 30% / 0%, control 50% / 5%, identical to round 21. All complete, no runaways.

New findings:

| # | Sev | Owner | Finding | Evidence |
|---|---|---|---|---|
| F59 | **BLOCK** | parser | Soul-Guide Lantern's enters trigger, "exile target card from an opponent's graveyard", reads as "exile target object in graveyard" and can take your own card. Same on main. | My Shock was exiled by the enters trigger. |
| F60 | WARN | rules | An inert "Enchant player" Curse can resolve onto the battlefield attached to nothing (attached_player -1) instead of going to the graveyard (CR 704.5m). | Curse of the Pierced Heart cast: on the battlefield, unattached. |

Also checked: PR #28 (deck-optimisation session, not merged by me) leaves parser and rules alone. Its runner change is deterministic (same game digests fresh or after another deck). Sanguine Bond / Exquisite Blood loops resolve correctly (the opponent dies at 0); the stats report files them as "noncombat damage".

**Verdict: OK to merge.** I merged exactly rules bee40c1 and parser c2b9eb6. Later commits (rules to 1de754f with F53b, F54, F55, F57 and F60 work; parser to a64c185) are round 23. A first look on that merge: F53b fixed (Leyline of Sanctity stops only opponents; True Believer stops everyone), F55 fixed, F57 fixed; F56 still not offered; F54 still under review.

## Round 23 (2026-11-09 to 11-11): PR #36 (rules e1cd04b) and PR #38 (shared branch with parser da34f23), merged at the user's request

- Merged as 4af8660. The tree outside `engine/` and `webapp/` matched the tested merge d60c69d: 3202 passed.
- On the merge: F53b fixed (Leyline of Sanctity stops only opponents; True Believer stops everyone). F55 and F57 fixed. F56 still not offered. F54 unclear; deferred with the rest.
- Python was then frozen for the TypeScript port. Bug resolution is paused until the port is done; findings below are logged, not fixed.

## The TypeScript port: findings logged during the port (fixed after it)

| # | Sev | Owner | Finding | Evidence |
|---|---|---|---|---|
| F61 | WARN | parser | Python crash in `mana_plan.execute_plan` (IndexError at line 199) when a planned source, here a Treasure, is gone by the time it's activated. The TS port keeps the guard: every source is re-checked and `PlanNoLongerHolds` becomes a CastError. | The user's four-deck run. Game 1 of run 0 (seed 3936583297) does not crash here: 77 turns, winner 2, digest 73b281bb6a971a19. |
| F62 | WARN | rules | A MOVE_ZONE effect to the library goes to the graveyard instead. `_do_move_zone` reads `effect.zone or Zone.GRAVEYARD`, and the library is Zone 0, which is falsy. Ported as is, marked `// KNOWN: F62` in `resolve.ts`. | Reported by the rules session from the port (status file, 13 Nov). |
| F63 | **BLOCK** (crash) | parser | An attack cost of one `{W/P}` per attacker (Norn's Annex-style) against a wide board crashes the game: "unreasonable number of hybrid symbols in a cost" (TS `payment.ts:111`; Python `cr106_mana.py:684`). Fixed now in TS, since crashes are in scope during the port; Python stays frozen. | Bench decks: 3 of 40 TS games in the browser, 1 of 20 Python games. |
| F64 | **BLOCK** (crash) | rules | Every VOTE effect raises TypeError in Python: `_do_vote` calls `game.apnap_order(game.next_player(...))`, but `apnap_order` takes no argument. The TS port guards it with the evident intent (turn order from the next player). | Reported by the rules session from the port (status file, 14 Nov). |
| F65 | **BLOCK** (hang) | rules + parser | A husk that ceased to exist points `supersededBy` at itself (a token after CR 704.5d whose death trigger is pending, sba.ts; a completed dungeon, dungeons.ts). Three `while (obj.supersededBy)` loops in resolve.ts then never end, and the game hangs in a tight loop with no events. Python has the same self-link and loops. Fixed by the auditor: `latestObject` in kernel/gameobject.ts stops at a self-link or a cycle. | The user's live browser runs: Vraska, Soul of Stone x2, Muddle, Kilo; seed 0; 1,000 games. About 16 games hang (16 on the site, the web session's count; 11 in my first 700). Stack sampled under the inspector: `objectsOf` in resolve.ts. |

Also deferred: karoo lands are always sacrificed.

## Port milestones 2-4 (2026-11-14): PR #39, shared branch @ e1cda56, merged as 2ae64d6

Checks on e1cda56:
- Python: 3360 passed.
- Engine: 809 tests. Webapp: 29 tests. Typecheck green on both.
- The Docker image was built and run locally:
  - the IR export wrote 38,800 cards in 89 s;
  - `/healthz` and `/api/ir` are fine;
  - the Node replay CLI runs.
- 40 bench games through `play()`: 0 crashes, every game decided.

The image build first failed at the IR export: `bracket.py` read the repository's `cache/`, fixed in e1cda56. F63, the hybrid-cost crash, is open; the parser is fixing it.

## TS fixes

Rules fixes in the TypeScript engine (Python frozen). One line each: finding, commit, test.

- F65 (hang on a self-superseded husk): auditor fix, `engine/test/fixtures/f65_latest_object.test.ts`. On the user's decks, the 11 games that hung (169, 190, 271, 284, 307, 360, 386, 424, 435, 497, 581) all finish in 1-4 s, and games 0-79 have identical digests before and after.
- F62 (MOVE_ZONE to the library): 3ceafeb, `engine/test/rules/audit_findings.test.ts` "F62: MOVE_ZONE to the library".
- F64 (VOTE crash, guarded in the port): KNOWN marker removed in 3ceafeb, `audit_findings.test.ts` "F64: VOTE" (turn order from the next player, winner's child happens).
- Karoo lands always sacrificed: c4232df, `engine/test/rules/audit_triage_real.test.ts` "karoo lands". Cause: a return-to-hand cost couldn't be paid during a resolution, so Coral Atoll's "sacrifice it unless you return an untapped Island" always sacrificed it. Simic Growth Chamber-style karoos were already right.
- F28 (overload): b28f152, `audit_triage_real.test.ts` "F28: overload" and "F28 controls" (Cyclonic Rift overloaded returns the opponent's nonland permanents only; cast normally, only its target).
- F28 follow-up (overload offered with nothing to target): 071192b, `audit_triage_real.test.ts` "overload is offered with nothing to target".
- Triage of every other rules-owned finding: all already fine in TS, tests listed in `engine/status/rules.md` ("Rules findings in TS").
- F37 (Toxic Deluge, parser half): 304e291, `engine/test/rules/audit_triage_parser_real.test.ts` "F37 Toxic Deluge: ... is read as the spell's additional cost". The 18 cards with an X additional cost now read it as a casting cost (census: +3, -0, 18 changed, all this family). Engine half open for rules: the X isn't offered or evaluated for a spell's additional cost ("cast with X = 3", it.fails, KNOWN: F37 engine half).
- Parser triage: c99699c, `audit_triage_parser_real.test.ts` (fixed and open findings listed in engine/status/parser.md). Also `fully_read` now counts unread placeholders (codec.py, same commit).
- Standing "until your next turn" restrictions never expired (new; found tracing the token-swarm runaways): be2499a, `engine/test/rules/actions.test.ts` "a standing restriction 'until your next turn' ends then too". Teferi's Protection's "life total can't change" lasted for ever; 5 of the 14 runaways (games 40, 107, 117, 155, 184) now end with a LIFE win. Bench in engine/status/parser.md.
- Token swarms, the bot (not a rules fix): 1cb2be4, `engine/src/ai/ai.test.ts` (futile target passed over; a 30-token swarm attacks all-out). Runaways 14 -> 11 on the 200-game bench; the rest are Solitary Confinement and attack-tax locks.
- F49 Fists of Flame ("+1/+0 for each card you've drawn this turn" was a flat +1): 9464b38, `audit_triage_parser_real.test.ts` "F49 Fists of Flame ... on the board". Census: 0 gained, 0 lost, 3 changed, all the same bug (also Algorithmic Ferocity, Haldir).
- F49 Arcade Cabinet ("each of up to four target creatures" untargeted): 2791acf, `audit_triage_parser_real.test.ts` "F49 Arcade Cabinet's ... are targets". Census: 0 gained, 0 lost, 32 changed, all "each of [up to] N target" now targeted.
- F49 Chandra, Spark Hunter's +2 ("If you do, draw" read as a third mode): c5e6814, `audit_triage_parser_real.test.ts` "F49 Chandra ... you may choose one of two". Census: 0 gained, 0 lost, 40 changed, all "you may X or Y" (now optional over the whole choice) and "or ... If/When you do" (now after the choice).
- F49 Relentless Pursuit ("a creature card and/or a land card" read as one card): 96ef202, `audit_triage_parser_real.test.ts` "F49 Relentless Pursuit ... up to one of each". Census: +1 (Eivor), -4 (other "and/or" shapes, now unread instead of misread), 4 changed.
- F17 Tannuk ("artifact cards and red creature cards": red applied to both): a1bab7f, `audit_triage_parser_real.test.ts` "F17 Tannuk ... red is the creatures' only". Census: +2, -0, 14 changed, all a qualifier now kept on its own list item.
- Turn to Frog's colour (new in the parser triage: "becomes a blue Frog" kept its colours): 60f989d, `audit_triage_parser_real.test.ts` "Turn to Frog becomes a BLUE Frog". Census: 0/0, 15 changed, all "becomes a <colour> <type>".
- Command Beacon ("put your commander into your hand from the command zone" didn't read): fb9edb1, `audit_triage_parser_real.test.ts` "Command Beacon". Two engine faults came with it: the CR 903.9b option sent a commander leaving the command zone straight back (replacement.ts), and "spend this mana only to cast your commander" let the mana pay for anything (pool.ts never checked is_commander). Jeweled Lotus and Skyfire Phoenix have board tests too. Census: +11, -0, 36 changed.
- Graveyard triggers never fired (found with Skyfire Phoenix): "return this card from your graveyard" in a triggered ability left the trigger working on the battlefield, so Bloodghast, Squee, Punishing Fire and 30 more did nothing (CR 113.6m). Same commit; `test_gap_batch.py` "returns this card from the graveyard", and the Phoenix board test. The 36 changed readings are these; Aura triggers ("when enchanted creature dies") stay on the battlefield.
- "Discards ... at random" didn't read (Hymn to Tourach, Mind Twist, Gamble, Hypnotic Specter and 30 more): bb628cf, `audit_triage_parser_real.test.ts` "Hymn to Tourach" (two discarded, the player never asked) and `test_gap_batch.py`. The engine's discard now picks with the game's generator when the effect says "at random" (resolve.ts). Census: +34, -4, 0 changed.
- "Unless any player pays" was misread (new, found with Aether Rift): read as each player asked in turn, so every willing player paid and the effect ran once per refusal; the rule is that the first payment stops it. The IR can't say "any one player", so Cleansing, Icy Prison, Nakaya Shade and Soul Strings are now unread rather than misread (the 4 lost above), and Aether Rift stays unread. Same commit; `test_gap_batch.py` "unless any player pays".
- "A land card with a basic land type" didn't read (Boseiju, Who Endures; Perilous Forays, Sprouting Goblin and 2 more): 65c6600, `audit_triage_parser_real.test.ts` "Boseiju" (the opponent's Command Tower is destroyed and they put an Island, not a Command Tower, onto the battlefield) and `test_gap_batch.py`. Read as any of the five basic land types (CR 305.6). Census: +5, -0, 0 changed.
- Chaos Warp moved nothing (new, found while reading the Zeniths): "The owner of target permanent shuffles it into their library" kept only "its owner" and dropped the target, so "it" was nothing. Same for "target creature's owner shuffles it" (Oblation, Ominous Cemetery). Also, every "shuffles it into their library" put the card on the bottom with no shuffle. e1dc35c: the object is what moves, and the move carries "shuffle", on which the engine shuffles that owner's library (resolve.ts MOVE_ZONE). `audit_triage_parser_real.test.ts` "Chaos Warp" and "Beacon of Destruction"; `test_gap_batch.py`.
- "Shuffle this into its owner's library" didn't read (the Zenith and Beacon cycles, Fblthp, Guan Yu, Sin): same commit. Census for both: +8, -0, 7 changed (the "shuffles it into their library" cards, now really moved and shuffled).
- "...and you untap all lands you control" didn't read (Sword of Feast and Famine): 406da60, `test_gap_batch.py`. The untap clause takes a "you" subject. Census: +1.
- "<effect>. If <condition>, <effect> instead." didn't read (Field Research, Scute Swarm, Leafkin Druid, Tezzeret Artifice Master, Desolation Angel and 8 more): same commit, `audit_triage_parser_real.test.ts` "Scute Swarm" (an Insect with 3 lands, a copy with 6) and `test_gap_batch.py`. The earlier effect becomes the otherwise branch. Only when both effects are the same kind and the replacement neither refers back to the first effect's object nor chooses a target of its own: "that creature gets +5/+5 instead" (Explosive Growth and about 30 more) would, moved into a branch, name nothing, so those stay unread. Census: +13, -0, 0 changed.
- "As long as this creature is equipped / enchanted" didn't read (Kor Duelist, Fireblade Charger, Armed Assailant, Gate Hound, Dreampod Druid and 14 more): b2ce87b, `audit_triage_parser_real.test.ts` "Kor Duelist" (double strike only once the Sword is attached) and `test_gap_batch.py`. Read as "has an Equipment (Aura) attached". Census: +19, -0, 0 changed.
- **My regression, found by the web agent's spot check (readings_queue.md):** in that batch "it" was `remembered`, which in a static ability names nothing, so Kor Duelist's double strike went to every permanent. 0100e79: where "it" is the first thing acted on in a static ability or a step trigger, it binds to the condition's object (the source, or what the source is attached to); with none, a static ability is unread. `audit_triage_parser_real.test.ts` "Kor Duelist" now checks a Grizzly Bears beside it gets nothing; `test_gap_batch.py`. Census (new pool): 37 changed, all "it" bound, older misreads included (Clout of the Dominus, Narcolepsy, Mana Bloom); 2 lost (Deadly Wanderings, Homicidal Seclusion), unread instead of buffing every creature.
- Dummy abilities (ROADMAP "Top priority from 16 Nov"): same commit. `EffectKind.DUMMY` names a recognised shape the engine can't do yet; the engine logs and skips it (`dummy_abilities.test.ts`). Registry `mtgfish/parser/dummies.py`, report `mtgfish/tools/dummy_report.py`. Census: +38 on the new pool.
- "This ability costs {1} less to activate for each ..." (the channel lands, Pteramander and 22 more; readings_queue.md) was the ability's last effect, so it ran after the cost was paid and made the card cheaper to cast. 1b04e2e: a recognised dummy, `activation-cost-change`, carrying its amount; the ability works at full cost until the engine can reduce it. `test_dummies.py`. Census: 0/0, 28 changed, all that sentence.
- A whole dummy on an activated ability had become static and lost its cost (Mistrise Village; readings_queue.md). Same commit: it stays activated with its cost, the dummy as its effect, and the bot doesn't pay to activate an ability that does nothing (`dummy_abilities.test.ts`). Census: 5 changed.
- "This spell can't be countered." (Dovin's Veto; readings_queue.md) was a spell effect on an instant, running on resolution, and on permanents (Carnage Tyrant and 50 more) a static that worked only on the battlefield. 47f80ac: a static ability that works on the stack (CR 113.6g). `test_gap_batch.py`. Census: 52 changed, all that line. Enforcement of BE_COUNTERED is still the engine's gap (rules).
- "Every basic land type" added no types (Dryad of the Ilysian Grove, Nylea's Presence, Prismatic Omen; readings_queue.md): same commit, all five. "Every creature type" is unread rather than adding nothing. Census: 3 changed.
- **Engine: every "enters tapped unless / if ..." land always entered tapped** (new, found checking Mystic Sanctuary from readings_queue.md). `applySelfEntryReplacements` (replacement.ts) walked into the CONDITIONAL around "enters tapped" and tapped without asking its condition. 116 read cards, among them most played dual lands (Sulfur Falls, Dragonskull Summit, Glacial Fortress, Woodland Cemetery, the other check lands and similar cycles). e2bce20: only the branch whose condition holds as it enters. `audit_triage_parser_real.test.ts` "Mystic Sanctuary" (tapped with no Islands, no trigger; untapped with three, its "enters untapped" trigger goes on the stack). The parser had read the card right.
- **"This spell costs {X} less to cast, where X is ..." cost full price** (The Great Henge, readings_queue.md; also both Ghaltas, Metalwork Colossus, Earthquake Dragon, the devotion spells, 19 cards). `{X}` has mana value 0, so the reduction became 0 before "where X is" could fill it in. 91575eb: the reduction is -X, bound to the definition. `test_gap_batch.py`; engine `audit_triage_parser_real.test.ts` "The Great Henge" (2 less beside a Grizzly Bears). Census: 19 changed, all this line.
- **"Create a tapped Treasure / Powerstone token" made untapped tokens** (new, found checking a census gain). The noun reader kept "tapped" as a filter word and nothing gave it to the token. 91575eb: `enters_tapped`. Census: 42 changed, all tapped tokens.
- **The 15 Nov snapshot's new keywords and ability words weren't registered** (3 failing `test_keywords` tests, weblab.md). 88e6a7a: ability words registered (10 "Seek out" cards now read); Halflingcycling as typecycling; Affinitycycling, Beam me up and Empower Jace declared by name only, their rules text not yet read.
- **"If a creature dying causes a triggered ability ... to trigger, that ability triggers an additional time" doubled the wrong triggers** (Panharmonicon from readings_queue.md; Teysa Karlov, Yarok, Drivnod, Gandalf the White, Wulfgar and 6 more). The cause's filter was read but its participle skipped, so Teysa also doubled a creature's *entering* triggers, and Panharmonicon a creature's attack or death triggers. Now the event is read ("entering", "dying", "attacking", "entering or leaving the battlefield", "becoming the target of a spell or ability", "dealing combat damage to a player") and checked by both engines (triggers.ts, cr603_triggers.py). Any other participle is unread: Wayta ("being dealt damage") loses that ability; the card was already partly unread. `test_gap_batch.py`; engine "Teysa Karlov" (Soul Warden triggers once, Blood Artist twice; fails without the engine change). Census: 12 changed, 0 gained or lost, one ability fewer read (Wayta). **Rules session:** Felix Five-Boots' cause ("a creature you control dealing combat damage") is matched against the event's subject, which for a damage event is the recipient, so Felix never adds a trigger; worth a look.
- **Julian Bashir's "mana value X or less ..., where X is its power" compared each card with its own power** (web agent's question, readings_queue.md). "Its" was the affected object, which in a target filter is the candidate card. 0047f5f: in a filter, "its" in the definition is the source. `test_gap_batch.py`. Census: 1 changed.
- **"You may cast that card" cast it for free** (Ragavan, readings_queue.md; also Yawgmoth's Will, Gaea's Will, Yawgmoth's Agenda, Zask, Demilich, Chandra, Torch of Defiance, Nivix and 11 more). The keyword-action table expands "cast" to the free-cast opcode. 89cb727: without "without paying its mana cost" it's a paid cast (play-from-zone, lands excluded). Free casts are unchanged. "Cast this spell only during ..." (Delirium, Seedtime) read as the spell casting itself; now unread. `test_gap_batch.py`. Census: 19 abilities changed, all paid casts; 2 abilities now unread; 0 cards gained or lost.
- **Engine: "that player" / "they" in an object filter matches nothing** (found checking Ragavan's exile). "The top card of that player's library", "creatures target player controls", "each player sacrifices all permanents they control" read as owner/controller SPECIFIC with no player, and neither engine binds it at resolution or target selection. Checked on a board: All Is Dust leaves an opponent's Grizzly Bears; How to Start a Riot pumps nothing. 110 fully read cards, listed in `audit/unbound_that_player.md` (Living End, All Is Dust, Chaos Warp, Mistblade Shinobi, Ragavan, Balefire Dragon, Windborn Muse ...). **For the rules session:** bind it to the instruction's players, else the player chosen earlier in the resolution, else the trigger event's player; targeting needs the same. The parser reads these consistently, so I've not unread them; say if you'd rather they were unread until this is done.
- **The Theros gods' "this isn't a creature" was unread** (play-weighted top-1000 cluster: Purphoros, Heliod, Thassa, Xenagos and 18 more). e08b81f: "<this> isn't a <card type>" removes the type in layer 4 under the ability's devotion condition, which already read. Census: +16 cards (top 1,000 +2, top 5,000 +14), 0 lost, 0 changed; six gods with another unread line stay partly read. Engine test: Purphoros isn't a creature at devotion 1, is at 5. Also the read-back of added/removed types printed the type flag as a number ("is also 0"); it now names them, and the four golden-set readings that pinned the old text (Dryad of the Ilysian Grove, Roaming Throne, Urborg, Yavimaya) are refreshed: wording only.
- **"Creatures target player controls ..." had no player target** (the rules session, rules.md 28 Nov: Primeval Light, How to Start a Riot). The noun reader turns "target player controls" into a controller with no player, and nothing put the target on the instruction. 140eef5: the instruction targets the player (or opponent). 40 cards (Ajani Vengeant's -7, River's Rebuke, Overwhelming Forces, Tempest Caller, Mass Diminish, the Commands ...), each checked to have the wording. `test_gap_batch.py`. The readings lock's diff is exactly these 40.
- **Living Death's "each player ... then sacrifices ... then puts" read as yours** (the rules session, rules.md 28 Nov; also Living End, Scrap Mastery). The exile clause read "Each player" and dropped it, so the next verb had no subject to inherit and became "you sacrifice", and the returned creatures entered under the caster's control. 7ce7522: the exile keeps its player; "then puts all cards they exiled this way onto the battlefield" after "each player" enters them under their owners' control. Avatar of Growth and Field of Ruin's searched lands now enter under each searcher's control too. "Target player exiles all ... from their graveyard" (Tombfire, Mudhole) targets the player. Induced Amnesia ("target player exiles their hand, then draws that many") read the draw as yours; now unread. Engine test: Living Death, each player gets their own creature back. Lock: these 8 cards.
- **Colour-limited mana abilities: tracked, not changed** (the auditor's choice (a), 28 Nov: Exotic Orchard, Fellwar Stone, Reflecting Pool, Chrome Mox, Mox Amber, Bloom Tender and 15 more). The mana stays any colour, an overstatement that changes no game; a `mana-colour-limit` dummy beside it carries what limits it (`keywords[0]`: could-produce, could-produce-type, colours-among, exiled-card, one-of-each-colour-among; `targets`: the permanents that decide it) for the rules session to switch on. b17c95f. `test_dummies.py`. Lock: these 21 cards, read state unchanged. `engine/status/dummy_backlog.md` is the shared backlog now (`python -m mtgfish.tools.dummy_report --run --write`).
- **"Choose the target, then branch" (decided yes, 28 Nov): Explosive Growth and 19 more read.** "Target creature gets +2/+2. If this spell was kicked, that creature gets +5/+5 instead" folded "that creature" into a branch where nothing had been chosen, so it stayed unread. 811a41a: the CONDITIONAL holds the one target (`is_targeted`, the first effect's filter, no schema change: the fields existed); both branches act on it (`same_target`); and both engines' CONDITIONAL executor takes the slot as it resolves and makes the target "that creature" for the condition (resolve.ts, resolve.py; CR 601.2c, 608.2c). A replacement with a target of its own (Tear Asunder) stays unread. Engine test: Explosive Growth, +2/+2 unkicked, +5/+5 kicked, one target. Lock: +20 read (Electrostatic Bolt, Elder Cathar, Final Flourish, Might of Murasa, Galvanize, Vicious Offering ...), 0 lost.
- **New dummy `protection-chosen-colour`** (the dummy loop): "<target> gains protection from the color of your choice [until end of turn]" (Mother of Runes, Gods Willing, Benevolent Bodyguard, Alseid of Life's Bounty and 22 more) was unread. 923ecb6: a dummy carrying the target (`targets`, `is_targeted`) and `duration`; the engine needs to ask the colour on resolution and grant protection. Lock: +26 read, 2 partial cards changed, 0 lost. Giver of Runes ("from colorless or from the color of your choice") stays unread.
- **Land auras that add "an additional one mana" were unread** (Utopia Sprawl, top 1,000; Fertile Ground, Dawn's Reflection, Verdant Haven and 6 more). The any-colour mana reader had no subject ("its controller adds") and no "additional"; and "enchanted Forest" (a subtype as the enchanted noun) didn't read. 5973aa5. Radiant Lotus's "Target player adds three mana of the chosen color ..." reads now, with the player targeted; "the chosen color" reads as any colour there, as it already does elsewhere (an overstatement). Lock: +10 read, 6 partial cards changed (the Genju cycle's "enchanted Plains"), 0 lost.
- **Extra combat phases added the wrong phase** (found while looking at the extra-combat cluster: Hellkite Charger, Aggravated Assault, Seize the Day, Aurelia, Éomer, Breath of Fury and 7 more). The extra-phase effect carried the *number* of phases in `amount`, which both engines read as *which* phase: "an additional combat phase" (1) added a precombat main phase, and "combat followed by main" (2) only a combat. b615cf2: one EXTRA_PHASE per phase, its amount the phase, listed last first (the engine runs the newest extra phase first); "there are two additional combat phases" reads too. Engine test: Aggravated Assault, a combat then a main phase. Lock: these 13 cards, read state unchanged.
- **F66, Gemstone Caverns left a card in two zones** (rules): `beginGameOnBattlefield` walked a stale hand snapshot, so a Leyline the Caverns exiled could also begin on the battlefield. fbeae2b: skip cards no longer live in the hand. Test: `dummies_real.test.ts` "F66".
- **F67, untap during others' untap steps obeyed "doesn't untap during your untap step"** (rules): Mana Vault and Grim Monolith stayed tapped under Unwinding Clock or Seedborn Muse. 02829a9: only "doesn't untap" stops it. Test: `dummies_real.test.ts` "F67" (Mana Vault, Unwinding Clock).
- **F72, the bot skipped implemented dummies** (rules): `SimpleAgent.doesNothing` treated every DUMMY as doing nothing, so it never activated Mistrise Village, Archway of Innovation or Mother of Runes. 251b79e: one in `IMPLEMENTED_DUMMIES` counts. Test: `dummy_abilities.test.ts`.
- **F73, conditional activation-cost reductions never applied** (rules): the reader scanned only top-level effects, so Esquire of the King, Starport Security, Hylda's Crown of Winter and Kami of Jealous Thirst kept their full cost; Kami's "{4}{B} less" would have left the {B}; and every channel activation logged "not executed". Fix: walk CONDITIONAL and SEQUENCE nodes, applying a branch when its condition holds; a reduction whose words name coloured mana comes off as mana; the dummy is silent at resolution. Test: `dummies_real.test.ts` "F73" (Esquire with and without a legend; Kami after three draws). Baru's amount-less "{X} less" is still skipped (no amount from the parser).
- **F74, Pyromancer's Goggles and Primal Wellspring copied nothing once the spell was countered** (rules): the copy trigger named the spell by id, and a countered spell is no longer live. Fix: the rider's COPY_SPELL carries `copy-from-last-known-information`, and the executor then copies the spell as it last existed on the stack (the rulings: the copy is still created). Test: `mana_spent_trigger_real.test.ts` "F74" (Bolt countered in response; the copy deals 3); fails without the fix.
- **F69, Path of Ancestry's "shares a creature type with your commander"** (rules): counted every subtype of the commander (a planeswalker's too) and ignored changeling. Fix: creature types are a creature's or kindred card's subtypes (CR 205.3d); changeling on the commander or the spell is every creature type (CR 702.73a). Test: `mana_spent_trigger_real.test.ts` "F69" (Universal Automaton against Kenrith). **Two wider gaps found, not fixed:** (1) the subtype registry (`typeline.ts installRegistry`) is never installed from the catalog, so `creatureTypesOf` knows only "Time Lord"; combat_damage_record.ts and replacement.ts rely on it. (2) Changeling isn't applied in the layers, so a changeling creature matches only its printed types in filters and "shares a type" checks.
- **F68, a targeted CONDITIONAL overwrote "it"** (rules): its target replaced `resolution.remembered` for the rest of the resolution, so an earlier "it" was lost. Fix: the target is "it" for the conditional's own condition and branch; afterwards an earlier "it" comes back unless the branch acted on something new (with no earlier "it" the target stays, as before). Test: `f68_remembered.test.ts`.
- **COUNTER_SPELL honours `effect.zone`** (rules; the engine half of the grammar proposal "countered this way, exile it instead", Force of Negation and 15 more): a countered spell goes to `effect.zone` when the parser gives one (exile; the library, on top unless the keywords say "bottom", Memory Lapse), else the graveyard as before; abilities still cease to exist. Test: `counter_destination.test.ts` (hand-built IR until the parser emits the zone).
- **Creature types were unknown to the engine** (rules; found with F69): the subtype registry is never installed from a catalog, so `creatureTypesOf` knew only "Time Lord", and amplify (CR 702.38a) and "combat damage by a creature sharing a type" never matched. Fix: on a creature or kindred card, every subtype not of another card type is a creature type (CR 205.3d); the 59 artifact, enchantment, land, spell and battle subtypes are a generated constant (`non_creature_subtypes.ts`, from Scryfall's catalogs). Test: `typeline.test.ts` (Bear; Equipment Lizard; a planeswalker has none). Changeling in the layers is still not applied.
- **Changeling wasn't applied** (rules; found with F69): a changeling object matched only its printed subtypes. Fix: `hasSubtype` (and the filter matcher, "of the chosen type" included) counts changeling as every subtype that isn't another card type's (CR 702.73a), in every zone; the non-creature subtypes now include planeswalker types (158 in all, generated). Test: `changeling_real.test.ts` (Universal Automaton is an Elf and a Goblin, not Equipment or a Forest). 20 of the user's games: no errors, no slower.
- **"Under its owner's control" was dropped: blinked opponents' creatures came back to the caster** (found authoring Malakir Rebirth). The phrase was consumed as "the default", but both engines put a permanent under the resolving ability's controller unless `under_owners_control` is set. c7ea1da: the phrase sets it (Flicker, Ephemerate, Detention Sphere, Journey to Nowhere, Worldgorger Dragon and the other blinks and returns; 147 cards, 9 of them newly read). Engine test: Flicker on an opponent's Grizzly Bears returns it to them. Also "if it's your main phase" (your turn, a main phase) and "an additional combat phase after this phase followed by ..." read. Malakir Rebirth authored (the second authored card): "Choose target creature ... that creature gains" has no reader; engine test, the creature that dies comes back tapped. Morbid ("if a creature died this turn") is not read: the engines' death tally counts any permanent, lands included, so reading it would be an overstatement; for the rules session, a creature-only death tally.
- **F70 and F71 fixed** (the auditor's review). F70, Benthic Explorers: "any type that land could produce" limited by every land; a "that <noun> could produce" back-reference now leaves the ability unread. F71, Utopia Sprawl: "an additional one mana of the chosen color" missed the chosen-colour reader (the "one" after "additional") and the any-colour reader took it as any colour; now the chosen colour (Shimmerwilds Growth, Throne of Eldraine too), and the any-colour reader refuses "of the chosen color" (Radiant Lotus unread rather than any colour). 29a22ee. Lock: these 5 cards.
- **Living weapon and dethrone were also offered as graveyard activations** (rules; my own slip in d1d-era commit "Built: keyword-living-weapon ... keyword-dethrone"): a text substitution meant for `IMPLEMENTED_DUMMIES` also added both kinds to `GRAVEYARD_KEYWORDS` (eternalize/embalm), so Nettlecyst or Treasonous Ogre in a graveyard could be "activated" for a token copy. Their own triggers worked, which is why their tests passed. Fixed with harmonize; regression test in `living_weapon_dethrone_real.test.ts` (no ability offered from the graveyard).
- **F75, impending applied to any Impending permanent with a time counter** (rules): `applyImpending` and the end-step tick now require `alternativeCostPaid === "Impending"` (CR 702.176a). Test: `impending_real.test.ts` "F75" (counters on a normally cast Overlord: still a creature, no tick).
- **Emblems' triggered abilities never triggered** (rules; found building create-emblem): `createEmblem` put `functions_in: command` on the ability, but triggers read it from the trigger condition (default: battlefield). Now on the trigger too. Test: `emblem_real.test.ts` (Chandra, Torch of Defiance's emblem triggers on a cast).
- **F78, "<player> exiles the top N cards of their library" exiled the source** (rules): EXILE with `players`, `amount`, `from_zone: LIBRARY` and no `targets` fell back to the resolving source, so Ulamog, the Ceaseless Hunger exiled itself as it attacked (also Oona, Thought Harvester, Fathom Feeder, Knacksaw Clique, Ornate Kanzashi, Malboro, Dimensional Infiltrator). Fix (TS): that shape exiles each such player's top N, remembered for "the exiled cards" (CR 406.3). Test: `exile_top_of_library_real.test.ts` (fails before: Ulamog exiled; passes: 20 of the defender's cards exiled, Ulamog stays). **Python has the same fault, confirmed by reading: `_objects` returns the source when `targets is None` (resolve.py), so Ulamog exiles itself there too. Not changed: Python is frozen by the user's standing rule; the user decides whether to lift it.**
- **Auditor check (15 Nov, on 0f7f7a9):** engine 875 tests and typecheck green; audit_findings and audit_triage_real 46/46. I read the F28 tests (Cyclonic Rift overloaded: the opponent's nonland permanents to hand; mine and their lands stay; cast normally, only its target) and the karoo tests (Coral Atoll stays by returning an untapped Island; with none, it's sacrificed). Both assert the rule. Accepted.
- F81 (Dandân's "can't attack unless defending player controls an Island" was checked against any opponent, CR 508.1c): this commit, `engine/test/rules/static_rules_real.test.ts` "per defending player". Unlock review: 208 user and 200 bench games, 0 digests differ.
- F85 (rules half: "becomes / is a [type]" added types; CR 205.1a replaces them): this commit, `engine/test/rules/set_types_real.test.ts`. ADD_TYPE/SET_TYPE with `rule: "replaces-types"`; the parser half (building it) is open.
- F91 (cast-only-restriction: "your/an opponent's upkeep", "your end step", "your declare attackers step" ignored whose turn; an attack on your planeswalker counted as attacking you, CR 508.6): this commit, `engine/test/rules/cast_only_real.test.ts`.
- MOVE_ZONE "shuffle" with an empty zone (auditor NOTE, 12 Dec): "shuffle your graveyard into your library" now shuffles the named players' libraries even when nothing moves (CR 701.24a, Elixir of Immortality ruling): this commit, `engine/test/rules/shuffle_zone_real.test.ts` (Feldon's Cane).
- Per-player values (auditor gap, 12 Dec): "each opponent loses half their life, rounded up" used the largest life among them; a player-scoped value whose players are the effect's own (or that player) is now read for each affected player: this commit, `engine/test/rules/per_player_value.test.ts`. The parser/mesh can now build LIFE_TOTAL/POISON for "their".
- F93 (Monstrosity X with X = 0 put one +1/+1 counter; CR 701.37a gives none and it still becomes monstrous): this commit, `engine/test/rules/monstrosity_zero.test.ts`. ADAPT unchanged (N >= 1).
- F95 (the Python "working" count took a partly built kind as working for every wording): this commit. `engine/status/partial_kinds.json` (written by `python -m mtgfish.tools.partial_kinds --write`) lists each partial kind's wordings and whether the engine reads them; `dummies.is_working` takes the placeholder text and consults it; `engine/test/rules/partial_kinds.test.ts` keeps the file in step with UNDERSTOOD; `tests/parser/test_dummies.py` covers the Python side.
- F96 (extra-tokens-instead: a replacement that only applies to another one's extra tokens was skipped; CR 616.1f): this commit, `engine/test/rules/extra_tokens_real.test.ts` "Worldwalker Helm then adds a Map".
- F97 (a giver entering at the same time as another permanent gave it counters; CR 614.12): this commit, `engine/test/rules/others_enter_counters_real.test.ts` "Renata returned by Living Death".
- F99 (Revoker didn't stop mana abilities used to pay), F100 (Meddling Mage read the card name, not the face cast), F101 (a token Blightsteel went to the graveyard): this commit, `engine/test/rules/statics_19dec_real.test.ts` "F99-F101".
- F102 (a layer-1 copy of a leveler had every band unfiltered): this commit, `engine/test/rules/level_bands_real.test.ts` "F102: a copy of a leveler (Clone copying Student of Warfare)".
- F104 (Isshin didn't double "whenever you attack" triggers): this commit, `engine/test/rules/additional_trigger_real.test.ts` "F104". Also: activation conditions on mana abilities were ignored when paying (Mox Opal, Spire of Industry); fixed in manaOptions, same commit.

## Browser engine behind a flag (2026-11-15): PR #40, shared branch @ 33c224f, merged as 75d856b

- The site plays in the browser only with `?engine=browser`; everyone else is unchanged.
- Checks:
  - Python 3364 passed;
  - the Docker image was built and run locally;
  - in headless Chromium with the flag, 40 bench games ran in 35 s, Results drew and the upload returned 201;
  - the bundle's engine build equals the server's.
- The image build first failed: the Dockerfile didn't copy `webapp/engine-build.mjs`, fixed in 33c224f.
- Open: the runaway banner's wording for token swarms (web); card art in browser replays; the sandbox on TS.
- F37 engine half (a spell's "pay X life" read X as 0): 85b2113, `audit_triage_parser_real.test.ts` "cast with X = 3" (now a plain test).

## Live-test fixes (2026-11-15): PR #41, shared branch @ 45be114, merged as f9ceda4

- Contents:
  - F65 (hang);
  - browser runs always finish, and Stop works;
  - Archidekt import keeps "Tokens"-labelled cards;
  - pasted Archidekt exports read [Commander];
  - loop detection; the work budget;
  - card-reading fixes.
- Checks:
  - Python 3372 passed; engine 936; webapp 43;
  - the Docker image was built and run;
  - in headless Chromium, the user's four decks played 120 games in 82 s with no hangs (an earlier image: 300 in 226 s);
  - the rules session ran the user's decks for 1,000 games in Node: no crash, timeout or runaway.

## Cut lab and Recs restored (2026-11-15): PR #42, shared branch @ de87b25, merged as 20cc89e

- Contents: Cut lab and Recs (the port of PR #28); the sandbox on TS, slice 1.
- Checks on 9217363:
  - Python 3391 passed; Docker image built;
  - in headless Chromium, the Cut lab ran a 105-card Kilo list end to end, and the Recs tab rendered.
- On de87b25 the image rebuild hit Docker Hub's 429. The only code change since is a 7-line guard in recs.js, reviewed.
- Recs' live EDHREC and Scryfall calls were not testable here.

## The user's urgent list done (2026-11-15): PR #43, shared branch @ 71c36ea, merged as 4faff6c

- Contents:
  - History names browser runs with their win rate;
  - Replay card art and the card window (text and reading);
  - reports: card, step, a generic one on every page, the reporter's status, and the admin review page (`MTGFISH_ADMIN_EMAILS` / `MTGFISH_ADMIN_DISCORD_IDS`).
- Checks:
  - Python 3415 passed; engine 943; webapp 44;
  - Docker image built (base images from mirror.gcr.io, because of Docker Hub 429s);
  - in headless Chromium: a browser run uploaded; Replay loaded and requested art; "Report this reading" present; step and generic reports stored (201).
- Unbound "that player" / "they" in object filters (audit/unbound_that_player.md): 17bf183, `engine/test/rules/that_player_real.test.ts` (All Is Dust, Stronghold Discipline, Acidic Soil, Ragavan's exile, Throat Slitter's target). Bound to the player an instruction is carried out for, else the one chosen earlier in the resolution, else the trigger event's player; trigger targets and their legality use the event's player. Not engine-fixable, for the parser: Primeval Light and How to Start a Riot read with no "target player" at all (the IR names no player, so there is nothing to bind); Living Death's "then sacrifices all creatures they control" lost its "each player" (players: you).

## New set, dummies, readings lock (2026-11-28): PR #44, shared branch @ ded34bb, merged as e8e093a

- Contents:
  - the Scryfall snapshot of 15 Nov (709 new cards);
  - dummy abilities, with three carried out by the engine;
  - the readings lock; authored readings; golden readings (285);
  - the 'that player' binding;
  - the incremental board (check mode: zero differences).
- Checks:
  - Python 3758 passed; engine 972; webapp 44;
  - Docker built on 0f96c02 (39,293 cards);
  - in headless Chromium, 120 games of the user's decks in 56 s; Replay and reports OK.
- The first pytest run errored on sqlite: xdist workers rebuilt the local card DB for the new snapshot at once. It passed after one rebuild.
- The CR drift check was not run (magic.wizards.com is blocked).

## Auditor's review of the 28 Nov batch (after PR #44; not yet merged to main)

The full reports are in `audit/dummy_audit_28nov/`: the dummy audit, the parser review and the batch spot check. The Gemstone Caverns repro is `caverns.test.ts.txt`, renamed so Vitest doesn't run it.

| # | Sev | Owner | Finding |
|---|---|---|---|
| F66 | **BLOCK** | rules | **Gemstone Caverns can leave a card in two zones.** `beginGameOnBattlefield` walks a stale snapshot of the hand. Caverns exiles the last card; if that card is a Leyline, the stale object is also put onto the battlefield (dummies.ts:137-153; the guard at :139 never fires because moveObject keeps the old object). Fix: skip `!isLive(card) \|\| card.zone !== Zone.HAND`. Reproduced. |
| F67 | **BLOCK** | rules | **Untap during each other player's untap step ignores the "doesn't untap" act wrongly.** dummies.ts:90 checks `UNTAP_DURING_UNTAP_STEP`, which the parser emits for "doesn't untap during *your* untap step". Mana Vault, Grim Monolith and the like stay tapped under Seedborn Muse or Unwinding Clock in other players' untap steps, which the rulings say they untap in. Fix: keep only the `Act.UNTAP` check. Reproduced. |
| F68 | WARN | rules | **A targeted CONDITIONAL overwrites `resolution.remembered`** for every targeted conditional, not only the new "target, then branch" shape, so an earlier "it" can be lost. |
| F69 | WARN | rules | **Path of Ancestry's "shares a creature type with your commander"** counts every subtype of the commander and ignores changeling (dummies.ts:338). |
| F70 | WARN | parser | **Benthic Explorers:** "that land could produce" is read as every land (`_note_mana_limit`), and the engine carries it out, so the card offers every colour. |
| F71 | WARN | parser | **Utopia Sprawl** (and probably other "chosen colour" land auras) adds any colour, not the chosen one, while marked fully read. |
| F72 | WARN | rules + AI | **The bot never activates abilities made only of implemented dummies** (`SimpleAgent.doesNothing` ignores `IMPLEMENTED_DUMMIES`): Mistrise Village, Archway of Innovation, Mother of Runes and others are never used. |
| F73 | WARN | rules | **activation-cost-change scans only top-level effects,** so conditional reductions (Esquire of the King, Starport Security and others) never apply. Kami of Jealous Thirst's "{4}{B} less" reads as 5 generic. Every channel activation logs a spurious "unimplemented" entry. |
| F74 | WARN | rules | **Pyromancer's Goggles and Primal Wellspring** copy by exact spell id, so no copy is made if the spell is countered in response. The rulings say the copy is still created. |

Smaller items, in the reports:
- the rider-undo splice;
- `manaAdded` reading every player's pool;
- payment ignoring spend riders;
- Field of Ruin's zone path;
- Bloodthirster's "untap it";
- rule-number fixes: mana empties under CR 500.5, and spend riders are CR 106.6 and 106.6a.

Checked and right:
- the batch spot check: 24 of 30 cards right, 4 flagged partial;
- all 20 target-then-branch cards, Living Death, the colour limits (except Benthic Explorers), protection-chosen-colour and the extra combats;
- mana-not-lost.

- 1 Dec (parser): "As long as" readers: paired (soulbond pair body), monstrous, renowned, "enchanted permanent is a <type>". 53 cards newly read (2 in the top 5,000). Declined on purpose: "if this <source> is a <type>, it ..." (the "it" referent problem; Figure of Destiny stays partial, with a test). Soulbond statics are parsed but inert until `keyword-soulbond` is implemented.
- 1 Dec (parser, second batch): "you may have X <verb>" as OPTIONAL over the plain sentence; 83 cards newly read (8 in the top 5,000). Unsure, for checking: Portent's "look at the top three cards of target player's library" (players = the library's owner).
- 1 Dec (parser, third batch): authored drafts reviewed: Victimize, Mana Drain, Idol of Oblivion, Sylvan Library, Animate Dead in the store; Myriad Landscape, Arcane Denial, Windfall held until the placeholder gate; Urza's Saga held (KNOWN: "mana cost {0} or {1}" read as mana value, admits no-cost and {X} artifacts).
- 4 Dec (parser, batch 1): combat-on-your-turn outlines no longer approximate (197); spell subtypes registered (CR 205.3k); "historic" read. 96 cards newly read, no read card changed.
- 4 Dec (parser, batch 2): Urza lands, "If X, instead ...", "played a land this turn". Misread fixed: list qualifiers pooled across Oxford-comma lists (Banishing Slash, Boseiju) and dropped when repeated (Nahiri). 15 newly read; 6 read cards changed, all checked.
- 4 Dec (parser, batch 3): monarch effect read; emblems as named kind `create-emblem` with their abilities. 42 newly read, no read card changed. Stopped at the usage cap.

## Auditor's review of the 4 Dec batch

Rules: myriad, encore, plot, impending, champion, compleated (de47ab0..72790e8). Parser: approximate triggers (7979064), "if ..., instead", one of each and per-item list qualifiers (d248806). At 72790e8, engine 1,055 tests, web app 44 and full pytest (3,858) pass, and tsc is clean; at d248806 they pass again (pytest 3,864). Working cards went from 18,152 to 18,333; fully read went from 18,385 to 18,496.

| # | Sev | Owner | Finding |
|---|---|---|---|
| F75 | NOTE | rules | **Impending ignores whether its cost was paid** once the card is on the battlefield. `applyImpending` (layers.ts) and `putImpendingTriggers` (dummies.ts) act on any Impending permanent with a time counter. CR 702.176a only applies while "this permanent's impending cost was paid", so an Overlord cast normally that later gets time counters from another effect wrongly stops being a creature. This is rare; the fix is to key both off `alternativeCostPaid === "Impending"`. |

Checked and right:
- plot's "without paying its mana cost", which skips only the mana cost (legality.ts, CR 118.5);
- myriad's defender choice;
- compleated: two fewer loyalty per Phyrexian symbol paid with life.

## Auditor's review of the 9 Dec parser batches

Parser: 119bad1 (pile check keeps outlines; "as long as you control your commander"; "this Equipment is attached to"), 64c3cd3 (until this <type> leaves; "can't be blocked by <filter>"; may-choose-not-to-untap), 46de9e2 (the static-it refusal keeps an `unread-static-it` outline). Python suite at 7c73138: 3,877 passed, 1 skipped, 5 xfailed.

| # | Sev | Owner | Finding |
|---|---|---|---|
| F76 | NOTE | parser | **46de9e2 raises "parsed" (+73), not "read".** The 72 "'it' names nothing" abilities keep an outline whose whole body is one `unread-static-it` placeholder. It is safe (never runs), but it is not progress on the mesh's goal, which counts only abilities with real instructions read. Liesa's "exile it instead" still needs the replacement's "it" bound to the dying creature. |
| F77 | NOTE | ui | **`explain_ability` drops or garbles some readings that are right in the IR.** Questing Beast shows "can't be blocked by." with no filter, although the engine test shows the power filter works. Grasp of Fate shows "the number of None times", although the count is the number of opponents: a COUNT over each opponent with no object filter. |
| F78 | MAJOR | rules | **"<player> exiles the top N cards of their library" may exile the source.** Reported by the parser agent (5cbf390, engine/status/parser.md). The shape is EXILE with `players`, `amount`, `from_zone: LIBRARY` and no `targets`. `objectsOf` (resolve.ts, about line 385) falls back to the resolving source when `targets` is null; that much is verified here. The agent reports that no executor branch handles the shape first. Eight cards read and counted working use it: Ulamog, the Ceaseless Hunger; Oona, Queen of the Fae; Thought Harvester; Fathom Feeder; Knacksaw Clique; Ornate Kanzashi; Malboro; Dimensional Infiltrator. Needs an engine test (Ulamog attacks: twenty cards from the defending player's library, not Ulamog). |

Checked and right:
- Banishing Light and Oblivion Ring read and working (exile until this leaves; the return on leaving);
- Sneaky Homunculus's filter on both blocking and being blocked;
- the census diffs in the commit messages; no fully read card changed.

The 04:30 check-in failed to fire ("access denied"), so this review was done at 13:40 instead. Its one-shot trigger had rescheduled itself for 10 Dec 04:30, and is now disabled.

Then 5cbf390 (13:48): "target player searches ..., then shuffles and puts that card on top" (Varragoth), the third-person search steps (Fertilid, Fertilid's Favor), and "target player searches" keeping its target. Field of Ruin's basics now go onto the battlefield, a correction to a read card, as the audit's zone-path note asked. Checked: the readings of Field of Ruin, Varragoth and Fertilid; tests/parser/test_gap_batch.py (124 passed); the census diff (fully read +3, working +3). Left refused, with reasons: searching an opponent's library (Praetor's Grasp, Bribery; the search effect has no separate library owner) and F78's shape.

## Auditor's review of the 9 Dec afternoon rules batch

8456e4c (F78, TypeScript engine), then builds: keyword-devour, keyword-backup (the 4 Dec work, now pushed), keyword-sunburst, keyword-training, keyword-for-mirrodin, keyword-graft, keyword-partner-with and keyword-recover.

- **F78 is fixed in the TypeScript engine.** Before the null-target fallback, the EXILE executor now takes the top N of each named player's library (`library[0]` is the top, as the draw code has it). Ulamog's test passes: 20 cards from the defending player, and Ulamog stays. **The Python engine has the same fallback (23da63c). It is frozen, so the agent left it; that is your decision.**
- **Engine suite: 1,076 passed** (1,064 this morning).
- **Checked working on real cards:** Etched Oracle, Plaxcaster Frogling, Alphinaud Leveilleur, Icefall, Mycoloth and Ulamog. Hopeful Initiate, Archpriest of Shadows and Bladehold War-Whip are working in the built ability; another of their abilities is still unread.

## Auditor's review of the 9 Dec afternoon parser batch

5ba721e and 0abd98c: "take an extra turn after this one" read as EXTRA_TURN, and seven named whole-ability kinds. The kinds are prepared, can-be-your-commander, attack-only-if-defender-controls, self-exile-instead-of-graveyard, max-one-blocker, must-be-blocked-if-able and cast-only-during-declare-attackers. A static refused by the "it" check takes a named kind when its words match one. 110 cards newly read (census: fully read 18,697 → 18,807; working 18,543 → 18,564).

Checked and right:
- each new kind's patterns are anchored, full-sentence matches, with a needs line and a CR section ("prepared" has none yet; it is a new mechanic);
- tests/parser/test_gap_batch.py: 130 passed;
- every kind came from the top of prototypes/bricks/reports/whole_body.tsv, and the mesh now uses named kinds wherever a placeholder's words match one.

## Auditor's review of the 9 Dec evening batches (window until 23:00)

**Rules, 006b96a.** It builds four of the parser's new named kinds: max-one-blocker, self-exile-instead-of-graveyard, cast-only-during-declare-attackers and can-be-your-commander. All four are read where they apply, through a new `hasPlaceholder` (combat, `moveObject`, castability, and nothing at resolution).

Checked and right:
- **The exile replacement reads the object's current characteristics.** So it applies only while Luminous Phantom's back face is up, as CR 711 has it. Its test checks that the front face still goes to the graveyard.
- **Tears of Rage** is castable in the declare attackers step and not in a main phase (test).
- **The unlock review:** 208 user games and 200 bench games are identical.

| # | Severity | Area | Finding |
|---|---|---|---|
| F79 | NOTE | rules | **max-one-blocker keeps the first blocker declared.** The defender doesn't choose a legal block (CR 509.1b). This is the same simplification menace already uses. It matters only when two blockers are declared on Hungering Hydra and the AI would rather keep the second. |
| F80 | NOTE | rules | **can-be-your-commander is a no-op in play.** That is right, but the engine checks no deck's commanders at all, so "working" here means only that play is unaffected. Deck legality is checked nowhere in the TypeScript engine. |
| F81 | MINOR | rules | **Dandân (c2370b4) checks only that some opponent controls an Island, not the player it attacks.** CR 508.1c makes the restriction per defending player. In a multiplayer game it can attack an opponent with no Island while another opponent has one. The code comment says so. The fix is to filter the legal defenders in the attack declaration, not to answer yes or no for the creature as a whole. The kind is also read back from the placeholder's text with a regex at run time, which works for "an Island" / "a Swamp" but is fragile. |

Then 3cccf04 (prepared, CR 722.3a) and 1973aa0 (must-be-blocked-if-able, CR 509.1c). The "prepared" kind matches only "this (creature) enters/becomes prepared." It is anchored, so Codie's "each creature you control becomes prepared" stays an unread placeholder rather than preparing only Codie. The checked "it becomes prepared" cards (Woodwork Prodigy, Encouraging Aviator) all mean the card itself. "Must be blocked if able" is added as a block requirement on the attacker, beside the existing ones.

**Parser, 4e90f1f and 493482a.** These read "target attacking or blocking creature" (an any_of of attacking and blocking), make "doesn't untap during its controller's next untap step" the named kind doesnt-untap-next-untap-step (CR 502.3), and make "at end of combat" a delayed trigger on the end of combat step (CR 511.1). 157 cards newly read (census: fully read 18,807 → 18,964).

Checked and right:
- **The untap kind is never the permanent "doesn't untap" lock.** The agent left it unflagged because it is a drawback on your own lands (Rhonas's Last Stand) and a bonus on an opponent's creatures.
- **"At end of combat" is refused in the two unsafe cases.** One is a body with its own target (Silent Assassin: the target is chosen on activation, not when the trigger fires). The other is a body pointing back at "it" with nothing remembered (Clockwork Dragon). Tests cover both.
- **The any_of change is safe.** A type word after alternatives of qualifiers only now qualifies them whole, with "historic" kept apart. The readings lock shows no read card changed.

Then 4c85045, gravestorm (CR 702.69a): copies for each DIES event this turn across all players. In this engine that is every move from the battlefield to a graveyard, tokens included, as the rule counts them. It shares the copy-trigger code with storm.

Both sessions stopped on time: the rules session at 22:25 and the parser session at 22:32. Evening totals: all seven of the parser's afternoon named kinds are now built, plus gravestorm; engine suite 1,086 passed.

## Auditor's review of the 11 Dec batches (window 18:22–21:22)

**Rules, a2b56b1: doesnt-untap-next-untap-step (Frost Breath), CR 502.3.** The resolving DUMMY marks each object it names that is on the battlefield. In the untap step, the active player's permanents with the mark lose it, and a tapped one stays tapped. The agent quoted CR 502.3: "Normally, all of a player's permanents untap, but effects can keep one or more of a player's permanents from untapping."

Checked against the CR and right:
- **The mark is used up by the controller's next untap step whether or not the permanent is tapped then.** The effect lasts only for that step, so it can't carry over to a later one.
- **A permanent that leaves the battlefield loses the mark.** `moveObject` makes a new object (CR 400.7), and new objects start unmarked.
- **Only the active player's permanents are read.** So the step used is the controller's.
- **The departure is stated.** "Your next untap step" is read as the controller's; the two differ only after a change of control.
- **Unlock review:** 208 user games and 200 bench games, no digest changed.

| # | Severity | Area | Finding |
|---|---|---|---|
| F82 | NOTE | rules | **A frozen permanent that is phased out during its controller's untap step keeps the mark.** CR 502.1 has phasing happen before untapping. The engine's `permanents()` skips phased-out objects, so that untap step passes without using the mark, and the permanent stays tapped one step later than the card says. This needs phasing and a freeze on the same permanent, which is very rare in Commander. |

**Rules, 9cf859b: F81 fixed.** Dandân's "can't attack unless defending player controls an Island" is now checked for each proposed defender in `attackIsPermitted`. That defender comes from `resolveDefender`: the player attacked, a planeswalker's controller, or a battle's protector. CR 508.5 and 508.5a say this is "the defending player", decided per attacking creature. The three-player test attacks the player without an Island (refused) and the player with one (allowed). I checked the code against CR 508.1c, 508.5 and 508.5a and it is right. The kind is still read from the placeholder's text with a regex (F81's second note); that's fine for every card printed with it.

**Rules, 72c155c: keyword-soulbond (Tandem Lookout), CR 702.95.** It builds both triggered abilities soulbond stands for. One is the creature's own "when this enters", put only if another unpaired creature is there. The other is each unpaired soulbond creature's "whenever another creature you control enters", aimed at the creature that entered. On resolution, `pair` checks CR 702.95c and the intervening "if" again (CR 603.4): both are still creatures on the battlefield under that player's control, and neither is paired. `isStillPaired` ends a pair on any CR 702.95e event (control change, stops being a creature, leaves). The test covers the pair's granted draw trigger as well as the pairing.

Checked against CR 702.95a–e: right. There are two stated departures, both harmless when goldfishing: the "you may" is always taken, and the engine picks the partner for the creature's own trigger (greatest power).

**Evolve (keyword-evolve), CR 702.100, reviewed while waiting.** The intervening "if" is checked when the trigger fires and again when it resolves. Each instance triggers separately (702.100d), and only creatures are compared (702.100c). The code is right. One approximation: on resolution, a newcomer that has since left the battlefield is compared with its present characteristics, not its last-known ones. That matters only when the newcomer was pumped and then died in response.

**Parser, dfa5777: ten family kinds, and "if this creature was kicked, it enters with N counters" read for real.** The kinds are becomes-creature-until-end-of-turn (613.1d), cast-only-restriction (601.3), deck-construction-only (100.2a), as-enters-choose (614.12), control-enchanted (613.1b), exchange-control (701.12), next-time-this-turn (615.7), lure (509.1c), vote (701.38) and empower (Alchemy). 261 cards newly read. Census: fully read 18,964 → 19,225, working 18,736 → 18,846. The readings lock shows no read card changed.

Checked and right:
- **Every pattern is anchored and whole.** Each has a needs line, and each CR section is the right one.
- **Lure takes only the creature itself, "it", or the enchanted or equipped creature.**
- **cast-only-restriction leaves out the declare-attackers kind built on 9 Dec.**

| # | Severity | Area | Finding |
|---|---|---|---|
| F83 | MINOR | parser | **becomes-creature-until-end-of-turn makes "until end of turn" optional in both places, so permanent animations fall under it.** Ride the Shoopuf ("This enchantment becomes a 7/7 Beast creature in addition to its other types"), Soulstone Sanctuary and Lurking Evil would be built as until-end-of-turn animations. Fix: require the duration, either leading or trailing. |
| F84 | NOTE | parser | **Two kinds name what is already readable, and engine-working.** "You control enchanted creature" is the old parser's static "gain control of enchanted creature", which the engine applies in layer 2 (`applyControl`, CR 613.1b). "As this enters, choose a card name / a basic land type" is CHOOSE_QUALITY, and the engine records the name (`chosenName`). The mesh reads all of these since this evening (5cf954b, 8f82ef9). As kinds they are read but not working until a rules build. As readings they work now. |

**Auditor's own checks while building the mesh (19:05–19:15).** Both are older code, met while reading new cards.

| # | Severity | Area | Finding |
|---|---|---|---|
| F85 | MINOR | parser + rules | **"Becomes a [type]" and "is a [type]" add the new types; CR 205.1a says they replace the old ones.** The parser's `becomes-type` builds ADD_TYPE, which `addingTypes` adds to the type line. CR 205.1a: a new card type replaces the existing card types, and new subtypes replace the existing subtypes of the same kind. Two examples: Kenrith's Transformation ("is a green Elk creature") leaves an enchanted artifact creature still an artifact and still a Construct, and Frogify and Turn to Frog leave a Bear a Bear Frog. The exceptions are in CR 205.1b: "in addition to its other types", "still a [type]", "artifact creature". In goldfishing this matters for typal counts and for artifact or enchantment removal. The builder's docstring cites 205.1b for the opposite rule. The fix needs both agents. The rules agent needs an effect that sets the subtypes of one kind and the card types: the existing SET_TYPE clears every subtype and keeps the card types, so it is not that effect. The parser then needs to build it for "becomes/is a X" when there is no 205.1b phrase. |
| F86 | NOTE | rules | **A cost to block is checked without the attacker.** `blockCost` (combat_costs.ts) calls `restrictionApplies(..., Act.BLOCK, { obj })` with no counterpart. A block restriction that names which attackers it covers would therefore never be charged. Hipparion's "can't block creatures with power 3 or greater unless you pay {1}" is the only card with this shape. Nothing builds it today: the mesh leaves that "unless" a hole (834011f). CR 509.1d makes the cost depend on the block, which includes the attacker. Fix it only if the parser ever reads this shape. |

## Auditor's review of the 12 Dec batches (window 13:19 UTC to midnight)

**Parser, 6e71d4b: F83 and F84 fixed, and the hand-attack kind added.**

Checked and right:
- **F83:** becomes-creature-until-end-of-turn now needs "until end of turn", either leading or trailing. Ride the Shoopuf's permanent animation goes back to partial, and the test pins that.
- **F84, control auras:** "You control enchanted X" is GAIN_CONTROL with the enchanted-permanent filter (`has_attached.source_only`). That is the static layer-2 control change, CR 613.1b.
- **F84, choices:** "Choose a (nonland) card name / basic land type" is CHOOSE_QUALITY, with the narrowing as a second keyword.
- **choose-discard-from-hand (Duress, Thoughtseize, Inquisition of Kozilek):** CR 701.9b is the right section, since another player chooses the discarded card. The mana-value tail is read only when it parses whole.
- **Census:** fully read 19,225 → 19,265, working 18,846 → 18,973.

| # | Severity | Area | Finding |
|---|---|---|---|
| F87 | NOTE | rules (when built) | **The hand-attack kind's filter doesn't say whose hand it is.** Its `targets` is a hand-zone filter with no owner. The hand comes from the sentence before, "Target player reveals their hand", and the building must discard from that target player's hand (the ability's player target). Any other hand would be wrong. The ability's controller makes the choice, from the cards matching the filter (CR 701.9b). If no card matches, nothing is discarded. |

**Rules, b4bad71 (F85, rules half) and fda5a7d (choose-discard-from-hand, lure, deck-construction-only): right.**

- **F85, `settingTypes` (typeline.ts), layer 4.** The given card types replace the old ones, and instant/sorcery are kept (CR 205.1a). A subtype is dropped when a new subtype of its own kind replaces it. It is also dropped when no card type it goes with is left ("subtypes correlated with that card type will remain if they are also the subtypes of a card type the object currently has"). Supertypes are kept, as the CR leaves them.
  - With no card types given, only subtypes are set, so Turn to Frog makes an artifact creature Frog (Turn to Frog ruling).
  - Kenrith's Transformation on an Ornithopter gives an Elk creature, with the artifact type and Thopter gone (its ruling).
  - The 205.1b phrases ("in addition to its other types", "still a") stay plain ADD_TYPE.
  - F85's parser half is open: the builder must set `rule: "replaces-types"`.
- **choose-discard-from-hand.** The hand is the player's who was just revealed to, or else the spell's one targeted player. The ability's controller picks among the cards matching the filter, and nothing is discarded when none match. This is CR 701.9b and closes **F87**.
- **lure.** "All creatures able to block it do so" is one block requirement per possible blocker, with the maximum obeyed (CR 509.1c). An Aura's or Equipment's "enchanted / equipped creature" puts it on the creature it is attached to.
- **deck-construction-only (Rat Colony).** This is a deck-construction rule (CR 100.2a), so nothing happens in play.

| # | Severity | Area | Finding |
|---|---|---|---|
| F88 | MAJOR | parser | **"the number of cards in their hand / graveyard / library" counts every player's.** The count's filter keeps the zone but drops "their": owner ANY, controller ANY. "They control" becomes controller SPECIFIC, which the engine binds player by player (`readsThatPlayer` / `asThatPlayer`); "their hand" gets nothing, so `find()` walks every player's hand. In a four-player game, Sword of War and Peace's "damage to that player equal to the number of cards in their hand" counts all four hands. Black Vise, Iron Maiden, Viseling and Stormbreath Dragon's monstrous trigger do the same, and Keening Stone mills by every graveyard. 29 of the 121 cards with the wording read this way (auditor's scan of `parse_card`, 12 Dec 17:55 UTC). Fix: "their / that player's / its owner's [zone]" in a count should set owner SPECIFIC, as "they control" sets controller SPECIFIC. Then the per-player amount reads the right player, and for one targeted player it is the bound player. |

**Auditor's scan, 18:15 UTC: two more parser misreadings, plus one engine check that passed.**

| # | Severity | Area | Finding |
|---|---|---|---|
| F89 | MINOR | parser | **"Double the power of X" doubles the toughness too.** The `double-pt` clause (clauses.py `_double_pt`) accepts "the power of" and "the power and toughness of" alike, and always sets `amount2` to TOUGHNESS of the affected object. CR 701.10b: doubling a creature's power gives it +X/+0. Read this way: Unleash Fury, Mightform Harmonizer, God-Eternal Rhonas, Double Trouble and Thrakkus the Butcher. Rhonas's ETB therefore also doubles the toughness of each other creature you control. Fix: leave `amount2` at its default (+0) when only "the power of" was accepted. |
| F90 | MAJOR | parser | **"any number of target X" is read untargeted.** `_peek_targeted` (nouns.py) skips "up / to / another / other / each / of / all / any" before looking for "target", but not "number". In "any number of target creatures", "number" stops the look-ahead, so `is_targeted` is False. 36 cards read this way, and none of the "any number of target" cards is read targeted. Among them: Phyrexian Purge, Consign to Dust, Harness by Force, Kiora's Dismissal, Scapegoat, Brago, Mindbreak Trap, Verdurous Gearhulk, Blessings of Nature, Deepglow Skate, Gravepurge, Cauldron of Souls and Divine Resilience. Untargeted, they ignore hexproof, shroud, protection and ward (CR 115.1, 702.11b, 702.18a, 702.16b, 702.21a), set off no "becomes the target" triggers (heroic, valiant), and still resolve when every target has become illegal (CR 608.2b). Fix: skip "number" when it follows "any" in `_peek_targeted`. The filter already reads "any number of" as `up_to` with no count. |

Checked and right (engine): a resolving "gets +X/+0, where X is its power" is not locked (`lockedAmounts` skips values read per affected object). It is read at the effect's own place in timestamp order, so it doesn't feed back into itself (power 4, 4, 4 across recomputes on a 2/2). A +1/+1 counter added later gives 5 rather than 6, so X stays the power at resolution (CR 608.2h, 701.10b). Scratch vitest, not kept.

**Rules, f9517cc (cast-only-restriction): right in structure, with one fix needed.** `castRestrictionOf` reads the words after "cast this spell only" as alternatives joined by "or", each a run of known phrases, and anything else keeps the card inactive (CR 601.3, 307.5). The combat-order phrases match the Step order (before/after blockers are declared, before the combat damage step, before/after combat), with the postcombat main phase placed between end of combat and the end step. Illusory Angel's "another spell this turn" reads the caster's CAST_SPELL count before the cast. Checked and right.

| # | Severity | Area | Finding |
|---|---|---|---|
| F91 | MINOR | rules | **Two problems in the cast-only phrase table.** (1) Whose turn is dropped in three phrases. "during your upkeep / an opponent's upkeep", "during your end step" and "during your declare attackers step" test only the step, not the active player. So Necrologia ("during your end step") can be cast in any player's end step, Festival ("during an opponent's upkeep") in your own upkeep too, and Camouflage ("during your declare attackers step") when you're the one attacked. (2) "you've been attacked this step" / "a creature is attacking you" (`attackedPlayer`) reads `combat.attacking`, which holds the defending player even when the attack is on that player's planeswalker or battle. CR 508.6: a player "has attacked [a player]" only by declaring creatures attacking that player, and is "attacking [a player]" only with a creature attacking that player. So Heavy Fog and its 14 siblings can be cast when only your planeswalker was attacked. Fix: test the active player in those three phrases, and leave out attackers listed in `attackingPermanent`. For "attacked", count only attackers declared this step (CR 508.4: put onto the battlefield attacking is not "attacked"), including those since removed from combat. |

**Parser, cf330b4 (127 family kinds, group untap locks, shuffle graveyard, ability-noun honesty): right.**

- **Group untap locks.** "Creatures with flying don't untap during their controllers' untap steps" (Energy Storm, Choke) is a standing RESTRICTION on UNTAP_DURING_UNTAP_STEP over the group (CR 502.3). A back-reference ("those creatures") without "next" is still not read. "During their next untap step" goes to the one-turn kind.
- **"Shuffle your graveyard into your library" / "each player shuffles their graveyard into their library".** MOVE_ZONE from graveyard to library with "shuffle", the owner YOU or ANY, so each card goes to its owner's library (CR 701.24a). Targeted or referred players are not read here.
- **Ability nouns.** "Activated or triggered ability" is any ability. A lone "activated", "triggered", "loyalty" or "mana" is no longer dropped (Stifle used to counter triggered abilities too), so those cards go back to partial, as noted at 17:30.
- **Family kinds.** These are named placeholders, applied only to abilities the grammar doesn't read, and kept inactive in the engine until built. A sample of 45 kinds over the top 12,000 cards (67 kinds seen, 422 abilities) named the right mechanic and CR section each time: Mizzix (spell-cost-reduction), Feasting Hobbit (blocker-filter-restriction), Felothar (assigns-damage-by-toughness, CR 510.1c), Pathrazer (min-blockers), Winter Orb (untap-limit), Nyxbloom Ancient (mana-production-multiplied), Biorhythm (life-total-becomes), and so on. The census rose from 19,265 to 20,051 fully read and from 18,973 to 19,035 working. The gap between the two is the family kinds, which are read but not yet built.

| # | Severity | Area | Finding |
|---|---|---|---|
| F92 | NOTE | rules | **"Shuffle your graveyard into your library" with an empty graveyard shuffles nothing.** MOVE_ZONE's "shuffle" (resolve.ts) shuffles only the libraries a card went into. The instruction shuffles the named player's library even when their graveyard is empty (Elixir of Immortality ruling). This matters after library manipulation, such as Brainstorm followed by Timetwister. Fix: for a graveyard-wide move with "shuffle", shuffle each named player's library. |

**Rules, ca82bad (next-time-this-turn, Circle of Protection) and 37cfca4 (keyword-ripple): right.**

- **next-time-this-turn.** The source is chosen as the effect resolves (CR 609.7a). The shield prevents the next instance of damage from that source to you, of any size, and is then used up (CR 615.8). Its filter keeps the colour or type, so damage from a source that no longer matches isn't prevented and doesn't use the shield up (CR 609.7b, 615.9). Redirects, "any target" and "of the chosen color" stay inactive. NOTE: the choice is offered among the opponents' matching permanents and spells only. CR 609.7a also allows your own sources, objects that something on the stack refers to, and face-up objects in the command zone. And a permanent spell chosen on the stack should carry the shield to the permanent it becomes; the shield names the spell's id. Both are rare in play.
- **keyword-ripple.** The top N cards are revealed (or all, with fewer than N). Any with the spell's name, as it last existed, may be cast free, and the rest go to the bottom. Each instance triggers on its own (CR 702.60a–b). A free cast that fails also goes to the bottom (`moveObject` puts a card on the bottom of a library by default). The documented departure, casting from exile rather than from the library, matters only to "cast from your library" checks, which no ripple card meets.

**Rules, 3ae2b86: closes F91.** "During your upkeep / declare attackers step / end step" now checks that the caster is the active player, and "during an opponent's upkeep" that they aren't. `attackedPlayer` leaves out attackers in `attackingPermanent`, including one whose planeswalker has left combat (CR 506.4c), so an attack on your planeswalker or battle isn't an attack on you (CR 508.6). Documented departure: a creature put onto the battlefield attacking still counts as attacking you "this step" (CR 508.4). Right.

**Rules, f95379d: closes F92.** A whole-zone MOVE_ZONE with "shuffle" now also shuffles the libraries of the players its filter names: you, your opponents, or each player still in the game for a bare "their graveyard / hand". That covers an empty graveyard (CR 701.24a; Elixir of Immortality ruling). ANY is 0, so the each-player branch is reached only by an unnarrowed filter. The commit message says a narrowed filter shuffles only the libraries cards went into. The code is wider than that: a YOU or OPPONENT filter shuffles even when narrowed ("all creature cards from your graveyard"). That is also right, since the shuffle is an instruction to the player whether or not a card moves. Right.

| # | Severity | Area | Finding |
|---|---|---|---|
| F93 | NOTE | rules | **Monstrosity X with X = 0 puts one counter.** The MONSTROSITY and ADAPT executors (resolve.ts) take `Math.max(1, amount)`. CR 701.37a: "Monstrosity N" puts N counters, and with X = 0 the permanent gets none but still becomes monstrous (its "when this becomes monstrous" triggers see X = 0, CR 701.37c). Adapt N always has a printed N of 1 or more, so only monstrosity X is affected (Hydra Broodmaster, Polukranos). Fix: `Math.max(0, …)` for monstrosity. |

**Rules, 42776a2 (per-player values): right. This closes the playerValue gap sent at 17:30.** For DAMAGE to players, GAIN_LIFE and LOSE_LIFE, a life, hand-size, poison or energy value whose players are the effect's own players, or "that player", is now read for the one player being affected. So "each opponent loses half their life, rounded up" (Quietus Spike) takes each opponent's own half (CR 107.1a). A value naming other players ("your life total" in an effect on opponents) is left alone. NOTE: the match is on an identical filter, so a value that really is a total over the same group would be read per player, e.g. a hypothetical "each opponent loses life equal to the number of poison counters your opponents have". No card in the pool was found using that shape, so nothing to do now.

**Parser, fd7fcf6: closes F85 (parser half), F88, F89 and F90.** Checked on real cards:
- **F90:** Phyrexian Purge, Verdurous Gearhulk and Harness by Force are targeted. Divine Resilience and Kinetic Ooze go to partial on purpose, since their target sits behind a condition.
- **F89:** God-Eternal Rhonas and Unleash Fury's `amount2` is 0, so the double gives +X/+0 (CR 701.10b).
- **F88:** Sword of War and Peace's "the number of cards in their hand" has owner SPECIFIC, the damaged player; its "for each card in your hand" stays YOU.
- **F85:** Turn to Frog and Kenrith's Transformation carry `rule: "replaces-types"` (CR 205.1a), and "in addition to" / "still" stay plain ADD_TYPE (205.1b).

The census moved 20,051 → 20,058 fully read and 19,035 → 19,195 working (the latter includes the rules session's builds). Every finding logged this window (F85–F93) is closed except F93, which went to the rules agent at 22:50.

**Rules, 18c4f8c (WHILE_SOURCE_PERSISTS): right.** A continuous effect "for as long as this remains on the battlefield" ends as its source leaves (`moveObject`), and isn't registered if the source has already left by resolution (CR 611.2b: it "doesn't start and immediately stop again, and it doesn't last forever"). A source that returns is a new object, so the effect stays ended (CR 400.7). Phasing out isn't leaving, which is also right. "For as long as you control this" still needs a duration of its own, as the commit says (the mesh README's Kellogg note).

| # | Severity | Area | Finding |
|---|---|---|---|
| F94 | NOTE | parser | **The `switch-power-toughness` (10 cards) and `double-power-toughness` (5 cards) families can be read with effects the engine already runs.** Both are "not built" in `engine/status/dummy_backlog.md`. The mesh reads the same wordings as real effects: a switch is SWITCH_PT, which the engine applies in layer 7d (CR 613.4d). A double is MODIFY_PT "+X/+0 until end of turn, where X is its power", with X fixed as the effect resolves (CR 701.10b, 608.2h). A scratch engine check showed a doubled 2/2 stays at power 4 across recomputes. Twisted Image, Invert // Invent and Merfolk Thaumaturgist would then run instead of waiting on a build. Suggestion only: the family kinds are already correct placeholders. |

| # | Severity | Area | Finding |
|---|---|---|---|
| F95 | MINOR | tools (parser + rules) | **"Working" counts a kind as built by name, but three kinds are built for some wordings only.** The engine's `UNDERSTOOD` table (`engine/src/rules/dummies.ts`) keeps an ability inactive when its wording isn't read. That covers `becomes-creature-until-end-of-turn` (62 of 71 ability texts read), `cast-only-restriction` (56 of 65) and `next-time-this-turn` (18 of 69). The Python side (`ENGINE_IMPLEMENTED` in `mtgfish/parser/dummies.py`, used by the census, `dummy_report`, `explain` and the mesh's "working") checks the name only. So up to about 69 abilities count as working while the engine keeps them inactive: at most about 0.35% of the 19,820 "working" cards. The engine is right; only the count is high. The rules agent flagged this in its own report. Fix: have the engine write the ability texts it accepts per partial kind (a JSON list from a vitest run over the IR), and have `is_unread_placeholder` consult it for those three kinds. |

## 18 Dec

**Rules, 3cd1f2f: closes F95.** The engine now writes the ability texts it reads for each partly built kind (`engine/status/partial_kinds.json`, made by `engine/scripts/understood.ts`). `dummies.is_working` counts such a kind as working only for an accepted text, and a vitest keeps the file in step with `UNDERSTOOD`. The comparison is on the node's exact text, the same string the engine's check reads, so the two can't disagree. No engine behaviour changes. NOTE: when `engine/status/partial_kinds.json` is missing (an install without the engine folder), `_partial_kinds()` returns `{}`, so the three kinds count as fully working again. Only the count is affected.

**Rules, 8be7efb (extra-tokens-instead): right for one replacement; one gap with two (F96).** Peregrin Took, Chatterfang, Xorn and Worldwalker Helm add their extra tokens once each, and an opponent's tokens are untouched (CR 614.1a; 614.5, one opportunity each). Choosing the order by object id instead of letting the affected player choose (CR 616.1) is a stated judgement call. It gives a legal order whenever every replacement already applies to the original event.

| # | Severity | Area | Finding |
|---|---|---|---|
| F96 | MINOR | rules | **A replacement that only applies to another one's extra tokens is skipped.** Each permanent's extras are computed from the original event, and the extras don't chain. CR 616.1f: after one replacement is applied, the process repeats "taking into account only replacement or prevention effects that would now be applicable". Example: Peregrin Took and Worldwalker Helm, and you create a 1/1 creature token. Peregrin makes it "the token plus a Food". Food is an artifact token, so the Helm now applies and adds a Map. The engine gives token + Food, with no Map, which no legal order produces. Xorn needs a Treasure, and no accepted wording adds one, so today the case is only Peregrin (or another Food/artifact adder) plus the Helm. Fix: apply the extras in rounds; after each one, test the remaining replacements against the modified event and skip the ones already applied. "That many" (Chatterfang) then counts the tokens of the event as it stands when it applies. |

**Rules, 3e7cf53 (enters-with-counters, 16 of 49 wordings): right.** It covers a fixed count of a named counter, one for each colour of mana spent to cast it (none if it wasn't cast), one for each time it was kicked, "equal to the amount of mana spent", and "your choice of A or B". Putting the counters on in the enters hook, as sunburst does, rather than as part of the entering (CR 614.1c), changes nothing that can be seen. Counters a permanent enters with count as "put on" it (CR 122.6), so Hardened Scales-style replacements and "counters are put" triggers see them either way. And the hook runs before state-based actions, so a 0/0 Crystalline Crawler survives. NOTE: for "your choice of a [A] counter or a [B] counter" the first one named is always taken. That is always a legal choice, but not the player's (CR 608.2d); it belongs with the other agent-hook choices.

**Rules, 40ca017: closes F96.** Extra-token replacements now apply in rounds. Each round, the first permanent by object id that hasn't applied yet and that matches any group of the event as modified so far applies once, and its extras join the event (CR 616.1f; 614.5, once each). "That many" (Chatterfang) counts the whole event as it stands when it applies, as the card's "those tokens plus that many" reads. The recursive `createTokens` for the extras passes on every source that applied, so nothing applies twice. A permanent that never matched in the rounds can't match one extra alone, so the recursion adds nothing. "[artifact / creature / enchantment / land] tokens" now tests the card type, which was a subtype test before. That fixes the Helm case: a Food is an artifact by type, not by subtype. The test (Peregrin Took + Worldwalker Helm + a Soldier gives Soldier, Food and Map) is the one F96 asked for. Ordering by object id is still the stated judgement call (CR 616.1).

**Rules, a3b7234 (others-enter-with-additional-counters, 12 of 22 wordings): right for one permanent entering; one gap when the giver enters with it (F97).** The reader covers Renata ("each other creature you control"), Grumgully ("non-Human") and Bramblewood Paragon ("other Warrior creature"). Metallic Mimic is covered too, through its type chosen as it entered (CR 614.12a). The giver's controller has to be the newcomer's controller, and "other" excludes the giver itself. Counters added in the enters hook count as put on (CR 122.6), as for enters-with-counters. Conditions ("as long as an opponent lost life this turn") and counts ("for each") are left inactive, which is correct.

| # | Severity | Area | Finding |
|---|---|---|---|
| F97 | MINOR | rules | **A giver that enters at the same time as another permanent gives it counters.** `othersEnterWithCounters` runs from the enters-event hook (`collectTriggers` → `putHideawayTriggers`) and looks at every permanent its controller has at that moment. CR 614.12 decides which replacement effects modify how a permanent enters from "continuous effects that already exist", plus the permanent's own static abilities. A Renata returned by Living Death together with a creature card is not yet on the battlefield as that creature enters, so the creature gets no counter. The engine gives it one whenever the hook for the creature runs after Renata is on the battlefield. The same applies to two Metallic Mimics created at once. Fix: skip a giver that entered in the same event as `obj` (for example by its entered-at timestamp or event id), and test with Living Death + Renata + a creature card. |

**Parser, 0f23fc2 (trigger tails, F94, two-target exchange): right except "attacks alone" (F98).** "Attacks and isn't blocked" maps to ATTACKS_UNBLOCKED, which both engines emit once per unblocked attacker at declare blockers (CR 509.1h). A creature put onto the battlefield attacking never "attacked", so it's correctly left out. "Attacks while saddled" is an intervening if on IS_SADDLED. That's harmless: saddled lasts the turn and is checked again on resolution (CR 603.4). F94 is done as suggested. A switch is SWITCH_PT in layer 7d (CR 613.4d). A double is MODIFY_PT by POWER(of_affected) and TOUGHNESS, with X its power as the ability resolves (CR 701.10b); Grunn's "double its power and toughness" is covered too. "Exchange control of two target creatures" is one filter counting two, and the executor swaps them; if either becomes illegal, nothing is exchanged (CR 701.12a). NOTE: the commit and docstring cite 701.10 for the exchange. That's Double; exchange is 701.12.

| # | Severity | Area | Finding |
|---|---|---|---|
| F98 | MINOR | parser | **"Attacks alone" is checked again as the trigger resolves.** It's read as ATTACKS plus an intervening if "you control exactly one attacking creature" (CR 603.4), so it's re-checked on resolution. CR 506.5 defines attacking alone by the declaration ("the only creature declared as an attacker"), and creatures put onto the battlefield attacking afterwards don't change it. Example: Hero of Bladehold attacks alone with Squall, SeeD Mercenary ("Whenever a creature you control attacks alone, it gains double strike") out. If Hero's token trigger resolves first, two tokens are attacking, the re-check fails, and Squall's trigger is removed. Myriad, Brimaz and Geist of Saint Traft give the same case. Fix: check it when the event happens only (a trigger-event condition, like ATTACKS_UNBLOCKED's), not as an intervening if. 99 cards say "attacks alone", most of them exalted reminder text (exalted is its own keyword). |

**Rules, 375bcf6: closes F97.** Each permanent now records `game.eventBatch` as it enters (`enteredBatch`, set in `moveObject` and `createTokens`). A giver from the same batch as the newcomer gives nothing (CR 614.12, "continuous effects that already exist"), and the Living Death test fails without the fix. NOTE (the stated judgement call): entries one after another within one resolution share a batch. So a giver put onto the battlefield by an earlier instruction of the same spell gives nothing to a creature a later instruction puts there. By the CR it would, since the instructions happen in order (CR 608.2c). That case is rare.

**Rules, 62188c3 (spell-cost-increase, 14 of 36 wordings): right.** "This spell costs {M} more to cast for each target beyond the first" adds M per target past the first, in the total cost (CR 601.2f). By then the targets are chosen (601.2c) and X is announced (601.2b). Copies aren't cast, so they pay nothing. Only that sentence is read. Opponents' "spells that target this cost more", chosen names, Damping Sphere and Defense Grid stay inactive. A cast whose chosen targets make it unaffordable is rewound and counts as a pass. That's legal (CR 601.2h: the cost has to be paid to cast it), with no loop.

**Rules, ff8bf29 (spell-cost-increase: opponents' spells that target it): right.** "Spells your opponents cast that target this creature / a Merfolk you control / a creature or planeswalker you control cost {2} more" is added in the total cost (CR 601.2f, after targets, 601.2c). It's added once per permanent with the tax, however many of the spell's targets it names. Two Kopalas add {4}. Only permanents an opponent of the caster controls tax. In Commander every other player is an opponent. A target off the battlefield isn't a permanent you control, so it isn't taxed. Kopala's ability wording ("abilities your opponents activate that target ...") stays inactive. Parser 36d4998 fixes the 701.12 citation from the 0f23fc2 NOTE.

**End of the 18 Dec window (20:27–22:27 UTC).** On 3faecb2 the mesh reads 29,211 cards (90.7%) with named placeholders, up from 28,477 at the window's start. It's 4,507 (90.4%) of the top 5,000 and 962 (97.3%) of the top 1,000. Fully read is 20,212 (62.7%) and working 19,927 (61.8%). This window's findings: F95, F96 and F97 are fixed and checked. F98 (the parser's "attacks alone" is checked again on resolution, CR 506.5) stays open for the next window, because it needs a trigger-event condition in the format and in both engines. F94 is done (0f23fc2).

## 19 Dec window (01:40–04:00 UTC)

**Rules, 11c8201 (Blightsteel's shuffle, legend rule off, Torpor Orb, Meddling Mage, Pithing Needle): right except F99–F101.**
- *Torpor Orb, Hushwing Gryff.* Right. Only a creature's entering is checked, so a noncreature permanent entering still triggers abilities. The creature's characteristics are read on the battlefield after the event (CR 603.6a), so a land animated as it enters counts, and Gryff's own entering counts too. Every ability that event triggers is dropped, including other permanents' (Soul Warden) and delayed triggers. That matches the card: "don't cause abilities to trigger" covers delayed triggered abilities (CR 603.7). Replacements as it enters (counters, "as this enters") still apply.
- *Legend rule off.* Right. The exemption is applied per permanent before CR 704.5j groups them. Mirror Gallery's wording (no "you control") covers every player. The subtype wordings (Slivers, Spiders) match by subtype. Brothers Yamazaki is correctly rejected.
- *Pithing Needle.* Right. Mana abilities are excepted. Loyalty abilities, and abilities of cards in hand or graveyard (cycling, channel), are covered, because the check is in the activation listing for every source zone (CR 602.5).
- *Blightsteel, Darksteel, Progenitus, Nexus of Fate.* Right for cards (CR 614.1a). The replacement works from any zone, since `dummiesOf` reads the object's abilities wherever it is, and it reveals and shuffles. The Eldrazi titans' "when … is put into a graveyard from anywhere" is a trigger and correctly isn't in the kind.

| # | Severity | Area | Finding |
|----|----|----|----|
| F99 | MAJOR | rules | **Phyrexian Revoker doesn't stop mana abilities used to pay costs.** `activationForbiddenByChosenName` is checked only in `activatable` (legality.ts). Costs are paid through `manaOptions` (mana_host.ts), which lists every usable mana ability with no check of the chosen name. CR 602.5: a prohibited ability can't be activated. A mana ability is an activated ability (CR 605.1a), and Revoker's text, unlike Pithing Needle's, has no exception for them. Example: Revoker names Sol Ring, and the engine still taps Sol Ring for {C}{C} when it pays for a spell. Fix: skip the ability in `manaOptions` when `activationForbiddenByChosenName(game, obj, true)`, and test Revoker on Sol Ring, which is a common Commander play. The same gap applies to any existing prohibition of mana abilities that `manaOptions` doesn't ask `prohibited` about. |
| F100 | MINOR | rules | **Meddling Mage checks the card's name, not the name of the spell being cast.** `castForbiddenByChosenName(game, obj, …)` reads `characteristicsOf(game, obj).name`, though the loop already has the face's characteristics (`chars`). CR 601.3e: when only an alternative set of characteristics is considered for casting, those characteristics decide whether it can be cast. Examples: naming Bonecrusher Giant wrongly stops Stomp, and naming Stomp doesn't stop it. An MDFC's back face can't be named at all. Fix: test `chars.name`. |
| F101 | MINOR | rules | **A token copy of Blightsteel still dies.** The replacement requires `obj.card !== null`, so a token copy goes to the graveyard and "dies" triggers (Blood Artist) see it. CR 614.1a applies to the token too: it's shuffled into the library instead, where it ceases to exist (CR 111.8, 704.5d), and it never dies. Fix: drop the `obj.card` test, or send a token straight to non-existence without a graveyard event. |

**Rules, e5821d8: closes F99, F100 and F101; Blood Moon is right.**
- F99: `manaOptions` and `stillActivatable` now skip a source whose activations a chosen name forbids. Pithing Needle's "unless they're mana abilities" still lets mana through, and Revoker on Sol Ring is tested.
- F100: the face's name is checked, for alternative costs too, and Bonecrusher/Stomp is tested both ways.
- F101: the `obj.card` test is gone, so a token copy is shuffled in and doesn't die.
- Blood Moon (CR 305.7, layer 4): SET_TYPE with a basic land type removes only the land subtypes and the abilities from the rules text, and the land gets the basic type's intrinsic mana ability (CR 305.6). A Dryad Arbor stays a creature. Urborg's "each land is a Swamp" depends on Blood Moon, which removes the ability behind it (CR 613.8a), so the engine's dependency order applies Blood Moon first, because a static ability's source losing that ability counts.
- NOTE: CR 305.7 also ends copy effects on such a land, and the engine doesn't. That's rare.

**Parser, 67a7632 (trigger tails read whole): right.**
- "Becomes blocked by a creature" triggers once per blocker (CR 509.3d).
- "Deals combat damage to a player or planeswalker" is one trigger with two alternatives (CR 510.2).
- "For the first time each turn" is ordinal 1 per player and event kind.
- "A spell you don't own" is owner OPPONENT, which is the same check in a free-for-all.
- NOTE (stated in the commit): with trample over planeswalkers (CR 702.19c), damage dealt to a planeswalker and on to its controller is two events, so the trigger fires twice. CR 603.2c says it triggers once, since all of that combat damage is dealt at the same time (CR 510.2). It affects only the few cards with trample over planeswalkers.

**Rules, 58c580d (levelers, CR 711.2): right except F102.** The bands are worked out from the card's ability order and the object's level counters, before the layers. A band's abilities and base P/T then go through the layers as printed ones would. The stated judgement call (the base P/T is set before every layer, not in 7b with the leveler's timestamp) gives the same result in every case I could build: a later 7b effect still wins, and an earlier one (Humility) also takes the band's abilities away.

| # | Severity | Area | Finding |
|----|----|----|----|
| F102 | MINOR | rules | **A copy of a leveler has every band at once.** `withLevelBands` is applied to each object's printed characteristics in `computeOn`. A layer-1 copy (Clone copying Student of Warfare) takes `copiableCharacteristics(source)`, which is the printed card with every band unfiltered. So the Clone at level 0 has the level-7 band's double strike, and the base P/T of the printed card. CR 707.2: the copiable values include the level up ability and the bands, and CR 711.2a applies each band by the copy's own level counters. Fix: apply `withLevelBands(game, copier, …)` to the copied characteristics in the COPY_PERMANENT case, and test a Clone of Student of Warfare at levels 0 and 7. |

| # | Severity | Area | Finding |
|----|----|----|----|
| F103 | MAJOR | rules | **Blood Moon left a nonbasic land its old land types.** Fixed by the auditor in the same commit. `isLandType` (layers.ts) asked only the subtype registry. No engine entry point installs one; only test/rules/board.ts does. So with a basic land type, SET_TYPE removed no land subtypes. CR 305.7: a land whose subtype is set to a basic land type no longer has its old land types. Example: under Blood Moon, Breeding Pool stayed a Forest Island and got Mountain too, so it tapped for {G}, {U} or {R}. It should tap only for {R}. The same applied to Spreading Seas and to every other "is an Island" effect on such a land. Fix: the land types of CR 205.3i are known without the registry. Test: audit_blood_moon_real.test.ts (Dryad Arbor stays a creature and becomes a Mountain, not a Forest; with Urborg out first, Blood Moon still applies first, CR 613.8a). Engine: 1,167 passed, tsc clean. |

**Rules, 88aae20: closes F102.** In the COPY_PERMANENT case, the copied characteristics now go through `withLevelBands` with the copier's own level counters (CR 707.2, 711.2a). The Student of Warfare clone test is a 1/1 at level 0 and a 4/4 with double strike at level 7, and it fails without the fix.

**Rules, ff677f0 (players-cant-search-libraries): right.** Mindlock Orb's static, and Shadow of Doubt's "this turn" taken as the spell resolves: a search of a library finds nothing, and the rest of the instruction, the shuffle included, still happens (CR 101.2, 101.3). A countered Shadow of Doubt does nothing, which is right. Only the library part of a search is emptied, so "search your graveyard and/or library" still looks at the graveyard.

**Rules, 5ee3f17 (High Tide, Bubbling Muck): right.** "Until end of turn, whenever a player taps an Island for mana, that player adds an additional {U}" is a delayed triggered ability created as the spell resolves (CR 603.7). It's a mana ability (CR 605.1b) and resolves at once (CR 605.4a). The stated judgement call ("until end of turn" ends after the turn rather than at cleanup) changes nothing outside cleanup-step loops.

**Rules, f77f7d0 (exiled-name-cant-be-cast): right.** The names are those of the cards linked to the permanent in exile (CR 607.2a), and the permanent's controller isn't affected. The spell's name is the face being cast (CR 601.3e). So with Bonecrusher Giant exiled by Ixalan's Binding, Stomp can still be cast: outside the stack the card has only its creature name (CR 715.4).

**Parser, 9e9ec3a and ca1cd8e (mode upgrades on a single condition; "you descended this turn"; "exactly N life"): right.**
- "If <condition>, choose two instead" is checked as the modes are chosen (CR 700.2, 601.2b). Conditions with an "and" or "or" inside are refused, because the condition reader would take either half. A condition that doesn't end at the comma is refused too, so a partial read can't stand in for the whole condition.
- "You descended this turn" (CR 700.11): the engine emits DESCENDED to the owner of each permanent *card* put into a graveyard from anywhere, read from its printed type line. Tokens don't count, which matches "permanent card".
- "You have exactly 13 life" is LIFE EQ.
- ca1cd8e takes Depth Defiler's "if it was kicked" (asked from a cast trigger) back out until an engine is checked for it. That's the right call.

**Auditor, this window's parser commits** (each measured before and after on the cards it touches; each kind cites its rule and has tests in `tests/parser/test_families_m.py`):
- Mesh wordings: Spree mode costs (CR 702.172a) +15 strict, pawprint modes (700.2i) +5, "draw a card for each" +8.
- Family M kinds:
  - reveal-until (701.20a) +26.
  - Six kinds, +48: any-number-of-target-players (601.2c), return-self-attached (303.4f), exiled-name-cant-be-cast (601.3), counter-spell-that-targets (701.6a), lace-colour (105.3), change-target-of-spell (115.7).
  - Commander creatures have (903.3) and planeswalkers have a loyalty ability (606.3), +17.
  - Same-is-true-off-battlefield (611.3) and pay-any-number-of-times (118.1), +10.
- Token keywords (326e9fa, 5812442, and f875cd7's parent):
  - A token's keyword list now reads "with flying, vigilance and lifelink" and comma lists; 28 partial → read.
  - Argument keywords (crew 1, toxic 1, ward {2}, protection from red) keep their argument instead of a bare name.
  - A list joined by "or" ("deathtouch, hexproof, reach, or trample") is left unread, since `has_keyword` means every one of them.
  - NOTE for the parser: a plain "A or B" keyword pair, without a comma, is still read as both. That's older than this window.
- F103 (above), with the land types of CR 205.3i.

**Window summary.**
- Final run on f875cd7: strict reads are 29,379 (91.2%) of 32,220, up from 29,211 (90.7%); 169 cards were gained and 1 lost (Storrev, Devkarin Lich). The top 5,000 are at 4,552 (91.3%) and the top 1,000 at 965 (97.6%). Fully read (old parser) is 20,332, mesh fully read 22,340 and working 20,065. Counting outlines, 31,806 (98.7%).
- Findings this window: F99 (MAJOR), F100, F101 and F102 (MINOR) were found and closed by the rules session. F103 (MAJOR) was fixed by the auditor.
- Open:
  - two NOTEs: copy effects under Blood Moon, and the trample-over-planeswalkers double trigger;
  - the plain "A or B" keyword pair;
  - the seven end-of-combat "it" cards, queued by the parser in fe3cf7f.

## 19 Dec window (17:25–00:00 UTC)

**Rules, 0468125 (haste for {T} abilities; activate-as-though-haste; draw-count-limit): right.**
- `tapSick` (paying.ts) is CR 302.6 with the CR 702.10b exception. It's shared by the activation check, the {Q} payment and the mana planner. "As though those creatures had haste" (Shang-Chi, Thousand-Year Elixir) applies only to activation, which is right: it doesn't let the creature attack. "Other creatures" leaves out the giver.
- Spirit of the Labyrinth and Leovold (CR 101.2): a draw past the first this turn doesn't happen and isn't an attempt to draw from an empty library. Cards drawn before the permanent arrived count, which matches the rulings. Leovold's "each opponent" is relative to its controller.

**Rules, b512d0b (triggers-additional-time, CR 603.2d): right except F104.** One more trigger per such permanent its controller controls, so two Isshins make three. Delayed triggers are left alone, since they aren't a permanent's abilities. Veyran's cause is your instant or sorcery spell being cast.

| # | Severity | Area | Finding |
|----|----|----|----|
| F104 | MINOR | rules | **Isshin doesn't double "whenever you attack" triggers.** The cause predicate for "a creature attacking" matches only ATTACKS. The parser reads "whenever you attack" (and "whenever one or more creatures you control attack") as ATTACKERS_DECLARED, which creatures attacking also cause. The card's rulings, as I recall them, say such triggers are doubled; check them before building. Fix: also match ATTACKERS_DECLARED when the declared attackers include a creature. Test with Isshin and a "whenever you attack" card. |

**Rules, c368db2 (counter-placement-replacement): right, partly built as stated.** Innkeeper's Talent and Lae'zel act on the counters you put; Pir's "your team" is you in free-for-all, whoever puts the counters. The departure (counters on players aren't replaced) is stated, and the kind is read only for the three exact texts.

| # | Severity | Area | Finding |
|----|----|----|----|
| F105 | MAJOR | parser | **"During an opponent's turn" was read as "during your turn".** Fixed by the auditor in 8dcbb4b. `_only_during` (clauses.py) accepted "an opponent's turn" and built IS_YOUR_TURN. So "whenever you cast a spell during an opponent's turn" (Brineborn Cutthroat, Faerie Tauntings, The Watcher in the Water and 11 more) triggered only on your own turn. The flash payoffs did nothing when it mattered, and fired when it didn't. Fix: NOT(IS_YOUR_TURN), as `_during_tail` already had it. In the same commit, Lavinia's "Activate only during an opponent's turn" (CR 602.5b) was swallowed with no restriction; it's now the activation condition. The parser's 69897e3 now reads such trigger tails as an intervening if with the same polarity, which I checked on Brineborn Cutthroat, Wavebreak Hippocamp and Alela at b087003. |
| F106 | MINOR | parser | **"Partner with [a name with a comma]" lost the name.** Fixed by the auditor in 8dcbb4b. The keyword line was split at the comma, so 26 cards' line was refused, and Silvar's partner search looked for a card named "Trynn" (CR 702.124j). The name now runs to the end of the line. |

**Parser, 69897e3: right.**
- End-of-combat "it" is the source: CR 603.7e makes the delayed trigger's source the creature's.
- "With A or B" is any-of (CR 702.1).
- "Whenever you cast a spell from your graveyard / exile / hand" is refused (CR 601.2a). The spell is on the stack when the trigger is checked, so the old reading never fired: 11 read → partial, which is the honest call.

**Rules, 68c16b5 (graveyard-replacement, would-die-instead): right.**
- Leyline of the Void's "an opponent's graveyard" goes by the card's owner. Rest in Peace covers tokens.
- A creature exiled instead never dies, so "dies" triggers don't see it (CR 614.6, 700.4).
- With several replacements, the object's own goes first, then by id. CR 616.1 gives the affected object's controller the choice, so that's an acceptable fixed order.

**Rules, 8b4fc4a (spell-count-limit, damage-cant-be-prevented, mana-production-multiplied): right.**
- Arcane Laboratory counts spells cast before it arrived, which matches its rulings.
- Unpreventable damage goes through protection's prevention (CR 702.16e), and a shield isn't used up. CR 615.12 says exactly that: "Existing damage prevention shields won't be reduced".
- Mana Reflection and Nyxbloom apply only to abilities with {T} in the cost (`options.tapped`; CR 106.12), and two of them multiply (2 × 3 = 6).
- NOTE: in castable, the comment "Ixalan's Binding (CR 601.3)" moved onto the spell-limit line. Cosmetic.

**Rules, c52943d (lace-colour; F98 trigger_if; the CYCLED event number): right.**
- The lace cycle is a targeted SET_COLOR with no duration on a spell or permanent: CR 105.3 lets an effect change an object's colour, it's layer 5 (CR 613.1e), and a resolved spell's effect with no stated duration lasts indefinitely (CR 611.2a). The target filter takes stack and battlefield objects but not abilities, as "target spell or permanent" says.
- `trigger_if` is checked only as the event happens (CR 603.2), and the intervening if is still checked again on resolution (CR 603.4). "Attacks alone" (CR 506.5) belongs to the event, so that's the right split.
- Holding back the CYCLED event until the IR has the number is right: events.test.ts requires the two lists to agree.

**Parser, ff840ef (anchor-word-ability; blocked by a kind of creature; combat on each opponent's turn; "in a turn"; enters tapped or untapped): right.**
- A Siege's "• Khans - ..." line is linked to the as-enters choice (CR 607.2m). The engine switches off an ability holding an unbuilt placeholder (`isInactive` in dummies.ts), so the gate does keep the ability from running.
- Monastery Siege's Dragons cost increase was applied whichever word was chosen. It's now gated, so that wrong reading is gone, at the cost of one working ability.
- "At the beginning of combat on each opponent's turn" now names the turn's owner. That restores Web of Inertia, which my 8dcbb4b had cost.
- Amulet of Vigor's "enters tapped" is a property of how the permanent entered, which an enters trigger may check.
- 9705640, 21150e4 and bb88dc0 are merges and regenerated files.

**Auditor, this window (8c1cbc9, f75ee50, e15c084).**
- "At the beginning of combat on your turn, choose one -" now reads as CONDITIONAL(IS_YOUR_TURN)[CHOOSE_MODE], the shape the non-modal readings of that trigger already have. The engine's `modalEffect` walks children, so it still finds the modes.
- Mesh: Tiered mode lines are read with their cost as a placeholder (CR 702.183a). "Choose one that hasn't been chosen [this turn]" and "Each mode must target a different player" are read as the bare count, with the rider as a placeholder.
- becomes-creature-with-quoted-ability (CR 613.1d, 611.2c) is the man-lands, the Genju, Chimeric Mass and Iron Man Armor: 12 cards. The built becomes-creature-until-end-of-turn pattern stops at the period inside the quoted ability.
- damage-to-described-recipients (CR 120.3) covers Fireball, Earthquake, Hurricane, Char, Arc Trail, Hellrider and The Rack: 85 cards. Each was a whole-body unread dummy before, so no working damage is lost. It's the largest unbuilt kind I've added and a good one for the rules agent to build next.

**Rules, 0d5a513 (prevent-all-damage, the untargeted wordings): right.**
- Prevention is CR 615.1a. "This turn" spells (Divine Light, Safe Passage, Endure, Chameleon Blur) register an end-of-turn prevention as they resolve. "Creatures you control" is checked as the damage would be dealt, which is right: CR 611.2c fixes the affected set only for effects that change characteristics or control, and prevention does neither, so a creature that arrives later in the turn is covered too.
- The permanents (Mark of Asylum, Blessed Sanctuary, The Wanderer, Drogskol Reinforcements) are static prevention of noncombat damage. Crystal Barricade's "other creatures" leaves itself out, which matters because it's a creature.
- Targeted, chosen-source, conditional and blocking wordings stay unread: 9 of 46, as stated.

**Rules, f9bb6a7 (F104; activation conditions on mana abilities): right. F104 is closed.**
- Isshin now also doubles ATTACKERS_DECLARED triggers when at least one creature attacked, which matches its rulings (CR 603.2d).
- Mana abilities are activated abilities (CR 605.1a), so an "activate only ..." restriction (CR 602.5b) binds them too. The payment planner ignored it: Mox Opal paid with fewer than three artifacts, Spire of Industry without an artifact. Now it checks the condition, and that also covers Lavinia from F105. 123 of the 208 user games' digests differ, which is what you'd expect with Mox Opal and Spire of Industry in those decks.
- 14aaf5b and 5f2038a are regenerated files.

**Auditor, later this window (7faf108, 1657e2f, 80fd093, and the player-moves-own-objects commit).** I added seven more unbuilt kinds for instructions whose objects the grammar can't scope:
- counters-on-described-recipients (CR 122.1)
- create-described-tokens (CR 111.2)
- return-up-to-described (CR 115.1)
- attached-object-static (CR 613.1): the largest, about 250 Auras and Equipment
- destroy-up-to-described (CR 701.8a)
- move-described-target (CR 115.1)
- player-moves-own-objects (CR 701.21a)

Before each commit I compared the old parser's readings of every card that moved. Each replaced reading was a whole-body unread dummy or UNPARSED, so no working reading is lost, and the engine keeps those abilities switched off until a kind is built. Together they move about 400 cards from partial to read in the lock, none worse.

## 22-24 Dec window (from 14:57 UTC on 22 Dec)

**Rules, 97e73de and dd122ac (damage-to-described-recipients, 21 of 63 texts): right.**
- "Each creature without flying and each player" is one damage instruction, so all of it is dealt at once and each recipient once (CR 120.3, 608.2h). A creature planeswalker is matched once by "each creature without flying and each planeswalker".
- "Any other target" is a distinct target (CR 115.3). "That creature's controller" is read from the first instruction's target as last known (CR 608.2h), and an illegal sole target fizzles the spell (CR 608.2b).
- NOTE: "4 damage to any target and 2 damage to you" runs as two instructions one after the other, where the card deals both at once. No state-based action or trigger can come between them, so the only difference is two damage events in place of one.
- "Where X is ..." and divided wordings stay unread, which is right.

**Rules, c8f269c (copy-spell 7 of 15 wordings; create-token-copy 5 of 19): right.**
- "When you next cast ..., copy that spell" is a delayed trigger that fires once and only this turn (CR 603.7a-b), and it copies from last-known information if the spell has left the stack.
- New targets are offered only where the card says so (CR 707.10c). A copied permanent spell becomes a token (CR 707.10f).
- A token copy's exceptions (not legendary, haste, the end-step ability) go into its copiable values (CR 707.9a-b), so a copy of the token has them too.

**Auditor, 22 Dec.**
- c121262: two "stays unread" tests failed after the 19 Dec push, because Chandra's Ignition and Perilous Predicament are named placeholders now. The tests check `working`, which is what they guard.
- 1bac2dd (mesh): the longest run inside a sentence that is one registered kind is kept whole, so "you may <kind>" and "..., then <kind>" are no longer cut at the kind's own "and".

**Parser, 3277759 and 2b03854 (family N1, 35 kinds for zone moves): right.**
- Each `needs` line says who, what and when, and the cited rules fit: CR 401.7 for "Nth from the top", 607.2a and 607.2c for "exiled with this" and "created with this", 303.4f for an Aura put onto the battlefield, 701.24c-d for shuffling objects into a library.
- One duplicate: previous-effect-instead-if was effect-instead-if (639fb7a) under another name. The agent dropped it in 0ffe3ea, which adds 14 more kinds, also right (CR 610.3 "until", 603.7c the delayed return, 113.6m the zones, 401.4 the order on a library).

**Rules, a3c97ab (blocker-filter-restriction, 45 of 49 texts): right, with one guard added by the auditor.**
- "Can't be blocked except by A and/or B" forbids blockers that are neither (CR 509.1b). Dread Charge's restriction changes no characteristics, so it isn't locked to the creatures present when it resolves (CR 611.2c).
- F107 (MINOR, fixed): "creatures with greater power" compares with the restriction's source, so on an Aura or Equipment it would have compared with the wrong object. No printed card has that wording. The reader now refuses it.

**Rules, 6831237 (min-blockers, 10 of 10 texts): right.** The largest of menace's two and every restriction naming the attacker applies (CR 509.1b, 702.111b), and the CR 509.1c requirement search uses the same minimum.

**Auditor, 22 Dec (639fb7a and the mesh change after it).**
- 14 family M kinds for the most-played unread cards: the pacts, the chain spells, Mana Drain, Cabal Ritual, Scrap Trawler, Promise of Loyalty. All 79 replaced readings were unread dummies or unparsed.
- The mesh holds only the sentence that gets an ability refused, and keeps the rest. I read 80 of the 188 cards by eye. The first version counted "Activate only once each turn" beside an unread "Equip - Pay 3 life" as a reading, so it now needs a real instruction to survive.

**Rules, d2c1581 (block-additional-creatures, 28 of 29 texts): right.**
- CR 509.1a gives each blocker one attacker unless an effect allows more. The engine had been taking any number of attackers per blocker from an agent's proposal, so this also fixes ordinary blocks.
- Several "additional creature" permissions add up, and "any number" lifts the limit. The riders (a +1/+1 counter, each Equipment attached, being the monarch) are read as blockers are declared, which is when the permission matters.

**Rules, 1e03177 (max-attackers-blockers, 10 of 10 texts): right.**
- "No more than N creatures can attack / block each combat" restricts the whole declaration (CR 508.1c, 509.1b). Creatures that must attack are kept first (CR 508.1d). "Attack you" doesn't count attacks on your planeswalkers, which these cards don't mention.
- NOTE: with several defending players, the block cap is filled in player order, where CR 509.1 has them all declare at once. With caps that differ per defender, the creatures kept can obey fewer requirements than the maximum CR 508.1d asks for. Every declaration that results still obeys every restriction. Both are rare, and both are written down in rules.md.

**Rules, ef31e77 (maximum-hand-size-change, additional-land-plays, mana-doesnt-empty): right after one fix by the auditor.**
- F108 (fixed): hand-size effects applied set values first, then the changes. They change a game rule, so they apply in timestamp order (CR 613.11): Null Profusion after Minamo Scrollkeeper gives 2, before it gives 3. Both orders are now tested.
- Citation: unspent mana empties under CR 500.5 in this release. 500.4 is effects expiring as a step begins. Corrected in dummies.ts, pool.ts, turn.ts and the test; rules.md still says 500.4 in two places.
- Additional land plays (CR 305.2) are checked both when offering a land and when playing it. Kept colours are read as each step ends, for permanents and for The Last Agni Kai's turn-long effect.

**Parser, 3911257 (family N1, 16 more kinds): right.** CR 603.11 (reveal the first card drawn, with its linked trigger), 702.29c and 702.55c (cycled and haunted-creature triggers of instants and sorceries), 508.5 (who the defending player is), 608.2n and 608.3e (where a resolving spell goes) all fit their `needs` lines.

**Parser, 12c2e12 (a named body keeps its trigger or cost): right.**
- An ability whose trigger or cost read whole and whose body is one known kind now carries that kind, with the trigger kept: 477 cards from partial to read. Kinds the engine already builds are refused there, so no builder runs in a context it wasn't written for.
- NOTE: this makes a kind's readings depend on ENGINE_IMPLEMENTED. When a kind is built, its bodies under a trigger or cost go back to unread in the old parser until the builder covers them. Builders should check `activeAbilities` for the kind as a trigger's body, not only as a whole line.
- piles-choose-attackers (CR 508.1c) and pay-or-cant-attack-you (508.1d) fit their cards.

**Auditor, 22 Dec, second batch.**
- Two misreadings fixed in the parser, not held as placeholders. A title that opens with a keyword's name ("Fear Gas", "Echo of the Lost", "Sneak Attack") is a flavor word (CR 207.2d) and was read as the keyword: 20 cards. A sentence ending inside a quoted ability (`... with "This token can't block."`) was taken for a list of keywords, because Create, Destroy and Reveal are keyword actions: 13 cards, 11 of them now read whole.
- 13 kinds for keywords with a cost in words, a described quality or X (CR 702.6c, 702.11d, 702.16a, 702.19c, 702.24a, 702.41a, 702.44c, 702.54b, 702.62a, 702.119b, 702.167a, 719.3a, 508.1h).
- The mesh keeps an unreadable trigger condition as the placeholder and reads the body, also when the condition holds a list or the body says "that player". My first version was wrong in two ways, found by reading every hit: it swallowed an instruction into the condition (Shocker), and it held triggers that read, so that "that player" was bound to the wrong player (Laquatus's Champion). It now applies only to conditions the parser can't read, and never to a delayed trigger a spell creates (CR 603.7). Both are tested.

**Rules, 7dc83b4 (prevent-damage-if-would-be-dealt, 21 of 25 texts): right.** A static prevention effect applied to each damage event (CR 615.1a, 615.6), not a shield that runs out (615.7). "Half, rounded up" follows CR 107.1a. Against a second replacement the affected player picks the order (CR 616.1), and both orders are tested. The redirection groundwork checks that the new recipient is on the battlefield and still a creature, planeswalker or battle (CR 614.9).

**Rules, 58aeca3 (damage-redirect): right.** Redirection is a replacement effect that checks the new recipient as the damage would be dealt (CR 614.9), applies once per event (CR 614.5), and leaves the order against other replacements to the affected player (CR 616.1).

**Rules, 8dd5c16 (gain-control): right.**
- Control changes in layer 2 (CR 613.1b). A spell's set of objects is fixed as it resolves (CR 611.2c), "for as long as" ends the moment its condition fails (CR 611.2a-b), and the creature is summoning sick for its new controller (CR 302.6).
- It had to refuse "for as long as this Saga remains on the battlefield", because the parser had dropped the chapter number of such lines. That is F109 below, now fixed, so those wordings can be added.

**Rules, 9fb4e48: right.** NOTE: a granted "has first strike" is applied after a later "loses first strike", because the second pass over layer 6 ignores timestamps (CR 613.7). No pair of printed cards was found where it shows in a game.

**Rules, c623426 (attack-as-though-no-defender, 22 of 27 texts): right.** The permission lifts CR 702.3b only and is read as attackers are declared (CR 508.1a). "Modified" counts counters, Equipment, and Auras its controller controls (CR 700.9). Citation corrected from 609.4b, which is about mana, to 609.4.

**Rules, 5610100 (attack-block-alone-restriction, 15 of 15 texts): right.** Two creatures that can't attack alone may attack together (the example in CR 508.1c). One that must attack brings a companion if one can attack for free, which obeys one more requirement (CR 508.1d). A lone attacker left behind by another's unpaid cost is dropped too.

**Rules, d355375 (pt-defined-by-count, 43 of 71 texts): right.** A characteristic-defining ability (CR 604.3) in every zone, applied in layer 7a (CR 613.4a). Cards in graveyards count by owner (CR 400.3). A Tarmogoyf in a graveyard counts itself, and the read of itself inside that count stops there instead of recursing: the count asks for types, never power. "The opponent with the most cards in hand" takes the largest hand. Life totals are refused, because a life change doesn't yet refresh characteristics; that needs an engine change first.

**Rules, 700bf51 (escapes-with-counters, 10 of 10 texts): right.** "Escaped" means cast from a graveyard with escape (CR 702.138b), and the counters are part of how it enters (CR 702.138c, 614.1c). A copy of an escaped spell isn't cast (CR 707.10), so its token gets none. NOTE: "your choice of a +1/+1 counter or a flying counter" always takes the first.

**Rules, 4ba26fb (divided-damage, 34 of 36 texts) and c060fff (damage-to-each-of-n-targets, 8 of 8): right, with two edge cases sent back.**
- The division is announced as the spell is cast (CR 601.2d), kept by copies and when targets change (CR 115.7f), and an illegal target's share is lost (CR 608.2b).
- F110 (MINOR, open): "any number of targets" with X = 0, or with nothing to target, can't be cast. The player may choose zero (CR 107.1c, 115.6). "Each of X targets" with X = 0 still asks for one target (CR 601.2c).

**Parser, 5aff01e and 714ec50 (family N1, fifth batch): right.** The cited rules fit, and the kinds that overlapped earlier ones are gone.

**Auditor, 22 Dec, third batch.**
- F109 (fixed, 8bd5c83): a Saga chapter whose instruction was only a named or unread placeholder lost its chapter number. The Saga then had fewer chapters than printed and would have been sacrificed early (CR 714.2c-d, 714.4).
- Families N5 and N6: about 130 named kinds for the last statics, one-shot effects and permissions. A pattern may not take a leading trigger or a cost, which the parser splits off; a test tries each one behind five of them.
- Seven N6 kinds only name a class of effect: a restriction, a permission, a replacement effect. I probed them with nonsense, and "Your left hand is a sandwich." was read as one. They now also need the game's own words, a fuller reading always goes first, and the README says how many cards rest on them alone.
- F111 (fixed): once a kind was built, the parser stopped naming it inside a trigger, a cost or a chapter, so 62 cards (Inferno Titan among them) went from read to unread. The name is kept now, with an `unchecked-context` flag that keeps the ability off until its builder signs that wording off in engine/status/body_kinds.json.
- F112 (fixed; found by the family N4 builder): naming the unread part of a trigger's or cost's body dropped the instructions before it. Legion Warboss was only an attack requirement and made no Goblin, and it counted as read. 134 cards were affected. The instructions before the named words are kept when they read on their own; where the cut falls inside a sentence ("..., and attacks this combat if able"), the body stays unread. 61 cards that had counted as read no longer do.
- F113 (fixed, f2d26fc): "it" in the condition of a static ability ("This creature has hexproof as long as it's untapped": Paradise Druid, Dragonlord Ojutai, Walking Skyscraper) was read as whatever the resolution had last acted on. A static ability never resolves, so the condition never held and the bonus never applied, though the card counted as working. About 30 cards.
- F114 (fixed, f2d26fc): ascend on a permanent was built as a triggered ability that puts a "city's blessing" counter on the player. CR 702.131b makes it a static ability with no trigger and no use of the stack, and the designation was never recorded.
- Family N4 (a5519c7): 75 of its 136 kinds named a mechanic another family already had. Their patterns moved to the existing kinds, so each mechanic has one name and one builder.

**Auditor, 23 Dec: conditions, permissions and static abilities.** Most of these were found the same way: take cards that count as working, and follow the reading into the engine.
- F115 (fixed, f2d26fc): a cached board wasn't refreshed when something it had read changed (CR 611.3a). `npm run test:verify` now recomputes every cached board and throws on a difference.
- F116 (fixed, f2d26fc): paying life wasn't announced as losing it (CR 119.4).
- F117 (fixed, f2d26fc): "as long as this card is in your graveyard" functions there and nowhere else (CR 113.6b).
- F118 (fixed, f2d26fc): "it" in "if no mana was spent to cast it", in a trigger about another object, is that object (Vexing Bauble).
- F119 (fixed, f2d26fc): "gets +5/+5 and has flying" under one condition kept the condition where the layer system doesn't look, so the bonus never applied. About 120 cards, Serra Ascendant and Runes of the Deus among them.
- F120, F121 (fixed, e019949): "you may play lands from your graveyard" and its kin, additional land plays and skipped steps were read as static abilities that nothing in the engine asked about (CR 305.1, 601.3).
- F122 (fixed, e019949): a conditional cost change ignored its condition. Avatar of Will always cost {6} less; 30 cards.
- F123 (fixed, e019949): a spell cast by a player who doesn't own the card became a permanent under its owner's control (CR 110.2b, 112.2).
- F124: not used.

**Auditor, 23 Dec: instructions that depend on other instructions.**
- F125 (fixed): "As this enters, ..." was only carried out for the choices the engine knew. Every instruction in it is now carried out before the permanent is on the battlefield (CR 614.1c, 614.12).
- F126 (fixed): an additional cost with a choice in it, an optional one, or a newer one (blight, behold, forage, collect evidence) was read as something the spell did when it resolved, for nothing. It is now paid as the spell is cast (CR 118.8, 601.2b, 601.2h). Costs nobody can charge yet ("sacrifice any number of creatures", "behold an Elf and exile it") are placeholders again, which takes 22 cards off the working list that never belonged on it.
- F127 (fixed): "if you do" was run as a reflexive trigger. It is the next instruction of the same resolution (CR 608.2c); only "when you do" triggers (CR 603.12). 852 readings changed.
- F128 (fixed): when another player was offered a choice, their answer wasn't recorded for the "if they do" after it.
- F129 (fixed): targets of an instruction that wasn't carried out weren't passed over, so the next one took them (Hydroblast, Pyroblast). Targets of a reflexive or delayed trigger were chosen with the spell's, not when it triggers (CR 603.3d).
- F130 (fixed): how far a question reaches. "You may pay {1} and discard a card" is one offer; the discard used to happen even when it was declined. "If you don't" and a second "if ... this way" stood inside the first question, so they were asked only when its answer was yes (Crovax, Old Rutstein, Deathgorge Scavenger). "If you don't put it onto the battlefield, put it into your hand" was read as doing both, so N'Yami-Class Mother Ship put the declined card onto the battlefield anyway; it is now a question about the offer, also asked when there was none to make, which makes Risen Reef and about 15 cards like it work for the first time. "If a land card is milled this way" asked about the creature that had triggered.
- F131 (fixed): "destroy target creature if it's white" asked its question of nothing, since nothing had acted on the target yet, and did nothing (Soul Rend, Ghastly Demise, Titan's Presence, Unified Strike, Burnout). "If there are no counters on this land, sacrifice it" is about the land (Gemstone Mine and the depletion lands).
- F132 (fixed, 42c59a7; found by the list C builder): "their first noncreature spell each turn" counted every spell that player cast, and "attacks for the first time each turn" every attacker declared, so Aurelia didn't trigger when another creature was declared first. Each now counts what it names, as it was then (CR 603.2, 601.2i).
- F133 (fixed): one-shot instructions read as static abilities of their own: bullets of a modal ability whose heading didn't read (The Ruinous Wrecking Crew, Tranquil Frillback), and "when you do" after a permission (Superior Spider-Man). A static ability has no targets and carries nothing out (CR 113.3d, 604.1), except as its permanent enters. Each is now an `unread-static-action` placeholder and the card doesn't count as working.
- F134 (fixed): "this spell can't be countered" was read as a restriction nothing asked about, so Counterspell countered a Supreme Verdict: 88 cards, and 20 more that protect other spells (Prowling Serpopard, Leyline of Lifeforce, Vexing Shusher). Found by listing every value of the IR's enums that working cards use, and looking for the place in the engine that reads it. Countering asks now (CR 101.2, 701.6a), Cavern of Souls' mana carries it to the spell it is spent on (CR 106.6), and Exquisite Firecraft's condition is asked on the stack. "The next spell you cast this turn ..." (Insist, Overmaster) and "the next time a source ..." (Invulnerability) as a spell's whole line were static abilities too, and did nothing; the spell follows them now (CR 608.2c).
- F135 (fixed): a restriction on "that creature" was registered without saying which, and then held for every creature: Mugging and Duel Tactics stopped all blocks that turn, and after "destroy target creature. It can't be regenerated" nothing could regenerate for the rest of the game. The object is named as the instruction is followed (CR 608.2h). Both engines.
- F136 (fixed): a spell was offered itself as a target, so Counterspell could "counter" itself (CR 115.5). Found by the new sweep below. A retargeted ability's new target is checked for hexproof and protection too (CR 115.7a).
- F137 (fixed): whether a target is still legal was asked of the words only, not of hexproof, shroud or protection it had gained: Snakeskin Veil in response to Lightning Bolt saved nothing. And it was asked again for every instruction, so a spell that changed its own target could lose it halfway. It is asked once, as the spell or ability begins to resolve, for each target and instruction (CR 608.2b), and an Aura whose target is illegal no longer enters the battlefield (CR 608.3b). Both engines.
- F138 (fixed): protection from a colour chosen as the spell resolves (Gods Willing, Mother of Runes) was from permanents of that colour only, not from spells (CR 702.16a).
- F139 (fixed): a number that depends on the instruction or the player before it was read as 0 or taken once. "Sacrifice all creatures you control, then create that many ..." made none (Hellion Eruption, Pitiless Carnage, God-Eternal Bontu, Yotia Declares War): an instruction now leaves its own number for "that many" and "when you do, that much" (CR 608.2c). "Each player draws a card for each creature card in their graveyard" counted one graveyard for everybody (Nature's Resurgence, Waiting in the Weeds), and "destroy all creatures target opponent controls" looked for the creatures before it knew the opponent (Overwhelming Forces). "When you do, destroy target creature that player controls" had forgotten the player (Dokuchi Silencer, CR 603.12). TypeScript only.
- F140 (fixed): "discard a creature card", "discard up to two cards", "target player discards all nonland cards" were read as one card, any card, and sometimes from the wrong hand: Amnesia made its caster discard. The description, the number and the player are read and kept to, and "you may" isn't offered to a player holding no such card (CR 701.9). "Target player reveals their hand" announced the spell itself and left its target to the next instruction (58 cards). TypeScript; the Python engine only reveals the hand.
- F141 (fixed): "for each opponent, ..." counted no players and did nothing (about 45 cards: Grasp of Fate, Blatant Thievery, Dismantling Wave, Mass Mutiny). There is a target for each player now, chosen as the spell is cast (CR 601.2c), and each player or object is dealt with in turn, "that player", "it" and "its controller" being that one (CR 608.2c): Hour of Need, March of Souls, Second Harvest. The reading had also taken every later sentence into the loop (Culmination of Studies) and lost the target of Clone Legion and Spoils of Evil. TypeScript only.
- F142 (fixed): "move a counter" was read as a removal and then a placing, so it placed counters that weren't there to remove (Afiya Grove, Simic Fluxmage). "Any number onto other creatures" gave every other creature all of them (Forgotten Ancient), and "from all creatures onto it" counted its own (Spike Cannibal, Aetherborn Marauder). It is one instruction now, `MOVE_COUNTERS`: a counter is taken and put, or neither (CR 122.5); the player says which, how many of "any number", and onto what (CR 608.2d). A dozen more cards read with it: counters of any kind, X of them, onto "a second target" (Fate Transfer, Leech Bonder, Nesting Grounds). Both engines; Python shares "any number" out by itself.
- F143 (fixed): an X paid while something resolves was always 0. "You may pay {X}. If you do ..." never asked for one (15 cards: Flameblast Dragon, Hero of Leina Tower, Rise of the Hobgoblins); the payer names it now (CR 107.3f), with the target where that depends on it (Relentless Dead, CR 603.3d), and "when you do" and delayed triggers keep it. The {X} in "counter target spell unless its controller pays {X}" is the spell's (Condescend). TypeScript only.
- F144 (fixed): "unless its controller pays" found nobody to ask when the instruction acts on a spell or permanent, so Mana Leak and about 100 others countered, bounced or tapped whatever that player could pay. A gap left by the port to TypeScript; Python was right. "Whenever this creature becomes the target of a spell, counter that spell" looked at the creature, not the spell (Reality Smasher); "that spell or ability" is read as what did the targeting, which also reads Frost Titan, Glyph Keeper, Kira and four more. No instruction that working cards use is without its executor now.
- F145 (fixed): "this spell costs {N} less to cast ..." on an instant or sorcery was an instruction, followed as the spell resolved, so the reduction never came (56 cards: Blasphemous Act, Vanquish the Horde, Into the Story, Winged Words). It is a static ability (CR 113.6d, 604.5) used as the cost is worked out (CR 601.2f). The Python engine also ignored the condition ("if you control a Wizard") on every such change.
- F146 (fixed): coloured mana in a cost change was counted as generic: "{U}{U}{U} less" never took a coloured mana (Even the Score, Khalni Hydra, Discontinuity) and the Leeches' "{B} more" could be paid with anything (CR 118.7a-d). `mana_produced` on the MODIFY_COST effect says which mana now. "This effect reduces only the amount of colored mana you pay" is read (Edgewalker, Ragemonger, Bard Class). TypeScript; Python still counts it as generic.
- F147 (fixed): what a flashback or other alternative cost would come to was judged without cost changes (CR 118.9d), so with Goblin Electromancer out Think Twice's flashback wasn't offered until you had the full {2}{U}. A face-down cast is still judged without them.
- F148 (fixed): "this spell has flash as long as you control a Merfolk", "you may cast this spell as though it had flash if ...", "this spell has cascade as long as ..." and "if this spell was kicked, it has split second" did nothing (13 cards, permanents too). They worked on the battlefield, or as the spell resolved; flash works where the card may be cast from (CR 702.8a, 113.6e), the others on the stack (CR 702.85a, 702.61a). Silver Scrutiny ("if X is 3 or less") is unread now: X isn't known when the timing is checked.
- F149 (fixed): a search took the first matching card from the top of the library and asked nobody (749 working abilities: tutors, fetch lands, ramp). The player searching finds the card now (CR 701.23a): `chooseObjects` is offered everything that matches, may find fewer or none when the card asks for a quality (CR 701.23b), and must find one when it only says "a card" (CR 701.23d). With no answer it is still the first. TypeScript only.
- F150 (fixed): three more choices the engine made for the player.
  - `ATTACH` moved the first permanent that matched: "attach all Equipment" moved one, "attach target Equipment you control to ..." (15 cards) had no target for the Equipment, and "attach it" found by description could be another permanent. The Equipment is now a target of its own (a `DESIGNATE` child), the rest is chosen as described, and what can't be on that permanent stays where it is (CR 701.3b).
  - `PROLIFERATE` (75 working abilities) gave counters only to your own permanents. Any permanents and players with counters can be chosen now (CR 701.34a, `chooseProliferate`); with no answer it is your permanents, your energy and experience, and opponents' poison and rad.
  - What is tapped, or exiled from a graveyard, hand or the battlefield, to pay a cost was the first or cheapest; `chooseCostPermanents` is asked now, as it was for sacrifices (CR 601.2b, 602.2b).
- F151 (fixed): cards going back into a library, and "up to N".
  - "Put them back in any order" (Ponder, Omen, Brainstorm, every "the rest on the bottom of your library in any order") kept the order they had. `chooseLibraryOrder` is asked: you, for cards you looked at; the owner, for cards coming from elsewhere (CR 401.4).
  - Scry and surveil put kept cards back in the order named (CR 701.22a, 701.25a), and a scried card stays the same object (no zone change, CR 400.7).
  - Explore gives its counter with an empty library, and offers the revealed card's trip to the graveyard (CR 701.44a, b): neither happened.
  - "Up to two" with an answer of one or none took two, and with only one card to find took it unasked (CR 107.1c, 608.2d).
- F152 (fixed): the legend rule kept the newest one. Its controller chooses (CR 704.5j, `chooseLegendToKeep`); the newest is still kept if they don't say.
- F153 (fixed): conditions that are part of a trigger's event were kept as an intervening "if" and asked again on resolution, so the ability did nothing if they had changed. About 170 abilities: "attacks alone" and exalted (CR 506.5, 702.83b; a token entering attacking switched them off), "attacks while saddled" (the Mount killed in response), "attack with three or more creatures" (one of them killed), "becomes level 2" (the Class destroyed), and Station and max speed abilities (CR 721.2a, 702.178a, 113.7a: once triggered, it needn't have the ability any more). They are `trigger_if` now, asked once (CR 603.2). Written "if"s are still asked twice (CR 603.4). "Attacks alone" also counted only your own creatures, so it never triggered for an opponent's.
- F154 (fixed): "other" on an instant or sorcery is other than what it just named (CR 608.2c), and "for each other ..." leaves out the object the bonus is for. "Create X Soldiers. If X is 5 or more, destroy all other creatures" (Martial Coup, White Sun's Twilight) destroyed the tokens it had made; Bravado, Vampirism, Heroes' Podium and Hit // Run counted the creature itself. About 30 cards.
- F155 (fixed): "a creature card milled this way", "put the cards revealed this way ..." picked from anywhere (or from nothing). New ObjectFilter field `this_way`, the participle: "milled" is the pile, "revealed" what was revealed, anything else what was acted on. Random Encounter, Mind Roots, Leyline Dowser, Terra, Zimone's Experiment and others (CR 608.2c). "Mill a card. You may play that card" (Ark of Hunger, Tablet of Discovery) is the card milled.
- F156 (fixed): "manifest the top card of your library, then it ..." named nothing afterwards (Fierce Invocation, Formless Nurturing, Wildcall); the face-down permanent is "it" now (CR 701.40a).
- F157 (fixed): tokens.
  - A token of two colours had no creature type (about 165 abilities: Assemble the Legion's Soldiers weren't Soldiers), and a token of several types was named after the first of them (CR 111.4: its subtypes and the word "Token"). Names it is given ("named Doombot"), snow and legendary are kept.
  - "Create Boo, a legendary 1/1 red Hamster creature token with ..." reads (20 of 38 abilities).
  - Tokens "that are tapped and attacking" read (Hero of Bladehold, Leonin Warleader, Najeela: about 25 cards), and those "with vigilance that's attacking" enter attacking (Brimaz, Parhelion II: the words were dropped without notice). By default they attack the player their maker attacks; the choice is their controller's (CR 508.4). "Attacking that player / that opponent" is still unread.
- F158 (fixed): "If ..." after a quoted ability ending in a full stop was taken as the condition of the sentence before it: White Sun's Twilight made its tokens only if X was 5 or more.
- F159 (fixed): "it" after a sentence or cost about the permanent itself is that permanent (CR 608.2c): "This creature gains hexproof until end of turn. Tap it" (Dream Trawler and 17 like it) never tapped, and "Remove two +1/+1 counters from this creature: Regenerate it" (Experiment One, Migloz, Slogurk, Balduvian Hydra) did nothing.
- F160 (fixed, found by the trigger builder): "that player may sacrifice / exile / discard ... If that player doesn't" counted as done when they had nothing to do it with (Pillar Tombs of Aku, Web of Inertia, Gravestorm). Nobody can choose the impossible (CR 608.2d).
- F161 (fixed): a card's own name in "where X is Picard's power", "equal to Tifa's power", "double ..." or "switch ..." was read as "its", which after a target is the target's. 25 abilities read the wrong creature's power or toughness where a target came first or were already right by luck; Flatman and Halana and Alena read now.
- F162 (fixed): "deals 1 damage to *them*" after a trigger that names only a player hit nobody (Razorkin Needlehead, Roiling Vortex, Vengeful Tracker).
- F163 (fixed): "if that player controls more lands than you" was always false: the engine never learnt who "that player" was (Keeper of the Accord, Archaeomancer's Map). The player a trigger names, and the player an attacker attacks (CR 508.5), are now known to a condition, both when the ability triggers and when it resolves (CR 603.4): 22 more cards read (Lavaborn Muse, Furnace Punisher, Reaper of Night). "More creatures than each opponent" is asked opponent by opponent; it used to count all of theirs together. "Than that spell's controller" and "that player ... than each other player" (Unified Will, Rivalry) counted the wrong players and are off until they can be asked.
- F164 (fixed, both engines, since the start): **"deals N damage to you / each opponent / that player" also dealt it to the source itself.** Naming no object, the instruction fell back on its own source, so every creature with such an ability hurt itself (Kessig Flamebreather, Firedrinker Satyr: 407 cards have the wording, 351 of them on a permanent; it shows wherever that permanent is a creature). Found by playing the sweep's leftovers card by card; no test had looked at the creature.
- F165 (fixed): "When this creature dies, ... *this card*" did nothing (Michelangelo, Cyclopean Giant, Guan Yu, Weatherseed Totem and about 6 more). It is the card the permanent became, in the public zone it went to, unless it has moved again since (CR 400.7e, 400.7j).
- F166 (fixed): "they lose 1 life for each spell *they've* cast this turn" (Rug of Smothering) counted nobody's spells.
- TOOL: the sweep's third form, `SWEEP_WHAT=abilities`, puts each triggered and activated ability on the stack as if what it waits for had happened, and resolves it with and without each instruction.

**Rules, trigger conditions and attached objects since 23 Dec 10:00 (e4c426d, 52de6e8, bf4f0c1, 41657ff, 41f8a30, 05ff392, 8296bb2, 20e8efe, d1d68d9): right.**
- "Put a +1/+1 counter on it" after "a spell that targets this creature" is the creature, and not if it has changed zones since (CR 400.7).
- "One or more ... attack a player" triggers once for each player attacked, and only for players, not planeswalkers (CR 506.2, 508.3a).
- "Sacrifice this or another creature" sees its own sacrifice looking back (CR 603.10a). "Deals damage to a player or planeswalker" is any damage, one event each (CR 120.1).
- "Doesn't share a creature type with" counts changeling as every type (CR 702.73a), and an object with no creature type shares none.
- Enchanted land "is a Mountain, Forest, and Plains" loses its other land types and rules text (CR 305.7). A condition ending an Aura's static ability is asked at every moment (CR 611.3a).
- TOOL: `engine/test/sweep/ablation.sweep.ts` plays every card whose abilities work with and without each of its instructions, and lists the instructions that change nothing.
- NOTE: the automatic payer never pays life down to 0, though CR 119.4 allows it. That is a policy, now said so in paying.ts.

**Rules, trigger list B (1099b4e, d6e7991, 8058b76, b4e3032, 08d7299, c1428f0): right.**
- "Blocks a creature" triggers once for each attacker blocked (CR 509.3b, 509.3d, 509.3f), and "that creature" is the other one in the block. Inside "at end of combat" that creature is fixed as the block trigger resolves (CR 603.7c).
- "Attacks you or a planeswalker you control" is read off what was attacked (CR 508.3a, 508.1b). "Attacks while ..." is judged as the creature attacks and not again (CR 603.4 makes only an "if" an intervening if).
- "For the first time each turn" is counted per object, by your spells alone when it says "you control" (CR 603.2).
- "One or more creatures attack one of your opponents" stays off, rightly: whether that is one trigger or one for each opponent isn't settled by the text.

**Rules, trigger lists A and C (9c988d4, 215dc06, 3b2d121, b03fdf6, dadf4dc, 5e08e15): right after one citation fixed by the auditor.** Transforming is CR 701.27; 701.28 is converting. The same slip stood in five older places, and proliferating is 701.34. NOTE: "a kicked spell" is an intervening if, checked again on resolution. It is a fact of the casting, so the answer is the same. "Except the first one they draw in each of their draw steps" (CR 504.1) counts from what they had drawn as the step began; when the first draw is replaced, the next card is the first one they draw, which settles the builder's doubt.

**Rules, attached-object-static to 186 of 303 texts (15bab3b, 19ec010, d18ae8e): right.** "Is an enchantment and loses all other card types" takes the creature types with it (CR 205.1a), "still a land" keeps the old types (CR 205.1b), "in addition to its other colors" adds (CR 105.3). The two halves of "as long as it's a Human. Otherwise, ..." are matched against the creature as it is in each half's own layer (CR 611.3a, 613.1).

**Rules, "instead" and player counters (8dd290c, 9b13323, c74ce40, b411480) and trigger conditions (ab0a0c9): right.**
- "Y instead if X" is one instruction with two branches, chosen once as it is followed (CR 608.2c). A target is chosen once, for both. An instant's ability-word paragraph is part of the same spell ability (CR 113.3a), so its "instead" reaches the paragraph before.
- Another kind of instruction replaces the one before it only when that is the only one there is. How much "instead" replaces after "you may", a choice or a sequence is left unread rather than guessed.
- Experience, energy and rad counters go on players (CR 122.1, 107.14, 728.1). The number is worked out as the ability resolves (CR 608.2h).
- "A spell with {X}" reads the X chosen as it was cast (CR 107.3e, 107.3f). "While" and "during" beside a trigger are part of the event and are not asked again on resolution (CR 603.2).
- TOOL: with `SWEEP_CHANGES=1` the sweep also writes what each instruction changed, so a change the ability's words don't speak of can be looked for. The first sweep only saw instructions that did nothing. F164 was one that did too much.

**What the sweep found by asking what each ability changed (25 Dec):**
- F167 (fixed): "defending player" was lost once the attacker had left combat. Thraximundar destroyed in response to its trigger made nobody sacrifice, or the wrong player when only one other creature was still attacking. It is still the player it was attacking (CR 508.5).
- F168 (fixed): Afflict cost each opponent life. It is the one defending player (CR 702.130a, 508.5a).
- F169 (fixed): after "sacrifice this enchantment. If you do", "that creature" was the enchantment, so Grave Peril destroyed nothing (also Flame-Kin War Scout, Angelic Renewal, Lunar Force, Hesitation). The object the trigger was about is still the one named.
- F170 (fixed): blighting targeted its creature. CR 701.68a names no target, so "draw a card and blight 1" draws the card with no creature there, and the creature is chosen on resolution (CR 608.2d).
- F171 (fixed): "nonartifact, nonblack creature" (Shriekmaw, Bone Shredder, Expunge), "nonland, nontoken permanent" and lists of "non-" subtypes weren't read. Each word narrows the same noun.
- F172 (fixed): "choose one that hasn't been chosen [this turn]" (Demonic Pact, Monument to Endurance, Teval's Judgment and about 15 more) was only a named placeholder. Each ability of each object remembers its own choices, "this turn" ones until the turn ends; with none left a trigger is removed (CR 603.3c) and an ability can't be activated (CR 602.2b, 700.2b). An object that left and came back starts again (CR 400.7).
- F173 (fixed): "you lose the game", "that player loses the game" (Phage, Door to Nothingness) and "life total becomes N" were never read as what they are; "can't lose the game", "can't win the game" (Platinum Angel) did nothing. CR 104.3e, 119.5, 101.2. Conceding still loses (CR 104.3a) and the last player left still wins (CR 104.2a).
- F174 (fixed): "sacrifice a token or a land" (West Wind Avatar) asked for a land token.
- Spells and abilities "as though they didn't have hexproof" (Glaring Spotlight, Kaya, Detection Tower, Nowhere to Run) are a permission: CR 609.4, 702.11e. "Ward abilities of those creatures don't trigger" is a prohibition asked as the ward would trigger.
- Pushes audited: 206673b (nth from the top) is right, CR 401.7; be3c9d0 (tokens attacking that player) is right, CR 508.4.
- F175 (fixed): a copy of a copy took the printed values, so a Clone of a Clone was a 0/0 (CR 707.2, 707.3); the values were read live from the original instead of being fixed as it was copied (CR 707.2b); and "becomes a copy ... until end of turn" (Mirage Mirror) never ended.
- F176 (fixed): after "create a token that's a copy of target creature", "it" and "that token" were the creature copied, so Kiki-Jiki's token stayed and the original was sacrificed. Every such card with a sentence after it was affected.
- F177 (fixed): ", except ..." on "enter as a copy" was read to the end of the sentence and dropped (Phantasmal Image, Copy Artifact, Quicksilver Gargantuan). Exceptions are now part of the copied values (CR 707.9a-b), and a characteristic they set takes no characteristic-defining ability with it (CR 707.9d; the rulebook's Tarmogoyf and Juggernaut examples are tests). About 95 cards read one; an exception not read leaves the ability unread. The Python engine does not carry them out.
- Spree (CR 702.172a) and tiered (CR 702.183a): each mode with its cost, 14 of 28 cards in full. The engine had the costs but no card reached them.
- F178 (fixed): "destroy target creature and target land" (Fumarole, Spiteful Blow, Sword of Sinew and Steel, Peel from Reality, Boom // Bust, Kiora, about 20 cards) was read as one target, "creature or land". Each is a target of its own (CR 115.3, 601.2c), done at the same time; "they" is all of them, so Plague Spores' "They can't be regenerated" holds for both.
- F179 (fixed): "you create a Treasure token for each artifact that player controls" (Cavern-Hoard Dragon, Hoard Hauler, Emissary of Hope, Search Warrant, Curious Herd, The Motherlode) counted your own: an amount in an instruction to you took "that player" to be you.
- "Choose target creature." as an instruction of its own was never read (151 abilities, none in full). It targets as the spell is cast (CR 601.2c, 115.1) and names what follows calls "that creature"; where something else has become "it" by then (Spark of Creativity) the ability stays unread.
- "Otherwise, ..." is the other branch of the question before it (CR 608.2c): 53 of 142 abilities. Left unread: after "you may put it ..." (is a land kept back "otherwise"?), after two questions in a row, and in static abilities.
- Pushes audited, all right: the cycling triggers (CR 702.29c-f: once for "cycles or discards", typecycling counts, X is the amount paid); "can't block <creatures>" and "can't attack unless/if defending player controls ..." (CR 508.1c, 509.1b, 802.2a: asked of each defending player); "that's one or more colors" (CR 105.2); Akim's and Wiretapping's first-time triggers (CR 603.2, 504.1).
- F180 (fixed): "whenever you cast a creature spell this turn, draw a card" on a sorcery (Glimpse of Nature, Beck, Rite of Harmony, First Day of Class, Theoretical Duplication, Excess, Ondu Rising, Battle Cry, Mage Hunters' Onslaught) read as a triggered ability of the card, which never works (CR 113.6): the spell resolved and did nothing. It creates a delayed triggered ability that ends with the turn (CR 603.7). "When that creature dies this turn" and "whenever that creature deals combat damage to a player this turn" (Together Forever, Captain Howler, Cryptek, about 16 cards) are read the same way. "When target creature dies this turn" (Graceful Reprieve) lost its target and is now honestly unread.
- F181 (fixed before landing): the new "choose target ..." clause read half of "choose target creature, then roll a d20" (Delina, Spiked Pit Trap, Scion of Stygia, Aberrant Mind Sorcerer) and took the ability from its named kind. Found by comparing the readings lock before and after; none of the four ran before or after.
- Sweep: every instant and sorcery whose text reads as a static or triggered ability not about the card itself (70). All 70 are built kinds carried out as the spell resolves; no other card has Glimpse of Nature's fault.
- Spark Double (play rank 368), Altered Ego and Undercover Operative stay unread on purpose. They ran as a plain Clone before F177, without the counter; "it enters with an additional +1/+1 counter on it if it's a creature" is the exception still to read (CR 707.9a, 614.1c).
- F182 (partly fixed): "If it's a creature card, A. If it's a land card, B." read B inside A's question, so on Druidic Satchel a land did nothing. Two questions of the same sort are now side by side (CR 608.2c; also Court of Vantress, Subterranean Tremors); a trigger's own "if" still covers all of it (CR 603.4). Misfortune Teller ("Otherwise" after two questions) is unread again. OPEN: a plain sentence after the question is still asked only on a yes: Fires of Victory (no damage unkicked), Searing Barb's "Incubate 1", Daredevil's "You may play that card", and the last shuffle of Instrument of the Bards and Prophecy. A first fix also split "put a +1/+1 counter on this creature and you gain 1 life" (Scavenging Ooze, found in the lock diff before pushing); the fix has to see where the sentence ends.

**What reading "becomes", "for as long as", coins and counters turned up (25 Dec, evening):**
- F183 (fixed, both engines): **a permanent that left the battlefield was asked about as printed.** Its counters, what was pumping it and what had made it a creature were forgotten, so "whenever a creature without flying dies" (Luminous Broodmoth) looked past a flying counter, a dead land creature was no creature, and "its power" was the printed one. It is asked about as it last existed (CR 603.10a, 608.2h, 113.7a).
- F184 (fixed): "deals 2 damage to each creature **and each player**" dealt the players nothing (Earthquake, Pestilence, Volcanic Fallout, Crypt Rats, about 64 working cards). The players were a flag on the filter that only a target's reader looks at. It is one instruction with both, one event (CR 120.1).
- F185 (fixed): after "if enchanted creature is red, tap **it**" (Ray of Frost, Volition Reins, Howl of the Hunt, Sarcophagus, Romulan Bird-of-Prey, Skyclave Shade) "it" was the Aura. It is the object the "if" named.
- F186 (fixed): an Aura spell became attached only after "enters" had been seen, so an intervening if about the enchanted creature was asked too early and Ray of Frost never tapped anything. It is put onto the battlefield attached (CR 303.4, 608.3c).
- F187 (fixed): "that player controls" after a targeted permanent (Public Execution, Flames of the Raze-Boar) and "each creature target player controls" with more than one change (Polymorphist's Jest, Shields of Velis Vel, Jolrael, a mode each of Grub's Command and Cabaretti Confluence) reached nobody's permanents: these abilities ran and did nothing. The player is a target (CR 115.1), or the controller of what was targeted.
- F188 (fixed): "for each creature **target opponent controls**" (Theft of Dreams, Tamiyo, the Moon Sage, Divine Congregation, Gideon, Champion of Justice, Encircling Fissure and 4 more) had no target. With several opponents all of them were counted, and "target player" counted nobody. A prevention or prohibition about such a player's creatures now keeps who it was for as long as it lasts (CR 611.2c, 609.7).
- F189 (fixed): awaken put its counters on a land whatever cost was paid, so all 15 cards couldn't be cast without a land and woke it for free, as a creature without haste. Its target and effect are there only for its cost (CR 702.113a-b).
- F190 (fixed): "if this spell was kicked, ... target ..." asked for that target unkicked as well (Orim's Thunder, Probe). What was paid is settled first, and the targets follow from it (CR 601.2b-c, 702.33g). A kicked cast that lacks its target is no longer offered.
- F191 (fixed): "each creature deals damage to itself equal to its power" (Wave of Reckoning, Solar Blaze) used the spell's power.
- F192 (fixed): a dice roll whose results table couldn't be read ran without it: Lae'zel's Acrobatics exiled your creatures for good. Such a roll is switched off as a whole (CR 706.3).
- F193 (fixed): Rakdos Ickspitter's "that creature's controller loses 1 life" made you lose the life.
- F194 (fixed): "of the chosen name", "named this" and "with that name" are one name comparison now (CR 201.2); a few cards compared the name of the wrong object.
- Two halves of a sentence about one untargeted group ("get +2/+2 and gain trample") are about the same objects, settled once (CR 611.2c, 613.6).
- "For as long as ..." ends when it stops being true and doesn't start if it isn't (CR 611.2b); a permanent phasing out ends it (CR 702.26f).

**Rules, card draws, discards and token replacements (4129383, 159d963, 4572311, b4b8f10): right.**
- Each draw of several is replaced on its own (CR 121.2, 121.6b), an empty library doesn't stop the replacement (CR 121.6a, 614.11), one effect applies once to a draw and to what it became (CR 614.5), and the drawing player chooses the order (CR 616.1).
- Windfall counts what each player discarded before anybody draws, and the draws go in APNAP order (CR 101.4).
- Academy Manufactor makes the event's Clues, Foods and Treasures one of each, once per Manufactor (CR 614.1a, 614.5, 616.1f).
- Changed by the auditor: the extra tokens a replacement adds enter tapped or attacking when the tokens it adds them to do ("create a tapped Treasure token" with Academy Manufactor or Chatterfang), being part of the same instruction.

**Rules, "attacks this turn if able" and "would enter ... instead" (aa87e32, e7b193a): right.**
- The requirement is settled on the objects affected as it resolves and ends with the turn (CR 508.1d, 611.2c, 514.2).
- Mox Diamond, Lotus Vale and the Ice Age lands: the choice is made before the permanent enters (CR 614.12, 614.13), so an unpaid one was never on the battlefield (CR 614.6), and playing it still uses the land for the turn (CR 305.2).
- Not covered, noted: a token copy of one of them; a face-down Mox Diamond (it has no abilities, CR 708.2a) may wrongly ask.

**Comparisons between objects, amass, token copies and what happened this turn (26 Dec):**
- Fixed before it shipped: a kicker's or gift's "instead return target ..." (Into the Flood Maw, Tear Asunder, Bloodchief's Thirst, Rite of Replication, 12 cards). Only the branch that was paid for has targets (CR 601.2b-c), but the engine still stepped over the other branch's, so an unkicked spell found no target and did nothing. All 12 were switched off until now.
- F195 (fixed): "at the beginning of **your** next upkeep" was anyone's next upkeep: Pact of Negation and Slaughter Pact asked for the mana on the opponent's turn. The delayed trigger is about its controller's (CR 603.7a, 503.1a).
- F196 (fixed): "exile target creature and all other creatures with the same name as that creature" acted on the target alone where the noun list dropped what followed the "and" (CR 201.2a). Read as target and group together, or left unread.
- F197 (fixed): "copy **this spell**" (Chain of Smog, Sevinne's Reclamation) was read as copying a permanent (CR 707.10).
- F198 (fixed): a hand-written reading with a placeholder in it is served in place of the parser's, so Idol of Oblivion stayed off on the site after the parser and the engine could do it. Four hand-written readings the grammar now covers are gone (Idol of Oblivion, Victimize, Malakir Rebirth, Cabal Ritual); three remain (Animate Dead, Sylvan Library and Mana Drain).
- Amass is one instruction (CR 701.47a): the number is read first, a 0/0 Army is made if there is none, one Army is chosen, and it becomes the subtype named besides its own.
- "With the greatest power among ..." and "with the least ..." are asked per player where the words say so, ties included (Soul Shatter, Wretched Banquet, Drop of Honey).
- "Search for up to X" may find fewer or none; "you didn't cast a spell this turn", "an opponent cast", "from your hand" count this turn's spells as they were cast.
- Token copies: "in addition to its other colors and types" adds, "a 4/4 black Zombie" replaces the colours and creature types (CR 205.1a, 707.9b), "a 6/6 green Dinosaur creature" the card types too; "tapped and attacking that player or a planeswalker they control" is its controller's choice (CR 508.4).

## 26 Dec (from 05:38 UTC): faults in cards counted as working

- F199 (fixed): "enters with X / a number of / one for each ... counters" (CR 107.3m, 614.1c) put on **one** counter whatever the number, in both engines since mid-November: Walking Ballista for X = 4 entered 1/1. 129 cards. Counted now as the permanent enters, without it among what is counted, and with it still in the graveyard if it came from there.
- F200 (fixed): the predefined tokens (CR 111.10: Treasure, Food, Gold, Shard, Clue, Blood, Powerstone, Map, Junk) had **no abilities**, in both engines: a Treasure made no mana. About 640 abilities make one. Their abilities are read once from the rules' own words (`cr111_predefined.py`) and generated for the TypeScript engine (`ir_export tokens`). Lander, Mutagen, Vibranium (CR 205.3g artifact types on no printed card) and Walker tokens are read and built the same way.
- F201 (fixed): "Spend this mana only to ..." (CR 106.6) checked card types, subtypes and "your commander" only. Ignored: "noncreature", the chosen type (Cavern of Souls), mana value, "from your graveyard", "can't be spent to". Such mana also paid for ward and attack taxes, and "activate an ability of" was dropped. A payment now says what it pays for - a spell, an ability of a source, or a named cost (turning face up, foretelling, equipping, a cost with {X}) - and the restriction is matched against that in full.
- F202 (fixed): the same restriction was dropped where the mana is a choice of colours ("Add {R}, {W}, or {B}. Spend this mana only ...": Tournament Grounds and four more) or under a "may" (Thran Turbine).
- F203 (fixed): "You may sacrifice a creature. If you do, ..." counted other players' creatures when asking whether it can be done (CR 608.2d, 701.21a), so a player with none could "do it" and get the rest.
- F204 (fixed): "If the player does, **they** ..." after "that permanent's controller may ..." was the owner, not the player asked (Chain of Vapor, String of Disappearances).
- F205 (fixed): "the total mana value of **those cards**" after a mill was the source's own mana value (Combustible Gearhulk, Palantir of Orthanc: never on before).
- F196 (follow-up): "each land you control and each land card in your graveyard" is read again, and counts what you control, whoever owns it (Ambitious Dragonborn, Dragon Man and Skanos left out stolen creatures).
- "Target opponent may ..." is announced as a target and then asked (CR 601.2c, 608.2d); with "may have you / may have this creature" they choose and the other does it; "if they do / don't" is about that answer.
- F206 (fixed): the noun reader dropped the word **"target"** in "X target creatures", "one or two target ...", "one or more target ..." and "each of up to two other target ...", and the clauses dropped it in "target opponent creates ...", "prevent all damage that would be dealt by target creature", "you may cast target card from your graveyard", "for each card in target opponent's hand", "exile the top card of target opponent's library", "unless target opponent pays". About 110 cards counted as working chose their objects as they resolved, so hexproof, ward and "can't be the target" were ignored (CR 115.1, 601.2c), or acted on everything: Kor Haven prevented the damage of all attackers, Zul Ashur allowed any Zombie, Gerrard Capashen counted every opponent's hand. "One or two" now needs one (CR 601.2c). An ability whose words choose a target and whose reading has none is switched off from now on (`_bound` in compile.py).
- F207 (fixed): **connive** (CR 701.50) always gave the counter, even for a land, always to the ability's source, and "target creature connives" had no target. It is an effect of its own now: draws N, discards N, a counter for each nonland card, also for one that has left (701.50b), nothing for 0 (701.50e).
- F208 (fixed): damage "to each creature **target player controls**" was dealt to that player as well (Simoon, Rowan Kenrith, Brigid, a mode each of Ashling's Command and Savage Alliance), in both engines.
- F209 (fixed): counters distributed among targets were divided on resolution among the targets still legal. The division is announced with the targets, and an illegal target's share is lost (CR 601.2d, 608.2b).
- F210 (fixed): enrage and other "whenever this is dealt damage" triggers went off once for each source of damage dealt at the same time (CR 603.2c), and "whenever this deals combat damage" once for each recipient (Umezawa's Jitte).
- F211 (fixed): **day and night** (CR 702.145, 731): a daybound permanent didn't make it day, didn't enter transformed at night, and could be transformed by other effects.
- F212 (fixed): "search your library for a card. Put that card onto the battlefield" went through the hand, and shuffled before the card was put anywhere (CR 701.23, 701.24).
- F213 (fixed): payments "for each ... you control" counted from the side of the player paying (CR 109.5).
- F214 (fixed): counters from evolve, fabricate, dethrone, sunburst, devour, graft, impending, megamorph and "enters with ..." skipped the replacement effects and triggers about putting counters (CR 122.6, 614.1): Doubling Season and Hardened Scales did nothing for them.
- F215 (fixed): **state triggers** (CR 603.8) were checked again on resolution, as if they had an intervening "if", and didn't trigger again after being countered.
- F216 (fixed): "up to **that many** target creatures" on a trigger had 0 targets (The Wise Mothman). The event's number is read as the targets are chosen (CR 603.3d).
- F217 (fixed): "whenever you scry / surveil" didn't trigger with an empty library (CR 701.22d, 701.25d).
- Exploit sacrifices one creature, by choice, and triggers "when this exploits" only then (CR 702.110); it was off, as misbuilt.
- "Whenever an opponent is attacked" and "whenever a player is attacked" trigger once for each player attacked (CR 508.3b), and "that player" is the one attacked.
- An Aura or Equipment that becomes unattached is noted with what it was on (CR 701.3d): "whenever this becomes unattached, sacrifice that permanent" (Grafted Wargear).

## 26 Dec (second part): whose card, which card, and keyword actions

- F218 (fixed): "At the beginning of combat on your turn, **if** ..." was checked only as the ability resolved, so it went on the stack regardless (CR 603.4). About 50 cards.
- F219 (fixed): "**their** hand / graveyard" after "each player / each opponent" was anybody's: Exhume, Show and Tell, Braids (Conjurer Adept), Hunted Wumpus, Tempting Wurm, Iwamori, Divine Gambit, Ill-Gotten Gains, Arcane Artisan, Web of Inertia and others (CR 101.4, 608.2d).
- F220 (fixed): "**they** put it onto the battlefield" / "its controller puts ..." gave the permanent to the ability's controller: Chaos Warp's revealed card went to the caster (CR 110.2a).
- F221 (fixed): uses of permissions given by different spells shared one count, and "cast **a** spell from among" had no limit.
- F222 (fixed): "the exiled card" was whatever the resolution last remembered, not the card its linked ability exiled (CR 607.2a): Rabble Rousing, Fight Rigging and others. The same gave Gonti and Thief of Sanity the wrong cards.
- F223 (fixed): cards exiled by delve weren't linked to the spell (CR 607.2a, 702.66).
- F224 (fixed): "blocking **it**" and "attacking **you**" were dropped, so every blocker or attacker counted (CR 508.6, 509.1h): Elvish Berserker, General Marhault Elsdragon, Arachnogenesis, Jaheira's Respite, Snow Fortress; about 30 cards.
- F225 (fixed): "you may play it **this turn**" was carried out as playing it at once (CR 608.2g): Norin, Skyclave Shade, Tavern Brawler, Capricious Sliver.
- F226 (fixed): "each player / each opponent **may** ..." was asked of the ability's controller alone (CR 101.4, 608.2d): Show and Tell, Veteran Explorer, Weird Harvest, Hunted Wumpus; 30 cards.
- F227 (fixed): riot did nothing (13 cards, and Rhythm of the Wild and others that give it), unleash gave no choice (14), tribute did nothing (11) (CR 702.136, 702.98, 702.104).
- F228 (fixed): "that card" after "put the rest ..." was the rest (10 cards). F229 (fixed): "those cards" after "until they reveal a land card" was the land alone (5).
- F230 (fixed): static "you may cast ... without paying" and "you may play cards ..." were read as something to carry out, which nothing did: Dracogenesis, Fires of Invention, Omnipresence, Scourge of Nel Toth.
- F231 (fixed): "the number of lands you control from among them / from your hand" counted lands in the hand or pile (CR 109.4): Loot, Omnipresence and four more.
- F232 (fixed): the number of targets given for an activated ability wasn't checked (CR 601.2c, 602.2b).
- F233 (fixed): "reveal **a** card" and "manifest **a** card" lost the number, so every matching card was revealed: about 20 lands that ask to reveal a card, Infernal Tutor, Retraced Image, Assembly Hall, Scroll of Fate (CR 701.20).
- F234 (fixed): **forage** exiled the whole graveyard, **collect evidence** N exiled the whole graveyard whatever its mana value, and **behold** was satisfied by anyone's permanent but not by a card in hand (CR 701.61a, 701.59a, 701.4a). They are paid now as the costs they are.
- F235 (fixed): **learn** searched the library for any card (22 cards). In Commander there is no sideboard, so it is "you may discard a card. If you do, draw a card" (CR 701.48a).
- F236 (fixed): **suspect** gave neither menace nor "can't block" and wasn't remembered (CR 701.60); **endure** ignored which permanent endures and who controls it (CR 701.63a); **fateseal** made each opponent scry (CR 701.29a); **time travel** left out suspended cards and made one choice for all (CR 701.56a).
- F237 (fixed): "for each card **revealed this way**" counted every permanent on the battlefield (19 cards, among them Metalworker, the Scent cycle and Kamahl's Summons). A resolution now keeps what it revealed.
- F238 (fixed): "that card" after "reveal a card from your hand" and "from among them" wasn't the revealed one, and a reveal "from among them" was judged impossible unless such a card was on the battlefield (CR 608.2d): Loot, Djeru and Hazoret, Midnight Tilling, Durnan, Keldon Flamesage, Infernal Tutor.
- F239 (fixed): "unless you exile a card from your graveyard / mill two cards" could never be paid as an ability resolved (CR 118.12): Rotting Giant, Treacherous Vampire, Urza's Tome, Deep Spawn, Grip of Amnesia, Thought Lash.
- F240 (fixed): "until end of turn, you may cast **a** creature spell from among cards exiled with this" allowed any number of them (Idol of Endurance, for free), and "you may play **a card exiled with this** / one of those cards" for a stated time was played at once, as the ability resolved, instead of being allowed until then (CR 601.3, 611.2a): Raphael, Kayla's Music Box, Nivix, Flameskull. Xanathar, Guild Kingpin is off until its "the top card of their library" can be a permission.
- F241 (fixed): a card copied where it was ("copy the exiled card ... you may cast the copy", CR 707.12) was never copied: only spells on the stack could be. Isochron Scepter did nothing, and neither did Mnemonic Deluge, Shiko, Kaervek, Demilich or Narset, Enlightened Exile. The copy is now made in the card's own zone and ceases to exist if it isn't cast (CR 704.5e).
- F242 (fixed): "copy it for each ..." made one copy whatever the count (Thousand-Year Storm copied the first spell of a turn, and made one copy of the fifth).
- F243 (fixed): "copy target spell, then return it to its owner's hand" returned the copy, so nothing came back (Narset's Reversal).
- F244 (fixed): what kind of ability, and whose, was read and ignored when one was copied, countered or watched: Strionic Resonator could aim at an activated ability, Rings of Brighthearth and Illusionist's Bracers copied any, and "whenever a player activates an ability that isn't a mana ability" didn't tell mana abilities apart (CR 605.1a, Harsh Mentor).
- F245 (fixed): a delayed triggered ability with either of two conditions ("deals combat damage to a player or planeswalker"), set up by a spell, never triggered: its halves were only asked while the spell was in a zone it functions in, which a delayed ability doesn't need (CR 603.7d).
- New: delayed triggered abilities set up inside another ability are read as whole abilities, so their "it", "that creature" and "that player" are the ones their own condition names (CR 603.7c): "When you next cast a creature spell this turn, that creature enters with two additional +1/+1 counters on it". "Each other opponent" is each opponent but the one the event was about.
- New: clash (CR 701.30), goad for the rest of the game or for as long as a static ability says (CR 701.15), "goaded / suspected / renowned" as descriptions.

## 26 Dec (third part): extra combats, votes, payments, random picks

- F246 (fixed): an additional combat phase made **during** combat began as soon as the current step ended, not after the phase (CR 500.8), so the first combat's damage was never dealt: Aurelia, the Warleader, Hellkite Charger, Fear of Missing Out, Akki Battle Squad, Anzrag and Najeela. Extra phases now wait for the phase to end; extra steps still follow their step (CR 500.9).
- F247 (fixed): **exert** was free: the creature untapped as usual (CR 701.43a). Seven cards were counted as working that way. "Hasn't been exerted this turn" and "whenever you exert a creature" work too.
- F248 (fixed): Moraug's "+1/+0 for each time it has attacked this turn" counted all attacks, by anything. Full Throttle's "at the beginning of each combat this turn, untap ..." did nothing.
- F249 (fixed): **voting** began with the next player and picked one winner by number (CR 701.38a). Votes are kept now by who voted for what: for a word or for an object, ties, "for each time vote", an additional vote (CR 701.38d), and "each opponent who voted for a choice you didn't vote for".
- F250 (fixed): a bound worked out from what this resolution did ("with mana value less than or equal to the amount of {E} paid this way", "to the result") compared with 0, as each object was asked without knowing the resolution. A payment of "{E} equal to its mana value" cost nothing as well.
- F251 (fixed): "you may put a land card from your hand onto the battlefield. **If you do**, ..." was a yes with no land in hand (CR 608.2d).
- F252 (fixed): two noun phrases joined by "and" lost the first one's "you control": Intellectual Offering untapped only the opponent's permanents.
- F253 (fixed): "discards a creature card **at random**", "return two creature cards at random": the player chose (CR 701.9b). With nothing to pick from, "that card" is nothing.
- F254 (fixed): Double Major copied only legendary creatures.
- New: "repeat this process" (CR 608.2c), with "if you do", "for as long as" and an amount; "any amount of {E} / life / mana" chosen as it is paid (CR 107.14); "unless" with a choice between costs or asked of each player (CR 118.12a); "choose an opponent. You and that player each ..."; combats with their own terms ("only land creatures can attack during that combat phase", "at the beginning of that combat, untap ..."); "if it's the first combat phase of the turn"; total power that attacked; flash for {2} more.
- Off on purpose: Crooked Scales (its "unless you pay {3} and repeat this process" isn't read right).

## 26 Dec (fourth part): other ways to cast a card, amounts per player, exchanges, mana spent

Every one of the 526 newly working abilities was read against its card, and the doubtful ones were played in the engine (`reviewed_readings_real.test.ts`). A star marks a fault that was in cards **already counted as working**; the others were found in this batch before it was pushed, or kept their cards off until now.

- F255* (fixed): keywords that are another way to cast a card did only half of what they say. **Evoke** never sacrificed the creature (CR 702.74a, 36 cards). **Madness** let the card be cast from hand for its madness cost at any time (CR 702.35a, 62). **Mayhem** worked from hand and at any time (CR 702.187a, 16). **Disturb** cast the front face (CR 702.146a, 25). **Surge** was always available (CR 702.117a, 11). **Casualty** was free and copied nothing (CR 702.153a, 15).
- F256* (fixed): **foretell** (CR 702.143a, 52 cards) could be cast from hand for its foretell cost, and never once foretold. **Suspend** (CR 702.62a, 73) was free, put one time counter on the card and gave haste for good. **Plot** (CR 702.170a) lost the card.
- F257* (fixed): a card with no mana cost couldn't be cast even without paying it (CR 118.6a): Ancestral Vision and Living End when their last time counter goes. A spell cast free also escaped every "costs {1} more" (CR 118.9d).
- F258* (fixed): "when this card is put into your graveyard from your library" and "when you discard this card" never triggered, as such an ability was asked only on the battlefield (CR 113.6k): Narcomoeba, Creeping Chill, Gaea's Blessing, Edgar's Awakening. "Put into a graveyard **from anywhere**" works the same way now (Kozilek, Butcher of Truth, Ulamog, the Infinite Gyre, Worldspine Wurm, Serra Avatar and others, off until now).
- F259 (fixed): the second verb of "any number of target players each X and Y" was done by you: Priest of Forgotten Gods, Will of the Abzan, Wheel and Deal, Tinybones Joins Up.
- F260* (fixed): a second target described by the first ("target creature that player controls") was never legal: Huntmaster of the Fells, Chandra, Pyromaster's +1, Searing Blaze.
- F261* (fixed): "each player ..., then draws **that many**" used one total for everybody (CR 608.2c): Flux. "The controller of each of those artifacts gains life equal to its mana value" gave each of them the sum of all: Seeds of Innocence.
- F262 (fixed): "end the turn" deleted the stack, its own spell included, rather than exiling it (CR 724.1b).
- F263 (fixed): the colours of creatures tapped for convoke counted as colours of mana spent (CR 702.51b).
- F264* (fixed): "exile **one or more** creature cards" took exactly one (Specter of Mortality). As a cost it is off until its number can be chosen (Corpseweft).
- F265* (fixed): "each **other** player draws a card" left you out when an opponent cast the spell (Zenith Chronicler). "Exile target card from **their** graveyard" could aim at anyone's (Froghemoth, new).
- F266 (fixed): "**an opponent** draws a card" was read as every opponent (Baleful Mastery, Fervent Mastery, Ingenious Mastery, new). It is one, whom you choose (CR 608.2d), and the same one for all that the sentence says.
- F267* (fixed): a "for each ... **exiled this way**" counted among the wrong objects if anything else had been acted on in between: Worlds Within Worlds, Culmination of Studies, Froghemoth.
- F268* (fixed): "sacrifice that token unless you pay an amount of {E} equal to **its** mana value" charged for the permanent with the ability, not the token (Satya, Aetherflux Genius).
- F182* (further): a sentence after "If ..., A." that stands on its own is no longer done only on a yes: Fires of Victory's damage, Searing Barb's incubate, Prophecy's shuffle, Locke, Treasure Hunter's permission. A trigger's own "if" still covers all of it (CR 603.4).
- New: amounts that are half, twice or three times another; several target players each doing something; exchanges of control and of life totals (CR 701.12); what mana was spent to cast a spell, and from what (CR 601.2h); several kinds of tokens at once; "the Nth counter" (CR 122.7); keyword costs "equal to its mana cost" granted to other cards; free casting as an alternative cost.
- Off on purpose: Shadow the Hedgehog's split second (its question is about each spell), Oft-Nabbed Goat's last ability ("each other player" beside its owner).

## 26 Dec to 1 Jan (fifth part): entering transformed, returning from exile, what an ability costs, prices by target

A star marks a fault that was in cards **already counted as working**.

- F269* (fixed): "return it to the battlefield **transformed**" (and "converted") put the card onto the battlefield front face up and transformed it afterwards. It enters with its back face up (CR 712.14a): a planeswalker on the back had no loyalty counters and died at once (Liliana, Heretical Healer, Nicol Bolas, the Ravager, Jace, Vryn's Prodigy, Ajani, Nacatl Pariah and the rest). About 60 cards.
- F270* (fixed): "exile this, **then return it** to the battlefield" never brought the card back, as "it" was looked for where it had been (CR 400.7): the transforming Praetors, the Eikons, Nezahal, Norin the Wary, Aetherling, Flickering Spirit, Saltskitter. About 30 cards. Conqueror's Galleon came back at once, not at end of combat.
- F271* (fixed): "exile **up to one** target ..., then return it" with no target chosen took "it" to be the source or the spell that triggered: Displacer Kitten blinked itself, or put the noncreature spell onto the battlefield. "It" is nothing when nothing was chosen. About 30 cards (Thassa, Deep-Dwelling, Teleportation Circle).
- F272* (fixed): "costs {X} less to activate, where X is ..." took off 0: Baru, Wurmspeaker was never cheaper.
- F273* (fixed): three wrong readings, switched off until they are read right: Amzu, Swarm's Hunger, Ajani's Chosen, Jaws, Relentless Predator.
- New: what changes the cost of **activating** an ability (CR 602.2b, 601.2f): whose, of which permanents, which keyword (typecycling is cycling, CR 702.29f; commander ninjutsu is ninjutsu, CR 702.49d), mana abilities or not, and "can't reduce the mana in that cost to less than one mana". Increases come first, then reductions.
- New: a price that turns on the target, for spells ("costs {2} less to cast if it targets a legendary creature") and abilities ("for each color of the creature it targets"). Targets are chosen before the cost is worked out (CR 601.2c, 601.2f), so a spell is offered when it can be paid for with some target, and only the targets that can be paid for are offered.
- New: counts of different things: basic land types (CR 305.6), names, mana values. "Your first, second, or third turn of the game". "Do this only once each turn". "Cast this spell only if ...". Damage a player or object was dealt this turn. "If that creature would leave the battlefield, exile it instead".

## 1 Jan 2027: what can't happen

Each newly working ability was read against its card, and 84 cards are played in `bans_real.test.ts`. A star marks a fault that was in cards **already counted as working**.

- F274* (fixed): an effect that makes an object lose hexproof left it "hexproof from [quality]" (CR 702.11e).
- F275* (fixed): "**You** have hexproof" (and shroud, protection) also gave it to the permanent that says it, where it means only the player (CR 702.11c): Leyline of Sanctity, Shalai, Voice of Plenty, Aegis of the Gods, Witchbane Orb.
- F276* (fixed): "creatures with **no counters** on them" matched nothing: Damning Verdict destroyed no creature, and Hazardous Conditions shrank none.
- New: one reading for "can't" (CR 101.2), in place of a dozen named kinds: who or what can't, what it can't do (attack, block, be blocked, be countered, be sacrificed, be copied, transform, be turned face up, become untapped, crew, enter the battlefield, search, draw, gain life, play lands, cast, activate, discard, have counters put on it, have or gain a keyword), whose doing it would be ("spells and abilities **your opponents control** can't cause you to ..."), by what ("the target of **red spells** or abilities from red sources"), and how often ("can't cast more than one noncreature spell each turn").
- New: "can't ... unless/if/as long as ..." asked of the player it would happen to or who would do it: "unless defending player is poisoned" of each player it could attack (CR 508.1c, 508.5), "if that player controls more lands than you".
- Still named kinds: "spells with the chosen name can't be cast", "activated abilities of sources with the chosen name can't be activated".

## 1 Jan 2027 (second part): choices made on entering, and what mana was spent on a card

- F277* (fixed): "mana from a **Treasure** (a Cave, an artifact) was spent to cast it" was always false. The origin of each mana was looked up on the card object, which carries no abilities in a running game, so no origin was ever recorded (CR 106.3, 601.2h). Every card counted as working that asks where its mana came from was affected.
- New: a choice made as a permanent enters (CR 614.12a) is used by the rest of the card: the chosen color, type, player, word, number or card name in statics, triggers, costs, protection and mana abilities, and the anchor words of Sieges (CR 614.12b): an ability under "Khans -" works only when that word was chosen.
- New: "enters with an additional +1/+1 counter" for groups and for amounts worked out as it enters; mana with something attached to it ("spend this mana only to cast ...", "a creature cast with this mana enters with a counter", "can't be countered"); becoming prepared; "can attack as though it didn't have defender", damage by toughness, crewing with greater power.

## 1 Jan 2027 (third part): questions with "if", choosing among several, counters moved, and the most-played cards

Each newly working ability was read against its card. A star marks a fault that was in cards **already counted as working**.

- F278* (fixed): a permanent that enters as a copy skipped the copied card's own "enters tapped", "enters with" and "as this enters" instructions (CR 707.5, 614.12), and a token that is a copy of a planeswalker or a Saga got no counters.
- F279* (fixed): "target spell **with a single target**" was accepted and never checked (CR 115.9a).
- F280* (fixed): mana "in any combination of colors" was all of one colour (CR 106.1b). About 40 cards.
- F281* (fixed): "attack this turn if able", said of a group, didn't hold for creatures that came later (CR 611.2c).
- F282* (fixed): X counted as 0 in the mana value of a spell on the stack (CR 202.3e).
- F283* (fixed): "you may sacrifice (tap) ... **If you do, copy that spell**" made no copy (Mica, Reader of Ruins; Aziza, Mage Tower Captain).
- F284* (fixed): "each **other** ..." in a permanent's ability didn't leave out the object just named (Kusari-Gama).
- F285* (fixed): "artifact, enchantment, or creature **with flying**" asked every one of them for flying. 14 cards (Broken Wings, Vivien Reid, Exorcise, Make Your Move).
- F286* (fixed): after a search of the library, "it" or "that card" could be another object of the same description (CR 608.2c). 52 cards (Fabled Passage, Archdruid's Charm, Eldritch Evolution, Stonehewer Giant).
- F287* (fixed): transfigure fetched any creature, and the creature wasn't sacrificed (Fleshwrither, CR 702.71a).
- F288* (fixed): one "then shuffle" shuffled twice. About 21 cards.
- F289* (fixed): "each player **who can't** ..." was asked of the ability's controller (Plaguecrafter, Entropic Battlecruiser, Liliana, Waker of the Dead, Momentum Breaker; CR 608.2c).
- F290* (fixed): "if **you** sacrificed (discarded) a ... this way" held when only another player had (Rise of the Witch-king, Deadly Brew, Fanatic of the Harrowing).
- F291* (fixed): "if **it** had a ... counter on it" asked the ability's source, not the object spoken of (CR 603.10a, 608.2h). About 40 cards.
- F292* (fixed): "put **its counters** on ..." put one counter of a kind called "its" (CR 122.5). About 12 cards.
- F293* (fixed): attacking tapped a creature without it "becoming tapped", so nothing that watches for that ever triggered on an attack (Magda, Brazen Outlaw, Kilo, Apex of Hope, Quest for Renewal; CR 508.1f, 603.2). About 60 cards.
- F294 (fixed): "you and that player each ..." carried the sentences after it over to both players. Infernal Offering's "each player who sacrificed a creature this way" is off until the engine keeps who did.
- F295* (fixed): Spell Queller let **its own** owner cast the exiled card, not the card's owner.
- New: an "if" asked of other players, of this turn and the last, of what was done this way, of how the spell was cast ("as you cast this spell", CR 601.2b); "instead" in the second of two sentences; counters moved, doubled and given; libraries searched for several different things; what each player did ("who sacrificed a creature this way").
- New: single cards among the most played, each with a play test (`most_played_real.test.ts`): Approach of the Second Sun, Trouble in Pairs, Mangara, the Diplomat, Urza, Lord High Artificer, Teferi, Time Raveler, Teferi, Mage of Zhalfir, The Black Gate, Haven of the Spirit Dragon, Skyclave Apparition, Endurance, Breach the Multiverse, Laelia, Terastodon, Well of Lost Dreams, Giver of Runes, Cavern-Hoard Dragon, Final Fortune.
- New: "can cast spells only during their own turns (only any time they could cast a sorcery)" (CR 307.5); "put into a graveyard this way"; "the color of your choice" as it resolves (CR 608.2d); extra turns skipped (CR 614.10) and "that turn's end step"; "X can't be greater than ..." for an {X} paid on resolution (CR 107.3f).
- New: what only the spell itself knows is settled as its delayed trigger is created (CR 603.7c): "for each creature card put into your graveyard this way" (Song of Blood), "if this spell was kicked" (Vigorous Charge).

## 1 Jan 2027 (fourth part): spells by how they were cast, other prices, and exile instead of a graveyard

- F296* (fixed): "spells you cast **from your hand (from exile)** have ..." was asked of the cards in that zone, so the spell, on the stack by then, never had it (Hoarding Broodlord, Party Thrasher, Wildsear, Quandrix, Abaddon, Rassilon), and "spells you cast **from your graveyard** cost less" made every spell of yours cheaper (Emet-Selch of the Third Seat, Gravebreaker Lamia, Norman Osborn, Patrician Geist). A spell is asked where it was cast from (CR 601.2a).
- New: "the first (second) ... spell you cast each turn" has an ability or costs less, counted over the spells already cast this turn (CR 611.3a); "from anywhere other than your hand". About 25 cards whose cost reduction was counted as an unplayed bonus now really cost less.
- New: another price for the spells you cast (CR 118.9): As Foretold, Rooftop Storm, Darksteel Monolith, Fist of Suns, Jodah, Archmage Eternal. Only from the hand and the command zone.
- New: a creature exiled instead of dying **and** something more done (CR 614.1a, 614.6): The Darkness Crystal, Kalitas, Head of the Hunt, Ravenous Slime. "... this turn" for the rest of the turn (Yawgmoth's Will; the spell itself is exiled too, CR 608.2n), and by color, owner or who controlled it (Sanctifier en-Vec, Anafenza, Valgavoth).
- New: which source dealt damage to which creature this turn: "whenever a creature dealt damage by this creature this turn dies" (Sengir Vampire, Scythe of the Wretched) and "would die, exile it instead" (Frostwielder).
- New: opponents mill more (Bruvac, The Water Crystal); with both, the doubling first, the order that player would choose (CR 616.1).
- F297 (fixed): "the exiled card's **owner** manifests dread" was done by the ability's controller (Unidentified Hovership, counted since this morning; CR 701.62a).
- F298* (fixed): after "whenever **one or more** ... attack (deal combat damage, are put into your graveyard, enter)", "they", "those creatures" and "each of them" were only the first of the batch (CR 603.2c): Hedge Shredder, Heroes in a Half Shell, Vulture, Angelic Guardian, Lightmine Field, Aloy; and today's Kambal, Profiteering Mayor, Tyvar the Bellicose, Polluted Cistern. The Python engine still keeps only the first.
- Tokens made by "for each of them, create a token that's a copy of it" enter together (CR 608.2c), one "one or more tokens enter" trigger for all of them (Kambal).

## 2 Jan 2027: limits on activated abilities

- F299* (fixed): "Boast", "Exhaust", "Power-up" and "Max speed" before an activated ability's cost were dropped, so it could be activated any number of times and at any time (CR 702.142a, 702.177a, 702.178a, 702.193a). Forecast abilities now work from the hand (CR 702.57).
- F300* (fixed): a mana ability with "activate only once each turn" was neither checked nor counted while paying for a spell, so it could pay for everything (Wall of Roots, Vivi Ornitier; about 17 cards; CR 602.5b, 605.3a).
- New: "creatures you control can boast twice", "one additional time" and "as though they haven't been activated" (Birgi, God of Storytelling, Elvish Refueler).

## 2 Jan 2027 (second part): Auras entering without being cast, and preventing damage

- F301* (fixed): an Aura put onto the battlefield without being cast entered attached to nothing and was put into the graveyard at once (Replenish, Sun Titan, Retether). Its controller now chooses what it enchants, and one that can enchant nothing stays where it is (CR 303.4f-g).
- F302* (fixed): "return this card to the battlefield/hand" on an Aura whose creature had just died never found the card, because the Aura had changed zones since (Angelic Destiny, Journey to Eternity, Nurgle's Rot, Screams from Within; CR 400.7f).
- F303* (fixed): "if it's enchanted/equipped" asked whether this card itself was attached to something (Gunner Conscript, Merry, Krond the Dawn-Clad).
- F304* (fixed): "damage ... by sources ..." looked only at permanents, never at spells (Energy Field, Light of Sanction, Prismatic Ward; CR 609.7).
- F305* (fixed): "as long as ..., [prevention or replacement] and [another continuous effect]" kept only the first half in play (Woolly Razorback; CR 604.1).
- New: "attached to ...", "from your hand or graveyard", "its activated abilities can't be activated" (Koma, Cosmos Serpent), and the prevention family: "prevent that damage" with what else the effect does (CR 615.5), "the next time" (615.8), "a source of your choice" (609.7a), and damage that can't be prevented still doing the rest (615.12).

## 2 Jan 2027 (third part): "instead" and what follows it, two piles, base power, quotes in quotes, teamwork

Each newly working ability was read against its card, and every reading of an ability that **already worked** was compared with the one before: 19 had changed, 7 of them wrongly, and those were put right before this went in. A star marks a fault that was in cards **already counted as working**.

- F306* (fixed): Urza's Saga's third chapter searched by mana value instead of by printed mana cost (CR 202.1b), so it could fetch an artifact with {X} or a colored cost of one.
- F307* (fixed): "becomes an **artifact creature**" took away the other card types an object had, a land's for one (CR 205.1b).
- F308* (fixed): "becomes a Plains **or** an Island" (Tundra Kavu) changed nothing. Off until it is a choice.
- F309* (fixed): life lost to **several sources at once** triggered "whenever ... loses life" once for each of them (CR 120.3a, 603.2c): Exquisite Blood, Vilis and others. It now triggers once for each player, with the total.
- F310* (fixed): "deals combat damage to **one or more players**" triggered once for each player (CR 603.2c): Contaminant Grafter, The Destined Thief, Forth Eorlingas!.
- F311* (fixed): "you may **tap or untap** target permanent" did nothing in about 39 cards (Pestermite, Derevi, Twiddle, Merrow Reejerey, Retreat to Coralhelm). The target is chosen as the ability goes on the stack, and tap or untap as it resolves (CR 608.2d). Besmirch's "untap and goad that creature" untapped nothing.
- New: "A. If ..., **instead** B. C." (CR 608.2c, 614.1a): read once with each, where what follows belongs to either. What B says of A's words ("X of those tokens", "twice that much damage", "those creatures") is put back first. "You may instead B" keeps A if declined.
- New: teamwork (CR 702.194), as an optional additional cost, "if this spell was cast using teamwork" and "choose both instead".
- New: two piles (CR 700.3): separated by one player, one chosen by another, face down or up. An opponent who chooses gives the lesser.
- New: "if you don't" after a choice among cards looked at or milled; "the rest" after either branch.
- New: what a permanent put onto the battlefield **enters with** (CR 614.1c), as it enters and not after: "if a creature enters this way, it enters with ...", "... if it's a creature and ... if it's a planeswalker".
- New: base power and toughness as a description and as what something has or becomes (CR 613.4b), and "the difference".
- New: quotations inside quotations (Reef Worm, emblems and planeswalkers' abilities given by others), "assign its combat damage as though it weren't blocked" (CR 510.1c), mana "of that type".
- New: creatures entering (or dying) that cause no abilities to trigger, limited library searches, protection from colors outside the commander's identity.
- New: a name set by an effect (Witness Protection, CR 612.8), and creatures "with no abilities" (Ruxa, Muraganda Petroglyphs).
- New: triggers about "one or more opponents/players" at once, about who attacks and who is attacked ("whenever a player attacks one of your opponents"; CR 508.3), "the attacking player" (CR 506.2), and "you put a counter on ..." beside what another player does.
- Off on purpose: Heated Argument ("that creature's controller" after another card was exiled; a card in a graveyard has no controller, CR 108.4).

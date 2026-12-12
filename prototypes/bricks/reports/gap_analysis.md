# The gap between 82.8% and 98% (12 Dec)

This is about the strict share: a card counts as read when every unread part is a named placeholder, at least one instruction is really read, and nothing is refused whole. On 12 Dec at 13:30 UTC, with the mesh and parser as merged at 42dd2b8, **5,565 cards** fell short of it. They had **6,271 blocking abilities** between them.

At 98% of the 32,220 cards, at most 644 cards may fall short, so **about 4,900 cards need a reading.** The loose share already counts an ability whose every instruction is a placeholder, and it stands at 98.6%.

The per-card list is `gap_cards.tsv`: the card, its play rank, the category, how it blocks, the placeholders and the ability text. It was made with `gap.py` and `gapclass.py`, both in the auditor's scratchpad; their logic is described below.

## How the abilities block

| how | abilities |
|---|---|
| every instruction a placeholder | 5,422 |
| kept as the old parser's outline (an unread body inside a read trigger or cost) | 395 |
| unparsed or refused whole | 445 |
| other | 9 |

So the gap is almost all *instructions the old parser has no words for*. It is not glue, conditions or triggers: those are mostly placeholders already.

## Where it is by play rate

| play rank | cards short |
|---|---|
| top 1,000 | 53 |
| 1,000–4,999 | 843 |
| 5,000–9,999 | 1,071 |
| 10,000–19,999 | 1,757 |
| 20,000 and below | 1,841 |

The cards people play are mostly read. Two thirds of the gap is below rank 10,000.

## By category

Each blocking ability is put in the first category its text matches, by regular expressions over the ability text. "Cards" counts the cards with any blocking ability in that category. "Alone" counts the cards that nothing else blocks, so finishing that category would move exactly those cards.

| category | cards | alone | top 1,000 | top 5,000 | what it needs | e.g. |
|---|---|---|---|---|---|---|
| other | 2013 | 1838 | 13 | 296 | the tail: individual wordings | Esper Sentinel ("Whenever an opponent casts their first noncreature spell each turn, draw a card unless tha"); The Ozolith ("At the beginning of combat on your turn, if this has counters on it, you may move all coun"); Guardian Project ("Whenever a nontoken cr |
| amounts & counting (equal to, for each, where X) | 475 | 411 | 4 | 80 | amounts the old parser can't count: +N/+N for each X, damage/life equal to X, enters with a counter for each, P/T equal to X (CR 107.3, 604.3) | Mana Drain ("Counter target spell. At the beginning of your next main phase, add an amount of {C} equal"); Everflowing Chalice ("This artifact enters with a charge counter on it for each time it was kicked."); Chandra's Ignition ("Target creature you control d |
| choose a player/colour/type/mode | 409 | 360 | 4 | 56 | choices recorded on the permanent: an opponent, a player, a colour, a creature type, modes (CR 607, 614.12, 700.2) | Liliana, Dreadhorde General ("-9: Each opponent chooses a permanent they control of each permanent type and sacrifices t"); Monument to Endurance ("Whenever you discard a card, choose one that hasn't been chosen this turn -"); Throne of Eldraine ("{T}: Add fou |
| type, colour & ability changes | 337 | 311 | 5 | 57 | set/add types, colours, lose abilities; becomes the type/colour of your choice (CR 613.1d-f, 205.1) | Maskwood Nexus ("Creatures you control are every creature type. The same is true for creature spells you co"); Brotherhood Regalia ("Equipped creature has ward {2}, is an Assassin in addition to its other types, and can't b"); Darksteel Mutation ("Enchanted cr |
| cost changes & alt costs | 313 | 269 | 2 | 79 | cost reduction/increase, alternative and additional costs (CR 601.2f, 118.9, 118.8) | Etali, Primal Storm ("Whenever this attacks, exile the top card of each player's library, then you may cast any "); Etali, Primal Conqueror // Etali, Primal Sickness ("When this enters, each player exiles cards from the top of their library until they exile ") |
| replacement 'would … instead' | 296 | 262 | 11 | 66 | replacement effects (CR 614) | Academy Manufactor ("If you would create a Clue, Food, or Treasure token, instead create one of each."); Dauthi Voidwalker ("If a card would be put into an opponent's graveyard from anywhere, instead exile it with a"); Cabal Ritual ("Add {B}{B}{B}{B}{B} instea |
| combat: block/attack rules | 277 | 256 | 1 | 27 | multi-block, lure, attack/block requirements, damage assignment (CR 506-510) | Bident of Thassa ("{1}{U}, {T}: Creatures your opponents control attack this turn if able."); Alexios, Deimos of Kosmos ("this attacks each combat if able, can't be sacrificed, and can't attack its owner."); Invasion of Ikoria // Zilortha, Apex of Ikoria ("For |
| zones: shuffle, library position, phasing, exile tricks | 215 | 192 | 0 | 34 | shuffle a zone into library, top-or-bottom choice, phasing, 'until' exiles, graveyard-cast permissions (CR 401, 702.26, 610.3) | Kozilek, Butcher of Truth ("When this is put into a graveyard from anywhere, its owner shuffles their graveyard into t"); Endurance ("When this creature enters, up to one target player puts all the cards from their graveyard"); Ulamog, the Infinite Gyre ("When |
| copies | 175 | 158 | 6 | 44 | copy effects with exceptions, enter-as-copy, copy of a spell/ability (CR 707) | Cursed Mirror ("As this artifact enters, you may have it become a copy of any creature on the battlefield "); Thespian's Stage ("{2}, {T}: This land becomes a copy of target land, except it has this ability."); Narset's Reversal ("Copy target instant or sorcer |
| player rules & game end | 173 | 142 | 2 | 42 | can't lose/win, life total rules, extra turns, end the turn, skip, players can't (CR 104, 119, 500.7, 723) | Pact of Negation ("At the beginning of your next upkeep, pay {3}{U}{U}. If you don't, you lose the game."); Narset, Parter of Veils ("Each opponent can't draw more than one card each turn."); Silent Arbiter ("No more than one creature can attack each combat.") |
| prevention & redirection | 173 | 160 | 0 | 18 | prevention shields, damage redirection, 'damage can't be prevented' (CR 615, 614) | Gisela, Blade of Goldnight ("If a source would deal damage to you or a permanent you control, prevent half that damage,"); Vigor ("If damage would be dealt to another creature you control, prevent that damage. Put a +1/+1"); Crystal Barricade ("Prevent all non |
| mana rules | 169 | 154 | 2 | 43 | mana of specific types, mana that doesn't empty, restrictions on spending (CR 106) | Scrap Trawler ("Whenever this creature dies or another artifact you control is put into a graveyard from t"); Agadeem's Awakening // Agadeem, the Undercrypt ("Return from your graveyard to the battlefield any number of target creature cards that eac"); Kodama  |
| control changes | 128 | 113 | 1 | 18 | exchange control, control while/until (CR 701.12, 613.1b, 611.2b) | Promise of Loyalty ("Each player puts a vow counter on a creature they control and sacrifices the rest. Each of"); The Darkness Crystal ("{4}{B}{B}, {T}: Put target creature card exiled with this onto the battlefield tapped unde"); Luminous Broodmoth ("Wheneve |
| face-down & transform | 121 | 106 | 0 | 6 | morph/manifest/disguise/cloak, turning face up/down, transform, flip cards (CR 708, 701.28, 712) | Sephiroth, Fabled SOLDIER // Sephiroth, One-Winged Angel ("As this creature transforms into this, you get an emblem with "Whenever a creature dies, t"); Praetor's Grasp ("Search target opponent's library for a card and exile it face down. Then that player shuf |
| delayed & 'next time' effects | 94 | 82 | 1 | 10 | one-shot next-time effects, delayed triggers with conditions (CR 603.7, 615.7) | High Tide ("Until end of turn, whenever a player taps an Island for mana, that player adds an addition"); Chainer, Nightmare Adept ("Whenever a nontoken creature you control enters, if you didn't cast it from your hand, it "); Summon: Fenrir ("When you next ca |
| spree / tiered / modal lines | 88 | 58 | 1 | 27 | mode lines with their own costs or headers (spree, tiered, ← modes; CR 700.2h, 702.172) | Return the Favor ("+ {1} - Change the target of target spell or ability with a single target."); Restoration Magic ("• Cure - {0} - Target permanent gains hexproof and indestructible until end of turn."); Three Steps Ahead ("+ {1}{U} - Counter target spell.") |
| dice & coins | 86 | 52 | 1 | 20 | ROLL_DICE with result tables (exists in the engine), coin flips (CR 705, 706) | Ancient Copper Dragon ("Whenever this creature deals combat damage to a player, roll a d20. You create a number of"); Ancient Silver Dragon ("Whenever this creature deals combat damage to a player, roll a d20. Draw cards equal to th"); Ancient Brass Dragon ("W |
| divided / distributed | 81 | 76 | 0 | 7 | divided damage and distributed counters (CR 601.2d) | Shatterskull Smashing // Shatterskull, the Hammer Pass ("this deals X damage divided as you choose among up to two target creatures and/or planeswa"); Fury ("When this creature enters, it deals 4 damage divided as you choose among any number of tar"); Fire Cov |
| counters on players & special counters | 56 | 43 | 0 | 14 | experience, poison, energy, rad, ticket counters (CR 122) | Vraska, Betrayal's Sting ("-9: If target player has fewer than nine poison counters, they get a number of poison coun"); Meren of Clan Nel Toth ("Whenever another creature you control dies, you get an experience counter."); Toph, Earthbending Master ("Whenever |
| keyword lines (enchant lists, keyword X) | 46 | 31 | 1 | 6 | keyword abilities with arguments the keyword reader refuses: Enchant creature or land, keyword X (CR 702) | Imprisoned in the Moon ("Enchant creature, land, or planeswalker"); Emrakul, the World Anew ("protection from spells and from permanents that were cast this turn"); Daybreak Coronet ("Enchant creature with another Aura attached to it") |
| deck construction & commander | 44 | 38 | 0 | 6 | deck rules (CR 100.2, 903) | Kediss, Emberclaw Familiar ("Whenever a commander you control deals combat damage to an opponent, it deals that much da"); Derevi, Empyrial Tactician ("{1}{G}{W}{U}: Put this onto the battlefield from the command zone."); Guild Artisan ("Commander creatures yo |
| un/acorn & silver-border | 41 | 40 | 0 | 0 | un-set rules (stickers, tickets, attractions, contraptions, name stickers) | _____ Goblin ("When this creature enters, you may put a name sticker on it. Add {R} for each unique vowel"); Wicker Picker ("Creature spells you cast have sticker kicker {1}."); Ticket Turbotubes ("{3}, {T}: You get {TK}.") |
| emblems, monarch, ring, day/night, initiative | 34 | 31 | 0 | 6 | player designations and emblems (CR 114, 724, 725, 726, 701.52) | Liliana of the Dark Realms ("-6: You get an emblem with "Swamps you control have '{T}: Add {B}{B}{B}{B}.'""); Lord of the Nazgûl ("Wraiths you control have protection from Ring-bearers."); The Masamune ("Equipped creature has "If a creature dying causes a trig |
| level up & class | 27 | 1 | 0 | 3 | level counters and level bands (CR 702.87, 711); class levels (CR 716) | Druid Class ("When this Class becomes level 3, target land you control becomes a creature with haste and"); Artificer Class ("When this Class becomes level 2, reveal cards from the top of your library until you revea"); Joraga Treespeaker ("LEVEL 1-4") |
| modal & choice spells | 23 | 20 | 0 | 4 | modes that repeat, 'choose up to N', escalate, spree (CR 700.2) | Goblin Welder ("{T}: Choose target artifact a player controls and target artifact card in that player's gr"); Odric, Master Tactician ("Whenever this and at least three other creatures attack, you choose which creatures block "); Angelic Skirmisher ("At the be |
| conspiracy & draft | 23 | 19 | 0 | 1 | draft-time rules (CR 905; nothing during play) | Tivit, Seller of Secrets ("While voting, you may vote an additional time."); Mob Verdict ("Each player secretly votes for another player, then those votes are revealed. For each vot"); Trap the Trespassers ("Each player secretly votes for a creature you don't  |
| planechase / archenemy | 2 | 2 | 0 | 0 | planar and scheme rules (CR 901-904) | Missy ("At the beginning of your end step, each opponent faces a villainous choice - Each artifact"); Susan Foreman ("If you would planeswalk, instead look at the top two cards of your planar deck, put one on") |

## Wordings that cut across categories

These shared words block cards in several categories. Teaching each one to the old parser frees every card it is the only blocker of.

| construct | cards touched | cards blocked by nothing else | top 5,000 |
|---|---|---|---|
| where X is ... (amount) | 263 | 235 | 45 |
| of their / an opponent's choice | 80 | 68 | 10 |
| token with keyword argument or quoted ability | 75 | 64 | 14 |
| same name as | 71 | 67 | 3 |
| untap / doesn't untap | 57 | 49 | 8 |
| half / rounded | 55 | 47 | 18 |
| non-<Subtype> filter | 50 | 47 | 10 |
| connive / other verb-keywords | 49 | 46 | 8 |
| predefined token kinds (Lander, Mutagen, Map, Junk, Incubator ...) | 47 | 42 | 6 |
| double / switch P/T | 41 | 35 | 7 |
| counters: remove all / for each counter | 41 | 35 | 5 |
| keyword counters (double strike, menace, ...) | 39 | 32 | 4 |
| the legend rule / maximum hand size / game rules | 38 | 34 | 12 |
| dealt damage this turn (filter) | 31 | 29 | 0 |
| spell/ability that targets ... | 30 | 29 | 3 |
| can't be the target / hexproof-like | 28 | 24 | 2 |
| each of up to N/X targets | 27 | 21 | 8 |
| role tokens | 21 | 20 | 1 |
| colored / one or more colors filter | 21 | 20 | 6 |
| spree / tiered mode lines (+ {cost} - ...) | 20 | 20 | 7 |
| power or toughness / total P+T filter | 19 | 17 | 4 |
| each of them / for each of them | 15 | 10 | 2 |
| move counters | 9 | 7 | 3 |
| additional land / play lands | 7 | 5 | 4 |

## What closes it

1. **The tail is long, and it is the real work.** 2,013 cards fall in no category: single wordings like "you control your opponents while they're searching their libraries", "the legend rule doesn't apply", "change the target of target spell", and "players play with the top card of their libraries revealed". Each needs its own reading or a family kind. The parser's family batches have run at about 250 cards each, so the rest is on the order of 20 batches, not one evening.
2. **The categories are the fastest way through.** The top six categories hold about 2,000 cards alone: amounts, choices, type and colour changes, cost changes, replacements, and combat rules. Most of each is one engine feature plus one reading. Three examples: a choice recorded on the permanent and read back (as-enters-choose, "the chosen …"); cost changes with a filter; and "if … would …, instead" replacements. Building the feature first makes the readings working as well as read.
3. **The cross-cutting wordings are cheap and exact.**
   - "where X is …" amounts: 263 cards.
   - tokens with keyword arguments or quoted abilities: 75.
   - "of their choice": 80.
   - "same name as": 71.
   - non-<Subtype> filters ("non-Demon creature"): 50.
   - predefined token kinds (Lander, Mutagen, Role): 68.
   - keyword counters ("double strike counter"): 39.
   - "spell that targets …": 30.
   - "that was dealt damage this turn": 31.

   Each is one change to the old parser's noun, amount or token readers.
4. **Leave alone:** un-sets (41), Conspiracy and draft (23), and Planechase and Archenemy. They play no part in a Commander goldfish. A deck-construction-only kind (100.2a) is the honest reading of the deck rules, and the parser already has one.


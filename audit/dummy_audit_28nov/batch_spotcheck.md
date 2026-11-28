# Spot-check: readings changed in origin/main...origin/claude/modest-bohr-yqrqm7 (106 cards), top by edhrec_rank

| # | Card (edhrec) | Verdict | Notes |
|---|---|---|---|
| 1 | Exotic Orchard (9) | right | any colour limited to what an opponent's land could produce |
| 2 | Fellwar Stone (17) | right | same as Orchard |
| 3 | Chrome Mox (156) | right | optional ETB exile of nonartifact nonland card from hand; mana limited to exiled card's colours |
| 4 | Reflecting Pool (157) | right | could-produce-type (colourless included per dummies.py) over lands you control |
| 5 | Mox Amber (200) | right | colours among legendary creatures/planeswalkers you control |
| 6 | Bloom Tender (247) | right | one mana of each colour among permanents you control |
| 7 | Utopia Sprawl (350) | WRONG | IR trigger adds "1 mana of any color" (colors=31, no colors_chosen); card adds one mana of the colour chosen as it entered. "an additional one mana of the chosen color" misses the chosen-colour path (the extra "one" after "an additional"), so the choose-a-colour ability is disconnected |
| 8 | Living Death (449) | right | each player exiles creature cards from graveyard, sacrifices creatures, returned cards under owners' control |
| 9 | Plaza of Heroes (464) | right | all four abilities incl. legendary-spell restriction and exile-self cost |
| 10 | Faeburrow Elder (486) | right | vigilance, +X/+X colours among permanents, mana per colour |
| 11 | Mother of Runes (504) | right | target creature you control, protection from chosen colour, until EOT |
| 12 | Aggravated Assault (697) | right | untap all your creatures; extra combat then main (phases stored reversed on purpose, each inserted after the current); sorcery timing |
| 13 | Aurelia, the Warleader (804) | right | first attack each turn, untap your creatures, one extra combat |
| 14 | Field of Ruin (929) | partial (minor) | destroy target nonbasic land an opponent controls is right; but the search step has zone=1 (hand): IR searches each library for a basic land "and puts it into hand", then moves the remembered cards to the battlefield. Card puts it straight onto the battlefield (never in hand). Net board state same; zone path wrong |
| 15 | Sejiri Shelter // Sejiri Glacier (956) | right | |
| 16 | Fertile Ground (1103) | right | controller of enchanted land adds one mana of any colour |
| 17 | Full Throttle (1290) | partial (flagged) | two extra combats read; "At the beginning of each combat this turn, untap all creatures that attacked this turn" is inert and honestly marked partial |
| 18 | Horizon of Progress (1531) | right | |
| 19 | The Grey Havens (1572) | right | |
| 20 | Seize the Day (1598) | right | untap target creature, extra combat + main, flashback |
| 21 | Port Razer (1982) | partial (flagged) | combat-damage trigger right (untap creatures you control + extra combat); "can't attack a player it has already attacked this turn" is inert and flagged |
| 22 | Hellkite Charger (2111) | right | optional pay {5}{R}{R}; if you do, untap attacking creatures + extra combat |
| 23 | Bloodthirster (2657) | unsure + partial (flagged) | "untap it" is read as targets {remembered:true} rather than source_only. In a damage trigger with nothing remembered yet, this may untap nothing; Port Razer and Hellkite use explicit filters. Attack restriction inert and flagged |
| 24 | Gond Gate (2692) | right | |
| 25 | Anzrag, the Quake-Mole (2715) | partial (flagged) | blocked trigger right; "must be blocked each combat this turn" activated ability inert and flagged |
| 26 | Alseid of Life's Bounty (2877) | right | target creature or enchantment you control (types_any 12), {1}+sac cost |
| 27 | Savage Beating (2953) | partial (flagged) | modes and entwine right; "Cast only during combat on your turn" inert and flagged |
| 28 | Shelter (3351) | right | |
| 29 | Gods Willing (3358) | right | |
| 30 | Pit of Offerings (3562) | right | up to three target cards from graveyards; mana limited to the exiled cards' colours |

## Misreads, most played first
1. Utopia Sprawl (edhrec 350): WRONG. Extra mana is any colour; it should be the chosen colour. Marked "read" (fully read), so this is a silent misread. Cause: "an additional one mana of the chosen color" does not reach `_chosen_colour_mana`, probably because of the leftover "one" (mtgfish/parser/clauses.py ~2745-2751).
2. Field of Ruin (929): partial, minor. The basic land is searched into hand (zone=1) and then put onto the battlefield; it should go straight from library to battlefield.
3. Bloodthirster (2657): unsure. "untap it" binds to `remembered` rather than the source.
Flagged partials (honest, not silent): Full Throttle, Port Razer, Anzrag, Savage Beating, Bloodthirster.

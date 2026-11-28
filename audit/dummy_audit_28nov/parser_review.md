# Parser review (in progress)

Setup: snapshot of origin/claude/modest-bohr-yqrqm7 (20befeb) exported to scratchpad/src, card DB copied in; helper scripts in scratchpad/tools.

- target-then-branch (clauses.py _target_then_branch): scanned all "instead" cards; exactly 20 get the new shape, all look correct on inspection (Explosive Growth, Galvanize, Bring Low, Purifying Dragon, Urdnan, Elder Cathar, Genemorph Imago, ...). No over-match found.
- FINDING (verified) clauses.py _note_mana_limit (~line 3036, `source(produce_start, ...)`): Benthic Explorers "{T}, Untap a tapped land an opponent controls: Add one mana of any type that land could produce." -> dummy targets=ObjectFilter(types_all=LAND) (ANY land on battlefield, any controller), kind could-produce-type. "that land" is the land untapped as cost; engine colourLimit() will offer every colour any land on the battlefield could make. Fix: if the source words start with "that"/"the" + noun (a demonstrative referring back), mark spec remembered/cost-object or emit no dummy (leave unread) rather than stripping "that" as a stopword.
- Mana Flare / Zhur-Taa Ancient unaffected (colors_from_trigger path). Squandered Resources still unread (no "that").
- Radiant Lotus / Tombfire: player is target, engine targetsItsPlayer path handles graveyard owner; looks OK.
- protection-chosen-colour: 28 of 31 matching cards read; all target/duration correct (Feat of Resistance "It" = remembered, same as ordinary grants). Faith's Shield's fateful-hour half still unread (not a misread).
- extra phases: all readings give 2 (combat) or [3,2] (Response // Resurgence); "after this phase, followed by an additional main phase" (Valor's Reach, Sokenzan, Overpowering Attack) stays partial, not misread.
- Living Death: exile/sacrifice EACH_PLAYER, put under_owners_control. OK.
- Utopia Sprawl: "of the chosen color" reads as WUBRG (pre-existing _COLOUR_SOURCES behaviour, no limit dummy); "additional" dropped, as in symbol reader.

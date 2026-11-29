/**
 * Subtypes that belong to card types other than creature (CR 205.3g-k):
 * artifact, enchantment, land, spell and battle types, from Scryfall's
 * catalogs (cache/scryfall/catalog-*-types.json), minus any that are also
 * creature types. Generated; the browser engine has no catalog to read.
 */
export const NON_CREATURE_SUBTYPES: ReadonlySet<string> = new Set(["Adventure", "Arcane", "Attraction", "Aura", "Background", "Blood", "Bobblehead", "Book", "Cartouche", "Case", "Cave", "Chorus", "Class", "Cloud", "Clue", "Communicator", "Contraption", "Curse", "Desert", "Equipment", "Food", "Forest", "Fortification", "Gate", "Gold", "Incubator", "Infinity", "Island", "Junk", "Lair", "Lesson", "Locus", "Map", "Mine", "Mountain", "Omen", "Plains", "Plan", "Planet", "Power-Plant", "Powerstone", "Role", "Room", "Rune", "Saga", "Shard", "Shrine", "Siege", "Spacecraft", "Sphere", "Stone", "Swamp", "Terminus", "Tower", "Town", "Trap", "Treasure", "Urza's", "Vehicle"]);

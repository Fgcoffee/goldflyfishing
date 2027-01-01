/**
 * What made a unit of mana, where a card in the game asks (CR 106.3): "if
 * mana from a Treasure was spent to cast it", "for each mana from a Cave
 * spent to cast it". Nothing is noted in a game where no card does, so mana
 * that nothing tells apart stays in one bucket.
 */

import type { Game } from "../../kernel/game";
import type { GameObject } from "../../kernel/gameobject";
import { CardType } from "../../kernel/enums";
import { hasSubtype, hasType, type Characteristics } from "../cr200_parts_of_a_card/characteristics";

const TESTS: Readonly<Record<string, (chars: Characteristics) => boolean>> = {
  artifact: (chars) => hasType(chars, CardType.ARTIFACT),
  creature: (chars) => hasType(chars, CardType.CREATURE),
  treasure: (chars) => hasSubtype(chars, "Treasure"),
  cave: (chars) => hasSubtype(chars, "Cave"),
  desert: (chars) => hasSubtype(chars, "Desert"),
};

const askedByCard = new WeakMap<object, readonly string[]>();
const askedInGame = new WeakMap<Game, { upTo: number; words: Set<string> }>();

/** What a card's text asks: its abilities, which the game's provider holds (a token's are on its own card). */
function askedBy(game: Game, card: object): readonly string[] {
  let words = askedByCard.get(card);
  if (words === undefined) {
    const faces = (card as { faces?: readonly unknown[] }).faces ?? [];
    const read = faces.map((_, face) => game.abilityProvider.abilitiesFor(card, face));
    words = [...new Set([...JSON.stringify([card, read]).matchAll(/"from ([a-z]+)"/g)].map((m) => m[1]!).filter((word) => word in TESTS))];
    askedByCard.set(card, words);
  }
  return words;
}

/** The kinds of source this game's cards ask about. */
function asked(game: Game): ReadonlySet<string> {
  let known = askedInGame.get(game);
  if (known === undefined) askedInGame.set(game, (known = { upTo: 0, words: new Set() }));
  if (known.upTo !== game.ids.nextObject) {
    for (const [id, obj] of game.objects) if (id >= known.upTo && obj.card) for (const word of askedBy(game, obj.card as object)) known.words.add(word);
    known.upTo = game.ids.nextObject;
  }
  return known.words;
}

/** `ManaKind.from` for mana this source makes: which of the kinds asked about it is. */
export function originOf(game: Game, source: GameObject | undefined, charsOf: (obj: GameObject) => Characteristics): string {
  const words = asked(game);
  if (words.size === 0 || source === undefined) return "";
  const chars = charsOf(source);
  return [...words].sort().filter((word) => TESTS[word]!(chars)).join(" ");
}

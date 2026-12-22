/**
 * Real parsed cards beyond schema/fixtures/: the IR of the cards a rules test
 * needs, exported by `ir_export fixtures --names <list> --out
 * engine/test/fixtures/<dir>` into a folder under engine/test/fixtures/, so a
 * kind's test can use the cards that carry it without touching
 * schema/fixtures*. Cards in neither folder throw; schema/fixtures cards
 * (Grizzly Bears, ...) still come from there.
 */

import type { Ability, CardDocument } from "../../src/ir";
import { complete, faceAbilities } from "../../src/ir";
import type { CardDef } from "../../src/kernel/card";
import { Zone } from "../../src/kernel/enums";
import { createObject, newGame, type AbilityProvider, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { newPlayer } from "../../src/rules/cr100_game_concepts/player";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import type { Characteristics } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { activeAbilities } from "../../src/rules/dummies";
import { realCard, REAL_ABILITIES } from "./real_cards";

const FILES = import.meta.glob("../fixtures/*_real/*.json", { eager: true, import: "default" }) as Record<string, CardDocument>;
const BY_NAME = new Map<string, CardDocument>();
for (const doc of Object.values(FILES)) BY_NAME.set(doc.name, doc);
const CARDS = new Map<string, CardDef>();

/** A card's document from engine/test/fixtures/*_real/, by name. */
export function extraDocument(name: string): CardDocument {
  const doc = BY_NAME.get(name);
  if (doc === undefined) throw new Error(`${name} isn't in engine/test/fixtures/*_real/`);
  return doc;
}

/** The kernel CardDef: from engine/test/fixtures/*_real/, else schema/fixtures/. */
export function extraCard(name: string): CardDef {
  const doc = BY_NAME.get(name);
  if (doc === undefined) return realCard(name);
  let card = CARDS.get(name);
  if (card === undefined) CARDS.set(name, (card = complete(doc.card) as unknown as CardDef));
  return card;
}

/** Abilities as play() provides them: the extra cards first, then the fixtures. */
export const EXTRA_ABILITIES: AbilityProvider = {
  abilitiesFor(card: unknown, faceIndex: number): readonly Ability[] {
    const name = (card as CardDef | null)?.name;
    const doc = name === undefined ? undefined : BY_NAME.get(name);
    if (doc === undefined) return REAL_ABILITIES.abilitiesFor(card, faceIndex);
    const face = doc.faces.find((f) => f.face === faceIndex);
    return face === undefined ? [] : activeAbilities(faceAbilities(face)); // as play.ts: parsed vs working
  },
};

/** A board whose cards are read from real IR, the extra cards included. */
export class ExtraBoard {
  readonly game: Game;
  constructor(players = 2) {
    this.game = newGame(
      Array.from({ length: players }, (_, i) => newPlayer(i)),
      { abilityProvider: EXTRA_ABILITIES },
    );
  }
  play(name: string, controller = 0): GameObject {
    const obj = createObject(this.game, extraCard(name), controller, Zone.BATTLEFIELD);
    obj.summoningSick = false;
    this.game.epoch += 1;
    return obj;
  }
  hand(name: string, owner = 0): GameObject {
    const obj = createObject(this.game, extraCard(name), owner, Zone.HAND);
    this.game.epoch += 1;
    return obj;
  }
  chars(obj: GameObject): Characteristics {
    return characteristicsOf(this.game, obj);
  }
}

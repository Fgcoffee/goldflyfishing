/** "Unless that player pays {X}, where X is ...", "{1} for each ... you control" (CR 118.12, 608.2h), on real cards. */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind, newManaPool } from "../../src/rules/cr100_game_concepts/mana_pool";
import { poolSnapshot } from "../../src/rules/mana/pool";
import { moveObject } from "../../src/rules/zones";
import { activate, cast, mainPhase } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./scaled_payments_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

const hand = (b: RealBoard, pid = 0): number => player(b.game, pid).hand.length;
function theirMana(b: RealBoard, n: number): void {
  player(b.game, 1).manaPool = newManaPool();
  if (n > 0) addMana(player(b.game, 1).manaPool, manaKind(0), n);
}
/** The least mana that saves their creature spell from the counterspell `against` casts. */
function toSave(setUp: (b: RealBoard) => void, against: (b: RealBoard, spell: GameObject) => void): number {
  for (let n = 0; n < 12; n += 1) {
    const b = mainPhase();
    const spell = moveObject(b.game, b.hand("Craw Wurm", 1), Zone.STACK, { toPlayer: 1 });
    setUp(b);
    theirMana(b, n);
    against(b, spell);
    if (player(b.game, 1).graveyard.length === 0) return n;
  }
  return -1;
}
const casting = (name: string) => (b: RealBoard, spell: GameObject) => void cast(b, name, { targets: [[spell.id]] });

describe("counterspells: 'you' is their controller, not the player asked", () => {
  it("Override: {1} for each artifact you control", () => {
    expect(toSave((b) => { for (let i = 0; i < 3; i += 1) b.play("Sol Ring"); }, casting("Override"))).toBe(3);
    expect(toSave((b) => { for (let i = 0; i < 3; i += 1) b.play("Sol Ring", 1); }, casting("Override"))).toBe(0);
  });
  it("Circular Logic: your graveyard", () => {
    expect(toSave((b) => { b.graveyard("Shock"); b.graveyard("Shock"); b.graveyard("Shock", 0); }, casting("Circular Logic"))).toBe(3);
  });
  it("Spell Stutter: {2} plus {1} for each Faerie", () => {
    expect(toSave(() => {}, casting("Spell Stutter"))).toBe(2);
    expect(toSave((b) => { b.play("Spellstutter Sprite"); b.play("Spellstutter Sprite"); }, casting("Spell Stutter"))).toBe(4);
  });
  it("Rethink: the spell's own mana value", () => {
    expect(toSave(() => {}, casting("Rethink"))).toBe(6);
  });
  it("Mausoleum Wanderer: its power, as it last was (CR 608.2h)", () => {
    const b = mainPhase();
    const instant = moveObject(b.game, b.hand("Shock", 1), Zone.STACK, { toPlayer: 1 });
    const wanderer = b.play("Mausoleum Wanderer");
    wanderer.counters.set("+1/+1", 2);
    theirMana(b, 10);
    activate(b, wanderer, { targets: [[instant.id]] });
    expect(poolSnapshot(player(b.game, 1).manaPool).reduce((n, [, k]) => n + k, 0)).toBe(7);
  });
});

describe("Esper Sentinel", () => {
  it("their first noncreature spell each turn: {X} for its power, or you draw", () => {
    for (const [power, has, drawn] of [[1, 1, 0], [1, 0, 1], [3, 2, 1], [3, 3, 0]] as const) {
      const b = mainPhase();
      const sentinel = b.play("Esper Sentinel");
      sentinel.counters.set("+1/+1", power - 1);
      const bears = b.play("Grizzly Bears", 1);
      cast(b, "Shock", { pid: 1, targets: [[bears.id]], more: { choosePay: (g: typeof b.game) => (void g, has >= power) } });
      expect(hand(b)).toBe(drawn);
    }
  });
});

/** What a spell has or costs by how it was cast: from where, and which of the turn's it is. */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { ActionKind } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { cast, mainPhase, names } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./spells_cast_how_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const count = (b: RealBoard, name: string): number => names(b, b.game.battlefield).filter((n) => n === name).length;
const top = (b: RealBoard, name: string): GameObject => moveObject(b.game, b.hand(name, 0), Zone.LIBRARY, { toTop: true });
/** Whether it can be cast with just this many untapped Mountains. */
const castableWith = (b: RealBoard, obj: GameObject, lands: number): boolean => {
  player(b.game, 0).manaPool.buckets.clear();
  const played = Array.from({ length: lands }, () => b.play("Mountain", 0));
  b.game.priorityPlayer = 0;
  setAgent(b.game, 0, {});
  const found = legalActions(b.game, 0).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === obj.id);
  for (const land of played) moveObject(b.game, land, Zone.LIBRARY);
  return found;
};
/** The fewest Mountains it can be cast with. */
const price = (b: RealBoard, obj: GameObject): number => [0, 1, 2, 3, 4, 5, 6, 7, 8].find((n) => castableWith(b, obj, n)) ?? 99;

describe("cast from there", () => {
  it("has cascade from the hand only (Quandrix, the Proof)", () => {
    const b = mainPhase();
    b.play("Quandrix, the Proof", 0);
    top(b, "Grizzly Bears");
    cast(b, "Concentrate");
    expect(count(b, "Grizzly Bears")).toBe(1);
    top(b, "Grizzly Bears");
    cast(b, "Hill Giant");
    expect(count(b, "Grizzly Bears")).toBe(1);
  });

  it("has cascade twice (Zhulodok, Void Gorger)", () => {
    const b = mainPhase();
    b.play("Zhulodok, Void Gorger", 0);
    top(b, "Grizzly Bears");
    top(b, "Forest");
    top(b, "Hill Giant");
    cast(b, "Meteor Golem"); // {7}
    expect([count(b, "Grizzly Bears"), count(b, "Hill Giant")]).toEqual([1, 1]);
  });

  it("costs less from the graveyard only (Patrician Geist)", () => {
    const b = mainPhase();
    b.play("Patrician Geist", 0);
    const mine = b.hand("Hill Giant", 0);
    const looting = b.graveyard("Faithless Looting", 0); // flashback {2}{R}
    expect([price(b, mine), price(b, looting)]).toEqual([4, 2]);
  });
});

describe("the first spell each turn", () => {
  it("has cascade, and the second has not (Maelstrom Nexus)", () => {
    const b = mainPhase();
    b.play("Maelstrom Nexus", 0);
    top(b, "Grizzly Bears");
    cast(b, "Hill Giant");
    expect(count(b, "Grizzly Bears")).toBe(1);
    top(b, "Grizzly Bears");
    cast(b, "Hill Giant");
    expect([count(b, "Grizzly Bears"), count(b, "Hill Giant")]).toEqual([1, 2]);
  });

  it("costs less, counting only creature spells (Shadow in the Warp)", () => {
    const b = mainPhase();
    b.play("Shadow in the Warp", 0);
    const giant = b.hand("Hill Giant", 0);
    const other = b.hand("Concentrate", 0);
    expect(price(b, giant)).toBe(2);
    cast(b, "Concentrate");
    expect(price(b, giant)).toBe(2);
    cast(b, "Grizzly Bears");
    expect(price(b, giant)).toBe(4);
    expect(other.zone).toBe(Zone.HAND);
  });
});

describe("affinity given to spells", () => {
  it("counts your artifacts (Mycosynth Golem, Sami, Wildcat Captain)", () => {
    const b = mainPhase();
    b.play("Mycosynth Golem", 0);
    b.play("Ornithopter", 0);
    b.play("Ornithopter", 1);
    const artifact = b.hand("Stone Golem", 0); // {5}
    const giant = b.hand("Hill Giant", 0);
    expect([price(b, artifact), price(b, giant)]).toEqual([3, 4]);
    b.play("Sami, Wildcat Captain", 0);
    expect(price(b, giant)).toBe(2);
  });
});

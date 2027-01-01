/** "A. If <something>, B instead" (CR 608.2c, 614.1a's "instead" within one instruction): one or the other, about the same things. */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { counterCount } from "../../src/kernel/gameobject";
import { moveObject } from "../../src/rules/zones";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import { aim, cast, dies, enter, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./instead_of_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

/** Player 1 casts this, and it waits on the stack. */
function theyCast(b: RealBoard, name: string, targets: number[][] = []): number {
  const card = b.hand(name, 1);
  mana(b, 1);
  aim(b, targets, 1);
  b.game.priorityPlayer = 1;
  const wanted = legalActions(b.game, 1).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  perform(b.game, 1, { ...wanted, targets });
  return b.game.stack[b.game.stack.length - 1]!;
}

describe("one instead of the other", () => {
  it.each([
    [false, 1],
    [true, 0],
  ])("counters the spell outright with a big enough creature (Stubborn Denial, %s)", (big, left) => {
    const b = mainPhase();
    if (big) b.play("Craw Wurm", 0);
    const bolt = theyCast(b, "Lightning Bolt", [[-1]]);
    b.game.players[1]!.manaPool.buckets.clear();
    for (let i = 0; i < 2; i += 1) b.play("Mountain", 1);
    cast(b, "Stubborn Denial", { targets: [[bolt]] });
    expect(b.game.players[0]!.life).toBe(left === 1 ? 37 : 40);
  });

  it.each([
    ["Forest", "hand"],
    ["Plains", "battlefield"],
  ])("returns the card to the hand, or to the battlefield for a Plains (Emeria Shepherd, %s)", (land, where) => {
    const b = mainPhase();
    b.play("Emeria Shepherd", 0);
    const bears = b.graveyard("Grizzly Bears", 0);
    enter(b, land, [[bears.id]], 0, { chooseOptional: () => true });
    expect(names(b, b.game.players[0]!.hand).includes("Grizzly Bears")).toBe(where === "hand");
    expect(onBoard(b, "Grizzly Bears") !== undefined).toBe(where === "battlefield");
  });

  it.each([
    ["Grizzly Bears", 1],
    ["Ronom Unicorn", 2],
  ])("puts one counter on it, or two on a Unicorn (Emiel, %s)", (name, counters) => {
    const b = mainPhase();
    b.play("Emiel the Blessed", 0);
    mana(b);
    const it_ = enter(b, name, [], 0, { choosePay: () => true, chooseOptional: () => true });
    expect(counterCount(b.game.objects.get(it_.id)!, "+1/+1")).toBe(counters);
  });

  it("doubles the counters the second time in a turn (Scythecat Cub)", () => {
    const b = mainPhase();
    const cub = b.play("Scythecat Cub", 0);
    enter(b, "Forest", [[cub.id]]);
    expect(counterCount(cub, "+1/+1")).toBe(1);
    enter(b, "Forest", [[cub.id]]);
    expect(counterCount(cub, "+1/+1")).toBe(2);
    enter(b, "Forest", [[cub.id]]);
    expect(counterCount(cub, "+1/+1")).toBe(3);
  });

  it.each([
    ["Forest", 2],
    ["Plains", 1],
  ])("asks about the land that entered (Oran-Rief Hydra, %s)", (land, counters) => {
    const b = mainPhase();
    const hydra = b.play("Oran-Rief Hydra", 0);
    enter(b, land);
    expect(counterCount(hydra, "+1/+1")).toBe(counters);
  });

  it("asks about the creature that died (Uglúk, Anax)", () => {
    const b = mainPhase();
    const ugluk = b.play("Uglúk of the White Hand", 0);
    b.play("Anax, Hardened in the Forge", 0);
    const satyrs = () => names(b, b.game.battlefield).filter((n) => n === "Satyr Token").length;
    dies(b, b.play("Grizzly Bears", 0));
    expect([counterCount(ugluk, "+1/+1"), satyrs()]).toEqual([1, 1]);
    dies(b, b.play("Goblin Piker", 0));
    expect([counterCount(ugluk, "+1/+1"), satyrs()]).toEqual([3, 2]);
    dies(b, b.play("Craw Wurm", 0));
    expect([counterCount(ugluk, "+1/+1"), satyrs()]).toEqual([4, 4]);
  });

  it.each([
    [3, 3, 1],
    [10, 11, 0],
  ])("draws X, or for ten or more shuffles the graveyard in first (Finale of Revelation, X = %s)", (x, hand, graveyard) => {
    const b = mainPhase();
    for (let i = 0; i < 8; i += 1) moveObject(b.game, b.hand("Mountain", 0), Zone.LIBRARY);
    b.graveyard("Grizzly Bears", 0);
    const lands = [0, 1].map(() => b.play("Mountain", 0));
    for (const land of lands) land.tapped = true;
    b.hand("Mountain", 0);
    for (let i = 0; i < 2; i += 1) mana(b);
    cast(b, "Finale of Revelation", { x });
    expect(b.game.players[0]!.hand.length).toBe(x === 3 ? hand + 1 : hand);
    expect(b.game.players[0]!.graveyard.length).toBe(graveyard);
    expect(lands.every((land) => land.tapped)).toBe(x === 3);
    expect(names(b, b.game.exile)).toEqual(["Finale of Revelation"]);
  });

  it.each([
    [6, "Plant Token"],
    [7, "Zombie Token"],
  ])("counts the lands with different names (The Necrobloom, %s)", (kinds, token) => {
    const b = mainPhase();
    b.play("The Necrobloom", 0);
    const all = ["Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes", "Command Tower"];
    for (const name of all.slice(0, kinds)) b.play(name, 0);
    enter(b, "Plains");
    expect(names(b, b.game.battlefield).filter((n) => n.endsWith("Token"))).toEqual([token]);
  });

  it("changes nothing else: the size of a creature with its counters", () => {
    const b = mainPhase();
    b.play("Emiel the Blessed", 0);
    mana(b);
    const unicorn = enter(b, "Ronom Unicorn", [], 0, { choosePay: () => true, chooseOptional: () => true });
    expect(size(b, b.game.objects.get(unicorn.id)!)).toEqual([4, 4]);
    resolveAll(b);
  });
});

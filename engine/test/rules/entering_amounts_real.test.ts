/** "Enters with" a number of counters that has to be found as it enters (CR 107.3m, 122.6, 614.1c, 614.12). */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import { moveObject } from "../../src/rules/zones";
import { cast, enter, mainPhase, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./entering_amounts_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

/** Cast it and give the permanent it becomes. */
function arrives(b: RealBoard, name: string, x = 0): GameObject | undefined {
  expect(cast(b, name, { x })).toBe(true);
  return onBoard(b, name);
}

describe("X is the value chosen for the spell (CR 107.3m)", () => {
  it("Walking Ballista for X=4 is a 4/4, and for X=0 it dies", () => {
    const b = mainPhase();
    expect(size(b, arrives(b, "Walking Ballista", 4)!)).toEqual([4, 4]);
    const c = mainPhase();
    expect(arrives(c, "Walking Ballista", 0)).toBeUndefined();
  });
  it("Chalice of the Void for X=2 has two charge counters", () => {
    const b = mainPhase();
    expect(counterCount(arrives(b, "Chalice of the Void", 2)!, "charge")).toBe(2);
  });
  it("Hardened Scales adds one more to the X (CR 122.6)", () => {
    const b = mainPhase();
    b.play("Hardened Scales");
    expect(size(b, arrives(b, "Stonecoil Serpent", 3)!)).toEqual([4, 4]);
  });
  it("put onto the battlefield without being cast, X is 0", () => {
    const b = mainPhase();
    enter(b, "Walking Ballista");
    expect(onBoard(b, "Walking Ballista")).toBeUndefined();
  });
  it("Dyadrine: the mana spent to cast it, X included", () => {
    const b = mainPhase();
    expect(size(b, arrives(b, "Dyadrine, Synthesis Amalgam", 3)!)).toEqual([5, 6]);
  });
});

describe("counted as it enters", () => {
  it("Golgari Grave-Troll: creature cards in your graveyard, and itself where it enters from there", () => {
    const b = mainPhase();
    b.graveyard("Grizzly Bears");
    b.graveyard("Hill Giant");
    b.graveyard("Hill Giant", 1);
    expect(size(b, arrives(b, "Golgari Grave-Troll")!)).toEqual([2, 2]);
    const card = b.graveyard("Golgari Grave-Troll");
    const back = moveObject(b.game, card, Zone.BATTLEFIELD, { toPlayer: 0 });
    resolveAll(b);
    expect(size(b, back)).toEqual([3, 3]);
    expect(b.game.players[0]!.graveyard.includes(back.id)).toBe(false);
    expect(b.game.battlefield.filter((id) => id === back.id)).toHaveLength(1);
  });
  it("Golgari Grave-Troll with an empty graveyard is a 0/0 and dies", () => {
    const b = mainPhase();
    expect(arrives(b, "Golgari Grave-Troll")).toBeUndefined();
  });
  it("Prime Speaker Zegana: the greatest power among your other creatures", () => {
    const b = mainPhase();
    b.play("Hill Giant");
    b.play("Grizzly Bears");
    expect(size(b, arrives(b, "Prime Speaker Zegana")!)).toEqual([4, 4]);
  });
  it("Towering Titan: the total toughness of your other creatures", () => {
    const b = mainPhase();
    b.play("Craw Wurm");
    b.play("Grizzly Bears");
    b.play("Craw Wurm", 1);
    expect(size(b, arrives(b, "Towering Titan")!)).toEqual([6, 6]);
  });
  it("Boss's Chauffeur: one plus the number of your other creatures", () => {
    const b = mainPhase();
    b.play("Grizzly Bears");
    b.play("Hill Giant");
    const chauffeur = arrives(b, "Boss's Chauffeur")!;
    expect(counterCount(chauffeur, "+1/+1")).toBe(3);
  });
  it("Eternity Vessel: your life total; Dawn of a New Age: your creatures; Dakkon: your lands", () => {
    const b = mainPhase();
    b.game.players[0]!.life = 17;
    b.play("Grizzly Bears");
    b.play("Hill Giant");
    for (let i = 0; i < 3; i += 1) b.play("Mountain");
    expect(counterCount(arrives(b, "Eternity Vessel")!, "charge")).toBe(17);
    expect(counterCount(arrives(b, "Dawn of a New Age")!, "hope")).toBe(2);
    expect(counterCount(arrives(b, "Dakkon, Shadow Slayer")!, "loyalty")).toBe(3);
  });
  it("Banner of Kinship: creatures of the type chosen as it enters", () => {
    const b = mainPhase();
    b.play("Elvish Mystic");
    b.play("Llanowar Elves");
    b.play("Grizzly Bears");
    expect(cast(b, "Banner of Kinship")).toBe(true);
    const banner = onBoard(b, "Banner of Kinship")!;
    expect(counterCount(banner, "fellowship")).toBe(2);
  });
});

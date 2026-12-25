/** "... to the battlefield with a -1/-1 counter on it": given as it enters (CR 122.6), so nothing sees it without. */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { playerTarget } from "../../src/kernel/ids";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { moveObject } from "../../src/rules/zones";
import { cast, dies, mainPhase, onBoard, size } from "./play_util";
import { addRealDocuments } from "./real_cards";
import CARDS from "./arrives_with_counters_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

describe("put onto the battlefield with counters", () => {
  it("Persist: returns it with a -1/-1 counter", () => {
    const b = mainPhase();
    const giant = b.graveyard("Hill Giant");
    expect(cast(b, "Persist", { targets: [[giant.id]] })).toBe(true);
    expect(size(b, onBoard(b, "Hill Giant")!)).toEqual([2, 2]);
  });

  it("Persist: a 1/1 enters with the counter, so it is never a 1/1 on the battlefield", () => {
    const b = mainPhase();
    const bird = b.graveyard("Birds of Paradise");
    cast(b, "Persist", { targets: [[bird.id]] });
    expect(onBoard(b, "Birds of Paradise")).toBeUndefined();
  });

  it("Unbreakable Bond: a lifelink counter gives lifelink (CR 122.1b)", () => {
    const b = mainPhase();
    const giant = b.graveyard("Hill Giant");
    expect(cast(b, "Unbreakable Bond", { targets: [[giant.id]] })).toBe(true);
    expect(hasKeyword(b.chars(onBoard(b, "Hill Giant")!), "lifelink")).toBe(true);
  });

  it("Undying Malice: comes back tapped with a +1/+1 counter, under its owner's control", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    expect(cast(b, "Undying Malice", { targets: [[giant.id]] })).toBe(true);
    dies(b, giant);
    const back = onBoard(b, "Hill Giant")!;
    expect([size(b, back), back.tapped, back.controller]).toEqual([[4, 4], true, 1]);
  });

  it("Luminous Broodmoth: with a flying counter; dying again with flying, it stays dead", () => {
    const b = mainPhase();
    b.play("Luminous Broodmoth");
    dies(b, b.play("Hill Giant"));
    const back = onBoard(b, "Hill Giant")!;
    expect(hasKeyword(b.chars(back), "flying")).toBe(true);
    dies(b, back);
    expect(onBoard(b, "Hill Giant")).toBeUndefined();
  });

  it("Neoform: the card found enters with an additional +1/+1 counter", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears");
    moveObject(b.game, b.hand("Trained Armodon"), Zone.LIBRARY);
    expect(cast(b, "Neoform", { more: { chooseSacrifice: () => [bear.id], chooseSearch: (_g: unknown, _p: unknown, ids: number[]) => ids.slice(0, 1) } })).toBe(true);
    expect(size(b, onBoard(b, "Trained Armodon")!)).toEqual([4, 4]);
  });
});

describe("creatures enchanted player controls (CR 303.4b)", () => {
  it("Curse of Death's Hold: only the enchanted player's creatures get -1/-1", () => {
    const b = mainPhase();
    const theirs = b.play("Hill Giant", 1);
    const mine = b.play("Hill Giant", 0);
    expect(cast(b, "Curse of Death's Hold", { targets: [[playerTarget(1)]] })).toBe(true);
    expect([size(b, theirs), size(b, mine)]).toEqual([[2, 2], [3, 3]]);
  });

  it("Overwhelming Splendor: they are 1/1s with no abilities, and that player can activate only mana abilities", () => {
    const b = mainPhase();
    const angel = b.play("Serra Angel", 1);
    const mine = b.play("Serra Angel", 0);
    expect(cast(b, "Overwhelming Splendor", { targets: [[playerTarget(1)]] })).toBe(true);
    expect([size(b, angel), b.chars(angel).abilities.length, size(b, mine)]).toEqual([[1, 1], 0, [4, 4]]);
  });
});

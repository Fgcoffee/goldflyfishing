/** Rolling dice (CR 706): the result, a results table, a modifier, and a "when you do" that uses the result. */
import { describe, expect, it, vi } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import * as random from "../../src/kernel/random";
import { counterCount } from "../../src/kernel/gameobject";
import { aim, cast, dies, fire, life, mainPhase, names, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./dice_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

/** The rolls to come; running out of them, or having some left, is an error. */
function rolls(results: number[], run: () => void): void {
  const left = [...results];
  const spy = vi.spyOn(random, "randint").mockImplementation((_rng, low, high) => {
    const next = left.shift();
    if (low !== 1 || next === undefined || next > high) throw new Error(`no roll for a d${high}`);
    return next;
  });
  try {
    run();
  } finally {
    spy.mockRestore();
  }
  expect(left).toEqual([]);
}
const hits = (b: RealBoard, obj: GameObject): void =>
  fire(b, EventKind.COMBAT_DAMAGE_DEALT, { player: 1, source: obj.id, sourceController: 0, amount: 6 });
const attacks = (b: RealBoard, obj: GameObject): void => fire(b, EventKind.ATTACKS, { objectId: obj.id, player: 0, data: { defender: 1 } });
const count = (b: RealBoard, name: string): number => names(b, b.game.battlefield).filter((n) => n === name).length;

describe("a number with no table (CR 706.4)", () => {
  it("Ancient Copper Dragon: as many Treasures as the d20 shows", () => {
    const b = mainPhase();
    const dragon = b.play("Ancient Copper Dragon");
    rolls([13], () => hits(b, dragon));
    expect(count(b, "Treasure Token")).toBe(13);
  });

  it("Ancient Bronze Dragon: when you do, X counters on each target, X the roll before", () => {
    const b = mainPhase();
    const dragon = b.play("Ancient Bronze Dragon");
    const one = b.play("Grizzly Bears");
    const two = b.play("Grizzly Bears", 1);
    aim(b, [[one.id, two.id]]);
    rolls([7], () => hits(b, dragon));
    expect([counterCount(one, "+1/+1"), counterCount(two, "+1/+1")]).toEqual([7, 7]);
  });

  it("Velukan Dragon: +X/+0 with X fixed as it resolves", () => {
    const b = mainPhase();
    const dragon = b.play("Velukan Dragon");
    const [power, toughness] = size(b, dragon);
    rolls([5], () => attacks(b, dragon));
    expect(size(b, dragon)).toEqual([power! + 4, toughness]);
    rolls([1], () => attacks(b, dragon));
    expect(size(b, dragon)).toEqual([power! + 4, toughness]);
  });

  it("Non-Human Cannonball: that much is the roll, and only on 4 or less", () => {
    const b = mainPhase();
    rolls([3], () => dies(b, b.play("Non-Human Cannonball")));
    expect(life(b)).toEqual([37, 40]);
    rolls([5], () => dies(b, b.play("Non-Human Cannonball")));
    expect(life(b)).toEqual([37, 40]);
  });
});

describe("a results table (CR 706.3a)", () => {
  it.each([[1, 1], [9, 1], [10, 2], [19, 2], [20, 3]])("Hoarding Ogre rolls %i: %i Treasures", (roll, treasures) => {
    const b = mainPhase();
    const ogre = b.play("Hoarding Ogre");
    rolls([roll], () => attacks(b, ogre));
    expect(count(b, "Treasure Token")).toBe(treasures);
  });

  it("Nothic: a whole row and no other", () => {
    const b = mainPhase();
    const before = player(b.game, 0).hand.length;
    rolls([10], () => dies(b, b.play("Nothic")));
    expect([player(b.game, 0).hand.length - before, life(b)[0]]).toEqual([2, 38]);
  });

  it("Diviner's Portent: the cards in hand are added (CR 706.2)", () => {
    const b = mainPhase();
    for (let i = 0; i < 3; i += 1) b.hand("Mountain", 0);
    const scries = vi.fn(() => ({ top: [], bottom: [] }));
    rolls([12], () => expect(cast(b, "Diviner's Portent", { x: 2, more: { orderScry: scries } })).toBe(true));
    expect(player(b.game, 0).hand.length).toBe(5);
  });
});

describe("what is counted that is no object", () => {
  it("Chittering Witch: a Rat for each opponent still in the game (CR 800.4a)", () => {
    const b = mainPhase(4);
    player(b.game, 3).hasLost = true;
    const witch = b.play("Chittering Witch");
    fire(b, EventKind.ENTERS_BATTLEFIELD, { objectId: witch.id, player: 0 });
    expect(count(b, "Rat Token")).toBe(2);
  });

  it("Deluge of Doom: card types among cards in your graveyard, each once (CR 205.2a)", () => {
    const b = mainPhase();
    b.graveyard("Grizzly Bears", 0);
    b.graveyard("Ornithopter", 0); // artifact creature
    b.graveyard("Mountain", 1);
    const mine = b.play("Shivan Dragon");
    expect(cast(b, "Deluge of Doom")).toBe(true);
    resolveAll(b);
    expect(size(b, mine)).toEqual([3, 3]);
  });

  it("Malakir Blood-Priest: a party of three, one creature filling one place (CR 700.8b)", () => {
    const b = mainPhase();
    b.play("Elvish Mystic"); // no party member
    b.play("Shivan Dragon"); // nor this
    b.play("Thieves' Guild Enforcer"); // Rogue
    const priest = b.play("Malakir Blood-Priest"); // Cleric
    fire(b, EventKind.ENTERS_BATTLEFIELD, { objectId: priest.id, player: 0 });
    expect(life(b)).toEqual([42, 38]);
  });
});

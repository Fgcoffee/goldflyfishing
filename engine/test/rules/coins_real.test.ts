/** Flipping coins (CR 705): winning, losing, heads and tails, flipping until a loss, and what changes a flip. */
import { describe, expect, it, vi } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Phase } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import * as random from "../../src/kernel/random";
import { flipCoins } from "../../src/rules/cr700_additional_rules/coins";
import { settle } from "../../src/rules/cr100_game_concepts/priority";
import { activate, cast, fire, life, mainPhase, names, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./coins_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

/** The coins to come, "H" heads or "T" tails; running out of them is an error. */
function coins(sides: string, run: () => void): void {
  const left = [...sides];
  const spy = vi.spyOn(random, "randint").mockImplementation((_rng, low, high) => {
    if (low !== 0 || high !== 1) throw new Error("not a coin");
    const next = left.shift();
    if (next === undefined) throw new Error("no coin left");
    return next === "H" ? 1 : 0;
  });
  try {
    run();
  } finally {
    spy.mockRestore();
  }
  expect(left).toEqual([]);
}
const upkeep = (b: RealBoard, pid = 0): void => fire(b, EventKind.UPKEEP, { player: pid });

describe("a flip won or lost (CR 705.2)", () => {
  it("Mana Crypt: 3 damage only on a loss", () => {
    const b = mainPhase();
    b.play("Mana Crypt");
    coins("H", () => upkeep(b));
    expect(life(b)).toEqual([40, 40]);
    coins("T", () => upkeep(b));
    expect(life(b)).toEqual([37, 40]);
  });

  it("Stitch in Time: an extra turn only on a win", () => {
    const b = mainPhase();
    coins("T", () => expect(cast(b, "Stitch in Time")).toBe(true));
    expect(b.game.extraTurns.length).toBe(0);
    coins("H", () => cast(b, "Stitch in Time"));
    expect(b.game.extraTurns.length).toBe(1);
  });

  it("Goblin Archaeologist: a win destroys and untaps; a loss sacrifices it", () => {
    const b = mainPhase();
    const goblin = b.play("Goblin Archaeologist");
    const crypt = b.play("Mana Crypt", 1);
    coins("H", () => expect(activate(b, goblin, { targets: [[crypt.id]] })).toBe(true));
    expect([names(b, b.game.battlefield), goblin.tapped]).toEqual([["Goblin Archaeologist"], false]);
    const other = b.play("Mana Crypt", 1);
    coins("T", () => activate(b, goblin, { targets: [[other.id]] }));
    expect(names(b, b.game.battlefield)).toEqual(["Mana Crypt"]);
  });
});

describe("whenever a coin flip is won", () => {
  it("Tavern Scoundrel: flips its own coin and makes two Treasures", () => {
    const b = mainPhase();
    const scoundrel = b.play("Tavern Scoundrel");
    const land = b.play("Mountain");
    coins("H", () => expect(activate(b, scoundrel, { more: { chooseSacrifice: () => [land.id] } })).toBe(true));
    expect(names(b, b.game.battlefield)).toEqual(["Tavern Scoundrel", "Treasure Token", "Treasure Token"]);
  });

  it("Chance Encounter: a luck counter for each, ten win the game at your upkeep", () => {
    const b = mainPhase();
    const chance = b.play("Chance Encounter");
    coins("HTH", () => void flipCoins(b.game, 0, 3));
    resolveAll(b);
    expect(chance.counters.get("luck")).toBe(2);
    upkeep(b);
    expect(b.game.gameOver).toBe(false);
    coins("HHHHHHHH", () => void flipCoins(b.game, 0, 8));
    resolveAll(b);
    upkeep(b);
    settle(b.game);
    expect([b.game.gameOver, player(b.game, 1).hasLost]).toEqual([true, true]);
  });

  it("Okaun and Zndrsplt: each flips until it loses one; every win doubles Okaun and draws a card", () => {
    const b = mainPhase();
    const okaun = b.play("Okaun, Eye of Chaos");
    b.play("Zndrsplt, Eye of Wisdom");
    coins("HHTHT", () => fire(b, EventKind.PHASE_BEGAN, { player: 0, amount: Phase.COMBAT }));
    expect(size(b, okaun)).toEqual([24, 24]);
    expect(player(b.game, 0).hand.length).toBe(3);
  });
});

describe("what changes a flip (CR 614)", () => {
  it("Krark's Thumb: two coins for one, and the one you want counts", () => {
    const b = mainPhase();
    b.play("Krark's Thumb");
    coins("TH", () => expect(flipCoins(b.game, 0, 1)).toMatchObject({ won: 1, lost: 0 }));
    coins("TT", () => expect(flipCoins(b.game, 0, 1)).toMatchObject({ won: 0, lost: 1 }));
    coins("T", () => expect(flipCoins(b.game, 1, 1)).toMatchObject({ won: 0, lost: 1 })); // not the opponent's
    coins("HT", () => expect(flipCoins(b.game, 0, 1, { chooser: { chooseCoin: () => false } })).toMatchObject({ won: 0, lost: 1 }));
  });

  it("only the flipping player wins a flip, and a coin nobody called is neither won nor lost", () => {
    const b = mainPhase();
    const chance = b.play("Chance Encounter");
    coins("H", () => void flipCoins(b.game, 1, 1));
    coins("H", () => expect(flipCoins(b.game, 0, 1, { uncalled: true })).toEqual({ won: 0, lost: 0, heads: 1, tails: 0 }));
    resolveAll(b);
    expect(chance.counters.get("luck") ?? 0).toBe(0);
  });
});

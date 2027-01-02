/** Two piles (CR 700.3): who separates, who chooses, and where each pile goes. */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { addCounters } from "../../src/rules/cr100_game_concepts/actions";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, cast, mainPhase, names, onBoard } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./piles_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const library = (b: RealBoard, ...cards: string[]): void => {
  for (const name of [...cards].reverse()) moveObject(b.game, b.hand(name, 0), Zone.LIBRARY, { toTop: true });
};
const called = (b: RealBoard, ids: readonly number[], wanted: string): number[] => ids.filter((id) => names(b, [id])[0] === wanted);
const held = (b: RealBoard): string[] => names(b, player(b.game, 0).hand);
const buried = (b: RealBoard, pid = 0): string[] => names(b, player(b.game, pid).graveyard);

describe("separated into two piles", () => {
  it("Fact or Fiction: an opponent separates, you choose", () => {
    const b = mainPhase();
    library(b, "Serra Angel", "Forest", "Island", "Swamp", "Plains", "Mountain");
    setAgent(b.game, 1, { separatePiles: (_g: unknown, _p: number, ids: number[]) => called(b, ids, "Serra Angel") });
    cast(b, "Fact or Fiction", { more: { choosePile: () => 1 } });
    expect(held(b)).toEqual(["Forest", "Island", "Plains", "Swamp"]);
    expect(buried(b)).toEqual(["Fact or Fiction", "Serra Angel"]);
    expect(names(b, player(b.game, 0).library.slice(0, 1))).toEqual(["Mountain"]);
  });

  it("Steam Augury: you separate, an opponent chooses, and left to themselves leaves you the worse", () => {
    const b = mainPhase();
    library(b, "Serra Angel", "Forest", "Island", "Swamp", "Hill Giant");
    cast(b, "Steam Augury", { more: { separatePiles: (_g: unknown, _p: number, ids: number[]) => [...called(b, ids, "Serra Angel"), ...called(b, ids, "Hill Giant")] } });
    expect(held(b)).toEqual(["Forest", "Island", "Swamp"]);
    expect(buried(b)).toEqual(["Hill Giant", "Serra Angel", "Steam Augury"]);
  });

  it("Fortune's Favor: the targeted opponent separates; you see one pile", () => {
    const b = mainPhase(3);
    library(b, "Serra Angel", "Forest", "Island", "Swamp");
    let asked: unknown[] = [];
    setAgent(b.game, 2, { separatePiles: (_g: unknown, _p: number, ids: number[]) => called(b, ids, "Serra Angel") });
    cast(b, "Fortune's Favor", { targets: [[-3]], more: { choosePile: (_g: unknown, _p: number, a: number[], c: number[], hidden: boolean) => ((asked = [a.length, c.length, hidden]), 0) } });
    expect(asked).toEqual([1, 3, true]);
    expect(held(b)).toEqual(["Serra Angel"]);
  });

  it("Liliana of the Veil: that player sacrifices the pile of their choice", () => {
    const b = mainPhase();
    const liliana = b.play("Liliana of the Veil", 0);
    addCounters(b.game, liliana, "loyalty", 6);
    for (const name of ["Serra Angel", "Forest", "Hill Giant"]) b.play(name, 1);
    b.play("Grizzly Bears", 0);
    const nth = 2;
    expect(activate(b, liliana, { targets: [[-2]], more: { separatePiles: (_g: unknown, _p: number, ids: number[]) => called(b, ids, "Serra Angel") } }, nth)).toBe(true);
    expect(buried(b, 1)).toEqual(["Serra Angel"]);
    expect([onBoard(b, "Forest"), onBoard(b, "Hill Giant"), onBoard(b, "Grizzly Bears")].every((o) => o !== undefined)).toBe(true);
  });

  it("Make an Example: each opponent's creatures, a pile of each", () => {
    const b = mainPhase(3);
    for (const pid of [1, 2]) for (const name of ["Serra Angel", "Grizzly Bears"]) b.play(name, pid);
    b.play("Serra Angel", 0);
    b.play("Sol Ring", 1);
    cast(b, "Make an Example", { more: { choosePile: (_g: unknown, _p: number, a: number[]) => (called(b, a, "Serra Angel").length > 0 ? 0 : 1) } });
    expect([buried(b, 0), buried(b, 1), buried(b, 2)]).toEqual([["Make an Example"], ["Serra Angel"], ["Serra Angel"]]);
  });

  it("Do or Die: destroyed, and not regenerated; Death or Glory: one exiled, the other back", () => {
    const b = mainPhase();
    for (const name of ["Serra Angel", "Grizzly Bears", "Forest"]) b.play(name, 1);
    cast(b, "Do or Die", { targets: [[-2]] });
    expect(buried(b, 1)).toEqual(["Grizzly Bears"]);
    const c = mainPhase();
    for (const name of ["Serra Angel", "Grizzly Bears"]) c.graveyard(name, 0);
    cast(c, "Death or Glory");
    expect(onBoard(c, "Grizzly Bears")).toBeDefined();
    expect(names(c, c.game.exile)).toEqual(["Serra Angel"]);
  });
});

// extra-tokens-instead (CR 614.1a replacement; 614.5: once per event), on
// real cards: Peregrin Took ("... those tokens plus an additional Food token
// are created instead."), Xorn ("If you would create one or more Treasure
// tokens, instead create those tokens plus an additional Treasure token."),
// Chatterfang ("... plus that many 1/1 green Squirrel creature tokens ...").
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { TokenSpec } from "../../src/ir";
import { CardType, Color } from "../../src/kernel/enums";
import { permanents } from "../../src/kernel/game";
import { createTokens } from "../../src/rules/cr100_game_concepts/tokens";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { RealBoard } from "./real_cards";

const token = (name: string) => ({ $: "TokenSpec", types: CardType.ARTIFACT, subtypes: [name] }) as unknown as TokenSpec;
/** CR 111.4: a token given no name is named after its subtypes and "Token". */
const named = (b: RealBoard, who = 0) => permanents(b.game, who).map((o) => b.chars(o).name.replace(/ Token$/, ""));
const tokens = (b: RealBoard) => named(b).filter((n) => ["Food", "Treasure", "Squirrel"].includes(n)).sort();

describe("extra-tokens-instead", () => {
  it("Peregrin Took: a Treasure comes with an additional Food", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.play("Peregrin Took", 0);
    createTokens(b.game, token("Treasure"), 0, 1);
    expect(tokens(b)).toEqual(["Food", "Treasure"]);
    expect(IMPLEMENTED_DUMMIES.has("extra-tokens-instead")).toBe(true);
  });
  it("Xorn: only Treasure tokens set it off; two Treasures become three", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.play("Xorn", 0);
    createTokens(b.game, token("Treasure"), 0, 2);
    createTokens(b.game, token("Food"), 0, 1);
    expect(tokens(b)).toEqual(["Food", "Treasure", "Treasure", "Treasure"]);
  });
  it("Chatterfang: that many 1/1 green Squirrels", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.play("Chatterfang, Squirrel General", 0);
    createTokens(b.game, token("Food"), 0, 2);
    expect(tokens(b)).toEqual(["Food", "Food", "Squirrel", "Squirrel"]);
    const squirrel = permanents(b.game, 0).find((o) => b.chars(o).name === "Squirrel Token")!;
    expect([b.chars(squirrel).power, b.chars(squirrel).toughness, b.chars(squirrel).colors]).toEqual([1, 1, Color.GREEN]);
  });
  it("Peregrin Took and Xorn: each applies once; the extra Food isn't a Treasure", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.play("Peregrin Took", 0);
    b.play("Xorn", 0);
    createTokens(b.game, token("Treasure"), 0, 1);
    expect(tokens(b)).toEqual(["Food", "Treasure", "Treasure"]);
  });
  it("F96, CR 616.1f: Peregrin's Food is an artifact token, so Worldwalker Helm then adds a Map", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.play("Peregrin Took", 0);
    b.play("Worldwalker Helm", 0);
    const soldier = { $: "TokenSpec", types: CardType.CREATURE, subtypes: ["Soldier"], power: { $: "Value", constant: 1 }, toughness: { $: "Value", constant: 1 } } as unknown as TokenSpec;
    createTokens(b.game, soldier, 0, 1);
    const names = named(b).filter((n) => ["Soldier", "Food", "Map"].includes(n)).sort();
    expect(names).toEqual(["Food", "Map", "Soldier"]);
  });
  it("an opponent's tokens aren't affected", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.play("Peregrin Took", 0);
    createTokens(b.game, token("Treasure"), 1, 1);
    expect(named(b, 1)).toEqual(["Treasure"]);
  });
});

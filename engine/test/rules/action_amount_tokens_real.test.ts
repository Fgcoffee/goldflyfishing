// action-amount-replacement, the token wordings (CR 614.1a; 614.5 once per
// event; 616.1f the modified event is checked again), on real cards:
// Academy Manufactor, Bilbo, Fellow Conspirator.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { TokenSpec } from "../../src/ir";
import { CardType, Color } from "../../src/kernel/enums";
import { permanents } from "../../src/kernel/game";
import { createTokens } from "../../src/rules/cr100_game_concepts/tokens";
import { IMPLEMENTED_DUMMIES, understoodWording } from "../../src/rules/dummies";
import { RealBoard } from "./real_cards";

const token = (name: string) => ({ $: "TokenSpec", types: CardType.ARTIFACT, subtypes: [name] }) as unknown as TokenSpec;
const named = (b: RealBoard) => permanents(b.game, 0).map((o) => b.chars(o).name.replace(/ Token$/, ""));
const count = (b: RealBoard, n: string) => named(b).filter((x) => x === n).length;

describe("action-amount-replacement: tokens", () => {
  it("Academy Manufactor: a Treasure becomes a Clue, a Food and a Treasure", () => {
    const b = new RealBoard();
    b.play("Academy Manufactor", 0);
    createTokens(b.game, token("Treasure"), 0, 1);
    expect([count(b, "Clue"), count(b, "Food"), count(b, "Treasure")]).toEqual([1, 1, 1]);
    expect(IMPLEMENTED_DUMMIES.has("action-amount-replacement")).toBe(true);
  });
  it("two Manufactors: three of each; two Foods with one Manufactor: two of each", () => {
    const b = new RealBoard();
    b.play("Academy Manufactor", 0);
    b.play("Academy Manufactor", 0);
    createTokens(b.game, token("Treasure"), 0, 1);
    expect([count(b, "Clue"), count(b, "Food"), count(b, "Treasure")]).toEqual([3, 3, 3]);
    const c = new RealBoard();
    c.play("Academy Manufactor", 0);
    createTokens(c.game, token("Food"), 0, 2);
    expect([count(c, "Clue"), count(c, "Food"), count(c, "Treasure")]).toEqual([2, 2, 2]);
  });
  it("create a tapped Treasure token: the tokens made with it are tapped too", () => {
    const b = new RealBoard();
    b.play("Academy Manufactor", 0).tapped = true;
    createTokens(b.game, { ...token("Treasure"), enters_tapped: true } as TokenSpec, 0, 1);
    expect(permanents(b.game, 0).map((o) => o.tapped)).toEqual([true, true, true, true]);
  });
  it("Manufactor does not touch other tokens", () => {
    const b = new RealBoard();
    b.play("Academy Manufactor", 0);
    const bear = { $: "TokenSpec", types: CardType.CREATURE, subtypes: ["Bear"], colors: Color.GREEN, power: { $: "Value", constant: 2 }, toughness: { $: "Value", constant: 2 } } as unknown as TokenSpec;
    createTokens(b.game, bear, 0, 1);
    expect([count(b, "Clue"), count(b, "Food"), count(b, "Treasure")]).toEqual([0, 0, 0]);
  });
  it("Bilbo: each Food comes with a Treasure; a Treasure alone gets nothing", () => {
    const b = new RealBoard();
    b.play("Bilbo, Fellow Conspirator", 0);
    createTokens(b.game, token("Food"), 0, 2);
    expect([count(b, "Food"), count(b, "Treasure")]).toEqual([2, 2]);
    createTokens(b.game, token("Treasure"), 0, 1);
    expect([count(b, "Food"), count(b, "Treasure")]).toEqual([2, 3]);
  });
  it("other wordings stay off (Eligeth, Kenessos)", () => {
    expect(understoodWording("action-amount-replacement", "If you would scry a number of cards, draw that many cards instead.")).toBe(false);
  });
});

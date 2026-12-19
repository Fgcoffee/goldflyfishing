// Audit check for nonbasic-lands-are-type (Blood Moon, CR 305.7) with
// Urborg, Tomb of Yawgmoth (CR 613.8a dependency) and Dryad Arbor.
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import { CardType } from "../../src/kernel/enums";
import { RealBoard } from "./real_cards";

describe("audit: Blood Moon with Urborg and Dryad Arbor", () => {
  it("Urborg out first: Blood Moon still applies first (Urborg's ability depends on it), so no land is a Swamp", () => {
    const b = new RealBoard();
    const urborg = b.play("Urborg, Tomb of Yawgmoth", 1);
    const forest = b.play("Forest", 1);
    b.game.epoch += 1;
    expect(b.chars(forest).typeLine.subtypes).toContain("Swamp");
    b.play("Blood Moon", 0);
    b.game.epoch += 1;
    expect(b.chars(urborg).typeLine.subtypes).toEqual(["Mountain"]);
    expect(b.chars(forest).typeLine.subtypes).toEqual(["Forest"]);
  });

  it("Dryad Arbor stays a creature: a Mountain Dryad land creature", () => {
    const b = new RealBoard();
    const arbor = b.play("Dryad Arbor", 1);
    b.play("Blood Moon", 0);
    b.game.epoch += 1;
    const c = b.chars(arbor);
    expect(c.typeLine.types & CardType.CREATURE).toBe(CardType.CREATURE);
    expect(c.typeLine.types & CardType.LAND).toBe(CardType.LAND);
    expect(c.typeLine.subtypes).toContain("Mountain");
    expect(c.typeLine.subtypes).toContain("Dryad");
    expect(c.typeLine.subtypes).not.toContain("Forest");
  });
});

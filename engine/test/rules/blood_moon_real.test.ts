// nonbasic-lands-are-type (CR 305.7, layer 4: CR 613.1d), on real cards:
// Blood Moon ("Nonbasic lands are Mountains.") turns Command Tower into a
// Mountain with only "{T}: Add {R}"; a basic Forest is untouched.
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import { CardType } from "../../src/kernel/enums";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { RealBoard } from "./real_cards";

const manaTexts = (b: RealBoard, o: Parameters<RealBoard["chars"]>[0]) =>
  b.chars(o).abilities.filter((a) => a.effects?.some((e) => Number(e.kind) === 120)).map((a) => String(a.text ?? ""));

describe("nonbasic-lands-are-type: Blood Moon", () => {
  it("Command Tower is a Mountain land that taps for {R} and nothing else; Forest stays a Forest", () => {
    const b = new RealBoard();
    const tower = b.play("Command Tower", 1);
    const forest = b.play("Forest", 1);
    const before = manaTexts(b, tower);
    expect(before.some((t) => /commander/i.test(t))).toBe(true);
    b.play("Blood Moon", 0);
    b.game.epoch += 1;
    const c = b.chars(tower);
    expect(c.typeLine.types).toBe(CardType.LAND);
    expect(c.typeLine.subtypes).toEqual(["Mountain"]);
    const after = manaTexts(b, tower);
    expect(after.some((t) => /commander/i.test(t))).toBe(false);
    expect(after).toEqual(["{T}: Add mana (Mountain)"]); // the Mountain's intrinsic {T}: Add {R} (CR 305.6)
    expect(b.chars(forest).typeLine.subtypes).toEqual(["Forest"]);
    expect(IMPLEMENTED_DUMMIES.has("nonbasic-lands-are-type")).toBe(true);
  });
});

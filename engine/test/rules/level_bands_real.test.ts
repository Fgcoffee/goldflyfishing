// level-band, level-band-pt (CR 711.2a-b), on a real card: Hexdrinker
// (2/1; LEVEL 3-7: 4/4, protection from instants; LEVEL 8+: 6/6,
// protection from everything).
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import { invalidateAllCharacteristics } from "../../src/kernel/game";
import { addCounters } from "../../src/kernel/gameobject";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { RealBoard } from "./real_cards";

describe("level bands: Hexdrinker", () => {
  it("by level counters: 2/1 with nothing; 4/4 with protection from instants at 3; 6/6 with protection from everything at 8", () => {
    const b = new RealBoard();
    const hex = b.play("Hexdrinker", 0);
    const look = () => {
      invalidateAllCharacteristics(b.game);
      const c = b.chars(hex);
      return [c.power, c.toughness, c.abilities.filter((a) => a.keyword === "Protection").map((a) => String(a.text))];
    };
    expect(look()).toEqual([2, 1, []]);
    addCounters(hex, "level", 3);
    expect(look()).toEqual([4, 4, ["Protection from instants"]]);
    addCounters(hex, "level", 5);
    expect(look()).toEqual([6, 6, ["Protection from everything"]]);
    expect(IMPLEMENTED_DUMMIES.has("level-band") && IMPLEMENTED_DUMMIES.has("level-band-pt")).toBe(true);
  });
});

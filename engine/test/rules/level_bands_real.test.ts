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

describe("F102: a copy of a leveler (Clone copying Student of Warfare)", () => {
  it("the copy's bands go by the copy's own level counters: 1/1 at 0, 4/4 double strike at 7", async () => {
    const { Color, Phase, Step } = await import("../../src/kernel/enums");
    const { player } = await import("../../src/kernel/game");
    const { addMana, manaKind } = await import("../../src/rules/cr100_game_concepts/mana_pool");
    const { ActionKind, PassingAgent, perform, settle } = await import("../../src/rules/cr100_game_concepts/priority");
    const { resolveTop } = await import("../../src/rules/cr600_spells_and_abilities/stack");
    const { legalActions } = await import("../../src/rules/legality");
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    b.play("Student of Warfare", 1);
    const clone = b.hand("Clone", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 3);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === clone.id)!;
    expect(perform(b.game, 0, act)).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    const copy = b.game.battlefield.map((id) => b.game.objects.get(id)!).find((o) => o.controller === 0)!;
    const look = () => {
      invalidateAllCharacteristics(b.game);
      const c = b.chars(copy);
      return [c.name, c.power, c.toughness, c.abilities.some((a) => a.keyword === "Double strike" || a.text === "Double strike")];
    };
    expect(look()).toEqual(["Student of Warfare", 1, 1, false]);
    addCounters(copy, "level", 7);
    expect(look()).toEqual(["Student of Warfare", 4, 4, true]);
  });
});

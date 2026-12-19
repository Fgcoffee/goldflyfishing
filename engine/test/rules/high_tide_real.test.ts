// delayed-trigger-for-duration (CR 603.7: a delayed triggered ability made
// as the spell resolves; a mana ability, CR 605.1b), on a real card: High
// Tide ("Until end of turn, whenever a player taps an Island for mana, that
// player adds an additional {U}.").
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { addMana, manaKind, poolTotal } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function tapForMana(b: RealBoard, land: number): number {
  const before = poolTotal(player(b.game, 0).manaPool);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_MANA_ABILITY && a.source === land)!;
  expect(perform(b.game, 0, act)).toBe(true);
  settle(b.game);
  return poolTotal(player(b.game, 0).manaPool) - before;
}

describe("delayed-trigger-for-duration: High Tide", () => {
  it("after High Tide, an Island taps for {U}{U}; a Forest still for one; next turn, one again", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    const islands = [b.play("Island", 0), b.play("Island", 0)];
    const forest = b.play("Forest", 0);
    const tide = b.hand("High Tide", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 1);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === tide.id)!;
    expect(perform(b.game, 0, act)).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    expect(tapForMana(b, islands[0]!.id)).toBe(2);
    expect(tapForMana(b, forest.id)).toBe(1);
    b.game.turn += 1;
    expect(tapForMana(b, islands[1]!.id)).toBe(1);
    expect(IMPLEMENTED_DUMMIES.has("delayed-trigger-for-duration")).toBe(true);
  });
});

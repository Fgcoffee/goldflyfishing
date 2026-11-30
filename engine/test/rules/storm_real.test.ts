// keyword-storm (rules/dummies.ts), on real cards: Grapeshot copies itself
// once for each spell cast before it this turn (CR 702.40a).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function board(): RealBoard {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}
function castAt(b: RealBoard, card: GameObject, target: number): void {
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(act).toBeDefined();
  expect(perform(b.game, 0, { ...act, targets: [[target]] })).toBe(true);
  settle(b.game);
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  for (let i = 0; i < 30 && b.game.stack.length > 0; i += 1) {
    resolveTop(b.game);
    settle(b.game);
  }
}
const PLAYER_1 = -2; // target encoding for player 1 (isPlayerTarget)

describe("storm", () => {
  it("Grapeshot after two other spells: three 1-damage hits", () => {
    const b = board();
    b.game.spellsCastThisTurn = 2; // two spells cast before it this turn
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 2);
    castAt(b, b.hand("Grapeshot", 0), PLAYER_1);
    expect(b.game.stack).toHaveLength(2); // Grapeshot and its storm trigger
    resolveAll(b);
    expect(b.game.players.reduce((t, p) => t + p.life, 0)).toBe(80 - 3);
  });

  it("the turn's first spell: no copies", () => {
    const b = board();
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 2);
    castAt(b, b.hand("Grapeshot", 0), PLAYER_1);
    expect(b.game.stack).toHaveLength(1);
    resolveAll(b);
    expect(b.game.players.reduce((t, p) => t + p.life, 0)).toBe(80 - 1);
    expect(IMPLEMENTED_DUMMIES.has("keyword-storm")).toBe(true);
  });
});

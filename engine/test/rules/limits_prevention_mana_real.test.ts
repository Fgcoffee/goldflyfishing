// spell-count-limit (CR 101.2, 601.3), damage-cant-be-prevented (CR 615.12),
// mana-production-multiplied (CR 106.12b), on real cards: Arcane
// Laboratory, Everlasting Torment, Mana Reflection, Nyxbloom Ancient.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { playerTarget } from "../../src/kernel/ids";
import { addMana, manaKind, poolTotal } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function board(active = 0): RealBoard {
  const b = new RealBoard();
  b.game.activePlayer = active;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
function bolt(b: RealBoard, by: number, at: number): boolean {
  const card = b.hand("Lightning Bolt", by);
  addMana(player(b.game, by).manaPool, manaKind(Color.RED), 1);
  const act = legalActions(b.game, by).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  if (act === undefined) return false;
  expect(perform(b.game, by, { ...act, targets: [[playerTarget(at)]] })).toBe(true);
  settle(b.game);
  return true;
}

describe("spell-count-limit: Arcane Laboratory", () => {
  it("one spell a turn: the second Bolt can't be cast", () => {
    const b = board();
    b.play("Arcane Laboratory", 1);
    expect(bolt(b, 0, 1)).toBe(true);
    resolveAll(b);
    expect(bolt(b, 0, 1)).toBe(false);
    expect(IMPLEMENTED_DUMMIES.has("spell-count-limit")).toBe(true);
  });
});

describe("damage-cant-be-prevented: Everlasting Torment", () => {
  it("Circle of Protection: Red's shield prevents nothing", () => {
    for (const torment of [false, true]) {
      const b = board(1);
      if (torment) b.play("Everlasting Torment", 1);
      const circle = b.play("Circle of Protection: Red", 0);
      const life = player(b.game, 0).life;
      bolt(b, 1, 0);
      addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 1);
      const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === circle.id)!;
      expect(perform(b.game, 0, act)).toBe(true);
      resolveAll(b);
      expect(player(b.game, 0).life).toBe(torment ? life - 3 : life);
    }
    expect(IMPLEMENTED_DUMMIES.has("damage-cant-be-prevented")).toBe(true);
  });
});

describe("mana-production-multiplied: Mana Reflection, Nyxbloom Ancient", () => {
  it("a Forest taps for two under Mana Reflection, six under both", () => {
    for (const [cards, want] of [[["Mana Reflection"], 2], [["Mana Reflection", "Nyxbloom Ancient"], 6]] as const) {
      const b = board();
      for (const c of cards) b.play(c, 0);
      const forest = b.play("Forest", 0);
      const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_MANA_ABILITY && a.source === forest.id)!;
      expect(perform(b.game, 0, act)).toBe(true);
      expect(poolTotal(player(b.game, 0).manaPool)).toBe(want);
    }
    expect(IMPLEMENTED_DUMMIES.has("mana-production-multiplied")).toBe(true);
  });
});

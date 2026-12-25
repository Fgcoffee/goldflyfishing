// keyword-gravestorm (rules/dummies.ts putStormTriggers), on a real card:
// Follow the Bodies ("Gravestorm. Investigate."). Cast after two permanents
// went to the graveyard this turn, it is copied twice (CR 702.69a).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { permanents, player } from "../../src/kernel/game";
import { destroy } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function cluesAfterCasting(dead: number): number {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  for (let i = 0; i < dead; i += 1) destroy(b.game, b.play("Grizzly Bears", 1));
  const card = b.hand("Follow the Bodies", 0);
  addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 1);
  addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 2);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(perform(b.game, 0, act)).toBe(true);
  settle(b.game);
  for (let guard = 0; b.game.stack.length > 0 && guard < 20; guard += 1) {
    resolveTop(b.game);
    settle(b.game);
  }
  return permanents(b.game, 0).filter((o) => characteristicsOf(b.game, o).name === "Clue Token").length;
}

describe("gravestorm: Follow the Bodies", () => {
  it("two permanents died this turn: the spell and two copies investigate", () => {
    expect(cluesAfterCasting(2)).toBe(3);
    expect(IMPLEMENTED_DUMMIES.has("keyword-gravestorm")).toBe(true);
  });
  it("none died: one Clue", () => {
    expect(cluesAfterCasting(0)).toBe(1);
  });
});

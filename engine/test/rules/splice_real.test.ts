// keyword-splice (rules/dummies.ts), on a real card: Desperate Ritual ("Add
// {R}{R}{R}. Splice onto Arcane {1}{R}"). Cast one with another in hand and
// enough mana: the second is spliced, the spell adds six, and the second card
// stays in hand (CR 702.47a-b).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { addMana, amountOfColor, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function castRitual(manaAvailable: number): { red: number; secondInHand: boolean } {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  const first = b.hand("Desperate Ritual", 0);
  const second = b.hand("Desperate Ritual", 0);
  addMana(player(b.game, 0).manaPool, manaKind(Color.RED), manaAvailable);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === first.id)!;
  expect(perform(b.game, 0, act)).toBe(true);
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
  return { red: amountOfColor(player(b.game, 0).manaPool, Color.RED), secondInHand: second.zone === Zone.HAND && !second.supersededBy };
}

describe("splice: Desperate Ritual", () => {
  it("with {1}{R} more, the second is spliced: six red from four spent, the second still in hand", () => {
    expect(castRitual(4)).toEqual({ red: 6, secondInHand: true });
  });
  it("with only the spell's own cost, no splice: three red", () => {
    expect(castRitual(2)).toEqual({ red: 3, secondInHand: true });
    expect(IMPLEMENTED_DUMMIES.has("keyword-splice")).toBe(true);
  });
});

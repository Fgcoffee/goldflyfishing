// doesnt-untap-next-untap-step (CR 502.3: "effects can keep one or more of a
// player's permanents from untapping"), on a real card: Frost Breath ("Tap up
// to two target creatures. Those creatures don't untap during their
// controller's next untap step."). One untap step of freeze, then they untap.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { DEFAULT_TURN_OPTIONS, turnBasedActions } from "../../src/rules/cr500_turn_structure/turn";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function untapStepOf(b: RealBoard, active: number): void {
  b.game.activePlayer = active;
  b.game.phase = Phase.BEGINNING;
  b.game.step = Step.UNTAP;
  turnBasedActions(b.game, Step.UNTAP, DEFAULT_TURN_OPTIONS);
}

describe("doesnt-untap-next-untap-step: Frost Breath", () => {
  it("the tapped creatures miss their controller's next untap step, then untap", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    const bears = [b.play("Grizzly Bears", 1), b.play("Grizzly Bears", 1)];
    const card = b.hand("Frost Breath", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 2);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
    expect(perform(b.game, 0, { ...act, targets: [bears.map((x) => x.id)] })).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    expect(bears.map((x) => x.tapped)).toEqual([true, true]);
    untapStepOf(b, 0); // not their controller's untap step: nothing used up
    untapStepOf(b, 1);
    expect(bears.map((x) => x.tapped)).toEqual([true, true]);
    untapStepOf(b, 1);
    expect(bears.map((x) => x.tapped)).toEqual([false, false]);
    expect(IMPLEMENTED_DUMMIES.has("doesnt-untap-next-untap-step")).toBe(true);
  });
});

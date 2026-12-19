// triggers-additional-time (CR 603.2d), on real cards: Isshin, Two Heavens
// as One ("If a creature attacking causes a triggered ability of a permanent
// you control to trigger, that ability triggers an additional time.") with
// Audacious Thief ("Whenever this creature attacks, you draw a card and you lose 1 life.").
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Phase, Step } from "../../src/kernel/enums";
import { PassingAgent } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { additionalTimeOf, IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { RealBoard } from "./real_cards";

function hellriderTriggers(isshin: boolean): number {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  if (isshin) b.play("Isshin, Two Heavens as One", 0);
  const hellrider = b.play("Audacious Thief", 0);
  b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[hellrider.id, 1]]) }));
  declareAttackers(b.game);
  return b.game.pendingTriggers.filter((t) => (t as { source: number }).source === hellrider.id).length;
}

function aranaTriggers(isshin: boolean): number {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  if (isshin) b.play("Isshin, Two Heavens as One", 0);
  const arana = b.play("Araña, Heart of the Spider", 0);
  const bears = b.play("Grizzly Bears", 0);
  b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[bears.id, 1]]) }));
  declareAttackers(b.game);
  return b.game.pendingTriggers.filter((t) => (t as { source: number }).source === arana.id).length;
}

describe("triggers-additional-time: Isshin", () => {
  it("F104: a \"whenever you attack\" trigger (Araña) also triggers an additional time", () => {
    expect([aranaTriggers(false), aranaTriggers(true)]).toEqual([1, 2]);
  });
  it("Audacious Thief attacking: its trigger twice with Isshin, once without", () => {
    expect([hellriderTriggers(false), hellriderTriggers(true)]).toEqual([1, 2]);
    expect(IMPLEMENTED_DUMMIES.has("triggers-additional-time")).toBe(true);
  });
  it("the wordings read: attacking, drawing, gaining life, casting an instant or sorcery, turning face up", () => {
    for (const cause of ["a creature attacking", "a player drawing a card", "you gaining life", "you casting or copying an instant or sorcery spell", "turning a face-down permanent face up"]) {
      expect(additionalTimeOf(`If ${cause} causes a triggered ability of a permanent you control to trigger, that ability triggers an additional time.`)).not.toBeNull();
    }
    expect(additionalTimeOf("If a triggered ability of a permanent you control but don't own triggers, that ability triggers an additional time.")).toBeNull();
  });
});

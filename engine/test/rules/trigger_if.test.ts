// F98, agreed with the parser: TriggerCondition.trigger_if is checked only as
// the event happens (CR 603.2), never on resolution (unlike intervening_if,
// CR 603.4). Audacious Thief's attack trigger, with a trigger_if added.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { Ability } from "../../src/ir";
import { Phase, Step } from "../../src/kernel/enums";
import { PassingAgent } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { RealBoard, REAL_ABILITIES } from "./real_cards";

function triggers(conditionKind: number): number {
  const b = new RealBoard();
  b.game.abilityProvider = {
    abilitiesFor: (card, face) =>
      REAL_ABILITIES.abilitiesFor(card, face).map((a) => (a.trigger ? ({ ...a, trigger: { ...a.trigger, trigger_if: { $: "Condition", kind: conditionKind } } } as Ability) : a)),
  };
  b.game.activePlayer = 0;
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  const thief = b.play("Audacious Thief", 0);
  b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[thief.id, 1]]) }));
  declareAttackers(b.game);
  return b.game.pendingTriggers.length;
}

describe("trigger_if (F98)", () => {
  it("a trigger_if that holds lets it trigger; one that doesn't stops it", () => {
    expect([triggers(0), triggers(1)]).toEqual([1, 0]); // ConditionKind ALWAYS = 0, NEVER = 1
  });
});

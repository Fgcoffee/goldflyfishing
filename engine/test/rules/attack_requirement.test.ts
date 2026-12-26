// "Creatures your opponents control attack this turn if able" (CR 508.1d, 611.2c):
// DUMMY rule "attacks-this-turn-if-able" with `targets`, settled on the objects as it resolves.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { Effect } from "../../src/ir";
import { Phase, Step } from "../../src/kernel/enums";
import { PassingAgent } from "../../src/rules/cr100_game_concepts/priority";
import { attackers, declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { execute, newResolution } from "../../src/rules/cr600_spells_and_abilities/resolve";
import { attacksThisTurnIfAble } from "../../src/rules/dummies";
import { ir } from "../../src/rules/ir_read";
import { RealBoard } from "./real_cards";

const requirement = (text: string) =>
  ({ $: "Effect", kind: ir("EffectKind.DUMMY"), rule: "attacks-this-turn-if-able", targets: { $: "TargetSpec", remembered: true }, text }) as unknown as Effect;

function resolveOn(b: RealBoard, ids: number[], text = "Target creature attacks this turn if able."): void {
  const r = newResolution(b.game, -1 as never, 0);
  r.remembered = ids;
  execute(r, [requirement(text)]);
}

function combat(b: RealBoard): void {
  b.game.activePlayer = 1;
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  declareAttackers(b.game);
}

describe("attacks this turn if able: settled as it resolves", () => {
  it("the creature attacks though its controller declares none", () => {
    const b = new RealBoard();
    const bears = b.play("Grizzly Bears", 1);
    const other = b.play("Grizzly Bears", 1);
    resolveOn(b, [bears.id]);
    expect(attacksThisTurnIfAble(b.game, bears)).toBe(true);
    combat(b);
    expect(attackers(b.game).has(bears.id)).toBe(true);
    expect(attackers(b.game).has(other.id)).toBe(false); // must not apply to the rest
  });
  it("a creature that comes later is not bound (CR 611.2c); the requirement ends with the turn", () => {
    const b = new RealBoard();
    const bears = b.play("Grizzly Bears", 1);
    resolveOn(b, [bears.id], "Creatures your opponents control attack this turn if able.");
    const later = b.play("Grizzly Bears", 1);
    expect(attacksThisTurnIfAble(b.game, later)).toBe(false);
    b.game.turnHistory.clear(); // a new turn
    expect(attacksThisTurnIfAble(b.game, bears)).toBe(false);
  });
});

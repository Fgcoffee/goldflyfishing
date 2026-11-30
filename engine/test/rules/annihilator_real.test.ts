// keyword-annihilator (rules/dummies.ts), on a real card: Ulamog's Crusher
// (annihilator 2). Whenever it attacks, the defending player sacrifices two
// permanents (CR 702.86a).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { PassingAgent, settle } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { RealBoard } from "./real_cards";

describe("annihilator: Ulamog's Crusher", () => {
  it("attacks: the defending player sacrifices two permanents; the attacker's own are untouched", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    const crusher = b.play("Ulamog's Crusher", 0);
    crusher.summoningSick = false;
    const mine = b.play("Forest", 0);
    const theirs = [b.play("Forest", 1), b.play("Island", 1), b.play("Grizzly Bears", 1)];
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[crusher.id, 1]]) }));
    b.game.agents.set(1, new PassingAgent());
    declareAttackers(b.game);
    settle(b.game);
    for (let i = 0; i < 10 && b.game.stack.length > 0; i += 1) {
      resolveTop(b.game);
      settle(b.game);
    }
    expect(theirs.filter((o) => o.zone === Zone.BATTLEFIELD && !o.supersededBy)).toHaveLength(1);
    expect(mine.zone).toBe(Zone.BATTLEFIELD);
    expect(IMPLEMENTED_DUMMIES.has("keyword-annihilator")).toBe(true);
  });
});

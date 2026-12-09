// F78: "<player> exiles the top N cards of their library" is EXILE with
// `players`, `amount` and `from_zone: LIBRARY`, and no `targets` (CR 406.3,
// 701.13). It must exile those cards, not fall back to the source. Ulamog, the
// Ceaseless Hunger: whenever it attacks, defending player exiles the top
// twenty cards of their library.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player } from "../../src/kernel/game";
import { PassingAgent, settle } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { realCard, RealBoard } from "./real_cards";

describe("F78: exile the top N cards of a library", () => {
  it("Ulamog attacks: the defending player exiles twenty cards from their library, and Ulamog stays", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    const ulamog = b.play("Ulamog, the Ceaseless Hunger", 0);
    for (let i = 0; i < 25; i += 1) createObject(b.game, realCard("Island"), 1, Zone.LIBRARY);
    for (let i = 0; i < 5; i += 1) createObject(b.game, realCard("Forest"), 0, Zone.LIBRARY);
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[ulamog.id, 1]]) }));
    b.game.agents.set(1, new PassingAgent());
    declareAttackers(b.game);
    settle(b.game);
    for (let i = 0; i < 10 && b.game.stack.length > 0; i += 1) {
      resolveTop(b.game);
      settle(b.game);
    }
    expect(ulamog.zone).toBe(Zone.BATTLEFIELD);
    expect(ulamog.supersededBy).toBeFalsy();
    expect(player(b.game, 1).library).toHaveLength(5);
    expect(player(b.game, 0).library).toHaveLength(5); // the attacker's own library untouched
    expect(b.game.exile.filter((id) => b.game.objects.get(id)!.owner === 1)).toHaveLength(20);
  });
});

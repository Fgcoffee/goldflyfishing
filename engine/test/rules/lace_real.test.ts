// lace-colour (CR 105.3, 613.1e, 611.2a), on a real card: Chaoslace
// ("Target spell or permanent becomes red."): Grizzly Bears becomes red, and
// stays red (no duration).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { expireAtCleanup } from "../../src/rules/cr600_spells_and_abilities/durations";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

describe("lace-colour: Chaoslace", () => {
  it("Grizzly Bears becomes red, still after the cleanup step", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    const bears = b.play("Grizzly Bears", 1);
    expect(b.chars(bears).colors).toBe(Color.GREEN);
    const lace = b.hand("Chaoslace", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === lace.id)!;
    expect(act).toBeDefined();
    expect(perform(b.game, 0, { ...act, targets: [[bears.id]] })).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    b.game.epoch += 1;
    expect(b.chars(bears).colors).toBe(Color.RED);
    expireAtCleanup(b.game);
    b.game.epoch += 1;
    expect(b.chars(bears).colors).toBe(Color.RED);
    expect(IMPLEMENTED_DUMMIES.has("lace-colour")).toBe(true);
  });
});

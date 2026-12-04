// keyword-plot (rules/dummies.ts), on a real card: Highway Robbery (plot
// {1}{R}). From the hand as a sorcery: exiled, plotted; on a later turn it may
// be cast without paying its mana cost (CR 702.170a-d).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, RealBoard } from "./real_cards";

function now(game: Game, o: GameObject): GameObject {
  while (o.supersededBy && game.objects.has(o.supersededBy)) o = game.objects.get(o.supersededBy)!;
  return o;
}
function resolveAll(game: Game): void {
  settle(game);
  while (game.stack.length > 0) {
    resolveTop(game);
    settle(game);
  }
}

describe("plot: Highway Robbery", () => {
  it("plotted for {1}{R}; not castable this turn; next turn cast for free", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    for (let i = 0; i < 4; i += 1) createObject(b.game, realCard("Forest"), 0, Zone.LIBRARY);
    const robbery = b.hand("Highway Robbery", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 1);
    const plotAct = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === robbery.id)!;
    expect(plotAct).toBeDefined();
    expect(perform(b.game, 0, plotAct)).toBe(true);
    resolveAll(b.game);
    const plotted = now(b.game, robbery);
    expect(plotted.zone).toBe(Zone.EXILE);
    const casts = () => legalActions(b.game, 0).filter((a) => a.kind === ActionKind.CAST_SPELL && a.source === plotted.id);
    expect(casts()).toHaveLength(0); // the turn it was plotted
    b.game.turn += 1; // a later turn, no mana at all
    expect(casts().length).toBeGreaterThan(0);
    expect(perform(b.game, 0, casts()[0]!)).toBe(true);
    expect(IMPLEMENTED_DUMMIES.has("keyword-plot")).toBe(true);
  });
});

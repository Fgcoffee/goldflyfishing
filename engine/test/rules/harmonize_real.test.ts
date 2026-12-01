// keyword-harmonize (rules/dummies.ts), on a real card: Winternight Stories.
// Cast from the graveyard for its harmonize cost {4}{U}, then exiled as it
// leaves the stack (CR 702.180a). The tap-a-creature reduction isn't offered yet.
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

describe("harmonize: Winternight Stories", () => {
  it("cast from the graveyard for {4}{U}, then exiled", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    for (let i = 0; i < 5; i += 1) createObject(b.game, realCard("Forest"), 0, Zone.LIBRARY);
    const stories = createObject(b.game, realCard("Winternight Stories"), 0, Zone.GRAVEYARD);
    const casts = () => legalActions(b.game, 0).filter((a) => a.kind === ActionKind.CAST_SPELL && a.source === stories.id);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 3);
    expect(casts()).toHaveLength(0); // {4}{U} is five
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 1);
    const act = casts()[0]!;
    expect(act).toBeDefined();
    expect(perform(b.game, 0, act)).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    expect(now(b.game, stories).zone).toBe(Zone.EXILE);
    expect(IMPLEMENTED_DUMMIES.has("keyword-harmonize")).toBe(true);
  });
});

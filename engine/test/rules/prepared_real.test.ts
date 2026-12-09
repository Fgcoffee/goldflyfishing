// prepared (rules/dummies.ts, cr700_additional_rules/preparation.ts), on a
// real card: Studious First-Year // Rampant Growth ("This creature enters
// prepared"). It enters prepared: a copy of Rampant Growth waits in exile for
// its controller to cast (CR 722.3a, 722.3c).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { isPrepared } from "../../src/rules/cr700_additional_rules/preparation";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function now(game: Game, o: GameObject): GameObject {
  while (o.supersededBy && game.objects.has(o.supersededBy)) o = game.objects.get(o.supersededBy)!;
  return o;
}

describe("prepared: Studious First-Year", () => {
  it("enters prepared: a castable copy of Rampant Growth waits in exile", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    const card = b.hand("Studious First-Year // Rampant Growth", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.GREEN), 1);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
    expect(perform(b.game, 0, act)).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    const creature = now(b.game, card);
    expect(creature.zone).toBe(Zone.BATTLEFIELD);
    expect(isPrepared(b.game, creature.id)).toBe(true);
    const copy = b.game.exile.map((id) => b.game.objects.get(id)!).find((o) => o.prepareCopyOf === creature.id);
    expect(copy).toBeDefined();
    addMana(player(b.game, 0).manaPool, manaKind(Color.GREEN), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 1);
    expect(legalActions(b.game, 0).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === copy!.id)).toBe(true);
    expect(IMPLEMENTED_DUMMIES.has("prepared")).toBe(true);
  });
});

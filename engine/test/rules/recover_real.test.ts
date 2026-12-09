// keyword-recover (rules/dummies.ts), on a real card: Icefall (recover
// {R}{R}). When a creature is put into its owner's graveyard from the
// battlefield: pay and return Icefall to hand, or exile it (CR 702.59a).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { destroy } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { PassingAgent, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { realCard, RealBoard } from "./real_cards";

function now(game: Game, o: GameObject): GameObject {
  while (o.supersededBy && game.objects.has(o.supersededBy)) o = game.objects.get(o.supersededBy)!;
  return o;
}
function creatureDies(redMana: number): Zone {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  const icefall = createObject(b.game, realCard("Icefall"), 0, Zone.GRAVEYARD);
  addMana(player(b.game, 0).manaPool, manaKind(Color.RED), redMana);
  destroy(b.game, b.play("Grizzly Bears", 0));
  settle(b.game);
  for (let i = 0; i < 10 && b.game.stack.length > 0; i += 1) {
    resolveTop(b.game);
    settle(b.game);
  }
  return now(b.game, icefall).zone;
}

describe("recover: Icefall", () => {
  it("a creature of mine dies and {R}{R} is there: Icefall returns to my hand", () => expect(creatureDies(2)).toBe(Zone.HAND));
  it("can't pay: Icefall is exiled", () => {
    expect(creatureDies(0)).toBe(Zone.EXILE);
    expect(IMPLEMENTED_DUMMIES.has("keyword-recover")).toBe(true);
  });
});

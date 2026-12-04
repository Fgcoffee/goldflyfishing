// keyword-miracle (rules/dummies.ts), on a real card: Reforge the Soul
// (miracle {1}{R}). Drawn as its owner's first card this turn, a trigger; as
// it resolves the card may be cast for its miracle cost (CR 702.94a).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { draw } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, RealBoard } from "./real_cards";

function now(game: Game, o: GameObject): GameObject {
  while (o.supersededBy && game.objects.has(o.supersededBy)) o = game.objects.get(o.supersededBy)!;
  return o;
}
function setUp(mana: number, drawnAlready: number): [RealBoard, GameObject] {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.BEGINNING;
  b.game.step = Step.DRAW;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  for (let i = 0; i < 10; i += 1) createObject(b.game, realCard("Forest"), 0, Zone.LIBRARY);
  const reforge = createObject(b.game, realCard("Reforge the Soul"), 0, Zone.LIBRARY);
  const lib = player(b.game, 0).library;
  lib.splice(lib.indexOf(reforge.id), 1);
  lib.unshift(reforge.id); // on top
  player(b.game, 0).cardsDrawnThisTurn = drawnAlready;
  addMana(player(b.game, 0).manaPool, manaKind(Color.RED), Math.min(mana, 1));
  addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), Math.max(0, mana - 1));
  draw(b.game, 0, 1);
  settle(b.game);
  return [b, reforge];
}

describe("miracle: Reforge the Soul", () => {
  it("the first card drawn this turn, with {1}{R}: cast for its miracle cost during the draw step", () => {
    const [b, reforge] = setUp(2, 0);
    expect(b.game.stack).toHaveLength(1); // the miracle trigger
    resolveTop(b.game);
    settle(b.game);
    expect(now(b.game, reforge).zone).toBe(Zone.STACK); // cast
    expect(player(b.game, 0).manaPool.buckets.size).toBe(0); // {1}{R} spent
  });
  it("the second card drawn this turn: no trigger", () => {
    const [b] = setUp(2, 1);
    expect(b.game.stack).toHaveLength(0);
  });
  it("not enough mana: it stays in hand, and the miracle cost isn't offered later", () => {
    const [b, reforge] = setUp(1, 0);
    resolveTop(b.game);
    settle(b.game);
    expect(now(b.game, reforge).zone).toBe(Zone.HAND);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 1);
    expect(legalActions(b.game, 0).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === now(b.game, reforge).id && a.alternativeCost >= 0)).toBe(false);
    expect(IMPLEMENTED_DUMMIES.has("keyword-miracle")).toBe(true);
  });
});

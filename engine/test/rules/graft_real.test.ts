// keyword-graft (rules/dummies.ts), on a real card: Plaxcaster Frogling
// (graft 3, a 0/0). It enters with three +1/+1 counters; when another
// creature enters, a counter may move onto it (CR 702.58a) - only when the
// agent chooses.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player, type Game } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function now(game: Game, o: GameObject): GameObject {
  while (o.supersededBy && game.objects.has(o.supersededBy)) o = game.objects.get(o.supersededBy)!;
  return o;
}
function cast(b: RealBoard, name: string, mana: [number, number][]): GameObject {
  const card = b.hand(name, 0);
  for (const [c, n] of mana) addMana(player(b.game, 0).manaPool, manaKind(c), n);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(act).toBeDefined();
  expect(perform(b.game, 0, act)).toBe(true);
  settle(b.game);
  for (let i = 0; i < 20 && b.game.stack.length > 0; i += 1) {
    resolveTop(b.game);
    settle(b.game);
  }
  return now(b.game, card);
}
function board(grafts: boolean): RealBoard {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  b.game.agents.set(0, Object.assign(new PassingAgent(), grafts ? { chooseGraft: () => true } : {}));
  b.game.agents.set(1, new PassingAgent());
  return b;
}

describe("graft: Plaxcaster Frogling", () => {
  it("enters with three +1/+1 counters (it lives); moves one onto a later creature when the agent chooses", () => {
    const b = board(true);
    const frog = cast(b, "Plaxcaster Frogling", [[Color.GREEN, 1], [Color.BLUE, 1], [Color.NONE, 1]]);
    expect(frog.zone).toBe(Zone.BATTLEFIELD);
    expect(counterCount(frog, "+1/+1")).toBe(3);
    const bears = cast(b, "Grizzly Bears", [[Color.GREEN, 1], [Color.NONE, 1]]);
    expect([counterCount(frog, "+1/+1"), counterCount(bears, "+1/+1")]).toEqual([2, 1]);
  });
  it("by default (a 'may'), no counter moves", () => {
    const b = board(false);
    const frog = cast(b, "Plaxcaster Frogling", [[Color.GREEN, 1], [Color.BLUE, 1], [Color.NONE, 1]]);
    const bears = cast(b, "Grizzly Bears", [[Color.GREEN, 1], [Color.NONE, 1]]);
    expect([counterCount(frog, "+1/+1"), counterCount(bears, "+1/+1")]).toEqual([3, 0]);
    expect(IMPLEMENTED_DUMMIES.has("keyword-graft")).toBe(true);
  });
});

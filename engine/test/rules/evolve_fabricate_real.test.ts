// keyword-evolve and keyword-fabricate (rules/dummies.ts), on real cards:
// Gyre Sage (evolve, CR 702.100a) and Angel of Invention (fabricate 2, CR 702.123a).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function board(): RealBoard {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}
function castAndResolve(b: RealBoard, card: GameObject, mana: [number, number][]): void {
  for (const [colour, n] of mana) addMana(player(b.game, 0).manaPool, manaKind(colour), n);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(act).toBeDefined();
  expect(perform(b.game, 0, act)).toBe(true);
  settle(b.game);
  for (let i = 0; i < 20 && b.game.stack.length > 0; i += 1) {
    resolveTop(b.game);
    settle(b.game);
  }
}
const pt = (b: RealBoard, o: GameObject) => [b.chars(o).power, b.chars(o).toughness];

describe("evolve: Gyre Sage", () => {
  it("a bigger creature enters: a +1/+1 counter; a smaller one: none", () => {
    const b = board();
    const sage = b.play("Gyre Sage", 0); // 1/2
    castAndResolve(b, b.hand("Hill Giant", 0), [[Color.RED, 1], [Color.NONE, 3]]); // 3/3
    expect(counterCount(sage, "+1/+1")).toBe(1);
    expect(pt(b, sage)).toEqual([2, 3]);
    castAndResolve(b, b.hand("Grizzly Bears", 0), [[Color.GREEN, 1], [Color.NONE, 1]]); // 2/2: not bigger than 2/3
    expect(counterCount(sage, "+1/+1")).toBe(1);
  });
});

describe("fabricate: Angel of Invention", () => {
  it("enters with two +1/+1 counters", () => {
    const b = board();
    const angel = b.hand("Angel of Invention", 0);
    castAndResolve(b, angel, [[Color.WHITE, 2], [Color.NONE, 3]]);
    let onBattlefield = angel;
    while (onBattlefield.supersededBy && b.game.objects.has(onBattlefield.supersededBy)) onBattlefield = b.game.objects.get(onBattlefield.supersededBy)!;
    expect(counterCount(onBattlefield, "+1/+1")).toBe(2);
    expect(IMPLEMENTED_DUMMIES.has("keyword-evolve") && IMPLEMENTED_DUMMIES.has("keyword-fabricate")).toBe(true);
  });
});

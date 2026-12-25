// keyword-sunburst, keyword-training and keyword-for-mirrodin (rules/dummies.ts),
// on real cards: Etched Oracle (CR 702.44a), Hopeful Initiate (702.149a) and
// Bladehold War-Whip (702.163a).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player, type Game } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function now(game: Game, o: GameObject): GameObject {
  while (o.supersededBy && game.objects.has(o.supersededBy)) o = game.objects.get(o.supersededBy)!;
  return o;
}
function resolveAll(game: Game): void {
  settle(game);
  for (let i = 0; i < 20 && game.stack.length > 0; i += 1) {
    resolveTop(game);
    settle(game);
  }
}
function castAndResolve(b: RealBoard, name: string, mana: [number, number][]): GameObject {
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  const card = b.hand(name, 0);
  for (const [c, n] of mana) addMana(player(b.game, 0).manaPool, manaKind(c), n);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(act).toBeDefined();
  expect(perform(b.game, 0, act)).toBe(true);
  resolveAll(b.game);
  return now(b.game, card);
}

describe("sunburst: Etched Oracle", () => {
  it("cast with white, blue, black and red: four +1/+1 counters", () => {
    const b = new RealBoard();
    const oracle = castAndResolve(b, "Etched Oracle", [[Color.WHITE, 1], [Color.BLUE, 1], [Color.BLACK, 1], [Color.RED, 1]]);
    expect(counterCount(oracle, "+1/+1")).toBe(4);
  });
  it("cast with colorless mana: none", () => {
    const b = new RealBoard();
    const oracle = castAndResolve(b, "Etched Oracle", [[Color.NONE, 4]]);
    expect(counterCount(oracle, "+1/+1")).toBe(0);
  });
});

describe("training: Hopeful Initiate", () => {
  it("attacking with a bigger creature: a +1/+1 counter; alone: none", () => {
    const attack = (withGiant: boolean): number => {
      const b = new RealBoard();
      b.game.activePlayer = 0;
      b.game.phase = Phase.COMBAT;
      b.game.step = Step.DECLARE_ATTACKERS;
      const initiate = b.play("Hopeful Initiate", 0);
      const giant = withGiant ? b.play("Hill Giant", 0) : null;
      const attackers = new Map([[initiate.id, 1], ...(giant ? [[giant.id, 1] as [number, number]] : [])]);
      b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => attackers }));
      b.game.agents.set(1, new PassingAgent());
      declareAttackers(b.game);
      resolveAll(b.game);
      return counterCount(initiate, "+1/+1");
    };
    expect(attack(true)).toBe(1);
    expect(attack(false)).toBe(0);
  });
});

describe("For Mirrodin!: Bladehold War-Whip", () => {
  it("enters with a 2/2 red Rebel token, attached to it", () => {
    const b = new RealBoard();
    const whip = castAndResolve(b, "Bladehold War-Whip", [[Color.RED, 1], [Color.WHITE, 1], [Color.NONE, 1]]);
    const rebel = b.game.battlefield.map((id) => b.game.objects.get(id)!).find((o) => (o.card as { name?: string }).name === "Rebel Token");
    expect(rebel).toBeDefined();
    expect(whip.attachedTo).toBe(rebel!.id);
    expect(["keyword-sunburst", "keyword-training", "keyword-for-mirrodin"].every((k) => IMPLEMENTED_DUMMIES.has(k))).toBe(true);
  });
});

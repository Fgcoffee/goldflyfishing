// keyword-champion and keyword-compleated (rules/dummies.ts), on real cards:
// Changeling Hero (champion a creature, CR 702.72a) and Vraska, Betrayal's
// Sting (compleated, CR 702.150a). Both drawbacks: off, the cards played
// stronger than printed.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player, type Game } from "../../src/kernel/game";
import { addCounters, counterCount, type GameObject } from "../../src/kernel/gameobject";
import { destroy } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { compleatedEnters, IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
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
function castHero(withBears: boolean): [RealBoard, GameObject, GameObject | null] {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  const bears = withBears ? b.play("Grizzly Bears", 0) : null;
  const hero = b.hand("Changeling Hero", 0);
  addMana(player(b.game, 0).manaPool, manaKind(Color.WHITE), 1);
  addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 4); // {4}{W}
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === hero.id)!;
  expect(act).toBeDefined();
  expect(perform(b.game, 0, act)).toBe(true);
  resolveAll(b.game);
  return [b, now(b.game, hero), bears];
}

describe("champion: Changeling Hero", () => {
  it("enters: another creature is exiled; when the Hero leaves, it returns", () => {
    const [b, hero, bears] = castHero(true);
    expect(hero.zone).toBe(Zone.BATTLEFIELD);
    expect(now(b.game, bears!).zone).toBe(Zone.EXILE);
    destroy(b.game, hero);
    resolveAll(b.game);
    expect(now(b.game, bears!).zone).toBe(Zone.BATTLEFIELD);
  });
  it("nothing to champion: the Hero is sacrificed", () => {
    const [, hero] = castHero(false);
    expect(hero.zone).toBe(Zone.GRAVEYARD);
  });
});

describe("compleated: Vraska, Betrayal's Sting", () => {
  it("two fewer loyalty for each Phyrexian symbol paid with life", () => {
    const b = new RealBoard();
    const vraska = b.play("Vraska, Betrayal's Sting", 0);
    addCounters(vraska, "loyalty", 6);
    vraska.phyrexianPaidWithLife = 1;
    compleatedEnters(b.game, vraska);
    expect(counterCount(vraska, "loyalty")).toBe(4);
    expect(IMPLEMENTED_DUMMIES.has("keyword-champion") && IMPLEMENTED_DUMMIES.has("keyword-compleated")).toBe(true);
  });
});

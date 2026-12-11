// keyword-soulbond (CR 702.95a: "two triggered abilities"), on a real card:
// Tandem Lookout ("Soulbond. As long as Tandem Lookout is paired with another
// creature, each of those creatures has 'Whenever this creature deals damage
// to an opponent, draw a card.'"). Both triggers pair; the pair shares the text.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { isStillPaired } from "../../src/rules/cr700_additional_rules/soulbond";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function now(game: Game, o: GameObject): GameObject {
  while (o.supersededBy && game.objects.has(o.supersededBy)) o = game.objects.get(o.supersededBy)!;
  return o;
}

function castAndResolve(b: RealBoard, name: string, colour: Color, generic: number): GameObject {
  const card = b.hand(name, 0);
  addMana(player(b.game, 0).manaPool, manaKind(colour), 1);
  addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), generic);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(perform(b.game, 0, act)).toBe(true);
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
  return now(b.game, card);
}

function board(): RealBoard {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}

const drawsOnDamage = (b: RealBoard, o: GameObject): boolean =>
  characteristicsOf(b.game, o).abilities.some((a) => a.trigger != null && String(a.text).includes("deals damage to an opponent"));

describe("soulbond: Tandem Lookout", () => {
  it("enters beside an unpaired creature: the two are paired and both have the draw trigger", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 0);
    expect(drawsOnDamage(b, bears)).toBe(false);
    const lookout = castAndResolve(b, "Tandem Lookout", Color.BLUE, 2);
    expect(lookout.pairedWith).toBe(bears.id);
    expect(isStillPaired(b.game, bears)).toBe(true);
    expect(drawsOnDamage(b, bears)).toBe(true);
    expect(drawsOnDamage(b, lookout)).toBe(true);
    expect(IMPLEMENTED_DUMMIES.has("keyword-soulbond")).toBe(true);
  });
  it("another creature enters later: it pairs with the unpaired Lookout", () => {
    const b = board();
    const lookout = b.play("Tandem Lookout", 0);
    const bears = castAndResolve(b, "Grizzly Bears", Color.GREEN, 1);
    expect(isStillPaired(b.game, lookout)).toBe(true);
    expect(lookout.pairedWith).toBe(bears.id);
  });
  it("alone, nothing to pair with: no trigger", () => {
    const b = board();
    const lookout = castAndResolve(b, "Tandem Lookout", Color.BLUE, 2);
    expect(isStillPaired(b.game, lookout)).toBe(false);
    expect(drawsOnDamage(b, lookout)).toBe(false);
  });
});

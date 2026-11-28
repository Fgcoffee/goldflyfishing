// protection-chosen-colour (rules/dummies.ts), on real cards: Mother of
// Runes and Alseid of Life's Bounty. The colour is chosen as the ability
// resolves; the target gains protection from it until end of turn (CR 702.16).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { invalidateAllCharacteristics, player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { keywordAbilities } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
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
function activateOn(b: RealBoard, source: GameObject, target: GameObject): void {
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === source.id);
  expect(act).toBeDefined();
  expect(perform(b.game, 0, { ...act!, targets: [[target.id]] })).toBe(true);
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
const protections = (b: RealBoard, obj: GameObject) =>
  keywordAbilities(characteristicsOf(b.game, obj), "protection").map((a) => (a.quality as { colors_any?: number } | undefined)?.colors_any);

describe("protection-chosen-colour", () => {
  it("Mother of Runes: protection from the opponents' colour; their red creature's damage is prevented", () => {
    const b = board();
    const mother = b.play("Mother of Runes", 0);
    mother.summoningSick = false;
    const bears = b.play("Grizzly Bears", 0);
    const giant = b.play("Hill Giant", 1); // red
    activateOn(b, mother, bears);
    expect(mother.tapped).toBe(true);
    expect(protections(b, bears)).toEqual([Color.RED]);
    dealDamage(b.game, bears, 3, { source: giant.id, sourceController: 1, combat: true });
    expect(bears.damage).toBe(0);
  });

  it("until end of turn only", () => {
    const b = board();
    const mother = b.play("Mother of Runes", 0);
    mother.summoningSick = false;
    const bears = b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 1);
    activateOn(b, mother, bears);
    expect(protections(b, bears)).toHaveLength(1);
    b.game.continuousEffects.forEach((ce) => {
      if (ce.duration === 1) ce.expired = true; // what cleanup does to "until end of turn" (CR 514.2)
    });
    invalidateAllCharacteristics(b.game);
    expect(protections(b, bears)).toHaveLength(0);
  });

  it("Alseid of Life's Bounty: sacrificed for {1}; an enchantment or creature of mine gains it", () => {
    const b = board();
    const alseid = b.play("Alseid of Life's Bounty", 0);
    const bears = b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 1);
    activateOn(b, alseid, bears);
    expect(protections(b, bears)).toEqual([Color.RED]);
    expect(IMPLEMENTED_DUMMIES.has("protection-chosen-colour")).toBe(true);
  });
});

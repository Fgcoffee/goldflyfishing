// create-emblem (resolve.ts, doCreateEmblem), on real cards: Elspeth, Sun's
// Champion's -7 and Chandra, Torch of Defiance's -7 (CR 114).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player, type Game } from "../../src/kernel/game";
import { addCounters } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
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
function resolveAll(game: Game): void {
  settle(game);
  for (let i = 0; i < 20 && game.stack.length > 0; i += 1) {
    resolveTop(game);
    settle(game);
  }
}
function ultimate(b: RealBoard, name: string): void {
  const walker = b.play(name, 0);
  addCounters(walker, "loyalty", 7);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === walker.id && (b.chars(walker).abilities[a.abilityIndex]!.text ?? "").startsWith("-7"));
  expect(act).toBeDefined();
  expect(perform(b.game, 0, act!)).toBe(true);
  resolveAll(b.game);
}

describe("create-emblem", () => {
  it("Elspeth, Sun's Champion -7: creatures you control get +2/+2 and have flying", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 0);
    ultimate(b, "Elspeth, Sun's Champion");
    const c = characteristicsOf(b.game, bears);
    expect([c.power, c.toughness, hasKeyword(c, "flying")]).toEqual([4, 4, true]);
  });

  it("Chandra, Torch of Defiance -7: whenever you cast a spell, 5 damage to any target", () => {
    const b = board();
    ultimate(b, "Chandra, Torch of Defiance");
    const bears = b.hand("Grizzly Bears", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.GREEN), 2);
    const cast = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === bears.id)!;
    expect(perform(b.game, 0, cast)).toBe(true);
    settle(b.game);
    expect(b.game.stack.length).toBe(2); // the Bears and the emblem's trigger
    expect(IMPLEMENTED_DUMMIES.has("create-emblem")).toBe(true);
  });
});

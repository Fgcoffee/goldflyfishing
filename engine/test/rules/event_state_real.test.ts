/**
 * What is part of a trigger's event is asked as it happens and not again (CR
 * 603.2, F153): "attacks alone" (CR 506.5), "attacks while saddled", "attack
 * with three or more", "becomes level 2", and an ability a permanent has only
 * past a threshold (CR 113.7a, 721.2a). Only a written "if" is asked again
 * (CR 603.4).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { destroy } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers, enterAttacking } from "../../src/rules/cr500_turn_structure/combat";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { addRealDocuments, RealBoard } from "./real_cards";
import DOCS from "./event_state_cards.json";

addRealDocuments(DOCS as unknown as CardDocument[]);

function board(): RealBoard {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) for (let n = 0; n < 6; n += 1) moveObject(b.game, b.hand("Forest", p.id), Zone.LIBRARY);
  return b;
}
function attackWith(b: RealBoard, ...attackers: GameObject[]): void {
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map(attackers.map((o) => [o.id, 1])) }));
  declareAttackers(b.game);
  settle(b.game);
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}

describe("asked as the event happens, not again (CR 603.2)", () => {
  it("exalted: a creature entering attacking afterwards doesn't undo \"attacks alone\"", () => {
    const b = board();
    b.play("Noble Hierarch", 0);
    const bears = b.play("Grizzly Bears", 0);
    attackWith(b, bears);
    expect(b.game.stack).toHaveLength(1);
    enterAttacking(b.game, b.play("Hill Giant", 0), { like: [] });
    resolveAll(b);
    expect(b.chars(bears).power).toBe(3);
  });

  it("exalted: two attackers, no trigger", () => {
    const b = board();
    b.play("Noble Hierarch", 0);
    attackWith(b, b.play("Grizzly Bears", 0), b.play("Hill Giant", 0));
    expect(b.game.stack).toHaveLength(0);
  });

  it("Drover Grizzly: it attacked saddled, so its death in response changes nothing", () => {
    const b = board();
    const [grizzly, bears] = [b.play("Drover Grizzly", 0), b.play("Grizzly Bears", 0)];
    grizzly.saddledTurn = b.game.turn;
    attackWith(b, grizzly, bears);
    expect(b.game.stack).toHaveLength(1);
    destroy(b.game, grizzly);
    resolveAll(b);
    expect(hasKeyword(b.chars(bears), "Trample")).toBe(true);
  });

  it("Overwhelming Instinct: three attacked, though one has died since", () => {
    for (const n of [2, 3]) {
      const b = board();
      b.play("Overwhelming Instinct", 0);
      const attackers = Array.from({ length: n }, () => b.play("Grizzly Bears", 0));
      attackWith(b, ...attackers);
      expect(b.game.stack).toHaveLength(n === 3 ? 1 : 0);
      destroy(b.game, attackers[0]!);
      resolveAll(b);
      expect(player(b.game, 0).hand).toHaveLength(n === 3 ? 1 : 0);
    }
  });

  it("Wizard Class: it became level 2, and leaves in response", () => {
    const b = board();
    const wizard = b.play("Wizard Class", 0);
    for (const c of [Color.BLUE, Color.GREEN]) addMana(player(b.game, 0).manaPool, manaKind(c), 6);
    expect(perform(b.game, 0, legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === wizard.id)!)).toBe(true);
    resolveTop(b.game);
    settle(b.game);
    expect(b.game.stack).toHaveLength(1);
    destroy(b.game, wizard);
    resolveAll(b);
    expect(player(b.game, 0).hand).toHaveLength(2);
  });

  it("Roost of Drakes: a kicked spell was cast, though it is countered in response", () => {
    const b = board();
    b.play("Roost of Drakes", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 9);
    const bolt = b.hand("Burst Lightning", 0);
    const kicked = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.CAST_SPELL && a.source === bolt.id && (a.additionalCosts ?? []).length > 0)[0]!;
    expect(perform(b.game, 0, kicked)).toBe(true);
    settle(b.game);
    expect(b.game.stack).toHaveLength(2);
    moveObject(b.game, b.game.objects.get(b.game.stack[0]!)!, Zone.GRAVEYARD);
    resolveAll(b);
    const drakes = [...b.game.objects.values()].filter((o) => o.zone === Zone.BATTLEFIELD && b.chars(o).typeLine.subtypes.includes("Drake"));
    expect(drakes).toHaveLength(1);
  });
});

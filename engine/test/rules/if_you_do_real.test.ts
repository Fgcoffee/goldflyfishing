/**
 * "If you do" and "when you do" on real cards (F127-F129). "If" goes on with
 * the same resolution (CR 608.2c); "when" is a reflexive triggered ability
 * whose targets are chosen as it goes on the stack (CR 603.12, 603.3d). Both
 * ask whether the step before was carried out.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { settle } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { poolTotal } from "../../src/rules/mana/pool";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import DOCS from "./if_you_do_cards.json";
import { addRealDocuments, RealBoard, realCard } from "./real_cards";

addRealDocuments(DOCS as never);

function board(may = true): RealBoard {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  setAgent(b.game, 0, { chooseOptional: () => may });
  for (let i = 0; i < 5; i += 1) createObject(b.game, realCard("Ornithopter"), 0, Zone.LIBRARY);
  return b;
}
const lands = (b: RealBoard, name: string, n: number): void => {
  for (let i = 0; i < n; i += 1) b.play(name);
};
const hand = (b: RealBoard): number => player(b.game, 0).hand.length;
function cast(b: RealBoard, name: string): GameObject {
  const card = b.hand(name);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(act).toBeDefined();
  perform(b.game, 0, act!);
  settle(b.game);
  return b.game.objects.get(b.game.stack[0] ?? card.id)!;
}

describe("if you do", () => {
  it("Keldon Raider: the discard and the draw are one resolution", () => {
    const b = board();
    b.hand("Forest");
    moveObject(b.game, b.hand("Keldon Raider"), Zone.BATTLEFIELD);
    settle(b.game);
    expect(b.game.stack.length).toBe(1);
    resolveTop(b.game);
    settle(b.game);
    expect(b.game.stack.length).toBe(0);
    expect(player(b.game, 0).graveyard.length).toBe(1);
    expect(hand(b)).toBe(1);
  });

  it("with no card to discard, there is no choice to make and no draw (CR 608.2d)", () => {
    const b = board();
    moveObject(b.game, b.hand("Keldon Raider"), Zone.BATTLEFIELD);
    settle(b.game);
    resolveTop(b.game);
    settle(b.game);
    expect(hand(b)).toBe(0);
  });

  it("Noosegraf Mob: no counter to remove, no Zombie", () => {
    const b = board();
    lands(b, "Forest", 4);
    const mob = b.play("Noosegraf Mob");
    mob.counters.set("+1/+1", 1);
    const zombies = (): number => b.game.battlefield.filter((id) => b.chars(b.game.objects.get(id)!).name === "Zombie").length;
    for (const expected of [1, 1]) {
      cast(b, "Grizzly Bears");
      while (b.game.stack.length > 0) {
        resolveTop(b.game);
        settle(b.game);
      }
      expect(zombies()).toBe(expected);
    }
  });

  it("Malachite Talisman: its target is chosen before anyone pays (CR 603.3d)", () => {
    const paying = board(true);
    paying.play("Malachite Talisman");
    lands(paying, "Forest", 6);
    const giant = paying.play("Hill Giant");
    giant.tapped = true;
    setAgent(paying.game, 0, { chooseOptional: () => true, chooseTargets: () => [[giant.id]] });
    cast(paying, "Llanowar Elves");
    const trigger = paying.game.objects.get(paying.game.stack[paying.game.stack.length - 1]!)!;
    expect(trigger.targets.flat()).toContain(giant.id);
    resolveTop(paying.game);
    expect(giant.tapped).toBe(false);

    const declining = board(false);
    declining.play("Malachite Talisman");
    lands(declining, "Forest", 6);
    const tapped = declining.play("Hill Giant");
    tapped.tapped = true;
    setAgent(declining.game, 0, { chooseOptional: () => false, chooseTargets: () => [[tapped.id]] });
    cast(declining, "Llanowar Elves");
    resolveTop(declining.game);
    expect(tapped.tapped).toBe(true);
  });

  it("Energy Tap adds its mana as it resolves", () => {
    const b = board();
    b.play("Hill Giant"); // mana value 4
    b.play("Island");
    cast(b, "Energy Tap");
    resolveTop(b.game);
    expect(b.game.stack.length).toBe(0);
    expect(poolTotal(player(b.game, 0).manaPool)).toBe(4);
  });
});

describe("a declined \"you may\"", () => {
  it("Harnesser of Storms: 'that card' is the one exiled, never the spell that triggered it", () => {
    for (const may of [true, false]) {
      const b = board(may);
      b.play("Harnesser of Storms");
      lands(b, "Mountain", 3);
      const target = b.play("Hill Giant", 1);
      setAgent(b.game, 0, { chooseOptional: () => may, chooseTargets: () => [[target.id]] });
      cast(b, "Lightning Bolt");
      while (b.game.stack.length > 0) {
        resolveTop(b.game);
        settle(b.game);
      }
      expect(b.game.exile.length).toBe(may ? 1 : 0);
      const playable = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.CAST_SPELL).map((a) => a.source);
      expect(playable).toEqual(may ? [b.game.exile[0]] : []);
    }
  });
});

describe("when you do", () => {
  it("Labyrinth Adversary: the reflexive ability goes on the stack with a target of its own", () => {
    const b = board();
    lands(b, "Mountain", 2);
    const adversary = b.play("Labyrinth Adversary");
    adversary.summoningSick = false;
    const theirs = b.play("Hill Giant", 1);
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    setAgent(b.game, 0, { chooseOptional: () => true, chooseTargets: () => [[theirs.id]], declareAttackers: () => new Map([[adversary.id, 1]]) });
    declareAttackers(b.game);
    settle(b.game);
    expect(b.game.stack.length).toBe(1);
    // Nothing is targeted until it's been paid for.
    expect(b.game.objects.get(b.game.stack[0]!)!.targets.flat()).toEqual([]);
    resolveTop(b.game);
    settle(b.game);
    expect(b.game.stack.length).toBe(1);
    expect(b.game.objects.get(b.game.stack[0]!)!.targets.flat()).toEqual([theirs.id]);
  });
});

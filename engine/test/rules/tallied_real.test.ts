/** Counts of what an earlier sentence did, asked now or later, and a few single cards. */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { invalidateAllCharacteristics, player } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import { attach, dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { canBlock, newCombat } from "../../src/rules/cr500_turn_structure/combat";
import { nextActivePlayer } from "../../src/rules/cr500_turn_structure/turn";
import { legalActions } from "../../src/rules/legality";
import { poolTotal } from "../../src/rules/mana/pool";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, aim, cast, dies, enter, fire, life, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./tallied_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const count = (b: RealBoard, name: string, pid?: number): number =>
  b.game.battlefield.filter((id) => b.chars(b.game.objects.get(id)!).name === name && (pid === undefined || b.game.objects.get(id)!.controller === pid)).length;
const hand = (b: RealBoard, pid = 0): number => b.game.players[pid]!.hand.length;
const buried = (b: RealBoard, pid = 0): string[] => names(b, b.game.players[pid]!.graveyard);
const top = (b: RealBoard, name: string, pid = 0): GameObject => moveObject(b.game, b.hand(name, pid), Zone.LIBRARY, { toTop: true });
const attacks = (b: RealBoard, attacker: GameObject, defender = 1): void => {
  const combat = newCombat();
  combat.attacking.set(attacker.id, defender);
  combat.controllers.set(attacker.id, attacker.controller);
  b.game.combat = combat;
};
const castable = (b: RealBoard, obj: GameObject, pid: number): boolean => {
  b.game.priorityPlayer = pid;
  return legalActions(b.game, pid).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === obj.id);
};
const mayActivate = (b: RealBoard, obj: GameObject, pid: number): boolean => {
  b.game.priorityPlayer = pid;
  return legalActions(b.game, pid).some((a) => a.kind !== ActionKind.CAST_SPELL && a.source === obj.id);
};
const yes = { chooseOptional: () => true, choosePay: () => true };

describe("what an earlier sentence did, counted later", () => {
  const stack = (b: RealBoard, pid: number, ...cards: string[]): void => {
    for (const name of cards) moveObject(b.game, b.hand(name, pid), Zone.LIBRARY, { toTop: true });
  };

  it("counts what was milled when a creature attacks later (Song of Blood)", () => {
    const b = mainPhase();
    stack(b, 0, "Hill Giant", "Grizzly Bears", "Lightning Bolt", "Hill Giant");
    cast(b, "Song of Blood");
    const bears = b.play("Grizzly Bears", 0);
    fire(b, EventKind.ATTACKS, { objectId: bears.id, player: 0, amount: 1 });
    expect(size(b, bears)).toEqual([5, 2]);
  });

  it("counts cards of that player (Patient Rebuilding, Liliana's Indignation, Coerced Confession)", () => {
    const b = mainPhase();
    b.play("Patient Rebuilding", 0);
    stack(b, 1, "Forest", "Hill Giant", "Forest");
    const before = hand(b);
    setAgent(b.game, 0, {});
    fire(b, EventKind.UPKEEP, { player: 0 });
    expect(hand(b) - before).toBe(2);
    stack(b, 0, "Hill Giant", "Forest", "Hill Giant");
    cast(b, "Liliana's Indignation", { targets: [[-2]], x: 3 });
    expect(life(b)[1]).toBe(40 - 4);
    stack(b, 1, "Hill Giant", "Forest", "Hill Giant", "Forest");
    const then = hand(b);
    cast(b, "Coerced Confession", { targets: [[-2]] });
    expect(hand(b) - then).toBe(2);
  });

  it("allows two spells, on your own turn (Fires of Invention, City of Solitude)", () => {
    const b = mainPhase();
    b.play("Fires of Invention", 0);
    const bolts = [0, 1, 2].map(() => b.hand("Lightning Bolt", 0));
    mana(b);
    expect(castable(b, bolts[2]!, 0)).toBe(true);
    cast(b, "Lightning Bolt", { targets: [[-2]] });
    expect(castable(b, bolts[2]!, 0)).toBe(true);
    cast(b, "Lightning Bolt", { targets: [[-2]] });
    expect(castable(b, bolts[2]!, 0)).toBe(false);
    const c = mainPhase();
    c.play("City of Solitude", 1);
    const theirs = c.hand("Lightning Bolt", 1);
    const mine = c.hand("Lightning Bolt", 0);
    mana(c, 0);
    mana(c, 1);
    expect([castable(c, mine, 0), castable(c, theirs, 1)]).toEqual([true, false]);
  });

  it("gains life only if it was kicked (Vigorous Charge)", () => {
    for (const kicked of [true, false]) {
      const b = mainPhase();
      const bears = b.play("Grizzly Bears", 0);
      const charge = b.hand("Vigorous Charge", 0);
      mana(b);
      aim(b, [[bears.id]], 0, {});
      const announced = legalActions(b.game, 0).find((a) => a.source === charge.id && (a.additionalCosts.length > 0) === kicked)!;
      expect(perform(b.game, 0, { ...announced, targets: [[bears.id]] })).toBe(true);
      resolveAll(b);
      const before = life(b)[0]!;
      dealDamage(b.game, 1, 2, { source: bears.id, sourceController: 0, combat: true });
      resolveAll(b);
      expect(life(b)[0]! - before).toBe(kicked ? 2 : 0);
    }
  });

  it("returns the card chosen, with its counter (Cauldron's Gift)", () => {
    const b = mainPhase();
    b.graveyard("Grizzly Bears", 0);
    b.graveyard("Lightning Bolt", 0);
    cast(b, "Cauldron's Gift", { more: yes as never });
    expect(size(b, onBoard(b, "Grizzly Bears")!)).toEqual([3, 3]);
  });

  it("gives each token's controller what it says (Soul of Emancipation, Hate Mirage)", () => {
    const b = mainPhase(3);
    const mine = b.play("Sol Ring", 0);
    const theirs = b.play("Hill Giant", 1);
    enter(b, "Soul of Emancipation", [[mine.id, theirs.id]]);
    expect([0, 1, 2].map((pid) => count(b, "Angel Token", pid))).toEqual([1, 1, 0]);
    const giants = [b.play("Hill Giant", 1), b.play("Grizzly Bears", 2)];
    cast(b, "Hate Mirage", { targets: [giants.map((g) => g.id)] });
    expect([count(b, "Hill Giant", 0), count(b, "Grizzly Bears", 0), b.chars(b.game.objects.get(b.game.battlefield.find((id) => b.chars(b.game.objects.get(id)!).name === "Hill Giant" && b.game.objects.get(id)!.controller === 0)!)!).abilities.some((a) => String(a.keyword).toLowerCase() === "haste")]).toEqual([1, 1, true]);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect([count(b, "Hill Giant", 0), count(b, "Grizzly Bears", 0), count(b, "Hill Giant", 1)]).toEqual([0, 0, 1]);
  });

  it("is bounded by the damage dealt (Broodcaller Scourge)", () => {
    for (const [damage, came] of [[3, 0], [4, 1]] as const) {
      const b = mainPhase();
      const scourge = b.play("Broodcaller Scourge", 0);
      b.hand("Hill Giant", 0);
      setAgent(b.game, 0, yes);
      dealDamage(b.game, 1, damage, { source: scourge.id, sourceController: 0, combat: true });
      resolveAll(b);
      expect(count(b, "Hill Giant", 0)).toBe(came);
    }
  });

  it("casts nothing that costs more (Buster Sword, Covert Technician)", () => {
    for (const [damage, came] of [[3, 0], [4, 1]] as const) {
      const b = mainPhase();
      const sword = b.play("Buster Sword", 0);
      const bears = b.play("Grizzly Bears", 0);
      attach(b.game, sword, bears);
      b.hand("Hill Giant", 0);
      setAgent(b.game, 0, yes);
      dealDamage(b.game, 1, damage, { source: bears.id, sourceController: 0, combat: true });
      resolveAll(b);
      expect(count(b, "Hill Giant", 0)).toBe(came);
      const thief = b.play("Covert Technician", 0);
      b.hand("Mind Stone", 0);
      dealDamage(b.game, 1, damage - 2, { source: thief.id, sourceController: 0, combat: true });
      resolveAll(b);
      expect(count(b, "Mind Stone", 0)).toBe(came);
    }
  });

  it("grows for cards put into a library (Dutiful Knowledge Seeker)", () => {
    const b = mainPhase();
    const fox = b.play("Dutiful Knowledge Seeker", 0);
    const before = size(b, fox);
    moveObject(b.game, b.graveyard("Hill Giant", 1), Zone.LIBRARY);
    resolveAll(b);
    expect(size(b, fox)).toEqual(before.map((n) => n! + 1));
  });
});

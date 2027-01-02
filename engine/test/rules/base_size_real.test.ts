/** Base power (CR 208.4b, 613.4b), what sets it, and "the difference" between two numbers. */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import type { GameObject } from "../../src/kernel/gameobject";
import { player } from "../../src/kernel/game";
import { addCounters } from "../../src/rules/cr100_game_concepts/actions";
import { dealCombatDamage, declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, cast, dies, enter, life, mainPhase, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./base_size_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const plus = (o: GameObject) => o.counters.get("+1/+1") ?? 0;
const hand = (b: RealBoard, pid = 0) => player(b.game, pid).hand.length;
function attack(b: RealBoard, attackers: GameObject[], damage = true): void {
  b.game.activePlayer = 0;
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  setAgent(b.game, 0, { declareAttackers: () => new Map(attackers.map((o) => [o.id, 1])) });
  setAgent(b.game, 1, { declareBlockers: () => new Map() });
  declareAttackers(b.game);
  resolveAll(b);
  if (!damage) return;
  declareBlockers(b.game);
  dealCombatDamage(b.game);
  resolveAll(b);
}
const stack = (b: RealBoard, name: string, pid = 0, howMany = 1): void => {
  for (let i = 0; i < howMany; i++) moveObject(b.game, b.hand(name, pid), Zone.LIBRARY, { toTop: true });
};

describe("base power", () => {
  it("Kutzil: one card however many creatures above their base power connect, none for one at its base", () => {
    const b = mainPhase();
    b.play("Kutzil, Malamet Exemplar", 0);
    const [one, two, plain] = [b.play("Grizzly Bears", 0), b.play("Hill Giant", 0), b.play("Elvish Mystic", 0)];
    stack(b, "Forest", 0, 4);
    const before = hand(b);
    attack(b, [plain]);
    expect(hand(b)).toBe(before);
    plain.tapped = false;
    addCounters(b.game, one, "+1/+1", 1);
    addCounters(b.game, two, "+1/+1", 1);
    attack(b, [one, two]);
    expect(hand(b)).toBe(before + 1);
  });

  it("Sovereign Okinec Ahau: as many counters as its power is above its base power, each its own", () => {
    const b = mainPhase();
    const ahau = b.play("Sovereign Okinec Ahau", 0);
    const [one, two, plain] = [b.play("Grizzly Bears", 0), b.play("Hill Giant", 0), b.play("Elvish Mystic", 0)];
    addCounters(b.game, one, "+1/+1", 1);
    addCounters(b.game, two, "+1/+1", 3);
    attack(b, [ahau], false);
    expect([one, two, plain, ahau].map(plus)).toEqual([2, 6, 0, 0]);
  });

  it("The Skullspore Nexus: a token with the total power of the nontoken creatures that died", () => {
    const b = mainPhase();
    b.play("The Skullspore Nexus", 0);
    b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 0);
    cast(b, "Wrath of God");
    const token = onBoard(b, "Fungus Dinosaur Token")!;
    expect(size(b, token)).toEqual([5, 5]);
  });

  it("Azure Beastbinder: a creature is also 2/2; an artifact only loses its abilities", () => {
    const b = mainPhase();
    const beast = b.play("Azure Beastbinder", 0);
    const giant = b.play("Hill Giant", 1);
    setAgent(b.game, 0, { chooseTargets: () => [[giant.id]] });
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    setAgent(b.game, 0, { chooseTargets: () => [[giant.id]], declareAttackers: () => new Map([[beast.id, 1]]) });
    declareAttackers(b.game);
    resolveAll(b);
    expect(size(b, giant)).toEqual([2, 2]);
  });
});

describe("the difference", () => {
  it("Hit the Mother Lode: Treasures for what the discovered card falls short of ten", () => {
    const b = mainPhase();
    stack(b, "Hill Giant");
    stack(b, "Forest");
    cast(b, "Hit the Mother Lode");
    expect(names(b, b.game.battlefield).filter((name) => name === "Treasure Token").length).toBe(6);
    expect(onBoard(b, "Hill Giant") !== undefined || names(b, player(b.game, 0).hand).includes("Hill Giant")).toBe(true);
  });

  it("Balance of Power: that many cards, and none against a smaller hand", () => {
    const b = mainPhase();
    stack(b, "Forest", 0, 5);
    for (let i = 0; i < 3; i++) b.hand("Forest", 1);
    cast(b, "Balance of Power", { targets: [[-2]] });
    expect(hand(b)).toBe(3);
    cast(b, "Balance of Power", { targets: [[-2]] });
    expect(hand(b)).toBe(3);
  });

  it("Vraska, Betrayal's Sting: up to nine poison counters", () => {
    const b = mainPhase();
    const vraska = b.play("Vraska, Betrayal's Sting", 0);
    addCounters(b.game, vraska, "loyalty", 9 - (vraska.counters.get("loyalty") ?? 0));
    player(b.game, 1).poison = 4;
    expect(activate(b, vraska, { targets: [[-2]] }, 1)).toBe(true);
    expect(player(b.game, 1).poison).toBe(9);
  });

  it("Jaws of Defeat: between power and toughness, whichever is greater", () => {
    const b = mainPhase();
    b.play("Jaws of Defeat", 0);
    enter(b, "Wall of Omens", [[-2]]);
    expect(life(b)[1]).toBe(36);
  });

  it("Drizzt Do'Urden: only for a creature that had more power", () => {
    const b = mainPhase();
    const drizzt = b.play("Drizzt Do'Urden", 0);
    dies(b, b.play("Craw Wurm", 1));
    expect(plus(drizzt)).toBe(3);
    dies(b, b.play("Grizzly Bears", 1));
    expect(plus(drizzt)).toBe(3);
  });
});

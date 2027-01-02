/** "Prevent that damage", and what else a prevention effect does (CR 615.5, 615.8, 615.12, 609.7). */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import type { GameObject } from "../../src/kernel/gameobject";
import { player } from "../../src/kernel/game";
import { addCounters, dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { dealCombatDamage, declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, cast, life, mainPhase, names, resolveAll } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./prevention_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

/** Player 1's creatures attack player 0; `blocks` maps a blocker to what it blocks. */
function attacked(b: RealBoard, attackers: GameObject[], blocks: [GameObject, GameObject][] = []): void {
  b.game.activePlayer = 1;
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  setAgent(b.game, 1, { declareAttackers: () => new Map(attackers.map((o) => [o.id, 0])) });
  setAgent(b.game, 0, { declareBlockers: () => new Map(blocks.map(([blocker, what]) => [blocker.id, [what.id]])) });
  declareAttackers(b.game);
  declareBlockers(b.game);
  dealCombatDamage(b.game);
  resolveAll(b);
}
const from = (o: GameObject) => ({ source: o.id, sourceController: o.controller });
const library = (b: RealBoard, pid: number, howMany = 5): void => {
  for (let i = 0; i < howMany; i++) moveObject(b.game, b.hand("Grizzly Bears", pid), Zone.LIBRARY, { toTop: true });
};
const hand = (b: RealBoard, pid = 0) => player(b.game, pid).hand.length;
const plus = (o: GameObject) => o.counters.get("+1/+1") ?? 0;

describe("what a prevention effect does besides (CR 615.5)", () => {
  it("Inkshield: an Inkling for each 1 combat damage prevented, and other damage is dealt", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    const bear = b.play("Grizzly Bears", 1);
    cast(b, "Inkshield");
    dealDamage(b.game, 0, 2, from(bear));
    expect(life(b)[0]).toBe(38);
    attacked(b, [giant, bear]);
    expect(life(b)[0]).toBe(38);
    expect(names(b, b.game.battlefield).filter((name) => name === "Inkling Token").length).toBe(5);
  });

  it("Vigor: the counters go on the creature that would have been dealt the damage, and only on it", () => {
    const b = mainPhase();
    const vigor = b.play("Vigor", 0);
    const mine = b.play("Grizzly Bears", 0);
    const other = b.play("Elvish Mystic", 0);
    const giant = b.play("Hill Giant", 1);
    attacked(b, [giant], [[mine, giant]]);
    expect([plus(mine), plus(other), plus(vigor), mine.damage]).toEqual([3, 0, 0, 0]);
    dealDamage(b.game, vigor, 1, from(giant));
    expect([vigor.damage, plus(vigor)]).toEqual([1, 0]);
  });

  it("The Mindskinner: damage to an opponent mills each opponent that many", () => {
    const b = mainPhase(3);
    const skinner = b.play("The Mindskinner", 0);
    for (const pid of [1, 2]) library(b, pid);
    const before = [1, 2].map((pid) => player(b.game, pid).library.length);
    dealDamage(b.game, 1, 3, from(skinner));
    expect(life(b)).toEqual([40, 40, 40]);
    expect([1, 2].map((pid) => player(b.game, pid).library.length)).toEqual(before.map((n) => n - 3));
  });

  it("Phantom Nishoba loses one counter to damage from several sources at once", () => {
    const b = mainPhase();
    const cat = b.play("Phantom Nishoba", 0);
    addCounters(b.game, cat, "+1/+1", 7);
    const giant = b.play("Hill Giant", 1);
    const bear = b.play("Grizzly Bears", 1);
    b.game.activePlayer = 0;
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    setAgent(b.game, 0, { declareAttackers: () => new Map([[cat.id, 1]]) });
    setAgent(b.game, 1, { declareBlockers: () => new Map([[giant.id, [cat.id]], [bear.id, [cat.id]]]) });
    declareAttackers(b.game);
    declareBlockers(b.game);
    dealCombatDamage(b.game);
    expect([plus(cat), cat.damage]).toEqual([6, 0]);
  });

  it("Nine Lives counts each source by itself", () => {
    const b = mainPhase();
    const lives = b.play("Nine Lives", 0);
    attacked(b, [b.play("Hill Giant", 1), b.play("Grizzly Bears", 1)]);
    expect(life(b)[0]).toBe(40);
    expect(lives.counters.get("incarnation")).toBe(2);
  });

  it("Swans of Bryn Argoll: the source's controller draws", () => {
    const b = mainPhase();
    const swans = b.play("Swans of Bryn Argoll", 0);
    library(b, 1);
    const before = hand(b, 1);
    cast(b, "Lightning Bolt", { pid: 1, targets: [[swans.id]] });
    expect([swans.damage, hand(b, 1) - before]).toEqual([0, 3]);
  });

  it("Protean Hydra: that many counters, and damage that can't be prevented still takes them (CR 615.12)", () => {
    const b = mainPhase();
    const hydra = b.play("Protean Hydra", 0);
    addCounters(b.game, hydra, "+1/+1", 6);
    const giant = b.play("Hill Giant", 1);
    dealDamage(b.game, hydra, 2, from(giant));
    expect([plus(hydra), hydra.damage]).toEqual([4, 0]);
    b.play("Leyline of Punishment", 1);
    dealDamage(b.game, hydra, 1, from(giant));
    expect([plus(hydra), hydra.damage]).toEqual([3, 1]);
  });

  it("Phyrexian Vindicator: when damage is prevented, it deals that much to any other target", () => {
    const b = mainPhase();
    const vindicator = b.play("Phyrexian Vindicator", 0);
    const giant = b.play("Hill Giant", 1);
    setAgent(b.game, 0, { chooseTargets: () => [[-2]] });
    dealDamage(b.game, vindicator, 3, from(giant));
    resolveAll(b);
    expect(vindicator.damage).toBe(0);
    expect(life(b)).toEqual([40, 37]);
  });
});

describe("the next time a source of your choice would deal damage (CR 609.7a, 615.8)", () => {
  it("Deflecting Palm: one instance from the source chosen, dealt back to its controller", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    const bear = b.play("Grizzly Bears", 1);
    cast(b, "Deflecting Palm", { more: { chooseDamageSource: () => giant.id } });
    dealDamage(b.game, 0, 2, from(bear));
    expect(life(b)).toEqual([38, 40]);
    dealDamage(b.game, 0, 3, from(giant));
    expect(life(b)).toEqual([38, 37]);
    dealDamage(b.game, 0, 3, from(giant));
    expect(life(b)).toEqual([35, 37]);
  });

  it("New Way Forward: when damage is prevented, that source's controller is dealt it and you draw", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    library(b, 0);
    cast(b, "New Way Forward");
    const before = hand(b);
    dealDamage(b.game, 0, 3, from(giant));
    resolveAll(b);
    expect(life(b)).toEqual([40, 37]);
    expect(hand(b) - before).toBe(3);
  });

  it("Martyr's Cause shields its target", () => {
    const b = mainPhase();
    const cause = b.play("Martyr's Cause", 0);
    b.play("Elvish Mystic", 0);
    const bear = b.play("Grizzly Bears", 0);
    const giant = b.play("Hill Giant", 1);
    activate(b, cause, { targets: [[bear.id]] });
    dealDamage(b.game, 0, 3, from(giant));
    dealDamage(b.game, bear, 3, from(giant));
    expect([life(b)[0], bear.damage]).toEqual([37, 0]);
  });
});

describe("whose damage (CR 609.7)", () => {
  it("Comeuppance: back to the creature, or to the controller of any other source", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    cast(b, "Comeuppance");
    dealDamage(b.game, 0, 3, from(giant));
    expect([life(b), giant.damage]).toEqual([[40, 40], 3]);
    cast(b, "Lightning Bolt", { pid: 1, targets: [[-1]] });
    expect(life(b)).toEqual([40, 37]);
  });

  it("Energy Field: a spell is a source you don't control as much as a creature is", () => {
    const b = mainPhase();
    b.play("Energy Field", 0);
    cast(b, "Lightning Bolt", { pid: 1, targets: [[-1]] });
    expect(life(b)[0]).toBe(40);
  });

  it("Surge of Salvation: black and red sources only", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears", 0);
    const giant = b.play("Hill Giant", 1);
    const mystic = b.play("Elvish Mystic", 1);
    cast(b, "Surge of Salvation");
    dealDamage(b.game, bear, 1, from(giant));
    expect(bear.damage).toBe(0);
    dealDamage(b.game, bear, 1, from(mystic));
    expect(bear.damage).toBe(1);
  });

  it("Hallow: all damage the target spell would deal, gained as life", () => {
    const b = mainPhase();
    const pyre = b.hand("Pyroclasm", 1);
    const bear = b.play("Grizzly Bears", 0);
    b.game.stack.push(pyre.id);
    moveObject(b.game, pyre, Zone.STACK);
    const spell = b.game.objects.get(b.game.stack.at(-1)!)!;
    b.game.stack.splice(0, b.game.stack.length, spell.id);
    cast(b, "Hallow", { targets: [[spell.id]] });
    resolveAll(b);
    expect([bear.damage, life(b)[0]]).toEqual([0, 42]);
  });
});

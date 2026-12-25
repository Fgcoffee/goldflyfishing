/** Damage to several recipients, and who deals it (CR 120.1, 120.3, 608.2h); "that player's" and "target player's" creatures. */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { playerTarget } from "../../src/kernel/ids";
import { dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { hasSubtype } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { Act, prohibited } from "../../src/rules/cr500_turn_structure/restrictions";
import { activate, cast, enter, life, mainPhase, onBoard, size } from "./play_util";
import { addRealDocuments } from "./real_cards";
import CARDS from "./damage_wordings_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

describe("each creature and each player", () => {
  it("Volcanic Fallout: 2 to every creature and to every player", () => {
    const b = mainPhase();
    b.play("Grizzly Bears", 1);
    const giant = b.play("Hill Giant");
    expect(cast(b, "Volcanic Fallout")).toBe(true);
    expect([life(b), onBoard(b, "Grizzly Bears"), giant.damage]).toEqual([[38, 38], undefined, 2]);
  });

  it("Earthquake: X to each creature without flying and each player", () => {
    const b = mainPhase();
    b.play("Serra Angel", 1);
    b.play("Hill Giant", 1);
    expect(cast(b, "Earthquake", { x: 3 })).toBe(true);
    expect(life(b)).toEqual([37, 37]);
    expect([onBoard(b, "Serra Angel")!.damage, onBoard(b, "Hill Giant")]).toEqual([0, undefined]);
  });

  it("Pestilence: 1 to each creature and each player", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    const pestilence = b.play("Pestilence");
    expect(activate(b, pestilence)).toBe(true);
    expect([life(b), giant.damage]).toEqual([[39, 39], 1]);
  });

  it("Goblin Chainwhirler: each opponent and what they control, not you", () => {
    const b = mainPhase();
    const mine = b.play("Hill Giant");
    const theirs = b.play("Hill Giant", 1);
    expect(cast(b, "Goblin Chainwhirler")).toBe(true);
    expect([life(b), mine.damage, theirs.damage]).toEqual([[40, 39], 0, 1]);
  });
});

describe("a creature deals the damage", () => {
  it("Chandra's Ignition: its power to each other creature and each opponent, not to itself", () => {
    const b = mainPhase();
    const armodon = b.play("Trained Armodon");
    b.play("Grizzly Bears");
    const angel = b.play("Serra Angel", 1);
    expect(cast(b, "Chandra's Ignition", { targets: [[armodon.id]] })).toBe(true);
    expect([life(b), armodon.damage, onBoard(b, "Grizzly Bears"), angel.damage]).toEqual([[40, 37], 0, undefined, 3]);
  });

  it("Justice Strike: the creature damages itself with its own power", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    const angel = b.play("Serra Angel", 1);
    expect(cast(b, "Justice Strike", { targets: [[giant.id]] })).toBe(true);
    expect(b.game.objects.get(giant.id)).not.toBe(onBoard(b, "Hill Giant"));
    expect(angel.damage).toBe(0);
  });

  it("Wave of Reckoning: each creature damages itself; one tougher than it is strong lives", () => {
    const b = mainPhase();
    b.play("Hill Giant");
    const wall = b.play("Wall of Omens", 1);
    expect(cast(b, "Wave of Reckoning")).toBe(true);
    expect([onBoard(b, "Hill Giant"), onBoard(b, "Wall of Omens"), life(b)]).toEqual([undefined, wall, [40, 40]]);
  });

  it("Rakdos Charm: each creature deals 1 damage to its controller", () => {
    const b = mainPhase();
    b.play("Hill Giant");
    b.play("Hill Giant", 1);
    b.play("Grizzly Bears", 1);
    expect(cast(b, "Rakdos Charm", { more: { chooseModes: () => [2] } })).toBe(true);
    expect(life(b)).toEqual([39, 38]);
  });

  it("Repercussion: that much to the creature's controller", () => {
    const b = mainPhase();
    b.play("Repercussion");
    b.play("Serra Angel", 1);
    const mine = b.play("Serra Angel", 0);
    expect(cast(b, "Lightning Bolt", { targets: [[mine.id]] })).toBe(true);
    expect(life(b)).toEqual([37, 40]);
  });

  it("a target player is still a target: Lightning Bolt", () => {
    const b = mainPhase();
    cast(b, "Lightning Bolt", { targets: [[playerTarget(1)]] });
    expect(life(b)).toEqual([40, 37]);
  });

  it("Flames of the Raze-Boar: 2 to each other creature that player controls", () => {
    const b = mainPhase(3);
    const mine = b.play("Serra Angel");
    const hit = b.play("Serra Angel", 1);
    const theirs = b.play("Serra Angel", 1);
    const third = b.play("Serra Angel", 2);
    expect(cast(b, "Flames of the Raze-Boar", { targets: [[hit.id]] })).toBe(true);
    expect(b.game.battlefield).not.toContain(hit.id);
    expect([mine.damage, theirs.damage, third.damage]).toEqual([0, 2, 0]);
  });

  it("Chandra's Fury: 4 to the player and 1 to each creature that player controls", () => {
    const b = mainPhase();
    const mine = b.play("Serra Angel");
    const theirs = b.play("Serra Angel", 1);
    expect(cast(b, "Chandra's Fury", { targets: [[playerTarget(1)]] })).toBe(true);
    expect([life(b), mine.damage, theirs.damage]).toEqual([[40, 36], 0, 1]);
  });
});

describe("that player's creatures", () => {
  it("Public Execution: each other creature that player controls gets -2/-0", () => {
    const b = mainPhase(3);
    const mine = b.play("Serra Angel");
    const hit = b.play("Hill Giant", 1);
    const theirs = b.play("Serra Angel", 1);
    const third = b.play("Serra Angel", 2);
    expect(cast(b, "Public Execution", { targets: [[hit.id]] })).toBe(true);
    expect([onBoard(b, "Hill Giant"), size(b, mine), size(b, theirs), size(b, third)]).toEqual([undefined, [4, 4], [2, 4], [4, 4]]);
  });

  it("Polymorphist's Jest: each creature the target player controls is a 1/1 Frog with nothing", () => {
    const b = mainPhase(3);
    const mine = b.play("Serra Angel");
    const theirs = b.play("Serra Angel", 1);
    const third = b.play("Serra Angel", 2);
    expect(cast(b, "Polymorphist's Jest", { targets: [[playerTarget(1)]] })).toBe(true);
    expect([size(b, mine), size(b, theirs), size(b, third)]).toEqual([[4, 4], [1, 1], [4, 4]]);
    expect([b.chars(theirs).abilities.length, [...b.chars(theirs).typeLine.subtypes]]).toEqual([0, ["Frog"]]);
  });

  it("Shields of Velis Vel: the target player's creatures get +0/+1 and every creature type", () => {
    const b = mainPhase(3);
    const mine = b.play("Serra Angel");
    const theirs = b.play("Serra Angel", 1);
    expect(cast(b, "Shields of Velis Vel", { targets: [[playerTarget(1)]] })).toBe(true);
    expect([size(b, mine), size(b, theirs)]).toEqual([[4, 4], [4, 5]]);
    expect([hasSubtype(b.chars(mine), "Goblin"), hasSubtype(b.chars(theirs), "Goblin")]).toEqual([false, true]);
  });

  it("Jolrael, Empress of Beasts: all lands the target player controls", () => {
    const b = mainPhase();
    const jolrael = b.play("Jolrael, Empress of Beasts");
    const mine = b.play("Mountain");
    const theirs = b.play("Mountain", 1);
    const [one, two] = [b.hand("Mountain"), b.hand("Mountain")];
    expect(activate(b, jolrael, { targets: [[playerTarget(1)]], more: { chooseDiscard: () => [one.id, two.id] } })).toBe(true);
    expect([size(b, mine), size(b, theirs)]).toEqual([[null, null], [3, 3]]);
  });
});

describe("counting what a target player controls", () => {
  it("Theft of Dreams: only the chosen opponent's tapped creatures", () => {
    const b = mainPhase(3);
    for (const pid of [1, 1, 2]) b.play("Hill Giant", pid).tapped = true;
    b.play("Hill Giant", 1);
    expect(cast(b, "Theft of Dreams", { targets: [[playerTarget(1)]] })).toBe(true);
    expect(b.game.players[0]!.hand.length).toBe(2);
  });

  it("Divine Congregation: 2 life for each creature the target player controls, you included", () => {
    const b = mainPhase(3);
    b.play("Hill Giant");
    b.play("Hill Giant", 1);
    b.play("Hill Giant", 1);
    expect(cast(b, "Divine Congregation", { targets: [[playerTarget(1)]] })).toBe(true);
    expect(life(b)).toEqual([44, 40, 40]);
  });

  it("Encircling Fissure: the chosen opponent's creatures deal no combat damage, another's do", () => {
    const b = mainPhase(3);
    const theirs = b.play("Hill Giant", 1);
    const third = b.play("Hill Giant", 2);
    const land = b.play("Mountain");
    expect(cast(b, "Encircling Fissure", { targets: [[playerTarget(1)]] })).toBe(true);
    for (const giant of [theirs, third]) dealDamage(b.game, 0, 3, { source: giant.id, sourceController: giant.controller, combat: true });
    expect(life(b)[0]).toBe(37);
    expect(size(b, land)).toEqual([null, null]); // not cast for its awaken cost (CR 702.113a)
  });
});

describe("lasting effects about a chosen player's creatures", () => {
  it("Headliner Scarlett: only the target player's creatures can't block this turn", () => {
    const b = mainPhase(3);
    const theirs = b.play("Hill Giant", 1);
    const third = b.play("Hill Giant", 2);
    enter(b, "Headliner Scarlett", [[playerTarget(1)]]);
    expect([theirs, third].map((obj) => prohibited(b.game, Act.BLOCK, { obj }) !== null)).toEqual([true, false]);
  });
});

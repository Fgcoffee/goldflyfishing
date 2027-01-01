/**
 * "Otherwise, ...": what happens when the "if" before it didn't hold, or the
 * offer before it was declined (CR 608.2c); cards at random; spells cast free by
 * whoever the effect says, if they can be (CR 101.4, 601.3e).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import { playerTarget } from "../../src/kernel/ids";
import { settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { moveObject } from "../../src/rules/zones";
import { aim, cast, dies, fire, mainPhase, names, onBoard, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./otherwise_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

const library = (b: RealBoard, name: string, pid = 0): void => void moveObject(b.game, b.hand(name, pid), Zone.LIBRARY, { toTop: true });
const hand = (b: RealBoard, pid = 0): string[] => names(b, player(b.game, pid).hand);
const endStep = (b: RealBoard): void => fire(b, EventKind.END_STEP, { player: 0 });
const upkeep = (b: RealBoard, pid = 0): void => fire(b, EventKind.UPKEEP, { player: pid });

describe("Fecund Greenshell", () => {
  function arrives(top: string, yes: boolean): RealBoard {
    const b = mainPhase();
    b.play("Fecund Greenshell", 0);
    library(b, top);
    aim(b, [], 0, { chooseOptional: () => yes });
    moveObject(b.game, b.hand("Wall of Stone"), Zone.BATTLEFIELD);
    settle(b.game);
    while (b.game.stack.length > 0) { resolveTop(b.game); settle(b.game); }
    return b;
  }
  it("a land may go onto the battlefield tapped", () => {
    const b = arrives("Forest", true);
    expect(onBoard(b, "Forest")?.tapped).toBe(true);
  });
  it("a land kept back goes to hand too, as the card's rulings say", () => {
    const b = arrives("Forest", false);
    expect([onBoard(b, "Forest"), hand(b).includes("Forest")]).toEqual([undefined, true]);
  });
  it("any other card goes to hand", () => {
    const b = arrives("Lightning Bolt", true);
    expect(hand(b)).toContain("Lightning Bolt");
  });
});

describe("Meren: the battlefield or the hand", () => {
  for (const [experience, where] of [[2, "battlefield"], [1, "hand"]] as const) {
    it(`a two-drop with ${experience} experience goes to the ${where}`, () => {
      const b = mainPhase();
      b.play("Meren of Clan Nel Toth", 0);
      const bears = b.graveyard("Grizzly Bears", 0);
      player(b.game, 0).experience = experience;
      aim(b, [[bears.id]]);
      endStep(b);
      expect([onBoard(b, "Grizzly Bears") !== undefined, hand(b).includes("Grizzly Bears")]).toEqual([where === "battlefield", where === "hand"]);
    });
  }
  it("gives an experience counter for another creature that dies", () => {
    const b = mainPhase();
    b.play("Meren of Clan Nel Toth", 0);
    dies(b, b.play("Grizzly Bears", 0));
    expect(player(b.game, 0).experience).toBe(1);
  });
});

describe("Pippin's Bravery: with or without a Food", () => {
  for (const [food, yes, grown] of [[true, true, [6, 6]], [true, false, [4, 4]], [false, true, [4, 4]]] as const) {
    it(`${food ? "a Food" : "no Food"}, ${yes ? "offered" : "declined"}: ${grown.join("/")}`, () => {
      const b = mainPhase();
      const bears = b.play("Grizzly Bears", 0);
      if (food) b.play("Golden Egg", 0);
      cast(b, "Pippin's Bravery", { targets: [[bears.id]], more: { chooseOptional: () => yes } });
      expect(size(b, bears)).toEqual(grown);
      expect(onBoard(b, "Golden Egg") !== undefined).toBe(food && !yes);
    });
  }
});

describe("the target of the branch not taken (CR 601.2c)", () => {
  it("Pulling Teeth: that player discards one card when the clash isn't won", () => {
    const b = mainPhase();
    library(b, "Forest", 0); // mana value 0 on both sides: nobody wins
    library(b, "Forest", 1);
    b.hand("Forest", 1);
    b.hand("Mountain", 1);
    cast(b, "Pulling Teeth", { targets: [[playerTarget(1)]] });
    expect(hand(b, 1)).toHaveLength(1);
  });
});

describe("cards at random", () => {
  it("Deadbridge Chant: a creature card to the battlefield, another card to hand", () => {
    for (const [card, creature] of [["Grizzly Bears", true], ["Lightning Bolt", false]] as const) {
      const b = mainPhase();
      b.play("Deadbridge Chant", 0);
      b.graveyard(card, 0);
      upkeep(b);
      expect([onBoard(b, card) !== undefined, hand(b).includes(card)]).toEqual([creature, !creature]);
    }
  });
});

describe("cast free, if able, by the player whose turn it is", () => {
  it("Omen Machine: the land is put onto the battlefield, under that player's control", () => {
    const b = mainPhase();
    b.play("Omen Machine", 0);
    library(b, "Forest", 1);
    fire(b, EventKind.DRAW_STEP, { player: 1 });
    expect(onBoard(b, "Forest")?.controller).toBe(1);
  });
  it("Omen Machine: that player casts the creature, and it enters under their control", () => {
    const b = mainPhase();
    b.play("Omen Machine", 0);
    library(b, "Grizzly Bears", 1);
    fire(b, EventKind.DRAW_STEP, { player: 1 });
    const bears = onBoard(b, "Grizzly Bears");
    expect([bears?.controller, bears?.wasCast]).toEqual([1, true]);
  });
  it("Omen Machine: a spell with no legal target stays exiled", () => {
    const b = mainPhase();
    b.play("Omen Machine", 0);
    library(b, "Doom Blade", 1);
    fire(b, EventKind.DRAW_STEP, { player: 1 });
    expect(names(b, b.game.exile)).toEqual(["Doom Blade"]);
  });
  it("Wild Evocation: the one card in hand is cast", () => {
    const b = mainPhase();
    b.play("Wild Evocation", 0);
    b.hand("Grizzly Bears", 1);
    upkeep(b, 1);
    expect([onBoard(b, "Grizzly Bears")?.controller, hand(b, 1)]).toEqual([1, []]);
  });
});

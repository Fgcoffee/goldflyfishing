/** Cards whose readings looked right as working, and weren't, until read by hand (audit log F307). */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { dealCombatDamage, declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { activate, aim, cast, enter, life, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./hand_read_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const library = (b: RealBoard, ...cards: string[]): void => {
  for (const name of [...cards].reverse()) moveObject(b.game, b.hand(name, 0), Zone.LIBRARY, { toTop: true });
};
const held = (b: RealBoard): string[] => names(b, player(b.game, 0).hand);
/** Cast it with its optional additional cost paid, or not. */
function cast1(b: RealBoard, name: string, paid: boolean, targets: number[][]): void {
  const card = b.hand(name, 0);
  mana(b);
  b.game.priorityPlayer = 0;
  aim(b, targets);
  const way = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id && a.additionalCosts.length > 0 === paid);
  expect(perform(b.game, 0, { ...way!, targets })).toBe(true);
  resolveAll(b);
}
function attacks(b: RealBoard, id: number): void {
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  aim(b, [], 0, { declareAttackers: () => new Map([[id, 1]]) });
  declareAttackers(b.game);
  resolveAll(b);
}

describe("read by hand", () => {
  it("Kirtar's Wrath: no regenerating either way, and two Spirits with threshold (CR 701.19c)", () => {
    for (const threshold of [false, true]) {
      const b = mainPhase();
      b.play("Drudge Skeletons", 1).regenerationShields = 1;
      for (let i = 0; i < (threshold ? 7 : 0); i++) b.graveyard("Forest", 0);
      cast(b, "Kirtar's Wrath");
      expect(names(b, b.game.battlefield)).toEqual(threshold ? ["Spirit Token", "Spirit Token"] : []);
    }
  });

  it("Dark Intimations, exiled from the graveyard: the planeswalker just cast enters with one more loyalty counter", () => {
    const b = mainPhase();
    b.graveyard("Dark Intimations", 0);
    cast(b, "Nicol Bolas, Planeswalker");
    expect(onBoard(b, "Nicol Bolas, Planeswalker")?.counters.get("loyalty")).toBe(6);
    expect(names(b, b.game.exile)).toEqual(["Dark Intimations"]);
  });

  it("Curie draws its base power, counters aside (CR 613.4b)", () => {
    const b = mainPhase();
    const curie = b.play("Curie, Emergent Intelligence", 0);
    curie.counters.set("+1/+1", 2);
    attacks(b, curie.id);
    declareBlockers(b.game);
    dealCombatDamage(b.game);
    resolveAll(b);
    expect(held(b).length).toBe(1);
  });

  it("Ellywick Tumblestrum: 3 life for a legendary creature card only if it was taken", () => {
    for (const may of [true, false]) {
      const b = mainPhase();
      library(b, "Nicol Bolas, Planeswalker", "Drizzt Do'Urden", "Forest", "Forest", "Forest", "Forest");
      const ellywick = b.play("Ellywick Tumblestrum", 0);
      ellywick.counters.set("loyalty", 5);
      activate(b, ellywick, { more: { chooseOptional: () => may } }, 1);
      expect(held(b)).toEqual(may ? ["Drizzt Do'Urden"] : []);
      expect(life(b)[0]).toBe(may ? 43 : 40);
    }
  });

  it("See the Truth: one card from your hand, all three from elsewhere", () => {
    const b = mainPhase();
    library(b, "Forest", "Hill Giant", "Serra Angel");
    cast(b, "See the Truth");
    expect(held(b).length).toBe(1);
    const c = mainPhase();
    library(c, "Forest", "Hill Giant", "Serra Angel");
    const card = c.graveyard("See the Truth", 0);
    cast(c, "Yawgmoth's Will");
    mana(c);
    c.game.priorityPlayer = 0;
    const way = legalActions(c.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
    expect(perform(c.game, 0, { ...way!, targets: [] })).toBe(true);
    resolveAll(c);
    expect(held(c)).toEqual(["Forest", "Hill Giant", "Serra Angel"]);
  });

  it("Drizzt Do'Urden: counters for the difference, none for a smaller creature", () => {
    const b = mainPhase();
    const drizzt = b.play("Drizzt Do'Urden", 0);
    const big = b.play("Serra Angel", 1);
    const small = b.play("Drudge Skeletons", 1);
    cast(b, "Murder", { targets: [[small.id]] });
    expect(size(b, drizzt)).toEqual([3, 3]);
    cast(b, "Murder", { targets: [[big.id]] });
    expect(size(b, drizzt)).toEqual([4, 4]);
  });

  it("Witness Protection: a 1/1 Citizen with no abilities and only that name (CR 612.8)", () => {
    const b = mainPhase();
    const angel = b.play("Serra Angel", 1);
    cast(b, "Witness Protection", { targets: [[angel.id]] });
    const now = b.chars(angel);
    expect([now.name, now.power, now.toughness, now.typeLine.subtypes, now.abilities.length]).toEqual(["Legitimate Businessperson", 1, 1, ["Citizen"], 0]);
  });

  it("Chocobo Kick: its power, or twice that when kicked", () => {
    for (const kicked of [false, true]) {
      const b = mainPhase();
      const mine = b.play("Serra Angel", 0);
      const theirs = b.play("Colossal Dreadmaw", 1);
      b.play("Forest", 0);
      cast1(b, "Chocobo Kick", kicked, [[mine.id], [theirs.id]]);
      expect(names(b, player(b.game, 1).graveyard)).toEqual(kicked ? ["Colossal Dreadmaw"] : []);
    }
  });

  it("Marsh Casualties: the same player's creatures get -2/-2 when kicked", () => {
    for (const kicked of [false, true]) {
      const b = mainPhase();
      const mine = b.play("Serra Angel", 0);
      const theirs = b.play("Colossal Dreadmaw", 1);
      cast1(b, "Marsh Casualties", kicked, [[-2]]);
      expect([size(b, mine), size(b, theirs)]).toEqual([[4, 4], kicked ? [4, 4] : [5, 5]]);
    }
  });

  it("Mirror Universe Intrusion, kicked: a copy of each creature, one after another", () => {
    for (const kicked of [false, true]) {
      const b = mainPhase();
      const angel = b.play("Serra Angel", 1);
      b.play("Colossal Dreadmaw", 1);
      cast1(b, "Mirror Universe Intrusion", kicked, kicked ? [[-2]] : [[angel.id]]);
      expect(names(b, b.game.battlefield)).toEqual(["Colossal Dreadmaw", ...(kicked ? ["Colossal Dreadmaw"] : []), "Serra Angel", "Serra Angel"]);
    }
  });

  it("Behind the Mask: an artifact creature either way, which is a land still (CR 205.1b)", () => {
    for (const paid of [false, true]) {
      const b = mainPhase();
      const seat = b.play("Seat of the Synod", 1);
      for (let i = 0; i < 4; i++) b.graveyard("Colossal Dreadmaw", 0);
      cast1(b, "Behind the Mask", paid, [[seat.id]]);
      expect(size(b, seat)).toEqual(paid ? [1, 1] : [4, 3]);
      expect(b.chars(seat).typeLine.types).toBe(1 | 4 | 16); // artifact creature land
    }
  });

  it("Moon Girl and Devil Dinosaur is 6/6, not the card drawn", () => {
    const b = mainPhase();
    const both = b.play("Moon Girl and Devil Dinosaur", 0);
    cast(b, "Divination");
    expect(size(b, both)).toEqual([6, 6]);
  });

  it("Everflame Eidolon pumps itself while it's no Aura", () => {
    const b = mainPhase();
    const eidolon = b.play("Everflame Eidolon", 0);
    activate(b, eidolon);
    expect(size(b, eidolon)).toEqual([2, 1]);
  });

  it("Chief Montgomery Scott: +1/+1 counters on the creature as it enters, for each differently named land", () => {
    const b = mainPhase();
    const scott = b.play("Chief Montgomery Scott", 0);
    for (const land of ["Forest", "Island", "Forest"]) b.play(land, 0);
    b.hand("Hill Giant", 0);
    activate(b, scott, { more: { chooseOptional: () => true } });
    expect([...onBoard(b, "Hill Giant")!.counters]).toEqual([["+1/+1", 2]]);
  });

  it("Trench Gorger: its size is settled by the lands exiled", () => {
    const b = mainPhase();
    enter(b, "Trench Gorger", [], 0, { chooseOptional: () => true });
    const gorger = onBoard(b, "Trench Gorger")!;
    expect(size(b, gorger)).toEqual([5, 5]);
  });

  it("Overload, kicked or not; Welcome to the Fold", () => {
    for (const kicked of [false, true]) {
      const b = mainPhase();
      const four = b.play("Hedron Archive", 1);
      const one = b.play("Sol Ring", 1);
      cast1(b, "Overload", kicked, [[four.id]]);
      cast1(b, "Overload", kicked, [[one.id]]);
      expect(names(b, player(b.game, 1).graveyard)).toEqual(kicked ? ["Hedron Archive", "Sol Ring"] : ["Sol Ring"]);
    }
    const b = mainPhase();
    const angel = b.play("Serra Angel", 1);
    const bears = b.play("Grizzly Bears", 1);
    cast(b, "Welcome to the Fold", { targets: [[angel.id]] });
    cast(b, "Welcome to the Fold", { targets: [[bears.id]] });
    expect([angel.controller, bears.controller]).toEqual([1, 0]);
  });

  it("Jett Reno: surveil, or a card with power 4", () => {
    for (const big of [false, true]) {
      const b = mainPhase();
      const jett = b.play("Jett Reno, Problem Solver", 0);
      if (big) jett.counters.set("+1/+1", 4);
      attacks(b, jett.id);
      expect(held(b).length).toBe(big ? 1 : 0);
    }
  });
});

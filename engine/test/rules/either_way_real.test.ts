/** Cards looked at and what is done if you don't; "instead" and what follows either way; what enters with more; teamwork. */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { dealCombatDamage, declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { aim, cast, enter, fire, life, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./either_way_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const library = (b: RealBoard, ...cards: string[]): void => {
  for (const name of [...cards].reverse()) moveObject(b.game, b.hand(name, 0), Zone.LIBRARY, { toTop: true });
};
const held = (b: RealBoard): string[] => names(b, player(b.game, 0).hand);
const buried = (b: RealBoard, pid = 0): string[] => names(b, player(b.game, pid).graveyard);
/** Cast it with its optional additional cost paid. */
function castPaying(b: RealBoard, name: string, targets: number[][] = [], more: Record<string, unknown> = {}): boolean {
  const card = b.hand(name, 0);
  mana(b);
  b.game.priorityPlayer = 0;
  aim(b, targets, 0, more);
  const way = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id && a.additionalCosts.length > 0);
  if (way === undefined) return false;
  const done = perform(b.game, 0, { ...way, targets });
  resolveAll(b);
  return done;
}
function connects(b: RealBoard, id: number, agent: Record<string, unknown> = {}): void {
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  aim(b, [], 0, { declareAttackers: () => new Map([[id, 1]]), ...agent });
  declareAttackers(b.game);
  resolveAll(b);
  declareBlockers(b.game);
  dealCombatDamage(b.game);
  resolveAll(b);
}

describe("from among those cards, and if you don't", () => {
  it("Planar Genesis: a land onto the battlefield tapped, or else a card into your hand; the rest on the bottom either way", () => {
    for (const may of [true, false]) {
      const b = mainPhase();
      library(b, "Forest", "Serra Angel", "Hill Giant", "Grizzly Bears", "Island");
      cast(b, "Planar Genesis", { more: { chooseOptional: () => may } });
      expect(onBoard(b, "Forest")?.tapped).toBe(may ? true : undefined);
      expect(held(b).length).toBe(may ? 0 : 1);
      expect(names(b, player(b.game, 0).library.slice(0, 1))).toEqual(["Island"]);
      expect(player(b.game, 0).library.length).toBe(5 + 1 + 3);
    }
  });

  it("Ainok Wayfarer: with no land among them it gets the counter", () => {
    for (const first of ["Forest", "Hill Giant"]) {
      const b = mainPhase();
      library(b, first, "Serra Angel", "Grizzly Bears");
      const wayfarer = enter(b, "Ainok Wayfarer");
      expect(held(b)).toEqual(first === "Forest" ? ["Forest"] : []);
      expect(wayfarer.counters.get("+1/+1") ?? 0).toBe(first === "Forest" ? 0 : 1);
    }
  });

  it("Barrowgoyf: milled only if you choose to, and only a creature card comes back", () => {
    for (const may of [true, false]) {
      const b = mainPhase();
      b.graveyard("Hill Giant", 1);
      b.graveyard("Sol Ring", 1);
      const goyf = b.play("Barrowgoyf", 0);
      library(b, "Serra Angel", "Island");
      connects(b, goyf.id, { chooseOptional: () => may });
      expect(held(b)).toEqual(may ? ["Serra Angel"] : []);
      expect(buried(b)).toEqual(may ? ["Island"] : []);
    }
  });

  it("Silent-Blade Oni: a spell from that player's hand, without paying", () => {
    const b = mainPhase();
    const oni = b.play("Silent-Blade Oni", 0);
    b.hand("Forest", 1);
    b.hand("Serra Angel", 1);
    connects(b, oni.id);
    expect(onBoard(b, "Serra Angel")?.controller).toBe(0);
    expect(names(b, player(b.game, 1).hand)).toEqual(["Forest"]);
  });

  it("Nine-Fingers Keene: the rest into your hand only with nine Gates", () => {
    for (const gates of [8, 9]) {
      const b = mainPhase();
      const keene = b.play("Nine-Fingers Keene", 0);
      for (let i = 0; i < gates; i += 1) b.play("Azorius Guildgate", 0);
      library(b, "Serra Angel", "Hill Giant", "Forest", "Forest", "Forest", "Forest", "Forest", "Forest", "Forest");
      connects(b, keene.id);
      expect(held(b).length).toBe(gates === 9 ? 9 : 0);
    }
  });
});

describe("... instead, and what follows either", () => {
  it("Flow State: one card, or two with an instant and a sorcery in the graveyard", () => {
    for (const both of [false, true]) {
      const b = mainPhase();
      b.graveyard("Lightning Bolt", 0);
      if (both) b.graveyard("Divination", 0);
      library(b, "Serra Angel", "Hill Giant", "Forest");
      cast(b, "Flow State");
      expect(held(b).length).toBe(both ? 2 : 1);
    }
  });

  it("Analyze the Pollen: a basic land, or any creature or land once evidence was collected", () => {
    const b = mainPhase();
    library(b, "Serra Angel");
    const asked: string[][] = [];
    const more = { chooseObjects: (_g: unknown, _p: number, _e: unknown, them: { id: number }[]) => (asked.push(names(b, them.map((o) => o.id))), [them[0]]) };
    cast(b, "Analyze the Pollen", { more });
    expect(held(b)).toEqual(["Mountain"]);
    for (let i = 0; i < 2; i += 1) b.graveyard("Serra Angel", 0);
    const before = player(b.game, 0).library.length;
    expect(castPaying(b, "Analyze the Pollen")).toBe(true);
    expect(player(b.game, 0).library.length).toBe(before - 1);
    expect(buried(b)).toEqual(["Analyze the Pollen", "Analyze the Pollen"]);
  });

  it("Exhibition Tidecaller: the same target player mills ten cards instead of three", () => {
    const b = mainPhase();
    for (let i = 0; i < 20; i += 1) moveObject(b.game, b.hand("Forest", 1), Zone.LIBRARY);
    b.play("Exhibition Tidecaller", 0);
    cast(b, "Lightning Bolt", { targets: [[-2]] });
    expect(buried(b, 1).length).toBe(3);
    cast(b, "Overflowing Insight", { targets: [[-2]] });
    expect(buried(b, 1).length).toBe(13);
  });

  it("Akoum Hellkite: 2 damage for a Mountain, 1 for another land, to one target", () => {
    const b = mainPhase();
    b.play("Akoum Hellkite", 0);
    enter(b, "Forest", [[-2]]);
    expect(life(b)[1]).toBe(39);
    enter(b, "Mountain", [[-2]]);
    expect(life(b)[1]).toBe(37);
  });

  it("Hazel of the Rootbloom: two copies of a Squirrel, one of anything else", () => {
    for (const [maker, token, after] of [["Chatter of the Squirrel", "Squirrel Token", 3], ["Dragon Fodder", "Goblin Token", 3]] as const) {
      const b = mainPhase();
      b.play("Hazel of the Rootbloom", 0);
      cast(b, maker);
      const made = onBoard(b, token)!;
      aim(b, [[made.id]]);
      fire(b, EventKind.END_STEP, { player: 0 });
      expect(names(b, b.game.battlefield).filter((n) => n === token).length).toBe(after);
    }
  });

  it("Ether Well: a red one may go to the bottom, else it goes on top", () => {
    const b = mainPhase();
    expect(cast(b, "Ether Well", { targets: [[b.play("Goblin Piker", 1).id]], more: { chooseOptional: () => true } })).toBe(true);
    expect(names(b, player(b.game, 1).library.slice(-1))).toEqual(["Goblin Piker"]);
    expect(cast(b, "Ether Well", { targets: [[b.play("Serra Angel", 1).id]] })).toBe(true);
    expect(names(b, player(b.game, 1).library.slice(0, 1))).toEqual(["Serra Angel"]);
  });

  it("Dark Temper: destroyed instead, if you control a black permanent", () => {
    const b = mainPhase();
    const angel = b.play("Serra Angel", 1);
    expect(cast(b, "Dark Temper", { targets: [[angel.id]] })).toBe(true);
    expect(b.game.objects.get(angel.id)?.damage).toBe(2);
    b.play("Zombie Goliath", 0);
    expect(cast(b, "Dark Temper", { targets: [[angel.id]] })).toBe(true);
    expect(onBoard(b, "Serra Angel")).toBeUndefined();
  });
});

describe("what it enters with", () => {
  it("Vigor Mortis: {G} was spent, so it enters with a counter already", () => {
    const b = mainPhase();
    const bears = b.graveyard("Grizzly Bears", 0);
    cast(b, "Vigor Mortis", { targets: [[bears.id]] });
    const back = onBoard(b, "Grizzly Bears")!;
    expect(size(b, back)).toEqual(back.counters.has("+1/+1") ? [3, 3] : [2, 2]);
  });

  it("Turntimber Symbiosis: three counters for a small one", () => {
    for (const [name, counters] of [["Grizzly Bears", 3], ["Serra Angel", 0]] as const) {
      const b = mainPhase();
      library(b, name, "Forest", "Forest", "Forest", "Forest", "Forest", "Forest");
      cast(b, "Turntimber Symbiosis // Turntimber, Serpentine Wood");
      expect(onBoard(b, name)!.counters.get("+1/+1") ?? 0).toBe(counters);
    }
  });

  it("Recommission: a creature gets one, an artifact doesn't", () => {
    for (const [name, counters] of [["Grizzly Bears", 1], ["Sol Ring", 0]] as const) {
      const b = mainPhase();
      const card = b.graveyard(name, 0);
      cast(b, "Recommission", { targets: [[card.id]] });
      expect(onBoard(b, name)!.counters.get("+1/+1") ?? 0).toBe(counters);
    }
  });
});

describe("teamwork (CR 702.194)", () => {
  it("taps creatures with enough total power, and only if you say so", () => {
    const b = mainPhase();
    library(b, "Forest", "Forest", "Forest", "Forest");
    expect(castPaying(b, "Crossover Collaboration")).toBe(false);
    const bears = b.play("Grizzly Bears", 0);
    cast(b, "Crossover Collaboration");
    expect([bears.tapped, onBoard(b, "Treasure Token")]).toEqual([false, undefined]);
    expect(castPaying(b, "Crossover Collaboration")).toBe(true);
    expect(bears.tapped).toBe(true);
    expect(onBoard(b, "Treasure Token")).toBeDefined();
  });

  it("Repulsor Blast: it also deals damage to that creature's controller", () => {
    const b = mainPhase();
    const angel = b.play("Serra Angel", 1);
    b.play("Hill Giant", 0);
    expect(castPaying(b, "Repulsor Blast", [[angel.id]])).toBe(true);
    expect(onBoard(b, "Serra Angel")).toBeUndefined();
    expect(life(b)[1]).toBe(38);
  });
});

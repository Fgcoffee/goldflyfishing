/**
 * Choices made as a creature enters (CR 614.1c): riot (702.136), unleash
 * (702.98) and tribute (702.104); and "each player may ..." (CR 101.4,
 * 608.2d), which each of them decides and does.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { cast, dies, enter, mainPhase, names, onBoard, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./entry_choice_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

const now = (b: RealBoard, o: GameObject): GameObject => b.game.objects.get(o.id)!;
const hasHaste = (b: RealBoard, o: GameObject): boolean => b.chars(now(b, o)).abilities.some((a) => a.keyword?.toLowerCase() === "haste");
const counters = (b: RealBoard, o: GameObject): number => now(b, o).counters.get("+1/+1") ?? 0;

describe("riot (CR 702.136a)", () => {
  it("a +1/+1 counter or haste, as its controller chooses", () => {
    const seen = [0, 1].map((option) => {
      const b = mainPhase();
      const goblin = enter(b, "Zhur-Taa Goblin", [], 0, { chooseEntryOption: () => option });
      return [counters(b, goblin), hasHaste(b, goblin)];
    });
    expect(seen).toEqual([[1, false], [0, true]]);
  });
  it("Rhythm of the Wild gives it to your nontoken creatures as they enter; two riots are two choices (CR 702.136b)", () => {
    const b = mainPhase();
    b.play("Rhythm of the Wild");
    expect(counters(b, enter(b, "Grizzly Bears"))).toBe(1);
    expect(counters(b, enter(b, "Grizzly Bears", [], 1))).toBe(0);
    const picks = [0, 1];
    const goblin = enter(b, "Zhur-Taa Goblin", [], 0, { chooseEntryOption: () => picks.shift()! });
    expect([counters(b, goblin), hasHaste(b, goblin)]).toEqual([1, true]);
    dies(b, onBoard(b, "Rhythm of the Wild")!);
    expect([counters(b, goblin), hasHaste(b, goblin)]).toEqual([1, true]);
  });
});

describe("unleash (CR 702.98a)", () => {
  it("its controller may decline the counter", () => {
    for (const yes of [true, false]) {
      const b = mainPhase();
      const cackler = enter(b, "Rakdos Cackler", [], 0, { chooseOptional: () => yes });
      expect(size(b, now(b, cackler))).toEqual(yes ? [2, 2] : [1, 1]);
    }
  });
});

describe("tribute (CR 702.104)", () => {
  it("the opponent its controller chooses decides; unpaid, the other ability triggers", () => {
    for (const pays of [true, false]) {
      const b = mainPhase(3);
      const asked: number[] = [];
      for (const pid of [1, 2]) setAgent(b.game, pid, { chooseOptional: () => (asked.push(pid), pays) });
      const bird = enter(b, "Ornitharch", [], 0, { chooseTributePayer: () => 2, chooseOptional: () => (asked.push(0), true) });
      expect([asked, counters(b, bird), names(b, b.game.battlefield).filter((n) => n === "Bird Token").length]).toEqual([[2], pays ? 2 : 0, pays ? 0 : 2]);
    }
  });
});

describe('"each player may ..."', () => {
  it("Veteran Explorer: each player searches their own library, or doesn't", () => {
    const b = mainPhase(3);
    const explorer = b.play("Veteran Explorer");
    for (const pid of [0, 1, 2]) setAgent(b.game, pid, { chooseOptional: () => pid !== 1 });
    dies(b, explorer);
    const lands = [0, 1, 2].map((pid) => b.game.battlefield.filter((id) => b.game.objects.get(id)!.controller === pid).length);
    expect(lands).toEqual([2, 0, 2]);
  });
  it("Raphael's Technique: those who do discard their own hand and draw seven", () => {
    const b = mainPhase(3);
    for (let i = 0; i < 7; i += 1) moveObject(b.game, b.hand("Mountain", 1), Zone.LIBRARY);
    b.hand("Hill Giant", 1);
    b.hand("Grizzly Bears", 2);
    for (const pid of [1, 2]) setAgent(b.game, pid, { chooseOptional: () => pid === 1 });
    cast(b, "Raphael's Technique", { more: { chooseOptional: () => false } });
    expect([names(b, player(b.game, 1).graveyard).includes("Hill Giant"), names(b, player(b.game, 2).hand), player(b.game, 0).hand.length]).toEqual([true, ["Grizzly Bears"], 0]);
    expect(player(b.game, 1).hand.length).toBe(7);
  });
});

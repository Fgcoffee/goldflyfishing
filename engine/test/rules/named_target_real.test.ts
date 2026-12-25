/**
 * "Choose target creature." as an instruction of its own (CR 601.2c, 115.1),
 * "Otherwise, ..." as the other branch of the question before it (CR
 * 608.2c), and one verb with several targets, "destroy target creature and
 * target land" (CR 115.3).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { event, EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { playerTarget } from "../../src/kernel/ids";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { emit } from "../../src/rules/emit";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { addRealDocuments, RealBoard } from "./real_cards";
import CARDS from "./named_target_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

function board(players = 2): RealBoard {
  const b = new RealBoard(players);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  return b;
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (!b.game.gameOver && b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
const names = (b: RealBoard, ids: readonly number[]): string[] => ids.map((id) => b.chars(b.game.objects.get(id)!).name).sort();
const inPlay = (b: RealBoard, pid?: number): string[] =>
  names(b, b.game.battlefield.filter((id) => pid === undefined || b.game.objects.get(id)!.controller === pid));
function library(b: RealBoard, name: string, owner = 0): GameObject {
  const obj = b.hand(name, owner);
  moveObject(b.game, obj, Zone.LIBRARY);
  return player(b.game, owner).library.map((id) => b.game.objects.get(id)!).find((o) => b.chars(o).name === name)!;
}
/** Cast from hand with these targets (one list a target group). */
function cast(b: RealBoard, name: string, targets: number[][]): void {
  const obj = b.hand(name);
  for (const colour of [0, 1, 2, 4, 8, 16]) addMana(player(b.game, 0).manaPool, manaKind(colour), 9);
  setAgent(b.game, 0, { chooseTargets: () => targets } as never);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === obj.id)!;
  expect(perform(b.game, 0, { ...act, targets })).toBe(true);
  resolveAll(b);
}
function enter(b: RealBoard, name: string, targets: number[][] = []): GameObject {
  if (targets.length > 0) setAgent(b.game, 0, { chooseTargets: () => targets } as never);
  moveObject(b.game, b.hand(name), Zone.BATTLEFIELD);
  settle(b.game);
  const made = b.game.objects.get(b.game.battlefield[b.game.battlefield.length - 1]!)!;
  resolveAll(b);
  return made;
}

describe("Choose target ... (CR 601.2c)", () => {
  it("Malakir Rebirth: 2 life, and the creature chosen comes back tapped when it dies", () => {
    const b = board();
    const bear = b.play("Grizzly Bears");
    cast(b, "Malakir Rebirth // Malakir Mire", [[bear.id]]);
    expect(player(b.game, 0).life).toBe(38);
    moveObject(b.game, bear, Zone.GRAVEYARD);
    resolveAll(b);
    expect(inPlay(b)).toEqual(["Grizzly Bears"]);
    expect(b.game.objects.get(b.game.battlefield[0]!)!.tapped).toBe(true);
  });

  it("Malakir Rebirth: its only target gone, the spell does nothing (CR 608.2b)", () => {
    const b = board();
    const bear = b.play("Grizzly Bears");
    const spell = b.hand("Malakir Rebirth // Malakir Mire");
    for (const colour of [0, 1, 2, 4, 8, 16]) addMana(player(b.game, 0).manaPool, manaKind(colour), 9);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === spell.id)!;
    expect(perform(b.game, 0, { ...act, targets: [[bear.id]] })).toBe(true);
    moveObject(b.game, bear, Zone.HAND);
    resolveAll(b);
    expect(player(b.game, 0).life).toBe(40);
  });

  it("Curious Herd: as many Beasts as the chosen opponent has artifacts", () => {
    const b = board(3);
    b.play("Sol Ring", 1);
    b.play("Sol Ring", 2);
    b.play("Sol Ring", 2);
    b.play("Sol Ring", 0);
    cast(b, "Curious Herd", [[playerTarget(2)]]);
    expect(inPlay(b, 0).filter((n) => n.includes("Beast")).length).toBe(2);
  });

  it("Cavern-Hoard Dragon: a Treasure for each artifact the damaged player controls, not yours", () => {
    const b = board();
    const dragon = b.play("Cavern-Hoard Dragon");
    b.play("Sol Ring", 0);
    b.play("Sol Ring", 1);
    b.play("Sol Ring", 1);
    emit(b.game, event(EventKind.COMBAT_DAMAGE_DEALT, { player: 1, source: dragon.id, sourceController: 0, amount: 6 }));
    resolveAll(b);
    expect(inPlay(b, 0).filter((n) => n.startsWith("Treasure")).length).toBe(2);
  });

  it("Shackle Slinger: a tapped creature gets a stun counter; otherwise it is tapped", () => {
    for (const tapped of [true, false]) {
      const b = board();
      b.play("Shackle Slinger");
      const bear = b.play("Grizzly Bears", 1);
      bear.tapped = tapped;
      setAgent(b.game, 0, { chooseTargets: () => [[bear.id]] } as never);
      for (let i = 0; i < 2; i += 1) {
        const petal = b.hand("Lotus Petal");
        const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === petal.id)!;
        expect(perform(b.game, 0, act)).toBe(true);
        resolveAll(b);
      }
      expect(bear.tapped).toBe(true);
      expect(bear.counters.get("stun") ?? 0).toBe(tapped ? 1 : 0);
    }
  });
});

describe("when you cycle this card, you may pay {X} (CR 702.29c, 107.3)", () => {
  it("Decree of Justice: as many Soldiers as was paid, not the cycling cost's X", () => {
    const b = board();
    library(b, "Forest"); // to draw
    const decree = b.hand("Decree of Justice");
    addMana(player(b.game, 0).manaPool, manaKind(1), 7);
    setAgent(b.game, 0, { chooseX: () => 3 } as never);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === decree.id)!;
    expect(perform(b.game, 0, act)).toBe(true);
    resolveAll(b);
    expect(inPlay(b, 0).filter((n) => n.includes("Soldier")).length).toBe(3);
  });
});

describe("Otherwise, ... (CR 608.2c)", () => {
  it("Coiling Oracle: a land goes onto the battlefield, anything else into your hand", () => {
    const land = board();
    library(land, "Forest");
    enter(land, "Coiling Oracle");
    expect(inPlay(land)).toEqual(["Coiling Oracle", "Forest"]);
    expect(player(land.game, 0).hand.length).toBe(0);
    const other = board();
    library(other, "Divination");
    enter(other, "Coiling Oracle");
    expect(inPlay(other)).toEqual(["Coiling Oracle"]);
    expect(names(other, player(other.game, 0).hand)).toEqual(["Divination"]);
  });

  it("Giant Opportunity: no Foods sacrificed, three Foods made", () => {
    const b = board();
    cast(b, "Giant Opportunity", []);
    expect(inPlay(b).map((n) => n.split(" ")[0])).toEqual(["Food", "Food", "Food"]);
    expect(inPlay(b).length).toBe(3);
  });
});

describe("one verb, several targets (CR 115.3)", () => {
  it("Decimate: destroys one of each", () => {
    const b = board();
    const ids = [b.play("Sol Ring", 1), b.play("Grizzly Bears", 1), b.play("Unholy Annex // Ritual Chamber", 1), b.play("Forest", 1)].map((o) => o.id);
    b.play("Air Elemental", 1);
    cast(b, "Decimate", ids.map((id) => [id]));
    expect(inPlay(b)).toEqual(["Air Elemental"]);
  });

  it("Plague Spores: \"they can't be regenerated\" is about both (CR 701.19c)", () => {
    const b = board();
    const bear = b.play("Grizzly Bears", 1);
    const land = b.play("Forest", 1);
    for (const o of [bear, land]) o.regenerationShields = 1;
    cast(b, "Plague Spores", [[bear.id], [land.id]]);
    expect(inPlay(b)).toEqual([]);
  });

  it("Decimate: with no land to target, it can't be cast (CR 601.2c)", () => {
    const b = board();
    for (const n of ["Sol Ring", "Grizzly Bears", "Unholy Annex // Ritual Chamber"]) b.play(n, 1);
    const spell = b.hand("Decimate");
    for (const colour of [0, 1, 2, 4, 8, 16]) addMana(player(b.game, 0).manaPool, manaKind(colour), 9);
    expect(legalActions(b.game, 0).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === spell.id)).toBe(false);
  });

  it("Peel from Reality: one of yours and one of theirs, each to its owner's hand", () => {
    const b = board();
    const mine = b.play("Grizzly Bears", 0);
    const theirs = b.play("Air Elemental", 1);
    cast(b, "Peel from Reality", [[mine.id], [theirs.id]]);
    expect(names(b, player(b.game, 0).hand)).toEqual(["Grizzly Bears"]);
    expect(names(b, player(b.game, 1).hand)).toEqual(["Air Elemental"]);
  });

  it("Shreds of Sanity: both cards come from your graveyard", () => {
    const b = board();
    const bolt = b.graveyard("Lightning Bolt");
    const draw = b.graveyard("Divination");
    cast(b, "Shreds of Sanity", [[bolt.id], [draw.id]]);
    expect(names(b, player(b.game, 0).hand).concat(names(b, player(b.game, 0).graveyard)).sort()).toEqual(["Divination", "Lightning Bolt"]);
    expect(player(b.game, 0).hand.length).toBe(1);
  });

  it("Don & Leo: \"them\" is both things exiled", () => {
    const b = board();
    b.play("Don & Leo, Problem Solvers");
    const ring = b.play("Sol Ring");
    const bear = b.play("Grizzly Bears");
    ring.tapped = true;
    bear.tapped = true;
    setAgent(b.game, 0, { chooseTargets: () => [[ring.id], [bear.id]] } as never);
    emit(b.game, event(EventKind.END_STEP, { player: 0 }));
    resolveAll(b);
    expect(inPlay(b)).toEqual(["Don & Leo, Problem Solvers", "Grizzly Bears", "Sol Ring"].sort());
    expect(b.game.battlefield.every((id) => !b.game.objects.get(id)!.tapped)).toBe(true);
  });
});

describe("two questions in a row (CR 608.2c, F182)", () => {
  const satchel = (top: string): { life: number; play: string[] } => {
    const b = board();
    const bag = b.play("Druidic Satchel");
    library(b, top);
    addMana(player(b.game, 0).manaPool, manaKind(0), 2);
    const before = player(b.game, 0).life;
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === bag.id)!;
    expect(perform(b.game, 0, act)).toBe(true);
    resolveAll(b);
    return { life: player(b.game, 0).life - before, play: inPlay(b, 0).filter((n) => n !== "Druidic Satchel") };
  };
  it("Druidic Satchel: a creature, a land, or neither", () => {
    expect(satchel("Forest")).toEqual({ life: 0, play: ["Forest"] });
    expect(satchel("Divination")).toEqual({ life: 2, play: [] });
    expect(satchel("Grizzly Bears").life).toBe(0);
    expect(satchel("Grizzly Bears").play).toHaveLength(1);
  });

  it("Fires of Victory: the damage, not kicked", () => {
    const b = board();
    const bear = b.play("Grizzly Bears", 1);
    for (let i = 0; i < 2; i += 1) b.hand("Forest");
    cast(b, "Fires of Victory", [[bear.id]]);
    expect(inPlay(b, 1)).toEqual([]);
  });
});

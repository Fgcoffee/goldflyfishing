/**
 * "If that creature would die this turn, exile it instead" (CR 614.1a, 700.4),
 * "If that spell would be put into your graveyard, exile it instead" about a
 * spell cast as an ability resolves (CR 608.2g), and "remove a counter from
 * a permanent you control" as a cost (CR 118.3).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import { addCounters } from "../../src/rules/cr100_game_concepts/actions";
import { playerTarget } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { addRealDocuments, RealBoard } from "./real_cards";
import CARDS from "./exiled_instead_cards.json";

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
function names(b: RealBoard, ids: readonly number[]): string[] {
  return ids.map((id) => b.chars(b.game.objects.get(id)!).name).sort();
}
const graveyard = (b: RealBoard, pid: number): string[] => names(b, player(b.game, pid).graveyard);
const exiled = (b: RealBoard): string[] => names(b, [...b.game.exile]);
function mana(b: RealBoard): void {
  for (const colour of [0, 1, 2, 4, 8, 16]) addMana(player(b.game, 0).manaPool, manaKind(colour), 9);
}
function cast(b: RealBoard, name: string, targets: number[][] = [], options: { x?: number } = {}): void {
  const obj = b.hand(name);
  mana(b);
  b.game.priorityPlayer = 0;
  setAgent(b.game, 0, { chooseTargets: () => targets } as never);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === obj.id)!;
  expect(perform(b.game, 0, { ...act, targets, xValue: options.x ?? 0 })).toBe(true);
  resolveAll(b);
}
function inGraveyard(b: RealBoard, name: string, owner = 0): GameObject {
  moveObject(b.game, b.hand(name, owner), Zone.GRAVEYARD);
  return player(b.game, owner).graveyard.map((id) => b.game.objects.get(id)!).find((o) => b.chars(o).name === name)!;
}

describe("would die this turn, exile it instead (CR 614.1a)", () => {
  it("Lava Coil: the creature it kills is exiled, and no other", () => {
    const b = board();
    const bear = b.play("Grizzly Bears", 1);
    const giant = b.play("Hill Giant", 1);
    cast(b, "Lava Coil", [[bear.id]]);
    expect(exiled(b)).toEqual(["Grizzly Bears"]);
    cast(b, "Doom Blade", [[giant.id]]);
    expect(graveyard(b, 1)).toEqual(["Hill Giant"]);
  });

  it("Lava Coil: a creature that survives it is still exiled if it dies later this turn", () => {
    const b = board();
    const myr = b.play("Darksteel Myr", 1);
    cast(b, "Lava Coil", [[myr.id]]);
    expect(names(b, b.game.battlefield)).toEqual(["Darksteel Myr"]);
    moveObject(b.game, b.game.objects.get(myr.id)!, Zone.GRAVEYARD);
    expect(exiled(b)).toEqual(["Darksteel Myr"]);
  });

  it("Lava Coil: leaving for the hand isn't dying (CR 700.4)", () => {
    const b = board();
    const myr = b.play("Darksteel Myr", 1);
    cast(b, "Lava Coil", [[myr.id]]);
    moveObject(b.game, b.game.objects.get(myr.id)!, Zone.HAND);
    expect(exiled(b)).toEqual([]);
    expect(names(b, player(b.game, 1).hand)).toEqual(["Darksteel Myr"]);
  });

  it("Anger of the Gods: everything it damaged, not what came later", () => {
    const b = board();
    b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 1);
    cast(b, "Anger of the Gods");
    expect(exiled(b)).toEqual(["Grizzly Bears", "Hill Giant"]);
    const late = b.play("Grizzly Bears", 1);
    moveObject(b.game, late, Zone.GRAVEYARD);
    expect(graveyard(b, 1)).toEqual(["Grizzly Bears"]);
  });

  it("Flaying Tendrils: any creature that would die this turn, one that came later too (CR 611.2c)", () => {
    const b = board();
    b.play("Grizzly Bears", 1);
    cast(b, "Flaying Tendrils");
    expect(exiled(b)).toEqual(["Grizzly Bears"]);
    moveObject(b.game, b.play("Hill Giant", 1), Zone.GRAVEYARD);
    expect(exiled(b)).toEqual(["Grizzly Bears", "Hill Giant"]);
  });
});

describe("cast from a graveyard, then exiled (CR 614.1a)", () => {
  it("Torrential Gearhulk: Lightning Bolt from the graveyard, free, and then exiled", () => {
    const b = board();
    const bolt = inGraveyard(b, "Lightning Bolt");
    let asked = 0;
    setAgent(b.game, 0, { chooseTargets: () => (asked++ === 0 ? [[bolt.id]] : [[playerTarget(1)]]) } as never);
    moveObject(b.game, b.hand("Torrential Gearhulk"), Zone.BATTLEFIELD);
    resolveAll(b);
    expect(player(b.game, 1).life).toBe(37);
    expect(exiled(b)).toEqual(["Lightning Bolt"]);
    expect(graveyard(b, 0)).toEqual([]);
  });

  it("Lightning Bolt cast from hand in the same game still goes to the graveyard", () => {
    const b = board();
    cast(b, "Lightning Bolt", [[playerTarget(1)]]);
    expect(graveyard(b, 0)).toEqual(["Lightning Bolt"]);
  });
});

describe("remove a counter from a permanent you control (CR 118.3)", () => {
  const abilitiesOf = (b: RealBoard, obj: GameObject) =>
    legalActions(b.game, 0).filter((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === obj.id);

  it("Hopeful Initiate: two +1/+1 counters from among creatures you control, off two of them", () => {
    const b = board();
    const initiate = b.play("Hopeful Initiate");
    const bear = b.play("Grizzly Bears");
    const giant = b.play("Hill Giant");
    const theirs = b.play("Grizzly Bears", 1);
    const ring = b.play("Sol Ring", 1);
    mana(b);
    b.game.priorityPlayer = 0;
    addCounters(b.game, theirs, "+1/+1", 5);
    addCounters(b.game, bear, "+1/+1", 1);
    expect(abilitiesOf(b, initiate)).toEqual([]); // one of yours isn't enough
    addCounters(b.game, giant, "+1/+1", 1);
    const act = abilitiesOf(b, initiate)[0]!;
    expect(act).toBeDefined();
    setAgent(b.game, 0, { chooseTargets: () => [[ring.id]] } as never);
    expect(perform(b.game, 0, { ...act, targets: [[ring.id]] })).toBe(true);
    resolveAll(b);
    expect(counterCount(bear, "+1/+1") + counterCount(giant, "+1/+1")).toBe(0);
    expect(counterCount(theirs, "+1/+1")).toBe(5);
    expect(graveyard(b, 1)).toEqual(["Sol Ring"]);
  });

  it("Glen Elendra Guardian: a counter of any kind from itself, and not without one", () => {
    const b = board();
    const guardian = b.play("Glen Elendra Guardian");
    const spell = b.hand("Lightning Bolt", 1);
    addMana(player(b.game, 1).manaPool, manaKind(8), 1);
    b.game.priorityPlayer = 1;
    const bolt = legalActions(b.game, 1).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === spell.id)!;
    expect(perform(b.game, 1, { ...bolt, targets: [[playerTarget(0)]] })).toBe(true);
    const onStack = b.game.stack[b.game.stack.length - 1]!;
    mana(b);
    b.game.priorityPlayer = 0;
    guardian.counters.clear();
    expect(abilitiesOf(b, guardian)).toEqual([]);
    addCounters(b.game, guardian, "-1/-1", 1);
    const act = abilitiesOf(b, guardian)[0]!;
    expect(perform(b.game, 0, { ...act, targets: [[onStack]] })).toBe(true);
    expect(counterCount(guardian, "-1/-1")).toBe(0);
  });
});

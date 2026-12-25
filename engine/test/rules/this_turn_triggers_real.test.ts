/**
 * "Whenever you cast a creature spell this turn, draw a card" on an instant
 * or sorcery creates a delayed triggered ability that lasts until the turn
 * ends (CR 603.7a-b); it isn't a triggered ability of the card, which works
 * from nowhere (CR 113.6).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { event, EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { discard } from "../../src/rules/cr100_game_concepts/actions";
import { emit } from "../../src/rules/emit";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { addRealDocuments, RealBoard } from "./real_cards";
import CARDS from "./this_turn_triggers_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

function board(): RealBoard {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (let i = 0; i < 6; i += 1) moveObject(b.game, b.hand("Forest"), Zone.LIBRARY);
  return b;
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (!b.game.gameOver && b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
function cast(b: RealBoard, name: string, faceIndex = 0, targets: number[][] = []): void {
  const obj = b.hand(name);
  for (const colour of [0, 1, 2, 4, 8, 16]) addMana(player(b.game, 0).manaPool, manaKind(colour), 9);
  b.game.priorityPlayer = 0;
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === obj.id && a.faceIndex === faceIndex)!;
  expect(perform(b.game, 0, { ...act, targets })).toBe(true);
  resolveAll(b);
}
function enter(b: RealBoard, name: string, owner = 0): GameObject {
  moveObject(b.game, b.hand(name, owner), Zone.BATTLEFIELD);
  const made = b.game.objects.get(b.game.battlefield.at(-1)!)!;
  resolveAll(b);
  return made;
}
const drawn = (b: RealBoard): number => 6 - player(b.game, 0).library.length;

describe("whenever ... this turn (CR 603.7)", () => {
  it("Glimpse of Nature: a card for each creature spell, until the turn ends", () => {
    const b = board();
    cast(b, "Grizzly Bears");
    expect(drawn(b)).toBe(0); // cast before it (CR 603.7a)
    cast(b, "Glimpse of Nature");
    expect(drawn(b)).toBe(0);
    cast(b, "Grizzly Bears");
    cast(b, "Grizzly Bears");
    expect(drawn(b)).toBe(2);
    cast(b, "Mage Hunters' Onslaught"); // not a creature spell
    expect(drawn(b)).toBe(2);
    b.game.turn = 4;
    cast(b, "Grizzly Bears");
    expect(drawn(b)).toBe(2);
  });

  it("Rite of Harmony: your creatures and enchantments entering, not theirs", () => {
    const b = board();
    cast(b, "Rite of Harmony");
    enter(b, "Grizzly Bears");
    enter(b, "Grizzly Bears", 1);
    enter(b, "Forest");
    expect(drawn(b)).toBe(1);
  });

  it("First Day of Class: \"it\" is the creature that entered", () => {
    const b = board();
    const before = enter(b, "Grizzly Bears");
    cast(b, "First Day of Class");
    const bear = enter(b, "Grizzly Bears");
    expect([b.chars(before).power, b.chars(bear).power]).toEqual([2, 3]);
    expect([hasKeyword(b.chars(before), "Haste"), hasKeyword(b.chars(bear), "Haste")]).toEqual([false, true]);
  });

  it("Beck: any creature entering, and you may", () => {
    const b = board();
    setAgent(b.game, 0, { chooseYesNo: () => true } as never);
    cast(b, "Beck // Call");
    enter(b, "Grizzly Bears", 1);
    expect(drawn(b)).toBe(1);
  });

  it("Theoretical Duplication: a token copy of an opponent's creature", () => {
    const b = board();
    cast(b, "Theoretical Duplication");
    enter(b, "Grizzly Bears", 1);
    const mine = b.game.battlefield.filter((id) => b.game.objects.get(id)!.controller === 0);
    expect(mine.map((id) => b.chars(b.game.objects.get(id)!).name)).toEqual(["Grizzly Bears"]);
  });
});

describe("when that creature ... this turn (CR 603.7c)", () => {
  it("Felonious Rage: a Detective when that creature dies, this turn only", () => {
    const detectives = (turn: number): number => {
      const b = board();
      const bear = enter(b, "Grizzly Bears");
      const other = enter(b, "Grizzly Bears");
      setAgent(b.game, 0, { chooseTargets: () => [[bear.id]] } as never);
      cast(b, "Felonious Rage", 0, [[bear.id]]);
      moveObject(b.game, other, Zone.GRAVEYARD); // not that creature
      resolveAll(b);
      expect(b.game.battlefield.length).toBe(1);
      b.game.turn = turn;
      moveObject(b.game, bear, Zone.GRAVEYARD);
      resolveAll(b);
      return b.game.battlefield.length;
    };
    expect(detectives(3)).toBe(1);
    expect(detectives(4)).toBe(0);
  });

  it("Together Forever: the chosen creature's card comes back to hand", () => {
    const b = board();
    const enchantment = enter(b, "Together Forever");
    const bear = enter(b, "Grizzly Bears");
    bear.counters.set("+1/+1", 1);
    for (const colour of [0, 1, 2, 4, 8, 16]) addMana(player(b.game, 0).manaPool, manaKind(colour), 3);
    b.game.priorityPlayer = 0;
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === enchantment.id)!;
    expect(perform(b.game, 0, { ...act, targets: [[bear.id]] })).toBe(true);
    resolveAll(b);
    moveObject(b.game, bear, Zone.GRAVEYARD);
    resolveAll(b);
    expect(player(b.game, 0).hand.map((id) => b.chars(b.game.objects.get(id)!).name)).toEqual(["Grizzly Bears"]);
    expect(player(b.game, 0).graveyard).toEqual([]);
  });

  it("Captain Howler: combat damage to a player, by that creature, this turn", () => {
    const b = board();
    enter(b, "Captain Howler, Sea Scourge");
    const bear = enter(b, "Grizzly Bears");
    const other = enter(b, "Grizzly Bears");
    setAgent(b.game, 0, { chooseTargets: () => [[bear.id]] } as never);
    discard(b.game, b.hand("Forest"));
    resolveAll(b);
    expect(b.chars(bear).power).toBe(4);
    const hit = (o: GameObject, damaged?: GameObject): void => {
      const to = damaged === undefined ? { player: 1 } : { objectId: damaged.id };
      emit(b.game, event(EventKind.COMBAT_DAMAGE_DEALT, { ...to, source: o.id, sourceController: 0, amount: 2 }));
      resolveAll(b);
    };
    hit(other);
    hit(bear, other);
    expect(drawn(b)).toBe(0);
    hit(bear);
    hit(bear);
    expect(drawn(b)).toBe(2);
  });
});

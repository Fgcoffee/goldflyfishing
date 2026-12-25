// Cycling triggers on real cards (CR 702.29c-f). Cycling a card is
// discarding it to pay a cycling cost; the CYCLED event is about the card as
// it is after that discard and names the player who cycled it. "When you
// cycle this card" works from wherever the card went (CR 702.29c);
// "whenever you cycle or discard a card" triggers once for a cycled card
// (CR 702.29d); typecycling is cycling (CR 702.29e-f).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player, zoneList, type Game } from "../../src/kernel/game";
import { counterCount, ObjectKind, type GameObject } from "../../src/kernel/gameobject";
import type { PlayerId } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { ExtraBoard, extraCard } from "./extra_cards";

function board(active: PlayerId = 0): ExtraBoard {
  const b = new ExtraBoard();
  b.game.activePlayer = active;
  b.game.priorityPlayer = active;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  b.game.agents.set(0, new PassingAgent());
  b.game.agents.set(1, new PassingAgent());
  for (let i = 0; i < 8; i++) {
    createObject(b.game, extraCard("Grizzly Bears"), 0, Zone.LIBRARY);
    createObject(b.game, extraCard("Grizzly Bears"), 1, Zone.LIBRARY);
  }
  return b;
}
function pool(b: ExtraBoard, who: PlayerId, color: Color, n: number): void {
  addMana(player(b.game, who).manaPool, manaKind(color), n);
}
/** Cycle this card from its owner's hand; how many triggered abilities went on the stack. */
function cycle(b: ExtraBoard, who: PlayerId, card: GameObject, xValue = 0): number {
  b.game.priorityPlayer = who;
  const act = legalActions(b.game, who).find(
    (a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === card.id && /cycling/i.test(characteristicsOf(b.game, card).abilities[a.abilityIndex]?.text ?? ""),
  );
  expect(act).toBeDefined();
  expect(perform(b.game, who, { ...act!, xValue })).toBe(true);
  const before = b.game.stack.length;
  settle(b.game);
  return b.game.stack.length - before;
}
function triggersOnStack(b: { game: Game }): number {
  return b.game.stack.filter((id) => b.game.objects.get(id)?.kind === ObjectKind.ABILITY && b.game.objects.get(id)?.triggerEvent).length;
}
function resolveAll(b: { game: Game }): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
function named(b: ExtraBoard, name: string, zone: Zone, who: PlayerId): GameObject[] {
  return zoneList(b.game, zone, who)
    .map((id) => b.game.objects.get(id)!)
    .filter((o) => characteristicsOf(b.game, o).name === name);
}

describe("when you cycle this card (CR 702.29c)", () => {
  it("Decree of Pain: triggers from the graveyard it was cycled to; all creatures get -2/-2", () => {
    const b = board();
    b.play("Grizzly Bears", 1);
    b.play("Grizzly Bears", 0);
    const decree = b.hand("Decree of Pain", 0);
    pool(b, 0, Color.BLACK, 2);
    pool(b, 0, Color.NONE, 3);
    const hand = zoneList(b.game, Zone.HAND, 0).length;
    // The cycling ability itself and the cycle trigger are both on the stack.
    expect(cycle(b, 0, decree)).toBe(1);
    expect(triggersOnStack(b)).toBe(1);
    expect(named(b, "Decree of Pain", Zone.GRAVEYARD, 0)).toHaveLength(1);
    resolveAll(b);
    expect(named(b, "Grizzly Bears", Zone.BATTLEFIELD, 0)).toHaveLength(0);
    expect(named(b, "Grizzly Bears", Zone.BATTLEFIELD, 1)).toHaveLength(0);
    // Discarded one, drew one.
    expect(zoneList(b.game, Zone.HAND, 0).length).toBe(hand);
  });
  it("Decree of Pain: discarding it some other way is not cycling it", () => {
    const b = board();
    const decree = b.hand("Decree of Pain", 0);
    b.play("Grizzly Bears", 1);
    // Cast, not cycled: the cycle trigger does not fire from the stack or the graveyard.
    pool(b, 0, Color.BLACK, 2);
    pool(b, 0, Color.NONE, 6);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === decree.id);
    expect(act).toBeDefined();
    expect(perform(b.game, 0, act!)).toBe(true);
    settle(b.game);
    expect(triggersOnStack(b)).toBe(0);
  });
  it("Shark Typhoon: the X of the cycling cost is the Shark's size", () => {
    const b = board();
    const shark = b.hand("Shark Typhoon", 0);
    pool(b, 0, Color.BLUE, 1);
    pool(b, 0, Color.NONE, 4);
    expect(cycle(b, 0, shark, 3)).toBe(1);
    resolveAll(b);
    const tokens = zoneList(b.game, Zone.BATTLEFIELD, 0).map((id) => b.game.objects.get(id)!);
    expect(tokens).toHaveLength(1);
    const ch = characteristicsOf(b.game, tokens[0]!);
    expect([ch.power, ch.toughness]).toEqual([3, 3]);
  });
  it("Drownyard Lurker: when you cast or cycle this - each triggers it once", () => {
    const b = board();
    const cast = b.hand("Drownyard Lurker", 0);
    pool(b, 0, Color.BLUE, 1);
    pool(b, 0, Color.NONE, 10);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === cast.id);
    expect(act).toBeDefined();
    expect(perform(b.game, 0, act!)).toBe(true);
    settle(b.game);
    expect(triggersOnStack(b)).toBe(1);
    resolveAll(b);
    const spawn = () => zoneList(b.game, Zone.BATTLEFIELD, 0).filter((id) => b.game.objects.get(id)!.kind === ObjectKind.TOKEN).length;
    expect(spawn()).toBe(1);
    const cycled = b.hand("Drownyard Lurker", 0);
    pool(b, 0, Color.BLUE, 1);
    pool(b, 0, Color.NONE, 2);
    expect(cycle(b, 0, cycled)).toBe(1);
    resolveAll(b);
    expect(spawn()).toBe(2);
  });
});

describe("whenever you / a player cycle(s) a card (CR 702.29c-f)", () => {
  it("Archfiend of Ifnir: cycling another card triggers it once, not once for the cycle and once for the discard (CR 702.29d)", () => {
    const b = board();
    b.play("Archfiend of Ifnir", 0);
    const bears = b.play("Grizzly Bears", 1);
    const sanity = b.hand("Fractured Sanity", 0);
    pool(b, 0, Color.BLUE, 1);
    pool(b, 0, Color.NONE, 1);
    expect(cycle(b, 0, sanity)).toBe(2);
    resolveAll(b);
    expect(counterCount(bears, "-1/-1")).toBe(1);
  });
  it("Archfiend of Ifnir: typecycling is cycling (CR 702.29f) - Ash Barrens' basic landcycling", () => {
    const b = board();
    b.play("Archfiend of Ifnir", 0);
    const bears = b.play("Grizzly Bears", 1);
    createObject(b.game, extraCard("Plains"), 0, Zone.LIBRARY);
    const barrens = b.hand("Ash Barrens", 0);
    pool(b, 0, Color.NONE, 1);
    expect(cycle(b, 0, barrens)).toBe(1);
    resolveAll(b);
    expect(counterCount(bears, "-1/-1")).toBe(1);
  });
  it("Fleeting Aven: whenever a player cycles a card - an opponent's cycle counts", () => {
    const b = board();
    const aven = b.play("Fleeting Aven", 0);
    const sanity = b.hand("Fractured Sanity", 1);
    pool(b, 1, Color.BLUE, 1);
    pool(b, 1, Color.NONE, 1);
    // Fleeting Aven's trigger and Fractured Sanity's own.
    expect(cycle(b, 1, sanity)).toBe(2);
    resolveAll(b);
    expect(b.game.objects.get(aven.supersededBy ?? aven.id)?.zone ?? Zone.HAND).toBe(Zone.HAND);
    expect(named(b, "Fleeting Aven", Zone.HAND, 0)).toHaveLength(1);
  });
  it("Valiant Rescuer: for the first time each turn - the second cycle does not trigger it (CR 603.2)", () => {
    const b = board();
    b.play("Valiant Rescuer", 0);
    for (let i = 0; i < 2; i++) {
      const sanity = b.hand("Fractured Sanity", 0);
      pool(b, 0, Color.BLUE, 1);
      pool(b, 0, Color.NONE, 1);
      // The first: Valiant Rescuer's and Fractured Sanity's own; the second: Fractured Sanity's alone.
      expect(cycle(b, 0, sanity)).toBe(i === 0 ? 2 : 1);
      resolveAll(b);
    }
    expect(zoneList(b.game, Zone.BATTLEFIELD, 0).filter((id) => b.game.objects.get(id)!.kind === ObjectKind.TOKEN)).toHaveLength(1);
  });
  it("Valiant Rescuer: a card cycled earlier in the turn counts, even before it was on the battlefield", () => {
    const b = board();
    const sanity = b.hand("Fractured Sanity", 0);
    pool(b, 0, Color.BLUE, 1);
    pool(b, 0, Color.NONE, 1);
    cycle(b, 0, sanity);
    resolveAll(b);
    b.play("Valiant Rescuer", 0);
    const again = b.hand("Fractured Sanity", 0);
    pool(b, 0, Color.BLUE, 1);
    pool(b, 0, Color.NONE, 1);
    expect(cycle(b, 0, again)).toBe(1);
  });
  it("Benalish Partisan: whenever you cycle another card - cycling itself does not trigger it", () => {
    const b = board();
    const partisan = b.hand("Benalish Partisan", 0);
    pool(b, 0, Color.WHITE, 1);
    pool(b, 0, Color.NONE, 1);
    expect(cycle(b, 0, partisan)).toBe(0);
    resolveAll(b);
    // From the graveyard, another card's cycle triggers it.
    const sanity = b.hand("Fractured Sanity", 0);
    pool(b, 0, Color.BLUE, 1);
    pool(b, 0, Color.NONE, 1);
    expect(cycle(b, 0, sanity)).toBe(2);
  });
});

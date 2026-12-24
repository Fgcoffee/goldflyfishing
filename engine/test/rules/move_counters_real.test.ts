/**
 * Moving counters (CR 122.5, F142): a counter is taken off one object and put
 * on another, or neither happens. It was read as a removal and then a placing,
 * so Afiya Grove went on giving counters it no longer had, and Forgotten
 * Ancient gave every other creature all of its own.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind, event } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import type { CounterMove } from "../../src/rules/cr600_spells_and_abilities/resolve";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { emit } from "../../src/rules/emit";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { addRealDocuments, RealBoard } from "./real_cards";
import DOCS from "./move_counters_cards.json";

addRealDocuments(DOCS as unknown as CardDocument[]);

const PLUS = "+1/+1";

function board(): RealBoard {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  return b;
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
/** Puts it in play with these counters and nothing else. */
function withCounters(b: RealBoard, name: string, who: number, counters: Record<string, number> = {}): GameObject {
  const o = b.play(name, who);
  o.counters.clear();
  for (const [kind, n] of Object.entries(counters)) o.counters.set(kind, n);
  return o;
}
const on = (o: GameObject): Record<string, number> => Object.fromEntries([...o.counters].filter(([, n]) => n > 0));
const targets = (...objects: GameObject[]) => ({ chooseTargets: () => objects.map((o) => [o.id]) });
function upkeep(b: RealBoard): void {
  emit(b.game, event(EventKind.UPKEEP, { player: 0 }));
  resolveAll(b);
}
function activate(b: RealBoard, source: GameObject, abilityIndex?: number): void {
  for (const c of [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN]) addMana(player(b.game, 0).manaPool, manaKind(c), 4);
  const act = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === source.id);
  const chosen = abilityIndex === undefined ? act[act.length - 1] : act.find((a) => a.abilityIndex === abilityIndex);
  expect(chosen).toBeDefined();
  expect(perform(b.game, 0, chosen!)).toBe(true);
  resolveAll(b);
}

describe("move a counter from this onto another", () => {
  it("Afiya Grove gives its counters away one a turn, and then has none to give", () => {
    const b = board();
    const grove = withCounters(b, "Afiya Grove", 0, { [PLUS]: 1 });
    const bears = withCounters(b, "Grizzly Bears", 0);
    setAgent(b.game, 0, targets(bears));
    upkeep(b);
    expect([on(grove), on(bears)]).toEqual([{}, { [PLUS]: 1 }]);
    // The real card is sacrificed at none; with that aside, nothing more moves.
    const second = withCounters(b, "Steel Dromedary", 0);
    setAgent(b.game, 0, { ...targets(bears), chooseOptional: () => true });
    emit(b.game, event(EventKind.PHASE_BEGAN, { player: 0, amount: Phase.COMBAT }));
    resolveAll(b);
    expect([on(second), on(bears)]).toEqual([{}, { [PLUS]: 1 }]);
  });

  it("the placing is a placing: Doubling Season doubles it, and one is taken", () => {
    const b = board();
    b.play("Doubling Season", 0);
    const grove = withCounters(b, "Afiya Grove", 0, { [PLUS]: 3 });
    const bears = withCounters(b, "Grizzly Bears", 0);
    setAgent(b.game, 0, targets(bears));
    upkeep(b);
    expect([on(grove), on(bears)]).toEqual([{ [PLUS]: 2 }, { [PLUS]: 2 }]);
  });
});

describe("any number of them, onto other creatures", () => {
  it("Forgotten Ancient shares its own counters out, creating none", () => {
    const b = board();
    const ancient = withCounters(b, "Forgotten Ancient", 0, { [PLUS]: 5 });
    const others = [withCounters(b, "Grizzly Bears", 0), withCounters(b, "Hill Giant", 0), withCounters(b, "Hill Giant", 1)];
    setAgent(b.game, 0, { chooseOptional: () => true });
    upkeep(b);
    expect(on(ancient)).toEqual({});
    expect(others.map((o) => on(o)[PLUS] ?? 0).reduce((x, y) => x + y)).toBe(5);
  });

  it("the player says how many and where", () => {
    const b = board();
    const ancient = withCounters(b, "Forgotten Ancient", 0, { [PLUS]: 5 });
    const [bears, giant, theirs] = [withCounters(b, "Grizzly Bears", 0), withCounters(b, "Hill Giant", 0), withCounters(b, "Hill Giant", 1)];
    let offered: readonly CounterMove[] = [];
    setAgent(b.game, 0, {
      chooseOptional: () => true,
      chooseCounterMoves: (_g: unknown, _p: number, _s: number, offer: readonly CounterMove[]) => {
        offered = offer;
        return [{ from: ancient.id, onto: bears.id, kind: PLUS, amount: 1 }, { from: ancient.id, onto: giant.id, kind: PLUS, amount: 2 }];
      },
    });
    upkeep(b);
    expect(offered.map((m) => [m.onto, m.amount])).toEqual([[bears.id, 5], [giant.id, 5], [theirs.id, 5]]);
    expect([ancient, bears, giant, theirs].map(on)).toEqual([{ [PLUS]: 2 }, { [PLUS]: 1 }, { [PLUS]: 2 }, {}]);
  });

  it("an answer that moves more than there is isn't taken", () => {
    const b = board();
    const ancient = withCounters(b, "Forgotten Ancient", 0, { [PLUS]: 2 });
    const bears = withCounters(b, "Grizzly Bears", 0);
    setAgent(b.game, 0, { chooseOptional: () => true, chooseCounterMoves: () => [{ from: ancient.id, onto: bears.id, kind: PLUS, amount: 9 }] });
    upkeep(b);
    expect([on(ancient), on(bears)]).toEqual([{}, { [PLUS]: 2 }]);
  });
});

describe("from everything onto this", () => {
  it("Spike Cannibal takes every +1/+1 counter, whoever's creature it is on", () => {
    const b = board();
    const [mine, theirs] = [withCounters(b, "Grizzly Bears", 0, { [PLUS]: 2, "-1/-1": 0 }), withCounters(b, "Hill Giant", 1, { [PLUS]: 3 })];
    const spike = moveObject(b.game, b.hand("Spike Cannibal"), Zone.BATTLEFIELD);
    const before = on(spike)[PLUS] ?? 0;
    resolveAll(b);
    expect([on(mine), on(theirs)]).toEqual([{}, {}]);
    expect(on(spike)[PLUS]).toBe(before + 5);
  });

  it("Aetherborn Marauder takes from your other permanents only", () => {
    const b = board();
    const [mine, theirs] = [withCounters(b, "Grizzly Bears", 0, { [PLUS]: 2 }), withCounters(b, "Hill Giant", 1, { [PLUS]: 3 })];
    const marauder = moveObject(b.game, b.hand("Aetherborn Marauder"), Zone.BATTLEFIELD);
    resolveAll(b);
    expect([mine, theirs, marauder].map(on)).toEqual([{}, { [PLUS]: 3 }, { [PLUS]: 2 }]);
  });
});

describe("of any kind, between two targets", () => {
  function cast(b: RealBoard, name: string, agent: Record<string, unknown>): void {
    const card = b.hand(name);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLACK), 5);
    addMana(player(b.game, 0).manaPool, manaKind(Color.GREEN), 5);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 5);
    setAgent(b.game, 0, agent);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
    expect(perform(b.game, 0, act!)).toBe(true);
  }

  it("Fate Transfer moves all of them, of each kind", () => {
    const b = board();
    const [one, two] = [withCounters(b, "Hill Giant", 0, { [PLUS]: 1, shield: 2 }), withCounters(b, "Hill Giant", 1)];
    cast(b, "Fate Transfer", targets(one, two));
    resolveAll(b);
    expect([on(one), on(two)]).toEqual([{}, { [PLUS]: 1, shield: 2 }]);
  });

  it("does nothing if one of the two has gone (CR 608.2b)", () => {
    const b = board();
    const [one, two] = [withCounters(b, "Hill Giant", 0, { [PLUS]: 1 }), withCounters(b, "Hill Giant", 1)];
    cast(b, "Fate Transfer", targets(one, two));
    moveObject(b.game, two, Zone.GRAVEYARD);
    resolveAll(b);
    expect(on(one)).toEqual({ [PLUS]: 1 });
  });

  it("needs two different creatures", () => {
    const b = board();
    withCounters(b, "Hill Giant", 0, { [PLUS]: 1 });
    const card = b.hand("Fate Transfer");
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLACK), 5);
    expect(legalActions(b.game, 0).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)).toBe(false);
  });

  it("Slippery Bogbonder gathers onto the creature it just marked", () => {
    const b = board();
    const [one, two] = [withCounters(b, "Hill Giant", 0, { [PLUS]: 2 }), withCounters(b, "Grizzly Bears", 0)];
    setAgent(b.game, 0, targets(two));
    moveObject(b.game, b.hand("Slippery Bogbonder"), Zone.BATTLEFIELD);
    resolveAll(b);
    expect([on(one), on(two)]).toEqual([{}, { hexproof: 1, [PLUS]: 2 }]);
  });
});

describe("what follows it", () => {
  it("Goldberry draws only if one was moved", () => {
    for (const had of [0, 2]) {
      const b = board();
      const goldberry = withCounters(b, "Goldberry, River-Daughter", 0, had ? { [PLUS]: had } : {});
      const bears = withCounters(b, "Grizzly Bears", 0);
      moveObject(b.game, b.hand("Hill Giant"), Zone.LIBRARY);
      setAgent(b.game, 0, targets(bears));
      activate(b, goldberry);
      expect(on(bears)[PLUS] ?? 0).toBe(had);
      expect(player(b.game, 0).hand.length).toBe(had ? 1 : 0);
    }
  });

  it("Tester of the Tangential moves as many as were paid for", () => {
    const b = board();
    const tester = withCounters(b, "Tester of the Tangential", 0, { [PLUS]: 5 });
    const bears = withCounters(b, "Grizzly Bears", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 2);
    setAgent(b.game, 0, { ...targets(bears), chooseOptional: () => true, chooseX: () => 2 });
    emit(b.game, event(EventKind.PHASE_BEGAN, { player: 0, amount: Phase.COMBAT }));
    resolveAll(b);
    expect([on(tester), on(bears)]).toEqual([{ [PLUS]: 3 }, { [PLUS]: 2 }]);
  });
});

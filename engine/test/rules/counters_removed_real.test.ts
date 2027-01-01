/**
 * Counters taken off all at once, counted, or put on something else as often
 * as they were there (CR 122.5); proliferating more than once (CR 701.34a);
 * "each opponent attacking that player does the same".
 */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Phase } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { counterCount } from "../../src/kernel/gameobject";
import { player } from "../../src/kernel/game";
import { action, ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { addCounters, attach } from "../../src/rules/cr100_game_concepts/actions";
import { poolTotal } from "../../src/rules/mana/pool";
import { activate, aim, cast, dies, enter, fire, life, mainPhase, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./counters_removed_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const on = (b: RealBoard, id: number, kind: string): number => counterCount(b.game.objects.get(id)!, kind);
const floating = (b: RealBoard): number => poolTotal(player(b.game, 0).manaPool);
const golds = (b: RealBoard, who: number): number =>
  b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => o.controller === who && b.chars(o).name === "Gold Token").length;

describe("counters removed, counted and put on something else", () => {
  it("puts a creature's counters, each kind as often as it had it, on The Ozolith and back on a creature", () => {
    const b = mainPhase(2);
    const ozolith = b.play("The Ozolith", 0);
    const bears = b.play("Grizzly Bears", 0);
    const giant = b.play("Hill Giant", 0);
    addCounters(b.game, bears, "+1/+1", 3);
    addCounters(b.game, bears, "flying", 1);
    dies(b, bears);
    expect([on(b, ozolith.id, "+1/+1"), on(b, ozolith.id, "flying")]).toEqual([3, 1]);
    const plain = b.play("Grizzly Bears", 0);
    dies(b, plain); // it had none
    expect(on(b, ozolith.id, "+1/+1")).toBe(3);
    expect(size(b, giant)).toEqual([3, 3]);
  });

  it("gives Iron Apprentice's counters to another creature, and none if it had none", () => {
    const b = mainPhase(2);
    const giant = b.play("Hill Giant", 0);
    const apprentice = enter(b, "Iron Apprentice");
    addCounters(b.game, apprentice, "+1/+1", 1);
    dies(b, apprentice);
    expect(size(b, giant)).toEqual([5, 5]);
  });

  it("leaves alone what has a fate counter, and then takes them off everything", () => {
    const b = mainPhase(2);
    const stone = b.play("Oblivion Stone", 0);
    const safe = b.play("Grizzly Bears", 1);
    const gone = b.play("Hill Giant", 1);
    addCounters(b.game, safe, "fate", 1);
    expect(activate(b, stone, {}, 1)).toBe(true);
    expect(b.game.battlefield.includes(gone.id)).toBe(false);
    expect(b.game.battlefield.includes(safe.id)).toBe(true);
    expect(on(b, safe.id, "fate")).toBe(0);
  });

  it("makes a mana for each charge counter Coalition Relic loses", () => {
    const b = mainPhase(2);
    const relic = b.play("Coalition Relic", 0);
    addCounters(b.game, relic, "charge", 2);
    const before = floating(b);
    fire(b, EventKind.PHASE_BEGAN, { player: 0, amount: Phase.PRECOMBAT_MAIN });
    expect(on(b, relic.id, "charge")).toBe(0);
    expect(floating(b) - before).toBe(2);
  });

  it("takes as many storage counters as announced, and adds as much", () => {
    const b = mainPhase(2);
    const ring = b.play("Mage-Ring Network", 0);
    addCounters(b.game, ring, "storage", 4);
    const before = floating(b);
    const index = b.chars(ring).abilities.findIndex((a) => String(a.text).includes("any number"));
    expect(perform(b.game, 0, action(ActionKind.ACTIVATE_MANA_ABILITY, { source: ring.id, abilityIndex: index, xValue: 3 }))).toBe(true);
    expect([on(b, ring.id, "storage"), floating(b) - before]).toEqual([1, 3]);
  });

  it("takes all of them where the cost says so, whatever is announced, and counts them", () => {
    const b = mainPhase(2);
    const hydra = b.play("Molten Hydra", 0);
    hydra.summoningSick = false;
    addCounters(b.game, hydra, "+1/+1", 3);
    expect(activate(b, hydra, { targets: [[-2]], x: 1 }, 1)).toBe(true);
    expect([on(b, hydra.id, "+1/+1"), life(b)[1]]).toEqual([0, 37]);
    const ooze = b.play("Ooze Flux", 0);
    expect(activate(b, ooze)).toBe(false); // "one or more": there are none
  });

  it("proliferates twice, and twice as often with Tekuthal", () => {
    const b = mainPhase(2);
    const bears = b.play("Grizzly Bears", 0);
    addCounters(b.game, bears, "+1/+1", 1);
    const engine = b.play("Contagion Engine", 0);
    expect(activate(b, engine)).toBe(true);
    expect(on(b, bears.id, "+1/+1")).toBe(3);
    b.play("Tekuthal, Inquiry Dominus", 0);
    engine.tapped = false;
    activate(b, engine);
    expect(on(b, bears.id, "+1/+1")).toBe(7);
  });

  it("gives the Curse's Gold to its controller, and to an opponent who is the one attacking", () => {
    const b = mainPhase(3);
    const curse = b.play("Curse of Opulence", 0);
    curse.attachedPlayer = 1;
    const attacked = (): void => {
      const bears = b.play("Grizzly Bears", b.game.activePlayer);
      fire(b, EventKind.ATTACKS, { objectId: bears.id, player: b.game.activePlayer, amount: 1 });
    };
    attacked();
    expect([golds(b, 0), golds(b, 2)]).toEqual([1, 0]);
    b.game.activePlayer = 2;
    attacked();
    expect([golds(b, 0), golds(b, 1), golds(b, 2)]).toEqual([2, 0, 1]);
  });

  it("asks whose counters they were of the creature that died, not of the one that watches (CR 603.10a)", () => {
    const b = mainPhase(2);
    const lieutenant = b.play("Basri's Lieutenant", 0);
    addCounters(b.game, lieutenant, "+1/+1", 1);
    dies(b, b.play("Grizzly Bears", 0));
    expect(onBoard(b, "Knight Token")).toBeUndefined();
    const bears = b.play("Grizzly Bears", 0);
    addCounters(b.game, bears, "+1/+1", 1);
    dies(b, bears);
    expect(onBoard(b, "Knight Token")).toBeDefined();
  });

  it("completes an Ordeal by the enchanted creature's counters, and thaws the Thing by its own", () => {
    const b = mainPhase(2);
    const bears = b.play("Grizzly Bears", 0);
    attach(b.game, b.play("Ordeal of Nylea", 0), bears);
    const there = [1, 2, 3].map(() => {
      fire(b, EventKind.ATTACKS, { objectId: bears.id, player: 0, amount: 1 });
      return onBoard(b, "Ordeal of Nylea") !== undefined;
    });
    expect(there).toEqual([true, true, false]);
    const thing = b.play("Thing in the Ice // Awoken Horror", 0);
    addCounters(b.game, thing, "ice", 2);
    const faces = [1, 2].map(() => {
      cast(b, "Lightning Bolt", { targets: [[-2]] });
      return b.chars(thing).name;
    });
    expect(faces).toEqual(["Thing in the Ice", "Awoken Horror"]);
  });

  it("puts the counter chosen as it resolves, by default one that does something", () => {
    const b = mainPhase(2);
    const back = b.graveyard("Grizzly Bears", 0);
    const saga = b.play("Elspeth Conquers Death", 0);
    addCounters(b.game, saga, "lore", 3);
    resolveAll(b);
    const bears = onBoard(b, "Grizzly Bears");
    expect([b.game.battlefield.includes(back.id), bears?.counters.get("+1/+1"), bears?.counters.get("loyalty")]).toEqual([false, 1, undefined]);
    const model = b.play("Reluctant Role Model", 0);
    model.tapped = true;
    aim(b, [], 0, { chooseModes: () => [1] });
    fire(b, EventKind.PHASE_BEGAN, { player: 0, amount: Phase.POSTCOMBAT_MAIN });
    expect([...model.counters.keys()]).toEqual(["lifelink"]);
  });
});

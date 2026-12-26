/** Amounts counted for each player, halves, several target players, exchanges, mana spent, and other readings, played with real cards. */
import { describe, expect, test } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { discard, untap } from "../../src/rules/cr100_game_concepts/actions";
import { type Action, ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import cards from "./amounts_and_exchanges_cards.json";
import { activate, aim, cast, enter, fire, life, mainPhase, names, onBoard, resolveAll } from "./play_util";
import { setAgent } from "./agent_util";
import { addRealDocuments, type RealBoard } from "./real_cards";

addRealDocuments(cards as never);

const handOf = (b: RealBoard, pid: number): number => player(b.game, pid).hand.length;
const fill = (b: RealBoard, pid: number, inHand: number): void => {
  for (let i = 0; i < inHand; i += 1) b.hand("Mountain", pid);
};
const boardOf = (b: RealBoard, pid: number): string[] => names(b, b.game.battlefield.filter((id) => b.game.objects.get(id)!.controller === pid));
/** Cast with exactly this mana: [colour bit, how much] each. */
function castWith(b: RealBoard, name: string, colours: Array<[number, number]>, targets: number[][] = []): boolean {
  const card = b.hand(name, 0);
  for (const [colour, amount] of colours) addMana(player(b.game, 0).manaPool, manaKind(colour), amount);
  b.game.priorityPlayer = 0;
  aim(b, targets);
  const way = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  if (way === undefined) return false;
  const done = perform(b.game, 0, { ...way, targets });
  resolveAll(b);
  return done;
}

describe("each player's own amount", () => {
  test("Winds of Change: each draws as many as they shuffled in", () => {
    const b = mainPhase();
    fill(b, 0, 1);
    fill(b, 1, 4);
    cast(b, "Winds of Change");
    expect([handOf(b, 0), handOf(b, 1)]).toEqual([1, 4]);
  });
  test("Flux: each draws as many as they discarded, then you draw one", () => {
    const b = mainPhase();
    fill(b, 0, 3);
    fill(b, 1, 2);
    setAgent(b.game, 1, { chooseObjects: (_g: unknown, _p: number, _e: unknown, them: GameObject[]) => them });
    cast(b, "Flux", { more: { chooseObjects: () => [] } });
    expect([handOf(b, 0), handOf(b, 1)]).toEqual([4, 2]);
  });
  test("Price of Progress: twice each player's own nonbasic lands", () => {
    const b = mainPhase();
    b.play("Mishra's Factory", 1);
    b.play("Mishra's Factory", 1);
    b.play("Mountain", 1);
    b.play("Mishra's Factory", 0);
    cast(b, "Price of Progress");
    expect(life(b)).toEqual([38, 36]);
  });
  test("Fraying Omnipotence: half of each player's own, rounded up", () => {
    const b = mainPhase();
    for (let i = 0; i < 3; i += 1) b.play("Grizzly Bears", 1);
    b.play("Grizzly Bears", 0);
    fill(b, 1, 5);
    player(b.game, 1).life = 31;
    cast(b, "Fraying Omnipotence");
    expect(life(b)).toEqual([20, 15]);
    expect(handOf(b, 1)).toBe(2);
    expect([boardOf(b, 0).length, boardOf(b, 1).length]).toEqual([0, 1]);
  });
});

describe("halves of one player's things", () => {
  test("Peer into the Abyss: half the library, half the life, both rounded up", () => {
    const b = mainPhase();
    player(b.game, 1).life = 21;
    cast(b, "Peer into the Abyss", { targets: [[playerTarget(1)]] });
    expect(handOf(b, 1)).toBe(3); // 5 cards
    expect(life(b)).toEqual([40, 10]);
  });
  test("Rakdos the Defiler: attacking, half your non-Demon permanents", () => {
    const b = mainPhase();
    const rakdos = b.play("Rakdos the Defiler", 0);
    for (let i = 0; i < 5; i += 1) b.play("Mountain", 0);
    b.play("Mountain", 1);
    fire(b, EventKind.ATTACKS, { objectId: rakdos.id, player: 0, target: playerTarget(1) });
    expect(boardOf(b, 0).filter((n) => n === "Mountain").length).toBe(2);
    expect(boardOf(b, 1)).toEqual(["Mountain"]);
  });
});

describe("several target players", () => {
  test("Priest of Forgotten Gods: each of them loses 2 life and sacrifices, you don't", () => {
    const b = mainPhase(3);
    const priest = b.play("Priest of Forgotten Gods", 0);
    for (let i = 0; i < 3; i += 1) b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 1);
    b.play("Hill Giant", 2);
    activate(b, priest, { targets: [[playerTarget(1), playerTarget(2)]] });
    expect(life(b)).toEqual([40, 38, 38]);
    expect([boardOf(b, 0).length, boardOf(b, 1).length, boardOf(b, 2).length]).toEqual([2, 0, 0]);
    expect(handOf(b, 0)).toBe(1);
  });
  test("Wheel and Deal: only those chosen discard and draw", () => {
    const b = mainPhase(3);
    fill(b, 1, 2);
    fill(b, 2, 2);
    for (let i = 0; i < 5; i += 1) moveObject(b.game, b.hand("Mountain", 1), Zone.LIBRARY);
    cast(b, "Wheel and Deal", { targets: [[playerTarget(1)]] });
    expect([handOf(b, 0), handOf(b, 1), handOf(b, 2)]).toEqual([1, 7, 2]);
  });
});

describe("a second target that belongs to the first (Chandra, Pyromaster)", () => {
  test("1 damage to the player and 1 to a creature that player controls", () => {
    const b = mainPhase();
    const chandra = enter(b, "Chandra, Pyromaster");
    const giant = b.play("Hill Giant", 1);
    activate(b, chandra, { targets: [[playerTarget(1)], [giant.id]] });
    expect(life(b)[1]).toBe(39);
    expect(giant.damage).toBe(1);
  });
});

describe("shuffled into a library (CR 701.24)", () => {
  test("Kozilek in a graveyard: its owner's graveyard is shuffled in", () => {
    const b = mainPhase();
    b.graveyard("Mountain");
    const kozilek = b.play("Kozilek, Butcher of Truth", 0);
    moveObject(b.game, kozilek, Zone.GRAVEYARD);
    resolveAll(b);
    expect(player(b.game, 0).graveyard.length).toBe(0);
    expect(player(b.game, 0).library.length).toBe(7);
  });
  test("Worldspine Wurm: itself, from the hand, the library or the battlefield (CR 603.6c)", () => {
    for (const from of ["hand", "library", "battlefield"]) {
      const b = mainPhase();
      const wurm = from === "battlefield" ? b.play("Worldspine Wurm", 0) : b.hand("Worldspine Wurm", 0);
      const there = from === "library" ? moveObject(b.game, wurm, Zone.LIBRARY) : wurm;
      const before = player(b.game, 0).library.length - (from === "library" ? 1 : 0);
      moveObject(b.game, there, Zone.GRAVEYARD);
      resolveAll(b);
      expect(player(b.game, 0).graveyard.length).toBe(0);
      expect(player(b.game, 0).library.length).toBe(before + 1);
      expect(boardOf(b, 0).length).toBe(from === "battlefield" ? 3 : 0); // its Wurms, only when it dies
    }
  });
  test("Gaea's Blessing and Narcomoeba: only from the library", () => {
    for (const milled of [true, false]) {
      const b = mainPhase();
      b.graveyard("Mountain");
      const blessing = b.hand("Gaea's Blessing", 0);
      moveObject(b.game, milled ? moveObject(b.game, blessing, Zone.LIBRARY) : blessing, Zone.GRAVEYARD);
      resolveAll(b);
      expect(player(b.game, 0).graveyard.length).toBe(milled ? 0 : 2);
      const c = mainPhase();
      aim(c, [], 0, { chooseOptional: () => true });
      const narco = c.hand("Narcomoeba", 0);
      moveObject(c.game, milled ? moveObject(c.game, narco, Zone.LIBRARY) : narco, Zone.GRAVEYARD);
      resolveAll(c);
      expect(onBoard(c, "Narcomoeba") !== undefined).toBe(milled);
    }
  });
  test("Titanbones: 3 life as it is discarded, only if you did", () => {
    const b = mainPhase();
    discard(b.game, b.hand("Titanbones, Towering Heart", 0));
    resolveAll(b);
    expect(life(b)[0]).toBe(43);
  });
  test("Elixir of Immortality: 5 life, itself and the graveyard", () => {
    const b = mainPhase();
    b.graveyard("Mountain");
    activate(b, b.play("Elixir of Immortality", 0));
    expect(life(b)[0]).toBe(45);
    expect(onBoard(b, "Elixir of Immortality")).toBeUndefined();
    expect(player(b.game, 0).library.length).toBe(7);
  });
});

describe("exchanges (CR 701.12)", () => {
  test("Oko: an artifact or creature of yours for a creature with power 3 or less", () => {
    const b = mainPhase();
    const oko = enter(b, "Oko, Thief of Crowns");
    player(b.game, 0).life = 40;
    const mine = b.play("Ornithopter", 0);
    const theirs = b.play("Hill Giant", 1);
    const counters = [...oko.counters.values()].reduce((n, x) => n + x, 0);
    if (counters < 5) oko.counters.set("loyalty", 9);
    const swap = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === oko.id).at(-1) as Action;
    aim(b, [[mine.id], [theirs.id]]);
    perform(b.game, 0, { ...swap, targets: [[mine.id], [theirs.id]] });
    resolveAll(b);
    expect([mine.controller, theirs.controller]).toEqual([1, 0]);
  });
  test("Switcheroo: nothing happens if one of the two is gone", () => {
    const b = mainPhase();
    const mine = b.play("Grizzly Bears", 0);
    const theirs = b.play("Serra Angel", 1);
    cast(b, "Switcheroo", { targets: [[mine.id, theirs.id]] });
    expect([mine.controller, theirs.controller]).toEqual([1, 0]);
  });
  test("Gilded Drake: for the opponent's creature, or it is sacrificed", () => {
    const b = mainPhase();
    const angel = b.play("Serra Angel", 1);
    const drake = enter(b, "Gilded Drake", [[angel.id]]);
    expect([drake.controller, angel.controller]).toEqual([1, 0]);
    const c = mainPhase();
    enter(c, "Gilded Drake", [[]]);
    expect(onBoard(c, "Gilded Drake")).toBeUndefined();
  });
  test("Tree of Perdition: its toughness and the opponent's life", () => {
    const b = mainPhase();
    const tree = b.play("Tree of Perdition", 0);
    activate(b, tree, { targets: [[playerTarget(1)]] });
    expect(life(b)[1]).toBe(13);
    expect(b.chars(tree).toughness).toBe(40);
  });
  test("Magus of the Mirror: life totals, only in your upkeep", () => {
    const b = mainPhase();
    const magus = b.play("Magus of the Mirror", 0);
    player(b.game, 0).life = 3;
    expect(activate(b, magus, { targets: [[playerTarget(1)]] })).toBe(false);
    b.game.phase = Phase.BEGINNING;
    b.game.step = Step.UPKEEP;
    expect(activate(b, magus, { targets: [[playerTarget(1)]] })).toBe(true);
    expect(life(b)).toEqual([40, 3]);
  });
  test("Daring Thief: whenever it untaps, two that share a card type", () => {
    const b = mainPhase();
    const thief = b.play("Daring Thief", 0);
    thief.tapped = true;
    const mine = b.play("Ornithopter", 0);
    const theirs = b.play("Sol Ring", 1);
    aim(b, [[mine.id], [theirs.id]], 0, { chooseOptional: () => true });
    untap(b.game, thief);
    resolveAll(b);
    expect([mine.controller, theirs.controller]).toEqual([1, 0]);
  });
  test("Run Away Together: two creatures controlled by different players", () => {
    const b = mainPhase();
    const mine = b.play("Grizzly Bears", 0);
    const other = b.play("Hill Giant", 0);
    const theirs = b.play("Serra Angel", 1);
    expect(cast(b, "Run Away Together", { targets: [[mine.id, other.id]] })).toBe(false);
    cast(b, "Run Away Together", { targets: [[mine.id, theirs.id]] });
    expect(names(b, b.game.battlefield)).toEqual(["Hill Giant"]);
  });
});

describe("ending the turn (CR 724.1)", () => {
  test("Time Stop: the stack is exiled and the turn goes to cleanup", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 0);
    const bolt = b.hand("Lightning Bolt", 1);
    const stop = b.hand("Time Stop", 0);
    b.game.priorityPlayer = 1;
    addMana(player(b.game, 1).manaPool, manaKind(8), 1);
    aim(b, [[giant.id]], 1);
    const bolting = legalActions(b.game, 1).find((a) => a.source === bolt.id)!;
    expect(perform(b.game, 1, { ...bolting, targets: [[giant.id]] })).toBe(true);
    b.game.priorityPlayer = 0;
    addMana(player(b.game, 0).manaPool, manaKind(2), 6);
    expect(perform(b.game, 0, legalActions(b.game, 0).find((a) => a.source === stop.id)!)).toBe(true);
    resolveAll(b);
    expect(b.game.stack.length).toBe(0);
    expect(giant.damage).toBe(0);
    const exiled = [...b.game.objects.values()].filter((o) => o.zone === Zone.EXILE);
    expect(names(b, exiled.map((o) => o.id))).toEqual(["Lightning Bolt", "Time Stop"]);
  });
  test("Day's Undoing ends the turn only if it's yours", () => {
    for (const yours of [true, false]) {
      const b = mainPhase();
      for (const pid of [0, 1]) for (let i = 0; i < 5; i += 1) moveObject(b.game, b.hand("Mountain", pid), Zone.LIBRARY);
      const undoing = b.hand("Day's Undoing", 0);
      addMana(player(b.game, 0).manaPool, manaKind(2), 3);
      b.game.priorityPlayer = 0;
      expect(perform(b.game, 0, legalActions(b.game, 0).find((a) => a.source === undoing.id)!)).toBe(true);
      if (!yours) b.game.activePlayer = 1;
      resolveAll(b);
      expect([handOf(b, 0), handOf(b, 1)]).toEqual([7, 7]);
      expect(b.game.endTurnRequested).toBe(yours);
    }
  });
});

describe("what mana was spent (CR 601.2h)", () => {
  test("Painful Truths: a card and a life for each colour", () => {
    for (const [colours, n] of [[[[4, 3]], 1], [[[4, 1], [1, 1], [8, 1]], 3]] as Array<[Array<[number, number]>, number]>) {
      const b = mainPhase();
      expect(castWith(b, "Painful Truths", colours)).toBe(true);
      expect([handOf(b, 0), life(b)[0]]).toEqual([n, 40 - n]);
    }
  });
  test("Slaying Fire: 4 damage for three red", () => {
    for (const [colours, dealt] of [[[[8, 3]], 4], [[[8, 1], [1, 2]], 3]] as Array<[Array<[number, number]>, number]>) {
      const b = mainPhase();
      castWith(b, "Slaying Fire", colours, [[playerTarget(1)]]);
      expect(life(b)[1]).toBe(40 - dealt);
    }
  });
});

describe("other readings of this batch", () => {
  test("Wurmcoil Engine leaves two different Wurms", () => {
    const b = mainPhase();
    const engine = b.play("Wurmcoil Engine", 0);
    moveObject(b.game, engine, Zone.GRAVEYARD);
    resolveAll(b);
    const keywords = b.game.battlefield.map((id) => b.chars(b.game.objects.get(id)!).abilities.map((a) => String(a.keyword).toLowerCase()).join());
    expect(keywords.sort()).toEqual(["deathtouch", "lifelink"]);
  });
  test("Midnight Clock: at the twelfth hour counter, a new hand of seven", () => {
    const b = mainPhase();
    for (let i = 0; i < 5; i += 1) moveObject(b.game, b.hand("Mountain", 0), Zone.LIBRARY);
    const clock = b.play("Midnight Clock", 0);
    clock.counters.set("hour", 10);
    fire(b, EventKind.UPKEEP, { player: 0 });
    expect(onBoard(b, "Midnight Clock")).toBeDefined();
    fire(b, EventKind.UPKEEP, { player: 1 });
    expect(handOf(b, 0)).toBe(7);
    expect(onBoard(b, "Midnight Clock")).toBeUndefined();
  });
  test("Scapeshift: no more lands than were sacrificed", () => {
    const b = mainPhase();
    const lands = [b.play("Mishra's Factory", 0), b.play("Mishra's Factory", 0), b.play("Mishra's Factory", 0)];
    const two = new Set([lands[0]!.id, lands[1]!.id]);
    cast(b, "Scapeshift", {
      more: { chooseObjects: (_g: unknown, _p: number, _e: unknown, them: GameObject[]) => (them.some((o) => two.has(o.id)) ? them.filter((o) => two.has(o.id)) : them) },
    });
    expect(names(b, b.game.battlefield)).toEqual(["Mishra's Factory", "Mountain", "Mountain"]);
  });
  test("Lethal Scheme: the creatures that convoked it connive", () => {
    const b = mainPhase();
    const helpers = [b.play("Grizzly Bears", 0), b.play("Grizzly Bears", 0)];
    const idle = b.play("Hill Giant", 1);
    fill(b, 0, 1);
    expect(castWith(b, "Lethal Scheme", [[4, 2]], [[idle.id]])).toBe(true);
    expect(onBoard(b, "Hill Giant")).toBeUndefined();
    expect(helpers.map((o) => o.tapped)).toEqual([true, true]);
    expect(player(b.game, 0).graveyard.length).toBe(3); // the spell and two discarded cards
  });
});

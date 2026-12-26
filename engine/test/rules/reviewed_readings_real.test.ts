/** Readings checked against their cards by hand, played: who does it, how many, and what a later sentence hangs on. */
import { describe, expect, test } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { type Action, ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { aim, cast, enter, fire, life, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import cards from "./reviewed_readings_cards.json";

addRealDocuments(cards as never);

const handOf = (b: RealBoard, pid: number): number => player(b.game, pid).hand.length;
const them = (b: RealBoard, ids: readonly number[]): GameObject[] => ids.map((id) => b.game.objects.get(id)!);
const boardOf = (b: RealBoard, pid: number): string[] => names(b, b.game.battlefield.filter((id) => b.game.objects.get(id)!.controller === pid));
const buried = (b: RealBoard, name: string, pid: number): GameObject => moveObject(b.game, b.hand(name, pid), Zone.GRAVEYARD);

/** Put the spell on the stack, paid with exactly this mana if given; resolve nothing. */
function announce(b: RealBoard, name: string, { pid = 0, pay, targets = [], x = 0, pick = () => true }: { pid?: number; pay?: Array<[number, number]>; targets?: number[][]; x?: number; pick?: (a: Action) => boolean } = {}): number {
  const card = b.hand(name, pid);
  if (pay === undefined) mana(b, pid);
  else for (const [colour, amount] of pay) addMana(player(b.game, pid).manaPool, manaKind(colour), amount);
  b.game.priorityPlayer = pid;
  aim(b, targets, pid);
  const way = legalActions(b.game, pid).filter((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id && pick(a))[0];
  if (way === undefined) throw new Error(`${name} can't be cast`);
  expect(perform(b.game, pid, { ...way, targets, xValue: x })).toBe(true);
  return b.game.stack[b.game.stack.length - 1]!;
}
const otherwise = (a: Action): boolean => a.alternativeCost >= 0;

describe("one or more", () => {
  test("Swashbuckler Extraordinaire: as many Treasures as you like, and as many creatures", () => {
    const b = mainPhase();
    const pirate = enter(b, "Swashbuckler Extraordinaire");
    enter(b, "Swashbuckler Extraordinaire");
    const bears = b.play("Grizzly Bears", 0);
    const treasures = them(b, b.game.battlefield).filter((o) => b.chars(o).name.startsWith("Treasure"));
    expect(treasures).toHaveLength(2);
    setAgent(b.game, 0, { chooseTargets: () => [[pirate.id, bears.id]], chooseObjects: (_g: unknown, _p: number, _e: unknown, all: GameObject[]) => all });
    fire(b, EventKind.ATTACKERS_DECLARED, { player: 0, objectId: bears.id, amount: 1 });
    expect(boardOf(b, 0).filter((n) => n.startsWith("Treasure"))).toHaveLength(0);
    expect([bears, pirate].map((o) => hasKeyword(b.chars(o), "double strike"))).toEqual([true, true]);
  });
  test("Specter of Mortality: -2/-2 for two cards, nothing for none", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    buried(b, "Grizzly Bears", 0);
    buried(b, "Grizzly Bears", 0);
    enter(b, "Specter of Mortality", [], 0, { chooseObjects: (_g: unknown, _p: number, _e: unknown, all: GameObject[]) => all });
    expect(size(b, giant)).toEqual([1, 1]);
  });
});

describe("the same opponent, whom you choose", () => {
  test("Baleful Mastery for {1}{B}: one opponent draws", () => {
    const b = mainPhase(3);
    const giant = b.play("Hill Giant", 1);
    const before = [handOf(b, 1), handOf(b, 2)];
    announce(b, "Baleful Mastery", { targets: [[giant.id]], pick: otherwise });
    setAgent(b.game, 0, { chooseOpponent: () => 2 });
    resolveAll(b);
    expect([handOf(b, 1) - before[0]!, handOf(b, 2) - before[1]!]).toEqual([0, 1]);
    expect(onBoard(b, "Hill Giant")).toBeUndefined();
  });
  test("Baleful Mastery for its mana cost: nobody draws", () => {
    const b = mainPhase(3);
    const giant = b.play("Hill Giant", 1);
    const before = [handOf(b, 1), handOf(b, 2)];
    cast(b, "Baleful Mastery", { targets: [[giant.id]] });
    expect([handOf(b, 1), handOf(b, 2)]).toEqual(before);
    expect(onBoard(b, "Hill Giant")).toBeUndefined();
  });
  test("Ingenious Mastery for {2}{U}: they make the Treasures and scry", () => {
    const b = mainPhase(3);
    announce(b, "Ingenious Mastery", { pick: otherwise });
    const looked: number[] = [];
    for (const pid of [0, 1, 2]) {
      setAgent(b.game, pid, {
        chooseOpponent: () => 2,
        chooseTopOfLibrary: (_g: unknown, who: number, all: GameObject[]) => (looked.push(who), all),
      });
    }
    resolveAll(b);
    expect(handOf(b, 0)).toBe(3);
    expect(boardOf(b, 1)).toEqual([]);
    expect(boardOf(b, 2)).toEqual(["Treasure Token", "Treasure Token"]);
    expect(looked).toEqual([2]);
  });
  test("Fervent Mastery for {2}{R}{R}: the one who discards draws as many", () => {
    const b = mainPhase(3);
    for (const pid of [1, 2]) for (let i = 0; i < 3; i += 1) b.hand("Grizzly Bears", pid);
    announce(b, "Fervent Mastery", { pick: otherwise });
    setAgent(b.game, 0, { chooseOpponent: () => 1 });
    setAgent(b.game, 1, { chooseObjects: (_g: unknown, _p: number, _e: unknown, all: GameObject[]) => all.slice(0, 2) });
    resolveAll(b);
    expect(names(b, player(b.game, 1).hand)).toEqual(["Grizzly Bears", "Mountain", "Mountain"]);
    expect(names(b, player(b.game, 2).hand)).toEqual(["Grizzly Bears", "Grizzly Bears", "Grizzly Bears"]);
  });
});

describe("a sentence after an \"if\" that doesn't hang on it", () => {
  test("Fires of Victory: the damage without the kicker, no card", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    for (let i = 0; i < 3; i += 1) b.hand("Mountain", 0);
    announce(b, "Fires of Victory", { targets: [[giant.id]], pick: (a) => a.additionalCosts.length === 0 });
    resolveAll(b);
    expect(onBoard(b, "Hill Giant")).toBeUndefined();
    expect(handOf(b, 0)).toBe(3);
  });
  test("Long Rest: exiled either way, the life only for eight cards", () => {
    const b = mainPhase();
    const back = [buried(b, "Grizzly Bears", 0), buried(b, "Hill Giant", 0)];
    player(b.game, 0).life = 7;
    announce(b, "Long Rest", { targets: [back.map((o) => o.id)], x: 2 });
    resolveAll(b);
    expect(names(b, player(b.game, 0).hand)).toEqual(["Grizzly Bears", "Hill Giant"]);
    expect(life(b)[0]).toBe(7);
    expect(names(b, b.game.exile ?? [])).toContain("Long Rest");
  });
  test("Locke, Treasure Hunter: a spell from among the milled cards, land or no land", () => {
    const b = mainPhase();
    const locke = b.play("Locke, Treasure Hunter", 0);
    moveObject(b.game, b.hand("Grizzly Bears", 0), Zone.LIBRARY, { toTop: true });
    moveObject(b.game, b.hand("Divination", 1), Zone.LIBRARY, { toTop: true });
    fire(b, EventKind.ATTACKS, { objectId: locke.id, player: 0 });
    expect(boardOf(b, 0)).toEqual(["Locke, Treasure Hunter"]);
    mana(b, 0);
    b.game.priorityPlayer = 0;
    const offered = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.CAST_SPELL).map((a) => b.chars(b.game.objects.get(a.source!)!).name);
    expect(new Set(offered)).toEqual(new Set(["Grizzly Bears", "Divination"]));
  });
  test("Locke, Treasure Hunter: the Treasure isn't among them, the land milled makes it", () => {
    const b = mainPhase();
    const locke = b.play("Locke, Treasure Hunter", 0);
    moveObject(b.game, b.hand("Grizzly Bears", 0), Zone.LIBRARY, { toTop: true });
    fire(b, EventKind.ATTACKS, { objectId: locke.id, player: 0 });
    expect(boardOf(b, 0)).toEqual(["Locke, Treasure Hunter", "Treasure Token"]);
    mana(b, 0);
    b.game.priorityPlayer = 0;
    const offered = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.CAST_SPELL).map((a) => b.chars(b.game.objects.get(a.source!)!).name);
    expect(new Set(offered)).toEqual(new Set(["Grizzly Bears"]));
  });
});

describe("whose cards and whose draw", () => {
  test("Froghemoth: only from the graveyard of the player it damaged", () => {
    const b = mainPhase(3);
    const frog = b.play("Froghemoth", 0);
    const mine = buried(b, "Grizzly Bears", 0);
    const theirs = buried(b, "Grizzly Bears", 1);
    const land = buried(b, "Mountain", 1);
    setAgent(b.game, 0, { chooseTargets: () => [[mine.id, theirs.id, land.id]] });
    fire(b, EventKind.COMBAT_DAMAGE_DEALT, { source: frog.id, player: 1, amount: 3, sourceController: 0 });
    expect(player(b.game, 1).graveyard).toEqual([]);
    expect(player(b.game, 0).graveyard).toHaveLength(1);
    expect(b.game.objects.get(frog.id)!.counters.get("+1/+1")).toBe(1);
    expect(life(b)[0]).toBe(41);
  });
  test("Zenith Chronicler: each other player draws, whoever cast it", () => {
    const b = mainPhase(3);
    b.play("Zenith Chronicler", 0);
    b.game.activePlayer = 1;
    announce(b, "Baleful Strix", { pid: 1 });
    const before = [0, 1, 2].map((p) => handOf(b, p));
    resolveAll(b);
    // The Strix draws its controller a card too.
    expect([0, 1, 2].map((p) => handOf(b, p) - before[p]!)).toEqual([1, 1, 1]);
  });
});

describe("the mana spent on another spell", () => {
  test("Nix counters what was cast for nothing, and only that", () => {
    for (const [name, pay, left] of [["Ornithopter", [], 0], ["Sol Ring", [[0, 1]], 1]] as Array<[string, Array<[number, number]>, number]>) {
      const b = mainPhase();
      b.game.activePlayer = 1;
      const spell = announce(b, name, { pid: 1, pay });
      announce(b, "Nix", { targets: [[spell]] });
      resolveAll(b);
      expect([name, boardOf(b, 1).length]).toEqual([name, left]);
    }
  });
  test("Unravel draws where less was spent than the mana value", () => {
    for (const [name, pay, drawn] of [["Sol Ring", [[0, 1]], 0], ["Divination", [[2, 3]], 0]] as Array<[string, Array<[number, number]>, number]>) {
      const b = mainPhase();
      b.game.activePlayer = 1;
      const spell = announce(b, name, { pid: 1, pay });
      announce(b, "Unravel", { targets: [[spell]] });
      resolveAll(b);
      expect(boardOf(b, 1)).toEqual([]);
      expect([name, handOf(b, 0)]).toEqual([name, drawn]);
    }
  });
  test("Unravel draws for Treasure Cruise delved", () => {
    const b = mainPhase();
    b.game.activePlayer = 1;
    for (let i = 0; i < 7; i += 1) buried(b, "Mountain", 1);
    const spell = announce(b, "Treasure Cruise", { pid: 1, pay: [[2, 1]] });
    announce(b, "Unravel", { targets: [[spell]] });
    resolveAll(b);
    expect(handOf(b, 0)).toBe(1);
  });
  test("Tellah, Great Sage: eight mana is eight damage to each opponent", () => {
    const b = mainPhase(3);
    b.play("Tellah, Great Sage", 0);
    announce(b, "Blaze", { targets: [[b.play("Hill Giant", 1).id]], x: 7 });
    resolveAll(b);
    expect(onBoard(b, "Tellah, Great Sage")).toBeUndefined();
    expect(life(b)).toEqual([40, 32, 32]);
    expect(handOf(b, 0)).toBe(2);
  });
  test("Magmablood Archaic: the colours of the spell, for every creature", () => {
    const b = mainPhase();
    b.play("Magmablood Archaic", 0);
    const bears = b.play("Grizzly Bears", 0);
    announce(b, "Lightning Bolt", { pay: [[8, 1]], targets: [[b.play("Hill Giant", 1).id]] });
    resolveAll(b);
    expect(size(b, bears)).toEqual([3, 2]);
  });
});

describe("each one's own", () => {
  test("Seeds of Innocence: each controller gains for their own artifacts", () => {
    const b = mainPhase(3);
    b.play("Sol Ring", 0);
    b.play("Sol Ring", 1);
    b.play("Loxodon Warhammer", 1);
    cast(b, "Seeds of Innocence");
    expect(life(b)).toEqual([41, 44, 40]);
    expect(b.game.battlefield).toHaveLength(0);
  });
});

describe("done this way, with something else done since (CR 608.2c)", () => {
  const all = (_g: unknown, _p: number, _e: unknown, those: GameObject[]): GameObject[] => those;
  test("Worlds Within Worlds: the creatures exiled come back, not the ones put onto the battlefield", () => {
    const b = mainPhase();
    b.play("Hill Giant", 0);
    b.play("Hill Giant", 1);
    b.hand("Grizzly Bears", 0);
    setAgent(b.game, 1, { chooseObjects: all });
    cast(b, "Worlds Within Worlds", { more: { chooseObjects: all } });
    expect(boardOf(b, 0)).toEqual(["Grizzly Bears"]);
    expect([0, 1].map((p) => names(b, player(b.game, p).hand))).toEqual([["Hill Giant"], ["Hill Giant"]]);
  });
  test("Culmination of Studies: lands, then blue cards, then red ones", () => {
    const b = mainPhase();
    for (const name of ["Mountain", "Mountain", "Divination", "Lightning Bolt"]) moveObject(b.game, b.hand(name, 0), Zone.LIBRARY, { toTop: true });
    announce(b, "Culmination of Studies", { x: 4 });
    resolveAll(b);
    expect(boardOf(b, 0)).toEqual(["Treasure Token", "Treasure Token"]);
    expect(handOf(b, 0)).toBe(1);
    expect(life(b)).toEqual([40, 39]);
  });
});

describe("how many, how much", () => {
  test("The Earth King: as many lands as creatures with power 4 or greater attacking", () => {
    const b = mainPhase();
    b.play("The Earth King", 0);
    const giants = [0, 1].map(() => b.play("Froghemoth", 0));
    const bears = b.play("Grizzly Bears", 0);
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    setAgent(b.game, 0, { declareAttackers: () => new Map([...giants, bears].map((o) => [o.id, 1])) });
    declareAttackers(b.game);
    resolveAll(b);
    const lands = them(b, b.game.battlefield).filter((o) => b.chars(o).name === "Mountain");
    expect(lands.map((o) => o.tapped)).toEqual([true, true]);
  });
  test("Volatile Stormdrake: the creature you got is sacrificed unless you pay energy equal to its mana value", () => {
    for (const pay of [true, false]) {
      const b = mainPhase();
      const giant = b.play("Hill Giant", 1);
      enter(b, "Volatile Stormdrake", [[giant.id]], 0, { choosePay: () => pay });
      expect(boardOf(b, 0)).toEqual(pay ? ["Hill Giant"] : []);
      expect(boardOf(b, 1)).toEqual(["Volatile Stormdrake"]);
      expect(player(b.game, 0).energy).toBe(pay ? 0 : 4);
    }
  });
  test("Satya, Aetherflux Genius: the token's mana value, not Satya's own", () => {
    for (const energy of [2, 1]) {
      const b = mainPhase();
      const satya = b.play("Satya, Aetherflux Genius", 0);
      const bears = b.play("Grizzly Bears", 0);
      setAgent(b.game, 0, { chooseTargets: () => [[bears.id]], choosePay: () => true });
      fire(b, EventKind.ATTACKS, { objectId: satya.id, player: 0 });
      expect(boardOf(b, 0)).toEqual(["Grizzly Bears", "Grizzly Bears", "Satya, Aetherflux Genius"]);
      player(b.game, 0).energy = energy;
      fire(b, EventKind.END_STEP, { player: 0 });
      expect(boardOf(b, 0)).toHaveLength(energy === 2 ? 3 : 2);
      expect(player(b.game, 0).energy).toBe(energy === 2 ? 0 : 1);
    }
  });
  test("Herigast, Erupting Nullkite: Hill Giant by sacrificing Grizzly Bears costs {1}{R} (CR 702.119a)", () => {
    const b = mainPhase();
    b.play("Herigast, Erupting Nullkite", 0);
    b.play("Grizzly Bears", 0);
    announce(b, "Hill Giant", { pay: [[8, 2]], pick: otherwise });
    resolveAll(b);
    expect(boardOf(b, 0)).toEqual(["Herigast, Erupting Nullkite", "Hill Giant"]);
  });
});

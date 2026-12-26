// Payments made as something resolves: {E} and "any amount" (CR 107.1c,
// 107.14, 118.12), and "unless" costs with a choice in them or for each
// player in turn (CR 118.12a).
import { describe, expect, it } from "vitest";
import type { CardDocument } from "../../src/ir";
import { Phase, Step } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import "../../src/rules/match";
import { CostKind } from "../../src/rules/cr100_game_concepts/costs";
import { addMana, clearPool, manaKind, poolTotal } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { becomeMonarch } from "../../src/rules/cr700_additional_rules/designations";
import { legalActions } from "../../src/rules/legality";
import { setAgent } from "./agent_util";
import { activate, cast, enter, fire, life, mainPhase, mana, names, onBoard, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./payments_cards.json";
import ANGEL from "./more_combats_cards.json";

addRealDocuments([...CARDS, ...ANGEL] as unknown as CardDocument[]);

const energy = (b: RealBoard, pid = 0): number => player(b.game, pid).energy;
const pays = (amount: number): Record<string, unknown> => ({ chooseAmountToPay: () => amount });

describe("any amount of {E}", () => {
  it("Wrath of the Skies: X {E}, and what was paid sets the mana value", () => {
    const b = mainPhase(2);
    b.play("Sol Ring", 1);
    b.play("Grizzly Bears", 1);
    b.play("Mountain", 1);
    let offered: number[] = [];
    cast(b, "Wrath of the Skies", { x: 3, more: { chooseAmountToPay: (_g: unknown, _p: number, what: number, least: number, most: number) => ((offered = [what, least, most]), 1) } });
    expect(offered).toEqual([CostKind.PAY_ENERGY, 0, 3]);
    expect(energy(b)).toBe(2);
    expect(names(b, b.game.battlefield)).toEqual(["Grizzly Bears", "Mountain"]);
  });

  it("Galvanic Discharge and Die Young: as much as was paid", () => {
    const b = mainPhase(2);
    const bears = b.play("Grizzly Bears", 1);
    cast(b, "Die Young", { targets: [[bears.id]], more: pays(1) });
    expect(size(b, bears)).toEqual([1, 1]);
    expect(energy(b)).toBe(1);
    const colossus = b.play("Serra Angel", 1);
    cast(b, "Galvanic Discharge", { targets: [[colossus.id]], more: pays(3) });
    expect(colossus.damage).toBe(3);
    expect(energy(b)).toBe(1);
  });

  it("Confiscation Coup: only by paying that permanent's mana value", () => {
    for (const [name, taken] of [["Grizzly Bears", true], ["Serra Angel", false]] as const) {
      const b = mainPhase(2);
      const theirs = b.play(name, 1);
      cast(b, "Confiscation Coup", { targets: [[theirs.id]] });
      expect(b.chars(theirs).name).toBe(name);
      expect(theirs.controller).toBe(taken ? 0 : 1);
      expect(energy(b)).toBe(taken ? 2 : 4); // Serra Angel's five is more than there is
    }
  });

  it("Territorial Aetherkite: that much to each other creature, once it's paid", () => {
    const b = mainPhase(2);
    b.play("Grizzly Bears", 1);
    const kite = enter(b, "Territorial Aetherkite", [], 0, pays(2));
    expect(onBoard(b, "Grizzly Bears")).toBeUndefined();
    expect(kite.damage).toBe(0);
    expect(energy(b)).toBe(0);
  });

  it("Static Prison goes when its {E} isn't paid", () => {
    const b = mainPhase(2);
    const theirs = b.play("Grizzly Bears", 1);
    enter(b, "Static Prison", [[theirs.id]]);
    expect(energy(b)).toBe(2);
    for (const left of [1, 0]) {
      b.game.phase = Phase.PRECOMBAT_MAIN;
      fire(b, EventKind.PHASE_BEGAN, { player: 0, amount: Phase.PRECOMBAT_MAIN });
      expect(energy(b)).toBe(left);
      expect(onBoard(b, "Static Prison")).toBeDefined();
    }
    fire(b, EventKind.PHASE_BEGAN, { player: 0, amount: Phase.PRECOMBAT_MAIN });
    expect(onBoard(b, "Static Prison")).toBeUndefined();
    expect(onBoard(b, "Grizzly Bears")).toBeDefined();
  });
});

describe("any amount of life or mana", () => {
  it("Necrodominance: that many cards", () => {
    const b = mainPhase(2);
    b.play("Necrodominance");
    setAgent(b.game, 0, pays(4));
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(life(b)[0]).toBe(36);
    expect(player(b.game, 0).hand.length).toBe(4);
  });

  it("Minds Aglow: all of it together, starting with you", () => {
    const b = mainPhase(3);
    const asked: number[] = [];
    b.game.activePlayer = 0;
    for (const pid of [1, 2]) {
      mana(b, pid);
      setAgent(b.game, pid, { chooseAmountToPay: () => (asked.push(pid), pid === 1 ? 2 : 0) });
    }
    cast(b, "Minds Aglow", { more: { chooseAmountToPay: () => (asked.push(0), 1) } });
    expect(asked).toEqual([0, 1, 2]);
    expect(b.game.players.map((p) => p.hand.length)).toEqual([3, 3, 3]);
  });
});

describe("unless", () => {
  it("Perforating Artist: each opponent chooses for themselves, and may do either", () => {
    const b = mainPhase(4);
    b.play("Perforating Artist");
    b.play("Mountain", 1); // a land won't do
    b.play("Sol Ring", 2);
    b.hand("Mountain", 3);
    for (const pid of [1, 2, 3]) setAgent(b.game, pid, { choosePay: () => true });
    fire(b, EventKind.ATTACKS, { objectId: b.play("Grizzly Bears").id, player: 0 });
    b.game.step = Step.END_STEP;
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(life(b)).toEqual([40, 37, 40, 40]);
    expect(onBoard(b, "Sol Ring")).toBeUndefined();
    expect(player(b.game, 3).hand.length).toBe(0);
  });

  it("Acererak: a Zombie for each opponent who doesn't sacrifice", () => {
    const b = mainPhase(3);
    const lich = b.play("Acererak the Archlich");
    b.play("Grizzly Bears", 1);
    b.play("Serra Angel", 2);
    setAgent(b.game, 1, { choosePay: () => true });
    setAgent(b.game, 2, { choosePay: () => false });
    fire(b, EventKind.ATTACKS, { objectId: lich.id, player: 1 });
    expect(names(b, b.game.battlefield)).toEqual(["Acererak the Archlich", "Serra Angel", "Zombie Token"]);
    expect(onBoard(b, "Zombie Token")!.controller).toBe(0);
  });

  it("Mogis: that player pays or takes it", () => {
    const b = mainPhase(3);
    b.play("Mogis, God of Slaughter");
    b.play("Grizzly Bears", 1);
    setAgent(b.game, 1, { choosePay: () => true });
    fire(b, EventKind.UPKEEP, { player: 1 });
    fire(b, EventKind.UPKEEP, { player: 2 });
    expect(life(b)).toEqual([40, 40, 38]);
    expect(onBoard(b, "Grizzly Bears")).toBeUndefined();
  });

  it("Court of Ambition: 3 or a card; for the monarch, 6 or two", () => {
    const b = mainPhase(2);
    b.play("Court of Ambition");
    b.hand("Mountain", 1);
    setAgent(b.game, 1, { choosePay: () => true });
    fire(b, EventKind.UPKEEP, { player: 0 });
    expect(life(b)[1]).toBe(40);
    becomeMonarch(b.game, 0);
    b.hand("Mountain", 1); // one isn't two
    fire(b, EventKind.UPKEEP, { player: 0 });
    expect(life(b)[1]).toBe(34);
    expect(player(b.game, 1).hand.length).toBe(1);
  });

  it("Thrull Wizard: {B} or {3}", () => {
    for (const [pool, countered] of [[[4], false], [[1, 1, 1], false], [[1, 1], true]] as const) {
      const b = mainPhase(2);
      const wizard = b.play("Thrull Wizard", 1);
      mana(b, 0);
      b.game.priorityPlayer = 0;
      const ritual = b.hand("Dark Ritual");
      const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === ritual.id)!;
      perform(b.game, 0, act);
      const spell = b.game.stack[0]!;
      clearPool(player(b.game, 0).manaPool);
      for (const colour of pool) addMana(player(b.game, 0).manaPool, manaKind(colour), 1);
      setAgent(b.game, 0, { choosePay: () => true });
      activate(b, wizard, { pid: 1, targets: [[spell]] });
      expect(player(b.game, 0).graveyard.length).toBe(1);
      // Resolved, it adds {B}{B}{B}; the {B} or {3} has been paid by then.
      expect(poolTotal(player(b.game, 0).manaPool)).toBe(countered ? 2 : 3);
    }
  });

  it("Torment of Scarabs: the enchanted player's own upkeep, either way out", () => {
    const b = mainPhase(2);
    const curse = b.play("Torment of Scarabs");
    curse.attachedPlayer = 1;
    fire(b, EventKind.UPKEEP, { player: 1 });
    expect(life(b)).toEqual([40, 37]);
    b.hand("Mountain", 1);
    setAgent(b.game, 1, { choosePay: () => true });
    fire(b, EventKind.UPKEEP, { player: 1 });
    expect(life(b)).toEqual([40, 37]);
    expect(player(b.game, 1).hand.length).toBe(0);
  });
});

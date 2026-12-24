/**
 * X in something paid as a spell or ability resolves (CR 107.3f, F143).
 * "You may pay {X}. If you do, draw X cards" never asked for X, so it was
 * always 0; and the {X} of "counter it unless its controller pays {X}" cost
 * nothing, so Condescend countered nothing.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind, event } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { addMana, manaKind, poolTotal } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { emit } from "../../src/rules/emit";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { addRealDocuments, RealBoard } from "./real_cards";
import DOCS from "./pay_x_cards.json";

addRealDocuments(DOCS as unknown as CardDocument[]);

const COLOURS = [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN];
type Agent = Record<string, unknown>;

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
function mana(b: RealBoard, who: number, color: Color, n: number): void {
  addMana(player(b.game, who).manaPool, manaKind(color), n);
}
const left = (b: RealBoard, who: number): number => poolTotal(player(b.game, who).manaPool);
const attack = (b: RealBoard, o: GameObject): void => {
  emit(b.game, event(EventKind.ATTACKS, { objectId: o.id, player: o.controller }));
};
function cast(b: RealBoard, who: number, name: string, xValue: number, agent: Agent = {}): GameObject {
  const card = b.hand(name, who);
  setAgent(b.game, who, agent);
  const act = legalActions(b.game, who).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(act, `${name} is castable`).toBeDefined();
  expect(perform(b.game, who, { ...act!, xValue })).toBe(true);
  let o = card;
  while (o.supersededBy && b.game.objects.has(o.supersededBy)) o = b.game.objects.get(o.supersededBy)!;
  return o;
}

describe('"you may pay {X}" (CR 107.3f)', () => {
  it("Flameblast Dragon: X is what the player says, up to what they can pay", () => {
    for (const [said, dealt] of [[2, 2], [undefined, 4], [9, 4]] as const) {
      const b = board();
      const dragon = b.play("Flameblast Dragon", 0);
      mana(b, 0, Color.RED, 5);
      const asked: number[] = [];
      setAgent(b.game, 0, {
        chooseTargets: () => [[playerTarget(1)]],
        chooseOptional: () => true,
        ...(said === undefined ? {} : { chooseX: (_g: unknown, _p: number, _s: number, most: number) => (asked.push(most), said) }),
      });
      attack(b, dragon);
      resolveAll(b);
      expect(player(b.game, 1).life).toBe(40 - dealt);
      expect(left(b, 0)).toBe(4 - dealt);
      if (said !== undefined) expect(asked).toEqual([4]);
      expect(dragon.xValue).toBe(0);
    }
  });

  it("declined, or without the {R}, nothing is paid", () => {
    for (const [colour, willing] of [[Color.RED, false], [Color.GREEN, true]] as const) {
      const b = board();
      const dragon = b.play("Flameblast Dragon", 0);
      mana(b, 0, colour, 5);
      setAgent(b.game, 0, { chooseTargets: () => [[playerTarget(1)]], chooseOptional: () => willing });
      attack(b, dragon);
      resolveAll(b);
      expect([player(b.game, 1).life, left(b, 0)]).toEqual([40, 5]);
    }
  });

  it("Vigil for the Lost asks each time", () => {
    const b = board();
    b.play("Vigil for the Lost", 0);
    const two = [b.play("Grizzly Bears", 0), b.play("Hill Giant", 0)];
    mana(b, 0, Color.WHITE, 5);
    const xs = [2, 3];
    setAgent(b.game, 0, { chooseOptional: () => true, chooseX: () => xs.shift()! });
    for (const o of two) {
      moveObject(b.game, o, Zone.GRAVEYARD);
      resolveAll(b);
    }
    expect(player(b.game, 0).life).toBe(45);
    expect(left(b, 0)).toBe(0);
  });

  it('"when you do" keeps the X paid (Wildborn Preserver)', () => {
    const b = board();
    const preserver = b.play("Wildborn Preserver", 0);
    mana(b, 0, Color.GREEN, 3);
    setAgent(b.game, 0, { chooseOptional: () => true });
    moveObject(b.game, b.hand("Llanowar Elves"), Zone.BATTLEFIELD);
    resolveAll(b);
    expect(preserver.counters.get("+1/+1")).toBe(3);
  });

  it("{X}{X} is paid twice over (Numa)", () => {
    const b = board();
    b.play("Numa, Joraga Chieftain", 0);
    const elf = b.play("Llanowar Elves", 0);
    elf.tapped = true;
    mana(b, 0, Color.GREEN, 5);
    setAgent(b.game, 0, { chooseOptional: () => true, chooseTargets: () => [[elf.id]] });
    emit(b.game, event(EventKind.PHASE_BEGAN, { player: 0, amount: Phase.COMBAT }));
    resolveAll(b);
    expect(elf.counters.get("+1/+1")).toBe(2);
    expect(left(b, 0)).toBe(1);
  });
});

describe("a target that depends on X (CR 603.3d)", () => {
  it("Relentless Dead: X is chosen with the target, and that much is paid", () => {
    const b = board();
    const dead = b.play("Relentless Dead", 0);
    const cheap = b.graveyard("Walking Corpse", 0); // a Zombie for {1}{B}
    b.graveyard("Gravedigger", 0); // a Zombie for {3}{B}
    b.graveyard("Hill Giant", 0);
    mana(b, 0, Color.BLACK, 3);
    setAgent(b.game, 0, { chooseOptional: () => true, chooseTargets: (_g: unknown, _p: number, _s: number, c: readonly (readonly number[])[]) => c.map((g) => g.slice(0, 1)) });
    moveObject(b.game, dead, Zone.GRAVEYARD);
    resolveAll(b);
    const names = b.game.battlefield.map((id) => b.chars(b.game.objects.get(id)!).name);
    expect(names).toEqual(["Walking Corpse"]);
    expect(player(b.game, 0).graveyard).not.toContain(cheap.id);
  });
});

describe('"unless its controller pays {X}": the spell\'s own X', () => {
  for (const name of ["Condescend", "Clash of Wills", "Overrule"]) {
    it(`${name} counters a spell whose controller has less than X`, () => {
      for (const [spare, countered] of [[1, true], [3, false]] as const) {
        const b = board();
        mana(b, 1, Color.BLUE, 3 + spare);
        b.game.activePlayer = 1;
        const spell = cast(b, 1, "Divination", 0);
        for (const c of COLOURS) mana(b, 0, c, 3);
        cast(b, 0, name, 2, { chooseTargets: () => [[spell.id]] });
        resolveTop(b.game);
        expect(b.game.stack.includes(spell.id)).toBe(!countered);
        expect(left(b, 1)).toBe(countered ? spare : spare - 2);
      }
    });
  }
});

describe('"unless its controller pays" asks that player (F144)', () => {
  it("Mana Leak: the spell's controller may pay {3}", () => {
    for (const [spare, willing, countered] of [[3, true, false], [3, false, true], [2, true, true]] as const) {
      const b = board();
      mana(b, 1, Color.BLUE, 3 + spare);
      b.game.activePlayer = 1;
      const spell = cast(b, 1, "Divination", 0, { choosePay: () => willing });
      mana(b, 0, Color.BLUE, 6);
      cast(b, 0, "Mana Leak", 0, { chooseTargets: () => [[spell.id]], choosePay: () => false });
      resolveTop(b.game);
      expect(b.game.stack.includes(spell.id)).toBe(!countered);
      expect(left(b, 1)).toBe(countered ? spare : 0);
      expect(left(b, 0)).toBe(4);
    }
  });

  it("Erratic Portal: the creature's controller pays {1} to keep it", () => {
    for (const has of [0, 1]) {
      const b = board();
      const portal = b.play("Erratic Portal", 0);
      const giant = b.play("Hill Giant", 1);
      mana(b, 0, Color.BLUE, 2);
      mana(b, 1, Color.RED, has);
      setAgent(b.game, 0, { chooseTargets: () => [[giant.id]] });
      const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === portal.id);
      expect(perform(b.game, 0, act!)).toBe(true);
      resolveAll(b);
      expect(b.game.battlefield.includes(giant.id)).toBe(has === 1);
      expect(left(b, 1)).toBe(0);
    }
  });

  it("Reality Smasher: the spell that targeted it, unless its controller discards", () => {
    for (const held of [0, 1]) {
      const b = board();
      const smasher = b.play("Reality Smasher", 0);
      b.game.activePlayer = 1;
      mana(b, 1, Color.RED, 1);
      const shock = cast(b, 1, "Shock", 0, { chooseTargets: () => [[smasher.id]] });
      for (let i = 0; i < held; i += 1) b.hand("Hill Giant", 1);
      settle(b.game);
      resolveTop(b.game);
      expect(b.game.stack.includes(shock.id)).toBe(held === 1);
      expect(player(b.game, 1).hand).toHaveLength(0);
    }
  });

  it("Frost Titan: the spell its controller won't pay {2} for; Glyph Keeper only the first time", () => {
    for (const [spare, countered] of [[1, true], [2, false]] as const) {
      const b = board();
      const titan = b.play("Frost Titan", 0);
      b.game.activePlayer = 1;
      mana(b, 1, Color.RED, 1 + spare);
      const shock = cast(b, 1, "Shock", 0, { chooseTargets: () => [[titan.id]] });
      settle(b.game);
      resolveTop(b.game);
      expect(b.game.stack.includes(shock.id)).toBe(!countered);
      expect(b.game.battlefield).toContain(titan.id);
    }
    const b = board();
    const keeper = b.play("Glyph Keeper", 0);
    b.game.activePlayer = 1;
    mana(b, 1, Color.RED, 2);
    for (const damage of [0, 2]) {
      cast(b, 1, "Shock", 0, { chooseTargets: () => [[keeper.id]] });
      resolveAll(b);
      expect(keeper.damage).toBe(damage);
    }
  });
});

/**
 * "Two mana in any combination of colors": each its own (CR 106.1b), chosen as
 * it's made or settled by what is being paid for. Mana Drain's mana, known by
 * the mana value the spell had (CR 603.7c, 608.2h), and mana that stays.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import { addMana, clearPool, manaKind, poolSnapshot } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { addCounters } from "../../src/rules/cr100_game_concepts/actions";
import { legalActions } from "../../src/rules/legality";
import { setAgent } from "./agent_util";
import { aim, fire, mainPhase, resolveAll } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./mana_combinations_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

const pool = (b: RealBoard, pid = 0): [number, number][] =>
  poolSnapshot(player(b.game, pid).manaPool).map(([k, n]): [number, number] => [k.color as number, n]).sort((x, y) => x[0] - y[0]);
const empty = (b: RealBoard, pid = 0): void => void clearPool(player(b.game, pid).manaPool, false, false);
function castWith(b: RealBoard, name: string, targets: number[][] = [], pid = 0, x = 0): boolean {
  const card = b.hand(name, pid);
  aim(b, targets, pid);
  b.game.priorityPlayer = pid as never;
  const act = legalActions(b.game, pid).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  if (act === undefined) return false;
  return perform(b.game, pid, { ...act, targets, xValue: x });
}

describe("mana in any combination of colors (CR 106.1b)", () => {
  it("Manamorphose: two different colours, as its controller says", () => {
    const b = mainPhase();
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 2);
    setAgent(b.game, 0, { chooseManaColors: () => [Color.BLUE, Color.BLACK] } as never);
    const card = b.hand("Manamorphose");
    expect(perform(b.game, 0, legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!)).toBe(true);
    resolveAll(b);
    expect(pool(b)).toEqual([[Color.BLUE, 1], [Color.BLACK, 1]].sort((x, y) => x[0]! - y[0]!));
  });
  it("Vivi's two mana pay {U}{R} between them", () => {
    const b = mainPhase();
    const vivi = b.play("Vivi Ornitier", 0);
    addCounters(b.game, vivi, "+1/+1", 2);
    expect(b.chars(vivi).power).toBe(2);
    expect(castWith(b, "Goblin Electromancer")).toBe(true);
    settle(b.game);
    expect(pool(b)).toEqual([]);
  });
  it("and not {R}{R}{U}, nor {G}", () => {
    const b = mainPhase();
    const vivi = b.play("Vivi Ornitier", 0);
    addCounters(b.game, vivi, "+1/+1", 2);
    expect(castWith(b, "Grizzly Bears")).toBe(false);
    expect(castWith(b, "Hill Giant")).toBe(false);
  });
});

describe("Mana Drain", () => {
  /** Player 1 casts `name`, player 0 drains it; player 0's next main phase begins. */
  function drain(name: string, x = 0): [number, number][] {
    const b = mainPhase();
    b.game.activePlayer = 1;
    for (const c of [0, 1, 2, 4, 8, 16]) addMana(player(b.game, 1).manaPool, manaKind(c as Color), 9);
    expect(castWith(b, name, [], 1, x)).toBe(true);
    settle(b.game);
    const spell = b.game.stack[b.game.stack.length - 1]!;
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 2);
    expect(castWith(b, "Mana Drain", [[spell]])).toBe(true);
    resolveTop(b.game);
    settle(b.game);
    expect(b.game.stack).toEqual([]);
    empty(b);
    b.game.activePlayer = 0;
    fire(b, EventKind.PHASE_BEGAN, { player: 0, amount: Phase.PRECOMBAT_MAIN });
    const first = pool(b);
    empty(b);
    fire(b, EventKind.PHASE_BEGAN, { player: 0, amount: Phase.POSTCOMBAT_MAIN });
    expect(pool(b)).toEqual([]); // the next one only (CR 603.7b)
    return first;
  }
  it("gives as much as the spell's mana value, once", () => expect(drain("Hill Giant")).toEqual([[0, 4]]));
  it("an X in it as it was on the stack (CR 202.3e)", () => expect(drain("Hangarback Walker", 3)).toEqual([[0, 6]]));
  it("and nothing for a spell that cost nothing", () => expect(drain("Ornithopter")).toEqual([]));
});

describe("mana that stays until end of turn (CR 500.5)", () => {
  it("Savage Ventmaw's", () => {
    const b = mainPhase();
    const ventmaw = b.play("Savage Ventmaw", 0);
    fire(b, EventKind.ATTACKS, { objectId: ventmaw.id, player: 0, target: -2 });
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 1);
    clearPool(player(b.game, 0).manaPool, false, true); // a step ends
    expect(pool(b)).toEqual([[Color.RED, 3], [Color.GREEN, 3]].sort((x, y) => x[0]! - y[0]!));
    empty(b); // the turn does
    expect(pool(b)).toEqual([]);
  });
});

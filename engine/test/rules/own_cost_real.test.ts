/**
 * "This spell costs {N} less to cast ..." on an instant or sorcery (F145).
 * A static ability of the spell (CR 113.6d), used as its cost is worked out
 * (CR 601.2f); it was read as an instruction, followed as the spell resolved.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { EventKind, event } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import { addMana, manaKind, poolTotal } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { emit } from "../../src/rules/emit";
import { legalActions } from "../../src/rules/legality";
import { setAgent } from "./agent_util";
import { addRealDocuments, RealBoard } from "./real_cards";
import DOCS from "./own_cost_cards.json";

addRealDocuments(DOCS as unknown as CardDocument[]);

function board(active = 0): RealBoard {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = active;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  return b;
}

/** The mana left after casting `name` with this much coloured mana, or null if it can't be cast. */
function leftAfter(b: RealBoard, name: string, color: Color, has: number, agent: Record<string, unknown> = {}, generic = 0): number | null {
  const card = b.hand(name, 0);
  setAgent(b.game, 0, agent);
  addMana(player(b.game, 0).manaPool, manaKind(color), has);
  addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), generic);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  if (act === undefined) return null;
  expect(perform(b.game, 0, act)).toBe(true);
  return poolTotal(player(b.game, 0).manaPool);
}

describe('"this spell costs less to cast" on an instant or sorcery (CR 113.6d, 601.2f)', () => {
  it("Blasphemous Act: {1} less for each creature, down to its coloured mana", () => {
    for (const [creatures, cost] of [[0, 9], [3, 6], [8, 1], [12, 1]] as const) {
      const b = board();
      for (let i = 0; i < creatures; i += 1) b.play("Hill Giant", i % 2);
      expect(leftAfter(b, "Blasphemous Act", Color.RED, 9)).toBe(9 - cost);
      resolveTop(b.game);
      settle(b.game);
      expect(b.game.battlefield).toHaveLength(0);
    }
  });

  it("Mental Modulation: {1} less during your turn only", () => {
    for (const [active, left] of [[0, 4], [1, 3]] as const) {
      const b = board(active);
      const giant = b.play("Hill Giant", 1);
      expect(leftAfter(b, "Mental Modulation", Color.BLUE, 5, { chooseTargets: () => [[giant.id]] })).toBe(left);
    }
  });

  it("Into the Story: castable for {U}{U}{U}{U} with a full graveyard against you", () => {
    for (const [cards, left] of [[6, null], [7, 0]] as const) {
      const b = board();
      for (let i = 0; i < cards; i += 1) b.graveyard("Hill Giant", 1);
      expect(leftAfter(b, "Into the Story", Color.BLUE, 4)).toBe(left);
    }
  });
  it("Even the Score: coloured mana off, once an opponent has drawn four cards", () => {
    for (const drawn of [3, 4]) {
      const b = board();
      for (let i = 0; i < drawn; i += 1) emit(b.game, event(EventKind.DREW_CARD, { player: 1, amount: 1 }));
      const card = b.hand("Even the Score", 0);
      addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 3);
      const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
      expect(act !== undefined && perform(b.game, 0, { ...act, xValue: 3 })).toBe(drawn === 4);
    }
  });
});

describe("coloured mana in a cost change (CR 118.7a-d)", () => {
  it("Khalni Hydra: {G} less for each green creature takes its green mana", () => {
    for (const [green, has, left] of [[3, 5, 0], [3, 4, null], [9, 0, 0]] as const) {
      const b = board();
      for (let i = 0; i < green; i += 1) b.play("Grizzly Bears", 0);
      expect(leftAfter(b, "Khalni Hydra", Color.GREEN, has)).toBe(left);
    }
  });

  it("Ruby Leech: red spells need another red mana, not any mana", () => {
    for (const [red, colourless, left] of [[1, 5, null], [2, 1, 0]] as const) {
      const b = board();
      b.play("Ruby Leech", 0);
      expect(leftAfter(b, "Goblin Piker", Color.RED, red, {}, colourless)).toBe(left);
    }
  });

  it("Edgewalker: {W}{B} off a Cleric's coloured mana only", () => {
    // Benalish Missionary {W}: free. Master Healer {4}{W}: still {4}, the {B} takes nothing.
    for (const [cleric, has, left] of [["Benalish Missionary", 0, 0], ["Master Healer", 3, null], ["Master Healer", 4, 0]] as const) {
      const b = board();
      b.play("Edgewalker", 0);
      expect(leftAfter(b, cleric, Color.WHITE, has)).toBe(left);
    }
  });

  it("Discontinuity: {2}{U}{U} less leaves {1}{U} on your turn", () => {
    expect(leftAfter(board(0), "Discontinuity", Color.BLUE, 2)).toBe(0);
    expect(leftAfter(board(1), "Discontinuity", Color.BLUE, 5)).toBeNull();
  });
});

describe("cost changes on an alternative cost (CR 118.9d)", () => {
  it("Goblin Electromancer: Think Twice's flashback is offered for {1}{U}", () => {
    for (const helped of [true, false]) {
      const b = board();
      if (helped) b.play("Goblin Electromancer", 0);
      const card = b.graveyard("Think Twice", 0);
      setAgent(b.game, 0, {});
      addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 2);
      const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
      expect(act !== undefined && perform(b.game, 0, act)).toBe(helped);
    }
  });
});

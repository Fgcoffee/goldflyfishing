/**
 * "This spell has flash as long as ..." and its kin: a static ability that
 * works where the card is cast from (CR 702.8a, 113.6e, 304.5), or on the
 * stack (cascade, split second: CR 702.85a, 702.61a).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { type Action, ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import { setAgent } from "./agent_util";
import { addRealDocuments, RealBoard } from "./real_cards";
import DOCS from "./cast_timing_cards.json";

addRealDocuments(DOCS as unknown as CardDocument[]);
const COLOURS = [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN];

function board(active: number): RealBoard {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = active;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  setAgent(b.game, 0, {});
  for (const c of COLOURS) addMana(player(b.game, 0).manaPool, manaKind(c), 8);
  return b;
}
const cast = (b: RealBoard, name: string): Action => {
  const card = b.hand(name, 0);
  return legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
};
const castable = (b: RealBoard, id: number): boolean =>
  legalActions(b.game, 0).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === id);

describe('"this spell has flash as long as ..." (CR 702.8a)', () => {
  it.each([
    ["Colossal Rattlewurm", "Desert"],
    ["Crashing Tide", "Merfolk of the Pearl Trident"],
    ["Bard's Company", "Elite Vanguard"],
  ])("%s on an opponent's turn, with a %s only", (name, needed) => {
    for (const has of [false, true]) {
      const b = board(1);
      b.play("Hill Giant", 1);
      if (has) b.play(needed, 0);
      expect(castable(b, b.hand(name, 0).id)).toBe(has);
    }
  });

  it("Swift Reckoning: two instants or sorceries in your graveyard (spell mastery)", () => {
    for (const cards of [1, 2]) {
      const b = board(1);
      b.play("Hill Giant", 1).tapped = true;
      for (let i = 0; i < cards; i += 1) b.graveyard("Shock", 0);
      expect(castable(b, b.hand("Swift Reckoning", 0).id)).toBe(cards === 2);
    }
  });
});

describe('"this spell has ..." on the stack', () => {
  it("Bloodbraid Marauder cascades with four card types in your graveyard (CR 702.85a)", () => {
    for (const types of [3, 4]) {
      const b = board(0);
      for (const name of ["Hill Giant", "Shock", "Divination", "Desert"].slice(0, types)) b.graveyard(name, 0);
      expect(perform(b.game, 0, cast(b, "Bloodbraid Marauder"))).toBe(true);
      settle(b.game);
      expect(b.game.stack).toHaveLength(types === 4 ? 2 : 1);
    }
  });

  it("Molten Disaster: kicked, nobody can respond (CR 702.61a)", () => {
    for (const kicked of [false, true]) {
      const b = board(0);
      const shock = b.hand("Shock", 1);
      addMana(player(b.game, 1).manaPool, manaKind(Color.RED), 1);
      expect(perform(b.game, 0, { ...cast(b, "Molten Disaster"), xValue: 1, additionalCosts: kicked ? [0] : [] })).toBe(true);
      expect(legalActions(b.game, 1).some((a) => a.source === shock.id)).toBe(!kicked);
    }
  });

  it("Viral Spawning has flashback in your graveyard while an opponent has three poison counters", () => {
    for (const poison of [2, 3]) {
      const b = board(0);
      player(b.game, 1).poison = poison;
      expect(castable(b, b.graveyard("Viral Spawning", 0).id)).toBe(poison === 3);
    }
  });
});

/** Targets a spell has only for the cost it was cast for (CR 601.2c, 702.33g, 702.113b), and awaken (CR 702.113a). */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { CardType, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { playerTarget } from "../../src/kernel/ids";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { targetingEffects } from "../../src/rules/cr600_spells_and_abilities/targeting";
import { legalActions } from "../../src/rules/legality";
import { aim, mainPhase, mana, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./targets_by_cost_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

/** Every way this card may be cast now. */
function ways(b: RealBoard, name: string) {
  const card = b.hand(name);
  mana(b);
  b.game.priorityPlayer = 0;
  return { card, all: () => legalActions(b.game, 0).filter((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id) };
}

describe("kicker (CR 702.33g)", () => {
  it("Orim's Thunder: unkicked it needs no creature; kicked it does", () => {
    const b = mainPhase();
    const ring = b.play("Sol Ring", 1);
    const { all } = ways(b, "Orim's Thunder");
    expect(all().map((a) => a.additionalCosts)).toEqual([[]]);
    const angel = b.play("Serra Angel", 1);
    expect(all().map((a) => a.additionalCosts)).toEqual([[], [0]]);
    aim(b, []);
    expect(perform(b.game, 0, { ...all()[0]!, targets: [[ring.id]] })).toBe(true);
    resolveAll(b);
    expect([b.game.battlefield.includes(ring.id), angel.damage]).toEqual([false, 0]);
  });

  it("Orim's Thunder: kicked, the damage goes to the second target", () => {
    const b = mainPhase();
    const shackles = b.play("Vedalken Shackles", 1);
    const angel = b.play("Serra Angel", 1);
    const { all } = ways(b, "Orim's Thunder");
    expect(perform(b.game, 0, { ...all()[1]!, targets: [[shackles.id], [angel.id]] })).toBe(true);
    resolveAll(b);
    expect([b.game.battlefield.includes(shackles.id), angel.damage]).toEqual([false, 3]);
  });

  it("Probe: a player is a target only if it was kicked", () => {
    const b = mainPhase();
    const { card, all } = ways(b, "Probe");
    expect(targetingEffects(b.game, card)).toEqual([]);
    b.hand("Mountain", 1);
    b.hand("Mountain", 1);
    expect(perform(b.game, 0, { ...all().find((a) => a.additionalCosts.length > 0)!, targets: [[playerTarget(1)]] })).toBe(true);
    resolveAll(b);
    expect(player(b.game, 1).hand.length).toBe(0);
  });
});

describe("awaken (CR 702.113)", () => {
  it("Ruinous Path: cast for its mana cost, no land is a target and none wakes", () => {
    const b = mainPhase();
    const angel = b.play("Serra Angel", 1);
    const { all } = ways(b, "Ruinous Path");
    expect(all().length).toBe(1); // no land to awaken yet
    const land = b.play("Mountain");
    expect(all().length).toBe(2);
    expect(perform(b.game, 0, { ...all().find((a) => a.alternativeCost < 0)!, targets: [[angel.id]] })).toBe(true);
    resolveAll(b);
    expect([b.game.battlefield.includes(angel.id), size(b, land)]).toEqual([false, [null, null]]);
  });

  it("Ruinous Path: for its awaken cost, the land is a 0/0 Elemental with haste and four counters, and still a land", () => {
    const b = mainPhase();
    const angel = b.play("Serra Angel", 1);
    const land = b.play("Mountain");
    const { card, all } = ways(b, "Ruinous Path");
    expect(perform(b.game, 0, { ...all().find((a) => a.alternativeCost >= 0)!, targets: [[angel.id], [land.id]] })).toBe(true);
    resolveAll(b);
    expect(b.game.battlefield.includes(angel.id)).toBe(false);
    expect(size(b, land)).toEqual([4, 4]);
    const now = b.chars(land);
    expect(now.typeLine.types).toBe(CardType.LAND | CardType.CREATURE);
    expect([[...now.typeLine.subtypes].sort(), hasKeyword(now, "haste")]).toEqual([["Elemental", "Mountain"], true]);
    expect(card.zone).toBe(Zone.HAND); // the hand object is history
  });
});

/** "You may pay [cost] rather than pay the mana cost for spells you cast" (CR 118.9). */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addCounters } from "../../src/rules/cr100_game_concepts/actions";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import { setAgent } from "./agent_util";
import { mainPhase, names, resolveAll } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./other_prices_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

/** The ways to cast it with no mana but that of these lands. */
const ways = (b: RealBoard, obj: GameObject, ...lands: string[]) => {
  for (const land of lands) b.play(land, 0);
  player(b.game, 0).manaPool.buckets.clear();
  b.game.priorityPlayer = 0;
  setAgent(b.game, 0, {});
  return legalActions(b.game, 0).filter((a) => a.kind === ActionKind.CAST_SPELL && a.source === obj.id);
};

describe("another price for the spells you cast", () => {
  it("once each turn, for a spell cheap enough (As Foretold)", () => {
    const b = mainPhase();
    const foretold = b.play("As Foretold", 0);
    const [bears, giant, second] = [b.hand("Grizzly Bears", 0), b.hand("Hill Giant", 0), b.hand("Grizzly Bears", 0)];
    addCounters(b.game, foretold, "time", 2);
    expect([ways(b, bears).length, ways(b, giant).length]).toEqual([1, 0]);
    expect(perform(b.game, 0, ways(b, bears)[0]!)).toBe(true);
    resolveAll(b);
    expect([names(b, b.game.battlefield).includes("Grizzly Bears"), ways(b, second).length]).toEqual([true, 0]);
  });

  it("any number of times, for Zombies (Rooftop Storm)", () => {
    const b = mainPhase();
    b.play("Rooftop Storm", 0);
    const giant = b.hand("Hill Giant", 0);
    for (let i = 0; i < 2; i += 1) {
      const zombie = b.hand("Gravedigger", 0);
      expect(perform(b.game, 0, ways(b, zombie)[0]!)).toBe(true);
      resolveAll(b);
    }
    expect([names(b, b.game.battlefield).filter((n) => n === "Gravedigger").length, ways(b, giant).length]).toEqual([2, 0]);
  });

  it("five mana of five colors, whatever it costs (Fist of Suns)", () => {
    const b = mainPhase();
    b.play("Fist of Suns", 0);
    const leviathan = b.hand("Inkwell Leviathan", 0); // {7}{U}{U}
    expect(ways(b, leviathan, "Plains", "Island", "Swamp", "Mountain").length).toBe(0);
    const [way] = ways(b, leviathan, "Forest");
    expect(perform(b.game, 0, way!)).toBe(true);
    resolveAll(b);
    expect(names(b, b.game.battlefield)).toContain("Inkwell Leviathan");
  });

  it("colorless spells only (Darksteel Monolith), and energy (Nissa, Worldsoul Speaker)", () => {
    const b = mainPhase();
    b.play("Darksteel Monolith", 0);
    expect([ways(b, b.hand("Stone Golem", 0)).length, ways(b, b.hand("Hill Giant", 0)).length]).toEqual([1, 0]);
    const c = mainPhase();
    c.play("Nissa, Worldsoul Speaker", 0);
    const [giant, bolt] = [c.hand("Hill Giant", 0), c.hand("Concentrate", 0)];
    player(c.game, 0).energy = 8;
    expect([ways(c, giant).length, ways(c, bolt).length]).toEqual([1, 0]);
    expect(perform(c.game, 0, ways(c, giant)[0]!)).toBe(true);
    expect(player(c.game, 0).energy).toBe(0);
  });
});

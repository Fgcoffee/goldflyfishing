// maximum-hand-size-change (CR 402.2, 514.1), additional-land-plays (CR
// 305.2), mana-doesnt-empty (CR 500.5), on real cards: Minamo Scrollkeeper,
// Ghirapur Orrery, Upwelling, Ashling, Flame Dancer.
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { addMana, clearPool, manaKind, poolTotal } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent } from "../../src/rules/cr100_game_concepts/priority";
import { discardToHandSize } from "../../src/rules/cr500_turn_structure/turn";
import { IMPLEMENTED_DUMMIES, manaKeptAtStepEnd, maximumHandSize } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { ExtraBoard } from "./extra_cards";
import { RealBoard } from "./real_cards";

describe("maximum-hand-size-change: Minamo Scrollkeeper", () => {
  it("its controller's maximum hand size is 8, the opponent's still 7; cleanup discards down to 8", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    b.play("Minamo Scrollkeeper", 0);
    expect([maximumHandSize(b.game, 0, 7), maximumHandSize(b.game, 1, 7)]).toEqual([8, 7]);
    for (let i = 0; i < 10; i += 1) b.hand("Forest", 0);
    b.game.phase = Phase.ENDING;
    b.game.step = Step.CLEANUP;
    discardToHandSize(b.game); // CR 514.1
    expect(player(b.game, 0).hand).toHaveLength(8);
    expect(IMPLEMENTED_DUMMIES.has("maximum-hand-size-change")).toBe(true);
  });

  it("a set size and a change apply in timestamp order (CR 613.11)", () => {
    const setFirst = new ExtraBoard();
    setFirst.play("Null Profusion", 0);
    setFirst.play("Minamo Scrollkeeper", 0);
    expect(maximumHandSize(setFirst.game, 0, 7)).toBe(3);
    const changeFirst = new ExtraBoard();
    changeFirst.play("Minamo Scrollkeeper", 0);
    changeFirst.play("Null Profusion", 0);
    expect(maximumHandSize(changeFirst.game, 0, 7)).toBe(2);
  });
});

describe("additional-land-plays: Ghirapur Orrery", () => {
  it("a second land may be played this turn", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    b.play("Ghirapur Orrery", 1);
    b.hand("Forest", 0);
    player(b.game, 0).landsPlayed = 1;
    expect(legalActions(b.game, 0).some((a) => a.kind === ActionKind.PLAY_LAND)).toBe(true);
    player(b.game, 0).landsPlayed = 2;
    expect(legalActions(b.game, 0).some((a) => a.kind === ActionKind.PLAY_LAND)).toBe(false);
    expect(IMPLEMENTED_DUMMIES.has("additional-land-plays")).toBe(true);
  });
});

describe("mana-doesnt-empty: Upwelling, Ashling", () => {
  it("Upwelling keeps all mana; Ashling keeps red only", () => {
    const b = new RealBoard();
    b.play("Upwelling", 1);
    const pool = player(b.game, 0).manaPool;
    addMana(pool, manaKind(Color.GREEN), 2);
    clearPool(pool, false, false, manaKeptAtStepEnd(b.game, 0));
    expect(poolTotal(pool)).toBe(2);
    const c = new RealBoard();
    c.play("Ashling, Flame Dancer", 0);
    const pool2 = player(c.game, 0).manaPool;
    addMana(pool2, manaKind(Color.RED), 1);
    addMana(pool2, manaKind(Color.GREEN), 1);
    clearPool(pool2, false, false, manaKeptAtStepEnd(c.game, 0));
    expect(poolTotal(pool2)).toBe(1);
    expect(IMPLEMENTED_DUMMIES.has("mana-doesnt-empty")).toBe(true);
  });
});

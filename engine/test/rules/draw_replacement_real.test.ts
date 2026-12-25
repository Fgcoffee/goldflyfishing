// draw-more-instead, draw-replacement (CR 121.6, 614.11) on real cards:
// Alhammarret's Archive, Laboratory Maniac, Notion Thief, Phial of Galadriel.
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, drawStepStartKey, player } from "../../src/kernel/game";
import { draw } from "../../src/rules/cr100_game_concepts/actions";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { RealBoard, realCard } from "./real_cards";

function library(b: RealBoard, who: number, n: number): void {
  for (let i = 0; i < n; i += 1) createObject(b.game, realCard("Forest"), who, Zone.LIBRARY);
}

describe("draw-more-instead: Alhammarret's Archive", () => {
  it("outside the draw step one draw becomes two; two Archives make four (CR 614.5)", () => {
    const b = new RealBoard();
    library(b, 0, 10);
    b.play("Alhammarret's Archive", 0);
    expect(draw(b.game, 0, 1)).toHaveLength(2);
    b.play("Alhammarret's Archive", 0);
    expect(draw(b.game, 0, 1)).toHaveLength(4);
    expect(IMPLEMENTED_DUMMIES.has("draw-more-instead")).toBe(true);
  });
  it("the first card in its controller's own draw step is not replaced; the second is", () => {
    const b = new RealBoard();
    library(b, 0, 10);
    b.play("Alhammarret's Archive", 0);
    b.game.activePlayer = 0;
    b.game.phase = Phase.BEGINNING;
    b.game.step = Step.DRAW;
    b.game.turnHistory.set(drawStepStartKey(0), 0);
    expect(draw(b.game, 0, 1)).toHaveLength(1);
    expect(draw(b.game, 0, 1)).toHaveLength(2);
  });
  it("an opponent's draws are not doubled", () => {
    const b = new RealBoard();
    library(b, 1, 5);
    b.play("Alhammarret's Archive", 0);
    expect(draw(b.game, 1, 1)).toHaveLength(1);
  });
});

describe("draw-replacement: Laboratory Maniac", () => {
  it("drawing from an empty library wins instead (CR 121.6a); with cards left it is a normal draw", () => {
    const b = new RealBoard();
    b.play("Laboratory Maniac", 0);
    library(b, 0, 1);
    expect(draw(b.game, 0, 1)).toHaveLength(1);
    expect(player(b.game, 0).hasWon).toBe(false);
    draw(b.game, 0, 1);
    expect(player(b.game, 0).hasWon).toBe(true);
    expect(player(b.game, 0).attemptedDrawFromEmptyLibrary).toBe(false);
  });
});

describe("draw-replacement: Notion Thief", () => {
  it("an opponent's extra draw goes to Notion Thief's controller; their first draw-step card does not", () => {
    const b = new RealBoard();
    library(b, 0, 5);
    library(b, 1, 5);
    b.play("Notion Thief", 0);
    b.game.activePlayer = 1;
    b.game.phase = Phase.BEGINNING;
    b.game.step = Step.DRAW;
    b.game.turnHistory.set(drawStepStartKey(1), 0);
    expect(draw(b.game, 1, 1)).toHaveLength(1);
    const before = player(b.game, 0).hand.length;
    expect(draw(b.game, 1, 2)).toHaveLength(0);
    expect(player(b.game, 0).hand.length).toBe(before + 2);
    // Its controller's own draws are untouched.
    expect(draw(b.game, 0, 1)).toHaveLength(1);
    expect(IMPLEMENTED_DUMMIES.has("draw-replacement")).toBe(true);
  });
});

describe("draw-more-instead: Phial of Galadriel", () => {
  it("only with an empty hand", () => {
    const b = new RealBoard();
    library(b, 0, 10);
    b.play("Phial of Galadriel", 0);
    expect(draw(b.game, 0, 1)).toHaveLength(2);
    expect(draw(b.game, 0, 1)).toHaveLength(1);
  });
});

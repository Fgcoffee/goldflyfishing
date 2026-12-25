// draw-more-instead, draw-replacement (CR 121.6, 614.11) on real cards:
// Alhammarret's Archive, Laboratory Maniac, Notion Thief, Phial of Galadriel.
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, drawStepStartKey, player } from "../../src/kernel/game";
import { draw } from "../../src/rules/cr100_game_concepts/actions";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { PassingAgent } from "../../src/rules/cr100_game_concepts/priority";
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

describe("draw replacements: CR 616.1 and 614.5", () => {
  it("two replacements on one draw: the player who would draw chooses which applies (Laboratory Maniac, Living Conundrum)", () => {
    for (const pick of ["Laboratory Maniac", "Living Conundrum"]) {
      const b = new RealBoard();
      const maniac = b.play("Laboratory Maniac", 0);
      const conundrum = b.play("Living Conundrum", 0);
      const want = pick === "Laboratory Maniac" ? maniac.id : conundrum.id;
      const agent = Object.assign(new PassingAgent(), { orderDrawReplacements: (_g: unknown, _p: number, sources: number[]) => (sources.includes(want) ? want : null) });
      b.game.agents.set(0, agent);
      draw(b.game, 0, 1);
      // Maniac: a win. Conundrum: the draw is skipped, so Maniac has no draw left to replace.
      expect(player(b.game, 0).hasWon).toBe(pick === "Laboratory Maniac");
      expect(player(b.game, 0).attemptedDrawFromEmptyLibrary).toBe(false);
    }
  });
  it("one Archive replaces a draw once: the two cards it draws are not doubled again (CR 614.5)", () => {
    const b = new RealBoard();
    library(b, 0, 10);
    b.play("Alhammarret's Archive", 0);
    expect(draw(b.game, 0, 1)).toHaveLength(2);
    expect(draw(b.game, 0, 3)).toHaveLength(6);
  });
});

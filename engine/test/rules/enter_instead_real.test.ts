// stated-replacement-effect, "If this would enter, [pay] instead. If you do,
// put this onto the battlefield. If you don't, put it into its owner's
// graveyard." (CR 614.1a, 614.12), on real cards: Mox Diamond, Lotus Vale,
// Heart of Yavimaya.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Phase, Step } from "../../src/kernel/enums";
import { permanents, player } from "../../src/kernel/game";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function board(): RealBoard {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}
function act(b: RealBoard, kind: number, id: number): void {
  const a = legalActions(b.game, 0).find((x) => x.kind === kind && x.source === id)!;
  expect(a).toBeDefined();
  expect(perform(b.game, 0, a)).toBe(true);
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}

describe("stated-replacement-effect: enter instead", () => {
  it("Mox Diamond: a land card is discarded and it enters", () => {
    const b = board();
    const mox = b.hand("Mox Diamond", 0);
    b.hand("Forest", 0);
    act(b, ActionKind.CAST_SPELL, mox.id);
    expect(b.game.players[0]!.hand).toHaveLength(0);
    expect(player(b.game, 0).graveyard).toHaveLength(1);
    expect(b.game.players[0] && permanents(b.game).some((o) => b.chars(o).name === "Mox Diamond")).toBe(true);
    expect(IMPLEMENTED_DUMMIES.has("stated-replacement-effect")).toBe(true);
  });
  it("Mox Diamond with no land card in hand goes to the graveyard", () => {
    const b = board();
    const mox = b.hand("Mox Diamond", 0);
    act(b, ActionKind.CAST_SPELL, mox.id);
    expect(permanents(b.game).some((o) => b.chars(o).name === "Mox Diamond")).toBe(false);
    expect(player(b.game, 0).graveyard.map((i) => b.chars(b.game.objects.get(i)!).name)).toEqual(["Mox Diamond"]);
  });
  it("Lotus Vale: two untapped lands are sacrificed; with one, it goes to the graveyard and the land play is used", () => {
    const b = board();
    const f1 = b.play("Forest", 0);
    const f2 = b.play("Forest", 0);
    const vale = b.hand("Lotus Vale", 0);
    act(b, ActionKind.PLAY_LAND, vale.id);
    void f1; void f2;
    expect(permanents(b.game).filter((o) => b.chars(o).name === "Forest")).toHaveLength(0);
    expect(player(b.game, 0).graveyard).toHaveLength(2);
    expect(permanents(b.game).some((o) => b.chars(o).name === "Lotus Vale")).toBe(true);
    const c = board();
    const lone = c.play("Forest", 0);
    const vale2 = c.hand("Lotus Vale", 0);
    act(c, ActionKind.PLAY_LAND, vale2.id);
    expect(permanents(c.game).map((o) => o.id)).toContain(lone.id);
    expect(permanents(c.game).some((o) => c.chars(o).name === "Lotus Vale")).toBe(false);
    expect(player(c.game, 0).landsPlayed).toBe(1);
  });
  it("Heart of Yavimaya needs a Forest: a Plains won't do", () => {
    const b = board();
    const plains = b.play("Plains", 0);
    const heart = b.hand("Heart of Yavimaya", 0);
    act(b, ActionKind.PLAY_LAND, heart.id);
    expect(permanents(b.game).map((o) => o.id)).toContain(plains.id);
    expect(permanents(b.game).some((o) => b.chars(o).name === "Heart of Yavimaya")).toBe(false);
  });
});

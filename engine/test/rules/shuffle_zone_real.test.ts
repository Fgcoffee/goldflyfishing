// "Shuffle your graveyard into your library" with an empty graveyard still
// shuffles (CR 701.24a; the Elixir of Immortality ruling), on a real card:
// Feldon's Cane ("{T}, Exile this artifact: Shuffle your graveyard into your
// library."). Only the controller's library; the opponent's isn't touched.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { createObject } from "../../src/kernel/game";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { realCard, RealBoard } from "./real_cards";

describe("MOVE_ZONE shuffle: Feldon's Cane", () => {
  it("an empty graveyard: its controller's library is still shuffled, and only theirs", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    for (const pid of [0, 1]) for (let i = 0; i < 5; i += 1) createObject(b.game, realCard("Forest"), pid, Zone.LIBRARY);
    const shuffled: number[] = [];
    b.game.observer = (_g, e) => {
      if (e.kind === EventKind.SHUFFLED) shuffled.push(e.player);
    };
    const cane = b.play("Feldon's Cane", 0);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === cane.id)!;
    expect(perform(b.game, 0, act)).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    expect(shuffled).toEqual([0]);
  });
});

// A player's own number for each player an effect acts on (CR 107.1a for the
// rounding): "Each opponent loses half their life, rounded up" (Quietus Spike
// and ~23 cards) gives each opponent their own half; "for each poison counter
// that player has" likewise. Before, the largest over all of them was used.
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import type { Effect } from "../../src/ir";
import { ir } from "../../src/rules/ir_read";
import { player } from "../../src/kernel/game";
import { execute, newResolution } from "../../src/rules/cr600_spells_and_abilities/resolve";
import { RealBoard } from "./real_cards";

const EACH_OPPONENT = { $: "PlayerFilter", scope: ir("PlayerScope.EACH_OPPONENT") };

describe("per-player values (playerValue bound to each affected player)", () => {
  it("each opponent loses half their own life, rounded up", () => {
    const b = new RealBoard(3);
    b.game.activePlayer = 0;
    player(b.game, 1).life = 20;
    player(b.game, 2).life = 7;
    const effect = {
      $: "Effect",
      kind: ir("EffectKind.LOSE_LIFE"),
      players: EACH_OPPONENT,
      amount: { $: "Value", kind: ir("ValueKind.HALF_ROUNDED_UP"), operands: [{ $: "Value", kind: ir("ValueKind.LIFE_TOTAL"), players: EACH_OPPONENT }] },
      text: "each opponent loses half their life, rounded up",
    } as unknown as Effect;
    execute(newResolution(b.game, 0, 0), [effect]);
    expect([player(b.game, 1).life, player(b.game, 2).life]).toEqual([10, 3]);
  });
});

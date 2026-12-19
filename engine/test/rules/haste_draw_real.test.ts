// activate-as-though-haste and draw-count-limit, on real cards:
// - Shang-Chi ("You may activate abilities of creatures you control as
//   though those creatures had haste."), CR 302.6 / 702.10b; and the haste
//   case itself (a creature with haste may use {T} the turn it arrives);
// - Leovold ("Each opponent can't draw more than one card each turn.") and
//   Spirit of the Labyrinth ("Each player ..."), CR 101.2.
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player } from "../../src/kernel/game";
import { draw } from "../../src/rules/cr100_game_concepts/actions";
import { ActionKind, PassingAgent } from "../../src/rules/cr100_game_concepts/priority";
import { tapSick } from "../../src/rules/cr600_spells_and_abilities/paying";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, RealBoard } from "./real_cards";

describe("activate-as-though-haste: Shang-Chi", () => {
  it("a summoning-sick Prodigal Sorcerer can use {T} with Shang-Chi, not without", () => {
    for (const shang of [false, true]) {
      const b = new RealBoard();
      b.game.activePlayer = 0;
      b.game.phase = Phase.PRECOMBAT_MAIN;
      b.game.step = Step.MAIN;
      for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
      if (shang) b.play("Shang-Chi, Master of Kung Fu", 0);
      const tim = b.play("Prodigal Sorcerer", 0);
      tim.summoningSick = true;
      b.game.epoch += 1;
      expect(legalActions(b.game, 0).some((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === tim.id)).toBe(shang);
    }
    expect(IMPLEMENTED_DUMMIES.has("activate-as-though-haste")).toBe(true);
  });
  it("CR 302.6: a creature with haste isn't held back by summoning sickness (Goblin Guide)", () => {
    const b = new RealBoard();
    const guide = b.play("Goblin Guide", 0);
    guide.summoningSick = true;
    const tim = b.play("Prodigal Sorcerer", 0);
    tim.summoningSick = true;
    b.game.epoch += 1;
    expect([tapSick(b.game, guide), tapSick(b.game, tim)]).toEqual([false, true]);
  });
});

describe("draw-count-limit: Leovold, Spirit of the Labyrinth", () => {
  function draws(card: string, who: number): number {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.play(card, 1);
    for (const pid of [0, 1]) for (let i = 0; i < 5; i += 1) createObject(b.game, realCard("Forest"), pid, Zone.LIBRARY);
    b.game.epoch += 1;
    draw(b.game, who, 3);
    return player(b.game, who).hand.length;
  }
  it("Leovold: its controller's opponent draws only one a turn; its controller isn't limited", () => {
    expect([draws("Leovold, Emissary of Trest", 0), draws("Leovold, Emissary of Trest", 1)]).toEqual([1, 3]);
    expect(IMPLEMENTED_DUMMIES.has("draw-count-limit")).toBe(true);
  });
  it("Spirit of the Labyrinth: every player", () => {
    expect([draws("Spirit of the Labyrinth", 0), draws("Spirit of the Labyrinth", 1)]).toEqual([1, 1]);
  });
});

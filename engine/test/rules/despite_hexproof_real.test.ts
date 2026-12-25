/** "... as though they didn't have hexproof" (CR 609.4, 702.11e), and ward abilities that don't trigger. */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { playerShieldedFrom } from "../../src/rules/cr100_game_concepts/protection";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { expireAtCleanup } from "../../src/rules/cr600_spells_and_abilities/durations";
import { hasProtectionFrom } from "../../src/rules/cr600_spells_and_abilities/targeting";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { setAgent } from "./agent_util";
import CARDS from "./despite_hexproof_cards.json";
import { addRealDocuments, RealBoard } from "./real_cards";

addRealDocuments(CARDS as unknown as CardDocument[]);

function board(): RealBoard {
  const b = new RealBoard(3);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  return b;
}
const canTarget = (b: RealBoard, target: GameObject, spell: GameObject): boolean => !hasProtectionFrom(b.game, target, spell);

describe("as though it didn't have hexproof", () => {
  it("Glaring Spotlight: your spells, their creatures, \"hexproof from\" too (CR 702.11e)", () => {
    const b = board();
    const mine = b.hand("Doom Blade", 0);
    const theirs = b.hand("Doom Blade", 2);
    const bogle = b.play("Slippery Bogle", 1);
    const knight = b.play("Knight of Grace", 1);
    expect([bogle, knight].map((o) => canTarget(b, o, mine))).toEqual([false, false]);
    b.play("Glaring Spotlight");
    expect([bogle, knight].map((o) => canTarget(b, o, mine))).toEqual([true, true]);
    // An opponent's spells aren't helped, and your own creature keeps hexproof against them.
    expect([bogle, knight, b.play("Slippery Bogle", 0)].map((o) => canTarget(b, o, theirs))).toEqual([false, false, false]);
  });

  it("Kaya, Bane of the Dead: opponents with hexproof too, only for her controller", () => {
    const b = board();
    b.play("Leyline of Sanctity", 1);
    const bolts = [0, 2].map((who) => b.hand("Lightning Bolt", who));
    const shielded = (): boolean[] => [0, 2].map((who) => playerShieldedFrom(b.game, 1, bolts[who === 0 ? 0 : 1]!, who));
    expect(shielded()).toEqual([true, true]);
    b.play("Kaya, Bane of the Dead");
    expect(shielded()).toEqual([false, true]);
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
    setAgent(b.game, 0, { chooseTargets: () => [playerTarget(1)] });
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === bolts[0]!.id)!;
    expect(perform(b.game, 0, { ...act, targets: [[playerTarget(1)]] })).toBe(true);
    const life = player(b.game, 1).life;
    resolveTop(b.game);
    expect(player(b.game, 1).life - life).toBe(-3);
  });

  it("Detection Tower: until end of turn, players and creatures", () => {
    const b = board();
    b.play("Leyline of Sanctity", 1);
    const bogle = b.play("Slippery Bogle", 1);
    const tower = b.play("Detection Tower");
    const bolt = b.hand("Lightning Bolt", 0);
    const seen = (): boolean[] => [canTarget(b, bogle, bolt), !playerShieldedFrom(b.game, 1, bolt, 0)];
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
    const act = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === tower.id);
    expect(act.length).toBeGreaterThan(0);
    expect(perform(b.game, 0, act.at(-1)!)).toBe(true);
    expect(seen()).toEqual([false, false]);
    settle(b.game);
    while (b.game.stack.length > 0) resolveTop(b.game);
    expect(seen()).toEqual([true, true]);
    expireAtCleanup(b.game);
    expect(seen()).toEqual([false, false]);
  });

  it("Nowhere to Run: anyone's spells, and ward doesn't trigger", () => {
    for (const there of [false, true]) {
      const b = board();
      if (there) b.play("Nowhere to Run");
      const aerialist = b.play("Waterfall Aerialist", 1);
      const bogle = b.play("Slippery Bogle", 1);
      expect([0, 2].map((who) => canTarget(b, bogle, b.hand("Doom Blade", who)))).toEqual([there, there]);
      const shock = b.hand("Shock", 0);
      addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
      const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === shock.id)!;
      expect(perform(b.game, 0, { ...act, targets: [[aerialist.id]] })).toBe(true);
      settle(b.game);
      expect(b.game.stack).toHaveLength(there ? 1 : 2);
    }
  });
});

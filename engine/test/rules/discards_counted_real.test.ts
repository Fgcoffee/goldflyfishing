// discards-counted-cards (CR 701.9, 101.4) on real cards: Windfall, Dark Deal.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player } from "../../src/kernel/game";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES, understoodWording } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard, realCard } from "./real_cards";

function cast(name: string, colour: Color, hands: [number, number]): RealBoard {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  for (const who of [0, 1]) for (let i = 0; i < 10; i += 1) createObject(b.game, realCard("Forest"), who, Zone.LIBRARY);
  for (let i = 0; i < hands[0]; i += 1) b.hand("Forest", 0);
  for (let i = 0; i < hands[1]; i += 1) b.hand("Forest", 1);
  const spell = b.hand(name, 0);
  addMana(player(b.game, 0).manaPool, manaKind(colour), 1);
  addMana(player(b.game, 0).manaPool, manaKind(colour), 2);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === spell.id)!;
  expect(act).toBeDefined();
  expect(perform(b.game, 0, act)).toBe(true);
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
  return b;
}

describe("discards-counted-cards", () => {
  it("Windfall: both discard their hands, each draws the greatest number discarded (5)", () => {
    const b = cast("Windfall", Color.BLUE, [2, 5]);
    expect(player(b.game, 0).hand).toHaveLength(5);
    expect(player(b.game, 1).hand).toHaveLength(5);
    expect(player(b.game, 1).graveyard).toHaveLength(5);
    expect(IMPLEMENTED_DUMMIES.has("discards-counted-cards")).toBe(true);
  });
  it("Dark Deal: each draws one fewer than they discarded; an empty hand draws none", () => {
    const b = cast("Dark Deal", Color.BLACK, [0, 4]);
    expect(player(b.game, 0).hand).toHaveLength(0);
    expect(player(b.game, 1).hand).toHaveLength(3);
  });
  it("other wordings stay off: Awaken the Erstwhile, Forget", () => {
    expect(understoodWording("discards-counted-cards", "Each player discards all the cards in their hand, then creates that many 2/2 black Zombie creature tokens.")).toBe(false);
    expect(understoodWording("discards-counted-cards", "Target player discards two cards, then draws as many cards as they discarded this way.")).toBe(false);
  });
});

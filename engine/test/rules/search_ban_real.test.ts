// players-cant-search-libraries (CR 101.2-3), on real cards: Mindlock Orb
// ("Players can't search libraries.") and Shadow of Doubt ("Players can't
// search libraries this turn. Draw a card."). Evolving Wilds then finds
// nothing.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player } from "../../src/kernel/game";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, RealBoard } from "./real_cards";

function board(): RealBoard {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  for (let i = 0; i < 3; i += 1) createObject(b.game, realCard("Forest"), 0, Zone.LIBRARY);
  b.game.epoch += 1;
  return b;
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
function crackWilds(b: RealBoard): number {
  const wilds = b.play("Evolving Wilds", 0);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === wilds.id)!;
  expect(perform(b.game, 0, act)).toBe(true);
  resolveAll(b);
  return player(b.game, 0).library.length;
}

describe("players-cant-search-libraries", () => {
  it("Mindlock Orb: Evolving Wilds finds nothing; without it, a Forest", () => {
    const withOrb = board();
    withOrb.play("Mindlock Orb", 1);
    expect(crackWilds(withOrb)).toBe(3);
    expect(crackWilds(board())).toBe(2);
    expect(IMPLEMENTED_DUMMIES.has("players-cant-search-libraries")).toBe(true);
  });
  it("Shadow of Doubt: no searching for the rest of the turn", () => {
    const b = board();
    const spell = b.hand("Shadow of Doubt", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLACK), 1);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === spell.id)!;
    expect(perform(b.game, 0, act)).toBe(true);
    resolveAll(b);
    const afterDraw = player(b.game, 0).library.length;
    expect(crackWilds(b)).toBe(afterDraw);
  });
});

// keyword-partner-with (rules/dummies.ts), on real cards: Alphinaud
// Leveilleur ("Partner with Alisaie Leveilleur"). As it enters, its
// controller searches their library for Alisaie and puts her into their hand
// (CR 702.124j).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, RealBoard } from "./real_cards";

function now(game: Game, o: GameObject): GameObject {
  while (o.supersededBy && game.objects.has(o.supersededBy)) o = game.objects.get(o.supersededBy)!;
  return o;
}

describe("partner with: Alphinaud Leveilleur", () => {
  it("enters: Alisaie Leveilleur comes from the library to the hand", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    for (let i = 0; i < 5; i += 1) createObject(b.game, realCard("Island"), 0, Zone.LIBRARY);
    const alisaie = createObject(b.game, realCard("Alisaie Leveilleur"), 0, Zone.LIBRARY);
    const alphinaud = b.hand("Alphinaud Leveilleur", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 3);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === alphinaud.id)!;
    expect(perform(b.game, 0, act)).toBe(true);
    settle(b.game);
    for (let i = 0; i < 10 && b.game.stack.length > 0; i += 1) {
      resolveTop(b.game);
      settle(b.game);
    }
    expect(now(b.game, alisaie).zone).toBe(Zone.HAND);
    expect(player(b.game, 0).library).toHaveLength(5);
    expect(IMPLEMENTED_DUMMIES.has("keyword-partner-with")).toBe(true);
  });
});

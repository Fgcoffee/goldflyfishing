// exiled-name-cant-be-cast (CR 601.3, names from the linked exiled card, CR
// 607.2a), on a real card: Ixalan's Binding ("Your opponents can't cast
// spells with the same name as the exiled card.").
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player } from "../../src/kernel/game";
import { recordLink } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent } from "../../src/rules/cr100_game_concepts/priority";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, RealBoard } from "./real_cards";

describe("exiled-name-cant-be-cast: Ixalan's Binding", () => {
  it("with a Lightning Bolt exiled by it, its controller's opponent can't cast Lightning Bolt; its controller can", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    const binding = b.play("Ixalan's Binding", 1);
    const exiled = createObject(b.game, realCard("Lightning Bolt"), 0, Zone.EXILE);
    const mine = b.hand("Lightning Bolt", 0);
    const theirs = b.hand("Lightning Bolt", 1);
    for (const p of [0, 1]) addMana(player(b.game, p).manaPool, manaKind(Color.RED), 1);
    const castable = (pid: number, card: { id: number }) => legalActions(b.game, pid).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
    expect(castable(0, mine)).toBe(true);
    recordLink(b.game, binding.id, exiled.id);
    b.game.epoch += 1;
    expect([castable(0, mine), castable(1, theirs)]).toEqual([false, true]);
    expect(IMPLEMENTED_DUMMIES.has("exiled-name-cant-be-cast")).toBe(true);
  });
});

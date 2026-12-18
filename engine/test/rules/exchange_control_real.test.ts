// Exchange of control (CR 701.12), now read by the parser for Switcheroo
// ("Exchange control of two target creatures."): the two swap controllers.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

describe("exchange of control: Switcheroo", () => {
  it("my Grizzly Bears and their Llanowar Elves swap controllers", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    const mine = b.play("Grizzly Bears", 0);
    const theirs = b.play("Llanowar Elves", 1);
    const spell = b.hand("Switcheroo", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 4);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === spell.id)!;
    expect(act).toBeDefined();
    expect(perform(b.game, 0, { ...act, targets: [[mine.id, theirs.id]] })).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    b.game.epoch += 1;
    characteristicsOf(b.game, mine);
    characteristicsOf(b.game, theirs);
    expect([mine.controller, theirs.controller]).toEqual([1, 0]);
  });
});

// next-time-this-turn (CR 609.7a, 615.8, 615.9), on a real card: Circle of
// Protection: Red ("{1}: The next time a red source of your choice would deal
// damage to you this turn, prevent that damage."). In response to a Lightning
// Bolt, the Circle chooses the Bolt and prevents it; a second Bolt hits.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { playerTarget } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES, nextTimeShieldOf, unbuiltPlaceholders } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function bolt(b: RealBoard): void {
  const card = b.hand("Lightning Bolt", 1);
  addMana(player(b.game, 1).manaPool, manaKind(Color.RED), 1);
  const act = legalActions(b.game, 1).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(perform(b.game, 1, { ...act, targets: [[playerTarget(0)]] })).toBe(true);
  settle(b.game);
}
function resolveAll(b: RealBoard): void {
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}

describe("next-time-this-turn: Circle of Protection: Red", () => {
  it("prevents the next damage from the chosen red source, once", () => {
    const b = new RealBoard();
    b.game.activePlayer = 1;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    const circle = b.play("Circle of Protection: Red", 0);
    const life = player(b.game, 0).life;
    bolt(b);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 1);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === circle.id)!;
    expect(perform(b.game, 0, act)).toBe(true);
    settle(b.game);
    resolveAll(b);
    expect(player(b.game, 0).life).toBe(life);
    bolt(b);
    resolveAll(b);
    expect(player(b.game, 0).life).toBe(life - 3);
    expect(IMPLEMENTED_DUMMIES.has("next-time-this-turn")).toBe(true);
  });
  it("reads the colour words; other wordings stay inactive", () => {
    expect(nextTimeShieldOf("The next time a black or red source of your choice would deal damage to you this turn, prevent that damage.")).toEqual({ colors: Color.BLACK | Color.RED, types: 0 });
    expect(nextTimeShieldOf("The next time a source of your choice would deal damage to any target this turn, prevent that damage.")).toBeNull();
    const redirect = { $: "Ability", kind: 1, effects: [{ $: "Effect", kind: 998, rule: "next-time-this-turn", text: "The next time a source of your choice would deal damage to you this turn, that damage is dealt to this creature instead." }] };
    expect(unbuiltPlaceholders(redirect as never)).toEqual(["next-time-this-turn"]);
  });
});

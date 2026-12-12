// keyword-ripple (CR 702.60a), on a real card: Surging Flame ("Surging Flame
// deals 2 damage to any target. Ripple 4"). With another Surging Flame among
// the top four, it is cast free too: 4 damage; the rest go to the bottom.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player } from "../../src/kernel/game";
import { playerTarget } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, RealBoard } from "./real_cards";

function run(libraryNames: string[]): [RealBoard, number] {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  // The free copy's target, as a player would choose it: the opponent.
  b.game.agents.set(0, Object.assign(new PassingAgent(), { chooseTargets: () => [[playerTarget(1)]] }));
  for (const name of libraryNames) createObject(b.game, realCard(name), 0, Zone.LIBRARY);
  b.game.epoch += 1;
  const life = player(b.game, 1).life;
  const flame = b.hand("Surging Flame", 0);
  addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
  addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 1);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === flame.id)!;
  expect(perform(b.game, 0, { ...act, targets: [[playerTarget(1)]] })).toBe(true);
  settle(b.game);
  for (let guard = 0; b.game.stack.length > 0 && guard < 30; guard += 1) {
    resolveTop(b.game);
    settle(b.game);
  }
  return [b, life];
}

describe("ripple: Surging Flame", () => {
  it("a second Surging Flame in the top four is cast free; the others go to the bottom", () => {
    const [b, life] = run(["Forest", "Surging Flame", "Grizzly Bears", "Forest", "Lightning Bolt"]);
    expect(player(b.game, 1).life).toBe(life - 4);
    const names = (ids: readonly number[]) => ids.map((id) => b.chars(b.game.objects.get(id)!).name);
    expect(names(player(b.game, 0).graveyard).filter((n) => n === "Surging Flame")).toHaveLength(2);
    expect(names(player(b.game, 0).library)).toHaveLength(4);
    expect(IMPLEMENTED_DUMMIES.has("keyword-ripple")).toBe(true);
  });
  it("no match in the top four: only the one spell, and the top four go to the bottom", () => {
    const [b, life] = run(["Forest", "Grizzly Bears", "Forest", "Llanowar Elves", "Lightning Bolt"]);
    expect(player(b.game, 1).life).toBe(life - 2);
    const top = b.chars(b.game.objects.get(player(b.game, 0).library[0]!)!).name;
    expect(top).toBe("Lightning Bolt");
  });
});

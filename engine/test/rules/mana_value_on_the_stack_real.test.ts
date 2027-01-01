/** {X} in a mana cost counts as the number chosen for it while the spell is on the stack, and as 0 anywhere else (CR 202.3e). */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { player } from "../../src/kernel/game";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { charsManaValue } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { legalActions } from "../../src/rules/legality";
import { aim, mainPhase, mana, onBoard, resolveAll } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./mana_value_on_the_stack_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

/** Casts it with this X; the spell on the stack. */
function castX(b: RealBoard, name: string, x: number): number {
  const card = b.hand(name);
  mana(b);
  b.game.priorityPlayer = 0;
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(perform(b.game, 0, { ...act, xValue: x })).toBe(true);
  return b.game.stack.find((id) => b.chars(b.game.objects.get(id)!).name === name)!;
}

describe("X on the stack (CR 202.3e)", () => {
  it("a Walking Ballista cast with X = 3 has mana value 6, and 0 once it's there", () => {
    const b = mainPhase();
    const spell = castX(b, "Walking Ballista", 3);
    expect(charsManaValue(b.chars(b.game.objects.get(spell)!))).toBe(6);
    resolveAll(b);
    expect(charsManaValue(b.chars(onBoard(b, "Walking Ballista")!))).toBe(0);
  });
  it("Up the Beanstalk sees a spell with mana value 6, and none in one cast for 2", () => {
    for (const [x, drawn] of [[3, 1], [1, 0]] as const) {
      const b = mainPhase();
      b.play("Up the Beanstalk", 0);
      const before = player(b.game, 0).hand.length;
      castX(b, "Walking Ballista", x);
      resolveAll(b);
      expect(player(b.game, 0).hand.length - before).toBe(drawn);
    }
  });
  it("Spell Snare can take a Ballista cast for two mana, not one cast for four", () => {
    for (const [x, may] of [[1, true], [2, false]] as const) {
      const b = mainPhase();
      const spell = castX(b, "Walking Ballista", x);
      settle(b.game);
      const snare = b.hand("Spell Snare", 1);
      mana(b, 1);
      aim(b, [[spell]], 1);
      b.game.priorityPlayer = 1;
      const act = legalActions(b.game, 1).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === snare.id);
      expect(act !== undefined).toBe(may);
    }
  });
});

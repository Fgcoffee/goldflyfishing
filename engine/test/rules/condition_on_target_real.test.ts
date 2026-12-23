/**
 * "Destroy target creature if it's white": the condition is asked of the
 * target, which nothing has acted on yet (F131). It was asked of nothing, and
 * these spells never did anything.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { setAgent } from "./agent_util";
import DOCS from "./condition_on_target_cards.json";
import { addRealDocuments, RealBoard } from "./real_cards";

addRealDocuments(DOCS as never);

/** Whether this spell, cast at a creature of the opponent's, takes it off the battlefield. */
function removes(spell: string, creature: string, prepare: (b: RealBoard) => void = () => undefined): boolean {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (let i = 0; i < 2; i += 1) for (const land of ["Swamp", "Plains"]) b.play(land);
  const target = b.play(creature, 1);
  prepare(b);
  setAgent(b.game, 0, { chooseTargets: () => [[target.id]] });
  const card = b.hand(spell);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  perform(b.game, 0, act);
  settle(b.game);
  resolveTop(b.game);
  settle(b.game);
  expect(player(b.game, 0).graveyard).toContain(card.supersededBy ? b.game.objects.get(card.supersededBy)!.supersededBy || card.supersededBy : card.id);
  return !b.game.battlefield.includes(target.id);
}

describe("a condition on the spell's own target", () => {
  it("Soul Rend destroys a white creature and no other", () => {
    expect(removes("Soul Rend", "Savannah Lions")).toBe(true);
    expect(removes("Soul Rend", "Grizzly Bears")).toBe(false);
  });
  it("Ghastly Demise counts your graveyard as it resolves", () => {
    expect(removes("Ghastly Demise", "Llanowar Elves")).toBe(false); // the spell itself isn't there yet
    const two = (b: RealBoard) => void ["Forest", "Forest"].map((n) => b.graveyard(n));
    expect(removes("Ghastly Demise", "Ornithopter", two)).toBe(true); // toughness 2
  });
});

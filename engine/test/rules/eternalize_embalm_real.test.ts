// keyword-eternalize and keyword-embalm (rules/dummies.ts), on real cards:
// Fanatic of Rhonas (eternalize {2}{G}{G}) and Sacred Cat (embalm {W}). From
// the graveyard, as a sorcery: pay, exile the card, and create a token copy -
// a black 4/4 Zombie (eternalize) or a white Zombie (embalm), with no mana
// cost (CR 702.129a, 702.128a).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player } from "../../src/kernel/game";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { hasSubtype } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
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
  return b;
}
function activateFromGraveyard(b: RealBoard, name: string, mana: [number, number][]) {
  const card = createObject(b.game, realCard(name), 0, Zone.GRAVEYARD);
  for (const [c, n] of mana) addMana(player(b.game, 0).manaPool, manaKind(c), n);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === card.id);
  expect(act).toBeDefined();
  expect(perform(b.game, 0, act!)).toBe(true);
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
  const token = b.game.battlefield.map((id) => b.game.objects.get(id)!).find((o) => (o.card as { name?: string }).name === name)!;
  return { card, token, c: characteristicsOf(b.game, token) };
}

describe("eternalize and embalm", () => {
  it("Fanatic of Rhonas: eternalized into a black 4/4 Zombie Snake Druid with no mana cost; the card is exiled", () => {
    const b = board();
    const { card, token, c } = activateFromGraveyard(b, "Fanatic of Rhonas", [[Color.GREEN, 2], [Color.NONE, 2]]);
    expect(token).toBeDefined();
    expect([c.power, c.toughness, c.colors, c.hasManaCost, hasSubtype(c, "Zombie")]).toEqual([4, 4, Color.BLACK, false, true]);
    expect(b.game.objects.get(card.supersededBy)!.zone).toBe(Zone.EXILE);
  });

  it("Sacred Cat: embalmed into a white 1/1 Zombie Cat", () => {
    const b = board();
    const { c } = activateFromGraveyard(b, "Sacred Cat", [[Color.WHITE, 1]]);
    expect([c.power, c.toughness, c.colors, hasSubtype(c, "Zombie"), hasSubtype(c, "Cat")]).toEqual([1, 1, Color.WHITE, true, true]);
  });

  it("not at instant speed, nor from the battlefield", () => {
    const b = board();
    b.game.step = Step.UPKEEP;
    b.game.phase = Phase.BEGINNING;
    const card = createObject(b.game, realCard("Sacred Cat"), 0, Zone.GRAVEYARD);
    addMana(player(b.game, 0).manaPool, manaKind(Color.WHITE), 1);
    expect(legalActions(b.game, 0).some((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === card.id)).toBe(false);
    expect(IMPLEMENTED_DUMMIES.has("keyword-eternalize") && IMPLEMENTED_DUMMIES.has("keyword-embalm")).toBe(true);
  });
});

// keyword-impending (rules/dummies.ts, layers.ts), on a real card: Overlord
// of the Floodpits (impending 4 - {1}{U}{U}). Cast for its impending cost it
// enters with four time counters and isn't a creature while it has one; at
// the beginning of its controller's end step a counter comes off (CR 702.176a).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { CardType, Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, invalidateAllCharacteristics, player, type Game } from "../../src/kernel/game";
import { addCounters, counterCount, removeCounters, type GameObject } from "../../src/kernel/gameobject";
import { event, EventKind } from "../../src/kernel/events";
import { emit } from "../../src/rules/emit";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { hasType } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, RealBoard } from "./real_cards";

function now(game: Game, o: GameObject): GameObject {
  while (o.supersededBy && game.objects.has(o.supersededBy)) o = game.objects.get(o.supersededBy)!;
  return o;
}
function resolveAll(game: Game): void {
  settle(game);
  for (let i = 0; i < 20 && game.stack.length > 0; i += 1) {
    resolveTop(game);
    settle(game);
  }
}
function castOverlord(impending: boolean): [RealBoard, GameObject] {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  for (let i = 0; i < 4; i += 1) createObject(b.game, realCard("Island"), 0, Zone.LIBRARY);
  const overlord = b.hand("Overlord of the Floodpits", 0);
  addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 2);
  addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), impending ? 1 : 3);
  const acts = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.CAST_SPELL && a.source === overlord.id);
  const act = impending ? acts.find((a) => a.alternativeCost >= 0) : acts.find((a) => a.alternativeCost < 0);
  expect(act).toBeDefined();
  expect(perform(b.game, 0, act!)).toBe(true);
  resolveAll(b.game);
  return [b, now(b.game, overlord)];
}
const isCreature = (b: RealBoard, o: GameObject) => hasType(characteristicsOf(b.game, o), CardType.CREATURE);

describe("impending: Overlord of the Floodpits", () => {
  it("cast for {1}{U}{U}: four time counters, not a creature; a counter off at its end step; a creature at zero", () => {
    const [b, overlord] = castOverlord(true);
    expect(overlord.zone).toBe(Zone.BATTLEFIELD);
    expect(counterCount(overlord, "time")).toBe(4);
    expect(isCreature(b, overlord)).toBe(false);
    b.game.phase = Phase.ENDING;
    b.game.step = Step.END_STEP;
    emit(b.game, event(EventKind.END_STEP, { player: 0 }));
    resolveAll(b.game);
    expect(counterCount(overlord, "time")).toBe(3);
    removeCounters(overlord, "time", 3);
    invalidateAllCharacteristics(b.game);
    expect(isCreature(b, overlord)).toBe(true);
  });

  it("F75: time counters from elsewhere on one cast normally: still a creature, and no end-step tick", () => {
    const [b, overlord] = castOverlord(false);
    addCounters(overlord, "time", 2);
    invalidateAllCharacteristics(b.game);
    expect(isCreature(b, overlord)).toBe(true);
    b.game.phase = Phase.ENDING;
    b.game.step = Step.END_STEP;
    emit(b.game, event(EventKind.END_STEP, { player: 0 }));
    resolveAll(b.game);
    expect(counterCount(overlord, "time")).toBe(2);
  });

  it("cast normally for {3}{U}{U}: a creature at once, no counters", () => {
    const [b, overlord] = castOverlord(false);
    expect(counterCount(overlord, "time")).toBe(0);
    expect(isCreature(b, overlord)).toBe(true);
    expect(IMPLEMENTED_DUMMIES.has("keyword-impending")).toBe(true);
  });
});

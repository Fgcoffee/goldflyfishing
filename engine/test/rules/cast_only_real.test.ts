// cast-only-restriction (CR 601.3: "A player can begin to cast a spell only
// if a rule or effect allows that player to cast it"; 307.5 timing words),
// on real cards: Heavy Fog ("Cast this spell only during the declare
// attackers step and only if you've been attacked this step.") and Illusory
// Angel ("Cast this spell only if you've cast another spell this turn.").
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { castRestrictionOf, IMPLEMENTED_DUMMIES, unbuiltPlaceholders } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { turnHistoryCountKey } from "../../src/kernel/game";
import { EventKind } from "../../src/kernel/events";
import { RealBoard } from "./real_cards";

const castable = (b: RealBoard, who: number, card: GameObject): boolean =>
  legalActions(b.game, who).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);

describe("cast-only-restriction", () => {
  it("Heavy Fog: only in the declare attackers step, and only if you've been attacked", () => {
    const b = new RealBoard();
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    const fog = b.hand("Heavy Fog", 1);
    addMana(player(b.game, 1).manaPool, manaKind(Color.GREEN), 1);
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    expect(castable(b, 1, fog)).toBe(false);
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    declareAttackers(b.game); // nothing attacks
    addMana(player(b.game, 1).manaPool, manaKind(Color.GREEN), 1);
    expect(castable(b, 1, fog)).toBe(false);
    const bears = b.play("Grizzly Bears", 0);
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[bears.id, 1]]) }));
    declareAttackers(b.game);
    addMana(player(b.game, 1).manaPool, manaKind(Color.GREEN), 1); // pools empty as steps end (CR 500.4)
    expect(castable(b, 1, fog)).toBe(true);
    // F91, CR 508.6: an attack on your planeswalker isn't an attack on you.
    (b.game.combat as { attackingPermanent: Map<number, number> }).attackingPermanent.set(bears.id, 999);
    expect(castable(b, 1, fog)).toBe(false);
    expect(IMPLEMENTED_DUMMIES.has("cast-only-restriction")).toBe(true);
  });
  it("Illusory Angel: not before another spell this turn; then yes", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    const angel = b.hand("Illusory Angel", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 2);
    expect(castable(b, 0, angel)).toBe(false);
    b.game.turnHistory.set(turnHistoryCountKey(EventKind.CAST_SPELL, 0), 1);
    expect(castable(b, 0, angel)).toBe(true);
  });
  it("the timing words, and the conditions not read (they keep the card inactive)", () => {
    const b = new RealBoard();
    const at = (phase: number, step: number, active = 0) => {
      b.game.phase = phase as never;
      b.game.step = step as never;
      b.game.activePlayer = active;
      return b.game;
    };
    const beforeBlockers = castRestrictionOf("Cast this spell only during combat before blockers are declared.")!;
    expect([beforeBlockers(at(Phase.COMBAT, Step.DECLARE_ATTACKERS), 0), beforeBlockers(at(Phase.COMBAT, Step.DECLARE_BLOCKERS), 0), beforeBlockers(at(Phase.PRECOMBAT_MAIN, Step.MAIN), 0)]).toEqual([true, false, false]);
    const afterCombat = castRestrictionOf("Cast this spell only after combat.")!;
    expect([afterCombat(at(Phase.POSTCOMBAT_MAIN, Step.MAIN), 0), afterCombat(at(Phase.PRECOMBAT_MAIN, Step.MAIN), 0)]).toEqual([true, false]);
    const theirTurn = castRestrictionOf("Cast this spell only during combat on an opponent's turn.")!;
    expect([theirTurn(at(Phase.COMBAT, Step.DECLARE_BLOCKERS, 1), 0), theirTurn(at(Phase.COMBAT, Step.DECLARE_BLOCKERS, 0), 0)]).toEqual([true, false]);
    const either = castRestrictionOf("Cast this spell only before combat or during combat before blockers are declared.")!;
    expect([either(at(Phase.PRECOMBAT_MAIN, Step.MAIN), 0), either(at(Phase.COMBAT, Step.DECLARE_ATTACKERS), 0), either(at(Phase.COMBAT, Step.DECLARE_BLOCKERS), 0)]).toEqual([true, true, false]);
    // F91: whose turn, for "your" / "an opponent's" upkeep, end step and declare attackers step.
    const theirUpkeep = castRestrictionOf("Cast this spell only during an opponent's upkeep.")!;
    expect([theirUpkeep(at(Phase.BEGINNING, Step.UPKEEP, 1), 0), theirUpkeep(at(Phase.BEGINNING, Step.UPKEEP, 0), 0)]).toEqual([true, false]);
    const myEnd = castRestrictionOf("Cast this spell only during your end step.")!;
    expect([myEnd(at(Phase.ENDING, Step.END_STEP, 0), 0), myEnd(at(Phase.ENDING, Step.END_STEP, 1), 0)]).toEqual([true, false]);
    const myAttack = castRestrictionOf("Cast this spell only during your declare attackers step.")!;
    expect([myAttack(at(Phase.COMBAT, Step.DECLARE_ATTACKERS, 0), 0), myAttack(at(Phase.COMBAT, Step.DECLARE_ATTACKERS, 1), 0)]).toEqual([true, false]);
    expect(castRestrictionOf("Cast this spell only if you control a snow land.")).toBeNull();
    const snow = { $: "Ability", kind: 3, effects: [{ $: "Effect", kind: 998, rule: "cast-only-restriction", text: "Cast this spell only if you control a snow land." }] };
    expect(unbuiltPlaceholders(snow as never)).toEqual(["cast-only-restriction"]);
  });
});

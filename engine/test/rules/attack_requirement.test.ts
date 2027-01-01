// Requirements to attack (CR 508.1d): "attacks this turn if able", "attacks that
// player this combat if able", "attacks a player other than you if able".
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Phase, Step } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import type { GameObject } from "../../src/kernel/gameobject";
import { newRng } from "../../src/kernel/random";
import { PassingAgent } from "../../src/rules/cr100_game_concepts/priority";
import { attackers, declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { clearDamageAndExpireEffects } from "../../src/rules/cr500_turn_structure/turn";
import { activate, cast, enter, fire, mainPhase } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./attack_requirement_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

/** `pid`'s declare attackers step, everyone declaring nothing of their own accord; what a creature attacks then. */
function combat(b: RealBoard, pid: number): (o: GameObject) => number | undefined {
  b.game.activePlayer = pid as never;
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  for (const id of b.game.battlefield) b.game.objects.get(id)!.summoningSick = false;
  declareAttackers(b.game);
  return (o) => attackers(b.game).get(o.id) as number | undefined;
}

describe("creatures that must attack (CR 508.1d)", () => {
  it("one chosen creature attacks though its controller declares none; the others needn't", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 1);
    const other = b.play("Grizzly Bears", 1);
    cast(b, "Boiling Blood", { targets: [[bears.id]] });
    const attacks = combat(b, 1);
    expect(attacks(bears)).toBe(0);
    expect(attacks(other)).toBeUndefined();
  });
  it("a group is bound with those of it that come later in the turn (CR 611.2c: no characteristics change)", () => {
    const b = mainPhase();
    const bident = b.play("Bident of Thassa", 0);
    const mine = b.play("Grizzly Bears", 0);
    activate(b, bident);
    const later = b.play("Grizzly Bears", 1);
    const attacks = combat(b, 1);
    expect(attacks(later)).toBe(0);
    expect(attacks(mine)).toBeUndefined();
  });
  it("and isn't once the turn is over (CR 514.2)", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 1);
    activate(b, b.play("Bident of Thassa", 0));
    clearDamageAndExpireEffects(b.game);
    expect(combat(b, 1)(bears)).toBeUndefined();
  });
  it("attacks the one player chosen at random, and no other (Ruhan)", () => {
    const met = new Set<number>();
    for (let seed = 1; seed <= 12; seed += 1) {
      const b = mainPhase(4);
      b.game.rng = newRng(seed);
      const ruhan = b.play("Ruhan of the Fomori", 0);
      fire(b, EventKind.PHASE_BEGAN, { player: 0, amount: Phase.COMBAT });
      met.add(combat(b, 0)(ruhan)!);
    }
    expect([...met].sort()).toEqual([1, 2, 3]);
  });
  it("attacks the one whose Siren it is (CR 508.1d)", () => {
    const b = mainPhase(4);
    const siren = b.play("Alluring Siren", 0);
    siren.summoningSick = false;
    const bears = b.play("Grizzly Bears", 2);
    activate(b, siren, { targets: [[bears.id]] });
    expect(combat(b, 2)(bears)).toBe(0);
  });
  it("Kardur: until your next turn they attack, and attack somebody else if they can", () => {
    const b = mainPhase(3);
    const bears = b.play("Grizzly Bears", 1);
    enter(b, "Kardur, Doomscourge");
    const later = b.play("Grizzly Bears", 1);
    const attacks = combat(b, 1);
    expect([attacks(bears), attacks(later)]).toEqual([2, 2]);
  });
  it("Kardur with one opponent left: nobody else to attack, so it attacks Kardur's controller", () => {
    const b = mainPhase(2);
    const bears = b.play("Grizzly Bears", 1);
    enter(b, "Kardur, Doomscourge");
    expect(combat(b, 1)(bears)).toBe(0);
  });
});

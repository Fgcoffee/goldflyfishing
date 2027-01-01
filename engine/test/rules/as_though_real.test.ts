/** "As though it didn't have defender", and the number a creature uses for combat damage, crewing, saddling and stationing. */
import { describe, expect, test } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { Phase, Step } from "../../src/kernel/enums";
import { invalidateAllCharacteristics } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { attach } from "../../src/rules/cr100_game_concepts/actions";
import { settle } from "../../src/rules/cr100_game_concepts/priority";
import { canAttack, dealCombatDamage, declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { powerFor, Act } from "../../src/rules/cr500_turn_structure/restrictions";
import { setAgent } from "./agent_util";
import { activate, life, mainPhase, mana, onBoard, resolveAll } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import cards from "./as_though_cards.json";

addRealDocuments(cards as never);

const ready = (o: GameObject): GameObject => {
  o.summoningSick = false;
  return o;
};
/** `who` attacks player 1, blocked by `blocker` or not; what player 1 loses. */
function combat(b: RealBoard, who: GameObject, blocker?: GameObject): number {
  const before = life(b)[1]!;
  ready(who);
  setAgent(b.game, 0, { declareAttackers: () => new Map([[who.id, 1]]) });
  if (blocker !== undefined) setAgent(b.game, 1, { declareBlockers: () => new Map([[blocker.id, [who.id]]]) });
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  b.game.combat = null;
  declareAttackers(b.game);
  settle(b.game);
  if (blocker !== undefined) declareBlockers(b.game);
  dealCombatDamage(b.game);
  settle(b.game);
  return before - life(b)[1]!;
}
const does = (b: RealBoard, o: GameObject, nth = 0, doing: Record<string, unknown> = {}): boolean => {
  mana(b);
  const done = activate(b, o, doing, nth);
  resolveAll(b);
  return done;
};
const charge = (o: GameObject): number => (o.counters as Map<string, number>).get("charge") ?? 0;

describe("attacking despite defender (CR 702.3b, 609.4)", () => {
  test("Assault Formation: {G}, this turn, the one targeted", () => {
    const b = mainPhase();
    const formation = b.play("Assault Formation", 0);
    const [wall, other] = [ready(b.play("Wall of Omens", 0)), ready(b.play("Wall of Omens", 0))];
    expect(canAttack(b.game, wall)).toBe(false);
    does(b, formation, 0, { targets: [[wall.id]] });
    expect(canAttack(b.game, wall)).toBe(true);
    expect(canAttack(b.game, other)).toBe(false);
  });
  test("Mobile Fort: +3/-1 and it can attack, until the turn ends", () => {
    const b = mainPhase();
    const fort = ready(b.play("Mobile Fort", 0));
    expect(canAttack(b.game, fort)).toBe(false);
    does(b, fort);
    expect(canAttack(b.game, fort)).toBe(true);
    expect(combat(b, fort)).toBe(3);
  });
  test("Spire Serpent: only with three artifacts", () => {
    const b = mainPhase();
    const serpent = ready(b.play("Spire Serpent", 0));
    b.play("Sol Ring", 0);
    b.play("Sol Ring", 0);
    expect(canAttack(b.game, serpent)).toBe(false);
    b.play("Sol Ring", 0);
    invalidateAllCharacteristics(b.game);
    expect(canAttack(b.game, serpent)).toBe(true);
  });
  test("Colossus of Akros: once it is monstrous", () => {
    const b = mainPhase();
    const colossus = ready(b.play("Colossus of Akros", 0));
    expect(canAttack(b.game, colossus)).toBe(false);
    does(b, colossus);
    expect(canAttack(b.game, colossus)).toBe(true);
  });
});

describe("combat damage by toughness (CR 510.1a)", () => {
  test("Assault Formation: yours do, theirs don't", () => {
    const b = mainPhase();
    b.play("Assault Formation", 0);
    expect(combat(b, b.play("Giant Ox", 0))).toBe(6);
    expect(powerFor(b.game, Act.ASSIGN_COMBAT_DAMAGE, b.play("Giant Ox", 1))).toBe(0);
  });
  test("Arcades: with defender, and they can attack", () => {
    const b = mainPhase();
    b.play("Arcades, the Strategist", 0);
    const wall = ready(b.play("Wall of Omens", 0));
    expect(canAttack(b.game, wall)).toBe(true);
    expect(combat(b, wall)).toBe(4);
    expect(powerFor(b.game, Act.ASSIGN_COMBAT_DAMAGE, b.play("Giant Ox", 0))).toBe(0);
  });
  test("Doran: everyone's, a blocker's too; a 4/1 deals 1", () => {
    const b = mainPhase();
    b.play("Doran, the Siege Tower", 0);
    const ox = b.play("Giant Ox", 1);
    const wurm = b.play("Craw Wurm", 0);
    expect(combat(b, wurm, ox)).toBe(0);
    expect([ox.damage, onBoard(b, "Craw Wurm")]).toEqual([4, undefined]);
  });
  test("Ancient Lumberknot: only those with toughness greater than their power", () => {
    const b = mainPhase();
    b.play("Ancient Lumberknot", 0);
    expect(powerFor(b.game, Act.ASSIGN_COMBAT_DAMAGE, b.play("Giant Ox", 0))).toBe(6);
    expect(powerFor(b.game, Act.ASSIGN_COMBAT_DAMAGE, b.play("Craw Wurm", 0))).toBe(6);
  });
  test("Bark of Doran: the equipped creature, while its toughness is greater", () => {
    const b = mainPhase();
    const bark = b.play("Bark of Doran", 0);
    const [ox, wurm] = [b.play("Giant Ox", 0), b.play("Craw Wurm", 0)];
    attach(b.game, bark, ox);
    invalidateAllCharacteristics(b.game);
    expect(powerFor(b.game, Act.ASSIGN_COMBAT_DAMAGE, ox)).toBe(7);
    attach(b.game, bark, wurm); // 6/5
    invalidateAllCharacteristics(b.game);
    expect(powerFor(b.game, Act.ASSIGN_COMBAT_DAMAGE, wurm)).toBe(6);
  });
  test("Baldin: during your turn only", () => {
    const b = mainPhase();
    b.play("Baldin, Century Herdmaster", 0);
    const ox = b.play("Giant Ox", 1);
    expect(powerFor(b.game, Act.ASSIGN_COMBAT_DAMAGE, ox)).toBe(6);
    b.game.activePlayer = 1;
    invalidateAllCharacteristics(b.game);
    expect(powerFor(b.game, Act.ASSIGN_COMBAT_DAMAGE, ox)).toBe(0);
  });
  test("Walking Bulwark: haste, attacking and toughness, for the turn", () => {
    const b = mainPhase();
    const [bulwark, wall] = [b.play("Walking Bulwark", 0), b.play("Wall of Omens", 0)];
    wall.summoningSick = true;
    does(b, bulwark, 0, { targets: [[wall.id]] });
    expect(canAttack(b.game, wall)).toBe(true);
    expect(powerFor(b.game, Act.ASSIGN_COMBAT_DAMAGE, wall)).toBe(4);
  });
});

describe("crewing, saddling and stationing", () => {
  test("Giant Ox crews with its toughness", () => {
    const b = mainPhase();
    const caravan = b.play("Cultivator's Caravan", 0);
    const ox = b.play("Giant Ox", 0);
    expect(activate(b, caravan)).toBe(true);
    expect(ox.tapped).toBe(true);
  });
  test("Hotshot Mechanic (2/1) crews 3 alone; a 2/2 doesn't", () => {
    const b = mainPhase();
    const caravan = b.play("Cultivator's Caravan", 0);
    b.play("Grizzly Bears", 0);
    expect(activate(b, caravan)).toBe(false);
    const mechanic = b.play("Hotshot Mechanic", 0);
    expect(activate(b, caravan)).toBe(true);
    expect(mechanic.tapped).toBe(true);
  });
  test("Shorikai's Pilot crews Vehicles as though its power were 3", () => {
    const b = mainPhase();
    const shorikai = b.play("Shorikai, Genesis Engine", 0);
    does(b, shorikai);
    const pilot = onBoard(b, "Pilot Token")!;
    expect(powerFor(b.game, Act.CREW, pilot)).toBe(3);
    expect(powerFor(b.game, Act.SADDLE, pilot)).toBe(1);
    expect(activate(b, b.play("Cultivator's Caravan", 0))).toBe(true);
  });
  test("Tapestry Warden: stationing with toughness (CR 702.184c)", () => {
    const b = mainPhase();
    const ship = b.play("The Seriema", 0);
    const warden = b.play("Tapestry Warden", 0);
    const toughness = b.chars(warden).toughness!;
    expect(toughness).toBeGreaterThan(b.chars(warden).power!);
    does(b, ship);
    expect(warden.tapped).toBe(true);
    expect(charge(ship)).toBe(toughness);
  });
});

// block-additional-creatures (CR 509.1a: each blocker blocks one attacker
// unless an effect allows more), on real cards: Wall of Glare ("any number"),
// High Ground (each creature you control, +1; two of them add up), Echo
// Circlet (equipped creature), Watcher in the Web (+7), Kemba's Legion (+1
// for each Equipment), Entourage of Trest (while you're the monarch) and
// Cenn's Tactician (with a +1/+1 counter). Valor Made Real's "this turn"
// grant isn't read and stays inactive.
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import { addCounters } from "../../src/kernel/gameobject";
import { becomeMonarch } from "../../src/rules/cr700_additional_rules/designations";
import { blockAdditionalOf, blockCapacity, IMPLEMENTED_DUMMIES, understoodWording } from "../../src/rules/dummies";
import { activeOf, CombatBoard } from "./combat_permission_cards";

const KIND = "block-additional-creatures";

function threeAttackers(b: CombatBoard) {
  const attackers = [b.play("Grizzly Bears", 0), b.play("Hill Giant", 0), b.play("Grizzly Bears", 0)];
  expect(b.attack(...attackers)).toHaveLength(3);
  return attackers;
}

describe("block-additional-creatures", () => {
  it("a creature without the permission blocks one attacker only (CR 509.1a)", () => {
    const b = new CombatBoard();
    const [x, y] = threeAttackers(b);
    const bears = b.play("Grizzly Bears", 1);
    expect(b.block([[bears, [x!, y!]]]).get(bears.id)).toEqual([x!.id]);
    expect(b.combat.blockers.get(y!.id) ?? []).toEqual([]);
  });

  it("Wall of Glare blocks all three attackers", () => {
    const b = new CombatBoard();
    const attackers = threeAttackers(b);
    const wall = b.play("Wall of Glare", 1);
    expect(blockCapacity(b.game, wall)).toBe(Infinity);
    expect(b.block([[wall, attackers]]).get(wall.id)).toEqual(attackers.map((a) => a.id));
    for (const a of attackers) expect(b.combat.blockers.get(a.id)).toEqual([wall.id]);
  });

  it("High Ground: my creatures block two each, the opponent's still one; two High Grounds add up to three", () => {
    const b = new CombatBoard();
    const attackers = threeAttackers(b);
    b.play("High Ground", 1);
    const bears = b.play("Grizzly Bears", 1);
    expect(blockCapacity(b.game, bears)).toBe(2);
    expect(blockCapacity(b.game, attackers[0]!)).toBe(1);
    expect(b.block([[bears, attackers]]).get(bears.id)).toEqual([attackers[0]!.id, attackers[1]!.id]);
    b.play("High Ground", 1);
    expect(blockCapacity(b.game, bears)).toBe(3);
  });

  it("Echo Circlet: the equipped creature blocks two; unattached, it gives nothing", () => {
    const b = new CombatBoard();
    const attackers = threeAttackers(b);
    const circlet = b.play("Echo Circlet", 1);
    const bears = b.play("Grizzly Bears", 1);
    expect(blockCapacity(b.game, bears)).toBe(1);
    b.attach(circlet, bears);
    expect(blockCapacity(b.game, bears)).toBe(2);
    expect(b.block([[bears, attackers]]).get(bears.id)).toHaveLength(2);
  });

  it("Watcher in the Web blocks up to eight", () => {
    const b = new CombatBoard();
    const watcher = b.play("Watcher in the Web", 1);
    expect(blockCapacity(b.game, watcher)).toBe(8);
  });

  it("Kemba's Legion: one more for each Equipment attached", () => {
    const b = new CombatBoard();
    const legion = b.play("Kemba's Legion", 1);
    expect(blockCapacity(b.game, legion)).toBe(1);
    b.attach(b.play("Bonesplitter", 1), legion);
    expect(blockCapacity(b.game, legion)).toBe(2);
    b.attach(b.play("Echo Circlet", 1), legion);
    expect(blockCapacity(b.game, legion)).toBe(4); // +1 for each of two Equipment, +1 from the Circlet
  });

  it("Entourage of Trest: two only while its controller is the monarch", () => {
    const b = new CombatBoard();
    const entourage = b.play("Entourage of Trest", 1);
    expect(blockCapacity(b.game, entourage)).toBe(1);
    becomeMonarch(b.game, 1);
    expect(blockCapacity(b.game, entourage)).toBe(2);
    becomeMonarch(b.game, 0);
    expect(blockCapacity(b.game, entourage)).toBe(1);
  });

  it("Cenn's Tactician: only creatures with a +1/+1 counter block an additional one", () => {
    const b = new CombatBoard();
    const tactician = b.play("Cenn's Tactician", 1);
    const bears = b.play("Grizzly Bears", 1);
    expect(blockCapacity(b.game, bears)).toBe(1);
    addCounters(bears, "+1/+1", 1);
    expect(blockCapacity(b.game, bears)).toBe(2);
    expect(blockCapacity(b.game, tactician)).toBe(1);
  });

  it("Valor Made Real's 'this turn' grant isn't read: its ability stays inactive", () => {
    const text = "Target creature can block any number of creatures this turn.";
    expect(blockAdditionalOf(text)).toBeNull();
    expect(understoodWording(KIND, text)).toBe(false);
    expect(activeOf("Valor Made Real")).toHaveLength(0);
    expect(activeOf("Wall of Glare").length).toBeGreaterThan(0);
    expect(IMPLEMENTED_DUMMIES.has(KIND)).toBe(true);
  });
});

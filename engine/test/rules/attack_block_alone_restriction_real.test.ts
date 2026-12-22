// attack-block-alone-restriction (CR 506.5: attacking / blocking alone is
// being the only creature declared; CR 508.1c-d, 509.1b: restrictions on
// the declaration as a whole), on real cards: Mogg Flunkies ("can't attack
// or block alone"), Bonded Construct ("can't attack alone"), Craven Hulk
// ("can't block alone"), Master of Cruelties ("can only attack alone") and
// Pipsqueak ("... unless he has a +1/+1 counter on him").
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import { addCounters } from "../../src/kernel/gameobject";
import { aloneRestrictionOf, IMPLEMENTED_DUMMIES, understoodWording } from "../../src/rules/dummies";
import { activeOf, CombatBoard } from "./combat_permission_cards";

const KIND = "attack-block-alone-restriction";
const sorted = (...ids: number[]) => ids.sort((a, b) => a - b);

describe("attack-block-alone-restriction", () => {
  it("Mogg Flunkies doesn't attack alone, attacks with another; two of them attack together (CR 508.1c's example)", () => {
    const b = new CombatBoard();
    const flunkies = b.play("Mogg Flunkies", 0);
    const bears = b.play("Grizzly Bears", 0);
    expect(b.attack(flunkies)).toEqual([]);
    expect(b.attack(flunkies, bears)).toEqual(sorted(flunkies.id, bears.id));
    const b2 = new CombatBoard();
    const one = b2.play("Mogg Flunkies", 0);
    const two = b2.play("Mogg Flunkies", 0);
    expect(b2.attack(one, two)).toEqual(sorted(one.id, two.id));
  });

  it("a goaded Mogg Flunkies attacks, and another creature that can attacks with it (CR 508.1d)", () => {
    const b = new CombatBoard();
    const flunkies = b.play("Mogg Flunkies", 0);
    const bears = b.play("Grizzly Bears", 0);
    flunkies.goadedBy.add(1);
    expect(b.attack()).toEqual(sorted(flunkies.id, bears.id));
    const lonely = new CombatBoard();
    const alone = lonely.play("Mogg Flunkies", 0);
    alone.goadedBy.add(1);
    expect(lonely.attack()).toEqual([]);
  });

  it("Bonded Construct can't attack alone; Pipsqueak can once he has a +1/+1 counter", () => {
    const b = new CombatBoard();
    const construct = b.play("Bonded Construct", 0);
    expect(b.attack(construct)).toEqual([]);
    const pipsqueak = b.play("Pipsqueak, Rebel Strongarm", 0);
    expect(b.attack(pipsqueak)).toEqual([]);
    addCounters(pipsqueak, "+1/+1", 1);
    expect(b.attack(pipsqueak)).toEqual([pipsqueak.id]);
  });

  it("Master of Cruelties attacks alone; declared with another, it doesn't", () => {
    const b = new CombatBoard();
    const master = b.play("Master of Cruelties", 0);
    const bears = b.play("Grizzly Bears", 0);
    expect(b.attack(master)).toEqual([master.id]);
    expect(b.attack(master, bears)).toEqual([bears.id]);
  });

  it("Craven Hulk and Mogg Flunkies don't block alone, but do with another blocker", () => {
    const b = new CombatBoard();
    const [x, y] = [b.play("Grizzly Bears", 0), b.play("Hill Giant", 0)];
    expect(b.attack(x!, y!)).toHaveLength(2);
    const hulk = b.play("Craven Hulk", 1);
    const flunkies = b.play("Mogg Flunkies", 1);
    const bears = b.play("Grizzly Bears", 1);
    expect([...b.block([[hulk, [x!]]]).keys()]).toEqual([]);
    expect(b.combat.blockers.get(x!.id) ?? []).toEqual([]);
    expect([...b.block([[flunkies, [y!]]]).keys()]).toEqual([]);
    const both = b.block([[hulk, [x!]], [bears, [y!]]]);
    expect([...both.keys()].sort((a, c) => a - c)).toEqual(sorted(hulk.id, bears.id));
  });

  it("every wording in the pool is read", () => {
    for (const text of [
      "This creature can't attack or block alone.",
      "This creature can't attack alone.",
      "This creature can't block alone.",
      "This creature can only attack alone.",
      "this can't attack alone unless he has a +1/+1 counter on him.",
    ]) {
      expect(aloneRestrictionOf(text)).not.toBeNull();
      expect(understoodWording(KIND, text)).toBe(true);
    }
    expect(aloneRestrictionOf("This creature can't attack alone unless you control a Wall.")).toBeNull();
    expect(activeOf("Mogg Flunkies").length).toBeGreaterThan(0);
    expect(IMPLEMENTED_DUMMIES.has(KIND)).toBe(true);
  });
});

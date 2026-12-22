// attack-as-though-no-defender (CR 702.3b: a creature with defender can't
// attack; an "as though" permission lets it, CR 609.4b), on real cards: High
// Alert (creatures you control), Rolling Stones (every Wall), Animate Wall
// (the enchanted Wall), Guardians of Oboro (modified creatures you control,
// CR 700.9), and "as long as" permissions read as attackers are declared:
// Demon Wall (a counter), Scuttlegator (a +1/+1 counter), Karsus Depthguard
// (power 5 or greater), Drowsing Tyrannodon (you control power 4 or
// greater), Ogre Jailbreaker (a Gate), Slithering Shade (no cards in hand),
// Novice Knight (enchanted or equipped). Mechan Shieldmate's "this turn"
// condition isn't read and stays inactive.
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import { invalidateObjects } from "../../src/kernel/game";
import { addCounters } from "../../src/kernel/gameobject";
import { attackDespiteDefenderOf, IMPLEMENTED_DUMMIES, understoodWording } from "../../src/rules/dummies";
import { activeOf, CombatBoard } from "./combat_permission_cards";

const KIND = "attack-as-though-no-defender";

describe("attack-as-though-no-defender", () => {
  it("a creature with defender doesn't attack without a permission (CR 702.3b)", () => {
    const b = new CombatBoard();
    const wall = b.play("Wall of Stone", 0);
    expect(b.attack(wall)).toEqual([]);
  });

  it("High Alert: my Wall attacks; the opponent's High Alert doesn't help mine", () => {
    const b = new CombatBoard();
    const wall = b.play("Wall of Stone", 0);
    b.play("High Alert", 1);
    expect(b.attack(wall)).toEqual([]);
    b.play("High Alert", 0);
    expect(b.attack(wall)).toEqual([wall.id]);
  });

  it("Rolling Stones: every Wall, whoever controls the enchantment", () => {
    const b = new CombatBoard();
    const wall = b.play("Wall of Stone", 0);
    b.play("Rolling Stones", 1);
    expect(b.attack(wall)).toEqual([wall.id]);
  });

  it("Animate Wall: only the enchanted Wall", () => {
    const b = new CombatBoard();
    const enchanted = b.play("Wall of Stone", 0);
    const other = b.play("Wall of Stone", 0);
    b.attach(b.play("Animate Wall", 0), enchanted);
    expect(b.attack(enchanted, other)).toEqual([enchanted.id]);
  });

  it("Guardians of Oboro: once modified (a counter, CR 700.9)", () => {
    const b = new CombatBoard();
    const guardians = b.play("Guardians of Oboro", 0);
    expect(b.attack(guardians)).toEqual([]);
    addCounters(guardians, "+1/+1", 1);
    expect(b.attack(guardians)).toEqual([guardians.id]);
  });

  it("Demon Wall and Scuttlegator: with a counter, and Scuttlegator only with a +1/+1 counter", () => {
    const b = new CombatBoard();
    const demon = b.play("Demon Wall", 0);
    const gator = b.play("Scuttlegator", 0);
    expect(b.attack(demon, gator)).toEqual([]);
    addCounters(demon, "-1/-1", 1);
    addCounters(gator, "-1/-1", 1);
    expect(b.attack(demon, gator)).toEqual([demon.id]);
    addCounters(gator, "+1/+1", 1);
    expect(b.attack(demon, gator)).toEqual([demon.id, gator.id].sort((x, y) => x - y));
  });

  it("Drowsing Tyrannodon (you control power 4 or greater) and Karsus Depthguard (its power 5 or greater)", () => {
    const b = new CombatBoard();
    const tyrannodon = b.play("Drowsing Tyrannodon", 0); // 3/3
    b.play("Grizzly Bears", 0);
    expect(b.attack(tyrannodon)).toEqual([]);
    const karsus = b.play("Karsus Depthguard", 0); // 4/3: power 4 for the Tyrannodon, not 5 for itself
    expect(b.attack(tyrannodon, karsus)).toEqual([tyrannodon.id]);
    addCounters(karsus, "+1/+1", 1);
    invalidateObjects(b.game, [karsus.id]); // its characteristics are cached
    expect(b.attack(karsus)).toEqual([karsus.id]);
  });

  it("Ogre Jailbreaker: while you control a Gate", () => {
    const b = new CombatBoard();
    const ogre = b.play("Ogre Jailbreaker", 0);
    b.play("Azorius Guildgate", 1);
    expect(b.attack(ogre)).toEqual([]);
    b.play("Azorius Guildgate", 0);
    expect(b.attack(ogre)).toEqual([ogre.id]);
  });

  it("Slithering Shade: only with no cards in hand", () => {
    const b = new CombatBoard();
    const shade = b.play("Slithering Shade", 0);
    expect(b.attack(shade)).toEqual([shade.id]);
    b.hand("Grizzly Bears", 0);
    expect(b.attack(shade)).toEqual([]);
  });

  it("Novice Knight: once equipped", () => {
    const b = new CombatBoard();
    const knight = b.play("Novice Knight", 0);
    expect(b.attack(knight)).toEqual([]);
    b.attach(b.play("Bonesplitter", 0), knight);
    expect(b.attack(knight)).toEqual([knight.id]);
  });

  it("Mechan Shieldmate's 'this turn' condition isn't read: that ability stays inactive", () => {
    const text = "As long as an artifact entered the battlefield under your control this turn, this creature can attack as though it didn't have defender.";
    expect(attackDespiteDefenderOf(text)).toBeNull();
    expect(understoodWording(KIND, text)).toBe(false);
    expect(activeOf("Mechan Shieldmate").some((a) => a.text === text)).toBe(false);
    const b = new CombatBoard();
    const shieldmate = b.play("Mechan Shieldmate", 0);
    expect(b.attack(shieldmate)).toEqual([]);
    expect(IMPLEMENTED_DUMMIES.has(KIND)).toBe(true);
  });
});

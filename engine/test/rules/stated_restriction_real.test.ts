// stated-restriction wordings read as real restrictions, on real cards.
// "This creature can't block <attackers>" is a BLOCK restriction whose
// counterpart is the attacker, asked of each attacker it would block (CR
// 509.1a-b; a "can't" beats any "can", CR 101.2). "This creature can't attack
// unless/if defending player controls <a described permanent>" is asked of
// each player it could attack (CR 508.1c, 802.2a).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Phase, Step } from "../../src/kernel/enums";
import { canBlock } from "../../src/rules/cr500_turn_structure/combat";
import { attackConditionHolds } from "../../src/rules/dummies";
import { ExtraBoard } from "./extra_cards";

function board(players = 2): ExtraBoard {
  const b = new ExtraBoard(players);
  b.game.activePlayer = 1;
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_BLOCKERS;
  return b;
}

describe("\"this creature can't block <attackers>\" (CR 509.1b)", () => {
  it("Ironclaw Orcs: can't block a 2-power attacker, can block a 1-power one", () => {
    const b = board();
    const orcs = b.play("Ironclaw Orcs", 0);
    expect(canBlock(b.game, orcs, b.play("Grizzly Bears", 1))).toBe(false);
    expect(canBlock(b.game, orcs, b.play("Raging Goblin", 1))).toBe(true);
  });

  it("Hunted Ghoul: can't block a Human, can block a Cat", () => {
    const b = board();
    const ghoul = b.play("Hunted Ghoul", 0);
    expect(canBlock(b.game, ghoul, b.play("Elite Vanguard", 1))).toBe(false);
    expect(canBlock(b.game, ghoul, b.play("Savannah Lions", 1))).toBe(true);
  });

  it("Spitfire Handler: can't block an attacker with greater power than its own (1)", () => {
    const b = board();
    const handler = b.play("Spitfire Handler", 0);
    expect(canBlock(b.game, handler, b.play("Grizzly Bears", 1))).toBe(false);
    expect(canBlock(b.game, handler, b.play("Raging Goblin", 1))).toBe(true);
  });

  it("Orcish Veteran: can't block white creatures with power 2 or greater only", () => {
    const b = board();
    const veteran = b.play("Orcish Veteran", 0);
    expect(canBlock(b.game, veteran, b.play("Savannah Lions", 1))).toBe(false);
    expect(canBlock(b.game, veteran, b.play("Grizzly Bears", 1))).toBe(true);
  });

  it("Hinterland Drake: can't block an artifact creature", () => {
    const b = board();
    const drake = b.play("Hinterland Drake", 0);
    expect(canBlock(b.game, drake, b.play("Ornithopter", 1))).toBe(false);
    expect(canBlock(b.game, drake, b.play("Grizzly Bears", 1))).toBe(true);
  });
});

describe("\"<creatures> can't block <attackers>\" with a described subject (CR 509.1b)", () => {
  it("Heat Wave: blue creatures can't block creatures its controller controls, and may block others", () => {
    const b = board(3);
    b.play("Heat Wave", 0);
    const drake = b.play("Wind Drake", 1);
    expect(canBlock(b.game, drake, b.play("Grizzly Bears", 0))).toBe(false);
    expect(canBlock(b.game, drake, b.play("Grizzly Bears", 2))).toBe(true);
    // A creature that isn't blue may block.
    expect(canBlock(b.game, b.play("Craw Wurm", 1), b.play("Raging Goblin", 0))).toBe(true);
  });

  it("Champion of Lambholt: creatures with less power than it can't block creatures you control", () => {
    const b = board();
    const champion = b.play("Champion of Lambholt", 0);
    champion.counters.set("+1/+1", 2); // a 3/3
    b.game.epoch += 1;
    const goblin = b.play("Raging Goblin", 0);
    expect(canBlock(b.game, b.play("Grizzly Bears", 1), goblin)).toBe(false);
    expect(canBlock(b.game, b.play("Craw Wurm", 1), goblin)).toBe(true);
  });

  it("Spectral Grasp: the enchanted creature can't block creatures the Aura's controller controls", () => {
    const b = board(3);
    const grasp = b.play("Spectral Grasp", 0);
    const bears = b.play("Grizzly Bears", 1);
    grasp.attachedTo = bears.id;
    bears.attachments.push(grasp.id);
    b.game.epoch += 1;
    expect(canBlock(b.game, bears, b.play("Raging Goblin", 0))).toBe(false);
    expect(canBlock(b.game, bears, b.play("Raging Goblin", 2))).toBe(true);
    expect(canBlock(b.game, b.play("Craw Wurm", 1), b.play("Raging Goblin", 0))).toBe(true);
  });
});

describe("\"this creature can't attack unless/if defending player controls ...\" (CR 508.1c)", () => {
  it("Whimwader: only a player who controls a blue permanent", () => {
    const b = board();
    const wader = b.play("Whimwader", 0);
    b.play("Grizzly Bears", 1);
    expect(attackConditionHolds(b.game, wader, 1)).toBe(false);
    expect(attackConditionHolds(b.game, wader)).toBe(false);
    b.play("Wind Drake", 1);
    expect(attackConditionHolds(b.game, wader, 1)).toBe(true);
  });

  it("Mogg Jailer: not a player who controls an untapped creature with power 2 or less", () => {
    const b = board();
    const jailer = b.play("Mogg Jailer", 0);
    const bears = b.play("Grizzly Bears", 1);
    b.play("Craw Wurm", 1);
    expect(attackConditionHolds(b.game, jailer, 1)).toBe(false);
    bears.tapped = true;
    // The untapped Craw Wurm has power 6: not one the restriction names.
    expect(attackConditionHolds(b.game, jailer, 1)).toBe(true);
  });

  it("Veteran Brawlers: the defending player's untapped land, not its controller's", () => {
    const b = board();
    const brawlers = b.play("Veteran Brawlers", 0);
    b.play("Forest", 0);
    expect(attackConditionHolds(b.game, brawlers, 1)).toBe(true);
    const forest = b.play("Forest", 1);
    expect(attackConditionHolds(b.game, brawlers, 1)).toBe(false);
    forest.tapped = true;
    expect(attackConditionHolds(b.game, brawlers, 1)).toBe(true);
  });

  it("Lurking Green Dragon, with two opponents: asked of each (CR 802.2a)", () => {
    const b = board(3);
    const dragon = b.play("Lurking Green Dragon", 0);
    b.play("Grizzly Bears", 1);
    b.play("Wind Drake", 2);
    expect(attackConditionHolds(b.game, dragon, 1)).toBe(false);
    expect(attackConditionHolds(b.game, dragon, 2)).toBe(true);
    expect(attackConditionHolds(b.game, dragon)).toBe(true);
  });

  it("Dandân still reads its Island", () => {
    const b = board();
    const dandan = b.play("Dandân", 0);
    expect(attackConditionHolds(b.game, dandan, 1)).toBe(false);
    b.play("Island", 1);
    expect(attackConditionHolds(b.game, dandan, 1)).toBe(true);
  });
});

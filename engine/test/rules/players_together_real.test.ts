/** "One or more opponents / players": one trigger for all of them (CR 603.2c); who attacks and who is attacked (CR 508.3); tap or untap (CR 608.2d). */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { dealCombatDamage, declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { settle } from "../../src/rules/cr100_game_concepts/priority";
import { setAgent } from "./agent_util";
import { activate, cast, enter, life, mainPhase, names, onBoard, resolveAll } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./players_together_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

/** The active player attacks: these creatures, these players. How many abilities triggered. */
function attack(b: RealBoard, attackers: [GameObject, number][], more: Record<string, unknown> = {}): number {
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  setAgent(b.game, b.game.activePlayer, { declareAttackers: () => new Map(attackers.map(([obj, pid]) => [obj.id, pid])), ...more });
  declareAttackers(b.game);
  settle(b.game);
  const triggered = b.game.stack.length;
  resolveAll(b);
  return triggered;
}
function damage(b: RealBoard): number {
  b.game.step = Step.COMBAT_DAMAGE;
  dealCombatDamage(b.game);
  settle(b.game);
  const triggered = b.game.stack.length;
  resolveAll(b);
  return triggered;
}
const tokens = (b: RealBoard, name: string): number => b.game.battlefield.filter((id) => b.chars(b.game.objects.get(id)!).name === name).length;

describe("one or more opponents", () => {
  it("combat damage to two players at once: The Destined Thief once, a creature that says 'a player' twice", () => {
    const b = mainPhase(3);
    b.play("The Destined Thief", 0);
    const bears = b.play("Grizzly Bears", 0);
    const giant = b.play("Hill Giant", 0);
    attack(b, [[bears, 1], [giant, 2]]);
    expect(damage(b)).toBe(1);
  });

  it("life lost to two creatures at once is lost once, with the total (Exquisite Blood); once for each player", () => {
    const b = mainPhase(3);
    b.play("Exquisite Blood", 0);
    const bears = b.play("Grizzly Bears", 0);
    const giant = b.play("Hill Giant", 0);
    attack(b, [[bears, 1], [giant, 1]]);
    expect([damage(b), life(b)]).toEqual([1, [45, 35, 40]]);
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    cast(b, "Blood Tithe");
    expect(life(b)).toEqual([45 + 6 + 6, 32, 37]);
  });

  it("Emet-Selch of the Third Seat: one trigger for two opponents, once each turn, and the spell is exiled", () => {
    const b = mainPhase(3);
    b.play("Emet-Selch of the Third Seat", 0);
    const bolt = b.graveyard("Lightning Bolt", 0);
    cast(b, "Blood Tithe", { targets: [[bolt.id]], more: { chooseTargets: (_: unknown, __: unknown, source: number) => (b.game.objects.get(source) !== undefined && b.chars(b.game.objects.get(source)!).name.startsWith("Emet") ? [[bolt.id]] : [[-2]]) } });
    expect(names(b, b.game.exile)).toEqual(["Lightning Bolt"]);
    expect(life(b)).toEqual([46, 34, 37]);
  });

  it("Fblthp, Impossibly Lost: two cards and back into the library, and no win while it holds cards", () => {
    const b = mainPhase(3);
    b.play("Fblthp, Impossibly Lost", 0);
    const bears = b.play("Grizzly Bears", 0);
    const giant = b.play("Hill Giant", 0);
    attack(b, [[bears, 1], [giant, 2]]);
    expect(damage(b)).toBe(1);
    expect([player(b.game, 0).hand.length, player(b.game, 0).library.length, onBoard(b, "Fblthp, Impossibly Lost"), b.game.gameOver]).toEqual([2, 4, undefined, false]);
  });

  it("Fblthp wins on an empty library", () => {
    const b = mainPhase(2);
    b.play("Fblthp, Impossibly Lost", 0);
    const bears = b.play("Grizzly Bears", 0);
    player(b.game, 0).library.length = 1;
    attack(b, [[bears, 1]]);
    damage(b);
    expect([b.game.gameOver, player(b.game, 1).hasLost || b.game.winners.includes(0)]).toEqual([true, true]);
  });

  it("Nelly Borca: you and the attackers' controller each draw one", () => {
    const b = mainPhase(3);
    b.play("Nelly Borca, Impulsive Accuser", 0);
    b.game.activePlayer = 1;
    const bears = b.play("Grizzly Bears", 1);
    const giant = b.play("Hill Giant", 1);
    attack(b, [[bears, 2], [giant, 2]]);
    expect(damage(b)).toBe(1);
    expect([0, 1, 2].map((p) => player(b.game, p).hand.length)).toEqual([1, 1, 0]);
  });
});

describe("a player attacks", () => {
  it("Jolene: one Treasure for the attacker, however many opponents; none for attacking you", () => {
    const b = mainPhase(4);
    b.play("Jolene, the Plunder Queen", 0);
    b.game.activePlayer = 1;
    const [x, y, z] = [b.play("Grizzly Bears", 1), b.play("Hill Giant", 1), b.play("Runeclaw Bear", 1)];
    expect(attack(b, [[x, 2], [y, 3], [z, 0]])).toBe(1);
    const treasure = onBoard(b, "Treasure Token")!;
    expect([tokens(b, "Treasure Token"), treasure.controller]).toEqual([1, 1]);
  });

  it("Breena: only for an opponent with more life than another; the attacker draws", () => {
    for (const [lives, draws] of [[[40, 40, 30, 20], [0, 1, 0, 0]], [[40, 40, 20, 30], [0, 0, 0, 0]]] as const) {
      const b = mainPhase(4);
      b.play("Breena, the Demagogue", 0);
      lives.forEach((n, p) => { player(b.game, p).life = n; });
      b.game.activePlayer = 1;
      const bears = b.play("Grizzly Bears", 1);
      attack(b, [[bears, 2]]);
      expect([0, 1, 2, 3].map((p) => player(b.game, p).hand.length)).toEqual(draws);
      expect(onBoard(b, "Breena, the Demagogue")!.counters.get("+1/+1") ?? 0).toBe(draws[1] * 2);
    }
  });

  it("Combat Calligrapher: the attacker's Inkling attacks the same opponent", () => {
    const b = mainPhase(3);
    b.play("Combat Calligrapher", 0);
    b.game.activePlayer = 1;
    const bears = b.play("Grizzly Bears", 1);
    attack(b, [[bears, 2]]);
    const inkling = onBoard(b, "Inkling Token")!;
    expect([inkling.controller, inkling.tapped, (b.game.combat as { attacking: Map<number, number> } | null)?.attacking.get(inkling.id)]).toEqual([1, true, 2]);
  });

  it("Curse of Chaos: whoever attacks the enchanted player may discard, then draws", () => {
    const b = mainPhase(3);
    const curse = b.play("Curse of Chaos", 0);
    curse.attachedPlayer = 2;
    b.game.activePlayer = 1;
    const bears = b.play("Grizzly Bears", 1);
    b.hand("Hill Giant", 1);
    attack(b, [[bears, 2]], { chooseMay: () => true });
    expect([names(b, player(b.game, 1).graveyard), names(b, player(b.game, 1).hand)]).toEqual([["Hill Giant"], ["Mountain"]]);
  });
});

describe("tap or untap", () => {
  it("does whichever changes something, and the one asked for", () => {
    const b = mainPhase();
    const theirs = b.play("Hill Giant", 1);
    enter(b, "Pestermite", [[theirs.id]]);
    expect(theirs.tapped).toBe(true);
    cast(b, "Twitch", { targets: [[theirs.id]] });
    expect(theirs.tapped).toBe(false);
    cast(b, "Twitch", { targets: [[theirs.id]], more: { chooseModes: () => [1] } });
    expect(theirs.tapped).toBe(false); // untapped what was untapped
  });

  it("Hidden Strings: two different permanents", () => {
    const b = mainPhase();
    const [one, two] = [b.play("Hill Giant", 1), b.play("Grizzly Bears", 1)];
    cast(b, "Hidden Strings", { targets: [[one.id], [two.id]] });
    expect([one.tapped, two.tapped]).toEqual([true, true]);
  });

  it("Besmirch: gained, hasty, untapped and goaded", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    giant.tapped = true;
    cast(b, "Besmirch", { targets: [[giant.id]] });
    expect([giant.controller, giant.tapped, giant.goadedBy.size]).toEqual([0, false, 1]);
  });
});

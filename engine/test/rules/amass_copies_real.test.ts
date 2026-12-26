/** Amass, token copies with exceptions, the greatest and the least, and what a turn's events are asked about, on real cards. */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import { addCounters, type GameObject } from "../../src/kernel/gameobject";
import { Phase, Step, Supertype, Zone } from "../../src/kernel/enums";
import { playerTarget } from "../../src/kernel/ids";
import { hasSubtype, hasSupertype } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { newCombat } from "../../src/rules/cr500_turn_structure/combat";
import { castSpell } from "../../src/rules/cr600_spells_and_abilities/casting";
import { newManaPool } from "../../src/rules/cr100_game_concepts/mana_pool";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { activate, aim, cast, enter, fire, life, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./amass_copies_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);
const field = (b: RealBoard): string[] => names(b, b.game.battlefield);
const all = (b: RealBoard, name: string): GameObject[] => b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => b.chars(o).name === name);
/** A spell the opponent has cast, still on the stack; back to player 0. */
function theirSpell(b: RealBoard, name: string): GameObject {
  const card = b.hand(name, 1);
  mana(b, 1);
  b.game.activePlayer = 1;
  b.game.priorityPlayer = 1;
  const spell = castSpell(b.game, 1, legalActions(b.game, 1).find((a) => a.source === card.id)!);
  b.game.activePlayer = 0;
  return spell;
}
const upkeep = (b: RealBoard, pid: number): void => {
  b.game.activePlayer = pid;
  fire(b, EventKind.UPKEEP, { player: pid });
  b.game.activePlayer = 0;
};

describe("amass (CR 701.47a)", () => {
  it("makes a 0/0 Army when you have none, and then grows that one", () => {
    const b = mainPhase();
    expect(cast(b, "Relentless Advance")).toBe(true);
    const army = onBoard(b, "Zombie Army Token")!;
    expect(size(b, army)).toEqual([3, 3]);
    // "Amass Orcs 2": the same Army, which becomes an Orc in addition to its other types.
    expect(cast(b, "Swarming of Moria")).toBe(true);
    const armies = b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => hasSubtype(b.chars(o), "Army"));
    expect(armies.map((o) => o.id)).toEqual([army.id]);
    expect(size(b, army)).toEqual([5, 5]);
    expect([hasSubtype(b.chars(army), "Orc"), hasSubtype(b.chars(army), "Zombie")]).toEqual([true, true]);
  });
});

describe("your next upkeep", () => {
  it("Slaughter Pact: yours and nobody else's, and you lose if you can't pay", () => {
    const b = mainPhase();
    const target = b.play("Hill Giant", 1);
    expect(cast(b, "Slaughter Pact", { targets: [[target.id]] })).toBe(true);
    expect(field(b)).toEqual([]);
    player(b.game, 0).manaPool = newManaPool(); // nothing left to pay with
    upkeep(b, 1);
    expect(player(b.game, 0).hasLost).toBe(false);
    upkeep(b, 0);
    expect(player(b.game, 0).hasLost).toBe(true);
  });

  it("Arcane Denial: its controller may draw up to two, and you draw one, at the next turn's upkeep", () => {
    const b = mainPhase();
    const spell = theirSpell(b, "Hill Giant");
    expect(cast(b, "Arcane Denial", { targets: [[spell.id]] })).toBe(true);
    const before = b.game.players.map((p) => p.hand.length);
    aim(b, [], 1, { chooseUpTo: () => 2, chooseOptional: () => true });
    upkeep(b, 1);
    expect(b.game.players.map((p, i) => p.hand.length - before[i]!)).toEqual([1, 2]);
    upkeep(b, 0);
    expect(b.game.players.map((p, i) => p.hand.length - before[i]!)).toEqual([1, 2]);
  });
});

describe("the greatest and the least", () => {
  it("Soul Shatter: each opponent's own greatest mana value, ties included", () => {
    const b = mainPhase(3);
    b.play("Shivan Dragon", 0);
    b.play("Grizzly Bears", 1);
    b.play("Hill Giant", 1);
    b.play("Grizzly Bears", 2);
    expect(cast(b, "Soul Shatter")).toBe(true);
    expect(field(b)).toEqual(["Grizzly Bears", "Shivan Dragon"]);
    expect(b.game.objects.get(onBoard(b, "Grizzly Bears")!.id)!.controller).toBe(1);
  });

  it("Wretched Banquet: only while the target has the least power, or is tied for it", () => {
    for (const [mine, left] of [["Hill Giant", ["Hill Giant"]], ["Grizzly Bears", ["Grizzly Bears"]], ["Elvish Visionary", ["Elvish Visionary", "Grizzly Bears"]]] as const) {
      const b = mainPhase();
      b.play(mine);
      const target = b.play("Grizzly Bears", 1);
      expect(cast(b, "Wretched Banquet", { targets: [[target.id]] })).toBe(true);
      expect(field(b)).toEqual(left);
    }
  });

  it("Drop of Honey: destroys the creature with the least power, one of the tied", () => {
    const b = mainPhase();
    b.play("Drop of Honey");
    b.play("Hill Giant");
    b.play("Grizzly Bears", 1);
    b.play("Grizzly Bears", 1);
    upkeep(b, 0);
    expect(field(b)).toEqual(["Drop of Honey", "Grizzly Bears", "Hill Giant"]);
  });
});

describe("up to X", () => {
  it("Boundless Realms: as many as you have lands, tapped", () => {
    const b = mainPhase();
    for (let i = 0; i < 2; i += 1) b.play("Mountain");
    expect(cast(b, "Boundless Realms")).toBe(true);
    const lands = all(b, "Mountain");
    expect([lands.length, lands.filter((o) => o.tapped).length]).toEqual([4, 2]);
  });
});

describe("this turn", () => {
  it("Idol of Oblivion: only once you've created a token", () => {
    const b = mainPhase();
    const idol = b.play("Idol of Oblivion");
    const usable = (): number => legalActions(b.game, 0).filter((a) => a.source === idol.id).length;
    expect(usable()).toBe(0);
    expect(cast(b, "Relentless Advance")).toBe(true);
    player(b.game, 0).manaPool = newManaPool(); // not enough for its other ability
    expect(usable()).toBe(1);
  });

  it("Predatory Advantage: asks whether that opponent cast a creature spell", () => {
    for (const [spell, lizards] of [[null, 1], ["Grizzly Bears", 0], ["Mind Rot", 1]] as const) {
      const b = mainPhase();
      b.play("Predatory Advantage");
      b.game.activePlayer = 1;
      if (spell !== null) expect(cast(b, spell, { pid: 1, targets: spell === "Mind Rot" ? [[playerTarget(0)]] : [] })).toBe(true);
      fire(b, EventKind.END_STEP, { player: 1 });
      expect(all(b, "Lizard Token").length).toBe(lizards);
    }
  });
});

describe("who gets it", () => {
  it("Harmless Offering gives it away; Homeward Path gives it back", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears");
    expect(cast(b, "Harmless Offering", { targets: [[playerTarget(1)], [bears.id]] })).toBe(true);
    expect(b.game.objects.get(bears.id)!.controller).toBe(1);
    const path = b.play("Homeward Path");
    expect(activate(b, path, {}, 1) || activate(b, path)).toBe(true);
    resolveAll(b);
    expect(b.game.objects.get(bears.id)!.controller).toBe(0);
  });

  it("Remand: into its owner's hand, not the graveyard, and you draw", () => {
    const b = mainPhase();
    const spell = theirSpell(b, "Hill Giant");
    const [mine, theirs] = b.game.players.map((p) => p.hand.length) as [number, number];
    expect(cast(b, "Remand", { targets: [[spell.id]] })).toBe(true);
    expect([names(b, player(b.game, 1).graveyard), player(b.game, 1).hand.length - theirs, player(b.game, 0).hand.length - mine]).toEqual([[], 1, 1]);
  });

  it("Reality Shift: the creature's controller manifests, from their own library", () => {
    const b = mainPhase();
    const target = b.play("Grizzly Bears", 1);
    const [mine, theirs] = b.game.players.map((p) => p.library.length) as [number, number];
    expect(cast(b, "Reality Shift", { targets: [[target.id]] })).toBe(true);
    expect(b.game.players.map((p) => p.library.length)).toEqual([mine, theirs - 1]);
    const made = b.game.objects.get(b.game.battlefield[0]!)!;
    expect([b.game.battlefield.length, made.controller, size(b, made)]).toEqual([1, 1, [2, 2]]);
  });

  it("Victimize: only if you sacrificed, and the two chosen come back tapped", () => {
    for (const has of [true, false]) {
      const b = mainPhase();
      const [giant, bears] = [b.graveyard("Hill Giant"), b.graveyard("Grizzly Bears")];
      if (has) b.play("Elvish Visionary");
      expect(cast(b, "Victimize", { targets: [[giant.id, bears.id]] })).toBe(true);
      expect(field(b)).toEqual(has ? ["Grizzly Bears", "Hill Giant"] : []);
      expect(b.game.battlefield.every((id) => b.game.objects.get(id)!.tapped)).toBe(true);
    }
  });

  it("Reconnaissance: removed from combat and untapped (CR 506.4)", () => {
    const b = mainPhase();
    const [recon, bears] = [b.play("Reconnaissance"), b.play("Grizzly Bears")];
    const combat = newCombat();
    b.game.combat = combat as never;
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_BLOCKERS;
    combat.attacking.set(bears.id, 1);
    bears.tapped = true;
    expect(activate(b, recon, { targets: [[bears.id]] })).toBe(true);
    expect([combat.attacking.size, b.game.objects.get(bears.id)!.tapped]).toEqual([0, false]);
  });
});

describe("token copies", () => {
  it("Rite of Replication: one token, or five of them when kicked", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    expect(cast(b, "Rite of Replication", { targets: [[giant.id]] })).toBe(true);
    expect(all(b, "Hill Giant").map((o) => o.controller).sort()).toEqual([0, 1]);
    // Its additional cost, offered as another way to cast it (CR 702.33a).
    const card = b.hand("Rite of Replication");
    mana(b);
    const kicked = legalActions(b.game, 0).find((a) => a.source === card.id && a.additionalCosts.length > 0)!;
    castSpell(b.game, 0, { ...kicked, targets: [[giant.id]] });
    resolveAll(b);
    expect(all(b, "Hill Giant").length).toBe(7);
  });

  it("The Jolly Balloon Man: a 1/1 that is red and a Balloon besides what it was (CR 707.9b)", () => {
    const b = mainPhase();
    const man = b.play("The Jolly Balloon Man");
    const air = b.play("Air Elemental");
    expect(activate(b, man, { targets: [[air.id]] })).toBe(true);
    const token = all(b, "Air Elemental").find((o) => o.id !== air.id)!;
    const chars = b.chars(token);
    expect([size(b, token), chars.colors, hasSubtype(chars, "Balloon"), hasSubtype(chars, "Elemental")]).toEqual([[1, 1], 2 | 8, true, true]);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(all(b, "Air Elemental").map((o) => o.id)).toEqual([air.id]);
  });

  it("Hashaton: a tapped 4/4 black Zombie, in place of its own colours and creature types (CR 205.1a)", () => {
    const b = mainPhase();
    b.play("Hashaton, Scarab's Fist");
    for (const id of [...player(b.game, 0).hand]) moveObject(b.game, b.game.objects.get(id)!, Zone.EXILE);
    b.hand("Air Elemental");
    mana(b);
    aim(b, [], 0, { chooseOptional: () => true });
    b.game.activePlayer = 1;
    expect(cast(b, "Mind Rot", { pid: 1, targets: [[playerTarget(0)]] })).toBe(true);
    const token = onBoard(b, "Air Elemental")!;
    const chars = b.chars(token);
    expect([size(b, token), token.tapped, chars.colors, hasSubtype(chars, "Zombie"), hasSubtype(chars, "Elemental")]).toEqual([[4, 4], true, 4, true, false]);
  });

  it("Skyclave Relic: two tapped copies of itself, only when kicked", () => {
    const b = mainPhase();
    enter(b, "Skyclave Relic");
    expect(all(b, "Skyclave Relic").length).toBe(1);
    const card = b.hand("Skyclave Relic");
    mana(b);
    castSpell(b.game, 0, legalActions(b.game, 0).find((a) => a.source === card.id && a.additionalCosts.length > 0)!);
    resolveAll(b);
    expect(all(b, "Skyclave Relic").map((o) => o.tapped)).toEqual([false, false, true, true]);
  });

  it("Echocasting Symposium: the player targeted gets it", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears");
    expect(cast(b, "Echocasting Symposium", { targets: [[playerTarget(1)], [bears.id]] })).toBe(true);
    expect(all(b, "Grizzly Bears").map((o) => o.controller).sort()).toEqual([0, 1]);
  });

  it("Adagia: legendary besides, whatever it copies", () => {
    const b = mainPhase();
    const [adagia, ring] = [b.play("Adagia, Windswept Bastion"), b.play("Sol Ring")];
    addCounters(adagia, "charge", 12);
    b.game.epoch += 1;
    expect(activate(b, adagia, { targets: [[ring.id]] })).toBe(true);
    const token = all(b, "Sol Ring").find((o) => o.id !== ring.id)!;
    expect(hasSupertype(b.chars(token), Supertype.LEGENDARY)).toBe(true);
  });
});

describe("attacking that player or a planeswalker they control", () => {
  it("Adeline: one Human for each opponent, attacking what its controller chooses (CR 508.4)", () => {
    const b = mainPhase(3);
    const adeline = b.play("Adeline, Resplendent Cathar");
    const jace = b.play("Jace Beleren", 1);
    addCounters(jace, "loyalty", 3);
    const combat = newCombat();
    b.game.combat = combat as never;
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    combat.attacking.set(adeline.id, 1);
    aim(b, [], 0, { chooseAttacked: (_g: unknown, _p: number, _o: unknown, _d: number, walkers: GameObject[]) => walkers[0] });
    fire(b, EventKind.ATTACKERS_DECLARED, { player: 0, amount: 1 });
    const humans = all(b, "Human Token");
    expect(humans.map((o) => combat.attacking.get(o.id)).sort()).toEqual([1, 2]);
    expect(humans.map((o) => combat.attackingPermanent.get(o.id) ?? null)).toEqual([jace.id, null]);
    expect(humans.every((o) => o.tapped)).toBe(true);
    expect(life(b).length).toBe(3);
  });
});

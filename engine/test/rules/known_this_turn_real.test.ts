/** What a cost consumed, what came to a graveyard this turn, who cast what entered; and blocking "except by". */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Phase, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { attach } from "../../src/rules/cr100_game_concepts/actions";
import { dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { canBlock, enterAttacking } from "../../src/rules/cr500_turn_structure/combat";
import { moveObject } from "../../src/rules/zones";
import { activate, cast, dies, enter, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./known_this_turn_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

const named = (b: RealBoard, name: string): GameObject[] => b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => b.chars(o).name === name);

describe("what the cost consumed (CR 608.2h)", () => {
  it("Nasty End: three cards for a legendary creature, two for another", () => {
    for (const [victim, drawn] of [["Isamaru, Hound of Konda", 3], ["Grizzly Bears", 2]] as const) {
      const b = mainPhase();
      b.play(victim, 0);
      cast(b, "Nasty End");
      expect([player(b.game, 0).hand.length, onBoard(b, victim)]).toEqual([drawn, undefined]);
    }
  });
  it("Moria Scavenger: an Army only for a creature card", () => {
    for (const [card, army] of [["Grizzly Bears", 1], ["Forest", 0]] as const) {
      const b = mainPhase();
      const scavenger = b.play("Moria Scavenger", 0);
      scavenger.summoningSick = false;
      b.hand(card);
      expect(activate(b, scavenger)).toBe(true);
      expect(b.game.battlefield.filter((id) => b.chars(b.game.objects.get(id)!).typeLine.subtypes.includes("Army"))).toHaveLength(army);
    }
  });
});

describe("this turn", () => {
  it("Abyssal Harvester takes a creature card that came to a graveyard this turn, not one from before", () => {
    const b = mainPhase();
    const harvester = b.play("Abyssal Harvester", 0);
    harvester.summoningSick = false;
    const old = moveObject(b.game, b.hand("Hill Giant", 1), Zone.GRAVEYARD);
    b.game.turn += 1;
    dies(b, b.play("Grizzly Bears", 1));
    const fresh = player(b.game, 1).graveyard[player(b.game, 1).graveyard.length - 1]!;
    mana(b);
    b.game.priorityPlayer = 0;
    expect(activate(b, harvester, { targets: [[old.id]] })).toBe(false);
    expect(activate(b, harvester, { targets: [[fresh]] })).toBe(true);
    const copy = onBoard(b, "Grizzly Bears");
    expect([copy?.controller, b.chars(copy!).typeLine.subtypes]).toEqual([0, ["Bear", "Nightmare"]]);
  });
  it("Gingerbrute can't be blocked except by creatures with haste", () => {
    const b = mainPhase();
    const brute = b.play("Gingerbrute", 0);
    const bears = b.play("Grizzly Bears", 1);
    const raptor = b.play("Raging Goblin", 1);
    expect(canBlock(b.game, bears, brute)).toBe(true);
    expect(activate(b, brute)).toBe(true);
    expect([canBlock(b.game, bears, brute), canBlock(b.game, raptor, brute)]).toEqual([false, true]);
  });
});

describe("other than the one just named (CR 608.2c)", () => {
  it("Abyssal Harvester exiles the Nightmare tokens it made before, not the new one", () => {
    const b = mainPhase();
    const harvester = b.play("Abyssal Harvester", 0);
    const made: string[][] = [];
    for (const name of ["Grizzly Bears", "Hill Giant"]) {
      harvester.summoningSick = false;
      harvester.tapped = false;
      dies(b, b.play(name, 1));
      expect(activate(b, harvester, { targets: [[player(b.game, 1).graveyard[0]!]] })).toBe(true);
      made.push(names(b, b.game.battlefield.filter((id) => id !== harvester.id)));
    }
    expect(made).toEqual([["Grizzly Bears"], ["Hill Giant"]]);
  });
  it("Kusari-Gama: that much to each other creature the defending player controls, not again to the blocker", () => {
    const b = mainPhase();
    const mine = b.play("Hill Giant", 0);
    attach(b.game, b.play("Kusari-Gama", 0), mine);
    const blocker = b.play("Darksteel Colossus", 1);
    const other = b.play("Darksteel Colossus", 1);
    b.game.phase = Phase.COMBAT;
    enterAttacking(b.game, mine, { defender: 1 });
    (b.game.combat as unknown as { blocking: Map<number, number[]> }).blocking.set(blocker.id, [mine.id]);
    dealDamage(b.game, blocker, 3, { source: mine.id, sourceController: 0 });
    resolveAll(b);
    expect([blocker.damage, other.damage]).toEqual([3, 3]);
  });
});

describe("whether, and by whom, it was cast", () => {
  it("Preston copies a creature that wasn't cast", () => {
    const b = mainPhase();
    b.play("Preston, the Vanisher", 0);
    cast(b, "Hill Giant");
    expect(named(b, "Hill Giant")).toHaveLength(1);
    enter(b, "Grizzly Bears");
    expect(named(b, "Grizzly Bears").map((o) => size(b, o))).toEqual([[2, 2], [0, 1]]);
  });
  it("Zacama untaps the lands only if cast", () => {
    for (const how of ["cast", "put"]) {
      const b = mainPhase();
      const forest = b.play("Forest", 0);
      forest.tapped = true;
      if (how === "cast") cast(b, "Zacama, Primal Calamity");
      else enter(b, "Zacama, Primal Calamity");
      expect(forest.tapped).toBe(how !== "cast");
    }
  });
});

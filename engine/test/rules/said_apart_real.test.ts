/** What one sentence says of another: "if you don't", "instead", "that much", "from each graveyard", each about the right thing (CR 608.2c). */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { invalidateAllCharacteristics } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import { ActionKind } from "../../src/rules/cr100_game_concepts/priority";
import { newCombat } from "../../src/rules/cr500_turn_structure/combat";
import { legalActions } from "../../src/rules/legality";
import { poolTotal } from "../../src/rules/mana/pool";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, aim, cast, enter, fire, mainPhase, mana, names, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./said_apart_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const count = (b: RealBoard, name: string): number => names(b, b.game.battlefield).filter((n) => n === name).length;
const top = (b: RealBoard, name: string, pid = 0): GameObject => moveObject(b.game, b.hand(name, pid), Zone.LIBRARY, { toTop: true });
const library = (b: RealBoard, pid = 0): string[] => b.game.players[pid]!.library.map((id) => names(b, [id])[0]!);
const inHand = (b: RealBoard, pid = 0): string[] => names(b, b.game.players[pid]!.hand);
const yes = { chooseOptional: () => true, choosePay: () => true };
const no = { chooseOptional: () => false, choosePay: () => false };

describe("if you don't", () => {
  it("puts a card that couldn't be cast on the bottom too (Descendants' Path)", () => {
    const b = mainPhase();
    b.play("Descendants' Path", 0);
    top(b, "Giant Growth");
    fire(b, EventKind.UPKEEP, { player: 0 });
    expect(library(b).at(-1)).toBe("Giant Growth");
  });

  it("makes a Goblin when the card is no land (Rulik Mons)", () => {
    for (const [card, goblins] of [["Giant Growth", 1], ["Forest", 0]] as const) {
      const b = mainPhase();
      setAgent(b.game, 0, yes);
      const rulik = b.play("Rulik Mons, Warren Chief", 0);
      top(b, card);
      fire(b, EventKind.ATTACKS, { objectId: rulik.id, player: 0, amount: 1 });
      expect(count(b, "Goblin Token")).toBe(goblins);
      expect(count(b, "Forest")).toBe(1 - goblins);
    }
  });

  it("makes an Insect when nothing was paid (Springheart Nantuko)", () => {
    const b = mainPhase();
    setAgent(b.game, 0, no);
    b.play("Springheart Nantuko", 0);
    enter(b, "Forest");
    expect(count(b, "Insect Token")).toBe(1);
  });
});

describe("instead", () => {
  it("returns it to hand when you'd rather not (Sweep Away, Whirlpool Whelm)", () => {
    for (const wanted of [true, false]) {
      const b = mainPhase();
      setAgent(b.game, 0, wanted ? yes : no);
      const bears = b.play("Grizzly Bears", 1);
      const combat = newCombat();
      combat.attacking.set(bears.id, 0);
      combat.controllers.set(bears.id, 1);
      b.game.combat = combat;
      cast(b, "Sweep Away", { targets: [[bears.id]], more: wanted ? yes : no });
      expect(library(b, 1)[0] === "Grizzly Bears").toBe(wanted);
      expect(inHand(b, 1).includes("Grizzly Bears")).toBe(!wanted);
    }
    for (const mine of ["Colossal Dreadmaw", "Forest"]) {
      const b = mainPhase();
      setAgent(b.game, 0, yes);
      const bears = b.play("Grizzly Bears", 1);
      top(b, mine);
      top(b, "Giant Growth", 1);
      cast(b, "Whirlpool Whelm", { targets: [[bears.id]], more: yes });
      expect(library(b, 1).includes("Grizzly Bears")).toBe(mine === "Colossal Dreadmaw");
      expect(inHand(b, 1).includes("Grizzly Bears")).toBe(mine === "Forest");
    }
  });

  it("deals the other amount to the same target (Lithomantic Barrage)", () => {
    for (const [name, damage] of [["Serra Angel", 5], ["Colossal Dreadmaw", 1]] as const) {
      const b = mainPhase();
      const it = b.play(name, 1);
      cast(b, "Lithomantic Barrage", { targets: [[it.id]] });
      expect(it.zone === Zone.BATTLEFIELD ? it.damage : 5).toBe(damage);
    }
  });

  it("makes as many Blood as the Angel was tough (Shilgengar)", () => {
    const b = mainPhase();
    const shilgengar = b.play("Shilgengar, Sire of Famine", 0);
    for (const [name, blood] of [["Serra Angel", 4], ["Grizzly Bears", 5]] as const) {
      const given = b.play(name, 0);
      activate(b, shilgengar, { more: { chooseSacrifice: () => [given.id] } });
      expect(count(b, "Blood Token")).toBe(blood);
    }
  });
});

describe("what is meant", () => {
  it("exiles one card from each graveyard (King Narfi's Betrayal)", () => {
    const b = mainPhase();
    setAgent(b.game, 0, yes);
    for (const pid of [0, 1]) for (const name of ["Grizzly Bears", "Serra Angel"]) b.graveyard(name, pid);
    enter(b, "King Narfi's Betrayal", [], 0, yes);
    const exiled = [...b.game.exile].map((id) => b.game.objects.get(id)!);
    expect(exiled.map((o) => o.owner).sort()).toEqual([0, 1]);
  });

  it("adds as much red mana as the excess (The Last Agni Kai)", () => {
    const b = mainPhase();
    const mine = b.play("Colossal Dreadmaw", 0);
    const theirs = b.play("Grizzly Bears", 1);
    cast(b, "The Last Agni Kai", { targets: [[mine.id], [theirs.id]] });
    expect(poolTotal(b.game.players[0]!.manaPool)).toBe(54 - 2 + 4); // what ``cast`` was given, less its cost
  });

  it("is free only as the first spell of the game (Once Upon a Time)", () => {
    const b = mainPhase();
    const free = (): boolean => legalActions(b.game, 0).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
    let card = b.hand("Once Upon a Time", 0);
    expect(free()).toBe(true);
    cast(b, "Giant Growth", { targets: [[b.play("Grizzly Bears", 0).id]] });
    card = b.hand("Once Upon a Time", 0);
    b.game.players[0]!.manaPool.buckets.clear();
    expect(free()).toBe(false);
  });

  it("gives Primo a counter for each of your lands (Zimone)", () => {
    const b = mainPhase();
    b.play("Zimone, All-Questioning", 0);
    for (let n = 0; n < 4; n += 1) b.play("Forest", 0);
    enter(b, "Forest");
    fire(b, EventKind.END_STEP, { player: 0 });
    const primo = [...b.game.battlefield].map((id) => b.game.objects.get(id)!).find((o) => names(b, [o.id])[0] === "Primo, the Indivisible")!;
    expect(counterCount(primo, "+1/+1")).toBe(5);
  });

  it("plays the card hidden away, not the creature that grew (Collector's Cage)", () => {
    const b = mainPhase();
    setAgent(b.game, 0, yes);
    for (let n = 0; n < 5; n += 1) top(b, "Divination");
    const cage = enter(b, "Collector's Cage", [], 0, yes);
    const grown = b.play("Grizzly Bears", 0);
    b.play("Serra Angel", 0);
    b.play("Colossal Dreadmaw", 0);
    const before = b.game.players[0]!.hand.length;
    cage.tapped = false;
    activate(b, cage, { targets: [[grown.id]], more: yes });
    expect(grown.zone).toBe(Zone.BATTLEFIELD);
    expect(b.game.players[0]!.hand.length).toBe(before + 2);
  });

  it("casts only an instant or sorcery that was face down (Cryptic Pursuit)", () => {
    for (const [name, playable] of [["Divination", true], ["Grizzly Bears", false]] as const) {
      const b = mainPhase();
      b.play("Cryptic Pursuit", 0);
      const hidden = b.play(name, 0);
      hidden.faceDown = true;
      invalidateAllCharacteristics(b.game);
      moveObject(b.game, hidden, Zone.GRAVEYARD);
      resolveAll(b);
      mana(b, 0);
      b.game.priorityPlayer = 0;
      const offered = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.CAST_SPELL);
      expect(offered.length > 0).toBe(playable);
    }
  });

  it("doesn't take a bounced creature for a card that left the graveyard (Living History)", () => {
    for (const [from, power] of [["graveyard", 4], ["battlefield", 2]] as const) {
      const b = mainPhase();
      b.play("Living History", 0);
      const bears = b.play("Grizzly Bears", 0);
      moveObject(b.game, from === "graveyard" ? b.graveyard("Serra Angel", 0) : b.play("Serra Angel", 0), Zone.HAND);
      const combat = newCombat();
      combat.attacking.set(bears.id, 1);
      combat.controllers.set(bears.id, 0);
      b.game.combat = combat;
      aim(b, [[bears.id]]);
      fire(b, EventKind.ATTACKERS_DECLARED, { player: 0, amount: 1 });
      expect(size(b, bears)[0]).toBe(power);
    }
  });
});

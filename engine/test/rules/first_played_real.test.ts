/** Cards that began working on 1 Jan 2027, played for the first time. */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { event, EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import { ObjectKind } from "../../src/kernel/gameobject";
import { attach, mill } from "../../src/rules/cr100_game_concepts/actions";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { perform } from "../../src/rules/cr100_game_concepts/priority";
import { newCombat } from "../../src/rules/cr500_turn_structure/combat";
import { emit } from "../../src/rules/emit";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import cards from "./first_played_real_cards.json";
import { activate, cast, enter, fire, life, mainPhase, mana, names, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";

addRealDocuments(cards as unknown as CardDocument[]);

const board = (b: RealBoard): string[] => names(b, b.game.battlefield);
/** These cards on top of the library, the first on top. */
const stack = (b: RealBoard, pid: number, ...cards: string[]): void => {
  for (const name of [...cards].reverse()) moveObject(b.game, b.hand(name, pid), Zone.LIBRARY, { toTop: true });
};

describe("copies of several things", () => {
  it("Twinflame: one of each chosen creature, hasty, exiled at the end step", () => {
    const b = mainPhase(2);
    const bears = b.play("Grizzly Bears", 0);
    const giant = b.play("Hill Giant", 0);
    cast(b, "Twinflame", { pid: 0, targets: [[bears.id, giant.id]] });
    resolveAll(b);
    expect(board(b)).toEqual(["Grizzly Bears", "Grizzly Bears", "Hill Giant", "Hill Giant"]);
    fire(b, EventKind.END_STEP, { player: 0 });
    resolveAll(b);
    expect(board(b)).toEqual(["Grizzly Bears", "Hill Giant"]);
  });
  it("Kambal, Profiteering Mayor: a tapped copy of each token an opponent made at once, once each turn", () => {
    const b = mainPhase(2);
    b.play("Kambal, Profiteering Mayor", 0);
    b.game.activePlayer = 1;
    cast(b, "Forbidden Friendship", { pid: 1 });
    resolveAll(b);
    const mine = b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => o.controller === 0 && o.kind === ObjectKind.TOKEN);
    expect(names(b, mine.map((o) => o.id))).toEqual(["Dinosaur Token", "Human Soldier Token"]);
    expect(mine.every((o) => o.tapped)).toBe(true);
    expect(life(b)).toEqual([41, 39]);
  });
});

describe("\"one or more\" things, and then \"they\" or \"those\" (CR 603.2c)", () => {
  it("Hedge Shredder: every land card milled at once", () => {
    const b = mainPhase(2);
    b.play("Hedge Shredder", 0);
    stack(b, 0, "Forest", "Grizzly Bears", "Island");
    mill(b.game, 0, 3);
    resolveAll(b);
    expect(board(b)).toEqual(["Forest", "Hedge Shredder", "Island"]);
    expect(names(b, player(b.game, 0).graveyard)).toEqual(["Grizzly Bears"]);
  });
  it("Angelic Guardian: each attacking creature of yours, in one trigger", () => {
    const b = mainPhase(2);
    b.play("Angelic Guardian", 0);
    const two = [b.play("Grizzly Bears", 0), b.play("Hill Giant", 0)];
    const home = b.play("Hill Giant", 0);
    for (const obj of two) emit(b.game, event(EventKind.ATTACKS, { objectId: obj.id, player: 0, amount: 1 }));
    resolveAll(b);
    const safe = (o: { id: number }): boolean => hasKeyword(b.chars(b.game.objects.get(o.id)!), "Indestructible");
    expect([...two, home].map(safe)).toEqual([true, true, false]);
  });
  it("Vulture, Feathered Fiend: a counter on each creature that dealt the damage, one card", () => {
    const b = mainPhase(2);
    const vulture = b.play("Vulture, Feathered Fiend", 0);
    const drake = b.play("Wind Drake", 0);
    const hand = player(b.game, 0).hand.length;
    for (const obj of [vulture, drake]) emit(b.game, event(EventKind.COMBAT_DAMAGE_DEALT, { player: 1, amount: 2, source: obj.id, sourceController: 0 }));
    resolveAll(b);
    expect([vulture, drake].map((o) => b.game.objects.get(o.id)!.counters.get("+1/+1") ?? 0)).toEqual([1, 1]);
    expect(player(b.game, 0).hand).toHaveLength(hand + 1);
  });
});

describe("more of them", () => {
  it("Lightmine Field: two damage to each of two attackers", () => {
    const b = mainPhase(2);
    b.play("Lightmine Field", 1);
    const two = [b.play("Hill Giant", 0), b.play("Hill Giant", 0)];
    const combat = newCombat();
    for (const obj of two) combat.attacking.set(obj.id, 1);
    b.game.combat = combat;
    for (const obj of two) emit(b.game, event(EventKind.ATTACKS, { objectId: obj.id, player: 0, amount: 1 }));
    resolveAll(b);
    expect(two.map((o) => b.game.objects.get(o.id)!.damage)).toEqual([2, 2]);
  });
  it("Heroes in a Half Shell: a counter on each Turtle or Ninja that connected", () => {
    const b = mainPhase(2);
    const heroes = b.play("Heroes in a Half Shell", 0);
    const ninja = b.play("Ninja of the Deep Hours", 0);
    const bears = b.play("Grizzly Bears", 0);
    for (const obj of [heroes, ninja, bears]) emit(b.game, event(EventKind.COMBAT_DAMAGE_DEALT, { player: 1, amount: 2, source: obj.id, sourceController: 0 }));
    resolveAll(b);
    expect([heroes, ninja, bears].map((o) => b.game.objects.get(o.id)!.counters.get("+1/+1") ?? 0)).toEqual([1, 1, 0]);
  });
  it("Mission Briefing: the chosen card can be cast this turn, and is then exiled", () => {
    const b = mainPhase(2);
    b.graveyard("Lightning Bolt", 0);
    cast(b, "Mission Briefing", { pid: 0 });
    mana(b, 0);
    b.game.priorityPlayer = 0;
    const bolt = player(b.game, 0).graveyard.map((id) => b.game.objects.get(id)!).find((o) => names(b, [o.id])[0] === "Lightning Bolt")!;
    const ways = legalActions(b.game, 0).filter((a) => a.source === bolt.id);
    expect(ways.length).toBeGreaterThan(0);
    perform(b.game, 0, { ...ways[0]!, targets: [[-2]] });
    resolveAll(b);
    expect(life(b)).toEqual([40, 37]);
    expect(names(b, player(b.game, 0).graveyard)).not.toContain("Lightning Bolt");
  });
});

describe("what was put into a graveyard this way", () => {
  it("Discerning Taste: life for the greatest power among the creature cards", () => {
    const b = mainPhase(2);
    stack(b, 0, "Sol Ring", "Hill Giant", "Grizzly Bears", "Lightning Bolt");
    cast(b, "Discerning Taste", { pid: 0 });
    resolveAll(b);
    const kept = names(b, player(b.game, 0).hand);
    expect(kept).toHaveLength(1);
    expect(life(b)[0]).toBe(kept[0] === "Hill Giant" ? 42 : 43);
    expect(player(b.game, 0).graveyard).toHaveLength(4);
  });
  it("Starfall Invocation: with no gift, every creature is destroyed and none comes back", () => {
    const b = mainPhase(2);
    b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 1);
    cast(b, "Starfall Invocation", { pid: 0 });
    resolveAll(b);
    expect(board(b)).toEqual([]);
  });
  it("Pinnacle Starcage: a Robot for each exiled card, and it is sacrificed", () => {
    const b = mainPhase(2);
    b.play("Grizzly Bears", 1);
    b.play("Hill Giant", 1);
    b.play("Sol Ring", 0);
    enter(b, "Pinnacle Starcage");
    resolveAll(b);
    expect(board(b)).toEqual(["Hill Giant", "Pinnacle Starcage"]);
    const cage = b.game.battlefield.map((id) => b.game.objects.get(id)!).find((o) => names(b, [o.id])[0] === "Pinnacle Starcage")!;
    activate(b, cage, { pid: 0 });
    resolveAll(b);
    expect(board(b)).toEqual(["Hill Giant", "Robot Token", "Robot Token"]);
    expect(names(b, player(b.game, 1).graveyard)).toEqual(["Grizzly Bears"]);
  });
});

describe("the exiled card, the chosen card, the damage", () => {
  it("Unidentified Hovership: the exiled card's owner manifests dread", () => {
    const b = mainPhase(2);
    const giant = b.play("Hill Giant", 1);
    enter(b, "Unidentified Hovership", [[giant.id]]);
    resolveAll(b);
    expect(board(b)).toEqual(["Unidentified Hovership"]);
    const before = player(b.game, 1).library.length;
    moveObject(b.game, b.game.objects.get(b.game.battlefield[0]!)!, Zone.GRAVEYARD);
    resolveAll(b);
    const made = b.game.battlefield.map((id) => b.game.objects.get(id)!);
    expect(made.map((o) => [o.controller, o.faceDown])).toEqual([[1, true]]);
    expect(player(b.game, 1).library).toHaveLength(before - 2);
    expect(player(b.game, 1).graveyard).toHaveLength(1);
  });
  it("Glamdring: first strike and +1/+0 for each instant and sorcery card in your graveyard", () => {
    const b = mainPhase(2);
    const bears = b.play("Grizzly Bears", 0);
    attach(b.game, b.play("Glamdring", 0), bears);
    b.graveyard("Lightning Bolt", 0);
    b.graveyard("Discerning Taste", 0);
    b.graveyard("Hill Giant", 0);
    b.graveyard("Lightning Bolt", 1);
    expect(size(b, bears)).toEqual([4, 2]);
  });
});

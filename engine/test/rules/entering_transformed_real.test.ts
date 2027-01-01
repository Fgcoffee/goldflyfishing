/** Real cards, played: entering with the back face up, entering attacking, "lesser mana value", and "do this only once each turn". */
import { describe, expect, test } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addCounters } from "../../src/rules/cr100_game_concepts/actions";
import { attackers, declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, aim, cast, dies, enter, fire, life, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import cards from "./entering_transformed_cards.json";

addRealDocuments(cards as never);

const handOf = (b: RealBoard, pid: number): number => player(b.game, pid).hand.length;
const buried = (b: RealBoard, name: string, pid = 0): GameObject => b.graveyard(name, pid);
const count = (obj: GameObject, kind: string): number => obj.counters.get(kind) ?? 0;

/** Player 0 attacks with these, each at the player given; the triggers resolve. */
function attack(b: RealBoard, who: Array<[GameObject, number]>, more: Record<string, unknown> = {}): void {
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  for (const [o] of who) o.summoningSick = false;
  setAgent(b.game, 0, { declareAttackers: () => new Map(who.map(([o, pid]) => [o.id, pid])), ...more });
  declareAttackers(b.game);
  resolveAll(b);
}
const attacked = (b: RealBoard, name: string): number | undefined => {
  const obj = onBoard(b, name);
  return obj === undefined ? undefined : attackers(b.game).get(obj.id);
};

describe("onto the battlefield transformed: with its back face up (CR 712.14a)", () => {
  test("Liliana comes back a planeswalker, with her loyalty, and makes a Zombie", () => {
    const b = mainPhase();
    b.play("Liliana, Heretical Healer // Liliana, Defiant Necromancer", 0);
    dies(b, b.play("Grizzly Bears", 0));
    const liliana = onBoard(b, "Liliana, Defiant Necromancer")!;
    expect(liliana).toBeDefined();
    expect(count(liliana, "loyalty")).toBe(3);
    expect(onBoard(b, "Zombie Token")).toBeDefined();
  });
  test("Fable's third chapter returns the Reflection, which was never a Saga", () => {
    const b = mainPhase();
    const fable = enter(b, "Fable of the Mirror-Breaker // Reflection of Kiki-Jiki");
    addCounters(b.game, fable, "lore", 2);
    resolveAll(b);
    const back = onBoard(b, "Reflection of Kiki-Jiki")!;
    expect(back).toBeDefined();
    expect(count(back, "lore")).toBe(0);
  });
  test("Conqueror's Galleon is exiled and returned at end of combat, not when it attacks", () => {
    const b = mainPhase();
    const galleon = b.play("Conqueror's Galleon // Conqueror's Foothold", 0);
    fire(b, EventKind.ATTACKS, { objectId: galleon.id, player: 1, amount: 1 });
    expect(onBoard(b, "Conqueror's Galleon")).toBeDefined();
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.END_OF_COMBAT;
    fire(b, EventKind.STEP_BEGAN, { player: 0, amount: Step.END_OF_COMBAT });
    expect(onBoard(b, "Conqueror's Galleon")).toBeUndefined();
    expect(onBoard(b, "Conqueror's Foothold")).toBeDefined();
  });
  test("Startled Awake: a sorcery card that enters as a creature", () => {
    const b = mainPhase();
    const card = buried(b, "Startled Awake // Persistent Nightmare");
    expect(activate(b, card)).toBe(true);
    expect(onBoard(b, "Persistent Nightmare")).toBeDefined();
  });
});

describe("exile this, then return it: the same resolution finds the card (CR 400.7j)", () => {
  test("Flickering Spirit comes back a new object", () => {
    const b = mainPhase();
    const flicker = b.play("Flickering Spirit", 0);
    expect(activate(b, flicker)).toBe(true);
    const back = onBoard(b, "Flickering Spirit")!;
    expect(back).toBeDefined();
    expect(back.id).not.toBe(flicker.id);
    expect(b.game.exile).toHaveLength(0);
  });
  test("Aetherling returns at the next end step, not before", () => {
    const b = mainPhase();
    const aetherling = b.play("Aetherling", 0);
    expect(activate(b, aetherling)).toBe(true);
    expect(onBoard(b, "Aetherling")).toBeUndefined();
    b.game.phase = Phase.ENDING;
    b.game.step = Step.END_STEP;
    fire(b, EventKind.END_STEP, { player: 0, amount: Step.END_STEP });
    expect(onBoard(b, "Aetherling")).toBeDefined();
  });
  test("moved in response, it isn't the same object: nothing is exiled or returned (CR 400.7)", () => {
    const b = mainPhase();
    const spirit = b.play("Flickering Spirit", 0);
    mana(b);
    const flicker = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === spirit.id)!;
    perform(b.game, 0, flicker);
    moveObject(b.game, spirit, Zone.GRAVEYARD);
    resolveAll(b);
    expect(onBoard(b, "Flickering Spirit")).toBeUndefined();
    expect(names(b, player(b.game, 0).graveyard)).toEqual(["Flickering Spirit"]);
  });
});

describe("with lesser mana value (CR 603.3d, 608.2b)", () => {
  for (const [name, back] of [["Grizzly Bears", true], ["Attended Knight", false], ["Hill Giant", false]] as const) {
    test(`Jackdaw Savior dies: ${name} ${back ? "comes back" : "can't be chosen"}`, () => {
      const b = mainPhase();
      const savior = b.play("Jackdaw Savior", 0);
      const card = buried(b, name);
      aim(b, [[card.id]]);
      dies(b, savior);
      expect(onBoard(b, name) !== undefined).toBe(back);
    });
  }
  test("the creature with flying that died is what's measured, not Jackdaw Savior", () => {
    const b = mainPhase();
    b.play("Jackdaw Savior", 0);
    const angel = b.play("Serra Angel", 0);
    const giant = buried(b, "Hill Giant");
    aim(b, [[giant.id]]);
    dies(b, angel);
    expect(onBoard(b, "Hill Giant")).toBeDefined();
  });
});

describe("onto the battlefield tapped and attacking (CR 508.4)", () => {
  test("Preeminent Captain's Soldier attacks", () => {
    const b = mainPhase();
    const captain = b.play("Preeminent Captain", 0);
    b.hand("Elite Vanguard", 0);
    attack(b, [[captain, 1]]);
    expect(onBoard(b, "Elite Vanguard")!.tapped).toBe(true);
    expect(attacked(b, "Elite Vanguard")).toBe(1);
  });
  test("Kaalia's Angel attacks the opponent Kaalia attacks", () => {
    const b = mainPhase(3);
    const [bears, kaalia] = [b.play("Grizzly Bears", 0), b.play("Kaalia of the Vast", 0)];
    b.hand("Baneslayer Angel", 0);
    attack(b, [[bears, 1], [kaalia, 2]]);
    expect(onBoard(b, "Baneslayer Angel")!.tapped).toBe(true);
    expect(attacked(b, "Baneslayer Angel")).toBe(2);
  });
  test("Kari Zev's Ragavan attacks", () => {
    const b = mainPhase();
    attack(b, [[b.play("Kari Zev, Skyship Raider", 0), 1]]);
    expect(onBoard(b, "Ragavan")!.tapped).toBe(true);
    expect(attacked(b, "Ragavan")).toBe(1);
  });
  test("Shark Shredder takes a creature card from the damaged player's graveyard, and it attacks that player", () => {
    const b = mainPhase(3);
    const shark = b.play("Shark Shredder, Killer Clone", 0);
    const [theirs, other] = [buried(b, "Hill Giant", 2), buried(b, "Grizzly Bears", 1)];
    attack(b, [[shark, 2]]);
    aim(b, [[other.id]]);
    fire(b, EventKind.COMBAT_DAMAGE_DEALT, { source: shark.id, player: 2, amount: 3, sourceController: 0 });
    expect(onBoard(b, "Grizzly Bears")).toBeUndefined();
    aim(b, [[theirs.id]]);
    fire(b, EventKind.COMBAT_DAMAGE_DEALT, { source: shark.id, player: 2, amount: 3, sourceController: 0 });
    expect(onBoard(b, "Hill Giant")).toMatchObject({ tapped: true, controller: 0 });
    expect(attacked(b, "Hill Giant")).toBe(2);
  });
});

describe("counters players have", () => {
  test("Otharri: a Rebel for each experience counter, all attacking", () => {
    const b = mainPhase();
    const otharri = b.play("Otharri, Suns' Glory", 0);
    const rebels = (): number => names(b, b.game.battlefield).filter((n) => n === "Rebel Token").length;
    attack(b, [[otharri, 1]]);
    expect(rebels()).toBe(1);
    otharri.tapped = false;
    attack(b, [[otharri, 1]]);
    expect(rebels()).toBe(3);
  });
  test("Vishgraz counts the poison counters of all your opponents", () => {
    const b = mainPhase(3);
    const vishgraz = b.play("Vishgraz, the Doomhive", 0);
    const before = size(b, vishgraz);
    player(b.game, 0).poison = 4;
    player(b.game, 1).poison = 2;
    player(b.game, 2).poison = 3;
    fire(b, EventKind.UNTAPPED, { objectId: vishgraz.id });
    expect(size(b, vishgraz)).toEqual([before[0]! + 5, before[1]! + 5]);
  });
});

describe("Do this only once each turn (CR 603.2h)", () => {
  /** Two counters on your creature; the cards drawn for it. */
  const grow = (b: RealBoard, bears: GameObject, yes: boolean): number => {
    const before = handOf(b, 0);
    aim(b, [], 0, { chooseOptional: () => yes });
    fire(b, EventKind.COUNTER_ADDED, { objectId: bears.id, amount: 2, data: ["+1/+1"], source: bears.id, player: 0 });
    return handOf(b, 0) - before;
  };
  test("Terrasymbiosis: declined, it's asked again; taken, it isn't, until the next turn", () => {
    const b = mainPhase();
    b.play("Terrasymbiosis", 0);
    const bears = b.play("Grizzly Bears", 0);
    expect([grow(b, bears, false), grow(b, bears, true), grow(b, bears, true)]).toEqual([0, 2, 0]);
    b.game.turnHistory.clear();
    expect(grow(b, bears, true)).toBe(2);
  });
  test("two of them are two abilities", () => {
    const b = mainPhase();
    b.play("Terrasymbiosis", 0);
    b.play("Terrasymbiosis", 0);
    const bears = b.play("Grizzly Bears", 0);
    expect([grow(b, bears, true), grow(b, bears, true)]).toEqual([4, 0]);
  });
  test("Puca's Covenant: another card, with no more mana value than the counters it had", () => {
    for (const [counters, name, back] of [[2, "Grizzly Bears", true], [1, "Grizzly Bears", false]] as const) {
      const b = mainPhase();
      b.play("Puca's Covenant", 0);
      const giant = b.play("Hill Giant", 0);
      giant.counters.set("+1/+1", counters);
      const card = buried(b, name);
      aim(b, [[card.id]]);
      dies(b, giant);
      expect(names(b, player(b.game, 0).hand).includes(name)).toBe(back);
    }
  });
  test("Puca's Covenant can't return the creature that died", () => {
    const b = mainPhase();
    b.play("Puca's Covenant", 0);
    const bears = b.play("Grizzly Bears", 0);
    bears.counters.set("+1/+1", 3);
    aim(b, [], 0, { chooseTargets: () => [[player(b.game, 0).graveyard[0]!]] });
    dies(b, bears);
    expect(player(b.game, 0).hand).toHaveLength(0);
  });
  test("Riveteers Ascendancy: a lesser card once, tapped", () => {
    const b = mainPhase();
    b.play("Riveteers Ascendancy", 0);
    const [giant, second] = [b.play("Hill Giant", 0), b.play("Hill Giant", 0)];
    const [bears, thopter] = [buried(b, "Grizzly Bears"), buried(b, "Ornithopter")];
    const pay = (obj: GameObject, card: GameObject): boolean => cast(b, "Village Rites", { targets: [[card.id]], more: { chooseObjects: (_g: unknown, _p: number, _e: unknown, all: GameObject[]) => all.filter((o) => o.id === obj.id) } });
    expect(pay(giant, bears)).toBe(true);
    expect(onBoard(b, "Grizzly Bears")!.tapped).toBe(true);
    expect(pay(second, thopter)).toBe(true);
    expect(onBoard(b, "Ornithopter")).toBeUndefined();
  });
});

describe("discover X (CR 701.57a)", () => {
  test("Dinosaur Egg: X is its toughness", () => {
    const b = mainPhase();
    const egg = b.play("Dinosaur Egg", 0);
    const library = player(b.game, 0).library;
    const [giant, bears] = [b.hand("Hill Giant", 0), b.hand("Grizzly Bears", 0)].map((o) => moveObject(b.game, o, Zone.LIBRARY));
    library.splice(0, library.length, giant!.id, bears!.id, ...library.filter((id) => id !== giant!.id && id !== bears!.id));
    const [, toughness] = size(b, egg);
    dies(b, egg);
    expect(onBoard(b, toughness! >= 4 ? "Hill Giant" : "Grizzly Bears")).toBeDefined();
    expect(onBoard(b, toughness! >= 4 ? "Grizzly Bears" : "Hill Giant")).toBeUndefined();
    expect(life(b)).toEqual([40, 40]);
  });
});

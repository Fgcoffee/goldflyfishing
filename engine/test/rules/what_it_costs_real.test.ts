/** Real cards, paid for: what changes the cost of activating an ability, and prices that turn on the target (CR 601.2c-f, 602.2b). */
import { describe, expect, test } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { Zone } from "../../src/kernel/enums";
import { invalidateAllCharacteristics, player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import type { Ability } from "../../src/ir";
import { addMana, manaKind, poolTotal } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { activationManaCost } from "../../src/rules/cr600_spells_and_abilities/activation_costs";
import { legalActions } from "../../src/rules/legality";
import { costText } from "../../src/rules/mana/cost";
import { moveObject } from "../../src/rules/zones";
import { attach } from "../../src/rules/cr100_game_concepts/actions";
import { aim, mainPhase, names, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import cards from "./what_it_costs_cards.json";

addRealDocuments(cards as never);

const W = 1, U = 2, B = 4, G = 16;
/** Exactly this mana: so many colorless, and one of each colour named. */
function has(b: RealBoard, colorless: number, colours: readonly number[] = [], pid = 0): void {
  if (colorless > 0) addMana(player(b.game, pid).manaPool, manaKind(0), colorless);
  for (const colour of colours) addMana(player(b.game, pid).manaPool, manaKind(colour), 1);
}
const left = (b: RealBoard, pid = 0): number => poolTotal(player(b.game, pid).manaPool);

/** What the nth activated ability of this object costs now, for these targets and X. */
function price(b: RealBoard, obj: GameObject, { nth = 0, targets = [], x }: { nth?: number; targets?: number[][]; x?: number } = {}): string {
  const activated = (b.chars(obj).abilities as readonly Ability[]).filter((a) => a.cost != null && (a.cost.components ?? []).length > 0 && !a.additional_cost);
  return costText(activationManaCost(b.game, obj, activated[nth]!, x, targets)) || "{0}";
}
function offered(b: RealBoard, kind: number, id: number, pid = 0) {
  b.game.priorityPlayer = pid;
  return legalActions(b.game, pid).filter((a) => a.kind === kind && a.source === id);
}
/** Cast or activate with the mana there is, the targets picked from those offered. */
function go(b: RealBoard, kind: number, id: number, pick: (candidates: readonly (readonly number[])[]) => number[][], pid = 0): boolean {
  aim(b, [], pid, { chooseTargets: (_g: unknown, _p: unknown, _s: unknown, candidates: readonly (readonly number[])[]) => pick(candidates) });
  const [first] = offered(b, kind, id, pid);
  if (first === undefined) return false;
  const done = perform(b.game, pid, first);
  resolveAll(b);
  return done;
}
const { ACTIVATE_ABILITY, CAST_SPELL } = ActionKind;
const there = (b: RealBoard, name: string): number => names(b, b.game.battlefield).filter((n) => n === name).length;

describe("activated abilities of creatures you control cost less", () => {
  test("Training Grounds: {2} less, never below one mana, and only yours", () => {
    const b = mainPhase();
    const yours = b.play("Walking Ballista", 0);
    const theirs = b.play("Walking Ballista", 1);
    for (const ballista of [yours, theirs]) ballista.counters.set("+1/+1", 2);
    expect(price(b, yours)).toBe("{4}");
    b.play("Training Grounds", 0);
    expect(price(b, yours)).toBe("{2}");
    expect(price(b, theirs)).toBe("{4}");
    b.play("Training Grounds", 0);
    expect(price(b, yours)).toBe("{1}");
    has(b, 1);
    expect(go(b, ACTIVATE_ABILITY, yours.id, () => [])).toBe(true);
    expect([yours.counters.get("+1/+1"), left(b)]).toEqual([3, 0]);
  });
  test("Heartstone is for every creature; a cost with no mana in it gets none", () => {
    const b = mainPhase();
    const theirs = b.play("Walking Ballista", 1);
    theirs.counters.set("+1/+1", 1);
    const elves = b.play("Llanowar Elves", 0);
    b.play("Heartstone", 0);
    expect(price(b, theirs)).toBe("{3}");
    expect(price(b, elves)).toBe("{0}");
  });
  test("Agatha of the Vile Cauldron: {X} less, X her power", () => {
    const b = mainPhase();
    const ballista = b.play("Walking Ballista", 0);
    ballista.counters.set("+1/+1", 1);
    const agatha = b.play("Agatha of the Vile Cauldron", 0);
    expect(price(b, ballista)).toBe("{3}");
    agatha.counters.set("+1/+1", 2);
    invalidateAllCharacteristics(b.game);
    expect(price(b, ballista)).toBe("{1}");
  });
  test("Power Artifact on Basalt Monolith untaps it for {1}", () => {
    const b = mainPhase();
    const monolith = b.play("Basalt Monolith", 0);
    const other = b.play("Basalt Monolith", 0);
    attach(b.game, b.play("Power Artifact", 0), monolith);
    const untap = (obj: GameObject): string => [0, 1].map((nth) => price(b, obj, { nth })).find((cost) => cost !== "{0}")!;
    expect([untap(monolith), untap(other)]).toEqual(["{1}", "{3}"]);
  });
  test("Zirda: abilities you activate that aren't mana abilities, wherever they are of", () => {
    const b = mainPhase();
    b.play("Zirda, the Dawnwaker", 0);
    const collar = b.play("Basilisk Collar", 0);
    expect(price(b, collar)).toBe("{1}");
  });
});

describe("one kind of ability", () => {
  test("Fluctuator makes cycling free, typecycling too", () => {
    const b = mainPhase();
    b.play("Fluctuator", 0);
    const dragon = b.hand("Eternal Dragon", 0);
    expect(offered(b, ACTIVATE_ABILITY, dragon.id)).toHaveLength(1);
    expect(go(b, ACTIVATE_ABILITY, dragon.id, () => [])).toBe(true);
    expect(names(b, player(b.game, 0).graveyard)).toContain("Eternal Dragon");
    // Generic mana only (CR 118.7a): {U} is still {U}.
    expect(price(b, b.hand("Hieroglyphic Illumination", 0))).toBe("{U}");
  });
  test("Bureau Headmaster: equip, yours, and together with Strong Back only on its creature", () => {
    const b = mainPhase();
    const collar = b.play("Basilisk Collar", 0);
    const theirs = b.play("Basilisk Collar", 1);
    const bears = b.play("Grizzly Bears", 0);
    b.play("Bureau Headmaster", 0);
    expect([price(b, collar), price(b, theirs)]).toEqual(["{1}", "{2}"]);
    attach(b.game, b.play("Strong Back", 0), bears);
    expect(price(b, collar, { targets: [[bears.id]] })).toBe("{0}");
    // With no mana at all it can be activated, but only for the creature that makes it free.
    b.play("Fusion Elemental", 0);
    expect(go(b, ACTIVATE_ABILITY, collar.id, ([each]) => [[each![each!.length - 1]!]])).toBe(true);
    expect(collar.attachedTo).toBe(bears.id);
  });
  test("Silver-Fur Master: ninjutsu from the hand", () => {
    const b = mainPhase();
    const ninja = b.hand("Ninja of the Deep Hours", 0);
    expect(price(b, ninja)).toBe("{1}{U}");
    b.play("Silver-Fur Master", 0);
    expect(price(b, ninja)).toBe("{U}");
  });
});

describe("abilities that cost more", () => {
  test("Suppression Field: every activated ability but mana abilities", () => {
    const b = mainPhase();
    const tim = b.play("Prodigal Sorcerer", 1);
    const elves = b.play("Llanowar Elves", 0);
    b.play("Suppression Field", 0);
    expect([price(b, tim), price(b, elves)]).toEqual(["{2}", "{0}"]);
    b.game.activePlayer = 1;
    expect(offered(b, ACTIVATE_ABILITY, tim.id, 1)).toHaveLength(0);
    has(b, 2, [], 1);
    expect(offered(b, ACTIVATE_ABILITY, tim.id, 1)).toHaveLength(1);
  });
  test("Suppression Field and Training Grounds: increases first, then reductions", () => {
    const b = mainPhase();
    const tim = b.play("Prodigal Sorcerer", 0);
    b.play("Training Grounds", 0);
    b.play("Suppression Field", 1);
    expect(price(b, tim)).toBe("{1}");
  });
  test("Oppressive Rays taxes mana abilities as well", () => {
    const b = mainPhase();
    const elves = b.play("Llanowar Elves", 0);
    attach(b.game, b.play("Oppressive Rays", 1), elves);
    expect(price(b, elves)).toBe("{3}");
  });
  test("Kopala: their abilities that target a Merfolk you control", () => {
    const b = mainPhase();
    b.play("Kopala, Warden of Waves", 0);
    const fish = b.play("Merfolk of the Pearl Trident", 0);
    const bears = b.play("Grizzly Bears", 0);
    const tim = b.play("Prodigal Sorcerer", 1);
    const mine = b.play("Prodigal Sorcerer", 0);
    expect([[[fish.id]], [[bears.id]], [[-1]]].map((targets) => price(b, tim, { targets }))).toEqual(["{2}", "{0}", "{0}"]);
    expect(price(b, mine, { targets: [[fish.id]] })).toBe("{0}");
    // Without the mana, the Merfolk isn't among the targets offered.
    const seen: number[] = [];
    b.game.activePlayer = 1;
    expect(go(b, ACTIVATE_ABILITY, tim.id, ([each]) => { seen.push(...each!); return [[bears.id]]; }, 1)).toBe(true);
    expect([seen.includes(fish.id), seen.includes(bears.id)]).toEqual([false, true]);
  });
  test("Tithe Taker: only during its controller's turn", () => {
    const b = mainPhase();
    b.play("Tithe Taker", 0);
    const tim = b.play("Prodigal Sorcerer", 1);
    expect(price(b, tim)).toBe("{1}");
    b.game.activePlayer = 1;
    invalidateAllCharacteristics(b.game);
    expect(price(b, tim)).toBe("{0}");
  });
});

describe("an ability's own price, by its target", () => {
  test("Ghostfire Blade: {2} less for a colorless creature", () => {
    const b = mainPhase();
    const blade = b.play("Ghostfire Blade", 0);
    const thopter = b.play("Ornithopter", 0);
    const bears = b.play("Grizzly Bears", 0);
    expect([thopter, bears].map((c) => price(b, blade, { targets: [[c.id]] }))).toEqual(["{1}", "{3}"]);
    has(b, 1);
    expect(go(b, ACTIVATE_ABILITY, blade.id, ([each]) => { expect(each).toEqual([thopter.id]); return [[thopter.id]]; })).toBe(true);
    expect(size(b, thopter)).toEqual([2, 4]);
  });
  test("Dragonfire Blade: {1} less for each of its colors", () => {
    const b = mainPhase();
    const blade = b.play("Dragonfire Blade", 0);
    const five = b.play("Fusion Elemental", 0);
    const one = b.play("Grizzly Bears", 0);
    const none = b.play("Ornithopter", 0);
    expect([five, one, none].map((c) => price(b, blade, { targets: [[c.id]] }))).toEqual(["{0}", "{3}", "{4}"]);
  });
  test("Belt of Giant Strength: X is the power of the creature it targets", () => {
    const b = mainPhase();
    const belt = b.play("Belt of Giant Strength", 0);
    const wurm = b.play("Worldspine Wurm", 0);
    const bears = b.play("Grizzly Bears", 0);
    expect([wurm, bears].map((c) => price(b, belt, { targets: [[c.id]] }))).toEqual(["{0}", "{8}"]);
  });
  test("Warrior's Blades counts counters; Crown of Gondor asks who is the monarch", () => {
    const b = mainPhase();
    const blades = b.play("Warrior's Blades", 0);
    const bears = b.play("Grizzly Bears", 0);
    bears.counters.set("+1/+1", 2);
    expect(price(b, blades, { targets: [[bears.id]] })).toBe("{1}");
    const crown = b.play("Crown of Gondor", 0);
    expect(price(b, crown)).toBe("{4}");
    player(b.game, 0).isMonarch = true;
    invalidateAllCharacteristics(b.game);
    expect(price(b, crown)).toBe("{1}");
  });
  test("Raft Security Officer, and Wayta for two creatures you control", () => {
    const b = mainPhase();
    const officer = b.play("Raft Security Officer", 0);
    const bears = b.play("Grizzly Bears", 0);
    const wurm = b.play("Worldspine Wurm", 1);
    expect([bears, wurm].map((c) => price(b, officer, { targets: [[c.id]] }))).toEqual(["{1}", "{2}"]);
    const wayta = b.play("Wayta, Trainer Prodigy", 0);
    expect(price(b, wayta, { targets: [[bears.id], [officer.id]] })).toBe("{G}");
    expect(price(b, wayta, { targets: [[bears.id], [wurm.id]] })).toBe("{2}{G}");
  });
  test("Baru, Wurmspeaker: X is the greatest power among your Wurms", () => {
    const b = mainPhase();
    const baru = b.play("Baru, Wurmspeaker", 0);
    expect(price(b, baru)).toBe("{7}{G}");
    b.play("Worldspine Wurm", 0);
    expect(price(b, baru)).toBe("{G}");
  });
  test("Kami of Jealous Thirst: {4}{B} less, colored mana too", () => {
    const b = mainPhase();
    const kami = b.play("Kami of Jealous Thirst", 0);
    expect(price(b, kami)).toBe("{4}{B}");
  });
});

describe("a spell's own price, by its target", () => {
  test("Price of Fame: {2} less for a legendary creature, and with no more than that only such a target", () => {
    const b = mainPhase();
    const hound = b.play("Isamaru, Hound of Konda", 1);
    const bears = b.play("Grizzly Bears", 1);
    const fame = b.hand("Price of Fame", 0);
    has(b, 1, [B]);
    expect(offered(b, CAST_SPELL, fame.id)).toHaveLength(1);
    expect(go(b, CAST_SPELL, fame.id, ([each]) => { expect(each).toEqual([hound.id]); return [[hound.id]]; })).toBe(true);
    expect([there(b, "Isamaru, Hound of Konda"), there(b, "Grizzly Bears"), left(b)]).toEqual([0, 1, 0]);
    const again = b.hand("Price of Fame", 0);
    has(b, 1, [B]);
    expect(offered(b, CAST_SPELL, again.id)).toHaveLength(0);
    has(b, 2);
    expect(go(b, CAST_SPELL, again.id, () => [[bears.id]])).toBe(true);
    expect([there(b, "Grizzly Bears"), left(b)]).toEqual([0, 0]);
  });
  test("Vanish into Eternity: {3} more for a creature", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 1);
    const vanish = b.hand("Vanish into Eternity", 0);
    has(b, 2, [W]);
    expect(offered(b, CAST_SPELL, vanish.id)).toHaveLength(0);
    const collar = b.play("Basilisk Collar", 1);
    expect(go(b, CAST_SPELL, vanish.id, ([each]) => { expect(each).toEqual([collar.id]); return [[collar.id]]; })).toBe(true);
    const again = b.hand("Vanish into Eternity", 0);
    has(b, 5, [W]);
    expect(go(b, CAST_SPELL, again.id, () => [[bears.id]])).toBe(true);
    expect([there(b, "Grizzly Bears"), there(b, "Basilisk Collar"), left(b)]).toEqual([0, 0, 0]);
  });
  test("Savage Stomp asks for a Dinosaur you control, not one of theirs", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    b.play("Worldspine Wurm", 1);
    const stomp = b.hand("Savage Stomp", 0);
    has(b, 0, [G]);
    expect(offered(b, CAST_SPELL, stomp.id)).toHaveLength(0);
    has(b, 2);
    expect(offered(b, CAST_SPELL, stomp.id)).toHaveLength(1);
    expect(bears.zone).toBe(Zone.BATTLEFIELD);
  });
  test("Brush Off: {1}{U} less for an instant or sorcery spell", () => {
    const b = mainPhase();
    const bolt = moveObject(b.game, b.hand("Lightning Bolt", 1), Zone.STACK);
    bolt.controller = 1;
    bolt.targets = [[-1]];
    const brush = b.hand("Brush Off", 0);
    has(b, 1, [U]);
    expect(go(b, CAST_SPELL, brush.id, () => [[bolt.id]])).toBe(true);
    expect(left(b)).toBe(0);
  });
});

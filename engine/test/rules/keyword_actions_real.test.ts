/**
 * Keyword actions carried out as their rules say (CR 701): learn, suspect,
 * endure, time travel, fateseal, clash, forage, collect evidence, behold;
 * goaded and suspected creatures by description; and "for each card revealed
 * this way". On real cards.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addCounters, counterCount } from "../../src/kernel/gameobject";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { goadersOf } from "../../src/rules/cr700_additional_rules/goad";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import { poolTotal } from "../../src/rules/cr100_game_concepts/mana_pool";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, cast, dies, enter, life, mainPhase, mana, names, onBoard, resolveAll, size, untapStepOf } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./keyword_actions_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

const top = (b: RealBoard, name: string, pid: number): GameObject => moveObject(b.game, b.hand(name, pid), Zone.LIBRARY, { toTop: true, toPlayer: pid });
const count = (b: RealBoard, name: string, pid?: number): number =>
  b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => b.chars(o).name === name && (pid === undefined || o.controller === pid)).length;
const handOf = (b: RealBoard, pid = 0): string[] => names(b, player(b.game, pid).hand);
const libraryOf = (b: RealBoard, pid = 0): string[] => player(b.game, pid).library.map((id) => b.chars(b.game.objects.get(id)!).name);

/** Activate its mana ability, with these agent answers. */
function manaAbility(b: RealBoard, obj: GameObject, { more }: { more: Record<string, unknown> }): boolean {
  mana(b);
  b.game.priorityPlayer = 0;
  setAgent(b.game, 0, more);
  const action = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_MANA_ABILITY && a.source === obj.id);
  return action !== undefined && perform(b.game, 0, action);
}

/** Cast a spell and leave it on the stack; the stack object's id. */
function castOnly(b: RealBoard, name: string, pid: number): number {
  const card = b.hand(name, pid);
  mana(b, pid);
  b.game.priorityPlayer = pid;
  setAgent(b.game, pid, {});
  const action = legalActions(b.game, pid).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(perform(b.game, pid, action)).toBe(true);
  return b.game.stack.at(-1)!;
}

function attack(b: RealBoard, pid: number, attackers: [GameObject, number][], more: Record<string, unknown> = {}): void {
  b.game.activePlayer = pid;
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  setAgent(b.game, pid, { declareAttackers: () => new Map(attackers.map(([o, d]) => [o.id, d])), ...more });
  declareAttackers(b.game);
  resolveAll(b);
}

describe("each card revealed this way", () => {
  it("Metalworker adds {C}{C} for each artifact card revealed, not for each permanent", () => {
    const b = mainPhase();
    const metal = b.play("Metalworker");
    for (const n of ["Ornithopter", "Black Lotus", "Grizzly Bears"]) b.hand(n);
    for (let i = 0; i < 4; i += 1) b.play("Grizzly Bears", 1);
    expect(manaAbility(b, metal, { more: { chooseObjects: (_g: unknown, _p: number, _e: unknown, all: GameObject[]) => all } })).toBe(true);
    expect(poolTotal(player(b.game, 0).manaPool) - 6 * 9).toBe(4);
  });
  it("Kamahl's Summons gives each player a Bear for each card they revealed", () => {
    const b = mainPhase(3);
    for (const [n, pid] of [["Grizzly Bears", 0], ["Shivan Dragon", 1], ["Serra Angel", 1], ["Black Lotus", 1]] as const) b.hand(n, pid);
    const all = { chooseObjects: (_g: unknown, _p: number, _e: unknown, these: GameObject[]) => these, chooseOptional: () => true };
    for (const pid of [1, 2]) setAgent(b.game, pid, all);
    expect(cast(b, "Kamahl's Summons", { more: all })).toBe(true);
    expect([0, 1, 2].map((pid) => count(b, "Bear Token", pid))).toEqual([1, 2, 0]);
  });
  it("Scent of Cinder deals damage equal to the red cards revealed", () => {
    const b = mainPhase();
    const bear = b.play("Colossal Dreadmaw", 1);
    for (const n of ["Shivan Dragon", "Lash Out", "Grizzly Bears"]) b.hand(n);
    expect(cast(b, "Scent of Cinder", { targets: [[bear.id]], more: { chooseObjects: (_g: unknown, _p: number, _e: unknown, all: GameObject[]) => all } })).toBe(true);
    expect(b.game.objects.get(bear.id)!.damage).toBe(2);
  });
  it("Fertile Imagination counts the opponent's cards of the chosen type", () => {
    const b = mainPhase();
    for (const n of ["Shivan Dragon", "Grizzly Bears", "Black Lotus"]) b.hand(n, 1);
    expect(cast(b, "Fertile Imagination", { targets: [[-2]], more: { chooseQuality: () => "Creature" } })).toBe(true);
    expect(count(b, "Saproling Token", 0)).toBe(4);
  });
});

describe("counters of every kind", () => {
  it("Flay Essence gains life for the counters the exiled creature had", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears", 1);
    addCounters(bear, "+1/+1", 2);
    addCounters(bear, "charge", 1);
    expect(cast(b, "Flay Essence", { targets: [[bear.id]] })).toBe(true);
    expect(life(b)[0]).toBe(43);
  });
  it("Warden of the Grove: another creature endures as many as its counters", () => {
    const b = mainPhase();
    const warden = b.play("Warden of the Grove");
    addCounters(warden, "+1/+1", 3);
    const bear = enter(b, "Grizzly Bears", [], 0, { chooseOptional: () => true });
    expect(size(b, bear)).toEqual([5, 5]);
    enter(b, "Glory Seeker", [], 0, { chooseOptional: () => false });
    expect(size(b, onBoard(b, "Spirit Token")!)).toEqual([3, 3]);
  });
});

describe("learn (CR 701.48a)", () => {
  it("discards a card to draw one; it isn't a search for any card", () => {
    const b = mainPhase();
    const twitch = b.play("Eyetwitch");
    b.hand("Black Lotus");
    setAgent(b.game, 0, { chooseOptional: () => true });
    dies(b, twitch);
    expect(handOf(b)).toEqual(["Mountain"]);
    expect(names(b, player(b.game, 0).graveyard)).toEqual(["Black Lotus", "Eyetwitch"]);
  });
  it("draws nothing without a discard", () => {
    const b = mainPhase();
    const twitch = b.play("Eyetwitch");
    b.hand("Black Lotus");
    setAgent(b.game, 0, { chooseOptional: () => false });
    dies(b, twitch);
    expect(handOf(b)).toEqual(["Black Lotus"]);
  });
});

describe("suspect (CR 701.60)", () => {
  it("a suspected creature has menace and can't block, and stays suspected", () => {
    const b = mainPhase();
    const servitor = enter(b, "Barbed Servitor");
    expect(servitor.suspected).toBe(true);
    expect(hasKeyword(b.chars(servitor), "menace")).toBe(true);
    expect(b.chars(servitor).abilities.some((a) => String(a.text).includes("can't block"))).toBe(true);
  });
  it("Repeat Offender grows once it's suspected", () => {
    const b = mainPhase();
    const offender = b.play("Repeat Offender");
    expect(activate(b, offender)).toBe(true);
    expect([offender.suspected, counterCount(offender, "+1/+1")]).toEqual([true, 0]);
    expect(activate(b, offender)).toBe(true);
    expect(counterCount(offender, "+1/+1")).toBe(1);
  });
});

describe("endure (CR 701.63)", () => {
  it("the creature's controller chooses counters or a Spirit of that size", () => {
    const b = mainPhase();
    const guard = enter(b, "Fortress Kin-Guard", [], 0, { chooseOptional: () => true });
    expect(counterCount(guard, "+1/+1")).toBe(1);
    enter(b, "Fortress Kin-Guard", [], 0, { chooseOptional: () => false });
    expect(count(b, "Spirit Token", 0)).toBe(1);
  });
  it("X, and paying X life", () => {
    const b = mainPhase();
    const initiate = b.play("Krumar Initiate");
    expect(activate(b, initiate, { x: 3, more: { chooseOptional: () => true } })).toBe(true);
    expect(counterCount(initiate, "+1/+1")).toBe(3);
    expect(life(b)[0]).toBe(37);
  });
});

describe("time travel (CR 701.56a)", () => {
  it("each suspended card and permanent with a time counter gets its own choice", () => {
    const b = mainPhase();
    const bolt = moveObject(b.game, b.hand("Rift Bolt"), Zone.EXILE);
    addCounters(bolt, "time", 3);
    const bear = b.play("Grizzly Bears");
    addCounters(bear, "time", 1);
    const theirs = b.play("Grizzly Bears", 1);
    addCounters(theirs, "time", 1);
    expect(cast(b, "Wibbly-wobbly, Timey-wimey")).toBe(true);
    expect([bolt, bear, theirs].map((o) => counterCount(b.game.objects.get(o.id)!, "time"))).toEqual([2, 2, 1]);
  });
});

describe("fateseal (CR 701.29a)", () => {
  it("you look at the opponent's cards and put any on the bottom", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears", 1);
    top(b, "Black Lotus", 1);
    expect(cast(b, "Spin into Myth", { targets: [[bear.id]], more: { chooseTopOfLibrary: (_g: unknown, _p: number, looked: GameObject[]) => looked.filter((o) => b.chars(o).name !== "Black Lotus") } })).toBe(true);
    const lib = libraryOf(b, 1);
    expect([lib[0], lib.at(-1)]).toEqual(["Grizzly Bears", "Black Lotus"]);
  });
});

describe("clash (CR 701.30)", () => {
  it("Paperfin Rascal gets its counter only when the higher card is yours", () => {
    for (const [mine, theirs, counters] of [["Shivan Dragon", "Grizzly Bears", 1], ["Grizzly Bears", "Shivan Dragon", 0], ["Grizzly Bears", "Glory Seeker", 0]] as const) {
      const b = mainPhase();
      top(b, mine, 0);
      top(b, theirs, 1);
      const rascal = enter(b, "Paperfin Rascal");
      expect(counterCount(rascal, "+1/+1")).toBe(counters);
    }
  });
  it("Lash Out damages the creature's controller on a win", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears", 1);
    top(b, "Shivan Dragon", 0);
    expect(cast(b, "Lash Out", { targets: [[bear.id]] })).toBe(true);
    expect(life(b)).toEqual([40, 37]);
  });
  it("Titan's Revenge returns to hand on a win", () => {
    const b = mainPhase();
    top(b, "Shivan Dragon", 0);
    expect(cast(b, "Titan's Revenge", { targets: [[-2]], x: 2 })).toBe(true);
    expect(life(b)[1]).toBe(38);
    expect(handOf(b)).toEqual(["Titan's Revenge"]);
  });
  it("Marvo clashes with the defending player and draws on a win", () => {
    const b = mainPhase(3);
    const marvo = b.play("Marvo, Deep Operative");
    top(b, "Shivan Dragon", 0);
    top(b, "Colossal Dreadmaw", 1); // equal: no win against player 1
    attack(b, 0, [[marvo, 1]], { chooseTopOfLibrary: () => [] });
    expect(handOf(b)).toEqual([]);
    top(b, "Shivan Dragon", 0);
    marvo.tapped = false;
    attack(b, 0, [[marvo, 2]], { chooseTopOfLibrary: (_g: unknown, _p: number, looked: GameObject[]) => looked, chooseOptional: () => false });
    expect(handOf(b)).toEqual(["Shivan Dragon"]);
  });
  it("Entangling Trap and Rebellion of the Flamekin see each clash, and whether you won", () => {
    for (const [mine, won] of [["Shivan Dragon", true], ["Ornithopter", false]] as const) {
      const b = mainPhase();
      const bear = b.play("Grizzly Bears", 1);
      b.play("Entangling Trap");
      b.play("Rebellion of the Flamekin");
      top(b, mine, 0);
      top(b, "Glory Seeker", 1);
      enter(b, "Paperfin Rascal", [[bear.id]], 0, { choosePay: () => true, chooseOptional: () => true });
      expect(b.game.objects.get(bear.id)!.tapped).toBe(true);
      untapStepOf(b, 1);
      expect(b.game.objects.get(bear.id)!.tapped).toBe(won);
    }
  });
});

describe("costs as instructions", () => {
  it("forage exiles three cards from the graveyard, no more (CR 701.61a)", () => {
    const b = mainPhase();
    for (let i = 0; i < 5; i += 1) b.graveyard("Mountain");
    const guard = enter(b, "Bushy Bodyguard", [], 0, { chooseOptional: () => true });
    expect(player(b.game, 0).graveyard.length).toBe(2);
    expect(counterCount(guard, "+1/+1")).toBe(2);
  });
  it("forage with neither three cards nor a Food does nothing", () => {
    const b = mainPhase();
    b.graveyard("Mountain");
    const guard = enter(b, "Bushy Bodyguard", [], 0, { chooseOptional: () => true });
    expect(player(b.game, 0).graveyard.length).toBe(1);
    expect(counterCount(guard, "+1/+1")).toBe(0);
  });
  it("collect evidence 3 exiles cards of total mana value 3 or more (CR 701.59a)", () => {
    const b = mainPhase();
    const collector = b.play("Sample Collector");
    for (const n of ["Grizzly Bears", "Glory Seeker", "Mountain", "Shivan Dragon"]) b.graveyard(n);
    attack(b, 0, [[collector, 1]], { chooseOptional: () => true, chooseTargets: () => [[collector.id]] });
    expect(counterCount(collector, "+1/+1")).toBe(1);
    expect(player(b.game, 0).graveyard.length).toBeGreaterThan(0);
  });
  it("behold: a Dragon you control or one revealed from your hand (CR 701.4a)", () => {
    for (const [where, made] of [["hand", 1], ["mine", 1], ["theirs", 0]] as const) {
      const b = mainPhase();
      if (where === "hand") b.hand("Shivan Dragon");
      else b.play("Shivan Dragon", where === "mine" ? 0 : 1);
      enter(b, "Sarkhan, Dragon Ascendant", [], 0, { chooseOptional: () => true });
      expect(count(b, "Treasure Token", 0)).toBe(made);
    }
  });
});

describe("paying as an ability resolves (CR 118.12)", () => {
  it("Rotting Giant stays when a card is exiled from its controller's graveyard", () => {
    for (const cards of [1, 0]) {
      const b = mainPhase();
      const giant = b.play("Rotting Giant");
      for (let i = 0; i < cards; i += 1) b.graveyard("Mountain");
      b.graveyard("Mountain", 1);
      attack(b, 0, [[giant, 1]], { choosePay: () => true });
      expect(count(b, "Rotting Giant")).toBe(cards);
      expect([0, 1].map((pid) => player(b.game, pid).graveyard.length)).toEqual([cards === 1 ? 0 : 1, 1]);
    }
  });
  it("Urza's Tome keeps the hand when a historic card is exiled", () => {
    const b = mainPhase();
    const tome = b.play("Urza's Tome");
    b.graveyard("Black Lotus");
    expect(activate(b, tome, { more: { choosePay: () => true } })).toBe(true);
    expect(handOf(b)).toEqual(["Mountain"]);
    expect(player(b.game, 0).graveyard.length).toBe(0);
    tome.tapped = false;
    expect(activate(b, tome, { more: { choosePay: () => true } })).toBe(true);
    expect(handOf(b)).toEqual(["Mountain"]); // drew one, and had nothing to exile
  });
  it("Grip of Amnesia is paid with the whole graveyard, even an empty one", () => {
    for (const cards of [3, 0]) {
      const b = mainPhase();
      for (let i = 0; i < cards; i += 1) b.graveyard("Mountain", 1);
      b.game.activePlayer = 1;
      const bear = castOnly(b, "Grizzly Bears", 1);
      b.game.activePlayer = 0;
      setAgent(b.game, 1, { choosePay: () => true });
      expect(cast(b, "Grip of Amnesia", { targets: [[bear]] })).toBe(true);
      expect(count(b, "Grizzly Bears", 1)).toBe(1);
      expect(player(b.game, 1).graveyard.length).toBe(0);
    }
  });
  it("Theorist's Sanctum enters untapped when a Jace is beheld", () => {
    for (const has of [true, false]) {
      const b = mainPhase();
      if (has) b.hand("Jace Beleren");
      expect(enter(b, "Theorist's Sanctum", [], 0, { chooseOptional: () => true, choosePay: () => true }).tapped).toBe(!has);
    }
  });
});

describe("goaded (CR 701.15)", () => {
  it("Shiny Impetus and Baeloth goad for as long as they say so", () => {
    const b = mainPhase(3);
    const bear = b.play("Grizzly Bears", 1);
    const impetus = b.play("Shiny Impetus");
    expect(goadersOf(b.game, bear)).toEqual(new Set());
    impetus.attachedTo = bear.id;
    bear.attachments = [impetus.id];
    expect([...goadersOf(b.game, bear)]).toEqual([0]);
    dies(b, impetus);
    expect([...goadersOf(b.game, bear)]).toEqual([]);
    const baeloth = b.play("Baeloth Barrityl, Entertainer");
    expect(size(b, baeloth)[0]).toBeGreaterThan(-1);
    expect([...goadersOf(b.game, bear)]).toEqual(size(b, bear)[0]! < size(b, baeloth)[0]! ? [0] : []);
  });
  it("Vengeful Ancestor: a goaded creature that attacks deals 1 damage to its controller", () => {
    const b = mainPhase(3);
    const [one, two] = [b.play("Grizzly Bears", 1), b.play("Glory Seeker", 1)];
    enter(b, "Vengeful Ancestor", [[one.id]]);
    attack(b, 1, [[one, 2], [two, 2]]);
    expect(life(b)).toEqual([40, 39, 40]);
  });
  it("Life of the Party's token stays goaded through its controller's turns", () => {
    const b = mainPhase(3);
    enter(b, "Life of the Party");
    expect([0, 1, 2].map((pid) => count(b, "Life of the Party", pid) )).toEqual([1, 1, 1]);
    const token = b.game.battlefield.map((id) => b.game.objects.get(id)!).find((o) => o.controller === 1)!;
    expect([...goadersOf(b.game, token)]).toEqual([0]);
    untapStepOf(b, 0);
    expect([...goadersOf(b.game, token)]).toEqual([0]);
  });
  it("Goblin Glory Chaser has menace once it's renowned", () => {
    const b = mainPhase();
    const goblin = b.play("Goblin Glory Chaser");
    expect(hasKeyword(b.chars(goblin), "menace")).toBe(false);
    goblin.renowned = true;
    b.game.epoch += 1;
    expect(hasKeyword(b.chars(goblin), "menace")).toBe(true);
  });
});

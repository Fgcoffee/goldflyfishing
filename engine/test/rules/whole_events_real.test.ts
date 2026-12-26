/** Triggers whose event is named by a whole phrase (parser/trigger_events.py), and states (CR 603.8), on real cards. */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { event, EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { addCounters, attach, dealDamage, destroy, mill } from "../../src/rules/cr100_game_concepts/actions";
import { settle } from "../../src/rules/cr100_game_concepts/priority";
import { dealCombatDamage, declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { checkDayNightTransition } from "../../src/rules/cr700_additional_rules/designations";
import { rollDice } from "../../src/rules/cr600_spells_and_abilities/resolve";
import { emit } from "../../src/rules/emit";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, cast, enter, life, mainPhase, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./whole_events_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

type Attack = readonly (readonly [GameObject, number])[];
type Block = readonly (readonly [GameObject, GameObject])[];

/** Attack with these, resolving what triggers. */
function attack(b: RealBoard, attacks: Attack, more: Record<string, unknown> = {}): void {
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  setAgent(b.game, 0, { chooseOptional: () => true, ...more, declareAttackers: () => new Map(attacks.map(([o, d]) => [o.id, d])) });
  declareAttackers(b.game);
  resolveAll(b);
}
/** ... then these blocks, by [blocker, attacker], and damage. */
function fight(b: RealBoard, attacks: Attack, blocks: Block = [], more: Record<string, unknown> = {}): void {
  attack(b, attacks, more);
  b.game.step = Step.DECLARE_BLOCKERS;
  setAgent(b.game, 1, { chooseOptional: () => true, declareBlockers: () => new Map(blocks.map(([blocker, a]) => [blocker.id, [a.id]])) });
  declareBlockers(b.game);
  resolveAll(b);
  b.game.step = Step.COMBAT_DAMAGE;
  dealCombatDamage(b.game);
  resolveAll(b);
}
/** What triggers goes on the stack; this happens; then it resolves. */
function resolveFirst(b: RealBoard, inResponse: () => void): void {
  settle(b.game);
  expect(b.game.stack.length).toBe(1);
  inResponse();
  resolveAll(b);
}
const cardName = (o: GameObject): string => (o.card as { name?: string } | null)?.name ?? "";
const counters = (o: GameObject, kind: string): number => o.counters.get(kind) ?? 0;
const count = (b: RealBoard, name: string, pid?: number): number =>
  names(b, b.game.battlefield.filter((id) => pid === undefined || b.game.objects.get(id)!.controller === pid)).filter((n) => n === name).length;
const handSize = (b: RealBoard, pid = 0): number => player(b.game, pid).hand.length;
const now = (b: RealBoard, o: GameObject): GameObject | undefined => (b.game.battlefield.includes(o.id) ? b.game.objects.get(o.id) : undefined);

describe("damage named by its source", () => {
  it("Umezawa's Jitte: two counters for all the damage dealt at once, to two blockers or to one player", () => {
    for (const blockers of [0, 1, 2]) {
      const b = mainPhase();
      const [jitte, angel] = [b.play("Umezawa's Jitte", 0), b.play("Serra Angel", 0)];
      attach(b.game, jitte, angel);
      const bears = Array.from({ length: blockers }, () => b.play("Serra Angel", 1));
      fight(b, [[angel, 1]], bears.map((o) => [o, angel]));
      expect([blockers, counters(jitte, "charge")]).toEqual([blockers, 2]);
    }
  });
  it("Drinker of Sorrow: once, whatever it hits; Stinkweed Imp: only by hitting a creature", () => {
    let b = mainPhase();
    const drinker = b.play("Drinker of Sorrow", 0);
    for (let i = 0; i < 4; i += 1) b.play("Forest", 0);
    fight(b, [[drinker, 1]]);
    expect(b.game.battlefield.length).toBe(4);
    b = mainPhase();
    const [imp, giant] = [b.play("Stinkweed Imp", 0), b.play("Serra Angel", 1)];
    fight(b, [[imp, 1]], [[giant, imp]]);
    expect(now(b, giant)).toBeUndefined();
    b = mainPhase();
    const [again, bystander] = [b.play("Stinkweed Imp", 0), b.play("Serra Angel", 1)];
    fight(b, [[again, 1]]);
    expect([now(b, bystander)?.id, life(b)[1]]).toEqual([bystander.id, 39]);
  });
  it("Darien and Sun Droplet: that many, for each time you are dealt damage", () => {
    const b = mainPhase();
    b.play("Darien, King of Kjeldor", 0);
    const droplet = b.play("Sun Droplet", 0);
    setAgent(b.game, 0, { chooseOptional: () => true });
    const giant = b.play("Hill Giant", 1);
    dealDamage(b.game, 0, 3, { source: giant.id });
    resolveAll(b);
    expect([count(b, "Soldier Token"), counters(droplet, "charge")]).toEqual([3, 3]);
  });
  it("Chandra's Spitfire: noncombat damage to an opponent, not to you, and not combat damage", () => {
    const b = mainPhase();
    const spitfire = b.play("Chandra's Spitfire", 0);
    cast(b, "Lightning Bolt", { targets: [[playerTarget(0)]] });
    expect(size(b, spitfire)).toEqual([1, 3]);
    cast(b, "Lightning Bolt", { targets: [[playerTarget(1)]] });
    expect(size(b, spitfire)).toEqual([4, 3]);
    fight(b, [[spitfire, 1]]);
    expect([size(b, spitfire), life(b)]).toEqual([[4, 3], [37, 33]]);
  });
  it("enrage: one trigger for each time it's dealt damage, by however many at once (CR 603.2c)", () => {
    const b = mainPhase();
    const raptor = b.play("Ripjaw Raptor", 0);
    const [one, two] = [b.play("Grizzly Bears", 1), b.play("Grizzly Bears", 1)];
    const before = handSize(b);
    fight(b, [[raptor, 1]], [[one, raptor], [two, raptor]]);
    expect(handSize(b) - before).toBe(1);
  });
  it("Boros Reckoner: that much, all of it", () => {
    const b = mainPhase();
    const reckoner = b.play("Boros Reckoner", 0);
    const [one, two] = [b.play("Grizzly Bears", 1), b.play("Grizzly Bears", 1)];
    fight(b, [[reckoner, 1]], [[one, reckoner], [two, reckoner]], { chooseTargets: () => [[playerTarget(1)]] });
    expect(life(b)).toEqual([40, 36]);
  });
});

describe("attacks declared together", () => {
  it("Boros Elite: with two others, whichever they attack; not with one", () => {
    for (const others of [1, 2]) {
      const b = mainPhase(3);
      const elite = b.play("Boros Elite", 0);
      const rest = Array.from({ length: others }, () => b.play("Grizzly Bears", 0));
      attack(b, [[elite, 1], ...rest.map((o, i) => [o, 1 + (i % 2)] as const)]);
      expect(size(b, elite)).toEqual(others === 2 ? [3, 3] : [1, 1]);
    }
  });
  it("Boros Elite staying home gets nothing from three others attacking", () => {
    const b = mainPhase();
    const elite = b.play("Boros Elite", 0);
    const rest = [0, 1, 2].map(() => b.play("Grizzly Bears", 0));
    attack(b, rest.map((o) => [o, 1] as const));
    expect(size(b, elite)).toEqual([1, 1]);
  });
  it("Horizon Explorer: once for each player attacked", () => {
    const b = mainPhase(4);
    const explorer = b.play("Horizon Explorer", 0);
    const [two, three] = [b.play("Grizzly Bears", 0), b.play("Grizzly Bears", 0)];
    attack(b, [[explorer, 1], [two, 1], [three, 2]]);
    expect(count(b, "Lander Token")).toBe(2);
  });
  it("Gornog and Karazikar: \"that player controls\" is the player attacked, for each of them", () => {
    const b = mainPhase(3);
    const karazikar = b.play("Karazikar, the Eye Tyrant", 0);
    const bears = b.play("Grizzly Bears", 0);
    const theirs = [1, 2].map((pid) => b.play("Hill Giant", pid));
    const offered: number[][] = [];
    attack(b, [[karazikar, 1], [bears, 2]], {
      chooseTargets: (_g: unknown, _p: unknown, _s: unknown, candidates: readonly (readonly number[])[]) => {
        offered.push([...candidates[0]!]);
        return candidates.map((c) => c.slice(0, 1));
      },
    });
    expect([offered.sort(), theirs.map((o) => o.tapped)]).toEqual([theirs.map((o) => [o.id]), [true, true]]);
  });
});

describe("counters by who puts them there", () => {
  it("Hapatra and Nest of Scarabs: yours, from a spell or a permanent; not an opponent's", () => {
    const b = mainPhase();
    b.play("Hapatra, Vizier of Poisons", 0);
    b.play("Nest of Scarabs", 0);
    const angel = b.play("Serra Angel", 1);
    enter(b, "Skinrender", [[angel.id]]);
    expect([count(b, "Snake Token"), count(b, "Insect Token")]).toEqual([1, 3]);
    const again = b.play("Serra Angel", 0);
    enter(b, "Skinrender", [[again.id]], 1);
    expect([count(b, "Snake Token"), count(b, "Insect Token")]).toEqual([1, 3]);
  });
  it("Exemplar of Light: evolve is you putting a counter on it... on itself, and only the first each turn", () => {
    const b = mainPhase();
    const light = b.play("Exemplar of Light", 0);
    const before = handSize(b);
    addCounters(b.game, light, "+1/+1", 1, { source: light.id });
    resolveAll(b);
    addCounters(b.game, light, "+1/+1", 1, { source: light.id });
    resolveAll(b);
    expect([handSize(b) - before, counters(light, "+1/+1")]).toEqual([1, 2]);
  });
  it("evolve is an instruction to put a counter on: Hardened Scales adds one (CR 614.1a)", () => {
    const b = mainPhase();
    b.play("Hardened Scales", 0);
    const raptor = b.play("Cloudfin Raptor", 0);
    enter(b, "Grizzly Bears");
    expect(counters(raptor, "+1/+1")).toBe(2);
  });
});

describe("other events named whole", () => {
  it("Baral: a spell you control counters a spell; not an opponent's counter", () => {
    for (const pid of [0, 1]) {
      const b = mainPhase();
      b.play("Baral, Chief of Compliance", 0);
      const spell = moveObject(b.game, b.hand("Grizzly Bears", 1 - pid), Zone.STACK, { toPlayer: 1 - pid });
      spell.controller = 1 - pid;
      const discards = player(b.game, 0).graveyard.length;
      cast(b, "Counterspell", { pid, targets: [[spell.id]], more: { chooseOptional: () => true } });
      const looted = player(b.game, 0).graveyard.length - discards - 1;
      expect([pid, looted]).toEqual([pid, pid === 0 ? 1 : 0]);
    }
  });
  it("Metrognome: discarded to an opponent's Mind Rot, not to your own", () => {
    for (const pid of [0, 1]) {
      const b = mainPhase();
      b.hand("Metrognome", 0);
      b.game.activePlayer = pid;
      cast(b, "Mind Rot", { pid, targets: [[playerTarget(0)]] });
      expect([pid, count(b, "Gnome Token")]).toEqual([pid, pid === 1 ? 4 : 0]);
    }
  });
  it("The Wise Mothman: once for the cards milled together, X the nonland ones; Glowing One: each of them; Zellix: creatures", () => {
    const b = mainPhase();
    b.play("The Wise Mothman", 0);
    b.play("Glowing One", 0);
    b.play("Zellix, Sanity Flayer", 0);
    const bears = [0, 1, 2].map(() => b.play("Grizzly Bears", 1));
    for (const card of ["Forest", "Lightning Bolt", "Grizzly Bears"]) moveObject(b.game, b.hand(card, 1), Zone.LIBRARY, { toPlayer: 1, toTop: true });
    setAgent(b.game, 0, { chooseTargets: () => [bears.slice(0, 2).map((o) => o.id)] });
    mill(b.game, 1, 3);
    resolveAll(b);
    expect([bears.map((o) => counters(o, "+1/+1")), life(b)[0], count(b, "Horror Token")]).toEqual([[1, 1, 0], 42, 1]);
  });
  it("Matoya: scrying with nothing to look at is still scrying (CR 701.22d)", () => {
    for (const cards of [5, 0]) {
      const b = mainPhase();
      b.play("Matoya, Archon Elder", 0);
      if (cards === 0) for (const id of [...player(b.game, 0).library]) moveObject(b.game, b.game.objects.get(id)!, Zone.EXILE, { toPlayer: 0 });
      let draws = 0;
      b.game.observer = (_g, e) => void (e.kind === 701022 && (draws += 1));
      cast(b, "Preordain");
      expect([cards, b.game.stack.length]).toEqual([cards, 0]);
      expect(b.game.gameOver || player(b.game, 0).hasLost).toBe(cards === 0);
    }
  });
  it("Brazen Dwarf: once for the dice rolled together", () => {
    const b = mainPhase();
    b.play("Brazen Dwarf", 0);
    rollDice(b.game, 0, 3, 6);
    resolveAll(b);
    expect(life(b)).toEqual([40, 39]);
  });
  it("Nazgûl: the Ring tempts as each enters, and every Wraith grows", () => {
    const b = mainPhase();
    const first = enter(b, "Nazgûl", [[]]);
    const second = enter(b, "Nazgûl", [[]]);
    expect([counters(first, "+1/+1"), counters(second, "+1/+1")]).toEqual([3, 2]);
  });
});

describe("exploit (CR 702.110)", () => {
  const sacrificing = (...wanted: string[]): Record<string, unknown> => ({
    chooseOptional: () => wanted.length > 0,
    chooseObjects: (_g: unknown, _p: unknown, _e: unknown, from: readonly GameObject[]) => from.filter((o) => wanted.includes(cardName(o))).slice(0, 1),
  });
  it("Fell Stinger: exploiting another, itself, or nothing", () => {
    for (const [who, drawn, left] of [["Grizzly Bears", 2, ["Fell Stinger"]], ["Fell Stinger", 2, ["Grizzly Bears"]], [null, 0, ["Fell Stinger", "Grizzly Bears"]]] as const) {
      const b = mainPhase();
      b.play("Grizzly Bears", 0);
      const before = handSize(b);
      enter(b, "Fell Stinger", [[playerTarget(0)]], 0, sacrificing(...(who === null ? [] : [who])));
      expect([who, handSize(b) - before, names(b, b.game.battlefield)]).toEqual([who, drawn, left]);
      expect(life(b)[0]).toBe(who === null ? 40 : 38);
    }
  });
  it("sacrifices only one creature, and only yours", () => {
    const b = mainPhase();
    b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 0);
    b.play("Serra Angel", 1);
    enter(b, "Vulturous Aven", [], 0, sacrificing("Serra Angel", "Grizzly Bears"));
    expect(names(b, b.game.battlefield)).toEqual(["Hill Giant", "Serra Angel", "Vulturous Aven"]);
  });
});

describe("day and night (CR 731, 702.145)", () => {
  it("Brimstone Vandal makes it day without triggering, then triggers as it changes", () => {
    const b = mainPhase();
    enter(b, "Brimstone Vandal");
    expect([b.game.dayNight, life(b)]).toEqual([true, [40, 40]]);
    b.game.spellsCastLastTurn = 0;
    checkDayNightTransition(b.game, 1);
    resolveAll(b);
    expect([b.game.dayNight, life(b)]).toEqual([false, [40, 39]]);
    enter(b, "Brimstone Vandal"); // it's night: not "neither"
    expect(b.game.dayNight).toBe(false);
  });
  it("daybound: it becomes day as it's there; night turns it over, and nothing else does", () => {
    const b = mainPhase();
    enter(b, "Tovolar's Huntmaster // Tovolar's Packleader");
    expect([b.game.dayNight, names(b, b.game.battlefield)]).toEqual([true, ["Tovolar's Huntmaster", "Wolf Token", "Wolf Token"]]);
    cast(b, "Unnatural Moonrise", { targets: [[onBoard(b, "Wolf Token")!.id]] });
    expect([b.game.dayNight, onBoard(b, "Tovolar's Packleader") !== undefined]).toEqual([false, true]);
    // A second one enters transformed, its back face's trigger and all.
    enter(b, "Tovolar's Huntmaster // Tovolar's Packleader");
    expect([count(b, "Tovolar's Packleader"), count(b, "Tovolar's Huntmaster // Tovolar's Packleader"), count(b, "Wolf Token")]).toEqual([2, 0, 4]);
  });
  it("The Celestus: night to day, else night", () => {
    const b = mainPhase();
    const celestus = enter(b, "The Celestus");
    expect(b.game.dayNight).toBe(true);
    activate(b, celestus);
    expect([b.game.dayNight, life(b)[0]]).toEqual([false, 41]);
    celestus.tapped = false;
    activate(b, celestus);
    expect([b.game.dayNight, life(b)[0]]).toEqual([true, 42]);
  });
});

describe("becoming unattached (CR 701.3d, 603.10c)", () => {
  it("Grafted Wargear: moved, or destroyed, the creature it came off is sacrificed", () => {
    for (const how of ["moved", "destroyed", "host dies"]) {
      const b = mainPhase();
      const wargear = b.play("Grafted Wargear", 0);
      const [bears, giant] = [b.play("Grizzly Bears", 0), b.play("Hill Giant", 0)];
      attach(b.game, wargear, bears);
      if (how === "moved") attach(b.game, wargear, giant);
      else destroy(b.game, how === "destroyed" ? wargear : bears);
      resolveAll(b);
      expect([how, now(b, bears) === undefined, now(b, giant) !== undefined]).toEqual([how, true, true]);
    }
  });
});

describe("state triggers (CR 603.8)", () => {
  it("Sea Serpent: sacrificed with no Islands", () => {
    const b = mainPhase();
    const island = b.play("Island", 0);
    const fish = b.play("Sea Serpent", 0);
    resolveAll(b);
    expect(now(b, fish)).toBeDefined();
    moveObject(b.game, island, Zone.GRAVEYARD);
    resolveAll(b);
    expect(now(b, fish)).toBeUndefined();
  });
  it("an Island back before it resolves doesn't save Sea Serpent: the state isn't an intervening if", () => {
    const b = mainPhase();
    const fish = b.play("Sea Serpent", 0);
    resolveFirst(b, () => b.play("Island", 0));
    expect(now(b, fish)).toBeUndefined();
  });
  it("Dark Depths: without ice, Marit Lage; Stifled, it triggers again", () => {
    const b = mainPhase();
    const depths = enter(b, "Dark Depths");
    expect(counters(depths, "ice")).toBe(10);
    depths.counters.delete("ice");
    let stifled = 0;
    resolveFirst(b, () => {
      moveObject(b.game, b.game.objects.get(b.game.stack.at(-1)!)!, Zone.EXILE);
      stifled += 1;
    });
    expect([stifled, onBoard(b, "Dark Depths"), size(b, onBoard(b, "Marit Lage")!)]).toEqual([1, undefined, [20, 20]]);
  });
  it("Lurebound Scarecrow: no permanents of the chosen color", () => {
    const b = mainPhase();
    b.play("Grizzly Bears", 0);
    const crow = enter(b, "Lurebound Scarecrow", [], 0, { chooseColor: () => 16 });
    expect(now(b, crow)).toBeDefined();
    moveObject(b.game, onBoard(b, "Grizzly Bears")!, Zone.GRAVEYARD);
    resolveAll(b);
    expect(now(b, crow)).toBeUndefined();
  });
  it("Garruk Relentless flips at two loyalty", () => {
    const b = mainPhase();
    const garruk = enter(b, "Garruk Relentless // Garruk, the Veil-Cursed");
    garruk.counters.set("loyalty", 2);
    resolveAll(b);
    expect(b.chars(garruk).name).toBe("Garruk, the Veil-Cursed");
  });
});

describe("cards an older parser left off", () => {
  it("Apathy: untapped only if its controller discarded a card, so not with an empty hand (CR 608.2c)", () => {
    for (const cards of [0, 1]) {
      const b = mainPhase();
      const bears = b.play("Grizzly Bears", 1);
      bears.tapped = true;
      attach(b.game, b.play("Apathy", 0), bears);
      for (let i = 0; i < cards; i += 1) b.hand("Mountain", 1);
      setAgent(b.game, 1, { chooseOptional: () => true });
      b.game.activePlayer = 1;
      b.game.phase = Phase.BEGINNING;
      b.game.step = Step.UPKEEP;
      emit(b.game, event(EventKind.UPKEEP, { player: 1 } as never));
      resolveAll(b);
      expect([cards, bears.tapped, handSize(b, 1)]).toEqual([cards, cards === 0, 0]);
    }
  });
  it("The Akroan War: chapter I takes a creature for as long as it stays", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 1);
    const war = enter(b, "The Akroan War", [[bears.id]]);
    expect(bears.controller).toBe(0);
    moveObject(b.game, war, Zone.GRAVEYARD);
    resolveAll(b);
    expect(b.game.objects.get(bears.id)!.controller).toBe(1);
  });
  it("Guerrilla Tactics: 4 damage when an opponent's spell makes you discard it, none for your own", () => {
    for (const pid of [0, 1]) {
      const b = mainPhase();
      b.hand("Guerrilla Tactics", 0);
      setAgent(b.game, 0, { chooseTargets: () => [[playerTarget(1)]] });
      b.game.activePlayer = pid;
      cast(b, "Mind Rot", { pid, targets: [[playerTarget(0)]] , more: pid === 0 ? { chooseTargets: () => [[playerTarget(0)]] } : {} });
      expect([pid, life(b)]).toEqual([pid, [40, pid === 1 ? 36 : 40]]);
    }
  });
});

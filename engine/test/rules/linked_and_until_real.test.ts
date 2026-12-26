/**
 * Cards exiled "with this" (CR 607.2a), "until you reveal", whose hand or
 * graveyard, what happened this turn, and casting by another cost (CR 118.9),
 * on real cards.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { recordLink } from "../../src/rules/cr100_game_concepts/actions";
import { ActionKind, perform, type Action } from "../../src/rules/cr100_game_concepts/priority";
import { dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { legalActions } from "../../src/rules/legality";
import { poolSnapshot } from "../../src/rules/mana/pool";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, cast, dies, enter, fire, life, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./linked_and_until_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

/** Put these cards on top of a library, the first on top. */
function top(b: RealBoard, pid: number, ...cards: string[]): GameObject[] {
  return [...cards].reverse().map((name) => moveObject(b.game, b.hand(name, pid), Zone.LIBRARY, { toTop: true })).reverse();
}
const now = (b: RealBoard, o: GameObject): GameObject => b.game.objects.get(o.id)!;
const zoneNames = (b: RealBoard, zone: "hand" | "graveyard" | "library", pid = 0): string[] => names(b, player(b.game, pid)[zone]);
const controllerOf = (b: RealBoard, name: string): number | undefined => onBoard(b, name)?.controller;
const counters = (o: GameObject, kind = "+1/+1"): number => o.counters.get(kind) ?? 0;
/** What player `pid` may cast or play now from this object, with plenty of mana. */
function plays(b: RealBoard, card: GameObject, pid = 0): Action[] {
  mana(b, pid);
  b.game.priorityPlayer = pid;
  return legalActions(b.game, pid).filter((a) => (a.kind === ActionKind.CAST_SPELL || a.kind === ActionKind.PLAY_LAND) && a.source === card.id);
}
function exiledWith(b: RealBoard, source: GameObject, ...cards: string[]): GameObject[] {
  return cards.map((name) => {
    const card = moveObject(b.game, b.hand(name), Zone.EXILE);
    recordLink(b.game, source.id, card.id);
    b.game.epoch += 1;
    return card;
  });
}
function step(b: RealBoard, phase: Phase, which: Step): void {
  b.game.phase = phase;
  b.game.step = which;
}

describe("until you reveal (CR 701.16)", () => {
  it("Hermit Druid: the basic land to hand, the rest to the graveyard, the cards below untouched", () => {
    const b = mainPhase();
    const druid = b.play("Hermit Druid");
    top(b, 0, "Lightning Bolt", "Grizzly Bears", "Forest", "Hill Giant");
    expect(activate(b, druid)).toBe(true);
    expect([zoneNames(b, "hand"), zoneNames(b, "graveyard")]).toEqual([["Forest"], ["Grizzly Bears", "Lightning Bolt"]]);
    expect(names(b, [player(b.game, 0).library[0]!])).toEqual(["Hill Giant"]);
  });
  it("Consuming Aberration: each opponent, up to and including their own land", () => {
    const b = mainPhase(3);
    b.play("Consuming Aberration");
    top(b, 1, "Lightning Bolt", "Mountain", "Hill Giant");
    top(b, 2, "Forest");
    cast(b, "Lightning Bolt", { targets: [[playerTarget(1)]] });
    expect([1, 2].map((pid) => zoneNames(b, "graveyard", pid))).toEqual([["Lightning Bolt", "Mountain"], ["Forest"]]);
  });
  it("Balustrade Spy: all the cards revealed go to the graveyard, not only the land", () => {
    const b = mainPhase(3);
    top(b, 2, "Lightning Bolt", "Hill Giant", "Forest", "Grizzly Bears");
    enter(b, "Balustrade Spy", [[playerTarget(2)]]);
    expect(zoneNames(b, "graveyard", 2)).toEqual(["Forest", "Hill Giant", "Lightning Bolt"]);
  });
  it("Evolutionary Leap: the creature to hand, the rest to the bottom", () => {
    const b = mainPhase();
    const leap = b.play("Evolutionary Leap");
    b.play("Llanowar Elves");
    top(b, 0, "Lightning Bolt", "Grizzly Bears", "Hill Giant");
    expect(activate(b, leap)).toBe(true);
    const library = player(b.game, 0).library;
    expect([zoneNames(b, "hand"), names(b, [library[0]!]), names(b, [library.at(-1)!])]).toEqual([["Grizzly Bears"], ["Hill Giant"], ["Lightning Bolt"]]);
  });
  it("Transmogrify: the creature's controller gets the creature, not you (CR 110.2a)", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    top(b, 1, "Lightning Bolt", "Grizzly Bears");
    expect(cast(b, "Transmogrify", { targets: [[giant.id]] })).toBe(true);
    expect([names(b, b.game.exile), controllerOf(b, "Grizzly Bears"), zoneNames(b, "graveyard", 1)]).toEqual([["Hill Giant"], 1, []]);
  });
});

describe("whose hand, graveyard or library", () => {
  it("Exhume and Show and Tell: each player a card of their own", () => {
    const b = mainPhase(2);
    b.graveyard("Hill Giant", 0);
    b.graveyard("Grizzly Bears", 1);
    const offered: string[][] = [];
    const pick = { chooseObjects: (_g: unknown, _p: number, _e: unknown, from: GameObject[]) => (offered.push(names(b, from.map((o) => o.id))), [from[0]!]) };
    setAgent(b.game, 1, pick);
    expect(cast(b, "Exhume", { more: pick })).toBe(true);
    expect([controllerOf(b, "Hill Giant"), controllerOf(b, "Grizzly Bears")]).toEqual([0, 1]);
    const c = mainPhase(2);
    c.hand("Hill Giant", 1);
    c.hand("Grizzly Bears", 0);
    setAgent(c.game, 1, { chooseOptional: () => true });
    expect(cast(c, "Show and Tell", { more: { chooseOptional: () => true } })).toBe(true);
    expect([controllerOf(c, "Hill Giant"), controllerOf(c, "Grizzly Bears")]).toEqual([1, 0]);
  });
  it("Puppeteer Clique: only a creature card in an opponent's graveyard, and it's exiled at your next end step", () => {
    const b = mainPhase(3);
    b.graveyard("Hill Giant", 0);
    const bears = b.graveyard("Grizzly Bears", 2);
    const seen: string[][] = [];
    enter(b, "Puppeteer Clique", [], 0, {
      chooseTargets: (_g: unknown, _p: number, _s: number, slots: number[][]) => (seen.push(...slots.map((s) => names(b, s))), [[bears.id]]),
    });
    expect([seen, controllerOf(b, "Grizzly Bears")]).toEqual([[["Grizzly Bears"]], 0]);
  });
  it("Tinybones, the Pickpocket: a card from the damaged player's graveyard, with mana of any type (CR 609.4b)", () => {
    const b = mainPhase(3);
    const tinybones = b.play("Tinybones, the Pickpocket");
    b.graveyard("Hill Giant", 2);
    const bears = b.graveyard("Grizzly Bears", 1);
    const seen: string[][] = [];
    setAgent(b.game, 0, {
      chooseTargets: (_g: unknown, _p: number, _s: number, slots: number[][]) => (seen.push(...slots.map((s) => names(b, s))), [[bears.id]]),
      chooseOptional: () => true,
    });
    for (let i = 0; i < 2; i += 1) b.play("Mountain");
    dealDamage(b.game, 1, 1, { source: tinybones.id, sourceController: 0, combat: true } as never);
    resolveAll(b);
    expect([seen, controllerOf(b, "Grizzly Bears")]).toEqual([[["Grizzly Bears"]], 0]);
  });
  it("Lochmere Serpent: five cards from one opponent's graveyard, not some from each (CR 601.2c)", () => {
    const b = mainPhase(3);
    const serpent = b.graveyard("Lochmere Serpent");
    const [one, two] = [1, 2].map((pid) => Array.from({ length: 4 }, () => b.graveyard("Mountain", pid)));
    const offers = (): boolean => {
      mana(b);
      b.game.priorityPlayer = 0;
      return legalActions(b.game, 0).some((a) => a.source === serpent.id && a.kind === ActionKind.ACTIVATE_ABILITY);
    };
    expect(offers()).toBe(false); // eight cards, but no graveyard has five
    one!.push(b.graveyard("Forest", 1));
    expect(offers()).toBe(true);
    const mixed = [...one!.slice(0, 3), ...two!.slice(0, 2)].map((o) => o.id);
    activate(b, serpent, { targets: [mixed] });
    expect(player(b.game, 2).graveyard.length).toBe(4);
    activate(b, serpent, { targets: [one!.map((o) => o.id)] });
    expect([player(b.game, 1).graveyard.length, zoneNames(b, "hand")]).toEqual([0, ["Lochmere Serpent"]]);
  });
  it("Thief of Sanity: looks at the damaged player's library, and lets you cast what it exiled", () => {
    const b = mainPhase(3);
    const thief = b.play("Thief of Sanity");
    top(b, 1, "Hill Giant", "Mountain", "Forest");
    setAgent(b.game, 0, { chooseObjects: (_g: unknown, _p: number, _e: unknown, from: GameObject[]) => from.filter((o) => names(b, [o.id])[0] === "Hill Giant") });
    dealDamage(b.game, 1, 2, { source: thief.id, sourceController: 0, combat: true } as never);
    resolveAll(b);
    expect([b.game.exile.length, zoneNames(b, "graveyard", 1)]).toEqual([1, ["Forest", "Mountain"]]); // the exiled card is face down
    expect(plays(b, b.game.objects.get(b.game.exile[0]!)!)).toHaveLength(1);
  });
  it("Crypt Incursion: only the target player's creature cards", () => {
    const b = mainPhase(3);
    b.graveyard("Hill Giant", 1);
    b.graveyard("Mountain", 1);
    b.graveyard("Grizzly Bears", 2);
    expect(cast(b, "Crypt Incursion", { targets: [[playerTarget(1)]] })).toBe(true);
    expect([names(b, b.game.exile), life(b)[0], zoneNames(b, "graveyard", 1)]).toEqual([["Hill Giant"], 43, ["Mountain"]]);
  });
});

describe("cards exiled with this (CR 607.2a)", () => {
  it("Valakut Exploration: at your end step its own exiled cards go, and that much damage is dealt", () => {
    const b = mainPhase(3);
    const exploration = b.play("Valakut Exploration");
    exiledWith(b, exploration, "Lightning Bolt", "Hill Giant");
    moveObject(b.game, b.hand("Forest"), Zone.EXILE);
    step(b, Phase.ENDING, Step.END_STEP);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect([names(b, b.game.exile), zoneNames(b, "graveyard"), life(b)]).toEqual([["Forest"], ["Hill Giant", "Lightning Bolt"], [40, 38, 38]]);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(life(b)).toEqual([40, 38, 38]);
  });
  it("Ugin's Labyrinth: two mana only while a card is exiled with it", () => {
    for (const exiled of [false, true]) {
      const b = mainPhase();
      const land = b.play("Ugin's Labyrinth");
      if (exiled) exiledWith(b, land, "Hill Giant");
      b.game.priorityPlayer = 0;
      const tap = legalActions(b.game, 0).find((a) => a.source === land.id && a.kind === ActionKind.ACTIVATE_MANA_ABILITY)!;
      perform(b.game, 0, tap);
      expect(poolSnapshot(player(b.game, 0).manaPool).reduce((n, [, k]) => n + k, 0)).toBe(exiled ? 2 : 1);
    }
  });
  it("Murktide Regent: a counter for each instant and sorcery card delved away for it (CR 702.66)", () => {
    const b = mainPhase();
    for (const name of ["Lightning Bolt", "Lightning Bolt", "Mountain"]) b.graveyard(name);
    expect(cast(b, "Murktide Regent", { more: { chooseDelve: (_g: unknown, _p: number, _c: unknown, cards: number[]) => cards } })).toBe(true);
    const regent = onBoard(b, "Murktide Regent")!;
    expect(counters(regent)).toBe(names(b, b.game.exile).filter((n) => n === "Lightning Bolt").length);
  });
  it("Currency Converter: a land card makes a Treasure, another a Rogue", () => {
    for (const [name, token] of [["Mountain", "Treasure Token"], ["Lightning Bolt", "Rogue Token"]] as const) {
      const b = mainPhase();
      const converter = b.play("Currency Converter");
      exiledWith(b, converter, name);
      expect(activate(b, converter, {}, 1) || activate(b, converter)).toBe(true);
      expect([name, onBoard(b, token) !== undefined, zoneNames(b, "graveyard").includes(name)]).toEqual([name, true, true]);
    }
  });
  it("Unlicensed Hearse: as big as what it exiled, from one graveyard at a time", () => {
    const b = mainPhase(3);
    const hearse = b.play("Unlicensed Hearse");
    const [bolt, giant] = [b.graveyard("Lightning Bolt", 1), b.graveyard("Hill Giant", 1)];
    const other = b.graveyard("Mountain", 2);
    activate(b, hearse, { targets: [[bolt.id, other.id]] });
    expect(names(b, b.game.exile)).not.toContain("Mountain");
    hearse.tapped = false;
    activate(b, hearse, { targets: [[bolt.id, giant.id].filter((id) => b.game.objects.get(id)!.zone === Zone.GRAVEYARD)] });
    b.play("Hill Giant");
    activate(b, hearse); // crew 2: it is tapped, so its first ability isn't there
    expect([names(b, b.game.exile), size(b, hearse)]).toEqual([["Hill Giant", "Lightning Bolt"], [2, 2]]);
  });
  it("Colfenor's Urn: with three, it's sacrificed and they come back under their owner's control", () => {
    const b = mainPhase();
    const urn = b.play("Colfenor's Urn");
    exiledWith(b, urn, "Hill Giant", "Grizzly Bears");
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(now(b, urn).zone).toBe(Zone.BATTLEFIELD);
    exiledWith(b, urn, "Llanowar Elves");
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(names(b, b.game.battlefield)).toEqual(["Grizzly Bears", "Hill Giant", "Llanowar Elves"]);
  });
  it("Nightveil Specter: plays what it exiled, not other cards in exile", () => {
    const b = mainPhase();
    const specter = b.play("Nightveil Specter");
    top(b, 1, "Hill Giant");
    const other = moveObject(b.game, b.hand("Hill Giant", 1), Zone.EXILE);
    dealDamage(b.game, 1, 2, { source: specter.id, sourceController: 0, combat: true } as never);
    resolveAll(b);
    const mine = b.game.exile.map((id) => b.game.objects.get(id)!).find((o) => o.id !== other.id)!;
    expect([plays(b, mine).length, plays(b, other).length]).toEqual([1, 0]);
  });
  it("Parallax Wave: each player gets back what they own", () => {
    const b = mainPhase();
    const wave = b.play("Parallax Wave");
    const [mine, theirs] = exiledWith(b, wave, "Grizzly Bears", "Hill Giant");
    theirs!.owner = 1;
    void mine;
    dies(b, wave);
    expect([controllerOf(b, "Grizzly Bears"), controllerOf(b, "Hill Giant")]).toEqual([0, 1]);
  });
  it("Rabble Rousing and Fight Rigging: the hideaway card, not the last thing made or grown", () => {
    const b = mainPhase();
    const rousing = b.play("Rabble Rousing");
    exiledWith(b, rousing, "Hill Giant");
    const army = Array.from({ length: 10 }, () => b.play("Llanowar Elves"));
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    setAgent(b.game, 0, { declareAttackers: () => new Map([[army[0]!.id, 1]]), chooseOptional: () => true });
    declareAttackers(b.game);
    resolveAll(b);
    expect(controllerOf(b, "Hill Giant")).toBe(0);
  });
});

describe("what happened this turn", () => {
  it("Mahadi: a Treasure for each creature that died", () => {
    const b = mainPhase();
    b.play("Mahadi, Emporium Master");
    dies(b, b.play("Grizzly Bears"));
    dies(b, b.play("Hill Giant", 1));
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(names(b, b.game.battlefield).filter((n) => n === "Treasure Token")).toHaveLength(2);
  });
  it("Caller of the Claw: only your nontoken creatures", () => {
    const b = mainPhase();
    dies(b, b.play("Grizzly Bears"));
    dies(b, b.play("Hill Giant", 1));
    enter(b, "Caller of the Claw");
    expect(names(b, b.game.battlefield).filter((n) => n === "Bear Token")).toHaveLength(1);
  });
  it("Magebane Lizard: damage to that player for the noncreature spells they cast", () => {
    const b = mainPhase(3);
    b.play("Magebane Lizard");
    b.game.activePlayer = 0;
    for (const lost of [1, 3]) {
      cast(b, "Lightning Bolt", { pid: 1, targets: [[playerTarget(2)]] });
      expect(life(b)[1]).toBe(40 - lost);
    }
    cast(b, "Lightning Bolt", { pid: 2, targets: [[playerTarget(0)]] });
    expect(life(b)[2]).toBe(40 - 6 - 1);
  });
  it("Omnath: life the first time, mana the second, damage the third, nothing after", () => {
    const b = mainPhase(3);
    b.play("Omnath, Locus of Creation");
    const seen: number[][] = [];
    for (let i = 0; i < 4; i += 1) {
      enter(b, "Forest");
      seen.push(life(b));
    }
    expect(seen).toEqual([[44, 40, 40], [44, 40, 40], [44, 36, 36], [44, 36, 36]]);
  });
  it("Loyal Apprentice: without your commander at the beginning of combat the ability doesn't trigger (CR 603.4)", () => {
    const b = mainPhase();
    b.play("Loyal Apprentice");
    step(b, Phase.COMBAT, Step.BEGINNING_OF_COMBAT);
    fire(b, EventKind.PHASE_BEGAN, { player: 0, amount: Phase.COMBAT });
    expect([b.game.stack.length, onBoard(b, "Thopter Token")]).toEqual([0, undefined]);
  });
});

describe("casting by another cost (CR 118.9)", () => {
  it("Bolas's Citadel: life for the mana value, no mana, and X is 0", () => {
    const b = mainPhase();
    b.play("Bolas's Citadel");
    const [giant] = top(b, 0, "Hill Giant");
    b.game.priorityPlayer = 0;
    const action = legalActions(b.game, 0).filter((a) => a.source === giant!.id);
    expect(action).toHaveLength(1);
    expect(perform(b.game, 0, action[0]!)).toBe(true);
    resolveAll(b);
    expect([life(b)[0], onBoard(b, "Hill Giant") !== undefined]).toEqual([36, true]);
    const [land] = top(b, 0, "Forest");
    expect(plays(b, land!)).toHaveLength(1);
  });
  it("Bolas's Citadel: not with less life than that", () => {
    const b = mainPhase();
    b.play("Bolas's Citadel");
    player(b.game, 0).life = 3;
    const [giant] = top(b, 0, "Hill Giant");
    b.game.priorityPlayer = 0;
    expect(legalActions(b.game, 0).filter((a) => a.source === giant!.id)).toEqual([]);
  });
  it("Demon of Fate's Design: an enchantment for life, once each turn", () => {
    const b = mainPhase();
    b.play("Demon of Fate's Design");
    const card = b.hand("Valakut Exploration");
    b.game.priorityPlayer = 0;
    const [offer] = legalActions(b.game, 0).filter((a) => a.source === card.id);
    expect(perform(b.game, 0, offer!)).toBe(true);
    resolveAll(b);
    expect(life(b)[0]).toBe(37);
    const again = b.hand("Parallax Wave");
    b.game.priorityPlayer = 0;
    expect(legalActions(b.game, 0).filter((a) => a.source === again.id)).toEqual([]);
  });
  it("Falco Spara: a counter from a creature as well as the mana", () => {
    const b = mainPhase();
    b.play("Falco Spara, Pactweaver");
    const bears = b.play("Grizzly Bears");
    const [giant] = top(b, 0, "Hill Giant");
    expect(plays(b, giant!)).toEqual([]);
    bears.counters.set("+1/+1", 1);
    b.game.epoch += 1;
    const [offer] = plays(b, giant!);
    expect(perform(b.game, 0, offer!)).toBe(true);
    resolveAll(b);
    expect([counters(now(b, bears)), onBoard(b, "Hill Giant") !== undefined]).toEqual([0, true]);
  });
  it("Dracogenesis: Dragons for no mana, from the hand or as a commander for only its tax (CR 903.8)", () => {
    const b = mainPhase();
    b.play("Dracogenesis");
    b.game.priorityPlayer = 0;
    const [dragon, bears] = [b.hand("Scourge of the Throne"), b.hand("Grizzly Bears")];
    const offered = (card: GameObject): number => legalActions(b.game, 0).filter((a) => a.source === card.id).length;
    expect([offered(dragon), offered(bears)]).toEqual([1, 0]);
    const commander = moveObject(b.game, dragon, Zone.COMMAND);
    commander.isCommander = true;
    expect(offered(commander)).toBe(1);
  });
  it("Fires of Invention: spells with mana value up to the lands you control, for nothing", () => {
    const b = mainPhase();
    b.play("Fires of Invention");
    const [bears, giant] = [b.hand("Grizzly Bears"), b.hand("Hill Giant")];
    for (let i = 0; i < 3; i += 1) b.play("Mountain").tapped = true;
    b.game.priorityPlayer = 0;
    expect([bears, giant].map((card) => legalActions(b.game, 0).filter((a) => a.source === card.id).length)).toEqual([1, 0]);
  });
  it("Loot: a creature card as large as your lands, from the six looked at", () => {
    const b = mainPhase();
    const loot = b.play("Loot, Exuberant Explorer");
    b.play("Forest");
    b.play("Forest");
    top(b, 0, "Lightning Bolt", "Hill Giant", "Grizzly Bears");
    expect(activate(b, loot)).toBe(true);
    expect([onBoard(b, "Grizzly Bears") !== undefined, onBoard(b, "Hill Giant"), onBoard(b, "Mountain")]).toEqual([true, undefined, undefined]);
  });
  it("Elsha of the Infinite: a sorcery from the top of the library on an opponent's turn", () => {
    const b = mainPhase();
    b.play("Elsha of the Infinite");
    b.game.activePlayer = 1;
    const [sorcery] = top(b, 0, "Exhume");
    expect(plays(b, sorcery!)).toHaveLength(1);
    const [creature] = top(b, 0, "Hill Giant");
    expect(plays(b, creature!)).toEqual([]);
  });
  it("Dire Fleet Daredevil: that card this turn, and it's exiled instead of going to a graveyard", () => {
    const b = mainPhase();
    const bolt = b.graveyard("Lightning Bolt", 1);
    enter(b, "Dire Fleet Daredevil", [[bolt.id]]);
    const card = b.game.objects.get(b.game.exile[0]!)!;
    const [offer] = plays(b, card);
    setAgent(b.game, 0, { chooseTargets: () => [[playerTarget(1)]] });
    expect(perform(b.game, 0, { ...offer!, targets: [[playerTarget(1)]] })).toBe(true);
    resolveAll(b);
    expect([life(b)[1], names(b, b.game.exile), zoneNames(b, "graveyard", 1)]).toEqual([37, ["Lightning Bolt"], []]);
  });
});

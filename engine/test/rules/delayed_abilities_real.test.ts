// Delayed triggered abilities set up inside other abilities, on real cards
// (CR 603.7): each a whole ability of its own, whose "it" and "that player"
// are the ones its condition names. The cards' IR is in
// delayed_abilities_cards.json, exported by mtgfish.ir.store.card_document.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { CardDocument } from "../../src/ir";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { addCounters, attach, dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import DOCS from "./delayed_abilities_cards.json";
import { activate, aim, cast, enter, fire, life, mainPhase, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";

addRealDocuments(DOCS as unknown as CardDocument[]);

const hits = (b: RealBoard, source: GameObject, target: GameObject | number, amount: number): void => {
  dealDamage(b.game, target as never, amount, { source: source.id, sourceController: source.controller, combat: true });
  resolveAll(b);
};
const counters = (obj: GameObject | undefined): number => obj?.counters.get("+1/+1") ?? 0;
const newest = (b: RealBoard, name: string): GameObject =>
  b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => b.chars(o).name === name).at(-1)!;
/** Use a permanent's mana ability; anything it sets up goes on from there. */
function tapForMana(b: RealBoard, obj: GameObject): void {
  b.game.priorityPlayer = 0;
  aim(b, [], 0);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_MANA_ABILITY && a.source === obj.id);
  expect(act).toBeDefined();
  expect(perform(b.game, 0, act!)).toBe(true);
  resolveAll(b);
}

describe("whenever something happens this turn (CR 603.7b)", () => {
  it("Noxious Assault: each blocker's own controller gets a poison counter, this turn only", () => {
    const b = mainPhase();
    const mine = b.play("Grizzly Bears", 0);
    const theirs = b.play("Wall of Stone", 1);
    expect(cast(b, "Noxious Assault")).toBe(true);
    expect(size(b, mine)).toEqual([4, 4]);
    expect(size(b, theirs)).toEqual([0, 8]);
    fire(b, EventKind.BLOCKS, { objectId: theirs.id, player: 1, source: mine.id });
    expect(b.game.players.map((p) => p.poison)).toEqual([0, 1]);
    fire(b, EventKind.BLOCKS, { objectId: theirs.id, player: 1, source: mine.id });
    expect(b.game.players.map((p) => p.poison)).toEqual([0, 2]);
    b.game.turn += 1;
    fire(b, EventKind.BLOCKS, { objectId: theirs.id, player: 1, source: mine.id });
    expect(b.game.players.map((p) => p.poison)).toEqual([0, 2]);
  });
  it("Vizkopa Guildmage: that much life, once for each time it was activated", () => {
    const b = mainPhase(3);
    const mage = b.play("Vizkopa Guildmage");
    activate(b, mage, {}, 1);
    activate(b, mage, {}, 1);
    cast(b, "Healing Salve", { targets: [[playerTarget(0)]], more: { chooseModes: () => [0] } });
    expect(life(b)).toEqual([43, 34, 34]);
  });
  it("Duskmantle Guildmage: a life for each card put into an opponent's graveyard, not into yours", () => {
    const b = mainPhase();
    const mage = b.play("Duskmantle Guildmage");
    activate(b, mage, {}, 0);
    activate(b, mage, { targets: [[playerTarget(1)]] }, 1);
    expect(life(b)).toEqual([40, 38]);
    activate(b, mage, { targets: [[playerTarget(0)]] }, 1);
    expect(life(b)).toEqual([40, 38]);
  });
  it("Massacre Girl: each death shrinks every other creature again", () => {
    const b = mainPhase();
    const one = b.play("Grizzly Bears", 1);
    fire(b, EventKind.TURN_BEGAN);
    dealDamage(b.game, one, 1, { source: one.id, sourceController: 1 }); // dies to the first -1/-1
    const wall = b.play("Wall of Stone", 1);
    const girl = enter(b, "Massacre Girl");
    expect(b.game.objects.get(one.id)?.zone === one.zone && b.game.battlefield.includes(one.id)).toBe(false);
    expect(size(b, wall)).toEqual([-2, 6]);
    expect(size(b, girl)).toEqual([4, 4]);
  });
  it("Bonus Round: whoever casts it copies it", () => {
    const b = mainPhase(3);
    cast(b, "Bonus Round");
    cast(b, "Lightning Bolt", { pid: 1, targets: [[playerTarget(0)]], more: { chooseNewTargets: () => [[playerTarget(2)]] } });
    expect(life(b)).toEqual([37, 40, 37]);
    cast(b, "Lightning Bolt", { pid: 0, targets: [[playerTarget(1)]] });
    expect(life(b)).toEqual([37, 34, 37]);
  });
});

describe("the next time only (CR 603.7b)", () => {
  it("Yuna: the next creature spell enters with two additional counters, and no later one", () => {
    const b = mainPhase();
    const yuna = b.play("Yuna, Grand Summoner");
    yuna.summoningSick = false;
    tapForMana(b, yuna);
    cast(b, "Divination");
    const kept = enter(b, "Wall of Stone"); // not cast
    expect(counters(kept)).toBe(0);
    cast(b, "Grizzly Bears");
    expect(counters(newest(b, "Grizzly Bears"))).toBe(2);
    cast(b, "Grizzly Bears");
    expect(counters(newest(b, "Grizzly Bears"))).toBe(0);
  });
  it("Runadi: a spell with mana value 6 enters with two", () => {
    const b = mainPhase();
    b.play("Runadi, Behemoth Caller");
    cast(b, "Colossal Dreadmaw");
    expect(counters(newest(b, "Colossal Dreadmaw"))).toBe(2);
    cast(b, "Grizzly Bears");
    expect(counters(newest(b, "Grizzly Bears"))).toBe(0);
  });
  it("Sword of Wealth and Power: the next instant or sorcery spell is copied", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears");
    const sword = b.play("Sword of Wealth and Power");
    attach(b.game, sword, bears);
    hits(b, bears, 1, 2);
    expect(life(b)[1]).toBe(38);
    cast(b, "Lightning Bolt", { targets: [[playerTarget(1)]] });
    expect(life(b)[1]).toBe(32);
    cast(b, "Lightning Bolt", { targets: [[playerTarget(1)]] });
    expect(life(b)[1]).toBe(29);
  });
  it("Magus Lucea Kane: a spell or an ability with {X}, whichever comes first", () => {
    const b = mainPhase();
    const kane = b.play("Magus Lucea Kane");
    kane.summoningSick = false;
    tapForMana(b, kane);
    cast(b, "Lightning Bolt", { targets: [[playerTarget(1)]] });
    expect(life(b)[1]).toBe(37); // no {X} in its cost
    const cinder = b.play("Cinder Elemental");
    cinder.summoningSick = false;
    activate(b, cinder, { targets: [[playerTarget(1)]], x: 4 });
    expect(life(b)[1]).toBe(29);
  });
});

describe("whenever that creature ... this turn", () => {
  it("Hunter's Insight: damage to a player or a planeswalker, by that creature alone", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears");
    const other = b.play("Colossal Dreadmaw");
    const jace = b.play("Jace Beleren", 1);
    jace.counters.set("loyalty", 5);
    cast(b, "Hunter's Insight", { targets: [[bears.id]] });
    const before = player(b.game, 0).hand.length;
    hits(b, other, 1, 6);
    expect(player(b.game, 0).hand.length).toBe(before);
    hits(b, bears, 1, 2);
    expect(player(b.game, 0).hand.length).toBe(before + 2);
    hits(b, bears, jace, 1);
    expect(player(b.game, 0).hand.length).toBe(before + 3);
  });
  it("Arcbond: that creature deals it, to each other creature and each player", () => {
    const b = mainPhase();
    const wall = b.play("Wall of Stone");
    const bears = b.play("Grizzly Bears", 1);
    cast(b, "Arcbond", { targets: [[wall.id]] });
    cast(b, "Lightning Bolt", { targets: [[wall.id]] });
    expect(life(b)).toEqual([37, 37]);
    expect(b.game.battlefield.includes(bears.id)).toBe(false);
    expect(wall.damage).toBe(3);
  });
  it("Showdown of the Skalds' later chapters choose their target as they trigger", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears");
    const saga = b.play("Showdown of the Skalds");
    saga.counters.set("lore", 2);
    aim(b, [], 0);
    fire(b, EventKind.COUNTER_ADDED, { objectId: saga.id, player: 0, amount: 1, data: ["lore", 1] });
    cast(b, "Shock", { targets: [[playerTarget(1)]], more: { chooseTargets: () => [[bears.id]] } });
    expect(counters(bears)).toBe(1);
  });
});

describe("each other opponent", () => {
  it("Hydra Omnivore: the two it didn't hit", () => {
    const b = mainPhase(4);
    const hydra = b.play("Hydra Omnivore");
    hits(b, hydra, 2, 8);
    expect(life(b)).toEqual([40, 32, 32, 32]);
  });
  it("Vincent: only with power 7 or greater", () => {
    const b = mainPhase(3);
    const vincent = b.play("Vincent, Vengeful Atoner");
    hits(b, vincent, 1, 3);
    expect(life(b)).toEqual([40, 37, 40]);
    addCounters(b.game, vincent, "+1/+1", 9);
    hits(b, vincent, 1, 3);
    expect(life(b)).toEqual([40, 34, 37]);
  });
});

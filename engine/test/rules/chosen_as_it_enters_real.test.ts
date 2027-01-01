/** What a permanent's choice as it enters goes on to mean: anchor words, a player, a number, odd or even, a colour, a type. */
import { describe, expect, test } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { invalidateAllCharacteristics } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { attach, dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { protectedFrom } from "../../src/rules/cr100_game_concepts/protection";
import { hasKeyword, hasSubtype } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { activate, cast, life, mainPhase, onBoard, resolveAll, size } from "./play_util";
import { emit } from "../../src/rules/emit";
import { event, EventKind } from "../../src/kernel/events";
import { legalActions } from "../../src/rules/legality";
import { poolSnapshot } from "../../src/rules/cr100_game_concepts/mana_pool";
import { activationManaCost } from "../../src/rules/cr600_spells_and_abilities/activation_costs";
import { addRealDocuments, type RealBoard } from "./real_cards";
import cards from "./chosen_as_it_enters_cards.json";

addRealDocuments(cards as never);

/** `name` cast and resolved with this choice made as it enters. */
function chosen(b: RealBoard, name: string, choice: unknown, pid = 0): GameObject {
  expect(cast(b, name, { pid, more: { chooseQuality: () => choice } })).toBe(true);
  resolveAll(b);
  return onBoard(b, name)!;
}
const begins = (b: RealBoard, kind: EventKind, pid: number, amount: number): void => {
  b.game.activePlayer = pid;
  emit(b.game, event(kind, { player: pid, amount }));
  resolveAll(b);
};
const upkeep = (b: RealBoard, pid: number): void => begins(b, EventKind.UPKEEP, pid, 0);
const beginCombat = (b: RealBoard, pid = 0): void => {
  b.game.phase = Phase.COMBAT;
  begins(b, EventKind.PHASE_BEGAN, pid, Phase.COMBAT);
};
/** How much mana is in the pool once this land is tapped for it. */
function tapped(b: RealBoard, land: GameObject, pid = 0): number {
  const pool = b.game.players[pid]!.manaPool;
  const held = (): number => poolSnapshot(pool).reduce((sum, [, n]) => sum + n, 0);
  const before = held();
  b.game.priorityPlayer = pid;
  const action = legalActions(b.game, pid).find((a) => a.kind === ActionKind.ACTIVATE_MANA_ABILITY && a.source === land.id)!;
  perform(b.game, pid, action);
  resolveAll(b);
  return held() - before;
}
const subtype = (b: RealBoard, o: GameObject, s: string): boolean => hasSubtype(b.chars(o), s);

describe("anchor words (CR 607.2m, 614.12b)", () => {
  test("Frostcliff Siege: Temur is a static ability, Jeskai a triggered one, and only the one chosen is there", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    chosen(b, "Frostcliff Siege", "Temur");
    expect(size(b, bears)).toEqual([3, 2]);
    expect(hasKeyword(b.chars(bears), "Trample")).toBe(true);
    const c = mainPhase();
    const same = c.play("Grizzly Bears", 0);
    chosen(c, "Frostcliff Siege", "Jeskai");
    expect(size(c, same)).toEqual([2, 2]);
  });
  test("with no one to ask, the first word is the one", () => {
    const b = mainPhase();
    cast(b, "Citadel Siege", {});
    resolveAll(b);
    expect(onBoard(b, "Citadel Siege")!.chosenWord).toBe("Khans");
  });
});

describe("a player (CR 607.2d)", () => {
  test("Stuffy Doll: the damage it is dealt goes to the chosen one", () => {
    const b = mainPhase(3);
    const doll = chosen(b, "Stuffy Doll", 2);
    dealDamage(b.game, doll, 5, { source: doll.id, sourceController: 0 });
    resolveAll(b);
    expect(life(b)).toEqual([40, 40, 35]);
  });
  test("The Rack: 3 minus the cards in their hand, on their upkeep alone", () => {
    const b = mainPhase(3);
    chosen(b, "The Rack", 1);
    b.hand("Grizzly Bears", 1);
    upkeep(b, 2);
    expect(life(b)).toEqual([40, 40, 40]);
    upkeep(b, 1);
    expect(life(b)).toEqual([40, 38, 40]);
  });
  test("True-Name Nemesis: protection from what that player controls, and no one else's (CR 702.16k)", () => {
    const b = mainPhase(3);
    const nemesis = chosen(b, "True-Name Nemesis", 1);
    expect(protectedFrom(b.game, nemesis, b.play("Grizzly Bears", 1))).toBe(true);
    expect(protectedFrom(b.game, nemesis, b.play("Grizzly Bears", 2))).toBe(false);
  });
});

describe("a number, odd or even", () => {
  test("Talion: a spell with that mana value, power or toughness", () => {
    const b = mainPhase();
    chosen(b, "Talion, the Kindly Lord", 2);
    b.game.activePlayer = 1;
    cast(b, "Grizzly Bears", { pid: 1 });
    resolveAll(b);
    expect(life(b)).toEqual([40, 38]);
    cast(b, "Serra Angel", { pid: 1 });
    resolveAll(b);
    expect(life(b)).toEqual([40, 38]);
  });
  test("Extinction Event: odd exiles the odd", () => {
    const b = mainPhase();
    const [two, five] = [b.play("Grizzly Bears", 1), b.play("Serra Angel", 1)];
    cast(b, "Extinction Event", { more: { chooseQuality: () => "odd" } });
    resolveAll(b);
    expect([two.zone, b.game.battlefield.includes(five.id)]).toEqual([Zone.BATTLEFIELD, false]);
  });
  test("Lavabrink Venturer: protection from the even ones", () => {
    const b = mainPhase();
    const venturer = chosen(b, "Lavabrink Venturer", "even");
    expect(protectedFrom(b.game, venturer, b.play("Grizzly Bears", 1))).toBe(true);
    expect(protectedFrom(b.game, venturer, b.play("Serra Angel", 1))).toBe(false);
  });
});

describe("protection given by something else", () => {
  test("Flickering Ward: of the colour the Aura chose, and the Aura stays (CR 702.16n)", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    const ward = b.play("Flickering Ward", 0);
    ward.chosenColor = Color.WHITE;
    attach(b.game, ward, bears);
    invalidateAllCharacteristics(b.game);
    settle(b.game);
    expect(ward.attachedTo).toBe(bears.id);
    expect(protectedFrom(b.game, bears, b.play("Serra Angel", 1))).toBe(true);
    const other = b.play("Spectra Ward", 1);
    attach(b.game, other, bears);
    invalidateAllCharacteristics(b.game);
    settle(b.game);
    expect(b.game.battlefield.includes(other.id)).toBe(false); // white, and the Flickering Ward spares only itself
  });
  test("Brave the Elements: white creatures, from the chosen colour, for the turn", () => {
    const b = mainPhase();
    const [angel, bears] = [b.play("Serra Angel", 0), b.play("Grizzly Bears", 0)];
    cast(b, "Brave the Elements", { more: { chooseQuality: () => Color.GREEN } });
    resolveAll(b);
    const theirs = b.play("Grizzly Bears", 1);
    expect([protectedFrom(b.game, angel, theirs), protectedFrom(b.game, bears, theirs)]).toEqual([true, false]);
  });
  test("Cliffside Rescuer: from each of your opponents, not from you", () => {
    const b = mainPhase(3);
    const rescuer = b.play("Cliffside Rescuer", 0);
    const bears = b.play("Grizzly Bears", 0);
    rescuer.summoningSick = false;
    expect(activate(b, rescuer, { targets: [[bears.id]] })).toBe(true);
    resolveAll(b);
    expect([0, 1, 2].map((p) => protectedFrom(b.game, bears, b.play("Serra Angel", p)))).toEqual([false, true, true]);
  });
});

describe("every creature type, the chosen type, the chosen colour", () => {
  test("Maskwood Nexus: creatures, creature spells and creature cards everywhere but another player's", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    const [held, buried] = [b.hand("Serra Angel", 0), b.graveyard("Serra Angel", 0)];
    const [theirs, shock] = [b.play("Grizzly Bears", 1), b.hand("Lightning Bolt", 0)];
    b.play("Maskwood Nexus", 0);
    invalidateAllCharacteristics(b.game);
    expect([bears, held, buried].map((o) => subtype(b, o, "Goblin"))).toEqual([true, true, true]);
    expect([theirs, shock].map((o) => subtype(b, o, "Goblin"))).toEqual([false, false]);
    expect(subtype(b, bears, "Equipment")).toBe(false);
  });
  test("Arcane Adaptation adds the type, Conspiracy replaces the others", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    chosen(b, "Arcane Adaptation", "Elf");
    expect([subtype(b, bears, "Elf"), subtype(b, bears, "Bear")]).toEqual([true, true]);
    chosen(b, "Conspiracy", "Goblin");
    expect([subtype(b, bears, "Goblin"), subtype(b, bears, "Bear")]).toEqual([true, false]);
  });
  test("Painter's Servant: every card is that colour too", () => {
    const b = mainPhase();
    const [bears, held] = [b.play("Grizzly Bears", 1), b.hand("Serra Angel", 1)];
    chosen(b, "Painter's Servant", Color.BLUE);
    expect([b.chars(bears).colors, b.chars(held).colors]).toEqual([Color.BLUE | Color.GREEN, Color.BLUE | Color.WHITE]);
  });
  test("Multiversal Passage is the land chosen, and taps for its mana (CR 305.7)", () => {
    const b = mainPhase();
    const passage = b.play("Multiversal Passage", 0);
    passage.chosenType = "Island";
    invalidateAllCharacteristics(b.game);
    expect(subtype(b, passage, "Island")).toBe(true);
    expect(b.chars(passage).abilities.length).toBe(1);
  });
});

describe("mana of the chosen colour", () => {
  test("Caged Sun: a land that makes that colour makes one more", () => {
    const b = mainPhase();
    const sun = b.play("Caged Sun", 0);
    sun.chosenColor = Color.GREEN;
    invalidateAllCharacteristics(b.game);
    const [forest, island] = [b.play("Forest", 0), b.play("Island", 0)];
    expect(tapped(b, forest)).toBe(2);
    expect(tapped(b, island)).toBe(1);
  });
  test("Gauntlet of Power: whoever's basic land it is", () => {
    const b = mainPhase();
    const gauntlet = b.play("Gauntlet of Power", 0);
    gauntlet.chosenColor = Color.GREEN;
    invalidateAllCharacteristics(b.game);
    expect(tapped(b, b.play("Forest", 1), 1)).toBe(2);
  });
  test("Throne of Eldraine draws with mana of that colour only", () => {
    const b = mainPhase();
    const throne = b.play("Throne of Eldraine", 0);
    throne.chosenColor = Color.GREEN;
    invalidateAllCharacteristics(b.game);
    const draws = b.chars(throne).abilities.find((a) => String(a.text).includes("Draw two cards"))!;
    expect(String(activationManaCost(b.game, throne, draws as never).symbols.map((s) => s.colors))).toBe("16,16,16");
  });
});

describe("the same for each keyword", () => {
  test("Odric, Lunarch Marshal: what one creature has, all gain", () => {
    const b = mainPhase();
    b.play("Odric, Lunarch Marshal", 0);
    const bears = b.play("Grizzly Bears", 0);
    b.play("Serra Angel", 0);
    b.play("Vampire Nighthawk", 0);
    beginCombat(b);
    expect(["Flying", "Vigilance", "Lifelink", "Haste"].map((k) => hasKeyword(b.chars(bears), k))).toEqual([true, true, true, false]);
  });
});

describe("prepared (CR 722.3)", () => {
  test("Woodwork Prodigy becomes prepared on its upkeep, once", () => {
    const b = mainPhase();
    const prodigy = b.play("Woodwork Prodigy // Soul Tether", 0);
    expect(b.game.preparedPermanents.has(prodigy.id)).toBe(false);
    upkeep(b, 0);
    expect(b.game.preparedPermanents.has(prodigy.id)).toBe(true);
  });
});

describe("a player who loses", () => {
  test("Blood Tyrant gets its counters", async () => {
    const { playerLoses } = await import("../../src/rules/cr100_game_concepts/actions");
    const b = mainPhase(3);
    const tyrant = b.play("Blood Tyrant", 0);
    playerLoses(b.game, 2, 1 as never);
    resolveAll(b);
    expect((tyrant.counters as Map<string, number>).get("+1/+1")).toBe(5);
  });
});

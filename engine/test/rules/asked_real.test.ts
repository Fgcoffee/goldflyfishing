/** Questions an "if" asks (CR 603.4, 608.2c): where this is, where something came from, what mana was spent, what happened this turn. */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { loseLife, gainLife } from "../../src/rules/cr100_game_concepts/actions";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { aim, cast, dies, enter, fire, life, mainPhase, names, onBoard, resolveAll } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./asked_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const RED = 8, GREEN = 16, BLUE = 2;
/** Cast it with just this mana. */
function castWith(b: RealBoard, name: string, colours: number[], targets: number[][] = []): void {
  const card = b.hand(name, 0);
  for (const colour of colours) addMana(player(b.game, 0).manaPool, manaKind(colour), 1);
  aim(b, targets);
  b.game.priorityPlayer = 0;
  const wanted = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  perform(b.game, 0, { ...wanted, targets: [] });
  resolveAll(b);
}
const commander = (b: RealBoard, name: string): GameObject => {
  const card = moveObject(b.game, b.hand(name, 0), Zone.COMMAND);
  card.isCommander = true;
  return card;
};
const count = (b: RealBoard, name: string): number => names(b, b.game.battlefield).filter((n) => n === name).length;

describe("where this is", () => {
  it.each(["command", "battlefield", "graveyard"])("makes a Vampire from the %s (Edgar Markov, eminence)", (where) => {
    const b = mainPhase();
    if (where === "command") commander(b, "Edgar Markov");
    else if (where === "battlefield") b.play("Edgar Markov", 0);
    else b.graveyard("Edgar Markov", 0);
    cast(b, "Vampire Nighthawk");
    expect(count(b, "Vampire Token")).toBe(where === "graveyard" ? 0 : 1);
    cast(b, "Grizzly Bears");
    expect(count(b, "Vampire Token")).toBe(where === "graveyard" ? 0 : 1);
  });

  it.each([
    ["graveyard", 1],
    ["battlefield", 0],
  ])("pays from the graveyard only (Genesis, %s)", (where, back) => {
    const b = mainPhase();
    if (where === "graveyard") b.graveyard("Genesis", 0);
    else b.play("Genesis", 0);
    const bears = b.graveyard("Grizzly Bears", 0);
    for (let i = 0; i < 3; i += 1) b.play("Forest", 0);
    aim(b, [[bears.id]], 0, { chooseOptional: () => true, choosePay: () => true });
    fire(b, EventKind.UPKEEP, { player: 0 });
    expect(b.game.players[0]!.hand).toHaveLength(back);
  });

  it("takes a time counter for an opponent's spell only while suspended (Deep-Sea Kraken)", () => {
    const b = mainPhase();
    const kraken = moveObject(b.game, b.hand("Deep-Sea Kraken", 0), Zone.EXILE);
    kraken.counters.set("time", 9);
    cast(b, "Grizzly Bears", { pid: 0 });
    expect(counterCount(kraken, "time")).toBe(9);
    b.game.activePlayer = 1;
    cast(b, "Grizzly Bears", { pid: 1 });
    expect(counterCount(kraken, "time")).toBe(8);
  });

  it("comes back from the graveyard when an opponent mills a nonland card (Infesting Radroach)", () => {
    const b = mainPhase();
    b.graveyard("Infesting Radroach", 0);
    for (const name of ["Mountain", "Grizzly Bears"]) {
      const card = b.hand(name, 1);
      moveObject(b.game, card, Zone.LIBRARY);
    }
    aim(b, [], 0, { chooseOptional: () => true });
    cast(b, "Glimpse the Unthinkable", { targets: [[-2]], more: { chooseOptional: () => true } });
    expect(names(b, b.game.players[0]!.hand)).toEqual(["Infesting Radroach"]);
  });
});

describe("where it came from", () => {
  it("counts a creature from a graveyard, among the others that came with it or not (Celes)", () => {
    const b = mainPhase();
    const celes = b.play("Celes, Rune Knight", 0);
    enter(b, "Grizzly Bears");
    expect(counterCount(celes, "+1/+1")).toBe(0);
    moveObject(b.game, b.graveyard("Hill Giant", 0), Zone.BATTLEFIELD);
    resolveAll(b);
    expect(counterCount(celes, "+1/+1")).toBe(1);
    const [hand, dead] = [b.hand("Grizzly Bears", 0), b.graveyard("Hill Giant", 0)];
    moveObject(b.game, hand, Zone.BATTLEFIELD);
    moveObject(b.game, dead, Zone.BATTLEFIELD);
    resolveAll(b);
    expect(counterCount(celes, "+1/+1")).toBe(2);
  });

  it("returns at the next end step for a creature from your graveyard (Prized Amalgam)", () => {
    const b = mainPhase();
    b.graveyard("Prized Amalgam", 0);
    enter(b, "Grizzly Bears");
    moveObject(b.game, b.graveyard("Hill Giant", 1), Zone.BATTLEFIELD, { toPlayer: 0 });
    resolveAll(b);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(onBoard(b, "Prized Amalgam")).toBeUndefined();
    moveObject(b.game, b.graveyard("Hill Giant", 0), Zone.BATTLEFIELD);
    resolveAll(b);
    expect(onBoard(b, "Prized Amalgam")).toBeUndefined();
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(onBoard(b, "Prized Amalgam")?.tapped).toBe(true);
  });

  it("notes what left your graveyard, and nobody else's (Gau)", () => {
    const b = mainPhase();
    b.play("Gau, Feral Youth", 0);
    moveObject(b.game, b.graveyard("Mountain", 1), Zone.EXILE);
    fire(b, EventKind.END_STEP, { player: 1 });
    expect(life(b)).toEqual([40, 40]);
    moveObject(b.game, b.graveyard("Mountain", 0), Zone.EXILE);
    fire(b, EventKind.END_STEP, { player: 1 });
    expect(life(b)[1]).toBeLessThan(40);
  });
});

describe("what happened this turn", () => {
  it("adds the quest counter on an opponent's end step, unless you lost life (Luminarch Ascension)", () => {
    const b = mainPhase();
    const ascension = b.play("Luminarch Ascension", 0);
    aim(b, [], 0, { chooseOptional: () => true });
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(counterCount(ascension, "quest")).toBe(0);
    fire(b, EventKind.END_STEP, { player: 1 });
    expect(counterCount(ascension, "quest")).toBe(1);
    loseLife(b.game, 0, 1);
    fire(b, EventKind.END_STEP, { player: 1 });
    expect(counterCount(ascension, "quest")).toBe(1);
  });

  it("wants both the gain and the loss (Lunar Convocation)", () => {
    const b = mainPhase();
    b.play("Lunar Convocation", 0);
    gainLife(b.game, 0, 1);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect([life(b)[1], count(b, "Bat Token")]).toEqual([39, 0]);
    loseLife(b.game, 0, 1);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect([life(b)[1], count(b, "Bat Token")]).toEqual([38, 1]);
  });

  it("is sacrificed with no creatures about (Pestilence)", () => {
    const b = mainPhase();
    b.play("Pestilence", 0);
    const bears = b.play("Grizzly Bears", 1);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(onBoard(b, "Pestilence")).toBeDefined();
    dies(b, bears);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(onBoard(b, "Pestilence")).toBeUndefined();
  });

  it.each([
    [false, [38, 40]],
    [true, [40, 38]],
  ])("is void once a nonland permanent has left (Decode Transmissions, %s)", (left, lives) => {
    const b = mainPhase();
    if (left) dies(b, b.play("Grizzly Bears", 1));
    else dies(b, b.play("Forest", 1));
    cast(b, "Decode Transmissions");
    expect([life(b), b.game.players[0]!.hand.length]).toEqual([lives, 2]);
  });
});

describe("the mana spent on it", () => {
  it.each([
    [[GREEN, GREEN, RED, RED, RED], 1, 0],
    [[BLUE, BLUE, RED, RED, RED], 0, 1],
    [[BLUE, GREEN, RED, RED, RED], 0, 0],
    [[BLUE, BLUE, GREEN, GREEN, RED], 1, 1],
  ])("asks which colours paid for it (Wistfulness, %s)", (colours, exiled, drew) => {
    const b = mainPhase();
    const ring = b.play("Sol Ring", 1);
    castWith(b, "Wistfulness", colours, [[ring.id]]);
    expect(onBoard(b, "Wistfulness")).toBeDefined();
    expect(b.game.exile).toHaveLength(exiled);
    expect(b.game.players[0]!.graveyard).toHaveLength(drew);
  });
});


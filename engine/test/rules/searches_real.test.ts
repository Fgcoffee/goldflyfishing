/** Searching a library (CR 701.23) for cards that must fit together, and what becomes of them, on real cards. */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { moveObject } from "../../src/rules/zones";
import { playerTarget } from "../../src/kernel/ids";
import { setAgent } from "./agent_util";
import { activate, cast, dies, mainPhase, names, onBoard } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./searches_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

/** Their library holds only these, and they are found in this order when asked. */
function library(b: RealBoard, cards: readonly string[], pid = 0): void {
  for (const id of [...player(b.game, pid).library]) moveObject(b.game, b.game.objects.get(id)!, Zone.EXILE, { toPlayer: pid });
  for (const card of [...cards].reverse()) moveObject(b.game, b.hand(card, pid), Zone.LIBRARY, { toPlayer: pid, toTop: true });
}
const hand = (b: RealBoard): string[] => names(b, player(b.game, 0).hand);
const graveyard = (b: RealBoard): string[] => names(b, player(b.game, 0).graveyard);
/** Everything on the battlefield with one of these names, sorted. */
const there = (b: RealBoard, ...cards: string[]): string[] => names(b, b.game.battlefield).filter((n) => cards.includes(n));
/** Pick these cards, by name, in this order. */
const picks = (b: RealBoard, ...wanted: string[]): Record<string, unknown> => ({
  chooseOptional: () => true,
  chooseObjects: (_g: unknown, _p: unknown, _e: unknown, from: readonly GameObject[]) => {
    const left = [...from];
    return wanted.flatMap((name) => {
      const at = left.findIndex((o) => b.chars(o).name === name);
      return at < 0 ? [] : left.splice(at, 1);
    });
  },
});
function counting(b: RealBoard, kind: EventKind): () => number {
  let n = 0;
  b.game.observer = (_g, e) => void (e.kind === kind && (n += 1));
  return () => n;
}

describe("cards that must fit together", () => {
  it("Myriad Landscape: two basics that share a land type", () => {
    const b = mainPhase();
    const land = b.play("Myriad Landscape");
    library(b, ["Forest", "Plains", "Forest"]);
    activate(b, land, { more: picks(b, "Forest", "Plains") });
    expect(there(b, "Forest", "Plains")).toEqual(["Forest", "Forest"]);
    expect(onBoard(b, "Forest")!.tapped).toBe(true);
  });
  it("Krosan Verge: a Forest card and a Plains card, one of each", () => {
    for (const [cards, got] of [
      [["Forest", "Forest", "Plains"], ["Forest", "Plains"]],
      [["Forest", "Forest"], ["Forest"]],
      [["Savannah", "Forest", "Forest"], ["Forest", "Savannah"]],
      [["Savannah", "Savannah"], ["Savannah", "Savannah"]],
    ] as const) {
      const b = mainPhase();
      const verge = b.play("Krosan Verge");
      library(b, cards);
      activate(b, verge);
      expect(there(b, "Forest", "Plains", "Savannah")).toEqual(got);
    }
  });
  it("Protean Hulk: total mana value 6 or less", () => {
    const b = mainPhase();
    const hulk = b.play("Protean Hulk");
    library(b, ["Craw Wurm", "Grizzly Bears", "Hill Giant", "Shock", "Llanowar Elves"]);
    setAgent(b.game, 0, picks(b, "Hill Giant", "Grizzly Bears", "Craw Wurm", "Llanowar Elves"));
    dies(b, hulk);
    expect(there(b, "Craw Wurm", "Grizzly Bears", "Hill Giant", "Llanowar Elves")).toEqual(["Grizzly Bears", "Hill Giant"]);
  });
  it("Shared Summons: two creature cards with different names", () => {
    const b = mainPhase();
    library(b, ["Grizzly Bears", "Grizzly Bears", "Hill Giant"]);
    cast(b, "Shared Summons");
    expect(hand(b)).toEqual(["Grizzly Bears", "Hill Giant"]);
  });
  it("Circuitous Route: basic land cards and/or Gate cards", () => {
    const b = mainPhase();
    library(b, ["Azorius Guildgate", "Savannah", "Azorius Guildgate"]);
    cast(b, "Circuitous Route");
    expect(there(b, "Azorius Guildgate", "Savannah")).toEqual(["Azorius Guildgate", "Azorius Guildgate"]);
  });
});

describe("where they go", () => {
  it("Final Parting: one into hand, the other into the graveyard, and one shuffle", () => {
    const b = mainPhase();
    library(b, ["Shock", "Forest", "Craw Wurm"]);
    const shuffles = counting(b, EventKind.SHUFFLED);
    cast(b, "Final Parting", { more: picks(b, "Craw Wurm", "Shock") });
    expect(hand(b)).toEqual(["Craw Wurm"]);
    expect(graveyard(b)).toEqual(["Final Parting", "Shock"]);
    expect(shuffles()).toBe(1);
  });
  it("Bribery: their creature, under your control", () => {
    const b = mainPhase();
    library(b, ["Forest", "Craw Wurm"], 1);
    cast(b, "Bribery", { targets: [[playerTarget(1)]] });
    const wurm = onBoard(b, "Craw Wurm")!;
    expect([wurm.controller, wurm.owner]).toEqual([0, 1]);
  });
  it("Traverse the Outlands: from the library straight onto the battlefield", () => {
    const b = mainPhase();
    b.play("Grizzly Bears");
    library(b, ["Forest", "Plains", "Forest"]);
    const moves: unknown[] = [];
    b.game.observer = (_g, e) => void (e.fromZone === Zone.LIBRARY && e.toZone != null && moves.push(e.toZone));
    cast(b, "Traverse the Outlands");
    expect(there(b, "Forest", "Plains").length).toBe(2);
    expect(moves).toEqual([Zone.BATTLEFIELD, Zone.BATTLEFIELD]);
  });
  it("Gamble: the card is in hand before the discard", () => {
    const b = mainPhase();
    library(b, ["Shock", "Forest"]);
    cast(b, "Gamble", { more: picks(b, "Shock") });
    expect(graveyard(b)).toEqual(["Gamble", "Shock"]);
  });
});

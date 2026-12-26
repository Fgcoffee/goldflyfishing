// "Repeat this process" (CR 608.2c), on real cards.
import { describe, expect, it } from "vitest";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import "../../src/rules/match";
import { EventKind } from "../../src/kernel/events";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, cast, enter, fire, life, mainPhase, names, onBoard } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./repeat_process_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

/** These cards on top of a library, the first of them topmost. */
function onTop(b: RealBoard, cards: string[], pid = 0): void {
  for (const name of cards.slice().reverse()) moveObject(b.game, b.hand(name, pid), Zone.LIBRARY, { toTop: true });
}

describe("repeat this process", () => {
  it("Torment of Hailfire: X times over, each opponent choosing each time", () => {
    const b = mainPhase(3);
    b.play("Sol Ring", 1);
    setAgent(b.game, 1, { choosePay: () => true });
    setAgent(b.game, 2, { choosePay: () => false });
    cast(b, "Torment of Hailfire", { x: 3 });
    expect(onBoard(b, "Sol Ring")).toBeUndefined(); // once, and then nothing left to give up
    expect(life(b)).toEqual([40, 34, 31]);
  });

  it("Ad Nauseam: until you stop", () => {
    const b = mainPhase(2);
    onTop(b, ["Grizzly Bears", "Sol Ring", "Mountain", "Sol Ring"]);
    let asked = 0;
    cast(b, "Ad Nauseam", { more: { chooseOptional: () => (asked += 1) < 3 } });
    expect(names(b, player(b.game, 0).hand)).toEqual(["Grizzly Bears", "Mountain", "Sol Ring"]);
    expect(life(b)[0]).toBe(37); // 2 + 1 + 0
  });

  it("Cultivator Colossus: a card for every land put down, while there are lands", () => {
    const b = mainPhase(2);
    onTop(b, ["Mountain", "Grizzly Bears", "Sol Ring"]);
    b.hand("Mountain");
    b.play("Mountain"); // or it dies as a 0/0
    enter(b, "Cultivator Colossus");
    // The Mountain in hand, then the one drawn; the Bears drawn next aren't a land.
    expect(names(b, b.game.battlefield).filter((n) => n === "Mountain").length).toBe(3);
    expect(names(b, player(b.game, 0).hand)).toEqual(["Grizzly Bears"]);
  });

  it("Claim Jumper: once more if an opponent is still ahead, and only once", () => {
    for (const [theirs, plains] of [[1, 1], [2, 2], [5, 2]] as const) {
      const b = mainPhase(2);
      for (let i = 0; i < theirs; i += 1) b.play("Mountain", 1);
      onTop(b, ["Plains", "Plains", "Plains"]);
      enter(b, "Claim Jumper");
      expect(names(b, b.game.battlefield).filter((n) => n === "Plains").length).toBe(plains);
    }
  });

  it("Another Round: X more times, the creatures new each time", () => {
    const b = mainPhase(2);
    b.play("Grizzly Bears");
    let entered = 0;
    b.game.observer = (g, e) => {
      if (e.kind === EventKind.ENTERS_BATTLEFIELD) entered += 1;
    };
    cast(b, "Another Round", { x: 2 });
    expect(entered).toBe(3);
    expect(names(b, b.game.battlefield)).toEqual(["Grizzly Bears"]);
  });

  it("Primal Surge: until a card that isn't a permanent", () => {
    const b = mainPhase(2);
    onTop(b, ["Mountain", "Grizzly Bears", "Lightning Bolt", "Sol Ring"]);
    cast(b, "Primal Surge");
    expect(names(b, b.game.battlefield)).toEqual(["Grizzly Bears", "Mountain"]);
    expect(names(b, b.game.exile)).toEqual(["Lightning Bolt"]);
  });

  it("Zimone and Dina: twice with eight lands, once with seven", () => {
    for (const lands of [6, 8]) {
      const b = mainPhase(2);
      const them = b.play("Zimone and Dina");
      for (let i = 0; i < lands; i += 1) b.play("Mountain");
      b.play("Grizzly Bears");
      activate(b, them);
      // Each time: a card drawn (a Mountain), and a land put onto the battlefield.
      expect(b.game.players[0]!.library.length).toBe(lands === 8 ? 3 : 4);
    }
  });

  it("Countryside Crusher: lands go to the graveyard until another card shows", () => {
    const b = mainPhase(2);
    const crusher = b.play("Countryside Crusher");
    onTop(b, ["Mountain", "Mountain", "Sol Ring"]);
    fire(b, EventKind.UPKEEP, { player: 0 });
    expect(names(b, player(b.game, 0).graveyard)).toEqual(["Mountain", "Mountain"]);
    expect(names(b, player(b.game, 0).library)[0]).toBe("Mountain");
    expect(crusher.counters.get("+1/+1") ?? 0).toBe(2);
  });

  it("Sin, Spira's Punishment: again for a land, and stops at anything else", () => {
    const b = mainPhase(2);
    b.graveyard("Mountain");
    b.graveyard("Mountain");
    enter(b, "Sin, Spira's Punishment");
    // Both lands exiled, a tapped copy of each; then nothing is left to exile.
    expect(names(b, b.game.exile).filter((n) => n === "Mountain").length).toBe(2);
    expect(player(b.game, 0).graveyard.length).toBe(0);
    const copies = b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => b.chars(o).name.startsWith("Mountain"));
    expect(copies.length).toBe(2);
    expect(copies.every((o) => o.tapped)).toBe(true);
  });
});

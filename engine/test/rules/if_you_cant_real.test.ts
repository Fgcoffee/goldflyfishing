/**
 * "Sacrifice a creature. If you can't, ..." (CR 609.3): as much of the
 * instruction as can be done is, and what follows "if you can't" only then.
 */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import { Zone } from "../../src/kernel/enums";
import { moveObject } from "../../src/rules/zones";
import { enter, fire, life, mainPhase, onBoard } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./if_you_cant_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const upkeep = (b: RealBoard, who = 0): void => fire(b, EventKind.UPKEEP, { player: who });
const bury = (b: RealBoard, name: string): void => void moveObject(b.game, b.hand(name, 0), Zone.GRAVEYARD);

describe("if you can't", () => {
  it("keeps Eldrazi Monument while there's a creature to sacrifice", () => {
    const b = mainPhase(2);
    b.play("Eldrazi Monument", 0);
    b.play("Grizzly Bears", 0);
    upkeep(b);
    expect([onBoard(b, "Grizzly Bears"), onBoard(b, "Eldrazi Monument") !== undefined]).toEqual([undefined, true]);
    upkeep(b);
    expect(onBoard(b, "Eldrazi Monument")).toBeUndefined();
  });

  it("sacrifices another artifact to Rust Elemental, or costs 4 life", () => {
    const b = mainPhase(2);
    const rust = b.play("Rust Elemental", 0);
    b.play("Sol Ring", 0);
    upkeep(b);
    expect([life(b)[0], rust.tapped, onBoard(b, "Sol Ring")]).toEqual([40, false, undefined]);
    upkeep(b);
    expect([life(b)[0], rust.tapped, b.game.battlefield.includes(rust.id)]).toEqual([36, true, true]);
  });

  it("asks it of the enchanted player", () => {
    const b = mainPhase(2);
    const curse = b.play("Cruel Reality", 0);
    curse.attachedPlayer = 1;
    b.play("Hill Giant", 0);
    b.play("Grizzly Bears", 1);
    upkeep(b, 1);
    expect([life(b), onBoard(b, "Grizzly Bears")]).toEqual([[40, 40], undefined]);
    upkeep(b, 1);
    expect([life(b), onBoard(b, "Hill Giant") !== undefined]).toEqual([[40, 35], true]);
  });

  it("pays Greenbelt Rampager's energy, or takes it back and gives one", () => {
    const b = mainPhase(2);
    enter(b, "Greenbelt Rampager");
    expect([onBoard(b, "Greenbelt Rampager"), player(b.game, 0).energy]).toEqual([undefined, 1]);
    player(b.game, 0).energy = 2;
    enter(b, "Greenbelt Rampager");
    expect([onBoard(b, "Greenbelt Rampager") !== undefined, player(b.game, 0).energy]).toEqual([true, 0]);
  });

  it("exiles the one card there is when Egon wants two, and then Egon goes", () => {
    const b = mainPhase(2);
    b.play("Egon, God of Death // Throne of Death", 0);
    bury(b, "Mountain");
    upkeep(b);
    const p = player(b.game, 0);
    expect(onBoard(b, "Egon, God of Death")).toBeUndefined();
    expect([p.graveyard.length, p.hand.length]).toEqual([1, 1]); // Egon itself; the card drawn
  });

  it("makes a Treasure only when no land was milled", () => {
    const b = mainPhase(2); // Mountains in the library
    enter(b, "Patient Naturalist");
    expect([player(b.game, 0).hand.length, onBoard(b, "Treasure Token")]).toEqual([1, undefined]);
    for (let i = 0; i < 3; i += 1) moveObject(b.game, b.hand("Sol Ring", 0), Zone.LIBRARY);
    for (const id of player(b.game, 0).library.slice(0, 2)) moveObject(b.game, b.game.objects.get(id)!, Zone.EXILE);
    enter(b, "Patient Naturalist");
    expect([player(b.game, 0).hand.length, onBoard(b, "Treasure Token") !== undefined]).toEqual([1, true]);
  });
});

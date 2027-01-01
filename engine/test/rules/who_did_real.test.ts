/**
 * "For each opponent who does", "each player who can't", "each player who
 * controls a creature with power 4 or greater" (CR 608.2c): which players an
 * instruction is for, by what they just did or by what they have.
 */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, cast, enter, fire, life, mainPhase, mana, names } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./who_did_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const hands = (b: RealBoard): number[] => b.game.players.map((p) => p.hand.length);
/** These players take every offer, and the others none. */
function willing(b: RealBoard, who: readonly number[]): void {
  for (const p of b.game.players.keys()) setAgent(b.game, p, { chooseOptional: () => who.includes(p) } as never);
}

describe("who did it, and who couldn't", () => {
  it("has the players who had nothing to sacrifice discard, and not the one who had", () => {
    const b = mainPhase(3);
    b.play("Hill Giant", 0);
    b.play("Grizzly Bears", 1);
    for (const p of [0, 1, 2]) for (let i = 0; i < 2; i += 1) b.hand("Mountain", p);
    enter(b, "Plaguecrafter");
    expect(hands(b)).toEqual([2, 2, 1]);
  });

  it("draws for each opponent who drew", () => {
    const b = mainPhase(3);
    cast(b, "Cut a Deal");
    expect(hands(b)).toEqual([2, 1, 1]);
  });

  it.each([
    [[0], [40, 38, 38], 2],
    [[0, 1], [40, 40, 38], 1],
  ])("has Braids ask each opponent for one that shares a type with what you sacrificed (%s)", (who, lives, drawn) => {
    const b = mainPhase(3);
    b.play("Braids, Arisen Nightmare", 0);
    b.play("Sol Ring", 1);
    b.play("Grizzly Bears", 1);
    b.play("Grizzly Bears", 2);
    willing(b, who);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(life(b)).toEqual(lives);
    expect(hands(b)[0]).toBe(drawn);
    expect(names(b, b.game.battlefield).filter((n) => n === "Grizzly Bears")).toHaveLength(who.length === 1 ? 2 : 1);
  });

  it("searches again for each opponent who searched", () => {
    const b = mainPhase(3);
    willing(b, [1]);
    cast(b, "Tempt with Discovery");
    expect(b.game.battlefield.map((id) => b.game.objects.get(id)!.controller)).toEqual([0, 1, 0]);
  });

  it("gains the life after the offer, for those who took it", () => {
    const b = mainPhase(3);
    const kwain = b.play("Kwain, Itinerant Meddler", 0);
    kwain.summoningSick = false;
    willing(b, [1]);
    activate(b, kwain, { more: { chooseOptional: () => false } });
    expect([life(b), hands(b)]).toEqual([[40, 41, 40], [0, 1, 0]]);
  });

  it("damages the opponents who discarded their hand", () => {
    const b = mainPhase(3);
    b.hand("Mountain", 1);
    willing(b, [1]);
    cast(b, "Snort", { more: { chooseOptional: () => false } });
    expect([life(b), hands(b)]).toEqual([[40, 35, 40], [0, 5, 0]]);
  });

  it("asks Mog's two questions of every card discarded, whoever it was", () => {
    const b = mainPhase(3);
    b.hand("Hill Giant", 1);
    b.hand("Mountain", 2);
    const mog = b.play("Mog, Moogle Warrior", 0);
    willing(b, [1, 2]);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(names(b, b.game.battlefield)).toEqual(["Mog, Moogle Warrior", "Moogle Token"]);
    expect(b.chars(mog).power).toBe(2);
  });

  it("has Kroxa spare the opponent who discarded a nonland card", () => {
    const b = mainPhase(3);
    b.hand("Mountain", 1);
    b.hand("Hill Giant", 2);
    enter(b, "Kroxa, Titan of Death's Hunger");
    expect([life(b), hands(b)]).toEqual([[40, 37, 40], [0, 0, 0]]);
  });
});

describe("if you did it this way", () => {
  it.each([true, false])("returns a card only if you sacrificed one yourself (%s)", (mine) => {
    const b = mainPhase(3);
    if (mine) b.play("Hill Giant", 0);
    b.play("Grizzly Bears", 1);
    moveObject(b.game, b.hand("Sol Ring", 0), Zone.GRAVEYARD);
    cast(b, "Rise of the Witch-king");
    expect(names(b, b.game.battlefield)).toEqual(mine ? ["Sol Ring"] : []);
  });

  it("doesn't return the creature sacrificed", () => {
    const b = mainPhase(3);
    b.play("Hill Giant", 0);
    cast(b, "Rise of the Witch-king");
    expect(b.game.battlefield).toEqual([]);
  });

  it.each([true, false])("draws only if you discarded (%s)", (mine) => {
    const b = mainPhase(3);
    if (mine) b.hand("Hill Giant", 0);
    b.hand("Grizzly Bears", 1);
    enter(b, "Fanatic of the Harrowing");
    expect(hands(b)).toEqual([mine ? 1 : 0, 0, 0]);
  });
});

describe("players described by what they have", () => {
  it("draws for each player with a big creature, before all of them are destroyed", () => {
    const b = mainPhase(3);
    b.play("Grizzly Bears", 0);
    b.play("Serra Angel", 1);
    cast(b, "Shatter the Sky");
    expect([hands(b), b.game.battlefield]).toEqual([[0, 1, 0], []]);
  });

  it("drains each opponent without an Elf", () => {
    const b = mainPhase(3);
    const archer = b.play("Thornbow Archer", 0);
    b.play("Llanowar Elves", 2);
    fire(b, EventKind.ATTACKS, { objectId: archer.id, player: 0, data: { defender: 1 } });
    expect(life(b)).toEqual([40, 39, 40]);
  });

  it("investigates once for each opponent with more cards in hand", () => {
    const b = mainPhase(3);
    b.play("Wojek Investigator", 0);
    b.hand("Hill Giant", 2);
    fire(b, EventKind.UPKEEP, { player: 0 });
    expect(names(b, b.game.battlefield)).toEqual(["Clue Token", "Wojek Investigator"]);
  });

  it("draws for each player with a Bonder's Ornament", () => {
    const b = mainPhase(3);
    const mine = b.play("Bonder's Ornament", 0);
    b.play("Bonder's Ornament", 2);
    mana(b);
    activate(b, mine);
    expect(hands(b)).toEqual([1, 0, 1]);
  });

  it("makes a Demon for each opponent with less life, after they lost 2", () => {
    const b = mainPhase(3);
    b.play("Great Unclean One", 0);
    b.game.players[1]!.life = 60;
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(life(b)).toEqual([40, 58, 38]);
    expect(b.game.battlefield).toHaveLength(2);
  });
});

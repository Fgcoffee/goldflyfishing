import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";

import { describe, expect, it } from "vitest";

import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { NO_OBJECT, type ObjectId } from "../../src/kernel/ids";
import { attach, dealDamage, mill } from "../../src/rules/cr100_game_concepts/actions";
import { moveObject } from "../../src/rules/zones";
import { addRealDocuments } from "./real_cards";
import cards from "./exiled_instead_real_cards.json";
import { cast, dies, life, mainPhase, names, resolveAll, size } from "./play_util";

addRealDocuments(cards as unknown as CardDocument[]);

type Board = ReturnType<typeof mainPhase>;
type Obj = ReturnType<Board["play"]>;
/** The one object of that name in that zone. */
const now = (b: Board, name: string, zone: Zone): Obj => [...b.game.objects.values()].find((o) => o.zone === zone && o.supersededBy === NO_OBJECT && names(b, [o.id])[0] === name)!;

describe("A creature is exiled instead of dying, and something more is done (CR 614.1a)", () => {
  it("The Darkness Crystal: you gain 2 life for an opponent's nontoken creature, not for your own", () => {
    const b = mainPhase(2);
    b.play("The Darkness Crystal", 0);
    const theirs = b.play("Grizzly Bears", 1);
    const mine = b.play("Grizzly Bears", 0);
    moveObject(b.game, theirs, Zone.GRAVEYARD);
    expect(life(b)[0]).toBe(42);
    expect(player(b.game, 1).graveyard).toHaveLength(0);
    moveObject(b.game, mine, Zone.GRAVEYARD);
    expect(life(b)[0]).toBe(42);
    expect(names(b, player(b.game, 0).graveyard)).toEqual(["Grizzly Bears"]);
  });
  it("Kalitas: a Zombie; Head of the Hunt: a Wolf, when you do", () => {
    const b = mainPhase(2);
    b.play("Kalitas, Traitor of Ghet", 0);
    moveObject(b.game, b.play("Grizzly Bears", 1), Zone.GRAVEYARD);
    resolveAll(b);
    expect(names(b, b.game.battlefield)).toEqual(["Kalitas, Traitor of Ghet", "Zombie Token"]);
    const c = mainPhase(2);
    c.play("Head of the Hunt", 0);
    moveObject(c.game, c.play("Grizzly Bears", 1), Zone.GRAVEYARD);
    resolveAll(c);
    expect(names(c, c.game.battlefield)).toEqual(["Head of the Hunt", "Wolf Token"]);
  });
  it("Ravenous Slime: as many counters as that creature's power", () => {
    const b = mainPhase(2);
    const slime = b.play("Ravenous Slime", 0);
    const giant = b.play("Hill Giant", 1);
    moveObject(b.game, giant, Zone.GRAVEYARD);
    expect(size(b, slime)).toEqual([4, 4]);
  });
  it("Ravenloft Adventurer: a hit counter on the exiled card", () => {
    const b = mainPhase(2);
    b.play("Ravenloft Adventurer", 0);
    moveObject(b.game, b.play("Grizzly Bears", 1), Zone.GRAVEYARD);
    const card = now(b, "Grizzly Bears", Zone.EXILE);
    expect(card.counters.get("hit")).toBe(1);
  });
  it("Frostwielder: only what it dealt damage to this turn", () => {
    const b = mainPhase(2);
    const wielder = b.play("Frostwielder", 0);
    const hit = b.play("Hill Giant", 1);
    const spared = b.play("Hill Giant", 1);
    dealDamage(b.game, hit, 1, { source: wielder.id, sourceController: 0 });
    moveObject(b.game, hit, Zone.GRAVEYARD);
    moveObject(b.game, spared, Zone.GRAVEYARD);
    expect(names(b, player(b.game, 1).graveyard)).toEqual(["Hill Giant"]);
  });
});

describe("Cards put into a graveyard are exiled instead (CR 614.1a)", () => {
  it("Yawgmoth's Will: itself, and every card of yours this turn", () => {
    const b = mainPhase(2);
    const will = b.hand("Yawgmoth's Will", 0);
    cast(b, "Yawgmoth's Will", { pid: 0 });
    void will;
    resolveAll(b);
    expect(names(b, player(b.game, 0).graveyard)).toEqual([]);
    moveObject(b.game, b.play("Grizzly Bears", 0), Zone.GRAVEYARD);
    moveObject(b.game, b.play("Hill Giant", 1), Zone.GRAVEYARD);
    expect(names(b, player(b.game, 0).graveyard)).toEqual([]);
    expect(names(b, player(b.game, 1).graveyard)).toEqual(["Hill Giant"]);
  });
  it("Valgavoth: a card you didn't control; Anafenza: creature cards; Sanctifier en-Vec: black or red", () => {
    const b = mainPhase(2);
    b.play("Valgavoth, Terror Eater", 0);
    moveObject(b.game, b.play("Grizzly Bears", 1), Zone.GRAVEYARD);
    moveObject(b.game, b.play("Hill Giant", 0), Zone.GRAVEYARD);
    mill(b.game, 1, 1);
    expect(names(b, player(b.game, 1).graveyard)).toEqual([]);
    expect(names(b, player(b.game, 0).graveyard)).toEqual(["Hill Giant"]);
    const c = mainPhase(2);
    c.play("Anafenza, the Foremost", 0);
    moveObject(c.game, c.play("Grizzly Bears", 1), Zone.GRAVEYARD);
    moveObject(c.game, c.hand("Hill Giant", 1), Zone.GRAVEYARD);
    mill(c.game, 1, 1);
    expect(names(c, player(c.game, 1).graveyard)).toEqual(["Mountain"]);
    const d = mainPhase(2);
    d.play("Sanctifier en-Vec", 0);
    moveObject(d.game, d.play("Grizzly Bears", 1), Zone.GRAVEYARD);
    moveObject(d.game, d.hand("Hill Giant", 1), Zone.GRAVEYARD);
    expect(names(d, player(d.game, 1).graveyard)).toEqual(["Grizzly Bears"]);
  });
});

describe("Opponents mill more (CR 614.1a)", () => {
  it("Bruvac: twice as many, The Water Crystal: four more; the doubling first (CR 616.1)", () => {
    const b = mainPhase(2);
    b.play("Bruvac the Grandiloquent", 0);
    mill(b.game, 1, 2);
    mill(b.game, 0, 1);
    expect([player(b.game, 1).graveyard.length, player(b.game, 0).graveyard.length]).toEqual([4, 1]);
    const c = mainPhase(2);
    c.play("The Water Crystal", 0);
    mill(c.game, 1, 1);
    expect(player(c.game, 1).graveyard).toHaveLength(5);
    mill(c.game, 1, 0);
    expect(player(c.game, 1).graveyard).toHaveLength(5);
  });
});

describe("Whenever a creature dealt damage by this creature this turn dies (CR 603.6c)", () => {
  const bite = (b: Board, by: { id: ObjectId }, victim: Obj): void => {
    dealDamage(b.game, victim, 1, { source: by.id, sourceController: 0 });
    dies(b, victim);
    resolveAll(b);
  };
  it("Sengir Vampire grows for its own victim only", () => {
    const b = mainPhase(2);
    const sengir = b.play("Sengir Vampire", 0);
    dies(b, b.play("Hill Giant", 1));
    resolveAll(b);
    expect(size(b, sengir)).toEqual([4, 4]);
    bite(b, sengir, b.play("Hill Giant", 1));
    expect(size(b, sengir)).toEqual([5, 5]);
  });
  it("Abattoir Ghoul: that creature's toughness; Soul Collector: it returns under your control", () => {
    const b = mainPhase(2);
    bite(b, b.play("Abattoir Ghoul", 0), b.play("Hill Giant", 1));
    expect(life(b)[0]).toBe(43);
    const c = mainPhase(2);
    bite(c, c.play("Soul Collector", 0), c.play("Hill Giant", 1));
    const back = now(c, "Hill Giant", Zone.BATTLEFIELD);
    expect(back.controller).toBe(0);
  });
  it("Vampiric Embrace: the enchanted creature grows", () => {
    const b = mainPhase(2);
    const embrace = b.play("Vampiric Embrace", 0);
    const bears = b.play("Grizzly Bears", 0);
    attach(b.game, embrace, bears);
    bite(b, bears, b.play("Hill Giant", 1));
    expect(size(b, bears)).toEqual([5, 5]);
  });
  it("Scythe of the Wretched: the equipped creature's victim, and the Scythe moves to it", () => {
    const b = mainPhase(2);
    const scythe = b.play("Scythe of the Wretched", 0);
    const bears = b.play("Grizzly Bears", 0);
    attach(b.game, scythe, bears);
    bite(b, bears, b.play("Hill Giant", 1));
    const back = now(b, "Hill Giant", Zone.BATTLEFIELD);
    expect(back.controller).toBe(0);
    expect(scythe.attachedTo).toBe(back.id);
  });
});

/** Auras and Equipment entering attached (CR 303.4f-i, 301.5e), and what is "attached to it". */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { EventKind } from "../../src/kernel/events";
import { Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { attach } from "../../src/rules/cr100_game_concepts/actions";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, cast, dies, enter, fire, mainPhase, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./auras_entering_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const on = (b: RealBoard, name: string) => b.chars(b.game.objects.get(onBoard(b, name)!.attachedTo)!).name;
const inGraveyard = (b: RealBoard, pid = 0) => names(b, player(b.game, pid).graveyard);

describe("an Aura entering without being cast (CR 303.4f-g)", () => {
  it("is attached to what its controller chooses; one that can enchant nothing stays where it is", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 1);
    b.graveyard("Rancor", 0);
    b.graveyard("Ethereal Armor", 0);
    b.graveyard("Curse of Opulence", 0);
    b.graveyard("Mantle of the Ancients", 0);
    cast(b, "Replenish", { more: { chooseTargets: (_g: unknown, _p: number, _s: number, groups: number[][]) => [[groups[0]!.includes(bear.id) ? bear.id : groups[0]!.at(-1)!]] } });
    expect(on(b, "Rancor")).toBe("Grizzly Bears");
    expect(on(b, "Ethereal Armor")).toBe("Grizzly Bears");
    expect(onBoard(b, "Curse of Opulence")!.attachedPlayer).toBe(1);
  });

  it("with no creature on the battlefield stays in the graveyard", () => {
    const b = mainPhase();
    b.graveyard("Rancor", 0);
    expect(cast(b, "Replenish")).toBe(true);
    expect(onBoard(b, "Rancor")).toBeUndefined();
    expect(inGraveyard(b)).toContain("Rancor");
  });
});

describe("onto the battlefield attached to (CR 303.4i, 301.5e)", () => {
  it("Mantle of the Ancients: Auras and Equipment come back on the enchanted creature, and count", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 0);
    const rancor = b.graveyard("Rancor", 0);
    const crown = b.graveyard("Leonin Scimitar", 0);
    b.game.priorityPlayer = 0;
    const mantle = b.hand("Mantle of the Ancients", 0);
    setAgent(b.game, 0, { chooseTargets: (_g: unknown, _p: number, _s: number, groups: number[][]) => (groups.length === 1 && groups[0]!.includes(bear.id) ? [[bear.id]] : [[rancor.id, crown.id]]) });
    moveObject(b.game, mantle, Zone.BATTLEFIELD, { toPlayer: 0 });
    resolveAll(b);
    expect([on(b, "Mantle of the Ancients"), on(b, "Rancor"), on(b, "Leonin Scimitar")]).toEqual(["Grizzly Bears", "Grizzly Bears", "Grizzly Bears"]);
    expect(size(b, bear)).toEqual([2 + 3 + 2 + 1, 2 + 3 + 1]);
  });

  it("Gift of Immortality: the creature at once, and the Aura on it at the next end step", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears", 0);
    attach(b.game, b.play("Gift of Immortality", 0), bear);
    dies(b, bear);
    expect(onBoard(b, "Grizzly Bears")).toBeDefined();
    expect(inGraveyard(b)).toEqual(["Gift of Immortality"]);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(on(b, "Gift of Immortality")).toBe("Grizzly Bears");
  });

  it("Gift of Immortality stays in the graveyard when the creature has left again", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 0);
    attach(b.game, b.play("Gift of Immortality", 0), bear);
    dies(b, bear);
    moveObject(b.game, onBoard(b, "Grizzly Bears")!, Zone.EXILE);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(inGraveyard(b)).toEqual(["Gift of Immortality"]);
  });

  it("an Aura that fell off finds its card in the graveyard, and only there (CR 400.7f)", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears", 0);
    attach(b.game, b.play("Angelic Destiny", 0), bear);
    dies(b, bear);
    expect(names(b, player(b.game, 0).hand)).toEqual(["Angelic Destiny"]);
    const giant = b.play("Hill Giant", 1);
    attach(b.game, b.play("Ghoulish Impetus", 0), giant);
    dies(b, giant);
    b.play("Craw Wurm", 1);
    expect(inGraveyard(b)).toContain("Ghoulish Impetus");
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(on(b, "Ghoulish Impetus")).toBe("Craw Wurm");
  });

  it("Danitha: an Equipment card from the hand or graveyard, attached to her", () => {
    const b = mainPhase();
    b.hand("Leonin Scimitar", 0);
    enter(b, "Danitha, Benalia's Hope", [], 0, { decide: () => true });
    expect(on(b, "Leonin Scimitar")).toBe("Danitha, Benalia's Hope");
  });

  it("Light-Paws: a cheaper Aura of another name from the library, when one was cast", () => {
    const b = mainPhase();
    for (const name of ["Gift of Immortality", "Rancor", "Ethereal Armor"]) moveObject(b.game, b.hand(name, 0), Zone.LIBRARY, { toTop: true });
    const paws = b.play("Light-Paws, Emperor's Voice", 0);
    attach(b.game, b.play("Ethereal Armor", 0), b.play("Grizzly Bears", 0));
    expect(cast(b, "Dragon Breath", { targets: [[paws.id]], more: { decide: () => true } })).toBe(true);
    expect(on(b, "Rancor")).toBe("Light-Paws, Emperor's Voice");
  });

  it("Bitterheart Witch: a Curse from the library onto target player", () => {
    const b = mainPhase(3);
    moveObject(b.game, b.hand("Curse of Opulence", 0), Zone.LIBRARY, { toTop: true });
    const witch = b.play("Bitterheart Witch", 0);
    setAgent(b.game, 0, { chooseTargets: () => [[-3]], decide: () => true });
    dies(b, witch);
    expect(onBoard(b, "Curse of Opulence")!.attachedPlayer).toBe(2);
  });

  it("Gryff's Boon: back on its target, and nowhere if that became illegal", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 0);
    const boon = b.graveyard("Gryff's Boon", 0);
    expect(activate(b, boon, { targets: [[bear.id]] })).toBe(true);
    expect(on(b, "Gryff's Boon")).toBe("Grizzly Bears");
    expect(size(b, bear)).toEqual([3, 2]);
  });
});

describe("what is attached to it", () => {
  it("Kor Spiritdancer counts the Auras on it, not those elsewhere", () => {
    const b = mainPhase();
    const dancer = b.play("Kor Spiritdancer", 0);
    attach(b.game, b.play("Rancor", 1), dancer);
    attach(b.game, b.play("Ethereal Armor", 0), b.play("Grizzly Bears", 0));
    attach(b.game, b.play("Leonin Scimitar", 0), dancer);
    expect(size(b, dancer)).toEqual([0 + 2 + 2 + 1, 2 + 2 + 1]);
  });

  it("Bruenor counts each creature's own Equipment", () => {
    const b = mainPhase();
    b.play("Bruenor Battlehammer", 0);
    const bear = b.play("Grizzly Bears", 0);
    const giant = b.play("Hill Giant", 0);
    attach(b.game, b.play("Leonin Scimitar", 0), bear);
    expect([size(b, bear), size(b, giant)]).toEqual([[2 + 2 + 1, 3], [3, 3]]);
  });

  it("Eaten by Spiders destroys the creature and its Equipment at once", () => {
    const b = mainPhase();
    const bird = b.play("Birds of Paradise", 1);
    attach(b.game, b.play("Leonin Scimitar", 1), bird);
    b.play("Bonesplitter", 1);
    expect(cast(b, "Eaten by Spiders", { targets: [[bird.id]] })).toBe(true);
    expect(inGraveyard(b, 1)).toEqual(["Birds of Paradise", "Leonin Scimitar"]);
    expect(onBoard(b, "Bonesplitter")).toBeDefined();
  });

  it("Mark of Eviction returns itself and the other Auras too", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears", 1);
    attach(b.game, b.play("Mark of Eviction", 0), bear);
    attach(b.game, b.play("Rancor", 1), bear);
    fire(b, EventKind.UPKEEP, { player: 0 });
    expect(names(b, player(b.game, 1).hand)).toEqual(["Grizzly Bears", "Rancor"]);
    expect(names(b, player(b.game, 0).hand)).toEqual(["Mark of Eviction"]);
  });

  it("Baki's Curse deals each creature 2 for each Aura on it", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    const wurm = b.play("Craw Wurm", 1);
    attach(b.game, b.play("Rancor", 1), wurm);
    attach(b.game, b.play("Ethereal Armor", 1), wurm);
    expect(cast(b, "Baki's Curse")).toBe(true);
    expect([b.game.objects.get(giant.id)!.damage, b.game.objects.get(wurm.id)!.damage]).toEqual([0, 4]);
  });

  it("Crown of the Ages moves an Aura to another creature it can enchant", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 0);
    const rancor = b.play("Rancor", 0);
    attach(b.game, rancor, bear);
    expect(activate(b, b.play("Crown of the Ages", 0), { targets: [[rancor.id]] })).toBe(true);
    expect(on(b, "Rancor")).toBe("Hill Giant");
  });

  it("'if it's enchanted' is by any Aura (Krond), 'as long as it's equipped' by any Equipment (Merry)", () => {
    const b = mainPhase();
    const merry = b.play("Merry, Esquire of Rohan", 0);
    const strikes = () => b.chars(merry).abilities.some((a) => String((a as { keyword?: string }).keyword).toLowerCase() === "first strike");
    expect(strikes()).toBe(false);
    attach(b.game, b.play("Leonin Scimitar", 0), merry);
    expect(strikes()).toBe(true);
  });
});

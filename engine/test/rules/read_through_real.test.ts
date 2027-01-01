/** Cards whose sentences were first read wrongly and put right on a read-through: what each does when played. */
import { afterEach, describe, expect, it, vi } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import type { GameObject } from "../../src/kernel/gameobject";
import { player } from "../../src/kernel/game";
import * as random from "../../src/kernel/random";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { abilityKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { legalActions } from "../../src/rules/legality";
import { EventKind } from "../../src/kernel/events";
import { moveObject } from "../../src/rules/zones";
import { activate, cast, dies, enter, fire, life, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { setAgent } from "./agent_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./read_through_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);
afterEach(() => vi.restoreAllMocks());

const yes = { chooseOptional: () => true };
const no = { chooseOptional: () => false };
const graveyard = (b: RealBoard, name: string, pid = 0): GameObject => moveObject(b.game, b.hand(name, pid), Zone.GRAVEYARD);
const milled = (b: RealBoard, name: string): GameObject => moveObject(b.game, moveObject(b.game, b.hand(name, 0), Zone.LIBRARY), Zone.GRAVEYARD);
const onTop = (b: RealBoard, name: string): void => {
  const card = moveObject(b.game, b.hand(name, 0), Zone.LIBRARY);
  const { library } = player(b.game, 0);
  library.splice(library.indexOf(card.id), 1);
  library.unshift(card.id);
};
const field = (b: RealBoard): string[] => names(b, b.game.battlefield);
const hand = (b: RealBoard, pid = 0): string[] => names(b, player(b.game, pid).hand);

describe("a quality only creatures have asks nothing of the other types listed", () => {
  it("Carnivorous Canopy: an artifact without flying, but no creature without it", () => {
    const b = mainPhase();
    const ring = b.play("Sol Ring", 1);
    const giant = b.play("Hill Giant", 1);
    expect(cast(b, "Carnivorous Canopy", { targets: [[giant.id]] })).toBe(false);
    expect(cast(b, "Carnivorous Canopy", { targets: [[ring.id]] })).toBe(true);
    expect(field(b)).toEqual(["Hill Giant"]);
  });
  it("Exorcise: a creature with power 4 or greater, or any enchantment", () => {
    const b = mainPhase();
    const [small, big, aura] = [b.play("Grizzly Bears", 1), b.play("Craw Wurm", 1), b.play("Glorious Anthem", 1)];
    expect(cast(b, "Exorcise", { targets: [[small.id]] })).toBe(false);
    expect(cast(b, "Exorcise", { targets: [[big.id]] })).toBe(true);
    expect(cast(b, "Exorcise", { targets: [[aura.id]] })).toBe(true);
    expect(field(b)).toEqual(["Grizzly Bears"]);
  });
});

describe("who and what the next verb is about", () => {
  it("Witness the End: the opponent loses the life", () => {
    const b = mainPhase();
    for (const name of ["Hill Giant", "Sol Ring", "Forest"]) b.hand(name, 1);
    cast(b, "Witness the End", { targets: [[-2]] });
    expect([life(b), player(b.game, 1).hand.length]).toEqual([[40, 38], 1]);
  });
  it("Singe-Mind Ogre: that player loses life equal to the card's mana value", () => {
    const b = mainPhase();
    b.hand("Hill Giant", 1);
    enter(b, "Singe-Mind Ogre", [[-2]]);
    expect(life(b)).toEqual([40, 36]);
  });
  it("Summoner's Sending: the exiled card's mana value, not the token's", () => {
    for (const [card, power] of [["Hill Giant", 2], ["Grizzly Bears", 1]] as const) {
      const b = mainPhase();
      b.play("Summoner's Sending", 0);
      const target = graveyard(b, card);
      aimYes(b, [[target.id]]);
      fire(b, EventKind.END_STEP, { player: 0 });
      expect(size(b, onBoard(b, "Spirit Token")!)).toEqual([power, power]);
    }
  });
  it("Magnanimous Magistrate: as many counters as the creature's mana value", () => {
    const b = mainPhase();
    const magistrate = enter(b, "Magnanimous Magistrate");
    const giant = b.play("Hill Giant", 0);
    aimYes(b, []);
    dies(b, giant);
    expect(b.game.objects.get(magistrate.id)!.counters.get("reprieve")).toBe(1);
    expect(field(b)).toEqual(["Hill Giant", "Magnanimous Magistrate"]);
  });
});

describe("an if, and what it covers", () => {
  it("Reptilian Recruiter: either answer will do", () => {
    for (const [theirs, lizard, taken] of [["Grizzly Bears", false, true], ["Hill Giant", false, false], ["Hill Giant", true, true]] as const) {
      const b = mainPhase();
      const target = b.play(theirs, 1);
      if (lizard) b.play("Basking Rootwalla", 0);
      enter(b, "Reptilian Recruiter", [[target.id]]);
      expect(b.game.objects.get(target.id)!.controller === 0).toBe(taken);
    }
  });
  it("Dark Fortress: with a basic land, or the turn it enters", () => {
    const b = mainPhase();
    const fortress = b.play("Dark Fortress", 0);
    const offered = (): number => legalActions(b.game, 0).filter((a) => a.source === fortress.id).length;
    b.game.priorityPlayer = 0;
    const without = offered();
    b.play("Swamp", 0);
    expect(offered()).toBeGreaterThan(without);
  });
  it("Ruin in Their Wake: to the hand without a Wastes, and one shuffle either way", () => {
    for (const wastes of [false, true]) {
      const b = mainPhase();
      if (wastes) b.play("Wastes", 0);
      const shuffles = vi.spyOn(random, "shuffle");
      cast(b, "Ruin in Their Wake", { more: yes });
      expect(field(b)).toEqual(wastes ? ["Mountain", "Wastes"] : []);
      expect(hand(b)).toEqual(wastes ? [] : ["Mountain"]);
      if (vi.isMockFunction(shuffles)) expect(shuffles).toHaveBeenCalledTimes(1);
      vi.restoreAllMocks();
    }
  });
  it("Bison Whistle: a Bison put onto the battlefield isn't offered to the hand too", () => {
    const b = mainPhase();
    const whistle = b.play("Bison Whistle", 0);
    onTop(b, "Hill Giant");
    activate(b, whistle, { more: yes });
    expect([field(b), hand(b)]).toEqual([["Bison Whistle"], ["Hill Giant"]]);
  });
  it("Treasure Chest: a 20 finds an artifact for the battlefield, or anything for the hand", () => {
    for (const [agent, where] of [[yes, "battlefield"], [no, "hand"]] as const) {
      const b = mainPhase();
      const chest = b.play("Treasure Chest", 0);
      const { library } = player(b.game, 0);
      onTop(b, "Sol Ring");
      vi.spyOn(random, "randint").mockImplementation((_rng, _low, high) => high);
      activate(b, chest, { more: { ...agent, chooseSearch: (_g: unknown, _p: unknown, ids: number[]) => ids.filter((id) => b.chars(b.game.objects.get(id)!).name === "Sol Ring") } });
      expect(where === "hand" ? hand(b) : field(b)).toEqual(["Sol Ring"]);
      expect(library.length).toBe(5);
      vi.restoreAllMocks();
    }
  });
});

describe("the same mana value", () => {
  it("Fleshwrither transfigures into a creature of its own mana value only", () => {
    const b = mainPhase();
    const writher = b.play("Fleshwrither", 0); // {2}{B}{B}
    for (const name of ["Grizzly Bears", "Craw Wurm", "Hill Giant"]) onTop(b, name);
    activate(b, writher);
    expect(field(b)).toEqual(["Hill Giant"]);
  });
});

describe("the card found, not another of its description", () => {
  it("Fabled Passage untaps the land it fetched", () => {
    const b = mainPhase();
    const passage = b.play("Fabled Passage", 0);
    const others = [0, 1, 2].map(() => b.play("Mountain", 0));
    for (const land of others) land.tapped = true;
    activate(b, passage);
    const lands = b.game.battlefield.map((id) => b.game.objects.get(id)!);
    expect(lands.length).toBe(4);
    expect(lands.filter((o) => !o.tapped).map((o) => others.some((each) => each.id === o.id))).toEqual([false]);
  });
  it("Savage Order: the Dinosaur found gains indestructible, not one already there", () => {
    const b = mainPhase();
    const there = b.play("Raptor Companion", 0);
    b.play("Craw Wurm", 0); // to sacrifice
    onTop(b, "Colossal Dreadmaw");
    cast(b, "Savage Order");
    const found = b.game.battlefield.map((id) => b.game.objects.get(id)!).find((o) => o.id !== there.id)!;
    const sturdy = (o: GameObject): boolean => b.chars(o).abilities.some((a) => abilityKeyword(a).toLowerCase() === "indestructible");
    expect([sturdy(found), sturdy(there)]).toEqual([true, false]);
  });
});

describe("what a card in a graveyard or in exile becomes", () => {
  it("Revivify: on a 15 or more, those cards come back to the battlefield", () => {
    const b = mainPhase();
    graveyard(b, "Craw Wurm"); // not from the battlefield
    for (let i = 0; i < 2; i += 1) dies(b, b.play("Hill Giant", 0));
    vi.spyOn(random, "randint").mockImplementation((_rng, _low, high) => high);
    cast(b, "Revivify");
    expect(field(b)).toEqual(["Hill Giant", "Hill Giant"]);
  });
  it("Coram: one land and one spell a turn", () => {
    const b = mainPhase();
    b.play("Coram, the Undertaker", 0);
    for (const name of ["Forest", "Swamp", "Grizzly Bears", "Hill Giant"]) milled(b, name);
    const offered = (): string[] => {
      mana(b);
      b.game.priorityPlayer = 0;
      const ids = legalActions(b.game, 0).filter((a) => b.game.objects.get(a.source)?.zone === Zone.GRAVEYARD).map((a) => a.source);
      return names(b, [...new Set(ids)]);
    };
    const take = (name: string): void => {
      const action = legalActions(b.game, 0).find((a) => b.game.objects.get(a.source)?.zone === Zone.GRAVEYARD && b.chars(b.game.objects.get(a.source)!).name === name)!;
      expect([ActionKind.PLAY_LAND, ActionKind.CAST_SPELL]).toContain(action.kind);
      perform(b.game, 0, action);
      resolveAll(b);
    };
    expect(offered()).toEqual(["Forest", "Grizzly Bears", "Hill Giant", "Swamp"]);
    take("Forest");
    player(b.game, 0).landsPlayed = 0;
    expect(offered()).toEqual(["Grizzly Bears", "Hill Giant"]);
    take("Hill Giant");
    expect(offered()).toEqual([]);
  });
  it("Reenact the Crime: a copy of the card, cast; the card stays in exile", () => {
    const b = mainPhase();
    const victim = graveyard(b, "Hill Giant", 1);
    cast(b, "Reenact the Crime", { targets: [[victim.id]], more: yes });
    expect([field(b), names(b, b.game.exile)]).toEqual([["Hill Giant"], ["Hill Giant"]]);
  });
  it("Flesh Duplicate: vanishing 3 on the copy of a creature without it", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    const copy = enter(b, "Flesh Duplicate", [], 0, { ...yes, chooseCopyTarget: () => giant });
    expect(b.chars(copy).name).toBe("Hill Giant");
    expect(b.game.objects.get(copy.id)!.counters.get("time")).toBe(3);
  });
});

function aimYes(b: RealBoard, targets: number[][]): void {
  setAgent(b.game, 0, { chooseTargets: () => targets, ...yes } as never);
}

/** Creatures "with no abilities", as they are now (CR 613.1f); what an Aura makes of an artifact (CR 205.1b, 613.4b). */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { player } from "../../src/kernel/game";
import { canBlock } from "../../src/rules/cr500_turn_structure/combat";
import { activate, cast, enter, mainPhase, names, onBoard, size } from "./play_util";
import { addRealDocuments } from "./real_cards";
import documents from "./no_abilities_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

describe("with no abilities", () => {
  it("Muraganda Petroglyphs: +2/+2 for the vanilla ones, and for one that loses its abilities", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    const angel = b.play("Serra Angel", 1);
    b.play("Muraganda Petroglyphs", 0);
    expect([size(b, bears), size(b, angel)]).toEqual([[4, 4], [4, 4]]);
    cast(b, "Eaten by Piranhas", { targets: [[angel.id]] });
    expect(size(b, angel)).toEqual([3, 3]);
    cast(b, "Chariot of Victory");
    activate(b, onBoard(b, "Chariot of Victory")!, { targets: [[bears.id]] });
    expect(size(b, bears)).toEqual([2, 2]);
  });

  it("Ruxa, Patient Professor: returns only one with none, and gives those you control +1/+1", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    b.graveyard("Serra Angel", 0);
    const giant = b.graveyard("Hill Giant", 0);
    enter(b, "Ruxa, Patient Professor", [[giant.id]]);
    expect(names(b, player(b.game, 0).hand)).toEqual(["Hill Giant"]);
    expect(size(b, bears)).toEqual([3, 3]);
  });

  it("Jasmine Boreal of the Seven: yours with none can't be blocked by any with some", () => {
    const b = mainPhase();
    b.play("Jasmine Boreal of the Seven", 0);
    const bears = b.play("Grizzly Bears", 0);
    const giant = b.play("Hill Giant", 1);
    const angel = b.play("Serra Angel", 1);
    expect([giant, angel].map((by) => canBlock(b.game, by, bears))).toEqual([true, false]);
  });

  it("Xu-Ifit, Osteoharmonist: it's a Skeleton too, and has no abilities", () => {
    const b = mainPhase();
    const xu = b.play("Xu-Ifit, Osteoharmonist", 0);
    const angel = b.graveyard("Serra Angel", 0);
    activate(b, xu, { targets: [[angel.id]] });
    const now = b.chars(onBoard(b, "Serra Angel")!);
    expect([now.abilities.length, now.typeLine.subtypes]).toEqual([0, ["Angel", "Skeleton"]]);
  });
});

describe("is a creature with base power and toughness in addition to its other types", () => {
  it("Ensoul Artifact", () => {
    const b = mainPhase();
    const ring = b.play("Sol Ring", 0);
    cast(b, "Ensoul Artifact", { targets: [[ring.id]] });
    expect([size(b, ring), b.chars(ring).typeLine.types]).toEqual([[5, 5], 1 | 4]);
  });
});

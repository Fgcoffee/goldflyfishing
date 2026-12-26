/** Objects compared with one another: "with the same name as", "shares a creature type with", and searches for them. */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import { Zone } from "../../src/kernel/enums";
import { playerTarget } from "../../src/kernel/ids";
import { newCombat } from "../../src/rules/cr500_turn_structure/combat";
import { moveObject } from "../../src/rules/zones";
import { cast, enter, fire, mainPhase, names, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./in_common_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);
const field = (b: RealBoard): string[] => names(b, b.game.battlefield);
const inLibrary = (b: RealBoard, name: string, pid: number): void => void moveObject(b.game, b.hand(name, pid), Zone.LIBRARY);
const exiled = (b: RealBoard, pid: number): string[] => names(b, b.game.exile.filter((id) => b.game.objects.get(id)!.owner === pid));

describe("target and all others with its name", () => {
  it("Maelstrom Pulse: whoever controls them, and nothing with another name", () => {
    const b = mainPhase();
    const target = b.play("Grizzly Bears", 1);
    b.play("Grizzly Bears", 1);
    b.play("Grizzly Bears", 0);
    b.play("Runeclaw Bear", 1);
    expect(cast(b, "Maelstrom Pulse", { targets: [[target.id]] })).toBe(true);
    expect(field(b)).toEqual(["Runeclaw Bear"]);
  });

  it("Echoing Decay: -2/-2 for each of them, once", () => {
    const b = mainPhase();
    const [target, same, other] = [b.play("Hill Giant", 1), b.play("Hill Giant", 0), b.play("Grizzly Bears", 1)];
    expect(cast(b, "Echoing Decay", { targets: [[target.id]] })).toBe(true);
    expect([size(b, target), size(b, same), size(b, other)]).toEqual([[1, 1], [1, 1], [2, 2]]);
  });

  it("Declaration in Stone: only its controller's, and a Clue for each nontoken one", () => {
    const b = mainPhase();
    const target = b.play("Grizzly Bears", 1);
    b.play("Grizzly Bears", 1);
    b.play("Grizzly Bears", 0);
    expect(cast(b, "Declaration in Stone", { targets: [[target.id]] })).toBe(true);
    expect(field(b)).toEqual(["Clue Token", "Clue Token", "Grizzly Bears"]);
    expect(b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => b.chars(o).name === "Clue Token").map((o) => o.controller)).toEqual([1, 1]);
  });
});

describe("sharing a creature type", () => {
  it("Coat of Arms: +1/+1 for each other creature with a type in common, anyone's (CR 205.3m)", () => {
    const b = mainPhase();
    const [elf, mystic, bears, changeling] = [b.play("Llanowar Elves"), b.play("Elvish Mystic", 1), b.play("Grizzly Bears"), b.play("Woodland Changeling")];
    b.play("Coat of Arms");
    // The Elves see each other and the changeling, which sees all three (CR 702.73a).
    expect([size(b, elf), size(b, mystic), size(b, bears), size(b, changeling)]).toEqual([[3, 3], [3, 3], [3, 3], [5, 5]]);
  });

  it("Shared Animosity: counts the other attackers that share a type with the one attacking", () => {
    const b = mainPhase();
    b.play("Shared Animosity");
    const attackers = [b.play("Llanowar Elves"), b.play("Elvish Mystic"), b.play("Grizzly Bears")];
    const combat = newCombat();
    for (const a of attackers) combat.attacking.set(a.id, 1);
    b.game.combat = combat;
    for (const a of attackers) fire(b, EventKind.ATTACKS, { objectId: a.id, player: 0, data: { defender: 1 } });
    expect(attackers.map((a) => size(b, a))).toEqual([[2, 1], [2, 1], [2, 2]]);
  });

  it("Guardian Project: no card when the name is already there or in your graveyard (CR 603.4)", () => {
    const b = mainPhase();
    b.play("Guardian Project");
    const drawnBy = (name: string): number => {
      const before = player(b.game, 0).library.length;
      enter(b, name);
      return before - player(b.game, 0).library.length;
    };
    expect(drawnBy("Grizzly Bears")).toBe(1);
    expect(drawnBy("Grizzly Bears")).toBe(0);
    b.graveyard("Runeclaw Bear", 1);
    expect(drawnBy("Runeclaw Bear")).toBe(1); // an opponent's graveyard doesn't count
    b.graveyard("Llanowar Elves", 0);
    expect(drawnBy("Llanowar Elves")).toBe(0);
  });
});

describe("searching for every card of a name", () => {
  const board = (): { b: RealBoard; bolt: number } => {
    const b = mainPhase();
    const bolt = b.graveyard("Lightning Bolt", 1);
    b.graveyard("Lightning Bolt", 0);
    b.hand("Lightning Bolt", 1);
    b.hand("Lightning Strike", 1);
    inLibrary(b, "Lightning Bolt", 1);
    inLibrary(b, "Lightning Bolt", 0);
    return { b, bolt: bolt.id };
  };

  it("Surgical Extraction: the owner's graveyard, hand and library, and no one else's", () => {
    const { b, bolt } = board();
    expect(cast(b, "Surgical Extraction", { targets: [[bolt]] })).toBe(true);
    expect(exiled(b, 1)).toEqual(["Lightning Bolt", "Lightning Bolt", "Lightning Bolt"]);
    expect(exiled(b, 0)).toEqual([]);
    expect(names(b, player(b.game, 1).hand)).toContain("Lightning Strike");
  });

  it("Surgical Extraction can't target a basic land card", () => {
    const b = mainPhase();
    const forest = b.graveyard("Forest", 1);
    expect(cast(b, "Surgical Extraction", { targets: [[forest.id]] })).toBe(false);
  });

  it("Extirpate: the ones in the graveyard must be found (CR 701.23b)", () => {
    const { b, bolt } = board();
    expect(cast(b, "Extirpate", { targets: [[bolt]], more: { chooseObjects: () => [] } })).toBe(true);
    expect(exiled(b, 1)).toEqual(["Lightning Bolt"]);
  });
});

describe("a named card", () => {
  it("Necromentia: a Zombie for each card exiled from the hand", () => {
    const b = mainPhase();
    b.hand("Lightning Bolt", 1);
    b.hand("Lightning Bolt", 1);
    b.graveyard("Lightning Bolt", 1);
    inLibrary(b, "Lightning Bolt", 1);
    expect(cast(b, "Necromentia", { targets: [[playerTarget(1)]], more: { chooseQuality: () => "Lightning Bolt" } })).toBe(true);
    expect(exiled(b, 1)).toHaveLength(4);
    const zombies = b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => b.chars(o).name === "Zombie Token");
    expect(zombies.map((o) => o.controller)).toEqual([1, 1]);
  });

  it("Cranial Extraction left to the default names no land (CR 201.4)", () => {
    const b = mainPhase();
    for (let i = 0; i < 3; i += 1) b.play("Forest", 1);
    b.play("Grizzly Bears", 1);
    b.hand("Grizzly Bears", 1);
    b.hand("Forest", 1);
    expect(cast(b, "Cranial Extraction", { targets: [[playerTarget(1)]] })).toBe(true);
    expect(exiled(b, 1)).toEqual(["Grizzly Bears"]);
  });
});

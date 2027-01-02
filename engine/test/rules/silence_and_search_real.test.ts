/** What doesn't trigger (CR 603.6a, 603.10a), what a search looks through (CR 614.1a, 701.23), and protection from what a commander isn't (CR 903.4). */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { attach } from "../../src/rules/cr100_game_concepts/actions";
import { hasProtectionFrom } from "../../src/rules/cr600_spells_and_abilities/targeting";
import { moveObject } from "../../src/rules/zones";
import { cast, dies, enter, life, mainPhase, names } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./silence_and_search_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const hand = (b: RealBoard, pid = 0) => player(b.game, pid).hand.length;
const stack = (b: RealBoard, name: string, pid = 0, howMany = 1): void => {
  for (let i = 0; i < howMany; i++) moveObject(b.game, b.hand(name, pid), Zone.LIBRARY, { toTop: true });
};

describe("entering or dying doesn't cause abilities to trigger", () => {
  it("Elesh Norn: yours trigger twice, an opponent's not at all, whoever's permanent enters", () => {
    const b = mainPhase();
    b.play("Elesh Norn, Mother of Machines", 0);
    stack(b, "Forest", 0, 5);
    stack(b, "Forest", 1, 5);
    enter(b, "Wall of Omens", [], 0);
    expect(hand(b, 0)).toBe(2);
    enter(b, "Wall of Omens", [], 1);
    expect(hand(b, 1)).toBe(0);
    b.play("Soul Warden", 1);
    enter(b, "Grizzly Bears", [], 0);
    expect(life(b)).toEqual([40, 40]);
  });

  it("Hushbringer: no creature's entering or dying, but an artifact's entering does", () => {
    const b = mainPhase();
    b.play("Hushbringer", 0);
    b.play("Blood Artist", 1);
    b.play("Soul Warden", 1);
    enter(b, "Grizzly Bears", [], 0);
    dies(b, b.play("Grizzly Bears", 0));
    expect(life(b)).toEqual([40, 40]);
    stack(b, "Forest", 1, 2);
    enter(b, "Ichor Wellspring", [], 1);
    expect(hand(b, 1)).toBe(1);
  });

  it("Hushbringer dying with the others still counts", () => {
    const b = mainPhase();
    b.play("Hushbringer", 0);
    b.play("Blood Artist", 1);
    b.play("Grizzly Bears", 0);
    cast(b, "Wrath of God", { pid: 0 });
    expect(life(b)).toEqual([40, 40]);
  });

  it("Doorkeeper Thrull: artifacts and creatures, not enchantments", () => {
    const b = mainPhase();
    b.play("Doorkeeper Thrull", 0);
    stack(b, "Forest", 1, 4);
    enter(b, "Ichor Wellspring", [], 1);
    expect(hand(b, 1)).toBe(0);
    enter(b, "Omen of the Sea", [], 1);
    expect(hand(b, 1)).toBe(1);
  });
});

describe("the top four cards of that library", () => {
  it("Aven Mindcensor: an opponent's search finds only what is in the top four; yours is whole", () => {
    const b = mainPhase();
    b.play("Aven Mindcensor", 0);
    for (const pid of [0, 1]) {
      stack(b, "Grizzly Bears", pid);
      stack(b, "Forest", pid, 4);
      cast(b, "Eladamri's Call", { pid });
    }
    const held = (pid: number) => names(b, player(b.game, pid).hand);
    expect([held(0), held(1)]).toEqual([["Grizzly Bears"], []]);
    stack(b, "Hill Giant", 1);
    cast(b, "Eladamri's Call", { pid: 1 });
    expect(held(1)).toEqual(["Hill Giant"]);
  });
});

describe("protection from each color that's not in your commander's color identity", () => {
  it("Commander's Plate: a green commander leaves green out; with no commander, nothing", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears", 0);
    attach(b.game, b.play("Commander's Plate", 0), bear);
    const [bolt, growth, rock] = [b.hand("Lightning Bolt", 1), b.hand("Giant Growth", 1), b.play("Ichor Wellspring", 1)];
    const shielded = () => [bolt, growth, rock].map((o) => hasProtectionFrom(b.game, bear, o));
    expect(shielded()).toEqual([false, false, false]);
    player(b.game, 0).commanders.push(b.play("Elvish Mystic", 0).id);
    b.game.players[0]!.commanders = [...player(b.game, 0).commanders];
    moveObject(b.game, b.hand("Forest", 0), Zone.BATTLEFIELD);
    expect(shielded()).toEqual([true, false, false]);
  });
});

/** Real cards, played: what "it" is when nothing was chosen, after "this" was named, and after an instruction consumed something. */
import { describe, expect, test } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { Step, Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { activate, aim, cast, fire, mainPhase, mana, names, onBoard, resolveAll } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import cards from "./what_it_means_cards.json";

addRealDocuments(cards as never);

const field = (b: RealBoard): string[] => names(b, b.game.battlefield);
function attacks(b: RealBoard, attacker: GameObject, targets: number[][] = [], more: Record<string, unknown> = {}): void {
  aim(b, targets, 0, more);
  fire(b, EventKind.ATTACKS, { objectId: attacker.id, player: 0, targetPlayer: 1 });
}

describe('"up to one target ..., then return it", none chosen (CR 115.6)', () => {
  test("The Neutrinos stay where they are", () => {
    const b = mainPhase();
    const them = b.play("The Neutrinos", 0);
    attacks(b, them, [[]]);
    expect(b.game.battlefield).toEqual([them.id]);
  });
  for (const name of ["Thassa, Deep-Dwelling", "Don & Leo, Problem Solvers"]) {
    test(`${name} too, as your end step begins`, () => {
      const b = mainPhase();
      const it = b.play(name, 0);
      aim(b, [[], []]);
      fire(b, EventKind.END_STEP, { player: 0 });
      expect(b.game.battlefield).toEqual([it.id]);
    });
  }
  test("Displacer Kitten leaves the spell that triggered it on the stack: it resolves once, and enters once", () => {
    const b = mainPhase();
    const kitten = b.play("Displacer Kitten", 0);
    expect(cast(b, "Sol Ring", { targets: [[]] })).toBe(true);
    expect(field(b)).toEqual(["Displacer Kitten", "Sol Ring"]);
    expect(b.game.battlefield).toContain(kitten.id);
  });
});

describe('"it" after an offer', () => {
  test("Ilharg puts a creature in and returns it; declined, Ilharg isn't what goes back", () => {
    for (const yes of [true, false]) {
      const b = mainPhase();
      const boar = b.play("Ilharg, the Raze-Boar", 0);
      b.hand("Grizzly Bears", 0);
      attacks(b, boar, [], { chooseOptional: () => yes });
      expect(field(b)).toHaveLength(yes ? 2 : 1);
      fire(b, EventKind.END_STEP, { player: 0 });
      expect(field(b)).toEqual(["Ilharg, the Raze-Boar"]);
      expect(names(b, player(b.game, 0).hand)).toEqual(["Grizzly Bears"]);
    }
  });
  test("Vivien on the Hunt: 1 plus the mana value of the creature the ability sacrificed", () => {
    const b = mainPhase();
    const vivien = b.play("Vivien on the Hunt", 0);
    b.play("Grizzly Bears", 0);
    moveObject(b.game, b.hand("Centaur Courser", 0), Zone.LIBRARY);
    expect(activate(b, vivien)).toBe(true);
    expect(field(b)).toEqual(["Centaur Courser", "Vivien on the Hunt"]);
  });
});

describe('"it" is this card', () => {
  test("Esper Origins from the graveyard is exiled, then enters as Summon: Esper Maduin", () => {
    const b = mainPhase();
    const card = b.graveyard("Esper Origins // Summon: Esper Maduin", 0);
    mana(b);
    b.game.priorityPlayer = 0;
    const flashback = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
    perform(b.game, 0, flashback);
    resolveAll(b);
    expect(field(b)).toEqual(["Summon: Esper Maduin"]);
    expect(onBoard(b, "Summon: Esper Maduin")!.counters.get("finality")).toBe(1);
  });
  test("Sidequest: Play Blitzball becomes an Equipment and is attached", () => {
    const b = mainPhase();
    b.play("Sidequest: Play Blitzball // World Champion, Celestial Weapon", 0);
    const bears = b.play("Grizzly Bears", 0);
    dealDamage(b.game, 1, 6, { sourceController: 0, combat: true });
    fire(b, EventKind.STEP_BEGAN, { player: 0, amount: Step.END_OF_COMBAT, step: Step.END_OF_COMBAT });
    expect(onBoard(b, "World Champion, Celestial Weapon")!.attachedTo).toBe(bears.id);
  });
});

test("Minthara's ward {X}: a mana for each experience counter you have, counted as it resolves", () => {
  for (const [spare, counters, stays] of [[2, 3, true], [3, 3, false], [0, 0, false]] as const) {
    const b = mainPhase();
    const minthara = b.play("Minthara, Merciless Soul", 0);
    player(b.game, 0).experience = counters;
    b.game.activePlayer = 1;
    b.game.priorityPlayer = 1;
    const bounce = b.hand("Unsummon", 1);
    addMana(player(b.game, 1).manaPool, manaKind(2), 1 + spare);
    aim(b, [[minthara.id]], 1);
    const action = legalActions(b.game, 1).find((a) => a.source === bounce.id)!;
    perform(b.game, 1, { ...action, targets: [[minthara.id]] });
    resolveAll(b);
    expect(onBoard(b, "Minthara, Merciless Soul") !== undefined).toBe(stays);
  }
});

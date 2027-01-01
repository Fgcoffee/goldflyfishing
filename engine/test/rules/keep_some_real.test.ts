/**
 * Keeping some and losing the rest (CR 608.2e, 701.21a), Role tokens (CR
 * 303.7), and effects known by what was targeted, attacked or paid.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Phase, Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { addCounters } from "../../src/rules/cr100_game_concepts/actions";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { enterAttacking } from "../../src/rules/cr500_turn_structure/combat";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { activate, aim, cast, enter, fire, life, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./keep_some_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

const of = (b: RealBoard, pid: number): string[] => names(b, b.game.battlefield.filter((id) => b.game.objects.get(id)!.controller === pid));

describe("one of each, and the rest goes", () => {
  it("Cataclysm: an artifact, a creature, an enchantment and a land are kept by each player", () => {
    const b = mainPhase();
    for (const pid of [0, 1]) for (const n of ["Grizzly Bears", "Hill Giant", "Forest", "Mountain", "Sol Ring", "Mind Stone", "Glorious Anthem"]) b.play(n, pid);
    cast(b, "Cataclysm");
    for (const pid of [0, 1]) {
      const kept = of(b, pid);
      expect(kept).toHaveLength(4);
      expect([kept.filter((n) => /Bears|Giant/.test(n)).length, kept.filter((n) => /Forest|Mountain/.test(n)).length, kept.filter((n) => /Ring|Stone/.test(n)).length, kept.includes("Glorious Anthem")]).toEqual([1, 1, 1, true]);
    }
  });
  it("Divine Reckoning: each keeps one creature, lands and the rest untouched; an indestructible one stays too", () => {
    const b = mainPhase();
    for (const n of ["Grizzly Bears", "Hill Giant", "Forest"]) b.play(n, 1);
    b.play("Darksteel Colossus", 1);
    cast(b, "Divine Reckoning");
    const kept = of(b, 1);
    expect(kept).toContain("Darksteel Colossus");
    expect(kept).toContain("Forest");
    expect(kept.filter((n) => /Bears|Giant/.test(n)).length).toBeLessThanOrEqual(1);
  });
  it("Liliana's last ability: each opponent keeps one permanent of each permanent type, its controller everything", () => {
    const b = mainPhase();
    const liliana = b.play("Liliana, Dreadhorde General", 0);
    addCounters(b.game, liliana, "loyalty", 12);
    b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 0);
    for (const n of ["Grizzly Bears", "Hill Giant", "Forest", "Mountain"]) b.play(n, 1);
    expect(activate(b, liliana, {}, 2)).toBe(true);
    expect([of(b, 0).length, of(b, 1).length]).toEqual([3, 2]);
  });
});

describe("Role tokens (CR 303.7)", () => {
  const roles = (b: RealBoard, on: GameObject): string[] => names(b, b.game.objects.get(on.id)!.attachments);
  it("Royal Treatment: +1/+1 and ward from the token attached to it", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    cast(b, "Royal Treatment", { targets: [[bears.id]] });
    expect([roles(b, bears), size(b, bears), hasKeyword(b.chars(bears), "Ward")]).toEqual([["Royal"], [3, 3], true]);
  });
  it("a second one its controller puts there takes the first one's place (CR 704.5y)", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    cast(b, "Royal Treatment", { targets: [[bears.id]] });
    cast(b, "Royal Treatment", { targets: [[bears.id]] });
    expect([roles(b, bears), size(b, bears)]).toEqual([["Royal"], [3, 3]]);
  });
  it("Not Dead After All: back on the battlefield tapped, with a Wicked Role", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    cast(b, "Not Dead After All", { targets: [[bears.id]] });
    moveObject(b.game, bears, Zone.GRAVEYARD);
    resolveAll(b);
    const back = onBoard(b, "Grizzly Bears")!;
    expect([back.tapped, roles(b, back), size(b, back)]).toEqual([true, ["Wicked"], [3, 3]]);
  });
});

describe("what was attacked, targeted, held or paid", () => {
  it("Hellrider: the player a creature attacks, or the planeswalker", () => {
    const b = mainPhase();
    const hellrider = b.play("Hellrider", 0);
    const jace = b.play("Jace Beleren", 1);
    addCounters(b.game, jace, "loyalty", 3);
    b.game.phase = Phase.COMBAT;
    enterAttacking(b.game, hellrider, { defender: 1 });
    fire(b, EventKind.ATTACKS, { objectId: hellrider.id, player: 0 });
    expect(life(b)).toEqual([40, 39]);
    (b.game.combat as { attackingPermanent: Map<number, number> }).attackingPermanent.set(hellrider.id, jace.id);
    fire(b, EventKind.ATTACKS, { objectId: hellrider.id, player: 0 });
    expect([life(b)[1], jace.counters.get("loyalty")]).toEqual([39, 2]);
  });
  it("Kozilek: cards equal to the difference from seven", () => {
    const b = mainPhase();
    b.hand("Forest");
    for (let i = 0; i < 5; i += 1) moveObject(b.game, b.hand("Mountain"), Zone.LIBRARY);
    const before = player(b.game, 0).hand.length; // 1
    cast(b, "Kozilek, the Great Distortion");
    expect(before).toBe(1);
    expect(player(b.game, 0).hand).toHaveLength(7);
  });
  it("Twitching Doll: a Spider for each counter that was on it", () => {
    const b = mainPhase();
    const doll = b.play("Twitching Doll", 0);
    doll.summoningSick = false;
    addCounters(b.game, doll, "nest", 2);
    addCounters(b.game, doll, "+1/+1", 1);
    expect(activate(b, doll)).toBe(true);
    expect(of(b, 0).filter((n) => /Spider/.test(n))).toHaveLength(3);
  });
  it("Uro is sacrificed unless it escaped", () => {
    const b = mainPhase();
    enter(b, "Uro, Titan of Nature's Wrath");
    expect([onBoard(b, "Uro, Titan of Nature's Wrath"), life(b)[0]]).toEqual([undefined, 43]);
    for (let i = 0; i < 5; i += 1) b.graveyard("Forest", 0);
    const uro = player(b.game, 0).graveyard.find((id) => b.chars(b.game.objects.get(id)!).name.startsWith("Uro"))!;
    mana(b);
    b.game.priorityPlayer = 0;
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === uro)!;
    expect(perform(b.game, 0, act)).toBe(true);
    resolveAll(b);
    expect([onBoard(b, "Uro, Titan of Nature's Wrath") !== undefined, life(b)[0]]).toEqual([true, 46]);
  });
  it("Mica: the copy is of the spell, not of the artifact sacrificed for it", () => {
    for (const paid of [true, false]) {
      const b = mainPhase();
      b.play("Mica, Reader of Ruins", 0);
      const ring = b.play("Sol Ring", 0);
      cast(b, "Lightning Bolt", { targets: [[playerTarget(1)]], more: { chooseOptional: () => paid } });
      expect([life(b)[1], onBoard(b, "Sol Ring") === undefined, names(b, player(b.game, 0).graveyard)]).toEqual([paid ? 34 : 37, paid, paid ? ["Lightning Bolt", "Sol Ring"] : ["Lightning Bolt"]]);
      void ring;
    }
  });
  it("Frontline Heroism: the copy is on the new Soldier, the spell on its first target", () => {
    const b = mainPhase();
    b.play("Frontline Heroism", 0);
    const bears = b.play("Grizzly Bears", 0);
    cast(b, "Giant Growth", { targets: [[bears.id]] });
    expect([size(b, bears), b.game.battlefield.map((id) => b.chars(b.game.objects.get(id)!)).filter((c) => c.name.startsWith("Soldier")).map((c) => c.power)]).toEqual([[5, 5], [4]]);
  });
  it("Spellskite: the Bolt's target becomes Spellskite", () => {
    const b = mainPhase();
    const skite = b.play("Spellskite", 0);
    const bears = b.play("Grizzly Bears", 0);
    b.game.activePlayer = 1;
    const bolt = b.hand("Lightning Bolt", 1);
    mana(b, 1);
    b.game.priorityPlayer = 1;
    aim(b, [[bears.id]], 1);
    const act = legalActions(b.game, 1).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === bolt.id)!;
    expect(perform(b.game, 1, { ...act, targets: [[bears.id]] })).toBe(true);
    settle(b.game);
    const spell = b.game.stack[b.game.stack.length - 1]!;
    expect(activate(b, skite, { targets: [[spell]] })).toBe(true);
    expect([onBoard(b, "Grizzly Bears") !== undefined, b.game.objects.get(skite.id)!.damage]).toEqual([true, 3]);
  });
});

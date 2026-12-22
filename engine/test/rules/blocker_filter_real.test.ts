// blocker-filter-restriction (CR 509.1b), on real cards: Signal Pest ("This
// creature can't be blocked except by creatures with flying or reach."),
// Prowler's Helm and Canopy Cover (the equipped / enchanted creature),
// Wandering Wolf and Silumgar Assassin ("Creatures with power less / greater
// than this creature's power can't block it."), Prehistoric Pet ("... can't
// be blocked by creatures with greater power."), Elven Riders and Amrou
// Seekers ("... and/or ..."), Shifting Sliver, and Dread Charge ("... this
// turn ...", gone after the turn). Azure Fleet Admiral's monarch wording
// isn't read and stays inactive.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { attach } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { canBlock, declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { expireAtCleanup } from "../../src/rules/cr600_spells_and_abilities/durations";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES, isInactive, understoodWording } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { ExtraBoard, extraDocument } from "./extra_cards";

function board(): ExtraBoard {
  const b = new ExtraBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}
const blocks = (b: ExtraBoard, blocker: GameObject, attacker: GameObject): boolean => canBlock(b.game, blocker, attacker);

describe("blocker-filter-restriction", () => {
  it("Signal Pest: only a flier or a reach creature can block it", () => {
    const b = board();
    const pest = b.play("Signal Pest", 0);
    expect(blocks(b, b.play("Grizzly Bears", 1), pest)).toBe(false);
    expect(blocks(b, b.play("Birds of Paradise", 1), pest)).toBe(true);
    expect(blocks(b, b.play("Giant Spider", 1), pest)).toBe(true);
    expect(IMPLEMENTED_DUMMIES.has("blocker-filter-restriction")).toBe(true);
  });

  it("Signal Pest in combat: the Bears' declared block is dropped", () => {
    const b = board();
    const pest = b.play("Signal Pest", 0);
    const bears = b.play("Grizzly Bears", 1);
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[pest.id, 1]]) }));
    b.game.agents.set(1, Object.assign(new PassingAgent(), { declareBlockers: () => new Map([[bears.id, [pest.id]]]) }));
    declareAttackers(b.game);
    b.game.step = Step.DECLARE_BLOCKERS;
    declareBlockers(b.game);
    expect((b.game.combat as { blockers: Map<number, number[]> }).blockers.get(pest.id) ?? []).toEqual([]);
  });

  it("Prowler's Helm: the equipped creature only by Walls; unequipped, by anything", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 0);
    const giant = b.play("Hill Giant", 1);
    const wall = b.play("Wall of Wood", 1);
    expect(blocks(b, giant, bears)).toBe(true);
    expect(attach(b.game, b.play("Prowler's Helm", 0), bears)).toBe(true);
    b.game.epoch += 1;
    expect(blocks(b, giant, bears)).toBe(false);
    expect(blocks(b, wall, bears)).toBe(true);
    // The Helm restricts the creature it's attached to, not its controller's other creatures.
    expect(blocks(b, giant, b.play("Llanowar Elves", 0))).toBe(true);
  });

  it("Canopy Cover: the enchanted creature only by fliers or reach", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 0);
    expect(attach(b.game, b.play("Canopy Cover", 0), bears)).toBe(true);
    b.game.epoch += 1;
    expect(blocks(b, b.play("Hill Giant", 1), bears)).toBe(false);
    expect(blocks(b, b.play("Giant Spider", 1), bears)).toBe(true);
  });

  it("Wandering Wolf (2/1): power 1 can't block it, power 2 and 3 can", () => {
    const b = board();
    const wolf = b.play("Wandering Wolf", 0);
    expect(b.chars(wolf).power).toBe(2);
    expect(blocks(b, b.play("Llanowar Elves", 1), wolf)).toBe(false);
    expect(blocks(b, b.play("Grizzly Bears", 1), wolf)).toBe(true);
    expect(blocks(b, b.play("Hill Giant", 1), wolf)).toBe(true);
  });

  it("Silumgar Assassin (2/1): greater power can't block it; Prehistoric Pet likewise", () => {
    const b = board();
    const assassin = b.play("Silumgar Assassin", 0);
    const giant = b.play("Hill Giant", 1);
    const bears = b.play("Grizzly Bears", 1);
    expect(blocks(b, giant, assassin)).toBe(false);
    expect(blocks(b, bears, assassin)).toBe(true);
    const pet = b.play("Prehistoric Pet", 0);
    const petPower = b.chars(pet).power ?? 0;
    expect(blocks(b, giant, pet)).toBe(3 <= petPower);
    expect(blocks(b, b.play("Llanowar Elves", 1), pet)).toBe(true);
  });

  it("Elven Riders: Walls and/or fliers; Amrou Seekers: artifact and/or white creatures", () => {
    const b = board();
    const riders = b.play("Elven Riders", 0);
    expect(blocks(b, b.play("Wall of Wood", 1), riders)).toBe(true);
    expect(blocks(b, b.play("Birds of Paradise", 1), riders)).toBe(true);
    expect(blocks(b, b.play("Grizzly Bears", 1), riders)).toBe(false);
    const seekers = b.play("Amrou Seekers", 0);
    expect(blocks(b, b.play("Ornithopter", 1), seekers)).toBe(true);
    expect(blocks(b, b.play("White Knight", 1), seekers)).toBe(true);
    expect(blocks(b, b.play("Hill Giant", 1), seekers)).toBe(false);
  });

  it("Shifting Sliver: Slivers, the opponent's too, only by Slivers", () => {
    const b = board();
    const sliver = b.play("Shifting Sliver", 0);
    expect(blocks(b, b.play("Grizzly Bears", 1), sliver)).toBe(false);
    const theirSliver = b.play("Shifting Sliver", 1);
    expect(blocks(b, sliver, theirSliver)).toBe(true);
  });

  it("Dread Charge: black creatures I control only by black creatures this turn, then free again", () => {
    const b = board();
    const corpse = b.play("Walking Corpse", 0);
    const bears = b.play("Grizzly Bears", 1);
    const theirCorpse = b.play("Walking Corpse", 1);
    expect(blocks(b, bears, corpse)).toBe(true);
    const charge = b.hand("Dread Charge", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLACK), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 3);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === charge.id)!;
    expect(act).toBeDefined();
    expect(perform(b.game, 0, act)).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    expect(blocks(b, bears, corpse)).toBe(false);
    expect(blocks(b, theirCorpse, corpse)).toBe(true);
    // CR 611.2c: not locked in - a black creature arriving later this turn is covered too.
    const late = b.play("Walking Corpse", 0);
    expect(blocks(b, bears, late)).toBe(false);
    // The opponent's black creatures aren't "creatures you control".
    expect(blocks(b, b.play("Grizzly Bears", 0), theirCorpse)).toBe(true);
    expireAtCleanup(b.game);
    expect(blocks(b, bears, corpse)).toBe(true);
  });

  it("Azure Fleet Admiral's monarch wording isn't read: the ability stays inactive", () => {
    const doc = extraDocument("Azure Fleet Admiral");
    const text = "This creature can't be blocked by creatures the monarch controls.";
    expect(understoodWording("blocker-filter-restriction", text)).toBe(false);
    const abilities = doc.faces[0]!.abilities as unknown as Parameters<typeof isInactive>[0][];
    const restricted = abilities.filter((a) => JSON.stringify(a).includes("blocker-filter-restriction"));
    expect(restricted.length).toBe(1);
    expect(isInactive(restricted[0]!)).toBe(true);
    const b = board();
    const admiral = b.play("Azure Fleet Admiral", 0);
    expect(blocks(b, b.play("Grizzly Bears", 1), admiral)).toBe(true);
  });

  it("\"greater power\" is read only for the source's own attack: an Aura's power isn't the attacker's", () => {
    expect(understoodWording("blocker-filter-restriction", "This creature can't be blocked by creatures with greater power.")).toBe(true);
    expect(understoodWording("blocker-filter-restriction", "Enchanted creature can't be blocked by creatures with greater power.")).toBe(false);
  });
});

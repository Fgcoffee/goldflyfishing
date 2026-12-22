// gain-control (CR 613.1b layer 2, 611.2b, 302.6), on real cards: Olivia
// Voldaren ("for as long as you control this"), The Akroan War ("for as long
// as this Saga remains on the battlefield"), Ritual of the Machine (no
// duration); Rootwater Matriarch's "as long as that creature is enchanted"
// stays inactive.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Duration, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { allocateTimestamp } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { moveObject } from "../../src/rules/zones";
import { expireAtCleanup } from "../../src/rules/cr600_spells_and_abilities/durations";
import { activeAbilities, gainControlOf, IMPLEMENTED_DUMMIES, isInactive, understoodWording } from "../../src/rules/dummies";
import { faceAbilities } from "../../src/ir";
import { legalActions } from "../../src/rules/legality";
import { ExtraBoard, extraDocument } from "./extra_cards";
import { Zone } from "../../src/kernel/enums";
import type { GameObject } from "../../src/kernel/gameobject";

function board(): ExtraBoard {
  const b = new ExtraBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}
function resolveAll(b: ExtraBoard): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
function controllerOf(b: ExtraBoard, obj: GameObject): number {
  b.game.epoch += 1;
  characteristicsOf(b.game, obj);
  return obj.controller;
}
/** Player 1 takes `obj` with a later layer 2 effect (CR 613.7: timestamp order), e.g. a Control Magic. */
function steal(b: ExtraBoard, obj: GameObject, by: number): void {
  b.game.continuousEffects.push({
    effect: { $: "Effect", kind: 77, targets: { $: "ObjectFilter", specific: [obj.id] } },
    source: obj.id, controller: by, timestamp: allocateTimestamp(b.game.ids), layer: 2,
    duration: Duration.PERMANENT, createdTurn: b.game.turn, ability: null, fromStaticAbility: false, isCda: false, expired: false,
  });
  b.game.epoch += 1;
}
function activateOlivia(b: ExtraBoard, olivia: GameObject, target: GameObject): void {
  addMana(player(b.game, 0).manaPool, manaKind(Color.BLACK), 2); // {3}{B}{B}
  addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 3);
  const acts = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === olivia.id);
  const act = acts.find((a) => {
    const ability = activeAbilities(faceAbilities(extraDocument("Olivia Voldaren").faces[0]!))[a.abilityIndex];
    return String(ability?.text ?? "").includes("Gain control");
  }) ?? acts[acts.length - 1]!;
  expect(perform(b.game, 0, { ...act, targets: [[target.id]] })).toBe(true);
  resolveAll(b);
}

describe("gain-control", () => {
  it("reads only the wordings it handles", () => {
    expect(IMPLEMENTED_DUMMIES.has("gain-control")).toBe(true);
    expect(gainControlOf("Gain control of target Vampire for as long as you control this.")).not.toBeNull();
    expect(gainControlOf("Gain control of target creature for as long as this creature remains on the battlefield.")).not.toBeNull();
    expect(gainControlOf("Gain control of target creature for as long as this Saga remains on the battlefield.")).toBeNull();
    expect(gainControlOf("Gain control of target nonartifact, nonblack creature.")).not.toBeNull();
    expect(understoodWording("gain-control", "Gain control of target creature for as long as you control this artifact and this artifact remains tapped.")).toBe(false);
    expect(understoodWording("gain-control", "Gain control of target creature for as long as that creature is enchanted.")).toBe(false);
  });

  it("Rootwater Matriarch's 'as long as that creature is enchanted' stays inactive", () => {
    const abilities = faceAbilities(extraDocument("Rootwater Matriarch").faces[0]!);
    const held = abilities.filter((a) => JSON.stringify(a).includes("gain-control"));
    expect(held.length).toBe(1);
    expect(isInactive(held[0]!)).toBe(true);
  });

  it("Olivia Voldaren takes a Vampire, which is summoning sick; it goes back when Olivia is taken (CR 611.2b), and stays back", () => {
    const b = board();
    const olivia = b.play("Olivia Voldaren", 0);
    const hawk = b.play("Vampire Nighthawk", 1);
    activateOlivia(b, olivia, hawk);
    expect(controllerOf(b, hawk)).toBe(0);
    expect(hawk.summoningSick).toBe(true); // CR 302.6
    steal(b, olivia, 1);
    expect(controllerOf(b, olivia)).toBe(1);
    expect(controllerOf(b, hawk)).toBe(1);
    // Olivia back with me: the effect ended for good.
    b.game.continuousEffects = b.game.continuousEffects.filter((ce) => ce.source !== olivia.id || ce.controller !== 1);
    b.game.epoch += 1;
    expect(controllerOf(b, olivia)).toBe(0);
    expect(controllerOf(b, hawk)).toBe(1);
  });

  it("Olivia Voldaren: the Vampire goes back when Olivia leaves the battlefield", () => {
    const b = board();
    const olivia = b.play("Olivia Voldaren", 0);
    const hawk = b.play("Vampire Nighthawk", 1);
    activateOlivia(b, olivia, hawk);
    expect(controllerOf(b, hawk)).toBe(0);
    moveObject(b.game, olivia, Zone.GRAVEYARD);
    expect(controllerOf(b, hawk)).toBe(1);
  });

  it("The Akroan War stays inactive: its chapter I has no trigger from the parser", () => {
    const abilities = faceAbilities(extraDocument("The Akroan War").faces[0]!);
    const held = abilities.filter((a) => JSON.stringify(a).includes("gain-control"));
    expect(held.length).toBe(1);
    expect(isInactive(held[0]!)).toBe(true);
  });

  it("Infernal Denizen takes a creature, which comes back when the Denizen leaves the battlefield", () => {
    const b = board();
    const denizen = b.play("Infernal Denizen", 0);
    const bears = b.play("Grizzly Bears", 1);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === denizen.id)!;
    expect(act).toBeDefined();
    expect(perform(b.game, 0, { ...act, targets: [[bears.id]] })).toBe(true);
    resolveAll(b);
    expect(controllerOf(b, bears)).toBe(0);
    expect(bears.summoningSick).toBe(true); // CR 302.6
    moveObject(b.game, denizen, Zone.GRAVEYARD);
    expect(controllerOf(b, bears)).toBe(1);
  });

  it("Ritual of the Machine takes a nonblack creature indefinitely", () => {
    const b = board();
    b.play("Llanowar Elves", 0); // to sacrifice
    const bears = b.play("Grizzly Bears", 1);
    const ritual = b.hand("Ritual of the Machine", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLACK), 2);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 2);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === ritual.id)!;
    expect(act).toBeDefined();
    expect(perform(b.game, 0, { ...act, targets: [[bears.id]] })).toBe(true);
    resolveAll(b);
    expect(controllerOf(b, bears)).toBe(0);
    // No duration (CR 611.2a): still mine after the cleanup step.
    expireAtCleanup(b.game);
    expect(controllerOf(b, bears)).toBe(0);
  });
});

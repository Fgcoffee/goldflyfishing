/** "Any player may ...": offered to each in turn order (CR 608.2c-d), or an ability anyone may activate (CR 602.2, 602.2a). */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Phase, Step } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { counterCount } from "../../src/kernel/gameobject";
import { ActionKind } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import { setAgent } from "./agent_util";
import { activate, cast, enter, fire, life, mainPhase, mana, names, onBoard, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./any_player_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

/** These players take every offer, and the others none. */
function willing(b: RealBoard, who: readonly number[]): void {
  for (const p of b.game.players.keys()) setAgent(b.game, p, { chooseOptional: () => who.includes(p), choosePay: () => who.includes(p) } as never);
}
const hand = (b: RealBoard, p = 0): number => b.game.players[p]!.hand.length;
const may = (b: RealBoard, p: number, source: number): boolean => {
  mana(b, p);
  b.game.priorityPlayer = p;
  return legalActions(b.game, p).some((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === source);
};

describe("any player may", () => {
  it.each([
    [[], [40, 40, 40], 3],
    [[2], [40, 40, 35], 0],
    [[0, 1], [35, 35, 40], 0],
  ])("deals the damage to whoever has it, or else draws (Browbeat, %s)", (who, lives, drawn) => {
    const b = mainPhase(3);
    willing(b, who);
    cast(b, "Browbeat", { targets: [[-1]], more: { chooseOptional: () => who.includes(0 as never) } });
    expect([life(b), hand(b)]).toEqual([lives, drawn]);
  });

  it.each([
    [[], [40, 40, 40], true],
    [[1], [40, 36, 40], false],
    [[0], [40, 40, 40], true],
  ])("asks each opponent (Vexing Devil, %s)", (who, lives, there) => {
    const b = mainPhase(3);
    willing(b, who);
    enter(b, "Vexing Devil", [], 0, { chooseOptional: () => who.includes(0 as never) });
    expect([life(b), onBoard(b, "Vexing Devil") !== undefined]).toEqual([lives, there]);
  });

  it("taps the Demon once, however many sacrificed, and only for a player who had one (Desecration Demon)", () => {
    const b = mainPhase(3);
    const demon = b.play("Desecration Demon", 0);
    b.play("Grizzly Bears", 1);
    willing(b, [1, 2]);
    b.game.phase = Phase.COMBAT;
    fire(b, EventKind.PHASE_BEGAN, { player: 0, amount: Phase.COMBAT });
    expect([demon.tapped, counterCount(demon, "+1/+1"), onBoard(b, "Grizzly Bears")]).toEqual([true, 1, undefined]);
    demon.tapped = false;
    fire(b, EventKind.PHASE_BEGAN, { player: 0, amount: Phase.COMBAT });
    expect([demon.tapped, counterCount(demon, "+1/+1")]).toEqual([false, 1]);
  });

  it("counters Brain Gorgers when a creature is sacrificed", () => {
    const b = mainPhase(3);
    b.play("Grizzly Bears", 2);
    willing(b, [1, 2]);
    cast(b, "Brain Gorgers", { more: { chooseOptional: () => false } });
    expect([onBoard(b, "Brain Gorgers"), onBoard(b, "Grizzly Bears")]).toEqual([undefined, undefined]);
  });

  it("puts the Wurm on top of its library when a land is sacrificed", () => {
    const b = mainPhase(3);
    b.play("Forest", 2);
    willing(b, [2]);
    enter(b, "Argothian Wurm", [], 0, { chooseOptional: () => false });
    expect(onBoard(b, "Argothian Wurm")).toBeUndefined();
    expect(names(b, [b.game.players[0]!.library[0]!])).toEqual(["Argothian Wurm"]);
  });
});

describe("any player may activate this ability", () => {
  it("lets an opponent pay for it with their own mana (Feral Hydra)", () => {
    const b = mainPhase(3);
    const hydra = b.play("Feral Hydra", 0);
    hydra.counters.set("+1/+1", 1);
    expect(activate(b, hydra, { pid: 2 })).toBe(true);
    expect(size(b, hydra)).toEqual([2, 2]);
  });

  it("takes the card from the hand of whoever activates it (Oona's Prowler)", () => {
    const b = mainPhase(3);
    const prowler = b.play("Oona's Prowler", 0);
    b.hand("Mountain", 0);
    b.hand("Mountain", 1);
    expect(activate(b, prowler, { pid: 1 })).toBe(true);
    expect([hand(b, 0), hand(b, 1), size(b, prowler)[0]]).toEqual([1, 0, 1]);
    expect(may(b, 1, prowler.id)).toBe(false);
    expect(may(b, 0, prowler.id)).toBe(true);
  });

  it("calls whoever activated it you (Excavation, Saproling Cluster)", () => {
    const b = mainPhase(3);
    const dig = b.play("Excavation", 0);
    b.play("Forest", 0);
    b.play("Forest", 1);
    activate(b, dig, { pid: 1 });
    expect([hand(b, 0), hand(b, 1)]).toEqual([0, 1]);
    expect(b.game.battlefield.filter((id) => b.chars(b.game.objects.get(id)!).name === "Forest").map((id) => b.game.objects.get(id)!.controller)).toEqual([0]);
    const cluster = b.play("Saproling Cluster", 0);
    activate(b, cluster, { pid: 1 });
    expect(onBoard(b, "Saproling Token")!.controller).toBe(1);
  });

  it("keeps to the sorcery speed of the one activating it, and to your opponents (Scandalmonger, Detention Vortex)", () => {
    const b = mainPhase(3);
    const monger = b.play("Scandalmonger", 0);
    const bears = b.play("Grizzly Bears", 1);
    const vortex = b.play("Detention Vortex", 0);
    vortex.attachedTo = bears.id;
    expect([0, 1, 2].map((p) => may(b, p, monger.id))).toEqual([true, false, false]);
    expect([0, 1, 2].map((p) => may(b, p, vortex.id))).toEqual([false, false, false]);
    b.game.activePlayer = 1;
    expect([0, 1, 2].map((p) => may(b, p, monger.id))).toEqual([false, true, false]);
    expect([0, 1, 2].map((p) => may(b, p, vortex.id))).toEqual([false, true, false]);
    b.game.activePlayer = 0;
  });

  it("only during an upkeep step (Armageddon Clock), or their draw step (Well of Knowledge)", () => {
    const b = mainPhase(2);
    const clock = b.play("Armageddon Clock", 0);
    clock.counters.set("doom", 2);
    const well = b.play("Well of Knowledge", 0);
    expect([may(b, 1, clock.id), may(b, 1, well.id)]).toEqual([false, false]);
    b.game.phase = Phase.BEGINNING;
    b.game.step = Step.UPKEEP;
    expect([may(b, 1, clock.id), may(b, 0, clock.id)]).toEqual([true, true]);
    b.game.step = Step.DRAW;
    expect([may(b, 1, well.id), may(b, 0, well.id)]).toEqual([false, true]);
  });
});

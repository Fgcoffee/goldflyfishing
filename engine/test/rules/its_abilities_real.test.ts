/** "Its activated abilities can't be activated" (CR 602.5, 605.1a, 606.1), said of a permanent just acted on. */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { ActionKind } from "../../src/rules/cr100_game_concepts/priority";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { addCounters, dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { player } from "../../src/kernel/game";
import { legalActions } from "../../src/rules/legality";
import { setAgent } from "./agent_util";
import { activate, mainPhase } from "./play_util";
import { addRealDocuments } from "./real_cards";
import documents from "./its_abilities_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

describe("its activated abilities can't be activated", () => {
  it("Koma: taps the permanent and silences it, mana abilities too, this turn", () => {
    const b = mainPhase();
    const koma = b.play("Koma, Cosmos Serpent", 0);
    const food = b.play("Koma, Cosmos Serpent", 0);
    const pinger = b.play("Prodigal Sorcerer", 1);
    const other = b.play("Prodigal Sorcerer", 1);
    setAgent(b.game, 0, { chooseModes: () => [0], chooseSacrifices: () => [food.id] } as never);
    activate(b, koma, { targets: [[pinger.id]] });
    expect(pinger.tapped).toBe(true);
    pinger.tapped = false;
    expect(activate(b, pinger, { pid: 1, targets: [[-1]] })).toBe(false);
    expect(activate(b, other, { pid: 1, targets: [[-1]] })).toBe(true);
    expect(b.game.players[0]!.life).toBe(39);
  });

  it("Deadlock Trap: a mana ability is an activated ability", () => {
    const b = mainPhase();
    player(b.game, 0).energy = 2;
    const trap = b.play("Deadlock Trap", 0);
    const mystic = b.play("Elvish Mystic", 1);
    const forMana = () => legalActions(b.game, 1).some((a) => a.kind === ActionKind.ACTIVATE_MANA_ABILITY && a.source === mystic.id);
    b.game.priorityPlayer = 1;
    expect(forMana()).toBe(true);
    expect(activate(b, trap, { targets: [[mystic.id]] })).toBe(true);
    mystic.tapped = false;
    b.game.priorityPlayer = 1;
    expect(forMana()).toBe(false);
  });

  it("Woolly Razorback: defender and harmless in combat for as long as it has an ice counter", () => {
    const b = mainPhase();
    const boar = b.play("Woolly Razorback", 0);
    addCounters(b.game, boar, "ice", 1);
    expect(hasKeyword(b.chars(boar), "defender")).toBe(true);
    dealDamage(b.game, 1, 3, { source: boar.id, sourceController: 0, combat: true } as never);
    expect(b.game.players[1]!.life).toBe(40);
  });
});

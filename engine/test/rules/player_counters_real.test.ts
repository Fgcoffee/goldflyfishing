// player-gets-counters, read on real cards (CR 122.1): experience counters
// (Daxos, Meren), energy by number, "that many" and "an amount ... equal to"
// (CR 107.14: Aethertide Whale, Sphinx of the Revelation, Robobrain War Mind,
// Aetherflux Conduit), and rad counters (CR 728.1: Mirelurk Queen, The Wise
// Mothman, Infesting Radroach) through givePlayerCounters.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget, type PlayerId } from "../../src/kernel/ids";
import { dealDamage, destroy } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { checkStateBasedActions } from "../../src/rules/cr700_additional_rules/sba";
import { legalActions } from "../../src/rules/legality";
import { ExtraBoard } from "./extra_cards";

function board(): ExtraBoard {
  const b = new ExtraBoard();
  b.game.activePlayer = 0;
  b.game.priorityPlayer = 0;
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
  checkStateBasedActions(b.game);
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}

/** Player 0 casts `name` from hand (at `targets`), and everything resolves. */
function cast(b: ExtraBoard, name: string, targets?: number[][]): GameObject {
  const card = b.hand(name, 0);
  for (const color of [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN]) addMana(player(b.game, 0).manaPool, manaKind(color), 4);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(act, `${name} can be cast`).toBeDefined();
  expect(perform(b.game, 0, targets ? { ...act!, targets } : act!)).toBe(true);
  resolveAll(b);
  return card;
}

const p = (b: ExtraBoard, id: number) => player(b.game, id as PlayerId);

describe("experience counters (CR 122.1)", () => {
  it("Daxos the Returned: an experience counter for each enchantment spell I cast, none for a creature spell", () => {
    const b = board();
    b.play("Daxos the Returned", 0);
    cast(b, "Pacifism", [[b.play("Grizzly Bears", 1).id]]);
    expect(p(b, 0).experience).toBe(1);
    cast(b, "Grizzly Bears");
    expect(p(b, 0).experience).toBe(1);
  });

  it("Meren of Clan Nel Toth: another creature of mine dying gives one", () => {
    const b = board();
    b.play("Meren of Clan Nel Toth", 0);
    destroy(b.game, b.play("Grizzly Bears", 0));
    resolveAll(b);
    expect(p(b, 0).experience).toBe(1);
  });
});

describe("energy (CR 107.14)", () => {
  it("Aethertide Whale: six {E} as it enters", () => {
    const b = board();
    cast(b, "Aethertide Whale");
    expect(p(b, 0).energy).toBe(6);
  });

  it("Sphinx of the Revelation: that many {E} as I gain life", () => {
    const b = board();
    b.play("Sphinx of the Revelation", 0);
    cast(b, "Healing Salve", [[playerTarget(0)]]);
    expect(p(b, 0).energy).toBe(3);
  });

  it("Robobrain War Mind: {E} equal to the artifact creatures I control, itself among them", () => {
    const b = board();
    b.play("Ornithopter", 0);
    b.play("Ornithopter", 1);
    cast(b, "Robobrain War Mind");
    expect(p(b, 0).energy).toBe(2);
  });

  it("Aetherflux Conduit: {E} equal to the mana spent on the spell I cast", () => {
    const b = board();
    b.play("Aetherflux Conduit", 0);
    cast(b, "Grizzly Bears");
    expect(p(b, 0).energy).toBe(2);
  });
});

describe("rad counters (CR 728.1)", () => {
  it("Mirelurk Queen: the target player gets two", () => {
    const b = board();
    cast(b, "Mirelurk Queen");
    expect(p(b, 0).rad + p(b, 1).rad).toBe(2);
  });

  it("The Wise Mothman: each player gets one as it enters", () => {
    const b = board();
    cast(b, "The Wise Mothman");
    expect([p(b, 0).rad, p(b, 1).rad]).toEqual([1, 1]);
  });

  it("Infesting Radroach: the player it dealt combat damage to gets that many", () => {
    const b = board();
    const roach = b.play("Infesting Radroach", 0);
    dealDamage(b.game, 1 as PlayerId, 2, { source: roach.id, sourceController: 0, combat: true });
    resolveAll(b);
    expect([p(b, 0).rad, p(b, 1).rad]).toEqual([0, 2]);
  });
});

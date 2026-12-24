// damage-amount-increase, read by the parser as the amount replacement it is
// (CR 614.1a: "it deals double that damage instead", "that much damage plus
// 2"; CR 701.10g doubling), on real cards. Statics apply while the source is
// on the battlefield; an activated ability's "this turn" makes one that lasts
// the turn (CR 611.2a) and its "plus X" is the X paid, settled as it resolves
// (CR 107.3, 608.2h). Each replacement applies to an event once (CR 614.5);
// against a prevention the affected player orders them (CR 616.1).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import type { GameEvent } from "../../src/kernel/events";
import { createObject, player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget, type PlayerId } from "../../src/kernel/ids";
import { attach, attachToPlayer, dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { expireAtCleanup } from "../../src/rules/cr600_spells_and_abilities/durations";
import { ReplacementKind, type ReplacementEffect } from "../../src/rules/cr600_spells_and_abilities/replacement";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { ExtraBoard, extraCard } from "./extra_cards";

function board(): ExtraBoard {
  const b = new ExtraBoard();
  b.game.activePlayer = 0;
  b.game.priorityPlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}

const mana = (b: ExtraBoard): void => {
  for (const color of [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN]) addMana(player(b.game, 0).manaPool, manaKind(color), 4);
};

function resolveAll(b: ExtraBoard): void {
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}

/** Player 0 casts `name` at `target` and it resolves. */
function cast(b: ExtraBoard, name: string, target: number): void {
  const card = b.hand(name, 0);
  mana(b);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(act, `${name} can be cast`).toBeDefined();
  expect(perform(b.game, 0, { ...act!, targets: [[target]] })).toBe(true);
  settle(b.game);
  resolveAll(b);
}

/** Player 0 activates `source`'s only activated ability, paying X = `xValue`, and it resolves. */
function activate(b: ExtraBoard, source: GameObject, xValue = 0): void {
  mana(b);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === source.id);
  expect(act, "the ability can be activated").toBeDefined();
  expect(perform(b.game, 0, { ...act!, targets: [], xValue })).toBe(true);
  settle(b.game);
  resolveAll(b);
}

const lifeOf = (b: ExtraBoard, p: number): number => player(b.game, p).life;
/** `amount` damage from `source` to player 1, combat or not. */
const hit = (b: ExtraBoard, source: GameObject, amount: number, combat = true): void =>
  void dealDamage(b.game, 1 as PlayerId, amount, { source: source.id, sourceController: source.controller, combat });

/** CR 616.1: the affected player picks which replacement applies first. */
class Orders extends PassingAgent {
  constructor(private readonly first: number) {
    super();
  }
  orderReplacements(_g: Game, _p: PlayerId, _e: GameEvent, candidates: ReplacementEffect[]): ReplacementEffect | null {
    return candidates.find((c) => c.kind === this.first) ?? null;
  }
}

describe("\"double all damage ... would deal\" (CR 701.10g, 614.1a)", () => {
  it("Wolverine: its own damage is doubled, another creature's isn't", () => {
    const b = board();
    const wolverine = b.play("Wolverine, Best There Is", 0);
    const goblin = b.play("Raging Goblin", 0);
    hit(b, wolverine, 2);
    expect(lifeOf(b, 1)).toBe(36);
    hit(b, goblin, 1);
    expect(lifeOf(b, 1)).toBe(35);
  });

  it("Mjolnir: the equipped creature's damage is doubled", () => {
    const b = board();
    const goblin = b.play("Raging Goblin", 0);
    attach(b.game, b.play("Mjölnir, Hammer of Thor", 0), goblin);
    b.game.epoch += 1;
    hit(b, goblin, 1);
    expect(lifeOf(b, 1)).toBe(38);
  });

  it("Absorbing Man and Titania: my creatures' damage doubles; my Lightning Bolt's and the opponent's creature's don't", () => {
    const b = board();
    b.play("Absorbing Man and Titania", 0);
    const mine = b.play("Raging Goblin", 0);
    const theirs = b.play("Raging Goblin", 1);
    hit(b, mine, 1);
    cast(b, "Lightning Bolt", playerTarget(1));
    void dealDamage(b.game, 0 as PlayerId, 1, { source: theirs.id, sourceController: 1, combat: true });
    expect([lifeOf(b, 0), lifeOf(b, 1)]).toEqual([39, 40 - 2 - 3]);
  });

  it("Wolverine and Absorbing Man both double it, each once: 2 becomes 8 (CR 614.5)", () => {
    const b = board();
    b.play("Absorbing Man and Titania", 0);
    const wolverine = b.play("Wolverine, Best There Is", 0);
    hit(b, wolverine, 2);
    expect(lifeOf(b, 1)).toBe(32);
  });

  it("Wolverine against the opponent's Urza's Armor: the opponent orders them (CR 616.1)", () => {
    // Doubled first: 6, 1 prevented: 5. Prevented first: 2, doubled: 4.
    for (const [first, lost] of [[ReplacementKind.MODIFY_DAMAGE, 5], [ReplacementKind.PREVENT_DAMAGE, 4]] as const) {
      const b = board();
      b.game.agents.set(1, new Orders(first));
      b.play("Urza's Armor", 1);
      const wolverine = b.play("Wolverine, Best There Is", 0);
      hit(b, wolverine, 3);
      expect(lifeOf(b, 1)).toBe(40 - lost);
    }
  });
});

describe("\"if a source would deal damage ..., it deals double that damage instead\" (CR 614.1a)", () => {
  it("Curse of Bloodletting: damage to the enchanted player is doubled, to anyone else it isn't (CR 303.4b)", () => {
    const b = board();
    const curse = b.play("Curse of Bloodletting", 0);
    attachToPlayer(b.game, curse, 1 as PlayerId);
    b.game.epoch += 1;
    cast(b, "Lightning Bolt", playerTarget(1));
    expect(lifeOf(b, 1)).toBe(34);
    cast(b, "Lightning Bolt", playerTarget(0));
    expect(lifeOf(b, 0)).toBe(37);
  });

  it("The Rollercrusher Ride: noncombat damage doubles only while there are four card types in your graveyard", () => {
    const b = board();
    const ride = b.play("The Rollercrusher Ride", 0);
    hit(b, ride, 2, false);
    expect(lifeOf(b, 1)).toBe(38);
    for (const name of ["Grizzly Bears", "Shock", "Urza's Armor", "Curse of Bloodletting"]) createObject(b.game, extraCard(name), 0, Zone.GRAVEYARD);
    b.game.epoch += 1;
    hit(b, ride, 2, false);
    expect(lifeOf(b, 1)).toBe(34);
    const goblin = b.play("Raging Goblin", 0);
    hit(b, goblin, 1, true);
    expect(lifeOf(b, 1)).toBe(33);
  });
});

describe("made by an activated ability, for the turn (CR 611.2a)", () => {
  it("Goblin Goliath: my damage to an opponent is doubled this turn, not to a creature, and not after the turn", () => {
    const b = board();
    activate(b, b.play("Goblin Goliath", 0));
    cast(b, "Lightning Bolt", playerTarget(1));
    expect(lifeOf(b, 1)).toBe(34);
    const bears = b.play("Grizzly Bears", 1);
    const wurm = b.play("Raging Goblin", 0);
    void dealDamage(b.game, bears, 1, { source: wurm.id, sourceController: 0, combat: true });
    expect(bears.damage).toBe(1);
    expireAtCleanup(b.game);
    cast(b, "Lightning Bolt", playerTarget(1));
    expect(lifeOf(b, 1)).toBe(31);
  });

  it("Taii Wakeen: X = 2 paid, my noncombat damage is 2 more this turn; combat damage isn't", () => {
    const b = board();
    activate(b, b.play("Taii Wakeen, Perfect Shot", 0), 2);
    cast(b, "Shock", playerTarget(1));
    expect(lifeOf(b, 1)).toBe(36);
    hit(b, b.play("Raging Goblin", 0), 1, true);
    expect(lifeOf(b, 1)).toBe(35);
  });

  it("Quest for Pure Flame: sacrificed for the turn's doubling", () => {
    const b = board();
    const quest = b.play("Quest for Pure Flame", 0);
    quest.counters.set("quest", 4);
    activate(b, quest);
    expect(quest.supersededBy).toBeGreaterThan(0);
    cast(b, "Lightning Bolt", playerTarget(1));
    expect(lifeOf(b, 1)).toBe(34);
  });
});

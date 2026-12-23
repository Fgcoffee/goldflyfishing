// damage-to-each-of-n-targets (CR 115.1d, 115.3, 115.4, 601.2c, 608.2b), on
// real cards: Furious Reprisal ("... deals 2 damage to each of two
// targets."), Crackle with Power ("... deals five times X damage to each of
// up to X targets.") and Meteor Blast ("... deals 4 damage to each of X
// targets."). Each target is dealt the whole amount; the number of targets
// is the card's; a target illegal on resolution is left out, the rest are
// still dealt damage.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { Ability } from "../../src/ir";
import { SimpleAgent } from "../../src/ai/simple";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget, type PlayerId } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { eachTargetDamageOf, IMPLEMENTED_DUMMIES, isInactive, understoodWording } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { ExtraBoard } from "./extra_cards";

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
/** Cast it with these targets (and X); whether the cast was made. */
function cast(b: ExtraBoard, name: string, red: number, generic: number, targets: number[] | null, xValue = 0): boolean {
  const card = b.hand(name, 0);
  addMana(player(b.game, 0).manaPool, manaKind(Color.RED), red);
  if (generic) addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), generic);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(act).toBeDefined();
  return perform(b.game, 0, { ...act!, xValue, ...(targets !== null ? { targets: [targets] } : {}) });
}
const life = (b: ExtraBoard, p: PlayerId): number => player(b.game, p).life;
/** CR 400.7: where the object went (it is a new object there). */
const died = (b: ExtraBoard, o: GameObject): boolean => b.game.objects.get(o.supersededBy)?.zone === Zone.GRAVEYARD;

describe("damage-to-each-of-n-targets: Furious Reprisal", () => {
  it("2 damage to each of its two targets", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 1);
    const before = life(b, 1);
    expect(cast(b, "Furious Reprisal", 1, 3, [bears.id, playerTarget(1)])).toBe(true);
    resolveAll(b);
    expect(died(b, bears)).toBe(true);
    expect(life(b, 1)).toBe(before - 2);
    expect(IMPLEMENTED_DUMMIES.has("damage-to-each-of-n-targets")).toBe(true);
  });

  it("CR 601.2c, 115.3: exactly two targets, two different ones", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 1);
    expect(cast(b, "Furious Reprisal", 1, 3, [bears.id])).toBe(false);
    expect(cast(b, "Furious Reprisal", 1, 3, [bears.id, bears.id])).toBe(false);
    expect(b.game.stack.length).toBe(0);
  });

  it("CR 608.2b: a target gone before resolution is left out; the other is still dealt 2", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 1);
    const before = life(b, 1);
    expect(cast(b, "Furious Reprisal", 1, 3, [bears.id, playerTarget(1)])).toBe(true);
    moveObject(b.game, bears, Zone.HAND);
    resolveAll(b);
    expect(life(b, 1)).toBe(before - 2);
  });

  it("the simple AI aims both at the opponent's side", () => {
    const b = board();
    b.game.agents.set(0, new SimpleAgent());
    const mine = b.play("Llanowar Elves", 0);
    const bears = b.play("Grizzly Bears", 1);
    const before = life(b, 1);
    expect(cast(b, "Furious Reprisal", 1, 3, null)).toBe(true);
    const spell = b.game.objects.get(b.game.stack[0]!)!;
    expect(spell.targets).toEqual([[bears.id, playerTarget(1)]]);
    resolveAll(b);
    expect(died(b, bears)).toBe(true);
    expect(mine.supersededBy).toBeFalsy();
    expect(life(b, 1)).toBe(before - 2);
  });
});

describe("damage-to-each-of-n-targets: X targets", () => {
  it("Crackle with Power, X = 1: 5 damage to one target, and not to two", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 1);
    const before = life(b, 1);
    expect(cast(b, "Crackle with Power", 2, 3, [bears.id, playerTarget(1)], 1)).toBe(false);
    expect(cast(b, "Crackle with Power", 0, 0, [playerTarget(1)], 1)).toBe(true);
    resolveAll(b);
    expect(life(b, 1)).toBe(before - 5);
    expect(bears.damage).toBe(0);
  });

  it("Crackle with Power, X = 2: 10 damage to each of up to two targets", () => {
    const b = board();
    const giant = b.play("Hill Giant", 1);
    const before = life(b, 1);
    expect(cast(b, "Crackle with Power", 2, 6, [giant.id, playerTarget(1)], 2)).toBe(true);
    resolveAll(b);
    expect(died(b, giant)).toBe(true);
    expect(life(b, 1)).toBe(before - 10);
  });

  it("Meteor Blast, X = 0: cast with no targets (CR 601.2c), and it resolves", () => {
    const b = board();
    expect(cast(b, "Meteor Blast", 3, 0, [], 0)).toBe(true);
    const spell = b.game.objects.get(b.game.stack[0]!)!;
    expect(spell.targets).toEqual([[]]);
    resolveAll(b);
    expect(b.game.objects.get(spell.supersededBy)?.zone).toBe(Zone.GRAVEYARD);
  });

  it("Meteor Blast, X = 2: 4 damage to each of exactly two targets", () => {
    const b = board();
    const giant = b.play("Hill Giant", 1);
    const before = life(b, 1);
    expect(cast(b, "Meteor Blast", 3, 2, [playerTarget(1)], 2)).toBe(false);
    expect(cast(b, "Meteor Blast", 0, 0, [giant.id, playerTarget(1)], 2)).toBe(true);
    resolveAll(b);
    expect(died(b, giant)).toBe(true);
    expect(life(b, 1)).toBe(before - 4);
  });
});

describe("damage-to-each-of-n-targets: wordings", () => {
  it("reads the card pool's wordings, and not others", () => {
    for (const text of [
      "this deals five times X damage to each of up to X targets.",
      "this deals X damage to each of up to three targets.",
      "this deals X damage to each of up to two targets.",
      "this deals X damage to each of X targets.",
      "this deals 4 damage to each of X targets.",
      "this deals 2 damage to each of two targets.",
      "this deals 2 damage to each of up to three targets.",
      "this deals 3 damage to each of two targets.",
    ]) {
      expect(eachTargetDamageOf(text), text).not.toBeNull();
      expect(understoodWording("damage-to-each-of-n-targets", text), text).toBe(true);
    }
    const unread = "this deals 3 damage to each of four targets.";
    expect(eachTargetDamageOf(unread)).toBeNull();
    expect(understoodWording("damage-to-each-of-n-targets", unread)).toBe(false);
    const ability = (text: string) => ({ $: "Ability", kind: 3, text, effects: [{ $: "Effect", kind: 998, rule: "damage-to-each-of-n-targets", text }] }) as unknown as Ability;
    expect(isInactive(ability(unread))).toBe(true);
    expect(isInactive(ability("this deals 2 damage to each of two targets."))).toBe(false);
  });
});

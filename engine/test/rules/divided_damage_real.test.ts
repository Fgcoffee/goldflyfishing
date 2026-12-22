// divided-damage (CR 601.2d, 608.2b), on real cards: Forked Bolt ("Forked
// Bolt deals 2 damage divided as you choose among one or two targets.") and
// Arc Lightning ("... 3 damage divided as you choose among one, two, or three
// targets."). The division is announced as the spell is cast and kept on the
// stack object; each target gets at least 1; a target that is illegal on
// resolution isn't dealt its share, and nobody else is dealt it.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { Ability } from "../../src/ir";
import { SimpleAgent } from "../../src/ai/simple";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget, type PlayerId } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { copySpell } from "../../src/rules/cr700_additional_rules/faces";
import { dividedDamageOf, IMPLEMENTED_DUMMIES, isInactive, understoodWording } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { RealBoard } from "./real_cards";
import { ExtraBoard, extraCard } from "./extra_cards";

/** Passes, and announces the division it was given (CR 601.2d). */
class Divider extends PassingAgent {
  constructor(private readonly shares: number[] | null) {
    super();
  }
  chooseDivision(_g: Game, _p: PlayerId, _s: number, _amount: number, _targets: readonly number[]): number[] | null {
    return this.shares;
  }
}

function board(shares: number[] | null = null): RealBoard {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  b.game.agents.set(0, new Divider(shares));
  b.game.agents.set(1, new PassingAgent());
  return b;
}
function resolveAll(b: { game: Game }): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
/** Cast it with these targets; the spell on the stack, or null if the cast was refused. */
function cast(b: RealBoard, name: string, generic: number, targets: number[]): GameObject | null {
  const card = b.hand(name, 0);
  addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
  if (generic) addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), generic);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(act).toBeDefined();
  if (!perform(b.game, 0, { ...act!, targets: [targets] })) return null;
  return b.game.objects.get(b.game.stack[b.game.stack.length - 1]!) ?? null;
}
const life = (b: { game: Game }, p: PlayerId): number => player(b.game, p).life;
/** CR 400.7: where the object went (it is a new object there). */
const gone = (b: RealBoard, o: GameObject): boolean => b.game.objects.get(o.supersededBy)?.zone === Zone.GRAVEYARD;

describe("divided-damage: Forked Bolt", () => {
  it("1 to a creature and 1 to a player, as announced; the creature dies", () => {
    const b = board([1, 1]);
    const elves = b.play("Llanowar Elves", 1);
    const before = life(b, 1);
    const spell = cast(b, "Forked Bolt", 0, [elves.id, playerTarget(1)])!;
    expect(spell.dividedAmounts).toEqual([[1, 1]]);
    resolveAll(b);
    expect(gone(b, elves)).toBe(true);
    expect(life(b, 1)).toBe(before - 1);
    expect(IMPLEMENTED_DUMMIES.has("divided-damage")).toBe(true);
  });

  it("all 2 to one target", () => {
    const b = board();
    const before = life(b, 1);
    const spell = cast(b, "Forked Bolt", 0, [playerTarget(1)])!;
    expect(spell.dividedAmounts).toEqual([[2]]);
    resolveAll(b);
    expect(life(b, 1)).toBe(before - 2);
  });

  it("CR 601.2d: no more than two targets, and not none", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 1);
    const elves = b.play("Llanowar Elves", 1);
    expect(cast(b, "Forked Bolt", 0, [bears.id, elves.id, playerTarget(1)])).toBeNull();
    expect(b.game.stack.length).toBe(0);
  });

  it("an announced division that isn't one (a share of 0) is replaced by the even split", () => {
    const b = board([2, 0]);
    const bears = b.play("Grizzly Bears", 1);
    const before = life(b, 1);
    const spell = cast(b, "Forked Bolt", 0, [bears.id, playerTarget(1)])!;
    expect(spell.dividedAmounts).toEqual([[1, 1]]);
    resolveAll(b);
    expect(bears.damage).toBe(1);
    expect(life(b, 1)).toBe(before - 1);
  });

  it("CR 707.10: a copy keeps the division", () => {
    const b = board([1, 1]);
    const elves = b.play("Llanowar Elves", 1);
    const spell = cast(b, "Forked Bolt", 0, [elves.id, playerTarget(1)])!;
    const copy = copySpell(b.game, spell, { controller: 0 })!;
    expect(copy.dividedAmounts).toEqual([[1, 1]]);
  });
});

describe("divided-damage: Arc Lightning", () => {
  it("CR 608.2b: a target gone before resolution isn't dealt its share, and it isn't moved to another", () => {
    const b = board([2, 1]);
    const bears = b.play("Grizzly Bears", 1);
    const hill = b.play("Hill Giant", 1);
    const before = life(b, 1);
    const spell = cast(b, "Arc Lightning", 2, [bears.id, hill.id])!;
    expect(spell.dividedAmounts).toEqual([[2, 1]]);
    moveObject(b.game, bears, Zone.HAND);
    resolveAll(b);
    expect(hill.damage).toBe(1);
    expect(life(b, 1)).toBe(before);
  });

  it("three targets, 1 each", () => {
    const b = board([1, 1, 1]);
    const elves = b.play("Llanowar Elves", 1);
    const birds = b.play("Birds of Paradise", 1);
    const before = life(b, 1);
    cast(b, "Arc Lightning", 2, [elves.id, birds.id, playerTarget(1)]);
    resolveAll(b);
    expect(gone(b, elves)).toBe(true);
    expect(gone(b, birds)).toBe(true);
    expect(life(b, 1)).toBe(before - 1);
  });

  it("the simple AI finishes what it can and sends the rest at the opponent", () => {
    const b = board();
    b.game.agents.set(0, new SimpleAgent());
    const bears = b.play("Grizzly Bears", 1);
    const before = life(b, 1);
    const card = b.hand("Arc Lightning", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 2);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
    expect(perform(b.game, 0, act)).toBe(true);
    const spell = b.game.objects.get(b.game.stack[0]!)!;
    expect(spell.targets).toEqual([[bears.id, playerTarget(1)]]);
    expect(spell.dividedAmounts).toEqual([[2, 1]]);
    resolveAll(b);
    expect(gone(b, bears)).toBe(true);
    expect(life(b, 1)).toBe(before - 1);
  });
});

describe("divided-damage: Electrolyze", () => {
  it("1 damage each to two creatures, then its controller draws a card", () => {
    const b = new ExtraBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    b.game.agents.set(0, new Divider([1, 1]));
    b.game.agents.set(1, new PassingAgent());
    const elves = b.play("Llanowar Elves", 1);
    const birds = b.play("Birds of Paradise", 1);
    createObject(b.game, extraCard("Grizzly Bears"), 0, Zone.LIBRARY);
    const card = b.hand("Electrolyze", 0);
    const p0 = player(b.game, 0);
    expect(p0.hand).toEqual([card.id]);
    addMana(p0.manaPool, manaKind(Color.RED), 1);
    addMana(p0.manaPool, manaKind(Color.BLUE), 1);
    addMana(p0.manaPool, manaKind(Color.NONE), 1);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
    expect(perform(b.game, 0, { ...act, targets: [[elves.id, birds.id]] })).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    expect(b.game.objects.get(elves.supersededBy)?.zone).toBe(Zone.GRAVEYARD);
    expect(b.game.objects.get(birds.supersededBy)?.zone).toBe(Zone.GRAVEYARD);
    expect(p0.hand.length).toBe(1);
  });
});

describe("divided-damage: zero targets (CR 107.1c, 115.6)", () => {
  function extra(): ExtraBoard {
    const b = new ExtraBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    return b;
  }
  function castWith(b: ExtraBoard, name: string, red: number, generic: number, targets: number[], xValue = 0): boolean {
    const card = b.hand(name, 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), red);
    if (generic) addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), generic);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
    expect(act).toBeDefined();
    return perform(b.game, 0, { ...act!, xValue, targets: [targets] });
  }

  it("Pyrokinesis with no creature to target is cast with no targets, and resolves", () => {
    const b = extra();
    expect(castWith(b, "Pyrokinesis", 2, 4, [])).toBe(true);
    const spell = b.game.objects.get(b.game.stack[0]!)!;
    expect(spell.targets).toEqual([[]]);
    expect(spell.dividedAmounts).toEqual([[]]);
    resolveTop(b.game);
    expect(b.game.objects.get(spell.supersededBy)?.zone).toBe(Zone.GRAVEYARD);
  });

  it("Rolling Thunder with X = 0: no targets; with X = 2, no more than two", () => {
    const b = extra();
    const bears = b.play("Grizzly Bears", 1);
    expect(castWith(b, "Rolling Thunder", 2, 0, [bears.id], 0)).toBe(false);
    expect(castWith(b, "Rolling Thunder", 0, 0, [], 0)).toBe(true);
    resolveAll(b);
    expect(castWith(b, "Rolling Thunder", 2, 2, [bears.id, playerTarget(1), playerTarget(0)], 2)).toBe(false);
    const before = life(b, 1);
    expect(castWith(b, "Rolling Thunder", 0, 0, [bears.id, playerTarget(1)], 2)).toBe(true);
    resolveAll(b);
    expect(bears.damage).toBe(1);
    expect(life(b, 1)).toBe(before - 1);
  });
});

describe("divided-damage: wordings", () => {
  it("reads the most-played wordings, and not the others", () => {
    for (const text of [
      "this deals X damage divided as you choose among any number of target creatures.",
      "this deals 4 damage divided as you choose among any number of target creatures.",
      "this deals 2 damage divided as you choose among one or two targets.",
      "this deals 3 damage divided as you choose among one, two, or three targets.",
      "this deals X plus 1 damage divided as you choose among any number of targets.",
      "this deals X damage divided as you choose among any number of target creatures, where X is the number of creatures on the battlefield as you cast this spell.",
    ]) {
      expect(dividedDamageOf(text), text).not.toBeNull();
      expect(understoodWording("divided-damage", text), text).toBe(true);
    }
    for (const text of [
      "this deals 8 damage divided as you choose among X target creatures and/or planeswalkers.",
      "this deals X damage divided as you choose among any number of target creatures, where X is the greatest amount of damage dealt by a source to a permanent or player this turn.",
    ]) {
      expect(dividedDamageOf(text), text).toBeNull();
      expect(understoodWording("divided-damage", text), text).toBe(false);
    }
  });

  it("an unread wording keeps its ability inactive", () => {
    const unread = {
      $: "Ability", kind: 3, text: "x",
      effects: [{ $: "Effect", kind: 998, rule: "divided-damage", text: "this deals 8 damage divided as you choose among X target creatures and/or planeswalkers." }],
    } as unknown as Ability;
    const read = {
      $: "Ability", kind: 3, text: "y",
      effects: [{ $: "Effect", kind: 998, rule: "divided-damage", text: "this deals 2 damage divided as you choose among one or two targets." }],
    } as unknown as Ability;
    expect(isInactive(unread)).toBe(true);
    expect(isInactive(read)).toBe(false);
  });
});

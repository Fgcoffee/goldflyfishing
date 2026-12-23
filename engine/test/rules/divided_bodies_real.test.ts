// Divided damage and "damage to each of N targets" in bodies of triggered and
// activated abilities, on real cards (engine/status/body_kinds.json signs
// these wordings off). CR 603.3d, 601.2d: a triggered ability's targets and
// division are announced as it goes on the stack, by its controller (the
// agent's chooseDivision); an activated ability's as it is activated (CR
// 602.2b). Each target gets at least 1; an illegal target's share is lost
// (CR 608.2b). The source deals it, also from the graveyard after it was
// sacrificed (CR 113.7a, 608.2h).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player, type Game } from "../../src/kernel/game";
import { addCounters, type GameObject } from "../../src/kernel/gameobject";
import { playerTarget, type ObjectId, type PlayerId } from "../../src/kernel/ids";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { faceAbilities } from "../../src/ir";
import { activeAbilities, isInactive } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { ExtraBoard, extraCard, extraDocument } from "./extra_cards";

/** Picks these targets where offered, and announces this division. */
class Chooser extends PassingAgent {
  divisions: number[] = [];
  constructor(
    private readonly picks: readonly number[],
    private readonly shares: number[] | null,
  ) {
    super();
  }
  override chooseTargets(_g: Game, _p: PlayerId, _s: ObjectId, candidates: readonly (readonly number[])[]): number[][] {
    return candidates.map((group) => this.picks.filter((t) => group.includes(t)));
  }
  chooseDivision(_g: Game, _p: PlayerId, _s: number, amount: number, _targets: readonly number[]): number[] | null {
    this.divisions.push(amount);
    return this.shares;
  }
}

function board(picks: number[] = [], shares: number[] | null = null): { b: ExtraBoard; agent: Chooser } {
  const b = new ExtraBoard();
  b.game.activePlayer = 0;
  b.game.priorityPlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  const agent = new Chooser(picks, shares);
  b.game.agents.set(0, agent);
  b.game.agents.set(1, new PassingAgent());
  return { b, agent };
}
const choose = (b: ExtraBoard, picks: number[], shares: number[] | null): Chooser => {
  const agent = new Chooser(picks, shares);
  b.game.agents.set(0, agent);
  return agent;
};
function resolveAll(b: { game: Game }): void {
  settle(b.game);
  for (let i = 0; i < 20 && b.game.stack.length > 0; i += 1) {
    resolveTop(b.game);
    settle(b.game);
  }
}
/** Onto the battlefield from hand, with its "enters" event. */
const enter = (b: ExtraBoard, name: string, owner = 0): GameObject =>
  moveObject(b.game, createObject(b.game, extraCard(name), owner, Zone.HAND), Zone.BATTLEFIELD);
const life = (b: ExtraBoard, p: PlayerId): number => player(b.game, p).life;
const latest = (b: ExtraBoard, o: GameObject): GameObject => {
  let obj = o;
  while (obj.supersededBy && b.game.objects.get(obj.supersededBy)) obj = b.game.objects.get(obj.supersededBy)!;
  return obj;
};
const dead = (b: ExtraBoard, o: GameObject): boolean => latest(b, o).zone === Zone.GRAVEYARD;
const damage = (b: ExtraBoard, o: GameObject): number => latest(b, o).damage;
/** The top of the stack after triggers are put on it. */
const top = (b: ExtraBoard): GameObject => b.game.objects.get(b.game.stack[b.game.stack.length - 1]!)!;
/** The index the game gives the ability whose text matches (inactive abilities are left out). */
const abilityIndex = (name: string, words: RegExp): number =>
  activeAbilities(faceAbilities(extraDocument(name).faces[0]!)).findIndex((a) => words.test(String(a.text ?? "")));
function activate(b: ExtraBoard, source: GameObject, targets: number[][], xValue = 0, pick: (i: number) => boolean = (i) => i === 0): boolean {
  const acts = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === source.id);
  const act = acts.find((a) => pick(a.abilityIndex));
  expect(act).toBeDefined();
  return perform(b.game, 0, { ...act!, targets, xValue });
}

describe("divided damage in a triggered ability: Inferno Titan", () => {
  it("enters: 3 divided 2/1 as announced when the trigger goes on the stack", () => {
    const { b, agent } = board();
    const bears = b.play("Grizzly Bears", 1);
    const elves = b.play("Llanowar Elves", 1);
    choose(b, [bears.id, playerTarget(1)], [2, 1]);
    const before = life(b, 1);
    enter(b, "Inferno Titan", 0);
    settle(b.game);
    const trigger = top(b);
    expect(trigger.targets).toEqual([[bears.id, playerTarget(1)]]);
    expect(trigger.dividedAmounts).toEqual([[2, 1]]);
    resolveAll(b);
    expect(dead(b, bears)).toBe(true);
    expect(dead(b, elves)).toBe(false);
    expect(life(b, 1)).toBe(before - 1);
    expect(agent.divisions).toEqual([]); // the board's first agent wasn't asked
  });

  it("the agent is asked with the whole amount; a bad answer falls back to an even split", () => {
    const { b } = board();
    const bears = b.play("Grizzly Bears", 1);
    const agent = choose(b, [bears.id, playerTarget(1)], [3, 0]);
    enter(b, "Inferno Titan", 0);
    settle(b.game);
    expect(agent.divisions).toEqual([3]);
    expect(top(b).dividedAmounts).toEqual([[2, 1]]);
  });

  it("CR 608.2b: a target gone before resolution loses its share; the rest is dealt as announced", () => {
    const { b } = board();
    const bears = b.play("Grizzly Bears", 1);
    choose(b, [bears.id, playerTarget(1)], [2, 1]);
    const before = life(b, 1);
    enter(b, "Inferno Titan", 0);
    settle(b.game);
    moveObject(b.game, bears, Zone.HAND);
    resolveAll(b);
    expect(life(b, 1)).toBe(before - 1);
  });

  it("no target chosen when none is legal: removed (CR 603.3d), nothing dealt", () => {
    const { b } = board();
    choose(b, [], null);
    const before = life(b, 1);
    enter(b, "Inferno Titan", 0);
    resolveAll(b);
    expect(life(b, 1)).toBe(before);
  });
});

describe("any number of targets: Bogardan Hellkite, Dragonlord Atarka", () => {
  it("Bogardan Hellkite: 5 divided among a creature, a player and a planeswalker-free board", () => {
    const { b } = board();
    const bears = b.play("Grizzly Bears", 1);
    choose(b, [bears.id, playerTarget(1)], [2, 3]);
    const before = life(b, 1);
    enter(b, "Bogardan Hellkite", 0);
    resolveAll(b);
    expect(dead(b, bears)).toBe(true);
    expect(life(b, 1)).toBe(before - 3);
  });

  it("Dragonlord Atarka: only creatures and planeswalkers your opponents control", () => {
    const { b } = board();
    const mine = b.play("Grizzly Bears", 0);
    const theirs = b.play("Grizzly Bears", 1);
    choose(b, [mine.id, theirs.id, playerTarget(1)], null);
    enter(b, "Dragonlord Atarka", 0);
    settle(b.game);
    expect(top(b).targets).toEqual([[theirs.id]]);
    expect(top(b).dividedAmounts).toEqual([[5]]);
    resolveAll(b);
    expect(dead(b, theirs)).toBe(true);
    expect(dead(b, mine)).toBe(false);
  });

  it("Ureni: X is the number of lands you control, counted as it goes on the stack", () => {
    const { b } = board();
    for (let i = 0; i < 3; i++) b.play("Mountain", 0);
    const t1 = b.play("Grizzly Bears", 1);
    const t2 = b.play("Llanowar Elves", 1);
    choose(b, [t1.id, t2.id], [2, 1]);
    enter(b, "Ureni, the Song Unending", 0);
    settle(b.game);
    expect(top(b).dividedAmounts).toEqual([[2, 1]]);
    resolveAll(b);
    expect(dead(b, t1)).toBe(true);
    expect(dead(b, t2)).toBe(true);
  });
});

describe("dies trigger: Gang of Devils", () => {
  it("deals 3 divided from the graveyard", () => {
    const { b } = board();
    const devils = b.play("Gang of Devils", 0);
    const bears = b.play("Grizzly Bears", 1);
    choose(b, [bears.id, playerTarget(1)], [2, 1]);
    const before = life(b, 1);
    moveObject(b.game, devils, Zone.GRAVEYARD);
    resolveAll(b);
    expect(dead(b, bears)).toBe(true);
    expect(life(b, 1)).toBe(before - 1);
  });
});

describe("divided damage in an activated ability", () => {
  it("Mogg Mob: 'Sacrifice this creature: It deals 3 damage divided ...' - 1 to each of three", () => {
    const { b } = board();
    const mob = b.play("Mogg Mob", 0);
    const e1 = b.play("Llanowar Elves", 1);
    const e2 = b.play("Llanowar Elves", 1);
    choose(b, [], [1, 1, 1]);
    const before = life(b, 1);
    expect(activate(b, mob, [[e1.id, e2.id, playerTarget(1)]])).toBe(true);
    expect(top(b).dividedAmounts).toEqual([[1, 1, 1]]);
    resolveAll(b);
    expect(dead(b, mob)).toBe(true);
    expect(dead(b, e1)).toBe(true);
    expect(dead(b, e2)).toBe(true);
    expect(life(b, 1)).toBe(before - 1);
  });

  it("Mogg Mob: four targets for 3 damage is refused (CR 601.2d)", () => {
    const { b } = board();
    const mob = b.play("Mogg Mob", 0);
    const es = [b.play("Llanowar Elves", 1), b.play("Llanowar Elves", 1), b.play("Llanowar Elves", 1)];
    choose(b, [], null);
    expect(activate(b, mob, [[...es.map((e) => e.id), playerTarget(1)]])).toBe(false);
  });

  it("Ral, Caller of Storms -2: 3 divided among one, two, or three targets", () => {
    const { b } = board();
    const ral = b.play("Ral, Caller of Storms", 0);
    addCounters(ral, "loyalty", 4);
    const bears = b.play("Grizzly Bears", 1);
    choose(b, [], [2, 1]);
    const before = life(b, 1);
    const minus = abilityIndex("Ral, Caller of Storms", /deals 3 damage/);
    expect(activate(b, ral, [[bears.id, playerTarget(1)]], 0, (i) => i === minus)).toBe(true);
    resolveAll(b);
    expect(dead(b, bears)).toBe(true);
    expect(life(b, 1)).toBe(before - 1);
  });

  it("Lukka -4: X is the greatest power among your creatures as you activate it", () => {
    const { b } = board();
    const lukka = b.play("Lukka, Bound to Ruin", 0);
    addCounters(lukka, "loyalty", 5);
    b.play("Gang of Devils", 0); // power 3
    const t1 = b.play("Grizzly Bears", 1);
    const t2 = b.play("Llanowar Elves", 1);
    choose(b, [], [2, 1]);
    const minus = abilityIndex("Lukka, Bound to Ruin", /divided/);
    expect(activate(b, lukka, [[t1.id, t2.id]], 0, (i) => i === minus)).toBe(true);
    expect(top(b).dividedAmounts).toEqual([[2, 1]]);
    resolveAll(b);
    expect(dead(b, t1)).toBe(true);
    expect(dead(b, t2)).toBe(true);
  });
});

describe("damage to each of N targets in an activated ability", () => {
  it("Chandra, the Firebrand -6: 6 to each of up to six targets", () => {
    const { b } = board();
    const chandra = b.play("Chandra, the Firebrand", 0);
    addCounters(chandra, "loyalty", 6);
    const bears = b.play("Grizzly Bears", 1);
    choose(b, [], null);
    const before = life(b, 1);
    const minus = abilityIndex("Chandra, the Firebrand", /each of up to six/);
    expect(activate(b, chandra, [[bears.id, playerTarget(1)]], 0, (i) => i === minus)).toBe(true);
    resolveAll(b);
    expect(dead(b, bears)).toBe(true);
    expect(life(b, 1)).toBe(before - 6);
  });

  it("Jeska -X: X to each of up to three targets", () => {
    const { b } = board();
    const jeska = b.play("Jeska, Thrice Reborn", 0);
    addCounters(jeska, "loyalty", 5);
    const bears = b.play("Grizzly Bears", 1);
    choose(b, [], null);
    const before = life(b, 1);
    const minus = abilityIndex("Jeska, Thrice Reborn", /each of up to three/);
    expect(activate(b, jeska, [[bears.id, playerTarget(1)]], 2, (i) => i === minus)).toBe(true);
    resolveAll(b);
    expect(dead(b, bears)).toBe(true);
    expect(life(b, 1)).toBe(before - 2);
  });
});

describe("refused body wordings stay off", () => {
  it("Orca, Siege Demon: 'damage equal to its power' (its last known power, CR 608.2h) isn't signed off", () => {
    const abilities = extraDocument("Orca, Siege Demon").faces[0]!.abilities;
    const dies = abilities.find((a) => /divided/.test(String(a.text ?? "")))!;
    expect(isInactive(dies as never)).toBe(true);
  });
  it("the signed-off bodies are active", () => {
    for (const name of ["Inferno Titan", "Gang of Devils", "Mogg Mob", "Bogardan Hellkite", "Dragonlord Atarka"]) {
      const ab = extraDocument(name).faces[0]!.abilities.find((a) => /divided/.test(String(a.text ?? "")))!;
      expect(isInactive(ab as never), name).toBe(false);
    }
  });
});


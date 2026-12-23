// List C trigger conditions, on real cards (engine/test/fixtures/triggers_c_real):
// compound triggers (CR 603.2: one ability, two trigger events, either of
// which triggers it), "whenever you expend N" (CR 700.14), and ordinal halves.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { TriggerCondition } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { EventKind, event } from "../../src/kernel/events";
import { draw } from "../../src/rules/cr100_game_concepts/actions";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { conditionMet } from "../../src/rules/cr600_spells_and_abilities/triggers";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { addCounters } from "../../src/rules/cr100_game_concepts/actions";
import { ExtraBoard, extraCard, extraDocument } from "./extra_cards";

function board(): ExtraBoard {
  const b = new ExtraBoard();
  b.game.turn = 1; // saddled "this turn" needs a turn number (CR 702.171b)
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}
function now(game: Game, o: GameObject): GameObject {
  while (o.supersededBy && game.objects.has(o.supersededBy)) o = game.objects.get(o.supersededBy)!;
  return o;
}
function cast(b: ExtraBoard, p: number, card: GameObject): GameObject {
  const act = legalActions(b.game, p).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(act).toBeDefined();
  expect(perform(b.game, p, act!)).toBe(true);
  settle(b.game);
  return now(b.game, card);
}
function resolveAll(b: ExtraBoard): void {
  settle(b.game);
  for (let i = 0; i < 20 && b.game.stack.length > 0; i += 1) {
    resolveTop(b.game);
    settle(b.game);
  }
}
/** The abilities on the stack whose source is `source`. */
function triggersFrom(b: ExtraBoard, source: GameObject): number {
  return b.game.stack.filter((id) => b.game.objects.get(id)?.source === source.id).length;
}
function counters(o: GameObject, kind: string): number {
  return (o.counters as Map<string, number> | undefined)?.get?.(kind) ?? 0;
}

describe("whenever you expend N (CR 700.14)", () => {
  it("Junkblade Bruiser: the spell that takes the turn's total to 4 triggers it, once", () => {
    const b = board();
    const bruiser = b.play("Junkblade Bruiser", 0);
    for (let i = 0; i < 6; i += 1) b.play("Forest", 0);
    const power = () => b.chars(now(b.game, bruiser)).power;
    const before = power();
    cast(b, 0, b.hand("Grizzly Bears", 0)); // 2 spent: no trigger
    expect(triggersFrom(b, bruiser)).toBe(0);
    resolveAll(b);
    cast(b, 0, b.hand("Grizzly Bears", 0)); // 4 spent: expend 4
    expect(triggersFrom(b, bruiser)).toBe(1);
    resolveAll(b);
    expect(power()).toBe((before ?? 0) + 2);
    cast(b, 0, b.hand("Grizzly Bears", 0)); // 6 spent: 4 was already passed
    expect(triggersFrom(b, bruiser)).toBe(0);
  });

  it("an opponent's spending doesn't count for you", () => {
    const b = board();
    const bruiser = b.play("Junkblade Bruiser", 0);
    for (let i = 0; i < 4; i += 1) b.play("Forest", 1);
    b.game.activePlayer = 1;
    cast(b, 1, b.hand("Grizzly Bears", 1));
    resolveAll(b);
    cast(b, 1, b.hand("Grizzly Bears", 1));
    expect(triggersFrom(b, bruiser)).toBe(0);
  });

  it("Hoarder's Overflow: enters, or expend 4 - either half puts a stash counter on it", () => {
    const b = board();
    const overflow = b.play("Hoarder's Overflow", 0);
    for (let i = 0; i < 4; i += 1) b.play("Forest", 0);
    cast(b, 0, b.hand("Grizzly Bears", 0));
    resolveAll(b);
    expect(counters(now(b.game, overflow), "stash")).toBe(0);
    cast(b, 0, b.hand("Grizzly Bears", 0));
    expect(triggersFrom(b, overflow)).toBe(1);
    resolveAll(b);
    expect(counters(now(b.game, overflow), "stash")).toBe(1);
  });

  it("Hoarder's Overflow: its own entering triggers the first half", () => {
    const b = board();
    for (let i = 0; i < 4; i += 1) b.play("Mountain", 0);
    const overflow = cast(b, 0, b.hand("Hoarder's Overflow", 0)); // {1}{R}{R}: 3 spent, no expend 4
    resolveAll(b);
    expect(now(b.game, overflow).zone).toBe(Zone.BATTLEFIELD);
    expect(counters(now(b.game, overflow), "stash")).toBe(1);
  });
});

describe("compound: \"when this enters and whenever it ...\"", () => {
  function attackWith(b: ExtraBoard, attacker: GameObject): void {
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[attacker.id, 1]]) }));
    declareAttackers(b.game);
    settle(b.game);
  }

  it("Autarch Mammoth attacks while saddled: an Elephant", () => {
    const b = board();
    const mammoth = b.play("Autarch Mammoth", 0);
    mammoth.saddledTurn = b.game.turn;
    attackWith(b, mammoth);
    expect(triggersFrom(b, mammoth)).toBe(1);
    resolveAll(b);
    const elephants = [...b.game.objects.values()].filter((o) => o.zone === Zone.BATTLEFIELD && o.controller === 0 && b.chars(o).name !== "Autarch Mammoth" && b.chars(o).power === 3);
    expect(elephants).toHaveLength(1);
  });

  it("Autarch Mammoth attacks unsaddled: nothing", () => {
    const b = board();
    const mammoth = b.play("Autarch Mammoth", 0);
    attackWith(b, mammoth);
    expect(triggersFrom(b, mammoth)).toBe(0);
  });

  it("another creature attacking while saddled doesn't trigger it: \"it\" is this", () => {
    const b = board();
    b.play("Autarch Mammoth", 0);
    const other = b.play("Autarch Mammoth", 0);
    other.saddledTurn = b.game.turn;
    const first = [...b.game.objects.values()].find((o) => o.zone === Zone.BATTLEFIELD && o.id !== other.id)!;
    attackWith(b, other);
    expect(triggersFrom(b, first)).toBe(0);
    expect(triggersFrom(b, other)).toBe(1);
  });

  it("Ivora: \"it deals combat damage to a player\" is Ivora, not any creature", () => {
    const b = board();
    const ivora = b.play("Ivora, Insatiable Heir", 0);
    const bears = b.play("Grizzly Bears", 0);
    const trigger = extraDocument("Ivora, Insatiable Heir").faces[0]!.abilities!.find((a) => (a.text ?? "").startsWith("When this enters"))!.trigger!;
    const hit = (source: GameObject) => event(EventKind.COMBAT_DAMAGE_DEALT, { source: source.id, player: 1, amount: 2 });
    expect(conditionMet(b.game, ivora, trigger, hit(ivora))).toBe(true);
    expect(conditionMet(b.game, ivora, trigger, hit(bears))).toBe(false);
  });
});

describe("compound with an ordinal half: Mindless Conscription", () => {
  it("\"whenever you draw your third card each turn\": the third draw, not the second or fourth", () => {
    const b = board();
    const card = b.play("Mindless Conscription", 0);
    for (let i = 0; i < 6; i += 1) createObject(b.game, extraCard("Forest"), 0, Zone.LIBRARY);
    const trigger = extraDocument("Mindless Conscription").faces[0]!.abilities!.find((a) => (a.text ?? "").startsWith("When this"))!.trigger!;
    const results: boolean[] = [];
    for (let i = 0; i < 4; i += 1) {
      draw(b.game, 0, 1);
      results.push(conditionMet(b.game, card, trigger, event(EventKind.DREW_CARD, { player: 0, amount: 1 })));
    }
    expect(results).toEqual([false, false, true, false]);
    // An opponent's third draw isn't yours.
    for (let i = 0; i < 6; i += 1) createObject(b.game, extraCard("Forest"), 1, Zone.LIBRARY);
    draw(b.game, 1, 3);
    expect(conditionMet(b.game, card, trigger, event(EventKind.DREW_CARD, { player: 1, amount: 1 }))).toBe(false);
  });
});

describe("intervening \"if you control ...\" conditions (CR 603.4)", () => {
  function enter(b: ExtraBoard, name: string, controller = 0): GameObject {
    return moveObject(b.game, b.hand(name, controller), Zone.BATTLEFIELD);
  }
  function triggerOf(name: string): TriggerCondition {
    return extraDocument(name).faces[0]!.abilities!.find((a) => (a.text ?? "").includes(", if you control"))!.trigger!;
  }

  it("Field of the Dead: seven lands with different names, a Zombie; checked again on resolution", () => {
    const b = board();
    const field = b.play("Field of the Dead", 0);
    for (const land of ["Forest", "Island", "Mountain", "Plains", "Swamp"]) b.play(land, 0);
    enter(b, "Forest", 0); // six names: no trigger
    settle(b.game);
    expect(triggersFrom(b, field)).toBe(0);
    enter(b, "Path of Ancestry", 0); // seven
    settle(b.game);
    expect(triggersFrom(b, field)).toBe(1);
    resolveAll(b);
    const zombies = () => [...b.game.objects.values()].filter((o) => o.zone === Zone.BATTLEFIELD && b.chars(o).typeLine.subtypes.includes("Zombie")).length;
    expect(zombies()).toBe(1);
  });

  it("Field of the Dead: lands that share names don't count twice", () => {
    const b = board();
    const field = b.play("Field of the Dead", 0);
    for (let i = 0; i < 8; i += 1) b.play("Forest", 0);
    enter(b, "Island", 0);
    settle(b.game);
    expect(triggersFrom(b, field)).toBe(0);
  });

  it("Field of the Dead: an opponent's lands aren't yours", () => {
    const b = board();
    const field = b.play("Field of the Dead", 0);
    for (const land of ["Forest", "Island", "Mountain", "Plains", "Swamp"]) b.play(land, 1);
    enter(b, "Path of Ancestry", 0);
    settle(b.game);
    expect(triggersFrom(b, field)).toBe(0);
  });

  it("Contortionist Troupe: three creatures with different powers, not three of the same power", () => {
    const b = board();
    const troupe = b.play("Contortionist Troupe", 0); // 0/0 that enters with counters; here bare
    const trigger = triggerOf("Contortionist Troupe");
    const endStep = event(EventKind.END_STEP, { player: 0 });
    b.play("Grizzly Bears", 0);
    b.play("Grizzly Bears", 0);
    b.play("Grizzly Bears", 0); // powers 2, 2, 2 and the Troupe's
    const powers = () => new Set([...b.game.objects.values()].filter((o) => o.zone === Zone.BATTLEFIELD && o.controller === 0).map((o) => b.chars(o).power)).size;
    expect(conditionMet(b.game, troupe, trigger, endStep)).toBe(powers() >= 3);
    const bears = b.play("Grizzly Bears", 0);
    addCounters(b.game, bears, "+1/+1", 1); // a 3
    const other = b.play("Grizzly Bears", 0);
    addCounters(b.game, other, "+1/+1", 2); // a 4
    expect(powers()).toBeGreaterThanOrEqual(3);
    expect(conditionMet(b.game, troupe, trigger, endStep)).toBe(true);
  });

  it("Littjara Kinseekers: three creatures sharing a type; a changeling shares every type", () => {
    const b = board();
    const seekers = b.play("Littjara Kinseekers", 0); // Shapeshifter with changeling
    const trigger = triggerOf("Littjara Kinseekers");
    const entered = event(EventKind.ENTERS_BATTLEFIELD, { objectId: seekers.id, player: 0 });
    b.play("Grizzly Bears", 0); // a Bear
    expect(conditionMet(b.game, seekers, trigger, entered)).toBe(false);
    b.play("Grizzly Bears", 0); // two Bears and a changeling: three share Bear
    expect(conditionMet(b.game, seekers, trigger, entered)).toBe(true);
  });

  it("Littjara Kinseekers: creatures of different types don't share one", () => {
    const b = board();
    const seekers = b.play("Littjara Kinseekers", 0);
    const trigger = triggerOf("Littjara Kinseekers");
    const entered = event(EventKind.ENTERS_BATTLEFIELD, { objectId: seekers.id, player: 0 });
    b.play("Grizzly Bears", 0);
    b.play("Llanowar Elves", 0);
    // Bear + changeling = 2, Elf Druid + changeling = 2: no type is shared by three.
    expect(conditionMet(b.game, seekers, trigger, entered)).toBe(false);
  });

  it("Baird: a creature with power above its base power - a +1/+1 counter makes one", () => {
    const b = board();
    const baird = b.play("Baird, Argivian Recruiter", 0);
    const trigger = triggerOf("Baird, Argivian Recruiter");
    const endStep = event(EventKind.END_STEP, { player: 0 });
    const bears = b.play("Grizzly Bears", 0);
    expect(conditionMet(b.game, baird, trigger, endStep)).toBe(false);
    addCounters(b.game, bears, "+1/+1", 1);
    expect(conditionMet(b.game, baird, trigger, endStep)).toBe(true);
  });

  it("Baird: an opponent's pumped creature isn't yours", () => {
    const b = board();
    const baird = b.play("Baird, Argivian Recruiter", 0);
    const trigger = triggerOf("Baird, Argivian Recruiter");
    const bears = b.play("Grizzly Bears", 1);
    addCounters(b.game, bears, "+1/+1", 1);
    expect(conditionMet(b.game, baird, trigger, event(EventKind.END_STEP, { player: 0 }))).toBe(false);
  });
});

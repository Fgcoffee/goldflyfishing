// List C trigger conditions, on real cards (engine/test/fixtures/triggers_c_real):
// compound triggers (CR 603.2: one ability, two trigger events, either of
// which triggers it), "whenever you expend N" (CR 700.14), and ordinal halves.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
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

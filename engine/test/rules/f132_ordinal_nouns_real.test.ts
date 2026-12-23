// F132: an ordinal that names what it counts - "their first noncreature spell
// each turn", "your second noncreature spell in a turn", "when this creature
// attacks for the first time each turn" - fires on the nth event *about such
// a thing* that player made this turn (CR 603.2), each judged as it was when
// it happened. A spell that has resolved since still counted, spells cast
// before the permanent arrived count too, and a copy put on the stack was
// never cast (CR 707.10).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { faceAbilities } from "../../src/ir";
import { event, EventKind } from "../../src/kernel/events";
import { createObject, player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import type { ObjectId, PlayerId } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, settle } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers, type Defender } from "../../src/rules/cr500_turn_structure/combat";
import { castSpell } from "../../src/rules/cr600_spells_and_abilities/casting";
import { conditionMet } from "../../src/rules/cr600_spells_and_abilities/triggers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { ExtraBoard, extraCard, extraDocument } from "./extra_cards";

/** A board in `active`'s precombat main phase, every library stocked so drawing never loses. */
function board(active: PlayerId = 0): ExtraBoard {
  const b = new ExtraBoard();
  const g = b.game;
  g.activePlayer = active;
  g.priorityPlayer = active;
  g.phase = Phase.PRECOMBAT_MAIN;
  g.step = Step.MAIN;
  for (const p of [0, 1] as PlayerId[]) for (let i = 0; i < 10; i++) createObject(g, extraCard("Grizzly Bears"), p, Zone.LIBRARY);
  return b;
}

/** `p` casts `name` from their hand (with mana to spare); triggers go on the stack. Returns the spell. */
function cast(b: ExtraBoard, name: string, p: PlayerId = 0): GameObject {
  const g = b.game;
  const card = b.hand(name, p);
  g.priorityPlayer = p;
  for (const color of [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN]) addMana(player(g, p).manaPool, manaKind(color), 4);
  const action = legalActions(g, p).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(action, `${name} can be cast`).toBeDefined();
  const spell = castSpell(g, p, action!);
  settle(g);
  return spell;
}

/** Resolve everything on the stack. */
function resolveAll(b: ExtraBoard): void {
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}

/** A card's ordinal cast trigger, asked of a spell just cast, as the engine asks it (its effect may be unread). */
function askedOf(b: ExtraBoard, source: GameObject, name: string): (spell: GameObject) => boolean {
  const ability = faceAbilities(extraDocument(name).faces[0]!).find((a) => a.trigger != null && Number(a.trigger.ordinal ?? 0) > 0)!;
  expect(ability, `${name} has an ordinal trigger`).toBeDefined();
  return (spell) => conditionMet(b.game, source, ability.trigger!, event(EventKind.CAST_SPELL, { objectId: spell.id, player: spell.controller }));
}

const triggersOn = (b: ExtraBoard, obj: GameObject): number => b.game.stack.filter((id) => b.game.objects.get(id)?.source === obj.id).length;

describe("F132: a noun-plus-ordinal cast trigger counts only spells of that kind (CR 603.2)", () => {
  it("Shadow in the Warp: the opponent's creature spell doesn't use up their first noncreature spell", () => {
    const b = board(1);
    const shadow = b.play("Shadow in the Warp", 0);
    cast(b, "Grizzly Bears", 1);
    expect(triggersOn(b, shadow)).toBe(0);
    resolveAll(b);
    cast(b, "Opt", 1);
    expect(triggersOn(b, shadow)).toBe(1);
    resolveAll(b);
    cast(b, "Divination", 1);
    expect(triggersOn(b, shadow)).toBe(0);
  });

  it("Valeria Richards: a noncreature spell resolved earlier, before she arrived, was still the first", () => {
    const b = board(0);
    cast(b, "Mind Stone", 0);
    resolveAll(b);
    const valeria = b.play("Valeria Richards, Precocious", 0);
    cast(b, "Opt", 0);
    expect(triggersOn(b, valeria)).toBe(0);
  });

  it("Valeria Richards: creature spells before and between don't count", () => {
    const b = board(0);
    const valeria = b.play("Valeria Richards, Precocious", 0);
    cast(b, "Grizzly Bears", 0);
    resolveAll(b);
    cast(b, "Watchwolf", 0);
    expect(triggersOn(b, valeria)).toBe(0);
    resolveAll(b);
    cast(b, "Opt", 0);
    expect(triggersOn(b, valeria)).toBe(1);
  });

  // Sapphire Collector's own trigger is still switched off ("This ability
  // triggers only once" is unread), and prowess triggers on every
  // noncreature spell: its condition is asked directly, as the engine asks it.
  it("Sapphire Collector: the second noncreature spell, however many creature spells came first", () => {
    const b = board(0);
    const asked = askedOf(b, b.play("Sapphire Collector", 0), "Sapphire Collector");
    expect(asked(cast(b, "Grizzly Bears", 0))).toBe(false);
    expect(asked(cast(b, "Opt", 0))).toBe(false);
    resolveAll(b);
    expect(asked(cast(b, "Watchwolf", 0))).toBe(false);
    resolveAll(b);
    expect(asked(cast(b, "Divination", 0))).toBe(true);
    resolveAll(b);
    expect(asked(cast(b, "Mind Stone", 0))).toBe(false);
  });

  it("Sapphire Collector: Double Vision's copy was never cast (CR 707.10) and isn't the second", () => {
    const b = board(0);
    const vision = b.play("Double Vision", 0);
    const asked = askedOf(b, b.play("Sapphire Collector", 0), "Sapphire Collector");
    cast(b, "Opt", 0);
    expect(triggersOn(b, vision)).toBe(1);
    resolveAll(b); // Double Vision copies Opt; both resolve
    expect(asked(cast(b, "Mind Stone", 0))).toBe(true);
  });

  it("Zenith Chronicler: each player's first multicolored spell, judged per caster", () => {
    const b = board(0);
    const chronicler = b.play("Zenith Chronicler", 0);
    cast(b, "Grizzly Bears", 0);
    expect(triggersOn(b, chronicler)).toBe(0);
    resolveAll(b);
    cast(b, "Watchwolf", 0);
    expect(triggersOn(b, chronicler)).toBe(1);
    resolveAll(b);
    cast(b, "Watchwolf", 0);
    expect(triggersOn(b, chronicler)).toBe(0);
    resolveAll(b);
    b.game.activePlayer = 1;
    b.game.priorityPlayer = 1;
    cast(b, "Watchwolf", 1);
    expect(triggersOn(b, chronicler)).toBe(1);
  });

  it("Esper Sentinel's condition (its effect is still unread): the opponent's first noncreature spell, after a creature spell", () => {
    const b = board(1);
    const asked = askedOf(b, b.play("Esper Sentinel", 0), "Esper Sentinel");
    const bears = cast(b, "Grizzly Bears", 1);
    expect(asked(bears)).toBe(false);
    resolveAll(b);
    const opt = cast(b, "Opt", 1);
    expect(asked(opt)).toBe(true);
    resolveAll(b);
    expect(asked(cast(b, "Divination", 1))).toBe(false);
  });
});

/** Player 0 declares `attackers` at player 1; the attack triggers resolve; returns how many. */
function attack(b: ExtraBoard, attackers: GameObject[]): number {
  const g = b.game;
  g.activePlayer = 0;
  g.phase = Phase.COMBAT;
  g.step = Step.DECLARE_ATTACKERS;
  const pairs = attackers.map((a): [ObjectId, Defender] => [a.id, 1 as PlayerId]);
  for (const [id] of pairs) g.objects.get(id)!.tapped = false;
  g.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map(pairs) }));
  declareAttackers(g);
  settle(g);
  let resolved = 0;
  while (g.stack.length > 0) {
    resolveTop(g);
    settle(g);
    resolved += 1;
  }
  return resolved;
}

describe("F132: \"this creature attacks for the first time each turn\" counts its own attacks (CR 603.2)", () => {
  it("Aurelia: another creature declared alongside doesn't use up her first attack; her second combat's attack isn't the first", () => {
    const b = board(0);
    const bears = b.play("Grizzly Bears", 0);
    const aurelia = b.play("Aurelia, the Warleader", 0);
    expect(bears.id).toBeLessThan(aurelia.id); // the bears' ATTACKS event comes first
    expect(attack(b, [bears, aurelia])).toBe(1);
    expect(attack(b, [bears, aurelia])).toBe(0);
  });
});

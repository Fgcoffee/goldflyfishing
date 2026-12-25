// List C trigger conditions, on real cards (engine/test/fixtures/triggers_c_real):
// compound triggers (CR 603.2: one ability, two trigger events, either of
// which triggers it), "whenever you expend N" (CR 700.14), and ordinal halves.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { TriggerCondition } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, type Game } from "../../src/kernel/game";
import { isToken, type GameObject } from "../../src/kernel/gameobject";
import { EventKind, event } from "../../src/kernel/events";
import { draw } from "../../src/rules/cr100_game_concepts/actions";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { DEFAULT_TURN_OPTIONS, turnBasedActions } from "../../src/rules/cr500_turn_structure/turn";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { checkInterveningIf, conditionMet } from "../../src/rules/cr600_spells_and_abilities/triggers";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { addCounters, attach, dealDamage, destroy, exile, gainLife, loseLife, sacrifice, tap } from "../../src/rules/cr100_game_concepts/actions";
import { createTokens } from "../../src/rules/cr100_game_concepts/tokens";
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
/** Whom each attacking creature attacks (the combat record). */
function attackingOf(game: Game): Map<number, number> {
  return (game.combat as { attacking: Map<number, number> }).attacking;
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

describe("zone-change, haunt, attach and transform triggers", () => {
  it("Soulherder: a creature exiled from the battlefield, not one that dies or a card exiled from a graveyard", () => {
    const b = board();
    const herder = b.play("Soulherder", 0);
    const bears = b.play("Grizzly Bears", 1);
    exile(b.game, bears);
    settle(b.game);
    expect(triggersFrom(b, herder)).toBe(1);
    resolveAll(b);
    destroy(b.game, b.play("Grizzly Bears", 1));
    settle(b.game);
    expect(triggersFrom(b, herder)).toBe(0);
    const card = createObject(b.game, extraCard("Grizzly Bears"), 1, Zone.GRAVEYARD);
    exile(b.game, card);
    settle(b.game);
    expect(triggersFrom(b, herder)).toBe(0);
  });

  it("Dour Port-Mage: other creatures you control leaving without dying - once for the batch; dying doesn't count", () => {
    const b = board();
    const mage = b.play("Dour Port-Mage", 0);
    const a = b.play("Grizzly Bears", 0);
    const c = b.play("Grizzly Bears", 0);
    b.game.eventBatch += 1;
    moveObject(b.game, a, Zone.HAND);
    moveObject(b.game, c, Zone.HAND);
    settle(b.game);
    expect(triggersFrom(b, mage)).toBe(1);
    resolveAll(b);
    destroy(b.game, b.play("Grizzly Bears", 0));
    settle(b.game);
    expect(triggersFrom(b, mage)).toBe(0);
    moveObject(b.game, b.play("Grizzly Bears", 1), Zone.HAND); // not yours
    settle(b.game);
    expect(triggersFrom(b, mage)).toBe(0);
  });

  it("Psychomancer: itself put into a graveyard or exile from the battlefield (looking back), not returned to hand", () => {
    for (const [how, fires] of [["dies", 1], ["exiled", 1], ["bounced", 0]] as const) {
      const b = board();
      const mancer = b.play("Psychomancer", 0);
      if (how === "dies") destroy(b.game, mancer);
      else if (how === "exiled") exile(b.game, mancer);
      else moveObject(b.game, mancer, Zone.HAND);
      settle(b.game);
      expect(b.game.stack.length, how).toBe(fires);
    }
  });

  it("God-Eternal Oketra: dies or is exiled from the battlefield - not bounced", () => {
    const b = board();
    const oketra = b.play("God-Eternal Oketra", 0);
    const trigger = extraDocument("God-Eternal Oketra").faces[0]!.abilities!.find((a) => (a.text ?? "").startsWith("When this dies"))!.trigger!;
    const left = (toZone: Zone) => event(EventKind.LEAVES_BATTLEFIELD, { objectId: oketra.id, player: 0, toZone, data: [oketra.id] });
    expect(conditionMet(b.game, oketra, trigger, left(Zone.GRAVEYARD))).toBe(true);
    expect(conditionMet(b.game, oketra, trigger, left(Zone.EXILE))).toBe(true);
    expect(conditionMet(b.game, oketra, trigger, left(Zone.HAND))).toBe(false);
    expect(conditionMet(b.game, oketra, trigger, left(Zone.LIBRARY))).toBe(false);
  });

  it("Absolver Thrull: from exile, the creature it haunts dying triggers it; another creature dying doesn't", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 1);
    const other = b.play("Grizzly Bears", 1);
    const thrull = createObject(b.game, extraCard("Absolver Thrull"), 0, Zone.EXILE);
    thrull.haunting = bears.id;
    b.game.epoch += 1;
    destroy(b.game, other);
    settle(b.game);
    expect(triggersFrom(b, thrull)).toBe(0);
    destroy(b.game, bears);
    settle(b.game);
    expect(triggersFrom(b, thrull)).toBe(1);
  });

  it("Absolver Thrull: entering the battlefield triggers the first half", () => {
    const b = board();
    const thrull = moveObject(b.game, b.hand("Absolver Thrull", 0), Zone.BATTLEFIELD);
    settle(b.game);
    expect(triggersFrom(b, thrull)).toBe(1);
  });

  it("Enormous Energy Blade: attached to a creature, \"tap that creature\" taps the creature, not the Equipment", () => {
    const b = board();
    const blade = b.play("Enormous Energy Blade", 0);
    const bears = b.play("Grizzly Bears", 0);
    attach(b.game, blade, bears);
    settle(b.game);
    expect(triggersFrom(b, blade)).toBe(1);
    resolveAll(b);
    expect(now(b.game, bears).tapped).toBe(true);
    expect(now(b.game, blade).tapped).toBe(false);
  });

  it("Brood Keeper: an Aura attached to it, not to another creature", () => {
    const b = board();
    const keeper = b.play("Brood Keeper", 0);
    const bears = b.play("Grizzly Bears", 0);
    attach(b.game, b.play("Pacifism", 1), bears);
    settle(b.game);
    expect(triggersFrom(b, keeper)).toBe(0);
    attach(b.game, b.play("Pacifism", 1), keeper);
    settle(b.game);
    expect(triggersFrom(b, keeper)).toBe(1);
  });

  it("Siona: an Aura you control attached to a creature you control - not your Aura on theirs", () => {
    const b = board();
    const siona = b.play("Siona, Captain of the Pyleas", 0);
    attach(b.game, b.play("Pacifism", 0), b.play("Grizzly Bears", 1));
    settle(b.game);
    expect(triggersFrom(b, siona)).toBe(0);
    attach(b.game, b.play("Pacifism", 0), b.play("Grizzly Bears", 0));
    settle(b.game);
    expect(triggersFrom(b, siona)).toBe(1);
  });

  it("Norn's Inquisitor: a permanent you control transforming into a Phyrexian", () => {
    const b = board();
    const inquisitor = b.play("Norn's Inquisitor", 0);
    const trigger = extraDocument("Norn's Inquisitor").faces[0]!.abilities!.find((a) => (a.text ?? "").includes("transforms into"))!.trigger!;
    const mine = b.play("Grizzly Bears", 0);
    const transformed = (o: GameObject) => event(EventKind.TRANSFORMED, { objectId: o.id, player: o.controller });
    expect(conditionMet(b.game, inquisitor, trigger, transformed(mine))).toBe(false); // a Bear
    expect(conditionMet(b.game, inquisitor, trigger, transformed(inquisitor))).toBe(true); // a Phyrexian, yours
    const theirs = b.play("Norn's Inquisitor", 1);
    expect(conditionMet(b.game, inquisitor, trigger, transformed(theirs))).toBe(false);
  });
});

describe("draws except the first in a player's own draw step (CR 504.1)", () => {
  function drawBoard(): [ExtraBoard, GameObject] {
    const b = board();
    const xyris = b.play("Xyris, the Writhing Storm", 0);
    for (const p of [0, 1]) for (let i = 0; i < 10; i += 1) createObject(b.game, extraCard("Forest"), p, Zone.LIBRARY);
    return [b, xyris];
  }
  function snakes(b: ExtraBoard): number {
    return [...b.game.objects.values()].filter((o) => o.zone === Zone.BATTLEFIELD && isToken(o) && o.controller === 0).length;
  }

  it("Xyris: an opponent's draw-step draw doesn't trigger it; their second card in that step does", () => {
    const [b, xyris] = drawBoard();
    b.game.activePlayer = 1;
    b.game.phase = Phase.BEGINNING;
    b.game.step = Step.DRAW;
    turnBasedActions(b.game, Step.DRAW, DEFAULT_TURN_OPTIONS);
    settle(b.game);
    expect(triggersFrom(b, xyris)).toBe(0);
    draw(b.game, 1, 1); // a second card in the same draw step
    settle(b.game);
    expect(triggersFrom(b, xyris)).toBe(1);
    resolveAll(b);
    expect(snakes(b)).toBe(1);
  });

  it("Xyris: an opponent's draw outside their draw step triggers it, and so does the first card of a draw step that isn't theirs", () => {
    const [b, xyris] = drawBoard();
    draw(b.game, 1, 1); // player 0's main phase
    settle(b.game);
    expect(triggersFrom(b, xyris)).toBe(1);
    resolveAll(b);
    b.game.phase = Phase.BEGINNING;
    b.game.step = Step.DRAW;
    turnBasedActions(b.game, Step.DRAW, DEFAULT_TURN_OPTIONS); // player 0's own draw: not an opponent
    settle(b.game);
    expect(triggersFrom(b, xyris)).toBe(0);
    draw(b.game, 1, 1); // player 1 draws during player 0's draw step
    settle(b.game);
    expect(triggersFrom(b, xyris)).toBe(1);
  });

  it("Xyris: a player who drew earlier in the turn still has a first card in their draw step", () => {
    const [b, xyris] = drawBoard();
    b.game.activePlayer = 1;
    b.game.phase = Phase.BEGINNING;
    b.game.step = Step.UPKEEP;
    draw(b.game, 1, 1); // in their upkeep: triggers
    settle(b.game);
    expect(triggersFrom(b, xyris)).toBe(1);
    resolveAll(b);
    b.game.step = Step.DRAW;
    turnBasedActions(b.game, Step.DRAW, DEFAULT_TURN_OPTIONS);
    settle(b.game);
    expect(triggersFrom(b, xyris)).toBe(0);
  });
});

describe('"during their turn", "for the first time during each of their turns", more ordinals', () => {
  function libraries(b: ExtraBoard): void {
    for (const p of [0, 1]) for (let i = 0; i < 10; i += 1) createObject(b.game, extraCard("Forest"), p, Zone.LIBRARY);
  }

  it("The Council of Four: a player's second card on their own turn triggers it; on another's turn it doesn't", () => {
    const b = board();
    libraries(b);
    const council = b.play("The Council of Four", 0);
    b.game.activePlayer = 1;
    draw(b.game, 0, 2); // player 0's second card, on player 1's turn
    settle(b.game);
    expect(triggersFrom(b, council)).toBe(0);
    draw(b.game, 1, 1);
    settle(b.game);
    expect(triggersFrom(b, council)).toBe(0);
    draw(b.game, 1, 1); // player 1's second, on their turn
    settle(b.game);
    expect(triggersFrom(b, council)).toBe(1);
    resolveAll(b);
    draw(b.game, 1, 1); // their third
    settle(b.game);
    expect(triggersFrom(b, council)).toBe(0);
  });

  it("Valgavoth: an opponent's first life loss on their own turn triggers it, once; on your turn it doesn't", () => {
    const b = board();
    libraries(b);
    const valgavoth = b.play("Valgavoth, Harrower of Souls", 0);
    loseLife(b.game, 1, 2); // your turn
    settle(b.game);
    expect(triggersFrom(b, valgavoth)).toBe(0);
    b.game.turnHistory.clear(); // a new turn: theirs
    b.game.activePlayer = 1;
    loseLife(b.game, 1, 2);
    settle(b.game);
    expect(triggersFrom(b, valgavoth)).toBe(1);
    resolveAll(b);
    expect(counters(now(b.game, valgavoth), "+1/+1")).toBe(1);
    loseLife(b.game, 1, 2); // the second time this turn
    settle(b.game);
    expect(triggersFrom(b, valgavoth)).toBe(0);
  });

  it("Cat Collector: your first life gain on your turn makes a Cat; on an opponent's turn nothing", () => {
    const b = board();
    const collector = b.play("Cat Collector", 0);
    b.game.activePlayer = 1;
    gainLife(b.game, 0, 3);
    settle(b.game);
    expect(triggersFrom(b, collector)).toBe(0);
    b.game.turnHistory.clear();
    b.game.activePlayer = 0;
    gainLife(b.game, 0, 3);
    settle(b.game);
    expect(triggersFrom(b, collector)).toBe(1);
    gainLife(b.game, 0, 3);
    settle(b.game);
    expect(triggersFrom(b, collector)).toBe(1); // still the one
  });

  it("Lady Octopus: your first and your second card each trigger it, the third doesn't", () => {
    const b = board();
    libraries(b);
    const octopus = b.play("Lady Octopus, Inspired Inventor", 0);
    const seen: number[] = [];
    for (let i = 0; i < 3; i += 1) {
      draw(b.game, 0, 1);
      settle(b.game);
      seen.push(triggersFrom(b, octopus));
      resolveAll(b);
    }
    expect(seen).toEqual([1, 1, 0]);
    expect(counters(now(b.game, octopus), "ingenuity")).toBe(2);
  });

  it("Alandra: your fifth card each turn meets its trigger, not the fourth or sixth (its body is still a placeholder)", () => {
    const b = board();
    libraries(b);
    const alandra = b.play("Alandra, Sky Dreamer", 0);
    const ability = extraDocument("Alandra, Sky Dreamer").faces[0]!.abilities!.find((a) => (a.text ?? "").includes("fifth"))!;
    const seen: boolean[] = [];
    for (let i = 0; i < 6; i += 1) {
      const [card] = draw(b.game, 0, 1);
      seen.push(conditionMet(b.game, alandra, ability.trigger as TriggerCondition, event(EventKind.DREW_CARD, { objectId: card!.id, player: 0, amount: 1 })));
      resolveAll(b);
    }
    expect(seen).toEqual([false, false, false, false, true, false]);
  });
});

describe('"one or more ... you control attack a player": one trigger for each player attacked (CR 508.3a, 603.2c)', () => {
  function threePlayers(): ExtraBoard {
    const b = new ExtraBoard(3);
    b.game.turn = 1;
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    for (const p of [0, 1, 2]) for (let i = 0; i < 10; i += 1) createObject(b.game, extraCard("Forest"), p, Zone.LIBRARY);
    return b;
  }
  function attack(b: ExtraBoard, plan: [GameObject, number | { permanent: number }][]): void {
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map(plan.map(([o, d]) => [o.id, d])) }));
    declareAttackers(b.game);
    settle(b.game);
  }

  it("Meriadoc: Halflings attacking two players make two triggers; two Halflings at one player one", () => {
    const b = threePlayers();
    const meriadoc = b.play("Meriadoc Brandybuck", 0);
    const samwise = b.play("Samwise Gamgee", 0);
    attack(b, [[meriadoc, 1], [samwise, 2]]);
    expect(triggersFrom(b, meriadoc)).toBe(2);

    const c = threePlayers();
    const m2 = c.play("Meriadoc Brandybuck", 0);
    const s2 = c.play("Samwise Gamgee", 0);
    attack(c, [[m2, 1], [s2, 1]]);
    expect(triggersFrom(c, m2)).toBe(1);
  });

  it("Meriadoc: a Halfling attacking a planeswalker, or a non-Halfling attacking a player, doesn't trigger it", () => {
    const b = threePlayers();
    const meriadoc = b.play("Meriadoc Brandybuck", 0);
    const samwise = b.play("Samwise Gamgee", 0);
    const bears = b.play("Grizzly Bears", 0);
    const jace = b.play("Jace Beleren", 1);
    attack(b, [[samwise, { permanent: jace.id }], [bears, 2]]);
    expect(triggersFrom(b, meriadoc)).toBe(0);
  });

  it("Demonic Covenant: a Demon attacking a player draws a card and loses 1 life", () => {
    const b = threePlayers();
    const covenant = b.play("Demonic Covenant", 0);
    const demon = b.play("Bloodgift Demon", 0);
    attack(b, [[demon, 2]]);
    expect(triggersFrom(b, covenant)).toBe(1);
  });

  it("Gornog stays off: \"target creature that player controls\" isn't bound to the player attacked", () => {
    const ability = extraDocument("Gornog, the Red Reaper").faces[0]!.abilities!.find((a) => (a.text ?? "").includes("attack a player"))!;
    expect(JSON.stringify(ability.effects)).toContain("approximate-trigger");
  });
});

describe('"if you control no Thopters other than this creature" (CR 603.4)', () => {
  function upkeep(b: ExtraBoard): void {
    b.game.phase = Phase.BEGINNING;
    b.game.step = Step.UPKEEP;
    turnBasedActions(b.game, Step.UPKEEP, DEFAULT_TURN_OPTIONS);
    settle(b.game);
  }

  it("Thopter Assembly alone: triggers, returns to hand, five Thopters", () => {
    const b = board();
    const assembly = b.play("Thopter Assembly", 0);
    upkeep(b);
    expect(triggersFrom(b, assembly)).toBe(1);
    resolveAll(b);
    expect(now(b.game, assembly).zone).toBe(Zone.HAND);
    const thopters = [...b.game.objects.values()].filter((o) => o.zone === Zone.BATTLEFIELD && isToken(o) && o.controller === 0);
    expect(thopters).toHaveLength(5);
  });

  it("Thopter Assembly with another Thopter: no trigger", () => {
    const b = board();
    const assembly = b.play("Thopter Assembly", 0);
    b.play("Thopter Assembly", 0);
    upkeep(b);
    expect(triggersFrom(b, assembly)).toBe(0);
  });
});

describe('"attacks enchanted player" (CR 303.4b, 508.3a)', () => {
  function cursed(name: string): [ExtraBoard, GameObject, GameObject] {
    const b = new ExtraBoard(3);
    b.game.turn = 1;
    b.game.activePlayer = 0;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    const curse = b.play(name, 2);
    curse.attachedPlayer = 1;
    const bears = b.play("Grizzly Bears", 0);
    return [b, curse, bears];
  }
  function attack(b: ExtraBoard, attacker: GameObject, defender: number): void {
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[attacker.id, defender]]) }));
    declareAttackers(b.game);
    settle(b.game);
  }

  it("Curse of Predation: a creature attacking the enchanted player gets a +1/+1 counter", () => {
    const [b, curse, bears] = cursed("Curse of Predation");
    attack(b, bears, 1);
    expect(triggersFrom(b, curse)).toBe(1);
    resolveAll(b);
    expect(counters(now(b.game, bears), "+1/+1")).toBe(1);
  });

  it("Curse of Predation: attacking another player doesn't trigger it", () => {
    const [b, curse, bears] = cursed("Curse of Predation");
    attack(b, bears, 2);
    expect(triggersFrom(b, curse)).toBe(0);
  });

  it("Curse of the Forsaken: the attacking creature's controller gains 1 life", () => {
    const [b, curse, bears] = cursed("Curse of the Forsaken");
    const life = b.game.players[0]!.life;
    attack(b, bears, 1);
    resolveAll(b);
    expect(triggersFrom(b, curse)).toBe(0);
    expect(b.game.players[0]!.life).toBe(life + 1);
  });
});

describe('"while this creature has a -1/-1 counter on it" (CR 603.2)', () => {
  it("Bristlebane Battler: another creature entering removes a counter while it has one, not after", () => {
    const b = board();
    const battler = b.play("Bristlebane Battler", 0);
    addCounters(b.game, now(b.game, battler), "-1/-1", 1);
    moveObject(b.game, b.hand("Grizzly Bears", 0), Zone.BATTLEFIELD);
    settle(b.game);
    expect(triggersFrom(b, battler)).toBe(1);
    resolveAll(b);
    expect(counters(now(b.game, battler), "-1/-1")).toBe(0);
    moveObject(b.game, b.hand("Grizzly Bears", 0), Zone.BATTLEFIELD);
    settle(b.game);
    expect(triggersFrom(b, battler)).toBe(0);
  });

  it("Encumbered Reejerey: becoming tapped with a counter on it", () => {
    const b = board();
    const reejerey = b.play("Encumbered Reejerey", 0);
    tap(b.game, now(b.game, reejerey));
    settle(b.game);
    const withNone = triggersFrom(b, reejerey);
    now(b.game, reejerey).tapped = false;
    addCounters(b.game, now(b.game, reejerey), "-1/-1", 1);
    tap(b.game, now(b.game, reejerey));
    settle(b.game);
    expect([withNone, triggersFrom(b, reejerey)]).toEqual([0, 1]);
  });
});

describe('"if you control an artifact and an enchantment", "... or there is a Desert card in your graveyard" (CR 603.4)', () => {
  it("Kami of Terrible Secrets: needs both; an artifact alone isn't enough", () => {
    const b = board();
    b.play("Sol Ring", 0);
    const kami = moveObject(b.game, b.hand("Kami of Terrible Secrets", 0), Zone.BATTLEFIELD);
    settle(b.game);
    expect(triggersFrom(b, kami)).toBe(0);

    const c = board();
    c.play("Sol Ring", 0);
    c.play("Curse of Predation", 0);
    const kami2 = moveObject(c.game, c.hand("Kami of Terrible Secrets", 0), Zone.BATTLEFIELD);
    settle(c.game);
    expect(triggersFrom(c, kami2)).toBe(1);
  });

  it("Desert's Hold: a Desert in the graveyard is enough", () => {
    const b = board();
    createObject(b.game, extraCard("Desert"), 0, Zone.GRAVEYARD);
    const hold = moveObject(b.game, b.hand("Desert's Hold", 0), Zone.BATTLEFIELD);
    settle(b.game);
    expect(triggersFrom(b, hold)).toBe(1);

    const c = board();
    const hold2 = moveObject(c.game, c.hand("Desert's Hold", 0), Zone.BATTLEFIELD);
    settle(c.game);
    expect(triggersFrom(c, hold2)).toBe(0);
  });
});

describe('"attacks a player alone" (CR 506.5, 508.3a)', () => {
  function attackers(b: ExtraBoard, plan: [GameObject, number | { permanent: number }][]): void {
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map(plan.map(([o, d]) => [o.id, d])) }));
    declareAttackers(b.game);
    settle(b.game);
  }

  it("Yuriko: one creature attacking a player alone gains double strike", () => {
    const b = board();
    const yuriko = b.play("Yuriko, Blade of the Mighty", 0);
    const bears = b.play("Grizzly Bears", 0);
    attackers(b, [[bears, 1]]);
    expect(triggersFrom(b, yuriko)).toBe(1);
    resolveAll(b);
    expect(hasKeyword(b.chars(now(b.game, bears)), "Double strike")).toBe(true);
  });

  it("Yuriko: two attackers, or one attacking a planeswalker, don't trigger it", () => {
    const b = board();
    const yuriko = b.play("Yuriko, Blade of the Mighty", 0);
    const bears = b.play("Grizzly Bears", 0);
    const other = b.play("Grizzly Bears", 0);
    attackers(b, [[bears, 1], [other, 1]]);
    expect(triggersFrom(b, yuriko)).toBe(0);

    const c = board();
    const y2 = c.play("Yuriko, Blade of the Mighty", 0);
    const bears2 = c.play("Grizzly Bears", 0);
    const jace = c.play("Jace Beleren", 1);
    attackers(c, [[bears2, { permanent: jace.id }]]);
    expect(triggersFrom(c, y2)).toBe(0);
  });
});

describe('"at the beginning of the upkeep of enchanted creature\'s controller"', () => {
  function step(b: ExtraBoard, active: number, which: Step): void {
    b.game.activePlayer = active;
    b.game.phase = which === Step.END_STEP ? Phase.ENDING : Phase.BEGINNING;
    b.game.step = which;
    turnBasedActions(b.game, which, DEFAULT_TURN_OPTIONS);
    settle(b.game);
  }

  it("Unstable Mutation on an opponent's creature: their upkeep puts a -1/-1 counter on it; yours doesn't", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 1);
    const mutation = b.play("Unstable Mutation", 0);
    attach(b.game, mutation, bears);
    step(b, 0, Step.UPKEEP);
    expect(triggersFrom(b, mutation)).toBe(0);
    step(b, 1, Step.UPKEEP);
    expect(triggersFrom(b, mutation)).toBe(1);
    resolveAll(b);
    expect(counters(now(b.game, bears), "-1/-1")).toBe(1);
  });

  it("Cursed Land: deals 1 damage to the enchanted land's controller on their upkeep", () => {
    const b = board();
    const forest = b.play("Forest", 1);
    const curse = b.play("Cursed Land", 0);
    attach(b.game, curse, forest);
    const life = b.game.players[1]!.life;
    step(b, 1, Step.UPKEEP);
    resolveAll(b);
    expect(b.game.players[1]!.life).toBe(life - 1);
  });

  it("Lingering Death: the enchanted creature's controller sacrifices it at their end step", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 1);
    const death = b.play("Lingering Death", 0);
    attach(b.game, death, bears);
    step(b, 1, Step.END_STEP);
    resolveAll(b);
    expect(now(b.game, bears).zone).toBe(Zone.GRAVEYARD);
  });

  it("Mind Whip: the enchanted creature's controller who can't pay {3} takes 2 damage and the creature is tapped", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 1);
    const whip = b.play("Mind Whip", 0);
    attach(b.game, whip, bears);
    const life = b.game.players[1]!.life;
    step(b, 1, Step.UPKEEP);
    resolveAll(b);
    expect(b.game.players[1]!.life).toBe(life - 2);
    expect(now(b.game, bears).tapped).toBe(true);
  });

  it("Mind Whip: that player pays {3} from their own lands, and nothing else happens", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 1);
    const lands = [b.play("Forest", 1), b.play("Forest", 1), b.play("Forest", 1)];
    const mine = b.play("Forest", 0);
    const whip = b.play("Mind Whip", 0);
    attach(b.game, whip, bears);
    const life = b.game.players[1]!.life;
    step(b, 1, Step.UPKEEP);
    resolveAll(b);
    expect(b.game.players[1]!.life).toBe(life);
    expect(lands.map((l) => now(b.game, l).tapped)).toEqual([true, true, true]);
    expect(now(b.game, mine).tapped).toBe(false);
    expect(now(b.game, bears).tapped).toBe(false);
  });

  it("Apathy stays off: a discard from an empty hand would count as done for 'If the player does'", () => {
    const ability = extraDocument("Apathy").faces[0]!.abilities!.find((a) => (a.text ?? "").startsWith("At the beginning"))!;
    expect(JSON.stringify(ability.effects)).toContain("unread-trigger");
  });
});

describe('"if it\'s not their turn", "while you\'re the monarch", "attacks the player with the most life"', () => {
  function abilityOf(name: string, start: string) {
    return extraDocument(name).faces[0]!.abilities!.find((a) => (a.text ?? "").startsWith(start))!;
  }

  it("Glademuse: the caster's turn, not the active player's controller, is what's asked (CR 603.4)", () => {
    const b = board();
    const muse = b.play("Glademuse", 0);
    const trigger = abilityOf("Glademuse", "Whenever").trigger!;
    const cast1 = event(EventKind.CAST_SPELL, { player: 1 });
    b.game.activePlayer = 0;
    expect(checkInterveningIf(b.game, muse, trigger, cast1)).toBe(true);
    expect(checkInterveningIf(b.game, muse, trigger, event(EventKind.CAST_SPELL, { player: 0 }))).toBe(false);
    b.game.activePlayer = 1;
    expect(checkInterveningIf(b.game, muse, trigger, cast1)).toBe(false);
  });

  it("Zurzoth: an opponent's first draw on another player's turn makes a Devil; their own turn's doesn't", () => {
    const b = board();
    const zurzoth = b.play("Zurzoth, Chaos Rider", 0);
    for (const p of [0, 1]) for (let i = 0; i < 6; i += 1) createObject(b.game, extraCard("Forest"), p, Zone.LIBRARY);
    b.game.turnHistory.clear();
    draw(b.game, 1, 1); // player 0's turn
    settle(b.game);
    expect(triggersFrom(b, zurzoth)).toBe(1);
    resolveAll(b);
    const devils = () => [...b.game.objects.values()].filter((o) => o.zone === Zone.BATTLEFIELD && isToken(o) && o.controller === 0).length;
    expect(devils()).toBe(1);
    draw(b.game, 1, 1); // their second card this turn
    settle(b.game);
    expect(triggersFrom(b, zurzoth)).toBe(0);
    b.game.turnHistory.clear();
    b.game.activePlayer = 1; // their own turn
    draw(b.game, 1, 1);
    settle(b.game);
    expect(triggersFrom(b, zurzoth)).toBe(0);
  });

  it("Regal Behemoth: tapping a land for mana triggers it only while you're the monarch", () => {
    const b = board();
    const behemoth = b.play("Regal Behemoth", 0);
    const forest = b.play("Forest", 0);
    const trigger = abilityOf("Regal Behemoth", "Whenever").trigger!;
    const tapped = event(EventKind.TAPPED_FOR_MANA, { objectId: forest.id, player: 0, data: [] });
    b.game.players[0]!.isMonarch = false;
    expect(conditionMet(b.game, behemoth, trigger, tapped)).toBe(false);
    b.game.players[0]!.isMonarch = true;
    expect(conditionMet(b.game, behemoth, trigger, tapped)).toBe(true);
  });

  it("Seraphic Greatsword: the equipped creature's attack is asked about, the player attacked having the most life", () => {
    const b = board();
    const sword = b.play("Seraphic Greatsword", 0);
    const bears = b.play("Grizzly Bears", 0);
    attach(b.game, sword, bears);
    const trigger = abilityOf("Seraphic Greatsword", "Whenever").trigger!;
    expect(trigger.attacked).toBe(6);
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    b.game.players[1]!.life = 40;
    b.game.players[0]!.life = 20;
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[bears.id, 1]]) }));
    declareAttackers(b.game);
    settle(b.game);
    expect(triggersFrom(b, sword)).toBe(1);
    resolveAll(b); // a 4/4 Angel, tapped and attacking that player (CR 508.4)
    const angel = [...b.game.objects.values()].find((o) => o.zone === Zone.BATTLEFIELD && isToken(o))!;
    expect(angel.tapped).toBe(true);
    expect(attackingOf(b.game).get(angel.id)).toBe(1);
    const attack = event(EventKind.ATTACKS, { objectId: bears.id, player: 0, amount: 1, data: [0] });
    expect(conditionMet(b.game, sword, trigger, attack)).toBe(true);
    b.game.players[0]!.life = 41;
    expect(conditionMet(b.game, sword, trigger, attack)).toBe(false);
  });
});

describe('"whenever you sacrifice this or another creature"', () => {
  function treasures(b: ExtraBoard): number {
    return [...b.game.objects.values()].filter((o) => o.zone === Zone.BATTLEFIELD && isToken(o) && b.chars(o).name.startsWith("Treasure")).length;
  }

  it("Kingpin: sacrificing another creature makes two Treasures, once each turn", () => {
    const b = board();
    const kingpin = b.play("Kingpin, Wilson Fisk", 0);
    sacrifice(b.game, b.play("Grizzly Bears", 0));
    settle(b.game);
    expect(triggersFrom(b, kingpin)).toBe(1);
    resolveAll(b);
    expect(treasures(b)).toBe(2);
    sacrifice(b.game, b.play("Grizzly Bears", 0));
    settle(b.game);
    expect(triggersFrom(b, kingpin)).toBe(0); // "triggers only once each turn"
  });

  it("Kingpin: sacrificing Kingpin itself triggers it, looking back (CR 603.10a); an opponent's sacrifice doesn't", () => {
    const b = board();
    const kingpin = b.play("Kingpin, Wilson Fisk", 0);
    sacrifice(b.game, b.play("Grizzly Bears", 1));
    settle(b.game);
    expect(triggersFrom(b, kingpin)).toBe(0);
    sacrifice(b.game, kingpin);
    settle(b.game);
    expect(b.game.stack.length).toBe(1);
    resolveAll(b);
    expect(treasures(b)).toBe(2);
  });

  it("Esoteric Duplicator: sacrificing a creature that isn't an artifact doesn't trigger it", () => {
    const b = board();
    const duplicator = b.play("Esoteric Duplicator", 0);
    sacrifice(b.game, b.play("Grizzly Bears", 0));
    settle(b.game);
    expect(triggersFrom(b, duplicator)).toBe(0);
    sacrifice(b.game, b.play("Ornithopter", 0));
    settle(b.game);
    expect(triggersFrom(b, duplicator)).toBe(1);
  });

  it("Esoteric Duplicator: pay {2}, and at the next end step a token copy of the sacrificed artifact", () => {
    const b = board();
    b.play("Esoteric Duplicator", 0);
    const forests = [b.play("Forest", 0), b.play("Forest", 0)];
    sacrifice(b.game, b.play("Ornithopter", 0));
    resolveAll(b);
    expect(forests.map((f) => now(b.game, f).tapped)).toEqual([true, true]); // {2} paid
    const copies = () =>
      [...b.game.objects.values()].filter((o) => o.zone === Zone.BATTLEFIELD && isToken(o) && b.chars(o).name === "Ornithopter").length;
    expect(copies()).toBe(0);
    b.game.phase = Phase.ENDING;
    b.game.step = Step.END_STEP;
    turnBasedActions(b.game, Step.END_STEP, DEFAULT_TURN_OPTIONS);
    resolveAll(b);
    expect(copies()).toBe(1);
  });
});

describe('"deals damage to a player or planeswalker"', () => {
  it("Vraska: a deathtouch creature dealing damage to a player, or to a planeswalker, gets a +1/+1 counter; to a creature, nothing", () => {
    const b = board();
    const vraska = b.play("Vraska, Swarm's Eminence", 0);
    addCounters(b.game, vraska, "loyalty", 5);
    const rats = b.play("Typhoid Rats", 0);
    const jace = b.play("Jace Beleren", 1);
    addCounters(b.game, jace, "loyalty", 3);
    const bears = b.play("Grizzly Bears", 1);
    const hit = (target: GameObject | number) => {
      dealDamage(b.game, target, 1, { source: rats.id, sourceController: 0, deathtouch: true });
      settle(b.game);
    };
    hit(1);
    expect(triggersFrom(b, vraska)).toBe(1);
    resolveAll(b);
    hit(jace);
    expect(triggersFrom(b, vraska)).toBe(1);
    resolveAll(b);
    expect(counters(now(b.game, rats), "+1/+1")).toBe(2);
    hit(bears);
    expect(triggersFrom(b, vraska)).toBe(0);
  });
});

describe('"that player may pay ... If the player does"', () => {
  it("Mtenda Lion: the defending player pays {U} from their own Island; one who declines doesn't", () => {
    for (const pays of [true, false]) {
      const b = board();
      const lion = b.play("Mtenda Lion", 0);
      const island = b.play("Island", 1);
      const mine = b.play("Island", 0);
      if (!pays) b.game.agents.set(1, Object.assign(new PassingAgent(), { chooseOptional: () => false }));
      b.game.phase = Phase.COMBAT;
      b.game.step = Step.DECLARE_ATTACKERS;
      b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[lion.id, 1]]) }));
      declareAttackers(b.game);
      settle(b.game);
      expect(triggersFrom(b, lion)).toBe(1);
      resolveAll(b);
      expect(now(b.game, island).tapped).toBe(pays);
      expect(now(b.game, mine).tapped).toBe(false);
    }
  });
});

describe('"whenever you create one or more tokens for the first time each turn"', () => {
  const treasure = { $: "TokenSpec", name: "Treasure", types: 1, subtypes: ["Treasure"] } as never;

  it("Akim: the turn's first batch of tokens triggers it once; a later batch, its own Bird or an opponent's tokens don't", () => {
    const b = board();
    const akim = b.play("Akim, the Soaring Wind", 0);
    b.game.turnHistory.clear();
    createTokens(b.game, treasure, 1, 2); // an opponent's
    settle(b.game);
    expect(triggersFrom(b, akim)).toBe(0);
    createTokens(b.game, treasure, 0, 2);
    settle(b.game);
    expect(triggersFrom(b, akim)).toBe(1);
    resolveAll(b); // its Bird is a token too: not the first
    expect(b.game.stack.length).toBe(0);
    createTokens(b.game, treasure, 0, 1);
    settle(b.game);
    expect(triggersFrom(b, akim)).toBe(0);
    b.game.turnHistory.clear(); // a new turn
    createTokens(b.game, treasure, 0, 1);
    settle(b.game);
    expect(triggersFrom(b, akim)).toBe(1);
  });
});

describe('"whenever you draw your first card during each of your draw steps"', () => {
  it("Wiretapping: your draw step's first card triggers it once; its own draw, a later draw or an opponent's draw step don't", () => {
    const b = board();
    const tapping = b.play("Wiretapping", 0);
    for (const p of [0, 1]) for (let i = 0; i < 10; i += 1) createObject(b.game, extraCard("Forest"), p, Zone.LIBRARY);
    b.game.turnHistory.clear();
    draw(b.game, 0, 1); // main phase, before the draw step: not in it
    settle(b.game);
    expect(triggersFrom(b, tapping)).toBe(0);
    b.game.phase = Phase.BEGINNING;
    b.game.step = Step.DRAW;
    turnBasedActions(b.game, Step.DRAW, DEFAULT_TURN_OPTIONS);
    settle(b.game);
    expect(triggersFrom(b, tapping)).toBe(1);
    const hand = b.game.players[0]!.hand.length;
    resolveAll(b);
    expect(b.game.players[0]!.hand.length).toBe(hand + 1);
    expect(b.game.stack.length).toBe(0); // the card it draws isn't the first
    b.game.activePlayer = 1;
    b.game.turnHistory.clear();
    turnBasedActions(b.game, Step.DRAW, DEFAULT_TURN_OPTIONS);
    settle(b.game);
    expect(triggersFrom(b, tapping)).toBe(0);
  });
});

describe('"for each opponent, create a token that\'s tapped and attacking that opponent"', () => {
  it("Stampede Surfer: one Boar for each opponent, each attacking that opponent, whichever player it attacks", () => {
    const b = new ExtraBoard(4);
    b.game.activePlayer = 0;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    const surfer = b.play("Stampede Surfer", 0);
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[surfer.id, 2]]) }));
    declareAttackers(b.game);
    settle(b.game);
    expect(triggersFrom(b, surfer)).toBe(1);
    resolveAll(b);
    const boars = [...b.game.objects.values()].filter((o) => o.zone === Zone.BATTLEFIELD && isToken(o));
    expect(boars.length).toBe(3);
    expect(boars.every((o) => o.tapped && o.controller === 0)).toBe(true);
    expect(boars.map((o) => attackingOf(b.game).get(o.id)).sort()).toEqual([1, 2, 3]);
  });
});

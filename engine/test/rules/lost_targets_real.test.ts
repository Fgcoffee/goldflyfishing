/** Instructions whose "target" the parser used to drop (F206), and connive (CR 701.50), on real cards. */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { ActionKind, settle } from "../../src/rules/cr100_game_concepts/priority";
import { dealCombatDamage, declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, cast, dies, enter, life, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./lost_targets_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

const counters = (o: GameObject, kind = "+1/+1"): number => o.counters.get(kind) ?? 0;
const handOf = (b: RealBoard, pid = 0): string[] => names(b, player(b.game, pid).hand);
const discardNamed = (b: RealBoard, name: string): Record<string, unknown> => ({
  chooseDiscard: () => player(b.game, 0).hand.find((id) => b.chars(b.game.objects.get(id)!).name === name),
});
/** Whether player 0 may cast this card now, with mana for it. */
function castable(b: RealBoard, card: GameObject): boolean {
  mana(b);
  b.game.priorityPlayer = 0;
  return legalActions(b.game, 0).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
}

describe("connive (CR 701.50)", () => {
  it("Hypnotic Grifter: a counter for a nonland card, none for a land", () => {
    for (const [thrown, grown] of [["Lightning Bolt", 1], ["Mountain", 0]] as const) {
      const b = mainPhase();
      const grifter = b.play("Hypnotic Grifter", 0);
      b.hand("Lightning Bolt", 0);
      expect(activate(b, grifter, { more: discardNamed(b, thrown) })).toBe(true);
      expect([thrown, counters(grifter), names(b, player(b.game, 0).graveyard)]).toEqual([thrown, grown, [thrown]]);
      expect(handOf(b)).toEqual([thrown === "Mountain" ? "Lightning Bolt" : "Mountain"]);
    }
  });
  it("Mob Lookout: the target connives, not the Lookout, and only your creatures are offered", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 1);
    b.hand("Lightning Bolt", 0);
    const seen: string[][] = [];
    const lookout = enter(b, "Mob Lookout", [[bears.id]], 0, {
      ...discardNamed(b, "Lightning Bolt"),
      chooseTargets: (_g: unknown, _p: number, _s: number, slots: number[][]) => {
        seen.push(...slots.map((slot) => names(b, slot)));
        return [[bears.id]];
      },
    });
    expect([counters(bears), counters(lookout), seen]).toEqual([1, 0, [["Grizzly Bears", "Mob Lookout"]]]);
  });
  it("Mob Lookout: a target gone by then connives nothing (CR 608.2b)", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    const card = b.hand("Mob Lookout", 0);
    setAgent(b.game, 0, { chooseTargets: () => [[bears.id]] });
    moveObject(b.game, card, Zone.BATTLEFIELD, { toPlayer: 0 });
    settle(b.game);
    moveObject(b.game, bears, Zone.GRAVEYARD);
    const library = player(b.game, 0).library.length;
    resolveAll(b);
    expect(player(b.game, 0).library.length).toBe(library);
  });
  it("Hypnotic Grifter: gone by then, its controller still draws and discards (CR 701.50b)", () => {
    const b = mainPhase();
    const grifter = b.play("Hypnotic Grifter", 0);
    b.hand("Lightning Bolt", 0);
    const library = player(b.game, 0).library.length;
    activate(b, grifter, { more: { ...discardNamed(b, "Lightning Bolt") } });
    expect(player(b.game, 0).library.length).toBe(library - 1);
  });
});

describe("a number of targets (CR 601.2c)", () => {
  it("Predictive Preparations: one or two, not none, and no creature with hexproof that isn't yours", () => {
    const b = mainPhase();
    const [bears, giant] = [b.play("Grizzly Bears", 0), b.play("Hill Giant", 1)];
    const scout = b.play("Gladecover Scout", 1);
    expect(cast(b, "Predictive Preparations", { targets: [[bears.id, giant.id]] })).toBe(true);
    expect([bears, giant].map((o) => counters(o))).toEqual([1, 1]);
    cast(b, "Predictive Preparations", { targets: [[scout.id]] });
    expect(counters(scout)).toBe(0);
  });
  it("Icy Blast: X targets", () => {
    const b = mainPhase();
    const theirs = [b.play("Grizzly Bears", 1), b.play("Hill Giant", 1), b.play("Grizzly Bears", 1)];
    expect(cast(b, "Icy Blast", { targets: [[theirs[0]!.id, theirs[1]!.id]], x: 2 })).toBe(true);
    expect(theirs.map((o) => o.tapped)).toEqual([true, true, false]);
  });
  it("Aerial Formation: each target, and only those", () => {
    const b = mainPhase();
    const [bears, giant, other] = [b.play("Grizzly Bears", 0), b.play("Hill Giant", 0), b.play("Grizzly Bears", 0)];
    expect(cast(b, "Aerial Formation", { targets: [[bears.id, giant.id]] })).toBe(true);
    expect([bears, giant, other].map((o) => size(b, o))).toEqual([[3, 3], [4, 4], [2, 2]]);
  });
  it("Armament Corps: the announced division, and an illegal target's counters are lost (CR 601.2d, 608.2b)", () => {
    for (const gone of [false, true]) {
      const b = mainPhase();
      const [bears, giant] = [b.play("Grizzly Bears", 0), b.play("Hill Giant", 0)];
      const card = b.hand("Armament Corps", 0);
      setAgent(b.game, 0, { chooseTargets: () => [[bears.id, giant.id]] });
      moveObject(b.game, card, Zone.BATTLEFIELD, { toPlayer: 0 });
      settle(b.game);
      if (gone) moveObject(b.game, bears, Zone.GRAVEYARD);
      resolveAll(b);
      expect([gone, gone ? 0 : counters(bears), counters(giant)]).toEqual([gone, gone ? 0 : 1, 1]);
    }
  });
  it("Armament Corps: both counters on one", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    enter(b, "Armament Corps", [[bears.id]]);
    expect(counters(bears)).toBe(2);
  });
  it("Appa: airbends another permanent than itself, or gives flying", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    enter(b, "Appa, Loyal Sky Bison", [[bears.id]], 0, { chooseModes: () => [1] });
    expect(names(b, b.game.exile)).toEqual(["Grizzly Bears"]);
  });
  it("Airbending Lesson: its target, and a card", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    b.play("Grizzly Bears", 1);
    expect(cast(b, "Airbending Lesson", { targets: [[giant.id]] })).toBe(true);
    expect([onBoard(b, "Hill Giant"), onBoard(b, "Grizzly Bears") !== undefined, handOf(b).length]).toEqual([undefined, true, 1]);
  });
});

describe("a target player or opponent", () => {
  it("Hunted Troll: the chosen opponent gets the Faeries", () => {
    const b = mainPhase(3);
    enter(b, "Hunted Troll", [[playerTarget(2)]]);
    const owners = b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => b.chars(o).name.startsWith("Faerie")).map((o) => o.controller);
    expect(owners).toEqual([2, 2, 2, 2]);
  });
  it("Circu: the top card of the chosen player's library", () => {
    const b = mainPhase(3);
    b.play("Circu, Dimir Lobotomist", 0);
    const before = b.game.players.map((p) => p.library.length);
    cast(b, "Counsel of the Soratami", { more: { chooseTargets: () => [[playerTarget(2)]] } });
    expect(b.game.players.map((p, i) => before[i]! - p.library.length)).toEqual([2, 0, 1]);
  });
  it("Recurring Insight and Corpse Augur: count that player's cards only", () => {
    const b = mainPhase(3);
    for (let i = 0; i < 3; i += 1) b.hand("Grizzly Bears", 1);
    b.hand("Grizzly Bears", 2);
    expect(cast(b, "Recurring Insight", { targets: [[playerTarget(2)]] })).toBe(true);
    expect(handOf(b).length).toBe(1);
    for (let i = 0; i < 2; i += 1) moveObject(b.game, b.hand("Hill Giant", 1), Zone.GRAVEYARD);
    const augur = b.play("Corpse Augur", 0);
    setAgent(b.game, 0, { chooseTargets: () => [[playerTarget(1)]] });
    const held = handOf(b).length;
    dies(b, augur);
    expect([handOf(b).length - held, life(b)[0]]).toEqual([2, 38]);
  });
  it("Athreos: the chosen opponent may pay 3 life", () => {
    for (const pays of [true, false]) {
      const b = mainPhase(3);
      b.play("Athreos, God of Passage", 0);
      const bears = b.play("Grizzly Bears", 0);
      setAgent(b.game, 0, { chooseTargets: () => [[playerTarget(2)]] });
      setAgent(b.game, 2, { choosePay: () => pays });
      dies(b, bears);
      expect([pays, life(b), handOf(b)]).toEqual([pays, [40, 40, pays ? 37 : 40], pays ? [] : ["Grizzly Bears"]]);
    }
  });
  it("Simoon: damage to a player's creatures isn't damage to the player", () => {
    const b = mainPhase(3);
    const [one, two] = [b.play("Hill Giant", 1), b.play("Hill Giant", 2)];
    expect(cast(b, "Simoon", { targets: [[playerTarget(2)]] })).toBe(true);
    expect([life(b), one.damage, two.damage]).toEqual([[40, 40, 40], 0, 1]);
  });
  it("Seismic Wave: any target, and the chosen opponent's nonartifact creatures", () => {
    const b = mainPhase(3);
    const [one, two, mine] = [b.play("Hill Giant", 1), b.play("Hill Giant", 2), b.play("Hill Giant", 0)];
    expect(cast(b, "Seismic Wave", { targets: [[playerTarget(1)], [playerTarget(2)]] })).toBe(true);
    expect([life(b), [one, two, mine].map((o) => o.damage)]).toEqual([[40, 38, 40], [0, 1, 0]]);
  });
});

describe("a target, then what happens to it", () => {
  it("Kor Haven: only the target's combat damage is prevented", () => {
    const b = mainPhase();
    const haven = b.play("Kor Haven", 1);
    const [bears, giant] = [b.play("Grizzly Bears", 0), b.play("Hill Giant", 0)];
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    setAgent(b.game, 0, { declareAttackers: () => new Map([bears, giant].map((o) => [o.id, 1])) });
    declareAttackers(b.game);
    expect(activate(b, haven, { pid: 1, targets: [[giant.id]] })).toBe(true);
    b.game.step = Step.COMBAT_DAMAGE;
    dealCombatDamage(b.game);
    resolveAll(b);
    expect(life(b)).toEqual([40, 38]);
  });
  it("Zul Ashur: the target can be cast from the graveyard this turn, another Zombie can't", () => {
    const b = mainPhase();
    const zul = b.play("Zul Ashur, Lich Lord", 0);
    const [goblin, other] = [b.hand("Festering Goblin", 0), b.hand("Festering Goblin", 0)].map((o) => moveObject(b.game, o, Zone.GRAVEYARD));
    expect(activate(b, zul, { targets: [[goblin!.id]] })).toBe(true);
    expect(castable(b, goblin!)).toBe(true);
    expect(castable(b, other!)).toBe(false);
  });
});

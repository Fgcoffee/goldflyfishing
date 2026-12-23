/**
 * "This spell can't be countered" and its kin (F134). The restriction was
 * read and nothing asked about it, so Counterspell countered a Supreme
 * Verdict. Also "that creature can't ...", which is about that creature alone.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { playerTarget } from "../../src/kernel/ids";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { canBlock, dealCombatDamage, declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import DOCS from "./cant_be_countered_cards.json";
import { addRealDocuments, RealBoard } from "./real_cards";

addRealDocuments(DOCS as unknown as CardDocument[]);

const COLOURS = [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN];

function board(): RealBoard {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  return b;
}
function now(b: RealBoard, o: GameObject): GameObject {
  while (o.supersededBy && b.game.objects.has(o.supersededBy)) o = b.game.objects.get(o.supersededBy)!;
  return o;
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
/** Casts it, with plenty of mana, at these targets. */
function cast(b: RealBoard, who: number, name: string, targets: GameObject[] = [], mana = true): GameObject {
  const card = b.hand(name, who);
  if (mana) for (const c of COLOURS) addMana(player(b.game, who).manaPool, manaKind(c), 4);
  setAgent(b.game, who, { chooseTargets: () => [targets.map((t) => now(b, t).id)] });
  const act = legalActions(b.game, who).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(act, `${name} is castable`).toBeDefined();
  expect(perform(b.game, who, act!)).toBe(true);
  settle(b.game);
  return now(b, card);
}
/** Whether the opponent's Counterspell takes this spell off the stack. */
function countered(b: RealBoard, spell: GameObject): boolean {
  cast(b, 1, "Counterspell", [spell]);
  resolveTop(b.game);
  settle(b.game);
  return now(b, spell).zone !== Zone.STACK;
}
function activate(b: RealBoard, source: GameObject, having: (text: string) => boolean, targets: GameObject[] = []): void {
  setAgent(b.game, 0, { chooseTargets: () => [targets.map((t) => now(b, t).id)] });
  const act = legalActions(b.game, 0).find(
    (a) => a.source === source.id && a.kind !== ActionKind.CAST_SPELL && having(b.chars(source).abilities[a.abilityIndex ?? 0]!.text ?? ""),
  );
  expect(act).toBeDefined();
  expect(perform(b.game, 0, act!)).toBe(true);
}

describe("can't be countered (CR 101.2, 701.6a)", () => {
  it("this spell: Supreme Verdict", () => {
    const b = board();
    expect(countered(b, cast(b, 0, "Shock", [b.play("Grizzly Bears", 1)]))).toBe(true);
    expect(countered(b, cast(b, 0, "Supreme Verdict"))).toBe(false);
  });
  it("a group: Prowling Serpopard protects your creature spells, not others and not itself on the stack for them", () => {
    const b = board();
    const first = cast(b, 0, "Grizzly Bears");
    expect(countered(b, first)).toBe(true);
    b.play("Prowling Serpopard");
    expect(countered(b, cast(b, 0, "Grizzly Bears"))).toBe(false);
    resolveAll(b);
    expect(countered(b, cast(b, 0, "Shock", [b.play("Hill Giant", 1)]))).toBe(true);
  });
  it("a target: Vexing Shusher", () => {
    const b = board();
    const shusher = b.play("Vexing Shusher");
    const giant = b.play("Hill Giant", 1);
    const shock = cast(b, 0, "Shock", [giant]);
    activate(b, shusher, (t) => t.includes("Target spell"), [shock]);
    resolveTop(b.game);
    expect(countered(b, shock)).toBe(false);
    resolveAll(b);
    expect(countered(b, cast(b, 0, "Shock", [giant]))).toBe(true);
  });
  it("the others, this turn: Determined", () => {
    const b = board();
    moveObject(b.game, b.hand("Shock"), Zone.LIBRARY); // Determined draws a card
    const giant = b.play("Hill Giant", 1);
    const shock = cast(b, 0, "Shock", [giant]);
    for (const c of COLOURS) addMana(player(b.game, 0).manaPool, manaKind(c), 4);
    const card = b.hand("Bound // Determined");
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id && a.faceIndex === 1);
    expect(act).toBeDefined();
    perform(b.game, 0, act!);
    settle(b.game);
    resolveTop(b.game);
    settle(b.game);
    expect(countered(b, shock)).toBe(false);
  });
  it("only while its condition holds: Exquisite Firecraft with spell mastery", () => {
    const b = board();
    const giant = b.play("Hill Giant", 1);
    expect(countered(b, cast(b, 0, "Exquisite Firecraft", [giant]))).toBe(true);
    b.graveyard("Shock"); // the countered Firecraft is the other sorcery
    expect(countered(b, cast(b, 0, "Exquisite Firecraft", [giant]))).toBe(false);
  });
  it("the next one: Overmaster", () => {
    const b = board();
    const giant = b.play("Hill Giant", 1);
    cast(b, 0, "Overmaster");
    resolveAll(b);
    expect(countered(b, cast(b, 0, "Shock", [giant]))).toBe(false);
    resolveAll(b);
    expect(countered(b, cast(b, 0, "Shock", [giant]))).toBe(true);
  });
  it("the one this mana is spent on: Delighted Halfling", () => {
    const b = board();
    const halfling = b.play("Delighted Halfling");
    activate(b, halfling, (t) => t.includes("legendary"));
    expect(countered(b, cast(b, 0, "Isamaru, Hound of Konda", [], false))).toBe(false);
  });
});

describe("a spell's own line is followed as it resolves (CR 608.2c)", () => {
  it("the next spell is copied: Doublecast", () => {
    const b = board();
    const giant = b.play("Hill Giant", 1);
    cast(b, 0, "Doublecast");
    resolveAll(b);
    cast(b, 0, "Shock", [giant]);
    resolveAll(b); // the copy and the spell: 4 damage to a 3/3 creature
    expect(b.game.battlefield).not.toContain(giant.id);
  });
  it("the next damage is prevented: Invulnerability", () => {
    const b = board();
    const life = player(b.game, 0).life;
    const bolt = b.hand("Lightning Bolt", 1);
    addMana(player(b.game, 1).manaPool, manaKind(Color.RED), 2);
    const act = legalActions(b.game, 1).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === bolt.id)!;
    perform(b.game, 1, { ...act, targets: [[playerTarget(0)]] });
    cast(b, 0, "Invulnerability"); // CR 609.7a: a spell on the stack is a source to choose
    resolveAll(b);
    expect(player(b.game, 0).life).toBe(life);
  });
});

describe("that creature alone", () => {
  it("can't be regenerated: Pongify, and the next creature still can (CR 701.19c)", () => {
    const b = board();
    const [first, second] = [b.play("Drudge Skeletons"), b.play("Drudge Skeletons")];
    const regenerate = (o: GameObject) => {
      addMana(player(b.game, 0).manaPool, manaKind(Color.BLACK), 1);
      activate(b, o, (t) => t.includes("Regenerate"));
      resolveAll(b);
    };
    regenerate(first);
    cast(b, 1, "Pongify", [first]);
    resolveAll(b);
    expect(b.game.battlefield).not.toContain(first.id);
    regenerate(second);
    cast(b, 1, "Lightning Bolt", [second]);
    resolveAll(b);
    expect(b.game.battlefield).toContain(second.id);
  });
  it("can't block: Mugging", () => {
    const b = board();
    const giant = b.play("Hill Giant", 1);
    const other = b.play("Hill Giant", 1);
    const attacker = b.play("Grizzly Bears");
    cast(b, 0, "Mugging", [giant]);
    resolveAll(b);
    expect(canBlock(b.game, giant, attacker)).toBe(false);
    expect(canBlock(b.game, other, attacker)).toBe(true);
  });
  it("deals no combat damage, and the others do: Ignoble Soldier", () => {
    const b = board();
    const [soldier, giant] = [b.play("Ignoble Soldier"), b.play("Hill Giant")];
    const [blocker, other] = [b.play("Grizzly Bears", 1), b.play("Hill Giant", 1)];
    b.game.phase = Phase.COMBAT;
    setAgent(b.game, 0, { declareAttackers: () => new Map([[soldier.id, 1], [giant.id, 1]]) });
    setAgent(b.game, 1, { declareBlockers: () => new Map([[blocker.id, [soldier.id]], [other.id, [giant.id]]]) });
    declareAttackers(b.game);
    declareBlockers(b.game);
    resolveAll(b);
    dealCombatDamage(b.game);
    settle(b.game);
    expect(b.game.battlefield).toContain(blocker.id); // 3 damage from the Soldier prevented
    expect(b.game.battlefield).not.toContain(other.id); // 3 damage from the Giant dealt
  });
});

describe("that player alone", () => {
  it("can't cast spells: the defending player of Xantid Swarm", () => {
    const b = new RealBoard(3);
    b.game.turn = 3;
    b.game.activePlayer = 0;
    const swarm = b.play("Xantid Swarm");
    b.game.phase = Phase.COMBAT;
    setAgent(b.game, 0, { declareAttackers: () => new Map([[swarm.id, 1]]) });
    declareAttackers(b.game);
    resolveAll(b);
    const castable = (who: number) => {
      const card = b.hand("Shock", who);
      addMana(player(b.game, who).manaPool, manaKind(Color.RED), 1);
      return legalActions(b.game, who).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
    };
    expect([castable(1), castable(2)]).toEqual([false, true]);
  });
  it("can't cast spells: the controller of the spell countered with Render Silent", () => {
    const b = board();
    const giant = cast(b, 0, "Hill Giant");
    cast(b, 1, "Render Silent", [giant]);
    resolveAll(b);
    const castable = (who: number) => {
      const card = b.hand("Shock", who);
      addMana(player(b.game, who).manaPool, manaKind(Color.RED), 1);
      return legalActions(b.game, who).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
    };
    expect([castable(0), castable(1)]).toEqual([false, true]);
  });
});

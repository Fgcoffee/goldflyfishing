/**
 * What may be a target, and whether it still is one as the spell resolves
 * (CR 115.5, 608.2b; F136, F137). A creature that gained hexproof or
 * protection in response was destroyed all the same, and Counterspell was
 * offered itself.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { addRealDocuments, RealBoard } from "./real_cards";
import DOCS from "./target_legality_cards.json";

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
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
const latest = (b: RealBoard, o: GameObject): GameObject => {
  while (o.supersededBy && b.game.objects.has(o.supersededBy)) o = b.game.objects.get(o.supersededBy)!;
  return o;
};
/** Casts it at these targets, one per group (an object, or a player's encoded id). */
function cast(b: RealBoard, who: number, name: string, targets: (GameObject | number)[], more: Record<string, unknown> = {}): GameObject {
  const card = b.hand(name, who);
  for (const c of COLOURS) addMana(player(b.game, who).manaPool, manaKind(c), 4);
  setAgent(b.game, who, { chooseTargets: () => targets.map((t) => [typeof t === "number" ? t : t.id]), ...more });
  const act = legalActions(b.game, who).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(act, `${name} is castable`).toBeDefined();
  expect(perform(b.game, who, act!)).toBe(true);
  return latest(b, card);
}
const alive = (b: RealBoard, o: GameObject): boolean => b.game.battlefield.includes(o.id);

describe("a spell is an illegal target for itself (CR 115.5)", () => {
  it("Counterspell isn't offered itself", () => {
    const b = board();
    const bolt = cast(b, 1, "Lightning Bolt", [playerTarget(0)]);
    const card = b.hand("Counterspell");
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 2);
    let offered: readonly (readonly number[])[] = [];
    setAgent(b.game, 0, {
      chooseTargets: (_g: unknown, _p: number, _s: number, candidates: readonly (readonly number[])[]) => ((offered = candidates), candidates.map((c) => c.slice(-1))),
    });
    perform(b.game, 0, legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!);
    expect(offered).toEqual([[bolt.id]]);
    resolveAll(b);
    expect(player(b.game, 0).life).toBe(40);
  });
});

describe("a target that is illegal as the spell resolves isn't affected (CR 608.2b)", () => {
  it("hexproof in response: Snakeskin Veil", () => {
    const b = board();
    const giant = b.play("Hill Giant");
    cast(b, 1, "Lightning Bolt", [giant]);
    cast(b, 0, "Snakeskin Veil", [giant]);
    resolveAll(b);
    expect(alive(b, giant)).toBe(true);
    expect(giant.damage).toBe(0);
  });
  it("hexproof doesn't stop its controller's own spell", () => {
    const b = board();
    const giant = b.play("Hill Giant");
    cast(b, 0, "Lightning Bolt", [giant]);
    cast(b, 0, "Snakeskin Veil", [giant]);
    resolveAll(b);
    expect(giant.damage).toBe(3); // a 4/4 now
  });
  it("protection from the spell's colour, and none of the rest happens: Sorin's Thirst", () => {
    const b = board();
    const bears = b.play("Grizzly Bears");
    cast(b, 1, "Sorin's Thirst", [bears]);
    cast(b, 0, "Gods Willing", [bears], { chooseQuality: () => Color.BLACK });
    resolveAll(b);
    expect(alive(b, bears)).toBe(true);
    expect(player(b.game, 1).life).toBe(40); // no 2 life for its controller
  });
  it("the ability of a creature too: Prodigal Pyromancer", () => {
    const b = board();
    const pyromancer = b.play("Prodigal Pyromancer", 1);
    const bears = b.play("Grizzly Bears");
    setAgent(b.game, 1, { chooseTargets: () => [[bears.id]] });
    const act = legalActions(b.game, 1).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === pyromancer.id)!;
    expect(perform(b.game, 1, { ...act, targets: [[bears.id]] })).toBe(true);
    cast(b, 0, "Snakeskin Veil", [bears]);
    // The Pyromancer has gone by then: it is asked as it last was.
    moveObject(b.game, pyromancer, Zone.GRAVEYARD);
    resolveAll(b);
    expect(bears.damage).toBe(0);
  });
  it("an Aura goes to the graveyard: Pacifism", () => {
    const b = board();
    const giant = b.play("Hill Giant");
    b.game.activePlayer = 1;
    const aura = cast(b, 1, "Pacifism", [giant]);
    cast(b, 0, "Snakeskin Veil", [giant]);
    resolveAll(b);
    expect(latest(b, aura).zone).toBe(Zone.GRAVEYARD);
  });
  it("the other target is still affected: Swelter", () => {
    const b = board();
    const [first, second] = [b.play("Grizzly Bears"), b.play("Grizzly Bears", 1)];
    b.game.activePlayer = 1;
    const card = b.hand("Swelter", 1);
    for (const c of COLOURS) addMana(player(b.game, 1).manaPool, manaKind(c), 4);
    setAgent(b.game, 1, { chooseTargets: () => [[first.id, second.id]] });
    expect(perform(b.game, 1, legalActions(b.game, 1).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!)).toBe(true);
    cast(b, 0, "Snakeskin Veil", [first]);
    resolveAll(b);
    expect([alive(b, first), alive(b, second)]).toEqual([true, false]);
    expect(first.damage).toBe(0);
  });
  it("a divided share isn't dealt, nor given to the other target: Forked Bolt", () => {
    const b = board();
    const [first, second] = [b.play("Hill Giant"), b.play("Hill Giant")];
    b.game.activePlayer = 1;
    const card = b.hand("Forked Bolt", 1);
    addMana(player(b.game, 1).manaPool, manaKind(Color.RED), 2);
    setAgent(b.game, 1, { chooseTargets: () => [[first.id, second.id]] });
    expect(perform(b.game, 1, legalActions(b.game, 1).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!)).toBe(true);
    cast(b, 0, "Snakeskin Veil", [first]);
    resolveAll(b);
    expect([first.damage, second.damage]).toEqual([0, 1]);
  });
});

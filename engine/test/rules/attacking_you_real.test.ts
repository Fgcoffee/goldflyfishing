/**
 * "Creatures attacking you" (CR 508.6) and "creatures blocking it" (CR
 * 509.1h), told from the other attackers and blockers; and cards that go by
 * their owner. On real cards.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import type { GameObject } from "../../src/kernel/gameobject";
import { declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { expireAtCleanup } from "../../src/rules/cr600_spells_and_abilities/durations";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, cast, enter, life, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./fighting_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

const now = (b: RealBoard, o: GameObject): GameObject => b.game.objects.get(o.id)!;
const count = (b: RealBoard, name: string): number => names(b, b.game.battlefield).filter((n) => n === name).length;

/** Player `pid` attacks: each attacker the player beside it. */
function attack(b: RealBoard, pid: number, attackers: [GameObject, number][]): void {
  b.game.activePlayer = pid;
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  setAgent(b.game, pid, { declareAttackers: () => new Map(attackers.map(([o, d]) => [o.id, d])) });
  declareAttackers(b.game);
  resolveAll(b);
}
function block(b: RealBoard, pid: number, blocks: [GameObject, GameObject][], more: Record<string, unknown> = {}): void {
  b.game.step = Step.DECLARE_BLOCKERS;
  setAgent(b.game, pid, { declareBlockers: () => new Map(blocks.map(([o, a]) => [o.id, [a.id]])), ...more });
  declareBlockers(b.game);
  resolveAll(b);
}

describe("attacking you", () => {
  it("Arachnogenesis and Blessed Reversal count only the creatures attacking you", () => {
    const b = mainPhase(3);
    const [one, two, three] = [1, 2, 3].map(() => b.play("Grizzly Bears", 1));
    attack(b, 1, [[one!, 0], [two!, 2], [three!, 0]]);
    expect(cast(b, "Arachnogenesis")).toBe(true);
    expect(count(b, "Spider Token")).toBe(2);
    expect(cast(b, "Blessed Reversal")).toBe(true);
    expect(life(b)[0]).toBe(46);
  });
  it("Soul Snare can't target a creature attacking another player", () => {
    const b = mainPhase(3);
    const snare = b.play("Soul Snare");
    const [mine, other] = [1, 2].map(() => b.play("Grizzly Bears", 1));
    attack(b, 1, [[mine!, 0], [other!, 2]]);
    expect(activate(b, snare, { targets: [[other!.id]] })).toBe(false);
    expect(activate(b, snare, { targets: [[mine!.id]] })).toBe(true);
    expect(names(b, b.game.exile)).toEqual(["Grizzly Bears"]);
  });
});

describe("blocking it", () => {
  it("Elvish Berserker grows for its own blockers", () => {
    const b = mainPhase();
    const [berserker, bears] = [b.play("Elvish Berserker"), b.play("Grizzly Bears")];
    const blockers = [1, 2, 3].map(() => b.play("Hill Giant", 1));
    attack(b, 0, [[berserker, 1], [bears, 1]]);
    block(b, 1, [[blockers[0]!, berserker], [blockers[1]!, bears], [blockers[2]!, bears]]);
    expect(size(b, now(b, berserker))).toEqual([2, 2]);
  });
  it("Ib Halfheart: 4 damage to what was blocking the Goblin that was sacrificed, and nothing else", () => {
    const b = mainPhase();
    b.play("Ib Halfheart, Goblin Tactician");
    const [goblin, bears] = [b.play("Goblin Piker"), b.play("Grizzly Bears")];
    const [giant, other] = [1, 2].map(() => b.play("Hill Giant", 1));
    attack(b, 0, [[goblin, 1], [bears, 1]]);
    block(b, 1, [[giant!, goblin], [other!, bears]]);
    expect([count(b, "Goblin Piker"), count(b, "Hill Giant")]).toEqual([0, 1]);
    expect(b.game.battlefield.includes(other!.id)).toBe(true);
  });
});

describe("whose card", () => {
  it("Chaos Warp: the owner of the permanent gets the revealed one", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    for (const id of b.game.players[1]!.library.slice()) moveObject(b.game, b.game.objects.get(id)!, Zone.EXILE);
    expect(cast(b, "Chaos Warp", { targets: [[giant.id]] })).toBe(true);
    expect(onBoard(b, "Hill Giant")?.controller).toBe(1);
  });
  it("Sepulchral Primordial: up to one from each opponent's own graveyard", () => {
    const b = mainPhase(3);
    const cards = [b.graveyard("Hill Giant", 1), b.graveyard("Grizzly Bears", 2)];
    const seen: string[][] = [];
    enter(b, "Sepulchral Primordial", [], 0, {
      chooseTargets: (_g: unknown, _p: number, _s: number, slots: number[][]) => (seen.push(...slots.map((s) => names(b, s))), cards.map((c) => [c.id])),
    });
    expect(seen).toEqual([["Hill Giant"], ["Grizzly Bears"]]);
    expect([onBoard(b, "Hill Giant")?.controller, onBoard(b, "Grizzly Bears")?.controller]).toEqual([0, 0]);
  });
  it("Skyclave Shade: castable from the graveyard that turn, not at once", () => {
    const b = mainPhase();
    const shade = b.graveyard("Skyclave Shade");
    enter(b, "Forest");
    expect(now(b, shade).zone).toBe(Zone.GRAVEYARD);
    mana(b);
    b.game.priorityPlayer = 0;
    expect(legalActions(b.game, 0).some((a) => a.source === shade.id)).toBe(true);
    expireAtCleanup(b.game); // CR 514.2
    expect(legalActions(b.game, 0).some((a) => a.source === shade.id)).toBe(false);
  });
});

/** Keywords before an activated ability's cost carry limits of their own (CR 702.57, 702.142, 702.177, 702.178, 702.193). */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { mainPhase, mana, names, resolveAll } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./ability_keywords_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

/** The activations of this object player `pid` has now. */
const ways = (b: RealBoard, obj: GameObject, pid = 0) => {
  b.game.priorityPlayer = pid;
  return legalActions(b.game, pid).filter((a) => (a.kind === ActionKind.ACTIVATE_ABILITY || a.kind === ActionKind.ACTIVATE_MANA_ABILITY) && a.source === obj.id);
};
const use = (b: RealBoard, obj: GameObject) => {
  const [way] = ways(b, obj);
  expect(way).toBeDefined();
  expect(perform(b.game, 0, way!)).toBe(true);
  resolveAll(b);
};
const rich = () => {
  const b = mainPhase();
  setAgent(b.game, 0, {});
  for (let i = 0; i < 4; i += 1) mana(b, 0);
  return b;
};
/** A new turn of the same player's, as far as the limits go. */
const nextTurn = (b: RealBoard) => {
  for (const o of b.game.objects.values()) o.activationsThisTurn.clear();
  b.game.turnHistory.clear();
};

describe("boast (CR 702.142a)", () => {
  it("only if it attacked this turn, and once each turn", () => {
    const b = rich();
    const liberator = b.play("Fearless Liberator", 0);
    expect(ways(b, liberator).length).toBe(0);
    liberator.attackedThisTurn = true;
    use(b, liberator);
    expect([names(b, b.game.battlefield).length, ways(b, liberator).length]).toEqual([2, 0]);
  });

  it("twice each turn with Birgi, in your own turns; two of them add nothing", () => {
    const b = rich();
    const liberator = b.play("Fearless Liberator", 0);
    b.play("Birgi, God of Storytelling // Harnfel, Horn of Bounty", 0);
    liberator.attackedThisTurn = true;
    use(b, liberator);
    b.game.activePlayer = 1;
    expect(ways(b, liberator).length).toBe(0);
    b.game.activePlayer = 0;
    use(b, liberator);
    expect(ways(b, liberator).length).toBe(0);
  });
});

describe("exhaust (CR 702.177a)", () => {
  it("only once, not once each turn", () => {
    const b = rich();
    const paragon = b.play("Pacesetter Paragon", 0);
    use(b, paragon);
    expect([ways(b, paragon).length, paragon.counters.get("+1/+1")]).toEqual([0, 1]);
    nextTurn(b);
    expect(ways(b, paragon).length).toBe(0);
  });

  it("again, once each of your turns, with Elvish Refueler", () => {
    const b = rich();
    const [paragon, refueler] = [b.play("Pacesetter Paragon", 0), b.play("Elvish Refueler", 0)];
    use(b, paragon);
    expect([ways(b, paragon).length, ways(b, refueler).length]).toEqual([0, 1]); // its own hasn't been used
    nextTurn(b);
    expect(ways(b, paragon).length).toBe(1);
    b.game.activePlayer = 1;
    expect(ways(b, paragon).length).toBe(0);
    b.game.activePlayer = 0;
    use(b, paragon);
    expect(ways(b, paragon).length).toBe(0);
  });
});

describe("power-up (CR 702.193a)", () => {
  it("only once; for its mana cost less the turn it entered", () => {
    const b = mainPhase();
    setAgent(b.game, 0, {});
    const drone = b.play("Ultron Drone", 0); // {3}, power-up {6}
    for (let i = 0; i < 3; i += 1) b.play("Island", 0);
    drone.enteredBattlefieldTurn = b.game.turn - 1;
    expect(ways(b, drone).length).toBe(0);
    drone.enteredBattlefieldTurn = b.game.turn;
    use(b, drone);
    for (let i = 0; i < 9; i += 1) b.play("Island", 0);
    expect([drone.counters.get("+1/+1"), ways(b, drone).length]).toEqual([2, 0]);
    nextTurn(b);
    expect(ways(b, drone).length).toBe(0);
  });

  it("an additional time with Wonder Man", () => {
    const b = rich();
    const drone = b.play("Ultron Drone", 0);
    use(b, drone);
    b.play("Wonder Man, Hollywood Hero", 0);
    use(b, drone);
    expect([drone.counters.get("+1/+1"), ways(b, drone).length]).toEqual([4, 0]);
  });
});

describe("forecast (CR 702.57)", () => {
  it("from a hand, in your upkeep, once each turn", () => {
    const b = rich();
    const card = b.hand("Skyscribing", 0);
    moveObject(b.game, b.hand("Hill Giant", 0), Zone.LIBRARY, { toTop: true });
    moveObject(b.game, b.hand("Hill Giant", 1), Zone.LIBRARY, { toTop: true });
    expect(ways(b, card).length).toBe(0);
    b.game.step = Step.UPKEEP;
    for (let i = 0; i < 4; i += 1) mana(b, 0);
    use(b, card);
    expect([player(b.game, 0).hand.length, player(b.game, 1).hand.length, ways(b, card).length]).toEqual([2, 1, 0]);
    b.game.activePlayer = 1;
    nextTurn(b);
    expect(ways(b, card).length).toBe(0);
  });
});

describe("max speed (CR 702.178a)", () => {
  it("only at speed 4", () => {
    const b = rich();
    const surveyor = b.graveyard("Goblin Surveyor", 0);
    expect(ways(b, surveyor).length).toBe(0);
    player(b.game, 0).speed = 4;
    expect(ways(b, surveyor).length).toBe(1);
  });
});

describe("only once each turn, while paying for something (CR 602.5b)", () => {
  it("Wall of Roots pays once each turn", () => {
    const b = mainPhase();
    setAgent(b.game, 0, {});
    const wall = b.play("Wall of Roots", 0);
    const [first, second] = [b.hand("Llanowar Elves", 0), b.hand("Llanowar Elves", 0)];
    b.game.priorityPlayer = 0;
    const casts = (o: GameObject) => legalActions(b.game, 0).filter((a) => a.kind === ActionKind.CAST_SPELL && a.source === o.id);
    expect(perform(b.game, 0, casts(first)[0]!)).toBe(true);
    resolveAll(b);
    b.game.priorityPlayer = 0;
    expect([wall.counters.get("-0/-1"), casts(second).length, ways(b, wall).length]).toEqual([1, 0, 0]);
    nextTurn(b);
    b.game.priorityPlayer = 0;
    expect(casts(second).length).toBe(1);
  });
});

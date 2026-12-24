/**
 * Choices the player makes that the engine made for them (F150): proliferate
 * (CR 701.34a) and what is tapped or exiled to pay a cost (CR 601.2b, 602.2b).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { addRealDocuments, RealBoard } from "./real_cards";
import DOCS from "./choices_cards.json";

addRealDocuments(DOCS as unknown as CardDocument[]);

function board(players = 2): RealBoard {
  const b = new RealBoard(players);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 5);
  return b;
}
function activate(b: RealBoard, card: GameObject): void {
  const act = legalActions(b.game, 0).find((a) => (a.kind === ActionKind.ACTIVATE_ABILITY || a.kind === ActionKind.ACTIVATE_MANA_ABILITY) && a.source === card.id)!;
  expect(perform(b.game, 0, act)).toBe(true);
  settle(b.game);
  while (b.game.stack.length > 0) resolveTop(b.game);
}

describe("proliferate (CR 701.34a)", () => {
  function proliferate(agent: Record<string, unknown>): { counters: number[]; poison: number[]; energy: number } {
    const b = board(3);
    const mine = b.play("Grizzly Bears", 0);
    const theirs = b.play("Hill Giant", 1);
    mine.counters.set("+1/+1", 1);
    theirs.counters.set("+1/+1", 1);
    player(b.game, 0).energy = 2;
    player(b.game, 1).poison = 9;
    setAgent(b.game, 0, agent);
    activate(b, b.play("Throne of Geth", 0));
    return { counters: [mine, theirs].map((o) => o.counters.get("+1/+1")!), poison: b.game.players.map((p) => p.poison), energy: player(b.game, 0).energy };
  }

  it("by default: your own permanents, your energy, and an opponent's poison", () => {
    expect(proliferate({})).toEqual({ counters: [2, 1], poison: [0, 10, 0], energy: 3 });
  });

  it("offers every permanent and player with a counter, and gives them to those chosen", () => {
    let offered: number[] = [];
    const chosen = proliferate({
      chooseProliferate: (_g: unknown, _p: unknown, _s: unknown, permanents: number[], players: number[]) => {
        offered = [permanents.length, players.length];
        return { permanents: permanents.slice(1), players: [] };
      },
    });
    expect(offered).toEqual([2, 2]);
    expect(chosen).toEqual({ counters: [1, 2], poison: [0, 9, 0], energy: 2 });
  });
});

describe("what a cost is paid with", () => {
  const paying = (b: RealBoard, ...objects: GameObject[]): void => {
    setAgent(b.game, 0, { chooseCostPermanents: () => objects });
  };

  it("Springleaf Drum taps the creature the player picks", () => {
    const b = board();
    const [first, second] = [b.play("Hill Giant", 0), b.play("Ornithopter", 0)];
    paying(b, second);
    activate(b, b.play("Springleaf Drum", 0));
    expect([first.tapped, second.tapped]).toEqual([false, true]);
  });

  it("Grim Lavamancer exiles the cards the player picks, or the cheapest if they don't say", () => {
    for (const says of [true, false]) {
      const b = board();
      const lavamancer = b.play("Grim Lavamancer", 0);
      const cards = ["Forest", "Mountain", "Hill Giant", "Shock"].map((n) => moveObject(b.game, b.hand(n, 0), Zone.GRAVEYARD));
      if (says) paying(b, cards[2]!, cards[3]!);
      else setAgent(b.game, 0, {});
      activate(b, lavamancer);
      const left = cards.map((o) => player(b.game, 0).graveyard.includes(o.id));
      expect(left).toEqual(says ? [true, true, false, false] : [false, false, true, true]);
    }
  });
});

it("the legend rule: its controller chooses which one stays (CR 704.5j)", () => {
  for (const older of [true, false]) {
    const b = board();
    const hounds = [b.play("Isamaru, Hound of Konda", 0), b.play("Isamaru, Hound of Konda", 0)];
    if (older) setAgent(b.game, 0, { chooseLegendToKeep: (_g: unknown, _p: unknown, legends: GameObject[]) => legends[0] });
    settle(b.game);
    expect(hounds.map((o) => b.game.battlefield.includes(o.id))).toEqual([older, !older]);
  }
});

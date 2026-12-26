// Voting (CR 701.38), on real cards: "Starting with you, each player votes for ...".
import { describe, expect, it } from "vitest";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import "../../src/rules/match";
import { setAgent } from "./agent_util";
import { cast, enter, life, mainPhase, names, onBoard, resolveAll } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./votes_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

/** Everyone votes for the option they are given, in the order they are asked. */
function ballots(b: RealBoard, votes: Record<number, number | number[]>, asked: number[] = []): Record<number, Record<string, unknown>> {
  const agents: Record<number, Record<string, unknown>> = {};
  for (const p of b.game.players) {
    const mine = [votes[p.id] ?? 0].flat();
    agents[p.id] = {
      chooseVote: () => {
        asked.push(p.id);
        return mine.length > 1 ? mine.shift()! : mine[0]!;
      },
    };
    setAgent(b.game, p.id, agents[p.id]!);
  }
  return agents;
}

describe("votes", () => {
  it("Plea for Power: time wins, knowledge wins, and a tie is knowledge", () => {
    for (const [votes, extra, drawn] of [[{ 0: 0, 1: 0, 2: 1, 3: 0 }, 1, 0], [{ 0: 1, 1: 1, 2: 1, 3: 0 }, 0, 3], [{ 0: 0, 1: 0, 2: 1, 3: 1 }, 0, 3]] as const) {
      const b = mainPhase(4);
      const asked: number[] = [];
      const me = ballots(b, votes, asked);
      cast(b, "Plea for Power", { more: me[0] });
      expect(asked).toEqual([0, 1, 2, 3]); // starting with you, in turn order
      expect(b.game.extraTurns.length).toBe(extra);
      expect(player(b.game, 0).hand.length).toBe(drawn);
    }
  });

  it("Council's Judgment exiles each permanent tied for most votes, of those you don't control", () => {
    for (const players of [2, 3]) {
      const b = mainPhase(players);
      const bears = b.play("Grizzly Bears", 1);
      const ring = b.play("Sol Ring", 1);
      const mine = b.play("Ornithopter", 0);
      b.play("Mountain", 1);
      const seen: number[][] = [];
      const vote = (id: number) => ({ chooseObjectToVoteFor: (_g: unknown, _p: number, among: readonly number[]) => (seen.push([...among]), id) });
      setAgent(b.game, 1, vote(ring.id));
      if (players === 3) setAgent(b.game, 2, vote(mine.id)); // not a choice: the first that is, the Bears
      cast(b, "Council's Judgment", { more: vote(bears.id) });
      expect(seen[0]).toEqual([bears.id, ring.id]);
      expect(onBoard(b, "Ornithopter")).toBeDefined();
      expect(names(b, b.game.exile)).toEqual(players === 2 ? ["Grizzly Bears", "Sol Ring"] : ["Grizzly Bears"]);
    }
  });

  it("Tivit votes twice, and counts each vote", () => {
    const b = mainPhase(3);
    const me = ballots(b, { 0: [0, 1], 1: 1, 2: 1 });
    enter(b, "Tivit, Seller of Secrets", [], 0, me[0]);
    const made = names(b, b.game.battlefield);
    expect(made.filter((n) => n.startsWith("Clue")).length).toBe(1);
    expect(made.filter((n) => n.startsWith("Treasure")).length).toBe(3);
  });

  it("Grudge Keeper punishes opponents who voted for what you didn't", () => {
    const b = mainPhase(3);
    b.play("Grudge Keeper");
    const me = ballots(b, { 0: 0, 1: 0, 2: 1 });
    cast(b, "Plea for Power", { more: me[0] });
    resolveAll(b);
    expect(life(b)).toEqual([40, 40, 38]);
  });

  it("Magister of Worth: grace brings back each player's own creatures, condemnation spares only it", () => {
    for (const grace of [true, false]) {
      const b = mainPhase(3);
      b.graveyard("Grizzly Bears", 1);
      b.graveyard("Isamaru, Hound of Konda", 0);
      b.graveyard("Sol Ring", 0);
      b.play("Ornithopter", 2);
      const choice = grace ? 0 : 1;
      const me = ballots(b, { 0: choice, 1: choice, 2: choice });
      enter(b, "Magister of Worth", [], 0, me[0]);
      if (grace) {
        expect(onBoard(b, "Grizzly Bears")!.controller).toBe(1);
        expect(names(b, b.game.battlefield)).toEqual(["Grizzly Bears", "Isamaru, Hound of Konda", "Magister of Worth", "Ornithopter"]);
      } else {
        expect(names(b, b.game.battlefield)).toEqual(["Magister of Worth"]);
        expect(player(b.game, 1).graveyard.length).toBe(1);
      }
    }
  });

  it("Truth or Consequences: a card for each truth, and 3 damage for each consequence to one opponent at random", () => {
    const b = mainPhase(3);
    const me = ballots(b, { 0: 0, 1: 1, 2: 1 });
    cast(b, "Truth or Consequences", { more: me[0] });
    expect(player(b.game, 0).hand.length).toBe(1);
    expect([...life(b).slice(1)].sort()).toEqual([34, 40]);
    expect(life(b)[0]).toBe(40);
  });

  it("Custodi Squire returns the card with the most votes", () => {
    const b = mainPhase(3);
    const ring = b.graveyard("Sol Ring");
    const bears = b.graveyard("Grizzly Bears");
    b.graveyard("Mountain");
    const vote = (id: number) => ({ chooseObjectToVoteFor: () => id });
    setAgent(b.game, 1, vote(bears.id));
    setAgent(b.game, 2, vote(bears.id));
    enter(b, "Custodi Squire", [], 0, vote(ring.id));
    expect(names(b, player(b.game, 0).hand)).toEqual(["Grizzly Bears"]);
    expect(b.game.objects.get(ring.id)!.zone).toBe(Zone.GRAVEYARD);
  });
});

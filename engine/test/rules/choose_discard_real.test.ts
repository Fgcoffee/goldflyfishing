// choose-discard-from-hand (CR 701.9b: some effects "allow another player to
// choose which card is discarded"), on real cards: Duress ("Target opponent
// reveals their hand. You choose a noncreature, nonland card from it. That
// player discards that card.") and Thoughtseize ("... a nonland card ...").
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { playerTarget } from "../../src/kernel/ids";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function castAt(b: RealBoard, name: string, generic: number, victim: number, agent?: object): void {
  board = b;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, Object.assign(new PassingAgent(), p.id === 0 ? agent ?? {} : {}));
  const spell = b.hand(name, 0);
  addMana(player(b.game, 0).manaPool, manaKind(Color.BLACK), 1);
  addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), generic);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === spell.id)!;
  expect(perform(b.game, 0, { ...act, targets: [[playerTarget(victim)]] })).toBe(true);
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}

let board: RealBoard;
function now(o: GameObject): GameObject {
  while (o.supersededBy && board.game.objects.has(o.supersededBy)) o = board.game.objects.get(o.supersededBy)!;
  return o;
}
const zones = (cards: GameObject[]) => cards.map((c) => now(c).zone);

describe("choose-discard-from-hand: Duress, Thoughtseize", () => {
  it("Duress takes the noncreature, nonland card: Lightning Bolt goes, Bears and Forest stay", () => {
    const b = new RealBoard();
    const hand = [b.hand("Grizzly Bears", 1), b.hand("Forest", 1), b.hand("Lightning Bolt", 1)];
    castAt(b, "Duress", 0, 1);
    expect(zones(hand)).toEqual([Zone.HAND, Zone.HAND, Zone.GRAVEYARD]);
    expect(IMPLEMENTED_DUMMIES.has("choose-discard-from-hand")).toBe(true);
  });
  it("Duress against creatures and lands only: nothing is discarded", () => {
    const b = new RealBoard();
    const hand = [b.hand("Grizzly Bears", 1), b.hand("Forest", 1)];
    castAt(b, "Duress", 0, 1);
    expect(zones(hand)).toEqual([Zone.HAND, Zone.HAND]);
  });
  it("Thoughtseize: the caster picks among nonland cards (default: greatest mana value); 2 life lost", () => {
    const b = new RealBoard();
    const hand = [b.hand("Sol Ring", 1), b.hand("Grizzly Bears", 1), b.hand("Forest", 1)];
    const life = player(b.game, 0).life;
    castAt(b, "Thoughtseize", 0, 1);
    expect(zones(hand)).toEqual([Zone.HAND, Zone.GRAVEYARD, Zone.HAND]);
    expect(player(b.game, 0).life).toBe(life - 2);
  });
  it("the chooser is the caster's agent, not the discarding player", () => {
    const b = new RealBoard();
    const hand = [b.hand("Sol Ring", 1), b.hand("Grizzly Bears", 1)];
    castAt(b, "Thoughtseize", 0, 1, { chooseDiscardFrom: (_g: unknown, chooser: number) => (chooser === 0 ? hand[0]!.id : -1) });
    expect(zones(hand)).toEqual([Zone.GRAVEYARD, Zone.HAND]);
  });
});

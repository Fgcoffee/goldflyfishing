// Things picked at random (CR 701.9b, 608.2d: nobody chooses), an opponent
// chosen as something resolves, and "each player returns ... their graveyard".
import { describe, expect, it } from "vitest";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import "../../src/rules/match";
import { addCounters, dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import { playerTarget } from "../../src/kernel/ids";
import { randrange } from "../../src/kernel/random";
import { setAgent } from "./agent_util";
import { activate, cast, dies, enter, fire, life, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./random_and_chosen_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

const hand = (b: RealBoard, pid = 0): string[] => names(b, player(b.game, pid).hand);
const grave = (b: RealBoard, pid = 0): string[] => names(b, player(b.game, pid).graveyard);
/** An agent that would always pick the first thing offered, and says what it was asked. */
const asking = (asked: string[]): Record<string, unknown> => ({
  chooseObjects: (_g: unknown, _p: number, effect: { text?: string }, among: readonly unknown[], n: number) => (asked.push(String(effect.text)), among.slice(0, n)),
  chooseDiscard: (_g: unknown, _p: number, among: readonly number[], n: number) => (asked.push("discard"), among.slice(0, n)),
});

describe("at random", () => {
  it("Make a Wish: two different cards, over many games each of them sometimes, and nobody is asked", () => {
    const seen = new Set<string>();
    for (let i = 0; i < 40; i += 1) {
      const b = mainPhase(2);
      for (const n of ["Sol Ring", "Mountain", "Grizzly Bears", "Hill Giant"]) b.graveyard(n);
      for (let skip = 0; skip < i; skip += 1) randrange(b.game.rng, 10);
      const asked: string[] = [];
      cast(b, "Make a Wish", { more: asking(asked) });
      expect(asked).toEqual([]);
      expect(hand(b).length).toBe(2);
      expect(grave(b).length).toBe(3); // the two left and the spell
      for (const n of hand(b)) seen.add(n);
    }
    expect(seen.size).toBe(4);
  });

  it("Haunted Fengraf: only a creature card", () => {
    const b = mainPhase(2);
    const land = b.play("Haunted Fengraf");
    b.graveyard("Sol Ring");
    b.graveyard("Grizzly Bears");
    const asked: string[] = [];
    expect(activate(b, land, { more: asking(asked) })).toBe(true);
    expect(hand(b)).toEqual(["Grizzly Bears"]);
    expect(asked).toEqual([]);
  });

  it("Rag Man: the opponent discards a creature card, not one they choose", () => {
    const b = mainPhase(2);
    const man = b.play("Rag Man");
    b.hand("Sol Ring", 1);
    b.hand("Grizzly Bears", 1);
    b.hand("Hill Giant", 1);
    const asked: string[] = [];
    setAgent(b.game, 1, asking(asked));
    activate(b, man, { targets: [[playerTarget(1)]] });
    expect(asked).toEqual([]);
    expect(hand(b, 1).length).toBe(2);
    expect(hand(b, 1)).toContain("Sol Ring");
  });

  it("Moldgraf Monstrosity: exiled first, so it's never one of the two", () => {
    const b = mainPhase(2);
    const it = b.play("Moldgraf Monstrosity");
    for (const n of ["Sol Ring", "Grizzly Bears", "Hill Giant"]) b.graveyard(n);
    dies(b, it);
    expect(names(b, b.game.battlefield)).toEqual(["Grizzly Bears", "Hill Giant"]);
    expect(names(b, b.game.exile)).toEqual(["Moldgraf Monstrosity"]);
    expect(grave(b)).toEqual(["Sol Ring"]);
  });
});

describe("choose an opponent", () => {
  it("Skullwinder: they return a card of their own, which they choose", () => {
    const b = mainPhase(3);
    const mine = b.graveyard("Sol Ring");
    for (const n of ["Mountain", "Grizzly Bears"]) b.graveyard(n, 2);
    b.graveyard("Hill Giant", 1);
    setAgent(b.game, 2, { chooseObjects: (_g: unknown, _p: number, _e: unknown, among: readonly { id: number }[]) => among.filter((o) => b.chars(b.game.objects.get(o.id)!).name === "Grizzly Bears") });
    enter(b, "Skullwinder", [[mine.id]], 0, { chooseOpponent: () => 2 });
    expect([0, 1, 2].map((p) => hand(b, p))).toEqual([["Sol Ring"], [], ["Grizzly Bears"]]);
  });

  it("Benevolent Offering: a different opponent each time, if you like", () => {
    const b = mainPhase(3);
    const said = [1, 2];
    b.play("Grizzly Bears", 2);
    cast(b, "Benevolent Offering", { more: { chooseOpponent: () => said.shift()! } });
    const spirits = b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => b.chars(o).name === "Spirit Token");
    expect([0, 1, 2].map((p) => spirits.filter((o) => o.controller === p).length)).toEqual([3, 3, 0]);
    expect(life(b)).toEqual([46, 40, 42]);
  });

  it("Intellectual Offering: untaps what you control and what they control", () => {
    const b = mainPhase(3);
    const mine = [b.play("Sol Ring"), b.play("Mountain")];
    const theirs = b.play("Sol Ring", 2);
    const other = b.play("Sol Ring", 1);
    for (const o of [...mine, theirs, other]) o.tapped = true;
    const said = [1, 2];
    cast(b, "Intellectual Offering", { more: { chooseOpponent: () => said.shift()! } });
    expect(b.game.players.map((p) => p.hand.length)).toEqual([3, 3, 0]);
    expect([...mine, theirs, other].map((o) => o.tapped)).toEqual([false, true, false, true]);
  });
});

describe("each player, their own", () => {
  const graves = (): RealBoard => {
    const b = mainPhase(2);
    for (const n of ["Sol Ring", "Grizzly Bears", "Hill Giant"]) b.graveyard(n);
    for (const n of ["Ornithopter", "Mountain"]) b.graveyard(n, 1);
    return b;
  };
  it("Empty the Catacombs: creature cards to hand", () => {
    const b = graves();
    cast(b, "Empty the Catacombs");
    expect([hand(b), hand(b, 1)]).toEqual([["Grizzly Bears", "Hill Giant"], ["Ornithopter"]]);
    expect(grave(b, 1)).toEqual(["Mountain"]);
  });
  it("Roar of Reclamation: artifact cards onto the battlefield, each under its owner's control", () => {
    const b = graves();
    cast(b, "Roar of Reclamation");
    expect(names(b, b.game.battlefield)).toEqual(["Ornithopter", "Sol Ring"]);
    expect([onBoard(b, "Sol Ring")!.controller, onBoard(b, "Ornithopter")!.controller]).toEqual([0, 1]);
  });
  it("Pyrrhic Revival: each with a -1/-1 counter, under its owner's control", () => {
    const b = graves();
    cast(b, "Pyrrhic Revival");
    expect(size(b, onBoard(b, "Grizzly Bears")!)).toEqual([1, 1]);
    expect(size(b, onBoard(b, "Ornithopter")!)).toEqual([-1, 1]);
    expect(onBoard(b, "Ornithopter")!.controller).toBe(1);
  });
});

describe("the one just named", () => {
  it("Sneak Attack: haste, and sacrificed at the next end step", () => {
    const b = mainPhase(2);
    const sneak = b.play("Sneak Attack");
    const giant = b.hand("Hill Giant");
    b.play("Grizzly Bears");
    activate(b, sneak, { more: { chooseOptional: () => true, chooseObjects: () => [giant] } });
    expect(onBoard(b, "Hill Giant")).toBeDefined();
    expect(b.chars(onBoard(b, "Hill Giant")!).abilities.some((a) => a.keyword === "haste")).toBe(true);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(names(b, b.game.battlefield)).toEqual(["Grizzly Bears", "Sneak Attack"]);
  });

  it("Double Major: any creature spell of yours, and a legend's copy isn't legendary", () => {
    for (const name of ["Isamaru, Hound of Konda", "Grizzly Bears"]) {
      const b = mainPhase(2);
      mana(b, 0);
      b.game.priorityPlayer = 0;
      const card = b.hand(name);
      perform(b.game, 0, legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!);
      cast(b, "Double Major", { targets: [[b.game.stack[0]!]] });
      const both = b.game.battlefield.map((id) => b.chars(b.game.objects.get(id)!));
      expect(both.length).toBe(2);
      expect(both.map((c) => c.power)).toEqual([2, 2]);
    }
  });

  it("Unlucky Witness: one of the two, not both", () => {
    const b = mainPhase(2);
    const witness = b.play("Unlucky Witness");
    dies(b, witness);
    expect(names(b, b.game.exile)).toEqual(["Mountain", "Mountain"]);
    const plays = (): number => legalActions(b.game, 0).filter((a) => a.kind === ActionKind.PLAY_LAND).length;
    player(b.game, 0).maxLands = 2;
    b.game.priorityPlayer = 0;
    expect(plays()).toBe(2);
    perform(b.game, 0, legalActions(b.game, 0).find((a) => a.kind === ActionKind.PLAY_LAND)!);
    expect(plays()).toBe(0);
  });

  it("Kediss: that much to each other opponent", () => {
    const b = mainPhase(4);
    b.play("Kediss, Emberclaw Familiar");
    const legend = b.play("Isamaru, Hound of Konda");
    const other = b.play("Grizzly Bears");
    legend.isCommander = true;
    dealDamage(b.game, 2 as never, 2, { source: legend.id, sourceController: 0, combat: true });
    resolveAll(b);
    expect(life(b)).toEqual([40, 38, 38, 38]);
    dealDamage(b.game, 2 as never, 2, { source: other.id, sourceController: 0, combat: true });
    resolveAll(b);
    expect(life(b)).toEqual([40, 38, 36, 38]);
  });

  it("Trial of a Time Lord: each exiled card goes under its owner's library if guilty wins", () => {
    for (const guilty of [true, false]) {
      const b = mainPhase(3);
      const bears = b.play("Grizzly Bears", 1);
      const saga = b.play("Trial of a Time Lord");
      setAgent(b.game, 0, { chooseTargets: () => [[bears.id]], chooseVote: (_g: unknown, _p: number, options: readonly string[]) => options.indexOf(guilty ? "guilty" : "innocent") });
      for (const pid of [1, 2]) setAgent(b.game, pid, { chooseVote: (_g: unknown, _p: number, options: readonly string[]) => options.indexOf(guilty ? "guilty" : "innocent") });
      addCounters(b.game, saga, "lore", 1);
      resolveAll(b);
      expect(onBoard(b, "Grizzly Bears")).toBeUndefined();
      addCounters(b.game, saga, "lore", 3);
      resolveAll(b);
      const library = player(b.game, 1).library;
      expect(b.chars(b.game.objects.get(library[library.length - 1]!)!).name).toBe(guilty ? "Grizzly Bears" : "Mountain");
      expect(onBoard(b, "Grizzly Bears") === undefined).toBe(guilty); // back, once the Saga has gone
    }
  });
});
void Zone;

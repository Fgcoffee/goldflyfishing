/** "Target opponent may ... If they do / don't, ...": who is asked, who does it, and what follows (CR 608.2d), on real cards. */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player, turnHistoryKey } from "../../src/kernel/game";
import { playerTarget } from "../../src/kernel/ids";
import { counterCount } from "../../src/kernel/gameobject";
import { addCounters } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { attackers, declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, aim, cast, enter, fire, life, mainPhase, names, onBoard, resolveAll } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./they_do_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

const hand = (b: RealBoard, pid = 0): number => player(b.game, pid).hand.length;
const says = (b: RealBoard, pid: number, yes: boolean, more: Record<string, unknown> = {}) => setAgent(b.game, pid, { chooseOptional: () => yes, ...more });
/** A big card on top of player 0's library. */
const onTop = (b: RealBoard, name: string) => moveObject(b.game, b.hand(name), Zone.LIBRARY, { toTop: true });

describe("may have this happen", () => {
  it("Risk Factor: 4 damage to them, or you draw three", () => {
    const b = mainPhase();
    says(b, 1, true);
    cast(b, "Risk Factor", { targets: [[playerTarget(1)]] });
    expect(life(b)).toEqual([40, 36]);
    expect(hand(b)).toBe(0);
    says(b, 1, false);
    cast(b, "Risk Factor", { targets: [[playerTarget(1)]] });
    expect(life(b)).toEqual([40, 36]);
    expect(hand(b)).toBe(3);
  });
  it("Combustible Gearhulk: you draw, not they; or damage by what you milled", () => {
    const b = mainPhase();
    says(b, 1, true);
    enter(b, "Combustible Gearhulk", [[playerTarget(1)]]);
    expect([hand(b), hand(b, 1)]).toEqual([3, 0]);
    onTop(b, "Craw Wurm");
    onTop(b, "Hill Giant");
    says(b, 1, false);
    enter(b, "Combustible Gearhulk", [[playerTarget(1)]]);
    expect(life(b)).toEqual([40, 30]); // 6 + 4 + 0
  });
  it("Palantír of Orthanc: mills one for each influence counter, and they lose the milled cards' mana value", () => {
    const b = mainPhase();
    const orb = b.play("Palantír of Orthanc");
    orb.counters.set("influence", 1); // the trigger puts a second one on it
    onTop(b, "Hill Giant");
    onTop(b, "Craw Wurm");
    says(b, 1, false);
    aim(b, [[playerTarget(1)]], 0, { orderScry: (_g: unknown, _p: unknown, ids: number[]) => [ids, []] });
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(counterCount(orb, "influence")).toBe(2);
    expect(player(b.game, 0).graveyard).toHaveLength(2);
    expect(40 - life(b)[1]!).toBe(player(b.game, 0).graveyard.reduce((n, id) => n + ({ "Craw Wurm": 6, "Hill Giant": 4 }[b.chars(b.game.objects.get(id)!).name] ?? 0), 0));
    says(b, 1, true);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(hand(b)).toBe(1);
  });
  it("Shakedown Heavy: untapped and out of combat, itself and no other attacker", () => {
    const b = mainPhase();
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    const heavy = b.play("Shakedown Heavy");
    const other = b.play("Craw Wurm");
    for (const o of [heavy, other]) o.summoningSick = false;
    setAgent(b.game, 0, { declareAttackers: () => new Map([[heavy.id, 1], [other.id, 1]]) });
    says(b, 1, true);
    declareAttackers(b.game);
    expect([heavy.tapped, other.tapped]).toEqual([true, true]);
    resolveAll(b);
    expect(hand(b)).toBe(1);
    expect([heavy.tapped, other.tapped]).toEqual([false, true]);
    expect([...attackers(b.game).keys()]).toEqual([other.id]);
  });
});

describe("if they do", () => {
  it("Chain of Vapor: its controller may sacrifice a land and copy it, over and over", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 1);
    const mine = b.play("Hill Giant");
    b.play("Forest", 1);
    setAgent(b.game, 1, { chooseOptional: () => true, chooseNewTargets: () => [[mine.id]] });
    setAgent(b.game, 0, { chooseOptional: () => false });
    cast(b, "Chain of Vapor", { targets: [[bears.id]], more: { chooseOptional: () => false } });
    expect(onBoard(b, "Grizzly Bears")).toBeUndefined();
    expect(onBoard(b, "Forest")).toBeUndefined();
    expect(onBoard(b, "Hill Giant")).toBeUndefined();
    expect(names(b, player(b.game, 1).hand)).toEqual(["Grizzly Bears"]);
  });
  it("Chain of Vapor on what they stole: the thief is asked, both times", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    bears.controller = bears.baseController = 1;
    const mine = b.play("Hill Giant");
    b.play("Forest", 1);
    setAgent(b.game, 1, { chooseOptional: () => true, chooseNewTargets: () => [[mine.id]] });
    cast(b, "Chain of Vapor", { targets: [[bears.id]], more: { chooseOptional: () => false } });
    expect(onBoard(b, "Forest")).toBeUndefined();
    expect(onBoard(b, "Hill Giant")).toBeUndefined();
    expect(names(b, player(b.game, 0).hand)).toEqual(["Grizzly Bears", "Hill Giant"]);
  });
  it("Stiltzkin: a card for a permanent handed over", () => {
    const b = mainPhase();
    const moogle = b.play("Stiltzkin, Moogle Merchant");
    moogle.summoningSick = false;
    const land = b.play("Forest");
    expect(activate(b, moogle, { targets: [[playerTarget(1)], [land.id]] })).toBe(true);
    expect(b.chars(land) && land.controller).toBe(1);
    expect(hand(b)).toBe(1);
  });
  it("Braids's Frightful Return, III: a permanent of theirs, or 2 life and your card", () => {
    const b = mainPhase();
    const third = (yes: boolean) => {
      const saga = b.play("Braids's Frightful Return");
      saga.counters.set("lore", 2);
      setAgent(b.game, 0, { chooseTargets: () => [[playerTarget(1)]], chooseOptional: () => false });
      says(b, 1, yes);
      addCounters(b.game, saga, "lore", 1);
      resolveAll(b);
    };
    const giant = b.play("Hill Giant", 1);
    third(true);
    expect([life(b)[1], hand(b)]).toEqual([40, 0]);
    expect(b.game.battlefield).not.toContain(giant.id);
    third(true); // nothing left to sacrifice
    expect([life(b)[1], hand(b)]).toEqual([38, 1]);
  });
  it("Don't Make a Sound: surveil only if they paid", () => {
    for (const [lands, countered] of [[2, false], [0, true]] as const) {
      const b = mainPhase();
      const giant = b.hand("Hill Giant", 1);
      const spell = moveObject(b.game, giant, Zone.STACK, { toPlayer: 1 });
      addMana(player(b.game, 1).manaPool, manaKind(0), lands);
      cast(b, "Don't Make a Sound", { targets: [[spell.id]] });
      expect(player(b.game, 1).graveyard.length).toBe(countered ? 1 : 0);
      expect(b.game.turnHistory.has(turnHistoryKey(EventKind.SURVEILLED, 0))).toBe(!countered);
    }
  });
  it("Apathy: an empty hand can't discard, so the creature stays tapped", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 1);
    const aura = b.play("Apathy");
    aura.attachedTo = bears.id;
    bears.attachments.push(aura.id);
    bears.tapped = true;
    says(b, 1, true);
    b.game.activePlayer = 1;
    fire(b, EventKind.UPKEEP, { player: 1 });
    expect(bears.tapped).toBe(true);
    b.hand("Shock", 1);
    fire(b, EventKind.UPKEEP, { player: 1 });
    expect(hand(b, 1)).toBe(0);
    expect(bears.tapped).toBe(false);
  });
});

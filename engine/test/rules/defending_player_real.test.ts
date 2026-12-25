/**
 * "Defending player" is one player, the one the attacker is attacking (CR
 * 508.5a), and still is once the attacker has left combat (CR 508.5). Also
 * "nonartifact, nonblack": each "non-" word narrows the same noun.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { event, EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { gainLife } from "../../src/rules/cr100_game_concepts/actions";
import { emit } from "../../src/rules/emit";
import { legalActions } from "../../src/rules/legality";
import { destroy } from "../../src/rules/cr100_game_concepts/actions";
import { setAgent } from "./agent_util";
import CARDS from "./defending_player_cards.json";
import { addRealDocuments, RealBoard } from "./real_cards";

addRealDocuments(CARDS as unknown as CardDocument[]);

function board(): RealBoard {
  const b = new RealBoard(4);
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
function attack(b: RealBoard, attacks: readonly [GameObject, number][]): void {
  for (const [o] of attacks) o.summoningSick = false;
  setAgent(b.game, 0, { declareAttackers: () => new Map(attacks.map(([o, p]) => [o.id, p])) });
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  declareAttackers(b.game);
  settle(b.game);
}
function cast(b: RealBoard, name: string, target?: GameObject): boolean {
  const card = b.hand(name, 0);
  for (const c of [Color.BLACK, Color.WHITE]) addMana(player(b.game, 0).manaPool, manaKind(c), 6);
  if (target) setAgent(b.game, 0, { chooseTargets: (_g: unknown, _p: unknown, _e: unknown, legal: readonly number[]) => (legal.includes(target.id) ? [target.id] : []) });
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  if (act === undefined || !perform(b.game, 0, act)) return false;
  resolveAll(b);
  return true;
}
const lives = (b: RealBoard): number[] => b.game.players.map((p) => p.life);
const there = (b: RealBoard, o: GameObject): boolean => b.game.battlefield.includes(o.id);

describe("defending player", () => {
  it("afflict: only the player it attacks loses life (CR 702.130a, 508.5a)", () => {
    const b = board();
    const khenra = b.play("Khenra Eternal");
    const blocker = b.play("Hill Giant", 2);
    const before = lives(b);
    attack(b, [[khenra, 2]]);
    setAgent(b.game, 2, { declareBlockers: () => new Map([[blocker.id, [khenra.id]]]) });
    b.game.step = Step.DECLARE_BLOCKERS;
    declareBlockers(b.game);
    resolveAll(b);
    expect(lives(b).map((life, p) => before[p]! - life)).toEqual([0, 0, 1, 0]);
  });

  it.each(["alone", "with another attacker elsewhere"])("still the player it was attacking once it is destroyed, %s (CR 508.5)", (how) => {
    const b = board();
    const thraximundar = b.play("Thraximundar");
    const other = b.play("Hill Giant");
    const victims = [1, 2, 3].map((p) => b.play("Grizzly Bears", p));
    attack(b, how === "alone" ? [[thraximundar, 2]] : [[thraximundar, 2], [other, 3]]);
    expect(b.game.stack).toHaveLength(1);
    destroy(b.game, thraximundar);
    settle(b.game);
    expect(there(b, thraximundar)).toBe(false);
    resolveAll(b);
    expect(victims.map((o) => there(b, o))).toEqual([true, false, true]);
  });
});

describe('"nonartifact, nonblack"', () => {
  it("Shriekmaw can't target a black creature or an artifact creature", () => {
    for (const [name, dies] of [["Grizzly Bears", true], ["Vampire Nighthawk", false], ["Bronze Sable", false]] as const) {
      const b = board();
      const victim = b.play(name, 1);
      cast(b, "Shriekmaw", victim);
      expect([name, there(b, victim)]).toEqual([name, !dies]);
    }
  });

  it("Urborg Stalker asks for a permanent that is neither black nor a land, of the player whose upkeep it is", () => {
    for (const [name, lost] of [["Forest", 0], ["Vampire Nighthawk", 0], ["Grizzly Bears", 1]] as const) {
      const b = board();
      b.play("Urborg Stalker");
      b.play(name, 1);
      const before = player(b.game, 1).life;
      b.game.activePlayer = 1;
      b.game.phase = Phase.BEGINNING;
      b.game.step = Step.UPKEEP;
      emit(b.game, event(EventKind.UPKEEP, { player: 1 }));
      resolveAll(b);
      expect([name, before - player(b.game, 1).life]).toEqual([name, lost]);
    }
  });
});

describe("a paragraph that speaks of the target before it", () => {
  it.each([true, false])("Foolish Fate: its controller loses 3 life if you gained life this turn (%s)", (gained) => {
    const b = board();
    const bears = b.play("Grizzly Bears", 2);
    if (gained) gainLife(b.game, 0, 1);
    const before = lives(b);
    expect(cast(b, "Foolish Fate", bears)).toBe(true);
    expect(there(b, bears)).toBe(false);
    expect(lives(b).map((life, p) => before[p]! - life)).toEqual([0, 0, gained ? 3 : 0, 0]);
  });
});

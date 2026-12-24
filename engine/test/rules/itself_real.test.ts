/**
 * What an ability does to its own source, and doesn't: damage to players is
 * dealt to players only; "this card" is the card the source became as it
 * left (CR 400.7e); "for each spell they've cast" counts that player's.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { combatOf } from "../../src/rules/match/matching";
import { event, EventKind } from "../../src/kernel/events";
import { emit } from "../../src/rules/emit";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import ITSELF_CARDS from "./itself_cards.json";
import { addRealDocuments, RealBoard } from "./real_cards";

addRealDocuments(ITSELF_CARDS as unknown as CardDocument[]);

interface Said {
  targets?: readonly GameObject[];
  mode?: number;
  x?: number;
  face?: number;
  /** A player to target instead. */
  player?: number;
}

function board(): RealBoard {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  return b;
}
function library(b: RealBoard, ...topmostLast: string[]): GameObject[] {
  return topmostLast.map((name) => moveObject(b.game, b.hand(name, 0), Zone.LIBRARY, { toTop: true }));
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
function act(b: RealBoard, source: GameObject, said: Said = {}, ability = -1): void {
  const targets = said.targets ?? [];
  setAgent(b.game, 0, {
    chooseTargets: (_g: Game, _p: number, _s: number, groups: readonly (readonly number[])[]) =>
      groups.map((group, i) => (said.player !== undefined && group.includes(playerTarget(said.player)) ? [playerTarget(said.player)] : targets[i] !== undefined && group.includes(targets[i]!.id) ? [targets[i]!.id] : group.slice(0, 1))),
    chooseModes: () => [said.mode ?? 0],
    chooseObjects: (_g: Game, _p: number, _e: unknown, candidates: GameObject[], count: number) => candidates.slice(0, count),
  });
  for (const c of [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN]) addMana(player(b.game, 0).manaPool, manaKind(c), 14);
  const found = legalActions(b.game, 0).find(
    (a) =>
      a.source === source.id &&
      (ability < 0 ? a.kind === ActionKind.CAST_SPELL && a.faceIndex === (said.face ?? 0) : a.kind === ActionKind.ACTIVATE_ABILITY && a.abilityIndex === ability),
  );
  expect(found).toBeDefined();
  expect(perform(b.game, 0, said.x === undefined ? found! : { ...found!, xValue: said.x })).toBe(true);
  resolveAll(b);
}
const size = (b: RealBoard, o: GameObject): string => `${characteristicsOf(b.game, o).power}/${characteristicsOf(b.game, o).toughness}`;
const nameOf = (b: RealBoard, id: number): string => characteristicsOf(b.game, b.game.objects.get(id)!).name;
const inPlay = (b: RealBoard, who = 0): string[] =>
  b.game.battlefield.filter((id) => b.game.objects.get(id)!.controller === who).map((id) => nameOf(b, id)).sort();
const inHand = (b: RealBoard): string[] => player(b.game, 0).hand.map((id) => nameOf(b, id)).sort();
const inGraveyard = (b: RealBoard): string[] => player(b.game, 0).graveyard.map((id) => nameOf(b, id)).sort();

const lost = (b: RealBoard): number[] => b.game.players.map((p) => 40 - p.life);
function fresh(): RealBoard {
  const b = board();
  for (const p of b.game.players) p.life = 40;
  return b;
}
const abilityAt = (b: RealBoard, o: GameObject, start: string): number =>
  characteristicsOf(b.game, o).abilities.findIndex((a) => (a as { text?: string }).text?.startsWith(start));
const names = (b: RealBoard, ids: readonly number[]): string[] => ids.map((id) => nameOf(b, id));

describe("damage to players", () => {
  it("isn't also dealt to the creature dealing it", () => {
    const b = fresh();
    const satyr = b.play("Firedrinker Satyr");
    act(b, satyr, {}, abilityAt(b, satyr, "{1}{R}"));
    expect([lost(b), satyr.damage, size(b, satyr)]).toEqual([[1, 0], 0, "3/1"]);
  });

  it("each opponent: Kessig Flamebreather lives through three spells", () => {
    const b = fresh();
    const human = b.play("Kessig Flamebreather");
    for (let i = 0; i < 3; i += 1) act(b, b.hand("Shock"), { player: 1 });
    expect([lost(b), human.damage, inPlay(b).includes("Kessig Flamebreather")]).toEqual([[0, 9], 0, true]);
  });
});

describe("this card, once its permanent has left (CR 400.7e)", () => {
  it("returns to its owner's hand", () => {
    const b = fresh();
    moveObject(b.game, b.play("Michelangelo, On the Scene"), Zone.GRAVEYARD);
    resolveAll(b);
    expect(names(b, player(b.game, 0).hand)).toEqual(["Michelangelo, On the Scene"]);
  });

  it("is exiled from the graveyard, or not if it has left it since (CR 400.7)", () => {
    for (const gone of [false, true]) {
      const b = fresh();
      b.play("Forest", 1);
      const card = moveObject(b.game, b.play("Cyclopean Giant"), Zone.GRAVEYARD);
      settle(b.game);
      if (gone) moveObject(b.game, card, Zone.HAND);
      resolveAll(b);
      expect([names(b, b.game.exile), names(b, player(b.game, 0).hand)]).toEqual(gone ? [[], ["Cyclopean Giant"]] : [["Cyclopean Giant"], []]);
    }
  });
});

describe("that player's own turn so far", () => {
  it("Rug of Smothering counts the spells the caster has cast", () => {
    const b = fresh();
    b.play("Rug of Smothering");
    act(b, b.hand("Shock"), { player: 1 });
    act(b, b.hand("Shock"), { player: 1 });
    expect(lost(b)).toEqual([3, 4]);
  });
});

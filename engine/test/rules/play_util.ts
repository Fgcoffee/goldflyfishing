/** Shared steps for tests that play real cards: a board in player 0's main phase, casting, activating, reading it back. */
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { event, EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { DEFAULT_TURN_OPTIONS, turnBasedActions } from "../../src/rules/cr500_turn_structure/turn";
import { emit } from "../../src/rules/emit";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { RealBoard } from "./real_cards";

export function mainPhase(players = 2): RealBoard {
  const b = new RealBoard(players);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (let pid = 0; pid < players; pid += 1) for (let i = 0; i < 5; i += 1) moveObject(b.game, b.hand("Mountain", pid), Zone.LIBRARY);
  return b;
}
export function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (!b.game.gameOver && b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
export function mana(b: RealBoard, pid = 0): void {
  for (const colour of [0, 1, 2, 4, 8, 16]) addMana(player(b.game, pid).manaPool, manaKind(colour), 9);
}
/** The targets an agent gives for whatever asks next. */
export function aim(b: RealBoard, targets: number[][], pid = 0, more: Record<string, unknown> = {}): void {
  setAgent(b.game, pid, { chooseTargets: () => targets, ...more });
}
interface Doing {
  targets?: number[][];
  pid?: number;
  x?: number;
  more?: Record<string, unknown>;
}
function act(b: RealBoard, kind: number, source: number, nth: number, { targets = [], pid = 0, x = 0, more = {} }: Doing): boolean {
  mana(b, pid);
  b.game.priorityPlayer = pid;
  aim(b, targets, pid, more);
  const action = legalActions(b.game, pid).filter((a) => a.kind === kind && a.source === source)[nth];
  if (action === undefined) return false;
  const done = perform(b.game, pid, { ...action, targets, xValue: x });
  resolveAll(b);
  return done;
}
export const cast = (b: RealBoard, name: string, doing: Doing = {}): boolean =>
  act(b, ActionKind.CAST_SPELL, b.hand(name, doing.pid ?? 0).id, 0, doing);
/** Activate the nth legal ability of a permanent (by its legal actions, in order). */
export const activate = (b: RealBoard, obj: GameObject, doing: Doing = {}, nth = 0): boolean => act(b, ActionKind.ACTIVATE_ABILITY, obj.id, nth, doing);

/** Put a card from the hand onto the battlefield, so that it enters. */
export function enter(b: RealBoard, name: string, targets: number[][] = [], pid = 0, more: Record<string, unknown> = {}): GameObject {
  const card = b.hand(name, pid);
  aim(b, targets, pid, more);
  const permanent = moveObject(b.game, card, Zone.BATTLEFIELD, { toPlayer: pid });
  resolveAll(b);
  return permanent;
}
export function dies(b: RealBoard, obj: GameObject): void {
  moveObject(b.game, b.game.objects.get(obj.id)!, Zone.GRAVEYARD);
  resolveAll(b);
}
export function fire(b: RealBoard, kind: EventKind, fields: Record<string, unknown> = {}): void {
  emit(b.game, event(kind, fields as never));
  resolveAll(b);
}
export function names(b: RealBoard, ids: readonly number[]): string[] {
  return ids.map((id) => b.chars(b.game.objects.get(id)!).name).sort();
}
/** The permanent with this name now, or undefined. */
export const onBoard = (b: RealBoard, name: string): GameObject | undefined =>
  b.game.battlefield.map((id) => b.game.objects.get(id)!).find((o) => b.chars(o).name === name);
export const size = (b: RealBoard, obj: GameObject): [number | null, number | null] => {
  const c = b.chars(obj);
  return [c.power, c.toughness];
};
export const life = (b: RealBoard): number[] => b.game.players.map((p) => p.life);

/** This player's untap step: phasing, then untapping (CR 502). */
export function untapStepOf(b: RealBoard, pid: number): void {
  b.game.activePlayer = pid;
  b.game.phase = Phase.BEGINNING;
  b.game.step = Step.UNTAP;
  turnBasedActions(b.game, Step.UNTAP, DEFAULT_TURN_OPTIONS);
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  resolveAll(b);
}

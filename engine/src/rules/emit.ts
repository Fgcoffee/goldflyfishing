/**
 * The event bus: `emit` announces that something happened. Ported from
 * `Game.emit` and its helpers in mtgfish/rules/kernel/game.py.
 *
 * Every event is logged (and hashed into the digest), passed to the
 * simulator's observer, tallied for "this turn" questions, and checked for
 * the few things the game itself reacts to (speed, Ring-bearers, CR 700
 * terms). Then triggered abilities watching it are collected (triggers.ts); they go on the
 * stack the next time a player would receive priority (CR 603.3b), not now.
 */

import { event, EventKind, eventText, type GameEvent } from "../kernel/events";
import { attackedPlayerKey, BoardRead, boardStateChanged, damagedByKey, logRecord, player, objectDamagedKey, playerDamagedKey, targetedCountKey, turnHistoryCountKey, turnHistoryKey, type Game } from "../kernel/game";
import { Zone } from "../kernel/enums";
import { NO_OBJECT, NO_PLAYER, type PlayerId } from "../kernel/ids";
import { increaseSpeed } from "./cr100_game_concepts/player";
import { GENERAL_TERM_EVENTS, note } from "./cr700_additional_rules/general";
import { collectTriggers as collectFromTriggers } from "./cr600_spells_and_abilities/triggers";
import { recordTurnObject } from "./turn_objects";

type TriggerCollector = (game: Game, e: GameEvent) => void;

/** cr603_triggers.collect_triggers, called at emit time (the modules import each other). */
const DEFAULT_COLLECTOR: TriggerCollector = (game, e) => collectFromTriggers(game, e);

let collectTriggers: TriggerCollector = DEFAULT_COLLECTOR;

/** Replace where triggered abilities are collected (tests); null restores triggers.ts. */
export function installTriggerCollector(collector: TriggerCollector | null): void {
  collectTriggers = collector ?? DEFAULT_COLLECTOR;
}

/**
 * How many events have been announced, in any game: two readings of it say
 * whether anything happened in between ("if you do", CR 608.2c).
 */
export let eventsEmitted = 0;

/** Announce that something happened. */
export function emit(game: Game, e: GameEvent): void {
  eventsEmitted += 1;
  logRecord(game, eventText(e), { kind: "event", player: e.player });
  if (game.observer !== null) game.observer(game, e);
  recordThisTurn(game, e);
  if (e.kind === EventKind.LIFE_LOST) advanceSpeed(game, e);
  else if (e.kind === EventKind.CONTROL_CHANGED) endRingBearerOnControlChange(game, e);
  if (GENERAL_TERM_EVENTS.has(e.kind)) note(game, e);
  collectTriggers(game, e);
}

/** Which state an event says has changed, for a board computed from it. */
const CHANGES: ReadonlyMap<number, number> = new Map([
  [EventKind.TAPPED, BoardRead.TAPPED],
  [EventKind.UNTAPPED, BoardRead.TAPPED],
  [EventKind.REGENERATED, BoardRead.TAPPED], // CR 701.19a: tapped by it
  [EventKind.LIFE_GAINED, BoardRead.LIFE],
  [EventKind.LIFE_LOST, BoardRead.LIFE],
]);

/** This much of that, for this player, and once more. */
function tally(history: Map<string, number>, kind: number, pid: PlayerId, amount: number): void {
  for (const [key, more] of [[turnHistoryKey(kind, pid), Math.max(1, Math.trunc(amount || 0))], [turnHistoryCountKey(kind, pid), 1]] as const) {
    history.set(key, (history.get(key) ?? 0) + more);
  }
}

/** Tally an event so "did this happen this turn" can be answered. */
function recordThisTurn(game: Game, e: GameEvent): void {
  const history = game.turnHistory;
  tally(history, e.kind, e.player, e.amount);
  if (e.kind === EventKind.DAMAGE_DEALT || e.kind === EventKind.COMBAT_DAMAGE_DEALT) {
    // Damage to a creature is filed under its controller too: this is whose it was.
    const dealt = e.objectId === NO_OBJECT ? playerDamagedKey(e.kind, e.player) : objectDamagedKey(e.kind, e.objectId);
    history.set(dealt, (history.get(dealt) ?? 0) + Math.max(0, e.amount));
    if (e.objectId !== NO_OBJECT && e.amount > 0 && e.source !== NO_OBJECT) history.set(damagedByKey(e.source, e.objectId), 1);
    const excess = e.objectId === NO_OBJECT ? 0 : Number(e.data[0] ?? 0);
    if (excess > 0) {
      tally(history, EventKind.EXCESS_DAMAGE, e.player, excess);
      history.set(objectDamagedKey(EventKind.EXCESS_DAMAGE, e.objectId), 1);
    }
    if (e.objectId === NO_OBJECT) tally(history, EventKind.DAMAGED_PLAYER, e.player, e.amount);
  }
  if (e.kind === EventKind.ATTACKS && e.data[0] === NO_OBJECT) history.set(attackedPlayerKey(e.player, e.amount), 1);
  if (e.kind === EventKind.TARGETED) {
    // Per object, by the targeting spell or ability's controller and by anyone (CR 603.2).
    for (const who of [e.sourceController, "any"] as const) {
      const k = targetedCountKey(e.objectId, who);
      history.set(k, (history.get(k) ?? 0) + 1);
    }
  }
  if (e.kind === EventKind.ZONE_CHANGE && e.toZone === Zone.EXILE) tally(history, EventKind.PUT_INTO_EXILE, e.player, 1);
  if (e.kind === EventKind.ZONE_CHANGE && e.toZone === Zone.HAND) tally(history, EventKind.PUT_INTO_HAND, e.player, 1);
  recordTurnObject(game, e);
  boardStateChanged(game, BoardRead.ANYTHING | (CHANGES.get(e.kind) ?? 0));
}

/**
 * CR 701.54a: a creature stops being a player's Ring-bearer when another
 * player gains control of it.
 */
function endRingBearerOnControlChange(game: Game, e: GameEvent): void {
  for (const p of game.players) {
    if (p.ringBearer === e.objectId && e.player !== p.id) p.ringBearer = NO_OBJECT;
  }
}

/**
 * CR 702.179d: the active player, with speed 1-3, gains speed when an
 * opponent loses life during their turn - at most once a turn.
 */
function advanceSpeed(game: Game, e: GameEvent): void {
  const loser = e.player;
  if (loser === NO_PLAYER) return;
  const active = player(game, game.activePlayer);
  if (active.id === loser || active.speed === 0) return;
  if (increaseSpeed(active)) {
    emit(game, event(EventKind.SPEED_INCREASED, { player: active.id, amount: active.speed }));
  }
}

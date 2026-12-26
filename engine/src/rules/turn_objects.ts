/**
 * What this turn's events were about: "two or more nonland permanents entered
 * the battlefield under your control this turn", "a creature died this turn",
 * "you've cast a noncreature spell this turn". The tallies in
 * `game.turnHistory` know who and how many; these need what.
 *
 * Each object is kept as it was when the event happened: a permanent that
 * entered and has since left, or turned into something else, still entered
 * (CR 608.2h, 400.7).
 */

import type { ObjectFilter } from "../ir";
import { EventKind, type GameEvent } from "../kernel/events";
import { BoardRead, noteBoardRead, type Game } from "../kernel/game";
import type { ObjectId, PlayerId } from "../kernel/ids";
import type { Characteristics } from "./cr200_parts_of_a_card/characteristics";
import { characteristicsOf } from "./cr600_spells_and_abilities/layers";
import { ControllerRelation } from "./match/enums";
import { matches } from "./match/matching";

export interface TurnObject {
  readonly kind: number;
  /** Who controlled it, or whose card it was in a zone without controllers. */
  readonly player: PlayerId;
  readonly objectId: ObjectId;
  readonly characteristics: Characteristics;
}

/** The events whose objects are kept. */
export const TURN_OBJECT_EVENTS: ReadonlySet<number> = new Set([
  EventKind.ENTERS_BATTLEFIELD,
  EventKind.LEAVES_BATTLEFIELD,
  EventKind.DIES,
  EventKind.CAST_SPELL,
  EventKind.ATTACKS,
  EventKind.SACRIFICED,
  EventKind.TOKEN_CREATED,
]);

/** A permanent that left is asked about as it last was there: the event names the card it became and, in `data`, the permanent it was. */
const LEFT: ReadonlySet<number> = new Set([EventKind.LEAVES_BATTLEFIELD, EventKind.DIES]);

/** Note what an event was about. */
export function recordTurnObject(game: Game, e: GameEvent): void {
  if (!TURN_OBJECT_EVENTS.has(e.kind)) return;
  const id = LEFT.has(e.kind) && e.data.length > 0 ? (e.data[0] as ObjectId) : e.objectId;
  const obj = game.objects.get(id);
  if (obj === undefined) return;
  const characteristics = (LEFT.has(e.kind) ? obj.lastKnownCharacteristics : null) ?? characteristicsOf(game, obj);
  // CR 601.2: whoever cast the spell, whatever happened to it since.
  const player = e.kind === EventKind.CAST_SPELL ? e.player : obj.controller;
  game.turnObjects = [...game.turnObjects, { kind: e.kind, player, objectId: id, characteristics }];
}

/** How many of this turn's events of these kinds, for one of `players`, were about something that fits. */
export function turnObjectCount(
  game: Game,
  kinds: readonly number[],
  filter: ObjectFilter | null | undefined,
  players: readonly PlayerId[],
  options: { source: ObjectId; controller: PlayerId; before?: ObjectId | undefined },
): number {
  noteBoardRead(game, BoardRead.ANYTHING);
  // Wherever it is now, and whoever has it: `players` says whose it was.
  const described = filter
    ? ({ ...filter, zones: { $set: [] }, controller: ControllerRelation.ANY } as unknown as ObjectFilter)
    : null;
  let found = 0;
  for (const past of game.turnObjects) {
    if (options.before !== undefined && past.objectId === options.before && kinds.includes(past.kind)) break;
    if (!kinds.includes(past.kind) || !players.includes(past.player)) continue;
    const obj = game.objects.get(past.objectId);
    if (obj === undefined) continue;
    if (described === null || matches(game, obj, described, { ...options, override: past.characteristics, allowStale: true })) found += 1;
  }
  return found;
}

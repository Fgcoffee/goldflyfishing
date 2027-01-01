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
import { BoardRead, COMBAT_PHASES_KEY, noteBoardRead, type Game } from "../kernel/game";
import { NO_OBJECT, type ObjectId, type PlayerId } from "../kernel/ids";
import { Zone, zoneName } from "../kernel/enums";
import type { GameObject } from "../kernel/gameobject";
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
  /** The kind of counter put on it; the zone a card was cast, played or moved from; which of the turn's combats it was. */
  readonly how?: string;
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
  EventKind.PUT_INTO_GRAVEYARD,
  EventKind.BLOCKS,
  EventKind.DAMAGE_DEALT, // to a player, by its source: "if a player was dealt combat damage by a Zombie this turn"
  EventKind.COMBAT_DAMAGE_DEALT,
  EventKind.COUNTER_ADDED,
  EventKind.LAND_PLAYED,
  EventKind.TAPPED,
  EventKind.ZONE_CHANGE, // out of a graveyard, or from the battlefield to a hand: "a card left your graveyard this turn"
]);

/** The ones a card is kept as, whoever controlled it last: its owner's. */
const OWNERS: ReadonlySet<number> = new Set([EventKind.PUT_INTO_GRAVEYARD, EventKind.ZONE_CHANGE]);

/** A permanent that left is asked about as it last was there: the event names the card it became and, in `data`, the permanent it was. */
const LEFT: ReadonlySet<number> = new Set([EventKind.LEAVES_BATTLEFIELD, EventKind.DIES]);

/** Note what an event was about. */
export function recordTurnObject(game: Game, e: GameEvent): void {
  if (!TURN_OBJECT_EVENTS.has(e.kind)) return;
  if (e.kind === EventKind.ZONE_CHANGE && e.fromZone !== Zone.GRAVEYARD && !(e.fromZone === Zone.BATTLEFIELD && e.toZone === Zone.HAND)) return;
  const byIt = e.kind === EventKind.DAMAGE_DEALT || e.kind === EventKind.COMBAT_DAMAGE_DEALT;
  if (byIt && e.objectId !== NO_OBJECT) return; // not to a player
  const id = byIt ? e.source : LEFT.has(e.kind) && e.data.length > 0 ? (e.data[0] as ObjectId) : e.objectId;
  const obj = game.objects.get(id);
  if (obj === undefined) return;
  const characteristics = (LEFT.has(e.kind) ? obj.lastKnownCharacteristics : null) ?? characteristicsOf(game, obj);
  // CR 601.2: whoever cast the spell, whatever happened to it since.
  const player = e.kind === EventKind.CAST_SPELL || byIt ? e.player : OWNERS.has(e.kind) ? obj.owner : obj.controller;
  if (e.kind === EventKind.COUNTER_ADDED) {
    // CR 122.6: put there by the controller of what put it, else by whoever controls what it is on.
    const counter = String(e.data[0] ?? "");
    const by = game.objects.get(e.source)?.controller ?? e.player;
    game.turnObjects = [...game.turnObjects, { kind: e.kind, player, objectId: id, characteristics, how: counter }, { kind: EventKind.PUT_A_COUNTER, player: by, objectId: id, characteristics, how: counter }];
    return;
  }
  game.turnObjects = [...game.turnObjects, { kind: e.kind, player, objectId: id, characteristics, how: howItCame(game, e, obj) }];
}

function howItCame(game: Game, e: GameEvent, obj: GameObject): string {
  if (e.kind === EventKind.CAST_SPELL) return obj.castFrom === null ? "" : zoneName(obj.castFrom);
  if (e.kind === EventKind.ATTACKS || e.kind === EventKind.BLOCKS) return thisCombat(game);
  if (e.kind === EventKind.ENTERS_BATTLEFIELD && obj.faceDown) return "face down";
  return e.fromZone === null ? "" : zoneName(e.fromZone);
}

/** CR 506.1: a turn can have several combat phases. */
const thisCombat = (game: Game): string => `combat ${game.turnHistory.get(COMBAT_PHASES_KEY) ?? 0}`;

/** Whether it came about in the way asked: "+1/+1", "exile", "not hand", "this combat". */
function cameAbout(game: Game, past: TurnObject, asked: string): boolean {
  if (asked.startsWith("not ")) return past.how !== asked.slice(4);
  return past.how === (asked === "this combat" ? thisCombat(game) : asked);
}

/** How many of this turn's events of these kinds, for one of `players`, were about something that fits. */
export function turnObjectCount(
  game: Game,
  kinds: readonly number[],
  filter: ObjectFilter | null | undefined,
  players: readonly PlayerId[],
  options: { source: ObjectId; controller: PlayerId; before?: ObjectId | undefined; how?: string; lastTurn?: boolean },
): number {
  noteBoardRead(game, BoardRead.ANYTHING);
  // Wherever it is now, and whoever has it: `players` says whose it was.
  const described = filter
    ? ({ ...filter, zones: { $set: [] }, controller: ControllerRelation.ANY } as unknown as ObjectFilter)
    : null;
  let found = 0;
  for (const past of options.lastTurn ? game.lastTurnObjects : game.turnObjects) {
    if (options.before !== undefined && past.objectId === options.before && kinds.includes(past.kind)) break;
    if (!kinds.includes(past.kind) || !players.includes(past.player)) continue;
    if (options.how && !cameAbout(game, past, options.how)) continue;
    const obj = game.objects.get(past.objectId);
    if (obj === undefined) continue;
    if (described === null || matches(game, obj, described, { ...options, override: past.characteristics, allowStale: true })) found += 1;
  }
  return found;
}

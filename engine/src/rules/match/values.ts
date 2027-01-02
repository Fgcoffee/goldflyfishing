/**
 * Evaluating dynamic values ("equal to the number of Swamps you control").
 * Ported from mtgfish/rules/kernel/values.py.
 */

import type { ObjectFilter, Value } from "../../ir";
import { CardType, Zone } from "../../kernel/enums";
import { attackedPlayerKey, BoardRead, noteBoardRead, player as playerOf, playerDamagedKey, turnHistoryCountKey, turnHistoryKey, type Game } from "../../kernel/game";
import { EventKind } from "../../kernel/events";
import { counterCount, type GameObject } from "../../kernel/gameobject";
import { NO_OBJECT, NO_PLAYER, type ObjectId, type PlayerId } from "../../kernel/ids";
import { basePower, charsManaValue, hasEveryCreatureType, hasKeyword, hasSubtype, hasType, type Characteristics } from "../cr200_parts_of_a_card/characteristics";
import { creatureTypesOf } from "../cr200_parts_of_a_card/typeline";
import { COMMANDER_STARTING_LIFE } from "../cr100_game_concepts/player";
import type { Coins } from "../cr700_additional_rules/coins";
import { characteristicsOf } from "../cr600_spells_and_abilities/layers";
import { flag, list, num, numSet, str } from "../ir_read";
import { fromIR } from "../mana/cost";
import { powerFor } from "../cr500_turn_structure/restrictions";
import { turnObjectCount } from "../turn_objects";
import { ValueKind, PlayerScope } from "./enums";
import { votersFor } from "./votes";
import { combatOf, find, matches, resolvePlayers } from "./matching";

export interface EvaluateOptions {
  readonly source?: ObjectId;
  readonly controller?: PlayerId;
  readonly xValue?: number;
  readonly eventAmount?: number;
  readonly dieResults?: readonly number[];
  /** How often the resolving ability has resolved this turn, this time included. */
  readonly timesResolved?: number;
  readonly timesActivated?: number;
  /** What came of the resolution's last coin flips (CR 705). */
  readonly coins?: Coins;
  /** What the resolution last acted on ("each creature destroyed this way"). */
  readonly remembered?: readonly ObjectId[];
  /** How much the resolution has done so far, by event kind ("the life lost this way"). */
  readonly thisWay?: ReadonlyMap<number, number>;
  /** Who "that player" / "they" is in an object filter (matching.ts `MatchOptions.thatPlayer`). */
  readonly thatPlayer?: PlayerId;
  /** What the resolution has revealed ("for each card revealed this way"). */
  readonly shown?: readonly ObjectId[];
  /** Which players did what the resolution last had players do ("for each opponent who drew a card this way"). */
  readonly whoDid?: ReadonlySet<PlayerId> | null;
}

/** The bound "that player" of the evaluation in progress, read by `among`. */
let boundThatPlayer: PlayerId | undefined;
/** What the resolution in progress has revealed, read by `among`. */
let boundShown: readonly ObjectId[] = [];

/**
 * CR 107.2, 903.4f: a number that could not be determined is worth zero, but
 * a cost must tell it apart (Python's Undeterminable, an int subclass). Here
 * the evaluation that produced it raises this flag; `wasUndeterminable()`
 * reads it right after a top-level `evaluate`.
 */
let lastUndeterminable = false;
export function wasUndeterminable(): boolean {
  return lastUndeterminable;
}

const YOU = { $: "PlayerFilter", scope: PlayerScope.YOU } as const;

export function popcount(value: number): number {
  let count = 0;
  for (let v = value >>> 0; v; v &= v - 1) count++;
  return count;
}

/** What a Value currently is. */
export function evaluate(game: Game, value: Value | number, options: EvaluateOptions = {}): number {
  lastUndeterminable = false;
  const outer = boundThatPlayer;
  const outerShown = boundShown;
  boundThatPlayer = options.thatPlayer;
  boundShown = options.shown ?? [];
  try {
    return evaluateInner(game, value, options);
  } finally {
    boundThatPlayer = outer;
    boundShown = outerShown;
  }
}

function evaluateInner(game: Game, value: Value | number, options: EvaluateOptions): number {
  // CR 107.1: a number written as a plain int is that number.
  if (typeof value === "number") return value;
  const source = options.source ?? NO_OBJECT;
  const controller = options.controller ?? NO_PLAYER;
  const remembered = options.remembered ?? [];
  const kind = num(value.kind);

  if (kind === ValueKind.CONSTANT) return value.constant ?? 0;
  if (kind === ValueKind.EVENT_AMOUNT) return options.eventAmount ?? 0;
  // CR 706.4: several dice total.
  if (kind === ValueKind.TIMES_RESOLVED_THIS_TURN) return options.timesResolved ?? 0;
  if (kind === ValueKind.TIMES_ACTIVATED_THIS_TURN) return options.timesActivated ?? 0;
  if (kind === ValueKind.DIE_ROLL_RESULT) return (options.dieResults ?? []).reduce((a, b) => a + b, 0);
  // CR 705.2: of the coins this resolution flipped.
  if (kind === ValueKind.COIN_FLIPS_WON) return options.coins?.won ?? 0;
  if (kind === ValueKind.COIN_FLIPS_LOST) return options.coins?.lost ?? 0;
  if (kind === ValueKind.COINS_HEADS) return options.coins?.heads ?? 0;
  if (kind === ValueKind.COINS_TAILS) return options.coins?.tails ?? 0;
  if (kind === ValueKind.PLAYERS_ATTACKED_THIS_TURN) {
    noteBoardRead(game, BoardRead.ANYTHING);
    return resolvePlayers(game, value.players ?? YOU, { controller }).filter((p) => game.turnHistory.has(attackedPlayerKey(controller, p))).length;
  }
  if (kind === ValueKind.EVENT_COUNT_THIS_TURN) return thisTurn(game, value, controller, false);
  if (kind === ValueKind.EVENT_AMOUNT_THIS_TURN) return thisTurn(game, value, controller, true);
  // CR 608.2c: what this resolution has done so far, by amount.
  if (kind === ValueKind.AMOUNT_THIS_WAY) {
    const tally = options.thisWay;
    const theirs = num(value.players?.scope) === PlayerScope.EACH_OPPONENT && num(list(value.event_kinds)[0]) === EventKind.EXCESS_DAMAGE;
    if (theirs) return tally?.get(-EventKind.EXCESS_DAMAGE) ?? 0;
    if (value.counter_type === "by you") return tally?.get(-num(list(value.event_kinds)[0])) ?? 0;
    return list(value.event_kinds).reduce<number>((t, e) => t + (tally?.get(num(e)) ?? 0), 0);
  }
  // CR 702.23a-b: the creatures blocking the source now.
  if (kind === ValueKind.BLOCKERS_OF_SOURCE) {
    const combat = combatOf(game);
    return combat === null ? 0 : (combat.blockers?.get(source) ?? []).length;
  }
  // CR 702.125b: players who have left the game are not counted.
  if (kind === ValueKind.PLAYER_COUNT) {
    if (!value.players) return 0;
    const living = resolvePlayers(game, value.players, { controller, source, whoDid: options.whoDid ?? null, remembered }).filter((p) => !playerOf(game, p).hasLost);
    const deeds = list(value.event_kinds).map(num);
    if (deeds.length === 0) return living.length;
    noteBoardRead(game, BoardRead.ANYTHING);
    return living.filter((p) => timesThisTurn(game, deeds, p) >= Math.max(1, value.constant ?? 1)).length;
  }
  // "The greatest number of artifacts an opponent controls": counted for each of them apart.
  if (kind === ValueKind.MOST_OF_A_PLAYER) {
    const [each] = list(value.operands);
    if (each === undefined || value.players == null) return 0;
    const living = resolvePlayers(game, value.players, { controller, source, whoDid: options.whoDid ?? null, remembered }).filter((p) => !playerOf(game, p).hasLost);
    return Math.max(0, ...living.map((p) => evaluate(game, each, { ...options, controller: p })));
  }
  if (kind === ValueKind.X) {
    const obj = game.objects.get(source);
    return obj !== undefined ? obj.xValue : (options.xValue ?? 0);
  }
  if (kind === ValueKind.COUNT) {
    if (!value.filter) return 0;
    return among(game, value.filter, source, controller, remembered).length;
  }
  if (kind === ValueKind.COMMANDER_CASTS && value.filter) {
    // "The number of times it's been cast from the command zone" (CR 903.8): that commander's.
    const [it] = remembered;
    const caster = value.players == null ? controller : resolvePlayers(game, value.players, { controller })[0] ?? controller;
    return it === undefined ? 0 : (playerOf(game, caster).commanderCasts.get(game.commanderOrigin.get(it) ?? it) ?? 0);
  }
  if (value.filter && NAMED_OBJECT_VALUES.has(kind)) return ofNamedObjects(game, value, source, controller, remembered);

  if (kind === ValueKind.POWER || kind === ValueKind.TOUGHNESS || kind === ValueKind.MANA_VALUE) {
    // In a resolving instruction "its" is what the previous instruction acted on (CR 608.2h).
    const subject = value.of_affected && remembered.length > 0 ? (remembered[0] as ObjectId) : source;
    const obj = game.objects.get(subject);
    if (obj === undefined) return 0;
    return characteristicOf(characteristicsOf(game, obj), kind);
  }
  if (kind === ValueKind.CHOSEN_NUMBER) return game.objects.get(source)?.chosenNumber ?? 0;
  if (kind === ValueKind.VOTES) return votersFor(game, value.counter_type ?? "").length;
  if (kind === ValueKind.TIMES_ATTACKED_THIS_TURN) {
    noteBoardRead(game, BoardRead.ANYTHING);
    const subject = value.of_affected && remembered.length > 0 ? (remembered[0] as ObjectId) : source;
    return game.objects.get(subject)?.attacksThisTurn ?? 0;
  }
  if (kind === ValueKind.COUNTERS) {
    const obj = game.objects.get(source);
    return obj !== undefined ? counterCount(obj, value.counter_type ?? "") : 0;
  }
  if (kind === ValueKind.MANA_SPENT) {
    const obj = game.objects.get(source);
    return obj === undefined ? 0 : manaSpentOf(obj, value);
  }
  if (kind === ValueKind.COLOURS_AMONG) {
    if (!value.filter) return 0;
    let colours = 0;
    for (const obj of among(game, value.filter, source, controller, remembered)) {
      colours |= characteristicsOf(game, obj).colors;
    }
    return popcount(colours);
  }
  // CR 205.2a: each card type counts once, however many objects have it.
  if (kind === ValueKind.CARD_TYPES_AMONG) {
    if (!value.filter) return 0;
    let types = 0;
    for (const obj of among(game, value.filter, source, controller, remembered)) {
      types |= characteristicsOf(game, obj).typeLine.types;
    }
    return popcount(types);
  }
  // CR 103.4c: every game here is Commander.
  if (kind === ValueKind.STARTING_LIFE) return COMMANDER_STARTING_LIFE;
  if (kind === ValueKind.OBJECT_EVENTS_THIS_TURN || kind === ValueKind.OBJECT_EVENTS_LAST_TURN) {
    const players = resolvePlayers(game, value.players ?? YOU, { controller });
    // "before it": what happened before the event about the object spoken of.
    const before = flag(value.of_affected) ? options.remembered?.[0] ?? source : undefined;
    return turnObjectCount(game, list(value.event_kinds).map(num), value.filter, players, { source, controller, before, how: str(value.counter_type), lastTurn: kind === ValueKind.OBJECT_EVENTS_LAST_TURN });
  }
  // CR 903.4: fixed before the game; CR 903.4f: undefined with no commander.
  if (kind === ValueKind.COMMANDER_COLOUR_IDENTITY) {
    const identity = controller !== NO_PLAYER ? commanderColorIdentity(game, controller) : null;
    if (identity === null) {
      lastUndeterminable = true;
      return 0;
    }
    return popcount(identity);
  }
  if (kind === ValueKind.COLORS_OF_MANA_SPENT) {
    const obj = game.objects.get(source);
    return obj !== undefined ? popcount(obj.manaSpentColors) : 0;
  }
  if (kind === ValueKind.PARTY_SIZE) return controller !== NO_PLAYER ? partySize(game, controller) : 0;
  if (kind === ValueKind.DEVOTION) return devotion(game, value, controller, source);
  if (kind === ValueKind.COST_PAID_POWER) {
    const obj = game.objects.get(source);
    if (obj === undefined) return 0;
    let total = 0;
    const use = list(value.operands)[0]; // the act it is tapped for: stationing
    for (const id of obj.costPaidObjects) {
      const paid = game.objects.get(id);
      const chars = paidAsItWas(game, id);
      if (chars !== null) total += use === undefined || paid === undefined ? chars.power ?? 0 : Math.max(0, powerFor(game, num(use.constant), paid, chars));
    }
    return total;
  }
  if (kind === ValueKind.COST_PAID) {
    // "The sacrificed creature's toughness": each object the cost used, as it last existed (CR 608.2h).
    const obj = game.objects.get(source);
    const first = list(value.operands)[0];
    if (obj === undefined || first === undefined) return 0;
    const wanted = num(first.kind);
    let total = 0;
    for (const id of obj.costPaidObjects) {
      const chars = paidAsItWas(game, id);
      if (chars === null) continue;
      if (wanted === ValueKind.TOUGHNESS) total += chars.toughness ?? 0;
      else if (wanted === ValueKind.MANA_VALUE) total += charsManaValue(chars);
      else if (wanted === ValueKind.POWER) total += chars.power ?? 0;
    }
    return total;
  }
  if (kind === ValueKind.GREATEST_AMONG || kind === ValueKind.LEAST_AMONG || kind === ValueKind.TOTAL_AMONG || kind === ValueKind.DISTINCT_AMONG) {
    return superlative(game, value, kind, source, controller, options.xValue ?? 0, remembered);
  }
  if (kind === ValueKind.DISTINCT_NAMES_AMONG) {
    // An object with no name (face down, CR 708.2a) adds none.
    if (!value.filter) return 0;
    const names = new Set(among(game, value.filter, source, controller, remembered).map((obj) => characteristicsOf(game, obj).name));
    names.delete("");
    return names.size;
  }
  if (kind === ValueKind.BASIC_LAND_TYPES_AMONG) {
    // CR 305.6: Plains, Island, Swamp, Mountain, Forest; each once, however many lands have it.
    if (!value.filter) return 0;
    const types = new Set(among(game, value.filter, source, controller, remembered).flatMap((obj) => characteristicsOf(game, obj).typeLine.subtypes));
    return BASIC_LAND_TYPES.filter((t) => types.has(t)).length;
  }
  if (kind === ValueKind.MOST_ALIKE_AMONG) {
    if (!value.filter) return 0;
    return mostAlike(among(game, value.filter, source, controller, remembered).map((obj) => characteristicsOf(game, obj)), str(value.counter_type));
  }
  if (kind === ValueKind.MOST_SHARING_A_CREATURE_TYPE) {
    if (!value.filter) return 0;
    return mostSharingACreatureType(game, among(game, value.filter, source, controller, remembered));
  }
  if (kind === ValueKind.BASE_POWER) {
    // CR 613.4b: what the layers set, before counters and modifiers.
    const subject = value.of_affected && remembered.length > 0 ? (remembered[0] as ObjectId) : source;
    const obj = game.objects.get(subject);
    return obj === undefined ? 0 : (basePower(characteristicsOf(game, obj)) ?? 0);
  }
  if (kind === ValueKind.SPELLS_CAST_THIS_GAME && str(value.counter_type) === "others named this") {
    // "You've cast another spell named Approach of the Second Sun this game": this one doesn't count, whoever cast the others.
    const spell = game.objects.get(source);
    if (spell === undefined || controller === NO_PLAYER) return 0;
    noteBoardRead(game, BoardRead.ANYTHING);
    const cast = playerOf(game, controller).namesCast.get(characteristicsOf(game, spell).name) ?? 0;
    return Math.max(0, cast - (spell.wasCast && spell.controller === controller ? 1 : 0));
  }
  if (
    kind === ValueKind.LIFE_TOTAL ||
    kind === ValueKind.CARDS_IN_HAND ||
    kind === ValueKind.POISON_COUNTERS ||
    kind === ValueKind.ENERGY ||
    kind === ValueKind.EXPERIENCE ||
    kind === ValueKind.TURNS_BEGUN ||
    kind === ValueKind.SPELLS_CAST_THIS_GAME ||
    kind === ValueKind.COMMANDER_CASTS
  ) {
    return playerValue(game, value, kind, controller);
  }
  return arithmetic(game, value, kind, options);
}

function characteristicOf(chars: Characteristics, kind: number): number {
  if (kind === ValueKind.POWER) return chars.power ?? 0;
  if (kind === ValueKind.TOUGHNESS) return chars.toughness ?? 0;
  return charsManaValue(chars);
}

const NAMED_OBJECT_VALUES = new Set<number>([
  ValueKind.POWER,
  ValueKind.TOUGHNESS,
  ValueKind.MANA_VALUE,
  ValueKind.COUNTERS,
  ValueKind.MANA_SPENT,
  ValueKind.COLORS_OF_MANA_SPENT,
]);

/** The mana spent to cast it that is what the value says: of these colours, colorless, or "from treasure" (CR 601.2h, 106.3). */
export function manaSpentOf(obj: GameObject, value: Value): number {
  const [colors, quality] = [num(value.colors), str(value.counter_type)];
  if (colors === 0 && quality === "") return obj.manaSpent;
  if (quality === "colorless") return sum(obj.manaPaid.filter((paid) => paid.color === 0));
  const from = quality.replace(/^from /, "");
  return sum(obj.manaPaid.filter((paid) => (colors === 0 || (paid.color & colors) !== 0) && (from === "" || paid.from.split(" ").includes(from))));
}

const sum = (paid: readonly { amount: number }[]): number => paid.reduce((total, { amount }) => total + amount, 0);

/** "Its power", "that card's mana value": a characteristic of the object the text names; several total. */
function ofNamedObjects(
  game: Game,
  value: Value,
  source: ObjectId,
  controller: PlayerId,
  remembered: readonly ObjectId[],
): number {
  const kind = num(value.kind);
  let total = 0;
  for (const obj of among(game, value.filter as ObjectFilter, source, controller, remembered)) {
    if (kind === ValueKind.COUNTERS) total += counterCount(obj, value.counter_type ?? "");
    else if (kind === ValueKind.MANA_SPENT) total += manaSpentOf(obj, value);
    else if (kind === ValueKind.COLORS_OF_MANA_SPENT) total += popcount(obj.manaSpentColors);
    else total += characteristicOf(characteristicsOf(game, obj), kind);
  }
  return total;
}

/**
 * An object a cost used, as it is or as it last existed (CR 608.2h). One
 * still where it was (a creature tapped to pay) is read as it is now; one
 * the payment moved is read from the record taken as it was paid
 * (`game.costPaidLastKnown`, written by paying.ts), since the object left
 * behind is off the board and would read as printed.
 */
export function paidAsItWas(game: Game, objectId: ObjectId): Characteristics | null {
  const paid = game.objects.get(objectId);
  if (paid === undefined) return null;
  if (paid.supersededBy) {
    const known = game.costPaidLastKnown.get(objectId) as Characteristics | undefined;
    if (known !== undefined) return known;
  }
  return characteristicsOf(game, paid);
}

/**
 * The objects a value's filter ranges over. A remembered filter ("each
 * creature destroyed this way") names only what the resolution acted on,
 * asked as it was then; a filter naming ids is asked of those objects.
 */
export function among(
  game: Game,
  spec: ObjectFilter,
  source: ObjectId,
  controller: PlayerId,
  remembered: readonly ObjectId[],
): GameObject[] {
  const specific = list(spec.specific);
  const anyZone = numSet(spec.zones, [Zone.BATTLEFIELD]).size === 0;
  if (specific.length > 0 && anyZone && !spec.remembered) {
    const described: ObjectFilter = { ...spec, specific: [], zones: { $set: [] }, count: null, up_to: false };
    const out: GameObject[] = [];
    for (const id of specific) {
      const obj = game.objects.get(id);
      if (obj !== undefined && matches(game, obj, described, { source, controller, allowStale: true, thatPlayer: boundThatPlayer })) out.push(obj);
    }
    return out;
  }
  // "Each card revealed this way": as it was shown, wherever it is now.
  const revealed = spec.this_way === "revealed";
  if (!spec.remembered && !revealed) return find(game, spec, { source, controller, thatPlayer: boundThatPlayer, remembered });
  const described: ObjectFilter = { ...spec, remembered: false, from_pile: false, zones: { $set: [] }, count: null, up_to: false };
  const found: GameObject[] = [];
  const fromHand = spec.this_way === "exiled from hand"; // each asked of the card as it was then
  for (const id of revealed ? boundShown : remembered) {
    const obj = game.objects.get(id);
    if (obj === undefined || found.includes(obj) || (fromHand && obj.zone !== Zone.HAND)) continue;
    if (matches(game, obj, described, { source, controller, allowStale: true, thatPlayer: boundThatPlayer })) found.push(obj);
  }
  return found;
}

/** How many times (or, with `amounts`, how much) an event happened this turn, for the named players. */
/** How often this turn any of these happened to one player; of damage, how much was dealt to them. */
function timesThisTurn(game: Game, kinds: readonly number[], p: PlayerId): number {
  return kinds.reduce((total, kind) => {
    const damage = kind === EventKind.DAMAGE_DEALT || kind === EventKind.COMBAT_DAMAGE_DEALT;
    return total + (game.turnHistory.get(damage ? playerDamagedKey(kind, p) : turnHistoryCountKey(kind, p)) ?? 0);
  }, 0);
}

function thisTurn(game: Game, value: Value, controller: PlayerId, amounts: boolean): number {
  noteBoardRead(game, BoardRead.ANYTHING);
  const players = resolvePlayers(game, value.players ?? YOU, { controller });
  let total = 0;
  for (const eventKind of list(value.event_kinds)) {
    for (const p of players) {
      const key = amounts ? turnHistoryKey(num(eventKind), p) : turnHistoryCountKey(num(eventKind), p);
      total += game.turnHistory.get(key) ?? 0;
    }
  }
  return total;
}

/** CR 700.5: coloured mana symbols among permanents a player controls, per symbol; a hybrid counts once. */
function devotion(game: Game, value: Value, controller: PlayerId, source: ObjectId): number {
  let wanted = num(value.colors);
  if (value.filter?.of_chosen_color) {
    const chooser = game.objects.get(source);
    wanted = chooser?.chosenColor ?? 0;
  }
  if (!wanted) return 0;
  const owners = new Set(resolvePlayers(game, value.players ?? YOU, { controller }));
  if (owners.size === 0) owners.add(controller);
  let total = 0;
  for (const id of game.battlefield) {
    const obj = game.objects.get(id);
    if (obj === undefined || !owners.has(obj.controller)) continue;
    for (const symbol of fromIR(characteristicsOf(game, obj).manaCost).symbols) {
      if (symbol.colors & wanted) total += 1;
    }
  }
  return total;
}

const BASIC_LAND_TYPES = ["Plains", "Island", "Swamp", "Mountain", "Forest"] as const;

/** "The greatest mana value among permanents you control": the inner value per object, as its source. */
function superlative(
  game: Game,
  value: Value,
  kind: number,
  source: ObjectId,
  controller: PlayerId,
  xValue: number,
  remembered: readonly ObjectId[],
): number {
  const inner = list(value.operands)[0];
  if (!value.filter || inner === undefined) return 0;
  const found = among(game, value.filter, source, controller, remembered);
  if (found.length === 0) return 0;
  const amounts = found.map((obj) => evaluateInner(game, inner, { source: obj.id, controller, xValue }));
  if (kind === ValueKind.TOTAL_AMONG) return amounts.reduce((a, b) => a + b, 0);
  if (kind === ValueKind.DISTINCT_AMONG) return new Set(amounts).size;
  return kind === ValueKind.GREATEST_AMONG ? Math.max(...amounts) : Math.min(...amounts);
}

/** The most of `found` sharing one creature type; a changeling has them all (CR 702.73a). */
function mostSharingACreatureType(game: Game, found: readonly GameObject[]): number {
  let every = 0;
  const counts = new Map<string, number>();
  for (const obj of found) {
    const chars = characteristicsOf(game, obj);
    if (hasEveryCreatureType(chars)) {
      every += 1;
      continue;
    }
    for (const name of new Set(creatureTypesOf(chars.typeLine))) counts.set(name, (counts.get(name) ?? 0) + 1);
  }
  return every + Math.max(0, ...counts.values());
}

/** The most of these that share a name, a color, a card type, or all their card types. */
function mostAlike(all: readonly Characteristics[], what: string): number {
  const bits = (n: number): number[] => [...Array(32).keys()].map((i) => 2 ** i).filter((bit) => (n & bit) !== 0);
  const counts = new Map<string | number, number>();
  for (const chars of all) {
    const types = chars.typeLine.types;
    const alike: (string | number)[] = what === "name" ? (chars.name === "" ? [] : [chars.name]) : what === "color" ? bits(chars.colors) : what === "card type" ? bits(types) : [types];
    for (const each of alike) counts.set(each, (counts.get(each) ?? 0) + 1);
  }
  return Math.max(0, ...counts.values());
}

/** A player-scoped value; several players give the largest. */
function playerValue(game: Game, value: Value, kind: number, controller: PlayerId): number {
  const players = num(value.players?.scope) === PlayerScope.THAT_PLAYER && (boundThatPlayer ?? NO_PLAYER) !== NO_PLAYER ? [boundThatPlayer as PlayerId] : resolvePlayers(game, value.players ?? YOU, { controller });
  if (players.length === 0) return 0;
  if (kind !== ValueKind.CARDS_IN_HAND) noteBoardRead(game, kind === ValueKind.LIFE_TOTAL ? BoardRead.LIFE : BoardRead.ANYTHING);
  const amounts = players.map((id) => {
    const p = playerOf(game, id);
    if (kind === ValueKind.LIFE_TOTAL) return p.life;
    if (kind === ValueKind.CARDS_IN_HAND) return p.hand.length;
    if (kind === ValueKind.POISON_COUNTERS) return p.poison;
    if (kind === ValueKind.EXPERIENCE) return p.experience;
    if (kind === ValueKind.TURNS_BEGUN) return p.turnsBegun;
    if (kind === ValueKind.SPELLS_CAST_THIS_GAME) return p.spellsCast;
    // CR 903.8: cast from the command zone; two commanders' casts count together.
    if (kind === ValueKind.COMMANDER_CASTS) return [...p.commanderCasts.values()].reduce((a, b) => a + b, 0);
    return p.energy;
  });
  // "For each poison counter your opponents have": theirs together.
  if (value.counter_type === "in all") return amounts.reduce((a, b) => a + b, 0);
  // "More life than another of your opponents": than the least of theirs.
  if (value.counter_type === "the least") return Math.min(...amounts);
  return Math.max(...amounts);
}

/** Python floor division. */
function floorDiv(a: number, b: number): number {
  return Math.floor(a / b);
}

function arithmetic(game: Game, value: Value, kind: number, options: EvaluateOptions): number {
  const operands = list(value.operands).map((operand) => evaluateInner(game, operand, options));
  const constant = value.constant ?? 0;
  if (kind === ValueKind.SUM) return operands.reduce((a, b) => a + b, 0) + constant;
  if (kind === ValueKind.PRODUCT) return operands.reduce((a, b) => a * b, constant || 1);
  if (kind === ValueKind.DIFFERENCE) {
    if (operands.length === 0) return 0;
    return operands.slice(1).reduce((a, b) => a - b, operands[0] as number);
  }
  if (kind === ValueKind.HALF_ROUNDED_UP) return operands.length > 0 ? floorDiv((operands[0] as number) + 1, 2) : 0;
  if (kind === ValueKind.HALF_ROUNDED_DOWN) return operands.length > 0 ? floorDiv(operands[0] as number, 2) : 0;
  if (kind === ValueKind.MAXIMUM) return operands.length > 0 ? Math.max(...operands) : 0;
  if (kind === ValueKind.MINIMUM) return operands.length > 0 ? Math.min(...operands) : 0;
  return 0;
}

/** CR 903.4: the combined colour identity of a player's commanders; null with none (CR 903.4f). */
export function commanderColorIdentity(game: Game, playerId: PlayerId): number | null {
  const commanders = playerOf(game, playerId).commanders;
  if (commanders.length === 0) return null;
  let identity = 0;
  for (const id of commanders) {
    const card = game.objects.get(id)?.card as { color_identity?: unknown } | null | undefined;
    if (card) identity |= num(card.color_identity);
  }
  return identity;
}

const PARTY_ROLES = ["Cleric", "Rogue", "Warrior", "Wizard"] as const;

/** CR 700.8: up to one creature in each role, each creature in one role - the largest matching. */
export function partySize(game: Game, playerId: PlayerId): number {
  const creatures: Set<string>[] = [];
  for (const id of game.battlefield) {
    const obj = game.objects.get(id);
    if (obj === undefined || obj.controller !== playerId) continue;
    const chars = characteristicsOf(game, obj);
    if (!hasType(chars, CardType.CREATURE)) continue;
    const roles = new Set(PARTY_ROLES.filter((r) => hasSubtype(chars, r)));
    if (roles.size > 0) creatures.push(roles);
  }
  // Four roles: try assigning roles in order, each to an unused creature (exact and cheap).
  let best = 0;
  const used = new Set<number>();
  const assign = (roleIndex: number, filled: number): void => {
    if (roleIndex === PARTY_ROLES.length) {
      best = Math.max(best, filled);
      return;
    }
    const role = PARTY_ROLES[roleIndex] as string;
    assign(roleIndex + 1, filled);
    creatures.forEach((roles, i) => {
      if (used.has(i) || !roles.has(role)) return;
      used.add(i);
      assign(roleIndex + 1, filled + 1);
      used.delete(i);
    });
  };
  assign(0, 0);
  return best;
}

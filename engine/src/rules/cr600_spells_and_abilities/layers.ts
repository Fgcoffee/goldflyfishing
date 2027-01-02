/**
 * The layer system (CR 613): an object's characteristics after continuous
 * effects. Ported from mtgfish/rules/cr600_spells_and_abilities/cr613_layers.py,
 * with the memoising front doors from mtgfish/rules/kernel/game.py
 * (`characteristics`, `printed_characteristics`, `board`).
 *
 * Computed for the whole board at once, because CR 613.6 makes each layer
 * depend on the previous one across every object. Effects from resolved spells
 * persist (CR 611.2); effects from static abilities are regenerated from the
 * abilities that exist right now (CR 611.3, 604.2).
 *
 * Matching, values and conditions go through kernel/hooks.ts (rules/match/).
 */

import { withLevelBands } from "../dummies";
import type { Ability, CopyExceptions, Effect, ObjectFilter, Value } from "../../ir";
import { DEFAULTS as IR_DEFAULTS } from "../../ir/defaults";
import type { CardDef } from "../../kernel/card";
import { CardType, Color, Layer, Layout, Supertype, Zone } from "../../kernel/enums";
import { endWhatIsNoLongerYours } from "./durations";
import { asGivenTo } from "./own_mana_cost";
import { withChoiceOf } from "../chosen_quality";
import type { CardTypeLine, FaceDef } from "../../kernel/card";
import { printedNumber } from "../../kernel/card";
import { BoardRead, noteBoardRead, type ContinuousEffect, type Game } from "../../kernel/game";
import { counterCount, isLive, ObjectKind, type GameObject } from "../../kernel/gameobject";
import { matchHooks } from "../../kernel/hooks";
import { NO_PLAYER, type ObjectId, type PlayerId } from "../../kernel/ids";
import { flag, ir, irEqual, irIncludes, isEnum, list, num, numSet, str, strs } from "../ir_read";
import { valueOtherThan } from "../match/excluding";
import { manaValue } from "../cr100_game_concepts/mana_value";
import {
  abilityKeyword,
  characteristics as makeCharacteristics,
  isCreature,
  replaceCharacteristics,
  type Characteristics,
} from "../cr200_parts_of_a_card/characteristics";
import { perpetualContinuousEffects, perpetuallyChanged } from "../cr700_additional_rules/digital_mechanics";
import { activeRegistry, addingTypes, creatureTypesOf, LAND_SUBTYPES, removingTypes, settingTypes, type TypeLine } from "../cr200_parts_of_a_card/typeline";

// IR enum numbers this module dispatches on (EffectKind, AbilityKind, ValueKind).
const EK = {
  SEQUENCE: 0,
  EXILE: 30,
  GAIN_CONTROL: 77,
  COPY_PERMANENT: 84,
  CAST_WITHOUT_PAYING: 103,
  ADD_MANA: 120,
  MODIFY_PT: 140,
  SET_PT: 141,
  SWITCH_PT: 142,
  GRANT_ABILITY: 143,
  REMOVE_ABILITIES: 144,
  SET_COLOR: 145,
  ADD_TYPE: 146,
  REMOVE_TYPE: 147,
  SET_TYPE: 148,
  TEXT_CHANGE: 149,
} as const;
const AK = { SPELL: 0, ACTIVATED: 1, TRIGGERED: 2, STATIC: 3 } as const;

/** REMOVE_ABILITIES' rule for "can't have" (CR 113.11). */
const CANT_HAVE = "cant-have";

/** Which layer each continuous effect kind applies in (CR 613.1). */
export const EFFECT_LAYERS: ReadonlyMap<number, Layer> = new Map([
  [EK.COPY_PERMANENT, Layer.COPY],
  [EK.TEXT_CHANGE, Layer.TEXT],
  [EK.ADD_TYPE, Layer.TYPE],
  [EK.REMOVE_TYPE, Layer.TYPE],
  [EK.SET_TYPE, Layer.TYPE],
  [EK.SET_COLOR, Layer.COLOR],
  [EK.GRANT_ABILITY, Layer.ABILITY],
  [EK.REMOVE_ABILITIES, Layer.ABILITY],
  [EK.SET_PT, Layer.PT_SET],
  [EK.MODIFY_PT, Layer.PT_MODIFY],
  [EK.SWITCH_PT, Layer.PT_SWITCH],
]);

/** CONTINUOUS_KINDS from effects.py: the effects a static ability applies. */
const CONTINUOUS_KINDS: ReadonlySet<number> = new Set([...EFFECT_LAYERS.keys(), EK.GAIN_CONTROL]);

export const LAYER_ORDER: readonly Layer[] = [
  Layer.COPY,
  Layer.FACE_DOWN,
  Layer.CONTROL,
  Layer.TEXT,
  Layer.TYPE,
  Layer.COLOR,
  Layer.ABILITY,
  Layer.PT_CDA,
  Layer.PT_SET,
  Layer.PT_MODIFY,
  Layer.PT_COUNTERS,
  Layer.PT_SWITCH,
];

export const BASIC_LAND_MANA: ReadonlyMap<string, Color> = new Map([
  ["Plains", Color.WHITE],
  ["Island", Color.BLUE],
  ["Swamp", Color.BLACK],
  ["Mountain", Color.RED],
  ["Forest", Color.GREEN],
]);

const TRANSFORMING_LAYOUTS: ReadonlySet<Layout> = new Set([Layout.TRANSFORM, Layout.BATTLE]);

function kindOf(effect: Effect): number {
  return num(effect.kind, 5);
}

export function layerFor(effect: Effect): Layer {
  return EFFECT_LAYERS.get(kindOf(effect)) ?? Layer.ABILITY;
}

// ---------------------------------------------------------------------------
// Front doors (kernel/game.py)
// ---------------------------------------------------------------------------

type Board = Map<ObjectId, Characteristics>;

/** The whole-board computation, memoised against `game.epoch`. */
export function board(game: Game): Board {
  if (game.boardInProgress !== null) return game.boardInProgress;
  if (game.boardCache !== null && game.boardEpoch === game.epoch) {
    if (incrementalMode === "verify") verifyCached(game, game.boardCache);
    return game.boardCache;
  }
  let computed: Board | null = null;
  let meta: BoardMeta | null = null;
  if (incrementalMode !== "off" && game.boardCache !== null && game.boardDirty !== null && game.boardMeta !== null) {
    const partial = computePartial(game, game.boardCache, game.boardMeta as BoardMeta, game.boardDirty);
    if (partial !== null) {
      if (incrementalMode === "check" || incrementalMode === "verify") {
        const full = computeFull(game);
        const difference = boardDifference(partial.board, full.board);
        if (difference !== null) throw new Error(`incremental board differs from a full recompute: ${difference}`);
      }
      computed = partial.board;
      meta = partial.meta;
      // The meter counts the board, not the work saved, so the budget (and so
      // every result) is the same with the switch on or off.
      game.work.units += partial.board.size;
      incrementalStats.partial += 1;
    }
  }
  if (computed === null) {
    game.boardReads = 0;
    const full = computeFull(game);
    computed = full.board;
    meta = full.meta;
    game.work.units += computed.size;
    incrementalStats.full += 1;
  }
  game.boardCache = computed;
  game.boardEpoch = game.epoch;
  game.boardDirty = new Set();
  game.boardMeta = meta;
  return computed;
}

/**
 * The incremental board, behind a switch. "on" (the default, since check
 * mode found no difference on the 200 bench games, the user's 1,000 and the
 * Vitest suite): a partial recompute is used where it may be. "off": every
 * board is computed in full. "check": a partial recompute is tried and
 * compared with a full one, throwing on any difference (the full one is
 * used). "verify": as "check", and a cached board is recomputed every time
 * it's read, throwing if something changed that nothing announced.
 */
export type IncrementalMode = "off" | "check" | "verify" | "on";
let incrementalMode: IncrementalMode = "on";

export function setIncrementalBoard(mode: IncrementalMode): void {
  incrementalMode = mode;
}

/** How many boards were computed each way since the process started (diagnostics, the bench). */
export const incrementalStats = { partial: 0, full: 0 };

export function incrementalBoard(): IncrementalMode {
  return incrementalMode;
}

/** An object's current characteristics, after continuous effects. */
export function characteristicsOf(game: Game, obj: GameObject): Characteristics {
  if (game.boardInProgress !== null) {
    const found = game.boardInProgress.get(obj.id);
    if (found !== undefined) return found;
    if (obj.faceDown && isHidden(obj)) return hiddenCharacteristics();
    return printedCharacteristics(game, obj);
  }
  if (obj.cachedCharacteristics !== null && obj.characteristicsEpoch === game.epoch) {
    return obj.cachedCharacteristics;
  }
  const result = computeCharacteristics(game, obj);
  obj.cachedCharacteristics = result;
  obj.characteristicsEpoch = game.epoch;
  return result;
}

/** Characteristics before any continuous effect: the copiable values (CR 613.2). */
export function printedCharacteristics(game: Game, obj: GameObject): Characteristics {
  const x = obj.zone === Zone.STACK ? obj.xValue : 0; // CR 202.3e
  const key = `${obj.faceIndex}|${obj.flipped ? 1 : 0}|${obj.faceDown ? 1 : 0}|${x}|${game.abilityProvider.generation ?? 0}`;
  if (obj.printed !== null && obj.printedKey === key) return obj.printed;
  let printed = buildPrinted(game, obj);
  if (x > 0) printed = replaceCharacteristics(printed, { chosenX: x });
  obj.printed = printed;
  obj.printedKey = key;
  return printed;
}

/** A card, or a token's synthetic card carrying its own abilities. */
interface CardShape {
  readonly name?: string;
  readonly layout?: Layout;
  readonly faces?: readonly FaceDef[];
  readonly abilities?: readonly Ability[];
  readonly face_abilities?: readonly (readonly Ability[])[];
}

function buildPrinted(game: Game, obj: GameObject): Characteristics {
  const card = obj.card as CardShape | null;
  if (card === null || card === undefined) return makeCharacteristics();
  // CR 710.1c: an unflipped flip card reads its top half; flipped, the bottom.
  const faceIndex = obj.flipped && obj.faceIndex === 0 ? 1 : obj.faceIndex;
  const faces = card.faces ?? [];
  // KNOWN: CR 718.2 prototype faces (Python card_face/prototype_face) are not
  // ported yet; a prototyped object reads no face here.
  const face = faces[faceIndex];
  if (face === undefined) return makeCharacteristics({ name: card.name ?? "" });
  // Tokens and emblems carry their abilities; cards get them from the IR.
  const perFace = card.face_abilities ?? [];
  let abilities: readonly Ability[];
  if (faceIndex < perFace.length) abilities = perFace[faceIndex] ?? [];
  else if (card.abilities !== undefined) abilities = card.abilities;
  else abilities = game.abilityProvider.abilitiesFor(card, faceIndex);
  let printed = fromFace(face, [...abilities, ...intrinsicAbilities(face.type_line)]);
  if (faceIndex !== obj.faceIndex) {
    const top = faces[obj.faceIndex];
    if (top !== undefined) {
      printed = replaceCharacteristics(printed, {
        manaCost: top.mana_cost,
        hasManaCost: top.has_mana_cost,
        colors: top.color_indicator ?? top.colors,
      });
    }
  } else if (faceIndex === 1 && card.layout !== undefined && TRANSFORMING_LAYOUTS.has(card.layout)) {
    // CR 712.8c, 712.8e: transformed, it keeps its front face's mana value.
    const front = faces[0];
    if (front !== undefined) printed = replaceCharacteristics(printed, { manaValueFromFront: manaValue(front.mana_cost) });
  }
  return printed;
}

/**
 * The printed characteristics of a face (characteristics.py `from_face`).
 * CR 208.2: a printed "*" is null, a signal for a characteristic-defining
 * ability, never zero. A colour indicator is the whole colour (CR 204.2).
 */
export function fromFace(face: FaceDef, abilities: readonly Ability[] = []): Characteristics {
  return makeCharacteristics({
    name: face.name,
    manaCost: face.mana_cost,
    hasManaCost: face.has_mana_cost,
    colors: face.color_indicator ?? face.colors,
    typeLine: face.type_line,
    abilities,
    power: printedNumber(face.power),
    toughness: printedNumber(face.toughness),
    loyalty: printedNumber(face.loyalty),
    defense: printedNumber(face.defense),
    text: face.oracle_text,
  });
}

// ---------------------------------------------------------------------------
// Face-down objects (cr708_face_down.py)
// ---------------------------------------------------------------------------

/** What turned it face down, when that lists ward {2} (CR 702.168a, 701.58a). */
const WARDED: ReadonlySet<string> = new Set(["Disguise", "Cloak"]);
const FACE_DOWN_BODY_ZONES: ReadonlySet<Zone> = new Set([Zone.BATTLEFIELD, Zone.STACK]);

/** CR 708.2: a face-down permanent is a nameless 2/2 creature. */
export function faceDownCharacteristics(obj: GameObject): Characteristics {
  return makeCharacteristics({
    typeLine: { supertypes: Supertype.NONE, types: CardType.CREATURE, subtypes: [] },
    abilities: WARDED.has(obj.faceDownBy) ? [WARD_TWO] : [],
    power: 2,
    toughness: 2,
  });
}

export function hiddenCharacteristics(): Characteristics {
  return makeCharacteristics();
}

export function isHidden(obj: GameObject): boolean {
  return obj.faceDown && !FACE_DOWN_BODY_ZONES.has(obj.zone);
}

const WARD_TWO: Ability = {
  $: "Ability",
  kind: ir("AbilityKind.STATIC"),
  keyword: "Ward",
  text: "Ward {2}",
  cost: {
    $: "Cost",
    components: [
      { $: "CostComponent", kind: ir("CostKind.MANA"), mana: { $: "ManaCost", symbols: [{ $: "ManaSymbol", kind: ir("ManaSymbolKind.GENERIC"), generic: 2 }] } },
    ],
  },
};

// ---------------------------------------------------------------------------
// The board computation
// ---------------------------------------------------------------------------

/** One object's characteristics, from the whole-board computation. */
export function computeCharacteristics(game: Game, obj: GameObject): Characteristics {
  // A permanent that left is asked about only as it last existed (CR 603.10a, 608.2h):
  // its counters, and what was changing it then, count.
  if (obj.lastKnownCharacteristics !== null) return obj.lastKnownCharacteristics;
  if (obj.zone !== Zone.BATTLEFIELD && obj.zone !== Zone.STACK) {
    if (obj.faceDown) return hiddenCharacteristics();
    const reached = board(game).get(obj.id);
    if (reached !== undefined) return reached;
    return applyCda(game, obj, printedCharacteristics(game, obj));
  }
  return board(game).get(obj.id) ?? printedCharacteristics(game, obj);
}

/** The abilities of an object off the battlefield: with those an effect gives it there ("it gains suspend"), or as printed. */
export function abilitiesElsewhere(game: Game, obj: GameObject): readonly Ability[] {
  return (board(game).get(obj.id) ?? printedCharacteristics(game, obj)).abilities;
}

type Grants = Map<ObjectId, [Ability, number][]>;

/**
 * Characteristics of every object continuous effects can touch: the
 * battlefield, the stack (CR 610.5), emblems, and objects elsewhere that an
 * effect names (CR 611.2c, 611.3a).
 */
export function computeBoard(game: Game): Board {
  return computeFull(game).board;
}

/** Battlefield, stack and emblems, in that order (without objects reached elsewhere). */
function mainScope(game: Game): GameObject[] {
  const scope: GameObject[] = [];
  for (const id of game.battlefield) pushIfPresent(game, scope, id);
  for (const id of game.stack) pushIfPresent(game, scope, id);
  for (const id of game.command) {
    const obj = game.objects.get(id);
    if (obj !== undefined && obj.kind === ObjectKind.EMBLEM) scope.push(obj);
  }
  return scope;
}

function computeFull(game: Game): { board: Board; meta: BoardMeta } {
  const scope = mainScope(game);
  const reached = reachedElsewhere(game, scope);
  scope.push(...reached);
  const run = computeOn(game, scope);
  return { board: run.state, meta: metaOf(game, run, reached.length > 0) };
}

interface LayerRun {
  readonly state: Board;
  /** Every effect applied, both passes of liveEffects. */
  readonly effects: readonly ContinuousEffect[];
  /** The static abilities' effects of the final pass, in order. */
  readonly statics: readonly ContinuousEffect[];
}

/** The layer system over these objects only (all of them, for a full board). */
function computeOn(game: Game, scope: readonly GameObject[]): LayerRun {
  const state: Board = new Map();
  // CR 711.2a-b: a leveler's band applies by its level counters (rules/dummies.ts).
  for (const obj of scope) state.set(obj.id, withLevelBands(game, obj, printedCharacteristics(game, obj)));
  const byId = new Map<ObjectId, GameObject>(scope.map((o) => [o.id, o]));
  const previous = game.boardInProgress;
  game.boardInProgress = state;
  const first = liveEffects(game, state, byId);
  let second: ContinuousEffect[] = first;
  try {
    let byLayer = groupByLayer(first);
    const grants: Grants = new Map();
    for (const layer of LAYER_ORDER) {
      applyLayer(game, layer, state, byId, byLayer.get(layer) ?? [], grants);
      if (layer === Layer.PT_SET) {
        for (const [id, chars] of state) {
          state.set(id, replaceCharacteristics(chars, {
            basePowerAfterSetting: chars.power,
            baseToughnessAfterSetting: chars.toughness,
          }));
        }
      }
      if (layer === Layer.ABILITY) {
        second = liveEffects(game, state, byId, grants);
        // CR 613.8a: a static ability granted in layer 6 whose own effect is a
        // layer-6 one ("This creature has first strike", quoted in Restless
        // Spire's animation) depends on the grant, whose application changes
        // its existence, so it applies after it, still in layer 6. Bounded:
        // a grant of a grant of a grant is as deep as any card goes.
        const applied = new Set<Effect>(first.filter((ce) => ce.fromStaticAbility && ce.layer === Layer.ABILITY).map((ce) => ce.effect as Effect));
        for (let round = 0; round < 4; round += 1) {
          const fresh = second.filter((ce) => ce.fromStaticAbility && ce.layer === Layer.ABILITY && !applied.has(ce.effect as Effect));
          if (fresh.length === 0) break;
          for (const ce of fresh) applied.add(ce.effect as Effect);
          applyLayer(game, Layer.ABILITY, state, byId, fresh, grants, false);
          second = liveEffects(game, state, byId, grants);
        }
        // CR 113.11: "can't have or gain flying": nothing adds it either, whenever it would have.
        const never = second.filter((ce) => kindOf(ce.effect as Effect) === EK.REMOVE_ABILITIES && (ce.effect as Effect).rule === CANT_HAVE);
        if (never.length > 0) {
          applyLayer(game, Layer.ABILITY, state, byId, never, null, false);
          second = liveEffects(game, state, byId, grants);
        }
        byLayer = groupByLayer(second);
      }
    }
    for (const [id, obj] of byId) state.set(id, settleTypeCharacteristics(obj, state.get(id) as Characteristics));
  } finally {
    game.boardInProgress = previous;
  }
  return { state, effects: [...first, ...second], statics: second.filter((ce) => ce.fromStaticAbility) };
}

// -- the incremental board (behind `setIncrementalBoard`) --------------------------------

interface BoardMeta {
  /** Every effect is of the kinds and shapes a partial recompute can trust (`closedEffect`). */
  readonly closed: boolean;
  /** Effects created by resolutions, by identity, as of the cached board. */
  readonly resolutionEffects: ReadonlySet<ContinuousEffect>;
  /** The static abilities' effects, in order, as of the cached board. */
  readonly statics: readonly ContinuousEffect[];
  /** The objects those come from. */
  readonly sources: ReadonlySet<ObjectId>;
}

function metaOf(game: Game, run: LayerRun, reached: boolean): BoardMeta {
  const resolutionEffects = new Set(game.continuousEffects.filter((ce) => !ce.expired && EFFECT_LAYERS.has(kindOf(ce.effect as Effect))));
  const closed =
    !reached &&
    (game.boardReads & BoardRead.CONDITION) === 0 &&
    perpetuallyChanged(game).length === 0 &&
    game.continuousEffects.every((ce) => ce.expired || closedEffect(ce)) &&
    run.effects.every(closedEffect);
  return { closed, resolutionEffects, statics: run.statics, sources: new Set(run.statics.map((ce) => ce.source)) };
}

const LOCAL_FILTER_KEYS: ReadonlySet<string> = new Set([
  "$", "types_any", "types_all", "types_none", "supertypes_all", "supertypes_none", "subtypes_any", "subtypes_all", "subtypes_none",
  "colors_any", "colors_all", "colors_none", "must_be_colorless", "must_be_coloured", "must_be_multicolored", "must_be_monocolored",
  "named", "not_named", "other_than_source", "source_only", "specific", "zones", "controller", "owner", "is_token",
]);
const LOCAL_RELATIONS: ReadonlySet<number> = new Set([0, 1, 2, 3]); // ANY, YOU, OPPONENT, SAME_AS_SOURCE

/** Whether a filter reads only the object's own lasting characteristics (not tapped, attacking, counters, other objects). */
function localFilter(spec: ObjectFilter): boolean {
  const defaults = IR_DEFAULTS.ObjectFilter as Record<string, unknown>;
  for (const [key, value] of Object.entries(spec)) {
    if (LOCAL_FILTER_KEYS.has(key)) continue;
    if (value === undefined || value === null) continue;
    if (JSON.stringify(value) === JSON.stringify(defaults[key] ?? null)) continue;
    return false;
  }
  if (!LOCAL_RELATIONS.has(num(spec.controller)) || !LOCAL_RELATIONS.has(num(spec.owner))) return false;
  const zones = numSet(spec.zones, [Zone.BATTLEFIELD]);
  return zones.size === 1 && zones.has(Zone.BATTLEFIELD);
}

/**
 * An effect a partial recompute can trust: it only changes P/T or adds
 * abilities, by constant amounts, under no condition, to objects picked by
 * a local filter that reads neither P/T nor abilities, so no effect can
 * depend on another (CR 613.8) and objects nobody touched keep their result.
 */
function closedEffect(ce: ContinuousEffect): boolean {
  const effect = ce.effect as Effect;
  const kind = kindOf(effect);
  if (kind !== EK.MODIFY_PT && kind !== EK.GRANT_ABILITY) return false;
  if (ce.isCda) return false;
  if (kind === EK.MODIFY_PT && (!constantOrAbsent(effect.amount) || !constantOrAbsent(effect.amount2))) return false;
  if (ce.ability !== null && ce.ability.static_condition !== undefined && num(ce.ability.static_condition.kind) !== 0) return false;
  const spec = effect.targets;
  if (spec === undefined || spec === null) return true;
  if (!localFilter(spec)) return false;
  const read = fieldsRead(spec);
  return !read.pt && !read.abilities;
}

const constantOrAbsent = (value: Value | undefined): boolean => value === undefined || isConstant(value);

/**
 * The board recomputed only where it can have changed, or null where that
 * can't be trusted (then it's computed in full). Valid when every change
 * since the cache was typed (`game.boardDirty`), every effect is closed,
 * none was removed or expired, new ones aim only at changed objects, and
 * the static abilities' effects are the same ones: then an object nobody
 * touched has the same characteristics as before. The changed objects, new
 * objects and every static ability's source are recomputed, together, by
 * the same layer code as a full board.
 */
function computePartial(game: Game, cache: Board, meta: BoardMeta, dirty: ReadonlySet<ObjectId>): { board: Board; meta: BoardMeta; computed: number } | null {
  if (!meta.closed) return null;
  const scope = mainScope(game);
  if (reachedElsewhere(game, scope).length > 0) return null;
  const live = game.continuousEffects.filter((ce) => !ce.expired && EFFECT_LAYERS.has(kindOf(ce.effect as Effect)));
  const liveSet = new Set(live);
  for (const ce of meta.resolutionEffects) if (!liveSet.has(ce)) return null;
  for (const ce of live) {
    if (meta.resolutionEffects.has(ce)) continue;
    if (!closedEffect(ce)) return null;
    const spec = (ce.effect as Effect).targets;
    const aimed = spec == null ? [ce.source] : list(spec.specific);
    if (aimed.length === 0 || aimed.some((id) => !dirty.has(id))) return null;
  }
  const recompute = scope.filter((obj) => dirty.has(obj.id) || meta.sources.has(obj.id) || !cache.has(obj.id));
  const run = computeOn(game, recompute);
  if (!run.effects.every(closedEffect) || (game.boardReads & BoardRead.CONDITION) !== 0) return null;
  if (run.statics.length !== meta.statics.length) return null;
  for (let i = 0; i < run.statics.length; i += 1) {
    const a = run.statics[i]!;
    const b = meta.statics[i]!;
    if (a.source !== b.source || a.timestamp !== b.timestamp || a.ability !== b.ability || a.effect !== b.effect) return null;
  }
  const board: Board = new Map();
  for (const obj of scope) board.set(obj.id, run.state.get(obj.id) ?? (cache.get(obj.id) as Characteristics));
  return {
    board,
    meta: { closed: true, resolutionEffects: liveSet, statics: run.statics, sources: meta.sources },
    computed: recompute.length,
  };
}

/** CR 611.3a: a cached board must still be what a fresh one would be. For the verify mode. */
function verifyCached(game: Game, cached: Board): void {
  const reads = game.boardReads;
  const fresh = computeFull(game).board;
  // Read in the middle of a move, one of them has the object and the other doesn't yet.
  const difference = boardDifference(new Map([...cached].filter(([id]) => fresh.has(id))), new Map([...fresh].filter(([id]) => cached.has(id))));
  game.boardReads = reads;
  if (difference !== null) throw new Error(`the cached board is stale: ${difference}`);
}

/** Where two boards differ, or null: for the check mode. */
function boardDifference(a: Board, b: Board): string | null {
  if (a.size !== b.size) return `sizes ${a.size} and ${b.size}`;
  const ids = [...a.keys()];
  if (ids.some((id, i) => id !== [...b.keys()][i])) return "object order";
  for (const id of ids) {
    const x = a.get(id) as Characteristics;
    const y = b.get(id);
    if (y === undefined) return `object ${id} missing`;
    for (const key of Object.keys(x) as (keyof Characteristics)[]) {
      if (x[key] === y[key]) continue;
      if (key === "abilities") {
        const xa = x.abilities;
        const ya = y.abilities;
        if (xa.length === ya.length && xa.every((ab, i) => ab === ya[i] || irEqual(ab, ya[i]))) continue;
      } else if (JSON.stringify(x[key]) === JSON.stringify(y[key])) {
        continue;
      }
      return `object ${id} ${key}`;
    }
  }
  return null;
}

function pushIfPresent(game: Game, out: GameObject[], id: ObjectId): void {
  const obj = game.objects.get(id);
  if (obj !== undefined) out.push(obj);
}

/**
 * cr300_characteristics.py `settle_type_characteristics`: CR 208.3, a
 * noncreature permanent has no power or toughness (and CR 301.7a, a Vehicle
 * that isn't a creature).
 */
export function settleTypeCharacteristics(obj: GameObject, chars: Characteristics): Characteristics {
  if (obj.zone !== Zone.BATTLEFIELD || isCreature(chars)) return chars;
  if (chars.power === null && chars.toughness === null) return chars;
  return replaceCharacteristics(chars, { power: null, toughness: null });
}

const ELSEWHERE: readonly Zone[] = [Zone.GRAVEYARD, Zone.EXILE, Zone.HAND, Zone.LIBRARY];

function reachedElsewhere(game: Game, scope: readonly GameObject[]): GameObject[] {
  const seen = new Set(scope.map((o) => o.id));
  const out: GameObject[] = [];
  const admit = (obj: GameObject | undefined): void => {
    if (obj === undefined || seen.has(obj.id) || !isLive(obj)) return;
    if (!ELSEWHERE.includes(obj.zone)) return;
    seen.add(obj.id);
    out.push(obj);
  };
  const zones = new Set<Zone>();
  for (const ce of game.continuousEffects) {
    const effect = ce.effect as Effect;
    const spec = effect.targets;
    if (ce.expired || spec === undefined || spec === null || !EFFECT_LAYERS.has(kindOf(effect))) continue;
    const specZones = numSet(spec.zones, [Zone.BATTLEFIELD]);
    const specific = list(spec.specific);
    if (specific.length > 0) {
      for (const id of specific) {
        const obj = game.objects.get(id);
        if (obj !== undefined && (specZones.size === 0 || specZones.has(obj.zone))) admit(obj);
      }
    } else {
      for (const z of specZones) if (ELSEWHERE.includes(z)) zones.add(z);
    }
  }
  for (const obj of scope) {
    if (obj.zone !== Zone.BATTLEFIELD && obj.kind !== ObjectKind.EMBLEM) continue;
    for (const ability of printedCharacteristics(game, obj).abilities) {
      if (num(ability.kind) !== AK.STATIC || flag(ability.unparsed)) continue;
      for (const effect of continuousParts(list(ability.effects))) {
        if (effect.targets && EFFECT_LAYERS.has(kindOf(effect))) {
          for (const z of numSet(effect.targets.zones, [Zone.BATTLEFIELD])) if (ELSEWHERE.includes(z)) zones.add(z);
        }
      }
    }
  }
  // Cards whose static abilities function from the graveyard, and what those reach.
  for (const p of game.players) {
    for (const id of p.graveyard) {
      const obj = game.objects.get(id);
      if (obj !== undefined && worksBuried(game, obj)) admit(obj);
    }
  }
  for (const zone of [...zones].sort((a, b) => a - b)) {
    if (zone === Zone.EXILE) {
      for (const id of game.exile) admit(game.objects.get(id));
      continue;
    }
    for (const p of game.players) {
      const ids = zone === Zone.LIBRARY ? p.library : zone === Zone.HAND ? p.hand : p.graveyard;
      for (const id of ids) admit(game.objects.get(id));
    }
  }
  // MTG Arena's "perpetually": a card changed perpetually carries the
  // change into every zone, so it is computed wherever it is.
  for (const obj of perpetuallyChanged(game)) admit(obj);
  return out;
}

function applyLayer(
  game: Game,
  layer: Layer,
  state: Board,
  byId: Map<ObjectId, GameObject>,
  effects: readonly ContinuousEffect[],
  grants: Grants | null,
  /** False for a second pass over layer 6's dependent grants: keyword counters are already on (CR 122.1b). */
  withLayerBasics = true,
): void {
  if (layer === Layer.CONTROL) {
    applyControl(game, state, byId);
    return;
  }
  if (layer === Layer.FACE_DOWN) {
    for (const [id, obj] of byId) if (obj.faceDown) state.set(id, faceDownCharacteristics(obj));
    return;
  }
  if (layer === Layer.TYPE) {
    applyBestowed(state, byId);
    applyImpending(state, byId);
  }
  if (layer === Layer.ABILITY && withLayerBasics) {
    for (const [id, obj] of byId) state.set(id, applyKeywordCounters(obj, state.get(id) as Characteristics));
  }
  if (layer === Layer.PT_CDA) {
    for (const [id, obj] of byId) state.set(id, applyCda(game, obj, state.get(id) as Characteristics));
    return;
  }
  if (layer === Layer.PT_COUNTERS) {
    for (const [id, obj] of byId) state.set(id, applyCounters(obj, state.get(id) as Characteristics));
    return;
  }
  if (effects.length === 0) return;
  const ordered = [...byId.keys()].sort((a, b) => a - b);
  for (const ce of orderEffects(game, effects, state, byId)) {
    if (!stillExists(state, ce)) continue;
    const records = grants !== null && kindOf(ce.effect as Effect) === EK.GRANT_ABILITY;
    for (const id of candidateIds(ce, ordered, byId)) {
      const obj = byId.get(id) as GameObject;
      const before = state.get(id) as Characteristics;
      if (!affects(game, ce, obj, before)) continue;
      const after = applyEffect(game, obj, before, ce);
      state.set(id, after);
      if (records) recordGrant(grants as Grants, id, before, after, ce.timestamp);
    }
  }
}

/** CR 613.7a: note which abilities a grant added, and when. The latest wins. */
function recordGrant(grants: Grants, id: ObjectId, before: Characteristics, after: Characteristics, timestamp: number): void {
  let kept = grants.get(id);
  if (kept === undefined) {
    kept = [];
    grants.set(id, kept);
  }
  for (const ability of after.abilities.slice(before.abilities.length)) {
    const index = kept.findIndex(([known]) => known === ability || irEqual(known, ability));
    if (index < 0) kept.push([ability, timestamp]);
    else if (timestamp > (kept[index] as [Ability, number])[1]) kept[index] = [ability, timestamp];
  }
}

function grantedTimestamp(grants: Grants | null, id: ObjectId, ability: Ability): number {
  if (grants === null) return 0;
  for (const [known, when] of grants.get(id) ?? []) if (known === ability || irEqual(known, ability)) return when;
  return 0;
}

/** Whether the static ability generating this effect is still present. */
function stillExists(state: Board, ce: ContinuousEffect): boolean {
  if (!ce.fromStaticAbility || ce.ability === null) return true;
  const chars = state.get(ce.source);
  return chars !== undefined && irIncludes(chars.abilities, ce.ability);
}

function groupByLayer(effects: readonly ContinuousEffect[]): Map<number, ContinuousEffect[]> {
  const out = new Map<number, ContinuousEffect[]>();
  for (const ce of effects) {
    const bucket = out.get(ce.layer);
    if (bucket) bucket.push(ce);
    else out.set(ce.layer, [ce]);
  }
  return out;
}

/**
 * Continuous effects in existence: those from resolved spells (CR 611.2),
 * and those regenerated from static abilities that exist now and function
 * where their object is (CR 611.3, 604.2).
 */
function liveEffects(game: Game, state: Board, byId: Map<ObjectId, GameObject>, grants: Grants | null = null): ContinuousEffect[] {
  const out = game.continuousEffects.filter((ce) => !ce.expired && EFFECT_LAYERS.has(kindOf(ce.effect as Effect)));
  // MTG Arena's "perpetually": each card's perpetual changes, to that card alone, in every zone.
  out.push(...perpetualContinuousEffects(game, byId));
  for (const [id, obj] of byId) {
    if (obj.phasedOut) continue;
    const buried = obj.zone === Zone.GRAVEYARD;
    const cast = obj.zone === Zone.STACK;
    if (!buried && !cast && obj.zone !== Zone.BATTLEFIELD && !(obj.zone === Zone.COMMAND && obj.kind === ObjectKind.EMBLEM)) continue;
    for (const ability of (state.get(id) as Characteristics).abilities) {
      if (num(ability.kind) !== AK.STATIC || flag(ability.unparsed)) continue;
      // CR 113.6b: an ability that says where it functions does so only there.
      if (buried !== onlyFromGraveyard(ability)) continue;
      // "This spell has cascade as long as ..." (Bloodbraid Marauder): works on the stack.
      if (cast && (flag(ability.is_characteristic_defining) || !numSet(ability.functions_in, [Zone.BATTLEFIELD]).has(Zone.STACK))) continue;
      if (num(ability.static_condition?.kind) !== 0) noteBoardRead(game, BoardRead.CONDITION);
      if (!staticConditionHolds(game, obj, ability)) continue;
      const timestamp = Math.max(obj.timestamp, grantedTimestamp(grants, id, ability));
      for (const effect of continuousParts(list(ability.effects))) {
        out.push({
          effect,
          source: obj.id,
          controller: obj.controller,
          timestamp,
          layer: layerFor(effect),
          duration: num(effect.duration),
          createdTurn: 0,
          ability,
          fromStaticAbility: true,
          isCda: flag(ability.is_characteristic_defining),
          expired: false,
        });
      }
    }
  }
  return out;
}

/** "As long as this card is in your graveyard, ..." (Anger): functions in the graveyard and nowhere else. */
function onlyFromGraveyard(ability: Ability): boolean {
  const zones = numSet(ability.functions_in, [Zone.BATTLEFIELD]);
  return zones.size === 1 && zones.has(Zone.GRAVEYARD);
}

/** Whether a card has a static ability that works from the graveyard, by its printed abilities. */
const BURIED_STATICS = new WeakMap<object, boolean>();
function worksBuried(game: Game, obj: GameObject): boolean {
  const abilities = printedCharacteristics(game, obj).abilities;
  let found = BURIED_STATICS.get(abilities);
  if (found === undefined) {
    found = abilities.some((a) => num(a.kind) === AK.STATIC && !flag(a.unparsed) && onlyFromGraveyard(a));
    BURIED_STATICS.set(abilities, found);
  }
  return found;
}

/** The continuous effects inside a static ability, sequences opened up. */
function continuousParts(effects: readonly Effect[]): Effect[] {
  const found: Effect[] = [];
  const stack = [...effects];
  while (stack.length > 0) {
    const effect = stack.shift() as Effect;
    const kind = kindOf(effect);
    if (CONTINUOUS_KINDS.has(kind)) found.push(effect);
    else if (kind === EK.SEQUENCE) stack.unshift(...list(effect.children));
  }
  return found;
}

function staticConditionHolds(game: Game, obj: GameObject, ability: Ability): boolean {
  const condition = ability.static_condition;
  if (condition === undefined || num(condition.kind) === 0) return true;
  return matchHooks().holds(game, condition, { source: obj.id, controller: obj.controller });
}

/**
 * Whether a continuous effect applies to this object, given `chars`. Asked
 * afresh every time (CR 604.4); a static ability never reaches last-known
 * information (CR 604.7), so no allowStale.
 */
function affects(game: Game, ce: ContinuousEffect, obj: GameObject, chars: Characteristics): boolean {
  const effect = ce.effect as Effect;
  const spec = effect.targets;
  // "You have hexproof" is the player's (CR 702.11c), not the permanent's that says it.
  if (spec === undefined || spec === null) return obj.id === ce.source && !(kindOf(effect) === EK.GRANT_ABILITY && effect.players != null);
  if (obj.phasedOut || !EFFECT_LAYERS.has(kindOf(effect))) return false;
  return matchHooks().matches(game, obj, spec, { source: ce.source, controller: ce.controller, override: chars });
}

/**
 * Order one layer's effects (CR 613.7, 613.8): CDAs first, then timestamp;
 * an effect that depends on another comes after it; a dependency loop falls
 * back to timestamp order.
 */
export function orderEffects(game: Game, effects: readonly ContinuousEffect[], state: Board, byId: Map<ObjectId, GameObject>): ContinuousEffect[] {
  const ordered = [...effects].sort(
    (a, b) => (a.isCda ? 0 : 1) - (b.isCda ? 0 : 1) || a.timestamp - b.timestamp || a.source - b.source,
  );
  if (ordered.length < 2) return ordered;
  if (noDependencyPossible(ordered)) return ordered;
  const count = ordered.length;
  const probe = new DependencyProbe(game, ordered, state, byId);
  const depends: Set<number>[] = ordered.map(() => new Set());
  // Which effects change each object: an effect A whose reach is known can
  // depend only on those (dependsOn looks at nothing else), unless A comes
  // from a static ability, whose source losing it counts too.
  const changers = new Map<ObjectId, number[]>();
  for (let j = 0; j < count; j += 1) {
    for (const id of probe.footprint(j).keys()) {
      const list = changers.get(id);
      if (list === undefined) changers.set(id, [j]);
      else list.push(j);
    }
  }
  for (let i = 0; i < count; i += 1) {
    const a = ordered[i] as ContinuousEffect;
    const reach = a.fromStaticAbility && a.ability !== null ? null : probe.reachOf(i);
    if (reach === null) {
      for (let j = 0; j < count; j += 1) if (i !== j && probe.dependsOn(i, j)) depends[i]?.add(j);
      continue;
    }
    const tried = new Set<number>();
    for (const id of reach) {
      for (const j of changers.get(id) ?? []) {
        if (j === i || tried.has(j)) continue;
        tried.add(j);
        if (probe.dependsOn(i, j)) depends[i]?.add(j);
      }
    }
  }
  if (depends.every((d) => d.size === 0)) return ordered;
  const remaining = new Set(ordered.map((_, i) => i));
  const out: ContinuousEffect[] = [];
  while (remaining.size > 0) {
    let ready = [...remaining].filter((i) => ![...(depends[i] as Set<number>)].some((j) => remaining.has(j)));
    if (ready.length === 0) ready = [...remaining];
    // The earliest by (timestamp, source, position), as Python's min(key=...).
    const key = (i: number): [number, number, number] => {
      const ce = ordered[i] as ContinuousEffect;
      return [ce.timestamp, ce.source, i];
    };
    const before = (x: number, y: number): boolean => {
      const [a, b] = [key(x), key(y)];
      return (a[0] - b[0] || a[1] - b[1] || a[2] - b[2]) < 0;
    };
    const chosen = ready.reduce((best, i) => (before(i, best) ? i : best));
    out.push(ordered[chosen] as ContinuousEffect);
    remaining.delete(chosen);
  }
  return out;
}

/**
 * Whether CR 613.8a can find no dependency among these effects, without the
 * pairwise search. When every effect only changes P/T or only adds
 * abilities, none can remove the ability behind another, and none changes
 * a field any of their filters reads, so `dependsOn` would answer no for
 * every pair. (An effect with no filter applies to its source by id, and
 * reads nothing.) Any other kind of effect goes through the search.
 */
function noDependencyPossible(effects: readonly ContinuousEffect[]): boolean {
  let changesPt = false;
  let addsAbilities = false;
  for (const ce of effects) {
    const kind = kindOf(ce.effect as Effect);
    if (kind === EK.MODIFY_PT || kind === EK.SET_PT || kind === EK.SWITCH_PT) changesPt = true;
    else if (kind === EK.GRANT_ABILITY) addsAbilities = true;
    else return false;
  }
  for (const ce of effects) {
    const spec = (ce.effect as Effect).targets;
    if (spec == null) continue;
    const read = fieldsRead(spec);
    if ((changesPt && read.pt) || (addsAbilities && read.abilities)) return false;
  }
  return true;
}

interface FieldsRead {
  readonly abilities: boolean;
  readonly pt: boolean;
}

const PT_FIELDS: ReadonlySet<string> = new Set(["power", "toughness", "basePowerAfterSetting", "baseToughnessAfterSetting"]);

/** Which of the abilities and P/T fields an object filter can read of the object itself (match/matching.ts). */
function fieldsRead(spec: ObjectFilter): FieldsRead {
  let abilities = list(spec.has_keyword).length > 0 || list(spec.lacks_keyword).length > 0;
  let pt = spec.power != null || spec.toughness != null || spec.base_power != null || spec.base_toughness != null;
  for (const alt of list(spec.any_of) as ObjectFilter[]) {
    const inner = fieldsRead(alt);
    abilities ||= inner.abilities;
    pt ||= inner.pt;
  }
  return { abilities, pt };
}

/**
 * The objects `affects` could say yes to, in id order (`ids` sorted): only
 * the named ones when the filter names objects (matching rejects every other
 * id first), only the source when there is no filter, otherwise `ids`
 * itself. Same answers as testing every object, and the only cheap way
 * through a swarm of tokens each given its own "+2/+0 until end of turn".
 */
function candidateIds(effect: ContinuousEffect, ids: readonly ObjectId[], byId: ReadonlyMap<ObjectId, GameObject>): readonly ObjectId[] {
  const spec = (effect.effect as Effect).targets;
  if (spec === undefined || spec === null) return byId.has(effect.source) ? [effect.source] : [];
  const named = list(spec.specific);
  if (named.length === 0) return ids;
  if (named.length === 1) return byId.has(named[0] as ObjectId) ? [named[0] as ObjectId] : [];
  return [...new Set(named as ObjectId[])].filter((id) => byId.has(id)).sort((a, b) => a - b);
}

/**
 * CR 613.8a, tried rather than hard-coded: apply B, then ask whether A still
 * exists, still applies to the same objects, and still does the same thing.
 * Each effect's footprint is worked out once per layer.
 */
class DependencyProbe {
  private readonly ids: ObjectId[];
  private readonly footprints = new Map<number, Map<ObjectId, Characteristics>>();
  private readonly applies = new Map<string, boolean>();

  constructor(
    private readonly game: Game,
    private readonly effects: readonly ContinuousEffect[],
    private readonly state: Board,
    private readonly byId: Map<ObjectId, GameObject>,
  ) {
    this.ids = [...byId.keys()].sort((a, b) => a - b);
  }

  footprint(index: number): Map<ObjectId, Characteristics> {
    let found = this.footprints.get(index);
    if (found === undefined) {
      const effect = this.effects[index] as ContinuousEffect;
      found = new Map();
      for (const id of this.candidates(effect)) {
        const obj = this.byId.get(id) as GameObject;
        const base = this.state.get(id) as Characteristics;
        if (affects(this.game, effect, obj, base)) found.set(id, applyEffect(this.game, obj, base, effect));
      }
      this.footprints.set(index, found);
    }
    return found;
  }

  /**
   * The objects `affects` could say yes to, in id order: only the named ones
   * when the filter names objects (matching rejects every other id first),
   * only the source when there is no filter. Everything otherwise. A
   * shortcut with the same answers: a swarm of tokens each given "+2/+0
   * until end of turn" made this pairwise search the whole game's cost.
   */
  private candidates(effect: ContinuousEffect): readonly ObjectId[] {
    return candidateIds(effect, this.ids, this.byId);
  }

  private readonly reaches = new Map<number, ReadonlySet<ObjectId> | null>();

  /** `reach`, for orderEffects. */
  reachOf(index: number): ReadonlySet<ObjectId> | null {
    return this.reach(index);
  }

  /** `candidates` as a set, or null for "any object". */
  private reach(index: number): ReadonlySet<ObjectId> | null {
    if (!this.reaches.has(index)) {
      const found = this.candidates(this.effects[index] as ContinuousEffect);
      this.reaches.set(index, found === this.ids ? null : new Set(found));
    }
    return this.reaches.get(index) ?? null;
  }

  private appliesBefore(index: number, id: ObjectId): boolean {
    const key = `${index}|${id}`;
    let known = this.applies.get(key);
    if (known === undefined) {
      known = affects(this.game, this.effects[index] as ContinuousEffect, this.byId.get(id) as GameObject, this.state.get(id) as Characteristics);
      this.applies.set(key, known);
    }
    return known;
  }


  dependsOn(i: number, j: number): boolean {
    const a = this.effects[i] as ContinuousEffect;
    const b = this.effects[j] as ContinuousEffect;
    if (a === b || a.isCda !== b.isCda) return false;
    const footprint = this.footprint(j);
    if (a.fromStaticAbility && a.ability !== null) {
      const after = footprint.get(a.source);
      if (after !== undefined && this.sourceHasAbility(i) && !irIncludes(after.abilities, a.ability)) return true;
    }
    const reach = this.reach(i);
    // An object A can never apply to: no change of B's makes it start (or
    // stop). Walk whichever of the two is smaller; the answer is the same.
    const pairs: Iterable<[ObjectId, Characteristics]> =
      reach === null
        ? footprint
        : reach.size < footprint.size
          ? [...reach].sort((x, y) => x - y).flatMap((id) => (footprint.has(id) ? [[id, footprint.get(id)!] as [ObjectId, Characteristics]] : []))
          : [...footprint].filter(([id]) => reach.has(id));
    for (const [id, afterB] of pairs) {
      if (!this.couldChangeMatch(i, this.state.get(id) as Characteristics, afterB)) continue;
      const obj = this.byId.get(id) as GameObject;
      if (this.appliesBefore(i, id) !== affects(this.game, a, obj, afterB)) return true;
      // CR 613.8a's "what it does": `operation` reads the game, never the
      // characteristics it is handed, and nothing changes while a layer is
      // ordered, so before and after B it is always the same. Python's check
      // here could never fire either; skipped as the dead comparison it is.
    }
    return false;
  }

  private readonly reads = new Map<number, FieldsRead>();

  /**
   * Whether B's change to an object could change A's filter's answer for it.
   * Matching reads only that object's characteristics from the override
   * (other objects come from the board), and abilities only for has/lacks
   * keyword, P/T only for power and toughness bounds. So when B changed
   * nothing but fields A's filter never reads, the answer is the same:
   * skipped. Any other changed field (by reference) is checked in full.
   */
  private couldChangeMatch(index: number, before: Characteristics, after: Characteristics): boolean {
    if (before === after) return false;
    let read = this.reads.get(index);
    if (read === undefined) {
      const spec = ((this.effects[index] as ContinuousEffect).effect as Effect).targets;
      read = spec == null ? { abilities: true, pt: true } : fieldsRead(spec);
      this.reads.set(index, read);
    }
    for (const key of Object.keys(before) as (keyof Characteristics)[]) {
      if (before[key] === after[key]) continue;
      if (key === "abilities") {
        if (read.abilities) return true;
      } else if (PT_FIELDS.has(key)) {
        if (read.pt) return true;
      } else {
        return true;
      }
    }
    for (const key of Object.keys(after) as (keyof Characteristics)[]) if (!(key in before)) return true;
    return false;
  }

  private readonly sourceAbility = new Map<number, boolean>();

  /** Whether A's source has the static ability behind A before B applies. */
  private sourceHasAbility(index: number): boolean {
    let known = this.sourceAbility.get(index);
    if (known === undefined) {
      const a = this.effects[index] as ContinuousEffect;
      const sourceChars = this.state.get(a.source);
      known = this.game.objects.has(a.source) && sourceChars !== undefined && irIncludes(sourceChars.abilities, a.ability);
      this.sourceAbility.set(index, known);
    }
    return known;
  }
}

/** What an effect does, independent of what it does it to (CR 613.8a). */
function operation(game: Game, obj: GameObject, _chars: Characteristics, ce: ContinuousEffect): string {
  const effect = ce.effect as Effect;
  return JSON.stringify([
    kindOf(effect),
    valueOf(game, effect.amount, ce, obj),
    valueOf(game, effect.amount2, ce, obj),
    num(effect.types),
    num(effect.colors),
    strs(effect.keywords),
    str(effect.counter_type),
  ]);
}

function isUnchanged(value: Value | undefined): boolean {
  return value !== undefined && isEnum(value.kind, "ValueKind.UNCHANGED");
}

function isConstant(value: Value): boolean {
  return isEnum(value.kind, "ValueKind.CONSTANT");
}

/** Apply one continuous effect to a characteristic set. */
export function applyEffect(game: Game, obj: GameObject, current: Characteristics, ce: ContinuousEffect): Characteristics {
  const effect = ce.effect as Effect;
  switch (kindOf(effect)) {
    case EK.MODIFY_PT:
      return replaceCharacteristics(current, {
        power: (current.power ?? 0) + valueOf(game, effect.amount, ce, obj),
        toughness: (current.toughness ?? 0) + valueOf(game, effect.amount2, ce, obj),
      });
    case EK.SET_PT:
      return replaceCharacteristics(current, {
        power: isUnchanged(effect.amount) ? current.power : valueOf(game, effect.amount, ce, obj),
        toughness: isUnchanged(effect.amount2) ? current.toughness : valueOf(game, effect.amount2, ce, obj),
      });
    case EK.SWITCH_PT:
      return replaceCharacteristics(current, { power: current.toughness, toughness: current.power });
    case EK.SET_COLOR:
      if (flag(effect.colors_chosen)) {
        // "Is the chosen color": what the source recorded; none chosen, no change.
        const chosen = game.objects.get(ce.source)?.chosenColor ?? 0;
        return chosen === 0 ? current : replaceCharacteristics(current, { colors: effect.rule === "adds-colours" ? current.colors | chosen : chosen });
      }
      // CR 105.3: a new colour replaces the old ones, unless the effect gives it "in addition" to its other colours.
      return replaceCharacteristics(current, { colors: effect.rule === "adds-colours" ? current.colors | num(effect.colors) : num(effect.colors) });
    case EK.TEXT_CHANGE:
      return applyTextChange(current, effect);
    case EK.ADD_TYPE: {
      if (effect.rule === "replaces-types") return settingTypesOf(game, ce, current, effect);
      if (effect.rule === "every-creature-type") return replaceCharacteristics(current, { everyCreatureType: true });
      let subtypes = strs(effect.keywords);
      if (flag(effect.of_chosen_type)) {
        const chosen = game.objects.get(ce.source)?.chosenType ?? "";
        subtypes = chosen ? [chosen] : [];
      }
      const line = addingTypes(current.typeLine, { supertypes: num(effect.supertypes), types: num(effect.types), subtypes });
      return withTypeLine(current, line);
    }
    case EK.REMOVE_TYPE:
      return withTypeLine(current, removingTypes(current.typeLine, { types: num(effect.types), subtypes: strs(effect.keywords) }));
    case EK.SET_TYPE: {
      if (effect.rule === "replaces-types") return settingTypesOf(game, ce, current, effect);
      const types = num(effect.types);
      const words = strs(effect.keywords);
      const setsBasicLandType = (types & CardType.LAND) !== 0 && words.some((s) => BASIC_LAND_MANA.has(s));
      let removed: readonly string[];
      let stripped: Characteristics;
      if (setsBasicLandType) {
        removed = current.typeLine.subtypes.filter(isLandType);
        stripped = replaceCharacteristics(current, { abilities: [] });
      } else {
        removed = current.typeLine.subtypes;
        stripped = replaceCharacteristics(current, { abilities: current.abilities.filter((a) => !flag(a.from_land_type)) });
      }
      let line = removingTypes(current.typeLine, { subtypes: removed });
      line = addingTypes(line, { types, subtypes: words });
      return withTypeLine(stripped, line);
    }
    case EK.GRANT_ABILITY: {
      const granted = [...list(effect.granted_abilities).map((a) => withChoiceOf(game, ce.source, ce.controller, asGivenTo(a, current))), ...strs(effect.keywords).map(keywordAbility)];
      return replaceCharacteristics(current, { abilities: [...current.abilities, ...granted] });
    }
    case EK.REMOVE_ABILITIES: {
      const names = new Set(strs(effect.keywords).map((n) => n.toLowerCase()));
      if (names.size > 0 && !names.has("*")) {
        // CR 702.11e: losing hexproof is losing every "hexproof from [quality]" too.
        const lost = (a: Ability): boolean => {
          const keyword = abilityKeyword(a).toLowerCase();
          return names.has(keyword) || (names.has("hexproof") && keyword.startsWith("hexproof from"));
        };
        return replaceCharacteristics(current, { abilities: current.abilities.filter((a) => !lost(a)) });
      }
      return replaceCharacteristics(current, { abilities: [] });
    }
    case EK.COPY_PERMANENT: {
      // The values as they were when it was copied (CR 707.2b).
      const copied = (effect as CopyEffect).copied;
      // F102, CR 711.2 + 707.2: a copy of a leveler has its bands, read by its own level counters.
      return copied === undefined ? current : withLevelBands(game, obj, copied);
    }
    default:
      return current;
  }
}

const KEYWORD_ABILITIES = new Map<string, Ability>();

/** A bare keyword ability, as granted by name: one frozen object per word, so grants compare by reference first. */
export function keywordAbility(word: string): Ability {
  let found = KEYWORD_ABILITIES.get(word);
  if (found === undefined) {
    found = Object.freeze({ $: "Ability", kind: ir("AbilityKind.STATIC"), keyword: word, text: word }) as Ability;
    KEYWORD_ABILITIES.set(word, found);
  }
  return found;
}

/** A "becomes a copy" effect in force, with the values it gives (faces.ts copyPermanent). */
export type CopyEffect = Effect & { copied?: Characteristics; /** The instruction that made it, for an object entering as a copy. */ madeBy?: Effect };

/**
 * cr707_faces.py `copiable_characteristics`: printed characteristics of the
 * face up, as modified by copy effects only (CR 707.2, 707.3, 613.2), the
 * latest of which wins (CR 613.7); a face-down permanent's are the 2/2's
 * (CR 708.2).
 */
export function copiableCharacteristics(game: Game, obj: GameObject): Characteristics {
  if (obj.faceDown) return faceDownCharacteristics(obj);
  let copy: { timestamp: number; copied: Characteristics } | null = null;
  for (const ce of game.continuousEffects) {
    const copied = (ce.effect as CopyEffect).copied;
    if (copied === undefined || ce.source !== obj.id || ce.expired) continue;
    if (copy === null || ce.timestamp >= copy.timestamp) copy = { timestamp: ce.timestamp, copied };
  }
  if (copy !== null) return copy.copied;
  const printed = printedCharacteristics(game, obj);
  return printed.manaValueFromFront === null ? printed : replaceCharacteristics(printed, { manaValueFromFront: null });
}

/** An ability that defines its object's own power and toughness (CR 604.3), built or as its placeholder. */
const setsSize = (a: Ability): boolean =>
  list(a.effects).some((e) => (flag(a.is_characteristic_defining) && num(e.kind) === EK.SET_PT) || str(e.rule) === "pt-defined-by-count");

/**
 * CR 707.9a-b: ", except it's a 1/1 Spirit in addition to its other types
 * and it has flying" on copied values. A characteristic that is set takes no
 * characteristic-defining ability with it (CR 707.9d): size, colour (devoid),
 * creature types (changeling). `own` is the ability making the copy, for
 * "except it has this ability".
 */
export function withCopyExceptions(
  chars: Characteristics, except: CopyExceptions | null | undefined, own: Ability | null = null, itself: Characteristics | null = null,
): Characteristics {
  if (except == null) return chars;
  let { abilities, typeLine: line, power, toughness, colors, manaCost, hasManaCost, name, loyalty } = chars;
  const had = new Set(abilities.map((a) => abilityKeyword(a).toLowerCase()));
  const without = (word: string): void => {
    abilities = abilities.filter((a) => abilityKeyword(a).toLowerCase() !== word);
  };
  if (flag(except.nonlegendary)) line = { ...line, supertypes: line.supertypes & ~ir("Supertype.LEGENDARY") };
  const subtypes = strs(except.subtypes);
  if (flag(except.in_addition)) {
    line = {
      supertypes: line.supertypes | num(except.supertypes),
      types: line.types | num(except.types),
      subtypes: [...line.subtypes, ...subtypes.filter((s) => !line.subtypes.includes(s))],
    };
  } else {
    // CR 205.1a: "a 4/4 black Zombie", "a 6/6 green Dinosaur creature": what is named replaces those it had.
    if (subtypes.length > 0 || num(except.types) !== 0) line = settingTypes(line, { types: num(except.types), subtypes });
    line = { ...line, supertypes: line.supertypes | num(except.supertypes) }; // "it's legendary"
    if (subtypes.length > 0) without("changeling");
  }
  if (except.power != null) {
    power = num(except.power);
    toughness = num(except.toughness);
    abilities = abilities.filter((a) => !setsSize(a));
  }
  if (num(except.colors) !== 0) {
    colors = num(except.colors) | (flag(except.add_colors) ? colors : 0);
    without("devoid");
  }
  if (flag(except.own_size) && itself !== null) {
    [power, toughness] = [itself.power, itself.toughness];
    abilities = abilities.filter((a) => !setsSize(a));
  }
  if (flag(except.halved)) {
    // "Half that creature's power ... Round up": set values, so no ability defines them (CR 707.9d).
    [power, toughness] = [power === null ? null : Math.ceil(power / 2), toughness === null ? null : Math.ceil(toughness / 2)];
    abilities = abilities.filter((a) => !setsSize(a));
  }
  if (except.loyalty != null) loyalty = num(except.loyalty);
  if (str(except.name)) name = str(except.name);
  else if (flag(except.own_name) && itself !== null) name = itself.name;
  for (const word of strs(except.loses)) without(word.toLowerCase());
  if (flag(except.no_mana_cost)) [manaCost, hasManaCost] = [makeCharacteristics().manaCost, false];
  const added = [
    ...(list(except.abilities) as Ability[]),
    ...(list(except.abilities_if_missing) as Ability[]).filter((a) => !had.has(abilityKeyword(a).toLowerCase())),
    // "It has its other abilities": all but the one making it a copy.
    ...(flag(except.other_abilities) && itself !== null ? itself.abilities.filter((a) => own === null || !irEqual(a, own)) : []),
    ...(flag(except.this_ability) && own !== null ? [own] : []),
  ];
  return replaceCharacteristics(chars, {
    typeLine: line, power, toughness, colors, manaCost, hasManaCost, name, loyalty, abilities: [...abilities, ...added],
  });
}

/** Layer 3 (CR 612): from/to subtype pairs in `keywords`; subtypes only (CR 612.2). */
function applyTextChange(current: Characteristics, effect: Effect): Characteristics {
  const pairs = strs(effect.keywords);
  // CR 612.8: it loses the names it had and has only this one.
  if (effect.rule === "sets-name") return replaceCharacteristics(current, { name: pairs[0] as string });
  if (pairs.length < 2) return current;
  const mapping = new Map<string, string>();
  for (let i = 0; i + 1 < pairs.length; i += 2) mapping.set(pairs[i] as string, pairs[i + 1] as string);
  const line = current.typeLine;
  const swapped = line.subtypes.map((s) => mapping.get(s) ?? s);
  if (swapped.every((s, i) => s === line.subtypes[i])) return current;
  const seen: string[] = [];
  for (const s of swapped) if (!seen.includes(s)) seen.push(s);
  return withTypeLine(current, { supertypes: line.supertypes, types: line.types, subtypes: seen });
}

/**
 * CR 205.1a (typeline.ts `settingTypes`), the effect the parser builds for
 * "becomes a [type]" / "is a [type]" without a CR 205.1b phrase. A land
 * whose land types are replaced loses the abilities those types gave
 * (CR 305.7; `withTypeLine` regrants the new ones).
 */
function settingTypesOf(game: Game, ce: { source: ObjectId }, current: Characteristics, effect: Effect): Characteristics {
  let subtypes = strs(effect.keywords);
  if (flag(effect.of_chosen_type)) {
    const chosen = game.objects.get(ce.source)?.chosenType ?? "";
    if (!chosen) return current; // none chosen: nothing to become
    subtypes = [chosen];
    // CR 305.7: a land made another basic land type loses what its old types and its text gave it.
    if (BASIC_LAND_MANA.has(chosen)) current = replaceCharacteristics(current, { abilities: [] });
  }
  if (current.everyCreatureType === true && subtypes.some((s) => creatureTypesOf({ ...current.typeLine, subtypes: [s] }).length > 0)) {
    current = replaceCharacteristics(current, { everyCreatureType: false }); // CR 205.1a: replaced too
  }
  return withTypeLine(current, settingTypes(current.typeLine, { types: num(effect.types), subtypes }));
}

function isLandType(subtype: string): boolean {
  // The engine's entry points install no registry, so the registry alone left
  // Blood Moon's Breeding Pool a Forest Island Mountain (F103, CR 305.7).
  return LAND_SUBTYPES.has(subtype) || (activeRegistry().typesFor(subtype) & CardType.LAND) !== 0;
}

/** Set a type line and refresh the abilities its types imply (CR 305.6). */
function withTypeLine(current: Characteristics, line: TypeLine): Characteristics {
  const kept = current.abilities.filter((a) => !flag(a.from_land_type));
  return replaceCharacteristics(current, { typeLine: line, abilities: [...kept, ...intrinsicAbilities(line)] });
}

const INTRINSIC_CACHE = new Map<string, readonly Ability[]>();

/** Abilities an object has from its type line alone (CR 305.6, 310.12b). */
export function intrinsicAbilities(line: CardTypeLine | TypeLine): readonly Ability[] {
  const key = `${line.supertypes}|${line.types}|${line.subtypes.join(",")}`;
  let cached = INTRINSIC_CACHE.get(key);
  if (cached === undefined) {
    cached = [...intrinsicLandAbilities(line), ...intrinsicBattleAbilities(line)];
    INTRINSIC_CACHE.set(key, cached);
  }
  return cached;
}

function intrinsicLandAbilities(line: CardTypeLine | TypeLine): Ability[] {
  if ((line.types & CardType.LAND) === 0) return [];
  const out: Ability[] = [];
  for (const subtype of line.subtypes) {
    const color = BASIC_LAND_MANA.get(subtype);
    if (color === undefined) continue;
    out.push({
      $: "Ability",
      kind: ir("AbilityKind.ACTIVATED"),
      effects: [{ $: "Effect", kind: ir("EffectKind.ADD_MANA"), colors: colorLiteral(color), text: `Add ${subtype} mana` }],
      cost: { $: "Cost", components: [{ $: "CostComponent", kind: ir("CostKind.TAP_SELF"), text: "{T}" }] },
      is_mana_ability: true,
      text: `{T}: Add mana (${subtype})`,
      from_land_type: true,
    });
  }
  return out;
}

const COLOR_NAMES: ReadonlyMap<Color, string> = new Map([
  [Color.WHITE, "WHITE"],
  [Color.BLUE, "BLUE"],
  [Color.BLACK, "BLACK"],
  [Color.RED, "RED"],
  [Color.GREEN, "GREEN"],
]);

function colorLiteral(color: Color): never {
  return ir(`Color.${COLOR_NAMES.get(color) ?? "NONE"}`);
}

/** CR 310.12b: every Siege's exile-and-cast-transformed trigger. */
function intrinsicBattleAbilities(line: CardTypeLine | TypeLine): Ability[] {
  if ((line.types & CardType.BATTLE) === 0 || !line.subtypes.includes("Siege")) return [];
  return [
    {
      $: "Ability",
      kind: ir("AbilityKind.TRIGGERED"),
      trigger: {
        $: "TriggerCondition",
        event_kinds: { $set: [ir("EventKind.COUNTER_REMOVED")] },
        subject: { $: "ObjectFilter", source_only: true },
        counter_kind: "defense",
        intervening_if: {
          $: "Condition",
          kind: ir("ConditionKind.COUNTER_COUNT"),
          counter_type: "defense",
          constraint: { $: "NumericConstraint", comparison: ir("Comparison.LE"), value: { $: "Value", constant: 0 } },
          text: "no defense counters remain",
        },
        text: "when the last defense counter is removed from this permanent",
      },
      effects: [
        { $: "Effect", kind: ir("EffectKind.EXILE"), targets: { $: "ObjectFilter", source_only: true }, text: "exile it" },
        {
          $: "Effect",
          kind: ir("EffectKind.CAST_WITHOUT_PAYING"),
          targets: { $: "ObjectFilter", remembered: true },
          face_index: 1,
          text: "you may cast it transformed without paying its mana cost",
        },
      ],
      text: "When the last defense counter is removed from this permanent, exile it, then you may cast it transformed without paying its mana cost.",
    },
  ];
}

/**
 * A value in a continuous effect's context. Whose "it" is read - the object
 * being modified or the ability's source - follows `of_affected` and what
 * the value reads.
 */
function valueOf(game: Game, value: Value | undefined, ce: ContinuousEffect, obj: GameObject | null): number {
  if (value === undefined) return 0;
  // A plain constant needs no hooks (the commonest case).
  if (isConstant(value)) return value.constant ?? 0;
  const hooks = matchHooks();
  const [readsAffected, readsSource] = hooks.valueSubjects(value);
  const affected = flag(value.of_affected) || (readsAffected && !readsSource);
  const subject = affected && obj !== null ? obj.id : ce.source;
  // "Enchanted creature gets +1/+1 for each other creature you control": other than that creature.
  const asked = obj !== null && obj.id !== ce.source ? valueOtherThan(value, [obj.id]) : value;
  // "... that shares at least one creature type with it": the creature being modified (Coat of Arms).
  return hooks.evaluate(game, asked, { source: subject, controller: ce.controller, remembered: obj !== null ? [obj.id] : [] });
}

/**
 * Layer 2 (CR 613.1b): control, recomputed from the base controller every
 * time so an expired effect hands the permanent back.
 */
function applyControl(game: Game, state: Board, byId: Map<ObjectId, GameObject>): void {
  // CR 611.2b: an effect "for as long as you control [its source]" ends once
  // the source's controller (as layer 2 now has it) isn't the effect's, and
  // stays ended. Ending one can hand back what it took, so control is
  // worked out again until no such effect ends.
  for (;;) {
    controlPass(game, state, byId);
    let ended = false;
    for (const ce of game.continuousEffects) {
      if (ce.expired || kindOf(ce.effect as Effect) !== EK.GAIN_CONTROL || !list((ce.effect as Effect).keywords).includes("while-you-control-source")) continue;
      const source = game.objects.get(ce.source);
      if (source !== undefined && source.zone === Zone.BATTLEFIELD && source.controller === ce.controller) continue;
      ce.expired = true;
      ended = true;
    }
    if (endWhatIsNoLongerYours(game)) ended = true;
    if (!ended) return;
  }
}

function controlPass(game: Game, state: Board, byId: Map<ObjectId, GameObject>): void {
  const changes = new Map<ObjectId, [number, PlayerId]>();
  for (const ce of game.continuousEffects) {
    if (ce.expired || kindOf(ce.effect as Effect) !== EK.GAIN_CONTROL) continue;
    for (const [id, obj] of byId) {
      if (!affectsControl(game, ce, obj, state.get(id) as Characteristics)) continue;
      const existing = changes.get(id);
      if (existing === undefined || ce.timestamp > existing[0]) changes.set(id, [ce.timestamp, ce.controller]);
    }
  }
  for (const [id, obj] of byId) {
    const change = changes.get(id);
    let controller: PlayerId;
    if (change !== undefined) controller = change[1];
    else if (obj.zone === Zone.BATTLEFIELD) controller = obj.baseController;
    else continue;
    if (controller === NO_PLAYER || obj.controller === controller) continue;
    obj.controller = controller;
    // CR 302.6: a change of control restarts summoning sickness; CR 702.30a.
    obj.summoningSick = true;
    obj.newlyControlled = true;
  }
}

function affectsControl(game: Game, ce: ContinuousEffect, obj: GameObject, chars: Characteristics): boolean {
  const spec = (ce.effect as Effect).targets;
  if (spec === undefined || spec === null) return obj.id === ce.source;
  return matchHooks().matches(game, obj, spec, { source: ce.source, controller: ce.controller, override: chars });
}

const ENCHANT_CREATURE: Ability = {
  $: "Ability",
  kind: ir("AbilityKind.STATIC"),
  keyword: "Enchant",
  quality: { $: "ObjectFilter", types_all: ir("CardType.CREATURE") },
  text: "Enchant creature",
};

/** CR 702.103b: bestowed, it is an Aura with enchant creature, not a creature. */
function applyBestowed(state: Board, byId: Map<ObjectId, GameObject>): void {
  for (const [id, obj] of byId) {
    if (!obj.bestowed || (obj.zone !== Zone.STACK && obj.zone !== Zone.BATTLEFIELD)) continue;
    const chars = state.get(id) as Characteristics;
    state.set(id, replaceCharacteristics(chars, {
      typeLine: { supertypes: chars.typeLine.supertypes, types: CardType.ENCHANTMENT, subtypes: ["Aura"] },
      abilities: [...chars.abilities, ENCHANT_CREATURE],
    }));
  }
}

/** CR 702.176a: impending, it isn't a creature while it has a time counter on it. */
function applyImpending(state: Board, byId: Map<ObjectId, GameObject>): void {
  for (const [id, obj] of byId) {
    // F75: only if its impending cost was paid (CR 702.176a).
    if (obj.zone !== Zone.BATTLEFIELD || obj.alternativeCostPaid !== "Impending" || counterCount(obj, "time") === 0) continue;
    const chars = state.get(id) as Characteristics;
    if (!(chars.typeLine.types & CardType.CREATURE) || !chars.abilities.some((a) => a.keyword === "Impending")) continue;
    state.set(id, replaceCharacteristics(chars, { typeLine: { ...chars.typeLine, types: chars.typeLine.types & ~CardType.CREATURE } }));
  }
}

const PT_COUNTER = /^([+-]\d+)\/([+-]\d+)$/;

export const KEYWORD_COUNTERS: ReadonlySet<string> = new Set([
  "flying", "first strike", "double strike", "deathtouch", "decayed",
  "exalted", "haste", "hexproof", "indestructible", "lifelink",
  "menace", "reach", "shadow", "trample", "vigilance",
]);

/** Layer 6: a keyword counter grants its keyword (CR 613.1f, 122.1b). */
function applyKeywordCounters(obj: GameObject, current: Characteristics): Characteristics {
  if (obj.counters.size === 0) return current;
  const granted = [...obj.counters.entries()]
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .filter(([name, count]) => count > 0 && KEYWORD_COUNTERS.has(name.toLowerCase()))
    .map(([name]) => keywordAbility(name));
  return granted.length === 0 ? current : replaceCharacteristics(current, { abilities: [...current.abilities, ...granted] });
}

/** Layer 7d: every "+X/+Y" counter (CR 613.4c, 122.1a). */
function applyCounters(obj: GameObject, current: Characteristics): Characteristics {
  if (obj.counters.size === 0) return current;
  let power = 0;
  let toughness = 0;
  for (const [name, count] of obj.counters) {
    if (count <= 0) continue;
    const m = PT_COUNTER.exec(name);
    if (m) {
      power += Number.parseInt(m[1] as string, 10) * count;
      toughness += Number.parseInt(m[2] as string, 10) * count;
    }
  }
  if (power === 0 && toughness === 0) return current;
  return replaceCharacteristics(current, { power: (current.power ?? 0) + power, toughness: (current.toughness ?? 0) + toughness });
}

/**
 * Layer 7a: characteristic-defining abilities (CR 613.4a, 604.3). A "*" no
 * CDA defines settles at zero on the battlefield.
 */
function applyCda(game: Game, obj: GameObject, current: Characteristics): Characteristics {
  // A count that meets the object itself (a Tarmogoyf in a graveyard counts
  // the card types among cards there, itself included) reads it without
  // this ability's P/T: the count asks for types, zone and owner, never P/T,
  // so the inner read can stop here instead of recursing.
  if (CDA_IN_PROGRESS.has(obj.id)) return current;
  CDA_IN_PROGRESS.add(obj.id);
  try {
    return definedByCda(game, obj, current);
  } finally {
    CDA_IN_PROGRESS.delete(obj.id);
  }
}

const CDA_IN_PROGRESS = new Set<ObjectId>();

function definedByCda(game: Game, obj: GameObject, current: Characteristics): Characteristics {
  let chars = current;
  for (const ability of current.abilities) {
    if (!flag(ability.is_characteristic_defining)) continue;
    for (const effect of list(ability.effects)) {
      if (kindOf(effect) !== EK.SET_PT) continue;
      const evaluate = (v: Value | undefined): number =>
        v === undefined ? 0 : isConstant(v) ? (v.constant ?? 0) : matchHooks().evaluate(game, v, { source: obj.id, controller: obj.controller });
      chars = replaceCharacteristics(chars, {
        power: isUnchanged(effect.amount) ? chars.power : evaluate(effect.amount),
        toughness: isUnchanged(effect.amount2) ? chars.toughness : evaluate(effect.amount2),
      });
    }
  }
  if (obj.zone === Zone.BATTLEFIELD && isCreature(chars) && (chars.power === null || chars.toughness === null)) {
    chars = replaceCharacteristics(chars, { power: chars.power ?? 0, toughness: chars.toughness ?? 0 });
  }
  return chars;
}

/**
 * Printed characteristics of one face (split halves, MDFC faces).
 * KNOWN: the CR 718.3a prototype face is not built yet (see layers.ts), so a
 * prototyped cast is judged on the printed characteristics.
 */
export function faceCharacteristics(game: Game, obj: GameObject, faceIndex: number): Characteristics {
  const card = obj.card as CardDef | null;
  const face = card?.faces[faceIndex];
  if (card == null || face === undefined) return printedCharacteristics(game, obj);
  const abilities = game.abilityProvider.abilitiesFor(card, faceIndex);
  return fromFace(face, [...abilities, ...intrinsicAbilities(face.type_line)]);
}

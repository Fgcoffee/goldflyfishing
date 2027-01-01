/**
 * The state of one game. Ported from the state and basic queries of
 * mtgfish/rules/kernel/game.py; moving objects between zones, characteristics
 * and the event bus come with the core rules (they need replacements,
 * triggers and layers).
 *
 * Plain data with an explicit `cloneGame`: the AI's lookahead plays a move out
 * on a clone, and Python did that with a pickle round trip. The clone copies
 * the PRNG state, so planning never advances the real game's stream.
 *
 * Fields owned by modules not ported yet are typed loosely (`unknown[]`,
 * `Map<..., unknown>`); each is tightened when its module lands, and its
 * entry in `cloneGame` with it.
 */

import type { Ability } from "../ir";
import type { Characteristics } from "../rules/cr200_parts_of_a_card/characteristics";
import type { TurnObject } from "../rules/turn_objects";
import {
  clonePlayer,
  type Player,
} from "../rules/cr100_game_concepts/player";
import { Phase, Step, Zone } from "./enums";
import { cloneGameObject, newGameObject, ObjectKind, type GameObject } from "./gameobject";
import {
  allocateObjectId,
  allocateTimestamp,
  cloneIdAllocator,
  newIdAllocator,
  NO_OBJECT,
  NO_PLAYER,
  type IdAllocator,
  type ObjectId,
  type PlayerId,
} from "./ids";
import type { GameEvent } from "./events";
import { cloneGameLog, newGameLog, record, type GameLog } from "./log";
import { cloneRng, newRng, type Rng } from "./random";
import { STRICT, type Relaxations } from "./relaxations";

/** Where a card's abilities come from: the IR, keyed by card and face. */
export interface AbilityProvider {
  abilitiesFor(card: unknown, faceIndex: number): readonly Ability[];
  /** Bumped when the provider's answers change (tests rewriting a card). */
  readonly generation?: number;
}

/** A provider that knows no abilities: every card reads as blank. */
export const NO_ABILITIES: AbilityProvider = { abilitiesFor: () => [] };

/**
 * One active continuous effect (CR 611), ordered by timestamp within its
 * layer (CR 613.7). `effect` is the IR effect, or an engine-built one.
 */
export interface ContinuousEffect {
  effect: unknown;
  source: ObjectId;
  controller: PlayerId;
  timestamp: number;
  layer: number;
  duration: number;
  createdTurn: number;
  ability: Ability | null;
  fromStaticAbility: boolean;
  isCda: boolean;
  expired: boolean;
}

/** A rider on the next spell a player casts this turn (Mistrise Village): which spells, and what it gives. */
export interface SpellRider {
  player: PlayerId;
  /** "" any spell; else "instant or sorcery", "creature", "noncreature". */
  spells: string;
  /** "can't be countered", "improvise", "convoke" or "cascade". */
  rider: string;
  turn: number;
}

export interface Game {
  players: Player[];
  objects: Map<ObjectId, GameObject>;
  battlefield: ObjectId[];
  stack: ObjectId[];
  exile: ObjectId[];
  command: ObjectId[];
  ids: IdAllocator;
  rng: Rng;
  log: GameLog;
  abilityProvider: AbilityProvider;
  /** Rules the bench switched off; STRICT in every real run. */
  relaxations: Relaxations;
  turn: number;
  turnOrder: PlayerId[];
  activePlayer: PlayerId;
  priorityPlayer: PlayerId;
  phase: Phase;
  step: Step;
  continuousEffects: ContinuousEffect[];
  /** CR 701.30d: who won the last clash, or NO_PLAYER. */
  clashWinner: PlayerId;
  pendingTriggers: unknown[];
  delayedTriggers: unknown[];
  /** Bumped whenever characteristics may have changed; caches compare to it. */
  epoch: number;
  /** The whole-board layer computation, valid while `boardEpoch === epoch`. */
  boardCache: Map<ObjectId, Characteristics> | null;
  boardEpoch: number;
  /**
   * What changed since `boardCache` was computed: the objects named by typed
   * invalidations (`invalidateObjects`), or null once any untyped one
   * (`invalidateAllCharacteristics`) happened. rules/layers reads it for a
   * partial recompute (behind a switch).
   */
  boardDirty: Set<ObjectId> | null;
  /** rules/layers' facts about the cached board, for a partial recompute. */
  boardMeta: unknown;
  /** The board being computed right now, for reads made during it. */
  boardInProgress: Map<ObjectId, Characteristics> | null;
  gameOver: boolean;
  winners: PlayerId[];
  commanderOrigin: Map<ObjectId, ObjectId>;
  replacementEffects: unknown[];
  actionsTaken: number;
  runaway: string;
  /**
   * This turn's tally of events, for "if X happened this turn" (Python
   * `turn_history`). Keys: `turnHistoryKey(kind, player)` -> total amount
   * (at least 1 per event), and `turnHistoryCountKey(kind, player)` -> how
   * many events.
   */
  turnHistory: Map<string, number>;
  /** The tally of the turn before this one: "if no spells were cast last turn". */
  lastTurnHistory: ReadonlyMap<string, number>;
  /**
   * The objects this turn's events were about, as they were when it happened:
   * "two or more nonland permanents entered under your control this turn" is
   * still true after they leave (CR 608.2h). See rules/turn_objects.
   */
  turnObjects: readonly TurnObject[];
  lastTurnObjects: readonly TurnObject[];
  /**
   * What the board as last computed was read from besides the objects
   * themselves (`BoardRead` bits): a static ability applies at any given
   * moment (CR 611.3a), so when one of these changes the board is stale.
   */
  boardReads: number;
  /** The simulator's statistics callback, given every event. */
  observer: ((game: Game, event: GameEvent) => void) | null;
  eventBatch: number;
  departedInBatch: ObjectId[];
  departedBatch: number;
  resolvingSpell: ObjectId;
  triggeredOnceThisTurn: Set<string>;
  /** Modes chosen by abilities that ask for one that "hasn't been chosen", and "this turn" (rules `modes.ts`). */
  modesChosen: Set<string>;
  modesChosenThisTurn: Set<string>;
  standingPermissions: unknown[];
  standingRestrictions: unknown[];
  standingRequirements: unknown[];
  ruleOverrides: unknown[];
  /** CR 607: source id -> [object id, link id] it exiled or put somewhere. */
  exiledWith: Map<ObjectId, [ObjectId, number][]>;
  /** Characteristics of objects a cost consumed, as they last were (CR 608.2h). Immutable values. */
  costPaidLastKnown: Map<ObjectId, unknown>;
  /** CR 702.192a: resolutions by "controller|lower-cased name". */
  spellResolutions: Map<string, number>;
  /** CR 701.38: what each player voted for in the last vote: the words, or the ids of the objects. */
  lastVote: ReadonlyMap<PlayerId, readonly string[]>;
  combat: unknown;
  commandersAwaitingZoneChoice: ObjectId[];
  dayNight: boolean | null;
  spellsCastThisTurn: number;
  spellsCastLastTurn: number;
  endTurnRequested: boolean;
  skippedSteps: Set<Step>;
  extraTurns: PlayerId[];
  /** CR 500.8, 500.9: queued extra phases and steps; the latest goes first. */
  extraPhases: (Phase | ExtraPhase)[];
  extraSteps: Step[];
  /** CR 727: a restart was requested, and who goes first in the new game. */
  restartRequested: boolean;
  restartStartingPlayer: PlayerId | null;
  /** The decks the game was built from, for a restart (CR 727.2). */
  sourceDecks: unknown[];
  /** Loop-detection state (rules/loops), cleared each turn. */
  exhaustedLoopSteps: Set<string>;
  continuingLoopSteps: Set<string>;
  /** rules/loops' window over this priority window's steps (a `LoopWindow`), or null. */
  loopWindow: unknown;
  /** Each loop found this game, as "outcome: description" (Python `game.loops`). */
  loops: string[];
  /** Caches over the standing restrictions and permissions. */
  restrictionsCache: unknown[] | null;
  /**
   * Work done so far, in objects whose characteristics were computed. Shared
   * with every clone (the bot's lookahead), so it measures the whole game's
   * cost, deterministically. The priority loop stops a game past its budget.
   */
  readonly work: { units: number };
  restrictionsEpoch: number;
  permissionsCache: unknown[] | null;
  permissionsEpoch: number;
  controlledPlayers: Map<PlayerId, PlayerId>;
  preparedPermanents: Set<ObjectId>;
  /** "The next spell you cast this turn ..." riders waiting for that spell (rules/dummies.ts). */
  spellRiders: SpellRider[];
  classLevels: Map<ObjectId, number>;
  solvedPermanents: Set<ObjectId>;
  /** Who decides for each seat. Not game state: a clone shares them. */
  agents: Map<PlayerId, unknown>;
  lastLoopTurn: number;
  loopDraw: boolean;
  suppressTriggers: boolean;
  /** CR 603.8: state triggers whose condition is true and already triggered ("object|ability index"). */
  armedStateTriggers: Map<string, number>;
  /** The triggers module's index of watching abilities, valid while `triggerIndexKey` matches. */
  triggerIndex: unknown;
  triggerIndexKey: string;
}

export interface NewGameOptions {
  seed?: number;
  logEnabled?: boolean;
  abilityProvider?: AbilityProvider;
  relaxations?: Relaxations;
}

export function newGame(players: Player[], options: NewGameOptions = {}): Game {
  return {
    players,
    objects: new Map(),
    battlefield: [],
    stack: [],
    exile: [],
    command: [],
    ids: newIdAllocator(),
    rng: newRng(options.seed ?? 0),
    log: newGameLog(options.logEnabled ?? false),
    abilityProvider: options.abilityProvider ?? NO_ABILITIES,
    relaxations: options.relaxations ?? STRICT,
    turn: 0,
    turnOrder: players.map((p) => p.id),
    activePlayer: NO_PLAYER,
    priorityPlayer: NO_PLAYER,
    phase: Phase.BEGINNING,
    step: Step.UNTAP,
    continuousEffects: [],
    clashWinner: NO_PLAYER,
    pendingTriggers: [],
    delayedTriggers: [],
    epoch: 0,
    boardCache: null,
    boardEpoch: -1,
    boardDirty: null,
    boardMeta: null,
    boardInProgress: null,
    gameOver: false,
    winners: [],
    commanderOrigin: new Map(),
    replacementEffects: [],
    actionsTaken: 0,
    runaway: "",
    turnHistory: new Map(),
    lastTurnHistory: new Map(),
    turnObjects: [],
    lastTurnObjects: [],
    boardReads: 0,
    observer: null,
    eventBatch: 0,
    departedInBatch: [],
    departedBatch: -1,
    resolvingSpell: NO_OBJECT,
    triggeredOnceThisTurn: new Set(),
    modesChosen: new Set(),
    modesChosenThisTurn: new Set(),
    standingPermissions: [],
    standingRestrictions: [],
    standingRequirements: [],
    ruleOverrides: [],
    exiledWith: new Map(),
    costPaidLastKnown: new Map(),
    spellResolutions: new Map(),
    lastVote: new Map(),
    combat: null,
    commandersAwaitingZoneChoice: [],
    dayNight: null,
    spellsCastThisTurn: 0,
    spellsCastLastTurn: 0,
    endTurnRequested: false,
    skippedSteps: new Set(),
    extraTurns: [],
    extraPhases: [],
    extraSteps: [],
    restartRequested: false,
    restartStartingPlayer: null,
    sourceDecks: [],
    exhaustedLoopSteps: new Set(),
    continuingLoopSteps: new Set(),
    loopWindow: null,
    loops: [],
    restrictionsCache: null,
    work: { units: 0 },
    restrictionsEpoch: -1,
    permissionsCache: null,
    permissionsEpoch: -1,
    controlledPlayers: new Map(),
    preparedPermanents: new Set(),
    spellRiders: [],
    classLevels: new Map(),
    solvedPermanents: new Set(),
    agents: new Map(),
    lastLoopTurn: -1,
    loopDraw: false,
    suppressTriggers: false,
    armedStateTriggers: new Map(),
    triggerIndex: null,
    triggerIndexKey: "",
  };
}

function cloneRecords<T>(items: readonly T[]): T[] {
  return items.map((x) => (typeof x === "object" && x !== null ? { ...x } : x));
}

/**
 * A copy the lookahead can play out without touching this game. Every
 * mutable container is copied; immutable parts (cards, IR abilities,
 * characteristics snapshots) are shared. Agents and the ability provider are
 * shared on purpose: they are the players and the card data, not the board.
 */
/** A copy of a loop window (rules/loops `LoopWindow`), so a clone's steps don't land in the original's. */
function cloneLoopWindow(window: unknown): unknown {
  if (window === null || window === undefined) return null;
  const w = window as { history: string[]; runs: number[]; snapshots: Map<number, unknown[]> };
  return { history: w.history.slice(), runs: w.runs.slice(), snapshots: new Map([...w.snapshots].map(([k, v]) => [k, v.slice()])) };
}

export function cloneGame(game: Game): Game {
  const objects = new Map<ObjectId, GameObject>();
  for (const [id, obj] of game.objects) objects.set(id, cloneGameObject(obj));
  const exiledWith = new Map<ObjectId, [ObjectId, number][]>();
  for (const [id, links] of game.exiledWith) exiledWith.set(id, links.map(([o, l]) => [o, l]));
  return {
    ...game,
    players: game.players.map(clonePlayer),
    objects,
    battlefield: game.battlefield.slice(),
    stack: game.stack.slice(),
    exile: game.exile.slice(),
    command: game.command.slice(),
    ids: cloneIdAllocator(game.ids),
    rng: cloneRng(game.rng),
    log: cloneGameLog(game.log),
    boardCache: null,
    boardEpoch: -1,
    boardDirty: null,
    boardMeta: null,
    boardInProgress: null,
    turnOrder: game.turnOrder.slice(),
    continuousEffects: cloneRecords(game.continuousEffects),
    pendingTriggers: cloneRecords(game.pendingTriggers),
    delayedTriggers: cloneRecords(game.delayedTriggers),
    winners: game.winners.slice(),
    commanderOrigin: new Map(game.commanderOrigin),
    replacementEffects: cloneRecords(game.replacementEffects),
    turnHistory: new Map(game.turnHistory),
    departedInBatch: game.departedInBatch.slice(),
    triggeredOnceThisTurn: new Set(game.triggeredOnceThisTurn),
    modesChosen: new Set(game.modesChosen),
    modesChosenThisTurn: new Set(game.modesChosenThisTurn),
    armedStateTriggers: new Map(game.armedStateTriggers),
    triggerIndex: null,
    triggerIndexKey: "",
    standingPermissions: cloneRecords(game.standingPermissions),
    standingRestrictions: cloneRecords(game.standingRestrictions),
    standingRequirements: cloneRecords(game.standingRequirements),
    ruleOverrides: cloneRecords(game.ruleOverrides),
    exiledWith,
    costPaidLastKnown: new Map(game.costPaidLastKnown),
    spellResolutions: new Map(game.spellResolutions),
    lastVote: new Map(game.lastVote),
    combat: game.combat === null ? null : structuredClone(game.combat),
    commandersAwaitingZoneChoice: game.commandersAwaitingZoneChoice.slice(),
    skippedSteps: new Set(game.skippedSteps),
    extraTurns: game.extraTurns.slice(),
    extraPhases: game.extraPhases.slice(),
    extraSteps: game.extraSteps.slice(),
    sourceDecks: game.sourceDecks.slice(),
    exhaustedLoopSteps: new Set(game.exhaustedLoopSteps),
    loopWindow: cloneLoopWindow(game.loopWindow),
    loops: game.loops.slice(),
    continuingLoopSteps: new Set(game.continuingLoopSteps),
    restrictionsCache: null,
    restrictionsEpoch: -1,
    permissionsCache: null,
    permissionsEpoch: -1,
    controlledPlayers: new Map(game.controlledPlayers),
    preparedPermanents: new Set(game.preparedPermanents),
    spellRiders: game.spellRiders.map((r) => ({ ...r })),
    classLevels: new Map(game.classLevels),
    solvedPermanents: new Set(game.solvedPermanents),
  };
}

/** An extra phase with something said about it: when it comes, or what happens in it. */
export interface ExtraPhase {
  readonly phase: Phase;
  /** "After the second main phase this turn" (World at War): the nth main phase, or 0 for the current phase. */
  readonly afterMain: number;
  /** "At the beginning of that combat, ...": carried out as the phase begins. */
  readonly riders: readonly { readonly effects: readonly unknown[]; readonly source: ObjectId; readonly controller: PlayerId; readonly remembered: readonly ObjectId[] }[];
}

export const extraPhase = (e: Phase | ExtraPhase): ExtraPhase => (typeof e === "object" ? e : { phase: e, afterMain: 0, riders: [] });

/** How many combat phases have begun this turn. */
export const COMBAT_PHASES_KEY = "combat phases";
/** Set when `by` attacked `player` with a creature this turn: the player, not a planeswalker of theirs (CR 508.6). */
export const attackedPlayerKey = (by: PlayerId, player: PlayerId): string => `${by}|attacked|${player}`;

export function turnHistoryKey(kind: number, player: PlayerId): string {
  return `${kind}|${player}`;
}

/**
 * How many times this turn an object became the target of a spell or ability
 * controlled by `who` (a player, or "any" for anyone's): "becomes the target
 * of a spell or ability [you control] for the first time each turn" (CR
 * 603.2). Python `targeted_count_key`. A new object is a new id (CR 400.7).
 */
export function targetedCountKey(objectId: ObjectId, who: PlayerId | "any"): string {
  return `targeted|${objectId}|${who}`;
}

/**
 * How many cards a player had drawn this turn as their draw step began (CR
 * 504.1): "the first one they draw in each of their draw steps" is the one
 * that takes them one past it. Python `draw_step_start_key`.
 */
export function drawStepStartKey(player: PlayerId): string {
  return `drawstep|${player}|start`;
}

export function turnHistoryCountKey(kind: number, player: PlayerId): string {
  return `${kind}|${player}|count`;
}

/** That this object was dealt damage this turn (`kind`: combat damage or other). */
export function objectDamagedKey(kind: number, obj: ObjectId): string {
  return `${kind}|dealt to|${obj}`;
}

/** That this source dealt that object damage this turn. */
export function damagedByKey(source: ObjectId, obj: ObjectId): string {
  return `${source}|dealt damage to|${obj}`;
}

/** How much damage a player was dealt this turn (`kind`: combat damage or other), not their creatures. */
export function playerDamagedKey(kind: number, player: PlayerId): string {
  return `${kind}|${player}|to them`;
}

/** That this was done this turn with an ability of this object's ("if you haven't added mana with this ability this turn"). */
export function notedKey(what: string, source: ObjectId): string {
  return `noted|${what}|${source}`;
}

/** Write a log entry stamped with the game's current time. */
export function logRecord(
  game: Game,
  text: string,
  options: { kind?: string; player?: PlayerId } = {},
): void {
  record(game.log, game, text, options);
}

/** The changing state a board can be read from (`game.boardReads`). */
export const BoardRead = {
  /** Whether something is tapped: "as long as it's untapped". */
  TAPPED: 1,
  /** A life total: "as long as you have 30 or more life". */
  LIFE: 2,
  /** What happened this turn, the step, a player's designations and counters. */
  ANYTHING: 4,
  /** A static ability's condition, held or not: a change anywhere may turn it on. */
  CONDITION: 8,
} as const;

/** Note that the board being computed was read from this; other reads don't last. */
export function noteBoardRead(game: Game, what: number): void {
  if (game.boardInProgress !== null) game.boardReads |= what;
}

/** That state changed: the cached board is stale if it was read from it. */
export function boardStateChanged(game: Game, what: number): void {
  if ((game.boardReads & what) !== 0) invalidateAllCharacteristics(game);
}

/** Mark every cached characteristic stale. */
export function invalidateAllCharacteristics(game: Game): void {
  game.epoch += 1;
  game.boardDirty = null;
}

/**
 * A change confined to these objects' own state (a token created, an effect
 * aimed at them): the epoch moves as for any change, and the objects are
 * noted, so the layer system may recompute only them (rules/layers).
 */
export function invalidateObjects(game: Game, ids: Iterable<ObjectId>): void {
  game.epoch += 1;
  if (game.boardDirty !== null) for (const id of ids) game.boardDirty.add(id);
}

export function player(game: Game, playerId: PlayerId): Player {
  const p = game.players[playerId];
  if (p === undefined) throw new RangeError(`no player ${playerId}`);
  return p;
}

export function getObject(game: Game, id: ObjectId): GameObject | undefined {
  return game.objects.get(id);
}

export function livingPlayers(game: Game): Player[] {
  return game.players.filter((p) => !p.hasLost);
}

export function opponents(game: Game, playerId: PlayerId): PlayerId[] {
  return game.players.filter((p) => p.id !== playerId && !p.hasLost).map((p) => p.id);
}

/**
 * Living players in turn order from `start`. Players who left keep their seat
 * but are skipped, so the survivors' order never changes (CR 800.4).
 */
export function turnOrderFrom(game: Game, start: PlayerId): PlayerId[] {
  if (game.turnOrder.length === 0) return [];
  let offset = game.turnOrder.indexOf(start);
  if (offset < 0) offset = 0;
  const rotated = [...game.turnOrder.slice(offset), ...game.turnOrder.slice(0, offset)];
  return rotated.filter((p) => !player(game, p).hasLost);
}

/** Active player, then non-active players in turn order (CR 101.4). */
export function apnapOrder(game: Game): PlayerId[] {
  return turnOrderFrom(game, game.activePlayer);
}

export function nextPlayer(game: Game, after: PlayerId): PlayerId {
  const order = turnOrderFrom(game, after);
  return order.length > 1 ? (order[1] as PlayerId) : after;
}

/** CR 723.1: whether someone else is making this player's decisions. */
export function isControlled(game: Game, playerId: PlayerId): boolean {
  const controller = game.controlledPlayers.get(playerId);
  return controller !== undefined && controller !== playerId;
}

/**
 * Whoever decides for this player now. CR 723.5: a controlled player's
 * choices are made by their controller; only the decisions move (CR 723.3).
 */
export function agentFor(game: Game, playerId: PlayerId): unknown {
  const controller = game.controlledPlayers.get(playerId);
  if (controller !== undefined && controller !== playerId) return game.agents.get(controller);
  return game.agents.get(playerId);
}

export function controlPlayer(game: Game, controlled: PlayerId, controller: PlayerId): void {
  game.controlledPlayers.set(controlled, controller);
  logRecord(game, `${player(game, controller).name} controls ${player(game, controlled).name}`, {
    kind: "control-player",
    player: controller,
  });
}

export function releasePlayer(game: Game, controlled: PlayerId): void {
  if (game.controlledPlayers.delete(controlled)) {
    logRecord(game, `${player(game, controlled).name} is no longer controlled`, {
      kind: "control-player",
      player: controlled,
    });
  }
}

/** The list backing a zone. Shared zones ignore `owner`. */
export function zoneList(game: Game, zone: Zone, owner: PlayerId = NO_PLAYER): ObjectId[] {
  switch (zone) {
    case Zone.BATTLEFIELD:
      return game.battlefield;
    case Zone.STACK:
      return game.stack;
    case Zone.EXILE:
      return game.exile;
    case Zone.COMMAND:
      return game.command;
    case Zone.LIBRARY:
      return player(game, requireOwner(zone, owner)).library;
    case Zone.HAND:
      return player(game, requireOwner(zone, owner)).hand;
    case Zone.GRAVEYARD:
      return player(game, requireOwner(zone, owner)).graveyard;
    default:
      throw new RangeError(`no zone ${zone}`);
  }
}

function requireOwner(zone: Zone, owner: PlayerId): PlayerId {
  if (owner === NO_PLAYER) throw new RangeError(`zone ${zone} is player-owned; a player is required`);
  return owner;
}

export function objectsIn(game: Game, zone: Zone, owner: PlayerId = NO_PLAYER): GameObject[] {
  return zoneList(game, zone, owner).map((id) => game.objects.get(id) as GameObject);
}

/**
 * Every permanent, optionally only one controller's. Phased-out permanents
 * are treated as though they don't exist (CR 702.26a).
 */
export function permanents(game: Game, controller?: PlayerId): GameObject[] {
  const out: GameObject[] = [];
  for (const id of game.battlefield) {
    const obj = game.objects.get(id) as GameObject;
    if (obj.phasedOut) continue;
    if (controller === undefined || obj.controller === controller) out.push(obj);
  }
  return out;
}

/** Put a new object into a zone. */
export function createObject(
  game: Game,
  card: unknown,
  owner: PlayerId,
  zone: Zone,
  options: { kind?: number; faceIndex?: number; toTop?: boolean } = {},
): GameObject {
  const obj = newGameObject(allocateObjectId(game.ids), {
    kind: options.kind ?? ObjectKind.CARD,
    owner,
    controller: owner,
    baseController: owner,
    zone,
    card,
    faceIndex: options.faceIndex ?? 0,
    timestamp: allocateTimestamp(game.ids),
  });
  game.objects.set(obj.id, obj);
  const target = zoneList(game, zone, owner);
  if (options.toTop) target.unshift(obj.id);
  else target.push(obj.id);
  return obj;
}

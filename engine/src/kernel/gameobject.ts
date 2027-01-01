/**
 * One object in one zone. Ported from mtgfish/rules/kernel/gameobject.py.
 *
 * An object that moves zones becomes a new object (CR 400.7); the old one is
 * kept as a husk for last-known information, marked by `supersededBy`. Plain
 * data throughout, so a game clones by copying (`cloneGameObject`); the
 * characteristics cache is dropped on clone and rebuilt on demand.
 */

import type { Ability, Effect } from "../ir";
import type { Characteristics } from "../rules/cr200_parts_of_a_card/characteristics";
import { Zone } from "./enums";
import { NO_OBJECT, NO_PLAYER, type ObjectId, type PlayerId, type Timestamp } from "./ids";

export const ObjectKind = {
  CARD: 0,
  TOKEN: 1, // CR 111
  ABILITY: 2, // An ability on the stack (CR 113.7)
  EMBLEM: 3, // CR 114
  COPY: 4, // A copy of a spell (CR 707.10)
} as const;
export type ObjectKind = number;

/** The counter key meaning "counters of any kind". */
export const ANY_COUNTER = "*";

/** Some of the mana spent on a spell: `from` is what its source was, in the words cards ask about (`originOf`). */
export interface ManaPaid {
  readonly color: number;
  readonly amount: number;
  readonly from: string;
}

export interface GameObject {
  id: ObjectId;
  kind: ObjectKind;
  owner: PlayerId;
  controller: PlayerId;
  baseController: PlayerId;
  zone: Zone;
  /** The card behind it (shape owned by the card data); null for an ability. */
  card: unknown;
  faceIndex: number;
  costPaidObjects: ObjectId[];
  timestamp: Timestamp;
  tapped: boolean;
  flipped: boolean;
  faceDown: boolean;
  faceDownBy: string;
  phasedOut: boolean;
  damage: number;
  dealtDeathtouchDamage: boolean;
  /** Counter kind -> count. A Map, so iteration order is insertion order. */
  counters: Map<string, number>;
  attachedTo: ObjectId;
  /** CR 303.4b: the player this Aura enchants. */
  attachedPlayer: PlayerId;
  attachments: ObjectId[];
  /** What was attached to it as it left the battlefield (CR 608.2h): "if it was equipped". */
  hadAttached?: readonly ObjectId[];
  regenerationShields: number;
  goadedBy: Set<PlayerId>;
  /** Of those, the ones goading it "for the rest of the game". */
  goadedForGood: Set<PlayerId>;
  protector: PlayerId;
  phasingScheduled: boolean;
  attackedThisTurn: boolean;
  /** How many times it was declared as an attacker this turn (CR 508.1). */
  attacksThisTurn: number;
  /** CR 701.43: exerted this turn (Combat Celebrant asks). */
  exertedThisTurn: boolean;
  /** `game.eventBatch` as it last entered the battlefield: what entered with it (CR 614.12). */
  enteredBatch: number;
  /** "Doesn't untap during its controller's next untap step" (CR 502.3): skipped once, then cleared. */
  skipsNextUntap: boolean;
  blockedThisTurn: boolean;
  activationsThisTurn: Map<number, number>;
  activationsEver: Map<number, number>;
  previousId: ObjectId;
  supersededBy: ObjectId;
  summoningSick: boolean;
  arrivedSinceLastTurn: boolean;
  /** CR 702.30a: came under its controller's control since their last turn. */
  newlyControlled: boolean;
  enteredBattlefieldTurn: number;
  /** The turn it came to the zone it is in, and how if that is asked ("milled"): CR 400.7. */
  arrivedTurn: number;
  arrivedBy: string;
  /** For an ability on the stack: the ability. */
  ability: Ability | null;
  source: ObjectId;
  /** One tuple of chosen targets per targeting instruction. */
  targets: number[][];
  triggerEvent: unknown;
  wasCast: boolean;
  /** Who cast it (CR 601.2a), kept by the permanent it became. */
  castBy: PlayerId;
  chosenType: string;
  chosenColor: number;
  chosenName: string;
  /** The number chosen (CR 607.2d): "the chosen number"; none until one is. */
  chosenNumber: number | null;
  /** The anchor word chosen as it entered (CR 607.2m), "Khans"; or "odd" or "even". */
  chosenWord: string;
  chosenPlayer: PlayerId;
  castMode: number;
  playableFromHereBy: PlayerId;
  playableFace: number;
  playableFromTurn: number;
  chosenModes: number[];
  /**
   * CR 601.2d: the division announced as it was cast or put on the stack,
   * one group per targeting instruction, aligned with `targets` (each
   * target's share by position; empty for an instruction that divides nothing).
   */
  dividedAmounts: number[][];
  xValue: number;
  castWithoutPaying: boolean;
  /** Cast with "mana of any type can be spent" (CR 609.4b). */
  manaOfAnyType: boolean;
  /** "If a spell cast this way would be put into a graveyard, exile it instead" (CR 614.1a). */
  exiledInsteadOfGraveyard: boolean;
  /** "Exile that card instead of putting it into your graveyard as it resolves" (CR 608.2n): what does so, and what is done to the card then. */
  exiledAsItResolves: { by: ObjectId; controller: PlayerId; then: readonly Effect[] }[] | null;
  /** "Spells you cast this way cost {2} less" (CR 601.2f): what the permission it was cast with adds. */
  costsMore: number;
  /** "That creature enters with a finality counter on it", "... enters tapped" (CR 614.1c). */
  entersWithCounter: string;
  /** "When you next cast a creature spell this turn, that creature enters with two additional +1/+1 counters on it" (CR 614.1c). */
  entersWithMore: Array<[string, number]>;
  entersTapped: boolean;
  additionalCostsPaid: number[];
  alternativeCostPaid: string;
  /** The turn this card in a graveyard was discarded, or -1 (CR 702.187b). */
  discardedOnTurn: number;
  /** CR 702.104b: the opponent chosen for tribute put the counters on it as it entered. */
  tributePaid: boolean;
  bestowed: boolean;
  castFrom: Zone | null;
  /** A permanent: the zone it came onto the battlefield from. */
  enteredFrom: Zone | null;
  /** What held as it was cast, by what was asked ("if you controlled a Dragon as you cast this spell"); null until then. */
  asItWasCast: ReadonlyMap<string, boolean> | null;
  /** For an activated ability on the stack: which of its source's it is. */
  abilityIndex: number;
  alternativeCostOffered: unknown;
  prepareCopyOf: ObjectId;
  harnessed: boolean;
  /** CR 701.60a: until it leaves the battlefield or is no longer suspected. */
  suspected: boolean;
  saddledTurn: number;
  pairedWith: ObjectId;
  haunting: ObjectId;
  pairController: PlayerId;
  saddledBy: ObjectId[];
  renowned: boolean;
  entersTappedAndAttacking: boolean;
  entersAttackingLike: ObjectId[];
  manaSpent: number;
  manaSpentColors: number;
  /** The mana spent to cast it, by colour and by what made it (CR 601.2h, 106.3). */
  manaPaid: readonly ManaPaid[];
  /** The creatures that convoked it (CR 702.51c). */
  convokedBy: readonly ObjectId[];
  phyrexianPaidWithLife: number;
  isCommander: boolean;
  commandPile: string;
  lastKnownCharacteristics: Characteristics | null;
  /** Cache, valid while `characteristicsEpoch` equals the game's epoch. */
  cachedCharacteristics: Characteristics | null;
  characteristicsEpoch: number;
  /** Cache of the printed characteristics, valid while `printedKey` matches. */
  printed: Characteristics | null;
  printedKey: string;
}

export function newGameObject(id: ObjectId, fields: Partial<GameObject> = {}): GameObject {
  return {
    id,
    kind: ObjectKind.CARD,
    owner: NO_PLAYER,
    controller: NO_PLAYER,
    baseController: NO_PLAYER,
    zone: Zone.LIBRARY,
    card: null,
    faceIndex: 0,
    costPaidObjects: [],
    timestamp: 0,
    tapped: false,
    flipped: false,
    faceDown: false,
    faceDownBy: "",
    phasedOut: false,
    damage: 0,
    dealtDeathtouchDamage: false,
    counters: new Map(),
    attachedTo: NO_OBJECT,
    attachedPlayer: NO_PLAYER,
    attachments: [],
    regenerationShields: 0,
    goadedBy: new Set(),
    goadedForGood: new Set(),
    protector: NO_PLAYER,
    phasingScheduled: false,
    attackedThisTurn: false,
    attacksThisTurn: 0,
    exertedThisTurn: false,
    enteredBatch: -1,
    skipsNextUntap: false,
    blockedThisTurn: false,
    activationsThisTurn: new Map(),
    activationsEver: new Map(),
    previousId: NO_OBJECT,
    supersededBy: NO_OBJECT,
    summoningSick: true,
    arrivedSinceLastTurn: false,
    newlyControlled: true,
    enteredBattlefieldTurn: -1,
    arrivedTurn: -1,
    arrivedBy: "",
    ability: null,
    source: NO_OBJECT,
    targets: [],
    triggerEvent: null,
    wasCast: false,
    castBy: NO_PLAYER,
    chosenType: "",
    chosenColor: 0,
    chosenName: "",
    chosenWord: "",
    chosenNumber: null,
    chosenPlayer: NO_PLAYER,
    castMode: 0,
    playableFromHereBy: NO_PLAYER,
    playableFace: 0,
    playableFromTurn: 0,
    chosenModes: [],
    dividedAmounts: [],
    xValue: 0,
    castWithoutPaying: false,
    manaOfAnyType: false,
    exiledInsteadOfGraveyard: false,
    exiledAsItResolves: null,
    costsMore: 0,
    entersWithCounter: "",
    entersWithMore: [],
    entersTapped: false,
    additionalCostsPaid: [],
    alternativeCostPaid: "",
    discardedOnTurn: -1,
    tributePaid: false,
    bestowed: false,
    castFrom: null,
    enteredFrom: null,
    asItWasCast: null,
    abilityIndex: -1,
    alternativeCostOffered: null,
    prepareCopyOf: NO_OBJECT,
    harnessed: false,
    suspected: false,
    saddledTurn: 0,
    pairedWith: NO_OBJECT,
    haunting: NO_OBJECT,
    pairController: NO_PLAYER,
    saddledBy: [],
    renowned: false,
    entersTappedAndAttacking: false,
    entersAttackingLike: [],
    manaSpent: 0,
    manaSpentColors: 0,
    manaPaid: [],
    convokedBy: [],
    phyrexianPaidWithLife: 0,
    isCommander: false,
    commandPile: "",
    lastKnownCharacteristics: null,
    cachedCharacteristics: null,
    characteristicsEpoch: -1,
    printed: null,
    printedKey: "",
    ...fields,
  };
}

/**
 * A deep copy for a lookahead's shadow game. Immutable parts (the card, IR
 * abilities, characteristics snapshots, the trigger event) are shared; every
 * mutable container is copied. The cache is dropped.
 */
export function cloneGameObject(obj: GameObject): GameObject {
  return {
    ...obj,
    costPaidObjects: obj.costPaidObjects.slice(),
    counters: new Map(obj.counters),
    attachments: obj.attachments.slice(),
    goadedBy: new Set(obj.goadedBy),
    goadedForGood: new Set(obj.goadedForGood),
    activationsThisTurn: new Map(obj.activationsThisTurn),
    activationsEver: new Map(obj.activationsEver),
    targets: obj.targets.map((group) => group.slice()),
    chosenModes: obj.chosenModes.slice(),
    dividedAmounts: obj.dividedAmounts.map((group) => group.slice()),
    additionalCostsPaid: obj.additionalCostsPaid.slice(),
    saddledBy: obj.saddledBy.slice(),
    entersAttackingLike: obj.entersAttackingLike.slice(),
    cachedCharacteristics: null,
    characteristicsEpoch: -1,
    printed: null,
    printedKey: "",
  };
}

/** Still the current object, not a superseded husk. */
export function isLive(obj: GameObject): boolean {
  return obj.supersededBy === NO_OBJECT;
}

/**
 * The object an id now stands for (CR 400.7): follows `supersededBy` to the
 * newest object.
 *
 * A husk that ceased to exist points at itself: a token after CR 704.5d whose
 * own death trigger is still pending (sba.ts), or a completed dungeon
 * (dungeons.ts). Following that link would never end. Python's
 * `while obj.superseded_by` loops have the same hang (F65), so it yields
 * undefined: the object is gone, and no later instruction can find it. A
 * chain longer than the number of objects is a cycle and is treated the same.
 */
export function latestObject(objects: ReadonlyMap<ObjectId, GameObject>, id: ObjectId): GameObject | undefined {
  let obj = objects.get(id);
  for (let hops = 0; obj !== undefined && obj.supersededBy !== NO_OBJECT; hops += 1) {
    if (obj.supersededBy === obj.id || hops > objects.size) return undefined; // F65
    obj = objects.get(obj.supersededBy);
  }
  return obj;
}

/** CR 110.1: a permanent is an object on the battlefield. */
export function isPermanent(obj: GameObject): boolean {
  return isLive(obj) && obj.zone === Zone.BATTLEFIELD;
}

/** CR 112.1, 112.1a: a card or copy on the stack, not an ability. */
export function isSpell(obj: GameObject): boolean {
  return obj.zone === Zone.STACK && obj.kind !== ObjectKind.ABILITY;
}

export function isToken(obj: GameObject): boolean {
  return obj.kind === ObjectKind.TOKEN;
}

export function counterCount(obj: GameObject, kind: string): number {
  if (kind === ANY_COUNTER) {
    let total = 0;
    for (const n of obj.counters.values()) total += n;
    return total;
  }
  return obj.counters.get(kind) ?? 0;
}

/** Add counters, returning how many were added. */
export function addCounters(obj: GameObject, kind: string, amount: number): number {
  if (amount <= 0) return 0;
  obj.counters.set(kind, (obj.counters.get(kind) ?? 0) + amount);
  return amount;
}

/** Remove up to `amount` counters, returning how many came off. */
export function removeCounters(obj: GameObject, kind: string, amount: number): number {
  const have = obj.counters.get(kind) ?? 0;
  const taken = Math.min(have, Math.max(0, amount));
  if (taken > 0) {
    const remaining = have - taken;
    if (remaining > 0) obj.counters.set(kind, remaining);
    else obj.counters.delete(kind);
  }
  return taken;
}

export function enteredThisTurn(obj: GameObject, currentTurn: number): boolean {
  return obj.enteredBattlefieldTurn === currentTurn;
}

export function invalidateCharacteristics(obj: GameObject): void {
  obj.cachedCharacteristics = null;
  obj.characteristicsEpoch = -1;
}

/** "#12 Grizzly Bears (tapped) (1 +1/+1)", for the log. */
export function objectText(obj: GameObject, name: string): string {
  const bits = [`#${obj.id}`, name || "(object)"];
  if (obj.tapped) bits.push("(tapped)");
  if (obj.faceDown) bits.push("(face down)");
  if (obj.phasedOut) bits.push("(phased out)");
  if (obj.damage) bits.push(`(${obj.damage} damage)`);
  if (obj.counters.size > 0) {
    const parts = [...obj.counters.entries()]
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
      .map(([k, n]) => `${n} ${k}`);
    bits.push(`(${parts.join(", ")})`);
  }
  return bits.join(" ");
}

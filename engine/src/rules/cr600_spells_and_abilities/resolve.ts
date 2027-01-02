/**
 * Carrying out effects as a spell or ability resolves (CR 608). Ported from
 * mtgfish/rules/cr600_spells_and_abilities/resolve.py.
 *
 * Ported so far: the Resolution record, the dispatcher (`execute`), the
 * player and amount helpers, and the executors registered below (SEQUENCE,
 * ADD_MANA) with `resolveManaAbility`. PORT: the other executors, `_objects`
 * and the "it" bookkeeping of `_execute_one` are the "Resolving the stack"
 * item of ROADMAP "rules". As in Python, an effect kind with no executor is
 * logged as not executed and does nothing.
 */

import "../cr300_card_types/auras";
import { installReplacementHooks } from "./replacement_hooks";
import { complete, PlayerScopeValues } from "../../ir";
import { DEFAULTS } from "../../ir/defaults";
import type { Ability, Condition, Cost, CostComponent, Effect, NumericConstraint, ObjectFilter, PlayerFilter, Restriction, TokenSpec, TriggerCondition, Value } from "../../ir";
import {
  becomeChosenCharacteristics,
  newReplacementEffect,
  register as registerReplacementEffect,
  ReplacementKind,
  replacementFromEffect,
  entersWithAsACopy,
} from "./replacement";
import { allAtOnce, NEXT_TIME, SOURCE_OF_YOUR_CHOICE } from "./prevention";
import { asksForX, CONSUMING_COSTS, CostKind } from "../cr100_game_concepts/costs";
import { addPlayerCounters, playerCounterKinds, startEngines, type Player } from "../cr100_game_concepts/player";
import { CardType, Color, Duration, Layout, LossReason, Phase, Step, Supertype, Zone } from "../../kernel/enums";
import { becomeSolved, classLevel, flip, setClassLevel } from "../cr300_card_types/card_types";
import { venture } from "../cr300_card_types/dungeons";
import { sacrificeBlockersAtEndOfCombat, tempt } from "../cr700_additional_rules/ring";
import { openAttraction, rollToVisit } from "../cr700_additional_rules/attractions";
import { flipCoins, NO_COINS, type CoinChooser, type Coins } from "../cr700_additional_rules/coins";
import { action, ActionKind } from "../cr100_game_concepts/priority";
import { timesPaid, WARPED } from "../cr700_additional_rules/paid_costs";
import { holdVote, type Voter } from "../cr700_additional_rules/voting";
import { mostVoted, votersFor } from "../match/votes";
import { aboutThese, type DelayedTrigger, delayedTrigger, pendingTrigger } from "./triggers";
import { CastError } from "./cast_error";
import { castSpell, playLand } from "./casting";
import { aboutPlayer, candidatesFor, eachSeat, howItWasCast, targetedNodes, type Announcer } from "./targeting";
import { manifest, manifestDread, turnFaceDown, turnFaceUp } from "../cr700_additional_rules/face_down";
import { isStillPaired, pair } from "../cr700_additional_rules/soulbond";
import { randint, randrange, shuffle } from "../../kernel/random";
import { catalogCard, conjure, conjureDuplicate, conjuredName, PERPETUAL_KINDS, perpetually, seek } from "../cr700_additional_rules/digital_mechanics";
import { enterAttacking } from "../cr500_turn_structure/combat";
import { copyTokenCard, createEmblem, createTokens } from "../cr100_game_concepts/tokens";
import { registerOverride, Rule } from "../cr100_game_concepts/rule_overrides";
import { canBeSacrificed, canDiscard, canGetCounter, prohibited, registerStanding } from "../cr500_turn_structure/restrictions";
import { event, EventKind, looksBackInTime, playerNamedBy, type GameEvent } from "../../kernel/events";
import {
  agentFor,
  apnapOrder,
  controlPlayer,
  createObject,
  extraPhase,
  invalidateAllCharacteristics,
  invalidateObjects,
  livingPlayers,
  logRecord,
  opponents,
  permanents,
  player,
  releasePlayer,
  turnHistoryCountKey,
  turnOrderFrom,
  type Game,
  zoneList,
  notedKey,
  turnHistoryKey,
} from "../../kernel/game";
import { becomePrepared, becomeUnprepared } from "../cr700_additional_rules/preparation";
import { becomeDay, becomeNight, takeInitiative } from "../cr700_additional_rules/designations";
import { mayBeAttachedTo } from "../cr700_additional_rules/sba";
import { addCounters as putObjectCounters, counterCount, isLive, isPermanent, latestObject, ObjectKind, objectText, type GameObject } from "../../kernel/gameobject";
import { matchHooks } from "../../kernel/hooks";
import { allocateTimestamp, isPlayerTarget, NO_OBJECT, NO_PLAYER, playerTarget, targetPlayer, type ObjectId, type PlayerId } from "../../kernel/ids";
import { charsManaValue, hasKeyword, hasSubtype, hasSupertype, hasType, isCreature, isLand } from "../cr200_parts_of_a_card/characteristics";
import { withChoiceOf } from "../chosen_quality";
import { creatureTypesOf, type TypeLine } from "../cr200_parts_of_a_card/typeline";
import {
  addCounters,
  addPoison,
  attach,
  bounce,
  detach,
  removeCounters,
  dealDamage,
  destroy,
  discard,
  exile,
  draw,
  gainLife,
  loseLife,
  mill,
  playerLoses,
  playerWins,
  recordLink,
  removeFromCombat,
  shuffleLibrary,
  sacrifice,
  tap,
  untap,
} from "../cr100_game_concepts/actions";
import { endWhileSourcePersists } from "./durations";
import { moveObject, removeFromZone } from "../zones";
import { linkedObjects } from "../cr100_game_concepts/actions";
import { allTargeting, changeATarget, chooseNewTargets, copyPermanent, copySpell, MAY_CHOOSE_NEW_TARGETS, transform } from "../cr700_additional_rules/faces";
import { DO_THIS_ONCE, doneOnceKey } from "./about";
import { choosesAsItResolves, type ModeChooser } from "./modes";
import { canPayCost, payCost } from "./paying";
import { animationOf, quotedAnimationOf, COPY_THE_SPELL_CAST, ITS_SPELL_IS_SAFE, makeTokenCopies, manaProductionFactor, nextTimeShieldOf, proliferatingFactor, protectionColour, searchedCards, searchingForbidden, protectionGrant, protectionOther, resolveDummy, tagMana, withColourLimit } from "../dummies";
import { Act, registerStandingRequirement, requirement } from "../cr500_turn_structure/restrictions";
import { commanderColorIdentity } from "../cr903_commander/color_identity";
import { emit, eventsEmitted } from "../emit";
import { flag, ir, irEqual, list, num, str, strs } from "../ir_read";
import { countsOthers, otherThan, valueOtherThan } from "../match/excluding";
import { allShare, compare, differentNames } from "../match/matching";
import { originOf } from "../mana/origins";
import { lifeChangeProhibited } from "./cost_checks";
import { givePermission, mayPlayAnotherLand, priceFor } from "../play_permissions";
import { ManaSymbolKind, parseManaSymbol, fromIR } from "../mana/cost";
import { addMana, manaKind, manaKindKey, poolSnapshot, type ManaKind, type ManaRestriction } from "../mana/pool";
import { greatestPayable, readsX, withDieResult, withX, type XChooser } from "../cr100_game_concepts/x_value";
import { constantOf, dividesAmongTargets, dividesDamage, isTargeted, targetsAPlayer, targetsItsPlayer, walk } from "./effect_props";
import { characteristicsOf, copiableCharacteristics, EFFECT_LAYERS, faceCharacteristics, intrinsicAbilities, layerFor, printedCharacteristics } from "./layers";
import { attackers, leftAttacking, type Combat } from "../cr500_turn_structure/combat";

const EK = {
  SEQUENCE: ir("EffectKind.SEQUENCE") as number,
  MILL: ir("EffectKind.MILL") as number,
  CONDITIONAL: ir("EffectKind.CONDITIONAL") as number,
  DESTROY: ir("EffectKind.DESTROY") as number,
  RESTRICTION: ir("EffectKind.RESTRICTION") as number,
  ADD_MANA: ir("EffectKind.ADD_MANA") as number,
  DAMAGE: ir("EffectKind.DAMAGE") as number,
  LOSE_LIFE: ir("EffectKind.LOSE_LIFE") as number,
  GAIN_LIFE: ir("EffectKind.GAIN_LIFE") as number,
  FIGHT: ir("EffectKind.FIGHT") as number,
  SACRIFICE: ir("EffectKind.SACRIFICE") as number,
  REPEAT: ir("EffectKind.REPEAT") as number,
};
const PS = PlayerScopeValues as Record<string, number>;

/** What one resolution knows as it carries out its effects. */
export interface Resolution {
  game: Game;
  source: ObjectId;
  controller: PlayerId;
  /** How often this player had done each of `CAME_ABOUT` this turn as it began. */
  before: readonly number[];
  lostBefore: number;
  stackObject: GameObject | null;
  /** Targets chosen at announcement, one group per targeting node. */
  targets: readonly (readonly number[])[];
  /**
   * The illegal ones among them, as "slot:target", found once as the spell or
   * ability began to resolve (CR 608.2b); null when nothing was on the stack.
   */
  illegalTargets: ReadonlySet<string> | null;
  xValue: number;
  eventAmount: number;
  /** The same for each player, where each did it with their own ("each player discards any number of cards, then draws that many"); null where one number says it. */
  eachDid: ReadonlyMap<PlayerId, number> | null;
  /** What was last exiled, destroyed ...: "each card exiled this way", when something else was acted on since (CR 608.2c). */
  doneThisWay: Map<string, readonly ObjectId[]>;
  /** Which of the players last told or asked to do something did it: "for each opponent who does". */
  whoDid: ReadonlySet<PlayerId> | null;
  /** What the resolution last acted on: "it", "that creature" (CR 608.2c). */
  remembered: ObjectId[];
  /** The spells the last "copy it" copied: "return it", "exile the spell you cast" after it. */
  copied: ObjectId[];
  /** Of the pile, those revealed ("all land cards revealed this way"), or null when all were. */
  revealed: ObjectId[] | null;
  /** Every card revealed by this resolution so far, wherever from ("for each card revealed this way"). */
  shown: ObjectId[];
  /** The next targeting node's index into `targets`. */
  targetIndex: number;
  /** A mana ability's modes, with no stack object to carry them (CR 605.3b). */
  chosenModes: readonly number[];
  dieResults: readonly number[];
  /** How often this ability of this object has resolved this turn, this time included. */
  timesResolved: number;
  /** The process being carried out, if any (EffectKind.PROCESS): whether it is to be repeated, and how often it was. */
  process: { again: boolean; repeats: number } | null;
  /** What came of the last coins flipped (CR 705). */
  coins: Coins;
  /** The colour chosen for "add one mana of any color" (CR 106.1); NONE for the first. */
  manaColor: Color;
  /** The colours the payment planner chose for "two mana in any combination of colors", one for each mana; null when it chose none. */
  manaColors: readonly Color[] | null;
  thatPlayer: PlayerId;
  /** What this resolution has done so far, by event kind ("this way"). */
  thisWay: Map<number, number>;
  /** Whether the last "you may" was carried out (CR 608.2c-d). */
  didIt: boolean | null;
  /** What "it" was before a "you may" that wasn't: what an "if you don't" goes back to. */
  beforeTheMay: ObjectId[] | null;
  pile: ObjectId[];
  /** Cards were chosen from the pile, so what's left is "the rest" and "that card" isn't it. */
  pileDivided: boolean;
  /** The triggering event, with no stack object to carry it (CR 605.4a). */
  triggerEvent: GameEvent | null;
  chosenPlayers: PlayerId[];
  /** The group the last lasting effect settled on, and the words for it: a second part of it means the same ones (CR 611.2c, 613.6). */
  settledGroup: { filter: ObjectFilter; ids: ObjectId[] } | null;
  /** CR 701.19c: set while a "can't be regenerated" destroy runs. */
  unregenerable: boolean;
  /** The mana this resolution has added, per player ("this mana", rules/dummies.ts). */
  manaAdded: [PlayerId, ManaKind, number][];
  /** The permanents its damage was dealt to: "a creature dealt damage this way". */
  damaged: ObjectId[];
  /** How many of this turn's events had been noted as it began; those since are its doing. */
  turnObjectsBefore: number;
}

/** What "this way" asks whether you did at all: put a card into your hand, create a token, cast it, search. */
const CAME_ABOUT = [EventKind.PUT_INTO_HAND, EventKind.ENTERS_BATTLEFIELD, EventKind.TOKEN_CREATED, EventKind.CAST_SPELL, EventKind.SEARCHED_LIBRARY] as number[];
const soFar = (game: Game, kind: number, player: PlayerId): number => game.turnHistory.get(turnHistoryCountKey(kind, player)) ?? 0;

/** "If *you* lost life this way" (Mister Negative), however it came about; `values.ts` asks for it. */
const LOST_BY_YOU = -EventKind.LIFE_LOST;
const lifeLost = (game: Game, player: PlayerId): number => game.turnHistory.get(turnHistoryKey(EventKind.LIFE_LOST, player)) ?? 0;

/** The amounts "this way" can ask about by now (CR 608.2c): damage and life as they were tallied, the rest since this began. */
function amountsThisWay(resolution: Resolution): ReadonlyMap<number, number> {
  const since = CAME_ABOUT.map((kind, i) => [kind, soFar(resolution.game, kind, resolution.controller) - resolution.before[i]!] as const);
  return new Map([...resolution.thisWay, ...since, [LOST_BY_YOU, lifeLost(resolution.game, resolution.controller) - resolution.lostBefore]]);
}

export function newResolution(
  game: Game,
  source: ObjectId,
  controller: PlayerId,
  fields: Partial<Omit<Resolution, "game" | "source" | "controller">> = {},
): Resolution {
  return {
    game,
    source,
    controller,
    before: CAME_ABOUT.map((kind) => soFar(game, kind, controller)),
    lostBefore: lifeLost(game, controller),
    turnObjectsBefore: game.turnObjects.length,
    stackObject: null,
    targets: [],
    illegalTargets: null,
    xValue: 0,
    eventAmount: 0,
    eachDid: null,
    doneThisWay: new Map(),
    whoDid: null,
    remembered: [],
    copied: [],
    revealed: null,
    shown: [],
    targetIndex: 0,
    chosenModes: [],
    dieResults: [],
    timesResolved: 0,
    process: null,
    coins: NO_COINS,
    manaColor: Color.NONE,
    manaColors: null,
    thatPlayer: NO_PLAYER,
    thisWay: new Map(),
    didIt: null,
    beforeTheMay: null,
    pile: [],
    pileDivided: false,
    triggerEvent: null,
    chosenPlayers: [],
    settledGroup: null,
    unregenerable: false,
    manaAdded: [],
    damaged: [],
    ...fields,
  };
}

/** The targets chosen for this effect; advances the cursor (same_target reuses the last, CR 115.3). */
export function targetsFor(resolution: Resolution, effect: Effect): readonly number[] {
  if (!isTargeted(effect)) return [];
  if (flag(effect.same_target)) {
    const index = resolution.targetIndex - 1;
    return index >= 0 && index < resolution.targets.length ? resolution.targets[index]! : [];
  }
  if (resolution.targetIndex < resolution.targets.length) {
    const chosen = resolution.targets[resolution.targetIndex]!;
    resolution.targetIndex += 1;
    return chosen;
  }
  return [];
}

/** Those of an instruction's chosen targets it may still affect (CR 608.2b); for the slot just read. */
function legalOnes(resolution: Resolution, effect: Effect, chosen: readonly number[]): readonly number[] {
  const game = resolution.game;
  const slot = resolution.targetIndex - 1;
  return chosen.filter((id) => {
    if (isPlayerTarget(id)) return !player(game, targetPlayer(id)).hasLost && !resolution.illegalTargets?.has(`${slot}:${id}`);
    const obj = game.objects.get(id);
    if (obj === undefined) return false;
    // Asked once, as the resolution began: a target that an earlier instruction
    // of the same spell changed is still its target.
    if (resolution.illegalTargets !== null) return isLive(obj) && !resolution.illegalTargets.has(`${slot}:${id}`);
    const scope = { source: resolution.source, controller: resolution.controller, thatPlayer: boundPlayer(resolution) };
    return effect.targets == null || matchHooks().matches(game, obj, effect.targets, scope);
  });
}

// -- dispatch -------------------------------------------------------------------

export type Executor = (resolution: Resolution, effect: Effect) => void;
const EXECUTORS = new Map<number, Executor>();

/** Register the executor for an effect kind (resolve.py's EXECUTORS table). */
export function registerExecutor(kind: number, executor: Executor): void {
  EXECUTORS.set(kind, executor);
}

/** "Destroy target creature *and target land*": the same instruction, at the same time, on one more target (CR 115.3). */
const destroys = (effect: Effect): boolean =>
  num(effect.kind) === EK.DESTROY || (num(effect.kind) === EK.SEQUENCE && list(effect.children).length > 0 && list(effect.children).every(destroys));
const isOneMoreTarget = (effect: Effect | undefined): boolean => effect !== undefined && list(effect.keywords).includes("and target");
/** "Create a 1/1 Snake token *and a 2/2 Wolf token*": the same instruction, at the same time (CR 608.2c). */
const isOneMoreThing = (effect: Effect): boolean => list(effect.keywords).includes("at once");

/** Run effects in order (CR 608.2a); each is its own event batch (CR 608.2c, 603.2c). */
export function execute(resolution: Resolution, effects: readonly Effect[]): void {
  effects.forEach((effect, index) => {
    if (!isOneMoreTarget(effect) && !isOneMoreThing(effect)) resolution.game.eventBatch += 1;
    const madeToo = isOneMoreThing(effect) ? resolution.remembered.slice() : [];
    const following = effects[index + 1];
    const asked = following !== undefined && ASKS_WHETHER_DONE.has(num(following.kind)) && !ASKS_WHETHER_DONE.has(num(effect.kind));
    // What an earlier "may" came to says nothing about this one; a "may" or a
    // payment here records its own answer.
    if (asked) resolution.didIt = null;
    const before = eventsEmitted;
    const both = countsWhatWasActedOn(effect) && countsWhatWasActedOn(following) ? resolution.remembered : null;
    // "If you do, A. If you don't, B.": questions side by side are about the
    // same step, whatever A did.
    const again = following !== undefined && ASKS_WHETHER_DONE.has(num(following.kind)) && ASKS_WHETHER_DONE.has(num(effect.kind));
    const step = again ? { remembered: resolution.remembered, didIt: resolution.didIt } : null;
    if (step !== null) resolution.remembered = resolution.remembered.slice();
    // CR 701.19c: "Destroy all creatures. They can't be regenerated."
    if (destroys(effect) && forbidsRegeneratingThem(effects.slice(index + 1).filter((e) => !isOneMoreTarget(e)))) {
      resolution.unregenerable = true;
      try {
        executeOne(resolution, effect);
      } finally {
        resolution.unregenerable = false;
      }
    } else {
      executeOne(resolution, effect);
    }
    if (madeToo.length > 0) resolution.remembered = [...madeToo, ...resolution.remembered]; // "those tokens": all of them
    if (both !== null) resolution.remembered = both;
    if (step !== null) {
      resolution.remembered = step.remembered;
      resolution.didIt = step.didIt;
    }
    // "Sacrifice a creature. If you do, ..." (CR 608.2c).
    // "If a land card is milled this way": the cards milled, which "it" doesn't name.
    if (asked && num(effect.kind) === EK.MILL && !isAlways(following!.condition)) resolution.remembered = (resolution.pile ?? []).slice();
    if (asked && resolution.didIt === null) {
      if (ANNOUNCED_IF_DONE.has(num(effect.kind))) resolution.didIt = eventsEmitted !== before;
      // "If it's a land card, you may put it onto the battlefield. If you don't put the card onto the
      // battlefield, ...": no land card, no offer.
      else if (num(effect.kind) === EK.CONDITIONAL && eventsEmitted === before) resolution.didIt = false;
    }
  });
}

/** Instructions that ask whether the one before them was carried out. */
const ASKS_WHETHER_DONE: ReadonlySet<number> = new Set(
  ["IF_YOU_DO", "IF_YOU_DONT", "REFLEXIVE_TRIGGER"].map((name) => ir(`EffectKind.${name}`)),
);

/** Instructions announced as events whenever they do anything, so nothing announced is nothing done. */
const ANNOUNCED_IF_DONE: ReadonlySet<number> = new Set(
  ["SACRIFICE", "DISCARD", "EXILE", "RETURN_TO_HAND", "DESTROY", "PUT_ONTO_BATTLEFIELD", "TAP", "UNTAP", "MILL", "REMOVE_COUNTERS", "MOVE_COUNTERS", "CAST_WITHOUT_PAYING"].map(
    (name) => ir(`EffectKind.${name}`),
  ),
);

/**
 * Pass over the targets of instructions that aren't followed: they were
 * chosen with the rest (CR 601.2c), and what comes after has its own.
 */
function skipTargets(resolution: Resolution, effects: readonly Effect[]): void {
  const held = slotsHeld(resolution, effects);
  if (held === 0) return;
  resolution.targetIndex += held;
  // "If you win, target player discards two cards. Otherwise, that player discards a card" (Pulling Teeth).
  const players = (resolution.targets[resolution.targetIndex - 1] ?? []).filter(isPlayerTarget).map(targetPlayer);
  if (resolution.chosenPlayers.length === 0 && players.length > 0) resolution.chosenPlayers = players;
}

function slotsHeld(resolution: Resolution, effects: readonly Effect[]): number {
  const modes = resolution.stackObject?.chosenModes ?? [];
  return targetedNodes(effects, modes.length > 0 ? modes : null, announcerOf(resolution)).length;
}

const announcerOf = (resolution: Resolution): Announcer => ({
  game: resolution.game,
  controller: resolution.controller,
  source: resolution.game.objects.get(resolution.source),
});

/**
 * Instructions that may be carried out several times, or not at all ("unless
 * that player pays"), but whose targets were chosen once: each time acts on
 * the same ones, and what follows has its own.
 */
function onTheSameTargets(resolution: Resolution, effects: readonly Effect[], body: (again: () => void) => void): void {
  const at = resolution.targetIndex;
  body(() => {
    resolution.targetIndex = at;
    execute(resolution, effects);
  });
  resolution.targetIndex = at + slotsHeld(resolution, effects);
}

function forbidsRegeneratingThem(following: readonly Effect[]): boolean {
  return following.some(
    (effect, i) =>
      num(effect.kind) === EK.RESTRICTION &&
      list(effect.restrictions).some((r) => {
        const subject = r.subject ?? effect.targets;
        // "Destroy all creatures, then create two ... Creatures destroyed this way can't be regenerated" (Kirtar's Wrath).
        return num(r.act) === Act.BE_REGENERATED && subject != null && flag(subject.remembered) && (i === 0 || subject.this_way === "destroyed");
      }),
  );
}

/** Leaves whose amounts "this way" can refer back to. */
const TALLIED = new Set([EK.DAMAGE, EK.LOSE_LIFE, EK.GAIN_LIFE, EK.FIGHT]);
const TALLY_KINDS = [EventKind.LIFE_LOST, EventKind.LIFE_GAINED, EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT, EventKind.EXCESS_DAMAGE, EventKind.DAMAGED_PLAYER] as number[];

/** "If *the creature the opponent controls* is dealt excess damage this way" (The Last Agni Kai); `values.ts` asks for it. */
const EXCESS_TO_OPPONENTS = -EventKind.EXCESS_DAMAGE;

/** This turn's running totals of the amounts "this way" asks about (per-player keys only). */
function tallyEvents(resolution: Resolution): Map<number, number> {
  const totals = new Map([...TALLY_KINDS, EXCESS_TO_OPPONENTS].map((k) => [k, 0]));
  for (const [key, amount] of resolution.game.turnHistory) {
    const parts = key.split("|");
    if (parts.length !== 2) continue;
    const kind = Number(parts[0]);
    if (totals.has(kind)) totals.set(kind, totals.get(kind)! + amount);
    if (kind === EventKind.EXCESS_DAMAGE && Number(parts[1]) !== resolution.controller) totals.set(EXCESS_TO_OPPONENTS, totals.get(EXCESS_TO_OPPONENTS)! + amount);
  }
  return totals;
}

/**
 * "You may draw that many cards. Do this only once each turn." (CR 603.2h):
 * once its controller has taken it up, the ability doesn't trigger again that
 * turn (`collectTriggers`), and one that was already on the stack does nothing.
 */
function doOnceEachTurn(resolution: Resolution, effect: Effect): void {
  const ability = resolution.stackObject?.ability;
  const key = ability == null ? null : doneOnceKey(resolution.source, resolution.controller, ability);
  if (key !== null && resolution.game.turnHistory.has(key)) {
    resolution.didIt = false;
    skipTargets(resolution, [effect]);
    return;
  }
  const before = eventsEmitted;
  executeOne(resolution, { ...effect, keywords: list(effect.keywords).filter((word) => word !== DO_THIS_ONCE) });
  const taken = num(effect.kind) === ir("EffectKind.OPTIONAL") ? resolution.didIt === true : eventsEmitted !== before;
  if (taken && key !== null) resolution.game.turnHistory.set(key, 1);
}

/** Instructions whose objects a later "that many" can count. */
const ACTS_ON_OBJECTS: ReadonlySet<number> = new Set(
  [
    "SACRIFICE", "DISCARD", "EXILE", "DESTROY", "RETURN_TO_HAND", "PUT_ONTO_BATTLEFIELD", "TAP", "UNTAP",
    "MOVE_ZONE", "PUT_ON_LIBRARY", "SEARCH_LIBRARY",
  ].map((n) => ir(`EffectKind.${n}` as never) as number),
);
/** Instructions whose amount a later "that many" / "that much" can mean. */
const DOES_AN_AMOUNT: ReadonlySet<number> = new Set(
  ["DRAW", "MILL", "GAIN_LIFE", "LOSE_LIFE"].map((n) => ir(`EffectKind.${n}` as never) as number),
);
const EVENT_AMOUNT: number = ir("ValueKind.EVENT_AMOUNT");

function readsEventAmount(node: unknown): boolean {
  if (node === null || typeof node !== "object") return false;
  if (Array.isArray(node)) return node.some(readsEventAmount);
  const o = node as Record<string, unknown>;
  return (o.$ === "Value" && num(o.kind as never) === EVENT_AMOUNT) || Object.values(o).some(readsEventAmount);
}

/**
 * Whether how many an instruction acts on isn't settled by its words: "any
 * number of creatures", "all creatures you control", "up to two cards" - not
 * "it" or "a creature", which leave "that many" to the event (RMS Titanic).
 */
function actsOnHowMany(effect: Effect): boolean {
  const kind = num(effect.kind);
  const spec = effect.targets;
  if (!ACTS_ON_OBJECTS.has(kind)) return false;
  if (spec == null) return kind === ir("EffectKind.DISCARD") && constantOf(effect.amount ?? { $: "Value" }) === null && !readsEventAmount(effect.amount);
  if (flag(spec.remembered) || flag(spec.source_only) || flag(spec.trigger_source)) return false;
  if (flag(spec.up_to)) return true;
  if (spec.count != null) return constantOf(spec.count) !== 1;
  return kind !== ir("EffectKind.SEARCH_LIBRARY") && (!isTargeted(effect) || targetsItsPlayer(effect));
}

/**
 * One instruction, noting how many it acted on or how much it did: what the
 * next one's "that many" means (CR 608.2c). "Sacrifice any number of
 * permanents you control, then draw that many cards" (Pitiless Carnage).
 */
export function executeOne(resolution: Resolution, effect: Effect): void {
  if (list(effect.keywords).includes(DO_THIS_ONCE)) {
    doOnceEachTurn(resolution, effect);
    return;
  }
  if (actsOnHowMany(effect)) {
    const before = resolution.remembered;
    resolution.remembered = before.slice();
    const unchanged = resolution.remembered;
    executeAndTally(resolution, effect);
    const did = resolution.remembered !== unchanged;
    if (!did) resolution.remembered = before;
    resolution.eventAmount = did ? resolution.remembered.length : 0;
    resolution.eachDid = eachWithTheirOwn(effect) || severalPlayers(effect) ? howManyOfEach(resolution, effect, did ? resolution.remembered : []) : null;
    return;
  }
  if (DOES_AN_AMOUNT.has(num(effect.kind)) && constantOf(effect.amount ?? { $: "Value" }) === null && !readsEventAmount(effect.amount)) {
    const cursor = resolution.targetIndex;
    const who = playersOf(resolution, effect)[0] ?? resolution.controller;
    const amount = amountFor(resolution, effect, who, amountOf(resolution, effect));
    resolution.targetIndex = cursor;
    executeAndTally(resolution, effect);
    resolution.eventAmount = Math.max(0, amount);
    resolution.eachDid = null;
    return;
  }
  executeAndTally(resolution, effect);
}

/** "Each player", "any number of target players each". */
const severalPlayers = (effect: Effect): boolean =>
  effect.players != null && (num(effect.players.scope) === PS.EACH_PLAYER || num(effect.players.scope) === PS.EACH_OPPONENT || (effect.players.most ?? 1) !== 1);

/** How many of these were each player's: whoever controlled what was sacrificed, otherwise whose cards they are (CR 108.3). */
function howManyOfEach(resolution: Resolution, effect: Effect, ids: readonly ObjectId[]): ReadonlyMap<PlayerId, number> {
  const each = new Map<PlayerId, number>();
  for (const id of ids) {
    const obj = resolution.game.objects.get(id);
    if (obj === undefined) continue;
    const pid = num(effect.kind) === EK.SACRIFICE ? obj.controller : obj.owner;
    each.set(pid, (each.get(pid) ?? 0) + 1);
  }
  return each;
}

/** Instructions a later "this way" names by their verb. */
const WAYS: ReadonlyMap<number, string> = new Map([
  [ir("EffectKind.EXILE") as number, "exiled"],
  [EK.DESTROY, "destroyed"],
  [EK.SACRIFICE, "sacrificed"],
  [ir("EffectKind.RETURN_TO_HAND") as number, "returned"],
]);

/** "Each creature card *put into a graveyard this way*", and "each permanent ..." as it was on the battlefield. */
const BURIED = "put into a graveyard";
const BURIED_AS_IT_WAS = "put into a graveyard, as it was";

/** Whatever this resolution has put into graveyards, however it did: destroyed, milled, discarded (CR 608.2c). */
function buriedThisWay(resolution: Resolution, way: string): ObjectId[] {
  const { game } = resolution;
  const cards = game.turnObjects.slice(resolution.turnObjectsBefore).filter((past) => past.kind === EventKind.PUT_INTO_GRAVEYARD).map((past) => past.objectId);
  if (way === BURIED) return cards;
  return cards.map((id) => game.objects.get(id)?.previousId ?? NO_OBJECT).filter((id) => id !== NO_OBJECT);
}

/** Those a "... this way" is about: what that was done to, or paid with, else what was last acted on. */
function thoseThisWay(resolution: Resolution, way: string): readonly ObjectId[] {
  if (way === BURIED || way === BURIED_AS_IT_WAS) return buriedThisWay(resolution, way);
  const done = resolution.doneThisWay.get(way);
  if (done !== undefined) return done;
  const paid = way === "sacrificed" ? (resolution.stackObject?.costPaidObjects ?? []) : [];
  return paid.length > 0 ? paid : resolution.remembered;
}

/** What each player carries out whose doers are noted: what they did it with (the parser's `who_did._NOTED`). */
const DEED_OF: ReadonlyMap<number, EventKind> = new Map([
  [ir("EffectKind.DISCARD") as number, EventKind.DISCARDED],
  [ir("EffectKind.SACRIFICE") as number, EventKind.SACRIFICED],
  [ir("EffectKind.DRAW") as number, EventKind.DREW_CARD],
  [ir("EffectKind.SEARCH_LIBRARY") as number, EventKind.SEARCHED_LIBRARY],
]);
const EACH_OF_THEM: ReadonlySet<number> = new Set([PS.EACH_PLAYER, PS.EACH_OPPONENT] as number[]);

function executeAndTally(resolution: Resolution, effect: Effect): void {
  const way = WAYS.get(num(effect.kind));
  const before = resolution.remembered;
  const deed = effect.players != null && EACH_OF_THEM.has(num(effect.players.scope)) && str(effect.players.this_way) === "" ? DEED_OF.get(num(effect.kind)) : undefined;
  const asked = deed === undefined ? [] : playersOf(resolution, effect);
  const times = (pid: PlayerId): number => resolution.game.turnHistory.get(turnHistoryCountKey(deed!, pid)) ?? 0;
  const earlier = asked.map(times);
  tallied(resolution, effect);
  // "Each player sacrifices a creature. Each player *who can't* discards a card." (CR 608.2c)
  if (deed !== undefined) resolution.whoDid = new Set(asked.filter((pid, i) => times(pid) > earlier[i]!));
  if (way !== undefined && resolution.remembered !== before) resolution.doneThisWay.set(way, resolution.remembered.slice());
}

function tallied(resolution: Resolution, effect: Effect): void {
  if (!TALLIED.has(num(effect.kind))) {
    executeOneInner(resolution, effect);
    return;
  }
  const before = tallyEvents(resolution);
  executeOneInner(resolution, effect);
  for (const [kind, total] of tallyEvents(resolution)) {
    const was = before.get(kind)!;
    if (total > was) resolution.thisWay.set(kind, (resolution.thisWay.get(kind) ?? 0) + total - was);
  }
}

/**
 * "Target creature you control gets +2/+1. Each other creature you control
 * gets +1/+1" on an instant or sorcery: other than what the spell last acted
 * on (CR 608.2c), and other than the spell itself. A target's "another" was
 * settled as it was chosen (CR 115.3). So too where the permanent whose ability
 * it is couldn't be one of them: "this Equipment deals that much damage to each
 * other creature" (Kusari-Gama) is other than the one just dealt damage, and
 * "exile all other Nightmare tokens" (Abyssal Harvester) than the new one.
 */
function withOthers(resolution: Resolution, effect: Effect): Effect {
  if (resolution.remembered.length === 0) return effect;
  const spell = resolution.game.objects.get(resolution.source);
  if (spell === undefined) return effect;
  if ((characteristicsOf(resolution.game, spell).typeLine.types & INSTANT_OR_SORCERY) === 0) {
    const spec = effect.targets;
    if (spec == null || isTargeted(effect) || !flag(spec.other_than_source) || flag(spec.remembered)) return effect;
    const mightBeOne = matchHooks().matches(resolution.game, spell, { ...spec, other_than_source: false, count: null }, { source: spell.id, controller: resolution.controller, thatPlayer: boundPlayer(resolution), allowStale: true });
    return mightBeOne ? effect : { ...effect, targets: otherThan(spec, [spell.id, ...resolution.remembered]) };
  }
  const ids = [resolution.source, ...resolution.remembered];
  const bound = { ...effect };
  if (effect.targets != null && !isTargeted(effect)) bound.targets = otherThan(effect.targets, ids);
  if (list(effect.restrictions).length > 0) {
    bound.restrictions = list(effect.restrictions).map((r) => ({ ...r, subject: otherThan(r.subject, ids) })) as never;
  }
  if (effect.condition?.value != null) bound.condition = { ...effect.condition, value: valueOtherThan(effect.condition.value, ids) };
  return bound;
}
const INSTANT_OR_SORCERY = (ir("CardType.INSTANT") as number) | (ir("CardType.SORCERY") as number);

/**
 * "Creatures with power 2 or less get +2/+2 and gain trample": the second
 * part is about the creatures the first was, whatever they are now (CR
 * 611.2c, 613.6). Null when that group was empty.
 */
function aboutTheSameGroup(resolution: Resolution, effect: Effect): Effect | null {
  const spec = effect.targets;
  const lasting = CONTINUOUS_KINDS.has(num(effect.kind));
  if (spec == null || isTargeted(effect) || !lasting || !settlesItsSet(effect) || flag(spec.source_only) || flag(spec.remembered) || list(spec.specific).length > 0) {
    if (!lasting && num(effect.kind) !== ir("EffectKind.SEQUENCE")) resolution.settledGroup = null;
    return effect;
  }
  if (resolution.settledGroup === null || !irEqual(resolution.settledGroup.filter, spec)) {
    const cursor = resolution.targetIndex;
    resolution.settledGroup = { filter: spec, ids: objectsOf(resolution, withOthers(resolution, effect)).map((o) => o.id) };
    resolution.targetIndex = cursor;
    return effect;
  }
  const { ids } = resolution.settledGroup;
  return ids.length === 0 ? null : { ...effect, targets: { $: "ObjectFilter", specific: ids, zones: { $set: [] } } };
}

/** Whether a number is one only the resolution knows: what was paid, rolled, sacrificed so far. */
const KNOWN_ONLY_HERE: ReadonlySet<number> = new Set((["AMOUNT_THIS_WAY", "EVENT_AMOUNT", "DIE_ROLL_RESULT"] as const).map((k) => ir(`ValueKind.${k}`) as number));
const knownOnlyHere = (value: Value): boolean =>
  KNOWN_ONLY_HERE.has(num(value.kind)) || flag(value.filter?.remembered) || list(value.operands).some(knownOnlyHere);

/**
 * "Destroy each creature with mana value less than or equal to the amount of
 * {E} paid this way": a bound is asked of each object, which knows nothing of
 * this resolution, so it is worked out first.
 */
function withSettledNumbers(resolution: Resolution, effect: Effect): Effect {
  if (effect.targets == null || isTargeted(effect)) return effect;
  let settled: Record<string, unknown> | null = null;
  for (const [key, bound] of Object.entries(effect.targets)) {
    if (bound === null || typeof bound !== "object" || (bound as { $?: string }).$ !== "NumericConstraint") continue;
    const constraint = bound as NumericConstraint;
    if (constraint.value == null || !knownOnlyHere(constraint.value)) continue;
    settled ??= { ...effect.targets };
    settled[key] = { ...constraint, value: { $: "Value", constant: valueOf(resolution, constraint.value) } };
  }
  return settled === null ? effect : { ...effect, targets: settled as unknown as ObjectFilter };
}

/**
 * "Exile a permanent card from your graveyard at random, then create a token
 * that's a copy of that card": picked once, and with nothing to pick from,
 * "that card" is nothing (null: nothing is done).
 */
function settledAtRandom(resolution: Resolution, effect: Effect): Effect | null {
  if (!flag(effect.targets?.at_random) || num(effect.kind) === ir("EffectKind.DISCARD")) return effect;
  const picked = objectsOf(resolution, effect).map((obj) => obj.id);
  resolution.remembered = [];
  return picked.length === 0 ? null : { ...effect, targets: { $: "ObjectFilter", specific: picked, zones: effect.targets!.zones } };
}

function executeOneInner(resolution: Resolution, asWritten: Effect): void {
  const aimed = aboutTheSameGroup(resolution, asWritten);
  if (aimed === null) return;
  const effect = settledAtRandom(resolution, withSettledNumbers(resolution, withOthers(resolution, aimed)));
  if (effect === null) return;
  // effects.py: every continuous kind with no executor of its own registers a continuous effect.
  const executor = EXECUTORS.get(num(effect.kind)) ?? (CONTINUOUS_KINDS.has(num(effect.kind)) ? registerContinuous : undefined);
  if (executor === undefined) {
    // No executor: UNPARSED, or a kind not implemented. It does nothing, loudly.
    logRecord(resolution.game, `Effect not executed (${num(effect.kind)}): ${str(effect.text) || "effect"}`, {
      kind: "unimplemented",
      player: resolution.controller,
    });
    return;
  }
  const kind = num(effect.kind);
  if (
    REMEMBERING.has(kind) &&
    effect.targets != null &&
    !isPerPlayerSacrifice(effect) &&
    !(NAMING_ONLY.has(kind) && flag(effect.targets.source_only)) &&
    !(kind === EK.SACRIFICE && flag(effect.targets.source_only) && remembersTheEvents(resolution))
  ) {
    // Captured before it runs: what dies to it is what the next sentence means (CR 400.7).
    // Peeking must not spend the target cursor.
    const cursor = resolution.targetIndex;
    const actedOn = objectsOf(resolution, effect).map((o) => o.id);
    resolution.targetIndex = cursor;
    // CR 608.2b: an illegal chosen target is still what a following "it" names.
    const chosen = isTargeted(effect) ? targetsFor(resolution, effect) : null;
    const chosenObjects = chosen !== null && chosen.some((id) => id >= 0);
    // "Exile up to one target creature, then return it" with none chosen (CR 115.6), "exile all
    // Zombies, then return them" with none there: "it" is nothing, not what the trigger was about.
    const none = chosen !== null ? chosen.length === 0 && !targetsItsPlayer(effect) : kind === EXILE_KIND && actedOn.length === 0 && !flag(effect.targets.source_only) && !flag(effect.targets.remembered);
    resolution.targetIndex = cursor;
    if (none && !isOneMoreTarget(effect)) resolution.remembered = [];
    const earlier = resolution.remembered;
    executor(resolution, effect);
    // The card found, which the search itself notes: not the first thing anywhere of that description.
    if (kind === SEARCH_LIBRARY) return;
    if (flag(effect.targets.from_pile)) {
      if (isTheRest(effect) && resolution.pileDivided) {
        // "Exile one of them, then put the rest into their graveyard. You may cast that card ..." (Thief of Sanity)
        resolution.remembered = earlier;
        return;
      }
      if (!isTheRest(effect)) {
        resolution.pileDivided = true;
        if (actedOn.length === 0 && !chosenObjects) resolution.remembered = [];
      }
    }
    // "Create a token that's a copy of target creature. Sacrifice it ...": the token, not what was copied.
    if (kind === CREATE_TOKEN && resolution.remembered !== earlier) return;
    if (actedOn.length > 0 || chosenObjects) resolution.remembered = isOneMoreTarget(effect) ? [...earlier, ...actedOn] : actedOn;
    return;
  }
  executor(resolution, effect);
}

/** "The rest": all that's left of the pile, with nothing said of which. */
const isTheRest = (effect: Effect): boolean => irEqual(complete(effect.targets), THE_REST);
const THE_REST = complete({ $: "ObjectFilter", from_pile: true });

const CREATE_TOKEN: number = ir("EffectKind.CREATE_TOKEN");
const EXILE_KIND: number = ir("EffectKind.EXILE");
const SEARCH_LIBRARY: number = ir("EffectKind.SEARCH_LIBRARY");
/** Kinds whose subject a following sentence can call "it". */
const REMEMBERING: ReadonlySet<number> = new Set(
  [
    "DESTROY", "EXILE", "SACRIFICE", "TAP", "UNTAP", "BLOCKS_SOURCE_IF_ABLE", "RETURN_TO_HAND", "REMOVE_FROM_COMBAT",
    "PUT_ONTO_BATTLEFIELD", "CREATE_TOKEN", "ADD_COUNTERS", "GAIN_CONTROL", "COPY_PERMANENT",
    "SEARCH_LIBRARY", "DAMAGE", "MOVE_ZONE", "PUT_ON_LIBRARY", "COUNTER_SPELL", "REGENERATE",
    "DOUBLE_COUNTERS", "CHANGE_TARGETS", "MODIFY_PT", "GRANT_ABILITY", "DESIGNATE", "RESTRICTION", "GOAD",
    "ADD_TYPE", "SET_TYPE", "SET_COLOR", "SET_PT", "REMOVE_ABILITIES", // "Target land becomes a 3/3 creature. Untap it."
    "SUSPECT",
    "NOTHING", // "Choose target creature.": named, with nothing done to it
  ].map((n) => ir(`EffectKind.${n}` as never) as number),
);
/** Remembering kinds that only describe; about the source itself they leave "that spell" alone. */
const NAMING_ONLY: ReadonlySet<number> = new Set(
  ["MODIFY_PT", "GRANT_ABILITY", "RESTRICTION", "ADD_TYPE", "SET_TYPE", "SET_COLOR", "SET_PT", "REMOVE_ABILITIES"].map((n) => ir(`EffectKind.${n}` as never) as number),
);

/**
 * "When a nonblack creature enters, sacrifice this enchantment. If you do,
 * destroy that creature." (Grave Peril, Lunar Force, Angelic Renewal): the
 * trigger is about another object, and its own sacrifice isn't "that creature".
 */
function remembersTheEvents(resolution: Resolution): boolean {
  const about = triggerEventOf(resolution)?.objectId ?? NO_OBJECT;
  return about !== NO_OBJECT && about !== resolution.source && resolution.remembered.length > 0 && !resolution.remembered.includes(resolution.source);
}

/** "Each opponent sacrifices a creature": named players choosing from their own. */
export function isPerPlayerSacrifice(effect: Effect): boolean {
  const spec = effect.targets;
  return (
    num(effect.kind) === EK.SACRIFICE &&
    effect.players != null &&
    (!isTargeted(effect) || targetsItsPlayer(effect)) &&
    spec != null &&
    !flag(spec.source_only) &&
    list(spec.specific).length === 0 &&
    !flag(spec.remembered)
  );
}

// -- selecting what an effect applies to ------------------------------------------------

/**
 * "You may sacrifice an artifact. If you do, copy *that spell*" (Mica): the spell among what
 * was acted on, or else the one the ability triggered on, not the artifact. A copy of a card
 * is where that card is until it's cast (CR 707.12).
 */
function thatSpell(resolution: Resolution, found: readonly GameObject[]): GameObject[] {
  const spells = found.filter((obj) => obj.zone === Zone.STACK || obj.kind === ObjectKind.COPY);
  const e = spells.length > 0 ? null : triggerEventOf(resolution);
  const spell = e === null ? undefined : resolution.game.objects.get(e.objectId);
  return spell !== undefined && spell.zone === Zone.STACK && isLive(spell) ? [spell] : spells;
}

/**
 * The objects an effect acts on (resolve.py `_objects`): targets re-checked
 * (an illegal one is skipped, CR 608.2b), "it" (CR 608.2), the trigger's
 * source, a targeted player's things, the source, or a fresh match.
 */
export function objectsOf(resolution: Resolution, effect: Effect, chosen: readonly number[] | null = null): GameObject[] {
  const game = resolution.game;
  const spec = effect.targets;
  const scope = { source: resolution.source, controller: resolution.controller, thatPlayer: boundPlayer(resolution), remembered: resolution.remembered };
  if (spec?.and_all != null && !isTargeted(effect)) {
    // "Exile enchanted creature and all Auras attached to it."
    const first = objectsOf(resolution, { ...effect, targets: { ...spec, and_all: null } }, chosen);
    return first.length > 0 ? [...first, ...andAllOthers(resolution, spec.and_all, first)] : first;
  }
  if (spec != null && flag(spec.from_pile)) return fromPile(resolution, effect);
  if (spec != null && flag(spec.remembered) && str(spec.this_way) !== "") return amongThoseThisWay(resolution, effect);
  if (spec != null && flag(spec.remembered)) {
    const found: GameObject[] = [];
    for (const id of list(effect.keywords).includes(THE_COPIED_SPELL) ? resolution.copied : resolution.remembered) {
      // CR 400.7: follow the object to what it became.
      const obj = latestObject(game.objects, id);
      if (obj !== undefined) found.push(obj);
    }
    // "The exiled card" is the one this ability exiled, or else the one this source's
    // linked ability did (CR 607.2a) - not the tokens Rabble Rousing just made.
    const zones = list((spec.zones as { $set?: number[] } | undefined)?.$set ?? []);
    if (zones.length === 1 && zones[0] === Zone.STACK) return thatSpell(resolution, found);
    if (zones.length !== 1 || zones[0] !== Zone.EXILE) return found;
    const inExile = found.filter((obj) => obj.zone === Zone.EXILE);
    if (inExile.length > 0 || found.some((obj) => obj.zone === Zone.COMMAND)) return inExile;
    return linkedObjects(game, resolution.source);
  }
  if (spec != null && flag(spec.trigger_source)) {
    // "Counter that spell or ability" (CR 702.21a), while it is still where the filter says.
    const e = triggerEventOf(resolution);
    const obj = e !== null ? game.objects.get(e.source) : undefined;
    if (obj === undefined || !isLive(obj)) return [];
    const zones = list((spec.zones as { $set?: number[] } | undefined)?.$set ?? [Zone.BATTLEFIELD]);
    return zones.length === 0 || zones.includes(obj.zone) ? [obj] : [];
  }
  if (targetsItsPlayer(effect)) {
    // "Exile target player's graveyard": the player is the target; their things are found now.
    let players: Set<PlayerId>;
    if (chosen === null) {
      players = new Set(playersOf(resolution, effect));
    } else {
      players = new Set(targetedPlayers(legalOnes(resolution, effect, chosen)));
      resolution.chosenPlayers = [...players];
    }
    // "All creatures target opponent controls": "that player" is known only now.
    return matchHooks()
      .find(game, spec!, { ...scope, thatPlayer: boundPlayer(resolution) })
      .filter((obj) => players.has(obj.zone === Zone.BATTLEFIELD ? obj.controller : obj.owner));
  }
  if (isTargeted(effect)) {
    const picked = chosen ?? targetsFor(resolution, effect);
    const legal = legalOnes(resolution, effect, picked);
    for (const id of picked) {
      if (!isPlayerTarget(id) && !legal.includes(id)) logRecord(game, `Target #${id} is no longer legal`, { kind: "fizzle" }); // CR 608.2b
    }
    const chosenObjects = legal.filter((id) => !isPlayerTarget(id)).map((id) => game.objects.get(id)!);
    return spec?.and_all != null && chosenObjects.length > 0 ? [...chosenObjects, ...andAllOthers(resolution, spec.and_all, chosenObjects)] : chosenObjects;
  }
  if (spec == null) {
    const obj = game.objects.get(resolution.source);
    return obj !== undefined ? [obj] : [];
  }
  if (eachWithTheirOwn(effect)) {
    // "Each player puts a creature card from their graveyard onto the
    // battlefield": each chooses among their own (CR 101.4), and then it all happens.
    const { controller } = resolution;
    const all: GameObject[] = [];
    for (const pid of playersOf(resolution, effect)) {
      resolution.controller = pid;
      try {
        all.push(...narrowedToCount(resolution, effect, matchHooks().find(game, spec, { ...scope, controller: pid })));
      } finally {
        resolution.controller = controller;
      }
    }
    return all;
  }
  let matching = matchHooks().find(game, spec, scope);
  if (matching.length === 0 && flag(spec.source_only) && MOVES_THE_CARD.has(num(effect.kind))) {
    const card = whatTheSourceBecame(resolution);
    return card === undefined ? [] : [card];
  }
  if (playersSayWhose(effect)) {
    // "Exile each opponent's graveyard" (CR 108.3, 110.2).
    const theirs = new Set(playersOf(resolution, effect));
    matching = matching.filter((obj) => theirs.has(obj.zone === Zone.BATTLEFIELD ? obj.controller : obj.owner));
  }
  return narrowedToCount(resolution, effect, matching);
}

/**
 * "... and all other creatures with the same name as that creature": what the
 * target takes with it, as part of the same event. "That player controls" is
 * the target's controller.
 */
function andAllOthers(resolution: Resolution, others: ObjectFilter, chosen: readonly GameObject[]): GameObject[] {
  const ids = chosen.map((o) => o.id);
  return matchHooks()
    .find(resolution.game, others, { source: resolution.source, controller: resolution.controller, thatPlayer: chosen[0]!.controller, remembered: ids })
    .filter((obj) => !ids.includes(obj.id));
}

/** Instructions that move a card, which "this card" can follow out of the battlefield. */
const MOVES_THE_CARD: ReadonlySet<number> = new Set(
  (["RETURN_TO_HAND", "EXILE", "MOVE_ZONE", "PUT_ONTO_BATTLEFIELD", "PUT_ON_LIBRARY", "TRANSFORM"] as const).map((k) => num(ir(`EffectKind.${k}`))),
);

/**
 * "When this creature dies, return this card to your hand" (CR 400.7e): an
 * ability that triggered on its source leaving can find the card in the
 * public zone it went to - unless it has moved again since, other than by
 * this same resolution (CR 400.7j).
 */
function whatTheSourceBecame(resolution: Resolution): GameObject | undefined {
  const game = resolution.game;
  // "Exile this, then return it to the battlefield" (CR 400.7j): the card this
  // same resolution moved, or the one the resolution that set this up did (CR 603.7c).
  const moved = latestObject(game.objects, resolution.source);
  if (moved !== undefined && moved.id !== resolution.source && isLive(moved)) {
    const movedItself = moved.previousId === resolution.source && [...resolution.doneThisWay.values()].some((ids) => ids.includes(resolution.source));
    if (movedItself || resolution.remembered.includes(moved.id)) return moved;
  }
  const e = triggerEventOf(resolution);
  if (e === null || !looksBackInTime(e)) return undefined;
  if (e.data[0] !== resolution.source) {
    // "When enchanted creature dies, return this card to its owner's hand" (CR 400.7f):
    // the Aura went to the graveyard with it, or as a state-based action after it.
    const left = game.objects.get(e.data[0] as ObjectId);
    const wasOnIt = left !== undefined && (left.hadAttached?.includes(resolution.source) === true || game.objects.get(resolution.source)?.attachedTo === left.id);
    return wasOnIt && moved?.previousId === resolution.source && moved.zone === Zone.GRAVEYARD && isLive(moved) ? moved : undefined;
  }
  const card = latestObject(game.objects, e.objectId as ObjectId);
  if (card === undefined || !isLive(card) || card.zone === Zone.HAND || card.zone === Zone.LIBRARY) return undefined;
  return card.id === e.objectId || resolution.remembered.includes(card.id) || resolution.remembered.includes(e.objectId) ? card : undefined;
}

/** An instruction other players carry out on cards of their own ("from their hand", read as `owner` you). */
function eachWithTheirOwn(effect: Effect): boolean {
  const scope = effect.players == null ? PS.YOU : num(effect.players.scope);
  return scope !== PS.YOU && effect.targets != null && num(effect.targets.owner) === CR_YOU;
}

const WHOSE_KINDS: ReadonlySet<number> = new Set(
  ["EXILE", "REVEAL", "MOVE_ZONE", "PUT_ON_LIBRARY"].map((n) => ir(`EffectKind.${n}` as never) as number),
);

function playersSayWhose(effect: Effect): boolean {
  const scope = effect.players == null ? null : num(effect.players.scope);
  return WHOSE_KINDS.has(num(effect.kind)) && (scope === PS.EACH_OPPONENT || scope === PS.OPPONENT);
}

/** The cards of the pile a filter picks out ("from among them", "the rest"); zones ignored. */
function fromPile(resolution: Resolution, effect: Effect): GameObject[] {
  // "All land cards revealed this way", where some of the cards looked at were.
  const revealed = str(effect.targets!.this_way) === "revealed" ? resolution.revealed : null;
  return described(resolution, effect, revealed ?? resolution.pile);
}

/**
 * "A creature card milled this way", "all permanent cards exiled this way":
 * those of the description, and as many as it says, among what this
 * resolution did it to (CR 608.2c, 608.2d).
 */
function amongThoseThisWay(resolution: Resolution, effect: Effect): GameObject[] {
  if (saysMilled(effect.targets)) return described(resolution, effect, resolution.pile);
  if (str(effect.targets?.this_way) === "dealt damage") return described(resolution, effect, [...new Set(resolution.damaged)]);
  const now = thoseThisWay(resolution, str(effect.targets?.this_way)).map((id) => latestObject(resolution.game.objects, id)?.id ?? id);
  return described(resolution, effect, now);
}

/** Those of these objects that the effect's filter describes, wherever they are. */
function described(resolution: Resolution, effect: Effect, ids: readonly ObjectId[]): GameObject[] {
  const game = resolution.game;
  const loose = { ...effect.targets!, from_pile: false, remembered: false, count: null, up_to: false };
  const candidates: GameObject[] = [];
  for (const id of ids) {
    const obj = game.objects.get(id);
    if (obj === undefined || !isLive(obj)) continue;
    const spec = { ...loose, zones: { $set: [obj.zone] } };
    if (matchHooks().matches(game, obj, spec, { source: resolution.source, controller: resolution.controller, thatPlayer: boundPlayer(resolution) })) candidates.push(obj);
  }
  return narrowedToCount(resolution, effect, candidates);
}

/** What agents may implement to choose objects for an untargeted count (CR 608.2d). */
export interface ObjectChooser {
  chooseObjects?(game: Game, player: PlayerId, effect: Effect, candidates: GameObject[], count: number): readonly GameObject[] | null;
}

/** An untargeted effect that names a number affects that many, chosen by its controller. */
function narrowedToCount(resolution: Resolution, effect: Effect, matching: GameObject[]): GameObject[] {
  const { game, controller } = resolution;
  const spec = effect.targets;
  const upTo = flag(spec?.up_to);
  if (spec != null && spec.count == null && upTo && matching.length > 0) return anyNumberOf(game, controller, effect, matching);
  if (spec == null || spec.count == null || matching.length === 0) return matching;
  const wanted = valueOf(resolution, spec.count);
  if (wanted <= 0) return upTo ? [] : matching; // CR 107.1b
  const most = Math.min(wanted, matching.length);
  if (most === matching.length && !upTo) return matching;
  if (flag(spec.at_random)) return atRandom(game, matching, most);
  const picked = (agentFor(game, controller) as ObjectChooser | null)?.chooseObjects?.(game, controller, effect, [...matching], most) ?? null;
  const kept = picked === null ? [] : matching.filter((o) => picked.includes(o)).slice(0, most);
  return kept.length === most || (upTo && picked !== null) ? kept : matching.slice(0, most);
}

/** "A creature card at random from your graveyard": nobody chooses which. */
function atRandom<T>(game: Game, from: readonly T[], wanted: number): T[] {
  const pool = from.slice();
  const picked: T[] = [];
  while (pool.length > 0 && picked.length < wanted) picked.push(pool.splice(randrange(game.rng, pool.length), 1)[0]!);
  return picked;
}

/** "Any number of": the player picks from none to all (CR 107.1c, 608.2d); all with no agent. */
function anyNumberOf(game: Game, playerId: PlayerId, effect: Effect, matching: GameObject[]): GameObject[] {
  const agent = agentFor(game, playerId) as ObjectChooser | null;
  if (agent?.chooseObjects === undefined) return matching;
  const picked = agent.chooseObjects(game, playerId, effect, [...matching], matching.length);
  if (picked == null) return matching;
  return matching.filter((o) => picked.includes(o));
}

/** A Value against this resolution. */
export function valueOf(resolution: Resolution, value: Value | number): number {
  if (typeof value === "number") return value;
  return matchHooks().evaluate(resolution.game, value, evaluateContext(resolution, value));
}

/** Whether an effect's condition holds; "if it's blue" asks about what the guarded effect would act on. */
export function conditionHolds(resolution: Resolution, effect: Effect): boolean {
  const condition = effect.condition;
  if (condition == null || num(condition.kind) === 0) return true;
  if (num(condition.kind) === CAN_BE_DONE) return list(effect.children).every((child) => couldBeDone(resolution, child));
  const way = str(condition.filter?.this_way);
  const named = wayNamed(condition.value);
  let remembered: readonly ObjectId[] = (saysMilled(condition.filter) || countsMilled(condition.value) ? resolution.pile
    // "Create a token. Put a counter on it if *the exiled card's* mana value is 4 or greater" (Summoner's Sending).
    : num(condition.kind) === REMEMBERED_MATCHES && resolution.doneThisWay.has(way) ? resolution.doneThisWay.get(way)!
    : num(condition.kind) === REMEMBERED_MATCHES && way === "destroyed" ? [] // nothing was
    : num(condition.kind) === REMEMBERED_MATCHES && way === BURIED ? buriedThisWay(resolution, way)
    : named !== "" ? thoseThisWay(resolution, named)
    : resolution.remembered).slice();
  const first = list(effect.children)[0];
  if (asksAboutAffected(condition) && first !== undefined) {
    const cursor = resolution.targetIndex;
    remembered = objectsOf(resolution, first).map((o) => o.id);
    resolution.targetIndex = cursor;
  }
  return matchHooks().holds(resolution.game, condition, {
    source: resolution.source,
    controller: resolution.controller,
    remembered,
    event: (resolution.stackObject?.triggerEvent as GameEvent | null) ?? null,
    chosenPlayers: living(resolution.game, resolution.chosenPlayers),
    numbers: { coins: resolution.coins, dieResults: resolution.dieResults, timesResolved: resolution.timesResolved, thisWay: amountsThisWay(resolution), eventAmount: resolution.eventAmount, xValue: resolution.xValue, timesActivated: timesActivated(resolution) },
  });
}

/** "If this ability has been activated four or more times this turn" (Dragon Whelp): this one of its source's, by now. */
function timesActivated(resolution: Resolution): number {
  const [source, which] = [resolution.game.objects.get(resolution.source), resolution.stackObject?.abilityIndex ?? -1];
  return source?.activationsThisTurn.get(which) ?? 0;
}

const REMEMBERED_MATCHES: number = ir("ConditionKind.REMEMBERED_MATCHES");
const CAN_BE_DONE: number = ir("ConditionKind.CAN_BE_DONE");
const AFFECTED_MATCHES: number = ir("ConditionKind.AFFECTED_MATCHES");
const MANA_WAS_SPENT: number = ir("ConditionKind.MANA_WAS_SPENT");
function asksAboutAffected(condition: Condition): boolean {
  return num(condition.kind) === AFFECTED_MATCHES || str(condition.keyword) === "the target" || list(condition.operands).some(asksAboutAffected);
}

// -- who and how many -----------------------------------------------------------

/** The event a resolving triggered ability triggered on, if any. */
export function triggerEventOf(resolution: Resolution): GameEvent | null {
  if (resolution.stackObject === null) return resolution.triggerEvent;
  return (resolution.stackObject.triggerEvent as GameEvent | null) ?? null;
}

/** The controller or owner of an object as it last existed (CR 608.2h). */
function lastKnown(resolution: Resolution, id: ObjectId, owner: boolean): PlayerId {
  const obj = resolution.game.objects.get(id);
  if (obj === undefined) return NO_PLAYER;
  return owner ? obj.owner : obj.controller;
}

/** "Defending player" (CR 506.2, 802.2a), from the source or the triggering attacker. */
function defendingPlayersOf(resolution: Resolution): PlayerId[] {
  const attacks = attackers(resolution.game);
  const e = triggerEventOf(resolution);
  for (const id of [resolution.source, e?.objectId ?? NO_OBJECT]) {
    // CR 508.5: or the player it was attacking before it left combat.
    const defender = attacks.get(id) ?? leftAttacking(resolution.game).get(id)?.[0];
    if (defender !== undefined) return [defender];
  }
  const defenders = [...new Set(attacks.values())];
  return defenders.length === 1 ? defenders : [];
}

const targetedPlayers = (chosen: readonly number[]): PlayerId[] => chosen.filter(isPlayerTarget).map(targetPlayer);
const living = (game: Game, pids: readonly PlayerId[]): PlayerId[] => pids.filter((p) => !player(game, p).hasLost);
const unique = <T>(items: readonly T[]): T[] => [...new Set(items)];

/** Players named by reference to something else the ability mentioned; null for other scopes. */
function referredPlayers(resolution: Resolution, effect: Effect): PlayerId[] | null {
  const spec = effect.players;
  if (spec == null) return null;
  const scope = num(spec.scope);
  if (scope === PS.REFERRED_PLAYER) return [];
  if (scope === PS.DEFENDING_PLAYER) return defendingPlayersOf(resolution);
  if (scope === PS.CHOSEN_PLAYER) return living(resolution.game, resolution.chosenPlayers);
  const e = triggerEventOf(resolution);
  if (scope === PS.TRIGGER_PLAYER) return e === null || e.player === NO_PLAYER ? [] : [e.player];
  // "Whenever a player casts ..., each other player draws a card" (Zenith Chronicler).
  if (scope === PS.TRIGGER_OTHER_PLAYERS) {
    return e === null || e.player === NO_PLAYER ? [] : livingPlayers(resolution.game).map((p) => p.id).filter((p) => p !== e.player);
  }
  // "It deals that much damage to each other opponent" (Hydra Omnivore).
  if (scope === PS.TRIGGER_OTHER_OPPONENTS) {
    return e === null || e.player === NO_PLAYER ? [] : livingPlayers(resolution.game).map((p) => p.id).filter((p) => p !== resolution.controller && p !== e.player);
  }
  // CR 508.3a: the ATTACKS event's defending player, as it attacked.
  if (scope === PS.ATTACKED_PLAYER) return e === null || e.kind !== EventKind.ATTACKS || e.amount === NO_PLAYER ? [] : [e.amount as PlayerId];
  if (scope === PS.TRIGGER_OBJECT_CONTROLLER || scope === PS.TRIGGER_OBJECT_OWNER) {
    if (e === null || e.objectId === NO_OBJECT) return [];
    const found = lastKnown(resolution, e.objectId, scope === PS.TRIGGER_OBJECT_OWNER);
    return found === NO_PLAYER ? [] : [found];
  }
  if (scope === PS.REMEMBERED_CONTROLLER || scope === PS.REMEMBERED_OWNER) {
    const owner = scope === PS.REMEMBERED_OWNER;
    return unique(resolution.remembered.map((id) => lastKnown(resolution, id, owner))).filter((p) => p !== NO_PLAYER);
  }
  if (scope === PS.AFFECTED_CONTROLLER) {
    // "Counter target spell unless its controller pays {3}": who controls what
    // the guarded instruction acts on, or the player it targets; read now,
    // without spending the target.
    const guarded = list(effect.children)[0];
    if (guarded === undefined) return [];
    const cursor = resolution.targetIndex;
    const players = targetsAPlayer(guarded)
      ? targetedPlayers(legalOnes(resolution, guarded, targetsFor(resolution, guarded)))
      : objectsOf(resolution, guarded).map((o) => o.controller);
    resolution.targetIndex = cursor;
    return living(resolution.game, unique(players));
  }
  return null;
}

/** The players an effect happens to (resolve.py `_players`). */
/** For "each player who can't", "each opponent who didn't discard a nonland card this way". */
const whatTheyDid = (resolution: Resolution) => ({ whoDid: resolution.whoDid, remembered: thoseThisWay(resolution, "discarded") });

export function playersOf(resolution: Resolution, effect: Effect): PlayerId[] {
  if (targetsAPlayer(effect)) {
    // Chosen on announcement (CR 601.2c, 603.3d); gone players are illegal (CR 608.2b).
    const picked = targetedPlayers(legalOnes(resolution, effect, targetsFor(resolution, effect)));
    resolution.chosenPlayers = picked.slice();
    return picked;
  }
  const referred = referredPlayers(resolution, effect);
  if (referred !== null) return referred;
  const scope = effect.players == null ? null : num(effect.players.scope);
  if (scope === PS.THAT_PLAYER) return resolution.thatPlayer === NO_PLAYER ? [] : [resolution.thatPlayer];
  if (scope === PS.TRIGGER_SOURCE_CONTROLLER) {
    const e = triggerEventOf(resolution); // CR 702.21a
    return e === null || e.sourceController === NO_PLAYER ? [] : [e.sourceController];
  }
  const all = matchHooks().resolvePlayers(resolution.game, effect.players ?? { $: "PlayerFilter", scope: PS.YOU as never }, {
    controller: resolution.controller,
    source: resolution.source,
    ...whatTheyDid(resolution),
  });
  const first = list(effect.keywords).includes("starting with you") ? all.indexOf(resolution.controller) : 0;
  return first > 0 ? [...all.slice(first), ...all.slice(0, first)] : all;
}

/** "Each creature card milled this way": the cards milled, which "it" doesn't name. */
const saysMilled = (spec: ObjectFilter | null | undefined): boolean => spec != null && str(spec.this_way) === "milled";
const countsMilled = (value: Value | null | undefined): boolean => value != null && (saysMilled(value.filter) || list(value.operands).some(countsMilled));

/** The "... this way" a value counts by, "" if none. */
const wayNamed = (value: Value | null | undefined): string => {
  if (value == null) return "";
  return flag(value.filter?.remembered) && str(value.filter?.this_way) !== "" ? str(value.filter?.this_way) : (list(value.operands).map(wayNamed).find((way) => way !== "") ?? "");
};

function evaluateContext(resolution: Resolution, value: Value) {
  return {
    source: resolution.source,
    controller: resolution.controller,
    xValue: resolution.xValue,
    eventAmount: resolution.eventAmount,
    dieResults: resolution.dieResults,
    timesResolved: resolution.timesResolved,
    coins: resolution.coins,
    remembered: (countsMilled(value) ? resolution.pile : thoseThisWay(resolution, wayNamed(value))).slice(),
    thisWay: amountsThisWay(resolution),
    shown: resolution.shown,
    whoDid: resolution.whoDid,
    thatPlayer: boundPlayer(resolution),
  };
}

/**
 * Who "that player" / "they" is for an object filter that names no player
 * (owner or controller SPECIFIC, none given): the player the instruction is
 * being carried out for (`thatPlayer`, set while an executor goes player by
 * player), else the one player chosen earlier in the resolution, else the
 * trigger event's player ("deals combat damage to a player ... that
 * player's library"), else the one controller of what is targeted. Python bound none of them, so such a filter matched
 * nothing (audit/unbound_that_player.md; fixed in TS).
 */
export function boundPlayer(resolution: Resolution): PlayerId {
  if (resolution.thatPlayer !== NO_PLAYER) return resolution.thatPlayer;
  const chosen = living(resolution.game, resolution.chosenPlayers);
  if (chosen.length === 1) return chosen[0]!;
  const e = triggerEventOf(resolution);
  const ofEvent = playerNamedBy(e);
  if (ofEvent !== NO_PLAYER && ofEvent !== resolution.controller) return ofEvent;
  // "Destroy target creature an opponent controls. Each other creature that
  // player controls ...": nobody calls you "that player".
  const controllers = new Set(targetObjects(resolution).map((obj) => obj.controller));
  return controllers.size === 1 ? [...controllers][0]! : ofEvent;
}

/** The objects this spell or ability targets, as they last existed. */
function targetObjects(resolution: Resolution): GameObject[] {
  return resolution.targets.flat().flatMap((id) => (isPlayerTarget(id) ? [] : (resolution.game.objects.get(id as ObjectId) ?? [])));
}

const SPECIFIC_RELATION = ir("ControllerRelation.SPECIFIC") as number;

/** Whether an IR value or filter has an object filter whose player is "that player" (named by no one). */
export function readsThatPlayer(node: unknown): boolean {
  if (node === null || typeof node !== "object") return false;
  if (Array.isArray(node)) return node.some(readsThatPlayer);
  const o = node as Record<string, unknown>;
  if (o.$ === "ObjectFilter" && (num(o.controller) === SPECIFIC_RELATION || num(o.owner) === SPECIFIC_RELATION) && o.controller_specific == null) {
    return true;
  }
  for (const [k, v] of Object.entries(o)) if (k !== "$" && typeof v === "object" && readsThatPlayer(v)) return true;
  return false;
}

/** `fn` with "that player" bound to `pid` (an executor going player by player). */
function asThatPlayer<T>(resolution: Resolution, pid: PlayerId, fn: () => T): T {
  const before = resolution.thatPlayer;
  resolution.thatPlayer = pid;
  try {
    return fn();
  } finally {
    resolution.thatPlayer = before;
  }
}

/** The amount for one player: "for each creature they control" counts that player's. */
function amountFor(resolution: Resolution, effect: Effect, pid: PlayerId, once: number): number {
  // "You create X tokens, where X is the number of artifacts *that player* controls" (Curious
  // Herd): the player named before. An instruction to you never calls you "that player".
  const toYou = effect.players == null || num(effect.players.scope) === PS.YOU;
  if (readsThatPlayer(effect.amount) && !toYou) return asThatPlayer(resolution, pid, () => amountOf(resolution, effect));
  // "Each player shuffles the cards from their hand into their library, then draws that many": as many as they did.
  const each = severalPlayers(effect) || (num(effect.players?.scope) === PS.CHOSEN_PLAYER && resolution.chosenPlayers.length > 1);
  if (resolution.eachDid !== null && each && readsEventAmount(effect.amount)) {
    const all = resolution.eventAmount;
    resolution.eventAmount = resolution.eachDid.get(pid) ?? 0;
    try {
      return amountOf(resolution, effect);
    } finally {
      resolution.eventAmount = all;
    }
  }
  // "Each opponent loses half their life, rounded up" (Quietus Spike; CR
  // 107.1a): a player's own number, for each player the effect acts on. A
  // player-scoped value (life, cards in hand, poison, energy) whose players
  // are the effect's own, or "that player", is read for this player alone.
  const bound = boundToPlayer(effect.amount, effect.players, pid);
  if (bound === null) return once;
  return matchHooks().evaluate(resolution.game, bound, evaluateContext(resolution, bound));
}

const CONSTANT_VALUE = num(ir("ValueKind.CONSTANT"));
const PLAYER_VALUE_KINDS = new Set([ir("ValueKind.LIFE_TOTAL"), ir("ValueKind.CARDS_IN_HAND"), ir("ValueKind.POISON_COUNTERS"), ir("ValueKind.ENERGY")].map(Number));

const EVENT_VALUE_KINDS = new Set([ir("ValueKind.EVENT_COUNT_THIS_TURN"), ir("ValueKind.EVENT_AMOUNT_THIS_TURN"), ir("ValueKind.OBJECT_EVENTS_THIS_TURN")].map(Number));
const THEIRS: ReadonlySet<number> = new Set([PS.TARGET_PLAYER, PS.THAT_PLAYER].map(Number));

/** The value with its per-player parts bound to one player, or null if it has none. */
function boundToPlayer(value: Value | undefined, players: PlayerFilter | null | undefined, pid: PlayerId): Value | null {
  if (value == null) return null;
  const own = players == null ? null : JSON.stringify(players);
  let changed = false;
  const walk = (node: unknown): unknown => {
    if (Array.isArray(node)) return node.map(walk);
    if (node === null || typeof node !== "object") return node;
    const obj = node as Record<string, unknown>;
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(obj)) out[k] = walk(v);
    if (obj.$ === "Value" && PLAYER_VALUE_KINDS.has(num(obj.kind as never)) && obj.players != null) {
      const scope = num((obj.players as { scope?: unknown }).scope as never);
      if (scope === PS.THAT_PLAYER || (own !== null && JSON.stringify(obj.players) === own)) {
        out.players = { $: "PlayerFilter", scope: PS.SPECIFIC, specific: pid };
        changed = true;
      }
    }
    if (obj.$ === "Value" && EVENT_VALUE_KINDS.has(num(obj.kind as never)) && obj.players != null && THEIRS.has(num((obj.players as { scope?: unknown }).scope as never))) {
      // "They lose 1 life for each spell they've cast this turn" (Rug of Smothering).
      out.players = { $: "PlayerFilter", scope: PS.SPECIFIC, specific: pid };
      changed = true;
    }
    return out;
  };
  const result = walk(value) as Value;
  return changed ? result : null;
}

/** The effect's amount (or second amount), evaluated against the game. */
export function amountOf(resolution: Resolution, effect: Effect, second = false): number {
  const value = second ? effect.amount2 : effect.amount;
  if (value == null) return 0;
  return matchHooks().evaluate(resolution.game, value, evaluateContext(resolution, value));
}

/** The second amount, as Python's `_amount2` (no X). */
export function amount2Of(resolution: Resolution, effect: Effect): number {
  if (effect.amount2 == null) return 0;
  const { xValue: _x, ...context } = evaluateContext(resolution, effect.amount2);
  return matchHooks().evaluate(resolution.game, effect.amount2, context);
}

/** How many, for an amount that is a count: a literal 0 means one (resolve.py `_count`). */
export function countOf(resolution: Resolution, effect: Effect): number {
  const constant = constantOf(effect.amount ?? { $: "Value" });
  if (constant !== null) return Math.max(1, constant);
  return Math.max(0, amountOf(resolution, effect));
}

// -- control flow -----------------------------------------------------------------

registerExecutor(EK.SEQUENCE, (resolution, effect) => execute(resolution, list(effect.children)));

// -- mana (CR 106) -----------------------------------------------------------------

/**
 * IR's "spend only on" rider as the pool's restriction. "The chosen type" and
 * "that color" are what `source` chose, and are part of what the mana is:
 * two Cavern of Souls with different types make different mana.
 */
export function manaRestrictionOf(effect: Effect, source: GameObject | undefined): ManaRestriction | null {
  const r = effect.mana_restriction;
  if (r == null) return null;
  const chosen: string[] = [];
  const settled = (spec: ObjectFilter | null | undefined): ObjectFilter | null => {
    if (spec == null) return null;
    let out: ObjectFilter = spec;
    if (flag(spec.of_chosen_type)) {
      const type = source?.chosenType ?? "";
      chosen.push(type);
      out = { ...out, of_chosen_type: false, subtypes_all: [...list(spec.subtypes_all), type] }; // none chosen: nothing has it
    }
    if (flag(spec.of_chosen_color)) {
      chosen.push(String(source?.chosenColor ?? 0));
      out = { ...out, of_chosen_color: false, colors_all: (source?.chosenColor ?? 0) as never };
      if (!source?.chosenColor) out = { ...out, must_be_coloured: true, must_be_colorless: true };
    }
    return list(spec.any_of).length > 0 ? { ...out, any_of: list(spec.any_of).map((one) => settled(one)!) } : out;
  };
  const [spells, abilities] = [settled(r.filter), settled(r.abilities)];
  const key = chosen.length > 0 ? `${r.key} (${[...new Set(chosen)].join(", ")})` : r.key;
  return { key, spells, abilities, purposes: strs(r.purposes), forbids: flag(r.forbids) };
}

/** One printed mana symbol as a unit of mana; a hybrid's first colour (deterministic). */
export function manaKindOf(symbol: string, options: { snow: boolean; from?: string; restriction?: ManaRestriction | null; untilEndOfCombat?: boolean; untilEndOfTurn?: boolean }): ManaKind {
  const parsed = parseManaSymbol(symbol.replace(/^\{+|\}+$/g, ""));
  return manaKind(firstColor(parsed.colors), {
    snow: options.snow,
    from: options.from ?? "",
    restriction: options.restriction ?? null,
    untilEndOfCombat: options.untilEndOfCombat ?? false,
    untilEndOfTurn: options.untilEndOfTurn ?? false,
  });
}

const COLOR_ORDER = [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN];
/** The first single colour of a set, in WUBRG order; NONE if empty. */
export function firstColor(colors: number): Color {
  return COLOR_ORDER.find((c) => (colors & c) !== 0) ?? Color.NONE;
}
/** The single colours of a set, in WUBRG order. */
export const singleColors = (colors: number): Color[] => COLOR_ORDER.filter((c) => (colors & c) !== 0);
export const ALL_SINGLE_COLORS: readonly Color[] = COLOR_ORDER;

/** The colours "any color" may produce for this player; narrowed to the commander's identity (CR 903.4, 903.4f). */
export function manaColorChoices(game: Game, controller: PlayerId, effect: Effect): Color {
  const colors = num(effect.colors);
  if (!flag(effect.colors_in_commander_identity)) return colors as Color;
  const identity = commanderColorIdentity(game, controller);
  return (identity === null ? Color.NONE : colors & identity) as Color;
}

/** How each mana of an ADD_MANA has a colour of its own: "in any combination of ...", "of different colors"; null when one colour is chosen for all. */
export function eachItsOwnColour(effect: Effect): "any" | "different" | null {
  const words = strs(effect.keywords);
  return words.includes("any combination") ? "any" : words.includes("different colors") ? "different" : null;
}

/** Above this many mana, the rest are all of the first colour chosen: no cost asks for more colours than that. */
const COMBINED_ONE_BY_ONE = 5;

/** Every way of giving `n` mana colours out of `menu`, order aside. */
export function combinationsOf(menu: readonly Color[], n: number, how: "any" | "different"): Color[][] {
  if (menu.length === 0 || n <= 0) return [];
  const size = Math.min(n, how === "different" ? menu.length : COMBINED_ONE_BY_ONE);
  const out: Color[][] = [];
  const pick = (from: number, chosen: readonly Color[]): void => {
    if (chosen.length === size) {
      out.push([...chosen, ...(how === "any" ? Array.from({ length: n - size }, () => chosen[0]!) : [])]);
      return;
    }
    for (let i = from; i < menu.length; i += 1) pick(how === "different" ? i + 1 : i, [...chosen, menu[i]!]);
  };
  pick(0, []);
  return out;
}

/** The colours chosen for mana that each has its own: the planner's, the agent's, or those the player's hand asks for. */
function coloursOneByOne(resolution: Resolution, menu: readonly Color[], n: number, how: "any" | "different"): Color[] {
  const legal = (picked: readonly Color[]): boolean =>
    picked.length === (how === "different" ? Math.min(n, menu.length) : n) &&
    picked.every((c) => menu.includes(c)) &&
    (how === "any" || new Set(picked).size === picked.length);
  const { game, controller } = resolution;
  if (resolution.manaColors !== null && legal(resolution.manaColors)) return [...resolution.manaColors];
  const agent = agentFor(game, controller) as { chooseManaColors?(g: Game, p: PlayerId, menu: readonly Color[], n: number): readonly Color[] | null } | null;
  const picked = agent?.chooseManaColors?.(game, controller, menu, n) ?? null;
  if (picked !== null && legal(picked)) return [...picked];
  const wanted = new Map<Color, number>();
  for (const id of player(game, controller).hand) {
    const card = game.objects.get(id);
    if (card === undefined) continue;
    for (const s of fromIR(characteristicsOf(game, card).manaCost).symbols) {
      for (const c of singleColors(s.colors)) wanted.set(c, (wanted.get(c) ?? 0) + 1);
    }
  }
  const order = [...menu].sort((a, b) => (wanted.get(b) ?? 0) - (wanted.get(a) ?? 0));
  if (how === "different") return order.slice(0, n);
  const useful = order.filter((c) => (wanted.get(c) ?? 0) > 0);
  const cycle = useful.length > 0 ? useful : order;
  return Array.from({ length: n }, (_, i) => cycle[i % cycle.length]!);
}

export const isSnowSource = (game: Game, obj: GameObject | undefined): boolean =>
  obj !== undefined && hasSupertype(characteristicsOf(game, obj), Supertype.SNOW);

/** CR 106.1: add mana to a player's pool. */
function doAddMana(resolution: Resolution, effect: Effect): void {
  if (effect.players != null && num(effect.players.scope) !== PS.YOU) {
    // "That player adds {C}": the mana goes to the player named (CR 106.4).
    const saved = resolution.controller;
    try {
      for (const pid of playersOf(resolution, effect)) {
        resolution.controller = pid;
        doAddMana(resolution, { ...effect, players: null });
      }
    } finally {
      resolution.controller = saved;
    }
    return;
  }
  const game = resolution.game;
  const sourceObj = game.objects.get(resolution.source);
  const snow = isSnowSource(game, sourceObj); // CR 107.4h
  const from = originOf(game, sourceObj, (obj) => characteristicsOf(game, obj));
  const pool = player(game, resolution.controller).manaPool;
  const restriction = manaRestrictionOf(effect, sourceObj);
  // CR 500.5: "until end of combat / end of turn, you don't lose this mana as steps and phases end" (CR 702.189a).
  const lasts = num(effect.duration);
  const as = { snow, restriction, from, untilEndOfCombat: lasts === Duration.END_OF_COMBAT, untilEndOfTurn: lasts === Duration.END_OF_TURN };
  const produced = list(effect.mana_produced);

  if (produced.length > 0) {
    // "Add {B} for each Swamp you control": the printed symbols, once per count.
    const amount2 = effect.amount2 ?? { $: "Value" as const };
    // An X of 0 settled into both is none at all; printed symbols alone count themselves in `amount`.
    const none = effect.amount != null && effect.amount2 != null && num(effect.amount.kind) === 0 && effect.amount.constant === 0 && constantOf(amount2) === 0;
    const repeat = none ? 0 : constantOf(amount2) === 0 ? 1 : Math.max(0, amount2Of(resolution, effect));
    for (let i = 0; i < repeat; i += 1) {
      for (const symbol of produced) addMana(pool, manaKindOf(symbol, as), 1);
    }
  } else if (flag(effect.colors_from_trigger)) {
    // "One mana of any type that land produced" (CR 106.12a); none without the event (CR 106.5).
    const e = triggerEventOf(resolution);
    const types: readonly number[] = e !== null && e.kind === EventKind.TAPPED_FOR_MANA ? (e.data as readonly number[]) : [];
    if (types.length === 0) return;
    const amount = countOf(resolution, effect);
    const chosen = types.includes(resolution.manaColor) ? resolution.manaColor : types[0]!;
    addMana(pool, manaKind(chosen as Color, as), amount);
  } else if (flag(effect.colors_chosen)) {
    // "The chosen color", recorded as the permanent entered (CR 614.1b).
    const amount = countOf(resolution, effect);
    addMana(pool, manaKind((sourceObj?.chosenColor ?? 0) as Color, as), amount);
  } else if (num(effect.colors)) {
    const menu = manaColorChoices(game, resolution.controller, effect);
    if (!menu) return; // CR 903.4f
    const amount = countOf(resolution, effect);
    const how = eachItsOwnColour(effect);
    if (how !== null) {
      for (const c of coloursOneByOne(resolution, singleColors(menu), amount, how)) addMana(pool, manaKind(c, as), 1);
      return;
    }
    const wanted = resolution.manaColor;
    const chosen = wanted && (menu & wanted) === wanted ? wanted : firstColor(menu);
    addMana(pool, manaKind(chosen, as), amount);
  } else {
    addMana(pool, manaKind(Color.NONE, as), countOf(resolution, effect));
  }
}
/** One MANA_ADDED for each player given mana, its data the colours of it. */
registerExecutor(EK.ADD_MANA, (resolution, effect) => {
  // What was added, for "you don't lose this mana" (rules/dummies.ts).
  const before = resolution.game.players.map((p) => new Map(poolSnapshot(p.manaPool).map(([k, n]) => [manaKindKey(k), n])));
  doAddMana(resolution, effect);
  resolution.game.players.forEach((p, i) => {
    const colours = new Set<number>();
    for (const [kind, n] of poolSnapshot(p.manaPool)) {
      const added = n - (before[i]!.get(manaKindKey(kind)) ?? 0);
      if (added <= 0) continue;
      resolution.manaAdded.push([p.id, kind, added]);
      colours.add(kind.color as number);
    }
    if (colours.size > 0) {
      resolution.game.turnHistory.set(notedKey("added mana", resolution.source), 1);
      emit(resolution.game, event(EventKind.MANA_ADDED, { player: p.id, source: resolution.source, data: [...colours].sort((a, b) => a - b) }));
    }
  });
});

/**
 * Resolve a mana ability at once, without the stack (CR 605.3b). With
 * `tapped` ({T} in its cost) and mana produced, its permanent was tapped
 * for mana (CR 106.12a): one event, its data the colours produced.
 */
export function resolveManaAbility(resolution: Resolution, effects: readonly Effect[], options: { tapped: boolean }): void {
  const game = resolution.game;
  const pool = player(game, resolution.controller).manaPool;
  const before = new Map(poolSnapshot(pool).map(([kind, n]) => [manaKindKey(kind), n]));
  const sourceObj = game.objects.get(resolution.source);
  // mana-colour-limit (rules/dummies.ts): only the colours it allows.
  execute(resolution, sourceObj === undefined ? effects : withColourLimit(game, sourceObj, resolution.controller, effects));
  if (!options.tapped) return;
  // Mana Reflection, Nyxbloom Ancient: it produces twice / three times as much (CR 106.12b; rules/dummies.ts).
  if (sourceObj !== undefined) {
    const factor = manaProductionFactor(game, resolution.controller, sourceObj);
    if (factor > 1) {
      for (const [kind, n] of poolSnapshot(pool)) {
        const added = n - (before.get(manaKindKey(kind)) ?? 0);
        if (added > 0) addMana(pool, kind, added * (factor - 1));
      }
    }
  }
  const produced = unique(
    poolSnapshot(pool)
      .filter(([kind, n]) => n > (before.get(manaKindKey(kind)) ?? 0))
      .map(([kind]) => kind.color as number),
  ).sort((a, b) => a - b);
  if (produced.length > 0) {
    emit(game, event(EventKind.TAPPED_FOR_MANA, {
      objectId: resolution.source, player: resolution.controller, source: resolution.source, data: produced,
    }));
  }
}

// -- control flow (resolve.py _do_conditional .. _do_nothing) -----------------------------

interface ResolutionAgent {
  chooseOptional?(game: Game, player: PlayerId, effect: unknown): boolean;
  chooseDiscard?(game: Game, player: PlayerId): ObjectId;
  choosePay?(game: Game, player: PlayerId, cost: unknown, effect: Effect): boolean;
}
const agentOf = (game: Game, playerId: PlayerId) => agentFor(game, playerId) as ResolutionAgent | null;

registerExecutor(ir("EffectKind.CONDITIONAL"), (resolution, effect) => {
  const earlier = resolution.remembered;
  let mine: ObjectId[] | null = null;
  if (isTargeted(effect) && !flag(effect.same_target)) {
    // "Target creature gets +2/+2. If this spell was kicked, that creature gets
    // +5/+5 instead": one target, chosen as the spell is cast (CR 601.2c), and
    // the branch chosen as it resolves (CR 608.2c). The conditional holds the
    // slot; each branch acts on it (same_target), and "that creature" in the
    // condition is it.
    mine = legalOnes(resolution, effect, targetsFor(resolution, effect)).filter((id) => id >= 0) as ObjectId[];
    resolution.remembered = mine;
  }
  // An "if" about how the spell was cast: only the targets of the branch it settled were
  // chosen (CR 601.2b-c), so the other branch holds no slots to pass over.
  const skip = howItWasCast(announcerOf(resolution), effect) !== null ? () => undefined : skipTargets;
  if (conditionHolds(resolution, effect)) {
    const asked = effect.condition;
    if (asked != null && num(asked.kind) === MANA_WAS_SPENT && asked.value != null) {
      // "If eight or more mana was spent to cast that spell, ... it deals that much damage" (Tellah, Great Sage).
      const spell = asked.filter == null ? resolution.source : (triggerEventOf(resolution)?.objectId ?? NO_OBJECT);
      resolution.eventAmount = matchHooks().evaluate(resolution.game, { ...asked.value, filter: null }, { ...evaluateContext(resolution, asked.value), source: spell });
    }
    execute(resolution, list(effect.children));
    skip(resolution, list(effect.otherwise));
  } else {
    skip(resolution, list(effect.children));
    execute(resolution, list(effect.otherwise));
  }
  // F68: the target was "it" for this conditional only; an earlier "it" is back for what follows,
  // unless the branch itself acted on something new.
  if (mine !== null && resolution.remembered === mine && earlier.length > 0) resolution.remembered = earlier;
});

/**
 * "For each opponent, destroy up to one target artifact that player controls";
 * "for each creature destroyed this way, its controller creates a 1/1 Spirit":
 * one player or object at a time (CR 608.2c), which "that player" / "it" is.
 * What follows ("untap those creatures") is about what was done for all of them.
 */
registerExecutor(EK.REPEAT, (resolution, effect) => {
  const { game } = resolution;
  const children = list(effect.children);
  if (isTargeted(effect)) playersOf(resolution, effect); // "for each creature target player controls"
  const seats = eachSeat(announcerOf(resolution), effect);
  const before = resolution.remembered;
  const acted: ObjectId[] = [];
  const noting = (it: ObjectId[], act: () => void): void => {
    resolution.remembered = it;
    act();
    if (resolution.remembered !== it) acted.push(...resolution.remembered);
  };
  if (seats !== null) {
    const ways = new Map<string, ObjectId[]>(); // "destroyed this way": for any of them
    // "For each opponent who does", "who has less life than you": not the others.
    const { controller, source } = resolution;
    const among = new Set(matchHooks().resolvePlayers(game, effect.amount!.players!, { controller, source, ...whatTheyDid(resolution) }));
    for (const pid of seats) {
      const theirs = children.map((child) => aboutPlayer(child, pid));
      if (player(game, pid).hasLost || !among.has(pid)) skipTargets(resolution, theirs);
      else {
        const earlier = new Map(resolution.doneThisWay);
        noting(before.slice(), () => asThatPlayer(resolution, pid, () => execute(resolution, theirs)));
        for (const [way, done] of resolution.doneThisWay) if (done !== earlier.get(way)) ways.set(way, [...(ways.get(way) ?? []), ...done]);
      }
    }
    for (const [way, done] of ways) resolution.doneThisWay.set(way, done);
  } else {
    const each = countedOneByOne(resolution, effect);
    // "For each of them, create a token that's a copy of it" is one instruction: they enter at once (CR 603.2c, 608.2c).
    const atOnce = children.length === 1 && num(children[0]!.kind) === ir("EffectKind.CREATE_TOKEN");
    const batch = game.eventBatch;
    onTheSameTargets(resolution, children, (again) => {
      if (each !== null)
        for (const obj of each) {
          const latest = game.eventBatch;
          if (atOnce) game.eventBatch = batch;
          noting([obj.id], again);
          game.eventBatch = Math.max(latest, game.eventBatch);
        }
      else for (let i = Math.max(0, amountOf(resolution, effect)); i > 0; i -= 1) noting(before.slice(), again);
    });
  }
  resolution.remembered = acted.length > 0 ? acted : before;
});

/** A process that never stops repeating is left here, as a loop nobody can break would be a draw (CR 732.4). */
const MOST_REPEATS = 1000;

/** "... Repeat this process" (CR 608.2c): the instructions so far, over again for as long as the last of them says so. */
registerExecutor(ir("EffectKind.PROCESS"), (resolution, effect) => {
  const outer = resolution.process;
  const process = { again: false, repeats: 0 };
  resolution.process = process;
  onTheSameTargets(resolution, list(effect.children), (again) => {
    do {
      process.again = false;
      again();
    } while (process.again && process.repeats <= MOST_REPEATS);
  });
  resolution.process = outer;
});

registerExecutor(ir("EffectKind.REPEAT_PROCESS"), (resolution, effect) => {
  const process = resolution.process;
  if (process === null) return;
  // "Once", "six more times"; or as often as this is reached.
  const most = list(effect.keywords).includes("any number of times") ? MOST_REPEATS : amountOf(resolution, effect);
  if (process.repeats >= most) return;
  process.repeats += 1;
  process.again = true;
});

const COUNT = ir("ValueKind.COUNT") as number;

/** What "for each creature you control" / "for each card exiled this way" goes through, or null for a number of times. */
function countedOneByOne(resolution: Resolution, effect: Effect): GameObject[] | null {
  const { game, source, controller } = resolution;
  const spec = effect.amount != null && num(effect.amount.kind) === COUNT ? effect.amount.filter : null;
  if (spec == null) return null;
  const scope = { source, controller, thatPlayer: boundPlayer(resolution) };
  if (!flag(spec.remembered)) return matchHooks().find(game, spec, scope);
  // As it was when it was acted on (CR 608.2h), wherever it is now.
  const described = { ...spec, remembered: false, zones: { $set: [] }, count: null, up_to: false };
  const way = str(spec.this_way);
  return [...new Set(saysMilled(spec) ? resolution.pile : way === BURIED || way === BURIED_AS_IT_WAS ? buriedThisWay(resolution, way) : resolution.remembered)]
    .map((id) => game.objects.get(id))
    .filter((obj): obj is GameObject => obj !== undefined && matchHooks().matches(game, obj, described, { ...scope, allowStale: true }));
}

/** "For each land card exiled this way, A. For each blue card exiled this way, B.": both about the cards exiled. */
const countsWhatWasActedOn = (effect: Effect | undefined): boolean =>
  effect !== undefined && num(effect.kind) === EK.REPEAT && flag(effect.amount?.filter?.remembered);

/** "You may ...": the controller decides on resolution; with no agent, yes. */
registerExecutor(ir("EffectKind.OPTIONAL"), (resolution, effect) => {
  if (effect.players != null && num(effect.players.scope) !== PS.YOU) {
    anotherPlayerMay(resolution, effect);
    return;
  }
  resolution.beforeTheMay = null;
  const possible = allCanBeDone(resolution, list(effect.children));
  const agent = agentOf(resolution.game, resolution.controller);
  if (possible && (agent?.chooseOptional === undefined || agent.chooseOptional(resolution.game, resolution.controller, effect))) {
    resolution.didIt = true;
    const before = eventsEmitted;
    execute(resolution, list(effect.children));
    // "You may put up to two land cards from among them into your hand. If you don't, ...": none is not doing it.
    if (eventsEmitted === before && list(effect.children).some((child) => flag(child.targets?.from_pile) && flag(child.targets?.up_to))) resolution.didIt = false;
    return;
  }
  resolution.didIt = false;
  skipTargets(resolution, list(effect.children));
  if (list(effect.children).some(actsOnSomethingNew)) {
    // "You may exile the top card of your library. Until end of turn, you may
    // play that card.": not exiled, "that card" is nothing (CR 608.2c), and
    // not what triggered the ability. "If you don't, ..." goes back to that.
    resolution.beforeTheMay = resolution.remembered;
    resolution.remembered = [];
    if (list(effect.children).some((child) => flag(child.targets?.from_pile))) resolution.pileDivided = true;
  }
});

/** Whether an instruction acts on objects of its own choosing, which a later "it" would name. */
const actsOnSomethingNew = (effect: Effect): boolean =>
  REMEMBERING.has(num(effect.kind)) && effect.targets != null && !flag(effect.targets.remembered) && !flag(effect.targets.source_only);

const DONE_TO_WHAT_IS_THERE: ReadonlySet<number> = new Set(
  ["REVEAL", "SACRIFICE", "EXILE", "RETURN_TO_HAND", "PUT_ONTO_BATTLEFIELD", "MOVE_ZONE", "PUT_ON_LIBRARY", "TAP"].map((name) => ir(`EffectKind.${name}`)),
);

/**
 * CR 608.2d: nobody may choose to do what can't be done - pay what they
 * don't have (CR 118.3, 119.4), reveal, sacrifice, exile or return something
 * that isn't there, discard from an empty hand. Only plain instructions to
 * the controller are judged; anything else is taken as possible.
 */
function canBeDone(resolution: Resolution, asWritten: Effect): boolean {
  const { game, controller } = resolution;
  const effect = withSettledNumbers(resolution, asWritten);
  if (effect.players != null && num(effect.players.scope) !== PS.YOU) return true;
  const kind = num(effect.kind);
  if (kind === EK.SEQUENCE) return allCanBeDone(resolution, list(effect.children));
  if (kind === EK.CONDITIONAL && list(effect.otherwise).length === 0 && !flag(effect.is_targeted)) {
    // "You may put it onto the battlefield if it's a creature card."
    return conditionHolds(resolution, effect) && allCanBeDone(resolution, list(effect.children));
  }
  if (kind === ir("EffectKind.PAY_COST")) {
    if (effect.pay_cost == null) return true;
    const cost = costToPay(resolution, effect)!;
    return canPayCost(game, controller, choosesX(resolution, cost) ? withX(cost, 0) : withX(cost, xOf(resolution)), { source: resolution.source });
  }
  if (kind === EK.LOSE_LIFE && str(effect.text).startsWith("pay ")) return player(game, controller).life >= amountOf(resolution, effect);
  const spec = effect.targets;
  if (kind === ir("EffectKind.DISCARD")) {
    if (spec == null) return player(game, controller).hand.length >= Math.max(1, amountOf(resolution, effect));
    // "You may discard a creature card": one has to be there.
    return flag(spec.up_to) || describedInHand(resolution, effect, controller).length >= (spec.count == null ? 1 : valueOf(resolution, spec.count));
  }
  if (kind === ir("EffectKind.MOVE_COUNTERS")) {
    const from = list(effect.children)[0]?.targets;
    const source = game.objects.get(resolution.source);
    // "You may move a counter from this creature": it has to have one.
    return !flag(from?.source_only) || source === undefined || (effect.counter_type ? counterCount(source, effect.counter_type) > 0 : source.counters.size > 0);
  }
  if (kind === ir("EffectKind.REMOVE_COUNTERS") && flag(spec?.source_only)) {
    const source = game.objects.get(resolution.source);
    return source !== undefined && counterCount(source, str(effect.counter_type)) >= amountOf(resolution, effect);
  }
  if (!DONE_TO_WHAT_IS_THERE.has(kind) || spec == null || flag(effect.is_targeted)) return true;
  if (flag(spec.remembered) || flag(spec.source_only) || flag(spec.up_to) || flag(spec.linked_to_source)) return true;
  const wanted = spec.count == null ? 1 : typeof spec.count === "number" ? spec.count : Math.max(1, valueOf(resolution, spec.count));
  // "You may reveal a creature card from among them": one of those just looked at has to be one.
  if (flag(spec.from_pile)) return fromPile(resolution, { ...effect, targets: { ...spec, count: null } }).length >= wanted;
  const there = matchHooks().find(game, spec, { source: resolution.source, controller, remembered: resolution.remembered });
  // CR 701.21a: a player can sacrifice only what they control, whether or not the text says "you control".
  return (kind === EK.SACRIFICE ? there.filter((o) => o.controller === controller && canBeSacrificed(game, o, controller)) : there).length >= wanted;
}

/** "That player sacrifices a creature. If the player can't, ...": by whoever is told to (CR 609.3). */
function couldBeDone(resolution: Resolution, effect: Effect): boolean {
  const told = effect.players == null ? [resolution.controller] : playersOf(resolution, effect);
  return told.every((pid) => {
    const saved = resolution.controller;
    resolution.controller = pid;
    try {
      return canBeDone(resolution, { ...effect, players: null } as Effect);
    } finally {
      resolution.controller = saved;
    }
  });
}

/**
 * "You may pay {1} and discard a card": each part, up to one that gives the
 * player something the rest may use ("draw a card, then discard a card").
 */
function allCanBeDone(resolution: Resolution, effects: readonly Effect[]): boolean {
  for (const effect of effects) {
    if (!canBeDone(resolution, effect)) return false;
    if (!GIVES_UP.has(num(effect.kind))) return true;
  }
  return true;
}
const GIVES_UP: ReadonlySet<number> = new Set(
  ["PAY_COST", "SACRIFICE", "DISCARD", "EXILE", "REVEAL", "LOSE_LIFE"].map((name) => ir(`EffectKind.${name}`)),
);

/** "That player may ...", "each player may ...": those named each choose, in turn order (CR 101.4), and carry it out as "you" (CR 608.2d). */
function anotherPlayerMay(resolution: Resolution, effect: Effect): void {
  const game = resolution.game;
  resolution.didIt = false;
  const asked = playersOf(resolution, effect);
  // "That player may have you draw a card": they choose, you do it.
  const have = list(effect.keywords).includes("have");
  const did = new Set<PlayerId>();
  // "Each opponent may sacrifice a permanent that shares a card type with *it*": for each, the one named before.
  const it = list(effect.children).some((child) => list(child.targets?.shares_with).some((reference) => flag(reference.remembered))) ? resolution.remembered : null;
  // "If a creature card was discarded this way": by any of them.
  const before = resolution.remembered;
  const all = new Set<ObjectId>();
  const ways = new Map<string, readonly ObjectId[]>();
  onTheSameTargets(resolution, list(effect.children), (again) => {
    for (const pid of asked) {
      if (it !== null) resolution.remembered = it;
      const [last, done] = [resolution.remembered, new Map(resolution.doneThisWay)];
      const agent = agentOf(game, pid);
      const saved = resolution.controller;
      if (!have) resolution.controller = pid;
      try {
        // CR 608.2d: with an empty hand they can't choose to discard (Apathy).
        if (!allCanBeDone(resolution, list(effect.children))) continue;
        if (agent?.chooseOptional !== undefined && !agent.chooseOptional(game, pid, effect)) continue;
        resolution.didIt = true;
        did.add(pid);
        asThatPlayer(resolution, pid, again); // "any opponent may have it deal 4 damage to them"
        if (asked.length > 1 && resolution.remembered !== last) for (const id of resolution.remembered) all.add(id);
        for (const [way, ids] of resolution.doneThisWay) if (done.get(way) !== ids) ways.set(way, [...(ways.get(way) ?? []), ...ids]);
      } finally {
        resolution.controller = saved;
      }
    }
  });
  if (all.size > 0) resolution.remembered = [...all];
  else if (it !== null) resolution.remembered = before;
  for (const [way, ids] of ways) resolution.doneThisWay.set(way, ids);
  resolution.whoDid = did;
}

/**
 * "... unless that player pays {1}." With no agent the default is to pay,
 * so tax effects don't flatter the deck under test.
 */
registerExecutor(ir("EffectKind.UNLESS_PAYS"), (resolution, effect) => {
  const game = resolution.game;
  const payers = playersOf(resolution, effect);
  // "Counter target spell unless its controller pays {X}": this spell's X.
  const cost = effect.pay_cost == null ? null : withX(settledCost(resolution, effect.pay_cost, list(effect.children)[0]), xOf(resolution));
  let paid = payers.length > 0;
  // "Each opponent loses 3 life unless that player discards a card": each is "that player" in turn.
  const eachInTurn = num(effect.players?.scope) === PS.EACH_OPPONENT || num(effect.players?.scope) === PS.EACH_PLAYER;
  onTheSameTargets(resolution, list(effect.children), (again) => {
    if (payers.length === 0) again();
    for (const pid of payers) {
      const agent = agentOf(game, pid);
      const willing = cost != null && canPayCost(game, pid, cost, { source: resolution.source }) && (agent?.choosePay === undefined || agent.choosePay(game, pid, cost, effect));
      // A failed payment must not waive the effect.
      if (willing && payCost(game, pid, cost, { source: resolution.source })) continue;
      paid = false;
      if (eachInTurn) asThatPlayer(resolution, pid, again);
      else again();
    }
  });
  resolution.didIt = paid; // "Counter target spell unless its controller pays {2}. If they do, surveil 2."
});

const doNothing: Executor = () => {};
/** Nothing; but "Choose target creature." / "Choose target opponent." spends its target and names it for what follows. */
registerExecutor(ir("EffectKind.NOTHING"), (resolution, effect) => {
  if (list(effect.keywords).includes("chooses one")) {
    // "Choose a creature you control" (the parser's `CHOOSES_ONE`): "that creature" from here on.
    resolution.remembered = objectsOf(resolution, effect).map((o) => o.id);
    resolution.didIt = resolution.remembered.length > 0;
    return;
  }
  if (!isTargeted(effect)) return;
  if (effect.targets != null) objectsOf(resolution, effect);
  else playersOf(resolution, effect);
});
// A static ability read by the trigger collector rather than resolved.
registerExecutor(ir("EffectKind.EXTRA_TRIGGER"), doNothing);

// -- cards and zones ------------------------------------------------------------------------

/** "Up to two cards": the player says how many (CR 107.1c); all of them unless they say otherwise. */
function howManyUpTo(game: Game, pid: PlayerId, effect: Effect, most: number): number {
  const agent = agentFor(game, pid) as { chooseUpTo?(g: Game, p: PlayerId, e: Effect, most: number): number } | null;
  const said = agent?.chooseUpTo?.(game, pid, effect, most) ?? most;
  return Math.max(0, Math.min(most, Math.trunc(said)));
}

registerExecutor(ir("EffectKind.DRAW"), (resolution, effect) => {
  const count = amountOf(resolution, effect);
  // "Each player draws a card for each creature card in their graveyard."
  for (const pid of playersOf(resolution, effect)) {
    const most = amountFor(resolution, effect, pid, count);
    draw(resolution.game, pid, list(effect.keywords).includes("up to") ? howManyUpTo(resolution.game, pid, effect, most) : most);
  }
});

registerExecutor(ir("EffectKind.MILL"), (resolution, effect) => {
  const once = amountOf(resolution, effect);
  const game = resolution.game;
  const milled: ObjectId[] = [];
  for (const pid of playersOf(resolution, effect)) {
    const count = amountFor(resolution, effect, pid, once);
    const top = player(game, pid).library.slice(0, Math.max(0, count));
    mill(game, pid, count, { source: resolution.source });
    // The milled cards, as the objects they became, are the pile "from among them".
    for (const id of top) {
      const obj = latestObject(game.objects, id);
      if (obj !== undefined && obj.zone === Zone.GRAVEYARD) milled.push(obj.id);
    }
  }
  resolution.pile = milled;
  resolution.pileDivided = false;
});

registerExecutor(ir("EffectKind.DESTROY"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) {
    destroy(resolution.game, obj, { source: resolution.source, regenerate: !resolution.unregenerable });
  }
});

/**
 * Exile, and for an "until" exile arrange the return (CR 610.3). Python
 * `_do_exile`.
 */
registerExecutor(ir("EffectKind.EXILE"), (resolution, effect) => {
  const game = resolution.game;
  const untilSourceLeaves = num(effect.duration) === Duration.WHILE_SOURCE_PERSISTS;
  // CR 610.3a, 610.3b: the named event already happened - never exiled.
  if (untilSourceLeaves && !sourceIsOnTheBattlefield(resolution)) return;
  const returning: ObjectId[] = [];
  const keywords = list(effect.keywords);
  // CR 406.3: "exile it face down".
  const faceDown = keywords.includes("face down");
  // F78: "<player> exiles the top N cards of their library" names no object: the cards are
  // each such player's top N (CR 406.3, 401), never the source the empty filter falls back to.
  if (effect.targets == null && effect.players != null && effect.from_zone != null && num(effect.from_zone) === Zone.LIBRARY) {
    const exiled: ObjectId[] = [];
    for (const pid of playersOf(resolution, effect)) {
      const n = Math.max(0, amountFor(resolution, effect, pid, amountOf(resolution, effect)));
      for (const id of player(game, pid).library.slice(0, n)) {
        const obj = game.objects.get(id);
        if (obj !== undefined) exiled.push(exile(game, obj, { source: resolution.source, linkId: linkOf(resolution), faceDown }).id);
      }
    }
    if (exiled.length > 0) resolution.remembered = exiled;
    resolution.pile = exiled; // "from among them", "the rest"
    resolution.pileDivided = false;
    resolution.revealed = null;
    return;
  }
  const exiledNow: ObjectId[] = [];
  for (const obj of objectsOf(resolution, effect)) {
    const exiled = exile(game, obj, { source: resolution.source, linkId: linkOf(resolution), faceDown });
    exiledNow.push(exiled.id);
    if (untilSourceLeaves) returning.push(exiled.id);
    if (keywords.includes(WARPED)) {
      // CR 702.185a: its owner may cast it once this turn has ended.
      exiled.playableFromHereBy = exiled.owner;
      exiled.playableFace = exiled.faceIndex;
      exiled.playableFromTurn = game.turn + 1;
    }
  }
  if (num(effect.targets?.from_top) > 0 && !flag(effect.targets?.from_pile)) {
    resolution.pile = exiledNow;
    resolution.pileDivided = false;
    resolution.revealed = null;
  }
  if (returning.length > 0) returnWhenTheSourceLeaves(resolution, returning);
});

function sourceIsOnTheBattlefield(resolution: Resolution): boolean {
  const source = resolution.game.objects.get(resolution.source);
  return source !== undefined && isPermanent(source);
}

/**
 * The second one-shot effect of an "until" exile (CR 610.3). DIVERGENCE (as
 * Python): set up as a delayed triggered ability (CR 603.7), so the return
 * uses the stack; what returns, when and to whom is right.
 */
function returnWhenTheSourceLeaves(resolution: Resolution, exiled: readonly ObjectId[]): void {
  const allZones = Object.values(Zone).filter((z) => typeof z === "number") as number[];
  createDelayedTrigger(
    resolution,
    {
      $: "TriggerCondition",
      event_kinds: { $set: [EventKind.LEAVES_BATTLEFIELD] },
      // Matched on last known information (CR 603.6e).
      subject: { $: "ObjectFilter", specific: [resolution.source], zones: { $set: [] } },
      functions_in: { $set: allZones },
      uses_last_known_information: true,
      text: "when the exiling permanent leaves the battlefield",
    },
    [
      {
        $: "Effect",
        kind: ir("EffectKind.PUT_ONTO_BATTLEFIELD"),
        targets: { $: "ObjectFilter", specific: exiled.slice(), zones: { $set: [Zone.EXILE] } },
        // CR 610.3c: under its owner's control.
        under_owners_control: true,
        text: "return the exiled card to the battlefield",
      },
    ],
  );
}

/** What each remembered object has become within this resolution (CR 400.7). */
function currentIncarnations(resolution: Resolution): ObjectId[] {
  const game = resolution.game;
  const out: ObjectId[] = [];
  for (const id of resolution.remembered) {
    const obj = latestObject(game.objects, id);
    if (obj !== undefined) out.push(obj.id);
  }
  return out;
}

/**
 * CR 603.7: set up an ability that fires later. CR 610.2: creating it is all
 * the one-shot effect does. CR 603.7c: it remembers what this resolution
 * was talking about, as those objects are now.
 */
/**
 * "Return this card to the battlefield at the beginning of the next end step"
 * (Gift of Immortality): the card this resolution can find now (CR 400.7e-f),
 * which the delayed ability then follows.
 */
function withThisCardSettled(resolution: Resolution, effects: readonly Effect[]): readonly Effect[] {
  const source = resolution.game.objects.get(resolution.source);
  const card = source !== undefined && isLive(source) ? undefined : whatTheSourceBecame(resolution);
  if (card === undefined) return effects;
  const settle = (effect: Effect): Effect => ({
    ...effect,
    ...(flag(effect.targets?.source_only) && MOVES_THE_CARD.has(num(effect.kind)) ? { targets: { $: "ObjectFilter" as const, specific: [card.id], zones: { $set: [card.zone] as never } } } : {}),
    ...(list(effect.children).length > 0 ? { children: list(effect.children).map(settle) } : {}),
  });
  return effects.map(settle);
}

export function createDelayedTrigger(
  resolution: Resolution,
  trigger: TriggerCondition,
  effects: readonly Effect[],
  options: { repeating?: boolean; remembered?: readonly ObjectId[]; x?: number } = {},
): void {
  resolution.game.delayedTriggers.push(
    delayedTrigger(trigger, withX(withThisCardSettled(resolution, effects), options.x ?? xOf(resolution)), resolution.controller, resolution.source, {
      repeating: options.repeating ?? false,
      remembered: options.remembered ?? currentIncarnations(resolution),
    }),
  );
}

const SETTLED_WHEN_CREATED: ReadonlySet<number> = new Set([PS.REMEMBERED_CONTROLLER, PS.REMEMBERED_OWNER, PS.CHOSEN_PLAYER] as number[]);

/**
 * "Its controller may draw up to two cards at the beginning of the next
 * turn's upkeep" (Arcane Denial): that player is settled as the delayed
 * trigger is created (CR 603.7c), up to the first instruction that acts on
 * something of its own, whose "its controller" a later one would mean.
 */
function withPlayersSettled(resolution: Resolution, effects: readonly Effect[]): Effect[] {
  const settle = <T>(node: T): T => {
    if (node === null || typeof node !== "object") return node;
    if (Array.isArray(node)) return node.map(settle) as T;
    const out = Object.fromEntries(Object.entries(node).map(([k, v]) => [k, settle(v)])) as Record<string, unknown>;
    if (out.$ !== "PlayerFilter" || !SETTLED_WHEN_CREATED.has(num(out.scope as never))) return out as T;
    const [pid] = playersOf(resolution, { $: "Effect", kind: ir("EffectKind.NOTHING"), players: out } as unknown as Effect);
    return (pid === undefined ? out : { $: "PlayerFilter", scope: PS.SPECIFIC, specific: pid }) as T;
  };
  const isNew = (effect: Effect): boolean => actsOnSomethingNew(effect) || [...list(effect.children), ...list(effect.otherwise)].some(isNew);
  const until = effects.findIndex(isNew);
  return effects.map((effect, i) => (until === -1 || i < until ? settle(effect) : effect));
}

const ABOUT_THE_CASTING: ReadonlySet<number> = new Set([ir("ConditionKind.WAS_KICKED"), ir("ConditionKind.ALTERNATIVE_COST_PAID")]);

/**
 * What only this resolution knows, worked out as the delayed trigger is
 * created: "for each creature card put into your graveyard this way" (Song of
 * Blood), "if this spell was kicked" (Vigorous Charge), whose spell is gone by
 * the time it triggers. What its own instructions do "this way" is its own.
 */
function withThisWaySettled<T>(resolution: Resolution, node: T): T {
  if (node === null || typeof node !== "object") return node;
  if (Array.isArray(node)) {
    const until = node.findIndex((each) => (each as { $?: string } | null)?.$ === "Effect" && actsOnSomethingNew(each as Effect));
    return node.map((each, i) => (until === -1 || i <= until ? withThisWaySettled(resolution, each) : each)) as T;
  }
  const { $: what, kind, filter } = node as { $?: string; kind?: unknown; filter?: ObjectFilter | null };
  if (what === "Value" && str(filter?.this_way) !== "") return { $: "Value", constant: valueOf(resolution, node as unknown as Value) } as T;
  if (what === "Condition" && ABOUT_THE_CASTING.has(num(kind as never))) {
    const always = { $: "Condition", kind: ir("ConditionKind.ALWAYS") };
    const held = conditionHolds(resolution, { $: "Effect", kind: ir("EffectKind.NOTHING"), condition: node } as unknown as Effect);
    return (held ? always : { $: "Condition", kind: ir("ConditionKind.NOT"), operands: [always] }) as T;
  }
  return Object.fromEntries(Object.entries(node).map(([k, v]) => [k, withThisWaySettled(resolution, v)])) as T;
}

/** CR 603.7: "at the beginning of the next end step, sacrifice it". */
registerExecutor(ir("EffectKind.DELAYED_TRIGGER"), (resolution, effect) => {
  for (const written of list(effect.granted_abilities) as Ability[]) {
    const own = withThisWaySettled(resolution, written);
    // "When you next cast a creature spell this turn, that creature ...": a whole
    // triggered ability of its own, whose "it" is what its condition names (CR 603.7c).
    const ability = { ...own, effects: withX(list(own.effects), xOf(resolution)) } as Ability;
    const delayed = delayedTrigger(aboutThese(own.trigger!, currentIncarnations(resolution)), list(ability.effects), resolution.controller, resolution.source, { repeating: flag(effect.repeats) });
    delayed.own = ability;
    if (num(effect.duration) === ir("Duration.END_OF_TURN")) delayed.lastTurn = resolution.game.turn;
    else if (num(effect.duration) !== 0) Object.assign(delayed, { duration: num(effect.duration), createdTurn: resolution.game.turn }); // "until your next turn"
    resolution.game.delayedTriggers.push(delayed);
  }
  if (effect.trigger == null) return;
  // CR 603.7c: "destroy that creature at end of combat" from a block trigger
  // is about the other creature in the block (the trigger event's source),
  // fixed now: what the delayed ability remembers. Python `_do_delayed_trigger`.
  const about = effect.targets != null && flag(effect.targets.trigger_source) ? objectsOf(resolution, effect).map((o) => o.id) : undefined;
  createDelayedTrigger(resolution, effect.trigger, withPlayersSettled(resolution, withThisWaySettled(resolution, list(effect.children))), {
    repeating: flag(effect.repeats),
    remembered: about,
    // "Add an amount of {C} equal to that spell's mana value" (Mana Drain): what it was as it left (CR 608.2h).
    x: constantOf(effect.amount ?? { $: "Value" }) === 0 ? undefined : countOf(resolution, effect),
  });
  // "At the beginning of that turn's end step" (Final Fortune): the extra turn just added, whenever it is taken.
  if (list(effect.keywords).includes("that-extra-turn")) (resolution.game.delayedTriggers.at(-1) as DelayedTrigger).extraTurnAt = resolution.game.extraTurns.length - 1;
  // "Whenever you cast a creature spell this turn" (CR 603.7b).
  if (num(effect.duration) === ir("Duration.END_OF_TURN")) (resolution.game.delayedTriggers.at(-1) as DelayedTrigger).lastTurn = resolution.game.turn;
});

const isAlways = (c: Condition | null | undefined): boolean => c == null || num(c.kind) === ir("ConditionKind.ALWAYS");

/** Whether what an "if you do" or "when you do" asks about was carried out. */
function wasDone(resolution: Resolution, effect: Effect): boolean {
  if (resolution.didIt === false) return false;
  // "If a card is exiled this way": something has to have been acted on.
  return isAlways(effect.condition) || resolution.remembered.length > 0;
}

/** "If you do, ...": the next instruction of this same resolution (CR 608.2c). */
registerExecutor(ir("EffectKind.IF_YOU_DO"), (resolution, effect) => {
  if (!wasDone(resolution, effect)) {
    skipTargets(resolution, list(effect.children));
    execute(resolution, list(effect.otherwise)); // "If you do or if you control a Dinosaur"
    return;
  }
  const done = resolution.didIt;
  execute(resolution, list(effect.children));
  resolution.didIt = done; // for an "if you don't" after it
});

/**
 * CR 603.12: a reflexive triggered ability - "when you do". It triggers
 * because the preceding action happened, inside this resolution, carrying
 * what was acted on (CR 603.12) on its event.
 */
registerExecutor(ir("EffectKind.REFLEXIVE_TRIGGER"), (resolution, effect) => {
  if (!wasDone(resolution, effect)) return;
  const ability: Ability = {
    $: "Ability",
    kind: ir("AbilityKind.TRIGGERED"),
    effects: withDieResult(withX(list(effect.children).slice(), xOf(resolution)), resolution.dieResults),
    text: effect.text || "when you do",
  };
  resolution.game.pendingTriggers.push(
    pendingTrigger(
      resolution.source,
      ability,
      // "When you do, destroy target creature that player controls": the
      // player this resolution is about goes with it.
      event(EventKind.ABILITY_TRIGGERED, {
        objectId: resolution.source,
        player: boundPlayer(resolution),
        amount: resolution.eventAmount,
        data: resolution.remembered.slice(),
        // "When damage is prevented this way, ... to that source's controller" (New Way Forward).
        ...(resolution.triggerEvent?.kind === EventKind.DAMAGE_PREVENTED
          ? { source: resolution.triggerEvent.source, sourceController: resolution.triggerEvent.sourceController }
          : {}),
      }),
      resolution.controller,
    ),
  );
});

/**
 * A requirement (CR 509.1c) that each creature acted on blocks the source if
 * able, for the effect's duration; pinned to these objects (CR 400.7).
 */
registerExecutor(ir("EffectKind.BLOCKS_SOURCE_IF_ABLE"), (resolution, effect) => {
  const game = resolution.game;
  const source = game.objects.get(resolution.source);
  if (source === undefined || source.zone !== Zone.BATTLEFIELD) return;
  for (const obj of objectsOf(resolution, effect)) {
    if (obj.zone !== Zone.BATTLEFIELD) continue;
    registerStandingRequirement(
      game,
      requirement(Act.BLOCK, {
        subject: { $: "ObjectFilter", specific: [obj.id] },
        counterpart: { $: "ObjectFilter", specific: [source.id] },
        source: source.id,
        controller: resolution.controller,
        text: effect.text || `${objectText(obj, characteristicsOf(game, obj).name)} blocks ${objectText(source, characteristicsOf(game, source).name)} if able`,
        duration: num(effect.duration),
        createdTurn: game.turn,
      }),
    );
  }
});

/** CR 701.49: venture into the dungeon, or into [quality] (701.49d), through dungeons.ts. */
registerExecutor(ir("EffectKind.VENTURE"), (resolution, effect) => {
  for (const playerId of playersOf(resolution, effect)) venture(resolution.game, playerId, effect.dungeon_quality ?? "");
});

/** CR 701.54: the Ring tempts each of these players (ring.ts). */
registerExecutor(ir("EffectKind.RING_TEMPTS"), (resolution, effect) => {
  for (const playerId of playersOf(resolution, effect)) tempt(resolution.game, playerId);
});

/** The Ring's third ability: the triggering attacker's blockers are sacrificed at end of combat (ring.ts). */
registerExecutor(ir("EffectKind.SACRIFICE_BLOCKERS_AT_END_OF_COMBAT"), (resolution) => {
  const e = (resolution.stackObject?.triggerEvent ?? null) as GameEvent | null;
  if (e === null) return;
  sacrificeBlockersAtEndOfCombat(resolution.game, e.objectId, resolution.controller);
});

/** CR 708.2a-b; CR 712.16 keeps a double-faced permanent face up (face_down.ts). */
registerExecutor(ir("EffectKind.TURN_FACE_DOWN"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) turnFaceDown(resolution.game, obj);
});

/**
 * CR 701.40a, 701.58a, 701.62a: manifest, cloak, or manifest dread - each
 * chosen card face down, one at a time; dread looks at two and manifests one.
 */
registerExecutor(ir("EffectKind.MANIFEST"), (resolution, effect) => {
  const game = resolution.game;
  const first = list(effect.keywords)[0];
  let how = first !== undefined ? str(first) : "Manifest";
  if (how.toLowerCase() === "manifest dread") {
    // CR 701.62a: whoever is told to ("the exiled card's owner manifests dread", Unidentified Hovership).
    const made = (effect.players == null ? [resolution.controller] : playersOf(resolution, effect)).map((pid) => manifestDread(game, pid)).filter((o) => o !== null);
    if (made.length > 0) resolution.remembered = made.map((o) => o.id);
    return;
  }
  how = how.toLowerCase() === "cloak" ? "Cloak" : "Manifest";
  // "Manifest the top card of your library, then put a +1/+1 counter on it."
  const made: ObjectId[] = [];
  // "Its controller manifests the top card of their library" (Reality Shift).
  for (const pid of effect.players == null ? [] : playersOf(resolution, effect)) {
    const top = game.objects.get(player(game, pid).library[0] ?? -1);
    const permanent = top === undefined ? null : manifest(game, pid, top, how);
    if (permanent !== null) made.push(permanent.id);
  }
  if (effect.players != null) {
    if (made.length > 0) resolution.remembered = made;
    return;
  }
  for (const obj of objectsOf(resolution, effect).slice()) {
    const permanent = manifest(game, resolution.controller, obj, how);
    if (permanent !== null) made.push(permanent.id);
  }
  if (made.length > 0) resolution.remembered = made;
});

/** CR 701.51b: open an Attraction, each its own opening (CR 701.51c), through attractions.ts. */
registerExecutor(ir("EffectKind.OPEN_ATTRACTION"), (resolution, effect) => {
  const count = countOf(resolution, effect);
  for (const playerId of playersOf(resolution, effect)) {
    for (let i = 0; i < Math.max(0, count); i += 1) openAttraction(resolution.game, playerId);
  }
});

/** CR 701.52a: roll to visit your Attractions; the roll is there for the rest of the ability (CR 706.4). */
registerExecutor(ir("EffectKind.ROLL_TO_VISIT"), (resolution, effect) => {
  for (const playerId of playersOf(resolution, effect)) resolution.dieResults = [rollToVisit(resolution.game, playerId)];
});

registerExecutor(EK.SACRIFICE, (resolution, effect) => {
  const game = resolution.game;
  if (!isPerPlayerSacrifice(effect)) {
    for (const obj of objectsOf(resolution, effect)) sacrifice(game, obj, { source: resolution.source, cause: resolution.controller });
    return;
  }
  // CR 701.21a, 608.2d: each player sacrifices their own, their choice.
  const scope = { source: resolution.source, controller: resolution.controller, remembered: resolution.remembered };
  const perPlayer = readsThatPlayer(effect.targets);
  const everything = perPlayer ? [] : matchHooks().find(game, effect.targets!, scope);
  const sacrificed: ObjectId[] = [];
  for (const pid of playersOf(resolution, effect)) {
    // "Each player sacrifices all permanents they control": "they" is each in turn.
    const theirs = (perPlayer ? matchHooks().find(game, effect.targets!, { ...scope, thatPlayer: pid }) : everything).filter(
      // CR 701.21a, 101.2: one that can't be sacrificed can't be the one chosen.
      (o) => o.controller === pid && canBeSacrificed(game, o, resolution.controller),
    );
    for (const obj of sacrificeChoice(resolution, effect, theirs, pid)) {
      sacrificed.push(obj.id);
      sacrifice(game, obj, { source: resolution.source, cause: resolution.controller });
    }
  }
  if (sacrificed.length > 0) resolution.remembered = sacrificed;
  if (sacrificed.length > 0 && list(effect.keywords).includes("exploit")) exploited(game, resolution.source);
});

/** CR 702.110b: this creature exploited one - itself, maybe, and then it's seen as it last was (CR 603.10a). */
function exploited(game: Game, source: ObjectId): void {
  const creature = game.objects.get(source);
  if (creature === undefined) return;
  const now = isLive(creature) ? creature.id : creature.supersededBy;
  emit(game, event(EventKind.EXPLOITED, { objectId: now, player: creature.controller, data: [creature.id] }));
}

/** What this player sacrifices: as many as said, their choice; else cheapest, then id. */
function sacrificeChoice(resolution: Resolution, effect: Effect, theirs: GameObject[], pid: PlayerId): GameObject[] {
  const spec = effect.targets!;
  const game = resolution.game;
  if (spec.count == null && flag(spec.up_to) && theirs.length > 0) return anyNumberOf(game, pid, effect, theirs);
  if (spec.count == null) return theirs;
  // "Sacrifices half the creatures they control" (Pox): of their own number.
  const wanted = readsThatPlayer(spec.count) ? asThatPlayer(resolution, pid, () => valueOf(resolution, spec.count!)) : valueOf(resolution, spec.count);
  if (wanted <= 0 || theirs.length === 0) return [];
  if (wanted >= theirs.length) return theirs;
  const agent = agentFor(game, pid) as ObjectChooser | null;
  if (agent?.chooseObjects !== undefined) {
    const picked = agent.chooseObjects(game, pid, effect, [...theirs], wanted) ?? [];
    const kept = theirs.filter((o) => picked.includes(o)).slice(0, wanted);
    if (kept.length === wanted) return kept;
  }
  return [...theirs]
    .sort((a, b) => charsManaValue(characteristicsOf(game, a)) - charsManaValue(characteristicsOf(game, b)) || a.id - b.id)
    .slice(0, wanted);
}

/**
 * "Each player chooses two creatures they control, then sacrifices the rest"; "choose up to one creature. Destroy the
 * rest" (the parser's `keep_some`): each child is a choice from `targets`, each player's made in turn order (CR 101.4,
 * 608.2d), and then what nobody chose goes at once. One permanent may be the artifact and the creature chosen both.
 */
registerExecutor(ir("EffectKind.KEEP_SOME"), (resolution, effect) => {
  const game = resolution.game;
  const scope = { source: resolution.source, controller: resolution.controller };
  const choosers = playersOf(resolution, effect);
  const theirOwn = list(effect.keywords).includes("their own");
  const pool = matchHooks().find(game, effect.targets!, scope).filter((o) => !theirOwn || choosers.includes(o.controller));
  const kept = new Set<GameObject>();
  for (const pid of choosers) {
    const theirs = pool.filter((o) => !theirOwn || o.controller === pid);
    for (const choice of list(effect.children)) for (const obj of keptOf(resolution, choice, theirs, pid)) kept.add(obj);
  }
  const counter = str(effect.counter_type);
  if (counter) for (const obj of kept) addCounters(game, obj, counter, 1, { source: resolution.source });
  const destroyed = list(effect.keywords).includes("destroyed");
  for (const obj of pool) {
    if (kept.has(obj)) continue;
    if (destroyed) destroy(game, obj, { source: resolution.source });
    else sacrifice(game, obj, { source: resolution.source, cause: resolution.controller });
  }
  resolution.remembered = [...kept].map((o) => o.id);
});

/** What this player keeps of one kind: as many as said, their choice; else the most expensive, then the oldest. */
function keptOf(resolution: Resolution, choice: Effect, theirs: readonly GameObject[], pid: PlayerId): GameObject[] {
  const game = resolution.game;
  const spec = choice.targets!;
  const wanted = valueOf(resolution, spec.count!);
  const what = { ...spec, count: null, up_to: false, at_random: false };
  const could = theirs.filter((o) => matchHooks().matches(game, o, what, { source: resolution.source, controller: resolution.controller }));
  if (flag(spec.at_random)) return atRandom(game, could, wanted);
  if (could.length <= wanted && !flag(spec.up_to)) return could;
  const picked = (agentFor(game, pid) as ObjectChooser | null)?.chooseObjects?.(game, pid, choice, [...could], wanted) ?? null;
  const said = picked === null ? [] : could.filter((o) => picked.includes(o)).slice(0, wanted);
  if (picked !== null && (flag(spec.up_to) || said.length === wanted)) return said;
  return [...could]
    .sort((a, b) => charsManaValue(characteristicsOf(game, b)) - charsManaValue(characteristicsOf(game, a)) || a.id - b.id)
    .slice(0, wanted);
}

registerExecutor(ir("EffectKind.RETURN_TO_HAND"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) bounce(resolution.game, obj, { source: resolution.source });
});

registerExecutor(ir("EffectKind.MOVE_ZONE"), (resolution, effect) => {
  // F62 (fixed in TS): the library is Zone 0, so Python's
  // `effect.zone or Zone.GRAVEYARD` sent it to the graveyard. Only a missing
  // destination means the graveyard.
  const destination = effect.zone == null ? Zone.GRAVEYARD : num(effect.zone);
  const objects = objectsOf(resolution, effect);
  revealIfSaid(resolution, effect, objects); // CR 701.20
  for (const obj of objects) moveObject(resolution.game, obj, destination as Zone, { toPlayer: obj.owner });
  // "Shuffle it into its owner's library" (CR 701.24a): each library a card
  // went into is shuffled, so it isn't left on the bottom.
  if (destination === Zone.LIBRARY && list(effect.keywords).includes("shuffle")) {
    const shuffled = new Set(objects.map((o) => o.owner));
    for (const pid of playersWhoseZoneIsShuffledIn(resolution, effect)) shuffled.add(pid);
    for (const owner of [...shuffled].sort((a, b) => a - b)) shuffleLibrary(resolution.game, owner);
  }
});

/**
 * "Shuffle your graveyard into your library" (Feldon's Cane): the library is
 * shuffled even when the graveyard is empty, and even when "this" isn't where
 * it was (CR 701.24c-d). Whose: each player told to shuffle in their own
 * cards, the owner of "this" or "it", and the players a whole-zone filter
 * names - you, your opponents, or each player for a bare "their graveyard".
 */
function playersWhoseZoneIsShuffledIn(resolution: Resolution, effect: Effect): PlayerId[] {
  const spec = effect.targets;
  if (spec == null) return [];
  if (targetsItsPlayer(effect)) return [...resolution.chosenPlayers];
  if (flag(effect.is_targeted)) return [];
  if (eachWithTheirOwn(effect)) return playersOf(resolution, effect);
  if (flag(spec.source_only) || flag(spec.remembered)) {
    const ids = flag(spec.source_only) ? [resolution.source] : resolution.remembered;
    return ids.flatMap((id) => resolution.game.objects.get(id)?.owner ?? []);
  }
  if (spec.count != null) return [];
  const zones = list((spec.zones as { $set?: number[] } | undefined)?.$set ?? []);
  if (zones.length === 0 || !zones.every((z) => z === Zone.GRAVEYARD || z === Zone.HAND)) return [];
  const relation = num(spec.owner ?? 0) || num(spec.controller ?? 0);
  const game = resolution.game;
  const alive = game.players.filter((p) => !p.hasLost).map((p) => p.id);
  if (relation === CR_YOU) return [resolution.controller];
  if (relation === CR_OPPONENT) return alive.filter((p) => p !== resolution.controller);
  const narrowed = Object.entries(spec).some(([k, v]) => !["$", "zones", "owner", "controller"].includes(k) && v != null && v !== false && v !== 0 && v !== "" && !(Array.isArray(v) && v.length === 0));
  return relation === 0 && !narrowed ? alive : [];
}
const CR_YOU = ir("ControllerRelation.YOU") as number;
const CR_OPPONENT = ir("ControllerRelation.OPPONENT") as number;

function revealIfSaid(resolution: Resolution, effect: Effect, objects: readonly GameObject[]): void {
  if (!list(effect.keywords).includes("reveal")) return;
  show(resolution, objects.map((o) => o.id));
}

/** Reveal these (CR 701.20a), and remember that this resolution did. */
function show(resolution: Resolution, ids: readonly ObjectId[]): void {
  for (const id of ids) emit(resolution.game, event(EventKind.REVEALED, { objectId: id, player: resolution.game.objects.get(id)!.owner }));
  resolution.shown.push(...ids);
}

/** The cards in a player's hand that a discard's words describe ("a creature card", "all nonland cards"). */
function describedInHand(resolution: Resolution, effect: Effect, pid: PlayerId): GameObject[] {
  const { game, source } = resolution;
  const loose = { ...effect.targets!, zones: { $set: [] }, count: null, up_to: false };
  return player(game, pid)
    .hand.map((id) => game.objects.get(id)!)
    .filter((obj) => matchHooks().matches(game, obj, loose, { source, controller: pid, thatPlayer: pid }));
}

/** Which of them this player discards (CR 701.9b): all of them, the number said, or up to it; their choice. */
function describedDiscard(resolution: Resolution, effect: Effect, pid: PlayerId): GameObject[] {
  const game = resolution.game;
  const spec = effect.targets!;
  let theirs = describedInHand(resolution, effect, pid);
  if (flag(spec.at_random)) theirs = atRandom(game, theirs, theirs.length); // "discards a creature card at random"
  if (spec.count == null) {
    if (!flag(spec.up_to)) return theirs;
    const said = anyNumberOf(game, pid, effect, theirs);
    return flag(spec.at_random) ? theirs.slice(0, said.length) : said; // how many is theirs to say, not which
  }
  const wanted = Math.min(Math.max(0, valueOf(resolution, spec.count)), theirs.length);
  if (wanted === 0 || (wanted === theirs.length && !flag(spec.up_to))) return theirs.slice(0, wanted);
  const agent = agentFor(game, pid) as ObjectChooser | null;
  if (flag(spec.at_random) && !flag(spec.up_to)) return theirs.slice(0, wanted);
  const picked = agent?.chooseObjects?.(game, pid, effect, [...theirs], wanted) ?? null;
  const kept = picked === null ? [] : theirs.filter((o) => picked.includes(o)).slice(0, wanted);
  if (picked !== null && (kept.length === wanted || flag(spec.up_to))) return kept;
  return theirs.slice(-wanted);
}

/** This player discards this many cards, their choice of each unless at random. Returns the cards, as they were in hand. */
function discardCards(resolution: Resolution, pid: PlayerId, count: number, atRandom = false): GameObject[] {
  const game = resolution.game;
  const hand = player(game, pid).hand;
  const agent = agentOf(game, pid);
  const cards: GameObject[] = [];
  if (!canDiscard(game, pid, resolution.controller)) return cards;
  for (let i = 0; i < count && hand.length > 0; i += 1) {
    const last = hand[hand.length - 1]!;
    const choice = atRandom
      ? hand[randrange(game.rng, hand.length)]!
      : agent?.chooseDiscard !== undefined ? agent.chooseDiscard(game, pid) : last;
    const obj = game.objects.get(choice) ?? game.objects.get(last)!;
    cards.push(obj);
    discard(game, obj, { source: resolution.source });
  }
  return cards;
}

/**
 * CR 701.50: its controller - now, or as it last was - draws N, discards N,
 * and puts a +1/+1 counter on it for each nonland card discarded. Connive 0
 * is no event (CR 701.50e). Several connive one after another (CR 701.50c).
 */
registerExecutor(ir("EffectKind.CONNIVE"), (resolution, effect) => {
  const game = resolution.game;
  const times = amountOf(resolution, effect);
  if (times <= 0) return;
  for (const obj of objectsOf(resolution, effect)) {
    draw(game, obj.controller, times);
    const nonland = discardCards(resolution, obj.controller, times).filter((card) => !isLand(printedCharacteristics(game, card))).length;
    if (nonland > 0 && isLive(obj)) addCounters(game, obj, "+1/+1", nonland, { source: resolution.source });
    emit(game, event(EventKind.CONNIVED, { objectId: obj.id, player: obj.controller }));
  }
});

registerExecutor(ir("EffectKind.DISCARD"), (resolution, effect) => {
  const game = resolution.game;
  const once = amountOf(resolution, effect);
  // "discards two cards at random" (Hymn to Tourach): the game picks, not the player.
  const atRandom = list(effect.keywords).includes("at random");
  const discarded: ObjectId[] = [];
  for (const pid of playersOf(resolution, effect)) {
    if (!canDiscard(game, pid, resolution.controller)) continue; // "can't cause you to discard cards" (CR 101.2)
    if (effect.targets != null) {
      for (const obj of describedDiscard(resolution, effect, pid)) {
        discarded.push(obj.id);
        discard(game, obj, { source: resolution.source });
      }
      continue;
    }
    discarded.push(...discardCards(resolution, pid, amountFor(resolution, effect, pid, once), atRandom).map((o) => o.id));
  }
  // CR 608.2: "if you discarded a nonland card this way".
  if (discarded.length > 0) resolution.remembered = discarded;
});

// -- tokens and emblems (CR 111, 114) ----------------------------------------------------

/** `keywords` of a CREATE_TOKEN whose token enters attached to `targets` (the parser's `clauses.ATTACHED_TO`). */
const ATTACHED_TO = "attached to";

/** CR 111.1-2: create tokens for whoever the effect says; "them" names what was made (CR 608.2c). */
registerExecutor(ir("EffectKind.CREATE_TOKEN"), (resolution, effect) => {
  if (effect.token == null) return;
  const game = resolution.game;
  const count = countOf(resolution, effect);
  const spec = tokenSizeNow(resolution, effect.token);
  // CR 707.2: a token copy is built from the copiable values of each object copied.
  let cards: (unknown | null)[] = [null];
  if (spec.copy_of != null) cards = copyOriginals(resolution, effect).map((original) => copyTokenCard(game, original, spec, effect.copy_except ?? null));
  const made: ObjectId[] = [];
  const named = spec.attacking_player != null ? playersOf(resolution, { ...effect, players: spec.attacking_player }) : null;
  // "Create a Wicked Role token attached to target creature": onto each of those, or not at all.
  const hosts = list(effect.keywords).includes(ATTACHED_TO) ? objectsOf(resolution, effect) : null;
  for (const pid of playersOf(resolution, effect)) {
    if (hosts !== null) {
      for (const host of hosts) {
        const onto = (token: GameObject): boolean => mayBeAttachedTo(game, token, host) && attach(game, token, host);
        made.push(...createTokens(game, spec, pid, count, { source: resolution.source, onto }).map((t) => t.id));
      }
      continue;
    }
    // "Each player creates a 1/1 Cat for each untapped Forest they control."
    const theirs = constantOf(effect.amount ?? { $: "Value" }) !== null ? count : Math.max(0, amountFor(resolution, effect, pid, count));
    // "... tapped and attacking that player" (CR 508.4): that one player, if
    // it's an opponent the token can attack; else it isn't attacking. Python `_do_create_token`.
    const defender = named === null ? undefined : named.length === 1 && opponents(game, pid).includes(named[0]!) ? named[0]! : NO_PLAYER;
    for (const card of cards) {
      const asItEnters = list(effect.copy_except?.enters_with).length > 0 ? (token: GameObject): void => entersWithAsACopy(game, token, effect) : undefined;
      const created = createTokens(game, spec, pid, theirs, {
        source: resolution.source,
        ...(card !== null ? { card } : {}),
        ...(defender !== undefined ? { defender } : {}),
        ...(asItEnters !== undefined ? { asItEnters } : {}),
      });
      for (const token of created) recordLink(game, resolution.source, token.id, linkOf(resolution)); // CR 607.2c
      made.push(...created.map((t) => t.id));
    }
  }
  if (made.length > 0) resolution.remembered = made;
});

/**
 * CR 701.47a: "amass Orcs 2". The number is read first: "that spell's mana
 * value" is still about the spell once there's a token (Saruman, the White Hand).
 */
registerExecutor(ir("EffectKind.AMASS"), (resolution, effect) => {
  const game = resolution.game;
  const subtype = (effect.keywords as readonly string[])[0]!;
  const once = amountOf(resolution, effect);
  const chosen: ObjectId[] = [];
  for (const pid of playersOf(resolution, effect)) {
    const amount = amountFor(resolution, effect, pid, once);
    const armies = () =>
      permanents(game, pid).filter((o) => {
        const chars = characteristicsOf(game, o);
        return isCreature(chars) && hasSubtype(chars, "Army");
      });
    if (armies().length === 0) {
      const zero = { $: "Value", constant: 0 } as unknown as Value;
      const spec = { $: "TokenSpec", types: CardType.CREATURE, subtypes: [subtype, "Army"], colors: Color.BLACK, power: zero, toughness: zero } as unknown as TokenSpec;
      createTokens(game, spec, pid, 1, { source: resolution.source });
    }
    const choices = armies(); // none if the token couldn't be made
    const picked = choices.length > 1 ? ((agentFor(game, pid) as ObjectChooser | null)?.chooseObjects?.(game, pid, effect, [...choices], 1) ?? null) : null;
    const army = choices.find((o) => picked?.includes(o)) ?? choices[0];
    if (army === undefined) continue;
    if (amount > 0) addCounters(game, army, "+1/+1", amount, { source: resolution.source });
    if (!hasSubtype(characteristicsOf(game, army), subtype)) {
      const becomes = { $: "Effect", kind: ir("EffectKind.ADD_TYPE"), targets: { $: "ObjectFilter", remembered: true }, keywords: [subtype], text: effect.text } as unknown as Effect;
      resolution.remembered = [army.id];
      execute(resolution, [becomes]);
    }
    chosen.push(army.id); // CR 701.47c: "the amassed Army", whether or not it got counters
  }
  resolution.remembered = chosen;
});

/** CR 608.2h: an X/X token's size is worked out as the effect resolves, then fixed. */
function tokenSizeNow(resolution: Resolution, spec: TokenSpec): TokenSpec {
  const changes: Partial<TokenSpec> = {};
  for (const name of ["power", "toughness"] as const) {
    const value = spec[name];
    if (value != null && constantOf(value) === null) changes[name] = { $: "Value", constant: valueOf(resolution, value) };
  }
  return Object.keys(changes).length > 0 ? { ...spec, ...changes } : spec;
}

/** The objects a "token that's a copy of ..." copies (cr702_cost_keyword_rules.copy_originals). */
function copyOriginals(resolution: Resolution, effect: Effect): GameObject[] {
  const spec = effect.token!.copy_of!;
  if (flag(spec.source_only)) {
    const obj = resolution.game.objects.get(resolution.source); // CR 608.2h: as it last existed
    return obj !== undefined ? [obj] : [];
  }
  return objectsOf(resolution, { ...effect, targets: spec });
}

/**
 * CR 114.2: "[player] gets an emblem with [ability]". As in Python, not in
 * the executor table: there is no CREATE_EMBLEM effect kind yet.
 */
export function doCreateEmblem(resolution: Resolution, effect: Effect): void {
  for (const pid of playersOf(resolution, effect)) {
    createEmblem(resolution.game, pid, list(effect.granted_abilities), { text: effect.text ?? "" });
  }
}

/** CR 607.1: the link id of the ability resolving; zero for a spell. */
export function linkOf(resolution: Resolution): number {
  return num(resolution.stackObject?.ability?.link_id ?? 0);
}

// -- prohibitions and rule overrides from resolved spells (CR 101.1-2, 611.2b) -----------

/** A standing prohibition with its duration; pinned to what was targeted or named now. */
registerExecutor(ir("EffectKind.RESTRICTION"), (resolution, effect) => {
  if (!whileItsSourceStarts(resolution, num(effect.duration))) return; // CR 611.2b
  // "Target player can't cast spells this turn": read once, the cursor moves on.
  const chosen = targetsAPlayer(effect) ? playersOf(resolution, effect) : null;
  let pinnedObjects: ObjectFilter | null = null;
  if (isTargeted(effect) && !targetsAPlayer(effect)) {
    const found = objectsOf(resolution, effect).map((o) => o.id);
    if (found.length === 0) return;
    pinnedObjects = { $: "ObjectFilter", specific: found, zones: { $set: [] } };
  }
  for (let restriction of list(effect.restrictions)) {
    if (num(restriction.act) === Act.BE_COUNTERED && keepsItsSpellSafe(resolution, restriction.subject ?? effect.targets ?? null)) continue;
    if (pinnedObjects !== null && (restriction.subject == null || irEqual(restriction.subject, effect.targets))) {
      restriction = { ...restriction, subject: pinnedObjects };
    }
    // "That creature can't block": which one is known only now, and nothing could answer it later.
    const subject = namedNow(resolution, effect, restriction.subject ?? effect.targets ?? null);
    const counterpart = namedNow(resolution, effect, restriction.counterpart ?? null);
    if (subject === "nothing" || counterpart === "nothing") continue;
    restriction = { ...restriction, subject, counterpart };
    const players = restriction.players ?? effect.players ?? null;
    const pinned = chosen ?? (players !== null ? referredPlayers(resolution, { ...effect, players }) : null);
    if (pinned !== null) {
      // "That player can't ...": named now, since nothing could answer it later.
      for (const pid of pinned) {
        registerRestrictionFrom(resolution, effect, { ...restriction, players: { $: "PlayerFilter", scope: PS.SPECIFIC as never, specific: pid } });
      }
      continue;
    }
    registerRestrictionFrom(resolution, effect, restriction);
  }
});

/** A filter that refers to what this resolution acted on or was triggered by, or to "that player", as what it means now; others as they are. */
function namedNow(resolution: Resolution, effect: Effect, spec: ObjectFilter | null): ObjectFilter | null | "nothing" {
  if (spec === null) return spec;
  if (!(flag(spec.remembered) || flag(spec.trigger_source) || flag(spec.from_pile))) {
    // "Creatures target player controls can't block this turn": whose is settled now, for as long as it lasts.
    if (!readsThatPlayer(spec)) return spec;
    const whose = boundPlayer(resolution);
    return whose === NO_PLAYER ? "nothing" : aboutPlayer(spec, whose);
  }
  const found = objectsOf(resolution, { ...effect, targets: spec, is_targeted: false, same_target: false } as Effect).map((o) => o.id);
  return found.length === 0 ? "nothing" : { $: "ObjectFilter", specific: found, zones: { $set: [] } };
}

/**
 * "Spend this mana only to cast a creature spell of the chosen type, and that
 * spell can't be countered" (Cavern of Souls): said by the mana ability, about
 * the spell this mana will be spent on (CR 106.6), so the mana carries it.
 */
function keepsItsSpellSafe(resolution: Resolution, subject: ObjectFilter | null): boolean {
  if (subject === null || !flag(subject.remembered) || resolution.manaAdded.length === 0) return false;
  tagMana(resolution.game, resolution.manaAdded, { source: resolution.source, text: ITS_SPELL_IS_SAFE });
  return true;
}

function registerRestrictionFrom(resolution: Resolution, effect: Effect, restriction: Restriction): void {
  registerStanding(resolution.game, {
    $: "Restriction",
    act: restriction.act,
    subject: restriction.subject ?? effect.targets ?? null,
    players: restriction.players ?? effect.players ?? null,
    source: resolution.source,
    controller: resolution.controller,
    counterpart: restriction.counterpart ?? null,
    text: restriction.text || effect.text || "",
    duration: num(effect.duration),
    created_turn: resolution.game.turn,
  });
}

/** Switch a rule off for a duration (CR 101.1); a rule the engine can't name is logged. */
registerExecutor(ir("EffectKind.SUSPEND_RULE"), (resolution, effect) => {
  if (!effect.rule) return;
  if (!(Object.values(Rule) as string[]).includes(effect.rule)) {
    logRecord(resolution.game, `cannot suspend CR ${effect.rule}: not a rule this engine can switch off`, { kind: "unimplemented" });
    return;
  }
  registerOverride(resolution.game, {
    rule: effect.rule as Rule,
    subject: effect.targets ?? null,
    players: effect.players ?? null,
    source: resolution.source,
    controller: resolution.controller,
    text: effect.text ?? "",
    duration: num(effect.duration),
    createdTurn: resolution.game.turn,
  });
});

// -- dice (CR 706) ---------------------------------------------------------------------------

/** Roll a die with `sides` faces (CR 706.1); 1..sides. */
export function rollDie(game: Game, playerId: PlayerId, sides: number): number {
  if (sides < 1) return 0;
  const result = randint(game.rng, 1, sides);
  logRecord(game, `${player(game, playerId).name} rolls ${result} on a d${sides}`, { kind: "dice", player: playerId });
  return result;
}

export function rollDice(game: Game, playerId: PlayerId, count: number, sides: number): number[] {
  const results = Array.from({ length: Math.max(0, count) }, () => rollDie(game, playerId, sides)); // CR 107.1b
  if (results.length > 0) emit(game, event(EventKind.DICE_ROLLED, { player: playerId, amount: results.length }));
  return results;
}

interface DieOutcome {
  readonly low: number;
  readonly high?: number;
  readonly effects?: readonly Effect[];
}
const covers = (o: DieOutcome, result: number): boolean => result >= o.low && ((o.high ?? 0) <= 0 || result <= o.high!);

/** Roll, drop ignored rolls (CR 706.6), add modifiers (CR 706.2), and run the results table (CR 706.3a). */
registerExecutor(ir("EffectKind.ROLL_DICE"), (resolution, effect) => {
  const game = resolution.game;
  const sides = num(effect.dice_sides);
  if (sides < 1) return;
  const natural = rollDice(game, resolution.controller, countOf(resolution, effect), sides);
  if (natural.length === 0) return;
  const ignore = num(effect.dice_ignore_lowest);
  const kept = ignore ? [...natural].sort((a, b) => a - b).slice(Math.max(0, ignore)) : natural;
  const added = num(effect.dice_modifier) + (effect.dice_add ? valueOf(resolution, effect.dice_add) : 0);
  const results = kept.map((roll) => roll + added);
  resolution.dieResults = results;
  const outcomes = list(effect.outcomes) as unknown as DieOutcome[];
  if (outcomes.length === 0) return; // CR 706.4: what follows reads the number
  for (const result of results) {
    const outcome = outcomes.find((o) => covers(o, result));
    if (outcome !== undefined) execute(resolution, list(outcome.effects));
  }
});

/** CR 705: flip coins; what follows in this resolution reads what came of it. */
registerExecutor(ir("EffectKind.FLIP_COIN"), (resolution, effect) => {
  const who = resolution.controller;
  resolution.coins = flipCoins(resolution.game, who, countOf(resolution, effect), {
    untilLoss: flag(effect.until_loss),
    uncalled: flag(effect.uncalled),
    source: resolution.source,
    chooser: agentFor(resolution.game, who) as CoinChooser | null,
  });
});

// -- damage and life ---------------------------------------------------------------------

/** Which object deals an effect's damage: the source, or "it" when the text names it (CR 120.1). */
function damageDealer(resolution: Resolution, effect: Effect): [ObjectId | null, PlayerId] {
  if (effect.damage_source == null || !flag(effect.damage_source.remembered)) return [resolution.source, resolution.controller];
  for (const id of resolution.remembered) {
    const obj = resolution.game.objects.get(id);
    if (obj !== undefined) return [obj.id, obj.controller];
  }
  return [null, resolution.controller];
}

/** `keywords` of a DAMAGE dealt not to its `targets` but to what they attack (the parser's `clauses.WHAT_IT_ATTACKS`). */
const WHAT_IT_ATTACKS = "what it's attacking";

/**
 * "The player or planeswalker it's attacking": also when it has left combat, what it was attacking then (CR 608.2h).
 * Neither for one attacking a battle, nor once the planeswalker has left combat (CR 506.4c).
 */
function whatItAttacks(game: Game, attacker: ObjectId): PlayerId | GameObject | null {
  const combat = game.combat as unknown as Combat | null;
  const left = combat?.leftAttacking.get(attacker);
  const defender = combat?.attacking.get(attacker) ?? left?.[0];
  if (combat == null || defender === undefined) return null;
  const permanent = combat.attacking.has(attacker) ? combat.attackingPermanent.get(attacker) : left![1] === NO_OBJECT ? undefined : left![1];
  if (permanent === undefined) return defender;
  const walker = game.objects.get(permanent);
  return walker !== undefined && walker.zone === Zone.BATTLEFIELD && hasType(characteristicsOf(game, walker), CardType.PLANESWALKER) ? walker : null;
}

/** An amount counting what is "attached to that creature". */
function countsWhatIsOnIt(amount: Value | null | undefined): boolean {
  return amount != null && (flag(amount.filter?.attached_to?.remembered) || list(amount.operands).some(countsWhatIsOnIt));
}

/** An effect's amount with "it" being this object. */
function amountAbout(resolution: Resolution, effect: Effect, id: ObjectId): number {
  const { remembered } = resolution;
  resolution.remembered = [id];
  try {
    return amountOf(resolution, effect);
  } finally {
    resolution.remembered = remembered;
  }
}

registerExecutor(EK.DAMAGE, (resolution, effect) => allAtOnce(resolution.game, () => dealsDamage(resolution, effect)));

function dealsDamage(resolution: Resolution, effect: Effect): void {
  const game = resolution.game;
  const amount = amountOf(resolution, effect);
  const [dealer, dealerController] = damageDealer(resolution, effect);
  // Read once, split by kind (CR 115.4); the cursor moves even with no dealer.
  const slot = resolution.targetIndex;
  const chosen = isTargeted(effect) ? targetsFor(resolution, effect) : [];
  if (dealer === null) return; // CR 608.2b
  const sourceObj = game.objects.get(dealer);
  const chars = sourceObj !== undefined ? characteristicsOf(game, sourceObj) : null;
  const deathtouch = chars !== null && hasKeyword(chars, "Deathtouch");
  const lifelink = chars !== null && hasKeyword(chars, "Lifelink");
  const options = { source: dealer, sourceController: dealerController, deathtouch, lifelink, dealtTo: resolution.damaged };
  if (dividesDamage(effect)) {
    dealDivided(resolution, effect, chosen, divisionFor(resolution, slot, chosen.length, amount), options);
    return;
  }
  if (list(effect.keywords).includes(WHAT_IT_ATTACKS)) {
    for (const attacker of objectsOf(resolution, effect)) {
      const attacked = whatItAttacks(game, attacker.id);
      if (typeof attacked === "number") dealDamage(game, attacked, amount, { source: dealer, sourceController: dealerController, lifelink });
      else if (attacked !== null) dealDamage(game, attacked, amount, options);
    }
    return;
  }
  // "Deals 1 damage to each opponent" names no object: with neither targets
  // nor players the instruction is about its own source, but not here.
  if (effect.targets != null || effect.players == null) {
    const hit = objectsOf(resolution, effect, chosen);
    // "2 damage to each creature for each Aura attached to that creature": counted for each, all before any is dealt.
    const each = !isTargeted(effect) && countsWhatIsOnIt(effect.amount) ? hit.map((obj) => amountAbout(resolution, effect, obj.id)) : null;
    hit.forEach((obj, i) => dealDamage(game, obj, each?.[i] ?? amount, options));
  }
  let recipients = targetedPlayers(legalOnes(resolution, effect, chosen));
  if (recipients.length > 0) resolution.chosenPlayers = recipients.slice(); // "that player"
  else if (isTargeted(effect) && flag(effect.targets?.includes_players)) {
    // "That player or that planeswalker's controller": a permanent was the target.
    const controllers = unique(legalOnes(resolution, effect, chosen).map((id) => game.objects.get(id)?.controller ?? NO_PLAYER)).filter((p) => p !== NO_PLAYER);
    if (controllers.length > 0) resolution.chosenPlayers = controllers;
  }
  if (targetsItsPlayer(effect)) return; // "to each creature target opponent controls": not to that opponent
  if (recipients.length === 0 && effect.players != null && !isTargeted(effect)) recipients = playersOf(resolution, effect);
  for (const pid of recipients) {
    dealDamage(game, pid, amountFor(resolution, effect, pid, amount), { source: dealer, sourceController: dealerController, lifelink });
  }
}

/**
 * CR 601.2d, 608.2d: the division announced as the spell was cast (or the
 * ability put on the stack), for the targeting node at `slot`. With none
 * recorded (an ability put on the stack without one), the even split of the
 * amount among the targets in order, the remainder to the earliest: a fixed
 * choice that depends only on what was announced.
 */
function divisionFor(resolution: Resolution, slot: number, count: number, amount: number): readonly number[] {
  const stored = resolution.stackObject?.dividedAmounts[slot];
  if (stored !== undefined && stored.length === count) return stored;
  if (count === 0) return [];
  const share = Math.floor(amount / count);
  const extra = amount % count;
  return Array.from({ length: count }, (_, i) => share + (i < extra ? 1 : 0));
}

/**
 * CR 601.2d: each target is dealt its own share. CR 608.2b: a target that
 * is illegal now isn't dealt its share, and the share doesn't go to another
 * target (the division was fixed on announcement).
 */
function dealDivided(
  resolution: Resolution,
  effect: Effect,
  chosen: readonly number[],
  shares: readonly number[],
  options: { source: ObjectId; sourceController: PlayerId; deathtouch: boolean; lifelink: boolean; dealtTo: ObjectId[] },
): void {
  const game = resolution.game;
  const players: PlayerId[] = [];
  chosen.forEach((id, index) => {
    const share = shares[index] ?? 0;
    if (isPlayerTarget(id)) {
      const pid = targetPlayer(id);
      if (legalOnes(resolution, effect, [id]).length === 0) return;
      players.push(pid);
      if (share > 0) dealDamage(game, pid, share, { source: options.source, sourceController: options.sourceController, lifelink: options.lifelink });
      return;
    }
    if (share <= 0) return;
    for (const obj of objectsOf(resolution, effect, [id])) dealDamage(game, obj, share, options);
  });
  if (players.length > 0) resolution.chosenPlayers = players; // "that player"
}

registerExecutor(EK.GAIN_LIFE, (resolution, effect) => {
  const amount = amountOf(resolution, effect);
  for (const pid of playersOf(resolution, effect)) gainLife(resolution.game, pid, amountFor(resolution, effect, pid, amount), { source: resolution.source });
});

registerExecutor(EK.LOSE_LIFE, (resolution, effect) => {
  const amount = amountOf(resolution, effect);
  for (const pid of playersOf(resolution, effect)) loseLife(resolution.game, pid, amountFor(resolution, effect, pid, amount), { source: resolution.source });
});

registerExecutor(ir("EffectKind.SET_LIFE"), (resolution, effect) => {
  const amount = amountOf(resolution, effect);
  // CR 119.5: all the new totals are worked out before anyone's changes ("the highest life total among all players").
  const totals = playersOf(resolution, effect).map((pid): [PlayerId, number] => [pid, amountFor(resolution, effect, pid, amount)]);
  for (const [pid, wanted] of totals) {
    const delta = wanted - player(resolution.game, pid).life;
    if (delta > 0) gainLife(resolution.game, pid, delta, { source: resolution.source });
    else if (delta < 0) loseLife(resolution.game, pid, -delta, { source: resolution.source });
  }
});

registerExecutor(ir("EffectKind.ADD_POISON"), (resolution, effect) => {
  const amount = amountOf(resolution, effect);
  for (const pid of playersOf(resolution, effect)) addPoison(resolution.game, pid, Math.max(0, amountFor(resolution, effect, pid, amount)));
});

/** A target chosen to act in the next instruction: reading it moves the cursor; "it" is remembered. */
registerExecutor(ir("EffectKind.DESIGNATE"), (resolution, effect) => {
  objectsOf(resolution, effect);
});

/** The creature told to fight: the source, "it", or one a description names. */
function fighter(resolution: Resolution, effect: Effect): GameObject[] {
  const game = resolution.game;
  const spec = effect.damage_source!;
  if (flag(spec.source_only)) {
    const obj = game.objects.get(resolution.source);
    return obj !== undefined ? [obj] : [];
  }
  if (flag(spec.remembered)) return objectsOf(resolution, { $: "Effect", kind: EK.FIGHT as never, targets: spec });
  return matchHooks().find(game, spec, { source: resolution.source, controller: resolution.controller });
}

/** CR 701.14a-c: each deals damage equal to its power to the other; neither if either can't. */
registerExecutor(EK.FIGHT, (resolution, effect) => {
  const game = resolution.game;
  let combatants: GameObject[];
  if (effect.damage_source != null) {
    const opponents = objectsOf(resolution, effect); // read first: the cursor moves regardless
    const fighters = fighter(resolution, effect);
    if (fighters.length !== 1 || opponents.length !== 1) return;
    combatants = [fighters[0]!, opponents[0]!];
  } else {
    combatants = objectsOf(resolution, effect);
    if (combatants.length !== 2) return;
  }
  const [first, second] = combatants as [GameObject, GameObject];
  if (first.zone !== Zone.BATTLEFIELD || second.zone !== Zone.BATTLEFIELD) return;
  const a = characteristicsOf(game, first);
  const b = characteristicsOf(game, second);
  if (!isCreature(a) || !isCreature(b)) return;
  allAtOnce(game, () => {
    dealDamage(game, second, a.power ?? 0, {
      source: first.id, sourceController: first.controller, deathtouch: hasKeyword(a, "Deathtouch"), lifelink: hasKeyword(a, "Lifelink"),
    });
    dealDamage(game, first, b.power ?? 0, {
      source: second.id, sourceController: second.controller, deathtouch: hasKeyword(b, "Deathtouch"), lifelink: hasKeyword(b, "Lifelink"),
    });
  });
});

// -- permanents --------------------------------------------------------------------------

registerExecutor(ir("EffectKind.TAP"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) {
    // CR 603.2e: what enters tapped doesn't become tapped.
    if (obj.id === resolution.source && str(effect.text).startsWith("enters ")) obj.tapped = true;
    else tap(resolution.game, obj, { source: resolution.source });
  }
});

registerExecutor(ir("EffectKind.UNTAP"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) untap(resolution.game, obj, { source: resolution.source });
});

// -- counters, attaching, control, copies ------------------------------------------------------

/** The `Effect.keywords` entry for "that creature enters with ...", said of the creature spell just cast (CR 614.1c). */
const AS_IT_ENTERS = "as it enters";

registerExecutor(ir("EffectKind.ADD_COUNTERS"), (resolution, effect) => {
  const amount = amountOf(resolution, effect);
  const type = effect.counter_type ?? "";
  if (list(effect.keywords).includes(AS_IT_ENTERS)) {
    let spells = objectsOf(resolution, effect).filter((spell) => spell.zone === Zone.STACK);
    const trigger = triggerEventOf(resolution);
    if (spells.length === 0 && trigger?.kind === EventKind.CAST_SPELL) {
      // "When you cast a Bolas planeswalker spell, exile this card from your graveyard. That planeswalker enters with ..." (Dark Intimations).
      const cast = resolution.game.objects.get(trigger.objectId);
      spells = cast?.zone === Zone.STACK ? [cast] : [];
    }
    if (amount > 0) for (const spell of spells) spell.entersWithMore.push([type, amount]);
    return;
  }
  if (dividesAmongTargets(effect)) {
    // CR 601.2d: each target's share was announced; an illegal one's is lost (CR 608.2b).
    const slot = resolution.targetIndex;
    const chosen = targetsFor(resolution, effect);
    const shares = divisionFor(resolution, slot, chosen.length, amount);
    const theirs = chosen.map((id) => objectsOf(resolution, effect, [id]));
    theirs.forEach((objs, index) => {
      const given = shares[index] ?? 0;
      if (given > 0) for (const obj of objs) addCounters(resolution.game, obj, type, given, { source: resolution.source });
    });
    return;
  }
  const objects = objectsOf(resolution, effect);
  if (flag(effect.divided) && objects.length > 0) {
    // CR 608.2d: shared out as evenly as possible, the remainder to the first.
    const share = Math.floor(amount / objects.length);
    const extra = amount % objects.length;
    objects.forEach((obj, index) => {
      const given = share + (index < extra ? 1 : 0);
      if (given) addCounters(resolution.game, obj, type, given, { source: resolution.source });
    });
    return;
  }
  for (const obj of objects) addCounters(resolution.game, obj, type, amount, { source: resolution.source });
});

/** CR 701.10e: as many of those counters as it already has, as an ordinary placing (CR 614.1a). */
registerExecutor(ir("EffectKind.DOUBLE_COUNTERS"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) {
    const kinds = effect.counter_type ? [effect.counter_type] : [...obj.counters.keys()];
    for (const kind of kinds) {
      const present = counterCount(obj, kind);
      if (present > 0) addCounters(resolution.game, obj, kind, present, { source: resolution.source });
    }
  }
});

registerExecutor(ir("EffectKind.REMOVE_COUNTERS"), (resolution, effect) => {
  if (list(effect.keywords).includes("all")) {
    // "Remove all counters from target permanent": every kind, or the one named; "for each counter removed this way".
    let removed = 0;
    for (const obj of objectsOf(resolution, effect)) {
      const kinds = effect.counter_type ? [effect.counter_type] : [...obj.counters.keys()];
      for (const kind of kinds) removed += removeCounters(resolution.game, obj, kind, counterCount(obj, kind), { source: resolution.source });
    }
    resolution.eventAmount = removed;
    return;
  }
  const amount = amountOf(resolution, effect);
  for (const obj of objectsOf(resolution, effect)) {
    removeCounters(resolution.game, obj, effect.counter_type ?? "", amount, { source: resolution.source });
  }
});

/** One lot of counters to move: `amount` of `kind` from one object onto another. */
export interface CounterMove {
  readonly from: ObjectId;
  readonly onto: ObjectId;
  readonly kind: string;
  readonly amount: number;
}
/** An agent that says which counters move and where to, when the words leave that open. */
interface CounterMover {
  chooseCounterMoves?(game: Game, player: PlayerId, source: ObjectId, offered: readonly CounterMove[], limit: number | null, exactly: boolean): readonly CounterMove[] | null;
}

/**
 * CR 122.5: a counter is taken off one object and put on another, or neither.
 * The first child names what they are taken from, the second what they go
 * onto. Which kinds, how many of "any number", and how they are shared among
 * several are the player's to say (CR 608.2d); left to itself, everything it
 * may move, shared evenly.
 */
registerExecutor(ir("EffectKind.MOVE_COUNTERS"), (resolution, effect) => {
  const { game, controller, source } = resolution;
  const [take, put] = list(effect.children);
  if (take === undefined || put === undefined) return;
  if (list(effect.keywords).includes("as many")) {
    // "If it had counters on it, put those counters on target creature": as it last was (CR 603.10a), which keeps them.
    const whose = game.objects.get(flag(take.targets?.source_only) ? source : resolution.remembered[0] ?? NO_OBJECT);
    const had = [...(whose?.counters ?? [])];
    for (const onto of objectsOf(resolution, put).filter((o) => o.zone === Zone.BATTLEFIELD)) {
      for (const [kind, n] of had) if (n > 0) addCounters(game, onto, kind, n, { source });
    }
    return;
  }
  const inPlay = (o: GameObject): boolean => o.zone === Zone.BATTLEFIELD;
  const givers = objectsOf(resolution, take).filter(inPlay);
  const takers = objectsOf(resolution, put).filter(inPlay);
  const limit = num(effect.amount?.kind) === ir("ValueKind.COUNTERS") ? null : Math.max(0, amountOf(resolution, effect));
  const kindsOn = (o: GameObject): string[] => (effect.counter_type ? [effect.counter_type] : [...o.counters.keys()]);
  const offered: CounterMove[] = givers.flatMap((from) =>
    kindsOn(from).flatMap((kind) =>
      counterCount(from, kind) > 0 ? takers.filter((o) => o.id !== from.id).map((onto) => ({ from: from.id, onto: onto.id, kind, amount: counterCount(from, kind) })) : [],
    ),
  );
  const agent = agentOf(game, controller) as CounterMover | null;
  const answer = offered.length > 0 ? (agent?.chooseCounterMoves?.(game, controller, source, offered, limit, !flag(effect.up_to)) ?? null) : null;
  const moves = answer !== null && areCounterMoves(answer, offered, limit, !flag(effect.up_to)) ? answer : sharedEvenly(offered, limit);
  let moved = 0;
  for (const move of moves) {
    const from = game.objects.get(move.from)!;
    if (move.amount > 0 && addCounters(game, game.objects.get(move.onto)!, move.kind, move.amount, { source }) > 0) {
      moved += removeCounters(game, from, move.kind, move.amount, { source });
    }
  }
  resolution.remembered = takers.map((o) => o.id);
  resolution.eventAmount = moved; // "you gain that much life"
});

/** Nothing not offered, no more than is there or allowed, and no fewer than told to unless "any number". */
function areCounterMoves(moves: readonly CounterMove[], offered: readonly CounterMove[], limit: number | null, exactly: boolean): boolean {
  const taken = new Map<string, number>();
  let total = 0;
  for (const m of moves) {
    const offer = offered.find((o) => o.from === m.from && o.onto === m.onto && o.kind === m.kind);
    if (offer === undefined || !Number.isInteger(m.amount) || m.amount < 0) return false;
    const key = `${m.from}|${m.kind}`;
    taken.set(key, (taken.get(key) ?? 0) + m.amount);
    if (taken.get(key)! > offer.amount) return false;
    total += m.amount;
  }
  const there = [...new Map(offered.map((o) => [`${o.from}|${o.kind}`, o.amount])).values()].reduce((a, b) => a + b, 0);
  const most = limit === null ? there : Math.min(limit, there);
  return total <= most && (!exactly || total === most);
}

/** Everything that may move, one at a time round the recipients. */
function sharedEvenly(offered: readonly CounterMove[], limit: number | null): CounterMove[] {
  const lots = new Map<string, CounterMove[]>();
  for (const o of offered) lots.set(`${o.from}|${o.kind}`, [...(lots.get(`${o.from}|${o.kind}`) ?? []), o]);
  const amounts = new Map<CounterMove, number>();
  let left = limit ?? Infinity;
  let turn = 0;
  for (const ways of lots.values()) {
    for (let n = 0; n < ways[0]!.amount && left > 0; n += 1, left -= 1, turn += 1) {
      const way = ways[turn % ways.length]!;
      amounts.set(way, (amounts.get(way) ?? 0) + 1);
    }
  }
  return [...amounts].map(([way, amount]) => ({ ...way, amount }));
}

/** What agents may implement to say who and what gets a counter from proliferate (CR 701.34a). */
interface Proliferator {
  chooseProliferate?(
    game: Game,
    player: PlayerId,
    source: ObjectId,
    permanents: readonly ObjectId[],
    players: readonly PlayerId[],
  ): { permanents: readonly ObjectId[]; players: readonly PlayerId[] } | null;
}

/**
 * CR 701.34a: any number of permanents and players that have a counter each
 * get one more of each kind. By default your own permanents, opponents with
 * poison or rad counters, and yourself if you have neither.
 */
registerExecutor(ir("EffectKind.PROLIFERATE"), (resolution, effect) => {
  const { game, controller, source } = resolution;
  const agent = agentOf(game, controller) as Proliferator | null;
  // "Proliferate twice", "proliferate X times": no times at all for an X of 0.
  const times = effect.amount == null || (num(effect.amount.kind) === 0 && num(effect.amount.constant) === 0) ? 1 : amountOf(resolution, effect);
  for (let n = times * proliferatingFactor(game, controller); n > 0; n -= 1) {
    const withCounters = [...permanents(game)].filter((o) => o.counters.size > 0);
    const players = livingPlayers(game).filter((p) => playerCounterKinds(p).length > 0);
    const isHarmed = (p: Player): boolean => p.poison > 0 || p.rad > 0;
    const picked = agent?.chooseProliferate?.(game, controller, source, withCounters.map((o) => o.id), players.map((p) => p.id)) ?? {
      permanents: withCounters.filter((o) => o.controller === controller).map((o) => o.id),
      players: players.filter((p) => isHarmed(p) !== (p.id === controller)).map((p) => p.id),
    };
    for (const obj of withCounters.filter((o) => picked.permanents.includes(o.id))) {
      for (const kind of [...obj.counters.keys()]) addCounters(game, obj, kind, 1, { source });
    }
    for (const p of players.filter((x) => picked.players.includes(x.id))) {
      for (const kind of playerCounterKinds(p)) givePlayerCounters(game, p.id, kind, 1);
    }
    emit(game, event(EventKind.PROLIFERATED, { player: controller, source }));
  }
});

/** Give a player counters, telling whatever watches for that kind (CR 122.1). */
function givePlayerCounters(game: Game, pid: PlayerId, kind: string, amount: number): void {
  if (kind === "poison") {
    addPoison(game, pid, amount);
    return;
  }
  if (!canGetCounter(game, pid, kind)) return; // Solemnity (CR 101.2)
  addPlayerCounters(player(game, pid), kind, amount);
  if (kind === "energy") emit(game, event(EventKind.ENERGY_GAINED, { player: pid, amount }));
}

/**
 * CR 701.3: `targets` is what it attaches to. What moves is the source unless
 * `attached_to` names something else; a targeted one is the child's target.
 * What can't be on that permanent doesn't move (CR 701.3b).
 */
registerExecutor(ir("EffectKind.ATTACH"), (resolution, effect) => {
  const game = resolution.game;
  // "Return this card ..., then attach it to that creature" (Sword of the Meek): "it" is what was returned, "that creature" the trigger's.
  const bothReferred = flag(effect.targets?.remembered) && flag(effect.attached_to?.remembered);
  const e = bothReferred ? triggerEventOf(resolution) : null;
  const [named] = list(effect.children);
  const source = game.objects.get(resolution.source);
  let moving = source === undefined ? [] : [source];
  if (named !== undefined && !isTargeted(effect) && effect.attached_to?.attached_to != null) {
    // "Attach target Aura attached to a creature to another creature": one it can be on, other than that one.
    moving = objectsOf(resolution, named);
    const [one] = moving;
    if (one === undefined) return;
    const scope = { source: resolution.source, controller: resolution.controller, remembered: [one.id] };
    const ids = matchHooks().find(game, { ...effect.targets!, count: null }, scope).filter((o) => o.id !== one.attachedTo && mayBeAttachedTo(game, one, o)).map((o) => o.id);
    const [to] = ids.length === 0 ? [] : objectsOf(resolution, { ...effect, targets: { $: "ObjectFilter", specific: ids, count: effect.targets!.count } });
    if (to !== undefined) attach(game, one, to);
    return;
  }
  const [host] = e !== null ? [latestObject(game.objects, e.objectId)] : objectsOf(resolution, effect);
  if (named !== undefined) moving = objectsOf(resolution, named);
  else if (effect.attached_to != null) moving = objectsOf(resolution, { $: "Effect", kind: ir("EffectKind.DESIGNATE") as never, targets: effect.attached_to });
  if (host === undefined) return;
  for (const obj of moving) {
    if (obj.zone === Zone.BATTLEFIELD && isAttachment(game, obj) && mayBeAttachedTo(game, obj, host)) attach(game, obj, host);
  }
});

/** CR 701.3b: only an Aura, Equipment or Fortification can be attached. */
function isAttachment(game: Game, obj: GameObject): boolean {
  const { subtypes } = characteristicsOf(game, obj).typeLine;
  return ["Aura", "Equipment", "Fortification"].some((name) => subtypes.includes(name));
}

registerExecutor(ir("EffectKind.UNATTACH"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) detach(resolution.game, obj);
});

/** Control change is a layer 2 continuous effect, not an immediate write. */
/**
 * CR 613.1b. "That player gains control of it", "each player gains control of
 * all creatures they own": registered as that player's, each in turn. "An
 * opponent" is one you choose.
 */
registerExecutor(ir("EffectKind.GAIN_CONTROL"), (resolution, effect) => {
  if (effect.players == null) return registerContinuous(resolution, effect);
  const { controller, thatPlayer } = resolution;
  const one = num(effect.players.scope) === PS.OPPONENT ? chooseCopyingOpponent(resolution, null) : null;
  const objects = isTargeted(effect) ? objectsOf(resolution, effect).map((o) => o.id) : null;
  // "Target opponent gains control of ... . If they do, you draw a card" (CR 608.2c).
  resolution.didIt = objects === null ? objectsOf(resolution, effect).some((o) => o.zone === Zone.BATTLEFIELD) : objects.length > 0;
  const settled: Effect = objects === null ? effect : { ...effect, is_targeted: false, targets: { $: "ObjectFilter", specific: objects, zones: { $set: [Zone.BATTLEFIELD, Zone.STACK] } } };
  if (objects !== null && objects.length === 0) return;
  for (const pid of num(effect.players.scope) === PS.OPPONENT ? (one === null ? [] : [one]) : playersOf(resolution, effect)) {
    resolution.controller = resolution.thatPlayer = pid;
    try {
      registerContinuous(resolution, settled);
    } finally {
      resolution.controller = controller;
      resolution.thatPlayer = thatPlayer;
    }
  }
});

/** CR 506.4: "Remove target attacking creature from combat." */
registerExecutor(ir("EffectKind.REMOVE_FROM_COMBAT"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) removeFromCombat(resolution.game, obj);
});

/** CR 712.18: turn it over, keeping the same object. */
registerExecutor(ir("EffectKind.TRANSFORM"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) transform(resolution.game, obj);
});

/**
 * CR 707.1: make the source a copy of another permanent, or what `copiers` says: "each other creature becomes a copy
 * of that creature". All at once, from what the original was before any of them changed.
 */
registerExecutor(ir("EffectKind.COPY_PERMANENT"), (resolution, effect) => {
  const game = resolution.game;
  const options = { duration: num(effect.duration), except: effect.copy_except ?? null, ability: resolution.stackObject?.ability ?? null };
  const source = game.objects.get(resolution.source);
  const first = effect.copiers == null ? null : resolution.remembered.slice();
  const originals = objectsOf(resolution, effect);
  const copiers = effect.copiers == null ? (source === undefined ? [] : [source])
    : flag(effect.copiers.remembered) ? first!.flatMap((id) => game.objects.get(id) ?? [])
    : matchHooks().find(game, effect.copiers, { source: resolution.source, controller: resolution.controller, remembered: originals.map((o) => o.id) });
  for (const original of originals) {
    for (const copier of copiers) {
      if (copier.id === original.id || copier.zone !== Zone.BATTLEFIELD) continue;
      copyPermanent(game, copier, original, options);
    }
  }
});

/** CR 707.10: a copy on the stack, never cast; "the copy" is what's remembered. */
/** A copy made from the spell as it last existed if it has left the stack (Pyromancer's Goggles' rulings; F74). */
export const COPY_LAST_KNOWN = "copy-from-last-known-information";

registerExecutor(ir("EffectKind.COPY_SPELL"), (resolution, effect) => copySpells(resolution, effect));

/** The `Effect.keywords` entry for "return *it*" after "copy target spell": the spell, not the copy (Narset's Reversal). */
const THE_COPIED_SPELL = "the copied spell";

function copySpells(resolution: Resolution, effect: Effect): void {
  const count = countOf(resolution, effect);
  const made: ObjectId[] = [];
  const before = resolution.remembered.slice(); // "that token", which the copy is to target
  let originals = objectsOf(resolution, effect);
  if (originals.length === 0 && list(effect.keywords).includes(COPY_LAST_KNOWN)) {
    // Countered in response: the old object keeps what it was on the stack (CR 608.2h-style last-known information).
    originals = list(effect.targets?.specific).flatMap((id) => {
      const obj = resolution.game.objects.get(id);
      return obj !== undefined && obj.zone === Zone.STACK ? [obj] : [];
    });
  }
  if (originals.length === 0 && flag(effect.targets?.remembered)) {
    // The spell the ability triggered on, countered since: as it last was on the stack (CR 608.2h, 707.10).
    const e = triggerEventOf(resolution);
    const spell = e === null ? undefined : resolution.game.objects.get(e.objectId);
    if (spell !== undefined && spell.zone === Zone.STACK && spell.kind !== ObjectKind.ABILITY) originals = [spell];
  }
  resolution.copied = originals.map((obj) => obj.id);
  for (const original of originals) {
    let copier: PlayerId | null = resolution.controller;
    if (effect.players != null && num(effect.players.scope) === PS.TRIGGER_PLAYER) {
      copier = playersOf(resolution, effect)[0] ?? null; // "that player copies it" (Bonus Round)
      if (copier === null) continue;
    } else if (effect.players != null && num(effect.players.scope) === PS.OPPONENT) {
      copier = chooseCopyingOpponent(resolution, original); // CR 702.144a
      if (copier === null) continue;
    }
    if (original.zone === Zone.EXILE || original.zone === Zone.GRAVEYARD) {
      // CR 707.12: "copy the exiled card ... you may cast the copy": the copy is
      // made where the card is. What isn't cast ceases to exist (CR 704.5e).
      for (let i = 0; i < count; i += 1) {
        made.push(createObject(resolution.game, original.card, copier, original.zone, { kind: ObjectKind.COPY, faceIndex: original.faceIndex }).id);
      }
      continue;
    }
    if (effect.new_targets != null) {
      made.push(...copiesTargeting(resolution, effect, original, copier, before));
      continue;
    }
    for (let i = 0; i < count; i += 1) {
      const copy = copySpell(resolution.game, original, {
        controller: copier,
        mayChooseNewTargets: list(effect.keywords).includes(MAY_CHOOSE_NEW_TARGETS),
        except: effect.copy_except ?? null,
      });
      if (copy !== null) made.push(copy.id);
    }
  }
  if (made.length > 0) resolution.remembered = made;
}

/** `Effect.keywords` of a copy for each player or object the spell could target (the parser's `clauses.FOR_EACH_IT_COULD_TARGET`). */
const FOR_EACH_IT_COULD_TARGET = "for each it could target";

/** CR 707.10d: a copy for each other thing the spell could target, each targeting it; CR 707.10e: one, targeting what the effect says. */
function copiesTargeting(resolution: Resolution, effect: Effect, original: GameObject, copier: PlayerId, before: readonly ObjectId[]): ObjectId[] {
  const game = resolution.game;
  const spec = effect.new_targets!;
  const each = list(effect.keywords).includes(FOR_EACH_IT_COULD_TARGET);
  // "Each other": than what the original targets.
  const taken = new Set(each ? original.targets.flat() : []);
  const onto: number[] = flag(spec.source_only) ? [resolution.source]
    : flag(spec.remembered) ? before.slice()
    : matchHooks().find(game, spec, { source: resolution.source, controller: copier, thatPlayer: boundPlayer(resolution) }).map((o) => o.id);
  if (each && flag(spec.includes_players)) onto.push(...livingPlayers(game).map((p) => playerTarget(p.id)));
  const made: ObjectId[] = [];
  for (const id of onto) {
    if (taken.has(id) || (id > 0 && !isLive(game.objects.get(id)!))) continue;
    const targets = allTargeting(game, original, id, copier);
    const copy = targets === null ? null : copySpell(game, original, { controller: copier, except: effect.copy_except ?? null, targets });
    if (copy !== null) made.push(copy.id);
    if (copy !== null && !each) break; // one of them, if an effect made it two (CR 707.10e)
  }
  return made;
}

/** CR 702.144a: the opponent who also copies it; the agent's pick, else the first in turn order. */
function chooseCopyingOpponent(resolution: Resolution, spell: GameObject | null): PlayerId | null {
  const game = resolution.game;
  const me = resolution.controller;
  const opponents = livingPlayers(game).map((p) => p.id).filter((p) => p !== me);
  if (opponents.length === 0) return null;
  const agent = agentFor(game, me) as { chooseCopyingOpponent?(g: Game, p: PlayerId, s: GameObject | null, o: readonly PlayerId[]): PlayerId } | null;
  const chosen = agent?.chooseCopyingOpponent?.(game, me, spell, opponents);
  return chosen !== undefined && opponents.includes(chosen) ? chosen : opponents[0]!;
}

registerExecutor(ir("EffectKind.GOAD"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) {
    obj.goadedBy.add(resolution.controller);
    if (list(effect.keywords).includes("for the rest of the game")) obj.goadedForGood.add(resolution.controller);
    logRecord(resolution.game, `#${obj.id} is goaded`, { kind: "effect" });
  }
});

/** A dummy whose shape is carried out at resolution (rules/dummies.ts); any other does nothing, loudly. */
registerExecutor(ir("EffectKind.DUMMY"), (resolution, effect) => {
  if (effect.rule === "create-emblem") {
    // "You get an emblem with ...": the emblem's abilities are the placeholder's granted_abilities (CR 114.1).
    doCreateEmblem(resolution, effect);
    return;
  }
  if (effect.rule === "protection-chosen-colour") {
    // Mother of Runes: the colour is chosen as it resolves; then an ordinary grant (CR 702.16).
    registerContinuous(resolution, protectionGrant(effect, protectionColour(resolution.game, resolution.controller), protectionOther(resolution.game, resolution.controller, effect)));
    return;
  }
  if (effect.rule === "keyword-ripple") {
    ripple(resolution, effect);
    return;
  }
  if (effect.rule === "next-time-this-turn") {
    nextTimeShield(resolution, effect);
    return;
  }
  if (effect.rule === "becomes-creature-until-end-of-turn") {
    animate(resolution, effect);
    return;
  }
  if (effect.rule === "becomes-creature-with-quoted-ability") {
    animateWithQuotedAbility(resolution, effect);
    return;
  }
  if (effect.rule === "choose-discard-from-hand") {
    chooseDiscardFromHand(resolution, effect);
    return;
  }
  if (effect.rule === "copy-spell" && list(effect.keywords).includes(COPY_THE_SPELL_CAST)) {
    // The delayed "when you next cast" trigger (dummies.ts copySpellLater): copy the spell its event was about,
    // as it last existed if it has left the stack (CR 707.10, 707.10c).
    const spell = triggerEventOf(resolution)?.objectId ?? NO_OBJECT;
    copySpells(resolution, {
      ...effect, kind: ir("EffectKind.COPY_SPELL"), is_targeted: false,
      targets: { $: "ObjectFilter", specific: [spell], zones: { $set: [Zone.STACK] } },
      keywords: [MAY_CHOOSE_NEW_TARGETS, COPY_LAST_KNOWN],
    } as unknown as Effect);
    return;
  }
  if (effect.rule === "create-token-copy") {
    // CR 707.2, 707.9: token copies of the targets (dummies.ts makeTokenCopies); "them" is what was made (CR 608.2c).
    const made = makeTokenCopies(resolution.game, resolution.controller, resolution.source, effect, objectsOf(resolution, effect));
    for (const id of made) recordLink(resolution.game, resolution.source, id, linkOf(resolution)); // CR 607.2c
    if (made.length > 0) resolution.remembered = made;
    return;
  }
  if (effect.rule === "doesnt-untap-next-untap-step") {
    // CR 502.3: they don't untap during their controller's next untap step (turn.ts untapStep).
    for (const obj of objectsOf(resolution, effect)) if (obj.zone === Zone.BATTLEFIELD) obj.skipsNextUntap = true;
    return;
  }
  if (resolveDummy(resolution.game, resolution.controller, effect, resolution.manaAdded, resolution.source, resolution.remembered)) return;
  logRecord(resolution.game, `Effect not executed (${num(effect.kind)}): ${str(effect.text) || "effect"}`, {
    kind: "unimplemented",
    player: resolution.controller,
  });
});

/**
 * Animation (Mutavault, Inkmoth Nexus): until end of turn the source becomes
 * a creature, as ordinary layered effects (CR 613.1d-f, 613.4b). CR 205.1b:
 * "Some effects change an object's card type ... but specify that the object
 * retains a prior card type ... 'still a [type]' ... 'artifact creature'":
 * the types are added (layer 4), the colours set (layer 5), the keywords
 * granted (layer 6), the P/T set (layer 7b). "With all creature types" is
 * granted as changeling (CR 702.73a gives exactly that).
 */
function animate(resolution: Resolution, effect: Effect): void {
  const a = animationOf(str(effect.text));
  const game = resolution.game;
  const self = game.objects.get(resolution.source);
  if (a === null || self === undefined || self.zone !== Zone.BATTLEFIELD) return;
  const base = { $: "Effect", targets: { $: "ObjectFilter", specific: [self.id] }, duration: ir("Duration.END_OF_TURN"), text: str(effect.text) };
  const parts: Record<string, unknown>[] = [{ ...base, kind: ir("EffectKind.ADD_TYPE"), types: a.types, keywords: a.subtypes }];
  if (a.colors !== 0) parts.push({ ...base, kind: ir("EffectKind.SET_COLOR"), colors: a.colors });
  if (a.keywords.length > 0) parts.push({ ...base, kind: ir("EffectKind.GRANT_ABILITY"), keywords: a.keywords });
  parts.push({ ...base, kind: ir("EffectKind.SET_PT"), amount: { $: "Value", constant: a.power }, amount2: { $: "Value", constant: a.toughness } });
  for (const part of parts) registerContinuous(resolution, part as unknown as Effect);
}

/**
 * Animation with a quoted ability (Raging Ravine, Restless Spire, the Genju,
 * Great Hall of the Biblioplex): as animate(), plus the quoted ability is
 * granted in layer 6 (CR 613.1f) with the effect's timestamp (CR 613.7a).
 * The affected object is fixed as the effect begins (CR 611.2c): the source,
 * or the permanent the source (an Aura) enchants. With no stated duration
 * the effect lasts until the game ends (CR 611.2a). "If this land isn't a
 * creature" is checked as the ability resolves; if it is one, nothing
 * happens. Colour and P/T change only when the words state them (CR 613.1e,
 * 613.4b); with no P/T stated, the granted ability sets it (Svogthos).
 */
function animateWithQuotedAbility(resolution: Resolution, effect: Effect): void {
  const a = quotedAnimationOf(str(effect.text));
  const game = resolution.game;
  const source = game.objects.get(resolution.source);
  if (a === null || source === undefined || source.zone !== Zone.BATTLEFIELD) return;
  const affected = a.recipient === "self" ? source : game.objects.get(source.attachedTo);
  if (affected === undefined || affected.zone !== Zone.BATTLEFIELD) return;
  if (a.onlyIfNotCreature && (characteristicsOf(game, affected).typeLine.types & CardType.CREATURE) !== 0) return;
  const base = { $: "Effect", targets: { $: "ObjectFilter", specific: [affected.id] }, duration: a.duration, text: str(effect.text) };
  const parts: Record<string, unknown>[] = [{ ...base, kind: ir("EffectKind.ADD_TYPE"), types: a.types, keywords: a.subtypes }];
  if (a.colors !== 0) parts.push({ ...base, kind: ir("EffectKind.SET_COLOR"), colors: a.colors });
  parts.push({ ...base, kind: ir("EffectKind.GRANT_ABILITY"), keywords: a.keywords, granted_abilities: a.abilities });
  if (a.power !== null && a.toughness !== null) {
    parts.push({ ...base, kind: ir("EffectKind.SET_PT"), amount: { $: "Value", constant: a.power }, amount2: { $: "Value", constant: a.toughness } });
  }
  for (const part of parts) registerContinuous(resolution, part as unknown as Effect);
}

/** What agents may implement to choose a source of damage (CR 609.7a). */
interface DamageSourceChooser {
  chooseDamageSource?(game: Game, chooser: PlayerId, options: readonly GameObject[]): ObjectId;
}

/** CR 609.7a: "a source of your choice", chosen as the effect is created. */
function chosenSource(resolution: Resolution, spec: ObjectFilter | null): GameObject | null {
  const scope = { source: resolution.source, controller: resolution.controller, allowStale: true };
  const fits = (obj: GameObject): boolean => spec === null || matchHooks().matches(resolution.game, obj, spec, scope);
  return pickSource(resolution.game, resolution.controller, fits);
}

/**
 * A permanent, or a spell on the stack (CR 609.7a). With no agent's choice:
 * the opponents' biggest attacking creature of that kind, else their biggest
 * creature, else their topmost spell, else whatever there is.
 */
function pickSource(game: Game, me: PlayerId, fits: (obj: GameObject) => boolean): GameObject | null {
  const permanent = permanents(game).filter(fits);
  const stacked = game.stack.map((id) => game.objects.get(id)).filter((o): o is GameObject => o !== undefined && fits(o));
  const options = [...permanent, ...stacked];
  if (options.length === 0) return null;
  const power = (o: GameObject): number => characteristicsOf(game, o).power ?? -1;
  const attacking = new Set<ObjectId>([...((game.combat as { attacking?: Map<ObjectId, PlayerId> } | null)?.attacking?.keys() ?? [])]);
  const byThreat = permanent
    .filter((o) => o.controller !== me && isCreature(characteristicsOf(game, o)))
    .sort((a, b) => Number(attacking.has(b.id)) - Number(attacking.has(a.id)) || power(b) - power(a) || a.id - b.id);
  const theirSpells = stacked.filter((o) => o.controller !== me);
  const fallback = byThreat[0] ?? theirSpells[theirSpells.length - 1] ?? options.find((o) => o.controller !== me) ?? options[0]!;
  const agent = agentOf(game, me) as DamageSourceChooser | null;
  const picked = agent?.chooseDamageSource?.(game, me, options);
  return options.find((o) => o.id === picked) ?? fallback;
}

/**
 * Circle of Protection: Red: "The next time a red source of your choice would
 * deal damage to you this turn, prevent that damage." CR 609.7a: the source
 * is chosen as the effect resolves (a permanent or a spell on the stack);
 * CR 615.8: the shield prevents "the next instance of damage from that
 * source"; CR 615.9: "When the source would deal damage, the shield rechecks
 * the source's properties". With no agent's choice: the opponents' biggest
 * attacking creature of that kind, else their biggest creature, else their
 * topmost spell.
 */
function nextTimeShield(resolution: Resolution, effect: Effect): void {
  const game = resolution.game;
  const wanted = nextTimeShieldOf(str(effect.text));
  if (wanted === null) return;
  const me = resolution.controller;
  const fits = (obj: GameObject): boolean => {
    const c = characteristicsOf(game, obj);
    return (wanted.colors === 0 || (c.colors & wanted.colors) !== 0) && (wanted.types === 0 || (c.typeLine.types & wanted.types) !== 0);
  };
  const source = pickSource(game, me, fits);
  if (source === null) return;
  const filter = { $: "ObjectFilter", specific: [source.id], colors_any: wanted.colors, types_any: wanted.types, zones: { $set: [Zone.BATTLEFIELD, Zone.STACK] } };
  const built = replacementFromEffect(
    { $: "Effect", kind: ir("EffectKind.PREVENT_DAMAGE"), players: { $: "PlayerFilter", scope: PS.SPECIFIC, specific: me }, damage_source: filter, duration: ir("Duration.END_OF_TURN"), text: str(effect.text) } as unknown as Effect,
    { source: resolution.source, controller: me, duration: ir("Duration.END_OF_TURN"), createdTurn: game.turn },
  );
  if (built === null) return;
  built.amount = -1;
  built.oneShot = true;
  registerReplacementEffect(game, built);
}

/** What agents may implement to pick the card another player discards (Duress). */
interface DiscardFromChooser {
  chooseDiscardFrom?(game: Game, chooser: PlayerId, victim: PlayerId, options: readonly GameObject[]): ObjectId;
}

/**
 * Duress, Thoughtseize: "You choose a [filter] card from it. That player
 * discards that card." CR 701.9b: "By default, effects that cause a player
 * to discard a card allow the affected player to choose which card to
 * discard. Some effects, however, ... allow another player to choose which
 * card is discarded." The hand is the one just revealed (that player,
 * `boundPlayer`); the ability's controller chooses among the matching cards
 * (none: nothing is discarded). With no agent's choice, the one with the
 * greatest mana value (then the oldest).
 */
function chooseDiscardFromHand(resolution: Resolution, effect: Effect): void {
  const game = resolution.game;
  let victim = boundPlayer(resolution);
  if (victim === NO_PLAYER) {
    // "Target opponent reveals their hand": the spell's one targeted player.
    const targeted = living(game, targetedPlayers(resolution.targets.flat()));
    if (targeted.length === 1) victim = targeted[0]!;
  }
  if (victim === NO_PLAYER) return;
  const scope = { source: resolution.source, controller: resolution.controller, thatPlayer: victim };
  const options = player(game, victim)
    .hand.map((id) => game.objects.get(id))
    .filter((obj): obj is GameObject => obj !== undefined && (effect.targets == null || matchHooks().matches(game, obj, effect.targets, scope)));
  if (options.length === 0) return;
  const agent = agentOf(game, resolution.controller) as DiscardFromChooser | null;
  const picked = agent?.chooseDiscardFrom?.(game, resolution.controller, victim, options);
  const best = [...options].sort((a, b) => charsManaValue(characteristicsOf(game, b)) - charsManaValue(characteristicsOf(game, a)) || a.id - b.id)[0]!;
  const obj = options.find((o) => o.id === picked) ?? best;
  if (!canDiscard(game, victim, resolution.controller)) return;
  discard(game, obj, { source: resolution.source });
  resolution.remembered = [obj.id];
}

/** CR 701.6a: off the stack and into its owner's graveyard; an ability simply ceases. */
registerExecutor(ir("EffectKind.COUNTER_SPELL"), (resolution, effect) => {
  const game = resolution.game;
  for (const obj of objectsOf(resolution, effect)) {
    if (obj.zone !== Zone.STACK) continue;
    const by = game.objects.get(resolution.source) ?? null;
    if (hasKeyword(characteristicsOf(game, obj), "Can't be countered") || prohibited(game, Act.BE_COUNTERED, { obj, counterpart: by }) !== null) {
      logRecord(game, `#${obj.id} can't be countered`, { kind: "effect" });
      continue;
    }
    emit(game, event(EventKind.COUNTERED, { objectId: obj.id, source: resolution.source }));
    if (obj.kind === ObjectKind.ABILITY) {
      removeFromZone(game, obj);
      game.objects.delete(obj.id);
    } else {
      // "If that spell is countered this way, exile it / put it on top of its owner's library instead"
      // (CR 701.6a, 614.1a): the counter's own destination, `effect.zone`; else the graveyard.
      const zone = effect.zone == null ? Zone.GRAVEYARD : num(effect.zone);
      const bottom = list(effect.keywords).includes("bottom");
      const moved = moveObject(game, obj, zone, { toPlayer: obj.owner, ...(zone === Zone.LIBRARY && !bottom ? { toTop: true } : {}) });
      if (list(effect.children).length > 0 && moved.zone === zone) {
        // "... exile it with three time counters on it instead of ..." (Delay).
        resolution.remembered = [moved.id];
        execute(resolution, list(effect.children));
      }
    }
  }
});

/**
 * "Exile that card instead of putting it into your graveyard as it resolves": kept on the spell until then
 * (stack.ts). Of several, the last to be applied is the one (CR 616.1: its owner would choose).
 */
registerExecutor(ir("EffectKind.EXILE_AS_IT_RESOLVES"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) {
    if (obj.zone !== Zone.STACK) continue;
    obj.exiledAsItResolves = [{ by: resolution.source, controller: resolution.controller, then: list(effect.children) }, ...(obj.exiledAsItResolves ?? [])];
  }
});

// -- continuous effects from resolving spells and abilities (CR 611) -----------------------------

/** effects.py CONTINUOUS_KINDS: kinds with no executor of their own register a continuous effect. */
const CONTINUOUS_KINDS: ReadonlySet<number> = new Set(
  [
    "MODIFY_PT", "SET_PT", "SWITCH_PT", "GRANT_ABILITY", "REMOVE_ABILITIES", "SET_COLOR", "ADD_TYPE",
    "REMOVE_TYPE", "SET_TYPE", "TEXT_CHANGE", "RESTRICTION", "PERMISSION", "SUSPEND_RULE", "MODIFY_COST", "REPLACEMENT",
  ].map((n) => ir(`EffectKind.${n}` as never) as number),
);

/** CR 611.2c: effects on characteristics, and control changes, settle their set as they begin. */
function settlesItsSet(effect: Effect): boolean {
  return EFFECT_LAYERS.has(num(effect.kind)) || num(effect.kind) === ir("EffectKind.GAIN_CONTROL");
}

/** CR 608.2h: a resolving effect's numbers are worked out now, except those read per affected object. */
function lockedAmounts(resolution: Resolution, effect: Effect): Effect {
  const changes: Partial<Effect> = {};
  const fixedKinds = new Set([ir("ValueKind.CONSTANT") as number, ir("ValueKind.UNCHANGED") as number]);
  for (const name of ["amount", "amount2"] as const) {
    const value = effect[name] ?? { $: "Value" as const };
    if (fixedKinds.has(num(value.kind))) continue;
    const [affected] = matchHooks().valueSubjects(value);
    if (affected) continue;
    changes[name] = { $: "Value", constant: amountOf(resolution, effect, name === "amount2") };
  }
  return Object.keys(changes).length > 0 ? { ...effect, ...changes } : effect;
}

/** CR 611.2b: whether "for as long as this remains tapped", "... you control this" is so as the effect begins. */
function whileItsSourceStarts(resolution: Resolution, duration: number): boolean {
  const yours = duration === Duration.WHILE_YOU_CONTROL_SOURCE || duration === Duration.WHILE_YOURS_AND_TAPPED;
  const tapped = duration === Duration.WHILE_SOURCE_TAPPED || duration === Duration.WHILE_YOURS_AND_TAPPED;
  if (!yours && !tapped && duration !== Duration.WHILE_SOURCE_PERSISTS) return true;
  if (!sourceIsOnTheBattlefield(resolution)) return false;
  const source = resolution.game.objects.get(resolution.source);
  if (source === undefined || source.phasedOut) return false;
  return (!yours || source.controller === resolution.controller) && (!tapped || source.tapped);
}

/** Create a continuous effect from a resolving spell or ability (CR 611.2), timestamped now. */
export function registerContinuous(resolution: Resolution, effect: Effect): void {
  const game = resolution.game;
  if (num(effect.kind) === ir("EffectKind.GRANT_ABILITY") && list(effect.granted_abilities).length > 0) {
    // "Protection from the chosen color", "from each of your opponents": known now (CR 608.2h).
    effect = { ...effect, granted_abilities: list(effect.granted_abilities).map((a) => withChoiceOf(game, resolution.source, resolution.controller, a)) };
  }
  if (num(effect.kind) === ir("EffectKind.SET_COLOR") && flag(effect.colors_chosen)) {
    const chosen = game.objects.get(resolution.source)?.chosenColor ?? 0;
    if (chosen === 0) return;
    effect = { ...effect, colors_chosen: false, colors: chosen as never };
  }
  if (num(effect.kind) === ir("EffectKind.SET_COLOR") && list(effect.keywords).includes("colour-of-your-choice")) {
    // "Becomes the color of your choice": one choice, made as it resolves (CR 608.2d).
    effect = { ...effect, keywords: [], colors: protectionColour(game, resolution.controller) as never };
  }
  const duration = num(effect.duration) || Duration.PERMANENT;
  // CR 611.2b: "If the 'for as long as' duration never starts, the effect does nothing."
  if (!whileItsSourceStarts(resolution, duration)) return;
  // CR 611.2b: "for as long as you control [the source]" never starts if you don't control it now.
  if (list(effect.keywords).includes("while-you-control-source") && game.objects.get(resolution.source)?.controller !== resolution.controller) return;
  const push = (resolved: Effect): void => {
    game.continuousEffects.push({
      effect: resolved,
      source: resolution.source,
      controller: resolution.controller,
      timestamp: allocateTimestamp(game.ids),
      layer: layerFor(resolved),
      duration,
      createdTurn: game.turn,
      ability: null,
      fromStaticAbility: false,
      isCda: false,
      expired: false,
    });
  };
  if (num(effect.kind) === ir("EffectKind.GRANT_ABILITY") && effect.targets == null && effect.players != null) {
    // CR 702.11a, 702.16a: an ability a player has, registered per player, aimed at no object.
    for (const pid of playersOf(resolution, effect)) {
      push({
        ...effect,
        players: { $: "PlayerFilter", scope: effect.players.scope, specific: pid },
        targets: { $: "ObjectFilter", specific: [NO_OBJECT] },
      });
    }
    invalidateAllCharacteristics(game);
    return;
  }
  let resolved = effect;
  if (isTargeted(effect) || settlesItsSet(effect)) {
    const chosen = objectsOf(resolution, effect).map((o) => o.id);
    // An empty set stays empty: never register an empty `specific`, which means "anything".
    if (chosen.length === 0) return;
    // CR 112.4: the zones its objects are in now, plus the battlefield they may be heading for.
    const zones = new Set<number>(chosen.flatMap((id) => (game.objects.has(id) ? [game.objects.get(id)!.zone] : [])));
    zones.add(Zone.BATTLEFIELD);
    resolved = {
      ...effect,
      targets: { $: "ObjectFilter", specific: chosen, zones: { $set: [...zones].sort((a, b) => a - b) } },
      is_targeted: false,
    };
  }
  const settled = list(resolved.targets?.specific);
  if (settled.length > 0 && (countsOthers(effect.amount) || countsOthers(effect.amount2))) {
    // "Attacking creatures you control get +1/+0 for each other attacking creature": each its own number.
    for (const id of settled) {
      const own = { ...resolved, targets: { ...resolved.targets!, specific: [id] } };
      if (effect.amount != null) own.amount = valueOtherThan(effect.amount, [id]);
      if (effect.amount2 != null) own.amount2 = valueOtherThan(effect.amount2, [id]);
      push(lockedAmounts(resolution, own));
    }
  } else push(lockedAmounts(resolution, resolved));
  // Aimed at named objects: only they can change (rules/layers' partial recompute).
  const aimed = list(resolved.targets?.specific);
  if (aimed.length > 0) invalidateObjects(game, aimed);
  else invalidateAllCharacteristics(game);
}

// -- players -------------------------------------------------------------------------------

registerExecutor(ir("EffectKind.PLAYER_WINS"), (resolution, effect) => {
  for (const pid of playersOf(resolution, effect)) playerWins(resolution.game, pid);
});

registerExecutor(ir("EffectKind.PLAYER_LOSES"), (resolution, effect) => {
  for (const pid of playersOf(resolution, effect)) playerLoses(resolution.game, pid, LossReason.EFFECT);
});

/** CR 731.1: "it becomes night"; "if it's neither day nor night, it becomes day". */
registerExecutor(ir("EffectKind.BECOME_DAY_NIGHT"), (resolution, effect) => {
  const [now, only] = list(effect.keywords);
  if (only === "if neither" && resolution.game.dayNight !== null) return;
  if (now === "day") becomeDay(resolution.game);
  else becomeNight(resolution.game);
});

registerExecutor(ir("EffectKind.BECOME_MONARCH"), (resolution, effect) => {
  const game = resolution.game;
  for (const pid of playersOf(resolution, effect)) {
    for (const p of game.players) p.isMonarch = p.id === pid;
    invalidateAllCharacteristics(game); // "as long as you're the monarch"
    emit(game, event(EventKind.BECAME_MONARCH, { player: pid }));
  }
});

/** "You may X. If you don't, ..." (CR 603.9 inverted): when the preceding option wasn't taken. */
registerExecutor(ir("EffectKind.IF_YOU_DONT"), (resolution, effect) => {
  if (resolution.didIt ?? resolution.remembered.length > 0) {
    skipTargets(resolution, list(effect.children));
    return;
  }
  const done = resolution.didIt;
  if (resolution.beforeTheMay !== null) resolution.remembered = resolution.beforeTheMay;
  execute(resolution, list(effect.children));
  resolution.didIt = done;
});

const isDefaultZeroValue = (v: Value | undefined): boolean =>
  v === undefined || (num(v.kind) === 0 && num(v.constant) === 0 && list(v.operands).length === 0);

/**
 * "You may pay {2}": whether it was paid is what an "if you do" asks (CR
 * 608.2c-d). A payment acts on no object, so "it" stays what it was; with
 * nothing named before, it is this permanent.
 */
registerExecutor(ir("EffectKind.PAY_COST"), (resolution, effect) => {
  const game = resolution.game;
  const printed = costToPay(resolution, effect);
  if (printed === null) return;
  const chosen = list(printed.components).find((c) => num(c.amount?.kind) === CHOSEN_AS_PAID);
  if (chosen !== undefined) return payChosenAmount(resolution, effect, printed, chosen);
  if (choosesX(resolution, printed)) nameX(resolution, printed, isDefaultZeroValue(effect.amount2) ? Infinity : countOf(resolution, { ...effect, amount: effect.amount2 } as Effect));
  const cost = withX(printed, xOf(resolution));
  let paid = false;
  for (const pid of playersOf(resolution, effect)) {
    if (canPayCost(game, pid, cost, { source: resolution.source }) && payCost(game, pid, cost, { source: resolution.source })) paid = true;
  }
  if (paid && resolution.remembered.length === 0) resolution.remembered.push(resolution.source);
  resolution.didIt = paid;
});

const MANA_X = { $: "ManaCost", symbols: [{ $: "ManaSymbol", kind: ManaSymbolKind.VARIABLE, text: "{X}" }] } as unknown as CostComponent["mana"];
const CHOSEN_AS_PAID: number = ir("ValueKind.CHOSEN_AS_PAID");
/** What "the amount of ... paid this way" is tallied under, by what was paid. */
const PAID_EVENT: ReadonlyMap<number, number> = new Map([
  [CostKind.PAY_ENERGY, EventKind.ENERGY_PAID], [CostKind.PAY_LIFE, EventKind.LIFE_LOST], [CostKind.MANA, EventKind.MANA_SPENT],
]);

/** An agent that says how much of something it pays, when that's its choice. */
export interface AmountChooser {
  chooseAmountToPay?(game: Game, player: PlayerId, what: number, least: number, most: number): number;
}

/**
 * "You may pay any amount of {E}" (CR 107.1c): each payer says how much, up
 * to what they have. All of it together is "that much" and "the amount of {E}
 * paid this way".
 */
function payChosenAmount(resolution: Resolution, effect: Effect, printed: Cost, chosen: CostComponent): void {
  const { game, source } = resolution;
  const least = num(chosen.amount?.constant);
  const asX: Cost = {
    ...printed,
    components: list(printed.components).map((c) =>
      c !== chosen ? c : num(c.kind) === CostKind.MANA ? { ...c, mana: MANA_X, amount: undefined } : { ...c, amount: { $: "Value", kind: ir("ValueKind.X") } },
    ),
  };
  let total = 0;
  let paid = false;
  for (const pid of playersOf(resolution, effect)) {
    const most = greatestPayable(asX, (each) => canPayCost(game, pid, each, { source }));
    if (most < least) continue;
    const said = (agentOf(game, pid) as AmountChooser | null)?.chooseAmountToPay?.(game, pid, num(chosen.kind), least, most) ?? most;
    const amount = Number.isInteger(said) && said >= least && said <= most ? said : most;
    if (!payCost(game, pid, withX(asX, amount), { source })) continue;
    paid = true;
    total += amount;
  }
  const event = PAID_EVENT.get(num(chosen.kind));
  if (event !== undefined) resolution.thisWay.set(event, (resolution.thisWay.get(event) ?? 0) + total);
  resolution.eventAmount = total;
  if (paid && resolution.remembered.length === 0) resolution.remembered.push(source);
  resolution.didIt = paid;
}

/** What X is here: the source's (CR 107.3a), as match/values.ts reads it. */
const xOf = (resolution: Resolution): number => resolution.game.objects.get(resolution.source)?.xValue ?? resolution.xValue;

/**
 * Whether X is still to be chosen as this is paid (CR 107.3f): in a triggered
 * ability, which has announced none - unless one of its targets depended on
 * it, and X was chosen with the target (triggers.ts).
 */
function choosesX(resolution: Resolution, cost: Cost): boolean {
  const ability = resolution.stackObject?.ability;
  return ability != null && num(ability.kind) === ir("AbilityKind.TRIGGERED") && readsX(cost) && !targetsDependOnX(list(ability.effects));
}

/** "Return another target Zombie creature card with mana value X": X has to be known to choose it. */
export function targetsDependOnX(effects: readonly Effect[]): boolean {
  return effects.some((e) => num(e.kind) !== ir("EffectKind.REFLEXIVE_TRIGGER") && ((isTargeted(e) && readsX(e.targets)) || targetsDependOnX(list(e.children))));
}

/** The payer names X, up to what they can pay; for the rest of the resolution it is that (CR 107.3i). */
function nameX(resolution: Resolution, cost: Cost, limit = Infinity): void {
  const { game, controller, source } = resolution;
  const most = Math.max(0, Math.min(limit, greatestPayable(cost, (each) => canPayCost(game, controller, each, { source }))));
  const said = (agentOf(game, controller) as XChooser | null)?.chooseX?.(game, controller, source, most) ?? most;
  const x = Number.isInteger(said) && said >= 0 && said <= most ? said : most;
  resolution.xValue = x;
  const object = game.objects.get(source);
  if (object !== undefined) object.xValue = x; // put back when the ability has resolved (stack.ts)
}

/** What a payment instruction charges; CR 702.24a: "its upkeep cost for each age counter" is one payment. */
function costToPay(resolution: Resolution, effect: Effect): Cost | null {
  if (effect.pay_cost == null) return null;
  const cost = settledCost(resolution, effect.pay_cost);
  return isDefaultZeroValue(effect.amount) ? cost : costTimes(cost, amountOf(resolution, effect));
}

/**
 * "Pays {1} for each artifact you control", "pays {X}, where X is this
 * creature's power": the cost as this resolution counts it (CR 608.2h). "You"
 * is this ability's controller, whoever pays, and "its" is what `about`, the
 * instruction the payment prevents, would act on.
 */
function settledCost(resolution: Resolution, cost: Cost, about?: Effect): Cost {
  if (list(cost.components).every((c) => c.scale == null && !countedNow(c.amount))) return cost;
  const earlier = resolution.remembered;
  if (about?.targets != null && !flag(about.targets.remembered)) {
    const cursor = resolution.targetIndex;
    const those = objectsOf(resolution, about).map((o) => o.id);
    resolution.targetIndex = cursor;
    if (those.length > 0) resolution.remembered = those;
  }
  try {
    const components = list(cost.components).flatMap((printed) => {
      // "An amount of {E} equal to that permanent's mana value" (Confiscation Coup)
      const component = countedNow(printed.amount) ? { ...printed, amount: { $: "Value" as const, constant: Math.max(0, valueOf(resolution, printed.amount!)) } } : printed;
      if (component.scale == null) return [component];
      const times = Math.max(0, valueOf(resolution, component.scale));
      return list(costTimes({ $: "Cost", components: [{ ...component, scale: null }] }, times).components);
    });
    return { ...cost, components };
  } finally {
    resolution.remembered = earlier;
  }
}

/** An amount only the resolution knows ("equal to *that permanent's* mana value", "equal to its mana value": Satya); any other is counted for whoever pays. */
const countedNow = (amount: Value | undefined): boolean => amount != null && (knownOnlyHere(amount) || flag(amount.of_affected));

/** A cost charged `times` times over: mana summed, other amounts multiplied, paid whole or not at all. */
function costTimes(cost: Cost, times: number): Cost {
  if (times === 1) return cost;
  if (times <= 0) return { $: "Cost", components: [] };
  const manaSymbols: unknown[] = [];
  const others: CostComponent[] = [];
  for (const component of list(cost.components)) {
    if (num(component.kind) === CostKind.MANA) {
      for (let i = 0; i < times; i += 1) manaSymbols.push(...list(component.mana?.symbols));
    } else {
      let each: Value = component.amount ?? { $: "Value" };
      if (isDefaultZeroValue(component.amount) && CONSUMING_COSTS.has(num(component.kind))) each = { $: "Value", constant: 1 };
      others.push({ ...component, amount: { $: "Value", kind: ir("ValueKind.PRODUCT"), constant: times, operands: [each] } });
    }
  }
  if (manaSymbols.length > 0) others.unshift({ $: "CostComponent", kind: CostKind.MANA as never, mana: { $: "ManaCost", symbols: manaSymbols as never } });
  return { $: "Cost", components: others };
}

/** CR 702.179a: speed becomes 1 if it was 0. */
registerExecutor(ir("EffectKind.START_ENGINES"), (resolution, effect) => {
  for (const pid of playersOf(resolution, effect)) {
    if (startEngines(player(resolution.game, pid))) emit(resolution.game, event(EventKind.SPEED_INCREASED, { player: pid, amount: 1 }));
  }
});

registerExecutor(ir("EffectKind.ADD_ENERGY"), (resolution, effect) => {
  const amount = amountOf(resolution, effect);
  for (const pid of playersOf(resolution, effect)) {
    player(resolution.game, pid).energy += amount;
    emit(resolution.game, event(EventKind.ENERGY_GAINED, { player: pid, amount }));
  }
});

registerExecutor(ir("EffectKind.EXTRA_LAND_DROP"), (resolution, effect) => {
  const amount = Math.max(1, amountOf(resolution, effect));
  for (const pid of playersOf(resolution, effect)) player(resolution.game, pid).maxLands += amount;
});

registerExecutor(ir("EffectKind.EXTRA_TURN"), (resolution, effect) => {
  const turns = Math.max(1, amountOf(resolution, effect)); // "two extra turns"
  for (const pid of playersOf(resolution, effect)) for (let n = 0; n < turns; n += 1) resolution.game.extraTurns.push(pid);
});

// -- the library (CR 701.23) ---------------------------------------------------------------

/**
 * Which cards the searching player finds, up to `wanted` of those that match
 * (CR 701.23a), in the order they name them. Fewer, or none, only when the
 * search asks for a quality (CR 701.23b); "search for a card" finds that many
 * (CR 701.23d). With no agent, the first ones in the library.
 */
function foundInSearch(game: Game, playerId: PlayerId, effect: Effect, matching: GameObject[], wanted: number): GameObject[] {
  const agent = agentFor(game, playerId) as ObjectChooser | null;
  const most = Math.min(wanted, matching.length);
  const picked = agent?.chooseObjects?.(game, playerId, effect, [...matching], most) ?? null;
  if (picked === null) return matching.slice(0, most);
  const kept = [...new Set(picked)].filter((o) => matching.includes(o)).slice(0, most);
  if (asksForAQuality(effect)) return kept;
  return [...kept, ...matching.filter((o) => !kept.includes(o))].slice(0, most);
}

/** What a search says of the cards as a group: "with different names", "with total mana value 6 or less", one of each. */
function saysTogether(spec: ObjectFilter | null): spec is ObjectFilter {
  return spec !== null && (Boolean(spec.together) || spec.total_mana_value != null);
}

/** Whether these cards can be found together (CR 701.23): each fits the description already. */
function fitTogether(resolution: Resolution, spec: ObjectFilter, cards: readonly GameObject[], scope: SearchScope): boolean {
  const game = resolution.game;
  const seen = cards.map((o) => characteristicsOf(game, o));
  const most = spec.total_mana_value;
  if (most != null && !compare(most.comparison, seen.reduce((sum, chars) => sum + charsManaValue(chars), 0), valueOf(resolution, most.value))) return false;
  const differ = (values: readonly (number | null)[]): boolean => new Set(values).size === values.length;
  switch (spec.together) {
    case "different names":
      return differentNames(seen);
    case "different powers":
      return differ(seen.map((chars) => chars.power));
    case "different mana values":
      return differ(seen.map((chars) => charsManaValue(chars)));
    case "share a land type":
      return allShare("land type", seen);
    case "share a creature type":
      return allShare("creature type", seen);
    case "one of each":
      return oneOfEach(cards.map((o) => list(spec.any_of).map((kind) => matchHooks().matches(game, o, kind, scope))));
    default:
      return true;
  }
}

interface SearchScope {
  source: ObjectId;
  controller: PlayerId;
  thatPlayer: PlayerId;
  remembered: readonly ObjectId[];
}

/** "A Forest card and a Plains card": whether each card found can stand for a different one of the kinds it `fits`. */
function oneOfEach(fits: readonly (readonly boolean[])[], used: readonly number[] = []): boolean {
  const next = fits[used.length];
  if (next === undefined) return true;
  return next.some((ok, kind) => ok && !used.includes(kind) && oneOfEach(fits, [...used, kind]));
}

/** As many cards as wanted that can be found together: the player's picks first, each kept if it fits the ones before. */
function groupFound(resolution: Resolution, playerId: PlayerId, effect: Effect, matching: GameObject[], wanted: number, scope: SearchScope): GameObject[] {
  const game = resolution.game;
  const agent = agentFor(game, playerId) as ObjectChooser | null;
  const most = Math.min(wanted, matching.length);
  const picked = agent?.chooseObjects?.(game, playerId, effect, [...matching], most) ?? null;
  const found: GameObject[] = [];
  const add = (from: readonly GameObject[]): void => {
    for (const card of from) {
      if (found.length < most && matching.includes(card) && !found.includes(card) && fitTogether(resolution, effect.targets!, [...found, card], scope)) {
        found.push(card);
      }
    }
  };
  add(picked ?? []);
  // Picks that don't go together leave room: a card more is what "up to two" and "a Forest and a Plains" are searched for.
  if (picked === null || picked.length > found.length) add(matching);
  return found;
}

/** Whether a search says what the cards must be ("a Demon card"), or only how many ("a card", "three cards"). */
function asksForAQuality(effect: Effect): boolean {
  if (flag(effect.targets?.up_to)) return true;
  const plain = DEFAULTS["ObjectFilter"]!;
  return Object.entries(effect.targets ?? {}).some(
    ([field, value]) => !SAYS_ONLY_HOW_MANY.has(field) && JSON.stringify(value) !== JSON.stringify(plain[field]),
  );
}

const SAYS_ONLY_HOW_MANY: ReadonlySet<string> = new Set(["$", "count", "up_to", "zones"]);

/**
 * CR 701.23: search a library, put what's found where it says (the
 * library, zone 0, compared against null: "put that card on top" goes on
 * top after the shuffle), then shuffle.
 */
registerExecutor(ir("EffectKind.SEARCH_LIBRARY"), (resolution, effect) => {
  const game = resolution.game;
  const spec = effect.targets ?? null;
  const anyNumber = spec !== null && spec.count == null && flag(spec.up_to);
  const wanted = Math.max(flag(spec?.up_to) && !anyNumber ? 0 : 1, amountOf(resolution, effect)); // "up to X", where X is 0: none
  const destination = effect.zone != null ? (num(effect.zone) as Zone) : Zone.HAND;
  const keywords = list(effect.keywords);
  // "Search your library for a card. If ..., put it onto the battlefield": found, and there until the text moves it.
  const stays = keywords.includes("stays");
  const rest = keywords.includes("other to hand") ? Zone.HAND : keywords.includes("other to graveyard") ? Zone.GRAVEYARD : keywords.includes("other to battlefield") ? Zone.BATTLEFIELD : null;
  const inFirst = rest === null ? Infinity : keywords.includes("first two") ? 2 : 1;
  // "Search target opponent's graveyard, hand, and library": you do, and the text says who shuffles.
  const youSearch = keywords.includes("you search");
  // Mindlock Orb, Shadow of Doubt (rules/dummies.ts): the search finds nothing (CR 101.2-3).
  const banned = searchingForbidden(game);
  const allFound: ObjectId[] = [];
  const before = resolution.remembered.slice();
  const onto = toEnterOn(resolution, effect, before);
  for (const pid of playersOf(resolution, effect)) {
    const p = player(game, pid);
    const searcher = youSearch ? resolution.controller : pid;
    // ... and Stranglehold, Ashiok: this player can't, or not by this (CR 101.2).
    const forbidden = banned || prohibited(game, Act.SEARCH_LIBRARY, { player: searcher, cause: resolution.controller }) !== null;
    const elsewhere = [Zone.GRAVEYARD, Zone.HAND].filter((zone) => list((spec?.zones as { $set?: number[] } | undefined)?.$set ?? []).includes(zone));
    // "Your graveyard, hand, and/or library": the player says which; those whose cards they know cost nothing to search.
    const inLibrary = !keywords.includes("and/or library") || (!forbidden && searchesTheLibraryToo(game, searcher, effect));
    if (forbidden && inLibrary) logRecord(game, "Players can't search libraries: the search finds nothing there", { kind: "restriction", player: searcher });
    const matching: GameObject[] = [];
    const looked = [...elsewhere.flatMap((zone) => (zone === Zone.GRAVEYARD ? p.graveyard : p.hand)), ...(inLibrary && !forbidden ? p.library.slice(0, searchedCards(game, searcher)) : [])];
    const scope = { source: resolution.source, controller: youSearch ? resolution.controller : pid, thatPlayer: pid, remembered: before };
    for (const id of looked) {
      const obj = game.objects.get(id);
      if (obj === undefined) continue;
      if (spec === null || matchHooks().matches(game, obj, spec, scope)) matching.push(obj);
    }
    let found = matching.length === 0 ? []
      : saysTogether(spec) ? groupFound(resolution, searcher, effect, matching, anyNumber ? matching.length : wanted, scope)
      : anyNumber ? anyNumberOf(game, searcher, effect, matching)
      : foundInSearch(game, searcher, effect, matching, wanted);
    // CR 701.23b: "all cards" may be left unfound only in a hidden zone.
    if (keywords.includes("all")) found = matching.filter((o) => o.zone === Zone.GRAVEYARD || found.includes(o));
    const tapped = keywords.includes("tapped"); // CR 614.1c
    // "... onto the battlefield with an additional +1/+1 counter on it" (CR 122.6): how many is `amount2`.
    const counters: [string, number][] = effect.counter_type ? [[effect.counter_type, Math.max(0, amount2Of(resolution, effect))]] : [];
    const onTop: GameObject[] = [];
    if (!stays) {
      found.forEach((obj, index) => {
        const where = index < inFirst ? destination : rest!;
        if (where === Zone.LIBRARY) {
          onTop.push(obj);
          return;
        }
        const toPlayer = keywords.includes("under your control") ? resolution.controller : pid;
        moveObject(game, obj, where, { toPlayer, tapped: tapped && index < inFirst, counters, ...(onto !== undefined && where === Zone.BATTLEFIELD ? { onto } : {}) });
      });
    }
    // What asks is "searches *their* library": one searching another player's isn't it.
    if (inLibrary && !forbidden && searcher === pid) emit(game, event(EventKind.SEARCHED_LIBRARY, { player: pid, amount: found.length }));
    if (!inLibrary || youSearch || keywords.includes("not shuffled yet")) {
      // Not searched, or shuffled by the instruction that follows.
    } else if (onTop.length > 0) {
      for (const obj of onTop) p.library.splice(p.library.indexOf(obj.id), 1);
      shuffleLibrary(game, pid);
      for (const obj of [...onTop].reverse()) p.library.unshift(obj.id);
    } else {
      shuffleLibrary(game, pid);
    }
    allFound.push(...found.map((o) => o.id));
    // With nothing found in a named player's zones, "that player" still is that player.
    if (!youSearch || found.length > 0) resolution.remembered = allFound.slice();
  }
});

/** "And/or library": whether the player searches their library as well as the zones they can already see. */
function searchesTheLibraryToo(game: Game, pid: PlayerId, effect: Effect): boolean {
  const agent = agentFor(game, pid) as { chooseOptional?(game: Game, player: PlayerId, effect: unknown): boolean } | null;
  return agent?.chooseOptional === undefined || agent.chooseOptional(game, pid, effect);
}

registerExecutor(ir("EffectKind.SHUFFLE"), (resolution, effect) => {
  for (const pid of playersOf(resolution, effect)) shuffleLibrary(resolution.game, pid);
});

// -- MTG Arena's digital-only mechanics (the parser's digital_mechanics.ts) -------------------

/** Seek: matching cards at random from the library, into the hand; "it" is what was found. */
registerExecutor(ir("EffectKind.SEEK"), (resolution, effect) => {
  const game = resolution.game;
  const count = countOf(resolution, effect);
  const found: ObjectId[] = [];
  for (const pid of playersOf(resolution, effect)) {
    const toZone = effect.zone == null ? Zone.HAND : (num(effect.zone) as Zone);
    found.push(...seek(game, pid, effect.targets ?? null, count, { source: resolution.source, controller: resolution.controller, toZone }).map((o) => o.id));
  }
  resolution.remembered = found;
});

/** Conjure: by name from the catalogue, or a duplicate of an object (keeping perpetual changes). */
registerExecutor(ir("EffectKind.CONJURE"), (resolution, effect) => {
  const game = resolution.game;
  const zone = effect.zone == null ? Zone.HAND : (num(effect.zone) as Zone);
  const count = countOf(resolution, effect);
  const keywords = list(effect.keywords);
  const tapped = keywords.includes("tapped");
  const fromTop = constantOf(effect.amount2 ?? { $: "Value" }) === 0 ? 0 : amount2Of(resolution, effect);
  const made: ObjectId[] = [];
  const players = playersOf(resolution, effect);
  const name = conjuredName(effect);
  if (name) {
    const card = catalogCard(game, name);
    if (card !== null) {
      for (const pid of players) {
        for (let i = 0; i < count; i += 1) {
          const obj = conjure(game, pid, card, zone, { tapped, fromTop, source: resolution.source });
          if (obj !== null) made.push(obj.id);
        }
      }
    }
  } else if (effect.targets != null) {
    const originals = objectsOf(resolution, effect);
    const keepPerpetual = keywords.includes("duplicate");
    for (const pid of players) {
      for (const original of originals) {
        for (let i = 0; i < count; i += 1) {
          const obj = conjureDuplicate(game, pid, original, zone, { keepPerpetual, tapped, source: resolution.source });
          if (obj !== null) made.push(obj.id);
        }
      }
    }
  }
  resolution.remembered = made;
});

/** Perpetually: each change bound to each object for good; the set settled now (CR 611.2c). */
registerExecutor(ir("EffectKind.PERPETUALLY"), (resolution, effect) => {
  const game = resolution.game;
  const objects = perpetualObjects(resolution, effect);
  const changes = [...walk(effect)].filter((node) => PERPETUAL_KINDS.has(num(node.kind)));
  const pt = new Set([ir("EffectKind.MODIFY_PT") as number, ir("EffectKind.SET_PT") as number]);
  for (const obj of objects) {
    for (const change of changes) {
      const amounts: [number, number] | null = pt.has(num(change.kind)) ? [amountOf(resolution, change), amountOf(resolution, change, true)] : null;
      perpetually(game, obj, change, resolution.controller, { amounts });
    }
  }
  if (objects.length > 0) resolution.remembered = objects.map((o) => o.id);
});

/** "A random" one is picked with the game's generator. */
function perpetualObjects(resolution: Resolution, effect: Effect): GameObject[] {
  if (!list(effect.keywords).includes("at random") || effect.targets == null) return objectsOf(resolution, effect);
  const spec = effect.targets;
  const pool = matchHooks().find(resolution.game, { ...spec, count: null, up_to: false }, { source: resolution.source, controller: resolution.controller });
  const wanted = spec.count != null ? valueOf(resolution, spec.count) : 1;
  const picked: GameObject[] = [];
  while (pool.length > 0 && picked.length < wanted) picked.push(pool.splice(randrange(resolution.game.rng, pool.length), 1)[0]!);
  return picked;
}

// -- looking, revealing, putting (CR 701.18, 701.20, 701.44) ------------------------------------

/** CR 701.20b: revealing moves nothing. */
registerExecutor(ir("EffectKind.REVEAL"), (resolution, effect) => {
  if (effect.targets == null && effect.from_zone != null && num(effect.from_zone) === Zone.HAND) {
    // "Target player reveals their hand": every card in it (CR 701.20a), and the player is who "that player" means.
    // "You may cast a spell from among those cards" (Mindclaw Shaman): the whole hand.
    resolution.pile = playersOf(resolution, effect).flatMap((pid) => player(resolution.game, pid).hand);
    resolution.pileDivided = false;
    show(resolution, resolution.pile.slice());
    return;
  }
  const shown = objectsOf(resolution, effect);
  if (isWholeHand(effect.targets)) {
    resolution.pile = shown.map((o) => o.id);
    resolution.pileDivided = false;
  }
  show(resolution, shown.map((o) => o.id));
  // "Reveal a card from your hand. ... that card", "reveal a creature card from among them and put it ...".
  if (effect.targets != null && !flag(effect.targets.source_only)) resolution.remembered = shown.map((o) => o.id);
  if (effect.targets != null && flag(effect.targets.from_pile)) {
    // "Reveal up to two ... from among them, then put the rest ...": the rest are the others.
    resolution.revealed = shown.map((o) => o.id);
    resolution.pile = resolution.pile.filter((id) => !resolution.revealed!.includes(id));
  }
});

/** "Look at that player's hand": all of it. */
function isWholeHand(spec: ObjectFilter | null | undefined): boolean {
  const zones = list((spec?.zones as { $set?: number[] } | undefined)?.$set ?? []);
  return spec != null && zones.length === 1 && zones[0] === Zone.HAND && spec.count == null && !flag(spec.up_to);
}

/** What agents may implement to decide which looked-at cards stay on top. */
interface TopOfLibraryChooser {
  /** Which of these to keep on top, topmost first. */
  chooseTopOfLibrary?(game: Game, player: PlayerId, looked: GameObject[], toGraveyard: boolean): readonly GameObject[];
}
interface LibraryArranger {
  /** The order cards go onto (topmost first) or under (bottommost last) a library in. */
  chooseLibraryOrder?(game: Game, player: PlayerId, cards: GameObject[], onTop: boolean): readonly GameObject[] | null;
}

/** The cards in the order this player says; as they were if they don't say, or leave one out. */
function arranged(game: Game, playerId: PlayerId, cards: GameObject[], onTop: boolean): GameObject[] {
  if (cards.length < 2) return cards;
  const said = (agentFor(game, playerId) as LibraryArranger | null)?.chooseLibraryOrder?.(game, playerId, [...cards], onTop) ?? null;
  return said !== null && said.length === cards.length && cards.every((o) => said.includes(o)) ? [...said] : cards;
}

/** Put cards on the top or bottom of their owners' libraries, topmost first; within a library no zone changes. */
function placeInLibrary(game: Game, cards: readonly GameObject[], onTop: boolean): void {
  for (const obj of onTop ? [...cards].reverse() : cards) {
    const lib = player(game, obj.owner).library;
    if (isLive(obj) && obj.zone === Zone.LIBRARY && lib.includes(obj.id)) {
      lib.splice(lib.indexOf(obj.id), 1);
      if (onTop) lib.unshift(obj.id);
      else lib.push(obj.id);
    } else {
      moveObject(game, obj, Zone.LIBRARY, { toPlayer: obj.owner, toTop: onTop });
    }
  }
}

/** Those of these cards the player keeps on top; with no agent, lands and cards of mana value 3 or less. */
function keptOnTop(game: Game, pid: PlayerId, looked: GameObject[], toGraveyard: boolean): GameObject[] {
  const said = (agentFor(game, pid) as TopOfLibraryChooser | null)?.chooseTopOfLibrary?.(game, pid, [...looked], toGraveyard) ?? null;
  if (said !== null) return [...new Set(said)].filter((o) => looked.includes(o));
  return looked.filter((obj) => {
    const printed = printedCharacteristics(game, obj);
    return isLand(printed) || charsManaValue(printed) <= 3;
  });
}

/**
 * Scry (CR 701.22a) and surveil (CR 701.25a): look at the top N; the rejects
 * go to the bottom or the graveyard, the rest back on top, in any order.
 */
function lookAtTop(resolution: Resolution, effect: Effect, toGraveyard: boolean): void {
  const game = resolution.game;
  const count = Math.max(0, amountOf(resolution, effect));
  if (!count) return;
  for (const pid of playersOf(resolution, effect)) {
    // CR 701.22d, 701.25d: with an empty library it's still a scry or a surveil.
    const looked = player(game, pid).library.slice(0, count).filter((id) => game.objects.has(id)).map((id) => game.objects.get(id)!);
    const keep = keptOnTop(game, pid, looked, toGraveyard);
    const rejected = looked.filter((o) => !keep.includes(o));
    if (toGraveyard) for (const obj of rejected) moveObject(game, obj, Zone.GRAVEYARD, { toPlayer: pid });
    else placeInLibrary(game, arranged(game, pid, rejected, false), false);
    placeInLibrary(game, keep, true);
    emit(game, event(toGraveyard ? EventKind.SURVEILLED : EventKind.SCRIED, { player: pid, amount: count }));
  }
}
registerExecutor(ir("EffectKind.SCRY"), (resolution, effect) => lookAtTop(resolution, effect, false));
registerExecutor(ir("EffectKind.SURVEIL"), (resolution, effect) => lookAtTop(resolution, effect, true));

/**
 * Put a card onto the battlefield without casting it: tapped, attacking
 * (enterAttacking decides, CR 506.3, 508.4), face down (CR 708.3),
 * transformed (CR 712.14a), under its owner's control (CR 610.3c).
 */
/**
 * The counters a permanent put onto the battlefield enters with: "with a
 * +1/+1 counter on it", and what was said of it after ("If a Hero enters this
 * way, it enters with an additional +1/+1 counter on it", CR 614.1c).
 */
function entersWith(resolution: Resolution, effect: Effect, obj: GameObject): { counters?: [string, number][] } {
  const counters: [string, number][] = effect.counter_type ? [[effect.counter_type, Math.max(0, amountOf(resolution, effect))]] : [];
  const about = resolution.remembered;
  const add = (said: Effect): void => {
    if (num(said.kind) === ir("EffectKind.ADD_COUNTERS")) {
      const amount = amountOf(resolution, said);
      if (amount > 0) counters.push([str(said.counter_type), amount]);
    } else if (num(said.kind) !== EK.CONDITIONAL || conditionHolds(resolution, said)) list(said.children).forEach(add);
  };
  resolution.remembered = [obj.id];
  list(effect.children).forEach(add);
  resolution.remembered = about;
  return counters.length > 0 ? { counters } : {};
}

registerExecutor(ir("EffectKind.PUT_ONTO_BATTLEFIELD"), (resolution, effect) => {
  const game = resolution.game;
  const keywords = list(effect.keywords);
  const tapped = keywords.includes("tapped");
  const attacking = keywords.includes("attacking");
  // "... tapped and attacking that opponent" (CR 508.4), or a planeswalker of theirs; nobody it can attack, and it isn't attacking.
  const named = keywords.includes("attacking that player") ? { defender: boundPlayer(resolution), orTheirPlaneswalker: keywords.includes("or their planeswalker") } : null;
  const paid = resolution.stackObject !== null ? resolution.stackObject.costPaidObjects.slice() : [];
  const before = resolution.remembered.slice();
  const objects = objectsOf(resolution, effect);
  const onto = toEnterOn(resolution, effect, before);
  // CR 110.2a: under the control of the player who put it there ("that player puts that card onto the battlefield").
  const putters = effect.players != null && !isTargeted(effect) ? playersOf(resolution, effect) : [];
  const who = putters.length === 1 ? putters[0]! : resolution.controller;
  for (const obj of objects) {
    if (!isLive(obj)) continue; // CR 400.7: the husk of something already moved
    const to = flag(effect.under_owners_control) || eachWithTheirOwn(effect) ? obj.owner : who;
    const permanent = moveObject(game, obj, Zone.BATTLEFIELD, {
      toPlayer: to,
      ...(keywords.includes("face down") ? { faceDown: "" } : {}),
      transformed: keywords.includes("transformed"),
      tapped,
      by: resolution.source,
      ...(onto !== undefined ? { onto } : {}),
      ...entersWith(resolution, effect, obj), // CR 122.6
    });
    permanent.controller = to;
    if (permanent !== obj) recordLink(game, resolution.source, permanent.id, linkOf(resolution)); // CR 607.2c
    invalidateAllCharacteristics(game);
    if (!isPermanent(permanent)) continue; // a replacement sent it elsewhere
    if (attacking && named === null) enterAttacking(game, permanent, { like: paid, beside: resolution.source });
    else if (attacking && named!.defender !== NO_PLAYER) enterAttacking(game, permanent, named!);
  }
});

/**
 * Put objects on the top or bottom of their owners' libraries ("random":
 * shuffled). Cards looked at go back in the order you say; other cards in the
 * one their owner says (CR 401.4). What was placed leaves the pile.
 */
registerExecutor(ir("EffectKind.PUT_ON_LIBRARY"), (resolution, effect) => {
  const { game, controller } = resolution;
  const keywords = list(effect.keywords);
  const onTop = num(effect.amount?.constant) >= 0 && !keywords.includes("bottom");
  const objects = objectsOf(resolution, effect).slice();
  const nth = onTop ? num(effect.amount2?.constant) : 0;
  if (nth > 1) {
    // "into its owner's library third from the top": N - 1 cards above it, or
    // the bottom of a library with fewer than N cards (CR 401.7). Python `_do_put_on_library`.
    for (const obj of objects) {
      const lib = player(game, obj.owner).library;
      if (isLive(obj) && obj.zone === Zone.LIBRARY && lib.includes(obj.id)) {
        lib.splice(lib.indexOf(obj.id), 1);
        lib.splice(Math.min(nth - 1, lib.length), 0, obj.id);
      } else {
        moveObject(game, obj, Zone.LIBRARY, { toPlayer: obj.owner, position: Math.min(nth - 1, lib.length) });
      }
    }
    return;
  }
  revealIfSaid(resolution, effect, objects);
  if (keywords.includes("random")) shuffle(game.rng, objects);
  for (const owner of new Set(objects.map((o) => o.owner))) {
    const theirs = objects.filter((o) => o.owner === owner);
    const arranger = theirs.every((o) => o.zone === Zone.LIBRARY) ? controller : owner;
    placeInLibrary(game, keywords.includes("random") ? theirs : arranged(game, arranger, theirs, onTop), onTop);
  }
  if (resolution.pile.length > 0) resolution.pile = resolution.pile.filter((id) => !objects.some((o) => o.id === id));
});

/** "Look at / reveal the top N": no card moves; they become the pile and "them". */
registerExecutor(ir("EffectKind.LOOK_AT_TOP"), (resolution, effect) => {
  const game = resolution.game;
  const count = Math.max(0, amountOf(resolution, effect));
  const pile: ObjectId[] = [];
  for (const pid of playersOf(resolution, effect)) pile.push(...player(game, pid).library.slice(0, count));
  resolution.pile = pile;
  resolution.pileDivided = false;
  resolution.remembered = pile.slice();
  if (list(effect.keywords).includes("reveal")) show(resolution, pile);
});

/**
 * "Reveal (exile) cards from the top of your library until you reveal a land
 * card": one at a time, up to and including the last one wanted, or the whole
 * library. All are the pile ("the rest"); those described are "that card".
 */
registerExecutor(ir("EffectKind.TOP_CARDS_UNTIL"), (resolution, effect) => {
  const game = resolution.game;
  const exiling = list(effect.keywords).includes("exile");
  const wanted = valueOf(resolution, effect.targets!.count!);
  const loose = { ...effect.targets!, count: null, up_to: false };
  const pile: ObjectId[] = [];
  const found: ObjectId[] = [];
  const scope = { source: resolution.source, controller: resolution.controller, thatPlayer: boundPlayer(resolution), remembered: resolution.remembered };
  for (const pid of playersOf(resolution, effect)) {
    let hits = 0;
    for (const id of player(game, pid).library.slice()) {
      if (hits >= wanted) break;
      let card = game.objects.get(id)!;
      if (exiling) card = exile(game, card, { source: resolution.source, linkId: linkOf(resolution) });
      else show(resolution, [id]);
      pile.push(card.id);
      if (matchHooks().matches(game, card, { ...loose, zones: { $set: [card.zone] } }, scope)) {
        hits += 1;
        found.push(card.id);
      }
    }
  }
  resolution.pile = pile;
  resolution.pileDivided = true; // "that card" is what was looked for
  resolution.revealed = null;
  resolution.remembered = found;
});

/**
 * CR 701.44a: reveal the top card. A land goes to hand; otherwise, even with no
 * card to reveal, a +1/+1 counter, and the card may go to the graveyard.
 */
registerExecutor(ir("EffectKind.EXPLORE"), (resolution, effect) => {
  const game = resolution.game;
  for (const obj of objectsOf(resolution, effect)) {
    const p = player(game, obj.controller);
    const top = p.library.length > 0 ? game.objects.get(p.library[0]!) : undefined;
    if (top !== undefined) emit(game, event(EventKind.REVEALED, { objectId: top.id, player: p.id }));
    if (top !== undefined && isLand(printedCharacteristics(game, top))) {
      moveObject(game, top, Zone.HAND, { toPlayer: p.id });
    } else {
      addCounters(game, obj, "+1/+1", 1, { source: resolution.source });
      if (top !== undefined && keptOnTop(game, p.id, [top], true).length === 0) moveObject(game, top, Zone.GRAVEYARD, { toPlayer: p.id });
    }
    emit(game, event(EventKind.EXPLORED, { objectId: obj.id, player: p.id }));
  }
});

// -- replacement and prevention from resolving spells (the parser's replacement.ts) ---------------

/**
 * A replacement effect made by a resolution (CR 614.1). Unearth's "if it
 * would leave, exile it instead" is bound to the permanent and used up
 * once (CR 400.7); the rest go through registerReplacement, and a shape
 * with no replacement kind is a continuous effect as before.
 */
registerExecutor(ir("EffectKind.REPLACEMENT"), (resolution, effect) => {
  const spec = effect.targets;
  if (num(effect.replacement_kind) !== ReplacementKind.REDIRECT_ZONE_CHANGE || effect.zone == null || spec == null || !flag(spec.source_only)) {
    if (num(effect.replacement_kind)) registerReplacement(resolution, effect);
    else registerContinuous(resolution, effect);
    return;
  }
  for (const obj of objectsOf(resolution, effect)) {
    if (!isPermanent(obj)) continue;
    registerReplacementEffect(resolution.game, newReplacementEffect({
      kind: ReplacementKind.REDIRECT_ZONE_CHANGE,
      eventKinds: new Set([EventKind.ZONE_CHANGE]),
      source: resolution.source,
      controller: resolution.controller,
      subject: { $: "ObjectFilter", specific: [obj.id], zones: { $set: [Zone.BATTLEFIELD] } },
      destination: num(effect.zone) as Zone,
      oneShot: true,
      text: effect.text ?? "",
    }));
  }
});

/**
 * CR 611.2, 614: lasts its duration whether or not its source survives; named
 * objects settled now, and so is an amount ("that much damage plus X", Taii
 * Wakeen: the X paid, CR 107.3, 608.2h).
 */
function registerReplacement(resolution: Resolution, effect: Effect): void {
  const game = resolution.game;
  const damage_source = namedNow(resolution, effect, effect.damage_source ?? null);
  if (damage_source === "nothing") return;
  const amount = effect.amount == null || num(effect.amount.kind) === CONSTANT_VALUE ? effect.amount : { $: "Value" as const, constant: amountOf(resolution, effect) };
  for (const [targets, players] of boundRecipients(resolution, effect)) {
    const built = replacementFromEffect({ ...effect, amount, targets, players, damage_source, is_targeted: false }, {
      source: resolution.source, controller: resolution.controller, duration: num(effect.duration), createdTurn: game.turn,
    });
    if (built !== null) registerReplacementEffect(game, built);
  }
}

type Recipient = [ObjectFilter | null, PlayerFilter | null];

/**
 * What a resolving replacement or prevention is about, one (objects,
 * players) pair per shield: targets and "it" become specific; with `each`,
 * one shield per object or player a mass filter matches now; otherwise the
 * filter stays live.
 */
function boundRecipients(resolution: Resolution, effect: Effect, each = false): Recipient[] {
  const one = (id: ObjectId): Recipient => [{ $: "ObjectFilter", specific: [id], zones: { $set: [] } }, null];
  const who = (pid: PlayerId): Recipient => [null, { $: "PlayerFilter", scope: PS.SPECIFIC as never, specific: pid }];
  const spec = effect.targets ?? null;
  if (isTargeted(effect)) {
    if (targetsAPlayer(effect)) return playersOf(resolution, effect).map(who);
    const chosen = targetsFor(resolution, effect);
    const objects = objectsOf(resolution, effect, chosen);
    return [...objects.map((o) => one(o.id)), ...targetedPlayers(legalOnes(resolution, effect, chosen)).map(who)];
  }
  if (spec !== null && flag(spec.remembered)) return objectsOf(resolution, effect).map((o) => one(o.id));
  if (each && spec !== null && !flag(spec.source_only)) {
    const pairs = objectsOf(resolution, effect).map((o) => one(o.id));
    if (effect.players != null) pairs.push(...playersOf(resolution, effect).map(who));
    return pairs;
  }
  if (each && spec === null && effect.players != null) return playersOf(resolution, effect).map(who);
  return [[spec, effect.players ?? null]];
}

/** CR 615: a prevention shield; -1 is "all", otherwise a size worked out now (CR 608.2h, 615.7). */
registerExecutor(ir("EffectKind.PREVENT_DAMAGE"), (resolution, effect) => {
  const game = resolution.game;
  const constant = constantOf(effect.amount ?? { $: "Value" });
  const everything = constant !== null && constant < 0;
  const size = everything ? -1 : amountOf(resolution, effect);
  if (!everything && size <= 0) return;
  const words = list(effect.keywords);
  // "Damage that would be dealt by it" (Ignoble Soldier): which one is known only now.
  let damage_source = namedNow(resolution, effect, effect.damage_source ?? null);
  if (damage_source === "nothing") return;
  if (words.includes(SOURCE_OF_YOUR_CHOICE)) {
    const chosen = chosenSource(resolution, damage_source);
    if (chosen === null) return;
    // CR 609.7b: its properties are asked about again as it would deal the damage.
    damage_source = { ...(damage_source ?? { $: "ObjectFilter" }), specific: [chosen.id], zones: { $set: [] } } as ObjectFilter;
  }
  const pairs = boundRecipients(resolution, effect, !everything);
  const more = list(effect.children).map((child) => aimedNow(resolution, child));
  for (const [targets, players] of pairs) {
    const built = replacementFromEffect({ ...effect, targets, players, damage_source, is_targeted: false, children: more }, {
      source: resolution.source, controller: resolution.controller, duration: num(effect.duration), createdTurn: game.turn,
    });
    if (built === null) continue;
    built.amount = size;
    built.oneShot = !everything || words.includes(NEXT_TIME);
    registerReplacementEffect(game, built);
  }
});

/** What it does besides, with the targets chosen for it as the spell was cast (Channel Harm). */
function aimedNow(resolution: Resolution, effect: Effect): Effect {
  if (!isTargeted(effect) || num(effect.kind) === ir("EffectKind.REFLEXIVE_TRIGGER")) {
    if (num(effect.kind) === ir("EffectKind.REFLEXIVE_TRIGGER")) return effect;
    return { ...effect, children: list(effect.children).map((child) => aimedNow(resolution, child)) };
  }
  const [recipient] = boundRecipients(resolution, effect);
  const [targets, players] = recipient ?? [{ $: "ObjectFilter", specific: [NO_OBJECT] } as ObjectFilter, null];
  return { ...effect, targets, players, is_targeted: false };
}

/** CR 614.9: damage that would be dealt to one thing is dealt to another. */
registerExecutor(ir("EffectKind.REDIRECT_DAMAGE"), (resolution, effect) => {
  const chosen = objectsOf(resolution, effect);
  if (chosen.length === 0) return;
  registerReplacementEffect(resolution.game, newReplacementEffect({
    kind: ReplacementKind.REDIRECT_DAMAGE,
    eventKinds: new Set([EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT]),
    source: resolution.source,
    controller: resolution.controller,
    redirectTo: chosen[0]!.id,
    text: effect.text || "redirect damage",
  }));
});

/** CR 208.2b by resolution: the choice made for the permanent the effect refers to. */
registerExecutor(ir("EffectKind.ENTERS_AS_CHOICE"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) {
    if (obj.zone === Zone.BATTLEFIELD) becomeChosenCharacteristics(resolution.game, obj, effect);
  }
});

// -- permanents and players, continued ---------------------------------------------------------

/** An effect turns a face-down permanent up (CR 708.7-8): no cost, so no megamorph counter. */
registerExecutor(ir("EffectKind.TURN_FACE_UP"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) turnFaceUp(resolution.game, obj);
});

/**
 * CR 702.26b: phased out, treated as not existing, back in at its
 * controller's next untap step. As in Python, CR 610.4 "phase out until
 * [event]" isn't implemented (the parser drops the "until").
 */
registerExecutor(ir("EffectKind.PHASE_OUT"), (resolution, effect) => {
  const game = resolution.game;
  for (const obj of objectsOf(resolution, effect)) {
    obj.phasedOut = true;
    obj.phasingScheduled = true;
    endWhileSourcePersists(game, obj.id); // CR 702.26f
    invalidateAllCharacteristics(game);
    emit(game, event(EventKind.PHASED_OUT, { objectId: obj.id, player: obj.controller }));
  }
});

/** CR 701.15: a regeneration shield. */
registerExecutor(ir("EffectKind.REGENERATE"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) obj.regenerationShields += 1;
});

/**
 * CR 701.37a: if not monstrous, N +1/+1 counters and it becomes monstrous
 * (CR 701.37b event). F93: monstrosity X with X = 0 puts no counter, and it
 * still becomes monstrous.
 */
registerExecutor(ir("EffectKind.MONSTROSITY"), (resolution, effect) => {
  const amount = Math.max(0, amountOf(resolution, effect));
  for (const obj of objectsOf(resolution, effect)) {
    if (counterCount(obj, "monstrous")) continue;
    if (amount > 0) addCounters(resolution.game, obj, "+1/+1", amount, { source: resolution.source });
    putObjectCounters(obj, "monstrous", 1);
    emit(resolution.game, event(EventKind.BECAME_MONSTROUS, { objectId: obj.id, player: obj.controller, source: resolution.source }));
  }
});

/** CR 701.43: N +1/+1 counters, only if it has none. */
registerExecutor(ir("EffectKind.ADAPT"), (resolution, effect) => {
  const amount = Math.max(1, amountOf(resolution, effect));
  for (const obj of objectsOf(resolution, effect)) {
    if (counterCount(obj, "+1/+1")) continue;
    addCounters(resolution.game, obj, "+1/+1", amount, { source: resolution.source });
  }
});

/**
 * CR 701.12a-b: each of the two players gains control of the other's, or, if
 * one is gone or the same player controls both, nothing happens. The base
 * moves too: no duration. The two are one filter's, or one each of the children's.
 */
registerExecutor(ir("EffectKind.EXCHANGE_CONTROL"), (resolution, effect) => {
  const slots = list(effect.children);
  const objects = slots.length > 0 ? slots.flatMap((slot) => objectsOf(resolution, slot)) : objectsOf(resolution, effect);
  const [first, second] = objects as [GameObject, GameObject];
  const there = (obj: GameObject): boolean => isLive(obj) && (obj.zone === Zone.BATTLEFIELD || obj.zone === Zone.STACK);
  resolution.didIt = objects.length === 2 && objects.every(there) && first.controller !== second.controller;
  if (!resolution.didIt) return;
  [first.controller, second.controller] = [second.controller, first.controller];
  [first.baseController, second.baseController] = [second.baseController, first.baseController];
  first.summoningSick = second.summoningSick = true;
  first.newlyControlled = second.newlyControlled = true;
  invalidateAllCharacteristics(resolution.game);
  for (const obj of objects) emit(resolution.game, event(EventKind.CONTROL_CHANGED, { objectId: obj.id, player: obj.controller }));
  // "Exchange control of this creature and target creature ... sacrifice that creature" (Volatile Stormdrake): the other one.
  const other = objects.filter((_, i) => !flag(slots[i]?.targets?.source_only));
  resolution.remembered = other.map((o) => o.id);
});

/**
 * CR 701.12c, 701.12g: two life totals, or a life total and this creature's
 * power or toughness, each become what the other was; life by gaining or
 * losing it. Nothing happens if a player couldn't be given the new total.
 */
registerExecutor(ir("EffectKind.EXCHANGE_LIFE"), (resolution, effect) => {
  const game = resolution.game;
  const players = playersOf(resolution, effect);
  const keywords = list(effect.keywords);
  resolution.didIt = false;
  const becomes = (pid: PlayerId, wanted: number): boolean => wanted === player(game, pid).life || !lifeChangeProhibited(game, pid, wanted > player(game, pid).life);
  const change = (pid: PlayerId, wanted: number): void => {
    const current = player(game, pid).life;
    if (wanted > current) gainLife(game, pid, wanted - current, { source: resolution.source });
    else if (wanted < current) loseLife(game, pid, current - wanted, { source: resolution.source });
  };
  const size = keywords.includes("with its toughness") ? "toughness" : keywords.includes("with its power") ? "power" : null;
  if (size !== null) {
    const creature = game.objects.get(resolution.source);
    const pid = players[0];
    if (pid === undefined || creature === undefined || !isLive(creature) || creature.zone !== Zone.BATTLEFIELD) return;
    const [life, value] = [player(game, pid).life, characteristicsOf(game, creature)[size]];
    if (value === null || !becomes(pid, value)) return;
    resolution.didIt = true;
    change(pid, value);
    const now = { $: "Value" as const, constant: life };
    const same = { $: "Value" as const, kind: ir("ValueKind.UNCHANGED") as never };
    registerContinuous(resolution, {
      $: "Effect", kind: ir("EffectKind.SET_PT"), targets: { $: "ObjectFilter", source_only: true },
      amount: size === "power" ? now : same, amount2: size === "toughness" ? now : same, duration: Duration.PERMANENT,
    });
    return;
  }
  if (keywords.includes("with you")) players.push(resolution.controller);
  const [first, second] = players as [PlayerId, PlayerId];
  if (players.length !== 2 || first === second) return;
  const [a, b] = [player(game, first).life, player(game, second).life];
  if (!becomes(first, b) || !becomes(second, a)) return;
  resolution.didIt = true;
  change(first, b);
  change(second, a);
});

/** CR 701.12d, 701.12f: all the cards of the two zones at once, even if one is empty. */
registerExecutor(ir("EffectKind.EXCHANGE_ZONES"), (resolution, effect) => {
  const game = resolution.game;
  const [one, other] = [num(effect.from_zone) as Zone, num(effect.zone) as Zone];
  for (const pid of playersOf(resolution, effect)) {
    const [there, here] = [one, other].map((zone) => zoneList(game, zone, pid).slice());
    for (const id of there!) moveObject(game, game.objects.get(id)!, other, { toPlayer: pid });
    for (const id of here!) moveObject(game, game.objects.get(id)!, one, { toPlayer: pid });
  }
});

/**
 * CR 724.1: the turn ends. Abilities still waiting to be put on the stack are
 * gone, everything on the stack is exiled, this spell too, and nobody is in
 * combat any more. Then the state-based actions are checked and the game goes
 * straight to the cleanup step (`runPriority`, `runTurn`).
 */
registerExecutor(ir("EffectKind.END_TURN"), (resolution) => {
  const game = resolution.game;
  game.pendingTriggers.length = 0;
  const resolving = resolution.stackObject as GameObject | null;
  const spells = game.stack.map((id) => game.objects.get(id)).filter((obj): obj is GameObject => obj !== undefined);
  if (resolving !== null && resolving.kind !== ObjectKind.ABILITY && isLive(resolving)) spells.push(resolving);
  for (const obj of spells) {
    if (obj.kind !== ObjectKind.ABILITY) exile(game, obj);
    else {
      removeFromZone(game, obj);
      game.objects.delete(obj.id);
    }
  }
  game.stack.length = 0;
  for (const obj of permanents(game)) removeFromCombat(game, obj);
  game.extraPhases = [];
  game.extraSteps = [];
  game.endTurnRequested = true;
  logRecord(game, "The turn ends immediately", { kind: "turn" });
});

registerExecutor(ir("EffectKind.SKIP_STEP"), (resolution, effect) => {
  resolution.game.skippedSteps.add(amountOf(resolution, effect) as Step);
});

registerExecutor(ir("EffectKind.ADD_EXPERIENCE"), (resolution, effect) => {
  const amount = Math.max(1, amountOf(resolution, effect));
  for (const pid of playersOf(resolution, effect)) player(resolution.game, pid).experience += amount;
});

/** CR 122.1: "each player gets two rad counters" - on the player (CR 728.1). */
registerExecutor(ir("EffectKind.ADD_PLAYER_COUNTERS"), (resolution, effect) => {
  const amount = amountOf(resolution, effect);
  const kind = str(effect.counter_type);
  if (kind === "") return;
  for (const pid of playersOf(resolution, effect)) givePlayerCounters(resolution.game, pid, kind, amount);
});

/** CR 701.64a-b: only a permanent, and it stays harnessed. */
registerExecutor(ir("EffectKind.HARNESS"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) {
    if (obj.zone === Zone.BATTLEFIELD && !obj.harnessed) {
      obj.harnessed = true;
      invalidateAllCharacteristics(resolution.game);
      logRecord(resolution.game, `#${obj.id} becomes harnessed`, { kind: "designation" });
    }
  }
});

/** CR 701.60a, c-d: suspected once, with menace and "This creature can't block" for as long as it is. */
registerExecutor(ir("EffectKind.SUSPECT"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) {
    if (obj.zone !== Zone.BATTLEFIELD || obj.suspected) continue;
    obj.suspected = true;
    registerContinuous(resolution, {
      $: "Effect", kind: ir("EffectKind.GRANT_ABILITY"), targets: { $: "ObjectFilter", specific: [obj.id] },
      granted_abilities: effect.granted_abilities, text: IS_SUSPECTED,
    } as unknown as Effect);
    logRecord(resolution.game, `#${obj.id} becomes suspected`, { kind: "designation" });
  }
});
const IS_SUSPECTED = "is suspected";

/** "It's no longer suspected", "each creature you control is no longer goaded". */
registerExecutor(ir("EffectKind.END_DESIGNATION"), (resolution, effect) => {
  const game = resolution.game;
  const what = list(effect.keywords);
  for (const obj of objectsOf(resolution, effect)) {
    if (what.includes("goaded")) {
      obj.goadedBy.clear();
      obj.goadedForGood.clear();
    }
    if (what.includes("suspected") && obj.suspected) {
      obj.suspected = false;
      game.continuousEffects = game.continuousEffects.filter((ce) => {
        const from = ce.effect as Effect;
        return str(from.text) !== IS_SUSPECTED || !list(from.targets?.specific).includes(obj.id);
      });
      invalidateAllCharacteristics(game);
    }
  }
});

/**
 * CR 701.63a-b: its controller creates an N/N white Spirit token unless they
 * put N +1/+1 counters on it, which they can only while it's there.
 */
registerExecutor(ir("EffectKind.ENDURE"), (resolution, effect) => {
  const game = resolution.game;
  const amount = amountOf(resolution, effect);
  if (amount <= 0) return;
  for (const obj of objectsOf(resolution, effect)) {
    const pid = obj.controller;
    const there = isLive(obj) && obj.zone === Zone.BATTLEFIELD;
    if (there && (agentOf(game, pid)?.chooseOptional?.(game, pid, effect) ?? true)) {
      addCounters(game, obj, "+1/+1", amount, { source: resolution.source });
      continue;
    }
    const size = { $: "Value", constant: amount };
    const spirit = { $: "TokenSpec", types: CardType.CREATURE, subtypes: ["Spirit"], colors: Color.WHITE, power: size, toughness: size };
    createTokens(game, spirit as never, pid, 1, { source: resolution.source });
  }
});

/** What agents may implement: 1 to add a time counter, -1 to remove one, 0 for neither. */
interface TimeTraveller {
  chooseTimeTravel?(game: Game, player: PlayerId, obj: GameObject): number;
}
/**
 * CR 701.56a: each permanent you control and suspended card you own in exile
 * with a time counter. By default a suspended card loses one and a permanent
 * gets another.
 */
registerExecutor(ir("EffectKind.TIME_TRAVEL"), (resolution) => {
  const { game, controller } = resolution;
  const timed = [
    ...permanents(game, controller),
    ...game.exile.map((id) => game.objects.get(id)!).filter((o) => o?.owner === controller && hasKeyword(characteristicsOf(game, o), "Suspend")),
  ].filter((o) => counterCount(o, "time") > 0);
  const agent = agentOf(game, controller) as TimeTraveller | null;
  for (const obj of timed) {
    const change = agent?.chooseTimeTravel?.(game, controller, obj) ?? (obj.zone === Zone.EXILE ? -1 : 1);
    if (change > 0) addCounters(game, obj, "time", 1, { source: resolution.source });
    else if (change < 0) removeCounters(game, obj, "time", 1, { source: resolution.source });
  }
});

/** What agents may implement to choose "an opponent". */
interface OpponentChooser {
  chooseOpponent?(game: Game, player: PlayerId, opponents: readonly PlayerId[], effect: Effect): PlayerId;
}
/** "An opponent": the one player named, or one of those named, whom you choose. */
function oneOpponent(resolution: Resolution, effect: Effect): PlayerId | null {
  const { game, controller } = resolution;
  let others = playersOf(resolution, effect).filter((p) => p !== controller);
  if (list(effect.keywords).includes("most life")) {
    // "A player with the most life or tied for most life" (The Black Gate) may be you; an opponent's is taken first.
    const named = playersOf(resolution, effect);
    const most = Math.max(...named.map((p) => player(game, p).life));
    others = [...others, ...named.filter((p) => p === controller)].filter((p) => player(game, p).life === most);
  }
  const said = others.length > 1 ? (agentOf(game, controller) as OpponentChooser | null)?.chooseOpponent?.(game, controller, others, effect) : undefined;
  return said !== undefined && others.includes(said) ? said : others[0] ?? null;
}

/** "Choose an opponent (at random).": that player, from here on. */
registerExecutor(ir("EffectKind.CHOOSE_PLAYER"), (resolution, effect) => {
  const chance = list(effect.keywords).includes("at random");
  const who = chance ? (atRandom(resolution.game, playersOf(resolution, effect), 1)[0] ?? null) : oneOpponent(resolution, effect);
  resolution.chosenPlayers = who === null ? [] : [who];
});

/** CR 701.29a: you look at the top cards of an opponent's library and put any number on the bottom; by default, all but lands. */
registerExecutor(ir("EffectKind.FATESEAL"), (resolution, effect) => {
  const { game, controller } = resolution;
  const whose = oneOpponent(resolution, effect);
  if (whose === null) return;
  const looked = player(game, whose).library.slice(0, Math.max(0, amountOf(resolution, effect))).map((id) => game.objects.get(id)!);
  const said = (agentFor(game, controller) as TopOfLibraryChooser | null)?.chooseTopOfLibrary?.(game, controller, [...looked], false) ?? null;
  const keep = said === null ? looked.filter((o) => isLand(printedCharacteristics(game, o))) : [...new Set(said)].filter((o) => looked.includes(o));
  placeInLibrary(game, arranged(game, controller, looked.filter((o) => !keep.includes(o)), false), false);
  placeInLibrary(game, keep, true);
});

/**
 * CR 701.30b-d: you and an opponent reveal your top cards at the same time,
 * then in turn order each decides whether theirs goes to the bottom, and
 * those cards move together. The higher mana value wins; a tie wins nothing.
 */
registerExecutor(ir("EffectKind.CLASH"), (resolution, effect) => {
  const { game, controller } = resolution;
  const other = oneOpponent(resolution, effect);
  game.clashWinner = NO_PLAYER;
  if (other === null) return;
  resolution.chosenPlayers = [other]; // "that player"
  const shown = apnapOrder(game)
    .filter((p) => p === controller || p === other)
    .map((pid) => ({ pid, card: game.objects.get(player(game, pid).library[0] ?? NO_OBJECT) }));
  for (const { pid, card } of shown) if (card !== undefined) emit(game, event(EventKind.REVEALED, { objectId: card.id, player: pid }));
  const worth = shown.map(({ card }) => (card === undefined ? -1 : charsManaValue(printedCharacteristics(game, card))));
  if (shown.length === 2 && worth[0] !== worth[1]) game.clashWinner = shown[worth[0]! > worth[1]! ? 0 : 1]!.pid;
  const down = shown.filter(({ pid, card }) => card !== undefined && keptOnTop(game, pid, [card], false).length === 0);
  for (const { card } of down) placeInLibrary(game, [card!], false);
  for (const { pid } of shown) emit(game, event(EventKind.CLASHED, { player: pid, amount: Number(game.clashWinner === pid) }));
});

/** Whether the controller takes an optional effect (resolve.py `_wants`). */
function wants(resolution: Resolution, effect: Effect): boolean {
  const agent = agentOf(resolution.game, resolution.controller);
  return agent?.chooseOptional === undefined ? true : !!agent.chooseOptional(resolution.game, resolution.controller, effect);
}

/** CR 702.95a, c: pair the soulbond creature with the creature that entered, or one its controller chooses. */
registerExecutor(ir("EffectKind.PAIR"), (resolution, effect) => {
  const game = resolution.game;
  const source = game.objects.get(resolution.source);
  if (source === undefined) return;
  const e = (resolution.stackObject?.triggerEvent as GameEvent | null) ?? null;
  let other = e !== null ? game.objects.get(e.objectId) : undefined;
  if (other === undefined || other.id === source.id) {
    const candidates = permanents(game, resolution.controller).filter(
      (o) => o.id !== source.id && isCreature(characteristicsOf(game, o)) && !isStillPaired(game, o),
    );
    if (candidates.length === 0) return;
    const agent = agentFor(game, resolution.controller) as { choosePair?(g: Game, p: PlayerId, s: GameObject, c: GameObject[]): GameObject } | null;
    other = agent?.choosePair?.(game, resolution.controller, source, candidates);
    if (other === undefined || !candidates.includes(other)) {
      const power = (o: GameObject) => characteristicsOf(game, o).power ?? 0;
      other = candidates.reduce((best, o) => (power(o) > power(best) || (power(o) === power(best) && o.id < best.id) ? o : best));
    }
  }
  if (wants(resolution, effect)) pair(game, source, other, resolution.controller);
});

/**
 * CR 700.3: separate into two piles (either may be empty), then a player
 * picks one. Defaults: alternate from the highest mana value down; choose
 * the pile with more total mana value, or less where the one chosen is lost
 * to the chooser ("the lesser pile"). Of a face-down pile (the first) only
 * the number of cards is known to whoever didn't separate them.
 */
registerExecutor(ir("EffectKind.SEPARATE_INTO_PILES"), (resolution, effect) => {
  const game = resolution.game;
  const keywords = list(effect.keywords);
  const separators = effect.actor == null ? [resolution.controller] : playersOf(resolution, { ...effect, targets: null, players: effect.actor, is_targeted: false } as Effect);
  // `players` chooses a pile; whose things they are, only where that player is the target.
  const objects = objectsOf(resolution, isTargeted(effect) ? effect : ({ ...effect, players: null } as Effect));
  const choosers = effect.players != null ? playersOf(resolution, effect) : [resolution.controller];
  const chooser = choosers[0] ?? resolution.controller;
  const picked: ObjectId[] = [];
  const rest: ObjectId[] = [];
  // "Each opponent separates the creatures they control": all before anything happens to them (CR 101.4).
  for (const separator of keywords.includes("each their own") ? separators : [separators[0] ?? resolution.controller]) {
    const theirs = keywords.includes("each their own") ? objects.filter((o) => o.controller === separator) : objects;
    if (theirs.length === 0) continue;
    const [one, other] = pilesOf(game, theirs.map((o) => o.id), separator, chooser, keywords);
    picked.push(...one);
    rest.push(...other);
  }
  resolution.remembered = picked.slice();
  execute(resolution, list(effect.children));
  resolution.remembered = rest.slice();
  execute(resolution, list(effect.otherwise));
});

/** What one player separated, as the pile another chose and the other one. */
function pilesOf(game: Game, ids: ObjectId[], separator: PlayerId, chooser: PlayerId, keywords: readonly string[]): [ObjectId[], ObjectId[]] {
  const worth = (id: ObjectId) => charsManaValue(characteristicsOf(game, game.objects.get(id)!));
  const sepAgent = agentFor(game, separator) as { separatePiles?(g: Game, p: PlayerId, ids: ObjectId[]): ObjectId[] | null } | null;
  let first = sepAgent?.separatePiles?.(game, separator, ids.slice()) ?? null;
  if (first === null) first = [...ids].sort((a, b) => worth(b) - worth(a) || a - b).filter((_, i) => i % 2 === 0);
  const inFirst = new Set(first);
  const piles = [ids.filter((id) => inFirst.has(id)), ids.filter((id) => !inFirst.has(id))] as const;
  logRecord(game, `Piles: ${piles[0].length} and ${piles[1].length}`, { kind: "effect" });
  const hidden = keywords.includes("the first face down") && separator !== chooser;
  const pickAgent = agentFor(game, chooser) as { choosePile?(g: Game, p: PlayerId, a: ObjectId[], b: ObjectId[], firstFaceDown: boolean): number } | null;
  let chosen = pickAgent?.choosePile?.(game, chooser, piles[0].slice(), piles[1].slice(), hidden);
  if (chosen !== 0 && chosen !== 1) {
    const sum = (pile: readonly ObjectId[]) => pile.reduce((total, id) => total + 1 + worth(id), 0);
    const [a, b] = [hidden ? piles[0].length * UNSEEN_CARD : sum(piles[0]), sum(piles[1])];
    chosen = (keywords.includes("the lesser pile") ? a <= b : a >= b) ? 0 : 1;
  }
  return chosen === 0 ? [piles[0].slice(), piles[1].slice()] : [piles[1].slice(), piles[0].slice()];
}
/** What a card nobody has shown is taken to be worth beside others' mana values and one. */
const UNSEEN_CARD = 3;

/** CR 702.171a, c: saddled until end of turn, by the creatures tapped to pay. */
registerExecutor(ir("EffectKind.BECOME_SADDLED"), (resolution, effect) => {
  const game = resolution.game;
  for (const obj of objectsOf(resolution, effect)) {
    if (obj.zone !== Zone.BATTLEFIELD) continue;
    obj.saddledTurn = game.turn;
    obj.saddledBy = obj.costPaidObjects.slice();
    logRecord(game, `#${obj.id} becomes saddled`, { kind: "designation" });
    emit(game, event(EventKind.BECAME_SADDLED, { objectId: obj.id, player: obj.controller }));
  }
});

/** CR 702.112b: renowned until it leaves the battlefield. */
registerExecutor(ir("EffectKind.BECOME_RENOWNED"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) {
    if (obj.zone === Zone.BATTLEFIELD && !obj.renowned) {
      obj.renowned = true;
      invalidateAllCharacteristics(resolution.game);
      logRecord(resolution.game, `#${obj.id} becomes renowned`, { kind: "designation" });
      emit(resolution.game, event(EventKind.BECAME_RENOWNED, { objectId: obj.id, player: obj.controller, source: resolution.source }));
    }
  }
});

/** CR 702.55a-b: exile the haunt card from the graveyard, haunting the target. */
registerExecutor(ir("EffectKind.HAUNT"), (resolution, effect) => {
  const game = resolution.game;
  const haunted = objectsOf(resolution, effect);
  let card = game.objects.get(resolution.source);
  if (card !== undefined && !isLive(card)) card = game.objects.get(card.supersededBy);
  if (card === undefined || !isLive(card) || card.zone !== Zone.GRAVEYARD) return;
  const exiled = moveObject(game, card, Zone.EXILE, { toPlayer: card.owner });
  if (haunted.length > 0) {
    exiled.haunting = haunted[0]!.id;
    logRecord(game, `#${exiled.id} haunts #${haunted[0]!.id}`, { kind: "effect" });
  }
});

registerExecutor(ir("EffectKind.TAKE_INITIATIVE"), (resolution, effect) => {
  for (const pid of playersOf(resolution, effect)) takeInitiative(resolution.game, pid);
});

// PORT: TURN_FACE_DOWN, MANIFEST, RING_TEMPTS and
// SACRIFICE_BLOCKERS_AT_END_OF_COMBAT call the parser's CR 700 modules
// (cr708, cr701_ring), not published yet; BLOCKS_SOURCE_IF_ABLE needs
// the requirements half of restrictions (comes with combat). Logged and
// skipped until then.

// -- choices, modes, designations, casting during a resolution, turn changes ----------------------

/** CR 701.55: each facing player, in APNAP order, picks an option and all of it happens. */
registerExecutor(ir("EffectKind.VILLAINOUS_CHOICE"), (resolution, effect) => {
  const game = resolution.game;
  const options = list(effect.children);
  if (options.length === 0) return;
  const facing = new Set(playersOf(resolution, effect));
  const previous = resolution.thatPlayer;
  for (const pid of apnapOrder(game).filter((p) => facing.has(p))) {
    const agent = agentFor(game, pid) as { chooseVillainousOption?(g: Game, p: PlayerId, o: readonly Effect[]): number } | null;
    const picked = agent?.chooseVillainousOption?.(game, pid, options);
    const index = typeof picked === "number" && picked >= 0 && picked < options.length ? picked : 0;
    logRecord(game, `${player(game, pid).name} chooses: ${options[index]!.text || index}`, { kind: "choice", player: pid });
    resolution.thatPlayer = pid;
    executeOne(resolution, options[index]!);
  }
  resolution.thatPlayer = previous;
});

const TAP_IT: number = ir("EffectKind.TAP");
const UNTAP_IT: number = ir("EffectKind.UNTAP");

/** CR 700.2: only the modes chosen on announcement (a mana ability's ride on the resolution, CR 605.3b). */
registerExecutor(ir("EffectKind.CHOOSE_MODE"), (resolution, effect) => {
  const children = list(effect.children);
  if (choosesAsItResolves(effect)) {
    const { game, controller, source } = resolution;
    const options = children.map((child, i): [number, Effect, number] => [i, child, 1]);
    // "You and defending player each discard a card or sacrifice a permanent": the player it is asked of.
    const chooser = effect.players == null ? controller : playersOf(resolution, effect)[0] ?? controller;
    const said = (agentOf(game, chooser) as ModeChooser | null)?.chooseModes?.(game, chooser, source, options, 1)?.[0];
    // Left to itself, the first that does something for what gets it: loyalty for a planeswalker, +1/+1 for a creature.
    const of = game.objects.get(resolution.remembered[0] ?? source);
    const isCreature = of !== undefined && hasType(characteristicsOf(game, of), CardType.CREATURE);
    // To tap what is tapped, or untap what is untapped, does nothing (CR 701.26a-b).
    const already = (child: Effect): boolean => {
      const kind = num(child.kind);
      if (kind !== TAP_IT && kind !== UNTAP_IT) return false;
      return objectsOf(resolution, child).every((each) => each.tapped === (kind === TAP_IT));
    };
    const wasted = (child: Effect): boolean => already(child) || (str(child.counter_type) === "loyalty" ? isCreature : of !== undefined && !isCreature && str(child.counter_type) === "+1/+1");
    const best = children.find((child) => !wasted(child)) ?? children[0]!;
    executeOne(resolution, children[said ?? -1] ?? best);
    return;
  }
  const chosen = resolution.stackObject !== null ? resolution.stackObject.chosenModes : resolution.chosenModes;
  for (const index of chosen) if (index >= 0 && index < children.length) executeOne(resolution, children[index]!);
});

/** CR 716.2a: "this Class's level becomes N", announced to its watchers (CR 716.2). */
registerExecutor(ir("EffectKind.SET_CLASS_LEVEL"), (resolution, effect) => {
  const amount = amountOf(resolution, effect);
  for (const obj of objectsOf(resolution, effect)) {
    if (classLevel(resolution.game, obj.id) === amount) continue;
    setClassLevel(resolution.game, obj.id, amount);
    logRecord(resolution.game, `#${obj.id} becomes level ${amount}`, { kind: "class-level", player: obj.controller });
    emit(resolution.game, event(EventKind.CLASS_LEVEL_GAINED, { objectId: obj.id, player: obj.controller, amount }));
  }
});

registerExecutor(ir("EffectKind.BECOME_SOLVED"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) becomeSolved(resolution.game, obj.id);
});

registerExecutor(ir("EffectKind.FLIP_PERMANENT"), (resolution, effect) => {
  for (const obj of objectsOf(resolution, effect)) flip(resolution.game, obj);
});

/**
 * CR 115.7: change the targets of something on the stack; each new target
 * legal and not one already chosen (CR 115.3), else the old one stays. A
 * spell's new targets are its controller's choice, as a copy's are.
 */
registerExecutor(ir("EffectKind.CHANGE_TARGETS"), (resolution, effect) => {
  const game = resolution.game;
  for (const obj of objectsOf(resolution, effect)) {
    if (obj.zone !== Zone.STACK) continue;
    if (effect.new_targets != null) {
      // "... to this creature" (CR 115.7a-b), while it's still there.
      const self = game.objects.get(resolution.source);
      if (self !== undefined && isLive(self) && self.zone === Zone.BATTLEFIELD) changeATarget(game, obj, self.id);
      continue;
    }
    if (obj.ability === null) {
      chooseNewTargets(game, obj, resolution.controller);
      continue;
    }
    const whose = { game, controller: obj.controller, source: game.objects.get(obj.source) ?? obj };
    const nodes = targetedNodes(list(obj.ability.effects), obj.chosenModes.length > 0 ? obj.chosenModes : null, whose).filter((n) => n.targets != null);
    const rebuilt: number[][] = [];
    let changed = false;
    nodes.forEach((node, index) => {
      const current = index < obj.targets.length ? obj.targets[index]! : [];
      const source = game.objects.get(obj.source) ?? obj;
      const legal = candidatesFor(game, source, node, obj.controller, playerNamedBy(obj.triggerEvent as GameEvent | null))
        .filter((id) => id !== obj.id && !current.includes(id)); // CR 115.5, 115.7a
      if (legal.length === 0) {
        rebuilt.push(current.slice());
        return;
      }
      rebuilt.push([legal[0]!]);
      changed = true;
    });
    if (changed) {
      obj.targets = rebuilt;
      logRecord(game, `Targets changed for #${obj.id}`, { kind: "effect" });
    }
  }
});

/**
 * CR 614.1a: "If that spell would be put into your graveyard, exile it
 * instead" (Torrential Gearhulk), or "an instant or sorcery spell cast this
 * way" (Bilbo), about the spell this instruction just cast (rules/zones.ts).
 */
function exiledAfter(game: Game, effect: Effect, spell: GameObject): void {
  const which = str(effect.exile_after);
  if (which === "") return;
  if (which === "instant or sorcery" && (characteristicsOf(game, spell).typeLine.types & INSTANT_OR_SORCERY) === 0) return;
  spell.exiledInsteadOfGraveyard = true;
}

/** The X chosen for a spell cast now for a cost with {X} in it (CR 107.3a): what its player says, or all they can pay. */
function xToPay(resolution: Resolution, price: Cost): number {
  const { game, controller, source } = resolution;
  const most = Math.max(0, greatestPayable(price, (each) => canPayCost(game, controller, each, { source })));
  const said = (agentOf(game, controller) as AmountChooser | null)?.chooseAmountToPay?.(game, controller, CostKind.MANA, 0, most) ?? most;
  return Number.isInteger(said) && said >= 0 && said <= most ? said : most;
}

/** CR 118.5: cast without paying the mana cost (cascade, suspend, rebound): still casting. */
registerExecutor(ir("EffectKind.CAST_WITHOUT_PAYING"), (resolution, effect) => {
  const game = resolution.game;
  if (effect.players != null && num(effect.players.scope) !== PS.YOU) {
    // "They may cast that card without paying its mana cost": it's theirs to cast (CR 608.2g).
    const { controller } = resolution;
    for (const pid of playersOf(resolution, effect)) {
      resolution.controller = pid;
      try {
        EXECUTORS.get(num(effect.kind))!(resolution, { ...effect, players: null } as unknown as Effect);
      } finally {
        resolution.controller = controller;
      }
    }
    return;
  }
  if (flag(effect.cast_a_copy)) {
    castACopyWithoutPaying(resolution, effect);
    return;
  }
  const chosen = objectsOf(resolution, effect);
  // "You may cast a spell from among them": if the first can't be cast, another.
  const spec = effect.targets;
  const among = spec != null && flag(spec.from_pile) && spec.count != null;
  const others = among ? objectsOf(resolution, { ...effect, targets: { ...spec, count: null } }).filter((o) => !chosen.includes(o)) : [];
  let left = among ? chosen.length : Infinity;
  for (const obj of [...chosen, ...others]) {
    if (left <= 0) break;
    if (obj.zone === Zone.BATTLEFIELD || obj.zone === Zone.STACK) continue;
    if (!list(effect.keywords).includes("if able") && !wants(resolution, effect)) continue; // "... casts it if able"
    // "By paying life equal to its mana value rather than paying its mana cost" (CR 118.9).
    const price = effect.pay_cost as Cost | null | undefined;
    if (price != null) {
      const keyword = list(effect.keywords)[0] ?? ""; // "if its madness cost was paid"
      obj.alternativeCostOffered = priceFor({ $: "AlternativeCost", cost: price, keyword }, faceCharacteristics(game, obj, num(effect.face_index)));
    } else obj.castWithoutPaying = true;
    try {
      const xValue = price != null && asksForX(price) ? xToPay(resolution, price) : 0;
      const spell = castSpell(game, resolution.controller, action(ActionKind.CAST_SPELL, { source: obj.id, faceIndex: num(effect.face_index), xValue }));
      if (list(effect.keywords).includes("Suspend")) spell.alternativeCostPaid = "Suspend"; // CR 702.62a: "cast this way"
      exiledAfter(game, effect, spell);
      left -= 1;
    } catch (e) {
      if (!(e instanceof CastError)) throw e;
      obj.castWithoutPaying = false;
      obj.alternativeCostOffered = null;
      logRecord(game, `Free cast abandoned: ${e.message}`, { kind: "illegal" });
    }
  }
});

/** CR 707.12: cast a copy of the object, owned by who casts it (CR 112.2a); an uncast copy is left for CR 704.5e. */
function castACopyWithoutPaying(resolution: Resolution, effect: Effect): void {
  const game = resolution.game;
  const spec = effect.targets;
  let originals: GameObject[];
  if (spec == null || flag(spec.source_only)) {
    const original = game.objects.get(resolution.source);
    originals = original !== undefined && original.card != null ? [original] : [];
  } else {
    originals = objectsOf(resolution, effect);
  }
  for (const original of originals) {
    const zone = effect.zone != null ? (num(effect.zone) as Zone) : original.zone;
    const copy = createObject(game, original.card, resolution.controller, zone, { kind: ObjectKind.COPY, faceIndex: original.faceIndex });
    if (!wants(resolution, effect)) continue;
    copy.castWithoutPaying = true;
    try {
      castSpell(game, resolution.controller, action(ActionKind.CAST_SPELL, { source: copy.id, faceIndex: num(effect.face_index) }));
    } catch (e) {
      if (!(e instanceof CastError)) throw e;
      logRecord(game, `Free cast of a copy abandoned: ${e.message}`, { kind: "illegal" });
    }
  }
}

/** CR 702.85a: against this spell's mana value as it last existed. */
registerExecutor(ir("EffectKind.CASCADE"), (resolution) => {
  const spell = resolution.game.objects.get(resolution.source);
  if (spell === undefined) return;
  const below = charsManaValue(characteristicsOf(resolution.game, spell));
  exileUntilAFreeCast(resolution, (mv) => mv < below, false);
});

/** CR 701.57a: discover N. */
registerExecutor(ir("EffectKind.DISCOVER"), (resolution, effect) => {
  const limit = amountOf(resolution, effect);
  const found = exileUntilAFreeCast(resolution, (mv) => mv <= limit, true);
  // "The discovered card" (CR 701.57c): that one, cast or not, as it was in exile.
  resolution.remembered = found === null ? [] : [found];
});

/**
 * Cascade and discover: exile from the top until a nonland card that fits;
 * it may be cast free (discover: else to hand); the rest go to the bottom in
 * a random order (the game's generator).
 */
function exileUntilAFreeCast(resolution: Resolution, fits: (manaValue: number) => boolean, toHandIfNotCast: boolean): ObjectId | null {
  const game = resolution.game;
  const pid = resolution.controller;
  const library = player(game, pid).library;
  const exiled: GameObject[] = [];
  let hit: GameObject | null = null;
  while (library.length > 0) {
    const card = game.objects.get(library[0]!)!;
    const moved = moveObject(game, card, Zone.EXILE, { toPlayer: card.owner });
    const chars = characteristicsOf(game, moved);
    if (!isLand(chars) && fits(charsManaValue(chars))) {
      hit = moved;
      break;
    }
    exiled.push(moved);
  }
  if (hit !== null) {
    let cast = false;
    if (wants(resolution, { $: "Effect", kind: ir("EffectKind.CAST_WITHOUT_PAYING"), text: "cast it free" })) {
      hit.castWithoutPaying = true;
      try {
        castSpell(game, pid, action(ActionKind.CAST_SPELL, { source: hit.id }));
        cast = true;
      } catch (e) {
        if (!(e instanceof CastError)) throw e;
        hit.castWithoutPaying = false;
        logRecord(game, `Free cast abandoned: ${e.message}`, { kind: "illegal" });
      }
    }
    if (!cast) {
      if (toHandIfNotCast) moveObject(game, hit, Zone.HAND, { toPlayer: hit.owner });
      else exiled.push(hit);
    }
  }
  shuffle(game.rng, exiled);
  for (const obj of exiled) if (isLive(obj) && obj.zone === Zone.EXILE) moveObject(game, obj, Zone.LIBRARY, { toPlayer: obj.owner });
  return hit?.id ?? null;
}

/**
 * CR 702.60a: "Ripple N" means "When you cast this spell, you may reveal the
 * top N cards of your library ... you may cast any of those cards with the
 * same name as this spell without paying their mana costs, then put all
 * revealed cards not cast this way on the bottom of your library in any
 * order." The name is the spell's as it last existed if it has left the
 * stack (CR 608.2h). Departure: each card cast is moved to exile first and
 * cast from there (the engine casts free from exile, as cascade does), not
 * from the library; the bottom order is the library's order.
 */
function ripple(resolution: Resolution, effect: Effect): void {
  const game = resolution.game;
  const pid = resolution.controller;
  const spell = game.objects.get(resolution.source);
  if (spell === undefined) return;
  const name = characteristicsOf(game, spell).name;
  const n = Math.max(0, amountOf(resolution, effect));
  const library = player(game, pid).library;
  const revealed = library.slice(0, n).map((id) => game.objects.get(id)!).filter((o) => o !== undefined);
  for (const obj of revealed) emit(game, event(EventKind.REVEALED, { objectId: obj.id, player: obj.owner }));
  const rest: GameObject[] = [];
  for (const card of revealed) {
    if (characteristicsOf(game, card).name !== name || !wants(resolution, { $: "Effect", kind: ir("EffectKind.CAST_WITHOUT_PAYING"), text: "cast it free" } as Effect)) {
      rest.push(card);
      continue;
    }
    const moved = moveObject(game, card, Zone.EXILE, { toPlayer: card.owner });
    moved.castWithoutPaying = true;
    try {
      castSpell(game, pid, action(ActionKind.CAST_SPELL, { source: moved.id }));
    } catch (e) {
      if (!(e instanceof CastError)) throw e;
      moved.castWithoutPaying = false;
      logRecord(game, `Free cast abandoned: ${e.message}`, { kind: "illegal" });
      moveObject(game, moved, Zone.LIBRARY, { toPlayer: moved.owner }); // to the bottom
    }
  }
  for (const card of rest) {
    if (card.zone !== Zone.LIBRARY) continue;
    const lib = player(game, card.owner).library;
    const i = lib.indexOf(card.id);
    if (i >= 0) {
      lib.splice(i, 1);
      lib.push(card.id);
    }
  }
}

/** CR 611.2a: "until end of turn, you may ...", about cards already spoken of, chosen targets, or a kind of card. */
registerExecutor(ir("EffectKind.PERMISSION"), (resolution, effect) => {
  const named = effect.targets != null && (flag(effect.targets.remembered) || flag(effect.targets.source_only) || flag(effect.targets.from_pile) || flag(effect.is_targeted));
  givePermission(resolution.game, effect, named ? objectsOf(resolution, effect).map((o) => o.id) : null, resolution.source, resolution.controller);
});

/** CR 601.3: play from elsewhere; a land uses the land drop (CR 305.2), a spell pays its cost. */
registerExecutor(ir("EffectKind.PLAY_FROM_ZONE"), (resolution, effect) => {
  const game = resolution.game;
  for (const obj of objectsOf(resolution, effect)) {
    if (!wants(resolution, effect)) continue;
    const p = player(game, resolution.controller);
    try {
      if (isLand(characteristicsOf(game, obj))) {
        if (!mayPlayAnotherLand(game, p.id)) continue;
        playLand(game, resolution.controller, action(ActionKind.PLAY_LAND, { source: obj.id }));
      } else {
        const cast = action(ActionKind.CAST_SPELL, { source: obj.id, faceIndex: num(effect.face_index) });
        exiledAfter(game, effect, castSpell(game, resolution.controller, cast, { manaOfAnyType: list(effect.keywords).includes("any mana") }));
      }
    } catch (e) {
      if (!(e instanceof CastError)) throw e;
      logRecord(game, `Play abandoned: ${e.message}`, { kind: "illegal" });
    }
  }
});

/** CR 500.8: an extra phase after this one (the amount names it; main by default). */
registerExecutor(ir("EffectKind.EXTRA_PHASE"), (resolution, effect) => {
  const c = constantOf(effect.amount ?? { $: "Value" });
  const phase = (c ? c : Phase.PRECOMBAT_MAIN) as Phase;
  const afterMain = effect.amount2 != null ? constantOf(effect.amount2) : 0;
  resolution.game.extraPhases.push(afterMain ? { ...extraPhase(phase), afterMain } : phase);
  logRecord(resolution.game, `Extra phase ${phase}`, { kind: "effect" });
});

/** "At the beginning of that combat, ...": kept with the combat phase just added, for `runExtras`. */
registerExecutor(ir("EffectKind.IN_EXTRA_PHASE"), (resolution, effect) => {
  const phases = resolution.game.extraPhases;
  const at = phases.map((e) => extraPhase(e).phase).lastIndexOf(Phase.COMBAT);
  if (at < 0) return;
  const { source, controller } = resolution;
  const remembered = currentIncarnations(resolution);
  // "Only the chosen creatures can attack": which those are is settled now.
  const named = (spec: ObjectFilter | null | undefined): ObjectFilter | null | undefined =>
    spec?.not_matching == null
      ? spec
      : { ...spec, not_matching: list(spec.not_matching).map((n) => (flag(n.remembered) ? { $: "ObjectFilter", specific: [...remembered], zones: { $set: [] } } : n)) as never };
  const effects = list(effect.children).map((child) => ({
    ...child,
    targets: named(child.targets),
    restrictions: list(child.restrictions).map((r) => ({ ...r, subject: named(r.subject) })),
  })) as Effect[];
  const phase = extraPhase(phases[at]!);
  phases[at] = { ...phase, riders: [...phase.riders, { effects, source, controller, remembered }] };
});

/** CR 500.8: an extra step after this one. */
registerExecutor(ir("EffectKind.EXTRA_STEP"), (resolution, effect) => {
  const c = constantOf(effect.amount ?? { $: "Value" });
  const step = (c ? c : Step.MAIN) as Step;
  resolution.game.extraSteps.push(step);
  logRecord(resolution.game, `Extra step ${step}`, { kind: "effect" });
});

/** Skip the whole untap step, its turn-based actions included. */
registerExecutor(ir("EffectKind.UNTAP_STEP_SKIP"), (resolution) => {
  resolution.game.skippedSteps.add(Step.UNTAP);
});

/** CR 701.38: each player votes, starting with the controller, for one of the words or one of the objects. */
registerExecutor(ir("EffectKind.VOTE"), (resolution, effect) => {
  const { game, controller } = resolution;
  const options = list(effect.keywords).map((word) => str(word));
  const voters = new Set(playersOf(resolution, effect));
  if (effect.targets == null) {
    holdVote(game, controller, voters, (pid) => {
      const said = (agentFor(game, pid) as Voter | null)?.chooseVote?.(game, pid, options, controller);
      // With nobody to ask: the controller for the first choice, the others for the last.
      return options[said ?? (pid === controller ? 0 : options.length - 1)] ?? options[0] ?? null;
    });
    return;
  }
  const candidates = matchHooks().find(game, effect.targets, { source: resolution.source, controller, thatPlayer: boundPlayer(resolution) }).map((obj) => obj.id);
  holdVote(game, controller, voters, (pid) => {
    if (candidates.length === 0) return null;
    const said = (agentFor(game, pid) as Voter | null)?.chooseObjectToVoteFor?.(game, pid, candidates, controller);
    return String(said !== undefined && candidates.includes(said) ? said : candidates[0]);
  });
  resolution.remembered = mostVoted(game).map(Number);
});

/** "For each money vote, choose a permanent owned by the voter ...": once per vote, that voter being "that player". */
registerExecutor(ir("EffectKind.FOR_EACH_VOTE"), (resolution, effect) => {
  for (const pid of votersFor(resolution.game, str(list(effect.keywords)[0]))) {
    asThatPlayer(resolution, pid, () => execute(resolution, list(effect.children)));
  }
});

/** How many times the resolving object's `keyword` cost was paid (CR 608.2h: as it last existed). */
function timesPaidFor(resolution: Resolution, keyword: string): number {
  let obj: GameObject | undefined | null = resolution.stackObject;
  if (obj === null || obj.ability !== null) obj = resolution.game.objects.get(resolution.source);
  return obj == null ? 0 : timesPaid(resolution.game, obj, keyword);
}

/** CR 702.33d, 702.157a: the children once per payment of the cost named first. */
registerExecutor(ir("EffectKind.REPEAT_PER_PAYMENT"), (resolution, effect) => {
  const keyword = list(effect.keywords)[0];
  if (keyword === undefined) return;
  for (let i = timesPaidFor(resolution, keyword); i > 0; i -= 1) execute(resolution, list(effect.children));
});

/** CR 702.174b: the promised gift, with that opponent as "that player"; CR 702.174c's event. */
registerExecutor(ir("EffectKind.GIVE_GIFT"), (resolution, effect) => {
  const game = resolution.game;
  let obj: GameObject | undefined | null = resolution.stackObject;
  if (obj === null || obj.ability !== null) obj = game.objects.get(resolution.source);
  if (obj == null || obj.chosenPlayer === NO_PLAYER) return;
  const recipient = obj.chosenPlayer;
  if (player(game, recipient).hasLost) return;
  const before = resolution.thatPlayer;
  resolution.thatPlayer = recipient;
  try {
    execute(resolution, list(effect.children));
  } finally {
    resolution.thatPlayer = before;
  }
  emit(game, event(EventKind.GIFT_GIVEN, { objectId: obj.id, player: resolution.controller, data: [recipient] }));
});

// -- players, the game ---------------------------------------------------------------------------

/** CR 723.1: control another player during their next turn; of yourself, nothing (CR 723.9). */
registerExecutor(ir("EffectKind.CONTROL_PLAYER"), (resolution, effect) => {
  const game = resolution.game;
  for (const pid of playersOf(resolution, effect)) {
    if (pid === resolution.controller) {
      releasePlayer(game, pid);
      continue;
    }
    controlPlayer(game, pid, resolution.controller);
  }
});

/** CR 727.1: the game ends with no winner or loser; the controller starts the new one (CR 727.1a). */
registerExecutor(ir("EffectKind.RESTART_GAME"), (resolution) => {
  const game = resolution.game;
  game.restartRequested = true;
  game.restartStartingPlayer = resolution.controller;
  logRecord(game, "The game will restart; no player wins or loses this one", { kind: "restart", player: resolution.controller });
});

/** CR 722.3a, c: a permanent with a prepare spell becomes prepared. */
registerExecutor(ir("EffectKind.BECOME_PREPARED"), (resolution, effect) => {
  const un = list(effect.keywords).includes("unprepared"); // CR 722.3b
  for (const obj of objectsOf(resolution, effect)) {
    if (un) becomeUnprepared(resolution.game, obj.id);
    else becomePrepared(resolution.game, obj);
  }
});

// -- choosing a quality (CR 614.1b) ---------------------------------------------------------------

/**
 * Choose a creature type, card name or colour, recorded on the permanent
 * that asked. A colour the payment planner needed is the one chosen (CR
 * 605.3b). With no agent: the commonest among what the chooser has.
 */
registerExecutor(ir("EffectKind.CHOOSE_QUALITY"), (resolution, effect) => {
  const game = resolution.game;
  const obj = game.objects.get(resolution.source);
  if (obj === undefined) return;
  const [kind = "creature type", ...barred] = list(effect.keywords);
  const wanted = resolution.manaColor;
  if (kind === "color" && wanted && singleColors(wanted).length === 1) {
    obj.chosenColor = wanted;
    invalidateAllCharacteristics(game);
    return;
  }
  const agent = agentFor(game, resolution.controller) as { chooseQuality?(g: Game, p: PlayerId, kind: string, narrowed: readonly string[]): unknown } | null;
  if (agent?.chooseQuality !== undefined) {
    const picked = agent.chooseQuality(game, resolution.controller, kind, barred);
    if (picked != null) {
      if (kind === "color") obj.chosenColor = Number(picked);
      else if (kind === "card name") obj.chosenName = String(picked);
      else if (kind === "word" || kind === "odd or even") obj.chosenWord = String(picked);
      else if (kind === "number") obj.chosenNumber = Number(picked);
      else if (kind === "player" || kind === "opponent") obj.chosenPlayer = Number(picked) as PlayerId;
      else obj.chosenType = String(picked);
      invalidateAllCharacteristics(game);
      return;
    }
  }
  if (kind === "color") obj.chosenColor = commonestColour(game, resolution.controller, barred);
  else if (kind === "card name") obj.chosenName = commonestOpposingName(game, resolution.controller, barred); // CR 201.4 stand-in
  else if (kind === "word") obj.chosenWord = barred[0] ?? "";
  else if (kind === "odd or even") obj.chosenWord = likelierParity(game, resolution.controller);
  else if (kind === "number") obj.chosenNumber = likelyNumber(game, resolution.controller, obj, barred.map(Number));
  else if (kind === "player" || kind === "opponent") obj.chosenPlayer = healthiestOpponent(game, resolution.controller);
  else if (kind === "land type" && barred.length > 0 && !barred.includes("basic")) obj.chosenType = barred[0]!; // "choose Island or Swamp"
  else obj.chosenType = commonestSubtype(game, resolution.controller, kind, kind === "card type" ? barred : []);
  invalidateAllCharacteristics(game);
});

/** With no agent: the opponent with the most life, the first in turn order among equals. */
function healthiestOpponent(game: Game, controller: PlayerId): PlayerId {
  const others = apnapOrder(game).filter((p) => p !== controller);
  return others.reduce((best, p) => (player(game, p).life > player(game, best).life ? p : best), others[0] ?? NO_PLAYER);
}

/** With no agent: the parity more of the opponents' creatures than of the chooser's own have. */
function likelierParity(game: Game, controller: PlayerId): string {
  let odd = 0;
  for (const id of game.battlefield) {
    const obj = game.objects.get(id);
    if (obj === undefined || !isCreature(characteristicsOf(game, obj))) continue;
    odd += (obj.controller === controller ? -1 : 1) * (charsManaValue(characteristicsOf(game, obj)) % 2 !== 0 ? 1 : -1);
  }
  return odd > 0 ? "odd" : "even";
}

/**
 * With no agent: for a permanent, the mana value most nonland permanents and
 * commanders of the opponents have; for a spell or a passing ability, the
 * least that spares every creature of the chooser's. Within the bounds given.
 */
function likelyNumber(game: Game, controller: PlayerId, obj: GameObject, [least = 0, most = 20]: readonly number[]): number {
  const within = (n: number): number => Math.min(Math.max(n, least), most);
  const mine = [...game.battlefield].map((id) => game.objects.get(id)!).filter((o) => o !== undefined);
  if (obj.zone !== Zone.BATTLEFIELD) {
    return within(1 + Math.max(0, ...mine.filter((o) => o.controller === controller && isCreature(characteristicsOf(game, o))).map((o) => characteristicsOf(game, o).power ?? 0)));
  }
  const counts = new Map<number, number>();
  for (const o of [...mine, ...game.command.map((id) => game.objects.get(id)!)]) {
    if (o === undefined || o.controller === controller || o.card === null || hasType(characteristicsOf(game, o), CardType.LAND)) continue;
    const n = charsManaValue(characteristicsOf(game, o));
    if (n >= least && n <= most) counts.set(n, (counts.get(n) ?? 0) + 1);
  }
  const [best] = [...counts].sort((a, b) => b[1] - a[1] || a[0] - b[0]);
  return best === undefined ? within(3) : best[0];
}

const byCountThenName = (a: [string, number], b: [string, number]): number => b[1] - a[1] || (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0);

/** Whether a card of this type line may be named: "a nonland card name", "a card name other than a basic land card name" (CR 201.4). */
function mayBeNamed(line: TypeLine, narrowed: readonly string[]): boolean {
  return narrowed.every((word) => {
    if (word === "not basic land") return (line.types & CardType.LAND) === 0 || (line.supertypes & Supertype.BASIC) === 0;
    const type = CardType[word.replace(/^non/, "").toUpperCase() as keyof typeof CardType] as number;
    return ((line.types & type) !== 0) !== word.startsWith("non");
  });
}

/** The name an opponent has most of on the battlefield, among those that may be named; ties by name. */
function commonestOpposingName(game: Game, controller: PlayerId, narrowed: readonly string[]): string {
  const seen = new Map<string, number>();
  for (const opponent of game.players.filter((p) => p.id !== controller && !p.hasLost)) {
    for (const obj of permanents(game, opponent.id)) {
      const { name, typeLine } = characteristicsOf(game, obj);
      if (name && mayBeNamed(typeLine, narrowed)) seen.set(name, (seen.get(name) ?? 0) + 1);
    }
  }
  return [...seen].sort(byCountThenName)[0]?.[0] ?? "";
}

const BASIC_LAND_TYPES = ["Forest", "Island", "Mountain", "Plains", "Swamp"];
const CARD_TYPES_TO_CHOOSE = ["creature", "artifact", "enchantment", "instant", "land", "planeswalker", "sorcery"];

/** The words of a type line a choice of this kind can be made from (CR 205.2a, 205.3i, 205.3m). */
function qualitiesOf(typeLine: TypeLine, kind: string): readonly string[] {
  if (kind === "card type") return CARD_TYPES_TO_CHOOSE.filter((name) => (typeLine.types & (CardType[name.toUpperCase() as keyof typeof CardType] as number)) !== 0);
  if (kind === "land type") return typeLine.subtypes.filter((name) => BASIC_LAND_TYPES.includes(name));
  return creatureTypesOf(typeLine);
}

/** The creature, land or card type this player has most of, on the battlefield and in hand; ties by name. */
function commonestSubtype(game: Game, pid: PlayerId, kind: string, menu: readonly string[] = []): string {
  const tally = new Map<string, number>();
  for (const zone of [game.battlefield, player(game, pid).hand]) {
    for (const id of zone) {
      const obj = game.objects.get(id);
      if (obj === undefined || obj.controller !== pid) continue;
      for (const quality of qualitiesOf(characteristicsOf(game, obj).typeLine, kind)) if (menu.length === 0 || menu.includes(quality)) tally.set(quality, (tally.get(quality) ?? 0) + 1);
    }
  }
  const found = [...tally].sort(byCountThenName)[0]?.[0];
  if (found !== undefined) return found;
  // A choice has to be made even with nothing to go by (CR 608.2d).
  return kind === "land type" ? BASIC_LAND_TYPES[0]! : kind === "card type" ? (menu[0] ?? CARD_TYPES_TO_CHOOSE[0]!) : "Human";
}

const COLOUR_BITS: Readonly<Record<string, number>> = { white: Color.WHITE, blue: Color.BLUE, black: Color.BLACK, red: Color.RED, green: Color.GREEN };

/** The colour this player has most of among their permanents, of those they may choose ("not blue" bars one); ties to the lowest bit. */
function commonestColour(game: Game, pid: PlayerId, barred: readonly string[]): number {
  const open = [1, 2, 4, 8, 16].filter((bit) => !barred.some((word) => COLOUR_BITS[word.replace("not ", "")] === bit));
  const tally = new Map<number, number>();
  for (const id of game.battlefield) {
    const obj = game.objects.get(id);
    if (obj === undefined || obj.controller !== pid) continue;
    const colors = characteristicsOf(game, obj).colors as number;
    for (const bit of open) if (colors & bit) tally.set(bit, (tally.get(bit) ?? 0) + 1);
  }
  if (tally.size === 0) return open[0] ?? 0;
  const best = Math.max(...tally.values());
  return Math.min(...[...tally].filter(([, c]) => c === best).map(([b]) => b));
}

/**
 * "... onto the battlefield attached to enchanted creature / target opponent":
 * what it can enter on, as target ids (the parser's `clauses._attached_to`, a
 * DESIGNATE child); undefined when the text doesn't say (CR 303.4f, 303.4i).
 * "Attached to a creature you control" leaves the pick to the one who puts it
 * there. Read after the cards that move, whose targets come first.
 */
function toEnterOn(resolution: Resolution, effect: Effect, before: readonly ObjectId[]): number[] | undefined {
  if (!list(effect.keywords).includes(ATTACHED_TO)) return undefined;
  const child = list(effect.children).find((c) => num(c.kind) === ir("EffectKind.DESIGNATE"));
  if (child === undefined) return [];
  const moved = resolution.remembered;
  resolution.remembered = [...before]; // "that creature": not the cards just chosen
  try {
    if (child.targets == null) return playersOf(resolution, child).map(playerTarget);
    const { targets } = child;
    if (isTargeted(child) || flag(targets.remembered)) return objectsOf(resolution, child).map((o) => o.id);
    const scope = { source: resolution.source, controller: resolution.controller, thatPlayer: boundPlayer(resolution), remembered: before };
    return matchHooks().find(resolution.game, { ...targets, count: null }, scope).map((o) => o.id);
  } finally {
    resolution.remembered = moved;
  }
}

installReplacementHooks({
  // CR 614.1a, 614.6: what else the modified event does, at once; "that creature's power" is as it last was (CR 608.2h).
  carryOut: (game, giver, effects, about, e) =>
    execute(newResolution(game, giver.id, giver.controller, {
      remembered: [...about],
      ...(e === undefined ? {} : { eventAmount: e.amount, triggerEvent: e, didIt: true }),
    }), effects),
});

/**
 * Triggered abilities (CR 603). Ported from
 * mtgfish/rules/cr600_spells_and_abilities/cr603_triggers.py.
 *
 * A triggered ability does not go on the stack when it triggers. It triggers,
 * is noted (`game.pendingTriggers`), and then goes on the stack the next time
 * a player would receive priority (CR 603.3b) - which is why a creature can
 * die, its dies-trigger can be noted, and the trigger still resolves though
 * the creature is long gone.
 *
 * The intervening-if clause (CR 603.4) is checked twice: once when the
 * ability would trigger and again as it resolves.
 */

import { additionalTriggers, putHideawayTriggers, silencedBy } from "../dummies";
import type { Ability, Condition, Effect, ObjectFilter, TriggerCondition } from "../../ir";
import { CardType, Zone } from "../../kernel/enums";
import { event, EventKind, looksBackInTime, playerNamedBy, withAmount, type GameEvent } from "../../kernel/events";
import { agentFor, apnapOrder, livingPlayers, logRecord, opponents, targetedCountKey, turnHistoryCountKey, zoneList, type Game } from "../../kernel/game";
import { counterCount, isLive, newGameObject, ObjectKind, type GameObject } from "../../kernel/gameobject";
import { matchHooks } from "../../kernel/hooks";
import { PlayerScope } from "../match/enums";
import { allocateObjectId, allocateTimestamp, NO_OBJECT, NO_PLAYER, playerTarget, type ObjectId, type PlayerId } from "../../kernel/ids";
import { abilityKeyword, hasKeyword, hasType } from "../cr200_parts_of_a_card/characteristics";
import { Act, prohibited } from "../cr500_turn_structure/restrictions";
import type { Agent } from "../cr100_game_concepts/priority";
import { emit } from "../emit";
import { flag, ir, irEqual, list, num, numSet, str } from "../ir_read";
import { standingConditionHolds } from "../static_effects";
import { abilitiesElsewhere, characteristicsOf, printedCharacteristics } from "./layers";
import { chooseModes, modalEffect, noteChosenModes } from "./modes";
import { execute, newResolution, targetsDependOnX } from "./resolve";
import { includesPlayers, targetOptional, targetsAPlayer, walk } from "./effect_props";
import { greatestPayable, readsX, type XChooser } from "../cr100_game_concepts/x_value";
import { canPayCost } from "./paying";
import { CastError } from "./cast_error";
import { TURN_OBJECT_EVENTS, turnObjectCount } from "../turn_objects";
import { doneThisTurn, measuredAgainstIt } from "./about";
import { abilityIsTargeted, announceDivision, announceTargets, candidatesFor, candidatesForEach, settleTargetChoices, targetablePlayers, targetBounds, targetedNodes } from "./targeting";

const TRIGGERED: number = ir("AbilityKind.TRIGGERED");
const STATIC: number = ir("AbilityKind.STATIC");
const ALWAYS: number = ir("ConditionKind.ALWAYS");
const EXTRA_TRIGGER: number = ir("EffectKind.EXTRA_TRIGGER");
const ADD_MANA: number = ir("EffectKind.ADD_MANA");

/**
 * An ability that has triggered and is waiting for the stack (CR 603.3).
 *
 * `controller` is captured when the ability triggers, not read off the
 * source when it goes on the stack (CR 603.3d): by then the source may be
 * gone - a token that ceased to exist, or a permanent whose owner left the
 * game (CR 800.4a).
 */
export interface PendingTrigger {
  source: ObjectId;
  ability: Ability;
  event: GameEvent;
  controller: PlayerId;
  /** `game.eventBatch` when it triggered - which "one or more" trigger a later event of the batch folds into (CR 603.2c). */
  batch: number;
}

/** Python `PendingTrigger(source, ability, event, controller, batch=-1)`. */
export function pendingTrigger(source: ObjectId, ability: Ability, e: GameEvent, controller: PlayerId, batch = -1): PendingTrigger {
  return { source, ability, event: e, controller, batch };
}

/**
 * A trigger created by a resolving spell or ability (CR 603.7), from
 * abilities.py `DelayedTrigger`. It fires at most once unless `repeating`.
 */
export interface DelayedTrigger {
  trigger: TriggerCondition;
  effects: readonly Effect[];
  controller: PlayerId;
  source: ObjectId;
  repeating: boolean;
  expired: boolean;
  /** Objects the effect referred to when it was created (CR 603.7c). */
  remembered: readonly ObjectId[];
  /** "Until end of turn, whenever ..." (High Tide): it stops after this turn. */
  lastTurn?: number;
  /** "Until your next turn, whenever ...": it ends with the other effects of that duration (durations.ts). */
  duration?: number;
  createdTurn?: number;
  /** "That turn's end step" (Final Fortune): the extra turn's place among those waiting, until it is taken; then `onlyTurn`. */
  extraTurnAt?: number | undefined;
  /** It triggers during this turn only. */
  onlyTurn?: number;
  /** A whole ability of its own: its condition is asked as any triggered ability's is, and "it" is what that names. */
  own?: Ability;
}

export function delayedTrigger(
  trigger: TriggerCondition,
  effects: readonly Effect[],
  controller: PlayerId,
  source: ObjectId,
  options: { repeating?: boolean; remembered?: readonly ObjectId[] } = {},
): DelayedTrigger {
  return {
    trigger,
    effects,
    controller,
    source,
    repeating: options.repeating ?? false,
    expired: false,
    remembered: (options.remembered ?? []).slice(),
  };
}

const pendingOf = (game: Game): PendingTrigger[] => game.pendingTriggers as PendingTrigger[];
const delayedOf = (game: Game): DelayedTrigger[] => game.delayedTriggers as DelayedTrigger[];

/**
 * Zones scanned for triggered abilities. The library is deliberately
 * excluded: no printed triggered ability functions from a library.
 */
const WATCHED_SHARED_ZONES: readonly Zone[] = [Zone.BATTLEFIELD, Zone.COMMAND, Zone.STACK, Zone.EXILE];
const WATCHED_PLAYER_ZONES: readonly Zone[] = [Zone.GRAVEYARD, Zone.HAND];

type Found = [GameObject, Ability][];

const isAlways = (c: Condition | null | undefined): boolean => c == null || num(c.kind) === ALWAYS;
const eventKinds = (t: TriggerCondition): Set<number> => numSet(t.event_kinds);
const functionsIn = (t: TriggerCondition): Set<number> => numSet(t.functions_in, [Zone.BATTLEFIELD]);

/** A canonical string for an ability, where Python keyed sets by its value. */
function abilityKey(ability: Ability): string {
  return stableJson(ability);
}
function stableJson(value: unknown): string {
  if (value === null || typeof value !== "object") return JSON.stringify(value) ?? "null";
  if (Array.isArray(value)) return `[${value.map(stableJson).join(",")}]`;
  const record = value as Record<string, unknown>;
  const keys = Object.keys(record)
    .filter((k) => record[k] !== undefined)
    .sort();
  return `{${keys.map((k) => `${JSON.stringify(k)}:${stableJson(record[k])}`).join(",")}}`;
}

/**
 * Note every ability that triggers on `e` (CR 603.2). Appended to
 * `game.pendingTriggers` in APNAP order (CR 101.4, 603.3b).
 */
export function collectTriggers(game: Game, e: GameEvent): void {
  // A loop shortcut applies many cycles at once; a per-cycle trigger is
  // already part of what is being scaled.
  if (game.suppressTriggers) return;

  const found: Found = [];
  const queuedBefore = game.pendingTriggers.length;
  collectDelayed(game, e, found);
  const fromDelayed = found.length;

  for (const [objectId, ability] of watchers(game).get(e.kind) ?? []) {
    const obj = game.objects.get(objectId);
    if (obj === undefined || obj.phasedOut) continue;
    const trigger = ability.trigger!;
    if (!functionsIn(trigger).has(obj.zone) && !castTriggerOnTheStack(obj, trigger) && !castAlternativeOnTheStack(obj, trigger)) continue;
    if (!hasTheAbilityNow(game, obj, ability)) continue;
    if (!conditionMet(game, obj, trigger, e)) continue;
    // Nowhere to Run: "Ward abilities of those creatures don't trigger."
    if (e.kind === EventKind.TARGETED && abilityKeyword(ability) === "Ward" && prohibited(game, Act.WARD_TRIGGERS, { obj }) !== null) continue;
    found.push([obj, ability]);
  }

  putHideawayTriggers(game, e); // keyword-hideaway (rules/dummies.ts)

  if (looksBackInTime(e)) {
    collectDepartedToken(game, e, found);
    collectDepartedCard(game, e, found);
    collectDepartedTogether(game, e, found);
  }

  // CR 603.2d (Isshin, Veyran, Krang): some triggers trigger additional times (rules/dummies.ts).
  const extra: Found = [];
  found.forEach((entry, index) => {
    if (index < fromDelayed) return; // delayed triggers aren't a permanent's abilities
    for (let i = 0; i < additionalTriggers(game, entry[0], e); i += 1) extra.push(entry);
  });
  found.push(...extra);
  // Torpor Orb: "Creatures entering don't cause abilities to trigger" (CR
  // 603.6a, rules/dummies.ts). Replacements as it enters still applied.
  const silent = silencedBy(game, e);
  if (silent !== null) {
    const loud = pendingOf(game).slice(queuedBefore).filter((p) => !silent(game.objects.get(p.source) ?? null));
    game.pendingTriggers.splice(queuedBefore, Infinity, ...loud);
    // A delayed trigger is no permanent's ability (CR 603.7).
    found.splice(0, Infinity, ...found.filter((entry, index) => !silent(index < fromDelayed ? null : entry[0])));
  }
  if (found.length === 0) return;

  // APNAP: the active player's triggers go on the stack first (CR 603.3b).
  const order = new Map<PlayerId, number>();
  apnapOrder(game).forEach((p, index) => order.set(p, index));
  // A stable sort, as Python's.
  found.sort(([a], [b]) => (order.get(a.controller) ?? 99) - (order.get(b.controller) ?? 99) || a.timestamp - b.timestamp);

  const pending = pendingOf(game);
  for (const [obj, ability] of found) {
    const trigger = ability.trigger ?? null;
    if (trigger !== null && (flag(trigger.batched) || damagedAtOnce(trigger, e) || dealtAtOnce(trigger, e)) && foldIntoBatch(game, obj, ability, e)) continue;
    if (doneThisTurn(game, obj.id, obj.controller, ability)) continue;
    if (trigger !== null && flag(trigger.once_each_turn)) {
      // "This ability triggers only once each turn" (CR 603.2).
      const key = `${obj.id}|${abilityKey(ability)}`;
      if (game.triggeredOnceThisTurn.has(key)) continue;
      game.triggeredOnceThisTurn.add(key);
    }
    const [source, controller] = sourceFor(game, obj, ability, e);
    let noted = e;
    if (trigger !== null && flag(trigger.batched)) {
      // "That many" counts the batch (CR 603.2c).
      noted = withAmount(e, Math.max(1, e.amount));
    }
    // CR 508.3e: "whenever you attack a player, ... that player": the one attacked.
    if (trigger !== null && e.kind === EventKind.ATTACKS && NAMES_WHO_IS_ATTACKED.has(num(trigger.attacked))) noted = { ...e, thatPlayer: e.amount as PlayerId };
    const entry = pendingTrigger(source, ability, noted, controller, game.eventBatch);
    pending.push(entry);
    // CR 603.2c: three counters placed at once are three occurrences.
    if (trigger !== null && flag(trigger.each_counter) && !flag(trigger.once_each_turn) && e.amount > 1) {
      for (let i = 0; i < e.amount - 1; i += 1) pending.push(entry);
    }
    // CR 603.2b: something may say this ability triggers an extra time.
    const extra = extraTriggers(game, obj, e);
    for (let i = 0; i < extra; i += 1) pending.push(entry);
  }
}

/**
 * The source and controller a noted trigger goes on the stack with. CR
 * 400.7e: an ability that triggered on its source leaving the battlefield
 * can find the object the source became in a public zone; CR 603.3a: the
 * controller is the one it had as it left.
 */
function sourceFor(game: Game, obj: GameObject, ability: Ability, e: GameEvent): [ObjectId, PlayerId] {
  if (isLive(obj) || e.data.length === 0 || e.data[0] !== obj.id) return [obj.id, obj.controller];
  const became = game.objects.get(obj.supersededBy);
  if (
    became === undefined ||
    became.id !== e.objectId ||
    !isLive(became) ||
    became.zone === Zone.HAND ||
    became.zone === Zone.LIBRARY ||
    ability.trigger == null ||
    !functionsIn(ability.trigger).has(became.zone)
  ) {
    return [obj.id, obj.controller];
  }
  return [became.id, obj.controller];
}

/** CR 113.6k: "when you cast this spell" functions on the stack. */
function castTriggerOnTheStack(obj: GameObject, trigger: TriggerCondition): boolean {
  return obj.zone === Zone.STACK && eventKinds(trigger).has(EventKind.CAST_SPELL) && trigger.subject != null && flag(trigger.subject.source_only);
}

/** "When you cast this spell and whenever this creature attacks": the cast half of a disjunction, on the stack. */
function castAlternativeOnTheStack(obj: GameObject, trigger: TriggerCondition): boolean {
  return list(trigger.alternatives).some((alt) => castTriggerOnTheStack(obj, alt));
}

/**
 * CR 113.6k: each trigger condition of one ability functions where it can
 * trigger from: "when you cast this spell" on the stack only, the other
 * half where the ability says (the battlefield unless it names zones).
 */
function alternativeFunctionsHere(source: GameObject, trigger: TriggerCondition, alt: TriggerCondition): boolean {
  const castThis = eventKinds(alt).has(EventKind.CAST_SPELL) && alt.subject != null && flag(alt.subject.source_only);
  if (castThis) return source.zone === Zone.STACK;
  return source.zone !== Zone.STACK || functionsIn(trigger).has(Zone.STACK);
}

/** `attacked` values naming someone other than you: a player, one of your opponents. */
const NAMES_WHO_IS_ATTACKED: ReadonlySet<number> = new Set([3, 6]);

/** Life lost to several sources at once is lost once, as the damage is dealt (CR 120.3a); life gained is each source's (CR 119.9). */
const DAMAGE_KINDS: ReadonlySet<number> = new Set([EventKind.DAMAGE_DEALT, EventKind.COMBAT_DAMAGE_DEALT, EventKind.LIFE_LOST]);

/**
 * "Whenever this creature is dealt damage" (CR 603.2c): damage dealt to it at
 * the same time by several sources - three blockers - is one event, and "that
 * much" their total. One naming who deals it triggers for each (CR 120.9).
 */
function damagedAtOnce(trigger: TriggerCondition, e: GameEvent): boolean {
  return DAMAGE_KINDS.has(e.kind) && [trigger, ...list(trigger.alternatives)].every((part) => part.source == null);
}

/**
 * "Whenever equipped creature deals combat damage" (CR 603.2c, the Umezawa's
 * Jitte ruling): one event for all it dealt at once - to two blockers, or to
 * a blocker and a player - and "that much" the total. One naming who was
 * dealt it triggers for each.
 */
function dealtAtOnce(trigger: TriggerCondition, e: GameEvent): boolean {
  return (
    DAMAGE_KINDS.has(e.kind) &&
    [trigger, ...list(trigger.alternatives)].every((part) => part.source != null && part.subject == null && part.players == null && !flag(part.to_player))
  );
}

/** "Whenever one or more opponents ..." (`PlayerFilter.most` 0): all of them together, where "an opponent" is each of them. */
const anyOfThem = (players: TriggerCondition["players"]): boolean => players != null && num(players.most) === 0 && players.most !== undefined;

/**
 * CR 603.2c: "whenever one or more creatures die" triggers once for
 * everything that happened at the same time; the pending trigger's amount
 * grows instead.
 */
function foldIntoBatch(game: Game, obj: GameObject, ability: Ability, e: GameEvent): boolean {
  let folded = false;
  const pending = pendingOf(game);
  const trigger = ability.trigger!;
  const each = !flag(trigger.batched); // one for each thing dealt damage, or each dealing it
  const byDealer = each && dealtAtOnce(trigger, e);
  const attacked = num(trigger.attacked);
  pending.forEach((p, index) => {
    if (each && !DAMAGE_KINDS.has(p.event.kind)) return;
    if (byDealer ? p.event.source !== e.source : each && (p.event.objectId !== e.objectId || p.event.player !== e.player)) return;
    if (
      p.batch === game.eventBatch &&
      p.source === obj.id &&
      irEqual(p.ability, ability) &&
      (p.event.player === e.player || !(flag(trigger.to_player) || trigger.players != null) || anyOfThem(trigger.players))
    ) {
      if (e.kind === EventKind.ATTACKS && NAMES_WHO_IS_ATTACKED.has(attacked)) {
        // "One or more creatures attack a player": one trigger for each player
        // attacked, its amount that player ("that player"). Python `_fold_into_batch`.
        if (p.event.amount === e.amount) folded = true;
        return;
      }
      pending[index] = { ...p, event: { ...withAmount(p.event, p.event.amount + Math.max(1, e.amount)), batch: [...(p.event.batch ?? []), e] } };
      folded = true;
    }
  });
  return folded;
}

/** A token's own "when this dies" (CR 603.10a): a token arrives nowhere (CR 111.7). */
function collectDepartedToken(game: Game, e: GameEvent, found: Found): void {
  const token = game.objects.get(e.objectId);
  if (token === undefined || token.kind !== ObjectKind.TOKEN || token.phasedOut) return;
  if (found.some(([obj]) => obj.id === token.id)) return;
  for (const ability of lastKnownAbilities(game, token)) {
    if (num(ability.kind) !== TRIGGERED || flag(ability.unparsed)) continue;
    const trigger = ability.trigger;
    if (trigger == null || !kindsWatched(trigger).has(e.kind)) continue;
    if (conditionMet(game, token, trigger, e)) found.push([token, ability]);
  }
}

/** A card's own leaves-the-battlefield abilities (CR 603.10a, 603.6c), from its pre-move object. */
function collectDepartedCard(game: Game, e: GameEvent, found: Found): void {
  if (e.data.length === 0) return;
  const departed = game.objects.get(e.data[0] as ObjectId);
  if (departed === undefined || departed.id === e.objectId) return;
  if (departed.zone !== Zone.BATTLEFIELD || departed.phasedOut) return;
  // CR 708.2: a face-down permanent has no abilities of its own.
  if (departed.faceDown) return;
  for (const ability of lastKnownAbilities(game, departed)) {
    if (num(ability.kind) !== TRIGGERED || flag(ability.unparsed)) continue;
    const trigger = ability.trigger;
    if (trigger == null || !kindsWatched(trigger).has(e.kind)) continue;
    if (!functionsIn(trigger).has(Zone.BATTLEFIELD)) continue;
    if (found.some(([obj, other]) => obj.id === e.objectId && irEqual(other, ability))) continue;
    if (conditionMet(game, departed, trigger, e)) found.push([departed, ability]);
  }
}

/** Permanents that left at the same time as this one (CR 603.10a). */
function collectDepartedTogether(game: Game, e: GameEvent, found: Found): void {
  if (game.departedBatch !== game.eventBatch) return;
  const own = e.data.length > 0 ? e.data[0] : e.objectId;
  for (const departedId of game.departedInBatch) {
    if (departedId === own) continue;
    const departed = game.objects.get(departedId);
    if (departed === undefined || departed.phasedOut || departed.faceDown) continue;
    if (found.some(([obj]) => obj.id === departedId)) continue;
    for (const ability of lastKnownAbilities(game, departed)) {
      if (num(ability.kind) !== TRIGGERED || flag(ability.unparsed)) continue;
      const trigger = ability.trigger;
      if (trigger == null || !kindsWatched(trigger).has(e.kind)) continue;
      if (!functionsIn(trigger).has(Zone.BATTLEFIELD)) continue;
      if (found.some(([obj, other]) => obj.id === departed.supersededBy && irEqual(other, ability))) continue;
      if (conditionMet(game, departed, trigger, e)) found.push([departed, ability]);
    }
  }
}

/** How many additional times this object's abilities trigger (CR 603.2b). */
function extraTriggers(game: Game, obj: GameObject, e: GameEvent): number {
  const hooks = matchHooks();
  let extra = 0;
  for (const sourceId of game.battlefield) {
    const source = game.objects.get(sourceId);
    if (source === undefined || source.phasedOut) continue;
    for (const ability of characteristicsOf(game, source).abilities) {
      if (num(ability.kind) !== STATIC || flag(ability.unparsed)) continue;
      for (const effect of list(ability.effects)) {
        if (num(effect.kind) !== EXTRA_TRIGGER || !standingConditionHolds(game, source, ability)) continue;
        // "If a creature *dying* causes ...": the event that did the causing
        // (Teysa doubles dies triggers, not a creature entering).
        const event = (effect.trigger ?? null) as TriggerCondition | null;
        if (event !== null && !eventKinds(event).has(e.kind)) continue;
        if (event !== null && flag(event.to_player) && e.objectId !== NO_OBJECT) continue;
        const context = { source: source.id, controller: source.controller, allowStale: true };
        if (effect.targets != null && !hooks.matches(game, obj, effect.targets, context)) continue;
        const cause = subjectOf(game, e);
        if (effect.trigger_cause != null && (cause === null || !hooks.matches(game, cause, effect.trigger_cause, context))) continue;
        extra += Math.max(1, num(effect.amount?.constant));
      }
    }
  }
  return extra;
}

/**
 * Fire delayed triggered abilities waiting on this event (CR 603.7). Once,
 * the next time the event happens (CR 603.7b), unless repeating.
 */
function collectDelayed(game: Game, e: GameEvent, found: Found): void {
  if (game.delayedTriggers.length === 0) return;
  const hooks = matchHooks();
  for (const delayed of delayedOf(game).slice()) {
    if (delayed.lastTurn !== undefined && game.turn > delayed.lastTurn) delayed.expired = true;
    if (delayed.onlyTurn !== undefined && game.turn > delayed.onlyTurn) delayed.expired = true;
    if (delayed.expired || delayed.extraTurnAt !== undefined) continue;
    const trigger = delayed.trigger;
    if (delayed.own === undefined ? !eventKinds(trigger).has(e.kind) : !kindsWatched(trigger).has(e.kind)) continue;
    if (!rightPhase(trigger, e)) continue;

    let source = game.objects.get(delayed.source);
    if (source === undefined) {
      // The ability exists independently of whatever created it: a bare
      // stand-in gives it a controller.
      source = newGameObject(allocateObjectId(game.ids), {
        kind: ObjectKind.ABILITY,
        owner: delayed.controller,
        controller: delayed.controller,
        baseController: delayed.controller,
        zone: Zone.COMMAND,
      });
      game.objects.set(source.id, source);
    }

    if (delayed.own !== undefined) {
      // CR 603.7d-e: "you" is who controlled the spell or ability that set it up.
      const watcher = source.controller === delayed.controller ? source : { ...source, controller: delayed.controller };
      if (!conditionMet(game, watcher, trigger, e, true)) continue; // whatever zone its maker is in (CR 603.7d)
      found.push([watcher, delayed.own]);
      if (!delayed.repeating) delayed.expired = true;
      continue;
    }

    let remembered: readonly ObjectId[] = delayed.remembered;
    if (trigger.subject != null) {
      // CR 603.7: "when the permanent that exiled it leaves the battlefield"
      // is about one permanent; matched on last known information (CR 603.6e).
      const subject = subjectOf(game, e);
      if (
        subject === null ||
        !hooks.matches(game, subject, bindRemembered(trigger.subject, delayed.remembered), {
          controller: delayed.controller,
          allowStale: true,
        })
      ) {
        continue;
      }
      // CR 603.7c: "when that land dies, return it" - "it" is the one the event was about.
      if (flag(trigger.subject.remembered)) remembered = [subject.id];
    }

    // "Whenever that creature deals combat damage to a player this turn":
    // damage to a player carries no object (CR 120.3).
    if (flag(trigger.to_player) && e.objectId !== NO_OBJECT) continue;
    if (trigger.source != null) {
      const cause = game.objects.get(e.source);
      if (cause === undefined || !hooks.matches(game, cause, bindRemembered(trigger.source, delayed.remembered), { controller: delayed.controller, allowStale: true })) continue;
      if (flag(trigger.source.remembered)) remembered = [cause.id];
    }

    if (trigger.players != null && e.player !== NO_PLAYER) {
      if (!hooks.resolvePlayers(game, trigger.players, { controller: delayed.controller }).includes(e.player)) continue;
    }

    const ability: Ability = {
      $: "Ability",
      kind: TRIGGERED,
      effects: delayed.effects.slice(),
      trigger,
      text: trigger.text || "delayed trigger",
      remembered: remembered.slice(),
    };
    found.push([source, ability]);
    if (!delayed.repeating) delayed.expired = true;
  }
  game.delayedTriggers = delayedOf(game).filter((d) => !d.expired);
}

/** A delayed trigger's "that land" pinned to the objects it was created about (CR 603.7c). */
function bindRemembered(spec: ObjectFilter, remembered: readonly ObjectId[]): ObjectFilter {
  if (!flag(spec.remembered)) return spec;
  return { ...spec, remembered: false, specific: remembered.length > 0 ? remembered.slice() : [NO_OBJECT] };
}

/** "Whenever *that creature* deals combat damage to a player or planeswalker this turn" (CR 603.7c): the condition, about these objects. */
export function aboutThese(trigger: TriggerCondition, ids: readonly ObjectId[]): TriggerCondition {
  return {
    ...trigger,
    subject: trigger.subject == null ? trigger.subject : bindRemembered(trigger.subject, ids),
    source: trigger.source == null ? trigger.source : bindRemembered(trigger.source, ids),
    alternatives: list(trigger.alternatives).map((part) => aboutThese(part, ids)),
  };
}

/** "As long as [condition], it has [ability]": carried as the ability's static condition. */
function hasTheAbilityNow(game: Game, obj: GameObject, ability: Ability): boolean {
  const condition = ability.static_condition;
  if (isAlways(condition)) return true;
  return matchHooks().holds(game, condition!, { source: obj.id, controller: obj.controller });
}

/** CR 500.6: a phase or step trigger fires as its phase or step begins. */
function rightPhase(trigger: TriggerCondition, e: GameEvent): boolean {
  if (e.kind === EventKind.PHASE_BEGAN) {
    const phases = numSet(trigger.phases);
    if (phases.size > 0) return phases.has(e.amount);
  }
  if (e.kind === EventKind.STEP_BEGAN) {
    const steps = numSet(trigger.steps);
    if (steps.size > 0) return steps.has(e.amount);
  }
  return true;
}

/** A state no ability changes ("you win", when you can't) would trigger for ever: a draw by CR 104.4b, given up on here. */
const STATE_TRIGGER_LIMIT = 10;

/**
 * State triggers (CR 603.8): when the state is true, and again once that
 * ability has left the stack if the state is still true then ("it was
 * countered and there's still no ice on it").
 */
export function checkStateTriggers(game: Game): void {
  const hooks = matchHooks();
  const before = game.armedStateTriggers;
  const stillTrue = new Map<string, number>();
  for (const obj of triggerSources(game)) {
    triggerAbilities(game, obj).forEach((ability, index) => {
      if (num(ability.kind) !== TRIGGERED || flag(ability.unparsed)) return;
      const trigger = ability.trigger;
      if (trigger == null || !flag(trigger.is_state_trigger)) return;
      if (!functionsIn(trigger).has(obj.zone)) return;
      const key = `${obj.id}|${index}`;
      const condition = trigger.intervening_if ?? { $: "Condition" };
      if (!hooks.holds(game, condition, { source: obj.id, controller: obj.controller })) return;
      const times = before.get(key) ?? 0;
      stillTrue.set(key, times);
      if (times >= STATE_TRIGGER_LIMIT || waiting(game, obj.id, ability)) return;
      stillTrue.set(key, times + 1);
      pendingOf(game).push(pendingTrigger(obj.id, ability, event(EventKind.ABILITY_TRIGGERED, { objectId: obj.id }), obj.controller));
    });
  }
  game.armedStateTriggers = stillTrue;
}

/** Whether this ability has triggered and not yet left the stack. */
function waiting(game: Game, source: ObjectId, ability: Ability): boolean {
  if (pendingOf(game).some((p) => p.source === source && irEqual(p.ability, ability))) return true;
  return game.stack.some((id) => {
    const obj = game.objects.get(id);
    return obj !== undefined && obj.source === source && obj.ability !== null && irEqual(obj.ability, ability);
  });
}

type Index = Map<number, [ObjectId, Ability][]>;

/**
 * Which abilities could trigger on which event kind, indexed; rebuilt when
 * the epoch or the watched population moves.
 */
function watchers(game: Game): Index {
  const key = `${game.epoch}|${watchedPopulation(game)}`;
  if (game.triggerIndex !== null && game.triggerIndexKey === key) return game.triggerIndex as Index;
  const index: Index = new Map();
  for (const obj of triggerSources(game)) {
    for (const ability of triggerAbilities(game, obj)) {
      if (num(ability.kind) !== TRIGGERED || flag(ability.unparsed)) continue;
      const trigger = ability.trigger;
      if (trigger == null) continue;
      for (const kind of kindsWatched(trigger)) {
        let entries = index.get(kind);
        if (entries === undefined) index.set(kind, (entries = []));
        entries.push([obj.id, ability]);
      }
    }
  }
  game.triggerIndex = index;
  game.triggerIndexKey = key;
  return index;
}

/**
 * "Whenever you activate an ability of an artifact" sees a mana ability too, though it is never on the stack (CR
 * 602.2, 605.3b): the event is about a stand-in the trigger can ask about, made only when something watches for one.
 */
export function noteManaAbility(game: Game, source: GameObject, ability: Ability, playerId: PlayerId, xValue = 0): void {
  const kind = EventKind.ABILITY_ACTIVATED;
  if (!watchers(game).has(kind) && !delayedOf(game).some((d) => kindsWatched(d.trigger).has(kind))) return;
  const used = newGameObject(allocateObjectId(game.ids), {
    kind: ObjectKind.ABILITY, owner: playerId, controller: playerId, zone: Zone.STACK, timestamp: allocateTimestamp(game.ids), ability, source: source.id, xValue,
  });
  game.objects.set(used.id, used);
  emit(game, event(kind, { objectId: used.id, player: playerId, source: source.id }));
}

/**
 * The abilities that may trigger for this object: as the layers leave it on
 * the battlefield, on the stack and face down (CR 613.1f, 601.2a, 708.2);
 * elsewhere the printed ones and those an effect gives the card there.
 */
function triggerAbilities(game: Game, obj: GameObject): readonly Ability[] {
  if (obj.faceDown || obj.zone === Zone.BATTLEFIELD || obj.zone === Zone.STACK) return characteristicsOf(game, obj).abilities;
  return abilitiesElsewhere(game, obj);
}

/** CR 603.10a: the abilities a permanent had immediately before it left. */
function lastKnownAbilities(game: Game, departed: GameObject): readonly Ability[] {
  if (departed.lastKnownCharacteristics !== null) return departed.lastKnownCharacteristics.abilities;
  return printedCharacteristics(game, departed).abilities;
}

/** Every event kind a trigger could fire on, alternatives included. */
function kindsWatched(trigger: TriggerCondition): Set<number> {
  const kinds = eventKinds(trigger);
  for (const alternative of list(trigger.alternatives)) for (const k of kindsWatched(alternative)) kinds.add(k);
  return kinds;
}

function watchedPopulation(game: Game): number {
  let total = 0;
  for (const zone of WATCHED_SHARED_ZONES) total += zoneList(game, zone).length;
  for (const p of game.players) for (const zone of WATCHED_PLAYER_ZONES) total += zoneList(game, zone, p.id).length;
  return total;
}

function* triggerSources(game: Game): Generator<GameObject> {
  for (const zone of WATCHED_SHARED_ZONES) {
    for (const id of zoneList(game, zone).slice()) {
      const obj = game.objects.get(id);
      if (obj !== undefined && !obj.phasedOut) yield obj;
    }
  }
  for (const p of game.players) {
    for (const zone of WATCHED_PLAYER_ZONES) {
      for (const id of zoneList(game, zone, p.id).slice()) {
        const obj = game.objects.get(id);
        if (obj !== undefined) yield obj;
      }
    }
  }
}

/**
 * The object an event is about, on last-known information where the event
 * looks back in time (CR 603.6e, 603.10, 608.2g). Python `_subject_of`.
 */
export function subjectOf(game: Game, e: GameEvent): GameObject | null {
  if (looksBackInTime(e) && e.data.length > 0) {
    const previous = game.objects.get(e.data[0] as ObjectId);
    if (previous !== undefined) return previous;
  }
  return game.objects.get(e.objectId) ?? null;
}

/**
 * CR 508.3a: the attacker is attacking the player or permanent the trigger
 * names (TriggerCondition.attacked: 1 you, 2 you or a planeswalker you
 * control, 3 an opponent, 4 an opponent or a planeswalker an opponent
 * controls, 5 a battle, 8 one or more of your opponents), as it is declared. Python `_attacks_what_it_names`.
 */
function attacksWhatItNames(game: Game, source: GameObject, attacked: number, e: GameEvent): boolean {
  if (e.kind !== EventKind.ATTACKS) return false;
  const permanentId = (e.data[0] as ObjectId | undefined) ?? NO_OBJECT;
  const permanent = permanentId === NO_OBJECT ? undefined : game.objects.get(permanentId);
  if (attacked === 5) return permanent !== undefined && hasType(characteristicsOf(game, permanent), CardType.BATTLE);
  const defender = e.amount as PlayerId;
  // "attacks a player": a player, not a planeswalker or battle (CR 506.2).
  if (attacked === 6) return permanentId === NO_OBJECT && defender >= 0;
  // "attacks enchanted player" (CR 303.4b): the player the source Aura is attached to.
  if (attacked === 7) return permanentId === NO_OBJECT && source.attachedPlayer !== NO_PLAYER && defender === source.attachedPlayer;
  if (attacked === 1 || attacked === 2) {
    if (defender !== source.controller) return false;
  } else if (attacked === 3 || attacked === 4 || attacked === 8) {
    if (!opponents(game, source.controller).includes(defender)) return false;
  } else return false;
  if (permanentId === NO_OBJECT) return true;
  // A planeswalker's defending player is its controller (CR 506.2).
  return (attacked === 2 || attacked === 4) && permanent !== undefined && hasType(characteristicsOf(game, permanent), CardType.PLANESWALKER);
}

/** Whether this trigger fires for this event. */
/** "When the chosen player loses the game", "whenever an opponent loses the game": asked though that player is gone (CR 800.4a). */
function lostPlayerIs(source: GameObject, scope: number, lost: PlayerId): boolean {
  if (scope === PlayerScope.PLAYER_CHOSEN_ON_ENTERING) return source.chosenPlayer === lost;
  if (scope === PlayerScope.ENCHANTED_PLAYER) return source.attachedPlayer === lost;
  if (scope === PlayerScope.EACH_PLAYER) return true;
  return (scope === PlayerScope.OPPONENT || scope === PlayerScope.EACH_OPPONENT) && source.controller !== lost;
}

export function conditionMet(game: Game, source: GameObject, trigger: TriggerCondition, e: GameEvent, delayed = false): boolean {
  const alternatives = list(trigger.alternatives);
  if (alternatives.length > 0) {
    // A disjunction; an intervening-if written after it belongs to the whole (CR 603.4).
    return (
      alternatives.some((alt) => (delayed || alternativeFunctionsHere(source, trigger, alt)) && conditionMet(game, source, alt, e)) &&
      checkInterveningIf(game, source, trigger, e)
    );
  }
  if (!eventKinds(trigger).has(e.kind)) return false;
  if (!rightPhase(trigger, e)) return false;
  const expend = num(trigger.expend);
  if (expend && e.amount !== expend) return false;
  // Damage to a permanent carries its id; damage to a player none (CR 120.3).
  if (flag(trigger.to_player) && e.objectId !== NO_OBJECT) return false;
  // CR 508.3d: "whenever [a player] attacks" - not on a declaration of none.
  if (e.kind === EventKind.ATTACKERS_DECLARED && e.amount <= 0) return false;
  const attacked = num(trigger.attacked);
  if (attacked && !attacksWhatItNames(game, source, attacked, e)) return false;
  const toZones = numSet(trigger.to_zones);
  if (toZones.size > 0 && (e.toZone === null || !toZones.has(e.toZone))) return false;
  const fromZones = numSet(trigger.from_zones);
  if (fromZones.size > 0 && (e.fromZone === null || !fromZones.has(e.fromZone))) return false;
  if (flag(trigger.mana_of_chosen_color) && !(e.data as readonly number[]).some((c) => (c & source.chosenColor) !== 0)) return false;
  if (flag(trigger.colorless_mana) && !(e.data as readonly number[]).includes(0)) return false; // "for {C}"
  // A counter trigger that names a kind fires for that kind alone.
  const counterKind = trigger.counter_kind ?? "";
  if (counterKind && (e.data.length === 0 || e.data[0] !== counterKind)) return false;

  const hooks = matchHooks();
  if (trigger.subject != null) {
    const subject = subjectOf(game, e);
    if (subject === null) return false;
    if (!hooks.matches(game, subject, trigger.subject, { source: source.id, controller: source.controller, allowStale: true })) return false;
  }
  if (trigger.source != null) {
    const cause = game.objects.get(e.source);
    if (cause === undefined) return false;
    // As it last existed: a creature that died still "deals damage" (CR 608.2h).
    if (!hooks.matches(game, cause, trigger.source, { source: source.id, controller: source.controller, allowStale: true })) return false;
  }
  if (trigger.players != null && e.kind === EventKind.PLAYER_LOST) {
    if (!lostPlayerIs(source, num(trigger.players.scope), e.player)) return false;
  } else if (trigger.players != null) {
    if (e.player === NO_PLAYER) return false;
    if (!hooks.resolvePlayers(game, trigger.players, { controller: source.controller, source: source.id }).includes(e.player)) return false;
  }

  // CR 714.2b: a chapter ability triggers when the lore count "was less than
  // N and became at least N"; CR 122.7: "when the twelfth hour counter is put on this" the same.
  const chapter = num(trigger.chapter);
  if (chapter) {
    const now = counterCount(source, str(trigger.counter_kind) || "lore");
    const before = now - Math.max(1, e.amount);
    if (!(before < chapter && chapter <= now)) return false;
    // CR 702.155a: read ahead skips the chapters below the number chosen.
    if (source.enteredBattlefieldTurn === game.turn && hasKeyword(characteristicsOf(game, source), "Read Ahead") && now !== chapter) {
      return false;
    }
  }

  // CR 309.4c: a room ability triggers for its own dungeon's room.
  const room = num(trigger.room);
  if (room && (e.objectId !== source.id || e.amount !== room)) return false;

  if (num(trigger.ordinal) && !isNthThisTurn(game, trigger, e, source)) return false;

  // CR 702.55a
  if (flag(trigger.during_own_resolution) && (e.data.length === 0 || e.data[0] !== game.resolvingSpell)) return false;

  // F98 (agreed with the parser, 20 Dec): `trigger_if` is part of the trigger
  // event (CR 603.2: "attacks alone", CR 506.5): checked only now, never again.
  const triggerIf = (trigger as { trigger_if?: TriggerCondition["intervening_if"] }).trigger_if;
  if (!isAlways(triggerIf) && !matchHooks().holds(game, triggerIf!, { source: source.id, controller: source.controller, event: e })) return false;

  // CR 603.4: checked here, and again on resolution.
  return checkInterveningIf(game, source, trigger, e);
}

/**
 * Whether this is the nth such event for this player this turn (counted after
 * recording). Becoming a target is counted per object: by your spells and
 * abilities with "you control", else anyone's (CR 603.2). Python `_is_nth_this_turn`.
 *
 * F132: an ordinal that names what it counts - "their first *noncreature*
 * spell each turn", "when *this creature* attacks for the first time each
 * turn" - counts only the events about such a thing, each judged as it was
 * when it happened (`turnObjects`): the creature spell cast earlier doesn't
 * use up Esper Sentinel's first, and another attacker declared first doesn't
 * use up Aurelia's (CR 603.2). A spell countered or resolved since still
 * counts; a copy put on the stack was never cast (CR 707.10) and isn't there.
 */
function isNthThisTurn(game: Game, trigger: TriggerCondition, e: GameEvent, source: GameObject): boolean {
  if (e.kind === EventKind.TARGETED) {
    const who = trigger.source != null ? source.controller : "any";
    return (game.turnHistory.get(targetedCountKey(e.objectId, who)) ?? 0) === num(trigger.ordinal);
  }
  if (trigger.subject != null && TURN_OBJECT_EVENTS.has(e.kind) && !DAMAGE_KINDS.has(e.kind)) {
    if (e.kind === EventKind.TAPPED || e.kind === EventKind.COUNTER_ADDED) {
      // "If it's the first time that creature has become tapped this turn": of that one, not of all that did (CR 603.2).
      const before = game.turnObjects.filter((past) => past.kind === e.kind && past.objectId === e.objectId && (e.kind === EventKind.TAPPED || str(trigger.counter_kind) === "" || past.how === str(trigger.counter_kind)));
      return before.length === num(trigger.ordinal);
    }
    const seen = turnObjectCount(game, [e.kind], trigger.subject, [e.player], { source: source.id, controller: source.controller });
    return seen === num(trigger.ordinal);
  }
  const total = game.turnHistory.get(turnHistoryCountKey(e.kind, e.player)) ?? 0;
  return total === num(trigger.ordinal);
}

/**
 * Evaluate an intervening-if clause (CR 603.4). `e` is what "it" means in
 * "whenever a creature dies, if it was a Human".
 */
export function checkInterveningIf(game: Game, source: GameObject, trigger: TriggerCondition, e: GameEvent | null = null): boolean {
  if (isAlways(trigger.intervening_if)) return true;
  if (flag(trigger.is_state_trigger)) return true; // CR 603.8: the state isn't an intervening "if"
  return matchHooks().holds(game, trigger.intervening_if!, { source: source.id, controller: source.controller, event: e });
}

/**
 * CR 605.1b: a triggered ability is a mana ability if it triggers off
 * activating a mana ability, could add mana, and doesn't target - and so
 * never uses the stack (CR 605.3b).
 */
export function isTriggeredManaAbility(_game: Game, _sourceId: ObjectId, ability: Ability): boolean {
  if (ability.trigger == null) return false;
  const kinds = eventKinds(ability.trigger);
  if (!kinds.has(EventKind.MANA_ADDED) && !kinds.has(EventKind.TAPPED_FOR_MANA)) return false;
  if (abilityIsTargeted(ability)) return false;
  for (const effect of list(ability.effects)) for (const node of walk(effect)) if (num(node.kind) === ADD_MANA) return true;
  return false;
}

/** Resolve pending triggered mana abilities immediately (CR 605.3b); how many. */
export function resolveManaTriggers(game: Game): number {
  if (game.pendingTriggers.length === 0) return 0;
  const remaining: PendingTrigger[] = [];
  let resolved = 0;
  for (const pending of pendingOf(game)) {
    if (!isTriggeredManaAbility(game, pending.source, pending.ability)) {
      remaining.push(pending);
      continue;
    }
    const controller = controllerOf(game, pending);
    if (controller === NO_PLAYER) {
      // CR 800.4a: its controller left; dropped rather than resolved.
      resolved += 1;
      continue;
    }
    // CR 603.3c: modes chosen here, with no stack object to hold them.
    const effects = list(pending.ability.effects);
    execute(
      newResolution(game, pending.source, controller, {
        triggerEvent: pending.event,
        chosenModes: chooseModes(game, game.objects.get(pending.source) ?? null, effects, controller, { sourceId: pending.source }),
      }),
      effects,
    );
    resolved += 1;
  }
  game.pendingTriggers = remaining;
  return resolved;
}

/** Who controls this waiting ability now: nobody once that player has left (CR 800.4a). */
function controllerOf(game: Game, pending: PendingTrigger): PlayerId {
  const controller = pending.controller;
  if (!(controller >= 0 && controller < game.players.length)) return NO_PLAYER;
  return game.players[controller]!.hasLost ? NO_PLAYER : controller;
}

/** Text for a log line, as Python's `str(ability)` where the ability has text. */
function abilityLabel(ability: Ability): string {
  return ability.text || "A triggered ability";
}

/**
 * Move noted triggers onto the stack (CR 603.3b), called whenever a player
 * would receive priority. Returns how many went on the stack.
 */
export function putTriggersOnStack(game: Game): number {
  if (game.pendingTriggers.length === 0) return 0;
  // CR 605.3b: triggered mana abilities resolve first and never use the stack.
  resolveManaTriggers(game);

  const pending = pendingOf(game);
  game.pendingTriggers = [];
  let count = 0;
  // What happens from here on happens after these triggered (CR 603.2c).
  game.eventBatch += 1;

  for (const entry of pending) {
    const ability = entry.ability;
    const controller = controllerOf(game, entry);
    if (controller === NO_PLAYER) {
      logRecord(game, `${abilityLabel(ability)} ceases to exist: its controller has left the game (CR 800.4a)`, { kind: "trigger" });
      continue;
    }
    const stackObject = newGameObject(allocateObjectId(game.ids), {
      kind: ObjectKind.ABILITY,
      owner: controller,
      controller,
      baseController: controller,
      zone: Zone.STACK,
      timestamp: allocateTimestamp(game.ids),
      ability,
      source: entry.source,
      triggerEvent: entry.event,
    });
    // CR 107.3e: "... put X +1/+1 counters on it" - the X of the spell it refers to, as that was cast.
    // For "when you cycle this card", the X paid for the cycling cost, which CYCLED carries (CR 702.29c).
    if (flag(ability.trigger?.x_of_spell)) {
      stackObject.xValue =
        entry.event.kind === EventKind.CYCLED ? entry.event.amount : game.objects.get(entry.event.objectId)?.xValue ?? 0;
    }
    // CR 603.3d: modes and targets are chosen as it goes on the stack. CR
    // 603.3c: a modal ability with no choosable mode never goes on it.
    stackObject.chosenModes = chooseTriggerModes(game, stackObject, controller);
    if (stackObject.chosenModes.length === 0 && modalEffect(list(ability.effects)) !== null) {
      logRecord(game, `${abilityLabel(ability)} is removed from the stack: no mode can be chosen (CR 603.3c)`, {
        kind: "trigger",
        player: controller,
      });
      continue;
    }
    stackObject.targets = targetsDependOnX(list(ability.effects)) ? chooseXWithTargets(game, stackObject, controller) : chooseTriggerTargets(game, stackObject, controller);
    // CR 603.3d, 601.2d: the division of anything divided, announced with the targets.
    stackObject.dividedAmounts = triggerDivision(game, stackObject, controller);

    game.objects.set(stackObject.id, stackObject);
    game.stack.push(stackObject.id);
    noteChosenModes(game, entry.source, list(ability.effects), stackObject.chosenModes);
    emit(game, event(EventKind.PUT_ON_STACK, { objectId: stackObject.id, player: controller, source: entry.source }));
    // Ward (CR 702.21a) watches a permanent becoming a target.
    announceTargets(game, stackObject, controller);
    logRecord(game, `Trigger goes on the stack: ${ability.text ?? ""}`, { kind: "trigger", player: controller });
    count += 1;
  }
  return count;
}

/**
 * CR 603.3d, 601.2d: a triggered ability's division among its targets,
 * announced by its controller (the agent's `chooseDivision`) as it goes on
 * the stack. The targets were already cut to what the amount allows; if
 * they can't each get one, nothing is announced and resolution splits
 * evenly (resolve.ts `divisionFor`).
 */
function triggerDivision(game: Game, stackObject: GameObject, controller: PlayerId): number[][] {
  const ability = stackObject.ability;
  if (ability === null || controller === NO_PLAYER || stackObject.targets.length === 0) return [];
  const effects = targetedNodes(list(ability.effects), stackObject.chosenModes.length > 0 ? stackObject.chosenModes : null, {
    game,
    controller,
    source: game.objects.get(stackObject.source) ?? stackObject,
  });
  const source = game.objects.get(stackObject.source) ?? stackObject;
  try {
    return announceDivision(game, source, effects, stackObject.targets, controller);
  } catch (e) {
    if (e instanceof CastError) return [];
    throw e;
  }
}

/**
 * "You may pay {X}. If you do, return target card with mana value X": X is
 * chosen here, with the target that depends on it (CR 107.3f, 603.3d). Only
 * an X the player could pay and that has something to target is offered.
 */
function chooseXWithTargets(game: Game, stackObject: GameObject, controller: PlayerId): number[][] {
  const effects = list(stackObject.ability?.effects);
  const cost = effects.flatMap((e) => [...walk(e)]).find((e) => e.pay_cost != null && readsX(e.pay_cost))?.pay_cost;
  const source = game.objects.get(stackObject.source);
  if (cost == null || source === undefined) return chooseTriggerTargets(game, stackObject, controller);
  const was = source.xValue;
  const nodes = targetedNodes(effects, stackObject.chosenModes.length > 0 ? stackObject.chosenModes : null, { game, controller, source });
  const thatPlayer = playerNamedBy(stackObject.triggerEvent as GameEvent | null);
  try {
    const most = greatestPayable(cost, (each) => canPayCost(game, controller, each, { source: source.id }));
    const good: number[] = [];
    for (let x = 0; x <= most; x += 1) {
      source.xValue = x;
      if (nodes.every((n) => targetOptional(n) || candidatesFor(game, source, n, controller, thatPlayer).length > 0)) good.push(x);
    }
    if (good.length === 0) return [];
    const greatest = good[good.length - 1]!;
    const said = (agentFor(game, controller) as XChooser | null)?.chooseX?.(game, controller, source.id, greatest) ?? greatest;
    stackObject.xValue = good.includes(said) ? said : greatest;
    source.xValue = stackObject.xValue;
    return chooseTriggerTargets(game, stackObject, controller);
  } finally {
    source.xValue = was;
  }
}

/** CR 603.3c: the same modal choice a spell makes at CR 601.2b. */
function chooseTriggerModes(game: Game, stackObject: GameObject, controller: PlayerId): number[] {
  const ability = stackObject.ability;
  if (ability === null || controller === NO_PLAYER) return [];
  return chooseModes(game, game.objects.get(stackObject.source) ?? null, list(ability.effects), controller, { sourceId: stackObject.source });
}

/**
 * Ask this ability's controller to pick targets (CR 603.3d): one group per
 * targeted effect, in order, as for a spell.
 */
function chooseTriggerTargets(game: Game, stackObject: GameObject, controller: PlayerId): number[][] {
  const ability = stackObject.ability;
  if (ability === null || controller === NO_PLAYER) return [];
  // CR 700.2c: only a chosen mode's targets are chosen.
  const effects = targetedNodes(list(ability.effects), stackObject.chosenModes.length > 0 ? stackObject.chosenModes : null, {
    game,
    controller,
    source: game.objects.get(stackObject.source) ?? stackObject,
  }).map((effect) => measuredAgainstIt(game, stackObject, effect));
  if (effects.length === 0) return [];
  const source = game.objects.get(stackObject.source);
  const hooks = matchHooks();

  // "That player" in a target's filter: the trigger event's player.
  const thatPlayer = playerNamedBy(stackObject.triggerEvent as GameEvent | null);
  const candidatesOf = (effect: Effect): number[] => {
    // The source is gone: the filters alone decide.
    if (targetsAPlayer(effect)) return targetablePlayers(game, effect.players ?? null, controller).map(playerTarget);
    const found = hooks.find(game, effect.targets!, { source: stackObject.source, controller, thatPlayer }).map((o) => o.id);
    if (includesPlayers(effect.targets!)) for (const p of livingPlayers(game)) found.push(playerTarget(p.id));
    return found;
  };

  const candidates = source !== undefined ? candidatesForEach(game, source, effects, controller, thatPlayer) : effects.map(candidatesOf);
  const agent = agentFor(game, controller) as Partial<Agent> | null | undefined;
  const chooser = agent?.chooseTargets;
  // With no agent the engine makes the deterministic choice (CR 601.2c).
  const chosen =
    chooser === undefined
      ? candidates.map((group) => (group.length > 0 ? [group[0]!] : []))
      : chooser.call(agent, game, controller, stackObject.source, candidates);
  const bounds = effects.map((effect) => targetBounds(game, effect, controller, stackObject.xValue, stackObject.source, stackObject.triggerEvent as GameEvent | null));
  return settleTargetChoices(game, effects, candidates, chosen, { fillRequired: chooser === undefined, bounds });
}


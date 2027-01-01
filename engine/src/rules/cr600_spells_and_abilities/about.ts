/**
 * What an ability on the stack is about: the object its trigger event names,
 * which its "it" means and which a target may be measured against.
 */

import type { Ability, Effect, NumericConstraint, ObjectFilter, Value } from "../../ir";
import { Zone } from "../../kernel/enums";
import { EventKind, type GameEvent } from "../../kernel/events";
import type { Game } from "../../kernel/game";
import { isLive, latestObject, type GameObject } from "../../kernel/gameobject";
import { matchHooks } from "../../kernel/hooks";
import type { ObjectId, PlayerId } from "../../kernel/ids";
import { flag, ir, list, num, numSet } from "../ir_read";
import { otherThan } from "../match/excluding";
import { matches } from "../match/matching";
import { subjectOf } from "./triggers";

const TRIGGERED: number = ir("AbilityKind.TRIGGERED");
const ABILITY_TRIGGERED_EVENT = EventKind.ABILITY_TRIGGERED;

/** The objects "it" means as the ability resolves, or as its targets are chosen (CR 603.2, 603.7c). */
export function whatItIsAbout(game: Game, onStack: GameObject): ObjectId[] {
  const ability = onStack.ability;
  if (ability === null) return [];
  const e = onStack.triggerEvent as GameEvent | null;
  if (list(ability.remembered).length > 0) return stillWhereExpected(game, ability, e);
  return triggerSubject(game, ability, e, onStack.source, onStack.controller);
}

/**
 * "Return target creature card *with lesser mana value* ...": less than that
 * of the object the ability triggered on, as it is or last was (CR 603.10,
 * 608.2h). The number is worked out as the target is chosen (CR 603.3d) and
 * again as it is checked (CR 608.2b); with no such object nothing is less.
 */
export function measuredAgainstIt(game: Game, onStack: GameObject, asWritten: Effect): Effect {
  const effect = otherThanIt(game, onStack, asWritten);
  if (effect.targets == null) return effect;
  let settled: Record<string, unknown> | null = null;
  let about: ObjectId[] | null = null;
  for (const [key, bound] of Object.entries(effect.targets)) {
    if (bound === null || typeof bound !== "object" || (bound as { $?: string }).$ !== "NumericConstraint") continue;
    const constraint = bound as NumericConstraint;
    if (constraint.value == null || !namesIt(constraint.value)) continue;
    about ??= whatItIsAbout(game, onStack);
    const number =
      about.length === 0
        ? NOTHING_IS_LESS
        : matchHooks().evaluate(game, constraint.value, { source: onStack.source, controller: onStack.controller, remembered: about });
    settled ??= { ...effect.targets };
    settled[key] = { ...constraint, value: { $: "Value", constant: number } };
  }
  return settled === null ? effect : { ...effect, targets: settled as unknown as ObjectFilter };
}
/**
 * "Whenever a creature you control with a counter on it dies, you may return
 * *another* target permanent card ... from your graveyard": other than the
 * card that creature became, not than the source, which is on the battlefield.
 */
function otherThanIt(game: Game, onStack: GameObject, effect: Effect): Effect {
  const spec = effect.targets;
  if (spec == null || !flag(spec.other_than_source) || num(onStack.ability?.kind) !== TRIGGERED) return effect;
  const zones = numSet(spec.zones);
  if (zones.size !== 1 || !zones.has(Zone.GRAVEYARD)) return effect;
  const became = whatItIsAbout(game, onStack).map((id) => latestObject(game.objects, id)?.id ?? id);
  return { ...effect, targets: otherThan(spec, [onStack.source, ...became]) };
}

const NOTHING_IS_LESS = -1_000_000;
const namesIt = (value: Value): boolean => flag(value.filter?.remembered) || list(value.operands).some(namesIt);

/** What "it" means in a triggered ability, or "they" after "whenever one or more ...": each object of the batch once (CR 603.2c). */
function triggerSubject(game: Game, ability: Ability, e: GameEvent | null, source: ObjectId, controller: PlayerId): ObjectId[] {
  const batch = flag(ability.trigger?.batched) ? (e?.batch ?? []) : [];
  return [...new Set([e, ...batch].flatMap((one) => subjectOfOne(game, ability, one, source, controller)))];
}

/** The object one event was about (CR 603.2, 608.2h). */
function subjectOfOne(game: Game, ability: Ability, e: GameEvent | null, source: ObjectId, controller: PlayerId): ObjectId[] {
  if (num(ability.kind) !== TRIGGERED || e === null) return [];
  // CR 603.12: a reflexive ability is about what its creator had just acted on.
  if (e.kind === ABILITY_TRIGGERED_EVENT && e.data.length > 0) return e.data.filter((d): d is number => typeof d === "number");
  const trigger = ability.trigger;
  if (trigger != null && trigger.remembers_target) return spellsTarget(game, trigger, e, source, controller);
  if (trigger != null && trigger.subject == null && trigger.source != null) {
    // "Whenever a creature you control deals combat damage ... that creature": the cause.
    const cause = e.source ? game.objects.get(e.source) : undefined;
    return cause !== undefined ? [cause.id] : [];
  }
  if (e.kind === EventKind.UNATTACHED && trigger?.subject?.source_only) {
    // "Whenever this Equipment becomes unattached from a permanent, sacrifice that permanent."
    return game.objects.has(e.source) ? [e.source] : [];
  }
  const subject = subjectOf(game, e);
  return subject !== null ? [subject.id] : [];
}

/**
 * "Whenever you cast a spell that targets this creature, put a +1/+1 counter
 * on it": the one object the spell targets that the trigger asked about, as
 * chosen while it was cast (CR 601.2c, 115.1) - this creature, the single
 * target of "targets only a single creature", or for "one or more creatures,
 * those creatures" each of its targets that is one. One that has since
 * changed zones is a new object (CR 400.7), and is not it. Python `_spell_target`.
 */
function spellsTarget(game: Game, trigger: NonNullable<Ability["trigger"]>, e: GameEvent, source: ObjectId, controller: PlayerId): ObjectId[] {
  const spell = game.objects.get(e.objectId);
  const named = trigger.subject?.targets_matching;
  if (spell === undefined || named == null) return [];
  const chosen = [...new Set(spell.targets.flat())].filter((t) => t > 0);
  return chosen.filter((t) => {
    const obj = game.objects.get(t);
    if (obj === undefined || !isLive(obj)) return false;
    if (named.source_only) return t === source;
    return trigger.subject?.targets_only === true || matches(game, obj, named, { source, controller });
  });
}

/** CR 603.7c: a delayed ability's objects still in reach; it may follow only the move that triggered it. */
function stillWhereExpected(game: Game, ability: Ability, e: GameEvent | null): ObjectId[] {
  const remembered = list(ability.remembered) as readonly number[];
  if (remembered.length === 0) return [];
  const moved = new Set<number>();
  if (e !== null) {
    moved.add(e.objectId);
    for (const d of e.data) if (typeof d === "number") moved.add(d);
  }
  const out: ObjectId[] = [];
  for (const id of remembered) {
    let obj = game.objects.get(id);
    if (obj !== undefined && obj.supersededBy && moved.has(id)) obj = game.objects.get(obj.supersededBy);
    if (obj !== undefined && isLive(obj)) out.push(obj.id);
  }
  return out;
}

/** The keyword on an offer its card says to take up "only once each turn" (CR 603.2h). */
export const DO_THIS_ONCE = "do this once each turn";

/** The turn history's note that this player has done what this ability of this object offers. */
export function doneOnceKey(source: ObjectId, controller: PlayerId, ability: Ability): string {
  return `done once|${source}|${controller}|${ability.text ?? ""}`;
}

const offersOnce = new WeakMap<Ability, boolean>();

/** CR 603.2h: whether an ability with "do this only once each turn" can't trigger, that having been done. */
export function doneThisTurn(game: Game, source: ObjectId, controller: PlayerId, ability: Ability): boolean {
  let once = offersOnce.get(ability);
  if (once === undefined) {
    once = list(ability.effects).some((effect) => list(effect.keywords).includes(DO_THIS_ONCE));
    offersOnce.set(ability, once);
  }
  return once && game.turnHistory.has(doneOnceKey(source, controller, ability));
}

/**
 * Modal spells and abilities (CR 700.2). Ported from the mode part of
 * mtgfish/rules/cr600_spells_and_abilities/cr601_casting.py (modal_effect
 * through _cleaned_modes, and ability_targets_available).
 */

import type { Ability, Condition, Effect } from "../../ir";
import { agentFor, type Game } from "../../kernel/game";
import type { GameObject } from "../../kernel/gameobject";
import { matchHooks } from "../../kernel/hooks";
import { NO_OBJECT, type ObjectId, type PlayerId } from "../../kernel/ids";
import { flag, ir, list, num } from "../ir_read";
import { constantOf, includesPlayers, isTargeted, targetOptional, targetsAPlayer, walk } from "./effect_props";
import { candidatesForEach, distinctTargetsAvailable, enoughTogether, targetablePlayers, targetBounds, targetedNodes } from "./targeting";

const CHOOSE_MODE: number = ir("EffectKind.CHOOSE_MODE");

/** What an agent may implement to choose modes; options are [index, mode, weight]. */
export interface ModeChooser {
  chooseModes?(game: Game, player: PlayerId, source: ObjectId, options: [number, Effect, number][], budget: number): readonly number[];
}

/** "Put your choice of a flying counter or a lifelink counter on it": not a mode announced with the ability (CR 608.2d). */
export const choosesAsItResolves = (effect: Effect): boolean => list(effect.keywords).includes("as it resolves");

/** The modal instruction among these effects, if any (CR 700.2); the first found. */
export function modalEffect(effects: readonly Effect[]): Effect | null {
  for (const effect of effects) {
    for (const node of walk(effect)) {
      if (num(node.kind) === CHOOSE_MODE && list(node.children).length > 0 && !choosesAsItResolves(node)) return node;
    }
  }
  return null;
}

/** Which modes may be chosen (CR 700.2a-b): a mode whose targets can't all be supplied can't be. */
export function legalModes(game: Game, source: GameObject | null, modal: Effect, player: PlayerId, sourceId: ObjectId = source?.id ?? NO_OBJECT): number[] {
  const out: number[] = [];
  const spent = chosenAlready(game, modal);
  list(modal.children).forEach((mode, index) => {
    if (spent !== null && spent.has(modeKey(sourceId, modal, index))) return;
    if (modeIsChoosable(game, source, mode, player)) out.push(index);
  });
  return out;
}

/**
 * "Choose one that hasn't been chosen" (Demonic Pact), "... this turn"
 * (Monument to Endurance): where this ability's choices are remembered; null
 * for a header without those words. By object: one that left and came back is
 * new (CR 400.7), and another with the same ability has choices of its own.
 */
function chosenAlready(game: Game, modal: Effect): Set<string> | null {
  const unchosen = num(modal.modes_unchosen);
  return unchosen === 0 ? null : unchosen === 2 ? game.modesChosenThisTurn : game.modesChosen;
}
const modeKey = (source: ObjectId, modal: Effect, index: number): string => `${source}|${index}|${modal.text ?? ""}`;

/** The modes chosen, as the ability is put on the stack: chosen from then on, whatever becomes of it. */
export function noteChosenModes(game: Game, source: ObjectId, effects: readonly Effect[], chosen: readonly number[]): void {
  if (chosen.length === 0) return;
  const modal = modalEffect(effects);
  const spent = modal === null ? null : chosenAlready(game, modal);
  if (spent !== null) for (const index of chosen) spent.add(modeKey(source, modal!, index));
}

function modeIsChoosable(game: Game, source: GameObject | null, mode: Effect, player: PlayerId): boolean {
  const nodes = [...walk(mode)].filter(isTargeted);
  const candidates = source === null ? [] : candidatesForEach(game, source, nodes, player);
  for (const [slot, node] of nodes.entries()) {
    // "Up to one" is satisfiable with none; a player is always there (CR 115.4).
    if (targetOptional(node) || includesPlayers(node.targets)) continue;
    if (source !== null) {
      if (!enoughToTarget(game, source, node, player, candidates[slot]!)) return false;
      continue;
    }
    // The source is gone (a dies-trigger): the filters alone decide.
    if (targetsAPlayer(node)) {
      if (targetablePlayers(game, node.players ?? null, player).length === 0) return false;
      continue;
    }
    if (matchHooks().find(game, node.targets!, { controller: player }).length === 0) return false;
  }
  return true;
}

/** How much the instruction may spend on modes (CR 700.2, 700.2i); one by default. */
export function modeBudget(modal: Effect): number {
  const c = constantOf(modal.amount);
  return c !== null && c > 0 ? c : 1;
}

/** The fewest modes an up-to choice may take; spree takes at least one (CR 702.172a). */
export function modeFloor(modal: Effect): number {
  return Math.max(num(modal.modes_at_least), list(modal.mode_costs).length > 0 ? 1 : 0);
}

/** What choosing this mode costs against the budget: its pawprints, else one (CR 700.2i). */
export function modeWeight(modal: Effect, index: number): number {
  const weights = list(modal.mode_weights);
  const w = index < weights.length ? Number(weights[index]) : 0;
  return w > 0 ? w : 1;
}

/**
 * Choose the modes as it goes on the stack: a spell (CR 601.2b), an
 * activated ability (602.2b), a triggered one (603.3c). [] means no mode
 * could legally be chosen (CR 700.2b). `announced` is filtered for legality.
 */
export function chooseModes(
  game: Game,
  source: GameObject | null,
  effects: readonly Effect[],
  player: PlayerId,
  options: { announced?: readonly number[]; sourceId?: ObjectId } = {},
): number[] {
  const found = modalEffect(effects);
  if (found === null) return [];
  const identifier = source !== null ? source.id : (options.sourceId ?? 0);
  const modal = upgradedHeader(game, found, identifier, player);
  const available = legalModes(game, source, modal, player, identifier);
  if (available.length === 0) return [];
  const budget = modeBudget(modal);
  const announced = options.announced ?? [];
  if (announced.length > 0) return cleanedModes(announced, available, modal, budget);
  const agent = agentFor(game, player) as ModeChooser | null;
  if (agent?.chooseModes === undefined) return cleanedModes([], available, modal, budget);
  const children = list(modal.children);
  const offered = available.map((i): [number, Effect, number] => [i, children[i]!, modeWeight(modal, i)]);
  return cleanedModes(agent.chooseModes(game, player, identifier, offered, budget), available, modal, budget);
}

/** "If you control a commander, you may choose both instead", asked as the modes are chosen. */
function upgradedHeader(game: Game, modal: Effect, sourceId: ObjectId, player: PlayerId): Effect {
  const instead = list(modal.modes_instead);
  if (instead.length === 0) return modal;
  const [condition, budget, upTo, atLeast] = instead as [Condition, number, boolean, number];
  if (!matchHooks().holds(game, condition, { source: sourceId, controller: player })) return modal;
  return {
    ...modal,
    amount: { $: "Value", constant: budget },
    modes_up_to: upTo,
    modes_at_least: atLeast,
    modes_instead: [],
  };
}

/** Whatever was asked for, reduced to a legal choice within the budget (CR 700.2, 700.2d, 700.2i). */
function cleanedModes(picked: readonly number[], available: readonly number[], modal: Effect, budget: number): number[] {
  const legal = new Set(available);
  const repeat = flag(modal.modes_may_repeat);
  const upTo = flag(modal.modes_up_to);
  const kept: number[] = [];
  let spent = 0;
  for (const index of picked) {
    if (!legal.has(index)) continue;
    if (!repeat && kept.includes(index)) continue;
    const cost = modeWeight(modal, index);
    if (spent + cost > budget) continue;
    kept.push(index);
    spent += cost;
  }
  const floor = modeFloor(modal);
  if (upTo && kept.length >= floor) return kept;
  for (const index of available) {
    if (upTo && kept.length >= floor) break;
    if (!repeat && kept.includes(index)) continue;
    const cost = modeWeight(modal, index);
    if (spent + cost > budget) continue;
    kept.push(index);
    spent += cost;
  }
  return kept;
}

/** CR 601.2c: "two target creatures" needs two. */
function enoughToTarget(game: Game, source: GameObject, node: Effect, player: PlayerId, candidates: readonly number[]): boolean {
  const [fewest] = targetBounds(game, node, player, 0, source.id);
  return enoughTogether(game, node, candidates, Math.max(1, fewest));
}

/** CR 602.2b / 601.2c: an ability needing a target needs a legal one (one legal mode suffices). */
export function abilityTargetsAvailable(game: Game, source: GameObject, ability: Ability, player: PlayerId): boolean {
  const effects = list(ability.effects);
  const modal = modalEffect(effects);
  if (modal !== null && legalModes(game, source, modal, player).length === 0) return false;
  const nodes = targetedNodes(effects, [], { game, controller: player, source });
  const candidates = candidatesForEach(game, source, nodes, player);
  for (const [slot, node] of nodes.entries()) {
    if (targetOptional(node) || (includesPlayers(node.targets) && candidates[slot]!.length > 0)) continue;
    if (!enoughToTarget(game, source, node, player, candidates[slot]!)) return false;
  }
  if (!nodes.some((n) => flag(n.distinct_from_earlier_targets))) return true;
  return distinctTargetsAvailable(nodes, candidates);
}

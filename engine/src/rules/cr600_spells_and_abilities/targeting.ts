/**
 * Choosing and checking targets (CR 601.2c, 115). Ported from the targeting
 * part of mtgfish/rules/cr600_spells_and_abilities/cr601_casting.py
 * (targeted_nodes through _has_protection_from).
 *
 * Order is the contract: targets are one group per targeting node, in the
 * order the resolver reaches them (`targetedNodes`).
 */

import { PlayerScopeValues } from "../../ir";
import type { Ability, Effect, ObjectFilter, PlayerFilter } from "../../ir";
import { CardType, Zone } from "../../kernel/enums";
import { EventKind, event, playerNamedBy, type GameEvent } from "../../kernel/events";
import { agentFor, livingPlayers, player, type Game } from "../../kernel/game";
import type { GameObject } from "../../kernel/gameobject";
import { matchHooks } from "../../kernel/hooks";
import { isPlayerTarget, NO_PLAYER, playerTarget, targetPlayer, type ObjectId, type PlayerId } from "../../kernel/ids";
import type { Agent } from "../cr100_game_concepts/priority";
import { playerShieldedFrom, protectedFrom } from "../cr100_game_concepts/protection";
import { canBeTargeted, targetableDespiteHexproof } from "../cr500_turn_structure/restrictions";
import { abilityKeyword, charsManaValue, hasKeyword, hasSubtype, hasType, keywordAbilities, type Characteristics } from "../cr200_parts_of_a_card/characteristics";
import { emit } from "../emit";
import { allShare, differentNames } from "../match/matching";
import { flag, ir, list, num, str } from "../ir_read";
import { activatorOf } from "./activating";
import { CastError } from "./cast_error";
import { constantOf, dividesAmongTargets, includesPlayers, isTargeted, playerFilter, targetOptional, targetsAPlayer, targetsItsPlayer } from "./effect_props";
import { measuredAgainstIt } from "./about";
import { characteristicsOf } from "./layers";

const CHOOSE_MODE: number = ir("EffectKind.CHOOSE_MODE");
const REPEAT: number = ir("EffectKind.REPEAT");
const COUNT: number = ir("ValueKind.COUNT");
const SPELL: number = ir("AbilityKind.SPELL");
const OPPONENT_SCOPES = new Set([PlayerScopeValues.OPPONENT, PlayerScopeValues.EACH_OPPONENT, PlayerScopeValues.TARGET_OPPONENT]);

export type Targets = readonly (readonly number[])[];
/** (fewest, most); most null is no limit. */
export type Bounds = readonly [number, number | null];

/** Instructions that set up a triggered ability of its own. */
const TRIGGERS_LATER: ReadonlySet<number> = new Set([ir("EffectKind.REFLEXIVE_TRIGGER"), ir("EffectKind.DELAYED_TRIGGER")]);

/**
 * Targeted effect nodes in the order the resolver reaches them. CR 700.2c:
 * with modes chosen, only theirs; `null` (nothing chosen yet) is every mode.
 * A `same_target` node holds no slot of its own (CR 115.3).
 * "For each opponent, destroy up to one target artifact that player controls"
 * is a slot for each opponent (`eachSeat`), so it asks whose instruction it is.
 */
export function targetedNodes(effects: readonly Effect[], chosenModes: readonly number[] | null, whose: Announcer): Effect[] {
  const out: Effect[] = [];
  const visit = (node: Effect): void => {
    const children = list(node.children);
    if (num(node.kind) === CHOOSE_MODE && children.length > 0 && chosenModes !== null) {
      for (const index of chosenModes) {
        if (index >= 0 && index < children.length) visit(children[index]!);
      }
      return;
    }
    if (isTargeted(node) && !flag(node.same_target)) out.push(node);
    // CR 603.3d, 603.7: a "when you do" ability or a delayed one has its
    // targets chosen as it goes on the stack, not now.
    if (TRIGGERS_LATER.has(num(node.kind))) return;
    const asked = howItWasCast(whose, node);
    if (asked !== null) {
      for (const child of asked ? children : list(node.otherwise)) visit(child);
      return;
    }
    const seats = eachSeat(whose, node);
    if (seats !== null) {
      if (!children.some(containsTargeted)) return;
      out.push(...slotsOfEachSeat(whose, seats, children, chosenModes));
      return;
    }
    for (const child of [...children, ...list(node.otherwise)]) visit(child);
  };
  for (const effect of effects) visit(effect);
  return out;
}

const CONDITIONAL: number = ir("EffectKind.CONDITIONAL");
/** Conditions on the costs chosen as a spell was cast, settled before its targets are (CR 601.2b-c). */
const SETTLED_AS_CAST: ReadonlySet<number> = new Set([ir("ConditionKind.WAS_KICKED"), ir("ConditionKind.ALTERNATIVE_COST_PAID")]);

/**
 * CR 601.2c, 702.33g, 702.113b: "if this spell was kicked, destroy target
 * land" has that target only if it was kicked. The answer for an "if" about
 * the costs chosen, or null for anything else.
 */
export function howItWasCast(whose: Announcer, node: Effect): boolean | null {
  if (num(node.kind) !== CONDITIONAL || whose.source === undefined || node.condition == null) return null;
  if (!SETTLED_AS_CAST.has(num(node.condition.kind))) return null;
  return matchHooks().holds(whose.game, node.condition, { source: whose.source.id, controller: whose.controller });
}

/** Whose instruction is being announced or carried out, and what it is an instruction of. */
export interface Announcer {
  readonly game: Game;
  readonly controller: PlayerId;
  readonly source?: GameObject | undefined;
}

/**
 * The players a "for each opponent, ..." / "for each player, ..." goes
 * through, or null for anything else. In seat order from the controller, with
 * those who have left: the number of targets is settled as they are announced
 * and doesn't change (CR 601.2c), so a slot stays its player's.
 */
export function eachSeat(whose: Announcer, node: Effect): PlayerId[] | null {
  if (num(node.kind) !== REPEAT || node.amount == null || num(node.amount.kind) !== COUNT || node.amount.players == null) return null;
  const all = whose.game.players.map((p) => p.id);
  const from = Math.max(0, all.indexOf(whose.controller));
  const seats = [...all.slice(from), ...all.slice(0, from)];
  return OPPONENT_SCOPES.has(num(node.amount.players.scope)) ? seats.filter((p) => p !== whose.controller) : seats;
}

const SPECIFIC_PLAYER: number = ir("ControllerRelation.SPECIFIC");

/** The same instruction with "that player" in what it describes made this player. */
export function aboutPlayer<T>(node: T, pid: PlayerId): T {
  if (node === null || typeof node !== "object") return node;
  if (Array.isArray(node)) return node.map((x) => aboutPlayer(x, pid)) as T;
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(node)) out[k] = aboutPlayer(v, pid);
  // The one field names the player for the controller and the owner alike.
  if (out.$ === "ObjectFilter" && out.controller_specific == null && [out.controller, out.owner].some((r) => num(r as never) === SPECIFIC_PLAYER)) {
    out.controller_specific = pid;
  }
  return out as T;
}

/**
 * One group of slots for each player. A player with nothing that can be
 * targeted has no target chosen for them; with nobody to choose for, the
 * instruction can't be announced (CR 601.2c, 603.3d).
 */
function slotsOfEachSeat(whose: Announcer, seats: readonly PlayerId[], children: readonly Effect[], chosenModes: readonly number[] | null): Effect[] {
  const slots = seats.flatMap((pid) => targetedNodes(children.map((c) => aboutPlayer(c, pid)), chosenModes, whose));
  const { game, controller, source } = whose;
  const available = slots.map((slot) => {
    if (targetOptional(slot) || slot.targets == null) return true;
    if (source !== undefined) return candidatesFor(game, source, slot, controller).length > 0;
    return matchHooks().find(game, slot.targets, { controller }).length > 0;
  });
  if (!available.includes(true)) return slots;
  return slots.map((slot, i) => (available[i] ? slot : { ...slot, targets: { ...slot.targets!, up_to: true, fewest: 0 } }));
}

/** The effects of a spell's spell abilities (CR 113.6a), "each" for "target" if overloaded (CR 702.96b). */
export function spellEffects(game: Game, spell: GameObject): Effect[] {
  const effects = (characteristicsOf(game, spell).abilities as readonly Ability[])
    .filter((a) => num(a.kind) === SPELL)
    .flatMap((a) => [...list(a.effects)]);
  return isOverloaded(spell) ? asOverloaded(effects) : effects;
}

/** Whether the spell is cast for its overload cost (CR 702.96a), read from the cost chosen as it was cast. */
export function isOverloaded(spell: GameObject): boolean {
  const offered = spell.alternativeCostOffered as { keyword?: string } | null;
  const keyword = offered != null ? String(offered.keyword ?? "") : spell.alternativeCostPaid;
  return keyword.toLowerCase() === "overload";
}

/**
 * CR 702.96b: an overloaded spell's text has every "target" changed to
 * "each", so its targeted effects reach everything their filter matches.
 * F28 (fixed in TS): the IR carries overload as a bare alternative cost, and
 * nothing made the change, so Cyclonic Rift bounced only its target.
 */
export function asOverloaded(effects: readonly Effect[]): Effect[] {
  const rewrite = (e: Effect): Effect => ({
    ...e,
    is_targeted: false,
    children: list(e.children).map(rewrite),
    otherwise: list(e.otherwise).map(rewrite),
  });
  return effects.map(rewrite);
}

const chosenOrNull = (modes: readonly number[]): readonly number[] | null => (modes.length > 0 ? modes : null);

/** A spell's targeted nodes in announcement order; an Aura's enchant target first (CR 303.4a). */
export function targetingEffects(game: Game, spell: GameObject): Effect[] {
  const nodes = targetedNodes(spellEffects(game, spell), chosenOrNull(spell.chosenModes), { game, controller: spell.controller, source: spell });
  const enchant = auraTargetEffect(characteristicsOf(game, spell));
  if (enchant !== null) nodes.unshift(enchant);
  return nodes;
}

/** The synthetic targeting effect an Aura spell gets from Enchant (CR 303.4a-b); null if none was read. */
export function auraTargetEffect(chars: Characteristics): Effect | null {
  if (!hasSubtype(chars, "Aura")) return null;
  for (const ability of chars.abilities as readonly Ability[]) {
    if (abilityKeyword(ability).toLowerCase() !== "enchant" || ability.quality == null) continue;
    const quality = ability.quality as { $?: string };
    const nothing = ir("EffectKind.NOTHING");
    if (quality.$ === "PlayerFilter") {
      return {
        $: "Effect", kind: nothing, is_targeted: true, text: "enchant",
        players: playerFilter(enchantableScope(quality as PlayerFilter)),
      };
    }
    return { $: "Effect", kind: nothing, targets: ability.quality as never, is_targeted: true, text: "enchant" };
  }
  return null;
}

/** CR 702.5a: the players an "enchant [player]" Aura may enchant, as a target scope. */
export function enchantableScope(quality: PlayerFilter): number {
  return OPPONENT_SCOPES.has(num(quality.scope)) ? PlayerScopeValues.TARGET_OPPONENT! : PlayerScopeValues.TARGET_PLAYER!;
}

/** Everything one targeting node could legally point at: objects, then players (CR 115.4). */
export function candidatesFor(game: Game, source: GameObject, effect: Effect, playerId: PlayerId, boundPlayer: PlayerId = NO_PLAYER): number[] {
  if (targetsAPlayer(effect)) {
    return targetablePlayers(game, effect.players ?? null, playerId)
      .filter((pid) => !playerShieldedFrom(game, pid, source, playerId))
      .map(playerTarget);
  }
  // "Destroy target artifact that player controls": on a trigger, "that
  // player" is its event's (CR 603.3d: targets are chosen as it goes on the
  // stack), passed in by the trigger code or read off a stack object.
  const thatPlayer = boundPlayer !== NO_PLAYER ? boundPlayer : playerNamedBy(source.triggerEvent as GameEvent | null);
  const out = matchHooks()
    .find(game, measuredAgainstIt(game, source, effect).targets!, { source: source.id, controller: playerId, thatPlayer })
    // CR 115.5: a spell on the stack is an illegal target for itself.
    .filter((c) => !(c.id === source.id && source.zone === Zone.STACK) && !hasProtectionFrom(game, c, source, playerId))
    .map((c) => c.id);
  if (includesPlayers(effect.targets)) {
    for (const p of livingPlayers(game)) {
      // CR 702.16b, 702.11b, 702.18a.
      if (!playerShieldedFrom(game, p.id, source, playerId)) out.push(playerTarget(p.id));
    }
  }
  return out;
}

/**
 * "1 damage to target player or planeswalker and 1 damage to target creature
 * *that player* or that planeswalker's controller controls" (Searing Blaze):
 * the earlier slot that says who "that player" is, or -1 for a slot that
 * doesn't depend on another. All of a spell's targets are announced together
 * (CR 601.2c), so the later one answers to what was picked for the earlier.
 */
export function slotNaming(effects: readonly Effect[], index: number): number {
  const spec = effects[index]!.targets;
  if (spec == null || spec.controller_specific != null || targetsAPlayer(effects[index]!)) return -1;
  if (![spec.controller, spec.owner].some((r) => num(r as never) === SPECIFIC_PLAYER)) return -1;
  for (let slot = index - 1; slot >= 0; slot -= 1) if (targetsAPlayer(effects[slot]!) || includesPlayers(effects[slot]!.targets)) return slot;
  return -1;
}

/**
 * "Target nonland permanent you control and target permanent an opponent
 * controls that shares a card type *with it*" (Daring Thief): the earlier slot
 * "it" is, or -1 (CR 601.2c).
 */
export function slotLikened(effects: readonly Effect[], index: number): number {
  const spec = effects[index]!.targets;
  if (spec == null || !spec.shares || !list(spec.shares_with).some((reference) => reference.remembered)) return -1;
  for (let slot = index - 1; slot >= 0; slot -= 1) if (!targetsAPlayer(effects[slot]!) && effects[slot]!.targets != null) return slot;
  return -1;
}

/** Only the "shares a card type with it" of a filter: the rest was asked as the candidates were found. */
const inCommonOnly = (spec: ObjectFilter): ObjectFilter => ({ $: "ObjectFilter", shares: spec.shares, shares_with: spec.shares_with, zones: { $set: [] } }) as ObjectFilter;

/** The instruction with "shares ... with it" about this object. */
const likened = (effect: Effect, id: number): Effect => ({
  ...effect,
  targets: { ...effect.targets!, shares_with: [{ $: "ObjectFilter", specific: [id], zones: { $set: [] } }] },
});

/** Who a target stands for: the player, or the controller of the planeswalker. */
const whoseTarget = (game: Game, id: number): PlayerId => (isPlayerTarget(id) ? targetPlayer(id) : (game.objects.get(id)?.controller ?? NO_PLAYER));

/** The targeting instructions with "that player" made the one an earlier slot of theirs picked. */
export function aboutWhoWasPicked(game: Game, effects: readonly Effect[], targets: Targets): Effect[] {
  return effects.map((effect, index) => {
    const slot = slotNaming(effects, index);
    const picked = slot < 0 ? undefined : targets[slot]?.[0];
    if (picked !== undefined) return { ...effect, targets: { ...effect.targets!, controller_specific: whoseTarget(game, picked) } };
    const like = targets[slotLikened(effects, index)]?.[0];
    return like === undefined ? effect : likened(effect, like);
  });
}

/**
 * What each slot could legally point at. A slot about "that player" offers
 * the things of everyone the earlier slot could name; and that one names only
 * players with enough of them, unless the later target may be left out.
 */
export function candidatesForEach(game: Game, source: GameObject, effects: readonly Effect[], playerId: PlayerId, boundPlayer: PlayerId = NO_PLAYER): number[][] {
  const all = effects.map((effect) => candidatesFor(game, source, effect, playerId, boundPlayer));
  effects.forEach((effect, index) => {
    const like = slotLikened(effects, index);
    if (like >= 0) {
      const those = new Map(all[like]!.map((id) => [id, candidatesFor(game, source, likened(effect, id), playerId, boundPlayer)]));
      all[index] = [...new Set([...those.values()].flat())];
      if (!targetOptional(effect)) all[like] = all[like]!.filter((id) => those.get(id)!.length > 0);
      return;
    }
    const slot = slotNaming(effects, index);
    if (slot < 0) return;
    const theirs = new Map<PlayerId, number[]>();
    for (const pid of new Set(all[slot]!.map((id) => whoseTarget(game, id)))) theirs.set(pid, candidatesFor(game, source, effect, playerId, pid));
    all[index] = [...theirs.values()].flat();
    if (targetOptional(effect)) return;
    const [fewest] = targetBounds(game, effect, playerId, source.xValue, source.id);
    all[slot] = all[slot]!.filter((id) => theirs.get(whoseTarget(game, id))!.length >= fewest);
  });
  return all;
}

/** Players a player-only target may point at (CR 115.4); "target opponent" narrows it. */
export function targetablePlayers(game: Game, spec: PlayerFilter | null, playerId: PlayerId): PlayerId[] {
  const living = livingPlayers(game).map((p) => p.id);
  if (spec != null && OPPONENT_SCOPES.has(num(spec.scope))) return living.filter((p) => p !== playerId);
  return living;
}

/** The targeted nodes of one activated or triggered ability. */
export function abilityTargetingEffects(ability: Ability, chosenModes: readonly number[] | null, whose: Announcer): Effect[] {
  return targetedNodes(list(ability.effects), chosenModes, whose);
}

const required = (effect: Effect): boolean => !targetOptional(effect);

/** Targets for a list of targeting nodes, one group each (CR 601.2c), via the agent. */
export function chooseTargets(game: Game, source: GameObject, effects: readonly Effect[], playerId: PlayerId, within?: (target: number) => boolean): number[][] {
  if (effects.length === 0) return [];
  const all = candidatesForEach(game, source, effects, playerId);
  // Those the player can pay for, when the price turns on the target; all of them if none is.
  const candidates = within === undefined ? all : all.map((group) => {
    const payable = group.filter(within);
    return payable.length > 0 ? payable : group;
  });
  const agent = agentFor(game, playerId) as Partial<Agent> | null;
  const picked: Targets =
    agent?.chooseTargets === undefined
      ? candidates.map((group) => (group.length > 0 ? [group[0]!] : []))
      : agent.chooseTargets(game, playerId, source.id, candidates);
  const bounds = effects.map((e) => targetBounds(game, e, playerId, source.xValue, source.id));
  return settleTargetChoices(game, effects, candidates, picked, { fillRequired: true, bounds });
}

/**
 * "Up to two target cards *from a single graveyard*", "five target cards from
 * an opponent's graveyard" (CR 601.2c): those of these cards in the graveyard
 * of the first one picked, if it has enough; otherwise in the fullest one.
 */
export function fromOneGraveyard(game: Game, effect: Effect, ids: readonly number[], first: number | undefined, fewest: number): number[] {
  if (str(effect.targets?.together) !== "one graveyard") return [...ids];
  const byOwner = new Map<PlayerId, number[]>();
  for (const id of ids) {
    const owner = game.objects.get(id as ObjectId)?.owner;
    if (owner !== undefined) byOwner.set(owner, [...(byOwner.get(owner) ?? []), id]);
  }
  const wanted = first === undefined ? [] : [...byOwner.values()].find((group) => group.includes(first)) ?? [];
  if (wanted.length > 0 && wanted.length >= fewest) return wanted;
  return [...byOwner.values()].reduce((most, group) => (group.length > most.length ? group : most), []);
}

/**
 * What the chosen targets must be as a group: "two target creatures
 * controlled by different players", "two target creatures you control that
 * share a creature type", "up to six target creature cards with different
 * names" (CR 601.2c). Null where the words say nothing of the kind.
 */
function goTogether(game: Game, effect: Effect): ((ids: readonly number[]) => boolean) | null {
  const quality = str(effect.targets?.together);
  const seen = (ids: readonly number[]): Characteristics[] => ids.map((id) => characteristicsOf(game, game.objects.get(id)!));
  const differ = (values: readonly unknown[]): boolean => new Set(values).size === values.length;
  if (quality === "different controllers") return (ids) => differ(ids.map((id) => game.objects.get(id)!.controller));
  if (quality === "different names") return (ids) => differentNames(seen(ids));
  if (quality === "different mana values") return (ids) => differ(seen(ids).map((chars) => charsManaValue(chars)));
  if (quality === "different powers") return (ids) => differ(seen(ids).map((chars) => chars.power));
  if (quality === "share a creature type") return (ids) => allShare("creature type", seen(ids));
  if (quality === "share a card type") return (ids) => ids.length < 2 || seen(ids).reduce((types, chars) => types & chars.typeLine.types, -1) !== 0;
  return null;
}

/** `kept` made up to `wanted` from these, all going together; as it is if they can't be. */
function fillTogether(fit: (ids: readonly number[]) => boolean, kept: readonly number[], from: readonly number[], wanted: number): number[] | null {
  if (kept.length >= wanted) return [...kept];
  for (const [i, id] of from.entries()) {
    if (kept.includes(id) || !fit([...kept, id])) continue;
    const done = fillTogether(fit, [...kept, id], from.slice(i + 1), wanted);
    if (done !== null) return done;
  }
  return null;
}

/** Whether as many of these as the instruction needs can be its targets together. */
export function enoughTogether(game: Game, effect: Effect, ids: readonly number[], fewest: number): boolean {
  const fit = goTogether(game, effect);
  return fit === null ? fromOneGraveyard(game, effect, ids, undefined, 0).length >= fewest : fillTogether(fit, [], ids, fewest) !== null;
}

/** One target for each required slot, obeying "another target", or null (CR 601.2c). */
export function distinctAssignment(effects: readonly Effect[], candidates: Targets): (number | null)[] | null {
  const slots: [number, Effect][] = [];
  effects.forEach((effect, index) => {
    if (required(effect) && index < candidates.length && candidates[index]!.length > 0) slots.push([index, effect]);
  });
  const chosen = new Map<number, number>();
  const place = (position: number): boolean => {
    if (position === slots.length) return true;
    const [index, effect] = slots[position]!;
    const earlier = new Set([...chosen].filter(([i]) => i < index).map(([, c]) => c));
    for (const candidate of candidates[index]!) {
      if (flag(effect.distinct_from_earlier_targets) && earlier.has(candidate)) continue;
      let collides = false;
      for (const [j, c] of chosen) {
        if (j > index && flag(effects[j]!.distinct_from_earlier_targets) && c === candidate) collides = true;
      }
      if (collides) continue;
      chosen.set(index, candidate);
      if (place(position + 1)) return true;
      chosen.delete(index);
    }
    return false;
  };
  if (!place(0)) return null;
  return effects.map((_, index) => chosen.get(index) ?? null);
}

/** Whether every "another target" slot can be told apart at once. */
export function distinctTargetsAvailable(effects: readonly Effect[], candidates: Targets): boolean {
  if (!effects.some((e) => flag(e.distinct_from_earlier_targets))) return true;
  return distinctAssignment(effects, candidates) !== null;
}

/**
 * How many targets one node takes (CR 601.2c, 115.1d). `source` is what a
 * divided instruction's amount and count are read from ("where X is its
 * power"); other instructions are read as before. A trigger's also says what
 * its event counted ("up to that many target creatures").
 */
export function targetBounds(game: Game, effect: Effect, controller: PlayerId = NO_PLAYER, xValue = 0, source?: number, trigger?: GameEvent | null): Bounds {
  const scope = { controller, xValue, ...(source !== undefined ? { source } : {}), ...(trigger != null ? { eventAmount: trigger.amount } : {}) };
  if (!dividesAmongTargets(effect)) return countBounds(game, effect, controller, xValue, trigger != null ? scope : undefined);
  const [fewest, most] = countBounds(game, effect, controller, xValue, scope);
  // CR 601.2d: each target receives at least one of what is divided, so no more targets
  // than the amount. "Among one or two (one, two, or three) targets" is read as that
  // count without up_to, or with `fewest`: one at least. "Among up to N" and "among any
  // number of" targets may take none (CR 107.1c, 115.6), as may anything with X = 0.
  const amount = dividedTotal(game, effect, scope);
  const least = Math.min(1, fewest);
  const upTo = most === null ? amount : Math.min(most, amount);
  return [Math.min(least, upTo), upTo];
}

/** The amount a divided instruction divides, as it is announced (CR 601.2d, 608.2d). */
export function dividedTotal(game: Game, effect: Effect, scope: { source?: number; controller: PlayerId; xValue?: number; eventAmount?: number }): number {
  if (effect.amount == null) return 0;
  return Math.max(0, constantOf(effect.amount) ?? matchHooks().evaluate(game, effect.amount, scope));
}

/** An agent that divides an amount among the chosen targets (CR 601.2d). */
interface DivisionChooser {
  chooseDivision?(game: Game, player: PlayerId, source: number, amount: number, targets: readonly number[]): readonly number[] | null;
}

/**
 * CR 601.2d: the division of each divided instruction among its chosen
 * targets, announced now, one group per targeting node (empty for a node
 * that divides nothing). The agent's `chooseDivision` decides; an answer
 * that isn't a division (a share under 1, or not summing to the amount) is
 * replaced by an even split, the remainder to the earliest targets.
 */
export function announceDivision(game: Game, source: GameObject, effects: readonly Effect[], targets: Targets, playerId: PlayerId): number[][] {
  if (!effects.some(dividesAmongTargets)) return [];
  return effects.map((effect, index) => {
    const chosen = index < targets.length ? targets[index]! : [];
    if (!dividesAmongTargets(effect) || chosen.length === 0) return [];
    const amount = dividedTotal(game, effect, { source: source.id, controller: playerId, xValue: source.xValue });
    if (amount < chosen.length) throw new CastError("each target must receive at least one of what is divided");
    const agent = agentFor(game, playerId) as DivisionChooser | null;
    const offered = agent?.chooseDivision?.(game, playerId, source.id, amount, chosen) ?? null;
    if (isDivision(offered, amount, chosen.length)) return offered!.slice();
    const share = Math.floor(amount / chosen.length);
    const extra = amount % chosen.length;
    return chosen.map((_, i) => share + (i < extra ? 1 : 0));
  });
}

/** A legal division: one whole share of at least 1 per target, summing to the amount (CR 601.2d). */
export function isDivision(shares: readonly number[] | null | undefined, amount: number, count: number): boolean {
  return shares != null && shares.length === count && shares.every((n) => Number.isInteger(n) && n >= 1) && shares.reduce((a, b) => a + b, 0) === amount;
}

/** How many targets one node's words take, before any division (CR 601.2c, 115.1d). */
function countBounds(game: Game, effect: Effect, controller: PlayerId, xValue: number, scope: { controller: PlayerId; xValue: number; source?: number; eventAmount?: number } = { controller, xValue }): Bounds {
  const spec = effect.targets;
  // "Two target players", "any number of target players" (no most).
  if (spec == null || targetsItsPlayer(effect)) return [effect.players?.fewest ?? 1, effect.players?.most === 0 ? null : (effect.players?.most ?? 1)];
  if (spec.count == null) return flag(spec.up_to) ? [num(spec.fewest), null] : [1, 1];
  const count = spec.count;
  const most = Math.max(
    0,
    typeof count === "number" ? count : (constantOf(count) ?? matchHooks().evaluate(game, count, scope)),
  );
  return [flag(spec.up_to) ? Math.min(num(spec.fewest), most) : most, most];
}

/**
 * What an agent chose, cut down to what the rules allow: nothing not offered,
 * nothing twice (CR 115.3), nothing earlier in an "another" slot; with
 * `fillRequired`, empty required slots filled deterministically (CR 601.2c).
 */
export function settleTargetChoices(
  game: Game,
  effects: readonly Effect[],
  candidates: Targets,
  picked: Targets,
  options: { fillRequired: boolean; bounds?: readonly Bounds[] },
): number[][] {
  const { fillRequired, bounds } = options;
  let cleaned: number[][] = [];
  const earlier = new Set<number>();
  effects.forEach((effect, index) => {
    const offered = index < picked.length ? picked[index]! : [];
    const about = aboutWhoWasPicked(game, effects.slice(0, index + 1), cleaned)[index]!.targets;
    const named = slotNaming(effects, index) < 0 ? null : (about?.controller_specific ?? null);
    const like = slotLikened(effects, index) >= 0;
    const fits = (id: number): boolean => (named === null || whoseThing(game, effect, id) === named) && (!like || matchHooks().matches(game, game.objects.get(id)!, inCommonOnly(about!), {}));
    const open = (index < candidates.length ? candidates[index]! : []).filter(fits);
    const pool = fromOneGraveyard(game, effect, open, offered.find((id) => open.includes(id)), bounds?.[index]?.[0] ?? 0);
    const legal = new Set(pool);
    const distinct = flag(effect.distinct_from_earlier_targets);
    let kept = [...new Set(offered.filter((id) => legal.has(id) && !(distinct && earlier.has(id))))];
    const [fewest, most] = bounds !== undefined && index < bounds.length ? bounds[index]! : [0, null];
    const fit = goTogether(game, effect);
    if (fit !== null) kept = kept.reduce<number[]>((sofar, id) => (fit([...sofar, id]) ? [...sofar, id] : sofar), []);
    if (most !== null) kept = kept.slice(0, most);
    // CR 601.2c: never more than the text's number of targets, which may be 0 ("X targets", X = 0).
    const wanted = Math.min(Math.max(fewest, fillRequired && required(effect) ? 1 : 0), most ?? Infinity);
    if (kept.length < wanted && legal.size > 0) {
      const free = pool.filter((id) => !kept.includes(id) && !(distinct && earlier.has(id)));
      if (fit !== null) kept = fillTogether(fit, kept, free, wanted) ?? fillTogether(fit, [], [...kept, ...free], wanted) ?? kept;
      else kept = [...kept, ...free.slice(0, wanted - kept.length)];
    }
    cleaned.push(kept);
    for (const id of kept) earlier.add(id);
  });
  const takesNone = (index: number): boolean => bounds !== undefined && index < bounds.length && bounds[index]![1] === 0;
  const boxedIn = effects.some(
    (effect, index) => cleaned[index]!.length === 0 && required(effect) && !takesNone(index) && index < candidates.length && candidates[index]!.length > 0,
  );
  if (fillRequired && boxedIn) {
    const assignment = distinctAssignment(effects, candidates);
    if (assignment !== null) cleaned = cleaned.map((kept, index) => (assignment[index] != null && !takesNone(index) ? [assignment[index]!] : kept));
  }
  return cleaned;
}

/** Whose this is, in the sense a slot about "that player" means: "that player controls", or "from their graveyard". */
const whoseThing = (game: Game, effect: Effect, id: number): PlayerId => {
  const obj = game.objects.get(id);
  return (num(effect.targets!.controller as never) === SPECIFIC_PLAYER ? obj?.controller : obj?.owner) ?? NO_PLAYER;
};

/** CR 115.3, 601.2c: no object twice for one "target"; no earlier target in an "another" slot. */
export function checkDistinctTargets(effects: readonly Effect[], targets: Targets): void {
  const earlier = new Set<number>();
  effects.forEach((effect, index) => {
    const chosen = index < targets.length ? targets[index]! : [];
    if (new Set(chosen).size !== chosen.length) throw new CastError("the same target was chosen twice for one target");
    if (flag(effect.distinct_from_earlier_targets) && chosen.some((id) => earlier.has(id))) {
      throw new CastError("another target must differ from the earlier targets");
    }
    for (const id of chosen) earlier.add(id);
  });
}

/** CR 601.2c: as many targets as the text says, which may be none ("X targets" with X = 0). */
function checkNumberOfTargets(game: Game, effect: Effect, chosen: readonly number[], [fewest, most]: Bounds): void {
  if (chosen.length === 0 && !targetOptional(effect) && most !== 0) throw new CastError("a required target was not chosen");
  if (chosen.length < fewest) throw new CastError(`${fewest} targets are required, ${chosen.length} chosen`);
  if (most !== null && chosen.length > most) throw new CastError(`at most ${most} targets may be chosen`);
  if (fromOneGraveyard(game, effect, chosen, chosen[0], 0).length !== chosen.length) throw new CastError("those cards aren't all in a single graveyard");
  if (chosen.length > 1 && goTogether(game, effect)?.(chosen) === false) throw new CastError("those targets can't be chosen together");
}

/** CR 601.2c: a spell can't be cast without legal targets for every target it requires. */
export function validateTargets(game: Game, spell: GameObject, targets: Targets): void {
  const slots = targetedNodes(spellEffects(game, spell), chosenOrNull(spell.chosenModes), { game, controller: spell.controller, source: spell });
  const effects = aboutWhoWasPicked(game, slots, targets);
  if (targets.length < effects.length) throw new CastError("not every required target was chosen");
  checkDistinctTargets(effects, targets);
  effects.forEach((effect, index) => {
    const chosen = index < targets.length ? targets[index]! : [];
    checkNumberOfTargets(game, effect, chosen, targetBounds(game, effect, spell.controller, spell.xValue, spell.id));
    for (const id of chosen) {
      if (isPlayerTarget(id)) {
        const pid = targetPlayer(id);
        if (player(game, pid).hasLost) throw new CastError("that player has left the game");
        if (playerShieldedFrom(game, pid, spell, spell.controller)) throw new CastError("that player can't be the target of this");
        checkPlayerTarget(game, effect, id, spell.controller);
        continue;
      }
      if (targetsAPlayer(effect)) throw new CastError("only a player can be this target");
      const candidate = game.objects.get(id);
      if (candidate === undefined) throw new CastError("target no longer exists");
      if (effect.targets != null && !matchHooks().matches(game, candidate, effect.targets, { source: spell.id, controller: spell.controller })) {
        throw new CastError(`object ${id} is not a legal target`);
      }
      if (hasProtectionFrom(game, candidate, spell)) throw new CastError(`object ${id} can't be targeted by this spell`);
    }
  });
}

/** CR 115.1, 601.2c: "target opponent" is not you. */
export function checkPlayerTarget(game: Game, effect: Effect, target: number, controller: PlayerId): void {
  if (targetsAPlayer(effect) && !targetablePlayers(game, effect.players ?? null, controller).includes(targetPlayer(target))) {
    throw new CastError("that player is not a legal target");
  }
}

/** A TARGETED event for each chosen object target (CR 115.1), for ward and the like. */
export function announceTargets(game: Game, spell: GameObject, controller: PlayerId): void {
  for (const group of spell.targets) {
    for (const id of group) {
      const target = game.objects.get(id);
      if (target === undefined) continue;
      emit(game, event(EventKind.TARGETED, { objectId: id, player: target.controller, source: spell.id, sourceController: controller }));
    }
  }
}

/**
 * Whether what targets is an ability of `source` rather than `source` as a
 * spell, where only the source is known: a permanent's is, and so is that of
 * a permanent card anywhere else, Auras apart (CR 303.4a).
 */
function targetsByAbility(game: Game, source: GameObject): boolean {
  if (source.ability !== null || source.zone === Zone.BATTLEFIELD) return true;
  if (source.zone === Zone.STACK) return false;
  const chars = characteristicsOf(game, source);
  return !hasType(chars, CardType.INSTANT) && !hasType(chars, CardType.SORCERY) && !hasSubtype(chars, "Aura");
}

/**
 * Shroud, hexproof, "hexproof from", protection, as they apply to targeting
 * (CR 702.11, 702.16, 702.18). `controller` is whose spell or ability it is:
 * an ability on the stack may have another controller than its source.
 */
export function hasProtectionFrom(game: Game, target: GameObject, source: GameObject, controller: PlayerId = source.controller, byAbility: boolean = targetsByAbility(game, source)): boolean {
  const chars = characteristicsOf(game, target);
  if (hasKeyword(chars, "Shroud")) return true;
  // CR 702.11e: "as though it didn't have hexproof" covers "hexproof from".
  if (hasKeyword(chars, "Hexproof") && target.controller !== controller && !targetableDespiteHexproof(game, target, controller)) return true;
  for (const ability of keywordAbilities(chars, "Hexproof from")) {
    if (target.controller === controller || targetableDespiteHexproof(game, target, controller)) continue;
    const quality = ability.quality as { $?: string } | null | undefined;
    if (quality == null) return true;
    if (quality.$ === "ObjectFilter" && matchHooks().matches(game, source, ability.quality as never, { source: target.id, controller: target.controller })) return true;
  }
  // "Can't be the target of spells or abilities your opponents control" (Shielding Plax; CR 101.2), in any zone (Ground Seal).
  if (!canBeTargeted(game, target, source, controller, byAbility)) return true;
  return protectedFrom(game, target, source);
}

/**
 * CR 608.2b: whether something chosen as a target for this instruction is
 * still a legal one, as the spell or ability on the stack begins to resolve.
 * What it gained since counts: hexproof, shroud, protection (F137).
 */
export function targetStillLegal(game: Game, onStack: GameObject, effect: Effect, id: number): boolean {
  // The source of an ability that left is asked as it last was.
  const source = (onStack.ability !== null ? game.objects.get(onStack.source) : undefined) ?? onStack;
  if (isPlayerTarget(id)) {
    const pid = targetPlayer(id);
    return !player(game, pid).hasLost && !playerShieldedFrom(game, pid, source, onStack.controller); // CR 115.4
  }
  const candidate = game.objects.get(id);
  if (candidate === undefined) return false;
  // "Target creature that player controls": the trigger event's player, as when it was chosen.
  const thatPlayer = playerNamedBy(onStack.triggerEvent as GameEvent | null);
  const scope = { source: onStack.source || onStack.id, controller: onStack.controller, thatPlayer };
  if (effect.targets != null && !matchHooks().matches(game, candidate, measuredAgainstIt(game, onStack, effect).targets!, scope)) return false;
  return !hasProtectionFrom(game, candidate, source, onStack.controller, onStack.ability !== null);
}

/** The illegal ones among the chosen targets, as "slot:target"; none for something that targets nothing. */
export function illegalTargets(game: Game, onStack: GameObject, nodes: readonly Effect[]): Set<string> {
  const out = new Set<string>();
  nodes.forEach((node, slot) => {
    for (const id of onStack.targets[slot] ?? []) if (!targetStillLegal(game, onStack, node, id)) out.add(`${slot}:${id}`);
  });
  return out;
}

/** Whether any of an ability's effects is targeted (Python `Ability.is_targeted`). */
export function abilityIsTargeted(ability: Ability): boolean {
  return list(ability.effects).some(containsTargeted);
}
function containsTargeted(effect: Effect): boolean {
  if (isTargeted(effect)) return true;
  return [...list(effect.children), ...list(effect.otherwise)].some(containsTargeted);
}

/** CR 602.2b, 601.2c: an activated ability's chosen targets are legal. */
export function validateAbilityTargets(
  game: Game,
  source: GameObject,
  ability: Ability,
  targets: Targets,
  chosenModes: readonly number[] = [],
  xValue = 0,
): void {
  const slots = targetedNodes(list(ability.effects), chosenOrNull(chosenModes), { game, controller: activatorOf(source), source });
  const effects = aboutWhoWasPicked(game, slots, targets);
  if (targets.length < effects.length) throw new CastError("not every required target was chosen");
  checkDistinctTargets(effects, targets);
  effects.forEach((effect, index) => {
    const chosen = index < targets.length ? targets[index]! : [];
    checkNumberOfTargets(game, effect, chosen, targetBounds(game, effect, activatorOf(source), xValue, source.id));
    for (const id of chosen) {
      if (isPlayerTarget(id)) {
        if (player(game, targetPlayer(id)).hasLost) throw new CastError("that player has left the game");
        checkPlayerTarget(game, effect, id, activatorOf(source));
        continue;
      }
      if (targetsAPlayer(effect)) throw new CastError("only a player can be this target");
      const candidate = game.objects.get(id);
      if (candidate === undefined) throw new CastError("target no longer exists");
      if (effect.targets != null && !matchHooks().matches(game, candidate, effect.targets, { source: source.id, controller: activatorOf(source) })) {
        throw new CastError("illegal target");
      }
    }
  });
}

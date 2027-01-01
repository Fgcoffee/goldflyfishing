/**
 * The total cost of a spell (CR 601.2b, 601.2f, 118.8-9) and cost changes.
 * Ported from cr601_casting.py (chosen_alternative_cost through
 * cost_reductions), with the helpers it calls from
 * cr702_cost_keyword_rules.py (chosen_cost, chosen_mode_costs,
 * cheapest_mode_cost) and cr702_paid_costs.py (apply_emerge).
 */

import { perTargetIncreases, statedTaxes, targetTaxes } from "../dummies";
import { isEmpty, parseCost, plus } from "../mana/cost";
import type { Ability, AdditionalCost, AlternativeCost, Cost, Effect } from "../../ir";
import { riderAbility, waitingRiders } from "../dummies";
import { Zone } from "../../kernel/enums";
import { agentFor, permanents, player, type Game } from "../../kernel/game";
import type { GameObject } from "../../kernel/gameobject";
import { matchHooks } from "../../kernel/hooks";
import type { ObjectId, PlayerId } from "../../kernel/ids";
import type { Action } from "../cr100_game_concepts/priority";
import { commanderTax } from "../cr100_game_concepts/player";
import {
  addCost,
  CostKind,
  componentKind,
  finalMana,
  manaComponent,
  newTotalCost,
  nonManaComponents,
  type TotalCost,
} from "../cr100_game_concepts/costs";
import { additionalCosts, alternativeCosts, charsManaValue, replaceCharacteristics, type Characteristics } from "../cr200_parts_of_a_card/characteristics";
import { flag, ir, list, num, numSet, str } from "../ir_read";
import { fromIR, manaValue, type ManaCost } from "../mana/cost";
import { commanderIdentity } from "../zones";
import { speaksOfTargets } from "./activation_costs";
import { CastError } from "./cast_error";
import { checkPayable, choosePermanents } from "./cost_checks";
import { characteristicsOf, printedCharacteristics } from "./layers";
import { asGivenTo } from "./own_mana_cost";
import { FREE_CAST, WITHOUT_PAYING } from "../play_permissions";
import { legalModes, modalEffect } from "./modes";
import { manaPayable } from "./paying";
import { spellEffects } from "./targeting";

const STATIC: number = ir("AbilityKind.STATIC");
const MODIFY_COST: number = ir("EffectKind.MODIFY_COST");
const GRANT_ABILITY: number = ir("EffectKind.GRANT_ABILITY");

/** CR 601.2b: the alternative cost chosen as the spell was proposed; at most one (CR 118.9a). */
export function chosenAlternativeCost(game: Game, spell: GameObject, act: Action): AlternativeCost | null {
  if (spell.alternativeCostOffered != null) return spell.alternativeCostOffered as AlternativeCost;
  if (act.alternativeCost === FREE_CAST) return WITHOUT_PAYING; // CR 118.9a: a permission gave it (play_permissions.ts)
  // CR 702.37c: a face-down spell has no abilities; its morph cost is read from the card.
  const chars = spell.faceDown ? printedCharacteristics(game, spell) : characteristicsOf(game, spell);
  const available = alternativeCosts(chars) as AlternativeCost[];
  return act.alternativeCost >= 0 && act.alternativeCost < available.length ? available[act.alternativeCost]! : null;
}

/** What a paid alternative cost is remembered as: its keyword, or that it was one the card states ("the {1}{B} cost was paid"). */
export const nameOfCost = (paid: AlternativeCost | null): string =>
  paid === null ? "" : str(paid.keyword) || (str(paid.text) === "alternative cost" ? "alternative cost" : "");

/** Remember how the spell was paid for ("if its sneak cost was paid", CR 702.190b). */
export function recordAlternativeCost(game: Game, spell: GameObject, act: Action): void {
  const alternative = chosenAlternativeCost(game, spell, act);
  if (alternative === null) return;
  spell.alternativeCostPaid = nameOfCost(alternative);
  if (flag(alternative.enters_tapped_and_attacking)) {
    spell.entersTappedAndAttacking = true;
    spell.entersAttackingLike = spell.costPaidObjects.slice();
  }
}

/** CR 601.2f: mana or alternative cost, plus additional costs and increases, then reductions. */
export function computeTotalCost(game: Game, spell: GameObject, playerId: PlayerId, act: Action, fromCommandZone = false): TotalCost {
  const chars = characteristicsOf(game, spell);
  const alternative = chosenAlternativeCost(game, spell, act);
  let total: TotalCost;
  if (alternative !== null && flag(alternative.pays_mana_cost)) {
    // CR 702.133a: the mana cost as usual, plus the permission's own cost.
    total = newTotalCost({ base: fromIR(chars.manaCost), xValue: act.xValue, unpayable: !chars.hasManaCost });
    addCost(total, alternative.cost);
  } else if (alternative !== null) {
    // CR 118.9c: replaces what is paid, not the spell's mana cost.
    total = newTotalCost({ base: manaComponent(alternative.cost), xValue: act.xValue, isAlternative: true });
    total.additional.push(...nonManaComponents(alternative.cost));
    if (str(alternative.keyword).toLowerCase() === "emerge") applyEmerge(game, spell, playerId, total);
  } else if (spell.castWithoutPaying) {
    // CR 118.6a, 118.9d: an alternative cost of nothing, even for a spell with
    // no mana cost, and what is added to it still has to be paid.
    total = newTotalCost({ xValue: act.xValue, isAlternative: true });
  } else {
    // CR 118.6: no mana cost is unpayable, not zero.
    total = newTotalCost({ base: fromIR(chars.manaCost), xValue: act.xValue, unpayable: !chars.hasManaCost });
  }

  // CR 118.8a, 118.9d: additional costs, also on top of an alternative cost.
  const payments = recordedPayments(chars, act.additionalCosts);
  const undecided: Cost[] = [];
  (additionalCosts(chars) as AdditionalCost[]).forEach((additional, index) => {
    for (let i = 0; i < timesCharged(spell, additional, index, payments); i += 1) {
      if (list(additional.cost.choices).length > 0) undecided.push(additional.cost);
      else addCost(total, additional.cost);
    }
  });
  // CR 702.172a: each chosen spree mode adds its cost.
  for (const cost of chosenModeCosts(game, spell)) addCost(total, cost);
  // CR 601.2f: "This spell costs {1}{R} more to cast for each target beyond
  // the first" (Fireball): the targets are chosen by now (CR 601.2c).
  const extraTargets = Math.max(0, spell.targets.flat().length - 1);
  for (const mana of perTargetIncreases(game, spell)) {
    for (let i = 0; i < extraTargets; i += 1) total.base = plus(total.base, parseCost(mana));
  }
  // "Spells your opponents cast that target this creature cost {2} more" (Boreal Elemental).
  for (const { mana, life } of targetTaxes(game, spell, playerId)) {
    if (mana !== "") total.base = plus(total.base, parseCost(mana));
    if (life > 0) total.additional.push({ $: "CostComponent", kind: CostKind.PAY_LIFE as never, amount: { $: "Value", constant: life } });
  }

  if (fromCommandZone && spell.isCommander) {
    total.increase += commanderTax(player(game, playerId), commanderIdentity(game, spell.id)); // CR 903.8
  }
  applyCostChanges(game, spell, playerId, total);
  total.anyType = spell.manaOfAnyType;
  // CR 601.2b: "sacrifice a creature or pay {3}", once the rest is known.
  for (const cost of undecided) addCost(total, chosenAlternative(game, playerId, total, cost, spell));
  return total;
}

/** Optional additional costs that may be paid any number of times (CR 702.56a, 702.33c, 702.157a). */
const PAID_ANY_NUMBER_OF_TIMES = new Set(["replicate", "multikicker", "squad"]);

/** The optional additional costs paid, one index per payment. */
export function recordedPayments(chars: Characteristics, announced: readonly number[]): number[] {
  const costs = additionalCosts(chars) as AdditionalCost[];
  const out: number[] = [];
  for (const index of announced) {
    if (index < 0 || index >= costs.length || !flag(costs[index]!.optional)) continue;
    const repeatable = PAID_ANY_NUMBER_OF_TIMES.has(str(costs[index]!.keyword).toLowerCase());
    if (out.includes(index) && !repeatable) continue;
    out.push(index);
  }
  return out;
}

function timesCharged(spell: GameObject, additional: AdditionalCost, index: number, payments: readonly number[]): number {
  if (str(additional.keyword).toLowerCase() === "escalate") return Math.max(0, spell.chosenModes.length - 1); // CR 702.120a
  if (!flag(additional.optional)) return 1;
  return payments.filter((i) => i === index).length;
}

/** The alternatives of a cost, itself if it has none, whose non-mana parts this player could pay (CR 118.3). */
export function payableAlternatives(game: Game, playerId: PlayerId, cost: Cost, spell: GameObject): Cost[] {
  const choices = list(cost.choices);
  return (choices.length > 0 ? choices : [cost]).filter((option) => {
    try {
      for (const component of nonManaComponents(option)) checkPayable(game, playerId, component, spell, { spell });
    } catch (e) {
      if (e instanceof CastError) return false;
      throw e;
    }
    return true;
  });
}

/** Agents may implement this to pick among the payable alternatives of an additional cost: an index into them. */
export interface CostAlternativeChooser {
  chooseCostAlternative?(game: Game, player: PlayerId, spell: GameObject, options: readonly Cost[]): number;
}

/** What giving up each alternative means by default: showing a card is free, then mana, then life, then the rest as printed. */
function sacrificeRank(option: Cost): number {
  const kinds = nonManaComponents(option).map(componentKind);
  if (kinds.every((k) => k === CostKind.REVEAL || k === CostKind.BEHOLD || k === CostKind.CHOOSE)) return kinds.length > 0 ? 0 : 1;
  return kinds.every((k) => k === CostKind.PAY_LIFE) ? 2 : 3;
}

/**
 * The alternative paid when a cost is written as a choice (CR 601.2b;
 * bargain, CR 702.166a) on top of the rest of the total: the player's pick
 * among those that can be paid. None can be: the first, which fails.
 */
function chosenAlternative(game: Game, playerId: PlayerId, total: TotalCost, cost: Cost, spell: GameObject): Cost {
  const possible = payableAlternatives(game, playerId, cost, spell).filter((option) => {
    if (isEmpty(manaComponent(option))) return true;
    const withIt: TotalCost = { ...total, additional: [...total.additional] };
    addCost(withIt, option);
    return manaPayable(game, playerId, finalMana(withIt), spell);
  });
  if (possible.length === 0) return list(cost.choices)[0]!;
  const agent = agentFor(game, playerId) as CostAlternativeChooser | null;
  const picked = possible.length > 1 ? agent?.chooseCostAlternative?.(game, playerId, spell, possible) : undefined;
  return possible[picked ?? -1] ?? [...possible].sort((a, b) => sacrificeRank(a) - sacrificeRank(b))[0]!;
}

/** CR 702.172a: the costs of the spree modes chosen for this spell. */
export function chosenModeCosts(game: Game, spell: GameObject): Cost[] {
  const modal = modalEffect(spellEffects(game, spell));
  const costs = list(modal?.mode_costs) as Cost[];
  if (costs.length === 0) return [];
  return spell.chosenModes.filter((i) => i >= 0 && i < costs.length).map((i) => costs[i]!);
}

/** The least a spree or tiered spell can add on top of its mana cost: the cheapest mode this player may choose; null otherwise. */
export function cheapestModeCost(game: Game, obj: GameObject, playerId: PlayerId): Cost | null {
  const modal = modalEffect(spellEffects(game, obj));
  const all = list(modal?.mode_costs) as Cost[];
  if (all.length === 0) return null;
  const open = legalModes(game, obj, modal!, playerId).map((i) => all[i]!);
  const costs = open.length > 0 ? open : all;
  let best = costs[0]!;
  for (const c of costs) if (manaValue(manaComponent(c)) < manaValue(manaComponent(best))) best = c;
  return best;
}

/** CR 702.119a, c: the creature to sacrifice for emerge is chosen now, and reduces the cost. */
export function applyEmerge(game: Game, spell: GameObject, playerId: PlayerId, total: TotalCost): void {
  const index = total.additional.findIndex((c) => componentKind(c) === CostKind.SACRIFICE && c.filter != null);
  if (index < 0) return;
  const component = total.additional[index]!;
  const [victim] = choosePermanents(game, playerId, component, 1, spell);
  total.additional[index] = { ...component, filter: { $: "ObjectFilter", specific: [victim!.id] } };
  total.reduction += charsManaValue(characteristicsOf(game, victim!));
}

/** Whether a cost change applies to the spell being cast: its filter with the zone dropped. */
function matchesBeingCast(game: Game, spell: GameObject, effect: Effect, obj: GameObject): boolean {
  if (effect.targets == null) return true;
  const spec = { ...effect.targets, zones: { $set: [] } };
  // CR 601.2a: still where it will be cast from.
  const cast = spell.zone === Zone.STACK ? spell : { ...spell, castFrom: spell.zone };
  return matchHooks().matches(game, cast, spec, { source: obj.id, controller: obj.controller });
}

export function staticConditionHolds(game: Game, ability: Ability, obj: GameObject, remembered: readonly ObjectId[] = []): boolean {
  const condition = ability.static_condition;
  if (condition === undefined || num(condition.kind) === 0) return true;
  return matchHooks().holds(game, condition, { source: obj.id, controller: obj.controller, remembered });
}

/**
 * `chars` with the abilities the card will have as a spell (CR 601.2a-b):
 * grants aimed at spells on the stack, read with the zone dropped.
 */
/** A permanent's static abilities' effects that bear on casting: grants that reach the stack, and cost changes. */
interface CastingStatics {
  readonly grants: readonly (readonly [Ability, Effect])[];
  readonly costs: readonly (readonly [Ability, Effect])[];
  /** Whether one of those costs turns on what is targeted. */
  readonly byTarget: boolean;
}

const NO_STATICS: CastingStatics = { grants: [], costs: [], byTarget: false };
const castingStaticsCache = new WeakMap<Game, { epoch: number; byObject: Map<ObjectId, CastingStatics> }>();

/**
 * `castingStatics` per object, kept for one characteristics epoch, as
 * `characteristicsOf` itself is: every card in hand is checked against every
 * permanent each time the legal actions are listed, and almost no permanent
 * has such an ability. Same answers, in the same order, as scanning.
 */
export function castingStatics(game: Game, obj: GameObject): CastingStatics {
  let cache = castingStaticsCache.get(game);
  if (cache === undefined || cache.epoch !== game.epoch) {
    cache = { epoch: game.epoch, byObject: new Map() };
    castingStaticsCache.set(game, cache);
  }
  let found = cache.byObject.get(obj.id);
  if (found === undefined) {
    const grants: (readonly [Ability, Effect])[] = [];
    const costs: (readonly [Ability, Effect])[] = [];
    for (const ability of characteristicsOf(game, obj).abilities as readonly Ability[]) {
      if (num(ability.kind) !== STATIC || flag(ability.unparsed)) continue;
      for (const effect of list(ability.effects)) {
        const kind = num(effect.kind);
        if (kind === MODIFY_COST) costs.push([ability, effect]);
        else if (kind === GRANT_ABILITY && effect.targets != null && numSet(effect.targets.zones, [Zone.BATTLEFIELD]).has(Zone.STACK)) {
          grants.push([ability, effect]);
        }
      }
    }
    found = grants.length === 0 && costs.length === 0 ? NO_STATICS : { grants, costs, byTarget: costs.some(([ability, effect]) => turnsOnTargets(ability, effect)) };
    cache.byObject.set(obj.id, found);
  }
  return found;
}

export function asItWouldBeCast(game: Game, card: GameObject, chars: Characteristics): Characteristics {
  if (card.zone === Zone.STACK) return chars;
  const granted: Ability[] = [];
  for (const obj of permanents(game)) {
    for (const [ability, effect] of castingStatics(game, obj).grants) {
      {
        if (!matchesBeingCast(game, card, effect, obj)) continue;
        if (!staticConditionHolds(game, ability, obj)) continue;
        granted.push(...list(effect.granted_abilities).map((a) => asGivenTo(a, chars)));
        for (const word of list(effect.keywords)) granted.push({ $: "Ability", kind: STATIC as never, keyword: word, text: word });
      }
    }
  }
  // "This spell has flash as long as you control a Desert" (CR 113.6e, 702.8a): from wherever it is cast.
  for (const ability of chars.abilities as readonly Ability[]) {
    if (num(ability.kind) !== STATIC || flag(ability.unparsed) || !numSet(ability.functions_in, [Zone.BATTLEFIELD]).has(card.zone)) continue;
    for (const effect of list(ability.effects)) {
      if (num(effect.kind) !== GRANT_ABILITY || !flag(effect.targets?.source_only) || !staticConditionHolds(game, ability, card)) continue;
      granted.push(...list(effect.granted_abilities));
      for (const word of list(effect.keywords)) granted.push({ $: "Ability", kind: STATIC as never, keyword: word, text: word });
    }
  }
  // "The next spell you cast this turn has improvise" (rules/dummies.ts).
  for (const rider of waitingRiders(game, card.controller, card)) {
    const ability = riderAbility(rider);
    if (ability !== null) granted.push(ability);
  }
  return granted.length === 0 ? chars : replaceCharacteristics(chars, { abilities: [...chars.abilities, ...granted] });
}

function turnsOnTargets(ability: Ability, effect: Effect): boolean {
  return effect.targets?.targets_matching != null || effect.targets?.targets_player != null || speaksOfTargets(ability.static_condition) || speaksOfTargets(effect.amount);
}

/** Whether what this spell costs may depend on what it targets: its own words, or a permanent's. */
export function castPriceTurnsOnTargets(game: Game, spell: GameObject): boolean {
  return castingStatics(game, spell).byTarget || permanents(game).some((obj) => castingStatics(game, obj).byTarget);
}

/** One "costs {N} less/more to cast": `times` is signed (negative cheaper), of `mana` or of {1}. */
interface CostChange {
  readonly times: number;
  readonly mana: ManaCost | null;
  readonly coloredOnly: boolean;
}

/** effects.py/clauses.py COLORED_MANA_ONLY: "this effect reduces only the amount of colored mana you pay". */
const COLORED_MANA_ONLY = "colored mana only";

/**
 * Every cost change that applies to this spell, evaluated ("{1} less for each
 * artifact you control"). The spell's own static abilities count (affinity,
 * improvise, "this spell costs {1} less to cast ...").
 */
function costChanges(game: Game, card: GameObject, playerId: PlayerId): CostChange[] {
  const out: CostChange[] = [];
  // CR 601.2a: "spells you cast" is about whoever is casting it, also when the card is someone else's.
  const spell = card.controller === playerId ? card : { ...card, controller: playerId };
  for (const obj of [...permanents(game), spell]) {
    for (const [ability, effect] of castingStatics(game, obj).costs) {
      if (!matchesBeingCast(game, spell, effect, obj)) continue;
      // CR 601.2c: its own price may speak of its targets, chosen by now ("if it targets a tapped creature").
      const remembered = obj === spell ? (spell.targets.flat().filter((id) => id > 0) as ObjectId[]) : [];
      if (!staticConditionHolds(game, ability, obj, remembered)) continue; // CR 611.3a
      const times = effect.amount == null ? 0 : matchHooks().evaluate(game, effect.amount, { source: obj.id, controller: obj.controller, remembered });
      if (!times) continue;
      const symbols = list(effect.mana_produced) as readonly string[];
      out.push({
        times,
        mana: symbols.length > 0 ? parseCost(symbols.join("")) : null,
        coloredOnly: list(effect.keywords).includes(COLORED_MANA_ONLY),
      });
    }
  }
  for (const { mana, times } of statedTaxes(game, spell, playerId)) if (times > 0) out.push({ times, mana: parseCost(mana), coloredOnly: false });
  return out;
}

/** CR 601.2f, 118.7: the cost changes that apply to this spell, on top of what `total` holds. */
export function applyCostChanges(game: Game, spell: GameObject, playerId: PlayerId, total: TotalCost): void {
  if (spell.costsMore > 0) total.increase += spell.costsMore;
  else total.reduction -= spell.costsMore;
  for (const { times, mana, coloredOnly } of costChanges(game, spell, playerId)) {
    if (mana === null) {
      if (times > 0) total.increase += times;
      else total.reduction -= times;
      continue;
    }
    for (let i = Math.abs(times); i > 0; i -= 1) {
      if (times > 0) total.base = plus(total.base, mana);
      else if (coloredOnly) total.coloredReduction = plus(total.coloredReduction, mana);
      else total.manaReduction = plus(total.manaReduction, mana);
    }
  }
}


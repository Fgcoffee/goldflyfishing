/**
 * The game side of mana planning: `ManaPlanHost<Game>` for the parser's
 * rules/mana/plan.ts. Ported from mtgfish/rules/cr600_spells_and_abilities/
 * mana_plan.py (mana_options, _still_activatable, _outcomes, _produced,
 * _predict, plan_payment's early return, execute_plan, can_produce).
 */

import { activationForbiddenByChosenName } from "../dummies";
import type { Ability, Effect, ObjectFilter } from "../../ir";
import { Color, Zone } from "../../kernel/enums";
import { permanents, player, type Game } from "../../kernel/game";
import { isLive, type GameObject } from "../../kernel/gameobject";
import type { PlayerId } from "../../kernel/ids";
import { manaComponent, requiresTapping } from "../cr100_game_concepts/costs";
import { isUsableManaAbility } from "../cr200_parts_of_a_card/characteristics";
import { matchHooks } from "../../kernel/hooks";
import { flag, ir, irEqual, list, num, numSet, strs } from "../ir_read";
import { fromIR, isEmpty, variableCount, type ManaCost } from "../mana/cost";
import { findPayment } from "../mana/payment";
import {
  executePlan,
  optionDrawback,
  planPayment,
  PlanNoLongerHolds,
  sortSourceOptions,
  type ManaOption,
  type ManaPlanHost,
} from "../mana/plan";
import { manaKind, type ManaKind, type ManaPool, type PaymentContext } from "../mana/pool";
import { CastError } from "./cast_error";
import { activationManaCost } from "./activation_costs";
import { activationLimitReached, canPayActivation, payActivation, recordActivation } from "./paying";
import { characteristicsOf } from "./layers";
import { chooseModes, legalModes, modalEffect } from "./modes";
import {
  ALL_SINGLE_COLORS,
  amount2Of,
  combinationsOf,
  countOf,
  eachItsOwnColour,
  firstColor,
  isSnowSource,
  manaColorChoices,
  manaKindOf,
  manaRestrictionOf,
  newResolution,
  resolveManaAbility,
  singleColors,
} from "./resolve";
import { resolveManaTriggers, noteManaAbility } from "./triggers";
import { Act, prohibited } from "../cr500_turn_structure/restrictions";
import { lifeToPayWith } from "./cost_checks";
import { constantOf } from "./effect_props";
import { withColourLimit } from "../dummies";

const ADD_MANA: number = ir("EffectKind.ADD_MANA");
const SEQUENCE: number = ir("EffectKind.SEQUENCE");
const CHOOSE_QUALITY: number = ir("EffectKind.CHOOSE_QUALITY");

/**
 * What a cost is paid for (CR 106.6): a spell being cast, an ability being
 * activated, or another cost by its names; null where it has none (ward, an
 * attack tax, "unless you pay {2}").
 */
export type PayingFor =
  | { readonly spell: GameObject }
  | { readonly source: GameObject; readonly ability: Ability }
  | { readonly named: readonly string[] }
  | null;

const SET_CLASS_LEVEL: number = ir("EffectKind.SET_CLASS_LEVEL");
const hasX = (cost: ManaCost): boolean => variableCount(cost) > 0;

/** `paying` as a mana restriction asks about it, for `playerId`, who pays. */
export function paymentContextOf(game: Game, playerId: PlayerId, paying: PayingFor): PaymentContext | null {
  if (paying === null) return null;
  if ("named" in paying) return { purpose: "other", named: paying.named, matches: () => false };
  if ("spell" in paying) {
    const spell = paying.spell;
    // CR 601.2a: before it is on the stack, where it is is where it's cast from.
    const from = spell.zone === Zone.STACK ? spell.castFrom : spell.zone;
    const is = (spec: ObjectFilter): boolean => {
      if (list(spec.any_of).length > 0 && !list(spec.any_of).some(is)) return false;
      const [only, not] = [numSet(spec.cast_from), numSet(spec.not_cast_from)];
      if (only.size > 0 && (from === null || !only.has(from))) return false;
      if (not.size > 0 && (from === null || not.has(from))) return false;
      const rest: ObjectFilter = { ...spec, any_of: [], zones: { $set: [] }, cast_from: { $set: [] }, not_cast_from: { $set: [] }, is_ability: null };
      return matchHooks().matches(game, spell, rest, { controller: playerId });
    };
    return { purpose: "spell", named: hasX(fromIR(characteristicsOf(game, spell).manaCost)) ? ["{X}"] : [], matches: is };
  }
  const { source, ability } = paying;
  const named: string[] = [];
  if (hasX(manaComponent(ability.cost))) named.push("{X}");
  if (/^equip\b/i.test(String(ability.keyword ?? ""))) named.push("equip");
  if (/^power-up\b/i.test(String(ability.keyword ?? ability.text ?? ""))) named.push("power-up");
  if (list(ability.effects).some((e) => num(e.kind) === SET_CLASS_LEVEL)) named.push("class level");
  return { purpose: "ability", named, matches: (spec) => matchHooks().matches(game, source, spec, { controller: playerId }) };
}

export const MANA_HOST: ManaPlanHost<Game> = {
  manaOptions,
  stillActivatable,
  activate(game, playerId, option, ability) {
    const obj = game.objects.get(option.source)!;
    payActivation(game, obj, ability);
    recordActivation(game, obj, ability, indexOf(game, obj, ability, option.abilityIndex), playerId);
    const modes = option.modes.length > 0 ? chooseModes(game, obj, list(ability.effects), playerId, { announced: option.modes }) : [];
    resolveManaAbility(
      newResolution(game, obj.id, playerId, { chosenModes: modes, manaColor: option.color, manaColors: option.colors ?? null }),
      list(ability.effects),
      { tapped: requiresTapping(ability.cost) },
    );
    resolveManaTriggers(game);
    noteManaAbility(game, obj, ability, playerId);
  },
};

/**
 * The colours (and whether colorless) this permanent's mana abilities could
 * produce, costs and tapped state aside (CR 106.7: "could produce").
 */
export function couldProduce(game: Game, obj: GameObject, playerId: PlayerId): { colours: number; colorless: boolean } {
  let colours = 0;
  let colorless = false;
  for (const ability of characteristicsOf(game, obj).abilities as readonly Ability[]) {
    if (!flag(ability.is_mana_ability) || flag(ability.unparsed)) continue;
    for (const [, , kinds] of outcomes(game, obj, ability, playerId)) {
      for (const kind of kinds) {
        if (kind.color === Color.NONE) colorless = true;
        else colours |= kind.color;
      }
    }
  }
  return { colours, colorless };
}

/** Every untapped source the player could activate now, one list of alternatives each. */
export function manaOptions(game: Game, playerId: PlayerId): ManaOption[][] {
  const perSource: ManaOption[][] = [];
  for (const obj of [...permanents(game, playerId)].sort((a, b) => a.id - b.id)) {
    const options: ManaOption[] = [];
    (characteristicsOf(game, obj).abilities as readonly Ability[]).forEach((ability, index) => {
      if (!isUsableManaAbility(ability) || !canPayActivation(game, obj, ability)) return;
      // CR 602.5b: "Activate only once each turn" (Wall of Roots) holds while paying too.
      if (activationLimitReached(game, obj, ability, index)) return;
      // F99, CR 602.5 / 605.1a: Phyrexian Revoker stops mana abilities too, paying included.
      if (activationForbiddenByChosenName(game, obj, true)) return;
      // CR 602.5: a prohibition on activating its mana abilities (Arrest: "its activated abilities can't be activated") holds while paying too.
      if (prohibited(game, Act.ACTIVATE_MANA_ABILITY, { obj, player: playerId }) !== null) return;
      // CR 602.5b: an "activate only ..." condition applies to a mana ability too (Lavinia: "only during an opponent's turn").
      const condition = ability.activation_condition;
      if (condition != null && num(condition.kind) !== 0 && !matchHooks().holds(game, condition, { source: obj.id, controller: playerId })) return;
      const cost = activationManaCost(game, obj, ability);
      const manaCost: ManaCost | null = isEmpty(cost) ? null : cost;
      for (const [modes, color, produces, colors] of outcomes(game, obj, ability, playerId)) {
        if (produces.length === 0) continue;
        options.push({ source: obj.id, abilityIndex: index, modes, color, ...(colors === null ? {} : { colors }), produces, manaCost, drawback: optionDrawback(ability, modes), ability });
      }
    });
    if (options.length > 0) perSource.push(sortSourceOptions(options));
  }
  return perSource;
}

/** Where the ability stands among the permanent's abilities now: the place planned, unless an effect ended and moved it. */
function indexOf(game: Game, obj: GameObject, ability: Ability, planned: number): number {
  const abilities = characteristicsOf(game, obj).abilities as readonly Ability[];
  return planned < abilities.length && irEqual(abilities[planned], ability) ? planned : Math.max(0, abilities.findIndex((a) => irEqual(a, ability)));
}

/** The planned ability if its source is still there, still has it (by identity) and can pay (F61). */
export function stillActivatable(game: Game, option: ManaOption): Ability | null {
  const obj = game.objects.get(option.source);
  if (obj === undefined || !isLive(obj) || obj.zone !== Zone.BATTLEFIELD) return null;
  const abilities = characteristicsOf(game, obj).abilities as readonly Ability[];
  if (option.abilityIndex < 0 || option.abilityIndex >= abilities.length) return null;
  let ability: Ability | undefined = abilities[option.abilityIndex];
  if (option.ability !== undefined && !irEqual(ability, option.ability)) {
    ability = abilities.find((a) => irEqual(a, option.ability));
    if (ability === undefined) return null;
  }
  if (activationForbiddenByChosenName(game, obj, true)) return null; // F99
  if (activationLimitReached(game, obj, ability!, indexOf(game, obj, ability!, option.abilityIndex))) return null; // CR 602.5b
  if (prohibited(game, Act.ACTIVATE_MANA_ABILITY, { obj, player: obj.controller }) !== null) return null; // CR 602.5
  return canPayActivation(game, obj, ability!) ? ability! : null;
}

type Outcome = [number[], Color, ManaKind[], readonly Color[] | null];

/** (modes, colour, mana added, each mana's colour where each has its own) for each way the ability can be activated. */
function outcomes(game: Game, obj: GameObject, ability: Ability, playerId: PlayerId): Outcome[] {
  const effects = list(ability.effects);
  const modal = modalEffect(effects);
  if (modal === null) return produced(game, obj, effects, playerId).map(([c, p, each]) => [[], c, p, each]);
  const out: Outcome[] = [];
  for (const mode of legalModes(game, obj, modal, playerId)) {
    const branch = effects.map((e) => (e === modal ? list(modal.children)[mode]! : e));
    for (const [c, p, each] of produced(game, obj, branch, playerId)) out.push([[mode], c, p, each]);
  }
  return out;
}

function addManaEffects(effects: readonly Effect[]): Effect[] {
  const out: Effect[] = [];
  for (const e of effects) {
    if (num(e.kind) === ADD_MANA) out.push(e);
    else if (num(e.kind) === SEQUENCE) out.push(...addManaEffects(list(e.children)));
  }
  return out;
}

function choosesColour(effects: readonly Effect[]): boolean {
  return effects.some(
    (e) => (num(e.kind) === CHOOSE_QUALITY && strs(e.keywords).includes("color")) || (num(e.kind) === SEQUENCE && choosesColour(list(e.children))),
  );
}

/** (colour choice, mana, colours chosen one by one) for effects with no modes left; one "any colour" choice is branched on. */
function produced(game: Game, obj: GameObject, effectsIn: readonly Effect[], playerId: PlayerId): [Color, ManaKind[], readonly Color[] | null][] {
  const effects = withColourLimit(game, obj, playerId, effectsIn); // mana-colour-limit (rules/dummies.ts)
  const adds = addManaEffects(effects);
  if (adds.length === 0) return [];
  if (choosesColour(effects) && adds.some((e) => flag(e.colors_chosen))) {
    // "Choose a color. Add ... of that color": each choice predicted with it recorded.
    const before = obj.chosenColor;
    try {
      return ALL_SINGLE_COLORS.map((color): [Color, ManaKind[], null] => {
        obj.chosenColor = color;
        return [color, adds.flatMap((e) => predict(game, obj, e, playerId, color)), null];
      });
    } finally {
      obj.chosenColor = before;
    }
  }
  const own = adds.find((e) => eachItsOwnColour(e) !== null);
  if (own !== undefined) {
    // "Two mana in any combination of colors": every combination is a way (CR 106.1b).
    const n = countOf(newResolution(game, obj.id, playerId), own);
    return combinationsOf(singleColors(manaColorChoices(game, playerId, own)), n, eachItsOwnColour(own)!).map((each) => [
      Color.NONE,
      adds.flatMap((e) => predict(game, obj, e, playerId, Color.NONE, each)),
      each,
    ]);
  }
  let menu = 0;
  for (const e of adds) {
    if (list(e.mana_produced).length === 0 && !flag(e.colors_chosen) && num(e.colors)) menu |= manaColorChoices(game, playerId, e);
  }
  const choices = menu ? ALL_SINGLE_COLORS.filter((c) => (menu & c) !== 0) : [Color.NONE];
  return choices.map((color): [Color, ManaKind[], null] => [color, adds.flatMap((e) => predict(game, obj, e, playerId, color)), null]);
}

/** What ADD_MANA would add, without adding it. */
function predict(game: Game, obj: GameObject, effect: Effect, playerId: PlayerId, color: Color, each: readonly Color[] = []): ManaKind[] {
  const snow = isSnowSource(game, obj);
  const resolution = newResolution(game, obj.id, playerId);
  const restriction = manaRestrictionOf(effect, obj);
  const symbols = list(effect.mana_produced);
  const times = <T>(n: number, make: () => T): T[] => Array.from({ length: Math.max(0, n) }, make);
  if (symbols.length > 0) {
    const repeat = constantOf(effect.amount2 ?? { $: "Value" }) === 0 ? 1 : Math.max(0, amount2Of(resolution, effect));
    return times(repeat, () => symbols.map((s) => manaKindOf(s, { snow, restriction }))).flat();
  }
  const amount = countOf(resolution, effect);
  if (eachItsOwnColour(effect) !== null) return each.map((c) => manaKind(c, { snow, restriction }));
  if (flag(effect.colors_chosen)) return times(amount, () => manaKind((obj.chosenColor || Color.NONE) as Color, { snow, restriction }));
  if (num(effect.colors)) {
    const menu = manaColorChoices(game, playerId, effect);
    if (!menu) return []; // CR 903.4f
    const pick = color && (menu & color) === color ? color : firstColor(menu);
    return times(amount, () => manaKind(pick, { snow, restriction }));
  }
  return times(amount, () => manaKind(Color.NONE, { snow, restriction }));
}

/**
 * The mana abilities to activate so `cost` can be paid, or null; [] when the
 * pool already covers it (Python plan_payment). One life is kept back.
 */
export function planPaymentFor(
  game: Game,
  playerId: PlayerId,
  cost: ManaCost,
  paying: PayingFor = null,
  options: { pool?: ManaPool; sources?: ManaOption[][] } = {},
): ManaOption[] | null {
  const p = player(game, playerId);
  const pool = options.pool ?? p.manaPool;
  const paymentContext = paymentContextOf(game, playerId, paying);
  if (findPayment(pool, cost, { lifeAvailable: Math.max(0, lifeToPayWith(game, p.id, "cost") - 1), context: paymentContext }) !== null) return [];
  const sources = options.sources ?? manaOptions(game, playerId);
  if (sources.length === 0) return null;
  return planPayment({ pool, life: p.life, cost, sources, context: paymentContext });
}

/** Whether the pool plus untapped sources can pay `cost`. */
export function canProduceFor(game: Game, playerId: PlayerId, cost: ManaCost, paying: PayingFor = null): boolean {
  return planPaymentFor(game, playerId, cost, paying) !== null;
}

/** Activate the planned abilities in order; a plan that no longer holds rewinds the cast (F61). */
export function executePlanFor(game: Game, playerId: PlayerId, plan: readonly ManaOption[]): void {
  try {
    executePlan(MANA_HOST, game, playerId, plan);
  } catch (e) {
    if (e instanceof PlanNoLongerHolds) throw new CastError(e.message);
    throw e;
  }
}

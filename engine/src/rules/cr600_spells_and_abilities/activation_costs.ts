/**
 * What an activation costs in mana (CR 602.2b, 601.2f): what is printed, plus
 * every increase, minus every reduction. The ability's own line ("this ability
 * costs {1} less to activate for each ...") and permanents' static abilities
 * ("activated abilities of creatures you control cost {2} less to activate")
 * both change it, and either may turn on the targets, chosen before the cost
 * is worked out (CR 601.2c).
 */

import type { Ability, Effect } from "../../ir";
import { Zone } from "../../kernel/enums";
import { permanents, type Game } from "../../kernel/game";
import { enteredThisTurn, newGameObject, ObjectKind, type GameObject } from "../../kernel/gameobject";
import { matchHooks } from "../../kernel/hooks";
import { NO_OBJECT, type ObjectId } from "../../kernel/ids";
import { manaComponent } from "../cr100_game_concepts/costs";
import { flag, ir, list, num } from "../ir_read";
import { fromIR, increasedBy, isEmpty, isGeneric, ManaSymbolKind, manaValue, parseCost, plus, reducedBy, reducedByMana, substituteX, symbol, type ManaCost } from "../mana/cost";
import { characteristicsOf } from "./layers";
import { candidatesForEach, targetedNodes } from "./targeting";
import { castingStatics, staticConditionHolds } from "./total_cost";

const DUMMY = ir("EffectKind.DUMMY");
const CONDITIONAL = ir("EffectKind.CONDITIONAL");
const SEQUENCE = ir("EffectKind.SEQUENCE");
const ALWAYS = ir("ConditionKind.ALWAYS");
/** parser/activation_costs.py NOT_BELOW_ONE: "this effect can't reduce the mana in that cost to less than one mana". */
const NOT_BELOW_ONE = "not below one mana";

type Targets = readonly (readonly number[])[];

/** One change: `times` is signed (negative cheaper), of `mana` or of {1}. */
interface Change {
  readonly times: number;
  readonly mana: ManaCost | null;
  readonly notBelowOne: boolean;
}

/** The mana this activation costs, for its targets once they are chosen; X as announced (CR 107.3a), else left as {X}. */
export function activationManaCost(game: Game, source: GameObject, ability: Ability, xValue?: number, targets: Targets = []): ManaCost {
  const printed = manaComponent(ability.cost);
  let cost = xValue === undefined ? printed : substituteX(printed, xValue);
  const changes = [...ownChanges(game, source, ability, targets), ...otherChanges(game, source, ability, targets)];
  for (const change of changes) if (change.times > 0) cost = change.mana === null ? increasedBy(cost, change.times) : repeated(cost, change, plus);
  cost = poweredUp(game, source, ability, cost);
  // CR 601.2f: reductions in any order, so the ones that stop at one mana first; another can still take the last.
  for (const change of changes) if (change.times < 0 && change.notBelowOne) cost = downToOne(cost, reduced(cost, change));
  for (const change of changes) if (change.times < 0 && !change.notBelowOne) cost = reduced(cost, change);
  return ofTheChosenColour(ability) ? inOneColour(cost, source.chosenColor) : cost;
}

/** "Spend only mana of the chosen color to activate this ability" (Throne of Eldraine). */
const ofTheChosenColour = (ability: Ability): boolean =>
  list(ability.effects).some((e) => num(e.kind) === DUMMY && e.rule === "activation-cost-change" && list(e.keywords).includes(CHOSEN_COLOUR_ONLY));
const CHOSEN_COLOUR_ONLY = "of the chosen color only";

/** The cost with its generic mana, which any mana pays (CR 107.4b), as that many symbols of one colour; none chosen, nothing pays it. */
function inOneColour(cost: ManaCost, colour: number): ManaCost {
  const symbols = cost.symbols.flatMap((s) =>
    isGeneric(s) ? Array.from({ length: s.generic }, () => symbol(ManaSymbolKind.COLORED, { colors: colour as never, text: s.text })) : [s],
  );
  return { symbols };
}

function repeated(cost: ManaCost, change: Change, once: (cost: ManaCost, mana: ManaCost) => ManaCost): ManaCost {
  let out = cost;
  for (let i = Math.abs(change.times); i > 0; i -= 1) out = once(out, change.mana!);
  return out;
}

function reduced(cost: ManaCost, change: Change): ManaCost {
  return change.mana === null ? reducedBy(cost, -change.times) : repeated(cost, change, reducedByMana);
}

/** `after`, unless that is less than one mana where `before` was not. */
function downToOne(before: ManaCost, after: ManaCost): ManaCost {
  return manaValue(before) >= 1 && manaValue(after) < 1 ? parseCost("{1}") : after;
}

/** CR 702.193a-b, 118.7: power-up costs its permanent's own mana cost less if that entered this turn. */
function poweredUp(game: Game, source: GameObject, ability: Ability, mana: ManaCost): ManaCost {
  if (isEmpty(mana) || !flag(ability.reduced_by_own_mana_cost_on_entry) || source.zone !== Zone.BATTLEFIELD || !enteredThisTurn(source, game.turn)) {
    return mana;
  }
  const own = substituteX(fromIR(characteristicsOf(game, source).manaCost), 0);
  return isEmpty(own) ? mana : reducedByMana(mana, own);
}

/** "This ability costs {1} less to activate for each legendary creature you control", "... if it targets a tapped creature". */
function ownChanges(game: Game, source: GameObject, ability: Ability, targets: Targets): Change[] {
  const out: Change[] = [];
  const context = { source: source.id, controller: source.controller, remembered: objectsAmong(targets) };
  const walk = (effects: readonly Effect[]): void => {
    for (const effect of effects) {
      const kind = num(effect.kind);
      if (kind === CONDITIONAL) {
        if (effect.condition == null || num(effect.condition.kind) === ALWAYS || matchHooks().holds(game, effect.condition, context)) walk(list(effect.children));
      } else if (kind === SEQUENCE) {
        walk(list(effect.children));
      } else if (kind === DUMMY && effect.rule === "activation-cost-change" && effect.amount != null) {
        out.push(changeOf(effect, matchHooks().evaluate(game, effect.amount, context)));
      }
    }
  };
  walk(list(ability.effects));
  return out;
}

/** What permanents' static abilities do to it, each asked of the ability as it would be on the stack. */
function otherChanges(game: Game, source: GameObject, ability: Ability, targets: Targets): Change[] {
  const givers = priceGivers(game);
  if (givers.length === 0) return [];
  const activated = newGameObject(NO_OBJECT, {
    kind: ObjectKind.ABILITY, owner: source.controller, controller: source.controller, zone: Zone.STACK, ability, source: source.id, targets: targets.map((g) => g.slice()),
  });
  const out: Change[] = [];
  for (const [giver, said, effect] of givers) {
    if (giver.phasedOut || giver.zone !== Zone.BATTLEFIELD) continue;
    const context = { source: giver.id, controller: giver.controller };
    if (!matchHooks().matches(game, activated, effect.targets!, context) || !staticConditionHolds(game, said, giver)) continue;
    out.push(changeOf(effect, effect.amount == null ? 0 : matchHooks().evaluate(game, effect.amount, context)));
  }
  return out;
}

function changeOf(effect: Effect, times: number): Change {
  const symbols = list(effect.mana_produced) as readonly string[];
  return { times, mana: symbols.length > 0 ? parseCost(symbols.join("")) : null, notBelowOne: list(effect.keywords).includes(NOT_BELOW_ONE as never) };
}

type Giver = readonly [GameObject, Ability, Effect];
const giversCache = new WeakMap<Game, { epoch: number; size: number; givers: readonly Giver[] }>();

/** The static abilities on the battlefield that change what abilities cost: none, almost always, and asked for every ability. */
function priceGivers(game: Game): readonly Giver[] {
  const cached = giversCache.get(game);
  if (cached !== undefined && cached.epoch === game.epoch && cached.size === game.battlefield.length) return cached.givers;
  const givers: Giver[] = [];
  for (const obj of permanents(game)) {
    for (const [ability, effect] of castingStatics(game, obj).costs) if (effect.targets?.is_ability === true) givers.push([obj, ability, effect]);
  }
  giversCache.set(game, { epoch: game.epoch, size: game.battlefield.length, givers });
  return givers;
}

function objectsAmong(targets: Targets): ObjectId[] {
  return targets.flat().filter((id) => id > 0) as ObjectId[];
}

/** Whether a price says something of the targets: the objects it remembers as it is worked out. */
export function speaksOfTargets(node: unknown): boolean {
  if (Array.isArray(node)) return node.some(speaksOfTargets);
  if (node === null || typeof node !== "object") return false;
  const fields = node as Record<string, unknown>;
  return fields.remembered === true || Object.values(fields).some(speaksOfTargets);
}

/** Whether what this activation costs may depend on what it targets. */
export function priceTurnsOnTargets(game: Game, ability: Ability): boolean {
  if (priceGivers(game).some(([, , effect]) => effect.targets!.targets_matching != null || effect.targets!.targets_player != null)) return true;
  return list(ability.effects).some(function asks(effect: Effect): boolean {
    if (num(effect.kind) === DUMMY && effect.rule === "activation-cost-change") return speaksOfTargets(effect.amount);
    if (num(effect.kind) !== CONDITIONAL && num(effect.kind) !== SEQUENCE) return false;
    const children = list(effect.children);
    return children.some(asks) || (speaksOfTargets(effect.condition) && children.some((c) => c.rule === "activation-cost-change"));
  });
}

/**
 * Every different mana cost this activation could have: one, unless it turns
 * on the targets, which aren't chosen yet when a player asks whether they
 * could activate it (CR 601.2c, 601.2f).
 */
export function possibleActivationCosts(game: Game, source: GameObject, ability: Ability, xValue: number, targets?: Targets): ManaCost[] {
  if (targets !== undefined || !priceTurnsOnTargets(game, ability)) return [activationManaCost(game, source, ability, xValue, targets)];
  const nodes = targetedNodes(list(ability.effects), [], { game, controller: source.controller, source });
  const each = [...new Set(candidatesForEach(game, source, nodes, source.controller).flat())];
  const costs = each.map((id) => activationManaCost(game, source, ability, xValue, [[id]]));
  // Two targets may do what one can't ("if it targets two creatures you control").
  if (nodes.length > 1) costs.push(activationManaCost(game, source, ability, xValue, [each]));
  return costs.length > 0 ? costs : [activationManaCost(game, source, ability, xValue)];
}

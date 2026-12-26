/**
 * "Gains flashback. The flashback cost is equal to its mana cost" (CR
 * 613.1f, 702.34a): an ability given at the price of the object's own mana
 * cost, written out for the object it is given to. An object with no mana
 * cost can't have it paid (CR 118.6).
 */

import type { Ability, CostComponent } from "../../ir";
import { CostKind } from "../cr100_game_concepts/costs";
import type { Characteristics } from "../cr200_parts_of_a_card/characteristics";
import { num } from "../ir_read";
import { activeAbilities } from "../dummies";
import { fromIR, manaValue, parseCost, reducedBy, type ManaCost } from "../mana/cost";

const ASKS = new WeakMap<object, boolean>();
const WRITTEN = new WeakMap<object, Map<string, Ability>>();
const CARRIED_OUT = new WeakMap<Ability, Ability>();

const isOwnCost = (node: object): node is CostComponent =>
  (node as { $?: string }).$ === "CostComponent" && num((node as CostComponent).kind) === CostKind.OWN_MANA_COST;

function asksForIt(node: unknown): boolean {
  if (node === null || typeof node !== "object") return false;
  let asks = ASKS.get(node);
  if (asks === undefined) {
    asks = isOwnCost(node) || Object.values(node).some(asksForIt);
    ASKS.set(node, asks);
  }
  return asks;
}

function writtenOut(node: unknown, cost: ManaCost | null): unknown {
  if (!asksForIt(node)) return node;
  if (isOwnCost(node as object)) {
    const component = node as CostComponent;
    if (cost === null) return { ...component, kind: CostKind.UNPARSED };
    // "Encore {X}, where X is its mana value": that much generic mana.
    const price = component.scale != null ? parseCost(`{${manaValue(cost)}}`) : reducedBy(cost, num(component.amount?.constant));
    const mana = { $: "ManaCost", symbols: price.symbols.map((s) => ({ $: "ManaSymbol", ...s })) };
    return { ...component, kind: CostKind.MANA, amount: undefined, scale: undefined, mana };
  }
  if (Array.isArray(node)) return node.map((one) => writtenOut(one, cost));
  return Object.fromEntries(Object.entries(node as object).map(([name, value]) => [name, writtenOut(value, cost)]));
}

/** The abilities as the engine carries them out: keywords written out as printed ones are (rules/dummies.ts). */
function carriedOut(ability: Ability): Ability {
  let found = CARRIED_OUT.get(ability);
  if (found === undefined) CARRIED_OUT.set(ability, (found = activeAbilities([ability])[0] ?? ability));
  return found;
}

/** A granted ability as an object with these characteristics has it. */
export function asGivenTo(ability: Ability, has: Characteristics): Ability {
  if (!asksForIt(ability)) return carriedOut(ability);
  const cost = has.hasManaCost ? fromIR(has.manaCost) : null;
  const key = JSON.stringify(cost);
  let written = WRITTEN.get(ability);
  if (written === undefined) WRITTEN.set(ability, (written = new Map()));
  let found = written.get(key);
  if (found === undefined) written.set(key, (found = carriedOut(Object.freeze(writtenOut(ability, cost)) as Ability)));
  return found;
}

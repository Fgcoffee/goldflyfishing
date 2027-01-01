/**
 * The characteristics of an object at a moment in time (CR 109.3). Ported
 * from mtgfish/rules/cr200_parts_of_a_card/characteristics.py.
 *
 * Immutable: the layer system (CR 613) derives a new one at each step. Power
 * and toughness are null for a printed "*" - a signal for a characteristic-
 * defining ability (CR 208.2a), never zero.
 */

import { NON_CREATURE_SUBTYPES } from "./non_creature_subtypes";
import type { Ability, ManaCost } from "../../ir";
import { num, str } from "../ir_read";
import { CardType, Color, Supertype } from "../../kernel/enums";
import { manaValue, manaValueWithX, ZERO_COST } from "../cr100_game_concepts/mana_value";
import { EMPTY_TYPE_LINE, typeLineText, type TypeLine } from "./typeline";

export interface Characteristics {
  readonly name: string;
  readonly manaCost: ManaCost;
  /** No mana cost at all (CR 202.1b) is different from {0}. */
  readonly hasManaCost: boolean;
  readonly colors: Color;
  readonly typeLine: TypeLine;
  readonly abilities: readonly Ability[];
  readonly power: number | null;
  readonly toughness: number | null;
  /** Base P/T after a setting effect (CR 208.4b), when one applied. */
  readonly basePowerAfterSetting: number | null;
  readonly baseToughnessAfterSetting: number | null;
  readonly loyalty: number | null;
  readonly defense: number | null;
  readonly handModifier: number;
  readonly lifeModifier: number;
  readonly text: string;
  /** "Is every creature type" (Maskwood Nexus), a layer 4 effect's: no list of subtypes says it. */
  readonly everyCreatureType?: boolean;
  /** CR 712.8c: a transformed permanent keeps its front face's mana value. */
  readonly manaValueFromFront: number | null;
  /** CR 202.3e: the number chosen for {X}, of an object on the stack; no characteristic itself, but its mana value counts it. */
  readonly chosenX?: number;
}

export const EMPTY_CHARACTERISTICS: Characteristics = Object.freeze({
  name: "",
  manaCost: ZERO_COST,
  hasManaCost: false,
  colors: Color.NONE,
  typeLine: EMPTY_TYPE_LINE,
  abilities: Object.freeze([]) as readonly Ability[],
  power: null,
  toughness: null,
  basePowerAfterSetting: null,
  baseToughnessAfterSetting: null,
  loyalty: null,
  defense: null,
  handModifier: 0,
  lifeModifier: 0,
  text: "",
  manaValueFromFront: null,
});

export function characteristics(changes: Partial<Characteristics> = {}): Characteristics {
  return { ...EMPTY_CHARACTERISTICS, ...changes };
}

/** A modified copy: the layer system's only mutator. */
export function replaceCharacteristics(
  chars: Characteristics,
  changes: Partial<Characteristics>,
): Characteristics {
  return { ...chars, ...changes };
}

export function basePower(c: Characteristics): number | null {
  return c.basePowerAfterSetting ?? c.power;
}

export function baseToughness(c: Characteristics): number | null {
  return c.baseToughnessAfterSetting ?? c.toughness;
}

export function hasType(c: Characteristics, cardType: CardType): boolean {
  return (c.typeLine.types & cardType) !== 0;
}

/** CR 702.73a: changeling is every creature type, in every zone, as is what an effect says is. */
export const hasEveryCreatureType = (c: Characteristics): boolean => c.everyCreatureType === true || hasKeyword(c, "Changeling");

/** Every creature type is none of another card type's subtypes. */
export function hasSubtype(c: Characteristics, subtype: string): boolean {
  if (c.typeLine.subtypes.includes(subtype)) return true;
  return !NON_CREATURE_SUBTYPES.has(subtype) && hasEveryCreatureType(c);
}

export function hasSupertype(c: Characteristics, supertype: Supertype): boolean {
  return (c.typeLine.supertypes & supertype) !== 0;
}

export function isCreature(c: Characteristics): boolean {
  return (c.typeLine.types & CardType.CREATURE) !== 0;
}

export function isLand(c: Characteristics): boolean {
  return (c.typeLine.types & CardType.LAND) !== 0;
}

export function isLegendary(c: Characteristics): boolean {
  return (c.typeLine.supertypes & Supertype.LEGENDARY) !== 0;
}

/** CR 202.3; {X} is the number chosen for it while the object is on the stack, and 0 elsewhere (CR 202.3e). */
export function charsManaValue(c: Characteristics): number {
  return c.manaValueFromFront ?? (c.chosenX ? manaValueWithX(c.manaCost, c.chosenX) : manaValue(c.manaCost));
}

export function abilityKeyword(ability: Ability): string {
  return str(ability.keyword);
}

/** Whether it has a keyword ability, case-insensitively. */
export function hasKeyword(c: Characteristics, keyword: string): boolean {
  const needle = keyword.toLowerCase();
  return c.abilities.some((a) => abilityKeyword(a).toLowerCase() === needle);
}

/** Every ability for a keyword (protection from two qualities, ward twice). */
export function keywordAbilities(c: Characteristics, keyword: string): Ability[] {
  const needle = keyword.toLowerCase();
  return c.abilities.filter((a) => abilityKeyword(a).toLowerCase() === needle);
}

export function keywords(c: Characteristics): string[] {
  return c.abilities.map(abilityKeyword).filter((k) => k.length > 0);
}

/** Abilities of one kind; `kind` is the AbilityKind number. */
export function abilitiesOf(c: Characteristics, kind: number): Ability[] {
  return c.abilities.filter((a) => num(a.kind) === kind);
}

export function alternativeCosts(c: Characteristics): unknown[] {
  return c.abilities.map((a) => a.alternative_cost).filter((x) => x !== undefined && x !== null);
}

export function additionalCosts(c: Characteristics): unknown[] {
  return c.abilities.map((a) => a.additional_cost).filter((x) => x !== undefined && x !== null);
}

export function hasUnparsedAbilities(c: Characteristics): boolean {
  return c.abilities.some((a) => a.unparsed === true);
}

function show(value: number | null): string {
  return value === null ? "*" : String(value);
}

export function characteristicsText(c: Characteristics): string {
  const bits = [c.name || "(nameless)"];
  bits.push(typeLineText(c.typeLine));
  if (c.power !== null || c.toughness !== null) bits.push(`${show(c.power)}/${show(c.toughness)}`);
  if (c.loyalty !== null) bits.push(`[${c.loyalty}]`);
  if (c.defense !== null) bits.push(`<${c.defense}>`);
  return bits.join(" ");
}

/** A mana ability the engine can use (CR 605): read and marked as one. */
export function isUsableManaAbility(ability: Ability): boolean {
  return ability.is_mana_ability === true && ability.unparsed !== true;
}

/** An object's mana abilities with their indices in `chars.abilities`. */
export function manaAbilities(c: Characteristics): [number, Ability][] {
  const out: [number, Ability][] = [];
  c.abilities.forEach((a, i) => {
    if (isUsableManaAbility(a)) out.push([i, a]);
  });
  return out;
}

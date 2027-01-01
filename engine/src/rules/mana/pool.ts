/**
 * Mana kinds and the mana pool (CR 106, 500.5). Ported from ManaKind,
 * SpendOnlyOn and ManaPool in mtgfish/rules/cr100_game_concepts/cr106_mana.py
 * (first ported by the rules session; payment is in ./payment.ts).
 *
 * Python keyed the pool by ManaKind, a frozen dataclass compared by value. A
 * JS Map compares objects by identity, so each kind has a canonical string
 * key and the pool maps key -> {kind, count}.
 */

import type { Effect, ObjectFilter } from "../../ir";
import { Color, colorLetters } from "../../kernel/enums";

/**
 * "Spend this mana only to cast creature spells or activate abilities of
 * creatures" (CR 106.6). `key` names the restriction; `spells` and
 * `abilities` (of which sources; no fields is any ability) are what it may
 * be spent on, `purposes` other costs by name. `forbids`: "this mana can't
 * be spent to cast ...", with everything else allowed.
 */
export interface ManaRestriction {
  readonly key: string;
  readonly spells: ObjectFilter | null;
  readonly abilities: ObjectFilter | null;
  readonly purposes: readonly string[];
  readonly forbids: boolean;
}

/**
 * What a cost is being paid for, as a restriction asks about it: a spell, an
 * ability, or another cost (null: one with no name). `named` are the names
 * that fit it ("foretell", "turn face up", "equip", "{X}" for a cost with
 * an {X} in it).
 */
export interface PaymentContext {
  readonly purpose: "spell" | "ability" | "other";
  readonly named: readonly string[];
  /** Whether the spell, or the ability's source, is what the filter describes. */
  matches(filter: ObjectFilter): boolean;
}

/**
 * Whether a restriction lets its mana pay for `context` (CR 106.6). One that
 * names nothing permits nothing: an unreadable rider must not widen the
 * mana.
 */
export function restrictionPermits(restriction: ManaRestriction, context: PaymentContext | null): boolean {
  if (context === null) return restriction.forbids;
  const said = context.purpose === "spell" ? restriction.spells : context.purpose === "ability" ? restriction.abilities : null;
  const meant = context.named.some((name) => restriction.purposes.includes(name)) || (said !== null && context.matches(said));
  return meant !== restriction.forbids;
}

/** Whether a unit of this kind may be spent on `context` (CR 106.6). */
export function kindUsableFor(kind: ManaKind, context: PaymentContext | null): boolean {
  return kind.restriction === null || restrictionPermits(kind.restriction, context);
}

/** The type of one unit of mana, and what constrains its use. */
export interface ManaKind {
  /** Color.NONE is colorless mana (CR 106.1b), not generic. */
  readonly color: Color;
  readonly snow: boolean;
  readonly restriction: ManaRestriction | null;
  /** CR 702.189a: kept through the combat phase's step ends. */
  readonly untilEndOfCombat: boolean;
  /** "Until end of turn, you don't lose this mana as steps and phases end" (Birgi): kept until the turn's last step ends. */
  readonly untilEndOfTurn: boolean;
  /** "When that mana is spent to cast ..." (Path of Ancestry): what this mana does when spent (rules/dummies.ts). */
  readonly spentRider: ManaRider | null;
  /** What made it, in the words the game's cards ask about ("treasure", "artifact treasure"; `originOf`), or "convoke" and its kin, which isn't mana spent. */
  readonly from: string;
}

/** A rider on mana an ability made: its source and the dummy's words. */
export interface ManaRider {
  readonly source: number;
  readonly text: string;
  /** A "mana-spent-rider" node, which carries what it does whole (rules/mana_riders.ts). */
  readonly does?: Effect;
}

export function manaKind(color: Color, options: Partial<Omit<ManaKind, "color">> = {}): ManaKind {
  return {
    color,
    snow: options.snow ?? false,
    restriction: options.restriction ?? null,
    untilEndOfCombat: options.untilEndOfCombat ?? false,
    untilEndOfTurn: options.untilEndOfTurn ?? false,
    spentRider: options.spentRider ?? null,
    from: options.from ?? "",
  };
}

/** Canonical identity of a kind: equal kinds have equal keys. */
export function manaKindKey(kind: ManaKind): string {
  return `${kind.color}|${kind.snow ? 1 : 0}|${kind.restriction?.key ?? ""}|${kind.untilEndOfCombat ? 1 : 0}${kind.untilEndOfTurn ? "|t" : ""}${kind.spentRider ? `|r${kind.spentRider.source}:${kind.spentRider.text}` : ""}${kind.from ? `|f${kind.from}` : ""}`;
}

export function manaKindText(kind: ManaKind): string {
  let base = kind.color ? colorLetters(kind.color) : "C";
  if (kind.snow) base += "(snow)";
  if (kind.untilEndOfCombat) base += "(until end of combat)";
  if (kind.untilEndOfTurn) base += "(until end of turn)";
  if (kind.from) base += `(${kind.from})`;
  if (kind.spentRider) base += `(from #${kind.spentRider.source}, with a rider)`;
  if (kind.restriction !== null) base += `[${kind.restriction.key}]`;
  return base;
}

/** Stable, colour-canonical order, for deterministic payment and logging. */
export function compareKinds(a: ManaKind, b: ManaKind): number {
  if (a.color !== b.color) return a.color - b.color;
  if (a.snow !== b.snow) return a.snow ? 1 : -1;
  const ra = a.restriction?.key ?? "";
  const rb = b.restriction?.key ?? "";
  if (ra !== rb) return ra < rb ? -1 : 1;
  if (a.untilEndOfCombat !== b.untilEndOfCombat) return a.untilEndOfCombat ? 1 : -1;
  if (a.untilEndOfTurn !== b.untilEndOfTurn) return a.untilEndOfTurn ? 1 : -1;
  const sa = a.spentRider ? `${a.spentRider.source}:${a.spentRider.text}` : "";
  const sb = b.spentRider ? `${b.spentRider.source}:${b.spentRider.text}` : "";
  if (sa !== sb) return sa < sb ? -1 : 1;
  return 0;
}

export interface Bucket {
  kind: ManaKind;
  count: number;
}

/** Mana a player has available; empties at each step and phase end (CR 500.5). */
export interface ManaPool {
  buckets: Map<string, Bucket>;
}

export function newManaPool(): ManaPool {
  return { buckets: new Map() };
}

export function cloneManaPool(pool: ManaPool): ManaPool {
  const buckets = new Map<string, Bucket>();
  for (const [key, b] of pool.buckets) buckets.set(key, { kind: b.kind, count: b.count });
  return { buckets };
}

export function addMana(pool: ManaPool, kind: ManaKind, amount = 1): void {
  if (amount <= 0) return;
  const key = manaKindKey(kind);
  const bucket = pool.buckets.get(key);
  if (bucket) bucket.count += amount;
  else pool.buckets.set(key, { kind, count: amount });
}

export function removeMana(pool: ManaPool, kind: ManaKind, amount = 1): void {
  const key = manaKindKey(kind);
  const have = pool.buckets.get(key)?.count ?? 0;
  if (have < amount) {
    throw new RangeError(`cannot remove ${amount} ${manaKindText(kind)} from pool holding ${have}`);
  }
  if (have === amount) pool.buckets.delete(key);
  else (pool.buckets.get(key) as Bucket).count = have - amount;
}

export function manaOfKind(pool: ManaPool, kind: ManaKind): number {
  return pool.buckets.get(manaKindKey(kind))?.count ?? 0;
}

export function poolTotal(pool: ManaPool): number {
  let total = 0;
  for (const b of pool.buckets.values()) total += b.count;
  return total;
}

/** How much of the pool could be spent on `context` (restricted mana excluded). */
export function usableFor(pool: ManaPool, context: PaymentContext | null): number {
  let total = 0;
  for (const b of pool.buckets.values()) if (kindUsableFor(b.kind, context)) total += b.count;
  return total;
}

export function amountOfColor(pool: ManaPool, color: Color): number {
  let total = 0;
  for (const b of pool.buckets.values()) if (b.kind.color === color) total += b.count;
  return total;
}

/**
 * Empty the pool, returning how much was lost (CR 500.5). With
 * `keepCombatMana`, mana an effect keeps until end of combat stays; with
 * `keepTurnMana`, mana kept until end of turn stays.
 */
export function clearPool(pool: ManaPool, keepCombatMana = false, keepTurnMana = false, keepColours = 0): number {
  let lost = 0;
  for (const [key, b] of [...pool.buckets]) {
    // Upwelling (-1: all mana), Ashling (red): kept as steps and phases end.
    if (keepColours === -1 || (keepColours !== 0 && (Number(b.kind.color) & keepColours) !== 0)) continue;
    if (keepCombatMana && b.kind.untilEndOfCombat) continue;
    if (keepTurnMana && b.kind.untilEndOfTurn) continue;
    lost += b.count;
    pool.buckets.delete(key);
  }
  return lost;
}

/** Deterministically ordered contents, for logging and hashing. */
export function poolSnapshot(pool: ManaPool): [ManaKind, number][] {
  return [...pool.buckets.values()]
    .sort((x, y) => compareKinds(x.kind, y.kind))
    .map((b) => [b.kind, b.count]);
}

export function poolText(pool: ManaPool): string {
  if (pool.buckets.size === 0) return "(empty)";
  return poolSnapshot(pool)
    .map(([k, n]) => `${n}x${manaKindText(k)}`)
    .join(" ");
}

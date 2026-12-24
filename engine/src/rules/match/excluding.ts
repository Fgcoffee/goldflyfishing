/**
 * What "other" is other than. A filter's `other_than_source` says "another",
 * and on a permanent that is mostly the permanent itself. But "Target
 * creature you control gets +2/+1. Each other creature you control gets
 * +1/+1" on an instant is other than the creature it just named (CR 608.2c),
 * and "for each other creature you control" on an Aura is other than the
 * creature it's on. Whoever knows which objects those are says so here.
 */
import type { ObjectFilter, Value } from "../../ir";
import type { ObjectId } from "../../kernel/ids";
import { flag, list } from "../ir_read";

/** An ObjectFilter whose "other" has been worked out. Never in card documents. */
export type ExcludingFilter = ObjectFilter & { readonly otherThan?: readonly ObjectId[] };

/** This filter with its "other" said of these objects; the same one if it doesn't say "other". */
export function otherThan<T extends ObjectFilter | null | undefined>(spec: T, ids: readonly ObjectId[]): T {
  return spec != null && flag(spec.other_than_source) ? { ...spec, otherThan: ids } : spec;
}

/** Whether a value counts "other" objects. */
export function countsOthers(value: Value | null | undefined): boolean {
  if (value == null) return false;
  return (value.filter != null && flag(value.filter.other_than_source)) || list(value.operands).some(countsOthers);
}

/** This value with every "other" in it said of these objects. */
export function valueOtherThan(value: Value, ids: readonly ObjectId[]): Value {
  if (!countsOthers(value)) return value;
  return {
    ...value,
    ...(value.filter != null ? { filter: otherThan(value.filter, ids) } : {}),
    ...(value.operands != null ? { operands: list(value.operands).map((v) => valueOtherThan(v, ids)) as never } : {}),
  };
}

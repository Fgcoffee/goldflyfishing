/**
 * X chosen while something resolves (CR 107.3f). A spell's X, and an
 * activated ability's, is announced with it and read off the object
 * (match/values.ts). "You may pay {X}. If you do, draw X cards" chooses one as
 * it is paid; and an X handed on to a later ability, or to another player's
 * payment, is a number by then.
 */

import type { Cost } from "../../ir";
import { ValueKindValues } from "../../ir";
import { num } from "../ir_read";
import { ManaSymbolKind } from "../mana/cost";

const X = ValueKindValues.X;

/** The same IR with every X in it, {X} symbols included, made this number; itself if there is none. */
export function withX<T>(node: T, x: number): T {
  if (node === null || typeof node !== "object" || node instanceof Set || node instanceof Map) return node;
  if (Array.isArray(node)) {
    const out = node.map((each) => withX(each, x));
    return out.some((each, i) => each !== node[i]) ? (out as T) : node;
  }
  const o = node as Record<string, unknown>;
  if (o.$ === "Value" && num(o.kind as never) === X) return { $: "Value", constant: x } as T;
  if (o.$ === "ManaSymbol" && o.kind === ManaSymbolKind.VARIABLE) return { $: "ManaSymbol", kind: ManaSymbolKind.GENERIC, generic: x, text: `{${x}}` } as T;
  let changed = false;
  const out: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(o)) {
    out[key] = withX(value, x);
    changed ||= out[key] !== value;
  }
  return changed ? (out as T) : node;
}

/** Whether there is an X in it left to settle. */
export const readsX = (node: unknown): boolean => withX(node, 0) !== node;

/** An agent that says what X is when it pays {X} as something resolves. */
export interface XChooser {
  chooseX?(game: unknown, player: number, source: number, most: number): number;
}

/** The greatest X at which this player could pay the cost; -1 if not even 0. */
export function greatestPayable(cost: Cost, canPay: (cost: Cost) => boolean, cap = 1000): number {
  let x = -1;
  while (x < cap && canPay(withX(cost, x + 1))) x += 1;
  return x;
}

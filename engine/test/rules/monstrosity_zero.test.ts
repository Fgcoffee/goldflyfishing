// F93, CR 701.37a: "Monstrosity N" with N = 0 (Monstrosity X, X = 0) puts no
// +1/+1 counter, and the permanent still becomes monstrous.
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import type { Effect } from "../../src/ir";
import { counterCount } from "../../src/kernel/gameobject";
import { execute, newResolution } from "../../src/rules/cr600_spells_and_abilities/resolve";
import { ir } from "../../src/rules/ir_read";
import { RealBoard } from "./real_cards";

const monstrosity = (n: number) =>
  ({ $: "Effect", kind: ir("EffectKind.MONSTROSITY"), targets: { $: "ObjectFilter", source_only: true }, amount: { $: "Value", constant: n }, text: "monstrosity" }) as unknown as Effect;

describe("F93: monstrosity 0", () => {
  it("no counter, still monstrous; monstrosity 3 gives three", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    const bears = b.play("Grizzly Bears", 0);
    execute(newResolution(b.game, bears.id, 0), [monstrosity(0)]);
    expect([counterCount(bears, "+1/+1"), counterCount(bears, "monstrous")]).toEqual([0, 1]);
    const elves = b.play("Llanowar Elves", 0);
    execute(newResolution(b.game, elves.id, 0), [monstrosity(3)]);
    expect(counterCount(elves, "+1/+1")).toBe(3);
  });
});

// F68: a targeted CONDITIONAL ("target creature gets +2/+2; if kicked, +5/+5
// instead") makes its target "it" for its own branch and condition, but an
// earlier "it" in the same resolution comes back for what follows.
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import type { Effect } from "../../src/ir";
import { execute, newResolution } from "../../src/rules/cr600_spells_and_abilities/resolve";
import { ir } from "../../src/rules/ir_read";
import { RealBoard } from "./real_cards";

const conditional = (children: object[]): Effect =>
  ({
    $: "Effect",
    kind: ir("EffectKind.CONDITIONAL"),
    targets: { $: "ObjectFilter", types_all: ir("CardType.CREATURE") },
    is_targeted: true,
    children,
    text: "target creature ... if ...",
  }) as unknown as Effect;

describe("F68: a targeted conditional and 'it'", () => {
  it("an earlier 'it' is back after the conditional", () => {
    const b = new RealBoard();
    const earlier = b.play("Grizzly Bears", 0);
    const target = b.play("Hill Giant", 1);
    const r = newResolution(b.game, earlier.id, 0, { targets: [[target.id]], remembered: [earlier.id] });
    execute(r, [conditional([{ $: "Effect", kind: ir("EffectKind.NOTHING"), text: "nothing" }])]);
    expect(r.remembered).toEqual([earlier.id]);
  });

  it("with no earlier 'it', the target stays 'it' (as before)", () => {
    const b = new RealBoard();
    const source = b.play("Grizzly Bears", 0);
    const target = b.play("Hill Giant", 1);
    const r = newResolution(b.game, source.id, 0, { targets: [[target.id]] });
    execute(r, [conditional([{ $: "Effect", kind: ir("EffectKind.NOTHING"), text: "nothing" }])]);
    expect(r.remembered).toEqual([target.id]);
  });
});

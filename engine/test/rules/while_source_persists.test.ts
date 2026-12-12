// CR 611.2b, "for as long as this creature remains on the battlefield"
// (Sower of Temptation's shape, Duration.WHILE_SOURCE_PERSISTS): the effect
// ends when its source leaves; if the source is already gone as it resolves,
// it does nothing. Scripted: the parser doesn't read Sower's wording yet.
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import type { Effect } from "../../src/ir";
import { destroy } from "../../src/rules/cr100_game_concepts/actions";
import { execute, newResolution } from "../../src/rules/cr600_spells_and_abilities/resolve";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { ir } from "../../src/rules/ir_read";
import { RealBoard } from "./real_cards";

const gainControl = {
  $: "Effect",
  kind: ir("EffectKind.GAIN_CONTROL"),
  targets: { $: "ObjectFilter", types_all: ir("CardType.CREATURE") },
  is_targeted: true,
  duration: ir("Duration.WHILE_SOURCE_PERSISTS"),
  text: "gain control of target creature for as long as this creature remains on the battlefield",
} as unknown as Effect;

describe("WHILE_SOURCE_PERSISTS (CR 611.2b)", () => {
  it("control lasts while the source is on the battlefield, and ends when it leaves", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    const sower = b.play("Grizzly Bears", 0);
    const theirs = b.play("Llanowar Elves", 1);
    execute(newResolution(b.game, sower.id, 0, { targets: [[theirs.id]] }), [gainControl]);
    b.game.epoch += 1;
    characteristicsOf(b.game, theirs);
    expect(theirs.controller).toBe(0);
    destroy(b.game, sower);
    b.game.epoch += 1;
    characteristicsOf(b.game, theirs);
    expect(theirs.controller).toBe(1);
  });
  it("the source already gone as it resolves: nothing happens", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    const sower = b.play("Grizzly Bears", 0);
    const theirs = b.play("Llanowar Elves", 1);
    destroy(b.game, sower);
    execute(newResolution(b.game, sower.id, 0, { targets: [[theirs.id]] }), [gainControl]);
    b.game.epoch += 1;
    characteristicsOf(b.game, theirs);
    expect(theirs.controller).toBe(1);
  });
});

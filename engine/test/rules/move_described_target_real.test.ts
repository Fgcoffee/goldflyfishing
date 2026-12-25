// move-described-target on real cards (engine/test/fixtures/move_described_target_real):
// a target the noun reader now scopes (CR 115.1), "target creature that's one
// or more colors" (CR 105.2).
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import { Zone } from "../../src/kernel/enums";
import { createObject } from "../../src/kernel/game";
import { candidatesFor } from "../../src/rules/cr600_spells_and_abilities/targeting";
import { ExtraBoard, extraCard, extraDocument } from "./extra_cards";

function offered(spell: string, ...creatures: string[]): string[] {
  const b = new ExtraBoard();
  const placed = creatures.map((name) => b.play(name, 1));
  const card = createObject(b.game, extraCard(spell), 0, Zone.HAND);
  const effect = (extraDocument(spell).faces[0]!.abilities[0]!.effects ?? [])[0]!;
  const found = new Set(candidatesFor(b.game, card, effect, 0));
  return placed.filter((o) => found.has(o.id)).map((o) => b.chars(o).name);
}

describe("move-described-target: targets the noun reader scopes", () => {
  it("Reach of Shadows: a creature that's one or more colors", () => {
    expect(offered("Reach of Shadows", "Grizzly Bears", "Ornithopter")).toEqual(["Grizzly Bears"]);
  });
});

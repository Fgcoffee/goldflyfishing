// Changeling (CR 702.73a): every creature type, but no other card type's
// subtype. Universal Automaton, a real card.
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import type { ObjectFilter } from "../../src/ir";
import { matchHooks } from "../../src/kernel/hooks";
import { hasSubtype } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { RealBoard } from "./real_cards";

describe("changeling", () => {
  it("Universal Automaton is an Elf and a Goblin, not Equipment or a Forest", () => {
    const b = new RealBoard();
    const automaton = b.play("Universal Automaton", 0);
    const bears = b.play("Grizzly Bears", 0);
    const c = characteristicsOf(b.game, automaton);
    expect([hasSubtype(c, "Elf"), hasSubtype(c, "Goblin"), hasSubtype(c, "Equipment"), hasSubtype(c, "Forest")]).toEqual([true, true, false, false]);
    const elves = { $: "ObjectFilter", subtypes_any: ["Elf"] } as unknown as ObjectFilter;
    const found = matchHooks().find(b.game, elves, { source: automaton.id, controller: 0 }).map((o) => o.id);
    expect(found).toEqual([automaton.id]);
    expect(found).not.toContain(bears.id);
  });
});

// spell-cost-increase, the per-target wording (CR 601.2f: the total cost is
// worked out after the targets are chosen, CR 601.2c), on a real card:
// Blinding Flare ({R}: "This spell costs {R} more to cast for each target
// beyond the first. Any number of target creatures can't block this turn.").
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { addMana, manaKind, poolTotal } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform } from "../../src/rules/cr100_game_concepts/priority";
import { IMPLEMENTED_DUMMIES, perTargetIncreaseOf, targetTaxOf } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function cast(red: number, targets: number): [boolean, number] {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  const bears = Array.from({ length: targets }, () => b.play("Grizzly Bears", 1));
  const flare = b.hand("Blinding Flare", 0);
  addMana(player(b.game, 0).manaPool, manaKind(Color.RED), red);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === flare.id)!;
  let ok: boolean;
  try {
    ok = perform(b.game, 0, { ...act, targets: [bears.map((x) => x.id)] });
  } catch {
    ok = false;
  }
  return [ok, poolTotal(player(b.game, 0).manaPool)];
}

describe("spell-cost-increase: for each target beyond the first", () => {
  it("Blinding Flare at three targets costs {R}{R}{R}", () => {
    expect(cast(3, 3)).toEqual([true, 0]);
    expect(IMPLEMENTED_DUMMIES.has("spell-cost-increase")).toBe(true);
  });
  it("with only {R}{R}, three targets can't be paid: the cast is rewound", () => {
    expect(cast(2, 3)).toEqual([false, 2]);
  });
  it("one target costs only {R}", () => {
    expect(cast(1, 1)).toEqual([true, 0]);
  });
  it("other wordings stay unread", () => {
    expect(perTargetIncreaseOf("This spell costs {2}{R} more to cast for each target beyond the first.")).toBe("{2}{R}");
    expect(perTargetIncreaseOf("Spells your opponents cast that target this creature cost {2} more to cast.")).toBeNull();
  });
});

describe("spell-cost-increase: opponents' spells that target it (Boreal Elemental)", () => {
  function bolt(at: "elemental" | "bears", generic: number): boolean {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    const elemental = b.play("Boreal Elemental", 1);
    const bears = b.play("Grizzly Bears", 1);
    const spell = b.hand("Lightning Bolt", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
    if (generic > 0) addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), generic);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === spell.id)!;
    try {
      return perform(b.game, 0, { ...act, targets: [[(at === "elemental" ? elemental : bears).id]] });
    } catch {
      return false;
    }
  }
  it("a Bolt at Boreal Elemental costs {2}{R}; at another creature, {R}", () => {
    expect([bolt("elemental", 0), bolt("elemental", 2), bolt("bears", 0)]).toEqual([false, true, true]);
  });
  it("wordings", () => {
    expect(targetTaxOf("Spells your opponents cast that target this creature cost {2} more to cast.")).toMatchObject({ self: true, mana: "{2}" });
    expect(targetTaxOf("Spells your opponents cast that target a Merfolk you control cost {2} more to cast.")).toMatchObject({ self: false, subtype: "Merfolk" });
    expect(targetTaxOf("Spells your opponents cast that target a creature or planeswalker you control cost {2} more to cast.")).toMatchObject({ self: false, subtype: "" });
    expect(targetTaxOf("Spells your opponents cast with the chosen name cost {2} more to cast.")).toBeNull();
  });
});

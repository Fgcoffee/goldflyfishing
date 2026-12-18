// others-enter-with-additional-counters (CR 614.1c), on real cards: Renata,
// Called to the Hunt ("Each other creature you control enters with an
// additional +1/+1 counter on it."), Grumgully, the Generous ("Each other
// non-Human creature ..."), Bramblewood Paragon ("Each other Warrior
// creature ...").
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { TokenSpec } from "../../src/ir";
import { CardType } from "../../src/kernel/enums";
import { counterCount } from "../../src/kernel/gameobject";
import { createTokens } from "../../src/rules/cr100_game_concepts/tokens";
import { IMPLEMENTED_DUMMIES, othersEnteringCountersOf } from "../../src/rules/dummies";
import { RealBoard } from "./real_cards";

const creature = (subtype: string) =>
  ({ $: "TokenSpec", name: subtype, types: CardType.CREATURE, subtypes: [subtype], power: { $: "Value", constant: 1 }, toughness: { $: "Value", constant: 1 } }) as unknown as TokenSpec;

function enter(giver: string, subtype: string, controller = 0): number {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.play(giver, 0);
  const [t] = createTokens(b.game, creature(subtype), controller, 1);
  return counterCount(t!, "+1/+1");
}

describe("others-enter-with-additional-counters", () => {
  it("Renata: another creature of yours enters with a +1/+1 counter; an opponent's doesn't", () => {
    expect(enter("Renata, Called to the Hunt", "Soldier")).toBe(1);
    expect(enter("Renata, Called to the Hunt", "Soldier", 1)).toBe(0);
    expect(IMPLEMENTED_DUMMIES.has("others-enter-with-additional-counters")).toBe(true);
  });
  it("Grumgully: non-Humans only", () => {
    expect([enter("Grumgully, the Generous", "Elf"), enter("Grumgully, the Generous", "Human")]).toEqual([1, 0]);
  });
  it("Bramblewood Paragon: Warriors only", () => {
    expect([enter("Bramblewood Paragon", "Warrior"), enter("Bramblewood Paragon", "Elf")]).toEqual([1, 0]);
  });
  it("F97, CR 614.12: Renata returned by Living Death with Grizzly Bears gives it nothing", async () => {
    const { Color, Phase, Step } = await import("../../src/kernel/enums");
    const { player } = await import("../../src/kernel/game");
    const { addMana, manaKind } = await import("../../src/rules/cr100_game_concepts/mana_pool");
    const { ActionKind, PassingAgent, perform, settle } = await import("../../src/rules/cr100_game_concepts/priority");
    const { resolveTop } = await import("../../src/rules/cr600_spells_and_abilities/stack");
    const { legalActions } = await import("../../src/rules/legality");
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    b.graveyard("Renata, Called to the Hunt", 0);
    b.graveyard("Grizzly Bears", 0);
    const spell = b.hand("Living Death", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLACK), 2);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 3);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === spell.id)!;
    expect(perform(b.game, 0, act)).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    const bears = b.game.battlefield.map((id) => b.game.objects.get(id)!).find((o) => b.chars(o).name === "Grizzly Bears")!;
    expect(bears).toBeDefined();
    expect(counterCount(bears, "+1/+1")).toBe(0);
  });
  it("wordings: planeswalkers, chosen type, them; conditions and counts stay unread", () => {
    expect(othersEnteringCountersOf("Each planeswalker you control enters with an additional loyalty counter on it.")).toMatchObject({ type: CardType.PLANESWALKER, kind: "loyalty" });
    expect(othersEnteringCountersOf("Each other creature you control of the chosen type enters with an additional +1/+1 counter on it.")).toMatchObject({ chosenType: true, other: true });
    expect(othersEnteringCountersOf("Other creatures you control enter with an additional +1/+1 counter on them.")).toMatchObject({ other: true, type: CardType.CREATURE });
    expect(othersEnteringCountersOf("Each Dragon you control enters with an additional +1/+1 counter on it.")).toMatchObject({ subtype: "Dragon", type: 0 });
    expect(othersEnteringCountersOf("Other creatures you control enter with an additional +1/+1 counter on them for each opponent who lost life this turn.")).toBeNull();
    expect(othersEnteringCountersOf("As long as this creature is in your graveyard, each Human creature you control enters with an additional +1/+1 counter on it.")).toBeNull();
  });
});

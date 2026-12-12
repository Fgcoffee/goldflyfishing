// becomes-creature-until-end-of-turn (CR 205.1b, 613), on real cards:
// Mutavault ("{1}: This land becomes a 2/2 creature with all creature types
// until end of turn. It's still a land.") and Inkmoth Nexus ("... a 1/1
// Phyrexian Blinkmoth artifact creature with flying and infect ...").
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { CardType, Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { hasKeyword, hasSubtype } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { expireAtCleanup } from "../../src/rules/cr600_spells_and_abilities/durations";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { animationOf, IMPLEMENTED_DUMMIES, unbuiltPlaceholders } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function activate(b: RealBoard, land: GameObject): void {
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 1);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === land.id)!;
  expect(act).toBeDefined();
  expect(perform(b.game, 0, act)).toBe(true);
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}

describe("becomes-creature-until-end-of-turn", () => {
  it("Mutavault: a 2/2 land creature with every creature type, until the cleanup step", () => {
    const b = new RealBoard();
    const vault = b.play("Mutavault", 0);
    expect(b.chars(vault).typeLine.types).toBe(CardType.LAND);
    activate(b, vault);
    const c = b.chars(vault);
    expect(c.typeLine.types).toBe(CardType.LAND | CardType.CREATURE);
    expect([c.power, c.toughness]).toEqual([2, 2]);
    expect(hasSubtype(c, "Goblin") && hasSubtype(c, "Elf")).toBe(true);
    expireAtCleanup(b.game); // CR 514.2: "until end of turn" effects end
    b.game.epoch += 1;
    expect(b.chars(vault).typeLine.types).toBe(CardType.LAND);
    expect(IMPLEMENTED_DUMMIES.has("becomes-creature-until-end-of-turn")).toBe(true);
  });
  it("Inkmoth Nexus: a 1/1 Phyrexian Blinkmoth artifact land creature with flying and infect", () => {
    const b = new RealBoard();
    const nexus = b.play("Inkmoth Nexus", 0);
    activate(b, nexus);
    const c = b.chars(nexus);
    expect(c.typeLine.types).toBe(CardType.LAND | CardType.CREATURE | CardType.ARTIFACT);
    expect(c.typeLine.subtypes).toEqual(expect.arrayContaining(["Phyrexian", "Blinkmoth"]));
    expect([c.power, c.toughness]).toEqual([1, 1]);
    expect(hasKeyword(c, "Flying") && hasKeyword(c, "Infect")).toBe(true);
  });
  it("wordings not read stay inactive: a quoted ability, an X", () => {
    expect(animationOf('Until end of turn, this land becomes a 3/3 red and green Elemental creature with "Whenever this creature attacks, put a +1/+1 counter on it." It\'s still a land.')).toBeNull();
    expect(animationOf("This land becomes an X/X creature until end of turn. It's still a land.")).toBeNull();
    const quoted = { $: "Ability", kind: 1, effects: [{ $: "Effect", kind: 998, rule: "becomes-creature-until-end-of-turn", text: 'This land becomes a 3/3 creature with "{T}: Add {G}." until end of turn. It\'s still a land.' }] };
    expect(unbuiltPlaceholders(quoted as never)).toEqual(["becomes-creature-until-end-of-turn"]);
    expect(animationOf("Until end of turn, this land becomes a 4/4 white and blue Elemental creature with flying and vigilance. It's still a land.")).toMatchObject({ power: 4, colors: Color.WHITE | Color.BLUE, subtypes: ["Elemental"], keywords: ["Flying", "Vigilance"] });
  });
});

// Parsed vs working (ROADMAP "Parsed vs working"): an ability holding a
// placeholder the engine hasn't built is switched off for the game, as if
// the card had no such ability; a bonus placeholder is skipped instead.
// Real cards' real abilities, each with one placeholder put in (the pool's
// unbuilt placeholders today are all static keyword ones).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { faceAbilities, type Ability } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { type AbilityProvider } from "../../src/kernel/game";
import { destroy } from "../../src/rules/cr100_game_concepts/actions";
import { PassingAgent, settle } from "../../src/rules/cr100_game_concepts/priority";
import { manaOptions } from "../../src/rules/cr600_spells_and_abilities/mana_host";
import { activeAbilities, BONUS_DUMMIES, isInactive } from "../../src/rules/dummies";
import { RealBoard, realDocument } from "./real_cards";

const UNBUILT = "some-unbuilt-shape";
const placeholder = (rule: string) => ({ $: "Effect", kind: 998, rule, text: "(a placeholder)" });
/** A copy of the card's ability with the given text, one placeholder added to its effects. */
function withPlaceholder(card: string, text: string, rule = UNBUILT): Ability {
  const a = faceAbilities(realDocument(card).faces[0]!).find((x) => (x.text ?? "").includes(text))!;
  return { ...a, effects: [...(a.effects ?? []), placeholder(rule)] } as Ability;
}
/** A board whose provider gives `card` these abilities (through activeAbilities, as play.ts does). */
function boardWith(card: string, abilities: readonly Ability[]): RealBoard {
  const b = new RealBoard();
  const real = b.game.abilityProvider;
  const provider: AbilityProvider = {
    abilitiesFor: (c, face) => ((c as { name?: string } | null)?.name === card ? activeAbilities(abilities) : real.abilitiesFor(c, face)),
  };
  b.game.abilityProvider = provider;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}

describe("an ability with an unbuilt placeholder is switched off", () => {
  it("triggered: Blood Artist's death trigger doesn't fire", () => {
    const b = boardWith("Blood Artist", [withPlaceholder("Blood Artist", "Whenever")]);
    b.play("Blood Artist", 0);
    const bears = b.play("Grizzly Bears", 1);
    destroy(b.game, bears);
    settle(b.game);
    expect(b.game.stack).toHaveLength(0); // nothing triggered
  });

  it("the same trigger without the placeholder fires (control)", () => {
    const b = boardWith("Blood Artist", faceAbilities(realDocument("Blood Artist").faces[0]!));
    b.play("Blood Artist", 0);
    destroy(b.game, b.play("Grizzly Bears", 1));
    settle(b.game);
    expect(b.game.stack).toHaveLength(1); // the trigger is on the stack
  });

  it("activated: Sol Ring's mana ability can't be activated (the planner doesn't see it)", () => {
    const b = boardWith("Sol Ring", [withPlaceholder("Sol Ring", "{T}")]);
    b.play("Sol Ring", 0);
    expect(manaOptions(b.game, 0)).toEqual([]);
  });

  it("static and replacement: Leyline of the Void's replacement is never applied", () => {
    const replacement = withPlaceholder("Leyline of the Void", "If a card would be put into an opponent's graveyard");
    expect(isInactive(replacement)).toBe(true);
    const b = boardWith("Leyline of the Void", [replacement]);
    b.play("Leyline of the Void", 0);
    const bears = b.play("Grizzly Bears", 1);
    destroy(b.game, bears);
    expect(b.game.objects.get(bears.supersededBy)!.zone).toBe(Zone.GRAVEYARD); // not exiled
  });

  it("a placeholder nested in a granted ability switches its static ability off too", () => {
    const tannuk = faceAbilities(realDocument("Tannuk, Steadfast Second").faces[0]!).find((a) => (a.text ?? "").includes("haste"))!;
    const nested = JSON.parse(JSON.stringify(tannuk)) as Ability;
    (nested.effects as unknown[]).push(placeholder(UNBUILT));
    expect(isInactive(nested)).toBe(true);
    expect(isInactive(tannuk)).toBe(false);
  });

  it("bonus: a bonus placeholder is skipped and the rest runs (Sol Ring still makes {C}{C})", () => {
    const BONUS = "some-bonus-shape";
    (BONUS_DUMMIES as Set<string>).add(BONUS);
    try {
      const b = boardWith("Sol Ring", [withPlaceholder("Sol Ring", "{T}", BONUS)]);
      b.play("Sol Ring", 0);
      expect(manaOptions(b.game, 0)).toHaveLength(1);
    } finally {
      (BONUS_DUMMIES as Set<string>).delete(BONUS);
    }
  });
});

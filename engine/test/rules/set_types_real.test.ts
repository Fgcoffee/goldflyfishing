// F85, CR 205.1a: an effect that sets types replaces the card types (an
// instant or sorcery keeps that type) and the subtypes of the same kind, and
// a removed card type takes its own subtypes with it. Kenrith's
// Transformation, Frogify and Turn to Frog, with their "is a"/"becomes a"
// read as the setting effect (ADD_TYPE with rule "replaces-types", the shape
// the parser is to build); and as read today (adding), for contrast.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { Ability, Effect } from "../../src/ir";
import { CardType, Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { attach } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { settingTypes } from "../../src/rules/cr200_parts_of_a_card/typeline";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { RealBoard, REAL_ABILITIES } from "./real_cards";

const ADD_TYPE = 146;

function switched(e: Effect): Effect {
  const children = (e.children ?? []).map(switched);
  return { ...e, children, ...(e.kind === ADD_TYPE ? { rule: "replaces-types" } : {}) } as Effect;
}

/** A board whose "becomes / is a [type]" effects are the CR 205.1a setting effect. */
function board(setting: boolean): RealBoard {
  const b = new RealBoard();
  if (setting) {
    b.game.abilityProvider = {
      abilitiesFor: (card, face) =>
        REAL_ABILITIES.abilitiesFor(card, face).map((a) => ({ ...a, effects: (a.effects ?? []).map(switched) }) as Ability),
    };
  }
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}

function enchant(b: RealBoard, aura: string, host: GameObject): void {
  const a = b.play(aura, 0);
  expect(attach(b.game, a, host)).toBe(true);
  b.game.epoch += 1;
}

const typesOf = (b: RealBoard, o: GameObject) => b.chars(o).typeLine;

describe("F85, CR 205.1a: setting types", () => {
  it("Kenrith's Transformation on Ornithopter: a creature, an Elk; no longer an artifact or a Thopter", () => {
    const b = board(true);
    const thopter = b.play("Ornithopter", 1);
    enchant(b, "Kenrith's Transformation", thopter);
    const line = typesOf(b, thopter);
    expect(line.types).toBe(CardType.CREATURE);
    expect(line.subtypes).toEqual(["Elk"]);
    expect([b.chars(thopter).power, b.chars(thopter).toughness]).toEqual([3, 3]);
  });
  it("as the parser reads it now (F85 builder, CR 205.1a): an Elk creature, not an artifact", () => {
    const b = board(false);
    const thopter = b.play("Ornithopter", 1);
    enchant(b, "Kenrith's Transformation", thopter);
    const line = typesOf(b, thopter);
    expect(line.types & CardType.ARTIFACT).toBe(0);
    expect(line.subtypes).toEqual(["Elk"]);
  });
  it("Frogify on Grizzly Bears: a Frog, not a Bear Frog", () => {
    const b = board(true);
    const bears = b.play("Grizzly Bears", 1);
    enchant(b, "Frogify", bears);
    expect(typesOf(b, bears).subtypes).toEqual(["Frog"]);
    expect(typesOf(b, bears).types).toBe(CardType.CREATURE);
  });
  it("Turn to Frog: sets only the creature type; Ornithopter stays an artifact creature", () => {
    const b = board(true);
    const thopter = b.play("Ornithopter", 1);
    const spell = b.hand("Turn to Frog", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.BLUE), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 1);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === spell.id)!;
    expect(perform(b.game, 0, { ...act, targets: act.targets.map(() => [thopter.id]) })).toBe(true);
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
    const line = typesOf(b, thopter);
    expect(line.types).toBe(CardType.ARTIFACT | CardType.CREATURE);
    expect(line.subtypes).toEqual(["Frog"]);
  });
  it("the rule's corners: an instant keeps its type; land types replace land types only", () => {
    const kindred = { supertypes: 0, types: CardType.KINDRED | CardType.INSTANT, subtypes: ["Faerie"] };
    expect(settingTypes(kindred, { types: CardType.CREATURE }).types).toBe(CardType.CREATURE | CardType.INSTANT);
    const dryad = { supertypes: 0, types: CardType.LAND | CardType.CREATURE, subtypes: ["Forest", "Dryad"] };
    expect(settingTypes(dryad, { subtypes: ["Island"] }).subtypes).toEqual(["Dryad", "Island"]);
    const equipped = { supertypes: 0, types: CardType.ARTIFACT | CardType.CREATURE, subtypes: ["Equipment", "Golem"] };
    expect(settingTypes(equipped, { types: CardType.CREATURE, subtypes: ["Elk"] }).subtypes).toEqual(["Elk"]);
  });
});

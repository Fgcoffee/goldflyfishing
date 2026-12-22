// damage-to-described-recipients (CR 120.3), on real cards. The fixtures hold
// Fireball (its own wording, "divided evenly ... among any number of
// targets", stays unread) but not Earthquake, Hurricane, Char, Arc Trail or
// Shower of Sparks, so those are given here as the parser reads them: a
// sorcery body (Fireball's, {X}{R}) whose spell text is the placeholder.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { Ability } from "../../src/ir";
import type { CardDef } from "../../src/kernel/card";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, newGame, player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { newPlayer } from "../../src/rules/cr100_game_concepts/player";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { checkStateBasedActions } from "../../src/rules/cr700_additional_rules/sba";
import { activeAbilities, describedDamageOf, IMPLEMENTED_DUMMIES, isInactive, understoodWording } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, REAL_ABILITIES } from "./real_cards";

const KIND = "damage-to-described-recipients";
const STAND_INS: Record<string, string> = {
  Earthquake: "this deals X damage to each creature without flying and each player.",
  Hurricane: "this deals X damage to each creature with flying and each player.",
  Char: "this deals 4 damage to any target and 2 damage to you.",
  "Arc Trail": "this deals 2 damage to any target and 1 damage to any other target.",
  "Shower of Sparks": "this deals 1 damage to target creature and 1 damage to target player or planeswalker.",
  "Tectonic Hazard": "this deals 1 damage to each opponent and each creature they control.",
  "Chandra's Outrage": "this deals 4 damage to target creature and 2 damage to that creature's controller.",
  "Unleash Shell": "this deals 5 damage to target creature or planeswalker and 2 damage to that permanent's controller.",
  Magmaquake: "this deals X damage to each creature without flying and each planeswalker.",
};
/** As the parser leaves it: a static ability holding the DUMMY (as on Fireball's fixture). */
const placeholder = (text: string): Ability => ({ $: "Ability", kind: 3, effects: [{ $: "Effect", kind: 998, rule: KIND, text }], text }) as unknown as Ability;

function board(): Game {
  const game = newGame([newPlayer(0), newPlayer(1)], {
    abilityProvider: {
      abilitiesFor(card: unknown, face: number): readonly Ability[] {
        const name = (card as CardDef | null)?.name ?? "";
        return name in STAND_INS ? activeAbilities([placeholder(STAND_INS[name]!)]) : REAL_ABILITIES.abilitiesFor(card, face);
      },
    },
  });
  game.activePlayer = 0;
  game.phase = Phase.PRECOMBAT_MAIN;
  game.step = Step.MAIN;
  for (const p of game.players) game.agents.set(p.id, new PassingAgent());
  return game;
}
function put(game: Game, name: string, controller: number, zone: Zone = Zone.BATTLEFIELD): GameObject {
  const def = name in STAND_INS ? ({ ...realCard("Fireball"), name } as CardDef) : realCard(name);
  const obj = createObject(game, def, controller, zone);
  obj.summoningSick = false;
  game.epoch += 1;
  return obj;
}
function cast(game: Game, name: string, x: number, targets: number[][] = []): boolean {
  const card = put(game, name, 0, Zone.HAND);
  addMana(player(game, 0).manaPool, manaKind(Color.RED), 1);
  if (x) addMana(player(game, 0).manaPool, manaKind(Color.NONE), x);
  const act = legalActions(game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  if (act === undefined) return false;
  if (!perform(game, 0, { ...act, xValue: x, targets })) return false;
  settle(game);
  while (game.stack.length > 0) {
    resolveTop(game);
    settle(game);
  }
  while (checkStateBasedActions(game)); // CR 704.3
  return true;
}
const life = (game: Game, p: number) => player(game, p).life;
/** Died: it is a new object in its owner's graveyard (CR 400.7, 704.5g). */
const dead = (game: Game, obj: GameObject) => game.objects.get(obj.supersededBy)?.zone === Zone.GRAVEYARD;

describe(KIND, () => {
  it("is built, and only the wordings read count as understood", () => {
    expect(IMPLEMENTED_DUMMIES.has(KIND)).toBe(true);
    expect(understoodWording(KIND, STAND_INS.Earthquake!)).toBe(true);
    expect(understoodWording(KIND, "this deals X damage divided evenly, rounded down, among any number of targets.")).toBe(false);
    expect(describedDamageOf("this deals 4 damage to target creature and X damage to that creature's controller, where X is the number of Equipment you control.")).toBeNull();
    expect(describedDamageOf("this deals 4 damage to target creature and 2 damage to that permanent's controller.")).toBeNull();
  });

  it("Fireball's own wording stays inactive", () => {
    const g = board();
    const fireball = put(g, "Fireball", 0, Zone.HAND);
    const abilities = g.abilityProvider.abilitiesFor(fireball.card, 0) as readonly Ability[];
    expect(abilities.some((a) => JSON.stringify(a).includes(KIND))).toBe(false);
    expect(isInactive(placeholder("this deals X damage divided evenly, rounded down, among any number of targets."))).toBe(true);
  });

  it("Earthquake X=2: each creature without flying and each player, not the flyer", () => {
    const g = board();
    const bears = put(g, "Grizzly Bears", 1);
    const birds = put(g, "Birds of Paradise", 1);
    const elves = put(g, "Llanowar Elves", 0);
    const [a, b] = [life(g, 0), life(g, 1)];
    expect(cast(g, "Earthquake", 2)).toBe(true);
    expect(dead(g, bears)).toBe(true);
    expect(dead(g, elves)).toBe(true);
    expect(birds.zone).toBe(Zone.BATTLEFIELD);
    expect(birds.damage).toBe(0);
    expect([life(g, 0), life(g, 1)]).toEqual([a - 2, b - 2]);
  });

  it("Hurricane X=1: only the flyer and each player", () => {
    const g = board();
    const bears = put(g, "Grizzly Bears", 1);
    const birds = put(g, "Birds of Paradise", 1);
    const b = life(g, 1);
    expect(cast(g, "Hurricane", 1)).toBe(true);
    expect(dead(g, birds)).toBe(true);
    expect(bears.damage).toBe(0);
    expect(life(g, 1)).toBe(b - 1);
  });

  it("Magmaquake X=1: creatures without flying, players untouched", () => {
    const g = board();
    const bears = put(g, "Grizzly Bears", 1);
    const birds = put(g, "Birds of Paradise", 1);
    const b = life(g, 1);
    expect(cast(g, "Magmaquake", 1)).toBe(true);
    expect(bears.damage).toBe(1);
    expect(birds.zone).toBe(Zone.BATTLEFIELD);
    expect(life(g, 1)).toBe(b);
  });

  it("Tectonic Hazard: each opponent and each creature they control, not mine", () => {
    const g = board();
    const theirs = put(g, "Llanowar Elves", 1);
    const mine = put(g, "Grizzly Bears", 0);
    const [a, b] = [life(g, 0), life(g, 1)];
    expect(cast(g, "Tectonic Hazard", 0)).toBe(true);
    expect(dead(g, theirs)).toBe(true);
    expect(mine.damage).toBe(0);
    expect([life(g, 0), life(g, 1)]).toEqual([a, b - 1]);
  });

  it("Char: 4 to the target, 2 to me", () => {
    const g = board();
    const [a, b] = [life(g, 0), life(g, 1)];
    expect(cast(g, "Char", 0, [[playerTarget(1)]])).toBe(true);
    expect([life(g, 0), life(g, 1)]).toEqual([a - 2, b - 4]);
  });

  it("Arc Trail: 2 and 1 to two different targets; the same target twice is illegal (CR 115.3)", () => {
    const g = board();
    const bears = put(g, "Grizzly Bears", 1);
    const b = life(g, 1);
    expect(cast(g, "Arc Trail", 0, [[bears.id], [playerTarget(1)]])).toBe(true);
    expect(dead(g, bears)).toBe(true);
    expect(life(g, 1)).toBe(b - 1);
    const g2 = board();
    expect(cast(g2, "Arc Trail", 0, [[playerTarget(1)], [playerTarget(1)]])).toBe(false);
  });

  it("Shower of Sparks: 1 to the creature, 1 to the player", () => {
    const g = board();
    const elves = put(g, "Llanowar Elves", 1);
    const b = life(g, 1);
    expect(cast(g, "Shower of Sparks", 0, [[elves.id], [playerTarget(1)]])).toBe(true);
    expect(dead(g, elves)).toBe(true);
    expect(life(g, 1)).toBe(b - 1);
  });

  it("Chandra's Outrage: 4 to the creature, 2 to its controller, none to me", () => {
    const g = board();
    const bears = put(g, "Grizzly Bears", 1);
    const [a, b] = [life(g, 0), life(g, 1)];
    expect(cast(g, "Chandra's Outrage", 0, [[bears.id]])).toBe(true);
    expect(dead(g, bears)).toBe(true);
    expect([life(g, 0), life(g, 1)]).toEqual([a, b - 2]);
  });

  it("Unleash Shell on my own creature: its controller is me", () => {
    const g = board();
    const elves = put(g, "Llanowar Elves", 0);
    const [a, b] = [life(g, 0), life(g, 1)];
    expect(cast(g, "Unleash Shell", 0, [[elves.id]])).toBe(true);
    expect(dead(g, elves)).toBe(true);
    expect([life(g, 0), life(g, 1)]).toEqual([a - 2, b]);
  });
});

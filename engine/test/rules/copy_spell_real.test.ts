// copy-spell (CR 707.10, 707.10c, 603.7a-b). No card of these wordings is in
// schema/fixtures, so Twincast's card carries the placeholder as the parser
// writes it (a whole-text DUMMY): "When you next cast an instant or sorcery
// spell this turn, copy that spell. ..." (Galvanic Iteration, Doublecast)
// and "Copy target instant or sorcery spell twice. ..." (Echo Mage), against
// real Lightning Bolts. An unread wording stays switched off.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { Ability } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, newGame, player, type Game } from "../../src/kernel/game";
import { ObjectKind, type GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { newPlayer } from "../../src/rules/cr100_game_concepts/player";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { activeAbilities, copySpellOf, IMPLEMENTED_DUMMIES, unbuiltPlaceholders } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, REAL_ABILITIES } from "./real_cards";

const placeholder = (text: string): Ability => ({ $: "Ability", kind: 3, effects: [{ $: "Effect", kind: 998, rule: "copy-spell", text }], text }) as unknown as Ability;

/** Twincast ({U}{U}, instant) with the placeholder as its spell ability. */
function board(text: string): Game {
  const stand = placeholder(text);
  const game = newGame([newPlayer(0), newPlayer(1)], {
    abilityProvider: {
      abilitiesFor: (card: unknown, face: number) =>
        (card as { name?: string } | null)?.name === "Twincast" ? activeAbilities([stand]) : REAL_ABILITIES.abilitiesFor(card, face),
    },
  });
  game.activePlayer = 0;
  game.phase = Phase.PRECOMBAT_MAIN;
  game.step = Step.MAIN;
  for (const p of game.players) game.agents.set(p.id, new PassingAgent());
  return game;
}
const inHand = (game: Game, name: string): GameObject => {
  const obj = createObject(game, realCard(name), 0, Zone.HAND);
  game.epoch += 1;
  return obj;
};
function cast(game: Game, card: GameObject, colour: Color, n: number, targets: number[][]): void {
  addMana(player(game, 0).manaPool, manaKind(colour), n);
  const act = legalActions(game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(act).toBeDefined();
  expect(perform(game, 0, { ...act, targets })).toBe(true);
  settle(game);
}
function resolveAll(game: Game): void {
  settle(game);
  while (game.stack.length > 0) {
    resolveTop(game);
    settle(game);
  }
}
const GALVANIC = "When you next cast an instant or sorcery spell this turn, copy that spell. You may choose new targets for the copy.";

describe("copy-spell", () => {
  it("Galvanic Iteration: the next instant is copied once; the one after isn't (CR 603.7b)", () => {
    const game = board(GALVANIC);
    cast(game, inHand(game, "Twincast"), Color.BLUE, 2, []);
    resolveAll(game);
    expect(game.delayedTriggers).toHaveLength(1);
    cast(game, inHand(game, "Lightning Bolt"), Color.RED, 1, [[playerTarget(1)]]);
    resolveAll(game);
    expect(player(game, 1).life).toBe(40 - 6);
    cast(game, inHand(game, "Lightning Bolt"), Color.RED, 1, [[playerTarget(1)]]);
    resolveAll(game);
    expect(player(game, 1).life).toBe(40 - 9);
    expect(IMPLEMENTED_DUMMIES.has("copy-spell")).toBe(true);
  });

  it("Galvanic Iteration: only this turn", () => {
    const game = board(GALVANIC);
    cast(game, inHand(game, "Twincast"), Color.BLUE, 2, []);
    resolveAll(game);
    game.turn += 1;
    cast(game, inHand(game, "Lightning Bolt"), Color.RED, 1, [[playerTarget(1)]]);
    resolveAll(game);
    expect(player(game, 1).life).toBe(40 - 3);
  });

  it("Echo Mage: two copies of the targeted Lightning Bolt (CR 707.10)", () => {
    const game = board("Copy target instant or sorcery spell twice. You may choose new targets for the copies.");
    const bolt = inHand(game, "Lightning Bolt");
    cast(game, bolt, Color.RED, 1, [[playerTarget(1)]]);
    const boltOnStack = game.objects.get(game.stack[game.stack.length - 1]!)!;
    cast(game, inHand(game, "Twincast"), Color.BLUE, 2, [[boltOnStack.id]]);
    resolveAll(game);
    expect(player(game, 1).life).toBe(40 - 9);
  });

  it("Myojin of Cryptic Dreams: three copies of a creature spell, each a token as it resolves (CR 707.10f, 608.3f)", () => {
    const game = board("Copy target permanent spell you control three times.");
    cast(game, inHand(game, "Grizzly Bears"), Color.GREEN, 2, []);
    const bears = game.stack[game.stack.length - 1]!;
    cast(game, inHand(game, "Twincast"), Color.BLUE, 2, [[bears]]);
    resolveAll(game);
    const onField = game.battlefield.map((id) => game.objects.get(id)!).filter((o) => (o.card as { name?: string } | null)?.name === "Grizzly Bears");
    expect(onField).toHaveLength(4);
    expect(onField.filter((o) => o.kind === ObjectKind.TOKEN)).toHaveLength(3);
  });

  it("reads only the wordings it handles; the rest stay switched off", () => {
    expect(copySpellOf("When you next cast an instant or sorcery spell with mana value 4 or less this turn, copy that spell. You may choose new targets for the copy.")).toEqual({ next: true, count: 1, manaValueMax: 4 });
    expect(copySpellOf("Copy target permanent spell you control three times.")?.count).toBe(3);
    for (const text of [
      "Copy target instant or sorcery spell, except that the copy is red. You may choose new targets for the copy.",
      "When you next cast an instant or sorcery spell this turn, copy that spell X times. You may choose new targets for the copies.",
      "Copy target creature spell you control, except it isn't legendary if the spell is legendary.",
    ]) {
      expect(copySpellOf(text)).toBeNull();
      expect(unbuiltPlaceholders(placeholder(text))).toEqual(["copy-spell"]);
    }
  });
});

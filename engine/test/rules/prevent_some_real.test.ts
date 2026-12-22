// prevent-damage-if-would-be-dealt (CR 615.1a, 615.6; CR 616.1 for the order
// against a doubling), on real cards: Urza's Armor, Gisela, Temple Altisaur,
// Sphere of Law, Rem Karolus, Orbs of Warding, Plated Pegasus. Thunderstaff
// ("As long as ...") and Callous Giant ("3 or less") stay unread.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step } from "../../src/kernel/enums";
import type { GameEvent } from "../../src/kernel/events";
import { player, type Game } from "../../src/kernel/game";
import { playerTarget, type PlayerId } from "../../src/kernel/ids";
import { dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { ReplacementKind, type ReplacementEffect } from "../../src/rules/cr600_spells_and_abilities/replacement";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES, isInactive } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { addRealDocuments, realDocument, RealBoard } from "./real_cards";
import { faceAbilities } from "../../src/ir";

addRealDocuments(Object.values(import.meta.glob("./fixtures_damage/*.json", { eager: true, import: "default" }) as Record<string, CardDocument>));

function board(): RealBoard {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
function bolt(b: RealBoard, target: number): void {
  const card = b.hand("Lightning Bolt", 0);
  addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(perform(b.game, 0, { ...act, targets: [[target]] })).toBe(true);
  resolveAll(b);
}
const lifeOf = (b: RealBoard, p: number): number => player(b.game, p).life;

/** CR 616.1: the affected player picks which replacement applies first. */
class Orders extends PassingAgent {
  constructor(private readonly first: number) {
    super();
  }
  orderReplacements(_g: Game, _p: PlayerId, _e: GameEvent, candidates: ReplacementEffect[]): ReplacementEffect | null {
    return candidates.find((c) => c.kind === this.first) ?? null;
  }
}

describe("prevent-damage-if-would-be-dealt", () => {
  it("Urza's Armor: Bolt at me costs 2 life, not 3", () => {
    const b = board();
    b.play("Urza's Armor", 0);
    const life = lifeOf(b, 0);
    bolt(b, playerTarget(0));
    expect(lifeOf(b, 0)).toBe(life - 2);
    expect(IMPLEMENTED_DUMMIES.has("prevent-damage-if-would-be-dealt")).toBe(true);
  });

  it("Gisela: half the damage to me or my permanents is prevented, rounded up", () => {
    const b = board();
    b.play("Gisela, Blade of Goldnight", 0);
    const bears = b.play("Grizzly Bears", 0);
    const life = lifeOf(b, 0);
    bolt(b, playerTarget(0));
    expect(lifeOf(b, 0)).toBe(life - 1); // 3: 2 prevented
    bolt(b, bears.id);
    expect(bears.damage).toBe(1);
  });

  it("Gisela against Gisela: the affected player orders the halving and the doubling (CR 616.1)", () => {
    for (const [first, lost] of [[ReplacementKind.MODIFY_DAMAGE, 3], [ReplacementKind.PREVENT_DAMAGE, 2]] as const) {
      const b = board();
      b.game.agents.set(0, new Orders(first));
      b.play("Gisela, Blade of Goldnight", 0);
      b.play("Gisela, Blade of Goldnight", 1);
      const life = lifeOf(b, 0);
      // My Bolt at me: the opponent's Gisela doubles it (I'm their opponent), mine halves it.
      bolt(b, playerTarget(0));
      // Doubled first: 6, 3 prevented, 3 dealt. Halved first: 2 prevented, 1 doubled to 2.
      expect(lifeOf(b, 0)).toBe(life - lost);
    }
  });

  it("Temple Altisaur: another Dinosaur takes 1 of the Bolt; the Altisaur itself all 3", () => {
    const b = board();
    const temple = b.play("Temple Altisaur", 0);
    const maw = b.play("Colossal Dreadmaw", 0);
    bolt(b, maw.id);
    expect(maw.damage).toBe(1);
    bolt(b, temple.id);
    expect(temple.damage).toBe(3);
  });

  it("Sphere of Law: a red source's damage to me is 2 less; a colourless one's isn't", () => {
    const b = board();
    b.play("Sphere of Law", 0);
    const life = lifeOf(b, 0);
    bolt(b, playerTarget(0));
    expect(lifeOf(b, 0)).toBe(life - 1);
    const armor = b.play("Urza's Armor", 1); // a colourless source
    dealDamage(b.game, 0, 3, { source: armor.id, sourceController: 1 });
    expect(lifeOf(b, 0)).toBe(life - 4);
  });

  it("Rem Karolus: a spell's damage to me or another permanent of mine is prevented, not to Rem", () => {
    const b = board();
    const rem = b.play("Rem Karolus, Stalwart Slayer", 0);
    const bears = b.play("Grizzly Bears", 0);
    const life = lifeOf(b, 0);
    bolt(b, playerTarget(0));
    bolt(b, bears.id);
    expect([lifeOf(b, 0), bears.damage]).toEqual([life, 0]);
    bolt(b, rem.id);
    expect(rem.damage).toBe(3);
    // A creature's damage isn't a spell's.
    const goblin = b.play("Raging Goblin", 1);
    dealDamage(b.game, 0, 1, { source: goblin.id, sourceController: 1, combat: true });
    expect(lifeOf(b, 0)).toBe(life - 1);
  });

  it("Orbs of Warding: a creature's damage to me is 1 less; a spell's isn't", () => {
    const b = board();
    b.play("Orbs of Warding", 0);
    const goblin = b.play("Raging Goblin", 1);
    const life = lifeOf(b, 0);
    dealDamage(b.game, 0, 1, { source: goblin.id, sourceController: 1, combat: true });
    expect(lifeOf(b, 0)).toBe(life);
    bolt(b, playerTarget(0));
    expect(lifeOf(b, 0)).toBe(life - 3);
  });

  it("Plated Pegasus: each spell's damage to anything is 1 less", () => {
    const b = board();
    b.play("Plated Pegasus", 1);
    const bears = b.play("Grizzly Bears", 0);
    const life = lifeOf(b, 1);
    bolt(b, bears.id);
    bolt(b, playerTarget(1));
    expect([bears.damage, lifeOf(b, 1)]).toEqual([2, life - 2]);
  });

  it("Thunderstaff's \"As long as ...\" and Callous Giant's \"3 or less\" stay switched off", () => {
    for (const name of ["Thunderstaff", "Callous Giant"]) {
      const face = realDocument(name).faces[0]!;
      const ability = faceAbilities(face).find((a) => /prevent/i.test(String(a.text ?? "")))!;
      expect(isInactive(ability)).toBe(true);
    }
  });
});

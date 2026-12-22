// damage-redirect (CR 614.9 redirection; CR 616.1 order against a
// prevention), on real cards: Pariah, Pariah's Shield, Palisade Giant,
// Protector of the Crown. Treacherous Link (to a player) and Veteran
// Bodyguard ("As long as ... untapped") stay unread.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { CardDocument } from "../../src/ir";
import { faceAbilities } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import type { GameEvent } from "../../src/kernel/events";
import { player, type Game } from "../../src/kernel/game";
import { playerTarget, type PlayerId } from "../../src/kernel/ids";
import { attach, dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { ReplacementKind, type ReplacementEffect } from "../../src/rules/cr600_spells_and_abilities/replacement";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES, isInactive } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { addRealDocuments, realDocument, RealBoard } from "./real_cards";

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

describe("damage-redirect", () => {
  it("Pariah: Bolt at me is dealt to the enchanted creature instead", () => {
    const b = board();
    const maw = b.play("Colossal Dreadmaw", 0);
    attach(b.game, b.play("Pariah", 0), maw);
    b.game.epoch += 1;
    const life = lifeOf(b, 0);
    bolt(b, playerTarget(0));
    expect([lifeOf(b, 0), maw.damage]).toEqual([life, 3]);
    expect(IMPLEMENTED_DUMMIES.has("damage-redirect")).toBe(true);
  });

  it("Pariah whose creature has left the battlefield does nothing (CR 614.9)", () => {
    const b = board();
    const maw = b.play("Colossal Dreadmaw", 0);
    attach(b.game, b.play("Pariah", 0), maw);
    moveObject(b.game, maw, Zone.GRAVEYARD); // before the SBA puts Pariah into the graveyard
    b.game.epoch += 1;
    const life = lifeOf(b, 0);
    dealDamage(b.game, 0, 3, { source: b.play("Raging Goblin", 1).id, sourceController: 1 });
    expect(lifeOf(b, 0)).toBe(life - 3);
  });

  it("Pariah's Shield: the damage goes to the equipped creature", () => {
    const b = board();
    const maw = b.play("Colossal Dreadmaw", 0);
    attach(b.game, b.play("Pariah's Shield", 0), maw);
    b.game.epoch += 1;
    const life = lifeOf(b, 0);
    bolt(b, playerTarget(0));
    expect([lifeOf(b, 0), maw.damage]).toEqual([life, 3]);
  });

  it("Palisade Giant: damage to me or my other permanents is dealt to it; its own stays", () => {
    const b = board();
    const giant = b.play("Palisade Giant", 0);
    const bears = b.play("Grizzly Bears", 0);
    const life = lifeOf(b, 0);
    bolt(b, bears.id);
    expect([bears.damage, giant.damage]).toEqual([0, 3]);
    bolt(b, playerTarget(0));
    expect([lifeOf(b, 0), giant.damage]).toEqual([life, 6]);
  });

  it("Protector of the Crown: an attacker's combat damage to me is dealt to it", () => {
    const b = board();
    const protector = b.play("Protector of the Crown", 0);
    const goblin = b.play("Raging Goblin", 1);
    const life = lifeOf(b, 0);
    dealDamage(b.game, 0, 1, { source: goblin.id, sourceController: 1, combat: true });
    expect([lifeOf(b, 0), protector.damage]).toEqual([life, 1]);
  });

  it("Pariah and Urza's Armor: I choose the order (CR 616.1)", () => {
    // Redirected first: the damage is no longer dealt to me, so the Armor doesn't apply: 3.
    // Prevented first: 2 left, then redirected: 2.
    for (const [first, dealt] of [[ReplacementKind.REDIRECT_DAMAGE, 3], [ReplacementKind.PREVENT_DAMAGE, 2]] as const) {
      const b = board();
      b.game.agents.set(0, new Orders(first));
      b.play("Urza's Armor", 0);
      const maw = b.play("Colossal Dreadmaw", 0);
      attach(b.game, b.play("Pariah", 0), maw);
      b.game.epoch += 1;
      const life = lifeOf(b, 0);
      bolt(b, playerTarget(0));
      expect([lifeOf(b, 0), maw.damage]).toEqual([life, dealt]);
    }
  });

  it("Treacherous Link and Veteran Bodyguard stay switched off", () => {
    for (const name of ["Treacherous Link", "Veteran Bodyguard"]) {
      const face = realDocument(name).faces[0]!;
      const ability = faceAbilities(face).find((a) => /instead/i.test(String(a.text ?? "")))!;
      expect(isInactive(ability)).toBe(true);
    }
  });
});

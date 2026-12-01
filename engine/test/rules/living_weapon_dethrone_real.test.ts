// keyword-living-weapon and keyword-dethrone (rules/dummies.ts), on real
// cards: Nettlecyst (CR 702.92a) and Treasonous Ogre (CR 702.105a).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player } from "../../src/kernel/game";
import { counterCount } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, RealBoard } from "./real_cards";

function resolveAll(b: RealBoard): void {
  settle(b.game);
  for (let i = 0; i < 20 && b.game.stack.length > 0; i += 1) {
    resolveTop(b.game);
    settle(b.game);
  }
}

describe("living weapon: Nettlecyst", () => {
  it("enters with a Phyrexian Germ token, the Equipment attached to it", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    const cyst = b.hand("Nettlecyst", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 3);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === cyst.id)!;
    expect(perform(b.game, 0, act)).toBe(true);
    resolveAll(b);
    const objs = b.game.battlefield.map((id) => b.game.objects.get(id)!);
    const germ = objs.find((o) => (o.card as { name?: string }).name === "Phyrexian Germ");
    const equipment = objs.find((o) => (o.card as { name?: string }).name === "Nettlecyst")!;
    expect(germ).toBeDefined();
    expect(equipment.attachedTo).toBe(germ!.id);
    expect(germ!.zone).toBe(Zone.BATTLEFIELD); // a 1/1 with Nettlecyst (one artifact), so it lives
  });
});

describe("regression: living weapon and dethrone aren't graveyard activations", () => {
  it("Nettlecyst and Treasonous Ogre in the graveyard offer no ability", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 9);
    const ids = ["Nettlecyst", "Treasonous Ogre"].map((n) => createObject(b.game, realCard(n), 0, Zone.GRAVEYARD).id);
    expect(legalActions(b.game, 0).filter((a) => a.kind === ActionKind.ACTIVATE_ABILITY && ids.includes(a.source))).toEqual([]);
  });
});

describe("dethrone: Treasonous Ogre", () => {
  function attack(lives: [number, number]): number {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    b.game.players[0]!.life = lives[0];
    b.game.players[1]!.life = lives[1];
    const ogre = b.play("Treasonous Ogre", 0);
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[ogre.id, 1]]) }));
    b.game.agents.set(1, new PassingAgent());
    declareAttackers(b.game);
    resolveAll(b);
    return counterCount(ogre, "+1/+1");
  }
  it("attacking the player tied for most life: a +1/+1 counter", () => expect(attack([40, 40])).toBe(1));
  it("attacking a player with less life than another: none", () => expect(attack([40, 30])).toBe(0));
  it("both are built", () => expect(IMPLEMENTED_DUMMIES.has("keyword-living-weapon") && IMPLEMENTED_DUMMIES.has("keyword-dethrone")).toBe(true));
});

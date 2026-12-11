// Static rules the engine reads where they apply (rules/dummies.ts
// hasPlaceholder), on real cards: max-one-blocker (Hungering Hydra, CR
// 509.1b), self-exile-instead-of-graveyard (Luminous Phantom, 614.1a),
// cast-only-during-declare-attackers (Tears of Rage, 307.5) and
// can-be-your-commander (Daretti, Scrap Savant: deck construction, 903.3).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { destroy } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, RealBoard, REAL_ABILITIES } from "./real_cards";

function now(game: Game, o: GameObject): GameObject {
  while (o.supersededBy && game.objects.has(o.supersededBy)) o = game.objects.get(o.supersededBy)!;
  return o;
}

describe("max-one-blocker: Hungering Hydra", () => {
  it("two blockers declared: only one stays", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    const hydra = b.play("Hungering Hydra", 0);
    const blockers = [b.play("Grizzly Bears", 1), b.play("Grizzly Bears", 1)];
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[hydra.id, 1]]) }));
    b.game.agents.set(1, Object.assign(new PassingAgent(), { declareBlockers: () => new Map(blockers.map((x) => [x.id, [hydra.id]])) }));
    declareAttackers(b.game);
    b.game.step = Step.DECLARE_BLOCKERS;
    declareBlockers(b.game);
    expect((b.game.combat as { blockers: Map<number, number[]> }).blockers.get(hydra.id)).toHaveLength(1);
  });
});

describe("self-exile-instead-of-graveyard: Luminous Phantom", () => {
  it("destroyed, it is exiled instead", () => {
    const b = new RealBoard();
    const phantom = createObject(b.game, realCard("Lunarch Veteran // Luminous Phantom"), 0, Zone.BATTLEFIELD);
    phantom.faceIndex = 1; // the back face (cast with disturb)
    b.game.epoch += 1;
    destroy(b.game, phantom);
    expect(now(b.game, phantom).zone).toBe(Zone.EXILE);
  });
  it("the front face (no such text) goes to the graveyard", () => {
    const b = new RealBoard();
    const veteran = b.play("Lunarch Veteran // Luminous Phantom", 0);
    destroy(b.game, veteran);
    expect(now(b.game, veteran).zone).toBe(Zone.GRAVEYARD);
  });
});

describe("cast-only-during-declare-attackers: Tears of Rage", () => {
  it("not in the main phase; in the declare attackers step, yes", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.play("Grizzly Bears", 0);
    const tears = b.hand("Tears of Rage", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 2); // {2}{R}{R}
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 2);
    const casts = () => legalActions(b.game, 0).filter((a) => a.kind === ActionKind.CAST_SPELL && a.source === tears.id);
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    expect(casts()).toHaveLength(0);
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    expect(casts().length).toBeGreaterThan(0);
  });
});

describe("can-be-your-commander: Daretti, Scrap Savant", () => {
  it("deck construction only: in a game the ability is active and does nothing", () => {
    expect(REAL_ABILITIES.abilitiesFor(realCard("Daretti, Scrap Savant"), 0).some((a) => (a.text ?? "").includes("can be your commander"))).toBe(true);
    expect(["max-one-blocker", "self-exile-instead-of-graveyard", "cast-only-during-declare-attackers", "can-be-your-commander"].every((k) => IMPLEMENTED_DUMMIES.has(k))).toBe(true);
  });
});

describe("attack-only-if-defender-controls: Dandân", () => {
  it("can't attack while no opponent controls an Island; can once one does", async () => {
    const { canAttack } = await import("../../src/rules/cr500_turn_structure/combat");
    const b = new RealBoard();
    b.game.activePlayer = 0;
    const dandan = b.play("Dandân", 0);
    b.play("Island", 0); // mine doesn't count
    expect(canAttack(b.game, dandan)).toBe(false);
    b.play("Island", 1);
    expect(canAttack(b.game, dandan)).toBe(true);
    expect(IMPLEMENTED_DUMMIES.has("attack-only-if-defender-controls")).toBe(true);
  });
  it("per defending player (CR 508.1c): of three players, only the one with an Island", () => {
    for (const [target, attacks] of [[1, false], [2, true]] as const) {
      const b = new RealBoard(3);
      b.game.activePlayer = 0;
      b.game.phase = Phase.COMBAT;
      b.game.step = Step.DECLARE_ATTACKERS;
      const dandan = b.play("Dandân", 0);
      b.play("Island", 2);
      b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[dandan.id, target]]) }));
      declareAttackers(b.game);
      expect((b.game.combat as { attacking: Map<number, number> }).attacking.has(dandan.id)).toBe(attacks);
    }
  });
});

describe("must-be-blocked-if-able: The Foretold Soldier", () => {
  it("no blocks declared: a creature able to block it must", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    const soldier = b.play("The Foretold Soldier", 0);
    const bears = b.play("Grizzly Bears", 1);
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[soldier.id, 1]]) }));
    b.game.agents.set(1, Object.assign(new PassingAgent(), { declareBlockers: () => new Map() }));
    declareAttackers(b.game);
    b.game.step = Step.DECLARE_BLOCKERS;
    declareBlockers(b.game);
    expect((b.game.combat as { blockers: Map<number, number[]> }).blockers.get(soldier.id)).toEqual([bears.id]);
    expect(IMPLEMENTED_DUMMIES.has("must-be-blocked-if-able")).toBe(true);
  });
});

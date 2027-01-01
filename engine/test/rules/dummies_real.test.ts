// Dummy abilities the engine now carries out (rules/dummies.ts), on real
// cards (schema/fixtures): the parser's DUMMY effects by `rule`.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import { DEFAULT_TURN_OPTIONS, turnBasedActions } from "../../src/rules/cr500_turn_structure/turn";
import { beginGameOnBattlefield, IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { Zone } from "../../src/kernel/enums";
import { realCard, RealBoard } from "./real_cards";
import type { Ability } from "../../src/ir";
import { createObject } from "../../src/kernel/game";
import { draw } from "../../src/rules/cr100_game_concepts/actions";
import { activationManaCost } from "../../src/rules/cr600_spells_and_abilities/activation_costs";
import { costText } from "../../src/rules/mana/cost";

function untapStepOf(b: RealBoard, active: number): void {
  b.game.activePlayer = active;
  b.game.phase = Phase.BEGINNING;
  b.game.step = Step.UNTAP;
  turnBasedActions(b.game, Step.UNTAP, DEFAULT_TURN_OPTIONS);
}

describe("untap-during-others-untap-step (CR 502.3)", () => {
  it("Seedborn Muse: its controller's permanents untap in another player's untap step", () => {
    const b = new RealBoard();
    b.play("Seedborn Muse", 0);
    const forest = b.play("Forest", 0);
    const bears = b.play("Grizzly Bears", 0);
    const theirs = b.play("Forest", 1);
    forest.tapped = bears.tapped = theirs.tapped = true;
    untapStepOf(b, 1);
    expect([forest.tapped, bears.tapped, theirs.tapped]).toEqual([false, false, false]);
  });

  it("without it, nothing of player 0's untaps in player 1's untap step", () => {
    const b = new RealBoard();
    const forest = b.play("Forest", 0);
    forest.tapped = true;
    untapStepOf(b, 1);
    expect(forest.tapped).toBe(true);
  });

  it("Unwinding Clock untaps artifacts only", () => {
    const b = new RealBoard();
    b.play("Unwinding Clock", 0);
    const ring = b.play("Sol Ring", 0);
    const bears = b.play("Grizzly Bears", 0);
    ring.tapped = bears.tapped = true;
    untapStepOf(b, 1);
    expect([ring.tapped, bears.tapped]).toEqual([false, true]);
  });

  it("F67: Unwinding Clock untaps Mana Vault in another player's untap step (it only doesn't untap in its controller's)", () => {
    const b = new RealBoard();
    b.play("Unwinding Clock", 0);
    const vault = b.play("Mana Vault", 0);
    vault.tapped = true;
    untapStepOf(b, 1);
    expect(vault.tapped).toBe(false);
  });

  it("is listed as implemented", () => {
    expect(IMPLEMENTED_DUMMIES.has("untap-during-others-untap-step")).toBe(true);
  });
});

describe("activation-cost-change (CR 601.2f): the channel lands", () => {
  const channel = (b: RealBoard, card: ReturnType<RealBoard["hand"]>) =>
    legalActions(b.game, 0).filter((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === card.id);
  function setUp(legendary: boolean): [RealBoard, ReturnType<RealBoard["hand"]>] {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    b.play("Grizzly Bears", 1);
    b.play("Sol Ring", 1); // a target: an opponent's artifact
    if (legendary) b.play("Kenrith, the Returned King", 0);
    const boseiju = b.hand("Boseiju, Who Endures");
    addMana(player(b.game, 0).manaPool, manaKind(Color.GREEN), 1);
    return [b, boseiju];
  }
  it("Boseiju's channel ({1}{G}) costs {G} with a legendary creature", () => {
    const [b, boseiju] = setUp(true);
    expect(channel(b, boseiju).length).toBeGreaterThan(0);
  });
  it("and isn't affordable with one mana without one", () => {
    const [b, boseiju] = setUp(false);
    expect(channel(b, boseiju)).toHaveLength(0);
  });
});

describe("activation-cost-change, conditional (F73)", () => {
  const costOf = (b: RealBoard, obj: ReturnType<RealBoard["play"]>) => {
    const ability = (b.chars(obj).abilities as readonly Ability[]).find((a) => JSON.stringify(a).includes("activation-cost-change"))!;
    return costText(activationManaCost(b.game, obj, ability));
  };
  it("Esquire of the King: {4}{W}, and {2}{W} with a legendary creature", () => {
    const b = new RealBoard();
    const esquire = b.play("Esquire of the King", 0);
    expect(costOf(b, esquire)).toBe("{4}{W}");
    b.play("Kenrith, the Returned King", 0);
    expect(costOf(b, esquire)).toBe("{2}{W}");
  });
  it("Kami of Jealous Thirst: {4}{B} less, the {B} included, after three draws", () => {
    const b = new RealBoard();
    const kami = b.play("Kami of Jealous Thirst", 0);
    for (let i = 0; i < 3; i += 1) createObject(b.game, realCard("Forest"), 0, Zone.LIBRARY);
    expect(costOf(b, kami)).toBe("{4}{B}");
    draw(b.game, 0, 3);
    expect(costOf(b, kami)).toBe("");
  });
});

describe("begin-game-on-battlefield (CR 103.6): the Leylines", () => {
  it("Leyline of the Void in the opening hand begins the game on the battlefield; other cards stay", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    const leyline = b.hand("Leyline of the Void", 1);
    const bears = b.hand("Grizzly Bears", 1);
    beginGameOnBattlefield(b.game);
    const now = b.game.objects.get(leyline.supersededBy || leyline.id)!;
    expect(now.zone).toBe(Zone.BATTLEFIELD);
    expect(now.controller).toBe(1);
    expect(bears.zone).toBe(Zone.HAND);
  });
  it("F66: Gemstone Caverns exiling a Leyline (the last card): the Leyline doesn't also begin on the battlefield", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.game.turnOrder = [0, 1];
    b.hand("Gemstone Caverns", 1); // player 1 isn't starting: luck counter, exile a card
    const leyline = b.hand("Leyline of the Void", 1);
    beginGameOnBattlefield(b.game);
    const names = b.game.battlefield.map((id) => (b.game.objects.get(id)!.card as { name: string }).name);
    expect(names).toEqual(["Gemstone Caverns"]);
    expect(b.game.objects.get(leyline.supersededBy)!.zone).toBe(Zone.EXILE);
  });

  it("an agent may decline it", () => {
    const b = new RealBoard();
    b.game.agents.set(0, { chooseOptional: () => false } as never);
    const leyline = b.hand("Leyline of the Void", 0);
    beginGameOnBattlefield(b.game);
    expect(leyline.zone).toBe(Zone.HAND);
  });
});

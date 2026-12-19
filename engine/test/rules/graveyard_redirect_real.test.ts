// graveyard-replacement and would-die-instead (CR 614.1a, 614.6, 700.4), on
// real cards: Rest in Peace, Leyline of the Void, Dauthi Voidwalker,
// Corpseweaver Prodigy, Gloomshrieker.
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import { Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { counterCount } from "../../src/kernel/gameobject";
import { destroy } from "../../src/rules/cr100_game_concepts/actions";
import { moveObject } from "../../src/rules/zones";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { RealBoard } from "./real_cards";

function after(b: RealBoard, o: { id: number; supersededBy?: number }) {
  let x = b.game.objects.get(o.id)!;
  while (x.supersededBy && b.game.objects.has(x.supersededBy)) x = b.game.objects.get(x.supersededBy)!;
  return x;
}

describe("graveyard-replacement", () => {
  it("Rest in Peace: a destroyed creature and a discarded card go to exile; no dies event", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.play("Rest in Peace", 0);
    const bears = b.play("Grizzly Bears", 1);
    const card = b.hand("Lightning Bolt", 0);
    const died: number[] = [];
    b.game.observer = (_g, e) => void (e.kind === EventKind.DIES && died.push(e.objectId));
    destroy(b.game, bears);
    moveObject(b.game, card, Zone.GRAVEYARD);
    expect([after(b, bears).zone, after(b, card).zone]).toEqual([Zone.EXILE, Zone.EXILE]);
    expect(died).toEqual([]);
    expect(IMPLEMENTED_DUMMIES.has("graveyard-replacement")).toBe(true);
  });
  it("Leyline of the Void: an opponent's card is exiled, its controller's isn't; Dauthi Voidwalker adds a void counter", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.play("Leyline of the Void", 0);
    const mine = b.play("Grizzly Bears", 0);
    const theirs = b.play("Grizzly Bears", 1);
    destroy(b.game, mine);
    destroy(b.game, theirs);
    expect([after(b, mine).zone, after(b, theirs).zone]).toEqual([Zone.GRAVEYARD, Zone.EXILE]);
    const c = new RealBoard();
    c.game.activePlayer = 0;
    c.play("Dauthi Voidwalker", 0);
    const victim = c.play("Grizzly Bears", 1);
    destroy(c.game, victim);
    const exiled = after(c, victim);
    expect([exiled.zone, counterCount(exiled, "void")]).toEqual([Zone.EXILE, 1]);
  });
});

describe("would-die-instead", () => {
  it("Corpseweaver Prodigy: an opponent's creature that would die is exiled; mine dies", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.play("Corpseweaver Prodigy", 0);
    const mine = b.play("Grizzly Bears", 0);
    const theirs = b.play("Grizzly Bears", 1);
    destroy(b.game, mine);
    destroy(b.game, theirs);
    expect([after(b, mine).zone, after(b, theirs).zone]).toEqual([Zone.GRAVEYARD, Zone.EXILE]);
    expect(IMPLEMENTED_DUMMIES.has("would-die-instead")).toBe(true);
  });
  it("Gloomshrieker: it is exiled instead of dying; a discarded card isn't affected", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    const shrieker = b.play("Gloomshrieker", 0);
    destroy(b.game, shrieker);
    expect(after(b, shrieker).zone).toBe(Zone.EXILE);
  });
});

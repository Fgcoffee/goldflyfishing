/** Real cards, played: how many turns you've begun, who and what was dealt damage this turn, and "exile it instead" of leaving. */
import { describe, expect, test } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { ActionKind } from "../../src/rules/cr100_game_concepts/priority";
import { DEFAULT_TURN_OPTIONS, takeTurn } from "../../src/rules/cr500_turn_structure/turn";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { activate, cast, enter, life, mainPhase, mana, names, onBoard } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import cards from "./asked_of_the_turn_cards.json";

addRealDocuments(cards as never);

/** Whether this card in player 0's hand can be cast now, with all the mana it could want. */
function castable(b: RealBoard, name: string): boolean {
  const card = b.hand(name, 0);
  mana(b);
  b.game.priorityPlayer = 0;
  return legalActions(b.game, 0).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
}
const token = (b: RealBoard, name: string): number => names(b, b.game.battlefield).filter((n) => n.startsWith(name)).length;

describe("your first, second, or third turn of the game", () => {
  test("Starting Town enters untapped on your third turn, tapped on your fourth and on theirs", () => {
    const b = mainPhase();
    const you = player(b.game, 0);
    you.turnsBegun = 3;
    expect(enter(b, "Starting Town").tapped).toBe(false);
    you.turnsBegun = 4;
    expect(enter(b, "Starting Town").tapped).toBe(true);
    you.turnsBegun = 1;
    b.game.activePlayer = 1;
    expect(enter(b, "Starting Town").tapped).toBe(true);
  });
  test("Serra Avenger can't be cast until your fourth", () => {
    const b = mainPhase();
    player(b.game, 0).turnsBegun = 3;
    expect(castable(b, "Serra Avenger")).toBe(false);
    player(b.game, 0).turnsBegun = 4;
    expect(castable(b, "Serra Avenger")).toBe(true);
  });
  test("each player's own turns are counted", () => {
    const b = mainPhase();
    takeTurn(b.game, DEFAULT_TURN_OPTIONS);
    takeTurn(b.game, DEFAULT_TURN_OPTIONS);
    b.game.activePlayer = 1;
    takeTurn(b.game, DEFAULT_TURN_OPTIONS);
    expect(b.game.players.map((p) => p.turnsBegun)).toEqual([2, 1]);
  });
});

describe("your opponents control N or more", () => {
  test("Turbulent Fen counts every opponent's lands together", () => {
    for (const [each, tapped] of [[4, false], [3, true]] as const) {
      const b = mainPhase(3);
      for (const pid of [1, 2]) for (let i = 0; i < each; i += 1) b.play("Mountain", pid);
      for (let i = 0; i < 3; i += 1) b.play("Mountain", 0);
      expect(enter(b, "Turbulent Fen").tapped).toBe(tapped);
    }
  });
  test("Feast of Blood needs two Vampires", () => {
    const b = mainPhase();
    b.play("Grizzly Bears", 1);
    b.play("Bloodghast", 0);
    expect(castable(b, "Feast of Blood")).toBe(false);
    b.play("Bloodghast", 0);
    expect(castable(b, "Feast of Blood")).toBe(true);
  });
});

describe("dealt damage this turn", () => {
  test("Spinerock Knoll: 7 or more to one opponent, all of this turn's damage together", () => {
    const b = mainPhase(3);
    const knoll = enter(b, "Spinerock Knoll");
    const can = (): boolean => {
      knoll.tapped = false;
      mana(b);
      b.game.priorityPlayer = 0;
      return legalActions(b.game, 0).some((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === knoll.id);
    };
    const hidden = b.game.exile.length;
    expect(hidden).toBe(1);
    dealDamage(b.game, 1, 6, { sourceController: 0 });
    dealDamage(b.game, 2, 6, { sourceController: 0 });
    dealDamage(b.game, b.play("Hill Giant", 1), 3, { sourceController: 0 }); // its creature, not the player
    if (can()) activate(b, knoll);
    expect(b.game.exile).toHaveLength(hidden);
    dealDamage(b.game, 1, 1, { sourceController: 0, combat: true });
    knoll.tapped = false;
    expect(can() && activate(b, knoll)).toBe(true);
    expect(b.game.exile).toHaveLength(0);
  });
  test("Mirrodin Avenged destroys only a creature that was dealt damage", () => {
    const b = mainPhase();
    const [hurt, whole] = [b.play("Hill Giant", 1), b.play("Grizzly Bears", 1)];
    dealDamage(b.game, hurt, 1, { sourceController: 0 });
    cast(b, "Mirrodin Avenged", { targets: [[whole.id]] });
    expect(onBoard(b, "Grizzly Bears")).toBeDefined();
    cast(b, "Mirrodin Avenged", { targets: [[hurt.id]] });
    expect(onBoard(b, "Hill Giant")).toBeUndefined();
  });
  test("Sold Out asks it of the creature it exiled", () => {
    for (const hurt of [true, false]) {
      const b = mainPhase();
      const giant = b.play("Hill Giant", 1);
      if (hurt) dealDamage(b.game, giant, 1, { sourceController: 0 });
      cast(b, "Sold Out", { targets: [[giant.id]] });
      expect(onBoard(b, "Hill Giant")).toBeUndefined();
      expect(token(b, "Clue")).toBe(hurt ? 1 : 0);
    }
  });
  test("Grisly Sigil: noncombat damage only", () => {
    for (const [combat, gained] of [[false, 3], [true, 1]] as const) {
      const b = mainPhase();
      const giant = b.play("Hill Giant", 1);
      dealDamage(b.game, giant, 1, { sourceController: 0, combat });
      cast(b, "Grisly Sigil", { targets: [[giant.id]] });
      expect(life(b)[0]).toBe(40 + gained);
    }
  });
  test("Boarded Window is exiled once you've been dealt 4", () => {
    for (const [amount, stays] of [[3, true], [4, false]] as const) {
      const b = mainPhase();
      b.play("Boarded Window", 0);
      takeTurnWith(b, () => dealDamage(b.game, 0, amount, { sourceController: 1 }));
      expect(onBoard(b, "Boarded Window") !== undefined).toBe(stays);
    }
  });
});

/** A whole turn of player 0's, with this happening as its first main phase begins. */
function takeTurnWith(b: RealBoard, then: () => void): void {
  const { observer } = b.game;
  let done = false;
  b.game.observer = (game, e) => {
    observer?.(game, e);
    if (!done && b.game.phase === Phase.PRECOMBAT_MAIN && b.game.step === Step.MAIN) {
      done = true;
      then();
    }
  };
  takeTurn(b.game, DEFAULT_TURN_OPTIONS);
  b.game.observer = observer;
}

describe("if it would leave the battlefield, exile it instead (CR 614.1a)", () => {
  const reanimated = (b: RealBoard, name: string): GameObject => {
    const bears = b.graveyard("Grizzly Bears", 0);
    expect(activate(b, b.play(name, 0), { targets: [[bears.id]] })).toBe(true);
    return onBoard(b, "Grizzly Bears")!;
  };
  for (const name of ["Whip of Erebos", "Geth, Thane of Contracts"]) {
    test(`${name}: returned to hand, or dying, it's exiled`, () => {
      for (const zone of [Zone.HAND, Zone.GRAVEYARD]) {
        const b = mainPhase();
        const bears = reanimated(b, name);
        expect(moveObject(b.game, bears, zone).zone).toBe(Zone.EXILE);
      }
    });
  }
  test("back on the battlefield, it's a new object that dies as any other", () => {
    const b = mainPhase();
    const exiled = moveObject(b.game, reanimated(b, "Whip of Erebos"), Zone.GRAVEYARD);
    const again = moveObject(b.game, exiled, Zone.BATTLEFIELD);
    expect(moveObject(b.game, again, Zone.GRAVEYARD).zone).toBe(Zone.GRAVEYARD);
  });
  test("Realmbreaker takes a land card the target opponent has in their graveyard", () => {
    const b = mainPhase(3);
    b.graveyard("Turbulent Fen", 2);
    const mine = b.graveyard("Starting Town", 0);
    expect(activate(b, b.play("Realmbreaker, the Invasion Tree", 0), { targets: [[-3]] })).toBe(true); // player 2
    const fen = onBoard(b, "Turbulent Fen")!;
    expect(fen).toMatchObject({ tapped: true, controller: 0, owner: 2 });
    expect(b.game.objects.get(mine.id)!.zone).toBe(Zone.GRAVEYARD);
    expect(moveObject(b.game, fen, Zone.GRAVEYARD).zone).toBe(Zone.EXILE);
  });
});

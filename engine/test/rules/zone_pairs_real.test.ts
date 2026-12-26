/** One count over two places: "each land you control and each land card in your graveyard". */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { cast, enter, mainPhase, size } from "./play_util";
import { addRealDocuments } from "./real_cards";
import { invalidateAllCharacteristics } from "../../src/kernel/game";
import CARDS from "./zone_pairs_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

describe("what you control and what is in your graveyard, counted together", () => {
  it("Multani: your lands, a land you've stolen and your graveyard's lands; nobody else's", () => {
    const b = mainPhase();
    const multani = b.play("Multani, Yavimaya's Avatar");
    expect(size(b, multani)).toEqual([0, 0]);
    b.play("Forest");
    b.play("Forest", 1);
    b.graveyard("Mountain");
    b.graveyard("Mountain", 1);
    b.graveyard("Grizzly Bears");
    expect(size(b, multani)).toEqual([2, 2]);
    const stolen = b.play("Island", 1);
    stolen.controller = stolen.baseController = 0;
    invalidateAllCharacteristics(b.game);
    expect(size(b, multani)).toEqual([3, 3]);
  });

  it("Moon-Vigil Adherents: creatures and creature cards", () => {
    const b = mainPhase();
    const adherents = b.play("Moon-Vigil Adherents");
    b.graveyard("Grizzly Bears");
    b.graveyard("Forest");
    expect(size(b, adherents)).toEqual([2, 2]); // itself and the Bears
  });

  it("Ambitious Dragonborn: the greatest power counts a creature you've stolen (you don't own it)", () => {
    const b = mainPhase();
    const stolen = b.play("Craw Wurm", 1);
    stolen.controller = stolen.baseController = 0;
    invalidateAllCharacteristics(b.game);
    b.graveyard("Grizzly Bears");
    const dragonborn = enter(b, "Ambitious Dragonborn");
    expect(size(b, dragonborn)).toEqual([6, 6]);
  });
});

describe("Surrak, Elusive Hunter", () => {
  it("a creature you control becomes the target of an opponent's spell: draw a card", () => {
    const b = mainPhase();
    b.play("Surrak, Elusive Hunter");
    const bears = b.play("Grizzly Bears");
    const before = b.game.players[0]!.hand.length;
    b.game.activePlayer = 1;
    cast(b, "Giant Growth", { pid: 1, targets: [[bears.id]] });
    expect(b.game.players[0]!.hand.length - before).toBe(1);
  });
});

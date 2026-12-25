// "Put it into its owner's library third from the top" on real cards
// (engine/test/fixtures/nth_from_the_top_real; put-into-library-nth-from-top):
// N - 1 cards above it, or the bottom of a library with fewer than N cards (CR 401.7).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject } from "../../src/kernel/game";
import { PassingAgent, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { destroy, exile } from "../../src/rules/cr100_game_concepts/actions";
import { execute, newResolution } from "../../src/rules/cr600_spells_and_abilities/resolve";
import { ExtraBoard, extraCard, extraDocument } from "./extra_cards";

function board(): ExtraBoard {
  const b = new ExtraBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}
function resolveAll(b: ExtraBoard): void {
  settle(b.game);
  for (let i = 0; i < 20 && b.game.stack.length > 0; i += 1) {
    resolveTop(b.game);
    settle(b.game);
  }
}
function library(b: ExtraBoard, p: number, cards: number): void {
  for (let i = 0; i < cards; i += 1) createObject(b.game, extraCard("Forest"), p, Zone.LIBRARY);
}
function libraryNames(b: ExtraBoard, p: number): string[] {
  return b.game.players[p]!.library.map((id) => b.chars(b.game.objects.get(id)!).name);
}
function oust(b: ExtraBoard, target: number): void {
  const spell = createObject(b.game, extraCard("Oust"), 0, Zone.STACK);
  const effects = extraDocument("Oust").faces[0]!.abilities[0]!.effects ?? [];
  execute(newResolution(b.game, spell.id, 0, { targets: [[target]] }), effects);
}

describe("put-into-library-nth-from-top (CR 401.7)", () => {
  it("God-Eternal Oketra: when it dies, or is exiled from the battlefield, it goes third from the top", () => {
    for (const leave of [destroy, exile]) {
      const b = board();
      library(b, 0, 5);
      const oketra = b.play("God-Eternal Oketra", 0);
      leave(b.game, oketra);
      resolveAll(b);
      const names = libraryNames(b, 0);
      expect(names.length).toBe(6);
      expect(names[2]).toBe("God-Eternal Oketra");
    }
  });

  it("Oust: its owner's library second from the top, and its controller gains 3 life", () => {
    const b = board();
    library(b, 1, 4);
    const bears = b.play("Grizzly Bears", 1);
    const life = b.game.players[1]!.life;
    oust(b, bears.id);
    expect(libraryNames(b, 1)[1]).toBe("Grizzly Bears");
    expect(libraryNames(b, 1).length).toBe(5);
    expect(b.game.players[1]!.life).toBe(life + 3);
  });

  it("a library with fewer cards than that gets it on the bottom", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 1);
    oust(b, bears.id);
    expect(libraryNames(b, 1)).toEqual(["Grizzly Bears"]);
  });
});

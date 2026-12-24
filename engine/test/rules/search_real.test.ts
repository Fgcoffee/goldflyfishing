/**
 * Searching a library: the player searching finds the card (CR 701.23a).
 * The engine took the first match from the top (F149).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { addRealDocuments, RealBoard } from "./real_cards";
import DOCS from "./search_cards.json";

addRealDocuments(DOCS as unknown as CardDocument[]);

/** Cast `name` with this library, top first, and what the player says they find (by name). */
function search(name: string, library: string[], find?: string[]): { b: RealBoard; offered: string[][]; most: number[] } {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  player(b.game, 0).library.length = 0;
  for (const card of [...library].reverse()) moveObject(b.game, b.hand(card, 0), Zone.LIBRARY, { toTop: true });
  const nameOf = (o: GameObject): string => characteristicsOf(b.game, o).name;
  const offered: string[][] = [];
  const most: number[] = [];
  setAgent(b.game, 0, {
    ...(find === undefined
      ? {}
      : {
          chooseObjects: (_g: unknown, _p: unknown, _e: unknown, from: GameObject[], count: number) => {
            offered.push(from.map(nameOf));
            most.push(count);
            return find.map((n) => from.find((o) => nameOf(o) === n)).filter((o) => o !== undefined);
          },
        }),
  });
  for (const c of [Color.GREEN, Color.BLACK]) addMana(player(b.game, 0).manaPool, manaKind(c), 5);
  const card = b.hand(name, 0);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(perform(b.game, 0, act)).toBe(true);
  resolveTop(b.game);
  return { b, offered, most };
}
const names = (b: RealBoard, ids: readonly number[]): string[] => ids.map((id) => characteristicsOf(b.game, b.game.objects.get(id)!).name);

describe("searching a library (CR 701.23)", () => {
  const library = ["Hill Giant", "Forest", "Shock", "Island", "Mountain"];

  it("Demonic Tutor finds the card the player names, and must find one (CR 701.23d)", () => {
    for (const [find, got] of [[["Shock"], "Shock"], [[], "Hill Giant"], [undefined, "Hill Giant"]] as [string[] | undefined, string][]) {
      const { b, offered } = search("Demonic Tutor", library, find);
      expect(names(b, player(b.game, 0).hand)).toEqual([got]);
      expect(player(b.game, 0).library).toHaveLength(4);
      if (find !== undefined) expect(offered).toEqual([library]);
    }
  });

  it("Rampant Growth offers the basic lands, and may find none (CR 701.23b)", () => {
    for (const find of [["Island"], []]) {
      const { b, offered, most } = search("Rampant Growth", library, find);
      expect(offered).toEqual([["Forest", "Island", "Mountain"]]);
      expect(most).toEqual([1]);
      expect(names(b, b.game.battlefield)).toEqual(find);
    }
  });

  it("Cultivate: the first one named goes onto the battlefield, the other to hand", () => {
    const { b } = search("Cultivate", library, ["Mountain", "Forest"]);
    expect(names(b, b.game.battlefield)).toEqual(["Mountain"]);
    expect(names(b, player(b.game, 0).hand)).toEqual(["Forest"]);
  });
});

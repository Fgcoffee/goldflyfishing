/**
 * Cards going back into a library (F151): in the order the player says (CR
 * 401.4, 701.22a, 701.25a), as many as they say for "up to", and explore's
 * card into the graveyard if they like (CR 701.44a).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { addRealDocuments, RealBoard } from "./real_cards";
import DOCS from "./library_order_cards.json";

addRealDocuments(DOCS as unknown as CardDocument[]);

const nameOf = (b: RealBoard, o: GameObject | number): string =>
  characteristicsOf(b.game, typeof o === "number" ? b.game.objects.get(o)! : o).name;

/** Cast `card` with this library (top first), `hand` and answers; what is where afterwards. */
function cast(card: string, library: string[], agent: Record<string, unknown> = {}, options: { hand?: string[]; whose?: number } = {}) {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  const whose = options.whose ?? 0;
  for (const name of [...library].reverse()) moveObject(b.game, b.hand(name, whose), Zone.LIBRARY, { toTop: true });
  for (const name of options.hand ?? []) b.hand(name, 0);
  setAgent(b.game, 0, agent);
  for (const c of [Color.GREEN, Color.BLACK, Color.BLUE]) addMana(player(b.game, 0).manaPool, manaKind(c), 5);
  const spell = b.hand(card, 0);
  expect(perform(b.game, 0, legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === spell.id)!)).toBe(true);
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
  const names = (ids: readonly number[]): string[] => ids.map((id) => nameOf(b, id));
  const p = player(b.game, whose);
  return { b, library: names(p.library), hand: names(player(b.game, 0).hand).sort(), graveyard: names(p.graveyard), battlefield: names(b.game.battlefield).sort() };
}
const lastFirst = (_g: unknown, _p: unknown, cards: GameObject[]): GameObject[] => [...cards].reverse();
const four = ["Hill Giant", "Shock", "Forest", "Island"];

describe("cards put back in any order", () => {
  it("Omen: the three looked at, in the order said, and the first is drawn", () => {
    const said = cast("Omen", four, { chooseLibraryOrder: lastFirst, chooseOptional: () => false });
    expect([said.hand, said.library]).toEqual([["Forest"], ["Shock", "Hill Giant", "Island"]]);
    const unsaid = cast("Omen", four, { chooseOptional: () => false });
    expect([unsaid.hand, unsaid.library]).toEqual([["Hill Giant"], ["Shock", "Forest", "Island"]]);
  });

  it("Brainstorm: two cards from hand, the player's order", () => {
    for (const order of [["Mountain", "Hill Giant"], ["Hill Giant", "Mountain"]]) {
      const r = cast(
        "Brainstorm",
        four,
        {
          chooseObjects: (g: RealBoard["game"], _p: unknown, _e: unknown, from: GameObject[]) => from.filter((o) => order.includes(characteristicsOf(g, o).name)),
          chooseLibraryOrder: (g: RealBoard["game"], _p: unknown, cards: GameObject[]) => order.map((n) => cards.find((o) => characteristicsOf(g, o).name === n)!),
        },
        { hand: ["Mountain"] },
      );
      expect(r.library).toEqual([...order, "Island"]);
      expect(r.hand).toEqual(["Forest", "Shock"]);
    }
  });

  it("Cruel Fate: you arrange the cards of the library you looked at (they stay their owner's)", () => {
    const r = cast(
      "Cruel Fate",
      [...four, "Mountain", "Grizzly Bears"],
      { chooseTargets: () => [[playerTarget(1)]], chooseObjects: (_g: unknown, _p: unknown, _e: unknown, from: GameObject[]) => [from[0]!], chooseLibraryOrder: lastFirst },
      { whose: 1 },
    );
    expect(r.graveyard).toEqual(["Hill Giant"]);
    expect(r.library).toEqual(["Mountain", "Island", "Forest", "Shock", "Grizzly Bears"]);
  });
});

describe("scry and surveil", () => {
  it("Preordain: kept cards go back in the order named, the rest to the bottom (CR 701.22a)", () => {
    const swapped = cast("Preordain", four, { chooseTopOfLibrary: lastFirst });
    expect([swapped.hand, swapped.library]).toEqual([["Shock"], ["Hill Giant", "Forest", "Island"]]);
    const neither = cast("Preordain", four, { chooseTopOfLibrary: () => [], chooseLibraryOrder: lastFirst });
    expect([neither.hand, neither.library]).toEqual([["Forest"], ["Island", "Shock", "Hill Giant"]]);
  });

  it("Notion Rain: surveil's rejects go to the graveyard (CR 701.25a)", () => {
    const r = cast("Notion Rain", four, { chooseTopOfLibrary: (_g: unknown, _p: unknown, cards: GameObject[]) => cards.slice(1) });
    expect(r.graveyard).toContain("Hill Giant");
    expect(r.hand).toEqual(["Forest", "Shock"]);
  });
});

describe("explore (CR 701.44a)", () => {
  const explore = (library: string[], agent = {}) => {
    const r = cast("Merfolk Branchwalker", library, agent);
    const walker = r.b.game.objects.get(r.b.game.battlefield.at(-1)!)!;
    return { ...r, counters: walker.counters.get("+1/+1") ?? 0 };
  };

  it("a land goes to hand; another card stays or goes to the graveyard, with a counter", () => {
    expect(explore(["Forest", "Island"])).toMatchObject({ hand: ["Forest"], library: ["Island"], counters: 0 });
    expect(explore(["Shock", "Island"], { chooseTopOfLibrary: () => [] })).toMatchObject({ graveyard: ["Shock"], library: ["Island"], counters: 1 });
    expect(explore(["Shock", "Island"], { chooseTopOfLibrary: lastFirst })).toMatchObject({ graveyard: [], library: ["Shock", "Island"], counters: 1 });
  });

  it("with no library, it still gets the counter", () => {
    expect(explore([])).toMatchObject({ counters: 1 });
  });
});

it("Collected Company: up to two means one or none too", () => {
  const library = ["Grizzly Bears", "Merfolk Branchwalker", "Shock", "Forest"];
  for (const n of [0, 1, 2]) {
    const r = cast("Collected Company", library, { chooseObjects: (_g: unknown, _p: unknown, _e: unknown, from: GameObject[]) => from.slice(0, n) });
    expect(r.battlefield).toHaveLength(n);
  }
  expect(cast("Collected Company", library).battlefield).toHaveLength(2);
});

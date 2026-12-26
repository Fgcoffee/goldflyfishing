/** Keywords given at the card's own mana cost, and the special actions from the hand: suspend, foretell, plot (CR 702.62, 702.143, 702.170). */
import { describe, expect, test } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { poolTotal } from "../../src/rules/cr100_game_concepts/mana_pool";
import { type Action, ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { chosenAlternativeCost } from "../../src/rules/cr600_spells_and_abilities/total_cost";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { legalActions } from "../../src/rules/legality";
import cards from "./own_mana_cost_cards.json";
import { aim, enter, fire, life, mainPhase, mana, onBoard, resolveAll } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";

addRealDocuments(cards as never);

const actions = (b: RealBoard, card: GameObject, kind: number): Action[] => {
  mana(b);
  b.game.priorityPlayer = 0;
  return legalActions(b.game, 0).filter((a) => a.kind === kind && a.source === card.id);
};
const nameOf = (b: RealBoard, card: GameObject, a: Action): string => {
  const cost = chosenAlternativeCost(b.game, card, a) as { keyword?: string } | null;
  return cost === null ? "" : (cost.keyword ?? "?").toLowerCase();
};
const paying = (b: RealBoard, card: GameObject): string[] => [...new Set(actions(b, card, ActionKind.CAST_SPELL).map((a) => nameOf(b, card, a)))].sort();
const poolOf = (b: RealBoard): number => poolTotal(player(b.game, 0).manaPool);
/** Do it, and how much mana it took. */
function spend(b: RealBoard, a: Action | undefined, targets: number[][] = [], x = 0): number {
  if (a === undefined) throw new Error("no such action");
  const before = poolOf(b);
  aim(b, targets);
  if (!perform(b.game, 0, { ...a, targets, xValue: x })) throw new Error("not done");
  return before - poolOf(b);
}
const newest = (b: RealBoard, name: string): GameObject =>
  [...b.game.objects.values()].filter((o) => b.chars(o).name === name).sort((x, y) => y.id - x.id)[0]!;
/** The card just exiled: a foretold one is face down, so it has no name to find it by. */
const lastExiled = (b: RealBoard): GameObject => [...b.game.objects.values()].filter((o) => o.zone === Zone.EXILE).sort((x, y) => y.id - x.id)[0]!;
function upkeep(b: RealBoard, targets: number[][] = []): void {
  b.game.turn += 2;
  b.game.phase = Phase.BEGINNING;
  b.game.step = Step.UPKEEP;
  aim(b, targets);
  fire(b, EventKind.UPKEEP, { player: 0 });
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
}

describe("a keyword whose cost is equal to its mana cost", () => {
  test("Snapcaster Mage: flashback for {R}, then exile", () => {
    const b = mainPhase();
    const bolt = b.graveyard("Lightning Bolt");
    expect(paying(b, bolt)).toEqual([]);
    enter(b, "Snapcaster Mage", [[bolt.id]]);
    expect(paying(b, bolt)).toEqual(["flashback"]);
    expect(spend(b, actions(b, bolt, ActionKind.CAST_SPELL)[0], [[playerTarget(1)]])).toBe(1);
    resolveAll(b);
    expect(life(b)[1]).toBe(37);
    expect(newest(b, "Lightning Bolt").zone).toBe(Zone.EXILE);
  });
  test("Underworld Breach: escape needs three other cards, and a land hasn't it", () => {
    for (const others of [2, 3]) {
      const b = mainPhase();
      for (let i = 0; i < others; i += 1) b.graveyard("Mountain");
      const bolt = b.graveyard("Lightning Bolt");
      const land = others === 2 ? null : b.graveyard("Mishra's Factory");
      enter(b, "Underworld Breach");
      expect(paying(b, bolt)).toEqual(others === 3 ? ["escape"] : []);
      if (land !== null) expect(paying(b, land)).toEqual([]);
    }
  });
  test("Varolz: scavenge puts its power in counters on a creature", () => {
    const b = mainPhase();
    enter(b, "Varolz, the Scar-Striped");
    const bears = b.play("Grizzly Bears", 0);
    const angel = b.graveyard("Serra Angel");
    expect(spend(b, actions(b, angel, ActionKind.ACTIVATE_ABILITY)[0], [[bears.id]])).toBe(5);
    resolveAll(b);
    expect(b.chars(bears).power).toBe(6);
    expect(newest(b, "Serra Angel").zone).toBe(Zone.EXILE);
  });
  test("Hatchery Sliver: replicate for the sliver's own cost", () => {
    const b = mainPhase();
    enter(b, "Hatchery Sliver");
    const sliver = b.hand("Metallic Sliver");
    const twice = actions(b, sliver, ActionKind.CAST_SPELL).find((a) => a.additionalCosts.length === 2);
    expect(spend(b, twice)).toBe(3);
    resolveAll(b);
    const named = b.game.battlefield.filter((id) => b.chars(b.game.objects.get(id)!).name.startsWith("Metallic Sliver"));
    expect(named.length).toBe(3);
  });
});

describe("suspend (CR 702.62)", () => {
  test("Ancestral Vision: exiled for {U} with four time counters, cast when the last is gone", () => {
    const b = mainPhase();
    const vision = b.hand("Ancestral Vision");
    expect(paying(b, vision)).toEqual([]); // no mana cost (CR 118.6)
    expect(spend(b, actions(b, vision, ActionKind.SPECIAL)[0])).toBe(1);
    const exiled = newest(b, "Ancestral Vision");
    expect(exiled.zone).toBe(Zone.EXILE);
    expect(exiled.counters.get("time")).toBe(4);
    for (let i = 0; i < 3; i += 1) upkeep(b);
    expect(newest(b, "Ancestral Vision").counters.get("time")).toBe(1);
    const before = player(b.game, 0).hand.length;
    upkeep(b, [[playerTarget(0)]]);
    expect(player(b.game, 0).hand.length).toBe(before + 3);
  });
  test("only when it could be cast (CR 702.62c)", () => {
    const b = mainPhase();
    const vision = b.hand("Ancestral Vision");
    const bolt = b.hand("Rift Bolt");
    b.game.activePlayer = 1;
    expect(actions(b, vision, ActionKind.SPECIAL)).toEqual([]);
    expect(actions(b, bolt, ActionKind.SPECIAL)).toEqual([]);
  });
  test("a creature has haste only if it was cast that way", () => {
    const b = mainPhase();
    const beast = b.hand("Durkwood Baloth");
    spend(b, actions(b, beast, ActionKind.SPECIAL)[0]);
    for (let i = 0; i < 5; i += 1) upkeep(b);
    expect(hasKeyword(b.chars(onBoard(b, "Durkwood Baloth")!), "haste")).toBe(true);
    const c = mainPhase();
    spend(c, actions(c, c.hand("Durkwood Baloth"), ActionKind.CAST_SPELL)[0]);
    resolveAll(c);
    expect(hasKeyword(c.chars(onBoard(c, "Durkwood Baloth")!), "haste")).toBe(false);
  });
  test("Suspend X (Aeon Chronicler): X counters for {X}{3}{U}, X not 0", () => {
    const b = mainPhase();
    const chronicler = b.hand("Aeon Chronicler");
    const ways = actions(b, chronicler, ActionKind.SPECIAL);
    expect(ways.length).toBeGreaterThan(0);
    expect(spend(b, ways[0], [], 3)).toBe(7);
    expect(newest(b, "Aeon Chronicler").counters.get("time")).toBe(3);
    const c = mainPhase();
    const none = c.hand("Aeon Chronicler");
    const way = actions(c, none, ActionKind.SPECIAL)[0]!;
    perform(c.game, 0, { ...way, xValue: 0 });
    expect(newest(c, "Aeon Chronicler").counters.get("time") ?? 1).toBeGreaterThan(0);
  });
});

describe("foretell (CR 702.143)", () => {
  test("{2} to exile it, castable for its foretell cost on a later turn and not from the hand", () => {
    const b = mainPhase();
    const behold = b.hand("Behold the Multiverse");
    expect(paying(b, behold)).toEqual([""]);
    expect(spend(b, actions(b, behold, ActionKind.SPECIAL)[0])).toBe(2);
    const exiled = lastExiled(b);
    expect(actions(b, exiled, ActionKind.CAST_SPELL)).toEqual([]);
    b.game.turn += 1;
    const ways = actions(b, exiled, ActionKind.CAST_SPELL);
    expect(ways.length).toBe(1);
    const before = player(b.game, 0).hand.length;
    expect(spend(b, ways[0])).toBe(2);
    resolveAll(b);
    expect(player(b.game, 0).hand.length).toBe(before + 2);
  });
  test("\"if this spell was foretold\" (Poison the Cup) is asked of the spell", () => {
    for (const foretold of [true, false]) {
      const b = mainPhase();
      const angel = b.play("Serra Angel", 1);
      let cup = b.hand("Poison the Cup");
      if (foretold) {
        spend(b, actions(b, cup, ActionKind.SPECIAL)[0]);
        cup = lastExiled(b);
        b.game.turn += 1;
      }
      const way = actions(b, cup, ActionKind.CAST_SPELL)[0]!;
      let scried = 0;
      aim(b, [[angel.id]], 0, { chooseTopOfLibrary: (_g: unknown, _p: number, looked: readonly GameObject[]) => ((scried = looked.length), looked) });
      perform(b.game, 0, { ...way, targets: [[angel.id]] });
      resolveAll(b);
      expect(onBoard(b, "Serra Angel")).toBeUndefined();
      expect(scried).toBe(foretold ? 2 : 0);
    }
  });
  test("Dream Devourer: foretold for its mana cost reduced by {2}", () => {
    const b = mainPhase();
    enter(b, "Dream Devourer");
    const angel = b.hand("Serra Angel");
    expect(spend(b, actions(b, angel, ActionKind.SPECIAL)[0])).toBe(2);
    b.game.turn += 1;
    expect(spend(b, actions(b, lastExiled(b), ActionKind.CAST_SPELL)[0])).toBe(3);
  });
});

describe("plot (CR 702.170)", () => {
  test("Slickshot Show-Off: exiled for its plot cost, cast for nothing on a later turn", () => {
    const b = mainPhase();
    const bird = b.hand("Slickshot Show-Off");
    expect(actions(b, bird, ActionKind.SPECIAL)).toEqual([]);
    expect(spend(b, actions(b, bird, ActionKind.ACTIVATE_ABILITY)[0])).toBe(2);
    resolveAll(b);
    const plotted = newest(b, "Slickshot Show-Off");
    expect(plotted.zone).toBe(Zone.EXILE);
    expect(actions(b, plotted, ActionKind.CAST_SPELL)).toEqual([]);
    b.game.turn += 1;
    expect(spend(b, actions(b, plotted, ActionKind.CAST_SPELL)[0])).toBe(0);
    resolveAll(b);
    expect(onBoard(b, "Slickshot Show-Off")).toBeDefined();
  });
});

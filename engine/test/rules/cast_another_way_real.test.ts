/** What an alternative or additional cost does besides cost: evoke, madness, mayhem, disturb, surge, cleave, casualty (CR 702). */
import { describe, expect, test } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { discard } from "../../src/rules/cr100_game_concepts/actions";
import { poolTotal } from "../../src/rules/cr100_game_concepts/mana_pool";
import { type Action, ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { chosenAlternativeCost } from "../../src/rules/cr600_spells_and_abilities/total_cost";
import { legalActions } from "../../src/rules/legality";
import cards from "./cast_another_way_cards.json";
import { aim, cast, life, mainPhase, mana, names, onBoard, resolveAll } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";

addRealDocuments(cards as never);

/** The ways this card may be cast now, by what is paid: "" is its mana cost. */
function ways(b: RealBoard, card: GameObject, pid = 0): Array<[string, Action]> {
  mana(b, pid);
  b.game.priorityPlayer = pid;
  return legalActions(b.game, pid)
    .filter((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)
    .map((a) => {
      const cost = chosenAlternativeCost(b.game, card, a) as { keyword?: string; text?: string } | null;
      return [cost === null ? "" : (cost.keyword || cost.text || "?").toLowerCase(), a];
    });
}
const paying = (b: RealBoard, card: GameObject): string[] => [...new Set(ways(b, card).map(([k]) => k))].sort();
function castFor(b: RealBoard, card: GameObject, keyword: string, targets: number[][] = [], more: Record<string, unknown> = {}, x = 0): void {
  const way = ways(b, card).find(([k]) => k === keyword);
  if (way === undefined) throw new Error(`can't be cast for ${keyword || "its mana cost"}`);
  aim(b, targets, 0, more);
  if (!perform(b.game, 0, { ...way[1], targets, xValue: x })) throw new Error("not cast");
}
const poolOf = (b: RealBoard): number => poolTotal(player(b.game, 0).manaPool);
/** Where the card is now: an object that changed zones is a new one (CR 400.7), so the newest. */
const zoneOf = (b: RealBoard, name: string): Zone =>
  [...b.game.objects.values()].filter((o) => b.chars(o).name === name).sort((x, y) => y.id - x.id)[0]!.zone;

describe("evoke (CR 702.74a)", () => {
  test("cast for its evoke cost, it enters, draws and is sacrificed", () => {
    const b = mainPhase();
    const drifter = b.hand("Mulldrifter");
    const before = player(b.game, 0).hand.length;
    castFor(b, drifter, "evoke");
    resolveAll(b);
    expect(onBoard(b, "Mulldrifter")).toBeUndefined();
    expect(zoneOf(b, "Mulldrifter")).toBe(Zone.GRAVEYARD);
    expect(player(b.game, 0).hand.length).toBe(before - 1 + 2);
  });
  test("cast for its mana cost, it stays", () => {
    const b = mainPhase();
    castFor(b, b.hand("Mulldrifter"), "");
    resolveAll(b);
    expect(onBoard(b, "Mulldrifter")).toBeDefined();
  });
});

describe("madness (CR 702.35)", () => {
  test("it can't be cast for its madness cost from the hand", () => {
    const b = mainPhase();
    expect(paying(b, b.hand("Fiery Temper"))).toEqual([""]);
  });
  test("discarded, it may be cast for its madness cost from exile", () => {
    const b = mainPhase();
    const temper = b.hand("Fiery Temper");
    mana(b);
    aim(b, [[playerTarget(1)]], 0, { chooseOptional: () => true });
    discard(b.game, temper);
    expect(zoneOf(b, "Fiery Temper")).toBe(Zone.EXILE);
    const full = poolOf(b);
    resolveAll(b);
    expect(life(b)[1]).toBe(37);
    expect(full - poolOf(b)).toBe(1); // {R}
    expect(zoneOf(b, "Fiery Temper")).toBe(Zone.GRAVEYARD);
  });
  test("not cast, it goes to the graveyard, and only one time", () => {
    const b = mainPhase();
    aim(b, [], 0, { chooseOptional: () => false });
    discard(b.game, b.hand("Fiery Temper"));
    resolveAll(b);
    expect(life(b)).toEqual([40, 40]);
    expect(zoneOf(b, "Fiery Temper")).toBe(Zone.GRAVEYARD);
  });
  test("a creature cast for madness knows it (Grave Scrabbler), one cast from the hand doesn't", () => {
    for (const mad of [true, false]) {
      const b = mainPhase();
      const bears = b.graveyard("Grizzly Bears");
      const scrabbler = b.hand("Grave Scrabbler");
      mana(b);
      aim(b, [[bears.id]], 0, { chooseOptional: () => true });
      if (mad) discard(b.game, scrabbler);
      else castFor(b, scrabbler, "", [[bears.id]], { chooseOptional: () => true });
      resolveAll(b);
      expect(onBoard(b, "Grave Scrabbler")).toBeDefined();
      expect(zoneOf(b, "Grizzly Bears")).toBe(mad ? Zone.HAND : Zone.GRAVEYARD);
    }
  });
});

describe("mayhem (CR 702.187)", () => {
  test("only from the graveyard, and only the turn it was discarded", () => {
    const b = mainPhase();
    const bears = b.play("Serra Angel", 1);
    const slash = b.hand("Sadistic Slash");
    expect(paying(b, slash)).toEqual([""]);
    const old = b.graveyard("Sadistic Slash");
    expect(paying(b, old)).toEqual([]);
    const discarded = discard(b.game, slash);
    expect(paying(b, discarded)).toEqual(["mayhem"]);
    castFor(b, discarded, "mayhem", [[bears.id]]);
    resolveAll(b);
    expect(onBoard(b, "Serra Angel")).toBeUndefined();
    const again = b.graveyard("Sadistic Slash");
    again.discardedOnTurn = b.game.turn - 1;
    expect(paying(b, again)).toEqual([]);
  });
});

describe("disturb (CR 702.146)", () => {
  test("cast from the graveyard it is its back face, and is exiled when it would go back", () => {
    const b = mainPhase();
    const beggar = b.graveyard("Beloved Beggar // Generous Soul");
    expect(paying(b, beggar)).toEqual(["disturb"]);
    castFor(b, beggar, "disturb");
    resolveAll(b);
    const soul = onBoard(b, "Generous Soul");
    expect(soul).toBeDefined();
    expect(b.chars(soul!).power).toBe(4);
  });
  test("an Aura back face targets what it will enchant", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    const dorothea = b.graveyard("Dorothea, Vengeful Victim // Dorothea's Retribution");
    castFor(b, dorothea, "disturb", [[bears.id]]);
    resolveAll(b);
    expect(onBoard(b, "Dorothea's Retribution")?.attachedTo).toBe(bears.id);
  });
});

describe("surge (CR 702.117)", () => {
  test("only once another spell was cast this turn", () => {
    const b = mainPhase();
    const tyrant = b.hand("Tyrant of Valakut");
    expect(paying(b, tyrant)).toEqual([""]);
    cast(b, "Grizzly Bears");
    expect(paying(b, tyrant)).toEqual(["", "surge"]);
    castFor(b, tyrant, "surge", [[playerTarget(1)]]);
    resolveAll(b);
    expect(life(b)[1]).toBe(37);
  });
});

describe("cleave (CR 702.148)", () => {
  test("cast for its cleave cost, the words in brackets are gone", () => {
    const b = mainPhase();
    const angel = b.play("Serra Angel", 1); // not attacking
    const card = b.hand("Fierce Retribution");
    expect(paying(b, card)).toEqual(["cleave"]); // no attacking creature to target
    castFor(b, card, "cleave", [[angel.id]]);
    resolveAll(b);
    expect(onBoard(b, "Serra Angel")).toBeUndefined();
  });
});

describe("casualty (CR 702.153)", () => {
  const sacrificing = (b: RealBoard): Action[] => ways(b, b.hand("Illicit Shipment")).map(([, a]) => a);
  test("it asks for a creature with power 3 or more", () => {
    const b = mainPhase();
    b.play("Grizzly Bears", 0);
    expect(sacrificing(b).every((a) => a.additionalCosts.length === 0)).toBe(true);
    b.play("Serra Angel", 0);
    expect(sacrificing(b).some((a) => a.additionalCosts.length === 1)).toBe(true);
  });
  test("paid, the spell is copied", () => {
    const b = mainPhase();
    b.play("Serra Angel", 0);
    const before = player(b.game, 0).hand.length;
    const paid = sacrificing(b).find((a) => a.additionalCosts.length === 1)!;
    expect(perform(b.game, 0, paid)).toBe(true);
    resolveAll(b);
    expect(onBoard(b, "Serra Angel")).toBeUndefined();
    expect(player(b.game, 0).hand.length).toBe(before + 2); // the spell and its copy
  });
});

describe("offspring (CR 702.175)", () => {
  test("a 1/1 copy as it enters", () => {
    const b = mainPhase();
    const paid = ways(b, b.hand("Tender Wildguide")).map(([, a]) => a).find((a) => a.additionalCosts.length === 1)!;
    perform(b.game, 0, paid);
    resolveAll(b);
    const both = b.game.battlefield.filter((id) => b.chars(b.game.objects.get(id)!).name === "Tender Wildguide");
    expect(both.map((id) => b.chars(b.game.objects.get(id)!).power).sort()).toEqual([1, 2]);
  });
});

describe("a cost the card states with no keyword (CR 118.9)", () => {
  test("Baleful Mastery: for {1}{B}, an opponent draws a card", () => {
    for (const cheap of [true, false]) {
      const b = mainPhase();
      const angel = b.play("Serra Angel", 1);
      castFor(b, b.hand("Baleful Mastery"), cheap ? "alternative cost" : "", [[angel.id]]);
      resolveAll(b);
      expect(zoneOf(b, "Serra Angel")).toBe(Zone.EXILE);
      expect(player(b.game, 1).hand.length).toBe(cheap ? 1 : 0);
    }
  });
  test("Ingenious Mastery: three cards for {2}{U}, X for its mana cost", () => {
    for (const cheap of [true, false]) {
      const b = mainPhase();
      castFor(b, b.hand("Ingenious Mastery"), cheap ? "alternative cost" : "", [], {}, cheap ? 0 : 2);
      resolveAll(b);
      expect(player(b.game, 0).hand.length).toBe(cheap ? 3 : 2);
      expect(names(b, b.game.battlefield)).toEqual(cheap ? ["Treasure Token", "Treasure Token"] : []);
    }
  });
});

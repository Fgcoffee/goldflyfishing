/**
 * "Becomes a 5/5 red Dragon creature ...": types replaced or kept (CR
 * 205.1a-b), colours, abilities and base power and toughness each in its
 * layer (CR 613.1d-f, 613.4b), about one object or one settled group (CR
 * 611.2c, 613.6); "loses all abilities" (CR 613.1f).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument, Effect } from "../../src/ir";
import { CardType, Color } from "../../src/kernel/enums";
import { playerTarget } from "../../src/kernel/ids";
import { expireAtCleanup } from "../../src/rules/cr600_spells_and_abilities/durations";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { execute, newResolution } from "../../src/rules/cr600_spells_and_abilities/resolve";
import { ir } from "../../src/rules/ir_read";
import { Comparison } from "../../src/rules/match/enums";
import { activate, cast, enter, mainPhase, size } from "./play_util";
import { addRealDocuments } from "./real_cards";
import CARDS from "./becomes_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

describe("becomes ...", () => {
  it("Karn's Touch: an artifact becomes an artifact creature as big as its mana value, keeping its abilities", () => {
    const b = mainPhase();
    const shackles = b.play("Vedalken Shackles");
    expect(cast(b, "Karn's Touch", { targets: [[shackles.id]] })).toBe(true);
    expect(size(b, shackles)).toEqual([3, 3]);
    expect(b.chars(shackles).typeLine.types).toBe(CardType.ARTIFACT | CardType.CREATURE);
    expect(b.chars(shackles).abilities.length).toBeGreaterThan(1);
    expireAtCleanup(b.game);
    expect(b.chars(shackles).typeLine.types).toBe(CardType.ARTIFACT);
  });

  it("Dragonshift: loses all abilities, then gains flying; the old creature types and colours go", () => {
    const b = mainPhase();
    const angel = b.play("Serra Angel");
    expect(cast(b, "Dragonshift", { targets: [[angel.id]] })).toBe(true);
    const now = b.chars(angel);
    expect(size(b, angel)).toEqual([4, 4]);
    expect([hasKeyword(now, "flying"), hasKeyword(now, "vigilance")]).toEqual([true, false]);
    expect(now.colors).toBe(Color.BLUE | Color.RED);
    expect([...now.typeLine.subtypes]).toEqual(["Dragon"]);
    expireAtCleanup(b.game);
    expect(hasKeyword(b.chars(angel), "vigilance")).toBe(true);
  });

  it("Phantasmal Form: two targets, each 3/3 and flying, a blue Illusion besides what it was", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears");
    const angel = b.play("Serra Angel");
    const other = b.play("Hill Giant");
    expect(cast(b, "Phantasmal Form", { targets: [[bear.id, angel.id]] })).toBe(true);
    for (const obj of [bear, angel]) {
      expect(size(b, obj)).toEqual([3, 3]);
      expect(hasKeyword(b.chars(obj), "flying")).toBe(true);
      expect([...b.chars(obj).typeLine.subtypes]).toContain("Illusion");
      expect(b.chars(obj).colors & Color.BLUE).toBe(Color.BLUE);
    }
    expect([...b.chars(bear).typeLine.subtypes]).toContain("Bear");
    expect(b.chars(bear).colors).toBe(Color.BLUE | Color.GREEN);
    expect([...b.chars(other).typeLine.subtypes]).toEqual(["Giant"]);
  });

  it("Figure of Destiny: each step needs the one before, and lasts", () => {
    const b = mainPhase();
    const figure = b.play("Figure of Destiny");
    expect(activate(b, figure, {}, 1)).toBe(true); // not a Spirit yet: nothing happens
    expect(size(b, figure)).toEqual([1, 1]);
    activate(b, figure, {}, 0);
    expect(size(b, figure)).toEqual([2, 2]);
    activate(b, figure, {}, 1);
    expect(size(b, figure)).toEqual([4, 4]);
    expect(hasKeyword(b.chars(figure), "flying")).toBe(false);
    activate(b, figure, {}, 2);
    expireAtCleanup(b.game);
    expect(size(b, figure)).toEqual([8, 8]);
    expect([hasKeyword(b.chars(figure), "flying"), hasKeyword(b.chars(figure), "first strike")]).toEqual([true, true]);
  });

  it("Opal Champion: a creature only once an opponent casts a creature spell, and no longer an enchantment", () => {
    const b = mainPhase();
    const opal = b.play("Opal Champion", 1);
    expect(b.chars(opal).typeLine.types).toBe(CardType.ENCHANTMENT);
    cast(b, "Divination");
    expect(b.chars(opal).typeLine.types).toBe(CardType.ENCHANTMENT);
    cast(b, "Grizzly Bears");
    expect(b.chars(opal).typeLine.types).toBe(CardType.CREATURE);
    expect(size(b, opal)).toEqual([3, 3]);
    expect(hasKeyword(b.chars(opal), "first strike")).toBe(true);
  });

  it("Destiny Spinner: a land creature that is still a land, X counted once", () => {
    const b = mainPhase();
    const spinner = b.play("Destiny Spinner");
    b.play("Opal Champion");
    const land = b.play("Forest");
    expect(activate(b, spinner, { targets: [[land.id]] })).toBe(true);
    expect(size(b, land)).toEqual([2, 2]);
    expect(b.chars(land).typeLine.types).toBe(CardType.LAND | CardType.CREATURE);
    b.play("Opal Champion");
    expect(size(b, land)).toEqual([2, 2]);
  });
});

describe("loses all abilities (CR 613.1f)", () => {
  it("Humility: every creature is a 1/1 with nothing, counters still count, later ones included", () => {
    const b = mainPhase();
    const angel = b.play("Serra Angel", 1);
    b.play("Humility");
    angel.counters.set("+1/+1", 2);
    b.game.epoch += 1;
    expect(size(b, angel)).toEqual([3, 3]);
    expect(b.chars(angel).abilities).toEqual([]);
    expect(size(b, b.play("Hill Giant"))).toEqual([1, 1]);
  });

  it("Sudden Spoiling: only the target player's creatures, and only this turn", () => {
    const b = mainPhase();
    const theirs = b.play("Serra Angel", 1);
    const mine = b.play("Serra Angel", 0);
    expect(cast(b, "Sudden Spoiling", { targets: [[playerTarget(1)]] })).toBe(true);
    expect(size(b, theirs)).toEqual([0, 2]);
    expect(b.chars(theirs).abilities).toEqual([]);
    expect(size(b, mine)).toEqual([4, 4]);
    expireAtCleanup(b.game);
    expect(size(b, theirs)).toEqual([4, 4]);
  });

  it("Merfolk Trickster: it loses them until end of turn", () => {
    const b = mainPhase();
    const angel = b.play("Serra Angel", 1);
    enter(b, "Merfolk Trickster", [[angel.id]]);
    expect([angel.tapped, b.chars(angel).abilities.length]).toEqual([true, 0]);
    expireAtCleanup(b.game);
    expect(hasKeyword(b.chars(angel), "flying")).toBe(true);
  });

  it("Ray of Frost: taps and silences a red creature, not another", () => {
    const b = mainPhase();
    const red = b.play("Goblin Chainwhirler", 1);
    const green = b.play("Trained Armodon", 1);
    expect(cast(b, "Ray of Frost", { targets: [[red.id]] })).toBe(true);
    expect([red.tapped, b.chars(red).abilities.length]).toEqual([true, 0]);
    cast(b, "Ray of Frost", { targets: [[green.id]] });
    expect(green.tapped).toBe(false);
  });
});

describe("a group is settled once (CR 611.2c, 613.6)", () => {
  it("creatures with power 2 or less get +2/+2 and gain trample: the second half is about the same creatures", () => {
    const b = mainPhase();
    const source = b.play("Forest");
    const small = b.play("Grizzly Bears");
    const big = b.play("Hill Giant");
    const targets = {
      $: "ObjectFilter",
      types_all: CardType.CREATURE,
      power: { $: "NumericConstraint", comparison: Comparison.LE, value: { $: "Value", constant: 2 } },
    };
    const halves = [
      { $: "Effect", kind: ir("EffectKind.MODIFY_PT"), targets, amount: { $: "Value", constant: 2 }, amount2: { $: "Value", constant: 2 }, duration: ir("Duration.END_OF_TURN") },
      { $: "Effect", kind: ir("EffectKind.GRANT_ABILITY"), targets: { ...targets }, keywords: ["trample"], duration: ir("Duration.END_OF_TURN") },
    ];
    execute(newResolution(b.game, source.id, 0), halves as unknown as Effect[]);
    expect(size(b, small)).toEqual([4, 4]);
    expect(hasKeyword(b.chars(small), "trample")).toBe(true);
    expect(size(b, big)).toEqual([3, 3]);
    expect(hasKeyword(b.chars(big), "trample")).toBe(false);
  });
});

// "If X, instead do Y" and "do Y instead if X", read as a CONDITIONAL whose
// otherwise branch is the instruction "instead" replaces (CR 608.2c): the
// condition is asked once, as the instruction is followed, and only that
// instruction is replaced. An ability-word paragraph of an instant or
// sorcery is part of its one spell ability (CR 113.3a), so Galvanic Blast's
// metalcraft line changes the damage in the line before it. "It deals 4
// damage instead": the same damage to the same target, another amount.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { event, EventKind } from "../../src/kernel/events";
import { createObject, player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget, type PlayerId } from "../../src/kernel/ids";
import { destroy } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, settle } from "../../src/rules/cr100_game_concepts/priority";
import { castSpell } from "../../src/rules/cr600_spells_and_abilities/casting";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { checkStateBasedActions } from "../../src/rules/cr700_additional_rules/sba";
import { emit } from "../../src/rules/emit";
import { legalActions } from "../../src/rules/legality";
import { ExtraBoard, extraCard } from "./extra_cards";

function board(): ExtraBoard {
  const b = new ExtraBoard();
  const g = b.game;
  g.activePlayer = 0;
  g.priorityPlayer = 0;
  g.phase = Phase.PRECOMBAT_MAIN;
  g.step = Step.MAIN;
  for (const p of [0, 1] as PlayerId[]) for (let i = 0; i < 10; i++) createObject(g, extraCard("Grizzly Bears"), p, Zone.LIBRARY);
  return b;
}

/** Player 0 casts `name` (with mana to spare) at `targets`; returns the spell, still on the stack. */
function cast(b: ExtraBoard, name: string, targets?: number[][]): GameObject {
  const g = b.game;
  const card = b.hand(name, 0);
  for (const color of [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN]) addMana(player(g, 0).manaPool, manaKind(color), 4);
  const action = legalActions(g, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(action, `${name} can be cast`).toBeDefined();
  const spell = castSpell(g, 0, targets ? { ...action!, targets } : action!);
  settle(g);
  return spell;
}

function resolveAll(b: ExtraBoard): void {
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
  checkStateBasedActions(b.game);
}

const lifeOf = (b: ExtraBoard, p: number): number => player(b.game, p).life;
const tokens = (b: ExtraBoard, name: string): number =>
  [...b.game.objects.values()].filter((o) => !o.supersededBy && o.zone === Zone.BATTLEFIELD && b.chars(o).name === name).length;

describe("\"instead\" replaces the instruction before it when its condition holds as it is followed (CR 608.2c)", () => {
  it("Galvanic Blast: 2 damage; 4 with metalcraft; the metalcraft paragraph is part of the spell (CR 113.3a)", () => {
    const b = board();
    b.play("Ornithopter", 0);
    b.play("Ornithopter", 0);
    cast(b, "Galvanic Blast", [[playerTarget(1)]]);
    resolveAll(b);
    expect(lifeOf(b, 1)).toBe(38);
    b.play("Ornithopter", 0);
    cast(b, "Galvanic Blast", [[playerTarget(1)]]);
    resolveAll(b);
    expect(lifeOf(b, 1)).toBe(34);
  });

  it("Galvanic Blast: the condition is asked as the spell resolves, not as it was cast", () => {
    const b = board();
    b.play("Ornithopter", 0);
    b.play("Ornithopter", 0);
    cast(b, "Galvanic Blast", [[playerTarget(1)]]);
    b.play("Ornithopter", 0); // a third artifact before it resolves
    resolveAll(b);
    expect(lifeOf(b, 1)).toBe(36);
  });

  it("Unholy Heat: the damage goes to the one target chosen, whichever amount", () => {
    const b = board();
    const wurm = b.play("Craw Wurm", 1);
    cast(b, "Unholy Heat", [[wurm.id]]);
    resolveAll(b);
    expect(wurm.damage).toBe(2);
    expect(lifeOf(b, 1)).toBe(40);
  });

  it("Tragic Slip: -1/-1, or -13/-13 to that creature if a creature died this turn", () => {
    const b = board();
    const wurm = b.play("Craw Wurm", 1);
    cast(b, "Tragic Slip", [[wurm.id]]);
    resolveAll(b);
    expect(b.chars(wurm).toughness).toBe(3);
    destroy(b.game, b.play("Grizzly Bears", 1));
    const other = b.play("Craw Wurm", 1);
    cast(b, "Tragic Slip", [[other.id]]);
    resolveAll(b);
    expect(other.supersededBy).toBeGreaterThan(0); // died to -13/-13
    expect(b.chars(wurm).toughness).toBe(3); // the first one is untouched
  });

  it("Feed the Clan: 5 life, or 10 instead with a creature of power 4 or greater - never both", () => {
    const b = board();
    cast(b, "Feed the Clan");
    resolveAll(b);
    expect(lifeOf(b, 0)).toBe(45);
    b.play("Craw Wurm", 0);
    cast(b, "Feed the Clan");
    resolveAll(b);
    expect(lifeOf(b, 0)).toBe(55);
  });

  it("Predator's Howl: one Wolf, or three instead if a creature died this turn", () => {
    const b = board();
    cast(b, "Predator's Howl");
    resolveAll(b);
    expect(tokens(b, "Wolf Token")).toBe(1);
    destroy(b.game, b.play("Grizzly Bears", 1));
    cast(b, "Predator's Howl");
    resolveAll(b);
    expect(tokens(b, "Wolf Token")).toBe(4);
  });

  it("Court of Ire: 2 damage at upkeep, 7 instead while you're the monarch (a triggered ability's \"it deals 7 damage instead\")", () => {
    const b = board();
    b.play("Court of Ire", 0);
    const upkeep = (): number => {
      const before = lifeOf(b, 0) + lifeOf(b, 1);
      b.game.step = Step.UPKEEP;
      emit(b.game, event(EventKind.UPKEEP, { player: 0 }));
      settle(b.game);
      resolveAll(b);
      return before - (lifeOf(b, 0) + lifeOf(b, 1));
    };
    player(b.game, 0).isMonarch = false;
    expect(upkeep()).toBe(2);
    player(b.game, 0).isMonarch = true;
    expect(upkeep()).toBe(7);
  });
});

describe("\"instead\", group 2: another destination, another kind, more of those tokens (CR 608.2c)", () => {
  const graveyard = (b: ExtraBoard, n: number): GameObject[] =>
    Array.from({ length: n }, () => createObject(b.game, extraCard("Grizzly Bears"), 0, Zone.GRAVEYARD));

  it("Stitch Together: the target card to your hand, or to the battlefield instead with threshold", () => {
    const b = board();
    const [card] = graveyard(b, 1);
    cast(b, "Stitch Together", [[card!.id]]);
    resolveAll(b);
    expect(player(b.game, 0).hand.some((id) => b.game.objects.get(id)?.previousId === card!.id)).toBe(true);
    const [again] = graveyard(b, 7);
    cast(b, "Stitch Together", [[again!.id]]);
    resolveAll(b);
    const moved = [...b.game.objects.values()].find((o) => o.previousId === again!.id)!;
    expect(moved.zone).toBe(Zone.BATTLEFIELD);
  });

  it("Withering Curse: -2/-2 to all creatures, or destroy them all instead if you gained life this turn", () => {
    const b = board();
    const wurm = b.play("Craw Wurm", 1);
    cast(b, "Withering Curse");
    resolveAll(b);
    expect(b.chars(wurm).toughness).toBe(2);
    expect(wurm.supersededBy).toBe(0);
    emit(b.game, event(EventKind.LIFE_GAINED, { player: 0, amount: 1 }));
    cast(b, "Withering Curse");
    resolveAll(b);
    expect(wurm.supersededBy).toBeGreaterThan(0);
  });

  it("Gather the Townsfolk: two Humans, or five of those tokens instead at 5 or less life", () => {
    const b = board();
    cast(b, "Gather the Townsfolk");
    resolveAll(b);
    expect(tokens(b, "Human Token")).toBe(2);
    player(b.game, 0).life = 5;
    cast(b, "Gather the Townsfolk");
    resolveAll(b);
    expect(tokens(b, "Human Token")).toBe(7);
  });
});


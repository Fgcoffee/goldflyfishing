/** Cards exiled with time counters on them, cards exiled as their spell resolves (CR 608.2n, 614.1a), and what happened to a card this turn. */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { aim, cast, dies, fire, mainPhase, mana, names, onBoard, resolveAll } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./exile_with_counters_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

const exiled = (b: RealBoard): GameObject[] => b.game.exile.map((id) => b.game.objects.get(id)!);
/** `pid` casts it and the spell stays on the stack. */
function onStack(b: RealBoard, name: string, pid: number, targets: number[][] = []): number {
  const card = b.hand(name, pid);
  mana(b, pid);
  aim(b, targets, pid);
  b.game.priorityPlayer = pid as never;
  const act = legalActions(b.game, pid).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(perform(b.game, pid, { ...act, targets })).toBe(true);
  settle(b.game);
  return b.game.stack.find((id) => b.chars(b.game.objects.get(id)!).name === name)!;
}

describe("exiled with time counters", () => {
  it("Delay: three of them and suspend, and its owner casts it when the last is removed", () => {
    const b = mainPhase();
    b.game.activePlayer = 1;
    const spell = onStack(b, "Grizzly Bears", 1);
    onStack(b, "Delay", 0, [[spell]]);
    resolveTop(b.game);
    settle(b.game);
    const [card] = exiled(b);
    expect([b.chars(card!).name, card!.counters.get("time"), hasKeyword(b.chars(card!), "Suspend")]).toEqual(["Grizzly Bears", 3, true]);
    for (let i = 0; i < 3; i += 1) fire(b, EventKind.UPKEEP, { player: 1 });
    expect(onBoard(b, "Grizzly Bears")?.controller).toBe(1);
  });
  it("Epochrasite: no counters cast from the hand; dying, three turns away and back with three +1/+1 counters", () => {
    const b = mainPhase();
    cast(b, "Epochrasite");
    const first = onBoard(b, "Epochrasite")!;
    expect(first.counters.get("+1/+1") ?? 0).toBe(0);
    dies(b, first);
    expect(exiled(b).map((o) => o.counters.get("time"))).toEqual([3]);
    for (let i = 0; i < 3; i += 1) fire(b, EventKind.UPKEEP, { player: 0 });
    expect(onBoard(b, "Epochrasite")?.counters.get("+1/+1")).toBe(3);
  });
});

describe("exiled as it resolves", () => {
  it("Feather: the spell that targeted your creature comes back at the next end step", () => {
    const b = mainPhase();
    const feather = b.play("Feather, the Redeemed", 0);
    cast(b, "Giant Growth", { targets: [[feather.id]] });
    expect([names(b, b.game.exile), player(b.game, 0).graveyard]).toEqual([["Giant Growth"], []]);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(names(b, player(b.game, 0).hand)).toEqual(["Giant Growth"]);
  });
  it("and one that didn't goes to the graveyard (CR 608.2n)", () => {
    const b = mainPhase();
    b.play("Feather, the Redeemed", 0);
    const theirs = b.play("Grizzly Bears", 1);
    cast(b, "Giant Growth", { targets: [[theirs.id]] });
    expect([names(b, b.game.exile), names(b, player(b.game, 0).graveyard)]).toEqual([[], ["Giant Growth"]]);
  });
  it("countered, it isn't exiled, and doesn't come back", () => {
    const b = mainPhase();
    const feather = b.play("Feather, the Redeemed", 0);
    const spell = onStack(b, "Giant Growth", 0, [[feather.id]]);
    resolveTop(b.game); // Feather's ability
    settle(b.game);
    moveObject(b.game, b.game.objects.get(spell)!, Zone.GRAVEYARD);
    resolveAll(b);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect([names(b, b.game.exile), names(b, player(b.game, 0).graveyard), names(b, player(b.game, 0).hand)]).toEqual([[], ["Giant Growth"], []]);
  });
});

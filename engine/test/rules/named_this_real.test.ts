/** Cards that speak of "a card named [this card]" (CR 201.2), and "a number of ... equal to ...". */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import { counterCount } from "../../src/kernel/gameobject";
import { activate, cast, dies, enter, fire, mainPhase, names, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./named_this_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);
const count = (b: RealBoard, name: string): number => names(b, b.game.battlefield).filter((n) => n === name).length;

describe("named this", () => {
  it("Accumulated Knowledge: a card, then one for each in every graveyard; not itself (CR 608.2n)", () => {
    const b = mainPhase();
    b.graveyard("Accumulated Knowledge", 0);
    b.graveyard("Accumulated Knowledge", 1);
    b.graveyard("Grizzly Bears", 0);
    const before = player(b.game, 0).hand.length;
    expect(cast(b, "Accumulated Knowledge")).toBe(true);
    expect(player(b.game, 0).hand.length - before).toBe(3);
  });

  it("Ancestral Anger: 1 plus the ones in your graveyard", () => {
    const b = mainPhase();
    b.graveyard("Ancestral Anger", 0);
    b.graveyard("Ancestral Anger", 1);
    const bears = b.play("Grizzly Bears");
    expect(cast(b, "Ancestral Anger", { targets: [[bears.id]] })).toBe(true);
    expect(size(b, bears)).toEqual([4, 2]);
  });

  it("Biovisionary: only with four creatures of that name, a token copy among them", () => {
    const b = mainPhase();
    for (let i = 0; i < 3; i += 1) b.play("Biovisionary");
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(b.game.gameOver).toBe(false);
    b.play("Biovisionary");
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(b.game.gameOver).toBe(true);
  });

  it("Charmed Stray: a counter on each other one of yours", () => {
    const b = mainPhase();
    const [mine, theirs, other] = [b.play("Charmed Stray"), b.play("Charmed Stray", 1), b.play("Grizzly Bears")];
    const stray = enter(b, "Charmed Stray");
    expect([mine, theirs, other, stray].map((o) => counterCount(o, "+1/+1"))).toEqual([1, 0, 0, 0]);
  });

  it("Shadowborn Apostle: the cost takes six of that name", () => {
    const b = mainPhase();
    const apostles = Array.from({ length: 5 }, () => b.play("Shadowborn Apostle"));
    b.play("Grizzly Bears");
    const six = { more: { chooseSacrifice: (_g: unknown, _p: unknown, ids: number[]) => ids.slice(0, 6) } };
    expect(activate(b, apostles[0]!, six)).toBe(false);
    b.play("Shadowborn Apostle");
    expect(activate(b, apostles[0]!, six)).toBe(true);
    expect(names(b, b.game.battlefield)).toEqual(["Grizzly Bears"]);
  });

  it("Clever Conjurer: not one named Clever Conjurer", () => {
    const b = mainPhase();
    const [conjurer, other, land] = [b.play("Clever Conjurer"), b.play("Clever Conjurer"), b.play("Mountain")];
    other.tapped = true;
    expect(activate(b, conjurer, { targets: [[other.id]] })).toBe(false);
    land.tapped = true;
    expect(activate(b, conjurer, { targets: [[land.id]] })).toBe(true);
    expect([land.tapped, other.tapped]).toEqual([false, true]);
  });
});

describe("a number of ... equal to ...", () => {
  it("Krenko, Tin Street Kingpin: the counter first, then Goblins equal to the power it has then", () => {
    const b = mainPhase();
    const krenko = b.play("Krenko, Tin Street Kingpin");
    fire(b, EventKind.ATTACKS, { objectId: krenko.id, player: 0, data: { defender: 1 } });
    expect([size(b, krenko), count(b, "Goblin Token")]).toEqual([[2, 3], 2]);
  });

  it("Goldvein Hydra: Treasures equal to the power it had as it died, tapped (CR 608.2h)", () => {
    const b = mainPhase();
    const hydra = b.play("Goldvein Hydra");
    hydra.counters.set("+1/+1", 4);
    dies(b, hydra);
    resolveAll(b);
    expect(count(b, "Treasure Token")).toBe(4);
    expect(b.game.battlefield.every((id) => b.game.objects.get(id)!.tapped)).toBe(true);
  });
});

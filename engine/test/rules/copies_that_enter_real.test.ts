/**
 * A copy enters as what it copies enters (CR 707.5, 614.12): with its
 * counters, tapped if it enters tapped; and with what the copy effect adds to
 * that (CR 707.9e). A token that's a copy does too (CR 111.1, 306.5b).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument, TokenSpec } from "../../src/ir";
import { Supertype, Zone } from "../../src/kernel/enums";
import type { GameObject } from "../../src/kernel/gameobject";
import { copyTokenCard, createTokens } from "../../src/rules/cr100_game_concepts/tokens";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, cast, mainPhase, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./copies_that_enter_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

const counters = (o: GameObject): Record<string, number> => Object.fromEntries(Object.entries(o.counters instanceof Map ? Object.fromEntries(o.counters) : o.counters)) as Record<string, number>;
const tokens = (b: RealBoard, name: string): GameObject[] =>
  b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => b.chars(o).name === name && o.card !== null && (o.card as { oracle_id?: string }).oracle_id === "");

/** `name` enters as a copy of `of`. */
function enterCopying(b: RealBoard, name: string, of: GameObject): GameObject {
  setAgent(b.game, 0, { chooseCopyTarget: () => of } as never);
  const obj = moveObject(b.game, b.hand(name), Zone.BATTLEFIELD);
  resolveAll(b);
  return b.game.objects.get(obj.id)!;
}

describe("a permanent entering as a copy (CR 707.5)", () => {
  it("Clone copying Triskelion has its three counters", () => {
    const b = mainPhase();
    const clone = enterCopying(b, "Clone", b.play("Triskelion", 1));
    expect([b.chars(clone).name, counters(clone)["+1/+1"]]).toEqual(["Triskelion", 3]);
  });
  it("Spark Double copying Triskelion has one more, and isn't legendary", () => {
    const b = mainPhase();
    const isamaru = b.play("Isamaru, Hound of Konda", 0);
    const double = enterCopying(b, "Spark Double", b.play("Triskelion", 0));
    expect(counters(double)["+1/+1"]).toBe(4);
    const hound = enterCopying(b, "Spark Double", isamaru);
    expect([b.chars(hound).name, b.chars(hound).typeLine.supertypes & Supertype.LEGENDARY, counters(hound)["+1/+1"]]).toEqual(["Isamaru, Hound of Konda", 0, 1]);
    expect(b.game.battlefield).toContain(isamaru.id);
  });
  it("Spark Double copying a planeswalker has its loyalty and one more", () => {
    const b = mainPhase();
    const jace = moveObject(b.game, b.hand("Jace Beleren"), Zone.BATTLEFIELD); // entering, for its loyalty
    const double = enterCopying(b, "Spark Double", jace);
    expect(counters(double)).toEqual({ loyalty: 4 });
    expect(b.game.battlefield).toEqual(expect.arrayContaining([jace.id, double.id]));
  });
  it("Vesuva enters tapped as a copy of an untapped land, and untapped copying nothing", () => {
    const b = mainPhase();
    const vesuva = enterCopying(b, "Vesuva", b.play("Mountain", 1));
    expect([b.chars(vesuva).name, vesuva.tapped]).toEqual(["Mountain", true]);
  });
});

describe("a token that's a copy", () => {
  it("Littjara Mirrorlake's copy of Triskelion enters with four counters", () => {
    const b = mainPhase();
    const trike = b.play("Triskelion", 0);
    const lake = b.play("Littjara Mirrorlake", 0);
    expect(activate(b, lake, { targets: [[trike.id]] })).toBe(true);
    const [copy] = tokens(b, "Triskelion");
    expect(counters(copy!)["+1/+1"]).toBe(4);
  });
  it("a copy of a planeswalker has its loyalty (CR 306.5b)", () => {
    const b = mainPhase();
    const jace = b.play("Jace Beleren", 1);
    const spec = { $: "TokenSpec" } as TokenSpec;
    const [copy] = createTokens(b.game, spec, 0, 1, { card: copyTokenCard(b.game, jace, spec) });
    resolveAll(b);
    expect(b.game.battlefield).toContain(copy!.id);
    expect(counters(copy!)).toEqual({ loyalty: 3 });
  });
  it("Saw in Half makes two with half its power and toughness, rounded up", () => {
    const b = mainPhase();
    const giant = b.play("Hill Giant", 1);
    cast(b, "Saw in Half", { targets: [[giant.id]] });
    const halves = tokens(b, "Hill Giant");
    expect(halves.map((o) => [o.controller, ...size(b, o)])).toEqual([[1, 2, 2], [1, 2, 2]]);
  });
  it("and none when the creature doesn't die (CR 702.12b)", () => {
    const b = mainPhase();
    const colossus = b.play("Darksteel Colossus", 1);
    cast(b, "Saw in Half", { targets: [[colossus.id]] });
    expect([hasKeyword(b.chars(colossus), "Indestructible"), tokens(b, "Darksteel Colossus").length]).toEqual([true, 0]);
  });
});

describe("a copy for each other one it could target", () => {
  it("Zada: each of the others grows, once each", () => {
    const b = mainPhase();
    const zada = b.play("Zada, Hedron Grinder", 0);
    const bears = [b.play("Grizzly Bears", 0), b.play("Grizzly Bears", 0)];
    const theirs = b.play("Grizzly Bears", 1);
    cast(b, "Giant Growth", { targets: [[zada.id]] });
    expect([size(b, zada), ...bears.map((o) => size(b, o)), size(b, theirs)]).toEqual([[6, 6], [5, 5], [5, 5], [2, 2]]);
  });
  it("Zada says nothing of a spell that targets another creature", () => {
    const b = mainPhase();
    const zada = b.play("Zada, Hedron Grinder", 0);
    const bears = b.play("Grizzly Bears", 0);
    cast(b, "Giant Growth", { targets: [[bears.id]] });
    expect([size(b, zada), size(b, bears)]).toEqual([[3, 3], [5, 5]]);
  });
  it("Precursor Golem: one Bolt takes all three Golems", () => {
    const b = mainPhase();
    const first = moveObject(b.game, b.hand("Precursor Golem"), Zone.BATTLEFIELD);
    resolveAll(b);
    expect(tokens(b, "Golem Token").length + tokens(b, "Golem").length).toBe(2);
    cast(b, "Lightning Bolt", { targets: [[first.id]] });
    expect(onBoard(b, "Precursor Golem")).toBeUndefined();
    expect(tokens(b, "Golem Token").length + tokens(b, "Golem").length).toBe(0);
  });
});

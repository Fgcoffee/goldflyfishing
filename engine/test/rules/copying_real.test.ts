// Copying spells, abilities and cards, on real cards (CR 707.10, 707.12), and
// the abilities that watch or name abilities on the stack. The cards' IR is
// in copying_cards.json, exported by mtgfish.ir.store.card_document.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { attach } from "../../src/rules/cr100_game_concepts/actions";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import DOCS from "./copying_cards.json";
import { activate, aim, cast, enter, life, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";

addRealDocuments(DOCS as unknown as CardDocument[]);

const YES = { chooseOptional: () => true };
/** Cast a card or activate an ability and leave it on the stack; its id there. */
function putOnStack(b: RealBoard, source: number, kind: number, targets: number[][], pid = 0, more: Record<string, unknown> = {}): number {
  mana(b, pid);
  b.game.priorityPlayer = pid;
  aim(b, targets, pid, more);
  const [act] = legalActions(b.game, pid).filter((a) => a.kind === kind && a.source === source);
  expect(act).toBeDefined();
  const before = new Set(b.game.stack);
  expect(perform(b.game, pid, { ...act!, targets })).toBe(true);
  return b.game.stack.find((id) => !before.has(id))!;
}
const castOnly = (b: RealBoard, name: string, targets: number[][], pid = 0): number =>
  putOnStack(b, b.hand(name, pid).id, ActionKind.CAST_SPELL, targets, pid);
const useOnly = (b: RealBoard, obj: GameObject, targets: number[][], pid = 0): number =>
  putOnStack(b, obj.id, ActionKind.ACTIVATE_ABILITY, targets, pid);
const inZone = (b: RealBoard, zone: Zone, name: string): GameObject[] =>
  [...b.game.objects.values()].filter((o) => o.zone === zone && !o.supersededBy && b.chars(o).name === name);

describe("a card copied where it is, and the copy cast (CR 707.12)", () => {
  it("Isochron Scepter: again and again, and the exiled card stays", () => {
    const b = mainPhase();
    const bolt = b.hand("Lightning Bolt");
    const scepter = enter(b, "Isochron Scepter", [], 0, { ...YES, chooseObjects: () => [bolt.id] });
    expect(inZone(b, Zone.EXILE, "Lightning Bolt")).toHaveLength(1);
    for (const left of [37, 34]) {
      scepter.tapped = false;
      expect(activate(b, scepter, { targets: [], more: { ...YES, chooseTargets: () => [[playerTarget(1)]] } })).toBe(true);
      expect(life(b)[1]).toBe(left);
      expect(inZone(b, Zone.EXILE, "Lightning Bolt")).toHaveLength(1);
      expect(inZone(b, Zone.GRAVEYARD, "Lightning Bolt")).toHaveLength(0); // the copy is no card (CR 704.5e)
    }
  });
  it("Mnemonic Deluge: three copies of a card in a graveyard", () => {
    const b = mainPhase();
    const divination = b.graveyard("Divination", 1);
    const before = player(b.game, 0).hand.length;
    for (let i = 0; i < 5; i += 1) moveObject(b.game, b.hand("Mountain"), Zone.LIBRARY);
    expect(cast(b, "Mnemonic Deluge", { targets: [[divination.id]], more: YES })).toBe(true);
    expect(player(b.game, 0).hand.length).toBe(before + 6);
    expect(inZone(b, Zone.EXILE, "Divination")).toHaveLength(1);
  });
});

describe("spells copied", () => {
  it("Narset's Reversal: the spell goes back to its owner's hand, the copy stays", () => {
    const b = mainPhase();
    const bolt = castOnly(b, "Lightning Bolt", [[playerTarget(0)]], 1);
    const reversal = castOnly(b, "Narset's Reversal", [[bolt]]);
    expect(reversal).toBeDefined();
    aim(b, [], 0, { chooseNewTargets: () => [[playerTarget(1)]] });
    resolveAll(b);
    expect(names(b, player(b.game, 1).hand)).toContain("Lightning Bolt");
    expect(life(b)).toEqual([40, 37]);
  });
  it("Thousand-Year Storm: a copy for each one cast before it this turn", () => {
    const b = mainPhase();
    b.play("Thousand-Year Storm");
    for (const left of [37, 31, 22]) {
      expect(cast(b, "Lightning Bolt", { targets: [[playerTarget(1)]] })).toBe(true);
      expect(life(b)[1]).toBe(left);
    }
  });
  it("Storm of Saruman: the second spell, and a creature's copy is a token", () => {
    const b = mainPhase();
    b.play("Storm of Saruman");
    cast(b, "Grizzly Bears");
    expect(inZone(b, Zone.BATTLEFIELD, "Grizzly Bears")).toHaveLength(1);
    cast(b, "Elvish Visionary");
    expect(inZone(b, Zone.BATTLEFIELD, "Elvish Visionary")).toHaveLength(2);
    cast(b, "Grizzly Bears");
    expect(inZone(b, Zone.BATTLEFIELD, "Grizzly Bears")).toHaveLength(2);
  });
  it("Fury Storm: no copy with no commander cast", () => {
    const b = mainPhase();
    const bolt = castOnly(b, "Lightning Bolt", [[playerTarget(1)]]);
    expect(cast(b, "Fury Storm", { targets: [[bolt]] })).toBe(true);
    expect(life(b)[1]).toBe(34);
  });
});

describe("abilities copied, countered and watched", () => {
  it("Strionic Resonator: a triggered ability you control, not an activated one", () => {
    const b = mainPhase();
    const resonator = b.play("Strionic Resonator");
    const pinger = b.play("Prodigal Pyromancer");
    const ping = useOnly(b, pinger, [[playerTarget(1)]]);
    mana(b);
    const asks = (): boolean => legalActions(b.game, 0).some((a) => a.source === resonator.id && a.kind === ActionKind.ACTIVATE_ABILITY);
    expect(asks()).toBe(false);
    void ping;
    resolveAll(b);
    const before = player(b.game, 0).hand.length;
    moveObject(b.game, b.hand("Elvish Visionary"), Zone.BATTLEFIELD, { toPlayer: 0 });
    settle(b.game);
    const [trigger] = b.game.stack;
    expect(asks()).toBe(true);
    expect(activate(b, resonator, { targets: [[trigger!]] })).toBe(true);
    expect(player(b.game, 0).hand.length).toBe(before + 2);
  });
  it("Rings of Brighthearth: pay {2} for a copy, but not of a mana ability", () => {
    const b = mainPhase();
    b.play("Rings of Brighthearth");
    const pinger = b.play("Prodigal Pyromancer");
    expect(activate(b, pinger, { targets: [[playerTarget(1)]], more: YES })).toBe(true);
    expect(life(b)[1]).toBe(38);
    const elves = b.play("Llanowar Elves");
    const [tap] = legalActions(b.game, 0).filter((a) => a.source === elves.id && a.kind === ActionKind.ACTIVATE_MANA_ABILITY);
    expect(perform(b.game, 0, tap!)).toBe(true);
    settle(b.game);
    expect(b.game.stack).toEqual([]);
  });
  it("Illusionist's Bracers: only the equipped creature's", () => {
    const b = mainPhase();
    const bracers = b.play("Illusionist's Bracers");
    const [worn, other] = [b.play("Prodigal Pyromancer"), b.play("Prodigal Pyromancer")];
    attach(b.game, bracers, worn);
    activate(b, other, { targets: [[playerTarget(1)]] });
    expect(life(b)[1]).toBe(39);
    activate(b, worn, { targets: [[playerTarget(1)]] });
    expect(life(b)[1]).toBe(37);
  });
  it("Disallow counters an activated ability; Tale's End doesn't counter Lightning Bolt", () => {
    const b = mainPhase();
    const pinger = b.play("Prodigal Pyromancer", 1);
    const ping = useOnly(b, pinger, [[playerTarget(0)]], 1);
    expect(cast(b, "Disallow", { targets: [[ping]] })).toBe(true);
    expect(life(b)[0]).toBe(40);
    castOnly(b, "Lightning Bolt", [[playerTarget(0)]], 1);
    const end = b.hand("Tale's End");
    mana(b);
    b.game.priorityPlayer = 0;
    expect(legalActions(b.game, 0).filter((a) => a.source === end.id && a.kind === ActionKind.CAST_SPELL)).toEqual([]);
  });
  it("Harsh Mentor and Runic Armasaur: an opponent's ability, unless it makes mana", () => {
    const b = mainPhase();
    b.play("Harsh Mentor");
    b.play("Runic Armasaur");
    const hand = player(b.game, 0).hand.length;
    aim(b, [], 0, YES);
    const pinger = b.play("Prodigal Pyromancer", 1);
    const elves = b.play("Llanowar Elves", 1);
    useOnly(b, pinger, [[playerTarget(0)]], 1);
    resolveAll(b);
    expect(life(b)).toEqual([39, 38]);
    expect(player(b.game, 0).hand.length).toBe(hand + 1);
    b.game.priorityPlayer = 1;
    const [tap] = legalActions(b.game, 1).filter((a) => a.source === elves.id && a.kind === ActionKind.ACTIVATE_MANA_ABILITY);
    expect(perform(b.game, 1, tap!)).toBe(true);
    resolveAll(b);
    expect(life(b)[1]).toBe(38);
  });
  it("Commander's Insignia: nothing without a commander cast", () => {
    const b = mainPhase();
    b.play("Commander's Insignia");
    expect(size(b, b.play("Grizzly Bears"))).toEqual([2, 2]);
    expect(onBoard(b, "Commander's Insignia")).toBeDefined();
  });
});

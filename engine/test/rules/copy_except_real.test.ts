/**
 * Copies with exceptions (CR 707.9), copies of copies (CR 707.3), values
 * fixed as they are copied (CR 707.2b) and copies that end; and what each
 * mode of a spree or tiered spell costs (CR 702.172a, 702.183a).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument, Effect } from "../../src/ir";
import { CardType, Color, Phase, Step, Supertype, Zone } from "../../src/kernel/enums";
import { event, EventKind } from "../../src/kernel/events";
import { player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { poolTotal } from "../../src/rules/mana/pool";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { emit } from "../../src/rules/emit";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { addRealDocuments, RealBoard } from "./real_cards";
import CARDS from "./copy_except_cards.json";
import SPREE from "./spree_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);
addRealDocuments(SPREE as unknown as CardDocument[]);

function board(players = 2): RealBoard {
  const b = new RealBoard(players);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  return b;
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (!b.game.gameOver && b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
const named = (b: RealBoard, name: string): GameObject[] =>
  b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => b.chars(o).name === name);
const look = (b: RealBoard, o: GameObject): unknown[] => {
  const c = b.chars(o);
  return [c.name, c.power, c.toughness];
};
/** Enters as a copy of `of`. */
function enterCopying(b: RealBoard, name: string, of: GameObject): GameObject {
  setAgent(b.game, 0, { chooseCopyTarget: () => of } as never);
  const obj = b.hand(name);
  moveObject(b.game, obj, Zone.BATTLEFIELD);
  settle(b.game);
  return b.game.objects.get(b.game.battlefield[b.game.battlefield.length - 1]!)!;
}
function activate(b: RealBoard, source: GameObject, target: GameObject, mana = 0, words = ""): void {
  if (mana > 0) addMana(player(b.game, 0).manaPool, manaKind(0), mana);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === source.id && String(b.chars(source).abilities[a.abilityIndex]?.text ?? "").includes(words))!;
  expect(perform(b.game, 0, { ...act, targets: [[target.id]] })).toBe(true);
  resolveAll(b);
}

describe("copies (CR 707)", () => {
  it("a Clone of a Clone of a bear is a bear, and stays one when the first is gone (CR 707.2b, 707.3)", () => {
    const b = board();
    const bear = b.play("Grizzly Bears", 1);
    const first = enterCopying(b, "Clone", bear);
    expect(look(b, first)).toEqual(["Grizzly Bears", 2, 2]);
    const second = enterCopying(b, "Clone", first);
    expect(look(b, second)).toEqual(["Grizzly Bears", 2, 2]);
    moveObject(b.game, first, Zone.GRAVEYARD);
    moveObject(b.game, bear, Zone.GRAVEYARD);
    settle(b.game);
    expect(look(b, second)).toEqual(["Grizzly Bears", 2, 2]);
  });

  it("Mirage Mirror is a copy until end of turn only", () => {
    const b = board();
    const bear = b.play("Grizzly Bears", 1);
    const mirror = b.play("Mirage Mirror");
    activate(b, mirror, bear, 2);
    expect(look(b, mirror)).toEqual(["Grizzly Bears", 2, 2]);
    b.game.continuousEffects = b.game.continuousEffects.filter((ce) => ce.duration !== 1);
    b.game.epoch += 1;
    expect(b.game.continuousEffects).toEqual([]);
    expect(b.chars(mirror).name).toBe("Mirage Mirror");
  });

  it("Thespian's Stage keeps the ability, and can copy again (CR 707.9a)", () => {
    const b = board();
    const [forest, island] = [b.play("Forest", 1), b.play("Island", 1)];
    const stage = b.play("Thespian's Stage");
    activate(b, stage, forest, 2, "becomes a copy");
    expect(b.chars(stage).name).toBe("Forest");
    expect(b.chars(stage).typeLine.subtypes).toEqual(["Forest"]);
    stage.tapped = false;
    activate(b, stage, island, 2, "becomes a copy");
    expect(b.chars(stage).name).toBe("Island");
    expect(b.chars(stage).abilities.filter((a) => String(a.text).includes("becomes a copy"))).toHaveLength(1);
  });

  it("Kiki-Jiki: a token with haste, sacrificed at the next end step", () => {
    const b = board();
    const bear = b.play("Grizzly Bears");
    activate(b, b.play("Kiki-Jiki, Mirror Breaker"), bear);
    const token = named(b, "Grizzly Bears").find((o) => o.id !== bear.id)!;
    expect([hasKeyword(b.chars(token), "Haste"), hasKeyword(b.chars(bear), "Haste")]).toEqual([true, false]);
    b.game.phase = Phase.ENDING;
    b.game.step = Step.END_STEP;
    emit(b.game, event(EventKind.END_STEP, { player: 0 }));
    resolveAll(b);
    expect(named(b, "Grizzly Bears").map((o) => o.id)).toEqual([bear.id]);
  });

  it("Helm of the Host: the token of a legend isn't legendary, so both stay", () => {
    const b = board();
    const dog = b.play("Isamaru, Hound of Konda");
    const helm = b.play("Helm of the Host");
    helm.attachedTo = dog.id;
    dog.attachments.push(helm.id);
    b.game.epoch += 1;
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.BEGINNING_OF_COMBAT;
    emit(b.game, event(EventKind.PHASE_BEGAN, { player: 0, amount: Phase.COMBAT }));
    resolveAll(b);
    const both = named(b, "Isamaru, Hound of Konda");
    expect(both.map((o) => [(b.chars(o).typeLine.supertypes & Supertype.LEGENDARY) !== 0, hasKeyword(b.chars(o), "Haste")])).toEqual([[true, false], [false, true]]);
  });

  it("God-Pharaoh's Gift: a 4/4 black Zombie and no other creature type, changeling or not (CR 205.1a, 707.9d)", () => {
    const b = board();
    b.play("God-Pharaoh's Gift");
    const card = b.graveyard("Universal Automaton");
    setAgent(b.game, 0, { chooseOptional: () => true, chooseTargets: () => [[card.id]] });
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.BEGINNING_OF_COMBAT;
    emit(b.game, event(EventKind.PHASE_BEGAN, { player: 0, amount: Phase.COMBAT }));
    resolveAll(b);
    const [token] = named(b, "Universal Automaton");
    const c = b.chars(token!);
    expect([c.power, c.toughness, c.colors, c.typeLine.subtypes, c.typeLine.types]).toEqual([4, 4, Color.BLACK, ["Zombie"], CardType.ARTIFACT | CardType.CREATURE]);
    expect(hasKeyword(b.chars(token!), "Changeling")).toBe(false);
  });

  it("the rulebook's examples: Quicksilver Gargantuan as Tarmogoyf is 7/7, Copy Artifact as Juggernaut an enchantment too (CR 707.9b, d)", () => {
    const b = board();
    b.graveyard("Shock");
    const goyf = b.play("Tarmogoyf", 1);
    const big = enterCopying(b, "Quicksilver Gargantuan", goyf);
    expect(look(b, big)).toEqual(["Tarmogoyf", 7, 7]);
    const copied = enterCopying(b, "Copy Artifact", b.play("Juggernaut", 1));
    expect(look(b, copied)).toEqual(["Juggernaut", 5, 3]);
    expect(b.chars(copied).typeLine.types).toBe(CardType.ARTIFACT | CardType.CREATURE | CardType.ENCHANTMENT);
    expect(b.chars(enterCopying(b, "Clone", copied)).typeLine.types).toBe(CardType.ARTIFACT | CardType.CREATURE | CardType.ENCHANTMENT);
  });

  it("Phantasmal Image is an Illusion too, sacrificed when it's targeted", () => {
    const b = board();
    const bear = b.play("Grizzly Bears", 1);
    const image = enterCopying(b, "Phantasmal Image", bear);
    expect(b.chars(image).typeLine.subtypes).toEqual(["Bear", "Illusion"]);
    emit(b.game, event(EventKind.TARGETED, { objectId: image.id, source: bear.id, player: 1 }));
    resolveAll(b);
    expect(b.game.battlefield).toEqual([bear.id]);
  });
});

describe("spree and tiered: each mode has its price", () => {
  /** Casts with these modes; the generic mana left of `mana`, or null where it can't be cast. */
  function cast(b: RealBoard, name: string, picks: number[], colour: number, coloured: number, mana: number, targets: () => number[][] = () => []): number | null {
    const spell = b.hand(name);
    addMana(player(b.game, 0).manaPool, manaKind(colour), coloured);
    addMana(player(b.game, 0).manaPool, manaKind(0), mana);
    setAgent(b.game, 0, { chooseModes: (_g: Game, _p: number, _s: number, _o: [number, Effect, number][]) => picks, chooseTargets: targets } as never);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === spell.id);
    if (act === undefined || !perform(b.game, 0, act)) return null;
    resolveAll(b);
    return poolTotal(player(b.game, 0).manaPool);
  }

  it("Requisition Raid ({W}, +{1} a mode): two modes cost {1}{1}{W} and both happen", () => {
    const b = board();
    const [ring, picture] = [b.play("Juggernaut", 1), b.play("Copy Artifact", 1)];
    expect(cast(b, "Requisition Raid", [0, 1], Color.WHITE, 1, 3, () => [[ring.id], [picture.id]])).toBe(1);
    expect(b.game.battlefield).toEqual([]);
  });

  it("can't be cast for the mana cost alone (CR 702.172a), nor for a mode with no target", () => {
    const b = board();
    b.play("Juggernaut", 1);
    expect(cast(b, "Requisition Raid", [0], Color.WHITE, 1, 0)).toBeNull();
  });

  it("Fire Magic ({R}; {0}, {2}, {5}): one mode, and its cost", () => {
    const b = board();
    b.play("Grizzly Bears", 1);
    expect(cast(b, "Fire Magic", [1], Color.RED, 1, 3)).toBe(1);
    expect(b.game.battlefield).toEqual([]);
  });
});

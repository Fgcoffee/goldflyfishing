/**
 * "For each opponent, ...", "for each creature destroyed this way, its
 * controller ...", "then draw that many cards", "discards all nonland cards"
 * (CR 601.2c, 608.2c, 701.9; F139-F141, all found by the ablation sweep).
 * Each was read right and did nothing, or did it once to the wrong player.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind, event } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { emit } from "../../src/rules/emit";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { addRealDocuments, RealBoard } from "./real_cards";
import DOCS from "./for_each_cards.json";

addRealDocuments(DOCS as unknown as CardDocument[]);

const COLOURS = [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN];

function board(players = 4): RealBoard {
  const b = new RealBoard(players);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  return b;
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
type Agent = Record<string, unknown>;
/** Casts it with this agent; the targets are one group per slot. */
function cast(b: RealBoard, name: string, targets: (GameObject | number)[][] = [], more: Agent = {}): void {
  const card = b.hand(name);
  for (const c of COLOURS) addMana(player(b.game, 0).manaPool, manaKind(c), 5);
  setAgent(b.game, 0, { chooseTargets: () => targets.map((g) => g.map((t) => (typeof t === "number" ? t : t.id))), ...more });
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(act, `${name} is castable`).toBeDefined();
  expect(perform(b.game, 0, act!)).toBe(true);
}
function library(b: RealBoard, who: number, ...names: string[]): GameObject[] {
  const cards = names.map((n) => moveObject(b.game, b.hand(n, who), Zone.LIBRARY));
  const p = player(b.game, who);
  p.library = [...cards.map((c) => c.id), ...p.library.filter((id) => !cards.some((c) => c.id === id))];
  return cards;
}
const nameOf = (b: RealBoard, id: number): string => b.chars(b.game.objects.get(id)!).name;
const controls = (b: RealBoard, who: number): string[] =>
  b.game.battlefield.filter((id) => b.game.objects.get(id)!.controller === who).map((id) => nameOf(b, id)).sort();
const inHand = (b: RealBoard, who: number): string[] => player(b.game, who).hand.map((id) => nameOf(b, id)).sort();
const inGraveyard = (b: RealBoard, who: number): string[] => player(b.game, who).graveyard.map((id) => nameOf(b, id)).sort();

describe('"for each opponent, up to one target ... that player controls" (CR 601.2c)', () => {
  it("Grasp of Fate has a target for each opponent, and exiles all of them", () => {
    const b = board();
    const theirs = [1, 2, 3].map((p) => b.play("Grizzly Bears", p));
    b.play("Grizzly Bears", 0);
    let offered: readonly (readonly number[])[] = [];
    const chooseTargets = (_g: unknown, _p: number, _s: number, candidates: readonly (readonly number[])[]) => ((offered = candidates), candidates.map((c) => c.slice(0, 1)));
    setAgent(b.game, 0, { chooseTargets });
    const grasp = moveObject(b.game, b.hand("Grasp of Fate"), Zone.BATTLEFIELD);
    resolveAll(b);
    expect(offered).toEqual(theirs.map((o) => [o.id]));
    expect([1, 2, 3].map((p) => controls(b, p))).toEqual([[], [], []]);
    expect(controls(b, 0)).toEqual(["Grasp of Fate", "Grizzly Bears"]);
    moveObject(b.game, grasp, Zone.GRAVEYARD);
    resolveAll(b);
    expect([1, 2, 3].map((p) => controls(b, p))).toEqual([["Grizzly Bears"], ["Grizzly Bears"], ["Grizzly Bears"]]);
  });

  it("an opponent with nothing to target is passed over, and the others keep their own slots", () => {
    const b = board();
    b.play("Hill Giant", 1);
    b.play("Sol Ring", 3);
    cast(b, "Blatant Thievery", [], { chooseTargets: (_g: unknown, _p: number, _s: number, c: readonly (readonly number[])[]) => c.map((g) => g.slice(0, 1)) });
    resolveAll(b);
    expect(controls(b, 0)).toEqual(["Hill Giant", "Sol Ring"]);
  });

  it("can't be cast with nothing to target anywhere", () => {
    const b = board();
    b.play("Hill Giant", 0);
    const card = b.hand("Blatant Thievery");
    for (const c of COLOURS) addMana(player(b.game, 0).manaPool, manaKind(c), 5);
    expect(legalActions(b.game, 0).some((a) => a.source === card.id && a.kind === ActionKind.CAST_SPELL)).toBe(false);
  });

  it("a player who left in response takes only their own slot with them", () => {
    const b = board();
    const [one, two, three] = [1, 2, 3].map((p) => b.play("Hill Giant", p)) as [GameObject, GameObject, GameObject];
    cast(b, "Blatant Thievery", [[one], [two], [three]]);
    player(b.game, 1).hasLost = true;
    resolveAll(b);
    expect([two, three].map((o) => o.controller)).toEqual([0, 0]);
    expect(one.controller).toBe(1);
  });

  it("Mass Mutiny untaps and hastens every creature it took", () => {
    const b = board();
    const theirs = [1, 2, 3].map((p) => b.play("Hill Giant", p));
    const mine = b.play("Air Elemental", 0);
    for (const o of [...theirs, mine]) o.tapped = true;
    cast(b, "Mass Mutiny", theirs.map((o) => [o]));
    resolveAll(b);
    expect(theirs.map((o) => [o.controller, o.tapped])).toEqual([[0, false], [0, false], [0, false]]);
    for (const o of theirs) expect(b.chars(o).abilities.some((a) => /haste/i.test(a.text ?? "") || a.keyword === "Haste")).toBe(true);
    expect(mine.tapped).toBe(true);
  });
});

describe('"for each creature destroyed this way, its controller ..." (CR 608.2c)', () => {
  it("March of Souls gives each controller a Spirit for each of theirs", () => {
    const b = board(3);
    b.play("Grizzly Bears", 0);
    b.play("Grizzly Bears", 1);
    b.play("Hill Giant", 1);
    cast(b, "March of Souls");
    resolveAll(b);
    expect([0, 1, 2].map((p) => controls(b, p))).toEqual([["Spirit Token"], ["Spirit Token", "Spirit Token"], []]);
  });

  it("Hour of Need gives each controller theirs", () => {
    const b = board(3);
    const targets = [b.play("Grizzly Bears", 0), b.play("Hill Giant", 1), b.play("Grizzly Bears", 2)];
    cast(b, "Hour of Need", [targets]);
    resolveAll(b);
    expect([0, 1, 2].map((p) => controls(b, p))).toEqual([["Sphinx Token"], ["Sphinx Token"], ["Sphinx Token"]]);
  });

  it("Culmination of Studies counts the exiled cards each time, not the Treasures it made", () => {
    const b = board(2);
    library(b, 0, "Forest", "Island", "Divination", "Shock", "Hill Giant", "Grizzly Bears", "Grizzly Bears");
    const card = b.hand("Culmination of Studies");
    for (const c of COLOURS) addMana(player(b.game, 0).manaPool, manaKind(c), 5);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
    expect(perform(b.game, 0, { ...act, xValue: 5 })).toBe(true);
    resolveAll(b);
    expect(controls(b, 0)).toEqual(["Treasure Token", "Treasure Token"]);
    expect(inHand(b, 0)).toEqual(["Grizzly Bears"]);
    expect(player(b.game, 1).life).toBe(38);
  });
});

describe('"for each token you control, create a token that\'s a copy of it"', () => {
  it("Second Harvest copies each of them once", () => {
    const b = board(2);
    cast(b, "Raise the Alarm");
    resolveAll(b);
    cast(b, "Second Harvest");
    resolveAll(b);
    expect(controls(b, 0)).toEqual(["Soldier Token", "Soldier Token", "Soldier Token", "Soldier Token"]);
  });

  it("Clone Legion targets a player and copies that player's creatures", () => {
    const b = board(3);
    b.play("Hill Giant", 1);
    b.play("Grizzly Bears", 2);
    b.play("Air Elemental", 2);
    b.play("Sol Ring", 2);
    cast(b, "Clone Legion", [[playerTarget(2)]]);
    resolveAll(b);
    expect(controls(b, 0)).toEqual(["Air Elemental", "Grizzly Bears"]);
  });
});

describe("a number each player has of their own", () => {
  it("Nature's Resurgence: each draws for their own graveyard", () => {
    const b = board(2);
    b.graveyard("Grizzly Bears", 0);
    b.graveyard("Hill Giant", 1);
    b.graveyard("Grizzly Bears", 1);
    b.graveyard("Shock", 1);
    for (const p of [0, 1]) library(b, p, "Forest", "Forest", "Forest");
    cast(b, "Nature's Resurgence");
    resolveAll(b);
    expect([0, 1].map((p) => player(b.game, p).hand.length)).toEqual([1, 2]);
  });

  it("Waiting in the Weeds: each makes a Cat for each of their own untapped Forests", () => {
    const b = board(2);
    b.play("Forest", 0).tapped = true;
    b.play("Forest", 0);
    b.play("Forest", 1);
    b.play("Forest", 1);
    cast(b, "Waiting in the Weeds");
    resolveAll(b);
    expect([0, 1].map((p) => controls(b, p).filter((n) => n === "Cat Token").length)).toEqual([1, 2]);
  });

  it("Overwhelming Forces draws for the creatures the target opponent lost", () => {
    const b = board(3);
    b.play("Grizzly Bears", 1);
    b.play("Grizzly Bears", 2);
    b.play("Hill Giant", 2);
    library(b, 0, "Forest", "Forest", "Forest");
    cast(b, "Overwhelming Forces", [[playerTarget(2)]]);
    resolveAll(b);
    expect([1, 2].map((p) => controls(b, p))).toEqual([["Grizzly Bears"], []]);
    expect(inHand(b, 0)).toEqual(["Forest", "Forest"]);
  });
});

describe('"that many" is what the instruction before it did (CR 608.2c)', () => {
  it("Hellion Eruption makes a Hellion for each creature sacrificed", () => {
    const b = board(2);
    b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 0);
    b.play("Hill Giant", 1);
    cast(b, "Hellion Eruption");
    resolveAll(b);
    expect([0, 1].map((p) => controls(b, p))).toEqual([["Hellion Token", "Hellion Token"], ["Hill Giant"]]);
  });

  it("God-Eternal Bontu draws for the permanents given up, none if none", () => {
    for (const gives of [0, 2]) {
      const b = board(2);
      const three = ["Forest", "Sol Ring", "Hill Giant"].map((n) => b.play(n, 0));
      library(b, 0, "Island", "Island", "Island", "Island");
      setAgent(b.game, 0, { chooseObjects: () => three.slice(0, gives) });
      moveObject(b.game, b.hand("God-Eternal Bontu"), Zone.BATTLEFIELD);
      resolveAll(b);
      expect(player(b.game, 0).hand.length).toBe(gives);
      expect(controls(b, 0)).toHaveLength(4 - gives);
    }
  });

  it("Horrid Shadowspinner discards as many as it drew", () => {
    const b = board(2);
    const spinner = b.play("Horrid Shadowspinner", 0);
    library(b, 0, "Island", "Island", "Island", "Island", "Island");
    b.hand("Shock");
    emit(b.game, event(EventKind.ATTACKS, { objectId: spinner.id, player: 0 }));
    resolveAll(b);
    const drawn = b.chars(spinner).power!;
    expect(inGraveyard(b, 0)).toHaveLength(drawn);
    expect(inHand(b, 0)).toHaveLength(1);
  });

  it('a "that many" about the event is left alone by "sacrifice it" (RMS Titanic)', () => {
    const b = board(2);
    const ship = b.play("RMS Titanic", 0);
    dealDamage(b.game, 1, 4, { source: ship.id, sourceController: 0, combat: true });
    resolveAll(b);
    expect(controls(b, 0)).toEqual(["Treasure Token", "Treasure Token", "Treasure Token", "Treasure Token"]);
  });

  it("Laquatus's Creativity: draws what they held, and discards that many", () => {
    const b = board(2);
    ["Shock", "Forest", "Hill Giant"].forEach((n) => b.hand(n, 1));
    library(b, 1, "Island", "Island", "Island", "Island");
    cast(b, "Laquatus's Creativity", [[playerTarget(1)]]);
    resolveAll(b);
    expect(inHand(b, 1)).toHaveLength(3);
    expect(inGraveyard(b, 1)).toHaveLength(3);
  });
});

describe("described discards (CR 701.9)", () => {
  it("Amnesia: the player targeted discards every nonland card; the caster nothing", () => {
    const b = board(3);
    ["Shock", "Forest", "Hill Giant", "Island"].forEach((n) => b.hand(n, 2));
    b.hand("Hill Giant", 1);
    b.hand("Shock", 0);
    cast(b, "Amnesia", [[playerTarget(2)]]);
    resolveAll(b);
    expect([0, 1, 2].map((p) => inHand(b, p))).toEqual([["Shock"], ["Hill Giant"], ["Forest", "Island"]]);
    expect(inGraveyard(b, 2)).toEqual(["Hill Giant", "Shock"]);
  });

  it('"you may discard a creature card" isn\'t offered without one', () => {
    for (const held of ["Shock", "Hill Giant"]) {
      const b = board(2);
      const ninja = b.play("Dokuchi Silencer", 0);
      const victim = b.play("Air Elemental", 1);
      b.hand(held, 0);
      setAgent(b.game, 0, { chooseOptional: () => true, chooseTargets: () => [[victim.id]] });
      dealDamage(b.game, 1, 2, { source: ninja.id, sourceController: 0, combat: true });
      resolveAll(b);
      expect(inHand(b, 0)).toEqual(held === "Shock" ? ["Shock"] : []);
      expect(controls(b, 1)).toEqual(held === "Shock" ? ["Air Elemental"] : []);
    }
  });

  it('"discard up to two cards, then draw that many" is the player\'s number', () => {
    for (const gives of [0, 1, 2]) {
      const b = board(2);
      const held = ["Shock", "Forest", "Hill Giant"].map((n) => b.hand(n, 0));
      library(b, 0, "Island", "Island", "Island");
      cast(b, "Cathartic Pyre", [], { chooseModes: () => [1], chooseObjects: () => held.slice(0, gives) });
      resolveAll(b);
      expect(inHand(b, 0).filter((n) => n === "Island")).toHaveLength(gives);
      expect(inHand(b, 0)).toHaveLength(3);
    }
  });
});

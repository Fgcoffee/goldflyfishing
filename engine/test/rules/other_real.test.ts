/**
 * What "other" and "this way" are about, with the real cards: "other" is
 * other than what the spell just named (CR 608.2c) or, in "for each other",
 * than the object being counted for; "a creature card milled this way" is
 * picked from what was milled (CR 608.2d); "it" is the manifested card.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { combatOf } from "../../src/rules/match/matching";
import { event, EventKind } from "../../src/kernel/events";
import { emit } from "../../src/rules/emit";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import OTHER_CARDS from "./other_cards.json";
import { addRealDocuments, RealBoard } from "./real_cards";

addRealDocuments(OTHER_CARDS as unknown as CardDocument[]);

interface Said {
  targets?: readonly GameObject[];
  mode?: number;
  x?: number;
  face?: number;
  /** A player to target instead. */
  player?: number;
}

function board(): RealBoard {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  return b;
}
function library(b: RealBoard, ...topmostLast: string[]): GameObject[] {
  return topmostLast.map((name) => moveObject(b.game, b.hand(name, 0), Zone.LIBRARY, { toTop: true }));
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
function act(b: RealBoard, source: GameObject, said: Said = {}, ability = -1): void {
  const targets = said.targets ?? [];
  setAgent(b.game, 0, {
    chooseTargets: (_g: Game, _p: number, _s: number, groups: readonly (readonly number[])[]) =>
      groups.map((group, i) => (said.player !== undefined && group.includes(playerTarget(said.player)) ? [playerTarget(said.player)] : targets[i] !== undefined && group.includes(targets[i]!.id) ? [targets[i]!.id] : group.slice(0, 1))),
    chooseModes: () => [said.mode ?? 0],
    chooseObjects: (_g: Game, _p: number, _e: unknown, candidates: GameObject[], count: number) => candidates.slice(0, count),
  });
  for (const c of [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN]) addMana(player(b.game, 0).manaPool, manaKind(c), 14);
  const found = legalActions(b.game, 0).find(
    (a) =>
      a.source === source.id &&
      (ability < 0 ? a.kind === ActionKind.CAST_SPELL && a.faceIndex === (said.face ?? 0) : a.kind === ActionKind.ACTIVATE_ABILITY && a.abilityIndex === ability),
  );
  expect(found).toBeDefined();
  expect(perform(b.game, 0, said.x === undefined ? found! : { ...found!, xValue: said.x })).toBe(true);
  resolveAll(b);
}
const size = (b: RealBoard, o: GameObject): string => `${characteristicsOf(b.game, o).power}/${characteristicsOf(b.game, o).toughness}`;
const nameOf = (b: RealBoard, id: number): string => characteristicsOf(b.game, b.game.objects.get(id)!).name;
const inPlay = (b: RealBoard, who = 0): string[] =>
  b.game.battlefield.filter((id) => b.game.objects.get(id)!.controller === who).map((id) => nameOf(b, id)).sort();
const inHand = (b: RealBoard): string[] => player(b.game, 0).hand.map((id) => nameOf(b, id)).sort();
const inGraveyard = (b: RealBoard): string[] => player(b.game, 0).graveyard.map((id) => nameOf(b, id)).sort();

describe("other than what the spell just named (CR 608.2c)", () => {
  it("destroys all creatures but the tokens it made", () => {
    for (const [name, made] of [["Martial Coup", "Soldier"], ["White Sun's Twilight", "Phyrexian Mite"]] as const) {
      const b = board();
      b.play("Grizzly Bears", 0);
      b.play("Hill Giant", 1);
      act(b, b.hand(name), { x: 5 });
      expect(inPlay(b)).toHaveLength(5);
      expect(new Set(inPlay(b).map((n) => n.replace(" Token", "")))).toEqual(new Set([made]));
      expect(inPlay(b, 1)).toEqual([]);
    }
  });

  it("gives the target its own bonus and not the others'", () => {
    for (const [name, target, other] of [["Exhilarating Elocution", "4/4", "4/4"], ["Phalanx Tactics", "4/3", "4/4"]] as const) {
      const b = board();
      const bears = b.play("Grizzly Bears");
      const giant = b.play("Hill Giant");
      act(b, b.hand(name), { targets: [bears] });
      expect([size(b, bears), size(b, giant)]).toEqual([target, other]);
    }
  });

  it("deals its damage to each other creature", () => {
    const b = board();
    b.play("Grizzly Bears");
    const giant = b.play("Hill Giant");
    b.play("Hill Giant", 1);
    act(b, b.hand("Nova Flame"), { targets: [giant], x: 1 });
    expect([inPlay(b), inPlay(b, 1)]).toEqual([["Hill Giant"], []]);
  });

  it("is other than the creature it put onto the battlefield, and than the one it chose", () => {
    const b = board();
    b.play("Grizzly Bears");
    b.play("Grizzly Bears", 1);
    act(b, b.hand("Too Greedily, Too Deep"), { targets: [b.graveyard("Hill Giant")] });
    expect([inPlay(b), inPlay(b, 1)]).toEqual([["Hill Giant"], []]);
  });

  it("is other than the tokens or group of the sentence before", () => {
    const b = board();
    act(b, b.hand("Command the Stage"));
    act(b, b.hand("Command the Stage"));
    const cadets = b.game.battlefield.map((id) => b.game.objects.get(id)!);
    expect(cadets.map((o) => size(b, o))).toEqual(["3/3", "2/2"]);
    const c = board();
    const giant = c.play("Hill Giant");
    act(c, c.hand("In Oketra's Name"));
    expect(size(c, giant)).toBe("4/4");
  });

  it("is other than the permanent sacrificed, though that is a new object in the graveyard (CR 400.7)", () => {
    const b = board();
    b.play("Grizzly Bears");
    act(b, b.hand("Deadly Brew"));
    expect(inHand(b)).toEqual([]);
    b.play("Grizzly Bears");
    act(b, b.hand("Deadly Brew"));
    expect(inHand(b)).toEqual(["Grizzly Bears"]);
  });
});

describe("for each other", () => {
  it("doesn't count the creature the bonus is for, on an Aura or for a group", () => {
    const b = board();
    const [bears, giant] = [b.play("Grizzly Bears"), b.play("Hill Giant")];
    act(b, b.hand("Bravado"), { targets: [bears] });
    expect(size(b, bears)).toBe("3/3");
    b.play("Isamaru, Hound of Konda");
    expect([size(b, bears), size(b, giant)]).toEqual(["4/4", "3/3"]);
    const c = board();
    c.play("Heroes' Podium");
    const dog = c.play("Isamaru, Hound of Konda");
    expect(size(c, dog)).toBe("2/2");
    const d = board();
    d.play("Sliver Legion");
    const muscle = d.play("Muscle Sliver");
    expect(size(d, muscle)).toBe("3/3");
  });
});

describe("this way", () => {
  it("puts counters on the manifested card", () => {
    const b = board();
    library(b, "Grizzly Bears", "Hill Giant");
    act(b, b.hand("Wildcall"), { x: 2 });
    const [made] = b.game.battlefield.map((id) => b.game.objects.get(id)!);
    expect([made!.faceDown !== null, size(b, made!)]).toEqual([true, "4/4"]);
  });

  it("puts each creature card milled onto the battlefield, and only those", () => {
    const b = board();
    library(b, "Shock", "Hill Giant", "Forest", "Grizzly Bears");
    b.graveyard("Silver Myr");
    act(b, b.hand("Random Encounter"));
    expect(inPlay(b)).toEqual(["Grizzly Bears", "Hill Giant"]);
    expect(inGraveyard(b)).toEqual(["Forest", "Random Encounter", "Shock", "Silver Myr"]);
  });

  it("returns a creature card milled this way, not another card", () => {
    const b = board();
    library(b, "Shock", "Hill Giant", "Forest", "Sol Ring", "Mountain");
    b.graveyard("Silver Myr");
    act(b, b.hand("Monster Manual // Zoological Study"), { face: 1 });
    expect(inHand(b)).toEqual(["Hill Giant"]);
  });

  it("puts one land card discarded this way onto the battlefield", () => {
    const b = board();
    for (const name of ["Shock", "Forest"]) b.hand(name, 1);
    act(b, b.hand("Mind Roots"), { player: 1 });
    expect([inPlay(b), player(b.game, 1).graveyard.map((id) => nameOf(b, id))]).toEqual([["Forest"], ["Shock"]]);
  });

  it("puts the cards it didn't reveal under the library and those it did where it says", () => {
    const b = board();
    library(b, "Sol Ring", "Shock", "Hill Giant", "Forest", "Mountain", "Grizzly Bears");
    act(b, b.hand("Zimone's Experiment"));
    expect([inHand(b), inPlay(b), player(b.game, 0).library.length]).toEqual([["Grizzly Bears"], ["Mountain"], 4]);
  });

  it("counts what was milled", () => {
    const b = board();
    library(b, "Shock", "Hill Giant", "Forest", "Grizzly Bears");
    act(b, b.hand("Gorging Vulture"));
    expect(player(b.game, 0).life).toBe(42);
  });
});

describe("the tokens a card describes (CR 111.4)", () => {
  const newest = (b: RealBoard): GameObject => b.game.objects.get(b.game.battlefield[b.game.battlefield.length - 1]!)!;
  const words = (b: RealBoard): [string, readonly string[], number] => {
    const c = characteristicsOf(b.game, newest(b));
    return [c.name, c.typeLine.subtypes, c.typeLine.supertypes];
  };

  it("have their types when they are of two colours", () => {
    const b = board();
    act(b, b.hand("Merrow Skyswimmer"));
    expect(words(b)).toEqual(["Merfolk Token", ["Merfolk"], 0]);
  });

  it("are named after all their types, or by the card", () => {
    const b = board();
    act(b, b.hand("Command the Stage"));
    expect(words(b)[0]).toBe("Cadet");
    act(b, b.hand("Minsc, Beloved Ranger"));
    expect(words(b)).toEqual(["Boo", ["Hamster"], 2]);
  });

  it("have a Vehicle's power and toughness when crewed (CR 301.7a)", () => {
    const b = board();
    act(b, b.hand("Setzer, Wandering Gambler"));
    const blackjack = newest(b);
    expect(words(b)[0]).toBe("The Blackjack");
    act(b, blackjack, {}, characteristicsOf(b.game, blackjack).abilities.findIndex((a) => (a as { text?: string }).text?.toLowerCase().includes("crew")));
    expect(size(b, blackjack)).toBe("3/3");
  });
});

describe("it, and that card", () => {
  it("is the permanent the sentence before was about", () => {
    const b = board();
    const trawler = b.play("Dream Trawler");
    b.hand("Forest");
    act(b, trawler, {}, characteristicsOf(b.game, trawler).abilities.findIndex((a) => (a as { text?: string }).text?.startsWith("Discard")));
    expect(trawler.tapped).toBe(true);
  });

  it("is the card milled, which may be played", () => {
    const b = board();
    b.graveyard("Mountain");
    library(b, "Shock", "Forest");
    const ark = b.play("Ark of Hunger");
    act(b, ark, {}, characteristicsOf(b.game, ark).abilities.findIndex((a) => (a as { text?: string }).text?.startsWith("{T}")));
    const lands = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.PLAY_LAND);
    expect(lands.map((a) => nameOf(b, a.source))).toEqual(["Forest"]);
  });

  it("counts the cards in the hand of the enchanted creature's controller", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 1);
    for (const name of ["Shock", "Forest", "Mountain"]) b.hand(name, 1);
    act(b, b.hand("Righteous Authority"), { targets: [bears] });
    expect(size(b, bears)).toBe("5/5");
  });
});

describe("tokens that enter attacking, and what can't be done", () => {
  it("attack the player their maker attacks (CR 508.4)", () => {
    const b = board();
    const hero = b.play("Hero of Bladehold");
    hero.summoningSick = false;
    setAgent(b.game, 0, { declareAttackers: () => new Map([[hero.id, 1]]) });
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    declareAttackers(b.game);
    resolveAll(b);
    const soldiers = b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => nameOf(b, o.id) === "Soldier Token");
    expect(soldiers).toHaveLength(2);
    expect(soldiers.every((o) => o.tapped)).toBe(true);
    expect(soldiers.map((o) => combatOf(b.game)?.attacking.get(o.id))).toEqual([1, 1]);
  });

  it.each([0, 1])("a player with no creature hasn't sacrificed one (CR 608.2d): %i there", (creatures) => {
    const b = board();
    b.play("Pillar Tombs of Aku");
    if (creatures > 0) b.play("Grizzly Bears", 1);
    const before = player(b.game, 1).life;
    b.game.activePlayer = 1;
    b.game.phase = Phase.BEGINNING;
    b.game.step = Step.UPKEEP;
    emit(b.game, event(EventKind.UPKEEP, { player: 1 }));
    resolveAll(b);
    expect(inPlay(b, 1)).toEqual([]);
    expect([before - player(b.game, 1).life, inPlay(b).length > 0]).toEqual(creatures > 0 ? [0, true] : [5, false]);
  });
});

describe("the player a trigger names, in its condition and its effect", () => {
  /** Player 1's turn begins the step `kind`, everything waiting for it resolving. */
  function theirs(b: RealBoard, kind: EventKind): void {
    b.game.activePlayer = 1;
    b.game.phase = kind === EventKind.UPKEEP ? Phase.BEGINNING : Phase.ENDING;
    b.game.step = kind === EventKind.UPKEEP ? Step.UPKEEP : Step.END_STEP;
    emit(b.game, event(kind, { player: 1 }));
    resolveAll(b);
  }
  const lost = (b: RealBoard, who = 1): number => 40 - player(b.game, who).life;
  function even(b: RealBoard): RealBoard {
    for (const p of b.game.players) p.life = 40;
    return b;
  }

  it("deals damage to them, not to an object (CR 603.2)", () => {
    const b = even(board());
    b.play("Roiling Vortex");
    b.play("Razorkin Needlehead");
    theirs(b, EventKind.UPKEEP);
    expect([lost(b, 0), lost(b, 1)]).toEqual([0, 1]);
    emit(b.game, event(EventKind.DREW_CARD, { player: 1 }));
    resolveAll(b);
    expect([lost(b, 0), lost(b, 1)]).toEqual([0, 2]);
  });

  it.each([
    [2, 3],
    [3, 0],
  ])("Lavaborn Muse asks after that player's hand (CR 603.4): %i cards, %i damage", (cards, damage) => {
    const b = even(board());
    b.play("Lavaborn Muse");
    for (let i = 0; i < cards; i += 1) b.hand("Shock", 1);
    for (let i = 0; i < 5; i += 1) b.hand("Shock", 0);
    theirs(b, EventKind.UPKEEP);
    expect(lost(b)).toBe(damage);
  });

  it.each([
    [2, 0],
    [1, 2],
  ])("Furnace Punisher spares a player with two basic lands: %i lands, %i damage", (lands, damage) => {
    const b = even(board());
    b.play("Furnace Punisher");
    for (let i = 0; i < lands; i += 1) b.play("Forest", 1);
    theirs(b, EventKind.UPKEEP);
    expect(lost(b)).toBe(damage);
  });

  it.each([
    [3, 1],
    [2, 0],
  ])("Keeper of the Accord compares that player's creatures with yours: %i of theirs, %i Soldiers", (creatures, soldiers) => {
    const b = board();
    b.play("Keeper of the Accord");
    b.play("Grizzly Bears");
    for (let i = 0; i < creatures; i += 1) b.play("Grizzly Bears", 1);
    theirs(b, EventKind.END_STEP);
    expect(inPlay(b).filter((n) => n === "Soldier Token")).toHaveLength(soldiers);
  });

  it.each([
    [2, true],
    [3, false],
  ])("Reaper of Night asks after the player it attacks (CR 508.5): %i cards, flying %s", (cards, flying) => {
    const b = board();
    const reaper = b.play("Reaper of Night // Harvest Fear");
    reaper.summoningSick = false;
    for (let i = 0; i < cards; i += 1) b.hand("Shock", 1);
    for (let i = 0; i < 5; i += 1) b.hand("Shock", 0);
    setAgent(b.game, 0, { declareAttackers: () => new Map([[reaper.id, 1]]) });
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    declareAttackers(b.game);
    resolveAll(b);
    expect(hasKeyword(characteristicsOf(b.game, reaper), "Flying")).toBe(flying);
  });

  it("reads a card's own power where it says its name (Halana and Alena)", () => {
    const b = board();
    b.play("Halana and Alena, Partners");
    const bears = b.play("Grizzly Bears");
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.BEGINNING_OF_COMBAT;
    setAgent(b.game, 0, {});
    emit(b.game, event(EventKind.PHASE_BEGAN, { player: 0, amount: Phase.COMBAT }));
    resolveAll(b);
    expect(size(b, bears)).toBe("4/4");
  });
});

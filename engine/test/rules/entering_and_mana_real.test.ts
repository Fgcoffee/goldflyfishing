/** Counters given to what enters (CR 614.1c, 614.12), and what mana does when it is spent (CR 106.6), on real cards. */
import { describe, expect, test } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { CardType, Zone } from "../../src/kernel/enums";
import { createObject, player } from "../../src/kernel/game";
import { type GameObject, ObjectKind } from "../../src/kernel/gameobject";
import { EventKind } from "../../src/kernel/events";
import { playerTarget } from "../../src/kernel/ids";
import { dealDamage } from "../../src/rules/cr100_game_concepts/actions";
import { createTokens } from "../../src/rules/cr100_game_concepts/tokens";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { legalActions } from "../../src/rules/legality";
import { activate, cast, dies, enter, fire, life, mainPhase, onBoard, resolveAll, size } from "./play_util";
import { setAgent } from "./agent_util";
import { addRealDocuments, realCard, type RealBoard } from "./real_cards";
import cards from "./entering_and_mana_cards.json";

addRealDocuments(cards as never);

const plus = (o: GameObject | undefined): number => o?.counters.get("+1/+1") ?? 0;
const now = (b: RealBoard, o: GameObject): GameObject => {
  let at = o;
  while (at.supersededBy && b.game.objects.has(at.supersededBy)) at = b.game.objects.get(at.supersededBy)!;
  return at;
};
/** Cast this card with nothing but what the player's permanents make. */
function castFromLands(b: RealBoard, card: GameObject, pid = 0): boolean {
  setAgent(b.game, pid, {});
  b.game.priorityPlayer = pid;
  const action = legalActions(b.game, pid).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  return action !== undefined && perform(b.game, pid, action);
}
/** Activate this permanent's nth mana ability, leaving its mana in the pool. */
function tapFor(b: RealBoard, from: GameObject, nth = 0, pid = 0): void {
  b.game.priorityPlayer = pid;
  const action = legalActions(b.game, pid).filter((a) => a.kind === ActionKind.ACTIVATE_MANA_ABILITY && a.source === from.id)[nth]!;
  expect(perform(b.game, pid, action)).toBe(true);
}

describe("enters with additional counters", () => {
  test("Giada: one for each Angel already there, not the one entering, and not her own", () => {
    const b = mainPhase();
    const giada = enter(b, "Giada, Font of Hope");
    expect(plus(giada)).toBe(0);
    const first = enter(b, "Serra Angel");
    expect(plus(first)).toBe(1);
    const second = enter(b, "Serra Angel");
    expect(plus(second)).toBe(2);
    expect(plus(enter(b, "Grizzly Bears"))).toBe(0);
    expect(plus(enter(b, "Serra Angel", [], 1))).toBe(0);
  });

  test("its counters are there as it enters, and Hardened Scales adds to them", () => {
    const b = mainPhase();
    enter(b, "Giada, Font of Hope");
    enter(b, "Hardened Scales");
    expect(plus(enter(b, "Serra Angel"))).toBe(2);
  });

  test("Bard Class: legendary creatures only", () => {
    const b = mainPhase();
    enter(b, "Bard Class");
    expect(plus(enter(b, "Giada, Font of Hope"))).toBe(1);
    expect(plus(enter(b, "Grizzly Bears"))).toBe(0);
  });

  test("Vampire Socialite: only once an opponent has lost life this turn", () => {
    const b = mainPhase();
    enter(b, "Vampire Socialite");
    expect(plus(enter(b, "Vampire of the Dire Moon"))).toBe(0);
    dealDamage(b.game, 1, 1);
    resolveAll(b);
    expect(plus(enter(b, "Vampire of the Dire Moon"))).toBe(1);
  });

  test("Gev: one for each opponent who lost life", () => {
    const b = mainPhase(4);
    enter(b, "Gev, Scaled Scorch");
    dealDamage(b.game, 1, 1);
    dealDamage(b.game, 3, 2);
    dealDamage(b.game, 3, 2);
    dealDamage(b.game, 0, 2);
    resolveAll(b);
    expect(plus(enter(b, "Grizzly Bears"))).toBe(2);
  });

  test("Zameck Guildmage: for the rest of the turn, twice over if activated twice", () => {
    const b = mainPhase();
    const mage = enter(b, "Zameck Guildmage");
    expect(activate(b, mage)).toBe(true);
    expect(activate(b, mage)).toBe(true);
    const bears = enter(b, "Grizzly Bears");
    expect(plus(bears)).toBe(2);
    expect(size(b, bears)).toEqual([4, 4]);
    expect(plus(enter(b, "Grizzly Bears", [], 1))).toBe(0);
  });

  test("Bioengineered Future: for each land that came in this turn", () => {
    const b = mainPhase();
    enter(b, "Bioengineered Future");
    enter(b, "Forest");
    enter(b, "Forest");
    expect(plus(enter(b, "Grizzly Bears"))).toBe(2);
  });

  test("Coin of Mastery and Kalain: for each mana an artifact or a Treasure paid", () => {
    const b = mainPhase();
    enter(b, "Coin of Mastery");
    const ring = enter(b, "Sol Ring");
    tapFor(b, ring);
    const automaton = b.hand("Grizzly Bears", 0);
    enter(b, "Forest");
    expect(castFromLands(b, automaton)).toBe(true);
    resolveAll(b);
    expect(plus(onBoard(b, "Grizzly Bears"))).toBe(1);

    const c = mainPhase();
    enter(c, "Kalain, Reclusive Painter"); // and a Treasure
    enter(c, "Forest");
    expect(castFromLands(c, c.hand("Grizzly Bears", 0))).toBe(true);
    resolveAll(c);
    expect(plus(onBoard(c, "Grizzly Bears"))).toBe(1);
    enter(c, "Forest");
    enter(c, "Forest");
    expect(castFromLands(c, c.hand("Serra Angel", 0))).toBe(false);
  });

  test("what made the mana is known where a card asks (CR 106.3): a Treasure for Hired Hexblade, Caves for Bat Colony", () => {
    const b = mainPhase();
    const swamp = b.play("Swamp", 0);
    createTokens(b.game, { $: "TokenSpec", types: CardType.ARTIFACT, subtypes: ["Treasure"] } as never, 0);
    expect(castFromLands(b, b.hand("Hired Hexblade", 0))).toBe(true);
    resolveAll(b);
    expect(swamp.tapped).toBe(true);
    expect(life(b)[0]).toBe(39);
    const c = mainPhase();
    c.play("Swamp", 0);
    c.play("Swamp", 0);
    expect(castFromLands(c, c.hand("Hired Hexblade", 0))).toBe(true);
    resolveAll(c);
    expect(life(c)[0]).toBe(40);

    const d = mainPhase();
    d.play("Forest", 0);
    for (let i = 0; i < 2; i += 1) d.play("Hidden Courtyard", 0);
    expect(castFromLands(d, d.hand("Bat Colony", 0))).toBe(true);
    resolveAll(d);
    expect(d.game.battlefield.filter((id) => d.chars(d.game.objects.get(id)!).name.startsWith("Bat") && d.game.objects.get(id)!.kind === ObjectKind.TOKEN)).toHaveLength(2);
  });

  test("Curator Beastie: colorless creatures, tokens too", () => {
    const b = mainPhase();
    b.play("Curator Beastie", 0);
    expect(plus(enter(b, "Universal Automaton"))).toBe(2);
    expect(plus(enter(b, "Grizzly Bears"))).toBe(0);
    const [token] = createTokens(b.game, { $: "TokenSpec", types: CardType.CREATURE, subtypes: ["Thopter"], colors: 0, power: { $: "Value", constant: 1 }, toughness: { $: "Value", constant: 1 } } as never, 0);
    resolveAll(b);
    expect(plus(token)).toBe(2);
  });

  test("Canker Abomination: one for each creature the opponent it chose controls", () => {
    const b = mainPhase(3);
    b.play("Grizzly Bears", 0);
    b.play("Grizzly Bears", 1);
    for (let i = 0; i < 3; i += 1) b.play("Grizzly Bears", 2);
    expect(cast(b, "Canker Abomination", { more: { chooseQuality: () => 2 } })).toBe(true);
    expect(onBoard(b, "Canker Abomination")!.counters.get("-1/-1")).toBe(3);
  });
});

describe("what mana does when it is spent", () => {
  test("Generator Servant: haste for the creature it paid for, until end of turn", () => {
    const b = mainPhase();
    const servant = enter(b, "Generator Servant");
    servant.summoningSick = false;
    tapFor(b, servant);
    enter(b, "Forest");
    const bears = b.hand("Grizzly Bears", 0);
    expect(castFromLands(b, bears)).toBe(true);
    resolveAll(b);
    expect(hasKeyword(b.chars(now(b, bears)), "Haste")).toBe(true);
  });

  test("Arena of Glory: exerted for two, and its haste follows only the creature spell", () => {
    const b = mainPhase();
    b.play("Mountain", 0);
    const arena = b.play("Arena of Glory", 0);
    b.play("Mountain", 0);
    tapFor(b, arena, 1);
    expect(arena.tapped).toBe(true);
    const goblin = b.hand("Goblin Piker", 0);
    expect(castFromLands(b, goblin)).toBe(true);
    resolveAll(b);
    expect(hasKeyword(b.chars(now(b, goblin)), "Haste")).toBe(true);
    const c = mainPhase();
    c.play("Mountain", 0);
    c.play("Mountain", 0);
    const plain = c.hand("Goblin Piker", 0);
    expect(castFromLands(c, plain)).toBe(true);
    resolveAll(c);
    expect(hasKeyword(c.chars(now(c, plain)), "Haste")).toBe(false);
  });

  test("Biophagus: a +1/+1 counter as the creature enters, for each of its mana's kinds", () => {
    const b = mainPhase();
    const biophagus = b.play("Biophagus", 0);
    b.play("Forest", 0);
    tapFor(b, biophagus);
    const bears = b.hand("Grizzly Bears", 0);
    expect(castFromLands(b, bears)).toBe(true);
    resolveAll(b);
    expect(plus(now(b, bears))).toBe(1);
  });

  test("Opal Palace: as many as the times the commander was cast from the command zone, this time included", () => {
    const b = mainPhase();
    const palace = b.play("Opal Palace", 0);
    for (let i = 0; i < 6; i += 1) b.play("Forest", 0);
    const commander = createObject(b.game, realCard("Grizzly Bears"), 0, Zone.COMMAND);
    commander.isCommander = true;
    player(b.game, 0).commanders.push(commander.id);
    setAgent(b.game, 0, {});
    tapFor(b, palace, 1);
    expect(castFromLands(b, commander)).toBe(true);
    resolveAll(b);
    const there = now(b, commander);
    expect(there.zone).toBe(Zone.BATTLEFIELD);
    expect(plus(there)).toBe(1);
  });

  test("Scaled Nurturer: 2 life for a Dragon creature, nothing for a Bear", () => {
    const b = mainPhase();
    const nurturer = b.play("Scaled Nurturer", 0);
    b.play("Forest", 0);
    tapFor(b, nurturer);
    expect(castFromLands(b, b.hand("Grizzly Bears", 0))).toBe(true);
    resolveAll(b);
    expect(life(b)[0]).toBe(40);
    const c = mainPhase();
    const other = c.play("Scaled Nurturer", 0);
    for (let i = 0; i < 5; i += 1) c.play("Mountain", 0);
    tapFor(c, other);
    expect(castFromLands(c, c.hand("Shivan Dragon", 0))).toBe(true);
    resolveAll(c);
    expect(life(c)[0]).toBe(42);
  });
});

describe("what a sentence is about", () => {
  test("Mind Bomb: each player's own discards count", () => {
    const b = mainPhase();
    for (let i = 0; i < 3; i += 1) b.hand("Forest", 0);
    setAgent(b.game, 1, { chooseYesNo: () => false });
    expect(cast(b, "Mind Bomb", { more: { chooseYesNo: () => true, chooseCards: (_g: unknown, _p: unknown, from: readonly number[], n: number) => from.slice(0, n) } })).toBe(true);
    expect(life(b)).toEqual([40, 37]);
  });

  test("Guardian of the Ages: the Guardian loses defender, not the attacker", () => {
    const b = mainPhase();
    const guardian = b.play("Guardian of the Ages", 0);
    const bears = b.play("Grizzly Bears", 1);
    fire(b, EventKind.ATTACKS, { objectId: bears.id, player: 1, target: playerTarget(0) });
    expect(hasKeyword(b.chars(guardian), "Defender")).toBe(false);
    expect(hasKeyword(b.chars(guardian), "Trample")).toBe(true);
    expect(hasKeyword(b.chars(bears), "Trample")).toBe(false);
  });

  test("Manor Gargoyle: indestructible while it has defender", () => {
    const b = mainPhase();
    const gargoyle = b.play("Manor Gargoyle", 0);
    const bears = b.play("Grizzly Bears", 0);
    expect(hasKeyword(b.chars(gargoyle), "Indestructible")).toBe(true);
    expect(hasKeyword(b.chars(bears), "Indestructible")).toBe(false);
    expect(activate(b, gargoyle)).toBe(true);
    expect(hasKeyword(b.chars(gargoyle), "Indestructible")).toBe(false);
  });

  test("Haunt the Network: the opponent targeted loses the life", () => {
    const b = mainPhase(3);
    expect(cast(b, "Haunt the Network", { targets: [[-3]] })).toBe(true);
    expect(life(b).slice(0, 1)).toEqual([42]);
  });

  test("Glory works in the graveyard, and only there", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    const there = b.graveyard("Glory", 0);
    expect(activate(b, there, { more: { chooseQuality: () => "red" } })).toBe(true);
    expect(b.chars(bears).abilities.length).toBeGreaterThan(0);
    const c = mainPhase();
    const out = c.play("Glory", 0);
    expect(activate(c, out)).toBe(false);
    dies(c, out);
  });

  test("Sawhorn Nemesis: double to the player chosen and what they control, not to the others", () => {
    const b = mainPhase(3);
    expect(cast(b, "Sawhorn Nemesis", { more: { chooseQuality: () => 1 } })).toBe(true);
    const nemesis = onBoard(b, "Sawhorn Nemesis")!;
    dealDamage(b.game, 1, 2, { source: nemesis.id, sourceController: 0 });
    dealDamage(b.game, 2, 2, { source: nemesis.id, sourceController: 0 });
    resolveAll(b);
    expect(life(b)).toEqual([40, 36, 38]);
  });
});

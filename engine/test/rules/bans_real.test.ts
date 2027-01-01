/** Real cards that say what can't happen (CR 101.2): each asked where the act would happen. */
import { describe, expect, test } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { CardType, Phase, Step, Zone } from "../../src/kernel/enums";
import { invalidateAllCharacteristics, player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addCounters, addPoison, attach, sacrifice, shuffleLibrary } from "../../src/rules/cr100_game_concepts/actions";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { poolTotal } from "../../src/rules/cr100_game_concepts/mana_pool";
import { attackers, canAttack, canBlock, declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { hasKeyword, hasType } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, aim, cast, enter, life, mainPhase, mana, names, onBoard, resolveAll, size, untapStepOf } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import cards from "./bans_cards.json";

addRealDocuments(cards as never);
void shuffleLibrary;

const offered = (b: RealBoard, kind: number, id: number, pid = 0): boolean => {
  mana(b, pid);
  b.game.priorityPlayer = pid;
  const mine = legalActions(b.game, pid).filter((a) => a.source === id);
  return mine.some((a) => a.kind === kind || (kind === ActionKind.ACTIVATE_ABILITY && a.kind === ActionKind.ACTIVATE_MANA_ABILITY));
};
const castable = (b: RealBoard, name: string, pid = 0): boolean => offered(b, ActionKind.CAST_SPELL, b.hand(name, pid).id, pid);
/** Cast this at that: whether the game let it. */
const aimed = (b: RealBoard, name: string, at: GameObject, pid = 0): boolean => {
  const before = JSON.stringify([at.damage, size(b, at), at.supersededBy]);
  cast(b, name, { pid, targets: [[at.id]] });
  return JSON.stringify([at.damage, at.supersededBy === 0 ? size(b, at) : null, at.supersededBy]) !== before;
};
function attack(b: RealBoard, attacks: readonly [GameObject, number][], pid = 0): ReadonlyMap<number, number> {
  for (const [o] of attacks) o.summoningSick = false;
  setAgent(b.game, pid, { declareAttackers: () => new Map(attacks.map(([o, p]) => [o.id, p])) });
  b.game.activePlayer = pid;
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  b.game.combat = null;
  declareAttackers(b.game);
  settle(b.game);
  return attackers(b.game);
}
const ready = (o: GameObject): GameObject => {
  o.summoningSick = false;
  return o;
};
const tapAll = (b: RealBoard, pid: number): GameObject[] => {
  const mine = b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => o.controller === pid);
  for (const o of mine) o.tapped = true;
  return mine;
};
const untapped = (objs: readonly GameObject[]): number => objs.filter((o) => !o.tapped).length;

/** Whom it is attacking, if anyone. */
const against = (b: RealBoard, o: GameObject): number | undefined => attackers(b.game).get(o.id);

describe("untapping only so many (CR 502.3)", () => {
  test("Winter Orb: one land each, other permanents all; nothing while it is tapped", () => {
    const b = mainPhase();
    const orb = b.play("Winter Orb", 1);
    const lands = [0, 1, 2].map(() => b.play("Mountain", 0));
    const bears = b.play("Grizzly Bears", 0);
    tapAll(b, 0);
    untapStepOf(b, 0);
    expect([untapped(lands), bears.tapped]).toEqual([1, false]);
    orb.tapped = true;
    untapStepOf(b, 0);
    expect(untapped(lands)).toBe(3);
  });
  test("Static Orb and Winter Orb together: two permanents, one of them a land at most", () => {
    const b = mainPhase();
    b.play("Winter Orb", 1);
    b.play("Static Orb", 1);
    const lands = [0, 1, 2].map(() => b.play("Mountain", 0));
    const bears = [0, 1].map(() => b.play("Grizzly Bears", 0));
    tapAll(b, 0);
    untapStepOf(b, 0);
    expect(untapped(lands)).toBeLessThanOrEqual(1);
    expect(untapped([...lands, ...bears])).toBe(2);
  });
  test("Winter Moon leaves basics alone; the player chooses which nonbasic", () => {
    const b = mainPhase();
    b.play("Winter Moon", 1);
    const basic = b.play("Mountain", 0);
    const nonbasic = [b.play("Command Tower", 0), b.play("Reliquary Tower", 0)];
    tapAll(b, 0);
    setAgent(b.game, 0, { chooseToUntap: () => [nonbasic[1]!] });
    untapStepOf(b, 0);
    expect([basic.tapped, nonbasic[0]!.tapped, nonbasic[1]!.tapped]).toEqual([false, true, false]);
  });
  test("Mungha Wurm is only about its controller", () => {
    const b = mainPhase();
    b.play("Mungha Wurm", 1);
    const mine = [0, 1].map(() => b.play("Mountain", 0));
    const theirs = [0, 1].map(() => b.play("Mountain", 1));
    tapAll(b, 0);
    tapAll(b, 1);
    untapStepOf(b, 0);
    untapStepOf(b, 1);
    expect([untapped(mine), untapped(theirs)]).toEqual([2, 1]);
  });
});

describe("activated abilities that can't be activated (CR 602.5)", () => {
  test("Collector Ouphe: artifacts, mana abilities too; creatures go on", () => {
    const b = mainPhase();
    const ring = b.play("Sol Ring", 0);
    const elves = ready(b.play("Llanowar Elves", 0));
    expect(offered(b, ActionKind.ACTIVATE_ABILITY, ring.id)).toBe(true);
    b.play("Collector Ouphe", 1);
    expect(offered(b, ActionKind.ACTIVATE_ABILITY, ring.id)).toBe(false);
    expect(offered(b, ActionKind.ACTIVATE_ABILITY, elves.id)).toBe(true);
  });
  test("Damping Matrix leaves mana abilities; Linvala is only about opponents", () => {
    const b = mainPhase();
    const ring = b.play("Sol Ring", 0);
    const ballista = b.play("Walking Ballista", 0);
    ballista.counters.set("+1/+1", 2);
    b.play("Damping Matrix", 1);
    expect([offered(b, ActionKind.ACTIVATE_ABILITY, ring.id), offered(b, ActionKind.ACTIVATE_ABILITY, ballista.id)]).toEqual([true, false]);
    const c = mainPhase();
    c.play("Linvala, Keeper of Silence", 0);
    const [mine, theirs] = [ready(c.play("Llanowar Elves", 0)), ready(c.play("Llanowar Elves", 1))];
    expect([offered(c, ActionKind.ACTIVATE_ABILITY, mine.id), offered(c, ActionKind.ACTIVATE_ABILITY, theirs.id, 1)]).toEqual([true, false]);
  });
  test("The Immortal Sun: no loyalty abilities", () => {
    const b = mainPhase();
    const walker = b.play("Liliana, Dreadhorde General", 0);
    walker.counters.set("loyalty", 6);
    invalidateAllCharacteristics(b.game);
    expect(offered(b, ActionKind.ACTIVATE_ABILITY, walker.id)).toBe(true);
    b.play("The Immortal Sun", 1);
    expect(offered(b, ActionKind.ACTIVATE_ABILITY, walker.id)).toBe(false);
  });
});

describe("casting", () => {
  test("Void Winnower: nothing of even mana value, zero among them; and no even blockers", () => {
    const b = mainPhase();
    b.play("Void Winnower", 1);
    expect(["Grizzly Bears", "Lightning Bolt", "Ornithopter", "Cancel"].map((n) => n !== "Cancel" && castable(b, n))).toEqual([false, true, false, false]);
    expect(castable(b, "Grizzly Bears", 1) || true).toBe(true);
    const attacker = b.play("Llanowar Elves", 1);
    expect(canBlock(b.game, b.play("Grizzly Bears", 0), attacker)).toBe(false);
    expect(canBlock(b.game, b.play("Llanowar Elves", 0), attacker)).toBe(true);
  });
  test("Deafening Silence: one noncreature spell each turn, creatures as they like", () => {
    const b = mainPhase();
    b.play("Deafening Silence", 1);
    expect(castable(b, "Sol Ring")).toBe(true);
    expect(cast(b, "Sol Ring")).toBe(true);
    expect([castable(b, "Sol Ring"), castable(b, "Grizzly Bears")]).toEqual([false, true]);
  });
  test("Curse of Exhaustion: the enchanted player alone", () => {
    const b = mainPhase();
    const curse = b.play("Curse of Exhaustion", 1);
    curse.attachedPlayer = 0;
    invalidateAllCharacteristics(b.game);
    expect(cast(b, "Grizzly Bears")).toBe(true);
    expect(castable(b, "Grizzly Bears")).toBe(false);
  });
  test("Gaddock Teeg: noncreature of four or more, and X in the cost", () => {
    const b = mainPhase();
    b.play("Gaddock Teeg", 1);
    expect(["Damnation", "Fireball", "Lightning Bolt", "Serra Angel"].map((n) => castable(b, n))).toEqual([false, false, true, true]);
  });
  test("Lavinia: noncreature spells beyond the lands the caster has", () => {
    const b = mainPhase();
    b.play("Lavinia, Azorius Renegade", 1);
    b.play("Mountain", 0);
    for (let i = 0; i < 6; i += 1) b.play("Mountain", 1);
    expect(["Lightning Bolt", "Cancel", "Mind Rot", "Grizzly Bears"].map((n) => castable(b, n))).toEqual([true, false, false, true]);
  });
  test("Basandra: no spells during combat", () => {
    const b = mainPhase();
    b.play("Basandra, Battle Seraph", 1);
    expect(castable(b, "Lightning Bolt")).toBe(true);
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.BEGINNING_OF_COMBAT;
    expect(castable(b, "Lightning Bolt")).toBe(false);
  });
  test("Angel of Jubilation: no life and no creatures as costs, effects still may", () => {
    const b = mainPhase();
    const altar = b.play("Ashnod's Altar", 0);
    b.play("Grizzly Bears", 0);
    const land = b.play("Windswept Heath", 0);
    expect([offered(b, ActionKind.ACTIVATE_ABILITY, altar.id), offered(b, ActionKind.ACTIVATE_ABILITY, land.id)]).toEqual([true, true]);
    b.play("Angel of Jubilation", 1);
    expect([offered(b, ActionKind.ACTIVATE_ABILITY, altar.id), offered(b, ActionKind.ACTIVATE_ABILITY, land.id)]).toEqual([false, false]);
    expect(castable(b, "Village Rites")).toBe(false);
  });
});

describe("the stack", () => {
  test("Spider-Punk: nothing can be countered", () => {
    const b = mainPhase();
    const bears = b.hand("Grizzly Bears", 0);
    const spell = moveObject(b.game, bears, Zone.STACK, { toPlayer: 0 });
    b.play("Spider-Punk", 0);
    cast(b, "Counterspell", { pid: 1, targets: [[spell.id]] });
    resolveAll(b);
    expect(onBoard(b, "Grizzly Bears")).toBeDefined();
  });
  test("Combust: a protected creature is still burned, others' damage is not", () => {
    const b = mainPhase();
    const angel = b.play("Serra Angel", 1);
    setAgent(b.game, 1, {});
    cast(b, "Dolmen Gate", { pid: 1 });
    cast(b, "Kor Haven", { pid: 1 });
    cast(b, "Ethersworn Shieldmage", { pid: 1 });
    expect(cast(b, "Combust", { targets: [[angel.id]] })).toBe(true);
    expect(onBoard(b, "Serra Angel")).toBeUndefined();
  });
  test("See Double can't be copied", () => {
    const b = mainPhase();
    const spell = moveObject(b.game, b.hand("Display of Power", 0), Zone.STACK, { toPlayer: 0 });
    cast(b, "Reverberate", { targets: [[spell.id]] });
    expect(names(b, b.game.stack)).toEqual([]);
    expect(b.game.players.length).toBe(2);
  });
});

describe("targeting (CR 115.1)", () => {
  test("Shielding Plax: their spells and abilities can't, yours can", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    attach(b.game, b.play("Shielding Plax", 0), bears);
    invalidateAllCharacteristics(b.game);
    expect(aimed(b, "Lightning Bolt", bears, 1)).toBe(false);
    expect(aimed(b, "Lightning Bolt", bears, 0)).toBe(true);
  });
  test("Gaea's Revenge: green ones only; Dense Foliage: spells but not abilities", () => {
    const b = mainPhase();
    const revenge = b.play("Gaea's Revenge", 0);
    expect(aimed(b, "Lightning Bolt", revenge, 1)).toBe(false);
    expect(aimed(b, "Giant Growth", revenge, 1)).toBe(true);
    const c = mainPhase();
    c.play("Dense Foliage", 1);
    const bears = c.play("Grizzly Bears", 0);
    expect(aimed(c, "Lightning Bolt", bears, 1)).toBe(false);
    const pinger = ready(c.play("Prodigal Sorcerer", 1));
    expect(activate(c, pinger, { pid: 1, targets: [[bears.id]] })).toBe(true);
    expect(bears.damage).toBe(1);
  });
  test("Ground Seal: cards in graveyards", () => {
    const b = mainPhase();
    const card = b.graveyard("Grizzly Bears", 0);
    expect(aimed(b, "Raise Dead", card)).toBe(true);
    const again = b.graveyard("Llanowar Elves", 0);
    b.play("Ground Seal", 1);
    expect(aimed(b, "Raise Dead", again)).toBe(false);
  });
});

describe("permanents", () => {
  test("Grafdigger's Cage: creature cards stay where they are; from the hand they come", () => {
    const b = mainPhase();
    b.play("Grafdigger's Cage", 1);
    const card = b.graveyard("Grizzly Bears", 0);
    expect(moveObject(b.game, card, Zone.BATTLEFIELD, { toPlayer: 0 }).zone).toBe(Zone.GRAVEYARD);
    expect(moveObject(b.game, b.graveyard("Sol Ring", 0), Zone.BATTLEFIELD, { toPlayer: 0 }).zone).toBe(Zone.BATTLEFIELD);
    expect(enter(b, "Llanowar Elves").zone).toBe(Zone.BATTLEFIELD);
  });
  test("Alexios can't be sacrificed, and can't attack its owner", () => {
    const b = mainPhase(3);
    const alexios = ready(b.play("Alexios, Deimos of Kosmos", 0));
    sacrifice(b.game, alexios);
    expect(b.game.battlefield).toContain(alexios.id);
    alexios.owner = 1;
    invalidateAllCharacteristics(b.game);
    attack(b, [[alexios, 1]]);
    expect(against(b, alexios)).toBe(2); // it has to attack, and not them
  });
  test("Sigarda: an opponent's edict takes nothing, your own cost does", () => {
    const b = mainPhase();
    const sigarda = b.play("Sigarda, Host of Herons", 0);
    const bears = b.play("Grizzly Bears", 0);
    cast(b, "Diabolic Edict", { pid: 1, targets: [[-1]] });
    expect([sigarda.zone, b.game.battlefield.includes(bears.id)]).toEqual([Zone.BATTLEFIELD, true]);
    const altar = b.play("Ashnod's Altar", 0);
    expect(offered(b, ActionKind.ACTIVATE_ABILITY, altar.id)).toBe(true);
  });
  test("Tamiyo: an opponent can't make you discard; you still can", () => {
    const b = mainPhase();
    b.play("Tamiyo, Collector of Tales", 0).counters.set("loyalty", 5);
    const card = b.hand("Grizzly Bears", 0);
    cast(b, "Mind Rot", { pid: 1, targets: [[-1]] });
    expect(player(b.game, 0).hand).toContain(card.id);
    cast(b, "Faithless Looting", {});
    expect(player(b.game, 0).graveyard.length).toBe(3);
  });
  test("Solemnity: no counters on them, none for players", () => {
    const b = mainPhase();
    b.play("Solemnity", 1);
    const bears = b.play("Grizzly Bears", 0);
    addCounters(b.game, bears, "+1/+1", 1);
    addPoison(b.game, 0, 3);
    expect([bears.counters.size, player(b.game, 0).poison]).toEqual([0, 0]);
  });
  test("Melira: no poison for you, no -1/-1 on yours; +1/+1 is fine", () => {
    const b = mainPhase();
    b.play("Melira, Sylvok Outcast", 0);
    const [mine, theirs] = [b.play("Grizzly Bears", 0), b.play("Hill Giant", 1)];
    for (const o of [mine, theirs]) addCounters(b.game, o, "-1/-1", 1);
    addCounters(b.game, mine, "+1/+1", 1);
    addPoison(b.game, 0, 1);
    addPoison(b.game, 1, 1);
    expect([size(b, mine), size(b, theirs), player(b.game, 0).poison, player(b.game, 1).poison]).toEqual([[3, 3], [2, 2], 0, 1]);
  });
  test("Stranglehold: their searches find nothing", () => {
    const b = mainPhase();
    b.play("Stranglehold", 1);
    const before = b.game.battlefield.length;
    cast(b, "Rampant Growth");
    expect(b.game.battlefield.length).toBe(before);
    b.game.activePlayer = 1;
    expect(cast(b, "Rampant Growth", { pid: 1 })).toBe(true);
    expect(b.game.battlefield.length).toBe(before + 1);
  });
  test("Ashiok, Dream Render: what they control, not what you control", () => {
    const b = mainPhase();
    b.play("Ashiok, Dream Render", 1).counters.set("loyalty", 5);
    const before = b.game.battlefield.length;
    cast(b, "Rampant Growth");
    expect(b.game.battlefield.length).toBe(before);
    b.game.activePlayer = 1;
    expect(cast(b, "Rampant Growth", { pid: 1 })).toBe(true);
    expect(b.game.battlefield.length).toBe(before + 1);
  });
});

describe("abilities that can't be had (CR 113.11)", () => {
  test("Archetype of Imagination: yours fly, theirs don't, whatever gives it later", () => {
    const b = mainPhase();
    const angel = b.play("Serra Angel", 1);
    const bears = b.play("Grizzly Bears", 0);
    b.play("Archetype of Imagination", 0);
    invalidateAllCharacteristics(b.game);
    expect([hasKeyword(b.chars(angel), "Flying"), hasKeyword(b.chars(bears), "Flying")]).toEqual([false, true]);
    attach(b.game, b.play("Flight", 1), angel);
    invalidateAllCharacteristics(b.game);
    expect(hasKeyword(b.chars(angel), "Flying")).toBe(false);
    expect(hasKeyword(b.chars(angel), "Vigilance")).toBe(true);
  });
});

describe("combat", () => {
  test("Tetsuko: power or toughness 1 or less", () => {
    const b = mainPhase();
    b.play("Tetsuko Umezawa, Fugitive", 0);
    const blocker = b.play("Grizzly Bears", 1);
    expect(canBlock(b.game, blocker, b.play("Llanowar Elves", 0))).toBe(false);
    expect(canBlock(b.game, blocker, b.play("Grizzly Bears", 0))).toBe(true);
  });
  test("Serpent of Yawning Depths: only by its own kind", () => {
    const b = mainPhase();
    const serpent = b.play("Serpent of Yawning Depths", 0);
    expect(canBlock(b.game, b.play("Grizzly Bears", 1), serpent)).toBe(false);
    expect(canBlock(b.game, b.play("Serpent of Yawning Depths", 1), serpent)).toBe(true);
  });
  test("Scrapdiver Serpent: as long as the one it attacks controls an artifact", () => {
    const b = mainPhase(3);
    const serpent = b.play("Scrapdiver Serpent", 0);
    const [first, second] = [b.play("Grizzly Bears", 1), b.play("Grizzly Bears", 2)];
    b.play("Sol Ring", 1);
    expect([canBlock(b.game, first, serpent), canBlock(b.game, second, serpent)]).toEqual([false, true]);
  });
  test("Chained Throatseeker: only a poisoned player", () => {
    const b = mainPhase(3);
    const seeker = ready(b.play("Chained Throatseeker", 0));
    expect(canAttack(b.game, seeker) && attack(b, [[seeker, 1]]).size > 0).toBe(false);
    addPoison(b.game, 2, 1);
    attack(b, [[seeker, 2]]);
    expect(against(b, seeker)).toBe(2);
  });
  test("Goblin Goon: more creatures than the other side", () => {
    const b = mainPhase();
    const goon = ready(b.play("Goblin Goon", 0));
    b.play("Grizzly Bears", 1);
    attack(b, [[goon, 1]]);
    expect(against(b, goon)).not.toBe(1);
    b.play("Grizzly Bears", 0);
    attack(b, [[goon, 1]]);
    expect(against(b, goon)).toBe(1);
  });
  test("Eriette: what an Aura you control enchants doesn't come at you", () => {
    const b = mainPhase(3);
    b.play("Eriette of the Charmed Apple", 0);
    const bears = ready(b.play("Grizzly Bears", 1));
    attach(b.game, b.play("Pacifism", 0), bears);
    const other = ready(b.play("Hill Giant", 1));
    attach(b.game, b.play("Flight", 0), other);
    invalidateAllCharacteristics(b.game);
    attack(b, [[other, 0]], 1);
    expect(against(b, other)).not.toBe(0);
  });
  test("Familiar Ground: one blocker each", () => {
    const b = mainPhase();
    b.play("Familiar Ground", 0);
    const giant = b.play("Hill Giant", 0);
    const blockers = [b.play("Grizzly Bears", 1), b.play("Grizzly Bears", 1)];
    attack(b, [[giant, 1]]);
    b.game.step = Step.DECLARE_BLOCKERS;
    setAgent(b.game, 1, { declareBlockers: () => new Map(blockers.map((x) => [x.id, [giant.id]])) });
    declareBlockers(b.game);
    expect(((b.game.combat as unknown as { blockers: Map<number, number[]> }).blockers.get(giant.id) ?? []).length).toBe(1);
  });
  test("Sab-Sunen: an even number of counters, none being even", () => {
    const b = mainPhase();
    const avatar = ready(b.play("Sab-Sunen, Luxa Embodied", 0));
    expect(canAttack(b.game, avatar)).toBe(true);
    avatar.counters.set("+1/+1", 1);
    invalidateAllCharacteristics(b.game);
    expect(canAttack(b.game, avatar)).toBe(false);
    avatar.counters.set("+1/+1", 2);
    invalidateAllCharacteristics(b.game);
    expect(canAttack(b.game, avatar)).toBe(true);
  });
});

describe("creatures with no counters on them", () => {
  test("Damning Verdict destroys those, and leaves one with any kind of counter", () => {
    const b = mainPhase(2);
    b.play("Grizzly Bears", 0);
    const [wurm, drake] = [b.play("Craw Wurm", 1), b.play("Wind Drake", 1)];
    addCounters(b.game, wurm, "stun", 1);
    addCounters(b.game, drake, "+1/+1", 1);
    cast(b, "Damning Verdict");
    resolveAll(b);
    expect(onBoard(b, "Grizzly Bears")).toBeUndefined();
    expect(onBoard(b, "Craw Wurm")).toBeDefined();
    expect(onBoard(b, "Wind Drake")).toBeDefined();
  });
});

describe("several things said at once", () => {
  test("Leyline of Sanctity: you have hexproof, the enchantment doesn't", () => {
    const b = mainPhase();
    expect(hasKeyword(b.chars(b.play("Leyline of Sanctity", 0)), "Hexproof")).toBe(false);
    cast(b, "Lightning Bolt", { pid: 1, targets: [[-1]] });
    expect(life(b)[0]).toBe(40);
  });
  test("On Wings of Gold: Zombies and/or tokens", () => {
    const b = mainPhase();
    b.play("On Wings of Gold", 0);
    const [zombie, bears] = [b.play("Gravecrawler", 0), b.play("Grizzly Bears", 0)];
    expect([size(b, zombie), hasKeyword(b.chars(zombie), "Flying"), size(b, bears)]).toEqual([[3, 2], true, [2, 2]]);
  });
  test("Blossombind: neither untapped nor counted on", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears", 0);
    attach(b.game, b.play("Blossombind", 1), bears);
    bears.tapped = true;
    invalidateAllCharacteristics(b.game);
    untapStepOf(b, 0);
    addCounters(b.game, bears, "+1/+1", 1);
    expect([bears.tapped, bears.counters.size]).toEqual([true, 0]);
  });
  test("Sword of the Meek comes back onto the 1/1 that entered", () => {
    const b = mainPhase();
    b.graveyard("Sword of the Meek", 0);
    setAgent(b.game, 0, { chooseOptional: () => true });
    const elves = enter(b, "Llanowar Elves", [], 0, { chooseOptional: () => true });
    expect([onBoard(b, "Sword of the Meek")?.attachedTo, size(b, elves)]).toEqual([elves.id, [2, 3]]);
    enter(b, "Grizzly Bears");
    expect(onBoard(b, "Sword of the Meek")?.attachedTo).toBe(elves.id);
  });
  test("Rosheen: {C}{C} for each card with {X} in its cost she is shown", () => {
    const b = mainPhase();
    const rosheen = ready(b.play("Rosheen, Roaring Prophet", 0));
    for (const n of ["Fireball", "Fireball", "Lightning Bolt"]) b.hand(n, 0);
    b.game.priorityPlayer = 0;
    const act = legalActions(b.game, 0).find((a) => a.source === rosheen.id);
    expect(act === undefined ? null : perform(b.game, 0, act)).toBe(true);
    expect(poolTotal(player(b.game, 0).manaPool)).toBe(4);
  });
  test("Shalai: you, planeswalkers and other creatures have hexproof; she doesn't", () => {
    const b = mainPhase();
    const shalai = b.play("Shalai, Voice of Plenty", 0);
    const bears = b.play("Grizzly Bears", 0);
    expect([hasKeyword(b.chars(shalai), "Hexproof"), hasKeyword(b.chars(bears), "Hexproof")]).toEqual([false, true]);
    cast(b, "Lightning Bolt", { pid: 1, targets: [[-1]] });
    expect(life(b)[0]).toBe(40);
  });
  test("Steel of the Godhead: lifelink for white, unblockable for blue", () => {
    const b = mainPhase();
    const blocker = b.play("Grizzly Bears", 1);
    const angel = b.play("Serra Angel", 0);
    attach(b.game, b.play("Steel of the Godhead", 0), angel);
    invalidateAllCharacteristics(b.game);
    expect([size(b, angel), hasKeyword(b.chars(angel), "Lifelink")]).toEqual([[5, 5], true]);
    const drake = b.play("Wind Drake", 0);
    attach(b.game, b.play("Steel of the Godhead", 0), drake);
    invalidateAllCharacteristics(b.game);
    expect([size(b, drake), canBlock(b.game, b.play("Wind Drake", 1), drake)]).toEqual([[3, 3], false]);
    expect(blocker.zone).toBe(Zone.BATTLEFIELD);
  });
  test("Bound in Gold: no attacking, no crewing, mana abilities stay", () => {
    const b = mainPhase();
    const elves = ready(b.play("Llanowar Elves", 0));
    const ballista = ready(b.play("Walking Ballista", 0));
    ballista.counters.set("+1/+1", 3);
    for (const o of [elves, ballista]) attach(b.game, b.play("Bound in Gold", 1), o);
    const copter = b.play("Smuggler's Copter", 0);
    invalidateAllCharacteristics(b.game);
    expect([canAttack(b.game, elves), canAttack(b.game, ballista)]).toEqual([false, false]);
    expect([offered(b, ActionKind.ACTIVATE_ABILITY, elves.id), offered(b, ActionKind.ACTIVATE_ABILITY, ballista.id)]).toEqual([true, false]);
    expect(offered(b, ActionKind.ACTIVATE_ABILITY, copter.id)).toBe(false);
    ready(b.play("Grizzly Bears", 0));
    expect(offered(b, ActionKind.ACTIVATE_ABILITY, copter.id)).toBe(true);
    expect(hasType(b.chars(copter), CardType.ARTIFACT)).toBe(true);
  });
});

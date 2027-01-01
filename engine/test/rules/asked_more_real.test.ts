/** More questions an "if" asks: of other players, of this turn and the last, of what was done this way, of how it was cast. */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { invalidateAllCharacteristics, player } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import { addCounters, attach, dealDamage, loseLife, tap } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { newCombat } from "../../src/rules/cr500_turn_structure/combat";
import { takeTurn } from "../../src/rules/cr500_turn_structure/turn";
import { poolTotal } from "../../src/rules/mana/pool";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, aim, cast, dies, enter, fire, life, mainPhase, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./asked_more_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const count = (b: RealBoard, name: string): number => names(b, b.game.battlefield).filter((n) => n === name).length;
const hand = (b: RealBoard, pid = 0): number => b.game.players[pid]!.hand.length;
const top = (b: RealBoard, name: string, pid = 0): GameObject => moveObject(b.game, b.hand(name, pid), Zone.LIBRARY, { toTop: true });
const endStep = (b: RealBoard, pid = 0): void => fire(b, EventKind.END_STEP, { player: pid });
const attacks = (b: RealBoard, attacker: GameObject, defender: number): void => {
  const combat = newCombat();
  combat.attacking.set(attacker.id, defender);
  combat.controllers.set(attacker.id, attacker.controller);
  b.game.combat = combat;
};
const yes = { chooseOptional: () => true, choosePay: () => true };

describe("other players", () => {
  it("asks whether an opponent is the monarch (Queen Marchesa)", () => {
    const b = mainPhase();
    b.play("Queen Marchesa", 0);
    b.game.players[0]!.isMonarch = true;
    fire(b, EventKind.UPKEEP, { player: 0 });
    expect(count(b, "Assassin Token")).toBe(0);
    b.game.players[0]!.isMonarch = false;
    b.game.players[1]!.isMonarch = true;
    fire(b, EventKind.UPKEEP, { player: 0 });
    expect(count(b, "Assassin Token")).toBe(1);
  });

  it("makes an Ogre only when you are attacked, not another player (Kazuul)", () => {
    const b = mainPhase(3);
    b.play("Kazuul, Tyrant of the Cliffs", 0);
    const bears = b.play("Grizzly Bears", 1);
    for (const defender of [2, 0]) {
      attacks(b, bears, defender);
      fire(b, EventKind.ATTACKS, { objectId: bears.id, player: 1, amount: defender });
      expect(count(b, "Ogre Token")).toBe(defender === 0 ? 1 : 0);
    }
  });

  it("pays for attacking the player with the most life only (Guild Artisan)", () => {
    const b = mainPhase(3);
    b.play("Guild Artisan", 0);
    const bears = b.play("Grizzly Bears", 0);
    bears.isCommander = true;
    b.game.players[2]!.life = 30;
    for (const [defender, made] of [[1, 0], [2, 2]] as const) {
      b.game.players[1]!.life = 20;
      fire(b, EventKind.ATTACKS, { objectId: bears.id, player: 0, amount: defender });
      expect(count(b, "Treasure Token")).toBe(made);
    }
  });

  it("damages an opponent with four cards, never you (Fevered Visions)", () => {
    const b = mainPhase();
    b.play("Fevered Visions", 0);
    for (const pid of [0, 1]) for (let i = 0; i < 3; i += 1) b.hand("Mountain", pid);
    const before = life(b);
    for (const pid of [0, 1]) {
      b.game.activePlayer = pid;
      endStep(b, pid);
    }
    expect(life(b)).toEqual([before[0], before[1]! - 2]);
  });

  it("is free once one opponent had two creatures enter, not two opponents one each (Whiplash Trap)", () => {
    const b = mainPhase(3);
    const trap = b.hand("Whiplash Trap", 0);
    const free = (): boolean => {
      player(b.game, 0).manaPool.buckets.clear();
      addMana(player(b.game, 0).manaPool, manaKind(2), 1);
      b.game.priorityPlayer = 0;
      return legalActions(b.game, 0).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === trap.id);
    };
    enter(b, "Grizzly Bears", [], 1);
    enter(b, "Grizzly Bears", [], 2);
    expect(free()).toBe(false);
    enter(b, "Hill Giant", [], 1);
    expect(free()).toBe(true);
  });
});

describe("the one spoken of", () => {
  it("makes no Zombie for one with decayed (Wilhelt)", () => {
    const b = mainPhase();
    b.play("Wilhelt, the Rotcleaver", 0);
    dies(b, b.play("Walking Corpse", 0));
    expect(count(b, "Zombie Token")).toBe(1);
    dies(b, onBoard(b, "Zombie Token")!);
    expect(count(b, "Zombie Token")).toBe(0);
  });

  it("returns what was equipped (Koll)", () => {
    const b = mainPhase();
    b.play("Koll, the Forgemaster", 0);
    dies(b, b.play("Grizzly Bears", 0));
    expect(hand(b)).toBe(0);
    const giant = b.play("Hill Giant", 0);
    attach(b.game, b.play("Bonesplitter", 0), giant);
    dies(b, giant);
    expect(names(b, b.game.players[0]!.hand)).toEqual(["Hill Giant"]);
  });

  it("draws for a pumped Zombie (Jason Bright)", () => {
    const b = mainPhase();
    b.play("Jason Bright, Glowing Prophet", 0);
    dies(b, b.play("Walking Corpse", 0));
    expect(hand(b)).toBe(0);
    const corpse = b.play("Walking Corpse", 0);
    addCounters(b.game, corpse, "+1/+1", 1);
    dies(b, corpse);
    expect(hand(b)).toBe(1);
  });

  it("draws for an artifact that wasn't sacrificed (Urza's Miter)", () => {
    const b = mainPhase();
    b.play("Urza's Miter", 0);
    aim(b, [], 0, yes);
    addMana(player(b.game, 0).manaPool, manaKind(0), 9);
    dies(b, b.play("Bonesplitter", 0));
    expect(hand(b)).toBe(1);
  });

  it("counts a kicked spell (Hallar)", () => {
    const b = mainPhase();
    const hallar = b.play("Hallar, the Firefletcher", 0);
    cast(b, "Grizzly Bears");
    expect(counterCount(hallar, "+1/+1")).toBe(0);
  });

  it("draws three only if four damage was dealt to it (Rushing-Tide Zubera)", () => {
    for (const [damage, drawn] of [[3, 0], [4, 3]] as const) {
      const b = mainPhase();
      const zubera = b.play("Rushing-Tide Zubera", 0);
      const source = b.play("Hill Giant", 1);
      dealDamage(b.game, zubera, damage, { source: source.id });
      resolveAll(b);
      if (b.game.battlefield.includes(zubera.id)) dies(b, zubera);
      expect(hand(b)).toBe(drawn);
    }
  });
});

describe("becoming tapped", () => {
  it("is not an attack (Verity Circle), and only the first time each turn (Captain America)", () => {
    const b = mainPhase();
    b.play("Verity Circle", 1);
    b.play("Captain America, Living Legend", 0);
    const bears = b.play("Grizzly Bears", 0);
    setAgent(b.game, 1, yes);
    tap(b.game, bears);
    resolveAll(b);
    expect(bears.tapped).toBe(false); // untapped by Captain America
    expect(hand(b, 1)).toBe(1);
    tap(b.game, bears);
    resolveAll(b);
    expect(bears.tapped).toBe(true); // the second time
    fire(b, EventKind.TAPPED, { objectId: bears.id, player: 0, data: ["attacking"] });
    expect(hand(b, 1)).toBe(2);
  });

  it("happens as a creature attacks (Magda)", () => {
    const b = mainPhase();
    const magda = b.play("Magda, Brazen Outlaw", 0);
    magda.summoningSick = false;
    b.game.activePlayer = 1;
    b.game.turn = 3;
    setAgent(b.game, 0, { declareAttackers: () => new Map([[magda.id, 1]]) });
    b.game.activePlayer = 0;
    takeTurn(b.game);
    expect(count(b, "Treasure Token")).toBe(1);
  });
});

describe("this turn, and the last", () => {
  it("is given mana once a turn (Carpet of Flowers)", () => {
    const b = mainPhase();
    b.play("Carpet of Flowers", 0);
    b.play("Island", 1);
    aim(b, [[-2]], 0, yes);
    const pool = (): number => poolTotal(player(b.game, 0).manaPool);
    fire(b, EventKind.PHASE_BEGAN, { player: 0, amount: Phase.PRECOMBAT_MAIN });
    expect(pool()).toBe(1);
    b.game.phase = Phase.POSTCOMBAT_MAIN;
    fire(b, EventKind.PHASE_BEGAN, { player: 0, amount: Phase.POSTCOMBAT_MAIN });
    expect(pool()).toBe(1);
  });

  it("draws for a creature of the turn before (Ephara)", () => {
    const b = mainPhase();
    b.play("Ephara, God of the Polis", 0);
    enter(b, "Grizzly Bears");
    fire(b, EventKind.UPKEEP, { player: 0 });
    expect(hand(b)).toBe(0);
    b.game.lastTurnObjects = b.game.turnObjects;
    b.game.turnObjects = [];
    fire(b, EventKind.UPKEEP, { player: 1 });
    expect(hand(b)).toBe(1);
  });

  it("mills after a Zombie's combat damage to a player (Lost Monarch of Ifnir)", () => {
    const b = mainPhase();
    b.play("Lost Monarch of Ifnir", 0);
    const [bears, corpse] = [b.play("Grizzly Bears", 0), b.play("Walking Corpse", 0)];
    b.game.phase = Phase.POSTCOMBAT_MAIN;
    for (const [attacker, milled] of [[bears, 0], [corpse, 3]] as const) {
      fire(b, EventKind.COMBAT_DAMAGE_DEALT, { player: 1, source: attacker.id, amount: 2 });
      fire(b, EventKind.PHASE_BEGAN, { player: 0, amount: Phase.POSTCOMBAT_MAIN });
      expect(b.game.players[0]!.graveyard).toHaveLength(milled);
    }
  });

  it("sees counters put on your permanents (Fairgrounds Trumpeter)", () => {
    const b = mainPhase();
    const trumpeter = b.play("Fairgrounds Trumpeter", 0);
    addCounters(b.game, b.play("Hill Giant", 1), "+1/+1", 1);
    addCounters(b.game, b.play("Grizzly Bears", 0), "shield", 1);
    endStep(b);
    expect(counterCount(trumpeter, "+1/+1")).toBe(0);
    addCounters(b.game, b.play("Grizzly Bears", 0), "+1/+1", 1);
    endStep(b);
    expect(counterCount(trumpeter, "+1/+1")).toBe(1);
  });

  it("sees a permanent returned to your hand (Barrin)", () => {
    const b = mainPhase();
    b.play("Barrin, Tolarian Archmage", 0);
    b.hand("Mountain", 0);
    endStep(b);
    expect(hand(b)).toBe(1);
    moveObject(b.game, b.play("Grizzly Bears", 0), Zone.HAND);
    endStep(b);
    expect(hand(b)).toBe(3);
  });

  it("returns for the second creature spell (Vengevine)", () => {
    const b = mainPhase();
    b.graveyard("Vengevine", 0);
    aim(b, [], 0, yes);
    cast(b, "Grizzly Bears", { more: yes });
    cast(b, "Lightning Bolt", { targets: [[-2]], more: yes });
    expect(count(b, "Vengevine")).toBe(0);
    cast(b, "Hill Giant", { more: yes });
    expect(count(b, "Vengevine")).toBe(1);
  });

  it("burns out at the fourth activation (Dragon Whelp)", () => {
    const b = mainPhase();
    const whelp = b.play("Dragon Whelp", 0);
    for (let i = 0; i < 3; i += 1) activate(b, whelp);
    endStep(b);
    expect(count(b, "Dragon Whelp")).toBe(1);
    activate(b, whelp);
    endStep(b);
    expect(count(b, "Dragon Whelp")).toBe(0);
  });
});

describe("this way", () => {
  it("proliferates only if no land was taken (Contagious Vorrac)", () => {
    for (const land of [true, false]) {
      const b = mainPhase();
      const walker = b.play("Hill Giant", 0);
      addCounters(b.game, walker, "+1/+1", 1);
      if (!land) for (let i = 0; i < 4; i += 1) top(b, "Grizzly Bears");
      enter(b, "Contagious Vorrac", [], 0, { ...yes, chooseProliferate: (_g: unknown, _p: unknown, _s: unknown, permanents: number[]) => ({ permanents, players: [] }) });
      expect(hand(b)).toBe(land ? 1 : 0);
      expect(counterCount(walker, "+1/+1")).toBe(land ? 1 : 2);
    }
  });

  it("puts the card on the bottom if it isn't cast (Descendants' Path)", () => {
    for (const will of [true, false]) {
      const b = mainPhase();
      b.play("Descendants' Path", 0);
      b.play("Grizzly Bears", 0);
      top(b, "Grizzly Bears");
      aim(b, [], 0, { chooseOptional: () => will });
      fire(b, EventKind.UPKEEP, { player: 0 });
      expect(count(b, "Grizzly Bears")).toBe(will ? 2 : 1);
      if (!will) expect(names(b, [b.game.players[0]!.library.at(-1)!])).toEqual(["Grizzly Bears"]);
    }
  });

  it("makes as many Treasures as the excess (Bottle-Cap Blast)", () => {
    const b = mainPhase();
    cast(b, "Bottle-Cap Blast", { targets: [[-2]] });
    expect(count(b, "Treasure Token")).toBe(0);
    cast(b, "Bottle-Cap Blast", { targets: [[b.play("Grizzly Bears", 1).id]] });
    expect(count(b, "Treasure Token")).toBe(3);
  });

  it("repeats for two cards of a colour (Sphinx's Tutelage)", () => {
    const b = mainPhase();
    b.play("Sphinx's Tutelage", 0);
    for (const name of ["Mountain", "Hill Giant", "Grizzly Bears", "Grizzly Bears"]) top(b, name, 1);
    aim(b, [[-2]], 0);
    fire(b, EventKind.DREW_CARD, { player: 0, amount: 1 });
    expect(b.game.players[1]!.graveyard).toHaveLength(4);
  });

  it("counts only your own creature (Demonic Junker)", () => {
    for (const mine of [true, false]) {
      const b = mainPhase();
      const [yours, theirs] = [b.play("Grizzly Bears", 0), b.play("Hill Giant", 1)];
      const junker = enter(b, "Demonic Junker", [mine ? [yours.id] : [], [theirs.id]]);
      expect(counterCount(junker, "+1/+1")).toBe(mine ? 2 : 0);
    }
  });

  it("draws the life lost in the exchange (Mister Negative)", () => {
    const b = mainPhase();
    for (let i = 0; i < 5; i += 1) top(b, "Mountain");
    [b.game.players[0]!.life, b.game.players[1]!.life] = [20, 14];
    enter(b, "Mister Negative", [[-2]], 0, yes);
    expect(life(b)).toEqual([14, 20]);
    expect(hand(b)).toBe(6);
  });

  it("asks of what was sacrificed for it (Baba Lysaga)", () => {
    for (const third of ["Bonesplitter", "Hill Giant"]) {
      const b = mainPhase();
      const baba = b.play("Baba Lysaga, Night Witch", 0);
      baba.summoningSick = false;
      const paid = ["Mountain", "Grizzly Bears", third].map((name) => b.play(name, 0).id);
      const before = life(b);
      activate(b, baba, { more: { chooseSacrifice: () => paid } });
      expect(life(b)).toEqual(third === "Bonesplitter" ? [before[0]! + 3, before[1]! - 3] : before);
    }
  });
});

describe("as it was cast", () => {
  it("remembers the Mount, dead or not (Steer Clear)", () => {
    for (const mount of [true, false]) {
      const b = mainPhase();
      if (mount) b.play("Bridled Bighorn", 0);
      const giant = b.play("Hill Giant", 1);
      giant.controller = 1;
      attacks(b, giant, 0);
      b.game.priorityPlayer = 0;
      aim(b, [[giant.id]]);
      for (const c of [0, 1, 8]) addMana(player(b.game, 0).manaPool, manaKind(c), 9);
      const card = b.hand("Steer Clear", 0);
      const action = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
      perform(b.game, 0, { ...action, targets: [[giant.id]] });
      if (mount) moveObject(b.game, onBoard(b, "Bridled Bighorn")!, Zone.GRAVEYARD);
      resolveAll(b);
      expect(b.game.battlefield.includes(giant.id)).toBe(!mount);
    }
  });

  it("makes Spawn only with colorless mana (Drowner of Truth)", () => {
    for (const colour of [0, 2]) {
      const b = mainPhase();
      const card = b.hand("Drowner of Truth // Drowned Jungle", 0);
      addMana(player(b.game, 0).manaPool, manaKind(colour), 5);
      addMana(player(b.game, 0).manaPool, manaKind(16), 2);
      b.game.priorityPlayer = 0;
      const action = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
      perform(b.game, 0, action);
      resolveAll(b);
      expect(count(b, "Eldrazi Spawn Token")).toBe(colour === 0 ? 2 : 0);
    }
  });
});

describe("this card", () => {
  it("climbs out from under three creature cards (Nether Shadow)", () => {
    const b = mainPhase();
    aim(b, [], 0, yes);
    b.graveyard("Grizzly Bears", 0);
    b.graveyard("Nether Shadow", 0);
    for (const name of ["Grizzly Bears", "Mountain", "Hill Giant"]) b.graveyard(name, 0);
    fire(b, EventKind.UPKEEP, { player: 0 });
    expect(count(b, "Nether Shadow")).toBe(0);
    b.graveyard("Hill Giant", 0);
    fire(b, EventKind.UPKEEP, { player: 0 });
    expect(count(b, "Nether Shadow")).toBe(1);
  });

  it("hits with the chosen name (Cursed Scroll)", () => {
    for (const [held, damage] of [["Mountain", 2], ["Hill Giant", 0]] as const) {
      const b = mainPhase();
      const scroll = b.play("Cursed Scroll", 0);
      b.hand(held, 0);
      const before = life(b);
      activate(b, scroll, { targets: [[-2]], more: { chooseQuality: () => "Mountain" } });
      expect(life(b)[1]).toBe(before[1]! - damage);
    }
  });
});

describe("nouns", () => {
  it("spares an outlaw (Shoot the Sheriff), and strengthens face-down creatures (Secret Plans)", () => {
    const b = mainPhase();
    const pirate = b.play("Kitesail Freebooter", 1);
    expect(cast(b, "Shoot the Sheriff", { targets: [[pirate.id]] })).toBe(false);
    b.play("Secret Plans", 0);
    const [bears, hidden] = [b.play("Grizzly Bears", 0), b.play("Hill Giant", 0)];
    hidden.faceDown = true;
    invalidateAllCharacteristics(b.game);
    expect([size(b, bears), size(b, hidden)]).toEqual([[2, 2], [2, 3]]);
  });
});
void [loseLife, Step];

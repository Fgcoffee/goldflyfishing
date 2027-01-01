/** Single cards among the most played, each read and played for the first time. */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { invalidateAllCharacteristics, player } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import { draw, exile, gainLife } from "../../src/rules/cr100_game_concepts/actions";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { canBlock, newCombat } from "../../src/rules/cr500_turn_structure/combat";
import { nextActivePlayer } from "../../src/rules/cr500_turn_structure/turn";
import { legalActions } from "../../src/rules/legality";
import { poolTotal } from "../../src/rules/mana/pool";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, aim, cast, dies, enter, fire, life, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./most_played_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const count = (b: RealBoard, name: string, pid?: number): number =>
  b.game.battlefield.filter((id) => b.chars(b.game.objects.get(id)!).name === name && (pid === undefined || b.game.objects.get(id)!.controller === pid)).length;
const hand = (b: RealBoard, pid = 0): number => b.game.players[pid]!.hand.length;
const buried = (b: RealBoard, pid = 0): string[] => names(b, b.game.players[pid]!.graveyard);
const top = (b: RealBoard, name: string, pid = 0): GameObject => moveObject(b.game, b.hand(name, pid), Zone.LIBRARY, { toTop: true });
const attacks = (b: RealBoard, attacker: GameObject, defender = 1): void => {
  const combat = newCombat();
  combat.attacking.set(attacker.id, defender);
  combat.controllers.set(attacker.id, attacker.controller);
  b.game.combat = combat;
};
const castable = (b: RealBoard, obj: GameObject, pid: number): boolean => {
  b.game.priorityPlayer = pid;
  return legalActions(b.game, pid).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === obj.id);
};
const mayActivate = (b: RealBoard, obj: GameObject, pid: number): boolean => {
  b.game.priorityPlayer = pid;
  return legalActions(b.game, pid).some((a) => a.kind !== ActionKind.CAST_SPELL && a.source === obj.id);
};
const yes = { chooseOptional: () => true, choosePay: () => true };

describe("put into a graveyard this way", () => {
  it("makes an Elephant for each one destroyed, for who controlled it (Terastodon)", () => {
    const b = mainPhase();
    const mine = b.play("Mountain", 0);
    const theirs = b.play("Sol Ring", 1);
    const other = b.play("Forest", 1);
    enter(b, "Terastodon", [[mine.id, theirs.id, other.id]], 0, yes);
    expect([count(b, "Elephant Token", 0), count(b, "Elephant Token", 1)]).toEqual([1, 2]);
  });

  it("counts no permanent that was exiled instead (Terastodon with Rest in Peace)", () => {
    const b = mainPhase();
    b.play("Rest in Peace", 0);
    const theirs = b.play("Sol Ring", 1);
    enter(b, "Terastodon", [[theirs.id]], 0, yes);
    expect([count(b, "Sol Ring"), count(b, "Elephant Token")]).toEqual([0, 0]);
  });

  it("returns one of them, not one that was there before (Necromantic Selection)", () => {
    const b = mainPhase();
    b.graveyard("Serra Angel", 1);
    b.play("Grizzly Bears", 0);
    b.play("Hill Giant", 1);
    cast(b, "Necromantic Selection", { more: { chooseObjects: (_g: unknown, _p: number, _e: unknown, them: readonly GameObject[]) => them.filter((o) => b.chars(o).name === "Hill Giant").slice(0, 1) } });
    expect(names(b, b.game.battlefield).filter((n) => ["Serra Angel", "Grizzly Bears", "Hill Giant"].includes(n))).toEqual(["Hill Giant"]);
    const giant = onBoard(b, "Hill Giant")!;
    const chars = b.chars(giant);
    expect([giant.controller, chars.typeLine.subtypes.includes("Zombie"), chars.typeLine.subtypes.includes("Giant"), chars.colors]).toEqual([0, true, true, Color.BLACK | Color.RED]);
    expect(names(b, b.game.exile)).toContain("Necromantic Selection");
  });

  it("returns one only if X is 6 or more (Zero Point Ballad)", () => {
    for (const [x, back] of [[3, 0], [6, 1]] as const) {
      const b = mainPhase();
      b.play("Grizzly Bears", 1);
      cast(b, "Zero Point Ballad", { x });
      expect([count(b, "Grizzly Bears", 0), life(b)[0]]).toEqual([back, 40 - x]);
    }
  });

  it("makes a Zombie for each creature card, whoever milled it (Dread Summons)", () => {
    const b = mainPhase();
    top(b, "Grizzly Bears", 0);
    top(b, "Sol Ring", 1);
    top(b, "Hill Giant", 1);
    cast(b, "Dread Summons", { x: 2 });
    expect(count(b, "Zombie Token", 0)).toBe(2);
  });

  it("deals damage for each Mountain (Volcanic Eruption)", () => {
    const b = mainPhase();
    const a = b.play("Mountain", 1);
    const c = b.play("Mountain", 1);
    const giant = b.play("Hill Giant", 0);
    cast(b, "Volcanic Eruption", { x: 2, targets: [[a.id, c.id]] });
    expect([...life(b), b.game.objects.get(giant.id)!.damage]).toEqual([38, 38, 2]);
  });

  it("draws for lands, sacrificed or discarded, by either player (Eumidian Wastewaker)", () => {
    const b = mainPhase();
    const waker = b.play("Eumidian Wastewaker", 0);
    const land = b.play("Forest", 1);
    b.hand("Plains", 0);
    top(b, "Grizzly Bears", 0);
    top(b, "Hill Giant", 0);
    attacks(b, waker);
    setAgent(b.game, 0, { chooseModes: () => [0] });
    setAgent(b.game, 1, { chooseModes: () => [1], chooseSacrifice: () => [land.id] });
    const before = hand(b);
    fire(b, EventKind.ATTACKS, { objectId: waker.id, player: 0, amount: 1 });
    expect([buried(b), count(b, "Forest"), hand(b)]).toEqual([["Plains"], 0, before - 1 + 2]);
  });
});

describe("only when", () => {
  it("lets opponents cast at sorcery speed only (Teferi, Time Raveler)", () => {
    const b = mainPhase();
    const bolt = b.hand("Lightning Bolt", 1);
    const mine = b.hand("Lightning Bolt", 0);
    mana(b, 0);
    mana(b, 1);
    expect(castable(b, bolt, 1)).toBe(true);
    b.play("Teferi, Time Raveler", 0);
    expect([castable(b, bolt, 1), castable(b, mine, 0)]).toEqual([false, true]);
    b.game.activePlayer = 1;
    expect([castable(b, bolt, 1), castable(b, mine, 0)]).toEqual([true, true]);
    b.game.phase = Phase.BEGINNING;
    b.game.step = Step.UPKEEP;
    expect([castable(b, bolt, 1), castable(b, mine, 0)]).toEqual([false, true]);
  });

  it("stops abilities too, in any other player's turn (City of Solitude)", () => {
    const b = mainPhase();
    const bolt = b.hand("Lightning Bolt", 1);
    const ring = b.play("Sol Ring", 1);
    const mine = b.play("Sol Ring", 0);
    mana(b, 1);
    expect([castable(b, bolt, 1), mayActivate(b, ring, 1)]).toEqual([true, true]);
    b.play("City of Solitude", 0);
    expect([castable(b, bolt, 1), mayActivate(b, ring, 1), mayActivate(b, mine, 0)]).toEqual([false, false, true]);
    b.game.activePlayer = 1;
    expect([castable(b, bolt, 1), mayActivate(b, ring, 1), mayActivate(b, mine, 0)]).toEqual([true, true, false]);
  });

  it("is two spells a turn, in your own turn (Fires of Invention)", () => {
    const b = mainPhase();
    b.play("Fires of Invention", 0);
    mana(b);
    const third = b.hand("Lightning Bolt", 0);
    const theirs = b.hand("Lightning Bolt", 1);
    mana(b, 1);
    cast(b, "Lightning Bolt", { targets: [[-2]] });
    expect(castable(b, third, 0)).toBe(true);
    cast(b, "Lightning Bolt", { targets: [[-2]] });
    expect([castable(b, third, 0), castable(b, theirs, 1)]).toEqual([false, true]);
    b.game.players[0]!.spellsCast = 0;
    b.game.turnHistory.clear();
    b.game.activePlayer = 1;
    expect(castable(b, third, 0)).toBe(false);
  });
});

describe("cards put somewhere", () => {
  it("grows Laelia once for several cards exiled at once from library and graveyard, not from the battlefield", () => {
    const b = mainPhase();
    const laelia = b.play("Laelia, the Blade Reforged", 0);
    const counters = (): number => counterCount(b.game.objects.get(laelia.id)!, "+1/+1");
    exile(b.game, top(b, "Grizzly Bears"));
    resolveAll(b);
    expect(counters()).toBe(1);
    exile(b.game, b.graveyard("Hill Giant", 0));
    resolveAll(b);
    expect(counters()).toBe(2);
    exile(b.game, b.graveyard("Hill Giant", 1));
    exile(b.game, b.play("Hill Giant", 0));
    exile(b.game, b.hand("Hill Giant", 0));
    resolveAll(b);
    expect(counters()).toBe(2);
  });

  it("draws in your turn, for cards but not tokens (Ketramose)", () => {
    const b = mainPhase();
    b.play("Ketramose, the New Dawn", 0);
    const before = hand(b);
    exile(b.game, b.graveyard("Hill Giant", 1));
    resolveAll(b);
    expect([hand(b), life(b)[0]]).toEqual([before + 1, 39]);
    exile(b.game, b.play("Hill Giant", 1));
    resolveAll(b);
    expect(hand(b)).toBe(before + 2);
    b.game.activePlayer = 1;
    exile(b.game, b.graveyard("Hill Giant", 1));
    resolveAll(b);
    expect(hand(b)).toBe(before + 2);
  });
});

describe("one at a time", () => {
  it("deals 4 to one and 3 to each of up to two others (Drakuseth)", () => {
    const b = mainPhase(3);
    const dragon = b.play("Drakuseth, Maw of Flames", 0);
    const giant = b.play("Hill Giant", 1);
    attacks(b, dragon);
    aim(b, [[-2], [giant.id, -3]]);
    fire(b, EventKind.ATTACKS, { objectId: dragon.id, player: 0, amount: 1 });
    expect([...life(b), count(b, "Hill Giant")]).toEqual([40, 36, 37, 0]);
  });

  it("adds one {C} for a permanent tapped for {C}, none for coloured mana (Forsaken Monument)", () => {
    const b = mainPhase();
    b.play("Forsaken Monument", 0);
    const waste = b.play("Wastes", 0);
    const mountain = b.play("Mountain", 0);
    for (const [land, made] of [[mountain, 1], [waste, 2]] as const) {
      const pool = player(b.game, 0).manaPool;
      pool.buckets.clear();
      b.game.priorityPlayer = 0;
      const tapped = legalActions(b.game, 0).find((a) => a.source === land.id)!;
      perform(b.game, 0, tapped);
      resolveAll(b);
      expect(poolTotal(pool)).toBe(made);
    }
  });

  it("returns an artifact card of lesser mana value to hand (Scrap Trawler)", () => {
    const b = mainPhase();
    b.play("Scrap Trawler", 0);
    const ring = b.graveyard("Sol Ring", 0);
    const vault = b.play("Mind Stone", 0);
    const before = hand(b);
    aim(b, [[ring.id]]);
    dies(b, vault);
    expect([hand(b), buried(b)]).toEqual([before + 1, ["Mind Stone"]]);
  });

  it("takes one from each graveyard under your control (Breach the Multiverse)", () => {
    const b = mainPhase(3);
    b.graveyard("Hill Giant", 1);
    b.graveyard("Grizzly Bears", 0);
    cast(b, "Breach the Multiverse");
    expect([count(b, "Hill Giant", 0), count(b, "Grizzly Bears", 0), buried(b, 2).includes("Mountain")]).toEqual([1, 1, true]);
    expect(b.chars(onBoard(b, "Hill Giant")!).typeLine.subtypes).toEqual(expect.arrayContaining(["Giant", "Phyrexian"]));
  });

  it("exiles the top card after the shuffle and lets you play it free (Urza, Lord High Artificer)", () => {
    const b = mainPhase();
    for (const id of [...player(b.game, 0).library]) moveObject(b.game, b.game.objects.get(id)!, Zone.EXILE);
    b.game.exile.length = 0;
    top(b, "Grizzly Bears");
    const urza = b.play("Urza, Lord High Artificer", 0);
    activate(b, urza);
    const [bears] = b.game.exile.map((id) => b.game.objects.get(id)!);
    expect(bears && b.chars(bears).name).toBe("Grizzly Bears");
    player(b.game, 0).manaPool.buckets.clear();
    expect(castable(b, bears!, 0)).toBe(true);
  });
});

describe("the color of your choice", () => {
  it("becomes that one colour until end of turn (Spiritmonger)", () => {
    const b = mainPhase();
    const monger = b.play("Spiritmonger", 0);
    const blue = { chooseQuality: () => Color.BLUE };
    activate(b, monger, { more: blue }, 1);
    invalidateAllCharacteristics(b.game);
    expect(b.chars(b.game.objects.get(monger.id)!).colors).toBe(Color.BLUE);
  });

  it("is colorless if that is chosen (Giver of Runes)", () => {
    for (const [chosen, ringHits, boltHits] of [["colorless", false, true], [Color.RED, true, false]] as const) {
      const b = mainPhase();
      const giver = b.play("Giver of Runes", 0);
      giver.summoningSick = false;
      const bears = b.play("Grizzly Bears", 0);
      activate(b, giver, { targets: [[bears.id]], more: { chooseQuality: (_g: unknown, _p: number, kind: string) => (kind === "color" ? (chosen === "colorless" ? null : chosen) : chosen) } });
      const quality = b.chars(b.game.objects.get(bears.id)!).abilities.find((a) => a.keyword === "Protection")!.quality as { must_be_colorless?: boolean; colors_any?: number };
      expect([quality.must_be_colorless === true, Number(quality.colors_any ?? 0) === Color.RED]).toEqual([!ringHits, !boltHits]);
    }
  });
});

describe("the rest", () => {
  it("loses at the end step of the extra turn, not of this one (Final Fortune)", () => {
    const b = mainPhase();
    cast(b, "Final Fortune");
    expect(b.game.extraTurns).toEqual([0]);
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(b.game.players[0]!.hasLost).toBe(false);
    b.game.extraTurns.pop();
    for (const d of b.game.delayedTriggers as { extraTurnAt?: number; onlyTurn?: number }[]) if (d.extraTurnAt === 0) Object.assign(d, { extraTurnAt: undefined, onlyTurn: b.game.turn + 1 });
    b.game.turn += 1;
    fire(b, EventKind.END_STEP, { player: 0 });
    expect(b.game.players[0]!.hasLost).toBe(true);
  });

  it("takes two (Time Stretch)", () => {
    const b = mainPhase();
    cast(b, "Time Stretch", { targets: [[-1]] });
    expect(b.game.extraTurns).toEqual([0, 0]);
  });

  it("counts the one opponent with the most artifacts (Cavern-Hoard Dragon)", () => {
    const b = mainPhase(3);
    for (let i = 0; i < 3; i += 1) b.play("Sol Ring", 1);
    b.play("Sol Ring", 2);
    for (let i = 0; i < 9; i += 1) b.play("Mind Stone", 0);
    const dragon = b.hand("Cavern-Hoard Dragon", 0); // {7}{R}{R}
    player(b.game, 0).manaPool.buckets.clear();
    for (const id of [...b.game.battlefield]) if (b.game.objects.get(id)!.controller === 0) b.game.objects.get(id)!.tapped = true;
    const pay = (n: number): void => {
      for (let i = 0; i < n; i += 1) b.play("Mountain", 0);
    };
    pay(5);
    expect(castable(b, dragon, 0)).toBe(false);
    pay(1);
    expect(castable(b, dragon, 0)).toBe(true);
  });

  it("puts a graveyard on the bottom, or chooses nobody (Endurance)", () => {
    const b = mainPhase();
    b.graveyard("Hill Giant", 1);
    b.graveyard("Grizzly Bears", 1);
    enter(b, "Endurance", [[]]);
    expect(buried(b, 1)).toEqual(["Grizzly Bears", "Hill Giant"]);
    enter(b, "Endurance", [[-2]]);
    expect(buried(b, 1)).toEqual([]);
    expect(names(b, player(b.game, 1).library.slice(-2))).toEqual(["Grizzly Bears", "Hill Giant"]);
  });

  it("returns a Dragon creature card or an Ugin planeswalker card (Haven of the Spirit Dragon)", () => {
    for (const [name, legal] of [["Shivan Dragon", true], ["Ugin, the Spirit Dragon", true], ["Hill Giant", false]] as const) {
      const b = mainPhase();
      const haven = b.play("Haven of the Spirit Dragon", 0);
      const card = b.graveyard(name, 0);
      b.graveyard("Shivan Dragon", 1);
      mana(b);
      b.game.priorityPlayer = 0;
      expect(legalActions(b.game, 0).filter((a) => a.source === haven.id).length).toBe(legal ? 3 : 2);
      if (!legal) continue;
      activate(b, haven, { targets: [[card.id]] });
      expect(names(b, player(b.game, 0).hand)).toContain(name);
    }
  });

  it("returns a land card or an Elf card, and draws if there is neither (Roots of Wisdom)", () => {
    const b = mainPhase();
    for (const name of ["Hill Giant", "Hill Giant", "Llanowar Elves"]) top(b, name);
    cast(b, "Roots of Wisdom");
    expect(names(b, player(b.game, 0).hand)).toEqual(["Llanowar Elves"]);
    for (const name of ["Grizzly Bears", "Hill Giant", "Hill Giant", "Hill Giant"]) top(b, name);
    cast(b, "Roots of Wisdom");
    expect(names(b, player(b.game, 0).hand)).toEqual(["Grizzly Bears", "Llanowar Elves"]);
  });

  it("lets both be chosen with a commander on the battlefield (Jeska's Will)", () => {
    for (const commander of [false, true]) {
      const b = mainPhase();
      b.play("Grizzly Bears", 0).isCommander = commander;
      b.hand("Hill Giant", 1);
      const before = b.game.exile.length;
      cast(b, "Jeska's Will", { targets: [[-2]], more: { chooseModes: () => [0, 1] } });
      expect(b.game.exile.length - before).toBe(commander ? 3 : 0);
    }
  });

  it("wins with the second one cast, from the hand (Approach of the Second Sun)", () => {
    const b = mainPhase();
    cast(b, "Approach of the Second Sun");
    expect([life(b)[0], b.game.gameOver]).toEqual([47, false]);
    const library = player(b.game, 0).library;
    expect(names(b, library)).toContain("Approach of the Second Sun");
    cast(b, "Lightning Bolt", { targets: [[-2]] });
    b.game.activePlayer = 1;
    cast(b, "Approach of the Second Sun", { pid: 1 });
    b.game.activePlayer = 0;
    expect([life(b)[1], b.game.gameOver]).toEqual([44, false]);
    cast(b, "Approach of the Second Sun");
    expect(b.game.gameOver).toBe(true);
  });

  it("names a player with the most life, whose creatures can't block it (The Black Gate)", () => {
    const b = mainPhase(3);
    const gate = b.play("The Black Gate", 0);
    const bears = b.play("Grizzly Bears", 0);
    player(b.game, 2).life = 41;
    activate(b, gate, { targets: [[bears.id]] });
    const giants = [1, 2].map((pid) => b.play("Hill Giant", pid));
    expect(giants.map((giant) => canBlock(b.game, giant, bears))).toEqual([true, false]);
  });

  it("makes an Insect once a turn, for the first land cards (Crawling Sensation)", () => {
    const b = mainPhase();
    b.play("Crawling Sensation", 0);
    const bury = (name: string): void => {
      moveObject(b.game, b.hand(name, 0), Zone.GRAVEYARD);
      resolveAll(b);
    };
    bury("Hill Giant");
    expect(count(b, "Insect Token")).toBe(0);
    bury("Forest");
    bury("Forest");
    expect(count(b, "Insect Token")).toBe(1);
    b.play("Crawling Sensation", 0);
    bury("Forest");
    expect(count(b, "Insect Token")).toBe(1);
  });

  it("makes each hand as big as the biggest was (Jace's Archivist, Windfall)", () => {
    for (const name of ["Jace's Archivist", "Windfall"]) {
      const b = mainPhase();
      b.hand("Forest", 1);
      b.hand("Forest", 1);
      b.hand("Plains", 0);
      if (name === "Windfall") cast(b, name);
      else {
        const archivist = b.play(name, 0);
        archivist.summoningSick = false;
        activate(b, archivist);
      }
      expect([hand(b), hand(b, 1), buried(b, 1)]).toEqual([2, 2, ["Forest", "Forest"]]);
    }
  });

  it("is one token of three colours (Hazezon, Shaper of Sand)", () => {
    const b = mainPhase();
    b.play("Hazezon, Shaper of Sand", 0);
    enter(b, "Desert");
    expect(count(b, "Sand Warrior Token")).toBe(2);
    expect(b.chars(onBoard(b, "Sand Warrior Token")!).colors).toBe(Color.RED | Color.GREEN | Color.WHITE);
  });
});

describe("whenever an opponent attacks you with several", () => {
  const swing = (b: RealBoard, ...whom: number[]): void => {
    b.game.activePlayer = 1;
    const combat = newCombat();
    for (const defender of whom) {
      const bears = b.play("Grizzly Bears", 1);
      combat.attacking.set(bears.id, defender);
      combat.controllers.set(bears.id, 1);
    }
    b.game.combat = combat;
    fire(b, EventKind.ATTACKERS_DECLARED, { player: 1, amount: whom.length });
  };

  it("counts only those attacking you (Mangara, the Diplomat; Trouble in Pairs)", () => {
    for (const name of ["Mangara, the Diplomat", "Trouble in Pairs", "Everett K. Ross, Hapless Attaché"]) {
      for (const [whom, drawn] of [[[0, 0], 1], [[0, 2], 0], [[2, 2], 0], [[0, 0, 0], 1]] as const) {
        const b = mainPhase(3);
        b.play(name, 0);
        const before = hand(b);
        swing(b, ...whom);
        expect(hand(b) - before).toBe(drawn);
      }
    }
  });

  it("is also the second card drawn and the second spell cast each turn (Trouble in Pairs)", () => {
    const b = mainPhase();
    b.play("Trouble in Pairs", 0);
    const before = hand(b);
    for (const drawn of [0, 1, 1]) {
      draw(b.game, 1, 1);
      resolveAll(b);
      expect(hand(b) - before).toBe(drawn);
    }
    for (const drawn of [1, 2, 2]) {
      cast(b, "Lightning Bolt", { pid: 1, targets: [[-1]] });
      expect(hand(b) - before).toBe(drawn);
    }
  });

  it("skips an opponent's extra turns, not yours (Trouble in Pairs)", () => {
    const b = mainPhase();
    b.play("Trouble in Pairs", 0);
    b.game.turn = 5;
    const turns: number[] = [];
    b.game.extraTurns = [0, 1, 1];
    b.game.activePlayer = 0;
    setAgent(b.game, 0, {});
    setAgent(b.game, 1, {});
    for (let i = 0; i < 2; i += 1) {
      b.game.activePlayer = nextActivePlayer(b.game);
      turns.push(b.game.activePlayer);
    }
    expect(turns).toEqual([0, 1]);
  });
});

describe("the exiled card's owner", () => {
  it("gets a token as big as its mana value (Skyclave Apparition)", () => {
    const b = mainPhase();
    const angel = b.play("Hill Giant", 1); // {3}{R}
    const cat = enter(b, "Skyclave Apparition", [[angel.id]]);
    expect([count(b, "Hill Giant"), names(b, b.game.exile)]).toEqual([0, ["Hill Giant"]]);
    dies(b, cat);
    const token = onBoard(b, "Illusion Token")!;
    expect([token.controller, ...size(b, token)]).toEqual([1, 4, 4]);
  });

  it("may cast it again (Spell Queller)", () => {
    const b = mainPhase();
    const giant = b.hand("Hill Giant", 1);
    mana(b, 1);
    b.game.activePlayer = 1;
    b.game.priorityPlayer = 1;
    perform(b.game, 1, legalActions(b.game, 1).find((a) => a.source === giant.id)!);
    const queller = enter(b, "Spell Queller", [[b.game.stack.at(-1)!]]);
    expect([count(b, "Hill Giant"), names(b, b.game.exile)]).toEqual([0, ["Hill Giant"]]);
    setAgent(b.game, 1, yes);
    dies(b, queller);
    expect([count(b, "Hill Giant", 1), b.game.exile.length]).toEqual([1, 0]);
  });
});

describe("at most", () => {
  const paying = (b: RealBoard, chooseX: (g: unknown, p: number, s: number, most: number) => number): void => {
    player(b.game, 0).manaPool.buckets.clear();
    for (let i = 0; i < 5; i += 1) b.play("Mountain", 0);
    setAgent(b.game, 0, { ...yes, chooseX });
  };

  it("pays no more than the life gained that time (Well of Lost Dreams)", () => {
    for (const [gained, drawn] of [[3, 3], [8, 5]] as const) {
      const b = mainPhase();
      b.play("Well of Lost Dreams", 0);
      paying(b, (_g, _p, _s, most) => most);
      const before = hand(b);
      gainLife(b.game, 0, gained);
      resolveAll(b);
      expect(hand(b) - before).toBe(drawn);
    }
  });

  it("pays no more than the life gained this turn (Shanna, Purifying Blade)", () => {
    for (const [asked, drawn] of [[1, 1], [9, 4]] as const) {
      const b = mainPhase();
      b.play("Shanna, Purifying Blade", 0);
      gainLife(b.game, 0, 3);
      gainLife(b.game, 0, 1);
      const before = hand(b);
      paying(b, () => asked);
      fire(b, EventKind.END_STEP, { player: 0 });
      expect(hand(b) - before).toBe(drawn);
    }
  });

  it("casts creature cards at instant speed, and only those (Teferi, Mage of Zhalfir)", () => {
    const b = mainPhase();
    b.game.activePlayer = 1;
    const bears = b.hand("Grizzly Bears", 0);
    const theirs = b.hand("Grizzly Bears", 1);
    const ring = b.hand("Sol Ring", 0);
    mana(b);
    mana(b, 1);
    expect(castable(b, bears, 0)).toBe(false);
    b.play("Teferi, Mage of Zhalfir", 0);
    expect([castable(b, bears, 0), castable(b, ring, 0), castable(b, theirs, 1)]).toEqual([true, false, true]);
    b.game.phase = Phase.BEGINNING;
    b.game.step = Step.UPKEEP;
    expect([castable(b, bears, 0), castable(b, theirs, 1)]).toEqual([true, false]);
  });
});

describe("each player who ...", () => {
  it("brings everyone to five lands (Natural Balance)", () => {
    const b = mainPhase(3);
    for (const [pid, lands] of [[0, 7], [1, 3], [2, 5]] as const) for (let i = 0; i < lands; i += 1) b.play("Forest", pid);
    setAgent(b.game, 1, yes);
    setAgent(b.game, 2, yes);
    cast(b, "Natural Balance");
    const lands = [0, 1, 2].map((pid) => b.game.battlefield.filter((id) => b.game.objects.get(id)!.controller === pid).length);
    expect(lands).toEqual([5, 5, 5]);
    expect([player(b.game, 1).library.length, player(b.game, 2).library.length]).toEqual([3, 5]);
  });

  it("repeats for a land card (Sin, Spira's Punishment)", () => {
    const b = mainPhase();
    for (const name of ["Forest", "Forest", "Hill Giant", "Lightning Bolt"]) b.graveyard(name, 0);
    enter(b, "Sin, Spira's Punishment");
    expect([count(b, "Hill Giant"), b.game.exile.length, count(b, "Forest"), buried(b).includes("Lightning Bolt")]).toEqual([1, 1 + count(b, "Forest"), b.game.exile.length - 1, true]);
    expect(onBoard(b, "Hill Giant")!.tapped).toBe(true);
  });
});

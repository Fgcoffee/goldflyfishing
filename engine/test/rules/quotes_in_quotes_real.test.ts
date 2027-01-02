/** Abilities quoted inside quoted abilities, and what they give (CR 113.3, 604.1); the printed mana cost (CR 202.1b); damage as though unblocked (CR 510.1b-c). */
import { describe, expect, it } from "vitest";

import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addCounters } from "../../src/rules/cr100_game_concepts/actions";
import { newManaPool, poolSnapshot } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, settle } from "../../src/rules/cr100_game_concepts/priority";
import { dealCombatDamage, declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { couldProduce } from "../../src/rules/cr600_spells_and_abilities/mana_host";
import { newResolution, resolveManaAbility } from "../../src/rules/cr600_spells_and_abilities/resolve";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { activate, cast, dies, enter, life, mainPhase, mana, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import documents from "./quotes_in_quotes_cards.json";

addRealDocuments(documents as unknown as CardDocument[]);

const stack = (b: RealBoard, name: string, pid = 0): void => {
  moveObject(b.game, b.hand(name, pid), Zone.LIBRARY, { toTop: true });
};
const legalLoyalty = (b: RealBoard, obj: GameObject): number => {
  b.game.priorityPlayer = 0;
  return legalActions(b.game, 0).filter((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === obj.id).length;
};
const permanentsOf = (b: RealBoard, pid: number): string[] => names(b, b.game.battlefield.filter((id) => b.game.objects.get(id)!.controller === pid));

describe("a quotation in a quotation", () => {
  it("Urza's Saga: the Saga makes Constructs that count your artifacts", () => {
    const b = mainPhase();
    const saga = enter(b, "Urza's Saga");
    addCounters(b.game, saga, "lore", 1);
    resolveAll(b);
    b.play("Sol Ring", 0);
    mana(b);
    expect(activate(b, saga)).toBe(true);
    const construct = onBoard(b, "Construct Token")!;
    expect(size(b, construct)).toEqual([2, 2]); // Sol Ring and itself
    b.play("Sol Ring", 1);
    expect(size(b, construct)).toEqual([2, 2]);
    b.play("Sol Ring", 0);
    expect(size(b, construct)).toEqual([3, 3]);
  });

  it("Urza's Saga, chapter III: a mana cost of {0} or {1}, not a mana value of 0 or 1", () => {
    for (const [name, found] of [["Ancient Den", false], ["Esper Sentinel", false], ["Mox Amber", true], ["Sol Ring", true], ["Walking Ballista", false]] as const) {
      const b = mainPhase();
      const saga = enter(b, "Urza's Saga");
      addCounters(b.game, saga, "lore", 1);
      resolveAll(b);
      for (let i = 0; i < 3; i++) stack(b, "Forest");
      stack(b, name);
      addCounters(b.game, saga, "lore", 1);
      resolveAll(b);
      expect([name, permanentsOf(b, 0)]).toEqual([name, found ? [name] : []]); // and the Saga is gone (CR 714.4)
    }
  });

  it("Reef Worm: a Fish, then a Whale, then a Kraken, then nothing", () => {
    const b = mainPhase();
    let next = b.play("Reef Worm", 0);
    for (const [name, big] of [["Fish Token", 3], ["Whale Token", 6], ["Kraken Token", 9]] as const) {
      dies(b, next);
      next = onBoard(b, name)!;
      expect(size(b, next)).toEqual([big, big]);
    }
    dies(b, next);
    expect(permanentsOf(b, 0)).toEqual([]);
  });

  it("Koth's emblem: your Mountains deal damage", () => {
    const b = mainPhase();
    const koth = b.play("Koth of the Hammer", 0);
    addCounters(b.game, koth, "loyalty", 5);
    expect(activate(b, koth, {}, legalLoyalty(b, koth) - 1)).toBe(true);
    const mountain = b.play("Mountain", 0);
    expect(activate(b, mountain, { targets: [[-2]] })).toBe(true);
    expect(life(b)).toEqual([40, 39]);
    expect(activate(b, b.play("Mountain", 1), { pid: 1, targets: [[-1]] })).toBe(false);
  });

  it("Elspeth's Talent: the planeswalker's new loyalty ability", () => {
    const b = mainPhase();
    const koth = b.play("Koth of the Hammer", 0);
    addCounters(b.game, koth, "loyalty", 3);
    mana(b);
    cast(b, "Elspeth's Talent", { targets: [[koth.id]] });
    expect(activate(b, koth, {}, legalLoyalty(b, koth) - 1)).toBe(true);
    expect(permanentsOf(b, 0).filter((n) => n === "Soldier Token")).toHaveLength(3);
    expect(activate(b, koth, {}, 0)).toBe(false); // one loyalty ability a turn, whoever gave it (CR 606.3)
  });

  it("Jubilant Skybonder: a spell aimed at your flyer costs {2} more", () => {
    const b = mainPhase();
    b.play("Jubilant Skybonder", 0);
    const bear = b.play("Grizzly Bears", 0);
    const angel = b.play("Serra Angel", 0);
    const paid = (target: GameObject): number => {
      player(b.game, 1).manaPool = newManaPool();
      cast(b, "Lightning Bolt", { pid: 1, targets: [[target.id]] });
      return 54 - poolSnapshot(player(b.game, 1).manaPool).reduce((sum, [, n]) => sum + n, 0);
    };
    expect([paid(bear), paid(angel)]).toEqual([1, 3]);
  });
});

describe("as though it weren't blocked", () => {
  function attack(b: RealBoard, attacker: GameObject, blocker: GameObject, more: Record<string, unknown> = {}): void {
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    setAgent(b.game, 0, { declareAttackers: () => new Map([[attacker.id, 1]]), ...more });
    setAgent(b.game, 1, { declareBlockers: () => new Map([[blocker.id, [attacker.id]]]) });
    declareAttackers(b.game);
    settle(b.game);
    declareBlockers(b.game);
    settle(b.game);
    dealCombatDamage(b.game);
    settle(b.game);
  }

  it("Rhox: all of it to the player, or to what blocks it", () => {
    for (const through of [true, false]) {
      const b = mainPhase();
      const wall = b.play("Hill Giant", 1);
      attack(b, b.play("Rhox", 0), wall, { assignAsThoughUnblocked: () => through });
      expect([through, life(b)[1], onBoard(b, "Hill Giant") !== undefined]).toEqual([through, through ? 35 : 40, through]);
    }
  });

  it("Proud Wildbonder: your creatures with trample, not the others", () => {
    for (const name of ["Colossal Dreadmaw", "Hill Giant"]) {
      const b = mainPhase();
      b.play("Proud Wildbonder", 0);
      attack(b, b.play(name, 0), b.play("Serra Angel", 1));
      expect([name, life(b)[1]]).toEqual([name, name === "Hill Giant" ? 40 : 34]);
    }
  });
});

describe("mana of that type, of its colours", () => {
  const tap = (b: RealBoard, obj: GameObject, colour: Color): [number, number][] => {
    player(b.game, obj.controller).manaPool = newManaPool();
    const abilities = characteristicsOf(b.game, obj).abilities as readonly { effects?: { rule?: string }[] }[];
    const ability = abilities.find((a) => a.effects?.some((e) => e.rule === "mana-colour-limit"))!;
    resolveManaAbility(newResolution(b.game, obj.id, obj.controller, { manaColor: colour }), ability.effects as never, { tapped: true });
    return poolSnapshot(player(b.game, obj.controller).manaPool).map(([k, n]) => [k.color, n]);
  };

  it("Incubation Druid: one mana, or three of that type with a +1/+1 counter; colorless too", () => {
    const b = mainPhase();
    const druid = b.play("Incubation Druid", 0);
    b.play("Island", 0);
    expect(tap(b, druid, Color.GREEN)).toEqual([[Color.BLUE, 1]]);
    addCounters(b.game, druid, "+1/+1", 1);
    expect(tap(b, druid, Color.BLUE)).toEqual([[Color.BLUE, 3]]);
    const c = mainPhase();
    const other = c.play("Incubation Druid", 0);
    c.play("Wastes", 0);
    addCounters(c.game, other, "+1/+1", 1);
    expect(tap(c, other, Color.BLUE)).toEqual([[0, 3]]);
  });

  it("Katilda and Corrupted Grafstone: its own colours, and a graveyard's", () => {
    const b = mainPhase();
    b.play("Katilda, Dawnhart Prime", 0);
    const human = b.play("Thalia, Guardian of Thraben", 0);
    expect(couldProduce(b.game, human, 0).colours).toBe(Color.WHITE);
    const stone = b.play("Corrupted Grafstone", 0);
    expect(couldProduce(b.game, stone, 0).colours).toBe(0);
    b.graveyard("Lightning Bolt", 0);
    b.graveyard("Giant Growth", 1);
    expect(couldProduce(b.game, stone, 0).colours).toBe(Color.RED);
  });
});

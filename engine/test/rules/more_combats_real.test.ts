// Additional combat phases (CR 500.8), what comes with them, exert (CR
// 701.43), and what asks which combat it is or who has attacked so far.
import { describe, expect, it } from "vitest";
import type { CardDocument } from "../../src/ir";
import { Phase, Step } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import "../../src/rules/match";
import { ActionKind, PASS } from "../../src/rules/cr100_game_concepts/priority";
import { DEFAULT_TURN_OPTIONS, takeTurn } from "../../src/rules/cr500_turn_structure/turn";
import { legalActions } from "../../src/rules/legality";
import { addCounters } from "../../src/rules/cr100_game_concepts/actions";
import { setAgent } from "./agent_util";
import { cast, enter, life, mainPhase, mana, names, onBoard, size, untapStepOf } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./more_combats_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

/** Who attacks in each combat of the turn: names; those that can't are left out. */
type Attacks = readonly (readonly string[])[];

/**
 * Player 0's whole turn. `spell` is cast at the first chance once `when` holds;
 * the nth combat's attackers are `attacks[n]`. What came of it: the phases in
 * order (C a combat, M a main phase) and who really attacked in each combat.
 */
function turn(b: RealBoard, attacks: Attacks, { spell = "", when = Phase.PRECOMBAT_MAIN, more = {} }: { spell?: string; when?: Phase; more?: Record<string, unknown> } = {}): { order: string; attacked: string[][] } {
  let order = "";
  const attacked: string[][] = [];
  const card = spell === "" ? null : b.hand(spell);
  const before = b.game.observer;
  b.game.observer = (g, e) => {
    before?.(g, e);
    if (e.kind === EventKind.PHASE_BEGAN && (e.amount === Phase.COMBAT || g.phase === Phase.COMBAT)) order += "C";
    else if (e.kind === EventKind.PHASE_BEGAN && (g.phase === Phase.PRECOMBAT_MAIN || g.phase === Phase.POSTCOMBAT_MAIN)) order += "M";
  };
  let cast = card === null;
  setAgent(b.game, 0, {
    chooseAction: (g: Game) => {
      if (cast || g.phase !== when || g.step !== Step.MAIN || g.stack.length > 0) return PASS;
      cast = true;
      mana(b, 0);
      return legalActions(g, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card!.id) ?? PASS;
    },
    declareAttackers: (_g: Game, _p: number, candidates: readonly GameObject[]) => {
      const wanted = attacks[attacked.length] ?? [];
      const chosen = candidates.filter((o) => wanted.includes(b.chars(o).name));
      attacked.push(chosen.map((o) => b.chars(o).name).sort());
      return new Map(chosen.map((o) => [o.id, 1]));
    },
    ...more,
  });
  takeTurn(b.game, { ...DEFAULT_TURN_OPTIONS });
  return { order, attacked };
}

const always = { chooseExert: () => true };

describe("exert (CR 701.43)", () => {
  it("Gust Walker: bigger and flying this turn, still tapped through its next untap step", () => {
    const b = mainPhase(2);
    const walker = b.play("Gust Walker");
    const flew: number[] = [];
    turn(b, [["Gust Walker"]], { more: { ...always } });
    flew.push(life(b)[1]!);
    expect(flew).toEqual([37]); // 2/2 and +1/+1
    expect(b.game.objects.get(walker.id)!.tapped).toBe(true);
    untapStepOf(b, 1); // not its controller's
    expect(walker.tapped).toBe(true);
    untapStepOf(b, 0);
    expect(walker.tapped).toBe(true);
    untapStepOf(b, 0);
    expect(walker.tapped).toBe(false);
  });

  it("not exerted, it's an ordinary attack", () => {
    const b = mainPhase(2);
    const walker = b.play("Gust Walker");
    turn(b, [["Gust Walker"]]);
    expect(life(b)[1]).toBe(38);
    untapStepOf(b, 0);
    expect(walker.tapped).toBe(false);
  });

  it("Glorybringer: 4 damage to a creature an opponent controls, on exerting it only", () => {
    for (const exerted of [true, false]) {
      const b = mainPhase(2);
      b.play("Glorybringer");
      const angel = b.play("Serra Angel", 1);
      turn(b, [["Glorybringer"]], { more: { chooseExert: () => exerted, chooseTargets: () => [[angel.id]] } });
      expect(onBoard(b, "Serra Angel") === undefined).toBe(exerted);
    }
  });

  it("Combat Celebrant: one more combat, not one each time it attacks", () => {
    const b = mainPhase(2);
    b.play("Combat Celebrant");
    b.play("Grizzly Bears");
    const { order, attacked } = turn(b, [["Combat Celebrant", "Grizzly Bears"], ["Combat Celebrant", "Grizzly Bears"], ["Grizzly Bears"]], { more: always });
    expect(order).toBe("MCCM");
    // "All other creatures": the Celebrant itself stays tapped.
    expect(attacked).toEqual([["Combat Celebrant", "Grizzly Bears"], ["Grizzly Bears"]]);
  });

  it("Resolute Survivors: whenever you exert any creature", () => {
    const b = mainPhase(3);
    b.play("Resolute Survivors");
    b.play("Gust Walker");
    turn(b, [["Gust Walker"]], { more: always });
    expect(life(b)).toEqual([41, 36, 39]);
  });
});

describe("additional combat phases (CR 500.8)", () => {
  it("Karlach: after the first combat only, with the attackers untapped and first strike", () => {
    const b = mainPhase(2);
    b.play("Karlach, Fury of Avernus");
    b.play("Grizzly Bears");
    const all = ["Karlach, Fury of Avernus", "Grizzly Bears"];
    const { order, attacked } = turn(b, [all, all, all]);
    expect(order).toBe("MCCM");
    expect(attacked).toEqual([[...all].sort(), [...all].sort()]);
    expect(life(b)[1]).toBe(40 - 2 * (5 + 2));
  });

  it("Finest Hour: attacking alone in the first combat", () => {
    const b = mainPhase(2);
    b.play("Finest Hour");
    b.play("Grizzly Bears");
    const { order, attacked } = turn(b, [["Grizzly Bears"], ["Grizzly Bears"], ["Grizzly Bears"]]);
    expect(order).toBe("MCCM");
    expect(attacked.length).toBe(2);
    expect(life(b)[1]).toBe(40 - 3 - 4); // exalted each time, until end of turn
    const two = mainPhase(2);
    two.play("Finest Hour");
    two.play("Grizzly Bears");
    two.play("Gust Walker");
    expect(turn(two, [["Grizzly Bears", "Gust Walker"]]).order).toBe("MCM");
  });

  it("Godo: the first time it attacks each turn", () => {
    const b = mainPhase(2);
    b.play("Godo, Bandit Warlord");
    const godo = ["Godo, Bandit Warlord"];
    const { order, attacked } = turn(b, [godo, godo, godo]);
    expect(order).toBe("MCCM");
    expect(attacked).toEqual([godo, godo]);
    expect(life(b)[1]).toBe(34);
  });

  it("Relentless Assault: a combat and another main phase after this one", () => {
    const b = mainPhase(2);
    b.play("Grizzly Bears");
    b.play("Gust Walker"); // didn't attack
    const { order, attacked } = turn(b, [["Grizzly Bears"], ["Grizzly Bears"]], { spell: "Relentless Assault", when: Phase.POSTCOMBAT_MAIN });
    expect(order).toBe("MCMCM");
    expect(attacked).toEqual([["Grizzly Bears"], ["Grizzly Bears"]]);
  });

  it("World at War: after the second main phase, and the untapping waits for it", () => {
    const b = mainPhase(2);
    b.play("Grizzly Bears");
    const { order, attacked } = turn(b, [["Grizzly Bears"], ["Grizzly Bears"]], { spell: "World at War" });
    expect(order).toBe("MCMCM");
    expect(attacked).toEqual([["Grizzly Bears"], ["Grizzly Bears"]]);
  });

  it("Full Throttle: two more, untapping what attacked at the beginning of each", () => {
    const b = mainPhase(2);
    b.play("Grizzly Bears");
    const bears = ["Grizzly Bears"];
    const { order, attacked } = turn(b, [bears, bears, bears], { spell: "Full Throttle" });
    expect(order).toBe("MCCCM");
    expect(attacked).toEqual([bears, bears, bears]);
  });

  it("Bumi: only land creatures can attack in the combat it gives", () => {
    const b = mainPhase(2);
    const land = b.play("Mountain");
    enter(b, "Bumi, Unleashed", [[land.id]]).summoningSick = false;
    land.tapped = true;
    b.play("Grizzly Bears");
    const all = ["Bumi, Unleashed", "Grizzly Bears", "Mountain"];
    const { order, attacked } = turn(b, [["Bumi, Unleashed"], all]);
    expect(order).toBe("MCCM");
    expect(attacked).toEqual([["Bumi, Unleashed"], ["Mountain"]]); // the land untapped by then
  });

  it("Moraug: a combat for each land in your main phase, and +1/+0 for each attack of its own", () => {
    const b = mainPhase(2);
    const moraug = b.play("Moraug, Fury of Akoum");
    b.play("Grizzly Bears");
    let entered = false;
    const play = (g: Game): unknown => {
      if (entered || g.phase !== Phase.PRECOMBAT_MAIN || g.step !== Step.MAIN) return PASS;
      entered = true;
      const land = b.hand("Mountain");
      return legalActions(g, 0).find((a) => a.kind === ActionKind.PLAY_LAND && a.source === land.id) ?? PASS;
    };
    const sizes: unknown[] = [];
    const own = "Moraug, Fury of Akoum";
    const wanted = [[own], [own, "Grizzly Bears"]]; // the one it gives comes first
    let n = 0;
    const { order } = turn(b, [], {
      more: {
        chooseAction: play,
        declareAttackers: (_g: Game, _p: number, candidates: readonly GameObject[]) => {
          sizes.push([size(b, moraug), size(b, onBoard(b, "Grizzly Bears")!)]);
          const chosen = candidates.filter((o) => wanted[n]!.includes(b.chars(o).name));
          n += 1;
          return new Map(chosen.map((o) => [o.id, 1]));
        },
      },
    });
    expect(order).toBe("MCCM");
    expect(sizes).toEqual([[[6, 6], [2, 2]], [[7, 6], [2, 2]]]);
    expect(life(b)[1]).toBe(40 - 7 - 3); // tapped, it stays home in the second
  });
});

describe("what a trigger asks of the attack", () => {
  it("Battle Cry Goblin's pack tactics: total power 6 or more this combat", () => {
    for (const [companion, tokens] of [["Serra Angel", 1], ["Grizzly Bears", 0]] as const) {
      const b = mainPhase(2);
      b.play("Battle Cry Goblin");
      b.play(companion);
      turn(b, [["Battle Cry Goblin", companion]]);
      const goblins = names(b, b.game.battlefield).filter((n) => n === "Goblin Token");
      expect(goblins.length).toBe(tokens);
      if (tokens > 0) expect(life(b)[1]).toBe(40 - 2 - 4 - 1); // it attacks too
    }
  });

  it("Vrestin: a counter on each Insect that attacks, once", () => {
    const b = mainPhase(2);
    const vrestin = b.play("Vrestin, Menoptra Leader");
    addCounters(b.game, vrestin, "+1/+1", 1); // or it dies as a 0/0
    const walker = b.play("Gust Walker");
    turn(b, [["Vrestin, Menoptra Leader", "Gust Walker"]]);
    expect(vrestin.counters.get("+1/+1")).toBe(2);
    expect(walker.counters.get("+1/+1")).toBeUndefined();
  });

  it("Lara Croft: at end of combat, a Treasure if you attacked, with anything", () => {
    for (const attacks of [[["Grizzly Bears"]], [[]]]) {
      const b = mainPhase(2);
      b.play("Lara Croft, Tomb Raider");
      b.play("Grizzly Bears");
      turn(b, attacks);
      expect(onBoard(b, "Treasure Token") !== undefined).toBe(attacks[0]!.length > 0);
    }
  });
});

describe("as though it had flash if you pay more", () => {
  it("Rout: at sorcery speed for its cost, any time for {2} more", () => {
    const b = mainPhase(2);
    b.play("Grizzly Bears", 1);
    const rout = b.hand("Rout");
    const costs = (): number => legalActions(b.game, 0).filter((a) => a.source === rout.id).length;
    mana(b, 0);
    b.game.priorityPlayer = 0;
    expect(costs()).toBeGreaterThan(0);
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.BEGINNING_OF_COMBAT;
    expect(costs()).toBe(1);
    player(b.game, 0).manaPool.buckets.clear();
    expect(costs()).toBe(0);
    expect(cast(b, "Rout")).toBe(true);
    expect(onBoard(b, "Grizzly Bears")).toBeUndefined();
  });
});

/** "Costs {N} more to cast" by when, from where, how often, what it targets or its name (CR 601.2f), on real cards. */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Zone } from "../../src/kernel/enums";
import { event, EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind, newManaPool } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { emit } from "../../src/rules/emit";
import { legalActions } from "../../src/rules/legality";
import { playerTarget } from "../../src/kernel/ids";
import { aim, life, mainPhase, resolveAll } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./taxes_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

/** Whether player `pid` can cast this card with exactly this much red mana, at these targets. */
function castFor(b: RealBoard, card: GameObject, amount: number, targets: number[][] = [], pid = 1): boolean {
  player(b.game, pid).manaPool = newManaPool();
  if (amount > 0) addMana(player(b.game, pid).manaPool, manaKind(8), amount);
  b.game.priorityPlayer = pid;
  aim(b, targets, pid);
  const action = legalActions(b.game, pid).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  return action !== undefined && perform(b.game, pid, { ...action, targets });
}
/** The least red mana `make`'s card can be cast for. */
function price(setUp: () => [RealBoard, GameObject, number[][]], pid = 1): number {
  for (let n = 0; n < 12; n += 1) {
    const [b, card, targets] = setUp();
    if (castFor(b, card, n, targets, pid)) return n;
  }
  return -1;
}
const shockAt = (mine: string[], target: (b: RealBoard, made: GameObject[]) => number, more: (b: RealBoard, made: GameObject[]) => void = () => {}) => () => {
  const b = mainPhase();
  const made = mine.map((name) => b.play(name));
  more(b, made);
  return [b, b.hand("Shock", 1), [[target(b, made)]]] as [RealBoard, GameObject, number[][]];
};
const you = () => playerTarget(0);

describe("by target", () => {
  it("Terror of the Peaks: 3 life, not mana, and only for a spell at it", () => {
    const b = mainPhase();
    const [terror, bears] = [b.play("Terror of the Peaks"), b.play("Grizzly Bears")];
    expect(castFor(b, b.hand("Shock", 1), 1, [[terror.id]])).toBe(true);
    expect(life(b)).toEqual([40, 37]);
    resolveAll(b);
    expect(castFor(b, b.hand("Shock", 1), 1, [[bears.id]])).toBe(true);
    expect(life(b)).toEqual([40, 37]);
    player(b.game, 1).life = 2; // CR 119.4: can't pay 3
    expect(castFor(b, b.hand("Shock", 1), 1, [[terror.id]])).toBe(false);
  });
  it("Esior: a commander you control", () => {
    expect(price(shockAt(["Esior, Wardwing Familiar", "Grizzly Bears"], (_b, [, bears]) => bears!.id))).toBe(1);
    expect(price(shockAt(["Esior, Wardwing Familiar", "Grizzly Bears"], (_b, [, bears]) => bears!.id, (_b, [, bears]) => (bears!.isCommander = true)))).toBe(4);
  });
  it("Hinata: {1} for each target of theirs", () => {
    expect(price(shockAt(["Hinata, Dawn-Crowned"], you))).toBe(2);
    expect(price(shockAt([], you))).toBe(1);
  });
});

describe("whatever it targets", () => {
  it("Defense Grid: {3} except in the caster's own turn, its controller included", () => {
    expect(price(shockAt(["Defense Grid"], you))).toBe(4);
    expect(price(shockAt(["Defense Grid"], you, (b) => (b.game.activePlayer = 1)))).toBe(1);
  });
  it("Paladin Class: in your turn only", () => {
    expect(price(shockAt(["Paladin Class"], you))).toBe(2);
    expect(price(shockAt(["Paladin Class"], you, (b) => (b.game.activePlayer = 1)))).toBe(1);
  });
  it("Damping Sphere: {1} for each spell that player cast before it this turn", () => {
    const before = (n: number, who: number) => (b: RealBoard) => {
      for (let i = 0; i < n; i += 1) emit(b.game, event(EventKind.CAST_SPELL, { player: who, objectId: b.play("Grizzly Bears", who).id }));
    };
    expect(price(shockAt(["Damping Sphere"], you))).toBe(1);
    expect(price(shockAt(["Damping Sphere"], you, before(2, 1)))).toBe(3);
    expect(price(shockAt(["Damping Sphere"], you, before(2, 0)))).toBe(1);
  });
  it("Disruptor Flute: the chosen name", () => {
    expect(price(shockAt(["Disruptor Flute"], you, (_b, [flute]) => (flute!.chosenName = "Shock")))).toBe(4);
    expect(price(shockAt(["Disruptor Flute"], you, (_b, [flute]) => (flute!.chosenName = "Think Twice")))).toBe(1);
  });
  it("Aven Interrupter: from the graveyard, not from the hand", () => {
    const from = (zone: "graveyard" | "hand") => () => {
      const b = mainPhase();
      b.play("Aven Interrupter");
      return [b, b[zone]("Firebolt", 1), [[playerTarget(0)]]] as [RealBoard, GameObject, number[][]];
    };
    const sorcery = (zone: "graveyard" | "hand") => price(() => {
      const [b, card, targets] = from(zone)();
      b.game.activePlayer = 1;
      return [b, card, targets];
    });
    expect(sorcery("hand")).toBe(1);
    expect(sorcery("graveyard")).toBe(7); // flashback {4}{R}, and {2}
  });
});
void Zone;

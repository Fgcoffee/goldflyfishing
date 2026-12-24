/**
 * Attaching what the card says (CR 701.3, F150). Only the first match was
 * ever attached, whatever was targeted, and "any number of" and "all" were one.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import type { ObjectId } from "../../src/kernel/ids";
import { attach } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { addRealDocuments, RealBoard } from "./real_cards";
import DOCS from "./attach_cards.json";

addRealDocuments(DOCS as unknown as CardDocument[]);

function board(): RealBoard {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const c of [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN]) addMana(player(b.game, 0).manaPool, manaKind(c), 9);
  return b;
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
function use(b: RealBoard, card: GameObject, kind: ActionKind, nth = 0): void {
  const act = legalActions(b.game, 0).filter((a) => a.kind === kind && a.source === card.id)[nth]!;
  expect(act, `${card.id} can be used`).toBeDefined();
  expect(perform(b.game, 0, act)).toBe(true);
  resolveAll(b);
}
/** Answers each choice of targets with the offered objects among `wanted`. */
const targeting = (b: RealBoard, ...wanted: GameObject[]): void => {
  setAgent(b.game, 0, {
    chooseTargets: (_g: unknown, _p: unknown, _s: unknown, slots: { candidates?: ObjectId[] }[] | ObjectId[][]) =>
      wanted.slice(0, Math.max(slots.length, 1)).map((o) => [o.id]),
  });
};

describe("attaching (CR 701.3)", () => {
  it("Brass Squire: the targeted Equipment goes to the targeted creature", () => {
    const b = board();
    const [squire, first, second, bears] = ["Brass Squire", "Bonesplitter", "Leonin Scimitar", "Grizzly Bears"].map((n) => b.play(n, 0)) as [GameObject, GameObject, GameObject, GameObject];
    targeting(b, bears, second);
    use(b, squire, ActionKind.ACTIVATE_ABILITY);
    expect([first.attachedTo, second.attachedTo]).toEqual([0, bears.id]);
  });

  it("Balan attaches all Equipment its controller has, and no one else's", () => {
    const b = board();
    const balan = b.play("Balan, Wandering Knight", 0);
    const mine = [b.play("Bonesplitter", 0), b.play("Leonin Scimitar", 0)];
    const theirs = b.play("Bonesplitter", 1);
    use(b, balan, ActionKind.ACTIVATE_ABILITY);
    expect(mine.map((o) => o.attachedTo)).toEqual([balan.id, balan.id]);
    expect(theirs.attachedTo).toBe(0);
  });

  it("Meltstrider's Gear attaches itself as it enters", () => {
    const b = board();
    const older = b.play("Bonesplitter", 0);
    const bears = b.play("Grizzly Bears", 0);
    use(b, b.hand("Meltstrider's Gear", 0), ActionKind.CAST_SPELL);
    const gear = [...b.game.battlefield].map((id) => b.game.objects.get(id)!).find((o) => characteristicsOf(b.game, o).name === "Meltstrider's Gear")!;
    expect([gear.attachedTo, older.attachedTo]).toEqual([bears.id, 0]);
    const { power, toughness } = characteristicsOf(b.game, bears);
    expect([power, toughness]).toEqual([4, 3]);
  });

  it("Nahiri: the player picks an Equipment for the new Kor, or none", () => {
    for (const pick of [true, false]) {
      const b = board();
      const nahiri = b.play("Nahiri, the Lithomancer", 0);
      const [, second] = [b.play("Bonesplitter", 0), b.play("Leonin Scimitar", 0)];
      const offered: number[] = [];
      setAgent(b.game, 0, {
        chooseOptional: () => pick,
        chooseObjects: (_g: unknown, _p: unknown, _e: unknown, from: GameObject[]) => {
          offered.push(from.length);
          return [second];
        },
      });
      use(b, nahiri, ActionKind.ACTIVATE_ABILITY);
      const kor = b.game.battlefield.at(-1)!;
      expect(characteristicsOf(b.game, b.game.objects.get(kor)!).typeLine.subtypes).toEqual(["Kor", "Soldier"]);
      expect(offered).toEqual(pick ? [2] : []);
      expect(second.attachedTo).toBe(pick ? kor : 0);
    }
  });

  it("Aura Finesse: an Aura that can't enchant that creature doesn't move (CR 701.3b)", () => {
    const b = board();
    const [forest, growth, bears] = ["Forest", "Wild Growth", "Grizzly Bears"].map((n) => b.play(n, 0)) as [GameObject, GameObject, GameObject];
    attach(b.game, growth, forest);
    targeting(b, bears, growth);
    moveObject(b.game, b.hand("Forest", 0), Zone.LIBRARY); // to draw
    use(b, b.hand("Aura Finesse", 0), ActionKind.CAST_SPELL);
    expect([growth.attachedTo, growth.zone]).toEqual([forest.id, Zone.BATTLEFIELD]);
    expect(player(b.game, 0).hand).toHaveLength(1);
  });
});

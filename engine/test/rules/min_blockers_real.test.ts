// min-blockers (CR 509.1b; menace's model, CR 702.111b), on real cards: Troll
// of Khazad-dûm ("This creature can't be blocked except by three or more
// creatures."), Hexmark Destroyer (six), Sonorous Howlbonder ("Each creature
// you control with menace can't be blocked except by three or more
// creatures."). Too few blockers is an illegal block: the declared blocks
// are removed, as for menace; enough blockers stay.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Phase, Step } from "../../src/kernel/enums";
import type { GameObject } from "../../src/kernel/gameobject";
import { PassingAgent } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers, declareBlockers, fewestBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { IMPLEMENTED_DUMMIES, understoodWording } from "../../src/rules/dummies";
import { ExtraBoard } from "./extra_cards";

/** Attack player 1 with `attacker`; player 1 declares `blockers` on it; the blockers it ends up with. */
function blockWith(b: ExtraBoard, attacker: GameObject, blockers: GameObject[]): number[] {
  b.game.activePlayer = 0;
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[attacker.id, 1]]) }));
  b.game.agents.set(1, Object.assign(new PassingAgent(), { declareBlockers: () => new Map(blockers.map((x) => [x.id, [attacker.id]])) }));
  declareAttackers(b.game);
  b.game.step = Step.DECLARE_BLOCKERS;
  declareBlockers(b.game);
  return [...((b.game.combat as { blockers: Map<number, number[]> }).blockers.get(attacker.id) ?? [])].sort((x, y) => x - y);
}
const bears = (b: ExtraBoard, n: number): GameObject[] => Array.from({ length: n }, () => b.play("Grizzly Bears", 1));

describe("min-blockers", () => {
  it("Troll of Khazad-dûm: two blockers is an illegal block, removed", () => {
    const b = new ExtraBoard();
    const troll = b.play("Troll of Khazad-dûm", 0);
    expect(fewestBlockers(b.game, troll)).toBe(3);
    expect(blockWith(b, troll, bears(b, 2))).toEqual([]);
    expect(IMPLEMENTED_DUMMIES.has("min-blockers")).toBe(true);
  });

  it("Troll of Khazad-dûm: three blockers block it", () => {
    const b = new ExtraBoard();
    const troll = b.play("Troll of Khazad-dûm", 0);
    const three = bears(b, 3);
    expect(blockWith(b, troll, three)).toEqual(three.map((x) => x.id).sort((x, y) => x - y));
  });

  it("Hexmark Destroyer: five can't block it, six can", () => {
    let b = new ExtraBoard();
    let hexmark = b.play("Hexmark Destroyer", 0);
    expect(blockWith(b, hexmark, bears(b, 5))).toEqual([]);
    b = new ExtraBoard();
    hexmark = b.play("Hexmark Destroyer", 0);
    expect(blockWith(b, hexmark, bears(b, 6))).toHaveLength(6);
  });

  it("Sonorous Howlbonder: its controller's menace creatures need three blockers", () => {
    const b = new ExtraBoard();
    const howlbonder = b.play("Sonorous Howlbonder", 0);
    expect(fewestBlockers(b.game, howlbonder)).toBe(3);
    expect(blockWith(b, howlbonder, bears(b, 2))).toEqual([]);
    // Without menace, a creature of the same controller is free.
    expect(fewestBlockers(b.game, b.play("Grizzly Bears", 0))).toBe(1);
    // Another menace creature of mine needs three too; the opponent's, only menace's two.
    expect(fewestBlockers(b.game, b.play("Gloomshrieker", 0))).toBe(3);
    expect(fewestBlockers(b.game, b.play("Gloomshrieker", 1))).toBe(2);
  });

  it("an unread wording stays unread", () => {
    expect(understoodWording("min-blockers", "This creature can't be blocked except by three or more creatures.")).toBe(true);
    expect(understoodWording("min-blockers", "This creature can't be blocked this turn except by three or more creatures.")).toBe(false);
  });
});

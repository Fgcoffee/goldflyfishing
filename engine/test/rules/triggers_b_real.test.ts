// List B triggers, read whole, on real cards.
// Group 1 (CR 509.3b, 509.3d): "blocks a creature" fires once for each
// attacking creature it blocks; "blocks or becomes blocked by a creature"
// once for each creature on the other side; "that creature" is that other
// creature (the BLOCKS_CREATURE / BECOMES_BLOCKED_BY event's source).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import type { PlayerId } from "../../src/kernel/ids";
import { PassingAgent, settle } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { EXTRA_ABILITIES, ExtraBoard, extraDocument } from "./extra_cards";

/** Player 0 attacks player 1 with `attackers`; player 1 blocks as told; the triggers resolve. */
function combat(b: ExtraBoard, attackers: GameObject[], blocks: [GameObject, GameObject[]][]): number {
  const g = b.game;
  g.activePlayer = 0;
  g.phase = Phase.COMBAT;
  g.step = Step.DECLARE_ATTACKERS;
  g.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map(attackers.map((a) => [a.id, 1 as PlayerId])) }));
  g.agents.set(1, Object.assign(new PassingAgent(), { declareBlockers: () => new Map(blocks.map(([x, ys]) => [x.id, ys.map((y) => y.id)])) }));
  declareAttackers(g);
  settle(g);
  while (g.stack.length > 0) {
    resolveTop(g);
    settle(g);
  }
  g.step = Step.DECLARE_BLOCKERS;
  declareBlockers(g);
  settle(g);
  let resolved = 0;
  while (g.stack.length > 0) {
    resolveTop(g);
    settle(g);
    resolved += 1;
  }
  return resolved;
}

const onBattlefield = (b: ExtraBoard, o: GameObject): boolean => {
  let cur: GameObject | undefined = o;
  while (cur?.supersededBy && b.game.objects.has(cur.supersededBy)) cur = b.game.objects.get(cur.supersededBy);
  return cur !== undefined && cur.zone === Zone.BATTLEFIELD;
};
const unread = (name: string): boolean =>
  extraDocument(name).faces.some((f) => JSON.stringify(f).includes('"approximate-trigger"'));

describe("group 1: blocks a creature / blocks or becomes blocked by a creature (CR 509.3b, 509.3d)", () => {
  it("Ashmouth Hound blocking: 1 damage to the attacker it blocks", () => {
    const b = new ExtraBoard();
    const bears = b.play("Grizzly Bears", 0);
    const hound = b.play("Ashmouth Hound", 1);
    expect(combat(b, [bears], [[hound, [bears]]])).toBe(1);
    expect(bears.damage).toBe(1);
    expect(hound.damage).toBe(0);
  });

  it("Ashmouth Hound blocked by two creatures: one trigger for each blocker, each dealt 1", () => {
    const b = new ExtraBoard();
    const hound = b.play("Ashmouth Hound", 0);
    const x = b.play("Grizzly Bears", 1);
    const y = b.play("Hill Giant", 1);
    expect(combat(b, [hound], [[x, [hound]], [y, [hound]]])).toBe(2);
    expect(x.damage).toBe(1);
    expect(y.damage).toBe(1);
    expect(hound.damage).toBe(0);
  });

  it("Ashmouth Hound attacking and not blocked: nothing", () => {
    const b = new ExtraBoard();
    const hound = b.play("Ashmouth Hound", 0);
    b.play("Grizzly Bears", 1);
    expect(combat(b, [hound], [])).toBe(0);
  });

  it("Engulfing Slagwurm blocks Hill Giant: the Giant is destroyed and its controller's opponent gains 3", () => {
    const b = new ExtraBoard();
    const giant = b.play("Hill Giant", 0);
    const wurm = b.play("Engulfing Slagwurm", 1);
    const life = player(b.game, 1).life;
    combat(b, [giant], [[wurm, [giant]]]);
    expect(onBattlefield(b, giant)).toBe(false);
    expect(onBattlefield(b, wurm)).toBe(true);
    expect(player(b.game, 1).life).toBe(life + 3);
  });

  it("Meglonoth blocks: damage equal to its power to the attacker's controller, not to its own", () => {
    const b = new ExtraBoard();
    const bears = b.play("Grizzly Bears", 0);
    const meglonoth = b.play("Meglonoth", 1);
    const [mine, theirs] = [player(b.game, 1).life, player(b.game, 0).life];
    combat(b, [bears], [[meglonoth, [bears]]]);
    expect(player(b.game, 0).life).toBe(theirs - (b.chars(meglonoth).power ?? 0));
    expect(player(b.game, 1).life).toBe(mine);
  });

  it("Wall of Frost blocks: the attacker it blocked doesn't untap next untap step", () => {
    const b = new ExtraBoard();
    const bears = b.play("Grizzly Bears", 0);
    const wall = b.play("Wall of Frost", 1);
    expect(combat(b, [bears], [[wall, [bears]]])).toBe(1);
    expect(bears.skipsNextUntap).toBe(true);
    expect(wall.skipsNextUntap).toBeFalsy();
  });

  it("Flailing Drake: the creature on the other side gets +1/+1, the Drake doesn't", () => {
    const b = new ExtraBoard();
    const bears = b.play("Grizzly Bears", 0);
    const drake = b.play("Flailing Drake", 1);
    combat(b, [bears], [[drake, [bears]]]);
    b.game.epoch += 1;
    expect(b.chars(bears).power).toBe(3);
    expect(b.chars(drake).power).toBe(2);
  });

  it("Wall of Tears (the attacker returned at end of combat) isn't read yet: its trigger stays off", () => {
    expect(unread("Wall of Tears")).toBe(true);
    const tears = extraDocument("Wall of Tears");
    const ability = EXTRA_ABILITIES.abilitiesFor({ name: tears.name }, 0);
    expect(ability.some((a) => String(a.text ?? "").startsWith("Whenever this creature blocks a creature"))).toBe(false);
  });
});


// max-attackers-blockers (CR 508.1c, 509.1b), on real cards: Silent Arbiter
// ("No more than one creature can attack each combat." / "... can block
// each combat."), Caverns of Despair (two), Crawlspace ("No more than two
// creatures can attack you each combat."), The Eternal Wanderer ("... can
// attack The Eternal Wanderer ..."), Mirri, Weatherlight Duelist ("As long
// as this is tapped, ..."). A declaration past a cap is illegal: attackers
// or blockers past it are dropped, creatures that must attack kept first.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Phase, Step } from "../../src/kernel/enums";
import type { GameObject } from "../../src/kernel/gameobject";
import type { ObjectId } from "../../src/kernel/ids";
import { PassingAgent } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers, declareBlockers, type Defender } from "../../src/rules/cr500_turn_structure/combat";
import { IMPLEMENTED_DUMMIES, understoodWording } from "../../src/rules/dummies";
import { ExtraBoard } from "./extra_cards";

interface CombatRecord {
  attacking: Map<ObjectId, number>;
  attackingPermanent: Map<ObjectId, ObjectId>;
  blockers: Map<ObjectId, ObjectId[]>;
  blocking: Map<ObjectId, ObjectId[]>;
}
const combatOf = (b: ExtraBoard): CombatRecord => b.game.combat as unknown as CombatRecord;

function attack(b: ExtraBoard, attacks: [GameObject, Defender][]): CombatRecord {
  b.game.activePlayer = 0;
  b.game.phase = Phase.COMBAT;
  b.game.step = Step.DECLARE_ATTACKERS;
  b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map(attacks.map(([a, d]) => [a.id, d])) }));
  declareAttackers(b.game);
  return combatOf(b);
}
function block(b: ExtraBoard, blocks: [GameObject, GameObject][]): CombatRecord {
  b.game.agents.set(1, Object.assign(new PassingAgent(), { declareBlockers: () => new Map(blocks.map(([x, a]) => [x.id, [a.id]])) }));
  b.game.step = Step.DECLARE_BLOCKERS;
  declareBlockers(b.game);
  return combatOf(b);
}
const bears = (b: ExtraBoard, n: number, controller: number): GameObject[] => Array.from({ length: n }, () => b.play("Grizzly Bears", controller));

describe("max-attackers-blockers", () => {
  it("Silent Arbiter: of two attackers only the first declared attacks", () => {
    const b = new ExtraBoard();
    b.play("Silent Arbiter", 1);
    const [x, y] = bears(b, 2, 0);
    const combat = attack(b, [[x!, 1], [y!, 1]]);
    expect([...combat.attacking.keys()]).toEqual([x!.id]);
    expect(IMPLEMENTED_DUMMIES.has("max-attackers-blockers")).toBe(true);
  });

  it("Silent Arbiter: a creature that must attack is kept over one that needn't (CR 508.1d)", () => {
    const b = new ExtraBoard();
    b.play("Silent Arbiter", 1);
    const [x, y] = bears(b, 2, 0);
    y!.goadedBy.add(1);
    const combat = attack(b, [[x!, 1], [y!, 1]]);
    expect([...combat.attacking.keys()]).toEqual([y!.id]);
  });

  it("Silent Arbiter: of two blockers only the first blocks", () => {
    const b = new ExtraBoard();
    b.play("Silent Arbiter", 0);
    const [attacker] = bears(b, 1, 0);
    const [p, q] = bears(b, 2, 1);
    attack(b, [[attacker!, 1]]);
    const combat = block(b, [[p!, attacker!], [q!, attacker!]]);
    expect(combat.blockers.get(attacker!.id)).toEqual([p!.id]);
    expect(combat.blocking.has(q!.id)).toBe(false);
  });

  it("Caverns of Despair: two attack of three; two block, a menace block kept whole", () => {
    const b = new ExtraBoard();
    b.play("Caverns of Despair", 1);
    const shrieker = b.play("Gloomshrieker", 0);
    const [x, y] = bears(b, 2, 0);
    let combat = attack(b, [[shrieker, 1], [x!, 1], [y!, 1]]);
    expect([...combat.attacking.keys()].sort((m, n) => m - n)).toEqual([shrieker.id, x!.id].sort((m, n) => m - n));
    const [p, q, r] = bears(b, 3, 1);
    combat = block(b, [[p!, shrieker], [q!, shrieker], [r!, x!]]);
    expect([...(combat.blockers.get(shrieker.id) ?? [])].sort((m, n) => m - n)).toEqual([p!.id, q!.id].sort((m, n) => m - n));
    expect(combat.blockers.get(x!.id) ?? []).toEqual([]);
  });

  it("Crawlspace: two may attack its controller; another player is attacked freely", () => {
    const b = new ExtraBoard(3);
    b.play("Crawlspace", 1);
    const [x, y, z, w] = bears(b, 4, 0);
    const combat = attack(b, [[x!, 1], [y!, 1], [z!, 1], [w!, 2]]);
    expect([...combat.attacking.keys()].sort((m, n) => m - n)).toEqual([x!.id, y!.id, w!.id].sort((m, n) => m - n));
  });

  it("The Eternal Wanderer: one attacks it, another may attack its controller", () => {
    const b = new ExtraBoard();
    const wanderer = b.play("The Eternal Wanderer", 1);
    const [x, y, z] = bears(b, 3, 0);
    const combat = attack(b, [[x!, { permanent: wanderer.id }], [y!, { permanent: wanderer.id }], [z!, 1]]);
    expect([...combat.attacking.keys()].sort((m, n) => m - n)).toEqual([x!.id, z!.id].sort((m, n) => m - n));
    expect(combat.attackingPermanent.get(x!.id)).toBe(wanderer.id);
  });

  it("Mirri: no cap while untapped; one attacker at her controller while tapped", () => {
    let b = new ExtraBoard();
    b.play("Mirri, Weatherlight Duelist", 1);
    let [x, y] = bears(b, 2, 0);
    expect(attack(b, [[x!, 1], [y!, 1]]).attacking.size).toBe(2);
    b = new ExtraBoard();
    b.play("Mirri, Weatherlight Duelist", 1).tapped = true;
    b.game.epoch += 1;
    [x, y] = bears(b, 2, 0);
    expect(attack(b, [[x!, 1], [y!, 1]]).attacking.size).toBe(1);
  });

  it("an unread wording stays unread", () => {
    expect(understoodWording("max-attackers-blockers", "Each opponent can't block with more than one creature this combat.")).toBe(false);
    expect(understoodWording("max-attackers-blockers", "No more than one creature can block you each combat.")).toBe(false);
  });
});

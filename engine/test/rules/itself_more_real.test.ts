/**
 * After "sacrifice this enchantment", "that creature" is still the one the
 * trigger was about; and blighting chooses a creature, it doesn't target one
 * (CR 701.68a).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { event, EventKind } from "../../src/kernel/events";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { destroy } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { emit } from "../../src/rules/emit";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import CARDS from "./itself_more_cards.json";
import { addRealDocuments, RealBoard } from "./real_cards";

addRealDocuments(CARDS as unknown as CardDocument[]);

function board(): RealBoard {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  return b;
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
/** From the hand to the battlefield, as an entering permanent. */
function enter(b: RealBoard, name: string, who: number): GameObject {
  return moveObject(b.game, b.hand(name, who), Zone.BATTLEFIELD);
}
const inPlay = (b: RealBoard, who: number): string[] =>
  b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => o.controller === who).map((o) => (o.card as { name: string }).name).sort();

describe("sacrificed by its own trigger", () => {
  it("Grave Peril destroys the creature that entered", () => {
    const b = board();
    b.play("Grave Peril");
    enter(b, "Grizzly Bears", 1);
    resolveAll(b);
    expect([inPlay(b, 0), inPlay(b, 1)]).toEqual([[], []]);
  });

  it("Flame-Kin War Scout deals its 4 damage to the creature that entered", () => {
    const b = board();
    b.play("Flame-Kin War Scout");
    enter(b, "Hill Giant", 1);
    resolveAll(b);
    expect([inPlay(b, 0), inPlay(b, 1)]).toEqual([[], []]);
  });

  it("Angelic Renewal returns the creature that died, not itself", () => {
    const b = board();
    setAgent(b.game, 0, { chooseOptional: () => true });
    b.play("Angelic Renewal");
    destroy(b.game, b.play("Grizzly Bears"));
    resolveAll(b);
    expect(inPlay(b, 0)).toEqual(["Grizzly Bears"]);
  });

  it.each(["Lunar Force", "Hesitation"])("%s counters the spell that was cast", (name) => {
    const b = board();
    b.play(name, 1);
    const bears = b.hand("Grizzly Bears", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.GREEN), 2);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === bears.id)!;
    expect(perform(b.game, 0, act)).toBe(true);
    resolveAll(b);
    expect([inPlay(b, 0), inPlay(b, 1)]).toEqual([[], []]);
    expect(player(b.game, 0).graveyard).toHaveLength(1);
  });
});

describe("blight", () => {
  it.each([true, false])("Sinister Gnarlbark draws its card whether or not it is still there (%s)", (there) => {
    const b = board();
    moveObject(b.game, b.hand("Forest", 0), Zone.LIBRARY, { toTop: true });
    const gnarlbark = b.play("Sinister Gnarlbark");
    b.game.phase = Phase.ENDING;
    b.game.step = Step.END_STEP;
    emit(b.game, event(EventKind.END_STEP, { player: 0 }));
    settle(b.game);
    expect(b.game.stack).toHaveLength(1);
    expect(b.game.objects.get(b.game.stack[0]!)!.targets).toEqual([]);
    if (!there) moveObject(b.game, gnarlbark, Zone.HAND);
    const hand = player(b.game, 0).hand.length;
    resolveAll(b);
    expect(player(b.game, 0).hand.length - hand).toBe(1);
    if (there) expect(gnarlbark.counters.get("-1/-1")).toBe(1);
  });
});

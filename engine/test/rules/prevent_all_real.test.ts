// prevent-all-damage (CR 615.1a), on real cards: Divine Light ("Prevent all
// damage that would be dealt this turn to creatures you control.") and Mark
// of Asylum ("Prevent all noncombat damage that would be dealt to creatures
// you control.").
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { playerTarget } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function board(): RealBoard {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
function cast(b: RealBoard, name: string, colour: Color, generic: number, targets: number[][] = []): void {
  const card = b.hand(name, 0);
  addMana(player(b.game, 0).manaPool, manaKind(colour), 1);
  if (generic) addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), generic);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(perform(b.game, 0, targets.length ? { ...act, targets } : act)).toBe(true);
  resolveAll(b);
}

describe("prevent-all-damage", () => {
  it("Divine Light: Bolt at my creature this turn deals nothing; at me, 3", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 0);
    cast(b, "Divine Light", Color.WHITE, 0);
    cast(b, "Lightning Bolt", Color.RED, 0, [[bears.id]]);
    expect(bears.damage).toBe(0);
    const life = player(b.game, 0).life;
    cast(b, "Lightning Bolt", Color.RED, 0, [[playerTarget(0)]]);
    expect(player(b.game, 0).life).toBe(life - 3);
    expect(IMPLEMENTED_DUMMIES.has("prevent-all-damage")).toBe(true);
  });
  it("Mark of Asylum: noncombat damage to my creature is prevented", () => {
    const b = board();
    b.play("Mark of Asylum", 0);
    const bears = b.play("Grizzly Bears", 0);
    cast(b, "Lightning Bolt", Color.RED, 0, [[bears.id]]);
    expect(bears.damage).toBe(0);
  });
});

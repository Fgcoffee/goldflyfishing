// COUNTER_SPELL honours its own destination (`effect.zone`): "If that spell
// is countered this way, exile it instead of putting it into its owner's
// graveyard" (Force of Negation, Dissipate; CR 701.6a, 614.1a), and "put it
// on top of its owner's library instead" (Memory Lapse). The parser's half is
// in audit/dummy_audit_28nov/grammar_proposals.md; without a zone, the
// graveyard as before.
import "../../src/rules/match";
import { describe, expect, it } from "vitest";
import type { Effect } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform } from "../../src/rules/cr100_game_concepts/priority";
import { execute, newResolution } from "../../src/rules/cr600_spells_and_abilities/resolve";
import { ir } from "../../src/rules/ir_read";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function now(game: Game, o: GameObject): GameObject {
  while (o.supersededBy && game.objects.has(o.supersededBy)) o = game.objects.get(o.supersededBy)!;
  return o;
}
function bearsOnTheStack(): [RealBoard, GameObject] {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  const bears = b.hand("Grizzly Bears", 0);
  addMana(player(b.game, 0).manaPool, manaKind(Color.GREEN), 2);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === bears.id)!;
  expect(perform(b.game, 0, act)).toBe(true);
  return [b, now(b.game, bears)];
}
const counter = (spell: GameObject, extra: object = {}): Effect =>
  ({ $: "Effect", kind: ir("EffectKind.COUNTER_SPELL"), targets: { $: "ObjectFilter", specific: [spell.id], zones: { $set: [Zone.STACK] } }, text: "counter", ...extra }) as unknown as Effect;

describe("COUNTER_SPELL's destination", () => {
  it("no zone: its owner's graveyard", () => {
    const [b, spell] = bearsOnTheStack();
    execute(newResolution(b.game, spell.id, 1), [counter(spell)]);
    expect(now(b.game, spell).zone).toBe(Zone.GRAVEYARD);
  });
  it("zone EXILE (Force of Negation): exiled instead", () => {
    const [b, spell] = bearsOnTheStack();
    execute(newResolution(b.game, spell.id, 1), [counter(spell, { zone: Zone.EXILE })]);
    expect(now(b.game, spell).zone).toBe(Zone.EXILE);
  });
  it("zone LIBRARY (Memory Lapse): on top of its owner's library", () => {
    const [b, spell] = bearsOnTheStack();
    execute(newResolution(b.game, spell.id, 1), [counter(spell, { zone: Zone.LIBRARY })]);
    const moved = now(b.game, spell);
    expect(moved.zone).toBe(Zone.LIBRARY);
    expect(player(b.game, 0).library[0]).toBe(moved.id);
  });
});

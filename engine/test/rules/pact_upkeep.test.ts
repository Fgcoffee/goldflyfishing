// The Pact upkeep line, engine half (audit/dummy_audit_28nov/grammar_proposals.md,
// family 2): "At the beginning of your next upkeep, pay {3}{U}{U}. If you
// don't, you lose the game." as the parser will read it: DELAYED_TRIGGER(your
// next upkeep)[PAY_COST, IF_YOU_DONT[PLAYER_LOSES(you)]] (CR 603.7, 117.3).
// Hand-built IR until the parser emits it; real turns run.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { Effect } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, type Game } from "../../src/kernel/game";
import { PassingAgent } from "../../src/rules/cr100_game_concepts/priority";
import { takeTurn } from "../../src/rules/cr500_turn_structure/turn";
import { execute, newResolution } from "../../src/rules/cr600_spells_and_abilities/resolve";
import { ir } from "../../src/rules/ir_read";
import { realCard, RealBoard } from "./real_cards";

const PACT_LINE = {
  $: "Effect",
  kind: ir("EffectKind.DELAYED_TRIGGER"),
  trigger: { $: "TriggerCondition", event_kinds: { $set: [127] }, players: { $: "PlayerFilter" }, text: "at the beginning of your next upkeep" },
  children: [
    { $: "Effect", kind: ir("EffectKind.PAY_COST"), players: { $: "PlayerFilter" }, pay_cost: { $: "Cost", components: [{ $: "CostComponent", kind: 0, mana: { $: "ManaCost", symbols: [{ $: "ManaSymbol", kind: 0, generic: 2, text: "{2}" }] } }] }, text: "pay {2}" },
    { $: "Effect", kind: ir("EffectKind.IF_YOU_DONT"), children: [{ $: "Effect", kind: ir("EffectKind.PLAYER_LOSES"), players: { $: "PlayerFilter" }, text: "you lose the game" }], text: "if you don't" },
  ],
  text: "at the beginning of your next upkeep, pay {2}. If you don't, you lose the game",
} as unknown as Effect;

function setUp(lands: number): [RealBoard, Game] {
  const b = new RealBoard();
  const g = b.game;
  for (const p of g.players) {
    g.agents.set(p.id, new PassingAgent());
    for (let i = 0; i < 5; i += 1) createObject(g, realCard("Forest"), p.id, Zone.LIBRARY);
  }
  for (let i = 0; i < lands; i += 1) b.play("Forest", 0).tapped = true; // tapped now; they untap on player 0's turn
  g.activePlayer = 0;
  g.phase = Phase.PRECOMBAT_MAIN;
  g.step = Step.MAIN;
  const pact = b.play("Grizzly Bears", 0); // stands in for the Pact as the delayed trigger's source
  execute(newResolution(g, pact.id, 0), [PACT_LINE]);
  return [b, g];
}
function nextTurn(g: Game, who: number): void {
  g.activePlayer = who;
  takeTurn(g);
}

describe("a Pact's upkeep payment", () => {
  it("not on the opponent's upkeep; paid on mine with two lands; the game goes on", () => {
    const [, g] = setUp(2);
    nextTurn(g, 1);
    expect(g.players[0]!.hasLost).toBe(false);
    nextTurn(g, 0);
    expect(g.players[0]!.hasLost).toBe(false);
    expect(g.delayedTriggers?.length ?? 0).toBe(0); // it fired once and is gone
  });

  it("can't pay on my upkeep: I lose the game", () => {
    const [, g] = setUp(1);
    nextTurn(g, 1);
    expect(g.players[0]!.hasLost).toBe(false);
    nextTurn(g, 0);
    expect(g.players[0]!.hasLost).toBe(true);
  });
});

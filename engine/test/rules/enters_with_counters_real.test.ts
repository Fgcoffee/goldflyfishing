// enters-with-counters (CR 614.1c: "[This permanent] enters with ..." is a
// replacement effect), on real cards: Everflowing Chalice ("This artifact
// enters with a charge counter on it for each time it was kicked.") and
// Crystalline Crawler ("... a +1/+1 counter on it for each color of mana
// spent to cast it.").
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player, type Game } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { enteringCountersOf, IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function now(game: Game, o: GameObject): GameObject {
  while (o.supersededBy && game.objects.has(o.supersededBy)) o = game.objects.get(o.supersededBy)!;
  return o;
}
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

describe("enters-with-counters", () => {
  it("Everflowing Chalice kicked twice: two charge counters; unkicked: none", () => {
    const b = board();
    const chalice = b.hand("Everflowing Chalice", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 4);
    const kicked = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === chalice.id && a.additionalCosts.length === 2)!;
    expect(kicked).toBeDefined();
    expect(perform(b.game, 0, kicked)).toBe(true);
    resolveAll(b);
    expect(counterCount(now(b.game, chalice), "charge")).toBe(2);
    const plain = b.hand("Everflowing Chalice", 0);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === plain.id && a.additionalCosts.length === 0)!;
    expect(perform(b.game, 0, act)).toBe(true);
    resolveAll(b);
    expect(counterCount(now(b.game, plain), "charge")).toBe(0);
    expect(IMPLEMENTED_DUMMIES.has("enters-with-counters")).toBe(true);
  });
  it("Crystalline Crawler cast with two colours: two +1/+1 counters", () => {
    const b = board();
    const crawler = b.hand("Crystalline Crawler", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.GREEN), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 2);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === crawler.id)!;
    expect(perform(b.game, 0, act)).toBe(true);
    resolveAll(b);
    expect(counterCount(now(b.game, crawler), "+1/+1")).toBe(2);
  });
  it("the wordings: fixed, a choice, mana spent; X and board counts stay unread", () => {
    expect(enteringCountersOf("this enters with a shield counter on him.")?.kind).toBe("shield");
    expect(enteringCountersOf("This creature enters with your choice of a deathtouch counter or a lifelink counter on it.")?.kind).toBe("deathtouch");
    expect(enteringCountersOf("this enters with a number of +1/+1 counters on it equal to the amount of mana spent to cast it.")?.kind).toBe("+1/+1");
    expect(enteringCountersOf("this enters with X +1/+1 counters on her.")).toBeNull();
    expect(enteringCountersOf("This creature enters with a +1/+1 counter on it for each creature that died this turn.")).toBeNull();
  });
});

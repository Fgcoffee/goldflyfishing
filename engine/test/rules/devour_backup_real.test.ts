// keyword-devour and keyword-backup (rules/dummies.ts), on real cards:
// Mycoloth (devour 2, CR 702.82a) and Guardian Scalelord (backup 1, CR 702.165a).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step } from "../../src/kernel/enums";
import { player, type Game } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import { createTokens } from "../../src/rules/cr100_game_concepts/tokens";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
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
  return b;
}
function castAndResolve(b: RealBoard, card: GameObject, mana: [number, number][]): GameObject {
  for (const [c, n] of mana) addMana(player(b.game, 0).manaPool, manaKind(c), n);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(act).toBeDefined();
  expect(perform(b.game, 0, act)).toBe(true);
  settle(b.game);
  for (let i = 0; i < 20 && b.game.stack.length > 0; i += 1) {
    resolveTop(b.game);
    settle(b.game);
  }
  return now(b.game, card);
}

describe("devour: Mycoloth", () => {
  it("eats two creature tokens: four +1/+1 counters, the tokens gone", () => {
    const b = board();
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    const saprolings = createTokens(b.game, { $: "TokenSpec", name: "Saproling", types: 4 as never, subtypes: ["Saproling"], colors: 16 as never, power: { $: "Value", constant: 1 }, toughness: { $: "Value", constant: 1 } }, 0, 2);
    const myco = castAndResolve(b, b.hand("Mycoloth", 0), [[Color.GREEN, 2], [Color.NONE, 3]]);
    expect(counterCount(myco, "+1/+1")).toBe(4);
    expect(saprolings.every((t) => !b.game.battlefield.includes(t.id))).toBe(true);
  });
});

describe("backup: Guardian Scalelord", () => {
  it("backs up another creature: a +1/+1 counter, and flying until end of turn", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 0);
    b.game.agents.set(0, Object.assign(new PassingAgent(), { chooseTargets: () => [[bears.id]] }));
    b.game.agents.set(1, new PassingAgent());
    castAndResolve(b, b.hand("Guardian Scalelord", 0), [[Color.WHITE, 1], [Color.NONE, 4]]);
    expect(counterCount(bears, "+1/+1")).toBe(1);
    expect(hasKeyword(characteristicsOf(b.game, bears), "Flying")).toBe(true);
    expect(IMPLEMENTED_DUMMIES.has("keyword-devour") && IMPLEMENTED_DUMMIES.has("keyword-backup")).toBe(true);
  });
});

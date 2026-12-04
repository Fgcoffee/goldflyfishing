// keyword-encore and keyword-myriad (rules/dummies.ts), on real cards, in a
// four-player game: Impulsive Pilferer (encore {3}{R}, CR 702.141a) and
// Goldlust Triad (myriad, CR 702.116a).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player, type Game } from "../../src/kernel/game";
import { ObjectKind } from "../../src/kernel/gameobject";
import { emit } from "../../src/rules/emit";
import { event, EventKind } from "../../src/kernel/events";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { attackers, declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, RealBoard } from "./real_cards";

function resolveAll(game: Game): void {
  settle(game);
  for (let i = 0; i < 30 && game.stack.length > 0; i += 1) {
    resolveTop(game);
    settle(game);
  }
}
const tokensNamed = (game: Game, name: string) =>
  game.battlefield.map((id) => game.objects.get(id)!).filter((o) => o.kind === ObjectKind.TOKEN && (o.card as { name?: string }).name === name);

describe("encore: Impulsive Pilferer", () => {
  it("from the graveyard: a hasty token copy for each of three opponents, sacrificed at the next end step", () => {
    const b = new RealBoard(4);
    b.game.activePlayer = 0;
    b.game.phase = Phase.PRECOMBAT_MAIN;
    b.game.step = Step.MAIN;
    for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
    const card = createObject(b.game, realCard("Impulsive Pilferer"), 0, Zone.GRAVEYARD);
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 3);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === card.id)!;
    expect(act).toBeDefined();
    expect(perform(b.game, 0, act)).toBe(true);
    resolveAll(b.game);
    const tokens = tokensNamed(b.game, "Impulsive Pilferer");
    expect(tokens).toHaveLength(3);
    expect(tokens.every((t) => hasKeyword(characteristicsOf(b.game, t), "Haste"))).toBe(true);
    expect(b.game.objects.get(card.supersededBy)!.zone).toBe(Zone.EXILE);
    b.game.phase = Phase.ENDING;
    b.game.step = Step.END_STEP;
    emit(b.game, event(EventKind.END_STEP, { player: 0 }));
    resolveAll(b.game);
    expect(tokensNamed(b.game, "Impulsive Pilferer")).toHaveLength(0);
  });
});

describe("myriad: Goldlust Triad", () => {
  it("attacking one opponent: copies attack the other two, and are exiled at end of combat", () => {
    const b = new RealBoard(4);
    b.game.activePlayer = 0;
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    const triad = b.play("Goldlust Triad", 0);
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[triad.id, 1]]) }));
    for (const p of [1, 2, 3]) b.game.agents.set(p, new PassingAgent());
    declareAttackers(b.game);
    resolveAll(b.game);
    const copies = tokensNamed(b.game, "Goldlust Triad");
    expect(copies).toHaveLength(2);
    expect(copies.map((c) => attackers(b.game).get(c.id)).sort()).toEqual([2, 3]);
    b.game.step = Step.END_OF_COMBAT;
    emit(b.game, event(EventKind.STEP_BEGAN, { player: 0, amount: Step.END_OF_COMBAT }));
    resolveAll(b.game);
    expect(tokensNamed(b.game, "Goldlust Triad")).toHaveLength(0);
    expect(IMPLEMENTED_DUMMIES.has("keyword-encore") && IMPLEMENTED_DUMMIES.has("keyword-myriad")).toBe(true);
  });
});

// keyword-hideaway (rules/dummies.ts), on a real card: Mosswort Bridge. As
// it enters, look at the top four, exile one linked to it, the rest to the
// bottom (CR 702.75a); later "you may play the exiled card without paying
// its mana cost if creatures you control have total power 10 or greater".
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { linkedObjects } from "../../src/rules/cr100_game_concepts/actions";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, RealBoard } from "./real_cards";

function board(): RealBoard {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, Object.assign(new PassingAgent(), { chooseOptional: () => true }));
  return b;
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  for (let i = 0; i < 20 && b.game.stack.length > 0; i += 1) {
    resolveTop(b.game);
    settle(b.game);
  }
}
const name = (game: Game, id: number) => (game.objects.get(id)!.card as { name: string }).name;
function now(game: Game, o: GameObject): GameObject {
  while (o.supersededBy && game.objects.has(o.supersededBy)) o = game.objects.get(o.supersededBy)!;
  return o;
}

describe("hideaway: Mosswort Bridge", () => {
  it("exiles the best of the top four, the rest to the bottom, then plays it once power is 10", () => {
    const b = board();
    // Library, top first: Forest, Hill Giant, Forest, Grizzly Bears, then Island (not looked at).
    const ids = ["Forest", "Hill Giant", "Forest", "Grizzly Bears", "Island"].map((card) => createObject(b.game, realCard(card), 0, Zone.LIBRARY).id);
    player(b.game, 0).library.splice(0, player(b.game, 0).library.length, ...ids); // index 0 is the top
    const bridge = b.hand("Mosswort Bridge", 0);
    const land = legalActions(b.game, 0).find((a) => a.kind === ActionKind.PLAY_LAND && a.source === bridge.id)!;
    expect(perform(b.game, 0, land)).toBe(true);
    resolveAll(b);
    const onBattlefield = now(b.game, bridge);
    const exiled = linkedObjects(b.game, onBattlefield.id);
    expect(exiled.map((o) => name(b.game, o.id))).toEqual(["Hill Giant"]);
    expect(exiled[0]!.zone).toBe(Zone.EXILE);
    expect(name(b.game, player(b.game, 0).library[0]!)).toBe("Island"); // the other three went under it
    expect(player(b.game, 0).library).toHaveLength(4);

    // Total power 10: four Hill Giants (3 each). Then {G}, {T}: play the exiled card for free.
    for (let i = 0; i < 4; i += 1) b.play("Hill Giant", 0);
    onBattlefield.tapped = false;
    addMana(player(b.game, 0).manaPool, manaKind(Color.GREEN), 1);
    const act = legalActions(b.game, 0).find(
      (a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === onBattlefield.id && !(b.chars(onBattlefield).abilities[a.abilityIndex] as { is_mana_ability?: boolean }).is_mana_ability,
    )!;
    expect(act).toBeDefined();
    expect(perform(b.game, 0, act)).toBe(true);
    resolveAll(b);
    expect(now(b.game, exiled[0]!).zone).toBe(Zone.BATTLEFIELD);
    expect(IMPLEMENTED_DUMMIES.has("keyword-hideaway")).toBe(true);
  });
});

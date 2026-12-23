/**
 * Additional costs on real cards (F126): paid as the spell is cast (CR 118.8,
 * 601.2b, 601.2h), one alternative of several, or not at all when optional.
 * They used to be read as something the spell did on resolution.
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import type { Cost } from "../../src/ir";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { event, EventKind } from "../../src/kernel/events";
import { createObject, player, type Game } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import type { ObjectId } from "../../src/kernel/ids";
import { ActionKind, perform, settle, type Action } from "../../src/rules/cr100_game_concepts/priority";
import { componentKind, CostKind } from "../../src/rules/cr100_game_concepts/costs";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { emit } from "../../src/rules/emit";
import { legalActions } from "../../src/rules/legality";
import { setAgent } from "./agent_util";
import DOCS from "./paid_as_cast_cards.json";
import { addRealDocuments, RealBoard, realCard } from "./real_cards";

addRealDocuments(DOCS as never);

function board(): RealBoard {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (let i = 0; i < 5; i += 1) createObject(b.game, realCard("Ornithopter"), 0, Zone.LIBRARY);
  return b;
}
const lands = (b: RealBoard, name: string, n: number): void => {
  for (let i = 0; i < n; i += 1) b.play(name);
};
const casts = (b: RealBoard, card: GameObject): Action[] =>
  legalActions(b.game, 0).filter((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
const names = (b: RealBoard, ids: readonly ObjectId[]): string[] => ids.map((id) => (b.game.objects.get(id)!.card as { name: string }).name);
const untapped = (b: RealBoard): number => b.game.battlefield.filter((id) => !b.game.objects.get(id)!.tapped).length;
/** Cast it for the first legal way that pays (or doesn't) its optional cost. */
function cast(b: RealBoard, card: GameObject, paid = false): void {
  const act = casts(b, card).find((a) => a.additionalCosts.length > 0 === paid);
  expect(act).toBeDefined();
  expect(perform(b.game, 0, act!)).toBe(true);
  settle(b.game);
}
function resolveAll(b: RealBoard): void {
  for (let i = 0; i < 20 && b.game.stack.length > 0; i += 1) {
    resolveTop(b.game);
    settle(b.game);
  }
}

describe("one of several additional costs", () => {
  it("Bayou Groff ({1}{G}; sacrifice a creature or pay {3}): neither, it can't be cast", () => {
    const b = board();
    lands(b, "Forest", 4);
    const groff = b.hand("Bayou Groff");
    expect(casts(b, groff)).toEqual([]);
    b.play("Forest"); // five: {1}{G} and {3}
    expect(casts(b, groff).length).toBe(1);
    cast(b, groff);
    expect(untapped(b)).toBe(0);
  });

  it("the creature is sacrificed as it is cast when the mana isn't there", () => {
    const b = board();
    lands(b, "Forest", 2);
    b.play("Grizzly Bears");
    cast(b, b.hand("Bayou Groff"));
    expect(b.game.stack.length).toBe(1);
    expect(names(b, player(b.game, 0).graveyard)).toEqual(["Grizzly Bears"]);
  });

  it("with both possible, mana by default; the player's agent may choose the other", () => {
    for (const choose of [false, true]) {
      const b = board();
      lands(b, "Forest", 5);
      b.play("Grizzly Bears");
      if (choose) {
        setAgent(b.game, 0, {
          chooseCostAlternative: (_g: Game, _p: number, _s: GameObject, options: readonly Cost[]) =>
            options.findIndex((o) => (o.components ?? []).some((c) => componentKind(c) === CostKind.SACRIFICE)),
        });
      }
      cast(b, b.hand("Bayou Groff"));
      expect(names(b, player(b.game, 0).graveyard)).toEqual(choose ? ["Grizzly Bears"] : []);
    }
  });

  it("Bitter Triumph (discard a card or pay 3 life): it can't discard itself", () => {
    const b = board();
    lands(b, "Swamp", 2);
    b.play("Hill Giant", 1);
    player(b.game, 0).life = 2;
    const triumph = b.hand("Bitter Triumph");
    expect(casts(b, triumph)).toEqual([]);
    player(b.game, 0).life = 3;
    expect(casts(b, triumph).length).toBe(1);
    b.hand("Forest");
    player(b.game, 0).life = 2;
    cast(b, triumph);
    expect(player(b.game, 0).life).toBe(2);
    expect(names(b, player(b.game, 0).graveyard)).toEqual(["Forest"]);
  });

  it("Silvergill Adept: revealing a Merfolk card is free, and Adept itself isn't in hand to reveal", () => {
    const b = board();
    lands(b, "Island", 2);
    const adept = b.hand("Silvergill Adept");
    expect(casts(b, adept)).toEqual([]);
    const other = b.hand("Merfolk of the Pearl Trident");
    cast(b, adept);
    expect(b.game.objects.get(other.id)!.zone).toBe(Zone.HAND);
  });

  it("Caustic Exhale: a Dragon on the battlefield is beheld too (CR 701.4a)", () => {
    const b = board();
    lands(b, "Swamp", 1);
    b.play("Hill Giant", 1);
    const exhale = b.hand("Caustic Exhale");
    expect(casts(b, exhale)).toEqual([]);
    const theirs = b.play("Shivan Dragon", 1);
    expect(casts(b, exhale)).toEqual([]); // an opponent's isn't yours to behold
    void theirs;
    b.play("Shivan Dragon");
    expect(casts(b, exhale).length).toBe(1);
  });

  it("Feed the Cycle: forage exiles three graveyard cards (CR 701.61a)", () => {
    const b = board();
    lands(b, "Swamp", 2);
    b.play("Hill Giant", 1);
    const feed = b.hand("Feed the Cycle"); // {1}{B}
    for (let i = 0; i < 2; i += 1) createObject(b.game, realCard("Forest"), 0, Zone.GRAVEYARD);
    expect(casts(b, feed)).toEqual([]);
    createObject(b.game, realCard("Forest"), 0, Zone.GRAVEYARD);
    cast(b, feed);
    expect(b.game.exile.length).toBe(3);
  });
});

describe("a mandatory additional cost", () => {
  it("Lethal Sting puts a -1/-1 counter on your creature as it is cast", () => {
    const b = board();
    lands(b, "Swamp", 3);
    const victim = b.play("Hill Giant", 1);
    const sting = b.hand("Lethal Sting");
    expect(casts(b, sting)).toEqual([]);
    const bears = b.play("Grizzly Bears");
    setAgent(b.game, 0, { chooseTargets: () => [[victim.id]] });
    cast(b, sting);
    expect(counterCount(bears, "-1/-1")).toBe(1);
    resolveAll(b);
    expect(names(b, player(b.game, 1).graveyard)).toEqual(["Hill Giant"]);
  });

  it("Induce Despair: -X/-X for the revealed card's mana value", () => {
    const b = board();
    lands(b, "Swamp", 3);
    const dreadmaw = b.play("Colossal Dreadmaw", 1); // 6/6
    const despair = b.hand("Induce Despair");
    expect(casts(b, despair)).toEqual([]);
    b.hand("Hill Giant"); // mana value 4
    cast(b, despair);
    resolveAll(b);
    expect(b.chars(dreadmaw).power).toBe(2);
  });
});

describe("a counter as an upkeep cost", () => {
  it("Aboroth keeps itself with one -1/-1 counter for each age counter (CR 702.24a)", () => {
    const b = board();
    const aboroth = b.play("Aboroth"); // 9/9
    b.game.phase = Phase.BEGINNING;
    b.game.step = Step.UPKEEP;
    for (const total of [1, 3]) {
      emit(b.game, event(EventKind.UPKEEP, { player: 0 }));
      settle(b.game);
      resolveAll(b);
      expect(b.game.battlefield.includes(aboroth.id)).toBe(true);
      expect(counterCount(aboroth, "-1/-1")).toBe(total);
    }
  });
});

describe("the revealed card in a condition", () => {
  it("Titan's Presence compares the target's power with the revealed card's", () => {
    for (const small of [true, false]) {
      const b = board();
      lands(b, "Forest", 3);
      const target = b.play(small ? "Ornithopter" : "Hill Giant", 1);
      b.hand("Ornithopter"); // colourless, power 0
      setAgent(b.game, 0, { chooseTargets: () => [[target.id]] });
      cast(b, b.hand("Titan's Presence"));
      resolveAll(b);
      expect(b.game.exile.length).toBe(small ? 1 : 0);
    }
  });
});

describe("an optional additional cost", () => {
  it("Requiting Hex: blighting is offered with a creature, and gains the 2 life", () => {
    for (const blight of [false, true]) {
      const b = board();
      lands(b, "Swamp", 1);
      const theirs = b.play("Grizzly Bears", 1);
      const hex = b.hand("Requiting Hex");
      expect(casts(b, hex).every((a) => a.additionalCosts.length === 0)).toBe(true);
      const mine = b.play("Hill Giant");
      setAgent(b.game, 0, { chooseTargets: () => [[theirs.id]] });
      cast(b, hex, blight);
      expect(counterCount(mine, "-1/-1")).toBe(blight ? 1 : 0);
      const life = player(b.game, 0).life;
      resolveAll(b);
      expect(player(b.game, 0).life - life).toBe(blight ? 2 : 0);
      expect(names(b, player(b.game, 1).graveyard)).toEqual(["Grizzly Bears"]);
    }
  });

  it("Vitu-Ghazi Inspector: collecting evidence 6 exiles enough mana value and no more (CR 701.59a)", () => {
    for (const enough of [false, true]) {
      const b = board();
      lands(b, "Forest", 4);
      const p = player(b.game, 0);
      createObject(b.game, realCard("Hill Giant"), 0, Zone.GRAVEYARD); // 4
      createObject(b.game, realCard("Llanowar Elves"), 0, Zone.GRAVEYARD); // 1
      if (enough) createObject(b.game, realCard("Grizzly Bears"), 0, Zone.GRAVEYARD); // 2
      const inspector = b.hand("Vitu-Ghazi Inspector");
      expect(casts(b, inspector).some((a) => a.additionalCosts.length > 0)).toBe(enough);
      cast(b, inspector, enough);
      const life = p.life;
      resolveAll(b);
      expect(names(b, p.graveyard)).toEqual(enough ? ["Llanowar Elves"] : ["Hill Giant", "Llanowar Elves"]);
      expect(p.life - life).toBe(enough ? 2 : 0);
    }
  });
});

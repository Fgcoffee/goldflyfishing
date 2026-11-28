// mana-colour-limit (rules/dummies.ts), on real cards: a mana ability that
// read as "any colour" makes only the colours its limit allows (CR 106.7).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Zone } from "../../src/kernel/enums";
import { createObject, player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { recordLink } from "../../src/rules/cr100_game_concepts/actions";
import { poolSnapshot } from "../../src/rules/cr100_game_concepts/mana_pool";
import { couldProduce, manaOptions } from "../../src/rules/cr600_spells_and_abilities/mana_host";
import { newResolution, resolveManaAbility } from "../../src/rules/cr600_spells_and_abilities/resolve";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { realCard, RealBoard } from "./real_cards";

const makes = (b: RealBoard, obj: GameObject) => couldProduce(b.game, obj, obj.controller);
/** Activate the mana ability (the one with the limit) asking for `colour`; what lands in the pool. */
function tap(b: RealBoard, obj: GameObject, colour: Color): [number, number][] {
  const abilities = characteristicsOf(b.game, obj).abilities as readonly { effects?: { rule?: string }[] }[];
  const ability = abilities.find((a) => a.effects?.some((e) => e.rule === "mana-colour-limit"))!;
  resolveManaAbility(newResolution(b.game, obj.id, obj.controller, { manaColor: colour }), ability.effects as never, { tapped: true });
  return poolSnapshot(player(b.game, obj.controller).manaPool).map(([k, n]) => [k.color, n]);
}

describe("mana-colour-limit", () => {
  it("Exotic Orchard: only colours an opponent's land could produce", () => {
    const b = new RealBoard();
    const orchard = b.play("Exotic Orchard", 0);
    b.play("Forest", 0); // mine: doesn't count
    expect(makes(b, orchard)).toEqual({ colours: 0, colorless: false });
    b.play("Island", 1);
    b.play("Mountain", 1);
    expect(makes(b, orchard)).toEqual({ colours: Color.BLUE | Color.RED, colorless: false });
    expect(tap(b, orchard, Color.GREEN)).toEqual([[Color.BLUE, 1]]); // green isn't on offer
  });

  it("two Exotic Orchards facing each other make nothing, and don't loop", () => {
    const b = new RealBoard();
    const mine = b.play("Exotic Orchard", 0);
    b.play("Exotic Orchard", 1);
    expect(makes(b, mine)).toEqual({ colours: 0, colorless: false });
    expect(manaOptions(b.game, 0)).toEqual([]);
  });

  it("Fellwar Stone: the same, against a Swamp", () => {
    const b = new RealBoard();
    const stone = b.play("Fellwar Stone", 0);
    b.play("Swamp", 1);
    expect(makes(b, stone).colours).toBe(Color.BLACK);
  });

  it("Reflecting Pool: what my lands could produce; Sol Ring isn't a land", () => {
    const b = new RealBoard();
    const pool = b.play("Reflecting Pool", 0);
    b.play("Sol Ring", 0);
    expect(makes(b, pool)).toEqual({ colours: 0, colorless: false });
    b.play("Forest", 0);
    expect(makes(b, pool).colours).toBe(Color.GREEN);
  });

  it("Chrome Mox: the imprinted card's colours", () => {
    const b = new RealBoard();
    const mox = b.play("Chrome Mox", 0);
    expect(makes(b, mox).colours).toBe(0);
    const bolt = createObject(b.game, realCard("Lightning Bolt"), 0, Zone.EXILE);
    recordLink(b.game, mox.id, bolt.id);
    expect(makes(b, mox).colours).toBe(Color.RED);
    expect(tap(b, mox, Color.BLUE)).toEqual([[Color.RED, 1]]);
  });

  it("Mox Amber: colours among my legendary creatures and planeswalkers", () => {
    const b = new RealBoard();
    const mox = b.play("Mox Amber", 0);
    b.play("Grizzly Bears", 0); // not legendary
    expect(makes(b, mox).colours).toBe(0);
    b.play("Kenrith, the Returned King", 0); // white
    expect(makes(b, mox).colours).toBe(Color.WHITE);
  });

  it("Bloom Tender: one mana of each colour among my permanents", () => {
    const b = new RealBoard();
    const tender = b.play("Bloom Tender", 0);
    b.play("Kenrith, the Returned King", 0); // white; Bloom Tender itself is green
    expect(tap(b, tender, Color.NONE)).toEqual([[Color.WHITE, 1], [Color.GREEN, 1]]);
    expect(IMPLEMENTED_DUMMIES.has("mana-colour-limit")).toBe(true);
  });
});

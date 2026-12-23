/**
 * "As this enters, [instructions]" on real cards (F125): carried out before
 * the permanent is there to be seen (CR 614.1c, 614.12a), and nobody may
 * choose to do what they can't (CR 608.2d, 119.4).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { createObject, player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { action, ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import DOCS from "./as_this_enters_cards.json";
import { addRealDocuments, RealBoard, realCard } from "./real_cards";

addRealDocuments(DOCS as never);

function board(may = true): RealBoard {
  const b = new RealBoard(2);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  setAgent(b.game, 0, { chooseOptional: () => may });
  return b;
}

/** Play it from hand if it's a land, else put it onto the battlefield; the permanent. */
function enter(b: RealBoard, name: string): GameObject {
  const card = b.hand(name);
  const isLand = b.chars(card).manaCost == null && name !== "Ornithopter";
  if (isLand) perform(b.game, 0, { ...action(ActionKind.PLAY_LAND), source: card.id });
  else moveObject(b.game, card, Zone.BATTLEFIELD);
  settle(b.game);
  return [...b.game.battlefield].map((id) => b.game.objects.get(id)!).find((o) => b.chars(o).name === name)!;
}

describe("as this enters", () => {
  it("a shock land enters untapped for 2 life, or tapped for none", () => {
    const paying = board(true);
    expect(enter(paying, "Steam Vents").tapped).toBe(false);
    expect(player(paying.game, 0).life).toBe(38);

    const declining = board(false);
    expect(enter(declining, "Steam Vents").tapped).toBe(true);
    expect(player(declining.game, 0).life).toBe(40);
  });

  it("nobody pays life they don't have (CR 119.4)", () => {
    const b = board(true);
    player(b.game, 0).life = 1;
    expect(enter(b, "Steam Vents").tapped).toBe(true);
    expect(player(b.game, 0).life).toBe(1);
  });

  it("entering tapped isn't becoming tapped (CR 603.2e)", () => {
    const b = board(false);
    const seen: number[] = [];
    b.game.observer = (_game, e) => void seen.push(e.kind);
    enter(b, "Steam Vents");
    expect(seen).toContain(EventKind.ENTERS_BATTLEFIELD);
    expect(seen).not.toContain(EventKind.TAPPED);
  });

  it("Secluded Glen: a Faerie card has to be there to reveal", () => {
    const without = board(true);
    expect(enter(without, "Secluded Glen").tapped).toBe(true);

    const having = board(true);
    having.hand("Scryb Sprites");
    expect(enter(having, "Secluded Glen").tapped).toBe(false);
    expect(player(having.game, 0).hand.length).toBe(1);
  });

  it("Rescuer Sphinx has its counter only if something was returned", () => {
    const b = board(true);
    b.play("Ornithopter");
    expect(enter(b, "Rescuer Sphinx").counters.get("+1/+1")).toBe(1);
    expect(player(b.game, 0).hand.length).toBe(1);

    const alone = board(true);
    expect(enter(alone, "Rescuer Sphinx").counters.get("+1/+1") ?? 0).toBe(0);
  });

  it("Overlaid Terrain sacrifices the lands, Heightened Awareness discards the hand", () => {
    const b = board();
    b.play("Forest");
    b.play("Forest");
    enter(b, "Overlaid Terrain");
    expect(b.game.battlefield.length).toBe(1);

    const h = board();
    h.hand("Forest");
    h.hand("Forest");
    enter(h, "Heightened Awareness");
    expect(player(h.game, 0).hand.length).toBe(0);
  });

  it("Living Lore exiles a card from the graveyard, Phylactery Lich marks an artifact", () => {
    const b = board();
    createObject(b.game, realCard("Lightning Bolt"), 0, Zone.GRAVEYARD);
    enter(b, "Living Lore");
    expect(b.game.exile.length).toBe(1);

    const l = board();
    const artifact = l.play("Ornithopter");
    expect(enter(l, "Phylactery Lich")).toBeDefined();
    expect(artifact.counters.get("phylactery")).toBe(1);
  });

  it("Citadel Gate may not choose white", () => {
    const b = board();
    b.play("Serra's Emissary"); // white, so white is what it would have chosen
    const gate = enter(b, "Citadel Gate");
    expect(gate.tapped).toBe(true);
    expect(gate.chosenColor).not.toBe(Color.WHITE);
    expect(gate.chosenColor).not.toBe(0);
  });

  it("Patchwork Banner chooses a creature type, Serra's Emissary a card type", () => {
    const b = board();
    const sprites = b.play("Scryb Sprites");
    b.play("Scryb Sprites");
    enter(b, "Patchwork Banner");
    expect(b.chars(sprites).power).toBe(2);

    const emissary = enter(b, "Serra's Emissary");
    expect(emissary.chosenType.toLowerCase()).toBe("creature");
    expect(hasKeyword(b.chars(sprites), "Flying")).toBe(true);
  });
});

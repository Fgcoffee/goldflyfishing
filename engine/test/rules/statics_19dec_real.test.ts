// Static placeholders built 19 Dec, on real cards:
// - self-shuffle-instead-of-graveyard (CR 614.1a): Blightsteel Colossus;
// - legend-rule-off (CR 704.5j switched off): Mirror Box;
// - entering-doesnt-trigger (CR 603.6a): Torpor Orb;
// - chosen-name-cant-be-cast (CR 601.3): Meddling Mage;
// - chosen-name-cant-be-activated (CR 602.5): Pithing Needle.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { EventKind } from "../../src/kernel/events";
import { createObject, player } from "../../src/kernel/game";
import { destroy } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent } from "../../src/rules/cr100_game_concepts/priority";
import { checkStateBasedActions } from "../../src/rules/cr700_additional_rules/sba";
import { moveObject } from "../../src/rules/zones";
import { IMPLEMENTED_DUMMIES } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, RealBoard } from "./real_cards";

function main(b: RealBoard): void {
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
}

describe("self-shuffle-instead-of-graveyard: Blightsteel Colossus", () => {
  it("destroyed (it's indestructible, so put into the graveyard directly): it goes to the library, shuffled", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    const colossus = b.play("Blightsteel Colossus", 0);
    const shuffled: number[] = [];
    b.game.observer = (_g, e) => void (e.kind === EventKind.SHUFFLED && shuffled.push(e.player));
    const moved = moveObject(b.game, colossus, Zone.GRAVEYARD);
    expect(moved.zone).toBe(Zone.LIBRARY);
    expect(player(b.game, 0).graveyard).toHaveLength(0);
    expect(shuffled).toEqual([0]);
    expect(IMPLEMENTED_DUMMIES.has("self-shuffle-instead-of-graveyard")).toBe(true);
  });
});

describe("legend-rule-off: Mirror Box", () => {
  it("two Isamarus under Mirror Box's controller both stay; the opponent's pair doesn't", () => {
    const b = new RealBoard();
    b.game.activePlayer = 0;
    b.play("Mirror Box", 0);
    const mine = [b.play("Isamaru, Hound of Konda", 0), b.play("Isamaru, Hound of Konda", 0)];
    const theirs = [b.play("Isamaru, Hound of Konda", 1), b.play("Isamaru, Hound of Konda", 1)];
    checkStateBasedActions(b.game);
    expect(mine.map((o) => o.zone)).toEqual([Zone.BATTLEFIELD, Zone.BATTLEFIELD]);
    void theirs;
    const onField = (pid: number) => b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => o.controller === pid && b.chars(o).name === "Isamaru, Hound of Konda");
    expect([onField(0).length, onField(1).length]).toEqual([2, 1]);
  });
});

describe("entering-doesnt-trigger: Torpor Orb", () => {
  it("Elvish Visionary enters: its draw doesn't trigger; without the Orb it does", () => {
    for (const orb of [true, false]) {
      const b = new RealBoard();
      main(b);
      if (orb) b.play("Torpor Orb", 1);
      const elf = createObject(b.game, realCard("Elvish Visionary"), 0, Zone.HAND);
      b.game.epoch += 1;
      moveObject(b.game, elf, Zone.BATTLEFIELD);
      expect(b.game.pendingTriggers.length > 0).toBe(!orb);
    }
  });
});

describe("chosen-name-cant-be-cast / -activated: Meddling Mage, Pithing Needle", () => {
  it("Meddling Mage naming Lightning Bolt: Bolt can't be cast", () => {
    const b = new RealBoard();
    main(b);
    const mage = b.play("Meddling Mage", 1);
    const bolt = b.hand("Lightning Bolt", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
    const castable = () => legalActions(b.game, 0).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === bolt.id);
    expect(castable()).toBe(true);
    mage.chosenName = "Lightning Bolt";
    b.game.epoch += 1;
    expect(castable()).toBe(false);
  });
  it("Pithing Needle naming Prodigal Sorcerer: its ability can't be activated", () => {
    const b = new RealBoard();
    main(b);
    const needle = b.play("Pithing Needle", 1);
    const tim = b.play("Prodigal Sorcerer", 0);
    const activatable = () => legalActions(b.game, 0).some((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === tim.id);
    expect(activatable()).toBe(true);
    needle.chosenName = "Prodigal Sorcerer";
    b.game.epoch += 1;
    expect(activatable()).toBe(false);
  });
});

describe("F99-F101 (audit of the 19 Dec statics)", () => {
  it("F99, CR 602.5/605.1a: Phyrexian Revoker naming Sol Ring: Sol Ring can't pay for Grizzly Bears", () => {
    for (const named of [false, true]) {
      const b = new RealBoard();
      main(b);
      const revoker = b.play("Phyrexian Revoker", 1);
      b.play("Sol Ring", 0);
      b.play("Forest", 0);
      const bears = b.hand("Grizzly Bears", 0);
      if (named) revoker.chosenName = "Sol Ring";
      b.game.epoch += 1;
      expect(legalActions(b.game, 0).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === bears.id)).toBe(!named);
    }
  });
  it("F100, CR 601.3e: Meddling Mage stops the face it names (Stomp or Bonecrusher Giant), not the other", () => {
    for (const name of ["Stomp", "Bonecrusher Giant"]) {
      const b = new RealBoard();
      main(b);
      const mage = b.play("Meddling Mage", 1);
      mage.chosenName = name;
      const card = b.hand("Bonecrusher Giant // Stomp", 0);
      addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 3);
      b.game.epoch += 1;
      const faces = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id).map((a) => a.faceIndex);
      expect(faces.sort()).toEqual(name === "Stomp" ? [0] : [1]);
    }
  });
  it("F101, CR 614.1a: a token Blightsteel is shuffled into the library, not put into the graveyard (and doesn't die)", async () => {
    const { ObjectKind } = await import("../../src/kernel/gameobject");
    const b = new RealBoard();
    b.game.activePlayer = 0;
    const token = createObject(b.game, realCard("Blightsteel Colossus"), 0, Zone.BATTLEFIELD, { kind: ObjectKind.TOKEN });
    b.game.epoch += 1;
    const died: number[] = [];
    b.game.observer = (_g, e) => void (e.kind === EventKind.DIES && died.push(e.objectId));
    const moved = moveObject(b.game, token, Zone.GRAVEYARD);
    expect(moved.zone).toBe(Zone.LIBRARY);
    expect(died).toEqual([]);
    checkStateBasedActions(b.game);
    expect(player(b.game, 0).graveyard).toHaveLength(0);
  });
});

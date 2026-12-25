/**
 * "For as long as you control this creature", "... remains on the
 * battlefield", "... remains tapped" (CR 611.2b), and "you may choose not to
 * untap this artifact during your untap step" (CR 502.3).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { invalidateAllCharacteristics } from "../../src/kernel/game";
import { Zone } from "../../src/kernel/enums";
import { untap } from "../../src/rules/cr100_game_concepts/actions";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { activate, aim, cast, dies, enter, mainPhase, mana, resolveAll, size, untapStepOf } from "./play_util";
import { addRealDocuments } from "./real_cards";
import CARDS from "./lasts_while_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

describe("for as long as you control this creature", () => {
  it("Roil Elemental: the creature goes back when Roil Elemental leaves", () => {
    const b = mainPhase();
    const roil = b.play("Roil Elemental");
    const bear = b.play("Grizzly Bears", 1);
    enter(b, "Mountain", [[bear.id]], 0, { chooseMay: () => true });
    expect(b.game.objects.get(bear.id)!.controller).toBe(0);
    dies(b, roil);
    b.chars(bear);
    expect(b.game.objects.get(bear.id)!.controller).toBe(1);
  });

  it("Roil Elemental: and when somebody else controls Roil Elemental, for good", () => {
    const b = mainPhase();
    const roil = b.play("Roil Elemental");
    const bear = b.play("Grizzly Bears", 1);
    enter(b, "Mountain", [[bear.id]]);
    expect(b.game.objects.get(bear.id)!.controller).toBe(0);
    roil.baseController = 1;
    roil.controller = 1;
    invalidateAllCharacteristics(b.game);
    b.chars(bear);
    settle(b.game);
    expect(b.game.objects.get(bear.id)!.controller).toBe(1);
    roil.baseController = 0;
    roil.controller = 0;
    invalidateAllCharacteristics(b.game);
    b.chars(bear);
    expect(b.game.objects.get(bear.id)!.controller).toBe(1);
  });

  it("Dungeon Geists: the creature stays tapped only while you control Dungeon Geists", () => {
    const b = mainPhase();
    const bear = b.play("Grizzly Bears", 1);
    const geists = enter(b, "Dungeon Geists", [[bear.id]]);
    expect(bear.tapped).toBe(true);
    untapStepOf(b, 1);
    expect(bear.tapped).toBe(true);
    dies(b, geists);
    untapStepOf(b, 1);
    expect(bear.tapped).toBe(false);
  });
});

describe("for as long as this remains on the battlefield", () => {
  it("Skilled Animator: the artifact is a 5/5 until the Animator goes, or phases out (CR 702.26f)", () => {
    const b = mainPhase();
    const ring = b.play("Sol Ring");
    const animator = enter(b, "Skilled Animator", [[ring.id]]);
    expect(size(b, ring)).toEqual([5, 5]);
    expect(cast(b, "Reality Ripple", { targets: [[animator.id]] })).toBe(true);
    expect(size(b, ring)).toEqual([null, null]);
  });
});

describe("for as long as this artifact remains tapped", () => {
  it("Endoskeleton: +0/+3 until it untaps, and not again when it is tapped later", () => {
    const b = mainPhase();
    const skeleton = b.play("Endoskeleton");
    const bear = b.play("Grizzly Bears");
    expect(activate(b, skeleton, { targets: [[bear.id]] })).toBe(true);
    expect(size(b, bear)).toEqual([2, 5]);
    untap(b.game, skeleton);
    expect(size(b, bear)).toEqual([2, 2]);
    skeleton.tapped = true;
    expect(size(b, bear)).toEqual([2, 2]);
  });

  it("Endoskeleton: nothing happens if it is untapped before the ability resolves (CR 611.2b)", () => {
    const b = mainPhase();
    const skeleton = b.play("Endoskeleton");
    const bear = b.play("Grizzly Bears");
    mana(b);
    aim(b, [[bear.id]]);
    b.game.priorityPlayer = 0;
    const action = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === skeleton.id)!;
    expect(perform(b.game, 0, { ...action, targets: [[bear.id]] })).toBe(true);
    expect(b.game.stack.length).toBe(1);
    untap(b.game, skeleton);
    resolveAll(b);
    expect(size(b, bear)).toEqual([2, 2]);
    skeleton.tapped = true;
    expect(size(b, bear)).toEqual([2, 2]);
  });

  it("Vedalken Shackles: kept tapped it keeps the creature; untapped it gives it back", () => {
    const b = mainPhase();
    const shackles = b.play("Vedalken Shackles");
    b.play("Island");
    b.play("Island");
    const bear = b.play("Grizzly Bears", 1);
    expect(activate(b, shackles, { targets: [[bear.id]] })).toBe(true);
    expect(b.game.objects.get(bear.id)!.controller).toBe(0);
    aim(b, [], 0, { chooseNotToUntap: () => true });
    untapStepOf(b, 0);
    expect([shackles.tapped, b.game.objects.get(bear.id)!.controller]).toEqual([true, 0]);
    aim(b, [], 0, { chooseNotToUntap: () => false });
    untapStepOf(b, 0);
    b.chars(bear);
    expect([shackles.tapped, b.game.objects.get(bear.id)!.controller]).toEqual([false, 1]);
  });

  it("with nobody to ask, it stays tapped only while something depends on it", () => {
    const b = mainPhase();
    const shackles = b.play("Vedalken Shackles");
    b.play("Island");
    b.play("Island");
    const bear = b.play("Grizzly Bears", 1);
    shackles.tapped = true;
    untapStepOf(b, 0);
    expect(shackles.tapped).toBe(false);
    activate(b, shackles, { targets: [[bear.id]] });
    untapStepOf(b, 0);
    expect(shackles.tapped).toBe(true);
    moveObject(b.game, shackles, Zone.GRAVEYARD);
    b.chars(bear);
    expect(b.game.objects.get(bear.id)!.controller).toBe(1);
  });
});

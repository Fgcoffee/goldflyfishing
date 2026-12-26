/** What restricted mana pays for, and what it doesn't (CR 106.6), on real cards. */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument } from "../../src/ir";
import { player } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { draw } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { canPayCost } from "../../src/rules/cr600_spells_and_abilities/paying";
import { legalActions } from "../../src/rules/legality";
import { parseCost } from "../../src/rules/mana/cost";
import { poolSnapshot } from "../../src/rules/mana/pool";
import { mainPhase } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./spending_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

/** A main phase where player 0 has these permanents, ready to use. */
function having(...names: string[]): [RealBoard, GameObject[]] {
  const b = mainPhase();
  b.game.priorityPlayer = 0;
  const made = names.map((name) => b.play(name));
  for (const obj of made) obj.summoningSick = false;
  return [b, made];
}
const mayCast = (b: RealBoard, card: GameObject): boolean =>
  legalActions(b.game, 0).some((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
const mayActivate = (b: RealBoard, obj: GameObject): boolean =>
  legalActions(b.game, 0).some((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === obj.id);
/** Tap it for the nth mana ability it has. */
function tapFor(b: RealBoard, obj: GameObject, nth = 0): void {
  const action = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.ACTIVATE_MANA_ABILITY && a.source === obj.id)[nth];
  expect(action).toBeDefined();
  expect(perform(b.game, 0, action!)).toBe(true);
}
const inPool = (b: RealBoard): number => poolSnapshot(player(b.game, 0).manaPool).reduce((n, [, k]) => n + k, 0);

describe("spells", () => {
  it("Unclaimed Territory's coloured mana: a creature spell of the chosen type only", () => {
    const [b, [land]] = having("Unclaimed Territory");
    land!.chosenType = "Elf";
    expect(mayCast(b, b.hand("Llanowar Elves"))).toBe(true);
    expect(mayCast(b, b.hand("Isamaru, Hound of Konda"))).toBe(false);
    expect(mayCast(b, b.hand("Shock"))).toBe(false);
  });
  it("two of them with different types make different mana", () => {
    const [b, [one, two]] = having("Unclaimed Territory", "Unclaimed Territory");
    one!.chosenType = "Elf";
    two!.chosenType = "Bear";
    const bears = b.hand("Grizzly Bears"); // {1}{G}: green from the Bear land, {C} from the other
    expect(mayCast(b, bears)).toBe(true);
    two!.chosenType = "Hound";
    expect(mayCast(b, bears)).toBe(false);
  });
  it("Great Hall of the Citadel: legendary spells", () => {
    const [b] = having("Great Hall of the Citadel", "Sol Ring");
    expect(mayCast(b, b.hand("Isamaru, Hound of Konda"))).toBe(true);
    expect(mayCast(b, b.hand("Llanowar Elves"))).toBe(false);
  });
  it("Immortus: noncreature spells", () => {
    const [b, [immortus]] = having("Immortus, Master of Eternity");
    draw(b.game, 0, 2);
    tapFor(b, immortus!); // {U} for each card drawn this turn
    expect(mayCast(b, b.hand("Think Twice"))).toBe(true);
    expect(mayCast(b, b.hand("Hill Giant"))).toBe(false);
  });
  it("Rootcoil Creeper: spells from your graveyard, not the same card from your hand", () => {
    const [b, [creeper]] = having("Rootcoil Creeper", "Sol Ring");
    expect(mayCast(b, b.graveyard("Think Twice"))).toBe(true); // flashback {2}{U}
    creeper!.tapped = true;
    const [c, [again]] = having("Rootcoil Creeper");
    tapFor(c, again!, 1);
    expect(inPool(c)).toBe(2);
    expect(mayCast(c, c.hand("Think Twice"))).toBe(false);
  });
  it("The Mightstone and Weakstone: anything but nonartifact spells", () => {
    const [b, [stone, lens]] = having("The Mightstone and Weakstone", "Walking Ballista");
    void lens;
    tapFor(b, stone!);
    expect(inPool(b)).toBe(2);
    expect(mayCast(b, b.hand("Prismatic Lens"))).toBe(true);
    expect(mayCast(b, b.hand("Grizzly Bears"))).toBe(false);
    expect(canPayCost(b.game, 0, { $: "Cost", components: [{ $: "CostComponent", kind: 0, mana: parseCost("{2}") }] } as never)).toBe(true); // an attack tax
  });
  it("Tournament Grounds: the restriction is on each of its colours", () => {
    const [b, [grounds]] = having("Tournament Grounds");
    expect(mayCast(b, b.hand("Shock"))).toBe(false); // {R}, but no Knight
    expect(mayCast(b, b.hand("Isamaru, Hound of Konda"))).toBe(false);
    expect(mayCast(b, b.hand("Steelclaw Lance"))).toBe(false); // {B}{R}: one is missing
    addMana(player(b.game, 0).manaPool, manaKind(4), 1);
    expect(mayCast(b, b.hand("Steelclaw Lance"))).toBe(true);
    expect(grounds!.tapped).toBe(false);
  });
  it("Troyan: mana value 5 or greater, or an {X} in the cost", () => {
    const [b, [troyan]] = having("Troyan, Gutsy Explorer");
    tapFor(b, troyan!);
    addMana(player(b.game, 0).manaPool, manaKind(8), 1);
    expect(mayCast(b, b.hand("Fireball"))).toBe(true);
    expect(mayCast(b, b.hand("Grizzly Bears"))).toBe(false);
    addMana(player(b.game, 0).manaPool, manaKind(16), 3);
    expect(mayCast(b, b.hand("Craw Wurm"))).toBe(true);
  });
});

describe("abilities", () => {
  it("Omen Hawker's mana activates abilities and casts nothing", () => {
    const [b, [hawker, ballista]] = having("Omen Hawker", "Walking Ballista");
    void hawker;
    ballista!.counters.set("+1/+1", 1);
    addMana(player(b.game, 0).manaPool, manaKind(0), 2);
    expect(mayActivate(b, ballista!)).toBe(true); // {4}: two from the Hawker
    expect(mayCast(b, b.hand("Hill Giant"))).toBe(false);
  });
  it("Castle Garenbrig: creature spells and abilities of creatures", () => {
    const [b, [castle, ballista]] = having("Castle Garenbrig", "Walking Ballista", "Sol Ring");
    ballista!.counters.set("+1/+1", 1);
    addMana(player(b.game, 0).manaPool, manaKind(16), 4);
    tapFor(b, castle!, 1);
    expect(inPool(b)).toBe(6);
    expect(mayCast(b, b.hand("Craw Wurm"))).toBe(true);
    expect(mayCast(b, b.hand("Think Twice"))).toBe(false);
    expect(mayActivate(b, ballista!)).toBe(true);
    expect(canPayCost(b.game, 0, { $: "Cost", components: [{ $: "CostComponent", kind: 0, mana: parseCost("{2}") }] } as never)).toBe(true); // Sol Ring, not the Castle
  });
  it("creature-spell mana doesn't pay for a creature's ability, nor for ward", () => {
    const [b, [chain]] = having("Food Chain", "Craw Wurm");
    tapFor(b, chain!); // exiles the Wurm for seven
    expect(inPool(b)).toBe(7);
    const ballista = b.play("Walking Ballista");
    ballista.counters.set("+1/+1", 1);
    expect(mayCast(b, b.hand("Hill Giant"))).toBe(true);
    ballista.counters.clear(); // its other ability needs one
    expect(mayActivate(b, ballista)).toBe(false);
    expect(canPayCost(b.game, 0, { $: "Cost", components: [{ $: "CostComponent", kind: 0, mana: parseCost("{2}") }] } as never)).toBe(false);
  });
  it("Eldrazi Temple: {C}{C} for a colorless Eldrazi spell, {C} for others", () => {
    const [b, [temple]] = having("Eldrazi Temple");
    expect(mayCast(b, b.hand("Prismatic Lens"))).toBe(false);
    addMana(player(b.game, 0).manaPool, manaKind(0), 8);
    expect(mayCast(b, b.hand("Ulamog, the Ceaseless Hunger"))).toBe(true);
    expect(temple!.tapped).toBe(false);
  });
});

describe("costs by name", () => {
  it("Elementalist's Palette: costs that contain {X}", () => {
    const [b, [palette]] = having("Elementalist's Palette");
    tapFor(b, palette!, 1);
    addMana(player(b.game, 0).manaPool, manaKind(8), 1);
    expect(mayCast(b, b.hand("Fireball"))).toBe(true);
    expect(mayCast(b, b.hand("Grizzly Bears"))).toBe(false);
  });
  it("Overgrown Zealot: turning permanents face up", () => {
    const [b, [zealot, angel]] = having("Overgrown Zealot", "Exalted Angel");
    angel!.faceDown = true;
    addMana(player(b.game, 0).manaPool, manaKind(1), 2);
    const up = () => legalActions(b.game, 0).some((a) => a.source === angel!.id && a.kind === ActionKind.SPECIAL);
    expect(up()).toBe(true); // {2}{W}{W}
    zealot!.tapped = true;
    expect(up()).toBe(false);
  });
});

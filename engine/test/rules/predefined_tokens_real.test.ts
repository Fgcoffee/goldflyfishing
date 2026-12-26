/** What the rules' own tokens can do (CR 111.10): a Treasure makes mana, a Food gains life, a Clue draws ... */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import { PREDEFINED_TOKENS } from "../../src/ir/predefined_tokens";
import type { CardDocument } from "../../src/ir";
import { CardType, Color } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import { newManaPool } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform } from "../../src/rules/cr100_game_concepts/priority";
import { createTokens } from "../../src/rules/cr100_game_concepts/tokens";
import { legalActions } from "../../src/rules/legality";
import { activate, aim, cast, enter, mainPhase, names, onBoard, resolveAll, size } from "./play_util";
import { addRealDocuments, type RealBoard } from "./real_cards";
import CARDS from "./predefined_tokens_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

/** A token of this subtype, as an effect that says no more than its name makes it. */
function token(b: RealBoard, subtype: string): GameObject {
  const spec = { $: "TokenSpec", types: PREDEFINED_TOKENS[subtype]!.types, subtypes: [subtype] };
  return createTokens(b.game, spec as never, 0, 1)[0]!;
}
const gone = (b: RealBoard, obj: GameObject): boolean => !b.game.battlefield.includes(obj.id);
const hand = (b: RealBoard): number => player(b.game, 0).hand.length;

describe("mana", () => {
  it("a spell is paid for with the Treasures a card made", () => {
    const b = mainPhase();
    b.game.priorityPlayer = 0;
    cast(b, "Swarming of Moria");
    player(b.game, 0).manaPool = newManaPool();
    const treasure = onBoard(b, "Treasure Token")!;
    const target = b.play("Grizzly Bears", 1);
    const shock = b.hand("Shock");
    aim(b, [[target.id]]);
    const action = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === shock.id);
    expect(action).toBeDefined();
    expect(perform(b.game, 0, { ...action!, targets: [[target.id]] })).toBe(true);
    resolveAll(b);
    expect(gone(b, treasure)).toBe(true);
    expect(onBoard(b, "Grizzly Bears")).toBeUndefined();
  });
  it("a tapped Treasure can't pay", () => {
    const b = mainPhase();
    token(b, "Treasure").tapped = true;
    const shock = b.hand("Shock");
    expect(legalActions(b.game, 0).some((a) => a.source === shock.id)).toBe(false);
  });
  it("a Powerstone pays for an artifact spell, not for another (Sarinth Greatwurm)", () => {
    const b = mainPhase();
    b.play("Sarinth Greatwurm");
    enter(b, "Forest");
    const stone = onBoard(b, "Powerstone Token")!;
    expect(stone.tapped).toBe(true);
    stone.tapped = false;
    const [ring, bears] = [b.hand("Sol Ring"), b.hand("Grizzly Bears")];
    const may = legalActions(b.game, 0).filter((a) => a.kind === ActionKind.CAST_SPELL).map((a) => a.source);
    expect(may).toContain(ring.id);
    expect(may).not.toContain(bears.id); // {1}{G}: the Forest's green, and no {1}
  });
});

describe("the others", () => {
  it("Food: {2}, {T}, sacrifice: 3 life (Gilded Goose)", () => {
    const b = mainPhase();
    enter(b, "Gilded Goose");
    const food = onBoard(b, "Food Token")!;
    expect(activate(b, food)).toBe(true);
    expect(player(b.game, 0).life).toBe(43);
    expect(gone(b, food)).toBe(true);
  });
  it("Clue: {2}, sacrifice: draw a card (Thraben Inspector), tapped or not", () => {
    const b = mainPhase();
    enter(b, "Thraben Inspector");
    const clue = onBoard(b, "Clue Token")!;
    clue.tapped = true;
    const before = hand(b);
    expect(activate(b, clue)).toBe(true);
    expect(hand(b)).toBe(before + 1);
    expect(gone(b, clue)).toBe(true);
  });
  it("Blood: {1}, {T}, discard a card, sacrifice: draw a card (Voldaren Epicure)", () => {
    const b = mainPhase();
    enter(b, "Voldaren Epicure");
    const blood = onBoard(b, "Blood Token")!;
    expect(activate(b, blood)).toBe(false); // no card to discard
    b.hand("Shock");
    expect(activate(b, blood)).toBe(true);
    expect(names(b, player(b.game, 0).hand)).toEqual(["Mountain"]);
    expect(names(b, player(b.game, 0).graveyard)).toEqual(["Shock"]);
  });
  it("Lander: a basic land onto the battlefield tapped (Sami's Curiosity)", () => {
    const b = mainPhase();
    cast(b, "Sami's Curiosity");
    const lander = onBoard(b, "Lander Token")!;
    expect(activate(b, lander)).toBe(true);
    expect(onBoard(b, "Mountain")!.tapped).toBe(true);
    expect(gone(b, lander)).toBe(true);
  });
  it("Mutagen: a +1/+1 counter, only as a sorcery (Raphael)", () => {
    const b = mainPhase();
    enter(b, "Raphael, the Muscle");
    const bears = b.play("Grizzly Bears");
    const mutagen = onBoard(b, "Mutagen Token")!;
    b.game.activePlayer = 1;
    expect(activate(b, mutagen, { targets: [[bears.id]] })).toBe(false);
    b.game.activePlayer = 0;
    expect(activate(b, mutagen, { targets: [[bears.id]] })).toBe(true);
    expect(counterCount(bears, "+1/+1")).toBe(1);
  });
  it("Map: your creature explores, as a sorcery", () => {
    const b = mainPhase();
    const bears = b.play("Grizzly Bears");
    const map = token(b, "Map");
    const before = hand(b);
    expect(activate(b, map, { targets: [[bears.id]] })).toBe(true);
    expect(hand(b)).toBe(before + 1); // a Mountain on top
    expect(size(b, bears)).toEqual([2, 2]);
  });
  it("Junk: the top card, to play this turn", () => {
    const b = mainPhase();
    const junk = token(b, "Junk");
    expect(activate(b, junk)).toBe(true);
    const [card] = b.game.exile;
    expect(legalActions(b.game, 0).some((a) => a.kind === ActionKind.PLAY_LAND && a.source === card)).toBe(true);
  });
  it("Shard is an enchantment: scry 1, then draw a card", () => {
    const b = mainPhase();
    const shard = token(b, "Shard");
    expect(b.chars(shard).typeLine.types).toBe(CardType.ENCHANTMENT);
    const before = hand(b);
    expect(activate(b, shard)).toBe(true);
    expect(hand(b)).toBe(before + 1);
  });
  it("a Walker is a 2/2 black Zombie named Walker (Enkira)", () => {
    const b = mainPhase();
    enter(b, "Enkira, Hostile Scavenger");
    const walkers = b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => b.chars(o).name === "Walker");
    expect(walkers).toHaveLength(2);
    expect(size(b, walkers[0]!)).toEqual([2, 2]);
    expect(b.chars(walkers[0]!).colors).toBe(Color.BLACK);
    expect(b.chars(walkers[0]!).typeLine.subtypes).toEqual(["Zombie"]);
  });
  it("a copy of one can do the same, and so can one a replacement adds (Donatello)", () => {
    const b = mainPhase();
    b.play("Donatello, the Brains");
    enter(b, "Gilded Goose");
    const mutagen = onBoard(b, "Mutagen Token")!;
    expect(b.chars(mutagen).abilities).toHaveLength(1);
  });
});

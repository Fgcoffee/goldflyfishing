// create-token-copy (CR 707.2, 707.9a-b, 111.1), on real cards: Quantum
// Misalignment ("Create a token that's a copy of target creature you
// control, except it isn't legendary.") and Electroduplicate ("..., except
// it has haste and \"At the beginning of the end step, sacrifice this
// token.\""). An unread wording stays switched off.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Supertype, Zone } from "../../src/kernel/enums";
import { player } from "../../src/kernel/game";
import { ObjectKind, type GameObject } from "../../src/kernel/gameobject";
import { event, EventKind } from "../../src/kernel/events";
import { emit } from "../../src/rules/emit";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { IMPLEMENTED_DUMMIES, tokenCopyOf, unbuiltPlaceholders } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { RealBoard } from "./real_cards";

function board(): RealBoard {
  const b = new RealBoard();
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
function cast(b: RealBoard, name: string, colour: Color, generic: number, target: GameObject): void {
  const card = b.hand(name, 0);
  addMana(player(b.game, 0).manaPool, manaKind(colour), 1);
  addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), generic);
  const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id)!;
  expect(act).toBeDefined();
  expect(perform(b.game, 0, { ...act, targets: [[target.id]] })).toBe(true);
  resolveAll(b);
}
const tokens = (b: RealBoard, name: string): GameObject[] =>
  b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => o.kind === ObjectKind.TOKEN && characteristicsOf(b.game, o).name === name);

describe("create-token-copy", () => {
  it("Quantum Misalignment: a token copy of Talion that isn't legendary, so both stay (CR 707.9b, 704.5j)", () => {
    const b = board();
    const talion = b.play("Talion, the Kindly Lord", 0);
    cast(b, "Quantum Misalignment", Color.BLUE, 4, talion);
    const [token] = tokens(b, "Talion, the Kindly Lord");
    expect(token).toBeDefined();
    const chars = characteristicsOf(b.game, token!);
    expect(chars.typeLine.supertypes & Supertype.LEGENDARY).toBe(0);
    expect([chars.power, chars.toughness]).toEqual([3, 4]);
    expect(talion.zone).toBe(Zone.BATTLEFIELD);
    expect(IMPLEMENTED_DUMMIES.has("create-token-copy")).toBe(true);
  });

  it("Electroduplicate: a hasty token copy of Grizzly Bears, sacrificed at the beginning of the end step", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 0);
    cast(b, "Electroduplicate", Color.RED, 2, bears);
    const made = tokens(b, "Grizzly Bears");
    expect(made).toHaveLength(1);
    expect(hasKeyword(characteristicsOf(b.game, made[0]!), "Haste")).toBe(true);
    b.game.phase = Phase.ENDING;
    b.game.step = Step.END_STEP;
    emit(b.game, event(EventKind.END_STEP, { player: 0 }));
    resolveAll(b);
    expect(tokens(b, "Grizzly Bears")).toHaveLength(0);
    expect(bears.zone).toBe(Zone.BATTLEFIELD);
  });

  it("reads only the wordings it handles; the rest stay switched off", () => {
    expect(tokenCopyOf("Create a tapped token that's a copy of target token you control.")?.tapped).toBe(true);
    expect(tokenCopyOf("Create a token that's a copy of target creature, except it has haste and \"At the beginning of the end step, exile this token.\"")?.endStep).toBe("EXILE");
    for (const text of [
      "For each of X target permanents, create X tokens that are copies of that permanent.",
      "Create a token that's a copy of target non-Frog creature, except it's a 1/1 green Frog.",
      "Target player creates a token that's a copy of target creature you control.",
    ]) {
      expect(tokenCopyOf(text)).toBeNull();
      const ability = { $: "Ability", kind: 3, effects: [{ $: "Effect", kind: 998, rule: "create-token-copy", text }] };
      expect(unbuiltPlaceholders(ability as never)).toEqual(["create-token-copy"]);
    }
  });
});

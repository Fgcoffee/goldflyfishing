// escapes-with-counters (CR 702.138b-c), on real cards: Woe Strider ("This
// creature escapes with two +1/+1 counters on it.") cast with escape from
// the graveyard enters with the counters; cast from hand, it doesn't.
// Hardened Scales adds one (CR 122.6: counters it enters with are "put" on
// it). The escape cards aren't in schema/fixtures; their parsed documents are
// in data/escapes_with_counters_cards.json (mtgfish.ir.store.card_document).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { Ability, CardDocument } from "../../src/ir";
import { complete, faceAbilities } from "../../src/ir";
import type { CardDef } from "../../src/kernel/card";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, newGame, player, type Game } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { newPlayer } from "../../src/rules/cr100_game_concepts/player";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { activeAbilities, escapeCountersOf, IMPLEMENTED_DUMMIES, understoodWording } from "../../src/rules/dummies";
import { legalActions } from "../../src/rules/legality";
import { realCard, REAL_ABILITIES } from "./real_cards";

const FILES = import.meta.glob("./data/escapes_with_counters_cards.json", { eager: true, import: "default" }) as Record<string, CardDocument[]>;
const BY_NAME = new Map<string, CardDocument>();
for (const docs of Object.values(FILES)) for (const doc of docs) BY_NAME.set(doc.name, doc);
const CARDS = new Map<string, CardDef>();

function cardDef(name: string): CardDef {
  const doc = BY_NAME.get(name);
  if (doc === undefined) return realCard(name);
  let card = CARDS.get(name);
  if (card === undefined) CARDS.set(name, (card = complete(doc.card) as unknown as CardDef));
  return card;
}

function board(): Game {
  const game = newGame([newPlayer(0), newPlayer(1)], {
    abilityProvider: {
      abilitiesFor(card: unknown, faceIndex: number): readonly Ability[] {
        const name = (card as CardDef | null)?.name;
        const face = name === undefined ? undefined : BY_NAME.get(name)?.faces.find((f) => f.face === faceIndex);
        return face === undefined ? REAL_ABILITIES.abilitiesFor(card, faceIndex) : activeAbilities(faceAbilities(face));
      },
    },
  });
  game.activePlayer = 0;
  game.phase = Phase.PRECOMBAT_MAIN;
  game.step = Step.MAIN;
  for (const p of game.players) game.agents.set(p.id, new PassingAgent());
  return game;
}
function put(game: Game, name: string, zone: Zone, owner = 0): GameObject {
  const obj = createObject(game, cardDef(name), owner, zone);
  obj.summoningSick = false;
  game.epoch += 1;
  return obj;
}
function resolveAll(game: Game): void {
  settle(game);
  while (game.stack.length > 0) {
    resolveTop(game);
    settle(game);
  }
}
/** The Woe Strider on the battlefield, if one is there. */
const strider = (game: Game): GameObject | undefined =>
  game.battlefield.map((id) => game.objects.get(id)!).find((o) => characteristicsOf(game, o).name === "Woe Strider");

/** Cast Woe Strider: from the graveyard with escape ({3}{B}{B}, exile four other cards), or from hand. */
function castStrider(game: Game, from: Zone): GameObject {
  const card = put(game, "Woe Strider", from);
  if (from === Zone.GRAVEYARD) for (let i = 0; i < 4; i++) put(game, "Forest", Zone.GRAVEYARD);
  const pool = player(game, 0).manaPool;
  addMana(pool, manaKind(Color.BLACK), 2);
  addMana(pool, manaKind(Color.NONE), 3);
  const act = legalActions(game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id && (from === Zone.HAND ? a.alternativeCost < 0 : a.alternativeCost >= 0));
  expect(act).toBeDefined();
  expect(perform(game, 0, act!)).toBe(true);
  resolveAll(game);
  const permanent = strider(game);
  expect(permanent).toBeDefined();
  return permanent!;
}

describe("escapes-with-counters: the reader", () => {
  it("is built and reads the wordings", () => {
    expect(IMPLEMENTED_DUMMIES.has("escapes-with-counters")).toBe(true);
    expect(escapeCountersOf("This creature escapes with two +1/+1 counters on it.")).toEqual({ kind: "+1/+1", count: 2 });
    expect(escapeCountersOf("This creature escapes with a +1/+1 counter on it.")).toEqual({ kind: "+1/+1", count: 1 });
    expect(escapeCountersOf("This creature escapes with your choice of a +1/+1 counter or a flying counter on it.")).toEqual({ kind: "+1/+1", count: 1 });
    expect(understoodWording("escapes-with-counters", "This creature escapes with X +1/+1 counters on it.")).toBe(false);
  });
});

describe("escapes-with-counters: Woe Strider", () => {
  it("escaped (cast from the graveyard with escape): enters with two +1/+1 counters", () => {
    const game = board();
    const permanent = castStrider(game, Zone.GRAVEYARD);
    expect(counterCount(permanent, "+1/+1")).toBe(2);
    expect(game.exile.length).toBe(4);
    game.epoch += 1;
    const chars = characteristicsOf(game, permanent);
    expect([chars.power, chars.toughness]).toEqual([5, 4]);
  });

  it("cast from hand: it didn't escape, so no counters", () => {
    const game = board();
    const permanent = castStrider(game, Zone.HAND);
    expect(counterCount(permanent, "+1/+1")).toBe(0);
  });

  it("Hardened Scales adds one (CR 122.6, 614.1a)", () => {
    const game = board();
    put(game, "Hardened Scales", Zone.BATTLEFIELD);
    const permanent = castStrider(game, Zone.GRAVEYARD);
    expect(counterCount(permanent, "+1/+1")).toBe(3);
  });
});

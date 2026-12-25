/**
 * Losing, winning and not being able to (CR 104, 101.2), life totals set to a
 * number (CR 119.5), and "choose one that hasn't been chosen" (CR 700.2, 603.3c).
 */
import { describe, expect, it } from "vitest";
import "../../src/rules/match";
import type { CardDocument, Effect } from "../../src/ir";
import { Color, LossReason, Phase, Step, Zone } from "../../src/kernel/enums";
import { event, EventKind } from "../../src/kernel/events";
import { cloneGame, player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { playerTarget, type PlayerId } from "../../src/kernel/ids";
import { concede, discard, playerWins } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { legalActions } from "../../src/rules/legality";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { checkStateBasedActions } from "../../src/rules/cr700_additional_rules/sba";
import { emit } from "../../src/rules/emit";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import { addRealDocuments, RealBoard } from "./real_cards";
import CARDS from "./win_lose_cards.json";

addRealDocuments(CARDS as unknown as CardDocument[]);

function board(players = 3): RealBoard {
  const b = new RealBoard(players);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  return b;
}
function resolveAll(b: RealBoard): void {
  settle(b.game);
  while (!b.game.gameOver && b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
const lost = (game: Game): boolean[] => game.players.map((p) => p.hasLost);
const upkeep = (b: RealBoard, who: PlayerId = 0): void => {
  b.game.activePlayer = who;
  b.game.phase = Phase.BEGINNING;
  b.game.step = Step.UPKEEP;
  b.game.modesChosenThisTurn.clear();
  emit(b.game, event(EventKind.UPKEEP, { player: who }));
};
/** Picks the mode whose words contain `wanted`, where it is offered; records what was. */
function modes(b: RealBoard, wanted: string[]): string[][] {
  const offers: string[][] = [];
  setAgent(b.game, 0, {
    chooseTargets: () => [[playerTarget(1)]],
    chooseModes: (_g: Game, _p: PlayerId, _s: number, options: [number, Effect, number][]) => {
      offers.push(options.map(([, mode]) => String(mode.text)));
      const next = wanted.shift();
      const found = options.find(([, mode]) => next !== undefined && String(mode.text).includes(next));
      return found === undefined ? [] : [found[0]];
    },
  } as never);
  return offers;
}

describe("losing the game", () => {
  it("Door to Nothingness: the target loses and leaves; the others play on", () => {
    const b = board();
    const door = b.play("Door to Nothingness");
    for (const c of [Color.WHITE, Color.BLUE, Color.BLACK, Color.RED, Color.GREEN]) addMana(player(b.game, 0).manaPool, manaKind(c), 2);
    b.play("Grizzly Bears", 1);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === door.id)!;
    expect(perform(b.game, 0, { ...act, targets: [[playerTarget(1)]] })).toBe(true);
    resolveAll(b);
    expect(lost(b.game)).toEqual([false, true, false]);
    expect(b.game.gameOver).toBe(false);
    expect(b.game.battlefield.filter((id) => b.game.objects.get(id)!.controller === 1)).toEqual([]);
  });

  it("Phage's combat damage makes that player lose", () => {
    const b = board();
    const phage = b.play("Phage the Untouchable");
    emit(b.game, event(EventKind.COMBAT_DAMAGE_DEALT, { player: 2, source: phage.id, sourceController: 0, amount: 4 }));
    resolveAll(b);
    expect(lost(b.game)).toEqual([false, false, true]);
  });

  it("Platinum Angel: not from life, poison or an effect, until she is gone; conceding still works", () => {
    const b = board();
    const angel = b.play("Platinum Angel", 1);
    player(b.game, 1).life = -5;
    player(b.game, 1).poison = 12;
    expect(checkStateBasedActions(b.game)).toBe(false);
    playerWins(b.game, 0);
    expect([lost(b.game), b.game.gameOver]).toEqual([[false, false, false], false]);
    const copy = cloneGame(b.game);
    concede(copy, 1);
    expect(lost(copy)).toEqual([false, true, false]);
    moveObject(b.game, angel, Zone.HAND);
    checkStateBasedActions(b.game);
    expect(lost(b.game)).toEqual([false, true, false]);
  });

  it("Abyssal Persecutor: its controller can't win by an effect, but does as the last player left (CR 104.2a)", () => {
    const b = board(2);
    const demon = b.play("Abyssal Persecutor");
    playerWins(b.game, 0);
    expect(b.game.gameOver).toBe(false);
    player(b.game, 1).life = 0;
    checkStateBasedActions(b.game);
    expect(lost(b.game)).toEqual([false, false]);
    concede(b.game, 1);
    expect([b.game.gameOver, b.game.winners]).toEqual([true, [0]]);
    expect(demon.controller).toBe(0);
  });

  it("Lich's Mastery leaving the battlefield loses its controller the game", () => {
    const b = board();
    const mastery = b.play("Lich's Mastery");
    player(b.game, 0).life = -3;
    expect(checkStateBasedActions(b.game)).toBe(false);
    player(b.game, 0).life = 20;
    moveObject(b.game, mastery, Zone.HAND);
    resolveAll(b);
    expect(lost(b.game)).toEqual([true, false, false]);
    expect(player(b.game, 0).lossReason).toBe(LossReason.EFFECT);
  });
});

describe("life total becomes (CR 119.5)", () => {
  it("Magister Sphinx: the target loses the difference; Form of the Dragon: a gain", () => {
    const b = board();
    setAgent(b.game, 0, { chooseTargets: () => [[playerTarget(1)]] });
    moveObject(b.game, b.hand("Magister Sphinx", 0), Zone.BATTLEFIELD);
    resolveAll(b);
    expect(b.game.players.map((p) => p.life)).toEqual([40, 10, 40]);
    b.play("Form of the Dragon");
    player(b.game, 0).life = 2;
    b.game.phase = Phase.ENDING;
    b.game.step = Step.END_STEP;
    emit(b.game, event(EventKind.END_STEP, { player: 0 }));
    resolveAll(b);
    expect(player(b.game, 0).life).toBe(5);
  });

  it("Biorhythm: each player's own creatures", () => {
    const b = board();
    b.play("Grizzly Bears");
    b.play("Grizzly Bears");
    b.play("Grizzly Bears", 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.GREEN), 8);
    const spell = b.hand("Biorhythm", 0);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === spell.id)!;
    expect(perform(b.game, 0, act)).toBe(true);
    resolveAll(b);
    expect(b.game.players.map((p) => p.life)).toEqual([2, 1, 0]);
    expect(lost(b.game)).toEqual([false, false, true]);
  });
});

describe("choose one that hasn't been chosen", () => {
  it("Demonic Pact: each once, the last one loses the game", () => {
    const b = board();
    for (let i = 0; i < 6; i += 1) moveObject(b.game, b.hand("Forest", 0), Zone.LIBRARY);
    const offers = modes(b, ["4 damage", "Draw two", "discards", "lose the game"]);
    b.play("Demonic Pact");
    for (let i = 0; i < 4; i += 1) {
      upkeep(b);
      resolveAll(b);
    }
    expect(offers.map((o) => o.length)).toEqual([4, 3, 2, 1]);
    expect(player(b.game, 1).life).toBe(36);
    expect(lost(b.game)).toEqual([true, false, false]);
  });

  it("two of them have choices of their own, and one that left and came back starts again (CR 400.7)", () => {
    const b = board();
    for (let i = 0; i < 9; i += 1) moveObject(b.game, b.hand("Forest", 0), Zone.LIBRARY);
    const offers = modes(b, ["Draw two", "Draw two", "Draw two"]);
    const first = b.play("Demonic Pact");
    b.play("Demonic Pact");
    upkeep(b);
    resolveAll(b);
    expect(offers.map((o) => o.length)).toEqual([4, 4]);
    const back = moveObject(b.game, moveObject(b.game, first, Zone.HAND), Zone.BATTLEFIELD);
    expect(back.id).not.toBe(first.id);
    upkeep(b);
    settle(b.game);
    expect(offers.map((o) => o.length).sort()).toEqual([3, 4, 4, 4]);
  });

  it("Monument to Endurance: three times a turn, then the trigger is removed (CR 603.3c); the next turn all are back", () => {
    const b = board();
    const offers = modes(b, ["loses 3 life", "Treasure", "Draw a card", "loses 3 life"]);
    b.play("Monument to Endurance");
    moveObject(b.game, b.hand("Forest", 0), Zone.LIBRARY);
    const loot = (): void => {
      discard(b.game, b.hand("Forest", 0));
      resolveAll(b);
    };
    for (let i = 0; i < 4; i += 1) loot();
    expect(offers.map((o) => o.length)).toEqual([3, 2, 1]);
    expect(player(b.game, 1).life).toBe(37);
    b.game.modesChosenThisTurn.clear();
    loot();
    expect(offers.at(-1)).toHaveLength(3);
    expect(player(b.game, 1).life).toBe(34);
  });

  it("Three Bowls of Porridge: can't be activated with nothing left to choose", () => {
    const b = board();
    const bowls = b.play("Three Bowls of Porridge");
    b.play("Grizzly Bears", 1);
    const bowl = (): ReturnType<typeof legalActions> =>
      legalActions(b.game, 0).filter((a) => a.kind === ActionKind.ACTIVATE_ABILITY && a.source === bowls.id);
    addMana(player(b.game, 0).manaPool, manaKind(Color.WHITE), 2);
    expect(bowl()).toHaveLength(1);
    const text = String((bowl()[0] as { text?: string }).text ?? "");
    for (const index of [0, 1, 2]) b.game.modesChosen.add(`${bowls.id}|${index}|${modalText(bowls)}`);
    expect(bowl()).toHaveLength(0);
    expect(text).toBeDefined();
  });
});

function modalText(obj: GameObject): string {
  const doc = (CARDS as unknown as { name: string; faces: { abilities: { effects: { text?: string }[] }[] }[] }[]).find((d) => d.name === (obj.card as { name: string }).name)!;
  return doc.faces[0]!.abilities[0]!.effects[0]!.text ?? "";
}

// "If", "as long as" and "unless", on real cards: what "it" is in a static
// ability's condition (F113), ascend and the city's blessing (F114, CR
// 702.131), the monarch, delirium, morbid, revolt, celebration, last turn's
// spells, where a spell was cast from, and abilities that say they function
// from the graveyard (CR 113.6b). The cards' IR is in conditions_cards.json,
// exported by mtgfish.ir.store.card_document.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { cloneGame, player, type Game } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import { attach, destroy, gainLife, loseLife, putIntoGraveyard, sacrifice, tap, untap } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { abilityKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { attackers, canAttack, declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { DEFAULT_TURN_OPTIONS, takeTurn } from "../../src/rules/cr500_turn_structure/turn";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { becomeMonarch } from "../../src/rules/cr700_additional_rules/designations";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import DOCS from "./conditions_cards.json";
import { addRealDocuments, RealBoard } from "./real_cards";

addRealDocuments(DOCS as unknown as CardDocument[]);

function board(players = 2): RealBoard {
  const b = new RealBoard(players);
  b.game.turn = 3;
  b.game.activePlayer = 0;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  for (const p of b.game.players) b.game.agents.set(p.id, new PassingAgent());
  return b;
}
function resolveAll(game: Game): void {
  settle(game);
  while (game.stack.length > 0) {
    resolveTop(game);
    settle(game);
  }
}
function now(game: Game, o: GameObject): GameObject {
  while (o.supersededBy && game.objects.has(o.supersededBy)) o = game.objects.get(o.supersededBy)!;
  return o;
}
const has = (b: RealBoard, o: GameObject, word: string): boolean =>
  b.chars(o).abilities.some((a) => abilityKeyword(a).toLowerCase() === word.toLowerCase());
/** Puts a card from hand onto the battlefield, as an effect would. */
const enter = (b: RealBoard, name: string, controller = 0): GameObject => {
  const o = moveObject(b.game, b.hand(name, controller), Zone.BATTLEFIELD);
  resolveAll(b.game);
  return now(b.game, o);
};
function cast(b: RealBoard, card: GameObject, colour: Color, amount: number): void {
  addMana(player(b.game, card.owner).manaPool, manaKind(colour), amount);
  const action = legalActions(b.game, card.owner).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(action, "castable").toBeDefined();
  expect(perform(b.game, card.owner, action!)).toBe(true);
}

describe('"it" in a static ability\'s condition (F113)', () => {
  it("the source itself: Paradise Druid has hexproof only while untapped", () => {
    const b = board();
    const druid = b.play("Paradise Druid");
    expect(has(b, druid, "hexproof")).toBe(true);
    tap(b.game, druid);
    expect(has(b, druid, "hexproof")).toBe(false);
    untap(b.game, druid);
    expect(has(b, druid, "hexproof")).toBe(true);
  });
  it("the enchanted creature: Spectral Cloak follows the creature's state, not the Aura's", () => {
    const b = board();
    const bears = b.play("Grizzly Bears");
    const cloak = b.play("Spectral Cloak");
    attach(b.game, cloak, bears);
    b.game.epoch += 1;
    expect(has(b, bears, "shroud")).toBe(true);
    tap(b.game, bears);
    expect(has(b, bears, "shroud")).toBe(false);
    untap(b.game, bears);
    tap(b.game, cloak);
    expect(has(b, bears, "shroud")).toBe(true);
  });
  it("each of a group on its own: Earth Surge pumps the land that is a creature and no other", () => {
    const b = board();
    b.play("Earth Surge");
    const arbor = b.play("Dryad Arbor");
    const forest = b.play("Forest");
    expect([b.chars(arbor).power, b.chars(arbor).toughness]).toEqual([3, 3]);
    expect(b.chars(forest).power).toBeNull();
  });
});

describe("ascend and the city's blessing (CR 702.131, F114)", () => {
  it("ten permanents give the blessing at once, without the stack, and it stays", () => {
    const b = board();
    const swordtooth = b.play("Wayward Swordtooth");
    for (let i = 0; i < 8; i++) b.play("Forest");
    settle(b.game);
    expect(player(b.game, 0).hasCityBlessing).toBe(false);
    expect(canAttack(b.game, swordtooth)).toBe(false);
    const tenth = b.play("Forest");
    settle(b.game);
    expect(b.game.stack.length).toBe(0);
    expect(player(b.game, 0).hasCityBlessing).toBe(true);
    expect(player(b.game, 1).hasCityBlessing).toBe(false);
    expect(canAttack(b.game, swordtooth)).toBe(true);
    putIntoGraveyard(b.game, tenth);
    settle(b.game);
    expect(player(b.game, 0).hasCityBlessing).toBe(true);
  });
  it("ten permanents without ascend give nothing", () => {
    const b = board();
    for (let i = 0; i < 12; i++) b.play("Forest");
    settle(b.game);
    expect(player(b.game, 0).hasCityBlessing).toBe(false);
  });
  it.each([
    [9, 2, false],
    [10, 3, true],
  ])("on a sorcery, with %i permanents: draws %i", (lands, drawn, blessed) => {
    const b = board();
    for (let i = 0; i < lands; i++) b.play("Forest");
    for (let i = 0; i < 5; i++) moveObject(b.game, b.hand("Grizzly Bears"), Zone.LIBRARY);
    const secrets = b.hand("Secrets of the Golden City");
    cast(b, secrets, Color.BLUE, 3);
    expect(player(b.game, 0).hasCityBlessing).toBe(false); // CR 702.131a: as it resolves
    resolveAll(b.game);
    expect(player(b.game, 0).hasCityBlessing).toBe(blessed);
    expect(player(b.game, 0).hand.length).toBe(drawn);
  });
});

describe("what happened this turn", () => {
  it("morbid: Gravetiller Wurm counts a creature that died, whoever's it was", () => {
    const b = board();
    expect(counterCount(enter(b, "Gravetiller Wurm"), "+1/+1")).toBe(0);
    destroy(b.game, b.play("Forest", 1)); // not a creature
    expect(counterCount(enter(b, "Gravetiller Wurm"), "+1/+1")).toBe(0);
    destroy(b.game, b.play("Grizzly Bears", 1));
    expect(counterCount(enter(b, "Gravetiller Wurm"), "+1/+1")).toBe(4);
  });
  it("revolt: Greenwheel Liberator asks about a permanent you controlled", () => {
    const b = board();
    putIntoGraveyard(b.game, b.play("Forest", 1));
    expect(counterCount(enter(b, "Greenwheel Liberator"), "+1/+1")).toBe(0);
    putIntoGraveyard(b.game, b.play("Forest", 0));
    expect(counterCount(enter(b, "Greenwheel Liberator"), "+1/+1")).toBe(2);
  });
  it("celebration: Gallant Pie-Wielder has double strike after the second nonland permanent", () => {
    const b = board();
    const wielder = b.play("Gallant Pie-Wielder");
    expect(has(b, wielder, "double strike")).toBe(false);
    enter(b, "Memnite");
    enter(b, "Forest");
    enter(b, "Memnite", 1);
    expect(has(b, wielder, "double strike")).toBe(false);
    const second = enter(b, "Memnite");
    expect(has(b, wielder, "double strike")).toBe(true);
    putIntoGraveyard(b.game, second); // it did enter, gone or not
    expect(has(b, wielder, "double strike")).toBe(true);
  });
  it("another red spell: Hotheaded Giant isn't its own", () => {
    const alone = board();
    const giant = alone.hand("Hotheaded Giant");
    cast(alone, giant, Color.RED, 4);
    resolveAll(alone.game);
    expect(counterCount(now(alone.game, giant), "-1/-1")).toBe(2);
    const b = board();
    b.play("Grizzly Bears", 1);
    cast(b, b.hand("Shock"), Color.RED, 1);
    resolveAll(b.game);
    const second = b.hand("Hotheaded Giant");
    cast(b, second, Color.RED, 4);
    resolveAll(b.game);
    expect(counterCount(now(b.game, second), "-1/-1")).toBe(0);
  });
  it("a clone keeps its own record", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 1);
    const copy = cloneGame(b.game);
    destroy(copy, copy.objects.get(bears.id)!);
    expect(copy.turnObjects.length).toBeGreaterThan(0);
    expect(b.game.turnObjects.length).toBe(0);
  });
});

/** Cards to draw, so nobody loses to an empty library during a whole turn. */
function stock(b: RealBoard, playerId = 0): void {
  for (let i = 0; i < 5; i++) moveObject(b.game, b.hand("Forest", playerId), Zone.LIBRARY);
}

describe("last turn's spells (Village Ironsmith)", () => {
  it.each([
    [0, 1],
    [1, 0],
  ])("%i spells cast last turn: face %i after the next upkeep", (spells, face) => {
    const b = board();
    stock(b);
    const smith = b.play("Village Ironsmith // Ironfang");
    if (spells > 0) {
      cast(b, b.hand("Memnite", 0), Color.NONE, 0);
      resolveAll(b.game);
    }
    takeTurn(b.game, DEFAULT_TURN_OPTIONS);
    expect(smith.faceIndex).toBe(face);
  });
  it("turns back when some one player cast two, not when two players cast one each", () => {
    for (const [mine, theirs, face] of [
      [1, 1, 1],
      [0, 2, 0],
    ] as const) {
      const b = board();
      stock(b);
      const smith = b.play("Village Ironsmith // Ironfang");
      smith.faceIndex = 1;
      b.game.epoch += 1;
      for (const [count, who] of [
        [mine, 0],
        [theirs, 1],
      ] as const) {
        b.game.activePlayer = who;
        for (let i = 0; i < count; i++) {
          cast(b, b.hand("Memnite", who), Color.NONE, 0);
          resolveAll(b.game);
        }
      }
      b.game.activePlayer = 0;
      takeTurn(b.game, DEFAULT_TURN_OPTIONS);
      expect(smith.faceIndex).toBe(face);
    }
  });
});

describe("designations", () => {
  it.each([
    ["nobody", null, 0],
    ["an opponent", 1, 0],
    ["its controller", 0, 1],
  ] as const)("Throne Warden's end step when the monarch is %s", (_who, king, counters) => {
    const b = board();
    stock(b);
    const warden = b.play("Throne Warden");
    if (king !== null) becomeMonarch(b.game, king);
    takeTurn(b.game, DEFAULT_TURN_OPTIONS);
    expect(counterCount(warden, "+1/+1")).toBe(counters);
  });
});

describe("counts", () => {
  it("delirium: Gnarlwood Dryad counts types, not cards, in your graveyard alone", () => {
    const b = board();
    const dryad = b.play("Gnarlwood Dryad");
    b.graveyard("Grizzly Bears");
    b.graveyard("Shock");
    b.graveyard("Forest");
    b.graveyard("Lightning Bolt");
    b.graveyard("Earth Surge", 1);
    expect(b.chars(dryad).power).toBe(1);
    b.graveyard("Memnite"); // artifact creature: the fourth type
    expect(b.chars(dryad).power).toBe(3);
  });
  it("different mana values, a card without a cost being 0 (CR 202.3a): Syndicate Infiltrator", () => {
    const b = board();
    const infiltrator = b.play("Syndicate Infiltrator");
    const base = b.chars(infiltrator).power!;
    for (const name of ["Forest", "Memnite", "Shock", "Lightning Bolt", "Grizzly Bears", "Hotheaded Giant"]) b.graveyard(name);
    b.graveyard("Woodborn Behemoth", 1);
    expect(b.chars(infiltrator).power).toBe(base); // 0, 1, 2 and 4
    b.graveyard("Woodborn Behemoth");
    expect(b.chars(infiltrator).power).toBe(base + 2);
  });
  it("some one opponent's graveyard (CR 102.3): Soaring Thought-Thief", () => {
    const b = board(3);
    const thief = b.play("Soaring Thought-Thief");
    const base = b.chars(thief).power!;
    for (let i = 0; i < 7; i++) {
      b.graveyard("Forest", 1);
      b.graveyard("Forest", 2);
      b.graveyard("Forest", 0);
    }
    b.graveyard("Forest", 0);
    expect(b.chars(thief).power).toBe(base);
    b.graveyard("Forest", 2);
    expect(b.chars(thief).power).toBe(base + 1);
  });
});

describe("where a spell was cast from", () => {
  it("Angel of the Dire Hour exiles the attackers when cast from hand, not when put onto the battlefield", () => {
    for (const fromHand of [false, true]) {
      const b = board();
      const attacker = b.play("Grizzly Bears", 1);
      const home = b.play("Grizzly Bears", 1);
      b.game.activePlayer = 1;
      b.game.phase = Phase.COMBAT;
      b.game.step = Step.DECLARE_ATTACKERS;
      setAgent(b.game, 1, { declareAttackers: () => new Map([[attacker.id, 0]]) });
      declareAttackers(b.game);
      expect([...attackers(b.game).keys()]).toEqual([attacker.id]);
      if (fromHand) {
        cast(b, b.hand("Angel of the Dire Hour"), Color.WHITE, 7);
        resolveAll(b.game);
      } else enter(b, "Angel of the Dire Hour");
      expect(now(b.game, attacker).zone).toBe(fromHand ? Zone.EXILE : Zone.BATTLEFIELD);
      expect(now(b.game, home).zone).toBe(Zone.BATTLEFIELD);
    }
  });
});

describe("a static ability that works from the graveyard (CR 113.6b)", () => {
  it("Anger gives haste from the graveyard, with a Mountain, and not from the battlefield", () => {
    const b = board();
    const bears = b.play("Grizzly Bears");
    const theirs = b.play("Grizzly Bears", 1);
    b.play("Mountain");
    const anger = b.play("Anger");
    expect(has(b, bears, "haste")).toBe(false);
    sacrifice(b.game, anger);
    settle(b.game);
    expect(has(b, bears, "haste")).toBe(true);
    expect(has(b, theirs, "haste")).toBe(false);
    moveObject(b.game, now(b.game, anger), Zone.EXILE);
    expect(has(b, bears, "haste")).toBe(false);
  });
  it("without a Mountain it gives nothing", () => {
    const b = board();
    const bears = b.play("Grizzly Bears");
    b.graveyard("Anger");
    expect(has(b, bears, "haste")).toBe(false);
  });
});

describe('"it" in a question about a cast, in a trigger about another object (F118, CR 400.7d)', () => {
  // The Bauble's own record says {1} was paid for it, or nothing when it was
  // put onto the battlefield; neither has a say.
  for (const paidForBauble of [0, 1]) {
    it(`Vexing Bauble (cost paid: ${paidForBauble}) counters the free spell and not the paid one`, () => {
      const b = board();
      b.play("Vexing Bauble").manaSpent = paidForBauble;
      const free = b.hand("Memnite");
      cast(b, free, Color.GREEN, 0);
      resolveAll(b.game);
      expect(now(b.game, free).zone).toBe(Zone.GRAVEYARD);
      const paid = b.hand("Grizzly Bears");
      cast(b, paid, Color.GREEN, 2);
      resolveAll(b.game);
      expect(now(b.game, paid).zone).toBe(Zone.BATTLEFIELD);
    });
  }
});

describe("a condition over two bonuses at once (F119, CR 611.3a)", () => {
  it("Runes of the Deus: each half follows its own colour", () => {
    const b = board();
    const goblin = b.play("Raging Goblin");
    attach(b.game, b.play("Runes of the Deus"), goblin);
    expect([b.chars(goblin).power, b.chars(goblin).toughness]).toEqual([2, 2]);
    expect(has(b, goblin, "double strike")).toBe(true);
    expect(has(b, goblin, "trample")).toBe(false);
  });
  it("Woodborn Behemoth: on with the eighth land, off without it", () => {
    const b = board();
    const behemoth = b.play("Woodborn Behemoth");
    for (let i = 0; i < 7; i += 1) b.play("Forest");
    expect(b.chars(behemoth).power).toBe(4);
    const eighth = b.play("Forest");
    expect([b.chars(behemoth).power, has(b, behemoth, "trample")]).toEqual([8, true]);
    sacrifice(b.game, eighth);
    expect([b.chars(behemoth).power, has(b, behemoth, "trample")]).toEqual([4, false]);
  });
  it("Street Riot: during your turn only, for your creatures only", () => {
    const b = board();
    b.play("Street Riot");
    const mine = b.play("Grizzly Bears");
    const theirs = b.play("Grizzly Bears", 1);
    expect([b.chars(mine).power, has(b, mine, "trample"), b.chars(theirs).power]).toEqual([3, true, 2]);
    b.game.activePlayer = 1;
    b.game.epoch += 1;
    expect([b.chars(mine).power, has(b, mine, "trample")]).toEqual([2, false]);
  });
});

describe("life totals", () => {
  it("Serra Ascendant grows and shrinks as the life total passes 30 (CR 611.3a, F115)", () => {
    const b = board();
    const ascendant = b.play("Serra Ascendant");
    const me = player(b.game, 0);
    me.life = 20;
    b.play("Mana Confluence");
    expect(b.chars(ascendant).power).toBe(1);
    gainLife(b.game, 0, 10);
    expect(b.chars(ascendant).power).toBe(6);
    expect(has(b, ascendant, "flying")).toBe(true);
    // Paying life is losing life (CR 119.4).
    const tapForMana = legalActions(b.game, 0).find((a) => a.source === b.game.battlefield.find((id) => b.chars(b.game.objects.get(id)!).name === "Mana Confluence"));
    expect(tapForMana, "Mana Confluence").toBeDefined();
    perform(b.game, 0, tapForMana!);
    expect(me.life).toBe(29);
    expect(b.chars(ascendant).power).toBe(1);
    gainLife(b.game, 0, 1);
    expect(b.chars(ascendant).power).toBe(6);
    loseLife(b.game, 0, 1);
    expect(b.chars(ascendant).power).toBe(1);
  });

  it("life paid is life lost: Vilis draws for it (CR 119.4, F116)", () => {
    const b = board();
    b.play("Vilis, Broker of Blood");
    const land = b.play("Mana Confluence");
    moveObject(b.game, b.hand("Grizzly Bears"), Zone.LIBRARY);
    const before = player(b.game, 0).hand.length;
    const tapForMana = legalActions(b.game, 0).find((a) => a.source === land.id);
    expect(tapForMana, "Mana Confluence").toBeDefined();
    perform(b.game, 0, tapForMana!);
    resolveAll(b.game);
    expect(player(b.game, 0).life).toBe(39);
    expect(player(b.game, 0).hand.length).toBe(before + 1);
  });
});

// Playing cards from somewhere other than the hand, on real cards (CR 305.1,
// 601.3), and the static abilities the turn and the land drop ask about:
// Exploration, Necropotence, Omniscience. The cards' IR is in
// play_permissions_cards.json, exported by mtgfish.ir.store.card_document.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { CardDocument } from "../../src/ir";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { event, EventKind } from "../../src/kernel/events";
import { createObject, player, type Game } from "../../src/kernel/game";
import type { GameObject } from "../../src/kernel/gameobject";
import { attach } from "../../src/rules/cr100_game_concepts/actions";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { action, ActionKind, PassingAgent, perform, settle, type Action } from "../../src/rules/cr100_game_concepts/priority";
import { allowed, Act } from "../../src/rules/cr500_turn_structure/restrictions";
import { DEFAULT_TURN_OPTIONS, takeTurn } from "../../src/rules/cr500_turn_structure/turn";
import { expireAsEndStepBegins, expireAtCleanup, expireAtStartOfTurn } from "../../src/rules/cr600_spells_and_abilities/durations";
import { computeTotalCost } from "../../src/rules/cr600_spells_and_abilities/total_cost";
import { finalMana } from "../../src/rules/cr100_game_concepts/costs";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { costText } from "../../src/rules/mana/cost";
import { FREE_CAST } from "../../src/rules/play_permissions";
import { transform } from "../../src/rules/cr700_additional_rules/faces";
import { emit } from "../../src/rules/emit";
import { moveObject } from "../../src/rules/zones";
import { setAgent } from "./agent_util";
import DOCS from "./play_permissions_cards.json";
import { addRealDocuments, RealBoard, realCard } from "./real_cards";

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
/** A card in a zone; the library's first card is its top. */
function put(b: RealBoard, name: string, zone: Zone, owner = 0): GameObject {
  const obj = createObject(b.game, realCard(name), owner, zone);
  b.game.epoch += 1;
  return obj;
}
const mana = (b: RealBoard, colour: Color, amount: number, who = 0): void => addMana(player(b.game, who).manaPool, manaKind(colour), amount);
const plays = (b: RealBoard, obj: GameObject, who = 0): Action[] => legalActions(b.game, who).filter((a) => a.source === obj.id && a.kind === ActionKind.PLAY_LAND);
const casts = (b: RealBoard, obj: GameObject, who = 0): Action[] => legalActions(b.game, who).filter((a) => a.source === obj.id && a.kind === ActionKind.CAST_SPELL);
function castNow(b: RealBoard, obj: GameObject, who = 0): void {
  const [act] = casts(b, obj, who);
  expect(act, "castable").toBeDefined();
  expect(perform(b.game, who, act!)).toBe(true);
}
const inZone = (b: RealBoard, name: string, zone: Zone): GameObject[] =>
  [...b.game.objects.values()].filter((o) => o.zone === zone && !o.supersededBy && b.chars(o).name === name);

describe("a spell from among cards exiled with this", () => {
  it("Idol of Endurance: one creature spell, free, and no second one", () => {
    const b = board();
    const idol = b.play("Idol of Endurance");
    const kept = [put(b, "Grizzly Bears", Zone.GRAVEYARD), put(b, "Grizzly Bears", Zone.GRAVEYARD)];
    emit(b.game, event(EventKind.ENTERS_BATTLEFIELD, { objectId: idol.id, player: 0 }));
    resolveAll(b.game);
    expect(inZone(b, "Grizzly Bears", Zone.EXILE)).toHaveLength(kept.length);
    const inExile = inZone(b, "Grizzly Bears", Zone.EXILE);
    expect(casts(b, inExile[0]!)).toEqual([]);
    mana(b, Color.WHITE, 2);
    const [use] = legalActions(b.game, 0).filter((a) => a.source === idol.id && a.kind === ActionKind.ACTIVATE_ABILITY);
    expect(perform(b.game, 0, use!)).toBe(true);
    resolveAll(b.game);
    castNow(b, inExile[0]!);
    resolveAll(b.game);
    expect(inZone(b, "Grizzly Bears", Zone.BATTLEFIELD)).toHaveLength(1);
    expect(casts(b, inExile[1]!)).toEqual([]); // "a creature spell"
  });
  it("Nivix, Aerie of the Firemind: later, until your next turn, and only an instant or sorcery", () => {
    for (const [name, may] of [["Lightning Bolt", 1], ["Grizzly Bears", 0]] as const) {
      const b = board();
      const nivix = b.play("Nivix, Aerie of the Firemind");
      moveObject(b.game, put(b, name, Zone.GRAVEYARD), Zone.LIBRARY, { toTop: true });
      mana(b, Color.BLUE, 3);
      mana(b, Color.RED, 1);
      const [use] = legalActions(b.game, 0).filter((a) => a.source === nivix.id && a.kind === ActionKind.ACTIVATE_ABILITY);
      expect(perform(b.game, 0, use!)).toBe(true);
      resolveAll(b.game);
      const [card] = inZone(b, name, Zone.EXILE);
      expect(card).toBeDefined(); // still there: nothing is cast as the ability resolves
      mana(b, Color.RED, 1);
      mana(b, Color.GREEN, 1);
      mana(b, Color.WHITE, 1);
      expect(casts(b, card!).length > 0).toBe(may === 1);
    }
  });
});

describe("lands from elsewhere (CR 305.1)", () => {
  it("Crucible of Worlds: from your graveyard, as your land for the turn", () => {
    const b = board();
    const forest = put(b, "Forest", Zone.GRAVEYARD);
    const theirs = put(b, "Forest", Zone.GRAVEYARD, 1);
    expect(plays(b, forest)).toEqual([]);
    b.play("Crucible of Worlds");
    expect(plays(b, theirs)).toEqual([]);
    const [act] = plays(b, forest);
    expect(perform(b.game, 0, act!)).toBe(true);
    expect(inZone(b, "Forest", Zone.BATTLEFIELD)).toHaveLength(1);
    expect(player(b.game, 0).landsPlayed).toBe(1);
    const second = put(b, "Forest", Zone.GRAVEYARD);
    expect(plays(b, second)).toEqual([]); // CR 305.2: one each turn
  });
  it("a modal double-faced card's land face counts, its spell face doesn't (CR 712.11c, 712.12)", () => {
    const b = board();
    b.play("Crucible of Worlds");
    mana(b, Color.WHITE, 5);
    const card = put(b, "Sejiri Shelter // Sejiri Glacier", Zone.GRAVEYARD);
    b.play("Grizzly Bears");
    expect(plays(b, card).map((a) => a.faceIndex)).toEqual([1]);
    expect(casts(b, card)).toEqual([]);
  });
  it("Courser of Kruphix: only the top card of your library, and only a land", () => {
    const b = board();
    b.play("Courser of Kruphix");
    const top = put(b, "Forest", Zone.LIBRARY);
    const under = put(b, "Forest", Zone.LIBRARY);
    const [first] = player(b.game, 0).library;
    expect([top.id, under.id]).toContain(first);
    const topCard = b.game.objects.get(first!)!;
    const other = topCard === top ? under : top;
    expect(plays(b, topCard)).toHaveLength(1);
    expect(plays(b, other)).toEqual([]);
  });
});

describe("how many lands (CR 305.2)", () => {
  it("Exploration allows a second, Azusa a third and fourth", () => {
    const b = board();
    const p = player(b.game, 0);
    p.landsPlayed = 1;
    const land = b.hand("Forest");
    expect(plays(b, land)).toEqual([]);
    b.play("Exploration");
    expect(plays(b, land)).toHaveLength(1);
    p.landsPlayed = 2;
    expect(plays(b, land)).toEqual([]);
    b.play("Azusa, Lost but Seeking");
    p.landsPlayed = 3;
    expect(plays(b, land)).toHaveLength(1);
    p.landsPlayed = 4;
    expect(plays(b, land)).toEqual([]);
  });
  it("an opponent's Exploration does nothing for you", () => {
    const b = board();
    b.play("Exploration", 1);
    player(b.game, 0).landsPlayed = 1;
    expect(plays(b, b.hand("Forest"))).toEqual([]);
  });
});

describe("spells from elsewhere (CR 601.3)", () => {
  it("Future Sight: the top card, land or spell, paying for it", () => {
    const b = board();
    const bears = put(b, "Grizzly Bears", Zone.LIBRARY);
    mana(b, Color.GREEN, 2);
    expect(casts(b, bears)).toEqual([]);
    b.play("Future Sight");
    castNow(b, bears);
    resolveAll(b.game);
    expect(inZone(b, "Grizzly Bears", Zone.BATTLEFIELD)).toHaveLength(1);
  });
  it("Mystic Forge: artifact or colourless spells only", () => {
    const b = board();
    b.play("Mystic Forge");
    mana(b, Color.GREEN, 2);
    const thopter = put(b, "Ornithopter", Zone.LIBRARY);
    expect(casts(b, thopter)).toHaveLength(1);
    moveObject(b.game, thopter, Zone.HAND);
    const bears = put(b, "Grizzly Bears", Zone.LIBRARY);
    expect(casts(b, bears)).toEqual([]);
  });
  it("Gravecrawler works from your graveyard while you control a Zombie", () => {
    const b = board();
    mana(b, Color.BLACK, 1);
    const crawler = put(b, "Gravecrawler", Zone.GRAVEYARD);
    expect(casts(b, crawler)).toEqual([]);
    b.play("Diregraf Ghoul");
    expect(casts(b, crawler)).toHaveLength(1);
  });
  it("Squee, the Immortal: from your graveyard or from exile", () => {
    const b = board();
    mana(b, Color.RED, 3);
    expect(casts(b, put(b, "Squee, the Immortal", Zone.GRAVEYARD))).toHaveLength(1);
    expect(casts(b, put(b, "Squee, the Immortal", Zone.EXILE))).toHaveLength(1);
  });
  it("Hades, Sorcerer of Eld: only during your turn", () => {
    const b = board();
    transform(b.game, b.play("Emet-Selch, Unsundered // Hades, Sorcerer of Eld"));
    mana(b, Color.RED, 1);
    const bolt = put(b, "Lightning Bolt", Zone.GRAVEYARD);
    expect(casts(b, bolt)).toHaveLength(1);
    b.game.activePlayer = 1;
    b.game.epoch += 1;
    expect(casts(b, bolt)).toEqual([]);
  });
  it("Karador: one creature spell each turn, counted for Karador", () => {
    const b = board();
    b.play("Karador, Ghost Chieftain");
    mana(b, Color.GREEN, 6);
    const first = put(b, "Grizzly Bears", Zone.GRAVEYARD);
    const second = put(b, "Grizzly Bears", Zone.GRAVEYARD);
    expect(casts(b, second)).toHaveLength(1);
    castNow(b, first);
    resolveAll(b.game);
    expect(casts(b, second)).toEqual([]);
    b.game.turnHistory.clear(); // the next turn
    expect(casts(b, second)).toHaveLength(1);
  });
  it("evoke may be paid for a spell cast from the graveyard (CR 118.9)", () => {
    const b = board();
    b.play("Karador, Ghost Chieftain");
    mana(b, Color.BLUE, 3);
    const drifter = put(b, "Mulldrifter", Zone.GRAVEYARD);
    expect(casts(b, drifter).map((a) => a.alternativeCost)).toEqual([0]);
  });
});

describe("for a stated time (CR 611.2a)", () => {
  it("Act on Impulse: the three exiled cards, this turn", () => {
    const b = board();
    for (const name of ["Grizzly Bears", "Forest", "Lightning Bolt", "Hill Giant"]) put(b, name, Zone.LIBRARY);
    const top = player(b.game, 0).library.slice(0, 3);
    const names = top.map((id) => b.chars(b.game.objects.get(id)!).name);
    mana(b, Color.RED, 3);
    castNow(b, b.hand("Act on Impulse"));
    resolveAll(b.game);
    const exiled = names.map((n) => inZone(b, n, Zone.EXILE)[0]!);
    expect(exiled.every((o) => o !== undefined)).toBe(true);
    mana(b, Color.RED, 4);
    mana(b, Color.GREEN, 4);
    const offered = (): number => exiled.filter((o) => plays(b, o).length + casts(b, o).length > 0).length;
    expect(offered()).toBe(3);
    expireAtCleanup(b.game);
    expect(offered()).toBe(0);
  });
  it("Light Up the Stage: until the end of your next turn, and a card cast is a new object", () => {
    const b = board();
    put(b, "Grizzly Bears", Zone.LIBRARY);
    put(b, "Grizzly Bears", Zone.LIBRARY);
    mana(b, Color.RED, 3);
    castNow(b, b.hand("Light Up the Stage"));
    resolveAll(b.game);
    const [one, two] = inZone(b, "Grizzly Bears", Zone.EXILE);
    expireAtCleanup(b.game);
    b.game.turn = 4;
    b.game.activePlayer = 1;
    expireAtStartOfTurn(b.game);
    expireAtCleanup(b.game);
    b.game.turn = 5;
    b.game.activePlayer = 0;
    expireAtStartOfTurn(b.game);
    mana(b, Color.GREEN, 4);
    expect(casts(b, one!)).toHaveLength(1);
    castNow(b, one!);
    resolveAll(b.game);
    const bears = inZone(b, "Grizzly Bears", Zone.BATTLEFIELD)[0]!;
    const again = moveObject(b.game, bears, Zone.EXILE);
    expect(casts(b, again)).toEqual([]); // CR 400.7
    expireAtCleanup(b.game);
    expect(casts(b, two!)).toEqual([]);
  });
  it("Haste Magic: until your next end step", () => {
    const b = board();
    put(b, "Grizzly Bears", Zone.LIBRARY);
    const target = b.play("Hill Giant");
    mana(b, Color.RED, 2);
    castNow(b, b.hand("Haste Magic"));
    expect(target).toBeDefined();
    resolveAll(b.game);
    const [bears] = inZone(b, "Grizzly Bears", Zone.EXILE);
    mana(b, Color.GREEN, 2);
    expect(casts(b, bears!)).toHaveLength(1);
    expireAsEndStepBegins(b.game);
    expect(casts(b, bears!)).toEqual([]);
  });
  it("Yawgmoth's Will: lands and spells from your graveyard this turn", () => {
    const b = board();
    const forest = put(b, "Forest", Zone.GRAVEYARD);
    const bolt = put(b, "Lightning Bolt", Zone.GRAVEYARD);
    mana(b, Color.BLACK, 3);
    castNow(b, b.hand("Yawgmoth's Will"));
    resolveAll(b.game);
    mana(b, Color.RED, 1);
    expect(plays(b, forest)).toHaveLength(1);
    expect(casts(b, bolt)).toHaveLength(1);
    expireAtCleanup(b.game);
    expect(plays(b, forest)).toEqual([]);
  });
  it("Hostage Taker: the exiled card, with mana of any type, for as long as it's exiled", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 1);
    setAgent(b.game, 0, {});
    moveObject(b.game, b.hand("Hostage Taker"), Zone.BATTLEFIELD);
    resolveAll(b.game);
    expect(bears.supersededBy).not.toBe(0);
    const [card] = inZone(b, "Grizzly Bears", Zone.EXILE);
    expect(card!.owner).toBe(1);
    expect(casts(b, card!)).toEqual([]); // no mana yet
    mana(b, Color.BLUE, 2);
    expireAtCleanup(b.game);
    expect(casts(b, card!)).toHaveLength(1);
    expect(casts(b, card!, 1)).toEqual([]); // the permission is yours, not its owner's
    castNow(b, card!);
    resolveAll(b.game);
    const [mine] = inZone(b, "Grizzly Bears", Zone.BATTLEFIELD);
    expect([mine!.controller, mine!.owner]).toEqual([0, 1]);
  });
  it("Borne Upon a Wind: spells as though they had flash, this turn", () => {
    const b = board();
    mana(b, Color.BLUE, 2);
    castNow(b, b.hand("Borne Upon a Wind"));
    resolveAll(b.game);
    const bears = b.hand("Grizzly Bears");
    mana(b, Color.GREEN, 2);
    b.game.activePlayer = 1;
    b.game.epoch += 1;
    expect(casts(b, bears)).toHaveLength(1);
    expireAtCleanup(b.game);
    expect(casts(b, bears)).toEqual([]);
  });
});

describe("a spell cast this way", () => {
  it("Kess: once each of your turns, and it's exiled instead of going to the graveyard", () => {
    const b = board();
    b.play("Kess, Dissident Mage");
    for (let i = 0; i < 6; i += 1) put(b, "Forest", Zone.LIBRARY);
    mana(b, Color.BLUE, 6);
    const one = put(b, "Divination", Zone.GRAVEYARD);
    const two = put(b, "Divination", Zone.GRAVEYARD);
    castNow(b, one);
    resolveAll(b.game);
    expect(inZone(b, "Divination", Zone.EXILE)).toHaveLength(1);
    expect(casts(b, two)).toEqual([]);
    // Cast from the hand it goes to the graveyard as usual.
    castNow(b, b.hand("Divination"));
    resolveAll(b.game);
    expect(inZone(b, "Divination", Zone.GRAVEYARD)).toHaveLength(2);
  });
  it("a rewound cast puts the card back where it was, still playable (CR 733.1)", () => {
    const b = board();
    b.play("Future Sight");
    const bears = put(b, "Grizzly Bears", Zone.LIBRARY);
    put(b, "Forest", Zone.LIBRARY);
    const top = (): string => b.chars(b.game.objects.get(player(b.game, 0).library[0]!)!).name;
    while (top() !== "Grizzly Bears") player(b.game, 0).library.push(player(b.game, 0).library.shift()!);
    expect(perform(b.game, 0, { ...action(ActionKind.CAST_SPELL), source: bears.id })).toBe(false); // no mana
    expect(top()).toBe("Grizzly Bears");
    mana(b, Color.GREEN, 2);
    expect(casts(b, b.game.objects.get(player(b.game, 0).library[0]!)!)).toHaveLength(1);
  });
});

describe("without paying (CR 118.9)", () => {
  it("Omniscience: from your hand, free or for its cost", () => {
    const b = board();
    b.play("Omniscience");
    const giant = b.hand("Hill Giant");
    expect(casts(b, giant).map((a) => a.alternativeCost)).toEqual([FREE_CAST]);
    castNow(b, giant);
    resolveAll(b.game);
    expect(inZone(b, "Hill Giant", Zone.BATTLEFIELD)[0]!.manaSpent).toBe(0);
    mana(b, Color.RED, 4);
    expect(casts(b, b.hand("Hill Giant")).map((a) => a.alternativeCost)).toEqual([-1, FREE_CAST]);
    expect(casts(b, put(b, "Hill Giant", Zone.GRAVEYARD))).toEqual([]);
  });
  it("One with the Multiverse: one free spell each of your turns, from hand or library", () => {
    const b = board();
    b.play("One with the Multiverse");
    const giant = b.hand("Hill Giant");
    const top = put(b, "Grizzly Bears", Zone.LIBRARY);
    expect(casts(b, top).map((a) => a.alternativeCost)).toEqual([FREE_CAST]);
    castNow(b, giant);
    resolveAll(b.game);
    expect(casts(b, top)).toEqual([]);
    mana(b, Color.GREEN, 2);
    expect(casts(b, top).map((a) => a.alternativeCost)).toEqual([-1]); // still castable for its cost
  });
});

describe("what other static abilities say outside the layers", () => {
  it("Necropotence: its controller's draw step is skipped (CR 614.10), nobody else's", () => {
    for (const [controller, drawn] of [[0, 0], [1, 1]] as const) {
      const b = board();
      for (let i = 0; i < 5; i += 1) put(b, "Hill Giant", Zone.LIBRARY);
      b.play("Necropotence", controller);
      takeTurn(b.game, { ...DEFAULT_TURN_OPTIONS });
      expect(player(b.game, 0).hand).toHaveLength(drawn);
    }
  });
  it("Gibbering Descent: the upkeep step only while your hand is empty", () => {
    for (const cards of [0, 1]) {
      const b = board();
      for (let i = 0; i < 5; i += 1) put(b, "Hill Giant", Zone.LIBRARY);
      b.play("Gibbering Descent");
      if (cards > 0) b.hand("Forest");
      const before = player(b.game, 0).life;
      takeTurn(b.game, { ...DEFAULT_TURN_OPTIONS });
      expect(player(b.game, 0).life).toBe(before - cards); // its trigger is at the beginning of the upkeep
    }
  });
  it("Whispersilk Cloak: can't be blocked and has shroud", () => {
    const b = board();
    const bears = b.play("Grizzly Bears");
    const cloak = b.play("Whispersilk Cloak");
    expect(allowed(b.game, Act.BE_BLOCKED, { obj: bears })).toBe(true);
    attach(b.game, cloak, bears);
    b.game.epoch += 1;
    expect(allowed(b.game, Act.BE_BLOCKED, { obj: bears })).toBe(false);
  });
  it("F122: Avatar of Will costs {6} less only while an opponent's hand is empty", () => {
    const b = board();
    const avatar = b.hand("Avatar of Will");
    const cost = (): string => costText(finalMana(computeTotalCost(b.game, avatar, 0, { kind: ActionKind.CAST_SPELL, source: avatar.id, alternativeCost: -1, additionalCosts: [], targets: [], xValue: 0, faceIndex: 0, modeChoices: [], abilityIndex: -1 })));
    const theirs = b.hand("Forest", 1);
    expect(cost()).toBe("{6}{U}{U}");
    moveObject(b.game, theirs, Zone.GRAVEYARD);
    expect(cost()).toBe("{U}{U}");
  });
});

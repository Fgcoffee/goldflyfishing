// List A cast triggers on real cards. "Whenever you cast a spell that targets
// this creature / a creature you control / a creature" (heroic, CR 207.2c):
// the trigger event is the casting (CR 603.2, 601.2i); the targets it looks
// at are the ones chosen while the spell was cast (CR 601.2c, 115.1).
import { faceAbilities, type CardDocument } from "../../src/ir";
import { attach } from "../../src/rules/cr100_game_concepts/actions";
import { hasKeyword } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Color, Phase, Step, Zone } from "../../src/kernel/enums";
import { createObject, player, zoneList, type Game } from "../../src/kernel/game";
import { addCounters, counterCount, ObjectKind, type GameObject } from "../../src/kernel/gameobject";
import { playerTarget, type PlayerId } from "../../src/kernel/ids";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { legalActions } from "../../src/rules/legality";
import { moveObject } from "../../src/rules/zones";
import { playLand } from "../../src/rules/cr600_spells_and_abilities/casting";
import { matches } from "../../src/rules/match/matching";
import type { ObjectFilter } from "../../src/ir/types";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { declareAttackers } from "../../src/rules/cr500_turn_structure/combat";
import { ExtraBoard, extraCard } from "./extra_cards";

function board(active: PlayerId = 0): ExtraBoard {
  const b = new ExtraBoard();
  b.game.activePlayer = active;
  b.game.priorityPlayer = active;
  b.game.phase = Phase.PRECOMBAT_MAIN;
  b.game.step = Step.MAIN;
  b.game.agents.set(0, new PassingAgent());
  b.game.agents.set(1, new PassingAgent());
  for (let i = 0; i < 5; i++) {
    createObject(b.game, extraCard("Grizzly Bears"), 0, Zone.LIBRARY);
    createObject(b.game, extraCard("Grizzly Bears"), 1, Zone.LIBRARY);
  }
  return b;
}

/** Cast it with these targets (one group); how many triggered abilities went on the stack above it. */
function cast(b: ExtraBoard, who: PlayerId, name: string, color: Color, generic: number, targets: number[]): number {
  const card = b.hand(name, who);
  addMana(player(b.game, who).manaPool, manaKind(color), 1);
  if (generic) addMana(player(b.game, who).manaPool, manaKind(Color.NONE), generic);
  const act = legalActions(b.game, who).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(act).toBeDefined();
  expect(perform(b.game, who, { ...act!, targets: [targets] })).toBe(true);
  const before = b.game.stack.length;
  settle(b.game);
  return b.game.stack.length - before;
}
function resolveAll(b: { game: Game }): void {
  settle(b.game);
  while (b.game.stack.length > 0) {
    resolveTop(b.game);
    settle(b.game);
  }
}
const handSize = (b: ExtraBoard, p: PlayerId): number => zoneList(b.game, Zone.HAND, p).length;
/** Permanents this player controls. */
const life = (b: ExtraBoard, p: PlayerId): number => player(b.game, p).life;
const yours = (b: ExtraBoard, p: PlayerId): number =>
  zoneList(b.game, Zone.BATTLEFIELD).filter((id) => b.game.objects.get(id)?.controller === p).length;
const current = (b: ExtraBoard, o: GameObject): GameObject => {
  let obj = o;
  while (obj.supersededBy && b.game.objects.get(obj.supersededBy)) obj = b.game.objects.get(obj.supersededBy)!;
  return obj;
};

describe("cast a spell that targets this creature: Hero of Iroas", () => {
  it("Giant Growth on Hero of Iroas triggers heroic: a +1/+1 counter", () => {
    const b = board();
    const hero = b.play("Hero of Iroas", 0);
    expect(cast(b, 0, "Giant Growth", Color.GREEN, 0, [hero.id])).toBe(1);
    resolveAll(b);
    expect(counterCount(current(b, hero), "+1/+1")).toBe(1);
  });

  it("Giant Growth on another creature doesn't", () => {
    const b = board();
    const hero = b.play("Hero of Iroas", 0);
    const bears = b.play("Grizzly Bears", 0);
    expect(cast(b, 0, "Giant Growth", Color.GREEN, 0, [bears.id])).toBe(0);
    resolveAll(b);
    expect(counterCount(current(b, hero), "+1/+1")).toBe(0);
  });

  it("an opponent's spell that targets it doesn't: 'you cast'", () => {
    const b = board(1);
    const hero = b.play("Hero of Iroas", 0);
    expect(cast(b, 1, "Shock", Color.RED, 0, [hero.id])).toBe(0);
  });
});

describe("cast a spell that targets a creature you control: Season of Growth", () => {
  it("Giant Growth on your creature draws a card", () => {
    const b = board();
    b.play("Season of Growth", 0);
    const bears = b.play("Grizzly Bears", 0);
    const hand = handSize(b, 0);
    expect(cast(b, 0, "Giant Growth", Color.GREEN, 0, [bears.id])).toBe(1);
    resolveAll(b);
    expect(handSize(b, 0)).toBe(hand + 1);
  });

  it("Shock on an opponent's creature, or on a player, draws nothing", () => {
    const b = board();
    b.play("Season of Growth", 0);
    const theirs = b.play("Grizzly Bears", 1);
    expect(cast(b, 0, "Shock", Color.RED, 0, [theirs.id])).toBe(0);
    resolveAll(b);
    expect(cast(b, 0, "Shock", Color.RED, 0, [playerTarget(1)])).toBe(0);
  });
});

describe("cast an instant or sorcery spell that targets a creature: Informed Inkwright", () => {
  it("Shock on any creature makes an Inkling", () => {
    const b = board();
    b.play("Informed Inkwright", 0);
    const theirs = b.play("Grizzly Bears", 1);
    expect(cast(b, 0, "Shock", Color.RED, 0, [theirs.id])).toBe(1);
    const before = yours(b, 0);
    resolveAll(b);
    expect(yours(b, 0)).toBe(before + 1);
  });

  it("Shock on a player, or Pacifism (an Aura, not an instant or sorcery) on a creature, doesn't", () => {
    const b = board();
    b.play("Informed Inkwright", 0);
    const theirs = b.play("Grizzly Bears", 1);
    expect(cast(b, 0, "Shock", Color.RED, 0, [playerTarget(1)])).toBe(0);
    resolveAll(b);
    expect(cast(b, 0, "Pacifism", Color.WHITE, 1, [theirs.id])).toBe(0);
  });
});

describe("cast an Aura spell that targets a creature an opponent controls: Grakk the Pacifist", () => {
  it("Pacifism on an opponent's creature draws; on your own it doesn't", () => {
    const b = board();
    b.play("Grakk the Pacifist", 0);
    const mine = b.play("Grizzly Bears", 0);
    const theirs = b.play("Grizzly Bears", 1);
    expect(cast(b, 0, "Pacifism", Color.WHITE, 1, [mine.id])).toBe(0);
    resolveAll(b);
    const hand = handSize(b, 0);
    expect(cast(b, 0, "Pacifism", Color.WHITE, 1, [theirs.id])).toBe(1);
    resolveAll(b);
    expect(handSize(b, 0)).toBe(hand + 1);
  });
});

// Where the spell was cast from (CR 601.2a). A card in a hand or graveyard
// is in its owner's (CR 400.3), so "your hand" is the caster's own.
/** Cast Think Twice from this zone for this player; how many triggers went on the stack above it. */
function castThinkTwice(b: ExtraBoard, who: PlayerId, zone: Zone): number {
  const card = createObject(b.game, extraCard("Think Twice"), who, zone);
  b.game.epoch += 1;
  addMana(player(b.game, who).manaPool, manaKind(Color.BLUE), 1);
  addMana(player(b.game, who).manaPool, manaKind(Color.NONE), 2);
  const act = legalActions(b.game, who).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(act, `Think Twice offered from zone ${zone}`).toBeDefined();
  expect(perform(b.game, who, { ...act! })).toBe(true);
  const before = b.game.stack.length;
  settle(b.game);
  return b.game.stack.length - before;
}

describe("cast a spell from anywhere other than your hand: Vega, the Watcher", () => {
  it("from your hand: nothing; flashed back from your graveyard: draws", () => {
    const b = board();
    b.play("Vega, the Watcher", 0);
    expect(castThinkTwice(b, 0, Zone.HAND)).toBe(0);
    resolveAll(b);
    const hand = handSize(b, 0);
    expect(castThinkTwice(b, 0, Zone.GRAVEYARD)).toBe(1);
    resolveAll(b);
    expect(handSize(b, 0)).toBe(hand + 2); // Vega's card and Think Twice's
  });
});

describe("an opponent casts a spell from anywhere other than their hand: Ghostly Pilferer", () => {
  it("their flashback draws you a card; their spell from hand, or yours from a graveyard, doesn't", () => {
    const b = board(1);
    b.play("Ghostly Pilferer", 0);
    expect(castThinkTwice(b, 1, Zone.HAND)).toBe(0);
    resolveAll(b);
    const hand = handSize(b, 0);
    expect(castThinkTwice(b, 1, Zone.GRAVEYARD)).toBe(1);
    resolveAll(b);
    expect(handSize(b, 0)).toBe(hand + 1);
  });

  it("your own flashback doesn't (an opponent casts)", () => {
    const b = board();
    b.play("Ghostly Pilferer", 0);
    expect(castThinkTwice(b, 0, Zone.GRAVEYARD)).toBe(0);
  });
});

describe("cast a spell from your graveyard: Ominous Roost", () => {
  it("flashback makes a Bird; a spell from hand doesn't", () => {
    const b = board();
    b.play("Ominous Roost", 0);
    expect(castThinkTwice(b, 0, Zone.HAND)).toBe(0);
    resolveAll(b);
    const before = yours(b, 0);
    expect(castThinkTwice(b, 0, Zone.GRAVEYARD)).toBe(1);
    resolveAll(b);
    expect(yours(b, 0)).toBe(before + 1);
  });
});

/** Cast a card from hand with one coloured mana and some generic; how many triggers went on the stack above it. */
function castPlain(b: ExtraBoard, who: PlayerId, name: string, colors: Color[], generic: number, targets: number[][] = []): number {
  const card = b.hand(name, who);
  for (const c of colors) addMana(player(b.game, who).manaPool, manaKind(c), 1);
  if (generic) addMana(player(b.game, who).manaPool, manaKind(Color.NONE), generic);
  const act = legalActions(b.game, who).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id);
  expect(act, `${name} offered`).toBeDefined();
  expect(perform(b.game, who, { ...act!, targets })).toBe(true);
  const before = b.game.stack.length;
  settle(b.game);
  return b.game.stack.length - before;
}

describe("a noncreature or Dragon spell: Firespitter Whelp", () => {
  it("Giant Growth (noncreature) and Shivan Dragon (a Dragon) trigger; Grizzly Bears doesn't", () => {
    const b = board();
    b.play("Firespitter Whelp", 0);
    const bears = b.play("Grizzly Bears", 0);
    const before = life(b, 1);
    expect(castPlain(b, 0, "Giant Growth", [Color.GREEN], 0, [[bears.id]])).toBe(1);
    resolveAll(b);
    expect(life(b, 1)).toBe(before - 1);
    expect(castPlain(b, 0, "Grizzly Bears", [Color.GREEN], 1)).toBe(0);
    resolveAll(b);
    expect(castPlain(b, 0, "Shivan Dragon", [Color.RED, Color.RED], 4)).toBe(1);
    resolveAll(b);
    expect(life(b, 1)).toBe(before - 2);
  });
});

describe("a blue, black, or red spell: God-Pharaoh's Faithful", () => {
  it("Shock (red) and Think Twice (blue) gain 1 life each; Giant Growth (green) doesn't", () => {
    const b = board();
    b.play("God-Pharaoh's Faithful", 0);
    const bears = b.play("Grizzly Bears", 0);
    const before = life(b, 0);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(1);
    resolveAll(b);
    expect(castPlain(b, 0, "Giant Growth", [Color.GREEN], 0, [[bears.id]])).toBe(0);
    resolveAll(b);
    expect(castPlain(b, 0, "Think Twice", [Color.BLUE], 1)).toBe(1);
    resolveAll(b);
    expect(life(b, 0)).toBe(before + 2);
  });
});

describe("a spell with {X} in its mana cost: Elementalist's Palette", () => {
  it("Blaze (X) puts two charge counters; Shock doesn't", () => {
    const b = board();
    const palette = b.play("Elementalist's Palette", 0);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
    resolveAll(b);
    const blaze = b.hand("Blaze", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 2);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === blaze.id);
    expect(act).toBeDefined();
    expect(perform(b.game, 0, { ...act!, xValue: 2, targets: [[playerTarget(1)]] })).toBe(true);
    const before = b.game.stack.length;
    settle(b.game);
    expect(b.game.stack.length - before).toBe(1);
    resolveAll(b);
    expect(counterCount(current(b, palette), "charge")).toBe(2);
  });
});

describe("a kicked spell: Vine Gecko", () => {
  it("Burst Lightning kicked puts a +1/+1 counter; unkicked doesn't", () => {
    const b = board();
    const gecko = b.play("Vine Gecko", 0);
    const cast = (kicked: boolean): number => {
      const card = b.hand("Burst Lightning", 0);
      addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
      addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 4);
      const act = legalActions(b.game, 0).find(
        (a) => a.kind === ActionKind.CAST_SPELL && a.source === card.id && a.additionalCosts.length > 0 === kicked,
      );
      expect(act, `kicked ${kicked}`).toBeDefined();
      expect(perform(b.game, 0, { ...act!, targets: [[playerTarget(1)]] })).toBe(true);
      const before = b.game.stack.length;
      settle(b.game);
      return b.game.stack.length - before;
    };
    expect(cast(false)).toBe(0);
    resolveAll(b);
    expect(cast(true)).toBe(1);
    resolveAll(b);
    expect(counterCount(current(b, gecko), "+1/+1")).toBe(1);
    // Kicked is part of the event (CR 603.2), not a written "if" (CR 603.4):
    // the spell gone from the stack before the trigger resolves changes nothing.
    expect(cast(true)).toBe(1);
    const spell = b.game.stack.map((id) => b.game.objects.get(id)!).find((o) => characteristicsOf(b.game, o).name === "Burst Lightning")!;
    moveObject(b.game, spell, Zone.GRAVEYARD);
    resolveAll(b);
    expect(counterCount(current(b, gecko), "+1/+1")).toBe(2);
  });
});

describe("a spell other than your first spell each turn: Arcbound Tracker", () => {
  it("the first Shock doesn't trigger; the second does", () => {
    const b = board();
    const tracker = b.play("Arcbound Tracker", 0);
    addCounters(tracker, "+1/+1", 2); // modular, as it would have entered
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
    resolveAll(b);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(1);
    resolveAll(b);
    expect(counterCount(current(b, tracker), "+1/+1")).toBe(3);
  });
});

describe("cast a black spell or a Swamp you control enters: Staff of the Death Magus", () => {
  it("Duress gains 1 life, a Swamp entering gains 1; Shock and a Mountain don't", () => {
    const b = board();
    b.play("Staff of the Death Magus", 0);
    const before = life(b, 0);
    expect(castPlain(b, 0, "Duress", [Color.BLACK], 0, [[playerTarget(1)]])).toBe(1);
    resolveAll(b);
    expect(life(b, 0)).toBe(before + 1);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
    resolveAll(b);
    moveObject(b.game, createObject(b.game, extraCard("Swamp"), 0, Zone.HAND), Zone.BATTLEFIELD);
    moveObject(b.game, createObject(b.game, extraCard("Mountain"), 0, Zone.HAND), Zone.BATTLEFIELD);
    resolveAll(b);
    expect(life(b, 0)).toBe(before + 2);
  });
});

describe("another spell that has flash: Slitherwisp", () => {
  it("Ambush Viper draws a card and drains 1; Shock doesn't trigger", () => {
    const b = board();
    b.play("Slitherwisp", 0);
    for (let i = 0; i < 3; i++) createObject(b.game, extraCard("Swamp"), 0, Zone.LIBRARY);
    const hand = () => player(b.game, 0).hand.length;
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(0)]])).toBe(0);
    resolveAll(b);
    const cards = hand();
    const theirs = life(b, 1);
    expect(castPlain(b, 0, "Ambush Viper", [Color.GREEN], 1)).toBe(1);
    resolveTop(b.game);
    settle(b.game);
    expect(hand()).toBe(cards + 1);
    expect(life(b, 1)).toBe(theirs - 1);
  });
});

describe("a player casts a spell or a creature attacks: Norin the Wary", () => {
  it("casting Shock exiles Norin", () => {
    const b = board();
    const norin = b.play("Norin the Wary", 0);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(1);
    resolveTop(b.game);
    settle(b.game);
    expect(current(b, norin).zone).toBe(Zone.EXILE);
  });
});

describe("when you cast this spell and whenever this creature attacks: Titans' Vanguard", () => {
  it("triggers from the stack as it is cast, and again from the battlefield as it attacks", () => {
    const b = board();
    const other = b.play("Titans' Vanguard", 0); // devoid: a colorless creature you control
    expect(castPlain(b, 0, "Titans' Vanguard", [Color.RED, Color.GREEN], 3)).toBe(1);
    resolveTop(b.game); // the cast trigger, the spell still below it
    settle(b.game);
    expect(counterCount(current(b, other), "+1/+1")).toBe(1);
    resolveAll(b);
    const cast = zoneList(b.game, Zone.BATTLEFIELD)
      .map((id) => b.game.objects.get(id)!)
      .filter((o) => o.controller === 0 && o.id !== current(b, other).id);
    expect(cast).toHaveLength(1);
    expect(counterCount(cast[0]!, "+1/+1")).toBe(0);

    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    const attacker = current(b, other);
    attacker.summoningSick = false;
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[attacker.id, 1]]) }));
    declareAttackers(b.game);
    settle(b.game);
    resolveAll(b);
    // Only the attacker's own ability: one more counter on each colorless creature.
    expect(counterCount(current(b, other), "+1/+1")).toBe(2);
    expect(counterCount(current(b, cast[0]!), "+1/+1")).toBe(1);
  });
});

describe("a spell that targets only a single creature you control: Leyline of Resonance", () => {
  it("Giant Growth on your Bears is copied: +6/+6", () => {
    const b = board();
    b.play("Leyline of Resonance", 0);
    const bears = b.play("Grizzly Bears", 0);
    expect(cast(b, 0, "Giant Growth", Color.GREEN, 0, [bears.id])).toBe(1);
    resolveAll(b);
    expect(characteristicsOf(b.game, current(b, bears)).power).toBe(8);
  });

  it("Giant Growth on an opponent's Bears, or Shock at a player, isn't", () => {
    const b = board();
    b.play("Leyline of Resonance", 0);
    const theirs = b.play("Grizzly Bears", 1);
    expect(cast(b, 0, "Giant Growth", Color.GREEN, 0, [theirs.id])).toBe(0);
    resolveAll(b);
    expect(characteristicsOf(b.game, current(b, theirs)).power).toBe(5);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
  });
});

describe("targets only (CR 115.9c): the matcher", () => {
  it("one object chosen twice is one; two objects, or a player, aren't", () => {
    const b = board();
    const bears = b.play("Grizzly Bears", 0);
    const other = b.play("Grizzly Bears", 0);
    const spell = createObject(b.game, extraCard("Giant Growth"), 0, Zone.STACK);
    const only = {
      $: "ObjectFilter",
      zones: { $set: [Zone.STACK] },
      targets_only: true,
      targets_matching: { $: "ObjectFilter", types_all: 4, controller: 1 },
    } as unknown as ObjectFilter;
    const ask = (targets: number[][]): boolean => {
      spell.targets = targets;
      return matches(b.game, spell, only, { source: bears.id, controller: 0 });
    };
    expect(ask([[bears.id]])).toBe(true);
    expect(ask([[bears.id], [bears.id]])).toBe(true);
    expect(ask([[bears.id], [other.id]])).toBe(false);
    expect(ask([[bears.id], [playerTarget(1)]])).toBe(false);
    expect(ask([])).toBe(false);
  });
});

describe("a player casts their second spell during their turn: The Council of Four", () => {
  it("the active player's second spell makes you a Knight; the other player's spells that turn don't", () => {
    const b = board(1);
    b.play("The Council of Four", 0);
    const before = yours(b, 0);
    b.game.priorityPlayer = 0;
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
    resolveAll(b);
    b.game.priorityPlayer = 0;
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
    resolveAll(b);
    b.game.priorityPlayer = 1;
    expect(castPlain(b, 1, "Shock", [Color.RED], 0, [[playerTarget(0)]])).toBe(0);
    resolveAll(b);
    b.game.priorityPlayer = 1;
    expect(castPlain(b, 1, "Shock", [Color.RED], 0, [[playerTarget(0)]])).toBe(1);
    resolveAll(b);
    expect(yours(b, 0)).toBe(before + 1);
  });
});

describe("cast a spell while this is attacking: Fire Lord Azula", () => {
  it("not attacking: Shock isn't copied", () => {
    const b = board();
    b.play("Fire Lord Azula", 0);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
  });

  it("attacking: Shock is copied, 4 damage", () => {
    const b = board();
    const azula = b.play("Fire Lord Azula", 0);
    azula.summoningSick = false;
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    b.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[azula.id, 1]]) }));
    declareAttackers(b.game);
    settle(b.game);
    resolveAll(b);
    const theirs = life(b, 1);
    b.game.priorityPlayer = 0;
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(1);
    resolveAll(b);
    expect(life(b, 1)).toBe(theirs - 4);
  });
});

describe("when you cast this spell while you control a creature: Social Snub", () => {
  it("with a creature it triggers; without, it doesn't", () => {
    const b = board();
    b.play("Grizzly Bears", 0);
    expect(castPlain(b, 0, "Social Snub", [Color.WHITE, Color.BLACK], 1)).toBe(1);
    const c = board();
    expect(castPlain(c, 0, "Social Snub", [Color.WHITE, Color.BLACK], 1)).toBe(0);
  });
});

describe("play a land or cast a spell: The Endstone, Pia Nalaar", () => {
  const playFrom = (b: ExtraBoard, zone: Zone): void => {
    const swamp = createObject(b.game, extraCard("Swamp"), 0, zone);
    expect(playLand(b.game, 0, { kind: ActionKind.PLAY_LAND, source: swamp.id, faceIndex: 0 } as never)).toBe(true);
    settle(b.game);
  };

  it("The Endstone: a land played and a spell cast each draw a card", () => {
    const b = board();
    b.play("The Endstone", 0);
    const before = player(b.game, 0).hand.length;
    playFrom(b, Zone.HAND);
    expect(b.game.stack.length).toBe(1);
    resolveAll(b);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(1);
    resolveAll(b);
    expect(player(b.game, 0).hand.length).toBe(before + 2);
  });

  it("Pia Nalaar: only a land played from exile; a land or spell from the hand doesn't", () => {
    const b = board();
    b.play("Pia Nalaar, Consul of Revival", 0);
    playFrom(b, Zone.HAND);
    expect(b.game.stack.length).toBe(0);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
    resolveAll(b);
    player(b.game, 0).landsPlayed = 0;
    playFrom(b, Zone.EXILE);
    expect(b.game.stack.length).toBe(1);
  });
});

describe("an Aura spell that targets a modified permanent you control: Pearl-Ear", () => {
  it("Pacifism on your Bears triggers only once they have a counter (CR 700.9)", () => {
    const b = board();
    b.play("Pearl-Ear, Imperial Advisor", 0);
    const bears = b.play("Grizzly Bears", 0);
    expect(cast(b, 0, "Pacifism", Color.WHITE, 1, [bears.id])).toBe(0);
    resolveAll(b);
    const other = b.play("Grizzly Bears", 0);
    addCounters(other, "+1/+1", 1);
    expect(cast(b, 0, "Pacifism", Color.WHITE, 1, [other.id])).toBe(1);
  });
});

describe("a player casts a spell they don't own: Gonti, Night Minister", () => {
  it("a Shock its caster owns doesn't; one owned by another player does", () => {
    const b = board();
    b.play("Gonti, Night Minister", 0);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
    resolveAll(b);
    const borrowed = b.hand("Shock", 0);
    borrowed.owner = 1;
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === borrowed.id);
    expect(act).toBeDefined();
    expect(perform(b.game, 0, { ...act!, targets: [[playerTarget(1)]] })).toBe(true);
    const before = b.game.stack.length;
    settle(b.game);
    expect(b.game.stack.length - before).toBe(1);
  });
});

describe("your first spell with {X} in its mana cost each turn: Zimone, Infinite Analyst (F132)", () => {
  const castBlaze = (b: ExtraBoard): number => {
    const blaze = b.hand("Blaze", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), 1);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === blaze.id);
    expect(act).toBeDefined();
    expect(perform(b.game, 0, { ...act!, xValue: 1, targets: [[playerTarget(1)]] })).toBe(true);
    const before = b.game.stack.length;
    settle(b.game);
    return b.game.stack.length - before;
  };
  it("a Shock cast first doesn't use up the first; the first Blaze triggers, the second doesn't", () => {
    const b = board();
    const zimone = b.play("Zimone, Infinite Analyst", 0);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
    resolveAll(b);
    expect(castBlaze(b)).toBe(1);
    resolveAll(b);
    expect(counterCount(current(b, zimone), "+1/+1")).toBe(2);
    expect(castBlaze(b)).toBe(0);
  });
});

describe("your first outlaw spell each turn: Discreet Retreat (F132)", () => {
  it("Shock doesn't count; the first Spectral Sailor (a Pirate) triggers, the second doesn't", () => {
    const b = board();
    const retreat = b.play("Discreet Retreat", 0);
    expect(attach(b.game, retreat, b.play("Island", 0))).toBe(true);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
    resolveAll(b);
    expect(castPlain(b, 0, "Spectral Sailor", [Color.BLUE], 0)).toBe(1);
    resolveAll(b);
    expect(castPlain(b, 0, "Spectral Sailor", [Color.BLUE], 0)).toBe(0);
  });
});

describe("an instant spell during your main phase: Dovin's Acuity", () => {
  it("Shock in your main phase triggers; in combat, or in the opponent's main phase, it doesn't (CR 505.1)", () => {
    const b = board();
    b.play("Dovin's Acuity", 0);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(1);
    resolveAll(b);
    b.game.phase = Phase.COMBAT;
    b.game.step = Step.DECLARE_ATTACKERS;
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
    resolveAll(b);
    const theirs = board(1);
    theirs.play("Dovin's Acuity", 0);
    theirs.game.priorityPlayer = 0;
    expect(castPlain(theirs, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
  });
});

describe("the effect's \"it\" is the spell's target (remembers_target): Fabled Hero, Loki, God of Lies", () => {
  it("Giant Growth on Fabled Hero puts the counter on the Hero, not on the spell", () => {
    const b = board();
    const hero = b.play("Fabled Hero", 0);
    expect(cast(b, 0, "Giant Growth", Color.GREEN, 0, [hero.id])).toBe(1);
    resolveAll(b);
    expect(counterCount(current(b, hero), "+1/+1")).toBe(1);
  });

  it("a Hero that left and came back is a new object: no counter (CR 400.7)", () => {
    const b = board();
    const hero = b.play("Fabled Hero", 0);
    expect(cast(b, 0, "Giant Growth", Color.GREEN, 0, [hero.id])).toBe(1);
    const back = moveObject(b.game, moveObject(b.game, hero, Zone.EXILE)!, Zone.BATTLEFIELD)!;
    resolveAll(b);
    expect(counterCount(current(b, back), "+1/+1")).toBe(0);
  });

  it("Loki: Giant Growth on the opponent's Bears gains control of the Bears, untapped and hasty, on your turn", () => {
    const b = board();
    b.play("Loki, God of Lies", 0);
    const bears = b.play("Grizzly Bears", 1);
    bears.tapped = true;
    expect(cast(b, 0, "Giant Growth", Color.GREEN, 0, [bears.id])).toBe(1);
    resolveAll(b);
    const now = current(b, bears);
    expect(now.controller).toBe(0);
    expect(now.tapped).toBe(false);
    expect(hasKeyword(characteristicsOf(b.game, now), "Haste")).toBe(true);
  });

  it("Loki: Shock at a player has no creature target: no trigger", () => {
    const b = board();
    b.play("Loki, God of Lies", 0);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
  });
});

describe("one or more creatures, those creatures: Storm, Windrider", () => {
  it("Hunt the Weak on two Bears gives both flying; the player-targeted Shock doesn't trigger", () => {
    const b = board();
    b.play("Storm, Windrider", 0);
    const mine = b.play("Grizzly Bears", 0);
    const theirs = b.play("Grizzly Bears", 1);
    const other = b.play("Grizzly Bears", 0);
    expect(castPlain(b, 0, "Hunt the Weak", [Color.GREEN], 3, [[mine.id], [theirs.id]])).toBe(1);
    resolveTop(b.game);
    settle(b.game);
    expect(hasKeyword(characteristicsOf(b.game, current(b, mine)), "Flying")).toBe(true);
    expect(hasKeyword(characteristicsOf(b.game, current(b, theirs)), "Flying")).toBe(true);
    expect(hasKeyword(characteristicsOf(b.game, current(b, other)), "Flying")).toBe(false);
    resolveAll(b);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
  });
});

describe("when you cast this spell and when this creature dies: Eldrazi Repurposer (CR 113.6k, 603.10a)", () => {
  const spawns = (b: ExtraBoard): number =>
    zoneList(b.game, Zone.BATTLEFIELD).filter((id) => characteristicsOf(b.game, b.game.objects.get(id)!).typeLine.subtypes.includes("Eldrazi") && b.game.objects.get(id)!.kind === ObjectKind.TOKEN).length;
  it("casting it makes a Spawn, and so does its dying; another spell cast doesn't", () => {
    const b = board();
    expect(castPlain(b, 0, "Eldrazi Repurposer", [Color.GREEN], 2)).toBe(1);
    resolveAll(b);
    expect(spawns(b)).toBe(1);
    const repurposer = zoneList(b.game, Zone.BATTLEFIELD).map((id) => b.game.objects.get(id)!).find((o) => characteristicsOf(b.game, o).name === "Eldrazi Repurposer");
    expect(repurposer).toBeDefined();
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
    resolveAll(b);
    moveObject(b.game, repurposer!, Zone.GRAVEYARD);
    settle(b.game);
    resolveAll(b);
    expect(spawns(b)).toBe(2);
  });
});

describe("a spell with the same name as a card in your / their graveyard: Pyromancer Ascension, Dragonlord Kolaghan (CR 201.2a)", () => {
  it("Pyromancer Ascension: a Shock triggers only once another Shock is in your graveyard", () => {
    const b = board();
    const ascension = b.play("Pyromancer Ascension", 0);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
    resolveAll(b);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(1);
    resolveAll(b);
    expect(counterCount(current(b, ascension), "quest")).toBe(1);
  });

  it("Dragonlord Kolaghan: the opponent's Bears cast with Bears in their graveyard costs them 10 life; one in yours doesn't", () => {
    const b = board(1);
    b.play("Dragonlord Kolaghan", 0);
    createObject(b.game, extraCard("Grizzly Bears"), 0, Zone.GRAVEYARD);
    expect(castPlain(b, 1, "Grizzly Bears", [Color.GREEN], 1)).toBe(0);
    resolveAll(b);
    createObject(b.game, extraCard("Grizzly Bears"), 1, Zone.GRAVEYARD);
    const before = life(b, 1);
    expect(castPlain(b, 1, "Grizzly Bears", [Color.GREEN], 1)).toBe(1);
    resolveAll(b);
    expect(life(b, 1)).toBe(before - 10);
  });
});

describe("a spell that targets you or a creature you control: Reparations, Danitha (CR 115.1)", () => {
  it("Reparations: the opponent's Shock at you or Giant Growth on your Bears triggers; at themselves or on their Bears doesn't", () => {
    const b = board(1);
    b.play("Reparations", 0);
    const mine = b.play("Grizzly Bears", 0);
    const theirs = b.play("Grizzly Bears", 1);
    expect(castPlain(b, 1, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
    resolveAll(b);
    expect(castPlain(b, 1, "Giant Growth", [Color.GREEN], 0, [[theirs.id]])).toBe(0);
    resolveAll(b);
    expect(castPlain(b, 1, "Shock", [Color.RED], 0, [[playerTarget(0)]])).toBe(1);
    resolveAll(b);
    expect(castPlain(b, 1, "Giant Growth", [Color.GREEN], 0, [[mine.id]])).toBe(1);
  });

  it("Danitha, Spear of Agony: Shock at the opponent or Giant Growth on their Bears puts a counter on her; Shock at you doesn't", () => {
    const b = board();
    const danitha = b.play("Danitha, Spear of Agony", 0);
    const theirs = b.play("Grizzly Bears", 1);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(0)]])).toBe(0);
    resolveAll(b);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(1);
    resolveAll(b);
    expect(castPlain(b, 0, "Giant Growth", [Color.GREEN], 0, [[theirs.id]])).toBe(1);
    resolveAll(b);
    expect(counterCount(current(b, danitha), "+1/+1")).toBe(2);
  });

  it("Danitha, Sword of Hope: an Equipment spell or a spell on your creature draws, once each turn", () => {
    const b = board();
    b.play("Danitha, Sword of Hope", 0);
    const mine = b.play("Grizzly Bears", 0);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
    resolveAll(b);
    expect(castPlain(b, 0, "Bonesplitter", [], 1)).toBe(1);
    resolveAll(b);
    expect(castPlain(b, 0, "Giant Growth", [Color.GREEN], 0, [[mine.id]])).toBe(0);
    const fresh = board();
    fresh.play("Danitha, Sword of Hope", 0);
    const bears = fresh.play("Grizzly Bears", 0);
    expect(castPlain(fresh, 0, "Giant Growth", [Color.GREEN], 0, [[bears.id]])).toBe(1);
  });
});

describe("a land enters from anywhere other than your hand or you cast a spell from there: The Lost and the Damned", () => {
  it("a Swamp played from hand and Think Twice from hand don't; a Swamp returned from the graveyard and Think Twice flashed back do", () => {
    const b = board();
    b.play("The Lost and the Damned", 0);
    const fromHand = createObject(b.game, extraCard("Swamp"), 0, Zone.HAND);
    const before = b.game.stack.length;
    expect(playLand(b.game, 0, { kind: ActionKind.PLAY_LAND, source: fromHand.id, faceIndex: 0 } as never)).toBe(true);
    settle(b.game);
    expect(b.game.stack.length - before).toBe(0);
    expect(castThinkTwice(b, 0, Zone.HAND)).toBe(0);
    resolveAll(b);
    const buried = createObject(b.game, extraCard("Swamp"), 0, Zone.GRAVEYARD);
    moveObject(b.game, buried, Zone.BATTLEFIELD);
    const mark = b.game.stack.length;
    settle(b.game);
    expect(b.game.stack.length - mark).toBe(1);
    resolveAll(b);
    expect(castThinkTwice(b, 0, Zone.GRAVEYARD)).toBe(1);
  });
});

describe("a spell with mana value greater than your experience counters: Mizzix of the Izmagnus (CR 122.1, 202.3)", () => {
  // The effect, "you get an experience counter", is player-gets-counters, not built: the
  // ability stays off, so the trigger's spell filter is asked directly.
  it("Shock (1) is greater than no counters, not than one; Think Twice (3) is", () => {
    const b = board();
    const mizzix = b.play("Mizzix of the Izmagnus", 0);
    const docs = import.meta.glob("../fixtures/triggers_a_real/*.json", { eager: true, import: "default" }) as Record<string, CardDocument>;
    const doc = Object.values(docs).find((d) => d.name === "Mizzix of the Izmagnus")!;
    const trigger = faceAbilities(doc.faces[0]!).find((a) => a.trigger != null)!.trigger!;
    const shock = createObject(b.game, extraCard("Shock"), 0, Zone.STACK);
    const thinkTwice = createObject(b.game, extraCard("Think Twice"), 0, Zone.STACK);
    const asks = (o: GameObject): boolean => matches(b.game, o, trigger.subject!, { source: mizzix.id, controller: 0 });
    expect(asks(shock)).toBe(true);
    player(b.game, 0).experience = 1;
    expect(asks(shock)).toBe(false);
    expect(asks(thinkTwice)).toBe(true);
    player(b.game, 0).experience = 3;
    expect(asks(thinkTwice)).toBe(false);
  });
});

describe("an opponent casts a spell with the chosen name: Silverquill Silencer (CR 201.4)", () => {
  it("with Shock named, the opponent's Shock costs them 3 life and draws you a card; their Giant Growth doesn't", () => {
    const b = board(1);
    const silencer = b.play("Silverquill Silencer", 0);
    silencer.chosenName = "Shock";
    const theirs = b.play("Grizzly Bears", 1);
    expect(castPlain(b, 1, "Giant Growth", [Color.GREEN], 0, [[theirs.id]])).toBe(0);
    resolveAll(b);
    const life1 = life(b, 1);
    const hand0 = player(b.game, 0).hand.length;
    expect(castPlain(b, 1, "Shock", [Color.RED], 0, [[playerTarget(0)]])).toBe(1);
    resolveAll(b);
    expect(life(b, 1)).toBe(life1 - 3);
    expect(player(b.game, 0).hand.length).toBe(hand0 + 1);
  });
});

describe("a creature spell that doesn't share a creature type with a creature you control or a creature card in your graveyard: Volo, Guide to Monsters (CR 205.3m)", () => {
  it("Grizzly Bears is copied; a second Bears, an Elf with an Elf in the graveyard, and a Human (Volo is one) aren't", () => {
    const b = board();
    b.play("Volo, Guide to Monsters", 0);
    expect(castPlain(b, 0, "Grizzly Bears", [Color.GREEN], 1)).toBe(1);
    resolveAll(b);
    const bears = () => b.game.battlefield.filter((id) => characteristicsOf(b.game, b.game.objects.get(id)!).name === "Grizzly Bears").length;
    expect(bears()).toBe(2);
    expect(castPlain(b, 0, "Grizzly Bears", [Color.GREEN], 1)).toBe(0);
    resolveAll(b);
    moveObject(b.game, b.play("Llanowar Elves", 0), Zone.GRAVEYARD);
    expect(castPlain(b, 0, "Llanowar Elves", [Color.GREEN], 0)).toBe(0);
    resolveAll(b);
    expect(castPlain(b, 0, "Elite Vanguard", [Color.WHITE], 0)).toBe(0);
  });

  it("a changeling spell shares Volo's types; Shock, with no creature type, shares none (CR 702.73a)", () => {
    const b = board();
    const volo = b.play("Volo, Guide to Monsters", 0);
    const docs = import.meta.glob("../fixtures/triggers_a_real/*.json", { eager: true, import: "default" }) as Record<string, CardDocument>;
    const doc = Object.values(docs).find((d) => d.name === "Volo, Guide to Monsters")!;
    const trigger = faceAbilities(doc.faces[0]!).find((a) => a.trigger != null)!.trigger!;
    const asks = (name: string): boolean => matches(b.game, createObject(b.game, extraCard(name), 0, Zone.STACK), { ...trigger.subject!, types_all: 0 } as ObjectFilter, { source: volo.id, controller: 0 });
    expect(asks("Universal Automaton")).toBe(false);
    expect(asks("Shock")).toBe(true);
    expect(asks("Grizzly Bears")).toBe(true);
  });
});

describe("the effect's X is the spell's X (CR 107.3e)", () => {
  const castBlazeFor = (b: ExtraBoard, x: number): number => {
    const blaze = b.hand("Blaze", 0);
    addMana(player(b.game, 0).manaPool, manaKind(Color.RED), 1);
    addMana(player(b.game, 0).manaPool, manaKind(Color.NONE), x);
    const act = legalActions(b.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === blaze.id);
    expect(act).toBeDefined();
    expect(perform(b.game, 0, { ...act!, xValue: x, targets: [[playerTarget(1)]] })).toBe(true);
    const before = b.game.stack.length;
    settle(b.game);
    return b.game.stack.length - before;
  };
  it("Zaxara: Blaze with X = 3 makes a 0/0 Hydra with three +1/+1 counters; Shock triggers nothing", () => {
    const b = board();
    const zaxara = b.play("Zaxara, the Exemplary", 0);
    expect(castPlain(b, 0, "Shock", [Color.RED], 0, [[playerTarget(1)]])).toBe(0);
    resolveAll(b);
    expect(castBlazeFor(b, 3)).toBe(1);
    resolveAll(b);
    const hydras = b.game.battlefield.map((id) => b.game.objects.get(id)!).filter((o) => characteristicsOf(b.game, o).name === "Hydra Token");
    expect(hydras.length).toBe(1);
    expect(counterCount(hydras[0]!, "+1/+1")).toBe(3);
    expect(current(b, zaxara).xValue).toBe(0);
  });
  it("Nev: the first Blaze each turn, X = 2, puts two counters on Nev", () => {
    const b = board();
    const nev = b.play("Nev, the Practical Dean", 0);
    expect(castBlazeFor(b, 2)).toBe(1);
    resolveAll(b);
    expect(counterCount(current(b, nev), "+1/+1")).toBe(2);
    expect(castBlazeFor(b, 2)).toBe(0);
  });
});

describe("a Doctor spell or creature spell with doctor's companion: Rose Noble", () => {
  it("Donna Noble (a companion) and The Tenth Doctor (a Doctor) each draw a card; Grizzly Bears doesn't", () => {
    const b = board();
    b.play("Rose Noble", 0);
    const hand = () => player(b.game, 0).hand.length;
    let before = hand();
    expect(castPlain(b, 0, "Donna Noble", [Color.RED], 3)).toBe(1);
    resolveAll(b);
    expect(hand()).toBe(before + 1);
    before = hand();
    expect(castPlain(b, 0, "The Tenth Doctor", [Color.BLUE, Color.RED], 3)).toBe(1);
    resolveAll(b);
    expect(hand()).toBe(before + 1);
    expect(castPlain(b, 0, "Grizzly Bears", [Color.GREEN], 1)).toBe(0);
  });
});

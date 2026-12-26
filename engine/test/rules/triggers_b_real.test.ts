// List B triggers, read whole, on real cards.
// Group 1 (CR 509.3b, 509.3d): "blocks a creature" fires once for each
// attacking creature it blocks; "blocks or becomes blocked by a creature"
// once for each creature on the other side; "that creature" is that other
// creature (the BLOCKS_CREATURE / BECOMES_BLOCKED_BY event's source).
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import { Phase, Step, Zone } from "../../src/kernel/enums";
import { event, EventKind } from "../../src/kernel/events";
import { createObject, player } from "../../src/kernel/game";
import { counterCount, type GameObject } from "../../src/kernel/gameobject";
import type { ObjectId, PlayerId } from "../../src/kernel/ids";
import { destroy } from "../../src/rules/cr100_game_concepts/actions";
import { emit } from "../../src/rules/emit";
import { PassingAgent, settle } from "../../src/rules/cr100_game_concepts/priority";
import { declareAttackers, declareBlockers, type Defender } from "../../src/rules/cr500_turn_structure/combat";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { announceTargets } from "../../src/rules/cr600_spells_and_abilities/targeting";
import { EXTRA_ABILITIES, ExtraBoard, extraCard, extraDocument } from "./extra_cards";

/** Player 0 declares `attackers` (each at player 1 unless told); the attack triggers resolve; returns how many. */
function attack(b: ExtraBoard, attackers: (GameObject | [GameObject, Defender])[]): number {
  const g = b.game;
  g.activePlayer = 0;
  g.phase = Phase.COMBAT;
  g.step = Step.DECLARE_ATTACKERS;
  const pairs = attackers.map((a): [ObjectId, Defender] => (Array.isArray(a) ? [a[0].id, a[1]] : [a.id, 1 as PlayerId]));
  // A fresh combat each time: last attack's creatures are untapped again.
  for (const [id] of pairs) g.objects.get(id)!.tapped = false;
  g.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map(pairs) }));
  declareAttackers(g);
  settle(g);
  let resolved = 0;
  while (g.stack.length > 0) {
    resolveTop(g);
    settle(g);
    resolved += 1;
  }
  return resolved;
}

/** Player 0 attacks player 1 with `attackers`; player 1 blocks as told; the block triggers resolve. */
function combat(b: ExtraBoard, attackers: GameObject[], blocks: [GameObject, GameObject[]][]): number {
  const g = b.game;
  g.agents.set(1, Object.assign(new PassingAgent(), { declareBlockers: () => new Map(blocks.map(([x, ys]) => [x.id, ys.map((y) => y.id)])) }));
  attack(b, attackers);
  g.step = Step.DECLARE_BLOCKERS;
  declareBlockers(g);
  settle(g);
  let resolved = 0;
  while (g.stack.length > 0) {
    resolveTop(g);
    settle(g);
    resolved += 1;
  }
  return resolved;
}

const onBattlefield = (b: ExtraBoard, o: GameObject): boolean => {
  let cur: GameObject | undefined = o;
  while (cur?.supersededBy && b.game.objects.has(cur.supersededBy)) cur = b.game.objects.get(cur.supersededBy);
  return cur !== undefined && cur.zone === Zone.BATTLEFIELD;
};
const unread = (name: string): boolean =>
  extraDocument(name).faces.some((f) => JSON.stringify(f).includes('"approximate-trigger"'));

describe("group 1: blocks a creature / blocks or becomes blocked by a creature (CR 509.3b, 509.3d)", () => {
  it("Ashmouth Hound blocking: 1 damage to the attacker it blocks", () => {
    const b = new ExtraBoard();
    const bears = b.play("Grizzly Bears", 0);
    const hound = b.play("Ashmouth Hound", 1);
    expect(combat(b, [bears], [[hound, [bears]]])).toBe(1);
    expect(bears.damage).toBe(1);
    expect(hound.damage).toBe(0);
  });

  it("Ashmouth Hound blocked by two creatures: one trigger for each blocker, each dealt 1", () => {
    const b = new ExtraBoard();
    const hound = b.play("Ashmouth Hound", 0);
    const x = b.play("Grizzly Bears", 1);
    const y = b.play("Hill Giant", 1);
    expect(combat(b, [hound], [[x, [hound]], [y, [hound]]])).toBe(2);
    expect(x.damage).toBe(1);
    expect(y.damage).toBe(1);
    expect(hound.damage).toBe(0);
  });

  it("Ashmouth Hound attacking and not blocked: nothing", () => {
    const b = new ExtraBoard();
    const hound = b.play("Ashmouth Hound", 0);
    b.play("Grizzly Bears", 1);
    expect(combat(b, [hound], [])).toBe(0);
  });

  it("Engulfing Slagwurm blocks Hill Giant: the Giant is destroyed and its controller's opponent gains 3", () => {
    const b = new ExtraBoard();
    const giant = b.play("Hill Giant", 0);
    const wurm = b.play("Engulfing Slagwurm", 1);
    const life = player(b.game, 1).life;
    combat(b, [giant], [[wurm, [giant]]]);
    expect(onBattlefield(b, giant)).toBe(false);
    expect(onBattlefield(b, wurm)).toBe(true);
    expect(player(b.game, 1).life).toBe(life + 3);
  });

  it("Meglonoth blocks: damage equal to its power to the attacker's controller, not to its own", () => {
    const b = new ExtraBoard();
    const bears = b.play("Grizzly Bears", 0);
    const meglonoth = b.play("Meglonoth", 1);
    const [mine, theirs] = [player(b.game, 1).life, player(b.game, 0).life];
    combat(b, [bears], [[meglonoth, [bears]]]);
    expect(player(b.game, 0).life).toBe(theirs - (b.chars(meglonoth).power ?? 0));
    expect(player(b.game, 1).life).toBe(mine);
  });

  it("Wall of Frost blocks: the attacker it blocked doesn't untap next untap step", () => {
    const b = new ExtraBoard();
    const bears = b.play("Grizzly Bears", 0);
    const wall = b.play("Wall of Frost", 1);
    expect(combat(b, [bears], [[wall, [bears]]])).toBe(1);
    expect(bears.skipsNextUntap).toBe(true);
    expect(wall.skipsNextUntap).toBeFalsy();
  });

  it("Flailing Drake: the creature on the other side gets +1/+1, the Drake doesn't", () => {
    const b = new ExtraBoard();
    const bears = b.play("Grizzly Bears", 0);
    const drake = b.play("Flailing Drake", 1);
    combat(b, [bears], [[drake, [bears]]]);
    b.game.epoch += 1;
    expect(b.chars(bears).power).toBe(3);
    expect(b.chars(drake).power).toBe(2);
  });

  it("Wall of Tears: the attacker it blocked returns to its owner's hand at end of combat (read since group 5)", () => {
    expect(unread("Wall of Tears")).toBe(false);
  });
});


describe("group 2: attacks you / a planeswalker you control / one of your opponents / a battle (CR 508.3a)", () => {
  it("Hissing Miasma: a creature attacking you costs its controller 1 life; attacking your planeswalker doesn't", () => {
    const b = new ExtraBoard();
    b.play("Hissing Miasma", 1);
    const liliana = b.play("Liliana of the Veil", 1);
    const bears = b.play("Grizzly Bears", 0);
    const giant = b.play("Hill Giant", 0);
    const life = player(b.game, 0).life;
    expect(attack(b, [[giant, { permanent: liliana.id }]])).toBe(0);
    expect(player(b.game, 0).life).toBe(life);
    expect(attack(b, [bears])).toBe(1);
    expect(player(b.game, 0).life).toBe(life - 1);
  });

  it("Revenge of Ravens: you or a planeswalker you control, once for each attacker", () => {
    const b = new ExtraBoard();
    b.play("Revenge of Ravens", 1);
    const liliana = b.play("Liliana of the Veil", 1);
    const bears = b.play("Grizzly Bears", 0);
    const giant = b.play("Hill Giant", 0);
    const [theirs, mine] = [player(b.game, 0).life, player(b.game, 1).life];
    expect(attack(b, [bears, [giant, { permanent: liliana.id }]])).toBe(2);
    expect(player(b.game, 0).life).toBe(theirs - 2);
    expect(player(b.game, 1).life).toBe(mine + 2);
  });

  it("Calculating Lich: 'that player' is the opponent attacked, and attacking the Lich's controller does nothing", () => {
    const b = new ExtraBoard(3);
    b.play("Calculating Lich", 1);
    const bears = b.play("Grizzly Bears", 0);
    const [one, two] = [player(b.game, 1).life, player(b.game, 2).life];
    expect(attack(b, [[bears, 2 as PlayerId]])).toBe(1);
    expect(player(b.game, 2).life).toBe(two - 1);
    expect(player(b.game, 1).life).toBe(one);
    expect(attack(b, [[bears, 1 as PlayerId]])).toBe(0);
    expect(player(b.game, 1).life).toBe(one);
  });

  it("Gahiji: +2/+0 to a creature attacking one of your opponents or their planeswalker, not you", () => {
    const b = new ExtraBoard(3);
    b.play("Gahiji, Honored One", 1);
    const liliana = b.play("Liliana of the Veil", 2);
    const bears = b.play("Grizzly Bears", 0);
    const giant = b.play("Hill Giant", 0);
    attack(b, [[bears, 2 as PlayerId], [giant, 1 as PlayerId]]);
    b.game.epoch += 1;
    expect(b.chars(bears).power).toBe(4);
    expect(b.chars(giant).power).toBe(3);
    const b2 = new ExtraBoard(3);
    b2.play("Gahiji, Honored One", 1);
    const walker = b2.play("Liliana of the Veil", 2);
    const bears2 = b2.play("Grizzly Bears", 0);
    attack(b2, [[bears2, { permanent: walker.id }]]);
    b2.game.epoch += 1;
    expect(b2.chars(bears2).power).toBe(4);
    void liliana;
  });

  it("Circle of Flame: a creature without flying attacking your planeswalker is dealt 1; a flyer isn't", () => {
    const b = new ExtraBoard();
    b.play("Circle of Flame", 1);
    const liliana = b.play("Liliana of the Veil", 1);
    const bears = b.play("Grizzly Bears", 0);
    const angel = b.play("Serra Angel", 0);
    expect(attack(b, [[bears, { permanent: liliana.id }], angel])).toBe(1);
    expect(bears.damage).toBe(1);
    expect(angel.damage).toBe(0);
  });

  it("Raking Canopy: a creature with flying attacking you is dealt 4; one without isn't", () => {
    const b = new ExtraBoard();
    b.play("Raking Canopy", 1);
    const bears = b.play("Grizzly Bears", 0);
    const angel = b.play("Serra Angel", 0);
    expect(attack(b, [bears, angel])).toBe(1);
    expect(onBattlefield(b, angel)).toBe(false);
    expect(bears.damage).toBe(0);
  });

  it("War-Trained Slasher: doubles its power attacking a battle, not attacking a player", () => {
    const b = new ExtraBoard();
    const battle = b.play("Invasion of Zendikar // Awakened Skyclave", 0);
    battle.protector = 1 as PlayerId;
    const slasher = b.play("War-Trained Slasher", 0);
    const base = b.chars(slasher).power ?? 0;
    expect(attack(b, [[slasher, { permanent: battle.id }]])).toBe(1);
    b.game.epoch += 1;
    expect(b.chars(slasher).power).toBe(base * 2);
    const b2 = new ExtraBoard();
    const slasher2 = b2.play("War-Trained Slasher", 0);
    expect(attack(b2, [slasher2])).toBe(0);
  });

  it("'one or more creatures attack one of your opponents' (Frenzied Gorespawn) isn't read: its trigger stays off", () => {
    expect(unread("Frenzied Gorespawn")).toBe(true);
  });
});

describe("group 3: attacks while ..., attacks the player with the most life (CR 603.2, not an intervening if, CR 603.4)", () => {
  it("Ravening Warg: triggers only while you control a creature with power 4 or greater", () => {
    const b = new ExtraBoard();
    const warg = b.play("Ravening Warg", 0);
    const life = player(b.game, 0).life;
    expect(attack(b, [warg])).toBe(0);
    expect(player(b.game, 0).life).toBe(life);
    b.play("Colossal Dreadmaw", 0);
    expect(attack(b, [warg])).toBe(1);
    expect(player(b.game, 0).life).toBe(life + 2);
  });

  it("Ravening Warg: the state isn't checked again on resolution", () => {
    const b = new ExtraBoard();
    const warg = b.play("Ravening Warg", 0);
    const maw = b.play("Colossal Dreadmaw", 0);
    const life = player(b.game, 0).life;
    const g = b.game;
    g.activePlayer = 0;
    g.phase = Phase.COMBAT;
    g.step = Step.DECLARE_ATTACKERS;
    g.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[warg.id, 1 as PlayerId]]) }));
    declareAttackers(g);
    settle(g);
    expect(g.stack.length).toBe(1);
    destroy(g, maw);
    settle(g);
    while (g.stack.length > 0) {
      resolveTop(g);
      settle(g);
    }
    expect(player(g, 0).life).toBe(life + 2);
  });

  it("Pugnacious Hammerskull: a stun counter only while you control no other Dinosaur", () => {
    const b = new ExtraBoard();
    const skull = b.play("Pugnacious Hammerskull", 0);
    attack(b, [skull]);
    expect(counterCount(skull, "stun")).toBe(1);
    const b2 = new ExtraBoard();
    const skull2 = b2.play("Pugnacious Hammerskull", 0);
    b2.play("Colossal Dreadmaw", 0);
    expect(attack(b2, [skull2])).toBe(0);
    expect(counterCount(skull2, "stun")).toBe(0);
  });

  it("Moon-Boy: +1/+1 while you control a Dinosaur", () => {
    const b = new ExtraBoard();
    const moon = b.play("Moon-Boy, Dino Rider", 0);
    const base = b.chars(moon).power ?? 0;
    expect(attack(b, [moon])).toBe(0);
    b.play("Colossal Dreadmaw", 0);
    expect(attack(b, [moon])).toBe(1);
    b.game.epoch += 1;
    expect(b.chars(moon).power).toBe(base + 1);
  });

  it("Preacher of the Schism: a Vampire attacking the player with the most life; a card while you have the most life", () => {
    const b = new ExtraBoard(3);
    const preacher = b.play("Preacher of the Schism", 0);
    player(b.game, 0).life = 40;
    player(b.game, 1).life = 30;
    player(b.game, 2).life = 35;
    for (let i = 0; i < 3; i += 1) createObject(b.game, extraCard("Grizzly Bears"), 0, Zone.LIBRARY);
    const hand = () => [...b.game.objects.values()].filter((o) => o.zone === Zone.HAND && o.owner === 0).length;
    const before = hand();
    // Player 1 has less life than player 2: no Vampire; player 0 has the most: a card, 1 life lost.
    expect(attack(b, [[preacher, 1 as PlayerId]])).toBe(1);
    expect([...b.game.objects.values()].filter((o) => o.zone === Zone.BATTLEFIELD && b.chars(o).name === "Vampire Token").length).toBe(0);
    expect(player(b.game, 0).life).toBe(39);
    expect(hand()).toBe(before + 1);
    // Now attack player 2, who doesn't have more life than everyone (player 0 has 39): no Vampire either.
    player(b.game, 2).life = 50;
    expect(attack(b, [[preacher, 2 as PlayerId]])).toBe(1);
    expect(player(b.game, 0).life).toBe(39);
    expect(hand()).toBe(before + 1);
    expect([...b.game.objects.values()].filter((o) => o.zone === Zone.BATTLEFIELD && b.chars(o).name === "Vampire Token").length).toBe(1);
  });
});

describe("group 4: becomes the target of a spell or ability [you control] for the first time each turn (CR 603.2)", () => {
  /** `caster` puts Giant Growth on the stack targeting `target`: the targeting is announced (CR 115.1, 601.2c). */
  function target(b: ExtraBoard, caster: PlayerId, obj: GameObject): void {
    const spell = createObject(b.game, extraCard("Giant Growth"), caster, Zone.STACK);
    spell.targets = [[obj.id]];
    announceTargets(b.game, spell, caster);
    settle(b.game);
  }
  const triggersOn = (b: ExtraBoard, obj: GameObject): number => b.game.stack.filter((id) => b.game.objects.get(id)?.source === obj.id).length;

  it("Heartfire Hero: only the first targeting by your own spells each turn", () => {
    const b = new ExtraBoard();
    const hero = b.play("Heartfire Hero", 0);
    target(b, 1, hero); // an opponent's spell: doesn't trigger, doesn't count
    expect(triggersOn(b, hero)).toBe(0);
    target(b, 0, hero); // the first by you this turn
    expect(triggersOn(b, hero)).toBe(1);
    resolveTop(b.game); // the trigger, above the spell: a +1/+1 counter on the Hero itself
    expect(counterCount(hero, "+1/+1")).toBe(1);
    target(b, 0, hero); // the second: no
    expect(triggersOn(b, hero)).toBe(0);
  });

  it("Heartfire Hero: a new turn counts afresh", () => {
    const b = new ExtraBoard();
    const hero = b.play("Heartfire Hero", 0);
    target(b, 0, hero);
    expect(triggersOn(b, hero)).toBe(1);
    b.game.turnHistory.clear(); // as at the start of a turn (turn.ts)
    target(b, 0, hero);
    expect(triggersOn(b, hero)).toBe(2);
  });

  it("Angelic Cub: the first targeting by anyone's spell each turn, an opponent's included", () => {
    const b = new ExtraBoard();
    const cub = b.play("Angelic Cub", 0);
    target(b, 1, cub);
    expect(triggersOn(b, cub)).toBe(1);
    target(b, 0, cub);
    expect(triggersOn(b, cub)).toBe(1);
  });
});

describe("group 5: the other creature named in a delayed trigger (CR 509.3b, 509.3d, 603.7c)", () => {
  /** The end of combat step begins: delayed "at end of combat" abilities trigger and resolve (CR 511.2). */
  function endOfCombat(b: ExtraBoard): void {
    b.game.step = Step.END_OF_COMBAT;
    emit(b.game, event(EventKind.STEP_BEGAN, { player: 0, amount: Step.END_OF_COMBAT }));
    settle(b.game);
    while (b.game.stack.length > 0) {
      resolveTop(b.game);
      settle(b.game);
    }
  }

  it("Kaijin of the Vanishing Touch: the attacker it blocked returns to its owner's hand at end of combat, not before", () => {
    const b = new ExtraBoard();
    const bears = b.play("Grizzly Bears", 0);
    const kaijin = b.play("Kaijin of the Vanishing Touch", 1);
    combat(b, [bears], [[kaijin, [bears]]]);
    expect(onBattlefield(b, bears)).toBe(true);
    endOfCombat(b);
    expect(onBattlefield(b, bears)).toBe(false);
    expect([...b.game.objects.values()].some((o) => o.zone === Zone.HAND && o.owner === 0 && b.chars(o).name === "Grizzly Bears")).toBe(true);
    expect(onBattlefield(b, kaijin)).toBe(true);
  });

  it("Tolarian Entrancer: gains control of the creature that blocked it, at end of combat", () => {
    const b = new ExtraBoard();
    const entrancer = b.play("Tolarian Entrancer", 0);
    const giant = b.play("Hill Giant", 1);
    combat(b, [entrancer], [[giant, [entrancer]]]);
    expect(giant.controller).toBe(1);
    endOfCombat(b);
    expect(giant.controller).toBe(0);
    expect(entrancer.controller).toBe(0);
  });

  it("Sawtooth Ogre blocked by two creatures: 1 damage to each at end of combat", () => {
    const b = new ExtraBoard();
    const ogre = b.play("Sawtooth Ogre", 0);
    const x = b.play("Hill Giant", 1);
    const y = b.play("Serra Angel", 1);
    combat(b, [ogre], [[x, [ogre]], [y, [ogre]]]);
    const [dx, dy] = [x.damage, y.damage];
    endOfCombat(b);
    expect(x.damage).toBe(dx + 1);
    expect(y.damage).toBe(dy + 1);
  });

  it("Thicket Basilisk: a Wall blocking it isn't named (non-Wall), so nothing happens to it", () => {
    const b = new ExtraBoard();
    const basilisk = b.play("Thicket Basilisk", 0);
    const wall = b.play("Wall of Frost", 1);
    expect(combat(b, [basilisk], [[wall, [basilisk]]])).toBe(1); // Wall of Frost's own trigger only
    endOfCombat(b);
    expect(onBattlefield(b, wall)).toBe(true);
  });

  it("Thicket Basilisk: the creature that blocked it is destroyed at end of combat", () => {
    const b = new ExtraBoard();
    const basilisk = b.play("Thicket Basilisk", 0);
    const bears = b.play("Grizzly Bears", 1);
    combat(b, [basilisk], [[bears, [basilisk]]]);
    expect(onBattlefield(b, bears)).toBe(true);
    endOfCombat(b);
    expect(onBattlefield(b, bears)).toBe(false);
    expect(onBattlefield(b, basilisk)).toBe(true);
  });
});

describe("group 6: one or more creatures attack you (CR 603.2c, 508.3b)", () => {
  it("Orim's Prayer: one trigger for the declaration, however many attack you; 1 life for each attacking creature", () => {
    const b = new ExtraBoard();
    b.play("Orim's Prayer", 1);
    const bears = b.play("Grizzly Bears", 0);
    const giant = b.play("Hill Giant", 0);
    const life = player(b.game, 1).life;
    expect(attack(b, [bears, giant])).toBe(1);
    expect(player(b.game, 1).life).toBe(life + 2);
  });

  it("Orim's Prayer: nothing when the creatures attack someone else", () => {
    const b = new ExtraBoard(3);
    b.play("Orim's Prayer", 1);
    const bears = b.play("Grizzly Bears", 0);
    const life = player(b.game, 1).life;
    expect(attack(b, [[bears, 2 as PlayerId]])).toBe(0);
    expect(player(b.game, 1).life).toBe(life);
  });

  it("Sabotage Strategist ('those creatures') isn't read: the batch isn't kept", () => {
    expect(unread("Sabotage Strategist")).toBe(true);
  });
});

// attached-object-static (CR 613.1, 301.5, 303.4), on real cards: an Aura's or
// Equipment's static ability that changes the object it's attached to in
// several ways at once ("Enchanted creature gets +4/+4, has flying and first
// strike, and is an Angel in addition to its other types."), read piece by
// piece as the parser reads each piece alone. The cards' IR is exported by
// mtgfish.ir.store.card_document into attached_object_static_cards.json (the
// shared fixtures don't have them); Nim Deathmantle is in schema/fixtures.
import "../../src/rules/match";
import "../../src/rules/cr600_spells_and_abilities/replacement";
import { describe, expect, it } from "vitest";
import type { Ability, CardDocument } from "../../src/ir";
import { complete, faceAbilities } from "../../src/ir";
import type { CardDef } from "../../src/kernel/card";
import { CardType, Color, Phase, Step, Supertype, Zone } from "../../src/kernel/enums";
import { createObject, newGame, player, type Game } from "../../src/kernel/game";
import { addCounters, type GameObject } from "../../src/kernel/gameobject";
import { attach, detach, untap } from "../../src/rules/cr100_game_concepts/actions";
import { newPlayer } from "../../src/rules/cr100_game_concepts/player";
import { addMana, manaKind } from "../../src/rules/cr100_game_concepts/mana_pool";
import { ActionKind, PassingAgent, perform, settle } from "../../src/rules/cr100_game_concepts/priority";
import { resolveTop } from "../../src/rules/cr600_spells_and_abilities/stack";
import { abilityKeyword, type Characteristics } from "../../src/rules/cr200_parts_of_a_card/characteristics";
import { attackers, canAttack, canBlock, declareAttackers, declareBlockers } from "../../src/rules/cr500_turn_structure/combat";
import { Act, prohibited } from "../../src/rules/cr500_turn_structure/restrictions";
import { DEFAULT_TURN_OPTIONS, turnBasedActions } from "../../src/rules/cr500_turn_structure/turn";
import { characteristicsOf } from "../../src/rules/cr600_spells_and_abilities/layers";
import { manaOptions } from "../../src/rules/cr600_spells_and_abilities/mana_host";
import { activeAbilities, attachedStaticOf, attacksOnlyAlone, blockCapacity, hasPlaceholder, IMPLEMENTED_DUMMIES, understoodWording } from "../../src/rules/dummies";
import { goadersOf } from "../../src/rules/cr700_additional_rules/goad";
import { legalActions } from "../../src/rules/legality";
import DOCS from "./attached_object_static_cards.json";
import { REAL_ABILITIES, realCard } from "./real_cards";

const BY_NAME = new Map<string, CardDocument>((DOCS as unknown as CardDocument[]).map((d) => [d.name, d]));
const CARDS = new Map<string, CardDef>();
function cardOf(name: string): CardDef {
  const doc = BY_NAME.get(name);
  if (doc === undefined) return realCard(name);
  let card = CARDS.get(name);
  if (card === undefined) CARDS.set(name, (card = complete(doc.card) as unknown as CardDef));
  return card;
}

class Table {
  readonly game: Game;
  constructor(players = 2) {
    this.game = newGame(Array.from({ length: players }, (_, i) => newPlayer(i)), {
      abilityProvider: {
        abilitiesFor(card: unknown, faceIndex: number): readonly Ability[] {
          const name = (card as CardDef | null)?.name;
          const doc = name === undefined ? undefined : BY_NAME.get(name);
          if (doc === undefined) return REAL_ABILITIES.abilitiesFor(card, faceIndex);
          const face = doc.faces.find((f) => f.face === faceIndex);
          return face === undefined ? [] : activeAbilities(faceAbilities(face));
        },
      },
    });
    this.game.activePlayer = 0;
    this.game.phase = Phase.PRECOMBAT_MAIN;
    this.game.step = Step.MAIN;
    for (const p of this.game.players) this.game.agents.set(p.id, new PassingAgent());
  }
  play(name: string, controller = 0): GameObject {
    const obj = createObject(this.game, cardOf(name), controller, Zone.BATTLEFIELD);
    obj.summoningSick = false;
    this.game.epoch += 1;
    return obj;
  }
  /** The Aura or Equipment onto the battlefield, attached to `host`. */
  attach(name: string, host: GameObject, controller = 0): GameObject {
    const att = this.play(name, controller);
    attach(this.game, att, host);
    this.game.epoch += 1;
    return att;
  }
  chars(obj: GameObject): Characteristics {
    return characteristicsOf(this.game, obj);
  }
  keywords(obj: GameObject): Set<string> {
    return new Set(this.chars(obj).abilities.map((a) => abilityKeyword(a).toLowerCase()).filter((k) => k));
  }
}

describe("attached-object-static", () => {
  it("is built, for the wordings read", () => {
    expect(IMPLEMENTED_DUMMIES.has("attached-object-static")).toBe(true);
    expect(understoodWording("attached-object-static", "Enchanted creature gets +2/+2, has vigilance, and can't attack you or planeswalkers you control.")).toBe(true);
    expect(understoodWording("attached-object-static", "Equipped creature gets +3/+3 and has protection from each color that's not in your commander's color identity.")).toBe(false);
    // Grants beside "loses all abilities" in one ability depend on their order (CR 613.7): not read.
    expect(attachedStaticOf("Enchanted creature has base power and toughness 0/2, has defender, and loses all abilities.")).toBeNull();
    // "in addition to its other colors" alone (no types) isn't a wording of the kind: not read.
    expect(attachedStaticOf("Equipped creature gets +2/+2 and is white in addition to its other colors.")).toBeNull();
  });

  it("Angelic Destiny: +4/+4, flying and first strike, an Angel as well as a Bear (CR 613.4c, 613.1f, 205.1b)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Angelic Destiny", bears);
    const c = t.chars(bears);
    expect([c.power, c.toughness]).toEqual([6, 6]);
    expect(t.keywords(bears)).toEqual(new Set(["flying", "first strike"]));
    expect([...c.typeLine.subtypes].sort()).toEqual(["Angel", "Bear"]);
  });

  it("Nim Deathmantle: +2/+2, intimidate, black and a Zombie only (CR 205.1a, 105.3)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Nim Deathmantle", bears);
    const c = t.chars(bears);
    expect([c.power, c.toughness]).toEqual([4, 4]);
    expect(t.keywords(bears).has("intimidate")).toBe(true);
    expect(c.colors).toBe(Color.BLACK);
    expect(c.typeLine.subtypes).toEqual(["Zombie"]);
    expect(c.typeLine.types).toBe(CardType.CREATURE);
  });

  it("Brotherhood Regalia: ward {2}, an Assassin, and can't be blocked (CR 702.21a, 509.1b)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Brotherhood Regalia", bears);
    const ward = t.chars(bears).abilities.find((a) => abilityKeyword(a) === "Ward");
    expect(ward?.trigger).toBeDefined();
    expect(t.chars(bears).typeLine.subtypes).toContain("Assassin");
    const blocker = t.play("Grizzly Bears", 1);
    expect(canBlock(t.game, blocker, bears)).toBe(false);
  });

  it("Brotherhood Regalia's ward: an opponent's Lightning Bolt at the creature is countered unless they pay {2}", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Brotherhood Regalia", bears);
    const bolt = createObject(t.game, cardOf("Lightning Bolt"), 1, Zone.HAND);
    t.game.epoch += 1;
    addMana(player(t.game, 1).manaPool, manaKind(Color.RED), 1);
    const act = legalActions(t.game, 1).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === bolt.id)!;
    expect(perform(t.game, 1, { ...act, targets: [[bears.id]] })).toBe(true);
    settle(t.game);
    expect(t.game.stack.length).toBe(2); // the ward trigger above the Bolt
    while (t.game.stack.length > 0) {
      resolveTop(t.game);
      settle(t.game);
    }
    expect(bears.zone).toBe(Zone.BATTLEFIELD);
    expect(bears.damage).toBe(0);
  });

  it("Arrest: can't attack or block, and no activated ability, mana abilities included (CR 602.5)", () => {
    const t = new Table();
    const elves = t.play("Llanowar Elves");
    const sorcerer = t.play("Prodigal Sorcerer");
    expect(manaOptions(t.game, 0).some((o) => o.some((m) => m.source === elves.id))).toBe(true);
    t.attach("Arrest", elves, 1);
    t.attach("Arrest", sorcerer, 1);
    expect(canAttack(t.game, elves)).toBe(false);
    expect(canBlock(t.game, elves, t.play("Grizzly Bears", 1))).toBe(false);
    expect(manaOptions(t.game, 0).some((o) => o.some((m) => m.source === elves.id))).toBe(false);
    const activations = legalActions(t.game, 0).filter((a) => (a.kind === ActionKind.ACTIVATE_ABILITY || a.kind === ActionKind.ACTIVATE_MANA_ABILITY) && (a.source === elves.id || a.source === sorcerer.id));
    expect(activations).toEqual([]);
  });

  it("Faith's Fetters: can't attack or block, but its mana abilities still can be activated", () => {
    const t = new Table();
    const elves = t.play("Llanowar Elves");
    t.attach("Faith's Fetters", elves, 1);
    expect(canAttack(t.game, elves)).toBe(false);
    expect(canBlock(t.game, elves, t.play("Grizzly Bears", 1))).toBe(false);
    expect(manaOptions(t.game, 0).some((o) => o.some((m) => m.source === elves.id))).toBe(true);
  });

  it("Vow of Duty: +2/+2 and vigilance; can't attack the Vow's controller, may attack another player (CR 508.1c)", () => {
    const t = new Table(3);
    const bears = t.play("Grizzly Bears", 1);
    t.attach("Vow of Duty", bears, 0);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([4, 4]);
    expect(t.keywords(bears).has("vigilance")).toBe(true);
    expect(prohibited(t.game, Act.ATTACK_PLAYER, { obj: bears, player: 0 })).not.toBeNull();
    expect(prohibited(t.game, Act.ATTACK_PLAYER, { obj: bears, player: 2 })).toBeNull();
  });

  it("T-45 Power Armor: +3/+3, and the creature doesn't untap during its controller's untap step (CR 502.3)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    const other = t.play("Grizzly Bears");
    t.attach("T-45 Power Armor", bears);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([5, 5]);
    bears.tapped = true;
    other.tapped = true;
    t.game.step = Step.UNTAP;
    turnBasedActions(t.game, Step.UNTAP, DEFAULT_TURN_OPTIONS);
    expect(bears.tapped).toBe(true);
    expect(other.tapped).toBe(false);
  });

  it("Utter Insignificance: Sublime Archangel loses all abilities and is a 1/1 (CR 613.1f, 613.4b)", () => {
    const t = new Table();
    const angel = t.play("Sublime Archangel");
    t.attach("Utter Insignificance", angel);
    expect(t.keywords(angel).size).toBe(0);
    expect(t.chars(angel).abilities).toEqual([]);
    expect([t.chars(angel).power, t.chars(angel).toughness]).toEqual([1, 1]);
  });

  it("On Serra's Wings: legendary, +1/+1, flying, vigilance and lifelink (CR 205.4)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("On Serra's Wings", bears);
    const c = t.chars(bears);
    expect(c.typeLine.supertypes & Supertype.LEGENDARY).toBe(Supertype.LEGENDARY);
    expect([c.power, c.toughness]).toEqual([3, 3]);
    expect(t.keywords(bears)).toEqual(new Set(["flying", "vigilance", "lifelink"]));
  });

  it("Shiny Impetus: +2/+2, and goaded by the Aura's controller: attacks, and another player if able (CR 701.15b)", () => {
    const t = new Table(3);
    t.game.activePlayer = 1;
    const bears = t.play("Grizzly Bears", 1);
    const idle = t.play("Grizzly Bears", 1);
    t.attach("Shiny Impetus", bears, 0);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([4, 4]);
    expect([...goadersOf(t.game, bears)]).toEqual([0]);
    t.game.phase = Phase.COMBAT;
    t.game.step = Step.DECLARE_ATTACKERS;
    declareAttackers(t.game);
    expect(attackers(t.game).get(bears.id)).toBe(2);
    expect(attackers(t.game).has(idle.id)).toBe(false);
  });

  it("Bloodthirsty Blade: with two players the goaded creature attacks the goader, the only choice", () => {
    const t = new Table(2);
    t.game.activePlayer = 1;
    const bears = t.play("Grizzly Bears", 1);
    const blade = t.attach("Bloodthirsty Blade", bears, 0);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([4, 2]);
    t.game.phase = Phase.COMBAT;
    t.game.step = Step.DECLARE_ATTACKERS;
    declareAttackers(t.game);
    expect(attackers(t.game).get(bears.id)).toBe(0);
    // Unattached, it is no longer goaded.
    detach(t.game, blade);
    t.game.epoch += 1;
    expect([...goadersOf(t.game, bears)]).toEqual([]);
  });

  it("Ethereal Armor: +1/+1 for each enchantment you control, itself included, and first strike (parser's clause)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    const other = t.play("Grizzly Bears");
    t.attach("Ethereal Armor", bears);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([3, 3]);
    expect(t.keywords(bears).has("first strike")).toBe(true);
    t.attach("Ethereal Armor", other);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([4, 4]);
  });

  it("Mace of the Valiant: +1/+1 for each charge counter on the Equipment (not the creature), and vigilance", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    const mace = t.attach("Mace of the Valiant", bears);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([2, 2]);
    addCounters(mace, "charge", 2);
    t.game.epoch += 1;
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([4, 4]);
    addCounters(bears, "charge", 3);
    t.game.epoch += 1;
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([4, 4]);
    expect(t.keywords(bears).has("vigilance")).toBe(true);
  });

  it("Black Mage's Rod: the quoted trigger works for the creature: a noncreature spell deals 1 damage to each opponent", () => {
    const t = new Table(3);
    const bears = t.play("Grizzly Bears");
    t.attach("Black Mage's Rod", bears);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([3, 2]);
    expect(t.chars(bears).typeLine.subtypes).toContain("Wizard");
    const brainstorm = createObject(t.game, cardOf("Brainstorm"), 0, Zone.HAND);
    for (let i = 0; i < 5; i += 1) createObject(t.game, cardOf("Grizzly Bears"), 0, Zone.LIBRARY);
    t.game.epoch += 1;
    addMana(player(t.game, 0).manaPool, manaKind(Color.BLUE), 1);
    const act = legalActions(t.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === brainstorm.id)!;
    expect(perform(t.game, 0, act)).toBe(true);
    settle(t.game);
    while (t.game.stack.length > 0) {
      resolveTop(t.game);
      settle(t.game);
    }
    expect(t.game.players.map((p) => p.life)).toEqual([40, 39, 39]);
  });

  it("Astrologian's Planisphere: a Wizard; Brainstorm is a noncreature spell and draws a third card: two counters", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Astrologian's Planisphere", bears);
    expect(t.chars(bears).typeLine.subtypes).toContain("Wizard");
    const brainstorm = createObject(t.game, cardOf("Brainstorm"), 0, Zone.HAND);
    for (let i = 0; i < 5; i += 1) createObject(t.game, cardOf("Grizzly Bears"), 0, Zone.LIBRARY);
    t.game.epoch += 1;
    addMana(player(t.game, 0).manaPool, manaKind(Color.BLUE), 1);
    const act = legalActions(t.game, 0).find((a) => a.kind === ActionKind.CAST_SPELL && a.source === brainstorm.id)!;
    expect(perform(t.game, 0, act)).toBe(true);
    settle(t.game);
    while (t.game.stack.length > 0) {
      resolveTop(t.game);
      settle(t.game);
    }
    expect(pt(t, bears)).toEqual([4, 4]);
  });

  it("Dancer's Chakrams: +2/+2, lifelink, the quoted static, a Performer", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Dancer's Chakrams", bears);
    const c = t.chars(bears);
    expect([c.power, c.toughness]).toEqual([4, 4]);
    expect(t.keywords(bears).has("lifelink")).toBe(true);
    expect(c.abilities.some((a) => a.text === "Other commanders you control get +2/+2 and have lifelink")).toBe(true);
    expect(c.typeLine.subtypes).toContain("Performer");
  });

  it("Sky Tether: Sublime Archangel has defender and loses flying, and keeps exalted (CR 613.1f)", () => {
    const t = new Table();
    const angel = t.play("Sublime Archangel");
    t.attach("Sky Tether", angel);
    expect(t.keywords(angel)).toEqual(new Set(["defender", "exalted"]));
  });

  it("Wrecking Ball Arm: base 7/7; power 2 or less can't block it, Sublime Archangel (4) can", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Wrecking Ball Arm", bears);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([7, 7]);
    expect(canBlock(t.game, t.play("Llanowar Elves", 1), bears)).toBe(false);
    expect(canBlock(t.game, t.play("Sublime Archangel", 1), bears)).toBe(true);
  });

  it("Skyblinder Staff: creatures with flying can't block it, others can", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Skyblinder Staff", bears);
    expect(canBlock(t.game, t.play("Birds of Paradise", 1), bears)).toBe(false);
    expect(canBlock(t.game, t.play("Llanowar Elves", 1), bears)).toBe(true);
  });

  it("Vorrac Battlehorns: trample, and two blockers declared: only one stays (CR 509.1b)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears", 0);
    const horns = t.attach("Vorrac Battlehorns", bears);
    expect(t.keywords(bears).has("trample")).toBe(true);
    const blockers = [t.play("Grizzly Bears", 1), t.play("Grizzly Bears", 1)];
    t.game.phase = Phase.COMBAT;
    t.game.step = Step.DECLARE_ATTACKERS;
    t.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[bears.id, 1]]) }));
    t.game.agents.set(1, Object.assign(new PassingAgent(), { declareBlockers: () => new Map(blockers.map((x) => [x.id, [bears.id]])) }));
    declareAttackers(t.game);
    t.game.step = Step.DECLARE_BLOCKERS;
    declareBlockers(t.game);
    expect((t.game.combat as { blockers: Map<number, number[]> }).blockers.get(bears.id)).toHaveLength(1);
    detach(t.game, horns);
    t.game.epoch += 1;
    expect(hasPlaceholder(t.game, bears, "max-one-blocker")).toBe(false);
  });

  it("Predatory Impetus: +3/+3, goaded, and must be blocked if able (CR 509.1c)", () => {
    const t = new Table(2);
    t.game.activePlayer = 1;
    const bears = t.play("Grizzly Bears", 1);
    t.attach("Predatory Impetus", bears, 0);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([5, 5]);
    const blocker = t.play("Grizzly Bears", 0);
    t.game.phase = Phase.COMBAT;
    t.game.step = Step.DECLARE_ATTACKERS;
    declareAttackers(t.game);
    expect(attackers(t.game).get(bears.id)).toBe(0);
    t.game.agents.set(0, Object.assign(new PassingAgent(), { declareBlockers: () => new Map() }));
    t.game.step = Step.DECLARE_BLOCKERS;
    declareBlockers(t.game);
    expect((t.game.combat as { blockers: Map<number, number[]> }).blockers.get(bears.id)).toEqual([blocker.id]);
  });

  const pt = (t: Table, o: GameObject): [number, number] => [t.chars(o).power ?? 0, t.chars(o).toughness ?? 0];

  it("Strong Back: +2/+2 for each Aura and Equipment attached to it, itself included (CR 301.5, 303.4)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    const other = t.play("Grizzly Bears");
    t.attach("Strong Back", bears);
    expect(pt(t, bears)).toEqual([4, 4]);
    t.attach("Mace of the Valiant", bears);
    t.attach("Ethereal Armor", bears, 1);
    // Strong Back x3, Ethereal Armor (one enchantment its controller controls), Mace (no counters).
    expect(pt(t, bears)).toEqual([2 + 6 + 1, 2 + 6 + 1]);
    t.attach("Ethereal Armor", other);
    expect(pt(t, bears)).toEqual([9, 9]);
  });

  it("Golem-Skin Gauntlets: +1/+0 for each Equipment attached to it, Auras not counted", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Golem-Skin Gauntlets", bears);
    expect(pt(t, bears)).toEqual([3, 2]);
    t.attach("Mace of the Valiant", bears);
    t.attach("Ethereal Armor", bears);
    expect(pt(t, bears)).toEqual([2 + 2 + 1, 2 + 1]);
  });

  it("Sage's Reverie: +1/+1 for each Aura you control attached to a creature; an opponent's doesn't count", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    const other = t.play("Grizzly Bears");
    const theirs = t.play("Grizzly Bears", 1);
    t.attach("Sage's Reverie", bears);
    expect(pt(t, bears)).toEqual([3, 3]);
    t.attach("Ethereal Armor", other);
    expect(pt(t, bears)).toEqual([4, 4]);
    t.attach("Ethereal Armor", theirs, 1);
    expect(pt(t, bears)).toEqual([4, 4]);
  });

  it("Armored Ascension: +1/+1 for each Plains you control, and flying", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.play("Plains");
    t.play("Plains");
    t.play("Forest");
    t.play("Plains", 1);
    t.attach("Armored Ascension", bears);
    expect(pt(t, bears)).toEqual([4, 4]);
    expect(t.keywords(bears).has("flying")).toBe(true);
  });

  it("Strength of Unity: +1/+1 for each basic land type among lands you control (CR 305.6)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Strength of Unity", bears);
    expect(pt(t, bears)).toEqual([2, 2]);
    t.play("Forest");
    t.play("Forest");
    t.play("Plains");
    t.play("Island", 1);
    expect(pt(t, bears)).toEqual([4, 4]);
    t.play("Swamp");
    expect(pt(t, bears)).toEqual([5, 5]);
  });

  it("Blazing Sunsteel: +1/+0 for each opponent; one who has lost isn't counted (CR 102.3, 800.4a)", () => {
    const t = new Table(4);
    const bears = t.play("Grizzly Bears");
    t.attach("Blazing Sunsteel", bears);
    expect(pt(t, bears)).toEqual([5, 2]);
    player(t.game, 2).hasLost = true;
    t.game.epoch += 1;
    expect(pt(t, bears)).toEqual([4, 2]);
  });

  it("Ravager's Mace: +1/+0 for each creature in your party (CR 700.8), and menace", () => {
    const t = new Table();
    const sorcerer = t.play("Prodigal Sorcerer");
    t.attach("Ravager's Mace", sorcerer);
    expect(pt(t, sorcerer)).toEqual([2, 1]);
    t.play("Mother of Runes");
    expect(pt(t, sorcerer)).toEqual([3, 1]);
    t.play("Mother of Runes");
    expect(pt(t, sorcerer)).toEqual([3, 1]);
    expect(t.keywords(sorcerer).has("menace")).toBe(true);
  });

  it("Gavel of the Righteous: +1/+1 for each counter of any kind on the Equipment", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    const gavel = t.attach("Gavel of the Righteous", bears);
    addCounters(gavel, "charge", 2);
    addCounters(gavel, "+1/+1", 1);
    addCounters(bears, "charge", 5);
    t.game.epoch += 1;
    expect(pt(t, bears)).toEqual([5, 5]);
  });

  it("Frozen in Ice: no abilities, and it can't become untapped, in its untap step or otherwise (CR 701.26b)", () => {
    const t = new Table();
    const elves = t.play("Llanowar Elves");
    t.attach("Frozen in Ice", elves, 1);
    expect(t.chars(elves).abilities).toEqual([]);
    elves.tapped = true;
    t.game.step = Step.UNTAP;
    turnBasedActions(t.game, Step.UNTAP, DEFAULT_TURN_OPTIONS);
    expect(elves.tapped).toBe(true);
    expect(untap(t.game, elves)).toBe(false);
    expect(elves.tapped).toBe(true);
  });

  it("Vanguard's Shield: +0/+3 and the equipped creature can block two attackers (CR 509.1a)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    const other = t.play("Grizzly Bears");
    t.attach("Vanguard's Shield", bears);
    expect(pt(t, bears)).toEqual([2, 5]);
    expect(blockCapacity(t.game, bears)).toBe(2);
    expect(blockCapacity(t.game, other)).toBe(1);
  });

  it("Errantry: +3/+0 and the creature can only attack alone (CR 506.5)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    const other = t.play("Grizzly Bears");
    t.attach("Errantry", bears);
    expect(pt(t, bears)).toEqual([5, 2]);
    expect(attacksOnlyAlone(t.game, bears)).toBe(true);
    expect(attacksOnlyAlone(t.game, other)).toBe(false);
  });

  it("Spectral Grasp: the enchanted creature can't block the Aura's controller's creatures, may block another player's (CR 509.1b)", () => {
    const t = new Table(3);
    const mine = t.play("Grizzly Bears", 0);
    const third = t.play("Grizzly Bears", 2);
    const theirs = t.play("Grizzly Bears", 1);
    t.attach("Spectral Grasp", theirs, 0);
    expect(canBlock(t.game, theirs, mine)).toBe(false);
    expect(canBlock(t.game, theirs, third)).toBe(true);
  });

  it("Indrik Umbra: +4/+4, first strike, and every creature able to block it does (CR 509.1c)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Indrik Umbra", bears);
    expect(pt(t, bears)).toEqual([6, 6]);
    expect(t.keywords(bears).has("first strike")).toBe(true);
    const blockers = [t.play("Grizzly Bears", 1), t.play("Llanowar Elves", 1)];
    t.game.phase = Phase.COMBAT;
    t.game.step = Step.DECLARE_ATTACKERS;
    t.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[bears.id, 1]]) }));
    t.game.agents.set(1, Object.assign(new PassingAgent(), { declareBlockers: () => new Map() }));
    declareAttackers(t.game);
    t.game.step = Step.DECLARE_BLOCKERS;
    declareBlockers(t.game);
    expect([...((t.game.combat as { blockers: Map<number, number[]> }).blockers.get(bears.id) ?? [])].sort()).toEqual(blockers.map((b) => b.id).sort());
  });

  const kw = (t: Table, o: GameObject): string[] => t.chars(o).abilities.map((a) => abilityKeyword(a).toLowerCase() || String(a.text));
  const colours = (t: Table, o: GameObject): number => t.chars(o).colors;
  const options = (t: Table, o: GameObject, p = 0): number[] => manaOptions(t.game, p).flat().filter((m) => m.source === o.id).map((m) => m.color);

  it("Darksteel Mutation on Birds of Paradise: an 0/1 Insect artifact creature with indestructible only, still green (CR 205.1a-b, 613.1f, 613.4b)", () => {
    const t = new Table();
    const birds = t.play("Birds of Paradise");
    t.attach("Darksteel Mutation", birds, 1);
    const c = t.chars(birds);
    expect(c.typeLine.types).toBe(CardType.ARTIFACT | CardType.CREATURE);
    expect(c.typeLine.subtypes).toEqual(["Insect"]);
    expect(pt(t, birds)).toEqual([0, 1]);
    expect(kw(t, birds)).toEqual(["indestructible"]);
    expect(colours(t, birds)).toBe(Color.GREEN);
    expect(options(t, birds)).toEqual([]);
  });

  it("Darksteel Mutation and Angelic Destiny: each applies in timestamp order (CR 613.7)", () => {
    // Destiny first: Darksteel's later loss takes Destiny's flying and first strike, its type replaces the Angel.
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Angelic Destiny", bears);
    t.attach("Darksteel Mutation", bears, 1);
    expect(kw(t, bears)).toEqual(["indestructible"]);
    expect(t.chars(bears).typeLine.subtypes).toEqual(["Insect"]);
    expect(pt(t, bears)).toEqual([4, 5]);
    // Darksteel first: Destiny's later grant and added type stay.
    const u = new Table();
    const other = u.play("Grizzly Bears");
    u.attach("Darksteel Mutation", other, 1);
    u.attach("Angelic Destiny", other);
    expect(new Set(kw(u, other))).toEqual(new Set(["indestructible", "flying", "first strike"]));
    expect(u.chars(other).typeLine.subtypes).toEqual(["Insect", "Angel"]);
    expect(pt(u, other)).toEqual([4, 5]);
  });

  it("Imprisoned in the Moon on Llanowar Elves: a colorless land, no longer a creature or an Elf, tapping only for {C}", () => {
    const t = new Table();
    const elves = t.play("Llanowar Elves");
    t.attach("Imprisoned in the Moon", elves, 1);
    const c = t.chars(elves);
    expect(c.typeLine.types).toBe(CardType.LAND);
    expect(c.typeLine.subtypes).toEqual([]);
    expect(colours(t, elves)).toBe(Color.NONE);
    expect(c.abilities).toHaveLength(1);
    expect(options(t, elves)).toEqual([Color.NONE]);
    expect(canAttack(t.game, elves)).toBe(false);
  });

  it("Imprisoned in the Moon on a Forest: still a basic Forest, but it taps only for {C} (CR 305.6, 613.1f)", () => {
    const t = new Table();
    const forest = t.play("Forest");
    expect(options(t, forest)).toEqual([Color.GREEN]);
    t.attach("Imprisoned in the Moon", forest, 1);
    expect(t.chars(forest).typeLine.subtypes).toEqual(["Forest"]);
    expect(t.chars(forest).typeLine.supertypes & Supertype.BASIC).toBe(Supertype.BASIC);
    expect(options(t, forest)).toEqual([Color.NONE]);
  });

  it("Lush Growth on Shivan Reef: a Mountain Forest Plains, its own mana abilities gone (CR 305.7)", () => {
    const t = new Table();
    const reef = t.play("Shivan Reef");
    expect(options(t, reef)).toContain(Color.NONE);
    t.attach("Lush Growth", reef);
    expect(new Set(t.chars(reef).typeLine.subtypes)).toEqual(new Set(["Mountain", "Forest", "Plains"]));
    expect(new Set(options(t, reef))).toEqual(new Set([Color.RED, Color.GREEN, Color.WHITE]));
  });

  it("Lush Growth on Dryad Arbor: loses Forest's place to the three types, still a Dryad creature (CR 305.7 keeps other types)", () => {
    const t = new Table();
    const arbor = t.play("Dryad Arbor");
    t.attach("Lush Growth", arbor);
    const c = t.chars(arbor);
    expect(c.typeLine.types).toBe(CardType.LAND | CardType.CREATURE);
    expect(new Set(c.typeLine.subtypes)).toEqual(new Set(["Dryad", "Mountain", "Forest", "Plains"]));
  });

  it("Lignify on Sublime Archangel: a 0/4 Treefolk creature with no abilities (CR 205.1a)", () => {
    const t = new Table();
    const angel = t.play("Sublime Archangel");
    t.attach("Lignify", angel, 1);
    expect(t.chars(angel).typeLine.types).toBe(CardType.CREATURE);
    expect(t.chars(angel).typeLine.subtypes).toEqual(["Treefolk"]);
    expect(t.chars(angel).abilities).toEqual([]);
    expect(pt(t, angel)).toEqual([0, 4]);
  });

  it("Eye of Nidhogg: a black 4/2 Dragon with flying and deathtouch, goaded by the Aura's controller", () => {
    const t = new Table(3);
    const bears = t.play("Grizzly Bears", 1);
    t.attach("Eye of Nidhogg", bears, 0);
    expect(colours(t, bears)).toBe(Color.BLACK);
    expect(t.chars(bears).typeLine.subtypes).toEqual(["Dragon"]);
    expect(pt(t, bears)).toEqual([4, 2]);
    expect(new Set(kw(t, bears))).toEqual(new Set(["flying", "deathtouch"]));
    expect([...goadersOf(t.game, bears)]).toEqual([0]);
  });

  it("Unable to Scream: no abilities, and a 0/2 Toy artifact creature still a Bear (CR 205.1b)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Unable to Scream", bears, 1);
    expect(t.chars(bears).typeLine.types).toBe(CardType.ARTIFACT | CardType.CREATURE);
    expect(new Set(t.chars(bears).typeLine.subtypes)).toEqual(new Set(["Bear", "Toy"]));
    expect(t.chars(bears).abilities).toEqual([]);
    expect(pt(t, bears)).toEqual([0, 2]);
  });

  it("Puppet Crafting and Ensoul Artifact on Sol Ring: a 5/5 artifact creature that keeps its mana ability", () => {
    const t = new Table();
    const ring = t.play("Sol Ring");
    t.attach("Puppet Crafting", ring);
    expect(t.chars(ring).typeLine.types).toBe(CardType.ARTIFACT | CardType.CREATURE);
    expect(t.chars(ring).typeLine.subtypes).toEqual(["Construct"]);
    expect(pt(t, ring)).toEqual([5, 5]);
    expect(options(t, ring).length).toBeGreaterThan(0);
    const u = new Table();
    const other = u.play("Sol Ring");
    u.attach("Ensoul Artifact", other);
    expect(u.chars(other).typeLine.types).toBe(CardType.ARTIFACT | CardType.CREATURE);
    expect(pt(u, other)).toEqual([5, 5]);
    expect(understoodWording("attached-object-static", "Enchanted artifact is a creature with base power and toughness 5/5 in addition to its other types.")).toBe(true);
  });

  it("Minimus Containment on Grizzly Bears: a green Treasure artifact, not a creature, whose only ability makes mana", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears", 1);
    t.attach("Minimus Containment", bears, 0);
    const c = t.chars(bears);
    expect(c.typeLine.types).toBe(CardType.ARTIFACT);
    expect(c.typeLine.subtypes).toEqual(["Treasure"]);
    expect(colours(t, bears)).toBe(Color.GREEN);
    expect(c.abilities).toHaveLength(1);
    expect(options(t, bears, 1)).toHaveLength(5);
  });

  it("Stasis Field on Sublime Archangel: a 0/2 with defender and nothing else", () => {
    const t = new Table();
    const angel = t.play("Sublime Archangel");
    t.attach("Stasis Field", angel, 1);
    expect(kw(t, angel)).toEqual(["defender"]);
    expect(pt(t, angel)).toEqual([0, 2]);
  });

  it("Song of the Dryads stays inactive (CR 305.7 on a nonland permanent not settled here)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Song of the Dryads", bears, 1);
    expect(t.chars(bears).typeLine.types).toBe(CardType.CREATURE);
    expect(attachedStaticOf("Enchanted permanent is a colorless Forest land.")).toBeNull();
    expect(attachedStaticOf("Enchanted creature is an Insect artifact creature with base power and toughness 0/1.")).toBeNull();
  });

  it("Treetop Bracers: +1/+1, and only creatures with flying can block it (CR 509.1b)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Treetop Bracers", bears);
    expect(pt(t, bears)).toEqual([3, 3]);
    expect(canBlock(t.game, t.play("Llanowar Elves", 1), bears)).toBe(false);
    expect(canBlock(t.game, t.play("Birds of Paradise", 1), bears)).toBe(true);
  });

  it("Spirespine's Aura half: +4/+1, and the enchanted creature blocks each combat if able (CR 509.1c)", () => {
    const t = new Table();
    const attacker = t.play("Grizzly Bears", 0);
    const bears = t.play("Grizzly Bears", 1);
    t.attach("Spirespine", bears, 1);
    expect(pt(t, bears)).toEqual([6, 3]);
    t.game.phase = Phase.COMBAT;
    t.game.step = Step.DECLARE_ATTACKERS;
    t.game.agents.set(0, Object.assign(new PassingAgent(), { declareAttackers: () => new Map([[attacker.id, 1]]) }));
    t.game.agents.set(1, Object.assign(new PassingAgent(), { declareBlockers: () => new Map() }));
    declareAttackers(t.game);
    t.game.step = Step.DECLARE_BLOCKERS;
    declareBlockers(t.game);
    expect((t.game.combat as { blockers: Map<number, number[]> }).blockers.get(attacker.id) ?? []).toContain(bears.id);
  });

  it("Blessing of the Nephilim and Civic Saber: a count of the creature's own colours, after layer 5 (CR 613.1e, 613.4c)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Blessing of the Nephilim", bears);
    expect(pt(t, bears)).toEqual([3, 3]);
    t.attach("Civic Saber", bears);
    expect(pt(t, bears)).toEqual([4, 3]);
    const thopter = t.play("Ornithopter");
    t.attach("Civic Saber", thopter);
    expect(pt(t, thopter)).toEqual([0, 2]);
    // Eye of Nidhogg makes the Bears black (and 4/2): still one colour.
    t.attach("Eye of Nidhogg", bears, 1);
    expect(colours(t, bears)).toBe(Color.BLACK);
    expect(pt(t, bears)).toEqual([6, 3]);
  });

  it("Draconic Destiny: +1/+1, flying, haste, firebreathing, and the second sentence's Dragon type", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Draconic Destiny", bears);
    expect(pt(t, bears)).toEqual([3, 3]);
    expect(t.keywords(bears)).toEqual(new Set(["flying", "haste"]));
    expect(t.chars(bears).abilities.some((a) => String(a.text) === "{1}: This creature gets +1/+0 until end of turn.")).toBe(true);
    expect(new Set(t.chars(bears).typeLine.subtypes)).toEqual(new Set(["Bear", "Dragon"]));
  });

  it("Withercrown: base power 0, toughness as it was (CR 613.4b), and the upkeep trigger", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears", 1);
    t.attach("Withercrown", bears, 0);
    expect(pt(t, bears)).toEqual([0, 2]);
    t.attach("Ethereal Armor", bears, 1);
    expect(pt(t, bears)).toEqual([1, 3]);
    expect(t.chars(bears).abilities.some((a) => String(a.text).startsWith("At the beginning of your upkeep, you lose 1 life"))).toBe(true);
  });

  it("Dalakos: its controller's equipped creatures have flying and haste; not an unequipped one or an opponent's (CR 301.5)", () => {
    const t = new Table();
    t.play("Dalakos, Crafter of Wonders");
    const equipped = t.play("Grizzly Bears");
    const bare = t.play("Grizzly Bears");
    const theirs = t.play("Grizzly Bears", 1);
    expect(t.keywords(equipped).has("flying")).toBe(false);
    t.attach("Mace of the Valiant", equipped);
    t.attach("Mace of the Valiant", theirs, 1);
    t.attach("Ethereal Armor", bare);
    expect(t.keywords(equipped)).toEqual(new Set(["flying", "haste", "vigilance"]));
    expect(t.keywords(bare).has("flying")).toBe(false);
    expect(t.keywords(theirs).has("flying")).toBe(false);
  });

  it("Luxior: +1/+1 for each counter of any kind on the equipped creature, not on Luxior (CR 122.1)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    const luxior = t.attach("Luxior, Giada's Gift", bears);
    addCounters(bears, "+1/+1", 2);
    addCounters(bears, "charge", 1);
    addCounters(luxior, "loyalty", 4);
    t.game.epoch += 1;
    expect(pt(t, bears)).toEqual([2 + 2 + 3, 2 + 2 + 3]);
  });

  it("Aspect of Wolf: +X/+Y, half the Forests you control rounded down and up (CR 107.1a)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Aspect of Wolf", bears);
    expect(pt(t, bears)).toEqual([2, 2]);
    t.play("Forest");
    expect(pt(t, bears)).toEqual([2, 3]);
    t.play("Forest");
    t.play("Forest");
    t.play("Forest", 1);
    expect(pt(t, bears)).toEqual([3, 4]);
  });

  it("One with the Stars: an enchantment and nothing else; the creature types go with the creature type (CR 205.1a)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears", 1);
    t.attach("One with the Stars", bears, 0);
    expect(t.chars(bears).typeLine.types).toBe(CardType.ENCHANTMENT);
    expect(t.chars(bears).typeLine.subtypes).toEqual([]);
    expect(canAttack(t.game, bears)).toBe(false);
  });

  it("Living Terrain on a Forest: a 5/6 green Treefolk creature that's still a Forest land (CR 205.1b)", () => {
    const t = new Table();
    const forest = t.play("Forest");
    t.attach("Living Terrain", forest);
    expect(t.chars(forest).typeLine.types).toBe(CardType.LAND | CardType.CREATURE);
    expect(new Set(t.chars(forest).typeLine.subtypes)).toEqual(new Set(["Forest", "Treefolk"]));
    expect(colours(t, forest)).toBe(Color.GREEN);
    expect(pt(t, forest)).toEqual([5, 6]);
    expect(options(t, forest)).toEqual([Color.GREEN]);
  });

  it("Angelic Armaments: +2/+2, flying, and white and an Angel in addition to its other colours and types (CR 105.3, 205.1b)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Angelic Armaments", bears);
    expect(pt(t, bears)).toEqual([4, 4]);
    expect(colours(t, bears)).toBe(Color.GREEN | Color.WHITE);
    expect(new Set(t.chars(bears).typeLine.subtypes)).toEqual(new Set(["Bear", "Angel"]));
    expect(t.keywords(bears).has("flying")).toBe(true);
  });

  it("Deep Freeze on Sublime Archangel: a 0/4 white and blue Angel Wall with defender only", () => {
    const t = new Table();
    const angel = t.play("Sublime Archangel");
    t.attach("Deep Freeze", angel, 1);
    expect(pt(t, angel)).toEqual([0, 4]);
    expect(colours(t, angel)).toBe(Color.WHITE | Color.BLUE);
    expect(new Set(t.chars(angel).typeLine.subtypes)).toEqual(new Set(["Angel", "Wall"]));
    expect(kw(t, angel)).toEqual(["defender"]);
  });

  it("Ghoulflesh: -1/-1, and black and a Zombie besides", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Ghoulflesh", bears, 1);
    expect(pt(t, bears)).toEqual([1, 1]);
    expect(colours(t, bears)).toBe(Color.GREEN | Color.BLACK);
    expect(new Set(t.chars(bears).typeLine.subtypes)).toEqual(new Set(["Bear", "Zombie"]));
  });

  // "... as long as it's X. Otherwise, it ...": two halves with opposite conditions on the creature itself, each
  // asked continuously (CR 611.3a) of the creature as it is when its layer applies (CR 613.1, 613.6).
  it("Gift of Fangs: +2/+2 on a Vampire, -2/-2 on anything else", () => {
    const t = new Table();
    const nighthawk = t.play("Vampire Nighthawk");
    t.attach("Gift of Fangs", nighthawk);
    expect(pt(t, nighthawk)).toEqual([4, 5]);
    const wurm = t.play("Craw Wurm");
    t.attach("Gift of Fangs", wurm);
    expect(pt(t, wurm)).toEqual([4, 2]);
  });

  it("Clutch of Undeath: Ghoulflesh making the creature a Zombie (layer 4) moves it to the first half", () => {
    const t = new Table();
    const wurm = t.play("Craw Wurm");
    t.attach("Clutch of Undeath", wurm);
    expect(pt(t, wurm)).toEqual([3, 1]);
    const ghoulflesh = t.attach("Ghoulflesh", wurm);
    // 6/4, a Zombie now: +3/+3 from Clutch of Undeath, -1/-1 from Ghoulflesh.
    expect(pt(t, wurm)).toEqual([8, 6]);
    detach(t.game, ghoulflesh);
    t.game.epoch += 1;
    expect(pt(t, wurm)).toEqual([3, 1]);
  });

  it("Serra's Boon: Angelic Armaments making the creature white (layer 5) moves it to the first half", () => {
    const t = new Table();
    const wurm = t.play("Craw Wurm");
    t.attach("Serra's Boon", wurm);
    expect(pt(t, wurm)).toEqual([4, 3]);
    t.attach("Angelic Armaments", wurm);
    // Green and white now: +1/+2 from Serra's Boon, +2/+2 from Angelic Armaments.
    expect(pt(t, wurm)).toEqual([9, 8]);
    const angel = t.play("Serra Angel");
    t.attach("Serra's Boon", angel);
    expect(pt(t, angel)).toEqual([5, 6]);
  });

  it("Phyrexian Boon: Ghoulflesh making the creature black moves it to the first half", () => {
    const t = new Table();
    const wurm = t.play("Craw Wurm");
    t.attach("Phyrexian Boon", wurm);
    expect(pt(t, wurm)).toEqual([5, 2]);
    t.attach("Ghoulflesh", wurm);
    expect(pt(t, wurm)).toEqual([7, 4]);
  });

  it("Nyx Infusion: +2/+2 on an enchantment creature, -2/-2 on another", () => {
    const t = new Table();
    const courser = t.play("Courser of Kruphix");
    t.attach("Nyx Infusion", courser);
    expect(pt(t, courser)).toEqual([4, 6]);
    const wurm = t.play("Craw Wurm");
    t.attach("Nyx Infusion", wurm);
    expect(pt(t, wurm)).toEqual([4, 2]);
  });

  it("Sea Legs: +0/+2 on a Pirate, -2/-0 on another", () => {
    const t = new Table();
    const wurm = t.play("Craw Wurm");
    t.attach("Sea Legs", wurm);
    expect(pt(t, wurm)).toEqual([4, 4]);
  });

  it("Bonds of Faith: +2/+2 on a Human, which still attacks; any other creature can't attack or block", () => {
    const t = new Table();
    const vanguard = t.play("Elite Vanguard");
    t.attach("Bonds of Faith", vanguard);
    expect(pt(t, vanguard)).toEqual([4, 3]);
    expect(canAttack(t.game, vanguard)).toBe(true);
    const wurm = t.play("Craw Wurm");
    t.attach("Bonds of Faith", wurm);
    expect(pt(t, wurm)).toEqual([6, 4]);
    expect(canAttack(t.game, wurm)).toBe(false);
    expect(canBlock(t.game, wurm, t.play("Grizzly Bears", 1))).toBe(false);
  });

  it("Burden of Proof: +2/+2 on a Detective you control; on an opponent's Detective, base 1/1 and can't block Detectives", () => {
    const t = new Table();
    const mine = t.play("Novice Inspector");
    t.attach("Burden of Proof", mine);
    expect(pt(t, mine)).toEqual([3, 4]);
    const theirs = t.play("Novice Inspector", 1);
    t.attach("Burden of Proof", theirs);
    expect(pt(t, theirs)).toEqual([1, 1]);
    expect(canBlock(t.game, theirs, mine)).toBe(false);
    expect(canBlock(t.game, theirs, t.play("Grizzly Bears"))).toBe(true);
    // Not a Detective at all: the second half, whoever controls it.
    const wurm = t.play("Craw Wurm");
    t.attach("Burden of Proof", wurm);
    expect(pt(t, wurm)).toEqual([1, 1]);
  });

  it("the opposite-halves wording reads only a quality of the creature: 'as long as it's attacking' stays unread", () => {
    expect(attachedStaticOf("Enchanted creature gets +3/+0 as long as it's attacking. Otherwise, it gets -2/-1.")).toBeNull();
  });

  // "... as long as <condition>." ending the whole ability: the parser's condition, asked at every moment (CR 611.3a);
  // "you" is the Aura's controller (CR 109.5), whoever controls the creature.
  it("Taste for Mayhem: +2/+0, and another +2/+0 while its controller has no cards in hand", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Taste for Mayhem", bears);
    expect(pt(t, bears)).toEqual([6, 2]);
    createObject(t.game, cardOf("Forest"), 0, Zone.HAND);
    t.game.epoch += 1;
    expect(pt(t, bears)).toEqual([4, 2]);
    // An opponent's Taste for Mayhem on my creature: the Aura's controller's hand (empty), not mine (a Forest).
    const other = t.play("Grizzly Bears");
    t.attach("Taste for Mayhem", other, 1);
    expect(pt(t, other)).toEqual([6, 2]);
  });

  it("Patriarch's Desire: +2/-2, and another +2/-2 with seven or more cards in its controller's graveyard (threshold)", () => {
    const t = new Table();
    const wurm = t.play("Craw Wurm");
    t.attach("Patriarch's Desire", wurm);
    expect(pt(t, wurm)).toEqual([8, 2]);
    for (let i = 0; i < 6; i += 1) createObject(t.game, cardOf("Forest"), 0, Zone.GRAVEYARD);
    t.game.epoch += 1;
    expect(pt(t, wurm)).toEqual([8, 2]);
    createObject(t.game, cardOf("Forest"), 0, Zone.GRAVEYARD);
    t.game.epoch += 1;
    expect(pt(t, wurm)).toEqual([10, 0]);
  });

  it("Strange Augmentation: +1/+1, and another +2/+2 with four card types in its controller's graveyard (delirium)", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears", 1);
    t.attach("Strange Augmentation", bears);
    expect(pt(t, bears)).toEqual([3, 3]);
    // The creature's controller's graveyard doesn't count.
    for (const name of ["Forest", "Grizzly Bears", "Sol Ring", "Ghoulflesh"]) createObject(t.game, cardOf(name), 1, Zone.GRAVEYARD);
    t.game.epoch += 1;
    expect(pt(t, bears)).toEqual([3, 3]);
    for (const name of ["Forest", "Grizzly Bears", "Sol Ring"]) createObject(t.game, cardOf(name), 0, Zone.GRAVEYARD);
    t.game.epoch += 1;
    expect(pt(t, bears)).toEqual([3, 3]);
    createObject(t.game, cardOf("Ghoulflesh"), 0, Zone.GRAVEYARD);
    t.game.epoch += 1;
    expect(pt(t, bears)).toEqual([5, 5]);
  });

  it("a condition about the creature itself isn't read: Favorable Destiny, Brass Knuckles", () => {
    expect(attachedStaticOf("Enchanted creature has shroud as long as its controller controls another creature.")).toBeNull();
    expect(attachedStaticOf("Equipped creature has double strike as long as two or more Equipment are attached to it.")).toBeNull();
  });

  it("an unread wording stays inactive: Commander's Plate gives nothing", () => {
    const t = new Table();
    const bears = t.play("Grizzly Bears");
    t.attach("Commander's Plate", bears);
    expect([t.chars(bears).power, t.chars(bears).toughness]).toEqual([2, 2]);
  });
});
